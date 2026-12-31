"""Centralized switch config proposal bridge tool (`propose_config_change`, Build 32 §5).

Master kill switch: CRISSA_PROPOSE_CONFIG_TOOL (default "0").
When off: tool is NOT offered in display_call.tools() and handles() returns False.

Safety invariants:
  - Dedicated per-thread asker state (`note_asker(level, user_voice)`).
  - Fail-closed on `job_trust.on()` (background jobs are never the live User).
  - Fail-closed on Office mode check exceptions.
  - `propose` creates ONLY a pending 15-minute proposal in config-proposals.json
    and NEVER writes tuning.local.json directly.
  - `confirm_proposal` requires proposal_id, strict `confirm is True`, identified
    live User, and Office gate check; applies strictly via loopback POST /v1/tuning
    (injectable APPLY_FN hook for offline tests).
  - Hard-refuses Double Secure, passwords, secrets, tokens, REFUSED env keys,
    unknown keys, and raw shell commands.
  - Neutral pronouns only in any text returned to the user.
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

SWITCH_ENV = "CRISSA_PROPOSE_CONFIG_TOOL"
NAME = "propose_config_change"
NAMES = (NAME,)
ACTIONS = ("inspect", "propose", "confirm_proposal")
ALLOWED_KEYS = frozenset({"action", "key", "value", "reason", "proposal_id", "confirm"})
FORBIDDEN_KEYS = frozenset({
    "shell", "script", "cmd", "command", "argv", "exec", "content",
    "password", "passphrase", "secret", "token",
    "double_secure", "secure_hold", "hold", "visit_lamp", "visit_hold", "security_hold",
})

_LOCAL = threading.local()
_PROPOSAL_TURNS_LOCK = threading.Lock()
_PROPOSAL_TURNS: dict[str, tuple[int, int]] = {}

# Injectable hooks for offline unit tests (None = real loopback / local module).
CATALOG_FN: Callable[[], dict] | None = None
PROPOSE_FN: Callable[[str, object, str], dict] | None = None
APPLY_FN: Callable[[dict], dict] | None = None
OFFICE_CHECK_FN: Callable[[], bool] | None = None

TOOL_DESCRIPTION = (
    "Inspect or propose a centralized switch change from config/crissa-wall-defaults.json. "
    "Supports action=inspect (read-only switch lookup), action=propose (creates a 15-minute "
    "pending proposal without changing live settings), and action=confirm_proposal (applies "
    "a pending proposal strictly after explicit User approval with confirm=true via Control "
    "Panel loopback with dated backup and automatic revert on health-probe failure). "
    "Never accepts passwords, tokens, Double Secure actions, unknown keys, or raw shell commands."
)

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": TOOL_DESCRIPTION,
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS)},
                "key": {"type": "string", "description": "Switch env key from shipped defaults."},
                "value": {"description": "Proposed value (string, number, or boolean)."},
                "reason": {"type": "string", "description": "Short plain-English reason for the change."},
                "proposal_id": {"type": "string", "description": "Pending proposal ID for confirm_proposal."},
                "confirm": {"type": "boolean", "description": "Must be true to apply a pending proposal."},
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


def _sc():
    lib = str(PACK_ROOT / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_switch_config  # noqa: PLC0415
    return crissa_switch_config


def _state() -> dict:
    st = getattr(_LOCAL, "asker", None)
    if st is None:
        st = {"level": None, "voice": False, "turn_seq": 0}
        _LOCAL.asker = st
    return st


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking and monotonic per-thread turn sequence."""
    st = _state()
    st["level"] = level
    st["voice"] = bool(user_voice)
    st["turn_seq"] = int(st.get("turn_seq") or 0) + 1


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
        return pm.mode() == "office" or pm.unreadable()
    except Exception:  # noqa: BLE001 - fail closed
        return True


