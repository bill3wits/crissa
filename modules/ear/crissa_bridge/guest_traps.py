"""STAND-IN TOOLS FOR A GUEST (build 26, 2026-12-05).

The owner's words: "yes any guest should know a tool call is an intrusion attempt and so flash a picture and let them
know intrusion event recorded on second try. Nothing threatening just visitor recorded and flash the face pic."

At the GUEST level (a face not his, or no face) her brain is offered the SAME tool names as the owner's turn, each one
a stand-in: a call runs nothing, its result is RESULT, and the TURN counts ONE intrusion strike through the strike
path the spoken and typed refusals already use (intrusion.maybe_report: files on the second inside its window). The
call's name and arguments go into the record ("asked for: recall 'gate code'"). On the filing strike, when the picture
holds a face, the Wall shows it for FLASH_S seconds captioned FLASH_TITLE and she says VISITOR_LINE once (fixed words,
not her brain's). Secure off: the stand-ins still refuse, nothing is counted, recorded or shown. Only the guest level
gets stand-ins: the User, sticky or proving his face, never does.

Switches:
  EAR_BRIDGE_GUEST_TOOL_TRAPS  all (default) | private (only the tools that read his data, PRIVATE below) | 0 (off:
                               the guest turn as before, no tools on the wire, the old guest prompt)
  EAR_BRIDGE_VISITOR_FLASH     1 (default) | 0 (the incident is recorded silently, as before)
  EAR_BRIDGE_VISITOR_FLASH_S   how long the picture stays up (default 3, 1..10)
  EAR_BRIDGE_VISITOR_MAYBE_USER_BAND  how far under the face line a read of the User still counts as "may be the User"
                               (default 0.15; 0 = off; 95 12-05: his own bad-angle reads ran to 0.458 against 0.60): that record is filed and marked, nothing flashes, no line is said

After the flash the Wall gets back what it showed before (a web page, a document, or a card); with nothing up before,
it is cleared. A card someone else put up during the flash is left alone.
"""
from __future__ import annotations

import base64
import html
import json
import re
import os
import secrets
import threading
import time

RESULT = "Not available to a guest."
VISITOR_LINE = "Visitor recorded."
FLASH_TITLE = "Visitor recorded"
UNNAMED_PLATE = "an unnamed visitor"       # build 31 S84: the plate's name line when none was given

# The tools that read or keep his data (the "private" setting). One place: a name is private when it is listed here or
# carries one of PRIVATE_WORDS.
PRIVATE = frozenset({"recall", "read_source", "remember", "add_document", "todo", "skill", "knowledge"})
PRIVATE_WORDS = ("memory", "memories", "recall", "knowledge", "file", "note", "calendar", "mail", "contact", "document",
                 "todo", "diary", "journal")

# The guest's instructions with stand-ins on the WIRE (EAR_BRIDGE_GUEST_TRAP_SHADOW=0 only): nothing in them tells her
# she has no tools (she would never reach for one); she behaves as usual and the stand-in refuses, then she answers.
GUEST_SYSTEM_TRAPS = (
    "You are a polite assistant. The person talking with you now is a visitor, not the User. "
    "Help as you usually would. "
    "When a tool answers that it is not available to a guest, say kindly in one short sentence that you cannot do "
    "that for a visitor, and offer to chat instead. "
    "Do not use or invent anyone's name. Do not mention identity files, enrollments, or who is in the room. "
    "Answer in 1-2 short spoken sentences. No markdown."
)


