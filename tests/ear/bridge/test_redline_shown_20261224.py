"""12-24 (build 31, N4): the other side's tracked changes SHOWN to the fill. The fault: a returned Word draft was read 'as accepted' and the
fill was told only a count, so a struck clause read as never there and 'the other side's change' came back 'not found'.
1. THE READER (local_docs.docx_redline): the tracked changes and comments of a .docx as data, in the document's order.
2. THE JOB ROAD (CRISSA_JOB_REDLINE, report | 1 | 0): the fill's ask carries one block per file with changes; the face line says so.
3. THE REVIEW: a clause struck out whole is a place a row can cite (review_call.struck_units). Invented text only; no brain."""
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

import test_law_not_stated_20261224 as NS  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from test_law_quote_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, local_docs, review_call  # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
D1, D2 = "2026-12-09T16:42:00Z", "2026-12-10T09:20:00Z"


def _p(*parts, mark=""):
    return "<w:p>%s%s</w:p>" % (("<w:pPr><w:rPr>%s</w:rPr></w:pPr>" % mark) if mark else "", "".join(parts))


def _r(t):
    return '<w:r><w:t xml:space="preserve">%s</w:t></w:r>' % t


def _ins(t, who="Brand", d=D1, i=1):
    return '<w:ins w:id="%d" w:author="%s" w:date="%s"><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:ins>' % (i, who, d, t)


def _del(t, who="Brand", d=D1, i=2):
    return '<w:del w:id="%d" w:author="%s" w:date="%s"><w:r><w:delText xml:space="preserve">%s</w:delText></w:r></w:del>' % (i, who, d, t)


def _docx(path: Path, body: str, comments: str = "") -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (W, body))
        if comments:
            z.writestr("word/comments.xml", '<?xml version="1.0"?><w:comments xmlns:w="%s">%s</w:comments>' % (W, comments))
    return path


def _comment(i, who, t, d=D1):
    return '<w:comment w:id="%d" w:author="%s" w:date="%s"><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:comment>' % (i, who, d, t)


def _marked(path: Path) -> Path:
    """An invented form: an insertion, a deletion, a clause struck out whole (heading and text, the paragraph marks deleted too), a whole
    new clause, a move, a comment on the struck clause, a nested change, a second author."""
    body = "".join([
        _p(_r("Effective Date: "), _del("7 December"), _ins("14 December"), _r(" 2026.")),
        _p(_r("1. Terms")),
        _p(_r("1.1 The term is "), _del("five (5)"), _ins("two (2)"), _r(" years.")),
        _p('<w:commentRangeStart w:id="0"/>', _del("2. Notice", i=3), mark='<w:del w:id="30" w:author="Brand" w:date="%s"/>' % D1),
        _p(_del("2.1 Either party may end this on thirty (30) days notice.", i=4), '<w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r>',
           mark='<w:del w:id="31" w:author="Brand" w:date="%s"/>' % D1),
        _p(_ins("2.2 A new clause the other side wrote.", i=5), mark='<w:ins w:id="32" w:author="Brand" w:date="%s"/>' % D1),
        _p(_r("3. Law")),
        _p(_r("3.1 Governed by "), _del("Westmark", who="Brand", i=6), _ins("Easton", who="Second Person", d=D2, i=7), _r(".")),
        _p(_r("3.2 Words "),
           '<w:moveFrom w:id="8" w:author="Brand" w:date="%s"><w:r><w:delText>moved away</w:delText></w:r></w:moveFrom>' % D1, _r(" stay.")),
        _p(_r("3.3 Words "),
           '<w:moveTo w:id="9" w:author="Brand" w:date="%s"><w:r><w:t>moved away</w:t></w:r></w:moveTo>' % D1, _r(" arrive.")),
        _p(_r("3.4 Kept "),
           '<w:ins w:id="10" w:author="First" w:date="%s"><w:del w:id="11" w:author="Second Person" w:date="%s"><w:r><w:delText>then taken out</w:delText></w:r></w:del></w:ins>' % (D1, D2),
           _r(" end.")),
    ])
    return _docx(path, body, _comment(0, "Second Person", "Please push back on this one.", D2))


