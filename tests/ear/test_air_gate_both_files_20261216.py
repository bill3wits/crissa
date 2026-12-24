"""b30 EAR AIR GATE (12-16 16:06, the Gemini seat's read, the foreman's check): on his Wall house-tts-gate.json was last
written 10:31 (a drill outside the bridge) while tts-gate.json held every live line (the bridge seeds HOUSE_TTS_GATE with
it and the voice it starts inherits that). ear_loop.her_air_now and veto_first read only house-tts-gate.json, so she was
never on the air to the ear: the echo learner stayed at 0 lines, the interrupt margin had no level for her, and the
on-air hangover / cap / open guard / her-line veto were blind. Now both read every gate file (air_gate). No microphone,
model, network or sound; the gate files are tmp files."""
from __future__ import annotations

import json
import time

import pytest

from crissa_ear import air_gate, ear_loop, self_echo
from crissa_ear import veto_first as vf


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(air_gate, "HOME", tmp_path)
    monkeypatch.setattr(self_echo, "HOME", tmp_path)
    monkeypatch.setenv("HOUSE_TTS_GATE", str(tmp_path / "tts-gate.json"))     # the bridge's seed, as on his Wall
    for k in ("CRISSA_EAR_AIR_GATE_BOTH", "CRISSA_SPEAK_GATE", "CRISSA_EAR_VETO_HER"):
        monkeypatch.delenv(k, raising=False)
    ear_loop._AIR.update(t=0.0, on=False)
    yield tmp_path
    ear_loop._AIR.update(t=0.0, on=False)


def _write(p, **g):
    base = {"schema": "house_tts_gate/v1", "who": "crissa", "deaf_until": 0.0, "notice": ""}
    base.update(g)
    p.write_text(json.dumps(base) + "\n")


def _his_wall_16_06(home, now):
    """house-tts-gate.json as it stood: a drill's reading, closed 5.5 h ago; tts-gate.json: her live line on the air."""
    _write(home / "house-tts-gate.json", speaking=False, last_reply="At the top of the street stood the old customs house.",
           updated_ts=now - 19_800, air_at=now - 19_800, air_until=now - 19_762, air_firm=True)
    _write(home / "tts-gate.json", speaking=True, last_reply="Chapter one. My father's family name being Pirrip.",
           updated_ts=now - 2.0, air_at=now - 2.0, air_until=None, air_firm=True)


def _air(now):
    ear_loop._AIR.update(t=0.0, on=False)
    return ear_loop.her_air_now(now)


def test_a_stale_house_gate_and_a_live_bridge_gate_read_on_the_air(home):
    now = time.time()
    _his_wall_16_06(home, now)
    assert air_gate.air_now(now) is True
    assert _air(now) is True
    assert vf.her_on_air(3.0, now) is True


def test_the_kill_switch_is_the_single_file_as_before(home, monkeypatch):
    now = time.time()
    _his_wall_16_06(home, now)
    monkeypatch.setenv("CRISSA_EAR_AIR_GATE_BOTH", "0")
    assert air_gate.paths() == [home / "house-tts-gate.json"]
    assert _air(now) is False
    assert vf.her_on_air(3.0, now) is False


def test_house_speaks_own_file_alone_still_reads(home):
    """A drill or a tester (no HOUSE_TTS_GATE in its process) writes house-tts-gate.json: still her air."""
    now = time.time()
    _write(home / "house-tts-gate.json", speaking=True, updated_ts=now - 1.0, air_at=now - 1.0, air_until=now + 5.0)
    assert _air(now) is True


def test_both_files_closed_is_off_the_air(home):
    now = time.time()
    _write(home / "house-tts-gate.json", speaking=False, updated_ts=now - 600, air_at=now - 600, air_until=now - 590)
    _write(home / "tts-gate.json", speaking=False, last_reply="Talk soon.", updated_ts=now - 30.0)
    assert _air(now) is False
    assert vf.her_on_air(3.0, now) is False


def test_the_tail_and_the_lead(home):
    now = time.time()
    _write(home / "tts-gate.json", speaking=False, updated_ts=now - 5.0, air_at=now - 5.0, air_until=now - 0.4)
    assert _air(now) is True                                      # 0.6 s after her last sound
    _write(home / "tts-gate.json", speaking=False, updated_ts=now - 5.0, air_at=now - 5.0, air_until=now - 1.0)
    assert _air(now) is False
    _write(home / "tts-gate.json", speaking=True, updated_ts=now, air_at=now + 0.2, air_until=None)
    assert _air(now) is True                                      # 0.3 s before her first sound
    _write(home / "tts-gate.json", speaking=True, updated_ts=now, air_at=now + 2.0, air_until=None)
    assert _air(now) is False                                     # a predicted start, still synthesising


def test_a_stuck_speaking_gate_is_not_her_air(home):
    """Reading one more file must not let a gate left saying speaking (no end, no write for the stuck time) hold her on."""
    now = time.time()
    _write(home / "tts-gate.json", speaking=True, updated_ts=now - 3600, air_at=now - 3600, air_until=None)
    assert _air(now) is False


def test_the_bridges_closing_write_is_her_tail_for_the_veto(home):
    """The bridge closes her line in tts-gate.json with no air window (speaking false, updated now): an utterance that
    overlaps the slack after it is hers to the veto, as house-speak's own closing write always was."""
    now = time.time()
    _write(home / "house-tts-gate.json", speaking=False, updated_ts=now - 19_800, air_at=now - 19_800, air_until=now - 19_762)
    _write(home / "tts-gate.json", speaking=False, last_reply="Talk soon.", updated_ts=now - 1.0)
    assert vf.her_on_air(4.0, now) is True


def test_a_pinned_speak_gate_is_read_alone(home, monkeypatch):
    now = time.time()
    _his_wall_16_06(home, now)
    monkeypatch.setenv("CRISSA_SPEAK_GATE", str(home / "house-tts-gate.json"))
    assert vf.her_on_air(3.0, now) is False


def test_the_paths_are_self_echos(home):
    assert air_gate.paths() == list(dict.fromkeys(self_echo.gate_paths()))
    assert set(air_gate.paths()) == {home / "tts-gate.json", home / "house-tts-gate.json"}
