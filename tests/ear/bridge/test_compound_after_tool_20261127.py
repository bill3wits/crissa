"""His whole ask after a tool (2026-11-27, todo_carry.py). Live 16:11: "Hey, can you read for me from Genesis one and
put it on the screen when you do?" -> shown, then "Genesis one is up on the right side of your screen now." and no
reading: the shown result carried SHOWN_NOTE ("do not read it aloud") whatever he asked. Model-free: the brain is a
fake that records what it was sent."""
from __future__ import annotations

import json

from crissa_bridge import display_call
from crissa_bridge import ear_bridge as B
from crissa_bridge import todo_carry as T

GENESIS = "Hey, can you read for me from Genesis one and put it on the screen when you do?"
TEXT = "Genesis 1\n\n1 In the beginning God created the heaven and the earth.\n2 And the earth was without form, and void."
SWITCHES = (T.SHOWN_READ_ENV, T.AFTER_ENV, T.CARRY_ENV, "EAR_BRIDGE_CARRY_TODO_S")


def _off(monkeypatch):
    for k in SWITCHES:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("EAR_BRIDGE_SHOWN_SHORT", raising=False)
    monkeypatch.setattr(B, "_log", lambda ev: LOG.append(ev))
    monkeypatch.setattr(B, "OWN_TOOL_GUARD", False)
    LOG.clear()
    T.CARRY.__init__()


LOG: list = []


def _ran(name="display", args=None, result=None):
    args = args if args is not None else {"what": "document", "title": "Genesis 1", "text": TEXT}
    if result is None:
        result = "shown: Genesis 1 (document, 4 lines) in the sheet on the right of the screen"
    return {"id": "c1", "name": name, "args": json.dumps(args), "result": result}


def _round(monkeypatch, asked, ran=None, max_tokens=4096, answer="Genesis one is up on the screen now."):
    """One _display_round with a fake brain; returns the payload of the ask after the tool."""
    sent = []
    ran = [ran or _ran()]
    monkeypatch.setattr(display_call, "run", lambda calls, url, **kw: [dict(c) for c in ran])
    monkeypatch.setattr(B, "board_pin", lambda on: None)

    def fake(url, payload, **kw):
        sent.append(json.loads(json.dumps(payload)))
        return answer
    monkeypatch.setattr(B, "_stream_chat_text", fake)
    payload = {"model": "ops", "max_tokens": max_tokens, "messages": [{"role": "system", "content": "You are her."},
                                                                      {"role": "user", "content": asked}],
               "tools": [{"type": "function", "function": {"name": "display"}}]}
    out = B._display_round(payload, "Yeah, pulling Genesis one up for you now.", display_call.Calls(),
                           {"url": "http://x/v1", "key": "", "profile": "crissa"}, None, {}, None, lambda s: None)
    assert out.endswith(answer)
    return sent[-1]


def _old_follow_up(messages, said, ran):
    """display_call.follow_up as it was at 52411fab9 (r4), byte for byte."""
    msgs = list(messages) + [{"role": "assistant", "content": said or None, "tool_calls": [
        {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["args"] or "{}"}}
        for c in ran]}]
    for c in ran:
        res = c["result"]
        if str(res).startswith("shown"):
            res += display_call.SHOWN_NOTE
        msgs.append({"role": "tool", "tool_call_id": c["id"], "content": res})
    return msgs


def test_follow_up_defaults_are_todays_bytes():
    m = [{"role": "user", "content": "x"}]
    for ran in ([_ran()], [_ran(name="web_read", args={"url": "u"}, result="page text")], [_ran(), _ran(result="NOT DONE: x")]):
        assert display_call.follow_up(m, "said", ran) == _old_follow_up(m, "said", ran)
        assert display_call.follow_up(m, "", ran, shown_note=None, note="") == _old_follow_up(m, "", ran)


