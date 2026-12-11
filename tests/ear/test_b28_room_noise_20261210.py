"""Build 28 (lander 3, item 2): the ROOM-NOISE half of the interrupt level check. The ear reads the room's level from frames
with no speech while the agent is silent (after a settle gap), keeps it in run/interrupt-margin.json and /health says in
plain words whether the room is too loud for interrupts. Today's figures: quiet room -47 dB, speech -14 to -20 dB. Advice only."""
from __future__ import annotations

import json

from crissa_ear import interrupt_margin as im


def _feed(m, n, db, speech=False, air=False, home=None):
    for _ in range(n):
        m.frame(db, speech, air, home)


def test_todays_quiet_room_is_ok():
    v = im.room_verdict(-47.0, -17.0)
    assert v["room_verdict"] == "ok" and v["snr_db"] == 30.0


def test_a_room_at_the_vad_floor_is_too_loud_even_without_a_person():
    v = im.room_verdict(-41.0)
    assert v["room_verdict"] == "too_loud" and "too loud for interrupts" in v["room_plain"]


def test_a_voice_barely_over_the_room_is_too_loud():
    v = im.room_verdict(-45.0, -27.0)             # 18 dB: below the 20 needed, room still under the floor
    assert v["room_verdict"] == "too_loud" and v["snr_db"] == 18.0 and "18 dB" in v["room_plain"]
    assert im.room_verdict(-45.0, -24.0)["room_verdict"] == "ok"       # 21 dB


def test_unknown_until_measured():
    assert im.room_verdict(None, -17.0)["room_verdict"] == "unknown"


def test_threshold_setting(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ROOM_SNR_DB", "30")
    assert im.room_verdict(-47.0, -20.0)["room_verdict"] == "too_loud"


def test_meter_reads_the_room_after_a_settle_gap(tmp_path):
    m = im.PersonMeter()
    _feed(m, 10, -30.0, speech=True, home=tmp_path)         # a voice: not the room
    _feed(m, im.SETTLE_FRAMES, -30.0, home=tmp_path)        # its tail: skipped
    _feed(m, im.ROOM_FRAMES - 1, -47.0, home=tmp_path)
    assert "room_db" not in json.loads((tmp_path / "run" / "interrupt-margin.json").read_text())
    _feed(m, 1, -47.0, home=tmp_path)
    d = json.loads((tmp_path / "run" / "interrupt-margin.json").read_text())
    assert d["room_db"] == -47.0 and d["person_db"] == -30.0


def test_agent_voice_and_speech_and_digital_silence_are_not_the_room(tmp_path):
    m = im.PersonMeter()
    _feed(m, 5, -20.0, air=True, home=tmp_path)
    _feed(m, im.SETTLE_FRAMES + 30, -20.0, air=True, home=tmp_path)
    _feed(m, 40, -120.0, home=tmp_path)
    assert not (tmp_path / "run" / "interrupt-margin.json").exists()
    _feed(m, im.ROOM_FRAMES, -47.0, home=tmp_path)
    _feed(m, 3, -47.0, speech=True, home=tmp_path)           # speech restarts the count
    assert m.quiet == []


def test_status_carries_both_verdicts(tmp_path):
    im.note_agent(-30.0, home=tmp_path)
    im.note_person(-18.0, home=tmp_path)
    im.note_room(-47.0, home=tmp_path)
    s = im.status(tmp_path)
    assert s["verdict"] == "ok" and s["room_verdict"] == "ok" and s["room_db"] == -47.0


def test_kill_switch(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_EAR_MARGIN", "0")
    m = im.PersonMeter()
    _feed(m, 100, -47.0, home=tmp_path)
    assert im.status(tmp_path) == {"on": False}
