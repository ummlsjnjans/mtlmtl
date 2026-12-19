from __future__ import annotations

import struct
from pathlib import Path

from kotobridge.engines.malie import MalieAdapter, _validate_locator


def _make_v4_exec(text: str) -> bytes:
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
    code = text.encode("utf-16le") + b"\x00\x00"
    return header + bytes(records) + struct.pack("<I", len(vm_data)) + vm_data + struct.pack("<I", len(code)) + code


def test_adapter_routes_v4_exec_to_fixed_offset_locators(tmp_path: Path) -> None:
    source = tmp_path / "exec.dat"
    source.write_bytes(_make_v4_exec("これはテストです。"))

    adapter = MalieAdapter.__new__(MalieAdapter)
    entries = adapter._parse_exec_to_entries(
        source,
        "data/system/exec.dat",
        ["malie-vm", "data/system/exec.dat"],
        workspace=tmp_path,
        file_index=0,
    )

    assert len(entries) == 1
    entry = entries[0]
    assert entry.locator is not None
    assert entry.locator[:4] == ["malie-vm-v4", "data/system/exec.dat", "string_slot", 0]
    locator = _validate_locator(entry)
    assert locator[0] == "malie-vm-v4"
    assert locator[1] == "data/system/exec.dat"
    assert locator[3] == "string_slot"
    assert isinstance(locator[6], int) and locator[6] >= 0
    assert isinstance(locator[7], int) and locator[7] >= 2