def test_asked_to_read_holds_his_forms_and_not_questions():
    for t in (GENESIS, "Show it and read it to me", "read that out loud", "Put Psalm 23 up and read it",
              "Can you start reading from it?", "read me Genesis one", "recite it for us"):
        assert T.asked_to_read(t, also=B.read_aloud_ask), t
    for t in ("Show me a recipe for pancakes", "Put the weather on the screen", "Did you read it?",
              "Have you read the news today?", "", "What did I read yesterday?"):
        assert not T.asked_to_read(t, also=B.read_aloud_ask), t
    assert not B.read_aloud_ask(GENESIS)              # the cause's second half: the bridge's own matcher misses it


def test_off_is_today_the_genesis_turn_is_told_not_to_read(monkeypatch):
    _off(monkeypatch)
    p = _round(monkeypatch, GENESIS)
    assert p["messages"][-1]["content"].endswith(display_call.SHOWN_NOTE)       # today's bug, pinned
    assert "do not read" in p["messages"][-1]["content"]
    assert p["max_tokens"] == 4096 and p["tool_choice"] == "none"               # short_after saw "read": no cap
    assert not [e for e in LOG if e.get("event") == "shown_read_asked"]


def test_shown_read_on_reads_what_she_showed_with_the_reading_budget(monkeypatch):
    _off(monkeypatch)
    monkeypatch.setenv(T.SHOWN_READ_ENV, "1")
    monkeypatch.setenv("EAR_BRIDGE_READING_TOKENS", "1500")
    p = _round(monkeypatch, GENESIS)
    last = p["messages"][-1]["content"]
    assert last.endswith(T.SHOWN_READ_NOTE) and "do not read" not in last
    assert "word for word as you showed it" in last
    assert p["max_tokens"] == B.reply_budget(reading=True) == 1500                # the reading budget, not 70
    call = p["messages"][-2]["tool_calls"][0]["function"]
    assert json.loads(call["arguments"])["text"] == TEXT                         # the text she showed is in front of her
    assert [e for e in LOG if e.get("event") == "shown_read_asked"]


def test_shown_read_on_leaves_a_plain_show_as_today(monkeypatch):
    _off(monkeypatch)
    a = _round(monkeypatch, "Show me a recipe for pancakes", max_tokens=4096)
    monkeypatch.setenv(T.SHOWN_READ_ENV, "1")
    b = _round(monkeypatch, "Show me a recipe for pancakes", max_tokens=4096)
    assert a == b and a["max_tokens"] == display_call.SHOWN_MAX_TOKENS
    assert a["messages"][-1]["content"].endswith(display_call.SHOWN_NOTE)


def test_shown_read_needs_a_shown_page(monkeypatch):
    _off(monkeypatch)
    monkeypatch.setenv(T.SHOWN_READ_ENV, "1")
    p = _round(monkeypatch, GENESIS, ran=_ran(result="NOT DONE: refused"))
    assert "NOT DONE" in p["messages"][-1]["content"] and T.SHOWN_READ_NOTE not in p["messages"][-1]["content"]
    assert p["max_tokens"] == 4096


def test_todo_carry_is_in_the_kit_package_list():
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    pk = (root / "config" / "crissa-packages.json").read_text()
    assert "modules/ear/crissa_bridge/todo_carry.py" in pk


# ---- the instinct after any tool (EAR_BRIDGE_AFTER_TOOL_TODO) --------------------------------------------------------

def test_after_tool_todo_off_adds_nothing(monkeypatch):
    _off(monkeypatch)
    p = _round(monkeypatch, "Show me a recipe for pancakes and tell me why the batter rests.")
    assert "Before you answer" not in json.dumps(p)
    assert not [e for e in LOG if e.get("event") == "after_tool_todo"]


def test_after_tool_todo_on_puts_his_whole_ask_on_that_asks_system_message(monkeypatch):
    _off(monkeypatch)
    monkeypatch.setenv(T.AFTER_ENV, "1")
    ask = "Show me a recipe for pancakes and tell me why the batter rests."
    p = _round(monkeypatch, ask)
    sysm, last = p["messages"][0], p["messages"][-1]
    assert sysm["content"].startswith("You are her.") and ask in sysm["content"]
    assert "never say aloud a list" in sysm["content"] and "call it now" not in sysm["content"]   # display alone: no tool after it
    # the tool result is today's, word for word (inside it the note made her recite tool calls aloud, trial 2026-11-27)
    assert last["role"] == "tool" and last["content"] == _ran()["result"] + display_call.SHOWN_NOTE
    assert p["messages"][1]["content"] == ask and p["tool_choice"] == "none"
    assert [e for e in LOG if e.get("event") == "after_tool_todo"]


