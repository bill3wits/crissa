"""12-16 (his 04:53 reading): a reading must not drift to a bowed work loop between its pieces (HOUSE_READING_NO_WORK_DRIFT). Rebuilt from his library's own rows (v2-listen-screen / v2-work-* / v2-fl-* / v2-pause-*, one hub 'down')."""
import os
import random
import time
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
os.environ["CRISSA_CORE_ROTATE"] = "1"

import conductor as C  # noqa: E402


def _row(role, scheduled=False, speech=None):
    r = {"role": role, "start": "down", "end": "down", "element": True, "idle": False, "scheduled": scheduled}
    if speech is not None:
        r["speech"] = speech
    return r


CLIPS = {
    "v2-listen-screen": _row("loop"), "v2-work-a": _row("loop"), "v2-work-b": _row("loop"), "v2-work-c": _row("loop"),
    "v2-work-down": _row("loop"),
    "v2-fl-head-tilt": _row("flourish", True), "v2-fl-stretch": _row("flourish", True),
    "v2-pause-hair": _row("flourish", True, False), "v2-pause-fist": _row("flourish", True),
    "v2-pause-hold": _row("flourish", True), "v2-pause-sip-quick": _row("flourish", True), "v2-pause-swallow": _row("flourish", True),
}
POOLS = {"v2-listen": ["v2-listen-screen", "v2-fl-head-tilt"],
         "v2-work": ["v2-work-a", "v2-work-b", "v2-work-c", "v2-work-down", "v2-fl-stretch"],
         "stall": ["v2-pause-hair"], "work": ["v2-pause-fist", "v2-pause-hold", "v2-pause-sip-quick", "v2-pause-swallow"]}
ROLES = {"stall": ["v2-pause-hair", "v2-pause-fist", "v2-pause-sip-quick", "v2-pause-swallow"], "pause_short": ["v2-pause-hold"]}
PAUSE = set(ROLES["stall"]) | set(ROLES["pause_short"])


def _seq(seed, air=False, gap_ago=None):
    g = C.Graph(dict((k, dict(v)) for k, v in CLIPS.items()), POOLS)
    g.roles = dict(ROLES)
    g.listen_loop = g.rest_loop = "v2-listen-screen"
    s = C.Sequencer(g, rng=random.Random(seed))
    s.conversation = False
    s.now = "v2-listen-screen"
    s.wraps = 10
    s.hold_flourishes = air
    if gap_ago is not None:
        s._air_last_at = time.time() - gap_ago
    return s


def _draw(**kw):
    return [_seq(seed, **kw).next_key() for seed in range(200)]


def teardown_function(_f):
    C.READING_NO_WORK_DRIFT = True


def test_as_today_a_gap_wrap_turns_to_the_work_set_and_sometimes_the_bowed_film():
    C.READING_NO_WORK_DRIFT = False
    got = _draw(gap_ago=0.7)
    assert "v2-work-down" in got, "the saved sequence: the gap rolls the bowed film"


def test_in_the_gap_between_pieces_no_core_turn_to_a_work_loop():
    got = _draw(gap_ago=0.7)
    assert not any(k and k.startswith("v2-work") for k in got), set(got)


def test_on_air_no_core_turn_either():
    assert not any(k and k.startswith("v2-work") for k in _draw(air=True))


def test_long_after_the_voice_the_wall_idles_as_before():
    assert "v2-work-down" in _draw(gap_ago=30.0)


def test_core_pick_holds_in_the_gap():
    assert _seq(0, gap_ago=0.5).core_pick() is None
    assert _seq(0, gap_ago=30.0).core_pick() is not None
