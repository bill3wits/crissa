"""Her paint gets cores of its own (the User 2026-10-13/14, "it is maybe the most important thing ... try two cores",
"18 done now please build it").

Measured on the house (Ryzen 9950X, 16 cores / 32 threads): on a quiet machine her close-up mouth paint is ~14 ms of a
20.8 ms semiframe; with the ear's model on ~25 threads (load 15) the same paint ran 23-46 ms and a third of her mouth
rows were skipped, though the conductor already carried CPUWeight 10000 against 200-400. Weight decides who waits for
a free thread; it cannot stop a busy thread sharing her core (its SMT sibling) or the cache. While she reads, the
paint, the Wall and the Wall's film process take ~181 % of one thread on the desk shot and ~230 % on the close-up -
more than one physical core gives (two busy threads on a core do ~130 % of one), so a 16-core machine reserves two.

How (Linux; no root, no cgroup cpuset): every lane runs on the REST of the machine (lib/crissa_service writes it into
each desk unit as CPUAffinity=, process mode sets it before exec; the house does the same with the user manager's
CPUAffinity, scripts/paint-cores.py), and the paint moves itself onto its reserved core: the conductor's paint thread,
the Wall's drawing thread and its film process (pin_thread). sched_setaffinity on the calling thread is allowed
outside the parent's mask, and threads it creates afterwards inherit it.

How many: HOUSE_PAINT_CORES = auto (default in a pack) | 0/off (default on the house until the restart window) | 1 |
2. auto: two physical cores from 8 up (round 23, was 12: .101's 8 cores painted in 7 ms on two, 22 on one; the
player's, the Wall's), one from 6 (the player's; the Wall stays on the
rest), none below 6. The reserved cores are the highest-numbered ones (the second cache group on a two-group chip).

ONE MACHINE, MANY CONDUCTORS (crissa-77, 2026-11-13: his Composer bench "stalls on every run down to 20 or so mps";
RESULTS-20261113-bench-stall): `plan` was written for one conductor per machine, so EVERY conductor pinned its paint to the same
highest core - his bench, the Wall, the house bench and two scratch benches shared CPUs 14,30 at ~90 % busy while the machine sat
40 % idle. Now each paint lane CLAIMS its physical core machine-wide (an flock on <claim dir>/core-<cpu>.lock, held for the life of
the process, so a dead conductor frees its core by itself): the Wall (any role but "bench") takes the reserved cores as before, or
the next free one below; a BENCH (HOUSE_CONDUCTOR_ROLE=bench) never takes the reserved cores (they are the Wall's, whoever starts
first) and claims the highest free core below them for its player lane, else none (its paint then runs on the rest, unpinned). One
conductor on a machine (a pack) gets exactly what it got before. Claim dir: HOUSE_PAINT_CORES_CLAIM_DIR, else $XDG_RUNTIME_DIR/
paint-cores, else /tmp/paint-cores-<uid>. Kill HOUSE_PAINT_CORES_CLAIM=0 (every conductor takes the same reserved cores, as before).

macOS cannot pin a thread (an affinity tag is a hint Apple Silicon ignores): the same calls set the paint threads'
QoS to user-interactive, which keeps them on the performance cores; nothing else changes there.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PAINT_LANES = ("player", "wall")
_SYS = Path("/sys/devices/system/cpu")
_DONE: dict = {}
_CLAIMS: dict = {}        # (claim dir, first cpu of a physical core) -> the open file holding its lock, for the life of the process
_PLANS: dict = {}         # one plan per (mode, role, cores, dir): a claim is made once and kept


def claim_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_PAINT_CORES_CLAIM", "1")).strip().lower() not in ("0", "off", "false", "no")


def claim_dir(env=None) -> Path:
    e = os.environ if env is None else env
    got = str(e.get("HOUSE_PAINT_CORES_CLAIM_DIR", "")).strip()
    if got:
        return Path(got).expanduser()
    run = str(e.get("XDG_RUNTIME_DIR", "")).strip()
    return Path(run) / "paint-cores" if run else Path("/tmp") / ("paint-cores-%d" % os.getuid())


def _claim(d: Path, core, share_parent: bool = False) -> bool:
    """Take the machine-wide lock of one physical core (non-blocking). True = ours (now or already). share_parent: a core
    our parent process holds counts as ours too (the Wall's film process on the Wall's core, b30 PLANNED)."""
    k = (str(d), min(core))
    if k in _CLAIMS:
        return True
    try:
        import fcntl
        d.mkdir(parents=True, exist_ok=True)
        f = open(d / ("core-%d.lock" % min(core)), "a+")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            held_by_parent = False
            if share_parent:
                try:
                    f.seek(0)
                    held_by_parent = int((f.read().split() or ["0"])[0]) == os.getppid()
                except (OSError, ValueError):
                    held_by_parent = False
            f.close()
            return held_by_parent
        f.seek(0)
        f.truncate()
        f.write("%d %s\n" % (os.getpid(), " ".join(str(c) for c in sorted(core))))
        f.flush()
        _CLAIMS[k] = f
        return True
    except Exception:  # noqa: BLE001 - no lock to take (no fcntl, no dir): behave as one conductor per machine
        return True


def _claimed_plan(cores: list, k: int, role: str, d: Path) -> dict | None:
    """The claim version of plan's core choice: (player, wall) cores, each a physical core this process now holds."""
    every = set().union(*map(set, cores))
    reserved = cores[-k:]
    if role == "bench":
        player = next((c for c in reversed(cores[:-k]) if _claim(d, c)), None)
        if player is None:
            return None
        player, wall = set(player), None
    else:
        want_p = cores[-k]
        want_w = cores[-1] if k >= 2 else None
        pool = [c for c in reversed(cores) if c not in (want_p, want_w)]
        player = want_p if _claim(d, want_p) else next((c for c in pool if _claim(d, c)), None)
        if player is None:
            return None
        wall = None
        if want_w is not None:
            wall = want_w if _claim(d, want_w) else next((c for c in pool if c != player and _claim(d, c)), None)
        player, wall = set(player), (set(wall) if wall else None)
    rest = every - player - (wall or set())
    return {"player": player, "wall": wall, "rest": rest, "reserved": len(reserved) if role != "bench" else 1,
            "claim": {"dir": str(d), "role": role}}


