"""12-23 (law-office rehearsal: every Note cell of the issue list came back 'Not stated*', starred and footnoted, though a Note is room for the
writer's own comment). CRISSA_FILL_REMARK_BLANK: after the fill ONE small ask lets the brain name which of the fields with no answer are only
room for a remark. 1 = those cells are written empty (no star, no footnote, source 'left blank'); report (default) = the record says which
would be; 0 = no ask. A fact field stays 'Not stated*'. A stand-in answers the ask: no brain runs here."""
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
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call, template_fill  # noqa: E402

HEAD = ["#", "Checklist item", "Firm's standard position", "Clause reference", "Finding", "Note"]
DOCS = [{"file": "vendor.docx", "facts": [{"fact": "Term", "figure": "five years", "place": "p1", "quote": "five years"}]}]
ASKS: list = []


def _issue(h, name="issue.xlsx"):
    rows = [HEAD] + [[str(i), "Item %d" % i, "Standard position number %d of the firm" % i, "{{clause_%d}}" % i, "{{finding_%d}}" % i,
                      "{{note_%d}}" % i] for i in (1, 2)]
    RL._xlsx(h / "documents" / name, {"Issues": rows})
    return name


def _job(template="issue.xlsx", **extra):
    a = {"jobs": [], "template": template, "output_name": "issues"}
    a.update(extra)
    return {"id": "job-9", "args": a}


def _store(h):
    (h / "jobs").mkdir(exist_ok=True)
    job_chain._store("job-9", {"docs": DOCS, "sums": [], "values": {}})


def _brain(remark=None, remark_raises=False, remark_text=None, fill=None, ask_log=None):
    """The stand-in: answers the fill with `fill`; answers the remark ask with `remark` (a list), prose, or an error."""
    fill = fill if fill is not None else {"clause_1": "Clause B", "clause_2": "Clause C", "finding_1": "Longer term than the standard",
                                           "finding_2": "Matches the standard"}

    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith(job_chain.REMARK_SYSTEM[:30]):
            (ask_log if ask_log is not None else ASKS).append((system, user, max_tokens))
            if remark_raises:
                raise OSError("brain down")
            if remark_text is not None:
                return remark_text
            return json.dumps({"remark": remark if remark is not None else []})
        return json.dumps({"values": fill})
    return ask


def _fill(jc, monkeypatch, mode, brain, template="issue.xlsx", job=None):
    if mode is None:
        monkeypatch.delenv("CRISSA_FILL_REMARK_BLANK", raising=False)
    else:
        monkeypatch.setenv("CRISSA_FILL_REMARK_BLANK", mode)
    ASKS.clear()
    _store(jc)
    monkeypatch.setattr(helpers_call, "ask_brain", brain)
    r = job_chain.step_fill(job or _job(template))
    side = json.loads((jc / "jobs" / "job-9.chain.json").read_text())
    return r, side


def _cells(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist() if n.startswith("xl/worksheets/") or n == "xl/sharedStrings.xml"}


def _rec(h, name="issues-DRAFT.review.json"):
    return json.loads((h / "outputs" / name).read_text())


def _text(path: Path) -> str:
    return " ".join(review_call.deliverable_text_and_grids(path)[0].split())


