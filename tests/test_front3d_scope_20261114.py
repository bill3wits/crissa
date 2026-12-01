"""MF AS THE LIBRARY'S SWITCH, FRONT FRAMES ONLY (house-rails-75 for 38, 2026-11-14): _front3d_lib_line (env, else the library's turn-fill.env, else
the default) and HousePlayhead._front3d_front (the painter's own hand-off: no turn weight and |yaw| within _front_to). The functions are lifted from the
conductor's source (the module is a server; the tests never import it)."""
import ast
import os
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "scripts" / "house-conductor.py").read_text()
TREE = ast.parse(SRC)


def _fn(name):
    for n in ast.walk(TREE):
        if isinstance(n, ast.FunctionDef) and n.name == name:
            return ast.get_source_segment(SRC, n)
    raise KeyError(name)


def test_the_switch_reads_env_then_the_library_then_the_default(tmp_path, monkeypatch):
    g = {"os": os, "POSE_DIR": tmp_path}
    exec(_fn("_front3d_lib_line"), g)
    f = g["_front3d_lib_line"]
    monkeypatch.delenv("HOUSE_MOUTH_FRONT3D", raising=False)
    assert f("HOUSE_MOUTH_FRONT3D", "0") == "0"
    (tmp_path / "turn-fill.env").write_text("X=1\nHOUSE_MOUTH_FRONT3D=1   # MF on for this library\n")
    assert f("HOUSE_MOUTH_FRONT3D", "0") == "1"
    monkeypatch.setenv("HOUSE_MOUTH_FRONT3D", "0")
    assert f("HOUSE_MOUTH_FRONT3D", "0") == "0"


def test_a_frame_is_front_only_where_the_turn_path_would_not_take_it():
    src = "\n".join(l[4:] if l.startswith("    ") else l for l in _fn("_front3d_front").splitlines())
    g = {"MOUTH_TURN_TRI": True, "TURN_TRI_ON": True, "FRONT3D_FRONT_TO": 0.0}      # FRONT3D_FRONT_TO (house-rails-20, dark): 0 = off, as the module default
    exec(src, g)
    front = g["_front3d_front"]

    class P:
        def __init__(self, tri, yaw, ft):
            self._t, self._pl_yaw, self._f = tri, yaw, ft
        def _tri_weight(self):
            return self._t
        def _front_to(self):
            return self._f

    assert front(P(0.0, 5.0, 22.5)) is True            # level, inside the hand-off
    assert front(P(0.0, -22.5, 22.5)) is True           # at the hand-off: still front
    assert front(P(0.0, 30.0, 22.5)) is False           # past it: the nostril rule's frame
    assert front(P(0.4, 10.0, 22.5)) is False           # any turn weight: the turn path's frame
    assert front(P(0.0, None, 22.5)) is True            # no yaw on the row: today's front landing
    g["MOUTH_TURN_TRI"] = False
    assert front(P(0.9, 10.0, 22.5)) is True            # no turn path in this dial set