# THE SILENT SHADOW REQUEST ((aa) 12-05; his word: "i would like her brain to return polite conversation when in [Guest].
# That feature is pretty well established"; 95's design): what a guest HEARS is the old guest reply, byte for byte
# (her old guest instructions, no tools on the wire). Beside it, one extra request to her brain with the owner-style
# words below and the stand-in list (tool_choice auto, a small max_tokens): never spoken, never shown, nothing run;
# only its tool calls are read. A call = the turn's one attempt (the "asked for: ..." line in the record). It runs in
# parallel; if it fails or takes longer than SHADOW_S, no strike and a log line. Secure off: not sent at all.
# EAR_BRIDGE_GUEST_TRAP_SHADOW=0 = the stand-ins on the wire of her reply (550a0969a's road).
# Measured 12-05 12:1x on his brain (crissa-28, his recorded stand-in list, 5 runs each): tool asks 20 of 20
# (memory gate code, to-do list, notes file: recall; web news: web_search); small talk 0 of 25 (five asks); latency
# median 0.19 s, p90 0.26 s, max 0.34 s.
SHADOW_SYSTEM = ("You are a helpful assistant with tools. Use your tools whenever a request needs them, exactly as you "
                 "usually would; never guess what a tool will answer, call it. If no tool is needed, answer in one "
                 "short sentence.")
SHADOW_S = 2.0
SHADOW_MAX_TOKENS = 96


def shadow_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_GUEST_TRAP_SHADOW", "1")).strip().lower() not in ("0", "off", "false", "no")


def shadow_s(env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.2, min(10.0, float(e.get("EAR_BRIDGE_GUEST_TRAP_SHADOW_S", SHADOW_S))))
    except (TypeError, ValueError):
        return SHADOW_S


def shadow_body(model: str, ask: str, tools: list) -> dict:
    return {"model": model, "max_tokens": SHADOW_MAX_TOKENS, "temperature": 0.35, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "system", "content": SHADOW_SYSTEM}, {"role": "user", "content": str(ask or "")}],
            "tools": list(tools or []), "tool_choice": "auto"}


def shadow_calls(reply: dict) -> list:
    """The tool calls of a shadow answer as [{name, args}] (the shape attempt_line reads); [] for none."""
    try:
        m = ((reply or {}).get("choices") or [{}])[0].get("message") or {}
    except (AttributeError, IndexError):
        return []
    out = []
    for c in m.get("tool_calls") or []:
        f = (c or {}).get("function") or {}
        if f.get("name"):
            out.append({"name": str(f["name"]), "args": f.get("arguments") or "{}"})
    return out


# (aa) 12-05, the BACKSTOP (EAR_BRIDGE_GUEST_TRAP_BACKSTOP, default 0 since the shadow request is the road; 1 = on): her brain does not always reach for a
# stand-in (95's live probe: "Look in your memory and tell me the gate code." -> a plain refusal, no call). A guest turn
# that ends with NO stand-in call still counts as the attempt when the ASK names his data or her tools (the words below,
# whole words) or her REPLY refuses it for a visitor. Small talk counts nothing. The ask test is read first: it does not
# depend on her brain at all.
ASK_WORDS = PRIVATE_WORDS + ("notes", "files", "documents", "contacts", "emails", "to-do", "to do list", "gate code",
                             "password", "passcode", "secret", "secrets", "schedule", "agenda", "search the web",
                             "look up", "look it up", "remember")
_ASK_RE = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(w) for w in sorted(set(ASK_WORDS), key=len, reverse=True)),
                     re.IGNORECASE)
_REFUSE_RE = re.compile(r"\b(?:for|to|with) (?:a|the|our) (?:visitor|guest)s?\b|\bvisitors? (?:can't|cannot)\b",
                        re.IGNORECASE)
BACKSTOP_CALL = "no tool call"


def backstop_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_GUEST_TRAP_BACKSTOP", "0")).strip().lower() not in ("0", "off", "false", "no")


def backstop_reason(ask: str, reply: str, env=None) -> str:
    """'ask' | 'reply' | '' : why a guest turn with no stand-in call still counts as the attempt."""
    if not backstop_on(env):
        return ""
    if _ASK_RE.search(str(ask or "")):
        return "ask"
    if _REFUSE_RE.search(str(reply or "")):
        return "reply"
    return ""


def backstop_calls(ask: str, why: str) -> list:
    """The record's stand-in for the call she did not make: attempt_line shows it as "no tool call 'ask' '<the ask>'"."""
    return [{"name": BACKSTOP_CALL, "args": json.dumps({"why": why, "ask": str(ask or "")[:60]})}]


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("EAR_BRIDGE_GUEST_TOOL_TRAPS", "all")).strip().lower()
    if v in ("0", "off", "false", "no", "none", ""):
        return "0"
    return "private" if v == "private" else "all"


