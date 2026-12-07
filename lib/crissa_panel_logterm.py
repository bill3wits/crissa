"""Following a log from the Control Panel's box (build 26, round 4; part of CRISSA_PANEL_V2).

Two small pieces, both pure enough to test:
- read_after(path, after): the new COMPLETE lines of a log file since byte offset `after` (the live tail the box polls).
- the terminal: ONE fixed command per log source, built HERE from a source the server found itself (a unit's own log file,
  or its journal), never from text a page sent; started in the first terminal program found (ptyxis, gnome-terminal, kgx,
  konsole, xterm). A web page cannot open a terminal, so the server does it, behind the same gate as Restart. The panel is a
  user service: a GNOME terminal is started through the session's own D-Bus (DBUS_SESSION_BUS_ADDRESS, XDG_RUNTIME_DIR);
  xterm needs DISPLAY (and XAUTHORITY), so those are read from `systemctl --user show-environment` at the moment of the
  press. No terminal found = the key copies the command instead. Test hook: CRISSA_PANEL_LOGTERM_RECORD=<file> appends the
  argv to that file and starts nothing.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

TERMINALS = ("ptyxis", "gnome-terminal", "kgx", "konsole", "xterm")
SESSION_ENV = ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY")
FOLLOW_CAP = 262144


def read_after(path, after, cap: int = FOLLOW_CAP) -> dict:
    """New complete lines of `path` from byte `after`. after None = start at the end (nothing yet, the end offset).
    A file that shrank (rotated) restarts at 0 and says reset. A half-written last line waits for the next read."""
    p = Path(path)
    try:
        size = p.stat().st_size
    except OSError as e:
        return {"ok": False, "error": "%s: %s" % (p.name, e.strerror or type(e).__name__)}
    if after is None:
        return {"ok": True, "lines": [], "end": size, "reset": False}
    after, reset = int(after), False
    if after > size or after < 0:
        after, reset = 0, True
    try:
        with p.open("rb") as fh:
            fh.seek(after)
            data = fh.read(min(cap, size - after))
    except OSError as e:
        return {"ok": False, "error": "%s: %s" % (p.name, e.strerror or type(e).__name__)}
    cut = data.rfind(b"\n")
    if cut < 0:
        return {"ok": True, "lines": [], "end": after, "reset": reset}
    chunk = data[:cut + 1]
    return {"ok": True, "lines": chunk.decode("utf-8", "replace").splitlines(), "end": after + len(chunk), "reset": reset}


def command_for(src: dict) -> "list | None":
    """The argv that follows this source; None when the source has no log of its own to follow."""
    if not src:
        return None
    if src.get("kind") == "file" and src.get("path"):
        return ["tail", "-n", "200", "-F", str(src["path"])]
    if src.get("kind") == "journal" and src.get("unit"):
        a = ["journalctl"]
        if (src.get("scope") or "user") == "user":
            a.append("--user")
        return a + ["-u", str(src["unit"]), "-f", "-n", "100", "--no-hostname"]
    return None


def find_terminal(which=shutil.which) -> "str | None":
    for t in TERMINALS:
        if which(t):
            return t
    return None


def terminal_argv(term: str, title: str, argv: list) -> list:
    if term == "ptyxis":
        return ["ptyxis", "--new-window", "--title", title, "--"] + argv
    if term == "gnome-terminal":
        return ["gnome-terminal", "--title", title, "--"] + argv
    if term == "kgx":
        return ["kgx", "-e", shlex.join(argv)]
    if term == "konsole":
        return ["konsole", "-e"] + argv
    return ["xterm", "-T", title, "-e"] + argv


def session_env(base=None, runner=subprocess.run) -> dict:
    env = dict(os.environ if base is None else base)
    try:
        out = runner(["systemctl", "--user", "show-environment"], capture_output=True, text=True, timeout=5).stdout or ""
        for ln in out.splitlines():
            k, _, v = ln.partition("=")
            if k in SESSION_ENV and v:
                env.setdefault(k, v)
    except Exception:  # noqa: BLE001 - a missing systemctl just leaves the environment as it is
        pass
    return env


def start(src: dict, title: str, *, which=shutil.which, launch=None, env=None) -> dict:
    """Start the terminal. Always returns the command (for the copy fallback); `started` says whether a window was asked for."""
    argv = command_for(src)
    if argv is None:
        return {"ok": False, "started": False, "error": "this one has no log of its own to follow"}
    out = {"ok": True, "command": shlex.join(argv), "started": False}
    rec = os.environ.get("CRISSA_PANEL_LOGTERM_RECORD", "")
    term = find_terminal(which)
    if term is None:
        return dict(out, ok=False, error="no terminal program found (ptyxis, gnome-terminal, kgx, konsole, xterm); the command is given to copy")
    full = terminal_argv(term, title, argv)
    out["terminal"] = term
    if rec:
        with open(rec, "a") as fh:
            fh.write(json.dumps(full) + "\n")
        return dict(out, started=True, recorded=True)
    try:
        (launch or (lambda a, e: subprocess.Popen(a, env=e, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.DEVNULL, start_new_session=True)))(full, env if env is not None else session_env())
    except OSError as e:
        return dict(out, ok=False, error="could not start %s: %s" % (term, e.strerror or e))
    return dict(out, started=True)