def planned_on(env=None) -> bool:
    """HOUSE_PAINT_CORES_PLANNED (b30, the foreman's ruling on his 12-16 fault: the glass's pinned pair 8,24 was shared with
    every other unit). Before, EVERY process that asked the plan claimed two cores, the player's and the Wall's: the
    launcher writing the units held 14,15 for its life, the drawn head held 12,13 asking for its cool half, so the conductor
    ended on 10,11, the Wall on 8,9, its film process on 6,7, all inside the 'rest' the units carry (0-13,16-29 on his
    box). With this on (default): asking (rest_cpus, unit_line, state, cool_half_cpus, preexec_rest) claims NOTHING and
    answers the planned cores; pin_thread claims only ITS lane's planned core (the player's cores[-k], the Wall's
    cores[-1]), and the Wall's film process shares its parent's core. So the cores the paint lanes pin to are exactly the
    ones every unit's CPUAffinity= leaves out, on any machine, at every boot. A lane whose planned core is held by
    another process still falls back below, as before, and says so. 0 = as 30 before."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_PAINT_CORES_PLANNED", "1")).strip().lower() not in ("0", "off", "false", "no")


FILM_LANE_MIN_CORES = 12


def film_lane_on(env=None) -> bool:
    """HOUSE_PAINT_CORES_FILM_LANE (b30, his 12-16 rows after layer 6): with PLANNED on, the Wall's film process shared the
    Wall's own physical core (15,31) with the glass's screen thread and every thread it starts, and its picture took ~34 ms
    while she spoke (7-17 ms on its own core before). With this on, a machine of FILM_LANE_MIN_CORES physical cores
    or more plans a THIRD reserved core for the film process (the next one down: 13,29 on a 16-core chip); every unit's
    CPUAffinity= and the cool half leave it out like the other two. 0 = the film shares the Wall's core (layer 6).
    DEFAULT OFF since 12-16 (FAILED ON HIS EYE: LAY8 15:19-16:11 'flashing angles'; with it on his glass's film step was
    29.6 ms median against 0.6-5.9 ms without, and a back-to-back bench of the glass's own pieces, lane off vs on, idle and
    under a speaking load, found no gain above 1.3 ms: share TOOLS/FILM-LANE-BENCH-B30-20261216/). 1 = the lane."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_PAINT_CORES_FILM_LANE", "0")).strip().lower() in ("1", "on", "true", "yes")


