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
import logging
from pathlib import Path
import os
import time
import re
import urllib.request

from . import privacy_calls                    # build 29 part Q: the Privacy row's calls (dark, CRISSA_PRIVACY_MODE)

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
    from . import local_docs                            # build 29 (CRISSA_LOCAL_DOCS=1, dark): read PDF/XLSX/DOCX
    from . import template_fill                         # build 29 (CRISSA_TEMPLATE_TOOL=1, dark): bounded template fill
    from . import review_call                           # build 29 review loop (CRISSA_REVIEW_LOOP, default 1)
    from . import calculate_call                        # build 29 (CRISSA_CALCULATE_TOOL=1, dark): safe math/finance
    from . import file_skill_call                       # build 29 (CRISSA_FILE_SKILL=1, dark): make_folder / write_file / append_to_file
    from . import board_call                            # build 29 (CRISSA_BOARD, default 1): her working board
    from . import blackboard_call                       # build 30 (CRISSA_BLACKBOARD=1, dark): interactive spatial blackboard
    from . import projects                              # build 30 (CRISSA_PROJECTS, default 1): her Projects folders and plans
    from . import impress_call                          # build 30 G3 (CRISSA_DESKTOP_CONTROL=1, dark): Layer A Impress UNO control
    from . import job_queue, judge_call                 # build 30: a job that outlives a turn (CRISSA_JOB_QUEUE), the judge's APPROVED (CRISSA_JUDGE_BACKGROUND)
    from . import helpers_call                          # build 30 T3/T4 (CRISSA_HELPERS=1, dark): helpers read whole documents
    from . import practice_deal                         # build 30 (CRISSA_PRACTICE_DEAL, on; Home only): an INVENTED practice deal
    from . import mail_call                             # build 31 (CRISSA_MAIL_TOOL / the panel's Tools row, dark): her mail
    from . import camera_call                           # build 31 (CRISSA_CAMERA_TOOL=1, dark): room camera still frame
    from . import brain_flags_call                      # build 32 §2 (CRISSA_PANEL_BRAIN_FLAGS=1, dark): allowlisted Easy-mode brain lane flags
    from . import model_registry_call                   # build 32 §3 (CRISSA_MODELS_REGISTRY=1, dark): dynamic model registry & qualification
    from . import config_change_call                    # build 32 §5 (CRISSA_PROPOSE_CONFIG_TOOL=1, dark): centralized switch config proposals
    from . import desk_round                            # build 29 the desk, merged in build 31 (CRISSA_DESK, default on): work the tray folder, show the page, set the nightly pass
    out = (out + own_tools.tools() + team.tools() + todo.tools() + skills.tools()
           + render_call.tools() + update_item_call.tools() + local_docs.tools() + template_fill.tools() + review_call.tools()
           + calculate_call.tools() + file_skill_call.tools() + board_call.tools() + blackboard_call.tools() + projects.tools()
           + impress_call.tools() + helpers_call.tools() + job_queue.tools() + judge_call.tools() + practice_deal.tools() + mail_call.tools() + camera_call.tools() + brain_flags_call.tools() + model_registry_call.tools() + config_change_call.tools() + desk_round.tools())
    if str(os.environ.get("CRISSA_TOOL_LOADER", "0")).strip().lower() in ("1", "true", "yes", "on"):
        # build 27 (DARK, CRISSA_TOOL_LOADER=1): a tool whose manifest says this computer cannot run it is not offered
        try:
            from . import tool_loader
            out = tool_loader.offered(out)
        except Exception:  # noqa: BLE001 - a loader that fails leaves her tools as they were
            pass
    try:                                               # (12-14) Office + CRISSA_TOOL_GATE=enforce: a tool with no declaration is not offered
        from . import tool_gate_call as _tgc
        out = _tgc.office_filter(out)
    except Exception:  # noqa: BLE001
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


# A PLAIN LEAD-IN (b30 12-17, the foreman from bridge.log 12-16 16:18:46 display_intro how=topic:recall: she said "Checking my
# notes on memory system memories.jsonl soul.md how memory works README." - her recall query is a search string, written
# for the search, not for his ear). EAR_BRIDGE_PLAIN_LEAD_IN, default 1: the topic line names his topic only when the
# words read as a short plain phrase (PLAIN_MAX_WORDS words at most; no file name, path, underscore, letters run into
# digits, or a capital run of 5+ letters); else the plain line, which names only the action: recall "Checking my notes.",
# web_read "Looking that up for you.". Only a line that would have been said today becomes plain: arguments with nothing
# readable still give no line (no stock filler: his 11-12 ruling, kept by the 11-25 dd tests). 0 = today, byte for byte.
PLAIN_MAX_WORDS = 6
PLAIN_RECALL = "Checking my notes."
PLAIN_WEB = "Looking that up for you."
_NOT_PLAIN_WORD = re.compile(r"[./\\_@#:=<>{}\[\]|~]|\d[A-Za-z]|[A-Za-z]\d|\b[A-Z]{5,}\b")


def plain_lead_in_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_PLAIN_LEAD_IN", "1")).strip().lower() not in ("0", "off", "false", "no", "")


def plain_topic(words: str) -> str:
    """The words as his topic when they read as a short plain phrase a person would say, else ''."""
    t = " ".join(str(words or "").split()).strip(" .,:;-?!")
    if not t or len(t.split()) > PLAIN_MAX_WORDS or _NOT_PLAIN_WORD.search(t) or not re.search(r"[A-Za-z]{3}", t):
        return ""
    return t


def tool_topic_line(name: str, calls) -> str:
    """The fallback for a non-display tool (dd, 11-25): his topic, named from the call's own arguments; claims nothing.
    web_read: the page's title from its address ('Looking up the Fresnel lens for you.'); recall: its query. '' when the
    arguments carry nothing readable (then today's behaviour). EAR_BRIDGE_PLAIN_LEAD_IN (b30, default 1): only a short
    plain topic is named, else the plain line."""
    today = _tool_topic_line(name, calls)
    if not today or not plain_lead_in_on():
        return today
    return _tool_topic_line(name, calls, plain=True) or {"recall": PLAIN_RECALL, "web_read": PLAIN_WEB}.get(name, "")


def _tool_topic_line(name: str, calls, plain: bool = False) -> str:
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
        if plain:
            title = plain_topic(title)
        return "Looking up %s for you." % _the(title) if title else ""
    if name == "recall":
        q = _readable(calls.partial_arg("recall", "query"))
        if plain:
            q = plain_topic(q)
        return "Checking my notes on %s." % q if q else ""
    return ""


def tool_intro_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_TOOL_INTRO", "0")).strip().lower() in ("1", "true", "yes", "on")


def intro_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_DISPLAY_INTRO", "0")).strip().lower() in ("1", "true", "yes", "on")


# (b30 12-17, his 'That's all. Thanks, Crissa.' got 'Putting that up on the screen for you.' on a display CLEAR) a call that takes the
# sheet down says 'Taking it down.', never a putting-up line. Kill EAR_BRIDGE_CLEAR_CALL_LINE=0 = today.
_DOWN_WHAT = {"clear", "close", "down", "hide", "dismiss", "remove", "sheet_down", "take_down", "off"}
TAKING_DOWN_LINE = "Taking it down."


def is_clear_call(what: str) -> bool:
    return str(os.environ.get("EAR_BRIDGE_CLEAR_CALL_LINE", "1")).strip().lower() not in ("0", "false", "no", "off") \
        and str(what or "").strip().lower() in _DOWN_WHAT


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


# WORK SEEN ON SCREEN (build 29 part P, slice 1; dark behind CRISSA_WORK_ON_SCREEN=1, default 0). The job runs at full
# speed exactly as before; when the User asked to see the work ("show your work", "walk me through it on screen"), each
# local tool step is ALSO sent as one small step event to the player (POST /v1/work-step), and the display sheet at /work
# replays the steps at a calm pace. The tool's return string to the brain is never changed; a failed send is logged and
# never fails a tool; the bridge never waits for the page and never sleeps. The identified User only.
_WOS: dict = {"armed": False, "round": 0, "new_job": False, "dead": False, "sent": 0}
WORK_SEND_TIMEOUT_S = 1.5


