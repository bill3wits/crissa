"""The open vowels reach the sheet (the User 2026-11-12: "the word labels are terrible ... we made each word for its phoneme"): house_name()
looked unknown names up upper-cased and "Aa".upper() is the ARPAbet "AA", folded to AH, so no schedule carried Aa. Under the class fold the
class passes through and the ARPAbet spellings take the speller's own table. Kill HOUSE_MOUTH_OPEN_VOWELS=0."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


def _mt(monkeypatch, on):
    if on:
        monkeypatch.delenv("HOUSE_MOUTH_OPEN_VOWELS", raising=False)
    else:
        monkeypatch.setenv("HOUSE_MOUTH_OPEN_VOWELS", "0")
    import mouth_timing
    return mouth_timing


def test_the_open_vowel_classes_pass_through(monkeypatch):
    mt = _mt(monkeypatch, True)
    if not mt._V3:
        return
    assert mt.house_name("Aa") == "Aa" and mt.house_name("Ah") == "Ah"
    assert mt.house_name("AE") == "Aa" and mt.house_name("AW") == "Aa" and mt.house_name("AA") == "Ah"
    assert mt.house_name("AH") == "AH" and mt.house_name("REST") == mt.HOUSE_ALIASES["REST"] and mt.house_name("SZ") == "S/Z"


def test_the_speller_and_the_clock_agree_on_the_open_vowels(monkeypatch):
    mt = _mt(monkeypatch, True)
    import mouth_viseme
    if not mt._V3:
        return
    for ph in ("AE", "AW", "AA"):
        assert mt.house_name(ph) == mouth_viseme.PHONE_TO_CLASS[ph]


def test_off_is_the_ah_fold_as_before(monkeypatch):
    mt = _mt(monkeypatch, False)
    assert mt.house_name("Aa") == "AH" and mt.house_name("AE") == "AH" and mt.house_name("AA") == "AH" and mt.house_name("Ah") == "Ah"
