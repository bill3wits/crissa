"""Fault (x), 12-05 (his words: "hide/show folders not working"): the Qt glass's Folders row only wrote the pref; the Tk
Wall's _ding was what moved the desktop icons. The Qt glass now does the same: the house cycles the desktop-icons
extension so its icons map after the glass and lowers the glass for a while; Hidden disables it; a pack never touches
the person's extensions."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

import wall_qt_menu as m  # noqa: E402

HOUSE = "ding-house@house-rails"


def test_shown_cycles_an_active_house_copy_and_puts_stock_down_first():
    assert m.ding_plan(True, HOUSE, "State: ACTIVE", "State: INACTIVE") == [
        ["disable", m.DING_STOCK], ["disable", HOUSE], ["sleep", 0.6], ["enable", HOUSE]]


def test_shown_from_off_just_enables():
    assert m.ding_plan(True, HOUSE, "State: INACTIVE", "") == [["disable", m.DING_STOCK], ["enable", HOUSE]]


def test_hidden_disables():
    assert m.ding_plan(False, HOUSE, "State: ACTIVE", "") == [["disable", HOUSE]]


def test_an_unknown_house_copy_falls_back_to_stock_and_cycles_it_when_active():
    assert m.ding_plan(True, "x@y", "", "") == [["enable", m.DING_STOCK]]
    assert m.ding_plan(True, m.DING_STOCK, "", "State: ACTIVE") == [
        ["disable", m.DING_STOCK], ["sleep", 0.6], ["enable", m.DING_STOCK]]


def test_ding_apply_runs_the_plan_and_never_raises():
    calls = []

    class R:
        def __init__(self, out=""):
            self.stdout = out

    def run(argv):
        calls.append(argv)
        return R("State: ACTIVE") if argv[1] == "info" else R()
    os.environ["HOUSE_WALL_DING_UUID"] = HOUSE
    try:
        m.ding_apply(False, lambda *a: None, run=run)
    finally:
        os.environ.pop("HOUSE_WALL_DING_UUID", None)
    assert calls[-1] == ["gnome-extensions", "disable", HOUSE]
    assert m.ding_apply(True, lambda *a: None, run=lambda a: (_ for _ in ()).throw(OSError())) == []


def test_the_switch_and_the_wiring():
    assert m.folders_on({}) and not m.folders_on({"HOUSE_WALL_QT_FOLDERS": "0"})
    src = open(m.__file__, encoding="utf-8").read()
    assert "folders_apply(self.win, bool(out.get(\"folders\")), self.log)" in src
    assert "QTimer.singleShot(3000, lambda: folders_apply(win, True, log))" in src
