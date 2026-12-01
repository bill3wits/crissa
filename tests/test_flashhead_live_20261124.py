"""FlashHead's pictures in the conductor's slot (lib/flashhead_live, 2026-11-24, slice 1).

No card, no torch, no running service: a fake service answers the two calls the slot makes. What is pinned: the
picture shown is the one for the frame's own moment; a late picture, a silent service or an unknown head box is a miss
with a plain reason and the frame comes back untouched (so the tiles paint); the paste lands in the library's box,
scaled to the frame, with a soft edge that stays solid on the frame's own border; nothing raises into the paint loop.
"""
from __future__ import annotations

import base64
import json
import urllib.error

import cv2
import numpy as np
import pytest

import flashhead_live as FL

T0 = 1000.0
FPS = 25.0


def _row(pts: float, seconds: float = 3.0, sr: int = 24000) -> list:
    pcm = np.full(int(seconds * sr), 1000, dtype="<i2").tobytes()
    return [round(pts, 4), base64.b64encode(pcm).decode("ascii")]


def _jpg(value: int, size: int = 64) -> str:
    img = np.full((size, size, 3), value, np.uint8)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    assert ok
    return base64.b64encode(buf.tobytes()).decode("ascii")


class FakeService:
    """Answers /health, /line/feed, /line/end and /pictures the way scripts/flashhead-service.py does."""

    def __init__(self, n_pictures: int = 28, box=None, frame_wh=None, down: bool = False) -> None:
        self.n = n_pictures
        self.box, self.frame_wh = box, frame_wh
        self.down = down
        self.posts: list = []
        self.gets: list = []

    def _check(self):
        if self.down:
            raise urllib.error.URLError("connection refused")

    def post(self, path, body):
        self._check()
        self.posts.append((path, json.loads(json.dumps(body))))
        return {"ok": True}

    def get(self, path):
        self._check()
        self.gets.append(path)
        if path == "/health":
            return {"ok": True, "ready": True, "head_box": self.box, "frame_wh": self.frame_wh}
        line = path.split("line=")[1].split("&")[0]
        after = int(path.split("after=")[1])
        # picture k is a flat grey of value 20 + 7 k, so a test can read back which one was pasted
        pics = [{"k": k, "t": T0 + k / FPS, "jpg": _jpg((20 + 7 * k) % 256)} for k in range(self.n) if k > after]
        return {"line": line, "fps": FPS, "t0": T0, "pictures": pics}


def _library(tmp_path, box=(40, 0, 100, 100), frame_wh=(320, 180)):
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": list(box), "frame_wh": list(frame_wh),
                                                         "still": "anchor.png"}))
    return tmp_path


def _live(tmp_path, svc, library=True, **kw):
    return FL.Live(library=_library(tmp_path) if library else None, transport=svc, start=False,
                   clock=lambda: T0, **kw)


FRAME = np.full((180, 320, 3), 200, np.uint8)
MOUTH = (80, 60, 20, 10)


def test_picture_is_picked_by_the_frames_own_moment(tmp_path):
    svc = FakeService()
    live = _live(tmp_path, svc)
    live.feed([_row(T0), _row(T0 + 0.1)], 24000)
    live.pump()
    # the sound went out once, with the line's start
    feeds = [b for p, b in svc.posts if p == "/line/feed"]
    assert len(feeds) == 1 and feeds[0]["t0"] == T0 and len(feeds[0]["rows"]) == 2
    for k in (0, 5, 27):
        out, why = live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)
        assert why == ""
        centre = int(out[50, 90, 0])                       # the middle of the 100 px box at x 40, y 0
        assert abs(centre - (20 + 7 * k)) <= 3, (k, centre)
    assert live.gens == 3 and live.misses == 0


def test_a_late_picture_is_a_miss_with_a_reason_and_the_frame_is_untouched(tmp_path):
    svc = FakeService(n_pictures=0)
    live = _live(tmp_path, svc)
    live.feed([_row(T0)], 24000)
    live.pump()
    out, why = live.paint(FRAME, MOUTH, T0 + 0.1)          # inside the takeover window, nothing drawn yet
    assert why.startswith("picture late (")
    assert out is FRAME
    assert live.misses == 1 and live.why == {"picture late": 1}
    # past the takeover window the whole line is left to the tiles (NEVER A FLASH, 2026-11-24)
    out, why = live.paint(FRAME, MOUTH, T0 + 30 / FPS)
    assert why.startswith("started too late, line left to the tiles (picture late") and out is FRAME


