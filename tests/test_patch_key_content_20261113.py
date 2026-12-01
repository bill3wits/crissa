"""KEYED BY CONTENT, NEVER BY A FILE'S TIME (house-rails-75 2026-11-13 night, for 38: his 22:27 cuts save made every bake before it unservable).
A baked mouth's key reads each library file by what is IN it (_file_digest), the lock by the dial values a paint reads (_lock_paint_digest),
mouth-turn.json only through its parsed content (turn_cfg), and never the timing dials. Kill HOUSE_MOUTH_PATCH_CONTENT_KEY=0."""
import ast
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()


def _fns(*names):
    tree = ast.parse(SRC)
    want = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    g = {"json": json, "Path": Path, "_FILE_DIGESTS": {},
         "_LOCK_NOT_PAINT": ("locked", "by", "at", "history", "note", "sheet_lead_ms", "min_hold", "tempo", "buffer")}
    exec(compile(ast.Module(body=want, type_ignores=[]), "house-conductor.py", "exec"), g)       # noqa: S102 - our own source
    return g


def test_a_rewrite_with_the_same_bytes_keeps_the_digest(tmp_path):
    g = _fns("_file_digest")
    f = tmp_path / "clip-x.playlist.json"
    f.write_text('{"index": {}}')
    a = g["_file_digest"](f)
    time.sleep(0.01); f.write_text('{"index": {}}'); os.utime(f, None)
    assert g["_file_digest"](f) == a                          # a new mtime, the same content: the same key
    f.write_text('{"index": {"desk/0/AH": "t"}}')
    assert g["_file_digest"](f) != a
    assert g["_file_digest"](tmp_path / "none") == "-"


def test_the_lock_by_the_values_a_paint_reads(tmp_path):
    g = _fns("_lock_paint_digest")
    f = tmp_path / "mouth-dials.json"
    f.write_text(json.dumps({"nose_u": 0, "hole": "arch", "locked": "2026-11-12T14:57:47", "by": "user", "min_hold": 2}))
    a = g["_lock_paint_digest"](f)
    f.write_text(json.dumps({"hole": "arch", "nose_u": 0, "locked": "2026-11-13T22:27:00", "by": "him", "min_hold": 5, "tempo": 1.1}))
    assert g["_lock_paint_digest"](f) == a                    # a save that changes no paint value: the same key
    f.write_text(json.dumps({"nose_u": 1, "hole": "arch"}))
    assert g["_lock_paint_digest"](f) != a                    # a paint dial moved: re-keyed


def test_the_epoch_and_the_dials_part_are_wired():
    ep = SRC[SRC.index("    def _patch_epoch(self, rel: str):"):][:4000]
    assert "if PATCH_CONTENT_KEY:" in ep and 'out.append((f.name, _file_digest(f)))' in ep and '_lock_paint_digest(bd / "mouth-dials.json")' in ep
    content_branch = ep[ep.index("if PATCH_CONTENT_KEY:"):ep.index("        else:")]
    assert '"mouth-turn.json"' not in content_branch           # its parsed content is the key's turn_cfg part already
    assert "not (PATCH_CONTENT_KEY and (k in _PATCH_TIMING_DIALS or _patch_address(k, v)))" in SRC
    assert '("content" if PATCH_CONTENT_KEY else self._loop_ver())' in SRC
    for d in ("MOUTH_SHEET_LEAD_MS", "MOUTH_MIN_HOLD", "MOUTH_TEMPO", "W2L_MISSES"):
        assert '"%s"' % d in SRC[SRC.index("_PATCH_TIMING_DIALS = ("):SRC.index("_LOCK_NOT_PAINT = (")]


def test_where_a_bench_listens_is_not_in_the_key():
    """measured with 77's keydump: two benches of one kit on one library differed ONLY by PORT and MOUTH_URL; a bake from another port never served"""
    g = _fns("_patch_address")
    a = g["_patch_address"]
    assert a("PORT", 8174) and a("MOUTH_URL", "http://127.0.0.1:8174/v1/mouth") and a("WALL_CONDUCTOR", "http://127.0.0.1:8100")
    assert not a("MOUTH_WARP", "cheeks-tri") and not a("MOUTH_NOSE_U", 0.0) and not a("MOUTH_PIN", "nose-pixel")
    assert "_patch_address(k, v)" in SRC


def test_a_prefetched_disk_entry_counts_as_a_disk_hit():
    import sys
    import numpy as np
    sys.path.insert(0, str(ROOT / "lib"))
    import mouth_patch as M
    base = np.zeros((8, 8, 3), np.uint8)
    out = base.copy(); out[2:4, 2:4] = 200
    ent = M.entry_of(base, out, {})
    k = b"k-prefetched-test"
    d0 = M.stats["disk_hit"]
    M._keep(k, ent)
    M._pf_origin.add(k)                       # what the prefetch thread records when it brings an entry from the disk
    assert M.take(k, base) is not None and M.stats["disk_hit"] == d0 + 1
    assert M.take(k, base) is not None and M.stats["disk_hit"] == d0 + 1   # counted once: the second take is a memory hit
