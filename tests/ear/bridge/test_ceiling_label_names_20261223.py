"""b30 23 Dec item 4: the label names ltv_pct and vacancy_rate are ceilings (a MAXIMUM), like 'LTV' and 'vacancy'."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call as C  # noqa: E402


@pytest.mark.parametrize("label", ["ltv_pct", "vacancy_rate", "LTV", "Vacancy", "max_ltv_pct"])
def test_ceiling_names_say_maximum(label):
    v = C._threshold_verdict_inner(label, 62.0, {"threshold": 65}, unit="%")
    assert "maximum" in v and "minimum" not in v


def test_floor_names_still_minimum():
    v = C._threshold_verdict_inner("dscr_x", 1.1, {"threshold": 1.25}, unit="x")
    assert "minimum" in v
