"""Fault (w), 12-05 (his words: "text box that only popped up when I clicked take to text. It was just there"): the
type-to-her box stays up whenever the Wall is home; Face only and the other black modes still hide it."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

import wall_qt_say as w  # noqa: E402


def test_the_box_is_up_at_home_with_nothing_typed_when_the_switch_is_on():
    # (cc) 12-05, his words "i would like for her text box to only appear on mouse over wall": off by default now
    assert w.always_on({}) is False and w.always_on({"HOUSE_WALL_QT_SAY_ALWAYS": "1"}) is True
    assert w.box_shown(0, False, "", 0, 0, 100.0, False, True) is True


def test_the_switch_off_is_the_old_pop_rule():
    assert w.always_on({"HOUSE_WALL_QT_SAY_ALWAYS": "0"}) is False
    assert w.box_shown(0, False, "", 0, 0, 100.0, False, False) is False


def test_away_from_home_it_still_hides():
    assert w.bar_here("face", {}) is False and w.bar_here("home", {}) is True


def test_sync_passes_the_switch():
    src = open(w.__file__).read()
    assert "self.reply_until, now, self.text_mode, always_on(), hov and showing)" in src


def test_a_real_bar_is_up_at_home_with_no_press_and_gone_in_face_only(tmp_path, monkeypatch):
    """The real widget on the stand-in glass, offscreen: at home with nothing pressed the box shows (no icon); in Face
    only both hide; back home it shows again."""
    import pytest
    pytest.importorskip("PySide6")
    sys.path.insert(0, os.path.dirname(__file__))
    import test_wall_qt_say_bar_20261205 as sb
    t = sb._harness()
    t._app()
    sb._Net(monkeypatch)
    import wall_qt_say as say
    monkeypatch.setattr(say, "always_on", lambda env=None: True)   # the switch on (the Harness clears HOUSE_WALL_QT_*)
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        sb._keys(h, False)                         # no pointer move: the old rule showed nothing at all here
        h.host.ui.state = "home"
        h.host.sync()
        bar = h.host.say
        assert bar is not None and bar.w.isVisible() and not bar.icon.isVisible()
        h.host.ui.state = "face"
        h.host.sync()
        assert not bar.w.isVisible() and not bar.icon.isVisible()
        h.host.ui.state = "home"
        h.host.sync()
        assert bar.w.isVisible()
