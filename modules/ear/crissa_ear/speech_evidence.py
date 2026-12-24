"""b30 12-18 SPEECH EVIDENCE: one score per utterance, from what the ear already has, saying whether the sound was speech.

Why (his 12-18 09:43 'Film just printed, no sound at all'): the ASR turns a click or room noise into a word, and the ear
sent that word on. 67 short lines in two days had no known voice behind them. The cause is not a word: the voice-activity
detector found NO voiced span in the clip (`speech_spans` empty) and the whole buffer was decoded anyway (pipeline.py sends
the full buffer when a clip is 1 s or less of spans). So the evidence is the detector's own: voiced seconds, with the
level over the room's learned floor, the words per voiced second, and whether a known voice matched. The ASR engine
here (ark-asr, int8 onnx) gives no confidence and no no-speech signal (score is None, no word times), so `conf` carries
the engine's score only when one exists.

CRISSA_EAR_SPEECH_EVIDENCE = report (default: computed and kept on the turn, nothing changes) | 1 (a 'noise' turn is
not printed or sent; logged to ear-drops as why=no_speech_evidence) | 0 (not computed). No word list anywhere.

Thresholds (from 327 spoken lines of 12-17/18, ~/.crissa/ear/turns.jsonl): lines with a known voice have 7 of 135 with
no voiced span (long lines he said); lines without one have 26 of 192. A line with no known voice, under 0.3 voiced
seconds and three words or fewer is 'noise' (18 lines, incl. 'Film.'); under 0.6 voiced seconds is 'weak' (8 more)."""
from __future__ import annotations

import os
import threading
from collections import deque
from typing import Any

NOISE_VOICED_S = 0.3        # no known voice, under this much voiced time, and few words = noise
NOISE_MAX_WORDS = 3
WEAK_VOICED_S = 0.6
KNOWN_SIM = 0.45            # a voice-print similarity at or above this counts as a known voice
FLOOR_N = 60                # utterance levels kept for the room floor
_RING: deque = deque(maxlen=FLOOR_N)
_LOCK = threading.Lock()


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_EAR_SPEECH_EVIDENCE", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "off"
    if v in ("1", "true", "yes", "on"):
        return "on"
    return "report"


def _floor_db(rms_db: float) -> float:
    """The room's floor: the 10th percentile of the last utterances' levels (this one included); None-safe."""
    with _LOCK:
        _RING.append(rms_db)
        v = sorted(_RING)
    return v[len(v) // 10]


def voiced_seconds(spans) -> float:
    t = 0.0
    for s in spans or []:
        try:
            t += max(0.0, float(s["end"]) - float(s["start"]))
        except (KeyError, TypeError, ValueError):
            pass
    return t


def known_voice(d: dict) -> bool | None:
    """True when a voice print named the speaker or matched at KNOWN_SIM; None when no print was taken (ID-only / Off)."""
    st = d.get("stamp") if isinstance(d.get("stamp"), dict) else {}
    if d.get("person_id") or st.get("person_id") or st.get("is_user"):
        return True
    sim = st.get("voice_emb_sim")
    if sim is None:
        return None
    try:
        return float(sim) >= KNOWN_SIM
    except (TypeError, ValueError):
        return None


def evidence(d: dict) -> dict[str, Any]:
    """The evidence for one decoded utterance dict (the ASR result with its stamp). Pure but for the floor ring."""
    text = (d.get("text") or "").strip()
    words = len(text.split())
    voiced = voiced_seconds(d.get("speech_spans"))
    try:
        rms = float(d.get("rms_db"))
    except (TypeError, ValueError):
        rms = None
    level = None if rms is None else round(rms - _floor_db(rms), 1)
    cand = d.get("candidates") if isinstance(d.get("candidates"), dict) else {}
    conf = None
    for c in cand.values():
        if isinstance(c, dict) and c.get("score") is not None:
            try:
                conf = round(float(c["score"]), 3)
            except (TypeError, ValueError):
                pass
            break
    known = known_voice(d)
    if known:
        verdict = "speech"
    elif voiced < NOISE_VOICED_S and words <= NOISE_MAX_WORDS:
        # no print was taken (known is None): a quiet real line cannot be told from a click by the print, so only 'weak'
        verdict = "noise" if known is False else "weak"
    elif voiced < WEAK_VOICED_S:
        verdict = "weak"
    else:
        verdict = "speech"
    return {"voiced_s": round(voiced, 2), "conf": conf, "level_db": level, "words": words,
            "words_per_voiced_s": round(words / voiced, 1) if voiced > 0 else None,
            "known_voice": known, "verdict": verdict}


def apply(d: dict, mode_now: str | None = None) -> dict[str, Any] | None:
    """Attach `speech_evidence` to the turn (and to its ear_facts when it has them). Returns the evidence, or None when off.
    Never raises: the ear outranks a record."""
    m = mode_now or mode()
    if m == "off":
        return None
    try:
        ev = evidence(d)
    except Exception:  # noqa: BLE001
        return None
    d["speech_evidence"] = ev
    if isinstance(d.get("ear_facts"), dict):
        d["ear_facts"]["speech_evidence"] = ev
    return ev
