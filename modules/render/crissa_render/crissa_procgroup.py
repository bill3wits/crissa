"""The one place a process GROUP is signalled (b30, 12-18).

WHY: killpg(1, sig) is kill(-1, sig): every process the account owns. A close path that did
`os.killpg(proc.pid, SIGTERM)` with a stand-in child whose pid was 1 ended the whole desktop session twice in a day.
A group is signalled only through this module, and only a group that was recorded RIGHT AFTER the spawn of a child that
was started as its own session leader (start_new_session=True / setsid).

THE RULE, in three calls:
  own_group(proc_or_pid) -> int     right after a real spawn: the child's group id, or 0 (no group of its own)
  signal_group(pgid, sig) -> bool   sends to a group only when pgid > 1 and it is not the caller's own group
  end_group(pgid, proc=None, ...)   TERM, wait, KILL; with no group of its own, the one process only
  stop_now(proc, sig=TERM)          a signal to a RUNNING child: its group when it leads its own, else the one process

A pid read from a FILE or a status record is another matter (a stale number is someone else's process): use
`start_time(pid)` beside it when it is written and `signal_recorded(pid, sig, start)` when it is used.

Pure standard library; this file is copied beside every package that signals a group (the manifest's `vendor`), so it
imports nothing of the kit.
"""
from __future__ import annotations

import os
import signal
import time
from pathlib import Path


def _pid_of(proc_or_pid) -> int:
    pid = getattr(proc_or_pid, "pid", proc_or_pid)
    if isinstance(pid, bool):
        return 0
    try:
        return int(pid)
    except (TypeError, ValueError):
        return 0


def own_group(proc_or_pid) -> int:
    """The group id of a child that leads its OWN group, else 0. Call it right after the spawn: asked later, a group whose
    leader has exited and been reaped (the launcher exits, its child stays) can no longer be found by the leader's pid.
    0 means: signal the one process, never a group."""
    pid = _pid_of(proc_or_pid)
    if pid <= 1:
        return 0
    try:
        if os.getpgid(pid) == pid and pid != os.getpgrp():
            return pid
    except OSError:
        pass
    return 0


def _valid_group(pgid) -> int:
    if isinstance(pgid, bool):
        return 0
    try:
        pgid = int(pgid)
    except (TypeError, ValueError):
        return 0
    if pgid <= 1:
        return 0
    try:
        if pgid == os.getpgrp():
            return 0
    except OSError:
        return 0
    return pgid


def signal_group(pgid, sig) -> bool:
    """Send `sig` to the group `pgid` when it is a group we may signal; True when it was sent. Never raises for a group
    that is gone. A group id of 0, 1, below, text or the caller's own group sends nothing."""
    g = _valid_group(pgid)
    if not g:
        return False
    try:
        os.killpg(g, sig)
        return True
    except OSError:
        return False


def group_alive(pgid, foreign_counts: bool = True) -> bool:
    """Any process left in the group (signal 0 sends nothing; the caller's own group may be asked about). A group of another account's (PermissionError) counts as
    alive unless `foreign_counts` is False."""
    try:
        g = int(pgid)
    except (TypeError, ValueError):
        return False
    if isinstance(pgid, bool) or g <= 1:
        return False                                  # signal 0 sends nothing, but group 1 is never asked about
    try:
        os.killpg(g, 0)
        return True
    except PermissionError:
        return bool(foreign_counts)
    except OSError:
        return False


def end_group(pgid, proc=None, term_wait_s: float = 3.0, kill_wait_s: float = 1.0) -> str:
    """End a group: TERM, wait up to `term_wait_s` for it to go, then KILL. With no group of its own (pgid 0) the one
    process `proc` is terminated, then killed. Returns "group", "process" or "none". Never raises."""
    if _valid_group(pgid):
        signal_group(pgid, signal.SIGTERM)
        end = time.monotonic() + max(0.0, float(term_wait_s))
        while time.monotonic() < end and group_alive(pgid):
            if proc is not None:
                try:
                    proc.poll()                # reap a leader that exited, so a zombie does not hold the group up
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(0.05)
        if group_alive(pgid):
            signal_group(pgid, signal.SIGKILL)
            end = time.monotonic() + max(0.0, float(kill_wait_s))
            while time.monotonic() < end and group_alive(pgid):
                if proc is not None:
                    try:
                        proc.poll()
                    except Exception:  # noqa: BLE001
                        pass
                time.sleep(0.05)
        return "group"
    if proc is None:
        return "none"
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=max(0.1, float(term_wait_s)))
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        return "process"
    except Exception:  # noqa: BLE001
        return "none"


def stop_now(proc, sig=signal.SIGTERM) -> str:
    """One signal, no wait, to a child that is still running (the caller has just seen proc.poll() is None, so its leader
    is not yet reaped and its group can be read now). The group when it leads its own, else the one process. Returns
    "group", "process" or "none"; never raises."""
    try:
        if proc is None or proc.poll() is not None:
            return "none"
    except Exception:  # noqa: BLE001
        return "none"
    g = own_group(proc)
    if g and signal_group(g, sig):
        return "group"
    try:
        if sig == signal.SIGTERM:
            proc.terminate()
        elif sig == signal.SIGKILL:
            proc.kill()
        else:
            proc.send_signal(sig)
        return "process"
    except Exception:  # noqa: BLE001
        return "none"


def start_time(pid):
    """The process's start time in clock ticks since boot (/proc/<pid>/stat field 22), or None. Kept beside a pid that is
    written to a file, so a later process given the same number is not taken for it."""
    try:
        pid = int(pid)
        if pid <= 0:
            return None
        raw = Path("/proc/%d/stat" % pid).read_text(encoding="utf-8", errors="replace")
        return int(raw[raw.rindex(")") + 2:].split()[19])
    except (OSError, TypeError, ValueError, IndexError):
        return None


def signal_recorded(pid, sig, start) -> bool:
    """Signal the group of a pid that was READ from a record. Sent only when `start` was kept with it, the process still
    has that start time, and it leads its own group (a group id equal to its pid, not the caller's). False otherwise."""
    if start is None or start_time(pid) != start:
        return False
    g = own_group(pid)
    return signal_group(g, sig) if g else False
