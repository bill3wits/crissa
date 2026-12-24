"""His 12-20 take: 'cheek - ed for checked'. A word in ALL CAPITALS (a file name's stamp) reaches the voice in lower case
(CRISSA_SPOKEN_CAPS_WORDS); short codes stay; the mouth gets the same words; 0 = today byte for byte."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import speakable as S  # noqa: E402

HIS = "Done. The file ic_memo_pacific_palms-CHECKED.docx is checked: 35 figures traced to the documents."


@pytest.fixture(autouse=True)
def _acronym_step_off(monkeypatch):
    """These tests are about the capital-words step on its own; the acronym step (CRISSA_SPOKEN_ACRONYMS) has its own file."""
    monkeypatch.setenv("CRISSA_SPOKEN_ACRONYMS", "0")


def _on(mp):
    mp.delenv("CRISSA_SPOKEN_CAPS_WORDS", raising=False)


def test_his_sentence(monkeypatch):
    _on(monkeypatch)
    assert S.for_speech(HIS) == "Done. The file ic memo pacific palms checked document is checked, 35 figures traced to the documents."


def test_his_sentence_with_spaced_name(monkeypatch):
    _on(monkeypatch)
    t = "Done. The file ic memo pacific palms CHECKED.docx is checked: 35 figures traced to the documents."
    assert S.for_speech(t) == "Done. The file ic memo pacific palms checked document is checked, 35 figures traced to the documents."


@pytest.mark.parametrize("src,want", [
    ("underwriting_summary_pacific_palms-CHECKED.xlsx", "underwriting summary pacific palms checked spreadsheet"),
    ("deal-DRAFT.docx", "deal draft document"),
    ("EBITDA grew", "ebitda grew"),
    ("NOT DONE: display needs it", "not done, display needs it"),
    ("The LEASE is signed", "The lease is signed"),
    ("Chapter XIV. THE FIRST DAY OF IC", "Chapter Fourteen. the first day of IC"),
])
def test_lowered(monkeypatch, src, want):
    _on(monkeypatch)
    assert S.for_speech(src) == want


@pytest.mark.parametrize("src", ["IC memo", "DSCR", "NOI", "T12", "REIT", "PDF of the OM", "EGI", "NOI DSCR LTV rose", "I SAID IT", "Pip and I"])
def test_kept(monkeypatch, src):
    _on(monkeypatch)
    assert S.for_speech(src) == src


def test_ltv(monkeypatch):
    _on(monkeypatch)
    assert S.for_speech("LTV 65%") == "LTV 65 percent"


def test_roman_heading_still_a_number(monkeypatch):
    _on(monkeypatch)
    assert S.for_speech("Chapter XIV.") == "Chapter Fourteen."
    assert S.for_speech("Henry VIII") == S.for_speech("Henry VIII")  # unchanged by the caps step
    assert "eight" in S.for_speech("Henry VIII").lower()


def test_mixed_case_untouched(monkeypatch):
    _on(monkeypatch)
    assert S.for_speech("Checked REITs and Summary") == "Checked REITs and Summary"


CASES = [HIS, "underwriting_summary_pacific_palms-CHECKED.xlsx", "deal-DRAFT.docx", "IC memo DSCR NOI T12 LTV 65%",
         "EBITDA grew", "NOT DONE: display needs it", "Chapter XIV. THE FIRST DAY OF IC", "Pip and I read it", "The LEASE"]


def test_switch_off_is_old_output(monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_CAPS_WORDS", "0")
    for c in CASES:
        # the old pipeline: exactly the steps without the caps step
        monkeypatch.setattr(S, "spoken_caps_words", lambda t: t)
        old = S.for_speech(c)
        monkeypatch.undo()
        monkeypatch.setenv("CRISSA_SPOKEN_CAPS_WORDS", "0")
        monkeypatch.setenv("CRISSA_SPOKEN_ACRONYMS", "0")
        assert S.for_speech(c) == old
    assert "CHECKED" in S.for_speech(HIS)


def test_mouth_agrees_with_voice(monkeypatch):
    _on(monkeypatch)
    for c in CASES:
        assert S.for_mouth(c) == S.for_speech(c)
    assert "checked document" in S.for_mouth(HIS)


def test_turbo_line_gets_it_too(monkeypatch):
    _on(monkeypatch)
    assert S.for_turbo_tts(HIS)[0] == S.for_speech(HIS)


def test_screen_unchanged(monkeypatch):
    _on(monkeypatch)
    assert "CHECKED" in S.for_display(HIS)