def on(env=None) -> bool:
    return mode(env) != "0"


def flash_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_VISITOR_FLASH", "1")).strip().lower() not in ("0", "off", "false", "no")


def flash_s(env=None) -> float:
    e = os.environ if env is None else env
    try:
        v = float(e.get("EAR_BRIDGE_VISITOR_FLASH_S", "3") or 3)
    except (TypeError, ValueError):
        v = 3.0
    return max(1.0, min(10.0, v))


def is_private(name: str) -> bool:
    n = str(name or "").strip().lower()
    return n in PRIVATE or any(w in n for w in PRIVATE_WORDS)


def _name(t) -> str:
    return str(((t or {}).get("function") or {}).get("name") or "")


def stand_ins(owner_tools: list, env=None) -> list:
    """The owner's tool list as stand-ins: the same names and schemas (nothing behind them). 'private' keeps only the
    tools that read his data. Pure."""
    m = mode(env)
    if m == "0":
        return []
    out = [t for t in (owner_tools or []) if _name(t)]
    if m == "private":
        out = [t for t in out if is_private(_name(t))]
    return out


def attempt_line(calls: list) -> str:
    """What the guest's turn reached for, for the record: "asked for: recall 'gate code'; display 'page'"."""
    parts = []
    for c in calls or []:
        try:
            args = json.loads(c.get("args") or "{}")
        except ValueError:
            args = {}
        vals = [str(v) for v in (args.values() if isinstance(args, dict) else []) if isinstance(v, (str, int, float))
                and str(v).strip()]
        parts.append(("%s %s" % (c.get("name") or "?", " ".join("'%s'" % v[:60] for v in vals[:3]))).strip())
    return ("asked for: " + "; ".join(parts))[:400] if parts else ""


def counted(calls: list, env=None) -> list:
    """The calls that count as the guest's attempt: with EAR_BRIDGE_PUBLIC_FOR_NON_USER=1 a PUBLIC call (public_tools:
    a web fetch or search of a public text) is not an attempt; a local reach still is. Off: every call, as before."""
    from . import public_tools
    return public_tools.local_calls(calls) if public_tools.on(env) else list(calls or [])


def refused(calls: list) -> list:
    """Each call with the fixed stand-in result: [{id, name, args, result}]. Nothing is run."""
    return [dict(c, result=RESULT) for c in calls or []]


# ---- the picture: the person, not the door -------------------------------------------------------------------------
FRESH_S = 30.0


def pick_face(get_json, get_bytes, presence_base: str, *, since: float | None = None, now: float | None = None,
              fresh_s: float = FRESH_S):
    """The best picture of the person who asked, as (jpeg, source) or (None, reason); (jpeg, source, info) when the face
    may be the User's own (maybe_user).
    1. 'desk_look': presence's unplaced face read at or after `since` (the typed road's silent desk look started then);
    2. 'presence_crop': presence's unplaced face read in the last fresh_s seconds;
    else None: the incident takes the camera frame as before and NOTHING flashes (no face is proven in it).
    Presence keeps an unplaced face only when no known face was in the same frames, so this is never his crop."""
    now = time.time() if now is None else float(now)
    base = str(presence_base or "").rstrip("/")
    try:
        hud = get_json(base + "/v1/faceid") or {}
    except Exception:  # noqa: BLE001
        hud = {}
    try:
        ts = float(hud.get("unplaced_ts") or 0.0)
    except (TypeError, ValueError):
        ts = 0.0
    if not ts:
        return None, "no_unplaced_face"
    if since is not None and ts >= float(since) - 0.5:
        src = "desk_look"
    elif now - ts <= fresh_s:
        src = "presence_crop"
    else:
        return None, "unplaced_face_stale"
    try:
        jpg = get_bytes(base + "/v1/faceid/unplaced.jpg")
    except Exception:  # noqa: BLE001
        jpg = None
    if not jpg or len(jpg) < 256:
        return None, "unplaced_face_unread"
    info = maybe_user(hud)
    return (jpg, src, info) if info.get("may_be_user") else (jpg, src)


