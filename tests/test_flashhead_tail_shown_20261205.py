"""FAULT (nn), 12-05 (share RESULT-20261205-nn-drawn-line-tail-cut.md): since 11-30, 49 of 51 drawn lines on his Wall dropped the
drawn head the instant her SOUND ended: closed "no rows on the sheet" 0.000-0.021 s after the sound end, losing the 2.3-3.4 s of
quiet tail pictures the service drew to close her mouth and settle onto the loop frame (B1-B3, e825809db); the square snapped
to the filmed loop with no fade. His words: "Loks like she was going to tag on but swallowed it."

Cause: feed()'s empty-sheet branch keeps an announced line only while now < _sound_end() (e4's JOB 1 cure, 3c7e784aa /
0d3169fdf: a wiped mailbox closed a DRAWN line with 39 s of sound ahead). That cure is kept whole; the tail is added.

HOUSE_FLASHHEAD_TAIL_SHOWN=1 (dark): with loop anchors on and the service's tail end known, the line is kept through its drawn
tail to _line_end(); the fade-out over the last DISSOLVE_S plays; the next line's start, his speech, a stop end it at once;
in_line() (= "a line is on the air / in hand") reads False during the tail, in_tail() True. Off = today.

Fixture: his "You're welcome." r90989-3-p2, 12-05 13:19:37 (player.log 78174-78176, flashhead.log 20600-20612): t0
1796494777.202, sound end 1796494778.482 (1.28 s), the service's line_end_at 1796494781.682, 112 pictures at 25 a second
(4 chunks, k 0-111); 33 were shown (k 0-32), then "no rows on the sheet" at 1796494778.502."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import cv2
import numpy as np

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
NAME = "r90989-3-p2"
T0 = 1796494777.202
SOUND_END = 1796494778.482
LINE_END = 1796494781.682
FPS = 25.0
N_PICS = 112
SEMI = 48.0                                    # the player paints 48 frames a second (61 semiframes = 33 pictures)
FRAME = np.full((180, 320, 3), 200, np.uint8)
MOUTH = (80, 60, 20, 10)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class Svc:
    """The drawing service as it answered for r90989-3-p2: 112 pictures and its line_end_at."""

    def __init__(self):
        self.posts = []

    def get(self, path):
        if path == "/health":
            return {"ok": True, "ready": True}
        line = path.split("line=")[1].split("&")[0]
        after = int(path.split("after=")[1])
        pics = []
        for k in range(N_PICS):
            if k > after:
                ok, buf = cv2.imencode(".jpg", np.full((32, 32, 3), (10 + 2 * k) % 256, np.uint8))
                pics.append({"k": k, "jpg": base64.b64encode(buf.tobytes()).decode("ascii")})
        return {"line": line, "fps": FPS, "pictures": pics, "line_end_at": LINE_END}

    def post(self, path, body):
        self.posts.append((path, body))
        return {"ok": True}


def _env(monkeypatch, on: bool):
    for k, v in {"HOUSE_FLASHHEAD_ANNOUNCE": "1", "HOUSE_FLASHHEAD_EMPTY_SHEET_KEEPS": "1", "HOUSE_FLASHHEAD_LINE_BY_NAME": "1",
                 "HOUSE_FLASHHEAD_LOOP_ANCHORS": "1", "HOUSE_FLASHHEAD_GAP_FROM_SOUND": "1", "HOUSE_FLASHHEAD_JOIN": "0",
                 "HOUSE_FLASHHEAD_LINE_GAP_S": "0.5"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("HOUSE_FLASHHEAD_STOP_DISSOLVE_S", raising=False)
    if on:
        monkeypatch.setenv("HOUSE_FLASHHEAD_TAIL_SHOWN", "1")
    else:
        monkeypatch.delenv("HOUSE_FLASHHEAD_TAIL_SHOWN", raising=False)


def _line(tmp_path, monkeypatch, on: bool):
    """His line as it ran: announced with its end, its pictures fetched, painted through its sound."""
    _env(monkeypatch, on)
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    clock = Clock(T0 - 0.5)
    svc = Svc()
    live = FL.Live(library=tmp_path, transport=svc, start=False, clock=clock)
    assert live.announce(NAME, T0, end=SOUND_END)["state"] == "open"
    live.pump()
    assert live._svc_line_end == LINE_END and len(live._pics) == N_PICS
    shown = set()
    i = 0
    while True:                                    # the painter's frames (48 a second) through her sound, the empty sheet each
        now = T0 + i / SEMI + 0.001
        if now >= SOUND_END:
            break
        clock.t = now
        live.feed([], 24000)
        out, why = live.paint(FRAME, MOUTH, now)
        if why == "":
            shown.add(int((now - T0) * FPS))
        i += 1
    return live, clock, svc, shown


def _paint_from(live, clock, start, stop=LINE_END + 0.2, before=None):
    """The painter's frames from `start`: (k, why, strength) for each, the empty sheet read first as the conductor does."""
    seen = []
    i = int(np.ceil((start - T0) * SEMI))
    while True:
        now = T0 + i / SEMI + 0.001
        if now >= stop:
            break
        if before is not None:
            before(now)
        clock.t = now
        live.feed([], 24000)
        out, why = live.paint(FRAME, MOUTH, now)
        diff = float(np.abs(out.astype(np.float32) - FRAME.astype(np.float32)).max()) if out is not FRAME else 0.0
        seen.append((int((now - T0) * FPS), why, diff, now))
        i += 1
    return seen


def test_off_is_today_the_tail_is_cut_at_the_sound_end(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=False)
    assert set(range(32)) <= shown <= set(range(33))                      # k 0-31/32 (his Wall: 0-32), never the tail
    clock.t = SOUND_END + 0.02
    live.feed([], 24000)
    assert live._line is None and live._close_why == "no rows on the sheet"
    assert live.in_tail(SOUND_END + 0.5) is False


