from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from kotobridge.engines.base import EngineAdapter
from kotobridge.engines.malie_probe import inspect_malie_game_folder
from kotobridge.engines.native_engine import _run_host
from kotobridge.models import TranslationEntry
from kotobridge.placeholders import validate_protected_tokens


_MAX_EXEC_ROWS = 500_000


def _safe_game_file(root: Path, relative: str) -> Path:
    if not relative or "\\" in relative:
        raise ValueError(f"Unsafe Malie resource path: {relative!r}.")
    posix = PurePosixPath(relative)
    windows = PureWindowsPath(relative)
    if (
        posix.is_absolute()
        or windows.is_absolute()
        or windows.drive
        or posix.as_posix() != relative
        or not posix.parts
        or any(part in ("", ".", "..") for part in posix.parts)
    ):
        raise ValueError(f"Unsafe Malie resource path: {relative!r}.")

    candidate = root.joinpath(*posix.parts)
    current = root
    for part in posix.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"Malie resources may not traverse symbolic links: {relative}.")
    try:
        candidate.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"Malie resource escaped the selected game folder: {relative}.") from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"Malie resource file is missing: {relative}.")
    return candidate


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("The Malie extraction output is larger than the 128 MiB safety limit.")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            if len(line) > 8 * 1024 * 1024:
                raise ValueError(f"Malie extraction row {line_no} exceeds the 8 MiB line limit.")
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"Malie extraction row {line_no} is not a JSON object.")
            rows.append(row)
            if len(rows) > _MAX_EXEC_ROWS:
                raise ValueError("The Malie extraction contains more than 500,000 rows.")
    return rows


def _validate_locator(entry: TranslationEntry) -> tuple[str, str, int, str | None]:
    locator = entry.locator or []
    if len(locator) < 4 or locator[0] != "malie-vm":
        raise ValueError(f"Invalid Malie translation locator for {entry.file}.")
    relative = locator[1]
    kind = locator[2]
    index = locator[3]
    tag = locator[4] if len(locator) > 4 else None
    if not isinstance(relative, str) or kind not in ("dialogue", "data"):
        raise ValueError(f"Invalid Malie translation locator for {entry.file}.")
    if not isinstance(index, int) or index < 0:
        raise ValueError(f"Invalid Malie string index for {entry.file}.")
    if kind == "data" and tag not in ("Name", "Select"):
        raise ValueError(f"Unsupported Malie data-string role for {entry.file}.")
    _safe_relative_only(relative)
    return relative, kind, index, tag


def _safe_relative_only(relative: str) -> None:
    if not relative or "\\" in relative:
        raise ValueError(f"Unsafe Malie resource path: {relative!r}.")
    posix = PurePosixPath(relative)
    windows = PureWindowsPath(relative)
    if (
        posix.is_absolute()
        or windows.is_absolute()
        or windows.drive
        or posix.as_posix() != relative
        or not posix.parts
        or any(part in ("", ".", "..") for part in posix.parts)
    ):
        raise ValueError(f"Unsafe Malie resource path: {relative!r}.")