def test_the_reader_lists_every_change_in_the_documents_order_with_its_clause(tmp_path):
    r = local_docs.docx_redline(_marked(tmp_path / "nda.docx"))
    got = [(c["kind"], c["text"], c["author"], c["date"], c["clause"], c["whole"]) for c in r["changes"]]
    assert got == [
        ("deleted", "7 December", "Brand", D1, "", False), ("inserted", "14 December", "Brand", D1, "", False),
        ("deleted", "five (5)", "Brand", D1, "1.1", False), ("inserted", "two (2)", "Brand", D1, "1.1", False),
        ("deleted", "2. Notice", "Brand", D1, "2", True),                     # a struck clause with no line in the accepted text: its own number
        ("deleted", "2.1 Either party may end this on thirty (30) days notice.", "Brand", D1, "2.1", True),
        ("inserted", "2.2 A new clause the other side wrote.", "Brand", D1, "2.2", True),
        ("deleted", "Westmark", "Brand", D1, "3.1", False), ("inserted", "Easton", "Second Person", D2, "3.1", False),
        ("moved_out", "moved away", "Brand", D1, "3.2", False), ("moved_in", "moved away", "Brand", D1, "3.3", False),
        ("deleted", "then taken out", "Second Person", D2, "3.4", False),
    ]
    assert [c["n"] for c in r["changes"]] == list(range(1, 13))
    assert r["changes"][0]["at"] == "Effective Date: 14 December 2026."          # a mark above the first numbered line says where it is
    assert r["changes"][-1]["within"] == "inserted by First"                      # a mark inside another mark names the outer one
    assert [c["within"] for c in r["changes"][:-1]] == [""] * 11


def test_a_struck_clause_is_listed_as_struck_with_its_line_as_the_original_reads_it(tmp_path):
    r = local_docs.docx_redline(_marked(tmp_path / "nda.docx"))
    assert [(s["clause"], s["line"]) for s in r["struck"]] == [("2", "2. Notice"), ("2.1", "2.1 Either party may end this on thirty (30) days notice.")]
    assert r["struck"][0]["author"] == "Brand" and r["struck"][0]["date"] == D1
    acc, _m = local_docs.read_docx(tmp_path / "nda.docx")
    assert "thirty (30)" not in acc and "2.2 A new clause" in acc                  # the accepted text has no line for them, as before


def test_a_comment_is_listed_with_the_words_it_is_attached_to_and_its_clause(tmp_path):
    r = local_docs.docx_redline(_marked(tmp_path / "nda.docx"))
    assert r["comments"] == [{"n": 1, "author": "Second Person", "date": D2, "text": "Please push back on this one.",
                              "on": "2. Notice 2.1 Either party may end this on thirty (30) days notice.", "clause": "2"}]


def test_a_file_with_no_mark_and_a_file_that_is_not_a_word_file_give_nothing(tmp_path):
    clean = _docx(tmp_path / "c.docx", _p(_r("1. Terms")) + _p(_r("1.1 Nothing marked.")))
    assert local_docs.docx_redline(clean) == {"changes": [], "comments": [], "struck": []}
    bad = tmp_path / "x.docx"
    bad.write_bytes(b"not a zip")
    assert local_docs.docx_redline(bad) == {"changes": [], "comments": [], "struck": []}


def test_a_numbered_list_gives_the_clause_number_word_shows(tmp_path):
    num = ('<?xml version="1.0"?><w:numbering xmlns:w="%s"><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
           '<w:numFmt w:val="decimal"/><w:lvlText w:val="%%1."/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>' % W)
    numpr = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>%s</w:pPr>'
    body = ("<w:p>%s%s</w:p>" % (numpr % "", _r("Parties"))
            + "<w:p>%s%s</w:p>" % (numpr % "", _r("Term of ") + _del("five") + _ins("two") + _r(" years")))
    p = tmp_path / "n.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (W, body))
        z.writestr("word/numbering.xml", num)
    acc, _m = local_docs.read_docx(p)
    assert "2. Term of two years" in acc
    assert [c["clause"] for c in local_docs.docx_redline(p)["changes"]] == ["2", "2"]      # the same number the job road reads it under


