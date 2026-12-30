"""THE TILE BUILD STARTS AFTER THE DRAWN HEAD, ON ONE COOL CORE (b31 start-burst, 2026-12-24).

MEASURED (share SCAN-20261224-heat-long-reading.md, verdict 5): the hottest moment is a START. The drawn head warms up at one core flat
out while the player's tile build child (--mouth-patch-prefill) runs 1.4 to 2 cores, unpinned, at the lowest priority only (which does
nothing on an idle chip): 95.1 C on the fast half of the chip at one start, 92.6 C at another.

BUILT, behind HOUSE_MOUTH_PREBAKE_CALM_START (on; 0 = as before), with the drawn head as the mouth only (HOUSE_W2L=flashhead; tiles
mode and a Composer bench are byte for byte as before: there the tiles ARE the mouth, or the work in hand):
  1. the build child is started only after the drawn head's own /health says ready, or after HOUSE_MOUTH_PREBAKE_CALM_WAIT_S (240 s)
     when it never does;
  2. the child is held to ONE physical core of the chip's lower-ranked half (lib/paint_cores.cool_one_core_cpus: the half the drawn
     head is already pinned to by the kit's heat settings, its lowest-ranked core; nothing is pinned on a chip with one cache group);
  3. the child's thread pools are capped at one thread (the numeric libraries by their environment names, OpenCV by its own call).
The functions are lifted from scripts/house-conductor.py as written and run with stand-ins (the way of this suite); where they sit is
pinned on the source. No model, no card, no port, no process started."""
from __future__ import annotations

import ast
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
FUNCS = {n.name: n for n in TREE.body if isinstance(n, ast.FunctionDef)}

import paint_cores  # noqa: E402

CALM_GLOBALS = ("_PREBAKE_CALM_START", "_PREBAKE_CALM_WAIT_S", "_PREBAKE_CALM_ONE_CORE", "_PREBAKE_CALM_THREAD_ENV")
ENV_OFF = {"HOUSE_PAINT_CORES": "auto", "HOUSE_PAINT_CORES_CLAIM": "0", "HOUSE_PAINT_CORES_FILM_LANE": "0"}


def _load(*names, extra=None, environ=None):
    """The named functions and the calm-start settings, executed as written, over stand-ins."""
    fake_os = type("os_", (), {})()
    for k in ("path", "getpid", "cpu_count"):
        setattr(fake_os, k, getattr(os, k))
    fake_os.environ = dict(environ or {})
    ns = {"os": fake_os, "time": time, "Path": Path, "sys": sys, "threading": threading, "IS_BENCH": False}
    ns.update(extra or {})
    for n in TREE.body:
        tg = n.targets if isinstance(n, ast.Assign) else ([n.target] if isinstance(n, ast.AnnAssign) else [])
        if any(getattr(t, "id", "") in CALM_GLOBALS for t in tg):
            exec(compile(ast.Module([n], []), "c", "exec"), ns)  # noqa: S102
    for name in names:
        exec(compile(ast.Module([FUNCS[name]], []), "c", "exec"), ns)  # noqa: S102
    return ns


def _sysfs(base: Path, cores, l3_groups, prefcore=None) -> Path:
    cpu_to_l3 = {}
    for g in l3_groups:
        for c in paint_cores._parse_list(g):
            cpu_to_l3[c] = g
    for core in cores:
        for c in core:
            topo = base / ("cpu%d" % c) / "topology"
            topo.mkdir(parents=True, exist_ok=True)
            (topo / "thread_siblings_list").write_text(",".join(str(x) for x in core) + "\n", encoding="utf-8")
            if c in cpu_to_l3:
                c3 = base / ("cpu%d" % c) / "cache" / "index3"
                c3.mkdir(parents=True, exist_ok=True)
                (c3 / "shared_cpu_list").write_text(cpu_to_l3[c] + "\n", encoding="utf-8")
            if prefcore and c in prefcore:
                cf = base / ("cpu%d" % c) / "cpufreq"
                cf.mkdir(parents=True, exist_ok=True)
                (cf / "amd_pstate_prefcore_ranking").write_text("%d\n" % prefcore[c], encoding="utf-8")
    return base


# ---- the core: one physical core of the lower-ranked half, read from the machine --------------------------------------------

