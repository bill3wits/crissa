"""Centralized switch config catalog, two-step proposals, atomic apply, backup & Undo (Build 32 §5).

Merges three sources into one safe view without exposing secrets or raw host paths:
  1. Shipped defaults and plain descriptions from config/crissa-wall-defaults.json.
  2. Per-tool privacy and safety metadata from modules/tools/*/tool.json.
  3. Live user overrides from <state home>/tuning.local.json (diffed against defaults).

Safety invariants:
  - Hard-refuses crissa_tuning.REFUSED keys (PATH, HOME, LD_*, PYTHON*, SSH_*, ...),
    any key matching password/secret/token/key/double_secure/visit_hold/security_hold,
    any key not present in config/crissa-wall-defaults.json, invalid types relative to
    the shipped default, and any value containing NUL, newlines, control characters,
    or exceeding 256 characters.
  - Concurrency guarded via fcntl.flock on <state home>/.switch-config.lock.
  - Proposals (<state home>/config-proposals.json, atomic 0o600, TTL 15 min) NEVER
    write tuning.local.json.
  - Apply rejects symlinks, snapshots prior tuning + drop-in bytes, writes a dated
    0o600 backup (tuning.local.json.bak-<ts>), writes atomically (tempfile + fsync +
    replace), writes a user systemd override drop-in (98-tuning-local.conf) before
    reloading ONLY the owning unit (never bounces Qwen4 / ops.service / brain containers),
    probes HTTP 200 on /health using crissa_ports (honoring CRISSA_PORT_OFFSET /
    CRISSA_PORT_*), and deterministically auto-reverts exact prior bytes + drop-in
    on failure. Panel edits report restart_required=True truthfully instead of a silent
    no-op reload.
  - Neutral pronouns only in any user-facing text.

Kill switches (both default "0"):
  - CRISSA_CONFIG_PANEL: gates GET/POST /v1/tuning and CP Easy/Dev config UI.
  - CRISSA_PROPOSE_CONFIG_TOOL: gates the propose_config_change bridge tool.
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import fcntl
import json
import math
import os
import re
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterator

import crissa_ports
import crissa_tuning

PANEL_SWITCH = "CRISSA_CONFIG_PANEL"
TOOL_SWITCH = "CRISSA_PROPOSE_CONFIG_TOOL"
PROPOSALS_FILE = "config-proposals.json"
TUNING_FILE = "tuning.local.json"
LOCK_FILE = ".switch-config.lock"
DROPIN_NAME = "98-tuning-local.conf"
BACKUP_PREFIX = "tuning.local.json.bak-"
PROPOSAL_TTL_S = 15 * 60
MAX_VALUE_LEN = 256
MAX_REASON_LEN = 240
MAX_BACKUPS = 20

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "modules" / "tools"

_FORBIDDEN_KEY_RE = re.compile(
    r"(PASSWORD|SECRET|TOKEN|KEY|DOUBLE_SECURE|VISIT_HOLD|SECURITY_HOLD)",
    re.IGNORECASE,
)
_PURE_INT_RE = re.compile(r"^-?[0-9]+$")
_PURE_FLOAT_RE = re.compile(r"^-?(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")

ALLOWED_ROLES = frozenset({"bridge", "panel", "player", "knowledge", "voice"})
ALLOWED_UNITS = frozenset({
    "crissa-bridge",
    "crissa-panel",
    "crissa-player",
    "crissa-knowledge",
    "crissa-voice",
    "crissa-bridge",
    "crissa-panel",
    "crissa-player",
    "crissa-knowledge",
    "crissa-voice",
    "crissa-tts",
    "crissa-tts",
})

_ROLE_PORT_NAME = {
    "bridge": "bridge",
    "panel": "panel",
    "player": "player",
    "knowledge": "knowledge",
    "voice": "tts",
}

_ROLE_UNIT_CANDIDATES = {
    "bridge": ("crissa-bridge.service", "crissa-bridge.service"),
    "panel": ("crissa-panel.service", "crissa-panel.service"),
    "player": ("crissa-player.service", "crissa-player.service"),
    "knowledge": ("crissa-knowledge.service", "crissa-knowledge.service"),
    "voice": ("crissa-tts.service", "crissa-tts.service", "crissa-voice.service", "crissa-voice.service"),
}

_HIGH_PRIV_EXACT = frozenset({
    "CRISSA_CAMERA_TOOL",
    "CRISSA_CAMERA_BURST",
    "CRISSA_CAMERA_GIMBAL",
    "CRISSA_PROPOSE_CONFIG_TOOL",
    "CRISSA_MODELS_REGISTRY",
    "CRISSA_PANEL_BRAIN_FLAGS",
    "CRISSA_CONFIG_PANEL",
    "CRISSA_PRIVACY_MODE",
    "CRISSA_OUTSIDE_READS",
    "CRISSA_LAPTOP_SECURITY_OFF",
    "CRISSA_MAIL_FENCE",
    "CRISSA_MAIL_ROUND",
    "CRISSA_EXPORT_NO_CAMERA",
})

_HIGH_PRIV_SUBSTRINGS = (
    "PRIVACY",
    "EGRESS",
    "SEARCH",
    "WEB_READ",
    "OUTSIDE_READ",
    "CAMERA_TOOL",
    "CAMERA_BURST",
    "CAMERA_GIMBAL",
)

EASY_MODE: tuple[tuple[str, str], ...] = (
    ("CRISSA_CAMERA_TOOL", "Room camera look"),
    ("EAR_BRIDGE_AFTER_END_BRAIN", "After-end To-Me auto-reopen"),
    ("EAR_BRIDGE_SENTENCE_YIELD", "Sentence yield"),
    ("HOUSE_POSE_FOLLOWS_GLOBE", "Pose follows globe"),
    ("EAR_BRIDGE_AGENT_THINKING", "Reasoning on spoken turns"),
)
_EASY_LABELS = dict(EASY_MODE)

_SAFE_BACKUP_RE = re.compile(r"^tuning\.local\.json\.bak-[0-9TZ_-]+$")


def _state_home(home: str | Path | None = None, env: dict | None = None) -> Path:
    if home is not None and str(home).strip():
        return Path(home).expanduser()
    e = os.environ if env is None else env
    got = str(e.get("CRISSA_HOME") or "").strip()
    if got:
        return Path(got).expanduser()
    try:
        import crissa_home  # noqa: PLC0415
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def _tuning_path(home: str | Path | None = None, env: dict | None = None) -> Path:
    if home is None and env is not None:
        got = str(env.get("CRISSA_TUNING_PATH") or "").strip()
        if got:
            return Path(got).expanduser()
    return _state_home(home, env) / TUNING_FILE


def _proposals_path(home: str | Path | None = None, env: dict | None = None) -> Path:
    return _state_home(home, env) / PROPOSALS_FILE


def _systemd_user_dir(env: dict | None = None, systemd_dir: Path | None = None) -> Path:
    if systemd_dir is not None:
        return Path(systemd_dir)
    e = os.environ if env is None else env
    xdg = str(e.get("XDG_CONFIG_HOME") or "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "systemd" / "user"


@contextlib.contextmanager
def _config_lock(home: str | Path | None = None, env: dict | None = None) -> Iterator[None]:
    """Serialize read-modify-write operations on tuning.local.json and config-proposals.json."""
    base = _state_home(home, env)
    base.mkdir(parents=True, exist_ok=True)
    lock_path = base / LOCK_FILE
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _is_forbidden_key(key: str) -> bool:
    return bool(crissa_tuning.REFUSED.fullmatch(key) or _FORBIDDEN_KEY_RE.search(key))


def owning_role(key: str) -> str:
    """Map a switch key to its single logical owning role (never Qwen4 or ops.service)."""
    k = str(key or "").strip().upper()
    if k.startswith(("CRISSA_KNOWLEDGE_",)):
        return "knowledge"
    if k.startswith(("HOUSE_SPEAK_", "HOUSE_POCKET_")):
        return "voice"
    if k.startswith((
        "CRISSA_PANEL_",
        "CRISSA_CONFIG_",
        "CRISSA_MODELS_REGISTRY",
        "CRISSA_PRIVACY_MODE",
    )):
        return "panel"
    if k.startswith((
        "HOUSE_POSE_",
        "HOUSE_WALL_",
        "HOUSE_FLASHHEAD_",
        "HOUSE_STALL_",
        "HOUSE_MOUTH_",
        "HOUSE_TOOL_",
        "HOUSE_RELIEF_",
        "CRISSA_WALL_",
        "CRISSA_FLASHHEAD_",
        "CRISSA_KNEES_",
    )):
        return "player"
    return "bridge"


def owning_unit(key: str) -> str:
    """Map a switch key to its canonical owning unit name (never Qwen4 or ops.service)."""
    return f"crissa-{owning_role(key)}"


def _unit_to_role(unit: str) -> str | None:
    u = str(unit or "").strip().lower()
    if u.endswith(".service"):
        u = u[:-8]
    if u in ALLOWED_ROLES:
        return u
    for pfx in ("crissa-", "crissa-"):
        if u.startswith(pfx):
            tail = u[len(pfx):]
            if tail == "tts":
                return "voice"
            if tail in ALLOWED_ROLES:
                return tail
    return None


def _load_defaults_raw(env: dict | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Read raw (env_map, why_map) from config/crissa-wall-defaults.json."""
    e = os.environ if env is None else env
    p = crissa_tuning.defaults_path(e)
    if not p.is_file():
        return {}, {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    raw_env = data.get("env") if isinstance(data, dict) else None
    raw_why = data.get("why") if isinstance(data, dict) else None
    env_map: dict[str, str] = {}
    if isinstance(raw_env, dict):
        for k, v in raw_env.items():
            if not isinstance(k, str) or not crissa_tuning.NAME.fullmatch(k):
                continue
            if isinstance(v, bool):
                env_map[k] = "1" if v else "0"
            elif isinstance(v, (str, int, float)):
                env_map[k] = str(v)
    why_map: dict[str, str] = {}
    if isinstance(raw_why, dict):
        for k, v in raw_why.items():
            if isinstance(k, str) and isinstance(v, str):
                why_map[k] = v
    return env_map, why_map


def _load_tool_metadata(tools_dir: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """Scan modules/tools/*/tool.json and group metadata by switch.env."""
    base = TOOLS_DIR if tools_dir is None else tools_dir
    out: dict[str, list[dict[str, Any]]] = {}
    if not base.is_dir():
        return out
    for manifest in sorted(base.glob("*/tool.json")):
        if manifest.is_symlink():
            continue
        try:
            doc = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        sw = doc.get("switch")
        env_key = str((sw or {}).get("env") or "").strip() if isinstance(sw, dict) else ""
        if not env_key:
            continue
        perms = doc.get("permissions") if isinstance(doc.get("permissions"), dict) else {}
        out.setdefault(env_key, []).append({
            "id": str(doc.get("id") or manifest.parent.name),
            "title": str(doc.get("title") or ""),
            "senses_room": bool(perms.get("senses_room")),
            "calls_out": bool(perms.get("calls_out")),
            "writes_local": bool(perms.get("writes_local")),
            "office": str(perms.get("office") or "allowed"),
            "export_face": str(perms.get("export_face") or "none"),
        })
    return out


def _privacy_scope(key: str, tool_rows: list[dict[str, Any]]) -> dict[str, Any]:
    senses_room = any(r.get("senses_room") for r in tool_rows)
    calls_out = any(r.get("calls_out") for r in tool_rows)
    writes_local = any(r.get("writes_local") for r in tool_rows)
    office = "allowed"
    if any(r.get("office") == "paused_with_document" for r in tool_rows):
        office = "paused_with_document"
    elif any(r.get("office") == "needs_yes" for r in tool_rows):
        office = "needs_yes"
    export_face = "none"
    for r in tool_rows:
        ef = str(r.get("export_face") or "none")
        if ef == "fresh":
            export_face = "fresh"
            break
        if ef == "with_document":
            export_face = "with_document"
    high_priv = (
        key in _HIGH_PRIV_EXACT
        or senses_room
        or calls_out
        or any(tok in key for tok in _HIGH_PRIV_SUBSTRINGS)
    )
    return {
        "senses_room": senses_room,
        "calls_out": calls_out,
        "writes_local": writes_local,
        "office": office,
        "export_face": export_face,
        "high_privilege": high_priv,
    }


def _read_tuning_doc(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Read (env_dict, why_dict) from tuning.local.json safely; refuses symlinks."""
    if path.is_symlink():
        raise ValueError("Refused: tuning.local.json is a symlink.")
    if not path.exists():
        return {}, {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Could not read tuning.local.json: {exc}") from exc
    if not isinstance(data, dict):
        return {}, {}
    raw_env = data.get("env") if isinstance(data.get("env"), dict) else {}
    raw_why = data.get("why") if isinstance(data.get("why"), dict) else {}
    env_out: dict[str, str] = {}
    for k, v in raw_env.items():
        if not isinstance(k, str) or not crissa_tuning.NAME.fullmatch(k):
            continue
        if isinstance(v, bool):
            env_out[k] = "1" if v else "0"
        elif isinstance(v, (str, int, float)):
            env_out[k] = str(v)
    why_out: dict[str, str] = {}
    for k, v in raw_why.items():
        if isinstance(k, str) and isinstance(v, str):
            why_out[k] = v
    return env_out, why_out


def validate_switch_edit(key: Any, value: Any, env: dict | None = None) -> tuple[str, str]:
    """Validate a switch edit against shipped defaults, type expectations, and forbidden-key guards."""
    if not isinstance(key, str):
        raise ValueError("Switch key must be a string.")
    k = key.strip()
    if not k or not crissa_tuning.NAME.fullmatch(k):
        raise ValueError(f"Invalid switch key: {k!r}.")
    if crissa_tuning.REFUSED.fullmatch(k):
        raise ValueError(f"Refused: {k} is part of the machine environment and cannot be edited.")
    if _FORBIDDEN_KEY_RE.search(k):
        raise ValueError(f"Refused: {k} is a protected security or credential key.")
    defaults, _why = _load_defaults_raw(env)
    if k not in defaults:
        raise ValueError(f"Refused: {k} is not a known switch in shipped defaults.")
    default_val = defaults[k]

    if isinstance(value, bool):
        if default_val not in ("0", "1"):
            raise ValueError(f"Switch {k} expects a value matching default {default_val!r}, not a boolean.")
        val = "1" if value else "0"
    elif isinstance(value, int):
        val = str(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Switch value must be a finite number.")
        val = str(value)
    elif isinstance(value, str):
        val = value
    else:
        raise ValueError("Switch value must be a string, number, or boolean.")

    if len(val) > MAX_VALUE_LEN:
        raise ValueError(f"Switch value exceeds maximum length of {MAX_VALUE_LEN} characters.")
    for ch in val:
        code = ord(ch)
        if code < 32 or code == 127:
            raise ValueError("Switch value must not contain NUL, newlines, or control characters.")

    # Type/format validation against the shipped default.
    if default_val in ("0", "1"):
        if val not in ("0", "1"):
            raise ValueError(f"Switch {k} is a boolean toggle and only accepts '0' or '1'.")
    elif _PURE_INT_RE.fullmatch(default_val):
        if not _PURE_INT_RE.fullmatch(val):
            raise ValueError(f"Switch {k} expects an integer value.")
    elif _PURE_FLOAT_RE.fullmatch(default_val):
        try:
            fnum = float(val)
        except ValueError as exc:
            raise ValueError(f"Switch {k} expects a finite numeric value.") from exc
        if not math.isfinite(fnum):
            raise ValueError(f"Switch {k} expects a finite numeric value.")
    return k, val


def _sanitize_reason(reason: Any) -> str:
    txt = str(reason or "")
    cleaned = "".join(ch if 32 <= ord(ch) != 127 else " " for ch in txt)
    return " ".join(cleaned.split())[:MAX_REASON_LEN]


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    if target.is_symlink():
        raise ValueError(f"Refused: {target.name} is a symlink.")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.tmp-")
    try:
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _atomic_write_json(target: Path, obj: Any) -> None:
    raw = (json.dumps(obj, indent=1, sort_keys=False) + "\n").encode("utf-8")
    _atomic_write_bytes(target, raw)


def _list_backups(home: str | Path | None = None, env: dict | None = None) -> list[Path]:
    base = _state_home(home, env)
    if not base.is_dir():
        return []
    baks = [
        p for p in base.iterdir()
        if not p.is_symlink() and p.is_file() and _SAFE_BACKUP_RE.fullmatch(p.name)
    ]
    return sorted(baks, key=lambda p: p.name, reverse=True)


def _prune_backups(home: str | Path | None = None, env: dict | None = None) -> None:
    for old in _list_backups(home, env)[MAX_BACKUPS:]:
        try:
            old.unlink()
        except OSError:
            pass


def _read_proposals_raw(path: Path) -> list[dict[str, Any]]:
    if path.is_symlink() or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("proposals") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    return [r for r in rows if isinstance(r, dict)]


def _list_proposals_unlocked(
    home: str | Path | None = None,
    *,
    env: dict | None = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    ts = float(time.time() if now is None else now)
    p = _proposals_path(home, env)
    rows = _read_proposals_raw(p)
    if not rows:
        return []
    kept: list[dict[str, Any]] = []
    dirty = False
    for r in rows:
        status = str(r.get("status") or "")
        exp = float(r.get("expires_at") or 0.0)
        if status == "pending" and exp <= ts:
            dirty = True
            continue
        if status in ("pending", "applied", "rejected"):
            kept.append(r)
        else:
            dirty = True
    if dirty:
        try:
            _atomic_write_json(p, {"proposals": kept})
        except (OSError, ValueError):
            pass
    pending = [r for r in kept if r.get("status") == "pending"]
    pending.sort(key=lambda r: float(r.get("created_at") or 0.0), reverse=True)
    return pending


def list_proposals(
    home: str | Path | None = None,
    *,
    env: dict | None = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Return active pending proposals and prune expired ones."""
    with _config_lock(home, env):
        return _list_proposals_unlocked(home, env=env, now=now)


def _item_for_key(
    key: str,
    defaults: dict[str, str],
    why: dict[str, str],
    overrides: dict[str, str],
    tools_meta: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    default_val = defaults[key]
    overridden = key in overrides
    live_val = overrides[key] if overridden else default_val
    tool_rows = tools_meta.get(key) or []
    scope = _privacy_scope(key, tool_rows)
    kind = "bool" if default_val in ("0", "1") else "text"
    return {
        "key": key,
        "default_value": default_val,
        "value": live_val,
        "overridden": overridden,
        "description": why.get(key, ""),
        "owning_unit": owning_unit(key),
        "owning_role": owning_role(key),
        "high_privilege": scope["high_privilege"],
        "privacy_scope": scope,
        "tools": [r["id"] for r in tool_rows],
        "kind": kind,
        "easy_label": _EASY_LABELS.get(key, ""),
    }


def _catalog_unlocked(
    home: str | Path | None = None,
    env: dict | None = None,
    *,
    tools_dir: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    defaults, why = _load_defaults_raw(env)
    tools_meta = _load_tool_metadata(tools_dir)
    tpath = _tuning_path(home, env)
    try:
        overrides_raw, _owhy = _read_tuning_doc(tpath)
    except ValueError:
        overrides_raw = {}
    safe_overrides = {
        k: v for k, v in overrides_raw.items()
        if k in defaults and not _is_forbidden_key(k)
    }

    items: list[dict[str, Any]] = []
    by_key: dict[str, dict[str, Any]] = {}
    for k in sorted(defaults):
        if _is_forbidden_key(k):
            continue
        item = _item_for_key(k, defaults, why, safe_overrides, tools_meta)
        items.append(item)
        by_key[k] = item

    easy: list[dict[str, Any]] = []
    for k, label in EASY_MODE:
        if k in by_key:
            row = dict(by_key[k])
            row["label"] = label
            easy.append(row)

    proposals = _list_proposals_unlocked(home, env=env, now=now)
    return {
        "ok": True,
        "easy": easy,
        "items": items,
        "proposals": proposals,
        "can_undo": bool(_list_backups(home, env)),
        "override_count": len(safe_overrides),
    }


def catalog(
    home: str | Path | None = None,
    env: dict | None = None,
    *,
    tools_dir: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Build the merged centralized switch catalog (never echoes secrets or raw host paths)."""
    with _config_lock(home, env):
        return _catalog_unlocked(home, env, tools_dir=tools_dir, now=now)


def create_proposal(
    key: str,
    new_value: Any,
    *,
    reason: str = "",
    home: str | Path | None = None,
    env: dict | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Create a pending 15-minute config proposal without touching tuning.local.json."""
    k, val = validate_switch_edit(key, new_value, env=env)
    with _config_lock(home, env):
        cat = _catalog_unlocked(home, env, now=now)
        entry = next((it for it in cat["items"] if it["key"] == k), None)
        if entry is None:
            raise ValueError(f"Refused: {k} is not editable.")
        ts = float(time.time() if now is None else now)
        pid = secrets.token_hex(8)
        rec = {
            "proposal_id": pid,
            "status": "pending",
            "key": k,
            "old_value": entry["value"],
            "new_value": val,
            "default_value": entry["default_value"],
            "description": entry["description"],
            "privacy_scope": entry["privacy_scope"],
            "high_privilege": entry["high_privilege"],
            "owning_unit": entry["owning_unit"],
            "owning_role": entry["owning_role"],
            "reason": _sanitize_reason(reason),
            "created_at": ts,
            "expires_at": ts + PROPOSAL_TTL_S,
        }
        p = _proposals_path(home, env)
        rows = _read_proposals_raw(p)
        kept = [
            r for r in rows
            if not (r.get("status") == "pending" and float(r.get("expires_at") or 0.0) <= ts)
        ]
        kept.append(rec)
        _atomic_write_json(p, {"proposals": kept})
        return {"ok": True, "proposal": rec}


def reject_proposal(
    proposal_id: str,
    home: str | Path | None = None,
    *,
    env: dict | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Dismiss a pending proposal cleanly without touching tuning.local.json."""
    pid = str(proposal_id or "").strip()
    if not pid:
        return {"ok": False, "error": "Missing proposal_id."}
    ts = float(time.time() if now is None else now)
    with _config_lock(home, env):
        p = _proposals_path(home, env)
        rows = _read_proposals_raw(p)
        found = False
        for r in rows:
            if r.get("proposal_id") == pid and r.get("status") == "pending":
                if float(r.get("expires_at") or 0.0) <= ts:
                    return {"ok": False, "error": "Proposal has expired."}
                r["status"] = "rejected"
                r["rejected_at"] = ts
                found = True
                break
        if not found:
            return {"ok": False, "error": "Proposal not found or no longer pending."}
        _atomic_write_json(p, {"proposals": rows})
        return {"ok": True, "proposal_id": pid, "status": "rejected"}


def _resolve_systemd_unit(
    role: str,
    *,
    systemd_dir: Path | None = None,
    run_fn: Callable[..., Any] | None = None,
) -> str | None:
    """Resolve the active unit name across shipped kit (crissa-*) and house (crissa-*) topologies."""
    candidates = _ROLE_UNIT_CANDIDATES.get(role) or ()
    sdir = _systemd_user_dir(systemd_dir=systemd_dir)
    for cand in candidates:
        if (sdir / cand).exists() or (sdir / f"{cand}.d").is_dir():
            return cand
    runner = subprocess.run if run_fn is None else run_fn
    for cand in candidates:
        try:
            proc = runner(
                ["systemctl", "--user", "show", "-p", "LoadState", "--value", cand],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            state = str(getattr(proc, "stdout", "") or "").strip()
            if getattr(proc, "returncode", 1) == 0 and state and state != "not-found":
                return cand
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def _render_dropin(role: str, env_map: dict[str, str], defaults: dict[str, str]) -> bytes | None:
    """Render systemd Environment= drop-in lines for safe keys belonging to `role`."""
    lines: list[str] = []
    for k in sorted(env_map):
        if k not in defaults or _is_forbidden_key(k):
            continue
        if owning_role(k) != role:
            continue
        val = str(env_map[k])
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in val):
            continue
        escaped = val.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'Environment="{k}={escaped}"')
    if not lines:
        return None
    body = "# Managed by crissa_switch_config (Build 32 §5)\n[Service]\n" + "\n".join(lines) + "\n"
    return body.encode("utf-8")


def _dropin_path(unit_file: str, *, env: dict | None = None, systemd_dir: Path | None = None) -> Path:
    return _systemd_user_dir(env, systemd_dir) / f"{unit_file}.d" / DROPIN_NAME


def _snapshot_dropin(path: Path) -> bytes | None:
    if path.is_symlink():
        raise ValueError(f"Refused: {path.name} is a symlink.")
    return path.read_bytes() if path.exists() else None


def _restore_dropin(path: Path, prior: bytes | None) -> None:
    if prior is None:
        if path.exists() and not path.is_symlink():
            path.unlink()
    else:
        _atomic_write_bytes(path, prior)


def _default_reload(
    unit: str,
    *,
    env: dict | None = None,
    env_map: dict[str, str] | None = None,
    systemd_dir: Path | None = None,
    run_fn: Callable[..., Any] | None = None,
) -> bool:
    """Write/update the role's user systemd drop-in and try-restart ONLY that unit (never Qwen4/ops)."""
    role = _unit_to_role(unit)
    if role is None or role not in ALLOWED_ROLES:
        return False
    if role == "panel":
        return False  # callers must use restart_required=True for panel itself
    resolved = _resolve_systemd_unit(role, systemd_dir=systemd_dir, run_fn=run_fn)
    if not resolved:
        return False
    runner = subprocess.run if run_fn is None else run_fn
    dpath: Path | None = None
    prior_dropin: bytes | None = None
    if env_map is not None:
        defaults, _why = _load_defaults_raw(env)
        rendered = _render_dropin(role, env_map, defaults)
        dpath = _dropin_path(resolved, env=env, systemd_dir=systemd_dir)
        prior_dropin = _snapshot_dropin(dpath)
        try:
            if rendered is None:
                if dpath.exists() and not dpath.is_symlink():
                    dpath.unlink()
            else:
                _atomic_write_bytes(dpath, rendered)
        except (OSError, ValueError):
            return False
    try:
        dr = runner(
            ["systemctl", "--user", "daemon-reload"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if getattr(dr, "returncode", 1) != 0:
            if dpath is not None:
                _restore_dropin(dpath, prior_dropin)
            return False
        proc = runner(
            ["systemctl", "--user", "try-restart", resolved],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if getattr(proc, "returncode", 1) == 0:
            return True
        if dpath is not None:
            _restore_dropin(dpath, prior_dropin)
            runner(
                ["systemctl", "--user", "daemon-reload"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        return False
    except (OSError, subprocess.SubprocessError):
        if dpath is not None:
            _restore_dropin(dpath, prior_dropin)
        return False


def _default_probe(unit: str, *, env: dict | None = None) -> bool:
    """Require strict HTTP 200 on /health at the crissa_ports loopback address (no 4xx / TCP fallback)."""
    role = _unit_to_role(unit)
    if role is None or role not in ALLOWED_ROLES:
        return False
    port_key = _ROLE_PORT_NAME.get(role)
    if not port_key:
        return False
    port = crissa_ports.port(port_key, env)
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/health", method="GET")
        with urllib.request.urlopen(req, timeout=2.0) as resp:  # noqa: S310 - loopback only
            return int(getattr(resp, "status", 0)) == 200
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        return False


def _timestamp_tag() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _write_backup(tpath: Path, prior_bytes: bytes | None) -> Path:
    bak = tpath.parent / f"{BACKUP_PREFIX}{_timestamp_tag()}"
    payload = prior_bytes if prior_bytes is not None else b'{\n "env": {},\n "why": {}\n}\n'
    _atomic_write_bytes(bak, payload)
    _prune_backups(tpath.parent)
    return bak


def _reload_and_probe(
    unit: str,
    reload_fn: Callable[[str], bool] | None,
    probe_fn: Callable[[str], bool] | None,
    *,
    env: dict | None = None,
    env_map: dict[str, str] | None = None,
) -> tuple[bool, str]:
    role = _unit_to_role(unit)
    if role is None or role not in ALLOWED_ROLES:
        return False, f"Refused reload of non-allowlisted unit: {unit}"
    try:
        if reload_fn is None:
            rok = bool(_default_reload(unit, env=env, env_map=env_map))
        else:
            rok = bool(reload_fn(unit))
    except Exception as exc:  # noqa: BLE001
        return False, f"Reload failed for {unit}: {type(exc).__name__}"
    if not rok:
        return False, f"Reload returned failure for {unit}."
    try:
        if probe_fn is None:
            pok = bool(_default_probe(unit, env=env))
        else:
            pok = bool(probe_fn(unit))
    except Exception as exc:  # noqa: BLE001
        return False, f"Health probe failed for {unit}: {type(exc).__name__}"
    if not pok:
        return False, f"Health probe failed for {unit}."
    return True, ""


def _restore_bytes(tpath: Path, prior_bytes: bytes | None) -> None:
    if prior_bytes is None:
        if tpath.exists() and not tpath.is_symlink():
            tpath.unlink()
    else:
        _atomic_write_bytes(tpath, prior_bytes)


def _apply_tuning_doc(
    tpath: Path,
    new_doc: dict[str, Any],
    unit: str,
    *,
    env: dict | None = None,
    prior_env: dict[str, str] | None = None,
    reload_fn: Callable[[str], bool] | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    if tpath.is_symlink():
        raise ValueError("Refused: tuning.local.json is a symlink.")
    prior_bytes = tpath.read_bytes() if tpath.exists() else None
    bak = _write_backup(tpath, prior_bytes)
    _atomic_write_json(tpath, new_doc)

    # Panel cannot synchronously restart itself mid-HTTP-response when using default reload.
    if _unit_to_role(unit) == "panel" and reload_fn is None:
        return {
            "ok": True,
            "reverted": False,
            "restart_required": True,
            "backup": bak.name,
            "owning_unit": unit,
        }

    new_env = new_doc.get("env") if isinstance(new_doc.get("env"), dict) else {}
    ok, err = _reload_and_probe(unit, reload_fn, probe_fn, env=env, env_map=new_env)
    if ok:
        return {
            "ok": True,
            "reverted": False,
            "restart_required": False,
            "backup": bak.name,
            "owning_unit": unit,
        }
    _restore_bytes(tpath, prior_bytes)
    rec_ok, _rec_err = _reload_and_probe(unit, reload_fn, probe_fn, env=env, env_map=prior_env or {})
    return {
        "ok": False,
        "reverted": True,
        "revert_recovered": rec_ok,
        "backup": bak.name,
        "owning_unit": unit,
        "error": f"{err} Prior settings restored.",
    }


def _apply_change_unlocked(
    key: str,
    new_value: Any,
    *,
    home: str | Path | None = None,
    env: dict | None = None,
    reason: str = "",
    reload_fn: Callable[[str], bool] | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    k, val = validate_switch_edit(key, new_value, env=env)
    defaults, _why = _load_defaults_raw(env)
    tpath = _tuning_path(home, env)
    cur_env, cur_why = _read_tuning_doc(tpath)
    old_val = cur_env.get(k, defaults[k])
    new_env = dict(cur_env)
    new_why = dict(cur_why)
    new_env[k] = val
    clean_reason = _sanitize_reason(reason)
    if clean_reason:
        new_why[k] = clean_reason
    unit = owning_unit(k)
    res = _apply_tuning_doc(
        tpath,
        {"env": new_env, "why": new_why},
        unit,
        env=env,
        prior_env=cur_env,
        reload_fn=reload_fn,
        probe_fn=probe_fn,
    )
    res.update({
        "key": k,
        "old_value": old_val,
        "new_value": val,
        "can_undo": bool(_list_backups(home, env)),
    })
    if res["ok"]:
        if res.get("restart_required"):
            res["note"] = f"Saved {k}; restart Control Panel to take effect (Brain stays running)."
        else:
            res["note"] = f"Updated {k}; reloaded {unit} (Brain stays running)."
    return res


def apply_change(
    key: str,
    new_value: Any,
    *,
    home: str | Path | None = None,
    env: dict | None = None,
    reason: str = "",
    reload_fn: Callable[[str], bool] | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Validate and atomically apply a switch change with dated backup and auto-revert."""
    with _config_lock(home, env):
        return _apply_change_unlocked(
            key,
            new_value,
            home=home,
            env=env,
            reason=reason,
            reload_fn=reload_fn,
            probe_fn=probe_fn,
        )


def reset_key(
    key: str,
    *,
    home: str | Path | None = None,
    env: dict | None = None,
    reload_fn: Callable[[str], bool] | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Remove a switch override from tuning.local.json (reverts to shipped default)."""
    defaults, _why = _load_defaults_raw(env)
    if not isinstance(key, str) or key.strip() not in defaults:
        raise ValueError(f"Refused: {key!r} is not a known switch in shipped defaults.")
    k, default_val = validate_switch_edit(key.strip(), defaults[key.strip()], env=env)
    with _config_lock(home, env):
        tpath = _tuning_path(home, env)
        cur_env, cur_why = _read_tuning_doc(tpath)
        old_val = cur_env.get(k, default_val)
        new_env = dict(cur_env)
        new_why = dict(cur_why)
        new_env.pop(k, None)
        new_why.pop(k, None)
        unit = owning_unit(k)
        res = _apply_tuning_doc(
            tpath,
            {"env": new_env, "why": new_why},
            unit,
            env=env,
            prior_env=cur_env,
            reload_fn=reload_fn,
            probe_fn=probe_fn,
        )
        res.update({
            "key": k,
            "old_value": old_val,
            "new_value": default_val,
            "can_undo": bool(_list_backups(home, env)),
        })
        if res["ok"]:
            if res.get("restart_required"):
                res["note"] = f"Saved reset for {k}; restart Control Panel to take effect (Brain stays running)."
            else:
                res["note"] = f"Reset {k} to shipped default ({default_val}); reloaded {unit} (Brain stays running)."
        return res


def apply_proposal(
    proposal_id: str,
    *,
    approved_by: str = "panel",
    home: str | Path | None = None,
    env: dict | None = None,
    now: float | None = None,
    reload_fn: Callable[[str], bool] | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Approve and apply a pending, non-expired proposal atomically."""
    pid = str(proposal_id or "").strip()
    if not pid:
        return {"ok": False, "error": "Missing proposal_id."}
    ts = float(time.time() if now is None else now)
    with _config_lock(home, env):
        p = _proposals_path(home, env)
        rows = _read_proposals_raw(p)
        target_row = next((r for r in rows if r.get("proposal_id") == pid), None)
        if target_row is None:
            return {"ok": False, "error": "Proposal not found."}
        if target_row.get("status") != "pending":
            return {"ok": False, "error": f"Proposal is already {target_row.get('status')}."}
        if float(target_row.get("expires_at") or 0.0) <= ts:
            return {"ok": False, "error": "Proposal has expired."}

        res = _apply_change_unlocked(
            str(target_row.get("key") or ""),
            target_row.get("new_value"),
            home=home,
            env=env,
            reason=str(target_row.get("reason") or ""),
            reload_fn=reload_fn,
            probe_fn=probe_fn,
        )
        res["proposal_id"] = pid
        if res.get("ok"):
            target_row["status"] = "applied"
            target_row["approved_by"] = _sanitize_reason(approved_by) or "panel"
            target_row["applied_at"] = ts
            _atomic_write_json(p, {"proposals": rows})
        return res


def undo_last(
    *,
    home: str | Path | None = None,
    env: dict | None = None,
    reload_fn: Callable[[str], bool] | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Restore the most recent dated tuning.local.json backup atomically and reload owning units."""
    with _config_lock(home, env):
        baks = _list_backups(home, env)
        if not baks:
            return {"ok": False, "error": "No backup available to undo.", "can_undo": False}
        bak = baks[0]
        tpath = _tuning_path(home, env)
        if tpath.is_symlink():
            raise ValueError("Refused: tuning.local.json is a symlink.")
        try:
            bak_bytes = bak.read_bytes()
            bak_env, _bak_why = _read_tuning_doc(bak)
        except (OSError, ValueError) as exc:
            return {
                "ok": False,
                "error": f"Backup {bak.name} is corrupt or unreadable: {exc}",
                "can_undo": len(baks) > 1,
            }
        cur_bytes = tpath.read_bytes() if tpath.exists() else None
        cur_env, _cur_why = _read_tuning_doc(tpath)
        changed_keys = {
            k for k in set(cur_env) | set(bak_env)
            if cur_env.get(k) != bak_env.get(k)
        }
        units = sorted({owning_unit(k) for k in changed_keys if _unit_to_role(owning_unit(k)) in ALLOWED_ROLES})
        if not units:
            units = ["crissa-bridge"]

        _atomic_write_bytes(tpath, bak_bytes)
        restart_required = False
        reloaded_units: list[str] = []
        for unit in units:
            if _unit_to_role(unit) == "panel" and reload_fn is None:
                restart_required = True
                continue
            ok, err = _reload_and_probe(unit, reload_fn, probe_fn, env=env, env_map=bak_env)
            if not ok:
                _restore_bytes(tpath, cur_bytes)
                rec_ok = all(
                    _reload_and_probe(u, reload_fn, probe_fn, env=env, env_map=cur_env)[0]
                    for u in reloaded_units + [unit]
                )
                return {
                    "ok": False,
                    "reverted": True,
                    "revert_recovered": rec_ok,
                    "restored_from": bak.name,
                    "units": units,
                    "error": f"{err} Undo reverted to prior state.",
                    "can_undo": bool(_list_backups(home, env)),
                }
            reloaded_units.append(unit)

        try:
            bak.unlink()
        except OSError:
            pass
        if restart_required:
            note = f"Restored previous settings from {bak.name}; restart Control Panel to take effect (Brain stays running)."
        else:
            note = f"Restored previous settings from {bak.name}; reloaded {', '.join(units)} (Brain stays running)."
        return {
            "ok": True,
            "reverted": False,
            "restart_required": restart_required,
            "restored_from": bak.name,
            "units": units,
            "can_undo": bool(_list_backups(home, env)),
            "note": note,
        }
