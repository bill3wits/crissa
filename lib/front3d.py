"""ONE FRONT TILE POSED IN 3D (crissa-75 for crissa-38, 2026-11-13; LATERAL tester, dark: HOUSE_MOUTH_FRONT3D=1, scratch benches only).

The User 2026-11-13: "if we could spin one forward face tile like this our lives could be extremely simple"; "take the front shapes and spin them
visually ... pinned on her head cleverly to look good with zero transitions". Plan: share PLAN-20261113-one-front-grid-3d.md; record MOUTH-JAW-PINS 13.

The lesson of tile-bend-20261103: the 3D pose IS the landing. A front tile's source-frame mesh (MediaPipe 478 points, `<clip>.mesh478.json`
beside the film) is similarity-posed onto HER mesh on this frame by the LOWER-FACE points (jaw, chin, cheeks, nose; never the lips - measured
11-13: the nose alone drifts 0.12-0.15 mouth widths past 50 deg, the lower face 0.02-0.07 to 70). Each mouth-region triangle carries its
own pixels by an affine, back-facing triangles are culled, the rest drawn far to near, the painted region feathered. No pins, no tone."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

LOWER = [1, 4, 5, 195, 152, 148, 377, 176, 400, 234, 454, 93, 323, 132, 361, 58, 288, 172, 397, 136, 365, 150, 379]
LIP_L, LIP_R, LIP_UP, LIP_LO, NOSE_BASE, CHIN = 61, 291, 13, 14, 2, 152
NOSE_TIP = 1
# NOS (the User 2026-11-13: "nailed it with the nostril"; "it really is just picking what Must align then adjusting the pixels for the angle
# offsets"): on a turned face the fit is her NEAR nostril (ala + nostril points), the nose base and her NEAR jaw angle - rigid, non-speaking
# points; the lips and chin carry no weight. Side by the frame's own mesh: the near ala is the one farther across from the nose tip.
NOS_LEFT = [129, 98, 64, 2, 172, 136, 58, 132]
NOS_RIGHT = [358, 327, 294, 2, 397, 365, 288, 361]
UPPER = [33, 133, 362, 263, 168, 6, 197, 195, 5, 4, 1, 70, 63, 105, 300, 293, 334, 46, 276]   # the eye corners, nose bridge and brows: rigid, no lips, no jaw
CHEEK_L, CHEEK_R = 234, 454   # the cheekbone points of the 478 mesh (image-left / image-right)
CHEEK_TURN_GUARD = 0.12      # the cheek span may differ this much from the upper-face fit before the frame counts as turned (then nosroll's size stays)
_CACHE: dict = {}


def nos_anchors(D: np.ndarray) -> list:
    """the NOS fit indices for this frame's near side (her mesh D)"""
    return NOS_LEFT if abs(D[129, 0] - D[NOSE_TIP, 0]) >= abs(D[358, 0] - D[NOSE_TIP, 0]) else NOS_RIGHT


def mesh_frames(pose_dir, stem: str) -> list:
    """[pts (478x3, film px) | None] per frame from `<stem>.mesh478.json` ({"frames": [{"i", "pts"}...]}); [] when absent. Cached on mtime."""
    p = Path(pose_dir) / (stem + ".mesh478.json")
    try:
        mt = p.stat().st_mtime_ns
    except OSError:
        return []
    got = _CACHE.get(str(p))
    if got and got[0] == mt:
        return got[1]
    d = json.loads(p.read_text())
    out: list = []
    for x in d.get("frames") or []:
        i = int(x.get("i", len(out)))
        while len(out) < i:
            out.append(None)
        out.append(np.asarray(x["pts"], dtype=np.float64) if x.get("pts") else None)
    _CACHE[str(p)] = (mt, out)
    return out


def umeyama(A: np.ndarray, B: np.ndarray):
    ma, mb = A.mean(0), B.mean(0)
    a, b = A - ma, B - mb
    U, S, Vt = np.linalg.svd(b.T @ a)
    D = np.eye(3)
    D[2, 2] = np.sign(np.linalg.det(U @ Vt))
    R = U @ D @ Vt
    s = float((S * np.diag(D)).sum() / max(1e-9, (a ** 2).sum()))
    return s, R, mb - s * R @ ma


