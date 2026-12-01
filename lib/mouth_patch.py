"""Finished mouth patches, kept: a repeated film frame x tile is copied, not painted (the User 2026-10-13, "lets get
there then"; and 2026-10-24, "every painted patch for each loop frame and tile could be built ahead": the disk tier,
lib/mouth_patch_disk, filled by the conductor's own build at install).

Every step of a paint is a pure function of the film frame, the tile, the map, the pin, the dials and the library's
files; the conductor builds the key from all of them (house-conductor.py Playhead._patch_key) and keeps only a paint
that read no state from the frame before (no dissolve, no turn, no seek mid-paint).

An entry is the region where the finished frame differs from the film frame (its bbox and those pixels), a blake2b of
the film frame's pixels there, and the paint's side record (what it leaves on the playhead for /v1/state). A hit is
used only when the film frame's pixels under the bbox hash the same, so a frame that is not the stored one is painted
as today. Copying the region back gives the frame byte for byte what the paint would have made (the tests, and
HOUSE_MOUTH_PATCH_VERIFY=1, which paints every hit as well and counts mismatches).

Measured 2026-10-13 on a close-up with a dissolve on: no gain (a quarter of passes eligible). 2026-10-24 on the v2 desk
bench with xfade 0: the same line six times went from 132 of 285 semiframes painted (composite p50 43.6 ms) to 303
with 5 skipped (p50 1.3 ms) once the pairs were kept; 885 verified hits, 0 mismatches.

Bytes-capped LRU (HOUSE_MOUTH_PATCH_MB, else config/mouth-patch.json `memory_mb`). On: HOUSE_MOUTH_PATCH_CACHE=1|0;
unset = on in a pack, off on the house (crissa_home.is_house).
"""
from __future__ import annotations

import collections
import hashlib
import os
import threading

import numpy as np

_lock = threading.Lock()
_store: collections.OrderedDict = collections.OrderedDict()
_bytes = [0]
stats = {"hit": 0, "miss": 0, "put": 0, "refused": 0, "verify_ok": 0, "verify_bad": 0, "evicted": 0, "disk_hit": 0,
         "unsafe": 0, "blend": 0}
disk = None            # the disk tier (lib/mouth_patch_disk.DiskTier), set by the conductor when it is on
disk_writes = False    # True only in the install's build: the glass reads the disk, its paint never writes it


def enabled(env=None) -> bool:
    env = os.environ if env is None else env
    raw = str(env.get("HOUSE_MOUTH_PATCH_CACHE", "")).strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return limit_bytes(env) > 0
    try:
        import crissa_home
        return (not crissa_home.is_house()) and limit_bytes(env) > 0
    except Exception:  # noqa: BLE001 - no state home to ask: today's paint
        return False


def verify_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_MOUTH_PATCH_VERIFY", "")).strip().lower() in ("1", "true", "yes", "on")


_CFG: list = []


def memory_mb_dial() -> float:
    """config/mouth-patch.json `memory_mb` (with the measurement that set it); 0 when the file is missing."""
    if not _CFG:
        from pathlib import Path
        import json
        try:
            _CFG.append(json.loads((Path(__file__).resolve().parents[1] / "config" / "mouth-patch.json").read_text(
                encoding="utf-8")))
        except (OSError, ValueError):
            _CFG.append({})
    try:
        return float(_CFG[0].get("memory_mb", 0.0))
    except (TypeError, ValueError):
        return 0.0


def limit_bytes(env=None) -> int:
    """The memory tier's cap: HOUSE_MOUTH_PATCH_MB, else the config's dial."""
    env = os.environ if env is None else env
    try:
        mb = float(env["HOUSE_MOUTH_PATCH_MB"]) if env.get("HOUSE_MOUTH_PATCH_MB") not in (None, "") else memory_mb_dial()
    except ValueError:
        mb = memory_mb_dial()
    return int(max(0.0, mb) * (1 << 20))


