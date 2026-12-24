"""Acceptance (12-18): a spreadsheet cell that carries its own words after the number ('91.67% Occupied') is labelled by them, not by
the text cells to its left (a total row 'TOTAL_MONTHLY 24 Units ...' made it 'per-unit' and 'another label': a false flag on a correct
occupancy in 8 of 8 rehearsal fills). A cell with no words of its own is read as before. Wrong-label cases must STILL be held."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import review_call as rc  # noqa: E402

ROW = "TOTAL_MONTHLY 24 Units (22 Occupied, 2 Vacant: 204 & 306)"


def _cell(text, head="Status", left=ROW):
    return [{"file": "rr.xlsx", "place": "Rent_Roll!D26", "text": text, "ctx": left + " " + text + " " + head, "head": head, "left": left}]


def hit(label, value, units):
    v, d, r = rc.numbers(value)[0]
    return rc.find_number(v, d, units, r, label=label) is not None


def test_a_cell_with_its_own_words_is_labelled_by_them():
    assert hit("rent_roll_actual_occupancy", "91.67%", _cell("91.67% Occupied"))
    assert hit("occupancy", "91.67%", _cell("91.67% Occupied"))


def test_the_cells_own_words_do_not_clear_another_label():
    assert not hit("ltv_pct", "91.67%", _cell("91.67% Occupied"))
    assert not hit("rent_roll_actual_annual_rent", "91.67%", _cell("91.67% Occupied"))
    assert not hit("purchase_price", "91.67%", _cell("91.67% Occupied"))


def test_a_bare_number_cell_is_read_as_before():
    assert not hit("ltv_pct", "65%", _cell("65%", head="Monthly Rent", left="Unit 12"))
