"""The review stamp (build 29, the review loop, part A/C): a deliverable is born DRAFT, a checked copy says CHECKED.

Pure stdlib, no network. One job: put a visible one-line stamp INSIDE a filled file where its format allows it without
harming the template, and take it off again (a CHECKED copy is the draft's bytes with the stamp text changed; the draft
itself is never touched: callers write a NEW file).

WHERE THE STAMP SITS (each place is added only if free, never over the template's own text):
  .xlsx   (CRISSA_DRAFT_MARKS, default on) a bold red cell 'DRAFT - not yet checked' on the FIRST visible sheet, on the top row, in the
          first column clear of everything the template holds in its top three rows and of every merged range there (one blank column
          between); no cell of the template is touched; the checked copy has the cell taken out again. Also the page HEADER of every sheet that has no header of its own (print / page-layout view), AND a last tab named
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
TAGS = ("DRAFT", "CHECKED", "APPROVED")
MARKS_ENV = "CRISSA_DRAFT_MARKS"
DRAFT_RGB = "C00000"            # the red of the DRAFT stamp in every format (the docx and html stamps always used it)
QUIET_RGB = "595959"            # what is left of the check on a CHECKED copy: grey, not bold
NOTES_TITLE = "Notes"
STAR = "*"


def marks_on(env=None) -> bool:
    """CRISSA_DRAFT_MARKS (default 1; 0 = as before: no DRAFT cell on the sheet, no asterisks, no Notes block, a coloured CHECKED stamp)."""
    import os
    e = os.environ if env is None else env
    return str(e.get(MARKS_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def is_draft(text: str) -> bool:
    return str(text or "").lstrip().upper().startswith("DRAFT")


def strip_star(value) -> tuple[str, bool]:
    """('2.731%', True) for '2.731%*'; the figure without its mark, and whether it had one."""
    s = str(value if value is not None else "")
    if not s.rstrip().endswith("*"):
        return s, False
    return s.rstrip().rstrip("*").rstrip(), True


def checked_text(date: str, n: int) -> str:
    return "CHECKED %s - %d figure%s traced to the sources" % (date, n, "" if n == 1 else "s")


def approved_text(date: str, clock: str, person: str) -> str:
    """The third stamp (build 30): a person read the CHECKED file and approved it. Never written by code on its own."""
    return "APPROVED %s %s by %s" % (date, clock, " ".join(str(person or "").split())[:60] or "the User")


def approved_unchecked_text(date: str, clock: str, person: str) -> str:
    """APPROVED by a person for a file the judge could not check (prose): says so."""
    return approved_text(date, clock, person) + ", not checked by the judge"


def tag_name(name: str, tag: str) -> str:
    """'uw.xlsx' -> 'uw-DRAFT.xlsx'; a name that already carries a tag has it swapped ('uw-DRAFT.xlsx' -> 'uw-CHECKED.xlsx')."""
    p = Path(name)
    stem = re.sub(r"(?i)(?:[-_ ](?:DRAFT|CHECKED|APPROVED))+$", "", p.stem)
    m = re.match(r"(?i)^(.*)(?:[-_ ](?:DRAFT|CHECKED|APPROVED))+([-_ ]\d+)$", stem)       # 'deal-DRAFT-2' (a suggested number) = number 2 before ONE stamp
    if m:
        stem = "%s%s" % (m.group(1), m.group(2))
    return "%s-%s%s" % (stem, tag, p.suffix)


CHECKED_MARK = "CHECKED"      # the one word only the review's own write puts in a file name (tag_name / tag_of / the regexes above carry the same word)
_MARK_SEG = re.compile(r"(?i)(?:(?<=[-_ ])|^)%s(?:[-_ ]|(?=\.)|$)" % CHECKED_MARK)


def strip_mark(name: str, writer: str = "") -> str:
    """(b31 S108.) A file name asked of any writer but the review ('...-CHECKED', 'Filled-CHECKED-v2.xlsx'), without the CHECKED mark; the review's own
    copy is made by tag_name and never comes here. One log row when a mark was taken out. A name that is only the mark keeps 'filled'."""
    raw = str(name or "")
    p = Path(raw)
    stem = p.stem if p.suffix and len(p.suffix) <= 6 else raw
    suffix = p.suffix if stem is not raw else ""
    new = _MARK_SEG.sub("", stem).strip(" -_") or ("filled" if stem.strip(" -_").upper() == CHECKED_MARK else stem)
    out = (str(p.parent) + "/" if str(p.parent) not in (".", "") else "") + new + suffix
    if out != raw:
        try:
            from . import display_call
            fn = display_call._JWLOG["fn"]
            if fn is not None:
                fn({"event": "checked_mark_stripped", "writer": writer, "asked": raw[:120], "got": out[:120]})
        except Exception:  # noqa: BLE001
            pass
    return out


def tag_of(name: str) -> str:
    m = re.search(r"(?i)[-_ ](DRAFT|CHECKED|APPROVED)$", Path(name).stem)
    return m.group(1).upper() if m else ""


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _unesc(s: str) -> str:
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


# ---------------------------------------------------------------- xlsx
_AFTER_HF = ("rowBreaks", "colBreaks", "customProperties", "cellWatches", "ignoredErrors", "smartTags", "drawing",
             "legacyDrawing", "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls", "webPublishItems",
             "tableParts", "extLst")
_AFTER_RE = re.compile(r"<(?:%s)[\s>/]" % "|".join(_AFTER_HF))
_OWN_HF = re.compile(r'<headerFooter><oddHeader>&amp;C&amp;B&amp;K[0-9A-F]{6}[^<]*</oddHeader></headerFooter>')   # the stamp's own colour code
_ANY_HF = re.compile(r"<headerFooter[\s>/]")
REVIEW_TAB = "Review"
SOURCES_TAB = "Sources"


def _col_letters(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _sources_sheet(rows: list[list[str]]) -> bytes:
    """Build a clean, pure-stdlib OOXML 'Sources' worksheet from review.json rows."""
    xml_rows = []
    for ri, row in enumerate(rows, 1):
        cells = []
        for ci, val in enumerate(row, 1):
            ref = "%s%d" % (_col_letters(ci), ri)
            cells.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _esc(str(val or ""))))
        xml_rows.append('<row r="%d">%s</row>' % (ri, "".join(cells)))
    cols = ('<cols><col min="1" max="1" width="24" customWidth="1"/>'
            '<col min="2" max="2" width="20" customWidth="1"/>'
            '<col min="3" max="3" width="16" customWidth="1"/>'
            '<col min="4" max="4" width="52" customWidth="1"/>'
            '<col min="5" max="5" width="18" customWidth="1"/></cols>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet '
            'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">%s<sheetData>%s</sheetData></worksheet>'
            % (cols, "".join(xml_rows))).encode("utf-8")


def _stamp_rgb(text: str) -> str:
    """Red for a DRAFT (and for every stamp when the marks switch is off, as before); a checked file's stamp is quiet grey."""
    return DRAFT_RGB if (is_draft(text) or not marks_on()) else QUIET_RGB