def _film_core(cores: list, k: int, env=None):
    """The film lane's planned core, or None (switch off, PLANNED off, fewer than two lanes, a small machine)."""
    if k < 2 or len(cores) < FILM_LANE_MIN_CORES or len(cores) <= k + 2 or not planned_on(env) or not film_lane_on(env):
        return None
    return cores[-(k + 1)]


def _lane_plan(cores: list, k: int, lane: str, d: Path, film=None) -> dict | None:
    """(PLANNED) Claim only `lane`'s planned core ('player' | 'wall' | 'film'); a held core falls back to the next free one below
    the reserved ones. The other lanes are reported as planned, unclaimed. `film`: the film lane's planned core, or None."""
    every = set().union(*map(set, cores))
    want_p = cores[-k]
    want_w = cores[-1] if k >= 2 else None
    pool = [c for c in reversed(cores) if c not in (want_p, want_w, film)]
    want = want_w if lane == "wall" else (film if lane == "film" else want_p)
    if want is None:
        return None
    got = want if _claim(d, want, share_parent=(lane == "wall")) else next((c for c in pool if _claim(d, c)), None)
    if got is None:
        return None
    player = set(got) if lane == "player" else set(want_p)
    wall = set(got) if lane == "wall" else (set(want_w) if want_w else None)
    rest = every - set(want_p) - (set(want_w) if want_w else set()) - (set(film) if film else set())
    out = {"player": player, "wall": wall, "rest": rest, "reserved": k + (1 if film else 0),
           "claim": {"dir": str(d), "role": "wall", "lane": lane}}
    if film:
        out["film"] = set(got) if lane == "film" else set(film)
    if got != want:
        out["fallback"] = {"lane": lane, "planned": sorted(want), "got": sorted(got)}
    return out


def mode(env=None) -> str:
    """'auto' | 'off' | '1' | '2' from HOUSE_PAINT_CORES; unset = auto in a pack, off on the house."""
    e = os.environ if env is None else env
    raw = str(e.get("HOUSE_PAINT_CORES", "")).strip().lower()
    if raw in ("0", "off", "false", "no"):
        return "off"
    if raw in ("1", "2", "auto"):
        return raw
    if raw in ("on", "true", "yes"):
        return "auto"
    try:
        import crissa_home
        return "off" if crissa_home.is_house() else "auto"
    except Exception:  # noqa: BLE001 - no state home to ask: leave the machine as it is
        return "off"


def physical_cores(root: Path | None = None) -> list[tuple[int, ...]]:
    """Each physical core as the sorted logical CPUs it carries (its SMT threads), online CPUs only, ordered by its
    first CPU. Empty when the topology cannot be read (not Linux)."""
    root = _SYS if root is None else Path(root)
    cores = set()
    try:
        for d in sorted(root.glob("cpu[0-9]*")):
            sib = (d / "topology" / "thread_siblings_list")     # an offline CPU has no topology folder
            if not sib.exists():
                continue
            cores.add(tuple(sorted(_parse_list(sib.read_text()))))
    except (OSError, ValueError):
        return []
    return sorted(cores)


def _parse_list(s: str) -> set[int]:
    out: set[int] = set()
    for part in s.strip().split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return out


