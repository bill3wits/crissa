"""CRISSA_CONSIDER DEFAULTS TO OFF (12-23: a report mode never adds a brain call during a turn; "report" and "on" stay values a person may set).

consider: her short think before she answers (conversation mechanics step 3, the User's brief 2026-11-12), REPORT-ONLY first.

The brief: "One short structured ask of her model, run beside the speculative draft inside the existing turn.final_s 2.0 s window:
Done? / Meant (one line) / To me? / Tone (+ at most one tag). Not done -> hold her mouth, listen up to 3.5 s more, drop the draft,
show a listening mark. Meaning unclear -> one short question. Not to me -> nothing. Over 1.5 s -> skipped, she speaks as today."
And: "No filler opener: her first clause carries content (every reply on 11-12 opened 'Understood' / 'I understand' / 'I hear you'
at 98-664 ms)." And: "Measure the ask's latency on her current brain before arming it. A turn judged not done never runs a tool."

This module is the pure part: the ask's messages, its parse, and what she WOULD do (`would`). The bridge runs it beside her
speculative turn and LOGS it (event "consider": the four answers, the ask's ms, `would`, and later what she actually did) - it
changes nothing while CRISSA_CONSIDER is "report" (a person may set it; since 12-23 the default is "off": a report mode
never adds a brain request during a turn, and "report" spent one on every turn). "on" is the armed mode, built later
from the day's report; "off" asks nothing.
"""
from __future__ import annotations

import json
import os
import re

BUDGET_S = 1.5            # an answer later than this is skipped: she speaks as today
LISTEN_MORE_S = 3.5       # not done: how long she would listen on
MAX_TOKENS = 80
TONES = ("calm", "curious", "warm", "playful", "firm", "urgent", "upset", "tired", "unsure")

SYSTEM = (
    "You judge one turn a person just said to Crissa, a voice assistant, before she answers. Reply with ONE line of JSON and "
    "nothing else: {\"done\": true|false, \"meant\": \"<what they meant, at most 12 words>\", \"to_me\": true|false, "
    "\"tone\": \"<one word>\", \"tag\": \"<one optional word or empty>\", \"unclear\": true|false}. "
    "done: false when the words stop mid-thought (a dangling 'for you to.', 'decide on and.', 'and then', a list that stops), "
    "true when it is a whole sentence or question. to_me: false when the words are said to someone else in the room. "
    "unclear: true only when the meaning cannot be known and one short question to them would settle it. "
    "tone: one of " + ", ".join(TONES) + ".")


def mode(env=None) -> str:
    """'off' (DEFAULT: ask nothing), 'report' (ask and log, change nothing), 'on' (armed; not built yet). Default off since 12-23: a
    report mode never adds a brain call during a turn (the house rule); 'report' costs one extra request on every turn."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_CONSIDER", "off") or "off").strip().lower()
    return v if v in ("report", "on", "off") else "off"


def messages(user: str, her_last: str = "") -> list:
    ctx = ("Crissa had just said: \"%s\"\n" % " ".join(str(her_last).split())[:300]) if her_last else ""
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": ctx + "They said: \"%s\"" % " ".join(str(user).split())[:600]}]


def parse(raw: str | None) -> dict | None:
    """The ask's one line of JSON -> {done, meant, to_me, tone, tag, unclear}; None when it cannot be read."""
    if not raw:
        return None
    m = re.search(r"\{.*\}", str(raw), re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict) or "done" not in d:
        return None
    tone = str(d.get("tone") or "").strip().lower()[:20]
    return {"done": bool(d.get("done")), "meant": " ".join(str(d.get("meant") or "").split())[:120],
            "to_me": bool(d.get("to_me", True)), "tone": tone, "tag": str(d.get("tag") or "").strip()[:20],
            "unclear": bool(d.get("unclear"))}


# A WHOLE QUESTION IS NEVER HELD (crissa-38 2026-11-12, from the replay: "Hey, what model are you?" was read as not done and
# would have waited 3.5 s): a turn the ASR ends with "?", or one that opens like a question and ends on a full stop, is done whatever
# the ask says. Kill CRISSA_CONSIDER_QUESTION_GUARD=0.
QUESTION_OPENERS = ("what", "why", "how", "when", "where", "who", "which", "whose", "can you", "could you", "would you", "will you",
                    "do you", "did you", "does", "is it", "is that", "is there", "are you", "should i", "should we", "may i")
DANGLING = {"and", "or", "but", "to", "for", "of", "the", "a", "an", "so", "like", "with", "about", "maybe", "my", "your", "if",
            "because", "that", "then", "on", "in", "at", "from"}
_LEAD = re.compile(r"^\s*((hey|okay|ok|so|and|but|well|oh|crissa|chrissa|krissa|cressa|krista|chris)[\s,.!]+)+", re.I)


def question_guard_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_CONSIDER_QUESTION_GUARD", "1")).strip().lower() not in ("0", "off", "false", "no")


