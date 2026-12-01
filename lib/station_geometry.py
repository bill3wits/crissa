"""THE STATION BY HER HEAD'S OWN GEOMETRY (crissa-75 for crissa-38 and the User, 2026-11-12: "the look is monstrous every one of them will
come back to us if we let those get through"; "even one frame is too many").

The painter's pitch fold hands a forward frame to the DESK row (and lifts a desk frame to the FORWARD row) by a tilt angle. On Crissa Mobile the typed
-9 handed forward heads to desk tiles whose jaw is far shorter than hers (forward-2 f186: a tile cut from up5-down at -13, nose->chin 0.350 of head
size, on her 0.437; the tile's chin 30 px above hers = the pinched 'chess' S). An angle cannot know what a tile's head looks like; her geometry can.

GEOMETRY = nose->chin / head size, minus K x lip aperture (K fitted on the library's own frames; the mouth's opening taken out). It holds to ~0.01 inside a
take and splits the library's takes into two stations (Mobile: forward takes and loops 0.40-0.44, desk takes 0.33-0.36). Per clip and frame (smoothed
over +-6 frames, so an expression does not flip it) one letter:
    F  her head is FORWARD geometry: only forward-row tiles fit it
    D  her head is DESK geometry: only desk-row tiles fit it
    B  between the two (within `amb` of the midpoint): both fit, the fold dial decides
    N  deeper than any desk tile (below the desk geometry by more than the gap's half): no tile fits, her filmed mouth
written to <library>/station-geometry.json by `scripts/station-geometry.py --library DIR --write` (the intake / the Store runner / library_standards --fix).
The conductor reads it after the fold decision (HOUSE_MOUTH_STATION_GEOMETRY, default ON; 0 = the fold as before): a desk tile is never pasted on an F
frame, a forward tile never on a D frame, an N frame keeps her filmed mouth."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

SCHEMA = "station-geometry/1"
SMOOTH = 6          # frames each side
AMB = 0.010         # the midpoint's both-fit band


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_MOUTH_STATION_GEOMETRY", "1")).strip().lower() not in ("0", "false", "off", "no")


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _head_lips(lib: Path, k: str):
    h = _read(lib / ("clip-%s.head.json" % k)) or {}
    lp = _read(lib / ("clip-%s.lips.json" % k)) or {}
    return h.get("frames") or [], lp.get("lip") or []


def _ratio(h) -> float | None:
    if isinstance(h, dict) and h.get("nose") and h.get("chin") and h.get("s"):
        return math.dist(h["nose"], h["chin"]) / float(h["s"])
    return None


def fit_k(lib: Path, keys) -> float:
    """K in nose->chin/s = c + K x lip, least squares over the library's frames (|yaw| <= 20)."""
    sx = sy = sxx = sxy = 0.0
    n = 0
    for k in keys:
        H, L = _head_lips(lib, k)
        for i, h in enumerate(H):
            r = _ratio(h)
            if r is None or i >= len(L) or L[i] is None or not h.get("pose") or abs(float(h["pose"][1])) > 20:
                continue
            x = float(L[i]); sx += x; sy += r; sxx += x * x; sxy += x * r; n += 1
    if n < 50 or (n * sxx - sx * sx) == 0:
        return 0.64
    return (n * sxy - sx * sy) / (n * sxx - sx * sx)


def series(lib: Path, k: str, K: float) -> list:
    H, L = _head_lips(lib, k)
    out = []
    for i, h in enumerate(H):
        r = _ratio(h)
        out.append(None if r is None or i >= len(L) or L[i] is None else r - K * float(L[i]))
    return out