def test_on_all_112_pictures_are_shown_and_the_line_ends_at_its_tail(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    seen = _paint_from(live, clock, SOUND_END)
    shown |= {k for k, why, d, now in seen if why == ""}
    assert shown == set(range(N_PICS))
    assert live._line is None and live._close_why == "its drawn tail ended"                                   # every picture the service drew, once each
    assert live._line is None or clock.t >= LINE_END


def test_on_the_square_fades_to_nothing_over_the_last_dissolve(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    seen = _paint_from(live, clock, SOUND_END)
    full = [d for k, why, d, now in seen if why == "" and now < LINE_END - FL.DISSOLVE_S]
    last = [d for k, why, d, now in seen if why == "" and now >= LINE_END - FL.DISSOLVE_S]
    assert full and last
    # strength = (line_end - now) / DISSOLVE_S: the drawn square's difference from the frame shrinks to near 0
    assert last[-1] < 0.2 * max(full)
    assert all(a >= b - 1.0 for a, b in zip(last, last[1:]))              # never back up


def test_on_speaking_reads_false_during_the_tail(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    assert live.in_line(SOUND_END - 0.1) is True and live.in_tail(SOUND_END - 0.1) is False
    for dt in (0.0, 0.5, 1.5, 3.0):
        clock.t = SOUND_END + dt
        live.feed([], 24000)
        assert live._line == NAME
        assert live.in_line(SOUND_END + dt) is False                      # never "on the air / in hand" in the tail
        assert live.in_tail(SOUND_END + dt) is True
    assert live.in_tail(LINE_END + 0.01) is False


def test_on_the_next_announced_line_at_plus_1s_cuts_the_tail(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    nxt = SOUND_END + 1.0
    clock.t = SOUND_END + 0.5
    live.feed([], 24000)
    assert live.announce("r90989-3-p3", nxt)["state"] == "pending"        # row 7: never before its own t0
    assert live._line == NAME
    clock.t = nxt
    live.feed([], 24000)
    assert live._line == "r90989-3-p3"
    assert live.in_tail(nxt) is False


def test_on_a_row_of_another_unannounced_line_at_plus_1s_cuts_the_tail(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    nxt = SOUND_END + 1.0
    clock.t = nxt
    blob = base64.b64encode(b"\x01\x00" * 2400).decode()
    live.feed([[nxt, blob, "prep-1-2"]], 24000)
    assert live._line == "prep-1-2"


def test_on_his_speech_at_plus_1s_cuts_the_tail(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    at = SOUND_END + 1.0
    hear = {"ear": {"in_utterance": False}}
    clock.t = SOUND_END + 0.6
    assert live.ear_round(lambda: hear) is False                          # quiet room: the tail goes on
    assert live.in_tail(clock.t) is True
    hear = {"ear": {"in_utterance": True}}
    clock.t = at
    assert live.ear_round(lambda: hear) is True
    assert live.in_tail(at) is False and live.in_line(at) is False
    out, why = live.paint(FRAME, MOUTH, at + 0.01)
    assert out is FRAME                                                   # nothing drawn after his first word
    clock.t = at + 0.05
    live.feed([], 24000)
    assert live._line is None and live._close_why == "the tail was cut: his speech"


def test_on_his_speech_inside_the_grace_is_not_taken_for_her_echo(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    clock.t = SOUND_END + 0.1                                             # her last sound may still be on its way to the ear
    assert live.ear_round(lambda: {"ear": {"in_utterance": True}}) is False
    assert live.in_tail(clock.t) is True


def test_on_a_stop_cuts_the_tail_at_once(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    at = SOUND_END + 1.0
    clock.t = at
    assert live.tail_cut(at, "stop") is True
    out, why = live.paint(FRAME, MOUTH, at + 0.01)
    assert out is FRAME and live.in_tail(at + 0.01) is False
    assert not [b for p, b in svc.posts if p == "/line/cancel"]           # never a cancel: it would drop a queued next piece


def test_on_a_mailbox_cut_in_the_tail_ends_it(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    at = SOUND_END + 0.8
    live.cut(at)
    out, why = live.paint(FRAME, MOUTH, at + 0.01)
    assert out is FRAME and live.in_tail(at + 0.01) is False


def test_on_tail_cut_off_is_a_no_op(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=False)
    assert live.tail_cut(SOUND_END - 0.5, "stop") is False and live._line == NAME
    assert live.ear_round(lambda: {"ear": {"in_utterance": True}}) is False


def test_on_the_helper_closes_the_line_after_its_tail(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    clock.t = SOUND_END + 0.3
    live.feed([], 24000)
    assert live._line == NAME
    clock.t = LINE_END + 0.05
    live.pump()                                                           # no paint call needed: the helper's round
    assert live._line is None and live._close_why == "its drawn tail ended"


def test_on_without_loop_anchors_today_s_close(tmp_path, monkeypatch):
    live, clock, svc, shown = _line(tmp_path, monkeypatch, on=True)
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "0")
    clock.t = SOUND_END + 0.02
    live.feed([], 24000)
    assert live._line is None


def test_the_conductor_asks_the_slot_in_the_tail_after_her_mouth_has_stopped():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert "def _flashhead_tail(" in src
    assert "self._flashhead_tail(base, dt)" in src                       # the idle path asks it (HOUSE_MOUTH_IDLE_REST=0 too)
    assert 'live.in_tail(time.time())' in src                             # _flashhead_through paints in the tail
    assert '_flashhead_tail_cut("stop")' in src                           # /v1/stop ends a tail
