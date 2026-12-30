"""12-24 (build 31, the bar for a legal file: every finding carries its clause and the shortest decisive EXACT quote). Invented text
only; no brain, no outside call. The fault: 0 of 2,674 stored issue-list rows quote the contract. A reader's verified quote was
dropped by code before the fill; the fill wrote a finding in its own words or 'Not stated'; the checker traced numbers only.

1. THE READER (CRISSA_FILL_QUOTE, code default 0, ships 1; only for a job whose template is a checklist-shaped form): a fact keeps the
   document's own words for its quote and the clause it stands under; a fact with no figure that only names a field is kept with its
   quoted words as its statement; the cited places' own text is carried for the fill.
2. THE FILL: the documents' own words go to the fill's ask and its instruction asks for clause + exact quote + meaning.
3. THE CHECKER (CRISSA_REVIEW_QUOTE_PROOF, report | 1 | 0): every run between double quotation marks is looked up word for word AT
   the clause the row cites; a row that quotes nothing of its clause is named.
4. A REDLINE (CRISSA_JOB_READ_AS): a Word file with tracked changes is read as accepted and the filled file says so on its face."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc, _run, EVENTS  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, job_queue, review_call, template_fill  # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
Q11 = "The Client will defend, indemnify and hold harmless the Vendor"
Q12 = "will not exceed the Fees paid by the Client in the three (3) months immediately preceding the event"
L11 = next(ln for ln in NS.MSA if ln.startswith("11.1 "))
L12 = next(ln for ln in NS.MSA if ln.startswith("12.1 "))

# the five rows written to the bar: the clause number, the exact words between quotation marks, what they mean
BAR = {
    "clause_3": "Clause 12.1",
    "finding_3": "Does not meet. Clause 12.1: the Vendor's liability \"will not exceed the Fees paid by the Client in the three (3) months "
                 "immediately preceding the event giving rise to the claim\"; the firm asks for twelve months.",
    "clause_4": "Clause 11.1",
    "finding_4": "Does not meet. Clause 11.1: the Client indemnifies the Vendor \"whether or not caused by the Client\", so the indemnity "
                 "is not mutual.",
    "clause_6": "Clause 6.2; Schedule B, B.2",
    "finding_6": "Does not meet. Clause 6.2: \"payable within thirty (30) days of the invoice date\". Schedule B, B.2: \"payable within "
                 "forty-five (45) days of the invoice date\". The two terms conflict.",
    "clause_7": "Clause 9",
    "finding_7": "Not stated: no clause requires notice of a data breach. Clause 9 was searched; clause 9.1 covers \"administrative, "
                 "technical and physical safeguards for Client Data\" and nothing on notice.",
    "clause_8": "Clauses 7.1 and 7.4",
    "finding_8": "Meets. Clause 7.4: \u201cThis clause continues for five (5) years after this Agreement ends.\u201d The firm asks for 3 years.",
}


def _bar(**over) -> list:
    f = {k: {"value": v} for k, v in BAR.items()}
    for n in (3, 4, 6, 7, 8):
        f["note_%d" % n] = dict(NS.BLANK, value="")
    for k, v in over.items():
        f[k] = v if isinstance(v, dict) else {"value": v}
    return [dict({"name": k}, **v) for k, v in sorted(f.items())]


def _kinds(res: dict) -> list:
    return sorted((w["kind"], w["field"]) for w in res.get("why") or [] if w.get("kind") in review_call.QUOTE_KINDS)


# ------------------------------------------------------------------ 3. the checker
def test_word_for_word_means_every_word_in_a_row_and_the_documents_own_slice_comes_back():
    text = "11.1 The Client will defend, indemnify and hold harmless the Vendor, whether or not caused by the Client."
    assert review_call.exact_run("the client WILL defend indemnify", text) == "The Client will defend, indemnify"
    assert review_call.exact_run("The Client will indemnify", text) == ""                 # a word skipped: not a quotation
    assert review_call.exact_run("whether or not caused by the Vendor", text) == ""       # a word changed
    assert review_call.exact_run("", text) == ""
    assert helpers_call.quote_in("The Client will indemnify", text) is True               # the reader's old test let the skip through


def test_quotation_marks_straight_and_curly_and_a_run_of_one_line():
    v = 'Clause 3.1: "an initial term" and \u201cthree (3) years\u201d; a lone " mark'
    assert review_call.quoted_runs(v) == ["an initial term", "three (3) years"]
    # a quotation that holds the contract's own quotation marks falls into runs that are each the contract's words
    text = '3.1 This Agreement continues for an initial term of three (3) years (the "Initial Term"), unless ended earlier.'
    runs = review_call.quoted_runs('Clause 3.1: "an initial term of three (3) years (the "Initial Term"), unless ended earlier".')
    assert runs == ["an initial term of three (3) years (the", "), unless ended earlier"]
    assert all(review_call.exact_run(r, text) for r in runs)


def test_each_clause_has_its_own_words_and_a_line_knows_its_clause(home):
    d = NS._law(home)
    units = review_call.units_of(d / "msa.docx", {})
    spans = {s["label"]: s["text"] for s in review_call.clause_spans(units)["msa.docx"]}
    assert spans["11.1"] == L11 and spans["b.2"].startswith("B.2 Payment") and spans["9"] == "9. Data Protection and Security"
    at = review_call.clause_of_places(units)
    assert at[("msa.docx", NS._place(d, "11.1 "))] == "11.1" and at[("msa.docx", NS._place(d, "SCHEDULE B"))] == "12.1"


def test_report_is_the_shipped_mode_it_names_the_rows_and_holds_nothing(home, monkeypatch):
    """The stored run's shape (no quotation anywhere): every row of the clause table is named, the file is stamped as before."""
    monkeypatch.delenv("CRISSA_REVIEW_QUOTE_PROOF", raising=False)
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    assert review_call.quote_mode() == "report"
    rec, draft = NS._record(home)
    res = NS._check(home, rec, draft)
    assert res["flags"] == [] and res["quote_would"] == ["finding_3", "finding_4", "finding_6", "finding_7", "finding_8"]
    assert {r["kind"] for r in res["quote_reasons"]} == {"NO QUOTE"}
    review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
    out = review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
    assert out.startswith("REVIEW PASSED"), out
    saved = json.loads(review_call.record_path(draft).read_text())
    assert saved["quote_would"] == res["quote_would"] and saved["quote_seen"]["rows"] == 5 and saved["quote_seen"]["proved"] == 0
    assert all(set(r) == {"field", "kind", "clause", "file", "place"} for r in saved["quote_reasons"])     # no words of a document in the record


