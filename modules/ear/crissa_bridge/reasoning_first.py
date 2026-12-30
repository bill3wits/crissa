"""A reasoning-first brain (build 26): two small switches for a chat model that always reasons before it speaks.

Such a brain spends a small token budget on its own reasoning and answers with nothing (measured 12-03 / 12-05: 60 of 60 side
asks came back empty). Two fixes, both DARK:

1. EAR_BRIDGE_SIDE_ASK_PREFIX = 0 | 1 | auto. The two SIDE asks (the turn reading in consider.py and her short line before a
   look-up) may end with an assistant message that the server continues (`continue_final_message`): the model then opens its
   answer at once. 0 = never (the request body is today's, byte for byte); 1 = always; auto = plain first, and when a side ask
   comes back with no text, ask it once more with the prefix and use the prefix from then on in this process. A prefixed
   request that the server refuses with an HTTP 4xx goes back to plain for good (one log line). Never on a main turn: there it
   can skip a tool call.
2. EAR_BRIDGE_THINK_CAP = 0 | N. A main turn keeps its reasoning but may carry the server's thinking budget of N tokens
   (custom_logit_processor + custom_params). The processor string is in reasoning_first_budget.json beside this file. A missing
   file, or a server that refuses the fields with an HTTP 4xx, turns the cap off for the rest of the process: she never goes
   silent because of it.

Both read the environment first, then the keys `side_ask_prefix` and `think_cap` of the agent file (a brain choice may carry them);
the environment wins.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

BUDGET_FILE = Path(__file__).with_name("reasoning_first_budget.json")
_STATE = {"auto_on": False, "prefix_dead": False, "cap_dead": False, "cap_file_logged": False}


def reset() -> None:                                   # for tests
    _STATE.update(auto_on=False, prefix_dead=False, cap_dead=False, cap_file_logged=False)


def _cfg(key: str):
    try:
        from . import connect
        return (connect.config() or {}).get(key)
    except Exception:  # noqa: BLE001  no agent file: no preset values
        return None


def _setting(env_name: str, cfg_key: str) -> str:
    v = os.environ.get(env_name)
    if v is not None and str(v).strip() != "":
        return str(v).strip().lower()
    c = _cfg(cfg_key)
    return str(c).strip().lower() if c is not None else ""


def side_mode() -> str:
    v = _setting("EAR_BRIDGE_SIDE_ASK_PREFIX", "side_ask_prefix")
    if v in ("1", "true", "yes", "on", "always"):
        return "1"
    return "auto" if v == "auto" else "0"


def think_cap() -> int:
    try:
        n = int(float(_setting("EAR_BRIDGE_THINK_CAP", "think_cap") or 0))
    except ValueError:
        return 0
    return n if n > 0 else 0


def _http_code(err: BaseException):
    try:
        return int(getattr(err, "code", None))
    except (TypeError, ValueError):
        return None


def _is_4xx(err: BaseException) -> bool:
    c = _http_code(err)
    return c is not None and 400 <= c < 500


def with_prefix(payload: dict, prefix: str) -> dict:
    """A copy of the side ask ending in an assistant message the server continues."""
    out = copy.deepcopy(payload)
    out["messages"] = list(out.get("messages") or []) + [{"role": "assistant", "content": prefix}]
    out["continue_final_message"] = True
    return out


def side_ask(send, payload: dict, prefix: str, *, ask: str, log, rejoin: str = "", retry: bool = True) -> str:
    """Run one side ask. send(body) -> reply text. `prefix` is the assistant text to continue ("{" or ""); `rejoin` is put
    back in front of a prefixed reply that has text. Returns the text ("" when none). retry False: one send only (an ask with
    a hard time limit), no second try in 'auto' when the plain shape comes back empty."""
    mode = side_mode()
    use = not _STATE["prefix_dead"] and (mode == "1" or (mode == "auto" and _STATE["auto_on"]))

    def one(prefixed: bool) -> str:
        body = with_prefix(payload, prefix) if prefixed else payload
        shape = "prefix" if prefixed else "plain"
        try:
            text = send(body)
        except Exception as e:  # noqa: BLE001
            if prefixed and _is_4xx(e):
                _STATE["prefix_dead"] = True
                log({"event": "side_ask_shape", "ask": ask, "mode": mode, "shape": shape, "refused": _http_code(e),
                     "note": "the server refused the prefixed shape: plain for the rest of this process"})
                return one(False)
            log({"event": "side_ask_shape", "ask": ask, "mode": mode, "shape": shape, "error": str(e)[:120]})
            raise
        text = text if isinstance(text, str) else ""
        has = bool(text.strip())
        if prefixed and has and rejoin and not text.lstrip().startswith(rejoin):
            text = rejoin + text
        log({"event": "side_ask_shape", "ask": ask, "mode": mode, "shape": shape, "text": has})
        return text

    text = one(use)
    if retry and mode == "auto" and not use and not _STATE["prefix_dead"] and not text.strip():
        text = one(True)
        if not _STATE["prefix_dead"]:
            _STATE["auto_on"] = True
            log({"event": "side_ask_auto_on", "ask": ask, "note": "plain came back empty: the prefixed shape from now on"})
    return text


# ---- the reasoning cap on main turns -------------------------------------------------------------------------------
def _budget_string(log) -> str:
    p = Path(os.environ.get("EAR_BRIDGE_THINK_CAP_FILE") or BUDGET_FILE)
    try:
        s = json.loads(p.read_text(encoding="utf-8")).get("custom_logit_processor")
        if isinstance(s, str) and s.strip():
            return s
        raise ValueError("no custom_logit_processor string")
    except Exception as e:  # noqa: BLE001
        if not _STATE["cap_file_logged"]:
            _STATE["cap_file_logged"] = True
            log({"event": "think_cap_off", "why": "budget file missing or unreadable: " + str(e)[:100], "file": str(p)})
        return ""


def apply_cap(payload: dict, log) -> bool:
    """Put the thinking budget on a MAIN ask (in place). False = nothing added (off, dead, or no file)."""
    n = think_cap()
    if not n or _STATE["cap_dead"]:
        return False
    s = _budget_string(log)
    if not s:
        return False
    payload["custom_logit_processor"] = s
    payload["custom_params"] = {"thinking_budget": n}
    return True


def strip_cap(payload: dict) -> dict:
    payload.pop("custom_logit_processor", None)
    payload.pop("custom_params", None)
    return payload


def cap_refused(err: BaseException, payload: dict, log) -> bool:
    """After a failed main ask: if it carried the cap and the server answered 4xx, drop the fields for good (True = ask again)."""
    if "custom_logit_processor" not in payload or not _is_4xx(err):
        return False
    strip_cap(payload)
    _STATE["cap_dead"] = True
    log({"event": "think_cap_off", "why": "the server refused the thinking-budget fields (HTTP %s): off for this process" % _http_code(err)})
    return True
