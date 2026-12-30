"""b31 J7: read_document reads on in a Word / text file by part, and says what a Word mark-up holds (tracked changes, comments, footnotes)."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pytest  # noqa: E402

from crissa_bridge import local_docs  # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _para(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def _docx(path: Path, body: str, extra: dict | None = None) -> Path:
    doc = f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return path


@pytest.fixture(autouse=True)
def _user(monkeypatch):
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    local_docs.note_asker("bau", True)
    yield
    local_docs.note_asker(None, False)


def _long_docx(tmp_path, n=120):
    body = "".join(_para(f"Clause {i}. " + ("The Supplier shall perform the services. " * 4)) for i in range(1, n + 1))
    return _docx(tmp_path / "msa.docx", body)


def test_long_word_file_reads_on_by_part(tmp_path):
    p = _long_docx(tmp_path)
    r1 = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "Clause 1." in r1 and "Clause 120." not in r1
    assert "part 1 of" in r1.lower() and "part=2" in r1
    total = int(r1.lower().split("part 1 of ")[1].split()[0].rstrip("].,)"))
    assert total >= 2
    seen = ""
    for n in range(1, total + 1):
        r = local_docs.run("read_document", {"path": str(p), "part": n}, roots=[tmp_path])
        assert f"part {n} of {total}" in r.lower()
        assert len(r) <= local_docs.HARD_MAX_CHARS
        seen += r
    assert "Clause 120." in seen                       # the last clause is reachable
    assert "Clause 60." in seen
    last = local_docs.run("read_document", {"path": str(p), "part": total}, roots=[tmp_path])
    assert "last part" in last.lower() and "part=" not in last.lower().split("last part")[1][:40]


def test_parts_join_back_to_the_whole_text(tmp_path):
    p = _long_docx(tmp_path)
    whole, _ = local_docs.extract_document_text(p)
    parts = local_docs.split_parts(whole, local_docs.PART_CHARS)
    assert "".join(parts) == whole and len(parts) >= 2
    assert all(len(x) <= local_docs.PART_CHARS for x in parts)


def test_text_and_markdown_files_read_on_too(tmp_path):
    t = tmp_path / "notes.txt"
    t.write_text("\n".join(f"line {i} " + "x" * 60 for i in range(1, 400)), encoding="utf-8")
    r = local_docs.run("read_document", {"path": str(t), "part": 2}, roots=[tmp_path])
    assert "part 2 of" in r.lower() and "line 1 " not in r
    m = tmp_path / "n.md"
    m.write_text("# T\n" + "word " * 5000, encoding="utf-8")
    assert "part=2" in local_docs.run("read_document", {"path": str(m)}, roots=[tmp_path])


def test_part_out_of_range_says_how_many(tmp_path):
    p = _long_docx(tmp_path)
    r = local_docs.run("read_document", {"path": str(p), "part": 99}, roots=[tmp_path])
    assert "no part 99" in r.lower() and "parts" in r.lower()


def test_short_file_has_no_part_notice(tmp_path):
    p = _docx(tmp_path / "s.docx", _para("Hello there."))
    r = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "Hello there." in r and "part 1 of" not in r.lower()


def test_kill_switch_gives_todays_cut(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DOC_PARTS", "0")
    p = _long_docx(tmp_path)
    r = local_docs.run("read_document", {"path": str(p), "part": 2}, roots=[tmp_path])
    assert "Clause 1." in r and "truncated" in r and "part 1 of" not in r.lower()


def test_office_and_user_rules_unchanged(tmp_path):
    p = _long_docx(tmp_path)
    local_docs.note_asker("guest", False)
    r = local_docs.run("read_document", {"path": str(p), "part": 2}, roots=[tmp_path])
    assert "works only for the person" in r


# ---- tracked changes, comments, footnotes ---------------------------------------------------------------------------------------
REDLINE = (
    '<w:p><w:r><w:t xml:space="preserve">The fee is </w:t></w:r>'
    '<w:ins w:id="1" w:author="Vendor"><w:r><w:t>$12,000</w:t></w:r></w:ins>'
    '<w:del w:id="2" w:author="Vendor"><w:r><w:delText>$10,000</w:delText></w:r></w:del>'
    '<w:r><w:t xml:space="preserve"> a year.</w:t></w:r></w:p>'
    '<w:p><w:del w:id="3" w:author="Vendor"><w:r><w:delText>Either party may terminate.</w:delText></w:r></w:del></w:p>'
    '<w:p><w:r><w:t>Survival applies.</w:t></w:r><w:commentRangeStart w:id="0"/><w:r><w:commentReference w:id="0"/></w:r>'
    '<w:r><w:footnoteReference w:id="2"/></w:r></w:p>'
)
COMMENTS = (f'<?xml version="1.0"?><w:comments xmlns:w="{W}">'
            '<w:comment w:id="0" w:author="Priya"><w:p><w:r><w:t>Residuals clause is one-way; push back.</w:t></w:r></w:p></w:comment>'
            '<w:comment w:id="1" w:author="Sam"><w:p><w:r><w:t>Check the survival period.</w:t></w:r></w:p></w:comment></w:comments>')
FOOTNOTES = (f'<?xml version="1.0"?><w:footnotes xmlns:w="{W}">'
             '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
             '<w:footnote w:id="2"><w:p><w:r><w:t>Survival is five years under the playbook.</w:t></w:r></w:p></w:footnote></w:footnotes>')


def _redline(tmp_path):
    return _docx(tmp_path / "nda.docx", REDLINE, {"word/comments.xml": COMMENTS, "word/footnotes.xml": FOOTNOTES})


def test_tracked_changes_are_stated_as_a_fact(tmp_path):
    r = local_docs.run("read_document", {"path": str(_redline(tmp_path))}, roots=[tmp_path])
    low = r.lower()
    assert "1 insertion" in low and "2 deletion" in low and "2 comment" in low and "1 footnote" in low
    assert "all changes accepted" in low and "changes=original" in low
    assert "$12,000" in r and "$10,000" not in r and "Either party may terminate" not in r


def test_original_reading_restores_deleted_and_drops_inserted(tmp_path):
    r = local_docs.run("read_document", {"path": str(_redline(tmp_path)), "changes": "original"}, roots=[tmp_path])
    assert "$10,000" in r and "Either party may terminate." in r and "$12,000" not in r
    assert "before the changes" in r.lower()


def test_comments_and_footnotes_are_readable(tmp_path):
    r = local_docs.run("read_document", {"path": str(_redline(tmp_path))}, roots=[tmp_path])
    assert "Residuals clause is one-way" in r and "Priya" in r and "Check the survival period" in r
    assert "Survival is five years under the playbook." in r


def test_plain_word_file_says_nothing_about_changes(tmp_path):
    p = _docx(tmp_path / "p.docx", _para("Plain."))
    r = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "tracked" not in r.lower() and "comment" not in r.lower()


def test_list_only_names_the_marks(tmp_path):
    r = local_docs.run("read_document", {"path": str(_redline(tmp_path)), "list_only": True}, roots=[tmp_path])
    assert "tracked changes" in r.lower() and "2 comment" in r.lower()


def test_marks_kill_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DOCX_MARKS", "0")
    r = local_docs.run("read_document", {"path": str(_redline(tmp_path))}, roots=[tmp_path])
    assert "tracked" not in r.lower() and "Residuals" not in r


def test_the_fill_job_road_is_unchanged(tmp_path):
    """extract_document_text (the road job_chain, review_call and the library use) keeps reading as before: accepted, no notes."""
    text, meta = local_docs.extract_document_text(_redline(tmp_path))
    assert "$12,000" in text and "$10,000" not in text
    assert "Residuals" not in text and "Survival is five years" not in text


def test_move_from_is_not_read_as_accepted(tmp_path):
    body = ('<w:p><w:moveFrom w:id="5" w:author="A"><w:r><w:t>Old place.</w:t></w:r></w:moveFrom>'
            '<w:moveTo w:id="6" w:author="A"><w:r><w:t>New place.</w:t></w:r></w:moveTo></w:p>')
    p = _docx(tmp_path / "m.docx", body)
    r = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "New place." in r and "Old place." not in r


def test_the_tool_text_names_the_new_arguments(monkeypatch):
    t = local_docs.tools()[0]["function"]
    assert "part" in t["parameters"]["properties"] and "changes" in t["parameters"]["properties"]
    assert "part 1 of 5" in t["description"] and "changes=\"original\"" in t["description"]
    monkeypatch.setenv("CRISSA_DOC_PARTS", "0")
    monkeypatch.setenv("CRISSA_DOCX_MARKS", "0")
    assert local_docs.tools()[0] is local_docs.TOOL        # both switches off: the tool is shown exactly as before


def test_text_written_call_may_use_the_new_arguments():
    from crissa_bridge import tool_markup
    assert {"part", "changes"} <= tool_markup._ALLOWED["read_document"]


def test_job_facts_keeps_each_part_of_one_file():
    from crissa_bridge import job_facts
    job_facts._READS.clear()
    ran = [{"name": "read_document", "args": {"path": "/x/a.docx", "part": n}, "result": f"part {n} text"} for n in (1, 2)]
    job_facts.note_ran(ran)
    assert len(job_facts._READS) == 2
    job_facts._READS.clear()
