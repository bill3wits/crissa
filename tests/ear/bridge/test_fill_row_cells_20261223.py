"""b30 12-23 (law fill reliability, F1 and F3 of share BRIEF-20261223-b30-law-fill-reliability.md): in a checklist-against-a-draft table
(row title | the firm's printed standard | clause_n | finding_n | note_n) the helpers and the fill saw each field as a bare label
('Term length: Finding'), never the row's printed cell. The helper of the firm's checklist read its own standard cell as the 'finding' and
the fill copied it (F1); the helper of the draft spent its facts on clause numbers and had none for the clause itself (F3, 'no finding is
stated' for three rows). CRISSA_FILL_ROW_CELLS (1 = on): the helpers' brief and the fill's user text carry each row's printed cells with
their column headings, with two sentences saying what a field of such a row takes. 0 = the texts of before, to the character."""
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
from test_job_chain_20261216 import jc, _run, EVENTS  # noqa: E402,F401
from crissa_bridge import helpers_call, job_chain  # noqa: E402

STD1 = "Initial term of no more than 3 years"
STD2 = "Cure period of no more than 30 days"


def _issue_list(jc, name="issues.xlsx"):
    RL._xlsx(jc / "documents" / name, {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding", "Note"],
        [1, "Term length", STD1, "{{clause_1}}", "{{finding_1}}", "{{note_1}}"],
        [2, "Termination for breach", STD2, "{{clause_2}}", "{{finding_2}}", "{{note_2}}"]]})
    return name


def test_the_printed_cells_of_each_row_come_with_their_column_heading(jc):
    t = job_chain.printed_cells_lines(_issue_list(jc))
    assert t.splitlines() == ["- Term length: Standard of the firm = " + STD1, "- Termination for breach: Standard of the firm = " + STD2]


def test_a_markdown_table_reads_the_same(jc):
    (jc / "documents" / "t.md").write_text("| Item | Standard | Finding | Note |\n| --- | --- | --- | --- |\n| Term | " + STD1 +
                                           " | {{finding_1}} | {{note_1}} |\n", encoding="utf-8")
    assert job_chain.printed_cells_lines("t.md") == "- Term: Standard = " + STD1


def test_a_template_without_a_table_row_has_none_and_its_instruction_is_the_one_of_before(jc):
    assert job_chain.printed_cells_lines("summary-template.xlsx") == "" and job_chain.printed_user_line("summary-template.xlsx") == ""
    assert job_chain.fill_rules("summary-template.xlsx") == ""


