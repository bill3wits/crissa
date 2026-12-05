"""Her render tile as ONE small window (the Wall chip's second state on the Qt glass).

The User 2026-12-04: the Wall toggle under her render window should put the normal Ubuntu desktop back and leave
her small render window, draggable, with Blur/Fade, FT/ROOM and the other buttons ON ITS FRAME, and it must not be
closeable: the OS stays reachable and one click on WALL is the way back to the full view.

How: the same Qt program. The fullscreen glass hides; this window shows the glass's own "ft" layer (the tile the
film thread already makes) with a strip of keys below it. The strip's keys run the same clicks the glass runs
(Corner.run_click). A press anywhere else on the window starts the compositor's own move (QWindow.startSystemMove,
the native Wayland way: no CDP, no X11 call). The window has no close hint, ignores a close event (Alt+F4), and is
a normal window (not kept on top) unless HOUSE_WALL_QT_TILE_ONTOP=1.

ON only with HOUSE_WALL_QT_TILE_MODE=1; unset or 0 keeps the 12-02 wallpaper-only toggle (render on the fullscreen glass).
A compositor close (Alt+F4, the overview's X) returns to the fullscreen home view, so the window cannot be lost.
In this mode the upper-edge bump is off (the glass is hidden and wall_qt_top reads win._tile_active).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

STRIP_H = 30
NAMES = ("blur", "ft_mode", "ft_size_lo", "ft_size_hi", "wall_off")


def ontop_wanted(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_TILE_ONTOP", "")).strip().lower() in ("1", "true", "yes", "on")


def strip_keys(pref) -> list:
    """(name, label, lit) for the strip, left to right. Fold carets are not here: a folded tile has no picture."""
    p = pref or {}
    veil = "FADE" if p.get("ft_fade") else "BLUR"
    return [
        ("blur", veil, bool(p.get("blur") or p.get("ft_fade"))),
        ("ft_mode", "ROOM" if p.get("ft_mode") == "room" else "FT", p.get("ft_mode") == "room"),
        ("ft_size_lo", "-", False),
        ("ft_size_hi", "+", False),
        ("wall_off", "WALL", False),
    ]


def strip_layout(pref, width: int) -> list:
    """[(name, label, lit, x0, x1)] with the keys sharing `width` equally (the size keys half as wide)."""
    keys = strip_keys(pref)
    weights = [1 for _k in keys]
    total = float(sum(weights))
    out, x = [], 0.0
    for (n, label, lit), w in zip(keys, weights):
        x1 = x + width * w / total
        out.append((n, label, lit, int(round(x)), int(round(x1))))
        x = x1
    return out


def hit_key(layout, x: float):
    for n, _l, _t, x0, x1 in layout:
        if x0 <= x < x1:
            return n
    return None


def window_flags_spec(ontop: bool = False) -> dict:
    """The Qt flags as names. Frameless (the strip is the frame), never a close or system-menu hint."""
    return {"frameless": True, "ontop": bool(ontop), "close_hint": False}


def geo_path() -> Path:
    import house_wall_prefs as prefs
    return Path(prefs.PATH).parent / "qt-tile-window.json"


def load_geo(path=None):
    try:
        d = json.loads(Path(path or geo_path()).read_text(encoding="utf-8"))
        return int(d["x"]), int(d["y"])
    except (OSError, ValueError, TypeError, KeyError):
        return None


def save_geo(x: int, y: int, path=None) -> None:
    p = Path(path or geo_path())
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"x": int(x), "y": int(y)}), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def _build_window():
    from PySide6.QtCore import QPoint, QRect, QTimer, Qt
    from PySide6.QtGui import QColor, QFont, QPainter
    from PySide6.QtWidgets import QWidget

    class TileWindow(QWidget):
        def __init__(self, host):
            super().__init__()
            self.host = host
            self.setWindowTitle("Crissa render")
            flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
            if ontop_wanted():
                flags |= Qt.WindowType.WindowStaysOnTopHint
            # No close hint: the OS stays reachable and WALL is the only way out of this view.
            self.setWindowFlags(flags & ~Qt.WindowType.WindowCloseButtonHint)
            self.setMouseTracking(True)
            self._key = None
            self._layout = []
            self.resize(360, 200 + STRIP_H)
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(50)

        def closeEvent(self, ev):          # Alt+F4, the overview's X: never ends the glass; back to the home view
            if getattr(self.host.win, "_quitting", False):
                ev.accept()                 # the glass itself is stopping
                return
            ev.ignore()
            self.host.leave()

        def _tick(self):
            ent = self.host.win.layers.get("ft")
            if not ent:
                return
            img = ent[0]
            key = img.cacheKey()
            if key != self._key:
                self._key = key
                want = (img.width(), img.height() + STRIP_H)
                if (self.width(), self.height()) != want:
                    self.resize(*want)
                self.update()
            if self.host.pref_sig() != getattr(self, "_psig", None):
                self._psig = self.host.pref_sig()
                self.update()

        def paintEvent(self, _ev):
            p = QPainter(self)
            p.fillRect(self.rect(), QColor("#10131A"))
            ent = self.host.win.layers.get("ft")
            if ent:
                p.drawImage(QPoint(0, 0), ent[0])
            top = self.height() - STRIP_H
            p.fillRect(QRect(0, top, self.width(), STRIP_H), QColor("#1B1F29"))
            self._layout = strip_layout(self.host.pref(), self.width())
            f = QFont("DejaVu Sans Mono", 9)
            p.setFont(f)
            for n, label, lit, x0, x1 in self._layout:
                r = QRect(x0 + 2, top + 3, x1 - x0 - 4, STRIP_H - 6)
                p.fillRect(r, QColor("#3A4153" if lit else "#2C2F36"))
                p.setPen(QColor("#FFFFFF"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
            p.end()

        def mousePressEvent(self, ev):
            if ev.button() != Qt.MouseButton.LeftButton:
                return
            pos = ev.position()
            if pos.y() >= self.height() - STRIP_H:
                name = hit_key(self._layout or strip_layout(self.host.pref(), self.width()), pos.x())
                if name:
                    self.host.press(name)
                return
            h = self.windowHandle()
            if h is not None:
                h.startSystemMove()

    return TileWindow


class TileHost:
    def __init__(self, win, ui, st, log):
        self.win, self.ui, self.st, self.log = win, ui, st, log
        self.active = False
        self.tw = None

    def pref(self):
        try:
            import house_wall_ascii as wall
            return wall._prefs()
        except Exception:  # noqa: BLE001
            return {}

    def pref_sig(self):
        p = self.pref()
        return (p.get("blur"), p.get("ft_fade"), p.get("ft_mode"), p.get("ft_size"))

    def press(self, name):
        if name == "wall_off":
            self.toggle()
            return
        threading.Thread(
            target=self.ui.run_click, args=(self.st, name, self.pref()), daemon=True,
        ).start()

    def toggle(self):
        self.leave() if self.active else self.enter()

    def enter(self):
        if self.active:
            return
        if self.tw is None:
            self.tw = _build_window()(self)
        ui = self.ui
        ui.which = None
        ui.wallpaper = False
        if self.pref().get("ft_bar"):
            ui.run_click(self.st, "ft_fold", self.pref())
        geo = load_geo()
        if geo:
            self.tw.move(*geo)
        self.active = True
        self.win._tile_active = True
        self.win.hide()
        self.tw.show()
        self.st.frame_event.set()
        self.log("qt glass: WALL off: her render is one small window, draggable, not closeable")

    def leave(self):
        if not self.active:
            return
        self.active = False
        self.win._tile_active = False
        try:
            save_geo(self.tw.x(), self.tw.y())
        except Exception:  # noqa: BLE001
            pass
        self.tw.hide()
        self.ui.wallpaper = True
        self.win.show()
        self.st.frame_event.set()
        self.log("qt glass: WALL on: back to the full view")


def attach(win, ui, st, log):
    from wall_qt_glass import tile_mode_on
    if not tile_mode_on():
        log("qt glass: the Wall chip keeps the wallpaper-only toggle")
        return None
    host = TileHost(win, ui, st, log)
    ui.tile = host
    return host
