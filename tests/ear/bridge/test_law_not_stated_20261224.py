"""12-24 (build 31, the law issue list stamped CHECKED with rows that say nothing). Invented text only; no brain, no outside call.
The stored run (lf23-law-4): the contract's reader answered in the template's own shape, one fact per field with the field's name as
the fact line ('Finding for indemnity') and the answer in the figure slot; a finding is prose, so 16 of its 39 facts came back with an
EMPTY figure. Code kept them, the fill wrote 'no specific finding is stated' / 'Not stated', the checker traced the clause numbers and
stamped the file CHECKED. The fields, facts and clause words below are that run's (the invented Harborview matter, a few rows of it).

1. A fact that carries nothing (no figure, and a fact line that only names the field asked for) is refused by the reader's own check
   and counted; it no longer spends the facts a reader may bring back (CRISSA_FACT_EMPTY_REFUSED, 1 | report | 0).
2. A 'Not stated' or a cell with no words of the document is PROVED before CHECKED (CRISSA_REVIEW_SILENT_PROOF, report | 1 | 0):
   the row's own clause reference (or its subject) is in a document that was read, and the reader of that document did not report
   the point as not found = a named flag. Decided by structure: the template's rows and columns, the places of the sources, the
   readers' not-found lists. No list of phrases."""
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
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc, _run, EVENTS  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call, review_stamp  # noqa: E402

MSA = [
    "MASTER SERVICES AGREEMENT (wholly invented for a test)",
    "3. Term and Renewal",
    "3.1 This Agreement continues for an initial term of three (3) years from the Go-Live Date.",
    "6. Fees and Payment",
    "6.2 Each invoice is payable within thirty (30) days of the invoice date.",
    "7. Confidentiality",
    "7.1 Each party will keep confidential all non-public information of the other party.",
    "7.3 Clause 7.1 does not apply to information that is or becomes public through no fault of the Recipient.",
    "7.4 This clause continues for five (5) years after this Agreement ends.",
    "9. Data Protection and Security",
    "9.1 The Vendor will maintain administrative, technical and physical safeguards for Client Data.",
    "11. Indemnification",
    "11.1 The Client will defend, indemnify and hold harmless the Vendor from and against any and all claims arising out of the "
    "Client's use of the Services, whether or not caused by the Client.",
    "12. Limitation of Liability",
    "12.1 The total aggregate liability of the Vendor will not exceed the Fees paid by the Client in the three (3) months "
    "immediately preceding the event giving rise to the claim.",
    "SCHEDULE B - FEES AND PAYMENT",
    "B.2 Payment: all invoices under this Agreement are payable within forty-five (45) days of the invoice date.",
]
HEAD = ["#", "Checklist item", "Firm's standard position", "Clause reference", "Finding", "Note"]
ROWS = [(3, "Liability cap", "Cap of no less than 12 months of fees paid or payable"),
        (4, "Indemnity", "Mutual indemnities; the client does not indemnify for the vendor's own fault"),
        (6, "Payment terms", "One consistent term, Net 45 or longer; no conflict between clauses and schedules"),
        (7, "Data-breach notification", "Vendor must notify the client of a data breach within 72 hours"),
        (8, "Confidentiality", "Mutual confidentiality that survives at least 3 years")]
LABELS = ["%s: %s" % (t, h) for _n, t, _s in ROWS for h in ("Clause reference", "Finding", "Note")]
EMPTY_4 = "The draft MSA at Clause 11.1 addresses indemnity but no specific finding is stated in the documents."      # lf23-law-4, row 4
BLANK = {"source": "left blank: room for a remark, nothing to add"}
NS = {"origin": "none", "starred": True, "mark": "missing"}


def _law(h: Path) -> Path:
    d = h / "documents"
    RL._docx(d / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in MSA))
    RL._xlsx(d / "checklist.xlsx", {"Checklist": [["#", "Checklist item", "Firm's standard position", "Where to look"]] + [
        [n, t, s, "Clause %s" % c] for (n, t, s), c in zip(ROWS, ("12.1", "11", "6.2", "9", "7"))]})
    RL._xlsx(d / "issues.xlsx", {"Issue list": [HEAD] + [
        [n, t, s, "{{clause_%d}}" % n, "{{finding_%d}}" % n, "{{note_%d}}" % n] for n, t, s in ROWS]})
    return d


