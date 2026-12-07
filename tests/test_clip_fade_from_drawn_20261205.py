"""(b26 2026-12-05, (c) THE FADE FROM THE DRAWN PICTURE; share RESULT-20261205-eyes-3b-card-run.md (iii)) A 0.5 s fade (the
entry into a pause clip after a drawn piece) starts FROM THE LAST DRAWN PICTURE on the glass, not from a frozen film frame
(today: a cut drawn -> film of 5.79, then the dissolve). HOUSE_FLASHHEAD_CLIP_FADE_FROM_DRAWN; off = today. The conductor's
own _arm_cam / _cam_paint / clip_fade_src are lifted from its source and run on a stand-in Playhead."""
from __future__ import annotations

import ast
import sys
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from camera_switch import fade_frame, switch_frame  # noqa: E402

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _lift(on: bool, roles: str = "stall,pause_short", hold: str = "v2-pause-hold") -> dict:
    tree = ast.parse(COND)
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("clip_fade_src", "clip_fade_to_ok")]
    ph = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Playhead")
    meths = [n for n in ph.body if isinstance(n, ast.FunctionDef) and n.name in ("_arm_cam", "_cam_paint")]
    assert len(fns) == 2 and len(meths) == 2
    cls = ast.ClassDef(name="PH", bases=[], keywords=[], body=meths, decorator_list=[], type_params=[])
    ast.fix_missing_locations(cls)
    ns = {"CLIP_FADE_FROM_DRAWN": on, "CLIP_FADE_FROM_DRAWN_ROLES": roles, "CLIP_FADE_HOLD_KEY": hold, "USER_TALK_CUT_S": 0.6, "USER_TALK_FADE_S": 0.5, "time": time, "np": np,
          "fade_frame": fade_frame, "switch_frame": switch_frame}
    exec(compile(ast.Module(body=fns + [cls], type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


FILM = np.full((72, 128, 3), 40, np.uint8)          # the loop film's frame on the glass under the drawn head
CLIP0 = np.full((72, 128, 3), 200, np.uint8)        # the pause clip's frame 0
DRAWN = np.full((72, 128, 3), 40, np.uint8)
DRAWN[10:50, 40:90] = 120                           # the last drawn picture: the film with her drawn square on it


ROLES = {"v2-stall-sip": "stall", "v2-pause-swallow": "pause_short", "v2-work-down": "work_down", "v2-pause-hold": "",
         "v2-listen-door": "listen"}
CLIPS = set(ROLES)


class _Graph:
    """The library graph as the conductor asks it: a row's role, and a role's pool (roles dict)."""
    def role(self, key):
        return ROLES.get(key, "")

    def role_pool(self, role):
        return [k for k, r in ROLES.items() if r == role]


def _ph(ns, drawn=DRAWN):
    p = ns["PH"]()
    p.key, p.i, p.played = "v2-listen-screen", 7, []
    p.lib = types.SimpleNamespace(frames=lambda k: [CLIP0] if k in CLIPS else [FILM] * 10)
    p.seq = types.SimpleNamespace(graph=_Graph())
    p.play = lambda k, force=False: p.played.append(k)
    p._last_drawn_pic = drawn
    return p


def test_the_entry_starts_on_the_last_drawn_picture():
    ns = _lift(True)
    p = _ph(ns)
    p._arm_cam("v2-stall-sip", kind="fade")
    assert p._cam.get("from_drawn") is True
    first = p._cam_paint(p._cam["t0"])
    assert np.array_equal(first, DRAWN) and not np.array_equal(first, FILM)
    mid = p._cam_paint(p._cam["t0"] + 0.25)                       # then it dissolves into the clip's frame 0
    assert 40 < int(mid[60, 10, 0]) < 200
    assert p._cam["src"] is not DRAWN                             # a copy: the next paint cannot change the fade


def test_off_twin_starts_on_the_film_frame():
    ns = _lift(False)
    p = _ph(ns)
    p._arm_cam("v2-stall-sip", kind="fade")
    assert "from_drawn" not in p._cam
    assert np.array_equal(p._cam_paint(p._cam["t0"]), FILM)


def test_no_drawn_picture_or_a_cut_is_today():
    ns = _lift(True)
    p = _ph(ns, drawn=None)                                       # the last paint carried no drawn head
    p._arm_cam("v2-stall-sip", kind="fade")
    assert np.array_equal(p._cam["src"], FILM) and "from_drawn" not in p._cam
    p = _ph(ns)
    p._arm_cam("v2-stall-sip", kind="cut")                        # the 0.6 s connection cut is not a fade: as before
    assert np.array_equal(p._cam["src"], FILM)
    p = _ph(ns, drawn=np.zeros((10, 10, 3), np.uint8))            # a picture of another size is never faded from
    p._arm_cam("v2-stall-sip", kind="fade")
    assert np.array_equal(p._cam["src"], FILM)


def test_the_paint_loop_keeps_only_a_drawn_picture_and_only_with_the_switch():
    assert ("            if CLIP_FADE_FROM_DRAWN and not reuse:\n"
            "                # (c) keep the picture just painted when the drawn head is on it (a fade's own frames never count)\n"
            "                self._last_drawn_pic = frame if (overlay is None and head_box is not None and frame is not None) else None\n"
            ) in COND
    assert COND.count("self._last_drawn_pic") == 2                 # set in __init__ and in the paint loop; read by getattr
    assert 'os.environ.get("HOUSE_FLASHHEAD_CLIP_FADE_FROM_DRAWN", "0")' in COND


def test_scoped_by_the_destination_role_work_down_stays_as_today():
    """(foreman 12-05 20:2x) default roles "stall,pause_short" + the valve's hold clip: a fade to her work film with the
    drawn head on is the film frame as today; a fade into a pause clip starts on the drawn picture."""
    ns = _lift(True)
    p = _ph(ns)
    p._arm_cam("v2-work-down", kind="fade")
    assert np.array_equal(p._cam["src"], FILM) and "from_drawn" not in p._cam
    p = _ph(ns)
    p._arm_cam("v2-listen-door", kind="fade")
    assert np.array_equal(p._cam["src"], FILM) and "from_drawn" not in p._cam
    for k in ("v2-stall-sip", "v2-pause-swallow", "v2-pause-hold"):
        p = _ph(ns)
        p._arm_cam(k, kind="fade")
        assert p._cam.get("from_drawn") is True and np.array_equal(p._cam["src"], DRAWN), k


def test_roles_all_takes_every_fade_and_the_hold_key_follows_the_valve():
    ns = _lift(True, roles="all")
    p = _ph(ns)
    p._arm_cam("v2-work-down", kind="fade")
    assert p._cam.get("from_drawn") is True
    ns = _lift(True, roles="stall", hold="v2-pause-swallow")          # the valve's hold key moved: it follows
    p = _ph(ns)
    p._arm_cam("v2-pause-swallow", kind="fade")
    assert p._cam.get("from_drawn") is True
    p = _ph(ns)
    p._arm_cam("v2-pause-hold", kind="fade")
    assert "from_drawn" not in p._cam


def test_the_roles_switch_reads_its_env_with_the_default():
    assert 'os.environ.get("HOUSE_FLASHHEAD_CLIP_FADE_FROM_DRAWN_ROLES") or "stall,pause_short"' in COND
    assert 'os.environ.get("HOUSE_RELIEF_VALVE_HOLD_KEY") or "v2-pause-hold"' in COND