def plan(env=None, cores: list | None = None, lane: str | None = None) -> dict | None:
    """{"player": cpus, "wall": cpus | None, "rest": cpus, "reserved": n} on Linux, {"qos": True} on macOS when on,
    else None (off, or a machine too small to give a core away). lane: the pin asking ('player' | 'wall'); None = a
    question only, which claims nothing with HOUSE_PAINT_CORES_PLANNED on."""
    m = mode(env)
    if m == "off":
        return None
    if sys.platform == "darwin" and cores is None:
        return {"qos": True}
    real = cores is None
    cores = physical_cores() if cores is None else [tuple(c) for c in cores]
    n = len(cores)
    if m == "auto":
        k = 2 if n >= 8 else (1 if n >= 6 else 0)      # round 23: 8 up (.101's 8 cores: paint 22 -> 7 ms)
    else:
        k = int(m) if n >= int(m) + 2 else 0
    if k <= 0:
        return None
    e = os.environ if env is None else env
    # a claim is made on the machine's own topology, or on given cores only with an explicit claim dir (a test's)
    if claim_on(env) and len(cores) > k and (real or str(e.get("HOUSE_PAINT_CORES_CLAIM_DIR", "")).strip()):
        role = "bench" if str(e.get("HOUSE_CONDUCTOR_ROLE", "")).strip().lower() == "bench" else "wall"
        d = claim_dir(env)
        if role != "bench" and planned_on(env):
            film = _film_core(cores, k, env)
            if lane == "film" and film is None:
                lane = "wall"                   # no film lane: the film shares the Wall's core (layer 6)
            if lane in ("player", "wall", "film"):
                lk = ("planned", m, lane, film, tuple(tuple(c) for c in cores), str(d))
                if lk not in _PLANS:
                    _PLANS[lk] = _lane_plan(cores, k, lane, d, film=film)
                got = _PLANS[lk]
                return None if got is None else dict(got, player=set(got["player"]), rest=set(got["rest"]),
                                                      wall=set(got["wall"]) if got["wall"] else None)
            claim_off = True                    # a question: the planned cores, nothing claimed
        else:
            claim_off = False
        mk = (m, role, tuple(tuple(c) for c in cores), str(d))
        if not claim_off:
            if mk not in _PLANS:
                _PLANS[mk] = _claimed_plan(cores, k, role, d)
            got = _PLANS[mk]
            return None if got is None else dict(got, player=set(got["player"]), rest=set(got["rest"]),
                                                  wall=set(got["wall"]) if got["wall"] else None)
    every = set().union(*map(set, cores))
    player = set(cores[-k])
    wall = set(cores[-1]) if k >= 2 else None
    film = _film_core(cores, k, env) if not (str(e.get("HOUSE_CONDUCTOR_ROLE", "")).strip().lower() == "bench") else None
    rest = every - player - (wall or set()) - (set(film) if film else set())
    out = {"player": player, "wall": wall, "rest": rest, "reserved": k + (1 if film else 0)}
    if film:
        out["film"] = set(film)
    return out


def _fmt(cpus) -> str:
    return " ".join(str(c) for c in sorted(cpus))


def rest_cpus(env=None) -> set | None:
    p = plan(env)
    return None if p is None or "rest" not in p else set(p["rest"])


def unit_line(name: str, env=None) -> str:
    """The desk unit's CPUAffinity= line (every lane, the paint lanes too: only their paint threads move), or ''."""
    r = rest_cpus(env)
    return ("CPUAffinity=%s\n" % _fmt(r)) if r else ""


def preexec_rest(env=None):
    """A preexec_fn for a process-mode child: start it on the rest of the machine. None when there is nothing to do."""
    r = rest_cpus(env)
    if not r:
        return None

    def _set():
        try:
            os.sched_setaffinity(0, r)
        except OSError:
            pass
    return _set


