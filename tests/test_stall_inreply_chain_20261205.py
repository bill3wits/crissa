"""THE PLAYER'S HALF OF THE IN-REPLY SILENT FILL (2026-12-05; HOUSE_SPEAK_INREPLY_SILENT_FILL in the player's environment,
default 0). house-speak asks each chained clip with {"chain": {"hold": <piece>, "avoid": [clips played in this hold]}}:
inside one hold the 8 s gap between stalls does not apply, the wait may pass the one-stall ceiling, and the pick avoids the
clips already played; a chain from another hold keeps the gap; the switch off = the chain is ignored (today). Each clip still
ends on the plate's frame 0 (the stall's own end). AMENDED 14:33 (his "I'd prefer it simply runs a flourish for falling
behind" / "sips, tucks hair, maybe any of them is fine"): a chain draws from EVERY flourish on her hub (fill_clips), never
her heads-down moves; the optional row tag fill: "speech" keeps a clip out of a pause ("paused" / absent = allowed).
Model-free, on the world of tests/test_stall_play_20261129.py."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("stall_play_world", ROOT / "tests" / "test_stall_play_20261129.py")
W = importlib.util.module_from_spec(_s)
_s.loader.exec_module(W)
T = W.T


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_PLAY",
              "HOUSE_SPEAK_INREPLY_SILENT_FILL"):
        monkeypatch.delenv(k, raising=False)


ROLES = {"stall": list(W.STALLS), "look_up": ["v2-look-up"], "back_to_work": ["v2-back-to-work"]}
FILL = sorted(["v2-fl-head-tilt", "v2-fl-stretch"] + list(W.STALLS))     # the 5 flourishes on "down" a pause may use


def _world(monkeypatch, tags=None):
    if tags:
        desk = {k: (dict(v, fill=tags[k]) if k in tags else v) for k, v in W.DESK.items()}
        monkeypatch.setattr(W, "DESK", desk)
    return W._world(roles=ROLES)


def _chain(st, ph, clock, hold, need, avoid):
    return st.ask(ph, need, hold, W.ANCHORS, chain={"hold": hold, "avoid": list(avoid)})


def test_inside_one_hold_the_gap_does_not_apply_and_each_clip_differs(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    st, ph, clock, _ = _world(monkeypatch)
    seen = []
    for _ in range(3):
        out = _chain(st, ph, clock, "r1-2-p5", 15.0, seen)       # 15 s: over the 9 s one-stall ceiling, chained
        assert out["played"], out
        assert out["chain"] is True
        seen.append(out["played"])
        W._play_through(st, ph, clock)
        assert ph.key == W.PLATE and ph.i == 0 and st.key is None   # each one ended on the anchor
    assert len(set(seen)) == 3, seen


def test_when_every_clip_has_played_in_the_hold_none_is_repeated(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    st, ph, clock, _ = _world(monkeypatch)
    out = _chain(st, ph, clock, "r1-2-p5", 30.0, FILL)
    assert out["played"] is None and "every pause clip" in out["why"]


def _drain(monkeypatch, tags=None):
    """Chain inside one hold until the player says every clip has played; the clips in the order played."""
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    st, ph, clock, _ = _world(monkeypatch, tags)
    seen = []
    for _ in range(12):
        out = _chain(st, ph, clock, "r1-2-p7", 30.0, seen)
        if not out["played"]:
            assert "every pause clip" in out["why"], out
            break
        seen.append(out["played"])
        W._play_through(st, ph, clock)
        assert ph.key == W.PLATE and ph.i == 0                    # on the anchor after each
    return seen


def test_a_pool_of_five_flourishes_is_used_without_repeats(monkeypatch):
    seen = _drain(monkeypatch)
    assert len(seen) == 5 and sorted(seen) == FILL, seen          # any flourish, each once, never look_up / back_to_work


def test_no_tags_all_are_used_and_a_speech_tag_is_never_a_pause(monkeypatch):
    assert T.fill_clips(W._world(roles=ROLES)[1].seq.graph, "down") == FILL
    seen = _drain(monkeypatch, tags={"v2-fl-stretch": "speech", "v2-stall-keys": "paused"})
    assert "v2-fl-stretch" not in seen and "v2-stall-keys" in seen and len(seen) == 4


def test_another_hold_keeps_the_gap(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    st, ph, clock, _ = _world(monkeypatch)
    assert _chain(st, ph, clock, "r1-2-p5", 4.0, [])["played"]
    W._play_through(st, ph, clock)
    out = _chain(st, ph, clock, "r1-2-p6", 4.0, [])
    assert out["played"] is None and "apart" in out["why"]


def test_switch_off_ignores_the_chain(monkeypatch):
    st, ph, clock, _ = W._world()
    a = st.ask(ph, 4.0, "r1-2-p5", W.ANCHORS, chain={"hold": "r1-2-p5", "avoid": []})
    assert a["played"] and "chain" not in a
    W._play_through(st, ph, clock)
    b = st.ask(ph, 4.0, "r1-2-p5", W.ANCHORS, chain={"hold": "r1-2-p5", "avoid": [a["played"]]})
    assert b["played"] is None and "apart" in b["why"]                  # today's gap
    st, ph, clock, _ = W._world()
    assert "over" in st.ask(ph, 15.0, "x", W.ANCHORS, chain={"hold": "x", "avoid": []})["why"]


def test_no_chain_is_today_with_the_switch_on(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    st, ph, clock, _ = W._world()
    out = st.ask(ph, 2.5, "r1-p2", W.ANCHORS)
    assert set(out) == {"ok", "played", "lands_at", "why"}
    assert "over" in st.ask(ph, 15.0, "", W.ANCHORS)["why"] or st.key is not None


def test_the_conductor_passes_the_chain_only_when_asked():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert '**({"chain": body["chain"]} if "chain" in body else {})' in src


# ---- 14:41: the first-choice pause clip ("the 50% pause clip as it looks like a swallow"), ONE library setting -------------
def _firsts(monkeypatch, roles=None, n_holds=200):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    monkeypatch.setenv("HOUSE_STALL_GAP_S", "0")
    st, ph, clock, _ = W._world(roles=dict(ROLES, **(roles or {})))
    got = []
    for i in range(n_holds):
        out = st.ask(ph, 4.0, "r1-%d-p2" % i, W.ANCHORS, chain={"hold": "r1-%d-p2" % i, "avoid": [], "n": 1})
        assert out["played"], out
        got.append((out["played"], out["first_choice"]))
        W._play_through(st, ph, clock)
    return got


def test_the_first_choice_is_picked_about_half_the_time(monkeypatch):
    got = _firsts(monkeypatch, {"pause_first": "v2-stall-glance"})
    share = sum(1 for k, f in got if f) / len(got)
    assert 0.38 <= share <= 0.62, share                                   # seeded: the default weight 0.5
    assert all((k == "v2-stall-glance") == f for k, f in got)            # otherwise always another clip


def test_the_setting_flips_the_clip_without_code(monkeypatch):
    got = _firsts(monkeypatch, {"pause_first": "v2-fl-stretch", "pause_first_weight": "1"}, 20)
    assert {k for k, _ in got} == {"v2-fl-stretch"}
    monkeypatch.setenv("HOUSE_STALL_PAUSE_FIRST", "v2-stall-smile")      # the env (a drop-in) wins over the library
    got = _firsts(monkeypatch, {"pause_first": "v2-fl-stretch", "pause_first_weight": "1"}, 20)
    assert {k for k, _ in got} == {"v2-stall-smile"}
    monkeypatch.setenv("HOUSE_STALL_PAUSE_FIRST_WEIGHT", "0")
    got = _firsts(monkeypatch, {"pause_first": "v2-fl-stretch"}, 20)
    assert "v2-stall-smile" not in {k for k, _ in got}


def test_the_default_first_choice_is_v2_stall_glance():
    st, ph, clock, _ = W._world(roles=ROLES)
    assert T.pause_first(ph.seq.graph) == ("v2-stall-glance", 0.5)   # his eye 12-05: "okay I like the looks ddown"


def test_the_second_clip_is_any_other(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    st, ph, clock, _ = W._world(roles=dict(ROLES, pause_first="v2-stall-glance", pause_first_weight="1"))
    a = st.ask(ph, 9.0, "r1-9-p2", W.ANCHORS, chain={"hold": "r1-9-p2", "avoid": [], "n": 1})
    W._play_through(st, ph, clock)
    b = st.ask(ph, 9.0, "r1-9-p2", W.ANCHORS, chain={"hold": "r1-9-p2", "avoid": [a["played"]], "n": 2})
    assert a["played"] == "v2-stall-glance" and b["played"] not in (None, a["played"]) and b["first_choice"] is False


# ---- THE PAUSE LADDER, rung 2: the short swallow from the library role pause_short -----------------------------------
def test_rung_short_draws_only_from_pause_short_and_says_when_it_is_empty(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_INREPLY_SILENT_FILL", "1")
    st, ph, clock, _ = W._world(roles=ROLES)
    out = st.ask(ph, 2.4, "r1-3-p2", W.ANCHORS, chain={"hold": "r1-3-p2", "avoid": [], "n": 1, "rung": "short"})
    assert out["played"] is None and "no pause_short clip" in out["why"]
    st, ph, clock, _ = W._world(roles=dict(ROLES, pause_short=["v2-stall-keys"]))
    out = st.ask(ph, 2.4, "r1-3-p2", W.ANCHORS, chain={"hold": "r1-3-p2", "avoid": [], "n": 1, "rung": "short"})
    assert out["played"] == "v2-stall-keys" and out["first_choice"] is False
