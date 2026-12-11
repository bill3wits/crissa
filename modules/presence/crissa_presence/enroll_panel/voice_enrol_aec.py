"""VOICE ID THROUGH THE EAR'S OWN CHAIN (build 26, crissa-28; the foreman's ruling 2026-12-05 14:24 on the reader's
share RESULT-20261205-voice-score-read.md). DARK: CRISSA_VOICE_ENROL_AEC=1 turns all three parts on; unset or 0 = every
line of Voice ID as before, byte for byte.

Why: the User's prints were eight counts of six, all at the desk, all recorded on the RAW array, while every live turn the
ear scores goes through the echo canceller (the ear's `_capture_from` -> aec.capture_source, `crissa_aec_source`). His
turns are short (81 % under 3 s) and his median score climbs from 0.21 at 1.5-2 s to 0.49 at 4-6 s. So:

1. THE SOURCE: a take is recorded from the source the live ear records from (the canceller's, when <state home>/aec.json
   says it is on for this very microphone and the sound server lists it), else the microphone as before; the log says which.
2. THE TAKES: conversational sentences (not counting) at three positions, each facing the camera and then turned away; the
   card's coach line says where to sit or stand (POSITIONS).
3. THE SLICES: each kept take also gives up to SLICES_PER_TAKE prints of SLICE_S seconds (its most voiced stretches), so a
   short turn meets a short print. The bank's best-match rule is unchanged (crissa_ear/voice_bank.py rank_voice: the best
   cosine over every print); a slice is kept only when it still matches its own whole take (SLICE_MIN_SELF).

NOT here, on purpose: live learning from turns (the User's ruling of 2026-10-16 stands: RAIL_VOICE_BANK_PROMOTE stays off).
This file is carried in both enrolment copies (crissa_presence.enroll_panel and crissa_id.house_enroll) byte for byte."""
from __future__ import annotations

import array
import json
import os
import subprocess
import wave
from pathlib import Path
from typing import Any, Callable

SWITCH = "CRISSA_VOICE_ENROL_AEC"
AEC_SOURCE = "crissa_aec_source"        # crissa_ear/aec.py NODE_SOURCE (the kit's name in both trees)

SLICE_S = 2.0
SLICE_HOP_S = 0.25
SLICES_PER_TAKE = 3
SLICE_MIN_VOICED = 0.6                   # share of the slice's 20 ms frames that carry voice
SLICE_MIN_SELF = 0.5                     # cosine of the slice to its own whole take


def on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH) or "").strip().lower() in ("1", "on", "true", "yes")


SOURCE_SWITCH = "CRISSA_VOICE_ENROL_SOURCE"     # A14 part 2 (build 28): part 1 alone; ships off


def source_on(env: dict | None = None) -> bool:
    """Record a take from the stream the ear scores (part 1 below) without the new takes or the slices: this switch, or
    the whole build 26 switch. Both unset: Voice ID records exactly as in 1.0.27."""
    e = os.environ if env is None else env
    return on(e) or str(e.get(SOURCE_SWITCH) or "").strip().lower() in ("1", "on", "true", "yes")


