"""One front tile posed in 3D (lib/front3d, house-rails-75 2026-11-13; LATERAL tester, dark). The User: "if we could spin one forward face
tile like this our lives could be extremely simple". The pose IS the landing; dark by default; a missing sidecar paints as before."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import front3d as F3  # noqa: E402


def _mesh(n=478, seed=1):
    rng = np.random.default_rng(seed)
    P = np.zeros((n, 3))
    P[:, 0] = rng.uniform(80, 220, n)
    P[:, 1] = rng.uniform(60, 240, n)
    P[:, 2] = rng.uniform(-20, 20, n)
    # a mouth: corners, lips, nose base, chin in the right places
    P[F3.LIP_L] = [120, 170, 0]
    P[F3.LIP_R] = [180, 170, 0]
    P[F3.LIP_UP] = [150, 165, -5]
    P[F3.LIP_LO] = [150, 175, -5]
    P[F3.NOSE_BASE] = [150, 130, -10]
    P[F3.CHIN] = [150, 220, 0]
    return P


def test_identity_pose_paints_the_tile_back_in_place():
    S = _mesh()
    tile = np.full((300, 300, 3), 200, np.uint8)
    base = np.zeros((300, 300, 3), np.uint8)
    out, info = F3.render(tile, S, base, S.copy())
    assert out is not None and out.shape == base.shape
    assert abs(info["scale"] - 1.0) < 1e-6
    assert out[170, 150].mean() > 150, "the mouth centre carries the tile's pixels"
    assert out[10, 10].mean() == 0, "outside the mouth region the film stays"


def test_the_sidecar_reader_and_the_dark_switch(tmp_path):
    (tmp_path / "clip-x.mesh478.json").write_text(json.dumps({"frames": [{"i": 0, "pts": None}, {"i": 2, "pts": [[1, 2, 3]] * 478}]}))
    fr = F3.mesh_frames(tmp_path, "clip-x")
    assert fr[0] is None and fr[1] is None and fr[2].shape == (478, 3)
    assert F3.mesh_frames(tmp_path, "clip-none") == []
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'FRONT3D = _front3d_lib_line("HOUSE_MOUTH_FRONT3D", "0")' in src          # dark by default; the library's turn-fill.env line or the env (11-14)
    i = src.index("ONE FRONT TILE POSED IN 3D (lib/front3d; house-rails-75")
    assert '(FRONT3D_SCOPE == "front" and self._front3d_front())' in src[i:i + 1200] and '(FRONT3D_SCOPE == "forward" and "_forward_" in Path(str(rel)).name)' in src[i:i + 1200], \
        "scope 'front' (default, 11-14) = the painter's own front frames; 'forward' = front-cut tiles only, as the morning tester"


def test_a_seek_reads_head_velocity_from_the_film_not_the_last_visited_frame():
    """head_alpha's velocity was the box jump from the LAST VISITED frame: a seek read as a head move and, on a held frame (cached per frame),
    never decayed (7a f113 -> every later held frame 'head moving (64 w/s)', film until restart). Under HOUSE_MOUTH_VEL_SEEK_FRESH a
    non-contiguous frame rebuilds it from the film's own frames i-3..i (PITCH_FOLD_SEEK_FRESH's rule). Dark by default."""
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'VEL_SEEK_FRESH = os.environ.get("HOUSE_MOUTH_VEL_SEEK_FRESH", "0")' in src
    i = src.index("A SEEK DECIDES FROM ITS OWN FRAME (house-rails-75 2026-11-13")
    block = src[i:i + 1800]
    assert "int(self.i) - int(_li) not in (0, 1)" in block and "for j in range(max(0, int(self.i) - 3), int(self.i)):" in block
    assert "self._vel_i, self._vel_key = int(self.i), self.key" in block


def test_nos_anchors_pick_her_near_side_and_never_a_lip():
    """the User 2026-11-13: "nailed it with the nostril" - the NOS fit is the near nostril + nose base + near jaw angle; lips weigh nothing"""
    D = _mesh()
    D[F3.NOSE_TIP] = [200, 140, -30]          # nose pointing to image right: her near side is the LEFT (129)
    D[129] = [120, 135, -5]; D[358] = [190, 135, -5]
    assert F3.nos_anchors(D) == F3.NOS_LEFT
    D[F3.NOSE_TIP] = [100, 140, -30]
    assert F3.nos_anchors(D) == F3.NOS_RIGHT
    for idx in (F3.NOS_LEFT, F3.NOS_RIGHT):
        assert not set(idx) & {F3.LIP_L, F3.LIP_R, F3.LIP_UP, F3.LIP_LO, 0, 17, F3.CHIN}


def test_render_with_nos_anchors_and_the_tile_bounds():
    S = _mesh()
    tile = np.full((300, 300, 3), 200, np.uint8)
    base = np.zeros((300, 300, 3), np.uint8)
    out, info = F3.render(tile, S, base, S.copy(), anchors="nos")
    assert out is not None and info["anchors"] == "nos" and abs(info["scale"] - 1.0) < 1e-6
    small = np.full((150, 300, 3), 200, np.uint8)            # a tile cut above the chin: no vertex outside its own picture is drawn
    out2, info2 = F3.render(small, S, base, S.copy(), width=2.2)
    assert out2 is None or out2[230:, :].max() == 0


def test_the_conductor_carries_the_nostril_attach_and_the_nos_switches():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'self._turn_cfg().get("attach") in ("nostril", "nose")' in src and "def _nostril_points(" in src and "HOUSE_MOUTH_NOSTRIL_REPORT" in src and "nostril_miss_px" in src and 'get("lip_seat", True) is False' in src
    assert 'HOUSE_MOUTH_FRONT3D_ANCHOR", "nos"' in src and 'HOUSE_MOUTH_FRONT3D_SCOPE", "front"' in src
    assert (ROOT / "scripts" / "mesh478-sidecar.py").exists()


def test_the_nostril_is_the_ruled_turned_anchor_and_the_lip_never_wins():
    """the User 2026-11-13: "so no profile pins to render's lip"; "yes to align nostril code. yes on mesh". Default ON where the mesh sidecars
    exist (a library without them paints as before); HOUSE_MOUTH_TURN_NOSTRIL=0 = today's landing; the double nostril is reported by default."""
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'TURN_NOSTRIL = os.environ.get("HOUSE_MOUTH_TURN_NOSTRIL", "1")' in src
    assert '_nos_want = self._turn_cfg().get("attach") in ("nostril", "nose") or TURN_NOSTRIL' in src
    assert 'os.environ.get("HOUSE_MOUTH_NOSTRIL_REPORT", "1")' in src
    i = src.index("# THE NEAR NOSTRIL, MEASURED ON THE WARPED PICTURE (")
    block = src[i:src.index("# THE EDGE DIAL WORKS HERE TOO", i)]        # to the block's end (it grew a windowed search 11-13)
    # the shift is applied to the PICTURE (and its footprint and M), after the bend / jaw / rot warps - never to the lip anchor
    assert "warped = cv2.warpAffine(warped, _T" in block and "M[:, 2] += _d" in block and "_jawS, _rotS" in block
    assert "anchor" not in block.split("_T = np.array")[1].split("dbg[")[0], "the nostril shift never re-pins a lip anchor"