def _hf_xml(text: str) -> str:
    return '<headerFooter><oddHeader>&amp;C&amp;B&amp;K%s%s</oddHeader></headerFooter>' % (_stamp_rgb(text), _esc(text))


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

# ---------------------------------------------------------------- xlsx: the styles part (a style is only ever APPENDED)
_SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_BUILTIN_FMT = {0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%",
                5: '"$"#,##0_);\\("$"#,##0\\)', 6: '"$"#,##0_);[Red]\\("$"#,##0\\)',
                7: '"$"#,##0.00_);\\("$"#,##0.00\\)', 8: '"$"#,##0.00_);[Red]\\("$"#,##0.00\\)',
                37: "#,##0 ;(#,##0)", 38: "#,##0 ;[Red](#,##0)", 39: "#,##0.00;(#,##0.00)", 40: "#,##0.00;[Red](#,##0.00)"}
_MIN_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="%s"><fonts count="1"><font><sz val="11"/>'
               '<name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill '
               'patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border>'
               '</borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="1">'
               '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs></styleSheet>' % _SS_NS)


def ensure_styles(members: dict) -> list[str]:
    """A workbook with no styles part gets the minimal one (xf 0 = what a cell with no style already is, so no cell changes).
    members = {part name: bytes}, edited in place. Returns the names of parts ADDED (the caller writes them at the end). ValueError
    when the package cannot take one."""
    if "xl/styles.xml" in members:
        return []
    rels, ct = members.get("xl/_rels/workbook.xml.rels"), members.get("[Content_Types].xml")
    if rels is None or ct is None:
        raise ValueError("no workbook relationships")
    r, c = rels.decode("utf-8"), ct.decode("utf-8")
    if "</Relationships>" not in r or "</Types>" not in c or "rIdReviewStyles" in r:
        raise ValueError("cannot add a styles part")
    members["xl/_rels/workbook.xml.rels"] = r.replace("</Relationships>", '<Relationship Id="rIdReviewStyles" Type="http://schemas.openxmlformats.org/'
                                                      'officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>', 1).encode("utf-8")
    members["[Content_Types].xml"] = c.replace("</Types>", '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-'
                                               'officedocument.spreadsheetml.styles+xml"/></Types>', 1).encode("utf-8")
    members["xl/styles.xml"] = _MIN_STYLES.encode("utf-8")
    return ["xl/styles.xml"]