def pin_thread(role: str, log=print, env=None) -> str:
    """Move the CALLING thread onto its role's reserved core ('player' | 'wall'); macOS: user-interactive QoS. Returns
    what it did ('' = nothing). Threads this one starts afterwards inherit it. Never raises."""
    try:
        p = plan(env, lane=role if role in ("player", "wall", "film") else None)
        if p is None:
            return ""
        if p.get("qos"):
            got = _qos_interactive()
            msg = "qos user-interactive" if got else ""
        else:
            cpus = p.get(role) or (p.get("wall") if role == "film" else None)   # no film lane: the Wall's core
            if not cpus:
                return ""
            os.sched_setaffinity(0, cpus)
            msg = "cpus %s (reserved %d of %d physical cores)" % (_fmt(cpus), p["reserved"], len(physical_cores()))
            fb = p.get("fallback")
            if fb and fb.get("lane") == role:   # (PLANNED) its planned core is another process's: the units do not leave this one out
                msg += "; planned cpus %s are held elsewhere" % _fmt(fb["planned"])
        if msg and log is not None and _DONE.get(role) != msg:
            _DONE[role] = msg
            log("[paint-cores] %s: %s" % (role, msg))
        return msg
    except Exception:  # noqa: BLE001 - a core is a help, never a reason to stop painting
        return ""


def _qos_interactive() -> bool:
    """pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0) on macOS."""
    try:
        import ctypes
        lib = ctypes.CDLL("/usr/lib/libSystem.dylib")
        return int(lib.pthread_set_qos_class_self_np(ctypes.c_uint(0x21), ctypes.c_int(0))) == 0
    except Exception:  # noqa: BLE001
        return False


def state(env=None) -> dict:
    p = plan(env)
    if p is None:
        return {"mode": mode(env), "on": False}
    if p.get("qos"):
        return {"mode": mode(env), "on": True, "qos": True}
    out = {"mode": mode(env), "on": True, "reserved": p["reserved"], "player": sorted(p["player"]),
           "wall": sorted(p["wall"]) if p["wall"] else None, "rest": len(p["rest"])}
    if p.get("film"):
        out["film"] = sorted(p["film"])
    if p.get("claim"):
        out["claim"] = dict(p["claim"])
    if not p["wall"] and (p.get("claim") or {}).get("role") == "bench":
        out["wall_on"] = "none"
        out["wall_why"] = "a bench has no wall lane; its player claimed a core below the Wall's reserved ones"
    elif not p["wall"]:
        # round 20 (.101 round 19 read `wall None` as a miss): by design below 8 physical cores (12 before round 23)
        out["wall_on"] = "rest"
        out["wall_why"] = "one core is reserved below 8 physical cores, and it is the player's paint"
    return out


def l3_cache_groups(root: Path | None = None) -> list[tuple[int, ...]]:
    """Distinct online L3 cache groups (CCDs / dies) from Linux sysfs, ordered by their first CPU.
    Empty on non-Linux or when sysfs exposes no index3 shared_cpu_list."""
    root = _SYS if root is None else Path(root)
    groups: set[tuple[int, ...]] = set()
    try:
        for d in sorted(root.glob("cpu[0-9]*")):
            shared = d / "cache" / "index3" / "shared_cpu_list"
            if not shared.exists():
                continue
            cpus = tuple(sorted(_parse_list(shared.read_text())))
            if cpus:
                groups.add(cpus)
    except (OSError, ValueError):
        return []
    return sorted(groups)


def _l3_group_rank(group: tuple[int, ...], root: Path) -> tuple[str, float] | None:
    """Rank one L3 group by kernel preferred-core figure (`cpufreq/amd_pstate_prefcore_ranking`), else
    `cpufreq/cpuinfo_max_freq`. Returns (metric_name, mean_value) or None when unreadable."""
    for metric in ("amd_pstate_prefcore_ranking", "cpuinfo_max_freq"):
        vals: list[float] = []
        for cpu in group:
            p = root / ("cpu%d" % cpu) / "cpufreq" / metric
            if not p.exists():
                continue
            try:
                vals.append(float(p.read_text().strip()))
            except (OSError, ValueError):
                continue
        if vals:
            return (metric, sum(vals) / len(vals))
    return None


