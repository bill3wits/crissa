"""THE SECURE ROOM ON THE SCREEN (b30 12-17, RULE 1 of two; the User's words ~09:3x-09:4x: "Make her request room Secure to use
display secure doc. Then anyone walks in it obscures screen"; "if Office wants to relieve the care then Double Secure").

A document card marked `doc_secure` (the bridge marks one of the User's own documents, tool_gate_call.mark_secure) shows its text
only while the room is Secure (Secure or Double Secure: the lamp is sage). When the room stops being Secure (someone came in at the
door), the card's TEXT is withheld where it is served (the player's /v1/screen, the feed's /v1/doc), so no page ever receives it:
the sheet shows the hidden line instead and gets the text back by itself when the room is Secure again. Double Secure is held by the
password and never drops on a face, so under it nothing is ever hidden.

An OFFICE rule (his 12-17 ~09:3x; lib/crissa_privacy_mode.rules): in Home nothing is ever hidden (rule_on()).
Switch CRISSA_SECURE_ROOM_DOCS: report (the default: the text stays, would_hide() says it would go) | 1 | 0. No network."""
from __future__ import annotations

import os

HIDDEN_TITLE = "Hidden: not a Secure room"
HIDDEN_TEXT = ("Hidden: not a Secure room.\n\nThis document comes back on the screen when the room is Secure again "
               "(the Secure key).")
TEXT_KEYS = ("doc", "notes", "blocks", "contents", "reading", "summary", "comments")   # every key that carries its words


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_SECURE_ROOM_DOCS", "report")).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"


def rule_on(home=None, env=None) -> bool:
    """The Privacy row says Office (the Secure room rule is on). The privacy switch off = Home = False. Unreadable = True."""
    try:
        import crissa_privacy_mode as P
        return bool(P.rules(home, env).get("secure_room"))
    except Exception:  # noqa: BLE001
        return True


def is_secure_card(view: dict) -> bool:
    v = view if isinstance(view, dict) else {}
    return str(v.get("doc_secure") or "").strip().lower() in ("1", "true", "yes", "on")


def would_hide(view: dict, room_secure: bool, office: bool = True) -> bool:
    """A marked document is up, the Office rule is on, and the room is not Secure."""
    v = view if isinstance(view, dict) else {}
    return bool(office and is_secure_card(v) and (v.get("doc") or v.get("notes")) and not room_secure)


def hidden(view: dict, room_secure: bool, env=None, office: bool = True) -> dict:
    """The view as served: the text withheld when it must be (mode on, Office), else the view unchanged."""
    if mode(env) != "on" or not would_hide(view, room_secure, office):
        return view
    out = {k: v for k, v in view.items() if k not in TEXT_KEYS}
    out.update(doc=HIDDEN_TEXT, doc_title=HIDDEN_TITLE, title=HIDDEN_TITLE, hidden=True, follow=False)
    return out


class Watch:
    """One log row per change of 'would hide' (report and on alike), never one per poll."""

    def __init__(self):
        self.last = None

    def changed(self, now_hidden: bool) -> bool:
        if now_hidden == self.last:
            return False
        first = self.last is None
        self.last = now_hidden
        return not (first and not now_hidden)
