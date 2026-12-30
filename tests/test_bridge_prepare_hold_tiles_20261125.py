"""Prepare-and-hold on TILES (2026-11-25, house-rails-09; dd's go): 1d measured tiles' first sound 4.5-5.3 s against the drawn
route's 3.5-4.0 s, because only the drawn route started her first clause's voice while his turn might still go on.
EAR_BRIDGE_PREPARE_HOLD_TILES=1 (dark) prepares and holds her clause on tiles too, through the same hold, release and drop.
Off = today: with both switches off the bridge asks the player nothing."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prepare_hold_tiles_t", ROOT / "modules/ear/crissa_bridge/prepare_hold.py")
PH = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PH)
BRIDGE = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
DRAWN = lambda: {"flashhead": {"on": True, "answering": True}}       # noqa: E731
TILES = lambda: {"flashhead": {"on": False}}                         # noqa: E731


def _env(monkeypatch, hold, tiles):
    for k, v in (("EAR_BRIDGE_PREPARE_HOLD", hold), ("EAR_BRIDGE_PREPARE_HOLD_TILES", tiles)):
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)


def test_off_is_today_and_asks_the_player_nothing(monkeypatch):
    _env(monkeypatch, None, None)
    asked = []
    assert PH.tiles_on() is False
    assert PH.wanted("x", post=lambda: asked.append(1) or DRAWN()) is False
    assert PH.wanted("x", post=lambda: asked.append(1) or TILES()) is False
    assert asked == []


def test_the_drawn_switch_alone_is_as_before(monkeypatch):
    _env(monkeypatch, "1", None)
    assert PH.wanted("x", post=DRAWN) is True
    assert PH.wanted("x", post=TILES) is False                        # tiles: not prepared, as before


def test_the_tiles_switch_prepares_on_tiles_only(monkeypatch):
    _env(monkeypatch, None, "1")
    assert PH.wanted("x", post=TILES) is True
    assert PH.wanted("x", post=lambda: {"flashhead": {"on": True, "answering": False}}) is True   # drawn not answering
    assert PH.wanted("x", post=lambda: (_ for _ in ()).throw(OSError("down"))) is True      # no answer: tiles
    assert PH.wanted("x", post=DRAWN) is False                        # the drawn route stays under its own switch


def test_both_switches_cover_both_routes(monkeypatch):
    _env(monkeypatch, "1", "1")
    assert PH.wanted("x", post=DRAWN) is True and PH.wanted("x", post=TILES) is True


def test_the_bridge_asks_wanted_before_his_quiet_and_keeps_the_same_drops():
    run = BRIDGE.split("    def _kick_clause(clause: str) -> None:", 1)[1].split("\n    def _on_tool_info", 1)[0]
    assert run.index("if not typed_turn.TURN.text_only(token) and prepare_hold.wanted(") < run.index("prepare_hold.PREP.start(") < run.index(
        "if not _wait_speak_quiet(token):")
    assert "prepare_hold.drawn_head_on(" not in run                   # one gate, in prepare_hold.wanted
    # 12-18 (d633ea693, b30 mouth_pause): a hold that PAUSES her voice drops the prepared line too, so there are five drops: abort_mouth,
    # pause_mouth (new, deliberate), the two clause drops and the turn's end. The law pinned is that each exists, not a number alone.
    assert BRIDGE.count("prepare_hold.PREP.drop()") == 5
    assert "prepare_hold.PREP.drop()" in BRIDGE.split("def pause_mouth(", 1)[1].split("\ndef ", 1)[0]
