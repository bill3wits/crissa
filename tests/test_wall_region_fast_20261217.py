"""Build 30 G1 (2026-12-17): fast bit-exact speaking region path (HOUSE_WALL_REGION_FAST=1, dark by default)."""
from __future__ import annotations

import io
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import house_wall_ascii_render as R
import wall_ascii_cache as C
import wall_film_proc as FP


def _jpeg(arr: np.ndarray, quality: int = 85) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr, "RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def test_region_fast_dark_by_default(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_REGION_FAST", raising=False)
    assert C.region_fast_on() is False
    assert FP.region_fast_on() is False
    assert FP.mmap_threshold_kb(3440, 1440, {}) == (3440 * 1440 // 2) // 1024
    assert FP.mmap_threshold_kb(3440, 1440, {"HOUSE_WALL_REGION_FAST": "1"}) == (3440 * 1440 * 3 // 4) // 1024
    # Explicit HOUSE_WALL_FILM_MMAP_KB always wins
    assert FP.mmap_threshold_kb(3440, 1440, {"HOUSE_WALL_REGION_FAST": "1", "HOUSE_WALL_FILM_MMAP_KB": "1024"}) == 1024


def test_geo_mask_fast_bit_exact_across_boxes():
    rng = np.random.default_rng(17)
    for (W, H, d) in ((640, 360, 1.5), (1280, 720, 2.0), (3440, 1440, 3.012)):
        g = R.Geom(W, H, density=d)
        geo = C._Geo(g)
        idx2d = rng.integers(0, len(R.RAMP), (g.ROWS, g.COLS)).astype(np.uint8)
        for box in ((0, 0, W // 3, H // 3), (W // 4, H // 5, W * 3 // 4, H * 4 // 5),
                    (W - 120, H - 120, W, H), (10, 10, 10, 10)):
            x0, y0, x1, y1 = box
            want = geo.mask(idx2d, x0, x1, y0, y1) if (x1 > x0 and y1 > y0) else np.empty((0, 0), dtype=np.uint8)
            got = geo.mask_fast(idx2d, x0, x1, y0, y1)
            assert np.array_equal(got, want), f"mismatch at {W}x{H} d={d} box={box}"


def test_region_fast_bit_exact_with_zmem_and_no_double_zidx_unpack():
    rng = np.random.default_rng(42)
    W, H, d = 1280, 720, 2.0
    g = R.Geom(W, H, density=d)
    frame = ("whole", 1.0, 0.5, 0.5)
    mouth = (140.0, 110.0, 32.0, 12.0)
    head = (128, 64, 64, 64)

    # 8 distinct idle loop frames
    base_arr = rng.integers(30, 210, (240, 320, 3), dtype=np.uint8)
    raws = [np.roll(base_arr, i * 3, axis=1) for i in range(8)]
    idle_jpgs = [_jpeg(a) for a in raws]

    speak_jpgs = []
    for a in raws:
        a2 = a.copy()
        hx, hy, hw, hh = head
        a2[hy + 12:hy + hh - 12, hx + 12:hx + hw - 12] = np.clip(
            a2[hy + 12:hy + hh - 12, hx + 12:hx + hw - 12].astype(np.int16) + rng.integers(-40, 41, (hh - 24, hw - 24, 3)),
            0, 255,
        ).astype(np.uint8)
        speak_jpgs.append(_jpeg(a2))

    base_env = {"HOUSE_WALL_ASCII_CACHE": "on", "HOUSE_WALL_ASCII_DISK": "0",
                "HOUSE_WALL_ASCII_CACHE_ZMEM": "1", "HOUSE_WALL_ASCII_CACHE_MB": "512",
                "HOUSE_WALL_ASCII_CACHE_VERIFY": "1"}
    c_off = C.AsciiCache(log=lambda m: None, env=dict(base_env, HOUSE_WALL_REGION_FAST="0"))
    c_on = C.AsciiCache(log=lambda m: None, env=dict(base_env, HOUSE_WALL_REGION_FAST="1"))
    c_off.prepare(g)
    c_on.prepare(g)

    for fi, j in enumerate(idle_jpgs):
        clip = ("test-loop", fi, 8, "loop")
        c_off.picture(j, g, True, 0.0, None, None, None, mouth=mouth, frame=frame, clip=clip)
        c_on.picture(j, g, True, 0.0, None, None, None, mouth=mouth, frame=frame, clip=clip)
    time.sleep(0.25)
    c_off._drain()
    c_on._drain()

    u0 = c_on.zn["idx_unpacks"]
    out_buf = memoryview(bytearray(W * H))
    prev_off = prev_on = None
    for fi, sj in enumerate(speak_jpgs):
        clip = ("test-loop", fi, 8, "loop")
        p0, h0, _ = c_off.picture(sj, g, True, 0.0, None, None, prev_off, mouth=mouth, frame=frame, clip=clip, head=head)
        p1, h1, _ = c_on.picture(sj, g, True, 0.0, None, None, prev_on, mouth=mouth, frame=frame, clip=clip, head=head,
                                 out_buf=out_buf)
        assert h0 == h1 == "region"
        assert bytes(p0.px) == bytes(p1.px), f"frame {fi} bytes mismatch"
        assert c_on.dead == "" and c_off.dead == ""
        prev_off, prev_on = p0, p1

    # No double zidx unpacks per speaking frame!
    assert (c_on.zn["idx_unpacks"] - u0) <= len(speak_jpgs)

    # Aliasing guard: switching from head-region (out_buf) to mouth-only (prev as base) must stay bit-exact!
    a_m = raws[7].copy()
    a_m[110:122, 140:172] = 250
    mj = _jpeg(a_m)
    p0_m, _, _ = c_off.picture(mj, g, True, 0.0, None, None, prev_off, mouth=mouth, frame=frame,
                               clip=("test-loop", 7, 8, "loop"), head=None)
    p1_m, _, _ = c_on.picture(mj, g, True, 0.0, None, None, prev_on, mouth=mouth, frame=frame,
                              clip=("test-loop", 7, 8, "loop"), head=None, out_buf=out_buf)
    assert bytes(p0_m.px) == bytes(p1_m.px)
    assert c_on.dead == ""


def test_film_process_end_to_end_region_fast_bit_exact(monkeypatch):
    rng = np.random.default_rng(123)
    W, H, d = 1280, 720, 2.0
    frame = ("whole", 1.0, 0.5, 0.5)
    mouth = (140.0, 110.0, 32.0, 12.0)
    head = (128, 64, 64, 64)
    base_arr = rng.integers(30, 210, (240, 320, 3), dtype=np.uint8)
    n_frames = 16
    raws = [np.roll(base_arr, i * 4, axis=1) for i in range(n_frames)]
    idle_jpgs = [_jpeg(a) for a in raws]
    speak_jpgs = []
    for a in raws[:6]:
        a2 = a.copy()
        hx, hy, hw, hh = head
        a2[hy + 10:hy + hh - 10, hx + 10:hx + hw - 10] = np.clip(
            a2[hy + 10:hy + hh - 10, hx + 10:hx + hw - 10].astype(np.int16) + rng.integers(-35, 36, (hh - 20, hw - 20, 3)),
            0, 255,
        ).astype(np.uint8)
        speak_jpgs.append(_jpeg(a2))

    def _run(flag: str):
        monkeypatch.setenv("HOUSE_WALL_ASCII_DISK", "0")
        monkeypatch.setenv("HOUSE_WALL_ASCII_CACHE_ZMEM", "1")
        monkeypatch.setenv("HOUSE_WALL_ASCII_CACHE_MB", "512")
        monkeypatch.setenv("HOUSE_WALL_ASCII_CACHE_VERIFY", "1")
        monkeypatch.setenv("HOUSE_WALL_REGION_FAST", flag)
        monkeypatch.setenv("HOUSE_PAINT_CORES", "0")
        fp = FP.FilmProcess(W, H, log=lambda m: None)
        try:
            for fi, j in enumerate(idle_jpgs):
                fp.render_patch(j, d, True, 0.0, None, 1.0, None, patch_max=0.0, cache=True,
                                mouth=mouth, clip=("loop", fi, n_frames, "loop"), norm=True, frame=frame)
            time.sleep(0.35)
            out_bytes = []
            for fi, j in enumerate(idle_jpgs[:6]):
                im, _ = fp.render_patch(j, d, True, 0.0, None, 1.0, None, patch_max=0.0, cache=True,
                                        mouth=mouth, clip=("loop", fi, n_frames, "loop"), norm=True, frame=frame)
                assert fp.how == "bytes"
                out_bytes.append(im.tobytes())
            out_reg = []
            for fi, sj in enumerate(speak_jpgs):
                im, _ = fp.render_patch(sj, d, True, 0.0, None, 1.0, None, patch_max=0.0, cache=True,
                                        mouth=mouth, clip=("loop", fi, n_frames, "loop"), norm=True, frame=frame, head=head)
                assert fp.how == "region"
                out_reg.append(im.tobytes())
            assert fp.cache_stats["dead"] == ""
            return out_bytes, out_reg
        finally:
            fp.close()

    b0, r0 = _run("0")
    b1, r1 = _run("1")
    assert b0 == b1
    assert r0 == r1
