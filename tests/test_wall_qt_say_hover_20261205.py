"""(cc) + (dd), 12-05, his words: "i would like for her text box to only appear on mouse over wall. Future trap of her is
agent changes. 'Type to Agent'? Expansion pack may swap team members in gateway as well" / "i speak of the text in the
agent text box bottom left". The box follows the pointer over the Wall (no icon), is held while it is in use, never
covers one of the glass's controls, and names the agent on the Wall ("Type to Agent" with no name)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

import wall_qt_say as w  # noqa: E402


def test_the_box_follows_the_pointer_and_there_is_no_icon():
    assert w.hover_on({}) is True and w.always_on({}) is False
    assert w.box_shown(0, False, "", 0, 0, 100.0, False, False, hover=True) is True
    assert w.box_shown(0, False, "", 0, 0, 100.0, False, False, hover=False) is False
    assert w.box_shown(0, True, "", 0, 0, 100.0, False, False, hover=False) is True       # it has the keyboard
    assert w.box_shown(0, False, "half a line", 0, 0, 100.0, False, False, hover=False) is True
    assert w.box_shown(0, False, "", 0, 200.0, 100.0, False, False, hover=False) is True  # a reply on show
    assert w.box_shown(0, False, "", 0, 0, 100.0, True, False, hover=False) is True       # Go to text
    assert w.icon_shown(True, False, hover=True) is False
    assert w.icon_shown(True, False, hover=False) is True                                 # HOVER=0: the old icon
    assert w.hover_on({"HOUSE_WALL_QT_SAY_HOVER": "0"}) is False


def test_the_box_is_lifted_off_any_control_it_would_cover():
    cam = (40, 900, 200, 960)
    assert w.clear_of((30, 940, 600, 30), [cam]) == (30, 900 - 6 - 30, 600, 30)
    assert w.clear_of((30, 400, 600, 30), [cam]) == (30, 400, 600, 30)
    two = [cam, (300, 860, 340, 896)]
    x, y, ww, h = w.clear_of((30, 940, 600, 30), two)
    assert not any(x < b[2] and b[0] < x + ww and y < b[3] and b[1] < y + h for b in two)
    assert w.clear_of((30, 20, 600, 30), [(0, 0, 900, 60)], top=0)[1] == 0               # never off the top


def test_the_lift_names_its_control_and_has_a_switch():
    why = []
    assert w.clear_of((30, 940, 600, 30), {"camera": (40, 900, 200, 960), "cam_u": (900, 0, 950, 50)}, why=why)[1] == 864
    assert why == ["camera"]
    assert w.clear_on({}) is False and w.clear_on({"HOUSE_WALL_QT_SAY_CLEAR": "1"}) is True   # lift off by default
    assert w.CLEAR_PICTURE == ("camera",)                  # never "ft" or a log band (95 12-05, his 3440x1440)


def test_the_words_name_the_agent_on_the_wall(monkeypatch):
    import crissa_home
    monkeypatch.setattr(crissa_home, "her_name", lambda paths=None: "Bash")
    assert w.label() == "Type to Bash" and w.words_of(404, {}) == "Typing to Bash is off here."
    monkeypatch.setattr(crissa_home, "her_name", lambda paths=None: "")
    assert w.label() == "Type to Agent"
    monkeypatch.setattr(crissa_home, "her_name", lambda paths=None: (_ for _ in ()).throw(RuntimeError("x")))
    assert w.label() == "Type to Agent"


def test_no_her_in_a_string_a_person_sees():
    for s in (w.PLACEHOLDER, w.ICON_TIP, w.TEXT_KEY_TIP):
        assert " her" not in (" " + s.lower()) and "crissa" not in s.lower(), s
    src = open(w.__file__).read()
    for bad in ('= "Type to her', '("Type to her', "Her last answer", '"Typing to her'):
        assert bad not in src, bad


def test_a_real_bar_shows_on_the_pointer_names_the_agent_and_rereads_it(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    sys.path.insert(0, os.path.dirname(__file__))
    import test_wall_qt_say_bar_20261205 as sb
    import crissa_home
    name = {"v": "Crissa"}
    monkeypatch.setattr(crissa_home, "her_name", lambda paths=None: name["v"])
    t = sb._harness()
    t._app()
    sb._Net(monkeypatch)
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        h.host.ui.state = "home"
        sb._keys(h, False)                           # no pointer over the Wall: nothing
        h.host.sync()
        bar = h.host.say
        assert bar is not None and not bar.w.isVisible() and not bar.icon.isVisible()
        sb._keys(h, True)                            # the pointer over the Wall: the box, no icon
        h.host.sync()
        assert bar.w.isVisible() and not bar.icon.isVisible()
        assert bar.edit.placeholderText() == "Type to Crissa"
        name["v"] = "Bash"                           # a pack swaps the agent behind the gateway
        h.host.sync()
        assert bar.edit.placeholderText() == "Type to Bash"
        h.host.ui.state = "face"
        h.host.sync()
        assert not bar.w.isVisible()


def test_the_box_yields_to_a_key_under_it_only_while_the_pointer_is_in_it():
    box = (30, 940, 600, 30)
    keys = {"camera": (40, 900, 200, 960), "cam_u": (900, 0, 950, 50)}
    assert w.yields_to(box, keys, (100, 950)) == "camera"          # pointer on the camera tile under the box
    assert w.yields_to(box, keys, (100, 905)) == "camera"          # on the tile, above the box: still that tile
    assert w.yields_to(box, keys, (400, 950)) == ""                # on the box, no key there
    assert w.yields_to(box, keys, (920, 20)) == ""                 # a key the box does not cover
    assert w.yield_on({}) is True and w.yield_on({"HOUSE_WALL_QT_SAY_YIELD": "0"}) is False


def test_the_yield_is_only_for_a_box_up_by_the_pointer_rule():
    src = open(w.__file__).read()
    assert "held = box_shown(" in src and "if not held and yield_on():" in src


def test_the_box_never_yields_to_an_area_only_to_a_small_key():
    hits = {"camera": (8, 876, 315, 1048), "cam_u": (264, 979, 285, 992), "oracle_hover": (8, 559, 315, 866)}
    keys = w.key_boxes(hits)
    assert sorted(keys) == ["cam_u"]
    box = (8, 953, 420, 47)
    assert w.yields_to(box, keys, (100, 975)) == ""            # on the box's field over the tile: the box stays
    assert w.yields_to(box, keys, (270, 985)) == "cam_u"       # on the key under it: the box yields
