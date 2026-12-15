#!/usr/bin/env python3
"""THE STILL FITTED TO THE FILM IT SITS ON (dd 2026-11-25, G2 drawn-5: f9 read the bun "going down and shrinking" while she
speaks; measured, the teeth recipe's still (f36, another take) had her face 3.8 % LARGER than the listening film the drawn head
is pasted on, and 4 px higher: shifted by hand, never scaled; FlashHead draws from the still, so every line started 4 % large
under her film's bun).

Whenever a still is placed (scripts/flashhead-box.py calls this after writing flashhead.json; also by hand): her face is read
by MediaPipe's dots on the library's still and on the film it sits on (frames spread through the loops flashhead.json names,
the median), and the still is scaled about its nose and moved so its forehead-to-chin and nose match the film's. Every anchor of
the anchor set is fitted the same way. Both numbers are printed. A still or an anchor whose face cannot be read is REFUSED
(exit 2), never placed unfitted. The fitted pictures are written beside the originals (flashhead-fit-<name>.png) and
flashhead.json names them, with the numbers under "fit".

Run it in MediaPipe's environment (composer_config tools.mediapipe_python; the face model is tools.mediapipe_model, passed in HOUSE_MEDIAPIPE_MODEL):
    flashhead-fit-still.py LIBRARY [--dry-run]
Kill (in the box tool): HOUSE_FLASHHEAD_FIT_STILL=0 = the still placed as given (as before 11-25).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

FOREHEAD, CHIN, NOSE = 10, 152, 1
SAMPLES_PER_LOOP = 12
MODEL = os.environ.get("HOUSE_MEDIAPIPE_MODEL", "")   # set by flashhead-box.py from the composer config (tools.mediapipe_model)


class Refused(Exception):
    pass


def fit_matrix(still: dict, film: dict) -> tuple[np.ndarray, float, tuple[float, float]]:
    """(2x3 affine, scale, (dx, dy)): the still scaled about its nose by film/still forehead-to-chin, its nose put on the
    film's nose. `still` / `film`: {"fc": forehead-to-chin px, "nose": [x, y]}."""
    if not still or not film or still.get("fc", 0) <= 0 or film.get("fc", 0) <= 0:
        raise Refused("a face size is missing")
    s = float(film["fc"]) / float(still["fc"])
    nx, ny = still["nose"]
    fx, fy = film["nose"]
    m = np.array([[s, 0.0, fx - s * nx], [0.0, s, fy - s * ny]], dtype=np.float64)
    return m, s, (float(fx - nx), float(fy - ny))


def face(img, det) -> dict | None:
    import mediapipe as mp  # noqa: PLC0415
    r = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(img[..., ::-1])))
    if not r.face_landmarks:
        return None
    h, w = img.shape[:2]
    p = np.array([[q.x * w, q.y * h] for q in r.face_landmarks[0]])
    return {"fc": float(np.linalg.norm(p[FOREHEAD] - p[CHIN])), "nose": [float(p[NOSE][0]), float(p[NOSE][1])]}


def film_face(lib: Path, loops: list, det) -> dict:
    import cv2  # noqa: PLC0415
    got = []
    for stem in loops:
        cap = cv2.VideoCapture(str(lib / (stem + ".mp4")))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        for k in np.linspace(0, max(0, n - 1), SAMPLES_PER_LOOP).astype(int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(k))
            ok, f = cap.read()
            if ok:
                d = face(f, det)
                if d:
                    got.append(d)
        cap.release()
    if len(got) < 3:
        raise Refused("her face could not be read on the film the still sits on (%s): %d frames" % (", ".join(loops), len(got)))
    return {"fc": float(np.median([g["fc"] for g in got])),
            "nose": [float(np.median([g["nose"][0] for g in got])), float(np.median([g["nose"][1] for g in got]))],
            "frames": len(got)}


def fit_one(path: Path, film: dict, det, out: Path, dry: bool) -> dict:
    import cv2  # noqa: PLC0415
    img = cv2.imread(str(path))
    if img is None:
        raise Refused("the picture cannot be read: %s" % path)
    st = face(img, det)
    if st is None:
        raise Refused("her face cannot be read on %s: it is not placed" % path.name)
    m, s, (dx, dy) = fit_matrix(st, film)
    rec = {"source": path.name, "still_forehead_to_chin": round(st["fc"], 1), "film_forehead_to_chin": round(film["fc"], 1),
           "scale": round(s, 4), "still_nose": [round(v, 1) for v in st["nose"]], "film_nose": [round(v, 1) for v in film["nose"]],
           "written": out.name}
    if not dry:
        fitted = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
        cv2.imwrite(str(out), fitted)
        chk = face(fitted, det)
        if chk:
            rec["after_forehead_to_chin"] = round(chk["fc"], 1)
            rec["after_nose"] = [round(v, 1) for v in chk["nose"]]
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="fit the library's FlashHead still (and anchors) to the film it sits on")
    ap.add_argument("library")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    lib = Path(a.library).expanduser()
    fj = lib / "flashhead.json"
    try:
        rec = json.loads(fj.read_text())
        loops = list(rec.get("loops") or [])
        if not loops:
            raise Refused("flashhead.json names no loop the still sits on")
        import mediapipe as mp  # noqa: PLC0415
        det = mp.tasks.vision.FaceLandmarker.create_from_options(mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=MODEL), num_faces=1))
        film = film_face(lib, loops, det)
        src = rec.get("fit", {}).get("still", {}).get("source") or rec["still"]
        out = {"film": {"forehead_to_chin": round(film["fc"], 1), "nose": [round(v, 1) for v in film["nose"]],
                        "frames": film["frames"], "loops": loops}}
        out["still"] = fit_one(lib / src, film, det, lib / ("flashhead-fit-" + Path(src).stem + ".png"), a.dry_run)
        anchors = {}
        for name, p in sorted((rec.get("anchors") or {}).items()):
            orig = (rec.get("fit", {}).get("anchors", {}).get(name, {}) or {}).get("source_path") or p
            r = fit_one(Path(orig) if Path(orig).is_absolute() else lib / orig, film, det,
                        lib / ("flashhead-fit-anchor-" + name + ".png"), a.dry_run)
            r["source_path"] = orig
            anchors[name] = r
        if anchors:
            out["anchors"] = anchors
    except Refused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 2
    s = out["still"]
    print("still %s: her face %.1f px forehead-to-chin, nose %s; the film's %.1f px, nose %s (%d frames): scaled x%.4f%s"
          % (s["source"], s["still_forehead_to_chin"], s["still_nose"], out["film"]["forehead_to_chin"], out["film"]["nose"],
             out["film"]["frames"], s["scale"], "" if a.dry_run else ", written as %s (after: %s px, nose %s)"
             % (s["written"], s.get("after_forehead_to_chin"), s.get("after_nose"))))
    for name, r in (out.get("anchors") or {}).items():
        print("anchor %s: %.1f px -> film %.1f px, scaled x%.4f" % (name, r["still_forehead_to_chin"], r["film_forehead_to_chin"],
                                                                    r["scale"]))
    if not a.dry_run:
        rec["fit"] = out
        rec["still"] = s["written"]
        if out.get("anchors"):
            rec["anchors"] = {n: r["written"] for n, r in out["anchors"].items()}
        fj.write_text(json.dumps(rec, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
