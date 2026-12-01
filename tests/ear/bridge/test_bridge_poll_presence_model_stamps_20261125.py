"""The bridge's fast poll (dark) and three more timing stamps (2026-11-25, house-rails-09; dd's ranked list items 5 and 6,
share TRACK-A-first-sound-chain-20261125-09.md). EAR_BRIDGE_POLL_FAST (0 = today) polls that fast only while his turn is in
play: the ear in an utterance or decoding, a turn being gathered, or her speculative turn waiting for his to be final.
Stamps (logs only): the dispatch event's `stamps` (both presence lookups before her turn, his turn's arrival), the dispatch event's t_turn, ttfs_clause's
t0 / t_clause, and model_stamps (her reply's model call: sent, headers, first words)."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from crissa_bridge import ear_bridge as B
from crissa_bridge import speculate as S

ROOT = Path(__file__).resolve().parents[3]
SRC = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()


def test_off_is_todays_poll():
    assert B.POLL_FAST == 0.0 or B.POLL_FAST > 0      # the module reads its switch
    for st in (None, {}, {"in_utterance": True}, {"decoding": True}):
        assert B.next_poll_s(st, True, fast=0.0, base=0.2) == 0.2


def test_fast_only_while_his_turn_is_in_play(monkeypatch):
    monkeypatch.setattr(S, "_CUR", {"rec": None})
    f = lambda st, g=False: B.next_poll_s(st, g, fast=0.05, base=0.2)   # noqa: E731
    assert f({"in_utterance": True}) == 0.05
    assert f({"decoding": True}) == 0.05
    assert f({}, True) == 0.05                                       # a turn being gathered
    assert f({}) == 0.2 and f(None) == 0.2                           # quiet: today's poll
    monkeypatch.setattr(S, "_CUR", {"rec": {"committed": False, "cancelled": False}})
    assert f({}) == 0.05                                             # her speculative turn waits for his to be final
    monkeypatch.setattr(S, "_CUR", {"rec": {"committed": True, "cancelled": False}})
    assert f({}) == 0.2


def test_a_fast_value_not_below_the_base_changes_nothing():
    assert B.next_poll_s({"in_utterance": True}, True, fast=0.3, base=0.2) == 0.2


def test_the_loop_sleeps_by_it_and_the_stamps_are_wired():
    assert "time.sleep(next_poll_s(locals().get(\"_spec_st\"), bool(gather_until)))" in SRC
    assert '"stamps": {"presence_ms": _presence_ms, **_STAMPS}' in SRC     # both presence lookups, in the dispatch event
    assert "_STAMPS.update(t_turn_in=" in SRC and '"event": "presence_stamps"' not in SRC
    assert '"t_turn": round(t_turn, 3)' in SRC
    assert SRC.count('"t_clause": round(time.time(), 3)') >= 3


class _SSE(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for piece in ("Hello", " there."):
            self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) + "\n\n").encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


def test_her_reply_call_logs_model_stamps_once_and_the_reply_is_unchanged(monkeypatch):
    logged = []
    monkeypatch.setattr(B, "_log", lambda ev: logged.append(ev))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _SSE)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        seen = []
        out = B._stream_chat_text("http://127.0.0.1:%d/v1/chat/completions" % srv.server_address[1],
                                  {"model": "x", "messages": []}, on_delta=lambda acc: seen.append(acc), timeout=5)
    finally:
        srv.shutdown()
    assert out.strip() == "Hello there." and seen and seen[-1].strip() == "Hello there."
    st = [e for e in logged if e.get("event") == "model_stamps"]
    assert len(st) == 1 and st[0]["first_delta_ms"] >= st[0]["headers_ms"] >= 0 and st[0]["t_sent"] > 0


def test_a_side_call_without_on_delta_logs_nothing(monkeypatch):
    logged = []
    monkeypatch.setattr(B, "_log", lambda ev: logged.append(ev))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _SSE)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        B._stream_chat_text("http://127.0.0.1:%d/v1/chat/completions" % srv.server_address[1],
                            {"model": "x", "messages": []}, timeout=5)
    finally:
        srv.shutdown()
    assert not [e for e in logged if e.get("event") == "model_stamps"]
