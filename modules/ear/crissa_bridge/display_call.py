"""Her display tool on a spoken turn (round 26).

.101 2026-10-16, check 4, three tries: "no display although she says she did". The tool (lib/crissa_display) was only
offered on the conductor's own ask path; a spoken turn goes through this bridge to the connected agent, which was never
told of it, so she said "pulling it up now" with nothing to pull it up with.

Here: on an owner's turn whose tools are allowed (the same rule as every action: Security On = this turn's voice,
ID-only = the User's face, Off = yes), the payload carries the tool; a call the agent makes is collected from the stream
(`Calls`), run by the conductor (`POST /v1/display-tool`, where the card and the letter window live), and its result
goes back for her short line about it. One round: a call in the answer to a result is not run again.

When the tool is not offered she is told she cannot show anything this turn (`NO_SCREEN_LINE`), so she says so instead
of claiming a page is up.

Kill: CRISSA_BRIDGE_DISPLAY=0 (no tool offered, no line added).
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

ON_ENV = "CRISSA_BRIDGE_DISPLAY"
NO_SCREEN_LINE = (" You cannot put anything on the screen this turn (no display tool): never say you are showing, "
                  "opening or pulling something up; answer in words, or say the User's face needs to be at the camera "
                  "for you to show it.")
# THE SCREEN IS THE USER'S (the User 2026-10-30: "I want her to clear it as a habit (so in prompt to maintain User
# screen at all times) at her discretion"). What she leaves up clears itself 30 s after she pauses (ear_bridge
# BOARD_CLEAR_AFTER_S). Kill: EAR_BRIDGE_SCREEN_HABIT=0 (no line).
SCREEN_HABIT_LINE = ("" if os.environ.get("EAR_BRIDGE_SCREEN_HABIT", "1") == "0" else
                     " The screen is the User's: keep it tidy. When what you put up has done its job, take it down "
                     "yourself (display what=clear); leave it up only while it still helps him, or when he asks you to "
                     "leave it up.")
_REFUSED: set = set()            # endpoints that answered 400 to `tools`: never offered again this run


# "TAKE IT DOWN" IS HEARD AND DONE, NOT ASKED (round 27, .101 2026-10-16): "Good. Right now, take it down." over her
# reading was side talk (no interrupt word), and later, as a Guest turn with no tool, she twice said "It's gone now" with
# the page still up. A short ask to take the page down is a house action: it stops her, clears the sheet at the
# conductor itself and says what happened - over her answer too, with no tool round and no face needed (taking a page
# down is as safe as "cancel"). Kill: EAR_BRIDGE_TAKE_DOWN=0.
_THING = r"(?:it|that|this|them|the\s+(?:document|doc|page|recipe|sheet|card|letter|list|notes?|window|screen|display))"
TAKE_DOWN = re.compile(
    r"\b(?:(?:take|put|bring|pull)\s+%s\s+(?:down|away|off)|(?:take|put|bring|pull)\s+(?:down|away|off)\s+%s"
    r"|(?:remove|close|hide|clear|dismiss)\s+%s|clear\s+(?:the\s+)?(?:screen|display|sheet)"
    r"|(?:get\s+rid\s+of)\s+%s)\b" % (_THING, _THING, _THING, _THING), re.I)
TAKE_DOWN_MAX_WORDS = 12
DOWN_LINE = "It's down."
NOT_DOWN_LINE = "I couldn't take it down."


def take_down_on() -> bool:
    return on() and str(os.environ.get("EAR_BRIDGE_TAKE_DOWN", "1")).strip().lower() not in ("0", "off", "false", "no")


def take_down_heard(text: str) -> bool:
    """A short ask to take the page down (TAKE_DOWN), not a longer sentence that happens to hold the words."""
    t = " ".join(str(text or "").split())
    if wide_keep_on() and NEGATED_DOWN.search(t):          # 11-28: "don't take it down" is a keep, never a take-down
        return False
    return bool(t) and take_down_on() and len(t.split()) <= TAKE_DOWN_MAX_WORDS and bool(TAKE_DOWN.search(t))


# "LEAVE IT UP" KEEPS IT (the User 2026-10-30: "make it so I would have to request she leaves it posted is all"): what is
# on the sheet then skips the 30 s clear after her pause, until anything is shown or cleared again.
KEEP_UP = re.compile(
    r"\b(?:leave|keep)\s+%s\s+(?:up|posted|on(?:\s+(?:the\s+)?(?:screen|display))?|there|showing|open)\b" % _THING, re.I)


# MORE WAYS TO SAY "KEEP IT" (2026-11-28, with ear_bridge's EAR_BRIDGE_SESSION_CLEAR: the page now clears at the end of
# the conversation unless he asks): "keep it there", "leave that for me", "keep the document around", "leave it on
# display", "don't take it down", "do not clear the screen", a bare "leave it" / "keep it", "keep it up for now". And a
# "don't take it down" is never taken for "take it down" (TAKE_DOWN found the words inside it). Off: today's KEEP_UP only.
_NOT = r"(?:don'?t|do\s+not|never|no\s+need\s+to)"
KEEP_UP_WIDE = re.compile(
    r"\b(?:leave|keep)\s+%s\s+(?:up|posted|there|showing|open|around|on\s+(?:the\s+)?(?:screen|display)|on\s+display"
    r"|for\s+(?:me|now|later|a\s+(?:bit|while|minute)))\b"
    r"|\b%s\s+(?:take|put|bring|pull)\s+%s\s+(?:down|away|off)\b"
    r"|\b%s\s+(?:take|put|bring|pull)\s+(?:down|away|off)\s+%s\b"
    r"|\b%s\s+(?:remove|close|hide|clear|dismiss)\s+(?:%s|(?:the\s+)?(?:screen|display|sheet))\b"
    % (_THING, _NOT, _THING, _NOT, _THING, _NOT, _THING), re.I)
KEEP_BARE = re.compile(r"^\W*(?:(?:please|no|ok(?:ay)?|actually)\W+)?(?:leave|keep)\s+(?:it|that|this)"
                       r"(?:\s+(?:please|thanks|thank\s+you))?\W*$", re.I)
# (12-03) "never mind take it down", "don't worry just close it" (the ear often drops the comma) ask FOR the take-down: a
# negation that is "never mind" / "don't worry" / "no need to bother" is not a negation of the action after it
NEGATED_DOWN = re.compile(r"\b%s(?!\s+(?:mind|worry|bother)\b)\s+(?:\w+\s+){0,2}(?:take|put|bring|pull|remove|close|hide|clear|dismiss"
                          r"|get\s+rid)\b" % _NOT, re.I)


def wide_keep_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_SESSION_CLEAR", "0")).strip().lower() in ("1", "true", "yes", "on")


def keep_heard(text: str) -> bool:
    """The User asks her to leave what she showed up (KEEP_UP), in a short line."""
    t = " ".join(str(text or "").split())
    if not (bool(t) and on() and len(t.split()) <= TAKE_DOWN_MAX_WORDS + 4):
        return False
    if KEEP_UP.search(t):
        return True
    return wide_keep_on() and bool(KEEP_UP_WIDE.search(t) or KEEP_BARE.match(t))


def take_down(conductor_url: str, *, post=None) -> tuple[bool, str]:
    """Clear the sheet at the conductor (the tool's own clear): (cleared, result)."""
    c = Calls()
    c.fold([{"index": 0, "id": "take_down", "function": {"name": "display", "arguments": '{"what": "clear"}'}}])
    ran = run(c, conductor_url, post=post)
    res = str(ran[0].get("result") if ran else "NOT DONE")
    return res.startswith("cleared"), res


def on() -> bool:
    return str(os.environ.get(ON_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def _lib():
    try:
        from .home import PACK_ROOT
        import sys
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_display
        return crissa_display
    except Exception:  # noqa: BLE001 - no display module here: no tool
        return None


def tools(url: str = "") -> list:
    """The tool list for this endpoint: [] when off, on the house, or refused before."""
    if not on() or (url and url in _REFUSED):
        return []
    zd = _lib()
    out = list(zd.tools()) if zd is not None else []
    from . import own_tools                             # cut 15: her own tools beside display (own_tools.py)
    if own_tools.web_read_show_on():
        out = [_show_display(t) for t in out]           # 2026-11-29 (EAR_BRIDGE_WEB_READ_SHOW): the sheet is read for her
    from . import team                                  # 12-03 (CRISSA_TEAM=1, dark): her team for background jobs
    from . import todo                                  # build 25 (CRISSA_TODO=1, dark): her own to-do list
    from . import skills                                # build 25 (CRISSA_SKILLS=1, dark): her written skills
    from . import render_call                           # build 26 (CRISSA_RENDER_PAGE=1, dark): her Render page
    from . import update_item_call                      # build 28 (CRISSA_AGENT_UPDATES=1, dark): the governed update
    out = out + own_tools.tools() + team.tools() + todo.tools() + skills.tools() + render_call.tools() + update_item_call.tools()
    if str(os.environ.get("CRISSA_TOOL_LOADER", "0")).strip().lower() in ("1", "true", "yes", "on"):
        # build 27 (DARK, CRISSA_TOOL_LOADER=1): a tool whose manifest says this computer cannot run it is not offered
        try:
            from . import tool_loader
            out = tool_loader.offered(out)
        except Exception:  # noqa: BLE001 - a loader that fails leaves her tools as they were
            pass
    return out


# EAR_BRIDGE_WEB_READ_SHOW=1 (2026-11-29, own_tools.py): the display tool's closing rule. "never read the whole page
# aloud" said the opposite of what the bridge does with a page he asked to hear (EAR_BRIDGE_SHOWN_READ_ASKED /
# EAR_BRIDGE_READ_FROM_SHOWN read it from the sheet), so her brain re-typed the text as her reply.
DISPLAY_AFTER_OLD = "After it, say one short line about what is up; never read the whole page aloud."
DISPLAY_AFTER_NEW = ("After it, say one short line about what is up. If the User asked you to read it, it is read aloud "
                     "from the sheet for you: do not repeat the text.")


# ... and its ask-first rule: on the owner's own "show me Genesis and read it" a careful brain asked "Which chapter?"
DISPLAY_ASK_OLD = ("If the User has not said which one (\"a recipe\" with no dish named), ask which first and show "
                   "nothing yet.")
DISPLAY_ASK_NEW = ("If the User has not said which one (\"a recipe\" with no dish named), ask which first and show "
                   "nothing yet; a book named with no chapter is not a missing choice: start at chapter 1.")


def _show_display(t: dict) -> dict:
    f = (t or {}).get("function") or {}
    d = str(f.get("description") or "")
    if f.get("name") != "display" or DISPLAY_AFTER_OLD not in d or DISPLAY_ASK_OLD not in d:
        return t
    d = d.replace(DISPLAY_AFTER_OLD, DISPLAY_AFTER_NEW).replace(DISPLAY_ASK_OLD, DISPLAY_ASK_NEW)
    return dict(t, function=dict(f, description=d))


def refused(url: str) -> None:
    _REFUSED.add(url)


# HER WORDS BEFORE THE SHEET (2026-11-25, builder 09; the foreman's go after the measurement: on her brain the display call came
# FIRST, before any word, on 9 of 15 display turns with today's description, and her whole document is the call's
# arguments, so her first clause waited 4-13 s). When a display call streams in before she has said anything, the bridge
# gets her one short spoken line at once: B1 asks her brain for it on the side (one sentence, no tool), B2 falls back to
# a line from the call's own title if B1 has not answered within INTRO_FALLBACK_S. Dark: EAR_BRIDGE_DISPLAY_INTRO=1.
INTRO_FALLBACK_S = float(os.environ.get("EAR_BRIDGE_DISPLAY_INTRO_FALLBACK_S", "0.5") or 0.5)
INTRO_ASK = ("(Before it goes on the screen: say ONE short spoken sentence telling him only what you are putting up for "
             "him, starting with the action, e.g. \"Putting a short pancake recipe up for you.\" Never the answer or any "
             "fact from it. Never start with I'll, I will or Let me. No list, no details, no tool.)")


# ANY OTHER TOOL (2026-11-25, dd: 12 of 135 answered turns since 11-09 opened with recall / web_read before any word,
# her first clause 0.7-4.5 s late): B1 only - a side ask for one sentence that answers or acknowledges his ask while she
# looks; no stock filler (he ruled fillers out on 11-12): no line within TOOL_INTRO_WAIT_S = today's behaviour.
# Dark: EAR_BRIDGE_TOOL_INTRO=1 (its own switch, judged apart from the display intro).
TOOL_INTRO_WAIT_S = float(os.environ.get("EAR_BRIDGE_TOOL_INTRO_WAIT_S", "1.0") or 1.0)
TOOL_INTRO_ASK = ("(Before you look anything up: say ONE short spoken sentence saying only what you are about to do for "
                  "him, starting with the action, e.g. \"Looking up the Fresnel lens for you.\" NEVER the answer and no "
                  "facts: you have not read anything yet. Never start with I'll, I will or Let me. No list, no tool.)")


def _readable(words: str) -> str:
    """Words a person can hear as his topic ('' when not): letters, 3-60 characters, at least one word of 3+ letters,
    no long id or hex run."""
    t = " ".join(re.sub(r"[_+]", " ", str(words or "")).split()).strip(" .,:;-/")
    if not (3 <= len(t) <= 60) or not re.search(r"[A-Za-z]{3}", t) or re.search(r"[0-9a-f]{12,}|\d{5,}", t, re.I):
        return ""
    return t


def _the(t: str) -> str:
    w = t.split()[0].lower()
    return t if w in ("a", "an", "the", "my", "your", "how", "what", "why", "when", "where", "who", "which") else "the " + t


def tool_topic_line(name: str, calls) -> str:
    """The fallback for a non-display tool (dd, 11-25): his topic, named from the call's own arguments; claims nothing.
    web_read: the page's title from its address ('Looking up the Fresnel lens for you.'); recall: its query. '' when the
    arguments carry nothing readable (then today's behaviour)."""
    import urllib.parse
    if calls is None:
        return ""
    if name == "web_read":
        url = calls.partial_arg("web_read", "url")
        try:
            path = urllib.parse.urlparse(url).path
        except ValueError:
            return ""
        seg = [x for x in path.split("/") if x]
        if not seg:
            return ""
        title = _readable(re.sub(r"\.(html?|php|aspx?)$", "", urllib.parse.unquote(seg[-1]), flags=re.I).replace("-", " "))
        return "Looking up %s for you." % _the(title) if title else ""
    if name == "recall":
        q = _readable(calls.partial_arg("recall", "query"))
        return "Checking my notes on %s." % q if q else ""
    return ""


def tool_intro_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_TOOL_INTRO", "0")).strip().lower() in ("1", "true", "yes", "on")


def intro_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_DISPLAY_INTRO", "0")).strip().lower() in ("1", "true", "yes", "on")


def intro_from_title(title: str) -> str:
    """B2: her line from the call's title ('Putting up a sheet on pancakes for you.'); a plain line with none."""
    t = " ".join(str(title or "").split()).strip(" .:-")
    if not t:
        return "Putting that up on the screen for you."
    w0 = t.split()[0]
    if t[:1].isupper() and (not w0.isupper() or w0 in ("A", "I")) and w0 != "I":
        t = t[0].lower() + t[1:]
    return "Putting up a sheet on %s for you." % t


# THE LINE SAYS WHAT SHE IS ABOUT TO DO, NEVER AN ANSWER (2026-11-25, 1d's case 7: the side ask answered "named after
# the German optician Carl Frise..." before any page was read - wrong, and stated as fact). Only a line that OPENS with an
# action is used; anything else is dropped (display: its title line; any other tool: today's behaviour).
_ACTION = re.compile(r"^(looking|checking|reading|searching|pulling|opening|finding|putting|getting|grabbing|fetching|"
                     r"digging|bringing|setting)\b", re.I)


def says_action(line: str) -> bool:
    return bool(_ACTION.match(str(line or "").strip()))


def clean_intro(text: str) -> str:
    """B1's answer as one spoken sentence: no think tags, no markup, the first sentence only."""
    t = re.sub(r"<think>[\s\S]*?</think>|</?think>", " ", str(text or ""))
    t = re.sub(r"<[^>]{1,40}>", " ", t)
    t = " ".join(t.split()).strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    t = (m.group(1) if m else t).strip()
    from .ttfs import is_planning_clause         # "I'll ..." is taken for her planning and never spoken first
    return t if 3 <= len(t) <= 160 and not is_planning_clause(t) and says_action(t) else ""


class Calls:
    """Tool calls folded from an OpenAI-style stream (pieces) or a whole message: {index: {id, name, args}}."""

    def __init__(self, on_first=None) -> None:
        self.calls: dict = {}
        self.on_first = on_first          # 11-25: called once with the first call's name, as soon as it streams in
        self._first_seen = False

    def partial_arg(self, name: str, key: str) -> str:
        """A string argument of the first `name` call, read from its arguments so far (they may still be streaming)."""
        for c in self.calls.values():
            if c.get("name") == name:
                m = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % re.escape(key), c.get("args") or "")
                if m:
                    try:
                        return json.loads('"%s"' % m.group(1)).strip()
                    except ValueError:
                        return m.group(1).strip()
        return ""

    def __bool__(self) -> bool:
        return any(c.get("name") for c in self.calls.values())

    def fold(self, parts) -> None:
        if not isinstance(parts, list):
            return
        for n, tc in enumerate(parts):
            if not isinstance(tc, dict):
                continue
            i = tc.get("index", n)
            c = self.calls.setdefault(i, {"id": "", "name": "", "args": ""})
            if tc.get("id"):
                c["id"] = str(tc["id"])
            fn = tc.get("function") or {}
            if fn.get("name"):
                c["name"] = str(fn["name"])
                if not self._first_seen and self.on_first is not None:
                    self._first_seen = True
                    try:
                        self.on_first(c["name"])
                    except Exception:  # noqa: BLE001 - a hook never breaks the read
                        pass
            if fn.get("arguments"):
                a = fn["arguments"]
                c["args"] += a if isinstance(a, str) else json.dumps(a)
            if not c["id"]:
                c["id"] = "call_%d" % i

    def line(self, raw: bytes | str) -> None:
        """One SSE line: folds `delta.tool_calls` when it carries any."""
        s = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        if '"tool_calls"' not in s or not s.strip().startswith("data:"):
            return
        try:
            obj = json.loads(s.strip()[5:].strip())
        except ValueError:
            return
        ch = ((obj or {}).get("choices") or [{}])[0] if isinstance(obj, dict) else {}
        self.fold(((ch or {}).get("delta") or {}).get("tool_calls"))

    def message(self, obj: dict) -> None:
        """A whole (non-streamed) reply's message.tool_calls."""
        try:
            self.fold(((obj.get("choices") or [{}])[0].get("message") or {}).get("tool_calls"))
        except Exception:  # noqa: BLE001
            pass

    def done(self) -> list:
        return [self.calls[k] for k in sorted(self.calls) if self.calls[k].get("name")]


def run(calls: Calls, conductor_url: str, *, timeout: float = 20.0, post=None) -> list[dict]:
    """Run each call at the conductor; [{id, name, args, result}]. A failure is a NOT DONE result, never raised."""
    from . import own_tools, skills, team, todo
    out = []
    for c in calls.done():
        if skills.on():
            skills.note_call(c["name"])                # build 25: a web read in this turn refuses a skill save after it
        try:
            args = json.loads(c["args"] or "{}")
        except ValueError:
            args = {}
        if own_tools.wants_show(c["name"], args):      # 2026-11-29 (EAR_BRIDGE_WEB_READ_SHOW): the kit shows what it read
            out.append(_web_read_show(c, args, conductor_url, timeout=timeout, post=post))
            continue
        if team.handles(c["name"]):                    # 12-03: filed and answered at once; the job runs on its own
            out.append(dict(c, result=str(team.run(c["name"], args if isinstance(args, dict) else {}))[:4000]))
            continue
        if skills.handles(c["name"]):                  # build 25: her skills; a saved or shown one goes on her sheet
            out.append(dict(c, result=str(skills.run(c["name"], args if isinstance(args, dict) else {}, show=lambda t, x:
                                                     show_document(conductor_url, t, x, timeout=timeout, post=post)))[:4000]))
            continue
        from . import render_call
        if render_call.handles(c["name"]):             # build 26: each version posts to her Render page
            out.append(dict(c, result=str(render_call.run(c["name"], args if isinstance(args, dict) else {},
                                                          conductor_url, post=post))[:2000]))
            continue
        from . import update_item_call
        if update_item_call.handles(c["name"]):        # build 28: the governed update (the person only; the tool checks)
            out.append(dict(c, result=str(update_item_call.run(c["name"], args if isinstance(args, dict) else {}))[:2000]))
            continue
        if todo.handles(c["name"]):                    # build 25: her own list, a plain file in her state home
            out.append(dict(c, result=str(todo.run(c["name"], args if isinstance(args, dict) else {}))[:4000]))
            continue
        if own_tools.handles(c["name"]):               # cut 15: her own tools run here, not at the conductor
            out.append(dict(c, result=str(own_tools.run(c["name"], args if isinstance(args, dict) else {}))[:8000]))
            continue
        body = {"name": c["name"], "arguments": args if isinstance(args, dict) else {}}
        out.append(dict(c, result=_post_tool(conductor_url, body, timeout=timeout, post=post)[:4000]))
    return out


def _post_tool(conductor_url: str, body: dict, *, timeout: float, post=None) -> str:
    """One call at the conductor (POST /v1/display-tool): its result line, a failure as NOT DONE."""
    try:
        if post is not None:
            r = post(conductor_url, body)
        else:
            req = urllib.request.Request(conductor_url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                r = json.loads(resp.read().decode() or "{}")
        return str((r or {}).get("result") or (r or {}).get("error") or "NOT DONE: no answer")
    except Exception as exc:  # noqa: BLE001
        return "NOT DONE: %s" % type(exc).__name__


def show_document(conductor_url: str, title: str, text: str, *, timeout: float = 5.0, post=None) -> str:
    """(build 25) put one text on her sheet by the display tool's own document call; its result line ('shown ...' or why
    not). Never raises."""
    try:
        return _post_tool(conductor_url, {"name": "display", "arguments": {"what": "document", "title": str(title)[:120],
                                                                           "text": str(text)}}, timeout=timeout, post=post)
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: %s" % type(e).__name__


def _web_read_show(c: dict, args: dict, conductor_url: str, *, timeout: float, post=None) -> dict:
    """web_read show=true: fetch as web_read does, put the text on the sheet by the display tool's own document call
    (the same POST a display what=document makes), and give her brain one short line back. The ran entry carries the
    shown document (shown_doc, display_args) so the shown-read / read-from-shown path sees an ordinary shown document.
    A failed fetch: today's failure text, nothing shown."""
    from . import own_tools
    fail, doc = own_tools.web_read_doc(str(args.get("url") or ""), find=str(args.get("find") or ""),
                                       title=str(args.get("title") or ""))
    if doc is None:
        return dict(c, result=str(fail)[:8000])
    dargs = {"what": "document", "title": doc["title"], "text": doc["text"]}
    res = _post_tool(conductor_url, {"name": "display", "arguments": dargs}, timeout=timeout, post=post)
    if not res.startswith("shown"):
        return dict(c, result=res[:4000])            # the screen refused it: her brain hears why, nothing is read
    from .own_tools import SHOW_LINE
    return dict(c, result=SHOW_LINE % (doc["title"], len(doc["text"].splitlines())), shown_doc=doc,
                display_args=json.dumps(dargs), display_result=res)


def follow_up(messages: list, said: str, ran: list[dict], *, shown_note: str | None = None, note: str = "") -> list:
    """The messages for the ask after the tool: hers with the calls, then each result.
    shown_note (2026-11-27, todo_carry.SHOWN_READ_NOTE when he asked her to read it): the note a shown page carries in
    place of SHOWN_NOTE; note (todo_carry.after_tool_note): added to the LAST result. Both unset = as before."""
    msgs = list(messages) + [{"role": "assistant", "content": said or None, "tool_calls": [
        {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["args"] or "{}"}}
        for c in ran]}]
    for c in ran:
        res = c["result"]
        if c.get("shown_doc"):
            res += shown_note or ""                     # 2026-11-29: the kit's own line; no "do not read it" note
        elif str(res).startswith("shown"):
            res += SHOWN_NOTE if shown_note is None else shown_note
        msgs.append({"role": "tool", "tool_call_id": c["id"], "content": res})
    if note and ran:
        msgs[-1] = dict(msgs[-1], content=str(msgs[-1]["content"]) + note)
    return msgs


# THE PAGE IS READ, NOT HEARD (round 27, .101 2026-10-16: with the recipe up she read all 974 characters aloud, 71 s;
# the User: with the page up she should not read it unless asked). The result she answers carries the rule again, and
# unless his turn asked her to read it her answer after a shown page is held to SHOWN_MAX_TOKENS. Kill:
# EAR_BRIDGE_SHOWN_SHORT=0.
SHOWN_NOTE = (" - The User can read it on the screen now: say one short sentence about it (what it is), and do not read "
              "it aloud.")
SHOWN_MAX_TOKENS = 70
READ_ASK = re.compile(r"\b(?:read|say|tell)\b[^.?!]{0,30}\b(?:it|that|this|out|aloud|to me|the)\b|\bread\b", re.I)


def shown_short_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_SHOWN_SHORT", "1")).strip().lower() not in ("0", "off", "false", "no")


def short_after(ran: list[dict], user_text: str) -> int | None:
    """max_tokens for her answer after the tool: SHOWN_MAX_TOKENS when a page went up and he did not ask her to read."""
    if not shown_short_on() or not shown(ran) or READ_ASK.search(str(user_text or "")):
        return None
    return SHOWN_MAX_TOKENS


def shown(ran: list[dict]) -> bool:
    return any(str(c.get("result") or "").startswith("shown") for c in ran)
