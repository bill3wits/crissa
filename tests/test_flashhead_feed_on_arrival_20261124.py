"""Her sound reaches the drawing service the moment it reaches the conductor (2026-11-24, after the third painter-pair proof:
the slot was fed only from the paint loop, so the service got her sound only as it was heard).

Pinned: the conductor's mouth poller hands every non-empty read of the sound rows to the FlashHead slot (lifted from the
source, run against stand-ins); Wav2Lip's slot is never fed there; and nothing on the way waits for the clock: rows stamped
seconds in the future go to the service at once, and the service draws a chunk the moment its 1.12 s of sound is in hand."""
from __future__ import annotations

import ast
import base64
import importlib.util
import json
import types
from pathlib import Path

import numpy as np

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()
_spec = importlib.util.spec_from_file_location("flashhead_service_arrival", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
SR = 24000


def _row(pts, seconds, value=1500):
    return [round(pts, 4), base64.b64encode(np.full(int(seconds * SR), value, dtype="<i2").tobytes()).decode("ascii")]


def _feed_fn(mode, live, occupancy=""):
    tree = ast.parse(SRC)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("_flashhead_feed", "_w2l_device")]
    ns = {"W2L_MODE": mode, "_w2l_live": lambda: live, "_occupancy_mode": lambda: occupancy}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns["_flashhead_feed"]


class _Slot:
    def __init__(self, flash=True, boom=False):
        self.is_flashhead = flash
        self.boom = boom
        self.got = []

    def feed(self, rows, sr):
        if self.boom:
            raise RuntimeError("x")
        self.got.append((list(rows), sr))


def test_the_poller_feeds_the_flashhead_slot_and_nothing_else():
    s = _Slot()
    _feed_fn("flashhead", s)([[1.0, "AAAA"]], SR)
    assert s.got == [([[1.0, "AAAA"]], SR)]
    w = types.SimpleNamespace(feed=lambda *a: (_ for _ in ()).throw(AssertionError("fed wav2lip")))
    _feed_fn("gpu", w)([[1.0, "AAAA"]], SR)                       # Wav2Lip: never fed from the poller
    _feed_fn("flashhead", _Slot(flash=False))([[1.0, "AAAA"]], SR)
    _feed_fn("flashhead", s, occupancy="render")([[2.0, "AAAA"]], SR)   # a render holds the card: slot off
    assert len(s.got) == 1
    _feed_fn("flashhead", _Slot(boom=True))([[1.0, "AAAA"]], SR)  # never raises into the poller


def test_the_poller_calls_it_as_the_rows_are_read():
    poll = SRC.split("    def _poll(self) -> None:", 1)[1].split("\n    def ", 1)[0]
    assert ('                self.pcm_rows = (d.get("pcm") or []) if need_pcm else []\n'
            '                if W2L_MODE == "flashhead" and self.pcm_rows:\n'
            '                    _flashhead_feed(self.pcm_rows, self.sr)') in poll
    assert SRC.count("_flashhead_feed(") == 2                     # the definition and the poller


class _Svc:
    def __init__(self):
        self.posts = []

    def get(self, path):
        if path == "/health":
            return {"ok": True, "ready": True}
        return {"line": path.split("line=")[1].split("&")[0], "fps": 25.0, "pictures": []}

    def post(self, path, body):
        self.posts.append((path, json.loads(json.dumps(body))))
        return {"ok": True}


def test_rows_in_the_future_go_to_the_service_at_once():
    svc = _Svc()
    live = FL.Live(transport=svc, start=False, clock=lambda: 1000.0)      # the clock is 2 s before her first sound
    live.feed([_row(1002.0, 1.0), _row(1003.0, 1.0)], SR)
    live.pump()
    feeds = [b for p, b in svc.posts if p == "/line/feed"]
    assert len(feeds) == 1 and feeds[0]["t0"] == 1002.0 and len(feeds[0]["rows"]) == 2


def test_the_service_draws_a_chunk_the_moment_its_sound_is_in_hand_whatever_the_clock():
    hub = S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS), clock=lambda: 1000.0)   # 2 s before the line is heard
    hub.feed({"line": "L", "t0": 1002.0, "sr": SR, "rows": [_row(1002.0, 1.0)]})
    assert hub.next_job() is None                                           # 1.0 of 1.12 s: waits for SOUND only
    hub.feed({"line": "L", "t0": 1002.0, "sr": SR, "rows": [_row(1003.0, 0.2)]})
    job = hub.next_job()
    assert job is not None and job["ci"] == 0
