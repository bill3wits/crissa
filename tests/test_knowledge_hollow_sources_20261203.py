"""Her lookup index, three faults found 12-03 (foreman 02), and the guard that keeps the suite off her live state home.

(a) her day files say asked / remembered; the reader looked for asks / kept only (16 of his 25 day files gave nothing);
(b) a source that read nothing where it should (no release repos named, no approved folder, an approved folder that is
    gone) said ok: now the panel's tile is warn with a plain line;
(c) tests/conftest.py refuses a run whose state home is a live ~/.crissa (TESTS_ON_LIVE_STATE_HOME=1 overrides).
No model, network service or sound."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "knowledge", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_knowledge import refresh, sources  # noqa: E402


def test_her_day_files_are_read_with_the_keys_she_writes(tmp_path):
    p = tmp_path / "2026-12-02.json"
    p.write_text(json.dumps({"day": "2026-12-02", "asked": ["What are your tools?"], "shown": [],
                             "remembered": ["light board is on at port 8799"]}))
    text = sources._day_text(p)
    assert "What are your tools?" in text and "light board is on" in text


def test_the_old_day_keys_still_read(tmp_path):
    p = tmp_path / "d.json"
    p.write_text(json.dumps({"day": "d", "asks": ["old ask"], "kept": ["old keep"]}))
    assert "old ask" in sources._day_text(p) and "old keep" in sources._day_text(p)


def test_an_empty_release_list_is_a_warning():
    ctx = {"cfg": {"release": {"repos": {}}}, "cache": "/nonexistent", "notes": {}}
    assert list(sources.collect_release(ctx, {})) == []
    assert "no repositories are named" in ctx["empty"]["release"]


def _files_ctx(tmp_path, folders):
    home = tmp_path / "home"
    (home / "knowledge").mkdir(parents=True)
    (home / "knowledge" / "scan.json").write_text(json.dumps({"approved": True, "folders": folders}))
    return {"home": home, "notes": {}}


def test_approved_with_no_folder_is_a_warning(tmp_path):
    ctx = _files_ctx(tmp_path, [])
    list(sources.collect_files(ctx, {}))
    assert "no folder is named" in ctx["empty"]["files"]


def test_an_approved_folder_that_is_gone_is_a_warning(tmp_path):
    real = tmp_path / "docs"
    real.mkdir()
    (real / "a.md").write_text("hello")
    ctx = _files_ctx(tmp_path, [str(real), str(tmp_path / "pytest-of-someone" / "gone")])
    got = list(sources.collect_files(ctx, {}))
    assert any("a.md" in d["ref"] for d in got)                       # the real folder is still read
    assert "1 of 2 approved folders does not exist" in ctx["empty"]["files"]


def test_a_folder_that_reads_is_no_warning(tmp_path):
    real = tmp_path / "docs"
    real.mkdir()
    ctx = _files_ctx(tmp_path, [str(real)])
    list(sources.collect_files(ctx, {}))
    assert "files" not in (ctx.get("empty") or {})


def test_the_panel_tile_is_warn_and_says_what_read_nothing():
    st = {"sources": {"kit": {"ok": True, "stats": {"seen": 80}, "label": "this kit"},
                      "release": {"ok": True, "stats": {}, "label": "the release", "empty": "no repositories are named"}}}
    v = refresh.status_view(st, {"docs": 80})
    assert v["level"] == "warn" and v["headline"].startswith("the release read nothing")
    assert v["sources"]["release"]["ok"] is False and v["sources"]["release"]["note"] == "no repositories are named"
    assert v["sources"]["kit"]["ok"] is True


def test_no_hollow_source_keeps_the_tile_ok():
    st = {"sources": {"kit": {"ok": True, "stats": {"seen": 80}, "label": "this kit"}}}
    assert refresh.status_view(st, {"docs": 80})["level"] == "ok"


# ---- (c) the suite's own guard -----------------------------------------------------------------------------------------
def _guard():
    sys.path.insert(0, str(ROOT / "tests"))
    import conftest
    return conftest.live_state_home_refusal


def test_the_suite_refuses_a_live_state_home(tmp_path, monkeypatch):
    import pwd
    fake_pw = tmp_path / "pw"
    live = fake_pw / ".crissa"
    live.mkdir(parents=True)
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: type("P", (), {"pw_dir": str(fake_pw)})())
    refuse = _guard()
    assert "a live install's own" in refuse({"CRISSA_HOME": str(live), "CRISSA_HOME": str(live)})
    assert refuse({"CRISSA_HOME": str(live), "CRISSA_HOME": str(live), "TESTS_ON_LIVE_STATE_HOME": "1"}) == ""
    assert refuse({"CRISSA_HOME": str(tmp_path / "scratch"), "CRISSA_HOME": str(tmp_path / "scratch")}) == ""


def test_a_live_home_that_does_not_exist_is_not_refused(tmp_path, monkeypatch):
    import pwd
    fake_pw = tmp_path / "pw"
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: type("P", (), {"pw_dir": str(fake_pw)})())
    assert _guard()({"CRISSA_HOME": str(fake_pw / ".crissa"), "CRISSA_HOME": str(fake_pw / ".crissa")}) == ""
