"""Build 29 part H: a switch that changes no tile pixel never re-keys the tile store (2026-12-12).

THE FAULT: switching HOUSE_MOUTH_PREBAKE_STAMP on re-keyed the owner's whole tile store (one full re-bake). The key reads every UPPERCASE
setting of the conductor unless it is in _PATCH_NOT_DIALS (new switches that decide WHETHER / WHEN) or pinned at its default in _PATCH_KEY_PINNED
(switches already in 28's key, kept there so a stock store's key bytes stay 28's). Each switch below is run on and off / at another value in a
scratch import that paints nothing, and the dials print AND the code print (the cache folder name) must not move. A real dial must still move it."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
import importlib.util, json, os, sys
root = sys.argv[1]
sys.path[:0] = [os.path.join(root, "lib"), os.path.join(root, "scripts")]
spec = importlib.util.spec_from_file_location("hc_sw_probe", os.path.join(root, "scripts", "house-conductor.py"))
m = importlib.util.module_from_spec(spec)
sys.argv = ["house-conductor.py"]
spec.loader.exec_module(m)
for k, v in json.loads(os.environ.get("PROBE_SET", "{}")).items():
    setattr(m, k, v)
import mouth_patch
print("SWPROBE " + json.dumps({"digest": m.patch_dials_print(), "code": mouth_patch.code_print()}))
"""

# (env name or None, the global it sets, default text, other text) - the other text is a value a person could set
SWITCHES = [
    ("HOUSE_FLASHHEAD_BOW_GUARD", "BOW_GUARD", "1", "0"),
    ("HOUSE_FLASHHEAD_BOW_LIMIT_DEG", "BOW_LIMIT_DEG", "-15", "-21"),
    ("HOUSE_FLASHHEAD_CLIP_FADE_FROM_DRAWN", "CLIP_FADE_FROM_DRAWN", "0", "1"),
    ("HOUSE_FLASHHEAD_CLIP_FADE_FROM_DRAWN_ROLES", "CLIP_FADE_FROM_DRAWN_ROLES", "stall,pause_short", "all"),
    ("HOUSE_RELIEF_VALVE_HOLD_KEY", "CLIP_FADE_HOLD_KEY", "v2-pause-hold", "v2-other-hold"),
    ("HOUSE_CONVERSATION_HOLD_ON_LOAD", "CONV_HOLD_ON_LOAD", "0", "1"),
    ("HOUSE_MOUTH_PREBAKE_DRAWN_QUIET", "PREBAKE_DRAWN_QUIET", "0", "1"),
    ("HOUSE_MOUTH_PREBAKE_DRAWN_QUIET_S", "PREBAKE_DRAWN_QUIET_S", "300", "60"),
    ("HOUSE_MOUTH_PREBAKE_STAMP", "PREBAKE_STAMP", "0", "1"),
    (None, "PREBAKE_STAMP_DIR", None, "other-stamps"),            # a constant: no env, set on the module
    ("HOUSE_FLASHHEAD_TILES_GHOST", "TILES_GHOST", "0", "1"),
]


def _probe(env_set: dict | None = None, attr_set: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("HOUSE_") and k != "PYTHONPATH"}
    env.update(env_set or {})
    env["PROBE_SET"] = json.dumps(attr_set or {})
    out = subprocess.run([sys.executable, "-c", PROBE, str(ROOT)], capture_output=True, text=True, env=env, timeout=300)
    line = [x for x in out.stdout.splitlines() if x.startswith("SWPROBE ")]
    assert line, out.stderr[-2000:]
    return json.loads(line[-1][len("SWPROBE "):])


@pytest.fixture(scope="module")
def base():
    return _probe()


@pytest.mark.parametrize("env_name,glob,default,other", SWITCHES, ids=[s[1] for s in SWITCHES])
def test_a_switch_that_moves_no_pixel_does_not_move_the_key(base, env_name, glob, default, other):
    if env_name:
        a = _probe({env_name: default})
        b = _probe({env_name: other})
    else:
        a = base
        b = _probe(attr_set={glob: other})
    assert a == base
    assert b["digest"] == base["digest"], "%s re-keys the tile store" % glob
    assert b["code"] == base["code"]


def test_both_switches_of_the_bow_guard_are_off_the_key_list():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    sys.path.insert(0, str(ROOT / "tests"))
    from _patch_not_dials import not_dials  # noqa: PLC0415
    got = set(not_dials(src))
    assert {"BOW_GUARD", "BOW_LIMIT_DEG"} <= got


def test_a_real_dial_still_moves_the_key(base):
    assert _probe({"HOUSE_MOUTH_WARP": "cheeks"})["digest"] != base["digest"]


def test_the_stamp_on_in_the_owners_mix_does_not_move_it_either():
    mix = {"HOUSE_CONVERSATION_HOLD_ON_LOAD": "1", "HOUSE_FLASHHEAD_CLIP_FADE_FROM_DRAWN": "1"}
    assert _probe(dict(mix, HOUSE_MOUTH_PREBAKE_STAMP="0"))["digest"] == _probe(dict(mix, HOUSE_MOUTH_PREBAKE_STAMP="1"))["digest"]
