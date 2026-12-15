"""PART T (2026-12-13): a claimed QR hand-off is one use of the phone behind CRISSA_PHONE_HANDOFF_USE (default off)."""
from __future__ import annotations

import importlib.util
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import phone_handoff as PH  # noqa: E402
import phone_session as PS  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("CRISSA_PHONE_SESSION", "CRISSA_PHONE_IDLE_S", "CRISSA_PHONE_BEAT", "CRISSA_PHONE_BEAT_S",
              "CRISSA_PHONE_HANDOFF_USE", "CRISSA_PHONE_HANDOFF"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path / "phone-session.json"


def _server(tmp_path):
    spec = importlib.util.spec_from_file_location("phone_server_hou", ROOT / "scripts" / "phone-app-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.CFG.update({"pairing": False, "session_file": str(tmp_path / "phone-session.json"),
                  "floor_file": str(tmp_path / "phone-floor.json"), "packs": str(tmp_path), "pack": "x",
                  "lines": str(tmp_path / "lines")})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), m.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return m, srv, "http://127.0.0.1:%d" % srv.server_address[1]


def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def _token():
    return PH.mint()["token"]


def test_switch_off_a_claim_writes_no_session(tmp_path, env):
    m, srv, base = _server(tmp_path)
    try:
        code, res = _post(base + "/api/handoff/claim", {"token": _token()})
        assert code == 200 and res["ok"]
        assert not env.exists() and not PS.active(PS.read(env))
    finally:
        srv.shutdown()


def test_switch_on_a_claim_makes_the_session_active(tmp_path, env, monkeypatch):
    monkeypatch.setenv("CRISSA_PHONE_HANDOFF_USE", "1")
    m, srv, base = _server(tmp_path)
    try:
        code, res = _post(base + "/api/handoff/claim", {"token": _token()})
        assert code == 200 and res["ok"]
        d = PS.read(env)
        assert PS.active(d) and d["why"] == "handoff"
        assert d["active_until"] - d["last"] == pytest.approx(PS.IDLE_S, abs=0.01)
    finally:
        srv.shutdown()


def test_switch_on_a_refused_claim_starts_nothing(tmp_path, env, monkeypatch):
    monkeypatch.setenv("CRISSA_PHONE_HANDOFF_USE", "1")
    m, srv, base = _server(tmp_path)
    try:
        t = _token()
        assert _post(base + "/api/handoff/claim", {"token": t})[0] == 200
        _post(base + "/api/session", {"end": True})
        before = PS.read(env)
        assert _post(base + "/api/handoff/claim", {"token": t})[0] == 403          # used
        assert _post(base + "/api/handoff/claim", {"token": "nope"})[0] == 403     # unknown
        assert PS.read(env) == before and not PS.active(before)
    finally:
        srv.shutdown()


def test_switch_on_leave_ends_it_and_off_does_not(tmp_path, env, monkeypatch):
    m, srv, base = _server(tmp_path)
    try:
        monkeypatch.setenv("CRISSA_PHONE_HANDOFF_USE", "1")
        _post(base + "/api/handoff/claim", {"token": _token()})
        assert PS.active(PS.read(env))
        _post(base + "/api/handoff/leave", {})
        assert not PS.active(PS.read(env)) and PS.read(env)["ended"] > 0
        monkeypatch.setenv("CRISSA_PHONE_HANDOFF_USE", "0")
        PS.use(env, "floor")
        _post(base + "/api/handoff/leave", {})
        assert PS.active(PS.read(env))
    finally:
        srv.shutdown()


def test_the_idle_window_and_the_beat_cap_still_end_it(env):
    PS.use(env, "handoff", 0.0, now=1000.0)
    assert PS.active(PS.read(env), now=1000.0 + PS.IDLE_S - 1) and not PS.active(PS.read(env), now=1000.0 + PS.IDLE_S)
    PS.use(env, "handoff", 0.0, now=5000.0)
    PS.beat(env, now=5002.0)                                   # the page beats once, then closes with no end beacon
    d = PS.read(env)
    assert PS.active(d, now=5002.0 + PS.BEAT_S - 1) and not PS.active(d, now=5002.0 + PS.BEAT_S + 1)
