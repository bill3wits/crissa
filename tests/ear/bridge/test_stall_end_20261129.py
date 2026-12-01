"""Build 23's wait bridge: the missing link between the player's stall (B1) and the ear bridge (B2) (integrator for
foreman ff, 2026-11-29).

The player has no fresh signal that the owner is speaking, so a stall in flight (POST /v1/stall on the player, played
by house-speak at a piece boundary) is ended by the bridge: wherever the bridge learns he speaks - the heads-down turn's
hearing poll (the point that already sends her UP for the tool move), the ear's first word (/v1/barge phase cut) and a
heard turn whose words reach her - it POSTs the player's /v1/stall {"op": "end", "why": "he speaks"} on a short timeout,
errors swallowed and logged. Dark: EAR_BRIDGE_STALL_END=1 (default 0: today, nothing is posted).
No server, no brain, no card: fake posts and the bridge's own functions with their neighbours stubbed."""
from __future__ import annotations

import time

import pytest

from crissa_bridge import tool_work as tw


@pytest.fixture
def B(monkeypatch):
    from crissa_bridge import ear_bridge as B
    logs, posts = [], []
    monkeypatch.setattr(B, "_log", lambda ev: logs.append(ev))

    def _post(url, body, **kw):
        posts.append((url, dict(body), kw.get("timeout")))
        return {"ok": True, "playing": None, "last": "stall s1 ended (he speaks)"}
    monkeypatch.setattr(B, "_post_json", _post)
    monkeypatch.setattr(B, "_STALL_END_LAST", {"at": 0.0})
    B._t_logs, B._t_posts = logs, posts
    return B


def _stall_posts(B):
    return [(u, b) for u, b, _ in B._t_posts if u == B.CONDUCTOR_STALL]


def test_off_posts_nothing(B, monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_STALL_END", raising=False)
    assert B.stall_end_on() is False
    assert B.stall_end("he speaks", by="barge", spawn=False) is False
    assert _stall_posts(B) == []


def test_on_posts_end_he_speaks_on_a_short_timeout(B, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_STALL_END", "1")
    assert B.stall_end("he speaks", by="barge", spawn=False) is True
    (url, body, timeout), = [p for p in B._t_posts if p[0] == B.CONDUCTOR_STALL]
    assert url.endswith("/v1/stall")
    assert body["op"] == "end" and body["why"] == "he speaks" and body["by"] == "bridge: barge"
    assert timeout is not None and timeout <= 1.0
    ev = [e for e in B._t_logs if e.get("event") == "stall_end"]
    assert ev and ev[0]["why"] == "he speaks" and ev[0]["by"] == "bridge: barge"


def test_a_missing_player_is_swallowed_and_logged(B, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_STALL_END", "1")

    def _boom(url, body, **kw):
        raise OSError("connection refused")
    monkeypatch.setattr(B, "_post_json", _boom)
    assert B.stall_end("he speaks", by="heard", spawn=False) is True          # never raises
    ev = [e for e in B._t_logs if e.get("event") == "stall_end"]
    assert ev and ev[0]["error"] == "OSError"


def test_one_utterance_posts_once(B, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_STALL_END", "1")
    assert B.stall_end("he speaks", by="barge", spawn=False) is True
    assert B.stall_end("he speaks", by="heard", spawn=False) is False         # the same words, a moment later
    assert len(_stall_posts(B)) == 1


def test_the_ears_first_word_ends_a_stall(B, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_STALL_END", "1")
    monkeypatch.setattr(B, "STALL_END_SPAWN", False)
    monkeypatch.setattr(B, "barge_scope", lambda: (False, "not_speaking"))     # even when the cut itself is refused
    monkeypatch.setattr(B.asr_barge.STATE, "same", lambda bid: False)
    B.barge_from_ear({"phase": "cut", "id": "b1", "text": "wait"})
    assert [b["by"] for _, b in _stall_posts(B)] == ["bridge: barge"]
    B.barge_from_ear({"phase": "end", "id": "b1", "turn": False})            # the utterance's end is not a new word
    assert len(_stall_posts(B)) == 1


def test_the_heads_down_turns_hearing_poll_also_ends_a_stall():
    """The point that already sends her UP for the tool move when the ear hears him: the turn's `heard` hook fires."""
    t, heard, posts = [100.0], [], []

    def sleep(s):
        t[0] += s
    turn = tw.Turn(post=lambda b: posts.append(dict(b)) or {}, hearing=lambda: t[0] >= 104.0, clock=lambda: t[0],
                   sleep=sleep, spawn=False, heard=lambda why: heard.append(why))
    turn.clause_done()
    turn.tool("web_read")
    assert [p["op"] for p in posts] == ["down", "up"] and posts[-1]["why"] == "he speaks"
    assert heard == ["he speaks"]


def test_the_bridge_wires_the_hooks():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[3] / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert "heard=lambda why: stall_end(why, by=\"tool work\")" in src
    i = src.index("def barge_from_ear(")
    assert "stall_end(\"he speaks\", by=\"barge\"" in src[i:src.index("def _barge_aside(", i)]
    assert "stall_end(\"he speaks\", by=\"heard\")" in src


def test_without_a_heard_hook_the_turn_is_today():
    t, posts = [100.0], []

    def sleep(s):
        t[0] += s
    turn = tw.Turn(post=lambda b: posts.append(dict(b)) or {}, hearing=lambda: t[0] >= 104.0, clock=lambda: t[0],
                   sleep=sleep, spawn=False)
    turn.clause_done()
    turn.tool("web_read")
    assert [p["op"] for p in posts] == ["down", "up"]
