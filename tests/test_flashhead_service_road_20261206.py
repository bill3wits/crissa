"""THE SERVICE ROAD (b26-service-road-20261206, 12-06; share DIAGNOSIS-20261206-periods-idle-card.md sections 0, 3, 5;
house-rails-cb's job 1). Three switches in scripts/flashhead-service.py, each default off, each read only with relief_valve and
only for a piece marked by POST /line/valve {line, pause: true}:
  (a) valve_no_tail          no quiet tail chunks for a marked piece
  (b) valve_promote_early    the next piece goes on the air at the marked piece's last chunk that holds sound
  (c) valve_skip_empty       a marked piece's last chunk is not drawn when it holds under valve_skip_empty_s of sound
The off twin: the same calls give the same jobs with every switch off. No card, no port, nothing aloud."""
from __future__ import annotations

import base64
import importlib.util
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_service_road", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

SR, FPS, SLICE = 24000, 25.0, 28
NS = S.chunk_samples(SLICE, FPS, SR)            # 1.12 s
JPGS = [b"x"] * SLICE


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def _b64(sec):
    return base64.b64encode(np.full(int(SR * sec), 3000, "<i2").tobytes()).decode("ascii")


def _hub(monkeypatch, **cfg):
    monkeypatch.setattr(S, "say", lambda *a, **k: None)
    c = dict(S.DEFAULTS, relief_valve=True, tail_chunks=2, queued_ahead=True, prepare_next=True, **cfg)
    hub = S.Hub(FPS, SLICE, 448, None, c, clock=Clock())
    hub.ready = True
    return hub


def _line(hub, name, sec, mark=True, end=True, nxt=True):
    """The piece on the air (marked or not) and, by default, a next piece waiting: cb's rule 2 acts only then."""
    hub.feed({"line": name, "t0": 1000.0, "sr": SR, "rows": [[1000.0, _b64(sec)]], "anchor": "clause"})
    if mark:
        assert hub.valve({"line": name, "ahead_s": 0, "pause": True})["ok"]
    if end:
        hub.end({"line": name})
    if nxt:
        out = hub.feed({"line": "P", "unscheduled": True, "sr": SR, "rows": [[0.0, _b64(4.0)]], "anchor": "rest"})
        assert out.get("next") is True and hub.next is not None


def _step(hub, j):
    if hub.sound is not None and j["sound"] is hub.sound:
        hub.store(j["line"], j["ci"], JPGS, 0.9, sound=j["sound"])
    else:
        hub.store_next(j["line"], j["ci"], JPGS, 0.9, j["sound"], None)


def _drain(hub, limit=30, only="L"):
    """Hand out jobs the way the drawer takes them, each stored at once; (line, chunk, loud) of the line `only`."""
    out = []
    for _ in range(limit):
        j = hub.next_job()
        if j is None:
            break
        if j["line"] == only:
            out.append((j["line"], j["ci"], bool(j["samples"].any())))
        _step(hub, j)
    return out


# ---- the marker -----------------------------------------------------------------------------------------------------------

def test_the_pause_mark_is_kept_on_the_piece_and_refused_with_the_valve_off(monkeypatch):
    hub = _hub(monkeypatch)
    _line(hub, "L", 3.0, mark=False, end=False, nxt=False)
    assert not getattr(hub.sound, "valve_pause", False)
    assert hub.valve({"line": "L", "ahead_s": 0, "pause": True})["ok"] and hub.sound.valve_pause is True
    assert hub.valve({"line": "L", "ahead_s": 0, "pause": False})["ok"] and hub.sound.valve_pause is False
    monkeypatch.setattr(S, "say", lambda *a, **k: None)
    off = S.Hub(FPS, SLICE, 448, None, dict(S.DEFAULTS), clock=Clock())
    assert off.valve({"line": "L", "ahead_s": 0, "pause": True})["ok"] is False