def test_one_core_of_the_lower_ranked_half_and_its_lowest_ranked(tmp_path):
    cores = [(i, i + 16) for i in range(16)]
    pref = {c: (236 - (c % 16)) if (c % 16) < 8 else (201 - 5 * ((c % 16) - 8)) for c in range(32)}   # second half 201 ... 166
    sysfs = _sysfs(tmp_path, cores, ["0-7,16-23", "8-15,24-31"], pref)
    half = paint_cores.cool_half_cpus(env=ENV_OFF, root=sysfs)
    got = paint_cores.cool_one_core_cpus(env=ENV_OFF, root=sysfs)
    assert half == {8, 9, 10, 11, 12, 13, 24, 25, 26, 27, 28, 29}          # the drawn head's half, the paint's two cores left out
    assert got == {13, 29}                                                 # ONE physical core (both its threads), the lowest-ranked there
    assert got < half


def test_the_half_is_found_by_rank_never_by_number(tmp_path):
    cores = [(i, i + 16) for i in range(16)]
    pref = {c: (160 + (c % 16)) if (c % 16) < 8 else 230 for c in range(32)}                          # here the FIRST half ranks lower
    sysfs = _sysfs(tmp_path, cores, ["0-7,16-23", "8-15,24-31"], pref)
    assert paint_cores.cool_one_core_cpus(env=ENV_OFF, root=sysfs) == {0, 16}


def test_equal_ranks_inside_the_half_take_the_last_core(tmp_path):
    cores = [(i, i + 16) for i in range(16)]
    pref = {c: (220 if (c % 16) < 8 else 170) for c in range(32)}
    sysfs = _sysfs(tmp_path, cores, ["0-7,16-23", "8-15,24-31"], pref)
    assert paint_cores.cool_one_core_cpus(env=ENV_OFF, root=sysfs) == {13, 29}


def test_a_chip_with_one_cache_group_pins_nothing(tmp_path):
    cores = [(i, i + 8) for i in range(8)]
    sysfs = _sysfs(tmp_path, cores, ["0-15"], {c: 200 for c in range(16)})
    assert paint_cores.cool_half_cpus(env=ENV_OFF, root=sysfs) is None
    assert paint_cores.cool_one_core_cpus(env=ENV_OFF, root=sysfs) is None


# ---- the switch: on with the drawn head only --------------------------------------------------------------------------------

def test_the_switch_is_a_kill_switch_and_its_names_stay_out_of_the_patch_key():
    line = next(l for l in SRC.splitlines() if l.startswith("_PREBAKE_CALM_START = "))
    assert '"HOUSE_MOUTH_PREBAKE_CALM_START", "1"' in line and 'not in ("0", "false", "off", "no")' in line
    assert next(l for l in SRC.splitlines() if l.startswith("_PREBAKE_CALM_WAIT_S = ")).count('"240"') == 1
    assert '"HOUSE_MOUTH_PREBAKE_CALM_ONE_CORE", "1"' in next(l for l in SRC.splitlines() if l.startswith("_PREBAKE_CALM_ONE_CORE = "))
    # an UPPERCASE plain global without the underscore joins every patch key and would re-key every tile store
    assigned = {getattr(t, "id", "") for n in TREE.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target])}
    assert not [n for n in assigned if "CALM" in n and not n.startswith("_")]


def test_calm_only_with_the_drawn_head_as_the_mouth():
    f = _load("prefill_calm_on", extra={"W2L_MODE": "flashhead"})["prefill_calm_on"]
    assert f() is True                                                      # the shipped state on a drawn-head install
    assert f(on=False) is False                                             # HOUSE_MOUTH_PREBAKE_CALM_START=0
    assert f(mode="off") is False and f(mode="cpu") is False                # tiles are the mouth: their build is never slowed
    assert f(bench=True) is False                                           # a Composer bench works ON the tiles: never slowed
    assert _load("prefill_calm_on", extra={"W2L_MODE": "off"})["prefill_calm_on"]() is False


# ---- 1. the wait ------------------------------------------------------------------------------------------------------------

class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += float(s)


def test_the_build_waits_until_the_drawn_head_says_ready():
    f = _load("prefill_start_wait")["prefill_start_wait"]
    c = _Clock()
    asked = []

    def ready():
        asked.append(c.t)
        return c.t >= 44.0                       # the measured warm-up on the owner's box is 41 to 47 s
    how, waited = f(ready, 240.0, every_s=2.0, clock=c, sleep=c.sleep)
    assert how == "ready" and 44.0 <= waited <= 46.0
    assert len(asked) == 23                      # one short question every two seconds, no spin


