"""(builder S for foreman ff, 2026-11-29) HER HOMOGRAPHS (HOUSE_SPEAK_HOMOGRAPHS; lib/speakable.apply_homographs; the table
config/speak-homographs.json). His ear: "she needs to pronounce read as 'reed' she doesnt know tenses by placement"; "live
need Liive ... face drawn 'liv' as i speak". The kit respells for the VOICE by the words around (both Pocket's and Turbo's
text go through for_speech / for_turbo_tts); off = the text as today. No voice runs here."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import speakable as S  # noqa: E402

CASES = [
    ("Shall I read it to you?", "Shall I reed it to you?"),
    ("Read Genesis to me.", "Reed Genesis to me."),
    ("I have read it twice.", "I have red it twice."),
    ("We've read that one.", "We've red that one."),
    ("It was read aloud.", "It was red aloud."),
    ("I read, you listen.", "I reed, you listen."),
    ("I read it yesterday.", "I reed it yesterday."),            # an adverb after it is out of reach (his rule)
    ("We are live on air now.", "We are lyve on air now."),
    ("Her face is drawn live as I speak.", "Her face is drawn lyve as I speak."),
    ("The live show starts at nine.", "The lyve show starts at nine."),
    ("Go live now.", "Go lyve now."),
    ("We're live.", "We're lyve."),
    ("I live in Denver.", "I live in Denver."),
    ("They live with friends.", "They live with friends."),
    ("You live on the coast.", "You live on the coast."),
]


@pytest.mark.parametrize("src,want", CASES)
def test_each_word_is_said_by_its_context(monkeypatch, src, want):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.for_speech(src) == want


def test_turbos_road_gets_the_same(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    t, _k, _u = S.for_turbo_tts("Shall I read it [laugh] live on air?")
    assert "reed" in t and "lyve" in t and "[laugh]" in t


def test_a_full_stop_ends_the_context(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.for_speech("I have. Read on.") == "I have. Reed on."


def test_the_table_is_a_config_file_more_words_need_no_code(monkeypatch, tmp_path):
    p = tmp_path / "h.json"
    p.write_text(json.dumps({"words": {"lead": {"default": None, "long": "leed", "long_before": ["the"]},
                                       "tear": {"default": "tair", "past": "teer", "past_after": ["a"]}}}))
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS_FILE", str(p))
    assert S.for_speech("I lead the way.") == "I leed the way."
    assert S.for_speech("A tear fell.") == "A teer fell."
    assert S.for_speech("Read it.") == "Read it."                  # not in this table: as written


def test_display_and_logs_keep_the_real_spelling(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.for_display("Shall I read it live?") == "Shall I read it live?"


def test_house_speak_hands_both_voices_the_respelling(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    _s = importlib.util.spec_from_file_location("hs_homographs", ROOT / "scripts" / "house-speak.py")
    hs = importlib.util.module_from_spec(_s)
    _s.loader.exec_module(hs)
    assert "reed" in hs.normalize_for_voice("Shall I read it?", keep_turbo_tags=False)     # Pocket's road
    assert "reed" in hs.normalize_for_voice("Shall I read it?", keep_turbo_tags=True)      # Turbo's road


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "0")
    for src, _ in CASES:
        assert S.for_speech(src) == src
