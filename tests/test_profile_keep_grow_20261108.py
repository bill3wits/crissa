"""The profile cut grows with the turn (the User 2026-11-07/11-08: "the fade neck cut is chopping lips still"; "profile lips being cut by
polygon shaped cut needs expansion across the profile side turn where lips and nose protrude"). scripts/house-conductor.py
profile_keep_pad_px / profile_keep_mask: the nose and lip vertices move out along her facing direction by depth x head size x
sin(|yaw|); the chin and the back side stay. Kill HOUSE_MOUTH_PROFILE_KEEP_GROW=0."""
import math
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _fns(grow=True, depth=0.12):
    a = SRC.index("def profile_keep_mask(")
    b = SRC.index("\n\n\nNECK_CUT_JAW_RULES", SRC.index("def profile_keep_pad_px("))
    ns = {"np": np, "cv2": cv2, "os": __import__("os"), "PROFILE_KEEP_GROW": grow, "PROFILE_KEEP_DEPTH": depth}
    exec(SRC[a:b], ns)
    return ns["profile_keep_pad_px"], ns["profile_keep_mask"]


def test_the_pad_is_the_measured_turn_not_a_fixed_number():
    pad, _ = _fns()
    s = 300.0
    assert pad(0.0, s) == 0.0
    assert pad(None, s) == 0.0
    assert math.isclose(pad(-45.0, s), 0.12 * s * math.sin(math.radians(45)), rel_tol=1e-9)
    assert math.isclose(pad(45.0, s), pad(-45.0, s)), "either side"
    assert pad(90.0, s) > pad(60.0, s) > pad(30.0, s) > pad(15.0, s) > 0.0
    assert math.isclose(pad(120.0, s), pad(90.0, s)), "past 90 the protrusion stops growing"
    assert math.isclose(pad(-30.0, 600.0), 2 * pad(-30.0, 300.0)), "it scales with her head size"


def test_the_kill_gives_back_the_old_polygon():
    pad, mask = _fns(grow=False)
    assert pad(-50.0, 300.0) == 0.0
    padk, maskk = _fns(grow=True)
    pts = [(100, 40), (104, 80), (102, 110), (100, 150)]
    old = mask((200, 200), pts, (-1.0, 0.0), 0.0, None)
    assert np.array_equal(old, maskk((200, 200), pts, (-1.0, 0.0), 0.0, None)), "pad 0 = the old polygon byte for byte"


def test_lips_and_nose_standing_out_past_the_marks_are_kept_when_the_cut_grows_and_the_back_stays_cut():
    pad, mask = _fns()
    # she faces LEFT (uf = -x); the keep region is everything behind the chain (x >= chain), the lips and nose stand out to its left
    uf = (-1.0, 0.0)
    pts = [(100, 40), (104, 80), (102, 110), (100, 150)]            # nose tip, upper lip, lower lip, chin
    p = pad(-50.0, 300.0)
    assert p > 20
    old = mask((200, 200), pts, uf, 0.0, None)
    new = mask((200, 200), pts, uf, p, None)
    for (x, y) in ((100 - 12, 40), (104 - 12, 80), (102 - 12, 110)):        # the tile's nose / lip tips, past the filmed marks
        assert old[y, x] == 0 and new[y, x] == 255, (x, y)
    assert np.all(new >= old), "the keep region only grows"
    assert new[150, 100 - 12] == 0 and old[150, 100 - 12] == 0, "the chin vertex is not moved: under the chin stays cut"
    assert new[100, 160] == 255 and new[40, 190] == 255, "behind the chain (her head) stays kept"
    # the neck: far in FRONT of her (the wall side) and far past the chin stays cut
    assert new[10, 20] == 0 and new[100, 20] == 0, "the wall in front of her profile is still cut"


def test_her_own_lip_loop_is_always_kept_whole():
    _, mask = _fns()
    lips = np.zeros((200, 200), np.uint8)
    cv2.circle(lips, (80, 95), 8, 255, -1)                             # a lip loop well in front of the chain
    k = mask((200, 200), [(100, 40), (104, 80), (102, 110), (100, 150)], (-1.0, 0.0), 0.0, lips)
    assert k[95, 80] == 255


def test_the_landing_uses_it_and_says_how_far():
    assert "profile_keep_mask(paint_wh()[::-1], _pts, uf, _pad, _lo)" in SRC
    assert 'dbg["profile_keep_pad_px"]' in SRC and "HOUSE_MOUTH_PROFILE_KEEP_GROW" in SRC


