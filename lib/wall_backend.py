"""wall_backend.py — presentation and OS adapter beside house_wall_ascii.

Platforms this module names:
  - macOS (Cocoa via PySide6, optional, plus pyobjc for the desktop pin)
  - Linux Wayland (GNOME/Mutter, KDE Plasma, wlroots)
  - Linux X11

PySide6 is imported only when a GlassWindow is built. Importing this module
does not need the wheel, so the Tk wall and its tests keep starting.

The running glass stays the Tk window unless HOUSE_WALL_QT=1. run_glass does
not construct GlassWindow. A Qt start that never maps returns to Tk, unless
HOUSE_WALL_QT_ONLY=1, which stops instead of opening the Tk glass.
"""
from __future__ import annotations

import os
import queue
import shlex
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable


def detect_platform() -> str:
    if sys.platform == "darwin":
        return "macos"
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        if "gnome" in desktop:
            return "wayland-gnome"
        if "kde" in desktop:
            return "wayland-kde"
        return "wayland-wlr"
    return "x11"


def drawn_head_tier() -> bool:
    """Did Setup choose the drawn head (a card desktop)? Read from the tier record Setup writes (lib/crissa_mouth_tiers).
    A tiles install, or no record yet, is False."""
    try:
        import crissa_mouth_tiers as T
        rec = T.read() or {}
        return str(rec.get("tier") or "").startswith("flashhead")
    except Exception:  # noqa: BLE001
        return False


def qt_glass_wanted(env=None, plat: str | None = None) -> bool:
    """HOUSE_WALL_QT: unset or 1 = the Qt glass on Linux, 0 = Tk, "auto" = Qt only where Setup chose the drawn head."""
    e = os.environ if env is None else env
    plat = sys.platform if plat is None else plat
    if "HOUSE_WALL_QT" not in e or e.get("HOUSE_WALL_QT") is None or str(e.get("HOUSE_WALL_QT")).strip() == "":
        return str(plat).startswith("linux")
    raw = str(e.get("HOUSE_WALL_QT")).strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw != "auto":
        return False
    return str(plat).startswith("linux") and drawn_head_tier()


def xcb_cursor_missing() -> bool:
    """Qt 6.5+'s X11 plugin aborts the whole process (not an exception) at QApplication when libxcb-cursor0 is missing, so
    the Qt glass checks for it first and the Tk Wall draws instead. Only when the plugin will be xcb (not macOS, not
    offscreen, not a Wayland plugin)."""
    if sys.platform == "darwin":
        return False
    qpa = os.environ.get("QT_QPA_PLATFORM", "").strip().lower()
    if qpa not in ("", "xcb"):
        return False
    if qpa == "" and detect_platform() != "x11":
        return False
    import ctypes.util
    return ctypes.util.find_library("xcb-cursor") is None


def qt_available() -> bool:
    """True when PySide6 imports. A missing wheel is not an error at import time."""
    try:
        import PySide6  # noqa: F401
    except ImportError:
        return False
    return True


def presentation_platform() -> str:
    """The Qt plugin this process will draw with.

    detect_platform() stays the session name. This box is wayland-gnome even
    when Qt is told to use Xwayland. The desktop pin and ShapeInput follow the
    plugin: QT_QPA_PLATFORM=xcb is x11. offscreen stays offscreen. Unset follows
    detect_platform().
    """
    qpa = os.environ.get("QT_QPA_PLATFORM", "").strip().lower()
    if qpa == "xcb":
        return "x11"
    if qpa in ("offscreen", "minimal", "vnc", "wayland", "wayland-egl"):
        return qpa
    return detect_platform()


def input_rectangles(boxes) -> list[tuple[int, int, int, int]]:
    """Click boxes as (x, y, w, h). A zero-area box is dropped."""
    out: list[tuple[int, int, int, int]] = []
    for box in boxes or ():
        x0, y0, x1, y1 = (int(v) for v in box)
        w, h = max(0, x1 - x0), max(0, y1 - y0)
        if w > 0 and h > 0:
            out.append((x0, y0, w, h))
    return out


