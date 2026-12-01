"""A LINE CUT ON THE AIR (G2, 2026-11-25): "Crissa, stop" cut her voice, yet the slot painted 0.2 s more drawn frames
(it knew only the sound rows posted ahead) and the service drew the next clause nobody heard. The cut now reaches the
slot (the mailbox serves cut_at, the conductor's poller passes it): from the cut nothing drawn is painted and the
service drops the line. A behaviour change on a cut only. Also the slot's decision trace (HOUSE_FLASHHEAD_K_LOG)."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import cv2
import numpy as np

import flashhead_live as FL
import mouth_mailbox as MB

ROOT = Path(__file__).resolve().parents[1]
T0, FPS = 1000.0, 25.0
FRAME = np.full((180, 320, 3), 200, np.uint8)
MOUTH = (80, 60, 20, 10)


class Svc:
    def __init__(self, ks):
        self.ks, self.posts = set(ks), []

    def get(self, path):
        if path == "/health":
            return {"ok": True, "ready": True}
        line = path.split("line=")[1].split("&")[0]
        after = int(path.split("after=")[1])
        pics = []
        for k in sorted(self.ks):
            if k > after:
                ok, buf = cv2.imencode(".jpg", np.full((32, 32, 3), (10 + 3 * k) % 256, np.uint8))
                pics.append({"k": k, "jpg": base64.b64encode(buf.tobytes()).decode("ascii")})
        return {"line": line, "fps": FPS, "pictures": pics}

    def post(self, path, body):
        self.posts.append((path, body))
        return {"ok": True}


def _live(tmp_path, svc, t0=T0):
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    live = FL.Live(library=tmp_path, transport=svc, start=False, clock=lambda: t0)
    live.feed([[t0, base64.b64encode(np.zeros(int(4.0 * 24000), "<i2").tobytes()).decode("ascii")]], 24000)
    live.pump()
    return live


def test_after_a_cut_nothing_drawn_is_painted_and_the_service_drops_the_line(tmp_path):
    svc = Svc(range(100))
    live = _live(tmp_path, svc)
    for k in range(10):
        assert live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)[1] == ""       # drawn before the cut
    cut = T0 + 10 / FPS
    live.cut(cut)
    live.cut(cut)                                                          # the poller repeats it: acted on once
    for k in range(10, 30):
        out, why = live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)
        assert why == "her line was cut: today's paint" and out is FRAME   # pictures exist, none is painted
    live.pump()
    cancels = [b for p, b in svc.posts if p == "/line/cancel"]
    assert len(cancels) == 1 and cancels[0]["line"] == live._line
    assert not [b for p, b in svc.posts if p == "/line/end" and b["line"] == cancels[0]["line"]]


def test_an_old_cut_does_not_touch_a_newer_line(tmp_path):
    svc = Svc(range(100))
    live = _live(tmp_path, svc)
    live.cut(T0 - 5.0)                                                     # a cut of the line before this one
    assert live.paint(FRAME, MOUTH, T0 + 0.05)[1] == ""


def test_the_mailbox_serves_the_cut_and_the_conductor_passes_it_on():
    box = MB.Mailbox() if hasattr(MB, "Mailbox") else MB.MouthMailbox()
    import time
    now = time.time()
    box.ingest({"air_at": now, "frames": [[now + 0.1, 1]], "sr": 24000})
    box.ingest({"air_at": now, "air_until": now + 0.05, "cut": True})
    assert abs(box.snapshot()["cut_at"] - (now + 0.05)) < 1e-6
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'if W2L_MODE == "flashhead" and d.get("cut_at") is not None:' in src and "live.cut(float(cut_at))" in src


def test_the_decision_trace_says_why(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOUSE_FLASHHEAD_K_LOG", "1")
    svc = Svc(range(40, 100))                                              # nothing for the first 1.6 s
    live = _live(tmp_path, svc)
    for t in (0.30, 0.45, 0.60):                                           # asks with no picture for 0.30 s: left
        live.paint(FRAME, MOUTH, T0 + t)
    err = capsys.readouterr().err
    rec = json.loads(err.split("[flashhead-slot] ", 1)[1].splitlines()[0])
    assert rec["event"] == "left" and rec["since_t0_s"] == 0.6 and rec["k_first"] == 40
