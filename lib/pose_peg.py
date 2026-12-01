"""THE PEG (crissa-opus 2026-11-16; the User: "everything should feed off those three axis including 3d. Cant we create an indellible object
for any method to use? This can make the obvious indellible so i dont have to keep track of 100 things in my head").

ONE read-only record of her head per film frame, and per tile (a tile's peg is its source take's frame), from ONE instrument: MediaPipe's
478-point face mesh of that frame (`<clip>.mesh478.json`) and its rigid upper-face fit (`<clip>.pose.json`, the pitch fold's own scale). Raw
per frame, never smoothed. Both files are written at intake; nothing here writes. The share note NOTE-20261116-opus-the-peg.md has the plan.

  peg(pose_dir, stem, i, scale=1.0, offset=(0, 0)) -> {"pitch", "yaw", "roll", "trust", "pts" (468 x 2), "anchors": {name: (x, y)}} | None
  diff(a, b) -> {"pitch", "yaw", "roll", "angle"}: tile-vs-frame, the ONE function every method uses
  mesh(pose_dir, stem) -> [pts | None] per frame (for a take-wide reading such as its closed-lip ruler)

`scale` maps the mesh's film pixels to paint pixels (paint width / the sidecar's width); `offset` moves a tile's source-frame points into the
tile's own pixels. Consumers (in migration order): the shared tilt pin; row choice / pitch fold; the hold spans; the turned row's nostril
attach; the mesh arm; the picker's station tag. tests/test_peg_only.py keeps any NEW private read of angles or anchors out.
"""
from __future__ import annotations

import json
import os
import math
from pathlib import Path

import numpy as np

ANCHORS = {"nostril_l": 98, "nostril_r": 327, "nose_base": 2, "nose_tip": 1, "lip_top": 0, "lip_bottom": 17, "lip_in_top": 13,
           "lip_in_bottom": 14, "corner_l": 61, "corner_r": 291, "jaw_l": 172, "jaw_r": 397, "chin": 152, "cheek_l": 205, "cheek_r": 425,
           "eye_l": 33, "eye_r": 263}
_C: dict = {}


def _load(path: Path, key: str):
    try:
        mt = path.stat().st_mtime_ns
    except OSError:
        return None
    got = _C.get(str(path))
    if got and got[0] == mt:
        return got[1]
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    _C[str(path)] = (mt, d.get(key) if isinstance(d, dict) else None, d.get("wh") if isinstance(d, dict) else None)
    return _C[str(path)][1]


_M: dict = {}
# THE TAKE'S MESH IS CONVERTED ONCE (crissa-opus 2026-11-17, the User: "We need to speed up 3d"): mesh() turned the WHOLE take's points into
# arrays on every call (~19 ms for a 300-frame take) and peg() calls it to read one frame - 4-6 times a paint on the all-on paths (the hand-over,
# the jaw fill: tile and frame). Now the arrays are kept per file for as long as _load keeps that file's parse (its mtime): the same list object back,
# read only by every caller. Kill HOUSE_PEG_MESH_CACHE=0 (convert every call, as before). Pure caching: the same numbers.
_MESH_CACHE = os.environ.get("HOUSE_PEG_MESH_CACHE", "1").strip().lower() not in ("0", "false", "off", "no")


def mesh(pose_dir, stem: str) -> list:
    """[pts (N x 3, film px) | None] per film frame (read only: the list is shared)"""
    fr = _load(Path(pose_dir) / (stem + ".mesh478.json"), "frames") or []
    key = str(Path(pose_dir) / (stem + ".mesh478.json"))
    if _MESH_CACHE:
        got = _M.get(key)
        if got is not None and got[0] is fr:
            return got[1]
    out: list = []
    for x in fr:
        i = int(x.get("i", len(out))) if isinstance(x, dict) else len(out)
        while len(out) < i:
            out.append(None)
        p = x.get("pts") if isinstance(x, dict) else x
        out.append(np.asarray(p, dtype=np.float64) if p else None)
    if _MESH_CACHE and fr:
        _M[key] = (fr, out)
    return out


