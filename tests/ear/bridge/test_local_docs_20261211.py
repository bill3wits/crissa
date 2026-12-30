"""Tests for local document readers: PDF, Excel (.xlsx), Word (.docx), CSV (build 29 tools pack)."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import display_call, local_docs, tool_loader  # noqa: E402


def _make_minimal_pdf(path: Path, pages: list[str]) -> None:
    """Build a valid multi-page PDF 1.4 with pure Python so pdftotext/pdfinfo can read it."""
    objs: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: Helvetica font
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kid_refs = " ".join(f"{4 + i * 2} 0 R" for i in range(len(pages)))
    objs.append(f"<< /Type /Pages /Kids [ {kid_refs} ] /Count {len(pages)} >>".encode("ascii"))
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, text in enumerate(pages):
        page_obj_num = 4 + i * 2
        content_obj_num = page_obj_num + 1
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({esc}) Tj ET\n".encode("latin-1")
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_obj_num} 0 R >>".encode("ascii")
        )
        objs.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream"
        )
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{idx} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii")
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode("ascii")
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    path.write_bytes(bytes(out))


def _make_minimal_docx(path: Path) -> None:
    doc_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>Larkmoor Plaza Deal Memo</w:t></w:r></w:p>
    <w:p><w:r><w:t>Cap rate is 6.25% on Year 1 NOI.</w:t></w:r></w:p>
    <w:tbl>
      <w:tr><w:tc><w:p><w:r><w:t>Metric</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Value</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>NOI</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>$1,420,000</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
  </w:body>
</w:document>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


def _make_minimal_xlsx(path: Path) -> None:
    wb_xml = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Summary" sheetId="1" r:id="rId1"/>
    <sheet name="RentRoll" sheetId="2" r:id="rId2"/>
  </sheets>
</workbook>"""
    rels_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>
</Relationships>"""
    sst_xml = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">
  <si><t>Property</t></si>
  <si><t>Oak Plaza</t></si>
  <si><t>Tenant</t></si>
  <si><t>Northside Dental</t></si>
</sst>"""
    sh1_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>Price</t></is></c></row>
    <row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2"><v>22500000</v></c></row>
  </sheetData>
