"""12-24 (build 31, M5 law-repair; the stored rounds r31b / r31c, Harborview issue list). Invented text only; a stand-in brain, no port.
The fault read in those runs: 11 of 12 first fills handed rows to the REPAIR ask because a CLAUSE NUMBER in a finding ('Clause 7.4',
'Clause 4.2') stood in no fact (the facts cite only the clauses the reader read); the clause numbers were true lines of the contract.
The repair ask then showed only the facts (no documents' own words, no instruction), so its rewrite lost the quotation and sometimes
the right clause.

CRISSA_FILL_REPAIR_SEES (code default 0, ships 1; acts only for a job that kept the documents' own words):
  - a figure written as a clause number that is a numbered line of a document the job read is TRACED to that document (not a figure);
  - a row that still has an untraced figure is repaired by an ask that holds what the first fill saw (its instruction, the facts with
    their clauses, THE DOCUMENTS' OWN WORDS) and, for each named row, the line each clause it cites really reads;
  - the repair's answer replaces only the rows that were named, by code.
CRISSA_FILL_FACTS_PLAIN (report ships | 1 | 0): the facts that only repeat a field's name are left out of the fill's facts when the
words block holds their place (report = counted and logged, the ask is unchanged)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call  # noqa: E402

ARGS = {"jobs": [{"document": "msa.docx", "brief": "terms"}], "template": "issues.xlsx", "output_name": "il"}


def _brain(d: Path, fills: list, fixes: list, fix_values: dict | None = None, values: dict | None = None):
    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            if "DOCUMENT: msa.docx" in u:
                return json.dumps({"facts": LQ._shape(d), "calcs": [], "not_found": []})
            return json.dumps({"facts": [], "calcs": [], "not_found": []})
        if s.startswith("You prepare the calculations"):
            return json.dumps({"calcs": []})
        if s.startswith("You sort the fields"):
            return json.dumps({"remark": []})
        if "FIX THESE VALUES" in u:
            fixes.append((s, u, max_tokens))
            return json.dumps({"values": fix_values or {}})
        fills.append((s, u, max_tokens))
        return json.dumps({"values": values or LQ._values()})
    return brain


def _go(jc, monkeypatch, **kw):
    LQ._issues(jc)
    d = jc / "documents"
    RL._docx(d / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    fills, fixes = [], []
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(d, fills, fixes, **kw))
    jid, st = _run(dict(ARGS))
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    return fills, fixes, side, st


@pytest.fixture()
def on(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    monkeypatch.setenv("CRISSA_FILL_REPAIR_SEES", "1")


# ------------------------------------------------------------------ 1. a true clause number is not an untraced figure
def test_the_reader_keeps_each_documents_numbered_lines_for_the_fill(jc, monkeypatch, on):
    _fills, _fixes, side, _st = _go(jc, monkeypatch)
    msa = next(x for x in side["docs"] if x["file"] == "msa.docx")
    labels = {c["label"] for c in msa["clauses"]}
    assert {"3.1", "6.2", "7.1", "7.4", "9.1", "11.1", "12.1", "b.2"} <= labels
    assert next(c["text"] for c in msa["clauses"] if c["label"] == "7.4").startswith("7.4 This clause continues for five (5) years")


def test_a_clause_number_that_is_a_numbered_line_of_a_document_read_needs_no_repair(jc, monkeypatch, on):
    fills, fixes, side, st = _go(jc, monkeypatch)
    assert len(fills) == 1 and fixes == []                         # 6.2, 7.4 and 9.1 are lines of the contract the facts did not cite
    assert side["values"]["finding_8"] == LQ.BAR["finding_8"] and side["values"]["finding_6"] == LQ.BAR["finding_6"]
    assert side["origins"]["finding_8"] == "document" and "No source for a figure" not in st["steps"][-1]["result"]


def test_with_the_switch_off_the_repair_is_asked_as_before(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    monkeypatch.setenv("CRISSA_FILL_REPAIR_SEES", "0")
    fills, fixes, _side, _st = _go(jc, monkeypatch)
    assert len(fixes) == 1
    s, u, mt = fixes[0]
    assert s == job_chain.fill_system() and mt == 1500 and job_chain.WORDS_HEAD not in u
    assert "FIX THESE VALUES. Each has a figure that is in no fact and no SUM; write the value again with only figures copied as a fact or a " \
           "SUM writes them, or without the figure, or Not stated." in u


def test_a_clause_number_no_document_has_is_still_an_untraced_figure(jc, monkeypatch, on):
    wrong = dict(LQ._values(), finding_8="Meets. Clause 7.9: \u201cThis clause continues for five (5) years after this Agreement ends.\u201d")
    fills, fixes, side, _st = _go(jc, monkeypatch, values=wrong, fix_values={"finding_8": LQ.BAR["finding_8"]})
    assert len(fixes) == 1 and "- finding_8 = " in fixes[0][1] and "(no source: 7.9)" in fixes[0][1]
    assert "- finding_6 = " not in fixes[0][1] and "- clause_8 = " not in fixes[0][1]
    assert side["values"]["finding_8"] == LQ.BAR["finding_8"]


# ------------------------------------------------------------------ 2. the repair sees what the first fill saw
def test_the_repair_ask_holds_the_instruction_the_facts_the_words_and_each_named_rows_clause_line(jc, monkeypatch, on):
    wrong = dict(LQ._values(), finding_8="Meets. Clause 7.4 and clause 7.9: \u201cThis clause continues for five (5) years\u201d.")
    fills, fixes, _side, _st = _go(jc, monkeypatch, values=wrong, fix_values={"finding_8": LQ.BAR["finding_8"]})
    (s1, u1, m1), (s2, u2, m2) = fills[0], fixes[0]
    assert s2 == s1 and m2 == m1 == job_chain.FILL_QUOTE_TOKENS          # the same instruction, the same room
    assert job_chain.FILL_QUOTE in s2
    assert job_chain.WORDS_HEAD in u2 and u2.count("[%s, clause 11.1] %s" % (NS._place(jc / "documents", "11.1 "), LQ.L11)) == 1
    assert '- Finding for indemnity = "%s"' % LQ.Q11 in u2               # the facts as the first fill saw them
    tail = u2[u2.index("FIX THESE VALUES"):]
    assert "in no fact, no SUM and no line of THE DOCUMENTS' OWN WORDS" in tail
    assert "- finding_8 = " in tail and "(no source: 7.9)" in tail
    assert "Clause 7.4 reads: 7.4 This clause continues for five (5) years after this Agreement ends." in tail
    assert "No document read has a clause numbered 7.9." in tail
    assert u2.startswith("FIELDS: finding_8")                            # only the named row is asked for


def test_the_repair_answer_may_only_replace_the_rows_that_were_named(jc, monkeypatch, on):
    wrong = dict(LQ._values(), finding_8="Meets. Clause 7.9: \u201cThis clause continues for five (5) years\u201d.")
    # the stand-in repair answers the named row AND two rows nobody named, one of them with a different (wrong) text
    fix = {"finding_8": LQ.BAR["finding_8"], "finding_3": "Clause 12.1 says nothing.", "finding_4": "A rewritten row."}
    _fills, fixes, side, _st = _go(jc, monkeypatch, values=wrong, fix_values=fix)
    assert len(fixes) == 1
    assert side["values"]["finding_8"] == LQ.BAR["finding_8"]
    assert side["values"]["finding_3"] == LQ.BAR["finding_3"] and side["values"]["finding_4"] == LQ.BAR["finding_4"]      # kept cell for cell
    assert side["repair"]["named"] == ["finding_8"] and sorted(side["repair"]["refused"]) == ["finding_3", "finding_4"]


def test_apply_repair_is_by_code_not_by_the_asks_wording():
    values = {"a": "kept A", "b": "old B", "c": "kept C"}
    got = {"a": "CHANGED A", "b": "new B", "c": "CHANGED C", "z": "from nowhere"}
    new, refused = job_chain.apply_repair(values, got, ["b"])
    assert new == {"a": "kept A", "b": "new B", "c": "kept C"} and sorted(refused) == ["a", "c", "z"]
    new, refused = job_chain.apply_repair(values, {"b": "   "}, ["b"])
    assert new == values and refused == []                               # an empty answer for a named row changes nothing


def test_the_repair_ask_of_a_job_with_no_words_is_the_ask_of_before(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_REPAIR_SEES", "1")
    monkeypatch.delenv("CRISSA_FILL_QUOTE", raising=False)
    wrong = dict(LQ._values(), finding_8="Meets. Clause 7.9: five (5) years.")
    _fills, fixes, _side, _st = _go(jc, monkeypatch, values=wrong, fix_values={})
    assert fixes and job_chain.WORDS_HEAD not in fixes[0][1] and job_chain.FILL_QUOTE not in fixes[0][0]


# ------------------------------------------------------------------ the facts that only repeat a field's name (fault 2)
def test_report_mode_counts_the_answer_shaped_facts_and_leaves_the_ask_alone(jc, monkeypatch, on):
    monkeypatch.delenv("CRISSA_FILL_FACTS_PLAIN", raising=False)          # the shipped value is report
    fills, _fixes, side, _st = _go(jc, monkeypatch)
    assert "- Finding for indemnity = " in fills[0][1]
    assert side["facts_plain"]["would_leave_out"] >= 2


def test_armed_the_fill_is_shown_the_words_instead_of_the_facts_that_repeat_a_fields_name(jc, monkeypatch, on):
    monkeypatch.setenv("CRISSA_FILL_FACTS_PLAIN", "1")
    fills, _fixes, side, _st = _go(jc, monkeypatch)
    u = fills[0][1]
    assert "Finding for indemnity" not in u and "Clause reference for indemnity" not in u
    assert LQ.L11 in u and job_chain.WORDS_HEAD in u                      # what they said is in the words block, with its clause
    assert side["facts_plain"]["left_out"] >= 2
    assert [f for x in side["docs"] for f in x["facts"] if f["fact"] == "Finding for indemnity"]       # the job file keeps every fact


def test_facts_plain_leaves_a_fact_whose_place_the_words_block_does_not_hold():
    d = {"docs": [{"file": "m.docx", "facts": [
        {"fact": "Finding for fee", "figure": "$5", "place": "line 3"},
        {"fact": "Finding for term", "figure": "3 years", "place": "line 9"}],
        "words": [{"place": "line 9", "clause": "3.1", "text": "3.1 The term is three (3) years from signature."}]}], "sums": []}
    kept, out = job_chain.plain_facts(d, ["Fee: Finding", "Term: Finding"])
    assert [f["fact"] for f in kept["docs"][0]["facts"]] == ["Finding for fee"] and out == 1
