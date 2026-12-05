"""Build 25: the release source takes only a tag's documents (the repo carrying libraries is past the 200 MB tarball
cap), and a 'what is new in this version' question ranks the installed kit's own pages above another repo's."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "knowledge", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_knowledge import fetch, index as ix, sources  # noqa: E402

URL = "https://github.com/someone/crissa"
TREE = {"tree": [
    {"path": "README.md", "type": "blob", "size": 40},
    {"path": "CHANGELOG.md", "type": "blob", "size": 60},
    {"path": "docs/ARCH.md", "type": "blob", "size": 50},
    {"path": "docs/img.png", "type": "blob", "size": 50},
    {"path": "libraries/big/film.json", "type": "blob", "size": 50},
    {"path": "tests/test_x.md", "type": "blob", "size": 50},
    {"path": "docs", "type": "tree"},
]}
BLOBS = {"README.md": b"# Crissa\nreadme text here, long enough to count", "CHANGELOG.md": b"# Changelog\n## 1.0.25\n- she answers fast, a long line",
         "docs/ARCH.md": b"# Arch\nthe architecture page body text lives here"}


@pytest.fixture
def fake(monkeypatch):
    calls = []

    def get(url, what, **kw):
        calls.append(url)
        if url.endswith("git/trees/v1.0.25?recursive=1"):
            return json.dumps(TREE).encode()
        if "/releases/tags/" in url:
            return json.dumps({"body": "Notes: faster wake."}).encode()
        if url.startswith("https://raw.githubusercontent.com/someone/crissa/v1.0.25/"):
            rel = url.split("/v1.0.25/", 1)[1]
            return BLOBS[rel]
        if "codeload" in url:
            raise fetch.Refused("%s: larger than %d bytes" % (url, fetch.MAX_TAR))
        raise AssertionError(url)

    monkeypatch.setattr(fetch, "get", get)
    return calls


def test_github_docs_takes_only_documents_and_release_notes(fake):
    out = fetch.github_docs(URL, "v1.0.25")
    assert set(out) == {"README.md", "CHANGELOG.md", "docs/ARCH.md", "RELEASE-NOTES.md"}
    assert b"faster wake" in out["RELEASE-NOTES.md"]
    assert not any("codeload" in c for c in fake)


def test_release_source_reads_a_repo_whose_tarball_is_too_big(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "github_tags", lambda *a, **k: ["v1.0.25"])
    ctx = {"cfg": {"release": {"repos": {"crissa": URL}}}, "cache": str(tmp_path), "pack": str(tmp_path / "nopack")}
    docs = list(sources.collect_release(ctx, {}))
    refs = " ".join(d["ref"] for d in docs)
    assert "CHANGELOG.md" in refs and "RELEASE-NOTES.md" in refs
    assert "tarball" not in ctx["notes"]["crissa"] and "tag v1.0.25 fetched" in ctx["notes"]["crissa"]


def test_switch_off_restores_the_tarball(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_KNOWLEDGE_RELEASE_DOCS_ONLY", "0")
    monkeypatch.setattr(fetch, "github_tags", lambda *a, **k: ["v1.0.25"])
    ctx = {"cfg": {"release": {"repos": {"crissa": URL}}}, "cache": str(tmp_path), "pack": str(tmp_path / "nopack")}
    list(sources.collect_release(ctx, {}))
    assert "larger than" in ctx["notes"]["crissa"]


def test_unlistable_tree_falls_back_to_the_tarball(monkeypatch, tmp_path):
    def get(url, what, **kw):
        raise fetch.Refused("no")
    monkeypatch.setattr(fetch, "get", get)
    with pytest.raises(fetch.Refused):
        fetch.github_docs(URL, "v1.0.25")


def test_kit_changelog_outranks_krews_for_what_is_new_in_this_version(tmp_path):
    krew = ix.Index(tmp_path / "krew.db", None)
    krew.upsert("kit", [{"ref": "CHANGELOG.md", "title": "CHANGELOG.md", "mtime": 1.0,
                         "text": "# Changelog\n## 1.0.24\nWhat is new in this version: krew gets a card board and a new version of the dashboard."}])
    krew.close()
    idx = ix.Index(tmp_path / "i.db", None)
    idx.upsert("kit", [{"ref": "CHANGELOG.md", "title": "CHANGELOG.md", "mtime": 1.0,
                        "text": "# Changelog\n## 1.0.25\nNew: she answers her name within a second. A version of the wake that is quicker."}])
    extra = [("krew", str(tmp_path / "krew.db"), False)]
    hits = idx.query("what is new in this version", 4, extra=extra)
    assert hits[0]["source"] == "kit", hits
    # a plain question is not touched by the rule
    plain = idx.query("card board dashboard", 4, extra=extra)
    assert plain[0]["source"] == "krew:kit"
