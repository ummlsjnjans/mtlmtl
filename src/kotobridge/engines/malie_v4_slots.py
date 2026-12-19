from __future__ import annotations

import os
import struct
import tempfile
from pathlib import Path
from typing import Any


_MAX_EXEC_BYTES = 512 * 1024 * 1024
_MAX_LABELS = 4096
_MAX_LABEL_NAME_BYTES = 4096
_MAX_SLOT_BYTES = 8192
_MAX_ROWS = 100_000
_LAYOUT_VERSION = 4
_LAYOUT_PREFIX = b"\x00\x00\x01\x00\x00\x00"


def _read_layout(data: bytes | bytearray) -> dict[str, int] | None:
    """Validate the observed Malie v4 EXEC envelope without interpreting bytecode."""
    if len(data) < 64 or len(data) > _MAX_EXEC_BYTES:
        return None
    if data[:6] != b"\x00" * 6:
        return None

    header = struct.unpack_from("<8H", data, 0)
    if header[3] != _LAYOUT_VERSION or any(header[index] != 0 for index in (0, 1, 2, 4, 5, 6)):
        return None
    label_count = header[7]
    if not 1 <= label_count <= _MAX_LABELS:
        return None

    position = 0x10
    for _ in range(label_count):
        if position + 40 > len(data) or data[position:position + 6] != _LAYOUT_PREFIX:
            return None
        marker = struct.unpack_from("<I", data, position + 6)[0]
        if marker >> 24 != 0x80:
            return None
        name_length = marker & 0x7FFFFFFF
        if (
            name_length < 2
            or name_length > _MAX_LABEL_NAME_BYTES
            or name_length & 1
            or position + 40 + name_length > len(data)
        ):
            return None
        raw_name = data[position + 10:position + 10 + name_length]
        if not raw_name.endswith(b"\x00\x00"):
            return None
        try:
            name = raw_name.decode("utf-16le").rstrip("\x00")
        except UnicodeDecodeError:
            return None
        if not name or not all(char.isascii() and (char.isalnum() or char == "_") for char in name):
            return None
        code_reference = struct.unpack_from("<I", data, position + 10 + name_length)[0]
        if code_reference > len(data):
            return None
        position += 40 + name_length

    if position + 8 > len(data):
        return None
    vm_data_length = struct.unpack_from("<I", data, position)[0]
    vm_data_offset = position + 4
    if vm_data_length > 256 * 1024 * 1024 or vm_data_offset + vm_data_length + 4 > len(data):
        return None

    code_length_offset = vm_data_offset + vm_data_length
    code_length = struct.unpack_from("<I", data, code_length_offset)[0]
    code_offset = code_length_offset + 4
    if code_length == 0 or code_length > len(data) - code_offset:
        return None

    return {
        "label_count": label_count,
        "labels_end": position,
        "vm_data_offset": vm_data_offset,
        "vm_data_length": vm_data_length,
        "code_offset": code_offset,
        "code_length": code_length,
    }


def _is_allowed_unit(unit: int) -> bool:
    if unit in (0x0009, 0x000A, 0x000D):
        return True
    if 0x0020 <= unit <= 0x007E:
        return True
    if 0x3000 <= unit <= 0x30FF or 0x3400 <= unit <= 0x9FFF:
        return True
    if 0xFF00 <= unit <= 0xFFEF:
        return True
    return unit in (0x00A0, 0x2014, 0x2015, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x30FB)


def _is_japanese_unit(unit: int) -> bool:
    return 0x3040 <= unit <= 0x30FF or 0x3400 <= unit <= 0x9FFF


def _scan_slots(data: bytes | bytearray) -> list[dict[str, Any]]:
    """Find NUL-terminated UTF-16LE Japanese text slots; discard markup and binary noise."""
    slots: list[dict[str, Any]] = []
    position = 0
    size = len(data)

    while position + 2 <= size:
        start = position
        units: list[int] = []
        terminated = False

        while position + 2 <= size:
            unit = struct.unpack_from("<H", data, position)[0]
            if unit == 0:
                position += 2
                terminated = True
                break
            if not _is_allowed_unit(unit):
                break
            units.append(unit)
            position += 2
            if len(units) * 2 > _MAX_SLOT_BYTES:
                break

        if terminated and len(units) >= 2:
            kana_count = sum(0x3040 <= unit <= 0x30FF for unit in units)
            cjk_count = sum(0x3400 <= unit <= 0x9FFF for unit in units)
            japanese_count = kana_count + cjk_count
            latin_count = sum(
                0x0041 <= unit <= 0x005A or 0x0061 <= unit <= 0x007A
                for unit in units
            )
            has_markup = 0x003C in units or 0x003E in units
            likely_japanese = (
                kana_count >= 1 and japanese_count >= 2
            ) or (
                cjk_count >= 2 and latin_count == 0
            )
            if (
                not has_markup
                and likely_japanese
                and latin_count <= max(8, japanese_count * 2)
            ):
                try:
                    source = bytes().join(struct.pack("<H", unit) for unit in units).decode("utf-16le")
                except UnicodeDecodeError:
                    source = ""
                if source.strip():
                    capacity = position - start
                    slots.append({
                        "offset": start,
                        "capacity": capacity,
                        "source": source,
                    })
                    if len(slots) > _MAX_ROWS:
                        raise ValueError("The Malie v4 string scan exceeded the 100,000-row safety limit.")

        if position == start:
            position += 2

    return slots


