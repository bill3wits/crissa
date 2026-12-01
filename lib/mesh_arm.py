"""THE MESH ARM (crissa-opus 2026-11-16; the User 04:35 via crissa-78: "a rendered body with the 3d mask pinned at three axes"; the mesh-posed
mouth is "the answer for action angles"; his mask, 04:15: "Her mask was her entire lower head, this is a patch. Why always change it when we have a plan?
Clip the jaw but stop shrinking her mouth."). DARK; the painter's HOUSE_MOUTH_MESH_ARM (scripts/house-conductor.py) is the switch.

One stored FORWARD tile - its take's own film frame and that frame's MediaPipe 478 mesh - posed on the RIGID upper face (eyes, brows, nose: a similarity
in 3D, so pitch, yaw and roll are all in the pose) onto her mesh on this frame, drawn piece by piece on MediaPipe's own canonical tessellation
(canonical_face_model.obj, never a per-take Delaunay), back to front, folded pieces dropped. Regions:
  lowerhead (his plan) = the whole lower head from just BELOW the nose base (the source's nose is not carried: the 2026-11-16 ghosting finding) to the
                         face outline, clipped at the jaw, no inward erode, a soft ramp across the top;
  patch                = front3d's 0.62-mouth-width region with its erode + blur feather (a comparison arm only).
SHADE (its own sub-switch, off): the patch's low-frequency shading matched to her film (blur ratio, sigma 0.35 mouth widths; the lips keep the tile's
detail). Measured 2026-11-16: cures the light step at 15-29 deg, overshoots at 46-60; not the 11-10 skin matcher, but close enough that HE decides.
The hand-over: weight() from the rotation between the tile's source pose and the frame's pose (all three axes together), 0 below `a0`, 1 past `a1`."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import cv2
import numpy as np

import front3d as F



def _obj_path() -> Path:
    """MediaPipe's canonical face mesh (.obj): HOUSE_MESH_OBJ, else this machine's record (config/house-machine.json `mesh_obj`), else
    nothing. No machine path lives in this file (the kit scrub refuses one, cut 12 2026-11-16); a pack has no such record, and the arm
    (dark, HOUSE_MOUTH_MESH_ARM) never costs a paint: _mesh_arm is called inside the painter's try."""
    v = os.environ.get("HOUSE_MESH_OBJ", "").strip()
    if not v:
        try:
            v = str(json.loads((Path(__file__).resolve().parent.parent / "config" / "house-machine.json").read_text()).get("mesh_obj") or "")
        except (OSError, ValueError):
            v = ""
    return Path(v).expanduser() if v else Path("canonical_face_model.obj.absent")


OBJ = _obj_path()
EAR = {234, 127, 93, 132, 454, 356, 323, 361}
ANCH = sorted(set(F.UPPER + [1, 4, 5, 195, 2, 98, 327, 129, 358]))
# THE LIPS AT FULL WEIGHT (the User 2026-11-16 on the synced video: "maybe less fading would work to show the lip. alignment way better"): the outer and
# inner lip loop; with lips_full a lip piece is drawn whole whenever it is drawn at all (not folded away), never faded as "squeezed" or "edge-on"
LIPS = frozenset((61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146,
                  78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95))
_TRI: list = []


def canonical_triangles() -> np.ndarray:
    if not _TRI:
        tri = []
        for ln in OBJ.read_text(encoding="utf-8").splitlines():
            if ln.startswith("f "):
                tri.append([int(p.split("/")[0]) - 1 for p in ln.split()[1:4]])
        _TRI.append(np.array(tri, dtype=np.int64))
    return _TRI[0]


def _R(pitch: float, yaw: float, roll: float) -> np.ndarray:
    p, y, r = (math.radians(float(v)) for v in (pitch, yaw, roll))
    Rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    Ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def pose_angle(a, b) -> float:
    """degrees of the one rotation between two (pitch, yaw, roll) poses: the three axes read together"""
    Rr = _R(*a) @ _R(*b).T
    return math.degrees(math.acos(float(np.clip((np.trace(Rr) - 1.0) / 2.0, -1.0, 1.0))))


def _ss(x: float) -> float:
    x = float(np.clip(x, 0.0, 1.0))
    return x * x * (3.0 - 2.0 * x)


def weight(tile_pose, frame_pose, a0: float = 12.0, a1: float = 22.0, b0: float = 35.0, b1: float = 40.0) -> float:
    """0 = today's landing, 1 = the mesh arm: up between a0 and a1 degrees of the combined pose difference (today's Bezier near forward), and
    HANDED BACK to today's turned rows between b0 and b1 (crissa-78 2026-11-16 after the profile frames of the first video: a forward tile
    near profile is squeezed edge-on into a grey smear; until one-light turned takes exist, nothing past b1 is painted by this arm)"""
    if tile_pose is None or frame_pose is None:
        return 0.0
    A = pose_angle(tile_pose, frame_pose)
    up = _ss((A - a0) / max(1e-6, a1 - a0))
    back = 1.0 - _ss((A - b0) / max(1e-6, b1 - b0)) if b1 > b0 else 1.0
    return up * back


def region(S: np.ndarray, mode: str) -> tuple[list, float, float]:
    """(vertex ids, top y, ramp px) of the region on the SOURCE mesh S"""
    mw = float(np.linalg.norm(S[F.LIP_L, :2] - S[F.LIP_R, :2]))
    if mode == "patch":
        return F.mouth_region(S, 0.62), S[F.NOSE_BASE, 1] - 0.05 * mw, 0.0
    top = S[F.NOSE_BASE, 1] + 0.05 * mw                       # just below her nose base: the source nose stays out
    # TO HER EARS (the User 04:50: "we will need that mask expanded to her ears"): the face outline's ear-edge points are IN, so the seam on a turned
    # face sits at the ear and jaw, not mid-cheek; the forward tile fades out where it saw that skin edge-on (visibility(), per vertex)
    return [k for k in range(468) if S[k, 1] > top], top, 0.30 * mw


