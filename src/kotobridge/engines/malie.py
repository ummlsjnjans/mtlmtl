from __future__ import annotations

from pathlib import Path

from kotobridge.engines.base import EngineAdapter
from kotobridge.engines.malie_probe import inspect_malie_game_folder
from kotobridge.models import TranslationEntry


class MalieAdapter(EngineAdapter):
    """Read-only Malie System detection; patch writing stays gated."""

    engine_id = "malie"
    display_name = "Malie System"

    @classmethod
    def detect(cls, root: Path) -> bool:
        return inspect_malie_game_folder(root).engine == "Malie System"

    def extract(self, root: Path) -> list[TranslationEntry]:
        info = inspect_malie_game_folder(root)
        if info.engine != "Malie System":
            raise ValueError("The selected folder does not appear to contain a Malie System game.")

        details = [
            "KotoBridge identified Malie System from PE metadata, imports and embedded markers.",
            "Extraction/rebuilding is disabled until the exact game's archive and EXEC resources pass a round-trip test.",
            "Do not replace data archives by hand; formats, profiles and script layouts vary by game edition.",
        ]
        if info.data_archives:
            details.append("Likely archives: " + ", ".join(info.data_archives[:12]))
        if info.loose_exec_files:
            details.append("Loose EXEC candidates: " + ", ".join(info.loose_exec_files[:12]))
        details.append(
            "A separate project lists Kami no Yu as an expected compatibility target: "
            "https://github.com/raavqs/malie-tool"
        )
        details.append(
            "Provide a copy of the game's data folder or at least one LIB/LIBP/LIBU/EXEC resource for format validation."
        )
        raise ValueError("\n\n".join(details))

    def export(
        self, root: Path, output: Path, entries: list[TranslationEntry], target_language: str
    ) -> None:
        raise NotImplementedError(
            "Malie patch writing is disabled pending a validated extraction/reinsertion round trip."
        )

    def export_patch_files(
        self, root: Path, output: Path, entries: list[TranslationEntry], target_language: str
    ) -> list[str]:
        raise NotImplementedError(
            "Malie patch writing is disabled pending a validated extraction/reinsertion round trip."
        )
