"""Tests for list_documents tool (build 29, prong 2 step 2)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import display_call, local_docs, tool_loader  # noqa: E402


def test_a_guest_is_refused_and_nothing_is_listed(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "secret.pdf").write_bytes(b"%PDF-1.4")
    local_docs.note_asker("guest", False)
    out = local_docs.run("list_documents", {"folder": "documents"}, roots=[docs])
    assert "only for the person who is identified" in out
    assert "secret.pdf" not in out


def test_lists_documents_outputs_and_all_newest_first_with_query(tmp_path, monkeypatch):
    fake_home = tmp_path / "crissa-home"
    monkeypatch.setattr(local_docs, "HOME", fake_home)
    monkeypatch.delenv("CRISSA_DOCS_ROOTS", raising=False)
    monkeypatch.delenv("CRISSA_TEMPLATE_OUT_DIR", raising=False)
    docs = local_docs.default_docs_dir()
    outs = fake_home / "outputs"
    outs.mkdir(parents=True)

    f_old = docs / "older_lease.pdf"
    f_old.write_bytes(b"%PDF-1.4")
    os.utime(f_old, (1700000000, 1700000000))

    f_new = docs / "harbor_proforma.xlsx"
    f_new.write_bytes(b"PK\x03\x04")
    os.utime(f_new, (1750000000, 1750000000))

    f_out = outs / "harbor_brief.docx"
    f_out.write_bytes(b"PK\x03\x04")

    # Unsupported and hidden files must NOT appear
    (docs / ".env").write_text("SECRET=1", encoding="utf-8")
    (docs / "run.sh").write_text("echo hi", encoding="utf-8")
    outside = tmp_path / "escape.txt"
    outside.write_text("outside", encoding="utf-8")
    (docs / "link_out.txt").symlink_to(outside)

    local_docs.note_asker("bau", True)

    res_docs = local_docs.run("list_documents", {"folder": "documents"})
    assert "harbor_proforma.xlsx" in res_docs and "older_lease.pdf" in res_docs
    assert res_docs.index("harbor_proforma.xlsx") < res_docs.index("older_lease.pdf")
    assert ".env" not in res_docs and "run.sh" not in res_docs and "link_out.txt" not in res_docs
    assert "harbor_brief.docx" not in res_docs

    res_out = local_docs.run("list_documents", {"folder": "outputs"})
    assert "harbor_brief.docx" in res_out and "older_lease.pdf" not in res_out

    res_all = local_docs.run("list_documents", {"folder": "all", "query": "harbor"})
    assert "harbor_proforma.xlsx" in res_all and "harbor_brief.docx" in res_all
    # part S2 (313aeec21): a folder that held a match also names its OTHER files, names only, so a template without the query word
    # still shows. older_lease.pdf is therefore in the "Also in this folder" line, but is never a MATCH row (no size, date or path).
    assert "- older_lease.pdf |" not in res_all
    assert any(l.startswith("Also in this folder") and "older_lease.pdf" in l for l in res_all.splitlines())


def test_list_documents_enforces_single_output_cap_with_truncation_notice(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    for i in range(250):
        (docs / f"commercial_property_offering_memorandum_file_{i:04d}.pdf").write_bytes(b"%PDF")
    local_docs.note_asker("bau", True)
    res = local_docs.run("list_documents", {"folder": "documents"}, roots=[docs])
    assert len(res) <= local_docs.DEFAULT_MAX_CHARS
    assert "truncated" in res and res.endswith("...]")


def test_manifest_and_display_call_integration(monkeypatch):
    mf = json.loads((ROOT / "modules/tools/list_documents/tool.json").read_text(encoding="utf-8"))
    assert tool_loader._check(mf, "list_documents") == ""

    monkeypatch.delenv("CRISSA_LOCAL_DOCS", raising=False)
    assert "list_documents" not in [t["function"]["name"] for t in local_docs.tools()]

    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TOOL_LOADER", "1")
    names = [t["function"]["name"] for t in display_call.tools("")]
    assert "list_documents" in names and "read_document" in names
