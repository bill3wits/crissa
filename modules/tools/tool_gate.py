"""The tools pack's Office gate (build 29, 12-14): ONE pure decision, read from each tool's own declaration.

Every manifest (modules/tools/<id>/tool.json) carries a `permissions` block:
    reads_local, writes_local, calls_out, calls_local_service, shows, spends   each true / false
    writes_confined   (optional) the tool writes only inside its one output folder, never elsewhere
    opens_document    (optional) a call opens a local document (the lock starts); `opens_when` = the argument that makes it so
    delegates         (optional) a text procedure (a skill): it has no effect of its own, the tools it names carry the rules
    office            what Office does with a document open: allowed | paused_with_document | needs_yes | refused
                      (DERIVED from the rest by derive_office(); a test holds that the written value equals the derived one)
    office_args       (optional) {"arg": ..., "values": [...], "infer": {arg: value}}: the `office` value applies only to calls whose
                      argument is one of `values` (a verb that goes outside); other calls of the same tool are allowed

decide(tool, mode, document_open, who, args, perms) -> Decision(action, sentence, why): action is allow | pause | needs_yes | refuse.
 - Home (or any mode but office): allow. A tool with no declaration is allowed in Home (the caller logs a warning).
 - Office: a tool with NO declaration is REFUSED (fail closed), a document open or not.
 - Office with no document open: allow a declared tool.
 - Office with a document open: by the tool's `office` value, for the arguments `office_args` names; a guest is refused any tool
   that reads local files.
Pure: no files, no network, no bridge import. The bridge's adapter (crissa_bridge/tool_gate_call.py) reads the mode and the manifests.
A local / added tool is declared in the tools pack's local settings under `tool_permissions` (merge_local; manifests first, never loosened, `office` derived).
The places (Vault / Share / matter folder) and who holds the yes are read from the tools pack's local settings by the bridge's adapter
(tool_gate_call.places(), over the file skill's settings reader) and passed in as `where`; this module stays pure.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import NamedTuple

PERMISSION_KEYS = ("reads_local", "writes_local", "calls_out", "calls_local_service", "shows", "spends")
OFFICE_VALUES = ("allowed", "paused_with_document", "needs_yes", "refused")
GATE_ENV = "CRISSA_TOOL_GATE"            # report | enforce | off ; kit default report
GATE_MODES = ("report", "enforce", "off")
ALLOW, PAUSE, NEEDS_YES, REFUSE = "allow", "pause", "needs_yes", "refuse"


class Decision(NamedTuple):
    action: str
    sentence: str
    why: str = ""


def gate_mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(GATE_ENV) or "report").strip().lower()
    return v if v in GATE_MODES else "report"


def derive_office(p: dict) -> str:
    """What Office does with a document open, from the declaration alone."""
    if p.get("delegates"):
        return "allowed"
    if p.get("spends"):
        return "needs_yes"
    if p.get("calls_out"):
        return "paused_with_document"
    if p.get("writes_local") and not p.get("writes_confined"):
        return "needs_yes"
    return "allowed"


def valid(p) -> str:
    """'' when the block is well formed, else the reason."""
    if not isinstance(p, dict):
        return "no permissions block"
    for k in PERMISSION_KEYS:
        if not isinstance(p.get(k), bool):
            return "permissions.%s must be true or false" % k
    if p.get("office") not in OFFICE_VALUES:
        return "permissions.office must be one of %s" % ", ".join(OFFICE_VALUES)
    if p["office"] != derive_office(p):
        return "permissions.office is %r but the declaration derives %r" % (p["office"], derive_office(p))
    oa = p.get("office_args")
    if oa is not None and not (isinstance(oa, dict) and isinstance(oa.get("arg"), str) and isinstance(oa.get("values"), list)):
        return "permissions.office_args must be {arg, values[, infer]}"
    return ""


def load_manifests(folders) -> dict:
    """{tool name: permissions or None} for every `provides` name of every manifest under the folders; a manifest with no / a bad
    block maps its names to None (undeclared). Never raises."""
    out: dict = {}
    for base in folders:
        try:
            files = sorted(Path(base).glob("*/tool.json"))
        except OSError:
            continue
        for f in files:
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(m, dict):
                continue
            p = m.get("permissions")
            ok = isinstance(p, dict) and not valid(p)
            for n in m.get("provides") or []:
                if isinstance(n, str):
                    out[n] = p if ok else None
            if isinstance(m.get("id"), str) and m["id"] not in out:
                out[m["id"]] = p if ok else None
    return out


LOCAL_KEY = "tool_permissions"


def local_settings_path(home) -> Path:
    return Path(home) / "tools" / "settings.json"


def read_local(home) -> dict:
    """The `tool_permissions` map of the tools pack's local settings (<state home>/tools/settings.json), raw; {} when absent or unreadable."""
    try:
        d = json.loads(local_settings_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    m = d.get(LOCAL_KEY) if isinstance(d, dict) else None
    return m if isinstance(m, dict) else {}


def merge_local(manifests: dict, local) -> dict:
    """The manifests' {name: permissions or None}, then the LOCAL map for the names no manifest speaks for (a firm or the User declares a local / added tool).
    A local entry never loosens a shipped manifest: a name any manifest names (even with a bad block) keeps the manifest's answer. `office` is DERIVED
    from the entry (a typed value is ignored); a malformed entry stays undeclared (None)."""
    out = dict(manifests or {})
    for n, p in (local.items() if isinstance(local, dict) else []):
        if not isinstance(n, str) or n in out:
            continue
        if not isinstance(p, dict):
            out[n] = None
            continue
        q = {k: v for k, v in p.items() if k != "office"}
        for k in PERMISSION_KEYS:
            if not isinstance(q.get(k), bool):
                q = None
                break
        if q is None:
            out[n] = None
            continue
        q["office"] = derive_office(q)
        out[n] = q if not valid(q) else None
    return out


def opens_tools(perms: dict) -> tuple:
    """The names whose call opens a local document (the lock starts): derived from the declarations."""
    return tuple(sorted(n for n, p in perms.items() if isinstance(p, dict) and p.get("opens_document")))


def _arg_matches(p: dict, args) -> bool:
    oa = p.get("office_args")
    if not oa:
        return True
    a = args if isinstance(args, dict) else {}
    v = a.get(oa["arg"])
    if v in (None, ""):
        for k, inferred in (oa.get("infer") or {}).items():
            if str(a.get(k) or "").strip():
                v = inferred
                break
    return str(v or "").strip().lower() in [str(x).lower() for x in oa["values"]]


def _say(tool: str, kind: str, where: str = "") -> str:
    if kind == PAUSE:
        return ("NOT DONE: %s goes outside this computer and is paused while documents are open in Office mode. Close the "
                "documents first, then ask again." % tool)
    if kind == NEEDS_YES:
        return ("NOT DONE: %s writes something, and Office mode needs the User's yes first while documents are open%s. "
                "Close the documents first, or ask the User." % (tool, (", and only inside " + where) if where else ""))
    if kind == REFUSE:
        return ("NOT DONE: %s has no declared permissions, so Office mode will not run it (it can be declared in the tools settings). Tell the User it is not allowed here." % tool)
    return ""


def decide(tool: str, mode: str, document_open: bool, who: str = "user", args=None, perms: dict | None = None,
           where: str = "") -> Decision:
    """The one decision. `perms` = the tool's permissions block, or None when it has none. `where` = a plain phrase naming the places a
    write may go (the Share, the open matter folder), from the tools pack's local settings; only used in the sentence."""
    name = str(tool or "")
    office = str(mode or "home").strip().lower() == "office"
    if not office:
        return Decision(ALLOW, "", "home" if perms else "home, undeclared")
    if not isinstance(perms, dict) or valid(perms):
        return Decision(REFUSE, _say(name or "this tool", REFUSE), "undeclared: add it to the tools settings")
    if not document_open:
        return Decision(ALLOW, "", "office, no document open")
    if str(who or "user").lower() != "user" and (perms.get("reads_local") or perms.get("opens_document")):
        return Decision(REFUSE, "NOT DONE: %s reads local files and only the User may use it." % name, "guest reads local")
    if not _arg_matches(perms, args):
        return Decision(ALLOW, "", "office, this call stays inside")
    val = perms["office"]
    if val == "paused_with_document":
        return Decision(PAUSE, _say(name, PAUSE), "calls_out")
    if val == "needs_yes":
        return Decision(NEEDS_YES, _say(name, NEEDS_YES, where), "writes_local, no place says yes")
    if val == "refused":
        return Decision(REFUSE, _say(name, REFUSE), "declared refused")
    return Decision(ALLOW, "", "declared allowed")
