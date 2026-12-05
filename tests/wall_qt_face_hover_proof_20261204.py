"""Offscreen proof of her face window on the black glass (lib/wall_qt_black.py), 2026-12-04.

Run from the repo root, on no real screen (it writes only into the folder named by PROOF_HOME):
  PROOF_HOME=<a scratch folder> QT_QPA_PLATFORM=offscreen WALL_QT_PYSIDE_PATH=<a PySide6 folder, optional>/py:lib \
      python3 tests/wall_qt_face_hover_proof_20261204.py
It builds the REAL BlackHost and Panel on a stand-in glass and checks: a size change leaves the window's LOWER-LEFT
corner and every key where they were (his 09:57 words); the window is exactly her picture; no key is
painted until the pointer is over it; a click on a key reaches the right action; a press on the picture drags it;
the first key walks B&W -> BLUR -> FADE -> FULL -> B&W; the size keys reach the dial and, past its top, MAX and back;
the picture's size follows the dial and MAX fills the glass's height; B&W is grey and FULL keeps her colour.
"""
import os
import sys
import threading

home = os.environ.get("PROOF_HOME") or ""
if not home or not os.path.isdir(home):
    sys.exit("set PROOF_HOME to an existing scratch folder")
os.environ["HOUSE_WALL_PREFS"] = os.path.join(home, "house-wall-ascii.prefs.json")
os.environ.pop("HOUSE_WALL_QT_FACE_KEYS_HOVER", None)

from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import house_wall_ascii_render as R  # noqa: E402
import house_wall_prefs as prefs  # noqa: E402
import wall_qt_black as B  # noqa: E402
from wall_qt_tile import STRIP_H  # noqa: E402

assert str(prefs.PATH).startswith(home), prefs.PATH
app = QApplication.instance() or QApplication(sys.argv)
fails = []


def check(name, ok):
    print(("PASS  " if ok else "FAIL  ") + name)
    if not ok:
        fails.append(name)


class Glass(QWidget):
    LAYER_ORDER = ("bg", "ft", "chrome")

    def __init__(self):
        super().__init__()
        self.layers = {}
        self.resize(1200, 700)


class Ui:
    """The glass's click runner, as the panel sees it: it records the click and moves the stand-in record."""

    def __init__(self, pref):
        self.pref = pref
        self.clicks = []
        self.state, self.wallpaper, self.which = "home", True, None

    def wake(self, *_a):
        pass

    def showing(self):
        return True

    def run_click(self, _st, name, _pref=None):
        self.clicks.append(name)
        if name == "blur":
            b, f = bool(self.pref.get("blur")), bool(self.pref.get("ft_fade"))
            self.pref["blur"], self.pref["ft_fade"] = (True, False) if not b and not f else ((False, True) if b else (False, False))
        elif name in ("ft_size_lo", "ft_size_hi"):
            step = -0.1 if name.endswith("_lo") else 0.1
            self.pref["ft_size"] = round(max(prefs.SIZE_MIN, min(prefs.SIZE_MAX, self.pref["ft_size"] + step)), 2)


class St:
    frame_event = threading.Event()


pref = {"blur": False, "ft_fade": False, "ft_mode": "ft", "ft_size": 1.0, "ft_bar": False}
win = Glass()
ui = Ui(pref)
host = B.BlackHost(win, ui, St(), lambda _m: None, None)
host._timer.stop()
host.pref = lambda: pref
host.full, host.fill = False, False
panel = host.panel

def picture(w, h):
    im = QImage(w, h, QImage.Format.Format_RGBA8888)
    im.fill(QColor(200, 30, 30, 255))
    return im


def film(w=400, h=240):
    """What the glass's film thread does in FACE: her window's own picture into the layer, then the panel's tick."""
    win.layers["ft"] = (picture(w, h), 0, 0)
    panel.sync()
    app.processEvents()


def enter_face():
    host.set_state("face")
    film()


win.layers["ft"] = (picture(300, 300), 2000, 900)       # the Wall's corner tile, as HOME leaves it in the layer
win.show()
host.set_state("face")
check("entering FACE drops the Wall's corner tile and opens at her picture's size (%dx%d)" % (panel.width(), panel.height()),
      "ft" not in win.layers and (panel.width(), panel.height()) == B.face_size(1200, 700, pref, False))
film()
panel.move(100, 100)
panel.take_anchor()
app.processEvents()


def px(x, y):
    c = panel.grab().toImage().pixelColor(x, y)
    return (c.red(), c.green(), c.blue())


def mouse(kind, x, y, buttons=Qt.MouseButton.NoButton, button=Qt.MouseButton.NoButton):
    ev = QMouseEvent(kind, QPointF(x, y), QPointF(panel.mapToGlobal(QPoint(int(x), int(y)))), button, buttons,
                     Qt.KeyboardModifier.NoModifier)
    app.sendEvent(panel, ev)
    app.processEvents()


