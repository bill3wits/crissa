"""TILES IN GHOST (b26-tiles-ghost-20261205, 95's rulings c(1)-c(4) of 12-05 14:19, from share RESULT-20261205-tiles-in-ghost-read.md).
All DARK, one switch per item:
  c(1) HOUSE_MOUTH_PREBAKE_STAMP   a done stamp per clip: the prebake child skips a clip whose content and code are unchanged since its
                                   last finished sweep (today every start re-walks ~156,000 jobs, "0 written, 137788 on disk already").
  c(2) HOUSE_MOUTH_PREBAKE_DRAWN_QUIET  with the drawn head (HOUSE_W2L=flashhead) the remaining sweep waits for a quiet stretch.
  c(3) HOUSE_FLASHHEAD_TILES_GHOST no tile choice while the drawn slot delivers; the choice runs on a missed frame only.
  c(4) HOUSE_FLASHHEAD_PASTE_CACHE paste_head's edge mask is cached; an announced line's rows are not re-walked on every pass.
       (SPLIT in build 31, 12-24: the mask keeps this name and ships ON, proven the same bytes; the feed half is
       HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED, cured and dark: tests/test_paste_cache_split_20261224.py.)
Methods are lifted from scripts/house-conductor.py as written and run with stand-ins (the house style); where they sit is pinned
on the source. Model-free, no card, no port."""
from __future__ import annotations

import ast
import base64
import hashlib
import json
import os
import sys
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
FUNCS = {n.name: n for n in TREE.body if isinstance(n, ast.FunctionDef)}

import flashhead_live as FL  # noqa: E402


def _load(*names, extra=None):
    ns = {"os": os, "time": time, "Path": Path, "json": json, "hashlib": hashlib}
    ns.update(extra or {})
    for n in TREE.body:
        tg = n.targets if isinstance(n, ast.Assign) else ([n.target] if isinstance(n, ast.AnnAssign) else [])
        if any(getattr(t, "id", "") in ("_FILE_DIGESTS", "_LOCK_NOT_PAINT", "MIRROR_TAG", "PREBAKE_STAMP_DIR", "LAST_AIR_FLAG")
               for t in tg):
            exec(compile(ast.Module([n], []), "c", "exec"), ns)  # noqa: S102
    for name in names:
        exec(compile(ast.Module([FUNCS[name]], []), "c", "exec"), ns)  # noqa: S102
    return ns


def _sweep_src():
    fn = SRC.split("def mouth_patch_prefill_main() -> None:", 1)[1].split("\ndef ", 1)[0]
    return fn


# ---- c(1) the done stamp -------------------------------------------------------------------------------------------------

class _MP:
    code = "print-A"

    @classmethod
    def code_print(cls):
        return cls.code

    @staticmethod
    def digest(*parts):
        return hashlib.blake2b(repr(parts).encode(), digest_size=10).digest()


def _stamp_ns(bd):
    return _load("_file_digest", "_lock_paint_digest", "_clip_cell_test", "_clip_rows_digest", "clip_bake_epoch", "_unmirror",
                 "_clip_tiles_digest", "prebake_home_dials_print", "prebake_stamp", "prebake_stamp_path", "prebake_stamp_fresh", "prebake_stamp_write",
                 extra={"mouth_patch": _MP, "bank_dir": lambda k: bd, "patch_dials_print": lambda: "dials-1",
                        "FACE_DIALS": {"on": None, "prev": None}, "CLIP_DIALS": {"on": None, "prev": None}, "_HOME_PRINT": [None]})


def _library(bd):
    tiles = bd / "visemes" / "tiles"
    tiles.mkdir(parents=True)
    for clip, names in (("a", ("a1", "a2")), ("b", ("b1",)), ("c", ("c1", "a1"))):
        idx = {}
        for i, n in enumerate(names):
            (tiles / (n + ".png")).write_bytes(n.encode() * 10)
            idx["forward/0/C%d" % i] = "visemes/tiles/%s.png" % n
        (bd / ("clip-%s.playlist.json" % clip)).write_text(json.dumps({"index": idx, "frames": [{"yaw": 0.0}] * 3}))
        (bd / ("clip-%s.mp4" % clip)).write_bytes(b"film-" + clip.encode())

    class Lib:
        rows = {k: {"file": "clip-%s.mp4" % k} for k in "abc"}

        @staticmethod
        def playlist(k):
            return json.loads((bd / ("clip-%s.playlist.json" % k)).read_text())
    return Lib, tiles


