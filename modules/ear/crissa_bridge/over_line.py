"""Said over her line (round 15 (b'), the User 2026-10-12: "I think 'one second' should be transmitted with offer to
cancel. LLM can process.").

While she speaks, his words without her name ("One second.", or anything else) were queued behind her line and heard
only when she finished (.101 13:14:43 and 13:14:53, "One second." twice, nothing). Now they go to her chat model at once,
marked as said over her current line - what she was answering, what she has said, where she is - with three actions:

    PAUSE     she stops now and waits ("go on" picks up where she stopped: the cancel record)
    STOP      she stops now and drops the rest
    CONTINUE  she carries on; his words are answered after her line (the old queue)

The model answers the action word first, then at most one short line for her to say after stopping. A model that does
not answer in time: a stop or a hold ("one second", "wait") pauses her; anything else is answered after her line. Her
name with a stop word stays the hard stop, at once (wake.barge_match, the house's name-interrupt).

THE HOUSE'S WAY: the house's agent redirects its live turn with the new words (its active-turn redirect);
a pack's Connect endpoint has no live turn to redirect, so the bridge asks once with a structured reply.
Switch EAR_BRIDGE_OVER_LINE = model (default) | stop (a stop or a hold alone stops her, nothing asked) | off (queue, as
before).
"""
from __future__ import annotations

import os
import re
from typing import Any, Callable

ACTIONS = ("PAUSE", "STOP", "CONTINUE", "IGNORE")
TIMEOUT_S = float(os.environ.get("EAR_BRIDGE_OVER_LINE_TIMEOUT_S", "6"))


def mode() -> str:
    v = os.environ.get("EAR_BRIDGE_OVER_LINE", "model").strip().lower()
    return v if v in ("model", "stop", "off") else "model"


def request_not_pause_on() -> bool:
    """Round 28: the model's PAUSE stands only for a stop or hold in his words. Kill EAR_BRIDGE_OVER_LINE_REQUEST_PAUSE=1."""
    return os.environ.get("EAR_BRIDGE_OVER_LINE_REQUEST_PAUSE", "0").strip().lower() in ("0", "false", "no", "off")


def pause_meaning_on() -> bool:
    return os.environ.get("EAR_BRIDGE_OVER_LINE_PAUSE_MEANING", "1").strip().lower() not in ("0", "false", "no", "off")


# what round 28 met as a "PAUSE": an ask for something done ("Could you display on the screen?", "put that up on the screen")
_ASK_FIRST = frozenset("""can could would will please show put display read open tell what why how where when who which
find play search look bring pull give make write send start turn go do let's print close check add remove
save set change switch try get type copy""".split())


def is_request(user: str) -> bool:
    """A question or an ask for something done (round 28's PAUSEs), not a hold or a correction."""
    t = " ".join((user or "").split()).strip()
    if not t:
        return False
    if t.endswith("?") or re.search(r"\bplease\b", t, re.I):
        return True
    first = re.findall(r"[a-z']+", t.lower())[:1]
    return bool(first and first[0] in _ASK_FIRST)


# round 18's listener words (crissa_ear.barge._BACKCHANNEL) and "huh" of "uh huh"
_LISTENER = frozenset(("yeah", "yes", "yep", "yup", "uh", "um", "uhhuh", "huh", "ok", "okay", "mm", "mmm", "hmm", "mmhmm",
                       "mhm", "mhmm", "right", "sure", "k", "kay", "ah", "oh"))


