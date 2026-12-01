"""G16: her voice's route is NAMED, never a silent default (the User 2026-11-08 via 1c: "the kit must name the fallback it took, never silently
hear itself"). speak_sink returns what it always did; _route / note_route add the route and the words, in <state home>/speaker.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import audio_sink as A  # noqa: E402
import crissa_home  # noqa: E402

NOMMO = "alsa_output.usb-Actions_Razer_Nommo_V2.analog-stereo"
ECHO = "echocancel_sink"


@pytest.fixture
def pack(monkeypatch, tmp_path):
    monkeypatch.setattr(crissa_home, "HOME", tmp_path)
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    monkeypatch.setattr(A, "AEC_SINK", "")
    monkeypatch.setattr(A, "MIC_ARRAY_MARK", "")
    monkeypatch.setattr(A, "dongle_analog_sink", lambda sinks=None: None)
    monkeypatch.setattr(A, "pack_aec_sink", lambda sinks, wanted="", default=None: "")
    monkeypatch.delenv("VOICE_SINK", raising=False)
    monkeypatch.delenv("CRISSA_SPEAKER_RECORD", raising=False)

    def machine(sinks, default):
        monkeypatch.setattr(A, "_sink_names", lambda: list(sinks))
        monkeypatch.setattr(A, "_default_sink", lambda: default)
    return machine


def test_a_named_speaker_that_is_present_is_named(pack, monkeypatch):
    pack([ECHO, NOMMO], NOMMO)
    monkeypatch.setenv("VOICE_SINK", ECHO)
    assert A._route()[:2] == (ECHO, "named")
    assert A.speak_sink() == ECHO


def test_a_missing_named_speaker_is_a_named_fallback_not_a_quiet_default(pack, monkeypatch, tmp_path, capsys):
    pack(["house-tests"], "house-tests")                         # the Nommo is unplugged: the echo canceller's sink is gone with it
    monkeypatch.setenv("VOICE_SINK", ECHO)
    sink, route, why, wanted = A._route()
    assert (sink, route, wanted) == ("house-tests", "fallback", ECHO) and ECHO in why and "missing" in why and "unplugged" in why
    assert A.speak_sink() == "house-tests"                                                        # the return value is the old one
    rec = json.loads((tmp_path / "speaker.json").read_text())
    assert rec["route"] == "fallback" and rec["wanted"] == ECHO and ECHO in rec["why"]
    assert "[speaker] fallback" in capsys.readouterr().err


def test_a_sound_server_that_does_not_answer_is_blind_and_says_why(pack, monkeypatch):
    pack([], "")                                                 # pactl down / the 64-client cap: no sinks listed
    monkeypatch.setenv("VOICE_SINK", ECHO)
    sink, route, why, _ = A._route()
    assert route == "blind" and "did not answer" in why and "64-client" in why and sink == ECHO


def test_no_named_speaker_is_the_default_and_the_record_only_changes_when_the_route_does(pack, tmp_path, capsys):
    pack([NOMMO], NOMMO)
    assert A._route()[:2] == (NOMMO, "default")
    assert A.note_route(NOMMO, "default", "x", "") is True and A.note_route(NOMMO, "default", "x", "") is False   # unchanged: no rewrite
    assert A.note_route(NOMMO, "fallback", "y", "") is True


def test_the_house_and_the_kill_switch_write_nothing(pack, monkeypatch, tmp_path):
    pack([NOMMO], NOMMO)
    assert A.note_route(NOMMO, "default", "x", "", house=True) is False and not (tmp_path / "speaker.json").exists()
    monkeypatch.setenv("CRISSA_SPEAKER_RECORD", "0")
    assert A.note_route(NOMMO, "default", "x", "") is False and not (tmp_path / "speaker.json").exists()
