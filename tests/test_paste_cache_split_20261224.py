"""THE PASTE CACHE, SPLIT IN TWO (build 31, 2026-12-24; share RESULT-20261224-b31-paste-split.md).

Until this build one dark switch, HOUSE_FLASHHEAD_PASTE_CACHE (b26, 12-05), turned on two unrelated things in lib/flashhead_live.py:
  (a) THE MASK: paste_head's soft-edge mask is made once per box in place of a blur on every drawn frame (the measured saving);
  (b) THE FEED: feed() returns at once for an announced line. That return also skipped the rule "another line's sound cuts the drawn
      tail" (found 12-24, tests/test_prefill_calm_start_20261224.py).
Now: HOUSE_FLASHHEAD_PASTE_CACHE is (a) alone; (b) has its own switch, HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED, and its fault is cured (the
walk is skipped only while the announced line is NOT in its drawn tail; there the walk changes nothing, in the tail it runs as before).

What this file proves, without a card, a port or a sound:
  (a) FRAME FOR FRAME: every frame of whole lines through Live.paint (the dissolve in, missing pictures held, the dissolve out over the
      drawn tail, a cut with its stop dissolve), and paste_head over many boxes (the frame's borders, odd sizes, edge widths, strengths,
      the pose window, the top row, the outline, more boxes than the cache keeps, two threads at once) has the SAME BYTES with the mask
      cached as with a blur on every frame; the mask is blurred once per box and never written to.
  (b) STEP FOR STEP: over scripted and random runs of announcements, sound rows of the line itself and of other lines, empty sheets, the
      service's tail times, cuts and cancels, the slot's whole state is the same after every step with the feed switch on as off.
"""
from __future__ import annotations

import base64
import random
import sys
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import flashhead_live as FL  # noqa: E402

MASK = "HOUSE_FLASHHEAD_PASTE_CACHE"
FEED = "HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED"
W, H = 160, 96
BOX = (52, 10, 56, 56)
BLOB = base64.b64encode(b"\x01\x00" * 2400).decode()            # 0.1 s of sound at 24 kHz


class _Clock:
    def __init__(self, t=1000.0):
        self.t = float(t)

    def __call__(self):
        return self.t


def _blur_counter(monkeypatch):
    """Counts every making of a soft-edge mask (feather_mask: the blur the cache saves; the pose outline's own blur is not this one)."""
    calls = []
    real = FL.feather_mask
    monkeypatch.setattr(FL, "feather_mask", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    return calls


# ---- the two switches ------------------------------------------------------------------------------------------------------

def test_two_switches_the_mask_ships_on_the_feed_half_ships_off(monkeypatch):
    monkeypatch.delenv(MASK, raising=False)
    monkeypatch.delenv(FEED, raising=False)
    assert FL.paste_cache_on() is True                          # (a) proven the same bytes below: on as shipped
    assert FL.feed_skip_announced_on() is False                 # (b) cured, dark as before: its own saving was never measured alone
    for off in ("0", "false", "off", "no"):
        monkeypatch.setenv(MASK, off)
        assert FL.paste_cache_on() is False                     # the kill
    monkeypatch.setenv(MASK, "1")
    monkeypatch.setenv(FEED, "1")
    assert FL.paste_cache_on() is True and FL.feed_skip_announced_on() is True
    src = (ROOT / "lib" / "flashhead_live.py").read_text(encoding="utf-8")
    feed = src.split("    def feed(self, rows: list, sr: int) -> None:", 1)[1].split("\n    def ", 1)[0]
    assert "paste_cache_on()" not in feed                       # the mask's switch decides nothing in the feed any more
    paste = src.split("def paste_head(", 1)[1].split("\n# ---- the wire to the service", 1)[0]
    assert "paste_cache_on()" in paste and "feed_skip_announced_on()" not in paste


def test_the_shipped_defaults_carry_the_mask_switch_with_its_why():
    import json
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert d["env"].get(MASK) == "1" and "same bytes" in d["why"].get(MASK, "")
    assert FEED not in d["env"]                                 # dark: the code default, no shipped value


# ---- (a) the mask: the same bytes on every frame -----------------------------------------------------------------------------

def _line_slot(clock, n_pics, holes=()):
    live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
    live._lib_box = {"box": list(BOX), "frame_wh": [W, H]}
    live._up = True
    rng = np.random.default_rng(7)
    with live._lock:
        live._open_line("L1", clock.t)
        live._end = clock.t + 2.0
        live._pic_fps = 25.0
        live._fetched = True
        for k in range(n_pics):
            if k not in holes:
                live._pics[k] = rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)      # resized into the box on every paste
        live._after = n_pics - 1
        live._svc_line_end = clock.t + 2.6                      # the service said where the drawn tail ends
    return live