def _median(v):
    v = sorted(x for x in v if x is not None)
    return v[len(v) // 2] if v else None


def build(lib, amb: float = AMB) -> dict:
    """The library's file: K, the two stations' geometry (from the takes whose tiles sit in each row of the library's playlists), the midpoint, and a
    letter per frame per clip."""
    lib = Path(lib)
    inv = (_read(lib / "inventory.json") or {}).get("clips") or {}
    keys = [k for k in inv if (lib / ("clip-%s.head.json" % k)).is_file()]
    K = fit_k(lib, keys)
    tiles = {e.get("tile"): e for e in ((_read(lib / "visemes/phoneme-map/map.json") or {}).get("entries") or []) if isinstance(e, dict)}
    row_takes = {"forward": set(), "desk": set()}
    for k in inv:
        pl = _read(lib / ("clip-%s.playlist.json" % k)) or {}
        for key, v in (pl.get("index") or {}).items():
            st = str(key).split("/")[0]
            if st not in row_takes:
                continue
            for t in (v if isinstance(v, list) else [v]):
                e = tiles.get(t)
                if e and e.get("clip"):
                    row_takes[st].add(str(e["clip"]))
    # a take whose tiles sit in BOTH rows (a forward-depth frame standing in a desk cell: Mobile's FV talk-map-1 #96, desk v2's talk-pause-soft) is
    # forward geometry by its own head; the desk station is measured on the takes that feed the desk row ONLY
    if row_takes["desk"] - row_takes["forward"]:
        row_takes["desk"] = row_takes["desk"] - row_takes["forward"]
    take_geo = {}
    for t in row_takes["forward"] | row_takes["desk"]:
        take_geo[t] = _median(series(lib, t, K))
    fwd = _median([take_geo[t] for t in row_takes["forward"] if take_geo.get(t) is not None])
    desk = _median([take_geo[t] for t in row_takes["desk"] if take_geo.get(t) is not None])
    out = {"schema": SCHEMA, "k_lip": round(K, 4), "forward_geo": fwd, "desk_geo": desk, "amb": amb, "smooth": SMOOTH,
           "forward_takes": {t: round(take_geo[t], 4) for t in sorted(row_takes["forward"]) if take_geo.get(t) is not None},
           "desk_takes": {t: round(take_geo[t], 4) for t in sorted(row_takes["desk"]) if take_geo.get(t) is not None}, "clips": {}}
    if fwd is None or desk is None or fwd <= desk:
        out["mid"] = None
        out["why"] = "one station only (or a desk row no shallower than the forward row): no letters, the fold decides alone"
        return out
    mid = (fwd + desk) / 2.0
    floor = desk - (fwd - desk) / 2.0
    out["mid"], out["floor"] = round(mid, 4), round(floor, 4)
    for k in keys:
        g = series(lib, k, K)
        s = []
        for i in range(len(g)):
            w = [x for x in g[max(0, i - SMOOTH): i + SMOOTH + 1] if x is not None]
            m = _median(w)
            s.append("N" if m is None else letter(m, mid, floor, amb))
        out["clips"][k] = "".join(s)
    return out


def letter(geo: float, mid: float, floor: float, amb: float = AMB) -> str:
    if geo < floor:
        return "N"
    if geo > mid + amb:
        return "F"
    if geo < mid - amb:
        return "D"
    return "B"


def write(lib, amb: float = AMB) -> Path:
    lib = Path(lib)
    d = build(lib, amb)
    p = lib / "station-geometry.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=0) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return p


def load(lib) -> dict | None:
    d = _read(Path(lib) / "station-geometry.json")
    return d if isinstance(d, dict) and d.get("schema") == SCHEMA else None


def at(d: dict | None, key: str, i: int) -> str | None:
    """The letter for (clip, frame), None when the library or the clip has none."""
    if not d:
        return None
    s = (d.get("clips") or {}).get(key)
    if not s:
        return None
    return s[min(max(int(i), 0), len(s) - 1)]


def resolve(letter_: str | None, target: str) -> str:
    """What the painter does with the station the fold chose (`target`: forward | desk): 'keep' (the fold's answer stands), 'forward' / 'desk' (switch to
    that row), or 'filmed' (her own mouth)."""
    if letter_ in (None, "B"):
        return "keep"
    if letter_ == "N":
        return "filmed"
    want = "forward" if letter_ == "F" else "desk"
    return "keep" if want == target else want
