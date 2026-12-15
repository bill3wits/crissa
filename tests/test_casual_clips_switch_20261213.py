"""PART V (build 29, 2026-12-13): the Control Panel's Casual clips On / Off (lib/crissa_casual_clips.py; the conductor's
Sequencer.casual_ok() and Graph pool gates; the player's play() / play_refusal; the panel's /v1/casual-clips route and row).
V2: the kit ships OFF (no file, a bad file, a killed switch = Off); {"on": true} = On (a casual clip only in Secure). Off = no casual clip dealt or played in any Security position."""
import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

import conductor as C  # noqa: E402
import crissa_casual_clips as CC  # noqa: E402

FORMAL_OUT = ["v2-walk-out-5-ref", "v2-walk-out"]
CASUAL_OUT = ["v2-walk-out-casual", "v2-walk-out-8-casual"]
FORMAL_IN = ["v2-walk-in"]
CASUAL_IN = ["v2-walk-in-casual"]


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.delenv("CRISSA_CASUAL_SWITCH", raising=False)
    CC._CACHE.clear()
    return tmp_path


def _on(home):
    ok, why = CC.set_casual(True, "test", home)
    assert ok, why


def _off(home):
    ok, why = CC.set_casual(False, "test", home)
    assert ok, why


def _room(secure=False):
    clips = {"v2-listen-screen": {"role": "loop", "start": "down", "end": "down", "element": True},
             "v2-away": {"role": "loop", "start": "away", "end": "away", "element": True},
             "flourish-knees": {"role": "oneshot", "start": "down", "end": "down", "element": False, "keeper": True,
                                "category": "casual"}}
    for k in FORMAL_OUT + CASUAL_OUT:
        clips[k] = {"role": "slide", "start": "down", "end": "away", "element": True,
                    "category": "casual" if k in CASUAL_OUT else "formal"}
    for k in FORMAL_IN + CASUAL_IN:
        clips[k] = {"role": "slide", "start": "away", "end": "down", "element": True,
                    "category": "casual" if k in CASUAL_IN else "formal"}
    g = C.Graph(clips, {})
    g.roles = {"walk_out": FORMAL_OUT, "walk_out_casual": CASUAL_OUT, "walk_in": FORMAL_IN, "walk_in_casual": CASUAL_IN}
    g.secure = secure
    return g


def _draws(g, key, n=150):
    out = []
    for _ in range(n):
        k = g.resolve(key)
        out.append(k)
        g.pool_played(k)
    return out


def test_default_is_off_and_nothing_stored():
    assert CC.casual_on() is False
    assert CC.view()["on"] is False
    assert not CC.path().exists()


def test_fresh_home_secure_never_deals_casual_and_a_forced_play_is_refused():
    assert set(_draws(_room(True), "crissa-walk-out")) == set(FORMAL_OUT)
    assert CC.refusal("flourish-knees", True) == "casual clips are switched off"
    seq = C.Sequencer(_room())
    seq.private = True
    assert seq.casual_ok() is False and seq.can_take("flourish-knees")["ok"] is False


def test_set_on_secure_deals_casual_and_not_secure_does_not(home):
    _on(home)
    assert set(_draws(_room(True), "crissa-walk-out")) == set(FORMAL_OUT + CASUAL_OUT)
    assert set(_draws(_room(False), "crissa-walk-out")) == set(FORMAL_OUT)


def test_on_sequencer_takes_a_casual_flourish_only_when_secure(home):
    _on(home)
    seq = C.Sequencer(_room())
    assert seq.can_take("flourish-knees")["ok"] is False
    seq.private = True
    assert seq.casual_ok() is True
    assert seq.can_take("flourish-knees")["ok"] is True


def test_off_never_dealt_even_when_secure_roles_fall_back_to_formal(home):
    _off(home)
    got = _draws(_room(True), "crissa-walk-out")
    assert set(got) == set(FORMAL_OUT)
    assert set(_draws(_room(True), "crissa-walk-in")) == set(FORMAL_IN)


