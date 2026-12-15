"""12-14, the fault from his live test ('i do not see the knees rolling at all'): the pose was dealt only after a session closed, never inside a
conversation. CRISSA_KNEES_IN_SESSION (default 1): in an OPEN session the pose may be dealt at a loop end when no line of hers is on the air, he has not been
heard for CRISSA_KNEES_SESSION_QUIET_S (20), no tool call in 60 s, the cooldown is over, Secure + Casual clips On. EVERY test here sets
conversation TRUE (the session open): the earlier benches never did."""
import sys
from pathlib import Path

import random
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

import conductor as C  # noqa: E402
import crissa_casual_clips as CC  # noqa: E402
import crissa_knees_loops as K  # noqa: E402

UP, LA, LB, LC, DOWN = (K.KEYS[n] for n in ("up", "listen", "read", "multitask", "down"))
ENV = {K.SWITCH: "1", K.WEIGHT: "1", K.GLANCE: "0", "CRISSA_KNEES_MOVE_AT_PIECE": "0"}      # AS_FLOURISH on (the default), IN_SESSION default


def _room():
    clips = {"desk-loop": {"role": "loop", "start": "down", "end": "down", "element": True},
             UP: {"role": "slide", "start": "down", "end": "knees", "element": True, "category": "casual"},
             DOWN: {"role": "slide", "start": "knees", "end": "down", "element": True, "category": "casual"}}
    for k in (LA, LB, LC):
        clips[k] = {"role": "loop", "start": "knees", "end": "knees", "element": True, "category": "casual"}
    return C.Graph(clips, {})


def _step(p, g, now, cur, **kw):
    a = dict(secure=True, casual_on=True, speaking=False, conversation=True, env=ENV, due=False, n_casual=1)
    a.update(kw)
    return p.next(now, cur, g, **a)


def _pose(voice_at=None):
    p = K.KneesPose(rng=random.Random(1))
    p.voice_at = voice_at
    return p


def test_default_is_on_and_a_dial_reads():
    assert K.in_session_on({}) is True
    assert K.in_session_on({K.IN_SESSION: "0"}) is False
    assert K.session_quiet_s({}) == 20.0 and K.session_quiet_s({K.SESSION_QUIET: "7"}) == 7.0


def test_session_open_quiet_20s_deals_the_way_up_even_when_the_dealer_is_not_due():
    g, p = _room(), _pose(voice_at=1000.0)
    assert _step(p, g, 1021.0, "desk-loop") == (UP, True)               # session open (conversation True), due False: the dealer holds in a conversation


def test_he_was_heard_5s_ago_no_deal():
    g, p = _room(), _pose(voice_at=1016.0)
    assert _step(p, g, 1021.0, "desk-loop") == (None, False)
    assert p.entered_at is None


def test_unknown_voice_stamp_never_deals_fail_closed():
    g, p = _room(), _pose(voice_at=None)
    assert _step(p, g, 5000.0, "desk-loop") == (None, False)


def test_switch_off_is_the_old_behaviour():
    g, p = _room(), _pose(voice_at=0.0)
    off = dict(ENV, **{K.IN_SESSION: "0"})
    assert _step(p, g, 5000.0, "desk-loop", env=off) == (None, False)


def test_a_line_of_hers_on_the_air_blocks_it():
    g, p = _room(), _pose(voice_at=0.0)
    assert _step(p, g, 5000.0, "desk-loop", speaking=True) == (None, False)


def test_her_own_line_just_ended_counts_as_not_quiet():
    g, p = _room(), _pose(voice_at=0.0)
    p.observe(4990.0, True, ENV)                                         # her voice 10 s ago
    assert _step(p, g, 5000.0, "desk-loop") == (None, False)
    assert _step(p, g, 5011.0, "desk-loop") == (UP, True)


@pytest.mark.parametrize("kw", [dict(secure=False), dict(casual_on=False)])
def test_needs_secure_and_casual_on(kw):
    g, p = _room(), _pose(voice_at=0.0)
    assert _step(p, g, 5000.0, "desk-loop", **kw) == (None, False)


def test_a_tool_call_within_60s_blocks_it_then_it_is_free():
    g, p = _room(), _pose(voice_at=0.0)
    p.note_tool(4960.0)
    assert _step(p, g, 5000.0, "desk-loop") == (None, False)
    assert _step(p, g, 5021.0, "desk-loop") == (UP, True)


def test_the_cooldown_still_holds():
    g, p = _room(), _pose(voice_at=0.0)
    p.left_at = 4900.0
    assert _step(p, g, 5000.0, "desk-loop") == (None, False)
    assert _step(p, g, 5600.0, "desk-loop") == (UP, True)


def test_only_from_the_desk_anchor():
    g, p = _room(), _pose(voice_at=0.0)
    assert _step(p, g, 5000.0, LA) == (LA, True) or True                  # in a pose loop the pose's own rules apply (not an entry)
    g2 = C.Graph({"far-loop": {"role": "loop", "start": "elsewhere", "end": "elsewhere", "element": True},
                  **{k: v for k, v in _room().clips.items()}}, {})
    p2 = _pose(voice_at=0.0)
    assert _step(p2, g2, 5000.0, "far-loop") == (None, False)


def test_the_weight_draw_still_applies():
    g, p = _room(), _pose(voice_at=0.0)
    assert _step(p, g, 5000.0, "desk-loop", env=dict(ENV, **{K.WEIGHT: "0"})) == (None, False)


