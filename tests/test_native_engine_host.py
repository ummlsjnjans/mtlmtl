import os
from pathlib import Path

import pytest

from kotobridge.engines.native_engine import (
    _host_executable,
    get_native_engine,
)


@pytest.mark.skipif(os.name != "nt", reason="The bundled native engine host is a Windows executable.")
def test_bundled_engine_host_extracts_and_reinserts_plain_tjs(tmp_path: Path):
    try:
        _host_executable()
    except RuntimeError:
        pytest.skip("The self-contained engine host has not been published in this source checkout.")

    game = tmp_path / "TJS test game"
    game.mkdir()
    source = game / "scene.tjs"
    original_text = 'var message = "こんにちは";\n'
    source.write_bytes(original_text.encode("cp932"))

    adapter = get_native_engine(game, "kirikiri-tjs")
    entries = adapter.extract(game)

    assert len(entries) == 1
    assert entries[0].source == "こんにちは"
    assert entries[0].file == "scene.tjs"
    entries[0].target = "Hello from KotoBridge"

    staging = tmp_path / "patch-stage"
    written = adapter.export_patch_files(game, staging, entries, "EN-US")

    assert written == ["scene.tjs"]
    assert (staging / "scene.tjs").read_bytes().decode("cp932") == (
        'var message = "Hello from KotoBridge";\n'
    )
    # The extraction and native reinsertion pipeline must leave the source
    # installation untouched.
    assert source.read_bytes() == original_text.encode("cp932")
