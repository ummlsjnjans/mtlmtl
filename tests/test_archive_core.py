from __future__ import annotations

import os
import zipfile
from pathlib import Path

import pytest

from kotobridge import archive_core


def make_zip(path: Path, files: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def test_archive_core_inspects_zip_without_a_helper_process(tmp_path: Path):
    archive = make_zip(
        tmp_path / "game.zip",
        {
            "data/scenario/001.ks": b"*start\nHello",
            "system/exec.dat": b"not a Malie fixture",
        },
    )

    report = archive_core.inspect_archive(archive)

    assert report["success"] is True
    assert report["provider"].startswith("KotoBridge ArchiveCore")
    assert report["format"]["tag"] == "ZIP"
    assert report["entry_count"] == 2
    assert {row["name"] for row in report["entries"]} == {
        "data/scenario/001.ks",
        "system/exec.dat",
    }


def test_archive_core_extracts_only_selected_zip_entries(tmp_path: Path):
    archive = make_zip(
        tmp_path / "game.zip",
        {
            "data/scenario/001.ks": "*start\nこんにちは".encode("utf-8"),
            "voice/001.ogg": b"voice bytes",
        },
    )
    output = tmp_path / "selected"

    result = archive_core.extract_selected(
        archive, output, ["data/scenario/001.ks"]
    )

    assert result["files_extracted"] == 1
    assert result["total_bytes"] == len("*start\nこんにちは".encode("utf-8"))
    assert (output / "data" / "scenario" / "001.ks").read_bytes() == "*start\nこんにちは".encode("utf-8")
    assert not (output / "voice" / "001.ogg").exists()


def test_archive_core_rejects_zip_path_traversal(tmp_path: Path):
    archive = make_zip(tmp_path / "bad.zip", {"../outside.txt": b"bad"})

    with pytest.raises(archive_core.ArchiveCoreError, match="Unsafe archive entry"):
        archive_core.inspect_archive(archive)


def test_archive_core_rejects_duplicate_zip_entries(tmp_path: Path):
    archive = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("script.ks", b"one")
        handle.writestr("SCRIPT.KS", b"two")

    with pytest.raises(archive_core.ArchiveCoreError, match="duplicate entry"):
        archive_core.inspect_archive(archive)


def test_unknown_dat_does_not_get_misidentified_by_extension(tmp_path: Path):
    archive = tmp_path / "data1.dat"
    archive.write_bytes(b"not a known archive signature")

    with pytest.raises(archive_core.ArchiveCoreError, match="No in-process KotoBridge archive reader"):
        archive_core.inspect_archive(archive)


def test_windows_ci_builds_and_loads_the_rust_extension():
    if os.environ.get("KOTOBRIDGE_REQUIRE_RUST_ARCHIVE") == "1":
        assert archive_core.native_accelerator_available()
        assert archive_core._archive_native.IMPLEMENTATION == "Rust / in-process"



def test_archive_core_rejects_symlinked_output_directory(tmp_path: Path):
    archive = make_zip(tmp_path / "game.zip", {"script.ks": b"*start\\nhello"})
    real_output = tmp_path / "real-output"
    real_output.mkdir()
    linked_output = tmp_path / "linked-output"
    try:
        linked_output.symlink_to(real_output, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlinks are unavailable on this runner.")

    with pytest.raises(archive_core.ArchiveCoreError, match="symbolic link"):
        archive_core.extract_selected(archive, linked_output, ["script.ks"])

    assert list(real_output.iterdir()) == []