def listener_only(user: str) -> bool:
    """Every word a listener's (round 18's backchannel list), so nothing to decide."""
    if os.environ.get("EAR_BRIDGE_OVER_LINE_LISTENER", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    words = re.findall(r"[a-z]+", (user or "").lower().replace("-", ""))
    return bool(words) and all(w in _LISTENER for w in words)


# THE DECISION WITHOUT CONTINUE (2026-12-03, way (b) after the record test of f53416b1; foreman 02). "What time is it?"
# said over her reading came back CONTINUE: her model's greedy choice flips on how far into a sentence she is and on
# one punctuation mark. Measured off the air on her brain (30 phrases, 19 cells, 3 tries; share
# RESULT-20261203-over-line-matrix.md): the text below 0 red cells, every cell unanimous, 0 made-up answers; the old text
# 10 red cells and 40 made-up clock times. It withdraws CONTINUE: a request or question over her is STOP, a hold or a
# bare rejection is PAUSE, side talk and "keep going" are IGNORE. Only the system text changes; the user turn, parse()
# and decide() do not. Switch EAR_BRIDGE_OVER_LINE_NO_CONTINUE: 1 = this text (on in the shipped defaults); anything
# else = the text before it, byte for byte. Read per call.
NO_CONTINUE_SYSTEM = 'You are speaking aloud right now. The person you are talking to has just said something over you. Decide what happens to your speech.\n\nThe first line is one word: PAUSE, STOP, CONTINUE, or IGNORE. Do not write CONTINUE. There is no choice that means keep speaking and answer him afterwards. For PAUSE or STOP, a second line may be one very short sentence as you stop, such as "Okay." It is not the answer. No second line after IGNORE.\n\nHow far you are into your line, and whether the cut ends with a period or a colon, do not matter.\n\nIGNORE if it was not said to you: listener\'s words (yes, okay, uh huh, right), remarks and exclamations ("oh wow look at that", "that\'s funny", "what a long chapter"), talk to someone else ("did you feed the cat?", "honey, can you grab the door?"). IGNORE also if he only tells you to keep this same speech going ("keep going", "go on", "finish it"). You are already doing that.\n\nPAUSE if he asks you, in any words, to wait, hold on, or let him speak ("wait", "hold on", "one second", "let me finish", "no, listen"), or if he only rejects the current thing ("that\'s the wrong one", "that\'s not what I asked").\n\nSTOP if he asks you a question or for a task other than the speech you are giving, or corrects you by naming what he wants instead ("what time is it?", "what is on my calendar", "look up the weather in Denver", "put that on the screen", "I need the weather in Denver", "no I dont want that report I want another"). STOP at every position in your line.'


# b30 STEP B2 (12-23; share BRIEF-20261223-b30-step-B-judges-get-evidence.md 3.2 / 3.3). The over-line judge may be told what the
# bridge measured about the voice (the facts line) and may answer OWN: "these words are my own speech coming back through the
# microphone". EAR_BRIDGE_OVER_LINE_FACTS = report (default) | 1 | 0. report and 0 change no message and no act (report adds one
# `would_line` field to the judge's log row, written by the bridge). 1 = the text below + the facts line + OWN as a first-line word.
# The print is a FACT the judge reads, never a gate: nothing here turns "not matched" into a refusal. The shipped text above stays
# byte for byte; this is a second constant used only in mode 1.
OWN_PARAGRAPH = ("OWN if the words are your own speech coming back through the microphone: they repeat or garble what you are "
                 "saying now, and the voice was not matched to the person.")
_IGNORE_END = "You are already doing that."
_HIS_SENTENCE = "The voice matched the person you are talking with."     # the facts line's sentence for a matched voice (a test pins it to the facts module)


def _with_own(text: str) -> str:
    out = text.replace("PAUSE, STOP, CONTINUE, or IGNORE. Do not write CONTINUE.", "PAUSE, STOP, CONTINUE, IGNORE, or OWN. Do not write CONTINUE.")
    out = out.replace("No second line after IGNORE.", "No second line after IGNORE or OWN.")
    out = out.replace(_IGNORE_END, _IGNORE_END + "\n\n" + OWN_PARAGRAPH, 1)
    return out


NO_CONTINUE_OWN_SYSTEM = _with_own(NO_CONTINUE_SYSTEM)


def facts_mode() -> str:
    """EAR_BRIDGE_OVER_LINE_FACTS = report (default) | 1 | 0. Anything else is report. Read per call."""
    v = os.environ.get("EAR_BRIDGE_OVER_LINE_FACTS", "report").strip().lower()
    return v if v in ("0", "1", "report") else "report"


def messages(user: str, where: dict[str, Any], request: str = "", facts: str | None = None) -> list[dict[str, str]]:
    """The judge's messages. `facts` (the facts line, "" for none known) is read ONLY in EAR_BRIDGE_OVER_LINE_FACTS = 1; in every
    other mode, and with facts=None, the messages are today's, byte for byte."""
    told = facts is not None and facts_mode() == "1"
    said = str(where.get("said") or "")[-400:]
    nxt = str(where.get("next_sentence") or "")
    sys = ("You are speaking aloud right now, and the person you are talking to has just said something over you. "
           "Decide what happens to your speech. Reply with exactly one of these words on the first line: PAUSE (stop "
           "now and wait; you will pick up where you stopped if asked), STOP (stop now and drop the rest), CONTINUE "
           "(keep speaking; you will answer him after), IGNORE (it was not said to you - he is talking to someone "
           "else or to himself; keep speaking and do not answer it). PAUSE when he asks you, in any words, to wait, hold on, "
           "let him speak, or says you have it wrong (\"that's not what I asked\", \"no, listen\", \"let me finish\"); a "
           "question or a request is never PAUSE - it is CONTINUE, or STOP when it replaces what you are saying. Side talk is "
           "IGNORE, never PAUSE or STOP: a listener's word (yes, okay, uh huh, right), a remark or an exclamation (\"oh wow "
           "look at that\", \"that's funny\"), and anything said to someone else in the room (\"did you feed the cat?\", "
           "\"honey, can you grab the door?\"). A request or question to you that changes what you should be doing now "
           "(\"print it up\", \"what model are you?\") is STOP. On the second "
           "line, optionally, one very short sentence to say right after you stop; nothing for CONTINUE or IGNORE.")
    if os.environ.get("EAR_BRIDGE_OVER_LINE_NO_CONTINUE", "").strip() == "1":
        sys = NO_CONTINUE_OWN_SYSTEM if told else NO_CONTINUE_SYSTEM
    elif told:
        sys = sys + "\n\n" + OWN_PARAGRAPH
    ctx = []
    if request:
        ctx.append('You were answering: "%s".' % request[:200])
    if said:
        ctx.append('You have said so far (its end): "%s".' % said)
    if nxt:
        ctx.append('You are in, or about to say: "%s".' % nxt[:200])
    if not told:
        ctx.append('Over your speech he said: "%s".' % (user or "").strip()[:200])
        return [{"role": "system", "content": sys}, {"role": "user", "content": " ".join(ctx)}]
    heard = (user or "").strip()[:200]
    if str(facts).startswith(_HIS_SENTENCE):
        ctx.append('Over your speech the person you are talking with said: "%s".' % heard)
    else:
        ctx.append('While you were speaking, the microphone heard: "%s".' % heard)
    content = " ".join(ctx) + (("\n" + str(facts).strip()) if str(facts).strip() else "")
    return [{"role": "system", "content": sys}, {"role": "user", "content": content}]


def parse(reply: str | None, own: bool = False) -> tuple[str | None, str]:
    """(PAUSE | STOP | CONTINUE | IGNORE | None, the short line) from the model's reply. OWN is a first-line word only with own=True
    (EAR_BRIDGE_OVER_LINE_FACTS = 1, the judge having been told of it); otherwise an "OWN" reply is an unknown word, as before."""
    t = (reply or "").strip()
    if not t:
        return None, ""
    m = re.match(r"^\W*(PAUSE|STOP|CONTINUE|IGNORE%s)\b[\s:.,!-]*(.*)$" % ("|OWN" if own else ""), t, re.I | re.S)
    if not m:
        return None, ""
    say = " ".join(m.group(2).split())[:160]
    act = m.group(1).upper()
    return act, ("" if act in ("CONTINUE", "IGNORE", "OWN") else say)


def ask_words_mode() -> str:
    """EAR_BRIDGE_OVER_LINE_ASK_WORDS = report (default) | 1 (the word list decides, as before) | 0 (retired: the model's word
    stands). Anything else is report. Read per call."""
    v = os.environ.get("EAR_BRIDGE_OVER_LINE_ASK_WORDS", "report").strip().lower()
    return v if v in ("0", "1", "report") else "report"


def _list_road(act: str | None, say: str, user: str, stop_only: Callable[[str], bool] | None) -> dict[str, Any] | None:
    """The two branches the word list decides for a model PAUSE (today's road, unchanged); None = neither applies."""
    if act == "PAUSE" and pause_meaning_on() and not is_request(user):
        # HIS PAUSE IN OTHER WORDS STANDS (the User 2026-11-12: "if she hears my speech but without stop words, she can still
        # pause if the message asks for that in other words"): the model's PAUSE for words that are not a question or a
        # request ("that's not what I asked", "no, listen", "let me finish") pauses her - "go on" resumes. A request
        # still takes round 28's road below. Kill: EAR_BRIDGE_OVER_LINE_PAUSE_MEANING=0 (round 28 for every PAUSE).
        return {"action": "PAUSE", "say": say, "by": "model, a pause in other words"}
    if act == "PAUSE" and request_not_pause_on() and stop_only is not None and not stop_only(user):
        # round 28 (.101 2026-10-17 05:14: "Could you display on the screen?" -> PAUSE, she went PAUSED and every
        # later ask was dropped): a request is never a pause; it is answered right after her line
        # .101 round 28 15:08-15:09 (three asks "put that up on the screen" over her reading: the model said PAUSE each
        # time, this made them CONTINUE, and "after her line" was 4,000 characters away - the User: "she did not respond
        # to the imperative"): the model wanted to stop for a request, so she STOPS and does it now (the bridge
        # dispatches a STOP's request once she has stopped)
        return {"action": "STOP", "say": "", "by": "model, a request stops her line and is done now"}
    return None


def _attach_row(got: dict[str, Any], user: str, model_act: str) -> None:
    """Report only: one row when the word list changed the model's answer. Never raises; never changes the answer."""
    row: dict[str, Any] = {"event": "over_line_ask_rule", "text": (user or "")[:200], "model": model_act}
    try:
        today = str(got.get("action") or "")
        row.update(list_says=bool(is_request(user)), today=today, would=model_act)
        if today == model_act:
            return
    except Exception as e:  # noqa: BLE001 - today's road stands
        row["error"] = str(e)[:120]
    got["ask_rule_row"] = row


def decide(user: str, where: dict[str, Any], ask: Callable[[list], str | None], *, request: str = "",
           stop_only: Callable[[str], bool] | None = None, facts: str | None = None,
           own_class: str | None = None) -> dict[str, Any]:
    """{"action", "say", "by"}: the model's choice, else the fallback (a stop or a hold pauses; else continue).
    b30 step B2: `facts` = the facts line (None = not collected: today's road), read only in EAR_BRIDGE_OVER_LINE_FACTS = 1. An OWN
    answer (mode 1 only) comes back as action IGNORE with own=True; on a voice the ear matched to the person (`own_class` HIS) the
    print wins: IGNORE with own_vs_his=True and no own."""
    if mode() == "stop":
        stops = bool(stop_only and stop_only(user))
        return {"action": "PAUSE" if stops else "CONTINUE", "say": "", "by": "stop words"}
    try:                          # fault (kk) 12-05: her name over her answer is STOP by rule, never asked; dark
        from . import stop_by_name
        named = stop_by_name.rule(user)
    except ImportError:
        named = None
    if named:
        try:                      # b30 12-17 his rule (reading_keep.name_role): her name ABOUT her is no call; the model decides
            from . import reading_keep
            if reading_keep.about_mode() == "on" and reading_keep.name_role(user) == "about":
                named = None
        except Exception:  # noqa: BLE001 - today's rule
            pass
    if named:
        return named
    try:                          # b30 12-17 his rule: a backchannel over her is posted, never a stop (reading_keep)
        from . import reading_keep
        if reading_keep.backchannel_mode() == "on" and reading_keep.backchannel(user):
            return {"action": "IGNORE", "say": "", "by": "a backchannel"}
    except Exception:  # noqa: BLE001 - today's rule
        pass
    if listener_only(user):
        # A LISTENER'S WORD NEVER STOPS HER (the User 2026-11-10: "yes, okay, uh huh" over her line never cut her; measured
        # 2026-11-12 on her ops model: "Yes.", "Uh huh.", "Mm-hmm, right." each came back PAUSE). Not asked. Kill:
        # EAR_BRIDGE_OVER_LINE_LISTENER=0.
        return {"action": "IGNORE", "say": "", "by": "a listener's word"}
    reply = None
    msgs = None
    try:
        msgs = messages(user, where, request, facts=facts) if facts is not None else messages(user, where, request)
        reply = ask(msgs)
    except Exception:  # noqa: BLE001 - the fallback decides
        reply = None
    own_told = bool(msgs) and facts_mode() == "1" and OWN_PARAGRAPH in str(msgs[0].get("content") or "")
    act, say = parse(reply, own=own_told)
    if act == "OWN":
        if own_class == "HIS":
            return {"action": "IGNORE", "say": "", "by": "model, own speech, but the voice matched the person (the print wins)",
                    "own_vs_his": True}
        return {"action": "IGNORE", "say": "", "by": "model, own speech", "own": True}
    if act == "PAUSE" and ask_words_mode() == "0":
        # b30 step B3 (12-23): the word list is retired; the model's PAUSE stands whatever the words are (is_request is not asked)
        return {"action": "PAUSE", "say": say, "by": "model, the word list retired"}
    got = _list_road(act, say, user, stop_only)
    if got is not None:
        if act == "PAUSE" and ask_words_mode() == "report":
            _attach_row(got, user, act)
        return got
    if act:
        return {"action": act, "say": say, "by": "model"}
    stops = bool(stop_only and stop_only(user))
    return {"action": "PAUSE" if stops else "CONTINUE", "say": "", "by": "fallback"}
