"""Build 28 (lander 4, item 2): Setup's Voice ID summary also says, from the ear's health, the voice prints' state and the interrupt
verdicts, in the words of the Control Panel's voice line (one wording function: crissa_panel_voice.summary_line).
Server data + page source only; no drive (the Setup drive stamp is owed)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_init as zi  # noqa: E402
import crissa_panel_voice as pv  # noqa: E402

HEALTH = {"her_prints": {"n": 8, "used": 8, "ask": False},
          "interrupt_margin": {"on": True, "verdict": "too_loud", "plain": "The agent is 6 dB too loud for interrupts.",
                               "room_verdict": "ok"}}


def test_the_setup_line_is_the_panels_wording():
    line = zi.ear_voice_line(HEALTH)
    assert line == pv.summary_line(HEALTH)
    assert "Voice prints hold (8 in use)." in line and "6 dB too loud" in line and "quiet enough" in line


def test_not_measured_and_no_ear():
    assert "not measured yet" in zi.ear_voice_line({"her_prints": {"n": 3, "used": 3}, "interrupt_margin": {}})
    assert pv.summary_line(None) == ""


def test_the_section_carries_the_line_only_when_voice_id_is_done(monkeypatch):
    monkeypatch.setattr(zi, "ear_voice_line", lambda health=None: "Voice prints hold (8 in use).")
    st = {"status": "running", "step_id": "face", "steps_done": ["connect", "machine", "voice_id"],
          "machine": {"name_taken": {"display": "Sam"}, "mic_heard": True}}
    assert zi.one_page_sections(st)["vid"]["ear"] == "Voice prints hold (8 in use)."
    st["steps_done"] = ["connect"]
    assert "ear" not in zi.one_page_sections(st)["vid"]


def test_kill_switch(monkeypatch):
    monkeypatch.setenv("CRISSA_SETUP_VOICE_LINE", "0")
    assert zi.ear_voice_line() == ""


def test_the_page_shows_it():
    assert "st.ear" in (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")
