"""blackboard tool (build 30, 2026-12-16): Crissa's spatial planning canvas on the open Black Wall.

Dark behind CRISSA_BLACKBOARD=1 (default 0). Identified User only (note_asker), Office-safe (zero outcalls).
Crissa writes structured zones/cards/nodes/arrows and holds the marker (circle/underline/strike/highlight/callout);
both Crissa and the User can drag objects on /blackboard. User drags/clicks flow back via prompt_note().
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .home import HOME, PACK_ROOT
from .local_docs import USER_LEVELS, cap_tool_output

NAME = "blackboard"
ENV = "CRISSA_BLACKBOARD"
MAX_RESULT_CHARS = 3000

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Use the interactive Blackboard canvas on the Black Wall for iterative planning, process flows, "
            "brainstorming, and aligning/correcting thoughts together. YOU write structured zones, cards, process "
            "nodes, and arrows, YOU have an animated on-canvas pointer (action=point with gesture='wiggle', 'circle', "
            "or 'tap') whose cursor glides across the board, wiggles, or orbits around the target box leaving a "
            "visible fading motion trail, and YOU hold the chalk marker (action=mark for persistent circles, "
            "underlines, strikes, highlights, callouts). "
            "While the Blackboard is open, your pointer tracks your speech automatically from box to box whenever "
            "you name the cards or zones on the board — quietly with no verbal mention most of the time — so you do "
            "not need to call action='point' repeatedly before speaking (calling it once per box before speaking delays "
            "your reply). Use action='point' at most once in a turn when you want an intentional spotlight/orbit "
            "(gesture='circle', 'wiggle', or 'tap') on a specific key box, pairing natural cues like "
            "'as you can see here...' or 'right here...'. "
            "Cursor movement and wiggles/orbits with the fading trail are usually enough for live narration; "
            "use action=mark (kind='circle', 'underline', etc.) only when you want a mark to stay persistently on the board. "
            "Both you and the User can drag any card/node/zone; any object the User drags or clicks appears in your "
            "prompt on the next turn. Use action=graduate to snapshot a settled blackboard into a clean HTML Artifact. "
            "Works only for the identified User."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["set", "add", "update", "move", "point", "mark", "unmark", "connect", "remove", "show", "graduate", "clear"],
                    "description": "What to do on the blackboard",
                },
                "gesture": {
                    "type": "string",
                    "enum": ["wiggle", "circle", "tap"],
                    "description": "For action=point: pointer gesture with a fading motion trail (wiggle cursor around target, orbit cursor around box perimeter to draw a transient attention circle, or glide and tap with ripple rings)",
                },
                "title": {"type": "string", "description": "Heading for the blackboard (set) or card/node title (add/update)"},
                "id": {"type": "string", "description": "Object, zone, arrow, or mark ID (for update/move/unmark/remove)"},
                "kind": {
                    "type": "string",
                    "description": "Object kind ('card', 'node', 'zone') for add, or marker kind ('circle', 'underline', 'strike', 'highlight', 'callout') for mark",
                },
                "label": {"type": "string", "description": "Label for a zone, node, or arrow"},
                "body": {"type": "string", "description": "Short detail text inside a card or node"},
                "text": {"type": "string", "description": "Handwritten-style margin note for mark: a few words"},
                "target": {"type": "string", "description": "Target object or zone ID for point/mark/unmark"},
                "zone": {"type": "string", "description": "Zone ID or label to place/move an object into"},
                "from": {"type": "string", "description": "Source object ID for connect"},
                "to": {"type": "string", "description": "Destination object ID for connect"},
                "style": {"type": "string", "enum": ["solid", "dashed"], "description": "Arrow style"},
                "status": {"type": "string", "enum": ["open", "active", "done", "risk", "cut"], "description": "Card/node status"},
                "color": {"type": "string", "enum": ["ember", "chalk", "mint", "coral", "sky"], "description": "Accent/chalk color"},
                "x": {"type": "number", "description": "Optional x coordinate (0..1200; auto-laid out if omitted)"},
                "y": {"type": "number", "description": "Optional y coordinate (0..720; auto-laid out if omitted)"},
                "zones": {"type": "array", "items": {"type": "object"}, "description": "List of zone objects for set/add"},
                "objects": {"type": "array", "items": {"type": "object"}, "description": "List of card/node objects for set/add"},
                "arrows": {"type": "array", "items": {"type": "object"}, "description": "List of arrow objects for set/add"},
                "marks": {"type": "array", "items": {"type": "object"}, "description": "List of chalk mark objects for set/add"},
            },
            "required": ["action"],
        },
    },
}
GLOSS = "blackboard (spatial dark canvas on the Black Wall: zones, draggable cards/nodes, arrows, animated pointer, and your chalk marker)"

_ASKER = {"level": None, "voice": False}
PENDING_UI: dict = {"action": None, "payload": None}


def _lib():
    lib = str(PACK_ROOT / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_blackboard
    return crissa_blackboard


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "on", "yes")


def shapes_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PAGE_SHAPES", "0")).strip().lower() in ("1", "true", "on", "yes")


def _tool_spec(env=None) -> dict:
    if not shapes_on(env):
        return TOOL
    f = dict(TOOL["function"])
    props = dict(f["parameters"]["properties"])
    props["action"] = {
        "type": "string",
        "enum": [
            "set", "add", "update", "move", "point", "mark", "unmark", "connect", "remove", "show",
            "graduate", "new_slide", "switch_slide", "delete_slide", "export_deck", "clear",
        ],
        "description": "What to do on the blackboard or 16:9 slide deck",
    }
    props["mode"] = {
        "type": "string",
        "enum": ["blackboard", "slide"],
        "description": "Canvas mode for set: 'blackboard' (free planning wall) or 'slide' (16:9 presentation slide deck)",
    }
    props["kind"] = {
        "type": "string",
        "description": (
            "Shape kind ('title', 'card', 'node', 'bullet', 'stat', 'callout', 'zone') for add, "
            "or marker kind ('circle', 'underline', 'strike', 'highlight', 'callout') for mark"
        ),
    }
    props["slides"] = {
        "type": "array",
        "items": {"type": "object"},
        "description": "For mode='slide' set: list of slide dicts ({title, objects, arrows, marks, notes})",
    }
    props["slide"] = {"type": "integer", "description": "1-based slide number for switch_slide or delete_slide"}
    props["notes"] = {"type": "string", "description": "Speaker notes for a slide"}
    props["filename"] = {"type": "string", "description": "Optional filename slug for action='export_deck' (.odp)"}
    f["description"] = (
        f["description"]
        + " Use mode='slide' (16:9) with shapes ('title', 'card', 'bullet', 'stat', 'callout', 'node') and "
          "new_slide/switch_slide to build a draggable slide deck together, and action='export_deck' to save a .odp file for LibreOffice Impress."
    )
    f["parameters"] = dict(f["parameters"], properties=props)
    return {"type": "function", "function": f}


def tools(env=None) -> list:
    return [_tool_spec(env)] if on(env) else []


def handles(name: str, env=None) -> bool:
    return on(env) and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def take_ui() -> dict:
    d = dict(PENDING_UI)
    PENDING_UI["action"] = None
    PENDING_UI["payload"] = None
    return d


def clear(*, home: Path | None = None) -> None:
    try:
        _lib().clear(home=home or Path(HOME))
    except Exception:  # noqa: BLE001
        pass


def note(*, home: Path | None = None) -> str:
    if not on():
        return ""
    try:
        return _lib().prompt_note(home=home or Path(HOME), consume_events=True)
    except Exception:  # noqa: BLE001
        return ""


def prompt_line(env=None) -> str:
    """Coached discretion line for HTML Artifacts, Blackboard, and Page Shapes (no rigid ban-lists)."""
    e = os.environ if env is None else env
    art = str(e.get("CRISSA_HTML_ARTIFACT", "0")).strip().lower() in ("1", "true", "on", "yes")
    bb = on(e)
    sh = shapes_on(e)
    shape_hint = (
        " You also have three page shapes: Letter (portrait), Reader (landscape two columns across half the Wall with "
        "a margin column for your summary and comments tied to places in the text), and Slide (16:9 draggable slide deck "
        "that exports to .odp for LibreOffice)."
        if sh else ""
    )
    bb_pointer = (
        " Present naturally with the pointer: while the Blackboard is open, your pointer tracks your speech "
        "automatically from box to box whenever you name the cards or zones on the board — quietly with no verbal "
        "mention most of the time — so do not call blackboard action='point' repeatedly before speaking (calling it "
        "once per box delays your reply). Use action='point' at most once in a turn for an intentional spotlight or "
        "orbit (gesture='circle', 'wiggle', or 'tap') on a specific key box, pairing natural cues like "
        "\"as you can see here...\" or \"right here...\". Cursor movement and wiggles/orbits with the fading trail "
        "are usually enough for live narration; use action='mark' (kind='circle', 'underline', etc.) only when "
        "you want a mark to stay persistently on the board."
    )
    if art and bb:
        return (
            "Visual discretion: prefer showing over reciting long typed lists. Use display(what='artifact', html=...) "
            "for structured lists, outlines, comparison tables, and clean summaries. When you and the User start "
            "brainstorming, mapping a process, or iteratively editing/aligning thoughts, move onto the blackboard "
            "tool (you write objects, hold the chalk marker, and have an animated on-canvas pointer via action='point' "
            "with gesture='wiggle' or 'circle'; both of you can drag objects)." + bb_pointer + shape_hint
        )
    if art:
        return (
            "Visual discretion: prefer display(what='artifact', html=...) over long spoken or typed lists whenever "
            "a structured HTML layout (tables, cards, outlines, SVG) makes the answer clearer." + shape_hint
        )
    if bb:
        return (
            "Visual discretion: when brainstorming, mapping a process, or iteratively reworking ideas with the User, "
            "use the blackboard tool (you write objects, hold the chalk marker, and have an animated on-canvas pointer "
            "via action='point' with gesture='wiggle' or 'circle'; both of you can drag objects)." + bb_pointer + shape_hint
        )
    return shape_hint.strip()


def _run_inner(name: str, args: dict, *, home: Path | None = None) -> str:
    if not _is_user():
        return "blackboard works only for the person who is identified here; nothing was changed."
    a = args if isinstance(args, dict) else {}
    act = str(a.get("action") or a.get("verb") or "").strip().lower()
    bb = _lib()
    h = home or Path(HOME)
    if act == "graduate":
        art_on = str(os.environ.get("CRISSA_HTML_ARTIFACT", "0")).strip().lower() in ("1", "true", "on", "yes")
        if not art_on:
            return "NOT DONE: HTML artifacts are off (set CRISSA_HTML_ARTIFACT=1 to graduate the blackboard to HTML)."
        title, safe_html = bb.graduate_to_html(home=h)
        PENDING_UI["action"] = "artifact"
        PENDING_UI["payload"] = {"title": title, "html": safe_html}
        return f"shown: graduated blackboard '{title}' to an HTML artifact ({len(safe_html)} chars)"
    if act == "export_deck":
        if not shapes_on():
            return "NOT DONE: slide deck export is off (set CRISSA_PAGE_SHAPES=1)."
        res = bb.export_deck(filename=str(a.get("filename") or ""), home=h)
        return (
            f"exported: {res['filename']} ({res['slides']} slide(s), {res['bytes']} bytes) "
            f"saved to {res['path']} (opens in LibreOffice Impress)"
        )
    if act in ("new_slide", "switch_slide", "delete_slide") or (act == "set" and str(a.get("mode") or "").lower() == "slide"):
        if not shapes_on():
            return "NOT DONE: slide mode is off (set CRISSA_PAGE_SHAPES=1)."
    st, msg = bb.apply_op(a, home=h)
    if act == "clear":
        PENDING_UI["action"] = "clear"
        PENDING_UI["payload"] = None
    else:
        PENDING_UI["action"] = "open"
        PENDING_UI["payload"] = {"title": st.get("title") or "Blackboard"}
    return msg


def run(name: str, args: dict, *, home: Path | None = None) -> str:
    PENDING_UI["action"] = None
    PENDING_UI["payload"] = None
    try:
        raw = _run_inner(name, args, home=home)
    except Exception as exc:  # noqa: BLE001
        raw = f"blackboard stopped: {exc}"
    return cap_tool_output(raw, MAX_RESULT_CHARS)
