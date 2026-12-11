"""Engine at 48 step 3: the patch key by EFFECT, the prefetch and the index (1c 2026-11-08)."""
from _patch_not_dials import not_dials_text  # the tuple read as Python (f9 11-24)
import ast
import sys
import textwrap
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import mouth_patch  # noqa: E402
import mouth_patch_disk as D  # noqa: E402

SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)

# EVERY function of the conductor that reads the class or the cell, and WHY it is safe under the key by effect. A new reader fails this test: add it to
# Playhead._class_effects (as a value) or here (as a label / debug / an upstream tile pick), with its reason.
READERS = {
    "__init__": "state init", "play": "state reset on entry", "_composite": "the class/cell are SET here (tile pick upstream of the key: rel)",
    "_kept_frame": "trace line + build index", "_kept_frame_as": "puts the outgoing tile's own class/cell back for its key", "_paste_head_kept": "dissolve state label",
    "_patch_key": "builds the key (the class by value when KEY_BY_EFFECT)", "_class_effects": "THE VALUE TUPLE",
    "_cheeks_maps": "class_scale_of(class) = effects[0]; the class as a cache LABEL only", "_dental_paste_maps": "label only: dental maps do not depend on the viseme",
    "_paste_head": "class_scale_of = effects[0]; live_lookup ignores the class (poly_cache.choose_path); diamond viseme = effects[-1]; cell in debug dicts",
    "_bend_on": "cell's library part = effects[1]", "_level_reading": "cell's library part = effects[1]", "_rest_open_k": "rest-open flag = effects[2]",
    "_lips_and_pins": "debug label", "_front_cap": "front tile of the class = effects[4]", "_tri_tile": "turn_source(band, class) = effects[5]",
    "_tri_landing_build": "cell's library part = effects[1]; pin rows = effects[3]; debug dicts", "_tri_sig": "the turn landing cache's own signature",
    "_triad_frame": "live_lookup ignores the class", "do_GET": "state export", "every_tile": "the build's own dedupe", "mouth_patch_prefill_main": "the build (clears the class)",
    "mouth_pins_where": "the drill's label",
    "worn_state": "the Composer's WORN line (house-rails-75 ae19eefde): reads the class / cell the painter wore, to SHOW it; no pixel",
    "_dump_raw": "HOUSE_MOUTH_TURN_DUMP's raw / alpha files (house-rails-75 3498ddf47, diagnosis only): the class names the file; no pixel",
    "painted_tick": "the painted map's recorder (main f8f1dc85b, the Composer strip): reads the class the painter wore AFTER the paint, to show it; no pixel",
    "_paste_tri": "the turned landing (house-rails-75 8b83018cf moved these reads here): class_scale_of = effects[0]; live_lookup ignores the class; the cell in debug dicts; the turn dump's file name (HOUSE_MOUTH_TURN_DUMP, debug)",
    "bake_items": "the build's played-line bake (house-rails-77 2026-11-13: lifted out of bake_line_jobs; clears the class before each job, as before)",
}


def _readers():
    out = set()

    class V(ast.NodeVisitor):
        def __init__(self):
            self.stack = []

        def visit_FunctionDef(self, n):
            self.stack.append(n.name); self.generic_visit(n); self.stack.pop()
        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Attribute(self, n):
            if n.attr in ("_pl_class", "_pl_cell"):
                out.add(self.stack[-1] if self.stack else "<module>")
            self.generic_visit(n)

        def visit_Constant(self, n):
            if n.value in ("_pl_class", "_pl_cell"):
                out.add(self.stack[-1] if self.stack else "<module>")
    V().visit(TREE)
    return out


def test_every_reader_of_the_class_and_the_cell_is_accounted_for():
    got = _readers()
    assert got == set(READERS), ("a new reader of _pl_class / _pl_cell (add it to _class_effects or READERS with its reason):", sorted(got - set(READERS)), "gone:", sorted(set(READERS) - got))


def _effects_fn(**g):
    fn = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == "_class_effects")
    ns = {"MOUTH_PIN_CELLS": False, "MOUTH_WARP": "dental", "class_scale_of": lambda c: 1.0}
    ns.update(g)
    exec(compile(ast.Module([fn], []), "ce", "exec"), ns)
    return ns["_class_effects"]


def _ph(cls, cell, band=None, rows=None, turn="T"):
    lib = types.SimpleNamespace(pins=lambda: {"cells": {cell: {"rows": rows}} if rows else {}},
                                turn_source=lambda b, c, k: (turn if c != "EE" else turn + "EE", None, None))
    return types.SimpleNamespace(_pl_class=cls, _pl_cell=cell, _pl_band=band, lib=lib, key="clip", _front_tile_of=lambda c: "front-" + str(c))