def _play(cut_at=None):
    """One whole line through Live.paint at 48 passes a second: [(picture bytes, why, pasted box)] per pass."""
    clock = _Clock(1000.0)
    live = _line_slot(clock, 66, holes=(20, 21, 22, 40))
    rng = np.random.default_rng(3)
    out = []
    for p in range(-6, 150):
        now = 1000.0 + p / 48.0
        clock.t = now
        if cut_at is not None and now >= cut_at:
            live.cut(cut_at)
        frame = rng.integers(0, 255, (H, W, 3), dtype=np.uint8)
        got, why = live.paint(frame, (70, 40, 20, 10), now)
        out.append((got.tobytes(), why, live.pasted_box, not np.array_equal(got, frame)))
    return out, live


def test_whole_lines_through_the_slot_paint_the_same_bytes_frame_for_frame(monkeypatch):
    for k, v in (("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1"), ("HOUSE_FLASHHEAD_TAIL_SHOWN", "1"), ("HOUSE_FLASHHEAD_STOP_DISSOLVE_S", "0.3")):
        monkeypatch.setenv(k, v)
    calls = _blur_counter(monkeypatch)
    for cut_at in (None, 1001.0):                               # a line played to the end of its tail; a line cut on the air
        monkeypatch.setenv(MASK, "0")
        del calls[:]
        off, live_off = _play(cut_at)
        blurs_off = len(calls)
        monkeypatch.setenv(MASK, "1")
        FL._MASKS.clear()
        del calls[:]
        on, live_on = _play(cut_at)
        blurs_on = len(calls)
        assert len(off) == len(on) == 156
        for i, (a, b) in enumerate(zip(off, on)):
            assert a == b, "pass %d differs (cut %s): %s / %s" % (i, cut_at, a[1], b[1])
        pasted = sum(1 for f in off if f[3])
        assert pasted >= (40 if cut_at else 100)                # not a vacuous pass: the head really was pasted on these frames
        assert (live_off.gens, live_off.holds, live_off.misses) == (live_on.gens, live_on.holds, live_on.misses)
        assert live_off.holds >= 1 and live_off.gens >= 30      # held pictures and fresh ones both went through
        assert blurs_off >= pasted                              # off: a blur on every pasted frame
        assert blurs_on == 1                                    # on: one blur for the one box, the whole line long


def _windows():
    outline = [(8, 60, 100), (24, 54, 106), (40, 52, 108), (56, 56, 104)]           # rows (y, x0, x1) in frame pixels
    return [None, (50, 6), (50, 6, 16, 5), (54, 6, 14, 4, (outline, 3, 1.0)), (None, 0, 0, 0, (outline, 3, 1.0))]