def test_mode_1_the_named_note_fields_are_written_empty_with_no_star_and_the_record_says_why(jc, monkeypatch):
    _issue(jc)
    RL._xlsx(jc / "documents" / "src.xlsx", {"S": [["Fee", 12500]]})      # one figure the review can trace, so the file reaches CHECKED (a file with nothing traced stays a draft)
    RL._bridge("read_document", {"path": str(jc / "documents" / "src.xlsx")})
    fill = {"clause_1": "Clause B", "clause_2": "Clause C", "finding_1": "Longer term than the standard, fee 12,500", "finding_2": "Matches the standard"}
    monkeypatch.setitem(globals(), "DOCS", DOCS + [{"file": "src.xlsx", "facts": [{"fact": "Fee", "figure": "12,500", "place": "S!B1", "quote": "12500"}]}])
    r, side = _fill(jc, monkeypatch, "1", _brain(remark=["note_1", "note_2"], fill=fill))
    assert len(ASKS) == 1 and ASKS[0][2] == 400 and ASKS[0][0] == job_chain.REMARK_SYSTEM
    assert "- note_1: " in ASKS[0][1] and "- note_2: " in ASKS[0][1] and "TEMPLATE: " in ASKS[0][1]
    assert "- finding_1" not in ASKS[0][1]                                  # only the fields with no answer are asked
    d = jc / "outputs" / "issues-DRAFT.xlsx"
    txt = _text(d)
    assert "Not stated" not in txt and "{{" not in txt, txt
    assert "Longer term than the standard" in txt
    rec = _rec(jc)
    by = {f["name"]: f for f in rec["fields"]}
    for n in ("note_1", "note_2"):
        assert by[n]["value"] == "" and by[n]["source"] == "left blank: room for a remark, nothing to add"
        assert not by[n].get("starred") and "footnote" not in by[n]
    assert side["blank_remarks"] == ["note_1", "note_2"] and "blank_remarks_report" not in side
    assert side["not_stated"] == [] and "0 Not stated" in r["result"] and "2 left blank (room for a remark)" in r["result"]
    assert "6 of 6" not in r["result"] and "4 of 6 fields filled" in r["result"]
    assert "Not stated" not in r["line"] and "blank" not in r["line"]      # the spoken line says nothing of them
    res = RL._bridge("review_deliverable", {"deliverable": "issues-DRAFT.xlsx"})
    assert res.startswith("REVIEW PASSED"), res
    assert (jc / "outputs" / "issues-CHECKED.xlsx").exists()
    assert {x["name"]: x for x in _rec(jc)["fields"]}["note_1"]["source"].startswith("left blank")      # the record keeps it after the check


def test_a_fact_field_the_stand_in_does_not_name_stays_not_stated_with_its_footnote(jc, monkeypatch):
    _issue(jc)
    fill = {"clause_1": "Clause B", "clause_2": "Clause C", "finding_1": "Longer term"}      # finding_2 has no answer, and so have both notes
    r, side = _fill(jc, monkeypatch, "1", _brain(remark=["note_1", "note_2"], fill=fill))
    assert "- finding_2: " in ASKS[0][1]
    txt = _text(jc / "outputs" / "issues-DRAFT.xlsx")
    assert txt.count("Not stated") >= 2 and "Not stated*" in txt            # the cell and its footnote
    rec = _rec(jc)
    fns = " ".join(str(f.get("footnote") or "") for f in rec["fields"])
    assert "Finding" in fns and "Note" not in fns.replace("Not stated", "")
    assert side["not_stated"] == ["finding"] or len(side["not_stated"]) == 1
    assert "1 Not stated" in r["result"] and "2 left blank (room for a remark)" in r["result"]


def test_a_field_that_was_not_asked_is_ignored(jc, monkeypatch):
    _issue(jc)
    r, side = _fill(jc, monkeypatch, "1", _brain(remark=["finding_1", "note_1", "not_a_field"]))
    assert side["blank_remarks"] == ["note_1"]
    assert side["values"]["finding_1"] == "Longer term than the standard"
    assert side["values"]["note_2"] == "Not stated"


@pytest.mark.parametrize("kw", [dict(remark_raises=True), dict(remark_text="no json at all, only words"), dict(remark_text='["note_1"]'),
                                dict(remark_text='{"remark": "note_1"}')])
def test_an_ask_that_fails_or_answers_another_shape_leaves_todays_file(jc, monkeypatch, kw):
    _issue(jc)
    r, side = _fill(jc, monkeypatch, "1", _brain(**kw))
    assert "blank_remarks" not in side and side["values"]["note_1"] == "Not stated"
    assert "left blank" not in r["result"] and "2 Not stated" in r["result"]
    assert "Not stated*" in _text(jc / "outputs" / "issues-DRAFT.xlsx")


def test_report_mode_changes_no_cell_and_names_what_would_be_blank(jc, monkeypatch):
    _issue(jc)
    _fill(jc, monkeypatch, "0", _brain(remark=["note_1", "note_2"]))
    zero = _cells(jc / "outputs" / "issues-DRAFT.xlsx")
    assert not ASKS                                                          # mode 0: no ask
    (jc / "outputs" / "issues-DRAFT.xlsx").unlink()
    (jc / "outputs" / "issues-DRAFT.review.json").unlink()
    r, side = _fill(jc, monkeypatch, "report", _brain(remark=["note_1", "note_2"]))
    assert len(ASKS) == 1
    assert _cells(jc / "outputs" / "issues-DRAFT.xlsx") == zero
    assert side["blank_remarks_report"] == ["note_1", "note_2"] and "blank_remarks" not in side
    assert "left blank" not in r["result"]


