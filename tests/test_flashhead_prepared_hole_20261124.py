"""The release proof's hole (2026-11-24): a prepared line, scheduled mid-way, its chunk in progress stored after the
player renamed it. Every picture from the line's first to its last must reach the slot: no missing k."""
from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path

import numpy as np

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_service_hole", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
SR = 24000
T0 = 1000.0


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class Draw:
    def reset(self):
        pass

    def draw(self, samples, sr):
        return [np.full((8, 8, 3), 90, np.uint8) for _ in range(28)]


def _rows(start, seconds, base, step=1.0):
    out, t = [], 0.0
    while t < seconds - 1e-9:
        n = int(round(min(step, seconds - t) * SR))
        out.append([round(base + start + t, 4), base64.b64encode(np.full(n, 600, "<i2").tobytes()).decode("ascii")])
        t += step
    return out


class InProcess:
    """The slot's transport, straight into the service's Hub (what the HTTP handler does)."""

    def __init__(self, hub):
        self.hub = hub

    def post(self, path, body):
        body = json.loads(json.dumps(body))
        return {"/line/feed": self.hub.feed, "/line/end": self.hub.end}[path](body)

    def get(self, path):
        if path == "/health":
            return self.hub.health()
        line = path.split("line=")[1].split("&")[0]
        return self.hub.pictures_after(line, int(path.split("after=")[1]))


def test_no_picture_is_lost_across_the_schedule(tmp_path):
    clock = Clock(990.0)
    hub = S.Hub(25.0, 28, 448, {"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}, dict(S.DEFAULTS), clock=clock)
    d = Draw()
    seconds = 9.5
    # held: her whole line's sound is in the service as an unscheduled line; two chunks drawn, the third TAKEN
    hub.feed({"line": "prep-1", "t0": None, "unscheduled": True, "sr": SR, "rows": _rows(0.0, seconds, 0.0)})
    assert S.work_once(hub, d, 80) and S.work_once(hub, d, 80)
    job = hub.next_job()                                     # chunk 2 is being drawn when the release comes
    assert job["ci"] == 2 and job["line"] == "prep-1"
    hub.schedule({"line": "prep-1", "t0": T0})
    # the player's slot learns of the line from its own rows (wall time) and renames it
    clock.t = T0 - 0.4
    live = FL.Live(transport=InProcess(hub), start=False, clock=lambda: clock.t, library=None)
    live._lib_box = FL._box_record({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]})
    live.feed(_rows(0.0, seconds, T0), SR)
    live.pump()
    assert hub.sound.line == live._line == "%.3f" % T0
    # chunk 2 finishes AFTER the rename: its pictures must be kept (the proof's hole)
    hub.store(job["line"], job["ci"], [b"x"] * 28, 0.9, sound=job.get("sound"))
    while S.work_once(hub, d, 80):
        pass
    hub.end({"line": hub.sound.line})
    while S.work_once(hub, d, 80):
        pass
    live.pump()
    ks = sorted(live._pics) or [p["k"] for p in hub.pictures_after(live._line, -1)["pictures"]]
    served = sorted(p["k"] for p in hub.pictures_after(live._line, -1)["pictures"])
    last = int(seconds * 25)
    assert served[0] == 0 and served[-1] >= last
    assert [k for k in range(0, last) if k not in set(served)] == []       # no missing k from 0 to the line's end


def test_the_slot_says_where_a_hole_is(tmp_path):
    class Svc:
        def get(self, path):
            if path == "/health":
                return {"ok": True, "ready": True}
            import cv2
            jpg = base64.b64encode(cv2.imencode(".jpg", np.full((8, 8, 3), 50, np.uint8))[1].tobytes()).decode()
            return {"line": path.split("line=")[1].split("&")[0], "fps": 25.0,
                    "pictures": [{"k": k, "jpg": jpg} for k in list(range(0, 56)) + list(range(84, 120))]}

        def post(self, path, body):
            return {"ok": True}

    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}))
    live = FL.Live(library=tmp_path, transport=Svc(), start=False, clock=lambda: T0)
    live.feed(_rows(0.0, 6.0, T0), SR)
    live.pump()
    frame = np.zeros((180, 320, 3), np.uint8)
    assert live.paint(frame, (80, 60, 20, 10), T0 + 0.01)[1] == ""
    live.paint(frame, (80, 60, 20, 10), T0 + 60 / 25 + 0.01)
    st = live.state()
    assert st["k_lowest"] == 0 and st["k_highest"] == 119 and st["first_missing_k"] == 60
    assert live.held_why == {"no picture for this moment": 1}


def test_a_chunk_of_a_cancelled_line_is_still_dropped_and_said(monkeypatch):
    said = []
    monkeypatch.setattr(S, "say", lambda e, **kv: said.append((e, kv)))
    hub = S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS), clock=lambda: 0.0)
    hub.feed({"line": "prep-1", "t0": None, "unscheduled": True, "sr": SR, "rows": _rows(0.0, 2.0, 0.0)})
    job = hub.next_job()
    hub.cancel({"line": "prep-1"})
    assert hub.store(job["line"], job["ci"], [b"x"] * 28, 0.9, sound=job["sound"]) == 0
    assert any(e == "chunk_dropped" for e, _ in said)
    hub.feed({"line": "prep-2", "t0": None, "unscheduled": True, "sr": SR, "rows": _rows(0.0, 2.0, 0.0)})
    j2 = hub.next_job()
    assert hub.store(j2["line"], j2["ci"], [b"x"] * 28, 0.9, sound=j2["sound"]) == 28
    assert [kv for e, kv in said if e == "chunk_done"][-1]["k_first"] == 0
