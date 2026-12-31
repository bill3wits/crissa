"""Who restarts the launcher itself (2026-10-06): Crissa's launcher as a service of the person's own login.

The launcher (scripts/crissa.py) restarts its lanes (lib/crissa_watch). When its PLAYER dies it stops the whole
group and exits 1; this service is what starts it again, so nothing Crissa runs is left with no one to restart it:

    Linux  a systemd USER unit, ~/.config/systemd/user/crissa-launcher.service, enabled for the login
           (default.target), Restart=on-failure, RestartSec=5, at most 5 starts in 10 minutes. A bad setup (exit 2)
           or a taken port (exit 3) is not retried (RestartPreventExitStatus): retrying cannot fix either.
    macOS  a launchd agent, ~/Library/LaunchAgents/com.crissa.launcher.plist, RunAtLoad and KeepAlive
           {SuccessfulExit: false} (started again after a failing exit), ThrottleInterval 10. launchd has no
           "do not retry this code", so under launchd the launcher exits 0 for a bad setup or a taken port (the
           reason is still written). UNVERIFIED: written and unit-tested, never run on a Mac here.

Init installs it when a first boot finishes (lib/crissa_init), and by hand:
    python3 scripts/crissa.py --service install     # write it and enable it for the login (started now only when
                                                    # no launcher is running: it would find its own ports taken)
    python3 scripts/crissa.py --service status      # JSON: installed, enabled, state, restarts, the last reason
    python3 scripts/crissa.py --uninstall           # stop it, disable it and remove its file (= --service uninstall)

WHY IT RESTARTED: the launcher writes <crissa home>/launcher.json (pid, how it runs, how many runs, and the last
run's end: exit code and why, e.g. "the player stopped (exit -9): its log ends ...") and appends each start and end
to <crissa home>/logs/launcher.log. A run that ended without a word (SIGKILL, power) is named as such by the next.
The Control Panel's launcher tile reads that file and the service manager's own state (lib/crissa_service.status).
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

try:
    from crissa_home import HOME
except ImportError:  # imported by path from a test or a tool
    HOME = Path(os.environ.get("CRISSA_HOME") or (Path.home() / ".crissa")).expanduser()

ROOT = Path(__file__).resolve().parent.parent
UNIT = "crissa-launcher.service"
LABEL = "com.crissa.launcher"
STATE = "launcher.json"
RUNS_LOG = "launcher.log"
NO_RETRY = (2, 3)                 # a bad setup, a taken port: a retry cannot fix them
Runner = Callable[[list, float], "tuple[int, str, str]"]


def default_run(argv: list, timeout: float = 30.0) -> "tuple[int, str, str]":
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after %.0fs" % timeout
    except OSError as e:
        return 127, "", "%s: %s" % (type(e).__name__, e)


def manager(platform: str | None = None) -> str | None:
    p = platform or sys.platform
    return "systemd" if p.startswith("linux") else ("launchd" if p == "darwin" else None)


def unit_dir(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("CRISSA_SYSTEMD_USER_DIR") or (Path.home() / ".config" / "systemd" / "user")).expanduser()


def agent_dir(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("CRISSA_LAUNCHAGENTS_DIR") or (Path.home() / "Library" / "LaunchAgents")).expanduser()


def service_file(platform: str | None = None, env=None) -> Path | None:
    m = manager(platform)
    if m == "systemd":
        return unit_dir(env) / UNIT
    if m == "launchd":
        return agent_dir(env) / (LABEL + ".plist")
    return None


def under(env=None) -> str:
    """How this launcher runs: systemd, launchd or hand (the unit and the agent set CRISSA_SERVICE)."""
    env = os.environ if env is None else env
    s = str(env.get("CRISSA_SERVICE") or "").strip().lower()
    return s if s in ("systemd", "launchd") else "hand"


def launch_argv(args: list, python: str | None = None) -> list:
    """The command the service runs: this python, this launcher, the person's own flags, never --plan. --no-open only
    when the person gave it (2026-10-10, .101 finding T: the service always added it, so a first boot under the service
    never opened Setup; the launcher opens /init once, in the person's graphical session the unit carries)."""
    keep = [a for a in args if a != "--plan"]
    return [python or sys.executable, str(ROOT / "scripts" / "crissa.py"), *keep]


def _sd_quote(s: str, exec_: bool = True) -> str:
    """One quoted word for a unit file: C escapes for \\ " and newline, %% for a specifier, and on an ExecStart= line
    $$ for a dollar (systemd expands $VAR there; in Environment= a dollar means nothing and stays as it is)."""
    s = str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("%", "%%")
    if exec_:
        s = s.replace("$", "$$")
    return '"%s"' % s


# ---- ONE LAUNCH FOR EVERY CHILD, IN BOTH MODES (the User 2026-10-10, the first real-hardware test on .101) -----------
# On a desktop the launcher hands off to systemd user units (each child its own crissa-<name>.service), and every
# acceptance and trial before had run in process mode (the sandbox has no user bus). The units carried six prefixes
# only and dropped any name with TOKEN in it, so Register's switches (HOUSE_REGISTER_TOKEN, RAIL_REGISTER_TOKEN), every
# RAIL_*, VO_* and EAR_BRIDGE_* address the plan gives and the person's own settings never reached a child: Voice ID
# refused ("RAIL_REGISTER_TOKEN is off") and said the camera was busy. Now both modes start a child from child_launch():
# the same argv, the same working directory and the same environment, key by key. Two things a unit file never holds:
#   SYSTEMD_OWN   what systemd sets for each run of a unit itself (its invocation id, journal stream, main pid);
#   a secret-named variable (KEY, TOKEN, SECRET or PASSWORD in its name): it goes to a 0600 file under the state home
#                 (<home>/run/units/<unit>.env) that the unit reads with EnvironmentFile=, so it still arrives.
# The handoff carries the person's environment to the launcher's own unit the same way (carried_env), less what only
# a terminal has (SESSION_ONLY). tests/test_crissa_service_parity.py renders every unit and compares them with the
# process-mode plan; scripts/public-loops-accept.py does it again on each exported pack.
SECRET_MARKS = ("KEY", "TOKEN", "SECRET", "PASSWORD")
SYSTEMD_OWN = frozenset((
    "INVOCATION_ID", "JOURNAL_STREAM", "MANAGERPID", "SYSTEMD_EXEC_PID", "NOTIFY_SOCKET", "LISTEN_PID",
    "LISTEN_FDS", "LISTEN_FDNAMES", "WATCHDOG_PID", "WATCHDOG_USEC", "MAINPID", "SERVICE_RESULT", "EXIT_CODE",
    "EXIT_STATUS", "MONITOR_SERVICE_RESULT", "MONITOR_EXIT_CODE", "MONITOR_EXIT_STATUS", "MONITOR_INVOCATION_ID",
    "MONITOR_UNIT", "TRIGGER_UNIT", "TRIGGER_PATH", "TRIGGER_TIMER_REALTIME_USEC", "TRIGGER_TIMER_MONOTONIC_USEC",
    "RUNTIME_DIRECTORY", "STATE_DIRECTORY", "CACHE_DIRECTORY", "LOGS_DIRECTORY", "CONFIGURATION_DIRECTORY",
    "CREDENTIALS_DIRECTORY", "MEMORY_PRESSURE_WATCH", "MEMORY_PRESSURE_WRITE", "SYSTEMD_NSS_DYNAMIC_BYPASS"))
# what only a terminal session has: not carried into a login service (it has no terminal)
SESSION_ONLY = frozenset((
    "TERM", "COLORTERM", "SHELL", "PWD", "OLDPWD", "SHLVL", "_", "LS_COLORS", "LESSOPEN", "LESSCLOSE", "COLUMNS",
    "LINES", "PS1", "PS2", "PS4", "PROMPT_COMMAND", "HISTFILE", "HISTSIZE", "HISTFILESIZE", "HISTCONTROL", "MAIL",
    "SSH_CLIENT", "SSH_CONNECTION", "SSH_TTY", "TMUX", "TMUX_PANE", "STY", "WINDOW", "WINDOWID", "TERM_PROGRAM",
    "TERM_PROGRAM_VERSION", "VTE_VERSION", "GNOME_TERMINAL_SCREEN", "GNOME_TERMINAL_SERVICE", "KONSOLE_DBUS_SERVICE",
    "KONSOLE_DBUS_SESSION", "KONSOLE_DBUS_WINDOW", "KONSOLE_VERSION", "PYTEST_CURRENT_TEST"))
# the launcher's service sets these itself (unit_text); the hand values do not cross
LAUNCHER_SETS = ("CRISSA_SERVICE", "PYTHONUNBUFFERED", "ORT_DISABLE_TELEMETRY")   # CRISSA_OPEN is the person's, and crosses (finding T)
LAUNCHER_ENV_KEYS = "CRISSA_LAUNCHER_ENV_KEYS"     # the person's names, handed to the player for Init's install

# THE LIVE SESSION'S DISPLAY KEYS (the User 2026-10-24, .101 on 1.0.0: after a reboot `systemctl --user start
# crissa-launcher` left the Wall in a crash loop - `couldn't connect to display ":0"` - because every child unit still
# carried the INSTALL session's XAUTHORITY (/run/user/1000/.mutter-Xwaylandauth.6CBGX3) while the new login's was
# ...QIDSX3; a hand start rewrote the units with the live key and the Wall came up; round 36 saw the same loop after a
# GNOME Shell crash). A unit file is a snapshot of one session; these keys belong to the session that is up NOW. So
# every start path reads them live - the user manager's environment (`systemctl --user show-environment`, where
# gnome-session / mutter import DISPLAY, WAYLAND_DISPLAY and the Xwayland XAUTHORITY at each login), gaps filled from
# the session's own gnome-shell (/proc/<pid>/environ, this uid) - and lays them over the launcher's environment at its
# start (adopt_live_session) and over each child's at its start (child_launch). Kill: CRISSA_LIVE_SESSION_ENV=0 (the
# unit's snapshot, as 1.0.0).
SESSION_KEYS = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR",
                "XDG_SESSION_TYPE")
SESSION_SHELLS = ("gnome-shell",)       # the process whose environment IS the live session (its /proc/<pid>/environ)
LIVE_SESSION_SWITCH = "CRISSA_LIVE_SESSION_ENV"