def visibility(S: np.ndarray, lo: float = 0.15, hi: float = 0.50) -> np.ndarray:
    """per-vertex 0..1: how squarely the SOURCE take saw each point (its mesh normal toward that camera), a smoothstep from lo to hi; signed by the
    nose tip, which a forward take sees face on"""
    tri = canonical_triangles()
    P = np.asarray(S, dtype=np.float64)[:468]
    n = np.zeros((468, 3))
    fn = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])
    for j in range(3):
        np.add.at(n, tri[:, j], fn)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
    f = n[:, 2] * (1.0 if n[F.NOSE_TIP, 2] > 0 else -1.0)
    u = np.clip((f - lo) / (hi - lo), 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def _layers_fast(img, S, Q, s, tris, RS, vis, lips_full, H, W):
    """THE SAME LAYERS AS render()'s per-triangle loop, in ONE remap (crissa-opus 2026-11-16: the loop's ~280 small warps cost 76-115 ms a
    paint, 19-21 mouths/s against his 41+): every kept piece is rasterised once, back to front (a later = nearer piece overwrites, as the loop's
    layers do), into a piece-index image; each pixel reads the take's frame through ITS piece's inverse affine (the same kernel and border as the
    loop's warpAffine), and the ramp, the squeeze weight and the edge-on visibility are gathered the same way."""
    order = sorted(tris, key=lambda tr_: -float(Q[tr_, 2].mean()))
    keep, Minv, sq_w, Tinv, d2 = [], [], [], [], []
    culled = 0
    for tr in order:
        a = S[tr, :2].astype(np.float32)
        d = Q[tr, :2].astype(np.float32)
        a_s = (a[1, 0] - a[0, 0]) * (a[2, 1] - a[0, 1]) - (a[2, 0] - a[0, 0]) * (a[1, 1] - a[0, 1])
        a_d = (d[1, 0] - d[0, 0]) * (d[2, 1] - d[0, 1]) - (d[2, 0] - d[0, 0]) * (d[1, 1] - d[0, 1])
        if abs(a_d) < 0.3 or abs(a_s) < 0.3 or (a_s > 0) != (a_d > 0):
            culled += 1
            continue
        sq = abs(a_d) / (abs(a_s) * s * s + 1e-9)
        lip_piece = lips_full and sum(int(v) in LIPS for v in tr) >= 2
        sqw = 1.0 if lip_piece else _ss((sq - 0.20) / 0.25)
        if sqw <= 0.0:
            culled += 1
            continue
        A = cv2.getAffineTransform(a, d)
        Minv.append(cv2.invertAffineTransform(A.astype(np.float64)))
        T = np.array([[d[0, 0] - d[2, 0], d[1, 0] - d[2, 0]], [d[0, 1] - d[2, 1], d[1, 1] - d[2, 1]]], np.float64)
        try:
            Tinv.append(np.linalg.inv(T))
        except np.linalg.LinAlgError:
            Tinv.append(np.zeros((2, 2)))
        d2.append(d[2].astype(np.float64))
        sq_w.append(sqw)
        keep.append((tr, d, lip_piece))
    lay = np.zeros((H, W, img.shape[2]), np.float32)
    cov = np.zeros((H, W), np.float32)
    ram = np.zeros((H, W), np.float32)
    sqm = np.zeros((H, W), np.float32)
    vimg = np.zeros((H, W), np.float32) if vis is not None else None
    if not keep:
        return lay, cov, sqm, ram, vimg, culled
    allp = np.vstack([d for _, d, _ in keep])
    x0, y0 = max(0, int(np.floor(allp[:, 0].min())) - 1), max(0, int(np.floor(allp[:, 1].min())) - 1)
    x1, y1 = min(W, int(np.ceil(allp[:, 0].max())) + 2), min(H, int(np.ceil(allp[:, 1].max())) + 2)
    if x1 <= x0 or y1 <= y0:
        return lay, cov, sqm, ram, vimg, culled
    ids = np.zeros((y1 - y0, x1 - x0), np.int32)
    off = np.float32([x0, y0])
    for k, (tr, d, _lp) in enumerate(keep):
        cv2.fillConvexPoly(ids, np.round((d - off) * 16).astype(np.int32), int(k + 1), cv2.LINE_8, 4)
    gy, gx = np.nonzero(ids)
    if gy.size == 0:
        return lay, cov, sqm, ram, vimg, culled
    kk = ids[gy, gx] - 1
    M = np.asarray(Minv)[kk]                                   # (n, 2, 3) dest -> source, per pixel
    px = (gx + x0).astype(np.float64)
    py = (gy + y0).astype(np.float64)
    sx = (M[:, 0, 0] * px + M[:, 0, 1] * py + M[:, 0, 2]).astype(np.float32)
    sy = (M[:, 1, 0] * px + M[:, 1, 1] * py + M[:, 1, 2]).astype(np.float32)
    mx = np.full((y1 - y0, x1 - x0), -1e6, np.float32)
    my = np.full((y1 - y0, x1 - x0), -1e6, np.float32)
    mx[gy, gx] = sx
    my[gy, gx] = sy
    pl = cv2.remap(img, mx, my, F.front_kernel(), borderMode=cv2.BORDER_REFLECT)
    rp = cv2.remap(RS, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    box = (slice(y0, y1), slice(x0, x1))
    sel = ids > 0
    lay[box][sel] = pl[sel]
    cov[box][sel] = 1.0
    ram[box][sel] = rp[sel]
    sqm[box][gy, gx] = np.asarray(sq_w, np.float32)[kk]
    if vimg is not None:
        Ti = np.asarray(Tinv)[kk]
        D2 = np.asarray(d2)[kk]
        qx, qy = px + 0.5 - D2[:, 0], py + 0.5 - D2[:, 1]
        l1 = Ti[:, 0, 0] * qx + Ti[:, 0, 1] * qy
        l2 = Ti[:, 1, 0] * qx + Ti[:, 1, 1] * qy
        trs = np.asarray([tr for tr, _d, _lp in keep])[kk]
        lps = np.asarray([lp for _t, _d, lp in keep])[kk]
        vv = vis[trs]                                            # (n, 3)
        vv = np.where(lps[:, None], 1.0, vv)
        vimg[box][gy, gx] = np.clip(l1 * vv[:, 0] + l2 * vv[:, 1] + (1 - l1 - l2) * vv[:, 2], 0, 1).astype(np.float32)
    return lay, cov, sqm, ram, vimg, culled


def jaw_to_hers(Q: np.ndarray, D: np.ndarray, d_tile: float, d_her: float) -> tuple[np.ndarray, dict]:
    """THE MESH ARM'S JAW FILL (crissa-78 / the User 2026-11-16, the paid up-tilt tester: from ~15 deg the posed tile's own chin drew a hard second
    line inside her face, 7-75 px above hers): the posed tile's jaw line (lib/jaw_fill.JAW, corner -> chin -> corner) is moved onto HER jaw line on this
    frame by the paste's own rule (jaw_fill.targets: an open class keeps the drop it has beyond hers; the chin never stops above hers), its lips, nose
    and upper cheeks held, by a thin-plate spline on the posed VERTICES - the pieces are then drawn as before, so it is no second resample. The region
    ends on her jaw line: below it her filmed neck shows (the tile's own chin edge and neck shadow are never drawn inside her face)."""
    import jaw_fill as JF
    held, jaw = list(JF.HELD), list(JF.JAW)
    tgt = JF.targets(D[jaw, :2], D[1, :2], D[JF.CHIN, :2], d_tile, d_her)
    model = JF.tps_fit(np.vstack([Q[held, :2], Q[jaw, :2]]), np.vstack([Q[held, :2], tgt]))
    Q2 = Q.copy()
    Q2[:, :2] = JF.tps_eval(model, Q[:, :2])
    Q2[held, :2] = Q[held, :2]                       # held means held: the lips, nose and upper cheeks never move
    ax = np.asarray(D[JF.CHIN, :2] - D[1, :2], dtype=np.float64)
    ax = ax / max(1e-6, float(np.linalg.norm(ax)))
    L = float(np.linalg.norm(D[JF.CHIN, :2] - D[1, :2]))
    return Q2, {"chin_target": round(max(0.0, float(d_tile) - float(d_her)) * L, 1),       # the rule's own: the class's drop beyond hers, never above hers
                "chin_before": round(float(np.dot(Q[JF.CHIN, :2] - D[JF.CHIN, :2], ax)), 1),
                "chin_after": round(float(np.dot(Q2[JF.CHIN, :2] - D[JF.CHIN, :2], ax)), 1), "drop": [round(float(d_tile), 3), round(float(d_her), 3)]}


def chin_keep_weight(d_tile: float, d_her: float, lo: float = 0.10, hi: float = 0.20) -> float:
    """1 = HER chin is kept (the class's jaw drop is ABOUT her film's: within `lo` of her closed nose->chin), 0 = the tile's chin is needed
    (they differ by `hi` or more either way: an open class past her closed jaw needs the tile's dropped chin; a closed class on her OPEN filmed
    jaw must end the face shorter, which only the fitted tile chin can); a smoothstep between (the jaw_fill.drop_frac rulers). 2026-11-16: a
    one-sided first cut kept her chin under a closed tile on her talking jaw and the stretched tile's own chin pad showed as a band"""
    return 1.0 - _ss((abs(float(d_tile) - float(d_her)) - lo) / max(1e-6, hi - lo))


def chin_keep_room(D: np.ndarray, Q: np.ndarray, mw: float, need: float = 0.10) -> float:
    """1 = there is room between the posed tile's lower lip (Q 17) and HER labiomental fold (D 18) to end the paint above her chin pad, 0 = none
    (the tile's lower lip lands on or below her fold: an open class on her near-closed jaw - the 11-16 d15 AH arc: lip 133 px down her axis, her
    fold 134; a softer edge only spread the tile's dropped chin wider over her pad, 11.3 -> 17.3 gray). A smoothstep over `need` mouth widths."""
    ax = np.asarray(D[152, :2] - D[1, :2], dtype=np.float64)
    ax = ax / max(1e-6, float(np.linalg.norm(ax)))
    gap = float(np.dot(np.asarray(D[18, :2], dtype=np.float64) - np.asarray(Q[17, :2], dtype=np.float64), ax))
    return _ss(gap / max(1e-6, float(need) * float(mw)))


def chin_keep_alpha(D: np.ndarray, Q: np.ndarray, shape: tuple, mw: float, fade: float = 0.10) -> tuple[np.ndarray, dict]:
    """THE CHIN IS HERS (the User 2026-11-16 on the up-tilt jaw sheet: "4th best. Not perfect loses her cleft chin"; crissa-78: paint only as
    much of the lower face as the class needs, the way the flat paste leaves her filmed skin): 1 above the cut, 0 from her chin pad down, along HER
    nose->chin axis. The fade starts below the LOWER of the two lower lips (the posed tile's 17 and hers: with her filmed jaw open and a closed
    tile, her own lower lip must stay covered) and ends at her labiomental fold (18), at least 0.10 mouth widths long: her chin pad, its cleft
    and her jaw line are her film."""
    H, W = shape
    ax = np.asarray(D[152, :2] - D[1, :2], dtype=np.float64)
    ax = ax / max(1e-6, float(np.linalg.norm(ax)))
    o = np.asarray(D[1, :2], dtype=np.float64)
    t = lambda P: float(np.dot(np.asarray(P[:2], dtype=np.float64) - o, ax))          # noqa: E731
    t0 = max(t(Q[17]), t(D[17])) + 0.03 * mw
    t1 = max(t(D[18]), t0 + float(fade) * mw)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    tt = (xx - float(o[0])) * float(ax[0]) + (yy - float(o[1])) * float(ax[1])
    u = np.clip((tt - t0) / max(1e-6, t1 - t0), 0.0, 1.0)
    return (1.0 - u * u * (3.0 - 2.0 * u)).astype(np.float32), {"cut_from": round(t0, 1), "cut_to": round(t1, 1), "her_chin": round(t(D[152]), 1)}


# THE RENDER'S OWN PROFILE (crissa-opus for crissa-78, 2026-11-18; the User 11-18: "in profile the lips lack their curves like it tried to make
# them flush to face", "like they are inserted"). The arm paints only inside the posed dot mesh (`cov`), and at profile her dots run INSIDE her lip
# tips: a render set's lips past that outline (v9 at the 54 bin: 4-28 px) never reached the glass, and her filmed lip tip showed instead (the third
# copy of one fault: the heads' training masks, the tile export, and this clip). With a render tile (its own alpha), on the PROFILE side (the nose
# tip's side of her nose-base -> chin line, outside her dots' hull), from just below the nose base to her chin hollow:
#   - the render continues past the mesh by the nearest posed triangle's own map, and ITS alpha decides (lip tips, chin edge);
#   - where the render's silhouette is INSIDE her filmed lip, her film may not show: the pixels OUTSIDE the render's silhouette take her backdrop
#     (inpainted from her film's backdrop only, never from her face), weighted by (1 - the render's alpha), so the fill follows the render's own
#     soft edge and never touches the render's face (an offline fill that painted backdrop over the lips read as a "caved in" mouth).
# Off (profile_reach 0) = byte for byte. The conductor's switch: HOUSE_MOUTH_MESH_R3D_PROFILE (dark).
PROFILE_TOP = (0.05, 0.10)
LIP_RING = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146)     # the outer lip line, in order
SHADE_LIPZONE = os.environ.get("HOUSE_MOUTH_MESH_SHADE_LIPZONE", "1").strip().lower() not in ("0", "false", "off", "no")   # the shading match leaves the mouth out (render(shade=True))
SHADE_HERFACE = os.environ.get("HOUSE_MOUTH_MESH_SHADE_HERFACE", "1").strip().lower() not in ("0", "false", "off", "no")   # the shading match measures her face only
SHADE_FAST = os.environ.get("HOUSE_MOUTH_MESH_SHADE_FAST", "1").strip().lower() not in ("0", "false", "off", "no")   # the shading blurs at 1/4 size (_sblur)
PROFILE_LIP_RING = os.environ.get("HOUSE_MOUTH_MESH_R3D_PROFILE_LIPRING", "1").strip().lower() not in ("0", "false", "off", "no")   # pale render lips found by their ring (_profile_step)


def _lipness(bgr, ring_xy, skin_xy, lo: float = 0.35, hi: float = 0.65):
    """0..1 per pixel: how LIP a pixel is by redness (Lab a*), scaled between this picture's own skin (median a* at skin_xy) and its own
    lips (median a* inside the lip ring). None when the two cannot be told apart (under 4 a* apart)."""
    a = cv2.cvtColor(np.clip(bgr, 0, 255).astype(np.uint8), cv2.COLOR_BGR2LAB)[..., 1].astype(np.float32)
    m = np.zeros(a.shape, np.uint8)
    cv2.fillPoly(m, [np.round(ring_xy).astype(np.int32)], 1)
    m = cv2.erode(m, np.ones((3, 3), np.uint8), iterations=2)
    H, W = a.shape
    sk = [a[int(y), int(x)] for x, y in skin_xy if 0 <= int(x) < W and 0 <= int(y) < H]
    if m.sum() < 20 or len(sk) < 3:
        return None, None
    al, ask = float(np.median(a[m > 0])), float(np.median(sk))
    if al - ask < 4.0:
        return None, (al, ask)
    u = np.clip(((a - ask) / (al - ask) - lo) / (hi - lo), 0.0, 1.0)
    return (u * u * (3.0 - 2.0 * u)).astype(np.float32), (al, ask)


ERASE_REACH = 1.0        # her filmed lip is erased this far (x the render's reach) past the paint
MEET_PX = 6.0            # the reach blends into the solid paint over this many px
NEAR_LIP_PX = 4          # the render's skin painted this far around its own lips past the paint
SKIN_DOTS = (18, 200, 199, 175, 152, 164, 2, 98, 327, 57, 287, 202, 422, 210, 430)     # chin, below the lip, the philtrum, the cheeks by the mouth
      # the reach ramps in from this share of nose-base -> chin below the nose base (the render's nose base is never painted)


def _profile_step(out, b, al, img, RS, S, Q, D, tris, s, lips_full, ratio, reach, S3=None, D3=None, tone_g=None):
    """(out, info): the profile reach on one painted frame (all arrays in the same box: out/b H x W x 3, al the paint's alpha, img/RS the source,
    Q/D box px). Where the paint is SOLID (alpha >= 0.9) nothing changes; on the profile side, where it is faded or absent (the edge-on pieces the
    paint fades, the mesh's outline inside her lips), each pixel takes the render from its nearest solid pixel's own source point plus the step out
    through one map of the lips and lower face, and the render's own alpha decides over her backdrop."""
    H, W = out.shape[:2]
    inf = {"reach": reach}
    try:
        p0 = np.asarray(D[2, :2], np.float64)
        ax = np.asarray(D[152, :2], np.float64) - p0
        n2c = float(np.linalg.norm(ax))
        if n2c < 8.0:
            return out, dict(inf, why="no face length")
        ax = ax / n2c
        nrm = np.array([-ax[1], ax[0]])
        sgn = 1.0 if float(np.dot(np.asarray(D[1, :2], np.float64) - p0, nrm)) >= 0.0 else -1.0
        t_end = max(float(np.dot(np.asarray(D[18, :2], np.float64) - p0, ax)), float(np.dot(np.asarray(Q[18, :2], np.float64) - p0, ax)))
        R = max(3.0, reach * n2c)
        rp = 0.04 * n2c
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        tt = (xx - p0[0]) * ax[0] + (yy - p0[1]) * ax[1]
        cc = ((xx - p0[0]) * nrm[0] + (yy - p0[1]) * nrm[1]) * sgn
        # THE REACH TAPERS, never a straight cut (a weight ramp across the band drew a step under the nose and at the chin hollow, where the
        # render's philtrum and chin stand past hers): full from her upper-lip top to her lower lip, down to 0 at the nose base and the chin hollow
        tq = lambda q: float(np.dot(np.asarray(q[:2], np.float64) - p0, ax))      # noqa: E731
        t_top0 = PROFILE_TOP[0] * n2c
        t_top1 = max(t_top0 + 2.0, min(tq(D[0]), tq(Q[0])) - 0.02 * n2c)
        t_bot1 = max(tq(D[17]), tq(Q[17]))
        t_bot0 = max(t_bot1 + 2.0, t_end + 0.06 * n2c)
        u0 = np.clip((tt - t_top0) / max(1e-6, t_top1 - t_top0), 0.0, 1.0)
        u1 = np.clip((t_bot0 - tt) / max(1e-6, t_bot0 - t_bot1), 0.0, 1.0)
        wt = (u0 * u0 * (3.0 - 2.0 * u0)) * (u1 * u1 * (3.0 - 2.0 * u1))
        # the posed triangles that paint (the same cull as the layers), each pixel's own triangle
        tid = np.full((H, W), -1, np.int32)
        ok = []
        for tr in tris:
            a = S[tr, :2].astype(np.float32)
            d = Q[tr, :2].astype(np.float32)
            a_s = (a[1, 0] - a[0, 0]) * (a[2, 1] - a[0, 1]) - (a[2, 0] - a[0, 0]) * (a[1, 1] - a[0, 1])
            a_d = (d[1, 0] - d[0, 0]) * (d[2, 1] - d[0, 1]) - (d[2, 0] - d[0, 0]) * (d[1, 1] - d[0, 1])
            if abs(a_d) < 0.3 or abs(a_s) < 0.3 or (a_s > 0) != (a_d > 0):
                continue
            sq = abs(a_d) / (abs(a_s) * s * s + 1e-9)
            if _ss((sq - 0.20) / 0.25) < 0.99:          # anchors only on pieces drawn whole (an edge-on piece maps a stripe)
                continue
            cv2.fillConvexPoly(tid, np.round(d).astype(np.int32), len(ok))
            ok.append(tr)
        anch = (tid >= 0).astype(np.uint8)                      # pieces drawn whole: their own map is good
        solid = ((anch > 0) & (al >= 0.9)).astype(np.uint8)    # where the paint stands as it is
        if not anch.any():
            return out, dict(inf, why="no whole pieces")
        dist_a = cv2.distanceTransform(1 - anch, cv2.DIST_L2, 5)
        Rl = R * wt                                              # the reach at this height
        # inside the solid paint, a soft band on the profile side where the reach's render blends in (the pieces' map and the pose land a
        # few px apart: a hard meeting drew a line inside the lip)
        dist_in = cv2.distanceTransform(solid, cv2.DIST_L2, 5)
        Z = (cc > 0.0) & (wt > 0.0) & (((solid == 0) & (dist_a <= Rl + 1.5)) | ((solid > 0) & (dist_in <= MEET_PX)))
        # HER LIP'S ERASE IS NOT TAPERED (11-18 check: an arc of her filmed lip stayed outside the painted lip where the taper shortened the
        # reach, with a thin dark line along it): her filmed lip may stand out anywhere from the nose base to the chin hollow, the full reach
        Re = ERASE_REACH * R                                     # her pucker can stand past the render's own reach (57 deg: past 24 px)
        Ze = (cc > 0.0) & (solid == 0) & (dist_a <= Re + 1.5) & (tt >= t_top0 - 3.0) & (tt <= t_bot0 + 3.0)
        ue = (np.clip((tt - t_top0) / 3.0 + 1.0, 0.0, 1.0) * np.clip((t_bot0 - tt) / 3.0 + 1.0, 0.0, 1.0)).astype(np.float32)   # 3 px row ramps
        if not (Z | Ze).any():
            return out, dict(inf, why="no profile past the paint")
        ys, xs = np.nonzero(Z | Ze)
        y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        # THE MAP PAST THE PIECES IS THE HEAD'S OWN POSE: the render was posed onto her by one 3-D similarity of its dots (Q = s R S + t, then
        # one slide along her axis), so a point of the render at depth z lands at s R [x y z] + t; past the dots the depth is the nearest dots'
        # (smoothly carried), and the frame point is solved back for (x, y). It agrees with the pieces where the dots are, and it cannot fold.
        try:
            s3, R3, t3 = F.umeyama(S3[ANCH], D3[ANCH])
        except (np.linalg.LinAlgError, ValueError):
            return out, dict(inf, why="no pose")
        Qr = (s3 * (R3 @ S3.T)).T + t3
        sh = np.median(Q[:, :2] - Qr[:, :2], axis=0)            # the place slide and the box offset
        g = int(np.ceil(R)) + 4
        Y0, Y1, X0, X1 = max(0, y0 - g), min(H, y1 + g), max(0, x0 - g), min(W, x1 + g)
        zz = np.zeros((Y1 - Y0, X1 - X0), np.float64)
        wz = np.zeros_like(zz)
        qi = np.round(Q[:, :2]).astype(int)
        inb = (qi[:, 0] >= X0) & (qi[:, 0] < X1) & (qi[:, 1] >= Y0) & (qi[:, 1] < Y1)
        np.add.at(zz, (qi[inb, 1] - Y0, qi[inb, 0] - X0), S3[inb, 2])
        np.add.at(wz, (qi[inb, 1] - Y0, qi[inb, 0] - X0), 1.0)
        if wz.sum() < 3:
            return out, dict(inf, why="no dots near the profile")
        sg = max(3.0, 0.6 * R)
        zf = cv2.GaussianBlur(zz, (0, 0), sg) / (cv2.GaussianBlur(wz, (0, 0), sg) + 1e-12)
        nz = cv2.GaussianBlur(wz, (0, 0), sg)
        if (nz < 1e-6).any():                                    # beyond the blur's reach: the nearest dots' depth
            zf = np.where(nz < 1e-6, float(np.median(S3[inb, 2])), zf)
        gy, gx = np.mgrid[Y0:Y1, X0:X1].astype(np.float64)
        M2 = s3 * R3[:2, :2]
        Mi2 = np.linalg.inv(M2)
        ux = gx - t3[0] - sh[0] - s3 * R3[0, 2] * zf
        uy = gy - t3[1] - sh[1] - s3 * R3[1, 2] * zf
        mxa = Mi2[0, 0] * ux + Mi2[0, 1] * uy
        mya = Mi2[1, 0] * ux + Mi2[1, 1] * uy
        mx = mxa[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0].astype(np.float32)
        my = mya[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0].astype(np.float32)
        dist_out = cv2.distanceTransform(1 - solid, cv2.DIST_L2, 5)
        # the render's colour carried past its own outline before sampling (its backdrop mixed into the edge pixels drew a dark rim)
        okm = (mx > -1e3)
        ex0, ey0 = max(0, int(np.floor(mx[okm].min())) - 4), max(0, int(np.floor(my[okm].min())) - 4)
        ex1, ey1 = min(img.shape[1], int(np.ceil(mx[okm].max())) + 5), min(img.shape[0], int(np.ceil(my[okm].max())) + 5)
        src = img
        if ex1 > ex0 + 2 and ey1 > ey0 + 2 and img.shape[2] >= 4:
            sb = img[ey0:ey1, ex0:ex1]
            hole = (sb[..., 3] < 200).astype(np.uint8)
            if hole.any() and (1 - hole).any():
                filled = cv2.inpaint(np.clip(sb[..., :3], 0, 255).astype(np.uint8), hole * 255, 3, cv2.INPAINT_TELEA).astype(np.float32)
                src = img.copy()
                src[ey0:ey1, ex0:ex1, :3] = np.where(hole[..., None] > 0, filled, sb[..., :3])
        ext = cv2.remap(src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        rs = cv2.remap(RS, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        tA = np.clip(ext[..., 3] / 255.0, 0.0, 1.0) * np.clip(rs, 0.0, 1.0)
        col = ext[..., :3]
        if ratio is not None:
            col = np.clip(col * ratio[y0:y1, x0:x1], 0, 255)
        # LIPS ONLY (the render's philtrum and chin outline stand 5-15 px off hers at 48-57 deg: any limit cut through that skin as a seam):
        # past the paint the render gives its LIP pixels; her skin outline stays the paint's and her film's
        sx0, sy0 = max(0, int(S[list(LIP_RING), 0].min()) - 60), max(0, int(S[list(LIP_RING), 1].min()) - 60)
        sx1, sy1 = min(img.shape[1], int(S[list(LIP_RING), 0].max()) + 60), min(img.shape[0], int(S[list(LIP_RING), 1].max()) + 60)
        _, rref = _lipness(img[sy0:sy1, sx0:sx1, :3], S[list(LIP_RING), :2] - [sx0, sy0], S[list(SKIN_DOTS), :2] - [sx0, sy0])
        if rref is None or rref[0] - rref[1] < 4.0:
            if not PROFILE_LIP_RING:
                return out, dict(inf, why="the render's lips and skin are not told apart", lip_ref=rref)
            # PALE LIPS BY THE RING (crissa-fb 2026-11-19): a render whose lips are as pale as its skin (the EE grin: a* 138 vs 135) gave up
            # here, so neither its lip tips nor HER lip erase ran and her filmed pucker stood in front of the painted mouth (talk-45w f208, Fable's
            # 3D-lips review "double image"). Its lips are then the render's own outer lip ring (its dots, a little grown), carried by the same map.
            lm = np.zeros(img.shape[:2], np.uint8)
            cv2.fillPoly(lm, [np.round(S[list(LIP_RING), :2]).astype(np.int32)], 255)
            mwr = float(np.linalg.norm(S[291, :2] - S[61, :2]))
            kr = max(3, int(0.06 * mwr) | 1)
            lm = cv2.GaussianBlur(cv2.dilate(lm, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kr, kr))), (0, 0), 1.0)
            lipr = (cv2.remap(lm, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0).astype(np.float32) / 255.0)
            inf["lip_by"] = "ring"
            rref = (rref[0], rref[1]) if rref is not None else (0.0, 0.0)
        else:
            ac = cv2.cvtColor(np.clip(col, 0, 255).astype(np.uint8), cv2.COLOR_BGR2LAB)[..., 1].astype(np.float32)
            ur = np.clip(((ac - rref[1]) / (rref[0] - rref[1]) - 0.35) / 0.30, 0.0, 1.0)
            lipr = (ur * ur * (3.0 - 2.0 * ur)).astype(np.float32)
        # the lip as one piece: holes closed (her teeth and the mouth's dark inside sit between the lips), its own soft rim with it
        lipr = cv2.morphologyEx(lipr, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        lipr = cv2.GaussianBlur(cv2.dilate(lipr, np.ones((3, 3), np.uint8)), (0, 0), 0.8)
        if tone_g is not None:     # the tone read ahead: the render's skin at the field's gain, its lips at their own gentle gain
            _lw = lipr[..., None]
            col = np.clip(col * (tone_g[0][y0:y1, x0:x1] * (1.0 - _lw) + np.asarray(tone_g[1], np.float32).reshape(1, 1, 3) * _lw), 0, 255)
        # ...and the render's own skin right around its lips (their tips and corners): the paint's faded edge pieces there drew a ghost outline
        near = cv2.GaussianBlur(cv2.dilate(lipr, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * NEAR_LIP_PX + 1, 2 * NEAR_LIP_PX + 1))), (0, 0), 1.5)
        tL = (tA * np.maximum(lipr, near)).astype(np.float32)
        # only the render's lip JOINED to the solid paint (a far source point can land on another part of the head)
        sz = solid[y0:y1, x0:x1] > 0
        nl, cl = cv2.connectedComponents(((tL > 0.15) | sz).astype(np.uint8), connectivity=8)
        if nl > 1:
            keep = np.zeros(nl, bool)
            keep[np.unique(cl[sz])] = True
            keep[0] = False
            tL = tL * keep[cl]
        # HER filmed lip past the render's: her backdrop there (inpainted from her backdrop only, never from her face), and ONLY on her lip:
        # her skin is never painted over (a fill over the lips read as a "caved in" mouth)
        pb = int(np.ceil(Re)) + 6
        by0, by1, bx0, bx1 = max(0, y0 - pb), min(H, y1 + pb), max(0, x0 - pb), min(W, x1 + pb)
        bb = np.clip(b[by0:by1, bx0:bx1], 0, 255).astype(np.uint8)
        herlip, href = _lipness(bb, D[list(LIP_RING), :2] - [bx0, by0], D[list(SKIN_DOTS), :2] - [bx0, by0])
        inf["lip_ref"] = [round(rref[0], 1), round(rref[1], 1)] + ([round(href[0], 1), round(href[1], 1)] if href else [])
        e = np.zeros((y1 - y0, x1 - x0), np.float32)
        Bz = np.zeros((y1 - y0, x1 - x0, 3), np.float32)
        if herlip is not None:
            aa = cv2.cvtColor(bb, cv2.COLOR_BGR2LAB)[..., 1].astype(np.float32)
            far = ((cc > 0.0) & (solid == 0) & (dist_a > Re) & (dist_a <= Re + 2.0 * R))[by0:by1, bx0:bx1]
            nbg = int(far.sum())
            inf["backdrop_px"] = nbg
            if nbg >= 30:
                ref = float(np.median(aa[far]))
                mad = float(np.median(np.abs(aa[far] - ref))) * 1.4826
                face = (aa > ref + max(4.0, 3.0 * mad)).astype(np.uint8)
                # ...and her lip's own dark outline (a shadowed rim is darker than the backdrop, not redder: it stayed as a thin dark arc)
                ll = cv2.cvtColor(bb, cv2.COLOR_BGR2LAB)[..., 0].astype(np.float32)
                lref = float(np.median(ll[far]))
                face = face | (ll < lref - 15.0).astype(np.uint8)
                face = cv2.dilate(face, np.ones((3, 3), np.uint8), iterations=2)
                grow = cv2.dilate((Z | Ze)[by0:by1, bx0:bx1].astype(np.uint8), np.ones((3, 3), np.uint8), iterations=int(np.ceil(0.12 * n2c)) + 2)
                # her lip with its whole rim (the outline's blended pixels are neither red nor dark enough to read as face: they stayed as a
                # faint ring of her old lip); erasing a pixel that is already backdrop changes nothing
                hlb = cv2.dilate((herlip > 0.3).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
                mask = ((face | hlb) & grow).astype(np.uint8)
                if mask.any():
                    Bb = cv2.inpaint(bb, mask * 255, 5, cv2.INPAINT_TELEA).astype(np.float32)
                    Bz = Bb[y0 - by0:y1 - by0, x0 - bx0:x1 - bx0]
                    hl = cv2.GaussianBlur((hlb & grow).astype(np.float32), (0, 0), 1.0)
                    hl = hl[y0 - by0:y1 - by0, x0 - bx0:x1 - bx0]
                    e = hl.astype(np.float32)
                    inf["erase_px"] = int((e * Z[y0:y1, x0:x1] > 0.5).sum())
        # the weight: 1 inside the reach, a 3 px soft edge at its tapered limit (a curve along the paint, never across it)
        zw = (np.clip((Rl[y0:y1, x0:x1] - dist_a[y0:y1, x0:x1]) / 3.0 + 0.5, 0.0, 1.0) * Z[y0:y1, x0:x1]).astype(np.float32)
        sb_ = solid[y0:y1, x0:x1] > 0
        zw[sb_] = (np.clip(1.0 - dist_in[y0:y1, x0:x1][sb_] / MEET_PX, 0.0, 1.0) * wt[y0:y1, x0:x1][sb_]) * Z[y0:y1, x0:x1][sb_]
        o = out.copy()
        ob = o[y0:y1, x0:x1]
        zew = (np.clip((Re - dist_a[y0:y1, x0:x1]) / 3.0 + 0.5, 0.0, 1.0) * Ze[y0:y1, x0:x1] * ue[y0:y1, x0:x1]).astype(np.float32)
        zew = np.maximum(zew, zw)
        # PAST THE SOLID PAINT HER FILM IS THE GROUND, never the paint's faded edge pieces (they drew a thin dark line in front of the lips at
        # 57): her film, her lip erased (the render over her backdrop there), then the render's lips on top
        bz = np.clip(b[y0:y1, x0:x1], 0, 255).astype(np.float32)
        ground = bz * (1.0 - e[..., None]) + (col * tA[..., None] + Bz * (1.0 - tA[..., None])) * e[..., None]
        wf = (zew * (solid[y0:y1, x0:x1] == 0))[..., None]
        ob = ob * (1.0 - wf) + ground * wf
        we = (e * zew * (solid[y0:y1, x0:x1] > 0))[..., None]
        ob = ob * (1.0 - we) + (col * tA[..., None] + Bz * (1.0 - tA[..., None])) * we      # her lip under the solid paint's edge band
        wl = (tL * zw)[..., None]
        ob = ob * (1.0 - wl) + col * wl
        o[y0:y1, x0:x1] = ob
        zw = np.maximum(np.maximum(e * zew, tL * zw), zew * (solid[y0:y1, x0:x1] == 0))   # what the reach changed (the two-render mix keeps the nearer render there)
        inf.update(zone_px=int(Z.sum()), R=round(R, 1), painted_px=int((zw > 0.5).sum()))
        inf["_pz"] = (y0, x0, zw)          # the reach's weights in this box (render() moves them to frame px; the caller pops them)
        return o, inf
    except (cv2.error, ValueError, IndexError, np.linalg.LinAlgError) as ex:
        return out, dict(inf, why="error: %s" % ex)


INNER_RING = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)     # the inner lip line, in order


