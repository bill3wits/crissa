"""Item 7 (12-18 review): a bare number into a PERCENT cell is read as percent points (6.5 -> 6.50 %, 0.75 -> 0.75 %, never 75 %).
A fraction is taken only when the brain says 'fraction' or writes the unit (%); the result says how each value was read."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_xlsx_typed_20261216 import _make_formula_xlsx, _cell_info  # noqa: E402
from crissa_bridge import local_docs, template_fill  # noqa: E402

BASE = {"deal_name": "Pacific Palms", "zip_code": "02138", "revenue": "$1,250,000", "expenses": "($450,000)",
        "price": "$10,000,000"}


def _fill(tmp_path, monkeypatch, cap):
    monkeypatch.setenv("CRISSA_XLSX_TYPED", "1")
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    template_fill.note_asker("bau", True)
    local_docs.note_asker("bau", True)
    tpl = tmp_path / "uw_tpl.xlsx"
    _make_formula_xlsx(tpl)
    out_dir = tmp_path / "out"
    res = template_fill.run("fill_template", {"template_path": str(tpl), "output_name": "p.xlsx",
                                              "values": dict(BASE, exit_cap=cap)}, roots=[tmp_path], out_dir=out_dir)
    assert "Wrote" in res, res
    return res, _cell_info(out_dir / "p-DRAFT.xlsx", "B7")


@pytest.mark.parametrize("cap,stored", [("6.5", "0.065"), ("0.75", "0.0075"), ("6.5%", "0.065"), ("0.75 %", "0.0075"),
                                        ("0.065 fraction", "0.065"), ("fraction 0.065", "0.065"), ("12", "0.12")])
def test_a_bare_number_in_a_percent_cell_is_percent_points(tmp_path, monkeypatch, cap, stored):
    res, b7 = _fill(tmp_path, monkeypatch, cap)
    assert b7["v"] == stored, (cap, b7)


def test_the_result_says_how_the_value_was_read(tmp_path, monkeypatch):
    res, _b7 = _fill(tmp_path, monkeypatch, "0.75")
    assert "exit_cap" in res and "percent points" in res and "0.75 %" in res, res
    (tmp_path / "b").mkdir()
    res2, _b = _fill(tmp_path / "b", monkeypatch, "0.065 fraction")
    assert "fraction" in res2 and "6.5 %" in res2, res2


def test_the_tool_description_says_so():
    d = template_fill.TOOL["function"]["description"] + template_fill.TOOL["function"]["parameters"]["properties"]["values"]["description"]
    assert "percent points" in d and "fraction" in d


def test_a_bare_number_under_one_is_flagged_plainly_in_the_result(tmp_path, monkeypatch):
    res, b7 = _fill(tmp_path, monkeypatch, "0.065")
    assert b7["v"] == "0.00065"
    assert "stored as 0.065 %" in res and "CHECK THIS" in res and "'6.5%'" in res and "'0.065 fraction'" in res, res
    (tmp_path / "b").mkdir()
    res2, _ = _fill(tmp_path / "b", monkeypatch, "6.5")
    assert "CHECK THIS" not in res2
