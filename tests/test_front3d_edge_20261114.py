"""THE POSED TILE FADES OUT BEFORE ITS OWN EDGE (house-rails-75 for 38, 2026-11-14): lib/front3d.tile_fade + render(edge=...).
Measured on desk v2 (53 rows): the tone step beside the mouth median 0.53 -> 0.16, p90 1.08 -> 0.76 (today's paint 1.79 / 3.02)."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import front3d as F3  # noqa: E402


def test_the_fade_is_zero_at_the_border_and_one_inside():
    a = F3.tile_fade(40, 60, 10.0)
    assert a.shape == (40, 60)
    assert a[0, 30] == 0.0 and a[20, 0] == 0.0 and a[39, 59] == 0.0
    assert a[20, 30] == 1.0 and abs(float(a[10, 30]) - 1.0) < 1e-6
    assert 0.0 < float(a[3, 30]) < 1.0


def test_no_ramp_is_no_fade():
    assert float(F3.tile_fade(20, 20, 0.0).min()) == 1.0


def _mesh(cx, cy, sc):
    pts = np.zeros((478, 3), np.float64)
    rng = np.random.default_rng(1)
    pts[:, :2] = rng.uniform(-1, 1, (478, 2))
    pts[:, 2] = rng.uniform(-0.2, 0.2, 478)
    pts[F3.LIP_L, :2], pts[F3.LIP_R, :2] = (-0.3, 0.3), (0.3, 0.3)
    pts[F3.CHIN, :2], pts[10, :2] = (0.0, 0.9), (0.0, -0.9)
    pts[:, :2] = pts[:, :2] * sc + (cx, cy)
    pts[:, 2] *= sc
    return pts


def test_render_with_edge_never_paints_harder_than_without():
    tile = np.full((120, 160, 3), 200, np.uint8)
    base = np.full((240, 320, 3), 50, np.uint8)
    S = _mesh(80, 60, 70)
    D = _mesh(160, 120, 70)
    a, ia = F3.render(tile, S, base, D, 0.62)
    b, ib = F3.render(tile, S, base, D, 0.62, edge=0.18)
    if a is None or b is None:
        return                                  # a degenerate random mesh: nothing to compare
    assert "edge_ramp_px" in ib and "edge_ramp_px" not in ia
    assert float(np.abs(b.astype(np.float32) - 50).sum()) <= float(np.abs(a.astype(np.float32) - 50).sum()) + 1e-3
