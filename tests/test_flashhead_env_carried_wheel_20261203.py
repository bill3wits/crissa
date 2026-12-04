"""The drawn head's environment installs mediapipe 0.10.9 from a wheel the kit carries (2026-12-03, foreman 02's ruling B1).

PyPI removed mediapipe 0.10.9 on 2026-12-03 (its index lists 0.10.15 and later; /pypi/mediapipe/0.10.9/json is Not Found):
the record test of tarball ed69efe2 stopped at Setup ("there is no version of mediapipe==0.10.9"), and every stranger's
card install of 1.0.23 now falls to the painted mouth. The drawn head uses it for one face box (its start still's crop,
third_party/soulx-flashhead/flash_head/utils/cpu_face_handler.py). The same version keeps the same face box, so the
drawing path stays as tested. The wheel is a re-pack (the wheel tool) of uv's unpacked copy of the PyPI wheel, every file
checked against that copy's own RECORD, installed once and compared file by file with the unpacked copy and with the
working drawn-head environment of the 13:12 record run (548 files, 0 differing).

Rule: the env setup adds the kit's wheel folder as a --find-links source when that folder holds a wheel whose sha256 is in
its SHA256SUMS; no folder = the command of before, byte for byte. Nothing in the lock changes."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_env_setup_w", ROOT / "scripts" / "flashhead-env-setup.py")
E = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E)
WHEEL = "mediapipe-0.10.9-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"
WHEEL_SHA = "6b5d159aabb89369a8dc81c4f75edb226b69828a7462a726ce3ef7a59969df1c"


def _before(env_dir: Path, offline: bool) -> list:
    """The install command as it was before the carried wheel (c7f1faae's scripts/flashhead-env-setup.py)."""
    py = env_dir / "bin" / "python"
    inst = ["uv", "pip", "install", "--python", str(py), "-r", str(E.LOCK), "--index-url", E.PYPI, "--extra-index-url",
            E.TORCH_INDEX, "--index-strategy", "unsafe-best-match"]
    return inst + (["--offline"] if offline else [])


def test_no_wheel_folder_is_the_command_of_before(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "WHEELS", tmp_path / "absent")
    for off in (False, True):
        assert E.commands(tmp_path / "env", offline=off, uv="uv")[1] == _before(tmp_path / "env", off)


def test_a_folder_with_a_summed_wheel_is_a_find_links_source(tmp_path, monkeypatch):
    w = tmp_path / "wheels"
    w.mkdir()
    (w / "x-1.0-py3-none-any.whl").write_bytes(b"wheel bytes")
    (w / "SHA256SUMS").write_text("%s  x-1.0-py3-none-any.whl\n" % hashlib.sha256(b"wheel bytes").hexdigest())
    monkeypatch.setattr(E, "WHEELS", w)
    inst = E.commands(tmp_path / "env", offline=False, uv="uv")[1]
    assert inst == _before(tmp_path / "env", False) + ["--find-links", str(w)]


def test_a_wheel_whose_sum_does_not_match_is_refused(tmp_path, monkeypatch):
    w = tmp_path / "wheels"
    w.mkdir()
    (w / "x-1.0-py3-none-any.whl").write_bytes(b"other bytes")
    (w / "SHA256SUMS").write_text("%s  x-1.0-py3-none-any.whl\n" % hashlib.sha256(b"wheel bytes").hexdigest())
    monkeypatch.setattr(E, "WHEELS", w)
    assert E.carried_wheels_problem() != ""
    assert "--find-links" not in E.commands(tmp_path / "env", offline=False, uv="uv")[1]


def test_the_kit_carries_mediapipe_0_10_9_and_ships_it():
    w = ROOT / "config" / "flashhead-locks" / "wheels"
    assert (w / WHEEL).is_file()
    assert hashlib.sha256((w / WHEEL).read_bytes()).hexdigest() == WHEEL_SHA
    assert "%s  %s" % (WHEEL_SHA, WHEEL) in (w / "SHA256SUMS").read_text()
    assert E.carried_wheels_problem() == ""
    assert "mediapipe==0.10.9" in E.LOCK.read_text().splitlines()
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text())["packages"]["crissa-flashhead"]
    for f in ("config/flashhead-locks/wheels/" + WHEEL, "config/flashhead-locks/wheels/SHA256SUMS"):
        assert f in pk["files"]
    assert pk["carried_wheels"]["config/flashhead-locks/wheels/" + WHEEL]["sha256"] == WHEEL_SHA
    notices = (ROOT / "config" / "crissa-licences" / "THIRD-PARTY-NOTICES.md").read_text()
    assert "0.10.9" in notices and "carries" in notices
