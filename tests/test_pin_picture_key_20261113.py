"""THE PIN BELONGS TO THE PICTURE (house-rails-75, 2026-11-13).

His Mobile bench on kit 1.0.19: glance-2 f157 MBP, a FRONT frame held after the clip's turned frames, painted the tile 32 px left of her
lips with a pale square over her nose; two captures alike, a fresh bench clean. The pixel pin's cache (poly_cache.pin_shift_cached) was
keyed by frame NUMBER, so a nose match made on another frame's picture (a seek or load mid-paint) was kept under frame i and served to
the next honest build of frame i, which wrote the wrong landing to the maps disk under the RIGHT picture's signature.

These tests drive the real _pin_shift method (sliced from the conductor) and the real cache:
  1. a front paste after a mid-paint seek gives the SAME pin answer as a fresh bench, exactly;
  2. a stale-picture paint never reads or keeps the cache;
  3. the kill switch is exactly the old key;
  4. the cheeks maps key carries ("pin-pic",) so landings kept from the old key are never served again; PAINT_EPOCH bumped.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import poly_cache  # noqa: E402
from poly_cache import mouth_cache_stats, picture_sig, pin_shift_cached, reset_dental_cache  # noqa: E402

SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _pin_shift_fn(pin_picture_key: bool):
    """the conductor's own _pin_shift, bound to stubs: pin_nose_pixel answers by READING the picture (the nose column it finds)"""
    body = SRC.split("    def _pin_shift(self, M, tile, src, dst, base, rel=None):", 1)[1].split("\n    def ", 1)[0]
    code = "def _pin_shift(self, M, tile, src, dst, base, rel=None):" + "\n".join(
        ln[4:] if ln.startswith("    ") else ln for ln in body.split("\n"))
    calls = []

    def pin_nose_pixel(M, tile, src, dst, base):
        calls.append(1)
        x = float(np.argmax(base[0, :, 0]))          # "her nose" = the bright column of THIS picture
        return M, (x - 100.0, 0.0), 0.97

    g = {"np": np, "pin_nose_pixel": pin_nose_pixel, "pin_shift_cached": pin_shift_cached, "picture_sig": picture_sig,
         "PIN_PICTURE_KEY": pin_picture_key, "MAPS_KEEP_GUARD": False, "_PIN_PIC_REFUSED": [0], "MOUTH_NOSE_U": 0.0, "MOUTH_NOSE_V": 0.0}
    exec(compile(code, "house-conductor.py:_pin_shift", "exec"), g)
    return g["_pin_shift"], calls, g


class _Head:
    def __init__(self, key, i, base_ki):
        self.key, self.i, self._base_ki = key, i, base_ki

    def _loop_ver(self):
        return (1, 1)


def _picture(nose_x: int) -> np.ndarray:
    img = np.zeros((64, 256, 3), np.uint8)
    img[:, nose_x, :] = 255
    return img


M = np.array([[1.0, 0.0, 10.0], [0.0, 1.0, 20.0]], np.float32)
F71, F157 = _picture(60), _picture(132)        # glance-2's turned f71 (nose far left) and the front f157


def _fresh_answer(fn):
    reset_dental_cache()
    return fn(_Head("crissa-phone-glance-2", 157, ("crissa-phone-glance-2", 157)), M, None, None, {}, F157, "t.png")


def test_a_front_pin_after_a_mid_paint_seek_equals_a_fresh_bench_exactly():
    fn, calls, _ = _pin_shift_fn(True)
    fresh = _fresh_answer(fn)
    assert fresh == (32.0, 0.0, 0.97)
    reset_dental_cache()
    # the race: the seek to f157 landed mid-paint - i is 157, the picture in hand is still f71's (the render loop stamped f71)
    stale = fn(_Head("crissa-phone-glance-2", 157, ("crissa-phone-glance-2", 71)), M, None, None, {}, F71, "t.png")
    assert stale == (-40.0, 0.0, 0.97)                 # measured on f71's picture, painted once
    # the next honest paint of f157 on its own picture
    honest = fn(_Head("crissa-phone-glance-2", 157, ("crissa-phone-glance-2", 157)), M, None, None, {}, F157, "t.png")
    assert honest == fresh, "the f71 match must never be served to f157"


def test_a_stale_picture_paint_neither_reads_nor_keeps_the_cache():
    fn, calls, g = _pin_shift_fn(True)
    reset_dental_cache()
    h = _Head("k", 157, ("k", 157))
    fn(h, M, None, None, {}, F157, "t.png")
    n0 = len(calls)
    fn(_Head("k", 157, ("k", 71)), M, None, None, {}, F71, "t.png")
    assert len(calls) == n0 + 1 and g["_PIN_PIC_REFUSED"][0] == 1      # computed, not read from the f157 entry
    hits = mouth_cache_stats()["pin_hit"]
    assert fn(h, M, None, None, {}, F157, "t.png") == (32.0, 0.0, 0.97)
    assert mouth_cache_stats()["pin_hit"] == hits + 1 and len(calls) == n0 + 1   # the honest entry was kept, the stale one never written


def test_the_old_key_reproduces_the_fault_and_the_kill_switch_is_the_old_key():
    """HOUSE_MOUTH_PIN_PICTURE_KEY=0: exactly as before 2026-11-13 - and that is the fault, shown here"""
    fn, calls, _ = _pin_shift_fn(False)
    reset_dental_cache()
    fn(_Head("k", 157, ("k", 71)), M, None, None, {}, F71, "t.png")
    assert fn(_Head("k", 157, ("k", 157)), M, None, None, {}, F157, "t.png") == (-40.0, 0.0, 0.97)


def test_the_pin_cache_key_carries_the_picture():
    reset_dental_cache()
    n = []
    a = lambda: (n.append(1), (1.0, 0.0, 0.95))[1]
    b = lambda: (n.append(1), (9.0, 0.0, 0.95))[1]
    assert pin_shift_cached("w", 5, (1, 1), "t.png", M, (0.0, 0.0), a, pic="A") == (1.0, 0.0, 0.95)
    assert pin_shift_cached("w", 5, (1, 1), "t.png", M, (0.0, 0.0), b, pic="B") == (9.0, 0.0, 0.95)
    assert pin_shift_cached("w", 5, (1, 1), "t.png", M, (0.0, 0.0), b, pic="A") == (1.0, 0.0, 0.95)
    assert len(n) == 2
    # pic '' is the old key, byte for byte
    assert pin_shift_cached("w", 6, (1, 1), "t.png", M, (0.0, 0.0), a) == (1.0, 0.0, 0.95)
    assert pin_shift_cached("w", 6, (1, 1), "t.png", M, (0.0, 0.0), b, pic="") == (1.0, 0.0, 0.95)


def test_old_landings_kept_on_disk_are_never_served_and_the_epoch_is_bumped():
    cheeks = SRC.split("    def _cheeks_maps(", 1)[1].split("\n    def ", 1)[0]
    assert '(("pin-pic",) if PIN_PICTURE_KEY else ())' in cheeks
    assert 'HOUSE_MOUTH_PIN_PICTURE_KEY", "1"' in SRC
    ep = int(SRC.split("\nPAINT_EPOCH = ", 1)[1].split()[0])
    assert ep >= 4
    assert '"pin_picture_refused": int(_PIN_PIC_REFUSED[0])' in SRC