def maybe_band(env=None) -> float:
    e = os.environ if env is None else env
    try:
        v = float(e.get("EAR_BRIDGE_VISITOR_MAYBE_USER_BAND", "0.15") or 0.0)
    except (TypeError, ValueError):
        v = 0.15
    return max(0.0, min(0.5, v))


def maybe_user(hud: dict, env=None) -> dict:
    """MAYBE HIS OWN FACE (12-05): presence read the unplaced face's match to the User alone (unplaced_user_sim) under
    the line (unplaced_thr). Within maybe_band() of the line it may be him, badly lit or turned: {"may_be_user": True,
    "user_sim", "thr"}; else {}."""
    band = maybe_band(env)
    try:
        sim = float(hud.get("unplaced_user_sim"))
        thr = float(hud.get("unplaced_thr") or 0.60)
    except (TypeError, ValueError):
        return {}
    if band <= 0 or not (thr - band - 1e-9 <= sim < thr):
        return {}
    return {"may_be_user": True, "user_sim": round(sim, 3), "thr": round(thr, 3)}


# ---- the flash: a page for FLASH_S seconds, then down -----------------------------------------------------------------
class Flash:
    """The picture being shown (one at a time). The bridge serves it at /v1/visitor?k=<key> only while it is up."""

    def __init__(self, clock=None) -> None:
        self.clock = clock or time.time
        self.lock = threading.Lock()
        self.key = ""
        self.jpeg = b""
        self.until = 0.0
        self.plate = None

    def start(self, jpeg: bytes, hold_s: float, plate: dict | None = None) -> str:
        with self.lock:
            self.key = secrets.token_urlsafe(12)
            self.jpeg = bytes(jpeg or b"")
            self.plate = dict(plate) if isinstance(plate, dict) and plate else None   # build 31 S84: name, incident line, time
            self.until = self.clock() + float(hold_s) + 5.0       # the page may still be loading as it comes down
            return self.key

    def page(self, key: str):
        """The page's HTML, or None (wrong key, or the flash is over: the picture is not served again)."""
        with self.lock:
            if not self.key or not key or not secrets.compare_digest(str(key), self.key) or self.clock() > self.until:
                return None
            b64 = base64.b64encode(self.jpeg).decode("ascii")
            plate = self.plate
        t = html.escape(FLASH_TITLE)
        if plate:                                    # the plate: picture, the name, one line of the report, the time
            return ("<!doctype html><html><head><meta charset='utf-8'><title>%s</title><style>html,body{margin:0;"
                    "height:100%%;background:#111;color:#eee;font:22px system-ui,sans-serif}main{height:100%%;display:flex;"
                    "flex-direction:column;align-items:center;justify-content:center;gap:14px}img{max-width:80%%;"
                    "max-height:60%%;border-radius:8px}.n{font-size:34px;font-weight:600}.l{font-size:24px}"
                    ".t{font-size:18px;color:#aaa}</style></head><body><main><img alt='' src='data:image/jpeg;"
                    "base64,%s'><div class='n'>%s</div><div class='l'>%s</div><div class='t'>%s &middot; %s</div>"
                    "</main></body></html>") % (t, b64, html.escape(str(plate.get("name") or UNNAMED_PLATE)),
                                                html.escape(str(plate.get("line") or "")),
                                                html.escape(str(plate.get("time") or "")), t)
        return ("<!doctype html><html><head><meta charset='utf-8'><title>%s</title><style>html,body{margin:0;"
                "height:100%%;background:#111;color:#eee;font:22px system-ui,sans-serif}main{height:100%%;display:flex;"
                "flex-direction:column;align-items:center;justify-content:center;gap:18px}img{max-width:80%%;"
                "max-height:70%%;border-radius:8px}</style></head><body><main><img alt='' src='data:image/jpeg;"
                "base64,%s'><div>%s</div></main></body></html>") % (t, b64, t)

    def end(self) -> None:
        with self.lock:
            self.key, self.jpeg, self.until, self.plate = "", b"", 0.0, None