def test_the_default_is_report(jc, monkeypatch):
    assert job_chain.remark_mode({}) == "report" and job_chain.remark_mode({"CRISSA_FILL_REMARK_BLANK": "1"}) == "1"
    assert job_chain.remark_mode({"CRISSA_FILL_REMARK_BLANK": "0"}) == "0"
    _issue(jc)
    _r, side = _fill(jc, monkeypatch, None, _brain(remark=["note_1"]))
    assert len(ASKS) == 1 and side["blank_remarks_report"] == ["note_1"]


def test_no_ask_when_nothing_reads_not_stated(jc, monkeypatch):
    _issue(jc)
    full = {"clause_1": "A", "clause_2": "B", "finding_1": "C", "finding_2": "D", "note_1": "E", "note_2": "F"}
    _r, side = _fill(jc, monkeypatch, "1", _brain(remark=["note_1"], fill=full))
    assert not ASKS and "blank_remarks" not in side


def test_no_ask_for_a_compare_job(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_REMARK_BLANK", "1")
    ASKS.clear()
    (jc / "jobs").mkdir(exist_ok=True)
    job_chain._store("job-9", {"docs": DOCS, "sums": [], "values": {}})
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(remark=["x"], fill={}))
    args = {"jobs": [{"document": "a.xlsx"}, {"document": "b.xlsx"}], "compare": True, "deals": ["Deal A", "Deal B"], "output_name": "cmp"}
    assert job_chain.is_compare(args)
    try:
        job_chain.step_fill({"id": "job-9", "args": args})
    except Exception:  # noqa: BLE001  (a compare fill may stop for its own reasons in this fixture; the ask is the point)
        pass
    assert not ASKS


def test_more_than_sixty_fields_make_no_ask(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_REMARK_BLANK", "1")
    ASKS.clear()
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(remark=["f1"]))
    assert job_chain._remark_fields("job-9", _job()["args"], "issue.xlsx", None, ["f%d" % i for i in range(61)]) == []
    assert not ASKS


def test_a_docx_remark_placeholder_is_an_empty_run_and_the_paragraph_stays(jc, monkeypatch):
    # 12-23 (the foreman): only a TABLE ROW's cell can be left blank, so the remark sits in a table row of the document
    cell = lambda t: '<w:tc><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc>' % t
    row = lambda *c: '<w:tr>%s</w:tr>' % "".join(cell(x) for x in c)
    RL._docx(jc / "documents" / "memo.docx",
             '<w:p><w:r><w:t>Term: {{term}}</w:t></w:r></w:p><w:tbl>%s%s</w:tbl>' % (
                 row("Item", "Finding", "Remarks"), row("Renewal", "{{finding_a}}", "{{remarks}}")))
    _store(jc)
    monkeypatch.setenv("CRISSA_FILL_REMARK_BLANK", "1")
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(remark=["remarks"], fill={"term": "Five years", "finding_a": "five years"}))
    assert "remarks" in job_chain.table_fields("memo.docx", None)
    r = job_chain.step_fill(_job("memo.docx"))
    out = jc / "outputs" / "issues-DRAFT.docx"
    assert out.is_file(), r
    with zipfile.ZipFile(out) as z:
        xml = z.read("word/document.xml").decode()
    assert "{{" not in xml and '<w:tc><w:p><w:r><w:t /></w:r></w:p></w:tc>' in xml.replace(' xml:space="preserve"', "")   # the empty run, inside its cell
    assert "Not stated" not in xml
    assert "Term: Five years" in xml


# ---- 12-23 (the foreman): ONLY A TABLE ROW'S CELL CAN BE LEFT BLANK. Pacific Palms' 'roof_warranty_expiration' (a date the documents
# leave out on purpose) was named a remark by the brain and written empty in 3 of 3 runs where it was the only field asked.
def _issue_with_a_lone_field(h, name="issue.xlsx"):
    rows = [HEAD] + [[str(i), "Item %d" % i, "Standard position number %d of the firm" % i, "{{clause_%d}}" % i, "{{finding_%d}}" % i,
                      "{{note_%d}}" % i] for i in (1, 2)] + [[], ["Roof Warranty Expiration", "{{roof_warranty_expiration}}"]]
    RL._xlsx(h / "documents" / name, {"Issues": rows})
    return name


def test_the_table_fields_are_the_rows_cells_and_a_lone_field_is_not_one(jc):
    _issue_with_a_lone_field(jc)
    t = job_chain.table_fields("issue.xlsx", None)
    assert {"note_1", "note_2", "finding_1", "clause_2"} <= t and "roof_warranty_expiration" not in t