def test_before_any_sound_and_before_the_first_picture_are_misses(tmp_path):
    live = _live(tmp_path, FakeService())
    out, why = live.paint(FRAME, MOUTH, T0)
    assert why == "no sound for a line yet" and out is FRAME
    live.feed([_row(T0)], 24000)
    live.pump()
    _, why = live.paint(FRAME, MOUTH, T0 - 0.5)
    assert why.startswith("before the line's first picture")


def test_a_silent_service_is_a_miss_and_never_raises(tmp_path):
    svc = FakeService(down=True)
    live = _live(tmp_path, svc)
    live.feed([_row(T0)], 24000)
    live.pump()                                            # must not raise
    out, why = live.paint(FRAME, MOUTH, T0 + 0.2)
    assert why.startswith("drawing service not answering (")
    assert out is FRAME
    # the sound is kept and goes out once the service answers again
    svc.down = False
    live._retry_at = 0.0
    live.pump()
    assert [p for p, _ in svc.posts].count("/line/feed") == 1
    _, why = live.paint(FRAME, MOUTH, T0 + 0.2)
    assert why == ""


def test_pictures_in_hand_still_paint_when_the_service_drops(tmp_path):
    svc = FakeService()
    live = _live(tmp_path, svc)
    live.feed([_row(T0)], 24000)
    live.pump()
    svc.down = True
    live.feed([_row(T0 + 0.1)], 24000)
    live.pump()
    _, why = live.paint(FRAME, MOUTH, T0 + 0.2)
    assert why == ""
    # no picture for this moment and the service silent: the last picture is held (never a flash), then the line let go
    out, why = live.paint(FRAME, MOUTH, T0 + 2.0)
    assert why == "" and out is not FRAME and live.holds == 1
    _, why = live.paint(FRAME, MOUTH, T0 + 2.0 + FL.HOLD_CAP_S + 0.05)
    assert why.startswith("let go of the line (drawing service not answering")


def test_head_box_unknown_is_a_miss(tmp_path):
    live = _live(tmp_path, FakeService(box=None), library=False)
    live.feed([_row(T0)], 24000)
    live.pump()
    out, why = live.paint(FRAME, MOUTH, T0 + 0.1)
    assert why.startswith("head box unknown") and out is FRAME


def test_the_service_box_is_used_when_the_library_has_none(tmp_path):
    live = _live(tmp_path, FakeService(box=[40, 0, 100, 100], frame_wh=[320, 180]), library=False)
    live.feed([_row(T0)], 24000)
    live.pump()
    _, why = live.paint(FRAME, MOUTH, T0 + 0.1)
    assert why == ""
    assert live.state()["head_box_from"] == "service"


def test_no_mouth_in_shot_keeps_her_film(tmp_path):
    live = _live(tmp_path, FakeService())
    live.feed([_row(T0)], 24000)
    live.pump()
    out, why = live.paint(FRAME, None, T0 + 0.1)
    assert why == "no mouth in shot on this frame" and out is FRAME


def test_nothing_raises_into_the_paint_loop(tmp_path):
    live = _live(tmp_path, FakeService())
    live.feed([_row(T0)], 24000)
    live.pump()
    out, why = live.paint(None, MOUTH, T0 + 0.1)
    assert why and out is None
    _, why = live.paint(np.zeros((10,), np.uint8), MOUTH, T0 + 0.1)
    assert why
    # garbage rows and a garbage answer are skipped, not raised
    live.feed([None, ["x"], [T0 + 0.3, 5]], 24000)
    live._take(live._line, {"line": live._line, "pictures": [{"k": "a"}, {"jpg": "!!"}, None]})


def test_box_is_scaled_from_the_librarys_picture_size_to_the_frame():
    rec = FL._box_record({"head_box": [400, 0, 500, 500], "frame_wh": [1280, 720]})
    box, why = FL.box_for_frame(rec, (640, 360))
    assert why == "" and box == (200, 0, 250, 250)
    box, why = FL.box_for_frame(rec, (1280, 720))
    assert box == (400, 0, 500, 500)
    # a box with no size of its own must fit the frame as it is
    bad = FL._box_record({"head_box": [400, 0, 500, 500]})
    box, why = FL.box_for_frame(bad, (736, 400))
    assert box is None and why.startswith("head box is outside this frame")