def test_the_nose_cap_grows_with_the_measured_turn_and_the_kill_gives_the_old_cap():
    a = SRC.index("NOSE_KEEP_GROW = ")
    b = SRC.index("\n\n\ndef profile_keep_pad_px(")
    ns = {"os": __import__("os"), "np": np}
    exec(SRC[a:b], ns)
    f = ns["nose_keep_grow_px"]
    assert f(0.0, 300.0) == 0.0 and f(None, 300.0) == 0.0
    assert math.isclose(f(-30.0, 300.0), 0.10 * 300.0 * 0.5, rel_tol=1e-9)
    assert f(60.0, 300.0) > f(30.0, 300.0) > f(15.0, 300.0) > 0.0
    ns["NOSE_KEEP_GROW"] = False
    assert f(-30.0, 300.0) == 0.0


def test_dest_nose_keep_moves_its_cap_and_its_line_by_the_grow_and_not_without_it():
    import sys
    sys.path.insert(0, str(ROOT / "lib"))
    import head_frame
    yy, xx = np.mgrid[0:200, 0:200].astype(np.float32)
    dst = {"nose": (100.0, 80.0), "s": 100.0}
    base = head_frame.dest_nose_keep(xx, yy, dst)
    assert np.array_equal(base, head_frame.dest_nose_keep(xx, yy, dict(dst, nose_grow_px=0.0))), "absent / 0 = the cap as it was"
    grown = head_frame.dest_nose_keep(xx, yy, dict(dst, nose_grow_px=15.0))
    assert base[90, 100] and not grown[90, 100], "10 px under the tip was paintable, now it is the nose's"
    assert base[120, 100] and grown[120, 100], "the lip piece far below still paints"
    assert np.all(base >= grown), "it only protects more"


def test_the_landing_wears_the_tight_cover_and_the_grown_nose_behind_their_kills():
    assert "TILE_EDGE_TIGHT" in SRC and "HOUSE_MOUTH_TILE_EDGE_TIGHT" in SRC and 'dbg["tile_edge_tight"] = True' in SRC
    assert SRC.count("dst = dict(dst, nose_grow_px=_ng)") == 2, "the square alpha and the composite's erase both see it"


def _turn_map_fn(isolate=True):
    a = SRC.index("    def turn_map(self, key")
    b = SRC.index("\n    def _tri_tile(self)", a)
    body = SRC[a:b]
    code = "\n".join(l[4:] if l.startswith("    ") else l for l in body.splitlines())
    ns = {"copy": __import__("copy"), "MOUTH_TURN_TRI": True, "TURN_TRI_ON": True, "TURN_MAP_ISOLATE": isolate, "TURN_FRONT_MAX": 22.5,
          "MOUTH_WARP": "cheeks-tri", "TURN_LIBRARIES_OTHER": {}, "turn_band": lambda yaw, front=22.5, **kw: ("45" if abs(yaw) >= front else None)}
    exec(code, ns)
    return ns["turn_map"]


class _Painter:
    """The bits of the Mouth that turn_map touches, with a lib of 200 rows of changing yaw."""
    def __init__(self):
        self.key, self._pl_yaw = "crissa-phone-glance-2", -23.5
        rows = [{"yaw": float(i)} for i in range(-80, 120)]
        self.lib = type("L", (), {"playlist": staticmethod(lambda k: {"frames": rows})})()

    def _tri_from(self):
        import time
        time.sleep(0.0005)                       # the work between its two reads, where the paint can interleave
        return 22.5

    def _tri_band(self, yaw, front=None):
        return "45" if abs(yaw) >= 22.5 else None

    def _tri_p90(self):
        return None


def test_turn_map_never_writes_the_shared_painter_while_a_paint_reads_it():
    import threading
    fn = _turn_map_fn(True)
    p = _Painter()
    p.turn_map = fn.__get__(p)
    seen, stop = set(), threading.Event()

    def paint():                                 # the render thread: reads key and yaw over and over
        while not stop.is_set():
            seen.add((p.key, p._pl_yaw))
    t = threading.Thread(target=paint)
    t.start()
    for _ in range(15):
        out = p.turn_map("another-clip")
        assert out["ok"] and out["n"] == 200 and out["key"] == "another-clip"
    stop.set()
    t.join()
    assert seen == {("crissa-phone-glance-2", -23.5)}, "the paint only ever saw its own key and yaw: %s" % sorted(seen)[:4]
    assert (p.key, p._pl_yaw) == ("crissa-phone-glance-2", -23.5)


