"""The review stamp (build 29, the review loop, part A/C): a deliverable is born DRAFT, a checked copy says CHECKED.

Pure stdlib, no network. One job: put a visible one-line stamp INSIDE a filled file where its format allows it without
harming the template, and take it off again (a CHECKED copy is the draft's bytes with the stamp text changed; the draft
itself is never touched: callers write a NEW file).

WHERE THE STAMP SITS (each place is added only if free, never over the template's own text):
  .xlsx   the page HEADER of every sheet that has no header of its own (print / page-layout view), AND a last tab named
          'Review' holding the stamp in A1 and the detail in A2 (a visible tab; no existing cell, sheet or shared string
          is touched); the file's description property when the file has a core-properties part.
  .docx   one paragraph at the very top of the body, centred, bold, dark red (a bookmark 'review_stamp' marks it, so the
          checked copy swaps the same paragraph).
  .md .txt   a first line '[DRAFT ...]' and a blank line.
  .html .htm a first <p class="review-stamp"> after <body>.
  .csv .tsv  nothing inside (a stamp line would break the columns): the file NAME carries it and so does its record file.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

DRAFT_TEXT = "DRAFT - not yet checked"
TAGS = ("DRAFT", "CHECKED")


def checked_text(date: str, n: int) -> str:
    return "CHECKED %s - %d figure%s traced to the sources" % (date, n, "" if n == 1 else "s")


def tag_name(name: str, tag: str) -> str:
    """'uw.xlsx' -> 'uw-DRAFT.xlsx'; a name that already carries a tag has it swapped ('uw-DRAFT.xlsx' -> 'uw-CHECKED.xlsx')."""
    p = Path(name)
    stem = re.sub(r"-(?:DRAFT|CHECKED)$", "", p.stem)
    return "%s-%s%s" % (stem, tag, p.suffix)


def tag_of(name: str) -> str:
    m = re.search(r"-(DRAFT|CHECKED)$", Path(name).stem)
    return m.group(1) if m else ""


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _unesc(s: str) -> str:
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


# ---------------------------------------------------------------- xlsx
_AFTER_HF = ("rowBreaks", "colBreaks", "customProperties", "cellWatches", "ignoredErrors", "smartTags", "drawing",
             "legacyDrawing", "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls", "webPublishItems",
             "tableParts", "extLst")
_AFTER_RE = re.compile(r"<(?:%s)[\s>/]" % "|".join(_AFTER_HF))
_OWN_HF = re.compile(r'<headerFooter><oddHeader>&amp;C&amp;B&amp;KC00000[^<]*</oddHeader></headerFooter>')   # the stamp's own colour code
_ANY_HF = re.compile(r"<headerFooter[\s>/]")
REVIEW_TAB = "Review"


def _hf_xml(text: str) -> str:
    return '<headerFooter><oddHeader>&amp;C&amp;B&amp;KC00000%s</oddHeader></headerFooter>' % _esc(text)


def _sheet_xml(xml: str, text: str) -> str:
    xml = _OWN_HF.sub("", xml)
    if _ANY_HF.search(xml) or "<worksheet" not in xml:      # the template has its own header (or a prefixed root): leave it
        return xml
    m = _AFTER_RE.search(xml)
    pos = m.start() if m else xml.rfind("</worksheet>")
    if pos < 0:
        return xml
    return xml[:pos] + _hf_xml(text) + xml[pos:]


def _review_sheet(text: str, detail: str) -> bytes:
    def cell(ref, s):
        return '<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _esc(s))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet '
            'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols><col min="1" max="1" width="90" '
            'customWidth="1"/></cols><sheetData><row r="1">%s</row><row r="2">%s</row></sheetData></worksheet>'
            % (cell("A1", text), cell("A2", detail))).encode("utf-8")


def _xlsx_core(xml: str, text: str) -> str:
    if "<cp:coreProperties" not in xml or "xmlns:dc=" not in xml:
        return xml
    new = "<dc:description>%s</dc:description>" % _esc(text)
    if re.search(r"<dc:description>[^<]*</dc:description>", xml):
        return re.sub(r"<dc:description>[^<]*</dc:description>", lambda m: new, xml, count=1)
    if "<dc:description/>" in xml:
        return xml.replace("<dc:description/>", new, 1)
    return xml.replace("</cp:coreProperties>", new + "</cp:coreProperties>", 1)


def _xlsx(src: bytes, text: str, detail: str) -> bytes:
    zin = zipfile.ZipFile(io.BytesIO(src))
    names = zin.namelist()
    if "xl/workbook.xml" not in names:
        raise ValueError("not an xlsx")
    wb = zin.read("xl/workbook.xml").decode("utf-8")
    had_tab = "xl/worksheets/review-stamp.xml" in names
    rels = zin.read("xl/_rels/workbook.xml.rels").decode("utf-8") if "xl/_rels/workbook.xml.rels" in names else ""
    ct = zin.read("[Content_Types].xml").decode("utf-8") if "[Content_Types].xml" in names else ""
    add_tab = (not had_tab and "</sheets>" in wb and "xmlns:r=" in wb and "</Relationships>" in rels and "</Types>" in ct
               and not re.search(r'<sheet\b[^>]*\bname="%s"' % REVIEW_TAB, wb))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for info in zin.infolist():
            data = zin.read(info.filename)
            fn = info.filename
            if fn.startswith("xl/worksheets/") and fn.endswith(".xml") and fn != "xl/worksheets/review-stamp.xml":
                data = _sheet_xml(data.decode("utf-8"), text).encode("utf-8")
            elif fn == "docProps/core.xml":
                data = _xlsx_core(data.decode("utf-8"), text).encode("utf-8")
            elif fn == "xl/worksheets/review-stamp.xml":
                data = _review_sheet(text, detail)
            elif add_tab and fn == "xl/workbook.xml":
                ids = [int(x) for x in re.findall(r'sheetId="(\d+)"', wb)] or [0]
                data = wb.replace("</sheets>", '<sheet name="%s" sheetId="%d" r:id="rIdReviewStamp"/></sheets>'
                                  % (REVIEW_TAB, max(ids) + 1), 1).encode("utf-8")
            elif add_tab and fn == "xl/_rels/workbook.xml.rels":
                data = rels.replace("</Relationships>", '<Relationship Id="rIdReviewStamp" Type="http://schemas.openxmlformats.org/'
                                    'officeDocument/2006/relationships/worksheet" Target="worksheets/review-stamp.xml"/></Relationships>',
                                    1).encode("utf-8")
            elif add_tab and fn == "[Content_Types].xml":
                data = ct.replace("</Types>", '<Override PartName="/xl/worksheets/review-stamp.xml" ContentType="application/vnd.'
                                  'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>', 1).encode("utf-8")
            z.writestr(info, data)
        if add_tab:
            z.writestr("xl/worksheets/review-stamp.xml", _review_sheet(text, detail))
    return out.getvalue()


# ---------------------------------------------------------------- docx
_DOCX_P = re.compile(r'<w:p>(?:(?!</w:p>).)*?<w:bookmarkStart w:id="9901" w:name="review_stamp"/>.*?</w:p>', re.S)


def _docx_para(text: str) -> str:
    return ('<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:bookmarkStart w:id="9901" w:name="review_stamp"/><w:r><w:rPr><w:b/>'
            '<w:color w:val="C00000"/></w:rPr><w:t xml:space="preserve">%s</w:t></w:r><w:bookmarkEnd w:id="9901"/></w:p>' % _esc(text))


def _docx(src: bytes, text: str) -> bytes:
    zin = zipfile.ZipFile(io.BytesIO(src))
    if "word/document.xml" not in zin.namelist():
        raise ValueError("not a docx")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "word/document.xml":
                xml = data.decode("utf-8")
                xml = _DOCX_P.sub("", xml)
                m = re.search(r"<w:body>", xml)
                if m:
                    xml = xml[:m.end()] + _docx_para(text) + xml[m.end():]
                data = xml.encode("utf-8")
            z.writestr(info, data)
    return out.getvalue()


# ---------------------------------------------------------------- text
_MD_LINE = re.compile(r"\A\[(?:DRAFT|CHECKED)[^\]\n]*\]\n\n?")
_HTML_P = re.compile(r'<p class="review-stamp"[^>]*>[^<]*</p>\n?')


def _text(src: bytes, text: str) -> bytes:
    s = src.decode("utf-8", errors="replace")
    s = _MD_LINE.sub("", s, count=1)
    return ("[%s]\n\n%s" % (text, s)).encode("utf-8")


def _html(src: bytes, text: str) -> bytes:
    s = src.decode("utf-8", errors="replace")
    s = _HTML_P.sub("", s)
    p = '<p class="review-stamp" style="font-weight:bold;color:#c00000;text-align:center">%s</p>\n' % _esc(text)
    m = re.search(r"<body[^>]*>", s, re.I)
    s = (s[:m.end()] + "\n" + p + s[m.end():]) if m else (p + s)
    return s.encode("utf-8")


def stamp_bytes(src: bytes, ext: str, text: str, detail: str = "") -> tuple[bytes, str]:
    """(new bytes, where the stamp sits). The old stamp, when there is one, is replaced."""
    e = ext.lower()
    if e == ".xlsx":
        return _xlsx(src, text, detail or text), "page header of each sheet without its own + a last tab 'Review' (A1)"
    if e == ".docx":
        return _docx(src, text), "first paragraph of the body"
    if e in (".md", ".txt"):
        return _text(src, text), "first line"
    if e in (".html", ".htm"):
        return _html(src, text), "first paragraph after <body>"
    return src, "the file name only (a stamp line would break the columns)"


def stamp_file(src: Path, dst: Path, text: str, detail: str = "") -> str:
    """Write dst = src with the stamp. dst must not exist (a stamped copy is always a new file)."""
    data, where = stamp_bytes(Path(src).read_bytes(), Path(dst).suffix, text, detail)
    with open(dst, "xb") as f:
        f.write(data)
    return where


def read_stamp(path: Path) -> str:
    """The stamp text a file carries ('' = none), read the same way the stamp was written."""
    p = Path(path)
    e = p.suffix.lower()
    try:
        raw = p.read_bytes()
        if e == ".xlsx":
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if "xl/worksheets/review-stamp.xml" in z.namelist():
                    m = re.search(r"<t[^>]*>([^<]*)</t>", z.read("xl/worksheets/review-stamp.xml").decode("utf-8"))
                    return _unesc(m.group(1)) if m else ""
            return ""
        if e == ".docx":
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                xml = z.read("word/document.xml").decode("utf-8")
            m = _DOCX_P.search(xml)
            t = re.search(r"<w:t[^>]*>([^<]*)</w:t>", m.group(0)) if m else None
            return _unesc(t.group(1)) if t else ""
        s = raw.decode("utf-8", errors="replace")
        if e in (".md", ".txt"):
            m = re.match(r"\[((?:DRAFT|CHECKED)[^\]\n]*)\]", s)
            return m.group(1) if m else ""
        if e in (".html", ".htm"):
            m = re.search(r'<p class="review-stamp"[^>]*>([^<]*)</p>', s)
            return _unesc(m.group(1)) if m else ""
    except Exception:  # noqa: BLE001
        return ""
    return ""
