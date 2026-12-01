"""(opus 11-27, the 1.0.21 gate's wake case: 0 % drawn, "the drawn head started too late; a picture WAS there") every line
opens in the player's slot about 0.15 s after its first sound, so its pictures can only be fetched after that; the takeover
window ran from the painter's first ask, and a slow first fetch (0.25 s) left the line to the tiles with 28 pictures in
hand. HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH=1: the window starts at the first ask after the slot's first answer for the line
(no later than TAKEOVER_FETCH_S after its first sound). Off = today. Never a flash either way. Fake service, no card."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("nf_tests_taf", ROOT / "tests" / "test_flashhead_never_flash_20261124.py")
NF = importlib.util.module_from_spec(_s)
_s.loader.exec_module(NF)
T0, FRAME, MOUTH = NF.T0, NF.FRAME, NF.MOUTH


def _opened_not_fetched(tmp_path):
    """A line opened from its rows, its first pictures answer not yet back (no pump since the open)."""
    import json
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    live = FL.Live(library=tmp_path, transport=NF.Svc(range(60)), start=False, clock=lambda: T0)
    live.feed([NF._row(T0)], 24000)
    return live


def _wake(tmp_path):
    live = _opened_not_fetched(tmp_path)
    whys = [live.paint(FRAME, MOUTH, T0 + 0.14 + i / 48.0)[1] for i in range(12)]     # asks from +0.14 s, 0.23 s of them
    live.pump()                                                                      # the first answer lands at +0.38 s
    whys += [live.paint(FRAME, MOUTH, T0 + 0.38 + i / 48.0)[1] for i in range(20)]
    return live, whys


def test_off_a_slow_first_fetch_leaves_the_line_with_its_pictures_in_hand(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH", raising=False)
    live, whys = _wake(tmp_path)
    assert live.lines_left == 1 and live.lines_drawn == 0                           # today: the gate's wake case


def test_on_the_window_waits_for_the_first_answer_and_the_line_is_drawn(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH", "1")
    live, whys = _wake(tmp_path)
    assert live.lines_drawn == 1 and live.lines_left == 0
    first = next(i for i, w in enumerate(whys) if w == "")
    assert all(w == "" for w in whys[first:])                                        # drawn from there on: no flash


def test_on_a_service_that_never_answers_still_leaves_the_line_after_the_fetch_bound(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH", "1")
    live = _opened_not_fetched(tmp_path)
    whys = [live.paint(FRAME, MOUTH, T0 + 0.14 + i / 48.0)[1] for i in range(60)]   # 1.25 s of asks, never an answer
    assert live.lines_left == 1 and live.lines_drawn == 0
    left_at = next(i for i, w in enumerate(whys) if w.startswith("started too late"))
    assert 0.14 + left_at / 48.0 >= FL.TAKEOVER_FETCH_S + FL.TAKEOVER_S - 1e-6


def test_on_pictures_already_in_hand_are_drawn_as_before(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH", "1")
    live = NF._live(tmp_path, range(60))                                            # fetched at the open
    assert live.paint(FRAME, MOUTH, T0 + 0.05)[1] == "" and live.lines_drawn == 1
