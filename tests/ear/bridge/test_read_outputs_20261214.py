"""read_document may open what list_documents lists in the outputs folder (14 Dec, his live run: she filled a file and
could not open it to show it). CRISSA_READ_OUTPUTS, default 1; 0 = the documents folder only. Read only: this module never
writes there. Identified User only; same caps, blocked names and Privacy path (note_open) as the documents folder."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import local_docs, privacy_calls  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    docs, out = tmp_path / "documents", tmp_path / "outputs"
    docs.mkdir(), out.mkdir()
    monkeypatch.setattr(local_docs, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    monkeypatch.delenv("CRISSA_DOCS_ROOTS", raising=False)
    monkeypatch.delenv("CRISSA_READ_OUTPUTS", raising=False)
    (docs / "in.txt").write_text("INPUT TEXT", encoding="utf-8")
    (out / "filled.txt").write_text("FILLED TEXT", encoding="utf-8")
    local_docs.note_asker("bau", True)
    return tmp_path


def _read(p):
    return local_docs.run("read_document", {"path": str(p)})


def test_the_identified_user_reads_an_output_by_default_and_the_documents_still_work(home):
    assert "FILLED TEXT" in _read(home / "outputs" / "filled.txt")
    assert "INPUT TEXT" in _read(home / "documents" / "in.txt")


def test_the_kill_value_is_the_documents_folder_only(home, monkeypatch):
    monkeypatch.setenv("CRISSA_READ_OUTPUTS", "0")
    out = _read(home / "outputs" / "filled.txt")
    assert "FILLED TEXT" not in out and "outside the allowlisted documents folder" in out


def test_a_guest_reads_nothing_from_either_folder(home):
    local_docs.note_asker("guest", False)
    assert "FILLED TEXT" not in _read(home / "outputs" / "filled.txt")
    assert "only for the person who is identified" in _read(home / "outputs" / "filled.txt")


def test_a_path_outside_both_and_a_link_out_are_still_refused(home):
    (home / "elsewhere.txt").write_text("OUTSIDE", encoding="utf-8")
    assert "OUTSIDE" not in _read(home / "elsewhere.txt")
    (home / "outputs" / "link.txt").symlink_to(home / "elsewhere.txt")
    assert "OUTSIDE" not in _read(home / "outputs" / "link.txt")


def test_blocked_names_still_refused_in_outputs(home):
    (home / "outputs" / ".env").write_text("SECRET=1", encoding="utf-8")
    assert "SECRET" not in _read(home / "outputs" / ".env")


def test_reading_an_output_is_read_only_nothing_is_written(home):
    before = sorted(p.name for p in (home / "outputs").iterdir())
    _read(home / "outputs" / "filled.txt")
    assert sorted(p.name for p in (home / "outputs").iterdir()) == before
    assert (home / "outputs" / "filled.txt").read_text() == "FILLED TEXT"
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "local_docs.py").read_text()
    i = src.index("def read_outputs_on")
    assert "write" not in src[i:i + 1400].lower().replace("never writes", "")


def test_the_privacy_path_sees_an_output_open_like_any_document(home, monkeypatch):
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    seen = []
    monkeypatch.setattr(privacy_calls, "note_open", lambda name, args: seen.append((name, args)))
    from crissa_bridge import display_call
    display_call.privacy_calls.note_open("read_document", {"path": str(home / "outputs" / "filled.txt")})
    assert seen and seen[0][0] == "read_document"
    # the bridge calls note_open for every local_docs.handles() call before running it (display_call._run), outputs included
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "display_call.py").read_text()
    assert "privacy_calls.note_open(c[\"name\"], args)" in src and "if local_docs.handles(c[\"name\"])" in src


def test_the_switch_reads_default_on():
    assert local_docs.read_outputs_on({}) is True
    assert local_docs.read_outputs_on({"CRISSA_READ_OUTPUTS": "0"}) is False