</worksheet>"""
    sh2_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>2</v></c><c r="B1" t="inlineStr"><is><t>Active</t></is></c></row>
    <row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2" t="b"><v>1</v></c></row>
  </sheetData>
</worksheet>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/sharedStrings.xml", sst_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sh1_xml)
        zf.writestr("xl/worksheets/sheet2.xml", sh2_xml)


def test_a_guest_is_refused_and_nothing_is_read(tmp_path):
    p = tmp_path / "secret.txt"
    p.write_text("top secret", encoding="utf-8")
    local_docs.note_asker("guest", False)
    out = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "only for the person who is identified" in out
    assert "top secret" not in out


def test_reads_real_pdf_pages_and_list_only(tmp_path):
    p = tmp_path / "offering.pdf"
    _make_minimal_pdf(p, ["Page One Offering Summary", "Page Two Financial Projections"])
    local_docs.note_asker("bau", True)

    meta = local_docs.run("read_document", {"path": str(p), "list_only": True}, roots=[tmp_path])
    assert "2 page(s)" in meta

    page2 = local_docs.run("read_document", {"path": str(p), "page_start": 2, "page_end": 2}, roots=[tmp_path])
    assert "Financial Projections" in page2
    assert "Offering Summary" not in page2


def test_reads_real_docx_paragraphs_and_tables(tmp_path):
    p = tmp_path / "memo.docx"
    _make_minimal_docx(p)
    local_docs.note_asker("allow", True)

    meta = local_docs.run("read_document", {"path": str(p), "list_only": True}, roots=[tmp_path])
    assert "2 paragraphs, 1 tables" in meta

    body = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "Larkmoor Plaza Deal Memo" in body
    assert "| NOI | $1,420,000 |" in body


def test_reads_real_xlsx_sheets_and_filter(tmp_path):
    p = tmp_path / "model.xlsx"
    _make_minimal_xlsx(p)
    local_docs.note_asker("bau", True)

    meta = local_docs.run("read_document", {"path": str(p), "list_only": True}, roots=[tmp_path])
    assert "Summary" in meta and "RentRoll" in meta

    rent = local_docs.run("read_document", {"path": str(p), "sheet": "RentRoll"}, roots=[tmp_path])
    assert "Northside Dental" in rent and "TRUE" in rent
    assert "22500000" not in rent

    s1 = local_docs.run("read_document", {"path": str(p), "sheet": "1"}, roots=[tmp_path])
    assert "Oak Plaza" in s1 and "22500000" in s1


def test_blocks_outside_root_env_and_ssh_files(tmp_path):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("escape", encoding="utf-8")
    env_file = allowed / ".env"
    env_file.write_text("SECRET=1", encoding="utf-8")
    ssh_dir = allowed / ".ssh"
    ssh_dir.mkdir()
    ssh_key = ssh_dir / "id_ed25519"
    ssh_key.write_text("key", encoding="utf-8")
    link = allowed / "sneaky.txt"
    link.symlink_to(outside)

    local_docs.note_asker("bau", True)
    assert "outside" in local_docs.run("read_document", {"path": str(outside)}, roots=[allowed]).lower()
    assert "outside" in local_docs.run("read_document", {"path": str(link)}, roots=[allowed]).lower()
    assert "refused" in local_docs.run("read_document", {"path": str(env_file)}, roots=[allowed]).lower()
    assert "refused" in local_docs.run("read_document", {"path": str(ssh_key)}, roots=[allowed]).lower()


def test_d1_default_allowlist_is_documents_only_never_whole_home(tmp_path, monkeypatch):
    fake_home = tmp_path / "crissa-home"
    monkeypatch.setattr(local_docs, "HOME", fake_home)
    monkeypatch.delenv("CRISSA_DOCS_ROOTS", raising=False)
    local_docs.note_asker("bau", True)

    # Outside <HOME>/documents (even a sibling file under tmp_path / home) must be refused
    outside = tmp_path / "private-config.json"
    outside.write_text('{"secret": true}', encoding="utf-8")
    res_out = local_docs.run("read_document", {"path": str(outside)})
    assert "refused" in res_out.lower() and "allowlisted" in res_out.lower()
    assert (fake_home / "documents").is_dir()

    # Inside <HOME>/documents succeeds
    ok_doc = fake_home / "documents" / "memo.txt"
    ok_doc.write_text("Larkmoor deal summary", encoding="utf-8")
    res_in = local_docs.run("read_document", {"path": str(ok_doc)})
    assert "Larkmoor deal summary" in res_in

    # Explicit CRISSA_DOCS_ROOTS adds that folder while keeping the blocklist as second fence
    extra = tmp_path / "deals"
    extra.mkdir()
    deal_ok = extra / "term-sheet.txt"
    deal_ok.write_text("Term sheet text", encoding="utf-8")
    deal_env = extra / ".env"
    deal_env.write_text("TOKEN=abc", encoding="utf-8")
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", str(extra))
    assert "Term sheet text" in local_docs.run("read_document", {"path": str(deal_ok)})
    assert "refused" in local_docs.run("read_document", {"path": str(deal_env)}).lower()


def test_d2_single_cap_preserves_truncation_notice_through_display_call(tmp_path, monkeypatch):
    monkeypatch.setattr(local_docs, "HOME", tmp_path / "crissa-home")
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    docs = local_docs.default_docs_dir()
    big = docs / "long.txt"
    big.write_text("A" * 20000, encoding="utf-8")
    local_docs.note_asker("bau", True)

    calls = type("FakeCalls", (), {
        "done": lambda self: [{"id": "c1", "name": "read_document", "args": json.dumps({"path": str(big), "max_chars": 24000})}]
    })()
    # build 31 (word-reader, CRISSA_DOC_PARTS): a long text file now comes by part with the way to read on; the old cut and its
    # notice are what the kill switch gives back. Both stay under the one cap.
    out = display_call.run(calls, "")
    res = out[0]["result"]
    assert len(res) <= local_docs.HARD_MAX_CHARS
    assert "part 1 of" in res and "part=2" in res and "truncated" not in res
    monkeypatch.setenv("CRISSA_DOC_PARTS", "0")
    res = display_call.run(calls, "")[0]["result"]
    assert len(res) <= local_docs.HARD_MAX_CHARS
    assert "truncated" in res and "more characters" in res and res.endswith("...]")


def _patch_zip_declared_size_to_lie(path: Path, fake_size: int = 10) -> None:
    """Mutate a ZIP file's local header and central directory uncompressed size fields to lie smaller."""
    import struct
    raw = bytearray(path.read_bytes())
    # Patch local file header (PK\x03\x04): uncompressed size at offset +22 (4 bytes LE)
    pos = 0
    while True:
        i = raw.find(b"PK\x03\x04", pos)
        if i < 0:
            break
        struct.pack_into("<I", raw, i + 22, fake_size)
        pos = i + 4
    # Patch central directory header (PK\x01\x02): uncompressed size at offset +24 (4 bytes LE)
    pos = 0
    while True:
        i = raw.find(b"PK\x01\x02", pos)
        if i < 0:
            break
        struct.pack_into("<I", raw, i + 24, fake_size)
        pos = i + 4
    path.write_bytes(bytes(raw))


