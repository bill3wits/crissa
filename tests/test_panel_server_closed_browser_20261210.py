"""The panel server stays quiet when the browser closes while a body is being written (12-08, laid by hand on the
owner's install, ported 12-10). A BrokenPipeError / ConnectionResetError while the services list is written must not
become a 500 written on the same dead socket (which raises again and prints a traceback). No socket, no port: the
handler is built bare and its write is made to fail.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


@pytest.fixture(scope="module")
def P():
    spec = importlib.util.spec_from_file_location("zpanel_closed_browser", ROOT / "scripts" / "crissa-panel-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _handler(P, path, exc):
    H = [v for v in vars(P).values() if isinstance(v, type) and hasattr(v, "do_GET") and hasattr(v, "_do_post")][0]
    h = H.__new__(H)
    h.path = path
    h._guard = lambda: True
    h._same_origin = lambda: True
    sent = []

    def _send(code, body, ctype):
        sent.append(code)
        raise exc("the browser left")

    h._send = _send
    h._sent = sent
    return h


@pytest.mark.parametrize("exc", [BrokenPipeError, ConnectionResetError, ConnectionAbortedError])
def test_get_services_with_a_closed_browser_returns_quietly(P, monkeypatch, exc):
    monkeypatch.setattr(P, "services_snapshot", lambda *a, **k: {"ok": True})
    h = _handler(P, "/v1/services", exc)
    assert h.do_GET() is None
    assert h._sent == [200], "one write was tried; no 500 followed on the dead socket"


def test_a_real_error_still_answers_500(P, monkeypatch):
    def boom(*a, **k):
        raise ValueError("bad read")
    monkeypatch.setattr(P, "services_snapshot", boom)
    h = _handler(P, "/v1/services", BrokenPipeError)
    h._send = lambda code, body, ctype: h._sent.append(code)
    h.do_GET()
    assert h._sent == [500]
