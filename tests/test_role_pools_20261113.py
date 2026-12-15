"""THE WALKS ARE POOLS (house-rails-75 for house-rails-38, 2026-11-13; the User: "they should randomize in and out respecting Secure flag only";
"randomize from all when secure and randomize from only refs when not"; "out5-ref is proper for Insecure env").

lib/conductor.Graph: a role in library.json names a LIST of clips (the single-key form still reads); the pick is random with no immediate repeat;
the ONLY filter is Secure (casual rows only under Secure, formal always); travel between the two hubs routes through the same pick.
Kill HOUSE_ROLE_POOLS=0 = before (the single key; `<role>_casual` alone under Secure)."""
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

import avatar  # noqa: E402
import conductor as C  # noqa: E402


@pytest.fixture(autouse=True)
def _casual_stored_on(tmp_path, monkeypatch):
    """V2 (2026-12-13): the kit ships with casual clips Off; these tests are about the Secure draw, so the User's On is stored."""
    import crissa_casual_clips as CC
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.delenv("CRISSA_CASUAL_SWITCH", raising=False)
    CC._CACHE.clear()
    assert CC.set_casual(True, "test", tmp_path)[0]

FORMAL_OUT = ["v2-walk-out-5-ref", "v2-walk-out", "v2-walk-out-2", "v2-walk-out-9"]
CASUAL_OUT = ["v2-walk-out-casual", "v2-walk-out-8-casual"]
FORMAL_IN = ["v2-walk-in", "v2-walk-in-2"]
CASUAL_IN = ["v2-walk-in-casual"]


def _room(secure=False, pooled=True):
    clips = {"v2-listen-screen": {"role": "loop", "start": "down", "end": "down", "element": True},
             "v2-away": {"role": "loop", "start": "away", "end": "away", "element": True}}
    for k in FORMAL_OUT + CASUAL_OUT:
        clips[k] = {"role": "slide", "start": "down", "end": "away", "element": True, "category": "casual" if k in CASUAL_OUT else "formal"}
    for k in FORMAL_IN + CASUAL_IN:
        clips[k] = {"role": "slide", "start": "away", "end": "down", "element": True, "category": "casual" if k in CASUAL_IN else "formal"}
    g = C.Graph(clips, {})
    if pooled:
        g.roles = {"walk_out": FORMAL_OUT, "walk_out_casual": CASUAL_OUT, "walk_in": FORMAL_IN, "walk_in_casual": CASUAL_IN}
    else:
        g.roles = {"walk_out": "v2-walk-out", "walk_out_casual": "v2-walk-out-casual", "walk_in": "v2-walk-in", "walk_in_casual": "v2-walk-in-casual"}
    g.secure = secure
    return g


def _draws(g, key, n=200):
    out = []
    for _ in range(n):
        k = g.resolve(key)
        out.append(k)
        g.pool_played(k)
    return out


def test_not_secure_draws_only_the_formal_refs_and_every_one_of_them():
    got = _draws(_room(secure=False), "crissa-walk-out")
    assert set(got) == set(FORMAL_OUT)


def test_secure_draws_from_all_formal_and_casual():
    got = _draws(_room(secure=True), "crissa-walk-out")
    assert set(got) == set(FORMAL_OUT + CASUAL_OUT)
    got_in = _draws(_room(secure=True), "crissa-walk-in")
    assert set(got_in) == set(FORMAL_IN + CASUAL_IN)


def test_no_immediate_repeat():
    for sec in (False, True):
        got = _draws(_room(secure=sec), "crissa-walk-out", 300)
        assert all(a != b for a, b in zip(got, got[1:]))


def test_the_pick_holds_until_it_plays():
    g = _room()
    a = g.resolve("crissa-walk-out")
    assert all(g.resolve("crissa-walk-out") == a for _ in range(20))
    g.pool_played(a)
    assert g.resolve("crissa-walk-out") != a


def test_travel_between_the_hubs_takes_the_same_pick_and_never_a_casual_when_not_secure():
    g = _room(secure=False)
    for _ in range(50):
        hop = g.slide_between("down", "away")
        assert hop in FORMAL_OUT and hop == g.resolve("crissa-walk-out")
        g.pool_played(hop)
    gs = _room(secure=True)
    seen = set()
    for _ in range(200):
        hop = gs.slide_between("down", "away")
        seen.add(hop)
        gs.pool_played(hop)
    assert seen == set(FORMAL_OUT + CASUAL_OUT)


def test_a_library_with_one_walk_behaves_as_today():
    for sec in (False, True):
        g = _room(secure=sec, pooled=False)
        want = "v2-walk-out" if not sec else None
        got = set(_draws(g, "crissa-walk-out", 50))
        if want:
            assert got == {"v2-walk-out"}
        else:
            assert got == {"v2-walk-out", "v2-walk-out-casual"}       # Secure: the pool is formal + casual (38's reading of his rule)


def test_the_kill_switch_is_the_old_resolve(monkeypatch):
    monkeypatch.setenv("HOUSE_ROLE_POOLS", "0")
    g = _room(secure=False)
    assert g.resolve("crissa-walk-out") == "v2-walk-out-5-ref"            # the list's first = the stock key
    gs = _room(secure=True)
    assert gs.resolve("crissa-walk-out") == "v2-walk-out-casual"         # the old Secure rule: the casual one alone


def test_the_avatar_reads_a_pool_as_a_list(tmp_path):
    lib = tmp_path / "libraries" / "crissa-room"
    lib.mkdir(parents=True)
    (lib / "library.json").write_text(json.dumps({"name": "room", "roles": {"walk_out": FORMAL_OUT, "door": "v2-fl-turn-door"}}))
    r = avatar.roles(lib)
    assert r["walk_out"] == FORMAL_OUT and r["door"] == "v2-fl-turn-door"


def test_seeded_rng_is_uniform_enough():
    g = _room(secure=True)
    rng = random.Random(7)
    counts = {}
    for _ in range(600):
        k = g.pool_pick("walk_out", rng)
        counts[k] = counts.get(k, 0) + 1
        g.pool_played(k)
    assert set(counts) == set(FORMAL_OUT + CASUAL_OUT) and min(counts.values()) > 60


def test_the_kill_switch_takes_the_first_clip_this_library_has(monkeypatch):
    """a carried library that lacks the stock clip still walks: the first listed clip it HAS (the default skin lists v2-walk-out-5-ref first)"""
    monkeypatch.setenv("HOUSE_ROLE_POOLS", "0")
    g = _room(secure=False)
    del g.clips["v2-walk-out-5-ref"]
    assert g.resolve("crissa-walk-out") == "v2-walk-out"


def test_the_default_skin_lists_the_stock_walk_first():
    skin = json.loads((ROOT / "config" / "crissa-default-skin.json").read_text())["library"]["roles"]
    assert skin["walk_out"][0] == "v2-walk-out-5-ref"
    # 2026-12-13: the casual pools follow his Library (the walk-in he passed, the retake of the walk-out whose door edges he faulted)
    assert "v2-walk-out-10-casual" in skin["walk_out_casual"] and "v2-walk-out-8-casual" not in skin["walk_out_casual"]
    assert "v2-walk-in-8-casual" in skin["walk_in_casual"]