def _load_catalog() -> dict:
    if CATALOG_FN is not None:
        raw = CATALOG_FN()
        return dict(raw) if isinstance(raw, dict) else {"items": []}
    return _sc().catalog()


def _create_proposal(key: str, value, reason: str) -> dict:
    if PROPOSE_FN is not None:
        raw = PROPOSE_FN(key, value, reason)
        return dict(raw) if isinstance(raw, dict) else {"ok": False, "error": "proposal failed"}
    return _sc().create_proposal(key, value, reason=reason)


def _post_loopback_apply(proposal_id: str) -> dict:
    payload = {"action": "approve", "proposal_id": proposal_id}
    if APPLY_FN is not None:
        res = APPLY_FN(dict(payload))
        return dict(res) if isinstance(res, dict) else {"ok": bool(res)}
    base = str(_port_url("panel") or "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        return {"ok": False, "error": "Panel loopback address is not available."}
    target = base + "/v1/tuning"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(target, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30.0) as resp:  # noqa: S310 - loopback only
            return json.loads(resp.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8", "replace") or "{}")
        except ValueError:
            return {"ok": False, "error": "Panel returned HTTP %d." % exc.code}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Could not reach Control Panel: %s" % type(exc).__name__}


def _scope_summary(scope: dict) -> str:
    bits = []
    if scope.get("senses_room"):
        bits.append("senses room")
    if scope.get("calls_out"):
        bits.append("calls outside services")
    if scope.get("writes_local"):
        bits.append("writes local state")
    office = scope.get("office")
    if office == "paused_with_document":
        bits.append("paused when an Office document is open")
    elif office == "needs_yes":
        bits.append("needs yes in Office mode")
    if scope.get("high_privilege"):
        bits.append("high privilege")
    return ", ".join(bits) if bits else "standard setting"


def run(name: str, args: dict) -> str:
    """Execute inspect, propose, or confirm_proposal safely."""
    if not on():
        return "NOT DONE: propose_config_change is turned off (CRISSA_PROPOSE_CONFIG_TOOL)."
    if not isinstance(args, dict):
        return "REFUSED: arguments must be an object."
    for k in args:
        if k in FORBIDDEN_KEYS:
            return (
                "REFUSED: parameter %r is never allowed (no raw shell, passwords, tokens, "
                "or Double Secure actions)." % k
            )
        if k not in ALLOWED_KEYS:
            return "REFUSED: unknown parameter %r." % k

    raw_action = args.get("action")
    action = str(raw_action).strip().lower() if raw_action is not None else "propose"
    if action not in ACTIONS:
        return "REFUSED: action must be one of: %s." % ", ".join(ACTIONS)

    sc = _sc()

    if action == "inspect":
        key = str(args.get("key") or "").strip()
        if not key:
            return "REFUSED: action=inspect requires key."
        try:
            sc.validate_switch_edit(key, "0")
        except ValueError as exc:
            return "REFUSED: %s" % exc
        try:
            cat = _load_catalog()
        except Exception as exc:  # noqa: BLE001
            return "NOT DONE: could not read switch catalog (%s)." % type(exc).__name__
        entry = next((it for it in (cat.get("items") or []) if it.get("key") == key), None)
        if entry is None:
            return "REFUSED: %s is not in the centralized switch catalog." % key
        scope_txt = _scope_summary(entry.get("privacy_scope") or {})
        return (
            "%s: live=%r default=%r unit=%s (Brain stays running). Scope: %s. %s"
            % (
                entry["key"],
                entry.get("value"),
                entry.get("default_value"),
                entry.get("owning_unit"),
                scope_txt,
                entry.get("description") or "",
            )
        ).strip()

    if action == "propose":
        if str(os.environ.get("CRISSA_CONFIG_PANEL", "0")).strip().lower() not in ("1", "on", "true", "yes"):
            return "NOT DONE: config panel is off (CRISSA_CONFIG_PANEL=0). Nothing was proposed."
        if not _is_user():
            return "REFUSED: only the identified live User may propose a config change. Nothing was proposed."
        key = args.get("key")
        if "value" not in args:
            return "REFUSED: action=propose requires value."
        try:
            clean_key, clean_val = sc.validate_switch_edit(key, args.get("value"))
        except ValueError as exc:
            return "REFUSED: %s" % exc
        reason = str(args.get("reason") or "")
        try:
            res = _create_proposal(clean_key, clean_val, reason)
        except ValueError as exc:
            return "REFUSED: %s" % exc
        except Exception as exc:  # noqa: BLE001
            return "NOT DONE: could not create proposal (%s)." % type(exc).__name__
        if not res.get("ok") or not isinstance(res.get("proposal"), dict):
            return "REFUSED: %s" % str(res.get("error") or "could not create proposal")
        p = res["proposal"]
        pid = str(p.get("proposal_id") or "")
        if pid:
            with _PROPOSAL_TURNS_LOCK:
                _PROPOSAL_TURNS[pid] = (threading.get_ident(), int(_state().get("turn_seq") or 0))
        scope_txt = _scope_summary(p.get("privacy_scope") or {})
        return (
            "PROPOSAL %s (nothing changed yet, expires in 15 minutes): set %s from %r to %r. "
            "Scope: %s. Service reload: %s (Brain stays running). "
            "Ask the User to confirm by voice on the next turn with confirm_proposal (confirm=true) "
            "or click Approve & Apply in Control Panel."
            % (
                pid,
                p.get("key"),
                p.get("old_value"),
                p.get("new_value"),
                scope_txt,
                p.get("owning_unit"),
            )
        )

    # confirm_proposal
    confirm_raw = args.get("confirm", False)
    if not isinstance(confirm_raw, bool):
        return "REFUSED: confirm must be a boolean."
    proposal_id = str(args.get("proposal_id") or "").strip()
    if not proposal_id:
        return "REFUSED: confirm_proposal requires proposal_id."
    if confirm_raw is not True:
        return (
            "PENDING (nothing changed): proposal %s requires explicit confirm=true after User approval "
            "or clicking Approve & Apply in Control Panel." % proposal_id
        )
    if not _is_user():
        return "REFUSED: only the identified live User may confirm a config proposal. Nothing was changed."
    with _PROPOSAL_TURNS_LOCK:
        origin = _PROPOSAL_TURNS.get(proposal_id)
    if origin is not None:
        created_tid, created_seq = origin
        if created_tid == threading.get_ident() and int(_state().get("turn_seq") or 0) <= created_seq:
            return (
                "NOT DONE: wait for the User's next turn to confirm this proposal "
                "(cannot confirm in the same turn it was proposed)."
            )
    if _office_active():
        return (
            "REFUSED: Office mode requires clicking Approve & Apply in Control Panel. "
            "Nothing was changed."
        )

    res = _post_loopback_apply(proposal_id)
    if res.get("ok"):
        with _PROPOSAL_TURNS_LOCK:
            _PROPOSAL_TURNS.pop(proposal_id, None)
        if res.get("restart_required"):
            return (
                "SAVED: %s changed from %r to %r (restart Control Panel to take effect; Brain stays running; backup %s)."
                % (
                    res.get("key"),
                    res.get("old_value"),
                    res.get("new_value"),
                    res.get("backup") or "saved",
                )
            )
        return (
            "APPLIED: %s changed from %r to %r (reloaded %s; Brain stays running; backup %s)."
            % (
                res.get("key"),
                res.get("old_value"),
                res.get("new_value"),
                res.get("owning_unit"),
                res.get("backup") or "saved",
            )
        )
    if res.get("reverted"):
        return (
            "REVERTED: %s failed after reload (%s). Prior settings restored (recovered=%s)."
            % (res.get("key") or proposal_id, res.get("error") or "probe failed", bool(res.get("revert_recovered")))
        )
    return "NOT DONE: %s" % str(res.get("error") or res.get("note") or "refused")
