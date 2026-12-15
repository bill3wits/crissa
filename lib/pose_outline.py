"""THE PASTE OUTLINE OF A POSE SET (build 29, 12-15; the player's switch CRISSA_FLASHHEAD_POSE_OUTLINE, default 1).

His words 12-15 04:5x: 'it must be the shape too wide around her crown could we narrow it to reduce the flash of the differing macrame'. The drawn square
reaches past her head at the crown and beside the hair; the wall hanging behind her sits in it and shows the zoom difference between the drawn still and the
film whenever the paste drops for a few frames. The pose block may carry the head's OWN outline per film as DATA:
  "paste_outline": {"clip-v2-knees-loop-read": [[y, x0, x1], ...]}   frame rows (every STEP rows, the set's frame size) and the columns the paste may
                                                                      cover on that row: her head + hair + bun silhouette over every frame of the loop,
                                                                      plus a margin. Above the first row: nothing is pasted; below the last row the last
                                                                      span holds (the bottom line, paste_bottom, ends the paste there).
  "paste_outline_feather": 12                                         the soft edge of the outline, px
Absent = today's paste byte for byte. The pure arithmetic is here (numpy only); the silhouette itself comes from a segmenter run by
scripts/flashhead-pose-outline.py (a person-segmentation model, run in the kit's id environment)."""
from __future__ import annotations

import numpy as np

STEP = 4                  # rows between two data rows
MARGIN_PX = 5             # the silhouette is widened by this much on every side (the head moves a little, the segmenter's edge is soft)
FEATHER = 12


def outline_from_masks(masks, bottom_row: int, *, step: int = STEP, margin: int = MARGIN_PX, min_run: int = 3) -> list:
    """masks: boolean h x w arrays (her silhouette on sampled frames of one loop). Returns [[y, x0, x1], ...] from the highest row any frame reaches (less
    the margin) down to bottom_row: the union's extent on that row, widened by margin, smoothed over neighbouring data rows. [] when nothing is found."""
    if not masks:
        return []
    u = np.zeros(masks[0].shape, bool)
    for m in masks:
        u |= np.asarray(m, bool)
    h, w = u.shape
    bottom_row = int(min(max(bottom_row, 0), h - 1))
    rows = np.where(u[: bottom_row + 1].sum(axis=1) >= min_run)[0]
    if rows.size == 0:
        return []
    top = max(0, int(rows[0]) - 2)
    ys = list(range(top, bottom_row + 1, step))
    if ys[-1] != bottom_row:
        ys.append(bottom_row)
    lo, hi = [], []
    for y in ys:
        a, b = max(0, y - 2), min(h, y + 3)                          # a few rows either side (the step between two data rows)
        cols = np.where(u[a:b].any(axis=0))[0]
        if cols.size == 0:
            lo.append(None)
            hi.append(None)
        else:
            lo.append(int(cols[0]) - margin)
            hi.append(int(cols[-1]) + margin)
    for i in range(len(ys)):                                        # a row with no pixels takes the nearest row that has
        if lo[i] is None:
            j = min((k for k in range(len(ys)) if lo[k] is not None), key=lambda k: abs(k - i), default=None)
            if j is None:
                return []
            lo[i], hi[i] = lo[j], hi[j]
    lo_a, hi_a = np.array(lo, float), np.array(hi, float)
    k = 1                                                           # smoothing: median over three data rows (a stray hair is not an edge)
    sl, sh = lo_a.copy(), hi_a.copy()
    for i in range(len(ys)):
        a, b = max(0, i - k), min(len(ys), i + k + 1)
        sl[i], sh[i] = np.median(lo_a[a:b]), np.median(hi_a[a:b])
    sl = np.maximum(sl, 0)
    sh = np.minimum(sh, w - 1)
    return [[int(y), int(round(a)), int(round(b))] for y, a, b in zip(ys, sl, sh)]


def clean_outline(raw) -> list:
    """The player's reading of the block's rows: a list of (y, x0, x1) sorted by y, or [] when the data is not usable."""
    out = []
    for r in (raw if isinstance(raw, (list, tuple)) else []):
        try:
            y, a, b = float(r[0]), float(r[1]), float(r[2])
        except (TypeError, ValueError, IndexError):
            continue
        if b > a:
            out.append((y, a, b))
    out.sort()
    return out if len(out) >= 2 else []


def outline_mask(rows, box, feather: int, scale: float = 1.0, edge_clip=None) -> np.ndarray:
    """h x w float32 weights over `box` = (x, y, w, h): 1 inside the outline, 0 outside, soft over about `feather` px. rows from clean_outline (frame pixels
    at scale 1; `scale` maps a frame of another size). Above the first row: 0. Below the last: the last span."""
    import cv2  # noqa: PLC0415
    x, y, w, h = box
    ys = np.array([r[0] for r in rows], np.float32) * scale
    x0 = np.array([r[1] for r in rows], np.float32) * scale
    x1 = np.array([r[2] for r in rows], np.float32) * scale
    yy = (np.arange(h, dtype=np.float32) + y)
    a = np.interp(yy, ys, x0)
    b = np.interp(yy, ys, x1)
    cols = (np.arange(w, dtype=np.float32) + x)[None, :]
    m = ((cols >= a[:, None]) & (cols <= b[:, None]) & (yy >= ys[0])[:, None]).astype(np.float32)
    fe = max(1, int(round(feather * scale)))
    pad = fe * 2                                      # blur on a padded copy so an edge at the box's own edge falls off like any other
    mp = cv2.copyMakeBorder(m, pad, 0, pad, pad, cv2.BORDER_CONSTANT, value=0)
    mp = cv2.copyMakeBorder(mp, 0, pad, 0, 0, cv2.BORDER_REPLICATE)   # the bottom row holds (the bottom line is the window's)
    mp = cv2.GaussianBlur(mp, (0, 0), fe / 2.2)
    return np.clip(mp[pad:pad + h, pad:pad + w], 0.0, 1.0).astype(np.float32)
