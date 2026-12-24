"""b30 (his 12-16: 'If we could get rid of that pesky first sentence jump it would actually be perfect'; 'invisible fix for sure').
His 12:42 reading in the knees pose: the long part (r42502-3-p6) got its first drawn picture in the player 0.213 s AFTER her voice
started, so her filmed loop showed for that moment. house-speak's wait (a2) ended when the SERVICE had drawn the first chunk; the
player fetched the piece's pictures only once it opened it, at its own t0 (the piece before held in its tail by the pose seam).
THE CURE: (a3) house-speak tells the player the piece is COMING; the slot fetches its first pictures ahead
(CRISSA_FLASHHEAD_PREFETCH); her pad holds until the player holds one chunk (HOUSE_SPEAK_WAIT_PLAYER_PICTURES), capped."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
import flashhead_live as FL  # noqa: E402

_l = importlib.util.spec_from_file_location("live_tests_prefetch", ROOT / "tests" / "test_flashhead_live_20261124.py")
TL = importlib.util.module_from_spec(_l)
_l.loader.exec_module(TL)
_s = importlib.util.spec_from_file_location("hs_wait_player", ROOT / "scripts" / "house-speak.py")
HS = importlib.util.module_from_spec(_s)
_s.loader.exec_module(HS)


class Clock:
    def __init__(self, t=TL.T0):
        self.t = t

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("CRISSA_FLASHHEAD_PREFETCH", "CRISSA_FLASHHEAD_PREFETCH_N", "HOUSE_SPEAK_WAIT_PLAYER_PICTURES",
              "HOUSE_SPEAK_WAIT_PLAYER_CAP_S", "HOUSE_SPEAK_WAIT_PLAYER_N"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOUSE_FLASHHEAD_ANNOUNCE", "1")
    monkeypatch.setenv("HOUSE_FLASHHEAD_LINE_BY_NAME", "1")


def _live(tmp_path, n=28, clock=None):
    svc = TL.FakeService(n_pictures=n)
    live = FL.Live(library=TL._library(tmp_path), transport=svc, start=False, clock=clock or (lambda: TL.T0))
    return live, svc


def _gets(svc, name):
    return [g for g in svc.gets if ("line=%s&" % name) in g]


# ---- the player: the coming piece's pictures are fetched ahead ------------------------------------------------------
def test_on_by_default_and_the_switch_off_is_today(tmp_path, monkeypatch):
    assert FL.prefetch_on({}) is True and FL.prefetch_on({"CRISSA_FLASHHEAD_PREFETCH": "0"}) is False
    monkeypatch.setenv("CRISSA_FLASHHEAD_PREFETCH", "0")
    live, svc = _live(tmp_path)
    assert live.coming("r1-p6")["ok"] is False
    live.pump()
    assert _gets(svc, "r1-p6") == []


def test_a_coming_piece_on_an_empty_slot_is_fetched_ahead_and_counted(tmp_path):
    live, svc = _live(tmp_path)
    assert live.coming("r1-p6") == {"ok": True, "line": "r1-p6", "state": "coming", "in_hand": 0}
    live.pump()                                                    # the helper's round (the slot holds no line)
    assert _gets(svc, "r1-p6") == ["/pictures?line=r1-p6&after=-1"]
    assert live.coming("r1-p6")["in_hand"] == 28
    assert live.state()["coming"] == "r1-p6" and live.state()["coming_in_hand"] == 28


def test_the_helper_thread_runs_for_a_coming_piece_with_no_line_in_hand(tmp_path, monkeypatch):
    """the helper used to pump only with a line in hand: with none (the desk, 12:40's long part) it would only ping."""
    live, svc = _live(tmp_path)
    live.coming("r1-p6")
    rounds = []
    monkeypatch.setattr(live, "pump", lambda: (rounds.append(1), live._stop.set()))
    monkeypatch.setattr(live, "ping", lambda: live._stop.set())
    live._run()
    assert rounds == [1]


def test_at_most_two_chunks_are_decoded_ahead(tmp_path):
    live, svc = _live(tmp_path, n=140)
    live.coming("r1-p6")
    live.pump()
    assert live.coming("r1-p6")["in_hand"] == 56
    live.pump()
    assert len(_gets(svc, "r1-p6")) == 1                            # full: no more asks until it opens


def test_the_piece_opens_with_its_pictures_already_in_hand(tmp_path):
    live, svc = _live(tmp_path)
    live.coming("r1-p6")
    live.pump()
    n_gets = len(svc.gets)
    out = live.announce("r1-p6", TL.T0 + 0.3, "scheduled")
    assert out["state"] == "open"
    st = live.state()
    assert st["line"] == "r1-p6" and st["pictures_held"] == 28 and st["prefetched"] == 1 and st["coming"] is None
    assert len(svc.gets) == n_gets                                  # nothing fetched at the open
    assert live.paint(TL.FRAME, TL.MOUTH, TL.T0 + 0.31)[1] == ""   # painted at its first moment, no round needed


def test_while_the_piece_before_is_in_its_tail_the_coming_one_is_fetched_too(tmp_path):
    """the knees case: p5 held in hand to p6's t0 (the pose seam); p6's pictures come ahead, not at its t0."""
    live, svc = _live(tmp_path)
    live.feed([TL._row(TL.T0), TL._row(TL.T0 + 0.1)], 24000)       # p5 by rows (the slot's own name for it)
    live.pump()
    before = live.state()["line"]
    assert before is not None
    live.coming("r1-p6")
    live.pump()
    assert live.state()["line"] == before                          # p5 stays the line in hand
    assert live.coming("r1-p6")["in_hand"] == 28


def test_a_cancelled_coming_piece_is_dropped(tmp_path):
    live, svc = _live(tmp_path)
    live.coming("r1-p6")
    live.pump()
    live.announce("r1-p6", state="cancelled")
    assert live.state()["coming"] is None and live.state()["coming_in_hand"] == 0


def test_a_coming_piece_that_never_opens_is_let_go(tmp_path):
    c = Clock()
    live, svc = _live(tmp_path, clock=c)
    live.coming("r1-p6")
    c.t += FL.COMING_KEEP_S + 1
    live.pump()
    assert live.state()["coming"] is None


def test_another_piece_opening_keeps_the_coming_one(tmp_path):
    live, svc = _live(tmp_path)
    live.coming("r1-p6")
    live.pump()
    live.announce("r1-p5", TL.T0, "scheduled")
    assert live.state()["line"] == "r1-p5" and live.state()["coming"] == "r1-p6"


# ---- the player's route ---------------------------------------------------------------------------------------------
_h = importlib.util.spec_from_file_location("fh_lead_helpers_prefetch", ROOT / "tests" / "test_flashhead_sound_lead_20261124.py")
H = importlib.util.module_from_spec(_h)
_h.loader.exec_module(H)


class _ComingSlot(H._Slot):
    def __init__(self, has=True):
        super().__init__(True)
        self.calls = []
        if has:
            self.coming = lambda name: (self.calls.append(("coming", name)), {"ok": True, "line": name, "in_hand": 7})[1]

    def announce(self, name, t0=None, state="scheduled", end=None):
        self.calls.append(("announce", name, state))
        return {"ok": True, "line": name, "state": "open"}


def _ns(slot, monkeypatch):
    import types as _types
    ns = H._field_ns("flashhead", slot=slot, monkeypatch=monkeypatch)
    rises, poses = [], []
    ns["work_return_beat"] = _types.SimpleNamespace(on=lambda: True)
    ns["_work_rise_early"] = lambda *a, **k: rises.append(a)
    return H._lift({"_flashhead_announce", "_flashhead_field", "_w2l_device", "_w2l_live", "_flashhead_loop_clock"}, ns), rises


def test_the_route_hands_coming_to_the_slot_with_no_rise_and_no_announcement(monkeypatch):
    slot = _ComingSlot()
    ns, rises = _ns(slot, monkeypatch)
    code, out = ns["_flashhead_announce"]({"line": "r1-p6", "state": "coming"})
    assert code == 200 and out["in_hand"] == 7
    assert slot.calls == [("coming", "r1-p6")] and rises == []       # not a first sound: her head is not lifted for it


def test_an_older_slot_answers_409_to_coming(monkeypatch):
    ns, _ = _ns(_ComingSlot(has=False), monkeypatch)
    assert ns["_flashhead_announce"]({"line": "r1-p6", "state": "coming"})[0] == 409


# ---- house-speak: her pad holds until the player holds the pictures -------------------------------------------------
class Prep:
    refused = ""
    declined = ""
    full_chunks = None
    line = "r1-p6"

    def __init__(self, clock, ready_at=0.0):
        self.clock, self.ready_at = clock, ready_at

    def retry(self):
        return True

    def shown_s(self):
        return 1.12 if self.clock() >= self.ready_at else 0.0


@pytest.fixture
def announced(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    HS._LINE.clear()
    HS._LINE["drawn_wait_why"] = "drawn"
    yield
    HS._LINE.clear()


def _player(c, in_hand_at: float, n=28):
    asks = []

    def post(body):
        asks.append(body)
        return {"ok": True, "line": body["line"], "state": "coming", "in_hand": n if c() >= in_hand_at else 0}
    return post, asks


def test_switch_on_by_default(announced):
    assert HS.wait_player_on({}) is True and HS.wait_player_on({"HOUSE_SPEAK_WAIT_PLAYER_PICTURES": "0"}) is False


def test_the_voice_waits_until_the_player_holds_a_chunk(announced):
    c = Clock(100.0)
    post, asks = _player(c, 100.21)                                 # his 12:42 gap: 0.21 s
    waited = HS._wait_player(Prep(c), post=post, clock=c, sleep=c.sleep)
    assert 0.21 <= waited < 0.25
    assert asks[0] == {"line": "r1-p6", "state": "coming"}
    assert HS._LINE["player_wait_why"] == "in hand" and HS._LINE["player_in_hand"] == 28


def test_pictures_already_in_hand_cost_nothing(announced):
    c = Clock(100.0)
    post, asks = _player(c, 0.0)
    assert HS._wait_player(Prep(c), post=post, clock=c, sleep=c.sleep) == 0.0 and len(asks) == 1


def test_never_past_the_cap(announced):
    c = Clock(100.0)
    post, _ = _player(c, 1e9)
    waited = HS._wait_player(Prep(c), post=post, clock=c, sleep=c.sleep)
    assert HS.wait_player_cap_s() == 0.8 and 0.8 <= waited < 0.83
    assert HS._LINE["player_wait_why"].startswith("cap (0 of 28")


def test_an_older_player_or_no_answer_means_no_wait(announced):
    c = Clock(100.0)
    for ans in (None, {"ok": False, "error": "this slot does not fetch ahead"}):
        assert HS._wait_player(Prep(c), post=lambda b, a=ans: a, clock=c, sleep=c.sleep) == 0.0
        assert HS._LINE["player_wait_why"].startswith("the player does not fetch ahead")


def test_no_ask_when_the_service_wait_did_not_end_drawn_or_the_switch_is_off(announced, monkeypatch):
    c = Clock(100.0)
    post, asks = _player(c, 0.0)
    HS._LINE["drawn_wait_why"] = "cap"
    assert HS._wait_player(Prep(c), post=post, clock=c, sleep=c.sleep) == 0.0 and asks == []
    HS._LINE["drawn_wait_why"] = "drawn; the stall left for the pictures"
    HS._wait_player(Prep(c), post=post, clock=c, sleep=c.sleep)
    assert len(asks) == 1                                            # a landed stall still ends 'drawn'
    monkeypatch.setenv("HOUSE_SPEAK_WAIT_PLAYER_PICTURES", "0")
    HS._wait_player(Prep(c), post=post, clock=c, sleep=c.sleep)
    assert len(asks) == 1
    monkeypatch.setenv("HOUSE_SPEAK_WAIT_PLAYER_PICTURES", "1")
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "0")
    HS._wait_player(Prep(c), post=post, clock=c, sleep=c.sleep)
    assert len(asks) == 1                                            # only on the announced road


def test_the_pad_overlap_road_keeps_silence_flowing_through_the_player_wait(announced, monkeypatch):
    """his Wall runs HOUSE_SPEAK_FLASHHEAD_PAD_OVERLAP=1: the wait is silence in the pad, her voice right after."""
    c = Clock(100.0)
    post, _ = _player(c, 100.5)                                     # drawn at once, in the player 0.5 s later
    monkeypatch.setattr(HS, "_coming_post", post)
    got = []
    lead = HS._pad_while_drawn(Prep(c), got.append, 24000, 100.0, 0.4, clock=c, sleep=c.sleep, busy=lambda: 0)
    wrote = sum(len(b) for b in got) / 2 / 24000.0
    assert c.t >= 100.5 and abs(wrote - lead) < 1e-6
    assert 0.5 <= lead <= 0.5 + HS.PAD_AHEAD_S + HS.PAD_BLOCK_S + 0.02   # her voice follows the pictures, not a pad later
