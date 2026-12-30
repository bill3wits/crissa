"""Qt glass. The Tk wall stays the start unless HOUSE_WALL_QT=1.

This runner paints the player's frames. On that picture it draws the
headline, the oracle, her render tile, and the dials and toggles under
the camera and under that tile. A click hides a corner the same way the
Tk wall's fold carets do. Listening, Hold, Secure, and the Board, ROOM,
and Tools chips take a click. The floater, the hot strip, Init
and Register stay on the Tk glass. The log is on this picture, in
front of the oracle and the clock. It wraps at a quarter of the
width, fades out just under the data box, and paints her line in
the screen's pale green and the User's line in the gold amber.
The Menu key is on this picture.
The upper edge drops the Ubuntu bar. The picture returns to fullscreen
when the pointer comes back down.
It does not claim the wallpaper and it does not change the dock.

HOUSE_WALL_QT_CORNER=1 is a small on-top window. It does not force the X11
plugin and it does not pin. A wallpaper start sets QT_QPA_PLATFORM=xcb
(unless HOUSE_WALL_QT_XCB is 0) so the desktop type can be set before map.

A failure before the window is shown returns None. The caller then starts
the Tk glass, unless HOUSE_WALL_QT_ONLY=1.
"""
from __future__ import annotations

import collections
import json
import os
import queue
import signal
import sys
import threading
import time


def _on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _default_on(name: str) -> bool:
    """Linux glass default (2026-12-08): unset is on. 0 / false / no / off turns that piece off."""
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return True
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def black_modes_on() -> bool:
    """HOME / BLACK / FACE (2026-12-04, his redesign). On unless HOUSE_WALL_QT_BLACK_MODES=0. When on, tile mode is
    ignored: never both."""
    return _default_on("HOUSE_WALL_QT_BLACK_MODES")


def wall_face_toggle_on() -> bool:
    """12-16 (his words: "the button that turns Wall off ... swapped with the Face only toggle ... easiest to toggle that
    in render button back and forth ... Menu can stand alone"): the WALL chip leaves the top bar (Wall off is a Menu row)
    and her face box carries ONE key that toggles Wall <-> Face only. On unless CRISSA_WALL_FACE_TOGGLE=0 (= the chip in
    the top bar and the per-state keys, as before). Needs the black modes."""
    return _default_on("CRISSA_WALL_FACE_TOGGLE") and black_modes_on()


def next_state(state: str, press: str) -> str:
    """The glass's state after one press. state: home | black | face. press: wall (the WALL chip/key), face (the menu's
    Face only), home (Open the Wall, or any way back). WALL toggles HOME <-> BLACK and leaves FACE for HOME."""
    state = state if state in ("home", "black", "face") else "home"
    if press == "wall":
        return "black" if state == "home" else "home"
    if press == "face":
        return "face"
    if press == "black":                        # the Menu's Wall off (the chip's old job)
        return "black"
    if press == "toggle":                       # her face box's one key: HOME / BLACK -> FACE, FACE -> HOME
        return "home" if state == "face" else "face"
    return "home"


def uniform_on() -> bool:
    """Her OPENED render on the Wall wears her face window's panel (the same five hover keys, frame, lower-left corner and
    drag). On unless HOUSE_WALL_QT_UNIFORM=0, and only with the black modes (the panel is theirs). Off = the opened
    render is the big tile it was."""
    return _default_on("HOUSE_WALL_QT_UNIFORM") and black_modes_on()


def uniform_open(chrome, pref=None) -> bool:
    """True while her opened render (HOME, a click on the corner tile or a display call's pop) is the uniform panel."""
    if chrome is None or not uniform_on():
        return False
    if getattr(chrome, "state", "home") != "home" or getattr(chrome, "which", None) != "ft":
        return False
    if pref is None:
        try:
            import house_wall_ascii as wall
            pref = wall._prefs()
        except Exception:  # noqa: BLE001
            pref = {}
    return not bool((pref or {}).get("ft_bar"))


def ft_tag(state, which) -> str:
    """The state a film packet's 'ft' picture was rendered for. The pump drops it when the glass has since moved: FACE stays
    'face'; her OPENED render in HOME (the uniform panel's picture, much larger than the corner tile) is 'home+open';
    the corner tile is the state ('home')."""
    if state == "face":
        return "face"
    if state == "home" and which == "ft" and uniform_on():
        return "home+open"
    return state


def face_look(chrome) -> tuple:
    """(full, fill) of her face window in the black modes: the full-colour look and the whole-glass size."""
    host = getattr(chrome, "black", None) if chrome is not None else None
    try:
        return tuple(host.look_sig()) if host is not None else (False, False)
    except Exception:  # noqa: BLE001
        return (False, False)


def background_on() -> bool:
    """THE BACKGROUND GLASS (2026-12-04, his words: clicking the desktop must not front the glass). On unless
    HOUSE_WALL_QT_BACKGROUND=0. With the --wallpaper start: an X11 desktop-type window that takes clicks everywhere,
    is never fullscreen, has no upper-edge bump and no 'Full screen' row."""
    return _default_on("HOUSE_WALL_QT_BACKGROUND")


def float_on() -> bool:
    """THE FLOATING PANELS (2026-12-04, his words: the menu and her window must front everything while the glass stays
    the background). With the background glass on, her window and the opened menu are their own top-level, frameless,
    always-on-top windows that never take focus (the menu takes it only where a field is typed in).
    HOUSE_WALL_QT_FLOAT=0 puts them back on the glass as children."""
    return background_on() and not _off("HOUSE_WALL_QT_FLOAT")


def make_float(widget, focus: bool = False) -> None:
    """Turn a widget made with no parent into a frameless, always-on-top, no-taskbar window. focus=False: a click or a
    drag on it leaves the keyboard focus where it was (WM_HINTS input false)."""
    from PySide6.QtCore import Qt
    flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    if not focus:
        flags |= Qt.WindowType.WindowDoesNotAcceptFocus
    widget.setWindowFlags(flags)
    widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, not focus)


# THE FLOATING PANELS ARE MADE ONCE (12-05, item j, his words: "All menus should front everything else as click anywhere
# should close them"; seen on his screen: the menu went behind his focused terminal). The menu used to call make_float
# on EVERY page (focus False on a plain page, True on a name box): setWindowFlags on a shown window destroys and re-maps
# the X window, and mutter places a window mapped without a fresh user action below the focused one. With this on the
# panel is made focus-capable ONCE, never re-flagged, and raised + activated by his own click (open, each page); a
# field takes the keyboard by setFocus. The cause is NOT proven (X11 against X11 did not reproduce it; his terminal is a
# native Wayland window): his eye on his screen is the proof. HOUSE_WALL_QT_FLOAT_ONCE=0 = as before.
def float_once_on() -> bool:
    return not _off("HOUSE_WALL_QT_FLOAT_ONCE")


def front(widget, keyboard: bool = True) -> None:
    """Bring a floating box to the front on his click: raise, and (keyboard) activate it so the window manager stacks
    it above the window he was in. Never touches the window's flags."""
    try:
        widget.raise_()
        if keyboard:
            widget.activateWindow()
    except Exception:  # noqa: BLE001  a box that cannot come forward still works
        pass


def tips_front_on() -> bool:
    """THE HOVER POP-UPS IN FRONT (12-10, his picture: the size dial's pop-up half behind the type-to-her bar). The
    picture's tips are shown by a window of their own above every window of the glass. HOUSE_WALL_QT_TIPS_FRONT=0
    paints them into the picture again (behind the type bar and the panels)."""
    return not _off("HOUSE_WALL_QT_TIPS_FRONT")


def tile_mode_on() -> bool:
    """The Wall chip makes her render a small window. OFF unless HOUSE_WALL_QT_TILE_MODE=1; off is the 12-02 wallpaper-only toggle."""
    return _on("HOUSE_WALL_QT_TILE_MODE")


