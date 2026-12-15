"""12-14 14:53, his live run: he woke Crissa from a long idle (the work set on the glass); TWO seconds after the wake the pose was dealt under the wake answer
(a way up has no mouth: a closed mouth under a playing voice). Two faults, both with the session OPEN (conversation True) as the real Wall has it:
(1) the quiet is measured from the LATEST of the session's open, the last word heard, the end of her last line (not from a stale last-heard stamp);
(2) the pose is never dealt while a line is waiting to be spoken or is being spoken."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

import conductor as C  # noqa: E402
import crissa_knees_loops as K  # noqa: E402
from test_knees_in_session_20261214 import ENV, UP, _room, _step  # noqa: E402

T = 100000.0


def _pose(voice_at):
    p = K.KneesPose(rng=random.Random(1))
    p.voice_at = voice_at
    return p


def _wake(p, at, line_end=None):
    """The Wall at long idle (no conversation), then the wake: the session opens and her answer is announced."""
    p.observe(at - 3600.0, False, ENV, conversation=False)
    p.observe(at, False, ENV, conversation=True)
    if line_end is not None:
        p.note_line(at, line_end)


def test_a_wake_after_an_hour_idle_deals_nothing_for_20s_after_the_wake_answer_ends():
    g, p = _room(), _pose(voice_at=T - 3600.0)               # the last word heard was an hour ago
    _wake(p, T, line_end=T + 5.0)
    for t in (T + 2.0, T + 5.5, T + 15.0, T + 24.0):
        p.observe(t, False, ENV, conversation=True)
        assert _step(p, g, t, "desk-loop") == (None, False), t
    p.observe(T + 26.0, False, ENV, conversation=True)
    assert _step(p, g, T + 26.0, "desk-loop") == (UP, True)


def test_the_session_open_alone_holds_the_deal_for_the_quiet_even_with_no_line_noted():
    g, p = _room(), _pose(voice_at=T - 3600.0)
    _wake(p, T)
    assert _step(p, g, T + 2.0, "desk-loop") == (None, False)
    assert _step(p, g, T + 19.0, "desk-loop") == (None, False)
    assert _step(p, g, T + 21.0, "desk-loop") == (UP, True)


def test_a_line_waiting_or_being_spoken_blocks_every_deal_even_after_a_long_quiet():
    g, p = _room(), _pose(voice_at=0.0)
    p.note_line(T, T + 30.0)                                   # announced, not yet over
    assert _step(p, g, T + 10.0, "desk-loop") == (None, False)
    assert _step(p, g, T + 10.0, "desk-loop", conversation=False, due=True) == (None, False)       # the idle dealer too
    assert _step(p, g, T + 51.0, "desk-loop") == (UP, True)                                          # 20 s after it ended


def test_a_line_announced_with_no_end_is_pending_until_it_is_cancelled():
    g, p = _room(), _pose(voice_at=0.0)
    p.note_line(T, None)
    assert _step(p, g, T + 20.0, "desk-loop") == (None, False)
    p.line_cancelled()
    assert _step(p, g, T + 21.0, "desk-loop") == (UP, True)


def test_twenty_s_of_quiet_inside_a_session_after_an_exchange_deals_as_today():
    g, p = _room(), _pose(voice_at=T)
    p.observe(T - 100.0, False, ENV, conversation=True)        # the session has been open a while
    p.note_line(T - 10.0, T - 5.0)
    assert _step(p, g, T + 21.0, "desk-loop") == (UP, True)


def test_the_idle_deal_from_the_desk_loop_is_unchanged():
    g, p = _room(), _pose(voice_at=None)
    assert _step(p, g, T, "desk-loop", conversation=False, due=True) == (UP, True)


def test_the_player_tells_the_pose_about_every_announced_line():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    a = src.index("def _flashhead_announce(")
    body = src[a:a + 2500]
    assert "knees_line" in body
    assert hasattr(C.Sequencer, "knees_line")