def test_a_drawn_head_that_never_comes_ready_does_not_stop_the_build_for_good():
    f = _load("prefill_start_wait")["prefill_start_wait"]
    c = _Clock()
    how, waited = f(lambda: False, 240.0, every_s=2.0, clock=c, sleep=c.sleep)
    assert how == "time limit" and 240.0 <= waited <= 242.0

    def down():
        raise ConnectionRefusedError("nothing listens")
    c2 = _Clock()
    how, waited = f(down, 30.0, every_s=2.0, clock=c2, sleep=c2.sleep)     # a service that is not there is 'not ready', never an error
    assert how == "time limit" and 30.0 <= waited <= 32.0


def test_the_wait_ends_at_once_when_the_drawn_head_is_no_longer_the_mouth():
    f = _load("prefill_start_wait")["prefill_start_wait"]
    c = _Clock()
    how, waited = f(lambda: False, 240.0, every_s=2.0, clock=c, sleep=c.sleep, stop=lambda: c.t >= 6.0)
    assert how == "the drawn head is not the mouth now" and waited <= 8.0


def test_the_start_runs_after_the_wait_and_says_why():
    said, started = [], []
    c = _Clock()
    ns = _load("prefill_start_wait", "_prefill_start_after_head", extra={"W2L_MODE": "flashhead"})
    order = []
    how = ns["_prefill_start_after_head"](lambda why: (started.append((c.t, why)), order.append("started")), ready=lambda: c.t >= 10.0,
                                           limit_s=240.0, log=said.append, park=lambda: order.append("parked"), clock=c, sleep=c.sleep)
    assert how == "ready" and len(started) == 1 and started[0][0] >= 10.0   # never before the drawn head is ready
    assert "ready" in started[0][1] and any("waits for the drawn head" in s for s in said)
    # THE STARTING THREAD STAYS: the child is ended by the kernel when the THREAD that started it ends (PR_SET_PDEATHSIG), so the
    # wait's thread parks after the start; left to itself it waits on an event nobody sets
    assert order == ["started", "parked"]
    body = ast.get_source_segment(SRC, FUNCS["_prefill_start_after_head"])
    assert "(threading.Event().wait if park is None else park)()" in body and body.index("start(why)") < body.index("threading.Event().wait")
    # a wait that breaks still starts the build (the build never costs the player its boot, and is never lost)
    started.clear()

    def bad_sleep(_s):
        raise RuntimeError("clock broke")
    how = ns["_prefill_start_after_head"](lambda why: started.append(why), ready=lambda: False, limit_s=240.0, log=said.append,
                                           park=lambda: None, clock=c, sleep=bad_sleep)
    assert len(started) == 1 and "RuntimeError" in how


def test_setup_starts_the_build_through_the_wait_only_when_calm():
    setup = SRC.split("def mouth_patch_setup(ph) -> None:", 1)[1].split("\ndef ", 1)[0]
    assert "if prefill_calm_on() and _PREBAKE_CALM_WAIT_S > 0:" in setup
    assert "target=_prefill_start_after_head, args=(_start_build,), daemon=True" in setup
    calm = setup.split("if prefill_calm_on() and _PREBAKE_CALM_WAIT_S > 0:", 1)[1]
    assert "else:" in calm and "_start_build()" in calm.split("else:", 1)[1]        # off or tiles mode: started at once, as before
    start = setup.split("def _start_build(", 1)[1].split("if prefill_calm_on() and _PREBAKE_CALM_WAIT_S > 0:", 1)[0]
    assert '_PATCH_PREFILL["proc"] = _PATCH_PREFILL["spawn"](0)' in start and "target=_prefill_watch" in start
    # the drawn head is asked by its own client, the address the slot itself uses
    ask = ast.get_source_segment(SRC, FUNCS["_drawn_head_ready"])
    assert 'HttpTransport(' in ask and '.get("/health")' in ask and '.get("ready")' in ask


# ---- 2 + 3. one cool core, one thread ---------------------------------------------------------------------------------------

class _Popen:
    calls: list = []

    def __init__(self, cmd, env=None, cwd=None, preexec_fn=None):
        _Popen.calls.append({"cmd": cmd, "env": env, "preexec": preexec_fn})
        self.pid = 4242


