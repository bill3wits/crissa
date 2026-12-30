"""Tests for T2 (Build 30): local tesseract-only OCR on scanned PDF pages ([OCR] tags),
judge refusal of OCR-only figures without a second source (CRISSA_REVIEW_OCR_GATE),
and install.sh PDF-reader / tesseract check (never auto-installs system packages)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import local_docs, review_call, review_ledger, template_fill  # noqa: E402

import pytest  # noqa: E402

INSTALL_SH = ROOT / "config" / "crissa-public-templates" / "crissa" / "install.sh"
REHEARSAL_SCANNED = Path.home() / ".crissa" / "documents" / "DEMO-REHEARSAL-DEAL-20261212" / "04_scanned_roof_inspection_notice_invented.pdf"


def _make_fake_pdf_tools(bindir: Path, *, pdftotext_out: str, tesseract_out: str | None, pages: int = 1) -> None:
    bindir.mkdir(parents=True, exist_ok=True)
    (bindir / "pdfinfo").write_text(f"#!/bin/sh\necho 'Pages: {pages}'\n", encoding="utf-8")
    (bindir / "pdfinfo").chmod(0o755)
    # Write pdftotext stub that prints exact raw bytes (supports \f for multi-page)
    (bindir / "pdftotext").write_text(
        f"#!/usr/bin/env python3\nimport sys\nsys.stdout.write({pdftotext_out!r})\n",
        encoding="utf-8",
    )
    (bindir / "pdftotext").chmod(0o755)
    (bindir / "pdftoppm").write_text(
        "#!/usr/bin/env python3\n"
        "import sys, pathlib\n"
        "prefix = sys.argv[-1]\n"
        "pathlib.Path(prefix + '-1.png').write_bytes(b'\\x89PNG\\r\\n\\x1a\\nFAKE')\n",
        encoding="utf-8",
    )
    (bindir / "pdftoppm").chmod(0o755)
    if tesseract_out is not None:
        (bindir / "tesseract").write_text(
            f"#!/usr/bin/env python3\nimport sys\nsys.stdout.write({tesseract_out!r})\n",
            encoding="utf-8",
        )
        (bindir / "tesseract").chmod(0o755)


def test_scanned_pdf_uses_tesseract_and_tags_ocr_and_never_calls_ocrmypdf(tmp_path, monkeypatch):
    pdf = tmp_path / "scanned_roof.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    bindir = tmp_path / "bin"
    _make_fake_pdf_tools(
        bindir,
        pdftotext_out="\f",
        tesseract_out="Roof replacement estimate: $185,000 due within 12 months.\n",
        pages=1,
    )
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    monkeypatch.setenv("CRISSA_PDF_OCR", "1")
    monkeypatch.setattr(shutil, "which", lambda cmd: str(bindir / cmd) if (bindir / cmd).is_file() else None)

    text, meta = local_docs.read_pdf(pdf)
    assert meta["ocr_used"] is True
    assert meta["ocr_pages"] == [1]
    assert "--- Page 1 [OCR] ---" in text
    assert "[OCR] Roof replacement estimate: $185,000" in text

    # Kill switch off: OCR does not run
    monkeypatch.setenv("CRISSA_PDF_OCR", "0")
    text_off, meta_off = local_docs.read_pdf(pdf)
    assert not meta_off.get("ocr_used")
    assert "[OCR]" not in text_off


def test_scanned_pdf_reports_missing_tesseract_cleanly(tmp_path, monkeypatch):
    pdf = tmp_path / "scanned_roof.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    bindir = tmp_path / "bin"
    _make_fake_pdf_tools(bindir, pdftotext_out="\f", tesseract_out=None, pages=1)
    monkeypatch.setenv("CRISSA_PDF_OCR", "1")
    monkeypatch.setattr(shutil, "which", lambda cmd: str(bindir / cmd) if (bindir / cmd).is_file() else None)

    text, meta = local_docs.read_pdf(pdf)
    assert meta.get("ocr_missing") == "tesseract"
    assert not meta.get("ocr_used")
    assert "tesseract" in text and "sudo apt install tesseract-ocr" in text


def test_mixed_pdf_ocrs_only_blank_pages_and_respects_page_cap(tmp_path, monkeypatch):
    pdf = tmp_path / "mixed.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    bindir = tmp_path / "bin"
    # Page 1 has real text; pages 2, 3, 4 are scanned blanks
    _make_fake_pdf_tools(
        bindir,
        pdftotext_out="Executive Summary: Pacific Palms 48 units, asking $9,600,000.\f\f\f\f",
        tesseract_out="Scanned exhibit: Roof reserve $185,000.\n",
        pages=4,
    )
    monkeypatch.setenv("CRISSA_PDF_OCR", "1")
    monkeypatch.setenv("CRISSA_PDF_OCR_MAX_PAGES", "2")
    monkeypatch.setattr(shutil, "which", lambda cmd: str(bindir / cmd) if (bindir / cmd).is_file() else None)

    text, meta = local_docs.read_pdf(pdf)
    assert meta["ocr_pages"] == [2, 3]
    assert "--- Page 1 ---" in text and "--- Page 1 [OCR] ---" not in text
    assert "--- Page 2 [OCR] ---" in text
    assert "--- Page 3 [OCR] ---" in text
    assert "OCR page cap" in text and "1 more scanned page(s) skipped" in text


def test_real_rehearsal_scanned_notice_triggers_ocr_path(tmp_path, monkeypatch):
    if not REHEARSAL_SCANNED.is_file():
        pytest.skip("rehearsal deal folder not present on this machine")
    # Run real pdftotext + pdfinfo + pdftoppm against the real scanned notice, stubbing only tesseract if absent
    real_which = shutil.which
    if not real_which("pdftotext") or not real_which("pdftoppm"):
        pytest.skip("poppler-utils not present")
    if not real_which("tesseract"):
        bindir = tmp_path / "bin"
        bindir.mkdir()
        (bindir / "tesseract").write_text(
            "#!/usr/bin/env python3\nimport sys\nassert sys.argv[1].endswith('.png')\n"
            "print('ROOF INSPECTION NOTICE: Estimated replacement cost $185,000')\n",
            encoding="utf-8",
        )
        (bindir / "tesseract").chmod(0o755)
        monkeypatch.setattr(shutil, "which", lambda cmd: str(bindir / cmd) if cmd == "tesseract" else real_which(cmd))
    monkeypatch.setenv("CRISSA_PDF_OCR", "1")
    text, meta = local_docs.read_pdf(REHEARSAL_SCANNED)
    assert meta["ocr_used"] is True
    assert meta["ocr_pages"] == [1]
    assert "[OCR]" in text


def test_judge_never_clears_ocr_only_figure_alone_but_clears_with_second_source(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    monkeypatch.setenv("CRISSA_REVIEW_OCR_GATE", "1")
    monkeypatch.setenv("CRISSA_PDF_OCR", "1")
    template_fill.note_asker("bau", True)
    review_call.note_asker("bau", True)
    review_ledger.clear()

    docs = tmp_path / "docs"
    docs.mkdir()
    out_dir = tmp_path / "out"
    tpl = docs / "memo.md"
    tpl.write_text("Deal: {{deal}}\nRoof Capex: {{roof_capex}}\n", encoding="utf-8")

    scanned_pdf = docs / "04_roof_scan.pdf"
    scanned_pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    bindir = tmp_path / "bin"
    _make_fake_pdf_tools(
        bindir,
        pdftotext_out="\f",
        tesseract_out="Roof inspection estimate: $185,000 replacement.\n",
        pages=1,
    )
    monkeypatch.setattr(shutil, "which", lambda cmd: str(bindir / cmd) if (bindir / cmd).is_file() else None)

    # Record only the scanned PDF read
    review_ledger.note_read({"path": str(scanned_pdf)}, "ok")
    res_fill = template_fill.run(
        "fill_template",
        {"template_path": str(tpl), "output_name": "roof-memo.md", "values": {"deal": "Pacific Palms", "roof_capex": "$185,000"}},
        roots=[docs],
        out_dir=out_dir,
    )
    assert "Wrote" in res_fill
    draft = out_dir / "roof-memo-DRAFT.md"

    # Judge MUST refuse to clear OCR-only figure alone
    rev1 = review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[docs], out_dir=out_dir, today="2026-12-16")
    assert "REVIEW FAILED" in rev1
    assert "OCR ONLY" in rev1
    assert not (out_dir / "roof-memo-CHECKED.md").exists()

    # Now add a second non-OCR confirming document and re-check -> CLEARED!
    second = docs / "01_om_text.txt"
    second.write_text("Pacific Palms underwriting budget includes $185,000 roof capex.\n", encoding="utf-8")
    review_ledger.note_read({"path": str(second)}, "ok")
    rev2 = review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[docs], out_dir=out_dir, today="2026-12-16")
    assert "REVIEW PASSED" in rev2
    assert (out_dir / "roof-memo-CHECKED.md").is_file()


def test_judge_ocr_gate_report_only_and_off_switches(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    out_dir = tmp_path / "out"
    tpl = docs / "memo.md"
    tpl.write_text("Roof: {{roof}}\n", encoding="utf-8")
    pdf = docs / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    bindir = tmp_path / "bin"
    _make_fake_pdf_tools(bindir, pdftotext_out="\f", tesseract_out="Roof cost $185,000.\n", pages=1)
    monkeypatch.setattr(shutil, "which", lambda cmd: str(bindir / cmd) if (bindir / cmd).is_file() else None)
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    monkeypatch.setenv("CRISSA_PDF_OCR", "1")
    template_fill.note_asker("bau", True)
    review_call.note_asker("bau", True)

    review_ledger.clear()
    review_ledger.note_read({"path": str(pdf)}, "ok")
    template_fill.run("fill_template", {"template_path": str(tpl), "output_name": "rep.md", "values": {"roof": "$185,000"}},
                      roots=[docs], out_dir=out_dir)
    draft = out_dir / "rep-DRAFT.md"
    rec = review_call.load_record(draft)

    monkeypatch.setenv("CRISSA_REVIEW_OCR_GATE", "report")
    chk_rep = review_call.check(rec, draft, roots=[docs])
    assert [f for f in chk_rep["flags"] if not f.startswith("NOTHING TRACED")] == []              # (27 Dec) a figure seen only on a scanned page traces nothing
    assert any("OCR ONLY" in n for n in chk_rep["notes"])

    monkeypatch.setenv("CRISSA_REVIEW_OCR_GATE", "0")
    chk_off = review_call.check(rec, draft, roots=[docs])
    assert chk_off["flags"] == []
    assert chk_off["traced"] == 1


def _run_install_pdf_ocr_block(tmp_path: Path, present_tools: tuple[str, ...]) -> subprocess.CompletedProcess:
    text = INSTALL_SH.read_text(encoding="utf-8")
    begin, end = "# BEGIN pdf-ocr check", "# END pdf-ocr check"
    assert begin in text and end in text
    block = text[text.index(begin):text.index(end)]
    bindir = tmp_path / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    for tool in ("uname", "sh", "bash"):
        real = subprocess.run(["bash", "-c", f"command -v {tool}"], capture_output=True, text=True).stdout.strip()
        if real:
            (bindir / tool).symlink_to(real)
    for t in present_tools:
        f = bindir / t
        f.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        f.chmod(0o755)
    env = {"PATH": str(bindir), "HOME": str(tmp_path)}
    return subprocess.run(
        [str(bindir / "bash"), "-c", "set -euo pipefail\n" + block + "\necho DONE"],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
    )


def test_install_pdf_ocr_check_offers_missing_tools_and_never_installs(tmp_path):
    # 1. Fresh machine with neither poppler nor tesseract
    r_none = _run_install_pdf_ocr_block(tmp_path / "none", ())
    assert r_none.returncode == 0 and "DONE" in r_none.stdout
    assert "no PDF reader" in r_none.stdout
    assert "poppler-utils tesseract-ocr" in r_none.stdout

    # 2. Has poppler (pdftotext + pdftoppm), missing tesseract
    r_pop = _run_install_pdf_ocr_block(tmp_path / "pop", ("pdftotext", "pdftoppm"))
    assert r_pop.returncode == 0 and "DONE" in r_pop.stdout
    assert "no PDF reader" not in r_pop.stdout
    assert "sudo apt install tesseract-ocr" in r_pop.stdout

    # 3. Has all three -> quiet
    r_all = _run_install_pdf_ocr_block(tmp_path / "all", ("pdftotext", "pdftoppm", "tesseract"))
    assert r_all.returncode == 0 and "DONE" in r_all.stdout
    assert "poppler" not in r_all.stdout and "tesseract" not in r_all.stdout
