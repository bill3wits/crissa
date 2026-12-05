"""HOME / BLACK / FACE on the Qt glass (2026-12-04, his redesign; HOUSE_WALL_QT_BLACK_MODES=1, default off).

His words: the Wall button should not leave the ASCII wallpaper and a corner; "Wall makes it all disappear until mouse
movement reveals menu buttons"; the Menu's 'Face only' gives "her face with buttons internal to frame"; "in all cases one
or more menu buttons gets you back". Three states of the ONE fullscreen glass, no second window, never a Brave window:

  HOME   the ASCII Wall with her render and dials (today). Her render's WALL chip -> BLACK.
  BLACK  all black: no ASCII, no render, no headline. Mouse movement shows the Menu key and a WALL key (they hide again
         with the idle chrome); WALL -> HOME. The Menu's 'Face only' -> FACE.
  FACE   her render alone in ONE small panel (the glass's own widget) on all black, its buttons inside its frame:
         BLUR/FADE, FT/ROOM, -, +, WALL (-> HOME). Press and drag moves it inside the glass. It has no close.
         The Menu (revealed by movement) offers 'Open the Wall' (-> HOME).

The glass cannot be lost: a compositor close (Alt+F4, the overview's X) is ignored and goes HOME. Black states leave the
fullscreen glass fullscreen (the upper-edge bump is off there). ONE switch decides: with this on, tile mode is ignored.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from wall_qt_tile import STRIP_H, hit_key, strip_layout  # the strip's keys are the same five


def keys_on_hover(env=None) -> bool:
    """Her window's keys show only while the pointer is over it (2026-12-04, his words: "can we put buttons on her
    window to appear on hover? Clean it up"). HOUSE_WALL_QT_FACE_KEYS_HOVER=0 = the keys always show."""
    import os
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_FACE_KEYS_HOVER", "1")).strip().lower() not in ("0", "false", "no", "off")


def keys_showing(hover: bool, env=None) -> bool:
    return bool(hover) or not keys_on_hover(env)


# HER FACE WINDOW'S LOOKS AND SIZE (2026-12-04, his words: "keep muted B&W also but offer a 4th full render mode. Is
# there a max size or could we offer fullscreen? ... we should set that here"; "Size buttons not working but need to").
# The first key walks four looks: B&W (the Wall's muted tile) -> BLUR -> FADE -> FULL (her render in colour, no veil).
# Blur and Fade are the house record's own two veils; FULL is this window's. The size keys are the Wall's size dial
# (570 px tall at 1.0, 0.6 to 1.9); one more press on + at the top of the dial fills the glass's height (MAX), and -
# comes back from it. On black the Wall's own Fade (.07) would leave nothing to see, so the window fades to .35.
FACE_FADE_ALPHA = 0.35
VEIL_LABEL = {"mono": "B&W", "blur": "BLUR", "fade": "FADE", "full": "FULL"}


# THE FRAME (2026-12-04, his words on the window: "beauitiful. Should we put any frame on it to finish it?"): the same
# pale hairline her render tile wears on the Wall (the renderer's FT_REST_LINE: the Wall's ink at 76 of 255), on rounded
# corners that grow a little with the window. HOUSE_WALL_QT_FACE_FRAME=0 = the bare picture (ships ON in 25, his word 12-04 09:53).
FRAME_LINE = (255, 255, 255, 76)


def frame_on(env=None) -> bool:
    import os
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_FACE_FRAME", "1")).strip().lower() not in ("0", "false", "no", "off")


def frame_radius(height: int) -> int:
    return max(6, min(18, int(round(float(height) * 0.014))))


def veil_of(pref, full=False) -> str:
    p = pref or {}
    if full:
        return "full"
    if p.get("blur"):
        return "blur"
    if p.get("ft_fade"):
        return "fade"
    return "mono"


