"""A SOUND-SERVER CLIENT THE PROCESS STARTS DIES WITH THE PROCESS (G16b, the User 2026-11-08 via 1c; the house's 09-19 lesson).

PipeWire-pulse serves 64 clients. A `pactl subscribe` or a `parec` a process starts and then loses (SIGKILL, a crash, a test that exits)
lives on: pactl ignores SIGPIPE and never checks its writes, so a dead reader never ends it. On 09-19 the house held 31 of 64 slots that
way and read it as "no tiles"; the kit's own long-lived clients (her window's sound listener, Setup's question listener, the enrolment
recorders) were the same shape and carried none of the fix. Every long-lived client goes through here:

    crissa_audio_child.popen(["pactl", "subscribe"], stdout=PIPE, ...)   # = subprocess.Popen, but bound to its parent
    crissa_audio_child.stop(proc)                                         # terminate, then kill; safe on any exit path

Bound with `setpriv --pdeathsig TERM` (a kernel guarantee a SIGKILL of the parent cannot skip); where setpriv is absent (not Linux, or
a bare image) the plain Popen is returned and the safety net (lib/audio_orphans, swept by the launcher) is what is left. The binding is to
the THREAD that started the client: start it from a thread that lives as long as the client should.
Kill CRISSA_AUDIO_CHILD_BOUND=0 (plain Popen, as before).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

SETPRIV = "/usr/bin/setpriv"


def bound() -> bool:
    return (sys.platform.startswith("linux")
            and os.environ.get("CRISSA_AUDIO_CHILD_BOUND", "1").strip().lower() not in ("0", "off", "false", "no")
            and (os.path.exists(SETPRIV) or bool(shutil.which("setpriv"))))


def bound_argv(argv: list) -> list:
    argv = list(argv)
    if argv and os.path.basename(str(argv[0])) == "setpriv":
        return argv                                   # already bound
    if not bound():
        return argv
    return [SETPRIV if os.path.exists(SETPRIV) else (shutil.which("setpriv") or "setpriv"), "--pdeathsig", "TERM", *argv]


def popen(argv, **kw) -> "subprocess.Popen":
    return subprocess.Popen(bound_argv(argv), **kw)


def stop(proc, wait: float = 1.5) -> None:
    """End a client whatever state it is in; never raises."""
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(wait)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
