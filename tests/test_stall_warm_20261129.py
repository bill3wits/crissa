"""THE STALL NEVER DECODES A FILM INSIDE ITS LOCK OR ON THE HTTP THREAD (2026-11-29, round 2's 10:33:01: house-speak gives
the player 0.4 s; the first plan for a film decoded it on the HTTP thread inside the stall's lock, the POST timed out
although the reservation was made, and the render thread's tick waited on that lock). With the player's hooks attached
(tool_work_down.attach(ready=..., warm=...)): a plan / ask / play / spoken plan uses only WARM films; a cold one is asked of
the warm thread and the answer comes at once ("<key> is not warm yet", or a warm one of the pool). The player warms the
stall (and spoken) films at its start and says "stall films warm: N of M in <s> s". No hooks = today."""
from __future__ import annotations

import time

import pytest

import test_stall_spoken_20261129 as SPK  # noqa: E402  (lib/ on the path)
from test_stall_play_20261129 import ANCHORS, COND, DESK, N, PLATE, SN, STALLS, _world  # noqa: F401

import tool_work_down as T  # noqa: E402

SLOW_S = 0.3
FAST_S = 0.05


class SlowLib:
    """A decoder that takes SLOW_S for a film not in its cache (as the player's Library: _frames is the cache)."""

    def __init__(self, lens, known, warm=()):
        self.lens, self.known, self._frames, self.decoded = dict(lens), set(known), {}, []
        for k in warm:
            self._frames[k] = [0] * self.lens.get(k, N)

    def frames(self, key):
        if key not in self.known:
            return None
        if key not in self._frames:
            self.decoded.append(key)
            time.sleep(SLOW_S)
            self._frames[key] = [0] * self.lens.get(key, N)
        return self._frames[key]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_PLAY", "HOUSE_STALL_PLAN", "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_SPOKEN", "HOUSE_TOOL_WORK_DOWN"):
        monkeypatch.delenv(k, raising=False)
    yield
    T.attach(ready=None, warm=None)                       # never leak the hooks into another test


def _cold_world(warm=()):
    st, ph, clock, notes = _world()
    loops = [k for k, r in DESK.items() if r["role"] == "loop"]
    ph.lib = SlowLib({k: SN for k in STALLS}, DESK.keys(), warm=list(loops) + list(warm))
    asked = []
    T.attach(ready=lambda k: k in ph.lib._frames, warm=lambda keys: asked.extend(keys))
    return st, ph, clock, notes, asked


def _timed(fn, *a, **kw):
    t0 = time.perf_counter()
    out = fn(*a, **kw)
    return out, time.perf_counter() - t0


def test_a_plan_for_cold_films_answers_at_once_and_asks_the_warm_thread():
    st, ph, clock, _, asked = _cold_world()
    out, took = _timed(st.plan, ph, 3.0, ANCHORS)
    assert took < FAST_S, took
    assert out["pick"] is None and out["why"] == "v2-stall-keys is not warm yet"
    assert ph.lib.decoded == [] and set(asked) == set(STALLS) and st.reserved is None


def test_a_plan_picks_a_warm_film_when_the_pool_has_one():
    st, ph, clock, _, asked = _cold_world(warm=["v2-stall-smile"])
    out, took = _timed(st.plan, ph, 3.0, ANCHORS)
    assert took < FAST_S and out["pick"] == "v2-stall-smile" and ph.lib.decoded == []


def test_a_plain_ask_uses_only_warm_films_too():
    st, ph, clock, _, asked = _cold_world()
    out, took = _timed(st.ask, ph, 3.0, "", ANCHORS)
    assert took < FAST_S and out["played"] is None and "not warm yet" in out["why"] and ph.lib.decoded == []


def test_a_play_of_a_reservation_whose_film_went_cold_answers_at_once_and_keeps_it():
    st, ph, clock, _, asked = _cold_world(warm=["v2-stall-keys"])
    pick = st.plan(ph, 3.0, ANCHORS)["pick"]
    ph.lib._frames.pop(pick)                              # evicted by the cache's byte cap
    out, took = _timed(st.play_pick, ph, pick, "", ANCHORS)
    assert took < FAST_S and out["played"] is None and out["why"] == "%s is not warm yet" % pick
    assert st.reserved and ph.lib.decoded == [] and pick in asked
    ph.lib._frames[pick] = [0] * SN                       # the warm thread did its work
    out, took = _timed(st.play_pick, ph, pick, "", ANCHORS)
    assert took < FAST_S and out["played"] == pick


def test_a_spoken_plan_for_cold_films_answers_at_once(tmp_path):
    for k, s in (("v2-notice-a", 1.1), ("v2-notice-b", 1.2), ("v2-thanks-a", 0.9), ("v2-warn-a", 2.4)):
        SPK._wav(tmp_path / ("clip-%s.wav" % k), s)
    sp, st, ph, clock, _ = SPK._world()
    loops = [k for k, r in SPK.DESK.items() if r["role"] == "loop"]
    ph.lib = SlowLib(SPK.LENS, SPK.DESK.keys(), warm=loops + ["v2-stall-keys", "v2-stall-glance"])
    asked = []
    T.attach(ready=lambda k: k in ph.lib._frames, warm=lambda keys: asked.extend(keys))
    out, took = _timed(sp.plan, ph, SPK.SEQ, SPK.ANCHORS, lib_dir=tmp_path)
    assert took < FAST_S and out["picks"] == [] and "not warm yet" in out["why"] and ph.lib.decoded == []
    assert {"v2-notice-a", "v2-notice-b"} <= set(asked)


def test_the_render_tick_never_waits_behind_a_decode():
    """The plan holds the stall's lock only for in-memory work: with cold films it never calls the decoder at all."""
    st, ph, clock, _, asked = _cold_world()
    t0 = time.perf_counter()
    for _ in range(20):
        st.plan(ph, 3.0, ANCHORS)
        st.tick(ph)
    assert time.perf_counter() - t0 < FAST_S * 4 and ph.lib.decoded == []


def test_with_no_hooks_it_decodes_in_place_as_before():
    st, ph, clock, _ = _world()
    T.attach(ready=None, warm=None)
    out = st.plan(ph, 3.0, ANCHORS)
    assert out["pick"] in STALLS                          # today's behaviour (the stand-in decodes at once)


def test_the_player_warms_them_at_its_start_and_attaches_the_hooks_under_the_switch():
    i = COND.index('        print("[conductor] stall pool: unreadable (%s)" % e, flush=True)\n')
    after = COND[i:i + 1200]
    assert "    if STALL_PLAY:\n        _stall_hooks_attach()\n" in after
    assert 'threading.Thread(target=_stall_warm_at_start, name="stall-warm-start", daemon=True).start()' in after
    assert '"[conductor] stall films warm: %d of %d in %.2f s%s"' in COND
    assert "def _stall_warm_keys(" in COND and "tool_work_down.attach(ready=_stall_ready, warm=_stall_warm_keys)" in COND
