"""THE PITCH TERM in the Bezier warp (lib/head_frame.pitch_term_dh; house-rails-opus 2026-11-16). Off = today's maps byte for byte; zero
pitch difference = nothing; chin-up = a shorter upper lip, more under-lip, the corners lower than the lip line (her measured slopes)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import head_frame as HF  # noqa: E402


def _frame(nose=(200.0, 200.0), s=100.0):
    n = np.array(nose)
    return {"nose": n, "chin": n + np.array([0.0, 120.0]), "v": np.array([0.0, s]), "u": np.array([s, 0.0]), "s": s,
            "cheek_l": n + np.array([-60.0, -5.0]), "cheek_r": n + np.array([60.0, -5.0]), "cheek_from": "106"}


def test_off_and_zero_are_today():
    dst, src = _frame(), _frame()
    sol = HF.cheeks_dest_solve(dst, (400, 400))
    a = HF.cheeks_maps_from_solve(sol, src, dst)
    b = HF.cheeks_maps_from_solve(sol, src, dst, pitch=None)
    c = HF.cheeks_maps_from_solve(sol, src, dst, pitch=(-8.0, -8.0, 1.0, 1.0, 0.3))
    for x, y in ((a, b), (a, c)):
        assert np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1])


def _sample_y(dst, sol, pitch, x, y):
    src = _frame()
    mx, my = HF.cheeks_maps_from_solve(sol, src, dst, pitch=pitch)
    return float(my[int(y), int(x)])


def test_chin_up_shortens_the_upper_lip_and_drops_the_corners():
    dst = _frame()
    sol = HF.cheeks_dest_solve(dst, (400, 400))
    H = 120.0
    # the dest pixel at the measured upper-lip height (tile at -8): with the frame 10 deg more chin-up, it samples the source LOWER (the source
    # upper lip sits below the dest's, i.e. the dest upper lip is higher = a shorter nose-to-lip on her face)
    ul = 200.0 + H * (0.1925 - 0.00411 * -8)
    same = _sample_y(dst, sol, (-8.0, -8.0, 1.0, 1.0, 0.3), 200, ul)
    up = _sample_y(dst, sol, (-8.0, 2.0, 1.0, 0.0, 0.3), 200, ul)
    assert up > same + 1.0
    # the corners: at the lip line, off centre, the corner term alone makes the dest sample the source HIGHER (dest corners lower)
    st = 200.0 + H * (0.3091 - 0.00283 * -8)
    c_off = _sample_y(dst, sol, (-8.0, 2.0, 0.0, 0.0, 0.3), 160, st)
    c_on = _sample_y(dst, sol, (-8.0, 2.0, 0.0, 1.0, 0.3), 160, st)
    assert c_on < c_off - 1.0
    # and nothing moves above the nose base
    assert abs(_sample_y(dst, sol, (-8.0, 2.0, 1.0, 1.0, 0.3), 200, 190) - _sample_y(dst, sol, None, 200, 190)) < 1e-3


def test_clamped_and_refuses_crossed_knots():
    dst = _frame()
    t = np.full((3, 3), 0.5)
    h = np.linspace(0, 100, 9).reshape(3, 3)
    assert HF.pitch_term_dh(t, h, dst, -8.0, -8.0) is None
    big = HF.pitch_term_dh(t, h, dst, -8.0, 80.0)
    lim = HF.pitch_term_dh(t, h, dst, -8.0, -8.0 + HF.PITCH_TERM_CLAMP)
    assert big is not None and np.allclose(big, lim)
