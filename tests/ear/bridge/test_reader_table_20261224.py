"""12-24 (build 31, N5 reader-keeps-the-table). Invented text only; a stand-in reader, no brain, no port.
The fault (found by hand in the stored lease runs r31m-lease-1 and -2): a document states a table, the reader (one chat per document,
shown the whole text) answers with facts for other lines and none for the table's rows, and the fill is never shown them: code kept
only what the reader chose. The same reader run again (r31m-lease-3) did keep the rows, and the fill used them.
THE CURE (CRISSA_FILL_TABLES, code default 0 | report | 1; a job that kept the documents' own words only): the rows of every table of
a document are carried by CODE among the document's own words, with the numbered line the table stands under, whatever the reader
chose to keep. A table the reader's facts already cover whole is not touched. No word of a matter, a field or a document decides."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_helpers_20261216 import docs, _reply  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call  # noqa: E402


def _u(name, rows):
    return [{"file": name, "place": "line %d" % n, "text": t} for n, t in rows]


# two different documents, so no rule can hang on one matter's words
DOC_A = [(1, "SUPPLY AGREEMENT"), (3, "1. Definitions. Words have their usual meaning."),
         (5, "2.1 Price. The Buyer will pay the Price for each unit as set out here, and this table replaces the earlier schedule:"),
         (7, "| Quarter | Units | Price per unit |"), (8, "| --- | --- | --- |"),
         (9, "| First quarter 2027 | 400 | $12.50 |"), (10, "| Second quarter 2027 | 500 | $11.75 |"),
         (12, "3. Delivery. The Seller will deliver within ten (10) days.")]
DOC_B = [(1, "Minutes of the Board"), (3, "4. Fees. The fee schedule is:"),
         (4, "| Tier | Basis points |"), (5, "| Tier one | 25 |"), (6, "| Tier two | 15 |"), (7, "| Tier three | 10 |"),
         (9, "5. Term. Five (5) years.")]


def _words(units, places):
    cl = review_call.clause_of_places(units)
    return [{"place": u["place"], "clause": cl.get((u["file"], u["place"]), ""), "text": u["text"]}
            for u in units if u["place"] in places]


# ------------------------------------------------------------------ the switch
def test_the_switch_reads_one_report_zero_and_defaults_to_off():
    assert helpers_call.tables_mode({}) == "0"
    assert helpers_call.tables_mode({"CRISSA_FILL_TABLES": "1"}) == "1"
    assert helpers_call.tables_mode({"CRISSA_FILL_TABLES": "report"}) == "report"
    assert helpers_call.tables_mode({"CRISSA_FILL_TABLES": "off"}) == "0"


# ------------------------------------------------------------------ the rows are carried
@pytest.mark.parametrize("rows,under,under_clause,data", [
    (DOC_A, 5, "2.1", ["| First quarter 2027 | 400 | $12.50 |", "| Second quarter 2027 | 500 | $11.75 |"]),
    (DOC_B, 3, "4", ["| Tier one | 25 |", "| Tier two | 15 |", "| Tier three | 10 |"]),
])
def test_a_table_the_reader_kept_nothing_of_is_carried_whole_with_the_line_it_stands_under(rows, under, under_clause, data):
    units = _u("d.docx", rows)
    got = helpers_call.table_words(units, [])
    texts = [w["text"] for w in got["words"]]
    assert texts[0] == dict(rows)[under]
    assert texts[1].startswith("| ") and "---" not in "".join(texts)                      # the header row, never the dashes row
    assert texts[2:] == data                                                              # every data row, as written, in order
    assert {w["clause"] for w in got["words"]} == {under_clause}
    assert [int(w["place"].split()[1]) for w in got["words"]] == sorted(int(w["place"].split()[1]) for w in got["words"])
    assert got["rows"] == len(data) and not got["cut"]


def test_a_table_the_facts_already_cover_whole_is_left_alone():
    units = _u("d.docx", DOC_A)
    have = _words(units, {"line 9", "line 10"})
    assert helpers_call.table_words(units, have)["words"] == []
    assert helpers_call.table_words(units, have)["rows"] == 0


def test_a_table_covered_in_part_gains_the_rows_and_header_it_lacks_and_never_repeats_a_place():
    units = _u("d.docx", DOC_B)
    have = _words(units, {"line 5"})
    got = helpers_call.table_words(units, have)
    places = [w["place"] for w in got["words"]]
    assert "line 5" not in places and places == ["line 3", "line 4", "line 6", "line 7"]
    merged = helpers_call.merge_words(have, got["words"], units)
    assert [w["place"] for w in merged] == ["line 3", "line 4", "line 5", "line 6", "line 7"]      # the document's own order


def test_no_table_no_change_and_a_page_or_a_cell_is_never_taken_for_one():
    assert helpers_call.table_words(_u("d.docx", [(1, "TITLE"), (3, "1. One. Text of the clause.")]), [])["words"] == []
    pdf = [{"file": "p.pdf", "place": "page 1", "text": "| a | b |\n| 1 | 2 |\n| 3 | 4 |"}]
    xl = [{"file": "x.xlsx", "place": "Sheet1!A1", "text": "| a | b |"}, {"file": "x.xlsx", "place": "Sheet1!A2", "text": "| 1 | 2 |"}]
    assert helpers_call.table_words(pdf, [])["words"] == [] and helpers_call.table_words(xl, [])["words"] == []
    one_line = _u("d.docx", [(1, "1. Clause."), (3, "| only | one |"), (5, "2. Another clause.")])
    assert helpers_call.table_words(one_line, [])["words"] == []                           # one row alone is not a table


def test_a_very_long_table_is_cut_at_the_cap_and_says_so():
    rows = [(1, "7. Schedule."), (2, "| Item | Amount |"), (3, "| --- | --- |")] + [(3 + i, "| Item %d | $%d |" % (i, i * 10)) for i in range(1, 121)]
    got = helpers_call.table_words(_u("d.docx", rows), [])
    assert got["cut"] is True and len(got["words"]) <= helpers_call.TABLE_ROWS_MAX + 2
    assert got["words"][-1]["text"].startswith("| Item ") and sum(len(w["text"]) for w in got["words"]) <= helpers_call.TABLE_CHARS + 400


def test_the_new_code_names_no_matter_no_field_and_no_word():
    import inspect
    src = inspect.getsource(helpers_call.table_words) + inspect.getsource(helpers_call.merge_words)
    for w in ("lease", "rent", "amend", "nda", "Harborview", "fee", "price", "replace"):
        assert w not in src.lower(), w


# ------------------------------------------------------------------ the reader, end to end (a stand-in answer)
LEASELIKE = "\n".join(["SUPPLY AGREEMENT", "", "2.1 Price. The Buyer will pay the Price for each unit as set out here:", "",
                       "| Quarter | Units | Price per unit |", "| --- | --- | --- |",
                       "| First quarter 2027 | 400 | $12.50 |", "| Second quarter 2027 | 500 | $11.75 |", "",
                       "3. Delivery. The Seller will deliver within ten (10) days of the order."]) + "\n"


def _read(docs, monkeypatch, mode):
    (docs / "supply.txt").write_text(LEASELIKE, encoding="utf-8")
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    if mode is None:
        monkeypatch.delenv("CRISSA_FILL_TABLES", raising=False)
    else:
        monkeypatch.setenv("CRISSA_FILL_TABLES", mode)
    ask = lambda m: _reply([{"fact": "Delivery is within ten days", "figure": "ten (10) days", "place": "line 10",
                             "quote": "The Seller will deliver within ten (10) days of the order."}])   # the reader keeps the delivery, not the table
    return helpers_call.run_helper("every fact", "supply.txt", roots=[docs], ask=ask, user=True, asked=["Delivery period"], quotes=True)


def test_the_reader_that_skipped_the_table_has_it_carried_at_one(docs, monkeypatch):
    r = _read(docs, monkeypatch, "1")
    assert r["ok"], r
    texts = [w["text"] for w in r["words"]]
    assert "| First quarter 2027 | 400 | $12.50 |" in texts and "| Second quarter 2027 | 500 | $11.75 |" in texts
    assert any(t.startswith("2.1 Price.") for t in texts) and any(t.startswith("3. Delivery.") for t in texts)
    assert r["tables"]["shown"] is True and r["tables"]["rows"] == 2


def test_off_is_the_words_of_before_to_the_character_and_report_only_counts(docs, monkeypatch):
    before = _read(docs, monkeypatch, None)["words"]
    off = _read(docs, monkeypatch, "0")
    rep = _read(docs, monkeypatch, "report")
    assert off["words"] == before and "tables" not in off
    assert rep["words"] == before and rep["tables"]["shown"] is False and rep["tables"]["rows"] == 2 and rep["tables"]["cut"] is False
    assert not any("First quarter" in w["text"] for w in before)


def test_a_job_that_did_not_ask_for_the_documents_words_is_untouched(docs, monkeypatch):
    (docs / "supply.txt").write_text(LEASELIKE, encoding="utf-8")
    monkeypatch.delenv("CRISSA_FILL_QUOTE", raising=False)
    monkeypatch.setenv("CRISSA_FILL_TABLES", "1")
    r = helpers_call.run_helper("delivery", "supply.txt", roots=[docs], user=True, ask=lambda m: _reply(
        [{"fact": "Delivery", "figure": "ten (10) days", "place": "line 10", "quote": "within ten (10) days of the order"}]))
    assert r["ok"] and not r.get("words") and "tables" not in r


# ------------------------------------------------------------------ the job file keeps it, the fill is shown it
def test_the_job_file_keeps_the_report_and_the_words_block_shows_the_rows_in_place(tmp_path, monkeypatch):
    import json
    res = {"file": "d.docx", "facts": [{"fact": "Delivery", "figure": "ten (10) days", "place": "line 12", "file": "d.docx", "clause": "3"}],
           "words": [{"place": "line 5", "clause": "2.1", "text": "2.1 Price. The Buyer will pay the Price."},
                     {"place": "line 9", "clause": "2.1", "text": "| First quarter 2027 | 400 | $12.50 |"},
                     {"place": "line 12", "clause": "3", "text": "3. Delivery. The Seller will deliver within ten (10) days."}],
           "tables": {"rows": 1, "chars": 40, "shown": True, "cut": False}}
    monkeypatch.setattr(job_chain, "_side", lambda jid: tmp_path / ("%s.json" % jid))
    job_chain.save_facts("j1", [res])
    kept = json.loads((tmp_path / "j1.json").read_text())["docs"][0]
    assert kept["tables"] == res["tables"] and [w["place"] for w in kept["words"]] == ["line 5", "line 9", "line 12"]
    shown = job_chain._words_text({"docs": [kept]}, docs_as="0")
    assert shown.index("line 5") < shown.index("| First quarter 2027") < shown.index("line 12")


def test_the_rows_carried_by_code_do_not_use_the_words_cap_and_report_does_not_grow_it():
    base = []
    while "[cut" not in job_chain._words_text({"docs": [{"file": "d.docx", "words": base}]}, docs_as="0"):
        base.append({"place": "line %d" % (len(base) * 2 + 1), "clause": "1", "text": "word " * 20})
    base.pop()                                                                       # the words of the document fill the cap to within a line
    tab = [{"place": "line 900", "clause": "9", "text": "| a | b |" + " x" * 150}, {"place": "line 901", "clause": "9", "text": "| 1 | 2 |" + " y" * 150}]
    one = {"file": "d.docx", "words": base + tab}
    on = dict(one, tables={"rows": 1, "chars": 9, "shown": True, "cut": False, "added": 800})
    rep = dict(one, tables={"rows": 1, "chars": 9, "shown": False, "cut": False, "added": 800})
    assert "| 1 | 2 |" not in job_chain._words_text({"docs": [one]}, docs_as="0")        # without the rows' own room they would be cut
    assert "| 1 | 2 |" in job_chain._words_text({"docs": [on]}, docs_as="0")
    assert "| 1 | 2 |" not in job_chain._words_text({"docs": [rep]}, docs_as="0")