def _spawn_ns(mode, environ, one=None, on=True):
    _Popen.calls = []
    pinned = []
    sub = type("sp", (), {"Popen": _Popen})
    ns = _load("prefill_calm_on", "prefill_calm_env", "prefill_calm_cpus", "_prefill_preexec", "_prefill_spawn", environ=environ,
               extra={"W2L_MODE": mode, "subprocess": sub, "shutil": type("sh", (), {"which": staticmethod(lambda n: None)}),
                      "ROOT": ROOT, "__file__": str(ROOT / "scripts" / "house-conductor.py"), "PREBAKE_WORKER_QUOTA": "100%",
                      "paint_cores": type("pc", (), {"cool_one_core_cpus": staticmethod(lambda env=None: one)})})
    ns["_PREBAKE_CALM_START"] = on
    ns["os"].sched_setaffinity = lambda pid, cpus: pinned.append((pid, set(cpus)))
    return ns, pinned


def test_the_child_is_spawned_on_one_cool_core_with_one_thread_pools():
    ns, pinned = _spawn_ns("flashhead", {"HOME": "/h", "OMP_NUM_THREADS": "16"}, one={13, 29})
    marks = []
    ns["_prefill_spawn"](0, 1, lambda: marks.append("dies with its player"))
    call = _Popen.calls[0]
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "OPENCV_FOR_THREADS_NUM"):
        assert call["env"][name] == "1", name
    assert call["env"]["HOUSE_MOUTH_PREFILL_CALM"] == "1" and call["env"]["HOUSE_MOUTH_PATCH_CHILD"] == "1"
    assert ns["os"].environ["OMP_NUM_THREADS"] == "16" and "HOUSE_MOUTH_PREFILL_CALM" not in ns["os"].environ   # the player's own are untouched
    assert pinned == []                          # nothing is pinned in the player itself
    call["preexec"]()                            # what runs in the child before it becomes the build
    assert marks == ["dies with its player"] and pinned == [(0, {13, 29})]


def test_no_pin_where_the_machine_has_no_lower_half_but_the_pools_are_still_one_thread():
    ns, pinned = _spawn_ns("flashhead", {"HOME": "/h"}, one=None)
    keep = lambda: None  # noqa: E731
    ns["_prefill_spawn"](0, 1, keep)
    call = _Popen.calls[0]
    assert call["preexec"] is keep and call["env"]["OMP_NUM_THREADS"] == "1"
    ns, pinned = _spawn_ns("flashhead", {"HOME": "/h"}, one={13, 29})
    ns["_PREBAKE_CALM_ONE_CORE"] = False         # HOUSE_MOUTH_PREBAKE_CALM_ONE_CORE=0: the wait and the caps, no pin
    ns["_prefill_spawn"](0, 1, keep)
    assert _Popen.calls[0]["preexec"] is keep


def test_tiles_mode_and_the_kill_switch_spawn_exactly_as_before():
    keep = lambda: None  # noqa: E731
    for mode, on in (("off", True), ("flashhead", False)):
        ns, pinned = _spawn_ns(mode, {"HOME": "/h", "OMP_NUM_THREADS": "16"}, one={13, 29}, on=on)
        ns["_prefill_spawn"](0, 1, keep)
        call = _Popen.calls[0]
        assert call["preexec"] is keep, (mode, on)
        assert call["env"] == {"HOME": "/h", "OMP_NUM_THREADS": "16", "HOUSE_MOUTH_PATCH_CHILD": "1", "HOUSE_MOUTH_PREFILL_WORKER": "0",
                               "HOUSE_MOUTH_PREFILL_SHARE": "1"}, (mode, on)


def test_a_sweep_worker_keeps_its_own_scope_and_is_not_touched():
    keep = lambda: None  # noqa: E731
    ns, pinned = _spawn_ns("flashhead", {"HOME": "/h"}, one={13, 29})
    ns["_prefill_spawn"](2, 3, keep)
    call = _Popen.calls[0]
    assert call["preexec"] is keep and "OMP_NUM_THREADS" not in call["env"] and "HOUSE_MOUTH_PREFILL_CALM" not in call["env"]