def test_the_switch_off_gives_nothing_and_the_instruction_of_before(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_ROW_CELLS", "0")
    assert job_chain.printed_cells_lines(_issue_list(jc)) == "" and job_chain.fill_rules(_issue_list(jc)) == "" and job_chain.printed_user_line(_issue_list(jc)) == ""


def test_the_helpers_brief_says_the_printed_cells_are_no_fact_of_a_document(jc):
    _issue_list(jc)
    fb = job_chain.field_brief({"template": "issues.xlsx"})
    assert "Standard of the firm = " + STD1 in fb and "already in the file" in fb and "list the field in not_found" in fb


def test_the_helpers_brief_asks_for_one_fact_per_field_and_whose_statement_it_is(jc):
    _issue_list(jc)
    fb = job_chain.field_brief({"template": "issues.xlsx"})
    assert "one fact for EACH field" in fb and "whose statement it is" in fb and "number of the clause" in fb


def test_the_sums_instruction_and_ask_are_the_ones_of_before(jc, monkeypatch):
    """12-23: shown the printed cells, the sums step worked out a 'gap' for every row (14 sums of 0 or 1 in one run; the control: 0 sums in 9 of 10).
    The sums step is not touched."""
    _issue_list(jc)
    asks = []

    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            return json.dumps({"facts": [{"fact": "Term length", "figure": "Harbor Plaza", "place": "Summary!B1", "quote": "Harbor Plaza"}], "calcs": [], "not_found": []})
        if s.startswith("You prepare the calculations"):
            asks.append((s, u))
            return json.dumps({"calcs": []})
        return json.dumps({"values": {"clause_1": "Clause 3.1", "finding_1": "x", "note_1": "", "clause_2": "Clause 14", "finding_2": "y", "note_2": ""}})
    monkeypatch.setattr(helpers_call, "ask_brain", brain)
    _run({"jobs": [{"document": "deal.xlsx", "brief": "terms"}], "template": "issues.xlsx", "output_name": "il"})
    s, u = asks[0]
    assert s == job_chain.SUMS_SYSTEM and "PRINTED CELLS" not in u


def test_the_helper_reads_the_whole_brief(jc):
    seen = []
    helpers_call.run_helper("x" * 3000, "deal.xlsx", roots=[jc / "documents"], user=True, ask=lambda m: seen.append(m) or "{}")
    assert seen and "x" * 3000 in seen[0][1]["content"]


def test_the_fill_is_shown_the_printed_cells_and_the_two_sentences(jc, monkeypatch):
    _issue_list(jc)
    asks = []
    orig = helpers_call.ask_brain

    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            return json.dumps({"facts": [{"fact": "Term length", "figure": "Harbor Plaza", "place": "Summary!B1", "quote": "Harbor Plaza"}], "calcs": [], "not_found": []})
        if s.startswith("You prepare the calculations"):
            return json.dumps({"calcs": []})
        asks.append((s, u))
        return json.dumps({"values": {"clause_1": "Clause 3.1", "finding_1": "Three years", "note_1": "", "clause_2": "Clause 14", "finding_2": "30 days", "note_2": ""}})
    monkeypatch.setattr(helpers_call, "ask_brain", brain)
    _run({"jobs": [{"document": "deal.xlsx", "brief": "terms"}], "template": "issues.xlsx", "output_name": "il"})
    s, u = asks[0]
    assert "PRINTED CELLS OF THE TABLE ROWS" in u and "Term length: Standard of the firm = " + STD1 in u
    assert u.index("PRINTED CELLS") < u.index("DOCUMENT ")
    assert job_chain.FILL_PRINTED in s and job_chain.FILL_WHOSE in s and s.startswith(job_chain.fill_system())
    assert s == job_chain.fill_system() + job_chain.fill_rules("issues.xlsx")


def test_the_fill_texts_name_no_matter_clause_or_figure():
    for t in (job_chain.FILL_PRINTED, job_chain.FILL_WHOSE, job_chain.HELPER_PRINTED):
        for w in ("insurance", "indemn", "assign", "Harborview", "Pacific", "10,000,000", "2,000,000", "firm's", "finding_"):
            assert w not in t, w


def test_a_figure_the_template_prints_in_a_row_is_a_source_like_a_fact():
    """Found in the rehearsals (12-23): with the row's standard no longer reported as a 'fact' by the firm's checklist helper, a finding that
    names the printed standard's figure (99.5 percent) had a figure in no fact and no sum, so every such list went through the sums repair
    and the fix-fill (which cannot see the printed cells): gaps worked out for every row, 'the standard is not stated' written. The printed
    text's figures now count as the document's own."""
    d = {"docs": [{"file": "a.docx", "facts": [{"fact": "Availability target", "figure": "99.9 percent", "place": "line 47"}], "calcs": []}], "sums": []}
    v = "Availability is 99.9 percent, which meets the standard of at least 99.5 percent."
    doc, calc = job_chain._source_numbers(d)
    assert job_chain._origin(v, doc, calc, "")[0] == "untraced"
    d["printed_text"] = "- Service levels: Standard of the firm = Availability of at least 99.5 percent, with service credits"
    doc, calc = job_chain._source_numbers(d)
    assert job_chain._origin(v, doc, calc, "") == ("document", [])
