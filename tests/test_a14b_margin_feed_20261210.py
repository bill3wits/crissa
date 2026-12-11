"""A14 part 2, step 4 (build 28): the interrupt margin check is FED. Part 1 left /health interrupt_margin.verdict
"unknown" because nothing wrote the agent's level at the RAW microphone. The recording routine Setup and
`scripts/crissa-voice-prints.py record` both use already plays the agent's lines and records the raw microphone
(mouth_prints._level_note sees every take): it now also writes the take's level to <home>/run/interrupt-margin.json
(lib/crissa_level.note_interrupt_agent), where the ear's margin check reads it. Advice only; no new microphone stream,
no change to a volume. Kill: CRISSA_EAR_MARGIN=0 (or CRISSA_LEVEL_MATCH=0). Synthetic tones only."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
import crissa_level as ZL  # noqa: E402
from crissa_ear import interrupt_margin as IM  # noqa: E402
from test_level_match_20261026 import _tone_wav  # noqa: E402


@pytest.fixture
def pack(monkeypatch, tmp_path):
    monkeypatch.delenv("CRISSA_LEVEL_MATCH", raising=False)
    monkeypatch.delenv("CRISSA_EAR_MARGIN", raising=False)
    import crissa_home
    monkeypatch.setattr(crissa_home, "is_house", lambda *a, **k: False)
    return tmp_path


def test_a_take_level_is_the_90th_percentile_of_its_frames(pack):
    w = _tone_wav(pack / "t.wav", -24.0, 2.0)
    db = ZL.agent_level_db(ZL.frame_dbs(w))
    assert db == pytest.approx(-24.0, abs=1.0)


def test_the_feed_gives_the_margin_check_its_agent_side(pack):
    ZL.note_interrupt_agent(pack, -24.0, "voice-prints")
    IM.note_person(-18.7, "ear", home=pack)
    st = IM.status(pack)
    assert st["verdict"] == "too_loud" and st["agent_db"] == -24.0 and st["agent_src"] == "voice-prints"
    assert st["margin_db"] == 5.3 and st["lower_by_db"] == 5
    ZL.note_interrupt_agent(pack, -34.0, "voice-prints")
    ZL.note_interrupt_agent(pack, -34.0, "voice-prints")
    IM.note_person(-18.7, "ear", home=pack)
    assert IM.status(pack)["verdict"] == "ok"                   # the median of the recent readings


def test_the_file_is_the_one_the_ear_writes_and_reads(pack):
    ZL.note_interrupt_agent(pack, -30.0, "x")
    IM.note_person(-20.0, "ear", home=pack)
    d = json.loads((pack / "run" / "interrupt-margin.json").read_text())
    assert d["agent_db"] == -30.0 and d["person_db"] == -20.0 and d["agent_recent"] == [-30.0]


def test_the_kill_switch_writes_nothing(pack, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_MARGIN", "0")
    ZL.note_interrupt_agent(pack, -24.0, "x")
    assert not (pack / "run" / "interrupt-margin.json").exists()


def _mp():
    sys.path.insert(0, str(ROOT / "modules" / "id"))
    from crissa_id.house_enroll import mouth_prints
    return mouth_prints


def test_the_recording_routine_feeds_the_agent_voice_only(pack, monkeypatch):
    mp = _mp()
    monkeypatch.setattr(mp.cues, "_state_home", lambda: str(pack))
    w = _tone_wav(pack / "t.wav", -24.0, 2.0)
    mp.LEVEL_WINDOWS.clear()
    mp._level_note(w, "announcer")
    assert not (pack / "run" / "interrupt-margin.json").exists()      # not the agent's own voice
    mp._level_note(w, "crissa")
    d = json.loads((pack / "run" / "interrupt-margin.json").read_text())
    assert d["agent_db"] == pytest.approx(-24.0, abs=1.0) and d["agent_src"] == "setup"
    mp.LEVEL_WINDOWS.clear()


def test_the_two_twin_copies_stay_equal():
    a = (ROOT / "modules/id/crissa_id/house_enroll/mouth_prints.py").read_bytes()
    b = (ROOT / "modules/presence/crissa_presence/enroll_panel/mouth_prints.py").read_bytes()
    assert a == b