def test_off_makes_no_check(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "0")
    res = NS._check(home, *NS._record(home))
    assert res["quote_would"] == [] and res["quote_seen"] == {}


def test_armed_a_table_written_to_the_bar_is_clean(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    res = NS._check(home, *NS._record(home, _bar()))
    assert res["flags"] == [], res["flags"]
    assert res["quote_seen"]["rows"] == 5 and res["quote_seen"]["proved"] == 6
    assert any(n.startswith("quotations: 5 row(s)") for n in res["notes"])


def test_armed_a_row_with_no_quotation_holds_the_file_and_the_fix_names_the_clause(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    own = "The draft MSA at Clause 11.1 makes the Client indemnify the Vendor whatever the cause, which is one-sided."
    res = NS._check(home, *NS._record(home, _bar(finding_4=own)))
    assert _kinds(res) == [("NO QUOTE", "finding_4")], res["flags"]
    assert "clause 11.1" in res["flags"][0] and "Indemnity" in res["flags"][0]
    assert "msa.docx" in res["fixes"][0] and "letter for letter" in res["fixes"][0]
    rows = {r["field"]: r for r in res["rows"]}
    assert rows["finding_4"]["status"] == "NO QUOTE" and rows["finding_3"]["status"] != "NO QUOTE"


def test_armed_a_bare_not_stated_must_show_what_was_searched(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    res = NS._check(home, *NS._record(home, _bar(finding_7=dict(NS.NS, value="Not stated"))))
    assert _kinds(res) == [("NO QUOTE", "finding_7")]
    assert "reads Not stated and quotes nothing of what was searched" in res["flags"][0]
    assert "clause 9" in res["fixes"][0]


def test_armed_a_misquote_is_wrong_and_the_flag_shows_what_the_clause_reads(home, monkeypatch):
    """The drift of four stored lists: 'preceding the claim' for 'preceding the event giving rise to the claim'."""
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    bad = BAR["finding_3"].replace("preceding the event giving rise to the claim", "preceding the claim")
    res = NS._check(home, *NS._record(home, _bar(finding_3=bad)))
    assert _kinds(res) == [("MISQUOTE", "finding_3")], res["flags"]
    assert "no document read has those words in a row" in res["flags"][0]
    assert "clause 12.1 reads" in res["flags"][0] and "preceding the event giving rise to the claim" in res["flags"][0]


def test_armed_a_quote_that_drops_not_is_a_misquote(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    res = NS._check(home, *NS._record(home, _bar(finding_4="Meets. Clause 11.1: the Client indemnifies \"whether or caused by the Client\".")))
    assert _kinds(res) == [("MISQUOTE", "finding_4")]


def test_armed_a_quote_found_at_another_clause_is_named_as_such(home, monkeypatch):
    """bph-law-6's fault: the 45 days put in clause 6.2; they are in Schedule B, B.2."""
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    f6 = "Does not meet. Clause 6.2 says \"payable within thirty (30) days of the invoice date\" and also \"payable within forty-five (45) days of the invoice date\"."
    res = NS._check(home, *NS._record(home, _bar(clause_6="Clause 6.2", finding_6=f6)))
    assert _kinds(res) == [("QUOTE NOT AT THE CITED CLAUSE", "finding_6")], res["flags"]
    assert "clause b.2 of msa.docx" in res["flags"][0] and "for clause 6.2" in res["flags"][0]


def test_a_cited_heading_covers_its_sub_clauses_and_an_elision_is_looked_up_part_by_part(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    f3 = "Does not meet. Clause 12: liability \"will not exceed the Fees paid ... in the three (3) months\" before the event."
    res = NS._check(home, *NS._record(home, _bar(clause_3="Clause 12", finding_3=f3)))
    assert res["flags"] == [], res["flags"]
    f3 = f3.replace("in the three (3) months", "in the twelve (12) months")
    assert _kinds(NS._check(home, *NS._record(home, _bar(clause_3="Clause 12", finding_3=f3)))) == [("MISQUOTE", "finding_3")]


def test_the_forms_own_words_and_another_documents_words_are_not_misquotes(home, monkeypatch):
    """The row's printed standard between quotation marks is the form's; a quotation of the firm's checklist is that document's."""
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    f8 = BAR["finding_8"] + " The standard is \"Mutual confidentiality that survives at least 3 years\"; the checklist points to \"Clause 7\"."
    res = NS._check(home, *NS._record(home, _bar(finding_8=f8)))
    assert res["flags"] == [], res["flags"]
    assert res["quote_seen"]["proved"] == 6


def test_the_opening_lines_above_the_first_numbered_clause_have_no_number_to_cite(home, monkeypatch):
    """The NDA key's row 12: the governing-law row quotes its clause and, from the opening paragraph, what the party is."""
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    f8 = BAR["finding_8"] + " The opening line calls it a \"MASTER SERVICES AGREEMENT (wholly invented for a test)\"."
    res = NS._check(home, *NS._record(home, _bar(finding_8=f8)))
    assert res["flags"] == [], res["flags"]
    assert res["quote_seen"]["proved"] == 6 and res["quote_seen"]["other_document"] == 1


def test_words_that_stand_only_in_the_text_before_the_tracked_changes_are_named(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    d = NS._law(home)
    _redline(d / "msa.docx")
    ok = "Meets. Clause 7.4: \"This clause continues for two (2) years after this Agreement ends.\""
    assert NS._check(home, *NS._record(home, _bar(finding_8=ok)))["flags"] == []
    res = NS._check(home, *NS._record(home, _bar()))             # the bar's row 8 quotes 'five (5) years': the text before the change
    assert _kinds(res) == [("QUOTE OF TEXT NOT READ", "finding_8")], res["flags"]
    assert "before its tracked changes" in res["flags"][0] and "msa.docx" in res["flags"][0]


def test_a_file_with_no_table_of_clause_references_is_never_judged(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    d = home / "documents"
    RL._xlsx(d / "deal.xlsx", {"Summary": [["Property", "Harbor Plaza"], ["Asking Price", 16000000]]})
    RL._xlsx(d / "summary.xlsx", {"Out": [["Price", "{{price}}"], ["Name", "{{name}}"]]})
    (home / "outputs").mkdir(exist_ok=True)
    draft = home / "outputs" / "summary-DRAFT.xlsx"
    RL._xlsx(draft, {"Out": [["Price", "$16,000,000"], ["Name", "the \"Harbor\" one"]]})
    rec = {"template": "summary.xlsx", "template_path": str(d / "summary.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": [{"name": "name", "value": "the \"Harbor\" one"}, {"name": "price", "value": "$16,000,000"}],
           "reads": [{"kind": "read", "path": str(d / "deal.xlsx")}], "calcs": []}
    res = review_call.check(rec, draft, roots=[d, home])
    assert res["flags"] == [] and res["quote_would"] == [] and res["quote_seen"] == {}


def test_armed_the_tool_writes_no_checked_copy_and_report_keeps_nothing_when_armed(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    rec, draft = NS._record(home)
    review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
    out = review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
    assert out.startswith("REVIEW FAILED: 5 problem(s)"), out
    assert "NO QUOTE: finding_4" in out and not (home / "outputs" / "issue-list-CHECKED.xlsx").exists()
    assert "quote_would" not in json.loads(review_call.record_path(draft).read_text())


# ------------------------------------------------------------------ 1. the reader
def _redline(path: Path, comments: bool = True) -> None:
    """The invented contract with two tracked changes in clause 7.4 (five years struck, two years written in) and one comment."""
    def p(ln):
        if ln.startswith("7.4 "):
            return ('<w:p><w:r><w:t xml:space="preserve">7.4 This clause continues for </w:t></w:r>'
                    '<w:del w:id="1" w:author="Other side"><w:r><w:delText>five (5)</w:delText></w:r></w:del>'
                    '<w:ins w:id="2" w:author="Other side"><w:r><w:t>two (2)</w:t></w:r></w:ins>'
                    '<w:r><w:t xml:space="preserve"> years after this Agreement ends.</w:t></w:r></w:p>')
        return "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (
            W, "".join(p(ln) for ln in NS.MSA)))
        if comments:
            z.writestr("word/comments.xml", '<?xml version="1.0"?><w:comments xmlns:w="%s"><w:comment w:id="0" w:author="Other side">'
                                            '<w:p><w:r><w:t>Our policy is two years.</w:t></w:r></w:p></w:comment></w:comments>' % W)


def _shape(d: Path) -> list:
    """The stored runs' answer shape (lf23-law-4, r31a-N-law-2..5): the field's name as the fact line, a finding's figure slot empty."""
    p11, p12 = NS._place(d, "11.1 "), NS._place(d, "12.1 ")
    return [{"fact": "Clause reference for indemnity", "figure": "11.1", "place": p11, "quote": "11.1 " + Q11},
            {"fact": "Finding for indemnity", "figure": "", "place": p11, "quote": Q11.lower()},
            {"fact": "Note for indemnity", "figure": "", "place": p11, "quote": Q11},
            {"fact": "Clause reference for liability cap", "figure": "12.1", "place": p12, "quote": "12.1 The total aggregate liability"},
            {"fact": "Finding for liability cap", "figure": "Fees paid by the Client in the three (3) months immediately preceding the event",
             "place": p12, "quote": Q12},
            {"fact": "Note for liability cap", "figure": "", "place": p12, "quote": Q12}]


def _one(d: Path, facts: list, quotes: bool = True, fields=NS.LABELS) -> dict:
    job = {"document": "msa.docx", "brief": "Every fact this document states that the template asks for.", "fields": list(fields)}
    if quotes:
        job["quotes"] = True
    r = helpers_call.run_helpers([job], roots=[d], user=True, gate=None, heat=lambda: {},
                                 ask=lambda m: json.dumps({"facts": facts, "calcs": [], "not_found": []}))
    return r["results"][0]


@pytest.fixture()
def law(home, monkeypatch):
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(home / "none.json"))
    monkeypatch.delenv("CRISSA_FACT_EMPTY_REFUSED", raising=False)
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    helpers_call.note_asker("bau", True)
    yield NS._law(home)
    helpers_call.note_asker(None, False)


def test_the_finding_that_only_named_its_field_comes_back_with_the_documents_words(law):
    r = _one(law, _shape(law))
    kept = {f["fact"]: f for f in r["facts"]}
    f = kept["Finding for indemnity"]
    assert f["figure"] == Q11 and f["kind"] == "quote" and f["clause"] == "11.1"            # the document's capitals, not the reader's
    assert "Note for indemnity" not in kept and "Note for liability cap" not in kept       # the same words of the same place: once
    assert r["empty"] == 3 and r["promoted"] == 1
    why = sorted(u["why"] for u in r["unverified"])
    assert why == [helpers_call.SAME_WORDS_WHY, helpers_call.SAME_WORDS_WHY]
    assert kept["Finding for liability cap"]["words"] == Q12 and kept["Clause reference for liability cap"]["clause"] == "12.1"


def test_a_quote_that_skips_a_word_is_not_the_documents_words_and_stays_refused(law):
    facts = _shape(law)
    facts[1]["quote"] = "The Client will indemnify the Vendor"                           # an in-order subsequence, not a quotation
    facts[2]["quote"] = "The Client will indemnify the Vendor"
    r = _one(law, facts)
    assert "Finding for indemnity" not in [f["fact"] for f in r["facts"]] and not r.get("promoted")
    assert [u["why"] for u in r["unverified"] if u["fact"] == "Finding for indemnity"] == [helpers_call.EMPTY_WHY]


def test_the_cited_places_own_text_is_carried_with_its_clause(law):
    r = _one(law, _shape(law))
    assert r["words"] == [{"place": NS._place(law, "11.1 "), "clause": "11.1", "text": L11},
                          {"place": NS._place(law, "12.1 "), "clause": "12.1", "text": L12}]


def test_a_job_that_is_not_a_checklist_form_and_the_switch_off_are_the_reader_of_before(law, monkeypatch):
    r = _one(law, _shape(law), quotes=False)                                             # the switch on, the job not marked: nothing new
    assert [f["fact"] for f in r["facts"]] == ["Clause reference for indemnity", "Clause reference for liability cap", "Finding for liability cap"]
    assert "words" not in r and "promoted" not in r and not any("clause" in f for f in r["facts"])
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "0")
    r = _one(law, _shape(law))                                                           # the job marked, the switch off
    assert [f["fact"] for f in r["facts"]] == ["Clause reference for indemnity", "Clause reference for liability cap", "Finding for liability cap"]
    assert "words" not in r and not any("words" in f or "clause" in f for f in r["facts"])
    assert sorted(u["why"] for u in r["unverified"]) == [helpers_call.EMPTY_WHY] * 3


def test_the_turns_own_tool_cannot_mark_a_job(law, monkeypatch):
    seen = {}
    monkeypatch.setattr(helpers_call, "run_helpers", lambda jobs, **k: seen.update(jobs=jobs) or {"ok": True, "seconds": 0, "held": [], "results": [], "page": "p"})
    helpers_call.run("ask_helpers", {"jobs": [{"document": "msa.docx", "brief": "b", "quotes": True, "fields": ["x"]}]})
    assert seen["jobs"] == [{"document": "msa.docx", "brief": "b"}]


# ------------------------------------------------------------------ 4. a redline is read as accepted, and the job says so
def test_the_reader_counts_what_a_redline_holds_and_a_clean_file_has_nothing_to_say(law, monkeypatch):
    assert "read_as" not in _one(law, _shape(law))
    _redline(law / "msa.docx")
    r = _one(law, _shape(law))
    assert r["read_as"] == {"changes": 2, "comments": 1}
    assert helpers_call.read_as_line("msa.docx", r["read_as"]) == "msa.docx: read as accepted; 2 tracked changes, 1 comment not shown."
    kept = {f["fact"]: f for f in r["facts"]}
    assert kept["Finding for indemnity"]["figure"] == Q11                                # the text read is the accepted one, as before
    monkeypatch.setenv("CRISSA_JOB_READ_AS", "0")
    assert "read_as" not in _one(law, _shape(law))
    monkeypatch.delenv("CRISSA_JOB_READ_AS")
    monkeypatch.setenv("CRISSA_DOCX_MARKS", "0")                                         # the word reader's own count switched off
    assert "read_as" not in _one(law, _shape(law))


def test_the_filled_file_says_it_on_its_face_in_every_kind(home):
    d = home / "documents"
    line = "nda.docx: read as accepted; 22 tracked changes, 2 comments not shown."
    RL._xlsx(d / "t.xlsx", {"Out": [["Name", "{{name}}"], ["Price", "{{price}}"]]})
    (d / "t.md").write_text("Name: {{name}}\nPrice: {{price}}\n", encoding="utf-8")
    for tpl in ("t.xlsx", "t.md"):
        template_fill.set_face_notes([line])
        try:
            out = template_fill.run("fill_template", {"template_path": tpl, "output_name": "face-" + tpl[2:], "values": {"name": "Harbor Plaza", "price": "Not stated"}},
                                    roots=[d])
        finally:
            template_fill.set_face_notes(None)
        assert out.startswith("Wrote "), out
        w = template_fill.take_written()
        assert w.get("name"), (out, w)
        dst = home / "outputs" / w["name"]
        text = " ".join(t for _p, t in review_call._xlsx_cells(dst)) if dst.suffix == ".xlsx" else dst.read_text(encoding="utf-8")
        assert line in text and "Notes" in text, text
        assert json.loads(review_call.record_path(dst).read_text())["read_as"] == [line]
    out = template_fill.run("fill_template", {"template_path": "t.md", "output_name": "plain", "values": {"name": "Harbor Plaza", "price": "$1"}}, roots=[d])
    assert out.startswith("Wrote "), out
    template_fill.set_face_notes([line])                                                               # a workbook with nothing else to note
    try:
        template_fill.run("fill_template", {"template_path": "t.xlsx", "output_name": "only", "values": {"name": "Harbor Plaza", "price": "$1"}}, roots=[d])
    finally:
        template_fill.set_face_notes(None)
    assert line in " ".join(t for _p, t in review_call._xlsx_cells(home / "outputs" / template_fill.take_written()["name"]))
    template_fill.run("fill_template", {"template_path": "t.md", "output_name": "plain2", "values": {"name": "Harbor Plaza", "price": "$1"}}, roots=[d])
    plain = home / "outputs" / template_fill.take_written()["name"]
    assert "read as accepted" not in plain.read_text(encoding="utf-8")                                 # nothing set, nothing said


# ------------------------------------------------------------------ 2. the fill
def _issues(h: Path) -> None:
    RL._xlsx(h / "documents" / "issues.xlsx", {"Issue list": [NS.HEAD] + [
        [n, t, s, "{{clause_%d}}" % n, "{{finding_%d}}" % n, "{{note_%d}}" % n] for n, t, s in NS.ROWS]})
    (h / "documents" / ".issues.xlsx.quote-columns.json").write_text('{"clause": "Clause reference", "finding": "Finding"}')      # b31 quote-field-column: the template's own declaration (read only by CRISSA_FILL_QUOTE_FIELD)


def test_the_instruction_asks_for_clause_quote_and_meaning_only_with_the_switch_on(jc, monkeypatch):
    _issues(jc)
    monkeypatch.delenv("CRISSA_FILL_QUOTE", raising=False)
    assert job_chain.fill_rules("issues.xlsx") == " " + job_chain.FILL_PRINTED + job_chain.FILL_WHOSE      # the text of before, to the character
    assert not job_chain.quote_job({"template": "issues.xlsx"})
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    s = job_chain.fill_rules("issues.xlsx")
    assert job_chain.FILL_PRINTED.endswith(job_chain._FILL_PRINTED_LAST)
    assert s == " " + job_chain.FILL_PRINTED[:-len(job_chain._FILL_PRINTED_LAST)] + job_chain.FILL_QUOTE + job_chain.FILL_WHOSE
    assert job_chain.quote_job({"template": "issues.xlsx"})
    assert job_chain.fill_rules("summary-template.xlsx") == "" and not job_chain.quote_job({"template": "summary-template.xlsx"})
    assert not job_chain.quote_job({"compare": True, "jobs": []})


def test_the_new_sentences_say_what_to_do_and_name_no_matter():
    t = job_chain.FILL_QUOTE
    for w in ("never", "Do not", "don't", "must not", "avoid", "indemn", "Harborview", "Vendor", "finding_", "firm's"):
        assert w not in t, w
    for w in ("the number of the clause", "between double quotation marks", "letter for letter", "what those words mean", "what was searched"):
        assert w in t, w


def test_the_facts_text_of_before_is_unchanged_and_the_words_come_only_when_asked():
    d = {"docs": [{"file": "msa.docx", "facts": [
        {"fact": "Clause reference for indemnity", "figure": "11.1", "place": "line 13", "clause": "11.1"},
        {"fact": "Finding for indemnity", "figure": Q11, "place": "line 13", "kind": "quote", "clause": "11.1"},
        {"fact": "Note for indemnity", "figure": "", "place": "line 13"}],
        "words": [{"place": "line 13", "clause": "11.1", "text": L11}]}], "sums": []}
    assert job_chain._facts_text(d) == ("DOCUMENT msa.docx\n- Clause reference for indemnity = 11.1 [line 13]\n- Finding for indemnity = %s [line 13]\n"
                                        "- Note for indemnity = (no figure) [line 13]" % Q11)
    t = job_chain._facts_text(d, words=True)
    assert '- Finding for indemnity = "%s" [line 13, clause 11.1]' % Q11 in t and "- Note for indemnity = (no figure) [line 13]" in t
    assert job_chain._words_text(d) == job_chain.WORDS_HEAD + "\nDOCUMENT msa.docx\n[line 13, clause 11.1] " + L11
    assert job_chain._words_text({"docs": [{"file": "a", "facts": []}]}) == ""


def _law_brain(d: Path, asks: list, values: dict):
    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            if "DOCUMENT: msa.docx" in u:
                return json.dumps({"facts": _shape(d), "calcs": [], "not_found": []})
            return json.dumps({"facts": [], "calcs": [], "not_found": []})
        if s.startswith("You prepare the calculations"):
            return json.dumps({"calcs": []})
        if s.startswith("You sort the fields"):
            return json.dumps({"remark": []})
        asks.append((s, u, max_tokens))
        return json.dumps({"values": values})
    return brain


def _values() -> dict:
    v = dict(BAR)
    v.update({"note_%d" % n: "Not stated" for n in (3, 4, 6, 7, 8)})
    return v


def test_the_fill_is_shown_the_documents_own_words_and_the_job_says_a_redline_was_read_as_accepted(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    _issues(jc)
    d = jc / "documents"
    _redline(d / "msa.docx")
    asks: list = []
    monkeypatch.setattr(helpers_call, "ask_brain", _law_brain(d, asks, dict(_values(), finding_8="Meets. Clause 7.4: \"continues for two (2) years\".")))
    jid, st = _run({"jobs": [{"document": "msa.docx", "brief": "terms"}], "template": "issues.xlsx", "output_name": "il"})
    s, u, mt = asks[0]
    p11 = NS._place(d, "11.1 ")
    assert job_chain.FILL_QUOTE in s and job_chain._FILL_PRINTED_LAST not in s and mt == job_chain.FILL_QUOTE_TOKENS
    assert job_chain.WORDS_HEAD in u and "[%s, clause 11.1] %s" % (p11, L11) in u
    assert '- Finding for indemnity = "%s" [%s, clause 11.1]' % (Q11, p11) in u
    assert u.index("PRINTED CELLS") < u.index("DOCUMENT ") < u.index(job_chain.WORDS_HEAD)
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    msa = next(x for x in side["docs"] if x["file"] == "msa.docx")
    assert msa["read_as"] == {"changes": 2, "comments": 1} and msa["promoted"] == 1 and msa["words"][0]["clause"] == "11.1"
    line = "msa.docx: read as accepted; 2 tracked changes, 1 comment not shown."
    draft = jc / "outputs" / side["written"]["name"]
    assert line in " ".join(t for _p, t in review_call._xlsx_cells(draft))
    assert json.loads(review_call.record_path(draft).read_text())["read_as"] == [line]
    assert "READ AS ACCEPTED" in st["steps"][-1]["result"] and line in st["steps"][-1]["result"]


def test_with_the_switch_off_the_fill_reads_what_it_read_before(jc, monkeypatch):
    monkeypatch.delenv("CRISSA_FILL_QUOTE", raising=False)
    _issues(jc)
    d = jc / "documents"
    RL._docx(d / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    asks: list = []
    monkeypatch.setattr(helpers_call, "ask_brain", _law_brain(d, asks, _values()))
    jid, st = _run({"jobs": [{"document": "msa.docx", "brief": "terms"}], "template": "issues.xlsx", "output_name": "il"})
    s, u, mt = asks[0]
    assert s == job_chain.fill_system() + " " + job_chain.FILL_PRINTED + job_chain.FILL_WHOSE and mt == 3000
    assert job_chain.WORDS_HEAD not in u and "clause 11.1]" not in u and "Finding for indemnity" not in u
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    msa = next(x for x in side["docs"] if x["file"] == "msa.docx")
    assert "words" not in msa and "promoted" not in msa and "read_as" not in msa and not any("clause" in f for f in msa["facts"])
    assert "READ AS ACCEPTED" not in st["steps"][-1]["result"]
