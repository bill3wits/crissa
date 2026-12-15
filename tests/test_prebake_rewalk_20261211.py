"""b29 part E: THE TILE PRE-BAKE CHILD RE-WALKED EVERYTHING AT EVERY PLAYER START (measured 12-11 on the owner's Wall: 155,946
jobs, 0 written, over a core for about 14 processor-minutes, on a Wall that never shows tiles).
  (a) HOUSE_MOUTH_PREBAKE_PROBE (kill 0): in the build child a job whose finished patch is already on disk is skipped by one
      stat of its file (DiskTier.has), without reading or decoding it and without composing the frame; an empty store paints and
      writes exactly as before (same names, same bytes).
  (b) HOUSE_TILES_NEVER=1 (the setting; default 0 = a stock kit pre-bakes) with the drawn head: the whole-library walk does not
      start (the child itself stays: a played line still bakes, the drawn slot is already kept out of it by
      HOUSE_FLASHHEAD_PREFILL_NO_SLOT). Kill HOUSE_MOUTH_PREBAKE_NEVER_SKIPS_WALK=0 (the walk as before).
Model-free, no card, no port. Methods are lifted from scripts/house-conductor.py as written."""
from __future__ import annotations

import ast
import hashlib
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
FUNCS = {n.name: n for n in TREE.body if isinstance(n, ast.FunctionDef)}

import mouth_patch  # noqa: E402
import mouth_patch_disk  # noqa: E402


def _load(*names):
    ns = {"os": os}
    for n in TREE.body:
        tg = n.targets if isinstance(n, ast.Assign) else []
        if any(getattr(t, "id", "") in ("_PREBAKE_PROBE", "_TILES_NEVER", "_PREBAKE_NEVER_SKIPS_WALK") for t in tg):
            exec(compile(ast.Module([n], []), "c", "exec"), ns)  # noqa: S102
    for name in names:
        exec(compile(ast.Module([FUNCS[name]], []), "c", "exec"), ns)  # noqa: S102
    return ns


def _store(tmp_path, n=6):
    d = mouth_patch_disk.DiskTier("print-x", home=tmp_path, log=lambda m: None, env={"HOUSE_MOUTH_PATCH_DISK": "1"}, cfg={})
    d.dir.mkdir(parents=True, exist_ok=True)
    d.cap, d.used, d._sized = 1 << 30, 0, True
    keys = [hashlib.blake2b(b"k%d" % i, digest_size=10).digest() for i in range(n)]
    return d, keys


def _walk(d, keys, probe_fn):
    """The sweep's per-job order in the child: probe first (when on), else the take, else paint + put."""
    base = np.zeros((8, 8, 3), np.uint8)
    painted = 0
    for i, k in enumerate(keys):
        if probe_fn is not None and probe_fn(k):
            continue
        got = mouth_patch.take(k, base) if False else d.get(k)   # the take's disk half: a read and a decode
        if got is not None:
            continue
        out = base.copy()
        out[2:4, 2:4] = i + 1
        ent = mouth_patch.entry_of(base, out, {"i": i})
        d.put(k, ent)
        painted += 1
    return painted


def _files(d):
    return {str(p.relative_to(d.dir)): p.read_bytes() for p in sorted(d.dir.rglob("*.mpt"))}


def test_probe_skips_a_job_on_disk_without_reading_it(tmp_path):
    ns = _load("prebake_probe")
    d, keys = _store(tmp_path)
    p = lambda k: ns["prebake_probe"](k, d, on=True, child=True, verify=False)  # noqa: E731
    assert _walk(d, keys, p) == 6                     # an empty store: every job painted and written
    reads = d.stats["read"]
    assert _walk(d, keys, p) == 0                     # a warm store: nothing painted
    assert d.stats["read"] == reads                   # and nothing read or decoded (the old take read all 6)
    q = lambda k: None  # noqa: E731
    _walk(d, keys, None)
    assert d.stats["read"] == reads + 6               # the walk without the probe reads every one