def test_off_unpooled_roles_use_the_formal_clip(home, monkeypatch):
    monkeypatch.setenv("HOUSE_ROLE_POOLS", "0")
    g = _room(True)
    g.roles = {"walk_out": "v2-walk-out", "walk_out_casual": "v2-walk-out-casual"}
    _on(home)
    assert g.resolve("crissa-walk-out") == "v2-walk-out-casual"      # On: the secure casual take, as before
    _off(home)
    assert g.resolve("crissa-walk-out") == "v2-walk-out"


def test_off_sequencer_refuses_a_casual_take_in_secure_with_the_switch_words(home):
    seq = C.Sequencer(_room())
    seq.private = True
    _off(home)
    assert seq.casual_ok() is False
    v = seq.can_take("flourish-knees")
    assert v["ok"] is False and "switched off" in v["why"]
    assert seq.insert("flourish-knees", 0.0, ttl=0)["taken"] is False


def test_off_takes_effect_without_a_restart_and_back_on_restores(home):
    seq = C.Sequencer(_room(True))
    seq.private = True
    _on(home)
    assert seq.can_take("flourish-knees")["ok"] is True
    _off(home)
    assert seq.can_take("flourish-knees")["ok"] is False
    ok, _ = CC.set_casual(True, "test", home)
    assert ok and seq.can_take("flourish-knees")["ok"] is True


def test_off_drops_a_queued_casual_row_at_the_next_cut(home):
    seq = C.Sequencer(_room())
    seq.private = True
    _on(home)
    assert seq.insert("flourish-knees", 0.0, ttl=0)["taken"] is True
    _off(home)
    assert seq.cut_next() is None


def test_not_secure_message_stays_the_old_one():
    seq = C.Sequencer(_room())
    assert "not Secure" in seq.can_take("flourish-knees")["why"]


def test_stored_value_round_trips_and_is_0600(home):
    assert CC.set_casual(False, "panel", home) == (True, "")
    assert CC.casual_on(home) is False
    assert (CC.path(home).stat().st_mode & 0o777) == 0o600
    assert CC.set_casual(True, "panel", home) == (True, "")
    assert CC.casual_on(home) is True


def test_bad_values_and_unreadable_file_read_as_off(home):
    assert CC.set_casual("no", "panel", home)[0] is False
    assert CC.set_casual(False, "", home)[0] is False
    CC.path(home).write_text("not json")
    CC._CACHE.clear()
    assert CC.casual_on(home) is False
    CC.path(home).write_text('{"on": "yes"}')
    CC._CACHE.clear()
    assert CC.casual_on(home) is False
    CC.path(home).write_text('{"on": true}')
    CC._CACHE.clear()
    assert CC.casual_on(home) is True


def test_refusal_words(home):
    _on(home)
    assert CC.refusal("flourish-knees", False) == "flourish-knees is a casual clip: it plays only in Secure"
    assert CC.refusal("flourish-knees", True) == ""


def test_refusal_words_when_off(home):
    _off(home)
    assert CC.refusal("flourish-knees", True) == "casual clips are switched off"
    assert CC.refusal("flourish-knees", False) == "casual clips are switched off"


def test_kill_switch_reads_off_even_with_on_stored_and_refuses_to_set(home, monkeypatch):
    _on(home)
    monkeypatch.setenv("CRISSA_CASUAL_SWITCH", "0")
    assert CC.casual_on(home) is False
    assert CC.set_casual(True, "panel", home)[0] is False
    assert set(_draws(_room(True), "crissa-walk-out")) == set(FORMAL_OUT)


def test_player_source_wires_play_refusal_and_revoke():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert "if not self.seq.casual_ok() and not BENCH_PLAYS_CASUAL" in src       # play(): a forced play too
    assert "crissa_casual_clips.refusal(key" in src
    assert "elif self.seq.private and not self.seq.casual_ok()" in src          # on air + switched Off: cut


def test_panel_routes_and_row_exist():
    srv = (ROOT / "scripts" / "crissa-panel-server.py").read_text()
    assert '"/v1/casual-clips"' in srv and "def casual_clips_post" in srv
    html = (ROOT / "display" / "crissa-panel.html").read_text()
    assert 'id="casualRow"' in html and "Relaxed clips" in html and "On: they play, only in Secure" in html
    assert CC.HOVER in html
    assert (ROOT / "display" / "crissa-panel-casual.js").exists()
