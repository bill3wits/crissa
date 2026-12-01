"""The shading match's wide blurs at a quarter size (house-rails-fb 2026-11-19, found by house-rails-b6 / Fable: ~70 % of a cold 3-D mouth):
HOUSE_MOUTH_MESH_SHADE_FAST (default 1) keeps the light field within a fraction of a gray; 0 = the full-size blur, byte for byte."""
import importlib
import os
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


def _load(v):
    os.environ["HOUSE_MOUTH_MESH_SHADE_FAST"] = v
    import mesh_arm
    return importlib.reload(mesh_arm)


def _field():
    yy, xx = np.mgrid[0:400, 0:450].astype(np.float32)
    f = 120 + 60 * np.sin(xx / 70.0) + 40 * np.cos(yy / 55.0)
    return np.dstack([f, f * 0.9, f * 0.8]).astype(np.float32)


def test_fast_blur_matches_the_full_blur_on_a_light_field():
    MA = _load("1")
    x = _field()
    for sig in (30.0, 100.0):
        a = cv2.GaussianBlur(x, (0, 0), sig)
        b = MA._sblur(x, sig)
        assert b.shape == a.shape and b.dtype == np.float32
        d = np.abs(a - b)
        assert float(d.max()) < 2.0 and float(np.percentile(d, 99)) < 1.2, (sig, d.max())      # under 2 gray at the box edge, ~1 inside
    w = (x[..., 0] > 120).astype(np.float32)
    assert MA._sblur(w, 30.0).shape == w.shape


def test_off_and_small_sigma_are_the_full_blur():
    x = _field()
    MA = _load("0")
    assert np.array_equal(MA._sblur(x, 30.0), cv2.GaussianBlur(x, (0, 0), 30.0))
    MA = _load("1")
    assert np.array_equal(MA._sblur(x, 6.0), cv2.GaussianBlur(x, (0, 0), 6.0))      # below 4 x f: no shrink
    os.environ.pop("HOUSE_MOUTH_MESH_SHADE_FAST", None)
    _load("1")