def mouth_region(P: np.ndarray, width: float = 0.62) -> list:
    """the source vertices of the mouth region: nose base to just below the chin, within `width` mouth widths of the lip centre"""
    c = (P[LIP_UP] + P[LIP_LO]) / 2.0
    mw = float(np.linalg.norm(P[LIP_L, :2] - P[LIP_R, :2]))
    top, bot = P[NOSE_BASE, 1] - 0.05 * mw, P[CHIN, 1] + 0.15 * mw
    return [k for k in range(len(P)) if abs(P[k, 0] - c[0]) < width * mw and top < P[k, 1] < bot]


def _triangles(pts2: np.ndarray) -> list:
    """Delaunay triangles (index triples) of 2D points, by cv2.Subdiv2D (no scipy in the painter's env)."""
    x0, y0 = pts2.min(0) - 2.0
    x1, y1 = pts2.max(0) + 2.0
    sub = cv2.Subdiv2D((int(x0), int(y0), int(x1 - x0) + 2, int(y1 - y0) + 2))
    look = {}
    for k, (x, y) in enumerate(pts2):
        sub.insert((float(x), float(y)))
        look[(float(np.float32(x)), float(np.float32(y)))] = k
    tris = []
    for t in sub.getTriangleList():
        ids = []
        for j in range(3):
            key = (float(np.float32(t[2 * j])), float(np.float32(t[2 * j + 1])))
            if key not in look:
                break
            ids.append(look[key])
        if len(ids) == 3:
            tris.append(ids)
    return tris


def tile_fade(th: int, tw: int, ramp: float) -> np.ndarray:
    """THE TILE'S OWN EDGE, FADED IN ITS OWN SPACE (crissa-75 for 38, 2026-11-14; the User's eye via 38: a vertical tone step at the side of the
    posed mouth, and on Mobile's turned frames a pale box on the cheek): the mouth region is cut by the tile picture's rectangle wherever the region
    runs past it, and a straight cut with a different take's skin tone shows through a 0.12-mouth-width feather. A smoothstep from 0 at the tile's
    border to 1 at `ramp` px inside it, warped with the pixels, so the posed tile fades out BEFORE its own edge (the square alpha's edge_s, in tile px)."""
    if ramp <= 0.5:
        return np.ones((th, tw), np.float32)
    yy, xx = np.mgrid[0:th, 0:tw].astype(np.float32)
    d = np.minimum(np.minimum(xx, tw - 1 - xx), np.minimum(yy, th - 1 - yy))
    u = np.clip(d / float(ramp), 0.0, 1.0)
    return (u * u * (3.0 - 2.0 * u)).astype(np.float32)


def front_kernel():
    """HOUSE_MOUTH_FRONT_KERNEL (crissa-opus 2026-11-16, his "teeth are not as sharp" on the FORWARD videos; crissa-78's item 5): the kernel of the
    front landings' ONE resample of the tile picture - linear (today, the default) | cubic | lanczos. Measured offline on Crissa Mobile's forward tiles at
    the painter's own scale (0.98-1.05): one linear warp keeps 55-65 % of the tile's fine detail (Laplacian var EE 56->37, AH 61->33), one cubic ~90 %
    (53, 49); JPEG q86 costs ~0. The masks and fades keep linear."""
    import os
    return {"cubic": cv2.INTER_CUBIC, "lanczos": cv2.INTER_LANCZOS4}.get(os.environ.get("HOUSE_MOUTH_FRONT_KERNEL", "linear").strip().lower(), cv2.INTER_LINEAR)


