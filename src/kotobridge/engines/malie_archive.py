from __future__ import annotations

import os
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO


MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_DIRECTORY_ENTRIES = 100_000
MAX_NESTING_DEPTH = 32
MAX_EXEC_BYTES = 512 * 1024 * 1024


class MalieArchiveError(ValueError):
    """A malformed or unsupported Malie resource archive."""


@dataclass(slots=True)
class _ArchiveEntry:
    name: str
    internal_path: str
    record: bytes
    data_offset: int = 0
    size: int = 0
    child: "_ArchiveDirectory | None" = None


@dataclass(slots=True)
class _ArchiveDirectory:
    format: str
    base_offset: int
    size: int
    header: bytes
    entries: list[_ArchiveEntry] = field(default_factory=list)
    max_used_end: int = 0


class MalieArchive:
    """Reader/rebuilder for unencrypted Malie LIB and LIBU containers.

    LIBP is deliberately not handled here. It requires an encryption profile
    and block decryption/re-encryption rather than the plain directory layout.
    """

    def __init__(self, path: Path, root: _ArchiveDirectory):
        self.path = path.expanduser().resolve()
        self.root = root
        self.format = root.format
        self._files: dict[str, _ArchiveEntry] = {}
        for entry in self._walk_files(root):
            key = entry.internal_path.casefold()
            if key in self._files:
                raise MalieArchiveError(
                    f"Duplicate Malie archive entry path (case-insensitive): {entry.internal_path!r}."
                )
            self._files[key] = entry

    @classmethod
    def open(cls, path: Path) -> "MalieArchive":
        source = path.expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            raise MalieArchiveError("A Malie archive must be a regular, non-linked file.")
        size = source.stat().st_size
        if size < 16 or size > MAX_ARCHIVE_BYTES:
            raise MalieArchiveError("The archive size is outside the supported 16-byte to 2-GiB range.")

        with source.open("rb") as stream:
            root = cls._parse_directory(stream, 0, size, "", 0, set())
        if root is None:
            with source.open("rb") as stream:
                signature = stream.read(4)
            if signature == b"LIBP":
                raise MalieArchiveError(
                    "This is an encrypted LIBP archive. The encrypted container reader is not enabled for this build."
                )
            raise MalieArchiveError("The file is not a valid unencrypted Malie LIB or LIBU archive.")
        return cls(source, root)

    @staticmethod
    def _read_at(stream: BinaryIO, offset: int, size: int, label: str) -> bytes:
        if offset < 0 or size < 0:
            raise MalieArchiveError(f"Negative {label} offset or size.")
        stream.seek(offset)
        data = stream.read(size)
        if len(data) != size:
            raise MalieArchiveError(f"Truncated Malie archive {label}.")
        return data

    @staticmethod
    def _decode_lib_name(raw: bytes) -> str:
        raw = raw.split(b"\0", 1)[0]
        if not raw:
            raise MalieArchiveError("A Malie LIB index entry has an empty name.")
        for encoding in ("cp932", "utf-8"):
            try:
                value = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            value = raw.decode("cp932", errors="strict")
        return MalieArchive._validate_leaf_name(value)

    @staticmethod
    def _decode_libu_name(raw: bytes) -> str:
        if len(raw) != 0x44:
            raise MalieArchiveError("A Malie LIBU name record has an invalid length.")
        end = next((index for index in range(0, len(raw), 2) if raw[index:index + 2] == b"\0\0"), len(raw))
        value = raw[:end].decode("utf-16le", errors="strict")
        return MalieArchive._validate_leaf_name(value)

    @staticmethod
    def _validate_leaf_name(name: str) -> str:
        if (
            not name
            or name in (".", "..")
            or "/" in name
            or "\\" in name
            or "\0" in name
            or name.startswith(("/", "\\"))
        ):
            raise MalieArchiveError(f"Unsafe name in Malie archive index: {name!r}.")
        return name

    @classmethod
    def _parse_directory(
        cls,
        stream: BinaryIO,
        base: int,
        size: int,
        prefix: str,
        depth: int,
        visited: set[tuple[int, int]],
    ) -> _ArchiveDirectory | None:
        if depth > MAX_NESTING_DEPTH or size < 16:
            return None
        key = (base, size)
        if key in visited:
            raise MalieArchiveError("A Malie archive contains a recursive directory reference.")
        visited.add(key)
        try:
            if base < 0 or size < 16 or base + size > stream.seek(0, 2):
                return None
            header = cls._read_at(stream, base, 16, "directory header")
            signature = header[:4]
            if signature == b"LIB\0":
                fmt = "LIB"
                count = struct.unpack_from("<h", header, 8)[0]
                record_size = 0x30
            elif signature == b"LIBU":
                fmt = "LIBU"
                count = struct.unpack_from("<i", header, 8)[0]
                record_size = 0x50
            else:
                return None

            if count <= 0 or count > MAX_DIRECTORY_ENTRIES:
                return None
            index_size = count * record_size
            index_start = base + 0x10
            data_start = index_start + index_size
            archive_end = base + size
            if data_start > archive_end:
                return None

            index_data = cls._read_at(stream, index_start, index_size, f"{fmt} index")
            node = _ArchiveDirectory(fmt, base, size, header, max_used_end=data_start)

            for index in range(count):
                record = index_data[index * record_size:(index + 1) * record_size]
                if fmt == "LIB":
                    name = cls._decode_lib_name(record[:0x24])
                    entry_size = struct.unpack_from("<I", record, 0x24)[0]
                    relative_offset = struct.unpack_from("<I", record, 0x28)[0]
                else:
                    name = cls._decode_libu_name(record[:0x44])
                    entry_size = struct.unpack_from("<I", record, 0x44)[0]
                    relative_offset = struct.unpack_from("<q", record, 0x48)[0]

                if relative_offset < 0 or entry_size < 0:
                    raise MalieArchiveError(f"Invalid {fmt} offset/size for {name!r}.")
                absolute_offset = base + relative_offset
                internal_path = f"{prefix}/{name}" if prefix else name
                has_extension = "." in name

                child = None
                if not has_extension and absolute_offset >= data_start and absolute_offset + entry_size <= archive_end:
                    child = cls._parse_directory(
                        stream, absolute_offset, entry_size, internal_path, depth + 1, visited
                    )

                if child is not None:
                    node.entries.append(_ArchiveEntry(
                        name=name,
                        internal_path=internal_path,
                        record=record,
                        data_offset=absolute_offset,
                        size=entry_size,
                        child=child,
                    ))
                    node.max_used_end = max(node.max_used_end, absolute_offset + entry_size)
                    continue

                if absolute_offset < data_start or absolute_offset + entry_size > archive_end:
                    raise MalieArchiveError(
                        f"{fmt} entry {internal_path!r} points outside its containing archive."
                    )
                node.entries.append(_ArchiveEntry(
                    name=name,
                    internal_path=internal_path,
                    record=record,
                    data_offset=absolute_offset,
                    size=entry_size,
                ))
                node.max_used_end = max(node.max_used_end, absolute_offset + entry_size)

            return node
        finally:
            visited.discard(key)

    @staticmethod
    def _walk_files(directory: _ArchiveDirectory):
        for entry in directory.entries:
            if entry.child is not None:
                yield from MalieArchive._walk_files(entry.child)
            else:
                yield entry

    @property
    def files(self) -> tuple[str, ...]:
        return tuple(sorted(entry.internal_path for entry in self._files.values()))

    def exec_entries(self) -> list[str]:
        def is_exec_resource(name: str) -> bool:
            # Numbered script chunks such as exec1.dat and exec_01.dat are
            # common enough to recognize, without matching unrelated names
            # such as "execution" or "exec_notes.txt".
            stem = Path(name).stem.casefold()
            return (
                stem == "exec"
                or stem.startswith(("exec_", "exec-"))
                or (stem.startswith("exec") and stem[4:].isdigit())
            )

        return [
            entry.internal_path
            for entry in self._files.values()
            if is_exec_resource(entry.name)
        ]

    def read_entry(self, internal_path: str, *, max_bytes: int = MAX_EXEC_BYTES) -> bytes:
        entry = self._files.get(internal_path.casefold())
        if entry is None:
            raise FileNotFoundError(f"Malie archive entry not found: {internal_path}")
        if entry.size > max_bytes:
            raise MalieArchiveError(f"Malie archive entry {internal_path!r} exceeds the {max_bytes}-byte extraction limit.")
        with self.path.open("rb") as stream:
            return self._read_at(stream, entry.data_offset, entry.size, internal_path)

    def write_rebuilt(self, output: Path, replacements: dict[str, bytes]) -> None:
        """Rebuild a plain LIB/LIBU archive to a new, validated file."""
        target = output.expanduser().resolve()
        if target == self.path:
            raise MalieArchiveError("Malie archive rebuilding never overwrites the source archive.")
        if target.exists():
            raise FileExistsError(f"Malie archive output already exists: {target}")

        normalized: dict[str, bytes] = {}
        for name, data in replacements.items():
            key = name.casefold()
            if key not in self._files:
                raise FileNotFoundError(f"Malie archive entry not found: {name}")
            if not isinstance(data, bytes) or len(data) > MAX_EXEC_BYTES:
                raise MalieArchiveError(f"Replacement data for {name!r} is invalid or too large.")
            normalized[key] = data
        if not normalized:
            raise MalieArchiveError("No Malie archive entries were selected for replacement.")

        target.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with self.path.open("rb") as source:
                with tempfile.NamedTemporaryFile(
                    mode="w+b",
                    prefix=f".{target.name}.kotobridge-",
                    suffix=".tmp",
                    dir=target.parent,
                    delete=False,
                ) as destination:
                    temporary_path = Path(destination.name)
                    self._write_directory(source, destination, self.root, normalized)
                    destination.flush()
                    os.fsync(destination.fileno())

            # Parse the staged archive from disk and verify every replaced
            # entry before it can be exposed to the patch builder.
            rebuilt = MalieArchive.open(temporary_path)
            if rebuilt.format != self.format:
                raise MalieArchiveError("The rebuilt Malie archive changed container format.")
            if set(rebuilt._files) != set(self._files):
                raise MalieArchiveError("The rebuilt Malie archive entry list changed unexpectedly.")
            for key, expected in normalized.items():
                actual = rebuilt.read_entry(key)
                if actual != expected:
                    raise MalieArchiveError(
                        f"The rebuilt Malie archive did not preserve replacement bytes for {key!r}."
                    )

            # Reserve the final path exclusively, so an existing file is
            # never silently overwritten by a concurrent process.
            try:
                with target.open("xb"):
                    pass
            except FileExistsError:
                raise FileExistsError(f"Malie archive output already exists: {target}") from None

            try:
                os.replace(temporary_path, target)
                temporary_path = None
            except Exception:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _copy_source_range(source: BinaryIO, destination: BinaryIO, start: int, length: int) -> None:
        if start < 0 or length < 0:
            raise MalieArchiveError("Invalid source range while rebuilding the Malie archive.")
        source.seek(start)
        remaining = length
        while remaining:
            chunk = source.read(min(1024 * 1024, remaining))
            if not chunk:
                raise MalieArchiveError("Truncated source data while rebuilding the Malie archive.")
            destination.write(chunk)
            remaining -= len(chunk)

    @classmethod
    def _write_directory(
        cls,
        source: BinaryIO,
        destination: BinaryIO,
        node: _ArchiveDirectory,
        replacements: dict[str, bytes],
    ) -> int:
        base = destination.tell()
        record_size = 0x30 if node.format == "LIB" else 0x50
        destination.write(node.header)
        index_start = destination.tell()
        destination.write(b"\0" * (record_size * len(node.entries)))

        archive_end = node.base_offset + node.size
        original_index_end = node.base_offset + 0x10 + record_size * len(node.entries)
        previous_original_end = original_index_end
        output_records: dict[int, bytes] = {}

        # Keep the original payload ordering and copy any padding/gap bytes
        # verbatim. Some game builds use aligned payload positions.
        ordered_entries = sorted(node.entries, key=lambda item: (item.data_offset, item.name.casefold()))
        for entry in ordered_entries:
            if entry.data_offset < previous_original_end:
                raise MalieArchiveError(
                    f"Overlapping Malie archive entries detected around {entry.internal_path!r}."
                )
            if entry.data_offset > archive_end or entry.size > archive_end - entry.data_offset:
                raise MalieArchiveError(
                    f"Malie archive entry {entry.internal_path!r} exceeds its containing directory."
                )

            gap = entry.data_offset - previous_original_end
            if gap:
                cls._copy_source_range(source, destination, previous_original_end, gap)

            relative_offset = destination.tell() - base
            if entry.child is not None:
                new_size = cls._write_directory(source, destination, entry.child, replacements)
            else:
                replacement = replacements.get(entry.internal_path.casefold())
                if replacement is None:
                    new_size = entry.size
                    cls._copy_source_range(source, destination, entry.data_offset, entry.size)
                else:
                    new_size = len(replacement)
                    destination.write(replacement)

            if new_size > 0xFFFFFFFF or relative_offset > 0xFFFFFFFFFFFFFFFF:
                raise MalieArchiveError("The rebuilt Malie archive exceeds its index size limits.")

            record = bytearray(entry.record)
            if node.format == "LIB":
                if relative_offset > 0xFFFFFFFF:
                    raise MalieArchiveError("A LIB archive offset exceeds its 32-bit format limit.")
                struct.pack_into("<I", record, 0x24, new_size)
                struct.pack_into("<I", record, 0x28, relative_offset)
            else:
                struct.pack_into("<I", record, 0x44, new_size)
                struct.pack_into("<q", record, 0x48, relative_offset)
            output_records[id(entry)] = bytes(record)
            previous_original_end = entry.data_offset + entry.size

        if previous_original_end < archive_end:
            cls._copy_source_range(
                source, destination, previous_original_end, archive_end - previous_original_end
            )

        end = destination.tell()
        if node.format == "LIB":
            if len(node.entries) > 0x7FFF:
                raise MalieArchiveError("A LIB directory exceeds its 16-bit entry-count limit.")
            header = bytearray(node.header)
            struct.pack_into("<h", header, 8, len(node.entries))
        else:
            header = bytearray(node.header)
            struct.pack_into("<i", header, 8, len(node.entries))

        destination.seek(base)
        destination.write(header)
        destination.seek(index_start)
        for entry in node.entries:
            destination.write(output_records[id(entry)])
        destination.seek(end)
        return end - base
