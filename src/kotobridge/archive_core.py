from __future__ import annotations

import os
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable

from kotobridge.engines.malie_archive import MalieArchive, MalieArchiveError
from kotobridge.engines.xp3 import XP3_MAGIC, Xp3Archive, Xp3ArchiveError

try:
    from kotobridge import _archive_native
except ImportError:  # Source installs can use the safe stdlib fallback.
    _archive_native = None


MAX_ENTRIES = 250_000
MAX_ENTRY_BYTES = 1024 * 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024 * 1024


class ArchiveCoreError(RuntimeError):
    """An archive is unsupported, malformed, or unsafe to read."""


def native_accelerator_available() -> bool:
    """True when the Rust ZIP fast path is installed in this KotoBridge process."""
    return _archive_native is not None


def _regular_archive(path: Path | str) -> Path:
    source = Path(path).expanduser()
    if source.is_symlink():
        raise ArchiveCoreError("The archive must be a regular, non-linked file.")
    try:
        resolved = source.resolve(strict=True)
    except OSError as exc:
        raise ArchiveCoreError(f"Could not open archive: {exc}") from exc
    if not resolved.is_file() or resolved.is_symlink():
        raise ArchiveCoreError("The archive must be a regular, non-linked file.")
    return resolved


def _safe_entry_name(name: str) -> str:
    if not isinstance(name, str) or not name or "\0" in name:
        raise ArchiveCoreError("The archive contains an empty or invalid entry name.")
    normalized = name.replace("\\", "/")
    posix = PurePosixPath(normalized)
    windows = PureWindowsPath(normalized)
    if (
        posix.is_absolute() or windows.is_absolute() or windows.drive
        or posix.as_posix() != normalized
        or any(part in ("", ".", "..") or ":" in part for part in posix.parts)
    ):
        raise ArchiveCoreError(f"Unsafe archive entry path: {name!r}.")
    return normalized