def _append_child(st: str, tag: str, child: str, item_re: str) -> tuple[str, int]:
    """Append `child` to the <tag> block of the styles and fix its count: (new styles, the child's index)."""
    m = re.search(r"<%s\b([^>]*)>(.*?)</%s>" % (tag, tag), st, re.S)
    if not m:
        raise ValueError("styles have no <%s>" % tag)
    n = len(re.findall(item_re, m.group(2)))
    attrs = m.group(1)
    attrs = re.sub(r'\bcount="\d+"', 'count="%d"' % (n + 1), attrs) if re.search(r'\bcount="', attrs) else attrs + ' count="%d"' % (n + 1)
    return st[:m.start()] + "<%s%s>%s%s</%s>" % (tag, attrs, m.group(2), child, tag) + st[m.end():], n


def _attr_esc(s: str) -> str:
    return _esc(s).replace('"', "&quot;")


def _num_codes(st: str) -> dict[int, str]:
    out = {}
    for m in re.finditer(r"<numFmt\b[^>]*/>", st):
        i, c = re.search(r'numFmtId="(\d+)"', m.group(0)), re.search(r'formatCode="([^"]*)"', m.group(0))
        if i and c:
            out[int(i.group(1))] = _unesc(c.group(1).replace("&quot;", '"'))
    return out


def _numfmt_id(st: str, code: str) -> tuple[str, int]:
    codes = _num_codes(st)
    for i, c in codes.items():
        if c == code:
            return st, i
    nid = max([163] + list(codes)) + 1
    new = '<numFmt numFmtId="%d" formatCode="%s"/>' % (nid, _attr_esc(code))
    if re.search(r"<numFmts\b[^>]*>.*?</numFmts>", st, re.S):
        st, _n = _append_child(st, "numFmts", new, r"<numFmt[\s>/]")
        return st, nid
    m = re.search(r"<styleSheet\b[^>]*>", st)
    if not m:
        raise ValueError("no styleSheet")
    return st[:m.end()] + '<numFmts count="1">%s</numFmts>' % new + st[m.end():], nid


def _cell_xfs(st: str) -> list[str]:
    m = re.search(r"<cellXfs\b[^>]*>(.*?)</cellXfs>", st, re.S)
    if not m:
        raise ValueError("styles have no <cellXfs>")
    return [x.group(0) for x in re.finditer(r"<xf\b[^>]*?(?:/>|>.*?</xf>)", m.group(1), re.S)]