def test_the_paste_has_a_soft_edge_and_a_solid_side_on_the_frames_border():
    frame = np.zeros((200, 300, 3), np.uint8)
    pic = np.full((50, 50, 3), 255, np.uint8)
    out = FL.paste_head(frame, pic, (100, 50, 100, 100), feather=0.1)
    assert out[100, 150, 0] >= 250                        # the middle is the picture
    assert out[50, 150, 0] < 60                           # the box's top edge is mostly her frame
    assert out[100, 100, 0] < 60                          # and its left edge
    row = out[100, 100:150, 0].astype(int)
    assert all(b >= a for a, b in zip(row, row[1:]))      # a ramp, not a step
    assert out[49, 150, 0] == 0 and out[150, 150, 0] == 0 # nothing outside the box
    # a box on the frame's top: the top rows are solid picture (the frame's own edge, nothing to blend with)
    top = FL.paste_head(frame, pic, (100, 0, 100, 100), feather=0.1)
    assert top[0, 150, 0] >= 250
    assert top[99, 150, 0] < 60


def test_a_gap_starts_a_new_line_and_the_old_one_is_ended(tmp_path):
    svc = FakeService()
    live = _live(tmp_path, svc)
    live.feed([_row(T0)], 24000)
    first = live._line
    live.pump()
    live.feed([_row(T0), _row(T0 + 10.0)], 24000)        # the mailbox swapped in the next line's rows
    assert live._line != first
    live.pump()
    assert ("/line/end", {"line": first}) in svc.posts
    feeds = [b for p, b in svc.posts if p == "/line/feed"]
    assert feeds[-1]["t0"] == T0 + 10.0 and len(feeds[-1]["rows"]) == 1


def test_an_empty_read_ends_the_line_and_rows_are_sent_once(tmp_path):
    svc = FakeService()
    live = _live(tmp_path, svc)
    rows = [_row(T0), _row(T0 + 0.1)]
    live.feed(rows, 24000)
    live.feed(rows, 24000)
    live.pump()
    live.feed(rows, 24000)
    live.pump()
    assert sum(len(b["rows"]) for p, b in svc.posts if p == "/line/feed") == 2
    line = live._line
    live.feed([], 24000)
    assert live._line is None
    live.pump()
    assert ("/line/end", {"line": line}) in svc.posts
    _, why = live.paint(FRAME, MOUTH, T0 + 0.1)
    assert why == "no sound for a line yet"


def test_the_slot_has_every_field_the_conductor_reads(tmp_path):
    live = _live(tmp_path, FakeService())
    for name in ("ok", "err", "provider", "ms", "misses", "gens", "holds", "fps", "is_flashhead"):
        assert hasattr(live, name), name
    assert live.ok is True and live.err == "" and isinstance(live.sess.load_s, float)
    live.fps = 8.0                                         # the conductor's grid writes it; harmless here
    assert "CUDA" in live.provider


def test_old_pictures_are_dropped(tmp_path):
    now = {"t": T0}
    svc = FakeService(n_pictures=200)
    live = FL.Live(library=_library(tmp_path), transport=svc, start=False, clock=lambda: now["t"])
    live.feed([_row(T0)], 24000)
    live.pump()
    assert len(live._pics) == 200
    now["t"] = T0 + FL.KEEP_S + 2.0
    live.pump()
    assert min(live._pics) >= int((2.0) * FPS)


def test_the_slot_never_loads_torch():
    import subprocess
    import sys
    from pathlib import Path

    lib = str(Path(__file__).resolve().parents[1] / "lib")
    code = ("import sys; sys.path.insert(0, %r); import flashhead_live; "
            "assert 'torch' not in sys.modules, 'torch was loaded'" % lib)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_gap_from_sound_a_piece_inside_the_old_lines_tail_is_a_new_line(tmp_path, monkeypatch):
    """(opus 11-27, case 8) with loop anchors on, the line's end reaches its tail pictures (2.24 s past her sound); the next
    piece of her reply, starting 2.5 s after her sound ended, was glued to the old line. With HOUSE_FLASHHEAD_GAP_FROM_SOUND=1
    it starts a line of its own; off = today (glued)."""
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    for on in ("0", "1"):
        monkeypatch.setenv("HOUSE_FLASHHEAD_GAP_FROM_SOUND", on)
        live = _live(tmp_path, FakeService())
        live.feed([_row(T0, seconds=3.0)], 24000)                     # her sound: T0 -> T0 + 3.0
        first = live._line
        live._svc_line_end = T0 + 3.0 + 2.24                         # the service's last tail picture
        live.feed([_row(T0 + 5.5, seconds=1.0)], 24000)              # the next piece: 2.5 s after her sound
        assert (live._line != first) == (on == "1"), on