def test_after_tool_todo_says_call_a_tool_only_when_tools_stay_offered(monkeypatch):
    _off(monkeypatch)
    monkeypatch.setenv(T.AFTER_ENV, "1")
    from crissa_bridge import own_tools
    monkeypatch.setattr(own_tools, "handles", lambda n: n == "web_read")
    monkeypatch.setattr(own_tools, "note_ran", lambda ran: None)
    sent = []
    rounds = [[_ran(name="web_read", args={"url": "https://e"}, result="page text: 29,032 feet")],
              [_ran(args={"what": "document", "title": "Everest", "text": "29,032 ft"})]]
    monkeypatch.setattr(display_call, "run", lambda calls, url, **kw: rounds.pop(0))
    monkeypatch.setattr(B, "board_pin", lambda on: None)

    def fake(url, payload, **kw):
        sent.append(json.loads(json.dumps(payload)))
        if kw.get("calls") is not None:
            kw["calls"].calls = {0: {"id": "c2", "name": "display", "args": "{}"}}
        return "It is 29,032 feet."
    monkeypatch.setattr(display_call.Calls, "done", lambda self: list(getattr(self, "calls", {}).values()))
    monkeypatch.setattr(B, "_stream_chat_text", fake)
    payload = {"model": "ops", "max_tokens": 4096, "messages": [{"role": "system", "content": "s"},
                                                                {"role": "user", "content": "Look up Everest and show it"}]}
    B._display_round(payload, "", display_call.Calls(), {"url": "u", "key": "", "profile": "crissa"}, None, {}, None,
                     lambda s: None)
    assert "call it now" in sent[0]["messages"][0]["content"] and "tool_choice" not in sent[0]
    assert "call it now" not in sent[-1]["messages"][0]["content"] and sent[-1]["tool_choice"] == "none"
    assert sent[-1]["messages"][0]["content"].count("A tool just ran.") == 1      # this round's note only, never piled up


# ---- the next turn (EAR_BRIDGE_CARRY_TODO) ---------------------------------------------------------------------------

def test_carry_names_his_last_ask_and_what_she_did_and_the_text_only_for_a_reading():
    c = T.Carry()
    c.turn_start()
    c.note_ran([_ran()])
    c.end_turn(GENESIS, "Genesis one is up on the right side of your screen now.", now=100.0)
    n = c.note_for("Can you start reading from it?", reading=True, now=130.0)
    assert GENESIS in n and 'showed "Genesis 1" on the screen' in n and "30 s ago" in n
    assert "never say aloud" in n and "Do not repeat their request" in n and TEXT in n and "word for word" in n
    plain = c.note_for("What time is it?", reading=False, now=131.0)
    assert GENESIS in plain and TEXT not in plain                # the text rides along only for a reading
    assert c.note_for("x", now=100.0 + T.carry_s() + 1) == ""     # too old: nothing


def test_carry_is_not_used_up_by_a_turn_asked_again_and_ends_with_a_turn_without_tools():
    c = T.Carry()
    c.turn_start(); c.note_ran([_ran()]); c.end_turn(GENESIS, "It's up.", now=10.0)
    assert c.note_for("start reading", now=11.0) and c.note_for("start reading", now=12.0)
    c.turn_start(); c.end_turn("What time is it?", "Four.", now=13.0)
    assert c.note_for("start reading", now=14.0) == "" and c.peek() is None