def _work_mod():
    try:
        _lib()
        import crissa_work_steps
        return crissa_work_steps
    except Exception:  # noqa: BLE001 - no module here: the mode is off
        return None


def work_on_screen_heard(text: str) -> bool:
    """The User asks to see the work on the screen (same pattern as keep_heard): a short pure detector."""
    ws = _work_mod()
    return bool(ws is not None and ws.heard(text))


_ASKED = {"t": ""}
_RESHOW = {"t": 0.0}
RESHOW_WINDOW_S = 10.0
SKILL_ASK = re.compile(r"\bskills?\b", re.I)
SKILL_VERB = re.compile(r"\b(?:show|pull\s+up|bring\s+up|put\s+up|open|display|see|look\s+at)\b", re.I)
_JOB_ASK = re.compile(r"\b(?:fill|review|template|underwrit\w*|analy[sz]e|draft)\b", re.I)
_RESHOW_HEARD = re.compile(
    r"\b(?:show|pull\s+up|bring\s+up|put\s+up|open|display|replay|see)\b[^.?!]{0,40}?"
    r"\b(?:your|the)\s+(?:steps|work|workflow|sources?|source\s+(?:docs?|documents?|files?)|work\s+(?:screen|page))\b"
    r"|\b(?:show|pull\s+up|bring\s+up|put\s+up|open|display|replay|see)\b[^.?!]{0,30}?\bwhat\s+you\s+did\b", re.I)