def test_the_child_caps_opencv_itself_and_only_when_told():
    seen = []
    cv = type("cv", (), {"setNumThreads": staticmethod(seen.append)})
    f = _load("_prefill_calm_child")["_prefill_calm_child"]
    assert f(env={"HOUSE_MOUTH_PREFILL_CALM": "1"}, cv=cv) is True and seen == [1]
    assert f(env={}, cv=cv) is False and seen == [1]
    child = SRC.split("def mouth_patch_prefill_main() -> None:", 1)[1].split("\ndef ", 1)[0]
    assert child.index("_prefill_calm_child()") < child.index("inv = inv_load()")     # before the library is opened and painted
    # the lowest priority and the hold while Crissa speaks stay exactly as they were
    assert "os.SCHED_IDLE" in child and "os.nice(19)" in child
    hold = SRC.split("def mouth_patch_prefill_hold(on_air: bool) -> None:", 1)[1].split("\ndef ", 1)[0]
    assert "signal.SIGSTOP if on_air else signal.SIGCONT" in hold


# ---- on a real process (Linux): the pin and the caps hold through a real start; the starting thread must stay -----------------

def _real_ns():
    import shutil
    import subprocess
    ns = {"os": os, "time": time, "Path": Path, "sys": sys, "threading": threading, "subprocess": subprocess, "shutil": shutil}
    for n in TREE.body:
        tg = n.targets if isinstance(n, ast.Assign) else ([n.target] if isinstance(n, ast.AnnAssign) else [])
        if any(getattr(t, "id", "") in CALM_GLOBALS for t in tg):
            exec(compile(ast.Module([n], []), "c", "exec"), ns)  # noqa: S102
    for name in ("prefill_calm_env", "_prefill_preexec", "_prefill_calm_child"):
        exec(compile(ast.Module([FUNCS[name]], []), "c", "exec"), ns)  # noqa: S102
    return ns


CHILD = r"""
import json, os, sys
import numpy as np, cv2
a = np.random.default_rng(7).random((300, 300)).astype(np.float32)
img = cv2.GaussianBlur(cv2.resize((a * 255).astype(np.uint8), (900, 900), interpolation=cv2.INTER_LANCZOS4), (0, 0), 3.0)
b = a @ a
th = int([l for l in open("/proc/self/status") if l.startswith("Threads:")][0].split()[1])
print(json.dumps({"cpus": sorted(os.sched_getaffinity(0)), "threads": th, "cv2": cv2.getNumThreads()}))
"""


def test_a_real_child_runs_on_the_given_core_with_one_thread():
    import json
    import subprocess
    import pytest
    if sys.platform != "linux":
        pytest.skip("Linux only")
    ns = _real_ns()
    mine = sorted(os.sched_getaffinity(0))
    one = {mine[-1]}
    marks = []
    pre = ns["_prefill_preexec"](lambda: None, one)
    env = ns["prefill_calm_env"](dict(os.environ))
    out = subprocess.run([sys.executable, "-c", CHILD], env=env, preexec_fn=pre, capture_output=True, text=True, timeout=120)
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["cpus"] == sorted(one), got                    # held to the one core from its first instruction
    assert got["cv2"] == 1 and got["threads"] == 1, got       # no pool as wide as the machine (82 threads uncapped on the owner's box)
    assert sorted(os.sched_getaffinity(0)) == mine and not marks   # the starter itself is where it was


def test_a_child_dies_with_the_thread_that_started_it_so_the_starter_parks():
    """The trap the park is for: the build child asks to be ended when its parent dies, and the parent is the starting THREAD."""
    import ctypes
    import signal
    import subprocess
    import pytest
    if sys.platform != "linux":
        pytest.skip("Linux only")

    def with_parent_death_signal():
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)      # as mouth_patch_setup's _child_setup

    box, stay = {}, threading.Event()

    def starter(name, park):
        box[name] = subprocess.Popen(["sleep", "30"], preexec_fn=with_parent_death_signal)
        if park:
            stay.wait()
    try:
        t1 = threading.Thread(target=starter, args=("left", False)); t1.start(); t1.join()
        assert box["left"].wait(timeout=10) == -signal.SIGKILL                # its starting thread returned: the kernel ended it
        t2 = threading.Thread(target=starter, args=("parked", True), daemon=True); t2.start()
        time.sleep(1.0)
        assert box["parked"].poll() is None                                    # the starter stays: the child lives
    finally:
        for p in box.values():
            if p.poll() is None:
                p.kill()
                p.wait(timeout=10)
        stay.set()


# ---- evidence on HOUSE_FLASHHEAD_PASTE_CACHE (off when this was written; SPLIT in b31 paste-split 12-24: the mask ships on) -----
# Its own test (tests/test_tiles_ghost_20261205.py, 12-05) covers the plain paste and the dissolve. The pose window (12-14: an end row, a
# top row) and the head outline (12-15) were added to paste_head AFTER the cache was built and multiply the mask the cache now hands out
# read-only. This proves those paths paint the same bytes with the cache on, twice running, and never write into the cached mask.

