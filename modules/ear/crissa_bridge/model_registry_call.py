"""Dynamic model registry bridge tool (`model_registry`, Build 32 §3).

Master kill switch: CRISSA_MODELS_REGISTRY (default "0").
When off: tool is NOT offered in display_call.tools() and handles() returns False.

Safety invariants:
  - Dedicated per-thread asker state (`note_asker(level, user_voice)`).
  - Fail-closed on `job_trust.on()` (background jobs are never the live User).
  - Fail-closed on Office mode check exceptions.
  - Mutating actions (add, qualify, promote, retire, delete) require strict `confirm is True`.
    Without `confirm is True`, returns a clear plain-English proposal showing exact action,
    licence status, and exact GB to download or free — writing NOTHING.
  - Hard-rejects forbidden keys (raw shell, scripts, passwords, Double Secure).
  - Applies mutations only via loopback POST /v1/brain/registry (injectable hooks for offline tests).
  - Zero "her" / "she" in any text returned to the user.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from .home import PACK_ROOT
from .local_docs import USER_LEVELS
from .settings import url as _port_url

SWITCH_ENV = "CRISSA_MODELS_REGISTRY"
NAME = "model_registry"
NAMES = (NAME,)
ACTIONS = ("list", "inspect", "add", "qualify", "promote", "retire", "delete")
MUTATING_ACTIONS = frozenset({"add", "qualify", "promote", "retire", "delete"})
ALLOWED_KEYS = frozenset({
    "action", "id", "repo", "revision", "local_path", "engine", "engine_image_digest",
    "flags", "licence", "use_restriction", "use_restriction_accepted", "need_gb",
    "size_bytes", "replace_id", "confirm", "confirm_id",
})
FORBIDDEN_KEYS = frozenset({
    "shell", "script", "cmd", "command", "argv", "exec", "content",
    "password", "passphrase", "secret", "double_secure", "secure_hold", "hold", "visit_lamp",
})

_LOCAL = threading.local()

# Injectable hooks for offline unit tests (None = real loopback / local module).
POST_FN: Callable[[dict], dict] | None = None
READ_FN: Callable[[], dict] | None = None
INSPECT_FN: Callable[[dict], dict] | None = None
OFFICE_CHECK_FN: Callable[[], bool] | None = None

TOOL_DESCRIPTION = (
    "Inspect, list, add, qualify, promote, retire, or delete local brain models in the dynamic model registry. "
    "Supports action=list, inspect (zero download, checks disk floor and licence), add, qualify (containerized "
    "test-first loop with max 3 structured flag retries and automatic rollback), promote (verified entries only), "
    "retire (keeps weights), and delete (explicit GB preview and confirmation). "
    "All mutating actions require confirm=true after explicit User approval; omitting confirm returns a proposal only. "
    "Never accepts raw shell commands, scripts, passwords, or Double Secure actions."
)

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": TOOL_DESCRIPTION,
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "required": ["action"],
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS)},
                "id": {"type": "string", "description": "Safe model slug id."},
                "repo": {"type": "string", "description": "Hub repository org/name."},
                "revision": {"type": "string", "description": "Pinned commit SHA or ref (never main/master/latest)."},
                "local_path": {"type": "string", "description": "Model folder strictly inside the allowed models root."},
                "engine": {"type": "string", "enum": ["sglang", "vllm"]},
                "engine_image_digest": {"type": "string", "description": "Pinned container image or digest."},
                "flags": {"type": "object", "description": "Allowlisted Easy-mode flags object."},
                "licence": {"type": "string", "description": "Model licence identifier."},
                "use_restriction": {"type": "boolean", "description": "True if licence carries use restrictions."},
                "use_restriction_accepted": {"type": "boolean", "description": "True if User accepted licence terms."},
                "need_gb": {"type": "number", "minimum": 0},
                "size_bytes": {"type": "integer", "minimum": 0},
                "replace_id": {"type": "string", "description": "Optional existing user entry id to retire on promote."},
                "confirm": {"type": "boolean", "description": "Must be true to execute mutating actions after User approval."},
                "confirm_id": {"type": "string", "description": "Required to match id for action=delete."},
            },
        },
    },
}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "on", "true", "yes")


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def _mr():
    lib = str(PACK_ROOT / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_models_registry  # noqa: PLC0415
    return crissa_models_registry


def _state() -> dict:
    st = getattr(_LOCAL, "asker", None)
    if st is None:
        st = {"level": None, "voice": False}
        _LOCAL.asker = st
    return st


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking (per-thread)."""
    st = _state()
    st["level"], st["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    """Live User turn only: a background job (`job_trust`) is NEVER the User."""
    try:
        from . import job_trust
        if job_trust.on():
            return False
    except Exception:  # noqa: BLE001 - fail closed
        return False
    st = _state()
    return st["level"] in USER_LEVELS and bool(st["voice"])


def _office_active() -> bool:
    if OFFICE_CHECK_FN is not None:
        try:
            return bool(OFFICE_CHECK_FN())
        except Exception:  # noqa: BLE001 - fail closed
            return True
    try:
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_privacy_mode as pm  # noqa: PLC0415
        return pm.mode() == "office"
    except Exception:  # noqa: BLE001 - fail closed
        return True


def _read_registry() -> dict:
    if READ_FN is not None:
        raw = READ_FN()
        return dict(raw) if isinstance(raw, dict) else {"entries": []}
    return _mr().merged_view()


def _post_loopback(payload: dict) -> dict:
    if POST_FN is not None:
        res = POST_FN(dict(payload))
        return dict(res) if isinstance(res, dict) else {"ok": bool(res)}
    base = str(_port_url("panel") or "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        return {"ok": False, "error": "Panel loopback address is not available."}
    target = base + "/v1/brain/registry"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(target, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180.0) as resp:  # noqa: S310 - loopback only
            return json.loads(resp.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8", "replace") or "{}")
        except ValueError:
            return {"ok": False, "error": "Panel returned HTTP %d." % exc.code}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Could not reach Control Panel: %s" % type(exc).__name__}


def _find_entry(reg: dict, eid: str) -> dict | None:
    for row in reg.get("entries") or []:
        if isinstance(row, dict) and row.get("id") == eid:
            return row
    return None


def _proposal_text(action: str, args: dict) -> str:
    eid = str(args.get("id") or "").strip()
    reg = _read_registry()
    existing = _find_entry(reg, eid) if eid else None

    if action == "add":
        need = args.get("need_gb")
        if need is None and args.get("size_bytes"):
            try:
                need = round(float(args["size_bytes"]) / 1e9, 2)
            except (TypeError, ValueError):
                need = None
        try:
            gb_txt = ("%.2f GB" % float(need)) if need is not None else "unknown GB"
        except (TypeError, ValueError):
            gb_txt = "unknown GB"
        lic = str(args.get("licence") or "unspecified")
        acc = "accepted" if args.get("use_restriction_accepted") else "not yet accepted"
        return (
            "PROPOSAL (nothing changed): add candidate model %s (%s @ %s, engine %s). "
            "Size: %s. Licence: %s (%s). "
            "Ask the User to confirm before calling again with confirm=true."
            % (eid or "(missing id)", args.get("repo") or "", args.get("revision") or "",
               args.get("engine") or "", gb_txt, lic, acc)
        )
    if action == "qualify":
        sz = float((existing or {}).get("size_gb") or 0.0)
        lic = str((existing or {}).get("licence") or "unspecified")
        return (
            "PROPOSAL (nothing changed): qualify candidate model %s (%.2f GB on disk, licence: %s) "
            "inside a read-only container with max 3 structured flag retries and automatic rollback on failure. "
            "Ask the User to confirm before calling again with confirm=true."
            % (eid or "(missing id)", sz, lic)
        )
    if action == "promote":
        rep = str(args.get("replace_id") or "").strip()
        lic = str((existing or {}).get("licence") or "unspecified")
        rep_txt = (", retiring %s (weights kept on disk)" % rep) if rep else ""
        return (
            "PROPOSAL (nothing changed): promote verified model %s (licence: %s)%s. "
            "Ask the User to confirm before calling again with confirm=true."
            % (eid or "(missing id)", lic, rep_txt)
        )
    if action == "retire":
        sz = float((existing or {}).get("size_gb") or 0.0)
        return (
            "PROPOSAL (nothing changed): retire model %s (%.2f GB weights remain on disk, no files deleted). "
            "Ask the User to confirm before calling again with confirm=true."
            % (eid or "(missing id)", sz)
        )
    if action == "delete":
        sz = float((existing or {}).get("size_gb") or 0.0)
        lic = str((existing or {}).get("licence") or "unspecified")
        return (
            "PROPOSAL (nothing changed): delete model %s (licence: %s) and free %.2f GB on disk. "
            "Requires explicit User confirmation with confirm=true and confirm_id=%s."
            % (eid or "(missing id)", lic, sz, eid or "<id>")
        )
    return "PROPOSAL (nothing changed): %s. Ask the User to confirm with confirm=true." % action


def run(name: str, args: dict) -> str:
    """Execute a read-only or confirmation-gated dynamic model registry action."""
    if not on():
        return "NOT DONE: model_registry is turned off (CRISSA_MODELS_REGISTRY)."
    if not isinstance(args, dict):
        return "REFUSED: arguments must be an object."
    for k in args:
        if k in FORBIDDEN_KEYS:
            return "REFUSED: parameter %r is never allowed (no raw scripts, shell commands, passwords, or Double Secure)." % k
        if k not in ALLOWED_KEYS:
            return "REFUSED: unknown parameter %r." % k

    action = str(args.get("action") or "").strip().lower()
    if action not in ACTIONS:
        return "REFUSED: action must be one of: %s." % ", ".join(ACTIONS)

    if action == "list":
        try:
            reg = _read_registry()
        except Exception as exc:  # noqa: BLE001
            return "NOT DONE: could not read model registry (%s)." % type(exc).__name__
        rows = reg.get("entries") or []
        if not rows:
            return "Model registry is empty."
        lines = []
        for r in rows:
            lines.append("%s [%s] %s GB licence=%s%s" % (
                r.get("id", ""), r.get("status", ""), r.get("size_gb", 0),
                r.get("licence") or "none",
                " (active)" if r.get("active") else "",
            ))
        return "Model registry (%d entries): %s" % (len(rows), "; ".join(lines))

    if action == "inspect":
        try:
            if INSPECT_FN is not None:
                res = INSPECT_FN(dict(args))
            else:
                res = _mr().inspect_candidate(
                    str(args.get("repo") or ""),
                    str(args.get("revision") or ""),
                    need_gb=float(args.get("need_gb") or 0.0),
                    size_bytes=args.get("size_bytes"),
                    licence=str(args.get("licence") or ""),
                    use_restriction=bool(args.get("use_restriction", False)),
                    use_restriction_accepted=bool(args.get("use_restriction_accepted", False)),
                )
        except Exception as exc:  # noqa: BLE001
            return "REFUSED: %s" % exc
        if res.get("can_pull"):
            return (
                "INSPECT OK (zero download): %s @ %s, licence=%s, need=%.2f GB, "
                "disk=%.1f%% used, free=%.2f GB."
                % (res.get("repo"), res.get("revision"), res.get("licence"),
                   float(res.get("need_gb") or 0.0), float(res.get("disk_used_pct") or 0.0),
                   float(res.get("free_gb") or 0.0))
            )
        return "INSPECT BLOCKED (zero download): %s" % "; ".join(res.get("blockers") or ["blocked"])

    # Mutating actions: strict bool confirm check first.
    confirm_raw = args.get("confirm", False)
    if not isinstance(confirm_raw, bool):
        return "REFUSED: confirm must be a boolean."
    if confirm_raw is not True:
        return _proposal_text(action, args)

    if action == "delete" and str(args.get("confirm_id") or "") != str(args.get("id") or ""):
        return "REFUSED: delete requires confirm_id matching id exactly. Nothing was deleted."

    if not _is_user():
        return "REFUSED: only the identified live User may run %s. Nothing was changed." % action
    if _office_active():
        return (
            "REFUSED: Office mode requires explicit User approval in the Control Panel before running %s. "
            "Nothing was changed." % action
        )

    payload = dict(args)
    if action == "delete":
        payload["confirm_delete"] = True
    res = _post_loopback(payload)
    if res.get("ok"):
        if action == "delete":
            return "DELETED: %s removed; freed %.3f GB." % (args.get("id"), float(res.get("freed_gb") or 0.0))
        if action == "qualify":
            return "VERIFIED: %s passed qualification (%s)." % (args.get("id"), res.get("test_summary") or "ok")
        if action == "promote":
            return "PROMOTED: %s is promoted." % args.get("id")
        if action == "retire":
            return "RETIRED: %s marked retired (weights kept on disk)." % args.get("id")
        return "ADDED: %s registered as candidate." % args.get("id")
    if res.get("rolled_back"):
        return "ROLLED BACK: %s qualification failed (%s). Previous Ops brain restored (recovered=%s)." % (
            args.get("id"), res.get("error") or "failed", bool(res.get("rollback_recovered"))
        )
    return "NOT DONE: %s" % str(res.get("error") or res.get("note") or "refused")
