"""b30 23 Dec item 1: a comma between digits is a thousands mark only in the shape 1,234 / 12,345,678; '1,5' is NOT DONE."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call as C  # noqa: E402


@pytest.mark.parametrize("text,want", [("1,234", 1234), ("12,345,678", 12345678), ("$1,250,000.50", 1250000.5),
                                       ("1,000,000", 1000000), ("6.5%", 6.5), ("-1,234", -1234)])
def test_thousands_shape_read(text, want):
    assert C._coerce_num(text) == want


@pytest.mark.parametrize("text", ["1,5", "12,34", "1,2345", "1,234,56", "1,,000"])
def test_other_comma_shapes_refused(text):
    with pytest.raises(ValueError) as e:
        C._coerce_num(text)
    assert text in str(e.value)


def test_run_says_not_done_and_names_value(monkeypatch):
    monkeypatch.setattr(C, "_is_user", lambda: True)
    out = C.run("calculate", {"action": "cap_rate", "noi": "1,5", "value": 1000000})
    assert out.startswith("NOT DONE")
    assert "1,5" in out
    assert "15" not in out.replace("1,5", "")


def test_run_good_comma_still_works(monkeypatch):
    monkeypatch.setattr(C, "_is_user", lambda: True)
    out = C.run("calculate", {"action": "cap_rate", "noi": "100,000", "value": "1,000,000"})
    assert "Cap Rate: 10.0000%" in out
