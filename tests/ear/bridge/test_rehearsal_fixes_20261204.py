"""Build 25 item 24: the demo rehearsal's findings, each behind its own switch (code default off, kill 0).
Model-free: no port, no unit, no speech."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import crissa_bridge.ear_bridge as eb
from crissa_bridge import rehearsal_fixes as rf
from crissa_ear import drop_log


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    for n in (rf.LEAD_IN_ENV, rf.SAVE_ENV, rf.SERVING_ENV, drop_log.ON_ENV, "EAR_BRIDGE_SERVING_NAMES"):
        monkeypatch.delenv(n, raising=False)


# ---- (a) the drop log ------------------------------------------------------------------------------------------------

def test_drop_log_off_by_default_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(drop_log, "HOME", tmp_path)
    drop_log.note("self_echo", 1.2)
    assert not (tmp_path / "logs" / "ear-drops.jsonl").exists()


def test_drop_log_one_line_per_drop_with_why(tmp_path, monkeypatch):
    monkeypatch.setattr(drop_log, "HOME", tmp_path)
    monkeypatch.setenv(drop_log.ON_ENV, "1")
    drop_log.note("self_echo", 0.884, text="go on", rule="said_it_herself")
    drop_log.note("decode_queue_full")
    rows = [json.loads(x) for x in (tmp_path / "logs" / "ear-drops.jsonl").read_text().splitlines()]
    assert [r["why"] for r in rows] == ["self_echo", "decode_queue_full"]
    assert rows[0]["dur_s"] == 0.88 and rows[0]["rule"] == "said_it_herself" and "ts" in rows[0]
    monkeypatch.setenv(drop_log.ON_ENV, "0")
    drop_log.note("x")
    assert len((tmp_path / "logs" / "ear-drops.jsonl").read_text().splitlines()) == 2


def test_every_drop_site_calls_the_log():
    root = Path(__file__).resolve().parents[3] / "modules" / "ear" / "crissa_ear"
    srv = (root / "server.py").read_text()
    for why in ("phone_floor", "tts_echo_veto_predecode", "asr_silent", "self_echo"):
        assert '_drop_log.note("%s"' % why in srv
    assert "_drop_log.note(why" in (root / "ear_loop.py").read_text()   # no_audio, mic_off, decode_queue_full


# ---- (b) a reply after a scripted lead-in ----------------------------------------------------------------------------

LEAD = "Checking the Harbor Street lease for you."
REPLY = "I found it in the lease file you gave me. The notice period is sixty days."


def test_lead_in_off_changes_nothing(monkeypatch):
    assert rf.rest_after_lead_in(REPLY, LEAD, LEAD, "") == ""


def test_scripted_lead_in_then_unrelated_reply_is_spoken_whole(monkeypatch):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    assert rf.rest_after_lead_in(REPLY, LEAD, LEAD, "") == REPLY


def test_a_found_rest_is_kept_and_a_model_clause_is_never_replayed(monkeypatch):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    assert rf.rest_after_lead_in(REPLY, LEAD, LEAD, "the rest") == "the rest"
    # the clause on the air came from her model's own words (no scripted lead-in): never the whole reply again
    assert rf.rest_after_lead_in("Sure. Done.", "Sure.", "", "") == ""
    assert rf.rest_after_lead_in("Sure. Done.", "Sure.", LEAD, "") == ""


def test_call_site_uses_it_and_records_the_scripted_clause():
    src = Path(eb.__file__).read_text()
    assert 'rm["intro_clause"] = line' in src
    assert "rehearsal_fixes.rest_after_lead_in(" in src


# ---- (c) "I've noted" without a remember call ------------------------------------------------------------------------

def test_save_claim_off_by_default():
    t = "Got it, I've noted that the demo is on Friday."
    assert rf.check_save_claim(t, []) == (t, False)


def test_unbacked_claim_is_not_spoken_as_done(monkeypatch):
    monkeypatch.setenv(rf.SAVE_ENV, "1")
    out, ch = rf.check_save_claim("Got it, I've noted that the demo is on Friday.", [])
    assert ch and "noted" not in out and out == rf.SAVE_NOTE
    out, ch = rf.check_save_claim("Sure. I'll remember that. The demo is Friday.", ["recall"])
    assert ch and "remember that" not in out and "The demo is Friday." in out and out.endswith(rf.SAVE_NOTE)


def test_backed_claim_stands(monkeypatch):
    monkeypatch.setenv(rf.SAVE_ENV, "1")
    t = "Got it, I've noted that the demo is on Friday."
    assert rf.check_save_claim(t, ["remember"]) == (t, False)
    assert rf.check_save_claim(t, ["recall", "add_document"]) == (t, False)


def test_denials_and_plain_text_untouched(monkeypatch):
    monkeypatch.setenv(rf.SAVE_ENV, "1")
    for t in ("I haven't noted anything yet.", "The notes are in the folder.", "It is noted for the record by the court."):
        assert rf.check_save_claim(t, []) == (t, False), t


def test_first_clause_with_a_claim_waits(monkeypatch):
    src = Path(eb.__file__).read_text()
    assert "rehearsal_fixes.has_save_claim(clause)" in src and "rehearsal_fixes.check_save_claim(content" in src
    assert 'extend(str(c.get("name") or "") for c in ran)' in src


# ---- (d) the serving name --------------------------------------------------------------------------------------------

GW = {"model": "ops", "url": "http://127.0.0.1:8000/v1"}


def test_serving_name_leaks_today_and_not_with_the_switch(monkeypatch):
    assert '"ops"' in eb.model_line(GW)
    monkeypatch.setenv(rf.SERVING_ENV, "1")
    monkeypatch.setenv(rf.CLARITY_ENV, "0")          # build 29 part J: the clarity line is its own switch (tests/test_her_model_name_20261212.py)
    line = eb.model_line(GW)
    assert '"ops"' not in line and "serving label" in line


def test_a_real_model_name_is_untouched(monkeypatch):
    monkeypatch.setenv(rf.SERVING_ENV, "1")
    line = eb.model_line({"model": "grok-4.20-0309-non-reasoning", "url": "https://api.x.ai/v1"})
    assert "Grok 4.20" in line
    assert "Qwen3.8-27B" in eb.model_line({"model": "Qwen3.8-27B", "url": "http://127.0.0.1:8000/v1"})


def test_extra_serving_names_by_env(monkeypatch):
    monkeypatch.setenv(rf.SERVING_ENV, "1")
    monkeypatch.setenv("EAR_BRIDGE_SERVING_NAMES", "house-brain")
    assert rf.is_serving_name("house-brain") and rf.is_serving_name("OPS")
    assert not rf.is_serving_name("Qwen3.8-27B")