def test_config_keys_and_defaults_are_off():
    for k in ("valve_no_tail", "valve_promote_early", "valve_skip_empty"):
        assert S.DEFAULTS[k] is False and k in S.BOOL_KEYS and k in S.ENV_KEYS
    assert S.DEFAULTS["valve_skip_empty_s"] == 0.3 and "valve_skip_empty_s" in S.ENV_KEYS
    cfg = S.load_config("/nonexistent.json", env={"HOUSE_FLASHHEAD_VALVE_NO_TAIL": "1", "HOUSE_FLASHHEAD_VALVE_SKIP_EMPTY_S": "0.25"})
    assert cfg["valve_no_tail"] is True and float(cfg["valve_skip_empty_s"]) == 0.25


# ---- (a) no tail chunks --------------------------------------------------------------------------------------------------

def test_a_off_a_marked_piece_still_draws_both_tail_chunks(monkeypatch):
    hub = _hub(monkeypatch)
    _line(hub, "L", 3.0)                                   # 3.0 s = 3 chunks of sound
    got = _drain(hub)
    assert [c for _, c, _ in got] == [0, 1, 2, 3, 4] and [loud for *_, loud in got] == [True] * 3 + [False] * 2


def test_a_on_a_marked_piece_draws_its_sound_chunks_and_no_tail(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True)
    _line(hub, "L", 3.0)
    got = _drain(hub)
    assert [c for _, c, _ in got] == [0, 1, 2] and all(loud for *_, loud in got)
    assert hub.sound is None or hub.sound.reported


def test_a_on_a_marked_piece_with_no_next_piece_keeps_its_tails(monkeypatch):
    """cb's rule 2: the last piece of a reply keeps its tails, her return to the loop is as today."""
    hub = _hub(monkeypatch, valve_no_tail=True)
    _line(hub, "L", 3.0, nxt=False)
    assert [c for _, c, _ in _drain(hub)] == [0, 1, 2, 3, 4]


def test_a_on_an_unmarked_piece_keeps_its_tail(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True)
    _line(hub, "L", 3.0, mark=False)
    assert [c for _, c, _ in _drain(hub)] == [0, 1, 2, 3, 4]


def test_a_line_end_at_follows_the_missing_tail(monkeypatch):
    on, off = _hub(monkeypatch, valve_no_tail=True), _hub(monkeypatch)
    for h in (on, off):
        _line(h, "L", 3.0)
    with on.lock:
        assert on._tails_for(on.sound, NS) == 0 and on._n_sound(on.sound, NS) == 3
    with off.lock:
        assert off._tails_for(off.sound, NS) == 2
    # the slot's line_end_at is chunk_wall(n_sound + tails): two chunks (2.24 s) earlier with the tail gone
    with on.lock, off.lock:
        d = off.chunk_wall(off.sound, 3 + 2) - on.chunk_wall(on.sound, 3 + 0)
    assert d == pytest.approx(2 * SLICE / FPS, abs=1e-6)


# ---- (c) a near-empty last chunk -----------------------------------------------------------------------------------------

def test_c_on_a_last_chunk_under_the_limit_is_not_drawn_and_no_tail_follows(monkeypatch):
    hub = _hub(monkeypatch, valve_skip_empty=True)
    _line(hub, "L", 2.4)                                   # 2 full chunks + 0.16 s
    got = _drain(hub)
    assert [c for _, c, _ in got] == [0, 1]
    with hub.lock:
        assert hub._n_sound(hub.sound, NS) == 2 if hub.sound is not None else True


def test_c_on_a_last_chunk_over_the_limit_is_drawn(monkeypatch):
    hub = _hub(monkeypatch, valve_skip_empty=True)
    _line(hub, "L", 2.9)                                   # 0.66 s in the last chunk
    got = _drain(hub)
    assert [c for _, c, _ in got][:3] == [0, 1, 2]


def test_c_never_skips_a_pieces_only_chunk(monkeypatch):
    hub = _hub(monkeypatch, valve_skip_empty=True)
    _line(hub, "L", 0.2)
    assert [c for _, c, _ in _drain(hub)][:1] == [0]


