"""12-15 07:45 (his: 'same rest mask over lips at first then revert to correct'). THE ROWS: piece r31489-6-p4 (51 chars) was prepared at 07:45:03.887 with the
loop clock of the pose (loop_key v2-knees-loop-read) and REFUSED ('busy: another of her lines is prepared and not yet on the air'); it was offered again at
07:45:06.8 under the same name and the service logged 'line ... next: true' with NO pose_start, then 'warm_start_used anchor base': drawn ahead for the DESK
square; the player refused its first pictures ('pose cross: the desk square is not pasted', 23 passes). Cause: _Prepared sends its `extra` (loop_clock,
expected_t0, ready_chunks, est_s) once per line name and marked it sent BEFORE the post; retry() kept the mark, so the second offer carried none.
(p3, p5, p6 were not refused and logged pose_start + warm_start_used posekneesread.) The existing draw-ahead and warm start are pose-aware; no new mechanism."""
from __future__ import annotations

import importlib.util
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("house_speak_retry_clock", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)

CLOCK = {"key": "v2-knees-loop-read", "frame": 12, "frames": 144, "at": 1797338703.9, "fps": 24.0}


class _Refusal(Exception):
    def __init__(self, why):
        super().__init__(why)
        self._why = why

    def read(self):
        import json
        return json.dumps({"why": self._why}).encode()


class _Svc:
    def __init__(self):
        self.posts, self.refuse = [], "busy: another of her lines is prepared and not yet on the air"

    def post(self, path, body):
        self.posts.append((path, dict(body)))
        if path == "/line/feed" and self.refuse:
            raise _Refusal(self.refuse)
        return {"ok": True}

    def get(self, path):
        return {}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_ANNOUNCED", "1")
    hs._FH_NAME["name"] = "r31489-6-p4"
    hs._LINE.clear()
    yield
    hs._FH_NAME["name"] = ""


def _wait(p):
    done = threading.Event()
    p._q.put_nowait(done.set)
    done.wait(3.0)


def test_a_refused_first_offer_then_retry_still_carries_the_pose_loop_clock():
    svc = _Svc()
    p = hs._Prepared(24000, "http://127.0.0.1:1", post=svc.post, get=svc.get, extra={"loop_clock": dict(CLOCK), "expected_t0": 1797338704.0, "ready_chunks": 1})
    p.line = "r31489-6-p4"
    p.add(b"\x01\x00" * 2400)
    _wait(p)
    assert svc.refuse and p.refused.startswith("busy: another")
    svc.refuse = ""
    assert p.retry() is True
    _wait(p)
    feeds = [b for path, b in svc.posts if path == "/line/feed"]
    assert len(feeds) >= 2 and feeds[-1].get("loop_clock", {}).get("key") == "v2-knees-loop-read", feeds[-1].keys()
    assert feeds[-1].get("ready_chunks") == 1
