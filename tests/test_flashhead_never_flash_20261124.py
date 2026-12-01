"""NEVER A FLASH (the owner 2026-11-24: "for the illusion of concious avatar we cannot allow even one of these mouths to flash
... Flashing any deformed mouth, even one is what we must prevent"). A line is all drawn head, or all tiles, or drawn head
then ONE let-go; never back and forth. A fake drawing service and a fake clock; no card."""
from __future__ import annotations

import base64
import json

import cv2
import numpy as np

import flashhead_live as FL

T0 = 1000.0
FPS = 25.0
FRAME = np.full((180, 320, 3), 200, np.uint8)
MOUTH = (80, 60, 20, 10)


def _val(k):
    return (10 + 3 * k) % 256


class Svc:
    def __init__(self, ks):
        self.ks = set(ks)

    def get(self, path):
        if path == "/health":
            return {"ok": True, "ready": True}
        line = path.split("line=")[1].split("&")[0]
        after = int(path.split("after=")[1])
        pics = []
        for k in sorted(self.ks):
            if k > after:
                ok, buf = cv2.imencode(".jpg", np.full((32, 32, 3), _val(k), np.uint8), [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                pics.append({"k": k, "jpg": base64.b64encode(buf.tobytes()).decode("ascii")})
        return {"line": line, "fps": FPS, "pictures": pics}

    def post(self, path, body):
        return {"ok": True}


def _row(pts, seconds=4.0):
    return [pts, base64.b64encode(np.zeros(int(seconds * 24000), "<i2").tobytes()).decode("ascii")]


def _live(tmp_path, ks, t0=T0):
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    live = FL.Live(library=tmp_path, transport=Svc(ks), start=False, clock=lambda: t0)
    live.feed([_row(t0)], 24000)
    live.pump()
    return live


def _at(k, t0=T0):
    return t0 + k / FPS + 0.01


def test_a_one_frame_gap_holds_the_last_picture(tmp_path):
    live = _live(tmp_path, [k for k in range(21) if k != 10])
    outs = [live.paint(FRAME, MOUTH, _at(k)) for k in range(21)]
    assert all(why == "" for _, why in outs)
    assert abs(int(outs[10][0][50, 90, 0]) - _val(9)) <= 3          # frame 10 shows picture 9 again
    assert live.holds == 1 and live.held_why == {"no picture for this moment": 1}
    assert live.let_go == 0 and live.lines_drawn == 1


def test_a_gap_past_the_cap_lets_go_once_and_never_comes_back_on_that_line(tmp_path):
    live = _live(tmp_path, list(range(5)) + list(range(20, 60)))
    whys = [live.paint(FRAME, MOUTH, _at(k))[1] for k in range(40)]
    held = [k for k in range(5, 20) if whys[k] == ""]
    assert held and max(held) / FPS - 5 / FPS <= FL.HOLD_CAP_S + 1e-9       # held no longer than the cap
    first_go = next(k for k, w in enumerate(whys) if w)
    assert whys[first_go].startswith("let go of the line (")
    assert all(w for w in whys[first_go:])                                   # pictures from 20 on are NOT taken back
    assert live.let_go == 1 and live.let_go_why == {"no picture for this moment": 1}
    assert live.state()["line_state"] == "let_go"


def test_a_line_whose_drawn_head_comes_too_late_stays_on_the_tiles(tmp_path):
    live = _live(tmp_path, range(10, 60))                                     # first picture at 0.40 s
    whys = [live.paint(FRAME, MOUTH, _at(k))[1] for k in range(40)]
    early = [w for k, w in enumerate(whys) if k / FPS + 0.01 <= FL.TAKEOVER_S]
    assert early and all(w.startswith("no picture for this moment") for w in early)   # today's paint while it may start
    left = next(k for k, w in enumerate(whys) if w.startswith("started too late"))
    assert all(w == "this line is left to the tiles" for w in whys[left + 1:])
    assert live.lines_left == 1 and live.lines_drawn == 0 and live.gens == 0


def test_a_painters_own_reason_is_held_then_let_go_like_a_late_picture(tmp_path):
    live = _live(tmp_path, range(60))
    assert live.paint(FRAME, MOUTH, _at(0))[1] == ""
    out, why = live.paint(FRAME, MOUTH, _at(1), fail="head moving (3.0 w/s)")
    assert why == "" and live.held_why == {"head moving": 1}
    _, why = live.paint(FRAME, None, _at(2), fail="no mouth box on this frame (head back)")
    assert why == ""
    _, why = live.paint(FRAME, MOUTH, _at(1) + FL.HOLD_CAP_S + 0.05, fail="head moving (3.0 w/s)")
    assert why.startswith("let go of the line (head moving")
    assert live.paint(FRAME, MOUTH, _at(20))[1] == "this line was let go: today's paint to its end"


def test_a_new_line_starts_fresh(tmp_path):
    live = _live(tmp_path, list(range(3)))
    for k in range(20):
        live.paint(FRAME, MOUTH, _at(k))
    assert live.state()["line_state"] == "let_go"
    live.feed([_row(T0 + 10.0)], 24000)                                      # the next line (a gap past LINE_GAP_S)
    assert live.state()["line_state"] == "waiting"
    live._tx = Svc(range(30))
    live.pump()
    assert live.paint(FRAME, MOUTH, _at(0, T0 + 10.0))[1] == ""
    assert live.lines_drawn == 2


def test_the_end_of_the_line_is_not_a_let_go(tmp_path):
    live = _live(tmp_path, range(200))
    assert live.paint(FRAME, MOUTH, _at(0))[1] == ""
    live._pics.clear()
    assert live.paint(FRAME, MOUTH, T0 + 4.5)[1] == "after the line's last sound"
    assert live.let_go == 0 and live.holds == 0


def test_the_counters_are_in_the_state(tmp_path):
    st = _live(tmp_path, range(5)).state()
    for key in ("painted", "held", "held_reasons", "let_go", "let_go_reasons", "lines_drawn", "lines_left_to_tiles",
                "left_reasons", "frames_on_todays_paint", "line_state"):
        assert key in st, key
    assert FL.HOLD_CAP_S == 0.32 and FL.TAKEOVER_S == 0.24


def test_the_takeover_window_counts_from_the_painters_first_ask(tmp_path):
    # G2 11-25: lines with every picture in hand were left because the painter first asked 0.4 s after the line's first
    # sound row (the voice's own silence); nothing had painted them, so there was no flash to avoid
    live = _live(tmp_path, range(60))
    out, why = live.paint(FRAME, MOUTH, T0 + 0.42)                          # the first ask, 0.42 s after t0
    assert why == "" and live.lines_drawn == 1 and live.lines_left == 0
    assert all(live.paint(FRAME, MOUTH, _at(k))[1] == "" for k in range(11, 30))


def test_asks_that_find_no_picture_for_the_window_still_leave_the_line(tmp_path):
    live = _live(tmp_path, range(20, 60))                                   # nothing until 0.80 s
    whys = [live.paint(FRAME, MOUTH, T0 + 0.40 + i / 48.0)[1] for i in range(30)]   # first ask at 0.40 s, no picture
    assert any(w.startswith("started too late") for w in whys)               # 0.24 s of asks with none: tiles keep it
    assert live.lines_drawn == 0 and live.lines_left == 1