def _fields(**over) -> list:
    f = {"clause_3": {"value": "12.1"},
         "finding_3": {"value": "The draft MSA at Clause 12.1 caps liability at fees paid in the three (3) months immediately preceding the event."},
         "note_3": dict(BLANK, value=""),
         "clause_4": {"value": "11.1"}, "finding_4": {"value": EMPTY_4}, "note_4": dict(BLANK, value=""),
         "clause_6": {"value": "6.2"}, "finding_6": dict(NS, value="Not stated"), "note_6": {"value": "forty-five (45) days"},
         "clause_7": dict(NS, value="Not stated"), "finding_7": dict(NS, value="Not stated"), "note_7": dict(BLANK, value=""),
         "clause_8": {"value": "7.1"},
         "finding_8": {"value": "The draft MSA at Clause 7.1 provides confidentiality surviving five (5) years, which exceeds the firm's "
                                "standard position of at least 3 years."},
         "note_8": dict(BLANK, value="")}
    for k, v in over.items():
        f[k] = v
    return [dict({"name": k}, **v) for k, v in sorted(f.items())]


def _record(h: Path, fields=None, **more) -> tuple[dict, Path]:
    d = _law(h) if not (h / "documents" / "msa.docx").exists() else h / "documents"
    out = h / "outputs"
    out.mkdir(exist_ok=True)
    fields = fields if fields is not None else _fields()
    vals = {f["name"]: f["value"] for f in fields}
    draft = out / "issue-list-DRAFT.xlsx"
    RL._xlsx(draft, {"Issue list": [HEAD] + [[n, t, s, vals["clause_%d" % n], vals["finding_%d" % n], vals["note_%d" % n]]
                                             for n, t, s in ROWS]})
    rec = {"template": "issues.xlsx", "template_path": str(d / "issues.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": fields, "reads": [{"kind": "read", "path": str(d / "msa.docx")}, {"kind": "read", "path": str(d / "checklist.xlsx")}],
           "calcs": [], "marks": {"on": True, "notes": []}}
    rec.update(more)
    return rec, draft


def _check(h: Path, rec: dict, draft: Path) -> dict:
    return review_call.check(rec, draft, roots=[h / "documents", h])


def _silent(res: dict) -> list:
    return sorted(w["field"] for w in res.get("why") or [] if w.get("kind") == "NOT PROVED SILENT")


# ------------------------------------------------------------------ 2. the checker
def test_the_stored_run_is_clean_for_the_checker_of_before(home, monkeypatch):
    """The ground the red test stands on: with the new check off this record has no flag at all (it was stamped CHECKED)."""
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    res = _check(home, *_record(home))
    assert res["flags"] == [], res["flags"]


def test_armed_a_not_stated_and_an_empty_finding_hold_the_file_when_the_rows_clause_is_in_the_contract(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    res = _check(home, *_record(home))
    assert _silent(res) == ["finding_4", "finding_6"], res["flags"]
    f4 = next(f for f in res["flags"] if "finding_4" in f)
    f6 = next(f for f in res["flags"] if "finding_6" in f)
    assert f4.startswith("NOT PROVED SILENT: ") and "11.1" in f4 and "msa.docx" in f4
    assert f6.startswith("NOT PROVED SILENT: ") and "6.2" in f6 and "msa.docx" in f6 and "Not stated" in f6
    rows = {r["field"]: r for r in res["rows"]}
    assert rows["finding_4"]["status"] == "NOT PROVED SILENT" and rows["finding_6"]["status"] == "NOT PROVED SILENT"
    assert rows["finding_3"]["status"] != "NOT PROVED SILENT" and rows["finding_8"]["status"] != "NOT PROVED SILENT"
    assert len(res["fixes"]) == len(res["flags"]) == 2
    assert all("11.1" in x or "6.2" in x for x in res["fixes"])


def test_a_row_with_no_clause_and_no_subject_in_the_contract_is_silent_and_not_flagged(home, monkeypatch):
    """Row 7 of the matter: the contract has no breach-notice clause; clause 'Not stated', finding 'Not stated' is the right answer."""
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    res = _check(home, *_record(home))
    assert "finding_7" not in _silent(res) and "clause_7" not in _silent(res)


def test_report_is_the_shipped_mode_it_names_the_fields_and_holds_nothing(home, monkeypatch):
    monkeypatch.delenv("CRISSA_REVIEW_SILENT_PROOF", raising=False)
    assert review_call.silent_mode() == "report"
    rec, draft = _record(home)
    res = _check(home, rec, draft)
    assert res["flags"] == [] and res["silent_would"] == ["finding_4", "finding_6"]
    (review_call.record_path(draft)).write_text(json.dumps(rec), encoding="utf-8")
    out = review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
    assert out.startswith("REVIEW PASSED"), out
    assert (home / "outputs" / "issue-list-CHECKED.xlsx").is_file()
    saved = json.loads(review_call.record_path(draft).read_text())
    assert saved["silent_would"] == ["finding_4", "finding_6"]
    assert [w["field"] for w in saved["silent_reasons"]] == ["finding_4", "finding_6"]


def test_armed_the_tool_writes_no_checked_copy_and_names_the_reason(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    rec, draft = _record(home)
    review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
    out = review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
    assert out.startswith("REVIEW FAILED: 2 problem(s)"), out
    assert "NOT PROVED SILENT: finding_4" in out and "NOT PROVED SILENT: finding_6" in out
    assert not (home / "outputs" / "issue-list-CHECKED.xlsx").exists()
    assert "silent_would" not in json.loads(review_call.record_path(draft).read_text())


def test_off_makes_no_check(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    res = _check(home, *_record(home))
    assert res["flags"] == [] and res["silent_would"] == []


def test_a_cited_clause_with_not_stated_needs_the_readers_word_that_the_point_is_not_there(home, monkeypatch):
    """Row 7 as ten stored runs wrote it: the clause cell says 'Clause 9' (where the firm's checklist points), the finding 'Not stated'.
    Clause 9 is in the contract, so silence is not shown, unless the reader of THAT document reported the point as not found."""
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    fields = _fields(clause_7={"value": "Clause 9"})
    rec, draft = _record(home, fields)
    assert "finding_7" in _silent(_check(home, rec, draft))
    rec["readers"] = [{"file": "checklist.xlsx", "not_found": ["finding_7"]}]          # another document's reader proves nothing
    assert "finding_7" in _silent(_check(home, rec, draft))
    rec["readers"] = [{"file": "msa.docx", "not_found": ["finding_7"]}]
    res = _check(home, rec, draft)
    assert "finding_7" not in _silent(res) and _silent(res) == ["finding_4", "finding_6"]


def test_a_finding_that_quotes_what_the_cited_clause_does_cover_is_not_flagged(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    fields = _fields(clause_7={"value": "Clause 9"},
                     finding_7={"value": "Clause 9 requires administrative, technical and physical safeguards for Client Data; no clause "
                                         "requires notice of a data breach."})
    assert "finding_7" not in _silent(_check(home, *_record(home, fields)))


def test_no_clause_named_but_the_rows_subject_is_in_the_contract(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    fields = _fields(clause_8=dict(NS, value="Not stated"), finding_8=dict(NS, value="Not stated"))
    res = _check(home, *_record(home, fields))
    assert "finding_8" in _silent(res)
    f8 = next(f for f in res["flags"] if "finding_8" in f)
    assert "Confidentiality" in f8 and "msa.docx" in f8


def test_a_column_of_remarks_is_not_a_column_of_findings(home, monkeypatch):
    """Notes that read Not stated beside a full finding (the runs of before the blank-remark fill): the Note column gives the document's
    words in no row, so its cells are not judged; the row's point is answered by its finding."""
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    fields = _fields(note_3=dict(NS, value="Not stated"), note_8=dict(NS, value="Not stated"), note_6=dict(NS, value="Not stated"))
    assert _silent(_check(home, *_record(home, fields))) == ["finding_4", "finding_6"]


def test_remarks_that_quote_the_contract_in_more_rows_than_the_findings_do_not_make_the_notes_the_findings(home, monkeypatch):
    """The replay's vf23-law-3 shape: the findings repeat the form, the few notes written quote the contract. The findings column is the
    one answered in every row; a remark with no words of the contract beside it is a remark, not a silent row."""
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    fields = _fields(note_3={"value": "fees paid in the three (3) months immediately preceding the event"},
                     note_8={"value": "survives for five (5) years"},
                     note_4={"value": "The provision should be read against the firm's standard position."})
    res = _check(home, *_record(home, fields))
    assert _silent(res) == ["finding_4", "finding_6"]
    assert res["silent_seen"]["judged"] == [("Issue list", "E")] and res["silent_seen"]["clause_column"] == ("Issue list", "D")


def test_a_finding_in_other_words_with_no_exact_words_and_no_figure_of_the_contract_is_named_too(home, monkeypatch):
    """The bar for the stamp on a legal file (24 Dec): every finding carries exact words of its clause. A finding that is right in its
    own words only (no three words in a row, no figure of the contract) is named; the fix asks for the clause's own words."""
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    fields = _fields(finding_8={"value": "Secrecy duties outlast the contract by half a decade, longer than the firm asks."})
    res = _check(home, *_record(home, fields))
    assert "finding_8" in _silent(res)
    assert any("finding_8" in x and "own words" in x for x in res["fixes"])


def test_a_file_with_no_table_of_clause_references_is_never_flagged(home, monkeypatch):
    """A finance summary: lone fields beside their labels, some Not stated. No row has a clause reference, so nothing is judged."""
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    d = home / "documents"
    RL._xlsx(d / "deal.xlsx", {"Summary": [["Property", "Harbor Plaza"], ["Asking Price", 16000000], ["Roof warranty", "not provided"]]})
    RL._xlsx(d / "summary.xlsx", {"Out": [["Price", "{{price}}"], ["Roof warranty date", "{{roof_warranty_date}}"], ["Name", "{{name}}"]]})
    (home / "outputs").mkdir(exist_ok=True)
    draft = home / "outputs" / "summary-DRAFT.xlsx"
    RL._xlsx(draft, {"Out": [["Price", "$16,000,000"], ["Roof warranty date", "Not stated"], ["Name", "Harbor Plaza"]]})
    rec = {"template": "summary.xlsx", "template_path": str(d / "summary.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": [{"name": "name", "value": "Harbor Plaza"}, {"name": "price", "value": "$16,000,000"},
                      dict(NS, name="roof_warranty_date", value="Not stated")],
           "reads": [{"kind": "read", "path": str(d / "deal.xlsx")}], "calcs": []}
    res = _check(home, rec, draft)
    assert res["flags"] == [] and res["silent_would"] == []


# ------------------------------------------------------------------ 1. the reader's facts
def _place(d: Path, starts: str) -> str:
    return next(u["place"] for u in review_call.units_of(d / "msa.docx", {}) if u["text"].startswith(starts))


def _shape(d: Path) -> list:
    """The stored run's answer shape, three facts a row: the field's name as the fact line, the answer (or nothing) in the figure."""
    p11, p12 = _place(d, "11.1 "), _place(d, "12.1 ")
    q11 = "The Client will defend, indemnify and hold harmless the Vendor"
    q12 = "will not exceed the Fees paid by the Client in the three (3) months immediately preceding the event"
    return [{"fact": "Clause reference for indemnity", "figure": "11.1", "place": p11, "quote": "11.1 " + q11},
            {"fact": "Finding for indemnity", "figure": "", "place": p11, "quote": q11},
            {"fact": "Note for indemnity", "figure": "", "place": p11, "quote": q11},
            {"fact": "Clause reference for liability cap", "figure": "12.1", "place": p12, "quote": "12.1 The total aggregate liability"},
            {"fact": "Finding for liability cap", "figure": "Fees paid by the Client in the three (3) months immediately preceding the event",
             "place": p12, "quote": q12},
            {"fact": "Note for liability cap", "figure": "", "place": p12, "quote": q12}]


def _one(d: Path, facts: list, fields=LABELS, cfg=None, not_found=None) -> dict:
    job = {"document": "msa.docx", "brief": "Every fact this document states that the template asks for."}
    if fields is not None:
        job["fields"] = list(fields)
    r = helpers_call.run_helpers([job], roots=[d], user=True, gate=None, heat=lambda: {}, cfg=cfg,
                                 ask=lambda m: json.dumps({"facts": facts, "calcs": [], "not_found": not_found or []}))
    return r["results"][0]


@pytest.fixture()
def law(home, monkeypatch):
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(home / "none.json"))
    monkeypatch.delenv("CRISSA_FACT_EMPTY_REFUSED", raising=False)
    helpers_call.note_asker("bau", True)
    yield _law(home)
    helpers_call.note_asker(None, False)


def test_a_fact_that_only_names_the_field_asked_for_is_refused_and_counted(law):
    r = _one(law, _shape(law))
    kept = [(f["fact"], f["figure"]) for f in r["facts"]]
    assert ("Finding for indemnity", "") not in kept and ("Note for indemnity", "") not in kept and ("Note for liability cap", "") not in kept
    assert [k[0] for k in kept] == ["Clause reference for indemnity", "Clause reference for liability cap", "Finding for liability cap"]
    assert r["empty"] == 3
    why = [u["why"] for u in r["unverified"] if u.get("fact") == "Finding for indemnity"]
    assert why == [helpers_call.EMPTY_WHY] and "no figure" in why[0] and "no statement" in why[0]


def test_a_statement_with_no_figure_is_a_fact_all_the_same(law):
    """What readers of the stored runs wrote for the silent row, and a plain finding in the fact line: both say something."""
    p9, p11 = _place(law, "9.1 "), _place(law, "11.1 ")
    facts = [{"fact": "Data-breach notification: not addressed in this document", "figure": "", "place": p9,
              "quote": "administrative, technical and physical safeguards for Client Data"},
             {"fact": "The Client indemnifies the Vendor whether or not the claim was caused by the Client", "figure": "", "place": p11,
              "quote": "whether or not caused by the Client"},
             {"fact": "Indemnity finding: the Client alone indemnifies", "figure": "", "place": p11, "quote": "The Client will defend, indemnify"}]
    r = _one(law, facts)
    assert len(r["facts"]) == 3 and r["empty"] == 0 and not r["unverified"]


def test_empty_facts_no_longer_spend_the_facts_a_reader_may_bring_back(law):
    """The stored run: 39 facts, 16 of them empty. Here the limit is 3: the three facts that carry something all arrive."""
    cfg = dict(helpers_call.config(), max_facts_per_part=3)
    facts = sorted(_shape(law), key=lambda f: bool(f["figure"]))              # the three empty ones first
    r = _one(law, facts, cfg=cfg)
    assert len(r["facts"]) == 3 and r["empty"] == 3


def test_with_no_fields_named_nothing_is_refused_for_its_shape(law):
    r = _one(law, _shape(law), fields=None)
    assert len(r["facts"]) == 6 and r["empty"] == 0


def test_the_switch_at_report_counts_and_keeps_and_at_0_is_the_reader_of_before(law, monkeypatch):
    monkeypatch.setenv("CRISSA_FACT_EMPTY_REFUSED", "report")
    r = _one(law, _shape(law))
    assert len(r["facts"]) == 6 and r["empty"] == 3 and not r["unverified"]
    monkeypatch.setenv("CRISSA_FACT_EMPTY_REFUSED", "0")
    r = _one(law, _shape(law))
    assert len(r["facts"]) == 6 and r["empty"] == 0 and not r["unverified"]


def test_a_readers_whole_not_found_list_is_kept_beside_the_page_of_twelve(law):
    nf = ["%s: Note" % t for _n, t, _s in ROWS] + ["item %d" % i for i in range(20)]
    r = _one(law, _shape(law), not_found=nf)
    assert len(r["not_found"]) == 12 and len(r["not_found_all"]) == 25


# ------------------------------------------------------------------ the job road: the fields reach the readers, the readers' word reaches the record
def _law_brain(asks: list, values: dict):
    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            if "DOCUMENT: msa.docx" not in u:
                return json.dumps({"facts": [], "calcs": [], "not_found": ["Data-breach notification: Finding"]})
            d = Path(asks[0])
            p6, p71, p74 = _place(d, "6.2 "), _place(d, "7.1 "), _place(d, "7.4 ")
            more = [{"fact": "Clause reference for payment terms", "figure": "6.2", "place": p6, "quote": "6.2 Each invoice is payable"},
                    {"fact": "Finding for payment terms", "figure": "thirty (30) days", "place": p6, "quote": "payable within thirty (30) days"},
                    {"fact": "Clause reference for confidentiality", "figure": "7.1", "place": p71, "quote": "7.1 Each party will keep confidential"},
                    {"fact": "Finding for confidentiality", "figure": "five (5) years", "place": p74, "quote": "continues for five (5) years"}]
            return json.dumps({"facts": _shape(d) + more, "calcs": [],
                               "not_found": ["Data-breach notification: Clause reference", "Data-breach notification: Finding (no clause on it)"]})
        if s.startswith("You prepare the calculations"):
            return json.dumps({"calcs": []})
        if "values" in s and "FIELDS:" in u:
            asks.append(u)
            return json.dumps({"values": values})
        return json.dumps({"remarks": []})
    return brain


def test_the_job_gives_the_readers_the_fields_and_the_record_the_readers_not_found(jc, monkeypatch):
    d = _law(jc)
    vals = {f["name"]: f["value"] for f in _fields(clause_7={"value": "Clause 9"})}
    asks = [str(d)]
    monkeypatch.setattr(helpers_call, "ask_brain", _law_brain(asks, vals))
    monkeypatch.setenv("CRISSA_JUDGE_BACKGROUND", "0")
    _run({"jobs": [{"document": "msa.docx", "brief": "terms"}, {"document": "checklist.xlsx", "brief": "the standard"}],
          "template": "issues.xlsx", "output_name": "il"})
    fill_user = asks[1]
    assert "Finding for indemnity" not in fill_user and "Note for liability cap" not in fill_user      # the empty facts never reach the fill
    assert "Clause reference for indemnity = 11.1" in fill_user and "Finding for liability cap = Fees paid by the Client" in fill_user
    side = json.loads(next((jc / "jobs").glob("job-*.chain.json")).read_text())
    msa = next(x for x in side["docs"] if x["file"] == "msa.docx")
    assert msa["empty"] == 3 and len(msa["facts"]) == 7
    rec = json.loads((jc / "outputs" / "il-DRAFT.review.json").read_text())
    readers = {r["file"]: r for r in rec["readers"]}
    assert readers["msa.docx"]["not_found"] == ["clause_7", "finding_7"] and readers["msa.docx"]["empty"] == 3
    assert readers["checklist.xlsx"]["not_found"] == ["finding_7"]
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    res = review_call.check(rec, jc / "outputs" / "il-DRAFT.xlsx", roots=[jc / "documents", jc])
    assert _silent(res) == ["finding_4", "finding_6"], {f["name"]: f["value"] for f in rec["fields"]}


def test_a_not_found_line_is_matched_to_its_field_by_the_templates_own_label(jc):
    _law(jc)
    d = {"docs": [{"file": "msa.docx", "facts": [], "empty": 2,
                   "not_found": ["Data-breach notification: Finding (no specific clause)", "data-breach notification:  note", "something else"],
                   "not_found_all": ["Indemnity: Note"]}]}
    assert job_chain.readers_of(d, "issues.xlsx") == [{"file": "msa.docx", "not_found": ["finding_7", "note_4", "note_7"], "empty": 2}]
