"""1c + the User 2026-11-09, cold AND warm: the full-frame nonzero scans in mouth_patch.entry_of and poly_cache._crop_frame_arrays were ~8 % of a cold paint on every station (wall-clock
sampler). HOUSE_FAST_NZ (default OFF, kill =0) answers the same question by cv2.compare + cv2.reduce over rows and columns. Every box is IDENTICAL to the numpy scan: uint8 and float32,
2-D and 3-channel, NaN, empty, full."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import mouth_patch  # noqa: E402
import poly_cache  # noqa: E402

H, W = 90, 120


def arrays(rng):
    out = {}
    a = np.zeros((H, W, 3), np.uint8)
    a[10:30, 40:70, 1] = 5                      # a nonzero in ONE channel only
    out["u3"] = a
    m = np.zeros((H, W), np.float32)
    m[50:80, 5:20] = 0.25
    m[3, 117] = np.nan                          # NaN != 0
    out["f2"] = m
    h = np.zeros((H, W), np.uint8)
    h[60, 60] = 255
    out["u2"] = h
    out["empty"] = np.zeros((H, W, 3), np.uint8)
    out["full"] = rng.integers(1, 255, (H, W, 3), dtype=np.uint8)
    return out


def crop_box(d, monkeypatch, on):
    monkeypatch.setenv("HOUSE_FAST_NZ", "1" if on else "0")
    return poly_cache._crop_frame_arrays(d, (H, W))["_box"]


def test_crop_boxes_identical_for_every_array_and_union(monkeypatch):
    rng = np.random.default_rng(1)
    arr = arrays(rng)
    for names in (["u3"], ["f2"], ["u2"], ["empty"], ["full"], ["u3", "f2", "u2"], ["u3", "empty"]):
        d = {n: arr[n] for n in names}
        d["keep"] = 3                            # a non-array rides along
        assert crop_box(dict(d), monkeypatch, True) == crop_box(dict(d), monkeypatch, False), names


def test_entry_of_box_identical(monkeypatch):
    rng = np.random.default_rng(2)
    base = rng.integers(0, 255, (H, W, 3), dtype=np.uint8)
    for case in ("none", "one_pixel", "one_channel", "block", "all"):
        out = base.copy()
        if case == "one_pixel":
            out[44, 71, 2] ^= 1
        elif case == "one_channel":
            out[10:40, 30:50, 0] ^= 9
        elif case == "block":
            out[20:60, 15:100] ^= 4
        elif case == "all":
            out ^= 1
        res = []
        for on in ("0", "1"):
            monkeypatch.setenv("HOUSE_FAST_NZ", on)
            e = mouth_patch.entry_of(base, out)
            res.append((e[0], e[1], None if e[2] is None else e[2].tobytes()))
        assert res[0] == res[1], case


def test_default_is_on_in_cut_4_the_kill_is_off_and_dtype_fallback(monkeypatch):
    monkeypatch.delenv("HOUSE_FAST_NZ", raising=False)
    assert poly_cache.fast_nz_on(), "cut 4: default ON (the frames are bit-identical)"
    monkeypatch.setenv("HOUSE_FAST_NZ", "0")
    assert not poly_cache.fast_nz_on()
    monkeypatch.setenv("HOUSE_FAST_NZ", "1")
    assert poly_cache.nz_rows_cols(np.zeros((H, W), np.float64)) is None      # a dtype it does not answer: the numpy scan
