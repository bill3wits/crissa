"""The upper edge drops the Ubuntu bar.

A fullscreen window hides that bar. A bump on the upper edge leaves
fullscreen so the bar can show, and the picture fills the space under
it. The picture returns to fullscreen once the pointer comes back down
onto it. HOUSE_WALL_QT_TOP=0 leaves the edge alone.
"""
from __future__ import annotations

import os

# A bump at the very top drops the bar. The pointer has to travel back
# down onto the picture before the picture takes the screen again.
EDGE = 6
HOLD = 48


def top_on(env=None) -> bool:
    e = os.environ if env is None else env
    raw = str(e.get("HOUSE_WALL_QT_TOP", "1")).strip().lower()
    return raw not in ("0", "off", "false", "no")


def bar_fullscreen(qt_fullscreen, down: bool) -> bool:
    """Once the bar is down, the gesture treats the window as not fullscreen.

    Qt can keep reporting fullscreen after showNormal, and the picture then
    never returns.
    """
    if down:
        return False
    return bool(qt_fullscreen)


def bar_action(fullscreen, y, edge=EDGE, hold=HOLD) -> str:
    """What an upper-edge bump does. reveal, restore, or none."""
    try:
        yy = float(y)
    except (TypeError, ValueError):
        return "none"
    if fullscreen and yy <= float(edge):
        return "reveal"
    if (not fullscreen) and yy > float(hold):
        return "restore"
    return "none"


class TopHost:
    """Drops the desktop bar from the upper edge. No window toolkit of its own."""

    def __init__(self, win, log):
        self.win = win
        self.log = log
        self._down = False

    def bind(self) -> None:
        prev = self.win.handlers.get("click")
        motion = self.win.handlers.get("motion")
        drag = self.win.handlers.get("b1_motion")

        def click(x, y, ts):
            if self._apply(y):
                return
            if prev:
                prev(x, y, ts)

        def move(x, y):
            self._apply(y)
            if motion:
                motion(x, y)

        def b1(x, y):
            self._apply(y)
            if drag:
                drag(x, y)

        self.win.handlers["click"] = click
        self.win.handlers["motion"] = move
        self.win.handlers["b1_motion"] = b1

    def _apply(self, y) -> bool:
        if getattr(self.win, "_tile_active", False):
            return False                # tile mode: the bump is off
        try:
            qt_flag = bool(self.win.isFullScreen())
        except Exception:  # noqa: BLE001
            qt_flag = not self._down
        fullscreen = bar_fullscreen(qt_flag, self._down)
        action = bar_action(fullscreen, y)
        if action == "reveal":
            self._reveal()
            return True
        if action == "restore":
            self._restore()
            return False
        return False

    def _reveal(self) -> None:
        if self._down:
            return
        self._down = True
        self.win._bar_down = True
        try:
            self.win.showNormal()
            screen = self.win.screen()
            avail = screen.availableGeometry() if screen is not None else None
            if avail is not None:
                self.win.setGeometry(avail)
            self.win.raise_()
            self.log("qt glass: the Ubuntu bar is down")
        except Exception as e:  # noqa: BLE001
            self._down = False
            self.win._bar_down = False
            self.log("qt glass: the Ubuntu bar stayed up (%s)" % type(e).__name__)

    def _restore(self) -> None:
        if not self._down:
            return
        self._down = False
        self.win._bar_down = False
        try:
            self.win.showFullScreen()
            self.log("qt glass: the picture is fullscreen again")
        except Exception as e:  # noqa: BLE001
            self.log("qt glass: fullscreen did not return (%s)" % type(e).__name__)


def attach(win, log):
    """Watch the upper edge. None when the gesture is hidden."""
    import wall_qt_glass
    if wall_qt_glass.background_on() or not top_on():
        log("qt glass: the upper edge leaves the Ubuntu bar hidden")
        return None
    try:
        host = TopHost(win, log)
        host.bind()
    except Exception as e:  # noqa: BLE001
        log(("qt glass: the upper edge did not come up (%s: %s)" % (type(e).__name__, e))[:160])
        return None
    return host
