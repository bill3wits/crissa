"""The kit's own brain picker (build 28, plan C1): the server half of the Control Panel's brain card, for a kit that carries
no other picker. Same small contract the card (lib/crissa_panel_brain.py) calls, so the card needs no second code path.

What it does: reads the presets from config/crissa-brain-presets.json (the file's `unit` key names the unit), finds each
preset's model folder with the card's own folder finder (crissa_panel_brain.brains_on_disk: the Hugging Face cache, the
state home's models folder, CRISSA_PANEL_BRAIN_DIRS), and writes ONE drop-in for that unit under the user systemd folder.
What it never does: start, stop or restart anything (the card's switch restarts at its own quiet moment, after the person
pressed the key), pull a model, or write anything but that one drop-in and its way-back copy.

Calls the card makes (see lib/crissa_panel_brain.py): presets("ops"), current("ops"), pinned("ops"), lane_of("ops")
[unit, model_env, script_default], enabled(), set_brain(preset, by=, owe=), dropin_path("ops"), _atomic_write(path, text),
daemon_reload(). Extra here: go_back(), restart_owed(), status().

The way back: before a drop-in is written the one that was there is copied next to it (<name>.previous; <name>.was-none
when there was none). go_back() puts it back byte for byte (or removes the drop-in when there was none).

Refusals (one plain sentence each, nothing written): unknown preset, model folder not on this computer (the card then
offers Pull), a folder that does not look like a model (no config.json with a language-model architecture, no weights),
the unit not installed.

Paths for tests: CRISSA_SYSTEMD_USER_DIR, CRISSA_SYSTEMD_EXTRA_DIRS (os.pathsep list, default the system user-unit folders),
CRISSA_BRAIN_PROC_ROOT, CRISSA_BRAINS_JSON, CRISSA_PANEL_BRAIN_DIRS (the card's own). Every systemctl call goes through
`_run`, which a test replaces.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT_PRESETS = ROOT / "config" / "crissa-brain-presets.json"
DROPIN_NAME = "50-brain.conf"
LANE = {"unit": "ops.service", "model_env": "OPS_MODEL", "prefix": "OPS_", "dropin": DROPIN_NAME, "script_default": ""}


def _presets_path() -> Path:
    return Path(os.environ.get("CRISSA_BRAINS_JSON") or KIT_PRESETS)


def load() -> dict:
    try:
        d = json.loads(_presets_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"presets": {}, "default": "", "unit": LANE["unit"]}
    if not isinstance(d, dict) or not isinstance(d.get("presets"), dict):
        return {"presets": {}, "default": "", "unit": LANE["unit"]}
    if str(os.environ.get("CRISSA_BRAIN_ROWS_EXTRA", "0")).strip().lower() not in ("1", "true", "yes", "on"):   # 0 (shipped) | 1: the further brains marked "extra" are listed only at 1
        d = dict(d, presets={k: v for k, v in d["presets"].items() if not (isinstance(v, dict) and v.get("extra"))})
    return d


def lane_of(lane: str | None = "ops") -> dict:
    """The lane's facts; KeyError on a lane this picker does not own (only the one lane the presets file names)."""
    if str(lane or "ops") != "ops":
        raise KeyError(lane)
    unit = str(load().get("unit") or LANE["unit"])
    if "/" in unit or not unit.endswith(".service"):
        unit = LANE["unit"]
    return dict(LANE, unit=unit)


def enabled() -> bool:
    return True


def user_dir() -> Path:
    return Path(os.environ.get("CRISSA_SYSTEMD_USER_DIR") or (Path.home() / ".config" / "systemd" / "user"))


def dropin_dir(lane: str = "ops") -> Path:
    return user_dir() / (lane_of(lane)["unit"] + ".d")


def dropin_path(lane: str = "ops") -> Path:
    return dropin_dir(lane) / lane_of(lane)["dropin"]


def _unit_dirs() -> list[Path]:
    extra = os.environ.get("CRISSA_SYSTEMD_EXTRA_DIRS")
    more = ["/etc/systemd/user", "/usr/lib/systemd/user"] if extra is None else [x for x in extra.split(os.pathsep) if x]
    return [user_dir()] + [Path(x) for x in more]


def unit_installed(lane: str = "ops") -> bool:
    name = lane_of(lane)["unit"]
    return any((d / name).is_file() for d in _unit_dirs())


# ---- the model folders: the card's own finder ---------------------------------------------------------------------
def _card():
    import crissa_panel_brain  # noqa: PLC0415
    return crissa_panel_brain


