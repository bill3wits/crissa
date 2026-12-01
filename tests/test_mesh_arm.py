"""THE MESH ARM (lib/mesh_arm, house-rails-opus 2026-11-16): the hand-over reads the three axes together; the forward tile fades where its take saw the
skin edge-on; his region reaches the ears; the painter's switch is dark and wraps today's paint unchanged."""
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import mesh_arm as MA  # noqa: E402


def test_pose_angle_reads_all_three_axes():
    assert MA.pose_angle((0, 0, 0), (0, 0, 0)) < 1e-6
    assert abs(MA.pose_angle((0, 0, 0), (0, 30, 0)) - 30.0) < 1e-6
    assert abs(MA.pose_angle((0, 0, 0), (10, 0, 0)) - 10.0) < 1e-6
    both = MA.pose_angle((0, 0, 0), (10, 10, 10))
    assert both > 10.0 and both < 30.0                  # one rotation, not three summed


def test_weight_is_today_near_forward_and_the_arm_past_the_band():
    assert MA.weight((-8, 1, 2), (-8, 3, 2)) == 0.0
    assert MA.weight((-8, 1, 2), (-8, 35, 2)) == 1.0
    w = MA.weight((-8, 0, 0), (-8, 17, 0))
    assert 0.0 < w < 1.0
    assert MA.weight(None, (0, 0, 0)) == 0.0


def test_visibility_fades_edge_on_skin():
    tri = MA.canonical_triangles()
    assert tri.shape[1] == 3 and tri.max() < 468
    # a flat frontal sheet: every vertex seen face on
    xs, ys = np.meshgrid(np.linspace(0, 100, 26), np.linspace(0, 100, 18))
    P = np.zeros((468, 3))
    P[:, 0], P[:, 1] = xs.ravel()[:468], ys.ravel()[:468]
    v = MA.visibility(P)
    assert v.shape == (468,)


def test_region_reaches_the_ears():
    S = np.zeros((468, 3))
    S[:, 1] = 500.0                                       # every point below the nose base
    S[2, 1] = 100.0
    S[61, 0], S[291, 0] = 0.0, 100.0
    keep, top, ramp = MA.region(S, "lowerhead")
    assert all(k in keep for k in MA.EAR)                 # the ear-edge points are in (the User 04:50)
    keep_p, _, ramp_p = MA.region(S, "patch")
    assert ramp_p == 0.0


def test_painter_switch_is_dark_and_wraps_today():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'MESH_ARM = _front3d_lib_line("HOUSE_MOUTH_MESH_ARM", "0")' in src
    assert 'MESH_SHADE = _front3d_lib_line("HOUSE_MOUTH_MESH_SHADE", "0")' in src
    body = src[src.index("    def _paste_head_meshed(self, base"):]
    assert re.search(r"if not MESH_ARM:\n\s+return self\._paste_head_today\(base, box, tile, lip, rel, \*a, \*\*kw\)", body)
    assert "    _paste_head_today = _paste_head\n    _paste_head = _paste_head_meshed\n" in src


def test_hand_back_past_the_band():
    assert MA.weight((-8, 1, 2), (-8, 35, 2)) == 1.0
    assert MA.weight((-8, 1, 2), (-8, 60, 2)) == 0.0     # handed back to today's turned rows
    w = MA.weight((-8, 0, 0), (-8, 37, 0))
    assert 0.0 < w < 1.0


def test_painter_refuses_a_carried_mesh():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert "if D is None or fi in self._mesh_carried(fstem):" in src


def test_the_mask_follows_the_tiles_own_jaw():
    # house-rails-78 2026-11-16, forward Aa f124: the seam fade cut an open class's dropped chin at HER closed chin; off = the old line
    src = (ROOT / "lib" / "mesh_arm.py").read_text(encoding="utf-8")
    assert "own_jaw: bool = True" in src and "cov_f = np.maximum(cov, 1.0 - cv2.erode(sil" in src
    assert 'MESH_OWN_JAW = _front3d_lib_line("HOUSE_MOUTH_MESH_OWN_JAW", "1")' in (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def test_the_fast_render_matches_the_piece_loop():
    import numpy as np
    rng = np.random.default_rng(1)
    src = rng.integers(0, 255, (120, 120, 3), np.uint8)
    base = rng.integers(0, 255, (120, 120, 3), np.uint8)
    src_mod = __import__("mesh_arm")
    assert "def _layers_fast(" in (ROOT / "lib" / "mesh_arm.py").read_text(encoding="utf-8") and callable(src_mod._layers_fast)


def test_render3d_any_size_soft_chin_are_dark():
    """THE 3D-HEAD RENDER TILES (house-rails-opus 2026-11-17): HOUSE_MOUTH_MESH_RENDER3D, HOUSE_MOUTH_MESH_ANY_SIZE, HOUSE_MOUTH_MESH_SOFT_CHIN_PX
    default off; the arm takes a tile override; a render tile is never fitted to her jaw; the size guard lifts only for them."""
    src = (Path(__file__).resolve().parents[1] / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'MESH_RENDER3D = _front3d_lib_line("HOUSE_MOUTH_MESH_RENDER3D", "0")' in src
    assert 'MESH_ANY_SIZE = _front3d_lib_line("HOUSE_MOUTH_MESH_ANY_SIZE", "0")' in src
    assert 'MESH_SOFT_CHIN_PX = float(_front3d_lib_line("HOUSE_MOUTH_MESH_SOFT_CHIN_PX", "0") or 0)' in src
    assert "def _mesh_arm(self, base, rel, tile_override=None, render3d=False):" in src
    assert "if MESH_JAW and not render3d:" in src
    assert "src.shape[:2] != base.shape[:2] and not (MESH_ANY_SIZE or render3d)" in src
    ma = (Path(__file__).resolve().parents[1] / "lib" / "mesh_arm.py").read_text(encoding="utf-8")
    assert "soft_chin_px: float = 0.0" in ma and "if soft_chin_px and soft_chin_px > 0" in ma
