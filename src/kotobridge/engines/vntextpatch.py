from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from kotobridge.engines.base import EngineAdapter
from kotobridge.models import TranslationEntry
from kotobridge.placeholders import validate_protected_tokens

# Distinctive extensions handled by the optional MIT-licensed VNTextPatch-net8
# backend. Ambiguous formats such as .bin and .txt are intentionally excluded
# from automatic detection; they require an explicit format selection.
_SUPPORTED_EXTENSIONS = {
    ".ws2",   # AdvHD
    ".asb", ".ast",  # Artemis
    ".ks",    # Kirikiri KAG scripts
    ".cst",   # CatSystem2
    ".a0",    # Cyberworks C,system
    ".mjo",   # Majiro
    ".sc",    # Musica
    ".nut",   # Mware
    ".msc",   # Propeller / Stuff Script
    ".hst",   # ShSystem
    ".mes", ".map",  # Silky's / AI6WIN (auto-detection requires a pair)
    ".s",     # Qlie
    ".spt", ".nnn",  # SystemNNN
    ".srp",   # TmrHiroAdvSystem
    ".ybn",   # YU-RIS
}
def find_vntextpatch_command() -> list[str] | None:
    """Find VNTextPatch without downloading or executing an installer."""
    configured = os.environ.get("KOTOBRIDGE_VNTPATH", "").strip()
    if configured:
        candidate = Path(configured.strip('"'))
        if candidate.is_file():
            if candidate.suffix.lower() == ".dll":
                dotnet = shutil.which("dotnet")
                return [dotnet, str(candidate)] if dotnet else None
            return [str(candidate)]
        # Allow an explicitly configured command such as: dotnet /path/tool.dll
        import shlex
        parts = shlex.split(configured, posix=os.name != "nt")
        return parts or None

    for name in ("VNTextPatch", "VNTextPatch.exe"):
        located = shutil.which(name)
        if located:
            return [located]

    roots: list[Path] = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        roots.append(Path(local_app_data) / "Programs" / "VNTextPatch")
    roots.extend([
        Path.home() / ".local" / "opt" / "VNTextPatch",
        Path.home() / ".local" / "bin",
    ])
    candidates: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for pattern in ("VNTextPatch.exe", "VNTextPatch"):
            candidates.extend(root.glob(f"*/{pattern}"))
            direct = root / pattern
            if direct.is_file():
                candidates.append(direct)
    candidates = [p for p in candidates if p.is_file()]
    if not candidates:
        return None
    candidate = sorted(candidates, key=lambda p: (p.stat().st_mtime, str(p)), reverse=True)[0]
    return [str(candidate)]


def _safe_relative(root: Path, candidate: Path) -> str:
    relative = candidate.resolve().relative_to(root.resolve())
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("A VNTextPatch script path escaped its temporary directory.")
    return relative.as_posix()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"{path.name}:{line_no} is not a JSON object.")
            rows.append(value)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not parse VNTextPatch JSONL file {path.name}: {exc}") from exc
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
            stream.write("\n")


def _entries_from_jsonl(scripts_root: Path) -> list[TranslationEntry]:
    entries: list[TranslationEntry] = []
    script_files = sorted(p for p in scripts_root.rglob("*.jsonl") if p.is_file())
    for script_path in script_files:
        rel = _safe_relative(scripts_root, script_path)
        for row_index, row in enumerate(_load_jsonl(script_path)):
            name = row.get("name")
            names = row.get("names")
            message = row.get("message")
            speaker_names: list[str] = []
            if isinstance(name, str) and name.strip():
                speaker_names.append(name)
                entries.append(TranslationEntry.build(
                    name, rel, ["vntp", row_index, "name"], "Character name"
                ))
            elif isinstance(names, list):
                for name_index, item in enumerate(names):
                    if isinstance(item, str) and item.strip():
                        speaker_names.append(item)
                        entries.append(TranslationEntry.build(
                            item, rel, ["vntp", row_index, "names", name_index], "Character name"
                        ))
            if isinstance(message, str) and message.strip():
                dialogue_context = "Dialogue"
                if speaker_names:
                    dialogue_context += " · Speaker: " + " / ".join(speaker_names)
                entries.append(TranslationEntry.build(
                    message, rel, ["vntp", row_index, "message"], dialogue_context
                ))
    return entries