def style_font_xf(st: str, *, bold: bool = True, rgb: str = "", size: int = 11) -> tuple[str, int]:
    """A new cell style with its own font (bold and / or coloured); returns (styles, the style's index)."""
    font = "<font>%s<sz val=\"%d\"/>%s<name val=\"Calibri\"/></font>" % ("<b/>" if bold else "", size, ('<color rgb="FF%s"/>' % rgb) if rgb else "")
    st, fid = _append_child(st, "fonts", font, r"<font[\s>/]")
    return _append_child(st, "cellXfs", '<xf numFmtId="0" fontId="%d" fillId="0" borderId="0" xfId="0" applyFont="1"/>' % fid, r"<xf[\s>/]")


def star_code(code: str) -> str:
    """The number format of a cell with a '*' after its figure: every filled section gets the mark."""
    secs = code.split(";")
    return ";".join((x + '"*"') if (x.strip() and i < 3) else x for i, x in enumerate(secs))


def style_star_xf(st: str, s_index: int) -> tuple[str, int | None]:
    """A copy of cell style s_index whose number format shows a '*' after the figure; the cell stays a NUMBER. (styles, new index) or
    (styles, None) when the style's format is not one this knows (the figure is then marked in the Notes block only)."""
    xfs = _cell_xfs(st)
    s = s_index if 0 <= s_index < len(xfs) else 0
    xf = xfs[s]
    m = re.search(r'numFmtId="(\d+)"', xf)
    fid = int(m.group(1)) if m else 0
    code = _num_codes(st).get(fid) or _BUILTIN_FMT.get(fid)
    if not code or "@" in code:
        return st, None
    st, nid = _numfmt_id(st, star_code(code))
    new = re.sub(r'numFmtId="\d+"', 'numFmtId="%d"' % nid, xf, count=1) if m else xf.replace("<xf", '<xf numFmtId="%d"' % nid, 1)
    new = re.sub(r'applyNumberFormat="\d"', 'applyNumberFormat="1"', new) if "applyNumberFormat=" in new else new.replace("<xf", '<xf applyNumberFormat="1"', 1)
    st, idx = _append_child(st, "cellXfs", new, r"<xf[\s>/]")
    return st, idx


