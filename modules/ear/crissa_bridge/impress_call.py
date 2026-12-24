"""impress_drive tool (build 30 G3, 2026-12-17): Layer A visible LibreOffice Impress control + fast voice/human stop.

Dark behind CRISSA_DESKTOP_CONTROL=1 (default 0). Identified User only (note_asker), Office-allowed (Choice B:
loopback UNO only, zero outcalls, opens/saves strictly under <HOME>/outputs/).
Saying "Stop" or "Hands off", or touching the mouse or keyboard, immediately pauses control and hands Impress back.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import impress_drive as _drv
from .home import HOME
from .local_docs import USER_LEVELS, cap_tool_output

NAME = "impress_drive"
ENV = _drv.ENV
MAX_RESULT_CHARS = 3200

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Drive LibreOffice Impress live on screen over local loopback UNO (127.0.0.1). "
            "Open a .odp deck from outputs/ in a visible Impress window, read slide/shape state, switch slides "
            "(select_slide), add shapes (add_shape), move/resize shapes (move_shape), edit shape text (edit_text), "
            "and save strictly inside outputs/. Saying 'Stop' or 'Hands off', or any mouse/keyboard input from the User, "
            "immediately pauses your edits and hands Impress back until the User asks you to resume. "
            "Works only for the identified User; zero network outcalls."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["open", "state", "select_slide", "add_shape", "move_shape", "edit_text", "save", "resume", "stop", "close"],
                    "description": "Layer A Impress action to perform",
                },
                "filename": {"type": "string", "description": "Deck filename inside outputs/ (for open or save), ending .odp"},
                "create": {"type": "boolean", "description": "For open: create a blank 16:9 .odp deck in outputs/ if not found"},
                "slide": {"type": "integer", "description": "1-based slide number (for select_slide or add_shape)"},
                "kind": {
                    "type": "string",
                    "enum": list(_drv.VALID_SHAPE_KINDS),
                    "description": "Shape kind for add_shape: rect | round_rect | ellipse | text | callout",
                },
                "name": {"type": "string", "description": "Shape name (for add_shape, move_shape, edit_text)"},
                "shape_index": {"type": "integer", "description": "0-based shape index on active slide (for move_shape or edit_text)"},
                "x_cm": {"type": "number", "description": "Horizontal position in cm (0.2..24.5 on a 16:9 slide)"},
                "y_cm": {"type": "number", "description": "Vertical position in cm (0.2..13.5 on a 16:9 slide)"},
                "w_cm": {"type": "number", "description": "Width in cm (1.0..24.5)"},
                "h_cm": {"type": "number", "description": "Height in cm (0.8..13.5)"},
                "text": {"type": "string", "description": "Text inside the shape (for add_shape or edit_text)"},
                "fill_color": {"type": "string", "description": "Optional fill color (ember, chalk, mint, coral, sky, panel, dark, or #RRGGBB)"},
                "text_color": {"type": "string", "description": "Optional text color (ink, ember, chalk, mint, coral, sky, or #RRGGBB)"},
                "line_color": {"type": "string", "description": "Optional border color"},
            },
            "required": ["action"],
        },
    },
}
GLOSS = "impress_drive (drive LibreOffice Impress live on screen via loopback UNO: open, select_slide, add_shape, move_shape, edit_text, save)"

# Fast voice stop: "Stop", "Hands off", "Let go", "Cancel", "Abort", "Pause" (short utterance, no negation).
_STOP_RE = re.compile(
    r"\b(?:stop(?:\s+(?:driving|editing|impress|now|it|that))?|hands\s+off|let\s+go|cancel|abort|pause(?:\s+impress)?|my\s+turn)\b",
    re.I,
)
_NEG_STOP_RE = re.compile(r"\b(?:don'?t|do\s+not|never)\s+(?:\w+\s+){0,2}(?:stop|pause|cancel|let\s+go)\b", re.I)
STOP_MAX_WORDS = 10
STOP_LINE = "Hands off — Impress is yours."

_ASKER = {"level": None, "voice": False}
_SESSION: _drv.ImpressSession | None = None


def on(env=None) -> bool:
    return _drv.on(env)


def tools(env=None) -> list:
    return [TOOL] if on(env) else []


def handles(name: str, env=None) -> bool:
    return on(env) and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def get_session(*, home: Path | None = None, create: bool = True) -> _drv.ImpressSession | None:
    global _SESSION
    if _SESSION is None and create:
        _SESSION = _drv.ImpressSession(home=home or Path(HOME))
    return _SESSION


def set_session(sess: _drv.ImpressSession | None) -> None:
    """Replace active session (primarily for tests injecting an Xvfb or mock UNO backend)."""
    global _SESSION
    _SESSION = sess


def active() -> bool:
    return on() and _SESSION is not None and _SESSION.active


def stop_heard(text: str, env=None) -> bool:
    """True when the User utters a short fast-stop command ('Stop', 'Hands off', 'Let go', 'Cancel') while driving."""
    if not on(env):
        return False
    t = " ".join(str(text or "").split())
    if not t or len(t.split()) > STOP_MAX_WORDS:
        return False
    if _NEG_STOP_RE.search(t):
        return False
    return bool(_STOP_RE.search(t))


def pause_from_voice(text: str = "Stop") -> tuple[bool, str]:
    """Immediate ear-bridge fast-stop hook: pauses active Impress control without waiting for the LLM."""
    sess = _SESSION
    if sess is None or not sess.active or sess.paused:
        return False, ""                # already paused: the Stop belongs to a reading or a turn, not to Impress
    sess.pause(f"voice: {' '.join(str(text or 'stop').split())[:40]}")
    return True, STOP_LINE


def note() -> str:
    """Compact status note for Crissa's prompt when an Impress deck is open."""
    if not active():
        return ""
    sess = _SESSION
    assert sess is not None
    fname = sess.deck_path.name if sess.deck_path else "deck.odp"
    if sess.paused:
        return f"Impress open ({fname}) — PAUSED ({sess.pause_reason}); wait for the User to ask you to resume before editing."
    return f"Impress open ({fname}) on loopback UNO port {sess.port} — active."


