#!/usr/bin/env python3
"""Make a POSE SET for the drawn head (build 29, 2026-12-13; dark in the service and the player: CRISSA_FLASHHEAD_POSE_SET=1).

The drawn head is pasted into ONE square of the frame, drawn from ONE fitted still (flashhead.json, scripts/flashhead-box.py +
scripts/flashhead-fit-still.py). A film filmed in another pose (the hug-knees casual pose: her head sits lower) needs its own. This tool
makes them BY THE LIBRARY'S OWN RULE and adds them to flashhead.json as a block, nothing else of the file changing:

  "pose_sets": {"knees": {"films": [the loops she speaks in], "no_paste": [the slides], "head_box": [x, y, w, h], "frame_wh": [W, H],
                          "still": "flashhead-fit-pose-knees.png", ...the numbers it was made from}}

THE RULE, as the library's own square was made (flashhead-box.py choose()): her head on every sampled frame of the loops is a square of
SIDE x s centred on her nose and ending BELOW_CHIN x s under her chin (s = her head size); the square is the smallest holding all of them
plus MARGIN on each edge, kept inside the frame; it REFUSES when her head moves more than MAX_MOVE of its size. The head track does not exist
yet for new films, so s is read here: s = ratio x forehead-to-chin (MediaPipe's dots, as flashhead-fit-still.py reads them), the ratio taken
from the library's own flashhead.json (head_px / side / its fit's film forehead-to-chin; 0.864 when it names none; --ratio overrides).
THE STILL (a film frame, or a picture file such as a bought, edited still: --still-film x.png) is a full frame of the pose with her eyes on the lens (--still-film at --still-frame), scaled about its nose so its forehead-to-chin
and nose match the median of the loops (flashhead-fit-still.py's fit_matrix), written as flashhead-fit-pose-<name>.png beside the library's.
The mouth recipe of record (the original square, a fitted still, the FULL decoder at 448) is the service's, not this tool's.

Run in MediaPipe's environment:  $MEDIAPIPE_PYTHON -I scripts/flashhead-pose-set.py LIBRARY --name knees \\
    --still-film v2-knees-loop-listen.mp4 --still-frame 60 --loop v2-knees-loop-listen.mp4 --loop v2-knees-loop-read.mp4 \\
    --loop v2-knees-loop-multitask.mp4 --slide v2-knees-way-up --slide v2-knees-way-down [--proof-dir DIR] [--dry-run] [--replace]
Writes only into LIBRARY (the still, the source frame, flashhead.json with flashhead.json.before-pose-<time> beside it) and --proof-dir.
Exit 2 with a plain reason when it refuses."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SAMPLE_EVERY = 6
SAMPLE_CAP = 40
DEFAULT_RATIO = 0.864


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, str(HERE / file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def clip_key(x: str) -> str:
    x = Path(str(x)).name
    for suf in (".mp4", ".head.json"):
        if x.endswith(suf):
            x = x[: -len(suf)]
    return x if x.startswith("clip-") else "clip-" + x


def library_ratio(rec: dict, override: float | None) -> tuple[float, str]:
    if override:
        return float(override), "given by hand"
    try:
        side = float(rec["rule"]["side"])
        fc = float(rec["fit"]["film"]["forehead_to_chin"])
        return float(rec["head_px"]) / side / fc, "the library's own flashhead.json (head_px %s / side %s / forehead-to-chin %s)" % (
            rec["head_px"], side, fc)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return DEFAULT_RATIO, "the desk library's value (flashhead.json names none)"


def sample_film(path: Path, ff, det) -> tuple[list, tuple]:
    import cv2  # noqa: PLC0415
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ff.Refused("the film cannot be opened: %s" % path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    wh = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    ks = list(range(0, max(n, 1), SAMPLE_EVERY))[:SAMPLE_CAP]
    got = []
    import mediapipe as mp  # noqa: PLC0415
    for k in ks:
        cap.set(cv2.CAP_PROP_POS_FRAMES, k)
        ok, f = cap.read()
        if not ok:
            continue
        r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(f[..., ::-1])))
        if not r.face_landmarks:
            got.append(None)
            continue
        p = np.array([[q.x * wh[0], q.y * wh[1]] for q in r.face_landmarks[0]])
        got.append({"nose": [float(p[ff.NOSE][0]), float(p[ff.NOSE][1])], "chin": [float(p[ff.CHIN][0]), float(p[ff.CHIN][1])],
                    "fc": float(np.linalg.norm(p[ff.FOREHEAD] - p[ff.CHIN]))})
    cap.release()
    return got, wh


WINDOW_MARGIN = 0.045      # of her forehead-to-chin: the paste ends this far under the lowest chin a loop reaches (build 29, 12-14)
WINDOW_FEATHER = 10        # px: the soft edge of the paste's bottom line


def paste_window(per_loop_chin: dict, fc: float, margin: float = WINDOW_MARGIN, feather: int = WINDOW_FEATHER) -> dict:
    """The pose set's paste window as data: per film, the frame row the drawn paste ends at = the lowest chin row the loop reaches + margin x her
    head size (rounded up). Nothing below it is ever painted by the drawn head (the knees, forearms and hands stay her film)."""
    import math
    bottom = {stem: int(math.ceil(max(chins) + margin * fc)) for stem, chins in per_loop_chin.items() if chins}
    return {"paste_bottom": bottom, "paste_feather": int(feather)}


TOP_MARGIN = 0.15          # of her forehead-to-chin: the paste starts this far ABOVE the highest forehead a loop reaches (on the hair)
TOP_FEATHER = 20


def paste_top(per_loop_chin: dict, fc: float, margin: float = TOP_MARGIN, feather: int = TOP_FEATHER) -> dict:
    """The pose set's TOP row as data (opt-in, --top-window): the bun and the crown stay the film's (the drawn bun is another bun: shifted and softer).
    Forehead row = chin row minus her forehead-to-chin; the top row = the highest forehead the loop reaches minus margin x fc."""
    import math
    return {"paste_top": {stem: int(math.floor(min(chins) - fc - margin * fc)) for stem, chins in per_loop_chin.items() if chins},
            "paste_top_feather": int(feather)}


# (12-14, Master Prompt 11.0 item 14) the drawn head knows her mouth only from the still it is given: a closed-mouth still draws a mouth that barely
# opens (the lower lip pushes forward: 'underbite'). The still's inner-lip gap, as a share of the face's forehead-to-chin height, is measured here.
UPPER_INNER_LIP, LOWER_INNER_LIP, FOREHEAD_PT, CHIN_PT = 13, 14, 10, 152
INNER_LIP_RING = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)
MOUTH_OPEN_MIN = 0.025          # the middle of the gap between the five known stills: closed film frames 0.000-0.001, teeth and desk stills 0.047-0.054


def mouth_of(points, img=None) -> dict:
    """points = the 478 face landmarks as pixel (x, y) rows. Returns the inner-lip gap as a share of face height, and (when the picture is given)
    the share of the pixels between the lips that are bright and unsaturated (teeth), as a second, informational reading."""
    p = np.asarray(points, dtype=float)
    fh = float(np.linalg.norm(p[FOREHEAD_PT] - p[CHIN_PT]))
    gap = float(abs(p[LOWER_INNER_LIP][1] - p[UPPER_INNER_LIP][1]))
    out = {"lip_gap_share": round(gap / fh, 4) if fh > 0 else 0.0, "open_min": MOUTH_OPEN_MIN}
    if img is not None and fh > 0:
        import cv2  # noqa: PLC0415
        ring = np.round(p[list(INNER_LIP_RING)]).astype(np.int32)
        m = np.zeros(img.shape[:2], np.uint8)
        cv2.fillPoly(m, [ring], 255)
        n = int((m > 0).sum())
        if n:
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            bright = (hsv[..., 2] > 170) & (hsv[..., 1] < 70) & (m > 0)
            out["teeth_pixel_share"] = round(float(bright.sum()) / n, 3)
    out["opens"] = bool(out["lip_gap_share"] >= MOUTH_OPEN_MIN)
    return out


def still_mouth(img, det) -> dict | None:
    import mediapipe as mp  # noqa: PLC0415
    r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(img[..., ::-1])))
    if not r.face_landmarks:
        return None
    h, w = img.shape[:2]
    return mouth_of([[q.x * w, q.y * h] for q in r.face_landmarks[0]], img)


def is_picture(path) -> bool:
    return Path(path).suffix.lower() in (".png", ".jpg", ".jpeg")


def read_still(path, frame: int = 0):
    """(12-14) the still: a picture file (a bought, edited still) read whole, or one frame of a film. None = cannot be read."""
    import cv2  # noqa: PLC0415
    if is_picture(path):
        return cv2.imread(str(path), cv2.IMREAD_COLOR)
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame))
    ok, img = cap.read()
    cap.release()
    return img if ok else None


def make(lib: Path, name: str, still_film: Path, still_frame: int, loops: list, slides: list, ratio_override=None,
         proof: Path | None = None, dry: bool = False, replace: bool = False, side=None, below=None, margin=None, max_move=None,
         top_to_frame: bool = False, window: bool = True, box=None, top_window: bool = False, way_up=None, closed_mouth_ok: bool = False) -> dict:
    import cv2  # noqa: PLC0415
    fb, ff = _load("flashhead_box_ps", "flashhead-box.py"), _load("flashhead_fit_ps", "flashhead-fit-still.py")
    side, below = side or fb.SIDE, below or fb.BELOW_CHIN
    margin, max_move = margin if margin is not None else fb.MARGIN, max_move or fb.MAX_MOVE
    fj = lib / "flashhead.json"
    try:
        rec = json.loads(fj.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ff.Refused("the library has no usable flashhead.json (%s)" % fj)
    if not re.match(r"^[a-z][a-z0-9]*$", name):
        raise ff.Refused("the set's name must be plain lower-case letters and digits: %r" % name)
    if name in (rec.get("pose_sets") or {}) and not replace:
        raise ff.Refused("pose set %r is there already; --replace keeps the old file beside the new one" % name)
    ratio, ratio_from = library_ratio(rec, ratio_override)
    import mediapipe as mp  # noqa: PLC0415
    det = mp.tasks.vision.FaceLandmarker.create_from_options(mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=ff.MODEL), num_faces=1))
    stems, all_faces, wh_all = [], [], None
    chin_by_loop: dict = {}
    with tempfile.TemporaryDirectory() as td:
        for lp in loops:
            got, wh = sample_film(Path(lp), ff, det)
            if wh_all is not None and wh != wh_all:
                raise ff.Refused("the loops are different picture sizes (%s and %s)" % (wh_all, wh))
            wh_all = wh
            frames = []
            for g in got:
                if g is None:
                    frames.append({})
                    continue
                all_faces.append(g)
                frames.append({"nose": g["nose"], "chin": g["chin"], "s": ratio * g["fc"]})
            stem = clip_key(lp)
            chin_by_loop[stem] = [g["chin"][1] for g in got if g is not None]
            (Path(td) / (stem + ".head.json")).write_text(json.dumps({"src_wh": list(wh), "frames": frames}), encoding="utf-8")
            stems.append(stem)
        if rec.get("frame_wh") and list(rec["frame_wh"]) != list(wh_all):
            raise ff.Refused("the loops are %dx%d but the library's frame is %dx%d" % (wh_all[0], wh_all[1], *rec["frame_wh"]))
        got = fb.choose(Path(td), stems, side, below, margin, max_move)       # THE LIBRARY'S OWN RULE; refuses in plain words
    if len(all_faces) < 3:
        raise ff.Refused("her face could not be read on the loops (%d frames)" % len(all_faces))
    film = {"fc": float(np.median([g["fc"] for g in all_faces])),
            "nose": [float(np.median([g["nose"][0] for g in all_faces])), float(np.median([g["nose"][1] for g in all_faces]))]}
    if box:
        # two sets that a line can move between must share ONE square (a line's drawn picture is cut at its anchor's square, the paste lands at the
        # film's): give the second the first's
        got["head_box"] = [int(v) for v in box]
    if top_to_frame:
        # his "move the oval up": the square goes to the frame's top edge (a square on the border is solid there: the bun is never in a fade).
        # Only up, only while every chin the loops reach stays inside it with the set's below-chin share.
        bx, by, bw, bh = got["head_box"]
        lowest = max(max(v) for v in chin_by_loop.values() if v)
        if by > 0 and by + bh - lowest >= 0.2 * film["fc"]:
            got["head_box"] = [bx, 0, bw, bh]
            got["moved_up_px"] = by
    img = read_still(still_film, still_frame)
    ok = img is not None
    if not ok:
        raise ff.Refused("frame %d of %s cannot be read" % (still_frame, still_film))
    st = ff.face(img, det)
    if st is None:
        raise ff.Refused("her face cannot be read on frame %d of %s: it is not placed" % (still_frame, still_film.name))
    sm = still_mouth(img, det)
    if sm is not None and not sm["opens"]:
        if not closed_mouth_ok:
            raise ff.Refused("the still's lips are closed (the gap between the inner lips is %.3f of the face height; it must be at least %.3f). The drawn "
                             "head draws every word from the mouth in this one picture: a closed mouth here gives a mouth that barely opens. Use a picture "
                             "that shows the upper front teeth between gently parted lips (Master Prompt 11.0 item 14), or pass --closed-mouth-still-ok "
                             "for a deliberate case." % (sm["lip_gap_share"], MOUTH_OPEN_MIN))
        sm = dict(sm, override="--closed-mouth-still-ok")
    m, scale, _d = ff.fit_matrix(st, film)
    fitted = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    chk = ff.face(fitted, det)
    src_name, fit_name = "flashhead-pose-%s.png" % name, "flashhead-fit-pose-%s.png" % name
    block = {"films": stems, "no_paste": [clip_key(x) for x in slides], "head_box": got["head_box"], "frame_wh": got["frame_wh"],
             "still": fit_name, "still_source": src_name, "made_by": "scripts/flashhead-pose-set.py",
             "made_at": time.strftime("%Y-%m-%d %H:%M:%S"), "head_px": got["head_px"], "move_pct": got["move_pct"],
             "rule": {"side": side, "below_chin": below, "margin": margin, "max_move": max_move, "ratio": round(ratio, 4),
                      "ratio_from": ratio_from},
             "coverage": got["coverage"],
             **({"still_mouth": sm} if sm is not None else {}),
             **(paste_window(chin_by_loop, film["fc"]) if window else {}),
             **(paste_top(chin_by_loop, film["fc"]) if top_window else {}),
             **({"way_up": clip_key(way_up)} if way_up else {}),
             **({"moved_up_px": got["moved_up_px"]} if got.get("moved_up_px") else {}),
             "fit": {"film": {"forehead_to_chin": round(film["fc"], 1), "nose": [round(v, 1) for v in film["nose"]], "frames": len(all_faces)},
                     "still": {"source": ("%s" % still_film.name) if is_picture(still_film) else "%s frame %d" % (still_film.name, still_frame), "still_forehead_to_chin": round(st["fc"], 1),
                               "still_nose": [round(v, 1) for v in st["nose"]], "scale": round(scale, 4),
                               "after_forehead_to_chin": round(chk["fc"], 1) if chk else None,
                               "after_nose": [round(v, 1) for v in chk["nose"]] if chk else None}}}
    x, y, w, h = got["head_box"]
    if proof is not None:
        proof.mkdir(parents=True, exist_ok=True)
        for tag, pic in (("pose-frame", img), ("pose-still-fitted", fitted)):
            d = pic.copy()
            cv2.rectangle(d, (x, y), (x + w, y + h), (0, 255, 255), 3)
            cv2.imwrite(str(proof / ("box-on-%s.png" % tag)), d)
        cv2.imwrite(str(proof / "pose-square-as-the-service-cuts-it.png"),
                    fb_cut(fitted, got["head_box"], 448))
        cv2.imwrite(str(proof / fit_name), fitted)
    if not dry:
        cv2.imwrite(str(lib / src_name), img)
        cv2.imwrite(str(lib / fit_name), fitted)
        if fj.exists():
            os.replace(fj, lib / ("flashhead.json.before-pose-%s" % time.strftime("%Y%m%d-%H%M%S")))
        keep_outline(rec.get("pose_sets", {}).get(name), block)
        rec.setdefault("pose_sets", {})[name] = block
        tmp = lib / "flashhead.json.tmp"
        tmp.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, fj)
    return block


def keep_outline(old, block: dict) -> None:
    """(12-15) a --replace keeps the old block's paste outline for the films that are still in it (the outline comes from scripts/flashhead-pose-outline.py,
    which needs the kit's id environment; this tool's own environment has no segmenter). A film the block no longer names drops its rows."""
    try:
        po = (old or {}).get("paste_outline")
        if isinstance(po, dict) and po:
            keep = {k: v for k, v in po.items() if k in block.get("films", [])}
            if keep:
                block["paste_outline"] = keep
                block["paste_outline_feather"] = (old or {}).get("paste_outline_feather", 12)
    except (AttributeError, TypeError):
        pass


def fb_cut(img, box, size):
    import cv2  # noqa: PLC0415
    x, y, w, h = [int(v) for v in box]
    crop = img[y:y + h, x:x + w]
    return cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA if w > size else cv2.INTER_LANCZOS4)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="add a pose set (its own head square and fitted still) to a library's flashhead.json")
    ap.add_argument("library")
    ap.add_argument("--name", required=True)
    ap.add_argument("--still-film", required=True)
    ap.add_argument("--still-frame", type=int, default=0, help="the film frame (ignored when --still-film is a picture file: .png / .jpg)")
    ap.add_argument("--loop", action="append", default=[], required=True)
    ap.add_argument("--slide", action="append", default=[])
    ap.add_argument("--ratio", type=float)
    ap.add_argument("--proof-dir")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--closed-mouth-still-ok", action="store_true", help="a deliberate closed-mouth still (refused otherwise); recorded in the block")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--top-to-frame", action="store_true", help="move the square up to the frame's top edge (solid there), while every chin stays inside")
    ap.add_argument("--box", help="x,y,w,h: use this square (the same as another set's, so a line can move between the two)")
    ap.add_argument("--way-up", help="the way-up slide's film: a line fed over it starts from this set's still (the voice waits for the film)")
    ap.add_argument("--top-window", action="store_true", help="also write paste_top: the bun and crown stay the film's (opt-in)")
    ap.add_argument("--no-window", action="store_true", help="write no paste window (today's paste to the square's bottom)")
    a = ap.parse_args(argv)
    ff = _load("flashhead_fit_ps2", "flashhead-fit-still.py")
    try:
        b = make(Path(a.library).expanduser(), a.name, Path(a.still_film), a.still_frame, a.loop, a.slide, a.ratio,
                 Path(a.proof_dir) if a.proof_dir else None, a.dry_run, a.replace,
                 top_to_frame=a.top_to_frame, window=not a.no_window,
                 box=[int(v) for v in a.box.split(',')] if a.box else None, top_window=a.top_window, way_up=a.way_up,
                 closed_mouth_ok=a.closed_mouth_still_ok)
    except (ff.Refused, Exception) as e:  # noqa: BLE001
        sys.stderr.write("REFUSED: %s\n" % e)
        return 2
    x, y, w, h = b["head_box"]
    print("pose set %s: square x %d to %d, y %d to %d (%d px) on a %dx%d frame; her head ~%d px, moves %s %% across the loops; still %s "
          "(scaled x%s)%s" % (a.name, x, x + w, y, y + h, w, b["frame_wh"][0], b["frame_wh"][1], b["head_px"], b["move_pct"], b["still"],
                              b["fit"]["still"]["scale"], " [dry run: nothing written]" if a.dry_run else ""))
    if b.get("paste_bottom"):
        print("  paste window: the drawn paste ends at frame row %s (soft edge %d px); nothing below it is painted%s"
              % (", ".join("%s %d" % (k, v) for k, v in b["paste_bottom"].items()), b["paste_feather"],
                 ("; square moved up %d px to the frame's top edge" % b["moved_up_px"]) if b.get("moved_up_px") else ""))
    for stem, c in b["coverage"].items():
        print("  %s: %d frames, %d with no face, whole head in the square on %d, least held %s"
              % (stem, c["frames"], c["no_face"], c["whole_head_in_square"], c["least_held"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