# ── 1. the source ───────────────────────────────────────────────────────────────────────────────────────────────────
def _aec_state(home) -> dict:
    if home is None:
        return {}
    try:
        d = json.loads((Path(home) / "aec.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _source_names() -> list[str]:
    try:
        r = subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, text=True, timeout=3)
    except Exception:  # noqa: BLE001  no sound server answer: no canceller to use
        return []
    return [c[1] for c in (ln.split("\t") for ln in (r.stdout or "").splitlines()) if len(c) > 1]


def capture_source(mic: str, *, home=None, sources: Callable[[], list] | None = None) -> tuple[str, str]:
    """(the source to record from, why). The ear's own rule (crissa_ear/aec.py capture_source): the canceller's source
    when aec.json says it is on for THIS microphone and the sound server lists it; otherwise the microphone itself."""
    mic = (mic or "").strip()
    st = _aec_state(home)
    src = str(st.get("source") or AEC_SOURCE)
    if mic and mic == src:
        return mic, "already the ear's source"
    if not st.get("on"):
        return mic, "the ear's canceller is off (aec.json)"
    if not mic or mic != str(st.get("mic") or ""):
        return mic, "the canceller is on another microphone (%s)" % (st.get("mic") or "?")
    if src not in (sources or _source_names)():
        return mic, "the canceller's source %s is not listed" % src
    return src, "the ear's own source"


# ── 2. the takes ────────────────────────────────────────────────────────────────────────────────────────────────────
# (take id, pose, angle, away, the coach line: where to sit or stand, the sentence read at the beep). Plain conversation,
# the kind of thing said to the agent, each about seven seconds at an easy pace. No agent name inside (a name in a take
# would wake a live ear if it were ever played back).
POSITIONS: tuple = (
    ("pos_desk_on", "front", "on", False,
     "Sit at the desk, facing the camera. At the beep, read the sentence on the screen in your ordinary voice.",
     "Can you pull up my calendar for tomorrow and tell me what comes first?"),
    ("pos_desk_off", "sweep", "off", True,
     "Stay at the desk and make a quarter turn away from the screen. Read the next sentence at the beep.",
     "Okay, that's good. Let's pick this up again after lunch, if that works."),
    ("pos_back_on", "front", "on", False,
     "Now lean back in your chair, the way you sit for a long chat, and face the camera. Read at the beep.",
     "Read me the last email from the office, and then put the news on."),
    ("pos_back_off", "sweep", "off", True,
     "Still leaning back, make a quarter turn away. Read the next sentence at the beep.",
     "Hang on a second, I want to change what I just asked you for."),
    ("pos_stand_on", "front", "on", False,
     "Now stand up, or move to where you usually talk from across the room, and face the camera. Read at the beep.",
     "What's the weather doing this afternoon? I might go out for a walk."),
    ("pos_stand_off", "sweep", "off", True,
     "From there, make a quarter turn away. Read the last sentence at the beep.",
     "Thanks, that's all for now. Keep the page up while I read it through."),
)
POSITION_TAKE_IDS = tuple(p[0] for p in POSITIONS)
WORDS_PER_S = 2.2
WINDOW_MIN_S = 6.0
WINDOW_MAX_S = 10.0
WORDS_MIN = 3                            # words the ASR must hear for a take to be speech
REDO = "I didn't hear that. Once more: read the sentence at the beep."


def window_s(sentence: str) -> float:
    """The take's length: the sentence at an easy pace plus a beat at each end."""
    words = max(1, len(str(sentence or "").split()))
    return round(min(WINDOW_MAX_S, max(WINDOW_MIN_S, words / WORDS_PER_S + 1.5)), 2)


def words_heard(text: str) -> int:
    import re
    return len(re.findall(r"[a-z']+", str(text or "").lower()))


# ── 3. the slices ───────────────────────────────────────────────────────────────────────────────────────────────────
def read_pcm(path: Path) -> tuple[array.array, int]:
    with wave.open(str(path), "rb") as w:
        sr = int(w.getframerate() or 16000)
        nch = int(w.getnchannels() or 1)
        raw = w.readframes(w.getnframes())
    a = array.array("h")
    a.frombytes(raw)
    if nch > 1:
        a = array.array("h", a[::nch])
    return a, sr


def _frame_rms(a, n: int) -> list[float]:
    out = []
    for i in range(0, len(a) - n + 1, n):
        sl = a[i:i + n]
        out.append((sum(x * x for x in sl) / len(sl)) ** 0.5)
    return out


def slice_spans(a, sr: int, *, slice_s: float = SLICE_S, hop_s: float = SLICE_HOP_S, most: int = SLICES_PER_TAKE,
                min_voiced: float = SLICE_MIN_VOICED) -> list[tuple[float, float]]:
    """Up to `most` non-overlapping (start, end) seconds of `slice_s` each, the most voiced first, each at least
    `min_voiced` voiced. A frame is voiced above the room (3 x the take's quietest fifth, at most half its loudest
    frame) and above 8 % of its loudest."""
    fn = max(1, int(sr * 0.02))
    rms = _frame_rms(a, fn)
    per = int(round(slice_s / 0.02))
    if len(rms) < per or per <= 0:
        return []
    srt = sorted(rms)
    floor = srt[len(srt) // 5]
    thr = max(min(3.0 * floor, 0.5 * srt[-1]), 0.08 * srt[-1], 30.0)   # a take with no pause: half its loudest
    v = [1 if r > thr else 0 for r in rms]
    hop = max(1, int(round(hop_s / 0.02)))
    cands = []
    for s in range(0, len(v) - per + 1, hop):
        share = sum(v[s:s + per]) / float(per)
        if share >= min_voiced:
            cands.append((round(share, 2), s))
    cands.sort(key=lambda c: (-c[0], c[1]))     # the most voiced first; among equals the earliest (packs them tightly)
    taken: list[int] = []
    for _share, s in cands:
        if all(abs(s - t) >= per for t in taken):
            taken.append(s)
        if len(taken) >= most:
            break
    return [(round(s * 0.02, 3), round((s + per) * 0.02, 3)) for s in sorted(taken)]


def _cos(x, y) -> float:
    import math
    xs, ys = [float(v) for v in x], [float(v) for v in y]
    nx, ny = math.sqrt(sum(v * v for v in xs)), math.sqrt(sum(v * v for v in ys))
    if nx < 1e-8 or ny < 1e-8 or len(xs) != len(ys):
        return -1.0
    return sum(p * q for p, q in zip(xs, ys)) / (nx * ny)


def bank_slices(wav: Path, whole: Path, rec: dict, *, embed: Callable[[bytes, int], Any],
                write: Callable[[Path, dict], Path], log: Callable[[str], None] = print) -> list[Path]:
    """The kept take's slices as extra prints beside its whole-take print `whole` (the same record, `slice_of` and
    `span` added). embed(pcm16 bytes, sr) -> vector or None; write(path, rec) is the live print writer (it refuses a
    print of the wrong encoder family or size). Never raises: a slice is a bonus, never a failed take."""
    out: list[Path] = []
    try:
        a, sr = read_pcm(Path(wav))
        whole_enc = rec.get("encoding") or []
        spans = slice_spans(a, sr)
        for k, (t0, t1) in enumerate(spans, start=1):
            pcm = a[int(t0 * sr):int(t1 * sr)].tobytes()
            emb = embed(pcm, sr)
            if emb is None:
                log("  slice %d of %s: no embedding" % (k, whole.name))
                continue
            enc = [float(x) for x in (emb.tolist() if hasattr(emb, "tolist") else emb)]
            self_sim = _cos(enc, whole_enc) if whole_enc else 1.0
            if self_sim < SLICE_MIN_SELF:
                log("  slice %d of %s (%.2f-%.2f s): %.2f to its own take, under %.2f - not kept"
                    % (k, whole.name, t0, t1, self_sim, SLICE_MIN_SELF))
                continue
            srec = dict(rec, encoding=enc, dim=len(enc), source="voice_register_slice", slice_of=whole.name,
                        span=[t0, t1], self_sim=round(self_sim, 4))
            p = whole.with_name("%s_s%d.json" % (whole.stem, k))
            write(p, srec)
            out.append(p)
            log("  slice %s (%.2f-%.2f s) %.2f to its own take" % (p.name, t0, t1, self_sim))
    except Exception as e:  # noqa: BLE001
        log("  slices of %s: %r" % (getattr(whole, "name", whole), e))
    return out
