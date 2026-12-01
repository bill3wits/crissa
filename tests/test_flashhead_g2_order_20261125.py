"""G2 drawn-3 (2026-11-25): the rest of her reply was heard BEFORE her first clause in 4 of 7 replies (drawn-2 too). The
bridge armed the rest's early start (prespeak) against the PREVIOUS line's start time, so the mouth's last air time passed
it at once; the rest took the speech lock before her prepared clause was released. Fixed once, by 09 (merged here).
Also the drawing service: a second prepared line never drops the first (with the G2 fix's switches on)."""
from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
_s = importlib.util.spec_from_file_location("svc_g2_order", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_s)
_s.loader.exec_module(S)


def test_the_bridge_carries_09s_one_version_of_the_order_fix():
    """The bridge's own fix and tests are 09's (bridge-prespeak-order-20261125, tests/ear/bridge/
    test_prespeak_clause_order_20261125.py); this branch carries that one version, never a second."""
    assert "since_floor" not in BRIDGE
    assert "_LINE_START.update(t=t0, text=spoken)" in BRIDGE and "def clause_line_start(" in BRIDGE


def _b64(seconds):
    return base64.b64encode(np.full(int(seconds * 24000), 700, "<i2").tobytes()).decode()


def test_a_second_prepared_line_never_drops_the_first_with_the_fix_on():
    hub = S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS, join_lines=True), clock=lambda: 10.0)
    hub.feed({"line": "prep-a", "unscheduled": True, "sr": 24000, "rows": [[0.0, _b64(1.0)]]})
    with pytest.raises(S.BadRequest, match="another of her lines is prepared"):
        hub.feed({"line": "prep-b", "unscheduled": True, "sr": 24000, "rows": [[0.0, _b64(1.0)]]})
    assert hub.sound.line == "prep-a"
    off = S.Hub(25.0, 28, 448, None, dict(S.DEFAULTS), clock=lambda: 10.0)          # off: today (the newer one wins)
    off.feed({"line": "prep-a", "unscheduled": True, "sr": 24000, "rows": [[0.0, _b64(1.0)]]})
    off.feed({"line": "prep-b", "unscheduled": True, "sr": 24000, "rows": [[0.0, _b64(1.0)]]})
    assert off.sound.line == "prep-b"
