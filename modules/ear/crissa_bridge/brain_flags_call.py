"""Allowlisted Easy-mode brain lane adjustment tool (`adjust_brain_lane`, Build 32 §2).

Master kill switch: CRISSA_PANEL_BRAIN_FLAGS (default "0").
When off: tool is NOT offered in display_call.tools() and handles() returns False.

Safety invariants:
  - Accepts ONLY {lane: "ops"|"crew", flags: <Easy-mode allowlisted dict>, confirm?: bool}.
  - Hard-rejects unknown keys, raw shell/scripts, and any Double Secure / password keys.
  - Without confirm=True, returns a plain-English proposal diff (old -> new) and writes NOTHING.
  - With confirm=True, verifies identified User and Office gate approval before applying via
    loopback POST /v1/brain/flags (with injectable test hooks APPLY_FN and READ_FN).
  - Never uses "her" or "she" in any text returned to the user.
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

SWITCH_ENV = "CRISSA_PANEL_BRAIN_FLAGS"
NAME = "adjust_brain_lane"
NAMES = (NAME,)
ALLOWED_TOP_KEYS = frozenset({"lane", "flags", "confirm"})
FORBIDDEN_TOP_KEYS = frozenset({
    "shell", "script", "cmd", "command", "argv", "exec", "content",
    "password", "passphrase", "secret", "double_secure", "secure_hold", "hold", "visit_lamp",
})

# Per-thread asker state (matches camera_call.py; avoids cross-thread clobbering).
_LOCAL = threading.local()

# Injectable hooks for offline unit tests (None = real loopback / local read).
APPLY_FN: Callable[[str, dict], dict] | None = None
READ_FN: Callable[[str], dict] | None = None
OFFICE_CHECK_FN: Callable[[], bool] | None = None

TOOL_DESCRIPTION = (
    "Propose or apply allowlisted Easy-mode flags for the Ops or Crew brain lane "
    "(reasoning_effort, enable_thinking, thinking_budget, max_num_seqs, context_length, "
    "gpu_memory_utilization). Never accepts raw shell scripts, commands, or passwords. "
    "Call with confirm=false (default) first to preview the old -> new diff without writing anything. "
    "Call with confirm=true only after the User approves; applying runs a live test with automatic rollback on failure."
)

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": TOOL_DESCRIPTION,
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "required": ["lane", "flags"],
            "properties": {
                "lane": {
                    "type": "string",
                    "enum": ["ops", "crew"],
                    "description": "Which brain lane to adjust ('ops' or 'crew').",
                },
                "flags": {
                    "type": "object",
                    "additionalProperties": False,
                    "description": "Allowlisted Easy-mode flags patch.",
                    "properties": {
                        "reasoning_effort": {"type": "string", "enum": ["", "low", "medium", "high", "xhigh"]},
                        "enable_thinking": {"type": ["boolean", "null"]},
                        "thinking_budget": {"type": ["integer", "null"], "minimum": 0, "maximum": 32768},
                        "max_num_seqs": {"type": ["integer", "null"], "minimum": 1, "maximum": 256},
                        "context_length": {"type": ["integer", "null"], "minimum": 2048, "maximum": 1048576},
                        "gpu_memory_utilization": {"type": ["number", "null"], "minimum": 0.10, "maximum": 0.98},
                    },
                },
                "confirm": {
                    "type": "boolean",
                    "description": "Must be true to apply after User confirmation; false/omitted returns a proposal diff only.",
                },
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


def _bf():
    lib = str(PACK_ROOT / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_brain_flags  # noqa: PLC0415
    return crissa_brain_flags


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
    """Live User turn only: a background job (`job_trust`) is NEVER the User, even if the last live turn was."""
    try:
        from . import job_trust
        if job_trust.on():
            return False
    except Exception:  # noqa: BLE001 - fail closed if job_trust cannot be checked
        return False
    st = _state()
    return st["level"] in USER_LEVELS and bool(st["voice"])


def _office_active() -> bool:
    if OFFICE_CHECK_FN is not None:
        try:
            return bool(OFFICE_CHECK_FN())
        except Exception:  # noqa: BLE001
            return True  # fail closed
    try:
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_privacy_mode as pm  # noqa: PLC0415
        return pm.mode() == "office"
    except Exception:  # noqa: BLE001
        return True  # fail closed


def _read_current(lane: str) -> dict:
    if READ_FN is not None:
        raw = READ_FN(lane)
        return dict(raw) if isinstance(raw, dict) else {}
    return _bf().get_lane_flags(lane)


def _apply_loopback(lane: str, flags: dict) -> dict:
    if APPLY_FN is not None:
        res = APPLY_FN(lane, flags)
        return dict(res) if isinstance(res, dict) else {"ok": bool(res)}
    base = str(_port_url("panel") or "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        return {"ok": False, "error": "Panel loopback address is not available."}
    target = base + "/v1/brain/flags"
    data = json.dumps({"lane": lane, "flags": flags}).encode("utf-8")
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


def _fmt_val(v) -> str:
    if v is None or v == "":
        return "default"
    if isinstance(v, bool):
        return "on" if v else "off"
    return str(v)


def run(name: str, args: dict) -> str:
    """Validate and either preview (`confirm=False`) or apply (`confirm=True`) Easy-mode lane flags."""
    if not on():
        return "NOT DONE: adjust_brain_lane is turned off (CRISSA_PANEL_BRAIN_FLAGS)."
    if not isinstance(args, dict):
        return "REFUSED: arguments must be an object."
    for k in args:
        if k in FORBIDDEN_TOP_KEYS:
            return "REFUSED: parameter %r is never allowed (no raw scripts, shell commands, passwords, or Double Secure)." % k
        if k not in ALLOWED_TOP_KEYS:
            return "REFUSED: unknown parameter %r; allowed: lane, flags, confirm." % k
    bf = _bf()
    try:
        lane = bf.norm_lane(args.get("lane"))
        patch = bf.validate_flags(args.get("flags"))
    except ValueError as exc:
        return "REFUSED: %s" % exc
    if not patch:
        return "REFUSED: flags must include at least one allowlisted setting."
    confirm_raw = args.get("confirm", False)
    if not isinstance(confirm_raw, bool):
        return "REFUSED: confirm must be a boolean."
    confirm = confirm_raw

    try:
        cur = _read_current(lane)
    except Exception:  # noqa: BLE001
        cur = {}

    changes = []
    for k, new_v in patch.items():
        old_v = cur.get(k)
        changes.append("%s: %s -> %s" % (k, _fmt_val(old_v), _fmt_val(new_v)))
    diff_line = "; ".join(changes)

    if not confirm:
        return (
            "PROPOSAL (nothing changed) for %s lane: %s. "
            "Applying runs a live test and automatically rolls back to the previous settings if it fails. "
            "Ask the User to confirm before calling again with confirm=true."
            % (lane, diff_line)
        )

    if not _is_user():
        return "REFUSED: only the identified User may apply brain lane flag changes. Nothing was changed."
    if _office_active():
        return (
            "REFUSED: Office mode requires explicit User approval in the Control Panel before applying brain lane changes. "
            "Proposed diff for %s lane: %s. Nothing was changed." % (lane, diff_line)
        )

    res = _apply_loopback(lane, patch)
    if res.get("ok"):
        return "APPLIED: %s lane updated (%s) and passed its live test." % (lane, diff_line)
    if res.get("rolled_back"):
        err = str(res.get("error") or "live test failed")
        return "ROLLED BACK: %s lane change (%s) failed (%s). Previous settings were restored automatically." % (
            lane, diff_line, err
        )
    return "NOT DONE: %s" % str(res.get("error") or res.get("note") or "refused")