def _copy_scenario_sources(game_root: Path, staging_root: Path) -> int:
    """Copy only scenario/script files into the backend's clean input folder."""
    files = [
        p for p in game_root.rglob("*")
        if p.is_file()
        and not p.is_symlink()
        and (
            p.suffix.lower() in _SUPPORTED_EXTENSIONS
            or p.name.casefold() == "message.dat"
            or p.name.casefold() == "script.src"
        )
    ]
    names = {p.name.casefold() for p in files}
    if "script.src" in names:
        # Softpal requires these two companion tables next to script.src.
        files.extend(
            p for p in game_root.rglob("*")
            if p.is_file() and not p.is_symlink() and p.name.casefold() in {"text.dat", "point.dat"}
        )
    if any(p.suffix.lower() == ".ybn" for p in files):
        files.extend(
            p for p in game_root.rglob("*.yscfg") if p.is_file() and not p.is_symlink()
        )

    unique_files = sorted(set(files))
    if not unique_files:
        raise ValueError("No recognized VNTextPatch script files were found in this game folder.")
    for source in unique_files:
        relative = source.relative_to(game_root)
        target = staging_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return len(unique_files)


def _run_tool(command: list[str], args: list[str], *, cwd: Path, timeout: int = 1200) -> None:
    try:
        result = subprocess.run(
            [*command, *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("VNTextPatch could not be started. Check its executable path.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("VNTextPatch timed out. No original game files were changed.") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "No diagnostic output.").strip()
        raise RuntimeError(
            f"VNTextPatch failed with exit code {result.returncode}.\n\n{detail[-5000:]}"
        )


class VnTextPatchAdapter(EngineAdapter):
    """Optional multi-engine adapter backed by VNTextPatch-net8's JSONL mode.

    KotoBridge owns the translation/editor/project workflow. VNTextPatch is an
    independently installed, MIT-licensed parser/reinserter for engines that do
    not yet have a native adapter here.
    """

    engine_id = "vntextpatch-net8"
    display_name = "Additional VN engines (VNTextPatch backend)"

    @classmethod
    def detect(cls, root: Path) -> bool:
        if not root.is_dir():
            return False
        # Existing native adapters take precedence for these layouts.
        game_dir = root / "game"
        if game_dir.is_dir() and (any(game_dir.rglob("*.rpy")) or any(game_dir.rglob("*.rpyc"))):
            return False

        # Walk directory names only and stop as soon as a distinctive script
        # signature appears. Skip common bulk-asset folders so a multi-GB game
        # does not require an exhaustive recursive file listing merely to open.
        asset_dirs = {
            "bg", "background", "backgrounds", "bgm", "cg", "char", "character",
            "characters", "cache", "effect", "effects", "font", "fonts", "image",
            "images", "movie", "movies", "music", "se", "sound", "sounds",
            "voice", "voices", "video", "videos", "savedata", "save", "node_modules",
            ".git",
        }
        seen_map = False
        seen_mes = False
        for current, directories, filenames in os.walk(root, followlinks=False):
            directories[:] = [name for name in directories if name.casefold() not in asset_dirs]
            for filename in filenames:
                lowered = filename.casefold()
                suffix = Path(lowered).suffix
                if lowered == "message.dat" or lowered == "script.src":
                    return True
                if suffix == ".map":
                    seen_map = True
                elif suffix == ".mes":
                    seen_mes = True
                elif suffix in _SUPPORTED_EXTENSIONS:
                    return True
                if seen_map and seen_mes:
                    return True
        return False

    def _require_tool(self) -> list[str]:
        command = find_vntextpatch_command()
        if not command:
            raise RuntimeError(
                "This game looks like a VNTextPatch-compatible engine, but VNTextPatch is not installed.\n\n"
                "Install the free MIT-licensed VNTextPatch-net8 release, then restart KotoBridge. "
                "Alternatively set KOTOBRIDGE_VNTPATH to the VNTextPatch executable."
            )
        return command

    def _extract_to(self, root: Path, temp_root: Path) -> tuple[Path, Path]:
        has_xp3 = any(root.glob("*.xp3"))
        data_dir = root / "data"
        if data_dir.is_dir():
            has_xp3 = has_xp3 or any(data_dir.glob("*.xp3"))
        if has_xp3:
            raise ValueError(
                "This game contains a KiriKiri XP3 archive. KotoBridge does not unpack or repack XP3 files yet; "
                "loose-script extraction would risk creating a patch the game does not load."
            )
        command = self._require_tool()
        source_stage = temp_root / "scenario-source"
        scripts_stage = temp_root / "extracted-jsonl"
        source_stage.mkdir(parents=True, exist_ok=True)
        scripts_stage.mkdir(parents=True, exist_ok=True)
        _copy_scenario_sources(root, source_stage)
        _run_tool(command, ["extractlocal", str(source_stage), str(scripts_stage)], cwd=temp_root)
        if not any(scripts_stage.rglob("*.jsonl")):
            # A version explicitly configured for JSON instead of JSONL may have
            # written .json files; fail clearly rather than import unknown shape.
            raise ValueError(
                "VNTextPatch completed but produced no .jsonl files. "
                "Check that its output format is set to JSONL."
            )
        return source_stage, scripts_stage

    def extract(self, root: Path) -> list[TranslationEntry]:
        with tempfile.TemporaryDirectory(prefix="kotobridge-vntp-") as temp:
            _source, scripts = self._extract_to(root.resolve(), Path(temp))
            entries = _entries_from_jsonl(scripts)
        if not entries:
            raise ValueError(
                "VNTextPatch did not extract any dialogue or character names. "
                "Some games need a game-specific script parser or manual format selection."
            )
        return entries

    def _build_patched_scenarios(
        self, source: Path, temp: Path, entries: list[TranslationEntry]
    ) -> Path:
        source_stage, scripts_stage = self._extract_to(source, temp)
        updates: dict[str, list[TranslationEntry]] = {}
        for entry in entries:
            if entry.target.strip() and entry.locator and entry.locator[0] == "vntp":
                updates.setdefault(entry.file, []).append(entry)

        for relative_file, file_entries in updates.items():
            relative_path = Path(relative_file)
            if relative_path.is_absolute() or ".." in relative_path.parts:
                raise ValueError(f"Unsafe VNTextPatch JSONL path: {relative_file}.")
            script_path = (scripts_stage / relative_path).resolve()
            try:
                script_path.relative_to(scripts_stage.resolve())
            except ValueError as exc:
                raise ValueError("A translation entry refers outside the extracted script folder.") from exc
            if not script_path.is_file():
                raise ValueError(f"VNTextPatch extraction no longer contains {relative_file}.")
            rows = _load_jsonl(script_path)
            for entry in file_entries:
                locator = entry.locator or []
                if len(locator) < 3:
                    raise ValueError(f"Invalid VNTextPatch locator for {entry.file}.")
                row_index = int(locator[1])
                field = str(locator[2])
                if row_index < 0 or row_index >= len(rows):
                    raise ValueError(f"The source script changed since extraction: {relative_file}.")
                row = rows[row_index]
                if field == "names":
                    name_index = int(locator[3]) if len(locator) > 3 else -1
                    values = row.get("names")
                    if not isinstance(values, list) or name_index < 0 or name_index >= len(values):
                        raise ValueError(f"Character-name field changed since extraction: {relative_file}.")
                    current = values[name_index]
                    if current != entry.source:
                        raise ValueError(f"Source text changed since extraction: {relative_file}.")
                    validate_protected_tokens(entry.source, entry.target)
                    values[name_index] = entry.target
                else:
                    current = row.get(field)
                    if not isinstance(current, str) or current != entry.source:
                        raise ValueError(f"Source text changed since extraction: {relative_file}.")
                    validate_protected_tokens(entry.source, entry.target)
                    row[field] = entry.target
            _write_jsonl(script_path, rows)

        patch_stage = temp / "patched-scenarios"
        command = self._require_tool()
        _run_tool(
            command,
            ["insertlocal", str(source_stage), str(scripts_stage), str(patch_stage)],
            cwd=temp,
        )
        if not patch_stage.is_dir():
            raise RuntimeError("VNTextPatch reported success but did not create patched script files.")
        return patch_stage

    @staticmethod
    def _copy_patch_stage(patch_stage: Path, destination: Path) -> list[str]:
        written: list[str] = []
        for patched_file in sorted(patch_stage.rglob("*")):
            if not patched_file.is_file() or patched_file.is_symlink():
                continue
            relative = patched_file.relative_to(patch_stage)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("A patched VNTextPatch file escaped its staging folder.")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(patched_file, target)
            written.append(relative.as_posix())
        if not written:
            raise ValueError("VNTextPatch completed but produced no patched scenario files.")
        return written

    def export(self, root: Path, output: Path, entries: list[TranslationEntry], target_language: str) -> None:
        source = root.resolve()
        destination = output.resolve()
        if destination == source or source in destination.parents or destination in source.parents:
            raise ValueError("Choose an output folder separate from (and not above) the original game folder.")
        if destination.exists():
            raise FileExistsError(f"Output folder already exists: {destination}")
        with tempfile.TemporaryDirectory(prefix="kotobridge-vntp-export-") as temp_name:
            temp = Path(temp_name)
            patch_stage = self._build_patched_scenarios(source, temp, entries)
            shutil.copytree(source, destination)
            self._copy_patch_stage(patch_stage, destination)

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
        with tempfile.TemporaryDirectory(prefix="kotobridge-vntp-patch-") as temp_name:
            patch_stage = self._build_patched_scenarios(source, Path(temp_name), entries)
            return self._copy_patch_stage(patch_stage, destination)