def extract_file(path: Path) -> list[dict[str, Any]] | None:
    """Return translation rows for a validated Malie v4 EXEC, or None for other formats."""
    source = path.expanduser().resolve()
    if source.is_symlink() or not source.is_file():
        raise ValueError("A Malie EXEC source must be a regular, non-linked file.")
    size = source.stat().st_size
    if size < 64 or size > _MAX_EXEC_BYTES:
        return None
    data = source.read_bytes()
    layout = _read_layout(data)
    if layout is None:
        return None

    slots = _scan_slots(data)
    return [
        {
            "kind": "string_slot",
            "index": index,
            "source": slot["source"],
            "target": "",
            "context": "Malie v4 UTF-16 text slot · fixed-size in-place replacement",
            "offset": slot["offset"],
            "capacity": slot["capacity"],
        }
        for index, slot in enumerate(slots)
    ]


def patch_file(source_path: Path, output_path: Path, rows: list[dict[str, Any]]) -> int:
    """Patch validated v4 string slots in place without changing file size or shifting offsets."""
    source = source_path.expanduser().resolve()
    output = output_path.expanduser().resolve()
    if source == output:
        raise ValueError("Malie v4 patching never overwrites the original EXEC.")
    if source.is_symlink() or not source.is_file():
        raise ValueError("The Malie v4 EXEC source must be a regular, non-linked file.")
    if output.exists():
        raise FileExistsError(f"The staged Malie v4 EXEC already exists: {output}")

    original = source.read_bytes()
    if _read_layout(original) is None:
        raise ValueError("The source is no longer a validated Malie v4 EXEC resource.")
    slots = _scan_slots(original)
    data = bytearray(original)
    seen: set[int] = set()
    patched = 0

    for row in rows:
        if row.get("kind") != "string_slot":
            raise ValueError("A Malie v4 patch contains a non-string-slot row.")
        index = row.get("index")
        offset = row.get("offset")
        capacity = row.get("capacity")
        if (
            isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(slots)
            or isinstance(offset, bool) or not isinstance(offset, int)
            or isinstance(capacity, bool) or not isinstance(capacity, int)
        ):
            raise ValueError("A Malie v4 string-slot row has invalid index or byte boundaries.")
        slot = slots[index]
        if offset != slot["offset"] or capacity != slot["capacity"] or offset in seen:
            raise ValueError("A Malie v4 string-slot locator no longer matches the original EXEC.")
        seen.add(offset)
        if row.get("source") != slot["source"]:
            raise ValueError(f"Malie v4 source text changed since extraction at slot {index}.")

        target = row.get("target")
        if not isinstance(target, str) or not target.strip():
            continue
        if "\x00" in target:
            raise ValueError(f"Malie v4 translation at slot {index} contains a NUL character.")
        try:
            encoded = target.encode("utf-16le", errors="strict")
        except UnicodeEncodeError as exc:
            raise ValueError(f"Malie v4 translation at slot {index} contains invalid Unicode.") from exc

        if len(encoded) + 2 > capacity:
            available = max(0, capacity // 2 - 1)
            raise ValueError(
                f"Translation at Malie v4 slot {index} is too long for its fixed byte slot "
                f"({len(encoded) // 2} UTF-16 units; maximum {available}). "
                "This EXEC variant currently supports same-size or shorter replacements only."
            )

        replacement = encoded + b"\x00\x00"
        replacement += bytes(capacity - len(replacement))
        data[offset:offset + capacity] = replacement
        patched += 1

    if patched == 0:
        raise ValueError("No non-empty Malie v4 translations were supplied.")
    if len(data) != len(original) or _read_layout(data) is None:
        raise ValueError("The staged Malie v4 EXEC failed its fixed-size structural validation.")

    # Verify each write at its original absolute location before exposing the staged file.
    for row in rows:
        target = row.get("target")
        if not isinstance(target, str) or not target.strip():
            continue
        offset = row["offset"]
        expected = target.encode("utf-16le", errors="strict") + b"\x00\x00"
        if data[offset:offset + len(expected)] != expected:
            raise ValueError(f"Staged Malie v4 text verification failed at offset 0x{offset:X}.")

    output.parent.mkdir(parents=True, exist_ok=True)
    temp_name: str | None = None
    try:
        import hashlib
        fd, temp_name = tempfile.mkstemp(prefix=f".{output.name}.kotobridge-", suffix=".tmp", dir=output.parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        with output.open("xb"):
            pass
        try:
            os.replace(temp_name, output)
            temp_name = None
        except Exception:
            output.unlink(missing_ok=True)
            raise
    finally:
        if temp_name is not None:
            Path(temp_name).unlink(missing_ok=True)

    if output.stat().st_size != source.stat().st_size:
        output.unlink(missing_ok=True)
        raise OSError("The staged Malie v4 EXEC size differs from the original.")
    return patched