# ---------------------------------------------------------------- xlsx: the DRAFT cell and the Notes block (cells the template does not hold)
def _col_no(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def first_sheet_member(wb: str, rels: str) -> str | None:
    """The part name of the first sheet a person sees (the first not hidden), or None."""
    for m in re.finditer(r"<sheet\b[^>]*/>", wb):
        tag = m.group(0)
        if re.search(r'\bstate="(?:hidden|veryHidden)"', tag):
            continue
        rid = re.search(r'\br:id="([^"]+)"', tag)
        if not rid:
            return None
        for rm in re.finditer(r"<Relationship\b[^>]*/>", rels):
            if re.search(r'\bId="%s"' % re.escape(rid.group(1)), rm.group(0)):
                t = re.search(r'\bTarget="([^"]+)"', rm.group(0))
                if not t:
                    return None
                tgt = t.group(1)
                return tgt.lstrip("/") if tgt.startswith("/") else "xl/" + tgt
        return None
    return None


_ROW_RE = re.compile(r"<row\b([^>]*?)(?:/>|>(.*?)</row>)", re.S)
_MARK_CELL = re.compile(r'<c\b[^>]*\bt="inlineStr"[^>]*><is><t[^>]*>%s</t></is></c>' % re.escape(_esc(DRAFT_TEXT)))


def _row_no(attrs: str) -> int:
    m = re.search(r'\br="(\d+)"', attrs)
    return int(m.group(1)) if m else 0


def _merge_boxes(xml: str) -> list[tuple[int, int, int, int]]:
    out = []
    for m in re.finditer(r'<mergeCell\b[^>]*\bref="([A-Z]+)(\d+):([A-Z]+)(\d+)"', xml):
        out.append((_col_no(m.group(1)), int(m.group(2)), _col_no(m.group(3)), int(m.group(4))))
    return out


def mark_cell_style(xml: str) -> int | None:
    """The style index of a DRAFT cell this module put in the sheet, or None when there is none."""
    m = _MARK_CELL.search(xml)
    if not m:
        return None
    s = re.search(r'\bs="(\d+)"', m.group(0))
    return int(s.group(1)) if s else 0


def drop_mark_cell(xml: str) -> str:
    """The DRAFT cell taken out (and its row, when that row was only ever the cell's)."""
    m = _MARK_CELL.search(xml)
    if not m:
        return xml
    xml = xml[:m.start()] + xml[m.end():]
    return re.sub(r'<row r="1"(?: spans="[^"]*")?></row>', "", xml, count=1)


def put_mark_cell(xml: str, text: str, sid: int) -> str:
    """The DRAFT cell on the top row of the sheet: in the first column that is clear of every cell of the template's top three rows (a
    styled blank counts) and of every merged range that reaches them, one blank column between. Nothing of the template is changed;
    its row's 'spans' hint is widened and the sheet's 'dimension' follows. Unchanged (the header and the Review tab carry the stamp)
    when the sheet's XML is not the plain shape this reads."""
    xml = drop_mark_cell(xml)
    if "<sheetData" not in xml or "<worksheet" not in xml:
        return xml
    top = 0
    for m in _ROW_RE.finditer(xml):
        if 1 <= _row_no(m.group(1)) <= 3:
            for c in re.finditer(r'<c\b[^>]*\br="([A-Z]+)\d+"', m.group(2) or ""):
                top = max(top, _col_no(c.group(1)))
    for c1, r1, c2, r2 in _merge_boxes(xml):
        if r1 <= 3:
            top = max(top, c2)
    col = top + 2 if top else 1
    while any(c1 <= col <= c2 and r1 <= 1 <= r2 for c1, r1, c2, r2 in _merge_boxes(xml)):
        col += 1
    ref = "%s1" % _col_letters(col)
    cell = '<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, sid, _esc(text))
    if "<sheetData/>" in xml:
        xml = xml.replace("<sheetData/>", '<sheetData><row r="1">%s</row></sheetData>' % cell, 1)
    else:
        row1 = next((m for m in _ROW_RE.finditer(xml) if _row_no(m.group(1)) == 1), None)
        if row1 is None:
            i = xml.index("<sheetData")
            j = xml.index(">", i) + 1
            xml = xml[:j] + '<row r="1">%s</row>' % cell + xml[j:]
        elif row1.group(0).endswith("/>") and row1.group(2) is None:
            attrs = re.sub(r'\s*spans="[^"]*"', "", row1.group(1)).rstrip("/").rstrip()
            xml = xml[:row1.start()] + "<row%s>%s</row>" % (attrs, cell) + xml[row1.end():]
        else:
            attrs = re.sub(r'\s*spans="[^"]*"', "", row1.group(1))
            xml = xml[:row1.start()] + "<row%s>%s%s</row>" % (attrs, row1.group(2) or "", cell) + xml[row1.end():]
    m = re.search(r'<dimension\s+ref="([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?"\s*/>', xml)
    if m:
        c2 = max(col, _col_no(m.group(3) or m.group(1)))
        r2 = max(1, int(m.group(4) or m.group(2)))
        xml = xml[:m.start()] + '<dimension ref="%s%s:%s%d"/>' % (m.group(1), m.group(2), _col_letters(c2), r2) + xml[m.end():]
    return xml


def wrap_note(line: str, width: int = 92) -> list[str]:
    """One footnote as printable lines (a long one is carried on, indented by two spaces)."""
    words, out, cur = str(line).split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur)
            cur = "  " + w
        else:
            cur = (cur + " " + w) if cur else w
    return out + ([cur] if cur else [])