def settle():
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon:
            t.join(timeout=2)
    panel.update()
    app.processEvents()


def click_key(name):
    x0, x1 = [(a, b) for n, _l, _t, a, b in panel._layout if n == name][0]
    y = panel.height() - STRIP_H / 2
    mouse(QEvent.Type.MouseButtonPress, (x0 + x1) / 2, y, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    mouse(QEvent.Type.MouseButtonRelease, (x0 + x1) / 2, y, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    settle()


def label(name):
    return [lab for n, lab, _t, _a, _b in panel._layout if n == name][0]


check("the window is exactly her picture (%dx%d)" % (panel.width(), panel.height()), (panel.width(), panel.height()) == (400, 240))
low = (200, 240 - STRIP_H // 2)
check("no key is painted before the pointer is over it", px(*low) == (200, 30, 30) and panel._layout == [])
app.sendEvent(panel, QEvent(QEvent.Type.Enter))
app.processEvents()
check("the keys lie over its lower edge on hover", px(*low) != (200, 30, 30) and len(panel._layout) == 5)
check("her picture above the keys is untouched", px(200, 60) == (200, 30, 30))

seen = [label("blur")]
for _ in range(4):
    click_key("blur")
    seen.append(label("blur"))
check("the first key walks %s" % " -> ".join(seen), seen == ["B&W", "BLUR", "FADE", "FULL", "B&W"])
check("that walk sent three clicks to the record's veil and kept FULL to this window", ui.clicks == ["blur"] * 3
      and not pref["blur"] and not pref["ft_fade"] and host.look_sig() == (False, False))

ui.clicks.clear()
pref["ft_size"] = round(prefs.SIZE_MAX - 0.1, 2)
click_key("ft_size_hi")
check("+ reaches the size dial (%.1f)" % pref["ft_size"], ui.clicks == ["ft_size_hi"] and pref["ft_size"] == prefs.SIZE_MAX)
click_key("ft_size_hi")
check("one more + at the top of the dial is MAX", host.fill and label("ft_size_hi") == "MAX" and ui.clicks == ["ft_size_hi"])
click_key("ft_size_lo")
check("- comes back from MAX without moving the dial", (not host.fill) and pref["ft_size"] == prefs.SIZE_MAX and ui.clicks == ["ft_size_hi"])
click_key("ft_size_lo")
check("- then steps the dial down", ui.clicks == ["ft_size_hi", "ft_size_lo"] and pref["ft_size"] == round(prefs.SIZE_MAX - 0.1, 2))

before = (panel.x(), panel.y())
mouse(QEvent.Type.MouseButtonPress, 120, 80, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
mouse(QEvent.Type.MouseMove, 180, 130, Qt.MouseButton.LeftButton)
moved = (panel.x(), panel.y())
mouse(QEvent.Type.MouseButtonRelease, 180, 130, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
check("a press on her picture drags the window (%s -> %s)" % (before, moved), moved == (before[0] + 60, before[1] + 50))
check("the place is kept and the look with it", B.load_pos() == moved and B.load_look() == (False, False))
check("and its lower-left corner is the anchor", B.load_anchor() == (moved[0], moved[1] + panel.height()) == panel.anchor)

# THE LOWER-LEFT ANCHOR: a size change leaves the corner and the keys where they are
app.sendEvent(panel, QEvent(QEvent.Type.Enter))
app.processEvents()
corner = (panel.x(), panel.y() + panel.height())
keys0 = [(n, a, b) for n, _l, _t, a, b in panel._layout]
film(600, 360)
app.sendEvent(panel, QEvent(QEvent.Type.Enter))
panel.update()
app.processEvents()
check("bigger: the window grew to 600x360 and its lower-left corner did not move (%s)" % (corner,),
      (panel.width(), panel.height()) == (600, 360) and (panel.x(), panel.y() + panel.height()) == corner)
check("and every key is where it was (the - key at %s)" % (keys0[2][1:],),
      [(n, a, b) for n, _l, _t, a, b in panel._layout] == keys0 and keys0[-1][2] == 5 * B.FACE_KEY_W)
check("the dark band ends with the last key: her picture shows to its right", px(400, 360 - STRIP_H // 2) == (200, 30, 30))
film(300, 180)
check("smaller: the corner still did not move", (panel.x(), panel.y() + panel.height()) == corner)
film(400, 700)
check("MAX: as tall as the glass, pushed down only as far as the glass needs (y %d)" % panel.y(), panel.y() == 0 and panel.x() == corner[0])
mouse(QEvent.Type.MouseButtonPress, 120, 80, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
mouse(QEvent.Type.MouseButtonRelease, 120, 80, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
film(400, 240)
check("back from MAX, after a plain click on her picture: the same corner again", (panel.x(), panel.y() + panel.height()) == corner)
film(600, 360)
at = (panel.x(), panel.y())
y_row = 360 - STRIP_H / 2
mouse(QEvent.Type.MouseButtonPress, 400, y_row, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
mouse(QEvent.Type.MouseMove, 420, y_row - 30, Qt.MouseButton.LeftButton)
mouse(QEvent.Type.MouseButtonRelease, 420, y_row - 30, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
check("a press beside the keys, on her picture, drags the window", (panel.x(), panel.y()) == (at[0] + 20, at[1] - 30))
kept = panel.anchor
film(400, 240)
app.sendEvent(panel, QEvent(QEvent.Type.Enter))
panel.update()
app.processEvents()
os.environ["HOUSE_WALL_QT_FACE_ANCHOR"] = "0"
check("the switch at 0: the keys share the window's width as before", B.face_layout(pref, 400)[-1][4] == 400 and B.face_layout(pref, 400)[0][4] == 80)
os.environ.pop("HOUSE_WALL_QT_FACE_ANCHOR")
n_before = len(ui.clicks)
click_key("wall_off")
check("WALL goes home and is no record click", host.state == "home" and len(ui.clicks) == n_before and not panel.isVisible())
check("leaving FACE drops her window's picture from the Wall's layer", "ft" not in win.layers)

enter_face()
check("her window comes back on the corner it was left on", (panel.x(), panel.y() + panel.height()) == kept == B.load_anchor())
app.sendEvent(panel, QEvent(QEvent.Type.Leave))
app.processEvents()
check("the keys go when the pointer leaves", panel._layout == [] and px(*low) == (200, 30, 30))

# the picture itself, from a stand-in player frame (her colour: more red than blue)
src = Image.new("RGB", (1280, 720), (190, 120, 90))
W, H = 3440, 1440
p1 = dict(pref, ft_size=1.0, blur=False, ft_fade=False)
im, pos = B.face_picture(R, src, W, H, p1)
check("at 1.0 her picture is 570 tall, 4:6 (%dx%d)" % im.size, im.size == (380, 570) and pos == (0, 0))
im19, _ = B.face_picture(R, src, W, H, dict(p1, ft_size=1.9))
check("at the top of the dial it is %dx%d" % im19.size, im19.size[1] == 1083)
imx, _ = B.face_picture(R, src, W, H, p1, False, True)
check("MAX fills the glass's height (%dx%d)" % imx.size, imx.size == (960, 1440))
imr, _ = B.face_picture(R, src, W, H, dict(p1, ft_mode="room"), False, True)
check("MAX in ROOM is 16:9 and inside the glass (%dx%d)" % imr.size, imr.size == (2560, 1440))
r, g, b, a = im.getpixel((190, 285))
check("B&W is the Wall's muted grey (%d, %d, %d)" % (r, g, b), abs(r - g) <= 2 and abs(g - b) <= 2 and a == 255)
imf, _ = B.face_picture(R, src, W, H, p1, True, False)
r, g, b, a = imf.getpixel((190, 285))
check("FULL keeps her colour (%d, %d, %d)" % (r, g, b), (r, g, b) == (190, 120, 90) and a == 255)
imd, _ = B.face_picture(R, src, W, H, dict(p1, ft_fade=True))
check("FADE dims her to about a third (alpha %d)" % imd.getpixel((190, 285))[3], 80 <= imd.getpixel((190, 285))[3] <= 95)

# the frame: rounded corners cut the picture, a pale hairline runs along the edge, the middle is untouched
enter_face()
app.sendEvent(panel, QEvent(QEvent.Type.Leave))
app.processEvents()
corner, edge, mid = px(0, 0), px(200, 0), px(200, 120)
check("the corner is cut round (black %s)" % (corner,), corner == (0, 0, 0))
check("a pale hairline runs along the edge (%s)" % (edge,), edge != (200, 30, 30) and edge[1] > 30 and edge[2] > 30)
check("her picture inside the frame is untouched", mid == (200, 30, 30))
os.environ["HOUSE_WALL_QT_FACE_FRAME"] = "0"
panel.update()
app.processEvents()
check("the switch at 0 is the bare picture again", px(0, 0) == (200, 30, 30) and px(200, 0) == (200, 30, 30))
os.environ.pop("HOUSE_WALL_QT_FACE_FRAME")

os.environ["HOUSE_WALL_QT_FACE_KEYS_HOVER"] = "0"
panel.update()
app.processEvents()
check("the switch at 0 keeps the keys always on", len(panel._layout) == 5)

# a close from the desktop goes HOME and is refused; the glass's own stop is let through (the 90 s stop of 12-04)
host.set_state("face")
closed = win.close()
app.processEvents()
check("Alt+F4 does not close the glass and goes HOME", closed is False and host.state == "home" and win.isVisible())
win._quitting = True
closed = win.close()
app.processEvents()
check("the glass's own stop closes it", closed is True and not win.isVisible())

print("RESULT: %s" % ("all pass" if not fails else "%d FAILED: %s" % (len(fails), "; ".join(fails))))
sys.exit(1 if fails else 0)
