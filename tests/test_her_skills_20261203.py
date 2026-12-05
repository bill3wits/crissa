"""Her written skills (modules/ear/crissa_bridge/skills.py, dark: CRISSA_SKILLS=1; build 25, design share
DESIGN-20261130-her-skill-builder.md, Grok's review fixes 1 and 8): one stable line naming her skills on a turn that
offers tools, the body of the one his words ask for, the tool `skill` (save / list / show / delete), and a skill is never
read out at length (one line, the rest on her sheet). No model, network service or sound; the skills folder is a tmp_path."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import skills  # noqa: E402

LIGHT = (ROOT / "modules" / "ear" / "skills" / "light-board" / "SKILL.md")
KNOWN = {"display", "recall", "read_source", "remember", "web_read", "team", "skill"}


def _write(root: Path, name: str, desc: str, body: str = "## Steps\n1. display it.", tools: str | None = None) -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    meta = ("metadata:\n  tools: \"%s\"\n" % tools) if tools is not None else ""
    (d / "SKILL.md").write_text("---\nname: %s\ndescription: %s\n%s---\n%s\n" % (name, desc, meta, body))
    return d


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "ROOT", tmp_path / "skills")
    monkeypatch.setattr(skills, "SHIPPED", tmp_path / "shipped")        # the kit's own skills: tested on their own
    monkeypatch.setattr(skills, "LOG", tmp_path / "logs" / "skills.jsonl")
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    skills.turn_start()
    return tmp_path


def test_dark_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_SKILLS", raising=False)
    assert skills.tools() == [] and not skills.handles("skill")
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    assert skills.tools()[0]["function"]["name"] == "skill" and skills.handles("skill")


# ---- the turn ------------------------------------------------------------------------------------------------------------
def test_one_line_names_every_skill_capped(world):
    for i in range(14):
        _write(world / "skills", "skill-%02d" % i, "Use when he asks for thing %d. " % i + "x" * 400)
    line, hit = skills.turn_text("hello there", ["display"])
    assert hit == "" and line.startswith(skills.LINE_HEAD)
    assert line.count("skill-") == 12 and "skill-11:" in line and "skill-12" not in line     # 12, sorted by name
    assert ("x" * 301) not in line and ("x" * 270) in line                                   # 300 characters each


def test_the_body_only_on_a_matching_turn_and_capped(world):
    _write(world / "skills", "morning-news", "Use when he asks for the morning news or headlines today.",
           body="## Steps\n1. web_search the news.\n" + "y" * 5000)
    _write(world / "skills", "light-board", "Use when he asks to split a small job into parallel pieces.")
    t, hit = skills.turn_text("what's the weather", ["display", "web_search"])
    assert hit == "" and "A SKILL OF YOURS" not in t
    t, hit = skills.turn_text("can you put that on the light board", ["display"])
    assert hit == "light-board" and "A SKILL OF YOURS FITS THIS REQUEST: light-board" in t
    t, hit = skills.turn_text("give me the morning news headlines", ["display"])
    assert hit == "morning-news"
    body = t.split("The skill:\n", 1)[1]
    assert len(body) <= skills.BODY_MAX + 60 and "never read these steps aloud" in t


def test_a_skill_naming_a_tool_this_turn_lacks_is_left_out(world):
    _write(world / "skills", "team-split", "Use when he asks to split work for the team.", tools="display team")
    assert skills.turn_text("split work for the team", ["display"]) == ("", "")
    assert skills.turn_text("split work for the team", ["display", "team"])[1] == "team-split"


def test_off_her_turn_is_byte_for_byte_as_before(monkeypatch, tmp_path):
    from crissa_bridge import ear_bridge as eb
    tools = [{"type": "function", "function": {"name": n, "description": "Does %s." % n}} for n in ("display", "recall")]
    got = {}

    class Captured(Exception):
        pass

    def cap(url, payload, **kw):
        got["p"] = payload
        raise Captured()
    monkeypatch.setattr(eb, "_stream_chat_text_raw", cap)
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: tools)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "",
                                                   "model": "m", "voice": "crissa", "session_header": ""})
    monkeypatch.setattr(eb, "model_line", lambda gw: "")

    def turn(words, meta):
        got.clear()
        try:
            eb.crissa_reply(words, person_id="u", presence={"headcount": 1, "people": []}, level="bau", user_voice=True,
                          reply_meta=meta)
        except Exception:  # noqa: BLE001 - the captured request is what is checked
            pass
        return got["p"]

    monkeypatch.setattr(skills, "ROOT", tmp_path / "none")
    monkeypatch.setattr(skills, "SHIPPED", tmp_path / "none-shipped")
    monkeypatch.delenv("CRISSA_SKILLS", raising=False)
    base = turn("put it on the light board", {})
    monkeypatch.setattr(skills, "ROOT", tmp_path / "skills")
    _write(tmp_path / "skills", "light-board", "Use when he asks to split a small job into parallel pieces.")
    meta: dict = {}
    off = turn("put it on the light board", meta)
    assert json.dumps(off["messages"], sort_keys=True) == json.dumps(base["messages"], sort_keys=True)
    assert off.get("tools") == base.get("tools") and "skill_note" not in meta
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    meta = {}
    on = turn("put it on the light board", meta)
    assert "light-board: Use when" in on["messages"][0]["content"] and meta.get("skill_note") == "light-board"


# ---- the tool ------------------------------------------------------------------------------------------------------------
def _save(**kw):
    a = dict(name="morning-news", description="Use when he asks for the morning news or what is new today.",
             when="He asks for the news.", steps="1. display the headlines.", done="Three headlines shown.",
             tools="display", known=KNOWN)
    a.update(kw)
    return skills.save(**a)


def test_save_writes_one_file_and_logs_it(world):
    line, text = _save()
    assert line.startswith("saved: morning-news") and text is not None
    files = [p.relative_to(world / "skills").as_posix() for p in (world / "skills").rglob("*") if p.is_file()]
    assert files == ["morning-news/SKILL.md"]
    s = skills.get("morning-news")
    assert s["tools"] == ["display"] and "## Steps" in s["body"]
    row = json.loads((world / "logs" / "skills.jsonl").read_text().splitlines()[-1])
    assert row["action"] == "save" and row["name"] == "morning-news"


@pytest.mark.parametrize("bad", ["../escape", "a/b", "Morning", "two--hyphens", "-lead", "trail-", "", "x" * 65])
def test_a_bad_name_refuses(world, bad):
    assert _save(name=bad)[0].startswith("NOT DONE: a name")
    assert not (world / "escape").exists()


def test_refusals(world):
    assert _save(description="short")[0].startswith("NOT DONE: the description")
    assert _save(steps="")[0].startswith("NOT DONE: a skill needs its steps")
    assert _save(tools="display terminal")[0] == "NOT DONE: you have no tool named terminal"
    skills.note_call("web_read")
    assert "read the web" in _save()[0]
    skills.turn_start()
    assert _save()[0].startswith("saved")


def test_a_symlinked_skills_folder_refuses(world):
    elsewhere = world / "elsewhere"
    elsewhere.mkdir()
    os.symlink(elsewhere, world / "skills")
    assert "link" in _save()[0]
    assert list(elsewhere.iterdir()) == []


def test_list_show_delete_round_trip(world):
    _save()
    _save(name="light-board", description="Use when he asks to split a small job into parallel pieces.")
    assert skills.list_all().startswith("2 skills: light-board (")
    shown = []
    got = skills.run("skill", {"action": "show", "name": "morning-news"},
                     show=lambda t, x: shown.append((t, x)) or "shown: document")
    assert got.startswith("shown on the sheet: morning-news") and shown[0][0] == "Skill: morning-news"
    assert "do not read its steps aloud" in got
    assert skills.run("skill", {"action": "delete", "name": "morning-news"}) == "deleted: morning-news"
    assert (world / "skills" / "light-board" / "SKILL.md").is_file()
    assert not (world / "skills" / "morning-news").exists()
    assert skills.run("skill", {"action": "delete", "name": "morning-news"}).startswith("NOT DONE")


def test_a_saved_skill_goes_on_her_sheet_through_the_bridge(world, monkeypatch):
    from crissa_bridge import display_call
    monkeypatch.setattr(skills, "_known_tools", lambda: KNOWN)
    posted = []
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "s0", "function": {"name": "skill", "arguments": json.dumps({
        "action": "save", "name": "tea-time", "description": "Use when he asks for a reminder about tea time.",
        "steps": "1. remember it.", "tools": "remember"})}}])
    ran = display_call.run(c, "http://127.0.0.1:9", post=lambda url, body: posted.append(body) or {"result": "shown"})
    assert ran[0]["result"].startswith("saved: tea-time")
    assert posted[0]["name"] == "display" and posted[0]["arguments"]["title"] == "Skill: tea-time"


def test_the_module_runs_nothing_and_reaches_nothing():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "skills.py").read_text()
    for bad in ("subprocess", "import urllib", "import socket", "import requests", "os.system", "exec(", "eval("):
        assert bad not in src


def test_the_shipped_light_board_example_uses_her_team_and_no_shell():
    s = skills.parse(LIGHT.read_text())
    assert s["name"] == "light-board" == LIGHT.parent.name and skills.NAME_RE.match(s["name"])
    assert skills.DESC_MIN <= len(s["description"]) <= skills.DESC_MAX
    assert set(s["tools"]) <= {"display", "remember", "team", "recall", "read_source"} and "team" in s["tools"]
    assert "verb=file" in s["body"] and "```" not in s["body"] and "openmausbot" not in s["body"].lower()
    assert len(s["body"]) <= skills.BODY_MAX


# ---- a skill is never read aloud (Grok's fix 8) ----------------------------------------------------------------------------
def test_one_line_is_her_first_sentence():
    assert skills.one_line("I'll split it into three pieces. First, the draft. Then the check.") == (
        "I'll split it into three pieces.", "First, the draft. Then the check.")
    assert skills.one_line("Short and done.") == ("Short and done.", "")
    line, rest = skills.one_line("word " * 100)
    assert len(line) <= skills.ONE_LINE_MAX + 1 and line.endswith(".") and rest


def test_a_skill_turn_says_one_line_and_shows_the_rest(monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    shown = []
    long = "Sure, I'll put that on the light board. " + "Step one is to recall the board and read it. " * 20
    got = eb.skill_one_line(long, {"skill_note": "light-board"}, show=lambda t, x: shown.append((t, x)) or "shown")
    assert got == "Sure, I'll put that on the light board." and shown[0][0] == "Skill: light-board"
    assert shown[0][1].startswith("Step one")
    after = eb.skill_one_line(eb.AfterTool(long), {"skill_read": True, "page_shown": True},
                              show=lambda t, x: pytest.fail("a page is already up"))
    assert getattr(after, "after_tool", False) and after == "Sure, I'll put that on the light board."
    assert eb.skill_one_line("Done.", {"skill_note": "x"}, show=lambda t, x: pytest.fail("nothing to show")) == "Done."


def test_a_recalled_skill_is_seen(world):
    _write(world / "skills", "light-board", "Use when he asks to split a small job into parallel pieces.")
    hit = [{"name": "recall", "result": "found (name the file when you answer):\n[memory: document: light-board] "
                                        "Light board. Crissa manages small parallel pieces here."}]
    assert skills.read_a_skill(hit)
    assert skills.read_a_skill([{"name": "read_source", "result": "x/skills/morning-news/SKILL.md (part 1 of 2):\n..."}])
    assert skills.read_a_skill([{"name": "recall", "result": "found:\n[kit: x]\ndescription: Use when he asks"}])
    assert skills.read_a_skill([{"name": "skill", "args": json.dumps({"action": "show", "name": "light-board"}),
                                 "result": "shown on the sheet"}])
    assert not skills.read_a_skill([{"name": "recall", "result": "found:\n[kit: README.md] Crissa is an assistant."}])
    assert not skills.read_a_skill([{"name": "web_read", "result": "SKILL.md"}])


@pytest.mark.parametrize("blocked", [False, True])
def test_the_long_reading_path_does_not_engage_on_a_skill_turn(blocked):
    from crissa_bridge import ear_bridge as eb
    spoken = []
    r = eb.StreamReader(spoken.append, lambda: True, engage=50, first=40, chunk=80, limit=10_000)
    if blocked:
        r.blocked = lambda: True
    r.clause_said("Sure.")
    r.feed("Sure. " + "Step one is to recall the board and read it to him. " * 6)
    assert r.engaged is (not blocked)
    r.finish()
    r.join(5)


def test_the_kits_own_light_board_is_hers_without_a_copy(world, monkeypatch):
    """12-03 (de): the kit ships modules/ear/skills/light-board and nothing copied it into her state home, so a stranger's
    install with the switch on had no light-board. The loader reads the shipped folder too, read only; hers wins."""
    monkeypatch.setattr(skills, "SHIPPED", LIGHT.parent.parent)
    got = skills.get("light-board")
    assert got and got.get("shipped") and "team" in got["body"]
    assert skills.delete("light-board").startswith("NOT DONE: light-board came with this kit")
    assert (LIGHT).is_file()
    _write(world / "skills", "light-board", "Use when he asks for my own version of the light board steps.")
    mine = skills.get("light-board")
    assert mine and not mine.get("shipped") and "my own version" in mine["description"]
    assert skills.delete("light-board") == "deleted: light-board"
    assert skills.get("light-board").get("shipped")                  # back to the kit's after hers is removed
