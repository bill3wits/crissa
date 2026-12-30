"""The conductor's mouth slot can hold FlashHead (2026-11-24, slice 1): HOUSE_W2L=flashhead loads lib/flashhead_live
in the slot Wav2Lip used; off (the default) is what main did before, and gpu / cpu still load Wav2Lip.

The two functions that choose and load the slot are lifted out of scripts/house-conductor.py as they are written and
run against stand-in modules, so the test exercises the real code without starting a conductor."""
from __future__ import annotations

import ast
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()


def _functions(mode: str, occupancy: str = ""):
    tree = ast.parse(SRC)
    want = {"_w2l_device", "_w2l_live"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
    assert {n.name for n in nodes} == want
    ns = {"W2L_MODE": mode, "_W2L_LIVE": None, "_W2L_TRIED": 0.0, "W2L_RETRY_S": 60.0, "W2L_FPS": 24.0, "POSE_SET": False,
          "POSE_DIR": Path("/nowhere/library"), "time": time, "_occupancy_mode": lambda: occupancy}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


class _Made:
    def __init__(self, kind, **kw):
        self.kind, self.kw = kind, kw
        self.provider = "CUDAExecutionProvider" if kind == "w2l" and kw.get("device") == "gpu" else "flashhead (CUDA)"
        self.ok, self.err, self.fps = True, "", 24.0
        self.sess = types.SimpleNamespace(load_s=0.0)
        self.closed = False
        if kind == "flashhead":
            self.is_flashhead = True

    def close(self):
        self.closed = True


@pytest.fixture
def fakes(monkeypatch):
    made = []
    w2l = types.ModuleType("w2l")
    w2l.Live = lambda **kw: made.append(_Made("w2l", **kw)) or made[-1]
    fh = types.ModuleType("flashhead_live")
    fh.Live = lambda **kw: made.append(_Made("flashhead", **kw)) or made[-1]
    monkeypatch.setitem(sys.modules, "w2l", w2l)
    monkeypatch.setitem(sys.modules, "flashhead_live", fh)
    return made


def test_off_loads_nothing(fakes):
    ns = _functions("off")
    assert ns["_w2l_device"]() == "off"
    assert ns["_w2l_live"]() is None
    assert fakes == []


def test_gpu_still_loads_wav2lip(fakes):
    ns = _functions("gpu")
    live = ns["_w2l_live"]()
    assert live.kind == "w2l" and live.kw == {"device": "gpu", "fps": 24.0}
    assert ns["_w2l_live"]() is live                     # one session, kept


def test_flashhead_loads_the_flashhead_slot_with_the_library(fakes):
    ns = _functions("flashhead")
    assert ns["_w2l_device"]() == "flashhead"
    live = ns["_w2l_live"]()
    assert live.kind == "flashhead"
    assert live.kw == {"device": "flashhead", "fps": 24.0, "library": Path("/nowhere/library")}
    assert ns["_w2l_live"]() is live


def test_a_render_turns_flashhead_off_but_wav2lip_limps_on_the_cpu(fakes):
    assert _functions("flashhead", occupancy="render")["_w2l_device"]() == "off"
    assert _functions("flashhead", occupancy="beast")["_w2l_live"]() is None
    assert _functions("gpu", occupancy="render")["_w2l_device"]() == "cpu"


def test_switching_live_between_the_two_drops_the_held_session(fakes):
    ns = _functions("gpu")
    first = ns["_w2l_live"]()
    ns["W2L_MODE"] = "flashhead"
    second = ns["_w2l_live"]()
    assert second.kind == "flashhead" and second is not first
    ns["W2L_MODE"] = "gpu"
    third = ns["_w2l_live"]()
    assert third.kind == "w2l" and second.closed


def test_the_default_is_still_off_and_the_tune_route_takes_flashhead():
    assert 'W2L_MODE = os.environ.get("HOUSE_W2L", "off")' in SRC
    assert 'if want not in ("off", "gpu", "cpu", "flashhead"):' in SRC
    # the conductor itself never imports torch for this: flashhead_live is the only new import, inside the loader
    assert "\nimport flashhead_live" not in SRC and SRC.count("import flashhead_live") >= 1
