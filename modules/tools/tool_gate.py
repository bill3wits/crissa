"""The tools pack's Office gate (build 29, 12-14): ONE pure decision, read from each tool's own declaration.

Every manifest (modules/tools/<id>/tool.json) carries a `permissions` block:
    reads_local, writes_local, calls_out, calls_local_service, shows, spends   each true / false
    writes_confined   (optional) the tool writes only inside its one output folder, never elsewhere
    opens_document    (optional) a call opens a local document (the lock starts); `opens_when` = the argument that makes it so
    lock_on_read      (optional; build 31) when a tool that hands local text to the brain starts the Office lock: call (the default
                      for every tool with reads_local or opens_document, and for a tool nobody declared) | own_text (the tool
                      itself starts it when its result carries the User's own text: recall, read_source) | never (names only)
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
FRESH FACE FOR EXPORTS (b30 12-17, his rulings ~09:0x-09:5x, two rules: "speech and display are types of exports that need
secure room" = RULE 1, the bridge's (the Secure room); "a document or file leaving the machine needs a fresh face, the room
ignored" = RULE 2, here; "her ordinary talk, tools and desktop control are free"; "the normal cases of exports need the FF each
export or list of approvals maybe good too if many"):
    export_face       what a call needs before it runs: fresh | with_document | none
                      (DERIVED from the rest by derive_export_face(); a test holds that the written value equals the derived one)
                        fresh          sends a file off this machine (sends_file): ALWAYS a fresh face (no tool does yet)
                        with_document  calls out: a fresh face while a local document is open (its words could leave with the call)
                        none           nothing of his leaves this machine (writes, deletes, desktop control: free)
    sends_file        (optional) the call sends a file or a document off this machine (an email, an upload, a send)
    export_face_args  (optional) like office_args; when absent, office_args (if any) narrows the check the same way
decide_export(tool, perms, args, document_open, fresh_face, listed) -> Decision(allow | needs_face, sentence, why). Secure, Double
Secure and grace never count; `listed` = this very call is on a list one fresh face approved (EXPORT LISTS, tool_gate_call).
Pure: no files, no network, no bridge import. The bridge's adapter (crissa_bridge/tool_gate_call.py) reads the mode and the manifests.
A local / added tool is declared in the tools pack's local settings under `tool_permissions` (merge_local; manifests first, never loosened, `office` derived).
The places (Vault / Share / matter folder) and who holds the yes are read from the tools pack's local settings by the bridge's adapter
(tool_gate_call.places(), over the file skill's settings reader) and passed in as `where`; this module stays pure.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import NamedTuple

PERMISSION_KEYS = ("reads_local", "writes_local", "calls_out", "calls_local_service", "shows", "spends")
OFFICE_VALUES = ("allowed", "paused_with_document", "needs_yes", "refused")
GATE_ENV = "CRISSA_TOOL_GATE"            # report | undeclared | enforce | off ; kit default report
GATE_MODES = ("report", "undeclared", "enforce", "off")
# (b30 T9) `undeclared`: in Office, ONLY a tool with no valid declaration is refused and not offered (fail closed); every other decision
# (pause, needs a yes, a guest reading files) stays report-only. The narrow step between report and enforce.
UNDECLARED_WHY = ("undeclared: add it to the tools settings",)
ALLOW, PAUSE, NEEDS_YES, REFUSE = "allow", "pause", "needs_yes", "refuse"
NEEDS_FACE = "needs_face"
EXPORT_FACE_VALUES = ("fresh", "with_document", "none")
EXPORT_ENV = "CRISSA_EXPORT_FRESH_FACE"   # report (default) | 1 | 0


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
    if p.get("calls_out") or p.get("senses_room"):
        return "paused_with_document"
    if p.get("writes_local") and not p.get("writes_confined"):
        return "needs_yes"
    return "allowed"


def derive_export_face(p: dict) -> str:
    """What a call needs before it runs, from the declaration alone (see the module's FRESH FACE FOR EXPORTS)."""
    if p.get("delegates"):
        return "none"
    if p.get("sends_file"):
        return "fresh"
    if p.get("calls_out"):
        return "with_document"
    return "none"


def export_mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(EXPORT_ENV, "report")).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"