def test_paste_head_paints_the_same_bytes_over_many_boxes_edges_strengths_and_windows(monkeypatch):
    rng = random.Random(11)
    frame = np.random.default_rng(1).integers(0, 255, (H, W, 3), dtype=np.uint8)
    cases = []
    boxes = [BOX, (0, 0, 40, 40), (W - 48, 0, 48, 40), (0, H - 33, 37, 33), (W - 31, H - 29, 31, 29), (0, 0, W, H), (5, 7, 9, 8)]
    for _ in range(40):
        w, h = rng.randint(8, 90), rng.randint(8, 80)
        boxes.append((rng.randint(0, W - w), rng.randint(0, H - h), w, h))
    for i, box in enumerate(boxes):
        pic = np.random.default_rng(100 + i).integers(0, 255, (rng.choice((24, 56, 120)), rng.choice((24, 56, 120)), 3), dtype=np.uint8)
        for feather in (None, 0.02, 0.2, 0.6):
            cases.append((box, pic, feather, rng.choice((1.0, 0.75, 0.4, 0.0)), rng.choice(_windows())))
    assert len(cases) == 188
    monkeypatch.setenv(MASK, "0")
    FL._OUTLINES.clear()
    off = [FL.paste_head(frame, p, b, feather=f, strength=s, window=w) for b, p, f, s, w in cases]
    monkeypatch.setenv(MASK, "1")
    FL._MASKS.clear()
    FL._OUTLINES.clear()
    calls = _blur_counter(monkeypatch)
    on = [FL.paste_head(frame, p, b, feather=f, strength=s, window=w) for b, p, f, s, w in cases]
    blurs_first = len(calls)
    kept = {k: v.copy() for k, v in FL._MASKS.items()}
    on2 = [FL.paste_head(frame, p, b, feather=f, strength=s, window=w) for b, p, f, s, w in reversed(cases)][::-1]
    for i, (a, b, c) in enumerate(zip(off, on, on2)):
        assert np.array_equal(a, b) and np.array_equal(b, c), "case %d differs: box %r" % (i, cases[i][0])
    assert sum(1 for a in off if not np.array_equal(a, frame)) > 90             # the paste really changed these frames (strength 0 and a closed window change none)
    # 188 cases hold more boxes and edges than the cache keeps (64): it was emptied and filled again on the way, in both runs, and
    # the bytes are the same all the same; a mask is never made more than once per paste, and never written to
    assert 0 < blurs_first <= len(cases) and len(calls) <= 2 * len(cases)
    assert 0 < len(kept) <= FL._MASKS_CAP and 0 < len(FL._MASKS) <= FL._MASKS_CAP
    assert all(not v.flags.writeable for v in FL._MASKS.values())
    assert all(np.array_equal(FL._MASKS[k], v) for k, v in kept.items() if k in FL._MASKS)


def test_more_boxes_than_the_cache_keeps_still_paint_the_same_bytes(monkeypatch):
    frame = np.random.default_rng(1).integers(0, 255, (H, W, 3), dtype=np.uint8)
    pic = np.random.default_rng(2).integers(0, 255, (40, 40, 3), dtype=np.uint8)
    boxes = [(3 + (i % 5), 2 + (i % 3), 20 + i % 70, 16 + (i * 7) % 60) for i in range(3 * FL._MASKS_CAP + 5)]
    assert len({(b[2], b[3]) for b in boxes}) > FL._MASKS_CAP                  # the cache is emptied and filled again on the way
    monkeypatch.setenv(MASK, "0")
    off = [FL.paste_head(frame, pic, b) for b in boxes]
    monkeypatch.setenv(MASK, "1")
    FL._MASKS.clear()
    on = [FL.paste_head(frame, pic, b) for b in boxes + boxes][len(boxes):]
    assert all(np.array_equal(a, b) for a, b in zip(off, on))
    assert 0 < len(FL._MASKS) <= FL._MASKS_CAP


def test_two_threads_pasting_at_once_paint_the_same_bytes(monkeypatch):
    frame = np.random.default_rng(1).integers(0, 255, (H, W, 3), dtype=np.uint8)
    pic = np.random.default_rng(2).integers(0, 255, (40, 40, 3), dtype=np.uint8)
    boxes = [(2 + i % 4, 1 + i % 3, 18 + (i * 5) % 80, 14 + (i * 11) % 70) for i in range(120)]
    monkeypatch.setenv(MASK, "0")
    off = [FL.paste_head(frame, pic, b) for b in boxes]
    monkeypatch.setenv(MASK, "1")
    monkeypatch.setattr(FL, "_MASKS_CAP", 8)                    # a small cache: the two threads empty it under each other all the time
    FL._MASKS.clear()
    got, errs = {}, []

    def run(name, order):
        try:
            got[name] = {i: FL.paste_head(frame, pic, boxes[i]) for i in order}
        except Exception as e:  # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=run, args=("a", list(range(120)) * 3)),
          threading.Thread(target=run, args=("b", list(range(119, -1, -1)) * 3))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert not errs and set(got) == {"a", "b"}
    assert all(np.array_equal(off[i], got[n][i]) for n in got for i in range(120))


