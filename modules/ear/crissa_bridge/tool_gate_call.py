"""The bridge's side of the tools pack's Office gate (build 29, 12-14). The pure decision is modules/tools/tool_gate.py; this file reads
the state (the privacy mode, the open documents, the manifests) and keeps the report file. DARK by arming: CRISSA_TOOL_GATE = report
(kit default: log what WOULD be refused, one line each, to <home>/logs/tool-gate-report.jsonl; nothing is refused by this gate) | enforce | off.

Two doors:
  decide_call(name, args, who)   the main road (display_call._run): None = go on, else the sentence that is the tool's result.
                                 Acts only in `enforce`; in `report` it writes the line and returns None.
  leaf_refusal(tool, effect)     the leaves (own_tools fetchers, reading_source's web steps, skill save, todo add, add_document):
                                 NOT armed by the gate switch, they are plain fixes inside part Q's lock: with CRISSA_PRIVACY_MODE on, Office and a
                                 document open (or the state unreadable) the leaf refuses by itself. Off the privacy switch: always None.
FAIL CLOSED: in Office, an unreadable state, an unloadable gate module or an unreadable manifest refuses. In Home nothing changes.
"""
from __future__ import annotations

import json
import os
import sys
import time

from . import privacy_calls
from .home import HOME, PACK_ROOT

_TOOLS_DIR = PACK_ROOT / "modules" / "tools"
_CACHE: dict = {"perms": None, "mtime": None}


def _gate():
    try:
        d = str(_TOOLS_DIR)
        if d not in sys.path:
            sys.path.insert(0, d)
        import tool_gate
        return tool_gate
    except Exception:  # noqa: BLE001
        return None


def state() -> tuple:
    """(mode, document_open, readable). Home and the switch off: ('home', False, True)."""
    if not privacy_calls.on():
        return "home", False, True
    m = privacy_calls._mod()
    if m is None:
        return "office", True, False
    try:
        mode = str(m.mode(privacy_calls.HOME))
        docs = bool(m.documents_open(privacy_calls.HOME)) or bool(privacy_calls._UNRECORDED["n"])
        return mode, docs, True
    except Exception:  # noqa: BLE001
        return "office", True, False


def permissions() -> dict:
    """{tool name: permissions or None}, read from the manifests (modules/tools and <home>/tools.d), then the local settings' tool_permissions, cached by folder time."""
    g = _gate()
    if g is None:
        return {}
    folders = [_TOOLS_DIR, HOME / "tools.d"]
    key = []
    for f in folders + [HOME / "tools" / "settings.json"]:
        try:
            key.append(f.stat().st_mtime_ns)
        except OSError:
            key.append(0)
    if _CACHE["perms"] is None or _CACHE["mtime"] != key:
        _CACHE["perms"] = g.merge_local(g.load_manifests(folders), g.read_local(HOME))      # (12-14) manifests first, then the local settings' tool_permissions
        _CACHE["mtime"] = key
    return _CACHE["perms"]


def opens_names() -> tuple:
    """The tools whose call opens a document, derived from the manifests (reads_local + opens_document). Empty = the module is
    missing: the caller keeps its own list."""
    g = _gate()
    return g.opens_tools(permissions()) if g is not None else ()


def places() -> dict:
    """The tools pack's local settings, read through the file skill's reader (<state home>/tools/settings.json over config/file-skill.json):
    {"vault": [...], "share": [...], "matter": path|None, "yes_holder": str}. Never raises; {} when the reader is not there."""
    try:
        from . import file_skill_call as F
        c = F.config()
        m = F.matter_folder()
        return {"vault": [str(x) for x in F.vault_roots()], "share": [str(x) for x in F.share_roots()],
                "matter": str(m) if m else None, "yes_holder": str(c.get("who_holds_the_yes") or "user")}
    except Exception:  # noqa: BLE001
        return {}


def _where() -> str:
    p = places()
    if not p:
        return ""
    return "the Share" + (" or the open matter folder" if p.get("matter") else "")


def _report(name: str, args, d, who: str) -> None:
    try:
        p = HOME / "logs" / "tool-gate-report.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "would": d.action, "tool": name, "why": d.why, "who": who,
                "args": sorted(args) if isinstance(args, dict) else [], "yes_holder": places().get("yes_holder", "")}      # the argument NAMES only, never their text
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except Exception:  # noqa: BLE001
        pass


def decide_call(name: str, args, who: str = "user"):
    """None = the call may go. Else the plain sentence, returned as the tool's result (only in `enforce`)."""
    g = _gate()
    mode_sw = g.gate_mode() if g is not None else "enforce"
    if mode_sw == "off":
        return None
    mode, doc, readable = state()
    if g is None:
        return None if mode == "home" and readable else "NOT DONE: the permission check could not be loaded, so Office mode will not run %s." % name
    if not readable:
        d = g.Decision(g.REFUSE, "NOT DONE: the Office check could not be read, so %s is not run." % name, "state unreadable")
    else:
        perms = permissions().get(str(name or ""))
        d = g.decide(str(name or ""), mode, doc, who, args, perms, where=_where())
        if d.action == g.ALLOW and mode == "home" and perms is None:
            print("[tool-gate] %s has no declared permissions (allowed in Home)" % name, flush=True)
    if d.action == g.ALLOW:
        return None
    _report(str(name), args, d, who)
    return d.sentence if mode_sw == "enforce" else None


def leaf_refusal(tool: str, effect: str = "calls_out") -> str | None:
    """The leaf's own check (NOT armed by CRISSA_TOOL_GATE): None = go on. Refuses a call_out / write while Office holds a document open.
    effect: calls_out | writes_local. Anything unreadable in Office refuses."""
    if not privacy_calls.on():
        return None
    mode, doc, readable = state()
    if readable and not (mode == "office" and doc):
        return None
    if effect == "writes_local":
        return ("NOT DONE: %s would write something while documents are open in Office mode. Close the documents first, then ask "
                "again." % tool)
    return ("NOT DONE: %s goes outside this computer and is paused while documents are open in Office mode. Close the documents "
            "first, then ask again." % tool)


def office_filter(tools: list) -> list:
    """(12-14, the Office tool gate) in Office, with the gate on `enforce`, a tool no manifest declares permissions for is not offered
    (fail closed). Home, report / off, or the switch off: `tools` unchanged. Never raises."""
    try:
        g = _gate()
        if g is None or g.gate_mode() != "enforce":
            return list(tools or [])
        mode, _doc, readable = state()
        if readable and mode != "office":
            return list(tools or [])
        perms = permissions()
        return [t for t in tools or [] if perms.get(((t or {}).get("function") or {}).get("name"))]
    except Exception:  # noqa: BLE001
        return list(tools or [])