def idle_ms() -> int | None:
    """Milliseconds since the last user input. None when that source is absent.

    macOS reads Quartz. Linux reads Mutter's IdleMonitor. The wall's own
    org.house.Shell.Poll stays in house_wall_ascii.poll_pointer and is asked
    first; this is the fallback that function used to call mutter_idle_ms for.
    """
    if sys.platform == "darwin":
        try:
            from Quartz import (
                CGEventSourceSecondsSinceLastEventType,
                kCGEventSourceStateCombinedSessionState,
                kCGAnyInputEventType,
            )
            secs = CGEventSourceSecondsSinceLastEventType(
                kCGEventSourceStateCombinedSessionState, kCGAnyInputEventType
            )
            return int(max(0.0, float(secs)) * 1000.0)
        except Exception:
            return None

    if not shutil.which("busctl"):
        return None
    try:
        out = subprocess.run(
            [
                "busctl", "--user", "call",
                "org.gnome.Mutter.IdleMonitor",
                "/org/gnome/Mutter/IdleMonitor/Core",
                "org.gnome.Mutter.IdleMonitor", "GetIdletime",
            ],
            capture_output=True, text=True, timeout=0.6,
        ).stdout.split()
    except Exception:
        return None
    if len(out) == 2 and out[0] == "t":
        try:
            return int(out[1])
        except ValueError:
            return None
    return None


