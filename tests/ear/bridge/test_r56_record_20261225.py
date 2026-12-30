"""12-25 (build 31 wave 11, S31 part 1: the record gap the r56 read found). Invented text only; no brain, no port, no rehearsal folder read.
The review record kept only rows / proved / other_document of the quotation proof, so a row proved through a later clause the block paired
(S27, CRISSA_FILL_IN_FORCE_SHOWN) could only be inferred; and the job record did not keep the size of the block shown to the fix round nor how many
later clauses the cap left out. DATA ONLY: nothing a person or the brain reads changes (lists, flags, stamps, asks are the same, to the character)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_fix_sources_20261224 as FS  # noqa: E402
import test_in_force_round2_20261225 as R2  # noqa: E402
import test_in_force_shown_20261225 as IFS  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, local_docs, review_call  # noqa: E402


@pytest.fixture(autouse=True)
def _later_effect_report(monkeypatch):
    """S42: these tests are of the in-force switch alone. CRISSA_FILL_LATER_EFFECT now ships 1 (an unjudged pair does not stand); they mean 'report'."""
    monkeypatch.setenv("CRISSA_FILL_LATER_EFFECT", "report")


# ------------------------------------------------------------------ the review record
def test_on_a_row_proved_through_the_paired_later_clause_the_record_names_the_row_and_the_pair(home, monkeypatch):
    res, _rec = R2._res(home, monkeypatch, "1", FS.NEW_QUOTE)
    seen = res["quote_seen"]
    assert seen["paired_proved"] == [{"field": "finding_3", "clause": "3.1", "file": "amend.docx", "later_clause": "1"}]
    stored = review_call._quote_seen_record(seen)
    assert stored["paired_proved"] == seen["paired_proved"] and stored["rows"] == seen["rows"] and stored["proved"] == seen["proved"]


def test_off_or_when_no_row_is_proved_through_a_pair_the_record_is_the_record_of_before(home, monkeypatch):
    res0, _r = R2._res(home, monkeypatch, "0", FS.OLD_ONLY)
    assert "paired_proved" not in res0["quote_seen"]
    assert set(review_call._quote_seen_record(res0["quote_seen"])) == {"rows", "proved", "other_document"}
    res1, _r = R2._res(home, monkeypatch, "1", FS.OLD_ONLY)               # the replaced clause's own words: proved at the cited clause, not through the pair
    assert "paired_proved" not in res1["quote_seen"]
    assert set(review_call._quote_seen_record(res1["quote_seen"])) == {"rows", "proved", "other_document"}


def test_the_list_flags_and_fixes_are_the_same_with_the_record_kept(home, monkeypatch):
    on, _r = R2._res(home, monkeypatch, "1", FS.NEW_QUOTE)
    assert on["flags"] == []
    miss, _r = R2._res(home, monkeypatch, "1", R2.NO_WORDS)
    assert [w["kind"] for w in R2._f3(miss)] == ["NO QUOTE"]
    line = next(x for x in miss["fixes"] if x.startswith("finding_3:"))
    assert "clause 3.1" in line and "clause 1 of amend.docx" in line and "a later document" in line
    assert "paired_proved" not in miss["quote_seen"]                       # held: no proof through the pair, nothing recorded


# ------------------------------------------------------------------ the job record
FILES = {"02_office_lease.docx": IFS.LEASE, "03_first_amendment.docx": IFS.AMEND, "07_checklist.xlsx": IFS.CHECK}


def _job(monkeypatch, shown, cap=None, show=True):
    monkeypatch.setenv(IFS.SW, shown)
    monkeypatch.setattr(local_docs, "resolve_readable_file", lambda doc, roots=None, read_outputs=False: (Path(doc), ""))
    monkeypatch.setattr(review_call, "units_of", lambda path, ev=None: FILES.get(Path(path).name, []))
    monkeypatch.setattr(review_call, "template_rows", lambda template, fields, roots=None: [dict(r, fields=[(("Issue list", "E"), "f")]) for r in IFS.ROWS])
    if cap is not None:
        orig = helpers_call.clause_whole
        monkeypatch.setattr(helpers_call, "clause_whole", lambda *a, **k: orig(*a, **dict(k, ask_chars=cap)))
    d = {"docs": [{"file": n, "facts": []} for n in ("02_office_lease.docx", "03_first_amendment.docx", "07_checklist.xlsx")]}
    args = {"jobs": [{"document": n} for n in FILES]}
    text, _shown = job_chain.clause_whole_for_job(d, args, "t.xlsx", None, ["f"], show, only_fields=["f"])
    return d, text


def test_the_block_record_keeps_the_pairs_the_size_and_the_later_clauses_left_out(monkeypatch):
    d, text = _job(monkeypatch, "1")
    rec = d["clause_whole_rows"]
    assert text and rec["block_chars"] == len(text) and rec["later_left_out"] == 0
    assert [(r["title"], r["later_first"]) for r in rec["rows"] if r["later_first"]] == [
        ("Notices", [("03_first_amendment.docx", "10")]), ("Renewal option", [("03_first_amendment.docx", "5")])]


def test_the_record_counts_the_later_clauses_the_cap_left_out(monkeypatch):
    d, text = _job(monkeypatch, "1", cap=300)
    rec = d["clause_whole_rows"]
    assert "later clause" in text and rec["later_left_out"] >= 1 and rec["block_chars"] == len(text)
    assert text.count("later clause") == 1
    said = int(text.split("[")[-1].split(" later clause")[0])
    assert said == rec["later_left_out"]                                       # the number the ask says is the number the record keeps


def test_the_ask_text_is_the_same_with_the_record_kept(monkeypatch):
    d, text = _job(monkeypatch, "1")
    again = job_chain._whole_text(d, helpers_call.clause_whole(IFS.ROWS, IFS.LEASE + IFS.AMEND + IFS.CHECK, [], list(FILES)[::-1] if job_chain.doc_labels_mode() == "1" else list(FILES), in_force=True))
    assert text == again and text.startswith(job_chain.WHOLE_HEAD)           # the ask is the block of the same pieces, to the character
    d0, text0 = _job(monkeypatch, "0")
    assert "[names clause" not in text0 and "later clause" not in text0
    assert d0["clause_whole_rows"]["later_left_out"] == 0 and d0["clause_whole_rows"]["block_chars"] == len(text0)
    d1, off = _job(monkeypatch, "1", show=False)
    assert off == "" and d1["clause_whole_rows"]["block_chars"] == 0


# ================================================================== part 2: a true quotation that holds a quoted term (r56B2-lease-3, finding_7)
RUN = "CRISSA_REVIEW_QUOTE_RUN"
LEASE_Q = ["COMMERCIAL LEASE AGREEMENT", "Dated 1 March 2024",
           "3. Term and Renewal",
           '3.1 "Initial Term" means three (3) years from the Go-Live Date.',
           "4. Rent", "4.1 Base rent is thirty-seven dollars per square foot a year, payable monthly in advance."]
# the stored cell's shape: the clause line opens with its own quoted term, the writer's closing mark is the odd one, a second true quotation follows
TRUE_CELL = ('3.1 "Initial Term" means three (3) years from the Go-Live Date." The First Amendment changes it. Section 4.1 '
             '"Base rent is thirty-seven dollars per square foot a year, payable monthly in advance." The SUM gives 3 years.')
ONE_WORD = TRUE_CELL.replace("three (3) years", "four (4) years", 1)                    # the same marks, one word of the clause changed
SECOND_FAKE = TRUE_CELL.replace("payable monthly in advance.", "payable weekly in advance.", 1)


def _hits(home, monkeypatch, cell, on="1", clause="3.1"):
    FS._clean(monkeypatch)
    monkeypatch.setenv(RUN, on)
    monkeypatch.setattr(FS, "LEASE_TXT", LEASE_Q)
    rec, _draft = FS._lease_record(home, cell, clause=clause, amend=False)
    units, _n = review_call.source_units(rec["reads"], [home / "documents", home], template_path=rec["template_path"])
    seen: dict = {}
    return [(h["kind"], h["field"]) for h in review_call.quote_proof(rec, units, [home / "documents", home], seen=seen)], seen


def test_the_stored_shape_the_true_clause_line_with_its_quoted_term_is_a_true_quotation_with_the_stretch_reading_on(home, monkeypatch):
    hits, _seen = _hits(home, monkeypatch, TRUE_CELL, "1")
    assert [h for h in hits if h[1] == "finding_3"] == []


def test_with_the_switch_off_the_same_cell_is_held_misquote_as_before(home, monkeypatch):
    hits, _seen = _hits(home, monkeypatch, TRUE_CELL, "0")
    assert [h for h in hits if h[1] == "finding_3"] == [("MISQUOTE", "finding_3")]


def test_the_same_marks_with_one_word_of_the_clause_changed_stay_held(home, monkeypatch):
    hits, _seen = _hits(home, monkeypatch, ONE_WORD, "1")
    assert [h for h in hits if h[1] == "finding_3"] == [("MISQUOTE", "finding_3")]


def test_a_second_quotation_that_is_not_the_clauses_words_stays_held_after_the_reread(home, monkeypatch):
    hits, _seen = _hits(home, monkeypatch, SECOND_FAKE, "1")
    assert [h for h in hits if h[1] == "finding_3"] == [("MISQUOTE", "finding_3")]


def test_a_made_up_quotation_after_a_true_one_with_an_odd_mark_left_is_not_hidden(home, monkeypatch):
    cell = '3.1 "Initial Term" means three (3) years from the Go-Live Date. "the tenant may leave at will whenever it likes" Section 4.1 reads.'
    hits, _seen = _hits(home, monkeypatch, cell, "1")
    assert ("MISQUOTE", "finding_3") in hits or ("QUOTE NOT AT THE CITED CLAUSE", "finding_3") in hits


def test_the_reading_of_a_line_that_needs_no_reread_is_the_reading_of_before():
    for v in ('Clause 4.1: "Base rent is thirty-seven dollars" and "payable monthly in advance".',
              'No marks here', 'One "lone mark here', '"A" "B" "C"',
              'Clause 3.1 "Initial Term" means three (3) years.\nLine two "payable monthly in advance".'):
        assert review_call.reread_runs(v, lambda _p: True) == review_call.quoted_runs(v)
        assert review_call.reread_runs(v, lambda _p: False) == review_call.quoted_runs(v)


def test_the_reread_gives_the_stretch_and_the_pair_left_and_uses_only_stretches_the_document_has():
    v = TRUE_CELL
    found = lambda ps: all(any(review_call._run_at(p, review_call.quote_toks(t)) >= 0 for t in LEASE_Q) for p in ps)       # noqa: E731
    got = review_call.reread_runs(v, found)
    assert got[0] == 'Initial Term" means three (3) years from the Go-Live Date.'
    assert got[1].startswith("Base rent is thirty-seven dollars") and len(got) == 2
    assert review_call.reread_runs(ONE_WORD, found) == review_call.quoted_runs(ONE_WORD)         # the stretch is not the clause's: no reread


def test_the_proof_counts_are_the_counts_of_a_true_quotation_found_once(home, monkeypatch):
    _hits_on, seen_on = _hits(home, monkeypatch, TRUE_CELL, "1")
    _hits_off, seen_off = _hits(home, monkeypatch, TRUE_CELL, "0")
    assert seen_on["proved"] == seen_off["proved"] + 1          # off: only the second quotation is proved (the first pair was the writer's own words)
