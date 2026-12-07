"""12-07 (his image: faceshell and wall amber on the Control Panel): the kit's own Wall is OFF BY HIS CHOICE (the server marks the rows parked,
health warn). Such a row is GREY, never amber, and being grey it never raises its station head's lamp (faceshell is healthy). A real warn still
raises it. Kill CRISSA_PANEL_PARKED_GREY=0 = today."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_panel_v2 as v2  # noqa: E402

CFG = v2.load(ROOT / "config" / "crissa-panel-v2.json") if (ROOT / "config" / "crissa-panel-v2.json").exists() else v2.load(ROOT / "config" / "crissa-panel-v2.json")


def rows(wall_parked=True, lane_parked=True, lane_health="warn"):
    return [
        {"unit": "crissa-faceshell", "health": "ok", "active": "active"},
        {"unit": "crissa-wall", "health": "warn", "active": "inactive", "parked": wall_parked, "note": "closed by you"},
        {"unit": "lane:wall", "health": lane_health, "active": "closed", "parked": lane_parked, "note": "closed by you"},
    ]


def health_of(view, short):
    for t in view["tabs"]:
        for it in t["items"]:
            if it.get("short") == short:
                return it["health"]
    return None


def test_a_parked_wall_is_grey_and_does_not_colour_the_head():
    v = v2.view(CFG, rows())
    assert health_of(v, "faceshell") == "ok"
    assert health_of(v, "wall") == "off"


def test_a_real_warn_still_raises_the_head():
    v = v2.view(CFG, rows(lane_parked=False))
    assert health_of(v, "faceshell") == "warn"


def test_the_kill_is_today(monkeypatch):
    monkeypatch.setenv("CRISSA_PANEL_PARKED_GREY", "0")
    v = v2.view(CFG, rows())
    assert health_of(v, "faceshell") == "warn" and health_of(v, "wall") == "warn"
