"""Review S8 and S9 (12-18): an ordinary office file name is cleaned, not refused, and a repeated draft keeps ONE stamp; a filled Word
file keeps its formatting (a value goes into the run that holds its placeholder) and a new line in a value is a line break."""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crissa_bridge import local_docs, template_fill  # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    template_fill.note_asker("bau", True)
    local_docs.note_asker("bau", True)
    t = tmp_path / "t.md"
    t.write_text("Deal: {{deal}}\n")
    return tmp_path, t


@pytest.mark.parametrize("asked", ["Deal (final).md", "Ünïcode deal.md", "deal summary – v2.md", "Q4: deal #2.md"])
def test_an_office_file_name_is_cleaned_not_refused(rig, asked):
    tmp, t = rig
    res = template_fill.run("fill_template", {"template_path": str(t), "output_name": asked, "values": {"deal": "Oak"}},
                            roots=[tmp], out_dir=tmp / "out")
    assert res.startswith("Wrote "), res
    assert "Output name cleaned" in res and asked in res
    assert len(list((tmp / "out").glob("*-DRAFT.md"))) == 1


def test_the_suggested_next_name_does_not_double_the_stamp(rig):
    tmp, t = rig
    args = {"template_path": str(t), "output_name": "deal", "values": {"deal": "Oak"}}
    template_fill.run("fill_template", args, roots=[tmp], out_dir=tmp / "out")
    template_fill._OWN.clear()                       # the first draft is an earlier job's now
    second = template_fill.run("fill_template", args, roots=[tmp], out_dir=tmp / "out")
    names = sorted(p.name for p in (tmp / "out").glob("*.md"))
    assert names == ["deal-2-DRAFT.md", "deal-DRAFT.md"], (names, second)
    # and a name the tool itself suggested ('deal-DRAFT-2') is read as number 2 before ONE stamp
    from crissa_bridge import review_stamp
    assert review_stamp.tag_name("deal-DRAFT-2.xlsx", "DRAFT") == "deal-2-DRAFT.xlsx"
    assert review_stamp.tag_name("deal-DRAFT.xlsx", "CHECKED") == "deal-CHECKED.xlsx"
    assert template_fill._next_free_name(tmp, tmp / "deal-DRAFT.md") == "deal-2-DRAFT.md"


def _docx(path: Path, body: str) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (W, body))


def _out(tmp, tpl, values):
    res = template_fill.run("fill_template", {"template_path": str(tpl), "output_name": "o.docx", "values": values},
                            roots=[tmp], out_dir=tmp / "out")
    assert res.startswith("Wrote "), res
    out = next((tmp / "out").glob("o*.docx"))
    with zipfile.ZipFile(out) as z:
        return z.read("word/document.xml").decode()


def test_a_value_goes_into_the_run_that_holds_its_placeholder(rig):
    tmp, _t = rig
    tpl = tmp / "m.docx"
    _docx(tpl, '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">Deal: </w:t></w:r>'
               '<w:r><w:t>{{deal}}</w:t></w:r></w:p>')
    x = _out(tmp, tpl, {"deal": "Oak Plaza"})
    bold = re.search(r"<w:r><w:rPr><w:b ?/></w:rPr><w:t[^>]*>(.*?)</w:t></w:r>", x)
    assert bold and bold.group(1) == "Deal: ", x                       # the bold label stays bold and is not merged
    assert re.search(r"<w:r><w:t[^>]*>Oak Plaza</w:t></w:r>", x), x    # the value is plain, in its own run


def test_a_new_line_in_a_value_is_a_line_break(rig):
    tmp, _t = rig
    tpl = tmp / "m.docx"
    _docx(tpl, '<w:p><w:r><w:t>{{risks}}</w:t></w:r></w:p>')
    x = _out(tmp, tpl, {"risks": "1. Roof\n2. Vacancy"})
    assert "<w:br" in x and "1. Roof" in x and "2. Vacancy" in x and "\n2." not in x


def test_a_placeholder_split_across_runs_still_fills(rig):
    tmp, _t = rig
    tpl = tmp / "m.docx"
    _docx(tpl, '<w:p><w:r><w:t>Deal: {{deal_</w:t></w:r><w:r><w:t>name}} in {{city}}</w:t></w:r></w:p>')
    x = _out(tmp, tpl, {"deal_name": "Oak", "city": "Austin"})
    assert "Oak" in x and "Austin" in x and "{{" not in x
