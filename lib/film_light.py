"""THE FILM'S OWN LIGHT, MADE AHEAD (crissa-fb 2026-11-19; the User: "or even the shadow under the tile? could we bring that up passively", then
ruled via crissa-b6: "go with advance, keep runtime as fallback"). One shared module for every arm that pastes a mouth on her film (the 3-D
head tiles in lib/mesh_arm.py, crissa-27's one-picture mouth in lib/mouth_puppet.py):

  INTAKE, once per clip:   film_light(frame, dots)  -> her skin's soft light around the mouth, per colour channel, her lips (and an open mouth)
                           filled from the skin around them; it does not depend on what is pasted. build_clip() stores every frame in
                           <lib>/clip-<key>.light.npz.
  SET BUILD, once a source: delight(src_bgra, dots) -> (flat, lt0): any source picture (a head tile or a plain still) with its own soft light divided
                           out, kept at level 128; inside its lip zone it is divided by ONE number per channel (lt0, its skin's median light), so
                           its lips, teeth and mouth keep their own shading.
  PLAY, one multiply:      gain(...) -> the stored light over the paint box, with lt0 inside the union of her lip zone and the posed source's
                           and outside the posed source's face (there the source's own pixels come back exactly);
                           painted = warped flat / 128 x gain.

The light is never measured while she plays. A clip with no .light.npz falls back to the live shading match (mesh_arm, HOUSE_MOUTH_MESH_SHADE).
Switch: HOUSE_MOUTH_FILM_LIGHT (dark, default 0)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import cv2
import numpy as np

VERSION = "film-light/1"
SWITCH = "HOUSE_MOUTH_FILM_LIGHT"
LEVEL = 128.0           # a flat source's skin level
# the soft light's blur, in mouth widths (the live match's). A BUILD-time value (crissa-ed 2026-11-21): HOUSE_FILM_LIGHT_SIG_MW, default 0.35
# = byte for byte. A 3-D head set's de-light and her stored light MUST use the same value; both record it (the light file's meta sig_mw, the set
# index's film_light.sig_mw) and the painter with HOUSE_MOUTH_MESH_LOWER_HALF refuses a pair that differ. 0.08 removed the pale cheek patch a
# side-lit head kept after 0.35 (the "flat" heads held +-20 grey; paint minus her film +19..+31 -> +1..+5 on her bright cheek).
SIG_MW = float(os.environ.get("HOUSE_FILM_LIGHT_SIG_MW", "0.35") or 0.35)
LIPZONE_MW = 0.24       # the lip zone's growth, in mouth widths (the live match's)
LIP_MW_TIGHT = 0.06     # a set delighted with --lip-mw: only the lips keep the source's own shading (2026-11-20, see delight)
SCALE = 8               # the stored map is 1/SCALE of the face box
LIP_RING = (61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146)
_TRI: list = []
_CACHE: dict = {}


def enabled() -> bool:
    return os.environ.get(SWITCH, "0").strip().lower() in ("1", "true", "on", "yes")


def _triangles() -> np.ndarray:
    if not _TRI:
        import mesh_arm as _MA
        _TRI.append(_MA.canonical_triangles())
    return _TRI[0]


def mouth_width(P) -> float:
    P = np.asarray(P, np.float64)
    return float(np.linalg.norm(P[291, :2] - P[61, :2]))


def lip_zone(shape, *dot_sets, mw: float, grow_mw=None) -> np.ndarray:
    """uint8 0/1: the convex hull of each dot set's outer lip ring (an open mouth included), grown by LIPZONE_MW mouth widths (or grow_mw)"""
    z = np.zeros(shape[:2], np.uint8)
    for P in dot_sets:
        cv2.fillConvexPoly(z, cv2.convexHull(np.round(np.asarray(P, np.float64)[list(LIP_RING), :2]).astype(np.int32)), 1)
    k = max(3, int((LIPZONE_MW if grow_mw is None else float(grow_mw)) * mw) | 1)
    return cv2.dilate(z, np.ones((k, k), np.uint8))


