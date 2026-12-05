"""The weather's place is asked with the room (the User 2026-12-04: 'need to add to init. manual fixes cannot work
systemically. put it with room setup.'). Nothing here touches the network or the real state home."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_home  # noqa: E402
import crissa_init as zi  # noqa: E402


class IO:
    run_id, sid = "r1", "room"

    def __init__(self):
        self.m = {"state": "marks", "marks": {"speakers": 0, "door": 6}, "order": ["speakers", "door"], "now": "door"}
        self.finished = False

    def get(self):
        return dict(self.m)

    def put(self, **kw):
        self.m.update(kw)

    def done(self):
        self.finished = True


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setitem(zi._CFG, "home", str(tmp_path))
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    monkeypatch.delenv("CRISSA_SETUP_WEATHER", raising=False)
    return tmp_path


def _fetch(ok):
    return lambda place: "Partly cloudy +61°F" if ok else "Unknown location; please try ~1,2"


def test_a_found_place_writes_the_fetchers_file(home, monkeypatch):
    monkeypatch.setattr(zi, "weather_lookup", lambda p, fetch=None: (True, "Partly cloudy 61°F"))
    io = IO()
    r = zi.room_act(io, "place", {"place": "  Exampleton   NC "})
    assert r["ok"] and r["place"] == "Exampleton NC"
    import json
    d = json.loads((home / "weather.json").read_text())
    assert d["location"] == "Exampleton NC" and d["by"] == "setup"
    assert io.m["state"] == "marks" and not io.finished           # the clock is untouched
    assert zi.room_view(io.m)["weather"]["state"] == "saved"


def test_the_lookup_reads_wttr_and_refuses_what_it_cannot_find():
    assert zi.weather_lookup("Exampleton", fetch=_fetch(True)) == (True, "Partly cloudy 61°F")
    ok, why = zi.weather_lookup("Zzzz", fetch=_fetch(False))
    assert not ok and "could not find" in why
    ok, why = zi.weather_lookup("x" * 200, fetch=_fetch(True))
    assert not ok and "town or a postcode" in why

    def boom(p):
        raise OSError("offline")
    ok, why = zi.weather_lookup("Exampleton", fetch=boom)
    assert not ok and "did not answer" in why


def test_a_failed_place_says_so_and_saves_nothing(home, monkeypatch):
    monkeypatch.setattr(zi, "weather_lookup", lambda p, fetch=None: (False, "I could not find \"Q\"."))
    io = IO()
    r = zi.room_act(io, "place", {"place": "Q"})
    assert r["ok"] is False and "could not find" in r["error"]
    assert not (home / "weather.json").exists()
    v = zi.room_view(io.m)["weather"]
    assert v["state"] == "ask" and "could not find" in v["error"]


def test_skip_leaves_today_and_the_room_goes_on(home):
    io = IO()
    assert zi.room_act(io, "place_skip")["ok"]
    assert io.m["state"] == "marks" and zi.weather_saved() == ""
    assert zi.weather_wanted() is False                          # asked once: a later Setup does not ask again


def test_the_switch_kills_it(home, monkeypatch):
    monkeypatch.setenv("CRISSA_SETUP_WEATHER", "0")
    assert zi.room_view(IO().m)["weather"] == {"on": False}
    assert zi.room_act(IO(), "place", {"place": "X"})["ok"] is False
    assert zi.weather_wanted() is False


def test_a_saved_place_is_not_asked_again_but_the_menu_redo_can_change_it(home):
    assert zi.weather_wanted() is True
    zi.weather_save("Exampleton")
    assert zi.weather_wanted() is False
    v = zi.room_view(IO().m)["weather"]
    assert v["state"] == "saved" and v["place"] == "Exampleton"


def test_the_page_and_the_plate_carry_it():
    page = (ROOT / "display" / "crissa-init.html").read_text()
    assert 'verb: "place"' in page and 'verb: "place_skip"' in page and "rm-weather-in" in page
    assert '"door_unreachable", "weather"' in (ROOT / "lib" / "crissa_init.py").read_text()


@pytest.mark.parametrize("mod", ["house_wall_ascii_render", "house_wall_render"])
def test_the_vitals_row_says_where_to_set_it(mod):
    src = (ROOT / "lib" / (mod + ".py")).read_text()
    assert 'WEATHER_UNSET_WORDS = "set your town in Setup"' in src
    assert '"no location" in str(wx.get("mark")' in src and "fill=INK2" in src
    home = (ROOT / "display" / "voiceonly-home.html").read_text()
    assert "set your town in Setup" in home


def test_the_unset_row_has_its_kill(monkeypatch):
    import house_wall_ascii_render as r
    assert r.weather_unset_on() is True
    monkeypatch.setenv("HOUSE_WALL_WEATHER_UNSET", "0")
    assert r.weather_unset_on() is False