def _sweep(ns, lib, disk_dir, jobs):
    """The sweep's own order (pinned below on the source): the stamp is read before a clip's films are decoded, a clip swept
    whole is stamped after it. Returns the jobs walked."""
    walked = 0
    for k in "abc":
        stamp = ns["prebake_stamp"](k, lib, ns["clip_bake_epoch"](k, lib), jobs[k])
        if ns["prebake_stamp_fresh"](disk_dir, k, stamp):
            continue
        walked += jobs[k]
        ns["prebake_stamp_write"](disk_dir, k, stamp)
    return walked


def test_a_second_start_walks_no_jobs_and_a_changed_tile_rebakes_only_its_clip(tmp_path):
    bd = tmp_path / "lib"
    bd.mkdir()
    disk = tmp_path / "store"
    ns = _stamp_ns(bd)
    lib, tiles = _library(bd)
    jobs = {"a": 100, "b": 40, "c": 7}
    _MP.code = "print-A"
    assert _sweep(ns, lib, disk, jobs) == 147                   # the first start walks every job
    assert _sweep(ns, lib, disk, jobs) == 0                     # the second walks none
    t = time.time() + 5
    os.utime(tiles / "b1.png", (t, t))                         # a touch that changes nothing
    assert _sweep(ns, lib, disk, jobs) == 0
    (tiles / "b1.png").write_bytes(b"a re-cut tile")           # b's tile re-cut under the same name
    assert _sweep(ns, lib, disk, jobs) == 40                    # only b
    assert _sweep(ns, lib, disk, jobs) == 0
    (tiles / "a1.png").write_bytes(b"a1 re-cut")               # a tile two clips wear
    assert _sweep(ns, lib, disk, jobs) == 107
    _MP.code = "print-B"                                        # the code moved: every clip
    assert _sweep(ns, lib, disk, jobs) == 147
    jobs["c"] = 9                                               # the jobs for a clip moved (a class or context added)
    assert _sweep(ns, lib, disk, jobs) == 9
    _MP.code = "print-A"


def test_a_stamp_that_cannot_be_read_is_no_stamp(tmp_path):
    bd = tmp_path / "lib"
    bd.mkdir()
    ns = _stamp_ns(bd)
    p = ns["prebake_stamp_path"](tmp_path, "a/b c")
    assert p.parent == tmp_path / "done-stamps" and "/" not in p.name
    assert ns["prebake_stamp_fresh"](tmp_path, "a/b c", "x") is False
    p.parent.mkdir(parents=True)
    p.write_text("{not json")
    assert ns["prebake_stamp_fresh"](tmp_path, "a/b c", "x") is False
    ns["prebake_stamp_write"](tmp_path, "a/b c", "x")
    assert ns["prebake_stamp_fresh"](tmp_path, "a/b c", "x") is True
    assert ns["prebake_stamp_fresh"](tmp_path, "a/b c", "") is False          # an empty stamp never matches


def test_the_sweep_reads_the_stamp_before_decoding_and_writes_it_only_for_a_whole_clip():
    fn = _sweep_src()
    skip = fn.index("if PREBAKE_STAMP and prebake_stamp_fresh(disk.dir, k, _stamp_of(k)):")
    assert skip < fn.index("arr = lib.frames(k) or []")                  # no film decoded for a skipped clip
    assert fn.index("k = _next_clip()") < skip
    write = fn.index("prebake_stamp_write(disk.dir, k, _stamp_of(k))")
    assert fn.index('st["loops_done"].append(k)') < write
    assert "if PREBAKE_STAMP and not clip_errs[0]:" in fn                  # a clip with a frame that failed is never stamped
    assert fn.count("clip_errs[0] += 1") >= 1
    assert 'print("%s done stamps: %d clips unchanged, skipped; %d jobs walked"' in fn