def skin_mask(P, shape, mw: float, alpha=None, lip_mw=None) -> np.ndarray:
    """float 0/1: inside the posed dot mesh (2 px in), outside the lip zone, and (for a source with an alpha) where it is opaque"""
    m = np.zeros(shape[:2], np.uint8)
    P = np.asarray(P, np.float64)
    for tr in _triangles():
        cv2.fillConvexPoly(m, np.round(P[tr, :2]).astype(np.int32), 1)
    m = cv2.erode(m, np.ones((5, 5), np.uint8))
    m = m * (1 - lip_zone(shape, P, mw=mw, grow_mw=lip_mw))
    if alpha is not None:
        m = m * (np.asarray(alpha) > 230)
    return m.astype(np.float32)


def soft_light(img, w, mw: float) -> np.ndarray:
    """per-channel soft light of the skin under w (float32 H x W x 3), filled where w is 0: a near blur, then a 3x wider one where the near one
    has no skin under it. Worked at a quarter size (a soft field), grown back."""
    f = 4 if min(img.shape[0], img.shape[1]) >= 64 else 1
    h, wd = max(1, img.shape[0] // f), max(1, img.shape[1] // f)
    im = cv2.resize(np.ascontiguousarray(img[..., :3], dtype=np.float32), (wd, h), interpolation=cv2.INTER_AREA)
    ws = cv2.resize(np.ascontiguousarray(w, dtype=np.float32), (wd, h), interpolation=cv2.INTER_AREA)
    sig = max(1.0, SIG_MW * mw / f)
    d1 = cv2.GaussianBlur(ws, (0, 0), sig)[..., None] + 1e-4
    n1 = cv2.GaussianBlur(im * ws[..., None], (0, 0), sig) / d1
    d3 = cv2.GaussianBlur(ws, (0, 0), 3 * sig)[..., None] + 1e-4
    n3 = cv2.GaussianBlur(im * ws[..., None], (0, 0), 3 * sig) / d3
    t = np.clip((d1 - 0.05) / 0.25, 0.0, 1.0)
    out = n1 * t + n3 * (1.0 - t)
    if (d3 < 2e-3).all():
        out[:] = np.median(img[..., :3].reshape(-1, 3), axis=0)
    return cv2.resize(out, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR).astype(np.float32)


def face_weight(P, shape, mw: float) -> np.ndarray:
    """float 0..1 (H x W x 1): inside the posed dot mesh, softened over ~0.1 mouth widths. Outside it a source keeps its own pixels (crissa-27
    11-19: a still's neck ring and backdrop past her face were multiplied by her skin light and drew an orange smear past the jaw)."""
    m = np.zeros(shape[:2], np.uint8)
    P = np.asarray(P, np.float64)
    for tr in _triangles():
        cv2.fillConvexPoly(m, np.round(P[tr, :2]).astype(np.int32), 1)
    return cv2.GaussianBlur(m.astype(np.float32), (0, 0), max(1.0, 0.1 * mw))[..., None]


def face_box(D, shape, mw: float) -> tuple:
    """(x0, y0, x1, y1): the lower face from the nose to below the chin, padded by 0.8 mouth widths, inside the frame"""
    D = np.asarray(D, np.float64)
    pad = 0.8 * mw
    x0, y0 = D[:, 0].min() - pad, D[1, 1] - pad
    x1, y1 = D[:, 0].max() + pad, D[152, 1] + pad
    H, W = shape[:2]
    return (int(max(0, np.floor(x0))), int(max(0, np.floor(y0))), int(min(W, np.ceil(x1))), int(min(H, np.ceil(y1))))


def film_light(frame, D) -> tuple:
    """(box, light at 1/SCALE float32 h x w x 3, mouth width): her skin's soft light over her lower-face box on this frame"""
    D = np.asarray(D, np.float64)[:468]
    mw = mouth_width(D)
    x0, y0, x1, y1 = face_box(D, frame.shape, mw)
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    crop = frame[y0:y1, x0:x1, :3]
    Dc = D.copy()
    Dc[:, 0] -= x0
    Dc[:, 1] -= y0
    L = soft_light(crop, skin_mask(Dc, crop.shape, mw), mw)
    hs, ws = max(2, (y1 - y0) // SCALE), max(2, (x1 - x0) // SCALE)
    return (x0, y0, x1, y1), cv2.resize(L, (ws, hs), interpolation=cv2.INTER_AREA), mw


def delight(src, S, own_outside: bool = True, lip_mw=None) -> tuple:
    """(flat uint8 same channels as src, lt0 float32[3]): the source's own soft light divided out (skin at LEVEL); its lip zone divided by its
    skin's one median light, so the lips and the mouth keep their own shading. Works on a head tile (BGRA) and on a plain still (BGR).
    lip_mw (LIP_MW_TIGHT, crissa-fb 2026-11-20): the lip zone's growth for this source, None = LIPZONE_MW. At 0.24 the skin round her mouth
    kept the HEAD's own light (talk-45-r: a pale wedge at the near lip corner, 140-180 L on her shadowed 70-85; listen EE: a grey-green cast at
    the corners); 0.06 keeps only the lips' own shading and gives the skin round them her light. gain() must be called with the same value."""
    S = np.asarray(S, np.float64)[:468]
    mw = mouth_width(S)
    alpha = src[..., 3] if src.ndim == 3 and src.shape[2] >= 4 else None
    w = skin_mask(S, src.shape, mw, alpha, lip_mw=lip_mw)
    Lt = soft_light(src, w, mw)
    lt0 = np.median(Lt[w > 0], axis=0).astype(np.float32) if (w > 0).any() else np.median(src[..., :3].reshape(-1, 3), axis=0).astype(np.float32)
    zl = cv2.GaussianBlur(lip_zone(src.shape, S, mw=mw, grow_mw=lip_mw).astype(np.float32), (0, 0), max(1.5, 0.06 * mw))[..., None]
    if own_outside:      # outside its face: one number too (gain() gives it back exactly); a cut-out head tile (own_outside=False) takes her light to its edge
        zl = np.maximum(zl, 1.0 - face_weight(S, src.shape, mw))
    Lt = Lt * (1.0 - zl) + lt0.reshape(1, 1, 3) * zl
    flat = np.clip(src[..., :3].astype(np.float32) / np.maximum(Lt, 8.0) * LEVEL, 0, 255).astype(np.uint8)
    if alpha is not None:
        flat = np.dstack([flat, alpha])
    return flat, lt0


def light_path(lib_dir, key: str) -> Path:
    return Path(lib_dir) / ("clip-%s.light.npz" % key)


def build_clip(lib_dir, key: str, mp4=None, mesh=None, out=None) -> dict:
    """write <lib>/clip-<key>.light.npz (or out) for every frame of the clip that has dots; frames with none get box -1"""
    lib_dir = Path(lib_dir)
    mp4 = Path(mp4 or lib_dir / ("clip-%s.mp4" % key))
    mesh = Path(mesh or lib_dir / ("clip-%s.mesh478.json" % key))
    fr = json.loads(mesh.read_text(encoding="utf-8"))["frames"]
    dots = {}
    for i, x in enumerate(fr):
        if x is None:
            continue
        p = x.get("pts") if isinstance(x, dict) else x
        if p:
            dots[int(x.get("i", i)) if isinstance(x, dict) else i] = np.asarray(p, np.float64)
    cap = cv2.VideoCapture(str(mp4))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    boxes = np.full((n, 4), -1, np.int32)
    mws = np.zeros(n, np.float32)
    maps = []
    hmax = wmax = 2
    for i in range(n):
        ok, frame = cap.read()
        r = film_light(frame, dots[i]) if (ok and i in dots) else None
        if r is None:
            maps.append(None)
            continue
        boxes[i] = r[0]
        mws[i] = r[2]
        maps.append(r[1])
        hmax, wmax = max(hmax, r[1].shape[0]), max(wmax, r[1].shape[1])
    light = np.zeros((n, hmax, wmax, 3), np.float16)
    shp = np.zeros((n, 2), np.int32)
    for i, m in enumerate(maps):
        if m is not None:
            light[i, :m.shape[0], :m.shape[1]] = m
            shp[i] = m.shape[:2]
    h = hashlib.sha256(mp4.read_bytes()).hexdigest()[:16]
    meta = json.dumps({"version": VERSION, "sig_mw": SIG_MW, "lipzone_mw": LIPZONE_MW, "scale": SCALE, "mp4_sha16": h, "key": key})
    dst = Path(out or light_path(lib_dir, key))
    tmp = dst.with_name(dst.name + ".tmp.npz")
    np.savez_compressed(tmp, box=boxes, light=light, shape=shp, mw=mws, meta=np.array(meta))
    os.replace(tmp, dst)
    return {"key": key, "frames": n, "with_light": int((boxes[:, 0] >= 0).sum()), "file": str(dst)}


def light_sig(lib_dir, key: str):
    """the blur (sig_mw) a clip's stored light was built with, from its file's meta; None without a file"""
    p = light_path(lib_dir, key)
    try:
        st = p.stat()
    except OSError:
        return None
    ck = ("sig", str(p), st.st_mtime_ns)
    if ck not in _SIGC:
        try:
            _SIGC[ck] = float(json.loads(str(np.load(p)["meta"])).get("sig_mw", 0.35))
        except (OSError, ValueError, KeyError):
            _SIGC[ck] = None
    return _SIGC[ck]


_SIGC: dict = {}


def light_at(lib_dir, key: str, frame: int):
    """(box, light h x w x 3 float32) for this clip frame, or None (no file, no dots on that frame)"""
    p = light_path(lib_dir, key)
    try:
        st = p.stat()
    except OSError:
        return None
    ck = (str(p), st.st_mtime_ns)
    d = _CACHE.get(ck)
    if d is None:
        z = np.load(p)
        d = {k: z[k] for k in ("box", "light", "shape")}
        _CACHE.clear()
        _CACHE[ck] = d
    if not 0 <= frame < len(d["box"]) or d["box"][frame][0] < 0:
        return None
    h, w = d["shape"][frame]
    return tuple(int(v) for v in d["box"][frame]), d["light"][frame, :h, :w].astype(np.float32)


def gain(stored, paint_box: tuple, shape, lt0, Q, D, mw: float, own_outside: bool = True, lip_from: str = "both", lip_mw=None) -> np.ndarray:
    """the play-time gain (H x W x 3 float32, a flat source's LEVEL = 1x) over a paint box (x0, y0 of the box in frame px, shape = its size):
    her stored light grown into her face box and placed, edge values past it, lt0 inside the union of her lip zone and the posed source's
    (Q, D in BOX px)."""
    (bx0, by0, bx1, by1), L = stored
    px0, py0 = paint_box
    H, W = shape[:2]
    Lb = cv2.resize(L, (max(1, bx1 - bx0), max(1, by1 - by0)), interpolation=cv2.INTER_LINEAR)
    # the stored box's light at every paint-box pixel (outside it: its nearest edge)
    xs = np.clip(np.arange(W) + px0 - bx0, 0, Lb.shape[1] - 1)
    ys = np.clip(np.arange(H) + py0 - by0, 0, Lb.shape[0] - 1)
    G = Lb[np.ix_(ys, xs)]
    # lip_from "both" (head tiles: her filmed lips may show past the tile's): her lip zone and the posed source's; "posed" (an arm that replaces
    # her filmed lips entirely, crissa-27's puppet: her wide closed zone put the lip value on the source's cheek beside a pucker)
    zl = cv2.GaussianBlur(lip_zone((H, W), *((Q,) if lip_from == "posed" else (Q, D)), mw=mw, grow_mw=lip_mw).astype(np.float32), (0, 0),
                          max(1.5, 0.06 * mw))[..., None]
    if own_outside:      # outside the posed source's face: its own pixels (gain = lt0 / LEVEL); must match how the source was delighted
        zl = np.maximum(zl, 1.0 - face_weight(Q, (H, W), mw))
    G = G * (1.0 - zl) + np.asarray(lt0, np.float32).reshape(1, 1, 3) * zl
    return (G / LEVEL).astype(np.float32)
