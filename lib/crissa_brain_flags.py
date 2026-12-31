"""Ops & Crew Easy-vs-Dev mode controls, Model README reader, and validated user overrides (Build 32 §2).

Master kill switch: CRISSA_PANEL_BRAIN_FLAGS (default "0").
When off:
  - Panel routes /v1/brain/readme, /v1/brain/flags, /v1/brain/dev return 404.
  - No Easy/Dev metadata is attached to brain view or brain:* tiles.
  - adjust_brain_lane tool is not offered.

All user-owned state lives under <state home> (brain-lane-overrides.json, brain-roads.json, brain-scripts/)
or the user systemd dir (HOUSE_SYSTEMD_USER_DIR / CRISSA_SYSTEMD_USER_DIR / ~/.config/systemd/user).
Shipped kit files are strictly read-only and never modified.
All rendered flags are argv lists only (no shell). No text shown to a person uses "her" or "she".
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shlex
import stat
import subprocess
import tempfile
import time
from pathlib import Path

SWITCH_ENV = "CRISSA_PANEL_BRAIN_FLAGS"
OVERRIDES_FILE = "brain-lane-overrides.json"
ROADS_FILE = "brain-roads.json"
USER_SCRIPTS_DIR = "brain-scripts"
SCHEMA_VERSION = 1
README_CAP_BYTES = 128 * 1024
LANES = ("ops", "crew")

_FALSE = ("", "0", "off", "false", "no")
_TRUE = ("1", "on", "true", "yes")
_SHELL_META = re.compile(r"[;&|`$><\r\n\x00\\]")
_SYSTEMD_ENV_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_SAFE_BACKUP_NAME = re.compile(r"^[A-Za-z0-9._-]{1,200}\.bak-[0-9]{8}-[0-9]{6}(?:-[0-9]+)?$")

REASONING_EFFORTS = ("", "low", "medium", "high", "xhigh")

# Allowlisted Easy-mode schema per lane (ops | crew).
SCHEMA: dict[str, dict] = {
    "reasoning_effort": {
        "type": "enum",
        "choices": REASONING_EFFORTS,
        "default": "",
        "label": "Reasoning effort",
        "description": "Requested reasoning effort level for the lane.",
    },
    "enable_thinking": {
        "type": "bool",
        "nullable": True,
        "default": None,
        "label": "Enable thinking",
        "description": "Toggle thinking mode on or off (null leaves the engine default).",
    },
    "thinking_budget": {
        "type": "int",
        "min": 0,
        "max": 32768,
        "nullable": True,
        "default": None,
        "label": "Thinking budget",
        "description": "Maximum thinking tokens (0 to 32768).",
    },
    "max_num_seqs": {
        "type": "int",
        "min": 1,
        "max": 256,
        "nullable": True,
        "default": None,
        "label": "Max concurrent sequences",
        "description": "Server concurrency limit (--max-num-seqs / --max-running-requests, 1 to 256).",
    },
    "context_length": {
        "type": "int",
        "min": 2048,
        "max": 1048576,
        "nullable": True,
        "default": None,
        "label": "Context length",
        "description": "Maximum sequence context length (2048 to 1048576).",
    },
    "gpu_memory_utilization": {
        "type": "float",
        "min": 0.10,
        "max": 0.98,
        "nullable": True,
        "default": None,
        "label": "GPU memory utilization",
        "description": "Fraction of card memory reserved (0.10 to 0.98; --gpu-memory-utilization / --mem-fraction-static).",
    },
}

DEFAULT_FLAGS: dict = {k: spec["default"] for k, spec in SCHEMA.items()}

FORBIDDEN_KEYS = frozenset({
    "shell", "script", "cmd", "command", "argv", "exec", "exec_start",
    "password", "passphrase", "secret", "token", "api_key",
    "double_secure", "secure_hold", "hold", "visit_lamp",
})


def on(env=None) -> bool:
    """True when CRISSA_PANEL_BRAIN_FLAGS is enabled (ships default '0')."""
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in _TRUE


def _home(home=None) -> Path:
    if home:
        return Path(home)
    import crissa_home  # noqa: PLC0415
    return Path(crissa_home.home())


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _systemd_user_dir(env=None) -> Path:
    e = os.environ if env is None else env
    for k in ("HOUSE_SYSTEMD_USER_DIR", "CRISSA_SYSTEMD_USER_DIR"):
        v = str(e.get(k) or "").strip()
        if v:
            return Path(v).expanduser()
    return Path.home() / ".config" / "systemd" / "user"


def norm_lane(lane: str) -> str:
    """Normalize and validate lane name ('ops' | 'crew')."""
    lv = str(lane or "").strip().lower()
    if lv not in LANES:
        raise ValueError("Invalid lane %r; expected 'ops' or 'crew'." % (lane,))
    return lv


def _check_no_shell_meta(val: str, key: str) -> None:
    if _SHELL_META.search(val):
        raise ValueError("Field %r contains disallowed shell metacharacters." % (key,))


def validate_flags(raw: dict) -> dict:
    """Strictly validate an Easy-mode flags patch against the allowlisted schema.

    Raises ValueError for unknown/forbidden keys, non-dict input, wrong types,
    bool-as-int, NaN/Inf, out-of-range values, or shell metacharacters.
    Returns a clean dict containing only the validated keys present in `raw`.
    """
    if not isinstance(raw, dict):
        raise ValueError("Flags must be a JSON object.")
    cleaned: dict = {}
    for k, v in raw.items():
        if not isinstance(k, str):
            raise ValueError("Flag key must be a string.")
        if k in FORBIDDEN_KEYS:
            raise ValueError("Flag %r is not allowed." % (k,))
        if k not in SCHEMA:
            raise ValueError("Unknown flag %r; allowed keys: %s." % (k, ", ".join(SCHEMA.keys())))
        spec = SCHEMA[k]
        kind = spec["type"]
        if kind == "enum":
            if not isinstance(v, str):
                raise ValueError("Flag %r must be a string." % (k,))
            _check_no_shell_meta(v, k)
            vv = v.strip().lower()
            if vv not in spec["choices"]:
                raise ValueError(
                    "Invalid value %r for %r; expected one of: %s."
                    % (v, k, ", ".join(repr(c) for c in spec["choices"]))
                )
            cleaned[k] = vv
        elif kind == "bool":
            if v is None:
                cleaned[k] = None
            elif isinstance(v, bool):
                cleaned[k] = v
            else:
                raise ValueError("Flag %r must be a boolean or null." % (k,))
        elif kind == "int":
            if v is None:
                cleaned[k] = None
            elif isinstance(v, bool) or not isinstance(v, int):
                raise ValueError("Flag %r must be an integer or null." % (k,))
            elif v < spec["min"] or v > spec["max"]:
                raise ValueError(
                    "Flag %r value %d out of range (%d..%d)." % (k, v, spec["min"], spec["max"])
                )
            else:
                cleaned[k] = v
        elif kind == "float":
            if v is None:
                cleaned[k] = None
            elif isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError("Flag %r must be a number or null." % (k,))
            else:
                fv = float(v)
                if not math.isfinite(fv):
                    raise ValueError("Flag %r must be a finite number." % (k,))
                if fv < spec["min"] or fv > spec["max"]:
                    raise ValueError(
                        "Flag %r value %g out of range (%.2f..%.2f)."
                        % (k, fv, spec["min"], spec["max"])
                    )
                cleaned[k] = round(fv, 4)
    return cleaned


def argv_flags_for(lane: str, engine: str, overrides: dict | None = None) -> list[str]:
    """Render argv-only engine CLI flags (no shell!) for a lane and engine ('vllm' | 'sglang').

    Validates `lane` and `overrides` strictly. Maps gpu_memory_utilization to
    --gpu-memory-utilization (vLLM) or --mem-fraction-static (SGLang).
    """
    norm_lane(lane)
    eng = str(engine or "").strip().lower()
    if eng not in ("vllm", "sglang"):
        raise ValueError("Unsupported engine %r; expected 'vllm' or 'sglang'." % (engine,))
    vals = validate_flags(overrides or {})
    argv: list[str] = []
    if vals.get("max_num_seqs") is not None:
        flag = "--max-num-seqs" if eng == "vllm" else "--max-running-requests"
        argv.extend([flag, str(vals["max_num_seqs"])])
    if vals.get("context_length") is not None:
        flag = "--max-model-len" if eng == "vllm" else "--context-length"
        argv.extend([flag, str(vals["context_length"])])
    if vals.get("gpu_memory_utilization") is not None:
        flag = "--gpu-memory-utilization" if eng == "vllm" else "--mem-fraction-static"
        argv.extend([flag, ("%.4f" % vals["gpu_memory_utilization"]).rstrip("0").rstrip(".")])
    return argv


def request_defaults_for(overrides: dict | None = None) -> dict:
    """Return validated per-request reasoning/thinking defaults extracted from Easy-mode overrides."""
    vals = validate_flags(overrides or {})
    out: dict = {}
    if vals.get("reasoning_effort"):
        out["reasoning_effort"] = vals["reasoning_effort"]
    if vals.get("enable_thinking") is not None:
        out["enable_thinking"] = vals["enable_thinking"]
    if vals.get("thinking_budget") is not None:
        out["thinking_budget"] = vals["thinking_budget"]
    return out


# ---- atomic write, backup, snapshot & deterministic rollback ---------------------------------------------------------
def _atomic_write_bytes(target: Path, data: bytes, mode: int = 0o600) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        try:
            os.fchmod(fd, mode)
        except OSError:
            pass
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _backup_stamp() -> str:
    now = time.time()
    base = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    us = int((now - int(now)) * 1_000_000)
    return "%s-%06d" % (base, us)


def _dated_backup(target: Path) -> str:
    """Create an atomic dated backup of `target` if it exists as a regular file. Returns backup path or ''."""
    if not target.exists():
        return ""
    st = os.lstat(target)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("Refusing to back up non-regular file: %s" % target.name)
    bak = target.with_name("%s.bak-%s" % (target.name, _backup_stamp()))
    data = target.read_bytes()
    _atomic_write_bytes(bak, data, mode=0o600)
    return str(bak)


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (OSError, ValueError):
        return False


def _ensure_no_symlink_target(target: Path, allowed_root: Path) -> None:
    root_res = allowed_root.resolve()
    # Walk from target up to allowed_root checking no existing component is a symlink outside allowed_root.
    if target.is_symlink():
        raise ValueError("Refusing to write through a symlink: %s" % target.name)
    parent = target.parent
    parent_res = parent.resolve() if parent.exists() else Path(os.path.realpath(str(parent)))
    try:
        parent_res.relative_to(root_res)
    except ValueError as exc:
        raise ValueError("Target path escapes allowed directory.") from exc
    if target.exists():
        st = os.lstat(target)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("Refusing to overwrite non-regular file: %s" % target.name)
        if not _is_within(target, root_res):
            raise ValueError("Target resolves outside allowed directory.")


def store_path(home=None) -> Path:
    return _home(home) / OVERRIDES_FILE


def snapshot(home=None, path: Path | None = None) -> dict:
    """Capture exact prior state of a user override file for deterministic supervisor rollback."""
    p = Path(path) if path is not None else store_path(home)
    if not p.exists():
        return {"path": str(p), "existed": False, "data": None}
    st = os.lstat(p)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("Cannot snapshot non-regular file: %s" % p.name)
    return {"path": str(p), "existed": True, "data": p.read_bytes()}


def restore(snap: dict) -> bool:
    """Deterministically restore a snapshot created by snapshot(). Never raises on missing absent file."""
    if not isinstance(snap, dict) or not snap.get("path"):
        return False
    p = Path(snap["path"])
    if snap.get("existed"):
        data = snap.get("data")
        if not isinstance(data, (bytes, bytearray)):
            return False
        _atomic_write_bytes(p, bytes(data), mode=0o600)
        return True
    try:
        if p.exists() or p.is_symlink():
            p.unlink()
    except FileNotFoundError:
        pass
    return True


def _allowed_roots(home=None, env=None) -> list[Path]:
    return [_home(home), _systemd_user_dir(env)]


def restore_backup(backup_path: str | Path, target_path: str | Path | None = None, *, home=None, env=None) -> dict:
    """Restore a dated backup onto its user-owned target file (strict containment & symlink checks)."""
    roots = _allowed_roots(home, env)
    bp = Path(backup_path)
    if not bp.exists() or bp.is_symlink():
        raise ValueError("Backup file does not exist or is a symlink.")
    st = os.lstat(bp)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("Backup path is not a regular file.")
    if not _SAFE_BACKUP_NAME.match(bp.name):
        raise ValueError("Backup filename is not a recognized dated backup.")
    bp_root = next((r for r in roots if _is_within(bp, r)), None)
    if bp_root is None:
        raise ValueError("Backup path is outside user-owned directories.")
    if target_path is None:
        orig_name = bp.name.split(".bak-", 1)[0]
        tp = bp.parent / orig_name
    else:
        tp = Path(target_path)
    tp_root = next((r for r in roots if _is_within(tp.parent, r)), None)
    if tp_root is None:
        raise ValueError("Target path is outside user-owned directories.")
    _ensure_no_symlink_target(tp, tp_root)
    data = bp.read_bytes()
    _atomic_write_bytes(tp, data, mode=0o600)
    return {"ok": True, "path": str(tp), "restored_from": str(bp)}


# ---- Easy-mode override store ----------------------------------------------------------------------------------------
def load_overrides(home=None) -> dict:
    """Load <state home>/brain-lane-overrides.json safely, returning normalized structure."""
    p = store_path(home)
    empty = {"version": SCHEMA_VERSION, "lanes": {ln: dict(DEFAULT_FLAGS) for ln in LANES}, "updated_at": ""}
    if not p.is_file():
        return empty
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if not isinstance(raw, dict):
        return empty
    lanes_raw = raw.get("lanes") if isinstance(raw.get("lanes"), dict) else {}
    lanes_out: dict[str, dict] = {}
    for ln in LANES:
        merged = dict(DEFAULT_FLAGS)
        lr = lanes_raw.get(ln)
        if isinstance(lr, dict):
            try:
                merged.update(validate_flags({k: v for k, v in lr.items() if k in SCHEMA}))
            except ValueError:
                pass
        lanes_out[ln] = merged
    return {
        "version": int(raw.get("version") or SCHEMA_VERSION),
        "lanes": lanes_out,
        "updated_at": str(raw.get("updated_at") or ""),
    }


def get_lane_flags(lane: str, home=None) -> dict:
    """Return current Easy-mode flag dict for `lane`."""
    ln = norm_lane(lane)
    return dict(load_overrides(home)["lanes"][ln])


def save_lane_flags(lane: str, patch: dict, home=None, *, merge: bool = True) -> dict:
    """Validate `patch`, create dated backup, and atomically persist to brain-lane-overrides.json."""
    ln = norm_lane(lane)
    clean_patch = validate_flags(patch)
    h = _home(home)
    p = store_path(h)
    _ensure_no_symlink_target(p, h)
    cur_doc = load_overrides(h)
    old_flags = dict(cur_doc["lanes"][ln])
    new_flags = dict(old_flags if merge else DEFAULT_FLAGS)
    new_flags.update(clean_patch)
    snap = snapshot(h, p)
    backup = _dated_backup(p)
    doc = {
        "version": SCHEMA_VERSION,
        "lanes": dict(cur_doc["lanes"], **{ln: new_flags}),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    raw_bytes = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_write_bytes(p, raw_bytes, mode=0o600)
    return {
        "ok": True,
        "lane": ln,
        "old": old_flags,
        "new": new_flags,
        "backup": backup,
        "path": str(p),
        "snapshot": snap,
    }


def flags_view(lane: str, home=None, *, engine: str = "vllm") -> dict:
    """JSON payload for GET /v1/brain/flags?lane=ops|crew."""
    ln = norm_lane(lane)
    cur = get_lane_flags(ln, home)
    eng = str(engine or "vllm").strip().lower()
    if eng not in ("vllm", "sglang"):
        eng = "vllm"
    return {
        "ok": True,
        "lane": ln,
        "version": SCHEMA_VERSION,
        "flags": cur,
        "schema": SCHEMA,
        "defaults": dict(DEFAULT_FLAGS),
        "argv_preview": {
            "vllm": argv_flags_for(ln, "vllm", cur),
            "sglang": argv_flags_for(ln, "sglang", cur),
        },
        "request_defaults": request_defaults_for(cur),
        "store": OVERRIDES_FILE,
    }


# ---- read-only Model README reader -----------------------------------------------------------------------------------
def _parse_model_dir_env(raw: str) -> dict[str, Path]:
    out: dict[str, Path] = {}
    raw = str(raw or "").strip()
    if not raw:
        return out
    if raw.startswith("{"):
        try:
            d = json.loads(raw)
        except ValueError:
            return out
        if isinstance(d, dict):
            for role, p in d.items():
                r = str(role or "").strip().lower()
                s = str(p or "").strip()
                if r in LANES and s and "://" not in s:
                    out[r] = Path(os.path.expanduser(s))
        return out
    for part in re.split(r"[,;]", raw):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            role, p = part.split("=", 1)
            r, s = role.strip().lower(), p.strip()
        else:
            r, s = "ops", part
        if r in LANES and s and "://" not in s:
            out[r] = Path(os.path.expanduser(s))
    return out


def _model_path_from_argv(cmd) -> str:
    argv = list(cmd) if isinstance(cmd, list) else []
    if isinstance(cmd, str):
        try:
            argv = shlex.split(cmd)
        except ValueError:
            return ""
    for i, tok in enumerate(argv):
        t = str(tok)
        if t in ("--model", "--model-path", "-m") and i + 1 < len(argv):
            return str(argv[i + 1]).strip()
        for flag in ("--model=", "--model-path="):
            if t.startswith(flag):
                return t[len(flag):].strip()
    return ""


def _crew_dropin_candidates(env=None) -> list[tuple[str, str, str]]:
    cands: list[tuple[str, str, str]] = []
    try:
        import crissa_krew_door as kd  # noqa: PLC0415
        cands.append((kd.DROPIN_DIR, kd.DROPIN_NAME, kd.MODEL_ENV + "="))
    except Exception:  # noqa: BLE001
        pass
    cands.append(("crew.service.d", "60-brain.conf", "CREW_UNSLOTH_MODEL="))
    return cands


def _crew_unit_name() -> str:
    try:
        import crissa_krew_door as kd  # noqa: PLC0415
        return kd.UNIT
    except Exception:  # noqa: BLE001
        return "crew.service"


def _crew_model_dir(home: Path, env=None) -> Path | None:
    km = home / "krew-model.json"
    if km.is_file():
        try:
            d = json.loads(km.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                for k in ("path", "local_path", "model"):
                    v = str(d.get(k) or "").strip()
                    if v and "://" not in v:
                        return Path(os.path.expanduser(v))
        except (OSError, ValueError):
            pass
    ud = _systemd_user_dir(env)
    for folder, fname, prefix in _crew_dropin_candidates(env):
        p = ud / folder / fname
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for ln in text.splitlines():
            s = ln.strip()
            if s.startswith("Environment="):
                val = s[len("Environment="):].strip().strip('"').strip("'")
                if val.startswith(prefix):
                    cand = val[len(prefix):].strip().strip('"').strip("'")
                    if cand and "://" not in cand:
                        return Path(os.path.expanduser(cand))
    return None


def _ops_model_dir(home: Path, env=None, *, http=None) -> Path | None:
    e = os.environ if env is None else env
    live_probe = str(e.get("CRISSA_PANEL_BRAIN_LIVE_PROBE", "1")).strip().lower() not in _FALSE
    if live_probe or http is not None:
        try:
            import crissa_panel_brain as pb  # noqa: PLC0415
            sv = pb.serving_now(home, http=http)
            if sv and sv.get("answering") and isinstance(sv.get("identity"), dict):
                p = str(sv["identity"].get("path") or "").strip()
                if p and "://" not in p:
                    return Path(os.path.expanduser(p))
        except Exception:  # noqa: BLE001
            pass
    roads_file = home / ROADS_FILE
    if roads_file.is_file():
        try:
            rd = json.loads(roads_file.read_text(encoding="utf-8"))
            if isinstance(rd, dict) and isinstance(rd.get("brains"), dict):
                boot = str(rd.get("boot") or "").strip()
                row = rd["brains"].get(boot) if boot else None
                if isinstance(row, dict):
                    cand = _model_path_from_argv(row.get("start"))
                    if cand and "://" not in cand:
                        return Path(os.path.expanduser(cand))
        except (OSError, ValueError):
            pass
    if live_probe:
        try:
            import crissa_panel_brain as pb  # noqa: PLC0415
            bp = pb.picker()
            if bp is not None:
                cur = bp.current("ops")
                cand = str((cur or {}).get("model") or "").strip()
                if cand and "://" not in cand:
                    return Path(os.path.expanduser(bp.resolve_model(cand) or cand))
        except Exception:  # noqa: BLE001
            pass
    return None


def discover_lane_model_dir(lane: str, home=None, env=None, *, http=None) -> Path | None:
    """Discover the active model folder for `lane` without probing live ports when disabled."""
    ln = norm_lane(lane)
    e = os.environ if env is None else env
    env_raw = e.get("CRISSA_KNOWLEDGE_MODEL_DIRS")
    if env_raw is not None and str(env_raw).strip():
        parsed = _parse_model_dir_env(env_raw)
        if ln in parsed:
            return parsed[ln]
    h = _home(home)
    if ln == "ops":
        return _ops_model_dir(h, e, http=http)
    return _crew_model_dir(h, e)


def _model_name_from_dir(model_dir: Path) -> str:
    if model_dir.parent.name == "snapshots" and model_dir.parent.parent.name:
        return model_dir.parent.parent.name.split("--", 2)[-1]
    return model_dir.name


def read_lane_readme(lane: str, home=None, env=None, *, http=None) -> dict:
    """Safely read ONLY <model_dir>/README.md for the active Ops or Crew model (read-only, <=128 KB).

    Verifies README.md resolves strictly inside model_dir (refuses symlink escape) and is a regular file.
    """
    ln = norm_lane(lane)
    model_dir = discover_lane_model_dir(ln, home, env, http=http)
    if model_dir is None:
        return {"ok": False, "lane": ln, "model": "", "text": "", "truncated": False,
                "error": "No active %s model directory found." % ln}
    if not model_dir.exists() or not model_dir.is_dir():
        return {"ok": False, "lane": ln, "model": _model_name_from_dir(model_dir), "text": "",
                "truncated": False, "error": "Model directory does not exist: %s" % model_dir.name}
    base = model_dir.resolve()
    model_name = _model_name_from_dir(model_dir)
    readme = model_dir / "README.md"
    if not readme.exists() and not readme.is_symlink():
        return {"ok": False, "lane": ln, "model": model_name, "text": "", "truncated": False,
                "error": "No README.md in the active %s model folder." % ln}
    try:
        resolved = readme.resolve(strict=True)
    except (OSError, RuntimeError):
        return {"ok": False, "lane": ln, "model": model_name, "text": "", "truncated": False,
                "error": "README.md is unreadable or a broken symlink."}
    try:
        resolved.relative_to(base)
    except ValueError:
        return {"ok": False, "lane": ln, "model": model_name, "text": "", "truncated": False,
                "error": "Refused: README.md symlink escapes the model directory."}
    try:
        st = os.stat(resolved)
    except OSError:
        return {"ok": False, "lane": ln, "model": model_name, "text": "", "truncated": False,
                "error": "Could not stat README.md."}
    if not stat.S_ISREG(st.st_mode):
        return {"ok": False, "lane": ln, "model": model_name, "text": "", "truncated": False,
                "error": "Refused: README.md is not a regular file."}
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(resolved), flags)
    except OSError as exc:
        return {"ok": False, "lane": ln, "model": model_name, "text": "", "truncated": False,
                "error": "Could not open README.md (%s)." % type(exc).__name__}
    try:
        with os.fdopen(fd, "rb") as f:
            raw = f.read(README_CAP_BYTES + 1)
    except OSError as exc:
        return {"ok": False, "lane": ln, "model": model_name, "text": "", "truncated": False,
                "error": "Could not read README.md (%s)." % type(exc).__name__}
    truncated = len(raw) > README_CAP_BYTES
    if truncated:
        raw = raw[:README_CAP_BYTES]
    text = raw.decode("utf-8", errors="replace")
    if truncated:
        text += "\n\n[truncated at 128 KB]"
    return {
        "ok": True,
        "lane": ln,
        "model": model_name,
        "filename": "README.md",
        "text": text,
        "truncated": truncated,
        "read_only": True,
    }


# ---- Dev Mode inspection & validated user-override edit --------------------------------------------------------------
def _safe_preview_file(path: Path, *, read_only: bool, kind: str, label: str, cap: int = 32768) -> dict:
    entry = {
        "kind": kind,
        "label": label,
        "path": str(path),
        "exists": path.is_file(),
        "read_only": read_only,
        "content": "",
        "truncated": False,
    }
    if path.is_file():
        try:
            raw = path.read_bytes()
            if len(raw) > cap:
                raw = raw[:cap]
                entry["truncated"] = True
            entry["content"] = raw.decode("utf-8", errors="replace")
        except OSError:
            entry["content"] = ""
    return entry


def inspect_lane_dev(lane: str, home=None, env=None) -> dict:
    """Inspect linked Ops/Crew units, read-only shipped scripts, and editable user-owned override files."""
    ln = norm_lane(lane)
    h = _home(home)
    ud = _systemd_user_dir(env)
    root = _root()
    if ln == "ops":
        unit = "ops.service"
        dropin_path = ud / "ops.service.d" / "60-brain.conf"
        user_dropin = ud / "ops.service.d" / "99-user-override.conf"
        start_script = root / "scripts" / "start-ops.sh"
    else:
        unit = _crew_unit_name()
        dropin_dir, dropin_name, _prefix = _crew_dropin_candidates(env)[0]
        dropin_path = ud / dropin_dir / dropin_name
        user_dropin = ud / dropin_dir / "99-user-override.conf"
        start_script = root / "scripts" / "start-crew.sh"

    read_only_files = [
        _safe_preview_file(start_script, read_only=True, kind="start_script", label="Start script (shipped, read-only)"),
        _safe_preview_file(dropin_path, read_only=True, kind="managed_dropin", label="Managed drop-in (read-only)"),
    ]
    editable_files = [
        _safe_preview_file(h / ROADS_FILE, read_only=False, kind="brain_roads", label="brain-roads.json (user-owned)"),
        _safe_preview_file(h / OVERRIDES_FILE, read_only=False, kind="brain_overrides",
                           label="brain-lane-overrides.json (user-owned)"),
        _safe_preview_file(user_dropin, read_only=False, kind="dropin",
                           label="99-user-override.conf (user systemd drop-in)"),
    ]
    user_script_path = h / USER_SCRIPTS_DIR / ("%s-override.sh" % ln)
    if user_script_path.is_file():
        editable_files.append(_safe_preview_file(
            user_script_path, read_only=False, kind="user_script",
            label="%s-override.sh (user script)" % ln,
        ))
    return {
        "ok": True,
        "lane": ln,
        "unit": unit,
        "user_dropin_dir": str(user_dropin.parent),
        "read_only_files": read_only_files,
        "editable_files": editable_files,
        "note": "Shipped kit files are read-only. Only user-owned override files may be edited.",
    }


def _validate_brain_roads_json(content: str) -> bytes:
    try:
        doc = json.loads(content)
    except ValueError as exc:
        raise ValueError("Invalid JSON for brain-roads.json: %s" % exc) from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("brains"), dict):
        raise ValueError('brain-roads.json must be a JSON object with a "brains" object.')
    for key, row in doc["brains"].items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("brain-roads.json contains an empty brain key.")
        if not isinstance(row, dict):
            raise ValueError("brain-roads.json entry %r must be an object." % key)
        for half in ("start", "stop"):
            v = row.get(half)
            if v is None:
                continue
            if isinstance(v, list):
                if not all(isinstance(x, str) and x for x in v):
                    raise ValueError("brain-roads.json %s.%s list entries must be non-empty strings." % (key, half))
            elif isinstance(v, str):
                _check_no_shell_meta(v, "%s.%s" % (key, half))
                try:
                    shlex.split(v)
                except ValueError as exc:
                    raise ValueError("Invalid %s.%s command: %s" % (key, half, exc)) from exc
            else:
                raise ValueError("brain-roads.json %s.%s must be a command list or string." % (key, half))
    return (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _validate_brain_overrides_json(content: str) -> bytes:
    try:
        doc = json.loads(content)
    except ValueError as exc:
        raise ValueError("Invalid JSON for brain-lane-overrides.json: %s" % exc) from exc
    if not isinstance(doc, dict):
        raise ValueError("brain-lane-overrides.json must be a JSON object.")
    lanes = doc.get("lanes")
    if not isinstance(lanes, dict):
        raise ValueError('brain-lane-overrides.json must contain a "lanes" object.')
    clean_lanes: dict[str, dict] = {}
    for ln, raw in lanes.items():
        norm_lane(ln)
        merged = dict(DEFAULT_FLAGS)
        merged.update(validate_flags(raw))
        clean_lanes[ln] = merged
    for ln in LANES:
        clean_lanes.setdefault(ln, dict(DEFAULT_FLAGS))
    out = {
        "version": SCHEMA_VERSION,
        "lanes": clean_lanes,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    return (json.dumps(out, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _validate_dropin(content: str) -> bytes:
    text = str(content or "")
    if "\x00" in text:
        raise ValueError("Drop-in content contains NUL bytes.")
    has_service = False
    for lineno, raw_ln in enumerate(text.splitlines(), 1):
        s = raw_ln.strip()
        if not s or s.startswith("#") or s.startswith(";"):
            continue
        if s == "[Service]":
            has_service = True
            continue
        if s.startswith("["):
            raise ValueError("Line %d: drop-in may only contain a [Service] section." % lineno)
        if s.startswith("Environment="):
            rest = s[len("Environment="):].strip()
            try:
                parts = shlex.split(rest) if rest else []
            except ValueError as exc:
                raise ValueError("Line %d: malformed Environment= quoting." % lineno) from exc
            if not parts:
                raise ValueError("Line %d: empty Environment= line in drop-in." % lineno)
            for part in parts:
                if "=" not in part:
                    raise ValueError("Line %d: Environment= entry must be KEY=VALUE." % lineno)
                ekey = part.split("=", 1)[0]
                if not _SYSTEMD_ENV_KEY.match(ekey):
                    raise ValueError("Line %d: invalid environment variable name in drop-in." % lineno)
            continue
        if s.startswith("UnsetEnvironment="):
            rest = s[len("UnsetEnvironment="):].strip()
            for ekey in rest.split():
                if not _SYSTEMD_ENV_KEY.match(ekey):
                    raise ValueError("Line %d: invalid UnsetEnvironment= variable name in drop-in." % lineno)
            continue
        raise ValueError("Line %d: disallowed systemd drop-in directive." % lineno)
    if not has_service:
        raise ValueError("Systemd drop-in must contain a [Service] section header.")
    return (text.rstrip("\n") + "\n").encode("utf-8")


def _validate_user_script(content: str) -> bytes:
    text = str(content or "")
    if "\x00" in text:
        raise ValueError("Script content contains NUL bytes.")
    fd, tmp_name = tempfile.mkstemp(prefix="brain-script-check-", suffix=".sh")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        res = subprocess.run(["bash", "-n", tmp_name], capture_output=True, text=True, timeout=5.0)
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "syntax error").strip().splitlines()[-1][:200]
            raise ValueError("Script failed bash -n syntax check: %s" % err)
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return (text.rstrip("\n") + "\n").encode("utf-8")


def _resolve_dev_target(lane: str, kind: str, home: Path, env=None) -> tuple[Path, Path]:
    """Return (target_path, allowed_root) for editable user-owned override targets only."""
    ln = norm_lane(lane)
    kd = str(kind or "").strip().lower()
    if kd == "brain_roads":
        return home / ROADS_FILE, home
    if kd == "brain_overrides":
        return home / OVERRIDES_FILE, home
    if kd == "dropin":
        ud = _systemd_user_dir(env)
        if ln == "ops":
            return ud / "ops.service.d" / "99-user-override.conf", ud
        dropin_dir, _fname, _prefix = _crew_dropin_candidates(env)[0]
        return ud / dropin_dir / "99-user-override.conf", ud
    if kd == "user_script":
        return home / USER_SCRIPTS_DIR / ("%s-override.sh" % ln), home
    raise ValueError(
        "Refused: override kind %r is not editable. Allowed: brain_roads, brain_overrides, dropin, user_script."
        % (kind,)
    )


def save_dev_override(lane: str, kind: str, content: str, home=None, env=None, *, target_path: str | None = None) -> dict:
    """Validate and atomically write a user-owned Dev Mode override file with a dated backup.

    Strictly refuses shipped kit files, path traversal, symlinks, invalid JSON, bad drop-ins, or bash -n failures.
    """
    ln = norm_lane(lane)
    if not isinstance(content, str):
        raise ValueError("Override content must be a string.")
    if target_path is not None:
        # Never permit arbitrary caller-supplied target paths (blocks kit edits & traversal).
        raise ValueError("Refused: explicit target paths are not permitted; specify kind only.")
    h = _home(home)
    tp, allowed_root = _resolve_dev_target(ln, kind, h, env)
    _ensure_no_symlink_target(tp, allowed_root)
    kd = str(kind or "").strip().lower()
    if kd == "brain_roads":
        data = _validate_brain_roads_json(content)
    elif kd == "brain_overrides":
        data = _validate_brain_overrides_json(content)
    elif kd == "dropin":
        data = _validate_dropin(content)
    elif kd == "user_script":
        data = _validate_user_script(content)
    else:
        raise ValueError("Unsupported override kind %r." % (kind,))
    snap = snapshot(h, tp)
    backup = _dated_backup(tp)
    mode = 0o700 if kd == "user_script" else 0o600
    _atomic_write_bytes(tp, data, mode=mode)
    return {
        "ok": True,
        "lane": ln,
        "kind": kd,
        "path": str(tp),
        "backup": backup,
        "sha256": hashlib.sha256(data).hexdigest(),
        "snapshot": snap,
    }


def crew_lane_summary(home=None, env=None) -> dict:
    """Compact summary of the Crew lane for the Brain card view()."""
    h = _home(home)
    md = _crew_model_dir(h, env)
    unit = _crew_unit_name()
    return {
        "lane": "crew",
        "unit": unit,
        "model": _model_name_from_dir(md) if md is not None else "",
        "model_dir": str(md) if md is not None else "",
        "flags": get_lane_flags("crew", h),
    }
