"""HIS HAND STILL MOVES THE TILE UNDER MF PASTE (2026-11-15). The User, on his own Mobile library: "my v axis does nothing to the tile";
"okay please fix looks terrible". The mesh landing replaced today's landing whole, so the nose_u / nose_v dial and the cell pin were thrown away."""
import ast
from pathlib import Path

import numpy as np

SRC = (Path(__file__).resolve().parents[1] / "scripts" / "house-conductor.py").read_text()


def _fn(name):
    for n in ast.walk(ast.parse(SRC)):
        if isinstance(n, ast.FunctionDef) and n.name == name:
            g = {"np": np}
            exec(ast.get_source_segment(SRC, n), g)
            return g[name]
    raise KeyError(name)


def test_the_dial_and_the_pin_add_up_on_top_of_the_mesh_landing():
    hand = _fn("paste_hand_px")
    assert hand((0.0, -4.5), None) == (0.0, -4.5)                 # his v dial alone: the tile goes up 4.5 px
    assert hand(None, (2.0, 1.0)) == (2.0, 1.0)                   # a saved cell pin alone
    assert hand((1.0, -4.5), (2.0, 1.0)) == (3.0, -3.5)           # both
    assert hand(None, None) == (0.0, 0.0) and hand("x", (1,)) == (0.0, 0.0)      # nothing set, or nonsense: the mesh landing as it is


def test_the_seam_is_in_the_paste_branch_and_has_a_kill_switch():
    a = SRC.index("_Mp = self._front3d_pose_affine(tile, rel)")
    b = SRC.index('maps, Maff, path = None, _Mp, "affine"')
    seam = SRC[a:b]
    assert "if FRONT3D_PASTE_HAND:" in seam and "paste_hand_px(self._nudge_px(dst)" in seam and "_Mp[:, 2] += (_hx, _hy)" in seam
    assert 'FRONT3D_PASTE_HAND = os.environ.get("HOUSE_MOUTH_FRONT3D_PASTE_HAND", "1")' in SRC


def test_the_scale_dial_resizes_the_tile_about_its_own_lips():
    """the User 2026-11-15: "scale slide did nothing as well" """
    scale = _fn("paste_hand_scale")
    M = np.array([[2.0, 0.0, 100.0], [0.0, 2.0, 50.0]])               # tile px -> paint px: twice the size, shifted
    c = (10.0, 20.0)                                                  # the tile's lip-line centre, tile px
    lands = M @ np.array([10.0, 20.0, 1.0])
    big = scale(M, 1.25, c)
    assert np.allclose(big[:, :2], M[:, :2] * 1.25)                   # a quarter bigger
    assert np.allclose(big @ np.array([10.0, 20.0, 1.0]), lands)      # and her mouth has not moved
    corner = np.array([0.0, 0.0, 1.0])
    assert np.allclose((big @ corner) - lands, 1.25 * ((M @ corner) - lands))      # everything else moves away from the lips by the same factor
    assert np.allclose(scale(M, 1.0, c), M)                           # 1.00 on the dial is the mesh's size exactly
    a = SRC.index("_Mp = self._front3d_pose_affine(tile, rel)")
    b = SRC.index('maps, Maff, path = None, _Mp, "affine"')
    assert "paste_hand_scale(_Mp, float(MOUTH_SCALE), _c)" in SRC[a:b] and "abs(float(MOUTH_SCALE) - 1.0) > 1e-6" in SRC[a:b]
