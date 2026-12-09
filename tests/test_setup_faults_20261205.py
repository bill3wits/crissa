"""Setup faults found on his install 12-05 (his first hands on 25: 'where is ... the zip code'). Fault (a): the room
card finished by itself 1.2 s after both marks were set although the place question was unanswered, and the one-page
Setup never drew the place box at all. Nothing here touches the network or the real state home."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_home  # noqa: E402
import crissa_init as zi  # noqa: E402

PAGE = (ROOT / "display" / "crissa-init.html").read_text()


class IO:
    run_id, sid = "r1", "room"

    def __init__(self, state="marks"):
        self.m = {"state": state, "marks": {"speakers": 0, "door": 6}, "order": ["speakers", "door"], "now": "",
                  "changed": ["speakers", "door"], "one_line": True, "kind": "fixed"}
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
    monkeypatch.delenv("CRISSA_ROOM_WAITS_FOR_PLACE", raising=False)
    monkeypatch.setattr(zi, "SYNC", True)
    done = []
    monkeypatch.setattr(zi, "_room_done", lambda io, m: (done.append(dict(m)), io.put(state="saved"), io.done()))
    monkeypatch.setattr(zi, "weather_lookup", lambda place, fetch=None: (True, "Partly cloudy +61F"))
    return done


def test_both_marks_set_with_the_place_unanswered_does_not_close_the_card(home):
    io = IO()
    zi._room_one_done(io, "r1")
    assert home == [] and io.m["state"] == "marks" and not io.finished


def test_saving_the_place_after_both_marks_finishes_the_card(home):
    io = IO()
    zi._room_one_done(io, "r1")
    assert zi.room_act(io, "place", {"place": "Exampleton"})["ok"]
    assert len(home) == 1 and io.finished


def test_skipping_the_place_after_both_marks_finishes_the_card(home):
    io = IO()
    zi._room_one_done(io, "r1")
    assert zi.room_act(io, "place_skip")["ok"]
    assert len(home) == 1 and io.finished


def test_place_first_then_marks_closes_as_before(home):
    zi.weather_save("Exampleton")
    io = IO()
    zi._room_one_done(io, "r1")
    assert len(home) == 1


def test_the_kill_switch_gives_back_the_old_close(home, monkeypatch):
    monkeypatch.setenv("CRISSA_ROOM_WAITS_FOR_PLACE", "0")
    io = IO()
    zi._room_one_done(io, "r1")
    assert len(home) == 1


def test_the_place_can_be_answered_on_the_door_aim_screen(home):
    io = IO(state="aim")
    r = zi.room_act(io, "place", {"place": "Exampleton"})
    assert r["ok"] and zi.weather_saved() == "Exampleton" and io.m["state"] == "aim"


def test_the_one_page_draws_the_place_box_whatever_the_room_state():
    # the one page has a home for it beside the clock, filled from r.weather, not inside a state === "marks" branch
    assert 'id: "op-weather"' in PAGE
    i = PAGE.index("// THE PLACE ON THE ONE PAGE")
    block = PAGE[i:i + 900]
    assert 'snap.step_id === "room"' in block and "r.state" not in block.split("\n")[1]
    assert "weatherBox(" in block


def test_the_room_plate_draws_the_place_box_on_every_room_screen():
    i = PAGE.index("function roomPlate(")
    body = PAGE[i:PAGE.index("function camRefresh(")]
    assert body.count("weatherBox(") >= 3          # marks, aim, wave


# ---- (h) a re-run ends on his click (12-05, his run from the panel: only=[room, hours], a saved place, marks set) ----

def _rerun(place=True):
    zi._write_json(zi.marker_path(), {"schema": zi.MARKER_SCHEMA, "done": True, "at": 1, "version": "1.0.25"})
    if place:
        zi.weather_save("Exampleton")


def test_a_rerun_with_a_saved_place_and_both_marks_set_waits_and_draws_the_place(home):
    _rerun()
    io = IO()
    zi._room_one_done(io, "r1")
    assert home == [] and io.m["state"] == "marks" and not io.finished      # his run: it closed itself here
    wx = zi.weather_view(io.get())
    assert wx["on"] and wx["state"] == "saved" and wx["place"] == "Exampleton"
    v = zi.room_view(dict(io.get(), now=""))
    assert ("save", "Done") in [tuple(k) for k in v["keys"]] and ("skip", "Skip") in [tuple(k) for k in v["keys"]]
    assert "Done when it looks right." in v["hint"]
    assert zi.room_act(io, "place", {"place": "Otherton"})["ok"]            # a new place: kept, the card still waits
    assert home == [] and not io.finished
    zi.room_act(io, "save")
    assert len(home) == 1 and io.finished                                    # his Done ends it


def test_first_boot_keeps_its_rule(home):
    zi.weather_save("Exampleton")                                            # no init.json: a first boot
    io = IO()
    zi._room_one_done(io, "r1")
    assert len(home) == 1
    v = zi.room_view(dict(io.get(), state="marks", now=""))
    assert ("save", "Save") in [tuple(k) for k in v["keys"]]
    assert "Save when it looks right." in v["hint"]


def test_the_rerun_kill_gives_back_the_close(home, monkeypatch):
    _rerun()
    monkeypatch.setenv("CRISSA_ROOM_RERUN_WAITS", "0")
    io = IO()
    zi._room_one_done(io, "r1")
    assert len(home) == 1


# ---- (i) Edit offers the User (12-05: "Makes no sense I had to Add me to edit me") -----------------------------------

def test_the_edit_list_names_the_user_first(home, monkeypatch):
    import crissa_menu as zm
    monkeypatch.setattr(zm, "ids_flow_on", lambda env=None: True)
    monkeypatch.setattr(zi, "visitor_on", lambda env=None: True)
    zi._write_json(zi.user_path(), {"name": "Sam", "person_id": "sam", "role": "user"})
    monkeypatch.setattr(zi, "list_visitors", lambda: [{"person_id": "ann", "display": "Ann", "access": "guest"}])
    gv = zm.guests_view({})
    assert gv["user"] == {"person_id": "sam", "display": "Sam", "label": "Sam (you)"}
    assert [r["person_id"] for r in gv["list"]] == ["ann"]                   # the guests stay the guests
    monkeypatch.setenv("CRISSA_EDIT_LISTS_USER", "0")
    assert "user" not in zm.guests_view({})
