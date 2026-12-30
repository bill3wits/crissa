"""The Office lamp on the glass (build 31, 2026-12-24).

In Office with a local document open, the outside roads are closed (lib/crissa_privacy_mode holds the state,
lib/crissa_egress.killed() asks it first). Until now only the Control Panel's Privacy row said so. This is the same fact
on the glass: one small, steady chip at the top of Crissa's picture, in every view that shows the picture (the Wall's
tile, Face only, Face only beside a page), and NOTHING there otherwise.

    lit  =  the privacy module says locked (Office and a local document open)
            AND the outbound gate in this same process answers closed
            AND that reading is fresh (FRESH_S)

A read-out only: it changes no road, writes no state and reads no document (the count of open documents is the only thing
it keeps; a path never reaches a log row). Every doubt is DARK: a module that cannot be read, a gate that does not answer
closed, a feed gone quiet. A dark chip while the roads are closed is the safe mistake; a lit chip while they are open
would be the wrong one.

The chip is its own mark. It is not the working globe and takes none of the globe's colours: a dark plate, a pale hairline,
pale words and a closed padlock, with no colour at all, so it cannot be read as gold (tools) or mint (a turn).

The feed is feed(), called by the wall module's own thread (t_office) that both glasses start; the picture's painters ask
lit() / bucket() and draw(). Kill: CRISSA_OFFICE_LAMP=0 (nothing is read, nothing is drawn, the picture is the very
object it was). Standard library here; PIL and the render module's font are taken inside the drawing functions.
"""
from __future__ import annotations

import json
import os
import time
from functools import lru_cache

SWITCH = "CRISSA_OFFICE_LAMP"
FRESH_S = 3.0               # a reading older than this is no reading: the chip goes dark by itself
EVERY_S = 0.5               # the feed thread's tick (the wall module's t_office waits this long between readings)
# longest first: the picture gets the longest words that fit inside its frame
TEXTS = (
    "Office: a document is open, outside roads are closed",
    "Office: document open, outside closed",
    "Office: outside closed",
    "Office",
)
PLATE = (0x10, 0x13, 0x1A)  # the Wall's own ground
WORDS = (0xE9, 0xE5, 0xDB)  # the Wall's own ink
PLATE_ALPHA = 204
LINE_ALPHA = 76             # the picture window's own hairline at rest
FONT_MIN_PX, FONT_MAX_PX, FONT_SHARE = 11.0, 14.0, 0.026
WIDTH_SHARE = 0.78          # the chip is never wider than this share of the frame: a mark, not a banner
_OFF = ("0", "off", "false", "no")
# the last reading as ONE object (lit, documents, at): the feed thread swaps it whole, the painters' threads read it whole
_LAMP: dict = {"reading": (False, 0, -1e9), "said": False, "odd": False}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    # the Office lamp: a small steady chip on the picture while Office has a local document open and the outside roads are closed; 0 = no chip
    return str(e.get(SWITCH, "1")).strip().lower() not in _OFF


def reset() -> None:
    """Forget the last reading (a test's clean start)."""
    _LAMP.update(reading=(False, 0, -1e9), said=False, odd=False)


def read(home=None) -> tuple:
    """(locked, documents, gate): the privacy module's own readers, then the outbound gate's own answer. Never raises;
    anything that cannot be read is (False, 0, False)."""
    try:
        import crissa_privacy_mode as P
        if not P.locked(home):
            return False, 0, False
        n = len(P.documents_open(home))
    except Exception:  # noqa: BLE001
        return False, 0, False
    try:
        import crissa_egress
        gate = bool(crissa_egress.killed(home))
    except Exception:  # noqa: BLE001
        gate = False
    return True, n, gate


def _row(log, name: str, **kw) -> None:
    if log is None:
        return
    try:
        log(name + " " + json.dumps(dict(event=name, **kw), sort_keys=True))
    except Exception:  # noqa: BLE001
        pass


def feed(now: float | None = None, home=None, log=None) -> bool:
    """One tick of the feed. Returns whether the chip is lit. `log`: a function(str) that gets one `office_lamp` row per
    CHANGE (on / off, with the count of open documents and nothing else), and one `office_lamp_odd` row when the privacy
    module says locked and the gate does not answer closed. Never raises."""
    now = time.time() if now is None else float(now)
    try:
        locked, n, gate = read(home) if on() else (False, 0, False)
    except Exception:  # noqa: BLE001
        locked, n, gate = False, 0, False
    lit_now = bool(locked and gate)
    odd = bool(locked and not gate)
    _LAMP["reading"] = (lit_now, n if lit_now else 0, now)
    if odd and not _LAMP.get("odd"):
        _row(log, "office_lamp_odd", at=round(now, 3),
             why="the privacy module says locked and the outbound gate does not answer closed: the lamp stays dark")
    _LAMP["odd"] = odd
    if lit_now != bool(_LAMP.get("said")):
        _LAMP["said"] = lit_now
        _row(log, "office_lamp", to="on" if lit_now else "off", documents=n if lit_now else 0, at=round(now, 3))
    return lit_now


def lit(now: float | None = None) -> bool:
    """The chip shows: the switch is on, the last reading said lit, and that reading is fresh."""
    was_lit, _n, at = _LAMP["reading"]
    if not was_lit or not on():
        return False
    now = time.time() if now is None else float(now)
    return 0.0 <= now - at <= FRESH_S


