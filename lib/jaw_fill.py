"""THE JAW FILL (crissa-opus 2026-11-16, for the User 08:15 / 08:3x on Crissa Mobile's up tilts: "Can you see the strip you keep missing on
the up tilts?"; "We must be able to keep jaw corners pinned and chin pinned should give dimensions for stretched tile"; "The tile needs to stay
pinned and expand at the lower end to fill jaw as it appears behind it"; "That strip is visible and her mouth looks deformed").

On an up tilt her filmed nose-to-chin is longer than the tile take's (crissa-phone-listen f163 at +9.9: 171 px against 151 on the level f60), so
the tile's own chin pad sits high and her longer chin shows below it as a band. Today's chin pin stretches the WHOLE tile along nose->chin (the
lips with it) and is clamped at 1.2; the cheeks warp follows her cheekbones and nose only, never her jaw.

This module keeps the landing's lips and nose exactly where they are and moves only the lower face: the tile's jaw line (MediaPipe face-oval
points from one jaw corner through the chin to the other, read from the take's own `<clip>.mesh478.json`) goes onto HER jaw line on this frame
(the film's mesh, raw per frame, never smoothed: "photons do not smooth"). An open class keeps its own jaw drop: the chin end of the line aims
at her chin plus the tile's drop below its take's closed-lip frames (and minus hers, so a film that parts its lips is not counted twice);
the corners (near the jaw hinge) are pinned as they are; the chin never stops above her own (a closed tile on an open film fills to it). The warp is a thin-plate spline through those points with the lips, nose and upper
cheeks held, applied to the landing's remap maps, so every later step (chin cut, jaw cut, cover, alpha) works as before.
Pure functions; the painter's hook is house-conductor `_jaw_fill` (switch HOUSE_MOUTH_JAW_FILL, the library's turn-fill.env; dark).
"""
from __future__ import annotations

import os

import cv2
import numpy as np

# her jaw line, one jaw corner -> chin -> the other (MediaPipe face oval); the chin is the middle point
JAW = (172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397)
CHIN = 152
ARC_HALF = 2          # the chin arc either side of the chin point that drops whole under HOUSE_MOUTH_JAW_WEIGHT=arc: 176 148 | 152 | 377 400
# held: the whole outer and inner lip loop, the nose, the upper cheeks and the oval above the jaw corners - the mouth must not deform
LIPS = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146,
        78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)
NOSE = (1, 2, 98, 327)          # nose tip, nose base, the two nostril wings: the top's pin (the User 09:50 "lost pin on up-tilt. double nose")
CHEEKS = (205, 425, 50, 280)    # beside the mouth: the bend's residual across her axis
HELD = LIPS + NOSE + CHEEKS + (132, 361, 93, 323)
EYES = (33, 263)        # the ruler for a take's own jaw drop (outer eye corners: rigid, never move with the jaw)


def pitch_weight(dp: float, lo: float = 1.5, hi: float = 6.0) -> float:
    """the tilt pin's strength from the tile-vs-frame pitch difference (deg): 0 within lo (the error stays under 2 px there, measured on
    listen 11-16), 1 from hi, linear between (crissa-78 / the User 2026-11-16)"""
    return float(min(1.0, max(0.0, (abs(float(dp)) - lo) / max(1e-6, hi - lo))))


def jaw_weight(k: int) -> float:
    """1 at the chin, 0 at the two jaw corners: how much of a class's jaw drop a jaw-line point carries.

    THE CHIN IS ROUND (the User 2026-11-17 on look-up-think: "her chin looks a bit pointed. Is that how her tile shape looks?"; df's forward A/B: a V chin
    tip on every 3D row; crissa-opus measured it): the tent (straight to the corners) drops the chin point alone and its neighbours less, so
    the added drop has a kink AT the chin = a V (angle at the chin between 176 and 400: look-up-think-1 f142 Aa 124 deg after the fit vs 150 posed,
    her film 169). HOUSE_MOUTH_JAW_WEIGHT=cos: a cosine bell, flat at the chin and at the corners, so the chin arc drops together as an opening
    jaw does (f142 134; forward-1 f162 131 -> 134, film 146) - better, still sharp on a big drop. HOUSE_MOUTH_JAW_WEIGHT=arc (RECOMMENDED): the whole
    chin arc (176 148 152 377 400) takes the full drop, a cosine to the corners: the targets are HER jaw points, so her own chin shape moves down
    whole and its angle is hers exactly (f142 169 = film 169; f162 146 = 146; f7 150 = 150), the way her own chin keeps its angle when her jaw opens
    (forward-1: 149 closed, 146 open). Default `tent` = byte for byte as before. Read per call (the library's env)."""
    m = (len(JAW) - 1) / 2.0
    x = abs(k - m) / m
    mode = os.environ.get("HOUSE_MOUTH_JAW_WEIGHT", "tent").strip().lower()
    if mode in ("arc", "round"):
        x = max(0.0, (abs(k - m) - ARC_HALF) / (m - ARC_HALF))
        return float(0.5 * (1.0 + np.cos(np.pi * x)))
    if mode in ("cos", "cosine"):
        return float(0.5 * (1.0 + np.cos(np.pi * x)))
    return float(1.0 - x)


