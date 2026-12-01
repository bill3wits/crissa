"""THE PAINTED-PICTURE LOG (G4, foreman dd 2026-11-25; DARK behind HOUSE_FLASHHEAD_K_LOG=1): the slot records which drawn
picture k it painted on each frame of the line, so "never shown" pictures are counted by the painter, not guessed from a
proof's capture (which samples at about the drawing's own rate and so shows skip / repeat pairs of its own). Off = today:
state() carries no such field and paint() keeps no record. A fake drawing service and a fake clock; no card."""
from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path

import cv2
import numpy as np

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
T0, FPS = 1000.0, 25.0
FRAME = np.full((180, 320, 3), 200, np.uint8)
MOUTH = (80, 60, 20, 10)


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
                ok, buf = cv2.imencode(".jpg", np.full((32, 32, 3), (10 + 3 * k) % 256, np.uint8))
                pics.append({"k": k, "jpg": base64.b64encode(buf.tobytes()).decode("ascii")})
        return {"line": line, "fps": FPS, "pictures": pics}

    def post(self, path, body):
        return {"ok": True}


def _live(tmp_path, ks, t0=T0):
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    live = FL.Live(library=tmp_path, transport=Svc(ks), start=False, clock=lambda: t0)
    live.feed([[t0, base64.b64encode(np.zeros(int(4.0 * 24000), "<i2").tobytes()).decode("ascii")]], 24000)
    live.pump()
    return live


def test_off_is_today(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_K_LOG", raising=False)
    live = _live(tmp_path, range(30))
    for k in range(20):
        live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)
    assert "k_painted" not in live.state() and live._k_log == []


def test_the_painter_counts_what_it_painted_held_and_never_painted(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_K_LOG", "1")
    live = _live(tmp_path, [k for k in range(30) if k != 10])        # picture 10 never arrives: held once
    # 48 paints a second: every picture is painted about twice; one moment (k = 15) is never asked for (a skipped frame)
    times = [T0 + i / 48.0 + 0.001 for i in range(48)]
    times = [t for t in times if int((t - T0) * FPS) != 15]
    for t in times:
        assert live.paint(FRAME, MOUTH, t)[1] == ""
    kp = live.state()["k_painted"]
    assert kp["first"] == 0 and kp["last"] == 24
    assert kp["never_painted_ks"] == [10, 15] and kp["never_painted"] == 2   # 10: held over; 15: never asked
    assert kp["held"] == 2                                                   # both paints of moment 10 held picture 9
    assert kp["frames"] == len(times) and kp["repeated"] >= 20               # 48 paints a second over 25 pictures


def test_a_new_line_starts_a_new_log(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_K_LOG", "1")
    live = _live(tmp_path, range(30))
    for k in range(10):
        live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)
    assert live.state()["k_painted"]["frames"] == 10
    t1 = T0 + 4.0 + FL.LINE_GAP_S + 1.0
    live.feed([[t1, base64.b64encode(np.zeros(24000, "<i2").tobytes()).decode("ascii")]], 24000)
    assert live.state()["k_painted"]["frames"] == 0


def test_the_summary_is_plain_and_bounded():
    assert FL.k_log_summary([]) == {"frames": 0, "pictures": 0, "first": None, "last": None, "never_painted": 0,
                                    "never_painted_ks": [], "repeated": 0, "held": 0}
    s = FL.k_log_summary([(k, False) for k in range(0, 200, 2)])
    assert s["never_painted"] == 99 and len(s["never_painted_ks"]) == 40


def test_the_proof_turns_it_on_for_its_own_bench_and_prints_it():
    spec = importlib.util.spec_from_file_location("flashhead_pair_proof_klog", ROOT / "scripts" / "flashhead-pair-proof.py")
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)
    assert P.BENCH_OVERRIDES["HOUSE_FLASHHEAD_K_LOG"] == "1"
    src = (ROOT / "scripts" / "flashhead-pair-proof.py").read_text()
    assert "pictures the PAINTER showed (its own log)" in src
