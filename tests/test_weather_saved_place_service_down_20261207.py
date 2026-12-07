"""12-07, his test of 26: the weather service answered 500 and her answer ended 'If you tell me your town' although his town
(the postcode from Setup) is saved. With a place saved and the glance failed, her note says the weather service is not
answering and to try again later, and does not ask for the town. With no place saved nothing changes."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import ear_bridge as EB  # noqa: E402

DOWN = {"weather": {"ok": False, "text": "", "mark": "weather service answered 500"}}


def test_a_saved_place_and_a_failed_glance_say_the_service_is_not_answering(tmp_path):
    (tmp_path / "weather.json").write_text(json.dumps({"location": "28078", "by": "setup"}))
    note = EB.weather_note("what's the weather", fetch=lambda u, t: DOWN, home=tmp_path)
    assert "not answering" in note and "try again later" in note
    assert "town" in note and "Do not ask" in note                    # told not to ask for the town
    assert "28078" not in note                                         # the place itself is not put in her words


def test_no_saved_place_keeps_todays_note(tmp_path):
    note = EB.weather_note("what's the weather", fetch=lambda u, t: DOWN, home=tmp_path)
    assert "could not be read just now" in note and "not answering" not in note


def test_the_off_switch_keeps_todays_note(tmp_path, monkeypatch):
    (tmp_path / "weather.json").write_text(json.dumps({"location": "28078"}))
    monkeypatch.setenv("EAR_BRIDGE_WEATHER_SAVED_DOWN", "0")
    note = EB.weather_note("what's the weather", fetch=lambda u, t: DOWN, home=tmp_path)
    assert "could not be read just now" in note


def test_a_user_turn_may_look_it_up_a_guest_turn_may_not(tmp_path):
    (tmp_path / "weather.json").write_text(json.dumps({"location": "28078"}))
    user = EB.weather_note("what's the weather", fetch=lambda u, t: DOWN, home=tmp_path)
    guest = EB.weather_note("what's the weather", fetch=lambda u, t: DOWN, home=tmp_path, guest=True)
    assert "web_search" in user and "web_read" in user and "web_search" not in guest and "not answering" in guest
