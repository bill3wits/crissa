"""THE BOARD (build 29, 14 Dec; CRISSA_BOARD default 1): one small working board in one state file, shown on the sheet on every change
and carried into every turn's prompt until cleared; the identified User only; at most 40 lines / 2,000 characters; an Office close clears it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import board_call as bc, display_call, ear_bridge as eb, job_hold, office_clean  # noqa: E402

DRILL = ["# Repeat after me drill", "Sentence one: I read the lease yesterday.", "Sentence two: She will read it tomorrow.",
         "Sentence three: Is it live or recorded?"]


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(bc, "HOME", tmp_path)
    monkeypatch.delenv("CRISSA_BOARD", raising=False)
    monkeypatch.delenv("CRISSA_FILE_SKILL", raising=False)
    bc.note_asker("bau", True)
    bc.CHANGED["text"] = None
    yield tmp_path
    bc.CHANGED["text"] = None


def _b(**a):
    return bc.run("board", a)


def _bridge(name, args, shown=None):
    calls = type("C", (), {"done": lambda self: [{"id": "c1", "name": name, "args": json.dumps(args)}]})()
    posts = shown if shown is not None else []
    return display_call.run(calls, "http://x/v1/display-tool", post=lambda url, body: posts.append(body) or "shown")[0]["result"]


def test_a_guest_is_refused_and_nothing_is_written(home):
    for level, voice in (("guest", True), ("bau", False), (None, False)):
        bc.note_asker(level, voice)
        assert "identified" in _b(verb="set", text="# x\na")
    assert not bc.path().exists() and bc.note() == ""


def test_set_add_under_mark_erase_show_clear(home):
    out = _b(verb="set", text="\n".join(DRILL))
    assert "1. # Repeat after me drill" in out and "2. Sentence one" in out
    assert "4. Sentence three" in _b(verb="show")
    _b(verb="add", text="Sentence four: They read the page.", under="Repeat after me drill")
    assert bc.render().splitlines()[4].startswith("5. Sentence four")
    _b(verb="add", text="Buy milk", under="Other")                                   # a heading is made when it is not there
    assert "# Other" in bc.render() and bc.render().splitlines()[-1].endswith("Buy milk")
    assert "[done] Sentence one" in _b(verb="mark", line="2", **{"as": "done"})
    assert "[right] Sentence two" in _b(verb="mark", line="she will read", **{"as": "right"})
    assert "[wrong] Sentence three" in _b(verb="mark", line="three", **{"as": "wrong"})
    assert "A heading takes no mark" in _b(verb="mark", line="1", **{"as": "done"})
    assert "cannot find" in _b(verb="mark", line="zebra", **{"as": "done"})
    assert "Erased" in _b(verb="erase", line="Sentence four") and "Sentence four" not in bc.render()
    assert "erased" in _b(verb="erase", **{"all": True}) and not bc.path().exists()
    assert _b(verb="show") == "The board is empty."
    _b(verb="set", text="a")
    assert "cleared" in _b(verb="clear") and not bc.path().exists()
    assert "verb must be" in _b(verb="paint")


def test_erase_and_redo(home):
    _b(verb="set", text="# One\nold step")
    _b(verb="erase", line="old step")
    _b(verb="add", text="new step", under="One")
    assert bc.render() == "1. # One\n2. new step"


def test_caps_refuse_with_a_sentence_and_never_cut(home):
    _b(verb="set", text="\n".join("line %d" % i for i in range(bc.MAX_LINES)))
    before = bc.render()
    out = _b(verb="add", text="one too many")
    assert "board is full" in out and "nothing was added or cut" in out and bc.render() == before
    big = "\n".join(("x" * 150) for _ in range(14))                                  # 2,100 characters
    assert "board is full" in _b(verb="set", text=big)
    assert len(_b(verb="set", text="y" * 400).split("\n")[-1]) <= bc.MAX_LINE + 8        # a line is clipped to its cap
    assert "board is full" in _b(verb="set", text="\n".join(["z" * 150] * 14))
    _b(verb="clear")
    _b(verb="set", text="\n".join(["w" * 150] * 13))
    out = _b(verb="add", text="v" * 150)
    assert "board is full" in out and "oldest" in out


def test_it_survives_a_restart_the_state_is_the_file(home):
    _b(verb="set", text="\n".join(DRILL))
    raw = json.loads(bc.path().read_text())
    assert [r["t"] for r in raw["lines"]][0] == "Repeat after me drill"
    import importlib
    importlib.reload(bc)                                   # a fresh process: nothing in memory
    bc.HOME = home
    assert "Sentence two" in bc.note() and bc.note().startswith(" Your board now")
    assert oct(bc.path().stat().st_mode & 0o777) == "0o600"


def test_the_office_close_clears_it_and_the_file(home, monkeypatch):
    _b(verb="set", text="\n".join(DRILL))
    assert bc.path().exists()
    done = office_clean.clear_holders()
    assert "board" in done and not bc.path().exists() and bc.note() == ""


def test_the_session_end_removes_only_an_empty_board(home):
    bc.path().write_text(json.dumps({"lines": [], "ts": 1}))
    job_hold.clear("session_end")
    assert not bc.path().exists()
    _b(verb="set", text="# keep\na")
    job_hold.clear("session_end")
    assert bc.path().exists()


def test_every_change_goes_to_the_sheet_and_an_empty_board_takes_it_down(home):
    posts = []
    _bridge("board", {"verb": "set", "text": "\n".join(DRILL)}, posts)
    docs = [p for p in posts if p.get("name") == "display"]
    assert docs and docs[-1]["arguments"]["what"] == "document" and docs[-1]["arguments"]["title"] == "Board"
    assert "Sentence two" in docs[-1]["arguments"]["text"]
    n = len(posts)
    _bridge("board", {"verb": "mark", "line": "2", "as": "done"}, posts)
    assert len(posts) == n + 1 and "[done] Sentence one" in posts[-1]["arguments"]["text"]
    n = len(posts)
    _bridge("board", {"verb": "show"}, posts)
    assert len(posts) == n                                   # show changes nothing and posts nothing
    _bridge("board", {"verb": "clear"}, posts)
    assert posts[-1].get("name") != "display" or posts[-1]["arguments"].get("what") != "document"


# ---- through her turn: the prompt ------------------------------------------------------------------------------------

def _turn(monkeypatch, words, *, level="bau", voice=True):
    tools = [{"type": "function", "function": {"name": n, "description": "Does %s." % n}} for n in ("display", "recall")]
    got = {}

    def cap(url, payload, **kw):
        got["p"] = payload
        raise RuntimeError("captured")
    monkeypatch.setattr(eb, "_stream_chat_text_raw", cap)
    logs = []
    monkeypatch.setattr(eb, "_log", lambda ev: logs.append(ev))
    monkeypatch.setattr(eb.display_call, "tools", lambda url: tools)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "", "model": "m",
                                                   "voice": "crissa", "session_header": ""})
    monkeypatch.setattr(eb, "model_line", lambda gw: "")
    try:
        eb.crissa_reply(words, person_id="u", presence={"headcount": 1, "people": []}, level=level, user_voice=voice, reply_meta={})
    except Exception:  # noqa: BLE001 - the captured request is what is checked
        pass
    return got["p"], logs


def test_the_drill_question_arrives_with_the_board_in_her_prompt(home, monkeypatch):
    _b(verb="set", text="\n".join(DRILL))
    _b(verb="mark", line="2", **{"as": "done"})
    p, logs = _turn(monkeypatch, "Good. Correct. Is it live or recorded?")
    sysm = p["messages"][0]["content"]
    assert "Your board now" in sysm and "# Repeat after me drill" in sysm and "[done] Sentence one" in sysm
    assert "Sentence three: Is it live or recorded?" in sysm
    assert bc.prompt_line() in sysm
    ev = [e for e in logs if e.get("event") == "board_note"]
    assert ev and ev[0]["chars"] <= 2300


def test_an_empty_board_adds_nothing_but_the_do_line(home, monkeypatch):
    p, logs = _turn(monkeypatch, "Hello there")
    s = p["messages"][0]["content"]
    assert "Your board now (" not in s and bc.prompt_line() in s and not [e for e in logs if e.get("event") == "board_note"]


def test_a_guest_turn_does_not_get_the_board(home, monkeypatch):
    _b(verb="set", text="# secret drill\nstep")
    p, _ = _turn(monkeypatch, "What is on the board?", level="guest", voice=False)
    assert "secret drill" not in json.dumps(p["messages"])


def test_off_is_byte_for_byte_today(home, monkeypatch):
    monkeypatch.setenv("CRISSA_BOARD", "0")
    _b(verb="set", text="# drill\nstep")                                          # the tool is gone, but a stale file must not ride
    assert bc.tools() == [] and bc.handles("board") is False and bc.note() == ""
    p, logs = _turn(monkeypatch, "Good. Is it live?")
    s = p["messages"][0]["content"]
    assert bc.prompt_line() not in s and "Your board now" not in s and "# drill" not in s
    assert eb.system_text() in s and bc.prompt_line() not in eb.system_text()
    assert not [e for e in logs if e.get("event") == "board_note"]


def test_the_prompt_cost_is_stated_and_bounded(home):
    _b(verb="set", text="\n".join("w" * 100 for _ in range(20)))
    assert len(bc.note()) <= bc.MAX_CHARS + 40 * 8 + 80
    _b(verb="clear")
    assert bc.note() == ""


def test_the_manifest_declares_the_permissions_and_a_test_that_exists():
    m = json.loads((ROOT / "modules" / "tools" / "board" / "tool.json").read_text())
    p = m["permissions"]
    assert m["id"] == "board" and p["shows"] is True and p["writes_local"] is True and p["writes_confined"] is True
    assert p["reads_local"] is False and p["calls_out"] is False and p["spends"] is False and p["office"] == "allowed"
    f, _, fn = m["test"].partition("::")
    assert (ROOT / f).is_file() and ("def " + fn) in (ROOT / f).read_text()