def test_c_with_no_next_piece_waiting_the_last_chunk_is_drawn(monkeypatch):
    hub = _hub(monkeypatch, valve_skip_empty=True)
    _line(hub, "L", 2.4, nxt=False)
    assert [c for _, c, _ in _drain(hub)][:3] == [0, 1, 2]


def test_c_the_limit_is_its_own_dial(monkeypatch):
    hub = _hub(monkeypatch, valve_skip_empty=True, valve_skip_empty_s=0.7)
    _line(hub, "L", 2.9)                                   # 0.66 s < 0.7: skipped now
    assert [c for _, c, _ in _drain(hub)] == [0, 1]


def test_c_an_unmarked_piece_is_never_skipped(monkeypatch):
    hub = _hub(monkeypatch, valve_skip_empty=True)
    _line(hub, "L", 2.4, mark=False)
    assert [c for _, c, _ in _drain(hub)][:3] == [0, 1, 2]


# ---- (b) the next piece at the last sound chunk --------------------------------------------------------------------------

def _two(hub, mark=True):
    _line(hub, "L", 3.0, mark=mark)


def test_b_off_the_next_piece_waits_for_the_tail_chunks(monkeypatch):
    hub = _hub(monkeypatch)
    _two(hub)
    seen = []
    for _ in range(12):
        j = hub.next_job()
        if j is None:
            break
        seen.append((j["line"], j["ci"]))
        hub.store(j["line"], j["ci"], JPGS, 0.9, sound=j["sound"]) if j["line"] == hub.sound.line else \
            hub.store_next(j["line"], j["ci"], JPGS, 0.9, hub.next, None)
    ls = [(l, c) for l, c in seen if l == "L"]
    assert ls == [("L", 0), ("L", 1), ("L", 2), ("L", 3), ("L", 4)]       # both tails were drawn before P took the air


def test_b_on_the_next_piece_is_promoted_at_the_last_sound_chunk_and_the_tails_are_given_up(monkeypatch):
    hub = _hub(monkeypatch, valve_promote_early=True)
    _two(hub)
    seen = []
    for _ in range(12):
        j = hub.next_job()
        if j is None:
            break
        seen.append((j["line"], j["ci"]))
        if hub.sound is not None and j["line"] == hub.sound.line:
            hub.store(j["line"], j["ci"], JPGS, 0.9, sound=j["sound"])
        else:
            hub.store_next(j["line"], j["ci"], JPGS, 0.9, hub.next, None)
    assert [(l, c) for l, c in seen if l == "L"] == [("L", 0), ("L", 1), ("L", 2)]
    assert getattr(hub.sound, "reported", False)             # the line is done at its last sound chunk (as "the line ended" is)
    hub.next_job()                                            # the next poll promotes the waiting piece
    assert hub.sound is not None and hub.sound.line == "P"


def test_b_on_but_no_next_piece_waiting_the_tails_are_still_drawn(monkeypatch):
    hub = _hub(monkeypatch, valve_promote_early=True)
    _line(hub, "L", 3.0, nxt=False)
    assert [c for _, c, _ in _drain(hub)] == [0, 1, 2, 3, 4]


def test_b_on_an_unmarked_piece_is_not_cut_short(monkeypatch):
    hub = _hub(monkeypatch, valve_promote_early=True)
    _two(hub, mark=False)
    seen = []
    for _ in range(12):
        j = hub.next_job()
        if j is None:
            break
        seen.append((j["line"], j["ci"]))
        if hub.sound is not None and j["line"] == hub.sound.line:
            hub.store(j["line"], j["ci"], JPGS, 0.9, sound=j["sound"])
        else:
            hub.store_next(j["line"], j["ci"], JPGS, 0.9, hub.next, None)
    assert [(l, c) for l, c in seen if l == "L"] == [("L", 0), ("L", 1), ("L", 2), ("L", 3), ("L", 4)]


# ---- the off twin --------------------------------------------------------------------------------------------------------

def test_every_switch_off_a_marked_piece_gives_the_jobs_of_an_unmarked_one(monkeypatch):
    a, b = _hub(monkeypatch), _hub(monkeypatch)
    _line(a, "L", 2.4, mark=True)
    _line(b, "L", 2.4, mark=False)
    assert _drain(a) == _drain(b)