def test_an_aligned_tile_keeps_its_own_lips_past_her_profile():
    """the User 2026-11-13 on the aligned 45L-true frame: "here the right lip gets clipped. Left lowered survives". Under the nostril alignment
    the cover is her outline UNION the tile's own outer lip loop as landed (picture only, never its backdrop); lip_clip_px reports what her
    outline alone would have cut; kill HOUSE_MOUTH_TILE_LIPS_KEEP=0."""
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = src.index("# THE TILE'S OWN LIPS ARE KEPT WHOLE")
    block = src[i:src.index("gi = int(round(g))", i)]                      # to the block's end (it runs in the lip loop's box since 11-13)
    assert 'dbg["lip_clip_px"]' in block and "np.maximum(mask[_by0:_by1, _bx0:_bx1], _lf)" in block and "_have" in block
    assert 'HOUSE_MOUTH_TILE_LIPS_KEEP' in block and "_nos_want" in block
    assert '"tile_lips": np.asarray(S[_outer, :2]' in src, "the tile's outer lip loop comes from its source take's mesh"


def test_a_turned_frame_with_no_face_mesh_keeps_her_film_never_the_lip_pin(tmp_path):
    """house-rails-38's ruling 11-13 under the User's "so no profile pins to render's lip" / "photons do not smooth": on a take that carries
    mesh sidecars, a turned frame where the landmarker found no face paints her film (no lip-pinned fallback, nothing from another frame)."""
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = src.index("NO MESH ON A TURNED FRAME = HER FILM")
    block = src[i - 400:i + 1200]
    assert "self._turned_frame_has_no_mesh()" in block and "return self._fade_out(base)" in block and "NOSTRIL_NO_MESH_FILM" in block
    assert 'HOUSE_MOUTH_NOSTRIL_NO_MESH_FILM", "1"' in src
    (tmp_path / "clip-x.mesh478.json").write_text(json.dumps({"frames": [{"i": 0, "pts": [[1, 2, 3]] * 478}, {"i": 1, "pts": None}]}))
    fr = F3.mesh_frames(tmp_path, "clip-x")
    assert fr[0] is not None and fr[1] is None, "the reader says which frames have no face"