def test_turn_map_kill_is_the_old_in_place_swap_and_it_races():
    import threading
    fn = _turn_map_fn(False)
    p = _Painter()
    p.turn_map = fn.__get__(p)
    seen, stop = set(), threading.Event()

    def paint():
        while not stop.is_set():
            seen.add((p.key, p._pl_yaw))
    t = threading.Thread(target=paint)
    t.start()
    for _ in range(15):
        p.turn_map("another-clip")
    stop.set()
    t.join()
    assert len(seen) > 1, "the old behaviour lets the paint read another clip's key and another frame's yaw (the race)"
    assert (p.key, p._pl_yaw) == ("crissa-phone-glance-2", -23.5), "and puts it back at the end"


# ---- the double mouth switches (OFF by default; judged on DOUBLEMOUTH-20261108-a-b-c-d.jpg) ------------------------
def test_the_double_mouth_switches_are_off_by_default():
    assert 'ERASE_FILMED_LIPS = os.environ.get("HOUSE_MOUTH_ERASE_FILMED_LIPS", "0")' in SRC
    assert 'WIDEN_TILE_MOUTH = os.environ.get("HOUSE_MOUTH_WIDEN_TILE_MOUTH", "0")' in SRC
    assert "erase_extra=_ex" in SRC and "_ex = None" in SRC


def test_composite_stamp_erases_an_extra_mask_only_when_given_one():
    import sys
    sys.path.insert(0, str(ROOT / "lib"))
    import inspect
    import pose_mouth
    sig = inspect.signature(pose_mouth.composite_stamp)
    assert "erase_extra" in sig.parameters and sig.parameters["erase_extra"].default is None
    src = inspect.getsource(pose_mouth.composite_stamp)
    assert "if erase_extra is not None:" in src and "(np.asarray(erase_extra) > 127)" in src


# ---- a turn tile wears the side its picture faces (talk-45-l f75: a left take's tile on a right turn, not mirrored) ----
def _side_fns(fix=True):
    a = SRC.index("    def _side_fixed_tile(self, tile, rel):")
    b = SRC.index("    def _tri_landing(self, tile, rel", a)
    code = "\n".join(l[4:] if l.startswith("    ") else l for l in SRC[a:b].splitlines())
    ns = {"TILE_SIDE_FIX": fix, "MIRROR_TAG": "#mirror"}
    exec(code, ns)
    return ns["_side_fixed_tile"]


class _Lib:
    def __init__(self, ys):
        self.ys = ys
        self.asked = []

    def _tile_signed_yaw(self, rel):
        return self.ys

    def playlist_tile(self, rel):
        self.asked.append(rel)
        return ("MIRRORED-PICTURE", rel)


class _Mouth:
    def __init__(self, yaw, ys):
        self._pl_yaw = yaw
        self.lib = _Lib(ys)


def test_a_tile_facing_the_other_way_is_drawn_mirrored_and_the_rest_are_left_alone():
    fn = _side_fns()
    m = _Mouth(29.8, -51.1)                       # her head +29.8, the tile's own take faces -51: the measured talk-45-l case
    assert fn(m, "PIC", "tiles/take_f0167_profile.png") == ("MIRRORED-PICTURE", "tiles/take_f0167_profile.png#mirror")
    for yaw, ys in ((-35.9, -51.8), (29.8, 51.0), (3.0, -51.0), (29.8, -4.0), (None, -51.0), (29.8, None)):
        m = _Mouth(yaw, ys)
        assert fn(m, "PIC", "t.png") == ("PIC", "t.png"), (yaw, ys)       # same side, a front frame/tile, or unread: untouched
    m = _Mouth(29.8, -51.1)
    assert fn(m, "PIC", "t.png#mirror") == ("PIC", "t.png#mirror"), "an already mirrored tile is never flipped back"


def test_the_side_fix_has_its_kill_and_the_tile_angle_comes_from_the_tiles_own_take():
    fn = _side_fns(fix=False)
    assert fn(_Mouth(29.8, -51.1), "PIC", "t.png") == ("PIC", "t.png")
    assert 'TILE_SIDE_FIX = os.environ.get("HOUSE_MOUTH_TILE_SIDE_FIX", "1")' in SRC
    assert "the take the tile was CUT from answers its own angle" in SRC
    assert "_tile_side_fix(hit, b)" in SRC and "self._side_fixed_tile(tile, rel)" in SRC
