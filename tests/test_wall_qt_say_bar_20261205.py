"""The say bar on the Qt glass (2026-12-05, his words: "could we add the textbar to her Wall to fade with mouse ... It should
not Hide with bar; it stays put ... If they mute her voice and need silence, they can type"). lib/wall_qt_say.py, hooked
at the end of wall_qt_menu.MenuHost.sync; switch HOUSE_WALL_QT_SAY_BAR (kill 0). Window cases on the offscreen platform
only, on the menu V2 harness; no post leaves: /v1/ask and /v1/agent are stubbed."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import wall_qt_say as say  # noqa: E402

REAL_READ_SYSTEM_PX = say.read_system_px        # kept before the autouse stub below


@pytest.fixture(autouse=True)
def _no_desktop_reads(monkeypatch):
    """No gsettings here: the system text size is a fixed stand-in unless a case sets its own."""
    monkeypatch.setattr(say, "read_system_px", lambda: 15)
    # these cases pin the icon / pop road; fault (w)'s always-up box is pinned in test_wall_qt_say_always_20261205.py
    monkeypatch.setattr(say, "always_on", lambda env=None: False)   # (the Harness clears HOUSE_WALL_QT_* envs)
    monkeypatch.setattr(say, "hover_on", lambda env=None: False)    # these cases are the icon's rule ((cc): its own file)
    say.TEXT.sys_px, say.TEXT.px = None, None
    yield
    say.TEXT.sys_px, say.TEXT.px = None, None


def test_the_switch_is_on_by_default_and_has_a_kill():
    assert say.on({}) is True and say.on({"HOUSE_WALL_QT_SAY_BAR": "0"}) is False


def test_it_sits_on_the_logs_left_edge_one_row_above_the_dock():
    # his words 07:0x: "row above it so no inerference but near to logs so it does not collide"
    x, y, w, h = say.place((0, 0, 1920, 1080), 64.0, 36)
    assert x == 64 and y + h == 1080 - say.BOTTOM_PX and w == say.WIDTH
    x, y, w, h = say.place((100, 50, 1920, 1080), 64.0, 36, bottom=120)
    assert x == 164 and y + h == 50 + 1080 - 120
    assert say.bottom_px({"HOUSE_WALL_QT_SAY_BOTTOM_PX": "96"}) == 96 and say.bottom_px({"HOUSE_WALL_QT_SAY_BOTTOM_PX": "x"}) == 80
    assert say.log_left(1920, 1080) > 0


def test_go_to_text_asks_without_voice_and_holds_the_box_up():
    assert say.ask_body("hi", False) == {"text": "hi", "by": "glass"}
    assert say.ask_body("hi", True) == {"text": "hi", "by": "glass", "speak": False}
    assert say.text_key_on({}) and not say.text_key_on({"HOUSE_WALL_QT_SAY_TEXT_KEY": "0"})


def test_typed_rows_reach_the_roll_and_the_roll_keeps_them_once():
    import house_wall_ascii_render as R
    say.TYPED.clear()
    t0 = 1000.0
    say.note_typed("find the March invoice", now=t0)
    say.note_typed("It is in Invoices.", her=True, now=t0 + 2)
    chat = say.with_typed([{"who": "someone", "text": "hello", "ts": t0 - 1}])
    assert [c["text"] for c in chat] == ["hello", "find the March invoice", "It is in Invoices."]
    roll = R.Roll(since=t0 - 10)
    roll.feed(chat, t0 + 3)
    roll.feed(say.with_typed([]), t0 + 4)        # every poll brings them again: drawn once
    got = [(ln["text"], ln["cls"]) for ln in roll.lines]
    assert ("find the March invoice", "user") in got and len(got) == 3
    assert any(t == "It is in Invoices." for t, _c in got)
    say.TYPED.clear()
    assert say.with_typed(None) is None


def test_icon_on_a_pointer_move_box_on_a_press_for_8_s_and_held_while_used():
    now = 100.0
    assert say.icon_shown(True, False) and not say.icon_shown(False, False) and not say.icon_shown(True, True)
    assert not say.box_shown(0, False, "", 0, 0, now)                       # a pointer move alone: icon only
    assert say.box_shown(now + say.POP_S, False, "", 0, 0, now)              # a press
    assert say.POP_S == 8.0 and not say.box_shown(now - 0.1, False, "", 0, 0, now)   # 8 s idle: hidden
    assert say.box_shown(0, True, "", 0, 0, now)                             # it has the keyboard
    assert say.box_shown(0, False, "half a ", 0, 0, now)                     # unsent text
    assert say.box_shown(0, False, "", now + 1, 0, now)                      # a refusal line
    assert say.box_shown(0, False, "", 0, now + 1, now)                      # her answer line
    assert say.box_shown(0, False, "", 0, 0, now, text_mode=True)            # Go to text: until pressed off
    assert not say.box_shown(0, False, "   ", now - 1, now - 1, now)


def test_the_answer_lines():
    assert say.words_of(200, {"ok": True}) == ""
    assert say.words_of(409, {"ok": False, "connect": "/connect"}) == "No agent connected."
    assert say.words_of(404, {}) == "Typing to %s is off here." % say.agent_name()
    assert say.words_of(0, None) == "The player did not answer."
    assert say.words_of(400, {"ok": False, "error": "empty"}) == "empty"
    assert say.read_time("one two") == 4.0 and say.read_time("w " * 300) == 20.0
    assert say.one_line("a\nb  c") == "a b c" and len(say.one_line("x" * 500)) == 140


def test_the_hook_is_one_call_at_the_end_of_the_menus_sync_and_uses_its_timer():
    src = (ROOT / "lib" / "wall_qt_menu.py").read_text(encoding="utf-8")
    seg = src[src.index("    def sync(self) -> None:"):src.index("    def _idle_check(self) -> None:")]
    assert seg.count("self._say_sync()") == 1 and "QTimer" not in seg
    s = (ROOT / "lib" / "wall_qt_say.py").read_text(encoding="utf-8")
    assert "QTimer" not in s                                           # no timer of its own
    assert "WindowStaysOnTopHint" not in s and "activateWindow()" in s  # never above his windows; Escape gives focus back
    assert '"by": "glass"' in s and '"/v1/ask"' in s


# ---- the real bar, on no screen ------------------------------------------------------------------------------------------

def _harness():
    pytest.importorskip("PySide6")
    import test_wall_qt_menu_v2_20261204 as t
    return t


class _Net:
    def __init__(self, monkeypatch, ask=(200, {"ok": True}), reply=None):
        self.sent = []
        self.reply = reply

        def req(url, body=None, timeout=8.0):
            if url.endswith("/v1/ask"):
                self.sent.append(body)
                return ask
            if url.endswith("/v1/agent"):
                if self.reply is None:
                    return 200, {"ok": True, "last": None}
                return 200, {"ok": True, "last": {"at": time.time(), "reply": self.reply}}
            return 0, None
        monkeypatch.setattr(say, "_req", req)


def _keys(h, up: bool) -> None:
    """The glass's fade rule as the stand-in glass reports it (the harness's own says always up)."""
    h.host.ui.showing = (lambda *a, **k: up)


def _wait(h, cond, secs=3.0):
    end = time.time() + secs
    while time.time() < end and not cond():
        h.pump(0.05)
        h.host.sync()
    return cond()


def test_a_pointer_move_shows_the_icon_a_press_pops_an_opaque_box_that_hides_after_8_s(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    _Net(monkeypatch)
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtTest import QTest
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)                              # a pointer move: the icons are up
        h.host.sync()
        bar = h.host.say
        assert bar is not None and bar.icon.isVisible() and not bar.w.isVisible()
        gi = bar.icon.geometry()
        wg = h.host.win.geometry()
        assert gi.bottom() + 1 == wg.y() + wg.height() - say.BOTTOM_PX      # one row above the dock
        _keys(h, False)
        h.host.sync()
        assert not bar.icon.isVisible()             # it fades with the other icons
        _keys(h, True)
        h.host.sync()
        QTest.mouseClick(bar.icon, Qt.MouseButton.LeftButton)
        h.pump(0.1)
        h.host.sync()
        assert bar.w.isVisible() and not bar.icon.isVisible() and bar.key.isVisible()
        assert bar.w.geometry().bottom() == gi.bottom()                     # the same place
        img = bar.w.grab().toImage()                # opaque: a pixel inside is the box's own colour
        px = QColor(img.pixel(3, img.height() // 2))
        assert px.name() == say.BOX_BG and px.alpha() == 255
        bar.edit.clearFocus()
        bar.popped_until = time.time() - 0.1        # 8 s later, nothing holding it
        h.host.sync()
        assert not bar.w.isVisible() and bar.icon.isVisible()


def test_enter_sends_by_glass_clears_and_a_refusal_is_one_line(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    net = _Net(monkeypatch, ask=(409, {"ok": False, "connect": "/connect"}))
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)
        h.host.sync()
        bar = h.host.say
        bar.pop()
        QTest.keyClicks(bar.edit, "find the March invoice")
        QTest.keyClick(bar.edit, Qt.Key.Key_Return)
        assert bar.edit.text() == ""
        assert _wait(h, lambda: net.sent and bar.edit.placeholderText() == "No agent connected." + say.UP_HINT)
        assert net.sent == [{"text": "find the March invoice", "by": "glass"}]
        bar.popped_until = 0
        bar.edit.clearFocus()
        h.host.sync()
        assert bar.w.isVisible()                    # the line holds it up for 4 s


def test_her_answer_shows_as_one_line_and_escape_clears(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    _Net(monkeypatch, reply="It is in the Invoices folder, dated the third.")
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)
        h.host.sync()
        bar = h.host.say
        bar.pop()
        QTest.keyClicks(bar.edit, "where is it")
        QTest.keyClick(bar.edit, Qt.Key.Key_Return)
        assert _wait(h, lambda: bar.reply.isVisible())
        assert bar.reply.text() == "It is in the Invoices folder, dated the third."
        QTest.keyClicks(bar.edit, "never mind")
        QTest.keyClick(bar.edit, Qt.Key.Key_Escape)
        assert bar.edit.text() == "" and not bar.edit.hasFocus()


def test_a_click_in_the_bar_closes_the_open_menu(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    _Net(monkeypatch)
    import wall_qt_menu_v2 as v2
    if not hasattr(v2, "outside_close_on"):
        pytest.skip("the menu's outside-close is on its own branch until build 26 folds it")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)
        h.host.sync()
        h.open()
        QTest.mouseClick(h.host.say.icon, Qt.MouseButton.LeftButton)
        h.pump()
        assert not h.host.open


def test_the_key_sends_without_voice_writes_the_log_and_stays_up(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    say.TYPED.clear()
    net = _Net(monkeypatch, ask=(200, {"ok": True, "reply": "Done, it is on your desk.", "error": None}))
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)
        h.host.sync()
        bar = h.host.say
        bar.pop()
        assert bar.key is not None and bar.key.toolTip() == say.TEXT_KEY_TIP
        QTest.mouseClick(bar.key, Qt.MouseButton.LeftButton)
        assert bar.text_mode and bar.key.isChecked()
        QTest.keyClicks(bar.edit, "put it on my desk")
        QTest.keyClick(bar.edit, Qt.Key.Key_Return)
        assert _wait(h, lambda: bar.reply.isVisible())
        assert net.sent == [{"text": "put it on my desk", "by": "glass", "speak": False}]
        assert [r["text"] for r in say.typed_rows()] == ["put it on my desk", "Done, it is on your desk."]
        _keys(h, False)
        bar.reply_until = 0
        bar.popped_until = 0                        # past the 8 s
        bar.edit.clearFocus()
        h.host.sync()
        assert bar.w.isVisible()                    # Go to text: stays until the key is pressed off
        QTest.mouseClick(bar.key, Qt.MouseButton.LeftButton)
        h.host.sync()
        assert not bar.text_mode and not bar.w.isVisible()
    say.TYPED.clear()


def test_off_no_bar(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json", env={"HOUSE_WALL_QT_SAY_BAR": "0"}) as h:
        _keys(h, True)
        h.host.sync()
        assert h.host.say is None


# ---- r3: Go to text folds the clock / vitals once, the system text size + its dial, the log's hold and fling ----------

@pytest.fixture
def text_off():
    say.text_leave()
    yield
    say.text_leave()
    say.LOG._live()
    say.LOG.box = None
    say.LOG.hist.clear()
    say.LOG._ids.clear()


def test_text_mode_folds_both_once_his_click_undoes_one_and_leaving_restores_without_writing(text_off, tmp_path):
    his = {"oracle_dot": False, "vitals_folded": False, "density": 1.0}
    f = tmp_path / "wall-prefs.json"
    f.write_text('{"oracle_dot": false}')
    before = f.read_bytes()
    assert say.text_prefs(his) is his                               # off: his own, untouched
    say.text_enter()
    on = say.text_prefs(his)
    assert on["oracle_dot"] is True and on["vitals_folded"] is True and on["density"] == 1.0
    assert his == {"oracle_dot": False, "vitals_folded": False, "density": 1.0}
    assert say.fold_click({"oracle_dot": False}) is True            # his click on the clock's dot: back, and it stays
    assert say.text_prefs(his)["oracle_dot"] is False and say.text_prefs(his)["vitals_folded"] is True
    assert say.text_prefs(his)["oracle_dot"] is False
    assert say.fold_click({"blur": True}) is False                  # anything else is the glass's own
    say.text_leave()
    assert say.text_prefs(his) is his and say.fold_click({"oracle_dot": True}) is False
    assert f.read_bytes() == before


def test_the_glass_routes_a_fold_click_to_the_session_before_any_save():
    src = (ROOT / "lib" / "wall_qt_glass.py").read_text(encoding="utf-8")
    run = src[src.index("    def run_click(self, st, name, pref=None):"):]
    assert run.index("_say_fold_click(") < run.index("prefs.save(merged)")
    assert "pref = _say_prefs(wall._prefs())" in src
    assert '"b1_release": lambda x, y: _say_log("release", x, y)' in src


def test_system_size_then_the_dial_kept_after_a_restart_and_off_is_the_room_size(text_off, tmp_path, monkeypatch):
    assert say.system_text_px(11, 1.0, 96) == 15 and say.system_text_px(11, 1.25, 96) == 18
    monkeypatch.setenv("HOUSE_WALL_QT_SAY_PREFS", str(tmp_path / "wall-say.json"))
    say.TEXT.sys_px, say.TEXT.px = 15, None
    assert say.log_px() is None                                     # the room size
    say.text_enter()
    assert say.log_px() == 15
    say.save_px(22)
    say.TEXT.px = say.load_px()                                     # what a restarted bar reads
    assert say.log_px() == 22
    say.text_leave()
    assert say.log_px() is None


def test_the_roll_draws_its_words_at_the_size_it_is_given():
    import house_wall_ascii_render as R
    g = R.Geom(1920, 1080)
    t0 = 1000.0
    hs = {}
    for px in (None, 15.0):
        roll = R.Roll(since=t0 - 10)
        roll.feed([{"who": "you", "text": "short", "ts": t0, "log_user": True}], t0)
        roll.draw(g, t0 + 1, {}, gradual=True, wrap_frac=0.25, said_px=px)
        ln, top, bottom, _a = roll.placed[0]
        hs[px] = bottom - top
    assert abs(hs[15.0] - R.font("mono", 15.0).size * 1.32) < 0.01
    assert abs(hs[None] - R.font("mono", g.u).size * 1.32) < 0.01


def _hold_with_lines(n=30, t0=1000.0):
    L = say.LogHold()
    L.box = (0, 0, 500, 1000)
    lines = [{"who": "you", "text": "line %d" % i, "at": t0 - (n - i) * 2.0, "ts": t0, "cls": "user"} for i in range(n)]
    L.keep(lines)
    return L, lines


def test_a_click_freezes_the_log_and_a_new_line_does_not_move_it():
    L, lines = _hold_with_lines()
    assert L.view(20.0) is None                                     # live
    assert L.press(10, 500, now=1000.0) and L.release(10, 500, now=1000.05)
    assert L.frozen
    v1 = L.view(20.0)
    L.keep([{"who": "her", "text": "new", "at": 1001.0, "ts": 1001.0}])
    v2 = L.view(20.0)
    assert v1[1] == v2[1] and [x["text"] for x in v1[0]] == [x["text"] for x in v2[0]]
    assert not L.press(900, 500, now=1002.0)                        # outside the log: the glass's own


def test_a_fling_up_then_down_comes_back_to_the_same_line_and_a_second_click_or_20_s_is_live():
    L, _ = _hold_with_lines()
    L.press(10, 500, now=1000.0)
    L.release(10, 500, now=1000.05)
    L.view(20.0)                                                    # sets how far back the history reaches
    L.press(10, 500, now=1001.0)
    L.drag(10, 600, now=1001.1)                                     # down: older lines come into view
    assert L.offset == 100.0
    L.drag(10, 500, now=1001.2)                                     # and back up
    assert L.offset == 0.0
    L.release(10, 500, now=1001.25)
    L.press(10, 500, now=1002.0)
    L.drag(10, 700, now=1002.1)
    L.release(10, 700, now=1002.12)                                 # let go moving: it flings on
    o = L.offset
    L.tick(1002.2, 0.1)
    assert L.offset > o and L.v < 2000.0
    assert L.wheel(10, 500, True, now=1003.0) and L.offset == min(L.max_px, L.offset)
    L.press(10, 500, now=1004.0)
    L.release(10, 500, now=1004.05)                                 # a second click: live
    assert not L.frozen and L.view(20.0) is None
    L.press(10, 500, now=1005.0)
    L.release(10, 500, now=1005.05)
    L.tick(1005.05 + say.IDLE_S + 0.1, 0.1)                         # IDLE_S untouched: live
    assert not L.frozen
    assert say.log_hold_on({}) and not say.log_hold_on({"HOUSE_WALL_QT_LOG_HOLD": "0"})


def test_the_hold_times_out_at_15_s_his_word():
    # his words 12-05 13:27: "give logs a timeout on freeze of 15secs. If frozen it rolls again after no action for 15s"
    assert say.IDLE_S == 15.0


def test_a_stuck_press_with_no_release_is_let_go_at_15_s():
    # (ll) 12-05: the old idle release asked `drag_y is None`, so a press whose release went to another window
    # (a popup's grab, the pointer let go off the glass) kept the log frozen until the next click on it.
    L, _ = _hold_with_lines()
    assert L.press(10, 500, now=1000.0) and L.frozen and L.drag_y is not None   # pressed; no release ever arrives
    L.tick(1014.0, 0.1)
    assert L.frozen                                                # under 15 s: still held
    L.tick(1015.1, 0.1)
    assert not L.frozen and L.drag_y is None and L.view(20.0) is None
    assert not L.release(10, 500, now=1016.0) and not L.frozen     # the late release does not freeze it again


def test_a_wheel_or_a_drag_restarts_the_15_s(monkeypatch):
    monkeypatch.setenv("HOUSE_WALL_QT_LOG_RETURN_S", "0")           # 15 Dec: his 5 s return is its own dial; 0 = this 15 s rule alone
    L, _ = _hold_with_lines()
    L.press(10, 500, now=1000.0)
    L.release(10, 500, now=1000.05)                                # frozen by a click
    L.view(20.0)                                                   # sets how far back the history reaches
    assert L.wheel(10, 500, True, now=1010.0)                      # a wheel at 10 s
    L.tick(1020.0, 0.1)
    assert L.frozen                                                # 20 s after the click, 10 s after the wheel
    L.tick(1025.1, 0.1)
    assert not L.frozen                                            # 15 s after the wheel: live
    L.press(10, 500, now=2000.0)
    L.release(10, 500, now=2000.05)
    L.press(10, 500, now=2010.0)
    L.drag(10, 560, now=2010.1)                                    # a drag at 10 s
    L.release(10, 560, now=2010.5)
    L.tick(2020.0, 0.1)
    assert L.frozen
    L.tick(2025.6, 0.1)
    assert not L.frozen


def test_a_second_click_releases_at_once():
    L, _ = _hold_with_lines()
    L.press(10, 500, now=1000.0)
    L.release(10, 500, now=1000.05)
    assert L.frozen
    L.press(10, 500, now=1001.0)
    L.release(10, 500, now=1001.05)
    assert not L.frozen and L.view(20.0) is None


def test_go_to_text_shows_the_dial_and_sets_the_box_to_the_system_size(tmp_path, monkeypatch, text_off):
    t = _harness()
    t._app()
    _Net(monkeypatch)
    monkeypatch.setenv("HOUSE_WALL_QT_SAY_PREFS", str(tmp_path / "wall-say.json"))
    monkeypatch.setattr(say, "read_system_px", lambda: 17)
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)
        h.host.sync()
        bar = h.host.say
        bar.pop()
        assert not bar.dial.isVisibleTo(bar.w) and bar.dial.toolTip() == "Text size"
        QTest.mouseClick(bar.key, Qt.MouseButton.LeftButton)
        assert bar.dial.isVisibleTo(bar.w) and say.log_px() == 17 and bar.edit.font().pixelSize() == 17
        bar.dial.setValue(24)
        assert say.log_px() == 24 and bar.edit.font().pixelSize() == 24 and say.load_px() == 24
        QTest.mouseClick(bar.key, Qt.MouseButton.LeftButton)
        assert say.log_px() is None and not say.TEXT.on


def test_in_face_only_the_bar_is_gone_text_mode_is_kept_and_it_comes_back_with_the_wall(tmp_path, monkeypatch):
    t = _harness()
    t._app()
    _Net(monkeypatch)
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)
        h.host.ui.state = "home"
        h.host.sync()
        bar = h.host.say
        assert bar is not None and bar.icon.isVisible()
        bar.pop()
        if bar.key is not None:
            bar.key.setChecked(True)                # Go to text on
        h.host.sync()
        assert bar.w.isVisible()
        mode = bar.text_mode
        h.host.ui.state = "face"                    # Face only: "Seems out of place in face only"
        h.host.sync()
        assert not bar.w.isVisible() and not bar.icon.isVisible()
        assert bar.text_mode == mode                # her voice is never switched back by a side effect
        h.host.ui.state = "home"                    # the Wall again
        h.host.sync()
        assert bar.w.isVisible() or bar.icon.isVisible()


def test_the_home_only_switch():
    assert say.bar_here("home", {}) and say.bar_here(None, {})
    assert not say.bar_here("face", {}) and not say.bar_here("agent_only", {})
    assert say.bar_here("face", {"HOUSE_WALL_QT_SAY_HOME_ONLY": "0"})


def test_go_to_text_starts_a_touch_bigger_than_his_terminal(monkeypatch):
    """His words: "just like cli i guess maye a touch bigger": the monospace font's size + 1 pt (no desktop read)."""
    vals = {"monospace-font-name": "Ubuntu Sans Mono 13", "font-name": "Ubuntu Sans 11", "text-scaling-factor": "1.0"}
    monkeypatch.setattr(say, "_gsettings", lambda k: vals.get(k, ""))
    px = REAL_READ_SYSTEM_PX()
    assert px >= say.system_text_px(14, 1.0, 96.0) - 1 and px > say.system_text_px(13, 1.0, 96.0)   # 13 + 1 pt
    vals.pop("monospace-font-name")
    assert REAL_READ_SYSTEM_PX() > say.system_text_px(11, 1.0, 96.0) - 1                            # the interface font + 1 pt


