"""HOUSE_TURN_OWN_ONLY (item 6b, house-rails-opus 2026-11-15 night): a named turn library's bin wears only its own tiles; a class with none takes the take's
own rest-open, never another take's (three-quarter) tile. Unset = today."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import mouth_playlist as M  # noqa: E402

PL = {"clip": "prof-1", "index": {
    "profile/0/AH": "visemes/phoneme-map/tiles/prof-1_f0010_profile_0_fc1.png",
    "profile/0/TH": "visemes/phoneme-map/tiles/turn-45l-1_f0076_profile_0_fc1.png",
    "profile/0/rest-open": "visemes/phoneme-map/tiles/prof-1_f0020_profile_0_fc1.png"}}


def test_unset_is_today(monkeypatch):
    monkeypatch.delenv("HOUSE_TURN_OWN_ONLY", raising=False)
    assert M.turn_lookup(PL, "TH") == PL["index"]["profile/0/TH"]


def test_named_take_never_borrows(monkeypatch):
    monkeypatch.setenv("HOUSE_TURN_OWN_ONLY", "prof-1")
    assert M.turn_lookup(PL, "AH") == PL["index"]["profile/0/AH"]
    assert M.turn_lookup(PL, "TH") == PL["index"]["profile/0/rest-open"]


def test_other_take_untouched(monkeypatch):
    monkeypatch.setenv("HOUSE_TURN_OWN_ONLY", "someone-else")
    assert M.turn_lookup(PL, "TH") == PL["index"]["profile/0/TH"]
