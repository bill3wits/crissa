"""Her reply's rest never starts before her clause (2026-11-25, house-rails-09; found by house-rails-1d in G2, then
proven on her live Wall: 30 of 86 early starts in her bridge log of 11-09..11-23 played the rest BEFORE her clause and
the rest was said again after it).

The live path (no prepare-and-hold, the tiles route): the whole reply streamed in while her first clause still waited
for his quiet (EAR_BRIDGE_SPEAK_QUIET_SEC 2.0 / the final-turn wait), so dispatch armed the rest against the PREVIOUS
line's start; the player's air_at is kept from her last line (hours old), so it passed at once and the rest took the
speech lock first. Now the rest waits for her clause's OWN line, started in this turn; nothing else opens it (her last
line, a tool callout of this turn, the same words from an earlier turn). The give-up is unchanged."""
from __future__ import annotations

import time
from pathlib import Path

from crissa_bridge import ear_bridge as B
from crissa_bridge import prespeak as P

ROOT = Path(__file__).resolve().parents[3]
CLAUSE = "Sure, here is the thing."
REST = "And the rest of what she says."


class _Proc:
    def __init__(self):
        self.pid, self.killed = 999999, False

    def poll(self):
        return 0 if self.killed else None

    def terminate(self):
        self.killed = True


def _live(monkeypatch, air):
    """Her live bridge, with her last line on record: started at 1000, its air kept by the player."""
    monkeypatch.setattr(P, "on", lambda: True)
    monkeypatch.setattr(P, "PRE", P.Pre())
    monkeypatch.setattr(B, "_LINE_START", {"t": 1000.0, "text": "Her last line, hours ago."})
    monkeypatch.setattr(B, "_mouth_air_at", lambda: air[0])
    spawned = []
    monkeypatch.setattr(B, "_spawn_speak", lambda txt, pin, *a, **k: (spawned.append(txt) or _Proc(), None))
    return spawned


def _settle(s=0.35):
    time.sleep(s)                     # prespeak polls every 0.1 s on its own thread


def test_an_old_air_time_never_starts_the_rest_while_her_clause_waits(monkeypatch):
    air = [1000.3]                                        # the player's air_at from her LAST line
    spawned = _live(monkeypatch, air)
    B.prespeak_rest(REST, None, B._cancel_token, clause=CLAUSE, floor=2000.0)   # the reply is done, the clause waits
    _settle()
    assert spawned == []                                  # main started it here: rest, clause, rest again
    B._LINE_START.update(t=2001.0, text=B.spoken_form(CLAUSE))                   # her clause's own line is started
    _settle()
    assert spawned == []                                  # not yet on the air: the old air time still does not count
    air[0] = 2001.6                                       # her clause on the air
    _settle()
    assert spawned == [B.spoken_form(REST)]
    P.PRE.drop()


def test_a_tool_callout_of_this_turn_does_not_open_it(monkeypatch):
    air = [1000.3]
    spawned = _live(monkeypatch, air)
    B.prespeak_rest(REST, None, B._cancel_token, clause=CLAUSE, floor=2000.0)
    B._LINE_START.update(t=2000.5, text=B.spoken_form("Checking the weather."))  # a callout, this turn
    air[0] = 2000.9                                       # the callout on the air
    _settle()
    assert spawned == []
    B._LINE_START.update(t=2003.0, text=B.spoken_form(CLAUSE))
    air[0] = 2003.5
    _settle()
    assert spawned == [B.spoken_form(REST)]
    P.PRE.drop()


def test_the_same_words_from_an_earlier_turn_do_not_open_it(monkeypatch):
    air = [1500.4]
    spawned = _live(monkeypatch, air)
    B._LINE_START.update(t=1500.0, text=B.spoken_form(CLAUSE))   # she said the same clause in an earlier turn
    B.prespeak_rest(REST, None, B._cancel_token, clause=CLAUSE, floor=2000.0)
    _settle()
    assert spawned == []
    P.PRE.drop()


def test_clause_line_start_reads_only_her_clause_of_this_turn(monkeypatch):
    monkeypatch.setattr(B, "_LINE_START", {"t": 2001.0, "text": B.spoken_form(CLAUSE)})
    assert B.clause_line_start(CLAUSE, 2000.0) == 2001.0
    assert B.clause_line_start(CLAUSE, 2002.0) is None
    assert B.clause_line_start("Another clause.", 2000.0) is None


def test_the_give_up_is_kept_when_her_clause_never_starts(monkeypatch):
    monkeypatch.setattr(P, "on", lambda: True)
    logged, spawned = [], []
    t = P.Pre().arm("x", 1, lambda: None, spawn=lambda s: spawned.append(s) or (_Proc(), None),
                    air_at=lambda: 9e9, token_now=lambda: 1, log=logged.append, wait_s=0.0, sleep=lambda s: None)
    t.join(2)
    assert spawned == [] and logged == [{"event": "prespeak_skipped", "why": "clause_not_on_air"}]
    assert P.WAIT_AIR_S == 8.0


def test_a_plain_number_still_works_as_before(monkeypatch):
    monkeypatch.setattr(P, "on", lambda: True)
    spawned = []
    t = P.Pre().arm("x", 1, 100.0, spawn=lambda s: spawned.append(s) or (_Proc(), None), air_at=lambda: 100.0,
                    token_now=lambda: 1, sleep=lambda s: None)
    t.join(2)
    assert spawned == ["x"]


def test_the_bridge_wires_her_clause_and_the_turns_start():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert "_LINE_START.update(t=t0, text=spoken)" in src                # every line records WHICH line it is
    assert "turn_t = time.time()" in src
    assert "clause=first[\"clause\"], floor=turn_t)" in src
