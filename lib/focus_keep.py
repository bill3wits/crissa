"""HER WINDOWS APPEAR WITHOUT TAKING HIS FOCUS (12-15, his words: 'Does her posting need to steal the cursor from cli? Also when she fronts
a brave window it takes the cursor too. Would be good if it left user and mouse unaffected.').

THE ROADS FOUND that give a window the keyboard focus (the pointer is never warped anywhere in the kit: no pointer-warp call exists):
  crissa_window._bring / pager_raise / raise_until_active   her sheet, pages, Setup, the work page, the board: Page.bringToFront then
                                                            _NET_ACTIVE_WINDOW (source 2) sent again until her window is the ACTIVE one  <- case 1
  show_glass.forward (+ shell_activate)                     a Brave window she fronts: bringToFront and the shell's activate  <- case 2
  zos_brave.press(hold=True)                                the same road when Crissa or the krew ask for the window
A window manager that raises on activation also focuses, so the cure is a KEEPER: record the window that had the focus before, let the
raise happen, and give the focus back to it ONLY IF her own window now holds it and his window still exists (he clicked elsewhere
meanwhile = the active window is neither, so nothing is restored). Her window is then restacked just above his, so it stays seen.
CRISSA_KEEP_FOCUS (default 1; 0 = as before: her window takes the focus). No window of the person's is moved, resized or closed.

12-19 (his words: 'her display was fixed to never steal my cursor. It steals it again.'): a NEW window of hers (the sheet after it was closed)
is given the keyboard by the desktop when it is mapped, and when his terminal is a Wayland-native window the focus before it is none of
X's, so there is nothing to activate back. THE CURE (measured on his desktop with a test window): a mapped X window that took the keyboard
gives it back to the Wayland window the moment it is UNMAPPED; mapped again with _NET_WM_USER_TIME = 0 it is shown and takes no keyboard.
So: focus before = none of X's, her window now holds it -> unmap, set user time 0, map, once, within the first looks (a click of his own
later is never undone), then her above-keeping puts it back on top. CRISSA_KEEP_FOCUS_REMAP (default 1; 0 = this step off alone).
Pure planner + thin X11 calls through xprop / libX11 (injectable); a test never touches a desktop."""
from __future__ import annotations

import functools
import os
import subprocess
import sys
import threading
import time