def cool_half_cpus(env=None, root: Path | None = None, *, min_cores: int = 2) -> set[int] | None:
    """(b29 part B1 / B-a) The lower-ranked L3 cache group on a multi-CCD Linux chip, ranked by
    `cpufreq/amd_pstate_prefcore_ranking` (else `cpufreq/cpuinfo_max_freq`), minus any reserved paint cores.
    Returns None on single-CCD, small, non-Linux, unranked, or tied-rank machines so nothing is pinned there."""
    if root is None and sys.platform != "linux":
        return None
    sys_root = _SYS if root is None else Path(root)
    groups = l3_cache_groups(root=sys_root)
    if len(groups) < 2:
        return None
    cores = physical_cores(root=sys_root)
    if not cores:
        return None
    ranked = [(g, _l3_group_rank(g, sys_root)) for g in groups]
    if any(r is None for _, r in ranked):
        return None
    # Every group must be compared on the same metric; if tied, pin nothing.
    metrics = {r[0] for _, r in ranked if r is not None}
    if len(metrics) != 1:
        return None
    scores = [(r[1], g) for g, r in ranked if r is not None]
    min_score = min(s for s, _ in scores)
    max_score = max(s for s, _ in scores)
    if max_score <= min_score:
        return None
    low_groups = [g for s, g in scores if s == min_score]
    if len(low_groups) != 1:
        return None
    cool_group = set(low_groups[0])
    # Exclude reserved paint cores so the drawn head / helpers never share the Wall's or player's reserved cores.
    p = plan(env, cores=cores) if root is not None else plan(env)
    reserved_cpus: set[int] = set()
    if p and "rest" in p:
        reserved_cpus |= set(p.get("player") or ())
        reserved_cpus |= set(p.get("wall") or ())
        reserved_cpus |= set(p.get("film") or ())                  # (HOUSE_PAINT_CORES_FILM_LANE) the Wall's film process
    elif len(cores) >= 8:
        for c in cores[-2:]:
            reserved_cpus.update(c)
    avail_cores = [c for c in cores if set(c).issubset(cool_group) and not (set(c) & reserved_cpus)]
    if len(avail_cores) < max(1, int(min_cores)):
        return None
    return set().union(*map(set, avail_cores))


def cool_one_core_cpus(env=None, root: Path | None = None) -> set[int] | None:
    """(b31 start-burst) ONE physical core (all its threads) of the cool half, for background work that must not heat the
    chip (the player's tile build): the lowest-ranked core there by the same kernel figure cool_half_cpus ranks the halves
    with, the highest-numbered one among equals or when no figure is readable. The scheduler puts a waking thread on the
    best-ranked free core first, so the lowest-ranked core of the half is also the one the drawn head uses last.
    None wherever cool_half_cpus pins nothing (one cache group, a small or non-Linux machine)."""
    half = cool_half_cpus(env=env, root=root, min_cores=1)
    if not half:
        return None
    sys_root = _SYS if root is None else Path(root)
    best = None
    for i, core in enumerate(c for c in physical_cores(root=sys_root) if set(c).issubset(half)):
        r = _l3_group_rank(tuple(core), sys_root)
        key = (r[1] if r is not None else float("inf"), -i)
        if best is None or key < best[0]:
            best = (key, core)
    return set(best[1]) if best else None


def pin_cool_half(role: str, log=print, env=None, root: Path | None = None) -> str:
    """(b29 part B1) Pin the calling thread onto the machine's cool L3 group (minus reserved paint cores).
    Returns '' and pins nothing on single-CCD, small, or non-Linux machines. Never raises."""
    try:
        cpus = cool_half_cpus(env=env, root=root)
        if not cpus:
            return ""
        os.sched_setaffinity(0, cpus)
        msg = "cpus %s (cool L3 group)" % _fmt(cpus)
        if log is not None and _DONE.get("cool:" + role) != msg:
            _DONE["cool:" + role] = msg
            log("[paint-cores] %s: %s" % (role, msg))
        return msg
    except Exception:  # noqa: BLE001
        return ""
