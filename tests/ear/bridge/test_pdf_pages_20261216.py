"""b30: the judge and the helpers read a long PDF whole (400 pages by default; it was 80, so a 100-page offering memo was cut)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import review_call  # noqa: E402


def test_default_is_400_and_the_setting_is_clamped():
    assert review_call._pdf_max_pages({}) == 400
    assert review_call._pdf_max_pages({"CRISSA_PDF_MAX_PAGES": "120"}) == 120
    assert review_call._pdf_max_pages({"CRISSA_PDF_MAX_PAGES": "0"}) == 1
    assert review_call._pdf_max_pages({"CRISSA_PDF_MAX_PAGES": "99999"}) == 2000
    assert review_call._pdf_max_pages({"CRISSA_PDF_MAX_PAGES": "x"}) == 400


def _pdf(tmp_path):
    p = tmp_path / "memo.pdf"
    p.write_bytes(b"%PDF-1.4\n")
    return p


def test_a_100_page_memo_is_read_whole_by_pdftotext_pages(tmp_path, monkeypatch):
    text = "\f".join("page %d net operating income %d" % (i, 1000 + i) for i in range(1, 101))
    monkeypatch.setattr(review_call, "extract_document_text", lambda path, **kw: (text, {}))
    units = review_call.units_of(_pdf(tmp_path))
    assert len(units) == 100 and units[-1]["place"] == "page 100"


def test_the_cap_holds_for_both_readers(tmp_path, monkeypatch):
    monkeypatch.setattr(review_call, "MAX_PDF_PAGES", 3)
    ff = "\f".join("p%d" % i for i in range(1, 11))
    monkeypatch.setattr(review_call, "extract_document_text", lambda path, **kw: (ff, {}))
    assert len(review_call.units_of(_pdf(tmp_path))) == 3
    marked = "\n\n".join("--- Page %d ---\np%d" % (i, i) for i in range(1, 11))
    monkeypatch.setattr(review_call, "extract_document_text", lambda path, **kw: (marked, {}))
    assert len(review_call.units_of(_pdf(tmp_path))) == 3
