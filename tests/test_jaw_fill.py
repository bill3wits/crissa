"""THE JAW FILL (lib/jaw_fill, house-rails-opus 2026-11-16; the User on Crissa Mobile's up tilts: "keep jaw corners pinned and chin pinned should
give dimensions for stretched tile"; "The tile needs to stay pinned and expand at the lower end to fill jaw as it appears behind it")."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import jaw_fill as JF  # noqa: E402

P = np.array([[50, 50], [150, 50], [100, 100], [60, 150], [140, 150], [100, 170]], float)


def test_held_points_are_identity():
    f = JF.field(P, P, (0, 0, 200, 200), step=4)
    x0, y0, sx, sy = f
    yy, xx = np.mgrid[0:200, 0:200]
    assert float(np.abs(sx - xx).max()) < 1e-3 and float(np.abs(sy - yy).max()) < 1e-3


def test_the_chin_goes_where_it_is_sent_and_the_lips_stay():
    Q = P.copy(); Q[5] = [100, 185]
    img = np.zeros((200, 200), np.float32); img[170, 100] = 1.0; img[100, 100] = 2.0
    out = JF.apply(img, JF.field(P, Q, (0, 0, 200, 200), step=4))
    assert abs(float(out[185, 100]) - 1.0) < 0.3 and abs(float(out[100, 100]) - 2.0) < 1e-3


def test_one_resample_through_the_landing():
    A = np.array([[1.0, 0.0, 10.0], [0.0, 1.0, 20.0]])
    tile = np.zeros((100, 100), np.float32); tile[50, 50] = 1.0
    out = np.zeros((200, 200), np.float32); out[70, 60] = 1.0              # warpAffine's own picture of the tile
    got = JF.apply_affine(tile, A, JF.field(P, P, (0, 0, 200, 200), step=4), out)
    assert float(got[70, 60]) > 0.99


def test_the_chin_never_stops_above_hers():
    jaw = np.array([[float(k * 10), 100.0] for k in range(len(JF.JAW))])
    t = JF.targets(jaw, (60, 0), (60, 100), d_tile=0.0, d_her=0.12)      # a closed tile on a frame whose filmed jaw is open: fill to her chin
    assert np.allclose(t, jaw)
    t2 = JF.targets(jaw, (60, 0), (60, 100), d_tile=0.23, d_her=0.0)     # an open class keeps its drop at the chin, none at the corners
    assert abs(t2[6][1] - 123.0) < 1e-6 and abs(t2[0][1] - 100.0) < 1e-6


def test_dark_by_default():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'JAW_FILL = _front3d_lib_line("HOUSE_MOUTH_JAW_FILL", "0")' in src
    assert "if JAW_FILL:                     # THE SHARED TILT PIN + JAW FILL on the mesh's landing" in src


def test_jaw_weight_round_is_dark_and_flat_at_the_chin(monkeypatch):
    """HOUSE_MOUTH_JAW_WEIGHT (house-rails-opus 2026-11-17, the User: 'her chin looks a bit pointed'): default = the tent byte for byte; cos = a bell,
    1 at the chin, 0 at the corners, flat at the chin (its neighbours carry almost all of the drop: no kink)."""
    import jaw_fill as JF
    m = (len(JF.JAW) - 1) // 2
    monkeypatch.delenv("HOUSE_MOUTH_JAW_WEIGHT", raising=False)
    tent = [JF.jaw_weight(k) for k in range(len(JF.JAW))]
    assert tent == [1.0 - abs(k - m) / m for k in range(len(JF.JAW))]
    monkeypatch.setenv("HOUSE_MOUTH_JAW_WEIGHT", "cos")
    cos = [JF.jaw_weight(k) for k in range(len(JF.JAW))]
    assert cos[m] == 1.0 and abs(cos[0]) < 1e-9 and abs(cos[-1]) < 1e-9
    assert cos[m - 1] > tent[m - 1] + 0.05 and cos[m + 1] > tent[m + 1] + 0.05     # the chin's neighbours drop with it
    assert all(c >= t - 1e-9 for c, t in zip(cos[m - 3:m + 4], tent[m - 3:m + 4]))


def test_jaw_weight_arc_moves_her_chin_arc_whole(monkeypatch):
    """HOUSE_MOUTH_JAW_WEIGHT=arc: the chin arc (176 148 152 377 400) takes the whole drop, the corners none: a jaw fit then lowers HER chin shape
    unchanged (the angle at 152 between 176 and 400 is hers)."""
    import jaw_fill as JF
    monkeypatch.setenv("HOUSE_MOUTH_JAW_WEIGHT", "arc")
    w = [JF.jaw_weight(k) for k in range(len(JF.JAW))]
    m = (len(JF.JAW) - 1) // 2
    assert w[m - 2:m + 3] == [1.0] * 5 and abs(w[0]) < 1e-9 and abs(w[-1]) < 1e-9
    her = np.array([[100.0 + 20 * k, 200.0 + 30 * np.sin(np.pi * k / 12)] for k in range(len(JF.JAW))])
    tg = JF.targets(her, np.array([220.0, 100.0]), her[m], 0.4, 0.0)
    d = tg[m - 2:m + 3] - her[m - 2:m + 3]
    assert np.allclose(d, d[0])                       # the arc moved as one piece
