"""MF PASTE (the User 2026-11-15, desk video: "MF paste is better ... Masks are best to the cheek"): MF supplies only the LANDING on a front frame, today's paste stack paints it.
DARK: HOUSE_MOUTH_FRONT3D_PASTE (the library's switch, env first then turn-fill.env), default 0; kill = leave it 0."""
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import front3d as F  # noqa: E402

SRC = (ROOT / "scripts" / "house-conductor.py").read_text()


def _mesh(seed=0):
    rng = np.random.default_rng(seed)
    return rng.uniform(0, 100, (478, 3))


def test_fit_is_a_similarity_with_no_shear_and_recovers_a_known_transform():
    S = _mesh()
    ang, sc, t = np.deg2rad(7.0), 1.13, np.array([40.0, -12.0])
    R2 = sc * np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    D = S.copy()
    D[:, :2] = (R2 @ S[:, :2].T).T + t
    D[:, 2] = sc * S[:, 2]                      # a true 3D similarity (z scaled with x, y), as the fit assumes
    idx = [1, 4, 10, 33, 61, 152, 199, 234, 263, 291, 454]
    A = F.fit_affine(S, D, anchors=idx)
    assert A is not None and abs(F.shear_of(A) - 1.0) < 1e-6
    assert np.allclose(A[:, :2], R2, atol=1e-3) and np.allclose(A[:, 2], t, atol=1e-2)


def test_shear_of_sees_a_shear():
    assert F.shear_of(np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])) == 1.0
    assert F.shear_of(np.array([[1.0, 0.4, 0.0], [0.0, 1.0, 0.0]])) > 1.1


def test_the_switch_is_the_librarys_and_default_off():
    assert re.search(r'^FRONT3D_PASTE = _front3d_lib_line\("HOUSE_MOUTH_FRONT3D_PASTE", "0"\)', SRC, re.M)         # env first, else turn-fill.env, else 0


def test_paste_lands_front_frames_only_and_the_oval_never_runs_on_them():
    assert "if FRONT3D_PASTE and tri is None and self._front3d_front():" in SRC                                 # front frames, the same hand-off test the oval uses
    assert "if FRONT3D and not (FRONT3D_PASTE and self._front3d_front()) and" in SRC                              # the oval keeps every other frame it ran on (scope all / forward)
    i, j = SRC.index("if FRONT3D_PASTE and tri is None"), SRC.index("_Mp = self._front3d_pose_affine(tile, rel)")
    assert j > i and 'maps, Maff, path = None, _Mp, "affine"' in SRC                                             # then today's alpha / chin cut / jaw handling run on that landing
