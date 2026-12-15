"""HER FACE FIRST, job 5b/5c: the pause-aware signal file and the labeling forwarder (2026-12-06; dark).

The forwarder is tested over real loopback sockets opened by the test itself (a fake upstream on an ephemeral port); no brain, no card.
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


SIG = _load("face_first_signal", "lib/face_first_signal.py")
G = _load("face_first_gate", "lib/face_first_gate.py")
FWD = _load("face_first_forwarder", "scripts/face-first-forwarder.py")


# ---- the signal file -------------------------------------------------------------------------------------------------
def test_publish_then_read_round_trips_and_is_atomic(tmp_path):
    p = str(tmp_path / "sig.json")
    assert SIG.publish(p, on_air=True, in_pause=True, bank_s=2.5, floor_s=1.12, now=100.0)
    rec = SIG.read(p, now=101.0)
    assert rec == {"t": 100.0, "on_air": True, "in_pause": True, "bank_s": 2.5, "floor_s": 1.12}
    assert not list(tmp_path.glob("*.tmp"))


def test_a_stale_record_is_no_signal(tmp_path):
    p = str(tmp_path / "sig.json")
    SIG.publish(p, on_air=True, in_pause=True, now=100.0)
    assert SIG.read(p, ttl_s=3.0, now=104.0) is None


def test_missing_or_garbled_file_is_no_signal(tmp_path):
    assert SIG.read(str(tmp_path / "nope.json")) is None
    (tmp_path / "bad.json").write_text("{not json")
    assert SIG.read(str(tmp_path / "bad.json")) is None


def test_no_path_means_nothing_is_published(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FACE_FIRST_SIGNAL", raising=False)
    assert SIG.path_from_env() == ""
    assert SIG.publish("", on_air=True, in_pause=False) is False


def test_gate_reads_the_fresh_record_else_the_fallback(tmp_path):
    p = str(tmp_path / "sig.json")
    SIG.publish(p, on_air=True, in_pause=True, bank_s=3.0, floor_s=1.0, now=time.time())
    s = G.state_from_signal(p, fallback=lambda: {"on_air": False, "in_pause": False})
    assert s["in_pause"] is True and s["bank_s"] == 3.0
    SIG.publish(p, on_air=True, in_pause=True, now=time.time() - 60)
    s = G.state_from_signal(p, fallback=lambda: {"on_air": True, "in_pause": False})
    assert s == {"on_air": True, "in_pause": False}              # stale: never read as a pause


def test_a_record_read_inside_the_same_millisecond_is_fresh(tmp_path):
    # fixed times, no real clock: 1000.0006 used to be written as 1000.001 and read at 1000.0006 as a negative age = no signal
    p = str(tmp_path / "sig.json")
    SIG.publish(p, on_air=True, in_pause=True, now=1000.0006)
    assert SIG.read(p, now=1000.0006) is not None
    SIG.publish_turn(p + ".turn", open=True, now=1000.0006)
    assert SIG.read_turn(p + ".turn", now=1000.0006) is not None


def test_default_state_fn_follows_the_signal_switch(monkeypatch, tmp_path):
    monkeypatch.delenv("HOUSE_FACE_FIRST_SIGNAL", raising=False)
    assert G.default_state_fn() is G.state_from_http
    monkeypatch.setenv("HOUSE_FACE_FIRST_SIGNAL", str(tmp_path / "s.json"))
    assert G.default_state_fn() is not G.state_from_http


def test_gate_releases_in_a_published_pause_only_with_the_bank_over_the_floor(tmp_path):
    p = str(tmp_path / "sig.json")
    t = [0.0]
    def st():
        now = 1000.0 + t[0]
        if t[0] < 4:
            SIG.publish(p, on_air=True, in_pause=True, bank_s=0.5, floor_s=1.0, now=now)   # a pause, bank under the floor
        else:
            SIG.publish(p, on_air=True, in_pause=True, bank_s=2.0, floor_s=1.0, now=now)
        return G.state_from_signal(p, now=now)
    g = G.Gate(state_fn=st, clock=lambda: 1000.0 + t[0], sleep=lambda s: t.__setitem__(0, t[0] + s), log=lambda x: None, enabled=True, poll_s=0.5)
    a = g.admit(lane="other")
    assert a.outcome == "released" and 4.0 <= a.held_s < 5.0


# ---- the forwarder ---------------------------------------------------------------------------------------------------
class Upstream:
    def __init__(self):
        outer = self
        self.seen = []
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"
            def log_message(self, *a): pass
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                outer.seen.append({"path": self.path, "lane": self.headers.get("x-house-lane"), "body": body,
                                   "auth": self.headers.get("authorization")})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b"data: one\n\n"); self.wfile.flush()
                outer.first_sent = time.time()
                time.sleep(0.4)
                self.wfile.write(b"data: two\n\n"); self.wfile.flush()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


def _fwd(upstream_port, gate):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FWD.make_handler("http://127.0.0.1:%d" % upstream_port, gate))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class FakeGate:
    def __init__(self, hold_s=0.0, boom=False):
        self.calls, self.hold_s, self.boom = [], hold_s, boom
    def admit(self, **kw):
        self.calls.append(kw)
        if self.boom:
            raise RuntimeError("gate down")
        time.sleep(self.hold_s)


def _post(port, body=b'{"model":"ops"}'):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("POST", "/v1/chat/completions", body=body, headers={"Content-Type": "application/json", "Authorization": "Bearer k"})
    return c, c.getresponse()


def test_adds_the_lane_header_and_changes_nothing_else():
    up = Upstream(); fw = _fwd(up.port, FakeGate())
    try:
        c, r = _post(fw.server_address[1])
        data = r.read()
        assert r.status == 200 and b"data: one" in data and b"data: two" in data
        s = up.seen[0]
        assert s["lane"] == "other" and s["body"] == b'{"model":"ops"}' and s["path"] == "/v1/chat/completions" and s["auth"] == "Bearer k"
    finally:
        fw.shutdown(); up.close()


def test_the_stream_is_passed_through_as_it_arrives_not_buffered():
    up = Upstream(); fw = _fwd(up.port, None)
    try:
        c, r = _post(fw.server_address[1])
        first = r.read1(64)
        t_first = time.time()
        assert b"data: one" in first
        assert t_first < up.first_sent + 0.3          # arrived long before the second event (0.4 s later)
        rest = r.read()
        assert b"data: two" in first + rest
    finally:
        fw.shutdown(); up.close()


def test_the_gate_is_asked_before_the_request_is_forwarded():
    up = Upstream(); g = FakeGate(hold_s=0.5); fw = _fwd(up.port, g)
    try:
        t0 = time.time()
        c, r = _post(fw.server_address[1]); r.read()
        assert g.calls and g.calls[0]["lane"] == "other"
        assert up.first_sent - t0 >= 0.45             # nothing reached the brain before the gate let go
    finally:
        fw.shutdown(); up.close()


def test_a_failing_gate_fails_open():
    up = Upstream(); fw = _fwd(up.port, FakeGate(boom=True))
    try:
        c, r = _post(fw.server_address[1])
        assert r.status == 200 and b"data: two" in r.read()
    finally:
        fw.shutdown(); up.close()


def test_upstream_down_is_a_502_not_a_hang():
    fw = _fwd(1, None)                                # nothing listens on port 1
    try:
        c, r = _post(fw.server_address[1])
        assert r.status == 502
    finally:
        fw.shutdown()


def test_refuses_to_start_without_its_own_switch(monkeypatch):
    monkeypatch.delenv("HOUSE_FACE_FIRST_FORWARDER", raising=False)
    assert FWD.main([]) == 3


def test_build_gate_is_none_when_the_gate_switch_is_off(monkeypatch):
    monkeypatch.delenv("HOUSE_FACE_FIRST", raising=False)
    assert FWD.build_gate() is None
    monkeypatch.setenv("HOUSE_FACE_FIRST", "1")
    assert FWD.build_gate() is not None