def test_the_switches_are_dark():
    for name, env in (("PREBAKE_STAMP", "HOUSE_MOUTH_PREBAKE_STAMP"), ("PREBAKE_DRAWN_QUIET", "HOUSE_MOUTH_PREBAKE_DRAWN_QUIET"),
                      ("TILES_GHOST", "HOUSE_FLASHHEAD_TILES_GHOST")):
        line = next(l for l in SRC.splitlines() if l.startswith(name + " = "))
        assert env in line and '"0"' in line and 'in ("1", "true", "yes", "on")' in line, line
    fl = (ROOT / "lib" / "flashhead_live.py").read_text()
    assert 'os.environ.get("HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED", "0") == "1"' in fl      # (b31) the feed half: dark, under its own switch
    assert 'os.environ.get("HOUSE_FLASHHEAD_PASTE_CACHE", "1")' in fl                     # (b31) the mask half: on (the same bytes, proven)


# ---- c(2) the drawn head's quiet stretch -------------------------------------------------------------------------------

def test_with_the_drawn_head_the_sweep_waits_for_a_quiet_stretch(tmp_path):
    ns = _load("drawn_quiet_wait")
    f = ns["drawn_quiet_wait"]
    now = 10_000.0
    # off, or tiles mode: never a wait (today)
    assert f(tmp_path, since=now - 1, now=now, on=False, mode="flashhead", quiet_s=300) == ""
    assert f(tmp_path, since=now - 1, now=now, on=True, mode="off", quiet_s=300) == ""
    # drawn: the child's own start counts as her last line (it starts with the player)
    assert "quiet" in f(tmp_path, since=now - 10, now=now, on=True, mode="flashhead", quiet_s=300)
    assert f(tmp_path, since=now - 400, now=now, on=True, mode="flashhead", quiet_s=300) == ""
    (tmp_path / "last-air").write_text("x")
    os.utime(tmp_path / "last-air", (now - 60, now - 60))
    assert "quiet" in f(tmp_path, since=now - 400, now=now, on=True, mode="flashhead", quiet_s=300)
    os.utime(tmp_path / "last-air", (now - 301, now - 301))
    assert f(tmp_path, since=now - 400, now=now, on=True, mode="flashhead", quiet_s=300) == ""


def test_the_quiet_wait_rides_the_sweeps_own_wait():
    fn = _sweep_src()
    assert "why = sweep_wait_reason(disk.dir) or drawn_quiet_wait(disk.dir, since=_sweep_t0)" in fn


# ---- c(3) the tile choice in ghost ---------------------------------------------------------------------------------------

W, H = 64, 48
BOX = (16, 8, 32, 32)


class _Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _slot(clock, pics_until):
    live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
    live._lib_box = {"box": list(BOX), "frame_wh": [W, H]}
    live._up = True
    with live._lock:
        live._open_line("L1", clock.t)
        live._end = clock.t + 3.0
        live._pic_fps = 25.0
        live._fetched = True
        for k in range(pics_until):
            live._pics[k] = np.full((40, 40, 3), (k * 7) % 250, np.uint8)
        live._after = pics_until - 1
    return live


