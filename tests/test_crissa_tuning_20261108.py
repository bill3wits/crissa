"""G13: a person's tuned values as <state home>/tuning.local.json, applied BEFORE the environment is captured (2026-11-08)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_tuning as T  # noqa: E402


def env_with(tmp_path, body, **extra):
    f = tmp_path / "tuning.local.json"
    f.write_text(body if isinstance(body, str) else json.dumps(body))
    return dict(extra, CRISSA_TUNING_PATH=str(f))


def test_applies_values_where_nothing_is_set_and_never_overwrites(tmp_path):
    e = env_with(tmp_path, {"env": {"RAIL_STT_SILERO_THR": "0.35", "EAR_BRIDGE_THINKING": 1, "X_FLAG": True, "RAIL_STT_HANGOVER_SEC": 2.0}},
                 RAIL_STT_HANGOVER_SEC="9")
    out = T.apply(e)
    assert e["RAIL_STT_SILERO_THR"] == "0.35" and e["EAR_BRIDGE_THINKING"] == "1" and e["X_FLAG"] == "1"
    assert e["RAIL_STT_HANGOVER_SEC"] == "9" and out["kept"] == ["RAIL_STT_HANGOVER_SEC"]            # a one-off in the environment wins
    assert sorted(out["applied"]) == ["EAR_BRIDGE_THINKING", "RAIL_STT_SILERO_THR", "X_FLAG"] and out["problems"] == []


def test_the_machines_own_environment_is_not_tuning(tmp_path):
    e = env_with(tmp_path, {"env": {"PATH": "/x", "HOME": "/y", "LD_LIBRARY_PATH": "/z", "DBUS_SESSION_BUS_ADDRESS": "u", "PULSE_SERVER": "p",
                                    "lower_case": "1", "OK_ONE": "1", "NESTED": {"a": 1}, "NONE": None}})
    out = T.apply(e)
    assert out["applied"] == ["OK_ONE"] and len(out["problems"]) == 8 and "PATH" not in e


def test_a_bad_file_applies_nothing_and_says_so_but_does_not_refuse(tmp_path):
    for body in ("{bad", "[]", json.dumps({"env": ["a"]}), json.dumps({"nothing": 1})):
        e = env_with(tmp_path, body)
        out = T.apply(e)
        assert out["applied"] == [] and out["problems"] and "none of your tuned values applied" in out["problems"][0]


def test_absent_file_and_the_kill_switch(tmp_path):
    e = {"CRISSA_TUNING_PATH": str(tmp_path / "none.json"), "CRISSA_WALL_DEFAULTS": "0"}   # 11-28: the kit's defaults layer off here
    out = T.apply(e)
    assert {k: out[k] for k in ("path", "applied", "kept", "problems")} == {"path": str(tmp_path / "none.json"), "applied": [], "kept": [], "problems": []}
    assert out["defaults_applied"] == []
    e = env_with(tmp_path, {"env": {"A_B": "1"}}, **{T.SWITCH: "0"})
    assert T.apply(e)["applied"] == [] and "A_B" not in e


def test_the_launcher_applies_it_before_the_person_environment_is_captured_and_plan_lists_it():
    t = (ROOT / "scripts" / "crissa.py").read_text()
    # b28 (eb39b5ab8): the capture still comes after the tuning, now minus what the kit's own files filled
    assert t.index("TUNING = crissa_tuning.apply()") < t.index("PERSON_ENV = {k: v for k, v in os.environ.items() if k not in _FILLED}")
    assert '"tuning": tuning' in t
