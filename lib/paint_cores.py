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


def _claim(d: Path, core) -> bool:
    """Take the machine-wide lock of one physical core (non-blocking). True = ours (now or already)."""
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
            f.close()
            return False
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


def plan(env=None, cores: list | None = None) -> dict | None:
    """{"player": cpus, "wall": cpus | None, "rest": cpus, "reserved": n} on Linux, {"qos": True} on macOS when on,
    else None (off, or a machine too small to give a core away)."""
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
        mk = (m, role, tuple(tuple(c) for c in cores), str(d))
        if mk not in _PLANS:
            _PLANS[mk] = _claimed_plan(cores, k, role, d)
        got = _PLANS[mk]
        return None if got is None else dict(got, player=set(got["player"]), rest=set(got["rest"]),
                                              wall=set(got["wall"]) if got["wall"] else None)
    every = set().union(*map(set, cores))
    player = set(cores[-k])
    wall = set(cores[-1]) if k >= 2 else None
    rest = every - player - (wall or set())
    return {"player": player, "wall": wall, "rest": rest, "reserved": k}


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
        p = plan(env)
        if p is None:
            return ""
        if p.get("qos"):
            got = _qos_interactive()
            msg = "qos user-interactive" if got else ""
        else:
            cpus = p.get(role)
            if not cpus:
                return ""
            os.sched_setaffinity(0, cpus)
            msg = "cpus %s (reserved %d of %d physical cores)" % (_fmt(cpus), p["reserved"], len(physical_cores()))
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
    elif len(cores) >= 8:
        for c in cores[-2:]:
            reserved_cpus.update(c)
    avail_cores = [c for c in cores if set(c).issubset(cool_group) and not (set(c) & reserved_cpus)]
    if len(avail_cores) < max(1, int(min_cores)):
        return None
    return set().union(*map(set, avail_cores))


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