def append_notes_sheet(xml: str, lines: list[str], title_style: int | None = None) -> str:
    """A Notes block in column A, two rows below the last row of the sheet (every row element counts, a styled blank too)."""
    if not lines or "<sheetData" not in xml:
        return xml
    last = max([_row_no(m.group(1)) for m in _ROW_RE.finditer(xml)] + [0])
    rows, r = [], last + 2
    rows.append('<row r="%d"><c r="A%d"%s t="inlineStr"><is><t>%s</t></is></c></row>' % (
        r, r, (' s="%d"' % title_style) if title_style is not None else "", _esc(NOTES_TITLE)))
    for ln in lines:
        for part in wrap_note(ln):
            r += 1
            rows.append('<row r="%d"><c r="A%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c></row>' % (r, r, _esc(part)))
    block = "".join(rows)
    if "<sheetData/>" in xml:
        xml = xml.replace("<sheetData/>", "<sheetData>%s</sheetData>" % block, 1)
    else:
        xml = xml.replace("</sheetData>", block + "</sheetData>", 1)
    m = re.search(r'<dimension\s+ref="([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?"\s*/>', xml)
    if m:
        xml = xml[:m.start()] + '<dimension ref="%s%s:%s%d"/>' % (m.group(1), m.group(2), m.group(3) or m.group(1), r) + xml[m.end():]
    return xml


# ---------------------------------------------------------------- the Notes block in the other formats
def _docx_notes(xml: str, lines: list[str]) -> str:
    if not lines or "</w:body>" not in xml:
        return xml
    def para(t, bold=False):
        return '<w:p><w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % ("<w:rPr><w:b/></w:rPr>" if bold else "", _esc(t))
    block = para(NOTES_TITLE, True) + "".join(para(ln) for ln in lines)
    m = re.search(r"<w:sectPr\b(?:(?!</w:body>).)*</w:sectPr>\s*</w:body>", xml, re.S)
    pos = m.start() if m else xml.rindex("</w:body>")
    return xml[:pos] + block + xml[pos:]


def add_notes_bytes(src: bytes, ext: str, lines: list[str]) -> bytes:
    """The Notes block at the end of a docx / md / txt / html file (an xlsx gets its block from the fill, beside the cells; a csv / tsv
    gets none: a line would break the columns, the record file holds the notes). Unchanged when there are no lines."""
    e = ext.lower()
    if not lines:
        return src
    if e == ".docx":
        zin = zipfile.ZipFile(io.BytesIO(src))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == "word/document.xml":
                    data = _docx_notes(data.decode("utf-8"), lines).encode("utf-8")
                z.writestr(info, data)
        return out.getvalue()
    if e in (".md", ".txt"):
        s = src.decode("utf-8", errors="replace").rstrip("\n")
        return (s + "\n\n---\n\n%s\n\n%s\n" % (NOTES_TITLE, "\n\n".join(lines))).encode("utf-8")
    if e in (".html", ".htm"):
        s = src.decode("utf-8", errors="replace")
        blk = '<div class="draft-notes"><p><b>%s</b></p>%s</div>\n' % (NOTES_TITLE, "".join("<p>%s</p>" % _esc(ln) for ln in lines))
        i = s.lower().rfind("</body>")
        return ((s[:i] + blk + s[i:]) if i >= 0 else (s + blk)).encode("utf-8")
    return src


