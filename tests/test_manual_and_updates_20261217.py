"""b30: her manual (tool manifests, skills, workspace as pages her lookups read) and the ONE updates check.
A tmp home and a fake network; nothing live is touched and no connection is opened."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "modules" / "knowledge", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import crissa_manual as M  # noqa: E402
import crissa_updates_check as U  # noqa: E402
from crissa_bridge import own_tools as O  # noqa: E402


def _tool(pack: Path, tid: str, title: str, **extra) -> None:
    d = pack / "modules" / "tools" / tid
    d.mkdir(parents=True)
    m = {"schema": "crissa-tool/v1", "id": tid, "title": title, "provides": [tid], "kind": "tool",
         "switch": {"env": "CRISSA_T_" + tid.upper().replace("-", "_"), "default": "on"},
         "permissions": {"writes_local": tid == "project", "writes_confined": True, "calls_out": tid == "web"}}
    m.update(extra)
    (d / "tool.json").write_text(json.dumps(m))


def _skill(root: Path, name: str, desc: str) -> None:
    d = root / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: %s\ndescription: %s\n---\n\n# %s\n" % (name, desc, name))


@pytest.fixture
def world(tmp_path):
    pack, home = tmp_path / "pack", tmp_path / "home"
    _tool(pack, "project", "A folder per piece of work")
    _tool(pack, "calculate", "Exact arithmetic for deal numbers", verbs=["add", "divide"], when="a number must be right")
    _tool(pack, "mystery", "A new tool nobody mapped yet", switch={"env": "CRISSA_T_MYSTERY", "default": "off"})
    _skill(pack / "modules" / "ear" / "skills", "new-project", "Use when work takes several sittings.")
    _skill(home / "skills", "weekly-note", "Use when the User wants a Friday note.")
    docs = home / "documents"
    (docs / "Library" / "Books").mkdir(parents=True)
    (docs / "Library" / "Books" / "moby.txt").write_text("Call me Ishmael.")
    (docs / "Library" / "Studies").mkdir()
    (docs / "Projects" / "Stockdale Package").mkdir(parents=True)
    (docs / "Projects" / "Stockdale Package" / "README.md").write_text(
        "# Stockdale Package\n\nWhat it is: investor packet\nFor whom: Stockdale\nStatus: doing\nPieces: 3 (1 done, 0 for review)\n")
    (docs / "Projects" / "Stockdale Package" / "PLAN.md").write_text("# Plan\n\nGoal: fill the packet\n")
    (docs / "Intake" / "Done").mkdir(parents=True)
    (docs / "Intake" / "Refused").mkdir()
    (docs / "Intake" / "lease.pdf").write_text("x")
    return pack, home


def test_tools_by_area_with_state_and_unmapped_in_other(world):
    pack, _home = world
    rows = {r["id"]: r for r in M.tool_rows(pack, env={})}
    assert rows["project"]["area"] == "Projects and jobs" and rows["calculate"]["area"] == "Documents"
    assert rows["mystery"]["area"] == "Other" and rows["mystery"]["state"] == "off"
    on = {r["id"]: r for r in M.tool_rows(pack, env={"CRISSA_T_MYSTERY": "1"})}
    assert on["mystery"]["state"] == "on"
    page = M.tools_page(list(rows.values()))
    assert "## Documents" in page and "Verbs: add, divide." in page and "Use when: a number must be right." in page
    assert "off until CRISSA_T_MYSTERY is set" in page


def test_skills_hers_first_then_the_kits(world):
    pack, home = world
    got = M.skill_rows(pack, home)
    assert [s["name"] for s in got] == ["weekly-note", "new-project"] and got[0]["where"] == "hers"


def test_workspace_counts_and_projects(world):
    _pack, home = world
    w = M.workspace(home)
    assert {r["name"]: r["files"] for r in w["library"]} == {"Books": 1, "Studies": 0}
    assert w["projects"][0]["goal"] == "fill the packet" and w["projects"][0]["status"] == "doing"
    assert w["intake"]["waiting"] == 1 and "lease.pdf" in w["intake"]["names"]
    page = M.workspace_page(w)
    assert "Stockdale Package: investor packet; for Stockdale; doing" in page


def test_pages_written_once_and_rewritten_only_on_change(world):
    pack, home = world
    first = M.write_pages(home, pack, env={})
    assert set(first["written"]) == {"tools.md", "skills.md", "workspace.md", "tools-catalog.md"}
    assert first["tools"] == 3 and first["skills"] == 2 and first["projects"] == 1
    assert M.write_pages(home, pack, env={})["written"] == []
    _tool(pack, "board", "The board")
    again = M.write_pages(home, pack, env={})
    assert set(again["written"]) == {"tools.md", "tools-catalog.md"}
    cat = (home / "memory" / "docs" / "tools-catalog.md").read_text()
    assert "Tools (4)" in cat and "board" in cat and "weekly-note" in cat


def test_kill_switch_writes_nothing(world):
    pack, home = world
    assert M.write_pages(home, pack, env={"CRISSA_MANUAL": "0"}) == {"written": [], "off": True}
    assert not (home / "memory" / "manual").exists()


def test_inventory_sheet_is_short_and_has_no_pronoun_of_her(world):
    pack, home = world
    text = M.inventory_text(home, pack, env={})
    assert "Documents: calculate" in text and "Skills (2): weekly-note, new-project" in text
    assert "Library: Books 1; Studies 0" in text and "Projects (1): Stockdale Package" in text
    assert "Other" not in text and "Present but switched off on this install (1): mystery" in text   # not promised as a tool
    assert len(text) <= M.SHEET_CHARS
    assert not [w for w in text.lower().replace(",", " ").split() if w in ("her", "she")]
    assert M.is_inventory_ask("What can you do?") and M.is_inventory_ask("what's in your workspace")
    assert not M.is_inventory_ask("what is the capital of France")


def test_recall_answers_the_inventory_and_the_index_reads_the_pages(world, monkeypatch):
    pack, home = world
    mem = home / "memory"
    for k, v in {"PACK_ROOT": pack, "HOME": home, "MEM": mem, "DB": mem / "index.db", "MEMORIES": mem / "memories.jsonl",
                 "DOCS": mem / "docs", "DAYS": mem / "days"}.items():
        monkeypatch.setattr(O, k, v)
    monkeypatch.setenv("CRISSA_PLACES", "")
    monkeypatch.setenv("CRISSA_RECALL_LANE", "0")
    got = O.recall("what can you do")
    assert got.startswith("found") and "Tools by area" in got and "Stockdale Package" in got
    r = O.reindex()
    assert "tools.md" in r["pages"] and r["reread"] >= 3 and r["lane"] == ""
    kinds = O.counts()
    assert kinds.get("manual") == 3 and kinds.get("document") == 1      # the catalog is a document
    assert "Stockdale" in O.recall("investor packet Stockdale")
    assert "[manual: calculate]" in O.recall("exact arithmetic deal numbers")   # a tool is a passage of its own
    long_ = M.inventory_text(home, pack, env={}, limit=300)
    assert "Library: Books 1" in long_ and "Projects (1): Stockdale Package" in long_    # the workspace is never cut
    # a lookup that is not an inventory ask still goes the ordinary way
    assert O.recall("zebra quantum").startswith("found nothing")


def test_lane_source_collects_the_manual(world, monkeypatch):
    pack, home = world
    from crissa_knowledge import sources as S
    assert "manual" in S.NAMES and "manual" in S.COLLECT and S.every_s("manual") == 600.0
    docs = list(S.collect_manual({"home": home, "pack": pack}, {}))
    assert {d["title"] for d in docs} == {"manual: tools", "manual: skills", "manual: workspace"}


# ---- the updates check ------------------------------------------------------------------------------------------------
def _fake(latest_kit="v1.0.30", comfy="v0.49.0"):
    seen = []

    def fetch(url):
        seen.append(url)
        if "/releases/latest" in url:
            return {"tag_name": latest_kit}
        if "/tags" in url:
            return [{"name": comfy}, {"name": "v0.48.1"}]
        if "huggingface" in url:
            return {"sha": "abcdef1234567890"}
        raise OSError("no such fake: " + url)
    return fetch, seen


@pytest.fixture
def kit(tmp_path):
    pack, home = tmp_path / "pack", tmp_path / "home"
    (pack / "config").mkdir(parents=True)
    (pack / "VERSION").write_text("1.0.29\n")
    (pack / "config" / "knowledge-release.json").write_text(json.dumps({"repos": {"crissa": "https://github.com/acme/crissa"}}))
    home.mkdir()
    return pack, home


ENV = {"CRISSA_RENDER_UPDATES": "1", "CRISSA_OFFLINE": "0", "CRISSA_UPDATE": "1"}


def test_check_needs_a_press_or_the_night_switch(kit):
    pack, home = kit
    fetch, seen = _fake()
    assert U.check(home, pack, ENV, fetch)["ok"] is False and seen == []          # nothing by itself
    off = U.check(home, pack, ENV, fetch, night=True)
    assert off["error"] == "The nightly check is off." and seen == []


def test_press_finds_a_newer_kit_and_render_and_adds_one_todo_once(kit):
    pack, home = kit
    fetch, seen = _fake()
    out = U.check(home, pack, ENV, fetch, press=True, now=1000.0, lane=False)
    assert out["kit"]["running"] == "1.0.29" and out["kit"]["latest"] == "v1.0.30" and out["kit"]["newer"]
    assert out["line"].startswith("Update available: Crissa v1.0.30 (you run 1.0.29)")
    assert "Nothing was installed" in out["line"] and "docs come with the kit" in out["docs"]
    assert any("api.github.com/repos/acme/crissa/releases/latest" in u for u in seen)
    todo = (home / "memory" / "todo.jsonl").read_text().splitlines()
    assert len(todo) == 1 and json.loads(todo[0])["text"].startswith("Update available: Crissa v1.0.30")
    U.check(home, pack, ENV, fetch, press=True, now=2000.0, lane=False)           # the same words: no second item
    assert len((home / "memory" / "todo.jsonl").read_text().splitlines()) == 1
    v = U.view(home, ENV)
    assert v["line"].startswith("Update available") and v["checked"] and v["nightly"] is False


def test_nothing_newer_says_so_and_adds_no_todo(kit):
    pack, home = kit
    fetch, _ = _fake(latest_kit="v1.0.29", comfy="v0.48.1")
    out = U.check(home, pack, ENV, fetch, press=True, lane=False)
    assert out["ok"] and out["line"] == "Everything checked is up to date." and out["newer"] == []
    assert not (home / "memory" / "todo.jsonl").exists()


def test_a_refusal_makes_no_call(kit):
    pack, home = kit
    fetch, seen = _fake()
    out = U.check(home, pack, dict(ENV, CRISSA_OFFLINE="1"), fetch, press=True)
    assert out["ok"] is False and "Offline" in out["error"] and seen == []
    assert U.check(home, pack, dict(ENV, CRISSA_UPDATES_CHECK="0"), fetch, press=True)["ok"] is False and seen == []


def test_no_answer_is_said_as_no_answer(kit):
    pack, home = kit

    def down(url):
        raise OSError("down")
    out = U.check(home, pack, ENV, down, press=True, lane=False)
    assert out["ok"] is False and "no answer" in out["line"]


def test_nightly_by_the_panel_tick_or_the_environment(kit):
    pack, home = kit
    assert U.nightly(home, {}) is False
    U.set_nightly(True, home)
    assert U.nightly(home, {}) is True and U.nightly(home, {"CRISSA_UPDATES_NIGHTLY": "0"}) is False
    fetch, _ = _fake()
    out = U.check(home, pack, ENV, fetch, night=True, lane=False)
    assert out["ok"] and out["by"] == "night"


def test_docs_are_asked_to_read_again_on_a_press_through_the_lane(kit):
    pack, home = kit
    fetch, _ = _fake(latest_kit="v1.0.29", comfy="v0.48.1")
    asked = []
    out = U.check(home, pack, dict(ENV, CRISSA_KNOWLEDGE_URL="http://lane.test"), fetch, press=True,
                  post=lambda url, body: asked.append((url, body)) or True)
    assert asked == [("http://lane.test/v1/refresh", {"source": "release,manual,kit"})]
    assert out["docs"] == "The docs were asked to read again."


def test_dream_housekeeping_runs_the_reindex_and_the_night_check_only_when_on(kit):
    pack, home = kit
    from crissa_bridge import dream
    calls = []
    got = dream.housekeeping(home, {}, reindex=lambda: {"pages": ["a"], "reread": 2, "lane": ""},
                             check=lambda **k: calls.append(k) or {"ok": True, "line": "x"})
    assert got == {"manual": {"pages": 1, "reread": 2, "lane": ""}} and calls == []
    U.set_nightly(True, home)
    got = dream.housekeeping(home, {}, reindex=lambda: {}, check=lambda **k: calls.append(k) or {"ok": True, "line": "x"})
    assert got["updates"] == {"ok": True, "line": "x"} and calls[0]["night"] is True


def test_the_bridge_start_reindexes_in_the_background(monkeypatch):
    from crissa_bridge import ear_bridge as B
    ran = []
    t = B._start_manual_reindex(wait_s=0.0, run=lambda: ran.append(1) or {"pages": [], "reread": 0, "lane": ""})
    t.join(2)
    assert ran == [1]
    monkeypatch.setenv("CRISSA_MANUAL", "0")
    assert B._start_manual_reindex(wait_s=0.0, run=lambda: ran.append(2)) is None and ran == [1]


def test_the_panel_pages_carry_the_same_row():
    for f in ("crissa-panel.html", "voiceonly-panel.html"):
        s = (ROOT / "display" / f).read_text()
        assert 'id="updCheck"' in s and 'id="updNightly"' in s and 'action:"check"' in s and 'action:"nightly"' in s
