"""A13 (build 28), part (a): a print of the agent's own voice records the voice the agent REALLY speaks with, and goes
stale when that changes (a mode change: the drawn head names Pocket in agent.json while the tier record still says
Turbo). Old prints without the field keep the old rule (the tier); CRISSA_HER_PRINTS_ENGINE=0 is the kill switch."""
from __future__ import annotations

import json

from crissa_ear import her_prints as hp


def _home(tmp_path, tier="turbo", engine=None):
    (tmp_path / "voice-tier.json").write_text(json.dumps({"tier": tier, "announcer": "pocket"}))
    if engine is not None:
        (tmp_path / "agent.json").write_text(json.dumps({"tts": {"engine": engine}}))
    return tmp_path


def test_context_names_the_engine_the_agent_speaks_with(tmp_path):
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "pocket"), speaker="spk")
    assert ctx["engine"] == "pocket" and ctx["tier"] == "turbo"


def test_context_engine_falls_back_to_the_tier(tmp_path):
    ctx = hp.context_now(home=_home(tmp_path, "turbo"), speaker="spk")
    assert ctx["engine"] == "turbo"


def test_a_mode_change_makes_a_print_with_an_engine_stale(tmp_path):
    rec = {"person_id": "crissa_her_tts", "context": {"tier": "turbo", "engine": "turbo", "speaker": "spk"}}
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "pocket"), speaker="spk")
    assert "turbo -> pocket" in hp.stale_why(rec, ctx)


def test_the_engine_decides_when_the_print_records_it(tmp_path):
    # the tier record changed but the agent still speaks the same engine: the voice did not change
    rec = {"person_id": "crissa_her_tts", "context": {"tier": "turbo", "engine": "pocket", "speaker": "spk"}}
    ctx = hp.context_now(home=_home(tmp_path, "pocket", "pocket"), speaker="spk")
    assert hp.stale_why(rec, ctx) == ""


def test_old_print_without_the_field_keeps_the_old_rule(tmp_path):
    rec = {"person_id": "crissa_her_tts", "context": {"tier": "turbo", "speaker": "spk"}}
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "pocket"), speaker="spk")
    assert hp.stale_why(rec, ctx) == ""
    ctx2 = hp.context_now(home=_home(tmp_path, "pocket", "pocket"), speaker="spk")
    assert "turbo -> pocket" in hp.stale_why(rec, ctx2)


def test_old_print_label_names_the_engine_it_was_made_with(tmp_path):
    rec = {"person_id": "crissa_her_tts", "label": "setup_mouths 20261109-040725 #1 (crissa, pocket): And I'm here.",
           "context": {"tier": "turbo", "speaker": "spk"}}
    assert hp.made_engine(rec) == "pocket"
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "pocket"), speaker="spk")
    assert hp.stale_why(rec, ctx) == ""
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "turbo"), speaker="spk")
    assert "pocket -> turbo" in hp.stale_why(rec, ctx)


def test_the_announcer_follows_its_own_voice_not_the_engine(tmp_path):
    rec = {"person_id": "announcer", "context": {"tier": "turbo", "announcer": "pocket", "engine": "turbo", "speaker": "spk"}}
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "pocket"), speaker="spk")
    assert hp.stale_why(rec, ctx) == ""


def test_kill_switch_is_the_old_rule(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_HER_PRINTS_ENGINE", "0")
    rec = {"person_id": "crissa_her_tts", "context": {"tier": "turbo", "engine": "turbo", "speaker": "spk"}}
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "pocket"), speaker="spk")
    assert hp.stale_why(rec, ctx) == ""


def test_crew_voices_follow_the_engine_too(tmp_path):
    rec = {"person_id": "crew_tts", "context": {"tier": "turbo", "engine": "turbo", "speaker": "spk"}}
    ctx = hp.context_now(home=_home(tmp_path, "turbo", "pocket"), speaker="spk")
    assert "turbo -> pocket" in hp.stale_why(rec, ctx)
