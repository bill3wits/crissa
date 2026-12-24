"""b30 23 Dec item 3: Word clause numbers (from numbering.xml) and header / footer text, each once."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import local_docs  # noqa: E402

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _p(text, num=None, lvl=0, style=None):
    ppr = ""
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    if num is not None:
        ppr += f'<w:numPr><w:ilvl w:val="{lvl}"/><w:numId w:val="{num}"/></w:numPr>'
    return f"<w:p><w:pPr>{ppr}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"


NUMBERING = f"""<?xml version="1.0"?><w:numbering xmlns:w="{W}">
<w:abstractNum w:abstractNumId="0">
 <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>
 <w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1.%2"/></w:lvl>
 <w:lvl w:ilvl="2"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/><w:lvlText w:val="(%3)"/></w:lvl>
</w:abstractNum>
<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="o"/></w:lvl></w:abstractNum>
<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>
</w:numbering>"""

STYLES = f"""<?xml version="1.0"?><w:styles xmlns:w="{W}"><w:style w:styleId="Clause"><w:pPr><w:numPr><w:ilvl w:val="1"/>
<w:numId w:val="1"/></w:numPr></w:pPr></w:style></w:styles>"""


def _doc(path: Path, body: str, header=True) -> None:
    sect = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdH1"/><w:headerReference w:type="first" r:id="rIdH2"/>'
            '<w:footerReference w:type="default" r:id="rIdF1"/></w:sectPr>') if header else ""
    doc = f'<?xml version="1.0"?><w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{body}{sect}</w:body></w:document>'
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdH1" Type="x" Target="header1.xml"/><Relationship Id="rIdH2" Type="x" Target="header2.xml"/>'
            '<Relationship Id="rIdF1" Type="x" Target="footer1.xml"/></Relationships>')
    def part(tag, t):
        return f'<?xml version="1.0"?><w:{tag} xmlns:w="{W}"><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:{tag}>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)
        z.writestr("word/numbering.xml", NUMBERING)
        z.writestr("word/styles.xml", STYLES)
        z.writestr("word/_rels/document.xml.rels", rels)
        z.writestr("word/header1.xml", part("hdr", "CONFIDENTIAL LEASE"))
        z.writestr("word/header2.xml", part("hdr", "CONFIDENTIAL LEASE"))
        z.writestr("word/footer1.xml", part("ftr", "Page footer text"))


def test_clause_numbers_follow_levels(tmp_path):
    p = tmp_path / "a.docx"
    _doc(p, _p("Definitions", 1, 0) + _p("Term", 1, 1) + _p("Payment terms", 1, 1) + _p("by wire", 1, 2)
         + _p("Rent", 1, 0) + _p("Due dates", 1, 1) + _p("plain text") + _p("bullet", 2, 0))
    text, meta = local_docs.read_docx(p)
    assert "1. Definitions" in text
    assert "1.1 Term" in text and "1.2 Payment terms" in text
    assert "(a) by wire" in text
    assert "2. Rent" in text and "2.1 Due dates" in text      # the sub-level restarts under the new clause
    assert "\n\nplain text\n\n" in text and "\n\nbullet" in text   # unnumbered and bullets: no number
    assert meta["numbering_unresolved"] == 0


def test_style_numbering_resolved(tmp_path):
    p = tmp_path / "b.docx"
    _doc(p, _p("Opening", 1, 0) + _p("Styled clause", style="Clause"))
    assert "1.1 Styled clause" in local_docs.read_docx(p)[0]


def test_header_footer_once_and_labelled(tmp_path):
    p = tmp_path / "c.docx"
    _doc(p, _p("Body"))
    text, _m = local_docs.read_docx(p)
    assert text.count("CONFIDENTIAL LEASE") == 1
    assert text.startswith("[Header] CONFIDENTIAL LEASE")
    assert text.endswith("[Footer] Page footer text")


def test_unresolved_numbering_left_as_today_and_counted(tmp_path):
    p = tmp_path / "d.docx"
    _doc(p, _p("Orphan clause", 9, 0) + _p("Deep clause", 1, 7) + _p("Fine", 1, 0), header=False)
    text, meta = local_docs.read_docx(p)
    assert "\n\nOrphan clause\n\n" in "\n\n" + text and "Deep clause" in text
    assert "1. Fine" in text
    assert meta["numbering_unresolved"] == 2


def test_switch_off_is_the_old_text(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DOCX_CLAUSES", "0")
    p = tmp_path / "e.docx"
    _doc(p, _p("Definitions", 1, 0))
    text, meta = local_docs.read_docx(p)
    assert text == "Definitions" and "numbering_unresolved" not in meta