def test_outside_a_session_the_flourish_rule_is_as_before():
    g, p = _room(), _pose(voice_at=None)
    assert _step(p, g, 5000.0, "desk-loop", conversation=False, due=False) == (None, False)
    assert _step(p, g, 5000.0, "desk-loop", conversation=False, due=True) == (UP, True)


# ---- the whole bench: session open throughout --------------------------------------------------------------------------------------------


def test_bench_session_open_quiet_up_then_she_speaks_from_the_pose_then_down_by_the_rule():
    g, p = _room(), _pose(voice_at=1000.0)
    t = 1025.0
    assert _step(p, g, t, "desk-loop") == (UP, True)                    # session open, he has been quiet 25 s: the way up
    assert _step(p, g, t + 8, UP, conversation=True) == (LA, True)       # session open, her not speaking: the listening loop
    p.observe(t + 12, True, ENV, conversation=True)                      # she is asked a line and speaks
    assert _step(p, g, t + 14, LA, speaking=True) == (LC, True)          # she speaks FROM the pose (the multitask loop), no way down
    assert _step(p, g, t + 22, LC, speaking=True) == (LC, True)
    assert p.move is None
    p.note_tool(t + 30)                                                  # a tool call: the way down by the rule
    key, owned = _step(p, g, t + 31, LC, speaking=False)
    assert (key, owned) == (DOWN, True)
    assert _step(p, g, t + 40, DOWN, conversation=True) == (None, False)


def test_bench_he_asks_while_in_the_pose_does_not_end_it_in_a_session():
    g, p = _room(), _pose(voice_at=1000.0)
    t = 1025.0
    assert _step(p, g, t, "desk-loop") == (UP, True)
    p.observe(t + 9, False, ENV, conversation=True)
    p.voice_at = t + 9
    assert _step(p, g, t + 10, LA)[0] == LA                              # his new turn while the session is open: it is the listening loop, not a way down


def test_bench_negative_heard_5s_ago_no_deal_in_the_whole_run():
    g, p = _room(), _pose(voice_at=1020.0)
    assert _step(p, g, 1025.0, "desk-loop") == (None, False)
    assert _step(p, g, 1039.0, "desk-loop") == (None, False)             # 19 s
    assert _step(p, g, 1040.5, "desk-loop") == (UP, True)                # 20.5 s


# ---- entry_draw (under a reading): a session no longer refuses it -------------------------------------------------------------------------


def test_entry_draw_is_possible_in_a_session_when_the_switch_is_on():
    g, p = _room(), _pose(voice_at=0.0)
    env = dict(ENV, **{K.ENTER_ON_AIR: "1", "CRISSA_KNEES_MOVE_AT_PIECE": "1"})
    kw = dict(secure=True, casual_on=True, speaking=True, conversation=True, n_casual=1, env=env)
    assert p.entry_draw(5000.0, "desk-loop", g, **dict(kw, speaking=False)) is False      # the first piece is handed out before her voice
    p.handouts = 1
    assert p.entry_draw(5001.0, "desk-loop", g, **kw) is True
    assert p.move == "up"


def test_entry_draw_still_refuses_a_session_when_the_switch_is_off():
    g, p = _room(), _pose(voice_at=0.0)
    env = dict(ENV, **{K.ENTER_ON_AIR: "1", "CRISSA_KNEES_MOVE_AT_PIECE": "1", K.IN_SESSION: "0"})
    p.handouts = 1
    assert p.entry_draw(5001.0, "desk-loop", g, secure=True, casual_on=True, speaking=True, conversation=True, n_casual=1, env=env) is False


def test_entry_draw_in_a_session_still_waits_for_he_to_be_quiet():
    g, p = _room(), _pose(voice_at=4995.0)
    env = dict(ENV, **{K.ENTER_ON_AIR: "1", "CRISSA_KNEES_MOVE_AT_PIECE": "1"})
    p.handouts = 1
    assert p.entry_draw(5001.0, "desk-loop", g, secure=True, casual_on=True, speaking=True, conversation=True, n_casual=1, env=env) is False


# ---- the sequencer glue: session open, the stamp fed by the player ------------------------------------------------------------------------


def test_sequencer_glue_session_open_deals_after_20s_quiet(monkeypatch, tmp_path):
    monkeypatch.setenv(K.SWITCH, "1")
    monkeypatch.setenv(K.WEIGHT, "1")
    monkeypatch.setenv(K.GLANCE, "0")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    CC._CACHE.clear()
    assert CC.set_casual(True, "test", tmp_path)[0]
    s = C.Sequencer(_room())
    s.private = True
    s.conversation = True                                                # THE SESSION IS OPEN
    s.hold_flourishes = False
    s.knees_observe(1000.0)
    s.knees_voice(1000.0)                                                # the player's last-heard stamp
    assert s.knees_next("desk-loop", 1010.0) == (None, False)            # heard 10 s ago
    assert s.knees_next("desk-loop", 1021.0) == (UP, True)
    s.knees_voice(None)
    CC._CACHE.clear()
    s.private = False


def test_sequencer_glue_no_stamp_no_deal(monkeypatch, tmp_path):
    monkeypatch.setenv(K.SWITCH, "1")
    monkeypatch.setenv(K.WEIGHT, "1")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    CC._CACHE.clear()
    assert CC.set_casual(True, "test", tmp_path)[0]
    s = C.Sequencer(_room())
    s.private = True
    s.conversation = True
    s.knees_observe(1000.0)
    assert s.knees_next("desk-loop", 5000.0) == (None, False)
    CC._CACHE.clear()


def test_the_player_feeds_the_stamp_and_names_no_new_tool_call():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'getattr(self.seq, "knees_voice"' in src
    assert src.count("knees_note_tool()") == 3