def bucket(now: float | None = None):
    """What a painter compares to know a still picture needs repainting: None = the switch is off, 0 = dark, 1 = lit."""
    if not on():
        return None
    return 1 if lit(now) else 0


# ---------------------------------------------------------------- the chip

def _font(px: int):
    import house_wall_ascii_render as R
    return R.font("mono", px)


def font_px(frame_w: float) -> int:
    return int(round(max(FONT_MIN_PX, min(FONT_MAX_PX, FONT_SHARE * float(frame_w)))))


def _inset(frame_w: float) -> float:
    return max(8.0, 0.03 * float(frame_w))


@lru_cache(maxsize=64)
def _layout(px: int, text: str) -> tuple:
    """(width, height, pad_x, pad_y, mark, gap, ascent) of the chip for these words at this size."""
    f = _font(px)
    try:
        ascent, descent = f.getmetrics()
    except Exception:  # noqa: BLE001 - the built-in font
        ascent, descent = px, max(1, px // 4)
    left, _top, right, _bottom = f.getbbox(text)
    pad_x = int(round(0.80 * px))
    pad_y = int(round(0.42 * px))
    mark = int(round(0.72 * px))          # the padlock: about the height of a capital
    gap = int(round(0.50 * px))
    return pad_x + mark + gap + int(right - left) + pad_x, ascent + descent + 2 * pad_y, pad_x, pad_y, mark, gap, ascent


def words_for(frame_w: float) -> str:
    """The longest words whose chip fits inside a frame this wide; the shortest when none does."""
    px = font_px(frame_w)
    room = min(float(frame_w) - 2.0 * _inset(frame_w), WIDTH_SHARE * float(frame_w))
    for t in TEXTS:
        if _layout(px, t)[0] <= room:
            return t
    return TEXTS[-1]


def box(w: int, h: int, margin: int = 0) -> tuple:
    """(x0, y0, x1, y1) of the chip on a picture whose frame is the image less `margin` on each side: top centre,
    inside the frame."""
    fw, fh = w - 2 * margin, h - 2 * margin
    cw, ch = _layout(font_px(fw), words_for(fw))[:2]
    x0 = margin + int(round((fw - cw) / 2.0))
    y0 = margin + int(round(max(8.0, 0.022 * fh)))
    return x0, y0, x0 + cw, y0 + ch


def _padlock(size: int):
    """A closed padlock as an 'L' mask, size x size, drawn four times as large and shrunk."""
    from PIL import Image, ImageDraw
    K = 4
    n = size * K
    m = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(m)
    body_top = int(n * 0.46)
    d.rounded_rectangle((int(n * 0.10), body_top, int(n * 0.90) - 1, n - 1), radius=int(n * 0.12), fill=255)
    stroke = max(K, int(round(n * 0.13)))
    d.arc((int(n * 0.24), int(n * 0.04), int(n * 0.76) - 1, int(n * 0.88)), start=180, end=360, fill=255, width=stroke)
    d.rectangle((int(n * 0.24), int(n * 0.44) - stroke, int(n * 0.24) + stroke - 1, body_top), fill=255)
    d.rectangle((int(n * 0.76) - stroke, int(n * 0.44) - stroke, int(n * 0.76) - 1, body_top), fill=255)
    return m.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=16)
def _tile(px: int, text: str):
    """The chip as an RGBA picture (kept: never drawn on)."""
    from PIL import Image, ImageDraw
    cw, ch, pad_x, pad_y, mark, gap, ascent = _layout(px, text)
    K = 4
    big = Image.new("L", (cw * K, ch * K), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, cw * K - 1, ch * K - 1), radius=(ch * K) // 2, fill=255)
    plate = big.resize((cw, ch), Image.Resampling.LANCZOS)
    big = Image.new("L", (cw * K, ch * K), 0)
    ImageDraw.Draw(big).rounded_rectangle((K // 2, K // 2, cw * K - 1 - K // 2, ch * K - 1 - K // 2),
                                           radius=(ch * K) // 2 - K // 2, outline=255, width=K)
    ring = big.resize((cw, ch), Image.Resampling.LANCZOS)
    tile = Image.new("RGBA", (cw, ch), PLATE + (0,))
    tile.putalpha(plate.point(lambda a: a * PLATE_ALPHA // 255))
    line = Image.new("RGBA", (cw, ch), WORDS + (0,))
    line.putalpha(ring.point(lambda a: a * LINE_ALPHA // 255))
    tile.alpha_composite(line)
    over = Image.new("RGBA", (cw, ch), WORDS + (0,))
    over.paste(Image.new("RGBA", (mark, mark), WORDS + (255,)), (pad_x, pad_y + ascent - mark), _padlock(mark))
    ImageDraw.Draw(over).text((pad_x + mark + gap, pad_y), text, font=_font(px), fill=WORDS + (255,))
    tile.alpha_composite(over)
    return tile


def draw(img, margin: int = 0) -> None:
    """Paint the chip into `img` (RGBA, in place), top centre inside the frame. Never raises; a picture too small for
    the chip is left as it is."""
    try:
        fw = img.width - 2 * margin
        px = font_px(fw)
        x0, y0, x1, y1 = box(img.width, img.height, margin)
        if x0 < 0 or y0 < 0 or x1 > img.width or y1 > img.height:
            return
        img.alpha_composite(_tile(px, words_for(fw)), (x0, y0))
    except Exception:  # noqa: BLE001
        return