def _flag_on(name: str) -> bool:
    return str(os.environ.get(name, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def skill_read_in_job_on() -> bool:
    """(CRISSA_SKILL_READ_IN_JOB, default 1; 0 = a skill show always takes the sheet, as before)."""
    return _flag_on("CRISSA_SKILL_READ_IN_JOB")


def _asked_to_see_a_skill() -> bool:
    t = _ASKED["t"]
    return bool(SKILL_ASK.search(t) and SKILL_VERB.search(t))


def _in_a_document_job() -> bool:
    """The work page is armed, or a document job is in hand (its record is kept ten minutes)."""
    if _WOS["armed"] and not _WOS["dead"]:
        return True
    try:
        from . import job_hold, local_docs
        return bool(job_hold.on() and local_docs._is_user() and (job_hold.active() or job_hold.record_note(is_user=True)))
    except Exception:  # noqa: BLE001
        return False


# (12-19) WHILE A JOB RECORD EXISTS the ask for the fill itself is a re-show too: a show / display / watch verb near "being filled", "filling",
# "filled out", "the fill". An imperative base verb (fill, redo, review, draft, analyse, underwrite ...) is a NEW job, never a re-show.
_RESHOW_JOB = re.compile(
    r"\b(?:show|pull\s+up|bring\s+up|put\s+up|open|display|replay|see|watch|play)\b[^.?!]{0,60}?"
    r"(?:\bfill(?:ing|ed)\b|\b(?:the|that|this|your)\s+fill\b|\bfill\s+in\s+progress\b)", re.I)
_NEW_JOB = re.compile(r"(?<!the )(?<!that )(?<!this )(?<!your )\b(?:fill|re-?fill|redo|review|draft|analy[sz]e|underwrite)\b", re.I)
JOB_RECORD_S = 1800.0


def work_reshow_heard(text: str) -> bool:
    """He asks for her steps / her work / the sources / what she did / the work screen, or (a job record exists) the template being
    filled (a new job's own ask is not this)."""
    t = " ".join(str(text or "").split())
    if not t or len(t) > 600:
        return False
    if _RESHOW_HEARD.search(t) and not _JOB_ASK.search(t):
        return True
    return bool(_RESHOW_JOB.search(t) and not _NEW_JOB.search(t) and _job_record_now())


def work_reshow(asked: str, conductor_url: str, *, post=None) -> bool:
    """(14 Dec, live run 2; CRISSA_WORK_PAGE_RESHOW, default 1) His words ask for her steps or sources: the Work on screen page
    (the last job's replay at /work) is put on the sheet again. The identified User only, with the work mode on; the same ask
    heard again within RESHOW_WINDOW_S (a turn restarted by more words) posts once. True = posted."""
    try:
        ws = _work_mod()
        if ws is None or not ws.enabled() or not _flag_on("CRISSA_WORK_PAGE_RESHOW") or not work_reshow_heard(asked):
            return False
        from . import local_docs
        if not local_docs._is_user():
            return False
        base = _work_base(conductor_url)
        if not base:
            return False
        now = time.time()
        if now - _RESHOW["t"] < RESHOW_WINDOW_S:
            return False
        _RESHOW["t"] = now
        res = _post_tool(conductor_url, {"name": "display", "arguments": {"what": "page", "url": base + "/work",
                                                                           "title": "Work on screen"}}, timeout=5.0, post=post)
        return str(res).startswith("shown")
    except Exception:  # noqa: BLE001 - the page is never worth a failed turn
        return False


def work_begin(asked: str) -> bool:
    """At the start of a turn's tool rounds: the mode is armed for this turn only when the switch is on, the User's
    words asked for it AND the asker is the identified User (a guest never gets it). Returns the armed state."""
    ws = _work_mod()
    from . import job_hold, local_docs
    _ASKED["t"] = str(asked or "")                  # 14 Dec live run 2: what the User asked this turn (the skill page rule reads it)
    _jh = job_hold.on() and local_docs._is_user()   # part S: the shortcut and the wide phrases are the identified User's only
    if _jh and _WOS["armed"] and not _WOS["dead"] and job_hold.record_note(is_user=True):
        return True                                 # part S item 3: armed once, armed for the whole job (the record is the job)
    _WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    _job = _jh and bool(job_hold.record_note(is_user=True))
    if ws is None or not ws.enabled() or not (work_on_screen_heard(asked) or (_jh and ws.heard(asked, wide=True, job=_job))):
        return False
    if not local_docs._is_user():
        return False
    _WOS.update(armed=True, new_job=True)
    return True


def work_auto(calls_done) -> bool:
    """(14 Dec; CRISSA_WORK_ON_SCREEN_AUTO, default on) A DOCUMENT JOB arms the sheet by itself: the first local document tool
    call (list_documents, read_document, fill_template; a lone calculate arms nothing) in the calls about to run, in ANY round of the turn,
    from the identified User only; a guest, the off switch or a refused sheet never. Armed before the call runs, so the
    sheet opens on the first step (the player's first step opens it), not at the wrap-up. True = armed now."""
    try:
        if _WOS["armed"] or _WOS["dead"]:
            return False
        ws = _work_mod()
        if ws is None or not ws.auto_on():
            return False
        from . import job_hold, local_docs
        if not local_docs._is_user():
            return False
        if not any(str((c or {}).get("name") or "") in job_hold.DOC_TOOLS for c in (calls_done or [])):
            return False
        _WOS.update(armed=True, new_job=(_WOS["sent"] == 0), dead=False)
        return True
    except Exception:  # noqa: BLE001 - the sheet is never worth a failed tool
        return False


def work_round(n: int) -> None:
    _WOS["round"] = int(n or 0)


def work_end() -> None:
    _WOS.update(armed=False, new_job=False)


def _work_base(conductor_url: str) -> str:
    from urllib.parse import urlsplit
    u = urlsplit(str(conductor_url or ""))
    return "%s://%s" % (u.scheme or "http", u.netloc) if u.netloc else ""      # no address = no send (never a guessed port)


def _work_display_result(args) -> str | None:
    """While the mode is armed the wrap-up page is a step of the replay at /work, not a card that moves the window to the
    letter. The brain is told exactly what the display tool would have told it; None = show it the usual way."""
    zd = _lib()
    if zd is None or not isinstance(args, dict):
        return None
    p = zd.plan(args)
    if p.get("error") or p.get("what") != "document":
        return None
    if doc_autotext_on() and str(args.get("shape") or "").strip().lower() == "reader":
        return None                                 # explicit Reader mode opens on screen rather than being swallowed by /work
    return zd.shown_line(p)                         # the display tool's own sentence: one source


def _work_emit(c: dict, args, result, detail, conductor_url: str, post=None) -> bool:
    """Send one step event for one finished tool call. Never raises, never changes the result; True when sent."""
    if not _WOS["armed"] or _WOS["dead"]:
        return False
    try:
        ws = _work_mod()
        if ws is None or not ws.enabled():
            return False
        step = ws.build_step(str(c.get("name") or ""), args if isinstance(args, dict) else {}, str(result or ""),
                             detail, _WOS["round"])
        if step is None:
            return False
        body = {"step": step}
        if _WOS["new_job"]:
            body["new_job"] = True
        base = _work_base(conductor_url)
        if not base:
            return False                            # no player address: nothing is sent, quietly
        url = base + "/v1/work-step"
        if post is not None:
            r = post(url, body)
        else:
            req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"},
                                         method="POST")
            with urllib.request.urlopen(req, timeout=WORK_SEND_TIMEOUT_S) as resp:
                r = json.loads(resp.read().decode() or "{}")
        if not (isinstance(r, dict) and r.get("ok")):
            _WOS["dead"] = True                     # the player said no (off, or full): stop trying for this job
            return False
        _WOS["new_job"] = False
        _WOS["sent"] += 1
        return True
    except Exception as exc:  # noqa: BLE001 - a failed send is logged and never fails the tool
        _WOS["dead"] = True
        print("[work-on-screen] step not sent: %s" % type(exc).__name__, flush=True)
        return False


# THE FILL JOB ON THE WORK PAGE (b30 12-19, CRISSA_JOB_WORK_STEPS, default 1; 0 = notes only, as before). A background fill job started by
# the identified User sends each real step (documents read, sums, the fill, the check) as the same step kinds the in-turn tools send, and holds
# the sheet for the work page while it runs. In memory only; a failed send marks the job's sheet dead and the job goes on.
_JOBW: dict = {}


def job_work_on() -> bool:
    """Kill switch CRISSA_JOB_WORK_STEPS (default 1; 0 = a fill job tells the work page its one-line notes only, the Board as before)."""
    return str(os.environ.get("CRISSA_JOB_WORK_STEPS", "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _job_record_now() -> bool:
    """A document job is in hand or was lately (the work page's own job, or the turn's job record)."""
    if any(time.time() - e.get("t", 0) < JOB_RECORD_S for e in _JOBW.values()):
        return True
    return _in_a_document_job()


def job_sheet_held() -> bool:
    """The work page holds the sheet for a running fill job (the ONE place that decides Board or work page)."""
    return job_work_on() and any(e["live"] and e["up"] and not e["dead"] for e in _JOBW.values())


def put_board(conductor_url: str, text: str, *, timeout: float = 5.0, post=None, explicit: bool = False) -> bool:
    """The Board on the sheet: the ONE road. While a fill job holds the sheet for the work page it is not taken (the Board's file still
    changes); the User's own plain ask for it (explicit) always shows it. True = shown."""
    if not explicit and job_sheet_held():
        return False
    show_document(conductor_url, "Board", text, timeout=timeout, post=post)
    return True


_JWLOG = {"fn": None}


def set_job_work_log(fn) -> None:
    """The bridge's own log writer (one row per job_work decision); None = no log (tests set their own)."""
    _JWLOG["fn"] = fn


def _jw_row(ev: str, jid: str, ok: bool, why: str = "", **more) -> bool:
    """ONE log row per job_work decision (event job_work: ev, jid, ok, why refused), so the log answers 'why no work page' next time."""
    try:
        fn = _JWLOG["fn"]
        if fn is not None:
            row = {"event": "job_work", "ev": ev, "jid": jid, "ok": bool(ok), "why": why}
            row.update(more)
            fn(row)
    except Exception:  # noqa: BLE001 - a log row is never worth a failed job
        pass
    return bool(ok)


def open_work_page(conductor_url: str, post=None) -> bool:
    """Put the work page on the sheet now (the same display call the player makes for its first step). The player opens it only for the
    FIRST step of a buffer; when this turn's own steps already filled it and the Board (or an artifact) took the sheet since, a new job's
    steps would run unseen. True = asked and answered."""
    try:
        c = Calls()
        base = _work_base(conductor_url)
        if not base:
            return False
        c.fold([{"index": 0, "id": "work_page", "function": {"name": "display", "arguments": json.dumps(
            {"what": "page", "url": base + "/work", "title": "Work on screen"})}}])
        ran = run(c, conductor_url, post=post)
        return bool(ran) and not str(ran[0].get("result") or "").startswith("NOT DONE")
    except Exception:  # noqa: BLE001
        return False


def job_work(ev: str, jid: str, conductor_url: str, post=None, **kw) -> bool:
    """begin | step | link | end | active. Never raises; True = done / sent / yes. Every decision leaves one 'job_work' log row."""
    try:
        if not job_work_on():
            return _jw_row(ev, jid, False, "switch CRISSA_JOB_WORK_STEPS is off")
        ws = _work_mod()
        if ws is None:
            return _jw_row(ev, jid, False, "no work-steps module")
        if not ws.enabled():
            return _jw_row(ev, jid, False, "CRISSA_WORK_ON_SCREEN is off")
        e = _JOBW.get(jid)
        if ev == "begin":
            from . import local_docs
            if not local_docs._is_user():
                return _jw_row(ev, jid, False, "the asker is not the identified User")
            for k in [k for k, v in _JOBW.items() if time.time() - v.get("t", 0) > 86400]:
                _JOBW.pop(k, None)
            ttl = str(kw.get("title") or "the document job")[:120]
            msg = "Document job started: %s. Every step shows here as it happens." % ttl
            fresh = (_WOS["sent"] == 0)
            ok = job_step_send({"round": 0, "tool": "job", "title": msg[:160], "stage": "note", "highlight": "", "source_ref": "",
                                "flag": "", "payload": {"message": msg}, "ts": time.time()}, conductor_url, post,
                               new_job=fresh)
            _JOBW[jid] = {"live": True, "up": ok, "dead": not ok, "t": time.time()}
            reopened = False
            if ok and not fresh:                         # this turn's own steps already opened the page: the sheet may hold another page now
                reopened = open_work_page(conductor_url, post)
            return _jw_row(ev, jid, ok, "" if ok else "the player did not take the first step", reopened=reopened)
        if ev == "link":                                 # the job's checker: the same sheet, the same job
            other = str(kw.get("other") or "")
            if e and other and e["up"] and not e["dead"]:
                _JOBW[other] = {"live": True, "up": True, "dead": False, "t": time.time()}
                return _jw_row(ev, jid, True, "", other=other)
            return _jw_row(ev, jid, False, "no live work page for this job" if not e else "the work page is down or the checker is not named",
                           other=other)
        if e is None:
            return _jw_row(ev, jid, False, "the job never began on the work page") if ev != "active" else False
        if ev == "end":
            e["live"] = False
            return _jw_row(ev, jid, True)
        if ev == "active":
            return bool(e["live"] and e["up"] and not e["dead"])
        if ev == "step":
            if not (e["live"] and e["up"] and not e["dead"]):
                return _jw_row(ev, jid, False, "the job's work page is %s" % ("over" if not e["live"] else "down"))
            step = ws.build_step(str(kw.get("tool") or ""), kw.get("args") if isinstance(kw.get("args"), dict) else {},
                                 str(kw.get("result") or ""), kw.get("detail"), 0)
            if step is None:
                return _jw_row(ev, jid, False, "not a step (%s)" % str(kw.get("tool") or "")[:40])
            if not job_step_send(step, conductor_url, post):
                e["dead"] = True                         # the player said no or did not answer: stop trying for this job
                return _jw_row(ev, jid, False, "the player did not take the step", stage=str(step.get("stage") or ""))
            e["t"] = time.time()
            return _jw_row(ev, jid, True, "", stage=str(step.get("stage") or ""))
    except Exception as exc:  # noqa: BLE001 - the page is never worth a failed job
        return _jw_row(ev, jid, False, "error %s" % type(exc).__name__)
    return _jw_row(ev, jid, False, "unknown event")


def job_step_send(step: dict, conductor_url: str, post=None, new_job: bool = False) -> bool:
    """(build 30, T5) One small 'note' step of a BACKGROUND job on the work page, while CRISSA_WORK_ON_SCREEN is on. Never raises, never
    touches the turn's own work state; True when the player took it."""
    try:
        ws = _work_mod()
        base = _work_base(conductor_url)
        if ws is None or not ws.enabled() or not base or not isinstance(step, dict):
            return False
        body = {"step": step}
        if new_job:
            body["new_job"] = True
        url = base + "/v1/work-step"
        if post is not None:
            r = post(url, body)
        else:
            req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"},
                                         method="POST")
            with urllib.request.urlopen(req, timeout=WORK_SEND_TIMEOUT_S) as resp:
                r = json.loads(resp.read().decode() or "{}")
        return bool(isinstance(r, dict) and r.get("ok"))
    except Exception:  # noqa: BLE001 - progress on the screen is never worth a failed job
        return False


def _auto_review(out: list, conductor_url: str, post=None) -> None:
    """(build 29 review loop, his ruling) Right after a fill that wrote a DRAFT, the bridge runs review_deliverable on it, with
    no brain choice (0.05 s on the invented deal), and hands the result to her as part of the fill's own result. Her own tool
    call stays for a re-review. A failure puts the review step on the work sheet; with no work sheet it clears the card."""
    try:
        from . import review_call, template_fill, job_hold
        w = template_fill.take_written()
        if not w or not review_call.loop_on() or not review_call._is_user():
            return
        from . import judge_call                    # build 30 (CRISSA_JUDGE_BACKGROUND): the judge is queued, the turn goes on
        if judge_call.on():
            jid = judge_call.enqueue_for(w["name"], w["out_dir"])
            if jid:
                out[-1]["result"] = str(out[-1]["result"]) + (
                    "\n\n--- THE CHECK IS QUEUED (%s) ---\nThe file is a DRAFT until the checker has cleared it in the background; "
                    "say plainly that it is a draft and that the check follows. Do not call review_deliverable for it yet." % jid)
                return
        res = review_call.run("review_deliverable", {"deliverable": w["name"]}, out_dir=Path(w["out_dir"]))
        rd = review_call.take_detail()
        out[-1]["result"] = str(out[-1]["result"]) + "\n\n--- THE CHECK RAN AT ONCE ---\n" + res
        job_hold.note_review(rd)
        sent = _work_emit({"name": "review_deliverable"}, {"deliverable": w["name"]}, res, rd, conductor_url, post)
        if rd.get("clear_sheet") and not sent:
            take_down(conductor_url, post=post)
    except Exception:  # noqa: BLE001 - the check is never worth a failed fill
        pass


def end_recheck(conductor_url: str, post=None) -> bool:
    """(14 Dec, live run 2; EAR_BRIDGE_JOB_END_RECHECK, default 1) At the job's end: when the draft's last check failed and a read or
    a sum was made after it, the bridge runs the check again, once (the brain is not relied on to ask), and the done line then
    reports the SECOND verdict. A failure of the check itself leaves the first verdict. True = it ran."""
    try:
        from . import job_hold, review_call
        draft = job_hold.recheck_due()
        if not draft or not review_call.on() or not review_call._is_user():
            return False
        res = review_call.run("review_deliverable", {"deliverable": draft})
        rd = review_call.take_detail()
        if not rd.get("deliverable"):
            return False
        job_hold.note_review(rd)
        sent = _work_emit({"name": "review_deliverable"}, {"deliverable": draft}, res, rd, conductor_url, post)
        if rd.get("clear_sheet") and not sent:
            take_down(conductor_url, post=post)
        return True
    except Exception:  # noqa: BLE001 - the done line is never worth a failed turn
        return False


def _is_user_now() -> bool:
    try:
        from . import local_docs
        return bool(local_docs._is_user())
    except Exception:  # noqa: BLE001
        return False


def run(calls: Calls, conductor_url: str, *, timeout: float = 20.0, post=None) -> list[dict]:
    """(part Q) _run, then the list of what went out (a no-op while CRISSA_PRIVACY_MODE is off)."""
    out = _run(calls, conductor_url, timeout=timeout, post=post)
    try:                                                # b30 RULE 1: fingerprints of his opened documents (never the text)
        from . import tool_gate_call as _tgc
        _tgc.note_local_text(out)
    except Exception:  # noqa: BLE001
        pass
    if privacy_calls.on():
        privacy_calls.after(out)
    return out


# A CUT OR UNPARSEABLE TOOL CALL IS NEVER RUN (b31 12-27, S100 part B; CRISSA_CUT_TOOL_CALL_NOT_RUN, default 1, 0 = as before).
# His live legal-demo try (10:35): the brain's 42-value fill_template call came back cut short (no valid JSON). The kit parsed it as {}, ran
# the tool with nothing (the answer named the wrong tool: 'read_document needs a file path.'), and sent the broken string back as the call's
# arguments, so the brain server refused the next request (400 'Assistant tool call function.arguments must be valid JSON.'). Now: the tool
# is not run; the brain gets ONE plain fact as the result (how many characters came, the finish reason when it is known, that nothing ran);
# the call goes back into the history as a well-formed call (arguments {}); one 'tool_call_cut' row keeps the facts.
CUT_ENV = "CRISSA_CUT_TOOL_CALL_NOT_RUN"


def cut_call_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(CUT_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def cut_call_row(c: dict, calls) -> dict:
    """The result row of a call whose arguments are not valid JSON: not run, one fact line, a well-formed call for the history."""
    raw = str(c.get("args") or "")
    fin = str(getattr(calls, "finish_reason", None) or "")
    line = ("The call to %s arrived incomplete: its arguments stop after %d characters and are not valid JSON%s, so it was not run and nothing "
            "was changed." % (c.get("name") or "the tool", len(raw), (" (the brain's answer ended with the finish reason \"%s\")" % fin) if fin else ""))
    try:
        fn = _JWLOG["fn"]
        if fn is not None:
            fn({"event": "tool_call_cut", "name": str(c.get("name") or ""), "args_chars": len(raw), "finish": fin or None, "tail": raw[-60:]})
    except Exception:  # noqa: BLE001 - a log row is never worth a failed turn
        pass
    return dict(c, args="{}", result=line, cut_call=True)


COULD_NOT_FINISH = "I couldn't finish that."       # the kit's existing could-not-finish line (the stream ask's error road says the same words)


def _cut_fill_short(c: dict, calls, row: dict) -> dict:
    """S100 mend 1 point 1 (CRISSA_FILL_SHORT_CALL): a cut fill_template call whose template path can be read from its arguments so far starts
    the job the short call starts (1), or is logged as would (report). Anything else: the cut row as it is."""
    try:
        if c.get("name") != "fill_template":
            return row
        from . import job_chain, template_fill
        mode = template_fill.short_call_mode()
        if mode == "0":
            return row
        p = calls.partial_arg("fill_template", "template_path") if hasattr(calls, "partial_arg") else ""
        if not p:
            return row
        if mode == "report":
            fn = _JWLOG["fn"]
            if fn is not None:
                fn({"event": "fill_cut_short_would", "template": os.path.basename(p)})
            return row
        res = job_chain.short_to_job({"template_path": p})
        if res:
            fn = _JWLOG["fn"]
            if fn is not None:
                fn({"event": "fill_cut_short_started", "template": os.path.basename(p)})
            return dict(row, result=res, cut_call=False, cut_job=True)
    except Exception:  # noqa: BLE001
        pass
    return row


def cut_names(ran) -> list:
    """The tools whose call was cut in these rows (a cut fill that started the job is not one)."""
    return [str(c.get("name") or "") for c in ran or [] if isinstance(c, dict) and c.get("cut_call")]


def cut_twice(names) -> str:
    """The name of a tool cut twice in one turn, else ''."""
    seen: set = set()
    for n in names or []:
        if n in seen:
            return n
        seen.add(n)
    return ""


# ONE ROW FOR EVERY BRAIN ANSWER (b31 12-27, S100 part B; CRISSA_BRAIN_FINISH_LOG, default 1, 0 = no row): the finish reason, the answer's
# length and the calls' argument lengths, so a call cut at the token cap is read off the log, not guessed (his 10:35 trace could not tell a cap
# from a stop). The finish reason is also set on the Calls object, where the cut-call line reads it.
FINISH_LOG_ENV = "CRISSA_BRAIN_FINISH_LOG"


def finish_log_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(FINISH_LOG_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def answer_row(payload: dict, kw: dict, out, err, ms: int) -> None:
    """Never raises; never changes the answer."""
    try:
        if not finish_log_on():
            return
        m = kw.get("meta")
        c = kw.get("calls")
        fin = (m or {}).get("finish_reason") if isinstance(m, dict) else None
        if c is not None:
            try:
                c.finish_reason = fin
            except Exception:  # noqa: BLE001
                pass
        fn = _JWLOG["fn"]
        if fn is None:
            return
        tools = []
        try:
            tools = [{"name": str(x.get("name") or ""), "args_chars": len(str(x.get("args") or ""))} for x in (c.done() if c is not None else [])]
        except Exception:  # noqa: BLE001
            pass
        row = {"event": "brain_answer", "finish": fin if isinstance(m, dict) else "unknown (no meta)", "max_tokens": (payload or {}).get("max_tokens"),
               "chars": len(str(out or "")), "tools": tools, "ms": ms,
               "thinking": ((payload or {}).get("chat_template_kwargs") or {}).get("enable_thinking")}
        if err is not None:
            row["error"] = "%s: %s" % (type(err).__name__, str(err)[:160])
        fn(row)
    except Exception:  # noqa: BLE001
        pass


def precall(name: str, args, out: list, mark_turn: bool = True) -> str | None:
    """THE DISPLAY TOOL'S OWN GATE, ONE FUNCTION (b31 12-27, S109 mend 7: moved out of _run unchanged, so the kit's own show of a finished
    deliverable (deliverable_shown) runs exactly the checks a tool call runs). None = the call may go; else the plain sentence that is its
    result. In order: the file skill's turn fence, the Office pause and its note rule, the desk pass pause, the tool pack's gate (a
    document read earlier in this round counts for a display), then the reader's lock and the secure mark on args (changed in place).
    `out` is this round's finished calls."""
    from . import file_skill_call as _fsk          # her file skill's turn fence (CRISSA_FILE_SKILL_TURN_FENCE): a private file and an outside call never share a turn
    _fence = _fsk.fence_check(name, args, mark_turn)
    if _fence is not None:
        return _fence
    if privacy_calls.on():                         # part Q: an outbound road pauses while Office holds documents open
        _paused = privacy_calls.gate(name, args)
        if _paused is not None:
            return _paused
        from . import office_clean
        _np = office_clean.gate_note_tools(name)           # part Q2: no note of an open document's text in Office
        if _np is not None:
            return _np
    from . import desk_round                       # (the desk) while a desk pass runs the outside roads are paused, with one plain sentence
    _dp = desk_round.outside_paused(name, args)
    if _dp is not None:
        return _dp
    from . import tool_gate_call                   # (12-14) the tools pack's Office gate: ONE decision from the tool's own declaration,
    if name == "display":
        tool_gate_call.note_local_text(out)        # b30 RULE 1: a document read earlier in this same round counts
    _tg = tool_gate_call.decide_call(name, args, "user" if _is_user_now() else "guest")   # for every tool round; report-only until armed
    if _tg is not None:                            # (CRISSA_TOOL_GATE=enforce): an undeclared tool is refused, a declared one paused
        return _tg
    privacy_calls.note_reader(name, args)          # build 31: in Office a declared reader of local text starts the lock (CRISSA_OFFICE_LOCK_ON_READ)
    if isinstance(args, dict):
        tool_gate_call.mark_secure(name, args)     # b30 RULE 1: his document on the card is marked; the Wall hides it if the room drops
    return None


DOC_AUTOTEXT_ENV = "CRISSA_DISPLAY_DOC_AUTOTEXT"
DOC_AUTOTEXT_MAX_AGE_S = 180.0
DOC_AUTOTEXT_FRESH_FALLBACK_S = 60.0
_DOC_ERR_PREFIXES = ("Refused", "read_document works only", "read_document stopped", "No part ", "NOT DONE:",
                     "Cannot", "Not found", "Intake (report only):")
_TITLE_STOP = frozenset({"the", "and", "for", "with", "from", "that", "this", "letter", "document", "file", "page",
                         "copy", "draft", "notes", "summary", "review", "reader", "new", "old"})


def doc_autotext_on(env=None) -> bool:
    """Kill switch CRISSA_DISPLAY_DOC_AUTOTEXT (default 1): fill empty display(what='document') text from path or recent read_document."""
    e = os.environ if env is None else env
    return str(e.get(DOC_AUTOTEXT_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _strip_source_header(text: str) -> str:
    s = str(text or "").replace("\r", "")
    while s:
        if s.startswith(("[Source:", "[intake_note]", "[mline]")):
            nl = s.find("\n")
            if nl < 0:
                return ""
            s = s[nl + 1:].lstrip("\n")
            continue
        break
    return s


def _match_tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", str(s or "").lower()) if len(t) >= 3 and t not in _TITLE_STOP}


def _deal_of_path(path: str) -> str:
    try:
        from . import review_ledger
        return review_ledger.deal_key(str(path or ""))
    except Exception:  # noqa: BLE001
        return os.path.dirname(str(path or ""))


def _pick_recent_read(title: str, out: list, now: float | None = None) -> tuple[str, str, bool]:
    """(path, text, from_facts) of the best matching successful read_document from this round (`out`) or job_facts._READS."""
    now = time.time() if now is None else now
    want = _match_tokens(title)
    out_rows: list[tuple[str, str]] = []
    for prev in reversed(out or []):
        if str((prev or {}).get("name") or "") != "read_document":
            continue
        raw_a = prev.get("args")
        try:
            pa = json.loads(raw_a or "{}") if isinstance(raw_a, str) else (raw_a if isinstance(raw_a, dict) else {})
        except ValueError:
            pa = {}
        if pa.get("list_only"):
            continue
        res = str(prev.get("result") or "")
        if res.strip() and not res.startswith(_DOC_ERR_PREFIXES):
            out_rows.append((str(pa.get("path") or ""), res))
    if out_rows:
        if len(out_rows) > 1 and want:
            best_p, best_t = max(
                out_rows,
                key=lambda pt: len(want & _match_tokens(os.path.basename(pt[0]))),
            )
            if want & _match_tokens(os.path.basename(best_p)):
                return best_p, best_t, False
        return out_rows[0][0], out_rows[0][1], False
    try:
        from . import job_facts
        with job_facts._LOCK:
            rows = [dict(r) for r in job_facts._READS if now - float(r.get("ts") or 0.0) <= DOC_AUTOTEXT_MAX_AGE_S]
    except Exception:  # noqa: BLE001
        return "", "", False
    rows = [r for r in rows if str(r.get("text") or "").strip() and not str(r.get("text") or "").startswith(_DOC_ERR_PREFIXES)]
    if not rows:
        return "", "", False
    if len(rows) > 1:
        if want:
            best = max(rows, key=lambda r: (len(want & _match_tokens(os.path.basename(str(r.get("path") or "")))), float(r.get("ts") or 0.0)))
            if want & _match_tokens(os.path.basename(str(best.get("path") or ""))):
                return str(best.get("path") or ""), str(best.get("text") or ""), True
        newest = max(rows, key=lambda r: float(r.get("ts") or 0.0))
        same_deal = len({_deal_of_path(str(r.get("path") or "")) for r in rows}) == 1
        if same_deal or (now - float(newest.get("ts") or 0.0) <= DOC_AUTOTEXT_FRESH_FALLBACK_S):
            return str(newest.get("path") or ""), str(newest.get("text") or ""), True
        return "", "", False
    newest = rows[0]
    return str(newest.get("path") or ""), str(newest.get("text") or ""), True


def _title_from_path(rpath: str) -> str:
    """Derive a clean human-readable display title from a document path."""
    base = os.path.basename(str(rpath or "").strip())
    if not base:
        return ""
    stem = os.path.splitext(base)[0]
    t = " ".join(re.sub(r"[_-]+", " ", stem).split()).strip()
    m = re.match(r"^\d{2}\s+(.+)$", t)
    if m and len(re.findall(r"[A-Za-z]", m.group(1))) >= 3:
        t = m.group(1).strip()
    if t and t == t.lower():
        t = t[0].upper() + t[1:]
    return t[:100].rstrip()


def _autotext_display_doc(args, out: list) -> tuple[bool, str | None]:
    """Populate args['text'] for display(what='document') when empty (identified User only).
    Returns (populated, refusal_message)."""
    if not doc_autotext_on() or not isinstance(args, dict):
        return False, None
    if str(args.get("what") or "").strip().lower() != "document" or str(args.get("text") or "").strip():
        return False, None
    from . import job_facts, local_docs, office_clean, review_ledger, tool_gate_call
    if not local_docs._is_user():
        return False, None
    path = str(args.get("path") or args.get("file") or "").strip()
    if path:
        _rpre = precall("read_document", {"path": path}, out, mark_turn=False)
        if _rpre is not None:
            return False, _rpre
        privacy_calls.note_open("read_document", {"path": path})
        office_clean.note_open()
        res = str(local_docs.run("read_document", {"path": path}))
        if not res.strip() or res.startswith(_DOC_ERR_PREFIXES):
            return False, None
        review_ledger.note_read({"path": path}, res)
        job_facts.note_ran([{"name": "read_document", "args": json.dumps({"path": path}), "result": res}])
        tool_gate_call.note_local_text([{"name": "read_document", "result": res}])
        args["text"] = _strip_source_header(res).strip()
        args["secure"] = True
        if args["text"] and not str(args.get("title") or "").strip():
            auto_t = _title_from_path(path)
            if auto_t:
                args["title"] = auto_t
        return bool(args["text"]), None
    rpath, rtext, from_facts = _pick_recent_read(str(args.get("title") or ""), out)
    if not rtext.strip():
        return False, None
    if from_facts:
        _rpre = precall("read_document", {"path": rpath} if rpath else {}, out, mark_turn=False)
        if _rpre is not None:
            return False, _rpre
    if rpath:
        privacy_calls.note_open("read_document", {"path": rpath})
    office_clean.note_open()
    tool_gate_call.note_local_text([{"name": "read_document", "result": rtext}])
    args["text"] = _strip_source_header(rtext).strip()
    args["secure"] = True
    if args["text"] and not str(args.get("title") or "").strip() and rpath:
        auto_t = _title_from_path(rpath)
        if auto_t:
            args["title"] = auto_t
    return bool(args["text"]), None


def _run(calls: Calls, conductor_url: str, *, timeout: float = 20.0, post=None) -> list[dict]:
    """Run each call at the conductor; [{id, name, args, result}]. A failure is a NOT DONE result, never raised."""
    from . import own_tools, skills, team, todo
    out = []
    _todo = list(calls.done())
    work_auto(_todo)                                   # (14 Dec) a document job arms the sheet by itself, before its first step
    for c in _todo:
        if skills.on():
            skills.note_call(c["name"])                # build 25: a web read in this turn refuses a skill save after it
        try:
            args = json.loads(c["args"] or "{}")
        except ValueError:
            if cut_call_on():                           # b31 12-27 (S100 B): a call cut short is never run as {} and never sent back as it came
                out.append(_cut_fill_short(c, calls, cut_call_row(c, calls)))
                continue
            args = {}
        _pre = precall(c["name"], args, out)           # b31 12-27 (S109 mend 7): the per-call checks are ONE function, the kit's own show of a deliverable calls it too
        if _pre is not None:
            out.append(dict(c, result=_pre, paused=True))
            continue
        if c["name"] == "display":
            _filled, _refusal = _autotext_display_doc(args, out)
            if _refusal is not None:
                out.append(dict(c, result=_refusal, paused=True))
                continue
            if _filled:
                _pre2 = precall(c["name"], args, out)  # re-run gates on populated text
                if _pre2 is not None:
                    out.append(dict(c, result=_pre2, paused=True))
                    continue
                from . import tool_gate_call as _tgc
                _room = _tgc.secure_room_check("display", str(args.get("text") or ""), _tgc.ROOM_TOOL_LINE)
                if _room is not None:                  # covers short local docs (< 24 chars) skipped by _chunks()
                    out.append(dict(c, result=_room, paused=True))
                    continue
                args["secure"] = True                  # local document text stays marked even when short (< 24 chars)
        if own_tools.wants_show(c["name"], args):      # 2026-11-29 (EAR_BRIDGE_WEB_READ_SHOW): the kit shows what it read
            out.append(_web_read_show(c, args, conductor_url, timeout=timeout, post=post))
            continue
        if team.handles(c["name"]):                    # 12-03: filed and answered at once; the job runs on its own
            out.append(dict(c, result=str(team.run(c["name"], args if isinstance(args, dict) else {}))[:4000]))
            continue
        if skills.handles(c["name"]) and isinstance(args, dict) and str(args.get("action") or "") in ("show", "read") \
                and skill_read_in_job_on() and (str(args.get("action")) == "read" or (_in_a_document_job() and not _asked_to_see_a_skill())):
            # (14 Dec live run 2) a skill she reads to follow it is one STEP of the work page, never a document on the sheet
            _nm, _lst = skills.resolve_name(args)
            if _nm:
                args = dict(args, name=_nm)
            res = str(skills.run(c["name"], dict(args, action="read")))[:4000]
            out.append(dict(c, result=res))
            _work_emit(c, args, res, None, conductor_url, post)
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
        from . import local_docs
        if local_docs.handles(c["name"]):              # build 29: local PDF/XLSX/DOCX reader (cap enforced in tool)
            privacy_calls.note_open(c["name"], args)   # part Q: a document is open now, shown or not
            from . import office_clean
            office_clean.note_open()                   # part Q2: the next log line already knows
            out.append(dict(c, result=str(local_docs.run(c["name"], args if isinstance(args, dict) else {}))))
            if c["name"] == "read_document" and local_docs._is_user():
                from . import review_ledger
                review_ledger.note_read(args if isinstance(args, dict) else {}, out[-1]["result"])   # the review loop's record
            _work_emit(c, args, out[-1]["result"], local_docs.take_detail(), conductor_url, post)
            continue
        from . import helpers_call
        if helpers_call.handles(c["name"]):            # build 30 T3/T4: helpers read whole documents side by side, cites checked
            _jobs = args.get("jobs") if isinstance(args, dict) else None
            for _j in (_jobs if isinstance(_jobs, list) else []):
                if isinstance(_j, dict) and str(_j.get("document") or "").strip():
                    privacy_calls.note_open("read_document", {"path": str(_j.get("document"))})   # part Q: each document is open now
            from . import office_clean
            office_clean.note_open()
            out.append(dict(c, result=str(helpers_call.run(c["name"], args if isinstance(args, dict) else {}))))
            _work_emit(c, args, out[-1]["result"], helpers_call.take_detail(), conductor_url, post)
            continue
        from . import practice_deal
        if practice_deal.handles(c["name"]):           # build 30: an INVENTED practice deal into a new documents folder (Home only, the tool checks)
            out.append(dict(c, result=str(practice_deal.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        from . import template_fill
        if template_fill.handles(c["name"]):           # build 29: bounded template fill (cap enforced in tool)
            from . import job_chain
            _tr = job_chain.talk_refill(args)             # b31 talk-refill (CRISSA_TALK_REFILL_ONE_ROAD): a list a job made is not re-written in talk; this road runs FIRST
            if _tr is not None and "result" in _tr:
                out.append(dict(c, result=_tr["result"]))
                continue
            _hand = job_chain.bulk_to_job(args) if _tr is None else None        # b30 12-18: a whole template from documents is the background job (one road)
            if _hand is None and _tr is None:
                _hand = job_chain.short_to_job(args)      # b31 12-27 (S100 C, CRISSA_FILL_SHORT_CALL): a template and no values is the same job; the kit reads the sources
            if _hand is not None:
                out.append(dict(c, result=_hand))
                continue
            privacy_calls.note_open(c["name"], args)
            from . import office_clean
            office_clean.note_open()
            _tf_args = (_tr["args"] if _tr is not None else args) if isinstance(args, dict) else {}
            _tf_roots = _tr.get("roots") if _tr is not None else None
            out.append(dict(c, result=str(template_fill.run(c["name"], _tf_args, roots=_tf_roots) if _tf_roots is not None else template_fill.run(c["name"], _tf_args))))
            if _tr is not None:
                job_chain.talk_refill_done(_tr)
                out[-1]["result"] = _tr["prefix"] + out[-1]["result"]
            try:                                          # b31 12-29: a fix of an open-loop draft keeps to the open-loop check, never the row review
                from . import open_loop
                if open_loop.on() and template_fill.WRITTEN.get("name"):
                    from . import open_loop_check
                    open_loop_check.carry_talk_fix(template_fill.WRITTEN["name"], template_fill.WRITTEN["out_dir"], _tr.get("rec") if _tr is not None else None)
            except Exception as exc:  # noqa: BLE001
                logging.getLogger(__name__).warning("talk fix: the new draft could not be marked (%s)", type(exc).__name__)
            _tf = template_fill.take_detail()
            from . import job_hold
            job_hold.note_fill(_tf)                       # part S item 4: the file's name and counts for the done line (dark)
            try:                                          # b30 12-23: the fact for speech_wins_work: this turn's template is written
                if isinstance(_tf, dict) and _tf.get("written"):
                    from . import work_warning
                    work_warning.STATE.fill_written()
            except Exception:  # noqa: BLE001
                pass
            _work_emit(c, args, out[-1]["result"], _tf, conductor_url, post)
            _auto_review(out, conductor_url, post)        # review loop: the exact check runs at once, no brain choice
            continue
        from . import review_call
        if review_call.handles(c["name"]):             # build 29 review loop: trace, re-add, stamp CHECKED or pull the sheet
            privacy_calls.note_open(c["name"], args)   # the reviewer opens the same documents under the same Office rules
            from . import office_clean
            office_clean.note_open()
            out.append(dict(c, result=str(review_call.run(c["name"], args if isinstance(args, dict) else {}))))
            _rd = review_call.take_detail()
            from . import job_hold as _jh
            _jh.note_review(_rd)                       # the turn's done line says checked or still a draft
            _sent = _work_emit(c, args, out[-1]["result"], _rd, conductor_url, post)
            if _rd.get("clear_sheet") and not _sent:   # a failed review pulls the card off the screen (the work sheet keeps its list)
                try:
                    take_down(conductor_url, post=post)
                except Exception:  # noqa: BLE001
                    pass
            continue
        from . import job_queue, judge_call
        if job_queue.handles(c["name"]):               # build 30 (CRISSA_JOB_QUEUE): a job that outlives the turn
            out.append(dict(c, result=str(job_queue.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        if judge_call.handles(c["name"]):              # build 30 (CRISSA_JUDGE_BACKGROUND): a person's APPROVED copy
            out.append(dict(c, result=str(judge_call.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        from . import board_call
        if board_call.handles(c["name"]):              # build 29: her board (one state file; the sheet shows every change)
            out.append(dict(c, result=str(board_call.run(c["name"], args if isinstance(args, dict) else {}))))
            _bt = board_call.take_changed()
            if _bt is not None:
                if _bt:
                    put_board(conductor_url, _bt, timeout=timeout, post=post)
                else:
                    try:
                        take_down(conductor_url, post=post)
                    except Exception:  # noqa: BLE001
                        pass
            continue
        from . import projects
        if projects.handles(c["name"]):                # build 30 (CRISSA_PROJECTS): a project folder and its plan; 'open' / a step re-shows the board
            out.append(dict(c, result=str(projects.run(c["name"], args if isinstance(args, dict) else {}))))
            _bt = board_call.take_changed()
            if _bt is not None:
                if _bt:
                    put_board(conductor_url, _bt, timeout=timeout, post=post)
                else:
                    try:
                        take_down(conductor_url, post=post)
                    except Exception:  # noqa: BLE001
                        pass
            continue
        from . import blackboard_call
        if blackboard_call.handles(c["name"]):         # build 30 (CRISSA_BLACKBOARD=1, dark): interactive spatial blackboard
            out.append(dict(c, result=str(blackboard_call.run(c["name"], args if isinstance(args, dict) else {}))))
            _ui = blackboard_call.take_ui()
            _act = _ui.get("action")
            if _act == "open":
                _base = _work_base(conductor_url)
                if _base:
                    try:
                        _u = _base + "/v1/blackboard/open"
                        if post is not None:
                            post(_u, {})
                        else:
                            _req = urllib.request.Request(_u, data=b"{}", headers={"Content-Type": "application/json"},
                                                          method="POST")
                            with urllib.request.urlopen(_req, timeout=2.5):
                                pass
                    except Exception:  # noqa: BLE001
                        pass
            elif _act == "artifact":
                _p = _ui.get("payload") or {}
                _post_tool(conductor_url, {"name": "display", "arguments": {
                    "what": "artifact", "title": str(_p.get("title") or "Blackboard"),
                    "html": str(_p.get("html") or "")}}, timeout=timeout, post=post)
            elif _act == "clear":
                try:
                    take_down(conductor_url, post=post)
                except Exception:  # noqa: BLE001
                    pass
            continue
        from . import impress_call
        if impress_call.handles(c["name"]):            # build 30 G3 (CRISSA_DESKTOP_CONTROL=1, dark): Layer A Impress UNO control
            out.append(dict(c, result=str(impress_call.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        from . import file_skill_call
        if file_skill_call.handles(c["name"]):         # build 29 her file skill: new folders / new text files, identified User only
            out.append(dict(c, result=str(file_skill_call.run(c["name"], args if isinstance(args, dict) else {}))))
            file_skill_call.take_detail()
            continue
        from . import mail_call
        if mail_call.handles(c["name"]):               # build 31: her mail (identified User only; Office pauses it; never the secret)
            out.append(dict(c, result=str(mail_call.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        from . import camera_call
        if camera_call.handles(c["name"]):             # build 31 (CRISSA_CAMERA_TOOL): room camera still frame, User only, nothing kept
            _cr = camera_call.run_with_meta(c["name"], args if isinstance(args, dict) else {})
            out.append(dict(c, result=str(_cr["result"]), camera_shape=dict(_cr.get("shape") or {})))
            continue
        from . import brain_flags_call
        if brain_flags_call.handles(c["name"]):        # build 32 §2 (CRISSA_PANEL_BRAIN_FLAGS): allowlisted Easy-mode brain flags
            out.append(dict(c, result=str(brain_flags_call.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        from . import model_registry_call
        if model_registry_call.handles(c["name"]):     # build 32 §3 (CRISSA_MODELS_REGISTRY): dynamic model registry
            out.append(dict(c, result=str(model_registry_call.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        from . import config_change_call
        if config_change_call.handles(c["name"]):      # build 32 §5 (CRISSA_PROPOSE_CONFIG_TOOL): switch config proposals
            out.append(dict(c, result=str(config_change_call.run(c["name"], args if isinstance(args, dict) else {}))))
            continue
        from . import desk_round
        if desk_round.handles(c["name"]):              # build 29 the desk: identified User only (the tool checks); the pass is its own process
            out.append(dict(c, result=str(desk_round.run(c["name"], args if isinstance(args, dict) else {}, player=_work_base(conductor_url) or None))))
            continue
        from . import calculate_call
        if calculate_call.handles(c["name"]):          # build 29: safe local math/finance (cap enforced in tool)
            out.append(dict(c, result=str(calculate_call.run(c["name"], args if isinstance(args, dict) else {}))))
            if calculate_call._is_user():
                from . import review_ledger
                review_ledger.note_calc(args if isinstance(args, dict) else {}, out[-1]["result"])
            _work_emit(c, args, out[-1]["result"], calculate_call.take_detail(), conductor_url, post)
            continue
        if todo.handles(c["name"]):                    # build 25: her own list, a plain file in her state home
            out.append(dict(c, result=str(todo.run(c["name"], args if isinstance(args, dict) else {}))[:4000]))
            continue
        if own_tools.handles(c["name"]):               # cut 15: her own tools run here, not at the conductor
            if c["name"] == "add_document":
                privacy_calls.note_open(c["name"], args)   # (12-14, gap 5) a local file read into recall opens a document too
                from . import office_clean
                office_clean.note_open()
            out.append(dict(c, result=str(own_tools.run(c["name"], args if isinstance(args, dict) else {}))[:8000]))
            continue
        if c["name"] == "display" and _WOS["armed"] and not _WOS["dead"]:
            _res = _work_display_result(args)
            if _res is not None and _work_emit(c, args, _res, None, conductor_url, post):
                out.append(dict(c, result=_res))          # the step carries the page; the card is not put up
                continue
        body = {"name": c["name"], "arguments": args if isinstance(args, dict) else {}}
        if c["name"] == "display" and isinstance(args, dict):     # b30 12-20 (CRISSA_PAGE_DRAFT_STAMP): the brain's own composed page is stamped by the tool
            try:
                from . import page_stamp
                body["arguments"] = page_stamp.apply(args)
            except Exception:  # noqa: BLE001 - a stamp that cannot be worked out is never a failed show
                body["arguments"] = {k: v for k, v in args.items() if k != "page_stamp"}
        out.append(dict(c, result=_post_tool(conductor_url, body, timeout=timeout, post=post)[:4000]))
        if c["name"] == "display":                    # the wrap-up page is the last step of the replay
            _work_emit(c, args, out[-1]["result"], None, conductor_url, post)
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


def reading_shape(dargs: dict) -> dict:
    """(b30 12-17, his 'yes put the Reader layout on') a READING's card opens in the Reader shape (landscape, two columns,
    half the Wall) when the page shapes are on (CRISSA_PAGE_SHAPES=1; off = the card as before). CRISSA_READING_SHAPE names
    another shape (letter / reader / slide); the default is reader. Used by every reading road: web_read show=true and
    the reading-source road (ear_bridge)."""
    rs = str(os.environ.get("CRISSA_READING_SHAPE") or "reader").strip().lower()
    if str(os.environ.get("CRISSA_PAGE_SHAPES") or "0").strip().lower() in ("1", "true", "yes", "on") and rs in ("letter", "reader", "slide"):
        dargs["shape"] = rs
    return dargs


def show_document(conductor_url: str, title: str, text: str, *, timeout: float = 5.0, post=None) -> str:
    """(build 25) put one text on her sheet by the display tool's own document call; its result line ('shown ...' or why
    not). Never raises."""
    try:
        return _post_tool(conductor_url, {"name": "display", "arguments": {"what": "document", "title": str(title)[:120],
                                                                           "text": str(text)}}, timeout=timeout, post=post)
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: %s" % type(e).__name__


def show_folder(conductor_url: str, title: str, html: str, markdown: str, *, timeout: float = 5.0, post=None) -> str:
    """(b30 12-18, S2) a folder's file list on her sheet: the display tool's own artifact call (a plain table) when HTML artifacts are
    on, else its document call with the same list as text. Local page only. Its result line; never raises."""
    try:
        lib = _lib()
        if lib is not None and lib.artifact_on():
            args = {"what": "artifact", "title": str(title)[:120], "html": str(html)}
        else:
            args = {"what": "document", "title": str(title)[:120], "text": str(markdown)}
        return _post_tool(conductor_url, {"name": "display", "arguments": args}, timeout=timeout, post=post)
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
    dargs = reading_shape({"what": "document", "title": doc["title"], "text": doc["text"]})
    res = _post_tool(conductor_url, {"name": "display", "arguments": dargs}, timeout=timeout, post=post)
    if not res.startswith("shown"):
        return dict(c, result=res[:4000])            # the screen refused it: her brain hears why, nothing is read
    from .own_tools import SHOW_LINE
    return dict(c, result=SHOW_LINE % (doc["title"], len(doc["text"].splitlines())), shown_doc=doc,
                display_args=json.dumps(dargs), display_result=res)


def follow_up(messages: list, said: str, ran: list[dict], *, shown_note: str | None = None, note: str = "",
              result_suffix: dict | None = None) -> list:
    """The messages for the ask after the tool: hers with the calls, then each result.
    shown_note (2026-11-27, todo_carry.SHOWN_READ_NOTE when he asked her to read it): the note a shown page carries in
    place of SHOWN_NOTE; note (todo_carry.after_tool_note): added to the LAST result. Both unset = as before.
    result_suffix (b30 12-22, spoken_source.suffix_for): {index in ran: text} added to the END of that result, after any shown note."""
    msgs = list(messages) + [{"role": "assistant", "content": said or None, "tool_calls": [
        {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["args"] or "{}"}}
        for c in ran]}]
    for _i, c in enumerate(ran):
        res = c["result"]
        if c.get("shown_doc"):
            if not c.get("no_shown_note"):              # b30 12-22 (EAR_BRIDGE_SHORT_READ_SAID): the empty line carries no read note
                res += shown_note or ""                 # 2026-11-29: the kit's own line; no "do not read it" note
        elif str(res).startswith("shown"):
            res += SHOWN_NOTE if shown_note is None else shown_note
        if result_suffix and _i in result_suffix:
            res = str(res) + result_suffix[_i]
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
SHOWN_MAX_TOKENS = 110
READ_ASK = re.compile(r"\b(?:read|say|tell)\b[^.?!]{0,30}\b(?:it|that|this|out|aloud|to me|the)\b|\bread\b", re.I)


def shown_short_on() -> bool:
    return str(os.environ.get("EAR_BRIDGE_SHOWN_SHORT", "1")).strip().lower() not in ("0", "off", "false", "no")


def shown_short_no_think_on(env=None) -> bool:
    """Kill switch EAR_BRIDGE_SHOWN_SHORT_NO_THINK (default 1): disable thinking on capped post-display replies."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_SHOWN_SHORT_NO_THINK", "1")).strip().lower() not in ("0", "off", "false", "no")


def short_after(ran: list[dict], user_text: str) -> int | None:
    """max_tokens for her answer after the tool: SHOWN_MAX_TOKENS when a page went up and he did not ask her to read."""
    if not shown_short_on() or not shown(ran) or READ_ASK.search(str(user_text or "")):
        return None
    return SHOWN_MAX_TOKENS


def shown(ran: list[dict]) -> bool:
    return any(str(c.get("result") or "").startswith("shown") for c in ran)
