"""The work page's READ SOURCE table gives the card's width to its columns (his 12-27 'narrow column').

The page's own sheetColumns() is run under node on the shapes the bridge feeds (a markdown table from local_docs.read_xlsx):
a label column is bounded to a third, the long-text column takes the rest, trailing columns with nothing in them are not
drawn, a wide sheet keeps a floor per column. The table is fixed-layout with a colgroup, so no column is crushed by a neighbour.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "display" / "crissa-work.html"
NODE = shutil.which("node")


def _fn():
    s = PAGE.read_text()
    m = re.search(r"function sheetColumns\(rows\) \{.*?\n\}\n", s, re.S)
    assert m, "sheetColumns() is not in the work page"
    return m.group(0)


def _run(rows):
    js = _fn() + "\nconsole.log(JSON.stringify(sheetColumns(%s)));" % json.dumps(rows)
    return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout)


LONG = "The OM states in-place annual rent of $831,000 and occupancy of 95.8%, while the rent roll shows " + "x" * 200


@pytest.mark.skipif(not NODE, reason="node missing")
def test_value_column_takes_the_room_and_label_column_is_bounded():
    r = _run([["Field", "Value"], ["Underwriting assumption number one with a very long label text here and more", LONG], ["Rent", "$831,000"]])
    assert r["n"] == 2 and r["pct"][0] <= 33.4 and r["pct"][1] >= 66.5
    assert abs(sum(r["pct"]) - 100) < 0.1


@pytest.mark.skipif(not NODE, reason="node missing")
def test_trailing_empty_columns_are_not_drawn():
    r = _run([["Field", "Value", "", ""], ["Rent", LONG, "", ""], ["Cap", "0.05", "", ""]])
    assert r["n"] == 2


@pytest.mark.skipif(not NODE, reason="node missing")
def test_three_five_twelve_columns_all_get_a_share_and_a_floor():
    for n in (3, 5, 12):
        rows = [["H%d" % i for i in range(n)], [LONG if i == 1 else "v" for i in range(n)]]
        r = _run(rows)
        assert r["n"] == n and abs(sum(r["pct"]) - 100) < 0.1
        assert r["pct"][0] <= 33.4 and min(r["pct"]) > 0.5
        assert r["scroll"] >= n * 60


def test_the_read_table_is_drawn_fixed_with_a_colgroup_and_the_fill_tables_are_untouched():
    s = PAGE.read_text()
    assert "sheet-table fit" in s and ".sheet-table.fit{table-layout:fixed}" in s and "<colgroup>" in s
    assert '<th style="width:26%">Template Field</th>' in s and '<th style="width:26%">Field</th>' in s


def _tables(text):
    js = _parse_js() + "\nconsole.log(JSON.stringify(parseTables(%s)));" % json.dumps(text)
    return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout)


def _parse_js():
    s = PAGE.read_text()
    a = s.index("function splitCells(")
    b = s.index("function parseTable(text)")
    return s[a:b]


@pytest.mark.skipif(not NODE, reason="node missing")
def test_a_whole_workbook_read_is_one_table_per_sheet_and_escaped_pipes_are_text():
    """His 12-27 shape: sheet 1 has 2 columns (a 92-character first-column footnote, a 458-character value); the workbook
    read also carries a 1-column Review sheet whose cell holds escaped pipes and a 5-column Sources sheet. The old page
    merged all three into one 12-column table (1667 px wide) and squeezed the Value column to its one-word width."""
    foot = "  the actual T-12 EGI of $820,800 falls $21,000 short " + "x" * 38
    val = "The OM states in-place annual rent " + "y" * 420
    text = "\n".join([
        "## Sheet: IC_Summary (4 rows)", "| Field | Value |", "| --- | --- |",
        "| Property Name | Pacific Palms |", "| Rent | " + val + " |", "| " + foot + " | |", "",
        "## Sheet: Review (2 rows)", "| CHECKED 2026-12-25 - 39 figures |", "| --- |",
        "| CHECKED \\| draft: a.xlsx \\| sources: b.pdf, c.pdf \\| more |", "",
        "## Sheet: Sources (3 rows)", "| Field | Filled Value | Status | Source / Citation | Typed Cell |", "| --- | --- | --- | --- | --- |",
        "| a | $1 | TRACED | calc | IC!B22 |"])
    t = _tables(text)
    assert [len(x["rows"][0]) for x in t] == [2, 1, 5]
    assert t[1]["rows"][1] == ["CHECKED | draft: a.xlsx | sources: b.pdf, c.pdf | more"]
    assert t[0]["title"].startswith("Sheet: IC_Summary")
    r = _run(t[0]["rows"])
    assert r["n"] == 2 and r["pct"][0] <= 33.4 and r["pct"][1] >= 66.5


def test_the_read_card_draws_each_sheet_in_its_own_table():
    s = PAGE.read_text()
    assert "parseTables(p.text)" in s and "function parseTables(" in s