# ---- (b) the feed: the same slot state after every step ------------------------------------------------------------------------

def _state(live):
    return (live._line, live._ann, live._ann_pending, live._t0, live._end, live._svc_end, live._svc_line_end, live._tail_kept,
            tuple(sorted(live._seen)), tuple(map(tuple, live._pending)), tuple(live._ended), tuple(live._cancel),
            tuple(live._let_go_tx), live._ln, live._sr, getattr(live, "_close_why", ""), live._cut_at, live.lines_left)


def _run_script(script, monkeypatch, feed):
    monkeypatch.setenv(FEED, feed)
    clock = _Clock(1000.0)
    live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
    states = []
    for ev in script:
        if ev[0] == "clock":
            clock.t = round(clock.t + ev[1], 4)
        elif ev[0] == "announce":
            live.announce(ev[1], clock.t + ev[2], end=None if ev[3] is None else clock.t + ev[2] + ev[3])
        elif ev[0] == "cancel":
            live.announce(ev[1], state="cancelled")
        elif ev[0] == "feed":
            live.feed([[round(clock.t + dt, 4), BLOB] + ([name] if name else []) for dt, name in ev[1]], ev[2])
        elif ev[0] == "empty":
            live.feed([], 24000)
        elif ev[0] == "tail" and live._line is not None:
            live._svc_line_end = live._end + ev[1]              # the drawing service said where the line's last tail picture ends
        elif ev[0] == "cut":
            live.cut(clock.t)
        states.append(_state(live))
    return states


def _base_env(monkeypatch, tail="1", by_name="1"):
    for k, v in (("HOUSE_FLASHHEAD_ANNOUNCE", "1"), ("HOUSE_FLASHHEAD_TAIL_SHOWN", tail), ("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1"),
                 ("HOUSE_FLASHHEAD_LINE_BY_NAME", by_name)):
        monkeypatch.setenv(k, v)


def test_another_lines_sound_cuts_the_drawn_tail_with_every_setting_of_the_two_switches(monkeypatch):
    """The fault of 12-24, cured: an announced line is past its sound and inside its drawn tail; sound of another line arrives. The tail is
    cut at once and the new line is in hand, whatever the two switches say (before: with the one switch on the old tail stayed and the
    row was dropped)."""
    _base_env(monkeypatch)
    for mask, feed in (("0", "0"), ("1", "0"), ("0", "1"), ("1", "1")):
        monkeypatch.setenv(MASK, mask)
        monkeypatch.setenv(FEED, feed)
        clock = _Clock(1000.0)
        live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
        assert live.announce("L", 1000.0, end=1002.0)["ok"]
        clock.t = 1000.1
        live.feed([], 24000)                                    # the announced line opens at its own start
        live._svc_line_end = 1003.0
        clock.t = 1002.3                                        # past the line's sound, inside its drawn tail
        assert live._line == "L" and live._in_tail(clock.t)
        live.feed([[1002.3, BLOB, "M"]], 24000)                 # sound of another line that was not announced
        assert (live._line, len(live._pending)) == ("M", 1), (mask, feed)


