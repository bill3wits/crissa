#!/usr/bin/env python3
"""station-geometry.py --library DIR [--write] [--amb 0.01]: the library's per-frame station by her head's own geometry (lib/station_geometry.py).
Dry by default (prints the two stations, the midpoint and the letter counts per clip); --write writes <library>/station-geometry.json."""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import station_geometry as SG

ap = argparse.ArgumentParser(); ap.add_argument("--library", required=True); ap.add_argument("--write", action="store_true"); ap.add_argument("--amb", type=float, default=SG.AMB)
a = ap.parse_args()
d = SG.build(Path(a.library), a.amb)
print("K %.3f  forward %s  desk %s  mid %s  floor %s" % (d["k_lip"], d["forward_geo"] and round(d["forward_geo"], 3), d["desk_geo"] and round(d["desk_geo"], 3), d.get("mid"), d.get("floor")))
print("forward-row takes", d["forward_takes"]); print("desk-row takes", d["desk_takes"])
for k, s in sorted(d["clips"].items()):
    c = {x: s.count(x) for x in "FDBN" if s.count(x)}
    print("  %-40s %s" % (k, c))
if a.write:
    print("written", SG.write(Path(a.library), a.amb))
