"""12-21 b30: the fill push (job_hold.push_payload) fires only when the round cap really cut the turn.
The fault (RESULT-20261221-b30-unasked-memo-cause.md): "show me the checked file" ran read_document + display; display is not a
keep-tools call, so `again` was false at round 2 and the push forced fill_template by name (the IC memo, unasked), 4 of 4 rig runs.
Kill switch EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY=0 = the old rule."""
from __future__ import annotations

import json

import pytest

from crissa_bridge import display_call, job_hold
from crissa_bridge import ear_bridge as B

READ = {"name": "read_document", "args": "{}", "result": "[Source: x.xlsx] text"}
SHOW = {"name": "display", "args": "{}", "result": "shown: x in the sheet"}
WROTE = {"name": "fill_template", "args": "{}", "result": "Wrote /x/out-DRAFT.xlsx (filled 25 of 25)"}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    monkeypatch.delenv("EAR_BRIDGE_JOB_FILL_PUSH", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY", raising=False)


def test_a_below_the_cap_no_push():
    assert job_hold.push_decision([READ, SHOW], rounds=3, limit=12) == "skip"


def test_b_past_the_cap_push():
    assert job_hold.push_decision([READ, SHOW], rounds=13, limit=12) == "push"
    assert job_hold.at_cap(13, 12) is True and job_hold.at_cap(12, 12) is False


def test_c_switch_zero_is_the_old_rule(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY", "0")
    assert job_hold.push_decision([READ, SHOW], rounds=3, limit=12) == "push"


def test_d_a_real_fill_never_pushes():
    assert job_hold.push_decision([READ, WROTE], rounds=13, limit=12) == "no"
    assert job_hold.push_decision([READ, WROTE], rounds=3, limit=12) == "no"


def test_old_helper_is_unchanged():
    assert job_hold.fill_push_due([READ]) is True and job_hold.fill_push_due([READ, WROTE]) is False


# (e) the real elif in ear_bridge._display_round, a fake brain recording what each ask carried
def _drive(monkeypatch, per_round, rounds_env=None):
    log, sent = [], []
    monkeypatch.setattr(B, "_log", lambda ev: log.append(ev))
    monkeypatch.setattr(B, "OWN_TOOL_GUARD", False)
    monkeypatch.setattr(B, "board_pin", lambda on: None)
    if rounds_env:
        monkeypatch.setenv("EAR_BRIDGE_JOB_ROUNDS", str(rounds_env))
    seq = list(per_round)

    def run(calls, url, **kw):
        return [dict(c, id="c%d" % len(sent)) for c in (seq.pop(0) if seq else [SHOW])]
    monkeypatch.setattr(display_call, "run", run)
    monkeypatch.setattr(B.local_docs, "_is_user", lambda: True)
    monkeypatch.setattr(B.template_fill, "on", lambda: True)
    monkeypatch.setattr(B.job_hold, "turn_is_job", lambda: True)

    def fake(url, payload, **kw):
        sent.append(json.loads(json.dumps(payload)))
        c = kw.get("calls")
        if c is not None and seq and payload.get("tool_choice") != "none" and not isinstance(payload.get("tool_choice"), dict):
            c.fold([{"index": 0, "id": "n", "function": {"name": "read_document", "arguments": "{}"}}])
        return "ok."
    monkeypatch.setattr(B, "_stream_chat_text", fake)
    payload = {"model": "ops", "max_tokens": 4096, "messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "show me the checked file"}],
               "tools": [{"type": "function", "function": {"name": "display"}}, {"type": "function", "function": {"name": "fill_template"}}]}
    B._display_round(payload, "Showing it.", display_call.Calls(), {"url": "http://x/v1", "key": "", "profile": "crissa"}, None, {}, None, lambda s: None)
    return sent, log


def test_e_call_site_below_cap_no_forced_choice(monkeypatch):
    sent, log = _drive(monkeypatch, [[READ], [SHOW]])
    assert not any(isinstance(p.get("tool_choice"), dict) for p in sent)
    assert any(e.get("event") == "job_fill_push_skipped" and e.get("why") == "not_at_cap" and e.get("round") == 2 for e in log)
    assert not any(e.get("event") == "job_fill_push" for e in log)


def test_e_call_site_switch_zero_pushes(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY", "0")
    sent, log = _drive(monkeypatch, [[READ], [SHOW]])
    assert any(isinstance(p.get("tool_choice"), dict) for p in sent)
    assert any(e.get("event") == "job_fill_push" for e in log)


def test_e_call_site_at_the_cap_pushes(monkeypatch):
    sent, log = _drive(monkeypatch, [[READ]] * 4, rounds_env=2)
    assert any(isinstance(p.get("tool_choice"), dict) for p in sent)
    assert any(e.get("event") == "job_fill_push" for e in log)