def face_keys(pref, full=False, fill=False, fifth="wall_off") -> list:
    """(name, label, lit), left to right. Each key shows what is on now."""
    p = pref or {}
    veil = veil_of(p, full)
    room = p.get("ft_mode") == "room"
    return [
        ("blur", VEIL_LABEL[veil], veil != "mono"),
        ("ft_mode", "ROOM" if room else "FT", room),
        ("ft_size_lo", "-", False),
        ("ft_size_hi", "MAX" if fill else "+", bool(fill)),
        ("corner", "CORNER", False) if fifth == "corner" else ("wall_off", "WALL", False),
    ]


# THE CORNER KEY IS AN ICON (2026-12-04, his shot of the key reading "CORNER" cut off at the window's edge, and his
# words: "the label 'Corner' is cut off. Icon for minimize? Back arrow maybe? Large square with small one in bottom
# right icon maybe?"): the fifth key of her opened render draws a large square with a small filled one in its lower
# right corner (= back to the corner tile), and every key says what it does on hover.
# HOUSE_WALL_QT_CORNER_ICON=0 = the word; HOUSE_WALL_QT_KEY_TIPS=0 = no hover text.
KEY_TIPS = {
    "blur": "Her look: B&W, blur, fade, full colour",
    "ft_mode": "Face or room",
    "ft_size_lo": "Smaller",
    "ft_size_hi": "Larger (one more at the top = as tall as the screen)",
    "corner": "Back to the corner",
    "wall_off": "Back to the Wall",
}


def _env_on(name, env=None) -> bool:
    import os
    e = os.environ if env is None else env
    return str(e.get(name, "1")).strip().lower() not in ("0", "false", "no", "off")


def key_icon(name, env=None):
    """The icon a key draws in place of its word, or None."""
    return "corner" if name == "corner" and _env_on("HOUSE_WALL_QT_CORNER_ICON", env) else None


def key_tip(name, env=None) -> str:
    return KEY_TIPS.get(name, "") if _env_on("HOUSE_WALL_QT_KEY_TIPS", env) else ""


def corner_icon_rects(x, y, w, h):
    """((x, y, side, side) of the large square, (x, y, side, side) of the small filled one), centred in a key's box.
    The small one sits in the large one's lower-right corner, two pixels inside its line."""
    side = max(8, min(int(h) - 8, int(w) - 8, 16))
    ox = int(x) + (int(w) - side) // 2
    oy = int(y) + (int(h) - side) // 2
    small = max(3, int(round(side * 0.42)))
    return (ox, oy, side, side), (ox + side - small - 2, oy + side - small - 2, small, small)


def key_at(layout, x):
    """The name of the key under x in a face_layout, or None."""
    for n, _label, _lit, x0, x1 in layout or []:
        if x0 <= x < x1:
            return n
    return None


# THE LOWER-LEFT ANCHOR (2026-12-04, his words: "I would like it to resize to the bottom anchored in place. For +/-
# clicks you have to chase this resize all the way up" / "on minus click the top left seems like your anchor so the
# button move on each click up and to right. Use lower left as anchor"): her window keeps its LOWER-LEFT corner where
# he put it and grows up and to the right; its keys keep ONE width, counted from that corner, so a key stays under the
# pointer however many times it is clicked. HOUSE_WALL_QT_FACE_ANCHOR=0 = the upper-left anchor and keys that share
# the window's width, as before.
FACE_KEY_W = 44     # px: five keys fit the smallest window (228 px wide at the dial's 0.6)


def anchor_low_left(env=None) -> bool:
    import os
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_FACE_ANCHOR", "1")).strip().lower() not in ("0", "false", "no", "off")


# HER WINDOW'S ROOM (2026-12-04, his words at MAX size on the background glass: "Something making this menu bar very
# uncomfortable flickering. Maybe the bar up top of screen does not retract" / "i say make the top bar hidden and give
# it the space"): a FLOATING window is the desktop's own window, and the desktop keeps the strip of a top bar that is
# showing. Her window therefore sizes and places itself inside the screen's USABLE area (the whole screen when the bar
# is hidden, the screen under the bar when it shows), never under the bar. Set by the host from the screen
# (set_room); unset = the glass, as before. HOUSE_WALL_QT_FACE_ROOM=0 = the glass, whatever the screen says.
_ROOM = {"rect": None}