def _xlsx(src: bytes, text: str, detail: str, sources_rows: list[list[str]] | None = None) -> bytes:
    zin = zipfile.ZipFile(io.BytesIO(src))
    names = zin.namelist()
    if "xl/workbook.xml" not in names:
        raise ValueError("not an xlsx")
    members = {n: zin.read(n) for n in names}
    added: list[str] = []                       # parts this call makes, written after the old ones
    first, sid = None, None                     # the sheet that shows the DRAFT cell, and the cell's style
    try:
        first = first_sheet_member(members["xl/workbook.xml"].decode("utf-8"),
                                   members["xl/_rels/workbook.xml.rels"].decode("utf-8") if "xl/_rels/workbook.xml.rels" in members else "")
        if first not in members or first.startswith("xl/worksheets/review-"):
            first = None
        if first and is_draft(text) and marks_on():
            added += ensure_styles(members)
            sid = mark_cell_style(members[first].decode("utf-8"))        # a re-stamp of a draft keeps the style it has
            if sid is None:
                st, sid = style_font_xf(members["xl/styles.xml"].decode("utf-8"), bold=True, rgb=DRAFT_RGB, size=12)
                members["xl/styles.xml"] = st.encode("utf-8")
    except Exception:  # noqa: BLE001  styles that cannot take a style: the header and the Review tab carry the stamp
        sid = None
    wb = members["xl/workbook.xml"].decode("utf-8")
    had_tab = "xl/worksheets/review-stamp.xml" in names
    had_src = "xl/worksheets/review-sources.xml" in names
    rels = members["xl/_rels/workbook.xml.rels"].decode("utf-8") if "xl/_rels/workbook.xml.rels" in members else ""
    ct = members["[Content_Types].xml"].decode("utf-8") if "[Content_Types].xml" in members else ""
    add_tab = (not had_tab and "</sheets>" in wb and "xmlns:r=" in wb and "</Relationships>" in rels and "</Types>" in ct
               and not re.search(r'<sheet\b[^>]*\bname="%s"' % REVIEW_TAB, wb))
    want_src = bool(sources_rows)
    add_src = (want_src and not had_src and "</sheets>" in wb and "xmlns:r=" in wb and "</Relationships>" in rels and "</Types>" in ct
               and not re.search(r'<sheet\b[^>]*\bname="%s"' % SOURCES_TAB, wb))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for info in zin.infolist():
            data = members[info.filename]
            fn = info.filename
            if fn.startswith("xl/worksheets/") and fn.endswith(".xml") and fn not in (
                "xl/worksheets/review-stamp.xml",
                "xl/worksheets/review-sources.xml",
            ):
                x = _sheet_xml(data.decode("utf-8"), text)
                if fn == first:
                    x = put_mark_cell(x, text, sid) if sid is not None else (drop_mark_cell(x) if not is_draft(text) else x)
                data = x.encode("utf-8")
            elif fn == "docProps/core.xml":
                data = _xlsx_core(data.decode("utf-8"), text).encode("utf-8")
            elif fn == "xl/worksheets/review-stamp.xml":
                data = _review_sheet(text, detail)
            elif fn == "xl/worksheets/review-sources.xml" and want_src:
                data = _sources_sheet(sources_rows)
            elif (add_tab or add_src) and fn == "xl/workbook.xml":
                ids = [int(x) for x in re.findall(r'sheetId="(\d+)"', wb)] or [0]
                next_id = max(ids) + 1
                ins = ""
                if add_tab:
                    ins += '<sheet name="%s" sheetId="%d" r:id="rIdReviewStamp"/>' % (REVIEW_TAB, next_id)
                    next_id += 1
                if add_src:
                    ins += '<sheet name="%s" sheetId="%d" r:id="rIdReviewSources"/>' % (SOURCES_TAB, next_id)
                data = wb.replace("</sheets>", ins + "</sheets>", 1).encode("utf-8")
            elif (add_tab or add_src) and fn == "xl/_rels/workbook.xml.rels":
                ins = ""
                if add_tab:
                    ins += ('<Relationship Id="rIdReviewStamp" Type="http://schemas.openxmlformats.org/'
                            'officeDocument/2006/relationships/worksheet" Target="worksheets/review-stamp.xml"/>')
                if add_src:
                    ins += ('<Relationship Id="rIdReviewSources" Type="http://schemas.openxmlformats.org/'
                            'officeDocument/2006/relationships/worksheet" Target="worksheets/review-sources.xml"/>')
                data = rels.replace("</Relationships>", ins + "</Relationships>", 1).encode("utf-8")
            elif (add_tab or add_src) and fn == "[Content_Types].xml":
                ins = ""
                if add_tab:
                    ins += ('<Override PartName="/xl/worksheets/review-stamp.xml" ContentType="application/vnd.'
                            'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
                if add_src:
                    ins += ('<Override PartName="/xl/worksheets/review-sources.xml" ContentType="application/vnd.'
                            'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
                data = ct.replace("</Types>", ins + "</Types>", 1).encode("utf-8")
            z.writestr(info, data)
        for n in added:
            z.writestr(n, members[n])
        if add_tab:
            z.writestr("xl/worksheets/review-stamp.xml", _review_sheet(text, detail))
        if add_src:
            z.writestr("xl/worksheets/review-sources.xml", _sources_sheet(sources_rows))
    return out.getvalue()


# ---------------------------------------------------------------- docx
_DOCX_P = re.compile(r'<w:p>(?:(?!</w:p>).)*?<w:bookmarkStart w:id="9901" w:name="review_stamp"/>.*?</w:p>', re.S)


def _docx_para(text: str) -> str:
    quiet = marks_on() and not is_draft(text)            # a checked file's stamp is quiet: grey, not bold
    return ('<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:bookmarkStart w:id="9901" w:name="review_stamp"/><w:r><w:rPr>%s'
            '<w:color w:val="%s"/></w:rPr><w:t xml:space="preserve">%s</w:t></w:r><w:bookmarkEnd w:id="9901"/></w:p>'
            % ("" if quiet else "<w:b/>", QUIET_RGB if quiet else DRAFT_RGB, _esc(text)))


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
_MD_LINE = re.compile(r"\A\[(?:DRAFT|CHECKED|APPROVED)[^\]\n]*\]\n\n?")
_HTML_P = re.compile(r'<p class="review-stamp"[^>]*>[^<]*</p>\n?')


def _text(src: bytes, text: str) -> bytes:
    s = src.decode("utf-8", errors="replace")
    s = _MD_LINE.sub("", s, count=1)
    return ("[%s]\n\n%s" % (text, s)).encode("utf-8")


def _html(src: bytes, text: str) -> bytes:
    s = src.decode("utf-8", errors="replace")
    s = _HTML_P.sub("", s)
    quiet = marks_on() and not is_draft(text)
    p = ('<p class="review-stamp" style="font-weight:%s;color:#%s;text-align:center">%s</p>\n'
         % ("normal" if quiet else "bold", (QUIET_RGB if quiet else DRAFT_RGB).lower(), _esc(text)))
    m = re.search(r"<body[^>]*>", s, re.I)
    s = (s[:m.end()] + "\n" + p + s[m.end():]) if m else (p + s)
    return s.encode("utf-8")


def _sources_md_appendix(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    lines = ["\n\n## Sources & Audit", ""]
    hdr = rows[0]
    lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in hdr) + " |")
    lines.append("| " + " | ".join("---" for _ in hdr) + " |")
    for r in rows[1:]:
        padded = list(r) + [""] * max(0, len(hdr) - len(r))
        lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in padded[:len(hdr)]) + " |")
    return "\n".join(lines) + "\n"