def resolve_model(name: str) -> str:
    """A folder NAME -> where the card's finder holds it; a path, or a name nothing holds, comes back as it was."""
    n = str(name or "")
    if not n or "/" in n:
        return n
    try:
        for b in _card().brains_on_disk():
            if b["label"] == n or Path(b["path"]).name == n:
                return b["path"]
        for root in _card().model_dirs():                  # a folder of that name that is not a model: kept, to be refused by name
            if (root / n).is_dir():
                return str(root / n)
    except Exception:  # noqa: BLE001  no card module / unreadable folders: the name stays a name
        pass
    return n


def _folder_problem(model: str, label: str) -> str:
    """'' when `model` is a folder that looks like a model; else one plain sentence (nothing is switched)."""
    if not model or not Path(model).is_absolute() or not Path(model).is_dir():
        return "%s is not on this computer yet, so nothing was switched. Pull it first." % label
    try:
        looks = _card()._is_brain(Path(model))
    except Exception:  # noqa: BLE001
        looks = False
    if not looks:
        return "The folder for %s does not look like a model (no config or weights in it), so nothing was switched." % label
    return ""


# ---- presets ------------------------------------------------------------------------------------------------------
def presets(lane: str = "ops") -> list[dict]:
    d = load()
    ln = lane_of(lane)
    out = []
    for key, p in d["presets"].items():
        if not isinstance(p, dict):
            continue
        env = {str(k): str(v) for k, v in (p.get("env") or {}).items()}
        if ln["model_env"] in env:
            env[ln["model_env"]] = resolve_model(env[ln["model_env"]])
        item = {"key": key, "label": str(p.get("label") or key), "short": str(p.get("short") or key),
                "notes": str(p.get("notes") or ""), "env": env, "default": key == str(d.get("default") or "")}
        if isinstance(p.get("thinking"), dict):      # (build 31) a brain whose thinking cannot be switched off says so: the card reads this
            item["thinking"] = p["thinking"]
        out.append(item)
    return out


def default_key(lane: str = "ops") -> str:
    return str(load().get("default") or "")


def key_for_model(model: str | None, lane: str = "ops") -> str | None:
    ln = lane_of(lane)
    m = str(model or "").strip() or ln["script_default"]
    for p in presets(lane):
        if p["env"].get(ln["model_env"], ln["script_default"]) == m:
            return p["key"]
    return None


# ---- reads (systemctl show only) ---------------------------------------------------------------------------------------
def _run(argv: list, timeout: float = 8.0):
    """The one place a command is run. Replaced by a test."""
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)   # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return None