def set_room(rect):
    _ROOM["rect"] = tuple(int(v) for v in rect) if rect else None


def get_room():
    return _ROOM["rect"]


def room(W, H, env=None):
    """(x, y, w, h) her window may use, in the glass's coordinates."""
    W, H = int(W), int(H)
    r = _ROOM["rect"]
    if r is None or not _env_on("HOUSE_WALL_QT_FACE_ROOM", env):
        return (0, 0, W, H)
    x0, y0 = max(0, min(r[0], W)), max(0, min(r[1], H))
    x1, y1 = max(x0, min(r[0] + r[2], W)), max(y0, min(r[1] + r[3], H))
    if x1 - x0 < 64 or y1 - y0 < 64:
        return (0, 0, W, H)                 # a nonsense answer from the screen: the glass
    return (x0, y0, x1 - x0, y1 - y0)


def clamp_room(x, y, w, h, W, H):
    """Keep the whole panel inside her room (the glass, or the screen's usable part of it)."""
    ox, oy, rw, rh = room(W, H)
    cx, cy = clamp_pos(int(x) - ox, int(y) - oy, w, h, rw, rh)
    return cx + ox, cy + oy


def anchored_pos(anchor, w, h, W, H):
    """Upper-left of a w x h window whose LOWER-LEFT corner sits at anchor (x, bottom), kept inside her room."""
    return clamp_room(anchor[0], anchor[1] - h, w, h, W, H)


def face_layout(pref, width: int, full=False, fill=False, fifth="wall_off") -> list:
    keys = face_keys(pref, full, fill, fifth)
    step = float(width) / len(keys)
    if anchor_low_left():
        step = min(step, float(FACE_KEY_W))
    return [(n, label, lit, int(round(i * step)), int(round((i + 1) * step))) for i, (n, label, lit) in enumerate(keys)]


def face_size(W: int, H: int, pref, fill=False, big_h: float = 570.0) -> tuple:
    """(w, h) of her picture: the dial times 570 px tall, FT at 4:6 and ROOM at 16:9, never larger than the glass;
    fill = as tall as the glass allows."""
    p = pref or {}
    _ox, _oy, W, H = room(W, H)             # never larger than her room (the screen under a top bar that is showing)
    try:
        size = float(p.get("ft_size") or 1.0)
    except (TypeError, ValueError):
        size = 1.0
    h = float(H) if fill else big_h * size
    w = h * 16 / 9 if str(p.get("ft_mode") or "ft") == "room" else h * 4 / 6
    fit = min(1.0, float(W) / w, float(H) / h)
    return max(8, int(round(w * fit))), max(8, int(round(h * fit)))


def face_picture(R, src, W: int, H: int, pref, full=False, fill=False):
    """Her window's picture from one player frame: (RGBA image, (0, 0)). No shadow margin: the window is her picture."""
    from PIL import Image, ImageFilter
    p = pref or {}
    w, h = face_size(W, H, p, fill, float(getattr(R, "FT_BIG_H", 570.0)))
    crop = src if str(p.get("ft_mode") or "ft") == "room" else src.crop(R.ft_src_box(src.width, src.height))
    crop = crop.resize((w, h), Image.Resampling.LANCZOS)
    veil = veil_of(p, full)
    if veil != "full":
        crop = R._ft_filter(crop)           # the Wall's muted black and white
    if veil == "blur":
        crop = crop.filter(ImageFilter.GaussianBlur(7))
    crop = crop.convert("RGBA")
    if veil == "fade":
        crop.putalpha(crop.getchannel("A").point(lambda a_, k=FACE_FADE_ALPHA: int(a_ * k)))
    return crop, (0, 0)


