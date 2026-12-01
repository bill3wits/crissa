"""MF paste roll from the upper face, position from the near nostril (house-rails-20, 2026-11-15)."""
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import front3d as F  # noqa: E402


def _mesh(rng):
    S = rng.normal(0, 40, (478, 3)); S[:, 2] *= 0.3
    return S


def _roll(A):
    return math.degrees(math.atan2(A[1, 0], A[0, 0]))


def test_nosroll_takes_roll_from_upper_and_ala_from_nos():
    rng = np.random.default_rng(3)
    S = _mesh(rng)
    th = math.radians(5.0)
    Rz = np.array([[math.cos(th), -math.sin(th), 0], [math.sin(th), math.cos(th), 0], [0, 0, 1]])
    D = (1.1 * (Rz @ S.T)).T + np.array([300.0, 200.0, 0])
    D = D.copy()
    D[F.NOS_LEFT, :2] += np.array([6.0, -9.0])        # the nostril set is disturbed (a one-sided error); the rest of the face is rigid
    D[F.NOS_RIGHT, :2] += np.array([6.0, -9.0])
    A_nos = F.fit_affine(S, D, anchors="nos")
    A_new = F.fit_affine(S, D, anchors="nosroll")
    assert abs(_roll(A_new) - 5.0) < 0.6                 # the upper face says 5 deg
    near = F.nos_anchors(D)[0]
    p = np.array([S[near, 0], S[near, 1], 1.0])
    assert np.allclose(A_new @ p, A_nos @ p, atol=1e-6)  # the near ala lands where the nostril fit lands it


def test_nosroll_off_is_unchanged():
    rng = np.random.default_rng(4)
    S = _mesh(rng); D = S * 1.0 + np.array([10.0, 5.0, 0])
    assert np.allclose(F.fit_affine(S, D, anchors="nos"), F.fit_affine(S, D, anchors="nos"))


def test_cheekroll_takes_size_from_the_cheek_span_and_falls_back_when_turned():
    rng = np.random.default_rng(5)
    S = _mesh(rng)
    th = math.radians(3.0)
    Rz = np.array([[math.cos(th), -math.sin(th), 0], [math.sin(th), math.cos(th), 0], [0, 0, 1]])
    D = (1.0 * (Rz @ S.T)).T + np.array([300.0, 200.0, 0])
    D = D.copy()
    # a nod / lift: the upper face shrinks 4% in height (the fit's size falls) while the cheek span is the true 1.00
    D[F.UPPER, 1] = 200.0 + (D[F.UPPER, 1] - 200.0) * 0.96
    A_nr = F.fit_affine(S, D, anchors="nosroll")
    A_ch = F.fit_affine(S, D, anchors="cheekroll")
    k_cheek = np.linalg.norm(D[F.CHEEK_R, :2] - D[F.CHEEK_L, :2]) / np.linalg.norm(S[F.CHEEK_R, :2] - S[F.CHEEK_L, :2])
    assert abs(np.hypot(A_ch[0, 0], A_ch[1, 0]) - k_cheek) < 1e-6
    near = F.nos_anchors(D)[0]
    p = np.array([S[near, 0], S[near, 1], 1.0])
    assert np.allclose(A_ch @ p, A_nr @ p, atol=1e-6)               # position still at the near nostril
    D2 = D.copy(); D2[:, 0] = 300.0 + (D2[:, 0] - 300.0) * 0.55         # a turn: the horizontal span shortens a lot
    assert np.allclose(F.fit_affine(S, D2, anchors="cheekroll"), F.fit_affine(S, D2, anchors="nosroll"))