# AN APPROVAL NAMES ITS RISK (build 31, 12-25, the User's sitting item 37). A manifest may carry `approves_for_person: true`: the
# call clears, approves or confirms ON A PERSON'S BEHALF (its own description says so; no tool name is listed in code). Such a call
# needs THIS TURN's own proof of the person (the turn's voice matched as the User's, or a fresh look at the User's face), not the
# Secure hold or an open session alone: an echo, a television or a visitor heard while Secure is held must not approve.
# CRISSA_APPROVAL_NAMES_RISK = report | 1 | 0 (code default 0; the kit ships report): report writes a row <home>/logs/tool-gate-report.jsonl
# {check: approval_voice, would: refuse} and the call goes; 1 refuses with a sentence; 0 does nothing.
APPROVES_KEY = "approves_for_person"
APPROVAL_ENV = "CRISSA_APPROVAL_NAMES_RISK"


def approval_mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(APPROVAL_ENV, "0")).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "report" if v == "report" else "off"


def approves_for_person(perms) -> bool:
    """The tool's own declaration says the call approves, clears or confirms on a person's behalf."""
    return bool(isinstance(perms, dict) and perms.get(APPROVES_KEY) is True)


LOCAL_SHOW_ENV = "CRISSA_EXPORT_LOCAL_SHOW"   # 1 (default) | 0: showing what is made or held on this machine, on the User's own screen, is no export


def local_show_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(LOCAL_SHOW_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


_OUT_TAG = re.compile(r"<\s*(?:iframe|object|embed|applet|base|link|script|frame|frameset|form)\b", re.I)
_OUT_META = re.compile(r"<\s*meta\b[^>]*http-equiv\s*=\s*[\"']?refresh", re.I)
_OUT_IMPORT = re.compile(r"@import\b", re.I)
_OUT_SCHEME = re.compile(r"(?:https?|ftp|wss?)\s*:\s*//\s*([^\s/\"'<>)?#]*)", re.I)
_OUT_PROTO_REL = re.compile(r"""(?:\b(?:src|href|action|poster|srcset|data|formaction|xlink:href)\s*=|url\(|@import)\s*["']?\s*//""", re.I)
_LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]", "::1")


def _local_host(host: str) -> bool:
    h = str(host or "").strip().lower()
    if "@" in h:
        h = h.rsplit("@", 1)[1]
    if h.startswith("[") and "]" in h:
        h = h[:h.index("]") + 1]
    elif h.count(":") == 1:
        h = h.split(":", 1)[0]
    return h in _LOCAL_HOSTS


def html_points_outside(html) -> bool:
    """True when the page could load or link anything outside this computer. Unreadable or unsure = True (the check stays)."""
    if not isinstance(html, str) or not html.strip():
        return True
    if _OUT_TAG.search(html) or _OUT_META.search(html) or _OUT_IMPORT.search(html) or _OUT_PROTO_REL.search(html):
        return True
    for m in _OUT_SCHEME.finditer(html):
        if not _local_host(m.group(1)):
            return True
    return False


def local_address(url, home=None, kit=None) -> bool:
    """True for an address that is this machine: 127.0.0.1, localhost, ::1, or a file under the User's home or the kit's own pages."""
    u = str(url or "").strip()
    if not u:
        return False
    try:
        from urllib.parse import urlparse, unquote
        pr = urlparse(u)
        if pr.scheme.lower() in ("http", "https"):
            return _local_host(pr.netloc)
        if pr.scheme.lower() == "file":
            if pr.netloc and pr.netloc.lower() != "localhost":
                return False
            roots = [os.path.realpath(r) for r in (home or os.path.expanduser("~"), kit) if r]
            path = os.path.realpath(unquote(pr.path))
            return any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots)
    except Exception:  # noqa: BLE001
        return False
    return False


def local_show(tool: str, args, env=None, kit=None) -> bool:
    """A display call that only puts something made or held on this machine on the User's own screen: what=artifact with html that
    points nowhere outside, or what=page at a local address. what=lookup (a search) never. Switch off / unsure = False."""
    if str(tool or "") != "display" or not local_show_on(env) or not isinstance(args, dict):
        return False
    what = str(args.get("what") or "").strip().lower()
    if not what:
        for k, inferred in (("html", "artifact"), ("url", "page"), ("query", "lookup")):
            if str(args.get(k) or "").strip():
                what = inferred
                break
    if what == "artifact":
        return not html_points_outside(args.get("html"))
    if what == "page":
        return local_address(args.get("url"), kit=kit)
    return False


def _export_args_match(p: dict, args) -> bool:
    ea = p.get("export_face_args") or p.get("office_args")
    return _arg_matches({"office_args": ea}, args) if ea else True