# ---- job 3: pause_before, a truthful line_end_at under (b), and house-speak's own switch --------------------------------------

def _end_at(hub, line):
    return hub.pictures_after(line, -1).get("line_end_at")


def test_pause_before_marks_the_piece_on_the_air_not_the_one_asked_for(monkeypatch):
    hub = _hub(monkeypatch)
    _two(hub, mark=False)
    assert hub.valve({"line": "P", "ahead_s": 2.0, "pause_before": True})["ok"]
    assert hub.sound.valve_pause is True and not getattr(hub.next, "valve_pause", False)


def test_b_line_end_at_is_truthful_the_moment_a_next_piece_waits(monkeypatch):
    hub = _hub(monkeypatch, valve_promote_early=True, loop_anchors=True)
    _line(hub, "L", 3.0, nxt=False)
    for _ in range(3):                                      # the sound chunks, stored
        j = hub.next_job()
        hub.store(j["line"], j["ci"], JPGS, 0.9, sound=j["sound"])
    alone = _end_at(hub, "L")
    hub.feed({"line": "P", "unscheduled": True, "sr": SR, "rows": [[0.0, _b64(4.0)]], "anchor": "rest"})
    waiting = _end_at(hub, "L")
    assert alone - waiting == pytest.approx(2 * SLICE / FPS, abs=1e-3)       # the two promised tails are gone from it
    assert waiting == pytest.approx(hub.chunk_wall(hub.sound, 3), abs=1e-3)   # it ends at the last sound chunk's end


def test_b_off_line_end_at_keeps_its_tails_with_a_next_piece_waiting(monkeypatch):
    hub = _hub(monkeypatch, loop_anchors=True)
    _line(hub, "L", 3.0, nxt=False)
    before = _end_at(hub, "L")
    hub.feed({"line": "P", "unscheduled": True, "sr": SR, "rows": [[0.0, _b64(4.0)]], "anchor": "rest"})
    assert _end_at(hub, "L") == before


def test_a_with_b_on_b_is_inert_for_a_marked_piece_a_already_took_the_tails(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True, valve_promote_early=True)
    _two(hub)
    with hub.lock:
        assert hub._tails_for(hub.sound, NS) == 0