def test_the_paste_cache_paints_the_same_bytes_through_the_pose_window_and_the_outline(monkeypatch):
    import numpy as np
    import flashhead_live as FL
    W_, H_ = 96, 72
    frame = np.random.default_rng(1).integers(0, 255, (H_, W_, 3), dtype=np.uint8)
    pic = np.random.default_rng(2).integers(0, 255, (56, 56, 3), dtype=np.uint8)
    box = (20, 8, 48, 48)
    outline = [(8, 30, 60), (24, 24, 66), (40, 22, 68), (56, 26, 64)]              # rows (y, x0, x1) in frame pixels
    windows = [None, (40, 6), (40, 6, 14, 5), (44, 6, 12, 4, (outline, 3, 1.0)), (None, 0, 0, 0, (outline, 3, 1.0))]
    cases = [(w, s) for w in windows for s in (1.0, 0.4)]
    monkeypatch.setenv("HOUSE_FLASHHEAD_PASTE_CACHE", "0")
    FL._OUTLINES.clear()
    off = [FL.paste_head(frame, pic, box, strength=s, window=w) for w, s in cases]
    monkeypatch.setenv("HOUSE_FLASHHEAD_PASTE_CACHE", "1")
    FL._MASKS.clear()
    FL._OUTLINES.clear()
    on = [FL.paste_head(frame, pic, box, strength=s, window=w) for w, s in cases]
    kept = {k: v.copy() for k, v in FL._MASKS.items()}
    on2 = [FL.paste_head(frame, pic, box, strength=s, window=w) for w, s in cases]
    assert all(np.array_equal(a, b) for a, b in zip(off, on)) and all(np.array_equal(a, b) for a, b in zip(on, on2))
    assert len(FL._MASKS) == 1                                                     # one mask for the one box, whatever the window
    assert all(np.array_equal(FL._MASKS[k], v) and not FL._MASKS[k].flags.writeable for k, v in kept.items())
    assert any(not np.array_equal(off[0], o) for o in off[2:])                     # the windows really changed the picture: not a vacuous pass


def test_the_gap_is_cured_another_lines_sound_cuts_the_drawn_tail_with_the_feed_shortcut_on_too(monkeypatch):
    """THE FINDING OF 12-24, CURED THE SAME DAY (b31 paste-split; this was 'test_known_gap_...', turned as its own text said into 'both arms
    end the same'). The old HOUSE_FLASHHEAD_PASTE_CACHE's second half (feed() returns at once for an announced line) also skipped the test
    that a row of ANOTHER line cuts the drawn tail (HOUSE_FLASHHEAD_TAIL_SHOWN): the old line's tail stayed and the row was dropped. That half
    is HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED now and returns early only while the line is not in its drawn tail; the mask's switch decides
    nothing in the feed. The whole proof: tests/test_paste_cache_split_20261224.py."""
    import base64
    import flashhead_live as FL
    for k, v in (("HOUSE_FLASHHEAD_ANNOUNCE", "1"), ("HOUSE_FLASHHEAD_TAIL_SHOWN", "1"), ("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1"),
                 ("HOUSE_FLASHHEAD_LINE_BY_NAME", "1")):
        monkeypatch.setenv(k, v)
    blob = base64.b64encode(b"\x01\x00" * 2400).decode()
    ends = {}
    for mask, feed in (("0", "0"), ("1", "0"), ("1", "1")):
        monkeypatch.setenv("HOUSE_FLASHHEAD_PASTE_CACHE", mask)
        monkeypatch.setenv("HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED", feed)
        clock = _Clock()
        clock.t = 1000.0
        live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
        assert live.announce("L", 1000.0, end=1002.0)["ok"]
        clock.t = 1000.1
        live.feed([], 24000)                                   # the announced line opens at its own start
        live._svc_line_end = 1003.0                            # the drawing service said where the drawn tail ends
        clock.t = 1002.3                                       # past the line's sound, inside its drawn tail
        assert live._line == "L" and live._in_tail(clock.t)
        live.feed([[1002.3, blob, "M"]], 24000)                # sound of another line that was not announced
        ends[(mask, feed)] = (live._line, len(live._pending))
    assert set(ends.values()) == {("M", 1)}                    # every arm: the tail is cut at once and the new line is in hand