def _off(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("0", "false", "no", "off")


def soften_glyph_rows(im):
    """Lift the dark row each glyph starts on. Vertical only.

    The integer sheet is shorter than this glass, so those rows line up and
    some of them are drawn twice. A one-column blur mixes a row with the
    rows above and below it. A left/right edge and a flat field stay as they
    are. HOUSE_WALL_QT_ROW_SOFT=0 leaves the picture as the renderer made it.
    The shared renderer and its cache are not touched.
    """
    if im is None or _off("HOUSE_WALL_QT_ROW_SOFT"):
        return im
    try:
        import cv2
        import numpy as np
        from PIL import Image
        cv2.setNumThreads(1)
        src = im if getattr(im, "mode", "") == "RGB" else im.convert("RGB")
        arr = np.ascontiguousarray(np.asarray(src))
        out = cv2.GaussianBlur(arr, (1, 5), 0, sigmaY=1.2)
        return Image.fromarray(out, "RGB")
    except Exception:  # noqa: BLE001
        return im


def _arm_xcb() -> str:
    """Set the X11 plugin before Qt is imported. Returns a short reason."""
    if sys.platform == "darwin":
        return "left unset on darwin"
    if _off("HOUSE_WALL_QT_XCB"):
        return "left unset (HOUSE_WALL_QT_XCB=0)"
    already = os.environ.get("QT_QPA_PLATFORM", "").strip()
    if already and not _on("HOUSE_WALL_QT_XCB"):
        return "left as %s" % already
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    return "set to xcb so the wallpaper pin is the X11 desktop type"


ROLL_KW = dict(gradual=True, wrap_frac=0.25, tones=True)


def _say_paint_roll(roll, gh, t0, pref):
    """The roll's draw, through the say box's text size and the log's hold (lib/wall_qt_say) when it is there."""
    try:
        import wall_qt_say
        return wall_qt_say.paint_roll(roll, gh, t0, pref, ROLL_KW)
    except ImportError:
        return roll.draw(gh, t0, pref, **ROLL_KW)


def _say_held() -> bool:
    try:
        import wall_qt_say
        return bool(wall_qt_say.LOG.frozen)
    except ImportError:
        return False


def _say_smooth() -> bool:
    try:
        import wall_qt_say
        return bool(wall_qt_say.log_hold_on() and wall_qt_say.log_smooth_on())
    except ImportError:
        return False


def _say_moving() -> bool:
    try:
        import wall_qt_say
        return bool(wall_qt_say.log_hold_on() and wall_qt_say.LOG.moving())
    except ImportError:
        return False


def _say_prefs(pref):
    """The text session's folds over his prefs while Go to text is on (never written to his prefs file)."""
    try:
        import wall_qt_say
        return wall_qt_say.text_prefs(pref)
    except ImportError:
        return pref


def _say_fold_click(partial) -> bool:
    try:
        import wall_qt_say
        return wall_qt_say.fold_click(partial)
    except ImportError:
        return False


def _say_log(kind: str, x, y, extra=None) -> bool:
    """The log's hold: a press / drag / release / wheel the log takes. False = the glass's own."""
    try:
        import wall_qt_say
        if not wall_qt_say.log_hold_on():
            return False
        L = wall_qt_say.LOG
        if kind == "press":
            return L.press(x, y)
        if kind == "drag":
            return L.drag(x, y)
        if kind == "release":
            took = L.release(x, y)
            if took and L.report:
                import house_wall_ascii as _w
                _w.log("qt glass: " + L.report)       # one line a drag: the owner's log can say what the drag did (14 Dec)
                L.report = ""
            return took
        if kind == "wheel":
            return L.wheel(x, y, bool(extra))
    except ImportError:
        pass
    return False


def _say_typed(chat):
    """The house chat plus the say bar's own rows (his typed lines; her replies in Go to text, which :8099's chat never
    has). Unchanged when the bar is off or absent."""
    try:
        import wall_qt_say
        return wall_qt_say.with_typed(chat)
    except Exception:  # noqa: BLE001
        return chat


def film_clip_on() -> bool:
    """HOUSE_WALL_QT_FILM_CLIP=1 (12-05): the film helper is told which clip and frame each picture is (the stream's
    X-Clip, as the Tk wall tells it), so the ASCII cache's disk tier and its glass-first order work on this glass. Default ON in build 26 (cb 12-06); 0 = off
    = clip None, as before: the disk tier is never asked and a clip not drawn since the glass started is
    drawn whole."""
    return not _off("HOUSE_WALL_QT_FILM_CLIP")


def tile_cache_on() -> bool:
    """HOUSE_WALL_QT_TILE_CACHE=1 (12-05): her render tile (render_ft) is kept per picture, keyed by the JPEG's own bytes
    and every pref it is drawn from, and handed out again when the same picture comes round (her loop repeats). Exact:
    render_ft is a function of those alone. Default ON in build 26 (cb 12-06); 0 = decoded and drawn every frame, as before."""
    return not _off("HOUSE_WALL_QT_TILE_CACHE")


class _TileCache:
    """Least-recently-used (picture bytes, geometry, prefs) -> render_ft's (RGBA tile, (x, y)), within a byte budget
    (HOUSE_WALL_QT_TILE_CACHE_MB, 384). The bytes themselves are compared on a hit, so a hash collision cannot hand out
    another frame's tile. The tile is shared, never drawn on: the glass only reads it.

    HOUSE_WALL_QT_TILE_SLIM=1 (dark; off = keep the whole RGBA tile): a kept tile is held as its
    shadow frame (one per geometry + prefs, shared), the grey picture inside the box as 8-bit grey, and the four edge
    bands of the box (the rounded corners and the hairline) as RGBA. On a hit the tile is put back together. A tile is
    kept slim only if the put-back tile is byte-equal to the drawn one (checked on every miss), else it is kept whole."""

    FRAMES = 4          # shadow frames kept (one per geometry + prefs); the oldest goes first

    def __init__(self, mb: float | None = None):
        import collections
        if mb is None:
            try:
                mb = float(os.environ.get("HOUSE_WALL_QT_TILE_CACHE_MB", "384") or 384)
            except ValueError:
                mb = 384.0
        self.cap = int(max(0.0, mb) * 2 ** 20)
        self.held = 0
        self.d = collections.OrderedDict()
        self.frames = collections.OrderedDict()
        self.hits = self.misses = 0
        self.slim = os.environ.get("HOUSE_WALL_QT_TILE_SLIM", "0").strip().lower() in ("1", "on", "true", "yes")

    @staticmethod
    def _key(jpeg: bytes, g, show: dict):
        try:
            prefs = repr(sorted((str(k), repr(v)) for k, v in (show or {}).items()))
        except Exception:  # noqa: BLE001
            return None
        return (hash(jpeg), len(jpeg), int(g.W), int(g.H), float(g.density), prefs)

    # ---- the slim form ---------------------------------------------------------------------------------------------
    @staticmethod
    def _boxes(g, size):
        """render_ft's box inside its tile: the shadow margin M (60) on every side, and the edge band B (the corner
        radius + 2) that holds the rounded corners and the hairline."""
        M = 60
        w, h = size[0] - 2 * M, size[1] - 2 * M
        B = int(0.45 * float(g.u)) + 2
        if w <= 2 * B or h <= 2 * B:
            return None
        return M, w, h, B

    def _build(self, frame, parts, M, w, h, B):
        from PIL import Image
        core, bands = parts
        t = frame.copy()
        t.paste(Image.frombytes("L", (w - 2 * B, h - 2 * B), core).convert("RGBA"), (M + B, M + B))
        for (x, y, bw, bh), raw in bands:
            t.paste(Image.frombytes("RGBA", (bw, bh), raw), (x, y))
        return t

    def _pack(self, k, g, out):
        """(entry, bytes held) for a drawn tile in the slim form, or None to keep it whole."""
        tile, pos = out
        if getattr(tile, "mode", None) != "RGBA":
            return None
        bx = self._boxes(g, tile.size)
        if bx is None:
            return None
        M, w, h, B = bx
        fk = (k[2:], tile.size, tuple(pos))
        frame = self.frames.get(fk)
        new_frame = frame is None
        if new_frame:
            frame = tile.copy()
        core_rgba = tile.crop((M + B, M + B, M + w - B, M + h - B))
        r, gg, b, a = core_rgba.split()
        core = r.tobytes()
        if gg.tobytes() != core or b.tobytes() != core or a.getextrema() != (255, 255):
            return None                                     # not a grey picture (colour, or the Fade veil): kept whole
        bands = []
        for x, y, bw, bh in ((M, M, w, B), (M, M + h - B, w, B), (M, M + B, B, h - 2 * B),
                             (M + w - B, M + B, B, h - 2 * B)):
            bands.append(((x, y, bw, bh), tile.crop((x, y, x + bw, y + bh)).tobytes()))
        parts = (core, bands)
        if self._build(frame, parts, M, w, h, B).tobytes() != tile.tobytes():
            return None                                     # the put-back tile must be byte-equal, or it is kept whole
        if new_frame:
            n_f = tile.width * tile.height * 4
            self.frames[fk] = frame
            self.held += n_f
            while len(self.frames) > self.FRAMES:
                _fk, old = self.frames.popitem(last=False)
                self.held -= old.width * old.height * 4
        else:
            self.frames.move_to_end(fk)
        n = len(core) + sum(len(raw) for _b, raw in bands)
        return ("slim", fk, parts, (M, w, h, B), tuple(pos)), n

    def _unpack(self, kept):
        if kept[0] != "slim":
            return kept[1]
        _tag, fk, parts, bx, pos = kept
        frame = self.frames.get(fk)
        if frame is None:
            return None                                     # its frame was let go: drawn again
        self.frames.move_to_end(fk)
        return self._build(frame, parts, *bx), pos

    def get(self, jpeg: bytes, g, show: dict, draw):
        """The tile for this picture: from the cache, else draw() and keep it."""
        k = self._key(jpeg, g, show) if self.cap else None
        if k is not None:
            got = self.d.get(k)
            if got is not None and got[0] == jpeg:
                out = self._unpack(got[1])
                if out is not None:
                    self.d.move_to_end(k)
                    self.hits += 1
                    return out
        self.misses += 1
        out = draw()
        if k is None or out is None:
            return out
        try:
            packed = self._pack(k, g, out) if self.slim else None
            if packed is not None:
                kept, n = packed
            else:
                kept, n = ("whole", out), int(out[0].width) * int(out[0].height) * 4
            n += len(jpeg)
        except Exception:  # noqa: BLE001
            return out
        if n > self.cap:
            return out
        old = self.d.pop(k, None)
        if old is not None:
            self.held -= old[2]
        self.d[k] = (jpeg, kept, n)
        self.held += n
        while self.held > self.cap and self.d:
            _k, (_j, _o, m) = self.d.popitem(last=False)
            self.held -= m
        return out


def _offer(q: queue.Queue, pkt: dict) -> None:
    try:
        q.put_nowait(pkt)
    except queue.Full:
        try:
            q.get_nowait()
        except queue.Empty:
            pass
        try:
            q.put_nowait(pkt)
        except queue.Full:
            pass


# The frame the painter was asked for, so the mark can say whole or kiosk.
_FRAME = {"name": ""}


def corner_size(screen_w: int, screen_h: int, height: int = 540) -> tuple[int, int]:
    """A small window with the glass's own aspect.

    960x540 is 16:9, so a 16:9 film fills it and the window is a crop of the
    3440x1440 glass. The same height at the glass's aspect leaves the spare
    on the left, which is the full view.
    """
    screen_w = max(1, int(screen_w))
    screen_h = max(1, int(screen_h))
    height = max(120, int(height))
    width = max(1, int(round(height * screen_w / float(screen_h))))
    return width, height


def picture_frame(pref, env=None):
    """The frame this glass asks the painter for.

    Same switch as the Tk wall (lib/wall_frame.py). ``whole`` is the full
    film at one scale, so a 16:9 film in a 16:9 window is not cropped and
    not stretched. ``kiosk`` stays the crop that fills the glass.
    """
    import wall_frame
    zoom = 1.0
    if isinstance(pref, dict):
        try:
            zoom = float(pref.get("frame_zoom", 1.0))
        except (TypeError, ValueError):
            zoom = 1.0
    return wall_frame.frame_for(True, zoom, None, env=env)


def card_pop_wanted(wall, env):
    """Whether her render opens with her page. Needs a glass that reads her page: the house with
    HOUSE_WALL_PLAYER_CARD=1 (opening on, as his live glass), or a kit (PLAYER_CARD), where the opening stays OFF until
    his eye on it (HOUSE_WALL_CARD_POP=1 turns it on). HOUSE_WALL_CARD_POP=0 turns only the opening off."""
    reads = bool(getattr(wall, "PLAYER_CARD", False)) or bool(getattr(wall, "HOUSE_PLAYER_CARD", False))
    if not reads:
        return False
    v = str(env.get("HOUSE_WALL_CARD_POP", "")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return False
    if bool(getattr(wall, "HOUSE_PLAYER_CARD", False)):
        return True
    return v in ("1", "true", "yes", "on")


def card_pop(chrome, scr, on, log=None):
    """Her render opens when her page goes up and goes home when it comes down.

    His word 2026-12-04: "the render frame did not popup when she used display
    tool". It acts on the two edges only. A click in between is his and holds
    until the next page. HOUSE_WALL_CARD_POP=0 turns this part off alone.
    """
    if not on:
        return
    up = bool(isinstance(scr, dict) and scr.get("notes"))
    was = bool(getattr(chrome, "card_up", False))
    if up and not was:
        with chrome.lock:
            chrome.card_prev = chrome.which
            chrome.which = "ft"
            chrome.card_popped = True
        if log:
            log("qt glass: her page is up, her render opens")
    elif was and not up:
        with chrome.lock:
            if getattr(chrome, "card_popped", False) and chrome.which == "ft":
                chrome.which = getattr(chrome, "card_prev", None)
            chrome.card_popped = False
        if log:
            log("qt glass: her page is down, her render goes home")
    chrome.card_up = up


def opened_ft_prefs(pref, which):
    """Prefs for her render tile, with the opened window marked.

    The film draws the large window from this. The headline painter uses the
    same mark for the click target. Without it the target stays the corner
    thumbnail while the picture sits in the centre, and the click that should
    send the window back down misses.
    """
    show = dict(pref or {})
    show["ft_big"] = which == "ft" and not bool(show.get("ft_bar")) and not uniform_on()
    return show


def ft_click_box(pref, which, size):
    """(x0, y0, x1, y1) of the render tile as it is drawn now. None when the
    tile is folded to its bar."""
    import house_wall_ascii_render as R

    if not size or bool((pref or {}).get("ft_bar")):
        return None
    width, height = int(size[0]), int(size[1])
    try:
        density = float((pref or {}).get("density") or 1.0)
    except (TypeError, ValueError):
        density = 1.0
    x, y, w, h = R.ft_box(
        R.Geom(width, height, density=density), opened_ft_prefs(pref, which),
    )
    return (float(x), float(y), float(x + w), float(y + h))


def chrome_view(pref, house, presence, *, ptr, which, on_zoom_frame, wallpaper=True):
    """The corner row the Tk wall hands render_chrome. No dock, no rail keys.

    dock_ubuntu leaves the rail keys undrawn. The dials, the joystick, the
    fold carets and the collapsed bars still paint while chrome is on.
    """
    import house_wall_ascii_render as R

    p = dict(pref or {})
    scr = {}
    if isinstance(house, dict):
        got = house.get("screen") or {}
        if isinstance(got, dict):
            scr = got
    p["hole_ar"] = bool(scr.get("crissa_hole"))
    try:
        z = float(scr.get("fov_zoom_crissa") or 1.0)
    except (TypeError, ValueError):
        z = 1.0
    p["hole_zoom"] = z if z > 0 else 1.0
    if on_zoom_frame:
        try:
            p["hole_zoom"] = float(p.get("frame_zoom") or 1.0)
        except (TypeError, ValueError):
            p["hole_zoom"] = 1.0
        p["zoom_is_frame"] = True
    folded_cam = bool(p.get("pip_bar"))
    folded_ft = bool(p.get("ft_bar"))
    p["cam_big"] = which == "camera" and not folded_cam
    p["ft_big"] = which == "ft" and not folded_ft and not uniform_on()
    p["dock"] = ()
    p["dock_ubuntu"] = True
    # The WALL chip sits on her tile's row, after Blur. Lit is the wallpaper.
    # Off leaves the render tile and clears the wallpaper.
    p["wall_key"] = not wall_face_toggle_on()      # the chip is a Menu row now (CRISSA_WALL_FACE_TOGGLE)
    p["wallpaper_off"] = not wallpaper
    p["ptr"] = ptr
    try:
        p["cam_authed"] = bool(R.camera_authed(presence))
    except Exception:  # noqa: BLE001
        p["cam_authed"] = False
    return p


# The HUD keeps these after the dial row hides. A click on one still acts.
BAND_CLICKS = ("mode", "secure", "comms_hold", "log_board", "log_room", "log_tools")
LIVE_CLICKS = ("camera", "ft") + BAND_CLICKS
# A FaceFinder can take about 90 s. The Tk wall waits 95.
ACTION_SLOW = 95.0


def secure_is_double(prev_ms, now_ms) -> bool:
    """True when two Secure presses are one hold. The Tk wall uses 450 ms."""
    try:
        gap = int(now_ms) - int(prev_ms or 0)
    except (TypeError, ValueError):
        return False
    return 0 < gap < 450


def note_without_secret(text, secret) -> str:
    """A toast line. A note that contains the password is dropped."""
    msg = str(text or "").strip()
    if not msg:
        return ""
    if secret and str(secret) in msg:
        return ""
    return msg[:80]


def listen_plan(house):
    """LISTENING <-> PAUSED. Voice off stays Away or Alert and does not post."""
    import house_wall_ascii_render as R

    house = house if isinstance(house, dict) else {}
    mood = R.mood_of(house)
    if mood not in ("attending", "speaking", "paused"):
        return {"kind": "skip", "log": "mode: not armed (%s)" % mood}
    sess = bool((house.get("hear") or {}).get("session_open"))
    return {
        "kind": "hear",
        "action": "voice_pause" if sess else "voice_listen",
        "hear": {"session_open": (not sess), "paused": bool(sess)},
        "log": "mode: %s" % ("Paused" if sess else "Listening"),
    }


def hold_plan(house):
    """HOLD under Listening. Arming it with no session does nothing."""
    house = house if isinstance(house, dict) else {}
    hear = house.get("hear") or {}
    cur = bool(hear.get("comms_hold"))
    sess = bool(hear.get("session_open"))
    if not cur and not sess:
        return {"kind": "skip", "log": "comms_hold: ignored (no session)"}
    on = not cur
    return {
        "kind": "hear",
        "action": "voice_hold_on" if on else "voice_hold_off",
        "hear": {"comms_hold": on},
        "log": "comms_hold: %s" % ("on" if on else "off"),
    }


def secure_plan(house, presence, on_house):
    """The Tk Secure click, as a plan. No password, no note file, no lamp post.

    The house always visits. A pack whose camera cannot turn does not.
    """
    import house_wall_ascii_render as R

    offer = R.secure_offer(house, presence)
    lamp = R.secure_state(house, presence)
    if offer and offer.get("ok") is False and not on_house and lamp != "sage":
        if offer.get("hide"):
            return {
                "kind": "security",
                "log": "secure: no Secure on this camera - the Security toggle",
            }
        why = str(offer.get("why") or "Secure needs a camera that can turn to the door.")
        return {
            "kind": "note",
            "why": why,
            "log": "secure: not offered on this camera (%s)" % (offer.get("kind") or "?"),
        }
    plan = {
        "kind": "visit",
        "action": "visit_click",
        "log": "secure click -> visit_click",
    }
    if not on_house and lamp == "sage":
        sec = (house or {}).get("security") if isinstance((house or {}).get("security"), dict) else {}
        if sec.get("lock"):
            import crissa_home
            ask = crissa_home.ask_line(sec)             # the one rule: nothing while the first read already authorises
            if ask:
                plan["ask"] = ask

    return plan


# THE BOARD CHIP NEEDS KREW (2026-12-04, his words, one word left out: "There is no Board unless ... krew pack installed ... People don't
# like buttons that have no effect"). The sign is the kit's own: GET <player>/v1/menu says krew is absent in its
# `unavailable` list (id "krew") or by an empty Krew place with a reason. Read at start and at most every 30 s, off the
# paint loop. Unknown (the player does not answer) keeps the last answer; before any answer the chip is drawn as it was.
# Kill HOUSE_WALL_CHIP_PRESENCE=0 = the chips as before.
CHIP_PRESENCE_S = 30.0


def chip_presence_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_CHIP_PRESENCE", "1")).strip().lower() not in ("0", "off", "false", "no")


def krew_present_in(view):
    """True / False from a player's menu view, None when the view does not say. Pure."""
    if not isinstance(view, dict) or not view:
        return None
    for x in view.get("unavailable") or []:
        if isinstance(x, dict) and str(x.get("id") or "") == "krew":
            return False
    k = view.get("krew")
    if isinstance(k, dict):
        if k.get("why") and not k.get("url"):
            return False
        return True
    return None


def hidden_chips(krew) -> set:
    """The log chips not offered. Board is krew's tape; Room and Tools read the kit's own chat and stay."""
    return {"log_board"} if krew is False else set()


class ChipPresence:
    """Holds the krew answer and refreshes it at most every CHIP_PRESENCE_S seconds on its own thread."""

    def __init__(self, fetch, period: float = CHIP_PRESENCE_S, env=None):
        self.fetch = fetch
        self.period = float(period)
        self.on = chip_presence_on(env)
        self.krew = None
        self.last = None
        self.busy = False

    def hidden(self) -> set:
        return hidden_chips(self.krew) if self.on else set()

    def _run(self):
        try:
            got = krew_present_in(self.fetch())
            if got is not None:
                self.krew = got
        except Exception:  # noqa: BLE001  the player does not answer: keep the last answer
            pass
        finally:
            self.busy = False

    def tick(self, now: float, sync: bool = False) -> set:
        if self.on and not self.busy and (self.last is None or now - self.last >= self.period):
            self.last = now
            self.busy = True
            if sync:
                self._run()
            else:
                threading.Thread(target=self._run, daemon=True, name="wall-chip-presence").start()
        return self.hidden()


def decide_click(name, pref, which, frame_mode):
    """What one chrome click changes. The Tk on_click is nested; this is the
    same pref write for the corner dials and the clicks that hide a corner.
    """
    import house_wall_ascii as wall

    pref = pref or {}
    import house_wall_ascii_render as _R
    if name in _R.HIDE_HUD:
        return {"kind": "skip"}
    if not name or name in wall.HIT_SURFACES:
        return {"kind": "skip"}
    folds = {
        "pip_fold": "pip_bar",
        "ft_fold": "ft_bar",
        "oracle_fold": "oracle_dot",
        "vitals_fold": "vitals_folded",
    }
    if name in folds:
        key = folds[name]
        return {"kind": "pref", "partial": {key: not bool(pref.get(key))}}
    if name == "blur":
        blur, fade = wall.ft_veil_next(bool(pref.get("blur")), bool(pref.get("ft_fade")))
        return {"kind": "pref", "partial": {"blur": blur, "ft_fade": fade}}
    if name == "ft_mode":
        mode = "room" if pref.get("ft_mode") != "room" else "ft"
        return {"kind": "pref", "partial": {"ft_mode": mode}}
    if name in ("ar_zoom_lo", "ar_zoom_hi") and frame_mode == "whole":
        import wall_frame
        step = wall_frame.ZOOM_STEP if name == "ar_zoom_hi" else -wall_frame.ZOOM_STEP
        try:
            cur = float(pref.get("frame_zoom", 1.0))
        except (TypeError, ValueError):
            cur = 1.0
        return {"kind": "pref", "partial": {"frame_zoom": wall_frame.clamp_zoom(cur + step)}}
    if name in ("ar_zoom_lo", "ar_zoom_hi", "ar"):
        return {"kind": "action", "name": name}
    if name == "wall_off":
        return {"kind": "wallpaper"}
    if name in ("camera", "ft"):
        return {"kind": "big", "which": None if which == name else name}
    if name in ("cam_l", "cam_r", "cam_u", "cam_d", "cam_home"):
        return {"kind": "aim", "name": name}
    if name.endswith("_lo") or name.endswith("_hi"):
        key = name[:-3]
        if key.startswith("adv_"):
            key = key[4:]
        if key in ("density", "brightness", "ft_size"):
            return {"kind": "dial", "key": key, "direction": -1 if name.endswith("_lo") else 1}
    if name in ("log_board", "log_room", "log_tools"):
        return {"kind": "pref", "partial": {name: not bool(pref.get(name, True))}}
    if name in ("mode", "comms_hold"):
        return {"kind": "hear", "name": name}
    if name == "secure":
        return {"kind": "secure"}
    return {"kind": "skip"}


def post_glass(partial: dict, optimistic: bool = True) -> None:
    """Shared-key write, then the house record. Same end as the Tk wall's
    poster. The house poll lays the record back over the file.

    The veil is not painted ahead of that record. Blur and Fade were drawn
    the moment of the click, the post did not land, and the next poll put
    the solid picture back, so the render flashed into Fade.
    """
    import house_wall_ascii as wall
    import crissa_egress

    if optimistic:
        wall._glass_merge(partial)

    def _go():
        try:
            req = urllib_request(wall.HOUSE, partial)
            with crissa_egress.urlopen(req, 4.0, "glass prefs") as r:
                rec = json.loads(r.read().decode() or "{}")
            if isinstance(rec, dict) and rec.get("rev"):
                wall._glass_swap(rec, newer_only=True)
        except Exception as e:  # noqa: BLE001
            wall.log("qt glass: prefs post failed: %s" % type(e).__name__)
            if not optimistic:
                wall.log("qt glass: veil left as the record has it")
        finally:
            if optimistic:
                wall._glass_done()

    threading.Thread(target=_go, daemon=True).start()


def urllib_request(url, body, path="/v1/glass-prefs"):
    import urllib.request
    return urllib.request.Request(
        "%s%s" % (url, path),
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )


def post_action(name, payload=None, top=None, timeout=8.0, on_done=None) -> None:
    import house_wall_ascii as wall
    import crissa_egress

    body = {"action": name}
    if payload:
        body["payload"] = payload
    if top:
        body.update(top)

    def _go():
        out = None
        try:
            req = urllib_request(wall.HOUSE, body, path="/v1/action")
            with crissa_egress.urlopen(req, float(timeout), "the Wall") as r:
                raw = r.read()
            if on_done is not None:
                try:
                    parsed = json.loads(raw.decode() or "{}")
                except Exception:  # noqa: BLE001
                    parsed = None
                out = parsed if isinstance(parsed, dict) else None
        except Exception as e:  # noqa: BLE001
            wall.log("qt glass: action %s failed: %s" % (name, type(e).__name__))
            out = None
        if on_done is None:
            return
        try:
            on_done(out)
        except Exception as e:  # noqa: BLE001
            wall.log("qt glass: action %s failed: %s" % (name, type(e).__name__))

    threading.Thread(target=_go, daemon=True).start()


class Corner:
    """Pointer, enlarge, and the hit boxes for this glass. Qt only."""

    def __init__(self):
        self.ptr = None
        self.ptr_at = 0.0
        self.until = time.time() + 8.0
        self.which = None
        self.hits = {}
        self.picture_hits = {}
        self.size = None
        self.wallpaper = True
        self.tile = None                # the small render window's host (wall_qt_tile), set at attach
        self.state = "home"             # HOME | BLACK | FACE (wall_qt_black), only moved when black_modes_on()
        self.black = None               # the black modes' host (wall_qt_black), set at attach
        self.lock = threading.Lock()
        self.gate_name = None
        self.gate_t = 0.0
        self.secure_xt = 0
        self.secure_hold_xt = 0

    def pointer(self):
        import house_wall_ascii as wall
        if self.ptr is not None and (time.time() - self.ptr_at) < wall.PTR_HOLD_S:
            return self.ptr
        return None

    def showing(self, now=None):
        now = time.time() if now is None else now
        return now < self.until

    def wake(self, x, y):
        import house_wall_ascii as wall
        self.ptr = (float(x), float(y))
        self.ptr_at = time.time()
        self.until = self.ptr_at + wall.CHROME_IDLE_S

    def clear_ptr(self):
        self.ptr = None

    def hold_if_hover(self, now):
        """A pointer resting on a control keeps the row up, as the Tk wall does."""
        import house_wall_ascii as wall
        import house_wall_ascii_render as R
        ptr = self.pointer()
        if ptr is None or now < self.until:
            return
        with self.lock:
            boxes = list(self.hits.values())
        if any(R._inside(ptr, box) for box in boxes):
            self.until = now + wall.CHROME_IDLE_S

    def press(self, st, x, y, ts=None):
        import house_wall_ascii as wall
        import house_wall_prefs as prefs
        import wall_frame
        import crissa_home

        now = time.time()
        showing = self.showing(now)
        try:
            with self.lock:
                hits = dict(self.hits)
                tiles = dict(self.picture_hits)
            pref = wall._prefs()
            # The dial map can still name the corner thumbnail. The opened
            # window is the box on the glass, and a click there closes it.
            box = ft_click_box(pref, self.which, self.size)
            if box is not None:
                hits["ft"] = box
                tiles["ft"] = box
            # the log's hold (lib/wall_qt_say): a press on the log with no named target under it is the log's
            over = dict(tiles)
            over.update(hits)
            named = wall.pick_hit(over, float(x), float(y))
            if (not named or named in wall.HIT_SURFACES) and _say_log("press", x, y):
                self.wake(x, y)
                wall.log("qt glass: the log %s" % ("held" if _say_held() else "let go"))   # (a second press shows 'held' until its let-go)
                return
            if not showing:
                name = wall.pick_hit(tiles, float(x), float(y))
                if name not in LIVE_CLICKS:
                    self.wake(x, y)
                    wall.log("qt glass: click woke the dials")
                    return
                self.wake(x, y)
            else:
                self.wake(x, y)
                # The chip is on the picture before this dial layer has a box.
                boxes = dict(tiles)
                boxes.update(hits)
                name = wall.pick_hit(boxes, float(x), float(y))
            if not name or name in wall.HIT_SURFACES:
                return
            if name == "ft" and uniform_open(self, pref):
                return                  # her opened render is the uniform panel: its CORNER key is the way back
            # Secure's second press is the hold. The 450 ms gate would eat it.
            if name == "secure":
                self._secure_click(st, x, y, ts)
                return
            if name != "secure" and name == self.gate_name and (now - self.gate_t) < 0.45:
                return
            self.gate_name = name
            self.gate_t = now
            self.run_click(st, name, pref)
        except Exception as e:  # noqa: BLE001
            wall.log(("qt glass: click failed (%s: %s)" % (type(e).__name__, e))[:160])

    def run_click(self, st, name, pref=None):
        """What a named click does. The glass's own press and the small window's strip both end here."""
        import house_wall_ascii as wall
        import house_wall_prefs as prefs
        import wall_frame
        import crissa_home

        if pref is None:
            pref = wall._prefs()
        decision = decide_click(name, pref, self.which, wall_frame.mode())
        kind = decision.get("kind")
        wall.log("qt glass: click -> %s" % name)
        picture = False
        if kind == "pref" and _say_fold_click(decision["partial"]):
            wall.log("qt glass: %s in the text session only (his saved prefs untouched)" % sorted(decision["partial"]))
            return
        if kind == "pref":
            partial = decision["partial"]
            # Fade paints only when the record keeps it. Saving it first
            # flashed the render, then the poll restored the old record.
            if "blur" in partial or "ft_fade" in partial:
                post_glass(partial, optimistic=False)
            else:
                merged = dict(pref)
                merged.update(partial)
                prefs.save(merged)
                post_glass(partial)
                picture = True
        elif kind == "dial":
            step = {
                "density": prefs.DENSITY_STEP,
                "brightness": prefs.BRIGHT_STEP,
                "ft_size": prefs.SIZE_STEP,
            }[decision["key"]]
            delta = -step if decision["direction"] < 0 else step
            out = prefs.nudge(
                decision["key"], delta,
                base=None if crissa_home.is_house() else pref,
            )
            post_glass({decision["key"]: out[decision["key"]]})
            picture = True
        elif kind == "big":
            self.which = decision.get("which")
            picture = True
            wall.log("qt glass: %s %s" % (name, "open" if self.which else "closed"))
        elif kind == "wallpaper":
            if self.black is not None and black_modes_on():
                self.black.press("wall")
                picture = True
            elif self.tile is not None and tile_mode_on():
                self.tile.toggle()
                picture = True
            else:
                self.wallpaper = not self.wallpaper
                picture = True
                wall.log("qt glass: %s" % (
                    "wallpaper on" if self.wallpaper else "render only, no wallpaper"))
        elif kind == "action":
            self._action(st, name)
        elif kind == "aim":
            self._aim(name)
        elif kind == "hear":
            self._hear_click(st, name)
        if picture and st is not None:
            st.frame_event.set()

    def _action(self, st, name):
        if name == "ar" and st is not None:
            with st.lock:
                house = st.house if isinstance(st.house, dict) else None
                scr = (house or {}).get("screen") or {}
                on = not bool(scr.get("crissa_hole")) if isinstance(scr, dict) else True
                if isinstance(house, dict):
                    house.setdefault("screen", {})["crissa_hole"] = on
            post_action("crissa_hole_on" if on else "crissa_hole_off")
            return
        if name in ("ar_zoom_lo", "ar_zoom_hi") and st is not None:
            with st.lock:
                scr = ((st.house or {}).get("screen") or {}) if isinstance(st.house, dict) else {}
                try:
                    z = float(scr.get("fov_zoom_crissa") or 1.0) if isinstance(scr, dict) else 1.0
                except (TypeError, ValueError):
                    z = 1.0
            z = z + (0.25 if name == "ar_zoom_hi" else -0.25)
            z = max(0.25, min(4.0, round(z * 100) / 100.0))
            post_action("fov_zoom", top={"value": z})

    def _aim(self, name):
        step = 3.0
        moves = {"cam_l": (-step, 0.0), "cam_r": (step, 0.0), "cam_u": (0.0, step), "cam_d": (0.0, -step)}
        if name == "cam_home":
            post_action("camera_aim", {"op": "home"})
            return
        dx, dy = moves.get(name, (0.0, 0.0))
        post_action("camera_aim", {"op": "nudge", "dx": dx, "dy": dy})

    def _toast(self, st, text, ttl=5.0):
        msg = str(text or "").strip()[:80]
        if not msg or st is None:
            return
        with st.lock:
            st.toast_text = msg
            st.toast_until = time.time() + max(0.4, float(ttl))
        try:
            st.frame_event.set()
        except Exception:  # noqa: BLE001
            pass

    def _hear_click(self, st, name):
        import house_wall_ascii as wall

        house = {}
        if st is not None:
            with st.lock:
                src = st.house if isinstance(getattr(st, "house", None), dict) else {}
                house = {
                    "voice": dict(src.get("voice") or {}),
                    "hear": dict(src.get("hear") or {}),
                    "screen": dict(src.get("screen") or {}),
                }
        plan = listen_plan(house) if name == "mode" else hold_plan(house)
        if plan.get("kind") != "hear":
            if plan.get("log"):
                wall.log(plan["log"])
            return
        action = plan["action"]
        hear = dict(plan.get("hear") or {})
        log_line = plan.get("log") or ""

        def done(out):
            if isinstance(out, dict) and out.get("ok"):
                if st is not None and hear:
                    with st.lock:
                        if isinstance(st.house, dict):
                            st.house.setdefault("hear", {}).update(hear)
                    try:
                        st.frame_event.set()
                    except Exception:  # noqa: BLE001
                        pass
                if log_line:
                    wall.log(log_line)
                return
            wall.log("qt glass: %s refused" % action)
            note = ""
            if isinstance(out, dict):
                note = note_without_secret(
                    out.get("note") or out.get("error") or out.get("msg") or "",
                    None,
                )
            if not note and out is None:
                note = "Could not %s" % action.replace("_", " ")
            if note:
                self._toast(st, note)

        post_action(action, timeout=ACTION_SLOW, on_done=done)

    def secure_second(self, st, x, y, ts):
        """Qt sends the second press of a double as its own event."""
        import house_wall_ascii as wall

        showing = self.showing()
        with self.lock:
            hits = dict(self.hits)
            tiles = dict(self.picture_hits)
        box = ft_click_box(wall._prefs(), self.which, self.size)
        if box is not None:
            hits["ft"] = box
            tiles["ft"] = box
        boxes = dict(tiles)
        if showing:
            boxes.update(hits)
        name = wall.pick_hit(boxes, float(x), float(y))
        if name != "secure":
            return
        self._secure_click(st, x, y, ts, force_double=True)

    def _secure_click(self, st, x, y, ts, force_double=False):
        import house_wall_ascii as wall
        import crissa_home

        try:
            now_ms = int(ts if ts is not None else time.time() * 1000)
        except (TypeError, ValueError):
            now_ms = int(time.time() * 1000)
        prev = int(self.secure_xt or 0)
        self.secure_xt = now_ms
        double = bool(force_double) or secure_is_double(prev, now_ms)
        if double:
            if secure_is_double(self.secure_hold_xt, now_ms):
                return
            self.secure_hold_xt = now_ms
            wall.log("secure: double (%s ms)" % (now_ms - prev))
            self._secure_hold(st)
            return
        house = {}
        presence = {}
        if st is not None:
            with st.lock:
                src = st.house if isinstance(getattr(st, "house", None), dict) else {}
                pres = st.presence if isinstance(getattr(st, "presence", None), dict) else {}
                house = dict(src)
                presence = dict(pres)
        plan = secure_plan(house, presence, crissa_home.is_house())
        if plan.get("log"):
            wall.log(plan["log"])
        if plan.get("kind") == "note":
            self._toast(st, plan.get("why") or "")
            return
        if plan.get("kind") != "visit":
            return
        if plan.get("ask"):
            self._toast(st, plan["ask"])

        def done(out):
            self._visit_done(st, out, None, held=False)

        post_action("visit_click", timeout=ACTION_SLOW, on_done=done)

    def _secure_hold(self, st):
        import house_wall_ascii as wall
        import wall_backend as B

        wall.log("secure double-click -> hold dialog")

        def ask():
            pw = B.password_dialog(
                "Hold Secure",
                "Account password — holds Secure until the next click",
            )
            if not pw:
                wall.log("hold dialog cancelled")
                return

            def done(out, secret=pw):
                self._visit_done(st, out, secret, held=True)

            post_action(
                "visit_hold",
                {"op": "hold", "password": pw},
                timeout=ACTION_SLOW,
                on_done=done,
            )

        threading.Thread(target=ask, daemon=True).start()

    def _visit_done(self, st, out, secret, held=False):
        import house_wall_ascii as wall

        if not isinstance(out, dict):
            wall.log("qt glass: no answer")
            self._toast(st, "Could not reach the house")
            return
        if out.get("ok") is False:
            note = note_without_secret(
                out.get("note") or out.get("error") or out.get("msg") or "",
                secret,
            )
            if note:
                self._toast(st, note)
            wall.log("qt glass: refused")
            return
        result = out.get("result") if isinstance(out.get("result"), dict) else {}
        if result.get("face") == "refused":
            err = note_without_secret(
                result.get("error") or "I couldn't see your face at the camera, so nothing changed.",
                secret,
            )
            self._toast(st, err or "I couldn't see your face at the camera, so nothing changed.")
        if held:
            if result.get("held"):
                wall.log("secure HELD (keyboard)")
            else:
                err = note_without_secret(result.get("error") or "", secret)
                wall.log("hold refused")
                if err:
                    self._toast(st, err)
            return
        lamp = result.get("visit_lamp") or result.get("color")
        wall.log("visit_click -> %s" % (lamp if lamp else "answered"))


def _write_mark(win, painted: bool) -> None:
    path = os.environ.get("HOUSE_WALL_QT_MARK", "").strip()
    if not path:
        return
    body = {
        "painted": bool(painted),
        "platform": getattr(win, "platform", ""),
        "pin": getattr(win, "_ewmh_type", ""),
        "mode": getattr(win, "mode", ""),
        "w": int(getattr(win, "W", 0) or 0),
        "h": int(getattr(win, "H", 0) or 0),
        "frame": _FRAME.get("name") or "",
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(body, f)
    os.replace(tmp, path)


def _idle_marks(st, period: float = 0.5) -> None:
    """Input anywhere on this desktop marks the glass watched (the Tk glass's idle monitor, wall_backend.idle_ms)."""
    import house_wall_ascii as wall
    import wall_backend as B
    last = None
    while not st.stop.is_set():
        try:
            ms = B.idle_ms()
        except Exception:  # noqa: BLE001
            ms = None
        if ms is None:
            return                              # no idle monitor here: only this window's own events mark input
        if last is not None and ms < last:
            wall.mark_input()
        last = ms
        st.stop.wait(period)


class _Speed:
    """HOUSE_WALL_QT_SPEED_LOG (default on; 0 = no line): one 'qt glass speed' line every 8 s, the Tk glass's 'speed'
    line for this glass: pictures painted a second, the time to make each (film child + soften + tile), and the canary's
    lag. Read by the scratch-Wall bench (her drawn rate while she speaks)."""

    def __init__(self, period: float = 8.0):
        self.period = period
        self.lock = threading.Lock()
        self.made: list = []
        self.parts: dict = {}
        self.painted = 0
        self.lags: list = []
        self.t0 = time.time()
        self.on = not _off("HOUSE_WALL_QT_SPEED_LOG")
        # the Tk glass's heartbeat line, same shape, so the record test's reader works on this glass: 'ok frames=N (x/s)
        # frame_no=F stale=B' every 60 s. Kill HOUSE_WALL_QT_OK_LOG=0.
        self.ok_on = not _off("HOUSE_WALL_QT_OK_LOG")
        self.ok_frames = 0
        self.ok_t0 = time.time()
        self.tile_only = 0                  # (b30) pictures that redrew only her render tile (HOUSE_WALL_QT_TILE_ONLY_REPEAT)
        # THE CACHE LINE (b30, 12-17): the Tk glass's 'ascii cache:' line, lost on this glass. 12-17 06:45 his glass's film
        # step went 4.4 -> 18-50 ms after the drawn head's and the brain's restarts squeezed memory (36 GB swap); a
        # Wall restart cured it, and the lap line could not say why: its 'memory' counts a bytes hit (the JPEG known:
        # no decode) and a grid hit (decode + grid, then found) alike. This line splits them, with the film child's own
        # time for each, and the cache's held / cap / evicted / refused and unpack times. Report only.
        # Kill HOUSE_WALL_QT_CACHE_LOG=0.
        self.cache_on = not _off("HOUSE_WALL_QT_CACHE_LOG")
        self.hows: dict = {}                # how -> [count, [child ms]]
        self.cache_stats = None
        self.cache_prev = None              # the counts at the last line: the line says what moved since

    def note_film(self, how, child_ms, stats) -> None:
        """One film-child answer: how it was drawn (bytes / grid / region / disk / full / today), its own time, and
        the cache's running counts from that reply."""
        if not (self.on and self.cache_on):
            return
        with self.lock:
            h = self.hows.setdefault(str(how or "today"), [0, []])
            h[0] += 1
            if isinstance(child_ms, (int, float)):
                h[1].append(float(child_ms))
            if isinstance(stats, dict):
                self.cache_stats = stats

    def cache_line(self, hows: dict, cs, prev, dt: float) -> str | None:
        """The 'ascii cache:' line (pure: the tests read it). None when nothing was asked of the film child."""
        if not hows:
            return None

        def med(v):
            v = sorted(v)
            return v[len(v) // 2] if v else 0.0
        parts = " ".join("%s=%d/%.1fms" % (k, n, med(ms)) for k, (n, ms) in sorted(hows.items()))
        line = "ascii cache: %s in %.0fs" % (parts, dt)
        if isinstance(cs, dict):
            moved = ""
            if isinstance(prev, dict):
                moved = " evicted+%d refused+%d kept+%d" % tuple(
                    int(cs.get(k, 0) or 0) - int(prev.get(k, 0) or 0) for k in ("evicted", "refused", "kept"))
            line += " held=%.0fMB of %.0fMB pictures=%d%s" % (
                (cs.get("bytes_held") or 0) / 2 ** 20, (cs.get("cap") or 0) / 2 ** 20, cs.get("pictures") or 0, moved)
            z = cs.get("zmem")
            if isinstance(z, dict):
                line += " unpack=%.1f/%.1fms raw=%d behind=%d" % (
                    z.get("unpack_p50") or 0.0, z.get("unpack_p90") or 0.0, z.get("raw") or 0, z.get("behind") or 0)
            if cs.get("rss"):
                line += " rss=%.0fMB" % (cs["rss"] / 2 ** 20)
            if cs.get("over") is not None:
                line += " over=%.0fMB" % (cs["over"] / 2 ** 20)
            if cs.get("dead"):
                line += " OFF: %s" % cs["dead"]
        return line

    def note_tile_only(self) -> None:
        if self.on:
            with self.lock:
                self.tile_only += 1

    def make(self, ms: float, **parts) -> None:
        if self.on:
            with self.lock:
                self.made.append(ms)
                for k, v in parts.items():
                    self.parts.setdefault(k, []).append(v)

    def ok_line(self, st, now: float, every: float = 60.0) -> None:
        """The Tk glass's 'ok frames=... (x/s) frame_no=... stale=...' line, written from this glass's paints."""
        if not self.ok_on:
            return
        self.ok_frames += 1
        if now - self.ok_t0 < every:
            return
        import house_wall_ascii as wall
        try:
            with st.lock:
                fno = st.frame_no
            stale = st.stale()
        except Exception:  # noqa: BLE001
            fno, stale = 0, False
        n, dt = self.ok_frames, now - self.ok_t0
        self.ok_frames, self.ok_t0 = 0, now
        wall.log("ok frames=%d (%.1f/s) frame_no=%s stale=%s" % (n, n / dt, fno, stale))

    def paint(self, lag, st=None, now=None) -> None:
        if st is not None:
            self.ok_line(st, time.time() if now is None else now)
        if not self.on:
            return
        import house_wall_ascii as wall
        now = time.time()
        with self.lock:
            self.painted += 1
            if lag is not None:
                self.lags.append(lag)
            if now - self.t0 < self.period:
                return
            dt, made, n, lags = now - self.t0, sorted(self.made), self.painted, sorted(self.lags)
            parts = {k: sorted(v) for k, v in self.parts.items()}
            tonly, self.tile_only = self.tile_only, 0
            self.made, self.parts, self.painted, self.lags, self.t0 = [], {}, 0, [], now
            hows, cs, prev = self.hows, self.cache_stats, self.cache_prev
            self.hows = {}
            if cs is not None:
                self.cache_prev = dict(cs)

        def q(v, f):
            return v[min(len(v) - 1, int(f * len(v)))] if v else 0.0
        wall.log("qt glass speed: drawn=%.1f/s made=%d make=%.1fms p90=%.1fms lag=%.0fms in %.0fs%s%s"
                 % (n / dt, len(made), q(made, 0.5), q(made, 0.9), q(lags, 0.5), dt,
                    "".join(" %s=%.1fms" % (k, q(v, 0.5)) for k, v in sorted(parts.items())),
                    (" tile_only=%d" % tonly) if tonly else ""))
        if self.cache_on:
            try:
                cl = self.cache_line(hows, cs, prev, dt)
            except Exception:  # noqa: BLE001 - a report line never stops the glass
                cl = None
            if cl:
                wall.log(cl)


SPEED = _Speed()


class _FilmHeal:
    """THE FILM HEAL (b30, 12-17; HOUSE_WALL_QT_FILM_HEAL: report (default) | 1 | 0). 12-17 06:45 the drawn head's and the
    brain's restarts squeezed memory and the film child's cache stayed on its slow GRID path (a picture found only after
    the JPEG's decode and its grid: 16-29 ms) instead of its BYTES path (3-5 ms) until the Wall was restarted at 07:2x.
    The cache lives in the film child, so a fresh child cures it (the disk tier refills it in a lap). STUCK = over
    WINDOW_S, at least MIN_ANSWERS answers, GRID_SHARE or more of them grid hits, while fewer than KEPT_SHARE of them
    were new pictures kept (a clip's first lap is also grid hits, but it keeps what it draws). report: one line, nothing
    done; 1: the film child is renewed; at most once per COOL_S. 0: off."""
    WINDOW_S = 120.0
    MIN_ANSWERS = 60
    GRID_SHARE = 0.5
    KEPT_SHARE = 0.1
    COOL_S = 600.0

    def __init__(self, env=None):
        e = os.environ if env is None else env
        v = str(e.get("HOUSE_WALL_QT_FILM_HEAL", "report")).strip().lower()
        self.mode = "off" if v in ("0", "off", "false", "no") else ("on" if v in ("1", "on", "true", "yes") else "report")
        self.rows: collections.deque = collections.deque()    # (t, grid?, kept so far)
        self.last_fired = -1e18

    def verdict(self, now: float):
        """(stuck, why) over the window; pure on the rows (the tests read it)."""
        while self.rows and now - self.rows[0][0] > self.WINDOW_S:
            self.rows.popleft()
        n = len(self.rows)
        if n < self.MIN_ANSWERS or now - self.rows[0][0] < self.WINDOW_S * 0.9:
            return False, ""
        grid = sum(1 for r in self.rows if r[1])
        kept = (self.rows[-1][2] - self.rows[0][2]) if self.rows[-1][2] is not None and self.rows[0][2] is not None \
            else None
        if grid < self.GRID_SHARE * n or (kept is not None and kept >= self.KEPT_SHARE * n):
            return False, ""
        return True, ("stuck on the grid path: %d of %d answers in %.0f s were grid hits, %s new pictures kept"
                      % (grid, n, now - self.rows[0][0], "no" if not kept else str(kept)))

    def note(self, film, how, stats, now: float | None = None, log=None) -> str | None:
        """One film answer. Returns the line written, if any."""
        if self.mode == "off":
            return None
        now = time.monotonic() if now is None else now
        kept = stats.get("kept") if isinstance(stats, dict) else None
        self.rows.append((now, how == "grid", kept))
        if now - self.last_fired < self.COOL_S:
            return None
        stuck, why = self.verdict(now)
        if not stuck:
            return None
        self.last_fired = now
        self.rows.clear()
        if self.mode == "on" and film is not None and hasattr(film, "renew"):
            line = "film heal: the film child is renewed (%s)" % why
            film.renew("renewed by the film heal")
        else:
            line = "film heal: would renew the film child (%s; report only: HOUSE_WALL_QT_FILM_HEAL=1 acts)" % why
        if log is None:
            import house_wall_ascii as wall
            log = wall.log
        log(line)
        return line


HEAL = _FilmHeal()


def finish_thread_on() -> bool:
    """HOUSE_WALL_QT_FINISH_THREAD (12-03, build 25; default on; 0 = soften and tile on the film thread, as the glass he
    passed): the glyph-row soften (~7.5 ms) and her render tile (~5 ms) run on a thread of their own while the film child
    makes the next picture. Measured on a scratch Wall at 3440x1440 while she speaks: the film alone 29.5 ms, the whole
    serial make 42.7 ms (23.0 drawn a second against Tk's 27.9)."""
    return not _off("HOUSE_WALL_QT_FINISH_THREAD")


def kit_feed_on() -> bool:
    """HOUSE_WALL_QT_KIT_FEED (build 24, default on; 0 = the 12-02 house glass's film call byte for byte): the Qt film
    thread asks the film child what the Tk glass asks (her drawn square, the mouth box, the clip, the exposure rule, the
    quiet test, the agent dim, the cache's fallback), drains the reader's queue oldest first ('the glass must show every
    semiframe'), counts the ASCII cache's laps, stamps each picture for the glass canary, and runs the idle rest."""
    return not _off("HOUSE_WALL_QT_KIT_FEED")


def _take(st, kit: bool):
    """(jpeg, stamp, mouth, clip, head, distinct, more): the next picture. Kit feed + the reader's queue on: the oldest
    picture not drawn yet (too late ones dropped, as Tk does); else the newest."""
    import house_wall_ascii as wall
    with st.lock:
        distinct = list(st.distinct_at)
        if kit and wall._film_queue_on() and st.fifo:
            now = time.time()
            while wall.FILM_QUEUE_LAG_S and len(st.fifo) > 1 and now - st.fifo[0][2] > wall.FILM_QUEUE_LAG_S:
                st.fifo.popleft()
            jpeg, stamp, _at, mouth, clip, head = st.fifo.popleft()
            return jpeg, stamp, mouth, clip, head, distinct, bool(st.fifo)
        if kit and not wall._film_queue_on():
            st.fifo.clear()
        return st.frame, st.frame_stamp, st.frame_mouth, st.frame_clip, st.frame_head, distinct, False


def _render(st, q: queue.Queue, W: int, H: int, chrome=None) -> None:
    """One whole ASCII frame per new picture. The Tk worker stays where it is.

    A dial or a hide click changes the tile without a new JPEG. That key is
    read before the equal-picture skip, and the enlarged render tile is the
    same frame with ft_big set.
    """
    import house_wall_ascii as wall
    import house_wall_ascii_render as R
    import wall_film_proc

    film = None
    if wall_film_proc.enabled():
        try:
            film = wall_film_proc.FilmProcess(W, H, log=wall.log, feed=wall.FEED)
        except Exception as e:  # noqa: BLE001
            wall.log("qt glass: film process off (%s)" % type(e).__name__)
    geom = None
    last_pref = None
    last_jpeg = None
    last_key = None
    last_wbucket = None
    present_period = 1.0 / 24.0
    last_present = 0.0
    logged_frame = False
    kit = kit_feed_on()
    tile_only = repeat_tile_only_on()                       # HOUSE_WALL_QT_TILE_ONLY_REPEAT (b30)
    last_clip_at = None
    last_whole_at = 0.0
    more = False
    ac = {"engaged": False}
    lap = {"clip": None, "last": -1, "n": 0, "t0": 0.0, "mem": 0, "disk": 0, "fresh": 0}
    logged = {"soft": False, "tile": False}
    tiles = _TileCache() if tile_cache_on() else None      # HOUSE_WALL_QT_TILE_CACHE (build 26, A29; 0 = off)
    tile_state = {"failing": False}
    send_clip = film_clip_on()                             # HOUSE_WALL_QT_FILM_CLIP: the non-kit film call names its clip
    qimage_on = finish_qimage_on()                         # HOUSE_WALL_QT_FINISH_QIMAGE (b30): Qt pictures made here

    def _finish(job: dict) -> None:
        """The glyph-row soften and her render tile for one made picture, then the offer to the glass."""
        im = job["im"]
        if job.get("tile_only"):
            _finish_tile_only(job)
            return
        if job["soften"]:
            im = soften_glyph_rows(im)
            if not logged["soft"] and not _off("HOUSE_WALL_QT_ROW_SOFT"):
                logged["soft"] = True
                wall.log("qt glass: glyph-row soften on")
        t_soft = time.time()
        pkt = {"bg": im}
        if job["stamp"]:
            pkt["stamp"] = job["stamp"]         # X-Frame-T: the glass canary's lag, measured at the blit
        pref = job["pref"]
        try:
            # Her portrait on the picture, the same tile the Tk wall paints
            # from this frame. The page calls that tile the render window.
            if black_modes_on() and job.get("state") == "black":
                pkt["ft_hide"] = True           # ALL BLACK: no render tile
            elif not bool(pref.get("ft_bar")):
                # FACE, or her opened render in HOME (uniform)? Read once: the decode below is chosen by the same answer
                face_way = black_modes_on() and (
                    job.get("state") == "face"
                    or (uniform_on() and job.get("state") == "home" and job.get("which") == "ft"))
                # HOUSE_WALL_QT_TILE_CACHE: the corner tile decodes the picture only when it is not kept
                src = job.get("src")
                if src is None:
                    src = R._open(job["jpeg"]) if (tiles is None or face_way) else (job["jpeg"] or None)
                if src is not None and face_way:
                    # FACE, or her opened render in HOME (uniform): her window's own picture, sized by the dial
                    # (up to the whole glass), in its look
                    import wall_qt_black
                    pkt["ft"] = R.with_working_dot(wall_qt_black.face_picture(R, src, W, H, pref, *job.get("face_look", (False, False))), 0)
                elif src is not None:
                    show = opened_ft_prefs(pref, job["which"])
                    if tiles is not None:
                        def _draw(jpeg=job["jpeg"], geom=job["geom"], show=show, img=job.get("src")):
                            pic = img if img is not None else R._open(jpeg)
                            return None if pic is None else R.render_ft(pic, geom, show)
                        got_ft = tiles.get(job["jpeg"], job["geom"], show, _draw)
                        if got_ft is None:
                            raise ValueError("picture not decoded")
                        pkt["ft"] = R.with_working_dot(got_ft, R.FT_SHADOW_M)    # a copy while the dot shows; the kept tile is untouched
                    else:
                        pkt["ft"] = R.with_working_dot(R.render_ft(src, job["geom"], show), R.FT_SHADOW_M)
                    if not logged["tile"]:
                        logged["tile"] = True
                        wall.log("qt glass: her render tile is on the picture")
            else:
                pkt["ft_hide"] = True
            if tiles is not None and tile_state["failing"]:
                tile_state["failing"] = False
                wall.log("qt glass: render tile back")
        except Exception as e:  # noqa: BLE001
            if tiles is None:
                wall.log("qt glass: render tile skipped (%s)" % type(e).__name__)
            elif not tile_state["failing"]:              # HOUSE_WALL_QT_TILE_CACHE: one line per run of failures
                tile_state["failing"] = True
                wall.log("qt glass: render tile skipped (%s); said once until it is back" % type(e).__name__)
        if "ft" in pkt and black_modes_on():
            pkt["ft_for"] = ft_tag(job.get("state"), job.get("which"))   # the pump drops it if the glass has since changed state
        t_end = time.time()
        parts = dict(film=(job["t_film"] - job["t0"]) * 1000.0, finish=(t_end - job["t_film"]) * 1000.0,
                     soften=(t_soft - job["t_film"]) * 1000.0, tile=(t_end - t_soft) * 1000.0)
        if qimage_on:                           # (b30) the screen thread only swaps the picture in
            try:
                import wall_backend as WB
                pkt["bg_q"] = WB.pil_to_qimage_now(pkt["bg"])
                if isinstance(pkt.get("ft"), tuple):
                    pkt["ft_q"] = WB.pil_to_qimage_now(pkt["ft"][0])
            except Exception as e:  # noqa: BLE001 - the screen thread converts as before
                pkt.pop("bg_q", None)
                pkt.pop("ft_q", None)
                if not logged.get("qimage_fail"):
                    logged["qimage_fail"] = True
                    wall.log("qt glass: Qt pictures on the screen thread (%s)" % type(e).__name__)
            parts["qimage"] = (time.time() - t_end) * 1000.0
        SPEED.make((t_end - job["t0"]) * 1000.0, **parts)
        _offer(q, pkt)

    def _finish_tile_only(job: dict) -> None:
        """(HOUSE_WALL_QT_TILE_ONLY_REPEAT) Only her render tile, for a picture whose film frame the glass already shows."""
        pref = job["pref"]
        if (black_modes_on() and job.get("state") == "black") or bool(pref.get("ft_bar")):
            return                              # no tile shown: nothing to redraw
        src = R._open(job["jpeg"])
        if src is None:
            return
        face_way = black_modes_on() and (
            job.get("state") == "face"
            or (uniform_on() and job.get("state") == "home" and job.get("which") == "ft"))
        try:
            if face_way:
                import wall_qt_black
                ft = R.with_working_dot(wall_qt_black.face_picture(R, src, W, H, pref, *job.get("face_look", (False, False))), 0)
            else:
                ft = R.with_working_dot(R.render_ft(src, job["geom"], opened_ft_prefs(pref, job["which"])), R.FT_SHADOW_M)
        except Exception:  # noqa: BLE001 - the next whole picture carries the tile
            return
        pkt = {"ft": ft}
        if black_modes_on():
            pkt["ft_for"] = ft_tag(job.get("state"), job.get("which"))
        if qimage_on and isinstance(ft, tuple):
            try:
                import wall_backend as WB
                pkt["ft_q"] = WB.pil_to_qimage_now(ft[0])
            except Exception:  # noqa: BLE001 - the screen thread converts
                pass
        SPEED.note_tile_only()
        _offer(q, pkt)

    fin = None
    if finish_thread_on():
        fin = queue.Queue(maxsize=1)            # one picture waits at most: order kept, the film thread is held back

        def _finisher() -> None:
            if split_finish_core_on():          # (b30) HOUSE_WALL_QT_SPLIT_FINISH: off the pinned paint core
                got = _pin_frames_sibling_core(name="qt-finish", on=True)
                if got:
                    wall.log("[paint-cores] " + got)
            while True:
                job = fin.get()
                if job is None:
                    return
                try:
                    _finish(job)
                except Exception as e:  # noqa: BLE001
                    wall.log("qt glass: finish skipped (%s)" % type(e).__name__)
        threading.Thread(target=_finisher, daemon=True, name="qt-finish").start()
    if kit:
        wall.log("qt glass: the kit's film feed (her drawn square, mouth box, clip, the queue, laps, canary)")
    try:
        while not st.stop.is_set():
            if not more:
                # the globe breathes on this picture: wake ten times a second while she works (a quiet loop repaints)
                st.frame_event.wait(0.1 if R.working_bucket(time.time()) not in (None, -1) else 0.5)
                st.frame_event.clear()
            if st.stop.is_set():
                break
            t0 = time.time()
            src_img = None                      # this frame's decoded picture, when this process decoded it (fallback)
            if kit:
                jpeg, stamp, f_mouth, f_clip, f_head, distinct, more = _take(st, True)
                R.note_frame(f_head is not None, time.time())   # 12-19: the globe's turn look follows the frame
                with st.lock:
                    quiet_now = not (st.on_air or st.zlevel > 0.02)
            else:
                with st.lock:
                    jpeg = st.frame
                    f_clip = getattr(st, "frame_clip", None) if send_clip else None   # X-Clip of these same bytes
                    distinct = list(st.distinct_at)
            if len(distinct) >= 12 and t0 - distinct[-1] < 2.0:
                span = distinct[-1] - distinct[0]
                if span > 0:
                    present_period = max(1.0 / 60.0, min(1.0 / 12.0, span / (len(distinct) - 1)))
            which = chrome.which if chrome is not None else None
            wallpaper = True if chrome is None else bool(chrome.wallpaper)
            try:
                pref = wall._prefs()
            except Exception:  # noqa: BLE001
                pref = {}
            film_key = (
                which,
                pref.get("density"),
                pref.get("brightness"),
                pref.get("frame_zoom"),
                bool(pref.get("ft_bar")),
                pref.get("ft_mode"),
                bool(pref.get("blur")),
                bool(pref.get("ft_fade")),
                pref.get("ft_size"),
                wallpaper,
                getattr(chrome, "state", "home") if chrome is not None else "home",
                face_look(chrome),
            )
            if not jpeg and wallpaper:
                continue
            # the globe's breath slice, and the Office lamp lit or dark: a change of either repaints a still picture
            wbucket = (R.working_bucket(t0), R.office_lamp_bucket(t0))
            if jpeg == last_jpeg and film_key == last_key and wbucket == last_wbucket:
                continue
            last_wbucket = wbucket
            clip_at = ((f_clip[0], f_clip[1]) if (kit and isinstance(f_clip, tuple) and len(f_clip) >= 2) else None)
            if (tile_only and wallpaper and geom is not None and clip_at is not None and clip_at == last_clip_at
                    and film_key == last_key and last_jpeg is not None and t0 - last_whole_at < REPEAT_WHOLE_S):
                last_jpeg = jpeg                # the same film frame, her face changed: her tile only
                tjob = {"tile_only": True, "im": None, "soften": False, "jpeg": jpeg, "pref": pref, "which": which,
                        "geom": geom, "state": getattr(chrome, "state", "home") if chrome is not None else "home",
                        "face_look": face_look(chrome)}
                if fin is not None:
                    fin.put(tjob)
                else:
                    _finish(tjob)
                continue
            last_clip_at = clip_at
            last_whole_at = t0
            last_jpeg = jpeg
            last_key = film_key
            if not wallpaper:
                from PIL import Image
                im = Image.new("RGBA", (W, H), (0, 0, 0, 255 if black_modes_on() else 0))
                if geom is None or pref != last_pref:
                    last_pref = pref
                    geom = R.Geom(W, H, density=float(pref.get("density") or 1.0))
            else:
                try:
                    frame = picture_frame(pref)
                    if not logged_frame:
                        logged_frame = True
                        if frame is not None and frame[0] == "whole":
                            _FRAME["name"] = "whole"
                            wall.log(
                                "qt glass: whole frame, zoom %.3f, the film keeps its aspect"
                                % frame[1]
                            )
                        else:
                            _FRAME["name"] = "kiosk"
                            wall.log("qt glass: kiosk crop")
                    if geom is None or pref != last_pref:
                        last_pref = pref
                        geom = R.Geom(W, H, density=float(pref.get("density") or 1.0))
                    bright = float(pref.get("brightness") or 0.75)
                    ac_mode = wall._ascii_cache_mode()
                    cache_on = ac_mode == "on"
                    im = None
                    if film is not None and kit:
                        import wall_frame
                        norm = wall._norm_mouth_on()
                        got = film.render_patch(
                            jpeg, geom.density, True, t0,
                            hole_zoom=wall.film_hole_zoom(None, True),
                            brightness=bright * wall.agent_dim(),
                            shift=None,
                            patch_max=0.0,
                            cache=cache_on or (ac_mode == "fallback" and ac["engaged"]),
                            mouth=f_mouth if norm else None,
                            clip=f_clip,
                            quiet=quiet_now,
                            norm=norm,
                            frame=frame,
                            head=f_head if (f_head is not None and wall_frame.head_region_on()) else None,
                        )
                        src_l = wall.LAP_SRC.get(film.how or "today", "fresh") if got is not None else "fresh"
                        if got is not None:
                            SPEED.note_film(film.how, getattr(film, "child_ms", None), getattr(film, "cache_stats", None))
                            try:
                                HEAL.note(film, film.how, getattr(film, "cache_stats", None))
                            except Exception:  # noqa: BLE001 - the heal never stops the film
                                pass
                        wall._lap_count(lap, f_clip, src_l, time.time())
                        if got is not None and got[0] is not None:
                            im = got[0]
                    elif film is not None:
                        got = film.render_patch(
                            jpeg, geom.density, True, t0,
                            hole_zoom=wall.film_hole_zoom(None, True),
                            brightness=bright,
                            shift=None,
                            patch_max=0.0,
                            cache=cache_on,
                            mouth=None,
                            clip=f_clip if not kit else None,
                            quiet=True,
                            norm=None,
                            frame=frame,
                        )
                        if got is not None and got[0] is not None:
                            im = got[0]
                    if im is None:
                        src_img = R._open(jpeg)
                        im = R.render_background(
                            src_img, geom, True, t0,
                            hole_zoom=wall.film_hole_zoom(None, True),
                            brightness=bright,
                            frame=frame,
                        )
                except Exception as e:  # noqa: BLE001
                    wall.log("qt glass: frame skipped (%s)" % type(e).__name__)
                    continue
                if im is None:
                    continue
            job = {"im": im, "soften": bool(wallpaper), "jpeg": jpeg, "src": src_img, "pref": pref, "which": which, "geom": geom,
                   "state": getattr(chrome, "state", "home") if chrome is not None else "home",
                   "face_look": face_look(chrome),
                   "stamp": stamp if (kit and wallpaper) else None, "t0": t0, "t_film": time.time()}
            if fin is not None:
                fin.put(job)                    # the finisher softens and draws the tile while the next film frame is made
            else:
                _finish(job)
            tick = last_present + present_period
            now = time.time()
            if more:
                last_present = now              # a backlog in the reader's queue: no pacing sleep (Tk's rule)
            elif last_present and tick > now and (tick - now) < present_period * 2:
                time.sleep(tick - now)
                last_present = tick
            else:
                last_present = time.time()
    finally:
        if fin is not None:
            fin.put(None)
        if film is not None:
            film.close()


def _dump_hits(chrome) -> None:
    """The real-click drive (scripts/wall-qt-drive.py) reads the hit boxes from here. Off unless
    HOUSE_WALL_QT_HITS names a file; never set on a live glass."""
    path = os.environ.get("HOUSE_WALL_QT_HITS", "").strip()
    if not path:
        return
    try:
        with chrome.lock:
            d = {"hits": {k: list(v) for k, v in chrome.hits.items()},
                 "picture": {k: list(v) for k, v in chrome.picture_hits.items()},
                 "which": chrome.which, "wallpaper": bool(chrome.wallpaper)}
            try:
                import house_wall_ascii as _w
                big = ft_click_box(_w._prefs(), chrome.which, chrome.size)
                d["ft_big"] = list(big) if big else None
            except Exception:  # noqa: BLE001
                d["ft_big"] = None
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def _chrome(st, q: queue.Queue, W: int, H: int, chrome) -> None:
    """Headline, oracle, lamps, and the corner dials, from the same painters.

    The film thread keeps the picture. This one posts the band about once a
    second, and the dials when the pointer, a pref, or a hide state changes.
    Chrome idle posts an empty layer so the old dials leave the glass.
    """
    import math
    import house_wall_ascii as wall
    import house_wall_ascii_render as R
    import wall_frame

    last_hud = 0.0
    gh = None
    last_pref = None

    def _menu_view():
        import crissa_wall_key as _key
        return _key._get(wall.FEED)
    presence = ChipPresence(_menu_view)
    last_sig = None
    said = False
    said_dials = False
    said_wall = False
    said_veil = False
    said_cam = False
    said_cam_miss = False
    said_who = False
    blacked = False
    t_chrome = time.time()
    was_on = False
    empty = None
    field_off = False
    shown = {"lobe": False, "beam": False, "door": False}
    # Speech already past the crossing window stays off the tape. A line still
    # crossing can appear. The roll does not load the older history.
    roll = R.Roll(since=time.time() - R.ROLL_CROSS_S)
    last_roll = 0.0
    said_log = False
    roll_shown = False

    def _paint_roll(house, gh, pref, t0):
        nonlocal last_roll, said_log, roll_shown
        chat = house.get("chat") if isinstance(house, dict) else None
        chat = _say_typed(chat)              # the say bar's typed lines and unspoken replies (lib/wall_qt_say)
        roll.feed(chat, t0)
        held = _say_held()
        due = (t0 - last_roll) >= (1.0 / 40.0 if _say_smooth() else 1.0 / 6.0)   # smooth: the sleep's slices set the pace
        if (roll.lines or held) and due:
            im = _say_paint_roll(roll, gh, t0, pref)
            _offer(q, {"roll": im})
            last_roll = t0
            roll_shown = True
            if not said_log and roll.placed:
                said_log = True
                wall.log("qt glass: the log is on the picture, in front of the oracle")
        elif (not roll.lines) and roll_shown:
            im = _say_paint_roll(roll, gh, t0, pref)
            _offer(q, {"roll": im})
            roll_shown = False
            last_roll = 0.0

    def _sleep_painting(total, house, gh, pref):
        """(HOUSE_WALL_QT_LOG_SMOOTH, 14 Dec) The chrome pass ends in a 0.2 s sleep, so the roll was drawn at most 5 times a
        second whatever the film's rate: a dragged log stepped in chunks. On, the sleep is cut into slices that repaint the
        roll alone: 15 a second while it is live, 30 while it is dragged or flung. Off or nothing to draw = the plain sleep."""
        end = time.time() + total
        while True:
            left = end - time.time()
            if left <= 0:
                return
            active = bool(roll.lines or roll_shown or _say_held())
            if not (_say_smooth() and active and gh is not None):
                time.sleep(left)
                return
            time.sleep(min(left, (1.0 / 30.0) if _say_moving() else (1.0 / 15.0)))
            if time.time() < end:
                try:
                    _paint_roll(house, gh, pref, time.time())
                except Exception as e:  # noqa: BLE001
                    wall.log(("qt glass: log slice skipped (%s)" % type(e).__name__)[:120])
                    time.sleep(max(0.0, end - time.time()))
                    return

    while not st.stop.is_set():
        t0 = time.time()
        try:
            chrome.hold_if_hover(t0)
            hid = presence.tick(t0)
            if hid != R.HIDE_HUD:
                R.HIDE_HUD.clear()
                R.HIDE_HUD.update(hid)
                last_sig = None
                last_hud = 0.0
                wall.log("qt glass: Board chip %s (krew is %s)" % ("hidden" if hid else "back",
                                                                  "not installed" if hid else "installed"))
            on = chrome.showing(t0)
            pref = _say_prefs(wall._prefs())
            if gh is None or pref != last_pref:
                last_pref = pref
                gh = R.Geom(W, H, density=float(pref.get("density") or 1.0))
                last_hud = 0.0
                last_sig = None
            with st.lock:
                house = dict(st.house or {})
                pres = st.presence or {}
                spk = st.speaker or {}
                snd = st.sound or None
                crissa = st.sound_crissa or {}
                level = st.zlevel
                cam = st.camera
                live = st.frame is not None
                toast = ""
                if getattr(st, "toast_until", 0) > t0:
                    toast = str(getattr(st, "toast_text", "") or "")
            if toast:
                house["_wall_toast"] = toast
            if not on and was_on:
                if empty is None:
                    from PIL import Image
                    empty = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                _offer(q, {"chrome": empty})
                with chrome.lock:
                    chrome.hits = {}
                chrome.clear_ptr()
                was_on = False
                last_sig = None
                last_hud = 0.0
            ptr = chrome.pointer()
            qptr = (int(ptr[0]) // 8, int(ptr[1]) // 8) if ptr is not None else None
            scr = house.get("screen") or {}
            card_pop(chrome, scr, card_pop_wanted(wall, os.environ), wall.log)
            which = chrome.which
            wallpaper = bool(chrome.wallpaper)
            cam_big = which == "camera" and not bool(pref.get("pip_bar"))
            sig = (
                on, which, wallpaper, qptr,
                bool(scr.get("crissa_hole")),
                scr.get("fov_zoom_crissa"),
                scr.get("rev"),
                bool(pref.get("pip_bar")),
                bool(pref.get("ft_bar")),
                bool(pref.get("oracle_dot")),
                bool(pref.get("vitals_folded")),
                bool(pref.get("mode_bar")),
                pref.get("density"),
                pref.get("brightness"),
                pref.get("frame_zoom"),
                pref.get("ft_size"),
                pref.get("ft_mode"),
                bool(pref.get("blur")),
                bool(pref.get("ft_fade")),
                bool((house.get("hear") or {}).get("session_open")),
                bool((house.get("hear") or {}).get("paused")),
                bool((house.get("hear") or {}).get("comms_hold")),
                bool((house.get("hear") or {}).get("speaking")),
                R.secure_state(house, pres),
                toast,
            )
            scale = 0.05 if pref.get("oracle_dot") else 1.0
            if black_modes_on() and not wallpaper:
                # BLACK and FACE: the glass is black and the Qt keys and panel are all there is. No dials, no HUD.
                if not blacked:
                    if empty is None:
                        from PIL import Image
                        empty = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                    _offer(q, {"hud": empty, "lobe": None, "beam": None, "door": None, "roll": empty, "chrome": empty})
                    with chrome.lock:
                        chrome.hits = {}
                        chrome.picture_hits = {}
                    was_on = False
                    last_sig = None
                    roll_shown = False
                    blacked = True
                time.sleep(0.2)
                continue
            blacked = False
            if not wallpaper:
                if not field_off:
                    if empty is None:
                        from PIL import Image
                        empty = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                    _offer(q, {"hud": empty, "lobe": None, "beam": None, "door": None})
                    with chrome.lock:
                        chrome.picture_hits = {
                            key: box for key, box in chrome.picture_hits.items()
                            if key in ("camera", "ft")
                        }
                    shown["lobe"] = shown["beam"] = shown["door"] = False
                    field_off = True
                    last_hud = t0
            elif (t0 - last_hud) >= 1.0 or sig != last_sig or last_hud == 0.0 or field_off:
                field_off = False
                camim = R._open(cam) if cam else None
                if camim is not None and not said_cam:
                    said_cam = True
                    wall.log("qt glass: the door camera is on the picture")
                elif (
                    camim is None
                    and not said_cam
                    and not said_cam_miss
                    and (t0 - t_chrome) >= 3.0
                ):
                    said_cam_miss = True
                    wall.log("qt glass: the door camera has no picture yet")
                show = opened_ft_prefs(pref, which)
                im = R.render_hud(
                    house, pres, camim, gh, t0, live, st.stale(),
                    oracle_scale=scale,
                    vitals_folded=bool(pref.get("vitals_folded")),
                    pip_bar=bool(pref.get("pip_bar")),
                    mode_bar=bool(pref.get("mode_bar")),
                    speaker=spk or None,
                    ft_prefs=show,
                    big="camera" if cam_big else None,
                    ptr=ptr,
                    big_k=1.0 if cam_big else 0.0,
                )
                if not said_who:
                    lamp = house.get("visit_lamp") if isinstance(house, dict) else None
                    head_now = ((house.get("screen") or {}).get("headline") or "").strip() if isinstance(house, dict) else ""
                    if lamp or head_now:
                        said_who = True
                        who, _lit = R.who_label(house, pres if isinstance(pres, dict) else {})
                        sec = R.secure_state(house, pres if isinstance(pres, dict) else {})
                        ear_open = bool((house.get("facts") or {}).get("ear_open"))
                        wall.log("qt glass: the who-word is %s, secure %s, lamp %s, ear %s" % (
                            who, sec, lamp or "absent", "open" if ear_open else "quiet"))
                pic = {}
                for hit_name in ("camera", "ft") + BAND_CLICKS:
                    hit_box = R.HOTSPOTS.get(hit_name)
                    if hit_box:
                        pic[hit_name] = tuple(float(v) for v in hit_box)
                with chrome.lock:
                    chrome.picture_hits = pic
                _dump_hits(chrome)
                _offer(q, {"hud": im})
                last_hud = t0
                if not said:
                    said = True
                    head = (scr.get("headline") or "").strip()
                    wall.log("qt glass: headline and oracle on the picture%s" % (
                        (": " + head[:80]) if head else ""))
            if on and sig != last_sig:
                view = chrome_view(
                    pref, house, pres, ptr=ptr, which=which,
                    on_zoom_frame=(wall_frame.mode() == "whole"),
                    wallpaper=wallpaper,
                )
                ora = tuple(R.ANCHORS.get("oracle") or ())
                if (ptr and ora and len(ora) >= 3 and not pref.get("oracle_dot")
                        and math.hypot(ptr[0] - ora[0], ptr[1] - ora[1]) <= float(ora[2]) / 2.0):
                    view["dial_hover"] = True
                tips = [] if tips_front_on() else None       # the hover pop-ups go to their own window in front of the glass
                layer = R.render_chrome(gh, view, on=True, menu=False, tips_out=tips)
                with chrome.lock:
                    chrome.hits = dict(R.CHROME_HITS)
                _dump_hits(chrome)
                _offer(q, {"chrome": layer, "tips": tips or []})
                was_on = True
                if not said_dials:
                    said_dials = True
                    wall.log("qt glass: dials and hide clicks are on the picture")
                if not said_wall:
                    said_wall = True
                    wall.log("qt glass: Wall toggle is under the render window")
                if not said_veil:
                    said_veil = True
                    wall.log("qt glass: Fade paints only when the record keeps it")
            last_sig = sig
            if wallpaper and gh is not None:
                _paint_roll(house, gh, pref, t0)
            elif roll_shown:
                if empty is None:
                    from PIL import Image
                    empty = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                _offer(q, {"roll": empty})
                roll_shown = False
                last_roll = 0.0
            if not wallpaper:
                time.sleep(0.2)
                continue
            ear = (house.get("voice") or {}).get("ear")
            ear = ear if isinstance(ear, dict) else {}
            lobe = R.render_lobe(
                snd, ear, t0, oracle_scale=scale,
                collapsed=bool(pref.get("oracle_dot")), crissa=crissa, level=level,
            )
            door = R.render_door_globe(
                house, t0, oracle_scale=scale, collapsed=bool(pref.get("oracle_dot")),
            )
            beam = R.render_beam_cell(snd, gh) if not pref.get("vitals_folded") else None
            pkt = {}
            if lobe is not None or shown["lobe"]:
                pkt["lobe"] = lobe
                shown["lobe"] = lobe is not None
            if beam is not None or shown["beam"]:
                pkt["beam"] = beam
                shown["beam"] = beam is not None
            if door is not None or shown["door"]:
                pkt["door"] = door
                shown["door"] = door is not None
            if pkt:
                _offer(q, pkt)
        except Exception as e:  # noqa: BLE001
            wall.log(("qt glass: chrome skipped (%s: %s)" % (type(e).__name__, e))[:160])
            time.sleep(0.5)
            continue
        _sleep_painting(0.2, house, gh, pref)


def state_threads(wall) -> tuple:
    """The state feeds this glass starts beside its film and chrome threads, each (function, thread name). ONE list, read
    by run() and by the tests, so a test starts the very functions the glass starts (12-19: a mark was drawn on this
    glass and its feed ran only under the Tk wall)."""
    return (
        (wall.t_house, "qt-house"),
        (wall.t_sound, "qt-sound"),
        (wall.t_work, "qt-work"),
        (wall.t_office, "qt-office"),
        (wall.t_state, "qt-state"),
        (wall.t_camera, "qt-camera"),
    )


def run(mode: str, fps: float, size: tuple[int, int] | None) -> int | None:
    """Run until the Qt loop ends. None means the window never mapped."""
    import wall_backend as B

    corner = _on("HOUSE_WALL_QT_CORNER")
    if corner:
        mode = "window"
        plugin = "corner leaves the Qt plugin alone"
    elif mode == "wallpaper":
        plugin = _arm_xcb()
    else:
        plugin = "fullscreen leaves the Qt plugin alone"

    if not B.qt_available():
        return None
    if plugin.startswith("set to xcb") and B.xcb_cursor_missing():
        import house_wall_ascii as _w
        _w.log("qt glass: libxcb-cursor0 is missing (Qt's X11 plugin needs it); this is the Tk Wall. "
               "Install it (sudo apt install libxcb-cursor0) and restart her; see docs/TROUBLESHOOTING.md")
        return None

    shown = False
    wall = None
    painter = None
    st = None
    try:
        import house_wall_ascii as wall

        wall.log("qt glass: %s" % plugin)
        wall.log(
            "qt glass: the picture draws the headline, the oracle, her render tile, "
            "the corner dials and the hide clicks. "
            "The floater, the hot strip, Init and Register stay on the Tk glass. "
            "The log is on this picture, in front of the oracle and the clock"
        )
        wall.log("qt glass: this start does not claim the wallpaper and does not change the dock")

        st = wall.State()
        ui = Corner()
        # Room for one picture and the chrome packets. A full queue still
        # drops the oldest picture; the headline is posted again each second.
        out_q: queue.Queue = queue.Queue(maxsize=8)
        wdog = {"at": time.time()}
        seen = {"n": 0}
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        screen = app.primaryScreen()
        geo = screen.geometry() if screen is not None else None
        if corner and size is None:
            if geo is not None and geo.height() > 0:
                size = corner_size(geo.width(), geo.height())
            else:
                size = corner_size(3440, 1440)
        win_box: dict = {}
        ctl: dict = {"on": False, "host": None, "want": None}

        def on_tick() -> None:
            want, ctl["want"] = ctl["want"], None
            if want and ctl["host"] is not None:
                if want == "tile":
                    ctl["host"].enter()
                else:
                    ctl["host"].leave()
                    if win_box["win"].isHidden():
                        win_box["win"].show()
            if wall._watchdog_due(wdog, time.time()):
                wall._sd_watchdog()

        def on_bg(_pkt: dict) -> None:
            seen["n"] += 1
            lag = None
            if _pkt.get("stamp"):
                lag = (time.time() - float(_pkt["stamp"])) * 1000.0
                if not 0.0 <= lag < 5000.0:
                    lag = None
                else:
                    with st.lock:
                        st.lags.append(lag)
                        del st.lags[:-600]
            SPEED.paint(lag, st)
            if seen["n"] == 1:
                wall.log("qt glass: painted")
            if seen["n"] <= 2:
                _write_mark(win_box["win"], True)
            grab = os.environ.get("HOUSE_WALL_QT_GRAB", "").strip()
            if seen["n"] == 2 and grab:
                win_box["win"].grab().save(grab)
                wall.log("qt glass: wrote a grab")

        # A corner with no size takes the glass's aspect. Wallpaper with no
        # size uses the screen.
        handlers = {
            "motion": ui.wake,
            "b1_motion": lambda x, y: _say_log("drag", x, y) or ui.wake(x, y),
            "b1_release": lambda x, y: _say_log("release", x, y),
            "wheel": lambda x, y, up: _say_log("wheel", x, y, up),
            "leave": ui.clear_ptr,
            "click": lambda x, y, ts: ui.press(st, x, y, ts),
            "double_click": lambda x, y, ts: ui.secure_second(st, x, y, ts),
        }
        if kit_feed_on():
            def _marked(fn):
                def go(*a):
                    wall.mark_input()           # REST: someone is at this glass
                    return fn(*a)
                return go
            handlers = {k: _marked(v) for k, v in handlers.items()}
        win = B.GlassWindow(mode, size, out_q, handlers, on_pump_tick=on_tick, on_pkt_bg=on_bg)
        win_box["win"] = win
        ui.size = (win.W, win.H)
        if size is None:
            size = (win.W, win.H)
        if corner:
            avail = screen.availableGeometry() if screen is not None else None
            if avail is not None:
                x = avail.x() + max(0, avail.width() - win.W - 24)
                y = avail.y() + max(0, avail.height() - win.H - 24)
            else:
                x, y = 24, 24
            win.setGeometry(x, y, win.W, win.H)
            glass = "%dx%d" % (geo.width(), geo.height()) if geo is not None else "the glass"
            wall.log(
                "qt glass: corner %dx%d keeps %s; not the desktop type"
                % (win.W, win.H, glass)
            )
            win.set_ontop(True)
        else:
            win.show()
        shown = True
        try:
            import wall_qt_menu
            menu = wall_qt_menu.attach(win, ui, wall.FEED, wall.log, wall.open_url)
        except Exception as e:  # noqa: BLE001
            menu = None
            wall.log("qt glass: Menu did not come up (%s)" % type(e).__name__)
        if menu is not None:
            wall.log("qt glass: Menu is on the picture")
        try:
            import wall_qt_black
            host = wall_qt_black.attach(win, ui, st, wall.log, menu)
            if host is None and not black_modes_on():
                import wall_qt_tile
                host = wall_qt_tile.attach(win, ui, st, wall.log)
            if host is not None:
                import wall_qt_ctl
                wall_qt_ctl.register(True)
                ctl["on"] = True
                ctl["host"] = host
        except Exception as e:  # noqa: BLE001
            wall.log("qt glass: the render window mode did not come up (%s)" % type(e).__name__)
        try:
            import wall_qt_top
            strip = wall_qt_top.attach(win, wall.log)
        except Exception as e:  # noqa: BLE001
            strip = None
            wall.log("qt glass: the upper edge did not come up (%s)" % type(e).__name__)
        if strip is not None:
            wall.log("qt glass: the upper edge drops the Ubuntu bar")
        wall.log(
            "qt glass: Listening, Hold, and Secure take a click, and Board, ROOM, and Tools"
        )
        try:                         # the Wall draws on its own cores, as the Tk glass does (lib/paint_cores; off on the
            import paint_cores       # house until set). Pinned before its threads start, so they inherit it.
            paint_cores.pin_thread("wall", log=wall.log)
        except Exception:  # noqa: BLE001
            pass
        if split_frames_core_on():
            reader = threading.Thread(
                target=_frames_target, args=(wall.t_frames, st, fps, wall.log), daemon=True, name="qt-frames",
            )
        else:
            reader = threading.Thread(
                target=wall.t_frames, args=(st, fps), daemon=True, name="qt-frames",
            )
        painter = threading.Thread(
            target=_render, args=(st, out_q, win.W, win.H, ui),
            daemon=True, name="qt-film",
        )
        reader.start()
        painter.start()
        for target, name in state_threads(wall):
            threading.Thread(target=target, args=(st,), daemon=True, name=name).start()
        threading.Thread(
            target=_chrome, args=(st, out_q, win.W, win.H, ui),
            daemon=True, name="qt-chrome",
        ).start()
        if kit_feed_on():
            # the glass canary (the player's glass_lag) and the idle rest (the player draws at REST_FPS while nobody
            # is here), as on the Tk glass; input anywhere on the desktop ends a rest (the idle monitor)
            for target, name in ((wall.t_glass, "qt-glass-canary"), (wall.t_rest, "qt-rest")):
                threading.Thread(target=target, args=(st,), daemon=True, name=name).start()
            threading.Thread(target=_idle_marks, args=(st,), daemon=True, name="qt-idle").start()
            wall.log("qt glass: the glass canary and the idle rest are on")

        raw = os.environ.get("HOUSE_WALL_QT_SECONDS", "").strip()
        if raw:
            try:
                win.schedule(max(1, int(float(raw) * 1000)), app.quit)
            except ValueError:
                pass

        def _quit(_sig=None, _frm=None):
            # A real stop (systemd's SIGTERM, Ctrl+C). Qt's quit() first sends every window a close, and the black
            # modes' guard ignores a close on purpose (Alt+F4 goes HOME): without this mark the glass ignored its own
            # stop and systemd waited 90 s and killed it (found 12-04 09:38-09:40 on his glass).
            win._quitting = True
            app.quit()

        if ctl["on"]:                       # the player's paths ask for one picture: SIGUSR1 full Wall, SIGUSR2 small window
            signal.signal(signal.SIGUSR1, lambda *_a: ctl.__setitem__("want", "home"))
            signal.signal(signal.SIGUSR2, lambda *_a: ctl.__setitem__("want", "tile"))
        signal.signal(signal.SIGTERM, _quit)
        signal.signal(signal.SIGINT, _quit)
        code = int(app.exec() or 0)
        return code
    except Exception as e:  # noqa: BLE001
        line = "qt glass: %s: %s" % (type(e).__name__, e)
        if wall is not None:
            wall.log(line)
        else:
            sys.stderr.write(line + "\n")
        return 1 if shown else None
    finally:
        try:
            import wall_qt_ctl
            wall_qt_ctl.unregister()
        except Exception:  # noqa: BLE001
            pass
        if st is not None:
            st.stop.set()
        if painter is not None and painter.ident is not None:
            painter.join(timeout=3.0)


def repeat_tile_only_on(env=None) -> bool:
    """(b30, the foreman's question on his 12-16 rows: 29-33 made/s against the film's 24) While she speaks the player sends a
    new picture each time her drawn face changes (25/s) AND each time the filmed loop advances (24/s); they do not line up,
    so the glass got ~33 pictures a second, a third of them the SAME film frame with only her face changed (his log: 331-358
    pictures in one 259-frame lap of v2-listen-screen; 312 such rows with no page up). Each made a whole 3440x1440 picture:
    film, soften, the Qt picture, the paint. With this on (default) a picture of the same clip frame as the last one, all
    else equal, redraws ONLY her render tile (her face, every picture as before); the room picture keeps the film's own
    pace, its ASCII head taking her newest face at each film frame. HOUSE_WALL_QT_TILE_ONLY_REPEAT=0 = every picture whole,
    as before."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_TILE_ONLY_REPEAT", "1")).strip().lower() in ("1", "true", "yes", "on")


# A held film frame (a still hold, a pause hold) keeps one clip frame while her face moves: a whole picture is still made
# when the last one is older than this, so the room picture's head never freezes (at least ~16 whole pictures a second).
REPEAT_WHOLE_S = 0.06


def split_finish_core_on(env=None) -> bool:
    """(b30, his 12-16 fault: the glass falls 100-180 ms behind while her page is up beside her render) The finisher thread
    (the glyph-row soften, her render tile, and with HOUSE_WALL_QT_FINISH_QIMAGE the Qt pictures) moves off the Wall's one
    pinned paint core onto the sibling cores, as qt-frames does (B5): the film thread and the screen thread keep the pinned
    core. Measured offscreen 12-16: soften 12 ms + tile 6 ms + the background's Qt picture 11 ms a frame shared ONE physical
    core with the screen thread. Default on; HOUSE_WALL_QT_SPLIT_FINISH=0 keeps it on the pinned core, as 30 before."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SPLIT_FINISH", "1")).strip().lower() in ("1", "true", "yes", "on")


def finish_qimage_on(env=None) -> bool:
    """(b30, same fault) The made picture's Qt image (the 3440x1440 background: RGBA convert + bytes + copy, ~11 ms) and her
    render tile's are built on the finisher thread, not on the screen thread at every frame. QImage is safe off the GUI
    thread (a QPixmap is not; none is made here). Default on; HOUSE_WALL_QT_FINISH_QIMAGE=0 = the screen thread converts,
    as before."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_FINISH_QIMAGE", "1")).strip().lower() in ("1", "true", "yes", "on")


def split_frames_core_on(env=None) -> bool:
    """(b29 part B5) Run qt-frames off the Wall's single pinned paint core onto a sibling core (same L3 group on
    multi-CCD Linux chips) so reader + Qt paint do not contend on one physical core. ON by default since b30 (his yes 12-16);
    HOUSE_WALL_QT_SPLIT_FRAMES=0 turns it off."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SPLIT_FRAMES", "1")).strip().lower() in ("1", "true", "yes", "on")


def _pin_frames_sibling_core(log=None, env=None, name: str = "qt-frames", on=None) -> str:
    """Move the calling thread (qt-frames, or with name='qt-finish' the finisher) off the pinned wall core onto a sibling
    core on the same L3 group (or rest)."""
    if not (split_frames_core_on(env) if on is None else on):
        return ""
    try:
        import paint_cores  # noqa: PLC0415
        cur = set(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else set()
        target = paint_cores.cool_half_cpus(env=env)
        if target:
            cand = target - cur if len(target - cur) >= 1 else target
        else:
            rest = paint_cores.rest_cpus(env=env)
            cand = (rest - cur) if (rest and len(rest - cur) >= 1) else rest
        if not cand or not hasattr(os, "sched_setaffinity"):
            return ""
        os.sched_setaffinity(0, cand)
        msg = "%s: cpus %s" % (name, " ".join(str(c) for c in sorted(cand)))
        if callable(log):
            log("[paint-cores] " + msg)
        return msg
    except Exception:  # noqa: BLE001
        return ""


def _frames_target(wall_fn, st, fps, log=None):
    _pin_frames_sibling_core(log=log)
    return wall_fn(st, fps)
