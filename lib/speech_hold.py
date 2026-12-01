"""SPEECH HOLDS WHERE WE CANNOT PAINT WELL, AND RESUMES WHEN SHE SQUARES UP (crissa-opus 2026-11-16; the User 06:10 via crissa-78:
"for the next build we simply throw a pause past 30d or wherever your test catches most of what we can manage. Then for the further turns, we see
how it flows for her to resume when she turns back to good rendered bezier mask"; on the amused flourish: speech pauses over a filmed smile and
resumes "at start of last sentence or fragment before smile").

DARK: the library's HOUSE_SPEECH_HOLD (env first, else its turn-fill.env). A clip's unpaintable spans are a sidecar made AHEAD, never measured while
she is painted: `<clip>.silent.json` {"spans": [[first, last, "turn"|"smile"|"hand"], ...]} (scripts/speech-hold-spans.py; hand rows kept).
house-speak cuts the line at sentence and comma breaks, merges everything between two holds into ONE piece (so the only new gaps are the holds),
and before each piece reads the bench's live frame (/v1/state) and waits while the clip is in, or would run into, a span. Nothing is on the air
during a hold, so the painter shows her film. The piece after a hold resumes in the library's style (HOUSE_SPEECH_HOLD_RESUME):
  continue  the next words, as planned;
  restart   the fragment before the hold is said again, then on;
  bridge    "So," / "Now," (alternating) leads the next words.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

_ON = ("1", "true", "yes", "on")
RESUME_STYLES = ("continue", "restart", "bridge")
# THE RESUME IS "So," (the User 2026-11-16 09:2x via crissa-78: "make 'So,' the default resume see how it sounds"; "Now," only if he asks:
# HOUSE_SPEECH_HOLD_BRIDGES="So,|Now," alternates them). A piece that already opens with "So" keeps its own; one that opens with "And" / "But"
# trades that word for "So," ("and honestly, ..." -> "So, honestly, ..."), so the bridge never doubles a joining word.
BRIDGES = ("So,",)
JOINERS = ("and", "but", "so")


def lib_value(name: str, pose_dir, default: str = "") -> str:
    v = os.environ.get(name)
    if v is not None and v.strip():
        return v.strip()
    if pose_dir:
        try:
            for ln in (Path(pose_dir) / "turn-fill.env").read_text(encoding="utf-8").splitlines():
                if ln.startswith(name + "="):
                    return ln.split("=", 1)[1].split("#", 1)[0].strip()
        except OSError:
            pass
    return default


def on(pose_dir) -> bool:
    return lib_value("HOUSE_SPEECH_HOLD", pose_dir, "0").lower() in _ON


def resume_style(pose_dir) -> str:
    s = lib_value("HOUSE_SPEECH_HOLD_RESUME", pose_dir, "bridge").lower()
    return s if s in RESUME_STYLES else "bridge"


def bridges(pose_dir=None) -> tuple:
    v = lib_value("HOUSE_SPEECH_HOLD_BRIDGES", pose_dir, "")
    got = tuple(x.strip() for x in v.split("|") if x.strip()) if v else ()
    return got or BRIDGES


def fragments(text: str) -> list[str]:
    """The line at its sentence and comma breaks, punctuation kept with the words before it; nothing is dropped."""
    parts = re.findall(r"[^,.;:!?]+[,.;:!?]*\s*|[,.;:!?]+\s*", text or "")
    out = [p for p in (x.strip() for x in parts) if p]
    return out or ([text.strip()] if (text or "").strip() else [])


def est_s(fragment: str, cps: float = 14.5) -> float:
    """seconds a fragment takes on her voice: characters at her rate plus a little air"""
    return 0.15 + len(fragment) / max(1.0, cps)


def load_spans(pose_dir, clip_file: str) -> list[tuple[int, int, str]]:
    p = Path(pose_dir) / (Path(str(clip_file)).stem + ".silent.json")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for s in d.get("spans") or []:
        try:
            out.append((int(s[0]), int(s[1]), str(s[2]) if len(s) > 2 else "hand"))
        except (TypeError, ValueError, IndexError):
            continue
    return sorted(out)


def load_n(pose_dir, clip_file: str) -> int | None:
    """the clip's frame count as the spans file measured it (its "n"), for a loop's next pass; None when absent"""
    try:
        n = int(json.loads((Path(pose_dir) / (Path(str(clip_file)).stem + ".silent.json")).read_text(encoding="utf-8")).get("n") or 0)
    except (OSError, ValueError, TypeError):
        return None
    return n if n > 0 else None


def wrapped(spans, n_frames: int | None, passes: int = 3) -> list:
    """A LOOP COMES ROUND AGAIN (found 2026-11-16 on glance-2: a 6 s last piece ran off the loop's end into the next pass's turn, 5 mouths
    painted on f37-61): the spans repeated for the next passes, frame numbers counted on past the loop's end"""
    if not n_frames:
        return list(spans)
    return list(spans) + [(a + k * n_frames, b + k * n_frames, kind) for k in range(1, passes + 1) for (a, b, kind) in spans]


def span_at(spans, f: int):
    return next((s for s in spans if s[0] <= f <= s[1]), None)


def next_span(spans, a: int, b: int):
    """the first span the frames a..b run into, or None"""
    return next((s for s in spans if s[1] >= a and s[0] <= b), None)


