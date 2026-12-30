"""b31 S45: the kit's own change to the installed mediapipe file (lib/crissa_library_disable.py), proved on a stand-in file."""
from __future__ import annotations

import hashlib
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_library_disable as L  # noqa: E402


def _standin(tmp_path, with_host=True):
    body = bytearray(os.urandom(4096)) if False else bytearray(b"\x07" * 4096)
    off = 1000
    if with_host:
        body[off:off + 31] = L.HOST_OLD
    f = tmp_path / "libmediapipe.so"
    f.write_bytes(bytes(body))
    f.chmod(0o755)
    new = bytes(body[:off]) + L.HOST_NEW + bytes(body[off + 31:])
    table = {"standin": {"file": "x", "original": hashlib.sha256(bytes(body)).hexdigest(), "offset": off, "size": 4096,
                         "disabled": hashlib.sha256(new).hexdigest()}}
    return f, table, bytes(body)


def test_the_new_address_is_the_same_length_and_on_this_computer():
    assert len(L.HOST_OLD) == len(L.HOST_NEW) == 31
    assert L.HOST_NEW.startswith(b"https://127.0.0.1:")
    assert b"googleapis" not in L.HOST_NEW


def test_it_changes_only_the_address_and_keeps_the_modes(tmp_path):
    f, table, before = _standin(tmp_path)
    assert L.state(f, table) == "original" and L.apply(f, table) == "done"
    after = f.read_bytes()
    assert len(after) == len(before)
    diff = [i for i in range(len(before)) if before[i] != after[i]]
    assert diff and 1000 <= min(diff) and max(diff) < 1031
    assert after[1000:1031] == L.HOST_NEW
    assert stat.S_IMODE(f.stat().st_mode) == 0o755
    assert L.state(f, table) == "disabled" and L.verify(f, table) == "disabled"
    assert (tmp_path / ("libmediapipe.so.original-" + hashlib.sha256(before).hexdigest()[:8])).read_bytes() == before


def test_it_is_idempotent(tmp_path):
    f, table, _ = _standin(tmp_path)
    assert L.apply(f, table) == "done"
    h = f.read_bytes()
    assert L.apply(f, table) == "already" and f.read_bytes() == h


def test_an_unknown_build_is_refused_and_left_alone(tmp_path):
    f, table, _ = _standin(tmp_path)
    f.write_bytes(f.read_bytes() + b"x")            # any other byte: another build
    h = f.read_bytes()
    assert L.apply(f, table) == "unknown" and f.read_bytes() == h
    assert L.verify(f, table) == "unknown" and L.state(f, table) == "unknown"


def test_a_file_with_the_right_hash_but_no_address_is_refused(tmp_path):
    f, table, _ = _standin(tmp_path, with_host=False)
    table["standin"]["original"] = hashlib.sha256(f.read_bytes()).hexdigest()
    assert L.apply(f, table) == "unknown"


def test_the_cli_exit_codes(tmp_path, monkeypatch):
    f, table, _ = _standin(tmp_path)
    monkeypatch.setattr(L, "TABLE", table)
    assert L.main(["--check", str(f)]) == 1
    assert L.main([str(f)]) == 0 and L.main(["--check", str(f)]) == 0 and L.main([str(f)]) == 0
    g = tmp_path / "other.so"
    g.write_bytes(b"nope")
    assert L.main([str(g)]) == 2 and L.main(["--check", str(g)]) == 2


def test_the_table_row_is_the_measured_build():
    row = L.TABLE["mediapipe-1.1.0-linux-x86_64"]
    assert row["original"].startswith("ca660f12") and row["disabled"].startswith("934363d5") and row["offset"] == 9837216