def mesh_width(pose_dir, stem: str):
    p = Path(pose_dir) / (stem + ".mesh478.json")
    _load(p, "frames")
    got = _C.get(str(p))
    return (got[2] or [None])[0] if got and got[2] else None


# HER OWN 3D DOTS (crissa-opus 2026-11-17, df's method: MOUTH-JAW-PINS section 13; CLAUDE.md "ANGLES ARE ABSOLUTE, FROM ONE SOURCE"): a
# library's `face3d.json` = her 478 mesh dots in 3-D (triangulated once from a turn take), the rigid upper-face subset, the head camera's focal at
# 720 px wide and its face-on reference rotation. With HOUSE_PEG_FACE3D=1 the peg's pitch / yaw / roll come from solving each frame's 2-D dots
# against them (cv2.solvePnP), relative to face-on = ABSOLUTE to the camera, in the reader's sign convention (+ pitch = head back). Measured on
# Crissa Mobile: the reader's pitch is this minus ~8 (a constant offset), its yaw ~10 % under (glance-2 f60: 37.6 vs 41.2). No file, the switch
# off, or a fit worse than FACE3D_MAX_PX = the reader's numbers, byte for byte. Turned frames past 60 deg keep the reader (one turn direction).
_FACE3D_ON = os.environ.get("HOUSE_PEG_FACE3D", "0").strip().lower() in ("1", "true", "yes", "on")
FACE3D_MAX_PX = float(os.environ.get("HOUSE_PEG_FACE3D_MAX_PX", "6") or 6)
_F3: dict = {}
_F3A: dict = {}