# WHAT A HAND START CARRIES INTO THE SERVICE (the User 2026-10-24, .101: CRISSA_LAUNCHER_ENV_KEYS listed CLAUDE_CODE_*
# because he started her from a Claude shell - the units carried that shell's WHOLE environment). The handoff carries
# the names she reads, not everything: her own switches by prefix, the session and locale keys by name, the toolchain
# and proxy names, and whatever the person adds in CRISSA_CARRY_ENV_EXTRA (names or prefixes ending in _, comma-
# separated). Kill: CRISSA_CARRY_ENV=all carries every name as 1.0.0 did (less SESSION_ONLY / SYSTEMD_OWN).
CARRY_PREFIXES = ("CRISSA_", "CRISSA_", "HOUSE_", "RAIL_", "VO_", "EAR_BRIDGE_", "KREW_", "XDG_", "LC_",
                  "GTK_", "GDK_", "QT_", "PYTHON", "CUDA_", "NVIDIA_", "HF_", "OMP_", "MKL_", "SSL_", "REQUESTS_",
                  "PULSE_", "PIPEWIRE_", "SDL_", "TORCH_", "XAI_", "OPENAI_", "ANTHROPIC_", "STRIPE_")
CARRY_NAMES = frozenset(("PATH", "HOME", "USER", "LOGNAME", "LANG", "LANGUAGE", "TZ", "TMPDIR", "VIRTUAL_ENV",
                         "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR",
                         "XDG_SESSION_TYPE", "http_proxy", "https_proxy", "no_proxy", "all_proxy", "HTTP_PROXY",
                         "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "CURL_CA_BUNDLE", "LD_LIBRARY_PATH", "LIBGL_ALWAYS_SOFTWARE"))
CARRY_SWITCH = "CRISSA_CARRY_ENV"
CARRY_EXTRA = "CRISSA_CARRY_ENV_EXTRA"


def live_session_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(LIVE_SESSION_SWITCH, "1")).strip().lower() not in ("0", "off", "false", "no")


def _parse_env_lines(text: str) -> dict:
    out = {}
    for line in (text or "").splitlines():
        if "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            k = k.strip()
            if k:
                out[k] = v
    return out


def _shell_proc_env(proc: Path | None = None, uid: int | None = None) -> dict:
    """The live session's gnome-shell environment, from /proc (this uid). {} where there is none to read."""
    proc = Path("/proc") if proc is None else proc
    uid = os.getuid() if uid is None else uid
    try:
        pids = [d for d in proc.iterdir() if d.name.isdigit()]
    except OSError:
        return {}
    for d in pids:
        try:
            if d.stat().st_uid != uid:
                continue
            if (d / "comm").read_text().strip() not in SESSION_SHELLS:
                continue
            raw = (d / "environ").read_bytes()
        except OSError:
            continue
        out = {}
        for item in raw.split(b"\0"):
            if b"=" in item:
                k, _, v = item.partition(b"=")
                out[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
        return out
    return {}


def live_session_env(run: Runner = default_run, proc_env=None, env=None) -> dict:
    """The display keys of the session that is up now: the user manager's environment first (what the login imported),
    the live gnome-shell's /proc environment for a key it lacks. Only SESSION_KEYS, only those found. {} when off or
    nothing answers (the caller keeps what it has)."""
    if not live_session_on(env):
        return {}
    found = {}
    try:
        rc, so, _se = run(["systemctl", "--user", "show-environment"], 5.0)
        if rc == 0:
            found = _parse_env_lines(so)
    except Exception:  # noqa: BLE001  no user manager here: the shell's own environment alone
        found = {}
    out = {k: found[k] for k in SESSION_KEYS if found.get(k)}
    if len(out) < len(SESSION_KEYS):
        shell = _shell_proc_env() if proc_env is None else proc_env
        for k in SESSION_KEYS:
            if k not in out and shell.get(k):
                out[k] = shell[k]
    return out


def adopt_live_session(env=None, session: dict | None = None, run: Runner = default_run) -> dict:
    """At the launcher's start: the live session's display keys laid over its own environment (in place; os.environ by
    default). Returns {key: (old, new)} for what changed, so the launcher can say it."""
    e = os.environ if env is None else env
    live = live_session_env(run) if session is None else dict(session)
    changed = {}
    for k, v in live.items():
        if e.get(k) != v:
            changed[k] = (e.get(k), v)
            e[k] = v
    return changed


def secret_name(name: str) -> bool:
    up = str(name).upper()
    return any(m in up for m in SECRET_MARKS)


# NOTHING PHONES OUT BY ITSELF (b31 S45, 12-26; the User: "nothing phones out by itself"; "Can we disable those in MIT code? ... Let User
# enable them if they need what they unlock?"). onnxruntime 1.29+ reports to mobile.events.data.microsoft.com at every start of every
# process that loads it, from inside the library, where the kit's own offline question cannot see it. Its own documented switch,
# ORT_DISABLE_TELEMETRY=1, must be in the environment BEFORE the process starts. This is the one place the kit decides it: every
# child (a unit or a Popen), the launcher's own unit, the login-window unit and the nightly unit take it from here. Only the User's
# own CRISSA_LIBRARY_TELEMETRY=1 lets the library report (ships 0).
LIBRARY_TELEMETRY_SWITCH = "CRISSA_LIBRARY_TELEMETRY"
LIBRARY_TELEMETRY_VAR = "ORT_DISABLE_TELEMETRY"


def library_env(env: dict | None = None) -> dict:
    """{ORT_DISABLE_TELEMETRY: "1"} unless the User turned CRISSA_LIBRARY_TELEMETRY to exactly "1"; then {}."""
    e = os.environ if env is None else env
    if str(e.get(LIBRARY_TELEMETRY_SWITCH, "0")).strip() == "1":
        return {}
    return {LIBRARY_TELEMETRY_VAR: "1"}


def child_launch(argv: list, kid_env: dict | None, base: dict | None = None, session: dict | None = None) -> dict:
    """THE one record of how a child starts, in process mode (Popen) and in service mode (its unit): argv, the working
    directory and the whole environment - the launcher's own, then the LIVE session's display keys (live_session_env;
    read now, at this child's start, never the launcher's snapshot: 2026-10-24), then what the plan gives this child.
    `session` names those keys outright (a test); None reads them when `base` is the launcher's own environment."""
    if session is None and base is None:
        session = live_session_env()
    base = os.environ if base is None else base
    merged = dict(base)
    merged.update(session or {})
    merged.update(kid_env or {})
    merged.update(library_env(merged))
    env = {str(k): str(v) for k, v in merged.items() if v is not None}
    return {"argv": [str(a) for a in argv], "cwd": str(ROOT), "env": env}


def unit_env_split(env: dict) -> "tuple[dict, dict]":
    """(inline, secret): what a unit file says with Environment= and what goes to its 0600 EnvironmentFile. The keys
    systemd sets for each run are in neither."""
    inline, secret = {}, {}
    for k, v in (env or {}).items():
        if v is None or k in SYSTEMD_OWN:
            continue
        (secret if secret_name(k) else inline)[str(k)] = str(v)
    return inline, secret


def carried_env(env: dict | None = None) -> dict:
    """What the hand start hands to the launcher's service: the person's environment, less what only a terminal has
    and what systemd sets itself. Init's install from the player (which is a child, with the plan's keys on top) carries
    only the names the launcher passed it (CRISSA_LAUNCHER_ENV_KEYS)."""
    env = os.environ if env is None else env
    names = None
    raw = env.get(LAUNCHER_ENV_KEYS)
    if raw:
        try:
            names = set(json.loads(raw))
        except ValueError:
            names = None
    out = {}
    for k, v in env.items():
        if v is None or k in SESSION_ONLY or k in SYSTEMD_OWN or k in LAUNCHER_SETS or k == LAUNCHER_ENV_KEYS:
            continue
        if names is not None and k not in names:
            continue
        if names is None and not carried_name(k, env):
            continue
        out[str(k)] = str(v)
    return out


def _carry_extra(env: dict) -> "tuple[set, tuple]":
    names, prefixes = set(), []
    for w in str(env.get(CARRY_EXTRA, "")).replace(";", ",").split(","):
        w = w.strip()
        if not w:
            continue
        (prefixes.append if w.endswith("_") else names.add)(w)
    return names, tuple(prefixes)


def carried_name(name: str, env: dict | None = None) -> bool:
    """Is this one of the names a hand start carries into the service (CARRY_PREFIXES / CARRY_NAMES / the person's
    CRISSA_CARRY_ENV_EXTRA)? Everything, when CRISSA_CARRY_ENV=all (1.0.0's way)."""
    e = os.environ if env is None else env
    if str(e.get(CARRY_SWITCH, "")).strip().lower() in ("all", "1", "everything"):
        return True
    if name in CARRY_NAMES or name.startswith(CARRY_PREFIXES):
        return True
    extra_names, extra_prefixes = _carry_extra(e)
    return name in extra_names or (bool(extra_prefixes) and name.startswith(extra_prefixes))


def env_file_path(home: Path | None, unit: str) -> Path:
    return Path(home or HOME) / "run" / "units" / (unit + ".env")


def _env_file_quote(v: str) -> str:
    # systemd's EnvironmentFile: inside double quotes a backslash escapes " \ ` $; a raw newline stays in the value
    out = []
    for ch in str(v):
        out.append("\\" + ch if ch in '"\\`$' else ch)
    return '"%s"' % "".join(out)


def env_file_text(pairs: dict) -> str:
    return "".join("%s=%s\n" % (k, _env_file_quote(v)) for k, v in sorted(pairs.items()))


def write_env_file(path: Path, pairs: dict) -> Path:
    """Write the 0600 file a unit reads (EnvironmentFile=), its folder 0700, atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(env_file_text(pairs))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


def _launcher_pairs(home: Path | None, env=None) -> dict:
    pairs = carried_env(env)
    pairs.update(CRISSA_SERVICE="", PYTHONUNBUFFERED="1")
    if (env or {}).get("CRISSA_HOME") or home:
        pairs["CRISSA_HOME"] = str(home or (env or {}).get("CRISSA_HOME"))
    return pairs


def _env_pairs(home: Path | None, env=None) -> dict:
    """The launcher service's environment (both managers): the person's, carried (carried_env)."""
    return _launcher_pairs(home, os.environ if env is None else env)


STOPS_LOG = "launcher-stops.log"          # <home>/run/: one line per end of the service's main process (ExecStopPost)


def stops_log(home: Path | None = None) -> Path:
    return Path(home or HOME) / "run" / STOPS_LOG


def unit_text(argv: list, home: Path | None = None, env=None, env_file: Path | None = None) -> str:
    """The launcher's own unit. A secret-named variable goes to `env_file` (written by install), never in here.

    WHY IT STOPPED, IN SYSTEMD'S OWN WORDS (the User 2026-10-10, .101: a stop on purpose read as "killed (SIGKILL, out
    of memory) or the machine stopped"): ExecStopPost appends `<epoch> $SERVICE_RESULT $EXIT_CODE $EXIT_STATUS` to
    <home>/run/launcher-stops.log after every end of the main process - a stop, a crash, an out-of-memory kill, a stop
    that timed out - and the next start reads it (launcher_started)."""
    pairs = dict(_env_pairs(home, env), CRISSA_SERVICE="systemd")
    pairs.update(library_env(pairs))
    inline, secret = unit_env_split(pairs)
    envs = "".join("Environment=%s\n" % _sd_quote("%s=%s" % kv, exec_=False) for kv in inline.items())
    if secret and env_file is not None:
        envs += "EnvironmentFile=%s\n" % str(env_file).replace("%", "%%")
    return ("[Unit]\n"
            "Description=Crissa launcher: the player, the voice, the ear and the aligner (lib/crissa_service)\n"
            "After=pipewire-pulse.service\n"
            "StartLimitIntervalSec=600\n"
            "StartLimitBurst=5\n\n"
            "[Service]\n"
            "Type=simple\n"
            "WorkingDirectory=%s\n%s"            # a bare path: systemd takes no quotes here
            "ExecStart=%s\n"
            "Restart=on-failure\n"
            "RestartSec=5\n"
            "RestartPreventExitStatus=%s\n"
            "KillMode=mixed\n"
            "TimeoutStopSec=20\n"
            "ExecStopPost=/bin/sh -c %s\n\n"
            "[Install]\n"
            "WantedBy=default.target\n") % (str(ROOT).replace("%", "%%"), envs, " ".join(_sd_quote(a) for a in argv),
                                            " ".join(str(c) for c in NO_RETRY), _sd_quote(stop_record_cmd(home)))


_ENV_LINE = re.compile(r'^Environment="?([A-Za-z_][A-Za-z0-9_]*)=')


def drop_filled_pins(text: str, filled) -> "tuple[str, list]":
    """The unit text without the Environment= lines whose name the kit's own defaults / tuning files fill (a unit written
    before 1.0.28 pinned them, so a later default change never reached the install). Nothing else is touched; with none to
    drop the text comes back byte for byte. (text, [names dropped])."""
    out, gone = [], []
    for line in text.splitlines(keepends=True):
        m = _ENV_LINE.match(line)
        if m and m.group(1) in filled:
            gone.append(m.group(1))
            continue
        out.append(line)
    return ("".join(out) if gone else text), gone


def refresh_launcher_unit(home: Path | None, filled, *, unit_file: Path | None = None, run: Runner = default_run,
                          env=None) -> dict:
    """ONE-TIME, SAFE: drop the filled-name pins from an existing install's launcher unit (done at the launcher's own
    start; never starts, stops or restarts anything: the unit reads the file at its next start). A dated backup is kept
    beside it, the file is replaced whole, `systemd --user daemon-reload` is asked, and a marker under the state home says
    it is done. Kill CRISSA_UNIT_REFRESH=0. Never raises."""
    e = os.environ if env is None else env
    out = {"removed": [], "why": ""}
    try:
        if str(e.get("CRISSA_UNIT_REFRESH", "1")).strip().lower() in ("0", "off", "false", "no"):
            out["why"] = "off"
            return out
        home = Path(home or HOME)
        f = unit_file if unit_file is not None else service_file(None, env)
        if f is None or not Path(f).is_file():
            out["why"] = "no unit file"
            return out
        marker = home / "run" / "launcher-unit-refreshed.json"
        if marker.is_file():
            out["why"] = "already done"
            return out
        f = Path(f)
        text = f.read_text(encoding="utf-8")
        if str(ROOT).replace("%", "%%") not in text:        # another install's unit (a scratch run beside it): never touched
            out["why"] = "another install's unit"
            return out
        new, gone = drop_filled_pins(text, set(filled or ()))
        if gone:
            bak = f.with_name("%s.bak-%s" % (f.name, time.strftime("%Y%m%d-%H%M%S")))
            bak.write_text(text, encoding="utf-8")
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(new, encoding="utf-8")
            os.replace(tmp, f)
            run(_sd("daemon-reload"), 30.0)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"at": time.time(), "removed": gone}), encoding="utf-8")
        out["removed"] = gone
    except Exception as ex:  # noqa: BLE001
        out["why"] = type(ex).__name__
    return out


def stop_record_cmd(home: Path | None = None) -> str:
    """The shell line ExecStopPost runs (systemd's quoting is added by _sd_quote): one line per end, never an error."""
    import shlex
    log = stops_log(home)
    return ('mkdir -p %s && echo "$(date +%%s) $SERVICE_RESULT $EXIT_CODE $EXIT_STATUS" >> %s || true'
            % (shlex.quote(str(log.parent)), shlex.quote(str(log))))


# START CRISSA WHEN I LOG IN is the person's choice (the User 2026-10-10, .101 finding L), asked on Init's last step and
# kept in <crissa home>/login.json {"on"}. The default is OFF: on .101 the installed service came back at every login -
# on that first run with the full-screen desk Wall - and on a computer someone uses every day an app that starts itself
# unasked is a surprise. Off, the service is still installed (it brings Crissa back after a crash, and a start by hand
# hands to it); it is only not started by the login. CRISSA_LOGIN=1|0 overrides the file.
LOGIN_FILE = "login.json"
LOGIN_DEFAULT = False
LOGIN_WHY = ("off unless you choose it: Crissa starts when you start her (python3 scripts/crissa.py, or the launcher "
             "icon); on, she starts when this computer turns on (her window opens when you log in)")


# (b30 M3; his 12-16 'make any system like mine have same experience at boot by default'): SETUP'S BOX STARTS TICKED. When Setup
# reaches its last step and the person has not chosen, the choice it records is ON (power-on start, as his own box runs since 11-09);
# the box is on the page and unticking it is the 10-10 choice, kept. A service installed by hand outside Setup (--service install)
# still follows LOGIN_DEFAULT (off). CRISSA_LOGIN_PRESET=0: the box starts unticked and nothing is recorded (as 29).
PRESET_ENV = "CRISSA_LOGIN_PRESET"


def login_preset(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(PRESET_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def login_chosen(home: Path | None = None, env=None) -> bool:
    """True when the person (or CRISSA_LOGIN) has made the choice; False = nothing recorded yet."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_LOGIN") or "").strip().lower() in ("1", "on", "true", "yes", "0", "off", "false", "no"):
        return True
    return "on" in _read(Path(home or HOME) / LOGIN_FILE)


def login_wanted(home: Path | None = None, env=None) -> bool:
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_LOGIN") or "").strip().lower()
    if raw in ("1", "on", "true", "yes"):
        return True
    if raw in ("0", "off", "false", "no"):
        return False
    got = _read(Path(home or HOME) / LOGIN_FILE)
    return bool(got.get("on")) if "on" in got else LOGIN_DEFAULT


# HER WINDOW AT LOGIN (power-on start): a tiny oneshot user unit wanted by graphical-session.target. A boot-time launcher has
# no display, so it holds the desk Wall (scripts/crissa.py boot_headless); this unit runs `crissa.py --attach-session` when
# the person logs in, which asks the launcher to start the held Wall and opens her window. Written with the launcher's unit and
# enabled/disabled with the login choice. Kill CRISSA_BOOT_HEADLESS=0 (no hold, no unit use).
WINDOW_UNIT = "crissa-window.service"


def window_unit_file(env=None) -> "Path | None":
    f = service_file("linux", env)
    return f.with_name(WINDOW_UNIT) if f else None


def window_unit_text(python: str | None = None) -> str:
    return ("[Unit]\n"
            "Description=Crissa window: starts the desk Wall and opens her window when you log in (lib/crissa_service)\n"
            "After=graphical-session.target %s\n"
            "PartOf=graphical-session.target\n\n"
            "[Service]\n"
            "Type=oneshot\n"
            "WorkingDirectory=%s\n"
            "%s"
            "ExecStart=%s\n\n"
            "[Install]\n"
            "WantedBy=graphical-session.target\n") % (
        UNIT, str(ROOT).replace("%", "%%"),
        "".join("Environment=%s\n" % kv for kv in ("%s=%s" % (k, v) for k, v in library_env().items())),
        " ".join(_sd_quote(a) for a in [python or sys.executable, str(ROOT / "scripts" / "crissa.py"), "--attach-session"]))


def _write_desk_timer(unit_folder: Path, python: str | None = None) -> list:
    """(the desk, 12-14) the nightly desk's timer and its service, the same two units for every install; the timer does nothing until the User's setting
    (tools settings, key `desk`) says on. Kill CRISSA_DESK=0 (nothing written). Returns the step that enables the timer."""
    if os.environ.get("CRISSA_DESK", "1").strip().lower() in ("0", "off", "false", "no"):
        return []
    try:
        import crissa_desk_units as DU
        unit_folder.joinpath(DU.TIMER).write_text(DU.timer_text(), encoding="utf-8")
        unit_folder.joinpath(DU.SERVICE).write_text(DU.service_text(str(ROOT / "scripts" / "desk-round.py"), python or sys.executable), encoding="utf-8")
    except (OSError, ImportError):
        return []
    return [_sd("enable", "--now", DU.TIMER)]


def _remove_desk_timer(unit_folder: Path, run) -> None:
    try:
        import crissa_desk_units as DU
    except ImportError:
        return
    if unit_folder.joinpath(DU.TIMER).exists():
        run(_sd("disable", "--now", DU.TIMER), 30.0)
    for n in (DU.TIMER, DU.SERVICE):
        try:
            unit_folder.joinpath(n).unlink()
        except OSError:
            pass


def _window_steps(on: bool, env=None) -> list:
    f = window_unit_file(env)
    return [_sd("enable" if on else "disable", WINDOW_UNIT)] if (f and f.exists()) else []


# START AT POWER-ON (the User 2026-11-08: "yes make it start at power-on"). On Linux the user's units start at BOOT, not at
# login, only while the account lingers (`loginctl enable-linger`; polkit lets a person set it for themselves). set_login(on)
# therefore also turns linger on; set_login(off) turns it off ONLY when Crissa turned it on (a machine whose account already
# lingered - its brains and gateways start at power-on because of that - is left as it is). If linger is refused the choice
# falls back to "starts when you log in", with the reason. macOS: launchd's RunAtLoad runs at login (no change). Kill
# CRISSA_LINGER=0 (login only, as before). The record: login.json {"linger_was", "linger_by_crissa"}.
def linger_on() -> bool:
    return os.environ.get("CRISSA_LINGER", "1").strip().lower() not in ("0", "off", "false", "no")


def _login_user() -> str:
    import getpass
    return getpass.getuser()


def linger_state(run: Runner = default_run) -> "bool | None":
    """Does this account linger now (True / False), or None when it cannot be asked."""
    rc, so, _se = run(["loginctl", "show-user", _login_user(), "-p", "Linger", "--value"], 10.0)
    if rc != 0:
        return None
    return so.strip().lower() == "yes"


def _linger_set(on: bool, run: Runner) -> "tuple[bool, str]":
    rc, so, se = run(["loginctl", "enable-linger" if on else "disable-linger", _login_user()], 20.0)
    return rc == 0, "" if rc == 0 else (se or so).strip()[:160]


def _apply_linger(on: bool, prev: dict, run: Runner) -> dict:
    """What set_login does about linger; returns the fields to record and the words to say."""
    if not linger_on():
        return {"linger_was": prev.get("linger_was"), "linger_by_crissa": bool(prev.get("linger_by_crissa")),
                "linger_note": ""}
    if on:
        now = linger_state(run)
        if now:
            # lingering already: if Crissa's own earlier "on" did it, that stays Crissa's; else it was the person's
            mine = bool(prev.get("linger_by_crissa"))
            return {"linger_was": prev.get("linger_was") if mine else True, "linger_by_crissa": mine,
                    "linger_note": "", "linger": True}
        ok, why = _linger_set(True, run)
        if ok:
            return {"linger_was": False, "linger_by_crissa": True, "linger_note": "", "linger": True}
        return {"linger_was": now, "linger_by_crissa": False, "linger": False,
                "linger_note": "starts when you log in instead: this computer would not let Crissa start before login (%s)"
                % (why or "no reason given")}
    if prev.get("linger_by_crissa") and prev.get("linger_was") is False:
        ok, why = _linger_set(False, run)
        return {"linger_was": None, "linger_by_crissa": not ok, "linger": not ok,
                "linger_note": "" if ok else "Crissa could not turn start-before-login off again: %s" % why}
    return {"linger_was": prev.get("linger_was"), "linger_by_crissa": False, "linger_note": "left start-before-login as it was "
            "(it was on before Crissa)" if prev.get("linger_was") else ""}


def set_login(on: bool, *, home: Path | None = None, run: Runner = default_run, platform: str | None = None,
              env=None, by: str = "") -> dict:
    """Record the choice and apply it to the installed service now (systemd: enable / disable + linger; launchd: RunAtLoad)."""
    home = Path(home or HOME)
    prev = _read(home / LOGIN_FILE)
    m = manager(platform)
    lg: dict = {}
    if m == "systemd":
        lg = _apply_linger(bool(on), prev, run)
    _write(home / LOGIN_FILE, {"on": bool(on), "by": str(by)[:20], "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                               "linger_was": lg.get("linger_was"), "linger_by_crissa": bool(lg.get("linger_by_crissa"))})
    f = service_file(platform, env)
    out = {"ok": True, "on": bool(on), "manager": m, "installed": bool(f and f.exists())}
    if not out["installed"]:
        out["note"] = "kept; it applies when the service is installed (Init's last step installs it)"
        return out
    if m == "systemd":
        rc, so, se = run(_sd("enable" if on else "disable", UNIT), 30.0)
        if rc != 0:
            out.update(ok=False, error=(se or so).strip()[:200])
        else:
            for step in _window_steps(bool(on), env):
                run(step, 30.0)
    elif m == "launchd":
        try:
            d = plistlib.loads(f.read_bytes())
            d["RunAtLoad"] = bool(on)
            f.write_bytes(plistlib.dumps(d))
        except (OSError, ValueError) as e:
            out.update(ok=False, error="%s: %s" % (type(e).__name__, e))
    if m == "systemd" and on and lg.get("linger"):
        words = "Crissa starts when this computer turns on."
    elif on and lg.get("linger_note"):
        words = "Crissa starts at each login (%s)." % lg["linger_note"]
    else:
        words = "Crissa starts at each login." if on else "Crissa does not start by herself; start her when you want her."
    if not on and lg.get("linger_note"):
        words += " " + lg["linger_note"] + "."
    out["linger"] = bool(lg.get("linger"))
    out["note"] = words if out["ok"] else "The choice is kept, but the service did not take it: %s" % out.get("error")
    return out


def plist_bytes(argv: list, home: Path | None = None, env=None) -> bytes:
    pairs = dict(_env_pairs(home, env), CRISSA_SERVICE="launchd")
    pairs.update(library_env(pairs))
    logs = Path(home or HOME) / "logs"
    return plistlib.dumps({"Label": LABEL, "ProgramArguments": [str(a) for a in argv],
                           "WorkingDirectory": str(ROOT), "EnvironmentVariables": pairs,
                           "RunAtLoad": login_wanted(home, env), "KeepAlive": {"SuccessfulExit": False},
                           "ThrottleInterval": 10,
                           "ProcessType": "Interactive",
                           "StandardOutPath": str(logs / "launcher-service.log"),
                           "StandardErrorPath": str(logs / "launcher-service.log")})


# ---- the launcher's own record ------------------------------------------------------------------------------
def _read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _runs_log(home: Path, line: str) -> None:
    f = Path(home) / "logs" / RUNS_LOG
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write("%s %s\n" % (_stamp(), line))


def launcher_started(home: Path | None = None, env=None, pid: int | None = None) -> dict:
    """At the launcher's start: count the run, carry the last run's end (or say it ended without a word)."""
    home = Path(home or HOME)
    old = _read(home / STATE)
    me = pid or os.getpid()
    if old.get("pid") and old.get("pid") != me and not old.get("ended_at") and _alive(old.get("pid")):
        # ANOTHER LAUNCHER IS RUNNING: its record stays; this one only notes that it tried (it will find the ports
        # taken and end 3), so the panel can say e.g. "the service tried to start while one ran by hand"
        _runs_log(home, "start (pid %d, %s) while pid %s (%s) runs: its record is kept"
                  % (me, under(env), old.get("pid"), old.get("under")))
        return {"shadow": True, "pid": me, "under": under(env), "held_by": old.get("pid")}
    prev = old.get("last") if old.get("ended_at") else None
    if old.get("pid") == me and not old.get("ended_at"):
        # the handoff already wrote this run's pid (claim_service_pid): it is this run, not one that ended without a
        # word (.101, 2026-10-10: every service start said so about itself)
        prev = old.get("previous")
    elif old.get("pid") and not old.get("ended_at"):
        stop = last_stop(home, float(old.get("started_t") or 0.0))
        prev = {"exit_code": None, "at": old.get("started_at"),
                "why": "the run before (pid %s, %s) %s" % (old.get("pid"), old.get("under") or "?", stop_words(stop)),
                "stop": stop}
    how = under(env)
    d = {"schema": "crissa-launcher/1", "pid": me, "under": how, "started_at": _stamp(), "started_t": time.time(),
         "runs": int(old.get("runs") or 0) + 1, "previous": prev, "invocation": (env or os.environ).get("INVOCATION_ID")}
    _write(home / STATE, d)
    _runs_log(home, "start (pid %d, %s, run %d)%s" % (d["pid"], how, d["runs"],
                                                       ("; the run before: " + prev["why"]) if prev else ""))
    return d


def last_stop(home: Path | None, since: float) -> dict | None:
    """The service manager's record of the latest end at or after `since` (epoch s): {"t", "result", "code",
    "status"}, or None (no record: not under systemd, or before this unit carried ExecStopPost)."""
    try:
        lines = stops_log(home).read_text(encoding="utf-8").splitlines()[-50:]
    except OSError:
        return None
    for ln in reversed(lines):
        parts = ln.split()
        try:
            t = float(parts[0])
        except (IndexError, ValueError):
            continue
        if since and t < since:
            return None
        return {"t": t, "result": parts[1] if len(parts) > 1 else "", "code": parts[2] if len(parts) > 2 else "",
                "status": parts[3] if len(parts) > 3 else ""}
    return None


DELIBERATE = ("TERM", "INT", "HUP", "0", "15", "2", "1")


def stop_words(stop: dict | None) -> str:
    """How the run before ended, in words: a stop on purpose is never worded as a crash."""
    if not stop:
        return ("ended without a word: killed (SIGKILL, out of memory) or the machine stopped (no service record of "
                "its end)")
    res, code, status = stop.get("result", ""), stop.get("code", ""), stop.get("status", "")
    if res == "oom-kill":
        return "was killed: out of memory"
    if res == "timeout":
        return "did not stop in time and was killed (SIGKILL)"
    if res == "success" or (code in ("killed", "exited") and status in DELIBERATE):
        return "was stopped on purpose (systemctl stop, or All OS Off)"
    if code == "killed" or res == "signal":
        return "was killed by a signal (%s)" % (status or "?")
    if code == "exited":
        return "exited with code %s" % (status or "?")
    return "ended (%s)" % " ".join(x for x in (res, code, status) if x)


def launcher_ended(code: int, why: str, home: Path | None = None, shadow: dict | None = None) -> dict:
    home = Path(home or HOME)
    d = _read(home / STATE)
    if shadow and shadow.get("shadow"):
        d["refused"] = {"pid": shadow.get("pid"), "under": shadow.get("under"), "exit_code": code, "at": _stamp(),
                        "why": why or "?"}
        _write(home / STATE, d)
        _runs_log(home, "end (pid %s, %s, exit %s) beside the running one: %s"
                  % (shadow.get("pid"), shadow.get("under"), code, why or "?"))
        return d
    d.update(ended_at=_stamp(), last={"exit_code": code, "why": why or ("stopped" if code == 0 else "?"),
                                      "at": _stamp()})
    _write(home / STATE, d)
    _runs_log(home, "end (pid %s, exit %s): %s" % (d.get("pid"), code, d["last"]["why"]))
    return d


def claim_service_pid(home: Path | None, pid: int, under_name: str = "systemd") -> dict:
    """The service's MainPID owns launcher.json. The hand process's later end must not stamp ended_at."""
    home = Path(home or HOME)
    d = _read(home / STATE)
    d["schema"] = "crissa-launcher/1"
    d["pid"] = int(pid)
    d["under"] = under_name
    d.pop("ended_at", None)
    d.setdefault("started_at", _stamp())
    d.setdefault("runs", int(d.get("runs") or 0) or 1)
    _write(home / STATE, d)
    return d


def main_pid(unit: str = UNIT, *, run: Runner = default_run) -> int:
    rc, so, _se = run(_sd("show", unit, "-p", "MainPID", "--value"), 10.0)
    if rc != 0 and not (so or "").strip():
        return 0
    try:
        return int((so or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return 0


def handoff_allowed(env=None, pytest_current=None) -> bool:
    """A hand start on Linux may hand the desk to crissa-launcher.service before any child binds.

    CRISSA_SERVICE_HANDOFF=0 keeps the hand start. A test never starts a real unit unless the flag is
    "test". The service process itself (CRISSA_SERVICE=systemd) does not hand off again.
    """
    env = os.environ if env is None else env
    if pytest_current is None:
        pytest_current = os.environ.get("PYTEST_CURRENT_TEST") or ""
    flag = str(env.get("CRISSA_SERVICE_HANDOFF") or "").strip()
    if flag == "0":
        return False
    if pytest_current and flag != "test":
        return False
    if str(env.get("CRISSA_SERVICE_INSTALL") or "1").strip() == "0":
        return False
    if under(env) != "hand":
        return False
    return manager() == "systemd"


def handoff_to_service(args, home: Path | None = None, env=None, *, run: Runner = default_run,
                       platform: str | None = None) -> dict:
    """Install and start the launcher unit. start=True: the hand process is already the live record,
    and start=None would see that and skip."""
    env = os.environ if env is None else env
    home = Path(home or HOME)
    out = install(list(args or []), home=home, start=True, run=run, platform=platform or "linux", env=env)
    pid = main_pid(run=run) if out.get("started") else 0
    if pid > 0:
        claim_service_pid(home, pid)
    return {"handed": bool(out.get("started")), "note": out.get("note") or "", "pid": pid, "ok": bool(out.get("ok"))}


def desk_units_on(env=None, pytest_current=None, platform: str | None = None) -> bool:
    """Each child is a user unit when this process is the service. CRISSA_DESK_UNITS=0 keeps process children.
    A test stays on processes unless the flag is "test". "1" follows the service manager."""
    env = os.environ if env is None else env
    if pytest_current is None:
        pytest_current = os.environ.get("PYTEST_CURRENT_TEST") or ""
    raw = env.get("CRISSA_DESK_UNITS")
    flag = "" if raw is None else str(raw).strip()
    if flag == "0":
        return False
    if flag == "test":
        return True
    if pytest_current:
        return False
    if flag == "1":
        return manager(platform) == "systemd"
    return under(env) == "systemd" and manager(platform) == "systemd"


def desk_unit_name(name: str) -> str:
    return "crissa-%s.service" % name


def stop_desk_units(names, *, run: Runner = default_run) -> list:
    """Stop leftover child units before a service start binds their ports.

    A launcher restart propagates to PartOf children, and a child still holding its port makes this
    start exit 3, which is not retried. Stopping a unit that is not installed is ignored.
    """
    calls = []
    for name in names:
        argv = ["systemctl", "--user", "stop", desk_unit_name(str(name))]
        try:
            run(argv, 20.0)
        except Exception:  # noqa: BLE001  a missing unit must not stop the desk from starting
            pass
        calls.append(argv)
    return calls


# A STOP OF EVERYTHING STAYS STOPPED (the User 2026-10-10, .101 round 5 HH: `systemctl --user stop 'crissa-*'` stopped
# tts at 22:17:00.07; the launcher's watch saw it down at .13 and ran `systemctl --user start crissa-tts`. Each child is
# After= the launcher, so that start job waited for the launcher's own stop job, the launcher sat inside it and was
# killed at its 20 s TimeoutStopSec, and the start then ran: tts came back at 22:17:20 with no launcher, and the next
# first boot refused its port). A stop of the launcher's unit - the glob, `systemctl --user stop crissa-launcher`, a
# restart of it - queues a job on that unit before any child stops (PartOf/After order the children's stops first),
# so while the launcher runs, a job on its own unit or its unit deactivating means everything is going down: nothing
# may be started again. Kill switch: CRISSA_STOP_ALL_HOLDS=0 (the watch restarts as before).
def going_down(run: Runner = default_run, unit: str = UNIT, env=None) -> bool:
    """True while the launcher's own unit has a job queued (a stop or a restart) or is deactivating."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_STOP_ALL_HOLDS") or "1").strip() == "0":
        return False
    try:
        rc, so, _se = run(_sd("show", unit, "-p", "Job", "-p", "ActiveState"), 10.0)
    except Exception:  # noqa: BLE001  a manager that cannot be asked is not a stop
        return False
    kv = {}
    for ln in (so or "").splitlines():
        k, sep, v = ln.partition("=")
        if sep:
            kv[k.strip()] = v.strip()
    job = kv.get("Job", "")
    return bool(job and not job.startswith("0")) or kv.get("ActiveState", "") == "deactivating"


# A FIRST BOOT TAKES BACK ITS OWN LEFTOVER (the User 2026-10-10, .101 round 5 HH: the next first boot found tts's port
# held by this install's own crissa-tts.service, left running with no launcher, and refused: "port taken, nothing
# started: tts 8189. Another install is running here"). A unit is this install's own when its file is the launcher's
# name for the lane (crissa-<lane>.service) in the person's unit folder and its WorkingDirectory is this tree; with no
# launcher of this install running, such a unit is a leftover, and the start stops it before it checks the ports. A
# port held by anything else is still refused, with what holds it. A test never asks the real manager unless
# CRISSA_DESK_UNITS=test.
LIVE_STATES = ("active", "activating", "reloading", "deactivating")


def unit_state(unit: str, run: Runner = default_run) -> str:
    try:
        _rc, so, _se = run(_sd("is-active", unit), 10.0)
    except Exception:  # noqa: BLE001
        return ""
    lines = (so or "").strip().splitlines()
    return lines[-1].strip() if lines else ""


def launcher_unit_running(run: Runner = default_run) -> bool:
    return unit_state(UNIT, run) in LIVE_STATES


def own_leftovers(names, *, run: Runner = default_run, env=None, root: Path | None = None,
                  platform: str | None = None, pytest_current=None) -> list:
    """The lanes among `names` whose crissa-<lane>.service is this tree's own unit and is running while no launcher
    unit runs. [] off systemd, under a test (unless CRISSA_DESK_UNITS=test), or while the launcher's unit runs."""
    e = os.environ if env is None else env
    if pytest_current is None:
        pytest_current = os.environ.get("PYTEST_CURRENT_TEST") or ""
    if manager(platform) != "systemd" or str(e.get("CRISSA_LEFTOVER_STOP") or "1").strip() == "0":
        return []
    if pytest_current and str(e.get("CRISSA_DESK_UNITS") or "").strip() != "test":
        return []
    here = Path(root or ROOT).resolve()
    mine = []
    for name in names:
        f = unit_dir(e) / desk_unit_name(str(name))
        try:
            cwd = read_unit(f.read_text(encoding="utf-8")).get("cwd") or ""
        except OSError:
            continue
        try:
            same = Path(cwd).resolve() == here
        except (OSError, ValueError):
            same = False
        if same:
            mine.append(str(name))
    if not mine or launcher_unit_running(run):
        return []
    return [n for n in mine if unit_state(desk_unit_name(n), run) in LIVE_STATES]


# THE PICTURE AND THE VOICE FIRST (round 13, 2026-10-12, .101): while she spoke, the speech recognition (asr 677 %,
# stt 200 %) and presence (192 %) took most of the 16 threads, the player's mouth composite went 14 -> 33-38 ms and lost
# 40-55 % of its rows, and the Wall fell to 20/s; paused, the Wall was a steady 24/s. Each lane now has a share: the
# player and the Wall paint her, her voice must keep real time, and the listeners and watchers yield when the CPU is
# full (CPUWeight= in service mode; a positive nice in both modes - a user's lanes cannot go below 0). Unlisted lanes
# keep systemd's 100 and nice 0. Kill: CRISSA_LANE_PRIORITY=0.
LANE_PRIORITY = {                       # lane: (nice, CPUWeight)
    "player": (0, 400), "wall": (0, 400),
    "pocket": (0, 300), "turbo": (0, 300), "multilingual": (0, 300), "audio8": (0, 300), "tts": (0, 300),
    "aligner": (0, 200),
    "asr": (10, 50), "presence": (10, 50), "oracle": (10, 50), "faceshell": (10, 50), "render": (10, 30),
    "enroll": (5, 50), "panel": (5, 50), "demo": (5, 50), "warm": (15, 20),
}


def _paint_cores_line(name: str, env=None) -> str:
    """Every lane on the rest of the machine; her paint threads move onto their reserved cores (lib/paint_cores)."""
    try:
        import paint_cores
        return paint_cores.unit_line(name, env)
    except Exception:  # noqa: BLE001 - no reservation, the unit as before
        return ""


def lane_priority_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_LANE_PRIORITY", "1")).strip().lower() not in ("0", "off", "false", "no")


def lane_priority(name: str, env=None) -> "tuple[int, int] | None":
    """(nice, CPUWeight) for a lane, or None when it keeps the defaults (unlisted, or the switch is off)."""
    if not lane_priority_on(env):
        return None
    return LANE_PRIORITY.get(str(name))


# A TAKEN PORT IS NOT RETRIED EVERY 2 S (round 17, 2026-10-13, .101 08:28): crissa-aligner.service failed "Address
# already in use" every 2 s while the player's own aligner held :8195, 3,453 restarts in about 2 h. RestartSec=2 sits on
# systemd's default start limit (5 starts in 10 s, a fixed window from the first): any cycle longer than 2.0 s - the
# delay plus the time to fail, ~2.2 s there - never trips it, and the watch saw nothing (a unit waiting to restart reads
# "activating", alive, and /health answered from the other copy). The aligner now ends a taken port with 3
# (scripts/crissa-align.py) and its unit counts 3 as a clean end, so systemd does not start it again; the watch holds the
# lane while another copy serves its port (lib/crissa_watch "served"). Kill CRISSA_ALIGN_PORT_TAKEN_EXIT=0.
PORT_TAKEN_EXIT = 3
WALL_NO_WINDOW_EXIT = 4                 # lib/house_wall_ascii: the glass stopped before a window
PORT_TAKEN_LANES = ("aligner",)


def port_taken_clean(name: str, env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    if str(e.get("CRISSA_ALIGN_PORT_TAKEN_EXIT", "1")).strip().lower() in ("0", "off", "false", "no"):
        return False
    return str(name) in PORT_TAKEN_LANES


def desk_unit_text(name: str, argv: list, env: dict | None = None, home: Path | None = None,
                   env_file: Path | None = None, cwd: str | None = None) -> str:
    """One child, from its launch (child_launch): the same argv, working directory and environment as a process-mode
    child. PartOf the launcher so stopping that unit stops the desk. No install section: these are started by the
    launcher, not by the login. A secret-named variable is read from `env_file` (EnvironmentFile=), never written
    here; with secret-named variables and no file the unit is refused rather than started without them."""
    inline, secret = unit_env_split(env or {})
    if secret and env_file is None:
        raise ValueError("%s: %d secret-named variable(s) and no environment file for them" % (name, len(secret)))
    envs = "".join("Environment=%s\n" % _sd_quote("%s=%s" % kv, exec_=False) for kv in inline.items())
    if secret:
        envs += "EnvironmentFile=%s\n" % str(env_file).replace("%", "%%")
    log = str(Path(home or HOME) / "logs" / ("%s.log" % name)).replace("%", "%%")
    pri = lane_priority(name, env)
    prio = ("Nice=%d\nCPUWeight=%d\n" % pri) if pri else ""
    prio += _paint_cores_line(name, env)
    if port_taken_clean(name, env):
        prio += "SuccessExitStatus=%d\n" % PORT_TAKEN_EXIT
    if name == "wall" and str((env or {}).get("CRISSA_WALL_WATCHDOG", os.environ.get("CRISSA_WALL_WATCHDOG", "1"))
                              ).strip().lower() not in ("0", "off", "false", "no"):
        # The glass pings systemd's watchdog every 15 s (WATCHDOG_PING_S) and exits 4 when it could not open a window:
        # a frozen glass is restarted, a start with no window is not a failed unit. Kill CRISSA_WALL_WATCHDOG=0.
        prio += "WatchdogSec=30\nNotifyAccess=main\nSuccessExitStatus=%d\n" % WALL_NO_WINDOW_EXIT
    if name == "pocket" and str((env or {}).get("CRISSA_POCKET_NO_SWAP", os.environ.get("CRISSA_POCKET_NO_SWAP", "1"))
                                ).strip().lower() not in ("0", "off", "false", "no"):
        # Keep Pocket TTS resident in RAM (never swap its weights out during idle). Never set MemoryHigh/MemoryMax.
        # Kill CRISSA_POCKET_NO_SWAP=0.
        prio += "MemorySwapMax=0\n"
    if name == "flashhead" and str((env or {}).get("CRISSA_FLASHHEAD_NO_SWAP", os.environ.get("CRISSA_FLASHHEAD_NO_SWAP", "1"))
                                   ).strip().lower() not in ("0", "off", "false", "no"):
        # Keep the drawn-head process resident in RAM (never swap its weights out during idle). Never set MemoryHigh/MemoryMax.
        # Kill CRISSA_FLASHHEAD_NO_SWAP=0.
        prio += "MemorySwapMax=0\n"
    return ("[Unit]\n"
            "Description=Crissa %s\n"
            "PartOf=%s\n"
            "After=%s\n\n"
            "[Service]\n"
            "Type=simple\n"
            "WorkingDirectory=%s\n"
            "%s"
            "ExecStart=%s\n"
            "Restart=on-failure\n"
            "RestartSec=2\n"
            "TimeoutStopSec=10\n"
            "%s"
            "StandardOutput=append:%s\n"
            "StandardError=append:%s\n"
            % (name, UNIT, UNIT, str(cwd or ROOT).replace("%", "%%"), envs,
               " ".join(_sd_quote(str(a)) for a in argv), prio, log, log))


def write_desk_unit(name: str, launch: dict, home: Path | None = None, units: Path | None = None) -> dict:
    """Write crissa-<name>.service (and its 0600 environment file when it needs one) from the child's launch.
    Returns {"unit": path, "env_file": path or None}."""
    unit = desk_unit_name(name)
    _inline, secret = unit_env_split(launch["env"])
    ef = None
    if secret:
        ef = write_env_file(env_file_path(home, unit), secret)
    else:
        try:
            env_file_path(home, unit).unlink()
        except OSError:
            pass
    path = Path(units or unit_dir()) / unit
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(desk_unit_text(name, launch["argv"], launch["env"], home=home, env_file=ef, cwd=launch.get("cwd")),
                    encoding="utf-8")
    return {"unit": path, "env_file": ef}


# ---- reading a unit back (the parity test and the acceptance compare it with the process-mode launch) --------------
def _sd_words(text: str, exec_: bool = True) -> list:
    """The words of an ExecStart= (exec_) or Environment= line as systemd reads the quoting this module writes."""
    out, i, n = [], 0, len(text)
    while i < n:
        while i < n and text[i] in " \t":
            i += 1
        if i >= n:
            break
        word, quoted = [], text[i] == '"'
        if quoted:
            i += 1
        while i < n:
            ch = text[i]
            if quoted and ch == '"':
                i += 1
                break
            if not quoted and ch in " \t":
                break
            if ch == "\\" and i + 1 < n:
                nxt = text[i + 1]
                word.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
                i += 2
                continue
            if ch in ("%$" if exec_ else "%") and i + 1 < n and text[i + 1] == ch:
                word.append(ch)
                i += 2
                continue
            word.append(ch)
            i += 1
        out.append("".join(word))
    return out


def _env_file_read(text: str) -> dict:
    """systemd's EnvironmentFile rules for what env_file_text writes: KEY="value", a backslash escapes a double quote,
    a backslash, a backtick or a dollar."""
    out, i, n = {}, 0, len(text)
    while i < n:
        j = text.find("=", i)
        if j < 0:
            break
        key = text[i:j].strip()
        i = j + 1
        val = []
        if i < n and text[i] == '"':
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n and text[i + 1] in '"\\`$':
                    val.append(text[i + 1])
                    i += 2
                    continue
                val.append(text[i])
                i += 1
            i += 1
        else:
            k = text.find("\n", i)
            k = n if k < 0 else k
            val.append(text[i:k])
            i = k
        while i < n and text[i] == "\n":
            i += 1
        out[key] = "".join(val)
    return out


def read_unit(text: str, env_file_text_: str | None = None) -> dict:
    """{"argv", "cwd", "env", "env_file"} as systemd would start this unit (its Environment= lines in order, then the
    EnvironmentFile's)."""
    argv, cwd, env, ef = [], None, {}, None
    for line in text.splitlines():
        if line.startswith("ExecStart="):
            argv = _sd_words(line[len("ExecStart="):])
        elif line.startswith("WorkingDirectory="):
            cwd = line[len("WorkingDirectory="):].replace("%%", "%")
        elif line.startswith("Environment="):
            for w in _sd_words(line[len("Environment="):], exec_=False):
                k, _, v = w.partition("=")
                env[k] = v
        elif line.startswith("EnvironmentFile="):
            ef = line[len("EnvironmentFile="):].lstrip("-").replace("%%", "%")
    if ef is not None:
        if env_file_text_ is None:
            try:
                env_file_text_ = Path(ef).read_text(encoding="utf-8")
            except OSError:
                env_file_text_ = ""
        env.update(_env_file_read(env_file_text_))
    return {"argv": argv, "cwd": cwd, "env": env, "env_file": ef}


def launch_differences(process: dict, unit: dict) -> list:
    """Every way a unit would start a child differently from process mode, key by key. [] = the same launch. The keys
    systemd sets for each run are not compared (a unit cannot carry them)."""
    out = []
    if list(process.get("argv") or []) != list(unit.get("argv") or []):
        out.append("argv: process %r, unit %r" % (process.get("argv"), unit.get("argv")))
    if str(process.get("cwd") or "") != str(unit.get("cwd") or ""):
        out.append("cwd: process %r, unit %r" % (process.get("cwd"), unit.get("cwd")))
    pe = {k: v for k, v in (process.get("env") or {}).items() if k not in SYSTEMD_OWN}
    ue = {k: v for k, v in (unit.get("env") or {}).items() if k not in SYSTEMD_OWN}
    for k in sorted(set(pe) | set(ue)):
        if k not in ue:
            out.append("env %s: in process mode only" % k)
        elif k not in pe:
            out.append("env %s: in the unit only" % k)
        elif pe[k] != ue[k]:
            out.append("env %s: process %r, unit %r" % (k, pe[k], ue[k]))
    return out


def manager_unreachable(text: str) -> bool:
    """systemctl's words when there is no user manager to ask (no session bus): only then may a unit's child run by
    hand instead."""
    low = str(text or "").lower()
    return any(m in low for m in ("failed to connect to bus", "no medium found", "failed to connect to user scope bus",
                                  "system has not been booted with systemd", "connection refused"))


# ONE QUESTION FOR EVERY UNIT (build 31, 2026-12-24): the watch loop asks every child unit twice a second, and each ask was
# two `systemctl` programs (is-active, then show MainPID): 75-100 programs a second for ever, and `systemd --user` at 12-20 %
# of a core. Now ONE `systemctl --user show -p ... u1 u2 ...` answers for all the units, and the answer is kept for a short
# time (CRISSA_UNIT_POLL_TTL_S, 2 s); every UnitProc reads from it. The same meaning as before for every state (poll() below).
# Kill: CRISSA_UNIT_BATCH_POLL=0 puts the per-unit road back. A batch that cannot be read (the manager answered nothing, a
# unit missing from the answer) falls back to the per-unit road for that unit, never to a guessed state.
BATCH_PROPS = ("Id", "ActiveState", "SubState", "MainPID", "Result", "ExecMainStatus")


def batch_poll_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_UNIT_BATCH_POLL", "1")).strip().lower() not in ("0", "off", "false", "no")


def batch_ttl(env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get("CRISSA_UNIT_POLL_TTL_S", "2.0")))
    except (TypeError, ValueError):
        return 2.0


def parse_show_blocks(text: str) -> dict:
    """{unit: {property: value}} from `systemctl show -p Id,... u1 u2` (blocks split by a blank line, keyed by Id). Pure."""
    out = {}
    for block in (text or "").replace("\r", "").split("\n\n"):
        kv = dict(ln.split("=", 1) for ln in block.splitlines() if "=" in ln)
        if kv.get("Id"):
            out[kv["Id"]] = kv
    return out


class _UnitBoard:
    """The kept answer for one runner: every unit a UnitProc was made for, read in ONE systemctl program."""

    def __init__(self, run: Runner):
        self.run = run
        self.units: set = set()
        self.blocks: dict = {}
        self.ts = 0.0
        self.lock = threading.Lock()

    def invalidate(self) -> None:
        self.ts = 0.0

    def read(self, unit: str, now: float | None = None):
        """The unit's block, or None (off, unreadable, or the unit not in the answer: the caller asks per unit)."""
        if not batch_poll_on():
            return None
        with self.lock:
            now = time.time() if now is None else now
            self.units.add(unit)
            if not (unit in self.blocks and 0.0 <= now - self.ts < batch_ttl()):
                names = sorted(self.units)
                rc, so, _se = self.run(["systemctl", "--user", "show", "-p", ",".join(BATCH_PROPS)] + names, 10.0)
                self.blocks = parse_show_blocks(so) if (so or "").strip() else {}
                self.ts = now if self.blocks else 0.0
            return self.blocks.get(unit)


_boards: dict = {}
_boards_lock = threading.Lock()


def _board_for(run: Runner) -> _UnitBoard:
    with _boards_lock:
        b = _boards.get(id(run))
        if b is None or b.run is not run:
            b = _boards[id(run)] = _UnitBoard(run)
        return b


def invalidate_units(run: Runner) -> None:
    """A start or a stop by this launcher: the next poll asks again."""
    _board_for(run).invalidate()


class UnitProc:
    """A child that is a user unit. poll() follows systemctl, so a restart by systemd stays one child."""

    def __init__(self, unit: str, run: Runner, pid: int = 0):
        self.unit = unit
        self._run = run
        self.pid = int(pid or 0)
        self.returncode = None
        self.stopped_clean = False
        b = _board_for(run)
        b.units.add(unit)
        b.invalidate()

    def poll(self):
        blk = _board_for(self._run).read(self.unit)
        if blk is not None:
            state = (blk.get("ActiveState") or "").strip()
            rc = 0 if state in ("active", "reloading") else 3          # what `is-active` answers
            batch_res = (blk.get("Result") or "").strip()
            try:
                batch_pid = int(blk.get("MainPID") or 0)
            except ValueError:
                batch_pid = 0
        else:
            rc, so, _se = self._run(["systemctl", "--user", "is-active", self.unit], 10.0)
            state = (so or "").strip().splitlines()[-1] if (so or "").strip() else ""
            batch_res = None
            batch_pid = None
        # ONE UNIT OWNS EACH PORT (the User 2026-10-10, .101 finding I): `systemctl --user restart crissa-stt` passes
        # through "deactivating" and "activating"; read as a crash, the launcher stopped and started the unit over
        # systemd's own restart, its start lost the race, and a by-hand copy took the port - the unit then looped on
        # "port 8190 is already in use". A unit on its way down or up is the manager's business, not a crash.
        if state in ("active", "activating", "reloading", "deactivating") or (not state and rc == 0):
            self.pid = (batch_pid if batch_pid is not None else main_pid(self.unit, run=self._run)) or self.pid
            self.returncode = None
            self.stopped_clean = False
            return None
        # A UNIT STOPPED ON PURPOSE IS NOT A CRASH (2026-10-10, .101): `is-active` answers 3 for any inactive unit, so
        # a `systemctl stop` read as exit 1 and the watch started the Wall again. systemd's own Result says which.
        res = ""
        if state == "inactive" and batch_res is not None:
            res = batch_res
        elif state == "inactive":
            rc2, so2, _se2 = self._run(["systemctl", "--user", "show", self.unit, "-p", "Result", "--value"], 10.0)
            res = (so2 or "").strip().splitlines()[-1] if (so2 or "").strip() else ""
        self.stopped_clean = state == "inactive" and res == "success"
        self.returncode = 0 if self.stopped_clean else (1 if state == "failed" or rc not in (0, None) else 0)
        return self.returncode

    def wait(self, timeout=None):
        end = time.time() + (30.0 if timeout is None else float(timeout))
        while time.time() < end:
            if self.poll() is not None:
                return self.returncode
            time.sleep(0.05)
        raise subprocess.TimeoutExpired(self.unit, timeout)

    def stop_service(self) -> None:
        self._run(["systemctl", "--user", "stop", self.unit], 30.0)
        _board_for(self._run).invalidate()
        self.poll()


def service_rc(code: int, env=None) -> int:
    """launchd cannot be told "do not retry this code": a bad setup or a taken port ends 0 under it."""
    return 0 if under(env) == "launchd" and code in NO_RETRY else code


def read_launcher(home: Path | None = None) -> dict:
    d = _read(Path(home or HOME) / STATE)
    d["alive"] = bool(d.get("pid")) and not d.get("ended_at") and _alive(d.get("pid"))
    return d


# ---- install / uninstall / status ---------------------------------------------------------------------------
def _sd(*args: str) -> list:
    return ["systemctl", "--user", *args]


def _uid() -> int:
    return os.getuid() if hasattr(os, "getuid") else 0


def install(args: list | None = None, *, home: Path | None = None, start: bool | None = None,
            run: Runner = default_run, platform: str | None = None, env=None, python: str | None = None) -> dict:
    """Write the unit (or the agent) and enable it for the login. start=None: start it now only when no launcher
    runs here (a running one holds the ports: the service would exit 3 and not be retried)."""
    m = manager(platform)
    f = service_file(platform, env)
    if m is None or f is None:
        return {"ok": False, "manager": None, "note": "no service manager for %s: start Crissa by hand "
                                                       "(python3 scripts/crissa.py)" % (platform or sys.platform)}
    home = Path(home or HOME)
    argv = launch_argv(list(args or []), python)
    if start is None:
        start = not read_launcher(home).get("alive")
    f.parent.mkdir(parents=True, exist_ok=True)
    out = {"ok": True, "manager": m, "file": str(f), "argv": argv, "started": False, "steps": []}
    if m == "systemd":
        # the person's environment crosses the handoff (carried_env); a secret-named one in a 0600 file (2026-10-10)
        _inline, secret = unit_env_split(dict(_env_pairs(home, env), CRISSA_SERVICE="systemd"))
        ef = write_env_file(env_file_path(home, UNIT), secret) if secret else None
        if ef is None:
            try:
                env_file_path(home, UNIT).unlink()
            except OSError:
                pass
        f.write_text(unit_text(argv, home, env, env_file=ef), encoding="utf-8")
        login = login_wanted(home, env)
        wf = f.with_name(WINDOW_UNIT)
        if os.environ.get("CRISSA_BOOT_HEADLESS", "1").strip().lower() not in ("0", "off", "false", "no"):
            wf.write_text(window_unit_text(python), encoding="utf-8")
        desk_steps = _write_desk_timer(f.parent, python)
        steps = ([_sd("daemon-reload"), _sd("enable" if login else "disable", UNIT)]
                 + (_window_steps(login, env))
                 + ([_sd("start", UNIT)] if start else [])
                 + desk_steps)
    else:
        (home / "logs").mkdir(parents=True, exist_ok=True)
        f.write_bytes(plist_bytes(argv, home, env))
        try:
            os.chmod(f, 0o600)              # it may hold a secret-named variable: the person's eyes only
        except OSError:
            pass
        steps = ([["launchctl", "bootstrap", "gui/%d" % _uid(), str(f)]] if start else [])
        if start and not login_wanted(home, env):     # RunAtLoad off: the bootstrap loads it, kickstart runs it now
            steps.append(["launchctl", "kickstart", "gui/%d/%s" % (_uid(), LABEL)])
    for argv_ in steps:
        rc, so, se = run(argv_, 30.0)
        out["steps"].append({"run": " ".join(argv_), "rc": rc, "error": (se or so).strip()[:200] if rc else ""})
        if rc != 0:
            out["ok"] = False
            break
    out["started"] = bool(start) and out["ok"]
    if not out["ok"]:
        out["note"] = "written to %s, but %s failed: %s" % (f, out["steps"][-1]["run"], out["steps"][-1]["error"])
    elif out["started"]:
        out["note"] = "installed and started (%s); it comes back after a failure%s" % (
            m, " and at each login" if login_wanted(home, env) else " (not at login: your choice on Init's last step)")
    else:
        out["note"] = ("installed (%s), %s; this launcher was started by hand, so the service takes over at its next "
                       "start, or now with Restart on the launcher tile in the Control Panel"
                       % (m, "started at each login" if login_wanted(home, env) else "not started at login"))
    out["login"] = login_wanted(home, env)
    return out


def uninstall(*, run: Runner = default_run, platform: str | None = None, env=None, home: Path | None = None) -> dict:
    """Stop it, disable it, remove its file. Crissa's home (her settings, logs, memory) is left where it is."""
    m = manager(platform)
    f = service_file(platform, env)
    if m is None or f is None:
        return {"ok": True, "manager": None, "removed": False, "note": "no service manager here: nothing to remove"}
    out = {"ok": True, "manager": m, "file": str(f), "removed": False, "steps": []}
    if m == "systemd":
        steps = [_sd("disable", "--now", UNIT)] if f.exists() else []
    else:
        steps = [["launchctl", "bootout", "gui/%d/%s" % (_uid(), LABEL)]] if f.exists() else []
    for argv_ in steps:
        rc, so, se = run(argv_, 40.0)
        out["steps"].append({"run": " ".join(argv_), "rc": rc, "error": (se or so).strip()[:200] if rc else ""})
    if f.exists():
        f.unlink()
        out["removed"] = True
    if m == "systemd":
        wf = f.with_name(WINDOW_UNIT)
        if wf.exists():
            run(_sd("disable", WINDOW_UNIT), 30.0)
            try:
                wf.unlink()
            except OSError:
                pass
        _remove_desk_timer(f.parent, run)
        out["pieces"] = _remove_own_desk_units(run, env)
    out["dock"] = _remove_dock(env, home)
    if m == "systemd":
        rc, so, se = run(_sd("daemon-reload"), 30.0)
        out["steps"].append({"run": "systemctl --user daemon-reload", "rc": rc, "error": (se or so).strip()[:200] if rc else ""})
    out["note"] = ("removed %s and %d piece service(s)%s; Crissa's home %s is kept"
                   % (f, len(out.get("pieces") or []), ", the dock entry" if (out.get("dock") or {}).get("removed") else "",
                      HOME)) if out["removed"] else "no launcher service was installed (%s)" % f
    return out


# UNINSTALL TAKES ALL OF IT (the User 2026-10-25, the 1.0.0 stranger install: one start wrote eighteen units, a launcher
# entry and a dock favourite outside the install folder and ~/.crissa, and --uninstall removed one of them). Every
# crissa-<piece>.service whose WorkingDirectory is THIS install (read_unit's cwd, the rule own_leftovers uses) is stopped
# and removed, with its 0600 environment file; another install's units are never touched. The dock entry, its icon and
# the favourite go through crissa_window.remove_dock, which unpins only what Crissa pinned. Her home stays.
def _remove_own_desk_units(run: Runner, env=None) -> list:
    e = os.environ if env is None else env
    here = Path(ROOT).resolve()
    gone = []
    d = unit_dir(e)
    for f in sorted(d.glob(desk_unit_name("*"))) if d.is_dir() else []:
        try:
            cwd = read_unit(f.read_text(encoding="utf-8")).get("cwd") or ""
            if Path(cwd).resolve() != here:
                continue
        except (OSError, ValueError):
            continue
        run(_sd("disable", "--now", f.name), 40.0)
        try:
            env_file_path(None, f.name).unlink()
        except OSError:
            pass
        try:
            f.unlink()
            gone.append(f.name)
        except OSError:
            pass
    return gone


def _remove_dock(env=None, home: Path | None = None) -> dict:
    try:
        import crissa_window
        return crissa_window.remove_dock(home=home, env=env)
    except Exception as ex:  # noqa: BLE001  no desktop here, or no dock: nothing to remove
        return {"ok": False, "error": str(ex)[:120]}


def status(*, home: Path | None = None, run: Runner = default_run, platform: str | None = None, env=None) -> dict:
    """installed, enabled, state, restarts the manager counted, its own result, and the launcher's record."""
    m = manager(platform)
    f = service_file(platform, env)
    out = {"manager": m, "file": str(f) if f else None, "installed": bool(f and f.exists()), "enabled": None,
           "active": "", "sub": "", "restarts": 0, "result": "", "exit_status": None, "reachable": True,
           "launcher": read_launcher(home), "unit": UNIT if m == "systemd" else (LABEL if m == "launchd" else None)}
    if not out["installed"]:
        return out
    if m == "systemd":
        rc, so, se = run(_sd("show", UNIT, "-p", "ActiveState", "-p", "SubState", "-p", "NRestarts", "-p", "Result",
                             "-p", "ExecMainStatus", "-p", "UnitFileState"), 10.0)
        if rc != 0 and not so:
            out.update(reachable=False, error=((se or "").strip().splitlines() or ["?"])[-1][:160])
            return out
        kv = dict(ln.split("=", 1) for ln in so.splitlines() if "=" in ln)
        try:
            n = int(kv.get("NRestarts") or 0)
        except ValueError:
            n = 0
        try:
            ex = int(kv.get("ExecMainStatus") or 0)
        except ValueError:
            ex = None
        out.update(active=kv.get("ActiveState", ""), sub=kv.get("SubState", ""), restarts=n,
                   result=kv.get("Result", ""), exit_status=ex,
                   enabled=kv.get("UnitFileState", "") in ("enabled", "enabled-runtime", "linked"))
    else:
        rc, so, se = run(["launchctl", "print", "gui/%d/%s" % (_uid(), LABEL)], 10.0)
        if rc != 0:
            out.update(active="inactive", sub="not loaded", enabled=True)
            return out
        kv = {}
        for ln in so.splitlines():
            if " = " in ln:
                k, v = ln.strip().split(" = ", 1)
                kv.setdefault(k.strip(), v.strip())
        state = kv.get("state", "")
        try:
            runs = int(kv.get("runs") or 0)
        except ValueError:
            runs = 0
        try:
            ex = int(kv.get("last exit code") or 0)
        except ValueError:
            ex = None
        out.update(active="active" if state == "running" else "inactive", sub=state, restarts=max(0, runs - 1),
                   result="" if not ex else "exit-code", exit_status=ex, enabled=True)
    return out


def describe(st: dict) -> "tuple[str, str]":
    """(health, note) for the Control Panel's launcher tile."""
    L = st.get("launcher") or {}
    prev = (L.get("previous") or {}) if L.get("alive") else (L.get("last") or {})
    last = ""
    if prev.get("why"):
        last = "%s (exit %s, %s)" % (prev.get("why"), prev.get("exit_code"), prev.get("at") or "?")
    m = st.get("manager")
    if not m:
        return ("warn" if L.get("alive") else "bad",
                "no service manager on this machine: if the launcher stops, start it again by hand (python3 scripts/crissa.py)")
    if not st.get("installed"):
        lead = ("running (started by hand, pid %s), " % L.get("pid")) if L.get("alive") else "not running, "
        return ("warn" if L.get("alive") else "bad",
                lead + "and not installed as a service: if its player dies, nothing brings Crissa back - "
                "install it: python3 scripts/crissa.py --service install" + ("; last: " + last if last else ""))
    if not st.get("reachable", True):
        return "warn", "%s unreachable (%s); the launcher's own record: %s" % (m, st.get("error") or "?", last or "none")
    active = st.get("active")
    if active == "active" and L.get("under") == m:
        n = int(st.get("restarts") or 0)
        if n or (L.get("previous") or {}).get("exit_code") not in (None, 0) or (L.get("previous") or {}).get("why", "").startswith("the run before"):
            return "warn", "running under %s; restarted by it ×%d - last: %s" % (m, n, last or "?")
        return "ok", "running under %s (comes back after a failure and at each login)" % m
    if active == "activating":
        return "warn", "%s is starting it again (restart %s) - last: %s" % (m, st.get("restarts"), last or "?")
    if L.get("alive") and L.get("under") == "hand":
        ref = L.get("refused") or {}
        tried = ("; the service tried to start at %s and found: %s" % (ref.get("at"), ref.get("why"))) if ref else ""
        return "warn", ("this launcher was started by hand (pid %s), so %s does not bring it back - press Restart to "
                        "run it under the service%s" % (L.get("pid"), m, tried))
    if active == "failed":
        return "bad", "failed (%s, exit %s): %s stopped retrying - last: %s - press Start" % (
            st.get("result") or "?", st.get("exit_status"), m, last or "?")
    if (L.get("last") or {}).get("exit_code") in NO_RETRY or str((L.get("last") or {}).get("why", "")).startswith("port taken"):
        return "bad", "not running and not retried (a retry cannot fix it): %s - press Start once it is fixed" % (last or "?")
    return ("bad" if st.get("enabled") else "warn",
            "installed, not running%s - press Start; last: %s" % ("" if st.get("enabled") else " and not enabled", last or "none"))


# ---- the Control Panel's keys ----------------------------------------------------------------------------------
def _cmdline(pid: int) -> str:
    try:
        return Path("/proc/%d/cmdline" % pid).read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        rc, so, _ = default_run(["ps", "-o", "command=", "-p", str(pid)], 5.0)
        return so if rc == 0 else ""


def stop_hand(home: Path | None = None, wait: float = 20.0, *, kill=os.kill, cmdline=_cmdline,
              sleep=time.sleep) -> dict:
    """Stop a launcher started by hand (SIGTERM: it stops its lanes and records why), so the service can take over.
    Only a pid whose command line is this launcher."""
    L = read_launcher(home)
    pid = L.get("pid")
    if not L.get("alive") or L.get("under") != "hand":
        return {"ok": True, "stopped": False, "note": "no launcher started by hand is running"}
    if "crissa.py" not in cmdline(pid):
        return {"ok": False, "stopped": False, "note": "pid %s is not the launcher any more; nothing stopped" % pid}
    import signal
    kill(pid, signal.SIGTERM)
    end = time.time() + wait
    while time.time() < end:
        if not _alive(pid):
            return {"ok": True, "stopped": True, "pid": pid}
        sleep(0.25)
    return {"ok": False, "stopped": False, "pid": pid, "note": "the launcher (pid %s) did not stop in %.0f s" % (pid, wait)}


def control(action: str, *, home: Path | None = None, run: Runner = default_run, platform: str | None = None,
            env=None, stop_hand_fn=None) -> dict:
    """restart | start | stop the launcher from the Control Panel. Restart while a launcher runs by hand stops that
    one and starts the service (it takes over); without a service installed, start and restart say how to install."""
    m = manager(platform)
    st = status(home=home, run=run, platform=platform, env=env)
    L = st.get("launcher") or {}
    if action not in ("restart", "start", "stop"):
        return {"ok": False, "note": "unknown action %r" % action}
    if action == "stop" and L.get("alive") and L.get("under") == "hand":
        got = (stop_hand_fn or stop_hand)(home)
        return dict(got, note=got.get("note") or "stopped the launcher started by hand (pid %s)" % L.get("pid"))
    if not st.get("installed"):
        return {"ok": False, "note": "the launcher is not installed as a service: python3 scripts/crissa.py --service install"}
    steps = []
    if action in ("restart", "start") and L.get("alive") and L.get("under") == "hand":
        got = (stop_hand_fn or stop_hand)(home)
        steps.append({"run": "stop the launcher started by hand (pid %s)" % L.get("pid"), "rc": 0 if got.get("ok") else 1,
                      "error": got.get("note") or ""})
        if not got.get("ok"):
            return {"ok": False, "steps": steps, "note": got.get("note")}
        action = "start"
    if m == "systemd":
        argv = _sd(action, UNIT)
    else:
        target = "gui/%d/%s" % (_uid(), LABEL)
        if action == "stop":
            argv = ["launchctl", "kill", "SIGTERM", target]
        elif st.get("sub") == "not loaded":
            argv = ["launchctl", "bootstrap", "gui/%d" % _uid(), st["file"]]
        else:
            argv = ["launchctl", "kickstart"] + (["-k"] if action == "restart" else []) + [target]
    rc, so, se = run(argv, 60.0)
    steps.append({"run": " ".join(argv), "rc": rc, "error": (se or so).strip()[:200] if rc else ""})
    return {"ok": rc == 0, "steps": steps, "note": ("%s: %s" % (" ".join(argv), "done" if rc == 0 else steps[-1]["error"]))}


def journal(home: Path | None = None, lines: int = 80, *, run: Runner = default_run, platform: str | None = None,
            env=None) -> list:
    """logs/launcher.log (each run's start and end with why), then the service manager's own lines."""
    out = []
    try:
        out = (Path(home or HOME) / "logs" / RUNS_LOG).read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError:
        pass
    f = service_file(platform, env)
    if manager(platform) == "systemd" and f is not None and f.exists():
        rc, so, se = run(["journalctl", "--user", "-u", UNIT, "-n", str(lines), "--no-pager", "-o", "short-iso"], 15.0)
        out += ["--- journalctl --user -u %s" % UNIT] + (so.splitlines() if rc == 0 else [(se or "").strip()[:200]])
    return out
