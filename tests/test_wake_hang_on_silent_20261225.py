"""S26 fault 2: a name + request whose first clause is late no longer SPEAKS 'Hang on.' (her face fills the wait with a silent
pause clip) unless EAR_BRIDGE_WAKE_HANG_ON_SPOKEN=1. No model, network or sound."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import wake_state  # noqa: E402


def _hang(spoken=None):
    t = {"now": 100.0}
    said, logs = [], []
    kw = {} if spoken is None else {"spoken": spoken}
    got = wake_state.request_hang_on(t0=100.0, speaking=lambda: False, say=said.append, log=logs.append, wait_s=2.0,
                                     clock=lambda: t["now"], sleep=lambda s: t.__setitem__("now", t["now"] + s), **kw)
    return got, said, logs


def test_shipped_default_says_nothing(monkeypatch):
    monkeypatch.delenv(wake_state.SPOKEN_ENV, raising=False)
    got, said, logs = _hang()
    assert said == [] and got == "clause"
    assert any(e.get("why") == "silent_wait" for e in logs)


def test_switch_on_is_as_before(monkeypatch):
    monkeypatch.setenv(wake_state.SPOKEN_ENV, "1")
    got, said, _ = _hang()
    assert got == "said" and said == ["Hang on."]


def test_spoken_default_value_is_off():
    assert wake_state.hang_on_spoken({}) is False