def test_the_feed_switch_really_skips_the_walk_under_the_sound_and_walks_in_the_tail(monkeypatch):
    _base_env(monkeypatch)
    walks = []
    real = FL.line_by_name_on
    monkeypatch.setattr(FL, "line_by_name_on", lambda: (walks.append(1), real())[1])     # read once per walk of the sheet's rows
    rows = [[round(1000.0 + i * 0.1, 4), BLOB, "L"] for i in range(400)]
    for feed, want_sound, want_tail in (("0", 20, 5), ("1", 0, 5)):
        monkeypatch.setenv(FEED, feed)
        clock = _Clock(1000.0)
        live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
        assert live.announce("L", 1000.0, end=1040.0)["ok"]
        del walks[:]
        for p in range(20):                                     # under the line's sound
            clock.t = 1000.0 + p * 0.02
            live.feed(rows, 24000)
        assert len(walks) == want_sound, feed
        live._svc_line_end = 1041.0
        del walks[:]
        for p in range(5):                                      # in the drawn tail: the walk runs, so another line's sound can cut it
            clock.t = 1040.1 + p * 0.02
            live.feed(rows, 24000)
        assert len(walks) == want_tail, feed
        assert live._line == "L" and not live._pending and not live._seen


def _tail_episode(name):
    """An announced line whose sound ends, the service's word on its drawn tail, the clock inside that tail, then sound of another line."""
    return [("announce", name, 0.0, 1.0), ("clock", 0.1), ("empty",), ("tail", 0.8), ("clock", 1.2), ("feed", [(0.0, "X")], 24000)]


def _random_script(seed):
    rng = random.Random(seed)
    names = ["A", "B", "C", "A-s2", ""]
    script = []
    for _ in range(140):
        r = rng.random()
        if r < 0.30:
            script.append(("clock", rng.choice((0.02, 0.02, 0.1, 0.3, 0.7, 1.5))))
        elif r < 0.62:
            n = rng.randint(1, 6)
            script.append(("feed", [(round(rng.uniform(-1.5, 2.5), 2), rng.choice(names)) for _ in range(n)], rng.choice((24000, 22050, 0))))
        elif r < 0.72:
            script.append(("empty",))
        elif r < 0.84:
            script.append(("announce", rng.choice(names[:4]), round(rng.uniform(-0.2, 1.5), 2), rng.choice((None, 0.5, 1.0, 3.0))))
        elif r < 0.93:
            script.append(("tail", rng.choice((0.3, 0.8, 1.5))))
        elif r < 0.97:
            script.append(("cut",))
        else:
            script.append(("cancel", rng.choice(names[:4])))
    k = rng.randint(20, 120)                                    # the fault's own scene: first on a fresh slot, again in the middle of the run
    return _tail_episode("E0") + script[:k] + _tail_episode("E1") + script[k:]


def test_the_slot_state_is_the_same_after_every_step_of_random_runs(monkeypatch):
    import io
    cuts = 0
    for tail, by_name in (("1", "1"), ("1", "0"), ("0", "1")):
        _base_env(monkeypatch, tail=tail, by_name=by_name)
        for seed in range(120):
            script = _random_script(seed)
            said = io.StringIO()                                # the slot's own line per closed piece (stderr): read here for its "why"
            monkeypatch.setattr(sys, "stderr", said)
            off = _run_script(script, monkeypatch, "0")
            cuts_off = said.getvalue().count("sound cuts the tail")
            on = _run_script(script, monkeypatch, "1")
            cuts_on = said.getvalue().count("sound cuts the tail") - cuts_off
            for i, (a, b) in enumerate(zip(off, on)):
                assert a == b, "tail %s names %s seed %d step %d (%r)" % (tail, by_name, seed, i, script[i])
            assert cuts_on == cuts_off, "tail %s names %s seed %d: tails cut %d off, %d on" % (tail, by_name, seed, cuts_off, cuts_on)
            assert (cuts_off >= 1) if tail == "1" else (cuts_off == 0), (tail, by_name, seed, cuts_off)
            cuts += cuts_off
    assert cuts >= 240                                          # every run with the tail shown reached the rule the old shortcut skipped


def test_the_owed_verdicts_name_both_halves():
    import json
    rows = json.loads((ROOT / "config" / "owed-verdicts.json").read_text(encoding="utf-8"))
    rows = rows if isinstance(rows, list) else next(v for v in rows.values() if isinstance(v, list))
    by = {r.get("switch"): r for r in rows if r.get("status") == "open"}
    assert MASK in by and FEED in by
    assert "announced" not in by[MASK]["what"]                  # the mask's row no longer speaks for the feed
