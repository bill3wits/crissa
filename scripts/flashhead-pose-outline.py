#!/usr/bin/env python3
"""Add the PASTE OUTLINE (lib/pose_outline.py) to a pose set's block in a library's flashhead.json (build 29, 12-15; the player's switch is
CRISSA_FLASHHEAD_POSE_OUTLINE). Her head + hair + bun silhouette over every sampled frame of each loop the set names, from a person-segmentation model, widened by
a margin, written as "paste_outline" + "paste_outline_feather" beside "paste_bottom". Nothing else in the file changes; flashhead.json.before-outline-<time> is kept.
Run in the kit's id environment (it carries the segmenter):  ~/.crissa/id/env/bin/python -I scripts/flashhead-pose-outline.py LIBRARY [--set kneesread ...]
    [--proof-dir DIR] [--dry-run]
--proof-dir writes, per loop, a frame with the outline drawn over it and a before / after strip (the paste square against the outline)."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import pose_outline as PO  # noqa: E402

SAMPLE_EVERY = 3


def refine(f, m):
    """The segmenter's mask is coarse (a 256 px model): GrabCut, seeded by it (sure inside = the mask pulled in, maybe = a ring around it, outside = background),
    pulls the edge onto the hair and the wall."""
    import cv2  # noqa: PLC0415
    k = np.ones((3, 3), np.uint8)
    mm = np.full(m.shape, cv2.GC_BGD, np.uint8)
    mm[cv2.dilate(m.astype(np.uint8), k, iterations=14) > 0] = cv2.GC_PR_BGD
    mm[m] = cv2.GC_PR_FGD
    mm[cv2.erode(m.astype(np.uint8), k, iterations=10) > 0] = cv2.GC_FGD
    ys, xs = np.where(mm != cv2.GC_BGD)
    if ys.size == 0:
        return m
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    sub = mm[y0:y1, x0:x1].copy()
    try:
        cv2.grabCut(f[y0:y1, x0:x1], sub, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return m
    out = np.zeros(m.shape, bool)
    out[y0:y1, x0:x1] = (sub == cv2.GC_FGD) | (sub == cv2.GC_PR_FGD)
    return out


def silhouettes(film: Path, bottom_row: int):
    import cv2  # noqa: PLC0415
    import mediapipe as mp  # noqa: PLC0415
    seg = mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=0)
    cap = cv2.VideoCapture(str(film))
    if not cap.isOpened():
        raise SystemExit("REFUSED: the film cannot be opened: %s" % film)
    masks, first, k = [], None, 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        if k % SAMPLE_EVERY == 0:
            r = seg.process(cv2.cvtColor(f, cv2.COLOR_BGR2RGB)).segmentation_mask
            m = refine(f, r > 0.5)
            m[bottom_row + 1:] = False                    # only the head's rows: the knees and arms are not the paste's business
            masks.append(m)
            first = f if first is None else first
        k += 1
    cap.release()
    return masks, first


def proof(first, rows, box, name: str, d: Path) -> None:
    import cv2  # noqa: PLC0415
    a = first.copy()
    x, y, w, h = box
    cv2.rectangle(a, (x, y), (x + w, y + h), (0, 0, 255), 2)                    # before: the square
    b = first.copy()
    pts = [(int(r[1]), int(r[0])) for r in rows] + [(int(r[2]), int(r[0])) for r in reversed(rows)]
    cv2.polylines(b, [np.array(pts, np.int32)], True, (0, 255, 0), 2)           # after: the head's outline
    crop = lambda im: im[0:min(im.shape[0], y + h + 20), max(0, x - 60):min(im.shape[1], x + w + 60)]   # noqa: E731
    strip = np.hstack([crop(a), crop(b)])
    cv2.imwrite(str(d / ("outline-%s.png" % name)), strip)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("library")
    ap.add_argument("--set", action="append", default=[])
    ap.add_argument("--proof-dir")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--margin", type=int, default=PO.MARGIN_PX)
    ap.add_argument("--feather", type=int, default=PO.FEATHER)
    a = ap.parse_args(argv)
    lib = Path(a.library).expanduser()
    fj = lib / "flashhead.json"
    rec = json.loads(fj.read_text(encoding="utf-8"))
    sets = rec.get("pose_sets") or {}
    names = a.set or list(sets)
    if not names or any(n not in sets for n in names):
        sys.stderr.write("REFUSED: no such pose set (the file has %s)\n" % ", ".join(sets) or "none")
        return 2
    d = Path(a.proof_dir) if a.proof_dir else None
    if d:
        d.mkdir(parents=True, exist_ok=True)
    for n in names:
        st = sets[n]
        out = {}
        for stem, bottom in (st.get("paste_bottom") or {}).items():
            film = lib / (stem + ".mp4")
            masks, first = silhouettes(film, int(bottom))
            rows = PO.outline_from_masks(masks, int(bottom), margin=a.margin)
            if not rows:
                sys.stderr.write("REFUSED: no silhouette found on %s\n" % stem)
                return 2
            out[stem] = rows
            xs0, xs1 = min(r[1] for r in rows), max(r[2] for r in rows)
            print("%s / %s: %d frames, outline rows %d to %d, columns %d to %d (the square: %s)" % (n, stem, len(masks), rows[0][0], rows[-1][0], xs0, xs1, st["head_box"]))
            if d:
                proof(first, rows, st["head_box"], "%s-%s" % (n, stem.replace("clip-v2-knees-loop-", "")), d)
        if not out:
            sys.stderr.write("REFUSED: set %s names no paste_bottom film (no window to hang the outline on)\n" % n)
            return 2
        st["paste_outline"], st["paste_outline_feather"] = out, int(a.feather)
    if not a.dry_run:
        shutil.copy2(fj, str(fj) + ".before-outline-" + time.strftime("%Y%m%d-%H%M%S"))
        tmp = fj.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(rec, indent=1), encoding="utf-8")
        tmp.replace(fj)
    return 0


if __name__ == "__main__":
    sys.exit(main())