def nose_chin(P) -> float:
    """|nose tip -> chin| over the outer-eye distance (a jaw opening reads larger)"""
    P = np.asarray(P, float)
    e = float(np.linalg.norm(P[EYES[0], :2] - P[EYES[1], :2]))
    return float(np.linalg.norm(P[CHIN, :2] - P[1, :2])) / max(1.0, e)


def lips_closed(P, floor: float = 0.012) -> bool:
    P = np.asarray(P, float)
    e = float(np.linalg.norm(P[EYES[0], :2] - P[EYES[1], :2]))
    return float(np.linalg.norm(P[13, :2] - P[14, :2])) / max(1.0, e) < floor


def closed_ruler(frames) -> float | None:
    """the take's nose->chin (eye ruler) on its closed-lip frames, median; None with fewer than 3 such frames"""
    v = [nose_chin(P) for P in frames if P is not None and lips_closed(P)]
    return float(np.median(v)) if len(v) >= 3 else None


def drop_frac(P, closed: float | None) -> float:
    """how far this frame's chin has dropped below its closed chin, as a fraction of the closed nose->chin: read by the INNER LIP GAP
    (13-14), which a head tilt does not lengthen (listen f163 at +9.9: nose->chin 16 % long in the picture with the lips barely apart);
    0 when unknown"""
    if closed is None or closed <= 0:
        return 0.0
    P = np.asarray(P, float)
    e = float(np.linalg.norm(P[EYES[0], :2] - P[EYES[1], :2]))
    return max(0.0, float(np.linalg.norm(P[13, :2] - P[14, :2])) / max(1.0, e) / closed)


def targets(her_jaw, her_nose, her_chin, d_tile: float, d_her: float) -> np.ndarray:
    """where the tile's jaw-line points must land: her points, the chin end moved down her nose->chin by what the class's drop exceeds hers.
    Never above her own chin (the User 08:3x: "expand at the lower end to fill jaw as it appears behind it"): a closed tile on a frame where
    her filmed jaw is open fills down to her chin, or her chin shows below it as the strip"""
    her_jaw = np.asarray(her_jaw, float)
    a = np.asarray(her_chin, float) - np.asarray(her_nose, float)
    L = float(np.linalg.norm(a))
    a = a / max(1e-6, L)
    dd = max(0.0, float(d_tile) - float(d_her)) * L
    return np.array([her_jaw[k] + jaw_weight(k) * dd * a for k in range(len(her_jaw))])


def _U(r2):
    with np.errstate(divide="ignore", invalid="ignore"):
        u = 0.5 * r2 * np.log(r2)
    return np.where(r2 > 0, u, 0.0)


def tps_fit(P, Q, reg: float = 1e-3):
    """thin-plate spline f with f(P_i) = Q_i (2-D); returns (P, W, A)"""
    P = np.asarray(P, float); Q = np.asarray(Q, float)
    n = len(P)
    K = _U(((P[:, None, :] - P[None, :, :]) ** 2).sum(-1)) + reg * np.eye(n)
    Pm = np.hstack([np.ones((n, 1)), P])
    L = np.zeros((n + 3, n + 3)); L[:n, :n] = K; L[:n, n:] = Pm; L[n:, :n] = Pm.T
    Y = np.zeros((n + 3, 2)); Y[:n] = Q
    sol = np.linalg.solve(L, Y)
    return P, sol[:n], sol[n:]


def tps_eval(model, X):
    P, W, A = model
    X = np.asarray(X, float)
    U = _U(((X[:, None, :] - P[None, :, :]) ** 2).sum(-1))
    return A[0] + X @ A[1:] + U @ W


