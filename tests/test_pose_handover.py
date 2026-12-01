"""THE HAND-OVER, ONE PLACE + THE MESH ARM'S JAW FILL (house-rails-opus 2026-11-16, house-rails-78 / the User after the paid up-tilt tester)."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import pose_peg as PG  # noqa: E402

TILE = {"pitch": -9.0, "yaw": 1.2, "roll": 1.7}


def _at(up=0.0, yaw=0.0, roll=0.0):
    return {"pitch": TILE["pitch"] + up, "yaw": TILE["yaw"] + yaw, "roll": TILE["roll"] + roll}


def test_config_is_the_measured_up_row_and_honest_blanks():
    c = json.loads((ROOT / "config" / "pose-handover.json").read_text())
    up = c["axes"]["up"]
    assert (up["pin_to"], up["mesh_to"]) == (8, 30) and "MEASURED" in up["state"]
    for ax in ("down", "yaw", "roll"):
        assert c["axes"][ax]["pin_to"] is None and c["axes"][ax]["mesh_to"] is None and "not yet measured" in c["axes"][ax]["state"]


def test_up_row_pin_mesh_hold():
    assert PG.handover(TILE, _at(up=5))["method"] == "pin"
    assert PG.handover(TILE, _at(up=8))["w_mesh"] == 0.0
    h = PG.handover(TILE, _at(up=10))
    assert 0.0 < h["w_mesh"] < 1.0 and h["keep"] == 1.0
    assert PG.handover(TILE, _at(up=20))["method"] == "mesh"
    assert PG.handover(TILE, _at(up=30))["keep"] == 1.0
    assert 0.0 < PG.handover(TILE, _at(up=32))["keep"] < 1.0
    assert PG.handover(TILE, _at(up=40))["method"] == "hold"


def test_unmeasured_axes_decide_nothing_and_come_back_as_rest():
    h = PG.handover(TILE, _at(up=-12, yaw=25))          # a down + turn frame: neither row measured
    assert h["ruled"] == [] and h["method"] == "pin" and h["keep"] == 1.0
    assert abs(h["rest_angle"] - h["diff"]["angle"]) < 1e-6
    h = PG.handover(TILE, _at(up=20, yaw=10))           # up is ruled; the yaw share goes back to the caller's own rule
    assert h["ruled"] == ["up"] and 9.0 < h["rest_angle"] < 11.0


def test_no_angles_no_handover():
    assert PG.handover(None, _at()) is None
    assert PG.handover(TILE, {"pitch": None, "yaw": 0, "roll": 0}) is None




def test_jaw_to_hers_holds_lips_and_lands_the_chin():
    import jaw_fill as JF
    import mesh_arm as MA
    rng = np.random.default_rng(1)
    D = np.zeros((468, 3))
    D[:, 0] = rng.uniform(300, 420, 468); D[:, 1] = rng.uniform(500, 700, 468)
    D[1, :2] = (360, 560); D[JF.CHIN, :2] = (360, 760)
    Q = D.copy(); Q[list(JF.JAW), 1] -= 30.0           # the posed tile's jaw line 30 px above hers (the up tilt's second line)
    Q2, info = MA.jaw_to_hers(Q, D, 0.0, 0.2)          # a closed tile on her open film: fill to her chin
    assert np.allclose(Q2[list(JF.HELD), :2], Q[list(JF.HELD), :2])
    assert abs(info["chin_after"]) < 0.5 and info["chin_target"] == 0.0 and info["chin_before"] < -25
    Q3, info3 = MA.jaw_to_hers(Q, D, 0.3, 0.1)         # an open class keeps the drop it has beyond hers
    assert abs(info3["chin_after"] - info3["chin_target"]) < 0.5 and info3["chin_target"] > 0


def test_switches_are_dark_by_default():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'MESH_JAW = _front3d_lib_line("HOUSE_MOUTH_MESH_JAW", "0")' in src
    assert 'POSE_HANDOVER = _front3d_lib_line("HOUSE_POSE_HANDOVER", "0")' in src
    body = src.split("    def _paste_head_meshed(")[1].split("    def _paste_head_meshed_arm(")[0]
    assert "if not POSE_HANDOVER:\n            return self._paste_head_meshed_arm(" in body
    assert "_paste_head = _paste_head_meshed" in src
    ma = (ROOT / "lib" / "mesh_arm.py").read_text()
    assert "place: bool = False, jaw=None, chin_keep: bool = False, chin_fade: float = 0.10,\n           chin_drop: tuple = (0.10, 0.20), chin_side=None" in ma and "if jaw is not None and mode != \"patch\":" in ma


def test_chin_keep_weight_is_about_equal_drops():
    import mesh_arm as MA
    assert MA.chin_keep_weight(0.0, 0.0) == 1.0                  # closed on closed: her chin
    assert MA.chin_keep_weight(0.004, 0.11) >= 0.95              # closed on her rest-open loop: her chin
    assert MA.chin_keep_weight(0.23, 0.0) == 0.0                 # open class past her closed jaw: the tile's chin
    assert MA.chin_keep_weight(0.0, 0.32) == 0.0                 # closed class on her OPEN talking jaw: the fitted tile chin (the face ends shorter)
    assert 0.0 < MA.chin_keep_weight(0.15, 0.0) < 1.0


def test_chin_keep_alpha_ends_above_her_chin_pad():
    import mesh_arm as MA
    D = np.zeros((468, 3)); D[1, :2] = (100, 100); D[152, :2] = (100, 300); D[17, :2] = (100, 220); D[18, :2] = (100, 235)
    Q = D.copy()
    a, info = MA.chin_keep_alpha(D, Q, (400, 200), 100.0)
    assert a[150, 100] == 1.0 and a[290, 100] == 0.0               # her lips painted, her chin pad and chin her film
    assert info["cut_from"] > 120 and info["cut_to"] >= 135


def test_chin_keep_is_dark():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'MESH_CHIN_KEEP = _front3d_lib_line("HOUSE_MOUTH_MESH_CHIN_KEEP", "0")' in src
    assert "chin_keep=bool(MESH_CHIN_KEEP and _jaw is not None)" in src


def test_chin_keep_room_needs_space_above_her_fold():
    import mesh_arm as MA
    D = np.zeros((468, 3)); D[1, :2] = (100, 100); D[152, :2] = (100, 300); D[18, :2] = (100, 235)
    Q = np.zeros((468, 3))
    Q[17, :2] = (100, 215); assert MA.chin_keep_room(D, Q, 100.0) == 1.0     # 20 px of room (> 0.10 mouth widths)
    Q[17, :2] = (100, 235); assert MA.chin_keep_room(D, Q, 100.0) == 0.0     # the open lower lip on her fold (the d15 AH arc)


def test_pin_chin_keep_is_dark_and_keeps_the_taper_named():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'PIN_CHIN_KEEP = _front3d_lib_line("HOUSE_MOUTH_PIN_CHIN_KEEP", "0")' in src
    assert 'PIN_CHIN_FADE = float(_front3d_lib_line("HOUSE_MOUTH_PIN_CHIN_FADE", "0.20")' in src
    body = src.split("    def _chin_cuts(")[1].split("\n    def ")[0]
    assert "taper = self._chin_keep(rel, dst, rb)" in body and "if not PIN_CHIN_KEEP:\n            return taper" in body
    assert "_cc = self._chin_cuts(rel, dst, _rb) if _cc_on else None" in src
    assert "    def _chin_keep(self, rel: str, dst: dict, rb=None):" in src


def test_chin_keep_drop_window_is_one_knob_both_paths():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert '_front3d_lib_line("HOUSE_MOUTH_CHIN_KEEP_DROP", "0.13,0.17")' in src
    assert 'chin_keep_weight(ch["d_t"], ch["d_h"], CHIN_KEEP_DROP[0], CHIN_KEEP_DROP[1])' in src
    assert "chin_drop=CHIN_KEEP_DROP," in src
    import mesh_arm as MA
    assert MA.chin_keep_weight(0.004, 0.14, 0.13, 0.17) == 1.0 or MA.chin_keep_weight(0.004, 0.14, 0.13, 0.17) > 0.9


def _chin_side_fn(hold):
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    body = src.split("    def _chin_side(")[1].split("\n    def ")[0]
    code = "\n".join(l[4:] if l.startswith("    ") else l for l in ("def _chin_side(" + body).splitlines())
    ns = {"CHIN_HOLD": hold}
    exec(code, ns)
    return ns["_chin_side"]


def test_chin_side_holds_n_frames_and_a_seek_is_fresh():
    f = _chin_side_fn(3)

    class P:
        key = "c"
        i = 0
    p = P()
    seq = []
    for i, raw in enumerate([1, 1, 0, 1, 1, 0, 1, 1, 1, 1]):
        p.i = i
        seq.append(f(p, "pin", raw))
    assert seq == [1, 1, 0, 0, 0, 0, 0, 0, 1, 1]          # to the tile's chin at once; back to hers only after 3 frames in a row want it
    p.i = 9
    assert f(p, "pin", 0) == 0.0                         # a repaint that says tile goes to the tile at once (never her chin on a tile frame)
    p.i = 50
    assert f(p, "pin", 1) == 1.0                         # a seek: fresh from this frame


def test_chin_hold_is_dark():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert '_front3d_lib_line("HOUSE_MOUTH_CHIN_HOLD", "0")' in src
    assert "if CHIN_HOLD > 0:\n            kd = self._chin_side(\"pin\", kd)" in src


def test_up_chin_cut_is_dark_and_floors_the_side():
    """HOUSE_MOUTH_UP_CHIN_CUT (the User 2026-11-17, cut under the lips on up tilts): dark by default; when on, the side is at least the tilt pin's ramp"""
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert '_front3d_lib_line("HOUSE_MOUTH_UP_CHIN_CUT", "0")' in src
    assert "wu = self._up_cut_w(rel) if UP_CHIN_CUT else 0.0" in src
    assert "if not MESH_CHIN_KEEP or jaw is None or not (CHIN_HOLD > 0 or UP_CHIN_CUT):\n            return None" in src
    import jaw_fill as JF
    assert JF.pitch_weight(max(0.0, -10.0)) == 0.0         # head DOWN from the tile: no cut from this switch
    assert JF.pitch_weight(1.0) == 0.0 and JF.pitch_weight(6.0) == 1.0