def test_d3_zip_member_with_lying_declared_size_is_refused(tmp_path, monkeypatch):
    # 1. Binary-patched ZIP whose header declares 10 bytes while compressed stream is > 4 KB -> refused cleanly
    p = tmp_path / "bomb.docx"
    big_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body><w:p><w:r><w:t>' + ("X" * 4096) + '</w:t></w:r></w:p></w:body></w:document>'
    )
    with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", big_xml)
    _patch_zip_declared_size_to_lie(p, fake_size=10)
    with zipfile.ZipFile(p, "r") as zf:
        assert zf.getinfo("word/document.xml").file_size == 10

    monkeypatch.setattr(local_docs, "MAX_XML_BYTES", 1024)
    local_docs.note_asker("bau", True)
    res_bin = local_docs.run("read_document", {"path": str(p)}, roots=[tmp_path])
    assert "stopped:" in res_bin and "XXXX" not in res_bin

    # 2. Directly prove read_zip_member_capped stops at MAX+1 even when info.file_size lies small (10)
    #    and the stream yields > MAX bytes (never reads unbounded data).
    reads = []

    class LyingStream:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def read(self, n=-1):
            reads.append(n)
            return b"A" * (n if n > 0 else 10_000_000)

    class LyingZip:
        def getinfo(self, name):
            zi = zipfile.ZipInfo(name)
            zi.file_size = 10
            return zi

        def open(self, name, mode="r"):
            return LyingStream()

    try:
        local_docs.read_zip_member_capped(LyingZip(), "word/document.xml", max_bytes=1024)
        raise AssertionError("expected ValueError on oversized stream")
    except ValueError as exc:
        assert "exceeds 1024 bytes" in str(exc)
    assert reads == [1025]


def test_d5_list_only_and_stopped_error_paths_are_capped_with_notice(tmp_path, monkeypatch):
    # 1. list_only=True on a workbook with 600 sheets (> 8000 chars) is capped and keeps truncation note
    p = tmp_path / "many-sheets.xlsx"
    sheet_tags = "\n".join(
        f'<sheet name="Portfolio_Property_Sheet_{i:04d}" sheetId="{i}" r:id="rId{i}"/>'
        for i in range(1, 601)
    )
    rel_tags = "\n".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        for i in range(1, 601)
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{sheet_tags}</sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{rel_tags}</Relationships>'
    )
    sh1_xml = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sh1_xml)

    local_docs.note_asker("bau", True)
    res_list = local_docs.run("read_document", {"path": str(p), "list_only": True}, roots=[tmp_path])
    assert len(res_list) <= local_docs.HARD_MAX_CHARS
    assert "truncated" in res_list and res_list.endswith("...]")

    # 2. Exception ("read_document stopped: ...") with huge message is capped and keeps truncation note
    def _boom(*_a, **_kw):
        raise RuntimeError("E" * 15000)

    monkeypatch.setattr(local_docs, "extract_document_text", _boom)
    txt = tmp_path / "ok.txt"
    txt.write_text("hi", encoding="utf-8")
    res_err = local_docs.run("read_document", {"path": str(txt)}, roots=[tmp_path])
    assert res_err.startswith("read_document stopped:")
    assert len(res_err) <= local_docs.HARD_MAX_CHARS
    assert "truncated" in res_err and res_err.endswith("...]")


def test_manifest_passes_tool_loader_schema():
    mf = json.loads((ROOT / "modules/tools/read_document/tool.json").read_text(encoding="utf-8"))
    assert tool_loader._check(mf, "read_document") == ""


def test_dark_by_default_and_offered_through_display_call(monkeypatch):
    monkeypatch.delenv("CRISSA_LOCAL_DOCS", raising=False)
    assert local_docs.tools() == []
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TOOL_LOADER", "1")
    names = [t["function"]["name"] for t in display_call.tools("")]
    assert "read_document" in names
