"""Checker item 1 (12-18): the label check reads the figure's OWN place, not the whole line or row. Cause found on the rehearsal's
runs: 'rentable_sqft = 21,600' sat beside 'Rentable Area' in the memo and under the 'SqFt' column of the rent roll, but the old rule
judged the WHOLE line / row, found '/ Unit', '/ SF' or 'MONTHLY' somewhere in it, called the line 'per-unit' and refused the area.
A figure now has a KIND (an area in square feet, a count of units, money, a percent) read from the words and the column heading at
its own place. Every loosening has its wrong-label case below, which must STILL not trace. No network, no brain."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import review_call as rc  # noqa: E402

MEMO = ("Asking Price: $9,600,000 ($400,000 / Unit | $444.44 / SF) Rentable Area: 21,600 SF | Lot Size: 36,000 SF | "
        "Built 1986 / Renovated 2022")
PAGE3 = ("- 12 Two-Bedroom / Two-Bath units at 1,050 SF each = 12,600 SF (Market Rent $3,250/mo).\n"
         "- Total: 24 Units | 21,600 Rentable Square Feet.")


def _pdf(text, place="page 1"):
    return [{"file": "om.pdf", "place": place, "text": text, "ocr": False}]


def _xlsx_row():
    cells = [("A26", "TOTAL_MONTHLY", "Unit"), ("B26", "24 Units (22 Occupied, 2 Vacant: 204 & 306)", "Type"), ("C26", "21600", "SqFt"),
             ("E26", "72000", "Market_Monthly_Rent"), ("F26", "66000", "InPlace_Monthly_Rent")]
    row = " ".join(t for _r, t, _h in cells)
    return [{"file": "rr.xlsx", "place": "Rent_Roll!" + r, "text": t, "ctx": row + " " + h, "head": h, "rowlabel": "TOTAL_MONTHLY"}
            for r, t, h in cells]


def hit(label, value, units, raw=None):
    ns = rc.numbers(raw or value)
    v, d, r = ns[0]
    return rc.find_number(v, d, units, r, label=label) is not None


# ---- what must now trace
def test_area_beside_rentable_area_traces_though_the_line_has_per_unit_prices():
    assert hit("rentable_sqft", "21,600", _pdf(MEMO))


def test_area_in_a_total_row_under_the_sqft_heading_traces():
    assert hit("rentable_sqft", "21,600", _xlsx_row())


def test_area_in_words_after_a_line_with_a_monthly_rent():
    assert hit("rentable_sqft", "21,600", _pdf(PAGE3, "page 3"))


def test_unit_count_traces_to_24_units():
    assert hit("unit_count", "24", _pdf(PAGE3, "page 3"))


def test_per_unit_price_still_traces_to_its_own_figure():
    assert hit("price_per_unit", "$400,000", _pdf(MEMO))
    assert hit("purchase_price", "$9,600,000", _pdf(MEMO))


# ---- the wrong-label cases that must STILL be held
def test_a_price_is_not_an_area():
    assert not hit("purchase_price", "$21,600", _pdf("Rentable Area: 21,600 SF"), raw="21600")
    assert not hit("purchase_price", "21,600", _pdf("Rentable Area: 21,600 SF"))


def test_an_area_field_is_not_cleared_by_a_price_or_a_per_unit_figure():
    assert not hit("rentable_sqft", "9,600,000", _pdf(MEMO), raw="$9,600,000")
    assert not hit("rentable_sqft", "400,000", _pdf(MEMO), raw="$400,000")


def test_lot_size_is_not_the_rentable_area():
    assert not hit("rentable_sqft", "36,000", _pdf(MEMO))
    assert hit("lot_size_sf", "36,000", _pdf(MEMO))


def test_a_count_of_units_is_not_a_price_or_an_area():
    assert not hit("unit_count", "21,600", _pdf(MEMO))
    assert not hit("unit_count", "$400,000", _pdf(MEMO))
    assert not hit("purchase_price", "24", _pdf(PAGE3, "page 3"))


def test_the_old_per_unit_rule_is_unchanged_for_money():
    assert not rc._label_ok("purchase_price", "Price per unit $250,000")
    assert not rc._label_ok("annual_rent", "Rent per month $2,000")


# ---- a count of rows is a figure with its own kind
def _roll():
    out = []
    for i in range(1, 25):
        st = "Vacant" if i in (4, 6) else "Occupied"
        out += [{"file": "rr.xlsx", "place": "Rent_Roll!A%d" % (i + 1), "text": str(100 + i), "ctx": "", "head": "Unit"},
                {"file": "rr.xlsx", "place": "Rent_Roll!D%d" % (i + 1), "text": st, "ctx": "", "head": "Status"}]
    return out


def test_a_count_of_rows_traces_to_the_rows():
    assert rc.count_of_rows(22, _roll(), "Actual occupancy percent") is not None      # 22 rows say Occupied
    assert rc.count_of_rows(24, _roll(), "unit_count") is not None                    # 24 data rows


def test_a_wrong_count_of_rows_is_not_traced():
    assert rc.count_of_rows(23, _roll(), "Actual occupancy percent") is None
    assert rc.count_of_rows(22, _roll(), "purchase_price") is None                    # 22 rows are 'Occupied'; the label has no such word


# ---- a figure named for a document is traced in that document (checker, from the rehearsal: 'rent_roll_actual_annual_rent' = the
# offering memo's $831,000 was CLEARED; the rent roll says $792,000)
def _two_docs():
    return [{"file": "01_offering_memo.pdf", "place": "page 2", "text": "In-place annual rent: $831,000", "ocr": False},
            {"file": "02_rent_roll_and_t12.xlsx", "place": "T12_Statement!B4", "text": "792000",
             "ctx": "Actual_Rental_Income_Collected 792000", "head": "Actual_T12_USD", "left": "Actual_Rental_Income_Collected", "ocr": False}]


def test_a_rent_roll_figure_is_not_cleared_by_the_memos_number():
    us = _two_docs()
    assert not hit("rent_roll_actual_annual_rent", "$831,000", us)
    assert hit("om_stated_annual_rent", "$831,000", us)
    assert hit("rent_roll_actual_annual_rent", "$792,000", us)


def test_the_document_name_is_only_enforced_when_that_document_was_read():
    us = [{"file": "Harbor Plaza.xlsx", "place": "Sheet1!B2", "text": "831000", "ctx": "In-place annual rent 831000", "head": "Value",
           "left": "In-place annual rent", "ocr": False}]
    assert hit("rent_roll_total_annual_rent", "$831,000", us)          # no rent roll among the sources: the words decide, as before