def _sblur(x: np.ndarray, sig: float) -> np.ndarray:
    """THE SHADING MATCH'S WIDE BLURS AT A QUARTER SIZE (crissa-fb 2026-11-19, found by crissa-b6 / Fable with py-spy: these blurs were
    ~70 % of a ~450 ms cold 3-D mouth, 6,900 of render()'s 8,319 samples): a low-frequency light field, so shrink (area), blur at sig/f, grow
    back (linear); measured max 0.05 of 255 apart. Off (HOUSE_MOUTH_MESH_SHADE_FAST=0) or a small sigma = the full-size blur, byte for byte."""
    f = 4
    if not SHADE_FAST or sig < 4.0 * f or min(x.shape[0], x.shape[1]) < 8 * f:
        return cv2.GaussianBlur(x, (0, 0), sig)
    h, w = x.shape[:2]
    sm = cv2.resize(x, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    sm = cv2.GaussianBlur(sm, (0, 0), sig / f)
    out = cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR)
    return out.reshape(x.shape).astype(np.float32) if out.ndim != x.ndim else out.astype(np.float32)


def _shade_ratio(b: np.ndarray, lay: np.ndarray, al: np.ndarray, Q: np.ndarray, D: np.ndarray, mw: float, info: dict) -> np.ndarray:
    """The shading match's gain field (H x W x 3, 0.5..2.0): her film's soft skin light over the posed tile's, her face only, lips gain 1."""
    sig = max(2.0, 0.35 * mw)
    w = (al > 0.5).astype(np.float32)
    if SHADE_HERFACE:
        # HER FACE ONLY (crissa-fb 2026-11-19): at profile the paint covers backdrop past her face line (the EE grin's cheek and chin
        # stand forward of hers); the match read "her film is brighter here" off the BACKDROP and lifted the render there into a pale block
        # with a straight edge (talk-45w f30/f240). The light is measured only where her film is her face (her own posed dot mesh, 2 px in).
        hf = np.zeros(w.shape, np.uint8)
        for tr in canonical_triangles():
            cv2.fillConvexPoly(hf, np.round(np.asarray(D)[tr, :2]).astype(np.int32), 1)
        hf = cv2.erode(hf, np.ones((5, 5) if mw >= 40.0 else (3, 3), np.uint8))
        w = (w * hf.astype(np.float32)).astype(np.float32)
        info["shade_herface"] = True
    if SHADE_LIPZONE:
        # THE LIPS ARE NOT SKIN (crissa-fb 2026-11-18, found by crissa-27 on the User's test entry: a bright white rim around the tall Ah and
        # the AH / OH station lips with the shading match on). The match divided her film's low-frequency light by the tile's over the mouth too:
        # her closed lips against the tile's dark open mouth read as "the tile is too dark here" and lifted its lips to the 2.0 clamp. Now the
        # mouth and lips of BOTH (her outer lip line and the posed tile's, widened by 0.12 mouth widths) are left out of the measure, and the
        # ratio there is the surrounding skin's (the same rule as render3d-tone's lip zone, d2b8bd58d). Kill HOUSE_MOUTH_MESH_SHADE_LIPZONE=0.
        lzm = np.zeros(w.shape, np.uint8)
        for P in (Q, D):
            cv2.fillConvexPoly(lzm, cv2.convexHull(np.round(np.asarray(P)[list(LIP_RING), :2]).astype(np.int32)), 1)
        kz = max(3, int(0.24 * mw) | 1)
        w = (w * (1.0 - cv2.dilate(lzm, np.ones((kz, kz), np.uint8)).astype(np.float32))).astype(np.float32)
        info["shade_lipzone"] = True
    den = _sblur(w, sig)[..., None] + 1e-3
    ratio = np.clip((_sblur(b * w[..., None], sig) / den) /
                    (_sblur(lay * w[..., None], sig) / den + 1e-3), 0.5, 2.0)
    if SHADE_LIPZONE:
        # inside the left-out mouth the near blur has little skin under it: there the ratio comes from a blur three times wider (still skin only)
        sig3 = 3.0 * sig
        den3 = _sblur(w, sig3)[..., None] + 1e-3
        wide = np.clip((_sblur(b * w[..., None], sig3) / den3) /
                       (_sblur(lay * w[..., None], sig3) / den3 + 1e-3), 0.5, 2.0)
        t = np.clip((den - 0.05) / 0.25, 0.0, 1.0)
        ratio = ratio * t + wide * (1.0 - t)
        # the lips and the mouth keep their OWN colour (gain 1; lips do not shade like skin: on a mirror-lit take a 2x skin lift washed them
        # pale), fading to the skin's ratio over the widened band around them
        zl = cv2.GaussianBlur(lzm.astype(np.float32), (0, 0), max(1.5, 0.06 * mw))[..., None]
        ratio = ratio * (1.0 - zl) + 1.0 * zl
    return ratio


