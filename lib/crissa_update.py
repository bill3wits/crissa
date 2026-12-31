"""HER UPDATE BUTTON (the User 2026-11-28: "when we install Wall can we add an icon to start menu? So i can click to start
script? on latest? Can we add an update button somewhere?").

The Control Panel and the Crissa key's menu show the build that runs and when it was installed; with the switch on they
look in ONE releases folder and offer the newest gated release there. Opening the icon installs that release (12-08, the
owner's words: auto-update is on, with a checkbox to turn it off; open_install below). The install is the hand-run cut
scripts' safeguards as code in the kit:

    preflight   the release's checksum (the bytes, not only the file), its gate line, room on disk, the card when the
                release asks for it, a new folder that does not exist yet, the launcher running the build we replace
    backup      her units and their drop-ins, the dock entry and her config files, under <home>/update-backups/<when>
    beside      the new folder is unpacked next to the old one and installed there (./install.sh); nothing live yet
    switch      the launcher unit is rewritten by the NEW kit from the running unit's own settings (old folder -> new),
                the dock / start-menu icon pointed at the new folder (kept on the newest build)
    restart     only when she is idle (no turn for 2 minutes, not speaking, no mouth build), or at once on his
                "Restart now"; at most IDLE_WAIT_S of waiting, then everything is put back
    proof       the launcher runs the new folder and is active, her player answers, VERSION reads the release's, the
                icon starts the new folder; any red line puts everything back (the way back is automatic)
    go back     "Go back to the previous build" restores the last backup and restarts on the old folder

A releases folder holds one folder per release: release.json + the kit tar + its .sha256 (+ a library tar):
    {"version": "1.0.23-local", "sha256": "<64 hex>", "date": "2026-11-29", "gate": "passed",
     "kit": "crissa-1.0.23-local-linux-x86_64.tar.gz", "folder": "crissa-1.0.23-local",
     "library": "crissa-library-1.0.23-local.tar.gz", "notes": ["what changed"], "limits": ["what is known not to work"],
     "need_gb": 8, "card_gb": 16, "after_install": [["scripts/x.py", "--arg"]]}
A release without `"gate": "passed"`, whose sha256 differs from its .sha256 file, or older than the build that runs is
never offered (it is listed with the reason). `after_install` runs the NEW kit's own steps (paths inside the new folder).

Switch: CRISSA_UPDATE (kit: CRISSA_UPDATE), default on. The folder: CRISSA_UPDATE_DIR, else <home>/update.json {"releases": dir}.
CRISSA_UPDATE=0 turns the version line, the button and the open-install off. The checkbox writes auto_on_open in that
file (default on). CRISSA_UPDATE_ON_OPEN=0 forces the open-install off. The open-install never runs on the house, while
the agent is on the air or a job runs, with too little disk, or for a release the button would not offer; it starts the
same unit the button starts (same checksum, gate and disk checks, restart only when idle).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ON_ENV = "CRISSA_UPDATE"
DIR_ENV = "CRISSA_UPDATE_DIR"
SETTINGS = "update.json"
RECORD = "update-record.json"        # every install by this button: version, sha, folder, when, from
STATE = "update-state.json"          # the running or last install: what step, what it said (the panel reads it)
LAST = "update-last-backup"          # the backup the "go back" restores
LOG = "update.log"
IDLE_WAIT_S = 1800.0
STALE_S = IDLE_WAIT_S + 3 * 3600.0     # a state left "running" this long by a job that died is not a running job
DISK_LIMIT_PCT = 89
CONFIG_FILES = ("tuning.local.json", "mouth-tier.json", "voice-tier.json", "agent.json", "flashhead/service.json")
_SHA = re.compile(r"^[0-9a-f]{64}$")

ROOT = Path(__file__).resolve().parent.parent


def on(env=None) -> bool:
    e = os.environ if env is None else env
    try:
        import crissa_home
        if crissa_home.is_house():
            return False
    except Exception:  # noqa: BLE001
        pass
    return str(e.get(ON_ENV, "1")).strip().lower() in ("1", "true", "yes", "on")


def auto_on_open(env=None, home=None) -> bool:
    """Opening the icon installs the offer. The checkbox writes auto_on_open; default on."""
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_UPDATE_ON_OPEN", "")).strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return True
    d = _read(_home(home) / SETTINGS)
    if "auto_on_open" in d:
        return bool(d.get("auto_on_open"))
    return True


def set_auto_on_open(on: bool, home=None) -> None:
    p = _home(home) / SETTINGS
    d = _read(p)
    d["auto_on_open"] = bool(on)
    _write(p, d)


def _home(home=None) -> Path:
    if home is not None:
        return Path(home)
    import crissa_home
    return Path(crissa_home.HOME)


def _read(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: Path, d: dict) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_name(".%s.%d.tmp" % (p.name, os.getpid()))
    t.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
    os.replace(t, p)


def releases_dir(home=None, env=None) -> Path | None:
    e = os.environ if env is None else env
    got = str(e.get(DIR_ENV) or "").strip() or str(_read(_home(home) / SETTINGS).get("releases") or "").strip()
    return Path(got).expanduser() if got else None


def version_key(v: str) -> tuple:
    """'1.0.22-local' -> (1, 0, 22); anything unreadable sorts first."""
    m = re.match(r"^\s*(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else (-1,)


def running(root: Path | None = None, home=None) -> dict:
    """The build that runs: its version (VERSION), its folder, when it was installed (this button's record, else the
    folder's VERSION file time) and its release sha when known."""
    r = Path(root or ROOT)
    try:
        ver = (r / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        ver = ""
    rec = next((x for x in reversed(_read(_home(home) / RECORD).get("installs") or [])
                if isinstance(x, dict) and str(x.get("folder") or "") == str(r)), None)
    at = str((rec or {}).get("at") or "")
    if not at:
        try:
            at = time.strftime("%Y-%m-%d %H:%M", time.localtime((r / "VERSION").stat().st_mtime))
        except OSError:
            at = ""
    return {"version": ver or "unknown", "folder": str(r), "installed_at": at, "sha8": str((rec or {}).get("sha8") or "")}


def read_release(d: Path) -> dict:
    """One release folder: the manifest with `why` set when it may not be offered."""
    m = _read(Path(d) / "release.json")
    out = dict(m, path=str(d), why="", sha8=str(m.get("sha256") or "").strip().lower()[:8])
    if not m:
        out["why"] = "no release.json"
        return out
    if str(m.get("gate") or "").strip().lower() != "passed":
        out["why"] = "its manifest has no 'gate: passed' line"
        return out
    kit = str(m.get("kit") or "")
    sha = str(m.get("sha256") or "").strip().lower()
    if not kit or "/" in kit or not (Path(d) / kit).is_file():
        out["why"] = "the kit file is missing"
    elif not _SHA.match(sha):
        out["why"] = "its manifest has no sha256"
    else:
        try:
            got = (Path(d) / (kit + ".sha256")).read_text(encoding="utf-8").split()[0].strip().lower()
        except (OSError, IndexError):
            got = ""
        if got != sha:
            out["why"] = "its .sha256 file does not match the manifest"
    folder = str(m.get("folder") or "")
    if not out["why"] and (not folder or "/" in folder or folder in (".", "..")):
        out["why"] = "its manifest names no folder"
    lib = str(m.get("library") or "")
    if not out["why"] and lib and ("/" in lib or not (Path(d) / lib).is_file()):
        out["why"] = "the library file is missing"
    return out


SET_LINE = "This version tests a newer Render set. Bring everything in line?"


def render_set_line(home=None, env=None) -> str:
    """After a kit update that carries a newer PROVEN Render set (runner, workflow files, engine files tested together):
    ONE line for the Render page and the Control Panel, '' when nothing is behind. It only asks: nothing is fetched, built or
    switched here (the person presses the Render page's key, or asks the agent). Reads the files' sizes, never a whole model
    file. Never raises."""
    try:
        import crissa_item_update as iu  # noqa: PLC0415
        import crissa_render_runner as rr  # noqa: PLC0415
        if not rr.on(env):
            return ""
        h = _home(home)
        item = iu.render_runner(h)
        cur = item.state()["current"]
        if not cur or not item.complete(cur):
            return ""
        return SET_LINE if iu.plan_alignment(iu.render_world(h, item, env), quick=True)["behind"] else ""
    except Exception:  # noqa: BLE001
        return ""


def view(home=None, env=None, root: Path | None = None) -> dict:
    """What the panel and the menu show: {on, running, offer, refused, releases_dir, state, can_go_back}."""
    if not on(env):
        return {"on": False}
    run_ = running(root, home)
    d = releases_dir(home, env)
    out = {"on": True, "running": run_, "offer": None, "refused": [], "releases_dir": str(d or ""),
           "state": _read(_home(home) / STATE), "can_go_back": bool(last_backup(home)),
           "auto_on_open": auto_on_open(env, home), "render_set_line": render_set_line(home, env)}
    if d is None:
        out["note"] = "No releases folder is set (update.json \"releases\")."
        return out
    if not d.is_dir():
        out["note"] = "The releases folder %s is not there." % d
        return out
    cur = version_key(run_["version"])
    good = []
    for sub in sorted(p for p in d.iterdir() if p.is_dir()):
        r = read_release(sub)
        if not r["why"] and version_key(r.get("version")) <= cur:
            r["why"] = "not newer than the build that runs"
        if r["why"]:
            out["refused"].append({"version": str(r.get("version") or sub.name), "why": r["why"]})
        else:
            good.append(r)
    if good:
        best = max(good, key=lambda r: version_key(r.get("version")))
        out["offer"] = {k: best.get(k) for k in ("version", "sha8", "date", "notes", "limits", "path")}
        out["line"] = "You run %s; %s is available." % (run_["version"], best.get("version"))
    else:
        out["line"] = "You run %s, the newest in the releases folder." % run_["version"]
    return out


def last_backup(home=None) -> Path | None:
    try:
        p = Path((_home(home) / LAST).read_text(encoding="utf-8").strip())
    except OSError:
        return None
    return p if (p / "backup.json").is_file() else None


# ---- the dock / start-menu icon follows the newest build ------------------------------------------------------------

def point_dock(desktop: Path, old: Path, new: Path) -> str:
    """Point the icon's Exec at the new folder: 'pointed', 'already', 'no icon', or a refusal. Only the Exec line moves."""
    p = Path(desktop)
    try:
        s = p.read_text(encoding="utf-8")
    except OSError:
        return "no icon"
    lines = s.splitlines(True)
    ex = [i for i, ln in enumerate(lines) if ln.startswith("Exec=")]
    if not ex:
        return "refused: the icon has no Exec line"
    if str(new) + "/" in lines[ex[0]]:
        return "already"
    if str(old) + "/" not in lines[ex[0]]:
        return "refused: the icon's Exec does not name the build we replace"
    lines[ex[0]] = lines[ex[0]].replace(str(old) + "/", str(new) + "/")
    t = p.with_name(".%s.%d.tmp" % (p.name, os.getpid()))
    t.write_text("".join(lines), encoding="utf-8")
    os.chmod(t, 0o755)
    os.replace(t, p)
    return "pointed"


# ---- the install ------------------------------------------------------------------------------------------------------

class Sys:
    """Everything the install touches outside the files, so tests hand it a fake."""

    def run(self, argv: list, timeout: float = 600.0, env: dict | None = None, cwd: str | None = None) -> tuple:
        try:
            p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
            return p.returncode, (p.stdout or "") + (p.stderr or "")
        except subprocess.TimeoutExpired:
            return 124, "timed out"
        except OSError as e:
            return 127, "%s: %s" % (type(e).__name__, e)

    def http_ok(self, url: str, timeout: float = 3.0) -> bool:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return 200 <= r.status < 300
        except Exception:  # noqa: BLE001
            return False

    def http_json(self, url: str, timeout: float = 3.0) -> dict:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                d = json.loads(r.read() or b"{}")
                return d if isinstance(d, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def disk(self, path: Path) -> tuple:
        u = shutil.disk_usage(str(path))
        return u.used, u.free

    def card_free_gb(self) -> float | None:
        rc, out = self.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], 10)
        try:
            return float(out.split()[0]) / 1024.0 if rc == 0 else None
        except (IndexError, ValueError):
            return None

    def now(self) -> float:
        return time.time()

    def sleep(self, s: float) -> None:
        time.sleep(s)


class Stop(Exception):
    """A preflight or a step refused: nothing live was changed (or it was put back)."""


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def mouths_building(home: Path, now: float) -> str:
    for f in (Path(home) / "cache" / "mouth-patch").glob("*/progress.json"):
        d = _read(f)
        try:
            fresh = now - f.stat().st_mtime < 600
        except OSError:
            fresh = False
        if d and not d.get("done") and fresh:
            return "%s of %s jobs" % (d.get("jobs_done", 0), d.get("total", 0))
    return ""


def in_conversation(home: Path, now: float, player_state=None) -> str:
    """HER conversation only (the cut scripts' rule): a line she spoke, a turn to her bridge, or her mouth on now. The
    bridge log is read WHOLE from its tail (no pipe: the cut scripts' `grep -q` under pipefail read false failures)."""
    logs = Path(home) / "logs"
    p = logs / "house-speak-lines.jsonl"
    try:
        if now - p.stat().st_mtime < 120:
            return "she spoke %d s ago" % (now - p.stat().st_mtime)
    except OSError:
        pass
    p = logs / "bridge.log"
    try:
        if now - p.stat().st_mtime < 120:
            with open(p, "rb") as f:
                f.seek(max(0, p.stat().st_size - 256 * 1024))     # the log's last 256 KiB
                tail = f.read().decode("utf-8", "replace").splitlines()
            for ln in reversed(tail):
                try:
                    r = json.loads(ln)
                    age = now - time.mktime(time.strptime(str(r.get("ts", ""))[:19], "%Y-%m-%dT%H:%M:%S"))
                except (ValueError, TypeError, AttributeError):
                    continue
                if age > 120:
                    break
                ev = r.get("event")
                if ev in ("dispatch", "reply", "wake") or (ev == "heard" and (r.get("crissa_hears") or r.get("crissa_hears"))):
                    return "a turn %d s ago" % age
    except OSError:
        pass
    if isinstance(player_state, dict) and (player_state.get("mouth") or {}).get("speaking"):
        return "she is speaking"
    return ""


class Install:
    """One install (or one way back) by the button, step by step, every step said in the state file and the log."""

    def __init__(self, home: Path, old: Path, sys_: Sys | None = None, env: dict | None = None,
                 unit: str | None = None, unit_dir: Path | None = None, desktop: Path | None = None,
                 player_url: str | None = None, launcher: str = "scripts/crissa.py"):
        self.home, self.old = Path(home), Path(old)
        self.sys = sys_ or Sys()
        self.env = dict(os.environ if env is None else env)
        try:
            import crissa_service as S
            self.unit = unit or S.UNIT
            self.unit_dir = Path(unit_dir or S.unit_dir(self.env))
        except ImportError:
            self.unit, self.unit_dir = unit or "crissa-launcher.service", Path(unit_dir or "")
        if desktop is None:
            try:
                import crissa_window
                desktop = crissa_window.apps_dir(self.env) / crissa_window.DESKTOP_ID
            except ImportError:
                desktop = Path.home() / ".local" / "share" / "applications" / "crissa.desktop"
        self.desktop = Path(desktop)
        if player_url is None:
            import crissa_ports                  # (77 11-28) the port table always ships beside this file; no literal port here
            player_url = crissa_ports.url("player")
        self.player = player_url.rstrip("/")
        self.launcher = launcher
        self.lines: list = []

    # -- saying what happens
    def say(self, step: str, text: str, ok: bool = True, **more) -> None:
        row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "step": step, "ok": ok, "text": text}
        self.lines.append(row)
        try:
            (self.home / "logs").mkdir(parents=True, exist_ok=True)
            with open(self.home / "logs" / LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            pass
        _write(self.home / STATE, dict(more, step=step, ok=ok, text=text, t=time.time(), lines=self.lines[-40:]))

    # -- what systemd says
    def execstart(self) -> str:
        rc, out = self.sys.run(["systemctl", "--user", "cat", self.unit], 20)
        return next((ln for ln in out.splitlines() if ln.startswith("ExecStart=")), "") if rc == 0 else ""

    def unit_env(self) -> dict:
        """The running launcher unit's own Environment= pairs (read whole, never through a pipe)."""
        rc, out = self.sys.run(["systemctl", "--user", "cat", self.unit], 20)
        env = {}
        for ln in out.splitlines() if rc == 0 else []:
            m = re.match(r'^Environment="([^=]+)=(.*)"\s*$', ln) or re.match(r"^Environment=([^=\s]+)=(\S*)\s*$", ln)
            if m:
                env[m.group(1)] = m.group(2)
        return env

    def active(self) -> bool:
        rc, out = self.sys.run(["systemctl", "--user", "is-active", self.unit], 20)
        return out.strip() == "active"

    def player_up(self, tries: int = 180) -> bool:
        for _ in range(max(1, tries)):
            if self.sys.http_ok(self.player + "/v1/state"):
                return True
            self.sys.sleep(1.0)
        return False

    def busy(self) -> str:
        now = self.sys.now()
        return (mouths_building(self.home, now) and "her mouths are building") or in_conversation(
            self.home, now, self.sys.http_json(self.player + "/v1/state"))

    # -- preflight
    def preflight(self, rel: dict, want_sha8: str) -> Path:
        d = Path(rel["path"])
        if rel.get("why"):
            raise Stop("this release may not be installed: %s" % rel["why"])
        if str(want_sha8 or "") != str(rel.get("sha8") or ""):
            raise Stop("the release's sha is %s, not %s" % (rel.get("sha8"), want_sha8))
        kit = d / str(rel["kit"])
        got = sha256_of(kit)
        if got != str(rel["sha256"]).lower():
            raise Stop("the kit file does not match its checksum (%s against %s)" % (got[:8], rel.get("sha8")))
        if rel.get("library"):
            lib = d / str(rel["library"])
            try:
                want = (d / (str(rel["library"]) + ".sha256")).read_text(encoding="utf-8").split()[0].strip().lower()
            except (OSError, IndexError):
                raise Stop("the library tar has no checksum file")
            if sha256_of(lib) != want:
                raise Stop("the library tar does not match its checksum")
        new = self.old.parent / str(rel["folder"])
        if new.exists():
            raise Stop("%s already exists: nothing was changed" % new)
        if not self.old.is_dir():
            raise Stop("%s is not there: nothing to go back to" % self.old)
        if str(self.old) + "/" not in self.execstart():
            raise Stop("the launcher does not run %s now: nothing was changed" % self.old)
        used, free = self.sys.disk(self.old.parent)
        need = float(rel.get("need_gb") or 8) * (1 << 30)
        after = int((used + need) * 100 / max(1, used + free))
        if after >= DISK_LIMIT_PCT:
            raise Stop("the disk would be at about %d %% after the new build (~%g GB): free room first" % (after, need / (1 << 30)))
        if rel.get("card_gb"):
            c = self.sys.card_free_gb()
            if c is None or c < float(rel["card_gb"]):
                raise Stop("the card has %s GB free; this release's install needs %s" % (
                    "no reading of" if c is None else "%.0f" % c, rel["card_gb"]))
        if mouths_building(self.home, self.sys.now()):
            raise Stop("her mouths are being built: a restart stops that build. Nothing was changed.")
        self.say("preflight", "release %s checked: checksum, room (about %d %% after), the launcher runs %s"
                 % (rel.get("sha8"), after, self.old.name))
        return new

    # -- backup
    def backup(self) -> Path:
        bk = self.home / "update-backups" / time.strftime("%Y%m%d-%H%M%S", time.localtime(self.sys.now()))
        (bk / "units").mkdir(parents=True, exist_ok=True)
        units = []
        for p in sorted(self.unit_dir.glob("*")) if self.unit_dir.is_dir() else []:
            if p.name.startswith(self.unit.split("-")[0] + "-"):
                dst = bk / "units" / p.name
                if p.is_dir():
                    shutil.copytree(p, dst, symlinks=True)
                else:
                    shutil.copy2(p, dst)
                units.append(p.name)
        files = []
        if self.desktop.is_file():
            shutil.copy2(self.desktop, bk / "icon.desktop")
            files.append("icon")
        for rel in CONFIG_FILES:
            src = self.home / rel
            if src.is_file():
                dst = bk / "config" / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                files.append(rel)
        _write(bk / "backup.json", {"old": str(self.old), "unit": self.unit, "units": units, "files": files,
                                    "execstart": self.execstart()})
        (self.home / LAST).write_text(str(bk) + "\n", encoding="utf-8")
        self.say("backup", "saved %d unit files and %d of her files in %s" % (len(units), len(files), bk))
        return bk

    # -- beside: unpack + the new folder's own install
    def beside(self, rel: dict, new: Path) -> None:
        d = Path(rel["path"])
        rc, out = self.sys.run(["tar", "xzf", str(d / rel["kit"]), "-C", str(new.parent)], 1800)
        if rc != 0 or not new.is_dir():
            raise Stop("the kit did not unpack into %s: %s" % (new, out[-200:]))
        if rel.get("library"):
            rc, out = self.sys.run(["tar", "xzf", str(d / rel["library"]), "-C", str(new)], 1800)
            if rc != 0:
                raise Stop("the library did not unpack: %s" % out[-200:])
        rc, out = self.sys.run(["./install.sh"], 3600, cwd=str(new))
        if rc != 0:
            raise Stop("./install.sh in the new folder failed: %s" % out[-300:])
        for step in rel.get("after_install") or []:
            argv = [str(x) for x in (step if isinstance(step, list) else [step])]
            if not argv or ".." in Path(argv[0]).parts or Path(argv[0]).is_absolute():
                raise Stop("an after_install step names a path outside the new folder: %s" % argv[:1])
            rc, out = self.sys.run([str(new / ".venv" / "bin" / "python")] + argv, 1800, cwd=str(new))
            if rc != 0:
                raise Stop("the release's step %s failed: %s" % (argv[0], out[-300:]))
        self.say("beside", "%s unpacked and installed beside %s (nothing live changed yet)" % (new.name, self.old.name))

    # -- switch the launcher and the icon
    def switch(self, new: Path) -> None:
        env = {k: v.replace(str(self.old), str(new)).replace(self.old.name, new.name) for k, v in self.unit_env().items()}
        env.setdefault("HOME", self.env.get("HOME", str(Path.home())))
        env.setdefault("PATH", self.env.get("PATH", "/usr/bin:/bin"))
        for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "DISPLAY", "WAYLAND_DISPLAY"):
            if self.env.get(k):
                env.setdefault(k, self.env[k])
        rc, out = self.sys.run([str(new / ".venv" / "bin" / "python"), str(new / self.launcher), "--service", "install"],
                               600, env=env, cwd=str(new))
        if rc != 0:
            raise Stop("the new kit's service install failed: %s" % out[-300:])
        self.sys.run(["systemctl", "--user", "daemon-reload"], 60)
        if str(new) + "/" not in self.execstart():
            raise Stop("the rewritten launcher unit does not run %s" % new)
        got = point_dock(self.desktop, self.old, new)
        if got.startswith("refused"):
            raise Stop("the start-menu icon: %s" % got)
        self.say("switch", "the launcher unit now runs %s; the start-menu icon: %s" % (new.name, got))

    def wait_idle(self, now_ok: bool) -> None:
        if now_ok:
            self.say("restart", "restarting now (his 'Restart now')")
            return
        t0 = self.sys.now()
        while True:
            b = self.busy()
            if not b:
                return
            if self.sys.now() - t0 >= IDLE_WAIT_S:
                raise Stop("she was not idle for %d minutes (%s)" % (IDLE_WAIT_S // 60, b))
            self.say("restart", "waiting for her to be idle: %s" % b)
            self.sys.sleep(15.0)

    def proof(self, new: Path, version: str) -> list:
        red = []
        if str(new) + "/" not in self.execstart():
            red.append("the launcher does not run %s" % new.name)
        if not self.active():
            red.append("the launcher is not active")
        if not self.player_up(tries=5):
            red.append("her player does not answer")
        try:
            v = (new / "VERSION").read_text(encoding="utf-8").strip()
        except OSError:
            v = ""
        if v != str(version):
            red.append("VERSION reads %r, not %s" % (v, version))
        try:
            if self.desktop.is_file() and str(new) + "/" not in self.desktop.read_text(encoding="utf-8"):
                red.append("the start-menu icon does not start %s" % new.name)
        except OSError:
            pass
        return red

    def record(self, rel: dict, new: Path) -> None:
        r = _read(self.home / RECORD)
        rows = [x for x in r.get("installs") or [] if isinstance(x, dict)]
        rows.append({"version": rel.get("version"), "sha8": rel.get("sha8"), "folder": str(new),
                     "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.sys.now())), "from": str(self.old)})
        _write(self.home / RECORD, {"installs": rows[-20:]})

    def install(self, rel: dict, want_sha8: str, now_ok: bool = False) -> bool:
        """The whole install. True when proven; False when refused (nothing changed) or put back."""
        bk = None
        try:
            new = self.preflight(rel, want_sha8)
            if not now_ok and self.busy():
                self.say("preflight", "she is busy (%s): the install waits at the restart step" % self.busy())
            bk = self.backup()
            self.beside(rel, new)
            self.switch(new)
            self.wait_idle(now_ok)
            self.sys.run(["systemctl", "--user", "restart", self.unit], 120)
            if not self.player_up():
                raise Stop("the new launcher did not start")
            red = self.proof(new, str(rel.get("version")))
            if red:
                raise Stop("the proof: " + "; ".join(red))
        except Stop as e:
            if bk is None:
                self.say("refused", str(e), ok=False, done=True)
                return False
            self.say("put back", "%s: putting the previous build back" % e, ok=False)
            back = self.go_back(now_ok=True)
            self.say("put back", "the previous build is back" if back else "THE WAY BACK FAILED: see %s" % (
                self.home / "logs" / LOG), ok=False, done=True)
            return False
        self.record(rel, new)
        _trigger_knowledge_refresh("kit,models,release", force=True)
        self.say("done", "%s is installed and proven; the previous build stays on disk (Go back)" % rel.get("version"),
                 done=True, version=rel.get("version"))
        return True

    def go_back(self, now_ok: bool = False) -> bool:
        """Restore the last backup: her units and drop-ins as they were, her files, the icon; restart on the old folder."""
        bk = last_backup(self.home)
        if bk is None:
            self.say("go back", "no backup to go back to", ok=False, done=True)
            return False
        meta = _read(bk / "backup.json")
        try:
            if not now_ok:
                self.wait_idle(False)
        except Stop as e:
            self.say("go back", str(e), ok=False, done=True)
            return False
        keep = set(meta.get("units") or [])
        prefix = self.unit.split("-")[0] + "-"
        for p in sorted(self.unit_dir.glob(prefix + "*")) if self.unit_dir.is_dir() else []:
            if p.name not in keep:
                shutil.move(str(p), str(bk / ("set-aside-" + p.name)))
        for name in keep:
            src, dst = bk / "units" / name, self.unit_dir / name
            if src.is_dir():
                if dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(src, dst, symlinks=True)
            elif src.is_file():
                shutil.copy2(src, dst)
        if (bk / "icon.desktop").is_file():
            shutil.copy2(bk / "icon.desktop", self.desktop)
        for rel in meta.get("files") or []:
            if rel != "icon" and (bk / "config" / rel).is_file():
                (self.home / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bk / "config" / rel, self.home / rel)
        self.sys.run(["systemctl", "--user", "daemon-reload"], 60)
        self.sys.run(["systemctl", "--user", "restart", self.unit], 120)
        ok = self.player_up() and str(meta.get("old") or "") + "/" in self.execstart()
        if ok and not now_ok:
            _trigger_knowledge_refresh("kit,models,release", force=True)
        self.say("go back", "back on %s" % Path(str(meta.get("old") or "")).name if ok else
                 "the previous build did not come back", ok=ok, done=True)
        return ok


def _trigger_knowledge_refresh(sources_str: str = "kit,models,release", force: bool = True, env=None,
                               post=None, sync: bool = False) -> bool:
    """Fire-and-forget POST /v1/refresh to the loopback knowledge lane; never blocks or fails the caller."""
    import threading
    import urllib.parse
    import urllib.request
    e = os.environ if env is None else env
    if str(e.get("CRISSA_KNOWLEDGE_AUTO_REFRESH", "1")).strip().lower() in ("0", "off", "false", "no"):
        return False
    url = str(e.get("CRISSA_KNOWLEDGE_URL") or "").strip()
    if not url:
        try:
            import crissa_ports  # noqa: PLC0415
            url = str(crissa_ports.url("knowledge") or "").strip()
        except Exception:  # noqa: BLE001
            return False
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        return False
    target = url.rstrip("/") + "/v1/refresh"
    payload = {"source": str(sources_str), "force": bool(force)}

    def _send():
        try:
            if post is not None:
                post(target, payload)
                return
            req = urllib.request.Request(target, data=json.dumps(payload).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=2.5):  # noqa: S310 - loopback only
                pass
        except Exception:  # noqa: BLE001
            pass

    if sync:
        _send()
    else:
        threading.Thread(target=_send, name="knowledge-refresh-hook", daemon=True).start()
    return True


# ---- the panel's two keys: started in a unit of their own, so the launcher's restart never stops them ------------------

def start(action: str, home=None, env=None, sha8: str = "", now_ok: bool = False, run=None,
          python: str | None = None) -> dict:
    """His click: run this module as a transient user unit (`systemd-run --user`). Refused while one runs."""
    if not on(env):
        return {"ok": False, "error": "the update button is off here"}
    h = _home(home)
    st = _read(h / STATE)
    if st and not st.get("done") and time.time() - float(st.get("t") or 0) < STALE_S:
        return {"ok": False, "error": "an update is already running (%s)" % st.get("step")}
    argv = [python or sys.executable, str(Path(__file__).resolve()), action, "--home", str(h)]
    if action == "install":
        v = view(h, env)
        offer = v.get("offer") or {}
        if not offer:
            return {"ok": False, "error": "no release to install"}
        if str(sha8) != str(offer.get("sha8")):
            return {"ok": False, "error": "the release on offer is %s, not %s" % (offer.get("sha8"), sha8)}
        argv += ["--release", str(offer.get("path")), "--sha8", str(sha8)]
    elif action == "go-back":
        if last_backup(h) is None:
            return {"ok": False, "error": "no previous build to go back to"}
    else:
        return {"ok": False, "error": "no such action"}
    if now_ok:
        argv.append("--now")
    _write(h / STATE, {"step": "starting", "ok": True, "text": "starting (%s)" % action, "t": time.time(), "lines": []})
    try:
        import crissa_service
        prefix = crissa_service.UNIT.split("-")[0]
    except ImportError:
        prefix = "crissa"
    unit = "%s-update-%d" % (prefix, int(time.time()))
    rc, out = (run or Sys().run)(["systemd-run", "--user", "--collect", "--unit", unit, "--"] + argv, 30)
    if rc != 0:
        _write(h / STATE, {"step": "refused", "ok": False, "done": True, "text": "could not start: %s" % out[-200:]})
        return {"ok": False, "error": "the update could not start: %s" % out[-200:]}
    return {"ok": True, "unit": unit}


def open_install(home=None, env=None, root: Path | None = None, state_fn=None, disk=None, run=None) -> dict:
    """OPENING THE ICON (12-08): install the release on offer, when it is safe. Returns {"started", "line", "why"}:
    `line` is the one plain line to show ('' = nothing to say), `why` the reason for the log. Nothing here raises.
    It starts the button's own unit (start()), so the checksum, gate and newer-than-installed checks, the room check and
    the restart only at an idle moment are the button's. It adds the opening's own refusals: off (the switch, the box,
    the house), the agent on the air, a job running, an update already running, too little disk."""
    nothing = {"started": False, "line": "", "why": ""}
    try:
        if not on(env) or not auto_on_open(env, home):
            return nothing
        h = _home(home)
        v = view(h, env, root)
        offer = v.get("offer") or {}
        if not offer:
            return nothing
        version = offer.get("version")
        now = time.time()
        busy = mouths_building(h, now)
        if busy:
            busy = "mouths are building (%s)" % busy
        if not busy:
            player = {}
            try:
                if state_fn is not None:
                    player = state_fn() or {}
                else:
                    import crissa_ports
                    player = Sys().http_json(crissa_ports.url("player") + "/v1/state", 2.0)
            except Exception:  # noqa: BLE001
                player = {}
            busy = in_conversation(h, now, player)
        st = _read(h / STATE)
        if not busy and st and not st.get("done") and now - float(st.get("t") or 0) < STALE_S:
            busy = "an update is already running (%s)" % st.get("step")
        if busy:
            return {"started": False, "why": busy,
                    "line": "Crissa %s is ready. The agent is busy now, so nothing was installed. Open Crissa again "
                            "when it is quiet." % version}
        folder = str((v.get("running") or {}).get("folder") or "")
        if folder:
            used, free = (disk or Sys().disk)(Path(folder).parent)
            need = float(read_release(Path(str(offer.get("path")))).get("need_gb") or 8) * (1 << 30)
            after = int((used + need) * 100 / max(1, used + free))
            if after >= DISK_LIMIT_PCT:
                return {"started": False, "why": "disk",
                        "line": "Crissa %s is the update. This disk is too full to install it (about %d %% after). "
                                "Free room, then open Crissa again." % (version, after)}
        out = start("install", h, env, sha8=str(offer.get("sha8") or ""), run=run)
        if out.get("ok"):
            return {"started": True, "why": "",
                    "line": "Installing Crissa %s. It restarts on that build when it is quiet." % version}
        return {"started": False, "why": str(out.get("error") or ""),
                "line": "Crissa %s was not installed: %s" % (version, str(out.get("error") or "the update did not start")[:160]
                                                                .replace("\n", " "))}
    except Exception as e:  # noqa: BLE001
        return {"started": False, "why": "%s: %s" % (type(e).__name__, e),
                "line": "The update check did not finish. Crissa opens as usual."}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Crissa's update button (run by the Control Panel)")
    ap.add_argument("action", choices=("install", "go-back"))
    ap.add_argument("--home", required=True)
    ap.add_argument("--release", default="")
    ap.add_argument("--sha8", default="")
    ap.add_argument("--now", action="store_true", help="his 'Restart now': no wait for her to be idle")
    a = ap.parse_args(argv)
    if str(ROOT / "lib") not in sys.path:
        sys.path.insert(0, str(ROOT / "lib"))
    job = Install(Path(a.home), ROOT)
    if a.action == "go-back":
        return 0 if job.go_back(now_ok=a.now) else 1
    return 0 if job.install(read_release(Path(a.release)), a.sha8, now_ok=a.now) else 1


if __name__ == "__main__":
    raise SystemExit(main())
