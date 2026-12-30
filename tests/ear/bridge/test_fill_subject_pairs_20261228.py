"""12-28 (build 31, in force by subject). A LATER PAPER CHANGES A TERM WITHOUT NAMING THE EARLIER CLAUSE'S NUMBER: the amendment's section sets the reserve
at a new figure, the lease's clause 6.1 states the old one, and nothing paired them (the number-naming reading never makes a unit for it).
ONE switch, CRISSA_FILL_SUBJECT_PAIRS (code default and shipped value '0'): 0 = nothing is asked, kept or read, every text equals the base's, to the
character; report = the ask is made and the records kept (and would-lines), no reader sees a subject pair; 1 = the four readers (the block, the
quotation hold, the figure check, the limit rules) see the kept pairs through the records they already read.
Invented text and figures only; a stand-in brain, no port, no folder of a rehearsal."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import helpers_call, in_force_shown as ifs, job_chain, later_effect as le, limit_source, review_call, review_figures as rfig  # noqa: E402

SP = le.SUBJECT_ENV
L, A, C = "02_main_lease.docx", "03_first_amendment.docx", "04_side_letter.docx"


def _u(file, place, text):
    return {"file": file, "place": place, "text": text, "form": False, "ocr": False}


UNITS = [
    _u(L, "line 1", "OFFICE LEASE FOR HARBOR ROW"), _u(L, "line 2", "Dated 4 March 2022"),
    _u(L, "line 5", "1.2 Landlord is Harbor Row Holdings."),
    _u(L, "line 10", "6.1 Tenant has paid a reserve of $64,200.00 (the \"Reserve\") as security."),
    _u(L, "line 11", "6.2 Landlord will apply the Reserve to unpaid rent within ten (10) Business Days."),
    _u(L, "line 12", "6.3 Landlord returns the Reserve within thirty (30) days after the term ends."),
    _u(A, "line 1", "FIRST AMENDMENT TO OFFICE LEASE FOR HARBOR ROW"), _u(A, "line 2", "Dated 20 January 2025"),
    _u(A, "line 3", "This amends the lease dated 4 March 2022."),
    _u(A, "line 20", "8. Reserve. The Reserve is raised to $91,750.00 from the amendment date."),
    _u(A, "line 21", "9. Notices. Notices are sent within fifteen (15) days of the event."),
]
CARD = [{"row": 9, "title": "Reserve return", "standard": "Returned within 30 days", "clauses": [[L, "6.1"], [L, "6.2"], [L, "6.3"], [A, "8"]], "not_found": []},
        {"row": 3, "title": "Notices", "standard": "x", "clauses": [[L, "6.2"], [A, "9"]], "not_found": []}]


def _ctx(units=None):
    return ifs.context(units or UNITS)


def _cands(card=None, units=None):
    ctx = _ctx(units)
    files = sorted(ctx[0], key=lambda f: ctx[1].get(f) or (0, 0, 0), reverse=True)
    return le.subject_candidates(ctx, files, CARD if card is None else card), ctx, files


def _defs(ctx):
    return {f: helpers_call._wh_defs(ctx[0][f]) for f in ctx[0]}


def _rec(picks, effect="sets", words="The Reserve is raised to $91,750.00", rows=(9,)):
    c = next(x for x in _cands()[0] if x["later_clause"] == "8")
    return le.read_subject_answer({"items": [{"n": 1, "effect": effect, "words": words, "changes": list(picks)}]}, [c], _defs(_ctx()), 1.0)[0]


def _kept(picks=("6.1",)):
    return _rec(picks)


# ------------------------------------------------------------------ the switch
def test_the_switch_reads_and_its_code_default_is_zero():
    assert le.subject_mode({}) == "0" and le.subject_mode({SP: "report"}) == "report" and le.subject_mode({SP: "1"}) == "1"
    assert le.subject_mode({SP: "on"}) == "1" and le.subject_mode({SP: "weird"}) == "0" and le.subject_mode({SP: "off"}) == "0"


def test_the_switch_ships_zero_with_a_why_and_public_docs_and_an_owed_verdict():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][SP] == "0" and len(cfg["why"][SP]) > 200
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text())
    assert SP in docs["env"]
    owed = json.loads((ROOT / "config" / "owed-verdicts.json").read_text())
    assert any(x.get("switch") == SP for x in (owed if isinstance(owed, list) else owed["rows"]))


# ------------------------------------------------------------------ the units the card gives
def test_subject_units_come_from_the_card_and_the_number_naming_units_are_unchanged():
    cands, ctx, files = _cands()
    assert helpers_call.later_effect_cands(ctx, files) == []                          # no later clause names a number: today there is no unit
    got = {(c["later_clause"], tuple(c["offered"])) for c in cands}
    assert ("8", ("6.1", "6.2", "6.3")) in got
    assert all(c["earlier"] == L and c["later"] == A for c in cands)
    notices = [c for c in cands if c["later_clause"] == "9"][0]
    assert notices["offered"] == ["6.2"] and notices["rows"] == [3]


def test_a_unit_that_is_already_a_number_naming_unit_is_not_made_again():
    units = UNITS + [_u(A, "line 22", "10. Section 6.1 of the Lease is deleted.")]
    card = CARD + [{"row": 9, "title": "x", "standard": "", "clauses": [[L, "6.1"], [A, "10"]], "not_found": []}]
    cands, ctx, files = _cands(card, units)
    assert ("10" not in [c["later_clause"] for c in cands]) and len(helpers_call.later_effect_cands(ctx, files)) == 1


def test_two_papers_with_no_dates_make_no_unit_and_a_paper_that_does_not_tie_makes_none():
    undated = [dict(u, text=u["text"].replace("Dated 4 March 2022", "").replace("Dated 20 January 2025", "").replace(" dated 4 March 2022", "")) for u in UNITS]
    assert _cands(units=undated)[0] == []
    letter = [_u(C, "line 1", "A LETTER FROM THE LANDLORD"), _u(C, "line 2", "Dated 1 June 2025"), _u(C, "line 4", "5. The Reserve is $91,750.00.")]
    card = [{"row": 9, "title": "Reserve", "standard": "", "clauses": [[L, "6.1"], [C, "5"]], "not_found": []}]
    assert _cands(card, UNITS + letter)[0] == []                                       # its opening lines do not tie it to the lease


def test_a_finance_matter_with_one_paper_a_label_is_a_no_op():
    fin = [_u("t12.xlsx", "A1", "Rent roll"), _u("offering.pdf", "line 1", "OFFERING MEMORANDUM"), _u("offering.pdf", "line 2", "Dated 1 May 2026"),
           _u("offering.pdf", "line 4", "2.1 The loan is $4,000,000.00.")]
    card = [{"row": 1, "title": "Loan", "standard": "", "clauses": [["offering.pdf", "2.1"]], "not_found": []}]
    assert _cands(card, fin)[0] == []


def test_the_definition_hop_offers_the_clause_that_defines_a_term_both_write_when_the_document_writes_the_definition_at_a_line_start():
    units = [dict(u) for u in UNITS] + [_u(L, "line 6", "1.4 \"Reserve\" means the sum held as security for the Tenant's duties.")]
    card = [{"row": 9, "title": "Reserve return", "standard": "", "clauses": [[L, "6.3"], [A, "8"]], "not_found": []}]
    c = _cands(card, units)[0]
    assert c and c[0]["offered"] == ["6.3", "1.4"] and c[0]["defined"] == ["1.4"]
    # the reading of a definition is the document's own definition LINE (helpers_call._wh_defs); an inline '(the "Reserve")' is not one (not built wider)
    assert "reserve" not in _defs(_ctx())[L]
    c0 = _cands(card, UNITS)[0]
    assert c0[0]["offered"] == ["6.3"] and c0[0]["defined"] == []


# ------------------------------------------------------------------ the proof
def test_a_pick_is_kept_only_with_a_fact_of_writing_figures_of_one_unit_or_a_defined_term():
    r = _rec(["6.1", "6.2", "6.3"])
    assert r["names"] == ["6.1"] and r["proof"] == {"6.1": "unit dollar"} and r["picked"] == ["6.1", "6.2", "6.3"]
    assert r["picked_unproved"] == ["6.2", "6.3"] and r["effect"] == "sets" and r["found"] is True and r["by"] == "subject" and r["rows"] == [9]
    assert le.is_change(r) and le.subject_kept([r]) == [r]


def test_a_later_clause_with_a_different_unit_or_no_figure_is_not_paired():
    ctx = _ctx()
    d = _defs(ctx)[L]
    e61 = "6.1 Tenant has paid a reserve of $64,200.00 (the \"Reserve\")."
    assert le.proof(e61, "9. Notices are sent within fifteen (15) days.", "6.1", d) == ""
    assert le.proof(e61, "9. The parties confirm the arrangement.", "6.1", d) == ""
    assert le.proof("6.3 returns within thirty (30) days", "9. within fifteen (15) days.", "6.3", d) == "unit day"
    assert le.proof("6.2 within ten (10) Business Days", "9. within fifteen (15) days.", "6.2", d) == ""          # Business Days are not days
    assert le.proof("6.2 within ten (10) Business Days", "9. within twelve (12) Business Days.", "6.2", d) == "unit business"
    assert le.proof("rent of 3% a year", "9. a rise of 4 percent.", "x", d) == "unit percent"
    assert le.proof("dated 5 December 2026 and 12 square feet", "9. dated 9 December 2026.", "x", d) == ""             # a day of a date is no unit; a figure whose unit the reading does not know pairs nothing


def test_no_word_list_decides_the_unit_the_fills_own_figure_reading_does():
    assert not hasattr(limit_source, "STATED_UNITS") and not hasattr(limit_source, "units_stated")
    assert limit_source.figure_units("$5 and 30 days after notice and 4% and 10 Business Days") == {"dollar", "day", "percent", "business"}
    assert limit_source.figure_units("on 9 December 2026, the 15th of the month, 3.") == set()


def test_a_pick_not_on_the_offered_list_or_a_claim_without_found_words_makes_no_pair():
    assert _rec(["1.2"])["names"] == [] and _rec(["1.2"])["picked"] == []
    r = _rec(["6.1"], words="The Reserve is lowered to a sum nobody wrote")
    assert r["effect"] == "unclear" and r["claimed"] == "sets" and r["names"] == [] and not le.is_change(r)
    assert _rec(["6.1"], effect="reports")["names"] == []
    assert le.read_subject_answer({"items": []}, [_cands()[0][0]], {}, 1.0)[0]["error"] == "no answer for this item"


def test_a_failed_ask_leaves_every_unit_unclear_and_a_unit_is_asked_once():
    cands, ctx, _f = _cands()

    def boom(*a, **k):
        raise RuntimeError("down")
    new, cost = le.judge_subject(cands, [], _defs(ctx), boom)
    assert all(r["effect"] == "unclear" and r["error"] == "RuntimeError" for r in new) and cost["calls"] == 1 and len(new) == len(cands)
    new2, cost2 = le.judge_subject(cands, new, _defs(ctx), boom)
    assert new2 == [] and cost2["calls"] == 0


# ------------------------------------------------------------------ the text the brain reads
def test_the_subject_ask_states_facts_and_a_closed_list_and_the_old_ask_is_the_same_to_the_character():
    assert hashlib.sha256(le.ASK_HEAD.encode()).hexdigest() == "47133aa33bed9ad2d1339f8c7fddbfa2db5c77219bfce52c100ac24dfa412d92"
    assert hashlib.sha256(le.SYSTEM.encode()).hexdigest() == "c75d1955ce6498428a07bcf2bb0f9f7551b60ee50f09f570ff62b127132e88ab"
    assert hashlib.sha256(json.dumps(le.SCHEMA, sort_keys=True).encode()).hexdigest() == "55445bd390ae846244cc0fdcc09b91b050bf5ad02a842381b6e5f0abfdfdf748"
    cands = [c for c in _cands()[0] if c["later_clause"] == "8"]
    text = le.subject_ask_text(cands)
    assert text.startswith(le.SUBJECT_ASK_HEAD) and "ITEM 1\n" in text
    assert "EARLIER DOCUMENT: %s, dated 4 March 2022" % L in text and "LATER DOCUMENT: %s, dated 20 January 2025" % A in text
    assert "LATER CLAUSE 8: 8. Reserve. The Reserve is raised to $91,750.00" in text
    assert "EARLIER CLAUSE 6.1: 6.1 Tenant has paid" in text and "EARLIER CLAUSE 6.3: 6.3 Landlord returns" in text
    import re
    assert not re.search(r"\bnot\b|n't\b|\bnever\b|\bshe\b|\bher\b|\bhe\b|\bhis\b", le.SUBJECT_ASK_HEAD, re.I)
    assert "keep" not in text.lower() and "governs" not in text.lower()                 # a line of facts: never which answer to keep


def test_the_brackets_state_facts_only():
    ch = {"later": A, "clause": "8", "date": (2025, 1, 20), "subject": True}
    dates = {L: (2022, 3, 4)}
    assert ifs.note_later("6.1", L, ch, dates) == ("[clause 8 of a later document, dated 20 January 2025; it speaks to the same checklist row as clause 6.1 of "
                                                   "%s, dated 4 March 2022]" % L)
    assert ifs.note_earlier("6.1", [ch], dates) == "[the same checklist row lists clause 8 of %s, a later document, dated 20 January 2025]" % A
    plain = {"later": A, "clause": "5", "date": (2025, 1, 20)}
    assert ifs.note_later("3.3", L, plain, dates).startswith("[names clause 3.3 of ")                    # the old brackets are the old words
    assert ifs.note_earlier("3.3", [plain], dates) == "[named by clause 5 of %s, dated 20 January 2025, a later document]" % A


# ------------------------------------------------------------------ 0 and report change nothing the readers see
def _scope_all():
    return le.scope(le.judged_map([_kept()]))


def test_at_0_and_at_report_changers_and_records_equal_the_base(monkeypatch):
    ctx = _ctx()
    base = ifs.changers(*ctx, L, "6.1", [A, L])
    for v in ("0", "report"):
        monkeypatch.setenv(SP, v)
        with _scope_all():
            assert ifs.changers(*ctx, L, "6.1", [A, L]) == base == []
        rec = {"later_effect": [{"earlier": L, "later": A, "later_clause": "5", "names": ["3.3"], "effect": "sets", "found": True}], "later_effect_subject": [_kept()]}
        assert le.records(rec) is rec["later_effect"]                                    # the SAME list the record holds
    monkeypatch.setenv(SP, "1")
    with _scope_all():
        got = ifs.changers(*ctx, L, "6.1", [A, L])
    assert [(c["later"], c["clause"], c.get("subject")) for c in got] == [(A, "8", True)]
    with _scope_all():
        assert ifs.changers(*ctx, L, "6.2", [A, L]) == [] and ifs.changers(*ctx, L, "6.1", [A, L], raw=True) == []     # only the picked clause; the raw list is the number-naming reading's


def test_at_1_the_block_shows_the_later_clause_first_with_a_bracket_and_the_earlier_one_with_its_bracket(monkeypatch):
    monkeypatch.setenv(SP, "1")
    rows = [{"title": "Reserve return", "printed": ["Reserve return", "Landlord returns the Reserve"]}]
    facts = [(L, {"fact": "Reserve return note: $64,200.00 under clause 6.1", "clause": "6.1", "figure": "$64,200.00"})]
    judged = le.judged_map(le.records({"later_effect": [], "later_effect_subject": [_kept()]}))
    res = helpers_call.clause_whole(rows, UNITS, facts, [A, L], in_force=True, judge=lambda cands: judged)
    blocks = res["rows"][0]["blocks"]
    assert [(b["file"][:2], b["label"], b["kind"]) for b in blocks][:2] == [("03", "8", "changer"), ("02", "6.1", "clause")]
    assert blocks[0]["note"] == ("[clause 8 of a later document, dated 20 January 2025; it speaks to the same checklist row as clause 6.1 of %s, dated 4 March 2022]" % L)
    assert blocks[1]["note"] == "[the same checklist row lists clause 8 of %s, a later document, dated 20 January 2025]" % A
    monkeypatch.setenv(SP, "report")
    base = helpers_call.clause_whole(rows, UNITS, facts, [A, L], in_force=True, judge=lambda cands: judged)
    assert [(b["file"][:2], b["label"]) for b in base["rows"][0]["blocks"]][0] == ("02", "6.1") and "note" not in base["rows"][0]["blocks"][0]


# ------------------------------------------------------------------ the figure check, the quotation hold, the limit rules
def _review(later_effect, fields):
    return {"fields": [{"name": n, "value": v} for n, v in fields], "calcs": [], "reads": [], "later_effect": later_effect}


FIELDS = [("note_9", "The reserve is $64,200.00 under clause 6.1"), ("finding_9", "Returned within 30 days, which meets the standard")]


def test_the_figure_check_names_the_old_reserve_at_1_only_and_not_the_period_of_a_clause_nothing_paired(monkeypatch):
    rec = {"later_effect": [], "later_effect_subject": [_kept(["6.1", "6.2", "6.3"])]}
    monkeypatch.setenv(SP, "report")
    assert rfig.figure_in_force(_review(le.records(rec), FIELDS), UNITS) == []
    monkeypatch.setenv(SP, "1")
    hits = rfig.figure_in_force(_review(le.records(rec), FIELDS), UNITS)
    assert [(h["field"], h["figure"]) for h in hits] == [("note_9", "$64,200.00")] and hits[0]["later"] == "%s, clause 8" % A
    beside = [("note_9", "The reserve was $64,200.00 under clause 6.1; raised to $91,750.00")]
    assert rfig.figure_in_force(_review(le.records(rec), beside), UNITS) == []           # the row gives the later figure beside it
    with le.force_subject():                                                             # the would-reading at report
        monkeypatch.setenv(SP, "report")
        assert [h["field"] for h in rfig.figure_in_force(_review(le.records(rec, force=True), FIELDS), UNITS)] == ["note_9"]


def test_a_stored_record_that_holds_subject_pairs_is_not_read_for_them_when_the_switch_is_off(monkeypatch):
    stored = _review(le.plain([]) + [_kept()], FIELDS)
    monkeypatch.setenv(SP, "0")
    assert rfig.figure_in_force(stored, UNITS) == []
    monkeypatch.setenv(SP, "1")
    assert [h["field"] for h in rfig.figure_in_force(stored, UNITS)] == ["note_9"]


def test_the_quotation_hold_names_a_row_that_quotes_only_the_old_clause_at_1(monkeypatch):
    ctx = _ctx()
    spans, dates, heads = ctx
    proofs = [(L, "6.1")]
    monkeypatch.setenv(SP, "1")
    with _scope_all():
        got = review_call.in_force_hit(proofs, dates, spans, heads)
        assert got and got["later"] == A and got["later_clause"] == "8" and got["how"] == "subject"
        runs = [[review_call.quote_toks("has paid a reserve of 64,200.00 as security")]]
        got2 = review_call.in_force_hit(proofs, dates, spans, heads, runs)
        assert got2 and got2["later_clause"] == "8" and got2["how"] == "subject"
        assert review_call.in_force_hit([(L, "6.3")], dates, spans, heads) is None       # a clause the later one does not change is not named
    monkeypatch.setenv(SP, "report")
    with _scope_all():
        assert review_call.in_force_hit(proofs, dates, spans, heads) is None
    monkeypatch.setenv(SP, "1")
    with le.scope(le.judged_map([])):
        assert review_call.in_force_hit(proofs, dates, spans, heads) is None


def test_the_limit_rules_read_the_merged_records(monkeypatch):
    ctx = {"spans": _ctx()[0], "dates": _ctx()[1], "on": True}
    recs = [_kept()]
    st, detail = limit_source.standing(L, "6.1", {"value_unit": "dollars"}, recs, ctx)
    assert st == "displaced_by" and detail[:2] == [A, "8"] and detail[2] == ["$91,750.00"]
    assert limit_source.standing(L, "6.3", {"value_unit": "days"}, recs, ctx)[0] == "in_force"
    monkeypatch.setenv(SP, "report")
    rec = {"later_effect": [], "later_effect_subject": recs}
    assert le.records(rec) == []
    monkeypatch.setenv(SP, "1")
    assert le.records(rec) == [r for r in recs]


# ------------------------------------------------------------------ the job's run
@pytest.fixture
def job(monkeypatch):
    calls = []

    def fake_ask(sysm, usr, *, label, max_tokens=2500, response_format=None):
        calls.append((label, usr))
        return {"items": [{"n": i + 1, "effect": "sets", "words": "The Reserve is raised to $91,750.00" if "raised to $91,750.00" in blk else "", "changes": ["6.1", "6.3"]}
                          for i, blk in enumerate(usr.split("\nITEM ")[1:])]}
    from crissa_bridge import local_docs
    monkeypatch.setattr(job_chain, "_ask", fake_ask)
    monkeypatch.setattr(job_chain, "_job_docs", lambda args: ["a", "b"])
    monkeypatch.setattr(job_chain, "quote_job", lambda args, env=None: True)
    monkeypatch.setattr(local_docs, "resolve_readable_file", lambda doc, roots=None, read_outputs=False: (Path("/x/" + doc), None))
    monkeypatch.setattr(review_call, "units_of", lambda path, opts: [u for u in UNITS if u["file"] == (L if str(path).endswith("a") else A)])
    d = {"docs": [{"file": L}, {"file": A}], "row_card": [dict(r) for r in CARD]}
    return d, calls


def test_the_run_asks_nothing_at_0_or_without_a_card_and_keeps_records_at_report(monkeypatch, job):
    d, calls = job
    monkeypatch.setenv(SP, "0")
    assert job_chain._subject_pairs_run(d, {}, "t.xlsx", [], []) is False and calls == [] and "later_effect_subject" not in d
    monkeypatch.setenv(SP, "report")
    assert job_chain._subject_pairs_run({"docs": d["docs"]}, {}, "t.xlsx", [], []) is False and calls == []          # no card: nothing
    assert job_chain._subject_pairs_run(d, {}, "t.xlsx", [], []) is True
    assert len(calls) == 1 and calls[0][0] == "later-effect-subject"
    kept = [r for r in d["later_effect_subject"] if r["names"]]
    assert [(r["later_clause"], r["names"]) for r in kept] == [("8", ["6.1"])]                                       # 6.3 was picked and refused by the proof
    assert d["subject_pairs_would"] == [{"earlier": L, "later": A, "later_clause": "8", "names": ["6.1"], "proof": {"6.1": "unit dollar"}, "rows": [9]}]
    assert d["later_effect_subject_cost"]["calls"] == 1 and d["later_effect_subject_cost"]["pairs"] == len(d["later_effect_subject"])
    assert job_chain._subject_pairs_run(d, {}, "t.xlsx", [], []) is True and len(calls) == 1                           # asked once per chain


def test_the_judge_of_the_clause_whole_ask_is_unchanged_at_report_and_merged_at_1(monkeypatch, job):
    d, _calls = job
    monkeypatch.setenv(SP, "report")
    job_chain._subject_pairs_run(d, {}, "t.xlsx", [], [])
    base = {"earlier": L, "later": A, "later_clause": "5", "names": ["3.3"], "effect": "sets", "words": "x", "found": True}
    d["later_effect"] = [base]
    assert list(le.judged_map(le.records(d))) == [le.key_of(L, A, "5")]
    monkeypatch.setenv(SP, "1")
    assert set(le.judged_map(le.records(d))) == {le.key_of(L, A, "5"), le.key_of(L, A, "8")}
    assert le.records({"later_effect": None, "later_effect_subject": None}) is None


def test_a_finance_job_makes_no_ask(monkeypatch, job):
    d, calls = job
    d["row_card"] = [{"row": 1, "title": "Loan", "standard": "", "clauses": [[L, "6.3"]], "not_found": []}]
    monkeypatch.setenv(SP, "report")
    assert job_chain._subject_pairs_run(d, {}, "t.xlsx", [], []) is True and calls == [] and d["later_effect_subject"] == []


# ------------------------------------------------------------------ MEND 1: the pair acts at 1
def test_the_figure_hit_made_by_a_subject_pair_says_so_and_a_number_pair_hit_is_unchanged(monkeypatch):
    monkeypatch.setenv(SP, "1")
    hits = rfig.figure_in_force(_review([_kept()], FIELDS), UNITS)
    h = hits[0]
    assert (h["by"], h["earlier_file"], h["earlier_clause"], h["later_file"], h["later_clause"]) == ("subject", L, "6.1", A, "8")
    numbered = {"earlier": L, "later": A, "later_clause": "8", "names": ["6.1"], "effect": "sets", "words": "x", "found": True}
    assert "by" not in rfig.figure_in_force(_review([numbered], FIELDS), UNITS)[0]


def test_the_hold_lines_name_both_provisions_with_papers_and_dates_and_give_no_figure_as_the_answer():
    h = {"field": "note_9", "figure": "$64,200.00", "earlier_file": L, "earlier_clause": "6.1", "later_file": A, "later_clause": "8"}
    dd = {L: "4 March 2022", A: "20 January 2025"}
    assert rfig.figure_subject_hold_line(h, dd) == ("FIGURE NOT IN FORCE: note_9 gives $64,200.00, which stands only in clause 6.1 of %s, dated 4 March 2022; clause 8 of %s, "
                                                    "dated 20 January 2025, a later paper, is listed on the same checklist row and the cell does not give its figure" % (L, A))
    fix = rfig.figure_subject_fix_line(h, dd)
    assert fix == ("note_9: $64,200.00 stands only in clause 6.1 of %s, dated 4 March 2022, and clause 8 of %s, dated 20 January 2025, a later paper, is listed on the same "
                   "checklist row: read that clause and give the figure that governs today (or say in plain words that the earlier figure still governs)" % (L, A))
    assert "91,750" not in fix and "replace" not in fix


def test_the_review_holds_a_cell_on_the_earlier_figure_at_1_and_only_at_1(tmp_path, monkeypatch):
    import inspect
    src = inspect.getsource(review_call)
    assert 'figure_subject_hold_line' in src and '_le().subject_mode() == "1" and figure_in_force_would' in src
    # the hold road itself, end to end on a record: build the pieces the review passes it
    monkeypatch.setenv(SP, "1")
    hits = rfig.figure_in_force(_review(le.records({"later_effect": [], "later_effect_subject": [_kept()]}), FIELDS), UNITS)
    assert [h["field"] for h in hits if h.get("by") == "subject"] == ["note_9"]
    monkeypatch.setenv(SP, "0")
    assert rfig.figure_in_force(_review(le.records({"later_effect": [], "later_effect_subject": [_kept()]}), FIELDS), UNITS) == []


# ------------------------------------------------------------------ MEND 1: one switch makes the card it needs
def test_at_1_with_the_card_off_the_card_is_made_under_its_own_keys_and_the_cost_is_kept(monkeypatch, job):
    d, calls = job
    monkeypatch.setenv(SP, "1")
    monkeypatch.setenv("CRISSA_FILL_ROW_CARD", "0")
    d.pop("row_card")
    monkeypatch.setattr(job_chain, "is_compare", lambda a: False)
    from crissa_bridge import review_call as rc_, row_card
    monkeypatch.setattr(rc_, "template_rows", lambda t, f, r: [{"title": "Reserve return", "printed": ["Reserve return", "Returned within 30 days"], "fields": []}])
    monkeypatch.setattr(job_chain, "ordered_docs", lambda dd: dd["docs"])
    real = job_chain._ask

    def ask(sysm, usr, *, label, max_tokens=2500, response_format=None):
        if label == "row-card":
            calls.append((label, usr))
            return {"items": [{"n": 1, "clauses": [{"doc": L, "clause": "6.1"}, {"doc": A, "clause": "8"}]}]}
        return real(sysm, usr, label=label, max_tokens=max_tokens, response_format=response_format)
    monkeypatch.setattr(job_chain, "_ask", ask)
    job_chain._row_card_run(d, {}, "t.xlsx", [], [], own=True)
    assert "row_card" not in d and d["row_card_subject"] and d["row_card_subject_cost"]["calls"] == 1 and d["row_card_subject_cost"]["chars"] > 1000
    assert [c[0] for c in calls] == ["row-card"]
    assert job_chain._subject_pairs_run(d, {}, "t.xlsx", [], []) is True
    assert [c[0] for c in calls] == ["row-card", "later-effect-subject"] and any(r["names"] == ["6.1"] for r in d["later_effect_subject"])
    assert "row_card" not in d                                                  # no other reader of the card sees it
    job_chain._row_card_run(d, {}, "t.xlsx", [], [], own=True)                  # a chain asks the card once
    assert len(calls) == 2
    monkeypatch.setenv("CRISSA_FILL_ROW_CARD", "report")
    d2 = {"docs": d["docs"]}
    job_chain._row_card_run(d2, {}, "t.xlsx", [], [], own=True)
    assert "row_card_subject" not in d2                                         # the card switch at report makes the normal card; no second one


def test_a_finance_job_pays_no_call_at_1_and_a_checklist_form_does(monkeypatch, job):
    d, calls = job
    monkeypatch.setenv(SP, "1")
    monkeypatch.setenv("CRISSA_FILL_ROW_CARD", "0")
    monkeypatch.setattr(job_chain, "is_compare", lambda a: False)
    from crissa_bridge import review_call as rc_
    monkeypatch.setattr(rc_, "template_rows", lambda t, f, r: [{"title": "Reserve return", "printed": ["Reserve return", "x"], "fields": []}])
    monkeypatch.setattr(job_chain, "ordered_docs", lambda dd: dd["docs"])

    def run(sp):
        calls.clear()
        monkeypatch.setenv(SP, sp)
        dd = {"docs": d["docs"]}
        job_chain._subject_card_run(dd, {}, "t.xlsx", [], [])
        job_chain._subject_pairs_run(dd, {}, "t.xlsx", [], [])
        return len(calls), sorted(k for k in dd if "subject" in k or k.startswith("row_card"))
    monkeypatch.setattr(job_chain, "quote_job", lambda args, env=None: False)          # a finance job: no printed table cells
    assert run("0") == run("1") == (0, [])                                              # the same number of brain calls and the same keys at 0 and at 1
    monkeypatch.setattr(job_chain, "quote_job", lambda args, env=None: True)
    monkeypatch.setattr(job_chain, "_ask", lambda *a, label, **k: calls.append((label, "")) or {"items": []})
    assert run("1")[0] == 1 and calls[0][0] == "row-card"                              # a checklist form makes the card (no unit, so no subject ask)