def _fmt_state(res: dict) -> str:
    if not res.get("ok"):
        if res.get("paused"):
            return str(res.get("error") or "PAUSED: control handed back to the User.")
        return "NOT DONE: " + str(res.get("error") or "Impress action failed")
    st = res.get("state") or {}
    shapes = st.get("shapes") or []
    lines = [
        f"impress ok: {res.get('file') or 'deck'} — slide {st.get('active_slide', '?')}/{st.get('slide_count', '?')} "
        f"({'PAUSED: ' + str(res.get('pause_reason') or '') if res.get('paused') else 'active'}, {len(shapes)} shape(s))"
    ]
    for sh in shapes[:20]:
        txt = " ".join(str(sh.get("text") or "").split())[:70]
        lines.append(
            f"  [{sh.get('index')}] {sh.get('name') or sh.get('kind')} "
            f"@({sh.get('x_cm')},{sh.get('y_cm')} cm {sh.get('w_cm')}x{sh.get('h_cm')})"
            + (f": {txt}" if txt else "")
        )
    if res.get("saved"):
        lines.append(f"saved: {res.get('file')}")
    return "\n".join(lines)


def _run_inner(name: str, args: dict, *, home: Path | None = None) -> str:
    if not _is_user():
        return "impress_drive works only for the person who is identified here; nothing was changed."
    a = args if isinstance(args, dict) else {}
    act = str(a.get("action") or "").strip().lower()
    sess = get_session(home=home, create=True)
    assert sess is not None
    if act == "open":
        res = sess.open(str(a.get("filename") or ""), create_if_missing=bool(a.get("create")))
        return _fmt_state(res)
    if act == "state":
        return _fmt_state(sess.state())
    if act == "select_slide":
        return _fmt_state(sess.select_slide(int(a.get("slide") or 1)))
    if act == "add_shape":
        res = sess.add_shape(
            kind=str(a.get("kind") or "rect"),
            x_cm=float(a.get("x_cm", 2.0)),
            y_cm=float(a.get("y_cm", 3.0)),
            w_cm=float(a.get("w_cm", 6.5)),
            h_cm=float(a.get("h_cm", 2.8)),
            text=str(a.get("text") or ""),
            name=str(a.get("name") or ""),
            fill_color=str(a.get("fill_color") or ""),
            text_color=str(a.get("text_color") or ""),
            line_color=str(a.get("line_color") or ""),
            slide=int(a["slide"]) if a.get("slide") is not None else None,
        )
        return _fmt_state(res)
    if act == "move_shape":
        res = sess.move_shape(
            name=str(a.get("name") or ""),
            shape_index=int(a["shape_index"]) if a.get("shape_index") is not None else None,
            x_cm=float(a["x_cm"]) if a.get("x_cm") is not None else None,
            y_cm=float(a["y_cm"]) if a.get("y_cm") is not None else None,
            w_cm=float(a["w_cm"]) if a.get("w_cm") is not None else None,
            h_cm=float(a["h_cm"]) if a.get("h_cm") is not None else None,
        )
        return _fmt_state(res)
    if act == "edit_text":
        res = sess.edit_text(
            text=str(a.get("text") or ""),
            name=str(a.get("name") or ""),
            shape_index=int(a["shape_index"]) if a.get("shape_index") is not None else None,
            text_color=str(a.get("text_color") or ""),
        )
        return _fmt_state(res)
    if act == "save":
        return _fmt_state(sess.save(str(a.get("filename") or "")))
    if act == "stop":
        r = sess.pause("paused by tool call")
        return f"paused: Impress handed back to the User ({r.get('reason')})"
    if act == "resume":
        r = sess.resume()
        return "resumed: Impress control active" if r.get("ok") else ("NOT DONE: " + str(r.get("error") or ""))
    if act == "close":
        sess.close()
        return "closed: Impress session ended"
    return "NOT DONE: action must be one of open, state, select_slide, add_shape, move_shape, edit_text, save, resume, stop, close"


def run(name: str, args: dict, *, home: Path | None = None) -> str:
    try:
        raw = _run_inner(name, args, home=home)
    except Exception as exc:  # noqa: BLE001
        raw = f"NOT DONE: {exc}"
    return cap_tool_output(raw, MAX_RESULT_CHARS)
