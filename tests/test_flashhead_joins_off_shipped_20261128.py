"""THE DRAWN HEAD SHIPS WITH JOINS OFF (foreman 84's ruling 2026-11-28 21:42, from gate B of kit 1.0.23: a fresh install ran
HOUSE_FLASHHEAD_JOIN=1 + HOUSE_SPEAK_FLASHHEAD_JOIN=1 from config/flashhead-kit.json while his Wall runs them off = a WALL
PARITY miss). Each piece of a reply is its own line; the kit's own config, the launch switches it hands the player and
house-speak, and the shipped defaults layer must never turn a join on, so nobody flips it back unseen. Temp homes only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_flashhead_install as F  # noqa: E402

JOINS = ("HOUSE_FLASHHEAD_JOIN", "HOUSE_SPEAK_FLASHHEAD_JOIN")


def _off(v) -> bool:
    return v is None or str(v).strip().lower() in ("0", "", "false", "no", "off")


def test_the_kit_config_never_turns_a_join_on():
    kit = json.loads((ROOT / "config" / "flashhead-kit.json").read_text(encoding="utf-8"))
    for part, block in (kit.get("env") or {}).items():
        for k in JOINS:
            assert _off(block.get(k)), (part, k, block.get(k))


def test_the_launch_switches_of_an_installed_drawn_head_have_joins_off(tmp_path):
    p = F.paths(tmp_path)
    p["py"].parent.mkdir(parents=True)
    p["py"].write_text("")
    p["config"].write_text(json.dumps({"port": 1}))
    env = F.launch_env(tmp_path, port=1)
    assert env["player"].get("HOUSE_W2L") == "flashhead"          # it IS the drawn head's set
    for part in ("player", "speak", "bridge"):
        for k in JOINS:
            assert _off(env[part].get(k)), (part, k)


def test_the_shipped_defaults_never_turn_a_join_on():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    env = d.get("env") or {}
    for k in JOINS:
        assert _off(env.get(k)), (k, env.get(k))


def test_the_code_defaults_are_off(monkeypatch):
    for k in JOINS:
        monkeypatch.delenv(k, raising=False)
    import flashhead_live
    assert flashhead_live.join_on() is False
    src = (ROOT / "scripts" / "house-speak.py").read_text(encoding="utf-8")
    assert 'env.get("HOUSE_SPEAK_FLASHHEAD_JOIN", "0")' in src
