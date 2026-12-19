from __future__ import annotations

import struct
import subprocess
from pathlib import Path

import pytest


_FUNCTION_NAMES = (
    "MALIE_END",
    "maliescenario",
    "_ms_message",
    "MALIE_NAME",
    "MALIE_LABLE",
    "tag",
    "FrameLayer_SendMessage",
    "System_GetResult",
)


def _make_minimal_exec(vm_data: bytes, string_offset: int = 0) -> bytes:
    output = bytearray()
    output.extend(struct.pack("<I", 0))  # variable count
    output.extend(struct.pack("<I", 0x3130))  # VM magic
    output.extend(struct.pack("<I", len(_FUNCTION_NAMES)))

    for function_id, name in enumerate(_FUNCTION_NAMES, start=1):
        encoded = name.encode("utf-16le") + b"\x00\x00"
        output.extend(struct.pack("<I", len(encoded) | 0x80000000))
        output.extend(encoded)
        output.extend(struct.pack("<III", function_id, 0, 0))

    label = "_index".encode("utf-16le") + b"\x00\x00"
    output.extend(struct.pack("<I", 1))
    output.extend(struct.pack("<I", len(label) | 0x80000000))
    output.extend(label)
    output.extend(struct.pack("<I", 0))

    output.extend(struct.pack("<I", len(vm_data)))
    output.extend(vm_data)

    # PUSH_STR_INT <relative VM_DATA offset>
    code = b"\x0C" + struct.pack("<I", string_offset)
    output.extend(struct.pack("<I", len(code)))
    output.extend(code)

    # Empty dialogue string index and payload.
    output.extend(struct.pack("<II", 0, 0))
    return bytes(output)


def _host_executable() -> Path:
    return Path(__file__).resolve().parents[1] / "build" / "native" / "KotoBridge.EngineHost.exe"


def _run_extract(tmp_path: Path, payload: bytes) -> subprocess.CompletedProcess[str]:
    host = _host_executable()
    if not host.is_file():
        pytest.skip("The bundled Windows EngineHost is available only in the Windows build workflow.")

    source = tmp_path / "synthetic-malie.exec"
    rows = tmp_path / "rows.jsonl"
    source.write_bytes(payload)
    return subprocess.run(
        [str(host), "malie-extract", str(source), str(rows)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_malie_vm_rejects_string_pointer_at_vm_data_end(tmp_path: Path) -> None:
    vm_data = "安全なテスト文字列".encode("utf-16le") + b"\x00\x00"
    result = _run_extract(tmp_path, _make_minimal_exec(vm_data, len(vm_data)))

    assert result.returncode != 0
    assert "outside the VM data region" in result.stdout + result.stderr


def test_malie_vm_rejects_unterminated_utf16_string_inside_vm_data(tmp_path: Path) -> None:
    vm_data = "安全なテスト文字列".encode("utf-16le")
    result = _run_extract(tmp_path, _make_minimal_exec(vm_data, 0))

    assert result.returncode != 0
    assert "no UTF-16 terminator inside the VM data region" in result.stdout + result.stderr


def test_malie_vm_keeps_valid_vm_data_string_and_round_trip(tmp_path: Path) -> None:
    vm_data = "安全なテスト文字列".encode("utf-16le") + b"\\x00\\x00"
    result = _run_extract(tmp_path, _make_minimal_exec(vm_data, 0))

    # The minimal fixture contains no dialogue/name/choice call, so extraction
    # intentionally ends after the parser's original-byte round-trip succeeds.
    assert result.returncode != 0
    assert "parsed and round-tripped" in result.stdout + result.stderr