def test_b3_no_face_under_secure_shows_the_note_and_keeps_his_words(tmp_path, monkeypatch):
    """Her own road said look at the camera (nothing was sent): the note in the box's place, his words back in it."""
    t = _harness()
    t._app()
    note = "Look at the camera, then press Enter again."
    _Net(monkeypatch, ask=(200, {"ok": False, "sent": False, "look": True, "note": note}))
    with t.Harness(t.VIEW, v2=True, prefs_path=tmp_path / "p.json") as h:
        _keys(h, True)
        h.host.sync()
        bar = h.host.say
        bar.pop()
        bar.edit.setText("what is on my desk today?")
        bar.send()
        assert _wait(h, lambda: bar.unsent == "what is on my desk today?")      # 12-10 E1b: the box stays empty, Up brings it
        assert bar.edit.text() == "" and note in bar.edit.placeholderText()


def test_b3_busy_is_not_called_no_agent():
    got = {"ok": False, "busy": True, "note": "She is answering. Send again in a moment."}
    assert say.words_of(409, got) == got["note"]
    assert say.words_of(409, {"ok": False, "connect": True}) == "No agent connected."


def test_guest_mode_note_shows_on_a_sent_turn():
    """His words 12-05: "Respond that no presence was detected so intrusion defense activated as Guest mode"."""
    note = "No one at the camera: Guest mode until I see a face."
    assert say.words_of(200, {"ok": True, "sent": True, "reply": "Hello.", "note": note}) == note
    assert say.words_of(200, {"ok": True, "sent": True, "reply": "Hello."}) == ""


def test_the_face_hunt_note_shows_while_the_ask_is_out():
    """95 12-05 09:24: one silent hunt before a no-face verdict; the box says so meanwhile."""
    assert say.phase_note(200, {"ok": True, "phase": "hunting", "note": "Looking for you…"}) == "Looking for you…"
    assert say.phase_note(200, {"ok": True, "phase": "", "note": ""}) == ""
    assert say.phase_note(None, None) == "" and say.phase_note(404, {}) == ""


def test_go_to_text_holds_her_heads_down_and_releases():
    """His words 06:4x: "Can it send her to down working and no mouths?" (the player's hold op, build 26)."""
    assert say.hold_body(True) == {"op": "hold", "by": "glass"}
    assert say.hold_body(False)["op"] == "release"
    src = Path(say.__file__).read_text()
    assert "self._heads_down(self.text_mode)" in src and '"/v1/tool-work"' in src