def test_two_classes_that_reach_the_paint_alike_have_equal_effects_and_a_different_scale_or_cell_does_not():
    f = _effects_fn()
    a, b = f(_ph("KG", "lib/forward/KG")), f(_ph("H", "lib/forward/H"))
    assert a == b                                              # names differ, values do not: one patch
    g = _effects_fn(class_scale_of=lambda c: 1.1 if c == "MBP" else 1.0)
    assert g(_ph("MBP", "lib/forward/MBP")) != g(_ph("KG", "lib/forward/KG"))
    assert f(_ph("KG", "lib/forward/KG")) != f(_ph("KG", "other/forward/KG"))      # another library's tables
    assert f(_ph("rest-open", "lib/forward/rest-open")) != f(_ph("KG", "lib/forward/KG"))   # the rest-open flag
    assert _effects_fn(MOUTH_PIN_CELLS=True)(_ph("KG", "lib/forward/KG", rows=[1])) != _effects_fn(MOUTH_PIN_CELLS=True)(_ph("H", "lib/forward/H"))
    assert f(_ph("EE", "lib/45/EE", band="L")) != f(_ph("KG", "lib/45/KG", band="L"))   # the turn tile is picked by class
    assert _effects_fn(MOUTH_WARP="diamond")(_ph("KG", "lib/forward/KG")) != _effects_fn(MOUTH_WARP="diamond")(_ph("H", "lib/forward/H"))


def test_the_key_uses_the_effects_only_behind_the_switch_and_the_switch_is_a_dial():
    assert "(self._class_effects() if KEY_BY_EFFECT else getattr(self, \"_pl_class\", None))" in SRC
    assert 'KEY_BY_EFFECT = os.environ.get("HOUSE_MOUTH_KEY_BY_EFFECT", "0")' in SRC
    assert '"KEY_BY_EFFECT"' not in not_dials_text(SRC)      # flipping it is a new key


def test_the_index_round_trips_and_follows_a_growing_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_DISK_DIR", str(tmp_path))
    # b28 (12-10): the loader thread is stood down here and the test makes the loader's steps itself. With the thread running as well, both
    # read the same new lines about 3 times in 100 and each key was counted twice: it stopped the public build of 1.0.28 once. In the product
    # only the loader thread makes this step, so there is nothing to race with.
    monkeypatch.setattr(D.DiskTier, "_idx_loop", lambda self: None)
    t = D.DiskTier("p", log=lambda m: None)
    t.index_append("clip", 3, "KG", "aa" * 16); t.index_append("clip", 3, "KG", "aa" * 16); t.index_append("clip", 3, "KG", "bb" * 16)
    t.index_warm(); t._idx_read_new()            # the index loads off the caller since 11-14 (THE INDEX IS NEVER READ ON THE PAINT): one loader step
    assert t.index_get("clip", 3, "KG") == [bytes.fromhex("aa" * 16), bytes.fromhex("bb" * 16)]
    t.index_append("clip", 3, "KG", "cc" * 16)
    t._idx_read_new()                            # the loader reads only the appended line
    assert len(t.index_get("clip", 3, "KG")) == 3 and t.index_get("clip", 4, "KG") == []


def test_prefetch_reads_the_disk_into_memory_off_the_caller_so_the_take_is_a_memory_hit(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_DISK_DIR", str(tmp_path))
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_DISK_GB", "1")
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_PREFETCH", "1")
    rng = np.random.default_rng(5)
    base = rng.integers(0, 255, (80, 100, 3), dtype=np.uint8)
    out = base.copy(); out[20:50, 30:70] = 7
    ent = mouth_patch.entry_of(base, out, {"n": 1})
    t = D.DiskTier("pf", log=lambda m: None)
    key = mouth_patch.digest("prefetch-test")
    assert t.put(key, ent)
    mouth_patch.reset() if hasattr(mouth_patch, "reset") else None
    monkeypatch.setattr(mouth_patch, "disk", t)
    monkeypatch.setattr(mouth_patch, "disk_writes", False)
    mouth_patch._store.pop(key, None)
    d0 = mouth_patch.stats["disk_hit"]
    assert mouth_patch.prefetch([key]) == 1
    for _ in range(100):
        if key in mouth_patch._store:
            break
        time.sleep(0.02)
    assert key in mouth_patch._store
    got = mouth_patch.take(key, base)
    # served from memory, no disk read in the take - and COUNTED as a disk hit, where the entry came from (house-rails-75 2026-11-13 night: the old count
    # read 0 on his bench while the prefetch served every baked frame)
    assert got is not None and np.array_equal(got[0], out) and mouth_patch.stats["disk_hit"] == d0 + 1
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_PREFETCH", "0")
    assert mouth_patch.prefetch([mouth_patch.digest("other")]) == 0                                    # the kill