def digest(*parts) -> bytes:
    """A key from values: arrays by dtype, shape and bytes; dicts by sorted items; everything else by repr."""
    h = hashlib.blake2b(digest_size=20)

    def feed(v):
        if isinstance(v, np.ndarray):
            a = np.ascontiguousarray(v)
            h.update(b"A" + repr((a.dtype.str, a.shape)).encode())
            h.update(memoryview(a).cast("B"))
        elif isinstance(v, dict):
            h.update(b"D%d" % len(v))
            for k in sorted(v, key=repr):
                h.update(repr(k).encode())
                feed(v[k])
        elif isinstance(v, (list, tuple)):
            h.update(b"L%d" % len(v))
            for x in v:
                feed(x)
        elif isinstance(v, (np.floating, np.integer)):
            h.update(repr(v.item()).encode())
        else:
            h.update(b"R" + repr(v).encode())
    for p in parts:
        feed(p)
    return h.digest()


_CODE = []


# THE PAINTER'S MODULES (1c 2026-11-08: "hash only what paints"; measured: a peer's unrelated lib commit orphaned a 109-minute bake). The print hashes the conductor plus
# THESE lib modules: the import closure of the modules that make pixels (mouth_patch, mouth_pins, pose_mouth, poly_cache, head_frame, maps_ahead, fast_reduce). lib/conductor.py and lib/mouth_timing.py (which tile / when) are carried by the key's own parts (rel, class, cell, band, fold), not by the print. tests/test_mouth_patch_print_20261108.py recomputes the closure and fails if the painter imports a lib module outside this list. A pack's bake is valid for ONE
# print, and the pack carries that print. Kill HOUSE_MOUTH_PRINT_ALL=1 (every lib module, as before).
PAINT_SEEDS = ("mouth_patch", "mouth_pins", "pose_mouth", "poly_cache", "head_frame", "maps_ahead", "fast_reduce", "front3d")
# THE PAINT PRINT (crissa-77 for crissa-38, 2026-11-13: every bench kit swapped in threw away every baked mouth - twice in twelve
# hours - while the Wall stayed warm, because the print hashed the WHOLE conductor and a module list that included code that never makes a
# pixel). The print now hashes only the modules that make pixels (PAINT_MODULES), plus PAINT_EPOCH: an integer beside the paint path in the
# conductor that a deliberate pixel change bumps in the same commit. The conductor's own source is NOT hashed, so dark (default-off) code
# never orphans a bake; the cut proves the pixels did not move (scripts/paint-print-gate.py: the probe painted by the candidate kit and the
# previous one; probe changed and the epoch not bumped = the cut fails, the cells named).
PAINT_MODULES = ("avatar", "fast_reduce", "front3d", "head_frame", "head_frame_house", "maps_ahead", "maps_pack", "mouth_patch", "mouth_pins",
                 "mouth_playlist", "mouth_viseme", "poly_cache", "pose_mouth", "stamp_fast")
