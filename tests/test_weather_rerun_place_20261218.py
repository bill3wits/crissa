"""b30 12-18: a weather turn re-run after a hold keeps its note; a saved town is named; no town = ask."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import ear_bridge as EB  # noqa: E402

OK = lambda u, t: {"weather": {"ok": True, "text": "Clear 54F"}}  # noqa: E731
NO_LOC = lambda u, t: {"weather": {"ok": False, "mark": "no location"}}  # noqa: E731
DOWN = lambda u, t: {}  # noqa: E731


def _saved(tmp_path, town="Springfield"):
    (tmp_path / "weather.json").write_text(json.dumps({"location": town, "by": "spoken"}))
    return tmp_path


def test_saved_town_is_named(tmp_path):
    n = EB.weather_note("what's the weather", fetch=OK, home=_saved(tmp_path))
    assert "Their town is Springfield." in n and "Never pick a town yourself" in n
    d = EB.weather_note("what's the weather", fetch=DOWN, home=_saved(tmp_path))
    assert "Their town is Springfield." in d


def test_no_saved_town_asks(tmp_path):
    n = EB.weather_note("what's the weather", fetch=NO_LOC, guess=lambda: "", home=tmp_path)
    assert "ask for their town" in n and "Their town is" not in n


def _fresh(text):
    EB._NOTE_ASK.update(text=text, at=time.time())


def test_rerun_after_a_hold_keeps_the_weather_note(tmp_path, monkeypatch):
    monkeypatch.setattr(EB, "HOME", _saved(tmp_path))
    monkeypatch.setattr(EB, "_get", OK)
    _fresh("tell me the weather today")
    first = EB.weather_note("tell me the weather today")
    again = EB.rerun_ask_notes()
    assert again == first and "Springfield" in again and "Clear 54F" in again


def test_rerun_keeps_the_read_aloud_note(tmp_path, monkeypatch):
    monkeypatch.setattr(EB, "HOME", tmp_path)
    _fresh("read me Walden aloud")
    assert EB.read_aloud_ask("read me Walden aloud")
    assert EB.READ_ASK_NOTE in EB.rerun_ask_notes()
    assert EB.rerun_ask_notes(read_note_present=True) == ""


def test_rerun_stale_or_off(tmp_path, monkeypatch):
    monkeypatch.setattr(EB, "HOME", _saved(tmp_path))
    monkeypatch.setattr(EB, "_get", OK)
    _fresh("weather?")
    assert EB.rerun_ask_notes(now=time.time() + 500) == ""
    monkeypatch.setattr(EB, "TURN_NOTES_RERUN_ON", False)
    assert EB.rerun_ask_notes() == ""
    assert "Their town is" not in EB.weather_note("weather?")


def test_turn_path_carries_it():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert "turn_note += rerun_ask_notes(bool(read_note))" in src
    assert "CRISSA_TURN_NOTES_ON_RERUN" in src
