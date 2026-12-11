"""b28 B3: her tool `update_item` (status | update | go_back) and the skill text that tells her how to run an update for a
person (build 28). PASS / FAIL IS ONLY the fixed checks in lib/crissa_item_update.py: the skill is text, and the tool calls
the governed path and nothing else (no prune: removing things is the Control Panel's, by the person's hand). The Update key
works without this tool. Offered only for the identified User, never a guest. Fakes: a temp home, no network, no card."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import test_item_update_20261210 as T  # noqa: E402
import crissa_item_update as iu  # noqa: E402
from crissa_bridge import display_call, skills, tool_loader as L, update_item_call as U  # noqa: E402


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    T._install(h, "v0.46.2", current="v0.46.2")
    return h


def _sync(fn):
    fn()


def _asker(mp, level="bau", voice=True):
    U.note_asker(level, voice)


def test_a_guest_is_refused_and_nothing_runs(tmp_path, home):
    it, _ = T._item(tmp_path)
    for lvl, voice in (("guest", False), ("silent", False), ("deny", False), (None, False), ("bau", False)):
        U.note_asker(lvl, voice)
        out = U.run("update_item", {"action": "update"}, item=it, spawn=lambda fn: pytest.fail("ran for a non-User"))
        assert "only for the person" in out.lower(), (lvl, out)
    assert iu.status(it)["current"] == "v0.46.2"


def test_status_reports_current_previous_trial_and_the_last_result(tmp_path, home):
    it, _ = T._item(tmp_path)
    U.note_asker("bau", True)
    out = U.run("update_item", {"action": "status"}, item=it)
    assert "v0.46.2" in out and "newer tested version is v0.46.3" in out and "on trial" not in out
    assert iu.update(it)["ok"]
    out = U.run("update_item", {"action": "status"}, item=it)
    assert "v0.46.3" in out and "v0.46.2" in out and "on trial" in out.lower() and "do not say it worked" in out.lower()
    iu.confirm_trial(it)
    out = U.run("update_item", {"action": "status"}, item=it)
    assert "on trial" not in out and "confirmed" in out.lower()


def test_status_says_when_an_update_rolled_itself_back(tmp_path, home):
    it, _ = T._item(tmp_path)
    U.note_asker("bau", True)
    iu.update(it)
    iu.trial_failed(it, "the first job ended in an error")
    out = U.run("update_item", {"action": "status"}, item=it)
    assert "did not work (the first job ended in an error)" in out and "v0.46.2 is back in use" in out


def test_update_returns_each_steps_plain_result_and_never_claims_it_worked(tmp_path, home):
    it, _ = T._item(tmp_path)
    U.note_asker("bau", True)
    out = U.run("update_item", {"action": "update"}, item=it, spawn=_sync)
    for step in ("build", "smoke test", "switch"):
        assert step in out
    assert "on trial" in out.lower() and "first finished picture" in out.lower()
    assert "Do not say it worked" in out
    assert json.loads((it.base / "item-update.json").read_text())["trial"]["version"] == "v0.46.3"


def test_update_on_a_failed_smoke_test_says_so_and_the_old_version_stays(tmp_path, home):
    steps = T.Steps(commit="0" * 40)
    it, _ = T._item(tmp_path, steps)
    U.note_asker("bau", True)
    out = U.run("update_item", {"action": "update"}, item=it, spawn=_sync)
    assert "failed" in out.lower() and "v0.46.2" in out
    assert iu.status(it)["current"] == "v0.46.2" and iu.status(it)["trial"] == {}


def test_update_refuses_while_busy_offline_or_already_running(tmp_path, home):
    it, w = T._item(tmp_path, busy="A render job is running.")
    U.note_asker("bau", True)
    assert "render job" in U.run("update_item", {"action": "update"}, item=it, spawn=lambda fn: pytest.fail("ran busy"))
    it2, _ = T._item(tmp_path, CRISSA_OFFLINE="1")
    assert "ffline" in U.run("update_item", {"action": "update"}, item=it2, spawn=lambda fn: pytest.fail("ran offline"))
    it3, _ = T._item(tmp_path)
    iu._progress(it3, running=True, pid=__import__("os").getpid(), step="build", line="Building")
    assert "already running" in U.run("update_item", {"action": "update"}, item=it3, spawn=lambda fn: pytest.fail("ran twice"))


def test_update_with_nothing_newer_says_so(tmp_path, home):
    it, _ = T._item(tmp_path, rows=[T._row("v0.46.2")])
    U.note_asker("bau", True)
    assert "no newer" in U.run("update_item", {"action": "update"}, item=it, spawn=lambda fn: pytest.fail("x")).lower()


def test_go_back_returns_to_the_previous_version(tmp_path, home):
    it, _ = T._item(tmp_path)
    U.note_asker("bau", True)
    assert "no earlier version" in U.run("update_item", {"action": "go_back"}, item=it)
    iu.update(it)
    out = U.run("update_item", {"action": "go_back"}, item=it)
    assert "v0.46.2" in out and iu.status(it)["current"] == "v0.46.2"


def test_there_is_no_prune_and_an_unknown_action_is_refused(tmp_path, home):
    it, _ = T._item(tmp_path)
    U.note_asker("bau", True)
    T._old(home, "v0.40.0", 10)
    assert "status, update or go_back" in U.run("update_item", {"action": "prune"}, item=it)
    assert (it.base / "v0.40.0").is_dir()
    assert U.TOOL["function"]["parameters"]["properties"]["action"]["enum"] == ["status", "update", "go_back"]


def test_the_tool_is_dark_until_its_switch_and_offered_with_it(monkeypatch):
    monkeypatch.delenv("CRISSA_AGENT_UPDATES", raising=False)
    assert U.tools() == [] and not U.handles("update_item")
    monkeypatch.setenv("CRISSA_AGENT_UPDATES", "1")
    assert [t["function"]["name"] for t in U.tools()] == ["update_item"] and U.handles("update_item")


def test_the_tool_is_never_public_for_a_non_user():
    from crissa_bridge import public_tools
    assert not public_tools.is_public("update_item")


def test_the_bridge_dispatches_it_and_notes_who_asks():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "display_call.py").read_text()
    assert "update_item_call.handles" in src and "update_item_call.tools()" in src
    eb = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert "update_item_call.note_asker(level, user_voice)" in eb


# ---- the manifests and the skill text ----------------------------------------------------------------------------------
def _manifest(i):
    return json.loads((ROOT / "modules" / "tools" / i / "tool.json").read_text())


def test_the_tool_manifest_is_well_formed_and_named_for_its_folder():
    m = _manifest("update_item")
    assert L.check_manifest(m, "update_item") == "" and m["kind"] == "tool" and m["switch"] == {"env": "CRISSA_AGENT_UPDATES", "default": "off"}
    assert m["provides"] == ["update_item"] and m["test"].startswith("tests/ear/bridge/test_update_item_20261210.py::")


def test_the_skill_manifest_is_well_formed_and_never_greyed_the_tool_gates_it():
    m = _manifest("update-item")
    assert L.check_manifest(m, "update-item") == "" and m["kind"] == "skill" and m["needs"]["env"] == []
    # the skill's own metadata names update_item, so skills.py leaves it out of her turn while the tool is not offered
    assert "update_item" in SKILL


SKILL = (ROOT / "modules" / "ear" / "skills" / "update-item" / "SKILL.md").read_text(encoding="utf-8")


def test_the_skill_text_fits_the_skill_format_and_names_only_tools_that_exist():
    m = re.match(r"^---\nname: update-item\ndescription: (.+)\nmetadata:\n(?:  .+\n)+---\n", SKILL)
    assert m, SKILL[:200]
    assert skills.DESC_MIN <= len(m.group(1)) <= skills.DESC_MAX and skills.NAME_RE.match("update-item")
    assert len(SKILL.split("---\n", 2)[2]) <= skills.BODY_MAX
    tools_line = re.search(r'tools: "([^"]+)"', SKILL).group(1).split()
    assert "update_item" in tools_line and set(tools_line) <= {"update_item", "display", "remember"}


def test_the_skill_carries_the_foremans_rules():
    t = SKILL.lower()
    for need in ("never while the person is in the middle of something", "release notes", "room", "on trial",
                 "rolled back", "never say an update worked", "fixed checks", "cannot override", "does not need the krew"):
        assert need in t, need
    assert "prune" not in t.replace("never prune", "") or "never prune" in t
    assert not re.search(r"\b(he|she|him|her|his)\b", t.replace("the person", "")), "a pronoun for the person or the agent"


def test_status_says_a_first_pull_that_did_not_draw_in_the_pages_words(tmp_path, home):
    """B7 fix: the newest release was the first pull and its first job failed: no version to go back to."""
    it, _ = T._item(tmp_path)
    d = iu.record(it)
    d["failed_on_trial"] = {"v0.49.0": {"why": "boom", "at": 1_800_000_000.0}}
    d["rolled_back"] = {"from": "v0.49.0", "to": "", "why": "boom", "at": 1_800_000_000.0, "pull_tested": True}
    iu._save(it, d)
    U.note_asker("bau", True)
    out = U.run("update_item", {"action": "status"}, item=it)
    assert "ComfyUI v0.49.0 did not draw on this computer. The Pull key now installs the tested version." in out