def tone_field(Q: np.ndarray, skin: np.ndarray, lip, shape: tuple, mw: float, sig_mw: float = 0.15):
    """(G, Gs, lip): THE RENDER'S TONE, READ AHEAD (render3d-tone.json, scripts/render3d-tone.py; the User 11-16: "shading match preprocessing yes. at
    runtime? no."): the stored per-dot skin gains (BGR) spread over the posed dots Q (box px) into a smooth field at a quarter size (low frequencies
    only, sigma 0.15 mouth widths; far from every dot it goes to 1), the lips at their own gentle gain, the inside of the mouth (teeth, tongue) at 1.
    Nothing here measures her film."""
    H, W = int(shape[0]), int(shape[1])
    f = 4
    h, w = (H + f - 1) // f, (W + f - 1) // f
    skin = np.asarray(skin, np.float32)
    vs = [v for v in range(min(468, len(skin))) if v not in LIPS]
    P = np.asarray(Q, np.float64)[vs, :2] / f
    xi, yi = np.round(P[:, 0]).astype(int), np.round(P[:, 1]).astype(int)
    ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
    num = np.zeros((h, w, 3), np.float32)
    den = np.zeros((h, w), np.float32)
    np.add.at(num, (yi[ok], xi[ok]), skin[np.asarray(vs)[ok]])
    np.add.at(den, (yi[ok], xi[ok]), 1.0)
    sg = max(1.0, float(sig_mw) * float(mw) / f)
    num = cv2.GaussianBlur(num, (0, 0), sg)
    den = cv2.GaussianBlur(den, (0, 0), sg)
    e = 1e-3 * float(den.max() if den.size else 1.0)
    gs = (num + e) / (den[..., None] + e)
    Gs = cv2.resize(gs, (W, H), interpolation=cv2.INTER_LINEAR)
    lip = np.asarray(lip if lip is not None else (1.0, 1.0, 1.0), np.float32).reshape(1, 1, 3)
    outer = np.zeros((H, W), np.uint8)
    inner = np.zeros((H, W), np.uint8)
    cv2.fillPoly(outer, [np.round(np.asarray(Q)[list(LIP_RING), :2]).astype(np.int32)], 1)
    cv2.fillPoly(inner, [np.round(np.asarray(Q)[list(INNER_RING), :2]).astype(np.int32)], 1)
    Lo = cv2.GaussianBlur(outer.astype(np.float32), (0, 0), 1.5)
    Li = np.minimum(cv2.GaussianBlur(inner.astype(np.float32), (0, 0), 1.5), Lo)
    G = Gs * (1.0 - Lo[..., None]) + lip * (Lo - Li)[..., None] + Li[..., None]
    return G.astype(np.float32), Gs.astype(np.float32), lip