def whole_question(user: str) -> bool:
    t = " ".join(str(user or "").split())
    if not t:
        return False
    if t.endswith("?"):
        return True
    core = _LEAD.sub("", t).lower()
    last = re.sub(r"[^a-z']", "", core.split()[-1]) if core.split() else ""
    if last in DANGLING:                           # "Which one should we decide on and." trails off: not a whole question
        return False
    return t.endswith(".") and any(core.startswith(o + " ") for o in QUESTION_OPENERS) and len(core.split()) >= 3


def would(got: dict | None, ms: float | None, user: str = "") -> str:
    """What she would do, in the brief's order: skipped (no answer, or over budget) -> speak as today; not to me -> nothing;
    not done -> hold and listen (never a whole question); unclear -> one short question; else speak."""
    if got is None or ms is None or ms > BUDGET_S * 1000.0:
        return "skipped"
    if not got["to_me"]:
        return "ignore"
    if not got["done"] and not (question_guard_on() and whole_question(user)):
        return "hold"
    if got["unclear"]:
        return "ask"
    return "speak"


# NO FILLER OPENER (the brief): her reply's first clause carries content. Report-only too: the bridge logs a reply that opens
# with one of these (event "filler_opener"); the prompt change is armed with the rest.
FILLER = re.compile(r"^\s*(understood|i understand|i hear you|got it|sure thing|of course|absolutely|okay so|alright so|"
                    r"great question|good question|i see)\b[\s,.!-]*", re.I)


def filler_opener(reply: str) -> str:
    """The filler words a reply opens with, '' when its first clause is content."""
    m = FILLER.match(str(reply or ""))
    return m.group(1) if m else ""


# ---- step 3's feature row helpers (report-only; nothing decides from them yet) -------------------------------------------
import collections as _collections
import threading as _threading
import time as _time

_LEVELS: "_collections.deque" = _collections.deque(maxlen=50)     # his own turns' rms_db
_TOPIC: "_collections.deque" = _collections.deque(maxlen=3)       # his last turns' text vectors (the running topic)
_EMB: dict = {"obj": None, "tried": False, "why": ""}
_EMB_LOCK = _threading.Lock()


def level_median(level, his: bool) -> float | None:
    """His running median level BEFORE this turn (so the row says how much louder or softer this one is); this turn joins it
    when it is his. None until 5 of his turns are in."""
    med = None
    if len(_LEVELS) >= 5:
        v = sorted(_LEVELS)
        med = float(v[len(v) // 2])
    if his:
        try:
            _LEVELS.append(float(level))
        except (TypeError, ValueError):
            pass
    return med


def _embedder():
    """The knowledge module's ONE text embedder (modules/knowledge locks/embedding.json: intfloat/multilingual-e5-small, MIT, onnx
    on the CPU) - reused, never a second model. None (with why) when this Python cannot load it."""
    with _EMB_LOCK:
        if _EMB["tried"]:
            return _EMB["obj"]
        _EMB["tried"] = True
        try:
            import sys
            from pathlib import Path
            kn = Path(__file__).resolve().parents[2] / "knowledge"
            if kn.is_dir() and str(kn) not in sys.path:
                sys.path.insert(0, str(kn))
            from crissa_knowledge import embed as _E          # noqa: PLC0415
            ok = _E.available()
            if not (ok or {}).get("ok"):
                _EMB["why"] = "embedder unavailable: %s" % (ok or {}).get("why")
                return None
            _EMB["obj"] = _E.Embedder()
        except Exception as e:  # noqa: BLE001
            _EMB["why"] = "no text embedder in this Python: %s" % type(e).__name__
        return _EMB["obj"]


def _vec(emb, text: str):
    import numpy as np
    raw = emb.embed_query(" ".join(str(text).split())[:600])
    if raw is None:
        return None
    v = np.frombuffer(raw, dtype=np.float32) if isinstance(raw, (bytes, bytearray)) else np.asarray(raw, dtype=np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else None


def relatedness(user: str, her_last: str) -> dict:
    """The non-sequitur test: cosine of his words to her last line and to the running topic (his last 3 turns), with the ms it took."""
    emb = _embedder()
    if emb is None:
        return {"to_her_line": None, "to_topic": None, "why": _EMB["why"]}
    import numpy as np
    t = _time.perf_counter()
    u = _vec(emb, user)
    h = _vec(emb, her_last) if her_last else None
    topic = np.mean(list(_TOPIC), axis=0) if _TOPIC else None
    out = {"to_her_line": (round(float(u @ h), 3) if u is not None and h is not None else None),
           "to_topic": (round(float(u @ (topic / np.linalg.norm(topic))), 3) if u is not None and topic is not None else None),
           "ms": round((_time.perf_counter() - t) * 1000, 1)}
    if u is not None:
        _TOPIC.append(u)
    return out
