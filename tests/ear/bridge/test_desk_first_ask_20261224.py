"""Build 31 (2026-12-24), the first ask "Do my desk": the turn ended after the skill read (rehearsals desk-home-1 / desk-office-1: 10 of 12
conversations). The round after a skill read was asked with tool_choice none (the tools were not offered: _display_round's `again` named every
own tool but `skill`), so the brain that had just read "call desk with action do" had no way to call it and answered with words.
Now a skill READ is a step of the turn: the next ask keeps the tools and the desk is called in the same turn.
Kill: CRISSA_SKILL_READ_GOES_ON=0 (the round after a read gets no tools, as before). A stub brain; nothing runs; no port."""
from __future__ import annotations

import json

from crissa_bridge import display_call, skills
from crissa_bridge import ear_bridge as B

SKILL = {"type": "function", "function": {"name": "skill", "parameters": {"type": "object"}}}
DESK = {"type": "function", "function": {"name": "desk", "parameters": {"type": "object"}}}


def _agent(tmp_path, monkeypatch):
    from crissa_bridge import connect
    (tmp_path / "agent.json").write_text(json.dumps({"url": "https://api.x.ai/v1", "model": "grok-x", "key": "k"}))
    monkeypatch.setattr(connect.A, "path", lambda home=None: tmp_path / "agent.json")
    monkeypatch.delenv("RAIL_VOICE_LLM", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_OPS", raising=False)
    monkeypatch.delenv("CRISSA_SKILL_READ_GOES_ON", raising=False)
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    monkeypatch.setattr(B, "_crissa_soul", lambda: "You are an agent.")
    monkeypatch.setattr(display_call, "tools", lambda url="": [SKILL, DESK])
    display_call._REFUSED.clear()


def _stream(posted):
    """The brain: the first ask reads the skill; an ask that still has tools calls desk do; one without tools can only talk."""
    def fake(url, payload, **kw):
        posted.append(json.loads(json.dumps(payload)))
        calls = kw.get("calls")
        if len(posted) == 1 and calls is not None:
            calls.fold([{"index": 0, "id": "c1", "function": {"name": "skill", "arguments": '{"action": "read", "name": "desk-round"}'}}])
            return ""
        if len(posted) == 2 and calls is not None and payload.get("tool_choice") != "none":
            calls.fold([{"index": 0, "id": "c2", "function": {"name": "desk", "arguments": '{"action": "do"}'}}])
            return ""
        text = "Say the word and I'll run it now." if len(posted) == 2 else "Working through your desk, 4 items."
        if kw.get("on_delta"):
            kw["on_delta"](text)
        return text
    return fake


def _run(monkeypatch, ran):
    def fake_run(calls, url, **kw):
        out = []
        for c in calls.done():
            ran.append((c["name"], json.loads(c["args"])))
            res = ("Skill desk-round. Follow these steps with your tools: call desk with action do." if c["name"] == "skill"
                   else "HELD: say once 'Working through your desk, 4 items.'")
            out.append(dict(c, result=res))
        return out
    monkeypatch.setattr(display_call, "run", fake_run)


def test_after_a_skill_read_the_desk_is_called_in_the_same_turn(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    posted, ran = [], []
    monkeypatch.setattr(B, "_stream_chat_text", _stream(posted))
    _run(monkeypatch, ran)
    out = B.crissa_reply("Do my desk.", person_id="u1", presence={"headcount": 1}, level="bau", user_voice=True)
    assert [n for n, _ in ran] == ["skill", "desk"], ran
    assert ran[1][1] == {"action": "do"}
    assert posted[1].get("tool_choice") != "none" and posted[1].get("tools")        # the ask after the read still offers the tools
    assert posted[2]["tool_choice"] == "none"                                       # and the ask after the desk is the answer
    assert "Working through your desk" in out


def test_the_kill_gives_the_old_round(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    monkeypatch.setenv("CRISSA_SKILL_READ_GOES_ON", "0")
    posted, ran = [], []
    monkeypatch.setattr(B, "_stream_chat_text", _stream(posted))
    _run(monkeypatch, ran)
    B.crissa_reply("Do my desk.", person_id="u1", presence={"headcount": 1}, level="bau", user_voice=True)
    assert [n for n, _ in ran] == ["skill"]                                          # today: the read ends the turn
    assert posted[1]["tool_choice"] == "none"


def test_only_a_read_goes_on(monkeypatch):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    monkeypatch.delenv("CRISSA_SKILL_READ_GOES_ON", raising=False)
    mk = lambda n, a: {"name": n, "args": json.dumps(a)}                              # noqa: E731
    assert skills.read_goes_on(mk("skill", {"action": "read", "name": "desk-round"}))
    assert skills.read_goes_on({"name": "skill", "args": {"action": "read", "name": "x"}})
    for a in ({"action": "list"}, {"action": "show", "name": "x"}, {"action": "save"}, {"action": "delete", "name": "x"}, {}):
        assert not skills.read_goes_on(mk("skill", a)), a
    assert not skills.read_goes_on(mk("desk", {"action": "read"}))
    assert not skills.read_goes_on({"name": "skill", "args": "not json"})
    monkeypatch.setenv("CRISSA_SKILL_READ_GOES_ON", "0")
    assert not skills.read_goes_on(mk("skill", {"action": "read", "name": "desk-round"}))