def render(src: np.ndarray, S: np.ndarray, base: np.ndarray, D: np.ndarray, mode: str = "lowerhead", shade: bool = False, own_jaw: bool = True,
           lips_full: bool = False, feather: float = 1.0, fast: bool = False, place: bool = False, jaw=None, chin_keep: bool = False, chin_fade: float = 0.10,
           chin_drop: tuple = (0.10, 0.20), chin_side=None, soft_chin_px: float = 0.0, src_alpha: bool = False,
           profile_reach: float = 0.0, tone=None, light=None, lower_half: bool = False, attach=None):
    """(painted frame | None, info). src = the tile's source film frame (BGR), S its mesh (film px, z kept), D her mesh on this frame (paint px).
    profile_reach > 0 (a render tile with its own alpha only; see profile_reach() below): past the posed dot mesh on the profile side the render's
    own alpha decides, out to that share of her nose-base -> chin length; 0 = byte for byte as before."""
    info: dict = {"mode": mode}
    S = np.asarray(S, dtype=np.float64)[:468]
    D = np.asarray(D, dtype=np.float64)[:468]
    try:
        s, R, t = F.umeyama(S[ANCH], D[ANCH])
    except (np.linalg.LinAlgError, ValueError):
        return None, {"why": "no pose"}
    Q = (s * (R @ S.T)).T + t
    _aw = 0.0
    if attach is not None:
        # THE NEAR NOSTRIL AT A TURN (crissa-72 2026-11-23 for the live 3D arm; the User 2026-11-13: "so no profile pins to render's lip",
        # "nailed it with the nostril"): attach = (her near ala dot index, weight 0..1): the posed draw is moved by weight x (her near nostril -
        # its own), and the lip-line place below is scaled by (1 - weight), so a turned head keeps its own lips at their size on her nostril.
        # None = byte for byte as before.
        _ai, _aw = int(attach[0]), float(min(1.0, max(0.0, attach[1])))
        if _aw > 0.0:
            _dn = (np.asarray(D[_ai, :2], dtype=np.float64) - Q[_ai, :2]) * _aw
            Q = Q.copy()
            Q[:, :2] += _dn
            info["nostril_shift_px"] = [round(float(_dn[0]), 1), round(float(_dn[1]), 1)]
    if place and _aw < 1.0:
        # THE PLACE FROM THE PEG (crissa-78 / the User 2026-11-16, the up-tilt sheet: the posed tile has an up tilt's SHAPE but sat 6 px low;
        # the tilt pin had the PLACE): the posed lower head slides along HER nose->chin axis so its upper-lip line lands on hers; the region starts
        # below the nose base, so the nostril line stays hers
        ax = np.asarray(D[152, :2] - D[1, :2], dtype=np.float64)
        ax = ax / max(1e-6, float(np.linalg.norm(ax)))
        dl = float(np.dot(np.asarray(D[0, :2], dtype=np.float64) - Q[0, :2], ax)) * (1.0 - _aw)
        Q = Q.copy()
        Q[:, :2] += dl * ax
        info["place_px"] = round(dl, 1)
        info["lip_at"] = [round(float(Q[0, 0]), 2), round(float(Q[0, 1]), 2)]       # where the tile's upper-lip point was placed (a reading check)
    if jaw is not None and mode != "patch":
        # jaw = (the tile take's jaw drop, hers on this frame), lib/jaw_fill.drop_frac; None = the tile's own posed jaw (as before)
        Q, info["jaw_fit"] = jaw_to_hers(Q, D, float(jaw[0]), float(jaw[1]))
    keep, top, ramp_px = region(S, mode)
    ramp_px = ramp_px * float(feather)          # the feather scale (1 = as measured 11-16; 0.5 = half): the top ramp and the seam fade
    topx = None
    if lower_half and mode != "patch" and ramp_px > 0:
        # THE LOWER HALF OF THE HEAD (crissa-ed 2026-11-21; the conductor passes it for a 3-D head tile when the library line
        # HOUSE_MOUTH_MESH_LOWER_HALF=1; off = byte for byte). the User 11-20 06:00 "unpainted, unstretched upper lip above the thin pulled lip",
        # 11-21 "Certainly cannot cut off the upper lip" / "Never did we say anything but lower half of head" / "to her nose and cheekbones".
        # (1) The top fade ran 0.30 mouth-widths down from just under the source's nose base, so a raised upper lip sat in it half painted:
        #     it now ends 0.04 mouth-widths ABOVE the source's own upper-lip top (dots 0 / 37 / 267), never longer than before.
        # (2) The top is no longer one straight line at the nose base: beyond 0.3 eye-widths from the nose's centre line it rises smoothly
        #     (over 0.15 eye-widths) to 0.40 eye-widths above the nose base, so the cheeks and the folds beside the nose are the head's. The
        #     centre band still starts below the nose base: her nose is never painted.
        # (3) below, the seam fade no longer reads the region's own top as a seam.
        mw_ = float(np.linalg.norm(S[F.LIP_L, :2] - S[F.LIP_R, :2]))
        lip_top = float(np.min(S[[0, 37, 267], 1]))
        ramp_px = float(max(2.0, min(ramp_px, lip_top - 0.04 * mw_ - top)))
        info["top_ramp_px"] = round(ramp_px, 1)
        _ew = float(np.linalg.norm(S[33, :2] - S[263, :2])); _nx = float(S[F.NOSE_BASE, 0]); _hi = float(S[F.NOSE_BASE, 1]) - 0.40 * _ew

        def topx(x, _t=float(top), _ew=_ew, _nx=_nx, _hi=_hi):
            u = np.clip((np.abs(np.asarray(x, np.float64) - _nx) - 0.30 * _ew) / (0.15 * _ew), 0.0, 1.0)
            u = u * u * (3 - 2 * u)
            return _t + (_hi - _t) * u
        keep = [k for k in range(468) if S[k, 1] > topx(S[k, 0])]
        info["lower_half"] = True
    kset = set(keep)
    tris = [tr for tr in canonical_triangles() if all(int(v) in kset for v in tr)]
    if len(tris) < 8:
        return None, {"why": "no region"}
    H, W = base.shape[:2]
    # src_alpha (a 3D-head render): the source's 4th channel is the render's OWN alpha (opaque to the head's own outline, dropped chin included);
    # it rides through the same triangle warp as the colour and multiplies the paint's alpha below
    use_a = bool(src_alpha) and src.ndim == 3 and src.shape[2] >= 4
    img = src[..., :4].astype(np.float32) if use_a else src[..., :3].astype(np.float32)
    lay = np.zeros((H, W, img.shape[2]), np.float32)
    cov = np.zeros((H, W), np.float32)
    ram = np.zeros((H, W), np.float32)
    if ramp_px > 0:
        ys = np.arange(img.shape[0], dtype=np.float32)[:, None]
        RS = (np.clip((ys - topx(np.arange(img.shape[1], dtype=np.float64)[None, :])) / ramp_px, 0.0, 1.0).astype(np.float32) if topx is not None
              else np.repeat(np.clip((ys - top) / ramp_px, 0.0, 1.0), img.shape[1], 1))
    else:
        RS = np.ones(img.shape[:2], np.float32)
    culled = 0
    sqm = np.zeros((H, W), np.float32)
    vis = visibility(S) if mode != "patch" else None
    vimg = np.zeros((H, W), np.float32) if vis is not None else None
    if fast:
        lay, cov, sqm, ram, vimg, culled = _layers_fast(img, S, Q, s, tris, RS, vis, lips_full, H, W)
    else:
        for tr in sorted(tris, key=lambda tr_: -float(Q[tr_, 2].mean())):
            a = S[tr, :2].astype(np.float32)
            d = Q[tr, :2].astype(np.float32)
            a_s = (a[1, 0] - a[0, 0]) * (a[2, 1] - a[0, 1]) - (a[2, 0] - a[0, 0]) * (a[1, 1] - a[0, 1])
            a_d = (d[1, 0] - d[0, 0]) * (d[2, 1] - d[0, 1]) - (d[2, 0] - d[0, 0]) * (d[1, 1] - d[0, 1])
            if abs(a_d) < 0.3 or abs(a_s) < 0.3 or (a_s > 0) != (a_d > 0):
                culled += 1
                continue
            # A PIECE SQUEEZED EDGE-ON ON HER FACE IS NOT DRAWN (2026-11-16, the profile frames of the first video): its strip of source pixels averages
            # to a grey smear. Its area on her face against its area in the take (the pose's scale taken out): drawn in full from 0.45, gone below 0.20.
            sq = abs(a_d) / (abs(a_s) * s * s + 1e-9)
            lip_piece = lips_full and sum(int(v) in LIPS for v in tr) >= 2
            sqw = 1.0 if lip_piece else _ss((sq - 0.20) / 0.25)
            if sqw <= 0.0:
                culled += 1
                continue
            x0, y0 = np.floor(d.min(0)).astype(int) - 1
            x1, y1 = np.ceil(d.max(0)).astype(int) + 2
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
            if x1 <= x0 or y1 <= y0:
                continue
            A = cv2.getAffineTransform(a, d - np.float32([x0, y0]))
            patch = cv2.warpAffine(img, A, (x1 - x0, y1 - y0), flags=F.front_kernel(), borderMode=cv2.BORDER_REFLECT)
            m = np.zeros((y1 - y0, x1 - x0), np.uint8)
            cv2.fillConvexPoly(m, np.round((d - np.float32([x0, y0])) * 16).astype(np.int32), 255, cv2.LINE_8, 4)
            rp = cv2.warpAffine(RS, A, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            mb = m > 0
            lay[y0:y1, x0:x1][mb] = patch[mb]
            cov[y0:y1, x0:x1][mb] = 1.0
            sqm[y0:y1, x0:x1][mb] = sqw
            ram[y0:y1, x0:x1][mb] = rp[mb]
            if vimg is not None:
                gy, gx = np.nonzero(mb)
                px, py = gx + x0 + 0.5, gy + y0 + 0.5
                T = np.array([[d[0, 0] - d[2, 0], d[1, 0] - d[2, 0]], [d[0, 1] - d[2, 1], d[1, 1] - d[2, 1]]], np.float64)
                try:
                    l12 = np.linalg.inv(T) @ np.vstack([px - d[2, 0], py - d[2, 1]])
                    vv = np.ones(3) if lip_piece else vis[list(tr)]
                    vimg[gy + y0, gx + x0] = np.clip(l12[0] * vv[0] + l12[1] * vv[1] + (1 - l12[0] - l12[1]) * vv[2], 0, 1)
                except np.linalg.LinAlgError:
                    pass
    mw = s * float(np.linalg.norm(S[F.LIP_L, :2] - S[F.LIP_R, :2]))
    full_base, crop = base, None
    if fast:
        # everything after the layers runs inside the region's own box, padded past the widest blur (the full-frame blurs were 15 of 37 ms)
        ys_, xs_ = np.nonzero(cov)
        if ys_.size:
            pad = int(3.0 * max(2.0, 0.15 * mw * float(feather), 0.35 * mw if shade else 0.0)) + 10
            if profile_reach > 0.0 and use_a:      # the profile reach paints past the region: the box takes it in
                pad += int(np.ceil(float(profile_reach) * float(np.linalg.norm(D[152, :2] - D[2, :2])))) + 8
            bx0, by0 = max(0, int(xs_.min()) - pad), max(0, int(ys_.min()) - pad)
            bx1, by1 = min(W, int(xs_.max()) + pad + 1), min(H, int(ys_.max()) + pad + 1)
            crop = (slice(by0, by1), slice(bx0, bx1))
            cov, ram, sqm, lay = cov[crop], ram[crop], sqm[crop], lay[crop]
            vimg = vimg[crop] if vimg is not None else None
            base = base[crop]
            D = D.copy(); D[:, 0] -= bx0; D[:, 1] -= by0
            Q = Q.copy(); Q[:, 0] -= bx0; Q[:, 1] -= by0
            H, W = by1 - by0, bx1 - bx0
    if mode == "patch":
        k = max(3, int(0.12 * mw) | 1)
        al = cv2.GaussianBlur(cv2.erode(cov, np.ones((k, k), np.uint8)), (2 * k + 1, 2 * k + 1), 0)
    else:
        al = np.minimum(cv2.GaussianBlur(cov, (0, 0), 1.5), cov) * ram       # clipped at the jaw / face outline, no shrink, a ramp at the top
        # AN EDGE INSIDE HER FACE IS A SEAM, NOT THE JAW (measured 2026-11-16 on the office sweep at 29-46 deg: the far cheek's pieces are culled, so
        # the region ended mid-cheek in a hard vertical tone edge). Inside her face outline (her mesh's hull, a few px in) the region's own edge fades
        # over 0.15 mouth widths; at the outline it stays clipped. The mouth is never near that edge, so nothing of it shrinks.
        hull = np.zeros((H, W), np.uint8)
        cv2.fillConvexPoly(hull, cv2.convexHull(np.round(D[:, :2]).astype(np.int32)), 1)
        # THE MASK FOLLOWS THE TILE'S OWN JAW (crissa-78 2026-11-16 after the synced video: forward Aa f124 drew a hard line across the chin).
        # An open class's posed chin lands below her closed one (f124: 929 against 906), so "inside her outline" stopped at HER chin and the
        # fade (built for SEAMS, where far-cheek pieces are culled mid-face) read the tile's own chin edge as a seam and cut the tile there.
        # Now the fade counts everything outside the posed tile's own silhouette as covered, so at the tile's jaw and chin the region stays
        # clipped at the tile's silhouette, over her neck; a real seam inside it fades as before. Kill HOUSE_MOUTH_MESH_OWN_JAW=0 (her outline alone, as before).
        inner = cv2.erode(hull, np.ones((7, 7), np.uint8)).astype(bool)
        sig = max(2.0, 0.15 * mw * float(feather))
        cov_f = cov
        if own_jaw:          # the fade reads only SEAMS: outside the posed tile's own silhouette (its jaw and chin) counts as covered
            sil = np.zeros((H, W), np.uint8)
            cv2.fillConvexPoly(sil, cv2.convexHull(np.round(Q[keep, :2]).astype(np.int32)), 1)
            cov_f = np.maximum(cov, 1.0 - cv2.erode(sil, np.ones((5, 5), np.uint8)).astype(np.float32))
        if topx is not None:
            # (3) the seam fade (sigma 0.15 mouth-widths) read the region's own TOP (the strip where triangles crossing the top line are dropped)
            # as a seam and faded the paint in over ~36 px from under her nose, through her upper lip (measured on a magenta film: today's full
            # paint starts at her LOWER lip). Above the region's top (in source coordinates: an affine fit of the posed dots, inverted; plus the
            # short top fade and 0.06 mouth-widths) counts as covered for the seam fade; real seams lower on the face fade as before.
            _A = np.c_[Q[:468, :2], np.ones(468)]
            _M, *_r = np.linalg.lstsq(_A, S[:468, :2], rcond=None)
            _yy, _xx = np.mgrid[0:H, 0:W].astype(np.float64)
            _sx = _xx * _M[0, 0] + _yy * _M[1, 0] + _M[2, 0]
            _sy = _xx * _M[0, 1] + _yy * _M[1, 1] + _M[2, 1]
            _mws = float(np.linalg.norm(S[F.LIP_L, :2] - S[F.LIP_R, :2]))
            cov_f = np.maximum(cov_f, (_sy < topx(_sx) + float(ramp_px) + 0.06 * _mws).astype(np.float32))
        fade = np.clip(cv2.GaussianBlur(cov_f, (0, 0), sig) * 2.0 - 1.0, 0.0, 1.0)
        al = np.where(inner, al * fade, al).astype(np.float32)
        if vimg is not None:
            al = (al * vimg).astype(np.float32)               # the forward tile fades out where it saw the skin edge-on (the reach and its limit)
        info["inner_fade_px"] = round(sig, 1)
    al = (al * cv2.GaussianBlur(sqm, (0, 0), 2.0)).astype(np.float32)      # squeezed pieces fade, softly
    if lay.shape[2] >= 4:
        al = (al * np.clip(lay[..., 3] / 255.0, 0.0, 1.0)).astype(np.float32)   # the render's own alpha, warped with its colour
        lay = lay[..., :3]
        info["src_alpha"] = True
        if lower_half and mode != "patch":
            # THE HEAD'S OWN CHIN EDGE STAYS HARD OVER HER NECK (crissa-ed 2026-11-21, audit (c): on this path the paint's alpha ramped 1 -> 0
            # over ~8 px ending AT the head's chin, so the visible chin sat ~6 px short of the jaw fit's own target, ON and OFF alike; the live
            # arm keeps its outline hard below the mouth corners and reaches). Below the posed mouth corners, along her nose -> chin axis, the
            # soft outline is hardened where it is (a smoothstep from 0.05 to 0.5): the edge lands on the head's own chin, nothing is grown.
            axh = np.asarray(D[152, :2] - D[1, :2], dtype=np.float64)
            axh = axh / max(1e-6, float(np.linalg.norm(axh)))
            mc = 0.5 * (np.asarray(Q[F.LIP_L, :2], np.float64) + np.asarray(Q[F.LIP_R, :2], np.float64))
            yyh, xxh = np.mgrid[0:al.shape[0], 0:al.shape[1]].astype(np.float32)
            below = ((xxh - float(mc[0])) * float(axh[0]) + (yyh - float(mc[1])) * float(axh[1])) > 0
            hh = np.clip((al - 0.05) / 0.45, 0.0, 1.0)
            al = np.where(below, hh * hh * (3.0 - 2.0 * hh), al).astype(np.float32)
            info["hard_chin_edge"] = True
    if soft_chin_px and soft_chin_px > 0 and mode != "patch":
        # A SOFT BOTTOM EDGE (HOUSE_MOUTH_MESH_SOFT_CHIN_PX; df 11-17: the jaw-clipped bottom edge was a hard seam, -17..-53 gray at the fitted chin):
        # below the posed lower lip, along her nose->chin axis, the paint's own edge fades over soft_chin_px (inside the region, never past it)
        axv = np.asarray(D[152, :2] - D[1, :2], dtype=np.float64)
        axv = axv / max(1e-6, float(np.linalg.norm(axv)))
        yy, xx = np.mgrid[0:al.shape[0], 0:al.shape[1]].astype(np.float32)
        tt = (xx - float(D[1, 0])) * float(axv[0]) + (yy - float(D[1, 1])) * float(axv[1])
        t17 = float(np.dot(np.asarray(Q[17, :2], dtype=np.float64) - np.asarray(D[1, :2], dtype=np.float64), axv))
        k = max(1, int(round(float(soft_chin_px))))
        inner = cv2.GaussianBlur(cv2.erode(cov, np.ones((k, k), np.uint8)), (0, 0), max(1.0, k / 2.0))
        al = np.where(tt > t17, np.minimum(al, inner), al).astype(np.float32)
        info["soft_chin_px"] = float(soft_chin_px)
    if chin_keep and jaw is not None and mode != "patch":
        # chin_side: the painter's held side (1 kept / 0 the tile's, HOUSE_MOUTH_CHIN_HOLD) in place of this frame's own drop weight; None = per frame
        kd = float(chin_side) if chin_side is not None else chin_keep_weight(float(jaw[0]), float(jaw[1]), float(chin_drop[0]), float(chin_drop[1]))
        k = kd * chin_keep_room(D, Q, mw)
        if k > 0.0:
            ck, cinfo = chin_keep_alpha(D, Q, al.shape[:2], mw, chin_fade)
            al = (al * (1.0 - k * (1.0 - ck))).astype(np.float32)
            info["chin_keep"] = dict(cinfo, k=round(k, 3))
    b = base[..., :3].astype(np.float32)
    ratio = None
    if light is not None:
        # THE FILM'S OWN LIGHT, MADE AHEAD (lib/film_light.py; the User 11-19 "go with advance, keep runtime as fallback"): the source is a FLAT tile
        # (its own light divided out at set build) and her light over this box was stored at intake; one multiply, nothing measured here.
        # `light` = {"stored": film_light.light_at(...), "lt0": the tile's lip-zone level}. It replaces the live match and the tone file.
        import film_light as _FL
        if light.get("stored") is None:
            # A LIGHT-FREE TILE ON A CLIP WITH NO STORED LIGHT (no .light.npz yet): its own one level back (it never paints flat grey), then the
            # live match below as the fallback when the library has it on
            lay = np.clip(lay * (np.asarray(light["lt0"], np.float32).reshape(1, 1, 3) / _FL.LEVEL), 0, 255)
            info["film_light"] = "none: own level"
        else:
            _px = (crop[1].start, crop[0].start) if crop is not None else (0, 0)
            ratio = _FL.gain(light["stored"], _px, lay.shape, light["lt0"], Q, D, mw, own_outside=bool(light.get("own_outside", False)),
                             **({"lip_mw": float(light["lip_mw"])} if light.get("lip_mw") is not None else {}))
            lay = np.clip(lay * ratio, 0, 255)
            info["film_light"] = True
            shade, tone = False, None
    if shade:
        f_ = 4
        if SHADE_FAST and min(b.shape[0], b.shape[1]) >= 16 * f_:
            # THE WHOLE MATCH AT A QUARTER SIZE (crissa-fb 2026-11-19, b6/Fable's box timing; the User: "go with advance, keep runtime as
            # fallback"): the gain is a soft light field, so it is measured on the box shrunk 4x and grown back once; the fallback live path
            # then costs a few ms a mouth. Off (HOUSE_MOUTH_MESH_SHADE_FAST=0) = the full-size match.
            hs, ws = max(1, b.shape[0] // f_), max(1, b.shape[1] // f_)
            sm = lambda x: cv2.resize(np.ascontiguousarray(x, dtype=np.float32), (ws, hs), interpolation=cv2.INTER_AREA)   # noqa: E731
            sx, sy = ws / float(b.shape[1]), hs / float(b.shape[0])
            Qs = np.asarray(Q, np.float64).copy(); Qs[:, 0] *= sx; Qs[:, 1] *= sy
            Ds = np.asarray(D, np.float64).copy(); Ds[:, 0] *= sx; Ds[:, 1] *= sy
            rs = _shade_ratio(sm(b), sm(lay), sm(al), Qs, Ds, mw * 0.5 * (sx + sy), info)
            ratio = np.clip(cv2.resize(rs, (b.shape[1], b.shape[0]), interpolation=cv2.INTER_LINEAR), 0.5, 2.0).astype(np.float32)
            info["shade_small"] = f_
        else:
            ratio = _shade_ratio(b, lay, al, Q, D, mw, info)
        lay = np.clip(lay * ratio, 0, 255)
        info["shade"] = True
    tone_g = None
    if tone is not None and ratio is None:
        # THE RENDER'S TONE MATCHED AHEAD (HOUSE_MOUTH_MESH_R3D_TONE): stored gains, spread over the posed dots; the lips gentle, the mouth's inside 1
        G, Gs, gl = tone_field(Q, tone[0], tone[1], lay.shape[:2], mw)
        lay = np.clip(lay * G, 0, 255)
        tone_g = (Gs, gl)
        info["tone"] = True
    out = b * (1.0 - al[..., None]) + lay * al[..., None]
    if profile_reach > 0.0 and use_a and mode != "patch":
        out, info["profile"] = _profile_step(out, b, al, img, RS, S, Q, D, tris, float(s), lips_full, ratio, float(profile_reach), S3=S, D3=D,
                                             **({"tone_g": tone_g} if tone_g is not None else {}))
        _pz = info["profile"].pop("_pz", None)
        if _pz is not None:             # the reach's weights in FRAME px, for a caller that mixes two renders (never in the JSON info)
            info["_pz"] = (_pz[0] + (crop[0].start if crop is not None else 0), _pz[1] + (crop[1].start if crop is not None else 0), _pz[2])
    res = base.copy()
    res[..., :3] = np.clip(out, 0, 255).astype(base.dtype)
    if crop is not None:
        full = full_base.copy()
        full[crop] = res
        res = full
    info.update(tris=len(tris), culled=culled, scale=round(float(s), 4))
    return res, info
