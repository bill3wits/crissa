"""THE BAKE SPREADS OVER THE MACHINE'S FREE CORES (crissa-da for crissa-3d, 2026-11-15; the User: "Why can't the machine handle
its loads? ... use more threads without waiting all night").

Before: a bench's whole-library bake ran its line child plus a FIXED number of sweep workers (HOUSE_MOUTH_PREBAKE_WORKERS, 1.0.22: 2-3),
each with a fixed 1/(K+1) share of the clips decided at its start, while the box sat at 14-20 of 28 threads busy for hours.

Now (switch HOUSE_MOUTH_BAKE_SPREAD, default 0):
  * the bench re-sizes its sweep workers every HOUSE_MOUTH_BAKE_SPREAD_S (180) from what is free: the threads not busy (nproc minus the
    5-minute load, minus a reserve for the Wall, the brains and the painters, HOUSE_MOUTH_BAKE_SPREAD_RESERVE 6) and the memory free (each
    worker needs PREBAKE_WORKER_MIN_GB, 8 GB always left over); at most HOUSE_MOUTH_BAKE_SPREAD_MAX (16). It grows by starting workers and
    shrinks by stopping the newest; a stopped worker loses nothing (the store keeps every entry written, the next one skips them).
  * the workers no longer split the clips at start: every build process takes the next clip nobody holds from ONE shared claim list in the
    store (<store>/claims/<clip>.claim with its pid; a dead holder's claim is taken over; <clip>.done with the clip's content epoch). The
    line child still takes the clips he played (want.txt) first.
  * every build process stays SCHED_IDLE / nice 19 and is held on air, as before: anything interactive wins.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def _on(v, default="0") -> bool:
    return str(default if v is None else v).strip().lower() not in ("0", "false", "off", "no", "")


def enabled(env=None) -> bool:
    return _on((os.environ if env is None else env).get("HOUSE_MOUTH_BAKE_SPREAD"), "0")


def _num(env, k, d, cast=float):
    try:
        return cast((os.environ if env is None else env).get(k, d))
    except (TypeError, ValueError):
        return cast(d)


def settings(env=None) -> dict:
    return {"every_s": max(30.0, _num(env, "HOUSE_MOUTH_BAKE_SPREAD_S", 180.0)),
            "reserve": max(0.0, _num(env, "HOUSE_MOUTH_BAKE_SPREAD_RESERVE", 6.0)),
            "max": max(0, _num(env, "HOUSE_MOUTH_BAKE_SPREAD_MAX", 16, int))}


def target_workers(nproc: int, load: float, mem_avail_gb: float, current: int, per_gb: float = 6.0, reserve: float = 6.0,
                   max_k: int = 16, mem_floor_gb: float = 8.0) -> int:
    """How many sweep workers to run now. The load already counts the running workers (each ~1 thread), so the threads still free
    are nproc - reserve - load; the target moves the current count by that, never below 0 or above max_k. Memory: MemAvailable
    already excludes what the running workers hold, so it can add at most (avail - floor) / per_gb more; when it is under the
    floor, one worker goes."""
    free = float(nproc) - float(reserve) - float(load)
    want = int(current + (int(free) if free >= 0 else -int(-free + 0.999)))
    room = int((float(mem_avail_gb) - float(mem_floor_gb)) // max(0.5, float(per_gb)))
    if mem_avail_gb < mem_floor_gb:
        want = min(want, current - 1)
    else:
        want = min(want, current + room)
    return max(0, min(int(max_k), want))


class Claims:
    """ONE claim list for every build process of a store: a clip is baked by the one process that holds its claim."""

    def __init__(self, store_dir, pid: int | None = None):
        self.d = Path(store_dir) / "claims"
        self.pid = os.getpid() if pid is None else int(pid)

    @staticmethod
    def _safe(key: str) -> str:
        return "".join(ch if (ch.isalnum() or ch in "-_.@") else "_" for ch in str(key))

    def _alive(self, pid: int) -> bool:
        if pid == self.pid:
            return True
        try:
            os.kill(int(pid), 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except (OSError, ValueError, TypeError):
            return False

    def is_done(self, key: str, epoch=None) -> bool:
        p = self.d / (self._safe(key) + ".done")
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return epoch is None or j.get("epoch") == epoch

    def holder(self, key: str) -> int | None:
        try:
            return int(json.loads((self.d / (self._safe(key) + ".claim")).read_text(encoding="utf-8")).get("pid"))
        except (OSError, ValueError, TypeError):
            return None

    def try_claim(self, key: str) -> bool:
        """True when this process now holds `key` (a free clip, or one whose holder died)."""
        self.d.mkdir(parents=True, exist_ok=True)
        p = self.d / (self._safe(key) + ".claim")
        body = json.dumps({"pid": self.pid, "key": key}).encode()
        for _ in range(2):
            try:
                fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
                with os.fdopen(fd, "wb") as f:
                    f.write(body)
                return True
            except FileExistsError:
                h = self.holder(key)
                if h == self.pid:
                    return True
                if h is not None and self._alive(h):
                    return False
                try:                       # a dead holder (or an unreadable claim): take it over once
                    p.unlink()
                except OSError:
                    return False
        return False

    def done(self, key: str, epoch=None) -> None:
        self.d.mkdir(parents=True, exist_ok=True)
        s = self._safe(key)
        tmp = self.d / (".%s.%d.tmp" % (s, self.pid))
        tmp.write_text(json.dumps({"key": key, "epoch": epoch, "pid": self.pid}), encoding="utf-8")
        os.replace(tmp, self.d / (s + ".done"))
        self.release(key)

    def release(self, key: str) -> None:
        p = self.d / (self._safe(key) + ".claim")
        if self.holder(key) == self.pid:
            try:
                p.unlink()
            except OSError:
                pass

    def undone(self, key: str) -> None:
        try:
            (self.d / (self._safe(key) + ".done")).unlink()
        except OSError:
            pass

    def done_keys(self) -> dict:
        out = {}
        try:
            for p in self.d.glob("*.done"):
                try:
                    j = json.loads(p.read_text(encoding="utf-8"))
                    out[str(j.get("key"))] = j.get("epoch")
                except (OSError, ValueError):
                    pass
        except OSError:
            pass
        return out