def play_speech_wav(wav: Path | str | None, log: Callable[[str], None] = print) -> None:
    """Play a WAV on the speech sink. macOS uses afplay. Linux uses paplay on speak_sink."""
    if not wav:
        return
    wav_str = str(wav)
    if sys.platform == "darwin":
        try:
            subprocess.Popen(
                ["afplay", wav_str],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except Exception as e:
            log(f"audio (afplay): {type(e).__name__}: {e}"[:120])
        return

    try:
        from audio_sink import speak_sink, boost_paplay
        sink = speak_sink()
        subprocess.Popen(
            ["paplay", f"--device={sink}", wav_str],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        threading.Thread(
            target=boost_paplay, args=(sink,), kwargs={"pct": 100, "wait_s": 2.0}, daemon=True
        ).start()
    except Exception as e:
        log(f"audio (paplay): {type(e).__name__}: {e}"[:120])


def password_dialog(title: str, prompt: str) -> str | None:
    """Native password prompt. macOS uses osascript. Linux uses zenity. Cancel is None."""
    if sys.platform == "darwin":
        script = (
            f'display dialog {shlex.quote(prompt)} with title {shlex.quote(title)} '
            f'default answer "" with hidden answer'
        )
        try:
            r = subprocess.run(
                ["osascript", "-e", script], capture_output=True, text=True, timeout=120,
            )
            if r.returncode == 0 and "text returned:" in r.stdout:
                return r.stdout.split("text returned:", 1)[1].strip() or None
        except Exception:
            pass
        return None

    if not shutil.which("zenity"):
        return None
    try:
        r = subprocess.run(
            ["zenity", "--password", f"--title={title}", f"--text={prompt}"],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode == 0:
            return (r.stdout or "").rstrip("\n") or None
    except Exception:
        pass
    return None


def activate_xid(xid: int) -> bool:
    """Raise a window by id through org.house.Shell.Activate (uint64, signature t)."""
    if not shutil.which("busctl"):
        return False
    try:
        r = subprocess.run(
            [
                "busctl", "--user", "call",
                "org.house.Shell", "/org/house/Shell",
                "org.house.Shell", "Activate", "t", str(int(xid)),
            ],
            capture_output=True, timeout=2,
        )
        return r.returncode == 0
    except Exception:
        return False


def activate_app(name_or_class: str) -> bool:
    """Raise another app. macOS activates by application name.

    On Linux, org.house.Shell.Activate takes a window id (uint64), not an
    application name. A decimal or 0x id is passed to activate_xid. A name
    returns False.
    """
    if sys.platform == "darwin":
        try:
            r = subprocess.run(
                ["osascript", "-e", f'tell application "{name_or_class}" to activate'],
                capture_output=True, timeout=3,
            )
            return r.returncode == 0
        except Exception:
            return False

    text = str(name_or_class).strip()
    try:
        xid = int(text, 16) if text.lower().startswith("0x") else int(text)
    except ValueError:
        return False
    if xid <= 0:
        return False
    return activate_xid(xid)


def _x11_shape_input(win_id: int, rects: list[tuple[int, int, int, int]]) -> bool:
    """ShapeInput only. An empty list is click-through. The bounding shape, the paint, stays whole.

    QWidget.setMask clips painting and input together, and an empty region hides
    the widget. This call is the same XShapeCombineRectangles the Tk wall uses.
    """
    if not win_id or not os.environ.get("DISPLAY"):
        return False
    try:
        import ctypes
        from ctypes import POINTER, Structure, c_int, c_short, c_ulong, c_ushort, c_void_p
        libx = ctypes.CDLL("libX11.so.6")
        libext = ctypes.CDLL("libXext.so.6")
    except Exception:
        return False

    class XRectangle(Structure):
        _fields_ = [("x", c_short), ("y", c_short),
                    ("width", c_ushort), ("height", c_ushort)]

    libx.XOpenDisplay.restype = c_void_p
    libx.XOpenDisplay.argtypes = [c_void_p]
    libext.XShapeCombineRectangles.argtypes = [
        c_void_p, c_ulong, c_int, c_int, c_int,
        POINTER(XRectangle), c_int, c_int, c_int,
    ]
    libx.XFlush.argtypes = [c_void_p]
    libx.XCloseDisplay.argtypes = [c_void_p]
    dpy = libx.XOpenDisplay(None)
    if not dpy:
        return False
    try:
        n = len(rects)
        arr = (XRectangle * n)(*(XRectangle(*r) for r in rects)) if n else None
        libext.XShapeCombineRectangles(
            c_void_p(dpy), c_ulong(int(win_id)), 2, 0, 0,
            arr if n else POINTER(XRectangle)(), n,
            0, 0,  # ShapeSet, Unsorted
        )
        libx.XFlush(c_void_p(dpy))
        return True
    except Exception:
        return False
    finally:
        libx.XCloseDisplay(c_void_p(dpy))


def background_glass() -> bool:
    """The desktop-type glass takes clicks (see wall_qt_glass.background_on). On unless HOUSE_WALL_QT_BACKGROUND=0."""
    raw = os.environ.get("HOUSE_WALL_QT_BACKGROUND")
    if raw is None or str(raw).strip() == "":
        return True
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _x11_set_atoms(win_id: int, prop: str, atoms: list[str]) -> bool:
    """Set a 32-bit ATOM list property on a window with libX11 by ctypes (no xprop program needed). False when libX11 or the
    display is missing."""
    if not win_id or not os.environ.get("DISPLAY"):
        return False
    try:
        import ctypes
        from ctypes import POINTER, c_char_p, c_int, c_long, c_ulong, c_void_p
        libx = ctypes.CDLL("libX11.so.6")
        libx.XOpenDisplay.restype = c_void_p
        libx.XInternAtom.restype = c_ulong
        libx.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
        libx.XChangeProperty.argtypes = [c_void_p, c_ulong, c_ulong, c_ulong, c_int, c_int, c_void_p, c_int]
        libx.XSync.argtypes = [c_void_p, c_int]
        dpy = libx.XOpenDisplay(None)
        if not dpy:
            return False
        try:
            atom = libx.XInternAtom(c_void_p(dpy), prop.encode(), 0)
            xa_atom = 4
            vals = (c_ulong * len(atoms))(*[libx.XInternAtom(c_void_p(dpy), a.encode(), 0) for a in atoms])
            libx.XChangeProperty(c_void_p(dpy), c_ulong(int(win_id)), c_ulong(atom), c_ulong(xa_atom), 32, 0,
                                 ctypes.cast(vals, c_void_p), len(atoms))
            libx.XSync(c_void_p(dpy), 0)
            return True
        finally:
            libx.XCloseDisplay(c_void_p(dpy))
    except Exception:  # noqa: BLE001
        return False


def _x11_read_type(win_id: int) -> str:
    """_NET_WM_WINDOW_TYPE read back with libX11 by ctypes, printed the way xprop prints it; "" when unreadable."""
    if not win_id or not os.environ.get("DISPLAY"):
        return ""
    try:
        import ctypes
        from ctypes import POINTER, byref, c_char_p, c_int, c_ubyte, c_ulong, c_void_p
        libx = ctypes.CDLL("libX11.so.6")
        libx.XOpenDisplay.restype = c_void_p
        libx.XInternAtom.restype = c_ulong
        libx.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
        libx.XGetAtomName.restype = c_void_p
        libx.XGetAtomName.argtypes = [c_void_p, c_ulong]
        libx.XGetWindowProperty.argtypes = [c_void_p, c_ulong, c_ulong, ctypes.c_long, ctypes.c_long, c_int, c_ulong,
                                            POINTER(c_ulong), POINTER(c_int), POINTER(c_ulong), POINTER(c_ulong),
                                            POINTER(POINTER(c_ubyte))]
        dpy = libx.XOpenDisplay(None)
        if not dpy:
            return ""
        try:
            prop = libx.XInternAtom(c_void_p(dpy), b"_NET_WM_WINDOW_TYPE", 0)
            typ, fmt, n, after = c_ulong(), c_int(), c_ulong(), c_ulong()
            data = POINTER(c_ubyte)()
            libx.XGetWindowProperty(c_void_p(dpy), c_ulong(int(win_id)), c_ulong(prop), 0, 16, 0, c_ulong(0),
                                    byref(typ), byref(fmt), byref(n), byref(after), byref(data))
            if not n.value or fmt.value != 32:
                return ""
            ids = ctypes.cast(data, POINTER(c_ulong))
            names = []
            for i in range(n.value):
                p = libx.XGetAtomName(c_void_p(dpy), c_ulong(ids[i]))
                if p:
                    names.append(ctypes.string_at(p).decode())
            return "_NET_WM_WINDOW_TYPE(ATOM) = " + ", ".join(names)
        finally:
            libx.XCloseDisplay(c_void_p(dpy))
    except Exception:  # noqa: BLE001
        return ""


def x11_pin_desktop(win_id: int) -> bool:
    """TYPE_DESKTOP plus the same state atoms as the Tk wall, on a numeric id.

    Call this before the first map. Mutter reads the type at map.
    """
    if _x11_set_atoms(win_id, "_NET_WM_WINDOW_TYPE", ["_NET_WM_WINDOW_TYPE_DESKTOP"]) and _x11_set_atoms(
            win_id, "_NET_WM_STATE", ["_NET_WM_STATE_BELOW", "_NET_WM_STATE_STICKY", "_NET_WM_STATE_SKIP_TASKBAR",
                                      "_NET_WM_STATE_SKIP_PAGER"]):
        return True                      # no xprop program needed
    if not win_id or not shutil.which("xprop"):
        return False
    fid = str(int(win_id))

    def one(args: list[str]) -> None:
        subprocess.run(
            ["xprop", "-id", fid, *args],
            capture_output=True, text=True, timeout=3,
        )

    try:
        one([
            "-f", "_NET_WM_WINDOW_TYPE", "32a",
            "-set", "_NET_WM_WINDOW_TYPE", "_NET_WM_WINDOW_TYPE_DESKTOP",
        ])
        one([
            "-f", "_NET_WM_STATE", "32a",
            "-set", "_NET_WM_STATE",
            "_NET_WM_STATE_BELOW,_NET_WM_STATE_STICKY,"
            "_NET_WM_STATE_SKIP_TASKBAR,_NET_WM_STATE_SKIP_PAGER",
        ])
        return True
    except Exception:
        return False


def x11_window_type(win_id: int) -> str:
    """_NET_WM_WINDOW_TYPE as xprop prints it, or empty when xprop cannot read it."""
    got = _x11_read_type(win_id)
    if got:
        return got
    if not win_id or not shutil.which("xprop"):
        return ""
    try:
        return subprocess.run(
            ["xprop", "-id", str(int(win_id)), "_NET_WM_WINDOW_TYPE"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip()
    except Exception:
        return ""


def pil_to_qimage_now(im):
    """A PIL RGB or RGBA image as an owned QImage (RGBA8888), callable from any thread (QImage is reentrant; b30: the
    glass's finisher thread builds the made picture's Qt image so the screen thread only swaps it in). The same bytes the
    window's own pil_to_qimage makes."""
    from PySide6.QtGui import QImage
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    data = im.tobytes("raw", "RGBA")
    return QImage(data, im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).copy()


def _build_glass_window():
    """The Qt window class. Imported on first use of GlassWindow."""
    try:
        from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtWidgets import QApplication, QFileDialog, QWidget
    except ImportError as e:
        raise ImportError(
            "GlassWindow needs PySide6. The Tk wall does not. "
            "Install PySide6 in the environment that will construct the window."
        ) from e

    def pil_to_qimage(im) -> QImage:
        """A PIL RGB or RGBA image as an owned QImage (RGBA8888)."""
        if im.mode != "RGBA":
            im = im.convert("RGBA")
        data = im.tobytes("raw", "RGBA")
        return QImage(
            data, im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888,
        ).copy()

    class _Bridge(QObject):
        """Thread-safe dispatcher onto the Qt main thread."""
        call = Signal(object)

        def __init__(self):
            super().__init__()
            self.call.connect(lambda fn: fn())

    class TipWindow(QWidget):
        """THE HOVER POP-UPS IN FRONT OF ALL OF THE GLASS (12-10, his picture and words: "need hover popup to front all";
        the size dial's pop-up was half behind the type-to-her bar). The picture's tips used to be painted into the
        wallpaper picture, which lies BEHIND every window of the glass (the type bar, her floating window, the menu
        panel, the log chips, the top bar). Now the picture hands each tip as its own small image and place; this one
        frameless window, always on top, taking no focus and no click, shows them and raises itself over any sibling
        that came up after. Qt's own tooltips are separate top-level windows already and need nothing."""

        def __init__(self):
            super().__init__(None)
            self.setWindowTitle("wallTip")
            self.setObjectName("wallTip")
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                                | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
                                | Qt.WindowType.WindowTransparentForInput)
            self._tips: list = []             # (QImage, x, y)
            self._keep = QTimer(self)
            self._keep.setInterval(250)
            self._keep.timeout.connect(self._front)

        def set_tips(self, tips) -> None:
            got = []
            for im, pos in (tips or []):
                got.append((pil_to_qimage(im), int(pos[0]), int(pos[1])))
            self._tips = got
            if not got:
                self._keep.stop()
                if self.isVisible():
                    self.hide()
                return
            x0 = min(t[1] for t in got)
            y0 = min(t[2] for t in got)
            x1 = max(t[1] + t[0].width() for t in got)
            y1 = max(t[2] + t[0].height() for t in got)
            self.setGeometry(x0, y0, x1 - x0, y1 - y0)
            self.update()
            if not self.isVisible():
                self.show()
            self._front()
            self._keep.start()

        def _front(self) -> None:
            try:
                self.raise_()
            except Exception:  # noqa: BLE001  a tip that cannot come forward is still shown
                pass

        def paintEvent(self, _event):
            painter = QPainter(self)
            ox, oy = self.x(), self.y()
            for img, x, y in self._tips:
                painter.drawImage(QPoint(x - ox, y - oy), img)
            painter.end()

    class GlassWindow(QWidget):
        """RGBA layer stack. The Tk wall does not construct this.

        Owns out_q. Do not point this and the Tk pump at the same queue.
        """

        # The log fronts the oracle and the clock: after the lamps, before her
        # picture. Chrome stays last so the dials take the click.
        LAYER_ORDER = (
            "bg", "hud", "door", "scan",
            "lobe", "beam", "roll", "ft", "cinema", "show",
            "init", "register", "chrome",
        )

        def __init__(
            self,
            mode: str,
            size: tuple[int, int] | None,
            out_q: queue.Queue,
            handlers: dict,
            on_pump_tick: Callable[[], None] | None = None,
            on_pkt_bg: Callable[[dict], None] | None = None,
        ):
            super().__init__()
            self.mode = mode
            self.platform = presentation_platform()
            self._pin_prepared = False
            self._ewmh_type = ""
            self.out_q = out_q
            self.handlers = handlers
            self.on_pump_tick = on_pump_tick
            self.on_pkt_bg = on_pkt_bg
            self.bridge = _Bridge()
            self.layers: dict[str, tuple[QImage, int, int]] = {}
            self.last_im: dict = {}
            self._rest_ms = 16
            self._noted: set[str] = set()

            self.setWindowTitle("house-wall")
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setMouseTracking(True)

            flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus
            if mode == "wallpaper":
                flags |= Qt.WindowType.WindowStaysOnBottomHint | Qt.WindowType.Tool
                if self.platform == "x11":
                    flags |= Qt.WindowType.Desktop
            self.setWindowFlags(flags)

            screen = QApplication.primaryScreen()
            geom = screen.geometry() if screen is not None else None
            self.W, self.H = size or (
                (geom.width(), geom.height()) if geom is not None else (1280, 720)
            )
            self._width_mm = float(screen.physicalSize().width()) if screen is not None else 0.0
            self.setGeometry(0, 0, self.W, self.H)
            # The pointer stays an arrow. A blank cursor made the glass look
            # like it had no mouse once this window covered the screen.
            if mode == "fullscreen" or background_glass():
                self.setCursor(Qt.CursorShape.ArrowCursor)

            self._pump_timer = QTimer(self)
            self._pump_timer.timeout.connect(self._pump)
            self._pump_timer.start(16)

        def show(self):
            # Mutter reads the type at map. winId() creates the X window and
            # does not map it; the atoms have to be on it before show().
            if self.mode == "wallpaper" and self.platform == "x11" and not self._pin_prepared:
                wid = int(self.winId())
                if x11_pin_desktop(wid):
                    self._note("pin", "pinned TYPE_DESKTOP before map on %s" % wid)
                else:
                    self._note("pin", "xprop did not pin TYPE_DESKTOP before map")
                if not background_glass():
                    self.set_input_boxes([])      # the background glass takes clicks everywhere
                self._pin_prepared = True
            super().show()

        def _note(self, key: str, text: str) -> None:
            if key in self._noted:
                return
            self._noted.add(key)
            sys.stderr.write("wall_backend: %s\n" % text)

        def showEvent(self, event):
            super().showEvent(event)
            if self.mode == "wallpaper" and self.platform == "x11":
                self._ewmh_type = x11_window_type(int(self.winId()))
                ok = "DESKTOP" in self._ewmh_type
                self._note(
                    "pin-read",
                    "ewmh after map: %s -> %s"
                    % (self._ewmh_type or "unread", "OK" if ok else "NOT A DESKTOP WINDOW"),
                )
            elif self.mode == "wallpaper":
                self._pin_to_desktop()
            elif self.mode == "fullscreen" and not getattr(self, "_bar_down", False):
                self.showFullScreen()
                self.setCursor(Qt.CursorShape.ArrowCursor)

        def _pin_to_desktop(self):
            if self.platform == "macos":
                self._pin_macos()
                return
            if self.platform == "x11":
                wid = int(self.winId())
                if x11_pin_desktop(wid):
                    self._pin_prepared = True
                    self._note("pin", "pinned TYPE_DESKTOP on %s" % wid)
                else:
                    self._note("pin", "xprop did not pin TYPE_DESKTOP")
                return
            # GNOME Shell treats window class "tk" as the desktop. A Qt window
            # is not that class, and org.house.Shell has no pin method.
            # WindowStaysOnBottomHint is an ordinary bottom window.
            self._note(
                "pin",
                "wallpaper is not pinned on %s (no desktop-layer pin; paint continues)"
                % self.platform,
            )

        def _pin_macos(self):
            try:
                import objc
                from ctypes import c_void_p
                from AppKit import (
                    NSWindowCollectionBehaviorCanJoinAllSpaces,
                    NSWindowCollectionBehaviorStationary,
                    NSWindowCollectionBehaviorIgnoresCycle,
                )
                from Quartz import CGWindowLevelForKey, kCGDesktopWindowLevelKey

                ns_view = objc.objc_object(c_void_p=c_void_p(int(self.winId())))
                ns_win = ns_view.window()
                ns_win.setLevel_(CGWindowLevelForKey(kCGDesktopWindowLevelKey))
                ns_win.setCollectionBehavior_(
                    NSWindowCollectionBehaviorCanJoinAllSpaces
                    | NSWindowCollectionBehaviorStationary
                    | NSWindowCollectionBehaviorIgnoresCycle
                )
            except Exception:
                self._note("pin", "macOS desktop pin did not apply")

        def screen_mm_width(self) -> float:
            return self._width_mm

        def set_input_boxes(self, boxes: list[tuple[int, int, int, int]]):
            """Click-through mask. X11 sets ShapeInput and leaves the paint whole.

            Wayland and macOS do not use setMask: that call clips the picture,
            and an empty region hides the window.
            """
            rects = input_rectangles(boxes)
            if self.platform == "x11":
                if not _x11_shape_input(int(self.winId()), rects):
                    self._note("shape", "ShapeInput was not applied")
                return
            self._note(
                "shape",
                "click-through boxes are not applied on %s; the paint is not clipped"
                % self.platform,
            )

        def set_focusable(self, on: bool):
            self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, not on)
            if self.mode == "wallpaper" and self.platform == "x11":
                self._pin_prepared = False        # the window is made again: pin TYPE_DESKTOP before it maps
            if on:
                self.activateWindow()

        def set_ontop(self, on: bool):
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
            self.setWindowFlag(Qt.WindowType.WindowStaysOnBottomHint, not on)
            self.show()
            if not on and self.mode == "wallpaper":
                self._pin_to_desktop()

        def set_rest_mode(self, resting: bool):
            target = 40 if resting else 16
            if target != self._rest_ms:
                self._rest_ms = target
                self._pump_timer.setInterval(target)

        def call_soon(self, fn: Callable[[], None]):
            self.bridge.call.emit(fn)

        def schedule(self, ms: int, fn: Callable[[], None]):
            QTimer.singleShot(max(0, int(ms)), fn)

        def ask_open_file(
            self,
            title: str,
            filters: str = "Photos (*.jpg *.jpeg *.png *.webp);;All files (*)",
        ) -> str:
            path, _ = QFileDialog.getOpenFileName(self, title, "", filters)
            return path or ""

        def _paint_into(self, base: QImage, im, x: int, y: int) -> None:
            patch = pil_to_qimage(im)
            painter = QPainter(base)
            painter.drawImage(QPoint(int(x), int(y)), patch)
            painter.end()

        def _pump(self):
            dirty = False
            try:
                while True:
                    pkt = self.out_q.get_nowait()
                    dirty = True
                    if "bg" in pkt:
                        self.last_im["bg"] = pkt["bg"]
                        got_q = pkt.get("bg_q")          # (b30) made on the glass's finisher thread
                        self.layers["bg"] = (got_q if got_q is not None else pil_to_qimage(pkt["bg"]), 0, 0)
                        if self.on_pkt_bg:
                            self.on_pkt_bg(pkt)
                    if "bg_patch" in pkt and self.last_im.get("bg") is not None:
                        im, (x, y) = pkt["bg_patch"]
                        self.last_im["bg"].paste(im, (int(x), int(y)))
                        entry = self.layers.get("bg")
                        if entry is not None:
                            self._paint_into(entry[0], im, int(x), int(y))
                        else:
                            self.layers["bg"] = (pil_to_qimage(self.last_im["bg"]), 0, 0)
                        if self.on_pkt_bg:
                            self.on_pkt_bg(pkt)
                    if "ft" in pkt:
                        cur = getattr(self, "_glass_state", None)
                        if pkt.get("ft_for") is not None and cur is not None and pkt["ft_for"] != cur:
                            pass        # rendered for another state (a frame in flight when she went HOME or FACE): one wrong frame, dropped
                        else:
                            im, (x, y) = pkt["ft"]
                            got_q = pkt.get("ft_q")      # (b30) made on the glass's finisher thread
                            self.layers["ft"] = (got_q if got_q is not None else pil_to_qimage(im), int(x), int(y))
                    if pkt.get("ft_hide"):
                        self.layers.pop("ft", None)
                    for key in ("hud", "roll", "chrome"):
                        if key in pkt:
                            self.last_im[key] = pkt[key]
                            self.layers[key] = (pil_to_qimage(pkt[key]), 0, 0)
                    if "chrome" in pkt:
                        self._set_tips(pkt.get("tips"))      # every chrome picture says its tips: none = none
                    for key in ("lobe", "beam", "scan", "door", "register", "init", "cinema", "show"):
                        if key in pkt:
                            got = pkt[key]
                            if got is None:
                                self.layers.pop(key, None)
                            else:
                                self.layers[key] = (
                                    pil_to_qimage(got[0]), int(got[1][0]), int(got[1][1]),
                                )
                    if ("register" in pkt or "init" in pkt or "hud" in pkt) and (
                        fn := self.handlers.get("layer_updated")
                    ):
                        fn(pkt)
            except queue.Empty:
                pass

            if dirty:
                self.update()
            if self.on_pump_tick:
                self.on_pump_tick()

        def _set_tips(self, tips) -> None:
            if not tips and getattr(self, "_tipwin", None) is None:
                return
            try:
                if getattr(self, "_tipwin", None) is None:
                    self._tipwin = TipWindow()
                self._tipwin.set_tips(tips)
            except Exception as e:  # noqa: BLE001  a tip that cannot show must never stop the glass
                if "tipwin" not in self._noted:
                    self._noted.add("tipwin")
                    print("qt glass: tip window failed (%s)" % type(e).__name__, flush=True)

        def paintEvent(self, _event):
            painter = QPainter(self)
            for key in self.LAYER_ORDER:
                entry = self.layers.get(key)
                if entry:
                    img, x, y = entry
                    painter.drawImage(QPoint(x, y), img)
            painter.end()

        def mouseMoveEvent(self, ev):
            pos = ev.position()
            if ev.buttons() & Qt.MouseButton.LeftButton:
                if fn := self.handlers.get("b1_motion"):
                    fn(pos.x(), pos.y())
            elif fn := self.handlers.get("motion"):
                fn(pos.x(), pos.y())

        def leaveEvent(self, _ev):
            if fn := self.handlers.get("leave"):
                fn()

        def mousePressEvent(self, ev):
            if ev.button() == Qt.MouseButton.LeftButton and (fn := self.handlers.get("click")):
                pos = ev.position()
                fn(pos.x(), pos.y(), int(ev.timestamp()))

        def mouseDoubleClickEvent(self, ev):
            if ev.button() == Qt.MouseButton.LeftButton and (fn := self.handlers.get("double_click")):
                pos = ev.position()
                fn(pos.x(), pos.y(), int(ev.timestamp()))

        def mouseReleaseEvent(self, ev):
            if ev.button() == Qt.MouseButton.LeftButton and (fn := self.handlers.get("b1_release")):
                pos = ev.position()
                fn(pos.x(), pos.y())

        def wheelEvent(self, ev):
            if fn := self.handlers.get("wheel"):
                pos = ev.position()
                fn(pos.x(), pos.y(), ev.angleDelta().y() > 0)

        def keyPressEvent(self, ev):
            if ev.key() == Qt.Key.Key_Escape and (fn := self.handlers.get("escape")):
                fn()
            elif ev.key() == Qt.Key.Key_F11 and self.mode != "wallpaper":
                if self.isFullScreen():
                    self.showNormal()
                else:
                    self.showFullScreen()
            elif ev.key() == Qt.Key.Key_Q and (ev.modifiers() & Qt.KeyboardModifier.ControlModifier):
                if fn := self.handlers.get("close"):
                    fn("Ctrl+Q")
                else:
                    self.close()

    return GlassWindow


def __getattr__(name: str):
    if name == "GlassWindow":
        cls = _build_glass_window()
        globals()["GlassWindow"] = cls
        return cls
    raise AttributeError(name)
