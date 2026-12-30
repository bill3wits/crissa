"""Shared pure-stdlib reader for the Wall globe's tool/job/thinking signals (Build 31, 2026-12-29).

Used by both lib/house_wall_ascii_render.py (the Wall globe) and lib/tool_work_down.py (the player's
pose following the globe), so both agree on every freshness cap, field name, and cache interval.
"""
from __future__ import annotations

import glob
import json
import os

JOB_MAX_S_DEFAULT = 1800.0     # a job file "running"/"queued" older than this is dead: ignored
TOOL_MAX_S_DEFAULT = 90.0      # a tool-round mark older than this is a crashed bridge's leftover: ignored
JOB_EVERY_S_DEFAULT = 1.0      # the jobs folder is read at most this often
TOOL_EVERY_S_DEFAULT = 0.2     # the tool mark is read at most this often
TOOL_MIN_S_DEFAULT = 1.2       # CRISSA_WORKING_DOT_TOOL_MIN_S: floor for quick tool rounds
THINK_MAX_S_DEFAULT = 180.0    # thinking file freshness cap (shared with Wall globe THINK_MAX_S)
THINK_EVERY_S_DEFAULT = 0.2    # thinking file read cadence


def working_turn_on(env=None) -> bool:
    """CRISSA_WORKING_DOT_TURN (default 1): 0 disables reading tool-round.json for both Wall globe and player pose."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_WORKING_DOT_TURN", "1")).strip().lower() not in ("0", "false", "no", "off")


def tool_min_s(env=None, default: float = TOOL_MIN_S_DEFAULT) -> float:
    """Clamped CRISSA_WORKING_DOT_TOOL_MIN_S (0.0..30.0), or `default` on bad input."""
    e = os.environ if env is None else env
    try:
        return max(0.0, min(30.0, float(str(e.get("CRISSA_WORKING_DOT_TOOL_MIN_S", default)).strip())))
    except (TypeError, ValueError):
        return default


def read_job(home, now: float, *, job_max_s: float = JOB_MAX_S_DEFAULT,
             job_every_s: float = JOB_EVERY_S_DEFAULT, cache: dict | None = None) -> tuple[float | None, str | None, bool]:
    """(oldest_since, job_id, stale) for running/queued <home>/jobs/job-*.json. Cached; never raises."""
    try:
        if cache is not None and cache.get("home") == str(home) and 0.0 <= now - float(cache.get("at", -1e9)) < job_every_s:
            return cache.get("since"), cache.get("id"), bool(cache.get("stale", False))
        got = None
        gid = None
        stale = False
        for f in glob.glob(os.path.join(str(home), "jobs", "job-*.json")):
            try:
                with open(f, encoding="utf-8") as fh:
                    d = json.load(fh)
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict) or d.get("state") not in ("running", "queued"):
                continue
            try:
                t = float(d.get("started") or d.get("created") or 0.0)
            except (TypeError, ValueError):
                continue
            if t <= 0:
                continue
            if not (0.0 <= now - t <= job_max_s):
                if now - t > job_max_s:
                    stale = True
                continue
            if got is None or t < got:
                got, gid = t, str(d.get("id") or os.path.basename(f))
        if cache is not None:
            cache.update(at=now, home=str(home), since=got, id=gid, stale=stale)
        return got, gid, stale
    except Exception:  # noqa: BLE001
        return None, None, False


def read_tool_mark(home, now: float, *, tool_every_s: float = TOOL_EVERY_S_DEFAULT,
                   cache: dict | None = None) -> tuple | None:
    """(since, token, name, ended) from <home>/run/tool-round.json, or None. Cached; never raises."""
    try:
        if cache is not None and cache.get("home") == str(home) and 0.0 <= now - float(cache.get("at", -1e9)) < tool_every_s:
            return cache.get("val")
        val = None
        try:
            with open(os.path.join(str(home), "run", "tool-round.json"), encoding="utf-8") as fh:
                d = json.load(fh)
            t = float(d.get("since") or 0.0)
            if t > 0:
                en = d.get("ended")
                en = float(en) if en not in (None, "", False) else None
                val = (t, d.get("token"), str(d.get("name") or ""), en)
        except (OSError, ValueError, TypeError, AttributeError):
            val = None
        if cache is not None:
            cache.update(at=now, home=str(home), val=val)
        return val
    except Exception:  # noqa: BLE001
        return None


def eval_tool_mark(tm: tuple | None, now: float, *, tool_min_s: float = TOOL_MIN_S_DEFAULT,
                   tool_max_s: float = TOOL_MAX_S_DEFAULT) -> tuple[float | None, str | None, bool]:
    """(tool_since, tool_name, stale) for a mark tuple returned by read_tool_mark()."""
    if tm is None:
        return None, None, False
    if tm[3] is None:                                # no "ended": the round is running now
        if 0.0 <= now - tm[0] <= tool_max_s:
            return tm[0], tm[2], False
        return None, None, True
    if 0.0 <= now - tm[0] and now <= max(tm[3], tm[0] + tool_min_s):
        return tm[0], tm[2], False                   # ended round shows to its floor, then clears
    return None, None, False


def tools_state(home, now: float, *, tool_min_s: float = TOOL_MIN_S_DEFAULT,
                job_max_s: float = JOB_MAX_S_DEFAULT, tool_max_s: float = TOOL_MAX_S_DEFAULT,
                job_every_s: float = JOB_EVERY_S_DEFAULT, tool_every_s: float = TOOL_EVERY_S_DEFAULT,
                cache: dict | None = None, read_tool: bool = True) -> dict:
    """Unified tool + job state for both Wall globe and player pose. Never raises."""
    try:
        jc = cache.setdefault("jobs", {}) if cache is not None else None
        tc = cache.setdefault("tool", {}) if cache is not None else None
        job, job_id, job_stale = read_job(home, now, job_max_s=job_max_s, job_every_s=job_every_s, cache=jc)
        tm = read_tool_mark(home, now, tool_every_s=tool_every_s, cache=tc) if read_tool else None
        tool, tool_name, tool_stale = eval_tool_mark(tm, now, tool_min_s=tool_min_s, tool_max_s=tool_max_s)
        starts = [t for t in (job, tool) if t is not None]
        since = min(starts) if starts else None
        return {
            "job": job, "job_id": job_id if job is not None else None, "job_stale": job_stale,
            "tool": tool, "tool_name": tool_name, "tool_stale": tool_stale,
            "tool_mark": tm, "since": since, "active": since is not None,
        }
    except Exception:  # noqa: BLE001
        return {
            "job": None, "job_id": None, "job_stale": False,
            "tool": None, "tool_name": None, "tool_stale": False,
            "tool_mark": None, "since": None, "active": False,
        }


def thinking_active(home, now: float, *, think_file=None, think_max_s: float = THINK_MAX_S_DEFAULT,
                    every_s: float = THINK_EVERY_S_DEFAULT, cache: dict | None = None) -> bool:
    """True iff the brain thinking file says on=True and its `since` is fresh within think_max_s. Never raises."""
    try:
        path = str(think_file or os.environ.get("HOUSE_THINKING_FILE") or os.path.join(str(home), "crissa-thinking.json"))
        tc = cache.setdefault("think", {}) if cache is not None else None
        if tc is not None and tc.get("path") == path and 0.0 <= now - float(tc.get("at", -1e9)) < every_s:
            return bool(tc.get("val", False))
        val = False
        try:
            with open(path, encoding="utf-8") as fh:
                th = json.load(fh)
            if isinstance(th, dict) and th.get("on") is True:
                t = float(th.get("since") or 0.0)
                val = t > 0.0 and 0.0 <= now - t <= think_max_s
        except (OSError, ValueError, TypeError, AttributeError):
            val = False
        if tc is not None:
            tc.update(at=now, path=path, val=val)
        return val
    except Exception:  # noqa: BLE001
        return False