def test_a_lone_field_the_brain_names_a_remark_still_reads_not_stated(jc, monkeypatch):
    _issue_with_a_lone_field(jc)
    r, side = _fill(jc, monkeypatch, "1", _brain(remark=["note_1", "note_2", "roof_warranty_expiration"]))
    assert side.get("blank_remarks") == ["note_1", "note_2"]
    assert side["values"]["roof_warranty_expiration"] == job_chain.NOT_STATED
    assert all("roof_warranty_expiration" not in u for _s, u, _m in ASKS)          # it is never put to the brain


def test_no_ask_when_no_table_field_is_without_an_answer(jc, monkeypatch):
    _issue_with_a_lone_field(jc)
    fill = {"clause_1": "Clause B", "clause_2": "Clause C", "finding_1": "Longer", "finding_2": "Matches", "note_1": "five years", "note_2": "five years"}
    r, side = _fill(jc, monkeypatch, "1", _brain(remark=["roof_warranty_expiration"], fill=fill))
    assert not ASKS and not side.get("blank_remarks")
    assert side["values"]["roof_warranty_expiration"] == job_chain.NOT_STATED


def test_the_writer_cannot_be_told_by_an_argument_to_write_empty(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")
    _issue(jc)
    o = RL._bridge("fill_template", {"template_path": str(jc / "documents" / "issue.xlsx"), "output_name": "x",
                                     "values": {"clause_1": "A", "note_1": "", "blank_ok": ["note_1"], "allow_blank": True}})
    assert "Wrote" not in o and "Nothing written" in o, o


def test_an_empty_field_that_is_not_a_blank_remark_is_treated_as_today(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")
    _issue(jc)
    vals = {"clause_1": "A", "clause_2": "B", "finding_1": "C", "finding_2": "D", "note_1": "E", "note_2": "F"}
    o = RL._bridge("fill_template", {"template_path": str(jc / "documents" / "issue.xlsx"), "output_name": "y", "values": dict(vals, note_2="")})
    assert "Nothing written" in o and "note_2" in o
    assert template_fill._BLANK_OK["set"] is None
    o = RL._bridge("fill_template", {"template_path": str(jc / "documents" / "issue.xlsx"), "output_name": "z", "values": vals})
    assert "Wrote" in o
    rec = _rec(jc, "z-DRAFT.review.json")
    rec["fields"] = [dict(x) for x in rec["fields"]]
    for x in rec["fields"]:
        if x["name"] == "note_2":
            x["value"] = ""                                                  # emptied by hand, with no 'left blank' source
    (jc / "outputs" / "z-DRAFT.review.json").write_text(json.dumps(rec))
    res = RL._bridge("review_deliverable", {"deliverable": "z-DRAFT.xlsx"})
    assert "LEFT BLANK" not in res and "note_2" in res                     # an empty value with no 'left blank' source is a plain text row, as before
    assert "PLACEHOLDER" not in res and "NOT TRACED" not in res.replace("NOT TRACED: the file", "")      # (27 Dec) the nothing-traced reason of a words-only list is its own


# ---- the foreman's additions (12-23 13:1x), from rehearsal rb23-law-2: three FINDINGS and the memo's Recommendation came out blank
def test_a_field_the_fill_answered_and_the_source_check_dropped_is_never_asked(jc, monkeypatch):
    """finding_3 had a value; the source check found no source for its figures and made it Not stated. That is a missing FACT:
    it is not put to the remark ask and it stays Not stated even when the stand-in names it."""
    _issue(jc)

    def drop(d, values, fields, head, cmp_, args, jid):
        values = dict(values, finding_1="Not stated")
        return values, {}, ["finding 1 ($216,000)"]
    monkeypatch.setattr(job_chain, "source_check_on", lambda: True)
    monkeypatch.setattr(job_chain, "_trace_and_repair", drop)
    r, side = _fill(jc, monkeypatch, "1", _brain(remark=["finding_1", "note_1", "note_2"]))
    assert "finding_1" not in ASKS[0][1] and "note_1" in ASKS[0][1]
    assert side["blank_remarks"] == ["note_1", "note_2"]
    assert side["values"]["finding_1"] == "Not stated"


def test_the_ask_says_a_remark_is_optional_and_names_what_a_document_needs():
    """Six rehearsals 12-23: the first wording let the brain sort a Finding and a memo's Recommendation as remarks."""
    s = job_chain.REMARK_SYSTEM
    for w in ("optional", "reads complete with that field empty", "a finding", "a recommendation", "a summary", "When unsure, leave the field out."):
        assert w in s, w