SWITCH = "CRISSA_KEEP_FOCUS"
LOOKS_S = (0.1, 0.25, 0.5, 1.0, 2.5, 5.0)        # when to look again: a window shown late is placed late
REMAP_SWITCH = "CRISSA_KEEP_FOCUS_REMAP"
REMAP_LOOKS_S = (0.05, 0.12, 0.25, 0.5, 1.0)     # none-of-X's before: tight looks, the page must not sit on his keyboard
REMAP_WINDOW_S = 1.0                             # later than this a hold of her window may be his own click: never undone


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def remap_on(env=None) -> bool:
    e = os.environ if env is None else env
    return on(e) and str(e.get(REMAP_SWITCH, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def plan_remap(prev, now, hers: list, ids=None) -> str:
    """'remap' | 'wait' | 'stop'. Only when the focus before was none of X's (nothing, 0, or an id not in the client list: a
    Wayland-native window) and one of HER windows now holds it. Anything else is not this case."""
    if prev and (prev in hers or ids is None or prev in ids):
        return "stop"                 # an X window of his (or hers) had it: the restore path owns that case
    if now in hers and now:
        return "remap"
    if now == prev or not now:
        return "wait"                 # her window may not be placed yet
    return "stop"                     # an X window of his took it: his call


def plan_restore(prev, now, hers: list, exists: bool = True) -> str:
    """'restore' | 'none' | 'stop'. prev = the window that had the focus before (None / 0 = none of X's), now = the active window,
    hers = her top-level windows. Restore only when she took it: now is hers, prev is not hers, prev still exists."""
    if not prev or prev in hers or not exists:
        return "stop"
    if now == prev:
        return "stop"                 # nothing took it
    if now in hers:
        return "restore"
    return "stop"                     # he clicked elsewhere: his call, never undone


def _xprop_run(e):
    return lambda a: subprocess.run(a, capture_output=True, text=True, timeout=2, env=e).stdout or ""


def _env(env=None) -> dict | None:
    import crissa_window as W
    e = dict(os.environ if env is None else env)
    if not str(e.get("DISPLAY") or "").strip():
        add, _why = W.session_x11(e, sys.platform)
        e = dict(e, **add)
    return e if str(e.get("DISPLAY") or "").strip() else None


def snapshot(env=None, run=None):
    """The active X window now (None when there is none or no X)."""
    try:
        import crissa_window as W
        e = _env(env) if run is None else dict(os.environ if env is None else env)
        if e is None:
            return None
        return W.active_xid(e, run)
    except Exception:  # noqa: BLE001
        return None


def restack_above(xid: int, sibling: int, display: str | None = None) -> bool:
    """_NET_RESTACK_WINDOW (source 2, sibling, Above): her window just above his, so it is seen and he keeps the focus."""
    import ctypes
    from ctypes import Structure, Union, byref, c_char_p, c_int, c_long, c_ulong, c_void_p
    try:
        x = ctypes.CDLL("libX11.so.6")
    except OSError:
        return False
    x.XOpenDisplay.restype = c_void_p
    x.XOpenDisplay.argtypes = [c_char_p]
    dpy = x.XOpenDisplay(display.encode() if display else None)
    if not dpy:
        return False

    class Msg(Structure):
        _fields_ = [("type", c_int), ("serial", c_ulong), ("send_event", c_int), ("display", c_void_p),
                    ("window", c_ulong), ("message_type", c_ulong), ("format", c_int), ("data", c_long * 5)]

    class Ev(Union):
        _fields_ = [("xclient", Msg), ("pad", c_long * 24)]
    try:
        x.XInternAtom.restype = c_ulong
        x.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
        x.XDefaultRootWindow.restype = c_ulong
        x.XDefaultRootWindow.argtypes = [c_void_p]
        x.XSendEvent.argtypes = [c_void_p, c_ulong, c_int, c_long, c_void_p]
        x.XFlush.argtypes = [c_void_p]
        x.XCloseDisplay.argtypes = [c_void_p]
        ev = Ev()
        ev.xclient.type = 33
        ev.xclient.window = int(xid)
        ev.xclient.message_type = x.XInternAtom(dpy, b"_NET_RESTACK_WINDOW", 0)
        ev.xclient.format = 32
        ev.xclient.data[0] = 2
        ev.xclient.data[1] = int(sibling)
        ev.xclient.data[2] = 0            # Above
        x.XSendEvent(dpy, x.XDefaultRootWindow(dpy), 0, (1 << 20) | (1 << 19), byref(ev))
        x.XFlush(dpy)
        return True
    finally:
        x.XCloseDisplay(dpy)


_ERR_HANDLER = None


def _x_remap(xid: int, display: str | None = None, sleep=time.sleep) -> bool:
    """Unmap her window (the keyboard goes back to the Wayland window), set _NET_WM_USER_TIME 0 on it, map it again."""
    import ctypes
    from ctypes import byref, c_char_p, c_int, c_long, c_ulong, c_void_p
    if "pytest" in sys.modules and os.environ.get("CRISSA_KEEP_FOCUS_TEST") != "1":
        return False                  # a test never touches a desktop
    try:
        x = ctypes.CDLL("libX11.so.6")
    except OSError:
        return False
    # a bad window id must be an answer, never the library's default exit of the whole process
    global _ERR_HANDLER
    if _ERR_HANDLER is None:
        _ERR_HANDLER = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)(lambda d, e: 0)
    x.XSetErrorHandler.argtypes = [ctypes.c_void_p]
    x.XSetErrorHandler(_ERR_HANDLER)
    x.XOpenDisplay.restype = c_void_p
    x.XOpenDisplay.argtypes = [c_char_p]
    dpy = x.XOpenDisplay(display.encode() if display else None)
    if not dpy:
        return False
    try:
        x.XInternAtom.restype = c_ulong
        x.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
        x.XUnmapWindow.argtypes = [c_void_p, c_ulong]
        x.XMapWindow.argtypes = [c_void_p, c_ulong]
        x.XChangeProperty.argtypes = [c_void_p, c_ulong, c_ulong, c_ulong, c_int, c_int, c_void_p, c_int]
        x.XSync.argtypes = [c_void_p, c_int]
        x.XFlush.argtypes = [c_void_p]
        x.XUnmapWindow(dpy, int(xid))
        x.XSync(dpy, 0)
        sleep(0.05)
        ut = c_long(0)
        x.XChangeProperty(dpy, int(xid), x.XInternAtom(dpy, b"_NET_WM_USER_TIME", 0), 6, 32, 0, byref(ut), 1)  # CARDINAL, replace
        x.XMapWindow(dpy, int(xid))
        x.XSync(dpy, 0)
        return True
    finally:
        x.XCloseDisplay.argtypes = [c_void_p]
        x.XCloseDisplay(dpy)


def give_back(prev, env=None, run=None, activate=None, restack=None, sleep=time.sleep, looks=None, remap=None, above=None) -> list[str]:
    """After a show: look at `looks`; when her window took the focus from `prev`, activate `prev` again and restack hers above it.
    When `prev` was none of X's (a Wayland-native window had the keyboard) and hers now holds it: unmap / user time 0 / map once."""
    if looks is None:
        looks = REMAP_LOOKS_S if (not prev and remap_on(env)) else LOOKS_S
    import crissa_window as W
    e = dict(os.environ if env is None else env)
    if run is None:
        e2 = _env(env)
        if e2 is None:
            return ["no X display"]
        e = e2
    disp = str(e.get("DISPLAY") or "")
    out: list[str] = []
    last = 0.0
    for t in looks:
        sleep(max(0.0, float(t) - last))
        last = float(t)
        try:
            hers = W.her_xids(e, run)
            now = W.active_xid(e, run)
            ids = None
            try:
                ids = W._hex_ids((run or _xprop_run(e))(["xprop", "-root", "_NET_CLIENT_LIST"]))
            except Exception:  # noqa: BLE001
                ids = None
            if remap_on(env if env is not None else None) and (not prev or (ids is not None and prev not in ids)):
                rw = plan_remap(prev, now, hers, ids)
                if rw == "remap" and last <= REMAP_WINDOW_S:
                    try:
                        (remap or _x_remap)(now, disp)
                        out.append("gave the keyboard back by unmap / map (0x%x)" % now)
                        try:
                            (above or _above)(now, disp)
                        except Exception:  # noqa: BLE001
                            pass
                    except Exception as ex:  # noqa: BLE001
                        out.append("remap failed (%s)" % type(ex).__name__)
                    return out
                out.append("waiting" if rw == "wait" and last <= REMAP_WINDOW_S else "left alone")
                if rw == "stop" or last > REMAP_WINDOW_S:
                    return out
                continue
            what = plan_restore(prev, now, hers, exists=(prev in ids) if ids is not None else True)
        except Exception as ex:  # noqa: BLE001
            out.append("could not look (%s)" % type(ex).__name__)
            continue
        if what == "restore":
            try:
                (activate or W.x11_activate)(prev, disp)
                if hers:
                    (restack or restack_above)(hers[-1], prev, disp)
                out.append("gave the focus back to 0x%x" % prev)
            except Exception as ex:  # noqa: BLE001
                out.append("give back failed (%s)" % type(ex).__name__)
        else:
            out.append("kept" if now == prev else "his window changed: left alone")
            if what == "stop" and now != prev:
                return out
    return out


def _above(xid: int, display: str | None = None) -> bool:
    import crissa_window as W
    return bool(W.x11_above(xid, display))


def keep(fn):
    """Decorator: the call runs as before; if the focus was somewhere else before it, it is given back (in a thread; the call returns
    at once). Off, in a test or with no X: the call is untouched."""
    @functools.wraps(fn)
    def inner(*a, **kw):
        if not on() or "pytest" in sys.modules and os.environ.get("CRISSA_KEEP_FOCUS_TEST") != "1":
            return fn(*a, **kw)
        prev = snapshot()
        res = fn(*a, **kw)
        if prev or remap_on():
            threading.Thread(target=give_back, args=(prev,), name="keep-focus", daemon=True).start()
        return res
    return inner
