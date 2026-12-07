"""Fault (l), 12-05 (house-rails-28 on 95's ruling): the launcher named the kit camera to presence and the player, NOT to
the bridge, so an intrusion incident (crissa_bridge.intrusion, CAMERA = RAIL_CAMERA_URL) took no picture: the fenced run
of his 1.0.25 filed report.json with face=False. The bridge now gets RAIL_CAMERA_URL like presence. The kit camera has
no /v1/security/freeze route (fault (m), not built): an incident's footage stays 'none'."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "scripts" / "crissa.py").read_text(encoding="utf-8")


def _camera_block() -> str:
    a = SRC.index("        if camera_url:\n            for k in kids:")
    return SRC[a:SRC.index("player_env.setdefault(", a)]


def test_the_bridge_is_named_the_camera_like_presence():
    blk = _camera_block()
    assert '"bridge"' in blk and 'setdefault("RAIL_CAMERA_URL", camera_url)' in blk


def test_the_bridge_child_is_listed_before_the_camera_is_named():
    assert SRC.index('kids.append({"name": "bridge"') < SRC.index("        if camera_url:\n            for k in kids:")