def stamp_bytes(src: bytes, ext: str, text: str, detail: str = "",
                sources_rows: list[list[str]] | None = None) -> tuple[bytes, str]:
    """(new bytes, where the stamp sits). The old stamp, when there is one, is replaced."""
    e = ext.lower()
    if e == ".xlsx":
        where = "page header of each sheet without its own + a last tab 'Review' (A1)"
        if sources_rows:
            where += " + 'Sources' tab"
        return _xlsx(src, text, detail or text, sources_rows=sources_rows), where
    if e == ".docx":
        return _docx(src, text), "first paragraph of the body"
    if e in (".md", ".txt"):
        data = _text(src, text)
        where = "first line"
        if sources_rows and b"\n## Sources & Audit\n" not in data:
            data = data + _sources_md_appendix(sources_rows).encode("utf-8")
            where += " + Sources & Audit appendix"
        return data, where
    if e in (".html", ".htm"):
        return _html(src, text), "first paragraph after <body>"
    return src, "the file name only (a stamp line would break the columns)"


def stamp_file(src: Path, dst: Path, text: str, detail: str = "",
               sources_rows: list[list[str]] | None = None) -> str:
    """Write dst = src with the stamp. dst must not exist (a stamped copy is always a new file)."""
    data, where = stamp_bytes(Path(src).read_bytes(), Path(dst).suffix, text, detail, sources_rows=sources_rows)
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
            m = re.match(r"\[((?:DRAFT|CHECKED|APPROVED)[^\]\n]*)\]", s)
            return m.group(1) if m else ""
        if e in (".html", ".htm"):
            m = re.search(r'<p class="review-stamp"[^>]*>([^<]*)</p>', s)
            return _unesc(m.group(1)) if m else ""
    except Exception:  # noqa: BLE001
        return ""
    return ""
