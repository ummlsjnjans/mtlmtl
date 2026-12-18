import json
from pathlib import Path

from kotobridge.engines.vntextpatch import (
    VnTextPatchAdapter,
    _entries_from_jsonl,
    _write_jsonl,
    _load_jsonl,
)


def test_vntextpatch_detects_distinctive_engine_files(tmp_path: Path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "scenario.ws2").write_bytes(b"not parsed during detection")
    assert VnTextPatchAdapter.detect(tmp_path)


def test_vntextpatch_jsonl_maps_character_names_and_messages(tmp_path: Path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    file = scripts / "chapter01.jsonl"
    _write_jsonl(file, [
        {"name": "美咲", "message": "おはよう！"},
        {"names": ["蓮", "葵"], "message": "行こう。"},
        {"message": "……"},
    ])
    entries = _entries_from_jsonl(scripts)
    assert [entry.source for entry in entries] == ["美咲", "おはよう！", "蓮", "葵", "行こう。", "……"]
    assert entries[0].locator == ["vntp", 0, "name"]
    assert entries[3].locator == ["vntp", 1, "names", 1]
    assert entries[-1].locator == ["vntp", 2, "message"]


def test_vntextpatch_jsonl_read_write_preserves_utf8(tmp_path: Path):
    path = tmp_path / "chapter.jsonl"
    expected = [{"name": "美咲", "message": "こんにちは"}]
    _write_jsonl(path, expected)
    assert _load_jsonl(path) == expected
    raw = path.read_text(encoding="utf-8")
    assert "美咲" in raw and "こんにちは" in raw


def test_vntextpatch_adapter_extract_and_export_roundtrip(tmp_path: Path, monkeypatch):
    import kotobridge.engines.vntextpatch as vntp

    game = tmp_path / "game"
    game.mkdir()
    source_script = game / "scenario.ws2"
    source_script.write_bytes(b"test scenario")

    monkeypatch.setattr(vntp, "find_vntextpatch_command", lambda: ["fake-vntextpatch"])

    def fake_run_tool(command, args, *, cwd, timeout=1200):
        if args[0] == "extractlocal":
            source_root = Path(args[1])
            scripts_root = Path(args[2])
            assert (source_root / "scenario.ws2").is_file()
            _write_jsonl(scripts_root / "scenario.jsonl", [
                {"name": "美咲", "message": "こんにちは！"},
            ])
        elif args[0] == "insertlocal":
            scripts_root = Path(args[2])
            patched_root = Path(args[3])
            rows = _load_jsonl(scripts_root / "scenario.jsonl")
            patched_root.mkdir(parents=True)
            (patched_root / "scenario.ws2").write_text(rows[0]["message"], encoding="utf-8")
        else:
            raise AssertionError(f"Unexpected command: {args[0]}")

    monkeypatch.setattr(vntp, "_run_tool", fake_run_tool)
    adapter = VnTextPatchAdapter()
    entries = adapter.extract(game)
    assert [entry.source for entry in entries] == ["美咲", "こんにちは！"]
    assert entries[1].context == "Dialogue · Speaker: 美咲"
    entries[0].target = "Misaki"
    entries[1].target = "Hello!"

    output = tmp_path / "translated-copy"
    adapter.export(game, output, entries, "EN-US")
    assert (output / "scenario.ws2").read_text(encoding="utf-8") == "Hello!"
    assert source_script.read_bytes() == b"test scenario"


def test_vntextpatch_detect_avoids_ambiguous_map_only_folder(tmp_path: Path):
    (tmp_path / "level.map").write_bytes(b"not a vn scenario")
    assert not VnTextPatchAdapter.detect(tmp_path)


def test_vntextpatch_copy_keeps_game_root_clean(tmp_path: Path):
    from kotobridge.engines.vntextpatch import _copy_scenario_sources

    game = tmp_path / "game"
    (game / "data").mkdir(parents=True)
    (game / "data" / "script.ws2").write_bytes(b"script")
    (game / "game.exe").write_bytes(b"exe")
    (game / "bg.png").write_bytes(b"image")
    staging = tmp_path / "scenario-only"
    count = _copy_scenario_sources(game, staging)
    assert count == 1
    assert (staging / "data" / "script.ws2").read_bytes() == b"script"
    assert not (staging / "game.exe").exists()
    assert not (staging / "bg.png").exists()


def test_vntextpatch_refuses_xp3_archive_even_with_loose_ks(tmp_path: Path, monkeypatch):
    import pytest
    import kotobridge.engines.vntextpatch as vntp

    game = tmp_path / "game"
    (game / "scenario").mkdir(parents=True)
    (game / "scenario" / "start.ks").write_text("こんにちは", encoding="utf-8")
    (game / "data").mkdir()
    (game / "data" / "data.xp3").write_bytes(b"archive")
    monkeypatch.setattr(vntp, "find_vntextpatch_command", lambda: ["fake-vntextpatch"])
    with pytest.raises(ValueError, match="does not unpack or repack XP3"):
        VnTextPatchAdapter().extract(game)


def test_vntextpatch_detects_softpal_script_src(tmp_path: Path):
    (tmp_path / "script.src").write_bytes(b"softpal scenario")
    (tmp_path / "text.dat").write_bytes(b"strings")
    (tmp_path / "point.dat").write_bytes(b"offsets")
    assert VnTextPatchAdapter.detect(tmp_path)


def test_vntextpatch_detector_skips_large_asset_dirs(tmp_path: Path):
    assets = tmp_path / "voice"
    assets.mkdir()
    (assets / "voice.s").write_bytes(b"audio data")
    scenario = tmp_path / "scenario"
    scenario.mkdir()
    (scenario / "scene.ws2").write_bytes(b"scenario")
    assert VnTextPatchAdapter.detect(tmp_path)


def test_vntextpatch_patch_export_stages_only_rebuilt_script_files(tmp_path: Path, monkeypatch):
    import kotobridge.engines.vntextpatch as vntp

    game = tmp_path / "game"
    game.mkdir()
    (game / "scenario.ws2").write_bytes(b"original scenario")
    (game / "background.png").write_bytes(b"image")
    monkeypatch.setattr(vntp, "find_vntextpatch_command", lambda: ["fake-vntextpatch"])

    def fake_run_tool(command, args, *, cwd, timeout=1200):
        if args[0] == "extractlocal":
            scripts = Path(args[2])
            _write_jsonl(scripts / "scenario.jsonl", [{"message": "こんにちは"}])
        elif args[0] == "insertlocal":
            scripts = Path(args[2])
            output = Path(args[3])
            rows = _load_jsonl(scripts / "scenario.jsonl")
            output.mkdir(parents=True)
            (output / "scenario.ws2").write_text(rows[0]["message"], encoding="utf-8")
        else:
            raise AssertionError(args)

    monkeypatch.setattr(vntp, "_run_tool", fake_run_tool)
    adapter = VnTextPatchAdapter()
    entries = adapter.extract(game)
    entries[0].target = "Hello"
    staging = tmp_path / "patch-stage"

    written = adapter.export_patch_files(game, staging, entries, "EN-US")

    assert written == ["scenario.ws2"]
    assert (staging / "scenario.ws2").read_text(encoding="utf-8") == "Hello"
    assert not (staging / "background.png").exists()
    assert (game / "scenario.ws2").read_bytes() == b"original scenario"
