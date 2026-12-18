from __future__ import annotations

import codecs
import shutil
from pathlib import Path, PureWindowsPath

from kotobridge.engines.base import EngineAdapter
from kotobridge.models import TranslationEntry
from kotobridge.placeholders import validate_protected_tokens


def _read_script(path: Path) -> tuple[str, str, str]:
    raw = path.read_bytes()
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig"), "utf-8-sig", "utf-8-sig"
    if raw.startswith(codecs.BOM_UTF16_LE):
        return raw.decode("utf-16"), "utf-16", "utf-16"
    if raw.startswith(codecs.BOM_UTF16_BE):
        return raw.decode("utf-16"), "utf-16", "utf-16"
    for encoding in ("utf-8", "cp932", "gbk"):
        try:
            return raw.decode(encoding), encoding, encoding
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Could not safely identify the text encoding of {path.name}.")


def _has_visible_text(line: str) -> bool:
    """True when a KAG line has text outside [tag] control segments."""
    outside = []
    in_tag = False
    for char in line:
        if char == "[":
            in_tag = True
            continue
        if char == "]" and in_tag:
            in_tag = False
            continue
        if not in_tag:
            outside.append(char)
    visible = "".join(outside).strip()
    return any(ch.isalnum() or "\u3040" <= ch <= "\u30ff" or "\u3400" <= ch <= "\u9fff" for ch in visible)


