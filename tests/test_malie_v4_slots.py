from __future__ import annotations

import struct
from pathlib import Path

import pytest

from kotobridge.engines import malie_v4_slots


def _make_v4_exec(*strings: str) -> bytes:
    header = struct.pack("<8H", 0, 0, 0, 4, 0, 0, 0, 12)
    records = bytearray()
    for index in range(12):
        name = f"Builtin_{index}".encode("utf-16le") + b"\x00\x00"
        records.extend(b"\x00\x00\x01\x00\x00\x00")
        records.extend(struct.pack("<I", len(name) | 0x80000000))
        records.extend(name)
        records.extend(struct.pack("<I", 0x13 + index))
        records.extend(bytes(26))
    vm_data = bytes(32)
    code = b"\x00\x00".join(text.encode("utf-16le") for text in strings) + b"\x00\x00"
    return header + bytes(records) + struct.pack("<I", len(vm_data)) + vm_data + struct.pack("<I", len(code)) + code


def test_v4_exec_extracts_japanese_utf16_slots(tmp_path: Path) -> None:
    source = tmp_path / "exec.dat"
    source.write_bytes(_make_v4_exec("これはテストです。", "次の会話です"))

    rows = malie_v4_slots.extract_file(source)

    assert rows is not None
    assert [row["source"] for row in rows] == ["これはテストです。", "次の会話です"]
    assert all(row["kind"] == "string_slot" for row in rows)
    assert rows[0]["capacity"] == len(rows[0]["source"].encode("utf-16le")) + 2


def test_v4_exec_patches_shorter_text_without_shifting_offsets(tmp_path: Path) -> None:
    source = tmp_path / "exec.dat"
    output = tmp_path / "patched" / "exec.dat"
    original = _make_v4_exec("これはテストです。", "次の会話です")
    source.write_bytes(original)
    rows = malie_v4_slots.extract_file(source)
    assert rows is not None

    row = dict(rows[0], target="Hi")
    assert malie_v4_slots.patch_file(source, output, [row]) == 1

    patched = output.read_bytes()
    assert len(patched) == len(original)
    assert source.read_bytes() == original
    expected = "Hi".encode("utf-16le") + b"\x00\x00"
    assert patched[row["offset"]:row["offset"] + len(expected)] == expected


def test_v4_exec_rejects_translations_that_do_not_fit_original_slot(tmp_path: Path) -> None:
    source = tmp_path / "exec.dat"
    output = tmp_path / "patched.dat"
    source.write_bytes(_make_v4_exec("短い文"))
    rows = malie_v4_slots.extract_file(source)
    assert rows is not None

    row = dict(rows[0], target="This English translation is far too long.")
    with pytest.raises(ValueError, match="fixed byte slot"):
        malie_v4_slots.patch_file(source, output, [row])
    assert not output.exists()


def test_other_malie_exec_layouts_are_not_misidentified_as_v4(tmp_path: Path) -> None:
    source = tmp_path / "exec.dat"
    data = bytearray(_make_v4_exec("これはテストです。"))
    struct.pack_into("<H", data, 6, 3)
    source.write_bytes(data)

    assert malie_v4_slots.extract_file(source) is None