def field(src_pts, dst_pts, box, step: int = 8):
    """the dest -> dest field that moves the landed points src_pts to dst_pts (held points: src == dst): for every dest pixel in `box`
    (x0, y0, x1, y1), where it must read the landed picture. (x0, y0, sx, sy) float32, or None for an empty box."""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    model = tps_fit(dst_pts, src_pts)
    gx = np.arange(x0, x1 + step, step, dtype=np.float64); gy = np.arange(y0, y1 + step, step, dtype=np.float64)
    GX, GY = np.meshgrid(gx, gy)
    S = tps_eval(model, np.stack([GX.ravel(), GY.ravel()], 1))
    # every dest pixel reads the coarse field at its own grid coordinate (node j sits at x0 + j*step), bilinear
    cx, cy = np.meshgrid(np.arange(x1 - x0, dtype=np.float32) / step, np.arange(y1 - y0, dtype=np.float32) / step)
    sx = cv2.remap(S[:, 0].reshape(GX.shape).astype(np.float32), cx, cy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    sy = cv2.remap(S[:, 1].reshape(GX.shape).astype(np.float32), cx, cy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return x0, y0, sx, sy


def apply(img, fld, ox: int = 0, oy: int = 0, interp=cv2.INTER_LINEAR):
    """a dest picture (or a box of one whose top-left is paint px (ox, oy)) re-read through the field; outside the field unchanged"""
    if fld is None or img is None:
        return img
    x0, y0, sx, sy = fld
    h, w = img.shape[:2]
    ax0, ay0 = max(x0, ox), max(y0, oy)
    ax1, ay1 = min(x0 + sx.shape[1], ox + w), min(y0 + sx.shape[0], oy + h)
    if ax1 <= ax0 or ay1 <= ay0:
        return img
    mxs = np.ascontiguousarray(sx[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0] - ox)
    mys = np.ascontiguousarray(sy[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0] - oy)
    out = img.copy()
    out[ay0 - oy:ay1 - oy, ax0 - ox:ax1 - ox] = cv2.remap(img, mxs, mys, interp, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return out


def apply_affine(src_img, A, fld, out, ox: int = 0, oy: int = 0, interp=cv2.INTER_LINEAR):
    """ONE RESAMPLE: inside the field, `out` (a paint picture, or a box of one at (ox, oy)) is read straight from the TILE through the
    landing A (2x3, tile px -> paint px) composed with the field, so the tile is interpolated once, as today (no second softening)"""
    if fld is None or out is None:
        return out
    x0, y0, sx, sy = fld
    h, w = out.shape[:2]
    ax0, ay0 = max(x0, ox), max(y0, oy)
    ax1, ay1 = min(x0 + sx.shape[1], ox + w), min(y0 + sx.shape[0], oy + h)
    if ax1 <= ax0 or ay1 <= ay0:
        return out
    Ai = cv2.invertAffineTransform(np.asarray(A, np.float64))
    px = sx[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0].astype(np.float64)
    py = sy[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0].astype(np.float64)
    tx = (Ai[0, 0] * px + Ai[0, 1] * py + Ai[0, 2]).astype(np.float32)
    ty = (Ai[1, 0] * px + Ai[1, 1] * py + Ai[1, 2]).astype(np.float32)
    res = out.copy()
    res[ay0 - oy:ay1 - oy, ax0 - ox:ax1 - ox] = cv2.remap(src_img, tx, ty, interp, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return res


def warp_maps(maps, src_pts, dst_pts, box, step: int = 4, fld=None):
    """the landing's dest-sized remap pair with the dest moved by field() (or the given field); the -1 sentinel never blended in"""
    mx, my = maps[0], maps[1]
    H, W = mx.shape[:2]
    if fld is None:
        fld = field(src_pts, dst_pts, (max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3])), step)
    if fld is None:
        return maps
    valid = ((mx != -1.0) | (my != -1.0)).astype(np.float32)
    rx = apply(mx, fld); ry = apply(my, fld); rv = apply(valid, fld)
    x0, y0, sx, _sy = fld
    sl = (slice(y0, y0 + sx.shape[0]), slice(x0, x0 + sx.shape[1]))
    bad = rv[sl] < 0.999
    rx[sl][bad] = -1.0; ry[sl][bad] = -1.0
    return (rx, ry) + tuple(maps[2:])