def test_carry_off_is_wired_only_behind_its_switch():
    src = open(B.__file__).read()
    i = src.index("def dispatch(")
    body = src[i:src.index("def _drop_pending(", i)]
    assert body.count("todo_carry.carry_on()") == 4               # turn start, the note, both turn ends
    lines = body.splitlines()
    for k, line in enumerate(lines):
        if "todo_carry.CARRY." in line:                           # every use sits under its switch
            assert "todo_carry.carry_on()" in "\n".join(lines[max(0, k - 6):k + 1]), line


def test_notes_never_ask_her_to_speak_the_list():
    assert "never say aloud a list" in T.after_tool_note("x") and "do not repeat or sum up" in T.after_tool_note("x")
    assert T.after_tool_note("") == ""


PSALM = ("The Lord is my shepherd, I shall not want. He makes me lie down in green pastures. He leads me beside still "
         "waters. He restores my soul. He leads me in paths of righteousness for his name's sake.")


def _round_said(monkeypatch, asked, said, ran):
    sent = []
    monkeypatch.setattr(display_call, "run", lambda calls, url, **kw: [dict(ran)])
    monkeypatch.setattr(B, "board_pin", lambda on: None)
    monkeypatch.setattr(B, "_stream_chat_text", lambda url, payload, **kw: sent.append(json.loads(json.dumps(payload))) or "It's up.")
    payload = {"model": "ops", "max_tokens": 4096, "messages": [{"role": "system", "content": "s"},
                                                                {"role": "user", "content": asked}]}
    B._display_round(payload, said, display_call.Calls(), {"url": "u", "key": "", "profile": "crissa"}, None, {}, None,
                     lambda s: None)
    return sent[-1]


def test_a_text_she_already_read_before_the_tool_is_never_read_twice(monkeypatch):
    """Live trial 2026-11-27, read arm: "Read me Psalm 23 and then put it up on the screen" -> read, shown, read again 3/3."""
    _off(monkeypatch)
    monkeypatch.setenv(T.SHOWN_READ_ENV, "1")
    monkeypatch.setenv(T.AFTER_ENV, "1")
    ran = _ran(args={"what": "document", "title": "Psalm 23", "text": "Psalm 23\n" + PSALM})
    p = _round_said(monkeypatch, "Read me Psalm 23 and then put it up on the screen.", PSALM, ran)
    last = p["messages"][-1]["content"]
    assert display_call.SHOWN_NOTE in last and T.SHOWN_READ_NOTE not in last
    assert "do not read it again" in p["messages"][0]["content"]
    assert [e for e in LOG if e.get("event") == "shown_read_already"]
    # the same ask with only a short line before the tool still reads
    p = _round_said(monkeypatch, "Read me Psalm 23 and then put it up on the screen.", "Pulling up Psalm 23.", ran)
    assert T.SHOWN_READ_NOTE in p["messages"][-1]["content"]


def test_already_read_needs_real_runs_of_the_shown_words():
    ran = [_ran(args={"what": "document", "title": "P", "text": PSALM})]
    assert T.already_read(PSALM, ran)
    assert not T.already_read("Pulling up Psalm 23 for you now, it will be on the right.", ran)
    assert not T.already_read(PSALM, [_ran(name="web_read", args={"url": "u"}, result="page")])


def test_a_scripture_ask_the_old_matcher_misses_gets_the_address_only_behind_the_switch():
    src = open(B.__file__).read()
    body = src[src.index("def dispatch("):]
    i = body.index("and todo_carry.asked_to_read(spoken_user)):")
    head = body[body.rfind("if (not ask_note", 0, i):i]
    assert "todo_carry.shown_read_on()" in head and "READ_SCRIPTURE_HINT.search" in head and "not read_note" in head
    block = body[i:body.index("    if ask_note and READ_SCRIPTURE_HINT", i)]
    code = [l.strip() for l in block.splitlines()[1:] if l.strip() and not l.strip().startswith("#")]
    assert code == ["turn_note += READ_SCRIPTURE_NOTE"]          # the address alone, never READ_ASK_NOTE
    assert B.READ_SCRIPTURE_HINT.search(GENESIS) and T.asked_to_read(GENESIS) and not B.read_aloud_ask(GENESIS)