def test_an_empty_store_gets_the_same_files_with_the_probe_on_or_off(tmp_path):
    ns = _load("prebake_probe")
    a, keys = _store(tmp_path / "a")
    b, _ = _store(tmp_path / "b")
    _walk(a, keys, lambda k: ns["prebake_probe"](k, a, on=True, child=True, verify=False))
    _walk(b, keys, lambda k: ns["prebake_probe"](k, b, on=False, child=True, verify=False))
    fa, fb = _files(a), _files(b)
    assert fa and fa == fb                            # same names, same bytes


def test_the_probe_is_the_childs_alone_and_never_with_verify(tmp_path):
    ns = _load("prebake_probe")
    d, keys = _store(tmp_path)
    _walk(d, keys, None)
    f = ns["prebake_probe"]
    assert f(keys[0], d, on=True, child=True, verify=False) is True
    assert f(keys[0], d, on=False, child=True, verify=False) is False      # the kill switch
    assert f(keys[0], d, on=True, child=False, verify=False) is False      # the player's own paint never probes
    assert f(keys[0], d, on=True, child=True, verify=True) is False        # HOUSE_MOUTH_PATCH_VERIFY paints every hit
    assert f(b"\x00" * 10, d, on=True, child=True, verify=False) is False  # not on disk
    assert f(keys[0], None, on=True, child=True, verify=False) is False


def test_kept_frame_probes_before_the_take_and_still_notes_the_index():
    fn = SRC.split("    def _kept_frame(self", 1)[1].split("\n    def ", 1)[0]
    probe = fn.index("prebake_probe(pk")
    assert probe < fn.index("mouth_patch.take(pk, base)")        # the take (a read and a decode) is not reached for a probed key
    assert fn.index("mouth_patch.disk.index_append(") > probe    # the index still notes the key
    assert fn.index("_PROBED") > 0 and 'stats["hit"]' in fn


def test_the_switches_and_their_defaults():
    for name, env, dflt in (("_PREBAKE_PROBE", "HOUSE_MOUTH_PREBAKE_PROBE", '"1"'), ("_TILES_NEVER", "HOUSE_TILES_NEVER", '"0"'),
                            ("_PREBAKE_NEVER_SKIPS_WALK", "HOUSE_MOUTH_PREBAKE_NEVER_SKIPS_WALK", '"1"')):
        line = next(l for l in SRC.splitlines() if l.startswith(name + " = "))
        assert env in line and dflt in line, line
    # underscore names: an uppercase plain global would join every patch key and orphan every store
    assert not any(n.isupper() and not n.startswith("_") and n in ("PREBAKE_PROBE", "TILES_NEVER") for n in
                   (t.id for s in TREE.body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)))


def test_the_walk_is_skipped_only_when_tiles_are_never_shown_with_the_drawn_head():
    ns = _load("prebake_walk_skipped")
    f = ns["prebake_walk_skipped"]
    assert f(never=True, honoured=True, mode="flashhead") is True
    assert f(never=False, honoured=True, mode="flashhead") is False       # a stock kit: tiles are the last fallback, it pre-bakes
    assert f(never=True, honoured=True, mode="off") is False              # tiles mode: the tiles ARE the mouth
    assert f(never=True, honoured=False, mode="flashhead") is False       # the kill switch
    assert ns["_TILES_NEVER"] is False                                    # default: nothing changes


def test_the_sweep_and_the_workers_use_it():
    fn = SRC.split("def mouth_patch_prefill_main() -> None:", 1)[1].split("\ndef ", 1)[0]
    assert "if prebake_walk_skipped():" in fn
    assert fn.index("if prebake_walk_skipped():") < fn.index("total = sum(totals.values())")
    setup = SRC.split("def mouth_patch_setup(ph) -> None:", 1)[1].split("\ndef ", 1)[0]
    assert "prebake_walk_skipped()" in setup                              # no sweep workers are started for a walk that is not made
