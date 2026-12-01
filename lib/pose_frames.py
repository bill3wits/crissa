"""PER-FRAME HEAD POSE FROM THE MESH SIDECARS (crissa-20 for crissa-49, 2026-11-15; the User's own design, handoff item 6: "use the number in case we adjust thresholds, we don't want to restamp").

`<stem>.pose.json` holds pitch / yaw / roll NUMBERS per frame, written at intake from the take's `<stem>.mesh478.json` by the same rigid upper-face fit the paste uses (lib/front3d.UPPER,
umeyama: no lips, no jaw). The numbers are put on the GATE's scale (runner/mobile_measure, the MediaPipe transform) so the library's thresholds and the picker's bands mean the same degrees:
pitch = the reference frame's own mobile_measure pitch + the fit's rotation relative to that reference; yaw and roll have the opposite sign convention to mobile_measure's and are flipped.
Measured on all 41 Mobile takes (TABLE-20261115-20-pose-rulers-mobile.md): r >= 0.9 and slope 0.8-1.2 on 28, residual sd median 0.5 deg, constant offset = the reference's own pose.
The painter reads it only under HOUSE_POSE_PER_FRAME (dark); thresholds are library dials (HOUSE_POSE_FOLD_IN / _OUT), never stamped into this file."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

SCHEMA = "pose/1"
_CACHE: dict = {}


def _angles(R: np.ndarray) -> tuple:
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, -float(R[2, 1])))))
    yaw = math.degrees(math.asin(max(-1.0, min(1.0, float(R[2, 0])))))
    roll = math.degrees(math.atan2(float(R[1, 0]), float(R[0, 0])))
    return pitch, yaw, roll


def build(mesh, ref_mesh, ref_mm: dict, upper) -> list:
    """[{i, pitch, yaw, roll, ok}] per mesh frame (None frames: ok false, no numbers). `ref_mm` = {pitch, yaw, roll} of the reference frame on the gate's scale."""
    import front3d as F
    out = []
    for i, D in enumerate(mesh):
        if D is None:
            out.append({"i": i, "ok": False})
            continue
        try:
            _s, R, _t = F.umeyama(ref_mesh[upper], D[upper])
            p, y, r = _angles(R)
        except (np.linalg.LinAlgError, ValueError, IndexError):
            out.append({"i": i, "ok": False})
            continue
        out.append({"i": i, "ok": True, "pitch": round(float(ref_mm["pitch"]) + p, 2), "yaw": round(float(ref_mm["yaw"]) - y, 2), "roll": round(float(ref_mm["roll"]) - r, 2)})
    return out


TURN_MAX = 25.0     # past this |yaw| (deg, the gate's scale) the upper-face fit's pitch is not trusted (measured on Mobile: about 5-6 deg too deep near 50 deg); the gate's own row stands, or no number


def build_take(mesh, ref_mesh, ref_mm: dict, upper, gate_rows=None, turn_max: float = TURN_MAX) -> tuple:
    """(frames, calib) for one take. The mesh fit is put on the gate's scale by the reference; where the take has its own gate rows (`<stem>.mm.json`, {i, pitch, yaw}) a PER-TAKE offset
    (the median of gate minus fit over its front frames) replaces the library reference's (da's check on the real Mobile library: per-take bias up to -1.2 deg on forward takes). A frame past
    `turn_max` of yaw takes the gate's own pitch when the gate has that frame, else it has no number (the painter keeps today's source there)."""
    import numpy as np
    base = build(mesh, ref_mesh, ref_mm, upper)
    gate = {int(r["i"]): r for r in (gate_rows or []) if isinstance(r, dict) and r.get("pitch") is not None}
    calib = {"source": "reference", "offset": 0.0, "n": 0}
    if gate:
        d = [float(gate[f["i"]]["pitch"]) - float(f["pitch"]) for f in base if f.get("ok") and f["i"] in gate and abs(float(gate[f["i"]].get("yaw") or 0.0)) <= turn_max]
        if len(d) >= 10:
            off = float(np.median(d))
            calib = {"source": "gate rows", "offset": round(off, 2), "n": len(d), "resid_sd": round(float(np.std(np.asarray(d) - off)), 2)}
            for f in base:
                if f.get("ok"):
                    f["pitch"] = round(float(f["pitch"]) + off, 2)
    out = []
    turned = 0
    for f in base:
        if f.get("ok") and abs(float(f["yaw"])) > turn_max:
            g = gate.get(f["i"])
            turned += 1
            if g is not None:
                f = dict(f, pitch=round(float(g["pitch"]), 2), src="gate")
            else:
                f = {"i": f["i"], "ok": False, "why": "turned"}
        out.append(f)
    calib["turned_frames"] = turned
    return out, calib


def write(pose_dir, stem: str, frames: list, ref: dict) -> Path:
    p = Path(pose_dir) / (stem + ".pose.json")
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"schema": SCHEMA, "clip": stem, "n": len(frames), "ref": ref,
                               "note": "pitch / yaw / roll per frame on the gate's (mobile_measure) scale, from the mesh478 sidecar's rigid upper-face fit; numbers only - thresholds are library dials",
                               "frames": frames}), encoding="utf-8")
    tmp.replace(p)
    return p


def load(pose_dir, stem: str) -> list:
    """[pitch | None per frame] from `<stem>.pose.json`; [] when absent or another schema. Cached on mtime."""
    p = Path(pose_dir) / (stem + ".pose.json")
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return []
    got = _CACHE.get(str(p))
    if got and got[0] == mt:
        return got[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        vals = [(f.get("pitch") if isinstance(f, dict) and f.get("ok") else None) for f in (d.get("frames") or [])] if d.get("schema") == SCHEMA else []
    except (OSError, ValueError, AttributeError):
        vals = []
    _CACHE[str(p)] = (mt, vals)
    return vals


def load_yaw(pose_dir, stem: str) -> list:
    """[yaw | None per frame] (the gate's scale and sign) from `<stem>.pose.json`; [] when absent. Re-read on mtime."""
    p = Path(pose_dir) / (stem + ".pose.json")
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return []
    got = _CACHE.get(str(p) + "#yaw")
    if got and got[0] == mt:
        return got[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        vals = [(f.get("yaw") if isinstance(f, dict) and f.get("ok") else None) for f in (d.get("frames") or [])] if d.get("schema") == SCHEMA else []
    except (OSError, ValueError, AttributeError):
        vals = []
    _CACHE[str(p) + "#yaw"] = (mt, vals)
    return vals
