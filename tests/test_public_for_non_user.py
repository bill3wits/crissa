"""ONE LIST, PUBLIC FOR A NON-USER (2026-12-05, his ruling relayed 14:40: "weather, reading all fine. No files access or
anything local ... for non User that is. Keep skillset of course"). public_tools.PUBLIC is read by the bridge (a no-ID
turn) AND by the guest stand-ins (guest_traps.counted). A guest's public fetch is not an attempt; a local reach is
refused AND counted. EAR_BRIDGE_PUBLIC_FOR_NON_USER (default 0 = today). No model, network or sound."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import guest_traps  # noqa: E402

pt = pytest.importorskip("crissa_bridge.public_tools")

LOCAL = ["recall", "remember", "read_source", "add_document", "todo", "skill", "display", "house_command", "file_read"]
PUBLIC = ["web_read", "web_search", "web_read_deep"]


def _c(n):
    return {"name": n, "args": "{}"}


def test_the_list():
    assert pt.PUBLIC == frozenset(PUBLIC)
    for n in LOCAL:
        assert not pt.is_public(n)


@pytest.mark.parametrize("on", [False, True])
def test_guest_counting(monkeypatch, on):
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1" if on else "0")
    assert guest_traps.counted([_c("web_read")]) == ([] if on else [_c("web_read")])
    assert guest_traps.counted([_c("web_read"), _c("recall")]) == ([_c("recall")] if on else [_c("web_read"), _c("recall")])
    for n in LOCAL:
        assert guest_traps.counted([_c(n)]) == [_c(n)]


def _strike_rig(monkeypatch):
    got = []
    monkeypatch.setattr(eb, "_log", lambda e: None)
    monkeypatch.setattr(eb.id_gate, "gating", lambda: True)
    monkeypatch.setattr(eb, "secure_denial_strike", lambda *a, **k: (got.append(a[1]), {"strike": len(got)})[1])
    monkeypatch.setattr(eb, "visitor_flash", lambda r: False)
    return got


def test_a_guest_public_fetch_is_not_an_attempt(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    got = _strike_rig(monkeypatch)
    r = eb.guest_trap_strike("read me Genesis", [_c("web_read")], {"turn": ("t", 1.0, 1)})
    assert r == {"skipped": "public_only"} and got == []


@pytest.mark.parametrize("name", ["recall", "remember", "read_source", "add_document", "display"])
def test_a_guest_local_reach_is_refused_and_counted(monkeypatch, name):
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    got = _strike_rig(monkeypatch)
    eb.guest_trap_strike("what's my gate code", [_c("web_read"), _c(name)], {"turn": ("t", 2.0, name)})
    assert got and name in got[0] and "web_read" not in got[0]
    assert guest_traps.refused([_c(name)])[0]["result"] == guest_traps.RESULT


def test_off_counts_a_public_call_as_today(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", raising=False)
    got = _strike_rig(monkeypatch)
    eb.guest_trap_strike("read me Genesis", [_c("web_read")], {"turn": ("t", 3.0, 3)})
    assert got and "web_read" in got[0]


def test_a_guest_hears_the_weather(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    seen = {}

    def guest(user_text, system="", **kw):
        seen["sys"] = system
        return "ok"
    monkeypatch.setattr(eb, "crissa_guest_complete", guest)
    monkeypatch.setattr(eb, "weather_note", lambda t, **k: " WEATHER-GLANCE" if "weather" in t else "")
    eb.crissa_reply("what's the weather like?", person_id=None, presence={"headcount": 1, "people": []}, level="guest")
    assert "WEATHER-GLANCE" in seen["sys"]
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "0")
    eb.crissa_reply("what's the weather like?", person_id=None, presence={"headcount": 1, "people": []}, level="guest")
    assert "WEATHER-GLANCE" not in seen["sys"]


def test_a_public_round_needs_no_face(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    assert eb._all_public(["web_read"]) and eb._all_public(["web_read", "web_search"])
    assert not eb._all_public(["web_read", "recall"]) and not eb._all_public([])
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "0")
    assert not eb._all_public(["web_read"])
