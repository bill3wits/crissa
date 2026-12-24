"""12-16 (his 04:53 reading): a pause-role clip is never dealt as an idle fidget under a voice (HOUSE_PAUSE_CLIPS_NOT_IDLE). Rebuilt from his library's own rows (v2-listen-screen / v2-work-* / v2-fl-* / v2-pause-*, one hub 'down')."""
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
    C.PAUSE_CLIPS_NOT_IDLE = True


def test_as_today_the_bag_deals_a_pause_clip_on_air():
    C.PAUSE_CLIPS_NOT_IDLE = False
    assert any(k in PAUSE for k in _draw(air=True)), "the saved sequence: a pause clip dealt under the voice"


def test_on_air_the_bag_never_deals_a_pause_role_clip():
    got = _draw(air=True)
    assert got and not any(k in PAUSE for k in got), set(got)
    assert any(k and k.startswith("v2-fl-") for k in got)          # the ordinary flourishes still come round


def test_in_the_gap_no_pause_clip_either():
    assert not any(k in PAUSE for k in _draw(gap_ago=0.7))
    assert not set(_seq(0, gap_ago=0.7).pool()) & PAUSE


def test_off_the_air_idle_fidgets_still_include_the_pause_clips():
    assert set(_seq(0, gap_ago=30.0).pool()) & PAUSE


def test_a_planned_pause_is_not_blocked():
    s = _seq(1, air=True)
    s.wait_pass = {"v2-pause-fist"}
    assert s.speech_ok("v2-pause-fist")
    assert s.insert("v2-pause-fist", 0.0, ttl=0, front=True, by="stall").get("taken")