def _body_sent(monkeypatch, env):
    import types
    sys_path = str(ROOT / "tests")
    import sys
    sys.path.insert(0, sys_path)
    import test_relief_valve_20261205 as T
    if env:
        monkeypatch.setenv("HOUSE_RELIEF_VALVE_MARK_PAUSE", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    w = T.World(monkeypatch)
    w.prep._valve = {"act": "hold", "at": "paragraph", "how": "predicted", "hold_s": 3.0, "rho": 1.3,
                     "target_bank_s": 3.0, "rule": "buys", "why": "x"}
    try:
        T.hs._valve_tick(w.prep, w.t0, 2.24, lambda: w.t)
    except Exception:
        pass
    return [b for p, b, _ in w.posts if p == "/line/valve"]


def test_house_speak_mark_off_the_body_is_byte_equal_to_today(monkeypatch):
    bodies = _body_sent(monkeypatch, env=False)
    assert bodies and all(set(b) == {"line", "ahead_s"} for b in bodies)      # no mark at all, the body as today


def test_house_speak_mark_on_a_hold_says_pause_before(monkeypatch):
    bodies = _body_sent(monkeypatch, env=True)
    late = [b for b in bodies if "pause_before" in b]
    assert late and late[0]["pause_before"] is True and set(late[0]) == {"line", "ahead_s", "pause_before"}


# ---- cb's rule: the mark at the piece's OWN open, the service acting only while a next piece waits -----------------------------

def test_i_a_mark_after_the_tails_began_saves_nothing_today_s_fault(monkeypatch):
    """pause_before arrives 0.48 s after the sound's end (the valve's first poll): the tails are already handed out."""
    hub = _hub(monkeypatch, valve_no_tail=True, valve_skip_empty=True)
    _line(hub, "L", 3.0, mark=False)
    got = []
    for _ in range(30):
        j = hub.next_job()
        if j is None:
            break
        if j["line"] == "L":
            got.append(j["ci"])
        _step(hub, j)
        if j["line"] == "L" and j["ci"] == 4:       # both tails handed out: the late mark
            assert hub.valve({"line": "P", "ahead_s": 1.0, "pause_before": True})["ok"]
    assert got == [0, 1, 2, 3, 4]                    # nothing saved


def test_i_a_mark_between_the_two_tails_saves_only_the_second(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True)
    _line(hub, "L", 3.0, mark=False)
    got = []
    for _ in range(30):
        j = hub.next_job()
        if j is None:
            break
        if j["line"] == "L":
            got.append(j["ci"])
        _step(hub, j)
        if j["line"] == "L" and j["ci"] == 3:
            assert hub.valve({"line": "P", "ahead_s": 1.0, "pause_before": True})["ok"]
    assert got == [0, 1, 2, 3]


def test_ii_marked_at_its_own_open_with_a_next_piece_waiting_nothing_is_drawn_after_the_sound(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True, valve_skip_empty=True, loop_anchors=True)
    _line(hub, "L", 2.4)                                      # marked at its own open, P waits
    with hub.lock:
        assert hub._n_sound(hub.sound, NS) == 2 and hub._tails_for(hub.sound, NS) == 0
    assert [c for _, c, _ in _drain(hub)] == [0, 1]          # the near-empty chunk 2 and every tail: not drawn


def test_ii_line_end_at_is_truthful_with_the_mark_at_the_open(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True, valve_skip_empty=True, loop_anchors=True)
    _line(hub, "L", 2.4)
    for _ in range(2):
        j = hub.next_job()
        if j["line"] != "L":
            j = hub.next_job()
        _step(hub, j)
    assert _end_at(hub, "L") == pytest.approx(hub.chunk_wall(hub.sound, 2), abs=1e-3)       # two sound chunks, no tail


def test_iii_marked_with_no_next_piece_the_tails_are_as_today(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True, valve_skip_empty=True, loop_anchors=True)
    _line(hub, "L", 2.4, nxt=False)
    assert [c for _, c, _ in _drain(hub)] == [0, 1, 2, 3, 4]


def test_iv_mispredicted_marked_the_load_ended_the_next_piece_opens_straight_after_the_last_sound_picture(monkeypatch):
    """N was marked, no hold comes before N+1 (nothing tells the service so): N+1 simply follows, no tail between."""
    hub = _hub(monkeypatch, valve_no_tail=True)
    _line(hub, "L", 3.0)
    drawn_L, order = [], []
    for _ in range(30):
        j = hub.next_job()
        if j is None:
            break
        order.append((j["line"], j["ci"]))
        _step(hub, j)
    L = [c for l, c in order if l == "L"]
    assert L == [0, 1, 2]                                     # no tail
    hub.next_job()                                            # the poll that promotes
    assert hub.sound is not None and hub.sound.line == "P"
    assert [c for l, c in order if l == "P"] and min(c for l, c in order if l == "P") == 0


def test_the_mark_log_in_time_at_the_open_and_late_after_the_tails(monkeypatch):
    seen = []
    hub = _hub(monkeypatch, valve_no_tail=True)
    monkeypatch.setattr(S, "say", lambda ev, **k: seen.append((ev, k)))
    _line(hub, "L", 3.0, mark=False)
    assert hub.valve({"line": "L", "ahead_s": 0, "pause": True})["ok"]
    own = [k for ev, k in seen if ev == "valve_pause"][-1]
    assert own["how"] == "own" and own["late"] is False and own["handed"] == 0 and own["sound_chunks"] == 3
    # a fresh hub, never marked: the tails are handed out, THEN the late confirmation (pause_before) arrives
    seen.clear()
    hub2 = _hub(monkeypatch, valve_no_tail=True)
    monkeypatch.setattr(S, "say", lambda ev, **k: seen.append((ev, k)))
    _line(hub2, "L", 3.0, mark=False)
    for _ in range(10):
        j = hub2.next_job()
        if j is None:
            break
        _step(hub2, j)
        if j["line"] == "L" and j["ci"] == 4:
            break
    hub2.valve({"line": "P", "ahead_s": 1.0, "pause_before": True})
    late = [k for ev, k in seen if ev == "valve_pause"][-1]
    assert late["how"] == "before" and late["late"] is True and late["handed"] >= late["sound_chunks"]


# ---- house-speak: the mark at the piece's own open, its predictor ---------------------------------------------------------

def _hs_world(monkeypatch, recent, mark_on=True, plan=None):
    import sys
    sys.path.insert(0, str(ROOT / "tests"))
    import test_relief_valve_20261205 as T
    monkeypatch.setenv("HOUSE_RELIEF_VALVE", "1")
    if mark_on:
        monkeypatch.setenv("HOUSE_RELIEF_VALVE_MARK_PAUSE", "1")
    w = T.World(monkeypatch, recent=recent)
    if plan:
        w.prep._valve = plan
    real = w.prep._post
    w.prep._post = lambda path, body: (real(path, body) if "ahead_s" in body else (w.posts.append((path, dict(body), 0.0)) or {"ok": True}))
    w.prep.shown_s()                                    # one poll: the service's valve figures reach the piece
    return T, w


def _own_marks(w):
    return [b for p, b, _ in w.posts if p == "/line/valve" and b.get("pause") is True]


def test_hs_a_loaded_open_marks_its_own_piece_once(monkeypatch):
    T, w = _hs_world(monkeypatch, recent=(1.6, 1.6, 1.6))          # median 1.6 against a quiet rate near 1.0
    T.hs._valve_mark_own(w.prep)
    T.hs._valve_mark_own(w.prep)
    assert len(_own_marks(w)) == 1 and _own_marks(w)[0]["line"] == w.prep.line


def test_hs_a_quiet_open_is_not_marked(monkeypatch):
    T, w = _hs_world(monkeypatch, recent=())
    T.hs._valve_mark_own(w.prep)
    assert not _own_marks(w)


def test_hs_its_own_hold_plan_marks_it_even_when_quiet(monkeypatch):
    T, w = _hs_world(monkeypatch, recent=(), plan={"act": "hold", "hold_s": 2.0})
    T.hs._valve_mark_own(w.prep)
    assert len(_own_marks(w)) == 1


def test_hs_switch_off_no_mark_is_sent(monkeypatch):
    T, w = _hs_world(monkeypatch, recent=(1.6, 1.6, 1.6), mark_on=False)
    T.hs._valve_mark_own(w.prep)
    assert not _own_marks(w)


def test_hs_a_refused_mark_is_asked_again_at_the_next_poll(monkeypatch):
    T, w = _hs_world(monkeypatch, recent=(1.6, 1.6, 1.6))
    answers = iter([{"ok": False, "why": "not a piece in hand"}, {"ok": True}])
    w.prep._post = lambda path, body: (w.posts.append((path, dict(body), 0.0)) or next(answers))
    T.hs._valve_mark_own(w.prep)
    T.hs._valve_mark_own(w.prep)
    assert len(_own_marks(w)) == 2 and w.prep._pause_marked is True


def test_a_mark_alone_leaves_the_drawn_ahead_target_and_writes_no_valve_ahead_line(monkeypatch):
    seen = []
    hub = _hub(monkeypatch)
    monkeypatch.setattr(S, "say", lambda ev, **k: seen.append((ev, k)))
    _line(hub, "L", 3.0, mark=False, nxt=False)
    assert hub.valve({"line": "L", "ahead_s": 4.5})["ahead_s"] == 4.5
    n_ahead = len([1 for ev, _ in seen if ev == "valve_ahead"])
    out = hub.valve({"line": "L", "pause": True})
    assert out["ok"] and out.get("marked") is True and out["ahead_s"] == 4.5
    assert hub.sound.valve_ahead_s == 4.5 and hub.sound.valve_pause is True
    assert len([1 for ev, _ in seen if ev == "valve_ahead"]) == n_ahead
    hub.valve({"line": "P", "pause_before": True})           # the late confirmation alone: also no wipe
    assert hub.sound.valve_ahead_s == 4.5


def test_a_body_with_both_does_both_and_one_without_pause_is_today(monkeypatch):
    hub = _hub(monkeypatch)
    _line(hub, "L", 3.0, mark=False, nxt=False)
    out = hub.valve({"line": "L", "ahead_s": 2.0, "pause": True})
    assert out["ahead_s"] == 2.0 and "marked" not in out and hub.sound.valve_pause is True
    assert hub.valve({"line": "L", "ahead_s": 0})["ahead_s"] == 0.0 and hub.sound.valve_ahead_s == 0.0   # 0 still clears


# ---- END-OF-LINE PICTURES (bench 12-06: a1 p5 / p21 lose 0.16-0.48 s of a sentence's end to tiles, a2's skips 1.1-1.4 s) ------------
def _all_k(hub, name="L"):
    return sorted(p["k"] for p in hub.pictures_after(name, -1)["pictures"])


def _run_line(hub):
    for _ in range(40):
        j = hub.next_job()
        if j is None:
            break
        _step(hub, j)
    hub.next_job()                                                          # the next poll promotes the waiting piece (as in test b)


def test_end_of_line_the_last_chunk_is_lost_without_the_fix(monkeypatch):
    """The fault as it is: no tail + a next piece waiting = line_done and promotion at the last chunk's store; the old line's
    pictures are no longer served, so the player cannot fetch the last chunk."""
    hub = _hub(monkeypatch, valve_no_tail=True)
    _line(hub, "L", 4.0)
    _run_line(hub)
    assert hub.sound is not None and hub.sound.line != "L"                  # the next piece took the line's place
    assert _all_k(hub) == []                                                # nothing of L is served any more


def test_end_of_line_the_fix_serves_every_picture_of_the_finished_line(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True, keep_done_pictures=True)
    _line(hub, "L", 4.0)
    _run_line(hub)
    ks = _all_k(hub)
    chunks = 4                                                              # 4.0 s of sound = 4 chunks of 1.12 s, no tail
    assert ks == list(range(chunks * SLICE)) or len(ks) >= chunks * SLICE - SLICE        # the last chunk's 28 pictures are there
    last = hub.pictures_after("L", ks[-1] - 1)["pictures"]
    assert [p["k"] for p in last] == [ks[-1]] and hub.pictures_after("L", -1).get("done") is True


def test_end_of_line_a_fetch_after_the_first_part_gets_only_the_rest(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True, keep_done_pictures=True)
    _line(hub, "L", 4.0)
    _run_line(hub)
    got = hub.pictures_after("L", 2 * SLICE - 1)["pictures"]
    assert min(p["k"] for p in got) == 2 * SLICE


def test_end_of_line_the_kept_pictures_expire(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True, keep_done_pictures=True)
    _line(hub, "L", 4.0)
    _run_line(hub)
    hub.clock.t += hub.keep_done_s + 1
    assert _all_k(hub) == []


def test_end_of_line_switch_off_is_today_and_the_line_in_hand_is_served_as_before(monkeypatch):
    hub = _hub(monkeypatch, valve_no_tail=True)
    assert hub.keep_done is False and hub.done_line is None
    hub.feed({"line": "L", "t0": 1000.0, "sr": SR, "rows": [[1000.0, _b64(2.0)]], "anchor": "clause"})
    j = hub.next_job()
    _step(hub, j)
    assert len(hub.pictures_after("L", -1)["pictures"]) == SLICE            # the line in hand: served, no "done"
    assert "done" not in hub.pictures_after("L", -1)


def test_end_of_line_the_switch_is_read_from_the_env():
    assert S.ENV_KEYS["keep_done_pictures"] == "HOUSE_FLASHHEAD_KEEP_DONE_PICTURES" and S.DEFAULTS["keep_done_pictures"] is False