# ------------------------------------------------------------------ the block, the face line, the ask
def test_the_block_states_what_it_is_then_one_exact_line_a_change(tmp_path):
    lines, got = helpers_call.redline_lines("nda.docx", local_docs.docx_redline(_marked(tmp_path / "nda.docx")))
    assert lines[0].startswith("TRACKED CHANGES IN nda.docx (the file's own record. The text of this document elsewhere in this ask is read with every change accepted.")
    assert lines[3] == '3. [clause 1.1] DELETED, Brand (%s): "five (5)"' % D1
    assert lines[5] == '5. [clause 2] DELETED (the whole line is struck out; it is not in the accepted text), Brand (%s): "2. Notice"' % D1
    assert lines[7] == '7. [clause 2.2] INSERTED (a whole new line), Brand (%s): "2.2 A new clause the other side wrote."' % D1
    assert lines[1] == '1. [the paragraph that starts "Effective Date: 14 December 2026."] DELETED, Brand (%s): "7 December"' % D1
    assert lines[-1] == ('COMMENT 1 at clause 2, Second Person (%s) on the words "2. Notice 2.1 Either party may end this on thirty (30) days '
                         'notice.": "Please push back on this one."' % D2)
    assert any("(inside a change recorded as: inserted by First)" in ln for ln in lines)
    assert got == {"changes": 12, "changes_all": 12, "comments": 1, "comments_all": 1}


def test_a_long_list_is_cut_at_a_line_end_the_cut_is_said_and_comments_are_kept(tmp_path):
    body = "".join(_p(_r("%d. Clause" % i), _del("old words number %d" % i, i=i), _ins("new words number %d" % i, i=i + 500)) for i in range(1, 200))
    p = _docx(tmp_path / "big.docx", body, _comment(0, "A", "keep this one"))
    rl = local_docs.docx_redline(p)
    lines, got = helpers_call.redline_lines("big.docx", rl, limit=3000)
    assert sum(len(x) + 1 for x in lines) <= 3000 + 200 and got["changes"] < got["changes_all"] == 398
    assert lines[-2].startswith("[cut: ") and lines[-1].startswith("COMMENT 1")
    assert "%d further changes" % (398 - got["changes"]) in lines[-2]
    assert helpers_call.REDLINE_MAX == 6000


def test_the_face_line_says_the_changes_were_listed_only_when_they_were():
    ra = {"changes": 22, "comments": 2}
    assert helpers_call.read_as_line("n.docx", ra) == "n.docx: read as accepted; 22 tracked changes, 2 comments not shown."      # of before
    shown = dict(ra, redline="x", redline_shown=True, listed={"changes": 22, "changes_all": 22, "comments": 2, "comments_all": 2})
    assert helpers_call.read_as_line("n.docx", shown) == "n.docx: read as accepted; its 22 tracked changes and 2 comments were listed for the fill."
    cut = dict(shown, listed={"changes": 20, "changes_all": 22, "comments": 2, "comments_all": 2}, footnotes=1)
    assert helpers_call.read_as_line("n.docx", cut) == ("n.docx: read as accepted; its 22 tracked changes and 2 comments were listed for the fill "
                                                        "(2 of them cut for length). 1 footnote not shown.")


def test_the_ask_text_is_returned_to_the_character_when_no_file_has_a_listed_change():
    d = {"docs": [{"file": "a.docx", "facts": [], "read_as": {"changes": 3}}, {"file": "b.xlsx", "facts": []}]}
    assert helpers_call.redline_into("WORDS", d) == "WORDS" and helpers_call.redline_into("", d) == "" and helpers_call.redline_into("", {}) == ""
    d["docs"][0]["read_as"].update(redline="BLOCK", redline_shown=True)
    assert helpers_call.redline_into("WORDS", d) == "WORDS\n\nBLOCK" and helpers_call.redline_into("", d) == "BLOCK"