class KagAdapter(EngineAdapter):
    engine_id = "kirikiri-kag-loose"
    display_name = "Kirikiri / KAG (loose .ks scripts)"

    @classmethod
    def _script_files(cls, root: Path) -> list[Path]:
        preferred = [root / "data" / "scenario", root / "scenario", root / "Scenario"]
        files: list[Path] = []
        for folder in preferred:
            if folder.is_dir():
                files.extend(folder.rglob("*.ks"))
        if not files:
            # Some games put loose KAG scripts directly in a Scripts/ folder.
            for folder in (root / "Scripts", root / "scripts"):
                if folder.is_dir():
                    files.extend(folder.rglob("*.ks"))
        return sorted(set(p for p in files if p.is_file()))

    @classmethod
    def _has_xp3(cls, root: Path) -> bool:
        # Check the common archive locations without traversing every asset
        # directory in a potentially multi-gigabyte game installation.
        data_dir = root / "data"
        return any(root.glob("*.xp3")) or (
            data_dir.is_dir() and any(data_dir.glob("*.xp3"))
        )

    @classmethod
    def detect(cls, root: Path) -> bool:
        # Let the more specific Tyrano adapter claim TyranoBuilder project layouts.
        if (root / "tyrano" / "tyrano.js").is_file():
            return False
        # A packed XP3 takes precedence over loose scripts in many games. Until
        # the archive adapter is enabled, do not claim that such a game is patchable.
        if cls._has_xp3(root):
            return False
        return bool(cls._script_files(root))

    def extract(self, root: Path) -> list[TranslationEntry]:
        files = self._script_files(root)
        if not files:
            raise ValueError("No loose KAG .ks scenario scripts were found.")
        entries: list[TranslationEntry] = []
        for path in files:
            text, encoding, _ = _read_script(path)
            rel = path.relative_to(root).as_posix()
            in_script_block = False
            speaker = ""
            for line_no, line in enumerate(text.splitlines()):
                stripped = line.strip()
                lower = stripped.lower()
                if "[iscript" in lower:
                    in_script_block = True
                if in_script_block:
                    if "[endscript" in lower:
                        in_script_block = False
                    continue
                if not stripped or stripped.startswith((";", "//", "*", "@")):
                    continue
                if stripped.startswith("#") and "[" not in stripped:
                    speaker = stripped[1:].strip()
                    continue
                if not _has_visible_text(line):
                    continue
                entries.append(TranslationEntry.build(
                    line, rel, ["kag-line", line_no],
                    f"KAG dialogue{(' · ' + speaker) if speaker else ''} · {encoding}"
                ))
        if not entries:
            raise ValueError("KAG files were found, but no dialogue lines outside tags were detected.")
        return entries

    def _build_patched_scripts(self, root: Path, entries: list[TranslationEntry]) -> dict[str, bytes]:
        if self._has_xp3(root):
            raise ValueError(
                "This game has XP3 archives. Loose .ks edits may be ignored because the game loads archived scripts first. "
                "XP3 extraction/repacking is not yet enabled for this engine adapter."
            )
        updates: dict[str, list[TranslationEntry]] = {}
        for entry in entries:
            if entry.target.strip() and entry.locator and entry.locator[0] == "kag-line":
                rel_path = Path(entry.file)
                windows_path = PureWindowsPath(entry.file)
                if (
                    rel_path.is_absolute() or windows_path.is_absolute() or windows_path.drive
                    or ".." in rel_path.parts or ".." in windows_path.parts
                    or "\\" in entry.file
                ):
                    raise ValueError(f"Unsafe KAG source path: {entry.file}.")
                updates.setdefault(rel_path.as_posix(), []).append(entry)
        if not updates:
            raise ValueError("There are no translated KAG dialogue lines to export.")

        patched: dict[str, bytes] = {}
        for rel, file_entries in updates.items():
            src = root
            for component in Path(rel).parts:
                src = src / component
                if src.is_symlink():
                    raise ValueError(f"KAG source path contains a symbolic link: {rel}.")
            if not src.is_file():
                raise ValueError(f"KAG source file disappeared: {rel}")
            original, _encoding, write_encoding = _read_script(src)
            lines = original.splitlines(keepends=True)
            by_line = {int(item.locator[1]): item for item in file_entries}
            for line_no, entry in by_line.items():
                if line_no < 0 or line_no >= len(lines):
                    raise ValueError(f"Source changed since extraction: {rel}:{line_no + 1}")
                old = lines[line_no]
                old_body = old.rstrip("\r\n")
                if old_body != entry.source:
                    raise ValueError(f"Source text changed since extraction: {rel}:{line_no + 1}")
                if "\n" in entry.target or "\r" in entry.target:
                    raise ValueError(f"A KAG translation must stay on one script line: {rel}:{line_no + 1}")
                validate_protected_tokens(entry.source, entry.target)
                if entry.target.lstrip().startswith(("*", "@", ";")) and not entry.source.lstrip().startswith(("*", "@", ";")):
                    raise ValueError(f"The translation starts with a KAG command marker: {rel}:{line_no + 1}")
                newline = old[len(old_body):]
                lines[line_no] = entry.target + newline
            # Strict encoding: never silently replace characters the engine cannot store.
            try:
                patched[rel] = "".join(lines).encode(write_encoding, errors="strict")
            except UnicodeEncodeError as exc:
                raise ValueError(
                    f"The translation for {rel} contains characters that cannot be represented in {write_encoding}. "
                    "Choose a compatible English font/encoding strategy before exporting."
                ) from exc
        return patched

    @staticmethod
    def _write_patched_scripts(output: Path, patched: dict[str, bytes]) -> list[str]:
        written: list[str] = []
        for rel, content in patched.items():
            destination = output / Path(rel)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            written.append(rel)
        return written

    def export(self, root: Path, output: Path, entries: list[TranslationEntry], target_language: str) -> None:
        source = root.resolve()
        destination = output.resolve()
        if destination == source or source in destination.parents or destination in source.parents:
            raise ValueError("Choose an output folder separate from (and not above) the original game folder.")
        if destination.exists():
            raise FileExistsError(f"Output folder already exists: {destination}")
        shutil.copytree(source, destination)
        patched = self._build_patched_scripts(source, entries)
        self._write_patched_scripts(destination, patched)

    def export_patch_files(
        self, root: Path, output: Path, entries: list[TranslationEntry], target_language: str
    ) -> list[str]:
        source = root.resolve()
        destination = output.resolve()
        if destination == source or source in destination.parents or destination in source.parents:
            raise ValueError("Choose a patch staging folder separate from the original game folder.")
        if destination.exists():
            raise FileExistsError(f"Patch staging folder already exists: {destination}")
        destination.mkdir(parents=True)
        patched = self._build_patched_scripts(source, entries)
        written = self._write_patched_scripts(destination, patched)
        if not written:
            raise ValueError("There are no translated KAG dialogue lines to export.")
        return written
