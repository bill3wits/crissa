"""The all-on bake speed (house-rails-opus 2026-11-17, the User: "We need to speed up 3d"): the peg's mesh is converted once per file version;
his line can be shared by every build process (HOUSE_MOUTH_LINE_SHARE, dark)."""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


def _mesh_file(d: Path, stem: str, n: int = 5, bump: float = 0.0):
    fr = [{"i": i, "pts": (np.arange(478 * 3, dtype=float).reshape(478, 3) + i + bump).tolist()} for i in range(n)]
    (d / (stem + ".mesh478.json")).write_text(json.dumps({"wh": [720, 1280], "frames": fr}))


def test_mesh_is_converted_once_and_follows_the_file(tmp_path):
    import pose_peg as PG
    _mesh_file(tmp_path, "clip-x")
    a = PG.mesh(tmp_path, "clip-x")
    b = PG.mesh(tmp_path, "clip-x")
    assert a is b                                              # the same converted list, not a second conversion
    assert float(a[3][0, 0]) == 3.0
    time.sleep(0.01)
    _mesh_file(tmp_path, "clip-x", bump=100.0)                 # a new file version is converted again
    os.utime(tmp_path / "clip-x.mesh478.json", ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    c = PG.mesh(tmp_path, "clip-x")
    assert c is not a and float(c[3][0, 0]) == 103.0


def test_mesh_cache_off_is_the_old_conversion(tmp_path, monkeypatch):
    import pose_peg as PG
    _mesh_file(tmp_path, "clip-y")
    monkeypatch.setattr(PG, "_MESH_CACHE", False)
    a, b = PG.mesh(tmp_path, "clip-y"), PG.mesh(tmp_path, "clip-y")
    assert a is not b and all(np.array_equal(x, y) for x, y in zip(a, b))


def test_line_share_is_dark_and_splits_frames():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'LINE_SHARE = os.environ.get("HOUSE_MOUTH_LINE_SHARE", "0")' in src
    assert "(_w != 0 and not LINE_SHARE)" in src
    ns: dict = {}
    start = src.index("def line_share_mine(")
    exec(src[start:src.index("\n\n\n", start)], ns)              # noqa: S102 - the function alone
    mine = ns["line_share_mine"]
    frames = range(40)
    owners = [[w for w in range(3) if mine(i, w, 3)] for i in frames]
    assert all(len(o) == 1 for o in owners)                    # every frame baked by exactly one process
    assert all(mine(i, 0, 1) for i in frames)                  # one process: all of it