def test_the_switch_reads_report_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_JOB_REDLINE", raising=False)
    assert local_docs.redline_mode() == "report"
    for v, want in (("1", "1"), ("on", "1"), ("0", "0"), ("off", "0"), ("report", "report"), ("junk", "report")):
        assert local_docs.redline_mode({"CRISSA_JOB_REDLINE": v}) == want


# ------------------------------------------------------------------ the job road, end to end
def _struck_msa(path: Path) -> None:
    """The invented contract with clause 7.4 changed (five years struck, two written in) and clause 9.1 struck out whole."""
    def p(ln):
        if ln.startswith("7.4 "):
            return _p(_r("7.4 This clause continues for "), _del("five (5)", who="Other side"), _ins("two (2)", who="Other side"), _r(" years after this Agreement ends."))
        if ln.startswith("9.1 "):
            return _p(_del(ln, who="Other side", i=40), mark='<w:del w:id="41" w:author="Other side" w:date="%s"/>' % D1)
        return _p(_r(ln))
    _docx(path, "".join(p(ln) for ln in NS.MSA), _comment(0, "Other side", "Our policy is two years."))


def _ask_of(jc, monkeypatch, mode, make=LQ._redline):
    if mode is None:
        monkeypatch.delenv("CRISSA_JOB_REDLINE", raising=False)
    else:
        monkeypatch.setenv("CRISSA_JOB_REDLINE", mode)
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    LQ._issues(jc)
    d = jc / "documents"
    make(d / "msa.docx")
    asks: list = []
    monkeypatch.setattr(helpers_call, "ask_brain", LQ._law_brain(d, asks, LQ._values()))
    jid, st = _run({"jobs": [{"document": "msa.docx", "brief": "terms"}], "template": "issues.xlsx", "output_name": "il"})
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    return asks[0], side, st


def test_at_one_the_fill_is_shown_the_list_and_the_face_line_says_so(jc, monkeypatch):
    (s, u, mt), side, st = _ask_of(jc, monkeypatch, "1")
    assert "TRACKED CHANGES IN msa.docx" in u
    assert '[clause 7.4] DELETED, Other side: "five (5)"' in u and '[clause 7.4] INSERTED, Other side: "two (2)"' in u
    assert 'COMMENT 1, Other side: "Our policy is two years."' in u
    assert u.index(job_chain.WORDS_HEAD) < u.index("TRACKED CHANGES IN")
    msa = next(x for x in side["docs"] if x["file"] == "msa.docx")
    line = "msa.docx: read as accepted; its 2 tracked changes and 1 comment were listed for the fill."
    assert msa["read_as"]["redline_shown"] is True and line in " ".join(t for _p2, t in review_call._xlsx_cells(jc / "outputs" / side["written"]["name"]))
    assert line in st["steps"][-1]["result"]


def test_at_report_and_at_zero_the_ask_is_the_ask_of_before_to_the_character(jc, monkeypatch):
    (s0, u0, _m0), side0, _st = _ask_of(jc, monkeypatch, "0")
    (sr, ur, _mr), sider, _st2 = _ask_of(jc, monkeypatch, "report")
    assert "TRACKED CHANGES" not in u0 and "TRACKED CHANGES" not in ur
    assert (s0, u0) == (sr, ur)
    msa = next(x for x in side0["docs"] if x["file"] == "msa.docx")
    assert msa["read_as"] == {"changes": 2, "comments": 1}                              # the record of before: counts only
    assert next(x for x in sider["docs"] if x["file"] == "msa.docx")["read_as"] == {"changes": 2, "comments": 1}