def _read_panel(path=None) -> dict:
    try:
        d = json.loads(Path(path or panel_pos_path()).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_panel(d: dict, path=None) -> None:
    p = Path(path or panel_pos_path())
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def load_look(path=None) -> tuple:
    d = _read_panel(path)
    return bool(d.get("full")), bool(d.get("fill"))


def save_look(full: bool, fill: bool, path=None) -> None:
    d = _read_panel(path)
    d.update({"full": bool(full), "fill": bool(fill)})
    _write_panel(d, path)


def state_after(state, press):
    from wall_qt_glass import next_state
    return next_state(state, press)


def panel_pos_path() -> Path:
    import house_wall_prefs as prefs
    return Path(prefs.PATH).parent / "qt-face-panel.json"


def clamp_pos(x, y, w, h, W, H):
    """Keep the whole panel inside the glass."""
    return max(0, min(int(x), max(0, W - w))), max(0, min(int(y), max(0, H - h)))


def load_pos(path=None):
    try:
        d = json.loads(Path(path or panel_pos_path()).read_text(encoding="utf-8"))
        return int(d["x"]), int(d["y"])
    except (OSError, ValueError, TypeError, KeyError):
        return None


def save_pos(x, y, path=None, bottom=None):
    d = _read_panel(path)                   # the look lives in the same file: keep it
    d.update({"x": int(x), "y": int(y)})
    if bottom is not None:
        d["b"] = int(bottom)                # the lower edge: with x, the corner her window is anchored on
    _write_panel(d, path)


def load_slot(slot, path=None):
    """(x, bottom) kept for one OPENED-render state of the uniform panel ('click' | 'pop'), or None."""
    try:
        v = (_read_panel(path).get("slots") or {})[slot]
        return int(v[0]), int(v[1])
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def save_slot(slot, x, bottom, path=None):
    d = _read_panel(path)
    slots = d.get("slots") if isinstance(d.get("slots"), dict) else {}
    slots[slot] = [int(x), int(bottom)]
    d["slots"] = slots
    _write_panel(d, path)


def load_anchor(path=None):
    """(x, bottom) of her window's lower-left corner, or None for a file written before the anchor."""
    d = _read_panel(path)
    try:
        return int(d["x"]), int(d["b"])
    except (KeyError, TypeError, ValueError):
        return None


def _build(host):
    from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QTimer, Qt
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import QPushButton, QWidget

    win = host.win

    class Panel(QWidget):
        """Her render and its keys, a child of the glass: moved by the glass itself, nothing to close."""

        def __init__(self):
            import wall_qt_glass
            self.floating = wall_qt_glass.float_on()
            super().__init__(None if self.floating else win)
            if self.floating:
                wall_qt_glass.make_float(self)       # her own window, above everything, never the focus
            self.setMouseTracking(True)
            self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)   # a window that never takes the focus
            self._tip = ""
            self._drag = None
            self._layout = []
            self._key = None
            self._hover = False             # her window is her picture alone; its keys lie over its lower edge on hover
            self.anchor = None              # (x, bottom): the lower-left corner he put her window on
            self.slot = "face"              # face | click | pop: which state's corner this panel keeps (uniform)
            self._moved = False
            self.resize(360, 200)
            self.hide()

        def place(self):
            """Sit on the anchor: a size change leaves the lower-left corner (and so the keys) where it was."""
            if self.anchor is not None and anchor_low_left():
                x, y = anchored_pos(self.anchor, self.width(), self.height(), win.width(), win.height())
            else:
                x, y = clamp_room(self.x(), self.y(), self.width(), self.height(), win.width(), win.height())
            self.move(x, y)

        def fifth(self):
            return "wall_off" if self.slot == "face" else "corner"

        def take_anchor(self):
            self.anchor = (self.x(), self.y() + self.height())
            if self.slot in ("click", "pop"):
                save_slot(self.slot, self.anchor[0], self.anchor[1])
            else:
                save_pos(self.x(), self.y(), bottom=self.anchor[1])

        def _set_hover(self, on):
            on = bool(on)
            if on != self._hover:
                self._hover = on
                self.update()

        def enterEvent(self, _ev):
            self._set_hover(True)

        def leaveEvent(self, _ev):
            if self._drag is None:
                self._set_hover(False)

        def sync(self):
            ent = win.layers.get("ft")
            if not ent:
                return
            img = ent[0]
            key = (img.cacheKey(), host.pref_sig())
            if key != self._key:
                self._key = key
                want = (img.width(), img.height())
                if (self.width(), self.height()) != want:
                    self.resize(*want)
                    self.place()
                self.update()

        def _frame(self, p):
            """The finish: the Wall tile's own pale hairline on rounded corners, drawn last, over picture and keys."""
            if not frame_on():
                return
            p.setClipping(False)
            pen = QPen(QColor(*FRAME_LINE))
            pen.setWidthF(1.0)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(self._path())

        def _path(self):
            r = float(frame_radius(self.height()))
            path = QPainterPath()
            path.addRoundedRect(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), r, r)
            return path

        def paintEvent(self, _ev):
            p = QPainter(self)
            p.fillRect(self.rect(), QColor("#000000"))
            if frame_on():
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                p.setClipPath(self._path())         # her picture and its keys keep inside the rounded frame
            ent = win.layers.get("ft")
            if ent:
                p.drawImage(QPoint(0, 0), ent[0])
            if not keys_showing(self._hover):
                self._layout = []
                self._frame(p)
                p.end()
                return
            top = self.height() - STRIP_H
            self._layout = face_layout(host.pref(), self.width(), *host.look_sig(), self.fifth())
            band = self._layout[-1][4] if self._layout else self.width()      # the band ends with the last key
            p.fillRect(QRect(0, top, band, STRIP_H), QColor(16, 19, 26, 205))
            p.setFont(QFont("DejaVu Sans Mono", 9))
            for _n, label, lit, x0, x1 in self._layout:
                r = QRect(x0 + 2, top + 3, x1 - x0 - 4, STRIP_H - 6)
                p.fillRect(r, QColor("#3A4153" if lit else "#2C2F36"))
                p.setPen(QColor("#FFFFFF"))
                if key_icon(_n) == "corner":
                    big, small = corner_icon_rects(r.x(), r.y(), r.width(), r.height())
                    p.save()
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)    # crisp one-pixel lines
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(QRect(*big))
                    p.fillRect(QRect(*small), QColor("#FFFFFF"))
                    p.restore()
                else:
                    p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
            self._frame(p)
            p.end()

        def mousePressEvent(self, ev):
            host.ui.wake(*self._to_win(ev))
            self._set_hover(True)
            if ev.button() != Qt.MouseButton.LeftButton:
                return
            pos = ev.position()
            if pos.y() >= self.height() - STRIP_H:
                name = hit_key(self._layout or face_layout(host.pref(), self.width(), *host.look_sig(), self.fifth()), pos.x())
                if name:
                    host.panel_press(name)
                    return
                if not anchor_low_left():
                    return                  # the old strip ran the whole width: nothing to drag there
            self._drag = (pos.x(), pos.y())
            self._moved = False

        def mouseMoveEvent(self, ev):
            host.ui.wake(*self._to_win(ev))
            self._set_hover(True)
            pos = ev.position()
            tip = key_tip(key_at(self._layout, pos.x())) if pos.y() >= self.height() - STRIP_H else ""
            if tip != self._tip:
                self._tip = tip
                self.setToolTip(tip)
            if self._drag is not None and (ev.buttons() & Qt.MouseButton.LeftButton):
                g = self._glass_pt(ev)
                x, y = clamp_room(g.x() - self._drag[0], g.y() - self._drag[1], self.width(), self.height(),
                                  win.width(), win.height())
                if (x, y) != (self.x(), self.y()):
                    self._moved = True
                self.move(x, y)

        def mouseReleaseEvent(self, ev):
            if self._drag is not None:
                self._drag = None
                if self._moved or self.anchor is None:
                    self.take_anchor()      # only a real move re-plants the corner (a click at MAX must not)
                self._moved = False
                self._set_hover(self.rect().contains(ev.position().toPoint()))

        def _glass_pt(self, ev):
            """The pointer in the glass's own coordinates (the glass sits at 0,0, so a floating panel's are the screen's)."""
            pt = ev.position().toPoint()
            return self.mapToGlobal(pt) if self.floating else self.mapToParent(pt)

        def _to_win(self, ev):
            g = self._glass_pt(ev)
            return g.x(), g.y()

    class Guard(QObject):
        """A compositor close never ends the glass: it goes HOME."""

        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.Close:
                if getattr(win, "_quitting", False):
                    return False                    # the glass itself is stopping: let it close
                ev.ignore()
                host.set_state("home")
                return True
            return False

    panel = Panel()
    guard = Guard(win)
    win.installEventFilter(guard)
    wall_key = QPushButton("WALL", win)
    wall_key.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    wall_key.setCursor(Qt.CursorShape.PointingHandCursor)
    wall_key.setStyleSheet(
        "QPushButton{background:#2C2F36;color:#FFFFFF;border:1px solid #15171B;font:9pt 'DejaVu Sans Mono';"
        "padding:4px 12px}QPushButton:hover{background:#333740}")
    wall_key.clicked.connect(lambda *_a: host.press("wall"))
    wall_key.hide()
    timer = QTimer(win)
    timer.timeout.connect(host.tick)
    timer.start(60)
    return panel, wall_key, guard, timer


