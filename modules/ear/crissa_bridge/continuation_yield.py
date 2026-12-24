"""THE REST OF HIS TURN (build 30, 12-16): she can take a few words but should not complete.

His ruling 12-16 ~13:05 (after her answer went on over his continuation): "she can take a few words but really should not
complete". The fault (13:03): his turn was closed by a 1.16 s pause, she began her answer, his continuation came about three
seconds after her first sound, was tagged side_talk_to_her / over_her_answer, her model judged it IGNORE (over_line), and she
finished her whole answer over him.

THE RULE (narrow): within YIELD_WINDOW_S of the first sound of an answer, the SAME speaker who owned the turn she is answering
says words that are not an acknowledgement and not a stop word: those words are THE REST OF HIS TURN. They are never put to the
over-line ask. She stops at the end of the piece she is on (at most PIECE_MAX_S later), the cancel record is written the usual
way (cancels.record: the next turn carries what she was answering, what she had said, where she stopped), and ONE user turn,
his first part and his continuation joined, is asked once his words have ended (the ordinary quiet wait of a dispatch).

WHY THIS IS NOT THE 12-10 OPEN-RULE BREAK. The ear's open rule (over her voice only her name or a stop word cuts her) exists
because the ear cut her on her own voice and on room talk. That rule is untouched: nothing here is the ear's, and it is not an
any-word cut. It fires only when ALL hold: an answer of hers is open and her mouth has opened, his words began within a few
seconds of her first sound, they come from the turn's own speaker (voice print, else no stamp = not another voice, the session's
own follow rule), they are not her echo (word rule judge_words + text match against her lines), not a listener's word. After the
window the old road (over_line) judges as before.

Kill: EAR_BRIDGE_CONTINUATION_YIELD=0 (default 1). Kit name CRISSA_EAR_BRIDGE_CONTINUATION_YIELD after export.
Dials: EAR_BRIDGE_CONTINUATION_WINDOW_S (4.0), EAR_BRIDGE_CONTINUATION_PIECE_MAX_S (1.5), EAR_BRIDGE_CONTINUATION_MIN_WORDS (2).
"""
from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Callable

WINDOW_S = float(os.environ.get("EAR_BRIDGE_CONTINUATION_WINDOW_S", "4.0") or 4.0)
PIECE_MAX_S = float(os.environ.get("EAR_BRIDGE_CONTINUATION_PIECE_MAX_S", "1.5") or 1.5)
MIN_WORDS = int(os.environ.get("EAR_BRIDGE_CONTINUATION_MIN_WORDS", "2") or 2)
LEAD_S = 0.5                    # his speech may start this long before her first sound (the decode lags the sound)
MAX_PARTS_CHARS = 1200

# an acknowledgement is never the rest of a turn: over_line's listener words + thanks and the usual short answers
_ACK = frozenset(("yeah", "yes", "yep", "yup", "uh", "um", "uhhuh", "huh", "ok", "okay", "mm", "mmm", "hmm", "mmhmm", "mhm",
                  "mhmm", "right", "sure", "k", "kay", "ah", "oh", "thanks", "thank", "you", "got", "it", "great", "good",
                  "fine", "cool", "alright", "perfect", "nice", "correct", "exactly", "true", "agreed", "fair", "enough",
                  "no", "nope", "please", "much", "very", "so", "well", "that", "is", "s", "indeed", "gotcha", "understood"))

_LOCK = threading.Lock()
_TURN: dict[str, Any] = {}          # the turn she is answering: text, pid, at
_PEND: dict[str, Any] = {}          # a yield in progress: parts, started, meta


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_CONTINUATION_YIELD", "1")).strip().lower() not in ("0", "false", "no", "off")


def words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", (text or "").lower().replace("-", ""))


def ack_only(text: str) -> bool:
    """Every word an acknowledgement ('okay', 'yes', 'mm', 'thanks', 'got it'): never the rest of a turn."""
    w = [x.replace("'", "") for x in words(text)]
    return not w or all(x in _ACK for x in w)


