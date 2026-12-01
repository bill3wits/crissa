"""front3d._triangles must keep (nearly) every triangle whatever the points' decimals (helper 2 / house-rails-20, 2026-11-15).
Found on desk v2: the WOO tile soft f127 has an offset (-553.895, -304.577) that puts every coordinate on a .xx5 boundary; the rounded-key lookup (2 decimals, float32
vs float64) dropped ~87 % of the triangles (30 of ~232), so the mouth mask eroded to nothing and MF painted NOTHING on WOO. FAILS on the old lib (149 of ~231 on this
synthetic set), passes on the keyed-by-float32 fix."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import front3d as F  # noqa: E402


def test_triangles_survive_coordinates_on_a_rounding_boundary():
    rng = np.random.default_rng(1)
    P = rng.uniform(60, 130, (124, 2)).round(3) + 0.005          # every coordinate ends in 5 at the third decimal, as the f127 tile's offset made them
    assert len(F._triangles(P)) > 200


def test_triangles_unchanged_for_ordinary_coordinates():
    rng = np.random.default_rng(2)
    P = rng.uniform(60, 130, (134, 2)).round(2)
    assert len(F._triangles(P)) > 230
