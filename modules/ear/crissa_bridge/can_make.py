"""One generated line in her prompt: what she can make, from her live tool list and switches (build 30, 12-16).

WHY: 12-16 13:03 she said she could not create a source document, then found she could write a file, and her skills
list (written steps) did not say what her tools can make. The line is built at prompt time from this turn's own tool
names, each tool's manifest switch (modules/tools/<tool>/tool.json) and the review switches, so it follows a flip and
never goes stale. It names no document text, so it is the same in Office mode.

Switch CRISSA_CAN_MAKE_LINE (unset = on; 0 = nothing added, her turn as before)."""
from __future__ import annotations

import json
import os

from .home import PACK_ROOT

ENV = "CRISSA_CAN_MAKE_LINE"
HEAD = " What you can make: "
ANSWER = (" Asked what you can make or do, answer from this line. Templates are files in your documents folder: list_documents shows them, "
          "and fill_template with inspect_only lists a template's fields.")
CAP = 1800           # (b32) 640 -> 1800 so every enabled tool fits in full without truncation
_TOOLS_DIR = PACK_ROOT / "modules" / "tools"
_OFF = ("0", "off", "false", "no", "")

def _template_kinds() -> str:
    """The template types fill_template really takes, read from the tool itself (12-18: the line said .xlsx only)."""
    try:
        from .template_fill import TEMPLATE_EXT
        want = [e for e in TEMPLATE_EXT if e not in (".htm", ".tsv")]
        want.sort(key=lambda e: (0 if e == ".xlsx" else 1 if e == ".docx" else 2, TEMPLATE_EXT.index(e)))
        return "/".join(want)
    except Exception:  # noqa: BLE001
        return ".xlsx/.docx"


# (what it makes, the tool, an extra switch (env, default) the output also needs, what the judge does)
KINDS = (
    ("a filled %s template (DRAFT until the judge CHECKS it)", "fill_template", None),
    ("a PDF copy of a CHECKED file", "review_deliverable", ("CRISSA_REVIEW_PDF_EXPORT", "0")),
    ("a new text file", "write_file", None),
    ("an INVENTED practice deal (Home only)", "make_practice_deal", None),
    ("an exact calculation", "calculate", None),
    ("a page on the sheet", "display", None),
    ("background jobs", "start_background_job", None),
    ("a compare-and-recommend memo of two deals (a DRAFT job)", "start_background_job", ("CRISSA_JOB_COMPARE", "1")),
    ("an interactive whiteboard / planning canvas (plus 16:9 slides, HTML artifact, or .odp export)", "blackboard", None),
    ("a shared numbered checklist board", "board", None),
    ("a live LibreOffice Impress .odp deck on screen", "impress_drive", None),
    ("a local image or short video on the Render page", "render", None),
    ("a creative brief filed in the Render page inbox", "creative", None),
    ("a project folder with README, PLAN, and AGENT notes", "project", None),
    ("a new local folder", "make_folder", None),
    ("an email draft in Drafts (nothing is sent by this tool)", "mail_draft", None),
    ("briefs, drafts, and a morning page from the Desk tray", "desk", None),
    ("a live room camera check or frame burst", "look", None),
    ("an Ops or Crew brain lane flag adjustment", "adjust_brain_lane", None),
    ("a local model registry update", "model_registry", None),
    ("a proposed switch configuration change", "propose_config_change", None),
)
NONE_LINE = " No tool writes a new PDF or Word source document of a real deal."


def on(env=None) -> bool:
    e = os.environ if env is None else env
    raw = e.get(ENV)
    if raw is None or str(raw).strip() == "":
        return True
    return str(raw).strip().lower() not in _OFF


_PROVIDES_SWITCH_CACHE: dict[str, tuple[str, str]] | None = None


def _provides_switches() -> dict[str, tuple[str, str]]:
    """Map every `provides` tool name across modules/tools/*/tool.json to its (env, default)."""
    global _PROVIDES_SWITCH_CACHE
    if _PROVIDES_SWITCH_CACHE is not None:
        return _PROVIDES_SWITCH_CACHE
    out: dict[str, tuple[str, str]] = {}
    try:
        for p in sorted(_TOOLS_DIR.glob("*/tool.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                s = d.get("switch") or {}
                sw = (str(s.get("env") or ""), str(s.get("default") or "on"))
                for name in d.get("provides") or ():
                    if name:
                        out[str(name)] = sw
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    _PROVIDES_SWITCH_CACHE = out
    return out


def _manifest_switch(tool: str) -> tuple:
    """(env name, default) from the tool's own manifest (or a matching `provides` entry), or ('', 'on')."""
    try:
        d = json.loads((_TOOLS_DIR / tool / "tool.json").read_text(encoding="utf-8"))
        s = d.get("switch") or {}
        return str(s.get("env") or ""), str(s.get("default") or "on")
    except Exception:  # noqa: BLE001
        return _provides_switches().get(str(tool or ""), ("", "on"))


def _flag(env, name: str, default: str) -> bool:
    raw = env.get(name)
    raw = default if raw is None or str(raw).strip() == "" else raw
    return str(raw).strip().lower() not in _OFF


def _yes_tools() -> set:
    """Tools whose Office permission is 'needs_yes' (read from the gate's manifests; none when unreadable)."""
    try:
        from . import tool_gate_call
        mode = tool_gate_call.state()[0]
        if mode != "office":
            return set()
        return {n for n, p in tool_gate_call.permissions().items() if (p or {}).get("office") == "needs_yes"}
    except Exception:  # noqa: BLE001
        return set()


def _states(tool_names, env, yes) -> list:
    have = set(str(n) for n in (tool_names or ()) if n)
    out = []
    for label, tool, extra in KINDS:
        if "%s" in label:
            label = label % _template_kinds()
        sw, dflt = _manifest_switch(tool)
        if extra and not _flag(env, extra[0], extra[1]):
            out.append((label, tool, "off: switch %s" % extra[0]))
        elif tool in have and tool in yes:
            out.append((label, tool, "needs the User's yes"))
        elif tool in have:
            out.append((label, tool, "on"))
        elif sw and not _flag(env, sw, dflt):
            out.append((label, tool, "off: switch %s" % sw))
        else:
            out.append((label, tool, "not available this turn"))
    return out


def _jobs_note() -> str:
    try:
        from . import job_queue
        k = [str(x) for x in job_queue.kinds()]
        return " (kinds: %s)" % ", ".join(k[:4]) if k else ""
    except Exception:  # noqa: BLE001
        return ""


def line(tool_names, env=None, yes=None) -> str:
    """The line for this turn; '' when the switch is off. `tool_names` = the tool names this turn offers."""
    if not on(env):
        return ""
    e = os.environ if env is None else env
    st = _states(tool_names, e, _yes_tools() if yes is None else set(yes))
    full = "; ".join("%s (%s, %s)" % (l, t, s) for l, t, s in st)
    short = "; ".join("%s (%s)" % (l, s if s != "on" else "on") for l, t, s in st)
    body = HEAD + full + "." + NONE_LINE
    if len(body) > CAP:
        body = HEAD + short + "." + NONE_LINE
    if len(body) > CAP:
        body = body[:CAP - 1].rsplit(";", 1)[0] + "."
    return body + ANSWER