def face3d(pose_dir) -> dict | None:
    """The library's face3d.json as arrays (cached by mtime), None when absent or unreadable."""
    p = Path(pose_dir) / "face3d.json"
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return None
    got = _F3.get(str(p))
    if got and got[0] == mt:
        return got[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        v = {"L": np.asarray(d["L3D"], dtype=np.float64), "rig": [int(k) for k in d["rig"]], "f720": float(d["focal_720"]),
             "R0": np.asarray(d["ref_R"], dtype=np.float64), "t0": np.asarray(d["ref_t"], dtype=np.float64).reshape(3, 1),
             "signs": [float(x) for x in (d.get("signs") or [-1.0, 1.0, -1.0])]}
    except (OSError, ValueError, KeyError, TypeError):
        v = None
    _F3[str(p)] = (mt, v)
    return v


def face3d_angles(pose_dir, stem: str, i: int):
    """(pitch, yaw, roll, fit px) of film frame i by her own 3-D dots, or None (no face3d.json, no dots, the solve failed)."""
    F3 = face3d(pose_dir)
    if F3 is None:
        return None
    key = (str(Path(pose_dir) / stem), int(i), id(F3))
    if key in _F3A:
        return _F3A[key]
    out = None
    try:
        import cv2
        m = mesh(pose_dir, stem)
        P = m[i] if 0 <= int(i) < len(m) else None
        got = _C.get(str(Path(pose_dir) / (stem + ".mesh478.json")))
        wh = (got[2] if got and got[2] else None) or [720, 1280]
        if P is not None and len(P) >= 468:
            W, H = float(wh[0]), float(wh[1])
            K = np.array([[F3["f720"] * W / 720.0, 0.0, W / 2.0], [0.0, F3["f720"] * W / 720.0, H / 2.0], [0.0, 0.0, 1.0]])
            rv0 = cv2.Rodrigues(F3["R0"])[0].copy()
            ok, rv, tv = cv2.solvePnP(F3["L"][F3["rig"]], np.asarray(P, dtype=np.float64)[F3["rig"], :2], K, None, rvec=rv0, tvec=F3["t0"].copy(),
                                      useExtrinsicGuess=True, flags=cv2.SOLVEPNP_ITERATIVE)
            if ok:
                Rm = cv2.Rodrigues(rv)[0]
                pr = (K @ (Rm @ F3["L"][F3["rig"]].T + tv)).T
                fit = float(np.mean(np.linalg.norm(pr[:, :2] / pr[:, 2:3] - np.asarray(P, dtype=np.float64)[F3["rig"], :2], axis=1)))
                Rr = Rm @ F3["R0"].T
                sy = float(np.hypot(Rr[0, 0], Rr[1, 0]))
                e = (math.degrees(math.atan2(Rr[2, 1], Rr[2, 2])), math.degrees(math.atan2(-Rr[2, 0], sy)), math.degrees(math.atan2(Rr[1, 0], Rr[0, 0])))
                sg = F3["signs"]
                out = (sg[0] * e[0], sg[1] * e[1], sg[2] * e[2], fit)
    except Exception:  # noqa: BLE001 - no number is better than a wrong one
        out = None
    if len(_F3A) > 20000:
        _F3A.clear()
    _F3A[key] = out
    return out


def peg(pose_dir, stem: str, i: int, scale: float = 1.0, offset=(0.0, 0.0)) -> dict | None:
    m = mesh(pose_dir, stem)
    P = m[i] if 0 <= int(i) < len(m) else None
    if P is None or len(P) < 468:
        return None
    pf = _load(Path(pose_dir) / (stem + ".pose.json"), "frames") or []
    po = pf[i] if 0 <= int(i) < len(pf) and isinstance(pf[i], dict) else {}
    pts = P[:468, :2] * float(scale) + np.asarray(offset, dtype=np.float64)[:2]
    pitch = float(po["pitch"]) if po.get("ok") else None
    yaw = float(po["yaw"]) if po.get("ok") else None
    roll = float(po.get("roll", 0.0)) if po.get("ok") else None
    how = "pose.json"
    if yaw is None and po.get("why") == "turned":
        # PAST THE TURN LIMIT intake keeps no numbers (its pitch is not trusted there, pose_frames.TURN_MAX); the same upper-face fit on the same
        # instrument still gives YAW and ROLL, so the peg reads them, and leaves pitch out
        try:
            ref = (_C.get(str(Path(pose_dir) / (stem + ".pose.json"))) or (None,))[0] and json.loads((Path(pose_dir) / (stem + ".pose.json")).read_text()).get("ref") or {}
            rm = mesh(pose_dir, str(ref.get("take") or ""))
            R0 = rm[int(ref.get("frame"))] if rm else None
            if R0 is not None and ref.get("mm"):
                import front3d as F
                import pose_frames as PF
                got = PF.build([P], R0, ref["mm"], F.UPPER)[0]
                if got.get("ok"):
                    yaw, roll, how = float(got["yaw"]), float(got["roll"]), "mesh fit past the turn limit (pitch not trusted)"
        except Exception:  # noqa: BLE001 - no number is better than a wrong one
            pass
    if _FACE3D_ON:
        a3 = face3d_angles(pose_dir, stem, i)
        if a3 is not None and a3[3] <= FACE3D_MAX_PX and abs(a3[1]) <= 60.0:
            pitch, yaw, roll, how = round(a3[0], 2), round(a3[1], 2), round(a3[2], 2), "face3d (her own 3-D dots, fit %.1f px)" % a3[3]
            po = dict(po or {}, ok=True)
    return {"pitch": pitch, "yaw": yaw, "roll": roll, "angles_from": how,
            "trust": bool(po.get("ok")) and not (isinstance(po, dict) and po.get("carried")),
            "pts": pts, "anchors": {k: (float(pts[v, 0]), float(pts[v, 1])) for k, v in ANCHORS.items()}}


def _R(p: float, y: float, r: float) -> np.ndarray:
    p, y, r = math.radians(p), math.radians(y), math.radians(r)
    Rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    Ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def diff(a: dict | None, b: dict | None) -> dict | None:
    """tile-vs-frame (b minus a) on all three axes and the combined rotation angle; None when either has no angles"""
    if not a or not b or a.get("pitch") is None or b.get("pitch") is None:
        return None
    Rr = _R(a["pitch"], a["yaw"], a["roll"]).T @ _R(b["pitch"], b["yaw"], b["roll"])
    ang = math.degrees(math.acos(float(np.clip((np.trace(Rr) - 1.0) / 2.0, -1.0, 1.0))))
    return {"pitch": b["pitch"] - a["pitch"], "yaw": b["yaw"] - a["yaw"], "roll": b["roll"] - a["roll"], "angle": ang}


# THE HAND-OVER, ONE PLACE (crissa-78 / the User 2026-11-16, after the paid up-tilt tester): which method paints a tile on a frame - the flat TILT
# PIN, the MESH-posed tile, or a HOLD (her filmed mouth) - from the peg's difference and ONE small config, config/pose-handover.json, read by every
# method (the painter, the speech-hold spans, the guard). An axis with no measured numbers decides nothing: its share of the difference is handed
# back as `rest_angle` for the caller's old rule, so a dark switch changes only what was measured.
HANDOVER_FILE = Path(__file__).resolve().parents[1] / "config" / "pose-handover.json"
_HC: dict = {}


def _ss(x: float) -> float:
    x = min(1.0, max(0.0, float(x)))
    return x * x * (3.0 - 2.0 * x)


def handover_config(path=None) -> dict:
    p = Path(path) if path else HANDOVER_FILE
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return {}
    got = _HC.get(str(p))
    if got and got[0] == mt:
        return got[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    _HC[str(p)] = (mt, d)
    return d


def handover(tile: dict | None, frame: dict | None, cfg: dict | None = None) -> dict | None:
    """tile-vs-frame -> {"w_mesh" 0..1 (0 = the flat pin, 1 = the mesh-posed tile), "keep" 0..1 (0 = HOLD: her filmed mouth), "method",
    "ruled" (the measured axes that decided), "values" {axis: deg}, "rest_angle" (the combined difference over the UNMEASURED axes only), "diff"};
    None when either peg has no angles. Axes: up (frame pitch above the tile's: head back), down, yaw, roll; a row decides only with both
    `pin_to` and `mesh_to`; between them the change is a smoothstep `band_deg` wide."""
    d = diff(tile, frame)
    if d is None:
        return None
    cfg = cfg if cfg is not None else handover_config()
    rows = cfg.get("axes") or {}
    band = max(0.1, float(cfg.get("band_deg", 4.0)))
    vals = {"up": max(0.0, d["pitch"]), "down": max(0.0, -d["pitch"]), "yaw": abs(d["yaw"]), "roll": abs(d["roll"])}
    owner = {"up": "pitch", "down": "pitch", "yaw": "yaw", "roll": "roll"}
    w_mesh, keep, ruled = 0.0, 1.0, []
    for ax, v in vals.items():
        r = rows.get(ax) or {}
        if r.get("pin_to") is None or r.get("mesh_to") is None:
            continue
        if ax in ("up", "down") and v <= 0.0:
            continue                                   # the pitch row of the OTHER direction decides this frame
        ruled.append(ax)
        w_mesh = max(w_mesh, _ss((v - float(r["pin_to"])) / band))
        keep = min(keep, 1.0 - _ss((v - float(r["mesh_to"])) / band))
    b2 = dict(frame)
    for ax in ruled:
        b2[owner[ax]] = tile[owner[ax]]
    rest = diff(tile, b2)["angle"]
    method = "hold" if keep <= 0.0 else ("mesh" if w_mesh >= 1.0 else ("pin" if w_mesh <= 0.0 else "pin->mesh"))
    if 0.0 < keep < 1.0:
        method += "->hold"
    return {"w_mesh": round(w_mesh, 4), "keep": round(keep, 4), "method": method, "ruled": ruled,
            "values": {k: round(v, 2) for k, v in vals.items()}, "rest_angle": round(rest, 2), "diff": {k: round(v, 2) for k, v in d.items()}}