# REACHED BY THE PAINTER'S IMPORTS, NEVER A PIXEL: declared so the closure test still sees every module the paint path loads.
#   crissa_home / crissa_ports / crissa_net / crissa_egress: the state home, ports and the network (paths and addresses, not pixels);
#   crissa_agent_record: the worn agent's name;  crissa_espeak: phonemes for the schedule (which class, upstream of the key's own tile part).
PAINT_NONPIXEL = ("crissa_agent_record", "crissa_egress", "crissa_espeak", "crissa_home", "crissa_net", "crissa_ports")
# THE PAINT SLICE (crissa-77 for crissa-38, 2026-11-13: 1.0.21 cooled every bake on a kit swap because lib/avatar.py's roles() learned
# role POOLS - a walk choice, never a pixel). For a module named here the print hashes only its module-level statements (imports, constants;
# the docstring left out) and the NAMED functions, each from its first decorator to its last line: the paint path's whole reach into that module.
# tests/test_mouth_patch_print_20261108.py proves both ways that a named function calls no unnamed one of its module and that no paint module
# reaches the module by a name outside the slice. Kill HOUSE_MOUTH_PRINT_SLICE=0 (the whole file hashed again, as before this commit).
#   avatar: pose_mouth imports load + mouth_frac; head_frame calls _manifest_for (the library's frame) and head_geom; load reaches
#   avatars_dir + current_name. NOT hashed: roles, listen_loop, boot_loop, rest_loop (which clip plays, never how a mouth is painted).
#   mouth_viseme / mouth_playlist (38's order 11-13: the two most-edited paint modules, 32 and 24 commits since 10-14): every def the conductor,
#   lib/conductor.py and the other paint modules name, closed over the module's own defs and its module-level statements (a SUPERSET of the
#   paint path: the conductor's non-paint uses count too). PROVEN at runtime 11-13 (docs/checkpoints/paint-slice-20261113/): every function of
#   either module that ran in a bench or its bake child on the Mobile, desk and room shadows (forward, turned, bowed, down-turn, flourish, hub,
#   rest-open, held AH / MBP / R / OH) is inside. NOT hashed: the speller and the playlist builders (g2p, espeak, text_to_visemes, build_playlist,
#   merge / install / sync, intake crops, reports), run by house-speak, intake and the Composer shell: which CLASS a frame shows reaches the key as
#   its class part, as lib/mouth_timing's does (never hashed).
PAINT_SLICES = {
    "avatar": ("avatars_dir", "current_name", "load", "_manifest_for", "mouth_frac", "head_geom"),
    "mouth_viseme": ("_espeak_dir", "_v2", "class_index", "heir_of", "inherit_key", "is_inheriting", "load_class_index", "look_key",
                     "look_key_chain", "paint_chain", "pick_tile", "viseme_of", "viseme_short"),
    "mouth_playlist": ("_bin", "_pack_fold", "_report_refused", "_tries", "as_tiles", "bin_yaw", "cell_lookup", "downturn_row", "health", "how_hand",
                       "index_key", "is_protected_how", "load_playlist", "lookup", "note_span", "pick_series_tile", "pitch_fold", "pitch_fold_seek",
                       "playlist_path_for", "rest_open_is_pause", "rest_step", "same_shape", "semi_s", "series_approach", "series_budget_semis",
                       "series_index", "series_step_s", "station_lookup", "station_tiles", "tile_stems", "tile_take", "turn_band", "turn_lookup",
                       "viseme_lead_ms", "viseme_lead_s"),
}
# The sources whose reach into a sliced module the slice must cover (the test closes over them): the conductor, lib/conductor.py, every paint module.
SLICE_ROOTS = ("scripts/house-conductor.py", "lib/conductor.py")
# Named by a ROOT (lib/conductor.Graph: which clip plays next) and by no paint module, so outside the slice on purpose: a clip is the key's take part.
SLICE_NOT_PAINT = {"avatar": ("boot_loop", "listen_loop", "rest_loop", "roles")}


def slice_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_MOUTH_PRINT_SLICE", "1")).strip().lower() not in ("0", "false", "off", "no")


def slice_source(text: str, names) -> bytes:
    """The paint slice of one module's source: its module-level statements (no docstring, no def or class) and the named functions, in file
    order, verbatim. A named function that is missing writes a marker, so a rename moves the print."""
    import ast
    lines = text.splitlines(keepends=True)
    tree = ast.parse(text)
    want, kept, seen = set(names), [], set()
    for i, node in enumerate(tree.body):
        if i == 0 and isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) and isinstance(node.value.value, str):
            continue                                                       # the module docstring
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name not in want:
                continue
            seen.add(node.name)
        start = min([d.lineno for d in getattr(node, "decorator_list", [])] + [node.lineno])
        kept.append("".join(lines[start - 1:node.end_lineno]))
    kept += ["# missing: %s\n" % n for n in sorted(want - seen)]
    return "".join(kept).encode()


# Today's print, kept for the kill switch HOUSE_MOUTH_PRINT=code (byte for byte the print before 2026-11-13).
PAINT_MODULES_CODE = ("avatar", "fast_reduce", "head_frame", "head_frame_house", "maps_ahead", "maps_pack", "mouth_patch", "mouth_pins", "mouth_playlist",
                      "mouth_viseme", "poly_cache", "pose_mouth", "stamp_fast", "crissa_agent_record", "crissa_egress", "crissa_espeak", "crissa_home",
                      "crissa_net", "crissa_ports")


