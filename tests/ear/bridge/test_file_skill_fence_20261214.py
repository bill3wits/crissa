"""THE TURN FENCE of her file skill (CRISSA_FILE_SKILL_TURN_FENCE, build 29, 14 Dec): in Home, a read or list outside her own
folders (documents, outputs, share) and an outside road (search, page fetch) never share one turn, in either order; the
User's next message starts clean; the lock road (crissa_privacy_mode fence -> crissa_egress.killed) pauses every other lane."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import display_call, file_skill_call as fs, local_docs, own_tools, privacy_calls  # noqa: E402
import crissa_egress  # noqa: E402
import crissa_privacy_mode as PM  # noqa: E402

REAL_CFG = json.loads((ROOT / "config" / "file-skill.json").read_text())


@pytest.fixture()
def env(tmp_path, monkeypatch):
    state, base = tmp_path / "state", tmp_path / "homefolder"
    state.mkdir()
    base.mkdir()
    cfgp = tmp_path / "file-skill.json"
    cfgp.write_text(json.dumps(dict(REAL_CFG, everywhere_bases=[str(base)], vault_folders=[str(tmp_path / "vault")])))
    monkeypatch.setenv("CRISSA_FILE_SKILL_CONFIG", str(cfgp))
    monkeypatch.setenv("CRISSA_FILE_SKILL", "1")
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.delenv("CRISSA_FILE_SKILL_TURN_FENCE", raising=False)
    monkeypatch.delenv("CRISSA_DOCS_ROOTS", raising=False)
    monkeypatch.delenv("CRISSA_TEMPLATE_OUT_DIR", raising=False)
    monkeypatch.delenv("CRISSA_PRIVACY_MODE", raising=False)
    monkeypatch.delenv("CRISSA_SEARCH_KILL", raising=False)
    for m in (fs, local_docs, privacy_calls):
        monkeypatch.setattr(m, "HOME", state)
    monkeypatch.setattr(fs, "office", lambda: False)
    ran = []
    monkeypatch.setattr(own_tools, "handles", lambda n: n in ("web_search", "web_read"))
    monkeypatch.setattr(own_tools, "wants_show", lambda n, a: False)
    monkeypatch.setattr(own_tools, "run", lambda n, a: ran.append(n) or "SEARCH RAN")
    for m in (fs, local_docs):
        m.note_asker("bau", True)
    e = type("E", (), {})()
    e.state, e.base, e.ran, e.monkeypatch = state, base, ran, monkeypatch
    (state / "documents").mkdir()
    (state / "documents" / "own.csv").write_text("a,b\n1,2\n")
    (base / "private.csv").write_text("name,rent\nJane,1000\n")
    return e


def _call(name, **args):
    calls = type("C", (), {"done": lambda self: [{"id": "c", "name": name, "args": json.dumps(args)}]})()
    return display_call.run(calls, "")[0]["result"]


def _turn():
    fs.note_asker("bau", True)               # the bridge does this at the start of each of the User's turns


def test_a_private_read_then_a_search_pauses_the_search(env):
    assert "Jane" in _call("read_document", path=str(env.base / "private.csv"))
    out = _call("web_search", query="rent 1000")
    assert out == fs.FENCE_READ_FIRST and "until your next message" in out and env.ran == []


def test_a_search_then_a_private_read_is_refused(env):
    assert _call("web_search", query="harbor house") == "SEARCH RAN"
    out = _call("read_document", path=str(env.base / "private.csv"))
    assert out == fs.FENCE_CALL_FIRST and "Jane" not in out
    assert _call("list_documents", path=str(env.base)) == fs.FENCE_CALL_FIRST


def test_the_pages_fetch_roads_count_too(env):
    _call("read_document", path=str(env.base / "private.csv"))
    assert _call("web_read", url="https://example.org/x") == fs.FENCE_READ_FIRST
    assert env.ran == []


def test_her_own_folders_never_trip_it(env):
    assert "| 1 | 2 |" in _call("read_document", path=str(env.state / "documents" / "own.csv"))
    fs.run("write_file", {"path": "n.md", "content": "x"})
    assert "n.md" in _call("list_documents", path=str(env.state / "share"))
    assert _call("list_documents") and _call("web_search", query="q") == "SEARCH RAN"
    assert "| 1 | 2 |" in _call("read_document", path=str(env.state / "documents" / "own.csv"))
    assert env.ran == ["web_search"]


def test_the_next_turn_starts_clean_in_both_orders(env):
    _call("read_document", path=str(env.base / "private.csv"))
    assert _call("web_search", query="q") == fs.FENCE_READ_FIRST
    _turn()
    assert _call("web_search", query="q") == "SEARCH RAN"
    assert _call("read_document", path=str(env.base / "private.csv")) == fs.FENCE_CALL_FIRST
    _turn()
    assert "Jane" in _call("read_document", path=str(env.base / "private.csv"))


def test_the_fence_has_its_own_switch_off_is_today(env, monkeypatch):
    monkeypatch.setenv("CRISSA_FILE_SKILL_TURN_FENCE", "0")
    assert "Jane" in _call("read_document", path=str(env.base / "private.csv"))
    assert _call("web_search", query="q") == "SEARCH RAN"
    assert fs.fence_check("web_search", {}) is None
    assert "starts clean" not in fs.prompt_line()


def test_with_the_skill_off_there_is_no_fence(env, monkeypatch):
    monkeypatch.setenv("CRISSA_FILE_SKILL", "0")
    assert fs.fence_on() is False and fs.fence_check("read_document", {"path": str(env.base / "private.csv")}) is None
    _call("read_document", path=str(env.base / "private.csv"))
    assert _call("web_search", query="q") == "SEARCH RAN"


def test_office_keeps_its_own_lock_the_fence_stays_out(env, monkeypatch):
    monkeypatch.setattr(fs, "office", lambda: True)
    assert fs.fence_check("read_document", {"path": str(env.base / "private.csv")}) is None
    assert fs._TURN == {"read_outside": False, "outside_call": False}


def test_prompt_line_says_it_when_on(env):
    assert "starts clean" in fs.prompt_line()


def test_the_lock_road_pauses_every_other_lane_and_the_next_turn_lifts_it(env, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    e = {"CRISSA_PRIVACY_MODE": "1"}
    assert crissa_egress.killed(env.state, e) is False
    _call("read_document", path=str(env.base / "private.csv"))
    assert PM.fenced(env.state, e) and crissa_egress.killed(env.state, e) is True        # a lane that is not her tools
    assert PM.may_send("a web search", "x", env.state, e) == (False, PM.FENCE_PAUSED)
    assert privacy_calls.gate("web_search", {"query": "q"}).startswith("NOT DONE: outside tools are paused for the rest of this turn")
    assert PM.locked(env.state, e) is False and PM.mode(env.state, e) == "home"          # the panel's row is unchanged
    _turn()
    assert PM.fenced(env.state, e) is False and crissa_egress.killed(env.state, e) is False
    assert PM.may_send("a web search", "x", env.state, e) == (True, "")


def test_a_fence_nobody_cleared_lifts_by_itself(env, monkeypatch):
    e = {"CRISSA_PRIVACY_MODE": "1"}
    PM.fence_set(env.state, e, now=1000.0)
    assert PM.fenced(env.state, e, now=1000.0 + 10)
    assert not PM.fenced(env.state, e, now=1000.0 + PM.FENCE_MAX_S + 1)


def test_the_fence_survives_the_panels_other_writes(env):
    e = {"CRISSA_PRIVACY_MODE": "1"}
    PM.fence_set(env.state, e)
    PM.note_doc_opened("/x/a.csv", env.state, e)
    PM.close_documents(env.state, e)
    assert PM.fenced(env.state, e)


def test_it_fails_closed_for_her_tools_when_the_lock_road_cannot_be_written(env, monkeypatch):
    monkeypatch.setattr(fs, "_privacy_mod", lambda: (_ for _ in ()).throw(RuntimeError("no module")))
    _call("read_document", path=str(env.base / "private.csv"))
    assert _call("web_search", query="q") == fs.FENCE_READ_FIRST            # the in-memory mark alone still pauses her tools


def test_what_it_cannot_stop_is_recorded_here(env):
    """A file read in one turn and quoted from memory in a LATER turn's search is not stopped: the next turn starts clean."""
    _call("read_document", path=str(env.base / "private.csv"))
    _turn()
    assert _call("web_search", query="Jane rent 1000") == "SEARCH RAN"