def _show(props: list, unit: str) -> dict:
    r = _run(["systemctl", "--user", "show", unit, "-p", ",".join(props)])
    out = {}
    for line in ((r.stdout if r else "") or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _proc_root() -> Path:
    return Path(os.environ.get("CRISSA_BRAIN_PROC_ROOT") or "/proc")


def current(lane: str = "ops") -> dict:
    """The RUNNING lane's brain: {key, model, pid, running}; key None when nothing runs or the model is not a preset."""
    ln = lane_of(lane)
    try:
        pid = int(_show(["MainPID"], ln["unit"]).get("MainPID") or 0)
    except ValueError:
        pid = 0
    if pid <= 0:
        return {"key": None, "model": "", "pid": 0, "running": False}
    try:
        raw = (_proc_root() / str(pid) / "environ").read_bytes()
    except OSError:
        return {"key": None, "model": "", "pid": pid, "running": True, "error": "environ unreadable"}
    model = ""
    tag = (ln["model_env"] + "=").encode()
    for tok in raw.split(b"\0"):
        if tok.startswith(tag):
            model = tok[len(tag):].decode("utf-8", "replace")
    return {"key": key_for_model(model, lane), "model": model or ln["script_default"], "pid": pid, "running": True}


def parse_environment(line: str) -> dict:
    out = {}
    try:
        toks = shlex.split(line or "")
    except ValueError:
        toks = (line or "").split()
    for t in toks:
        if "=" in t:
            k, v = t.split("=", 1)
            out[k] = v
    return out


def pinned(lane: str = "ops") -> dict:
    """The NEXT start's brain as systemd holds the unit now: {key, model, env, dropin}."""
    ln = lane_of(lane)
    env = parse_environment(_show(["Environment"], ln["unit"]).get("Environment", ""))
    model = env.get(ln["model_env"], "")
    return {"key": key_for_model(model, lane), "model": model or ln["script_default"],
            "env": {k: v for k, v in env.items() if k.startswith(ln["prefix"])}, "dropin": dropin_path(lane).is_file()}


def restart_owed(lane: str = "ops") -> bool:
    """A restart is owed when the drop-in names a model other than the one running (nothing running = owed once written)."""
    p = dropin_path(lane)
    if not p.is_file():
        return False
    want = parse_environment(" ".join(ln[len("Environment="):] for ln in p.read_text(encoding="utf-8").splitlines()
                                      if ln.startswith("Environment="))).get(lane_of(lane)["model_env"], "")
    cur = current(lane)
    return not (cur.get("running") and str(cur.get("model") or "") == want)


def status(lane: str = "ops") -> dict:
    cur, pin = current(lane), pinned(lane)
    return {"ok": True, "lane": lane, "unit": lane_of(lane)["unit"], "presets": presets(lane), "default": default_key(lane),
            "current": cur, "pinned": pin, "enabled": enabled(), "restart_owed": restart_owed(lane),
            "unit_installed": unit_installed(lane)}


# ---- the write ----------------------------------------------------------------------------------------------------------
def render_dropin(key: str, when: str | None = None, lane: str = "ops") -> str:
    ln = lane_of(lane)
    p = next((x for x in presets(lane) if x["key"] == key), None)
    if p is None:
        raise KeyError(key)
    when = when or time.strftime("%Y-%m-%d %H:%M")
    head = [
        "# brain: %s (preset %s) - written by the Control Panel's brain card, %s." % (p["label"], key, when),
        ("# " + p["notes"]) if p["notes"] else "#",
        "# Way back: the card's Go back key, or put the .previous file next to this one back in its place,",
        "# then run systemctl --user daemon-reload and restart %s." % ln["unit"],
        "[Service]",
    ]
    return "\n".join(head + ["Environment=%s=%s" % (k, v) for k, v in p["env"].items()]) + "\n"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.stem + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def daemon_reload() -> tuple:
    """systemd re-reads its drop-ins. Neither a start nor a restart."""
    r = _run(["systemctl", "--user", "daemon-reload"], timeout=30)
    if r is None:
        return False, "systemctl did not answer"
    return r.returncode == 0, ((r.stderr or r.stdout or "").strip())[:200]


def _keep_previous(path: Path) -> None:
    prev, none = path.with_name(path.name + ".previous"), path.with_name(path.name + ".was-none")
    if path.is_file():
        _atomic_write(prev, path.read_text(encoding="utf-8"))
        try:
            none.unlink()
        except FileNotFoundError:
            pass
    else:
        _atomic_write(none, "")
        try:
            prev.unlink()
        except FileNotFoundError:
            pass


def set_brain(key: str, by: str = "control-panel", owe=None, lane: str = "ops") -> dict:
    """Pin `key` for the unit's next start: ONE drop-in, the old one kept as the way back. Never starts or restarts. A
    refusal is {ok: False, refused: <one plain sentence>} and nothing is written."""
    try:
        ln = lane_of(lane)
    except KeyError:
        return {"ok": False, "refused": "This kit has no %s brain lane." % lane}
    p = next((x for x in presets(lane) if x["key"] == str(key)), None)
    if p is None:
        return {"ok": False, "refused": "There is no brain called %s in the kit's list, so nothing was switched." % key}
    bad = _folder_problem(p["env"].get(ln["model_env"], ""), p["label"])
    if bad:
        return {"ok": False, "refused": bad}
    if not unit_installed(lane):
        return {"ok": False, "refused": "The brain server (%s) is not installed on this computer, so nothing was switched." % ln["unit"]}
    path = dropin_path(lane)
    _keep_previous(path)
    _atomic_write(path, render_dropin(key, lane=lane))
    reloaded, note = daemon_reload()
    owed = restart_owed(lane)
    why = "%s is pinned to %s; restart %s to serve it" % (ln["unit"], p["label"], ln["unit"])
    if owed and owe is not None:
        try:
            owe(ln["unit"], why, by)
        except Exception as e:  # noqa: BLE001  the pin stands; the note is only a belt
            note = (note + " | owe: " + str(e)[:120]).strip(" |")
    return {"ok": True, "lane": lane, "key": key, "dropin": str(path), "daemon_reload": reloaded, "note": note,
            "restart_owed": owed, "why": why}


def go_back(lane: str = "ops") -> dict:
    """Put the drop-in that was there before the last switch back, byte for byte (or remove the one written when there was none)."""
    path = dropin_path(lane)
    prev, none = path.with_name(path.name + ".previous"), path.with_name(path.name + ".was-none")
    if prev.is_file():
        _atomic_write(path, prev.read_text(encoding="utf-8"))
        prev.unlink()
    elif none.is_file():
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        none.unlink()
    else:
        return {"ok": False, "refused": "There is no earlier brain setting to go back to."}
    reloaded, note = daemon_reload()
    return {"ok": True, "daemon_reload": reloaded, "note": note, "restart_owed": restart_owed(lane)}