class _Refuses(FakeService):
    """Answers /line/feed with a 400 (the service up, this line refused), everything else as the fake does."""

    def post(self, path, body):
        if path == "/line/feed":
            self.posts.append((path, json.loads(json.dumps(body))))
            import io
            raise urllib.error.HTTPError("http://x/line/feed", 400, "Bad Request", {},
                                         io.BytesIO(b'{"why": "busy: a line is being drawn for her now"}'))
        return super().post(path, body)


def test_refused_not_down_a_400_leaves_that_line_once_and_keeps_the_service_up(tmp_path, monkeypatch):
    """(opus 11-27, case 8) a 400 on a feed: with HOUSE_FLASHHEAD_REFUSED_NOT_DOWN=1 the line is left to the tiles once,
    its rows are never re-sent, and the service stays up (lead_ready stays True for house-speak's next piece). Off = today:
    marked down, the rows re-sent."""
    for on in ("0", "1"):
        monkeypatch.setenv("HOUSE_FLASHHEAD_REFUSED_NOT_DOWN", on)
        svc = _Refuses()
        live = _live(tmp_path, svc)
        live.ping()
        assert live.lead_ready()
        live.feed([_row(T0)], 24000)
        live.pump()
        n = sum(1 for p, _ in svc.posts if p == "/line/feed")
        live._retry_at = 0.0
        live.feed([_row(T0 + 1.0, seconds=1.0)], 24000)
        live.pump()
        again = sum(1 for p, _ in svc.posts if p == "/line/feed") - n
        if on == "1":
            assert live._up is True and live.lead_ready() and live.lines_left == 1 and again == 0
            assert any("refused this line" in k for k in live.left_why)
        else:
            assert live._up is False and not live.lead_ready() and again == 1


def test_line_by_name_a_piece_named_for_its_own_service_line_opens_it_even_inside_the_gap(tmp_path, monkeypatch):
    """(opus 11-27, the 1.0.20 gate's cause C: in both runs every piece starting < LINE_GAP_S after the one before was let
    go - the slot kept it on the old line, the service had it prepared as its own and refused the old name as stale) with
    HOUSE_FLASHHEAD_LINE_BY_NAME=1 a row naming its line opens THAT line under that name, the line before's leftover rows
    never take it back, and an unnamed row inside the gap stays. Off = today (glued to the old line)."""
    monkeypatch.setenv("HOUSE_FLASHHEAD_GAP_FROM_SOUND", "1")
    for on in ("0", "1"):
        monkeypatch.setenv("HOUSE_FLASHHEAD_LINE_BY_NAME", on)
        svc = FakeService()
        live = _live(tmp_path, svc)
        live.feed([_row(T0, seconds=3.0) + ["prep-A"]], 24000)            # the clause: T0 -> T0 + 3.0
        first = live._line
        live.feed([_row(T0 + 4.0, seconds=1.0) + ["prep-B"]], 24000)      # the next piece, 1.0 s after (< 2.0)
        if on == "0":
            assert live._line == first == "%.3f" % T0                     # today: glued, the name ignored
            continue
        assert first == "prep-A" and live._line == "prep-B" and live._t0 == T0 + 4.0
        live.feed([_row(T0 + 2.5, seconds=0.5) + ["prep-A"]], 24000)      # a leftover row of the line before
        assert live._line == "prep-B"
        live.feed([_row(T0 + 5.2, seconds=0.5)], 24000)                   # unnamed, inside the gap: stays
        assert live._line == "prep-B"
        live.ping()
        live.pump()
        assert any(p == "/line/feed" and b.get("line") == "prep-B" for p, b in svc.posts)
