"""24 Dec (build 31, wave 10, S6 row-block): a checklist row's material sits WITH the row. Invented text only; a stand-in brain, no port.

What the rehearsals of S1 + S3 + S5 together showed:
 (a) the row-fix round re-wrote rows from a few lines and lost the whole clauses the first fill had carried (a stated clause called
     'not stated' again, and the file was stamped CHECKED);
 (b) a right limit sum was followed about half the time: the SUM lines are the LAST lines of the facts text and the facts text is cut at a
     character cap, so with twenty sums most never reached the brain, in the sums step (it listed them again: rounds 3 and 4 asked the
     identical text) and in the fill;
 (c) the kind of limit was sometimes the wrong way round and nothing showed it;
 (d) limit sums were made again and again.
Switches (code default 0 each; off = not one character of any ask moves; golden from the base code): CRISSA_FIX_ROWS_WHOLE, CRISSA_FILL_ROW_SUMS,
and under CRISSA_FILL_LIMIT_SUMS: the standard as printed in the sentence, no repeated limit sum, the SUM lines never cut by the cap."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_not_stated_20261224 as NS  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from crissa_bridge import calculate_call as C, helpers_call, job_chain, local_docs, review_call, review_limits, row_block, template_fill  # noqa: E402

GOLDEN = ROOT / "tests" / "fixtures" / "row_block_asks_base_20261224.json"      # the asks of the scenario below, captured from the BASE code
ARGS = {"jobs": [{"document": "msa.docx", "brief": "terms", "calculate": True}], "template": "issues.xlsx", "output_name": "il"}
BARE = {"finding_4": "Does not meet. The Client indemnifies the Vendor in every case, so the indemnity is not mutual.",
        "finding_6": "Does not meet. The payment terms conflict.",
        "finding_8": "Meets. Confidentiality survives five years."}
NEW_SWITCHES = ("CRISSA_FIX_ROWS_WHOLE", "CRISSA_FILL_ROW_SUMS", "CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_DATE_SUMS")


def _sums_calcs():
    return []


def _brain(d: Path, rec: dict, sums_calcs=None, first=None, answers=None):
    answers = answers if answers is not None else []

    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            if "DOCUMENT: msa.docx" in u:
                return json.dumps({"facts": LQ._shape(d), "calcs": [], "not_found": []})
            return json.dumps({"facts": [], "calcs": [], "not_found": []})
        if s.startswith("You prepare the calculations"):
            rec.setdefault("sums", []).append([s, u])
            n = len(rec["sums"])
            calcs = sums_calcs(n, u) if callable(sums_calcs) else (sums_calcs or [])
            return json.dumps({"calcs": calcs})
        if s.startswith("You sort the fields"):
            return json.dumps({"remark": []})
        if "FIX THESE ROWS" in u:
            rec.setdefault("fix", []).append([s, u])
            return json.dumps({"values": answers.pop(0) if answers else {}})
        rec.setdefault("fill", []).append([s, u])
        return json.dumps({"values": first or dict(LQ._values(), **BARE)})
    return brain


@pytest.fixture()
def law(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    monkeypatch.setenv("CRISSA_FILL_REPAIR_SEES", "1")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_CLAUSE_CELL", "1")
    monkeypatch.setenv("CRISSA_FILL_CLAUSE_WHOLE", "1")
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    for k in NEW_SWITCHES:
        monkeypatch.delenv(k, raising=False)
    LQ._issues(jc)
    RL._docx(jc / "documents" / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    for m in (C, local_docs, template_fill, review_call):
        m.note_asker("bau", True)
    return jc


def _go(jc, monkeypatch, rec, **kw):
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(jc / "documents", rec, **kw))
    jid, st = _run(dict(ARGS))
    return jid, json.loads((jc / "jobs" / (jid + ".chain.json")).read_text()), st


def _rec(jc, name):
    return json.loads((jc / "outputs" / name).read_text())


def _scenario(law, monkeypatch) -> dict:
    """The first fill (held by NO QUOTE on three rows), then the row-fix round. The asks of both, as the brain was given them."""
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    r1: dict = {}
    _jid, side, _st = _go(law, monkeypatch, r1)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    r2: dict = {}
    _go(law, monkeypatch, r2, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}])
    return {"sums1": r1["sums"], "fill1": r1["fill"], "sums2": r2["sums"], "fix2": r2["fix"]}


def test_capture_the_base_asks(law, monkeypatch):
    """Run with ROW_BLOCK_CAPTURE=<path> on the BASE code to write the golden; otherwise a no-op."""
    path = os.environ.get("ROW_BLOCK_CAPTURE")
    if not path:
        pytest.skip("capture only")
    Path(path).write_text(json.dumps(_scenario(law, monkeypatch), indent=1, sort_keys=True))


LIABILITY = "Liability cap: standard check - 3 months against at least 12 months"
LIMIT_CALC = {"label": LIABILITY, "action": "limit_check",
              "args": {"value": 3, "limit": 12, "limit_kind": "least", "value_unit": "months", "limit_unit": "months"}}
UNPLACED = {"label": "Sentence of nothing", "action": "expr", "args": {"expression": "12 * 3"}}


def _on(monkeypatch, *names):
    for n in names:
        monkeypatch.setenv(n, "1")


# ------------------------------------------------------------------ the golden: every switch off, not one character of any ask moves
def test_every_switch_off_every_ask_is_byte_for_byte_the_base_asks(law, monkeypatch):
    got = _scenario(law, monkeypatch)
    gold = json.loads(GOLDEN.read_text())
    assert json.loads(json.dumps(got, sort_keys=True)) == gold, "an ask moved with the row-block switches at 0"


def test_the_clause_whole_block_of_the_first_fill_keeps_its_text_to_the_character_with_the_new_switches_off(law, monkeypatch):
    got = _scenario(law, monkeypatch)
    u = got["fill1"][0][1]
    assert job_chain.WHOLE_HEAD in u and "ROW Indemnity" in u and row_block.SUMS_TAIL not in u and row_block.SUMS_HEAD not in u


# ------------------------------------------------------------------ matching a label to a row, by the template's own printed titles
TITLES = ["Term remaining", "Security deposit: return", "Operating expenses: base year and limit", "Estoppel certificates", "Default and cure",
          "Holdover", "Notices"]


def test_a_label_equal_to_a_title_after_trimming_case_and_spaces_names_that_row():
    assert row_block.match_row("  security   DEPOSIT: return ", TITLES) == 1
    assert row_block.match_row("Holdover", TITLES) == 5


def test_a_label_that_holds_every_word_of_a_title_names_that_row_and_a_partial_title_names_none():
    assert row_block.match_row("Security deposit: return - standard check - 45 days vs 60 days maximum", TITLES) == 1
    assert row_block.match_row("Estoppel certificates: 10 days to answer", TITLES) == 3
    assert row_block.match_row("Default and cure (payment) - standard check", TITLES) == 4
    assert row_block.match_row("Operating expenses: controllable cap - 4% vs 5%", TITLES) is None           # 'base year and limit' is not in it
    assert row_block.match_row("Estoppel: 10 calendar days", TITLES) is None
    assert row_block.match_row("", TITLES) is None and row_block.match_row("anything", []) is None


def test_the_best_single_row_wins_and_a_tie_names_none():
    titles = ["Rent", "Rent increase", "Increase"]
    assert row_block.match_row("Rent increase: 3 percent", titles) == 1          # three rows hold all their words: the one with the most words
    assert row_block.match_row("Rent increase", ["Rent increase", "Increase rent"]) == 0       # exact first
    assert row_block.match_row("the rent and the increase", ["Rent", "Increase"]) is None      # two rows of one word each: a tie


def test_a_plural_and_a_singular_are_the_same_word():
    assert row_block.match_row("Estoppel certificate: ten days", TITLES) == 3


def test_placing_sums_keeps_the_order_leaves_the_labels_own_prefix_out_and_counts_the_rest():
    sums = [{"label": "Security deposit: return - check", "result": "Security deposit: return - check: Limit: at most 60 days. Value: 45 days. 45 days is 15 days under the limit: inside the limit."},
            {"label": "Base rent", "result": "Result: 3 (exact: 3)"},
            {"label": "Security deposit: return - check", "result": "Security deposit: return - check: Limit: at most 60 days. Value: 45 days. 45 days is 15 days under the limit: inside the limit."}]
    p = row_block.place(sums, TITLES)
    assert p["by_row"] == {"Security deposit: return": ["SUM Security deposit: return - check -> Limit: at most 60 days. Value: 45 days. 45 days is 15 days under the limit: inside the limit."]}
    assert p["placed_idx"] == [0, 2] and p["unplaced"] == ["Base rent"] and p["counts"] == {"Security deposit: return": 1}


def test_a_limit_check_with_the_same_numbers_for_the_same_row_has_the_same_key_whatever_its_label_says():
    a = {"label": "Security deposit: return - check", "action": "limit_check", "args": {"value": 45, "limit": 60, "limit_kind": "most", "value_unit": "days", "limit_unit": "days"}}
    b = {"label": "Security deposit: return: standard check", "action": "limit_check", "args": {"value": "45", "limit": 60.0, "limit_kind": "Most", "value_unit": "Days", "limit_unit": "days"}}
    c = dict(a, args=dict(a["args"], limit=90))
    d2 = dict(a, label="Holdover - check")
    assert row_block.limit_key(a, TITLES) == row_block.limit_key(b, TITLES) != ""
    assert row_block.limit_key(a, TITLES) != row_block.limit_key(c, TITLES) != row_block.limit_key(d2, TITLES)
    assert row_block.limit_key({"label": "x", "action": "expr", "args": {}}, TITLES) == ""
    e1 = dict(a, label="Some other words")
    e2 = dict(a, label="Some other words ")
    assert row_block.limit_key(e1, TITLES) == row_block.limit_key(e2, TITLES) != row_block.limit_key(a, TITLES)       # no row named: the label as written


def test_no_word_of_a_matter_and_no_list_of_row_names_stands_in_the_new_code():
    src = (Path(row_block.__file__)).read_text().lower()
    for w in ("deposit", "estoppel", "holdover", "indemn", "liability", "harborview", "lease", "service credit"):
        assert w not in src, w


# ------------------------------------------------------------------ the sums stay in sight (the facts cap cut them off)
def _big(n_sums=25):
    facts = [{"fact": "Fact number %d" % i, "figure": "figure %d" % i, "place": "line %d" % i} for i in range(500)]
    return {"docs": [{"file": "a.docx", "facts": facts}],
            "sums": [{"label": "Row %d: check" % i, "result": "Row %d: check: Limit: at most %d days. Value: 45 days. 45 days is inside the limit." % (i, 60 + i)} for i in range(n_sums)]}


def test_with_the_limit_sums_off_the_facts_text_is_cut_as_before_and_the_late_sums_are_lost():
    d = _big()
    t = job_chain._facts_text(d)
    assert len(t) == job_chain.MAX_FACT_CHARS + len("\n[cut]") and t.endswith("[cut]")
    assert "Row 24: check" not in t
    full = "\n".join(["DOCUMENT a.docx"] + ["- %s = %s [%s]" % (f["fact"], f["figure"], f["place"]) for f in d["docs"][0]["facts"]]
                     + ["- SUM %s -> %s" % (s["label"], s["result"]) for s in d["sums"]])
    assert t == full[:job_chain.MAX_FACT_CHARS] + "\n[cut]"


def test_with_the_limit_sums_on_every_sum_line_stands_after_the_cut_facts(monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS")
    d = _big()
    t = job_chain._facts_text(d)
    assert all("- SUM Row %d: check ->" % i in t for i in range(25)), "a SUM line was cut"
    body = t.split("\n- SUM ")[0]
    assert body.endswith("[cut]") and len(body) == job_chain.MAX_FACT_CHARS + len("\n[cut]")
    small = {"docs": [{"file": "a.docx", "facts": [{"fact": "F", "figure": "1", "place": "p"}]}], "sums": [{"label": "L", "result": "R"}]}
    assert job_chain._facts_text(small) == "DOCUMENT a.docx\n- F = 1 [p]\n- SUM L -> R"            # a text under the cap is the text of before
    assert job_chain._facts_text({"docs": small["docs"]}) == "DOCUMENT a.docx\n- F = 1 [p]"


def test_a_sum_that_stands_with_its_row_is_left_out_of_the_far_list(monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS")
    d = _big(3)
    t = job_chain._facts_text(d, sums_skip=[1])
    assert "SUM Row 0" in t and "SUM Row 1" not in t and "SUM Row 2" in t
    assert job_chain._facts_text(d, sums_skip=None) == job_chain._facts_text(d)


# ------------------------------------------------------------------ the limit sentence quotes the standard as printed
def test_the_limit_sentence_quotes_the_standard_when_one_is_given_and_is_as_before_when_not(monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS", "CRISSA_CALCULATE_TOOL")
    a = {"action": "limit_check", "value": 12, "limit": 12, "limit_kind": "most", "value_unit": "months", "limit_unit": "months", "label": "Term remaining"}
    base = C.run("calculate", a)
    std = "More than 12 months of the term remain at the date of review"
    r = C.run("calculate", dict(a, standard=std))
    assert r == base + ' Standard as printed: "%s".' % std and base.endswith("inside the limit.")
    d2 = dict(a, value_unit="dollars", standard="At least 10 Business Days")      # b31 limit-clean: two units it cannot relate are one plain fact line
    r2 = C.run("calculate", d2)
    assert "The value is in dollars and the limit is in months" in r2 and r2.endswith('Standard as printed: "At least 10 Business Days".')
    assert review_call.rerun(dict(a, standard=std)) == r                                    # the judge's re-run gives the line the job got


def test_the_sums_text_asks_for_the_row_title_and_one_sum_a_row_and_says_how_the_sentence_reads(monkeypatch):
    t = review_limits.LIMIT_SUMS_TEXT
    assert "starts with the row's title exactly as the template prints it" in t and "one sum for the row" in t and "quotes the standard as printed" in t
    for w in ("never", "Do not", "don't", "must not", "avoid", "Harborview", "Vendor"):
        assert w not in t, w


# ------------------------------------------------------------------ through the chain
def _fill_user(rec):
    return rec["fill"][0][1]


def test_a_sum_named_for_a_row_stands_inside_that_rows_block_and_not_in_the_far_list(law, monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_ROW_SUMS")
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    jid, side, _st = _go(law, monkeypatch, rec, sums_calcs=lambda n, u: [LIMIT_CALC, UNPLACED] if n == 1 else [])
    u = _fill_user(rec)
    assert side["row_sums"]["placed"] == 1 and side["row_sums"]["unplaced"] == 1 and side["row_sums"]["unplaced_labels"] == ["Sentence of nothing"]
    assert side["row_sums"]["rows"] == {"Liability cap": 1}
    row = u.split("ROW Liability cap\n", 1)[1].split("\nROW ", 1)[0]
    assert "SUM %s -> Limit: at least 12 months. Value: 3 months. 3 months is 9 months under the limit: outside the limit." % LIABILITY in row
    assert 'Standard as printed: "Cap of no less than 12 months of fees paid or payable"' in row
    assert "- SUM %s" % LIABILITY not in u                                 # not in the far list too
    assert "- SUM Sentence of nothing -> " in u                              # a sum that names no row stays where it was
    assert job_chain.WHOLE_HEAD in u and row_block.SUMS_TAIL in u and u.index("THE WHOLE CLAUSES") < u.index("SUM %s" % LIABILITY)
    assert [x["title"] for x in side["row_index"]][0] == "Liability cap" and side["row_index"][0]["standard"].startswith("Cap of no less")


def test_with_the_clause_block_off_the_rows_sums_stand_in_a_block_of_their_own(law, monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_ROW_SUMS")
    monkeypatch.setenv("CRISSA_FILL_CLAUSE_WHOLE", "0")
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    _go(law, monkeypatch, rec, sums_calcs=lambda n, u: [LIMIT_CALC] if n == 1 else [])
    u = _fill_user(rec)
    assert row_block.SUMS_HEAD in u and job_chain.WHOLE_HEAD not in u
    assert u.split("ROW Liability cap\n", 1)[1].startswith("SUM %s -> Limit: at least 12 months" % LIABILITY)


def test_row_sums_off_the_fill_ask_keeps_its_far_list_whatever_the_limit_switch_says(law, monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS")
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    _jid, side, _st = _go(law, monkeypatch, rec, sums_calcs=lambda n, u: [LIMIT_CALC] if n == 1 else [])
    u = _fill_user(rec)
    assert "- SUM %s -> %s: Limit: at least 12 months." % (LIABILITY, LIABILITY) in u and "row_sums" not in side and row_block.SUMS_HEAD not in u


def test_the_same_limit_sum_listed_again_every_round_is_one_sum_and_the_repeats_are_counted(law, monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS")
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    again = dict(LIMIT_CALC, label="Liability cap: another label for the same sum")
    _jid, side, st = _go(law, monkeypatch, rec, sums_calcs=lambda n, u: [LIMIT_CALC, again] if n <= 3 else [])
    limit_sums = [x for x in side["sums"] if "Limit:" in x["result"]]
    assert len(limit_sums) == 1 and limit_sums[0]["limit_key"] and side["limit_repeats"] == 1 + 2 + 2       # the twin in round 1, then both again in rounds 2 and 3
    assert "1 sum" in st["steps"][1]["result"] or "(0 by the helpers inside their documents, 1 across" in st["steps"][1]["result"]


def test_a_limit_check_off_switch_is_not_deduplicated_because_it_is_refused_whole(law, monkeypatch):
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    _jid, side, _st = _go(law, monkeypatch, rec, sums_calcs=lambda n, u: [LIMIT_CALC] if n == 1 else [])
    assert not [x for x in side.get("sums") or [] if "Limit:" in x["result"]] and "limit_repeats" not in side


def _held_first(law, monkeypatch):
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    _jid, side, _st = _go(law, monkeypatch, rec)
    return _rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")


def _fix(law, monkeypatch, rec, **kw):
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    return _go(law, monkeypatch, rec, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}], **kw)


def test_the_fix_ask_carries_the_whole_clauses_of_exactly_the_rows_it_rewrites(law, monkeypatch):
    held = _held_first(law, monkeypatch)
    assert held["clause_shown"]                                              # the first fill showed the whole clauses
    _on(monkeypatch, "CRISSA_FIX_ROWS_WHOLE")
    rec: dict = {}
    _jid, side, _st = _fix(law, monkeypatch, rec)
    u = rec["fix"][0][1]
    gold = json.loads(GOLDEN.read_text())["fix2"][0][1]
    assert u.startswith(gold) and u[len(gold):].startswith("\n\n" + job_chain.WHOLE_HEAD)          # the ask of before, then the block
    block = u[len(gold):]
    assert "ROW Indemnity" in block                                          # the only rewritten row that points to a clause here (the reader's fact names 11.1)
    assert "ROW Liability cap" not in block and "ROW Data-breach" not in block         # a row the ask does not rewrite is not carried
    assert "11.1 The Client will defend, indemnify" in block and "12.1 The total aggregate" not in block
    assert len(block) < 4500


def test_the_record_of_a_fix_round_says_what_the_fix_ask_showed_per_row(law, monkeypatch):
    held = _held_first(law, monkeypatch)
    _on(monkeypatch, "CRISSA_FIX_ROWS_WHOLE")
    rec: dict = {}
    _jid, side, _st = _fix(law, monkeypatch, rec)
    new = _rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert new["clause_shown"] == held["clause_shown"]                       # a row that was kept: what the first fill showed
    f = new["clause_shown_fix"]
    assert f["fields"] == ["finding_4", "finding_6", "finding_8"] and "11.1" in f["shown"]["msa.docx"] and "12.1" not in f["shown"]["msa.docx"]
    assert side["clause_whole_rows"]["shown_in_ask"] is True and "12.1" not in str(side["clause_whole_rows"]["rows"])


def test_without_the_fix_switch_the_fix_record_is_the_recompute_of_before(law, monkeypatch):
    _held_first(law, monkeypatch)
    rec: dict = {}
    _jid, side, _st = _fix(law, monkeypatch, rec)
    assert "clause_shown_fix" not in _rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert "clause_whole_rows" not in side


def test_the_fix_ask_also_carries_each_rewritten_rows_sum_inside_its_block(law, monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_ROW_SUMS", "CRISSA_FIX_ROWS_WHOLE")
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    calc = {"label": "Payment terms: standard check - 30 days against Net 45", "action": "limit_check",
            "args": {"value": 30, "limit": 45, "limit_kind": "least", "value_unit": "days", "limit_unit": "days"}}
    _shape0 = LQ._shape                                                       # b31 limit-clean: a limit sum's value is a figure of a document: the reader states the 30 days
    monkeypatch.setattr(LQ, "_shape", lambda d: _shape0(d) + [{"fact": "Payment term", "figure": "thirty (30) days", "place": NS._place(d, "6.2 "),
                                                               "quote": "6.2 Each invoice is payable within thirty (30) days of the invoice date."}])
    rec1: dict = {}
    _go(law, monkeypatch, rec1, sums_calcs=lambda n, u: [LIMIT_CALC, calc] if n == 1 else [])
    rec2: dict = {}
    _fix(law, monkeypatch, rec2, sums_calcs=lambda n, u: [LIMIT_CALC, calc] if n == 1 else [])
    block = rec2["fix"][0][1].split(job_chain.WHOLE_HEAD, 1)[1]
    pay = block.split("ROW Payment terms\n", 1)[1].split("\nROW ", 1)[0]
    assert "SUM %s -> Limit: at least 45 days. Value: 30 days. 30 days is 15 days under the limit: outside the limit." % calc["label"] in pay
    assert "Liability cap" not in block                                       # its sum belongs to a row the ask does not rewrite


def test_a_fix_round_with_only_the_sums_switch_gets_a_block_of_sums_and_no_clauses(law, monkeypatch):
    _on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_ROW_SUMS")
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    calc = {"label": "Payment terms: standard check - 30 days against Net 45", "action": "limit_check",
            "args": {"value": 30, "limit": 45, "limit_kind": "least", "value_unit": "days", "limit_unit": "days"}}
    _shape0 = LQ._shape                                                       # b31 limit-clean: the value of a limit sum is a figure the reader states
    monkeypatch.setattr(LQ, "_shape", lambda d: _shape0(d) + [{"fact": "Payment term", "figure": "thirty (30) days", "place": NS._place(d, "6.2 "),
                                                               "quote": "6.2 Each invoice is payable within thirty (30) days of the invoice date."}])
    _go(law, monkeypatch, {}, sums_calcs=lambda n, u: [calc] if n == 1 else [])
    rec2: dict = {}
    _fix(law, monkeypatch, rec2, sums_calcs=lambda n, u: [calc] if n == 1 else [])
    u = rec2["fix"][0][1]
    assert row_block.SUMS_HEAD in u and job_chain.WHOLE_HEAD not in u and "SUM %s -> Limit: at least 45 days" % calc["label"] in u


# ------------------------------------------------------------------ the checker reads the fix round's rows by what the fix ask showed
def test_a_rewritten_row_that_says_not_stated_is_judged_by_the_fix_asks_clauses_and_a_kept_row_by_the_first_fills():
    msa = [{"file": "msa.docx", "place": "line %d" % (2 * i + 1), "text": t, "form": False, "ocr": False} for i, t in enumerate(NS.MSA)]
    fields = [{"name": "clause_7", "value": "Clause 9"}, {"name": "finding_7", "value": "Not stated"},
              {"name": "clause_3", "value": "Clause 9"}, {"name": "finding_3", "value": "Not stated"}]
    form = [{"file": "issues.xlsx", "place": "Sheet!A%d" % i, "text": t, "form": True, "ocr": False} for i, t in enumerate(["x"])]
    rows = [(None, ["9"], [("c", "clause_7", "Clause 9", True), ("f", "finding_7", "Not stated", True)]),
            (None, ["9"], [("c", "clause_3", "Clause 9", True), ("f", "finding_3", "Not stated", True)])]
    rec = {"clause_shown": {"msa.docx": ["9", "9.1"]}, "clause_shown_fix": {"fields": ["finding_7"], "shown": {"msa.docx": []}}}
    hits = review_call._silent_unshown(rec, rows, msa + form, {}, [])
    assert [h["field"] for h in hits] == ["finding_7"]                          # the re-written row: the fix ask showed no clause 9; the kept row: the first fill did
    rec2 = {"clause_shown_fix": {"fields": ["finding_7"], "shown": {"msa.docx": ["9", "9.1"]}}}
    assert review_call._silent_unshown(rec2, rows, msa + form, {}, []) == []   # the re-written row was shown it; the kept row has no list: not judged here
    assert review_call._silent_unshown({}, rows, msa + form, {}, []) == []


# ------------------------------------------------------------------ the registers
def test_the_switches_ship_at_zero_with_a_why_and_the_code_default_is_zero():
    gold = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    for n, ships in (("CRISSA_FIX_ROWS_WHOLE", "1"), ("CRISSA_FILL_ROW_SUMS", "1")):   # 12-25: the foreman turned the fix round's whole clauses on after two back-to-back lease rounds
        assert gold["env"][n] == ships and gold["why"].get(n)
    assert row_block.fix_whole_on({}) is False and row_block.row_sums_on({}) is False
    assert row_block.fix_whole_on({"CRISSA_FIX_ROWS_WHOLE": "1"}) and row_block.row_sums_on({"CRISSA_FILL_ROW_SUMS": "1"})