class MalieAdapter(EngineAdapter):
    """Native Malie VM EXEC extraction/reinsertion with byte-round-trip checks.

    This first stage handles loose EXEC files only. LIB/LIBU listing and
    LIBP decryption are separate archive formats and are not guessed here.
    """

    engine_id = "malie"
    display_name = "Malie System"

    @classmethod
    def detect(cls, root: Path) -> bool:
        return inspect_malie_game_folder(root).engine == "Malie System"

    @staticmethod
    def _exec_files(root: Path) -> list[tuple[str, Path]]:
        info = inspect_malie_game_folder(root)
        found: list[tuple[str, Path]] = []
        seen: set[str] = set()
        for relative in info.loose_exec_files or []:
            _safe_relative_only(relative)
            key = relative.casefold()
            if key in seen:
                continue
            seen.add(key)
            found.append((relative, _safe_game_file(root, relative)))
        # Prefer the conventional game script resource first.
        found.sort(key=lambda pair: (
            0 if pair[0].casefold().endswith("system/exec.dat") else 1,
            pair[0].casefold(),
        ))
        return found

    def extract(self, root: Path) -> list[TranslationEntry]:
        game_root = root.expanduser().resolve()
        inspection = inspect_malie_game_folder(game_root)
        if inspection.engine != "Malie System":
            raise ValueError("The selected folder does not appear to contain a Malie System game.")

        exec_files = self._exec_files(game_root)
        if not exec_files:
            archives = ", ".join((inspection.data_archives or [])[:12]) or "none detected"
            raise ValueError(
                "KotoBridge identified Malie System, but no loose EXEC script resource was found. "
                "The current native Malie adapter does not yet open LIB/LIBU archives or decrypt LIBP archives. "
                f"Archives inventoried: {archives}. Keep the original game untouched and provide a copy of the "
                "data archive or extracted exec.dat so the matching container profile can be validated."
            )

        entries: list[TranslationEntry] = []
        failures: list[str] = []
        with tempfile.TemporaryDirectory(prefix="kotobridge-malie-extract-") as temp_name:
            workspace = Path(temp_name)
            for file_index, (relative, source_path) in enumerate(exec_files):
                rows_path = workspace / f"exec-{file_index:04d}.jsonl"
                try:
                    report = _run_host(["malie-extract", str(source_path), str(rows_path)])
                    rows = _read_jsonl(rows_path)
                    if report.get("rows") is not None and int(report["rows"]) != len(rows):
                        raise ValueError("The Malie host row count did not match its JSONL output.")
                except Exception as exc:
                    failures.append(f"{relative}: {exc}")
                    continue

                for row_number, row in enumerate(rows):
                    kind = row.get("kind")
                    index = row.get("index")
                    source = row.get("source")
                    context = row.get("context") or "Malie script text"
                    tag = row.get("tag")
                    if (
                        kind not in ("dialogue", "data")
                        or not isinstance(index, int)
                        or index < 0
                        or not isinstance(source, str)
                        or not source.strip()
                    ):
                        raise ValueError(
                            f"Malformed Malie extraction row {row_number + 1} in {relative}."
                        )
                    locator: list[Any] = ["malie-vm", relative, kind, index]
                    if kind == "data":
                        if tag not in ("Name", "Select"):
                            raise ValueError(f"Unexpected Malie data-string role in {relative}.")
                        locator.append(tag)
                    entries.append(TranslationEntry.build(
                        source,
                        relative,
                        locator,
                        str(context),
                    ))

        if failures:
            if not entries:
                raise RuntimeError("No Malie EXEC resources passed validation:\n\n" + "\n".join(failures))
            raise RuntimeError(
                "Some Malie EXEC resources could not be parsed, so KotoBridge stopped rather than silently "
                "omitting script files:\n\n" + "\n".join(failures)
            )
        if not entries:
            raise ValueError("The Malie EXEC resources passed parsing but contained no translatable dialogue, names, or choices.")
        return entries

    def _stage_changed_execs(
        self, root: Path, output: Path, entries: list[TranslationEntry]
    ) -> list[str]:
        game_root = root.expanduser().resolve()
        output = output.expanduser().resolve()
        if output == game_root or game_root in output.parents:
            raise ValueError("Choose a Malie patch staging folder outside the original game folder.")
        if output.exists() and any(output.iterdir()):
            raise FileExistsError(f"Malie patch staging folder must be empty: {output}")

        grouped: dict[str, list[tuple[TranslationEntry, str, int, str | None]]] = {}
        for entry in entries:
            if not entry.target.strip():
                continue
            relative, kind, index, tag = _validate_locator(entry)
            validate_protected_tokens(entry.source, entry.target)
            grouped.setdefault(relative, []).append((entry, kind, index, tag))

        if not grouped:
            raise ValueError("There are no translated Malie dialogue, name, or choice rows to export.")

        available = {relative: path for relative, path in self._exec_files(game_root)}
        missing = sorted(set(grouped) - set(available))
        if missing:
            raise ValueError(
                "The Malie source EXEC file list changed since extraction: " + ", ".join(missing[:12])
            )

        output.mkdir(parents=True, exist_ok=True)
        written: list[str] = []
        with tempfile.TemporaryDirectory(prefix="kotobridge-malie-insert-") as temp_name:
            workspace = Path(temp_name)
            for file_index, (relative, group) in enumerate(sorted(grouped.items())):
                source_path = _safe_game_file(game_root, relative)
                rows_path = workspace / f"exec-{file_index:04d}.jsonl"
                output_path = output.joinpath(*PurePosixPath(relative).parts)
                output_path.parent.mkdir(parents=True, exist_ok=True)

                rows: list[dict[str, Any]] = []
                seen: set[tuple[str, int]] = set()
                for entry, kind, index, tag in group:
                    key = (kind, index)
                    if key in seen:
                        raise ValueError(f"Duplicate Malie translation locator in {relative}: {key}.")
                    seen.add(key)
                    item: dict[str, Any] = {
                        "kind": kind,
                        "index": index,
                        "source": entry.source,
                        "target": entry.target,
                    }
                    if tag is not None:
                        item["tag"] = tag
                    rows.append(item)

                rows_path.write_text(
                    "".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n" for item in rows),
                    encoding="utf-8",
                )
                report = _run_host([
                    "malie-insert", str(source_path), str(rows_path), str(output_path)
                ])
                if int(report.get("rows_applied", -1)) != len(rows):
                    raise RuntimeError(f"The Malie host applied an unexpected number of rows for {relative}.")
                if not output_path.is_file() or output_path.is_symlink():
                    raise RuntimeError(f"The Malie host did not create a regular staged EXEC file: {relative}.")
                written.append(relative)

        if not written:
            raise ValueError("No changed Malie EXEC files were staged.")
        return written

    def export(
        self, root: Path, output: Path, entries: list[TranslationEntry], target_language: str
    ) -> None:
        game_root = root.expanduser().resolve()
        destination = output.expanduser().resolve()
        if destination == game_root or game_root in destination.parents or destination in game_root.parents:
            raise ValueError("Choose a translated-copy folder separate from (and not above) the original game folder.")
        if destination.exists():
            raise FileExistsError(f"Translated game folder already exists: {destination}")

        with tempfile.TemporaryDirectory(prefix="kotobridge-malie-copy-") as temp_name:
            staging = Path(temp_name) / "changed-execs"
            changed = self._stage_changed_execs(game_root, staging, entries)
            shutil.copytree(game_root, destination)
            for relative in changed:
                source_file = staging.joinpath(*PurePosixPath(relative).parts)
                target_file = destination.joinpath(*PurePosixPath(relative).parts)
                target_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_file, target_file)

    def export_patch_files(
        self, root: Path, output: Path, entries: list[TranslationEntry], target_language: str
    ) -> list[str]:
        return self._stage_changed_execs(root, output, entries)