def print_mode(env=None) -> str:
    """'paint' (default) | 'code' (the conductor + the old list, as before 2026-11-13) | 'all' (HOUSE_MOUTH_PRINT_ALL: every lib module)."""
    e = os.environ if env is None else env
    if str(e.get("HOUSE_MOUTH_PRINT_ALL", "")).strip().lower() in ("1", "true", "on", "yes"):
        return "all"
    m = str(e.get("HOUSE_MOUTH_PRINT", "paint")).strip().lower()
    return m if m in ("paint", "code") else "paint"


def paint_epoch(conductor_text: str) -> int:
    """The conductor's PAINT_EPOCH (an integer at the start of a line); 0 when it carries none."""
    import re
    m = re.search(r"^PAINT_EPOCH\s*=\s*(\d+)", conductor_text, re.M)
    return int(m.group(1)) if m else 0


def code_print() -> str:
    """The code that paints, as one print (HOUSE_MOUTH_PRINT, see print_mode): by default the PAINT_MODULES sources + the conductor's
    PAINT_EPOCH + numpy's and OpenCV's versions; a kept patch from other painting code is never served (the disk tier names its folder by
    it, and every entry's key carries it)."""
    if not _CODE:
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        h = hashlib.blake2b(digest_size=10)
        mode = print_mode()
        conductor = root / "scripts" / "house-conductor.py"
        if mode == "all":
            files = [conductor] + sorted((root / "lib").rglob("*.py"))          # the old print: every lib module (any unrelated edit orphans a bake)
        elif mode == "code":
            files = [conductor] + [root / "lib" / (m + ".py") for m in PAINT_MODULES_CODE]   # before 2026-11-13, byte for byte
        else:
            files = [root / "lib" / (m + ".py") for m in PAINT_MODULES]        # the paint print: no conductor source
            try:
                h.update(b"paint-print/1\0epoch=%d\0" % paint_epoch(conductor.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                h.update(b"paint-print/1\0epoch=0\0")
        sliced = mode == "paint" and slice_on()
        if sliced:
            h.update(b"paint-slice/1\0")          # a sliced print never equals a whole-file one
        for f in files:
            try:
                body = f.read_bytes()
                if sliced and f.parent.name == "lib" and f.stem in PAINT_SLICES:
                    body = b"slice\0" + slice_source(body.decode("utf-8"), PAINT_SLICES[f.stem])
                h.update(str(f.relative_to(root)).encode() + b"\0" + body)
            except OSError:
                pass
        try:
            import cv2
            h.update(cv2.__version__.encode())
        except Exception:  # noqa: BLE001
            pass
        h.update(np.__version__.encode())
        _CODE.append(h.hexdigest())
    return _CODE[0]


_BOX_HINT = os.environ.get("HOUSE_MOUTH_BLEND_BOX", "1").strip().lower() not in ("0", "false", "off", "no")   # kill: the full-frame scan
_UNKNOWN = object()
_recent: list = []            # (frame array, its differing bbox or None): the last few take() returned, found by identity


def _note_box(out, base, bbox) -> None:
    with _lock:
        _recent.append((out, base, bbox))
        del _recent[:-6]


def _box_of(frame, base):
    """The differing bbox of a frame take() returned on THIS film frame (None = it equals the film), else _UNKNOWN."""
    if frame is base:
        return None
    with _lock:
        for o, b, bb in reversed(_recent):
            if o is frame:
                return bb if b is base else _UNKNOWN
    return _UNKNOWN


def lerp_frames(base: np.ndarray, f0: np.ndarray, f1: np.ndarray, t: float) -> np.ndarray:
    """The dissolve from two finished frames (2026-10-25): where either differs from the film frame, the pixel is
    (1-t) f0 + t f1, rounded; everywhere else the film frame, untouched. This IS the live dissolve's picture: the
    premultiplied mix (pose_mouth.xfade_mix) stamped alpha-over gives base(1-a0(1-t)-a1 t) + w0 a0 (1-t) + w1 a1 t
    = (1-t)(base(1-a0) + w0 a0) + t(base(1-a1) + w1 a1). Only the union box of the two patches is touched."""
    t = float(min(1.0, max(0.0, t)))
    if t <= 0.0:
        return f0
    if t >= 1.0:
        return f1
    if _BOX_HINT:
        # THE BOXES ARE KNOWN (engine at 48 step 2, measured 14 ms of a dissolve pass: two full-frame != scans and an any() each): take() noted
        # the differing bbox of the frame it returned, and the union of the two is the box this scan would have found. Same bytes.
        b0, b1 = _box_of(f0, base), _box_of(f1, base)
        if b0 is not _UNKNOWN and b1 is not _UNKNOWN:
            bs = [b for b in (b0, b1) if b is not None]
            if not bs:
                return base
            y0 = min(b[0] for b in bs); y1 = max(b[1] for b in bs); x0 = min(b[2] for b in bs); x1 = max(b[3] for b in bs)
            out = base.copy()
            mixed = (f0[y0:y1, x0:x1].astype(np.float32) * (1.0 - t) + f1[y0:y1, x0:x1].astype(np.float32) * t)
            out[y0:y1, x0:x1] = np.clip(np.rint(mixed), 0, 255).astype(base.dtype)
            stats["blend"] += 1
            return out
    d = (f0 != base).any(axis=2) | (f1 != base).any(axis=2) if base.ndim == 3 else ((f0 != base) | (f1 != base))
    rows = np.flatnonzero(d.any(axis=1))
    if rows.size == 0:
        return base
    cols = np.flatnonzero(d.any(axis=0))
    y0, y1, x0, x1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    out = base.copy()
    mixed = (f0[y0:y1, x0:x1].astype(np.float32) * (1.0 - t) + f1[y0:y1, x0:x1].astype(np.float32) * t)
    out[y0:y1, x0:x1] = np.clip(np.rint(mixed), 0, 255).astype(base.dtype)
    stats["blend"] += 1
    return out


def _base_digest(base: np.ndarray, bbox) -> bytes:
    y0, y1, x0, x1 = bbox
    return hashlib.blake2b(np.ascontiguousarray(base[y0:y1, x0:x1]).tobytes(), digest_size=16).digest()


def take(key: bytes, base: np.ndarray):
    """(the finished frame for `key` on this film frame, the paint's side record), or None (a miss: paint as today)."""
    with _lock:
        ent = _store.get(key)
        if ent is not None:
            _store.move_to_end(key)
            if key in _pf_origin:
                # A DISK HIT IS A DISK HIT (crissa-75 2026-11-13 night, found with crissa-77: the prefetch thread reads the disk into memory
                # ahead of the paint, so every disk-served frame counted as a memory hit and disk_hit read 0 on his bench while it served the bakes)
                _pf_origin.discard(key)
                stats["disk_hit"] += 1
    if ent is None and disk is not None:
        ent = disk.get(key)
        if ent is not None:
            stats["disk_hit"] += 1
            _keep(key, ent)
    if ent is None:
        stats["miss"] += 1
        return None
    bbox, bdig, roi, side = ent
    if bbox is not None and _base_digest(base, bbox) != bdig:
        stats["refused"] += 1
        return None
    out = base.copy()
    if bbox is not None:
        y0, y1, x0, x1 = bbox
        out[y0:y1, x0:x1] = roi
    stats["hit"] += 1
    _note_box(out, base, tuple(int(v) for v in bbox) if bbox is not None else None)
    return out, side


def entry_of(base: np.ndarray, out: np.ndarray, side=None):
    """What a paint made on this film frame, as an entry: (bbox, film digest there, the pixels, the side record)."""
    if out is None or base is None or out.shape != base.shape or out.dtype != base.dtype:
        return None
    rc = None
    if out.dtype == np.uint8 and out.ndim in (2, 3):
        import poly_cache as _pc
        if _pc.fast_nz_on():                       # HOUSE_FAST_NZ: the rows / columns that differ, by cv2.compare + reduce (the same box, no per-pixel mask)
            import cv2
            H, W = out.shape[:2]
            m = cv2.compare(np.ascontiguousarray(out).reshape(H, -1), np.ascontiguousarray(base).reshape(H, -1), cv2.CMP_NE)
            rc = (cv2.reduce(m, 1, cv2.REDUCE_MAX).ravel() != 0, cv2.reduce(m, 0, cv2.REDUCE_MAX).ravel().reshape(W, -1).max(axis=1) != 0)
    if rc is not None:
        ys = np.flatnonzero(rc[0])
        xs = np.flatnonzero(rc[1])
    else:
        diff = out != base
        if diff.ndim == 3:
            diff = diff.any(axis=2)
        ys = np.flatnonzero(diff.any(axis=1))
        xs = np.flatnonzero(diff.any(axis=0)) if ys.size else ys
    if ys.size == 0:
        return (None, b"", None, side)
    bbox = (int(ys[0]), int(ys[-1]) + 1, int(xs[0]), int(xs[-1]) + 1)
    roi = np.ascontiguousarray(out[bbox[0]:bbox[1], bbox[2]:bbox[3]]).copy()
    return (bbox, _base_digest(base, bbox), roi, side)


def put(key: bytes, base: np.ndarray, out: np.ndarray, side=None) -> None:
    """Keep what this paint made on this film frame (memory, and the disk tier when it is on)."""
    ent = entry_of(base, out, side)
    if ent is None:
        return
    _keep(key, ent)
    if disk is not None and disk_writes:
        disk.put(key, ent)


# PREFETCH (engine at 48 step 3, 1c 2026-11-08: "no disk read or decode ever lands in a pass"): the keys of the next frames, learned by the build (disk.index_get), are read and
# decoded by one background thread into the memory store before the paint reaches them. Kill HOUSE_MOUTH_PATCH_PREFETCH=0.
import queue as _queue

_pf_q: "_queue.Queue" = _queue.Queue(maxsize=1024)
_pf_inflight: set = set()
_pf_origin: set = set()       # keys the prefetch brought from the disk and the paint has not taken yet (counted as disk_hit when taken)
_pf_thread: list = []


def prefetch_enabled() -> bool:
    return os.environ.get("HOUSE_MOUTH_PATCH_PREFETCH", "1").strip().lower() not in ("0", "false", "no", "off")


def prefetch(keys) -> int:
    """Queue keys for the background read; returns how many were new. Never blocks, never raises."""
    if disk is None or disk_writes or not prefetch_enabled() or limit_bytes() <= 0:
        return 0
    if not _pf_thread:
        with _lock:
            if not _pf_thread:
                t = threading.Thread(target=_pf_worker, daemon=True, name="patch-prefetch")
                _pf_thread.append(t)
                t.start()
    n = 0
    for k in keys:
        if k in _store or k in _pf_inflight:
            continue
        try:
            _pf_q.put_nowait(k)
            _pf_inflight.add(k)
            n += 1
        except _queue.Full:
            break
    return n


def _pf_worker() -> None:
    while True:
        k = _pf_q.get()
        try:
            if k not in _store and disk is not None:
                ent = disk.get(k)
                if ent is not None:
                    _keep(k, ent)
                    with _lock:
                        _pf_origin.add(k)
                        if len(_pf_origin) > 65536:
                            _pf_origin.clear()
                    stats["prefetched"] = stats.get("prefetched", 0) + 1
        except Exception:  # noqa: BLE001 - the prefetch never costs a paint anything
            pass
        finally:
            _pf_inflight.discard(k)


def _keep(key: bytes, ent) -> None:
    cap = limit_bytes()
    size = _size(ent)
    if cap <= 0 or size > cap:
        return
    with _lock:
        old = _store.pop(key, None)
        if old is not None:
            _bytes[0] -= _size(old)
        _store[key] = ent
        _bytes[0] += size
        stats["put"] += 1
        while _bytes[0] > cap and _store:
            _k, gone = _store.popitem(last=False)
            _bytes[0] -= _size(gone)
            stats["evicted"] += 1


def _size(ent) -> int:
    roi = ent[2]
    return (roi.nbytes + 128) if roi is not None else 64


def clear() -> None:
    with _lock:
        _store.clear()
        _bytes[0] = 0


def state() -> dict:
    with _lock:
        n, b = len(_store), _bytes[0]
    return dict(stats, entries=n, mb=round(b / 1e6, 1), limit_mb=round(limit_bytes() / 1e6, 1),
                on=enabled(), verify=verify_on(), disk=(disk.state() if disk is not None else None))
