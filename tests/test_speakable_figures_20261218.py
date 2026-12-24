"""12-18 demo rehearsal, cause E: the spoken-text cleaner dropped operators and percent signs, so a figure lost its meaning:
'65% loan at 6.25%' was said '65 loan at 6.25', 'a 75% cut' 'a 75 cut', '$6.235 million' 'six dollars and twenty-three cents 5 million',
'573,000 / 461,049 = 1.243x' '573,000 461,049 1.243x'. The reply texts below are from the acceptance runs (accept-d0-6, accept-law-1,
accept-d1-6, fillroad-new4-1)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import speakable as sp  # noqa: E402


def spoken(t: str) -> str:
    return sp.for_speech(t)


def test_percent_signs_are_said():
    s = spoken("Pacific Palms, 24 units, $9.6 million, 65% loan at 6.25%.")
    assert "65 percent loan at 6.25 percent" in s, s
    assert "nine point six million dollars" in s


def test_a_75_percent_cut():
    s = spoken("The draft caps liability at three months, $54,000, a 75% cut from what they offered.")
    assert "a 75 percent cut" in s, s


def test_a_figure_with_three_decimals_before_million_is_not_split():
    s = spoken("the loan shrinks to about $6.235 million instead of $6.24 million, which clears 1.20x on today's numbers.")
    assert "six point two three five million dollars" in s and "six point two four million dollars" in s, s
    assert "cents" not in s


def test_money_with_cents_and_scale_is_as_before():
    assert spoken("It costs $12.50.") == "It costs twelve dollars and fifty cents."
    assert spoken("$1,284.50 a month") == "one thousand two hundred eighty-four dollars and fifty cents a month"
    assert spoken("a $9.6 million deal") == "a nine point six million dollars deal"


def test_equals_and_divide_between_figures_are_said():
    s = spoken("DSCR is 573,000 / 461,049 = 1.243x, which clears.")
    assert "573,000 divided by 461,049 equals one point two four three times" in s, s


def test_times_and_plus_between_figures_are_said():
    s = spoken("12 × 18,000 = 216,000 and 54,000 + 162,000 is 216,000.")
    assert "12 times 18,000 equals 216,000" in s and "54,000 plus 162,000" in s, s


def test_a_slash_in_a_word_pair_and_a_fraction_is_left_alone():
    s = spoken("The rent and/or the fees, 1/2 of them, 24/7.")
    assert "divided by" not in s, s


def test_a_label_colon_before_a_new_sentence_is_a_full_stop():
    s = spoken("**Debt service:** The term sheet is a $6,240,000 loan at 6.25% fixed.")
    assert s.startswith("Debt service. The term sheet"), s
    assert "6.25 percent fixed" in s


def test_a_label_colon_before_a_name_stays_a_comma():
    assert spoken("Board: Mary is on it.") == "Board, Mary is on it."


def test_the_screen_keeps_the_percent_sign():
    d = sp.for_display("65% loan at 6.25%, $9.6 million.")
    assert "65% loan at 6.25%" in d and "$9.6 million" in d, d