def note_turn(text: str, person_id: str | None, now: float | None = None) -> None:
    """dispatch: the turn she is about to answer (full text, its speaker). A new answer replaces it."""
    with _LOCK:
        _TURN.clear()
        _TURN.update(text=str(text or "").strip(), pid=(str(person_id) if person_id else None),
                     at=float(now or time.time()))


def current_turn() -> dict:
    with _LOCK:
        return dict(_TURN)


def reset() -> None:
    with _LOCK:
        _TURN.clear()
        _PEND.clear()


def same_speaker(turn_pid: str | None, speaker: str | None, follow_ok: bool) -> tuple[bool, str]:
    """The speaker of the new words is the turn's own speaker. The bridge reads who spoke from the voice print (person_id);
    a short look often has none, and 'no stamp' is never counted as another voice (the session's own follow rule,
    session_follow_ok, passed in as follow_ok). A KNOWN different voice never yields: a guest's words over his answer are the
    old road's."""
    if speaker and turn_pid and speaker != turn_pid:
        return False, "another_voice"
    if speaker and not turn_pid:
        return False, "unstamped_turn_known_voice"      # cannot say the turn was his: old road
    if not follow_ok:
        return False, "not_session_follow"
    return True, ("same_voice" if speaker else "no_stamp")


def decide(text: str, *, s0: float, answer: dict | None, turn: dict, speaker: str | None, follow_ok: bool,
           word_strength: int, echo: bool, named: bool, stop: bool, busy: bool, now: float | None = None,
           env=None) -> tuple[bool, str]:
    """(yield, why). `answer` = barge.AIR's last answer row {begin, first, end}; `s0` = when his speech began."""
    if not on(env):
        return False, "off"
    if named:
        return False, "her_name"                # the name interrupt owns it
    if stop:
        return False, "stop_word"
    if not busy or not answer or answer.get("first") is None or answer.get("end") is not None:
        return False, "no_open_answer"
    first = float(answer["first"])
    if s0 < first - LEAD_S:
        return False, "before_her_sound"        # his own turn going on: the speculative restart's road
    if s0 > first + WINDOW_S:
        return False, "after_window"            # today's road: over_line judges
    if echo or word_strength < 1:
        return False, "her_own_voice_or_listener"
    if ack_only(text):
        return False, "ack_only"
    if len(words(text)) < MIN_WORDS:
        return False, "too_short"
    if not turn.get("text"):
        return False, "no_turn"
    ok, why = same_speaker(turn.get("pid"), speaker, follow_ok)
    if not ok:
        return False, why
    return True, why


def start(text: str, turn: dict, meta: dict, now: float | None = None) -> bool:
    """Open a yield (True) or add the words to the one in progress (False: the cut is already scheduled)."""
    now = float(now or time.time())
    with _LOCK:
        if _PEND:
            if len(" ".join(_PEND["parts"])) < MAX_PARTS_CHARS:
                _PEND["parts"].append(text.strip())
            return False
        _PEND.update(first=str(turn.get("text") or ""), parts=[text.strip()], at=now, meta=dict(meta or {}))
        return True


def take() -> tuple[str, dict]:
    """The joined turn (his first part + every continuation) and its meta; clears the yield."""
    with _LOCK:
        first = str(_PEND.get("first") or "")
        parts = list(_PEND.get("parts") or [])
        meta = dict(_PEND.get("meta") or {})
        _PEND.clear()
    return " ".join(x for x in [first.strip()] + parts if x).strip(), meta


def pending() -> bool:
    with _LOCK:
        return bool(_PEND)


def wait_piece_edge(proc_now: Callable[[], Any], proc0: Any, *, max_s: float | None = None, poll_s: float = 0.05,
                    sleep=time.sleep, clock=time.monotonic) -> str:
    """Wait for the piece she is on to end (the process on the air is no longer proc0), at most PIECE_MAX_S. Returns
    'between' (nothing on the air), 'edge' (the piece ended) or 'cap' (cut within the cap)."""
    if proc0 is None:
        return "between"
    end = clock() + (PIECE_MAX_S if max_s is None else float(max_s))
    while clock() < end:
        if proc_now() is not proc0:
            return "edge"
        sleep(poll_s)
    return "cap"
