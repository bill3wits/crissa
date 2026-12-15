#!/usr/bin/env python3
"""Write <library>/flashhead.json: the one square of the frame that FlashHead's drawn head is pasted into, chosen from
what the library already holds (2026-11-24, slice 2 of the FlashHead wall mode; checkpoint flashhead-wall-mode-20261124).

HOW THE SQUARE IS CHOSEN. Every clip has a head track beside it (<clip>.head.json: per frame her nose, chin, cheeks,
mouth box and `s`, the size of her head in pixels). For every frame of the loops she speaks in, her head is taken as a
square of SIDE x s, centred on her nose across and ending BELOW_CHIN x s under her chin (SIDE 2.5 and BELOW_CHIN 0.35
were read off the 11-23 trial's cut, 500 px for s = 197 on the desk library; both can be changed by hand). The square
written is the smallest one holding all of those, plus MARGIN of its side on every edge, kept inside the frame.

WHICH LOOPS. --loop NAME (repeatable) when given; else the library's own listen, rest and boot loops (library.json);
else every clip whose mouth playlist says it is ready. A clip that has no head track is named and left out.

IT REFUSES, IN PLAIN WORDS, rather than write a bad box:
  - her head moves more than --max-move (default 25 %) of its own size across those loops: one square would have to
    be that much bigger than her head (it says by how much and in which loop);
  - no frame of those loops has her face; the loops disagree on the picture size; the still is missing or another size;
  - the file is there already (--replace keeps the old one beside it as flashhead.json.before-<time>).

It writes nowhere but the library it is given, and only flashhead.json there. --dry-run prints the square, how much of
her head it holds on each loop, and writes nothing.

usage: scripts/flashhead-box.py LIBRARY [--loop NAME ...] [--dry-run] [--replace] [--still FILE]
                                [--side 2.5] [--below-chin 0.35] [--margin 0.04] [--max-move 0.25]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import time
from pathlib import Path

SIDE = 2.5
BELOW_CHIN = 0.35
MARGIN = 0.04
MAX_MOVE = 0.25
OUT_NAME = "flashhead.json"


class Refused(Exception):
    """A plain reason not to write."""


def _clip_stem(name: str) -> str:
    n = str(name)
    for suf in (".head.json", ".playlist.json", ".mp4"):
        if n.endswith(suf):
            n = n[: -len(suf)]
    return n if n.startswith("clip-") else "clip-" + n


def speaking_loops(lib: Path, named: list | None = None) -> tuple[list, str]:
    """([clip stems], where the list came from)."""
    if named:
        return [_clip_stem(n) for n in named], "named by hand"
    try:
        m = json.loads((lib / "library.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = {}
    got = []
    for key in ("listen_loop", "rest_loop", "boot_loop"):
        v = m.get(key) if isinstance(m, dict) else None
        if isinstance(v, str) and v and _clip_stem(v) not in got:
            got.append(_clip_stem(v))
    if got:
        return got, "the library's listen, rest and boot loops (library.json)"
    for p in sorted(lib.glob("clip-*.playlist.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and (d.get("coverage") or {}).get("ready"):
            got.append(_clip_stem(p.name))
    return got, "every clip whose mouth playlist is ready"


def head_square(fr: dict, side: float, below: float) -> tuple | None:
    """(x0, y0, x1, y1) of her head on one frame, or None when the frame has no face."""
    if not isinstance(fr, dict):
        return None
    try:
        nx = float(fr["nose"][0])
        cy = float(fr["chin"][1])
        s = fr.get("s")
        if s is None and fr.get("u"):
            s = math.hypot(float(fr["u"][0]), float(fr["u"][1]))
        s = float(s)
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    if not (s > 1.0):
        return None
    a = side * s
    y1 = cy + below * s
    return (nx - a / 2.0, y1 - a, nx + a / 2.0, y1)


def _inter(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _clip_to(r, W, H):
    return (max(0.0, r[0]), max(0.0, r[1]), min(float(W), r[2]), min(float(H), r[3]))


def png_size(path: Path) -> tuple | None:
    """(w, h) of a PNG from its header, without decoding it."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def film_size(path: Path):
    """(W, H) of a film, or None (no film or no reader)."""
    if not path.is_file():
        return None
    try:
        import cv2  # noqa: PLC0415
        cap = cv2.VideoCapture(str(path))
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        return (w, h) if w > 0 and h > 0 else None
    except Exception:  # noqa: BLE001
        return None


