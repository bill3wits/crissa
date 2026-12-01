#!/usr/bin/env python3
"""fit-scan.py --library DIR [--json OUT]: THE PINCHED / STRETCHED-MOUTH SCAN (crissa-75 for crissa-38 and the User 2026-11-12: "the look is
monstrous ... even one frame is too many"). For every frame the painter can paint (a talking take's scheduled shapes; every frame of a loop), it
simulates the painter's row choice - the clip's bin, the pitch fold / the lift on the raw tilt with the library's own fold dial (turn-fill.env) and its
hysteresis - and compares the row with the frame's station letter (lib/station_geometry, <library>/station-geometry.json):
    SHORT  a DESK tile on a head of FORWARD geometry (letter F): the tile's jaw ends above hers - forward-2 f186 at the typed -9
    LONG   a FORWARD tile on a head of DESK geometry (letter D): the tile's jaw hangs below hers
    NONE   a frame no row fits (letter N): her filmed mouth by rule (b), reported
Reported twice: with rule (b) OFF (what the fold alone does) and ON (the conductor corrects the row by the letter: must read ZERO short / long).
Also: the fold's status (turn-fill.env carries "fold-status: measured-<date>" or "ruled-<date>"; a bare typed value FAILS, MP 6.0 rule 25 B2) and the
linger at the fold (frames within 1.5 deg and the longest run; the limit 6 frames FAILS a newly intaken take, is REPORTED for one already in, B3).
Profile / turned bins and frames past the yaw hand-off go by the turn path and are counted apart. Exit 1 when any ON flag, a typed fold, or (with
--new-takes) a new take over the linger limit."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import station_geometry as SG  # noqa: E402

LINGER_DEG = 1.5
LINGER_RUN = 6


def env_file(lib: Path) -> tuple[dict, str]:
    out, raw = {}, ""
    p = lib / "turn-fill.env"
    if p.is_file():
        raw = p.read_text(encoding="utf-8")
        for ln in raw.splitlines():
            k, eq, v = ln.strip().partition("=")
            if eq and not k.startswith("#"):
                out[k.strip()] = v.strip()
    return out, raw


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", required=True); ap.add_argument("--json"); ap.add_argument("--new-takes", default="", help="comma keys intaken in this order (linger FAILS them)")
    a = ap.parse_args()
    lib = Path(a.library)
    E, raw = env_file(lib)
    fin = float(E.get("HOUSE_PITCH_FOLD_IN", "-13")); fout = float(E.get("HOUSE_PITCH_FOLD_OUT", "-13"))
    fmax = float(E.get("HOUSE_TURN_FRONT_MAX", "27"))
    m = re.search(r"fold-status:\s*(measured|ruled)-(\d{8})", raw)
    fold_status = ("%s-%s" % m.groups()) if m else ("default (no fold dial)" if "HOUSE_PITCH_FOLD_IN" not in E else "TYPED")
    sg = SG.load(lib)
    if sg is None:
        print("NO station-geometry.json in %s: write it with scripts/station-geometry.py --library %s --write" % (lib, lib))
        return 1
    inv = json.loads((lib / "inventory.json").read_text()).get("clips") or {}
    new = {k for k in a.new_takes.split(",") if k}
    rep = {"library": str(lib), "fold": [fin, fout], "fold_status": fold_status, "clips": {}, "flags_off": [], "flags_on": [], "none": [], "linger": {}}
    for k, r in sorted(inv.items()):
        p = lib / ("clip-%s.playlist.json" % k)
        if not p.is_file():
            continue
        pl = json.loads(p.read_text())
        frames = pl.get("frames") or []
        if not frames or not (pl.get("index") or {}):
            continue
        tp = lib / ("clip-%s.tilt.json" % k)
        tilt = (json.loads(tp.read_text()).get("pitch") if tp.is_file() else None) or [x.get("pitch") if isinstance(x, dict) else None for x in frames]
        sp = lib / "visemes" / ("clip-%s.sched.json" % k)
        painted = None
        if sp.is_file():
            painted = {int(x["f"]) for x in (json.loads(sp.read_text()).get("semis") or []) if x.get("k") not in (None, "rest") and x.get("f") is not None}
        folded, c = False, {"painted": 0, "short_off": 0, "long_off": 0, "short_on": 0, "long_on": 0, "none": 0, "turn_path": 0}
        for f, fr in enumerate(frames):
            if not isinstance(fr, dict):
                continue
            pt = tilt[f] if f < len(tilt) else None
            if pt is not None:
                folded = (float(pt) < fout) if folded else (float(pt) < fin)
            if painted is not None and f not in painted:
                continue
            pb = str(fr.get("pitch_bin") or "forward")
            if pb not in ("forward", "desk") or (fr.get("yaw") is not None and abs(float(fr["yaw"])) > fmax):
                c["turn_path"] += 1; continue
            c["painted"] += 1
            row = ("desk" if folded else "forward") if pb == "forward" else ("desk" if folded else "forward")
            lt = SG.at(sg, k, f)
            side = "short" if (lt == "F" and row == "desk") else ("long" if (lt == "D" and row == "forward") else None)
            if side:
                c[side + "_off"] += 1
                rep["flags_off"].append({"clip": k, "f": f, "side": side, "row": row, "letter": lt, "tilt": pt})
            act = SG.resolve(lt, row)
            if act == "filmed":
                c["none"] += 1; rep["none"].append({"clip": k, "f": f}); continue
            row_on = row if act == "keep" else act
            side_on = "short" if (lt == "F" and row_on == "desk") else ("long" if (lt == "D" and row_on == "forward") else None)
            if side_on:
                c[side_on + "_on"] += 1
                rep["flags_on"].append({"clip": k, "f": f, "side": side_on})
        # linger at the fold
        near = [i for i, x in enumerate(tilt) if x is not None and abs(float(x) - fin) <= LINGER_DEG]
        run = best = 0; last = None
        for i in near:
            run = run + 1 if last is not None and i == last + 1 else 1; best = max(best, run); last = i
        rep["linger"][k] = {"frames": len(near), "run": best, "over": best > LINGER_RUN, "new": k in new}
        rep["clips"][k] = c
    fail_fold = fold_status == "TYPED"
    fail_on = bool(rep["flags_on"])
    fail_linger = [k for k, v in rep["linger"].items() if v["over"] and v["new"]]
    rep["fail"] = {"typed_fold": fail_fold, "flags_on": len(rep["flags_on"]), "new_takes_lingering": fail_linger}
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1))
    print("library %s  fold %s / %s  status %s  stations F %s / D %s (mid %s)" % (lib, fin, fout, fold_status, sg.get("forward_geo") and round(sg["forward_geo"], 3),
                                                                             sg.get("desk_geo") and round(sg["desk_geo"], 3), sg.get("mid")))
    for k, c in rep["clips"].items():
        if c["short_off"] or c["long_off"] or c["none"] or c["short_on"] or c["long_on"]:
            print("  %-40s painted %4d  OFF short %3d long %3d | ON short %d long %d | filmed (N) %d" % (k, c["painted"], c["short_off"], c["long_off"], c["short_on"], c["long_on"], c["none"]))
    lg = {k: v for k, v in rep["linger"].items() if v["over"]}
    print("  linger over %d frames at the fold: %s" % (LINGER_RUN, ", ".join("%s run %d%s" % (k, v["run"], " (NEW: FAIL)" if v["new"] else "") for k, v in lg.items()) or "none"))
    print("OFF flags %d | ON flags %d | filmed by rule %d | typed fold %s | new takes lingering %s" % (len(rep["flags_off"]), len(rep["flags_on"]), len(rep["none"]), fail_fold, fail_linger))
    return 1 if (fail_fold or fail_on or fail_linger) else 0


if __name__ == "__main__":
    raise SystemExit(main())