def _head(ghost, live, clock, choices):
    cls = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "Playhead")
    names = ("_flashhead_through", "_film_or_head", "_flashhead_paint", "_flashhead_ghost")
    fns = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {"np": np, "time": types.SimpleNamespace(time=clock), "W2L_MODE": "flashhead", "W2L_MS": 0.0, "W2L_MISSES": 0,
          "W2L_GENS": 0, "W2L_HOLDS": 0, "W2L_WHY": {}, "_w2l_live": lambda: live, "TILES_GHOST": ghost,
          "MOUTH_CARRY_FADE": False, "MOUTH_CARRY_FLOOR": 0.3}
    exec(compile(ast.Module(body=fns, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    head = types.SimpleNamespace(key="v2-work", i=0, vel=0.0, painted=0, skip="", _fh_spent=False,
                                 mouth=types.SimpleNamespace(pcm_rows=_rows(1000.0, 30), sr=24000))   # the line's sound on the sheet
    head.lib = types.SimpleNamespace(box=lambda k, i: (20, 12, 20, 20), lips_own=lambda k, i: False)
    head.head_alpha = lambda box, dt: 1.0
    head._bow_refused = lambda: False                    # the bow guard (build 29) has its own file: test_flashhead_bow_guard_20261211
    head._film_kept = lambda: False                      # (b29 A2) the guard held nothing on this stand-in
    head._fade_out = lambda base: base
    for name in names:
        setattr(head, name, types.MethodType(ns[name], head))
    return head


TILE = np.full((H, W, 3), 200, np.uint8)


def _pass(head, base, route, ghost, choices):
    """The playlist path as written (pinned below): with the ghost on, _flashhead_ghost first; the choice (counted) then the
    route the choice found: the tile pair's own paint decision, or one of the filmed returns."""
    if ghost:
        head._fh_spent = False                        # the top of _composite
        g = head._flashhead_ghost(base, 0.02, {"frames": []}, "AH")
        if g is not None:
            return g
    choices.append(head.i)
    if route == "tile":
        fh = head._flashhead_paint(base, (20, 12, 20, 20), 0.02)
        return fh if fh is not None else TILE
    return head._film_or_head(base, 0.02, "filmed pause")


def _run_line(ghost, pics_until, n=60):
    clock = _Clock(1000.0)
    live = _slot(clock, pics_until)
    choices: list = []
    head = _head(ghost, live, clock, choices)
    outs = []
    for i in range(n):
        head.i = i
        clock.t = 1000.0 + i / 48.0
        base = np.full((H, W, 3), i % 50, np.uint8)
        route = "pause" if i % 9 == 4 else "tile"
        outs.append(_pass(head, base, route, ghost, choices))
    return outs, choices, live


def test_a_drawn_line_paints_the_same_bytes_with_the_ghost_on_and_off():
    off, ch_off, lv_off = _run_line(False, pics_until=200)
    on, ch_on, lv_on = _run_line(True, pics_until=200)
    assert all(np.array_equal(a, b) for a, b in zip(off, on))
    assert lv_off.gens == lv_on.gens == 60 and lv_off.misses == lv_on.misses
    assert len(ch_off) == 60
    assert ch_on == [0]                    # the choice ran once: the first pass, before the slot had painted a picture; never while it delivers


def test_a_let_go_still_paints_tiles_within_three_passes_and_the_same_bytes():
    off, ch_off, lv_off = _run_line(False, pics_until=20)        # pictures stop at 0.8 s: hold up to the cap, then let go
    on, ch_on, lv_on = _run_line(True, pics_until=20)
    assert all(np.array_equal(a, b) for a, b in zip(off, on))
    assert lv_on.let_go == lv_off.let_go == 1
    first_tile = next(i for i, o in enumerate(on) if o is TILE)
    assert ch_on[0] == 0 and ch_on[1] > 30                       # the first pass (nothing painted yet), then not until the miss
    let_go_at = ch_on[1]                                         # the miss: the choice ran again on that very pass
    assert first_tile - let_go_at <= 3
    assert lv_on.misses == lv_off.misses                         # the slot was asked once per pass, on and off


def test_the_ghost_sits_before_the_tile_choice_and_the_slot_is_asked_once_a_pass():
    comp = SRC.split("    def _composite(self, base: np.ndarray, dt: float) -> np.ndarray:", 1)[1].split("\n    def ", 1)[0]
    g = comp.index("_gh = self._flashhead_ghost(base, dt, pl, klass)")
    assert comp.index("klass = viseme_of(vis) if vis is not None else None") < g
    assert g < comp.index("if (PROFILE_FRONT_FILMED and _frs and str(pl.get(\"pose\") or \"\") == \"profile\"")
    assert g < comp.index("                if pair and box:\n")
    assert "if TILES_GHOST and W2L_MODE == \"flashhead\" and not held and self.mouth.force_class is None:" in comp
    assert "if TILES_GHOST:\n            self._fh_spent = False" in comp
    paint = SRC.split("    def _flashhead_paint(self, base: np.ndarray, box, dt: float, fail: str | None = None):", 1)[1]
    paint = paint.split("\n    def ", 1)[0]
    assert "if getattr(self, \"_fh_spent\", False) and TILES_GHOST:" in paint


def test_delivering_is_the_slots_own_drawn_state():
    clock = _Clock(1000.0)
    live = _slot(clock, 10)
    assert live.delivering(1000.0) is False                     # waiting: no picture painted yet
    live.paint(np.zeros((H, W, 3), np.uint8), (20, 12, 20, 20), 1000.0)
    assert live.delivering(1000.01) is True
    live.cut(1000.02)
    assert live.delivering(1000.01) is False                    # a cut line is never ghosted (the stop dissolve is today's road)


# ---- c(4) the paste and the feed -----------------------------------------------------------------------------------------

def test_the_cached_edge_mask_paints_the_same_bytes_and_is_made_once(monkeypatch):
    frame = np.random.default_rng(1).integers(0, 255, (H, W, 3), dtype=np.uint8)
    pic = np.random.default_rng(2).integers(0, 255, (40, 40, 3), dtype=np.uint8)
    boxes = [BOX, (0, 0, 32, 32), (32, 16, 32, 32)]
    monkeypatch.setenv("HOUSE_FLASHHEAD_PASTE_CACHE", "0")
    off = [FL.paste_head(frame, pic, b, strength=s) for b in boxes for s in (1.0, 0.4)]
    calls = []
    real = FL.cv2.GaussianBlur
    monkeypatch.setattr(FL.cv2, "GaussianBlur", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    monkeypatch.setenv("HOUSE_FLASHHEAD_PASTE_CACHE", "1")
    FL._MASKS.clear()
    on = [FL.paste_head(frame, pic, b, strength=s) for b in boxes for s in (1.0, 0.4)]
    on2 = [FL.paste_head(frame, pic, b, strength=s) for b in boxes for s in (1.0, 0.4)]
    assert all(np.array_equal(a, b) for a, b in zip(off, on)) and all(np.array_equal(a, b) for a, b in zip(on, on2))
    assert len(calls) == 3                                      # one mask per box size and border, not one per frame
    assert not FL._MASKS[next(iter(FL._MASKS))].flags.writeable


def _rows(t0, n):
    blob = base64.b64encode(b"\x01\x00" * 2400).decode()
    return [[round(t0 + i * 0.1, 4), blob, "L"] for i in range(n)]


def test_an_announced_lines_rows_are_not_rewalked_and_the_slot_ends_the_same(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_ANNOUNCE", "1")
    states = []
    for cache in ("0", "1"):
        monkeypatch.setenv("HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED", cache)        # (b31) the feed half's own switch
        clock = _Clock(1000.0)
        live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
        assert live.announce("L", 1000.0, end=1040.0)["ok"]
        sorts = []
        rows = _rows(1000.0, 400)
        for p in range(20):
            clock.t = 1000.0 + p * 0.02
            live.feed(rows, 24000)
        states.append((live._line, live._ann, live._t0, live._end, len(live._pending), len(live._seen), live._sr))
    assert states[0] == states[1]


def test_announced_feed_returns_before_building_fresh():
    feed = (ROOT / "lib" / "flashhead_live.py").read_text().split("    def feed(self, rows: list, sr: int) -> None:", 1)[1]
    feed = feed.split("\n    def ", 1)[0]
    early = feed.index("if (self._ann is not None and self._line == self._ann and feed_skip_announced_on()\n"
                       "                    and not self._in_tail(now)):")      # (b31) its own switch; never inside the drawn tail
    assert feed.index("self._sr = int(sr or self._sr)") < early < feed.index("fresh = []")
