"""HOUSE_MOUTH_ONE_RESAMPLE (HANDOFF-20261115-3d item 1 fix 1, his "teeth are not as sharp"): the landing drew the tile through up to
four INTER_LINEAR resamples (the bend / lip-size maps or M, then jaw, rot, nostril T). MP.one_resample draws it once: the affine path is
one warpAffine with the final M; the maps path reads the maps back through the composed affine and remaps once. Same placement, more
detail; default OFF."""
import os
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import mouth_pins as MP  # noqa: E402

W, H = 320, 240


def tile():
    rng = np.random.default_rng(7)
    t = np.zeros((120, 160, 3), np.uint8)
    t[20:100, 20:140] = rng.integers(40, 255, (80, 120, 3), dtype=np.uint8)     # fine detail ("teeth")
    t[50:70, 30:130:4] = 255                                                       # thin bright stripes
    return t


def aff(a, s, tx, ty):
    c, d = np.cos(np.radians(a)) * s, np.sin(np.radians(a)) * s
    return np.array([[c, -d, tx], [d, c, ty]], np.float64)


def h(m):
    return np.vstack([m, [0.0, 0.0, 1.0]])


M0 = aff(3.0, 1.05, 70.0, 50.0)
JAW = np.array([[1.0, 0.0, 0.0], [0.0, 1.08, -12.0]])
ROT = aff(-4.0, 1.0, 8.0, 10.0)
T = np.array([[1.0, 0.0, 0.37], [0.0, 1.0, -0.61]])
POST = h(T) @ h(ROT) @ h(JAW)
MF = (POST @ h(M0))[:2]


def chain(t, first):
    w = first
    for a in (JAW, ROT, T):
        w = cv2.warpAffine(w, a, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return w


def detail(img):
    return float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def maps_of(m, shape):
    """the remap maps equal to an affine m (dst -> src): what a bend with no bend would hand over"""
    gy, gx = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float64)
    mi = np.linalg.inv(h(m))
    return ((mi[0, 0] * gx + mi[0, 1] * gy + mi[0, 2]).astype(np.float32),
            (mi[1, 0] * gx + mi[1, 1] * gy + mi[1, 2]).astype(np.float32))


def test_affine_path_is_one_warp_with_the_final_M():
    t = tile()
    first = cv2.warpAffine(t, M0, (W, H), flags=cv2.INTER_LINEAR)
    got = MP.one_resample(t, first, MF, POST, None, None, (W, H), cv2.INTER_LINEAR)
    assert np.array_equal(got, cv2.warpAffine(t, MF, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0))


def test_same_place_as_the_chain_and_sharper():
    t = tile()
    first = cv2.warpAffine(t, M0, (W, H), flags=cv2.INTER_LINEAR)
    old = chain(t, first)
    one = MP.one_resample(t, first, MF, POST, None, None, (W, H), cv2.INTER_CUBIC)
    ref = cv2.warpAffine(t, MF, (W, H), flags=cv2.INTER_LANCZOS4)                 # the best single resample, as the yardstick
    on_o, on_n = old.sum(axis=2) > 120, one.sum(axis=2) > 120                    # the picture's own footprint (the chain smears a faint rim)
    assert (on_o ^ on_n).sum() < 0.03 * on_o.sum()                                 # the same place: edge pixels only
    inner = cv2.erode(on_o.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    err_old = np.abs(old.astype(float) - ref)[inner].mean()
    err_one = np.abs(one.astype(float) - ref)[inner].mean()
    assert err_one < err_old
    assert detail(one) > detail(old) * 1.05


def test_maps_path_composes_through_the_post_affine():
    t = tile()
    mx, my = maps_of(M0, (H, W))
    first = cv2.remap(t, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    got = MP.one_resample(t, first, MF, POST, (mx, my), None, (W, H), cv2.INTER_LINEAR)
    want = cv2.warpAffine(t, MF, (W, H), flags=cv2.INTER_LINEAR)
    inner = cv2.erode((want.sum(axis=2) > 0).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    assert np.abs(got.astype(float) - want)[inner].mean() < 1.0


def test_maps_in_their_roi_box_land_the_same():
    t = tile()
    mx, my = maps_of(M0, (H, W))
    roi = (30, 200, 40, 280)
    first_full = cv2.remap(t, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    first_box = np.zeros_like(first_full)
    first_box[30:200, 40:280] = first_full[30:200, 40:280]
    a = MP.one_resample(t, first_box, MF, POST, (mx[30:200, 40:280], my[30:200, 40:280]), roi, (W, H), cv2.INTER_CUBIC)
    b = MP.one_resample(t, first_box, MF, POST, (mx, my), None, (W, H), cv2.INTER_CUBIC)
    inner = cv2.erode((b.sum(axis=2) > 0).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    d = np.abs(a[inner].astype(int) - b[inner])                      # float32 rounding of the box offset, on remap's 1/32 px grid
    assert d.mean() < 0.05 and (d <= 1).mean() > 0.995


def test_empty_first_is_returned():
    t = tile()
    z = np.zeros((H, W, 3), np.uint8)
    mx, my = maps_of(M0, (H, W))
    assert MP.one_resample(t, z, MF, POST, (mx, my), None, (W, H), cv2.INTER_CUBIC) is z


def test_switch_is_dark_by_default_and_wired():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'os.environ.get("HOUSE_MOUTH_ONE_RESAMPLE", "0")' in src
    assert src.count("if ONE_RESAMPLE:") >= 4                         # jaw, rot, T compose; the rebuild after the nostril
    assert "MP.one_resample(tile, warped, M, _post" in src
