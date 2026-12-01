"""The Control Panel's knowledge headline shows again (integrator for foreman ff, 2026-11-29). Since 16656ddb3 (11-01)
scripts/crissa-panel-server.py knowledge_line() called crissa_egress.urlopen without importing crissa_egress: the
NameError was swallowed by its broad except, so the headline (what she knows, and that nothing leaves this machine)
was blank in every kit. A fake lane answers; no port is opened."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _panel():
    spec = importlib.util.spec_from_file_location("crissa_panel_knowledge_20261129", ROOT / "scripts" / "crissa-panel-server.py")
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)
    return P


def test_the_knowledge_headline_is_read_from_the_lane(monkeypatch):
    P = _panel()
    asked = []

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(url, timeout, what=""):
        asked.append((url, what))
        return _Resp(json.dumps({"headline": "96 documents from 3 sources, kept on this computer"}).encode())

    monkeypatch.setitem(sys.modules, "crissa_egress", types.SimpleNamespace(urlopen=urlopen))
    monkeypatch.setitem(P._KN, "at", 0.0)
    got = P.knowledge_line(now=1e9)
    assert got == "96 documents from 3 sources, kept on this computer"
    assert asked and asked[0][0].endswith("/v1/status") and "knowledge" in asked[0][1]


def test_a_lane_that_does_not_answer_is_still_blank(monkeypatch):
    P = _panel()

    def urlopen(url, timeout, what=""):
        raise OSError("refused")

    monkeypatch.setitem(sys.modules, "crissa_egress", types.SimpleNamespace(urlopen=urlopen))
    monkeypatch.setitem(P._KN, "at", 0.0)
    assert P.knowledge_line(now=1e9) == ""