def track_scale(src_wh, film_wh) -> float:
    """The head track's pixels -> the film's: 1.0 when they agree; one uniform factor when the track was made on a scaled
    copy (an older library: Lila's tracks are 736x400 for 1296x704 films); Refused when the two do not scale alike."""
    if film_wh is None or tuple(film_wh) == tuple(src_wh):
        return 1.0
    sx, sy = film_wh[0] / float(src_wh[0]), film_wh[1] / float(src_wh[1])
    if abs(sx - sy) > 0.01 * max(sx, sy):
        raise Refused("the head track is %dx%d but its film is %dx%d, not one scale (x%.3f across, x%.3f down)"
                      % (src_wh[0], src_wh[1], film_wh[0], film_wh[1], sx, sy))
    return (sx + sy) / 2.0


def choose(lib: Path, loops: list, side: float = SIDE, below: float = BELOW_CHIN, margin: float = MARGIN,
           max_move: float = MAX_MOVE) -> dict:
    """The square and its report, or Refused."""
    per_loop, boxes, sizes, wh, skipped, scaled, mouths, faces = {}, [], [], None, [], [], [], []
    for stem in loops:
        p = lib / (stem + ".head.json")
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            skipped.append(stem)
            continue
        swh = d.get("src_wh")
        if not (isinstance(swh, list) and len(swh) == 2):
            raise Refused("%s has no picture size (src_wh) in its head track" % p.name)
        swh = (int(swh[0]), int(swh[1]))
        k = track_scale(swh, film_size(lib / (stem + ".mp4")))
        if k != 1.0:
            swh = film_size(lib / (stem + ".mp4"))
            scaled.append("%s: head track scaled x%.3f to its film's %dx%d" % (stem, k, swh[0], swh[1]))
        if wh is not None and swh != wh:
            raise Refused("the loops are different picture sizes (%dx%d and %dx%d): one square cannot fit both"
                          % (wh[0], wh[1], swh[0], swh[1]))
        wh = swh
        mine, none = [], 0
        for fr in d.get("frames") or []:
            mb = fr.get("mouth") if isinstance(fr, dict) else None
            if isinstance(mb, list) and len(mb) == 4:
                mouths.append(((float(mb[0]) + float(mb[2]) / 2.0) * k, (float(mb[1]) + float(mb[3]) / 2.0) * k, float(mb[2]) * k))
                try:
                    faces.append(float(fr["s"]) * k)    # her head size: matches the face width cheek to cheek (G-TEETH)
                except (KeyError, TypeError, ValueError):
                    pass
            sq = head_square(fr, side, below)
            if sq is None:
                none += 1
                continue
            mine.append(tuple(v * k for v in sq) if k != 1.0 else sq)
        per_loop[stem] = {"frames": len(mine) + none, "no_face": none, "boxes": mine}
        boxes += mine
        sizes += [b[2] - b[0] for b in mine]
    if not boxes:
        raise Refused("no frame of these loops has her face in its head track (%s)"
                      % (", ".join(loops) or "no loops") + ("; no head track for: " + ", ".join(skipped) if skipped
                                                            else ""))
    W, H = wh
    ux0, uy0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    ux1, uy1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    sizes.sort()
    head = sizes[len(sizes) // 2]
    need = max(ux1 - ux0, uy1 - uy0)
    move = need / head - 1.0
    if move > max_move:
        worst = max(per_loop.items(), key=lambda kv: (max(b[2] for b in kv[1]["boxes"]) - min(b[0] for b in kv[1]["boxes"])
                                                      + max(b[3] for b in kv[1]["boxes"]) - min(b[1] for b in kv[1]["boxes"]))
                    if kv[1]["boxes"] else 0)[0]
        raise Refused("her head moves too much for one square: across these loops it travels %d px across and %d px "
                      "up and down, so one square holding it would be %d px for a head of %d px, %d %% bigger (the "
                      "limit is %d %%; it moves most in %s). Name steadier loops with --loop, or raise --max-move."
                      % (round(ux1 - ux0 - head), round(uy1 - uy0 - head), round(need), round(head),
                         round(move * 100), round(max_move * 100), worst))
    a = need * (1.0 + 2.0 * margin)
    a = min(a, float(W), float(H))
    cx, cy = (ux0 + ux1) / 2.0, (uy0 + uy1) / 2.0
    x = min(max(cx - a / 2.0, 0.0), W - a)
    y = min(max(cy - a / 2.0, 0.0), H - a)
    box = [int(round(x)), int(round(y)), int(round(a)), int(round(a))]
    box[0] = min(max(box[0], 0), W - box[2])
    box[1] = min(max(box[1], 0), H - box[3])
    sq = (box[0], box[1], box[0] + box[2], box[1] + box[3])
    cover = {}
    for stem, v in per_loop.items():
        fr_cover = []
        for b in v["boxes"]:
            seen = _clip_to(b, W, H)              # the part of her head that is in the frame at all
            area = (seen[2] - seen[0]) * (seen[3] - seen[1])
            fr_cover.append(_inter(seen, sq) / area if area > 0 else 1.0)
        cover[stem] = {"frames": v["frames"], "no_face": v["no_face"],
                       "whole_head_in_square": sum(1 for c in fr_cover if c >= 0.999),
                       "least_held": round(min(fr_cover), 3) if fr_cover else None}
    # where her MOUTH sits in the square (the loops' median, as shares of the square): the measures read it from here,
    # never from fractions fitted on one face (the Lila dry run, 14:14: Crissa's fractions missed her mouth)
    mib = None
    if mouths:
        xs, ys, ws = sorted(m[0] for m in mouths), sorted(m[1] for m in mouths), sorted(m[2] for m in mouths)
        mib = [round((xs[len(xs) // 2] - box[0]) / box[2], 3), round((ys[len(ys) // 2] - box[1]) / box[3], 3),
               round(ws[len(ws) // 2] / box[2], 3)]
    face_mouth = None
    if mouths and faces:
        face_mouth = [sorted(m[0] for m in mouths)[len(mouths) // 2], sorted(m[1] for m in mouths)[len(mouths) // 2],
                      sorted(faces)[len(faces) // 2]]
    return {"head_box": box, "frame_wh": [W, H], "head_px": round(head), "move_pct": round(move * 100, 1),
            "coverage": cover, "no_head_track": skipped, "scaled": scaled, "mouth_in_box": mib, "face_mouth": face_mouth}


FACE_SHARE = 0.51            # G-TEETH: her face about half the square's width (230 of 448)
MOUTH_AT = (0.5, 0.65)       # her mouth centred across and 0.65 down (Crissa's desk box 0.68, the matrix still 0.69)
MOUTH_AT_TOL = 0.05


def face_square(got: dict, share: float = FACE_SHARE) -> tuple[list, list]:
    """THE CLOSER SQUARE (the face card's R8): her face at `share` of its width, her median mouth at MOUTH_AT, inside the
    frame. (box, mouth_in_box), or Refused when the frame cannot hold it with her mouth where it belongs."""
    fm = got.get("face_mouth")
    if not fm:
        raise Refused("the head tracks name no mouth or head size: the closer square cannot be placed")
    mx, my, face = fm
    side = face / float(share)
    W, H = got["frame_wh"]
    if side > min(W, H):
        raise Refused("her face is too big in the frame for a square with it at %.2f of its width (%d px)" % (share, side))
    x, y = mx - MOUTH_AT[0] * side, my - MOUTH_AT[1] * side
    cx, cy = min(max(x, 0.0), W - side), min(max(y, 0.0), H - side)
    if abs(cx - x) > MOUTH_AT_TOL * side or abs(cy - y) > MOUTH_AT_TOL * side:
        raise Refused("the closer square would leave the frame (her mouth would sit %.2f across, %.2f down)"
                      % ((mx - cx) / side, (my - cy) / side))
    box = [int(round(cx)), int(round(cy)), int(round(side)), int(round(side))]
    return box, [round((mx - box[0]) / box[2], 3), round((my - box[1]) / box[3], 3), round(fm[2] / box[2], 3)]


def write_box(lib: Path, rec: dict, replace: bool = False, now=time.time) -> Path:
    out = lib / OUT_NAME
    if out.exists():
        if not replace:
            raise Refused("%s is there already; --replace keeps it beside the new one and writes a fresh one" % out)
        old = lib / ("%s.before-%s" % (OUT_NAME, time.strftime("%Y%m%d-%H%M%S", time.localtime(now()))))
        os.replace(out, old)
    tmp = lib / (OUT_NAME + ".tmp")
    tmp.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, out)
    return out


def build(lib: Path, loops_named=None, still: str | None = None, side=SIDE, below=BELOW_CHIN, margin=MARGIN,
          max_move=MAX_MOVE, face_share: float | None = None) -> dict:
    if not lib.is_dir():
        raise Refused("there is no library folder at %s" % lib)
    loops, src = speaking_loops(lib, loops_named)
    if not loops:
        raise Refused("this library names no loop she speaks in (no library.json listen loop, no ready playlist); "
                      "name them with --loop")
    got = choose(lib, loops, side, below, margin, max_move)
    if face_share:
        # the closer square (G-TEETH): the drawn head lands with her face at half the picture's width; the whole-head
        # coverage report above is for today's square and no longer applies
        got["head_box"], got["mouth_in_box"] = face_square(got, face_share)
        got["closer_square"] = {"face_share": face_share, "mouth_at": list(MOUTH_AT)}
    name = still or "anchor.png"
    sp = (lib / name).resolve()
    if lib.resolve() not in sp.parents:
        raise Refused("the still must be a file inside the library (%s)" % name)
    wh = png_size(sp)
    if wh is None:
        raise Refused("the library has no still to draw from (%s is missing or not a PNG); name one with --still"
                      % name)
    if list(wh) != got["frame_wh"]:
        raise Refused("the still %s is %dx%d but the loops are %dx%d" % (name, wh[0], wh[1], *got["frame_wh"]))
    return {"head_box": got["head_box"], "frame_wh": got["frame_wh"], "still": name,
            "made_by": "scripts/flashhead-box.py", "made_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "loops": loops, "loops_from": src, "head_px": got["head_px"], "move_pct": got["move_pct"],
            "rule": {"side": side, "below_chin": below, "margin": margin, "max_move": max_move},
            "coverage": got["coverage"], "no_head_track": got["no_head_track"], "scaled": got.get("scaled") or [],
            "mouth_in_box": got.get("mouth_in_box"), **({"closer_square": got["closer_square"]} if got.get("closer_square") else {})}


def fit_still(lib: Path, run=None, env=None) -> str | None:
    """THE STILL FITTED TO THE FILM IT SITS ON (dd 11-25; scripts/flashhead-fit-still.py, in MediaPipe's environment): her
    still and every anchor scaled and moved so her face matches the film's (forehead-to-chin, nose). A still that cannot be
    read is refused: flashhead.json is set aside (flashhead.json.unfitted) so no drawn head starts from it. Its line, or None
    when switched off (HOUSE_FLASHHEAD_FIT_STILL=0: the still placed as given, as before 11-25)."""
    import subprocess  # noqa: PLC0415
    env = os.environ if env is None else env
    if str(env.get("HOUSE_FLASHHEAD_FIT_STILL", "1")).strip().lower() in ("0", "off", "false", "no"):
        return None
    # MediaPipe's python and face model are found the way the kit's other MediaPipe users find them: an env var, else the composer config's
    # tools (mediapipe_python, mediapipe_model); no machine path is written here.
    py = env.get("HOUSE_MEDIAPIPE_PYTHON") or ""
    model = env.get("HOUSE_MEDIAPIPE_MODEL") or ""
    if not py or not model:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
            import composer_config  # noqa: PLC0415
            py = py or composer_config.tool("mediapipe_python")
            model = model or composer_config.tool("mediapipe_model")
        except Exception:  # noqa: BLE001
            pass
    py = py or sys.executable
    child_env = dict(env, HOUSE_MEDIAPIPE_MODEL=model) if model else dict(env)
    r = (run or subprocess.run)([py, "-I", str(Path(__file__).resolve().parent / "flashhead-fit-still.py"), str(lib)],
                                capture_output=True, text=True, timeout=300, env=child_env)
    if r.returncode != 0:
        fj = lib / "flashhead.json"
        if fj.exists():
            fj.replace(lib / "flashhead.json.unfitted")
        raise Refused("the still could not be fitted to the film it sits on: %s"
                      % ((r.stderr or r.stdout or "").strip().splitlines() or ["no reason given"])[-1])
    return (r.stdout or "").strip()


def report(rec: dict) -> str:
    x, y, w, h = rec["head_box"]
    lines = ["square: x %d to %d, y %d to %d (%d px) on a %dx%d frame; still %s"
             % (x, x + w, y, y + h, w, rec["frame_wh"][0], rec["frame_wh"][1], rec["still"]),
             "her head is about %d px; across the loops it moves %s %% of that (%s)"
             % (rec["head_px"], rec["move_pct"], rec["loops_from"])]
    for stem, c in rec["coverage"].items():
        lines.append("  %s: %d frames, %d with no face, whole head in the square on %d, least held %s"
                     % (stem, c["frames"], c["no_face"], c["whole_head_in_square"], c["least_held"]))
    if rec.get("no_head_track"):
        lines.append("  left out (no head track): " + ", ".join(rec["no_head_track"]))
    for note in rec.get("scaled") or []:
        lines.append("  " + note)
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="write <library>/flashhead.json from the library's own head tracks")
    ap.add_argument("library")
    ap.add_argument("--loop", action="append", default=[])
    ap.add_argument("--still", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--side", type=float, default=SIDE)
    ap.add_argument("--below-chin", type=float, default=BELOW_CHIN)
    ap.add_argument("--margin", type=float, default=MARGIN)
    ap.add_argument("--max-move", type=float, default=MAX_MOVE)
    ap.add_argument("--face-share", type=float, default=0.0,
                    help="THE CLOSER SQUARE: size it so her face is this share of its width (G-TEETH: 0.51), her mouth at "
                         "0.65 down; refused when the frame cannot hold it. Default: today's whole-head square")
    a = ap.parse_args(argv)
    lib = Path(a.library).expanduser()
    try:
        rec = build(lib, a.loop or None, a.still or None, a.side, a.below_chin, a.margin, a.max_move,
                    a.face_share or None)
        print(report(rec))
        if a.dry_run:
            print("dry run: nothing written")
            return 0
        out = write_box(lib, rec, replace=a.replace)
        print("written: %s" % out)
        fit = fit_still(lib)
        if fit is not None:
            print(fit)
        return 0
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