def decide_export(tool: str, perms, args=None, document_open: bool = False, fresh_face: bool = False,
                  listed: bool = False, no_camera_road: str = "", no_camera_mode: str = "") -> Decision:
    """The export decision for one call. `fresh_face` = a LIVE face lock of the User newer than the off-camera hold (never grace,
    never a look in flight, never Secure: document exports ignore the room). `listed` = on an approved export list.
    (12-27, S86, CRISSA_EXPORT_NO_CAMERA) Only where no camera answers: `no_camera_road` ('password' | 'voice') = the proof that was
    given, which lets the call go; `no_camera_mode` ('password' | 'voice') = the road that is acting, which words the refusal
    when no proof was given. Both empty = the decision as it always was."""
    name = str(tool or "")
    if not isinstance(perms, dict):
        return Decision(ALLOW, "", "undeclared (the Office gate decides)")
    need = perms.get("export_face") or derive_export_face(perms)
    if need == "none" or not _export_args_match(perms, args):
        return Decision(ALLOW, "", "no export")
    if need == "with_document" and not document_open:
        return Decision(ALLOW, "", "calls out, no document open")
    if fresh_face:
        return Decision(ALLOW, "", "fresh face")
    if listed:
        return Decision(ALLOW, "", "on an approved list")
    if no_camera_road:
        return Decision(ALLOW, "", "no camera: " + ("login password proof" if no_camera_road == "password" else "voice only"))
    if no_camera_mode in ("password", "voice"):
        try:
            import crissa_export_no_camera as _nc
            ask = _nc.ASK_PASSWORD if no_camera_mode == "password" else _nc.ASK_VOICE
        except ImportError:
            ask = ""
        if ask:
            return Decision(NEEDS_FACE, ask % name, "export: %s (no camera: %s)" % (need, no_camera_mode))
    return Decision(NEEDS_FACE, "NOT DONE: %s needs a fresh look at the User's face first (a document or file leaving this computer "
                    "does, every time). The camera is turning to the User now: ask the User to look at it, then ask again." % name,
                    "export: " + need)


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
    ef = p.get("export_face")
    if ef is not None and ef != derive_export_face(p):
        return "permissions.export_face is %r but the declaration derives %r" % (ef, derive_export_face(p))
    ea = p.get("export_face_args")
    if ea is not None and not (isinstance(ea, dict) and isinstance(ea.get("arg"), str) and isinstance(ea.get("values"), list)):
        return "permissions.export_face_args must be {arg, values[, infer]}"
    if p.get(APPROVES_KEY) is not None and not isinstance(p.get(APPROVES_KEY), bool):
        return "permissions.%s must be true or false" % APPROVES_KEY
    if p.get("senses_room") is not None and not isinstance(p.get("senses_room"), bool):
        return "permissions.senses_room must be true or false"
    lr = p.get("lock_on_read")
    if lr is not None and lr not in LOCK_ON_READ_VALUES:
        return "permissions.lock_on_read must be one of %s" % ", ".join(LOCK_ON_READ_VALUES)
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
        q["export_face"] = derive_export_face(q)
        out[n] = q if not valid(q) else None
    return out


LOCK_ON_READ_VALUES = ("call", "own_text", "never")


def lock_on_read(p) -> str:
    """(build 31) When a call of this tool starts the Office lock because it hands local text to the brain, from its declaration
    alone: 'call' | 'own_text' | 'never', or '' for a tool that reads nothing local. A tool with no declaration is 'call' (in
    Office what it reads cannot be known). A text procedure (delegates) is '': the tools it names carry the rule."""
    if not isinstance(p, dict):
        return "call"
    if p.get("delegates"):
        return ""
    if not (p.get("reads_local") or p.get("opens_document")):
        return ""
    v = p.get("lock_on_read")
    return v if v in LOCK_ON_READ_VALUES else "call"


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
        if perms.get("senses_room") and not perms.get("calls_out"):
            return Decision(
                PAUSE,
                "NOT DONE: %s is paused while documents are open in Office mode. Close the documents first, then ask again." % name,
                "senses_room",
            )
        return Decision(PAUSE, _say(name, PAUSE), "calls_out")
    if val == "needs_yes":
        return Decision(NEEDS_YES, _say(name, NEEDS_YES, where), "writes_local, no place says yes")
    if val == "refused":
        return Decision(REFUSE, _say(name, REFUSE), "declared refused")
    return Decision(ALLOW, "", "declared allowed")