class BlackHost:
    def __init__(self, win, ui, st, log, menu=None):
        self.win, self.ui, self.st, self.log, self.menu = win, ui, st, log, menu
        self.state = "home"
        self.full, self.fill = load_look()
        self._uni = None                    # None | click | pop: her opened render is this panel (HOUSE_WALL_QT_UNIFORM)
        self.panel, self.wall_key, self._guard, self._timer = _build(self)
        win._glass_state = "home"
        self._full_order = tuple(win.LAYER_ORDER)

    # -- pure-ish helpers the panel and tests use
    def pref(self):
        try:
            import house_wall_ascii as wall
            return wall._prefs()
        except Exception:  # noqa: BLE001
            return {}

    def pref_sig(self):
        p = self.pref()
        return (p.get("blur"), p.get("ft_fade"), p.get("ft_mode"), p.get("ft_size"), self.full, self.fill)

    def look_sig(self):
        return (bool(self.full), bool(self.fill))

    def _look(self, full=None, fill=None):
        if full is not None:
            self.full = bool(full)
        if fill is not None:
            self.fill = bool(fill)
        save_look(self.full, self.fill)
        self.st.frame_event.set()
        self.panel.update()
        self.log("qt glass: her window: %s%s" % (VEIL_LABEL[veil_of(self.pref(), self.full)], ", MAX size" if self.fill else ""))

    def press(self, which):
        """wall | face | home: one press, one state."""
        self.set_state(state_after(self.state, which))

    def panel_press(self, name):
        if name == "wall_off":
            self.set_state("home")
            return
        pref = self.pref()
        if name == "corner":
            # the opened render goes back to its corner tile; a display call's pop is dismissed until the next page
            with self.ui.lock:
                self.ui.card_popped = False
            threading.Thread(target=self.ui.run_click, args=(self.st, "ft", pref), daemon=True).start()
            return
        if name == "blur":
            veil = veil_of(pref, self.full)
            if veil == "full":
                self._look(full=False)              # FULL -> B&W (the record has no veil on)
                return
            if veil == "fade":
                self._look(full=True)               # FADE -> FULL; the click below takes the record's Fade off
        elif name == "ft_size_hi":
            import house_wall_prefs as prefs
            if self.fill:
                return
            if float(pref.get("ft_size") or 1.0) >= float(prefs.SIZE_MAX) - 1e-6:
                self._look(fill=True)               # one press past the top of the dial: the whole glass's height
                return
        elif name == "ft_size_lo" and self.fill:
            self._look(fill=False)
            return
        threading.Thread(target=self.ui.run_click, args=(self.st, name, pref), daemon=True).start()

    # the ctl signals (lib/wall_qt_ctl): SIGUSR2 = FACE, SIGUSR1 = HOME
    def enter(self):
        self.set_state("face")

    def leave(self):
        self.set_state("home")

    def set_state(self, state):
        if state == self.state:
            return
        self.state = state
        self._uni = None                    # a state change closes her opened render (ui.which is cleared below)
        self.panel.slot = "face"
        ui, win = self.ui, self.win
        ui.state = state
        win._glass_state = state                    # the pump drops a film packet rendered for another state
        ui.wallpaper = state == "home"
        ui.which = None
        win._tile_active = state != "home"            # the upper-edge bump is off outside HOME
        # FACE draws her render in the panel, not as the glass's own layer
        win.LAYER_ORDER = tuple(k for k in self._full_order if k != "ft") if state == "face" else self._full_order
        if state == "face":
            if self.full and veil_of(self.pref()) != "mono":
                self.full = False                   # a veil chosen on the Wall wins over this window's FULL
            if self.pref().get("ft_bar"):
                ui.run_click(self.st, "ft_fold", self.pref())
            # her window opens at the size its picture will have, on its kept corner; the Wall's corner tile still in
            # the layer is not her window's picture, so it is dropped and the film thread's next frame fills the window
            win.layers.pop("ft", None)
            self.panel._key = None
            w, h = face_size(win.width(), win.height(), self.pref(), self.fill)
            self.panel.resize(int(w), int(h))
            anchor = load_anchor()
            if anchor is None:
                pos = load_pos()                    # a place kept before the anchor: its upper-left, at the dial's size
                h0 = int(face_size(win.width(), win.height(), self.pref(), False)[1])
                anchor = (pos[0], pos[1] + h0) if pos else ((win.width() - int(w)) // 2, (win.height() + int(h)) // 2)
            self.panel.anchor = (int(anchor[0]), int(anchor[1]))
            self.panel.place()
            if not anchor_low_left():
                self.panel.anchor = None
            self.panel.show()
            self.panel.raise_()
        else:
            self.panel.hide()
            win.layers.pop("ft", None)              # her window's picture is not the Wall's corner tile either
        self._keys_over()
        ui.wake(0, 0) if state != "home" else None     # a state change shows the keys once, then they idle out
        self.st.frame_event.set()
        win.update()
        self.log("qt glass: %s" % {"home": "HOME: the Wall", "black": "BLACK: the glass is all black, move the mouse for the keys",
                                   "face": "FACE: her face alone in its panel on black"}[state])

    # -- her OPENED render on the Wall is the same panel (HOUSE_WALL_QT_UNIFORM=1)
    def _uniform_tick(self):
        from wall_qt_glass import uniform_on, uniform_open
        if not uniform_on():
            return
        want = None
        if uniform_open(self.ui, self.pref()):
            want = "pop" if getattr(self.ui, "card_popped", False) else "click"
        if want == self._uni:
            return
        if want is None:
            self._uniform_close()
        else:
            self._uniform_open(want)

    def _uniform_open(self, slot):
        win = self.win
        first = self._uni is None
        self._uni = slot
        self.panel.slot = slot
        win._glass_state = "home+open"              # the pump now takes her opened picture, not the corner tile
        win.LAYER_ORDER = tuple(k for k in self._full_order if k != "ft")
        if first:
            win.layers.pop("ft", None)      # the corner tile is not her opened picture; the film thread's next frame fills it
        self.panel._key = None
        if self.full and veil_of(self.pref()) != "mono":
            self.full = False
        w, h = face_size(win.width(), win.height(), self.pref(), self.fill)
        self.panel.resize(int(w), int(h))
        anchor = load_slot(slot) or ((win.width() - int(w)) // 2, (win.height() + int(h)) // 2)
        self.panel.anchor = (int(anchor[0]), int(anchor[1]))
        self.panel.place()
        self.panel.show()
        self.panel.raise_()
        self._keys_over()
        self.st.frame_event.set()
        self.log("qt glass: her opened render is the uniform panel (%s)" % slot)

    def _uniform_close(self):
        self._uni = None
        self.panel.slot = "face"
        self.win._glass_state = "home"              # the corner tile's picture again
        self.panel.hide()
        self.win.LAYER_ORDER = self._full_order
        self.win.layers.pop("ft", None)
        self.st.frame_event.set()
        self.log("qt glass: her opened render is back on its corner")

    def _keys_over(self):
        mk = getattr(self.menu, "key", None)
        if mk is not None:
            mk.raise_()

    @staticmethod
    def _letter_painted() -> bool:
        """Whether the Wall's page letter is on the picture now (the drive's one-copy check)."""
        try:
            import house_wall_ascii_render as _R
            return bool(_R.LETTER)
        except Exception:
            return False

    def _report(self):
        """The real-click drive reads the state, the WALL key and the panel from <HOUSE_WALL_QT_HITS>.black. Off
        unless that variable names a file; never set on a live glass."""
        import os
        base = os.environ.get("HOUSE_WALL_QT_HITS", "").strip()
        if not base:
            return
        def box(w):
            g = w.geometry()
            return [g.x(), g.y(), g.x() + g.width(), g.y() + g.height()] if w.isVisible() else None
        d = {"state": self.state, "wall_key": box(self.wall_key), "panel": box(self.panel),
             "keys_showing": bool(self.ui.showing()),
             "ft_hidden_max": int(getattr(self, "_ft_hidden_max", 0)),
             "uniform": self._uni, "slot": self.panel.slot, "which": getattr(self.ui, "which", None),
             "card_popped": bool(getattr(self.ui, "card_popped", False)),
             "ft_box": list((getattr(self.ui, "picture_hits", None) or {}).get("ft") or []) or None,
             "anchor": list(self.panel.anchor) if self.panel.anchor else None,
             "full": bool(self.full), "fill": bool(self.fill),
             "face_keys": [[n, lab, a, b] for n, lab, _t, a, b in (getattr(self.panel, "_layout", None) or [])],
             "ft_size": self.pref().get("ft_size"), "letter": self._letter_painted(),
             "icon_key": key_icon("corner") == "corner"}
        try:
            Path(base + ".black").write_text(json.dumps(d))
        except OSError:
            pass

    def _room_tick(self):
        """A floating window keeps inside the screen's usable area; when that area changes (a top bar shows or
        hides) her window is placed again and her picture is made again at the size that fits."""
        if not getattr(self.panel, "floating", False):
            return
        try:
            scr = self.win.screen()
            a, g = scr.availableGeometry(), self.win.geometry()
            rect = (a.x() - g.x(), a.y() - g.y(), a.width(), a.height())
        except Exception:
            return
        if rect == get_room():
            return
        set_room(rect)
        self.log("qt glass: her window's room is %dx%d at %d,%d (the screen's usable area)" % (rect[2], rect[3], rect[0], rect[1]))
        if self.state == "face" or self._uni:
            self.panel._key = None
            w, h = face_size(self.win.width(), self.win.height(), self.pref(), self.fill)
            self.panel.resize(int(w), int(h))
            self.panel.place()
            self.st.frame_event.set()

    def tick(self):
        if os.environ.get("HOUSE_WALL_QT_HITS", "").strip() and not self.panel.isVisible():
            # the real-click drive's check: the widest 'ft' layer seen while her panel is hidden (the corner tile's size)
            ent = self.win.layers.get("ft")
            if ent:
                self._ft_hidden_max = max(int(getattr(self, "_ft_hidden_max", 0)), int(ent[0].width()))
        self._report()
        self._room_tick()
        self._uniform_tick()
        if self.state == "face" or self._uni:
            self.panel.sync()
        show = self.state == "black" and bool(self.ui.showing())
        if show != self.wall_key.isVisible():
            self.wall_key.setVisible(show)
        if show:
            mk = getattr(self.menu, "key", None)
            if mk is not None:
                g = mk.geometry()
                self.wall_key.setGeometry(g.x() + g.width() + 8, g.y(), max(self.wall_key.sizeHint().width(), 72), g.height())
            else:
                self.wall_key.setGeometry(380, self.win.height() - 40, 80, 28)
            self.wall_key.raise_()
        if self.state != "home":
            self._keys_over()


def attach(win, ui, st, log, menu=None):
    from wall_qt_glass import black_modes_on
    if not black_modes_on():
        return None
    host = BlackHost(win, ui, st, log, menu)
    ui.black = host
    log("qt glass: HOME / BLACK / FACE modes on (the WALL chip blanks the glass; Face only is in the Menu)")
    return host