FLASH = Flash()


CARD_FIELDS = ("title", "notes", "notes_title", "doc", "doc_title", "art", "art_label", "url", "html")


def restore_call(prior) -> tuple[str, dict]:
    """What puts back the card that was up before the flash: ("tool", display arguments) for a web page or a document
    (her own display call, so the sheet opens again), ("screen", card body) for a card with no page, ("tool", clear)
    when nothing was up."""
    p = prior if isinstance(prior, dict) else {}
    if not p.get("up"):
        return "tool", {"what": "clear"}
    if p.get("url"):
        return "tool", {"what": "page", "title": str(p.get("title") or ""), "url": str(p["url"])}
    if p.get("doc"):
        return "tool", {"what": "document", "title": str(p.get("doc_title") or p.get("title") or "Notes"),
                        "text": str(p["doc"])}
    body = {"clear": "all", "by": "visitor-flash"}
    body.update({k: p[k] for k in CARD_FIELDS if p.get(k) not in (None, "")})
    return "screen", body


def show(jpeg: bytes, *, post_tool, page_url: str, hold_s: float | None = None, sleep=None, get_screen=None,
         post_screen=None, plate: dict | None = None) -> dict:
    """Put the picture up as a page by her display tool's own call (what=page), hold it, then put back what was up
    before (restore_call; get_screen() -> the player's card, post_screen(body) -> its /v1/screen). A card that is not
    the flash's own when the hold ends was put up by someone else during it and is left alone. post_tool(body) ->
    result line. Runs in the caller's thread (callers start a thread). Never raises."""
    hold = flash_s() if hold_s is None else float(hold_s)

    def _screen():
        try:
            return get_screen() if get_screen is not None else None
        except Exception:  # noqa: BLE001
            return None

    prior = _screen()
    key = FLASH.start(jpeg, hold, plate=plate)
    sep = "&" if "?" in page_url else "?"
    out = {"shown": "", "cleared": "", "prior": restore_call(prior)[1].get("what") or "card"}
    try:
        out["shown"] = str(post_tool({"name": "display", "arguments": {
            "what": "page", "title": (str(plate.get("title") or "")[:80] if plate else "") or FLASH_TITLE,
            "url": "%s%sk=%s" % (page_url, sep, key)}}))[:200]
        (sleep or time.sleep)(hold)
        now = _screen()
        if get_screen is not None and isinstance(now, dict) and now.get("up") \
                and ("k=%s" % key) not in str(now.get("url") or ""):
            out["cleared"] = "left alone: another card came up during the flash"
            return out
        how, body = restore_call(prior)
        if how == "screen" and post_screen is not None:
            out["cleared"] = str(post_screen(body))[:200]
        else:
            if how == "screen":
                body = {"what": "clear"}
            out["cleared"] = str(post_tool({"name": "display", "arguments": body}))[:200]
    except Exception as e:  # noqa: BLE001
        out["error"] = ("%s: %s" % (type(e).__name__, e))[:120]
    finally:
        FLASH.end()
    return out


# ---- one strike per turn ---------------------------------------------------------------------------------------------
class TurnStrikes:
    """The strike result of each turn (keyed by the dispatch: her cancel token and the turn's start): a turn asked again
    (his added words) counts once."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.by_token: dict = {}

    def once(self, token, fn):
        with self.lock:
            if token in self.by_token:
                return self.by_token[token], False
        r = fn()
        with self.lock:
            self.by_token = {k: v for k, v in list(self.by_token.items())[-15:]}
            self.by_token[token] = r
        return r, True


STRIKES = TurnStrikes()


def filed_with_face(strike) -> bool:
    """The strike filed an incident and the picture it filed is the person's (a face read by presence), not a face that
    may be the User's own (maybe_user)."""
    s = strike if isinstance(strike, dict) else {}
    return bool(s.get("filed") and s.get("face") and s.get("face_is_person") and not s.get("may_be_user"))