def _zip_signature(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            signature = stream.read(4)
    except OSError as exc:
        raise ArchiveCoreError(f"Could not read archive header: {exc}") from exc
    return signature in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def _inspect_zip_stdlib(path: Path) -> dict[str, Any]:
    rows = []
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(path, "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise ArchiveCoreError(f"ZIP archive exceeds the {MAX_ENTRIES:,}-entry safety limit.")
            for item in infos:
                raw_name = item.filename.rstrip("/") if item.is_dir() else item.filename
                if not raw_name:
                    continue
                name = _safe_entry_name(raw_name)
                key = name.casefold()
                if key in seen:
                    raise ArchiveCoreError(f"ZIP archive contains a duplicate entry path: {name}.")
                seen.add(key)
                rows.append({
                    "name": name,
                    "size": item.file_size,
                    "compressed_size": item.compress_size,
                    "offset": item.header_offset,
                    "type": "directory" if item.is_dir() else "file",
                    "compression": str(item.compress_type),
                })
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ArchiveCoreError(f"Could not read ZIP archive: {exc}") from exc
    return {
        "success": True,
        "provider": "KotoBridge ArchiveCore (Python fallback)",
        "format": {
            "tag": "ZIP",
            "description": "ZIP / ZIP64 archive",
            "can_write": False,
            "hierarchical": True,
        },
        "entry_count": len(rows),
        "entries": rows,
    }


def _inspect_malie(path: Path) -> tuple[dict[str, Any], MalieArchive]:
    try:
        archive = MalieArchive.open(path)
    except MalieArchiveError:
        raise
    rows = []
    for item in archive._files.values():
        rows.append({
            "name": item.internal_path,
            "size": item.size,
            "compressed_size": item.size,
            "offset": item.data_offset,
            "type": "file",
        })
    rows.sort(key=lambda item: item["name"].casefold())
    return ({
        "success": True,
        "provider": "KotoBridge ArchiveCore",
        "format": {
            "tag": archive.format,
            "description": f"Native Malie {archive.format} archive reader",
            "can_write": True,
            "hierarchical": True,
        },
        "entry_count": len(rows),
        "entries": rows,
    }, archive)


def _inspect_xp3(path: Path) -> tuple[dict[str, Any], Xp3Archive]:
    try:
        archive = Xp3Archive.open(path)
    except Xp3ArchiveError:
        raise
    rows = []
    for item in archive.entries:
        rows.append({
            "name": item.name,
            "size": item.unpacked_size,
            "compressed_size": item.packed_size,
            "offset": item.segments[0].offset if item.segments else 0,
            "type": "file",
            "flags": item.flags,
        })
    rows.sort(key=lambda item: item["name"].casefold())
    return ({
        "success": True,
        "provider": "KotoBridge ArchiveCore",
        "format": {
            "tag": "XP3",
            "description": "KiriKiri XP3 archive",
            "can_write": True,
            "hierarchical": True,
        },
        "entry_count": len(rows),
        "entries": rows,
    }, archive)


def inspect_archive(archive_path: Path | str) -> dict[str, Any]:
    """Open an archive using KotoBridge's in-process reader registry."""
    path = _regular_archive(archive_path)
    try:
        with path.open("rb") as stream:
            signature = stream.read(16)
    except OSError as exc:
        raise ArchiveCoreError(f"Could not read archive header: {exc}") from exc

    if signature.startswith(XP3_MAGIC):
        report, _archive = _inspect_xp3(path)
        return report
    if signature.startswith((b"LIB\0", b"LIBU")):
        report, _archive = _inspect_malie(path)
        return report
    if _zip_signature(path):
        if _archive_native is not None:
            try:
                return _archive_native.inspect_zip(str(path))
            except Exception as exc:
                raise ArchiveCoreError(f"Native ZIP reader rejected this archive: {exc}") from exc
        return _inspect_zip_stdlib(path)

    raise ArchiveCoreError(
        "No in-process KotoBridge archive reader is registered for this file yet. "
        f"First 16 bytes: {signature.hex(' ') or '(empty)'}. "
        "An extension or .dat filename alone is not enough to identify an archive format."
    )


def _prepare_output(path: Path) -> Path:
    if path.is_symlink():
        raise ArchiveCoreError("The extraction directory must not be a symbolic link.")
    try:
        resolved = path.expanduser().resolve()
    except OSError as exc:
        raise ArchiveCoreError(f"Could not resolve extraction directory: {exc}") from exc
    if resolved.exists():
        if not resolved.is_dir() or resolved.is_symlink() or any(resolved.iterdir()):
            raise ArchiveCoreError("Choose a new or empty extraction directory.")
    else:
        resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def _write_selected(
    output_root: Path,
    names: list[str],
    reader: Callable[[str], bytes],
) -> dict[str, Any]:
    if not names:
        raise ArchiveCoreError("Select at least one archive entry to extract.")
    normalized = [_safe_entry_name(name) for name in names]
    if len({name.casefold() for name in normalized}) != len(normalized):
        raise ArchiveCoreError("The selected list contains duplicate archive entry names.")

    written: list[dict[str, Any]] = []
    created_paths: list[Path] = []
    total_bytes = 0
    try:
        for name in normalized:
            relative = PurePosixPath(name)
            destination = output_root.joinpath(*relative.parts)
            current = output_root
            for part in relative.parts[:-1]:
                current = current / part
                if current.exists():
                    if current.is_symlink() or not current.is_dir():
                        raise ArchiveCoreError(f"Extraction path traverses an unsafe directory: {name}")
                else:
                    current.mkdir()
            if destination.is_symlink() or destination.exists():
                raise ArchiveCoreError(f"Extraction destination already exists: {name}")

            try:
                data = reader(name)
            except Exception as exc:
                raise ArchiveCoreError(f"Could not read {name}: {exc}") from exc
            if len(data) > MAX_ENTRY_BYTES:
                raise ArchiveCoreError(f"Selected entry exceeds the 1-GiB safety limit: {name}")
            total_bytes += len(data)
            if total_bytes > MAX_TOTAL_BYTES:
                raise ArchiveCoreError("Selected extraction exceeds the 16-GiB total safety limit.")

            with destination.open("xb") as stream:
                created_paths.append(destination)
                stream.write(data)
            written.append({"name": name, "output": name, "bytes": len(data)})
    except Exception as exc:
        for created in reversed(created_paths):
            try:
                created.unlink(missing_ok=True)
            except OSError:
                pass
        if isinstance(exc, ArchiveCoreError):
            raise
        raise ArchiveCoreError(f"Archive extraction failed: {exc}") from exc

    return {
        "success": True,
        "provider": "KotoBridge ArchiveCore",
        "operation": "extract-selected",
        "files_extracted": len(written),
        "total_bytes": total_bytes,
        "output_folder": str(output_root),
        "files": written,
    }


def _extract_zip_stdlib(
    path: Path,
    output_root: Path,
    entry_names: list[str] | tuple[str, ...],
) -> dict[str, Any]:
    """Stream selected ZIP members to disk without loading whole files into memory."""
    if not entry_names:
        raise ArchiveCoreError("Select at least one archive entry to extract.")
    normalized = [_safe_entry_name(name) for name in entry_names]
    keys = [name.casefold() for name in normalized]
    if len(set(keys)) != len(keys):
        raise ArchiveCoreError("The selected list contains duplicate archive entry names.")

    written: list[dict[str, Any]] = []
    created_paths: list[Path] = []
    total_bytes = 0
    try:
        with zipfile.ZipFile(path, "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise ArchiveCoreError(f"ZIP archive exceeds the {MAX_ENTRIES:,}-entry safety limit.")
            by_name: dict[str, zipfile.ZipInfo] = {}
            for info in infos:
                if info.is_dir():
                    continue
                name = _safe_entry_name(info.filename)
                key = name.casefold()
                if key in by_name:
                    raise ArchiveCoreError(f"ZIP archive contains a duplicate entry path: {name}.")
                by_name[key] = info

            missing = [name for name, key in zip(normalized, keys) if key not in by_name]
            if missing:
                raise ArchiveCoreError(
                    "Selected ZIP entries were not found: " + ", ".join(missing[:20])
                )

            for name, key in zip(normalized, keys):
                info = by_name[key]
                if info.file_size < 0 or info.file_size > MAX_ENTRY_BYTES:
                    raise ArchiveCoreError(f"ZIP entry exceeds the 1-GiB extraction limit: {name}")

                destination = output_root.joinpath(*PurePosixPath(name).parts)
                current = output_root
                for part in PurePosixPath(name).parts[:-1]:
                    current = current / part
                    if current.exists():
                        if current.is_symlink() or not current.is_dir():
                            raise ArchiveCoreError(f"Extraction path traverses an unsafe directory: {name}")
                    else:
                        current.mkdir()
                if destination.exists() or destination.is_symlink():
                    raise ArchiveCoreError(f"Extraction destination already exists: {name}")

                bytes_written = 0
                with archive.open(info, "r") as source, destination.open("xb") as target:
                    created_paths.append(destination)
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        bytes_written += len(chunk)
                        total_bytes += len(chunk)
                        if bytes_written > MAX_ENTRY_BYTES or total_bytes > MAX_TOTAL_BYTES:
                            raise ArchiveCoreError("ZIP extraction exceeded the configured expanded-size limits.")
                        target.write(chunk)
                if bytes_written != info.file_size:
                    raise ArchiveCoreError(f"Extracted size did not match the ZIP directory for {name}.")
                written.append({"name": name, "output": name, "bytes": bytes_written})
    except Exception:
        for created in reversed(created_paths):
            try:
                created.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    return {
        "success": True,
        "provider": "KotoBridge ArchiveCore (Python fallback)",
        "operation": "extract-selected",
        "files_extracted": len(written),
        "total_bytes": total_bytes,
        "output_folder": str(output_root),
        "files": written,
    }


def extract_selected(
    archive_path: Path | str,
    output_folder: Path | str,
    entry_names: list[str] | tuple[str, ...],
) -> dict[str, Any]:
    """Extract only selected entries in-process; never launches another program."""
    path = _regular_archive(archive_path)
    # Preserve the caller's path until _prepare_output has checked the final
    # directory itself for a symlink. Resolving first would erase that evidence.
    output = Path(output_folder).expanduser()
    try:
        with path.open("rb") as stream:
            signature = stream.read(16)
    except OSError as exc:
        raise ArchiveCoreError(f"Could not read archive header: {exc}") from exc

    # Dispatch from the actual header, not the extension, and avoid constructing
    # a full entry listing before selective extraction.
    if _zip_signature(path):
        output = _prepare_output(output)
        if _archive_native is not None:
            try:
                return _archive_native.extract_zip(str(path), str(output), list(entry_names))
            except Exception as exc:
                raise ArchiveCoreError(f"Native ZIP extraction failed: {exc}") from exc
        return _extract_zip_stdlib(path, output, list(entry_names))

    if signature.startswith(XP3_MAGIC):
        output = _prepare_output(output)
        archive = Xp3Archive.open(path)
        return _write_selected(output, list(entry_names), archive.read_entry)

    if signature.startswith((b"LIB\\0", b"LIBU")):
        output = _prepare_output(output)
        archive = MalieArchive.open(path)
        return _write_selected(output, list(entry_names), archive.read_entry)

    raise ArchiveCoreError(
        "No extraction provider is registered for this archive. "
        f"First 16 bytes: {signature.hex(' ') or '(empty)'}. "
    )


def archive_catalog() -> dict[str, Any]:
    """Describe only the archive handlers actually implemented by KotoBridge."""
    return {
        "success": True,
        "provider": "KotoBridge ArchiveCore",
        "implementation": "Rust in-process fast path" if native_accelerator_available() else "Python in-process fallback",
        "formats": [
            {"tag": "ZIP", "implementation": "Rust" if native_accelerator_available() else "Python", "status": "supported"},
            {"tag": "XP3", "implementation": "Python native reader", "status": "supported"},
            {"tag": "LIB", "implementation": "Python native reader", "status": "supported"},
            {"tag": "LIBU", "implementation": "Python native reader", "status": "supported"},
        ],
    }
