"""12-24 (build 31, R2 comment-quote). The fault (found by the replay of 32 stored cases in 9 runs, r31eAm-nda-1..6 and r31eBm-nda-1..3):
a memo field that TRULY quotes a Word comment (or a tracked change) of a document the job read was held as MISQUOTE, because comments and
the struck or inserted words are not in the text units the quotation proof reads (the file is read with every change accepted).
THE CURE under test: words between quotation marks that are letter for letter the words of a comment, or of a tracked change, that was
LISTED for the job (the record's read_as line says so) are proved, and the record says where; they are never proved against a clause
number (a row that cites a clause and quotes only a comment is still NO QUOTE). A quotation in neither the text nor the listing stays
MISQUOTE. The comment words below are COPIED from the stored r31eBm-nda-1 memo record (invented demo matter; the one clause number there, 4.3, is 7.3 here so it is a clause of the test's own contract); a test reads no folder."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_not_stated_20261224 as NS  # noqa: E402
import test_memo_rows_20261224 as MR  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import review_call  # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
C1 = "Our company policy is two years for every NDA. We could accept three (3) years here if the Residuals wording in clause 7.3 stays as marked."
C2 = "Tobias - on the 3 December call they told us this clause would stay. We did not agree to drop it. Please push back."
STRUCK = "The Recipient may share it with its advisers without notice."
LISTED = ["msa.docx: read as accepted; its 3 tracked changes and 2 comments were listed for the fill."]


def _write(path: Path, body_for, comments: list) -> None:
    cm = "".join('<w:comment w:id="%d" w:author="Other side"><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:comment>' % (i, t) for i, t in enumerate(comments))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (
            W, "".join(body_for(ln) for ln in NS.MSA)))
        z.writestr("word/comments.xml", '<?xml version="1.0"?><w:comments xmlns:w="%s">%s</w:comments>' % (W, cm))


def _redline(path: Path) -> None:
    """The invented contract: 7.1 has a struck sentence, 7.4 has five (5) struck and two (2) written in; two comments."""
    def p(ln):
        if ln.startswith("7.1 "):
            return ('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r><w:del w:id="3" w:author="Other side"><w:r><w:delText xml:space="preserve"> %s</w:delText>'
                    '</w:r></w:del></w:p>' % (ln, STRUCK))
        if ln.startswith("7.4 "):
            return ('<w:p><w:commentRangeStart w:id="0"/><w:r><w:t xml:space="preserve">7.4 This clause continues for </w:t></w:r>'
                    '<w:del w:id="1" w:author="Other side"><w:r><w:delText>five (5)</w:delText></w:r></w:del>'
                    '<w:ins w:id="2" w:author="Other side"><w:r><w:t>two (2)</w:t></w:r></w:ins>'
                    '<w:r><w:t xml:space="preserve"> years after this Agreement ends.</w:t></w:r><w:commentRangeEnd w:id="0"/>'
                    '<w:r><w:commentReference w:id="0"/></w:r></w:p>')
        return "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln
    _write(path, p, [C1, C2])


def _memo(home, listed=True, **fields):
    d = NS._law(home)
    _redline(d / "msa.docx")
    rec, draft = MR._memo_record(home, **fields)
    if listed:
        rec["read_as"] = list(LISTED)
    return rec, draft


def _kinds(res):
    """The quotation kinds the check names, held (armed) or only reported."""
    return sorted((w["kind"], w["field"]) for w in res.get("why") or [] if w.get("kind") in review_call.QUOTE_KINDS) or \
        sorted((r["kind"], r["field"]) for r in res.get("quote_reasons") or [])


def _armed(monkeypatch, quote="1"):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", quote)
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")


COMMENTS = 'Comment 1 at clause 7.4 (Other side): "%s" Comment 2 at clause 7 (Other side): "%s"' % (C1, C2)


def test_a_true_quotation_of_a_listed_comment_is_proved_and_the_record_says_where(home, monkeypatch):
    _armed(monkeypatch)
    res = NS._check(home, *_memo(home, comments_in_document=COMMENTS))
    assert [k for k in _kinds(res) if k[0] == "MISQUOTE"] == [], res["flags"]
    assert [f for f in res["flags"] if f.split(":")[0] in review_call.QUOTE_KINDS] == [], res["flags"]     # nothing held for a quotation
    assert res["quote_seen"]["from_marks"] == [{"field": "comments_in_document", "where": "a comment in msa.docx"},
                                               {"field": "comments_in_document", "where": "a comment in msa.docx"}]


def test_a_one_word_off_quotation_of_the_comment_is_still_a_misquote(home, monkeypatch):
    _armed(monkeypatch)
    off = COMMENTS.replace("two years for every NDA", "two years for each NDA")
    res = NS._check(home, *_memo(home, comments_in_document=off))
    assert _kinds(res) == [("MISQUOTE", "comments_in_document")], res["flags"]
    assert len(res["quote_seen"]["from_marks"]) == 1 and [f.split(":")[0] for f in res["flags"]] == ["MISQUOTE"]


def test_a_struck_sentence_quoted_as_struck_and_an_inserted_one_are_proved(home, monkeypatch):
    _armed(monkeypatch)
    res = NS._check(home, *_memo(home, struck_words='Clause 7.1 first read "%s" and the other side took it out.' % STRUCK,
                                 inserted_words='Clause 7.4: the other side wrote in "two (2)" years.'))
    assert [k for k in _kinds(res) if k[0] in ("MISQUOTE", "QUOTE OF TEXT NOT READ")] == [], res["flags"]
    wh = sorted((e["field"], e["where"]) for e in res["quote_seen"]["from_marks"])
    assert wh == [("struck_words", "a tracked change in msa.docx")]        # the inserted words are in the accepted text: proved at clause 7.4 itself


def test_words_that_were_not_listed_for_the_job_are_not_proved(home, monkeypatch):
    """The brain was never shown them (report mode, or none read): a match would be luck, so it stays a MISQUOTE."""
    _armed(monkeypatch)
    res = NS._check(home, *_memo(home, listed=False, comments_in_document=COMMENTS))
    assert _kinds(res) == [("MISQUOTE", "comments_in_document")] * 2 and "from_marks" not in res["quote_seen"]


def test_a_quotation_in_neither_the_text_nor_the_listing_stays_a_misquote(home, monkeypatch):
    _armed(monkeypatch)
    res = NS._check(home, *_memo(home, invented='Clause 7.4 says "the other side will accept four years for every NDA".'))
    assert _kinds(res) == [("MISQUOTE", "invented")]


def test_a_table_row_that_cites_a_clause_and_quotes_only_a_comment_is_still_no_quote(home, monkeypatch):
    _armed(monkeypatch)
    d = NS._law(home)
    _redline(d / "msa.docx")
    fields = NS._fields(finding_8={"value": 'Does not meet. The other side commented "%s" on this clause.' % C1})
    rec, draft = NS._record(home, fields)
    rec["read_as"] = list(LISTED)
    res = NS._check(home, rec, draft)
    mine = [k for k in _kinds(res) if k[1] == "finding_8"]
    assert mine == [("NO QUOTE", "finding_8")], res["flags"]                       # not a MISQUOTE, and the comment is no quotation of the clause
    assert res["quote_seen"]["from_marks"] == [{"field": "finding_8", "where": "a comment in msa.docx"}]


def test_a_comment_cut_from_the_listing_for_length_is_not_a_listed_one(home, monkeypatch):
    """The listing keeps comments up to a third of its block (helpers_call.redline_lines); a comment beyond it was never shown."""
    _armed(monkeypatch)
    d = NS._law(home)
    long_words = [("Comment number %d of the other side, a long one: " % i) + ("the other side repeats its point about clause 7 here; " * 17)
                  for i in range(4)]
    _write(d / "msa.docx", lambda ln: "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln, long_words)
    rec, draft = MR._memo_record(home, first='Clause 7.4: "%s"' % long_words[0][:150], last='Clause 7.4: "%s"' % long_words[3][:150])
    rec["read_as"] = ["msa.docx: read as accepted; its 4 comments were listed for the fill (2 of them cut for length)."]
    res = NS._check(home, rec, draft)
    assert _kinds(res) == [("MISQUOTE", "last")], res["flags"]                      # the first was listed, the last was cut away
    assert [e["field"] for e in res["quote_seen"]["from_marks"]] == ["first"]
