"""A14 step 4: the interrupt level check. Numbers from 12-10: the agent's p90 -22.8 dB and his p90 -18.7 dB at the raw
microphone = a 4 dB margin = too loud (6 dB lower needed); +10 dB = ok. Advice only: nothing here touches a volume."""
from __future__ import annotations

import json

import numpy as np

from crissa_ear import interrupt_margin as im


def test_todays_numbers_are_too_loud_by_six():
    v = im.verdict(-22.8, -18.7)
    assert v["verdict"] == "too_loud" and v["margin_db"] == 4.1 and v["lower_by_db"] == 6
    assert "too loud" in v["plain"] and "6 dB" in v["plain"]


def test_ten_db_is_ok_and_nine_is_not():
    assert im.verdict(-30.0, -20.0)["verdict"] == "ok"
    v = im.verdict(-29.0, -20.0)
    assert v["verdict"] == "too_loud" and v["lower_by_db"] == 1


def test_not_measured_is_unknown():
    assert im.verdict(None, -20.0)["verdict"] == "unknown" and im.verdict(-20.0, None)["lower_by_db"] == 0


def test_level_of_a_wav_is_the_p90_of_loud_enough_frames():
    sr = 16000
    quiet, loud = np.zeros(sr * 3, "float64"), np.full(sr * 3, 0.1)
    assert im.level_of_wav(quiet, sr) is None
    assert abs(im.level_of_wav(np.concatenate([quiet, loud]), sr) - (-20.0)) < 0.3


def test_the_record_and_health_field(tmp_path):
    im.note_agent(-23.0, "bench", tmp_path)
    im.note_person(-19.0, "ear", tmp_path)
    im.note_person(-19.0, "ear", tmp_path)
    st = im.status(tmp_path)
    assert st["verdict"] == "too_loud" and st["agent_db"] == -23.0 and st["person_db"] == -19.0 and st["margin_db"] == 4.0
    assert json.loads((tmp_path / "run" / "interrupt-margin.json").read_text())["person_src"] == "ear"


def test_status_with_no_record_is_unknown(tmp_path):
    assert im.status(tmp_path)["verdict"] == "unknown"


def test_the_ear_meter_reads_only_off_air_speech(tmp_path):
    m = im.PersonMeter()
    for _ in range(8):
        m.frame(-20.0, True, True, tmp_path)           # agent on the air: no reading of the person
    m.frame(-90.0, False, True, tmp_path)
    assert im.status(tmp_path)["person_db"] is None
    for _ in range(8):
        m.frame(-20.0, True, False, tmp_path)
    m.frame(-90.0, False, False, tmp_path)
    assert im.status(tmp_path)["person_db"] == -20.0
    for _ in range(3):                                  # too short a stretch is no reading
        m.frame(-5.0, True, False, tmp_path)
    m.frame(-90.0, False, False, tmp_path)
    assert im.status(tmp_path)["person_db"] == -20.0


def test_kill_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_MARGIN", "0")
    im.note_agent(-23.0, "x", tmp_path)
    assert not (tmp_path / "run").exists() and im.status(tmp_path) == {"on": False}


def test_health_shows_the_field():
    from crissa_ear import server
    st = server._interrupt_margin()
    assert "verdict" in st


def test_the_ear_loop_feeds_the_meter(monkeypatch, tmp_path):
    from crissa_ear import ear_loop
    assert isinstance(ear_loop._margin_meter, im.PersonMeter)


def test_the_module_ships():
    import json as _j
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    assert "modules/ear/crissa_ear/interrupt_margin.py" in (root / "config" / "crissa-packages.json").read_text()
