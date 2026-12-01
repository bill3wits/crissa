"""2026-11-11, live (05:10): "No, you did." over her reading was matched as a house CANCEL command (the word "no" is in the pattern), so a plain correction demanded auth:
"One moment - confirming it is you." then "I could not confirm you. No house command without Auth." - with his auth standing and fresh. Two rules:
 1. cancel / confirm are house commands only while a house command waits for one (pending_phase);
 2. a STANDING auth (auth true for 'ok', or tools_ok, his face present, nothing contested) passes a non-system command with no new hunt; system-* still needs this turn's voice."""
from __future__ import annotations

from crissa_bridge import ear_bridge as B
from crissa_bridge import house_commands as H


def test_a_correction_or_a_stop_word_is_not_a_house_command_unless_one_is_waiting(monkeypatch):
    monkeypatch.setattr(H._STATE, "phase", "idle")
    for t in ("No, you did.", "no", "stop", "never mind", "cancel that"):
        assert H.match_control(t) is None, t
    monkeypatch.setattr(H._STATE, "phase", "await_confirm")
    monkeypatch.setattr(H._STATE, "deadline", 9e12)
    assert H.match_control("cancel that")["cmd"] == "cancel" and H.match_control("yes confirm")["cmd"] == "confirm"
    monkeypatch.setattr(H._STATE, "phase", "idle")
    assert H.match_control("turn voice only")["cmd"] == "voice-only"                      # the other commands are as before


def test_the_0510_replay_a_standing_auth_with_a_missed_face_lookup_runs_a_cancel_with_no_hunt():
    ev = {"auth": True, "auth_reason": "ok", "user_voice": False, "user_present": True, "tools_ok": True, "force_reprove": False}
    assert B.command_needs_hunt(ev, tier2_cmd=False) is False
    ev2 = dict(ev, tools_ok=False)                                                           # auth ok + his face is enough too
    assert B.command_needs_hunt(ev2, tier2_cmd=False) is False


def test_system_commands_contested_turns_and_strangers_still_hunt(monkeypatch):
    ev = {"auth": True, "auth_reason": "ok", "user_voice": False, "user_present": True, "tools_ok": True}
    assert B.command_needs_hunt(ev, tier2_cmd=True) is True                                  # off / reboot: this turn's voice
    assert B.command_needs_hunt(dict(ev, force_reprove=True), False) is True
    assert B.command_needs_hunt(dict(ev, auth_reason="wrong_voice"), False) is True
    assert B.command_needs_hunt(dict(ev, user_present=False, host_unlocked=False, tools_ok=False), False) is True
    assert B.command_needs_hunt({"auth": False, "auth_reason": "session_held", "user_voice": False, "user_present": True}, False) is True
    assert B.command_needs_hunt(dict(ev, auth_reason="host_locked"), True) is False
    monkeypatch.setattr(B, "STANDING_AUTH_ON", False)                                         # the kill switch: the old rule
    assert B.command_needs_hunt(ev, False) is True
    assert B.command_needs_hunt(dict(ev, user_voice=True), False) is False