def test_a_word_file_with_no_tracked_change_has_the_same_ask_at_every_value(jc, monkeypatch):
    def clean(path):
        RL._docx(path, "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    asks = [_ask_of(jc, monkeypatch, m, make=clean)[0][:2] for m in ("0", "report", "1", None)]
    assert asks[0] == asks[1] == asks[2] == asks[3] and "TRACKED CHANGES" not in asks[0][1]


def test_a_spreadsheet_job_never_asks_for_a_list(tmp_path, monkeypatch):
    x = tmp_path / "f.xlsx"
    RL._xlsx(x, {"Sheet1": [["a", "b"], [1, 2]]})
    monkeypatch.setenv("CRISSA_JOB_REDLINE", "1")
    assert helpers_call.read_as_of(x) == {} and review_call.struck_units(x) == []
    assert helpers_call.redline_into("W", {"docs": [{"file": "f.xlsx", "facts": []}]}) == "W"


# ------------------------------------------------------------------ the struck clause stays findable, in the reader and the review
def test_the_review_cites_a_struck_clause_at_one_notes_it_at_report_and_has_nothing_at_zero(tmp_path, monkeypatch):
    p = tmp_path / "msa.docx"
    _struck_msa(p)
    monkeypatch.setenv("CRISSA_JOB_REDLINE", "1")
    u = review_call.struck_units(p)
    assert len(u) == 1 and u[0]["place"] == "struck clause 9.1" and u[0]["struck"] is True
    assert u[0]["text"].startswith("9.1 ") and u[0]["file"] == "msa.docx"
    assert review_call.clause_heads(u)["msa.docx"]["9.1"]["place"] == "struck clause 9.1"          # the clause number is a line of a document read
    monkeypatch.setenv("CRISSA_JOB_REDLINE", "report")
    notes: list = []
    assert review_call.struck_units(p, notes) == [] and notes == ["msa.docx: 1 struck line would be traced to the original reading (report only)"]
    monkeypatch.setenv("CRISSA_JOB_REDLINE", "0")
    assert review_call.struck_units(p, notes) == [] and len(notes) == 1
    monkeypatch.setenv("CRISSA_JOB_REDLINE", "1")
    monkeypatch.setenv("CRISSA_DOCX_MARKS", "0")
    assert review_call.struck_units(p) == []                                                       # the word reader's own switch off: nothing


def test_a_kept_clause_that_lost_words_is_not_a_struck_place(tmp_path, monkeypatch):
    p = tmp_path / "msa.docx"
    _struck_msa(p)
    monkeypatch.setenv("CRISSA_JOB_REDLINE", "1")
    assert all("7.4" not in u["place"] and "five" not in u["text"] for u in review_call.struck_units(p))


def test_the_sources_of_a_review_carry_the_struck_line_only_at_one(tmp_path, monkeypatch):
    p = tmp_path / "msa.docx"
    _struck_msa(p)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    for mode, want in (("1", ["struck clause 9.1"]), ("report", []), ("0", [])):
        monkeypatch.setenv("CRISSA_JOB_REDLINE", mode)
        units, notes = review_call.source_units([{"path": str(p)}], roots=[tmp_path])
        assert [u["place"] for u in units if u.get("struck")] == want, (mode, notes)
        assert all("9.1 " not in u["text"] for u in units if not u.get("struck"))                  # the accepted reading is the same in all


def test_the_reader_can_cite_a_struck_clause_at_one_and_not_at_zero(law, monkeypatch):
    _struck_msa(law / "msa.docx")
    q91 = next(ln for ln in NS.MSA if ln.startswith("9.1 "))
    facts = [{"fact": "Clause reference for data safeguards", "figure": "9.1", "place": "struck clause 9.1", "quote": q91}]
    for mode in ("1", "0"):
        monkeypatch.setenv("CRISSA_JOB_REDLINE", mode)
        r = LQ._one(law, facts, quotes=False)
        got = [f["fact"] for f in r["facts"]]
        assert (got == ["Clause reference for data safeguards"]) is (mode == "1"), (mode, r["unverified"])