def plan(frags: list[str], spans, f0: float, fps: float, n_frames: int | None = None, cps: float = 14.5, lead_s: float = 0.0) -> list[dict]:
    """[{"text", "hold": span or None, "frags": [i...]}]: the fragments merged into pieces, a new piece wherever the next fragment would
    run into a span (it then waits for the span's end). Predicted on the film's own clock from frame f0."""
    pieces: list[dict] = []
    ext = wrapped(spans, n_frames)
    f = float(f0) + lead_s * fps          # her first sound comes lead_s after the piece is asked for (the voice's start-up)
    cur = None
    for i, fr in enumerate(frags):
        d = est_s(fr, cps) * fps
        a, b = int(f), int(f + d)
        hit = next_span(ext, a, b)
        if hit is not None:
            cur = {"text": fr, "hold": (hit[0] % n_frames, hit[1] % n_frames, hit[2]) if n_frames else hit, "frags": [i]}
            pieces.append(cur)
            g = hit[1] + 1                       # the hold ends lead_s early, so the piece's sound starts just past the span ...
            for _ in range(8):                   # ... unless it then runs into the NEXT span (glance-2: turn 36-70, then smile 80-136)
                nxt = next_span(ext, int(g), int(g + d))
                if nxt is None:
                    break
                g = nxt[1] + 1
            f = g + d
            continue
        if cur is None:
            cur = {"text": fr, "hold": None, "frags": [i]}
            pieces.append(cur)
        else:
            cur["text"] = cur["text"] + " " + fr
            cur["frags"].append(i)
        f += d
    return pieces


def resume_text(style: str, piece: dict, frags: list[str], n_hold: int, words: tuple = BRIDGES) -> str:
    """the words said after a hold, in the resume style"""
    first = piece["frags"][0]
    if style == "restart" and first > 0:
        return frags[first - 1] + " " + piece["text"]
    if style == "bridge":
        t = piece["text"]
        b = (words or BRIDGES)[n_hold % len(words or BRIDGES)]
        m = re.match(r"^(\w+)\b[,]?\s*(.*)$", t, re.S)
        first = m.group(1).lower() if m else ""
        if first == b.rstrip(",").lower():
            return t                                         # already opens with the bridge word ("So, ..."): never "So, so"
        if first in JOINERS and m and m.group(2):
            t = m.group(2)                                   # "and honestly, ..." -> "So, honestly, ..."
        t = (t[0].lower() + t[1:]) if t[:1].isupper() and not re.match(r"^I\b", t) else t
        return b + " " + t
    return piece["text"]


def bench_state(port: str | int, timeout: float = 2.0) -> dict:
    with urllib.request.urlopen("http://127.0.0.1:%s/v1/state" % port, timeout=timeout) as r:
        return json.load(r)


def playhead(port) -> tuple[str | None, int | None]:
    try:
        t = (bench_state(port).get("transport") or {})
        return t.get("clip"), (int(t["frame"]) if t.get("frame") is not None else None)
    except Exception:  # noqa: BLE001 - no bench, no hold
        return None, None


def wait_out(port, clip: str, span, max_s: float = 12.0, poll: float = 0.04, lead_f: float = 0.0) -> dict:
    """wait until the bench's clip will be past the span when the next sound starts (its frame + lead_f), or another clip is on"""
    t0 = time.time()
    last = None
    while time.time() - t0 < max_s:
        c, f = playhead(port)
        if c != clip or f is None:
            return {"held_s": round(time.time() - t0, 2), "why": "clip changed"}
        if f + lead_f > span[1]:
            return {"held_s": round(time.time() - t0, 2), "why": "past the span (f%d)" % f}
        if last is not None and f < last - 2:
            return {"held_s": round(time.time() - t0, 2), "why": "the clip went back (f%d)" % f}
        last = f
        time.sleep(poll)
    return {"held_s": round(time.time() - t0, 2), "why": "max hold"}


def wait_before(port, clip: str, spans, fragment: str, fps: float, max_s: float = 12.0, cps: float = 14.5, lead_s: float = 0.0,
                n_frames: int | None = None):
    """before a piece: if its sound (lead_s after now) would land in a span or run into one, wait it out, and again while it would then run
    into the next one (glance-2: turn 36-70, then smile 80-136); a span on the loop's NEXT pass: first the loop comes round. None = no hold."""
    t0 = time.time()
    ext = wrapped(spans, n_frames)
    got, first = None, None
    for _ in range(8):
        c, f = playhead(port)
        if c != clip or f is None:
            break
        a = f + lead_s * fps
        hit = next_span(ext, int(a), int(a + est_s(fragment, cps) * fps))
        if hit is None:
            break
        first = first if first is not None else (list(hit), f)
        if max_s - (time.time() - t0) <= 0.2:
            break
        if n_frames and hit[0] >= n_frames:
            last = f
            while time.time() - t0 < max_s:
                c, g = playhead(port)
                if c != clip or g is None or g < last - 2:
                    break
                last = g
                time.sleep(0.04)
            hit = (hit[0] % n_frames, hit[1] % n_frames, hit[2])
        got = wait_out(port, clip, hit, max(0.2, max_s - (time.time() - t0)), lead_f=lead_s * fps)
        if got.get("why") in ("clip changed", "max hold"):
            break
    if first is None:
        return None
    got = dict(got or {"why": "past the span"})
    got.update(held_s=round(time.time() - t0, 2), span=first[0], at_frame=first[1])
    return got