def render(tile: np.ndarray, S_tile: np.ndarray, base: np.ndarray, D: np.ndarray, width: float = 0.62, anchors=None, edge: float = 0.0):
    """The tile (its own pixels, S_tile = its source mesh in TILE px, z kept) posed onto her mesh D (paint px) and painted over `base`.
    anchors: the mesh indices the pose is fitted on (None = LOWER, the lower face; "nos" = nos_anchors(D); or a list).
    edge: the library's edge_s (a fraction of the head's size, here measured in the TILE: forehead 10 to chin 152 of S_tile); > 0 fades the tile
    out before its own border (tile_fade), capped at a quarter of the tile's short side. 0 = as before.
    Returns (frame, info) or (None, info) when the pose cannot be built."""
    info: dict = {}
    idx = LOWER if anchors is None else (nos_anchors(D) if anchors == "nos" else list(anchors))
    info["anchors"] = "nos" if anchors == "nos" else ("lower" if anchors is None else "list")
    try:
        s, R, t = umeyama(S_tile[idx], D[idx])
    except (np.linalg.LinAlgError, ValueError):
        return None, {"why": "no pose"}
    Q = (s * (R @ S_tile.T)).T + t
    keep = mouth_region(S_tile, width)
    th, tw = tile.shape[:2]
    keep = [k for k in keep if 1.0 <= S_tile[k, 0] < tw - 1.0 and 1.0 <= S_tile[k, 1] < th - 1.0]   # only what the tile's own picture holds
    if len(keep) < 8:
        return None, {"why": "no mouth region"}
    tris = _triangles(S_tile[keep, :2])
    img = tile[..., :3] if tile.ndim == 3 and tile.shape[2] == 4 else tile
    H, W = base.shape[:2]
    paint = np.zeros((H, W, 3), np.float32)
    acc = np.zeros((H, W), np.float32)
    fade = None
    if edge and edge > 0.0:
        face_h = float(np.linalg.norm(S_tile[10, :2] - S_tile[CHIN, :2]))
        ramp = min(float(edge) * face_h, 0.25 * min(th, tw))
        fade = tile_fade(th, tw, ramp)
        info["edge_ramp_px"] = round(ramp, 1)
    tal = np.zeros((H, W), np.float32) if fade is not None else None
    order = sorted(range(len(tris)), key=lambda j: -float(np.mean(Q[[keep[v] for v in tris[j]], 2])))
    culled = 0
    for j in order:
        ids = [keep[v] for v in tris[j]]
        a2 = S_tile[ids, :2].astype(np.float32)
        b2 = Q[ids, :2].astype(np.float32)
        ws = float((a2[1, 0] - a2[0, 0]) * (a2[2, 1] - a2[0, 1]) - (a2[1, 1] - a2[0, 1]) * (a2[2, 0] - a2[0, 0]))
        wd = float((b2[1, 0] - b2[0, 0]) * (b2[2, 1] - b2[0, 1]) - (b2[1, 1] - b2[0, 1]) * (b2[2, 0] - b2[0, 0]))
        if ws * wd <= 0.0 or abs(wd) < 0.5:
            culled += 1
            continue
        x, y, w, h = cv2.boundingRect(b2)
        if w <= 0 or h <= 0:
            continue
        M = cv2.getAffineTransform(a2, b2 - np.float32([x, y]))
        patch = cv2.warpAffine(img, M, (w, h), flags=front_kernel(), borderMode=cv2.BORDER_REFLECT).astype(np.float32)
        m = np.zeros((h, w), np.uint8)
        cv2.fillConvexPoly(m, np.int32(np.round(b2 - np.float32([x, y]))), 1)
        ya, yb, xa, xb = max(0, y), min(H, y + h), max(0, x), min(W, x + w)
        if yb <= ya or xb <= xa:
            continue
        mm = m[ya - y:yb - y, xa - x:xb - x].astype(bool)
        paint[ya:yb, xa:xb][mm] = patch[ya - y:yb - y, xa - x:xb - x][mm]
        acc[ya:yb, xa:xb][mm] = 1.0
        if tal is not None:
            fp = cv2.warpAffine(fade, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
            tal[ya:yb, xa:xb][mm] = fp[ya - y:yb - y, xa - x:xb - x][mm]
    mw = s * float(np.linalg.norm(S_tile[LIP_L, :2] - S_tile[LIP_R, :2]))
    k = max(3, int(0.12 * mw) | 1)
    a = cv2.GaussianBlur(cv2.erode(acc, np.ones((k, k), np.uint8)), (2 * k + 1, 2 * k + 1), 0)[..., None]
    if tal is not None:
        a = a * tal[..., None]
    out = base[..., :3].astype(np.float32) * (1.0 - a) + paint * a
    info.update(culled=culled, tris=len(tris), scale=round(s, 4))
    res = base.copy()
    res[..., :3] = np.clip(out, 0, 255).astype(base.dtype)
    return res, info


def fit_affine(S_tile: np.ndarray, D: np.ndarray, anchors=None):
    """THE FITTED POSE AS TODAY'S LANDING TRANSFORM (HOUSE_MOUTH_FRONT3D_PASTE; the User 2026-11-15 on the desk video: "MF paste is better ... small ellipse dances too much ...
    Masks are best to the cheek"): the 3D fit (s, R, t on the anchors) reduced to ONE 2D similarity, tile px -> paint px: rotation, uniform scale, shift
    (cv2.estimateAffinePartial2D on the anchors' tile points against their posed positions). A free affine on the few 'nos' anchors can shear (measured on the smile loop:
    the mouth skewed); a similarity cannot. None when no pose can be built."""
    if anchors == "cheekroll":
        # SCALE FROM THE CHEEKBONES (the User 2026-11-15, "how about pin width to cheekbones"): ROLL from the upper face and POSITION at the near nostril as nosroll has them; the SIZE is the cheekbone-to-
        # cheekbone span, her frame's against the tile source's (a wide rigid baseline a nod does not shorten). A turn DOES shorten a horizontal span (measured: 0.57 of true at yaw 47), so a span that
        # disagrees with the upper-face fit by more than CHEEK_TURN_GUARD keeps the nosroll size (front frames only, as the paste is).
        A0 = fit_affine(S_tile, D, anchors="nosroll")
        if A0 is None:
            return None
        try:
            wf = float(np.linalg.norm(D[CHEEK_R, :2] - D[CHEEK_L, :2]))
            wt = float(np.linalg.norm(S_tile[CHEEK_R, :2] - S_tile[CHEEK_L, :2]))
            k_up = float(np.hypot(A0[0, 0], A0[1, 0]))
            k = wf / max(1e-6, wt)
        except (IndexError, ValueError):
            return A0
        if wt < 1e-6 or abs(k / max(1e-6, k_up) - 1.0) > CHEEK_TURN_GUARD:
            return A0
        near = nos_anchors(D)[0]
        p = np.array([S_tile[near, 0], S_tile[near, 1], 1.0])
        landed = A0 @ p
        out = A0.copy()
        out[:, :2] *= (k / k_up)
        out[:, 2] = landed - out[:, :2] @ p[:2]
        return out
    if anchors == "nosroll":
        # ROLL AND SCALE FROM THE WHOLE UPPER FACE, POSITION FROM THE NEAR NOSTRIL (crissa-20 2026-11-15, the User on the dev pair: "tilted ... too low on our right side of her mouth";
        # "detaches a bunch on the flourish"): the nostril set is a few points on one side, so its roll follows the tile source's yaw (a loud tile's source read -6 deg and 10 px to the right of
        # the upper-face fit) and jumps frame to frame on flourishes (up to 24 deg; the upper-face fit stays under 2 deg). The nostril law stands for WHERE: the tile's near ala lands on her near ala.
        A_up = fit_affine(S_tile, D, anchors=UPPER)
        A_nos = fit_affine(S_tile, D, anchors="nos")
        if A_up is None or A_nos is None:
            return A_nos if A_up is None else None
        near = nos_anchors(D)[0]
        p = np.array([S_tile[near, 0], S_tile[near, 1], 1.0])
        out = A_up.copy()
        out[:, 2] += (A_nos @ p) - (A_up @ p)
        return out
    idx = LOWER if anchors is None else (nos_anchors(D) if anchors == "nos" else list(anchors))
    try:
        s, R, t = umeyama(S_tile[idx], D[idx])
    except (np.linalg.LinAlgError, ValueError):
        return None
    Q = (s * (R @ S_tile.T)).T + t
    A, _ = cv2.estimateAffinePartial2D(S_tile[idx, :2].astype(np.float32), Q[idx, :2].astype(np.float32), method=cv2.LMEDS)
    return None if A is None else np.asarray(A, dtype=np.float64)


def shear_of(A) -> float:
    """singular-value ratio of the 2x2 (1.0 = a similarity, no shear)"""
    sv = np.linalg.svd(np.asarray(A, dtype=np.float64)[:2, :2], compute_uv=False)
    return float(sv[0] / max(1e-9, sv[1]))
