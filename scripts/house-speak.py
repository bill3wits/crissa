#!/usr/bin/env python3
"""Her mouth: one spoken line, its audio and the mouth sheet that rides it.

Which engine speaks (2026-10-06, crissatest): a named one (CRISSA_TTS, or the `tts` block of
<crissa home>/agent.json) - else, with nothing named, Kokoro when the voice module's server answers, else
the platform voice (`say` on a Mac), else Piper when a model is named, else NOTHING: the line stays text and
this says why. A public install never falls back to a service it did not start. A machine with its own
streamed voice names it in its own config (config/house-machine.json: voice_url) or env (VOICE_URL); only then
does that path run, with the machine's named backup behind it. Then optional --ref-fallback.

  house-speak.py --voice crissa --text "Hello from Crissa"
  house-speak.py --voice lila --text "Hello from Lila" --sink <sink name>
"""
from __future__ import annotations

import argparse
import contextlib
import array
import io
import json
import math
import os
import base64
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from pathlib import Path

# A MAC'S SYSTEM PROXY NEVER CARRIES A LOOPBACK CALL (2026-10-04): urllib applies macOS's proxy settings to
# 127.0.0.1. Any *_proxy in the environment replaces the system settings outright on macOS (urllib reads the
# environment first), so a Mac that needs a proxy to go out sets HTTPS_PROXY beside this. Kill CRISSA_NO_PROXY=0.
if sys.platform == "darwin" and os.environ.get("CRISSA_NO_PROXY", "1").strip() != "0":
    for _k in ("NO_PROXY", "no_proxy"):
        os.environ.setdefault(_k, "127.0.0.1,localhost")


def _crissa_home() -> Path:
    """The state directory (lib/crissa_home): CRISSA_HOME, else the avatar
    manifest's `state_home`, else ~/.crissa. lib goes on the path here because
    this is read at import, before the helpers below add it."""
    lib = Path(__file__).resolve().parent.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        import crissa_home
        return crissa_home.HOME
    except ImportError:
        return Path.home() / ".crissa"


def _is_house() -> bool:
    """The house's own install (lib/crissa_home.is_house); a pack is not. Read at import, before anything else
    has put lib on sys.path, so it puts it there itself (as _crissa_home does): an ImportError here would read
    the house as a pack and turn its own ear, duck and tool hold off."""
    lib = Path(__file__).resolve().parent.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        import crissa_home
        return crissa_home.is_house()
    except ImportError:
        return False


_HOUSE = _is_house()


def _house_value(key: str) -> str:
    """This machine's own service address (config/house-machine.json via lib/crissa_home.house_value); "" in a
    pack, which carries no such file (the User 2026-10-06: machine-specific values live in config, never code)."""
    lib = Path(__file__).resolve().parent.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        import crissa_home
        return crissa_home.house_value(key)
    except (ImportError, AttributeError):
        return ""


def _player_url(path: str = "") -> str:
    """The player this line belongs to: HOUSE_CONDUCTOR, else this machine's wall (house config), else the pack's
    own player from the shared port table (offset-aware)."""
    base = (os.environ.get("HOUSE_CONDUCTOR", "").strip() or _house_value("wall_conductor"))
    if not base:
        try:
            import crissa_ports
            base = crissa_ports.url("player")
        except (ImportError, KeyError, AttributeError):
            base = "http://127.0.0.1:%d" % (8100 + int(os.environ.get("CRISSA_PORT_OFFSET", "0") or 0))
    return base.rstrip("/") + path


# The streamed voice (the /stream contract: Chatterbox Turbo, Multilingual, Pocket): only where this machine names it
# (env, else its own config). Empty = not here. MAIN is the name its lines carry in the log and in `ok <name>-stream`
# (this machine's tts_main, else "voice"; a pack's streamed voice names itself, _main_name()).
VOICE_URL = os.environ.get("VOICE_URL", "").strip() or _house_value("voice_url")
MAIN = _house_value("tts_main").lower() or "voice"
# WHAT SPEAKS WHEN THE MAIN VOICE DOES NOT, AND WHO SAYS THE ANNOUNCER'S LINES (2026-10-06, the voice tiers): one name each,
# from this machine's config (tts_backup, tts_announcer; '' announcer = the main voice says them). A pack whose voice
# tier is a streamed voice gets both from the seam (_crissa_tts_cfg). A name the seam does not own is a machine's own
# engine (lib/house_voices ENGINES, absent in a pack).
BACKUP = os.environ.get("HOUSE_SPEAK_BACKUP", "").strip().lower() or _house_value("tts_backup").lower()
ANNOUNCER = os.environ.get("HOUSE_SPEAK_ANNOUNCER", "").strip().lower() or _house_value("tts_announcer").lower()


# ONE RECORD PER LINE (the User 10-01). The wall spawns this with stdout/stderr on /dev/null, so on
# 09-28 two lines played with no mouth sheet and nothing said why. Every line now appends a `start`
# record before it synthesises and an `end` record when it returns, raises or is SIGTERM'd, with
# what the sheet did (sheets, POSTs ok / failed, the first failure) and which clock ran. A start
# with no end is a line that was SIGKILLed. Written only before the voice starts and after it
# ends, never from the audio path; any error here is swallowed. Kill HOUSE_SPEAK_LINE_LOG=0.
LINE_LOG = Path(os.environ.get("HOUSE_SPEAK_LINE_LOG_PATH", str(_crissa_home() / "logs" / "house-speak-lines.jsonl")))
LINE_LOG_MAX = 4_000_000          # bytes; then the file moves to .1 (one old copy)
_LINE: dict = {"sheets": 0, "posts_ok": 0, "posts_failed": 0, "post_error": None, "path": None,
               "t_process": round(time.time(), 3)}     # (11-25) where her first sound's time goes: t_process / t_primed / t_voice_open / t_first_bytes


def _line_log_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_LINE_LOG", "1").strip().lower() not in ("0", "off", "false", "no")


def _line_log(event: str, **kw) -> None:
    if not _line_log_on():
        return
    if _hold_waiting():
        _HOLD["deferred"].append((event, kw))         # a held line that is cancelled leaves no row (prepare and hold)
        return
    if _HOLD.get("deferred"):                         # released: its own earlier rows first, in order
        pending, _HOLD["deferred"] = _HOLD["deferred"], []
        for ev, k in pending:
            _line_log(ev, **k)
    try:
        rec = {k: v for k, v in _LINE.items() if not k.startswith("_")}
        rec.update(event=event, ts=round(time.time(), 3), pid=os.getpid(), **kw)
        LINE_LOG.parent.mkdir(parents=True, exist_ok=True)
        try:
            if LINE_LOG.stat().st_size > LINE_LOG_MAX:
                os.replace(LINE_LOG, LINE_LOG.with_name(LINE_LOG.name + ".1"))
        except OSError:
            pass
        with open(LINE_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
    except Exception:  # noqa: BLE001  a log must never cost her a line
        pass


def _parent_name() -> str:
    try:
        raw = Path("/proc/%d/cmdline" % os.getppid()).read_bytes().split(b"\0")
        args = [a.decode(errors="replace") for a in raw if a]
        for a in args[1:3] if len(args) > 1 else []:
            if a.endswith(".py") or "/" in a:
                return Path(a).name
        return Path(args[0]).name if args else ""
    except OSError:
        return ""


GPU_MODE_FILE = Path(
    os.environ.get("HOUSE_GPU_MODE", str(_crissa_home() / "house-gpu-mode"))
)
REFS = Path(os.environ.get("VOICE_REFS", _crissa_home() / "tts/qwen/refs"))
# Agent / caller voice names -> the speech engine's reference names. A pack speaks its two characters;
# the house's other speakers come from lib/house_voices (house only, absent in a pack).
VOICE_ALIASES = {
    "crissa": "crissa",
    "lila": "lila",
    "host-lila": "lila",  # the wizard's host tag: Lila hosts every line in her own voice
}


def _on_mac() -> bool:
    """macOS: lib/crissa_tts decides whether this Mac speaks with `say`. The house is Linux: never true there."""
    return sys.platform == "darwin"



def _unmute_line_sink(sink: str) -> None:
    """The house unmutes its room sink for every line (its room, its rule). A pack never touches the person's mute or
    volume: a muted computer stays muted (the User 2026-10-10, .101 U: "never change the person's system volume")."""
    if not _HOUSE:
        return
    za = _za()
    if za is not None:
        za.set_mute(False, sink)
    else:
        subprocess.run(["pactl", "set-sink-mute", sink, "0"], capture_output=True)


def _za():
    """lib/crissa_audio when CRISSA_AUDIO_SHIM=1, else None (today's direct calls).

    OFF BY DEFAULT, and that is deliberate (Phase 3, 2026-09-22): this script is
    not resident — the wall conductor execs it from disk for every line — so a
    default of on would put her next Say on the shim the moment a commit landed,
    and the restart window would never see it. The house turns it on through
    the window; the cold room that proved it sets 1."""
    if os.environ.get("CRISSA_AUDIO_SHIM", "1" if sys.platform == "darwin" else "0").strip() != "1":
        return None
    here = Path(__file__).resolve().parent.parent / "lib"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    try:
        import crissa_audio
    except ImportError:
        return None
    return crissa_audio


def resolve_sink(explicit: str | None) -> str:
    here = Path(__file__).resolve().parent.parent / "lib"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    from audio_sink import speak_sink

    za = _za()
    if za is not None:
        # A NAME THAT IS NOT LOADED DOES NOT PLAY. speak_sink honours a wanted
        # sink only if it exists and otherwise falls through to the room's
        # canceller sink silently. Here a real name must be present or the line
        # is refused (SinkNotFound). Empty, the canceller sink and auto keep
        # speak_sink's own order, which the wall, Init and the announcer share.
        w = (explicit or os.environ.get("VOICE_SINK") or "").strip()
        if w and w not in (_house_value("aec_sink") or "auto", "auto"):
            return za.resolve_sink(w)
    return speak_sink(explicit)


def _load_speakable():
    """Prefer lib/speakable.py (shared with the announcer and the agent runtime)."""
    import importlib.util
    import sys

    here = Path(__file__).resolve()
    cand = here.parents[1] / "lib" / "speakable.py"
    if cand.is_file():
        spec = importlib.util.spec_from_file_location("house_speakable", cand)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            sys.modules["house_speakable"] = mod
            spec.loader.exec_module(mod)
            return mod
    return None


_SP = _load_speakable()


def _speech_lock_cm(timeout: float = 180.0):
    """Share house-speech.lock with the announcer so two voices never overlap paplay."""
    lib = Path(__file__).resolve().parent.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    from speech_lock import speech_lock

    return speech_lock(timeout=timeout)


def pa_yield() -> bool:
    """Cut a running PA line before the voice takes the shared speech lock.

    A player shipped without the house announcer has no PA line to cut, so the
    module's OWN absence answers False. Only that: a house_announce that is
    present and broken — a name missing inside it included — still raises and
    kills the line, as it always has; a wider catch would lose the cut in the
    house silently. HOUSE_PA_YIELD=0 stays the kill (read inside the module).
    """
    lib = Path(__file__).resolve().parent.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        from house_announce import pa_yield as _yield
    except ModuleNotFoundError as e:
        if e.name != "house_announce":
            raise
        return False

    return _yield()


def strip_unspeakable(text: str) -> str:
    """Drop structures a mouth cannot say (User 2026-08-04 / 08-06).

    Tables, code, URLs, long IDs → prose. IDs become "… ending in ###".
    """
    if _SP is not None:
        return _SP.strip_unspeakable(text)
    # minimal fallback if lib missing
    import re
    t = text or ""
    t = re.sub(r"```[\s\S]*?(?:```|$)", " ", t)
    t = re.sub(r"(?:https?://|www\.)\S+", "a link", t)
    t = re.sub(r"[#*_~|]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def normalize_for_voice(text: str, *, keep_turbo_tags: bool | None = None) -> str:
    """Prep text for the voice engine (Turbo on the streamed voice port).

    the User 2026-08-12: keep contractions (casual speech). Older path expanded
    them because the voice sometimes collapsed "I'm" to a near-silent clip
    (measured 2026-07-31); set HOUSE_SPEAK_EXPAND_CONTRACTIONS=1 to restore.

    Name phonetics via speakable.for_speech. Crissa keeps the Y (not Zoh-ee).
    Logs and typed replies keep the real spelling — this is mouth-only.

    keep_turbo_tags: when True (or None and voice_is_turbo()), preserve Turbo
    tags like [laugh] for TTS; mouth sheet uses for_mouth separately. When
    False, whole [tag] tokens are stripped so the backups never say "laugh".
    Unknown [word] tags on Turbo stay in the TTS line and are logged.
    """
    import re

    if keep_turbo_tags is None:
        keep_turbo_tags = voice_is_turbo()

    unknown: list[str] = []
    # Prefer full for_speech (IDs + name phonetics) when lib present
    if _SP is not None and keep_turbo_tags and hasattr(_SP, "for_turbo_tts"):
        t, _known, unknown = _SP.for_turbo_tts(text)
    elif _SP is not None and hasattr(_SP, "for_speech"):
        t = _SP.for_speech(text, keep_turbo_tags=bool(keep_turbo_tags))
        if keep_turbo_tags and hasattr(_SP, "classify_bracket_tags"):
            _k, unknown = _SP.classify_bracket_tags(text or "")
    else:
        t = strip_unspeakable(text)
        t = re.sub(r"\bAda\b", "ā′də", t, flags=re.I)

    if unknown:
        print(
            "turbo-tags unknown (left for TTS): %s" % ", ".join("[%s]" % u for u in unknown),
            file=sys.stderr,
            flush=True,
        )

    expand = os.environ.get("HOUSE_SPEAK_EXPAND_CONTRACTIONS", "0").strip().lower() in (
        "1", "true", "yes", "on",
    )
    if expand:
        pairs = (
            (r"\bI'm\b", "I am"),
            (r"\bI've\b", "I have"),
            (r"\bI'll\b", "I will"),
            (r"\bI'd\b", "I would"),
            (r"\bdon't\b", "do not"),
            (r"\bdoesn't\b", "does not"),
            (r"\bcan't\b", "cannot"),
            (r"\bwon't\b", "will not"),
            (r"\bit's\b", "it is"),
            (r"\bthat's\b", "that is"),
            (r"\bwhat's\b", "what is"),
            (r"\bthere's\b", "there is"),
            (r"\byou're\b", "you are"),
            (r"\bwe're\b", "we are"),
            (r"\bthey're\b", "they are"),
            (r"\blet's\b", "let us"),
        )
        for pat, rep in pairs:
            t = re.sub(pat, rep, t, flags=re.IGNORECASE)
    if not t.strip() and (text or "").strip():
        # the whole reply was table/code — never silently speak nothing
        t = "That part is better on a screen than out loud."
    return t


def _voice_timeout(explicit: float | None = None, default: str = "0") -> float | None:
    """HOUSE_SPEAK_VOICE_TIMEOUT: seconds, or 0/empty for no limit. One variable for every streamed-voice path, but each path
    keeps its own default (2026-10-07): the stream 45 s (it always had it; one shared "0" left a wedged server
    holding a line forever), the buffered line untimed in the house (User: keep the warm path untimed) and 90 s in
    a pack (on a Mac with no ffplay every line is buffered)."""
    if explicit is not None:
        return explicit
    raw = os.environ.get("HOUSE_SPEAK_VOICE_TIMEOUT", default).strip()
    return None if raw in ("", "0", "inf", "none") else float(raw)


VOICE_TEXT_CAP = 800


def _voice_text(text: str, where: str = "voice") -> str:
    """Cap a streamed-voice line; never silent (no silent cuts): cap_text cuts at a sentence end or a space, says
    so on stderr, keeps the whole line and puts the cut on the glass (cut_note); the line log gets the event."""
    if len(text) <= VOICE_TEXT_CAP:
        return text
    cut = cap_text(text, VOICE_TEXT_CAP, where)
    _line_log("voice_text_truncated", chars=len(text), kept=len(cut))
    return cut


def voice_pcm(text: str, voice: str, timeout: float | None = None) -> tuple[bytes, int]:
    timeout = _voice_timeout(timeout, default="0" if _HOUSE else "90")
    if not VOICE_URL:
        raise RuntimeError("no streamed voice on this machine (VOICE_URL / house config voice_url)")
    body = json.dumps({"text": _voice_text(text, "voice"), "voice": voice}).encode()
    req = urllib.request.Request(
        VOICE_URL, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        sr = int(resp.headers.get("X-Sample-Rate") or 24000)
        # chunked L16 — read all body
        raw = resp.read()
    # may be raw s16le without chunk framing if some proxies strip TE;
    # The voice uses chunked transfer: strip chunk headers if present
    if b"\r\n" in raw[:32]:
        # decode chunked manually
        out = bytearray()
        i = 0
        while i < len(raw):
            j = raw.find(b"\r\n", i)
            if j < 0:
                break
            try:
                n = int(raw[i:j], 16)
            except ValueError:
                out.extend(raw[i:])
                break
            i = j + 2
            if n == 0:
                break
            out.extend(raw[i : i + n])
            i = i + n + 2  # skip data + CRLF
        raw = bytes(out)
    return raw, sr


# WHAT ACTUALLY FAILED (2026-10-07, .101): every failure on the streamed path ended in "no speech engine answered
# (voice http://127.0.0.1:8188/stream ...)", so a voice that WAS serving and a computer that could not PLAY the line
# (no `pactl` / `paplay`) read the same, and the reason sat only in the speak log. The last line - the one the Wall
# shows - now says which it was, in plain words. Nothing about what is tried, or in what order, changes here.
PLAYER_TOOLS = {"pactl": "pulseaudio-utils", "paplay": "pulseaudio-utils", "pacat": "pulseaudio-utils",
                "parec": "pulseaudio-utils", "ffplay": "ffmpeg", "ffmpeg": "ffmpeg", "afplay": "macOS"}


def why_failed(e: BaseException, url: str = "") -> tuple[str, bool]:
    """(plain reason, played): played=False when the voice answered and the computer could not play the line."""
    import urllib.error
    where = (url or VOICE_URL or "").rsplit("/stream", 1)[0].replace("http://", "")
    if isinstance(e, FileNotFoundError):
        tool = Path(str(e.filename or "")).name
        if tool in PLAYER_TOOLS:
            return ("this computer cannot play sound for her: the program '%s' is not installed (it comes with %s)"
                    % (tool, PLAYER_TOOLS[tool]), False)
        return ("this computer cannot play sound for her: %s is not installed" % (tool or e), False)
    if isinstance(e, urllib.error.HTTPError):
        return ("the voice at %s refused the line: HTTP %d" % (where, e.code), True)
    if isinstance(e, urllib.error.URLError):
        r = getattr(e, "reason", e)
        if isinstance(r, ConnectionRefusedError):
            return ("nothing answered at %s" % where, True)
        return ("the voice at %s did not answer: %s" % (where, r), True)
    if isinstance(e, (TimeoutError, OSError)) and "timed out" in str(e):
        return ("the voice at %s did not answer in time" % where, True)
    if isinstance(e, subprocess.CalledProcessError):
        return ("this computer cannot play sound for her: %s exited %s" % (
            Path(str(e.cmd[0] if e.cmd else "")).name, e.returncode), False)
    return ("%s: %s" % (type(e).__name__, e), True)


def voice_health(timeout: float = 0.5) -> dict:
    """Best-effort /health JSON from the voice server on VOICE_URL."""
    if not VOICE_URL:
        return {}
    try:
        with urllib.request.urlopen(VOICE_URL.rsplit("/", 1)[0] + "/health", timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception:
        return {}


_TURBO: dict = {}


def voice_is_turbo(health: dict | None = None, timeout: float = 0.3) -> bool:
    """True when the streamed voice is Chatterbox Turbo: [laugh]/[chuckle]/[cough] stay on its TTS line.

    A pack names it (_STREAMED, set by _crissa_tts_cfg); the house asks VOICE_URL's /health once a line."""
    force = str(os.environ.get("HOUSE_SPEAK_FORCE_TURBO_TAGS", "")).strip().lower()
    if force in ("1", "true", "yes", "on"):
        return True
    if force in ("0", "false", "no", "off"):
        return False
    if _STREAMED["name"]:
        return _STREAMED["name"] == "turbo"
    if health is None and "house" in _TURBO:
        return _TURBO["house"]
    h = health if health is not None else voice_health(timeout=timeout)
    _TURBO["house"] = str(h.get("engine") or "") == "chatterbox-turbo"
    return _TURBO["house"]


def cap_text(text: str, cap: int, where: str) -> str:
    """At most `cap` chars, cut at a sentence end (else a space) and SAID on stderr (ship review 2026-10-07: a
    long line was cut mid-word at 800 with no word of it, and the mouth and the audio ended in different places)."""
    t = text or ""
    if len(t) <= cap:
        return t
    head = t[:cap]
    cut = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    cut = cut + 1 if cut >= cap // 2 else head.rfind(" ")
    out = (head[:cut] if cut >= cap // 2 else head).rstrip()
    print("line cut: %d -> %d chars (%s cap %d)" % (len(t), len(out), where, cap), file=sys.stderr, flush=True)
    cut_note(where, len(out), len(t))
    return out


_CUT: dict = {"text": "", "posted": False}   # the line as asked (main sets it) and whether the glass was told


def cut_note(where: str, kept: int, total: int) -> dict | None:
    """A cut is never lost (the User 2026-10-07): the whole line goes to <home>/cut-text/line-<sha12>.txt (the
    folder crissa_talk.keep writes and the player serves at /v1/cut/<name>), the line log gets `cuts`, and the
    player is told ONCE a line, so the glass shows "line: Cut at N of M characters" with the whole text a click
    away. Never raises; a player that does not know /v1/cut answers 404 and the file and the log still stand.
    Kill HOUSE_SPEAK_CUT_NOTE=0 (the stderr line stays)."""
    rec = {"where": where, "kept": int(kept), "total": int(total)}
    _LINE.setdefault("cuts", []).append(rec)
    if os.environ.get("HOUSE_SPEAK_CUT_NOTE", "1").strip().lower() in ("0", "off", "false", "no"):
        return None
    full = _CUT["text"] or ""
    if not full:
        return None
    try:
        import hashlib
        name = "line-%s.txt" % hashlib.sha256(full.encode()).hexdigest()[:12]
        f = _crissa_home() / "cut-text" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(full, encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print("cut note: the whole line was not kept (%s)" % e, file=sys.stderr, flush=True)
        return None
    rec["name"] = name
    if _CUT["posted"]:
        return rec
    _CUT["posted"] = True
    try:
        body = json.dumps({"what": "line", "kept": int(kept), "total": len(full), "name": name}).encode()
        req = urllib.request.Request(_player_url("/v1/cut"), data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=0.5).close()
        rec["told"] = True
    except Exception as e:  # noqa: BLE001
        rec["told"] = "%s" % type(e).__name__
    return rec


def voice_pcm_robust(text: str, voice: str, timeout: float | None = None,
                    keep_turbo_tags: bool | None = None) -> tuple[bytes, int, str]:
    """Synthesize with contraction normalize + short-clip retry.

    Returns (pcm, sr, note). note is empty on first-try success.
    """
    # ~0.25s mono s16 @ 24k — below this is "ok" but not hearable as a reply
    min_pcm = int(os.environ.get("HOUSE_SPEAK_MIN_PCM", "12000"))
    primary = normalize_for_voice(text, keep_turbo_tags=keep_turbo_tags)
    pcm, sr = voice_pcm(primary, voice, timeout=timeout)
    note = "normalized" if primary != text else ""
    if len(pcm) >= min_pcm:
        return pcm, sr, note
    # Retry alternate phrasing once
    alt = normalize_for_voice(text.replace(",", " ").replace("  ", " ").strip(), keep_turbo_tags=keep_turbo_tags)
    if alt and alt != primary:
        pcm2, sr2 = voice_pcm(alt, voice, timeout=timeout)
        if len(pcm2) > len(pcm):
            pcm, sr, note = pcm2, sr2, "retry-alt"
    if len(pcm) < min_pcm:
        pcm3, sr3 = voice_pcm("Yes. I am listening.", voice, timeout=timeout)
        if len(pcm3) > len(pcm):
            return pcm3, sr3, "fallback-listen"
    return pcm, sr, note or "short"


def occupancy_mode() -> str:
    try:
        raw = GPU_MODE_FILE.read_text(encoding="utf-8").strip().split()
    except OSError:
        return ""
    return (raw[0] if raw else "").strip().lower()


def voice_healthy(timeout: float = 0.5) -> bool:
    if not VOICE_URL:
        return False
    try:
        with urllib.request.urlopen(VOICE_URL.rsplit("/", 1)[0] + "/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def pick_engine(explicit: str | None = None) -> str:
    """auto: Standard → the main voice (MAIN). Render|Beast → the main voice when it answers (Voice ON
    keeps it resident, so a line costs no VRAM), else this machine's render engine on the CPU (lib/house_voices
    RENDER_ENGINE; none in a pack). Measured 2026-09-13 (the User: "no sound works from Say"): the Composer's drill
    line on the CPU engine was 37 s of silence before the first sound; the voice streamed its first hop in 2.1 s.
    HOUSE_SPEAK_RENDER_VOICE=0 = the render engine first. Env HOUSE_SPEAK_ENGINE wins."""
    raw = (explicit or os.environ.get("HOUSE_SPEAK_ENGINE") or "auto").strip().lower()
    if raw in (MAIN, "voice"):
        return MAIN
    if _house_engine(raw) is not None:
        return raw
    render = str(getattr(_HV, "RENDER_ENGINE", "") or "")
    if render and occupancy_mode() in ("render", "beast"):
        render_main = os.environ.get("HOUSE_SPEAK_RENDER_VOICE", "1").strip().lower() not in ("0", "false", "no", "off")
        if render_main and voice_healthy():
            return MAIN
        return render
    return MAIN


def _house_engine(name: str):
    """This machine's own engine by that name (lib/house_voices ENGINES: fn(text, voice, cap_text) -> (pcm, sr)), or
    None: in a pack, and for any name the voice seam owns."""
    return (getattr(_HV, "ENGINES", None) or {}).get(name) if name and _HV is not None else None


LEAD_SILENCE_MS = int(os.environ.get("HOUSE_SPEAK_LEAD_MS", "400"))
# Vocative lean-in: the voice synths during the enter; paplay waits so Yeah?
# lands on the closeup loop, not mid-lean (mouth still desk-scale).
# 0 = play as soon as ready.
_NOT_BEFORE = 0.0


def hold_until_not_before() -> None:
    """Sleep until --not-before. Cap 8s so a bad stamp cannot mute her."""
    t = float(_NOT_BEFORE or 0.0)
    if t <= 0:
        return
    delay = t - time.time()
    if delay <= 0:
        return
    time.sleep(min(delay, 8.0))

# --- the air clock ------------------------------------------------------
# `speaking` is the EAR's gate and opens early on purpose: the lead pad is
# silence, so being deaf through it costs nothing. The GLASS needs a different
# answer — when the SINK actually starts her voice — because a mouth that
# opens before the first word reads as a dub, not as a person.
#
# MEASURED 2026-08-27, parec on the speaker dongle's monitor against t_pad_write,
# 10 runs, median 34.5 ms. Do NOT substitute prebuf_ms: `--latency-msec` is a
# buffer SIZE, not a pre-roll (100/500/2000 ms all measured ~34 ms), and using
# 500 here would open her mouth 460 ms LATE — worse than the bug it replaces.
# MEASURED AGAIN 2026-09-18 at the EAR (the User: "we are not measuring from speaker maybe? …
# or from mic would be more like ear"): scripts/mouth-air-latency.py, eight tones through
# paplay on the canceller sink with these flags, quiet room, speaker in place — reSpeaker (the
# room's ear) 111 ms, Shure 79 ms, the sink's own monitor −4 ms. The digital path adds
# nothing; the ~75 ms the old number missed is the sink's device buffer, the DAC and the
# air, minus ~20 ms of the instrument's own capture buffer. 90 is the ear. Re-run the
# script when the sink, the speaker or the mics move.
MOUTH_LATENCY_MS = float(os.environ.get("HOUSE_MOUTH_LATENCY_MS", "90"))


def sheet_gaps_on() -> bool:
    """A pause in the voice is a pause in the sheet (the User 2026-10-12, "I agree to all fixes"). Turbo streams a line
    sentence by sentence; while it makes the next sentence the player runs dry and the room hears silence, but the sheet
    stamped every row at air_at + the samples written, as if the audio never stopped. Every row after a pause landed
    that much early: on the 13:03 reading the wall's newest row sat 320-500 ms behind the clock at p10 and under 100 ms
    ahead 31 % of the time, so the painter held a stale row and then jumped. On: when written audio would play later
    than its stamp (the player ran dry), the rest of the line's rows move by the pause and one rest row covers it.
    A PACK TOO (round 15, 2026-10-12): Pocket in a pack runs dry the same way when it is slower than the player (a busy
    CPU at the start of an answer): replayed at 1.1x real time, rows after the pauses landed 230-330 ms early by the
    last pieces, about 95 ms with this on (docs/checkpoints/round15-gaps-pack-20261012). HOUSE_SPEAK_SHEET_GAPS=0, or
    the file <state home>/mouth-sheet-gaps.off (a pack's ~/.crissa), puts the old stamps back on the next line."""
    raw = os.environ.get("HOUSE_SPEAK_SHEET_GAPS", "").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return True
    try:
        import crissa_home
        return not (crissa_home.HOME / "mouth-sheet-gaps.off").exists()
    except Exception:  # noqa: BLE001
        return True


SHEET_GAP_MIN_S = float(os.environ.get("HOUSE_SPEAK_SHEET_GAP_MIN_MS", "40")) / 1000.0
# WHOLE-SHEET LEAD (the User 2026-09-11 "tad late to hit the shape … 100 ms"):
# every hop's pts is stamped this much EARLIER than its audio, so the glass
# shows each class before the sound. Measured at the sink: the first class
# already sat −97 ms (the 120 ms pre-open); the words after it sat ON their
# sound, and HOUSE_ALIGN_LEAD_MS could not move them — schedule() re-anchors
# the aligned spans onto the voiced region, which cancels that shift. This
# one is applied at the stamp, after the clock, so nothing cancels it. The
# on-air window is not moved; the Conductor's prep window (lead_ms 100)
# covers the head of it. 0 = off.
MOUTH_SHEET_LEAD_S = float(os.environ.get("HOUSE_MOUTH_SHEET_LEAD_MS", "0")) / 1000.0   # the spawner's env; see sheet_lead_s()

# ONE LEAD FOR EVERY SPEAKER (the User 2026-09-17: "unify it"). This constant came
# from whoever spawned the line: 0 for callouts and the hello (nobody set it),
# 200 for every real reply (ear-bridge's drop-in), the library dial for the
# Composer's Says — so a lead tuned and locked in the Composer never reached
# her replies. Now a line whose spawner did not hand it the lead on purpose
# (HOUSE_MOUTH_LEAD_SRC=explicit: a conductor's own Say, which carries ITS live
# dial — that is what a bench tunes with) asks the WALL conductor for its live
# sheet lead, once, as it starts. No answer in 0.3 s = the env's value, else
# 200 (the 09-11 eye-set value). Off: HOUSE_SPEAK_LEAD_UNIFY=0.
LEAD_UNIFY = os.environ.get("HOUSE_SPEAK_LEAD_UNIFY", "1").strip().lower() not in ("0", "false", "no", "off")
LEAD_FALLBACK_MS = 200.0
_LEAD: dict = {}


def resolve_sheet_lead_ms(env: dict | None = None, ask=None) -> tuple[float, str]:
    """(lead ms, where it came from). `ask()` returns the wall's live dial."""
    env = os.environ if env is None else env
    raw = env.get("HOUSE_MOUTH_SHEET_LEAD_MS")
    mine = float(raw) if raw not in (None, "") else None
    unify = str(env.get("HOUSE_SPEAK_LEAD_UNIFY", "1")).strip().lower() not in ("0", "false", "no", "off")
    if not unify:
        return (mine or 0.0), "env (HOUSE_SPEAK_LEAD_UNIFY=0)"
    if env.get("HOUSE_MOUTH_LEAD_SRC") == "explicit":
        return (mine or 0.0), "explicit (the conductor's own Say)"
    try:
        v = float((ask or _ask_wall_lead)())
        # round 36 (the User 2026-10-20: "a full second either way"): the floor is -625 ms (her mouth after her sound
        # is safe: measured, the player paints every row at -600); the ceiling stays 600 (lib/crissa_lipsync.py says why)
        return max(-625.0, min(600.0, v)), "the wall's live dial"
    except Exception:  # noqa: BLE001 — a conductor that is down must not cost her the line
        return (mine if mine is not None else LEAD_FALLBACK_MS), "fallback (the wall did not answer)"


_WALL: dict = {}      # the wall's answer, asked ONCE a line: the lead and the tune ride one request


def _tune_last_good_log(row: dict) -> None:
    """(b31 12-27) the row of lib/crissa_tune_last_good.py: in the line's log and on stderr (the other 'drawn head:' lines)."""
    _LINE["tune_last_good"] = row
    print("drawn head: the player did not answer in time - %s (%s%s)" % (
        "the last good answer is used" if row.get("used") else (
            "the last good answer WOULD be used (report)" if row.get("would_use") else "the old road: no drawn head assumed"),
        row.get("why", ""), (", %.1f s old" % row["age_s"]) if "age_s" in row else ""), file=sys.stderr, flush=True)


def _ask_wall() -> dict:
    if _WALL.get("d") is None:
        import urllib.request

        def fetch(wait: float) -> dict:
            req = urllib.request.Request(_player_url("/v1/mouth-tune"), data=b"{}",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=wait) as r:
                return json.loads(r.read().decode() or "{}")
        try:
            _lib = str(Path(__file__).resolve().parent.parent / "lib")
            if _lib not in sys.path:
                sys.path.insert(0, _lib)
            import crissa_tune_last_good as _tl      # build 31: a late answer is not 'no drawn head'
        except ImportError:                          # a lay that missed the module: the old ask, never a line that cannot start
            _tl = None
        box: dict = {}

        def traced(wait: float) -> dict:
            try:
                box["d"] = fetch(wait)
                return box["d"]
            except Exception as e:  # noqa: BLE001
                box["exc"] = e
                raise
        d = None
        if _tl is not None:
            try:
                d = _tl.read(traced, who="house-speak", log=_tune_last_good_log)
            except Exception:  # noqa: BLE001
                if "exc" in box:
                    raise                            # the player did not answer and nothing stands in: the old road
                d = box.get("d")                     # the shared reading itself failed: the answer it fetched, else ask plainly
        if d is None:
            d = fetch(0.3)
        _WALL["d"] = d
    return _WALL["d"]


def _ask_wall_lead() -> float:
    d = _ask_wall()
    # dial + the calibrated zero (2026-09-18); an older conductor answers the dial alone
    return float(d["sheet_lead_effective_ms"] if d.get("sheet_lead_effective_ms") is not None else d["sheet_lead_ms"])


# THE WHOLE TUNE REACHES HER REPLIES, NOT THE LEAD ALONE (the User 2026-09-27: "it is not
# translating our tunes very well"). A bench hands house-speak every timing dial
# (speak_timing_env); a real reply is spawned by the ear, which hands it none, so it ran on
# this code's own defaults - min hold 1.5 f, consonant 2.5 f, no pads, no elastic pause, no
# blip, no tail - under a lead that WAS the tune's. The wall's answer to the lead question
# already carries them all, so they cost no second request. A spawner that handed its own
# (HOUSE_MOUTH_LEAD_SRC=explicit) keeps them; no answer = the env as it is.
# Off: HOUSE_SPEAK_TUNE_UNIFY=0, or the file <state home>/speak-tune-unify.off.
TUNE_KEYS = (("min_hold", "HOUSE_MOUTH_MIN_HOLD", int, 1, 36), ("cons_hold", "HOUSE_MOUTH_CONS_HOLD", int, 1, 36),
             ("sent_pad", "HOUSE_MOUTH_SENT_PAD", int, 0, 36), ("word_pad", "HOUSE_MOUTH_WORD_PAD", int, 0, 36),
             ("pause_words", "HOUSE_MOUTH_PAUSE_WORDS", float, 0.0, 6.0), ("blip_words", "HOUSE_MOUTH_BLIP_WORDS", float, 0.0, 2.0),
             ("tail_words", "HOUSE_MOUTH_TAIL_WORDS", float, 0.0, 2.0),
             ("timing_lead_ms", "HOUSE_MOUTH_TIMING_LEAD_MS", float, 0.0, 400.0))


def tune_unify_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    if str(env.get("HOUSE_SPEAK_TUNE_UNIFY", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    try:
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        from crissa_home import HOME as _home
        return not (_home / "speak-tune-unify.off").is_file()
    except Exception:  # noqa: BLE001
        return True


def resolve_tune(env: dict | None = None, ask=None) -> tuple[dict, str]:
    """({ENV NAME: value as a string}, where it came from) - what to set before the clock loads."""
    env = os.environ if env is None else env
    if not tune_unify_on(env):
        return {}, "env (tune unify off)"
    if env.get("HOUSE_MOUTH_LEAD_SRC") == "explicit":
        return {}, "explicit (the spawner handed its own dials)"
    try:
        d = (ask or _ask_wall)() or {}
    except Exception:  # noqa: BLE001 - a conductor that is down must not cost her the line
        return {}, "fallback (the wall did not answer)"
    out = {}
    for key, name, kind, lo, hi in TUNE_KEYS:
        v = d.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        v = max(lo, min(hi, kind(round(v) if kind is int else v)))
        out[name] = str(v) if kind is int else ("%.3f" % v)
    return out, "the wall's live tune"


CALM_DEFAULT_HOPS = 3     # 1.5 f, approved by the User 2026-09-27 ("really nice now")


def resolve_calm(who: str, env: dict | None = None, read=None) -> tuple[int, str]:
    """(calm hops, where from). The calm merge is ON by default at CALM_DEFAULT_HOPS for every line
    (2026-09-27, so a pack carries it: its state home has no file). <state home>/mouth-calm.json =
    {"hops": N, "who": "bench" | "all"} overrides it - hops 0 turns it off; "bench" limits it to lines
    a bench spawned (its who ends @bench). An env value outranks the file."""
    env = os.environ if env is None else env
    raw = str(env.get("HOUSE_MOUTH_CALM_HOPS", "")).strip()
    if raw:
        return max(0, min(12, int(float(raw)))), "env"
    try:
        if read is None:
            lib = Path(__file__).resolve().parent.parent / "lib"
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from crissa_home import HOME as _home
            d = json.loads((_home / "mouth-calm.json").read_text(encoding="utf-8"))
        else:
            d = read()
        hops = max(0, min(12, int(float(d.get("hops") or 0))))
        scope = str(d.get("who") or "bench").strip().lower()
    except FileNotFoundError:
        return CALM_DEFAULT_HOPS, "default"
    except Exception:  # noqa: BLE001 - a bad file is off, and says so
        return 0, "off (mouth-calm.json unreadable)"
    if scope == "all" or (scope == "bench" and str(who or "").endswith("@bench")):
        return hops, "mouth-calm.json (%s)" % scope
    return 0, "off (the file is for %s)" % scope


# A VOICE'S SHAPE SWITCHES REACH EVERY LINE IT SPEAKS (the User 2026-09-27: "carry them to live").
# Crissa's bench runs espeak spelling, per-shape prep, split-to-next and no tail fade; the wall and
# the ear ran none, so a reply painted different SHAPES from the bench it was tuned on. They are
# env switches of a process, not dials, so they travel as a file: <state home>/speak-voice-env.json
# = {"crissa": {"HOUSE_MOUTH_G2P": "espeak", ...}}. A key the spawner already set wins. Read before
# any mouth module loads (they read these at import). Delete the file = off.
# The defaults travel in code so a pack carries them (2026-09-27); the file overrides per voice,
# and {"crissa": {}} in it turns Crissa's off. Lila's bench tuned with per-shape prep only.
VOICE_ENV_DEFAULT = {
    "crissa": {"HOUSE_MOUTH_G2P": "espeak", "HOUSE_MOUTH_CLASS_PREP": "1",
             "HOUSE_MOUTH_SPLIT_TO_NEXT": "1", "HOUSE_MOUTH_TAIL_FADE": "none"},
    "lila": {"HOUSE_MOUTH_CLASS_PREP": "1"},
}
VOICE_ENV_KEYS = ("HOUSE_MOUTH_G2P", "HOUSE_MOUTH_CLASS_PREP", "HOUSE_MOUTH_CLASS_PREP_TABLE",
                  "HOUSE_MOUTH_CLASS_PREP_PAUSE_F", "HOUSE_MOUTH_SPLIT_TO_NEXT", "HOUSE_MOUTH_TAIL_FADE")


def resolve_voice_env(voice: str, env: dict | None = None, read=None) -> dict:
    env = os.environ if env is None else env
    try:
        if read is None:
            lib = Path(__file__).resolve().parent.parent / "lib"
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from crissa_home import HOME as _home
            d = json.loads((_home / "speak-voice-env.json").read_text(encoding="utf-8"))
        else:
            d = read()
    except FileNotFoundError:
        d = {}
    except Exception:  # noqa: BLE001 - a bad file is off
        return {}
    name = str(voice or "").split("@")[0].strip().lower()
    row = d[name] if isinstance(d, dict) and name in d else VOICE_ENV_DEFAULT.get(name, {})
    return {k: str(v) for k, v in row.items() if k in VOICE_ENV_KEYS and not str(env.get(k, "")).strip()}


def prime_tune() -> dict:
    """main() calls this once, after the lead: the clock's modules read these at import."""
    got, src = resolve_tune()
    if got:
        os.environ.update(got)
        for mod, names in (("mouth_timing", {"HOUSE_MOUTH_MIN_HOLD": "MIN_HOLD", "HOUSE_MOUTH_CONS_HOLD": "CONS_HOLD",
                                             "HOUSE_MOUTH_SENT_PAD": "SENT_PAD", "HOUSE_MOUTH_WORD_PAD": "WORD_PAD"}),
                           ("mouth_clock", {"HOUSE_MOUTH_PAUSE_WORDS": "PAUSE_WORDS", "HOUSE_MOUTH_BLIP_WORDS": "BLIP_WORDS",
                                            "HOUSE_MOUTH_TAIL_WORDS": "TAIL_WORDS"})):
            m = sys.modules.get(mod)          # already loaded (a library import): set it there too
            for name, attr in names.items():
                if m is not None and name in got and hasattr(m, attr):
                    setattr(m, attr, type(getattr(m, attr))(float(got[name])))
        global MOUTH_TIMING_LEAD_MS
        if "HOUSE_MOUTH_TIMING_LEAD_MS" in got and "MOUTH_TIMING_LEAD_MS" in globals():
            MOUTH_TIMING_LEAD_MS = float(got["HOUSE_MOUTH_TIMING_LEAD_MS"])
    print("tune: %s%s" % (src, (" - " + " ".join("%s=%s" % (k.replace("HOUSE_MOUTH_", "").lower(), v)
                                                   for k, v in sorted(got.items()))) if got else ""),
          file=sys.stderr, flush=True)
    return got


TURN_LEAD_MAX_AGE_S = 600.0


def _turn_lead_file() -> Path:
    return LINE_LOG.parent / "sheet-lead-turn.json"


def frozen_turn_lead_ms(ms: float, src: str, name: str | None = None, path: Path | None = None) -> tuple[float, str]:
    """(ANNOUNCED, ae's N5: the lead was 0.333 / 0.333 / 0.542 s inside one reply, so the drawn mouth's offset to her voice
    changed between its pieces) ONE sheet lead per reply: the reply's first piece (r<boot>-<token>-p1) keeps the lead it
    read; every later piece of the same reply (same r<boot>-<token>) takes that one. Off, no name, or a stale record: today."""
    name = _FH_NAME.get("name") if name is None else name
    if not announced_on() or not name or "-p" not in name:
        return ms, src
    turn, _, rest = str(name).rpartition("-p")
    order = rest.split("-s")[0]
    f = _turn_lead_file() if path is None else path
    try:
        if order == "1" and "-s" not in rest:
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(json.dumps({"turn": turn, "ms": round(float(ms), 2), "at": round(time.time(), 1)}))
            os.replace(tmp, f)
            return ms, src
        d = json.loads(f.read_text())
        if d.get("turn") == turn and time.time() - float(d.get("at") or 0) < TURN_LEAD_MAX_AGE_S:
            _LINE["sheet_lead_frozen_ms"] = float(d["ms"])
            return float(d["ms"]), "frozen for this reply (its first piece's lead; this piece read %d ms)" % round(ms)
    except Exception:  # noqa: BLE001 - no record: this piece's own lead, as today
        pass
    return ms, src


def prime_sheet_lead() -> float:
    """main() calls this once, before any sound: this process IS one line.
    Imported as a library (tests, the cache builder) nothing is asked and the
    env's value stands — a test must never read a live wall."""
    ms, src = resolve_sheet_lead_ms()
    ms, src = frozen_turn_lead_ms(ms, src)
    _LEAD["s"], _LEAD["src"] = ms / 1000.0, src
    print("sheet lead %d ms — %s" % (round(ms), src), file=sys.stderr, flush=True)
    return _LEAD["s"]


def sheet_lead_s() -> float:
    return _LEAD.get("s", MOUTH_SHEET_LEAD_S)


# HER SOUND WAITS FOR THE DRAWN HEAD (2026-11-24, checkpoint flashhead-wall-mode-20261124). FlashHead draws her head
# area 1.12 s of sound at a time and takes about 1.1 s to draw it, so a picture is ready only about 2.2 s after the
# first sound of its chunk exists. When the player says its FlashHead slot is on AND its drawing service answers and is
# warm (the `flashhead` block of the same /v1/mouth-tune answer the sheet lead comes from; no extra request), this line
# starts later by HOUSE_SPEAK_FLASHHEAD_LEAD_MS (default 1300): the silence pad grows by it, so air_at and every time
# stamp of the sheet and the sound rows move with her sound, and the player's sound buffer grows by it too, so her
# sound reaches the player that much earlier than it is heard. No answer, slot off, service down or warming = no
# extra lead: her speech never waits for a dead service. Kill: HOUSE_SPEAK_FLASHHEAD_LEAD_MS=0.
FLASHHEAD_LEAD_DEFAULT_MS = 1300.0       # 2026-11-24, with her sound posted as it is made: see the checkpoint note
_FLASHHEAD: dict = {}


def resolve_flashhead_lead_ms(env: dict | None = None, wall: dict | None = None, ask=None) -> tuple[float, str]:
    """(extra lead ms, why, in plain words). `wall` is the player's /v1/mouth-tune answer when one is in hand; a
    conductor's own Say (HOUSE_MOUTH_LEAD_SRC=explicit) asked nothing yet, so it asks once (`ask`)."""
    env = os.environ if env is None else env
    try:
        want = float(env.get("HOUSE_SPEAK_FLASHHEAD_LEAD_MS", FLASHHEAD_LEAD_DEFAULT_MS))
    except (TypeError, ValueError):
        want = FLASHHEAD_LEAD_DEFAULT_MS
    if want <= 0:
        return 0.0, "off (HOUSE_SPEAK_FLASHHEAD_LEAD_MS=0)"
    if wall is None and env.get("HOUSE_MOUTH_LEAD_SRC") == "explicit":
        try:
            wall = (ask or _ask_wall)()
        except Exception:  # noqa: BLE001 - a player that is down must not cost her the line
            wall = None
    fh = (wall or {}).get("flashhead") if isinstance(wall, dict) else None
    if not isinstance(fh, dict):
        return 0.0, "no extra lead: the player did not say the drawn head is on"
    if not fh.get("on"):
        return 0.0, "no extra lead: the drawn head is off"
    if not fh.get("answering"):
        return 0.0, "no extra lead: the drawing service is not answering or still warming up"
    return min(want, 3000.0), "the drawn head is on and its service answers"


def prime_flashhead_lead() -> float:
    """main() calls this once, after prime_sheet_lead(), off the answer that already came back (never a new wait)."""
    global LEAD_SILENCE_MS
    if VOICE_OVER:
        return 0.0                                           # a voice over: no lead, no prepared line (the drawing service is not asked)
    ms, why = resolve_flashhead_lead_ms(wall=_WALL.get("d"))
    if ms > 0 and flashhead_ready_on():
        # (a2) no fixed lead: every line goes to the service as a prepared line and her sound starts once its first shown
        # chunk is drawn (_wait_drawn); the silence pad and the player's buffer stay as without the drawn head
        _FLASHHEAD["ms"], _FLASHHEAD["ready"] = 0.0, True
        print("drawn head: her sound starts when its first pictures are drawn (no fixed lead) - %s" % why,
              file=sys.stderr, flush=True)
        return 0.0
    _FLASHHEAD["ms"] = ms
    if ms > 0:
        LEAD_SILENCE_MS = LEAD_SILENCE_MS + int(round(ms))
        print("drawn head: her sound starts %d ms later (silence pad now %d ms) - %s"
              % (round(ms), LEAD_SILENCE_MS, why), file=sys.stderr, flush=True)
    return ms


def flashhead_lead_ms() -> float:
    return float(_FLASHHEAD.get("ms") or 0.0)


# (a2) HER SOUND STARTS WHEN THE DRAWN HEAD IS READY (2026-11-25, G2: the fixed lead above cost 2.82 s on EVERY line, 6 s to her
# first sound against 3.4 s on tiles, and a 3.5-4 s pause after each clause). HOUSE_SPEAK_FLASHHEAD_READY=1: with the drawn head
# on and answering (the fixed lead's own condition), no fixed lead is added; every line's sound goes to the drawing service as
# it is made, as a prepared line (the prepare-and-hold path's _Prepared), and once this process holds the speech lock it waits
# until the line's first SHOWN chunk is drawn (/line/state shown_drawn_s; never past HOUSE_SPEAK_FLASHHEAD_READY_CAP_MS, 3000),
# then plays with the normal pad. With the service's quiet lead drawn while idle (HOUSE_FLASHHEAD_PRIME_LEAD) that is one
# chunk's drawing (about 0.85 s), less what was drawn during his end-of-speech wait (prepare and hold). Off = the fixed lead.
def flashhead_ready_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_SPEAK_FLASHHEAD_READY", "0")).strip().lower() in ("1", "true", "yes", "on")


# (e) THE PAD DURING THE DRAW (dd 11-25, from the pack "Hey." timeline: the drawn route paid its 0.4 s silence pad AFTER the
# first chunk was drawn, where tiles pay it during the hold: +0.5 s to her first sound). HOUSE_SPEAK_FLASHHEAD_PAD_OVERLAP=1
# (with READY on): at the release the player opens at once and plays silence WHILE the first shown chunk is drawn, kept at
# most PAD_AHEAD_S ahead of real time; her voice follows the moment the pictures are in hand, never before the full pad has
# played (what the pad protects, 08-04: his sink woke from suspend and clipped her first words: the sink is already playing
# silence when her first syllable arrives). Off = today (wait for the pictures, then the pad).
PAD_AHEAD_S = 0.1
PAD_BLOCK_S = 0.04


def pad_overlap_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_SPEAK_FLASHHEAD_PAD_OVERLAP", "0")).strip().lower() in ("1", "true", "yes", "on")


def _pad_while_drawn(prep, write, sr: int, t_pad: float, min_s: float, clock=time.time, sleep=time.sleep,
                     busy=None) -> float:
    """(e) Silence into the player while the prepared line's first shown chunk is drawn (paced: at most PAD_AHEAD_S queued
    ahead of real time), then topped up to min_s; returns the seconds of silence written (her voice is heard that long after
    t_pad, + the sink's latency)."""
    block = b"\x00" * (2 * int(sr * PAD_BLOCK_S))
    written = [0.0]
    last_mic = [0.0]

    def feed(_poll):
        now = clock()
        if now - last_mic[0] >= 0.05:
            last_mic[0] = now
            _mic_broadcast_check("during_pad", pad_write=write, sr=sr, t_pad=t_pad, written=written,
                                 clock=clock, sleep=sleep)
        if t_pad + written[0] - clock() < PAD_AHEAD_S:
            write(block)
            written[0] += PAD_BLOCK_S
        sleep(0.01)
    _wait_drawn(prep, poll_s=0.01, clock=clock, sleep=feed, busy=busy)
    _wait_player(prep, clock=clock, sleep=feed)          # (a3) and in the player's hands, the silence still flowing
    while written[0] + 1e-9 < min_s:
        write(block)
        written[0] += PAD_BLOCK_S
    _LINE["pad_overlap_s"] = round(written[0], 3)
    return written[0]


def flashhead_ready_cap_s(env: dict | None = None) -> float:
    env = os.environ if env is None else env
    try:
        return max(0.0, float(env.get("HOUSE_SPEAK_FLASHHEAD_READY_CAP_MS", "3000")) / 1000.0)
    except (TypeError, ValueError):
        return 3.0


# (a3) HER VOICE WAITS FOR THE PICTURES IN THE PLAYER (b30, his 12-16: 'If we could get rid of that pesky first sentence jump
# it would actually be perfect'; 'invisible fix for sure'). The wait above (a2) ends when the SERVICE has drawn the first shown
# chunk; the player fetched a piece's pictures only once it opened it, at its own t0 when the piece before was held in its tail
# (the knees pose's seam hold), so the long part of a reading showed her filmed loop for 0.21 s (12:42, r42502-3-p6; 0.26 s
# at 12:40, r42502-0-p10, 140 pictures fetched after a 0.3 s announce lead). With HOUSE_SPEAK_WAIT_PLAYER_PICTURES (default 1;
# with the announced road): once (a2) ends on 'drawn', the player is told the piece is COMING (POST /v1/flashhead/announce
# {"state": "coming"}; the slot fetches its first pictures ahead, CRISSA_FLASHHEAD_PREFETCH) and her pad holds until the player
# holds WAIT_PLAYER_N of them (28, one chunk), never past WAIT_PLAYER_CAP_S (0.8). The wait is silence inside the pad: at the
# reading's turn there are 2.4 s of quiet already. A player that does not fetch ahead (409) or does not answer = no wait.
# 0 = today.
def wait_player_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_SPEAK_WAIT_PLAYER_PICTURES", "1")).strip().lower() not in ("0", "off", "false", "no", "")


def wait_player_cap_s() -> float:
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_WAIT_PLAYER_CAP_S", "0.8") or 0.8))
    except (TypeError, ValueError):
        return 0.8


def wait_player_n() -> int:
    try:
        return max(1, int(float(os.environ.get("HOUSE_SPEAK_WAIT_PLAYER_N", "28") or 28)))
    except (TypeError, ValueError):
        return 28


def _coming_post(body: dict) -> dict | None:
    """POST the player's announce route; its JSON answer, or None (refused, old player, no answer). Never raises."""
    try:
        req = urllib.request.Request(announce_url(), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=0.2) as r:
            out = json.loads(r.read() or b"{}")
        return out if isinstance(out, dict) else None
    except Exception:  # noqa: BLE001 - the player's trouble never touches her voice
        return None


def _wait_player(prep, post=None, clock=time.time, sleep=time.sleep, poll_s: float = 0.02) -> float:
    """(a3) Hold her pad until the player holds the piece's first pictures (or the cap). Returns the seconds waited; the
    line log gets player_wait_s / player_wait_why / player_in_hand. Never raises."""
    try:
        if prep is None or not (wait_player_on() and announced_on()):
            return 0.0
        line = str(getattr(prep, "line", "") or "")
        if not line or getattr(prep, "refused", None) or getattr(prep, "declined", ""):
            return 0.0
        if not str(_LINE.get("drawn_wait_why") or "drawn").startswith("drawn"):
            return 0.0                                   # capped or declined at the service: nothing to wait for here
        post = _coming_post if post is None else post
        t0 = clock()
        cap, need = wait_player_cap_s(), wait_player_n()
        n, why = 0, "in hand"
        while True:
            ans = post({"line": line, "state": "coming"})
            if not isinstance(ans, dict) or not ans.get("ok"):
                why = "the player does not fetch ahead (%s)" % (str((ans or {}).get("why") or (ans or {}).get("error") or "no answer")[:60])
                break
            n = int(ans.get("in_hand") or 0)
            if n >= need:
                break
            if clock() - t0 >= cap:
                why = "cap (%d of %d in hand)" % (n, need)
                break
            sleep(poll_s)
        waited = round(clock() - t0, 3)
        _LINE["player_wait_s"], _LINE["player_wait_why"], _LINE["player_in_hand"] = waited, why, n
        return waited
    except Exception as e:  # noqa: BLE001
        _LINE["player_wait_why"] = "error: %s" % type(e).__name__
        return 0.0


# (b) THE REST OF A REPLY JOINS THE RUNNING DRAWING (2026-11-25, G2). HOUSE_SPEAK_FLASHHEAD_JOIN=1 (with READY on): a line that
# is not held (the bridge's prespeak starts the rest of her reply while her clause plays) first asks the service to JOIN the
# line it is drawing (POST /line/join): its sound is placed at the clause's end + HOUSE_SPEAK_FLASHHEAD_JOIN_GAP_MS (400, the
# tiles' own pause between clauses) and drawn on through the pause, and this process plays it so it is heard exactly then
# (its silence pad is cut to fit; no wait for drawing). Refused (no line on the air, too late to keep the drawing going): the
# line goes as READY above. A join that cannot keep its time, or is stopped before it plays, is dropped (/line/unjoin).
def flashhead_join_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_SPEAK_FLASHHEAD_JOIN", "0")).strip().lower() in ("1", "true", "yes", "on")


def flashhead_join_gap_s(env: dict | None = None) -> float:
    env = os.environ if env is None else env
    try:
        return max(0.0, float(env.get("HOUSE_SPEAK_FLASHHEAD_JOIN_GAP_MS", "400")) / 1000.0)
    except (TypeError, ValueError):
        return 0.4
# One switch back to the old pre-paplay open.
MOUTH_AIR = os.environ.get("HOUSE_MOUTH_AIR", "1") not in ("0", "false", "no")
# A VOICE OVER HER FILMED LOOP (build 27, after-26 item 15): the ear bridge sets HOUSE_SPEAK_VOICE_OVER=1 on a reading's
# pieces while the player holds her heads-down (the hold op, lib/tool_work_down). Her sound and the ear's gate only: no
# mouth sheet (a sheet reads as "on the air" and lifts her) and no drawn line (prime_flashhead_lead). Default 0 = today.
VOICE_OVER = os.environ.get("HOUSE_SPEAK_VOICE_OVER", "0").strip().lower() in ("1", "true", "yes", "on")
MOUTH_AIR = MOUTH_AIR and not VOICE_OVER
# Where the sheet goes: VO_MOUTH_URL (the player hands its own), else this machine's glass server (house
# config mouth_url), else the pack's own player, which keeps the sheet itself.
MOUTH_URL = (os.environ.get("VO_MOUTH_URL", "").strip() or _house_value("mouth_url") or _player_url("/v1/mouth"))
# F1a/F1b — A SHEET SLOT IS HALF A FILM FRAME (the User 2026-09-20: "F1a f1b,
# f2a f2b, like that"). Every row of the sheet is one semiframe of WALL time,
# so slot n belongs to film frame n // 2 at ANY playback rate.
#
# WHAT WAS WRONG. The slot was a flat 20 ms of playback. A film frame is
# 1000/fps/rate ms of wall, so slots-per-frame was 2.08 at 1x but 8.33 at
# quarter speed — the dwell dials silently meant a QUARTER as much film time
# down there. min_hold 1 read "0.48 f" on the Composer and was really 0.12 f,
# and `cons_seen` (consonant runs >= 2 FILM frames) collapsed to 30 %, which
# dragged r to 0.42. That is the whole reason the AutoTuner forced 1x: a tune
# found at 1/4 could not transfer, so the run was locked to the one speed
# where the grid happened to be honest.
#
# Dividing by the rate here makes the slot stretch with the film, so the
# analysis hop downstream (`MOUTH_HOP_MS * tempo`, and tempo already carries
# the rate) comes out CONSTANT at 1000/fps/2 x speech-tempo — the pre-atempo
# The voice bytes are read at the same content resolution at every speed, and the
# post-atempo sheet rows land on the film's own semiframes.
#
# At 24 fps 1x this is 20.83 ms, a 4 % shift from the old 20 — that is the
# whole behavioural risk, and it is why this landed with a checkpoint.
# Kill: HOUSE_SEMIFRAME_HOP=0 restores the flat 20 ms.
SLOTS_PER_FRAME = 2          # F<n>a, F<n>b — married to the frame, in order


def _semiframe_hop_ms() -> float:
    if os.environ.get("HOUSE_SEMIFRAME_HOP", "1").strip() in ("0", "false", "no"):
        return 20.0
    try:
        fps = float(os.environ.get("HOUSE_CLIP_FPS", "") or 24.0)
    except (TypeError, ValueError):
        fps = 24.0
    try:
        rate = float(os.environ.get("HOUSE_PLAY_RATE", "") or 1.0)
    except (TypeError, ValueError):
        rate = 1.0
    fps = max(1.0, min(240.0, fps))
    rate = max(0.05, min(4.0, rate))
    return (1000.0 / fps) / SLOTS_PER_FRAME / rate


MOUTH_HOP_MS = _semiframe_hop_ms()      # one semiframe of WALL time

# THE CLOCK. Default auto: hops use real word boundaries when rail-align
# (:8195) is already warm; a missing, cold or slow aligner leaves the
# letter-count clock in place. HOUSE_MOUTH_ALIGN=0 is the rollback.
# HOUSE_MOUTH_ALIGN=1 always tries (still fail-open inside arm_clock).
#
# expected_hops() is `letters x 0.08 s` spread evenly. Measured 2026-09-01 on
# clip-speak-phoneme against his hand-dragged word spans, the modelled TOTAL is
# 9.44 s against a true 9.33 s -- 1.01x, the rate is fine -- while mean |drift|
# is 0.27 s and the worst is 0.73 s. The distribution is what is wrong, so no
# better letters-per-second constant fixes it. rail-align returns real word
# boundaries; lib/mouth_clock turns them into a class per hop.
#
# Both clocks used to stamp hop 0 of the PCM as the first sound. The voice's pad
# (~0.5 s head, ~0.4 s tail) then stole 'Okay' and pushed 'variables' late.
# lib/mouth_timing.schedule pins the sheet to voiced energy on both the
# aligned and the letter path. PRE_OPEN is 20 ms. A small extra look-ahead
# (HOUSE_MOUTH_TIMING_LEAD_MS, default 120) beats the voice without the old
# 100-150 ms viseme lead, which reopened the early gap on an anchored clock.
#
# Graded against his 241 per-frame marks (bench/lipsync-keepup/clockfit.py):
# letter 22.4%, aligned 57.7%, his own spans 72.6%, still mouth 20.3%.
def _align_url() -> str:
    """HOUSE_ALIGN_URL, else this machine's aligner (house config align_url), else the pack's own port table."""
    got = os.environ.get("HOUSE_ALIGN_URL", "").strip() or _house_value("align_url")
    if got:
        return got
    try:
        import crissa_ports
        return crissa_ports.url("align") + "/align"
    except (ImportError, KeyError, AttributeError):
        return "http://127.0.0.1:%d/align" % (8195 + int(os.environ.get("CRISSA_PORT_OFFSET", "0") or 0))


MOUTH_ALIGN_URL = _align_url()


def _mouth_align_flag(raw: str | None) -> bool | None:
    """True/False forced; None means auto (probe :8195)."""
    s = (raw if raw is not None else "auto").strip().lower()
    if s in ("0", "false", "no", "off"):
        return False
    if s in ("1", "true", "yes", "on"):
        return True
    return None


MOUTH_ALIGN = _mouth_align_flag(os.environ.get("HOUSE_MOUTH_ALIGN", "auto"))
# SENTENCE STAMPS ON TURBO (the User 2026-10-10: "Can it stream so no lag?"). Turbo writes each sentence as one
# HTTP chunk; lib/turbo_stream.TurboReader pulls them at Turbo's pace on its own thread and each finished sentence
# is aligned at once, so the stamp lands while the sentence before it is still playing. Without it the read loop
# ran at PLAYBACK pace (tempo 1.0 has no ffmpeg stage) and the whole-line alignment started ~2 s before the line
# ended. HOUSE_ALIGN_FIRST_WAIT_S holds her first word up to that long for the first sentence's stamp (0 = no
# wait, the letter clock opens). Any mismatch falls back to the whole-line alignment. Default OFF:
# HOUSE_MOUTH_ALIGN_PIECES=1 arms it; this script is exec'd from disk for every line.
ALIGN_FIRST_WAIT_S = float(os.environ.get("HOUSE_ALIGN_FIRST_WAIT_S", "0.35"))


def align_pieces_on() -> bool:
    return os.environ.get("HOUSE_MOUTH_ALIGN_PIECES", "0").strip().lower() in ("1", "true", "yes", "on")


def _aligner_warm(timeout: float = 0.3) -> bool:
    url = MOUTH_ALIGN_URL.rsplit("/", 1)[0] + "/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            d = json.loads(r.read())
        return bool(d.get("ok") and d.get("warm"))
    except Exception:
        return False


def mouth_align_on() -> bool:
    """Use the aligned clock? Fail-open: never raise, never block first audio."""
    if MOUTH_ALIGN is False:
        return False
    if MOUTH_ALIGN is True:
        return True
    return _aligner_warm()
# Its own lead, NOT mouth_playlist's. Two clocks want different leads and the
# 100-200 ms clamp there was calibrated against a clock that was insensitive to
# it -- flat 20-23% at every lead. This one peaks sharply: 57.7% at 50 ms
# against 24.9% at 100 ms. Shipping the aligner at 100 would throw the gain away.
MOUTH_ALIGN_LEAD_MS = float(os.environ.get("HOUSE_ALIGN_LEAD_MS", "50"))
# Pre-open of the FIRST class into the pad, in ms. schedule() already
# pre-opens one hop (20 ms). the User 2026-09-07: 20 ms slightly behind; 40 ms
# still a frame or two late; 80 ms still the first Okay 1–2 frames late
# (two-step /oʊkeɪ/). 120 ms = 6 hops copied onto pad REST. Do NOT add
# this to the playhead index — that skipped Okay's OH on the heard vowel
# (Wall Background ~22 fps then missed it; Brave mjpg still caught it).
# 0 is Fable's stamp with no extra lead. Do not put HOUSE_VISEME_LEAD_MS
# (100-200) back on this path.
MOUTH_TIMING_LEAD_MS = float(os.environ.get("HOUSE_MOUTH_TIMING_LEAD_MS", "120"))
# Streaming only. Do not spend an alignment on a fragment that is mostly silence.
# How long the buffered path may wait for the alignment before giving up and
# speaking on the letter clock. Measured ~180 ms for a 3 s line warm; 0.6 s
# leaves room for a longer line without ever holding her voice noticeably.
MOUTH_ALIGN_WAIT_S = float(os.environ.get("HOUSE_ALIGN_WAIT_S", "0.6"))
_AIR_TEXT = ""
# THE FILM'S OWN WORD TIMES (2026-09-18). A tiles drill re-aligned the film's words
# against its stretched voice at every pass (rail-align, an 8 s HTTP timeout, a budget of
# 8 s + audio/8): warm and idle it runs 15x realtime and makes it; under the afternoon's
# load it ran 2x and the 42 s up-close-harvest-4 could not, so the LETTER CLOCK stood —
# the same words said far faster than the film ("detached from script", the User). The film's
# timeline already holds every word's frames; `--words <timeline.json>` uses them and asks
# no aligner. Heard seconds (film seconds / tempo). Empty = the aligner path as before.
_GIVEN_WORDS: list = []
_CLOCK_HOW = ""


def close_air_safely(air, air_until) -> None:
    """air.close() for a cleanup path: it writes the line's log note and posts the last sheet, and any raise in it used to skip
    the speech-lock release after it (2026-11-09: every Turbo line held the lock until the next barge). Never raises."""
    try:
        air.close(air_until)
    except Exception as e:  # noqa: BLE001
        print("mouth: closing the sheet failed (%s: %s); the line goes on" % (type(e).__name__, e), file=sys.stderr, flush=True)


# SHEET TAGS (2026-11-14, lib/sheet_tags; dark: HOUSE_MOUTH_SHEET_TAGS=1). [loudly] / [excitedly] / a word's "!" mark a loud span that rides the
# sheet's `clock` note to the painter (her open vowels wear <V>@loud there); [smile] cues one flourish after the line. Off = none of this runs.
_SHEET_SMILE = False             # this line carried [smile] (taken out before the line is cut into pieces, so the parent cues it once)
_SHEET_LOUD_MASK = None          # one bool per word of the mouth line


def _sheet_tags():
    """lib/sheet_tags when the switch is on, else None"""
    try:
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        import sheet_tags
        return sheet_tags if sheet_tags.on() else None
    except Exception:  # noqa: BLE001
        return None


def sheet_loud_note(air) -> dict:
    """{"loud": "1.20-1.85,..."}: this line's loud words as seconds after air_at, on the sheet's own clock (a word at heard second s is
    stamped at air_at + the pauses before it + s - the sheet lead, the same sum _flush uses for a row). {} until the aligner's word spans
    have landed, when nothing is loud, or when the switch is off. Never raises."""
    st = _sheet_tags()
    if st is None or not _SHEET_LOUD_MASK or not any(_SHEET_LOUD_MASK):
        return {}
    try:
        spans = getattr(air, "_word_spans", None)
        if not spans:
            return {}
        lead = sheet_lead_s()
        out = []
        for a, b in st.loud_spans(spans, _SHEET_LOUD_MASK):
            ga = air._gap_at(int(a * 1000.0 / MOUTH_HOP_MS))
            gb = air._gap_at(int(b * 1000.0 / MOUTH_HOP_MS))
            out.append((max(0.0, ga + a - lead), max(0.0, gb + b - lead)))
        return st.clock_note(out)
    except Exception:  # noqa: BLE001
        return {}


def emote_from_last_word(air) -> None:
    """THE EMOTE STARTS WHERE HER LAST WORD ENDS (crissa-da 2026-11-15, the bench readout: 'speech: filmed rest ... clock None' for ~0.4 s after the
    last word). The rows after her last word are the voice file's trailing silence, posted ahead with the speech, while the note used to leave only at
    close() - after the player drained. On the whole-file path the line is known before it plays, so the note is made now: from the end of her last
    voiced hop to the end of the smile after the file, and every post carries it (MouthAir._flush). Kill HOUSE_SPEAK_EMOTE_EARLY=0 (the note at close,
    as before). Never raises."""
    try:
        st = _sheet_tags()
        if st is None or not _SHEET_SMILE or os.environ.get("HOUSE_SPEAK_EMOTE_EARLY", "1").strip().lower() in ("0", "false", "off", "no"):
            return
        lv, end = air.last_voiced_end(), air.sheet_end()
        if lv is None:
            return
        start = max(0.0, float(lv) - float(air.air_at))
        dur = (float(end) - float(lv)) + float(st.smile_seconds())
        note = st.emote_note(_SHEET_SMILE, start, dur)
        air._emote_note = note
        # the whole file was fed in one call, so its posts are already QUEUED (paced to their pts, not sent): they carry the note too
        with air._q.mutex:
            for it in air._q.queue:
                if isinstance(it, dict):
                    it["clock"] = {**note, **(it.get("clock") or {})}
    except Exception:  # noqa: BLE001
        return


def smile_tail(air, air_until) -> None:
    """[smile]: THE NON-VERBAL SMILE AFTER HER LAST WORD (the User 2026-11-15: mouth tiles on the render she is on, not the filmed flourish).
    The line's sheet is given a tail of rest rows as long as the smile and its clock note names the span; the painter wears the library's smile
    series on those rests (HousePlayhead._sheet_smile). No class is added to the wire: the rows are plain rest. Off, or no [smile]: nothing is
    posted. Never raises."""
    st = _sheet_tags()
    if st is None or not _SHEET_SMILE or air_until is None:
        return
    try:
        dur = st.smile_seconds()
        n = max(1, int(round(dur * 1000.0 / MOUTH_HOP_MS)))
        start = float(air_until) - float(air.air_at)
        payload = {"air_at": air.air_at, "air_until": round(float(air_until) + dur, 4), "sr": air.sr, "hop_ms": MOUTH_HOP_MS,
                   "pts0": round(float(air_until), 4), "rms": [0.0] * n, "visemes": [0] * n, "speaker": _AIR_WHO,
                   "clock": {**(getattr(air, "_emote_note", None) or st.emote_note(_SHEET_SMILE, start, dur)), **sheet_loud_note(air)}}
        for _piece in split_payload(payload):
            air._q.put_nowait(_piece)
    except Exception:  # noqa: BLE001
        return


def line_clock_note() -> dict:
    """This line's lip clock for the player's log (round 11, .101: "please log the clock per line"): which clock the
    sheet ended on, how far into the line its stamps landed, the sheet lead and the voice. Numbers and short words."""
    try:
        lead = round(sheet_lead_s() * 1000.0, 1)
    except Exception:  # noqa: BLE001
        lead = None
    out = {"how": _CLOCK_HOW or "letter", "after_s": _LINE.get("aligned_after_s"),
           "first_s": _LINE.get("first_stamp_after_s"), "lead_ms": lead, "engine": _LINE.get("engine"),
           "marks": bool(_LINE.get("piece_marks")), "early": bool(_LINE.get("align_early")),
           "chars": _LINE.get("chars")}
    pieces = _LINE.get("pieces")
    pieces = pieces if isinstance(pieces, list) else []
    if pieces:
        # round 12: how many pieces were stamped before their audio began, and the most any one spoke unstamped
        late = [(round(p[1] - p[2], 2), p[0]) for p in pieces if p[1] > p[2]]
        out["pieces"] = len(pieces)
        out["early_pieces"] = len(pieces) - len(late)
        if late:
            out["late_s"], out["late_piece"] = max(late)
        # round 17: the same against her VOICE (a Pocket piece opens with 0.4-1.0 s of quiet, so "before they played"
        # counted silence as unstamped speech: .101's "0.78 s unstamped (piece 1)" was mostly her lead-in quiet), and
        # the silence the stamp hold added. Kill: HOUSE_SPEAK_VOICE_CLOCK=0 (the round-16 note).
        if os.environ.get("HOUSE_SPEAK_VOICE_CLOCK", "1").strip().lower() not in ("0", "false", "no", "off"):
            stamped = {p[0]: p[1] for p in pieces}
            voice = [(round(stamped[n] - v, 2), n) for n, v in (_LINE.get("piece_voice") or []) if n in stamped]
            if voice:
                out["voice_early"] = sum(1 for d, _n in voice if d <= 0)
                out["voice_late_s"] = max(0.0, max(d for d, _n in voice))
            if _LINE.get("stamp_hold_s") is not None:
                out["held_s"] = _LINE["stamp_hold_s"]
    return out
_AIR_WHO = "crissa"
_ROLL_WHO = {
    "crissa": "crissa",
    "lila": "lila",
}


def _house_voices():
    """lib/house_voices (the house's own speakers), or None in a pack: only its own absence answers None."""
    lib = Path(__file__).resolve().parent.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        import house_voices
    except ModuleNotFoundError as e:
        if e.name != "house_voices":
            raise
        return None
    return house_voices


_HV = _house_voices()
if _HV is not None:
    VOICE_ALIASES.update(_HV.VOICE_ALIASES)
    _ROLL_WHO.update(_HV.ROLL_WHO)


MOUTH_TEXT_CAP = 800


def pcm_is_playable(pcm: bytes, min_pcm: int | None = None) -> bool:
    """True when the voice returned enough s16le to be a hearable reply (~0.25s)."""
    if min_pcm is None:
        min_pcm = int(os.environ.get("HOUSE_SPEAK_MIN_PCM", "12000"))
    return len(pcm) >= min_pcm


def tail_starve_ms() -> float:
    """Max gap between voice chunks once paplay is live. Chop is a starved tail."""
    return float(os.environ.get("HOUSE_SPEAK_TAIL_STARVE_MS", "800"))


def chunk_starved(gap_ms: float, limit_ms: float | None = None) -> bool:
    if limit_ms is None:
        limit_ms = tail_starve_ms()
    return gap_ms > limit_ms


def _http_read(resp, n: int, timeout_s: float | None = None) -> bytes:
    """Read up to n bytes; TimeoutError if the socket exceeds timeout_s."""
    import socket

    if getattr(resp, "is_turbo_reader", False):
        return resp.read(n, timeout_s)

    raw = getattr(getattr(resp, "fp", None), "raw", None)
    if timeout_s is not None and raw is not None and hasattr(raw, "settimeout"):
        try:
            raw.settimeout(timeout_s)
        except Exception:
            pass
    try:
        return resp.read(n)
    except socket.timeout as e:
        raise TimeoutError("voice tail starve") from e


# THE WALL KEEPS 512 HOPS PER POST AND 600 ROWS IN ALL (voiceonly-home-server
# mouth_ingest, prod-locked). The buffered path (slow first voice chunk) fed a
# whole 21 s line in one feed() → one 1065-hop batch → the wall kept 10.24 s
# and the mouth stopped at "shut for r" while the voice went on (the User
# 2026-09-13 01:4x). Posts are cut into ≤ POST_MAX_HOPS pieces and the drain
# paces them: a piece is posted once its first hop is within POST_AHEAD_S of
# now, so the wall's window never sees more than ~8 s of future.
# 200 hops (4 s) per piece, posted 4 s ahead: the wall holds at most
# 0.5 s back + 4 s ahead + one 4 s piece = 425 rows < 600 (a first cut at
# 400 / 8 s put 671 rows on the wall at once and lost the line's first 1.4 s).
POST_MAX_HOPS = 200
POST_AHEAD_S = 4.0
# RENDER ONLY (the User 2026-10-16, the phone app: "see if you could serve the forward loop as an app"): a line is made,
# aligned and its whole sheet posted as fast as the machine goes, and nothing plays - the caller keeps --out and plays it
# elsewhere (a phone). No player, no post pacing, no TTS gate (the room hears nothing, so the ear is not deafened), no
# speech lock (Crissa's lines never wait on it). Needs HOUSE_SPEAK_BUFFER=1 (the whole line before the sheet). Default
# off = every house line exactly as before.
RENDER_ONLY = os.environ.get("HOUSE_SPEAK_RENDER_ONLY", "0").strip().lower() in ("1", "true", "yes", "on")


def split_payload(payload: dict, max_hops: int = POST_MAX_HOPS) -> list[dict]:
    """One /v1/mouth payload → pieces of ≤ max_hops with pts0 advanced."""
    rms = payload.get("rms")
    if not isinstance(rms, list) or len(rms) <= max_hops:
        return [payload]
    hop = float(payload.get("hop_ms") or MOUTH_HOP_MS) / 1000.0
    vis = payload.get("visemes")
    pts0 = float(payload.get("pts0"))
    out = []
    for k in range(0, len(rms), max_hops):
        piece = dict(payload)
        piece["rms"] = rms[k:k + max_hops]
        piece["pts0"] = round(pts0 + k * hop, 4)
        if isinstance(vis, list):
            piece["visemes"] = vis[k:k + max_hops]
        if k > 0:
            piece.pop("pcm16", None)      # the samples ride the first piece
        out.append(piece)
    return out


class MouthAir:
    """The envelope of what paplay is about to play, as a schedule.

    Every frame's ``pts`` is ``air_at + samples/sr`` — fixed when the bytes are
    written, not when the POST lands, so a slow or dropped POST shifts nothing.
    We write into paplay ahead of playback, so the wall receives each frame
    before the room hears it and can ease into a syllable instead of chasing it.

    Feed AFTER atempo (the bytes going into ``player.stdin``): that is the audio
    the room actually hears, so no TEMPO divisor is needed or wanted.
    """

    def __init__(self, air_at: float, sr: int):
        self.air_at = air_at
        _LIVE_AIR["air"] = self                   # round 20: the sheet a signal cuts (_mouth_cut)
        _LINE["sheets"] = int(_LINE.get("sheets") or 0) + 1
        _LINE.setdefault("air_at", round(air_at, 3))
        self.sr = sr
        self.samples = 0
        self._wt = None           # (b30 WRITE TIMES) the line's record, made at the first write (write_times_on)
        self.gap_s = 0.0          # the pauses so far, seconds (sheet_gaps_on)
        self._gaps: list = []     # [(hop index, gap_s from that hop on)]
        self._gaps_on = sheet_gaps_on()
        self._armed = False
        self._gate_fixed = False
        self.hop = max(1, int(sr * MOUTH_HOP_MS / 1000.0))
        self._tail = b""
        self._lvl = 0.0
        # priors from the 2026-08-27 measurement (p10 / p90)
        self._lo = 0.054
        self._hi = 0.138
        self._q: "queue.Queue" = queue.Queue(maxsize=64)
        self._batch: list = []
        # THE SAMPLES, NOT JUST THE LOUDNESS. `rms` is an envelope and drives
        # the strip fine, but a neural mouth needs a mel spectrogram, which
        # needs the audio itself. Same batch, same pts0, one extra key — so the
        # envelope and the samples can never disagree about when a word was.
        # Sent at native sr; the Conductor has numpy and does the 16 kHz
        # resample Wav2Lip wants. Never blocks paplay: on any trouble the key
        # is simply absent and the strip carries on.
        self._pcm: bytearray = bytearray()
        self._pcm_ahead = False   # the drawn head's sound rows are posted ahead by _AheadPcm instead (2026-11-24): the sheet carries none
        # The clock. `_spans` is None until an alignment lands; every read is
        # a plain attribute load of an immutable list, so no lock is needed
        # between the aligner thread and the paplay write path.
        self._spans = None
        self._align_on = False
        self._n_heard = None  # hops in HEARD time, once the voice has the whole clip
        self._rms_all: list[float] = []
        self._rest_clock: dict | None = None      # the unstamped words' own clock after the last stamp (round 13)
        self._voiced = False  # first hop above VOICE_RMS this take
        self._seq_i = 0       # viseme index among voiced hops only
        # Fable mouth_timing.schedule: whole voice PCM, then one class per hop
        # pinned to voiced energy. None until arm_clock has the utterance.
        self._clock_pcm: bytes | None = None
        self._clock_tempo = 1.0
        self._word_spans = None   # [(a, b), ...] heard seconds, or None
        self._char_spans = None   # per word [(c, a, b)] letter spans, or None (consonant onsets)
        self._timed = None        # cached list[int] from hops_scheduled
        self._clock_text = None   # the text `_clock_pcm` speaks when it is a sentence prefix (Turbo pieces)
        self._clock_partial = False   # True while later sentences are not stamped yet: their hops take the letter clock
        self._post_warned = False
        self._lead_sent = False
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._drain, daemon=True)
        self._t.start()

    # One POST of samples. Under the wall's 256 KB body cap after base64
    # (48000 raw -> 64000 encoded) and one second of 24 kHz audio.
    PCM_POST_BYTES = 48000

    # attack fast, release slow — a mouth closes slower than it opens, and a
    # raw RMS on a 20ms hop flickers like a VU meter.
    _ATT = 0.030
    _REL = 0.120

    def _write_time(self, pcm: bytes) -> None:
        """(b30 WRITE TIMES) one row for this write: [s since air, ms the write blocked, s since the write before, bytes,
        s of voice queued ahead of the ear before it]. Never raises; a few dict operations."""
        try:
            now = time.time()
            w = self._wt
            if w is None:
                if not write_times_on():
                    self._wt = False
                    return
                w = self._wt = {"n": 0, "bytes": 0, "max_block_ms": 0.0, "max_block_at_s": None, "max_wait_s": 0.0,
                                "max_wait_at_s": None, "min_ahead_s": None, "min_ahead_at_s": None, "notable": [],
                                "every_10th": []}
                _LINE["write_times"] = w
            elif w is False:
                return
            blk = _LAST_WRITE[1] if _LAST_WRITE[2] and now - _LAST_WRITE[0] < 5.0 else None
            _wl = getattr(self, "_wt_last", None)
            wait = None if _wl is None else now - _wl - (blk or 0.0)
            ahead = (self.sheet_end() - (now + MOUTH_LATENCY_MS / 1000.0)) if self.samples else None
            at = round(now - self.air_at, 3)
            row = [at, None if blk is None else round(blk * 1000.0, 1), None if wait is None else round(wait, 3), len(pcm),
                   None if ahead is None else round(ahead, 3)]
            w["n"] += 1
            w["bytes"] += len(pcm)
            self._wt_last = now
            if blk is not None and blk * 1000.0 > w["max_block_ms"]:
                w["max_block_ms"], w["max_block_at_s"] = round(blk * 1000.0, 1), at
            if wait is not None and wait > w["max_wait_s"]:
                w["max_wait_s"], w["max_wait_at_s"] = round(wait, 3), at
            if ahead is not None and (w["min_ahead_s"] is None or ahead < w["min_ahead_s"]):
                w["min_ahead_s"], w["min_ahead_at_s"] = round(ahead, 3), at
            if ((blk or 0.0) >= WRITE_SLOW_S or (wait or 0.0) >= WRITE_WAIT_S or (ahead is not None and ahead < WRITE_LOW_S)) \
                    and len(w["notable"]) < WRITE_TIMES_CAP:
                w["notable"].append(row)
            elif w["n"] % 10 == 1 and len(w["every_10th"]) < WRITE_TIMES_CAP:
                w["every_10th"].append(row)
        except Exception:  # noqa: BLE001 - a record never costs her voice
            pass

    def feed(self, pcm: bytes) -> None:
        """Called on the paplay write path. Must never block or raise."""
        self._write_time(pcm)
        try:
            if not self._armed:
                self._armed = True
                # air_at was predicted as "pad write + pad + sink". That is
                # right only when the voice bytes beat the pad out of the
                # buffer. MEASURED 2026-08-27: on a long line ffmpeg's atempo
                # muxer holds its first output ~2s, paplay underruns after the
                # pad, and the first word lands that much later. These bytes
                # are in the buffer NOW, so the later of the two is the truth,
                # and this self-corrects without guessing ffmpeg's buffering.
                # "NOW" holds only for bytes the player has been handed: every
                # caller writes, then feeds, and since 2026-10-13 the write is
                # in the player's pipe when it returns (_pipe_player). Before,
                # a write under Python's pipe buffer (4096 bytes on 3.12, 131072
                # on 3.14) sat in this process, and a short quiet prefix the
                # stamp hold wrote first was stamped here before the player had it.
                # Kill HOUSE_SPEAK_PIPE_FLUSH=0 puts that back.
                _was = self.air_at
                _LINE["first_bytes_ahead_s"] = round(_was - MOUTH_LATENCY_MS / 1000.0 - time.time(), 3)   # (FIRM AIR) < 0 = moved
                self.air_at = max(self.air_at,
                                  time.time() + MOUTH_LATENCY_MS / 1000.0)
                _rt = getattr(self, "_on_retime", None)
                if _rt is not None:
                    _LINE["arm_moved_s"] = round(self.air_at - _was, 3)    # (ANNOUNCED) every correction's size
                if _rt is not None and self.air_at - _was > RETIME_MIN_S:
                    # (ANNOUNCED, e4's JOB 1 note) her first bytes moved her air time later: the drawing and the player
                    # are told, off this write path
                    threading.Thread(target=_rt, args=(_was, self.air_at), daemon=True, name="air-retime").start()
                self._post_lead_prefix()
            elif self._gaps_on and self.samples:
                self._mind_gap()
            buf = self._tail + pcm
            step = self.hop * 2
            n = len(buf) // step
            for i in range(n):
                blk = buf[i * step:(i + 1) * step]
                acc = 0
                for j in range(0, len(blk), 2):
                    v = blk[j] | (blk[j + 1] << 8)
                    if v >= 32768:
                        v -= 65536
                    acc += v * v
                rms = math.sqrt(acc / max(1, len(blk) // 2)) / 32768.0
                dt = MOUTH_HOP_MS / 1000.0
                k = dt / ((self._ATT if rms > self._lvl else self._REL) + dt)
                self._lvl += (rms - self._lvl) * k
                # Auto-gain. MEASURED 2026-08-27 on a real voice turn: speech
                # spans only ~0.033..0.183 RMS, so an ABSOLUTE floor put 20% of
                # frames under it and the playhead stuttered 1.0 -> 0.26 -> 0.97
                # across ordinary words. Publish 0..1 between this turn's own
                # quiet and loud instead, so the wall needs no gain constant and
                # a louder or quieter voice reads the same.
                if self._lvl < self._lo:
                    self._lo = self._lvl
                else:
                    self._lo += (self._lvl - self._lo) * 0.0005   # creep up
                if self._lvl > self._hi:
                    self._hi = self._lvl
                else:
                    self._hi += (self._lvl - self._hi) * 0.0008   # sag down
                span = self._hi - self._lo
                if span < 0.02:
                    span = 0.02
                norm = (self._lvl - self._lo) / span
                norm = 0.0 if norm < 0.0 else (1.0 if norm > 1.0 else norm)
                self._batch.append(round(norm, 4))
                self._rms_all.append(round(norm, 4))
                self.samples += self.hop
            # Exactly the samples the RMS loop consumed, so pcm and rms cover
            # the same span and pts0 addresses both.
            if not self._pcm_ahead:
                self._pcm += buf[:n * step]
            self._tail = buf[n * step:]
            if len(self._batch) >= 5:          # ~100ms, the chunk cadence
                self._flush()
        except Exception:
            pass

    def _flush(self, air_until=None) -> None:
        if not self._batch and air_until is None:
            return
        rms = self._batch
        self._batch = []
        pts0 = self.air_at + self.gap_s + (self.samples - len(rms) * self.hop) / float(self.sr) - sheet_lead_s()
        try:
            payload = {
                "air_at": self.air_at, "air_until": air_until,
                "sr": self.sr, "hop_ms": MOUTH_HOP_MS,
                "pts0": round(pts0, 4), "rms": rms,
                "speaker": _AIR_WHO,    # who is on the air (the painter gates on it, 2026-09-18)
            }
            if not _HOUSE and (air_until is not None or _CLOCK_HOW):
                # the player's log names this line's lip clock (round 11); on every post once a clock has landed, so a
                # player that closes the line before the last post still has it (round 12, .101's answers logged none)
                payload["clock"] = line_clock_note()
            _loud = sheet_loud_note(self)
            if _loud:
                payload["clock"] = {**_loud, **(payload.get("clock") or {})}      # first, so the mailbox's 16-key cap never drops it
            if getattr(self, "_emote_note", None):
                # HER LINE'S EMOTE RIDES EVERY POST ONCE IT IS KNOWN (emote_from_last_word): the mailbox replaces its clock with each post's, so a note
                # posted once would be wiped by the next speech post; first in the dict, so the 16-key cap never drops it
                payload["clock"] = {**self._emote_note, **(payload.get("clock") or {})}
            vis = self._viseme_batch(len(rms), rms=rms)
            if vis:
                payload["visemes"] = vis
            # The samples for this same batch. Fail open — a mouth that loses
            # its audio falls back to the strip, it does not go silent.
            #
            # SPLIT, DO NOT DROP. The streaming path hands over ~100 ms at a
            # time, but the BUFFERED path (slow first hop, or
            # HOUSE_SPEAK_BUFFER=1) feeds the whole clip in one call — 4.2 s
            # measured, 201,600 bytes, which is over the wall's 256 KB POST
            # limit once base64'd. Dropping it there meant the neural mouth got
            # audio on fast turns and nothing on slow ones, which is exactly
            # backwards. Slice it and stamp each slice with its own pts.
            pcm_chunks: list = []
            try:
                pcm, self._pcm = bytes(self._pcm), bytearray()
                step = self.PCM_POST_BYTES - (self.PCM_POST_BYTES % 2)
                for off in range(0, len(pcm), step):
                    blk = pcm[off:off + step]
                    if not blk:
                        continue
                    pcm_chunks.append((
                        round(float(pts0) + (off / 2.0) / float(self.sr), 4),
                        base64.b64encode(blk).decode("ascii"),
                    ))
            except Exception as e:  # noqa: BLE001
                # Fail open, but LOUDLY. A silent except here swallowed a
                # NameError on this very block (2026-08-30) and the neural
                # mouth looked like it had no audio for an hour.
                print("mouth pcm slice failed: %s: %s" % (type(e).__name__, e),
                      file=sys.stderr, flush=True)
                self._pcm = bytearray()
                pcm_chunks = []
            if pcm_chunks:
                payload["pts0"], payload["pcm16"] = payload["pts0"], pcm_chunks[0][1]
            for _piece in split_payload(payload):
                self._q.put_nowait(_piece)
            # Remaining slices ride as audio-only payloads: same air_at, their
            # own pts, no rms (the envelope already went with the first).
            for pts, blob in pcm_chunks[1:]:
                self._q.put_nowait({
                    "air_at": self.air_at, "air_until": None,
                    "sr": self.sr, "hop_ms": MOUTH_HOP_MS,
                    "pts0": pts, "pcm16": blob, "speaker": _AIR_WHO,
                })
        except queue.Full:
            pass                                # drop the batch, never the audio

    def last_voiced_end(self) -> float | None:
        """When her last voiced hop (norm >= mouth_viseme.VOICE_RMS) ends on the sheet: air_at + its samples + the pauses before it; None = no voice yet"""
        try:
            from mouth_viseme import VOICE_RMS
            idx = max((i for i, x in enumerate(self._rms_all) if float(x) >= VOICE_RMS), default=None)
            if idx is None:
                return None
            return self.air_at + self._gap_at(idx) + (idx + 1) * self.hop / float(self.sr)
        except Exception:  # noqa: BLE001
            return None

    def sheet_end(self) -> float:
        """When the last written sample is heard: air_at + the samples + the pauses."""
        return self.air_at + self.gap_s + self.samples / float(self.sr)

    def _gap_at(self, hop_i: int) -> float:
        g = 0.0
        for i, gs in self._gaps:
            if hop_i >= i:
                g = gs
        return g

    def _mind_gap(self) -> None:
        """The player ran dry: these bytes play at now + latency, later than their stamp. Post what is pending on the
        old clock, one rest row where the voice stopped, and move the rest of the line by the pause."""
        due = self.sheet_end()
        heard = time.time() + MOUTH_LATENCY_MS / 1000.0
        gap = heard - due
        if gap < SHEET_GAP_MIN_S:
            return
        self._flush()
        try:
            from mouth_viseme import REST, class_index
            self._q.put_nowait({"air_at": self.air_at, "air_until": None, "sr": self.sr, "hop_ms": MOUTH_HOP_MS,
                                "pts0": round(due - sheet_lead_s(), 4), "rms": [0.0],
                                "visemes": [class_index(REST)], "speaker": _AIR_WHO})
        except Exception:  # noqa: BLE001 - a missed rest row leaves the last row up for the pause, as before
            pass
        self.gap_s += gap
        self._gaps.append((self.samples // self.hop, self.gap_s))
        _LINE["sheet_gaps"] = int(_LINE.get("sheet_gaps") or 0) + 1
        _LINE["sheet_gap_s"] = round(self.gap_s, 3)

    def _post_lead_prefix(self) -> None:
        """Hops covering [air_at − lead, air_at) so the jaw forms before sound."""
        if self._lead_sent:
            return
        self._lead_sent = True
        try:
            lib = Path(__file__).resolve().parent.parent / "lib"
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from mouth_playlist import viseme_lead_hops
            n = viseme_lead_hops(MOUTH_HOP_MS)
            if n <= 0:
                return
            vis = self._viseme_batch(n, hop0=0, shift=False, rms=[0.0] * n)
            hop = MOUTH_HOP_MS / 1000.0
            payload = {
                "air_at": self.air_at, "air_until": None,
                "sr": self.sr, "hop_ms": MOUTH_HOP_MS,
                "pts0": round(self.air_at - n * hop - sheet_lead_s(), 4),
                "rms": [0.0] * n, "speaker": _AIR_WHO,
            }
            if vis:
                payload["visemes"] = vis
            for _piece in split_payload(payload):
                self._q.put_nowait(_piece)
        except Exception:
            return

    def arm_clock(self, pcm: bytes, text: str, wait_s: float = 0.0,
                  tempo: float = 1.0) -> None:
        """Ask rail-align for real word boundaries, off the audio path.

        THE WHOLE UTTERANCE, OR NOTHING. Forced alignment forces EVERY token
        into the audio it is handed, so aligning a half-arrived stream against
        the full text does not give half an answer — it squeezes all 34 words
        into the first two seconds and is worse than the guess it replaces.
        The buffered path calls this before the first sample. The streaming
        path (HOUSE_SPEAK_BUFFER=0, the wall) calls it when the voice finishes
        generating — `buf` is then the whole utterance while the pump is still
        feeding the rest of the line, so the two clocks compose: letter-count
        covers the opening, aligned hops take the middle where the guess
        collapses.

        NEVER raises. A missing, cold or slow aligner leaves `_spans` as None
        and the letter clock carries on — the same fail-open contract as every
        other mouth extra here. Armed once per turn.

        Even without the aligner this is when we first know the WHOLE clip, so
        the letter clock is restamped onto heard duration. `expected_hops` is
        letters×0.08 s and ignores HOUSE_SPEAK_TEMPO (1.2). Hops are post-
        atempo. That mismatch stretched the viseme sheet longer than the
        audio: mouth started early, fell behind the words, finished late.

        `wait_s` > 0 joins the aligner for that long. The buffered path needs
        it: it publishes the whole envelope in one go before playback, so an
        answer that lands afterwards has nothing left to correct. That wait is
        added latency before she speaks — measured ~180 ms for a 3 s line.

        `tempo` divides every returned boundary. The streaming path aligns the
        raw voice bytes, which have not been through ffmpeg atempo yet, while
        MouthAir's hops count the audio the room actually hears. atempo is a
        pure linear time scale, so a word at pre-atempo t lands at t / tempo
        and nothing else about the alignment changes.
        """
        if not text or not pcm:
            return
        tempo = float(tempo or TEMPO or 1.0)
        self._clock_pcm = bytes(pcm)
        self._clock_tempo = tempo
        self._timed = None
        heard_s = (len(pcm) / 2.0 / float(self.sr or 24000)) / max(0.01, tempo)
        self._n_heard = max(8, int(round(heard_s * 1000.0 / MOUTH_HOP_MS)))
        self._restamp()
        if _GIVEN_WORDS:
            # the film's timeline, already in heard seconds: no aligner, no wait
            global _CLOCK_HOW
            lib = Path(__file__).resolve().parent.parent / "lib"
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from mouth_clock import spans_from_words, word_spans_for_timing, char_spans_for_timing
            ws = [dict(w) for w in _GIVEN_WORDS]
            spans = spans_from_words(ws, text=text)
            if spans:
                self._spans = spans
                self._word_spans = word_spans_for_timing(ws, text=text)
                self._char_spans = char_spans_for_timing(ws, text=text) if char_spans_on() else None
                self._timed = None
                self._restamp()
                _CLOCK_HOW = "film words (%d, timeline)" % len(ws)
                print("mouth clock: film words — %d from the timeline, no aligner" % len(ws),
                      file=sys.stderr, flush=True)
                return
        if not mouth_align_on() or self._align_on:
            return
        self._align_on = True

        def _go():
            try:
                body = json.dumps({
                    "text": text, "sr": self.sr,
                    "pcm16_b64": base64.b64encode(bytes(pcm)).decode("ascii"),
                }).encode()
                req = urllib.request.Request(
                    MOUTH_ALIGN_URL, data=body,
                    headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=8.0) as r:
                    out = json.loads(r.read())
                if not out.get("ok"):
                    raise RuntimeError(out.get("error") or "align refused")
                lib = Path(__file__).resolve().parent.parent / "lib"
                if str(lib) not in sys.path:
                    sys.path.insert(0, str(lib))
                from mouth_clock import spans_from_words, word_spans_for_timing, char_spans_for_timing
                ws = out["words"]
                if tempo and abs(tempo - 1.0) >= 0.01:
                    ws = [dict(w, a=w["a"] / tempo, b=w["b"] / tempo,
                               chars=[dict(c, a=c["a"] / tempo, b=c["b"] / tempo) for c in (w.get("chars") or [])] or None)
                          for w in ws]
                spans = spans_from_words(ws, text=text)
                if spans:
                    # One assignment, after the list is complete — a reader on
                    # the write path can only ever see None or a finished list.
                    self._spans = spans
                    self._word_spans = word_spans_for_timing(ws, text=text)
                    self._char_spans = char_spans_for_timing(ws, text=text) if char_spans_on() else None
                    self._timed = None
                    self._restamp()
                    global _CLOCK_HOW
                    _CLOCK_HOW = "aligned (%d words, %.0f ms)" % (len(out["words"]), out.get("ms", 0))
                    if not _HOUSE:
                        # how far into the line the stamp landed (NN: "aligned" alone named only the tail)
                        self._aligned_t = time.time()       # the buffered path re-reads it once it knows air_at
                        _LINE["aligned_after_s"] = round(self._aligned_t - float(self.air_at), 2)
                    print("mouth clock: aligned %d words in %.0f ms (%.0fx rt)"
                          % (len(out["words"]), out.get("ms", 0), out.get("rt", 0)),
                          file=sys.stderr, flush=True)
            except Exception as e:  # noqa: BLE001
                # Loud once. A silently absent clock looks like a model problem.
                print("mouth clock: align failed, letter clock stands (%s: %s)"
                      % (type(e).__name__, e), file=sys.stderr, flush=True)

        t = threading.Thread(target=_go, daemon=True)
        t.start()
        if wait_s > 0:
            # Scale with the line. The aligner runs at ~18x realtime, so a
            # flat budget that fits a 3 s line silently drops a 10 s one: this
            # exact case cost 571 ms against a 600 ms budget in testing. An
            # eighth of realtime is comfortable headroom over the measured
            # eighteenth, and it still cannot hold her voice for long.
            secs = len(pcm) / 2.0 / float(self.sr or 24000)
            t.join(timeout=wait_s + secs / 8.0)

    def _letter_nexp(self) -> int:
        """Letter-clock hop count for VOICED time, not the voice's pad.

        `expected_hops` is letters×0.08 s on the TEXT. Paplay hops are
        post-atempo (HOUSE_SPEAK_TEMPO, default 1.2). `_n_heard` is the
        whole clip including pad — do not use it as the viseme budget or
        silence steals 'Okay' and 'variables' never lands.
        """
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        from mouth_viseme import expected_hops

        n = expected_hops(_AIR_TEXT, MOUTH_HOP_MS)
        tempo = float(TEMPO or 1.0)
        if tempo >= 1.01:
            n = max(8, int(round(n / tempo)))
        return n

    def _make_rest_clock(self, pcm: bytes, text: str, tempo: float) -> dict | None:
        """THE REST OF THE LINE RESTARTS AT THE LAST STAMP (round 13, .101 under load: "lips falling behind on
        reading", a piece playing 2.2 s before its stamp landed). Until a piece is stamped its hops took the WHOLE
        line's letter clock, counted from the line's first hop: it knew nothing of Pocket's lead-in quiet or its pace, so
        by the second piece it pointed at the wrong words. Now the unstamped words (the line's words after the stamped
        ones) start at the stamped prefix's last hop, advance only on voiced hops (a quiet hop is an open rest), and are
        paced by the prefix's own voiced hops per letter. Never on the house (its pieces are Turbo's, off by default);
        HOUSE_MOUTH_REST_CLOCK=0 keeps the whole-line letter clock. None = no better guess."""
        try:
            if _HOUSE or os.environ.get("HOUSE_MOUTH_REST_CLOCK", "1").strip().lower() in ("0", "false", "no", "off"):
                return None
            from mouth_viseme import REST, REST_OPEN, VOICE_RMS, expected_hops, text_to_visemes, word_tokens
            sr = float(self.sr or 24000)
            start = int(round(len(pcm) / 2.0 / sr / max(0.01, float(tempo or 1.0)) * 1000.0 / MOUTH_HOP_MS))
            rest_words = word_tokens(_AIR_TEXT)[len(word_tokens(text)):]
            vis = [v for v in text_to_visemes(" ".join(rest_words)) if v not in (REST, REST_OPEN)]
            if not rest_words or not vis:
                return None
            voiced = sum(1 for x in self._rms_all[:start] if float(x) >= VOICE_RMS)
            exp = expected_hops(text, MOUTH_HOP_MS)
            pace = max(0.5, min(2.0, voiced / float(exp))) if voiced and exp else 1.0
            return {"from": start, "vis": vis, "nexp": max(1, int(round(expected_hops(" ".join(rest_words), MOUTH_HOP_MS)
                                                                         * pace))), "floor": float(VOICE_RMS)}
        except Exception as e:  # noqa: BLE001 - the letter clock as before
            print("mouth clock: no rest-of-line clock (%s: %s)" % (type(e).__name__, e), file=sys.stderr, flush=True)
            return None

    def _rest_class(self, rc: dict, i: int):
        """The rest-of-line clock's class name for hop i, or None to fall back (a hop not heard yet)."""
        if i >= len(self._rms_all):
            return None
        lv = self._rms_all
        if float(lv[i]) < rc["floor"]:
            return "rest-open"
        cum = rc.setdefault("cum", [0])           # voiced hops from rc["from"], counted once
        upto = rc.setdefault("upto", rc["from"])
        while upto <= i:
            cum.append(cum[-1] + (1 if float(lv[upto]) >= rc["floor"] else 0))
            upto += 1
        rc["upto"] = upto
        v = cum[i - rc["from"] + 1] - 1 if i >= rc["from"] else 0
        return rc["vis"][min(len(rc["vis"]) - 1, int(max(0, v) * len(rc["vis"]) / rc["nexp"]))]

    def set_piece_clock(self, pcm: bytes, text: str, words: list, partial: bool,
                        tempo: float = 1.0, note: str = "") -> bool:
        """The stamped sentences so far (Turbo pieces): `pcm` and `text` are the line's prefix, `words` its
        alignment in raw seconds from the line's first sample. Later sentences keep the letter clock while
        `partial`. Never raises."""
        try:
            lib = Path(__file__).resolve().parent.parent / "lib"
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from mouth_clock import spans_from_words, word_spans_for_timing, char_spans_for_timing
            tempo = float(tempo or 1.0)
            ws = words
            if abs(tempo - 1.0) >= 0.01:
                ws = [dict(w, a=w["a"] / tempo, b=w["b"] / tempo,
                           chars=[dict(c, a=c["a"] / tempo, b=c["b"] / tempo) for c in (w.get("chars") or [])] or None)
                      for w in ws]
            spans = spans_from_words(ws, text=text)
            if not spans:
                return False
            self._clock_pcm = bytes(pcm)
            self._clock_tempo = tempo
            self._clock_text = text
            self._clock_partial = bool(partial)
            self._spans = spans
            self._word_spans = word_spans_for_timing(ws, text=text)
            self._char_spans = char_spans_for_timing(ws, text=text) if char_spans_on() else None
            self._timed = None
            self._rest_clock = self._make_rest_clock(pcm, text, tempo) if partial else None
            self._restamp()
            global _CLOCK_HOW
            _CLOCK_HOW = "aligned by sentence (%s)" % note if note else "aligned by sentence"
            if not _HOUSE:
                # how far into the line the first and the latest stamp landed (round 11: Pocket's pieces)
                _t = round(time.time() - float(self.air_at), 2)
                _LINE.setdefault("first_stamp_after_s", _t)
                _LINE["aligned_after_s"] = _t
            return True
        except Exception as e:  # noqa: BLE001
            print("mouth clock: sentence stamp failed (%s: %s)" % (type(e).__name__, e), file=sys.stderr, flush=True)
            return False

    def _restamp(self) -> None:
        """Rewrite visemes already on the wire onto the real clock.

        mouth_ingest appends; viseme_at reads reversed, so a same-pts
        restamp wins without clearing the turn. Rebuild voiced-index from
        the full rms so a mid-line align does not double-count.
        """
        n = len(self._rms_all)
        if n < 1:
            return
        self._voiced = False
        self._seq_i = 0
        self._timed = None
        vis = self._viseme_batch(n, hop0=0, shift=True, rms=self._rms_all)
        if not vis:
            return
        if self._gaps:
            # one payload per stretch between pauses, each on its own clock (sheet_gaps_on)
            cuts = [0] + [i for i, _g in self._gaps if 0 < i < n] + [n]
            try:
                for a, b in zip(cuts, cuts[1:]):
                    if b <= a:
                        continue
                    seg = {"air_at": self.air_at, "air_until": None, "sr": self.sr, "hop_ms": MOUTH_HOP_MS,
                           "pts0": round(self.air_at + self._gap_at(a) + a * self.hop / float(self.sr)
                                         - sheet_lead_s(), 4),
                           "rms": list(self._rms_all[a:b]), "visemes": vis[a:b]}
                    for _piece in split_payload(seg):
                        self._q.put_nowait(_piece)
            except Exception:
                return
            return
        payload = {
            "air_at": self.air_at, "air_until": None,
            "sr": self.sr, "hop_ms": MOUTH_HOP_MS,
            "pts0": round(self.air_at - sheet_lead_s(), 4),
            "rms": list(self._rms_all),
            "visemes": vis,
        }
        try:
            for _piece in split_payload(payload):
                self._q.put_nowait(_piece)
        except Exception:
            return

    def _timed_hops(self) -> list[int] | None:
        """Full-utterance schedule pinned to voiced energy. None until PCM."""
        if self._timed is not None:
            return self._timed
        pcm = self._clock_pcm
        if not pcm:
            return None
        try:
            lib = Path(__file__).resolve().parent.parent / "lib"
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from mouth_clock import hops_scheduled
            from mouth_viseme import word_viseme_lists

            ctext = self._clock_text or _AIR_TEXT
            wvs = word_viseme_lists(ctext)
            if not wvs:
                return None
            # The voice bytes are pre-atempo; MouthAir hops are heard time.
            # hop_ms * tempo makes one schedule hop = 20 ms of playback.
            tempo = max(0.01, float(self._clock_tempo or 1.0))
            hop_ms = float(MOUTH_HOP_MS) * tempo
            import mouth_viseme
            if mouth_viseme.PHONES_ON and self._word_spans:
                # THE PHONE SHEET (round 40, HOUSE_MOUTH_PHONES=1): the whole-line espeak spelling, one shape per
                # phone inside the aligner's word spans, no holds (lib/mouth_clock.hops_phoned); else today's sheet
                from mouth_clock import hops_phoned
                phoned = hops_phoned(wvs, pcm, self.sr, hop_ms=hop_ms, word_spans=self._word_spans, text=ctext,
                                     span_hop_ms=float(MOUTH_HOP_MS))
                if phoned:
                    if not getattr(self, "_phones_said", False):
                        self._phones_said = True
                        print("mouth sheet: %s, phone sheet" % mouth_viseme.phones_status(), file=sys.stderr, flush=True)
                    self._timed = phoned
                    return self._timed
            self._timed = hops_scheduled(
                wvs, pcm, self.sr, hop_ms=hop_ms,
                word_spans=self._word_spans, char_spans=self._char_spans, text=ctext,
                span_hop_ms=float(MOUTH_HOP_MS))    # the spans are heard seconds; one hop of those
            return self._timed
        except Exception:
            return None

    def _viseme_batch(self, n: int, hop0: int | None = None,
                      shift: bool = True, rms: list | None = None
                      ) -> list[int] | None:
        """Class ids for this RMS batch. Fail open — never block paplay.

        The voice text is armed as `_AIR_TEXT` before the first PCM byte, so the
        13-class sequence exists before the envelope. The conductor indexes
        the strip by these ids (lib/mouth_viseme.CLASSES), not by loudness.

        Ids, not names: voiceonly-home-server mouth_ingest is chattr +i and
        only stores int(vis[i]). Names would be dropped.

        Once arm_clock has the whole voice PCM, mouth_timing.schedule pins
        the sheet to voiced energy (20 ms pre-open, min-hold, vowel weight).
        HOUSE_MOUTH_TIMING_LEAD_MS (default 120) copies the first class onto
        pad REST so the jaw beats the voice without skipping Okay's OH.
        Do not stack HOUSE_VISEME_LEAD_MS (100-200) on top. Streaming
        before the voice finishes still uses the quiet-gated letter clock, then
        restamps. Aligned word spans are re-anchored into the same voiced
        region when :8195 is warm.
        """
        if n <= 0:
            return None
        try:
            lib = Path(__file__).resolve().parent.parent / "lib"
            if str(lib) not in sys.path:
                sys.path.insert(0, str(lib))
            from mouth_playlist import viseme_lead_hops
            from mouth_viseme import (
                REST,
                REST_OPEN,
                VOICE_RMS,
                class_index,
                text_to_visemes,
                viseme_for_hop,
            )

            i0 = hop0 if hop0 is not None else max(0, (self.samples // self.hop) - n)
            timed = self._timed_hops()
            if timed:
                rest = class_index(REST)
                lead_h = 0
                if shift and MOUTH_TIMING_LEAD_MS > 0:
                    lead_h = max(0, int(round(MOUTH_TIMING_LEAD_MS / MOUTH_HOP_MS)))
                # Lead is a PRE-OPEN of the first class into the pad, not a
                # playhead skip. Skipping timed[i+lead] ate Okay's OH (6 hops
                # of OH + 6 hops of look-ahead = 0 OH on the heard vowel).
                # Wallpaper at ~22 fps then had nothing to sample. Brave's
                # mjpg still caught the early frames; Wall Background did not.
                first = next((j for j, c in enumerate(timed) if c != rest), None)
                letter = None
                chunk = []
                for k in range(n):
                    i = i0 + k
                    if (lead_h and first is not None
                            and (first - lead_h) <= i < first):
                        chunk.append(timed[first])
                    elif 0 <= i < len(timed):
                        chunk.append(timed[i])
                    elif self._clock_partial:
                        # a sentence not stamped yet (Turbo pieces): the letter clock until its stamp lands
                        rc = getattr(self, "_rest_clock", None)
                        if rc is not None and i >= rc["from"]:
                            got = self._rest_class(rc, i)
                            if got is not None:
                                chunk.append(class_index(got))
                                continue
                        if letter is None:
                            letter = (text_to_visemes(_AIR_TEXT), self._letter_nexp(),
                                      viseme_lead_hops(MOUTH_HOP_MS) if shift else 0)
                        chunk.append(class_index(viseme_for_hop(letter[0], i + letter[2], letter[1])))
                    else:
                        chunk.append(rest)
                return chunk
            spans = self._spans          # one load; may flip under us, harmlessly
            if spans:
                # Real boundaries. Hop i is at i * 20 ms from the first sample,
                # which is the same origin rail-align measured against.
                # Spans already REST before word 1 — the voice's pad does not walk.
                from mouth_clock import hops_from_spans
                return hops_from_spans(
                    spans, n, MOUTH_HOP_MS / 1000.0, t0=i0 * MOUTH_HOP_MS / 1000.0,
                    lead_s=(MOUTH_ALIGN_LEAD_MS / 1000.0) if shift else 0.0)
            vs = text_to_visemes(_AIR_TEXT)
            nexp = self._letter_nexp()
            lead = viseme_lead_hops(MOUTH_HOP_MS) if shift else 0
            if rms is None:
                return [
                    class_index(viseme_for_hop(vs, i0 + i + lead, nexp))
                    for i in range(n)
                ]
            # New take, the voice's pad, between-takes: quiet hops stay closed rest
            # and do not consume the viseme sheet. Measured 2026-09-07: 1.28 s
            # of rms≈0 still walked AH/KG/EE — every line started early.
            # Streaming only — the full clip restamps through schedule().
            out: list[int] = []
            for x in rms[:n]:
                lvl = float(x)
                if not self._voiced:
                    if lvl < VOICE_RMS:
                        out.append(class_index(REST))
                        continue
                    self._voiced = True
                    self._seq_i = 0
                if lvl < VOICE_RMS:
                    out.append(class_index(REST_OPEN))
                    continue
                out.append(class_index(
                    viseme_for_hop(vs, self._seq_i + lead, nexp)))
                self._seq_i += 1
            return out
        except Exception:
            return None

    def close(self, air_until: float) -> None:
        self._flush(air_until=air_until)
        smile_tail(self, air_until)            # a line that carried [smile]: the smile's rest rows and its span (lib/sheet_tags)
        self._stop.set()
        # Short join. Measured 2026-08-27 against a black-hole :8099 (accepts,
        # never answers): a 1.0s join added 0.85s to every turn. That is after
        # paplay has drained so it cannot chop her voice — the audio came back
        # byte-identical — but it holds the speech lock and delays the ear
        # reopening. Losing the final envelope batch costs nothing: air_until
        # also reaches the glass through the gate.
        self._t.join(timeout=30.0 if RENDER_ONLY else 0.25)   # render only: the sheet IS the product

    def _drain(self) -> None:
        """Sidecar. A stuck :8099 must never reach the paplay write path."""
        while True:
            try:
                item = self._q.get(timeout=0.2)
            except queue.Empty:
                if self._stop.is_set():
                    return
                continue
            # Correct the GATE too, once, off the audio path. Otherwise the
            # gate keeps advertising the pre-correction guess for the whole
            # turn — the wall ignores it, but a stale published field is a
            # trap for whoever reads it next.
            #
            # Never the last word (t_5db8051f): the gate is plain overwrites,
            # and this write races the line's own close (speaking=false,
            # air_until set) — a gate write slower than the 0.25 s join in
            # close() lands AFTER the close and leaves the gate
            # speaking=true (deaf_until refreshed, and nothing else re-closes
            # it until the next turn), which reads as on the air forever. So:
            # if close has landed by the time this write finishes — either
            # already set (Window A) or during the write (Window B) — the
            # write itself is stale, so re-close with the barge-in convention
            # (speaking=false, air_until=now) and the stale true is never the
            # gate's last word. The open write still happens either way: the
            # suite's gate-isolation test pins that the sidecar opens the
            # gate, and the line's own close follows immediately in practice.
            if not self._gate_fixed:
                self._gate_fixed = True
                try:
                    _mouth_air(True, air_at=self.air_at, air_firm=True)
                except Exception:
                    pass
                finally:
                    if self._stop.is_set():
                        try:
                            # Re-close THIS turn's gate only: a newer turn may
                            # already have opened one (a different air_at) —
                            # its gate is not ours to close. Residual: an open
                            # landing BETWEEN this read and the re-close is
                            # clobbered — bounded and self-healing (that turn
                            # re-opens and re-closes; our last word is always
                            # False, so the gate cannot stick open).
                            # Unreadable or windowless gate: still close — a
                            # stale speaking=true is the bigger trap.
                            _mine = True
                            try:
                                lib = Path(__file__).resolve().parent.parent / "lib"
                                if str(lib) not in sys.path:
                                    sys.path.insert(0, str(lib))
                                from audio_sink import TTS_GATE as _g
                                _d = json.loads(_g.read_text(encoding="utf-8"))
                                _aat = _d.get("air_at")
                                if _aat is not None and float(_aat) != self.air_at:
                                    _mine = False
                            except Exception:
                                pass
                            if _mine:
                                _mouth_air(False, air_until=time.time(), air_firm=True)
                        except Exception:
                            pass
            # pace: a piece of the future waits until it is near (the wall keeps
            # 600 rows; a whole line at once lost its head or its tail)
            try:
                p0 = float(item.get("pts0"))
                while not RENDER_ONLY and p0 - time.time() > POST_AHEAD_S and not self._stop.is_set():
                    time.sleep(0.1)
            except (TypeError, ValueError):
                pass
            try:
                req = urllib.request.Request(
                    MOUTH_URL, data=json.dumps(item).encode(),
                    headers={"Content-Type": "application/json"}, method="POST",
                )
                urllib.request.urlopen(req, timeout=0.5).close()
                _LINE["posts_ok"] = int(_LINE.get("posts_ok") or 0) + 1
            except Exception as e:  # noqa: BLE001
                _LINE["posts_failed"] = int(_LINE.get("posts_failed") or 0) + 1
                if _LINE.get("post_error") is None:
                    _LINE["post_error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
                # Loud, like the slice path. A silent 413 or timeout here is
                # how the neural mouth loses its audio and looks like a model
                # problem — the sidecar may never block paplay, but it must
                # never fail invisibly either. Once per turn is enough.
                if not self._post_warned:
                    self._post_warned = True
                    print("mouth POST failed: %s: %s" % (type(e).__name__, e),
                          file=sys.stderr, flush=True)


# HER SOUND REACHES THE DRAWN HEAD AS IT IS MADE (2026-11-24, checkpoint flashhead-wall-mode-20261124). FlashHead draws 1.12 s of
# sound at a time and takes about 1.1 s to draw it, so the sound for a moment must reach it about 2.3 s before that moment is
# heard. The sheet's sound rows leave only as the player takes the bytes (about one player buffer ahead of the ear), while her
# voice service makes a whole line in 1.4-3.1 s. So, ONLY while the drawn head is on and answering (the condition of the extra
# lead: flashhead_lead_ms() > 0): the voice's response is read on its own thread (_ReadAhead: the same bytes, in the same
# order, to the same player loop), each piece is copied at once to the player's mouth feed (_AheadPcm) stamped with the wall
# time it WILL be heard (air_at + its offset, minus the sheet lead, the stamp MouthAir gives the same bytes), and MouthAir
# stops carrying sound rows (its sheet rows, the classes for the tiles, are posted exactly as before). Not on a tempo stage
# or a stamp hold (those move the bytes' times). Kill: HOUSE_SPEAK_FLASHHEAD_EARLY=0 (the sheet carries the sound, as before).
def flashhead_early_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    if str(env.get("HOUSE_SPEAK_FLASHHEAD_EARLY", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    return flashhead_lead_ms() > 0 or bool(_FLASHHEAD.get("prepared")) or bool(_FLASHHEAD.get("ready"))


# PREPARE AND HOLD (2026-11-24; the owner: "She can start thinking once my fragment is sent and so it can be rendered ...
# The tax disappears into normal processing time and polite wait for end of speech signal"). `--prepare-hold`: the ear's
# bridge starts her first line's house-speak while his turn may still go on (its first clause exists); this process fetches
# her voice, and - only while the drawn head is on and answering - hands its sound to the drawing service as an UNSCHEDULED
# line (no wall times: drawn at once, up to the service's prepare_ahead_s), and plays NOTHING until the bridge releases it
# (a line "go" on this process's stdin, once his turn is final: a pipe holds it, so a release sent while this process is
# still starting is never lost). On release the line is scheduled (its first sound's wall time) and played as today; when
# its first chunk is already drawn, the drawn head's extra lead is not added. A cancel is the bridge's SIGTERM (or its end
# of the pipe closing first): the prepared line is dropped at the service and this process leaves nothing: no line log
# row, no gate write, no mouth post, nothing played. Not released within --prepare-hold-max-s: it ends the same way.
_HOLD: dict = {"on": False, "released": threading.Event(), "deferred": [], "prep": None, "max_s": 30.0}


def _hold_waiting() -> bool:
    return bool(_HOLD["on"]) and not _HOLD["released"].is_set()


def _release_reader(stream=None) -> None:
    """Reads the bridge's word on stdin (a thread): "go" releases the line; the pipe closing first cancels it."""
    stream = sys.stdin if stream is None else stream
    try:
        line = stream.readline()
    except (OSError, ValueError):
        line = ""
    if str(line).strip().lower() == "go":
        _HOLD["released"].set()
        return
    if _hold_waiting():
        prep = _HOLD.get("prep")
        if prep is not None:
            prep.cancel()
        os._exit(143)


def _start_hold(argv: list) -> None:
    _HOLD["on"] = "--prepare-hold" in argv
    if _HOLD["on"]:
        threading.Thread(target=_release_reader, daemon=True, name="release-reader").start()


LIFT_HOLD_POLL_S = 0.04
_LIFT_HOLD: dict = {"done": False}


def _later_piece() -> bool:
    pc = str(os.environ.get("HOUSE_SPEAK_PIECE") or "")
    return bool(pc) and not pc.startswith("1/")


def _lift_hold_wanted(not_before=None, later_ok: bool = False) -> bool:
    """(build 29 part I-3) the Lift row's Smooth: only the first piece of a line, never a lean-in / sit-up line (--not-before: the wake's own
    answer), never a voice over her working film, never a bench, and the kit operator's HOUSE_SPEAK_LIFT_HOLD=0 puts her voice at once."""
    nb = _NOT_BEFORE if not_before is None else not_before
    if _LIFT_HOLD["done"] or RENDER_ONLY or VOICE_OVER or (nb or 0.0) > 0:
        return False
    if os.environ.get("HOUSE_SPEAK_LIFT_HOLD", "1").strip().lower() in ("0", "off", "false", "no"):
        return False
    if os.environ.get("HOUSE_CONDUCTOR_ROLE", "") == "bench" or os.environ.get("HOUSE_SPEECH_HOLD_CHILD"):
        return False
    pc = str(os.environ.get("HOUSE_SPEAK_PIECE") or "")
    return not pc or pc.startswith("1/") or later_ok


def _lift_get(lead=None):
    """GET /v1/lift-hold[?lead=<seconds until her first sound>][&line=<this piece's name>&later=1]: the player answers for where her head will be THEN.
    (b29, 12-14) `line` names the piece and `fed` the film its drawing was started from (the player's loop clock key at the line's start): a piece drawn for the other side of a hug-knees move is the one the move waits for; `later` = a piece after the first
    of a reading (it asks only for that move)."""
    q = [] if lead is None else ["lead=%.3f" % max(0.0, float(lead))]
    try:
        _nm = str((_FH_NAME.get("name") if isinstance(_FH_NAME, dict) else "") or "")
    except Exception:  # noqa: BLE001
        _nm = ""
    if _nm:
        q.append("line=" + urllib.parse.quote(_nm, safe=""))
    _fk = str(_LINE.get("loop_key") or "")
    if _fk:
        q.append("fed=" + urllib.parse.quote(_fk, safe=""))
    if _later_piece():
        q.append("later=1")
    url = _player_url("/v1/lift-hold") + ("?" + "&".join(q) if q else "")
    with urllib.request.urlopen(url, timeout=0.3) as r:
        return json.loads(r.read())


def lift_arm(not_before=None, get=None) -> bool:
    """(build 29 part I-3) THE FIRST ASK, at the line's start (before the loop clock and the sheet lead are read from the player): her head is
    taken up now if the clip would bow before her sound (a rise from a bow, or the listen loop from a head still up), so the drawing's
    aim is read from the film as it will be. It never waits; the wait is lift_hold's. Never raises."""
    try:
        if not _lift_hold_wanted(not_before):
            return False
        import work_return_beat as _wrb
        if not _wrb.hold_on():
            return False
        est = READY_GUESS_S + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0
        d = (get or _lift_get)(est)
        why = str((d or {}).get("why") or ("hold" if (d or {}).get("hold") else "no hold")) if isinstance(d, dict) else "no answer"
        _LINE["lift_arm"] = why
        print("lift arm: asked at the line's start (%.2f s to her sound): %s" % (est, why), file=sys.stderr, flush=True)
        return True
    except Exception:  # noqa: BLE001
        return False


def lift_hold(get=None, sleep=time.sleep, now=time.time, lead_s=None) -> float:
    """(build 29 part I-3, the Lift row's Smooth) THE LAST GATE: her first sound waits only for what the rise still needs beyond the planned air
    time. `lead_s` = seconds from now to that planned air time on this road (None = not known: today's rule, hold until the head is up). Asked
    of the player's GET /v1/lift-hold?lead=..., which answers hold=True only on the heads-down clip when the head will still be below the
    up bar at the air time; polled every 0.04 s with the lead shrinking, until hold=False or the rise's own cap (lib/work_return_beat.rise_max_s,
    2.0 s: the most the lift adds), then it plays whatever the head's state. Any failure = no wait. Returns the seconds waited."""
    if not _lift_hold_wanted(later_ok=_later_piece()):
        return 0.0
    if not _later_piece():
        _LIFT_HOLD["done"] = True
    try:
        import work_return_beat as _wrb
        if not _wrb.hold_on():
            return 0.0
        cap = _wrb.rise_max_s()
    except Exception:  # noqa: BLE001
        return 0.0
    get = get or _lift_get
    t0 = now()

    _later = _later_piece()

    def _ask():
        r = get(None if lead_s is None else max(0.0, float(lead_s) - (now() - t0)))
        if _later and not (isinstance(r, dict) and r.get("move")):
            return {"hold": False, "why": "a later piece: only a pending knees move holds it"}      # (b29, 12-14) never the head-rise rule on a later piece
        return r
    try:
        d = _ask()
        try:                                  # (b29, 12-14) the knees film's own cap (its remaining time), for that answer only; the 2.0 s cap is unchanged otherwise
            cap = max(cap, float((d or {}).get("cap_s") or 0.0)) if isinstance(d, dict) and d.get("hold") else cap
        except (TypeError, ValueError):
            pass
        _LINE["lift_hold_asked"] = str((d or {}).get("why") or ("hold" if (d or {}).get("hold") else "no hold")) if isinstance(d, dict) else "no answer"
        if lead_s is not None:
            _LINE["lift_hold_lead_s"] = round(float(lead_s), 3)
        if not (isinstance(d, dict) and d.get("hold")):
            print("lift hold: asked, no wait (%s; %s s to her sound)" % (_LINE["lift_hold_asked"], "?" if lead_s is None else "%.2f" % float(lead_s)),
                  file=sys.stderr, flush=True)
            return 0.0
        while now() - t0 < cap:
            sleep(LIFT_HOLD_POLL_S)
            d = _ask()
            if not (isinstance(d, dict) and d.get("hold")):
                break
    except Exception:  # noqa: BLE001 - never in her voice's way
        pass
    waited = max(0.0, now() - t0)
    _LINE["lift_hold_s"] = round(waited, 3)
    print("lift hold: her first word waited %.2f s for her head" % waited, file=sys.stderr, flush=True)
    return waited


def _wait_release() -> None:
    """Every way her voice can be played calls this first; it returns at once unless this line is held. (The lift's hold is NOT here:
    it is decided at the last gate before the first sound, after the wait for the first drawn pictures: see lift_hold's callers.)"""
    if not _HOLD.get("on"):
        return
    if not _HOLD["released"].wait(float(_HOLD.get("max_s") or 30.0)):
        prep = _HOLD.get("prep")
        if prep is not None:
            prep.cancel()
        os._exit(4)                                  # never released: unheard, unlogged
    if _HOLD.get("deferred"):                        # the line log's own rows, now that the line is really hers
        pending, _HOLD["deferred"] = _HOLD["deferred"], []
        for event, kw in pending:
            _line_log(event, **kw)


# BARE-METAL MIC IN USE BROADCAST HOLD (build 30, 12-19; lib/mic_in_use.py).
# HOUSE_SPEAK_MIC_HOLD = 0 | report (default) | 1. Checked right before any audio hits paplay or schedules FlashHead
# (including during _pad_while_drawn's 2-19 s pre-air wait). With --yield-on-mic in mode "1", unwinds cleanly unheard
# and exits mic_in_use.YIELD_RC (75) so the bridge swallows the sentence and resumes with "Got it. I was going to say...".
_MIC_YIELD = {"on": False}
_MIC_REPORTED: set = set()


class _MicYieldAbort(Exception):
    """Internal: mic went in_use before broadcast; unwind prep/player/speech_lock and exit YIELD_RC."""

    def __init__(self, why: str, where: str, state: dict):
        super().__init__(why)
        self.why = why
        self.where = where
        self.state = state


def _mic_in_use_mod():
    try:
        import mic_in_use as M
        return M
    except ImportError:
        lib = str(Path(__file__).resolve().parent.parent / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        try:
            import mic_in_use as M
            return M
        except Exception:  # noqa: BLE001
            return None


def _mic_broadcast_check(where: str, *, pad_write=None, sr: int = 24000, t_pad: float | None = None,
                         written: list | None = None, clock=time.time, sleep=time.sleep) -> str:
    """Check the bare-metal mic-in-use flag before broadcasting audio.
    Returns 'off' | 'clear' | 'report' | 'held', or raises _MicYieldAbort when acting with --yield-on-mic."""
    M = _mic_in_use_mod()
    if M is None:
        return "off"
    mode = M.speak_mode()
    if mode == "0":
        return "off"
    now = clock()
    busy, why, st = M.is_busy(now=now)
    if not busy:
        return "clear"
    pre_s = round(now - float(_LINE.get("t_process") or now), 2)
    va = float(st.get("voice_at") or 0.0)
    info = {
        "where": where,
        "why": why,
        "pre_air_s": pre_s,
        "voice_age_s": round(now - va, 2) if va else None,
        "in_utterance": bool(st.get("in_utterance")),
        "decoding": bool(st.get("decoding")),
        "speech_frames": int(st.get("speech_frames") or 0),
        "db": st.get("db"),
        "echo_db": st.get("echo_db"),
        "basis": st.get("basis"),
        "chars": len(_AIR_TEXT or ""),
    }
    if mode == "report":
        if where not in _MIC_REPORTED:
            _MIC_REPORTED.add(where)
            _LINE.setdefault("mic_broadcast_hold", []).append(dict(info, act="would_hold", mode="report"))
            _line_log("mic_broadcast_hold", act="would_hold", mode="report", **info)
            print("mic hold (report): would hold broadcast at %s (%s, pre_air=%.2fs)" % (where, why, pre_s),
                  file=sys.stderr, flush=True)
        return "report"
    if _MIC_YIELD["on"]:
        _LINE.setdefault("mic_broadcast_hold", []).append(dict(info, act="yielded", mode="1"))
        _line_log("mic_broadcast_hold", act="yielded", mode="1", **info)
        print("mic hold: yielded broadcast at %s (%s, pre_air=%.2fs)" % (where, why, pre_s),
              file=sys.stderr, flush=True)
        raise _MicYieldAbort(why, where, st)
    t0 = clock()
    cap = M.hold_max_s()
    block = (b"\x00" * (2 * int(sr * PAD_BLOCK_S))) if pad_write is not None else None
    outcome = "cap"
    while clock() - t0 < cap:
        if pad_write is not None and t_pad is not None and written is not None:
            if t_pad + written[0] - clock() < PAD_AHEAD_S:
                pad_write(block)
                written[0] += PAD_BLOCK_S
        sleep(0.05)
        b2, _, _ = M.is_busy(now=clock())
        if not b2:
            outcome = "clear"
            break
    waited = round(clock() - t0, 2)
    _LINE.setdefault("mic_broadcast_hold", []).append(dict(info, act="held", mode="1", waited_s=waited, outcome=outcome))
    _line_log("mic_broadcast_hold", act="held", mode="1", waited_s=waited, outcome=outcome, **info)
    print("mic hold: held broadcast at %s for %.2fs (%s -> %s)" % (where, waited, why, outcome),
          file=sys.stderr, flush=True)
    return "held"


def _mic_cancel_prep(prep, join=None) -> None:
    """Cancel an unscheduled FlashHead drawing / join cleanly before yielding on mic_in_use."""
    if join is not None and not getattr(join, "played", False):
        try:
            join.abandon()
        except Exception:  # noqa: BLE001
            pass
    if prep is not None and not getattr(prep, "scheduled", False):
        try:
            prep.cancel()
        except Exception:  # noqa: BLE001
            pass
        try:
            _announce(getattr(prep, "line", ""), "cancelled")
        except Exception:  # noqa: BLE001
            pass


def _argv_unheld(argv: list) -> list:
    """The arguments a child of this line gets: never the hold (it is released already)."""
    return [a for a in argv if a != "--prepare-hold"]


RETIME_MIN_S = 0.02            # (ANNOUNCED) an arm step smaller than this is not worth a re-schedule
ANNOUNCED_MIN_PAD_S = 0.35     # (ANNOUNCED) her silence before the first sound, at least, once the pictures are in hand


def _retimer(prep):
    """(ANNOUNCED) The arm step's call: /line/schedule and the player's announce again with the corrected t0. Never raises."""
    def _go(was: float, now_at: float) -> None:
        try:
            t0 = float(now_at) - sheet_lead_s()
            prep.schedule(t0)
            _announce(prep.line, "scheduled", t0)
            _LINE["retimed_s"] = round(float(now_at) - float(was), 3)
            print("drawn head: her air time moved %.3f s later at her first bytes; the drawing is told" % (now_at - was),
                  file=sys.stderr, flush=True)
        except Exception:  # noqa: BLE001
            pass
    return _go


class _Prepared:
    """Her held line's sound for the drawing service, as an UNSCHEDULED line: rows stamped from the line's own start (0.0).
    `schedule(t0)` puts it on the air; `cancel()` drops it. Posts run on their own thread; nothing here raises."""

    ROW_BYTES = 48000

    def __init__(self, sr: int, url: str, post=None, get=None, extra: dict | None = None):
        self.sr = int(sr or 24000)
        self.url = url.rstrip("/")
        self.extra = dict(extra or {})       # (B3) sent with the line's first rows: the loop clock and the expected first sound
        self.line = "prep-%d-%d" % (os.getpid(), int(time.time() * 1000))
        if announced_on() and _FH_NAME.get("name"):
            self.line = str(_FH_NAME["name"])            # (ANNOUNCED) the bridge's name for this piece, for life
        self.n = 0
        self.refused = ""
        self.scheduled = False
        self._rows: list = []          # every row so far (a refused line is offered again once, under a new name)
        self._tail = b""
        self._post = post or self._http_post
        self._get = get or self._http_get
        self._q: "queue.Queue" = queue.Queue()
        threading.Thread(target=self._drain, daemon=True, name="flashhead-prepare").start()

    def add(self, b: bytes) -> None:
        try:
            b = self._tail + bytes(b)
            k = len(b) // 2 * 2
            b, self._tail = b[:k], b[k:]
            for i in range(0, len(b), self.ROW_BYTES):
                piece = b[i:i + self.ROW_BYTES]
                row = [round(self.n / 2.0 / self.sr, 4), base64.b64encode(piece).decode("ascii")]
                self._rows.append(row)
                self._q.put_nowait(row)
                self.n += len(piece)
        except Exception:  # noqa: BLE001
            pass

    def _drain(self) -> None:
        while True:
            row = self._q.get()
            if callable(row):
                try:
                    row()
                except Exception:  # noqa: BLE001
                    pass
                continue
            if self.refused:
                continue
            rows, after = [row], None
            if announced_on():
                # (ANNOUNCED: this road is the line's ONLY road) the rows waiting go in one post, up to BATCH_ROWS
                while len(rows) < self.BATCH_ROWS:
                    try:
                        nxt = self._q.get_nowait()
                    except queue.Empty:
                        break
                    if callable(nxt):
                        after = nxt                  # run once these rows are posted (a /line/end comes after them)
                        break
                    rows.append(nxt)
            try:
                body = {"line": self.line, "t0": None, "unscheduled": True, "sr": self.sr, "rows": rows}
                if self.extra and not getattr(self, "_extra_sent", None) == self.line:
                    body.update(self.extra)
                    self._extra_sent = self.line
                self._post_retrying("/line/feed", body)
                if announced_on():
                    _LINE["prep_rows_acked"] = int(_LINE.get("prep_rows_acked") or 0) + len(rows)
            except Exception as e:  # noqa: BLE001 - a busy or absent service: the line is simply not prepared
                why = getattr(e, "_why_read", None) or ""
                try:
                    if not hasattr(e, "_why_read"):
                        why = (json.loads(e.read() or b"{}") or {}).get("why") or "" if hasattr(e, "read") else ""
                except Exception:  # noqa: BLE001
                    pass
                self.refused = why or "%s: %s" % (type(e).__name__, str(e)[:120])
                _LINE.setdefault("prep_refused", []).append(self.refused[:120])
                if announced_on() and self.refused.startswith("busy: one piece is already held") \
                        and not getattr(self, "_held_wait", False):
                    # (ANNOUNCED, e4's QUEUED_AHEAD) a third piece: offered again under the SAME name once the held
                    # one is promoted (polled), not only at this piece's own release
                    self._held_wait = True
                    threading.Thread(target=self._offer_when_free, daemon=True, name="flashhead-offer").start()
            if after is not None:
                try:
                    after()
                except Exception:  # noqa: BLE001
                    pass

    BATCH_ROWS = 20                    # (ANNOUNCED) about 2 s of her sound in one post
    RETRIES = 3

    @staticmethod
    def _refusal_why(e) -> str:
        """The service's own reason when it ANSWERED and refused (a 400 with a why); "" for a timeout or a lost link."""
        try:
            return (json.loads(e.read() or b"{}") or {}).get("why") or "" if hasattr(e, "read") else ""
        except Exception:  # noqa: BLE001
            return ""

    def _post_retrying(self, path: str, body: dict, sleep=time.sleep):
        """Today: one try. ANNOUNCED (the only road): a post that timed out or lost its link is sent again, up to RETRIES
        more times (0.2 s apart), before the line is given up; a refusal (the service answered) is never retried here."""
        if not announced_on():
            return self._post(path, body)
        for i in range(self.RETRIES + 1):
            try:
                return self._post(path, body)
            except Exception as e:  # noqa: BLE001
                why = self._refusal_why(e)
                try:
                    e._why_read = why                     # the body is read once: the caller takes the reason from here
                except Exception:  # noqa: BLE001
                    pass
                if why or i >= self.RETRIES:
                    raise
                _LINE["prep_post_retries"] = int(_LINE.get("prep_post_retries") or 0) + 1
                sleep(0.2)
    def _offer_when_free(self, every_s: float = 1.0, max_s: float = 120.0, sleep=time.sleep) -> None:
        """(ANNOUNCED) Refused because one piece is already held: every `every_s`, offer the whole line again under its
        own name, until it is taken, released, or `max_s` passes. Never raises."""
        t_end = time.time() + max_s
        while time.time() < t_end:
            sleep(every_s)
            if self.refused == "released" or getattr(self, "scheduled", False):
                return
            if not str(self.refused or "").startswith("busy: one piece is already held"):
                return                                   # taken (refused cleared) or refused for another reason
            self.refused = ""
            self._extra_sent = None
            for row in list(self._rows):
                self._q.put_nowait(row)
            _LINE["prep_offered_again"] = int(_LINE.get("prep_offered_again") or 0) + 1
            done = threading.Event()
            self._q.put_nowait(done.set)                 # after the rows: the service has answered them all
            done.wait(5.0)
            if not self.refused:
                return

    def retry(self) -> bool:
        """(a2) Refused (the service was drawing her clause before this one): offered once more, now, under a new name,
        with every row so far (the next rows follow it). False when it was not refused or was released."""
        if not self.refused or self.refused == "released" or getattr(self, "_retried", False):
            return False
        self._retried = True
        if not announced_on():
            self.line = self.line + "-r"                 # (ANNOUNCED keeps the same name: one name per piece for life)
        self._extra_sent = None                          # (12-15) the offer again carries the loop clock / first-sound guess / est again: without it the service drew a pose piece for the DESK square ('pose cross', his 07:45)
        self.refused = ""
        for row in list(self._rows):
            self._q.put_nowait(row)
        return True

    def shown_s(self) -> float:
        """(a2) Seconds of SHOWN video drawn (past the quiet lead); an older service says only drawn_s."""
        try:
            d = self._get("/line/state?line=" + self.line) or {}
            self.declined = str(d.get("declined") or "")
            self.full_chunks = int(max(0.0, float(d.get("sound_s") or 0.0) - float(d.get("lead_chunks") or 0) * 1.12) // 1.12)
            # (e4 11-29) the service's first piece hold (HOUSE_FLASHHEAD_FIRST_PIECE_HOLD): its cap, added to the ready cap
            self.hold_s = max(getattr(self, "hold_s", 0.0), float(d.get("hold_s") or 0.0))
            if d.get("hold_wait_s") is not None:
                # (R1, the sized start) the service's expected wait for this held piece: the stall hook reads it
                self.hold_wait_s = float(d.get("hold_wait_s") or 0.0)
                self.hold_n = int(d.get("hold_n") or 0)
                self.hold_per_s = float(d.get("hold_per_s") or 0.0)     # the drawing's chunk time now (a redraw's arithmetic)
            # (round 4) the service's early forecast of the pictures, counting the chunk on the card (None: an older one)
            self.hold_due_s = float(d["hold_due_s"]) if d.get("hold_due_s") is not None else None
            self.hold_over_cap_s = float(d.get("hold_over_cap_s") or 0.0)   # (b30 SENTENCE START CLIP) the service says the hold is past its cap with no chunk yet
            if d.get("start_frame") is not None:
                self.start_frame = int(d.get("start_frame"))            # (the land op) the loop frame its drawing starts on
                self.start_loop = str(d.get("start_loop") or "")
            if isinstance(d.get("valve"), dict):
                self.valve_state = d["valve"]                           # (RELIEF VALVE) the service's runway figures
            self.drawn_total = float(d.get("drawn_s") or 0.0)           # (12-14 first piece) every chunk drawn for this piece, lead included
            try:                                                         # (b26 V4) the pictures really drawn, past the quiet lead
                self.drawn_bank = max(0.0, float(d.get("drawn_s") or 0.0) - float(d.get("lead_chunks") or 0) * 1.12)
            except (TypeError, ValueError):
                self.drawn_bank = 0.0
            self.in_hand = bool(d.get("in_hand", True))                 # (b26 true open) promoted: its pictures are counted
            return float(d.get("shown_drawn_s", d.get("drawn_s")) or 0.0) if d.get("in_hand", True) else 0.0
        except Exception:  # noqa: BLE001
            return 0.0

    def end(self) -> None:
        """(a2) Her voice has made the whole line: the service learns its length (in order, after the rows)."""
        sound_s = round(self.n / 2.0 / self.sr, 4)
        self.sound_s = sound_s
        self._q.put_nowait(lambda: self._post("/line/end", {"line": self.line, "sound_s": sound_s}))
        if announced_on() and getattr(self, "announced_ok", False) and getattr(self, "t0", None) is not None:
            # (ANNOUNCED) the second announce: the line's end, now that the voice has made it all
            self._q.put_nowait(lambda: _announce(self.line, "scheduled", self.t0, end=self.t0 + sound_s))

    def stop(self) -> None:
        """Released: the player's own feed carries her sound from here (with wall times); nothing more goes as unscheduled."""
        self.refused = self.refused or "released"

    def drawn_s(self) -> float:
        try:
            return float((self._get("/line/state?line=" + self.line) or {}).get("drawn_s") or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    def schedule(self, t0: float) -> bool:
        try:
            self._post("/line/schedule", {"line": self.line, "t0": round(float(t0), 4)})
            self.scheduled = True
            self.t0 = float(t0)
            return True
        except Exception:  # noqa: BLE001
            return False

    def cancel(self) -> None:
        try:
            self._post("/line/cancel", {"line": self.line})
        except Exception:  # noqa: BLE001
            pass

    def recue(self, body: dict) -> dict:
        """(S4) POST /line/recue (pin / unpin / a new loop start for this piece); {} when the service cannot be asked."""
        try:
            return self._post("/line/recue", dict(body, line=self.line)) or {}
        except Exception:  # noqa: BLE001 - an older service (404) or no answer: the start stays as it is
            return {}

    def _http_post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=0.3) as r:
            return json.loads(r.read() or b"{}")

    def _http_get(self, path: str) -> dict:
        with urllib.request.urlopen(self.url + path, timeout=0.3) as r:
            return json.loads(r.read() or b"{}")


READY_GUESS_S = 0.9            # (B3) a line that is not held: about one chunk's drawing before her sound starts


def loop_start_fields(now: float | None = None) -> dict:
    """(B1-B3) For the drawing service, the bench's loop clock (the player's flashhead block, read once at this line's start)
    and when her first sound is expected: a held line from the bridge's expected release (--expect-release-at), else now +
    about one chunk's drawing; + the silence pad and the sink. {} when the player names no loop clock (today)."""
    fh = ((_WALL.get("d") or {}).get("flashhead") or {}) if isinstance(_WALL.get("d"), dict) else {}
    clock = fh.get("loop") if isinstance(fh, dict) else None
    if not isinstance(clock, dict):
        return {}
    # (4d / 4e, opus 11-27: his Wall's two-chunk line started +2.0 s = +48 loop frames after the aim) the shown chunks her
    # sound will wait for are told to the service, so its start guess counts the same wait; her brain is asked once per line
    # and _wait_drawn uses the same answer
    _LINE["loop_key"] = str(clock.get("key") or "")      # (b29, 12-14) the film this line was drawn for: the lift-hold ask names it (a pending hug-knees move)
    n_busy = brain_busy()
    _LINE["busy_at_start"] = n_busy
    ready_n = busy_chunks() if n_busy else 1
    ready_n = max(ready_n, pose_long_chunks(loop_key=str(clock.get("key") or "")))     # (12-15) a long piece in the pose: a floor bank
    now = time.time() if now is None else float(now)
    rel = _HOLD.get("expect_release_at") if _HOLD.get("on") else None
    start = (float(rel) if rel else now + READY_GUESS_S) + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0
    _LINE["loop_expected_t0"] = round(start - sheet_lead_s(), 3)
    _LINE["loop_parts"] = {"now": round(now, 3), "release_at": rel, "lead_ms": LEAD_SILENCE_MS, "latency_ms": MOUTH_LATENCY_MS,
                           "sheet_lead_s": round(sheet_lead_s(), 3)}       # (B) what the estimate was made of
    pad = LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0 - sheet_lead_s()
    if pad_overlap_on():
        # (e) the pad plays during the draw: once the pictures are in hand her voice follows within PAD_AHEAD_S, not a whole
        # pad later (B3a, 11-25: the start was predicted 0.3 s = 7 loop frames late on every line with (e) on)
        pad = PAD_AHEAD_S + MOUTH_LATENCY_MS / 1000.0 - sheet_lead_s()
    return {"loop_clock": dict(clock), "expected_t0": round(start - sheet_lead_s(), 4), "start_pad_s": round(pad, 4),
            "ready_chunks": ready_n}


EST_CHARS_PER_S = 16.5         # (R1) her pieces' characters a second (four pieces of pre-check B), for the sized start


def sized_hold_on() -> bool:
    """(builder S for foreman ff, 2026-11-29, R1) HOUSE_FLASHHEAD_SIZED_HOLD=1 in house-speak's env too: the first feed of a
    prepared piece carries est_s (characters / 16.5), the length the service sizes its start by. Off = today's body."""
    return os.environ.get("HOUSE_FLASHHEAD_SIZED_HOLD", "0").strip().lower() in ("1", "true", "yes", "on")


_PIECE_TEXT = {"text": ""}     # (R1) this piece's text, set by voice_stream_play before its prepare


def _prepared_for(sr: int, text: str | None = None):
    """A _Prepared for this held line, or None: only while the drawn head is on and answering (the extra lead's
    condition) and early posting is not switched off."""
    if not ((_HOLD["on"] and flashhead_lead_ms() > 0) or _FLASHHEAD.get("ready")):
        return None
    if str(os.environ.get("HOUSE_SPEAK_FLASHHEAD_EARLY", "1")).strip().lower() in ("0", "false", "no", "off"):
        return None
    wall = _WALL.get("d") or {}
    # the drawing service's address as the player knows it (its env, or the Wall's own flashhead block); with neither the
    # drawn head is not on here, so nothing is prepared (never a typed loopback port: test_crissa_loopback_guard)
    url = os.environ.get("HOUSE_FLASHHEAD_URL") or ((wall.get("flashhead") or {}).get("service") or "")
    if not url:
        return None
    extra = loop_start_fields()
    text = _PIECE_TEXT.get("text") if text is None else text
    if sized_hold_on() and text:
        extra["est_s"] = round(len(str(text)) / EST_CHARS_PER_S, 2)      # (R1) until the voice says the whole length
    return _Prepared(sr, url, extra=extra)


def _release_lead(prep, chunk_s: float = 1.12) -> float:
    """On release: when the prepared line's first chunk is already drawn, her sound needs no extra lead for the drawn head
    (it is removed from the pad and the player buffer); otherwise the extra lead stays. Returns the lead now applied (ms)."""
    global LEAD_SILENCE_MS
    ms = flashhead_lead_ms()
    if prep is None or ms <= 0:
        return ms
    drawn = prep.drawn_s()
    _LINE["prepared_drawn_s"] = round(drawn, 2)
    if drawn + 1e-6 >= chunk_s:
        LEAD_SILENCE_MS = max(0, LEAD_SILENCE_MS - int(round(ms)))
        _FLASHHEAD["ms"], _FLASHHEAD["prepared"] = 0.0, True
        print("drawn head: her line was prepared (%.2f s drawn): no extra lead (silence pad %d ms)"
              % (drawn, LEAD_SILENCE_MS), file=sys.stderr, flush=True)
        return 0.0
    return ms


# (a2) HER BRAIN BUSY AT THE LINE'S START (dd 11-25, the burst test: a request on her brain mid-line slows the drawing to
# 1.4-1.7 s a chunk; a burst of about 7 s let a line go to her tiles mid-line at the normal lead, and one more chunk drawn first
# kept it in time). HOUSE_SPEAK_FLASHHEAD_BUSY_URL (her brain's load page, e.g. http://127.0.0.1:8000/v1/loads): when it says
# HOUSE_SPEAK_FLASHHEAD_BUSY_REQS (2: her own reply + one more) or more requests are running as this line starts, her sound
# waits for HOUSE_SPEAK_FLASHHEAD_BUSY_CHUNKS (2) shown chunks instead of one (about +1 s to her first sound, only then).
# Empty URL = off (today). The page is asked once, at most 0.3 s; no answer = not busy.
def brain_busy(env: dict | None = None, get=None) -> int:
    """How many requests her brain is running now, when that is at or over the line; else 0."""
    env = os.environ if env is None else env
    url = str(env.get("HOUSE_SPEAK_FLASHHEAD_BUSY_URL") or "").strip()
    if not url:
        return 0
    try:
        need = int(env.get("HOUSE_SPEAK_FLASHHEAD_BUSY_REQS", "2"))
        d = (get or (lambda u: json.loads(urllib.request.urlopen(u, timeout=0.3).read() or b"{}")))(url)
        n = sum(int(x.get("num_running_reqs") or 0) + int(x.get("num_waiting_reqs") or 0) for x in (d.get("loads") or []))
        return n if n >= need else 0
    except Exception:  # noqa: BLE001 - no answer: not busy
        return 0


def busy_chunks(env: dict | None = None) -> int:
    env = os.environ if env is None else env
    try:
        return max(1, int(env.get("HOUSE_SPEAK_FLASHHEAD_BUSY_CHUNKS", "2")))
    except (TypeError, ValueError):
        return 2


def announced_min_pad_s(loop_key=None, later=False, env: dict | None = None) -> float:
    """(12-15, run 4: his 'missed here': the reading's first piece, scheduled 0.15 s before its first sound and re-scheduled 0.2 s after it, was on the glass 0.33 s late,
    the film's closed mouth over its first word) the silence before a REPLY'S FIRST piece while the glass is on a hug-knees loop is CRISSA_KNEES_FIRST_PAD_S (0.9 s,
    the pose's loop is the pause): the schedule, the announce and the player's fetch of the pictures all land before her voice. Every other line keeps ANNOUNCED_MIN_PAD_S."""
    env = os.environ if env is None else env
    key = _LINE.get("loop_key") if loop_key is None else loop_key
    if later or not str(key or "").startswith(("v2-knees-loop-", "v2-knees-way-up")):
        return ANNOUNCED_MIN_PAD_S                 # a later piece of a reply keeps today's pad; the way-up counts as the pose (the clock may still name it)
    if str(env.get("CRISSA_KNEES_FIRST_PAD_S", "0.9")).strip().lower() in ("0", "off", "false", "no", ""):
        return ANNOUNCED_MIN_PAD_S
    try:
        v = float(env.get("CRISSA_KNEES_FIRST_PAD_S", "0.9"))
    except (TypeError, ValueError):
        return ANNOUNCED_MIN_PAD_S
    return max(ANNOUNCED_MIN_PAD_S, v)


# HER AIR STAYS FIRM AFTER A HOLD (b30, the foreman's drill of his 12-16 Wall: 'mouth early' after a relief-valve hold).
# After a hold the release stamps her air time, tells the drawing, then hands her voice to the sound player; on 10 of 30 hold
# lines her first bytes reached the player 0.09-0.6 s after the stamp allowed (arm_moved_s), so the drawing, already started
# by the first time, was re-scheduled under her (14:26:08 r47455-29-p12: told 0.13 s before air, moved 0.533 s). Lines with
# no hold: 0 of 38 moved since 13:11. With HOUSE_SPEAK_FIRM_AIR_AFTER_HOLD (default 1) a line that came out of a hold or a
# stall pause keeps HOUSE_SPEAK_FIRM_AIR_MARGIN_S (0.7 s, over the worst move seen) more silence ahead of the stamp,
# written at once, so the first stamp is the one she keeps; the hold's own loop is the pause (air after the landing was
# already 0.25-1.1 s on today's lines). The line log says firm_air_s and air_steps (each step's seconds after the stamp).
# 0 = today.
def firm_air_after_hold_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_SPEAK_FIRM_AIR_AFTER_HOLD", "1")).strip().lower() not in ("0", "off", "false", "no", "")


def firm_air_margin_s(line: dict | None = None, env: dict | None = None) -> float:
    """The extra silence ahead of her air stamp for this line: the margin when it came out of a hold or a stall pause, else 0."""
    env = os.environ if env is None else env
    line = _LINE if line is None else line
    if not firm_air_after_hold_on(env):
        return 0.0
    held = (line.get("stall_pause_s") is not None
            or str((line.get("relief_valve") or {}).get("act") or "") == "hold")
    if not held:
        return 0.0
    try:
        return max(0.0, min(2.0, float(env.get("HOUSE_SPEAK_FIRM_AIR_MARGIN_S", "0.7") or 0.7)))
    except (TypeError, ValueError):
        return 0.7


def _air_step(name: str, t_stamp) -> None:
    """(FIRM AIR) seconds after the air stamp that a release step ended, in the line log's air_steps. Never raises."""
    try:
        if t_stamp is not None:
            _LINE.setdefault("air_steps", {})[name] = round(time.time() - float(t_stamp), 3)
    except Exception:  # noqa: BLE001
        pass


def pose_long_chunks(text=None, loop_key=None, env: dict | None = None) -> int:
    """(12-15, the pose's first seconds: his 'for the first three or four sentences it seemed to revert ... a differing background zoom') the shown chunks a
    LONG piece waits for before it goes on air while the glass is on a hug-knees loop. A long piece (over CRISSA_KNEES_LONG_PIECE_S, 8 s, of speech: characters
    / EST_CHARS_PER_S) went on air with ONE chunk and no bank (the drawing keeps up only 0.12 s a second), so every small lateness dropped the paste for a few
    frames. Now it waits for CRISSA_KNEES_LONG_CHUNKS (2) chunks: about one more chunk's drawing (about 1 s) with the pose's own loop as the pause. A
    long piece (first or later, CRISSA_KNEES_LONG_FLOOR_LATER) ; the desk road and a short piece keep one chunk. Kill: CRISSA_KNEES_LONG_FLOOR=0 (or CRISSA_KNEES_POSE_STALL=0)."""
    env = os.environ if env is None else env
    if str(env.get("CRISSA_KNEES_LONG_FLOOR", "1")).strip().lower() in ("0", "off", "false", "no", ""):
        return 1
    if str(env.get("CRISSA_KNEES_POSE_STALL", "1")).strip().lower() in ("0", "off", "false", "no", ""):
        return 1
    key = _LINE.get("loop_key") if loop_key is None else loop_key
    if not str(key or "").startswith("v2-knees-loop-"):
        return 1
    text = _PIECE_TEXT.get("text") if text is None else text
    try:
        long_s = float(env.get("CRISSA_KNEES_LONG_PIECE_S", "8.0"))
        n = max(1, int(env.get("CRISSA_KNEES_LONG_CHUNKS", "2")))
    except (TypeError, ValueError):
        return 1
    return n if len(str(text or "")) / EST_CHARS_PER_S > long_s else 1


# (S4, builder S for foreman ff, 2026-11-29; the owner's word that morning: the stall play is IN build 23) THE STALL POST:
# with HOUSE_SPEAK_STALL_POST=1, when the drawing service says this piece will be held before it goes on air for
# HOUSE_SPEAK_STALL_MIN_S (1.2) or more (/line/state hold_wait_s, the sized start R1), house-speak asks the player ONCE per line:
# POST <player>/v1/stall {"need_s", "line"} (0.4 s, any error logged and ignored). The player answers {"ok", "played": clip
# or null, "lands_at": unix seconds when she is back on her listening plate (frame 0) or null, "why"}. With lands_at, her
# sound is not released before it (ceiling: the call + need_s + STALL_CEIL_EXTRA_S, then released anyway) and the drawing's
# start for the piece is moved onto the plate: listen-loop frame 0 at lands_at (/line/recue). The stall is asked only while
# the piece's start can still move: house-speak first PINS the piece's first chunk (/line/recue {"pin"}, at most 0.8 s); a
# piece whose first chunk is already with the drawer is not stalled (its start is fixed: a stall would land her on the plate
# and the drawing would start from another loop frame). Off = today.
STALL_CEIL_EXTRA_S = 4.0


def stall_post_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_STALL_POST", "0").strip().lower() in ("1", "true", "yes", "on")


def stall_min_s() -> float:
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_STALL_MIN_S", "2.0") or 2.0))
    except (TypeError, ValueError):
        return 2.0                     # (2.0 since the land op: under 2 s the two fades leave no clip)


def stall_url() -> str:
    """The player's /v1/stall, at the same base address her mouth sheets go to (MOUTH_URL)."""
    try:
        from urllib.parse import urlsplit, urlunsplit  # noqa: PLC0415
        u = urlsplit(MOUTH_URL)
        if u.netloc:
            return urlunsplit((u.scheme or "http", u.netloc, "/v1/stall", "", ""))
    except Exception:  # noqa: BLE001
        pass
    return _player_url("/v1/stall")


def _stall_post(body: dict) -> dict:
    req = urllib.request.Request(stall_url(), data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=0.4) as r:
        return json.loads(r.read() or b"{}")


def _way_down_recue(prep, d, clock=time.time) -> bool:
    """(12-16, CRISSA_KNEES_RECOVERY_WAY_DOWN) the player answered a compute-recovery ask in the hug-knees pose with her WAY DOWN (`way_down`, `key` = the desk loop
    she will be on at `lands_at`): the held piece was cued for the pose's pictures, which cannot be pasted on the desk. It is drawn again for the desk loop, frame 0
    at the landing, as the plain road does for any clip (the land road cannot: a pose set refuses a re-aim after the feed). True = re-cued. Never raises."""
    try:
        if not (isinstance(d, dict) and d.get("way_down") and d.get("played") and isinstance(d.get("key"), str) and d.get("key")):
            return False
        lands = float(d.get("lands_at") or 0.0)
        plate, recue = _plate_clock(), getattr(prep, "recue", None)
        if lands <= 0 or plate is None or not callable(recue):
            _LINE["way_down_recue"] = "not re-cued: no loop clock or no drawing"
            return False
        plate["key"] = d["key"]
        plate.update(frame=0, at=round(lands, 3))
        exp = lands + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0 - sheet_lead_s()
        r = recue({"loop_clock": plate, "expected_t0": round(exp, 4), **_redraw_kw()})
        _note_redraw(prep, r)
        _LINE["way_down_recue"] = {"desk": d["key"], "lands_at": round(lands, 3), "recued": bool((r or {}).get("recued"))}
        return bool((r or {}).get("recued"))
    except Exception:  # noqa: BLE001
        return False


def _plate_clock() -> dict | None:
    """The player's loop clock (key, fps, frames) as this line read it, for her listening plate's frame 0."""
    fh = ((_WALL.get("d") or {}).get("flashhead") or {}) if isinstance(_WALL.get("d"), dict) else {}
    c = fh.get("loop") if isinstance(fh, dict) else None
    return dict(c) if isinstance(c, dict) else None


# REDRAW FROM THE PLATE (builder S for foreman ff, 2026-11-29; candidate A's pre-check: the one 4.15 s wait of the "own" case
# was skipped, "its first chunk is drawn: its start is fixed", and a held piece nearly always has its first chunk drawn).
# HOUSE_FLASHHEAD_STALL_REDRAW=1 (house-speak AND the drawing service): the pin and the re-cue around a granted stall carry
# "redraw": the service throws away what it drew for the piece (never one on the air), starts it again from her plate (frame 0
# at the stall's landing) and draws it while the stall plays. Her sound still waits for its pictures (the sized hold, armed
# again): released at the landing, or up to STALL_REDRAW_EXTRA_S later when the redraw is not in hand yet (logged
# redraw_extra_wait_s). Off = today (the stall is skipped for such a piece).
STALL_REDRAW_EXTRA_S = 1.5


def stall_redraw_on() -> bool:
    return os.environ.get("HOUSE_FLASHHEAD_STALL_REDRAW", "0").strip().lower() in ("1", "true", "yes", "on")


def _redraw_kw() -> dict:
    return {"redraw": True} if stall_redraw_on() else {}


def _note_redraw(prep, r) -> None:
    if isinstance(r, dict) and r.get("redrawn") is not None:
        prep._redrawn = True
        _LINE["redraw_chunks_dropped"] = int(r.get("redrawn") or 0)


# THE STALL WHEN SHE IS OFF THE AIR (builder S for foreman ff, 2026-11-29; candidate A's cut-in case, r60652-0-p2: its hold
# of 4.48 s was known while the piece before was still speaking, the one ask was refused "she is on the air", and nothing
# asked again). HOUSE_SPEAK_STALL_OFF_AIR=1: the stall is PLANNED at once (the player's op plan: the pick reserved 6 s,
# planned again after STALL_PLAN_TTL_S) and PLAYED when she is off the air: an ask refused "on the air" is asked again every
# STALL_RETRY_S while this piece is still held for stall_min_s or more; one stall per held piece at most. A player without
# op plan: the plain ask is repeated the same way. Off = today (one ask).
STALL_RETRY_S = 0.2
STALL_PLAN_TTL_S = 5.5


def stall_off_air_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_STALL_OFF_AIR", "0").strip().lower() in ("1", "true", "yes", "on")


def _refused_on_air(d) -> bool:
    return isinstance(d, dict) and not d.get("played") and "on the air" in str(d.get("why") or "").lower()


# A STALL NEVER LENGTHENS A SHORT WAIT (candidate B's round 2, 10:36:04: a 2.24 s wait became 4.63 s, the clip and its fade):
# with HOUSE_SPEAK_STALL_OFF_AIR, a planned stall plays only when the plan's lands_in_s is at most the wait +
# HOUSE_SPEAK_STALL_OVERRUN_S (1.0); the wait compared is the one WITH the redraw when the piece's start must be drawn again
# ((1 + N + 1 in flight) chunks at the drawing's chunk time). Otherwise a plain pause, logged stall_skipped.
import re as _re_reserved  # noqa: E402

_RE_RESERVED = _re_reserved.compile(r"a stall is reserved \(([^)\s]+)\)")


def stall_overrun_s() -> float:
    """How much LONGER than the plain wait (the hold with no stall and no redraw) her pause may grow by a stall: 2.5 s since
    round 3 of candidate B (he asked for the stall in build 23: the usual 3.4-4.5 s holds still get it, a 2.2 s hold that
    would need a redraw does not)."""
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_STALL_OVERRUN_S", "2.5") or 2.5))
    except (TypeError, ValueError):
        return 2.5


def p3_overrun_s() -> float:
    """The notice + stall + thanks program keeps its own margin (1.0 s, as before round 3)."""
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_STALL_P3_OVERRUN_S", "1.0") or 1.0))
    except (TypeError, ValueError):
        return 1.0


def _plan_pick(plan) -> tuple:
    """(pick, lands_in_s) of a plan answer; a plan refused because THIS stall is already reserved ("a stall is reserved
    (<key>) ...": an earlier plan whose answer was lost, e.g. timed out) counts as granted with that key."""
    if not isinstance(plan, dict):
        return None, None
    pick = plan.get("pick")
    if not pick:
        m = _RE_RESERVED.search(str(plan.get("why") or ""))
        pick = m.group(1) if m else None
        if pick:
            _LINE["stall_plan_reserved_before"] = pick
    li = plan.get("lands_in_s")
    return pick, (float(li) if isinstance(li, (int, float)) and not isinstance(li, bool) else None)


# HER RELEASE FOLLOWS THE REAL LANDING (builder S for foreman ff, 2026-11-29; round 3: every stall landed 0.88 s after the
# play reply's lands_at, the player's render loop under load; B1's 5c4f33c01 makes {op: status} answer landed_at, the true
# landing, and lands_at_now, the playhead's live estimate). HOUSE_SPEAK_STALL_FOLLOW_LANDING=1 (default 0 = today: released
# at the reply's lands_at): from 0.3 s before lands_at house-speak asks the status every 50 ms and releases her sound when
# landed_at is set (or at lands_at_now when that is later and no landing is seen yet), never past lands_at + 1.5 s
# (logged stall_landing_cap). The drawn head's start was aimed at the plate's frame 0 + the same offset, so releasing at the
# real landing keeps the drawn picture in step with the plate. Logged stall_landing_true_s = landed_at - the reply's
# lands_at. A player whose status has no landed_at: released at lands_at, as before.
STALL_LANDING_CAP_S = 1.5


def stall_follow_landing_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_STALL_FOLLOW_LANDING", "0").strip().lower() in ("1", "true", "yes", "on")


def _await_landing(lands: float, clock=time.time, sleep=time.sleep) -> float:
    """Wait for her real landing after a played stall; returns when her sound may be released."""
    lands = float(lands)
    if not stall_follow_landing_on():
        while clock() < lands:
            sleep(0.01)
        return clock()
    while clock() < lands - 0.3:
        sleep(0.01)
    cap = lands + STALL_LANDING_CAP_S
    est = lands
    while True:
        try:
            st = _stall_post({"op": "status"}) or {}
        except Exception:  # noqa: BLE001
            st = {}
        if "landed_at" not in st:                         # a player that cannot say: released at lands_at, as before
            while clock() < lands:
                sleep(0.01)
            return clock()
        la = st.get("landed_at")
        if isinstance(la, (int, float)) and not isinstance(la, bool):
            _LINE["stall_landing_true_s"] = round(float(la) - lands, 3)
            return max(clock(), float(la))
        now_est = st.get("lands_at_now")
        if isinstance(now_est, (int, float)) and not isinstance(now_est, bool):
            est = max(lands, float(now_est))
        if clock() >= cap:
            _LINE["stall_landing_cap"] = "no landing seen by lands_at + %.1f s (last estimate %.3f)" % (STALL_LANDING_CAP_S, est)
            return clock()
        sleep(0.05)


# THE FILM GOES TO THE PICTURES (builder S for foreman ff, 2026-11-29; his ruling: "Why wait for anchor ... let it pick from
# the earliest possible frame near ... No needless gaps"). HOUSE_SPEAK_STALL_LAND=1 (default 0 = today; the player's half is
# B1's HOUSE_STALL_LAND, POST /v1/stall {op: land, loop_frame, at, line} -> {lands_at, ...}): the stall is asked at once
# when the hold is known and the plan says the player can land; the held piece keeps what is drawn (no re-cue, no redraw);
# about 0.5 s before its pictures are due (the service's forecast hold_wait_s) house-speak posts land with the piece's own
# start frame (/line/state start_frame, start_loop; frame 0 when it started with no anchor) at the moment its first
# picture is shown, and releases her sound at the answered lands_at less (the pad + latency - the sheet lead), never
# before its pictures are in hand; the status op's landed_at confirms (cap lands_at + 1.0 s). Logged stall_left_at_s,
# stall_pause_s, stall_plain_wait_s. A player without the land op: the stall rules as before.
STALL_LAND_POST_S = 0.56      # post land when the pictures are due within this (the fade is 0.5 s, one poll of margin)
# (round 4, 11-29: both lands were posted at the release, "released before the forecast", +0.50 s each) the forecast is the
# service's hold_due_s (erring early, counting the chunk on the card); the post adds the player's own fade lateness as
# answered by the lands before (lands_at - at), kept here for the life of the process
_LAND_LATE = {"s": 0.0}


def _land_post_within_s() -> float:
    return STALL_LAND_POST_S + _LAND_LATE["s"]


def _land_forecast(prep) -> float | None:
    """Seconds until this held piece's pictures are in hand: the service's early forecast, else its whole-chunk wait."""
    for k in ("hold_due_s", "hold_wait_s"):
        v = getattr(prep, k, None)
        if v is not None:
            return max(0.0, float(v))
    return None


def stall_land_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_STALL_LAND", "0").strip().lower() in ("1", "true", "yes", "on")


def _speak_offset_s() -> float:
    """From the release of her sound to her piece's first drawn picture (its t0): the pad + the sink's delay - the sheet lead."""
    return LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0 - sheet_lead_s()


def _land_post(prep, clock=time.time, why: str = "", follow: bool = True, due_in: float | None = None) -> None:
    """Post the land for this held piece (once): she leaves the clip onto the piece's own start frame. due_in (the relief
    valve): the seconds until the release, from the valve's own bank forecast instead of the service's hold forecast."""
    st = getattr(prep, "_stall_land", None)
    if not st or st.get("posted"):
        return
    now = clock()
    fc = _land_forecast(prep) if due_in is None else max(0.0, float(due_in))
    due = now + (fc or 0.0) if not st.get("ready") else now
    st.setdefault("due_at", due)                  # the forecast of the pictures (the loop keeps the last one it saw)
    if not st.get("ready"):
        st["due_at"] = due
    at = max(now + 0.5, due + _speak_offset_s() - _LAND_LATE["s"])
    frame = getattr(prep, "start_frame", None)
    body = {"op": "land", "loop_frame": int(frame) if isinstance(frame, (int, float)) else 0, "at": round(at, 3),
            "line": str(getattr(prep, "line", "") or "")}
    try:
        d = _stall_post(body) or {}
    except Exception as e:  # noqa: BLE001
        d = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    la = d.get("lands_at") if isinstance(d, dict) else None
    if isinstance(la, (int, float)) and not isinstance(la, bool) and not (isinstance(d, dict) and (d.get("ok") is False or d.get("whole"))):
        late = min(0.5, max(0.0, float(la) - at))
        _LAND_LATE["s"] = round(0.5 * _LAND_LATE["s"] + 0.5 * late, 3)     # the player's fade lateness, learned
    if (isinstance(d, dict) and d.get("ok") is False) or not isinstance(la, (int, float)) or isinstance(la, bool):
        # (B1's read, 11-29) A REFUSED LAND (she is on the air, heads-down, off her listening films, inside a spoken notice
        # or thanks, or no answer): never wait for a clip to run out. A stall clip in flight is ended now (the player's own
        # 0.5 s fade to the plate) and her sound follows THAT landing; with no clip in flight she is on her listening film
        # and her sound goes when the pictures are in hand, as with no stall
        _LINE["stall_land_refused"] = str((d or {}).get("why") or "no landing in the answer")[:120]
        try:
            s2 = _stall_post({"op": "status"}) or {}
        except Exception:  # noqa: BLE001
            s2 = {}
        if isinstance(s2, dict) and s2.get("playing"):
            try:
                e = _stall_post({"op": "end", "why": "the land was refused: her pictures are due", "line": body["line"]}) or {}
            except Exception:  # noqa: BLE001
                e = {}
            fe = e.get("lands_at") if isinstance(e, dict) else None
            fade_end = float(fe) if isinstance(fe, (int, float)) and not isinstance(fe, bool) and fe > now else now + STALL_FADE_S
            st.update(posted=True, posted_at=now, at=at, refused="end", fade_end=fade_end, lands_at=fade_end,
                      frame=body["loop_frame"])
            _LINE["stall_land_refused_end"] = {"ended_at": round(now, 3), "fade_end": round(fade_end, 3),
                                               "playing": str(s2.get("playing"))}
        else:
            st.update(posted=True, posted_at=now, at=at, refused="free", lands_at=now, frame=body["loop_frame"])
        print("drawn head: the land was refused (%s): %s" % (_LINE["stall_land_refused"], "the clip ended now"
              if st["refused"] == "end" else "no clip in flight, released with the pictures"), file=sys.stderr, flush=True)
        return
    st.update(posted=True, posted_at=now, at=at, lands_at=float(la), frame=body["loop_frame"])
    if follow and isinstance(d, dict) and d.get("whole"):
        _follow_glass(prep, float(la), None, clock, "the land answer: %s" % str(d.get("why") or "left only at its end")[:80],
                      said=bool(d.get("follow_glass")))
    if isinstance(d, dict) and d.get("clip_played_s") is not None:
        _LINE["stall_left_at_s"] = round(float(d["clip_played_s"]), 3)
    _LINE["stall_land"] = {"loop_frame": body["loop_frame"], "at": round(at, 3), "lands_at": round(st["lands_at"], 3),
                           "why": why}


# THE DRAWING'S START FOLLOWS THE GLASS AT A PAUSE'S END (crissa-28's builder for foreman 95, 2026-12-05; share
# LOOKUP-20261205-eyes-forward-at-resume.md). With the land op a held piece keeps the start still predicted when it ARRIVED
# (no re-cue: "the film goes to the pictures"). A clip that may only be left at its last frame (the player's "whole" pause
# films: the sip, the hair tuck; and every clip of the in-reply silent fill) cannot go to the pictures: it lands on her
# plate, listen frame 0, and the piece was drawn from another still (12:30 r90989-1-p2: ro076 over the glass at f000;
# 13:57:59 r96778-0-p3: ro196), a face jump of 4.3-5.7 at the hand-over. HOUSE_STALL_START_FOLLOWS_GLASS=1 (default 0 =
# today; the switch lives in the PLAYER's environment (one drop-in): its stall answers then carry "follow_glass", and a
# whole clip's play answer "whole"; house-speak acts on that word or on the same switch in its own environment): the moment house-speak knows the
# clip lands on frame 0 at lands_at (the play answer's "whole", else the land answer's, else a fill clip), the held piece is
# re-cued onto that landing, its drawn chunks thrown away and drawn again from the landed frame's rest-open still
# (/line/recue {"redraw", "whole_land"}: the service's redraw from the plate, no stall_redraw needed), aimed at the frame on
# the glass when its first picture is shown: max(lands_at, the redraw's forecast + the speak offset). Never when the redraw's
# forecast ends more than HOUSE_STALL_FOLLOW_GLASS_LATE_S (1.0) past the landing (logged follow_glass_kept): then today.
# Once per piece. Logged follow_glass {lands_at, aim, frame, anchor, recued, redrawn, why}.
def start_follows_glass_on() -> bool:
    return os.environ.get("HOUSE_STALL_START_FOLLOWS_GLASS", "0").strip().lower() in ("1", "true", "yes", "on")


def follow_glass_late_s() -> float:
    try:
        return max(0.0, float(os.environ.get("HOUSE_STALL_FOLLOW_GLASS_LATE_S", "1.0") or 1.0))
    except (TypeError, ValueError):
        return 1.0


# THE REDRAW-LATE HOLD (b26 2026-12-05, foreman 95's yes; his p7 record under load 17:26: follow_glass_kept "the redraw
# (7.41 s) would end 3.94 s past the landing (> 0.0 s): the start stays", the wrong start after the drink stayed, the land
# went to frame 212). HOUSE_STALL_FOLLOW_GLASS_HOLD=1 (default 0 = today: the start stays): when the redraw would end N s
# past the landing and N <= HOUSE_STALL_FOLLOW_GLASS_HOLD_MAX_S (4.0), the wrong start is NOT kept: the piece is re-cued
# onto her plate's frame 0 at the landing + N, the clip lands on the plate, the plain hold at the anchor (the relief valve's
# HOUSE_RELIEF_VALVE_HOLD_KEY, v2-pause-hold, repeated) plays for N s and is left by a land onto frame 0 at that moment,
# and the piece starts from the right frame. Above the cap the relief valve's tiles rule decides (its next piece).
# Logged follow_glass {hold: {from, hold_s, aim, asked, played, land}}. Needs the player to take the planned hold (its
# HOUSE_STALL_FOLLOW_GLASS_HOLD or HOUSE_RELIEF_VALVE).
def follow_glass_hold_on() -> bool:
    return os.environ.get("HOUSE_STALL_FOLLOW_GLASS_HOLD", "0").strip().lower() in ("1", "true", "yes", "on")


def follow_glass_hold_max_s() -> float:
    try:
        return max(0.0, float(os.environ.get("HOUSE_STALL_FOLLOW_GLASS_HOLD_MAX_S", "4.0") or 4.0))
    except (TypeError, ValueError):
        return 4.0


def _redraw_hold_tick(prep, clock=time.time) -> None:
    """(REDRAW-LATE HOLD) once the clip has landed on her plate: ask the planned hold for what is left of N, and post its
    land onto frame 0 at the aim. Once. Never raises."""
    h = getattr(prep, "_redraw_hold", None)
    if not h or h.get("asked") is not None:
        return
    now = clock()
    if now < float(h["from"]):
        return
    line = str(getattr(prep, "line", "") or "")
    try:
        key = _rv().hold_key()
    except Exception:  # noqa: BLE001
        key = "v2-pause-hold"
    left = max(0.0, float(h["aim"]) - now)
    h["asked"] = round(now, 3)
    try:
        d = _stall_post({"chain": {"hold": line, "avoid": [], "n": 1, "context": "paused", "rung": "redraw_hold",
                                   "valve": {"key": key, "hold_s": round(left, 3), "long": "repeat"}},
                         "need_s": round(left, 3), "hold": line}) or {}
    except Exception as e:  # noqa: BLE001
        d = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    h["played"] = d.get("played") if isinstance(d, dict) else None
    if h["played"]:
        try:
            ld = _stall_post({"op": "land", "loop_frame": 0, "at": round(float(h["aim"]), 3), "line": line}) or {}
        except Exception as e:  # noqa: BLE001
            ld = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
        h["land"] = ld.get("lands_at") if isinstance(ld, dict) else None
    else:
        h["why"] = str((d or {}).get("why") or "no hold played")[:120]      # her plate runs on: the frame 0 start is late
    _LINE.setdefault("follow_glass", {})["hold"] = dict(h)


def _follow_glass(prep, lands, key=None, clock=time.time, why: str = "", late_s: float | None = None,
                  said: bool = False) -> bool:
    """(HOUSE_STALL_START_FOLLOWS_GLASS) re-cue this held piece onto the clip's landing (her plate, frame 0 at `lands`).
    `said` = the player's answer carried "follow_glass" (the switch in the PLAYER's environment: one drop-in). True when the
    service moved its start. Never raises; once per piece."""
    if not (said or start_follows_glass_on()) or getattr(prep, "_follow_glass", None) is not None:
        return False
    try:
        lands = float(lands)
    except (TypeError, ValueError):
        return False
    prep._follow_glass = {"lands_at": round(lands, 3), "why": why}
    rec = prep._follow_glass
    _fh = ((_WALL.get("d") or {}).get("flashhead") or {}) if isinstance(_WALL.get("d"), dict) else {}
    if isinstance(_fh, dict) and "pose_set" in _fh:
        # (b29, 12-14) a line re-aimed after its feed moves its anchor behind the player's paste gate: refused while the drawn head has a pose set
        rec["kept"] = "the drawn head has a pose set: a line is not re-aimed after its feed"
        _LINE["follow_glass_kept"] = rec["kept"]
        return False
    recue = getattr(prep, "recue", None)
    plate = _plate_clock()
    if not callable(recue) or plate is None:
        rec["kept"] = "no drawing to move" if not callable(recue) else "the player names no loop clock"
        _LINE["follow_glass_kept"] = rec["kept"]
        return False
    now = clock()
    n = int(getattr(prep, "hold_n", 0) or 0)
    per = float(getattr(prep, "hold_per_s", 0.0) or 0.0) or CHUNK_S
    redraw_s = (n + 2) * per                      # the redraw's arithmetic of the S4 road: (N + 2) chunks
    ready = now + redraw_s + _speak_offset_s()    # her first picture after the redraw, at the earliest
    late = follow_glass_late_s() if late_s is None else max(0.0, float(late_s))
    hold_n = None
    if ready > lands + late:
        if follow_glass_hold_on() and ready - lands <= follow_glass_hold_max_s():
            hold_n = ready - lands                    # (REDRAW-LATE HOLD) the hold at the anchor buys the N s
        else:
            rec["kept"] = ("the redraw (%.2f s) would end %.2f s past the landing (> %.1f s): the start stays"
                           % (redraw_s, ready - lands, late))
            _LINE["follow_glass_kept"] = rec["kept"]
            print("drawn head: %s" % rec["kept"], file=sys.stderr, flush=True)
            return False
    if isinstance(key, str) and key:
        plate["key"] = key
    aim = max(lands, ready)
    plate.update(frame=0, at=round(aim if hold_n is not None else lands, 3))   # the hold ends on frame 0 at the aim
    try:
        r = recue({"loop_clock": plate, "expected_t0": round(aim, 4), "redraw": True, "whole_land": True}) or {}
    except Exception as e:  # noqa: BLE001 - the service's trouble never touches her voice
        r = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    _note_redraw(prep, r)
    rec.update(aim=round(aim, 3), redraw_s=round(redraw_s, 3), recued=bool(r.get("recued")), anchor=r.get("anchor"),
               redrawn=r.get("redrawn"))
    if not r.get("recued"):
        rec["kept"] = str(r.get("why") or "no answer")[:120]
    else:
        f = r.get("frame") if isinstance(r.get("frame"), int) else None
        if f is None:
            f = int(round((aim - lands) * 24.0)) if aim > lands else 0
        prep.start_frame = f                            # the land op names the frame the glass is on (state reads it again)
        rec["frame"] = f
        prep._follow_glass_until = aim + STALL_REDRAW_EXTRA_S
        prep._follow_glass_fresh = True                 # the pictures in hand were thrown away: the wait polls again
        if hold_n is not None:
            prep.start_frame = 0                        # the hold lands her on frame 0 at the aim
            rec["frame"] = 0
            prep._redraw_hold = {"from": round(lands, 3), "hold_s": round(hold_n, 3), "aim": round(aim, 3),
                                 "asked": None, "played": None, "land": None}
            rec["hold"] = dict(prep._redraw_hold)
    _LINE["follow_glass"] = rec
    print("drawn head: the start follows the glass: %s at %.3f (%s)" % (
        "re-cued to %s" % r.get("anchor") if r.get("recued") else "kept", aim, rec.get("kept") or why),
        file=sys.stderr, flush=True)
    return bool(r.get("recued"))


def _land_release(prep, t0: float, t_drawn: float | None, clock=time.time, sleep=time.sleep) -> None:
    """After the land: her sound at the answered landing (less the speak offset), confirmed by the status's landed_at."""
    st = getattr(prep, "_stall_land", None)
    if not st:
        return
    _land_post(prep, clock, "released before the forecast", follow=False)   # (FOLLOW GLASS) the wait is over: no redraw
    if st.get("refused") == "end":
        # her sound at the plate's real landing after the end (landed_at), at most 1.0 s past the fade's end
        fade_end = float(st["fade_end"])
        while clock() < fade_end - 0.3:
            sleep(0.01)
        cap = fade_end + 1.0
        while True:
            try:
                s2 = _stall_post({"op": "status"}) or {}
            except Exception:  # noqa: BLE001
                s2 = {}
            la = s2.get("landed_at") if isinstance(s2, dict) else None
            if "landed_at" not in (s2 or {}):
                while clock() < fade_end:
                    sleep(0.01)
                break
            if isinstance(la, (int, float)) and not isinstance(la, bool) and la >= float(st["posted_at"]):
                _LINE["stall_landing_true_s"] = round(float(la) - fade_end, 3)
                while clock() < float(la):
                    sleep(0.01)
                break
            if clock() >= cap:
                _LINE["stall_landing_cap"] = "no landing seen by the fade's end + 1.0 s"
                break
            sleep(0.05)
    if st.get("refused"):
        now = clock()
        _LINE["stall_pause_s"] = round(now - t0, 3)
        _LINE["stall_plain_wait_s"] = round((t_drawn if t_drawn is not None else now) - t0, 3)
        _land_costs(st, t_drawn)
        return
    asked = float(st["lands_at"])
    lands = asked
    # the player's own forecast of the landing (status lands_at_now; landed_at once she is there) moves the release
    # BEFORE it; her sound is never released before the frame can be on the glass, and never held past the landing
    first = True
    while first or clock() < lands - _speak_offset_s():
        if first or clock() >= lands - _speak_offset_s() - 0.3:
            first = False
            try:
                s2 = _stall_post({"op": "status"}) or {}
            except Exception:  # noqa: BLE001
                s2 = {}
            for k in ("landed_at", "lands_at_now"):
                v = s2.get(k) if isinstance(s2, dict) else None
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                    lands = min(float(v), asked + 1.0)
                    break
            if clock() < lands - _speak_offset_s():
                sleep(0.05)
        else:
            sleep(0.01)
    _LINE["stall_landing_true_s"] = round(lands - asked, 3)
    now = clock()
    _LINE["stall_pause_s"] = round(now - t0, 3)
    _LINE["stall_plain_wait_s"] = round((t_drawn if t_drawn is not None else now) - t0, 3)
    _land_costs(st, t_drawn)


def _land_costs(st: dict, t_drawn: float | None) -> None:
    """(round 4) on every stall: the forecast's error (the real pictures minus the forecast) and the cost of the stall."""
    if t_drawn is not None and st.get("due_at") is not None:
        _LINE["stall_forecast_err_s"] = round(float(t_drawn) - float(st["due_at"]), 3)
    if _LINE.get("stall_pause_s") is not None and _LINE.get("stall_plain_wait_s") is not None:
        _LINE["stall_cost_s"] = round(float(_LINE["stall_pause_s"]) - float(_LINE["stall_plain_wait_s"]), 3)


def _ask_stall(prep, need_s: float, clock=time.time) -> float | None:
    """(S4) Ask the player for a stall for this held piece, once. Returns the time her sound may be released at (or None:
    no stall, released as before). Never raises."""
    off_air = stall_off_air_on()
    t_call = clock()
    wait = None
    if off_air:
        wait = getattr(prep, "_stall_wait", None)
        if wait is None:
            wait = prep._stall_wait = {"first": t_call, "pick": None, "planned_at": None, "tries": 0, "next_try": 0.0}
        if t_call < float(wait["next_try"]):
            return None
        if wait["pick"] is None or t_call - float(wait["planned_at"] or 0.0) > STALL_PLAN_TTL_S:
            try:
                plan = _stall_post({"op": "plan", "need_s": round(need_s, 3)}) or {}
            except Exception:  # noqa: BLE001
                plan = {}
            wait["pick"], wait["lands_in_s"] = _plan_pick(plan)
            wait["planned_at"] = t_call
            if isinstance(plan, dict) and plan.get("land"):
                wait["land_ok"] = True                    # (the land op) the player can leave the clip for the pictures
            if wait["pick"]:
                _LINE["stall_planned"] = wait["pick"]
    else:
        prep._stall_asked = True
    _LINE["stall_need_s"] = round(need_s, 3)
    recue = getattr(prep, "recue", None)
    land = bool(stall_land_on() and off_air and wait and wait.get("land_ok"))
    if land:
        recue = lambda body: {}                       # noqa: E731 - the land road moves nothing in the drawing
        pin = {"recuable": True}
    else:
        try:
            pin = recue({"pin": True, **_redraw_kw()}) if callable(recue) else {}
        except Exception:  # noqa: BLE001
            pin = {}
    if not (isinstance(pin, dict) and pin.get("recuable")):
        _LINE["stall_skipped"] = str((pin or {}).get("why") or "the drawing's start cannot move")[:120]
        print("drawn head: held %.1f s, no stall asked (%s)" % (need_s, _LINE["stall_skipped"]), file=sys.stderr, flush=True)
        return None
    if land and wait.get("pick"):
        _LINE["stall_plain_wait_s"] = round(float(need_s), 3)
        _program("P1", "the stall alone with the land op: she leaves it for the pictures, the pause stays the wait "
                       "(%.1f s)" % need_s)
    elif off_air and wait and wait.get("pick") and wait.get("lands_in_s") is not None:
        # (round 3) THE TOTAL PAUSE WITH THE PROGRAM against THE PLAIN WAIT: the redraw exists only because of the stall, so
        # the pause with P1 is the clip (lands_in_s) or the redraw ((N + 2) chunks at the drawing's chunk time), whichever is
        # longer; the plain wait is the hold with no stall and no redraw
        redraw = bool(isinstance(pin, dict) and pin.get("redraw"))
        n, per = int(getattr(prep, "hold_n", 0) or 0), float(getattr(prep, "hold_per_s", 0.0) or 0.0)
        redraw_s = (n + 2) * per if (redraw and n and per) else 0.0
        total = max(float(wait["lands_in_s"]), redraw_s)
        plain = float(need_s)
        _LINE["stall_total_pred_s"], _LINE["stall_plain_wait_s"] = round(total, 3), round(plain, 3)
        _LINE["stall_need_compared"] = {"plain_wait_s": round(plain, 3), "total_pred_s": round(total, 3),
                                        "lands_in_s": round(float(wait["lands_in_s"]), 3), "redraw_s": round(redraw_s, 3)}
        if total > plain + stall_overrun_s():
            recue({"unpin": True})
            prep._stall_asked = True
            _LINE["stall_skipped"] = ("the pause with the stall (%.1f s%s) is longer than the plain wait (%.1f s) by more "
                                      "than %.1f s" % (total, ", the redraw" if redraw_s >= float(wait["lands_in_s"]) and
                                                       redraw_s else "", plain, stall_overrun_s()))
            print("drawn head: %s: a plain pause" % _LINE["stall_skipped"], file=sys.stderr, flush=True)
            _program("P0", "a plain pause: " + _LINE["stall_skipped"])
            return None
        _program("P1", "the stall alone: a %.1f s pause against the plain wait %.1f s + %.1f%s" % (
            total, plain, stall_overrun_s(),
            "" if need_s >= notice_min_s() or not stored_notice_on() else "; a spoken notice only from %.1f s"
            % notice_min_s()))
    if off_air:
        prep._stall_asked = True          # asked now: a refusal for her voice on the air undoes it below
    line_name = str(getattr(prep, "line", "") or "")
    body = ({"op": "play", "pick": wait["pick"], "line": line_name} if (wait and wait.get("pick"))
            else {"need_s": round(need_s, 3), "line": line_name})
    try:
        d = _stall_post(body) or {}
    except Exception as e:  # noqa: BLE001 - the player's trouble never touches her voice
        d = {}
        _LINE["stall_failed"] = "%s: %s" % (type(e).__name__, str(e)[:80])
    if (off_air and wait and wait.get("pick") and isinstance(d, dict) and not d.get("played")
            and "no stall is reserved" in str(d.get("why") or "").lower() and not wait.get("replanned")):
        # (candidate B's stall case, r63134-2-p2: the player dropped the reservation when it refused the play before)
        # planned again ONCE and played at once
        wait["replanned"] = True
        try:
            plan = _stall_post({"op": "plan", "need_s": round(need_s, 3)}) or {}
        except Exception:  # noqa: BLE001
            plan = {}
        pick = _plan_pick(plan)[0]
        _LINE["stall_replanned"] = pick
        if pick:
            wait["pick"], wait["planned_at"] = pick, t_call
            try:
                d = _stall_post({"op": "play", "pick": pick, "line": line_name}) or {}
            except Exception as e:  # noqa: BLE001
                d = {}
                _LINE["stall_failed"] = "%s: %s" % (type(e).__name__, str(e)[:80])
    if off_air and _refused_on_air(d):
        recue({"unpin": True})
        prep._stall_asked = False         # asked again at the next poll, while this piece is still held
        wait["tries"] += 1
        wait["next_try"] = t_call + STALL_RETRY_S
        _LINE["stall_off_air_tries"] = wait["tries"]
        return None
    if off_air and wait["tries"]:
        _LINE["stall_off_air_waited_s"] = round(t_call - float(wait["first"]), 3)
    _LINE["stall_played"] = d.get("played") if isinstance(d, dict) else None
    if isinstance(d, dict) and d.get("why"):
        _LINE["stall_why"] = str(d.get("why"))[:120]
    lands = d.get("lands_at") if isinstance(d, dict) else None
    plate = _plate_clock()
    if not isinstance(lands, (int, float)) or isinstance(lands, bool) or lands <= 0:
        recue({"unpin": True})
        return None
    lands = float(lands)
    if land and not (isinstance(d, dict) and d.get("way_down")):
        # (the land op) no floor, no re-cue: her sound waits for the piece's pictures and the land posted for them
        prep._stall_land = {"posted": False, "played_at": t_call, "clip_lands": lands}
        _LINE["stall_lands_at"] = round(lands, 3)
        if isinstance(d, dict) and d.get("whole"):
            _follow_glass(prep, lands, d.get("key"), clock, "the play answer: %s is left only at its end" % d.get("played"),
                          said=bool(d.get("follow_glass")))
        print("drawn head: held %.1f s; stall %s, she leaves it for the pictures" % (need_s, _LINE.get("stall_played")),
              file=sys.stderr, flush=True)
        return None
    floor = min(lands, t_call + float(need_s) + STALL_CEIL_EXTRA_S)
    if stall_follow_landing_on():
        floor = lands                                 # (follow landing) released at her real landing, from lands_at on
        prep._stall_lands = lands
    _LINE["stall_lands_at"], _LINE["stall_floor"] = round(lands, 3), round(floor, 3)
    if plate is not None:
        if isinstance(d.get("key"), str) and d.get("key"):
            plate["key"] = d["key"]                          # the plate's own film, when the player names it
        plate.update(frame=0, at=round(lands, 3))
        exp = lands + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0 - sheet_lead_s()
        r = recue({"loop_clock": plate, "expected_t0": round(exp, 4), **_redraw_kw()})
        _note_redraw(prep, r)
        _LINE["stall_recued"] = bool((r or {}).get("recued"))
        if not _LINE["stall_recued"]:
            _LINE["stall_recue_why"] = str((r or {}).get("why") or "no answer")[:120]
    else:
        recue({"unpin": True})
        _LINE["stall_recued"] = False
        _LINE["stall_recue_why"] = "the player names no loop clock"
    print("drawn head: held %.1f s; stall %s, back on her plate at %.3f (released from %.3f)"
          % (need_s, _LINE.get("stall_played"), lands, floor), file=sys.stderr, flush=True)
    return floor


# HER STORED NOTICE AROUND THE STALL (builder S for foreman ff, 2026-11-29; share DESIGN-20261129-stored-lines.md; his words
# after he passed the stall films: "Can the out of compute give notice to get one last 'hang on for me' in there before stall
# clip?", "then when back okay thanks ... right back to it", "just 'okay thanks' from her"). HOUSE_SPEAK_STORED_NOTICE=1
# (default off = the S4 stall above, exactly): for a held piece with nothing drawn whose forecast wait is
# HOUSE_SPEAK_NOTICE_MIN_S (3.0) or more, with valid stored lines (scripts/flashhead-stored-lines.py) and announced lines on:
#   plan the stall (player /v1/stall op plan; no pick = the S4 path) -> re-cue the held piece to where her plate loop will be
#   when the BACK line ends (the card goes on drawing it at once, never held idle) -> op plate (she fades to frame 0) -> the
#   NOTICE line -> op play (the planned clip) -> at its landing the BACK line -> her held piece is released.
# A stored line is played with NO card use: announced to the player as stored:<library>/<id> (the slot shows its pictures from
# disk), its stored sheet posted (one road, no sound rows), its wav played, and her TTS gate written with its words so her
# own ear knows them ("hang on" is a stop word only when it is not hers). If op play is refused after the notice was said, the
# BACK line follows a plain wait (logged notice_without_stall). He speaks: the existing rules win (the bridge ends the stall,
# a SIGTERM cuts this process as any line).
STORED_PAD_S = 0.35            # the announce and the sheet reach the player before her first sound (ANNOUNCED_MIN_PAD_S)
STALL_FADE_S = 0.5             # the player's fade into a stall and onto the plate
STORED_GAP_S = 0.2             # her stored line's sheet off the air before the stall is played (the stall refuses on air)


def stored_notice_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_STORED_NOTICE", "0").strip().lower() in ("1", "true", "yes", "on")


def stored_wake_ack_on() -> bool:
    """Use the pre-drawn stored 'Hey.' line for --bare-wake when valid on desk pose. Default 0 in code (armed to 1 in
    config/crissa-wall-defaults.json, matching HOUSE_SPEAK_STORED_NOTICE). Kill HOUSE_SPEAK_STORED_WAKE_ACK=0."""
    return os.environ.get("HOUSE_SPEAK_STORED_WAKE_ACK", "0").strip().lower() in ("1", "true", "yes", "on")


def fast_wake_ack_on() -> bool:
    """Skip relief-valve defer/hold for uncached live --bare-wake acks. Kill HOUSE_SPEAK_FAST_WAKE_ACK=0."""
    return os.environ.get("HOUSE_SPEAK_FAST_WAKE_ACK", "1").strip().lower() not in ("0", "false", "no", "off")


_STORED_WAKE: dict = {"proc": None, "line": "", "air_at": None, "air_until": None, "text": ""}


def _wake_voice_matches_default(voice_arg: str, home: Path | None = None) -> bool:
    """True when --voice is unset or matches the normal agent voice (not a pinned alternate speaker)."""
    v = (voice_arg or "").strip().lower()
    if not v:
        return True
    alias = VOICE_ALIASES.get(v, v)
    if alias in ("crissa", "crissa"):
        return True
    try:
        cfg = json.loads((Path(home or _crissa_home()) / "agent.json").read_text(encoding="utf-8"))
        tts = cfg.get("tts") if isinstance(cfg, dict) else {}
        default_v = str((tts or {}).get("voice") or (cfg.get("voice") if isinstance(cfg, dict) else "") or "").strip().lower()
        return bool(default_v and v == default_v)
    except (OSError, ValueError, TypeError):
        return False


def _play_stored_wake(rec: dict, text: str, not_before: float = 0.0, clock=time.time, sleep=time.sleep,
                      sink: str = "", popen=subprocess.Popen) -> dict:
    """Play a valid stored wake ack with clean cancellation & telemetry."""
    lat = MOUTH_LATENCY_MS / 1000.0
    now = clock()
    air = now + STORED_PAD_S + lat
    if not_before and float(not_before) > air:
        air = min(float(not_before), now + 8.0)
    t0 = air - sheet_lead_s()
    snd = float(rec.get("sound_s") or 0.0)
    name = rec["name"]
    _STORED_WAKE.update(proc=None, line=name, air_at=air, air_until=air + snd, text=text)
    ok = _announce(name, "scheduled", t0, end=t0 + snd)
    if not ok:
        _LINE.setdefault("stored_announce_failed", []).append(name)
    try:
        items = json.loads(Path(rec["sheet"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    out = []
    for i in items if isinstance(items, list) else []:
        j = {k: v for k, v in i.items() if k != "pts0_rel"}
        j["pts0"] = round(t0 + float(i.get("pts0_rel") or 0.0), 4)
        out.append(j)
    _stored_sheet_post(out)
    _stored_gate(text, air, air + snd, True)
    proc = None
    try:
        wait_until = air - lat
        while clock() < wait_until:
            sleep(0.01)
        use_sink = sink or _PIECE_TEXT.get("sink") or os.environ.get("VOICE_SINK") or ""
        argv = ["paplay"] + (["--device=%s" % use_sink] if use_sink else []) + [str(rec["wav"])]
        env = dict(os.environ, **({"PULSE_SINK": use_sink} if use_sink else {}))
        first_audio_at = clock()
        proc = popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        _STORED_WAKE["proc"] = proc
        proc.wait(timeout=60)
        end = clock()
    finally:
        _STORED_WAKE["proc"] = None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        end = clock()
        _stored_gate(text, air, max(end, air + snd), False)
        _STORED_WAKE.update(line="", air_at=None, air_until=None, text="")
    return {"name": name, "air_at": round(air, 3), "first_audio_at": round(first_audio_at, 3),
            "end_at": round(max(end, air + snd), 3)}


def _try_stored_wake_ack(args, text: str, raw_buffer_env: str) -> int | None:
    """Fast path for --bare-wake using a valid stored 'Hey.' clip. Returns exit code (0) if played, else None."""
    if not getattr(args, "bare_wake", False) or not stored_wake_ack_on():
        return None
    if args.out or args.wav or args.prepare_hold:
        return None
    if RENDER_ONLY or os.environ.get("HOUSE_SPEAK_RENDER_ONLY", "0").strip() == "1":
        return None
    if str(raw_buffer_env or "0").strip().lower() in ("1", "true", "yes", "on"):
        return None
    if not announced_on():
        return None
    home = _crissa_home()
    if not _wake_voice_matches_default(args.voice, home):
        return None
    plate = _plate_clock()
    if plate is None or _in_knees_pose(plate):
        return None
    try:
        tool = _stored_tool()
        library = tool.library_of(home)
        if library is None:
            return None
        ok, _why, rec = tool.check_line(home, library, text.strip(), deep=False)
    except Exception:  # noqa: BLE001
        return None
    if not ok or not rec:
        return None
    try:
        sink = resolve_sink(args.sink)
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ != "SinkNotFound":
            raise
        return None
    t_start = float(_LINE.get("t_process") or time.time())
    _LINE.update(stored_wake_ack=True, stored_wake_line=rec["name"], chars=len(text),
                 engine="stored-wake", path="stored-wake", _t0=t_start)
    try:
        signal.signal(signal.SIGTERM, _air_sigterm)
        signal.signal(signal.SIGINT, _air_sigterm)
    except (ValueError, OSError):
        pass
    if not args.force:
        blocked = _tool_hold_blocks(VOICE_ALIASES.get(args.voice.strip().lower(), args.voice.strip().lower()))
        if blocked:
            print(f"skipped tool_hold voice={args.voice} ({blocked})", flush=True)
            return 0
    res = _play_stored_wake(rec, text, not_before=float(args.not_before or 0.0), sink=sink)
    ttft_ms = int(round((res["first_audio_at"] - t_start) * 1000))
    _LINE.update(air_at=res["air_at"], first_audio_at=res["first_audio_at"], ttft_ms=ttft_ms)
    _LINE.setdefault("stored_said", []).append({"line": rec["name"], "air_at": res["air_at"]})
    _line_end(0, "stored_wake_ack")
    print(f"ok stored-wake {rec['name']} ttft_ms={ttft_ms}", flush=True)
    return 0


def notice_min_s() -> float:
    """(6.0 since round 2 of candidate B: a spoken notice is for a real wait, not for the usual 3-4.5 s hold before the
    second piece of every long answer)"""
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_NOTICE_MIN_S", "6.0") or 6.0))
    except (TypeError, ValueError):
        return 6.0


def p3_min_s() -> float:
    """(the spoken films) the shortest wait a notice + stall + thanks sequence is planned for (round 2 measured 9.5 s)."""
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_STALL_P3_MIN_S", "8.5") or 8.5))
    except (TypeError, ValueError):
        return 8.5


def _program(name: str, why: str) -> None:
    _LINE["stall_program"], _LINE["stall_program_why"] = name, why[:200]


_STORED_MOD: dict = {}


def _stored_tool():
    """scripts/flashhead-stored-lines.py as a module (its validity rules are the one place they live)."""
    if "m" not in _STORED_MOD:
        import importlib.util  # noqa: PLC0415
        try:            # absent-ok (config/crissa-packages.json dynamic): the crissa-flashhead package ships the tool
            sp = importlib.util.spec_from_file_location("flashhead_stored_lines", Path(__file__).resolve().parent
                                                        / "flashhead-stored-lines.py")
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
        except Exception as e:  # noqa: BLE001 - no tool here: _stored_pair says so and the stall plays alone
            raise RuntimeError("no stored-lines tool beside house-speak (%s)" % type(e).__name__) from e
        _STORED_MOD["m"] = m
    return _STORED_MOD["m"]


def _stored_pair():
    """(notice record, back record) valid now, or (None, why)."""
    try:
        tool = _stored_tool()
        home = _crissa_home()
        got = tool.valid_lines(home)
        if not got.get("notice") or not got.get("back"):
            return None, "no valid stored %s line" % ("notice" if not got.get("notice") else "back")
        return (tool.pick_line(got["notice"], "notice", home), tool.pick_line(got["back"], "back", home)), ""
    except Exception as e:  # noqa: BLE001 - no stored lines: the stall alone
        return None, "%s: %s" % (type(e).__name__, str(e)[:80])


def _stored_gate(text: str, air_at: float, air_until: float | None, on: bool) -> None:
    """Her TTS gate for a stored line: its own words, on the air from air_at (the ear's self_echo reads them)."""
    try:
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        from audio_sink import mark_tts_gate  # noqa: PLC0415
        mark_tts_gate(speaking=on, last_reply=text[:MOUTH_TEXT_CAP], extra_sec=0.4 if on else 0.0, who=_AIR_WHO,
                      air_at=air_at, air_until=air_until, air_firm=not on)
    except Exception:  # noqa: BLE001
        pass


def _stored_sheet_post(items: list) -> None:
    for item in items:
        try:
            req = urllib.request.Request(MOUTH_URL, data=json.dumps(item).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=0.5).close()
        except Exception:  # noqa: BLE001
            _LINE["stored_sheet_failed"] = int(_LINE.get("stored_sheet_failed") or 0) + 1


def _stored_audio(wav: str) -> None:
    """Play a stored line's wav on this line's sink (blocks for its length)."""
    sink = _PIECE_TEXT.get("sink") or os.environ.get("VOICE_SINK") or ""
    argv = ["paplay"] + (["--device=%s" % sink] if sink else []) + [str(wav)]
    subprocess.run(argv, capture_output=True, timeout=60, env=dict(os.environ, **({"PULSE_SINK": sink} if sink else {})))


def _play_stored(rec: dict, clock=time.time, sleep=time.sleep) -> float:
    """One stored line on the air: announced (the slot's pictures from disk), its sheet, its sound, her gate. Returns when
    it has been heard (the time)."""
    air = clock() + STORED_PAD_S + MOUTH_LATENCY_MS / 1000.0
    t0 = air - sheet_lead_s()
    snd = float(rec.get("sound_s") or 0.0)
    ok = _announce(rec["name"], "scheduled", t0, end=t0 + snd)
    if not ok:
        _LINE.setdefault("stored_announce_failed", []).append(rec["name"])
    try:
        items = json.loads(Path(rec["sheet"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    out = []
    for i in items if isinstance(items, list) else []:
        j = {k: v for k, v in i.items() if k != "pts0_rel"}
        j["pts0"] = round(t0 + float(i.get("pts0_rel") or 0.0), 4)
        out.append(j)
    _stored_sheet_post(out)
    _stored_gate(rec["text"], air, air + snd, True)
    while clock() < air - MOUTH_LATENCY_MS / 1000.0:
        sleep(0.01)
    _stored_audio(rec["wav"])
    end = clock()
    _stored_gate(rec["text"], air, max(end, air + snd), False)
    _LINE.setdefault("stored_said", []).append({"line": rec["name"], "air_at": round(air, 3)})
    print("stored notice: said %s at %.3f" % (rec["name"], air), file=sys.stderr, flush=True)
    return max(end, air + snd)


def _stored_pair_only(prep, notice: dict, back: dict, need_s: float, plate: dict, recue, clock=time.time,
                      sleep=time.sleep) -> float:
    """P2: "Hang on for me." on her plate, no clip, and "Okay, thanks." timed to END at the release (the wait itself)."""
    prep._stall_asked = True
    t_call = clock()
    _LINE["stall_need_s"] = round(need_s, 3)
    lat = MOUTH_LATENCY_MS / 1000.0
    release = t_call + float(need_s)
    try:
        pl = _stall_post({"op": "plate"}) or {}
    except Exception:  # noqa: BLE001
        pl = {}
    plate_at = pl.get("lands_at") if isinstance(pl, dict) else None
    plate_at = float(plate_at) if isinstance(plate_at, (int, float)) and not isinstance(plate_at, bool) else t_call + STALL_FADE_S
    exp = release + LEAD_SILENCE_MS / 1000.0 + lat - sheet_lead_s()
    r = {} if stall_land_on() else recue({"loop_clock": dict(plate, frame=0, at=round(plate_at, 3)),
                                          "expected_t0": round(exp, 4), **_redraw_kw()})
    _note_redraw(prep, r)
    _LINE["stored_recued"] = bool((r or {}).get("recued"))
    while clock() < plate_at:
        sleep(0.01)
    heard = _play_stored(notice, clock, sleep)
    back_at = max(heard + STORED_GAP_S, release - (STORED_PAD_S + lat + float(back.get("sound_s") or 0.0)))
    while clock() < back_at:
        sleep(0.01)
    _play_stored(back, clock, sleep)                  # never the words without their close
    _LINE["stored_sequence_s"] = round(clock() - t_call, 3)
    print("stored notice: P2 (no clip) said both lines; the held piece is released", file=sys.stderr, flush=True)
    if stall_land_on():
        prep._stall_land = {"posted": False}          # (the land op) she lands on the piece's own frame
    return clock()


def _in_knees_pose(plate) -> bool:
    """(12-14, his ruling for the pose) the glass is on one of the hug-knees LOOPS: no stored spoken notice is ever said there (the product law: never a spoken
    "Hang on" before her face has filled the wait). Follows the stall's own switch CRISSA_KNEES_POSE_STALL (default on); the desk road is untouched."""
    if os.environ.get("CRISSA_KNEES_POSE_STALL", "1").strip().lower() in ("0", "off", "false", "no", ""):
        return False
    return str((plate or {}).get("key") or "").startswith("v2-knees-loop-")


def _stored_sequence(prep, need_s: float, clock=time.time, sleep=time.sleep) -> float | None:
    """notice -> stall -> back for this held piece; the time her piece may be released, or None (the S4 path goes on)."""
    if not announced_on():
        _LINE["stored_skipped"] = "announced lines are off (the slot opens a stored line from its announcement)"
        return None
    pair, why = _stored_pair()
    if pair is None:
        _LINE["stored_skipped"] = why
        return None
    notice, back = pair
    plate = _plate_clock()
    if plate is None:
        _LINE["stored_skipped"] = "the player names no loop clock"
        return None
    if _in_knees_pose(plate):
        _LINE["stored_skipped"] = "the glass is in the hug-knees pose: her pose loop is the pause, no spoken notice"
        return None
    recue = getattr(prep, "recue", None)
    pin = recue({"pin": True, **_redraw_kw()}) if callable(recue) else {}
    if not (isinstance(pin, dict) and pin.get("recuable")):
        _LINE["stored_skipped"] = str((pin or {}).get("why") or "the drawing's start cannot move")[:120]
        return None
    try:
        plan = _stall_post({"op": "plan", "need_s": round(need_s, 3)}) or {}
    except Exception as e:  # noqa: BLE001
        plan = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    pick, lands_in = _plan_pick(plan)
    try:
        frames, fps = int(plan.get("frames") or 0), float(plan.get("fps") or 24.0)
    except (TypeError, ValueError, AttributeError):
        frames, fps = 0, 24.0
    lat = MOUTH_LATENCY_MS / 1000.0
    # THE PROGRAM (candidate B's round 2: notice + stall + thanks ran 9.52 s for waits of 3.4 and 4.5 s): the LONGEST program
    # that ends within the wait + HOUSE_SPEAK_STALL_OVERRUN_S. P3 = notice + stall + thanks (its real length: the plate's fade,
    # the two lines' own sound, the stall's lands_in_s, the pads; 9.49 s by this arithmetic for round 2's lines against
    # 9.52 s measured); P2 = notice + thanks with no clip (her thanks ends at the release; only from HOUSE_SPEAK_NOTICE_MIN_S);
    # else the S4 road decides P1 (the stall alone) or P0 (a plain pause).
    n_s, b_s = float(notice.get("sound_s") or 0.0), float(back.get("sound_s") or 0.0)
    clip_s = float(lands_in) if lands_in is not None else (STALL_FADE_S + frames / fps if frames else None)
    budget = float(need_s) + p3_overrun_s()
    p3_s = (STALL_FADE_S + 2 * (STORED_PAD_S + lat) + n_s + b_s + STORED_GAP_S + clip_s) if (pick and clip_s) else None
    if p3_s is not None and p3_s <= budget:
        _program("P3", "notice + stall + thanks: %.1f s within the wait %.1f s + %.1f" % (p3_s, need_s, p3_overrun_s()))
    elif need_s >= notice_min_s():
        _program("P2", "notice + thanks, no clip: %s; the wait %.1f s is %.1f s or more"
                 % ("P3 is %.1f s, over the wait + %.1f" % (p3_s, p3_overrun_s()) if p3_s else "no stall planned",
                    need_s, notice_min_s()))
        return _stored_pair_only(prep, notice, back, need_s, plate, recue, clock, sleep)
    else:
        _LINE["stored_plan_refused" if not pick else "stored_program_skipped"] = str(
            (plan or {}).get("why") or "no pick" if not pick else "P3 is %.1f s, over the wait %.1f s + %.1f"
            % (p3_s or 0.0, need_s, p3_overrun_s()))[:120]
        recue({"unpin": True})
        return None                                   # the S4 path: P1 (the stall alone) or P0 (a plain pause)
    prep._stall_asked = True
    t_call = clock()
    _LINE["stall_need_s"] = round(need_s, 3)
    # (this process's own times: a stored line starts STORED_PAD_S after it is asked and returns when its sound is written;
    # the sink's latency counts once, in the held piece's own air time)
    notice_end = t_call + STALL_FADE_S + STORED_PAD_S + float(notice.get("sound_s") or 0.0)
    pred_lands = notice_end + STORED_GAP_S + STALL_FADE_S + frames / fps
    back_end = pred_lands + STORED_PAD_S + float(back.get("sound_s") or 0.0)
    exp = back_end + LEAD_SILENCE_MS / 1000.0 + lat - sheet_lead_s()
    # the held piece's start, fixed NOW so the card goes on drawing it: her plate loop from frame 0 at the stall's landing
    r = {} if stall_land_on() else recue({"loop_clock": dict(plate, frame=0, at=round(pred_lands, 3)),
                                          "expected_t0": round(exp, 4), **_redraw_kw()})
    _note_redraw(prep, r)
    _LINE["stored_recued"] = bool((r or {}).get("recued"))
    _LINE["stored_plan"] = {"pick": pick, "frames": frames, "lands_pred": round(pred_lands, 3), "expected_t0": round(exp, 3)}
    print("stored notice: plan %s (%d frames), the held piece re-cued to %.3f (recued=%s)"
          % (pick, frames, exp, _LINE["stored_recued"]), file=sys.stderr, flush=True)
    try:
        pl = _stall_post({"op": "plate"}) or {}
    except Exception:  # noqa: BLE001
        pl = {}
    plate_at = pl.get("lands_at") if isinstance(pl, dict) else None
    plate_at = float(plate_at) if isinstance(plate_at, (int, float)) and not isinstance(plate_at, bool) else t_call + STALL_FADE_S
    while clock() < plate_at:
        sleep(0.01)
    heard = _play_stored(notice, clock, sleep)
    while clock() < heard + STORED_GAP_S:
        sleep(0.01)
    try:
        pr = _stall_post({"op": "play", "pick": pick, "line": str(getattr(prep, "line", "") or "")}) or {}
    except Exception as e:  # noqa: BLE001
        pr = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    lands = pr.get("lands_at") if isinstance(pr, dict) and pr.get("played") else None
    ceiling = t_call + max(need_s, pred_lands - t_call) + STALL_CEIL_EXTRA_S
    if isinstance(lands, (int, float)) and not isinstance(lands, bool):
        _LINE["stall_played"], _LINE["stall_lands_at"] = pr.get("played"), round(float(lands), 3)
        _LINE["stall_lands_vs_plan_s"] = round(float(lands) - pred_lands, 3)    # the reply against our plan, not a landing
        print("stored notice: stall %s, lands %.3f (planned %.3f)" % (pr.get("played"), float(lands), pred_lands),
              file=sys.stderr, flush=True)
        lands = float(lands) if stall_follow_landing_on() else min(float(lands), ceiling)
        lands = _await_landing(lands, clock, sleep)   # (follow landing) "Okay, thanks." when she is really back
    else:
        _LINE["notice_without_stall"] = str((pr or {}).get("why") or "not played")[:120]
        print("stored notice: notice_without_stall (%s)" % _LINE["notice_without_stall"], file=sys.stderr, flush=True)
        lands = min(pred_lands, ceiling)              # a plain wait on her loop, then the back line
    while clock() < lands:
        sleep(0.01)
    _play_stored(back, clock, sleep)
    print("stored notice: back said; the held piece is released", file=sys.stderr, flush=True)
    _LINE["stored_sequence_s"] = round(clock() - t_call, 3)
    if stall_land_on():
        prep._stall_land = {"posted": False}          # (the land op) she lands on the piece's own frame
    return clock()


# INSIDE A REPLY HER FACE FILLS THE WAIT (crissa-28's builder for foreman 95, 2026-12-05; his words "She should not
# throw a hang on during a brief pause" / "did we ever get her to pause and swallow or sip when loaded?"; the 14:07:53 reading:
# a 7.3 s hold on a later page of Genesis got P2, "Hang on for me." + "Okay, thanks.", and no clip; share
# RESULT-20261205-tiles-in-ghost-read.md item d). HOUSE_SPEAK_INREPLY_SILENT_FILL=1 (default 0 = today, byte for byte; the
# player's half reads the same switch): a held piece that is NOT its reply's first is filled ONLY by her silent pause clips
# (AMENDED 14:33, his "I'd prefer it simply runs a flourish for falling behind" / "sips, tucks hair, maybe any of them is
# fine": ANY flourish of the library on her hub, the player's fill_clips; a clip whose row says fill: "speech" is never a
# pause), chained when one does not cover the wait: each clip is asked
# with {"chain": {"hold": <this piece>, "avoid": [the clips already played in this hold]}}, so the player picks a different
# one each time and its gap between stalls (HOUSE_STALL_GAP_S) does not apply inside the hold; the next is asked only when the
# one before has landed, and nothing (no land, no end) leaves a clip before its last frame: each ends on the anchor (her
# plate, frame 0). AMENDED 14:29 (his words: "Could have a toggle for spoken pause. Some may want the silent pauses alwyas.
# Maybe that is how we have it"): THE PAUSES DIAL, HOUSE_SPEAK_PAUSES=silent|spoken (the env first, else the key "pauses" in
# the Wall's prefs file, HOUSE_WALL_PREFS or <home>/house-wall-ascii.prefs.json, the file the Control Panel's slice is to
# write; else silent). SILENT: no spoken line inside a reply at any length; the chain is bounded (his 11-29 "don't just loop
# the one finger"): never the same clip twice in one hold, and no clip started past HOUSE_SPEAK_INREPLY_FILL_MAX_S (20) of
# the wait; after that she rests on her plate (her listening loop) until the pictures come, silent (logged
# inreply_fill_done). SPOKEN: today's rule inside a reply too. Before a reply's FIRST piece: today's 6 s rule either way.
# "Not the first": the piece name r<boot>-<token>-p<order> (announced lines) has a sub-piece -s2.. of one line, or an earlier
# piece of the same r<boot>-<token> was still running when this one started, or ended at most HOUSE_SPEAK_INREPLY_GAP_S (1.0)
# before (a reply's pieces follow each other within 0.1 s; a new reply starts after his words, seconds later). Each piece
# notes its start and end in <logs>/speak-reply-pieces.json (only with the switch on). AMENDED 14:41: the first clip is the
# library's FIRST-CHOICE pause clip about half the time (player: library.json roles.pause_first, weight
# roles.pause_first_weight; env HOUSE_STALL_PAUSE_FIRST / _WEIGHT win; defaults v2-stall-glance, 0.5); a second only when the
# buffer is still short at the first one's landing; never a third (INREPLY_MAX_CLIPS 2); the ready cap counts from the
# last landing. THE PAUSE LADDER (14:5x), judged once at the piece boundary on the forecast wait: under
# HOUSE_SPEAK_PAUSE_RUNG1_S (1.5) no clip; up to HOUSE_SPEAK_PAUSE_RUNG2_S (3.0) the short swallow (library role pause_short;
# empty: HOUSE_SPEAK_PAUSE_SHORT_FALLBACK loop (default) | long); longer the first-choice clip. One line per stall in
# <logs>/tiles-bench.jsonl. Logged: pauses, inreply, inreply_fill, inreply_fill_done,
# inreply_stall_log.
INREPLY_KEEP_S = 600.0


def inreply_fill_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_SPEAK_INREPLY_SILENT_FILL", "0")).strip().lower() in ("1", "true", "yes", "on")


def pauses_mode() -> str:
    """The Pauses dial: "silent" (the default) or "spoken"; the env, else the Wall's prefs file, else silent."""
    v = str(os.environ.get("HOUSE_SPEAK_PAUSES", "") or "").strip().lower()
    if v not in ("silent", "spoken"):
        try:
            f = os.environ.get("HOUSE_WALL_PREFS") or str(_crissa_home() / "house-wall-ascii.prefs.json")
            v = str((json.loads(Path(f).read_text(encoding="utf-8")) or {}).get("pauses") or "").strip().lower()
        except Exception:  # noqa: BLE001 - no file, a bad file: the default
            v = ""
    return v if v in ("silent", "spoken") else "silent"


def inreply_fill_max_s() -> float:
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_INREPLY_FILL_MAX_S", "20") or 20.0))
    except (TypeError, ValueError):
        return 20.0


def _dial_s(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.environ.get(name, str(default)) or default))
    except (TypeError, ValueError):
        return default


def pause_rung1_s() -> float:
    """(THE PAUSE LADDER, 14:5x) under this the wait gets NO clip: her loop."""
    return _dial_s("HOUSE_SPEAK_PAUSE_RUNG1_S", 1.5)


def pause_rung2_s() -> float:
    """(THE PAUSE LADDER) from rung 1 up to this: the short swallow clip (library role pause_short); longer: rung 3."""
    return _dial_s("HOUSE_SPEAK_PAUSE_RUNG2_S", 3.0)


def pause_short_fallback() -> str:
    """(THE PAUSE LADDER) rung 2 with no pause_short clip in the library: "loop" (rung 1: no clip; the default, from his
    week of waits: 12 of 187 later-piece waits fell in 1.5-3 s, mean 2.35 s; rung 3's 4.1 s glance would add 2.25 s each and
    the 9.3 s bow 7.45 s, the loop adds nothing) or "long" (rung 3)."""
    v = str(os.environ.get("HOUSE_SPEAK_PAUSE_SHORT_FALLBACK", "loop") or "loop").strip().lower()
    return v if v in ("loop", "long") else "loop"


CHUNK_S = 1.12                 # one drawn chunk of her pictures (the log counts chunks in hand)


def inreply_gap_s() -> float:
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_INREPLY_GAP_S", "1.0") or 1.0))
    except (TypeError, ValueError):
        return 1.0


def _reply_pieces_path() -> Path:
    return LINE_LOG.parent / "speak-reply-pieces.json"


def _piece_parts(name) -> tuple | None:
    """r<boot>-<token>-p<order>[-r][-s<n>] -> (turn, order, sub); None when it is not a piece name."""
    name = str(name or "")
    if "-p" not in name:
        return None
    turn, _, rest = name.rpartition("-p")
    order_s, _, sub_s = rest.partition("-s")
    order_s = order_s.split("-")[0]
    sub_s = sub_s.split("-")[0]
    if not turn or not order_s.isdigit():
        return None
    return turn, int(order_s), int(sub_s) if sub_s.isdigit() else 1


def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def reply_piece_note(phase: str, name=None, now=None, pid=None, path=None) -> None:
    """(INREPLY) this piece's start or end in the small record the next piece reads. Never raises."""
    if not inreply_fill_on() and not relief_valve_on():
        return
    name = _FH_NAME.get("name") if name is None else name
    if not _piece_parts(name):
        return
    now = time.time() if now is None else float(now)
    f = _reply_pieces_path() if path is None else Path(path)
    try:
        import fcntl  # noqa: PLC0415
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(str(f) + ".lock", "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                rows = json.loads(f.read_text(encoding="utf-8"))
                rows = rows if isinstance(rows, list) else []
            except (OSError, ValueError):
                rows = []
            rows = [r for r in rows if isinstance(r, dict) and now - float(r.get("started") or 0) < INREPLY_KEEP_S]
            row = next((r for r in rows if r.get("name") == name and r.get("pid") == (pid or os.getpid())), None)
            if phase == "start" or row is None:
                row = {"name": name, "pid": int(pid or os.getpid()), "started": round(now, 3), "ended": None}
                rows.append(row)
            if phase == "end":
                row["ended"] = round(now, 3)
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(json.dumps(rows[-24:]), encoding="utf-8")
            os.replace(tmp, f)
    except Exception:  # noqa: BLE001 - a record never costs her a line
        pass


def inreply_why(name=None, started=None, path=None, alive=None) -> tuple:
    """(True, why) when this piece is not its reply's first (see above), else (False, why)."""
    name = _FH_NAME.get("name") if name is None else name
    me = _piece_parts(name)
    if not me:
        return False, "no piece name (announced lines off?)"
    turn, order, sub = me
    if sub >= 2:
        return True, "part %d of one piece" % sub
    started = float(_LINE.get("t_process") or time.time()) if started is None else float(started)
    alive = _pid_alive if alive is None else alive
    try:
        rows = json.loads((_reply_pieces_path() if path is None else Path(path)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rows = []
    gap = inreply_gap_s()
    for r in rows if isinstance(rows, list) else []:
        p = _piece_parts(r.get("name")) if isinstance(r, dict) else None
        if not p or p[0] != turn or p[1] >= order:
            continue
        ended = r.get("ended")
        if ended is None:
            if started - float(r.get("started") or 0) < INREPLY_KEEP_S and alive(r.get("pid")):
                return True, "%s was still running when this piece started" % r.get("name")
            continue
        if float(ended) >= started - gap:
            return True, "%s ended %.2f s before this piece started" % (r.get("name"), started - float(ended))
    return False, "no earlier piece of this reply within %.1f s" % gap


def _inreply(prep) -> bool:
    """True = this later piece's wait is the silent fill's (the dial on silent); a first piece, or spoken: today's road."""
    got = getattr(prep, "_inreply", None)
    if got is None:
        got, why = inreply_why()
        _LINE["inreply"] = why[:120] if got else "first piece: " + why[:100]
        if got:
            _LINE["pauses"] = pauses_mode()
            got = _LINE["pauses"] == "silent"
        prep._inreply = got
    return bool(got)


INREPLY_MAX_CLIPS = 2           # (14:41, his "Maybe cap those at two in a row")


def _fill_base(prep, t0: float) -> float:
    """(INREPLY) the ready cap counts from the last clip's landing (a clip's own length is not the drawing's lateness)."""
    f = getattr(prep, "_fill", None)
    if f and (f.get("valve") or {}).get("first_piece"):
        return float(t0)                      # (12-14) a first piece's pause and the first-piece hold do not add up: the cap counts from its open
    return max(float(t0), float(f.get("landed_at") or t0)) if f else float(t0)


def _fill_holds(prep, now: float) -> bool:
    """(INREPLY) a clip is on the glass: nothing releases her sound or leaves it before its last frame."""
    f = getattr(prep, "_fill", None)
    return bool(f and f.get("lands") is not None and now < float(f["lands"]))


# (b30 SENTENCE START CLIP, his 12-15 / 12-19: "five different time buy clips ... look ahead and predict when shortfalls ... run up
# to three in a row", "even tiles look better than freeze face", "difficult starting sentence again") A held piece whose pictures
# are not in hand sits on her listening film: after its first clip ended (the player picks ONE clip for the forecast; the real wait
# ran 1.4-2.0 s past it, 12:28-12:31 r98700-0-p1, 1-p3, 8-p1, 8-p2), or because the forecast was under the in-reply rung-1 mark
# (r98700-7-p2: forecast 1.35 s, real 2.97 s). THIS TICK is the late safety: once the stare on the bare film is HOUSE_SPEAK_SS_STARE_S
# (0.8) with the forecast still saying HOUSE_SPEAK_SS_LEFT_MIN_S (1.0) or more to go, or the service reports hold_over_cap_s (its
# hold is past its cap with no chunk), ONE more silent clip is chained (the in-reply chain's ask), up to the Look up mode's limit
# (lib/defence_order: Smooth 3, Fast 1, busy 1) counting every clip this piece had. It runs only before the voice is released (the
# piece is held), so never mid-sentence. The in-reply tick and the relief valve keep their own clips: this acts only when they are
# done or have none. HOUSE_SPEAK_SENTENCE_START_CLIP=0: today exactly. Logged: ss_clips, ss_why.
def sentence_start_clip_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_SENTENCE_START_CLIP", "1").strip().lower() not in ("0", "false", "no", "off", "")


def _ss_float(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.environ.get(name, "") or default))
    except (TypeError, ValueError):
        return default


def _ss_limit() -> int:
    """How many catch-up clips in a row the Look up mode allows (lib/defence_order); the in-reply cap when the ladder is off."""
    try:
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        import defence_order as _do  # noqa: PLC0415
        if not _do.on():
            return INREPLY_MAX_CLIPS
        return int(_do.pause_max(_do.mode_now(), busy=bool(_do.jobs_busy())))
    except Exception:  # noqa: BLE001
        return INREPLY_MAX_CLIPS


def _sentence_start_tick(prep, t0: float, got: float, need: float, clock=time.time, sleep=time.sleep) -> bool:
    """(b30 SENTENCE START CLIP) one poll. True = a clip was asked and played. Never raises, never touches her voice."""
    try:
        if pauses_mode() != "silent" or not stall_land_on():
            return False
        f = getattr(prep, "_fill", None)
        if f is None and not getattr(prep, "_stall_asked", False):
            return False                            # the first ask (the stall, the valve, the in-reply tick) is not made yet
        if f is not None and not f.get("ss"):
            v = f.get("valve")
            if v is None:
                if not f.get("skip"):
                    return False                    # the in-reply tick still owns this wait
            elif v.get("act") != "loop" and not f.get("valve_done"):
                return False                        # the valve's hold is still on
        st = getattr(prep, "_ss", None)
        if st is None:
            st = prep._ss = {"next_try": 0.0, "done": None}
        now = clock()
        sl = getattr(prep, "_stall_land", None) or {}
        if f is not None and f.get("lands") is not None and now < float(f["lands"]):
            return False                            # a clip in flight runs to its last frame
        if sl.get("posted") or (sl.get("clip_lands") and now < float(sl["clip_lands"])) or st["done"] or now < st["next_try"]:
            return False
        played = list((f or {}).get("played") or [])
        stall_clip = _LINE.get("stall_played") if sl else None
        if stall_clip and not (f or {}).get("ss"):
            played.append(str(stall_clip))      # (an own fill already carries it)
        limit = _ss_limit()
        if len(played) >= limit:
            st["done"] = _LINE["ss_why"] = "%d clips in a row is the mode's limit: no more" % limit
            return False
        if now - t0 >= inreply_fill_max_s():        # the fill's own time cap holds here too (12-05: no clip started past it)
            st["done"] = _LINE["ss_why"] = "no clip started past %.0f s of the hold (the cap)" % inreply_fill_max_s()
            return False
        over = float(getattr(prep, "hold_over_cap_s", 0.0) or 0.0)
        left = _land_forecast(prep)
        ends = [t0]
        if f is not None and f.get("landed_at"):
            ends.append(float(f["landed_at"]))
        if sl.get("clip_lands"):
            ends.append(float(sl["clip_lands"]))
        stare = now - max(ends)
        if not (over > 0.0 or (stare >= _ss_float("HOUSE_SPEAK_SS_STARE_S", 0.8) and left is not None
                               and left >= _ss_float("HOUSE_SPEAK_SS_LEFT_MIN_S", 1.0))):
            return False
        if f is None:
            f = prep._fill = {"played": list(played), "clips": [], "lands": None, "landed_at": None, "next_try": 0.0,
                              "pinned": True, "skip": None, "t0": now, "need_s": round(float(left or 0.0), 3),
                              "got_before": round(float(got), 3), "second_why": None, "rung": "ss", "fallback": None, "ss": True}
            prep._stall_asked = True
        n = len(played)
        line = str(getattr(prep, "line", "") or "")
        body = {"need_s": round(max(float(left if left is not None else 0.0), stall_min_s()), 3), "line": line,
                "chain": {"hold": line, "avoid": list(played), "n": n + 1, "context": "paused", "rung": "long"}}
        try:
            d = _stall_post(body) or {}
        except Exception as e:  # noqa: BLE001
            d = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
        lands = d.get("lands_at") if isinstance(d, dict) and d.get("played") else None
        if not isinstance(lands, (int, float)) or isinstance(lands, bool) or lands <= 0:
            st["next_try"] = now + STALL_RETRY_S
            st["refused"] = int(st.get("refused") or 0) + 1
            _LINE["ss_why"] = ("refused x%d: %s" % (st["refused"], str((d or {}).get("why") or "not played")[:100]))
            if st["refused"] >= 4 or "every pause clip" in str((d or {}).get("why") or ""):
                st["done"] = _LINE["ss_why"]
            return False
        f["lands"] = float(lands)
        f["played"].append(str(d.get("played")))
        f["clips"].append({"clip": str(d.get("played")), "len_s": round(float(lands) - now, 3), "at": round(now, 3),
                           "lands_at": round(float(lands), 3), "first_choice": bool(d.get("first_choice"))})
        _LINE["ss_clips"] = f["clips"]
        _LINE["ss_why"] = "%s: a %.1f s stare, forecast left %s, hold_over_cap %.1f s" % (
            d.get("played"), stare, "%.1f s" % left if left is not None else "none", over)
        _program("P1", "sentence start: silent clip %d (%s) over a stare of %.1f s" % (n + 1, d.get("played"), stare))
        if d.get("way_down"):
            _way_down_recue(prep, d, clock)
        else:
            _follow_glass(prep, float(lands), d.get("key"), clock, "a sentence-start clip runs to its anchor (%s)" % d.get("played"),
                          late_s=0.0, said=bool(d.get("follow_glass")))
        print("drawn head: sentence start, silent clip %s, back on the anchor at %.3f" % (d.get("played"), float(lands)),
              file=sys.stderr, flush=True)
        return True
    except Exception:  # noqa: BLE001 - a fault here never costs her a line
        return False


def _inreply_tick(prep, t0: float, got: float = 0.0, need: float = 0.0, clock=time.time, sleep=time.sleep) -> None:
    """(INREPLY) one poll of a later piece's wait. AMENDED 14:41 (his words: "a pause clip that she simply from neutral anchor
    looks down and up ... could be the 50% pause clip as it looks like a swallow ... then if needed more time run any other
    from its anchor chain them until buffer clears ... chain two but only if that is needed ... Maybe cap those at two in a
    row"): the FIRST clip is asked at once (the player picks the library's first-choice pause clip about half the time); a
    SECOND only when that one has landed and the pictures in hand (got) are still under what this piece needs; never a
    third. Never a land or an end: each clip is left at its last frame, on the anchor."""
    f = getattr(prep, "_fill", None)
    now = clock()
    if f is None:
        f = prep._fill = {"played": [], "clips": [], "lands": None, "landed_at": None, "next_try": 0.0, "pinned": False,
                          "skip": None, "t0": now, "need_s": round(float(_land_forecast(prep) or 0.0), 3),
                          "got_before": round(float(got), 3), "second_why": None, "rung": None, "fallback": None}
        prep._stall_asked = True                      # no spoken program and no other stall for this piece
    if f["lands"] is not None:
        if now < f["lands"]:
            return                                    # a clip in flight runs to its last frame
        f["landed_at"], f["lands"] = f["lands"], None     # back on the anchor
    if f["skip"] or now < f["next_try"]:
        return
    n = len(f["played"])
    if n >= INREPLY_MAX_CLIPS:
        f["skip"] = _LINE["inreply_fill_done"] = ("two clips in a row: no third; the piece waits for its pictures by the "
                                                  "ready cap from the last landing, as any held piece")
        return
    if now - t0 >= inreply_fill_max_s():
        f["skip"] = _LINE["inreply_fill_done"] = ("the %.0f s cap: no new clip, her plate for the rest of the wait"
                                                  % inreply_fill_max_s())
        return
    left = _land_forecast(prep)
    if n == 0:
        # THE PAUSE LADDER (his words 14:5x: "how short *can* the pause be for maximal benefit" / "maybe we are needing only
        # a swallow at nearest period" / "or revert to loop for the second"), judged once, at this piece boundary
        if f["rung"] is None:
            w = float(left or 0.0)
            f["rung"] = 1 if w < pause_rung1_s() else (2 if w < pause_rung2_s() else 3)
        if f["rung"] == 1:
            f["skip"] = _LINE["inreply_fill_done"] = "rung 1: a %.2f s wait: no clip, her loop" % float(left or 0.0)
            return
    if n == 1:
        if got + 1e-6 >= need:
            return                                    # the buffer cleared: no second clip (the loop releases her)
        f["second_why"] = "pictures in hand %.2f s < %.2f s needed after the first clip (forecast %s)" % (
            got, need, "%.2f s" % left if left is not None else "none")
    line = str(getattr(prep, "line", "") or "")
    land = stall_land_on()
    recue = getattr(prep, "recue", None)
    if not land and not f["pinned"]:
        try:
            pin = recue({"pin": True, **_redraw_kw()}) if callable(recue) else {}
        except Exception:  # noqa: BLE001
            pin = {}
        if not (isinstance(pin, dict) and pin.get("recuable")):
            f["skip"] = str((pin or {}).get("why") or "the drawing's start cannot move")[:120]
            _LINE["inreply_fill_skipped"] = f["skip"]
            return
        f["pinned"] = True
    body = {"need_s": round(max(float(left or 0.0), stall_min_s()), 3), "line": line,
            "chain": {"hold": line, "avoid": list(f["played"]), "n": n + 1, "context": "paused",
                      "rung": "short" if (n == 0 and f["rung"] == 2) else "long"}}
    try:
        d = _stall_post(body) or {}
    except Exception as e:  # noqa: BLE001 - the player's trouble never touches her voice
        d = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    lands = d.get("lands_at") if isinstance(d, dict) and d.get("played") else None
    if not isinstance(lands, (int, float)) or isinstance(lands, bool) or lands <= 0:
        if n == 0 and f["rung"] == 2 and "no pause_short clip" in str((d or {}).get("why") or ""):
            f["fallback"] = pause_short_fallback()     # (THE PAUSE LADDER) the empty role: rung 1 or rung 3, by the dial
            if f["fallback"] == "long":
                f["rung"] = 3
            else:
                f["rung"] = 1
                f["skip"] = _LINE["inreply_fill_done"] = "rung 2 with no pause_short clip: her loop (fallback loop)"
            return
        if "every pause clip" in str((d or {}).get("why") or ""):
            f["skip"] = _LINE["inreply_fill_done"] = str(d.get("why"))[:120] + ": her plate for the rest of the wait"
            return
        f["next_try"] = now + STALL_RETRY_S
        f["refused"] = int(f.get("refused") or 0) + 1
        _LINE["inreply_fill_refused"] = {"n": f["refused"], "why": str((d or {}).get("why") or "not played")[:120]}
        return
    f["lands"] = float(lands)
    f["played"].append(str(d.get("played")))
    f["clips"].append({"clip": str(d.get("played")), "len_s": round(float(lands) - now, 3), "at": round(now, 3),
                       "lands_at": round(float(lands), 3), "first_choice": bool(d.get("first_choice"))})
    _LINE["inreply_fill"] = f["clips"]
    _program("P1", "inside a reply: silent clip %d (%s) for a %.1f s wait" % (n + 1, d.get("played"), float(left or 0.0)))
    if d.get("way_down"):
        _way_down_recue(prep, d, clock)               # (12-16) her way down in the pose: the piece is drawn again for the desk
    elif land:
        # (HOUSE_STALL_START_FOLLOWS_GLASS) a fill clip runs to its anchor: the drawing starts there, if it is in hand by
        # then (a redraw past the landing would chain a second clip)
        _follow_glass(prep, float(lands), d.get("key"), clock, "a fill clip runs to its anchor (%s)" % d.get("played"),
                      late_s=0.0, said=bool(d.get("follow_glass")))
    if not land and not d.get("way_down"):
        plate = _plate_clock()
        if plate is not None:
            if isinstance(d.get("key"), str) and d.get("key"):
                plate["key"] = d["key"]
            plate.update(frame=0, at=round(float(lands), 3))
            exp = float(lands) + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0 - sheet_lead_s()
            r = recue({"loop_clock": plate, "expected_t0": round(exp, 4), **_redraw_kw()}) if callable(recue) else {}
            _note_redraw(prep, r)
    print("drawn head: inside a reply, silent clip %s, back on the anchor at %.3f" % (d.get("played"), float(lands)),
          file=sys.stderr, flush=True)


def _stall_log_path() -> Path:
    return LINE_LOG.parent / "tiles-bench.jsonl"


def _inreply_log(prep, got_after: float, clock=time.time) -> None:
    """(INREPLY) ONE line per stall in the stall log the tiles bench reads (share DESIGN-20261205-tiles-off-the-bench.md
    section 6: ev, t, line, reply, need_s; the bench's own state fields are the player's): the clip(s) and their lengths,
    the buffer gained (pictures in hand before / after), whether a second clip was chained and why. Never raises."""
    f = getattr(prep, "_fill", None)
    if not f:
        return
    line = str(getattr(prep, "line", "") or "")
    parts = _piece_parts(line)
    rec = {"ev": "stall", "t": round(clock(), 3), "line": line, "reply": parts[0] if parts else None, "by": "house-speak",
           "fill": "silent", "need_s": f["need_s"], "wait_s": round(clock() - float(f["t0"]), 3), "rung": f["rung"],
           "fallback": f["fallback"], "chunks_before": round(float(f["got_before"]) / CHUNK_S, 2),
           "chunks_after": round(float(got_after) / CHUNK_S, 2),
           "clips": [{"clip": c["clip"], "len_s": c["len_s"], "first_choice": c["first_choice"]} for c in f["clips"]],
           "buffer_before_s": f["got_before"], "buffer_after_s": round(float(got_after), 3),
           "buffer_gained_s": round(float(got_after) - float(f["got_before"]), 3),
           "second": len(f["clips"]) >= 2, "second_why": f["second_why"] if len(f["clips"]) >= 2 else None,
           "done": f.get("skip")}
    if f.get("valve"):
        try:
            rec.update(_rv().log_fields(f["valve"]), planned=f["valve"].get("act") == "hold",
                       decoder=f["valve"].get("decoder"), hold_done=f.get("valve_done"), refused=f.get("refused"))
        except Exception:  # noqa: BLE001
            rec["by"] = "valve"
    _LINE["inreply_stall_log"] = rec
    try:
        p = _stall_log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _inreply_release(prep, clock=time.time, sleep=time.sleep) -> str:
    """(INREPLY) the pictures are in hand (or the cap): a clip in flight first runs to the anchor; then, with the land op,
    she leaves her plate for the piece's own start frame as with any stall. Returns a note for drawn_wait_why."""
    f = getattr(prep, "_fill", None)
    if not f:
        return ""
    if f["lands"] is not None:
        _await_landing(f["lands"], clock, sleep)
        f["landed_at"], f["lands"] = f["lands"], None
    try:
        got_after = float(prep.shown_s())
    except Exception:  # noqa: BLE001
        got_after = 0.0
    _inreply_log(prep, got_after, clock)
    if not f["played"] and not f.get("valve"):
        return "; inside a reply, no clip played (her plate)"
    if f.get("valve") and f["valve"].get("act") == "loop":
        return "; the relief valve's loop (%s): no clip" % (f.get("valve_done") or "released")
    if stall_land_on() and not (getattr(prep, "_stall_land", None) or {}).get("posted"):
        prep._stall_land = {"posted": False}
    if f.get("valve"):
        return "; the relief valve's %s (%s) ran to the anchor" % (f["valve"].get("act"), f.get("valve_done") or "released")
    return "; inside a reply, %d silent clip(s) ran to the anchor" % len(f["played"])


# THE RELIEF VALVE, PHASE 1 (build 26, 2026-12-05; share DESIGN-20261205-relief-valve.md and
# its 16:xx block; lib/relief_valve.py holds the arithmetic and the one decision). HOUSE_RELIEF_VALVE=1 (default 0 = today,
# byte for byte; the drawing service's and the player's halves read the same switch). At a later piece's OPEN (the only
# place a pause can be taken: a piece on the air is one stream of her voice) the valve reads the runway: the pictures in
# hand, the drawing's forecast rate for the decoder that will draw the piece (the service's /line/state "valve"), and the
# speech ahead. A known text (a reading from a source: the bridge's record relief-valve-known.json, written with
# EAR_BRIDGE_READ_SOURCE) is PREDICTED to its next paragraph end; a brain-written one is forecast one piece ahead and
# otherwise reacts. The decision (lib/relief_valve.decide): at a paragraph or chapter end the PLAIN HOLD at the anchor
# (HOUSE_RELIEF_VALVE_HOLD_KEY, v2-pause-hold; never water, a cough or a prop), for exactly the time the next paragraph
# needs (never rounded to a clip: the hold is left by the land at the moment the bank is back over the floor; a hold
# longer than the clip repeats it, HOUSE_RELIEF_VALVE_LONG repeat | loop), capped at HOUSE_RELIEF_VALVE_MAX_S; else
# nothing while the next paragraph end is in reach; else at the nearest period, then comma, then anywhere: an ACTION clip
# (the in-reply chain's pick, never the hold clip) when the shortfall was reacted to, the hold again on a known text.
# Spacing: a REACTED pause at most one per HOUSE_RELIEF_VALVE_SPACING_S (the tiles bench's window, 180 s); a known text's
# predicted holds are planned and exempt. One line per pause in <logs>/tiles-bench.jsonl (by "valve", at, how). Logged in
# the line log: relief_valve. Needs the land op (HOUSE_SPEAK_STALL_LAND): without it no valve pause (exact time needs it).
def first_piece_fight_on() -> bool:
    """(12-14, his: 'we just got there too fast', HOUSE_RELIEF_VALVE_FIRST_PIECE, default 1; 0 = today) on a MEASURED load the valve decides for a reply's first
    piece too: a pause clip sized to the need (capped as for a later piece), the land leaving it onto the frame the piece was drawn for, THEN the line."""
    return os.environ.get("HOUSE_RELIEF_VALVE_FIRST_PIECE", "1").strip().lower() not in ("0", "false", "no", "off")


def quiet_probe_on() -> bool:
    """(b32, HOUSE_RELIEF_VALVE_QUIET_PROBE, default 1; 0 = today) when brain_reqs == 0 and not writing, wait for 1 real chunk of this piece before declining to tiles on stale recent_rho."""
    return os.environ.get("HOUSE_RELIEF_VALVE_QUIET_PROBE", "1").strip().lower() not in ("0", "false", "no", "off")


def quiet_probe_max_s() -> float:
    """(b32, HOUSE_RELIEF_VALVE_QUIET_PROBE_S, default 2.5) max seconds to wait for 1 real chunk during a quiet-card probe."""
    try:
        return max(0.0, float(os.environ.get("HOUSE_RELIEF_VALVE_QUIET_PROBE_S", "2.5")))
    except (TypeError, ValueError):
        return 2.5


def _valve_own_chunks(prep, vs) -> int:
    if isinstance(vs, dict) and "own_chunks" in vs and isinstance(vs.get("own_chunks"), int) and not isinstance(vs.get("own_chunks"), bool):
        return max(0, int(vs["own_chunks"]))
    return int(float(getattr(prep, "drawn_total", 0.0) or 0.0) / CHUNK_S + 1e-6)


def _valve_brain_idle(vs) -> bool:
    return (isinstance(vs, dict) and isinstance(vs.get("brain_reqs"), int) and not isinstance(vs.get("brain_reqs"), bool)
            and vs.get("brain_reqs") == 0 and not vs.get("writing"))


def relief_valve_on() -> bool:
    return os.environ.get("HOUSE_RELIEF_VALVE", "0").strip().lower() in ("1", "true", "yes", "on")


def _rv():
    lib = Path(__file__).resolve().parent.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    import relief_valve  # noqa: PLC0415
    return relief_valve


VALVE_KNOWN_MAX_AGE_S = 900.0


def _valve_known_path() -> Path:
    return LINE_LOG.parent / "relief-valve-known.json"


def _valve_state_path() -> Path:
    return LINE_LOG.parent / "relief-valve-state.json"


def _valve_known(name=None, now=None, path=None) -> tuple:
    """(text, True) for this piece's reply when the bridge recorded a known text for it (same r<boot>-<token>, or no name
    and fresh), else (None, False)."""
    now = time.time() if now is None else float(now)
    try:
        rec = json.loads((_valve_known_path() if path is None else Path(path)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, False
    if not isinstance(rec, dict) or not rec.get("text") or now - float(rec.get("t") or 0) > VALVE_KNOWN_MAX_AGE_S:
        return None, False
    name = _FH_NAME.get("name") if name is None else name
    me = _piece_parts(name)
    if me and rec.get("turn") and str(rec["turn"]) != me[0]:
        return None, False
    return str(rec["text"]), bool(rec.get("known", True))


def _valve_load_path() -> Path:
    return LINE_LOG.parent / "relief-valve-load.json"


def _valve_load_note(vs, piece: str, now: float, path=None) -> None:
    """(b26 PERIODS UNDER LOAD, HOUSE_RELIEF_VALVE_SHARE > 0) the bridge cuts a loaded reading into sentence-sized pieces, so it
    must know the valve reads load: at every piece's open this writes {t, loaded, until}; `until` = this piece's own time (it may
    sit whole on the tiles for 40 s) plus the stand rule (20 s), so the cut for the piece AFTER it still sees the load. A quiet
    open writes loaded false (the very next cut is large again). Never raises."""
    try:
        rv = _rv()
        if rv.share_dial() <= 0.0 or not isinstance(vs, dict):
            return
        loaded = rv.loaded_now(float(vs.get("rho_quiet") or 1.0), vs.get("recent_rho"))
        until = now + (rv.speech_s(len(piece)) + rv.load_stand_s() if loaded else 0.0)
        p = _valve_load_path() if path is None else Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"t": round(now, 3), "loaded": bool(loaded), "until": round(until, 3)}), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:  # noqa: BLE001 - the signal never costs a line
        pass


def _valve_last(path=None) -> float | None:
    try:
        d = json.loads((_valve_state_path() if path is None else Path(path)).read_text(encoding="utf-8"))
        return float(d.get("last_reacted_at")) if d.get("last_reacted_at") is not None else None
    except (OSError, ValueError, TypeError):
        return None


def _valve_note(d: dict, now: float, path=None) -> None:
    if d.get("how") != "reacted":
        return
    p = _valve_state_path() if path is None else Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"last_reacted_at": round(now, 3), "line": d.get("line")}), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


PAUSE_ACTS = ("hold", "clip", "loop")       # (b30) the valve's catch-up pause clips: what the ladder's row counts


def _pause_row_path() -> Path:
    return LINE_LOG.parent / "relief-valve-pause-row.json"


def _pause_row_read(path=None, now=None) -> int:
    """(b30 ladder by mode) catch-up pause clips in a row, kept in a file (house-speak runs once per line). A row older than
    CRISSA_LADDER_ROW_FRESH_S (default 120 s, no piece since) is a new start: 0."""
    now = time.time() if now is None else float(now)
    try:
        fresh = float(os.environ.get("CRISSA_LADDER_ROW_FRESH_S", "120") or 120)
    except ValueError:
        fresh = 120.0
    try:
        d = json.loads((_pause_row_path() if path is None else Path(path)).read_text(encoding="utf-8"))
        return int(d.get("n") or 0) if now - float(d.get("t") or 0) <= fresh else 0
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def _pause_row_write(n: int, path=None, now=None) -> None:
    p = _pause_row_path() if path is None else Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"n": int(n), "t": round(time.time() if now is None else float(now), 3)}), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def _ladder_limit(d: dict, vs=None, path=None, now=None) -> dict:
    """(b30, his 12-16 14:35-14:43, lib/defence_order.py; CRISSA_LADDER_BY_MODE, default 1; 0 = as merged) ONE ladder for both modes:
    catch-up pause clip -> stitch hold -> size steps -> tiles. The Look up row only sets how many catch-up pause clips may come IN A ROW
    (Smooth 3, Fast 1; busy with tasks 1 in either mode). Past the limit this piece takes no pause clip (act none, skip 'ladder_limit'):
    the player's stitch hold and the service's size steps still act, then tiles. The row grows by each piece given a pause clip and
    resets when a piece needed none (the valve found it on time); a piece sent to the tiles or skipped by the limit leaves it as it is.
    Never raises."""
    try:
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        import defence_order as _do  # noqa: PLC0415
        if not _do.on() or not isinstance(d, dict) or d.get("defer"):
            return d
        act = str(d.get("act") or "none")
        row = _pause_row_read(path, now)
        if act in PAUSE_ACTS:
            mode = _do.mode_now()
            reqs = vs.get("brain_reqs") if isinstance(vs, dict) else None
            busy = bool(_do.jobs_busy() or (reqs is not None and _do.brain_other(reqs)))
            if not _do.pause_allowed(mode, busy, row):
                return dict(d, act="none", skip="ladder_limit", was=act, pauses_in_row=row, ladder_mode=mode, ladder_busy=busy,
                            why="%d catch-up pause clips in a row is the %s limit%s: no pause clip now (then the hold, a size step, the tiles)"
                            % (row, mode.capitalize(), " (busy with tasks)" if busy else ""))
            _pause_row_write(row + 1, path, now)
            return dict(d, pauses_in_row=row + 1, ladder_mode=mode, ladder_busy=busy)
        if act == "none" and not d.get("skip"):
            if row:
                _pause_row_write(0, path, now)            # on time: the row starts again
            return dict(d, pauses_in_row=0) if row else d
        return d
    except Exception:  # noqa: BLE001 - the limit never costs her a line
        return d


def _valve_plan(prep, got: float, clock=time.time, text=None, known_rec=None) -> dict:
    """(RELIEF VALVE) the one decision for this piece, once, at its first poll. Never raises: trouble = no pause."""
    d = getattr(prep, "_valve", None)
    if d is not None:
        return d
    if _LINE.get("bare_wake") and fast_wake_ack_on():
        d = {"act": "none", "why": "bare wake ack skips relief valve hold"}
        _LINE["relief_valve"] = d
        prep._valve = d
        return d
    d = {"act": "none"}
    quiet_probe_rho = None
    now = clock()
    vs = getattr(prep, "valve_state", None)
    try:
        rv = _rv()
        later, why_first = inreply_why()
        piece = str(_PIECE_TEXT.get("text") or "") if text is None else str(text)
        if getattr(prep, "_valve_first", None) is None:
            prep._valve_first = now
            _valve_load_note(vs, piece, now)             # (b26 periods under load) the bridge's cut reads this
        if (isinstance(vs, dict) and rv.share_dial() > 0.0 and getattr(prep, "in_hand", True) is False
                and rv.loaded_now(float(vs.get("rho_quiet") or 1.0), vs.get("recent_rho"))
                and now - float(prep._valve_first) < rv.load_defer_s()):
            # (b26 TRUE OPEN) under load the hold is sized with the bank in hand at the open: the line is not promoted yet
            # (shown 0.0 here is not the bank), so no decision and nothing cached; asked again at the next poll
            return {"act": "none", "defer": True, "why": "the line is not in hand yet (the bank is counted at the true open)"}
        if getattr(prep, "_valve_quiet_probe", False) and isinstance(vs, dict):
            n_own = _valve_own_chunks(prep, vs)
            rec = [float(x) for x in (vs.get("recent_rho") or []) if x]
            if n_own >= 1 and rec:
                own = rec[-min(n_own, len(rec)):]
                vs = dict(vs, recent_rho=own)
                quiet_probe_rho = round(sorted(own)[len(own) // 2], 3)
        sip_est = 0.0
        if (not later and rv.sip_on() and isinstance(vs, dict) and stall_land_on() and piece.strip()
                and not _in_knees_pose(_plate_clock())):
            sip_est = len(piece) / EST_CHARS_PER_S      # (12-15) a reading's first piece at the desk: the sip before it (the pose has its own long-piece floor)
            if sip_est < rv.sip_dials()[1]:
                sip_est = 0.0
        first_fights = False
        if not later and first_piece_fight_on() and isinstance(vs, dict) and stall_land_on():
            rq = float(vs.get("rho_quiet") or 1.0)
            if rv.loaded_now(rq, vs.get("recent_rho")):
                first_fights = True                                      # the card was already loaded before this line
            elif not sip_est:
                # (12-14, his 15:53 line: the load BEGINS with this piece) the evidence is the piece's OWN chunks, read against the quiet time of the
                # decoder that drew each (the service's recent_rho, newest last: the chunk just drawn is this piece's). The same 10 % line. The decision
                # waits for the first chunk (nothing is cached before it exists).
                n_own = _valve_own_chunks(prep, vs)
                rec = [float(x) for x in (vs.get("recent_rho") or []) if x]
                if n_own < 1 or not rec:
                    d["why"] = "the reply's first piece keeps its own guards (" + why_first[:80] + ")"
                    _LINE["relief_valve"] = {"act": "none", "why": d["why"]}
                    return dict(d, defer=True)                           # not cached: asked again at the next poll
                own = rec[-min(n_own, len(rec)):]
                if rv.loaded_now(rq, own):
                    first_fights = True
                    vs = dict(vs, recent_rho=own)
                    prep.valve_state = vs
                    d["own_first_rho"] = round(sorted(own)[len(own) // 2], 3)
        if first_fights:
            d["first_piece"] = True        # (12-14) a loaded card: the reply's first piece gets the later piece's fight (the land leaves the hold onto the frame it was drawn for)
        if not later and not first_fights and not sip_est:
            d["why"] = "the reply's first piece keeps its own guards (" + why_first[:80] + ")"
        elif not isinstance(vs, dict):
            d["why"] = "the drawing service gives no valve state (its switch is off)"
        elif not stall_land_on():
            d["why"] = "the land op is off: a hold cannot end at its exact time"
        elif not piece.strip():
            d["why"] = "no text for this piece"
        else:
            ktext, known = _valve_known(now=now) if known_rec is None else known_rec
            pts = rv.points_for(piece, ktext, known=bool(ktext) and known)
            known = bool(ktext) and known and pts["located"]
            speech = float(pts["points"][1]["t"]) if len(pts["points"]) > 1 else float(pts["piece_s"])
            shown0 = float(got)
            loaded_ = rv.loaded_now(float(vs.get("rho_quiet") or 1.0), vs.get("recent_rho"))
            if loaded_ and rv.share_dial() > 0.0:
                got = max(float(got), float(getattr(prep, "drawn_bank", 0.0) or 0.0))     # (V4) the pictures drawn
            rho, rho_why = rv.forecast_rho(float(vs.get("rho_quiet") or 1.0), vs.get("recent_rho"),
                                           writing=bool(vs.get("writing")) and not known, speech=speech)
            cap = max(0.0, float(vs.get("cap_bank_s") or 10.0) - CHUNK_S * 0.5)
            d0 = {"first_piece": bool(d.get("first_piece")), "own_first_rho": d.get("own_first_rho")}
            d = None
            if sip_est and not loaded_:
                d = rv.decide_sip(sip_est, float(got))
                if d.get("act") == "none":
                    d["why"] = "the reply's first piece keeps its own guards (" + str(d.get("why"))[:80] + ")"
            if d is not None:
                pass
            elif rv.trigger_on() and loaded_ and not d0["first_piece"]:     # (12-14) a first piece never takes the reading-cycle road (its tiles by 'share')
                # (b26 PAUSE TRIGGER) the service's flag decides: down = no pause, up = one breath (None = no record: as before)
                d = rv.decide_trigger(vs.get("trigger"), float(got), rho, at=str((pts["points"][0] or {}).get("kind") or "period"),
                                      cap_bank_s=cap, piece_s=float(pts["piece_s"]))
            if d is None:
                if d0["first_piece"]:
                    # (12-14) a first piece is a short reply: the worth and give-up gates (built for a reading's pauses) would send every one to the tiles.
                    # Its pause is the face filling the wait, sized to the need, capped by MAX_S and the share dial as for a later piece; tiles come after.
                    d = rv.decide_first_piece(pts["points"], float(got), rho, known=known, para_s=pts["para_s"], cap_bank_s=cap, piece_s=float(pts["piece_s"]))
                else:
                    d = rv.decide(pts["points"], float(got), rho, known=known, para_s=pts["para_s"], cap_bank_s=cap,
                                  piece_s=float(pts["piece_s"]),
                                  loaded=rv.loaded_now(float(vs.get("rho_quiet") or 1.0), vs.get("recent_rho")))
            if d0["first_piece"]:
                d["first_piece"] = True
                if d0["own_first_rho"] is not None:
                    d["own_first_rho"] = d0["own_first_rho"]
            d.update(bank_basis="drawn" if (loaded_ and rv.share_dial() > 0.0) else "shown",
                     decided_at=round(now, 3), in_hand=bool(getattr(prep, "in_hand", True)),
                     shown_s=round(float(shown0), 3))
            d.update(rho_why=rho_why, decoder=vs.get("dec"), located=pts["located"], known=known,
                     points=pts["points"][:6], line=str(getattr(prep, "line", "") or ""))
            if d["act"] in ("hold", "clip") and d.get("how") == "reacted":
                last = _valve_last()
                if last is not None and now - last < rv.spacing_s():
                    d = dict(d, act="none", skip="spacing", why="a reacted pause %.0f s ago (at least %.0f s apart): "
                             "not now (%s)" % (now - last, rv.spacing_s(), d.get("why")))
            if d["act"] in ("hold", "clip", "loop") and float(d.get("hold_s") or 0.0) < 0.05:
                d = dict(d, act="none", why="the pause would buy nothing (%s)" % d.get("why"))
    except Exception as e:  # noqa: BLE001 - the valve never costs her a line
        d = {"act": "none", "why": "%s: %s" % (type(e).__name__, str(e)[:100])}
    if quiet_probe_rho is not None:
        d["quiet_probe_rho"] = quiet_probe_rho
    if quiet_probe_on() and d.get("act") == "tiles" and isinstance(vs, dict) and _valve_brain_idle(vs):
        n_own = _valve_own_chunks(prep, vs)
        waited = now - float(getattr(prep, "_valve_first", now))
        if n_own < 1 and waited < quiet_probe_max_s():
            prep._valve_quiet_probe = True
            msg = "brain idle; waiting for 1 chunk before declining to tiles on stale rho"
            _LINE["relief_valve"] = {"act": "none", "defer": True, "why": msg}
            return {"act": "none", "defer": True, "why": msg}
    d = _ladder_limit(d, getattr(prep, "valve_state", None))
    prep._valve = d
    _LINE["relief_valve"] = {k: d.get(k) for k in ("act", "at", "how", "why", "bank_s", "bank_basis", "decided_at", "in_hand", "shown_s", "gap_credit_s", "rho", "rho_why", "decoder",
                                                    "margin_s", "need_s", "hold_s", "target_bank_s", "short_s", "skip",
                                                    "known", "located", "first_piece", "sip", "own_first_rho", "quiet_probe_rho", "carry_s", "piece_s", "buys_s", "buys_ratio",
                                                    "buys_min_ratio", "rule", "was", "bound", "pauses_in_row", "ladder_mode", "ladder_busy", "trigger_flag", "slow", "armings", "breaths", "cooling", "open_threshold_s", "need_s_open") if d.get(k) is not None}
    return d


def _valve_tiles(prep, v: dict, got: float, clock=time.time) -> None:
    """(RELIEF VALVE, his 3-minute rule: "if stall buys > 3min then run else run&revert to tiles") no stall can buy this
    piece its drawn face: the service declines it (/line/valve tiles: nothing more is drawn for it, her tiles paint it from
    its start) and house-speak releases her sound at once (the wait loop's declined road). Once per piece; one line in
    the tiles bench (by "valve", at, how, tiles: true, why). Never raises."""
    if getattr(prep, "_valve_tiles_done", False):
        return
    prep._valve_tiles_done = True
    line = str(getattr(prep, "line", "") or "")
    why = str(v.get("why") or "the relief valve")
    try:
        prep._post("/line/valve", {"line": line, "tiles": why})
    except Exception:  # noqa: BLE001 - an older service: her tiles paint it anyway (house-speak does not wait)
        pass
    prep.declined = "the relief valve: " + why
    parts = _piece_parts(line)
    rec = {"ev": "stall", "t": round(clock(), 3), "line": line, "reply": parts[0] if parts else None, "fill": "tiles",
           "need_s": v.get("need_s"), "wait_s": 0.0, "rung": "valve", "fallback": "tiles", "clips": [],
           "buffer_before_s": round(float(got), 3), "chunks_before": round(float(got) / CHUNK_S, 2),
           "decoder": v.get("decoder")}
    try:
        rec.update(_rv().log_fields(v))
    except Exception:  # noqa: BLE001
        rec.update(by="valve", tiles=True, why=why)
    _LINE["inreply_stall_log"] = rec
    try:
        p = _stall_log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _valve_holds(prep, got: float, now: float, clock=time.time) -> bool:
    """(RELIEF VALVE) a valve pause is on and its bank is not yet back over the floor (nor its cap reached)."""
    v = getattr(prep, "_valve", None)
    f = getattr(prep, "_fill", None)
    if not v or v.get("act") == "none" or not f or not f.get("valve") or f.get("valve_done"):
        return False
    rho = max(float(v.get("rho") or 1.0), 1e-6)
    if v.get("bank_basis") == "drawn":
        got = max(float(got), float(getattr(prep, "drawn_bank", 0.0) or 0.0))      # (V4) the same bank the decision counted
    slack = _rv().breath_hold_slack_s() if (v.get("chain_s") is not None and _rv().breath_round_up_on()) else 0.5   # (t3) a chain-filled hold: chain end + 0.1
    if now - float(f["t0"]) >= min(float(v.get("hold_s") or 0.0) + slack, _rv().max_s()) \
            or float(got) + 1e-6 >= float(v.get("target_bank_s") or 0.0):
        f["valve_done"] = "the bank is back over the floor" if float(got) + 1e-6 >= float(v.get("target_bank_s") or 0.0) \
            else "the hold's time is up (%.1f s)" % (now - float(f["t0"]))
        return False
    left = (float(v.get("target_bank_s") or 0.0) - float(got)) * rho
    if v.get("act") == "hold" and left <= _land_post_within_s() and not getattr(prep, "_stall_land", None):
        prep._stall_land = {"posted": False}          # the hold is left by the land at its exact time
        _land_post(prep, clock, "the valve's hold reaches its bank", due_in=left)
    return True


VALVE_PREV_END_MAX_S = 1.5       # the first ask waits at most this long for the previous sound's end (the retry is the safety net)


def _valve_wait_prev_end(resp, v: dict, clock=time.time, sleep=time.sleep) -> float:
    """(b26 K1T1, cb's ruling c) The breath's first ask is timed to the service's `prev_end_at` (the previous piece's sound end + tail), so it
    is accepted first time instead of refused 'she is on the air' and won by a retry 0.4-0.6 s late. Only for a hold; waits at most
    VALVE_PREV_END_MAX_S; a missing or past end waits not at all (the retry stays as the safety net). Returns the seconds waited."""
    try:
        if not isinstance(resp, dict) or v.get("act") != "hold":
            return 0.0
        end = resp.get("prev_end_at")
        if isinstance(end, bool) or not isinstance(end, (int, float)):
            return 0.0
        w = float(end) - clock()
        if w <= 0.0:
            return 0.0
        w = min(w, VALVE_PREV_END_MAX_S)
        sleep(w)
        return w
    except Exception:  # noqa: BLE001
        return 0.0


def _valve_retry(prep, v: dict, f: dict, clock=time.time) -> None:
    """(b26 PERIODS UNDER LOAD, the twin's film: p14 and p15 showed her loop, not the plain hold) the hold was asked once, at
    the open, while the piece before was still drawn out (its tail), and the player answered "she is on the air": no clip, her
    loop ran (a stretch, a doze) for the whole hold. Now the ask is repeated every STALL_RETRY_S, for the hold that is LEFT
    (key and length as the first ask), and never once less than the loop rung is left (her loop holds the rest). Never raises."""
    try:
        if (v.get("act") != "hold" or f.get("clips") or f.get("retry_over")
                or not any(k in str(f.get("refused") or "").lower() for k in ("on the air", "is not a loop"))):
            return
        rv = _rv()
        now = clock()
        if now < float(f.get("next_try") or 0.0):
            return
        f["next_try"] = now + STALL_RETRY_S
        left = float(v.get("hold_s") or 0.0) - (now - float(f["t0"]))
        if left < max(rv.loop_max_s(), 0.05):
            f["retry_over"] = True                    # too little left for a clip: her loop holds the rest
            return
        line = str(getattr(prep, "line", "") or "")
        key = rv.hold_key()
        chain = {"hold": line, "avoid": [], "n": 1, "context": "paused", "rung": "long",
                 "valve": {"key": key, "hold_s": round(left, 3), "long": rv.long_mode(),
                           # (b26 K1T1 t1: the retry is the ask that PLAYS, the first is refused 'on the air'; it dropped the breath
                           # flag, so the plain hold played instead of his clips)
                           **({"breath": True} if (v.get("rule") in ("trigger", "trigger-need") and rv.breath_clips_on()) else {})}}
        d = _stall_post({"need_s": round(max(left, stall_min_s()), 3), "line": line, "chain": chain}) or {}
        f["tries"] = int(f.get("tries") or 1) + 1
        lands = d.get("lands_at") if isinstance(d, dict) and d.get("played") else None
        if isinstance(lands, (int, float)) and not isinstance(lands, bool) and lands > 0:
            f["played"].append(str(d.get("played")))
            f["clips"].append({"clip": str(d.get("played")), "len_s": round(float(lands) - now, 3), "at": round(now, 3),
                               "lands_at": round(float(lands), 3), "first_choice": bool(d.get("first_choice")), "retry": True})
            f.pop("refused", None)
            _valve_chain_adopt(prep, v, f, d, now, clock)
            _way_down_recue(prep, d, clock)
            _valve_note(v, now)
        else:
            f["refused"] = str((d or {}).get("why") or "not played")[:120]
    except Exception:  # noqa: BLE001 - the valve never costs her a line
        pass


def _valve_chain_adopt(prep, v: dict, f: dict, d: dict, now: float, clock=time.time) -> None:
    """(b26 t3, cb's ruling 12-06: the breath is ROUNDED UP to the chain actually taken) the player says which clips it chained and where the
    chain lands (`breath.chain_s`, `lands_at`): the hold becomes that long (the speech waits for the last clip, never starts mid-clip) and the
    drawing service is told so (ahead_s + the extra seconds drawn at the forecast rate, up to its cap), so the extra seconds are banked, not
    lost. The valve record gets asked_s, chain_s and the clips by name. Off (round-up switch) or no breath answer: nothing. Never raises."""
    try:
        b = d.get("breath") if isinstance(d, dict) else None
        if not isinstance(b, dict) or not _rv().breath_round_up_on():
            return
        lands = float(d.get("lands_at") or 0.0)
        asked = float(v.get("asked_s") or v.get("hold_s") or 0.0)
        total = max(float(b.get("chain_s") or 0.0), lands - float(f["t0"])) if lands > 0 else float(b.get("chain_s") or 0.0)
        v["asked_s"] = round(asked, 3)
        v["chain_s"] = round(total, 3)
        v["chain"] = list(b.get("chain") or []) + ([("hold:" + str(b.get("remainder_s")))] if b.get("remainder") == "hold" else [])
        for _k, _src in (("pool", "pool"), ("cold", "cold"), ("last_clip", "last_clip")):      # (b26 12-06) why a breath had no clip
            if b.get(_src) is not None:
                v[_k] = b.get(_src)
        if total > float(v.get("hold_s") or 0.0):
            extra = total - float(v.get("hold_s") or 0.0)
            v["hold_s"] = round(total, 3)
            f["need_s"] = round(total, 3)
        else:
            extra = 0.0
        if extra > 0.05:
            vs = getattr(prep, "valve_state", None) or {}
            cap = float(vs.get("cap_bank_s") or 10.0)
            rho = max(1.0, float(v.get("rho") or 1.0))
            ahead = min(cap, float(v.get("target_bank_s") or 0.0) + extra / rho) + CHUNK_S
            prep._post("/line/valve", {"line": str(getattr(prep, "line", "") or ""), "ahead_s": round(ahead, 3)})
            v["ahead_raised_s"] = round(ahead, 3)
    except Exception:  # noqa: BLE001 - the breath never costs a line
        pass


def _valve_mark_pause_on() -> bool:
    """(b26 SERVICE ROAD, 12-06) HOUSE_RELIEF_VALVE_MARK_PAUSE=1 (default 0 = today, the request body byte for byte): the
    valve's post to /line/valve also says the planned hold FOLLOWS the piece on the air (pause_before), so the drawing
    service's three service-road switches (no tail, promote early, skip a near-empty last chunk) may act on that piece."""
    return os.environ.get("HOUSE_RELIEF_VALVE_MARK_PAUSE", "0").strip().lower() in ("1", "true", "yes", "on")


def _valve_mark_own(prep) -> None:
    """(b26 SERVICE ROAD, cb's rule 1) HOUSE_RELIEF_VALVE_MARK_PAUSE=1: this piece is marked at its OWN open (POST /line/valve
    {line, pause: true}), early enough that the drawing service knows a pause follows it before its last sound chunk is handed
    out. THE PREDICTOR: the valve reads LOAD at this open (rv.loaded_now: the median of the service's recent chunk rates is more
    than 10 % over the quiet rate) or this piece's own plan is already a hold. Why that one: under load the periods layer holds
    at every piece's open (steady state S x (rho - 1) of pause per piece of speech), so a loaded piece is followed by a hold at
    the next open; a quiet piece is followed by none. Wrong when the load ends between the mark and the next open: the service
    acts only while a next piece waits, and the join then runs without a tail (see the result page). Once per piece; retried
    each poll until the service has the piece. Never raises."""
    if getattr(prep, "_pause_marked", False) or not _valve_mark_pause_on():
        return
    try:
        vs = getattr(prep, "valve_state", None)
        plan = getattr(prep, "_valve", None) or {}
        rv = _rv()
        loaded = isinstance(vs, dict) and rv.loaded_now(float(vs.get("rho_quiet") or 1.0), vs.get("recent_rho"))
        if not (loaded or plan.get("act") == "hold"):
            return
        d = prep._post("/line/valve", {"line": str(getattr(prep, "line", "") or ""), "pause": True})
        if isinstance(d, dict) and d.get("ok") is not False:
            prep._pause_marked = True
    except Exception:  # noqa: BLE001 - an older service, or no answer: no mark
        pass


def _valve_tick(prep, t0: float, got: float, clock=time.time) -> bool:
    """(RELIEF VALVE) one poll; True when the valve owns this wait (a hold or an action clip is asked or on)."""
    _valve_mark_own(prep)
    v = _valve_plan(prep, got, clock)
    if v.get("act") == "none":
        return False
    if v.get("act") == "tiles":
        _valve_tiles(prep, v, got, clock)              # his 3-minute rule: no stall, the tiles paint the piece whole
        return True
    f = getattr(prep, "_fill", None)
    if f is not None:
        _valve_retry(prep, v, f, clock)                # (b26) a hold refused "on the air" is asked again, for what is left
        return True
    rv = _rv()
    now = clock()
    line = str(getattr(prep, "line", "") or "")
    try:
        body = {"line": line, "ahead_s": round(float(v.get("target_bank_s") or 0.0) + CHUNK_S, 3)}
        if v.get("act") == "hold" and _valve_mark_pause_on() and not v.get("first_piece"):     # a first piece has no piece before it to be followed by
            body["pause_before"] = True      # (b26 service road) the piece on the air is followed at once by this hold
            if v.get("rule") in ("trigger", "trigger-need"):
                body["breath"] = True        # (b26 breath tail) a trigger breath, not a plain pause: the piece before keeps one tail
        resp = prep._post("/line/valve", body)
        if _valve_wait_prev_end(resp, v, clock) > 0.0:
            now = clock()                      # the hold starts when the sound ends: its clock (t0, the need) is read now
    except Exception:  # noqa: BLE001 - an older service: drawn ahead as before
        pass
    hold = v["act"] == "hold"
    key = rv.hold_key()
    if v["act"] == "loop":
        # (THE WORTH OF A PAUSE) under the ladder's rung 1: her loop runs on for the few tenths, no clip, no land op
        prep._fill = {"played": [], "clips": [], "lands": None, "landed_at": None, "next_try": 0.0, "pinned": True,
                      "skip": "her loop", "t0": now, "need_s": round(float(v.get("hold_s") or 0.0), 3),
                      "got_before": round(float(got), 3), "second_why": None, "rung": "valve", "fallback": None,
                      "valve": v}
        prep._stall_asked = True
        _program("P1", "the relief valve: her loop at a %s (%s), %.2f s" % (v.get("at"), v.get("how"),
                                                                           float(v.get("hold_s") or 0.0)))
        print("drawn head: relief valve loop at a %s (%s): %s" % (v.get("at"), v.get("how"), v.get("why")),
              file=sys.stderr, flush=True)
        return True
    f = prep._fill = {"played": [], "clips": [], "lands": None, "landed_at": None, "next_try": 0.0, "pinned": True,
                      "skip": None, "t0": now, "need_s": round(float(v.get("hold_s") or 0.0), 3),
                      "got_before": round(float(got), 3), "second_why": None, "rung": "valve", "fallback": None,
                      "valve": v}
    prep._stall_asked = True                          # no spoken program and no other stall for this piece
    chain = {"hold": line, "avoid": [] if hold else [key], "n": 1, "context": "paused", "rung": "long",
             "valve": {"key": key, "hold_s": round(float(v.get("hold_s") or 0.0), 3), "long": rv.long_mode(),
                       **({"breath": True} if (v.get("rule") in ("trigger", "trigger-need") and rv.breath_clips_on()) else {})}
             if hold else {"key": "", "hold_s": 0.0}}
    body = {"need_s": round(max(float(v.get("hold_s") or 0.0), stall_min_s()), 3), "line": line, "chain": chain}
    try:
        d = _stall_post(body) or {}
    except Exception as e:  # noqa: BLE001
        d = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    lands = d.get("lands_at") if isinstance(d, dict) and d.get("played") else None
    if isinstance(lands, (int, float)) and not isinstance(lands, bool) and lands > 0:
        f["played"].append(str(d.get("played")))
        f["clips"].append({"clip": str(d.get("played")), "len_s": round(float(lands) - now, 3), "at": round(now, 3),
                           "lands_at": round(float(lands), 3), "first_choice": bool(d.get("first_choice"))})
        _valve_chain_adopt(prep, v, f, d, now, clock)
        _way_down_recue(prep, d, clock)               # (12-16) her way down in the pose: the piece is drawn again for the desk
        if not hold:
            f["lands"] = float(lands)                 # an action clip runs to its anchor (a prop is left at its end)
    else:
        f["refused"] = str((d or {}).get("why") or "not played")[:120]    # she holds on her plate (her loop)
        _valve_chain_adopt(prep, v, f, d, now, clock)                      # (t3) a breath under the loop rung still records asked_s / chain_s
    _program("P1", "the relief valve: %s at a %s (%s), %.1f s" % ("the hold" if hold else "an action clip", v.get("at"),
                                                                    v.get("how"), float(v.get("hold_s") or 0.0)))
    if f["clips"] or hold:
        _valve_note(v, now)
    print("drawn head: relief valve %s at a %s (%s): %s" % (v["act"], v.get("at"), v.get("how"), v.get("why")),
          file=sys.stderr, flush=True)
    return True


# HER SPOKEN STALL FILMS (builder S for foreman ff, 2026-11-29; his ruling: her scripted lines "Hang on for me.", "Okay,
# thanks." and the work warning are RENDERED FILMS of her with their own sound, bought from Imagine, not lines drawn by the
# drawn head). HOUSE_SPEAK_STALL_SOUND=1 (default 0 = today; the player's half is HOUSE_STALL_SPOKEN): where a stall would be
# asked for a held piece, house-speak PLANS a sequence (["notice", "stall", "thanks"] when the wait is HOUSE_SPEAK_NOTICE_MIN_S
# or more, else ["stall"]); when the plan says the player has spoken clips, it PLAYS the sequence and gets back items
# [{key, role, starts_at, frames, sound, sound_s, text}] and lands_at. Each item's wav plays on HER voice sink at its starts_at
# (its first moving frame), levelled by the same yardstick as her voice (lib/loudness to PLAY_TARGET_DB: never louder than her
# line), with her own-words gate written (the row's text, air_at, air_until: "hang on" is hers, never his stop word); NO
# mouth sheet is posted (a sheet would make the player read her as on the air and end the film). The held piece is re-cued
# to her plate at lands_at (with the redraw when its first chunk is drawn) and released at lands_at. A cut-in (SIGTERM) stops
# the wav at once and posts {op: end}. Logged stall_sound_played [{key, role, start_err_ms}]. When the stored drawn lines are
# also on, the spoken films win (logged stall_sound_wins). If the plan says no spoken clips: today's road.
# IN STEP WITH THE PICTURE: starts_at is the player's clock for the film's first moving frame on the glass; a wav written at
# t is heard at t + MOUTH_LATENCY_MS (the sink's delay, the same figure her voice's air time uses), so it is written at
# starts_at - MOUTH_LATENCY_MS - HOUSE_SPEAK_STALL_SOUND_LEAD_MS (his ear's dial, + = earlier, 0 by default). The log carries
# start_err_ms = (written + MOUTH_LATENCY_MS) - (starts_at - lead): this side's scheduling error; the device's real delay is
# not measured here (MOUTH_LATENCY_MS is the kit's estimate), so his ear sets the dial.
_SPOKEN: dict = {"proc": None, "on": False}


def stall_sound_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_STALL_SOUND", "0").strip().lower() in ("1", "true", "yes", "on")


def stall_sound_lead_s() -> float:
    try:
        return float(os.environ.get("HOUSE_SPEAK_STALL_SOUND_LEAD_MS", "0") or 0) / 1000.0
    except (TypeError, ValueError):
        return 0.0


def _wav_pcm(path) -> tuple:
    import wave  # noqa: PLC0415
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ValueError("not 16-bit mono")
        return w.readframes(w.getnframes()), w.getframerate()


def _stall_sound_level(pcm: bytes, sr: int) -> bytes:
    """The clip's sound at her voice's level (lib/loudness's line measure to PLAY_TARGET_DB): never louder than her line."""
    try:
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        import loudness as L  # noqa: PLC0415
        g = L.line_gain(pcm, sr, PLAY_TARGET_DB)
        if g is None:
            return pcm
        g = min(max(float(g), L.MIN_GAIN), L.MAX_GAIN)
        return boost_play_pcm(pcm, sr, gain=g)[0]
    except Exception:  # noqa: BLE001 - unmeasured: as recorded
        return pcm


def _stall_sound_play(pcm: bytes, sr: int, sink: str) -> None:
    """Her clip's sound on her voice sink, blocking for its length (a cut-in's SIGTERM kills it through _SPOKEN)."""
    argv = ["paplay", "--raw", "--rate=%d" % sr, "--channels=1", "--format=s16le"] + (["--device=%s" % sink] if sink else [])
    env = dict(os.environ, **({"PULSE_SINK": sink} if sink else {}))
    p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    _SPOKEN["proc"] = p
    try:
        p.communicate(pcm, timeout=60)
    finally:
        _SPOKEN["proc"] = None


def _spoken_cut(why: str = "cut") -> None:
    """A cut-in while a spoken stall plays: its sound stops now and the player is told {op: end}. Never raises."""
    if not _SPOKEN.get("on"):
        return
    p = _SPOKEN.get("proc")
    try:
        if p is not None:
            p.kill()
    except Exception:  # noqa: BLE001
        pass
    try:
        _stall_post({"op": "end", "why": why})
    except Exception:  # noqa: BLE001
        pass
    _SPOKEN["on"] = False


def _sound_path(item: dict):
    snd = str(item.get("sound") or "")
    if not snd:
        return None
    p = Path(snd)
    if p.is_absolute():
        return p
    try:                                   # relative: beside her library's films (the drawn head's library)
        lib = json.loads((_crissa_home() / "flashhead" / "service.json").read_text(encoding="utf-8")).get("library")
        return Path(lib) / snd if lib else p
    except (OSError, ValueError):
        return p


def _spoken_stall(prep, need_s: float, clock=time.time, sleep=time.sleep):
    """The spoken sequence for this held piece. Returns her release time (lands_at), or None (asked again later while
    prep._spoken_wait is not done; today's road when it is)."""
    if stored_notice_on():
        _LINE["stall_sound_wins"] = "the spoken films win over the stored drawn lines"
    st = getattr(prep, "_spoken_wait", None)
    t_call = clock()
    if st is not None and (st.get("done") or t_call < float(st.get("next_try", 0.0))):
        return None
    if need_s + p3_overrun_s() >= p3_min_s():
        seq = ["notice", "stall", "thanks"]           # P3
    elif need_s >= notice_min_s():
        seq = ["notice", "thanks"]                    # P2: no clip
    else:
        seq = ["stall"]                               # P1
    recue = getattr(prep, "recue", None)
    if not callable(recue):
        prep._spoken_wait = {"done": True}
        return None
    pin = recue({"pin": True, **_redraw_kw()}) or {}
    if not pin.get("recuable"):
        prep._spoken_wait = {"done": True}
        return None                                   # today's road logs why (its start is fixed)
    if st is None or not st.get("pick") or t_call - float(st.get("planned_at") or 0.0) > STALL_PLAN_TTL_S:
        try:
            plan = _stall_post({"op": "plan", "need_s": round(need_s, 3), "sequence": seq}) or {}
        except Exception:  # noqa: BLE001
            plan = {}
        spoken = bool(plan.get("spoken")) or any(isinstance(i, dict) and i.get("sound") for i in (plan.get("items") or []))
        if not plan.get("pick") or not spoken:
            recue({"unpin": True})
            prep._spoken_wait = {"done": True}
            _LINE["stall_sound_skipped"] = str(plan.get("why") or "the player has no spoken clips")[:120]
            return None                               # no spoken clips: the stored lines or the plain stall, as today
        total = plan.get("lands_in_s")
        if not isinstance(total, (int, float)) or isinstance(total, bool):
            fr = sum(int(i.get("frames") or 0) for i in (plan.get("items") or []) if isinstance(i, dict))
            total = (STALL_FADE_S + fr / 24.0) if fr else None
        if total is not None and float(total) > need_s + (p3_overrun_s() if len(seq) == 3 else stall_overrun_s()) and seq != ["notice", "thanks"]:
            recue({"unpin": True})
            prep._spoken_wait = {"done": True}
            _program("P0", "a plain pause: the %s films (%.1f s) are longer than the wait (%.1f s) by more than %.1f s"
                     % ("+".join(seq), float(total), need_s, p3_overrun_s() if len(seq) == 3 else stall_overrun_s()))
            _LINE["stall_skipped"] = _LINE["stall_program_why"]
            prep._stall_asked = True
            return None
        _program({3: "P3", 2: "P2"}.get(len(seq), "P1"), "the spoken films %s for a %.1f s wait" % ("+".join(seq), need_s))
        st = prep._spoken_wait = {"pick": plan.get("pick"), "planned_at": t_call,
                                  "sequence": list(plan.get("sequence") or seq), "tries": (st or {}).get("tries", 0),
                                  "replanned": (st or {}).get("replanned", False)}
        _LINE["stall_sound_planned"] = {"pick": st["pick"], "sequence": st["sequence"]}
    line_name = str(getattr(prep, "line", "") or "")
    try:
        d = _stall_post({"op": "play", "pick": st["pick"], "sequence": st["sequence"], "line": line_name}) or {}
    except Exception as e:  # noqa: BLE001
        d = {"why": "%s: %s" % (type(e).__name__, str(e)[:80])}
    if not d.get("played") and "no stall is reserved" in str(d.get("why") or "").lower() and not st.get("replanned"):
        st["replanned"], st["pick"] = True, None      # planned again once, at the next poll
        recue({"unpin": True})
        return None
    if not d.get("played") and _refused_on_air(d):
        recue({"unpin": True})
        st["tries"] += 1
        st["next_try"] = t_call + STALL_RETRY_S
        _LINE["stall_off_air_tries"] = st["tries"]
        return None
    lands = d.get("lands_at")
    if not d.get("played") or not isinstance(lands, (int, float)) or isinstance(lands, bool):
        recue({"unpin": True})
        st["done"] = True
        _LINE["stall_sound_skipped"] = str(d.get("why") or "not played")[:120]
        return None
    st["done"] = True
    prep._stall_asked = True
    lands = float(lands)
    _LINE["stall_played"], _LINE["stall_lands_at"] = d.get("played"), round(lands, 3)
    plate = _plate_clock()
    if plate is not None:
        exp = lands + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0 - sheet_lead_s()
        r = {} if stall_land_on() else recue({"loop_clock": dict(plate, frame=0, at=round(lands, 3)),
                                              "expected_t0": round(exp, 4), **_redraw_kw()})
        _note_redraw(prep, r)
        _LINE["stall_recued"] = bool((r or {}).get("recued"))
    else:
        recue({"unpin": True})
    _SPOKEN["on"] = True
    played = []
    sink = _PIECE_TEXT.get("sink") or os.environ.get("VOICE_SINK") or ""
    lat, lead = MOUTH_LATENCY_MS / 1000.0, stall_sound_lead_s()
    try:
        for it in d.get("items") or []:
            if not isinstance(it, dict) or not it.get("sound") or not _SPOKEN.get("on"):
                continue
            try:
                pcm, sr = _wav_pcm(_sound_path(it))
            except Exception as e:  # noqa: BLE001 - a missing sound: the film plays silent
                played.append({"key": it.get("key"), "role": it.get("role"), "error": type(e).__name__})
                continue
            pcm = _stall_sound_level(pcm, sr)
            at = float(it.get("starts_at") or clock())
            write_at = at - lat - lead
            while clock() < write_at:
                sleep(0.005)
            began = clock()
            snd_s = float(it.get("sound_s") or len(pcm) / 2.0 / sr)
            text = str(it.get("text") or "")
            if text:
                _stored_gate(text, began + lat, began + lat + snd_s, True)      # her own words, on the air
            _stall_sound_play(pcm, sr, sink)
            if text:
                _stored_gate(text, began + lat, max(clock(), began + lat + snd_s), False)
            played.append({"key": it.get("key"), "role": it.get("role"),
                           "start_err_ms": round((began + lat - (at - lead)) * 1000.0, 1)})
    finally:
        _SPOKEN["on"] = False
    _LINE["stall_sound_played"] = played
    print("stall sound: %s played, back on her plate at %.3f; %s" % (d.get("played"), lands, played),
          file=sys.stderr, flush=True)
    ceiling = t_call + max(need_s, lands - t_call) + STALL_CEIL_EXTRA_S
    # (integrator, the merge of S's land road with the follow-landing release) a spoken program's films run to their
    # end: the player's {op: land} acts on the plain stall only (lib/tool_work_down.Stall.land), so a spoken program is
    # released at her real landing (HOUSE_SPEAK_STALL_FOLLOW_LANDING), never by the land road
    if stall_follow_landing_on():
        prep._stall_lands = lands                     # the sequence's end: released at her real landing
        return lands
    return min(lands, ceiling)


def _wait_drawn(prep, cap_s: float | None = None, chunk_s: float = 1.12, poll_s: float = 0.04, clock=time.time,
                sleep=time.sleep, busy=None) -> float:
    """(a2) Wait until the prepared line's first SHOWN chunk is drawn, never past the cap; a line the service refused (it was
    drawing her clause before this one) is offered again once here, under the speech lock, when that clause is over.
    Returns the seconds waited (also in the line log)."""
    cap = flashhead_ready_cap_s() if cap_s is None else float(cap_s)
    t0 = clock()
    why = "drawn"
    if busy is not None:
        n_busy = busy()
    else:
        n_busy = _LINE["busy_at_start"] if "busy_at_start" in _LINE else brain_busy()   # (4d) the line start's answer
    need = chunk_s * (busy_chunks() if n_busy else 1)
    _pl = pose_long_chunks()
    if _pl > 1 and _inreply(prep) and os.environ.get("CRISSA_KNEES_LONG_FLOOR_LATER", "1").strip().lower() in ("0", "off", "false", "no", ""):
        _pl = 1                                                  # (12-15) the floor is for EVERY long piece in the pose (a later piece too: its wait is the silent fill's); this switch gives the later piece its old road
    if _pl > 1 and chunk_s * _pl > need:
        need = chunk_s * _pl                                     # (12-15) a long first piece in the pose: its pictures go on air with a floor bank
        _LINE["pose_floor_chunks"] = _pl
    if n_busy:
        _LINE["brain_busy_reqs"] = n_busy
        why = "drawn (her brain busy with %d requests: %d chunks first)" % (n_busy, busy_chunks())
    floor = None
    redraw_until = None
    t_drawn = None
    while True:
        if prep.refused and not prep.retry():
            why = "refused (%s)" % prep.refused
            break
        got = prep.shown_s()
        _fl = getattr(prep, "_stall_land", None)
        _fc = _land_forecast(prep) if (_fl and not _fl.get("posted")) else None
        if _fc is not None:
            _fl["due_at"] = clock() + _fc                # the last forecast seen (a post at the release is judged on it)
            if _fc <= _land_post_within_s():
                _land_post(prep, clock, "the pictures are due within %.2f s" % _land_post_within_s())
        _vown = False
        if relief_valve_on() and stall_post_on() and (getattr(prep, "_fill", None) is None
                                                        or (prep._fill or {}).get("valve")):
            _vown = _valve_tick(prep, t0, got, clock)    # (RELIEF VALVE) a planned pause at this piece's open
            if getattr(prep, "_valve_tiles_done", False):
                why = "declined (%s)" % (getattr(prep, "declined", "") or "the relief valve")
                break                                    # (his 3-minute rule) no stall at all: the tiles paint it whole
        if sentence_start_clip_on() and stall_post_on() and got + 1e-6 < need:
            _sentence_start_tick(prep, t0, got, need, clock, sleep)     # (b30 SENTENCE START CLIP) a stare on her listening film gets a silent clip
        if _vown or (getattr(prep, "_valve_quiet_probe", False) and getattr(prep, "_valve", None) is None):
            pass
        elif (inreply_fill_on() and stall_post_on() and ((getattr(prep, "_fill", None) is not None and not prep._fill.get("ss")) or (
                getattr(prep, "hold_wait_s", None) is not None and not getattr(prep, "_stall_asked", False)
                and _inreply(prep)))):
            # (INREPLY) a later piece: silent clips only, by the pause ladder; under rung 1 nothing (her loop)
            if getattr(prep, "_fill", None) is not None or float(prep.hold_wait_s) >= pause_rung1_s():
                _fl_full = getattr(prep, "full_chunks", None)
                _inreply_tick(prep, t0, got, need if _fl_full is None else min(need, chunk_s * max(1, _fl_full)), clock,
                              sleep)
        elif (stall_post_on() and not getattr(prep, "_stall_asked", False)
                and getattr(prep, "hold_wait_s", None) is not None and float(prep.hold_wait_s) >= stall_min_s()):
            spoken_pending = False
            if stall_sound_on() and not (getattr(prep, "_spoken_wait", None) or {}).get("done"):
                floor = _spoken_stall(prep, float(prep.hold_wait_s), clock, sleep)    # her spoken stall films
                sw = getattr(prep, "_spoken_wait", None) or {}
                spoken_pending = floor is None and bool(sw) and not sw.get("done")    # planned: asked again next poll
            if spoken_pending or getattr(prep, "_stall_asked", False):
                pass
            elif (stored_notice_on() and float(prep.hold_wait_s) >= notice_min_s()
                    and not getattr(prep, "_stored_tried", False)):
                prep._stored_tried = True
                floor = _stored_sequence(prep, float(prep.hold_wait_s), clock, sleep)   # notice, stall, back (or None)
            if not getattr(prep, "_stall_asked", False) and not spoken_pending:
                floor = _ask_stall(prep, float(prep.hold_wait_s), clock)       # (S4) once per line
            if getattr(prep, "_redrawn", False) and floor is not None and redraw_until is None:
                # (redraw from the plate) what was in hand is gone: wait on the redrawn pictures, past the cap if need be
                redraw_until = floor + STALL_REDRAW_EXTRA_S
                sleep(poll_s)
                continue
        if getattr(prep, "_redraw_hold", None) is not None:
            _redraw_hold_tick(prep, clock)              # (REDRAW-LATE HOLD) the hold at the anchor once the clip is down
        if getattr(prep, "_follow_glass_fresh", False):
            prep._follow_glass_fresh = False            # (FOLLOW GLASS) redrawn: what `got` counted is gone
            sleep(poll_s)
            continue
        full = getattr(prep, "full_chunks", None)
        if (got + 1e-6 >= (need if full is None else min(need, chunk_s * max(1, full)))
                and not (_vown and _valve_holds(prep, got, clock(), clock))):
            t_drawn = clock()
            if _fl:
                _fl["ready"] = True
            break                                    # (a short line has no second whole chunk to wait for)
        if getattr(prep, "declined", ""):              # the service is running slow: her tiles paint this line, no wait
            why = "declined (%s)" % prep.declined
            break
        # (e4 11-29) a piece the service holds for one more chunk (its first piece hold) gets that hold on top of the cap;
        # a piece without one (no hold_s in /line/state: the hold off, or not held) waits exactly as before
        if (clock() - _fill_base(prep, t0) >= cap + float(getattr(prep, "hold_s", 0.0) or 0.0)
                and (redraw_until is None or clock() >= redraw_until) and not _fill_holds(prep, clock())
                and not (_vown and _valve_holds(prep, got, clock(), clock))
                and clock() >= float(getattr(prep, "_follow_glass_until", 0.0) or 0.0)):
            why = "cap"
            break
        sleep(poll_s)
    if getattr(prep, "_fill", None) is not None:
        why += _inreply_release(prep, clock, sleep)       # (INREPLY) the clip in flight runs to the anchor first
    if getattr(prep, "_stall_land", None):
        _land_release(prep, t0, t_drawn, clock, sleep)    # (the land op) she leaves the clip onto the piece's frame
        why += "; the stall left for the pictures"
    elif getattr(prep, "_stall_lands", None) is not None and stall_follow_landing_on():
        _await_landing(prep._stall_lands, clock, sleep)   # (follow landing) a clip run to its end, or no land op
        why += "; held for the stall's real landing"
    elif floor is not None and clock() < floor:
        # (S4) she is on the stall clip: her sound is not released before she is back on her listening plate (lands_at),
        # never past the call + need_s + STALL_CEIL_EXTRA_S
        while clock() < floor:
            sleep(poll_s)
        why += "; held for the stall to land"
    if getattr(prep, "_stall_wait", None) and not getattr(prep, "_stall_asked", False):
        _LINE["stall_skipped"] = "she was on the air until the wait was nearly over (%d asks)" % prep._stall_wait["tries"]
    if redraw_until is not None:
        _LINE["redraw_extra_wait_s"] = round(max(0.0, clock() - floor), 3)      # past the landing, for its redrawn pictures
    if getattr(prep, "hold_s", 0.0):
        _LINE["first_piece_hold_s"] = round(float(prep.hold_s), 3)
    waited = round(clock() - t0, 3)
    _LINE["drawn_wait_s"], _LINE["drawn_wait_why"] = waited, why
    print("drawn head: her sound waited %.2f s for its first pictures (%s)" % (waited, why), file=sys.stderr, flush=True)
    return waited


class _Join:
    """(b) The rest of her reply, placed by the service in the line it is drawing (POST /line/join). `ask(first bytes)` once:
    True = joined, `t` = the sheet time its first sound must be heard at; `add(bytes)` the rest as it is made; `end()` at the
    voice's end; `abandon()` when it will not be heard at `t` (posted at once, waited for). Never raises."""

    ROW_BYTES = 48000

    def __init__(self, sr: int, url: str, gap_s: float, post=None):
        self.sr = int(sr or 24000)
        self.url = url.rstrip("/")
        self.gap_s = float(gap_s)
        self.id = "join-%d-%d" % (os.getpid(), int(time.time() * 1000))
        self.t = None
        self.why = ""
        self.n = 0
        self.played = False
        self.dead = False
        self._tail = b""
        self._post = post or self._http_post
        self._q: "queue.Queue" = queue.Queue()

    def _rows(self, b: bytes) -> list:
        b = self._tail + bytes(b)
        k = len(b) // 2 * 2
        b, self._tail = b[:k], b[k:]
        out = []
        for i in range(0, len(b), self.ROW_BYTES):
            piece = b[i:i + self.ROW_BYTES]
            out.append([round(self.n / 2.0 / self.sr, 4), base64.b64encode(piece).decode("ascii")])
            self.n += len(piece)
        return out

    def ask(self, first: bytes) -> bool:
        try:
            r = self._post("/line/join", {"join": self.id, "sr": self.sr, "gap_s": round(self.gap_s, 3),
                                          "rows": self._rows(first)}, 0.5)
            self.t = float(r["t_join"])
        except Exception as e:  # noqa: BLE001 - not joined: the line goes on its own
            body = ""
            try:
                body = (json.loads(e.read() or b"{}") or {}).get("why") or "" if hasattr(e, "read") else ""
            except Exception:  # noqa: BLE001
                pass
            self.why = body or "%s: %s" % (type(e).__name__, str(e)[:160])
            self.t = None
            return False
        threading.Thread(target=self._drain, daemon=True, name="flashhead-join").start()
        return True

    def add(self, b: bytes) -> None:
        try:
            rows = self._rows(b)
            if rows and not self.dead:
                self._q.put_nowait({"join": self.id, "sr": self.sr, "rows": rows})
        except Exception:  # noqa: BLE001
            pass

    def end(self) -> None:
        if not self.dead:
            self._q.put_nowait({"join": self.id, "sr": self.sr, "end": True, "sound_s": round(self.n / 2.0 / self.sr, 4)})

    def abandon(self) -> None:
        if self.dead or self.t is None:
            return
        self.dead = True
        try:
            self._post("/line/unjoin", {"join": self.id}, 0.3)
        except Exception:  # noqa: BLE001
            pass

    def _drain(self) -> None:
        while True:
            body = self._q.get()
            if self.dead:
                continue
            try:
                self._post("/line/join", body, 0.5)
            except Exception as e:  # noqa: BLE001
                _LINE["join_post_error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
                if getattr(e, "code", None) == 400 or isinstance(e, ValueError):
                    # (opus 11-27, the 1.0.20 gate's long-1) REFUSED, not slow: the line this rest joined is no longer
                    # in hand (a new line came). Nothing more is posted; the player draws her sound as its own line.
                    self.dead = True
                    _LINE["join_lost"] = _LINE["join_post_error"]

    def _http_post(self, path: str, body: dict, timeout: float) -> dict:
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")


_JOIN: dict = {"j": None}


def _join_for(sr: int, first: bytes):
    """(b) A _Join that the service took, or None (off, held, no service address, refused)."""
    if not (flashhead_join_on() and _FLASHHEAD.get("ready")) or _hold_waiting():
        return None
    wall = _WALL.get("d") or {}
    url = os.environ.get("HOUSE_FLASHHEAD_URL") or ((wall.get("flashhead") or {}).get("service") or "")
    if not url:
        return None
    j = _Join(sr, url, flashhead_join_gap_s())
    if not j.ask(first):
        _LINE["join_refused"] = j.why
        print("drawn head: the rest of her reply is drawn as its own line (%s)" % j.why, file=sys.stderr, flush=True)
        return None
    _JOIN["j"] = j
    _LINE["joined_at"] = round(j.t, 3)
    print("drawn head: the rest of her reply joins the running drawing, heard at %.3f" % j.t, file=sys.stderr, flush=True)
    return j


def _join_pad_s(j, now: float, sheet_lead: float, latency_s: float) -> float | None:
    """(b) The silence pad that makes her first sample heard exactly at the joined time, or None when it is too late."""
    pad = (float(j.t) + sheet_lead) - now - latency_s
    return pad if pad >= 0.02 else None


# ANNOUNCED LINES (2026-11-28, build 23; share CONTRACT-20261128-announced-lines-and-queue.md, crissa-77's half).
# One switch, HOUSE_SPEAK_ANNOUNCED=1 (default off = today byte for byte):
#   * the piece's name is the one the bridge handed out (--fh-line r<token>-p<order>), kept for life: a refused prepare is
#     offered again under the SAME name (today: "<name>-r");
#   * right after /line/schedule (before any of her sound rows) the player is told: POST <player>/v1/flashhead/announce
#     {"line", "t0", "state": "scheduled"} (t0 = the same t0 as /line/schedule);
#   * at release her air time is aimed at the drawing service's aim for a queued piece (GET /line/state -> aim_t0, the
#     service's t0 frame = first sound minus the sheet lead): air_at = aim_t0 + the sheet lead. She only WAITS (silence
#     added to the pad), never starts early, at most HOUSE_SPEAK_ANNOUNCED_AIM_CAP_S (1.0 s); every use is logged;
#   * when her first voice bytes move air_at later (MouthAir's arm step), the service and the player are told the new t0
#     (/line/schedule again; announce again), so the drawn pictures are not early by that delta (e4's JOB 1 note);
#   * a SIGTERM before the line was scheduled cancels its prepared line (as today) and says "cancelled" to the player.
_FH_NAME = {"name": ""}           # --fh-line: the bridge's name for this piece


def announced_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_ANNOUNCED", "0").strip().lower() in ("1", "true", "yes", "on")


# A SLOW FIRST HOP KEEPS ITS NAME (crissa-77 for foreman 84, gate B pass 5 of kit 1.0.23, 2026-11-28 23:33:44): Pocket
# makes one piece at a time, so a piece the bridge hands on while the one before is still being made waits for its first
# bytes (r26587-1-p3: 15.6 s, over HOUSE_SPEAK_FIRST_CHUNK_MS 15000). Such a "slow first hop" went down the BUFFERED path
# (paplay(): no prepare, no schedule, no announcement, no fh_line), so the piece reached the drawing service only as
# unnamed rows, the row-gap rule ended it after 3 chunks and the piece went to her tiles. The wait is a queue, not a
# starving voice: once the first bytes come Pocket makes them at 3.6-3.8x real time. With this on (and HOUSE_SPEAK_ANNOUNCED
# on, and the drawn head ready) a slow first hop keeps the stream path, its prepare and its announcement. The wait itself
# stays bounded by the stream's read timeout (HOUSE_SPEAK_VOICE_TIMEOUT, 45 s by default; nothing ships it at 0), and the
# piece still plays only after the one before it has been heard (the speech lock). HOUSE_SPEAK_BUFFER=1 is unchanged.
# Kill: HOUSE_SPEAK_ANNOUNCED_SLOW_KEEPS=0 (= the buffered path, as before).
def announced_slow_keeps_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_ANNOUNCED_SLOW_KEEPS", "1").strip().lower() not in ("0", "false", "no", "off")


def slow_keeps_stream(slow: bool, force_buf: bool) -> bool:
    """True when this slow first hop stays on the stream path (named, prepared, announced) instead of the buffered one."""
    return bool(slow and not force_buf and announced_on() and announced_slow_keeps_on() and _FLASHHEAD.get("ready"))


def announced_aim_cap_s() -> float:
    try:
        return max(0.0, float(os.environ.get("HOUSE_SPEAK_ANNOUNCED_AIM_CAP_S", "1.0") or 1.0))
    except (TypeError, ValueError):
        return 1.0


def announce_url() -> str:
    return _player_url("/v1/flashhead/announce")


def _announce(line: str, state: str, t0: float | None = None, post=None, end: float | None = None) -> bool:
    """Tell the player about this piece (ANNOUNCED). `end`: the line's end in t0's frame (t0 + its sound), once known.
    Never raises; False when it was not said (the player did not answer 2xx)."""
    if not announced_on() or not line:
        return False
    body = {"line": line, "state": state}
    if t0 is not None:
        body["t0"] = round(float(t0), 4)
    if end is not None:
        body["end"] = round(float(end), 4)
    try:
        if post is not None:
            post(body)
        else:
            req = urllib.request.Request(announce_url(), data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=0.3).close()
        _LINE.setdefault("announced", []).append(state)
        return True
    except Exception as e:  # noqa: BLE001 - the player's trouble never touches her voice
        _LINE.setdefault("announce_failed", []).append("%s: %s" % (state, str(e)[:80]))
        return False


def aimed_extra_s(prep, t_pad: float, lead_s: float, clock=time.time) -> float:
    """(ANNOUNCED) Extra silence so her first sound lands on the service's aim for this piece: 0 when there is no aim, the
    aim is not later than today's air time, or the service cannot be asked. Capped; logged in the line log."""
    if not announced_on() or prep is None:
        return 0.0
    try:
        d = prep._get("/line/state?line=" + prep.line) or {}
        aim = d.get("aim_t0")
        if not isinstance(aim, (int, float)) or aim <= 0:
            return 0.0
        want_air = float(aim) + sheet_lead_s()
        today_air = float(t_pad) + float(lead_s) + MOUTH_LATENCY_MS / 1000.0
        extra = want_air - today_air
        _LINE["aim_t0"] = round(float(aim), 3)
        if extra <= 0.05:
            _LINE["aim_wait_s"] = 0.0
            return 0.0
        cap = announced_aim_cap_s()
        if extra > cap:
            _LINE["aim_capped_s"] = round(extra, 3)
            extra = cap
        _LINE["aim_wait_s"] = round(extra, 3)
        print("drawn head: her voice waits %.2f s for the drawing's aim (aim %.3f)" % (extra, float(aim)),
              file=sys.stderr, flush=True)
        return extra
    except Exception:  # noqa: BLE001
        return 0.0


def line_by_name_on() -> bool:
    """(opus 11-27, the 1.0.20 gate's cause C) HOUSE_FLASHHEAD_LINE_BY_NAME=1: her sound rows carry the name of the drawing
    service's line they belong to (a piece prepared as its own line), so the player opens that line by name instead of
    guessing from the pause (it kept a piece starting < LINE_GAP_S after the last on the old line; the service refused
    those rows as stale and the piece was let go). Off = today (no name sent)."""
    return os.environ.get("HOUSE_FLASHHEAD_LINE_BY_NAME", "0") == "1"


class _AheadPcm:
    """The drawn head's copy of her sound, posted the moment the voice delivers it. `add(bytes)` in voice order; `start(air)`
    once air_at is known (the bytes before it wait, then go at once). Posts run on their own thread; never raises."""

    ROW_BYTES = 48000          # one second at 24 kHz: under the player's POST cap after base64, like MouthAir's sound rows

    def __init__(self, sr: int, post=None, clock=time.time):
        self.sr = int(sr or 24000)
        self.fh_line = ""              # (HOUSE_FLASHHEAD_LINE_BY_NAME) the drawing service's line this sound is, when known
        self.n = 0                     # bytes of her voice so far
        self.pending: list = []
        self.air = None
        self.posted: list = []         # (posted at, pts0, bytes) for the line log and the tests
        self._tail = b""
        self._lock = threading.Lock()
        self._clock = clock
        self._post = post or self._http_post
        self._q: "queue.Queue" = queue.Queue()
        threading.Thread(target=self._drain, daemon=True, name="flashhead-ahead").start()

    def add(self, b: bytes) -> None:
        try:
            with self._lock:
                b = self._tail + bytes(b)
                k = len(b) // 2 * 2
                b, self._tail = b[:k], b[k:]
                for i in range(0, len(b), self.ROW_BYTES):
                    piece = b[i:i + self.ROW_BYTES]
                    off = self.n
                    self.n += len(piece)
                    if self.air is None:
                        self.pending.append((off, piece))
                    else:
                        self._send(off, piece)
        except Exception:  # noqa: BLE001 - the drawn head's trouble never touches her voice
            pass

    def start(self, air) -> None:
        with self._lock:
            self.air = air
            pending, self.pending = self.pending, []
            for off, piece in pending:
                self._send(off, piece)
            ahead = (self.n / 2.0 / self.sr)
            lead = float(air.air_at) - self._clock()
        _LINE["ahead_at_start_s"] = round(ahead, 2)
        print("drawn head: her sound goes to the player as it is made (%.2f s of it in hand, %.2f s before she is heard)"
              % (ahead, lead), file=sys.stderr, flush=True)

    def pts(self, off: int) -> float:
        """The stamp MouthAir gives the sample at byte offset `off` (air_at + pauses so far + offset, minus the sheet lead)."""
        a = self.air
        return float(a.air_at) + float(getattr(a, "gap_s", 0.0) or 0.0) + (off / 2.0) / float(self.sr) - sheet_lead_s()

    def _send(self, off: int, piece: bytes) -> None:
        if getattr(self, "mute", False):
            return                     # (ANNOUNCED, one road) the prepare road carries this line's sound
        p0 = round(self.pts(off), 4)
        self.posted.append((self._clock(), p0, len(piece)))
        item = {"air_at": self.air.air_at, "air_until": None, "sr": self.sr, "hop_ms": MOUTH_HOP_MS,
                "pts0": p0, "pcm16": base64.b64encode(piece).decode("ascii"), "speaker": _AIR_WHO}
        if self.fh_line and line_by_name_on():
            item["fh_line"] = self.fh_line
        self._q.put_nowait(item)

    def _http_post(self, item: dict) -> None:
        req = urllib.request.Request(MOUTH_URL, data=json.dumps(item).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=0.5).close()

    def _drain(self) -> None:
        while True:
            item = self._q.get()
            try:
                self._post(item)
                _LINE["ahead_posts"] = int(_LINE.get("ahead_posts") or 0) + 1
            except Exception as e:  # noqa: BLE001
                _LINE["ahead_posts_failed"] = int(_LINE.get("ahead_posts_failed") or 0) + 1
                if _LINE.get("ahead_error") is None:
                    _LINE["ahead_error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
                    print("drawn head: a sound post failed: %s: %s" % (type(e).__name__, e), file=sys.stderr, flush=True)


class _ReadAhead:
    """The voice's response read on its own thread as fast as the voice sends it; `read(n, timeout_s)` hands the player
    loop the same bytes in the same pieces and order (one inner read of n each), with the same starve rule (TimeoutError
    past timeout_s). `on_bytes` sees each piece first. Anything else (close, a reader's own fields) goes to the inner one."""

    is_turbo_reader = True                     # _http_read passes the starve timeout to read()

    def __init__(self, inner, n: int, on_bytes, on_eof=None) -> None:
        self._inner, self._n, self._on = inner, int(n), on_bytes
        self._on_eof = on_eof               # (a2 / b) the voice has made the whole line: called once, on a clean end only
        self._q: "queue.Queue" = queue.Queue()
        self._eof = False
        self._err: BaseException | None = None
        threading.Thread(target=self._run, daemon=True, name="voice-read-ahead").start()

    def _run(self) -> None:
        try:
            while True:
                b = _http_read(self._inner, self._n)
                if not b:
                    if self._on_eof is not None:
                        try:
                            self._on_eof()
                        except Exception:  # noqa: BLE001
                            pass
                    break
                try:
                    self._on(b)
                except Exception:  # noqa: BLE001
                    pass
                self._q.put(b)
        except BaseException as e:  # noqa: BLE001 - handed to the reader of the queue, like a broken body
            self._err = e
        finally:
            self._q.put(None)

    def read(self, n: int = -1, timeout_s: float | None = None) -> bytes:
        if self._eof:
            return b""
        try:
            b = self._q.get(timeout=timeout_s)
        except queue.Empty:
            raise TimeoutError("voice tail starve") from None
        if b is None:
            self._eof = True
            if isinstance(self._err, (OSError, TimeoutError)):
                raise self._err
            return b""
        return b

    def __getattr__(self, name):
        return getattr(self._inner, name)


_AIR_OPEN: float | None = None


def _air_arm(air_at: float) -> None:
    global _AIR_OPEN
    _AIR_OPEN = air_at


def _air_disarm() -> None:
    global _AIR_OPEN
    _AIR_OPEN = None


# HER MOUTH STOPS WITH HER VOICE (round 20, the User 2026-10-14, .101 round 19: "her lips moved on after the cut, to
# finish a chunk"; "Not worried about that but if easy would be nice"). A cut SIGTERMs this process group and her voice
# stops, but the sheet's rows already posted ahead (up to POST_AHEAD_S, a stamped piece) stayed in the mailbox, and fresh
# rows are "on the air" to the painter, so her mouth played them out over silence. On a signal a pack posts one last row,
# air_until = now with "cut": true; the mailbox (lib/mouth_mailbox) drops every row of this line after that instant,
# including any post still in flight, and her mouth closes on rest with her voice. The house never sends it (its
# :8099 shares the mailbox code). Kill: HOUSE_SPEAK_CUT_SHEET=0.
_LIVE_AIR: dict = {"air": None}


def cut_sheet_on() -> bool:
    return (not _HOUSE) and os.environ.get("HOUSE_SPEAK_CUT_SHEET", "1").strip().lower() not in (
        "0", "false", "no", "off")


def _mouth_cut() -> None:
    """Post the cut (see above). Never raises; at most 0.3 s."""
    air = _LIVE_AIR.get("air")
    # (a2, G2 drawn-4 11-25) the cut sheet is off on the house, so the drawn head never learned of a cut there and painted
    # her mouth on through the cut and a joined rest; with HOUSE_SPEAK_FLASHHEAD_READY on the cut is posted for the drawn head
    if air is None or not (cut_sheet_on() or _FLASHHEAD.get("ready")) or not MOUTH_URL:
        return
    try:
        item = {"air_at": air.air_at, "air_until": round(time.time(), 4), "cut": True, "speaker": _AIR_WHO}
        req = urllib.request.Request(MOUTH_URL, data=json.dumps(item).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=0.3).close()
        _LINE["sheet_cut"] = item["air_until"]
    except Exception:  # noqa: BLE001 - a cut that cannot be posted leaves the rows to run out, as before
        pass


def _air_sigterm(signum, frame):
    """rail-voice abort_mouth() does killpg on a name-interrupt, and Python's
    default SIGTERM handler exits WITHOUT running `finally` — so without this
    the gate keeps saying she is on the air after her voice is gone. The wall
    would leave her mouth moving over silence until the next turn."""
    _spoken_cut("cut")                               # (HOUSE_SPEAK_STALL_SOUND) a spoken stall film's sound stops now
    if _STORED_WAKE.get("line"):
        sw_proc = _STORED_WAKE.get("proc")
        if sw_proc is not None and sw_proc.poll() is None:
            try:
                sw_proc.terminate()
            except OSError:
                pass
        _announce(_STORED_WAKE["line"], "cancelled")
        sw_air = _STORED_WAKE.get("air_at") or time.time()
        sw_now = time.time()
        _stored_gate(_STORED_WAKE.get("text") or "", sw_air, sw_now, False)
        try:
            if (cut_sheet_on() or _FLASHHEAD.get("ready")) and MOUTH_URL:
                cut_item = {"air_at": sw_air, "air_until": round(sw_now, 4), "cut": True, "speaker": _AIR_WHO}
                req = urllib.request.Request(MOUTH_URL, data=json.dumps(cut_item).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                urllib.request.urlopen(req, timeout=0.3).close()
                _LINE["sheet_cut"] = cut_item["air_until"]
        except Exception:  # noqa: BLE001
            pass
        try:
            _mouth_cut()
        except Exception:  # noqa: BLE001
            pass
        _line_end(143, "signal %d" % signum)
        os._exit(143)
    if _hold_waiting():                              # a prepared line cancelled before it was released: no trace
        prep = _HOLD.get("prep")
        if prep is not None:
            prep.cancel()
            _announce(getattr(prep, "line", ""), "cancelled")  # (ANNOUNCED) the player drops it by name too
        os._exit(143)
    j = _JOIN.get("j")
    if j is not None and not j.played:               # (b) a joined rest stopped before it played: the drawing ends at it
        j.abandon()
    prep = _HOLD.get("prep")
    if prep is not None and _FLASHHEAD.get("ready") and not getattr(prep, "scheduled", True):
        prep.cancel()                                # (a2) a prepared line stopped before it went on the air
        _announce(getattr(prep, "line", ""), "cancelled")      # (ANNOUNCED) the player drops it by name too
    try:
        _page_line_stop()
        # An Audio8 stream on the air is cut at its server only with CRISSA_AUDIO8_CANCEL=1 (the User 2026-10-08):
        # measured, a cancel on engine 7b6a5a1 held its synthesis lock past two minutes, so the default lets the
        # server finish the line it was making while this process ends.
        if os.environ.get("CRISSA_AUDIO8_CANCEL", "0") in ("1", "true", "yes", "on"):
            try:
                import crissa_tts
                crissa_tts.cancel_audio8()
            except Exception:  # noqa: BLE001
                pass
        _mouth_air(False, air_at=_AIR_OPEN, air_until=time.time())
        _mouth_cut()                                 # round 20: her mouth stops with her voice
    finally:
        _line_end(143, "signal %d" % signum)
        os._exit(143)


def _mouth_air(on: bool, air_at: float | None = None,
               air_until: float | None = None, air_firm: bool = False) -> None:
    """UI + STT gate: true only while paplay is on the air, not during synthesis."""
    if RENDER_ONLY:
        return                          # nothing is on the air in this room
    try:
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        from audio_sink import mark_tts_gate

        mark_tts_gate(
            speaking=on,
            last_reply=(_AIR_TEXT or "")[:MOUTH_TEXT_CAP],
            extra_sec=0.4 if on else 0.0,
            who=_AIR_WHO,
            air_at=air_at if MOUTH_AIR else None,
            air_until=air_until if MOUTH_AIR else None,
            air_firm=bool(air_firm) if MOUTH_AIR else False,
            air_off=not MOUTH_AIR,
        )
    except Exception:
        pass
    if not on:
        _release_voice_cache()


VOICE_CACHE_URL = os.environ.get("HOUSE_VOICE_CACHE_URL",
                                 _house_value("voice_cache_release_url") if _HOUSE else "")


def _release_voice_cache() -> None:
    """Drop the ear's rolling PCM after this spoken turn. Best-effort. Outside the house there is no such ear
    (on a Mac :8190 is the voice pack's own speech-to-text, and every reply was posted to it - 2026-10-04)."""
    if not VOICE_CACHE_URL:
        return
    try:
        body = json.dumps(
            {"reply": (_AIR_TEXT or "")[:400], "who": _AIR_WHO or "crissa"}
        ).encode()
        req = urllib.request.Request(
            VOICE_CACHE_URL,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=1.5).read()
    except Exception:
        pass
# Pitch-preserving playback speed (User 2026-08-05: relaxed but FAST talking).
# The voice has no numeric pace control (instruct mode biases slower), so tempo is
# applied at playback via ffmpeg atempo. 1.0 = off. BAU sets a faster value
# via HOUSE_SPEAK_TEMPO on the ear-bridge unit.
# Default 1.2 BAU (the User 2026-08-05 / restore after 1.1 reject). Override via HOUSE_SPEAK_TEMPO.
def default_tempo(env: dict | None = None, health=None) -> float:
    """HOUSE_SPEAK_TEMPO when a spawner names it; else it follows the voice engine (the User 2026-10-06: every voice
    at 1.0x on Turbo): 1.0 when the voice server at VOICE_URL says it is Chatterbox Turbo, which already speaks at a
    natural pace, else the 1.2 law that was set for Cosy's slow one. Outside the house the conductor hands each
    line tempo 1.0 (the User 2026-10-08) and the fallback matches it. So a spawner that names no tempo changes on the
    swap and never before it. Kill: HOUSE_SPEAK_TEMPO_FOLLOWS_ENGINE=0 (always 1.2)."""
    e = os.environ if env is None else env
    v = str(e.get("HOUSE_SPEAK_TEMPO") or "").strip()
    if v:
        return float(v)
    if str(e.get("HOUSE_SPEAK_TEMPO_FOLLOWS_ENGINE", "1")).strip().lower() in ("0", "false", "no", "off"):
        return 1.2
    try:
        if health is None:
            health = voice_health(timeout=0.3)
        if str(health.get("engine") or "") == "chatterbox-turbo":
            return 1.0
    except Exception:  # noqa: BLE001  no answer: the old law
        pass
    return 1.2


TEMPO = default_tempo() if _HOUSE else float(os.environ.get("HOUSE_SPEAK_TEMPO", "1.0"))


def atempo_chain(tempo: float) -> str:
    """ffmpeg's atempo takes 0.5–100 per stage; chain stages for the
    Composer's ¼ / ⅛ playback (tempo × rate, 2026-09-13). Product == tempo."""
    tempo = float(tempo)
    stages = []
    while tempo < 0.5 - 1e-9:
        stages.append(0.5)
        tempo /= 0.5
    while tempo > 100.0 + 1e-9:
        stages.append(100.0)
        tempo /= 100.0
    stages.append(round(tempo, 6))
    return ",".join("atempo=%g" % s for s in stages)


# PLAY LOUDNESS (Composer 2026-09-17: "clip volume and Say textbox volume
# are so different … fix to louder version"). Measured on this box:
#   crissa (Say textbox)         I −18.5 LUFS, speech-median −17.2 dBFS
#   lila                          I −13.7 LUFS, speech-median −12.6 dBFS  (loud lila.wav)
#   harvest-1 follow-clip    I −11.0 LUFS, speech-median −13.9 dBFS
# Same paplay, same sink, same 100% boost. The gap is the PCM. Do not rewrite
# crissa.wav (locked take1). Boost only a QUIET buffer up to the harvest/lila
# band; never turn a loud clip down. Kill: HOUSE_SPEAK_MATCH_LOUD=0.
PLAY_TARGET_DB = float(os.environ.get("HOUSE_SPEAK_TARGET_DB", os.environ.get("HOUSE_LEVEL_TARGET_DB", "-26")))
# LEVEL BY ROLE (the User 2026-09-18 "level them … only quieted voice should be
# the board and announcer when Crissa or I am on the mic"): 759651c8 raised EVERY
# voice to the −13 band. Now Crissa/Lila keep the house band (raise only); the
# crew's board talk sits on the chatter band, cut allowed, and drops a further
# duck while the mic is live (lib/loudness). Kill HOUSE_SPEAK_CHATTER_DUCK=0.
PLAY_ALLOW_CUT = False
CHATTER_DUCK_ON = os.environ.get("HOUSE_SPEAK_CHATTER_DUCK", "1").strip().lower() not in ("0", "false", "off", "no")
HEAR_HEALTH_URL = os.environ.get("HOUSE_HEAR_HEALTH_URL", _house_value("hear_health_url") if _HOUSE else "")


def mic_live(timeout: float = 0.25) -> bool:
    """The room is on the mic: an ear session is open and not paused
    (:8194/health, the fields the glass polls). Fail closed = not live."""
    if not HEAR_HEALTH_URL:
        return False
    try:
        with urllib.request.urlopen(HEAR_HEALTH_URL, timeout=timeout) as r:
            h = json.load(r)
        return bool(h.get("session_open")) and not bool(h.get("paused"))
    except Exception:
        return False


def play_target_for(air_who: str) -> tuple[float, bool]:
    """(target_db, allow_cut) for this line's voice."""
    try:
        from loudness import target_for
    except ImportError:
        return PLAY_TARGET_DB, False
    live = CHATTER_DUCK_ON and mic_live()
    target, cut = target_for(air_who, mic_live=live)
    return target + level_match_offset(), cut


def level_match_offset() -> float:
    """HER VOICE AT THIS COMPUTER'S OWN LOUDNESS (the User 2026-10-26, lib/crissa_level): what Setup measured between
    this computer's alert sound and her lines at the microphone, added to the target in a pack; 0 on the house, with no
    measurement, or under CRISSA_LEVEL_MATCH=0."""
    if _HOUSE:
        return 0.0
    try:
        import crissa_level
        return float(crissa_level.offset_db(_crissa_home()))
    except Exception:  # noqa: BLE001 - a level never stops her line
        return 0.0
PLAY_MATCH_LOUD = os.environ.get("HOUSE_SPEAK_MATCH_LOUD", "1").strip().lower() not in (
    "0", "false", "off", "no",
)
_PLAY_LIMIT = 0.89          # −1.1 dBFS after makeup
_PLAY_DEADBAND_DB = 1.0     # harvest −13.9 stays put
_PLAY_MAX_GAIN = 2.0        # +6 dB cap (was +12: a 7.5 dB lift crushed peaks to −1 dB, 2026-09-18)

# CRISSA'S GAIN FOLLOWS THE LINE (the User 2026-09-30, "Crissa's voice is louder or quieter between her first reply and
# her last sentence"). A streamed line took ONE gain from its first 0.5-2 s and kept it. Measured on two of her real
# replies: the voice holds her level to the end of a 17 s line (no fade, unlike the CPU announcer), but her openings run
# 2-4 dB hotter than the rest, so every line was cut too far (3-6 dB under -26 after the first second), and her
# first clause and the rest - two calls, two gains - stepped 1-2 dB apart. The rider starts where the old gain did
# (the first sound is no later), re-measures the median of every voiced hop heard so far, and moves the gain toward
# the target at most FOLLOW_RATE_DB_S. Crissa only. OFF by default: HOUSE_SPEAK_FOLLOW_LINE=1 turns it on (the User
# switches it after he has heard it).
FOLLOW_LINE = os.environ.get("HOUSE_SPEAK_FOLLOW_LINE", "0").strip().lower() in ("1", "true", "on", "yes")
FOLLOW_RATE_DB_S = float(os.environ.get("HOUSE_SPEAK_FOLLOW_RATE_DB_S", "1.5"))
FOLLOW_WHO = frozenset({"crissa"})


class GainRider:
    """A gain that follows the line: starts at the prefill's gain, walks toward the speech median of everything
    heard so far, never faster than rate_db_s, inside the same floor / cap the fixed gain obeys."""

    def __init__(self, gain0: float, sr: int, *, target_db: float, allow_cut: bool,
                 rate_db_s: float = FOLLOW_RATE_DB_S, prefill: bytes = b""):
        self.sr, self.target_db, self.rate = sr, target_db, rate_db_s
        self.lo_db = 20.0 * math.log10(0.1 if allow_cut else 1.0)
        self.hi_db = 20.0 * math.log10(_PLAY_MAX_GAIN)
        self.g_db = 20.0 * math.log10(max(gain0, 1e-6))
        self.voiced: list[float] = []
        self._hear(prefill)

    def _hear(self, pcm: bytes) -> None:
        n = len(pcm) // 2
        if not n:
            return
        a = array.array("h")
        a.frombytes(pcm[: n * 2])
        hop = max(1, int(self.sr * 0.02))
        for i in range(0, n - hop, hop):
            acc = 0
            for x in a[i: i + hop]:
                acc += x * x
            rms = math.sqrt(acc / hop) / 32768.0
            if rms >= 0.02:
                self.voiced.append(rms)

    def want_db(self) -> float | None:
        if len(self.voiced) < 8:
            return None
        v = sorted(self.voiced)
        med_db = 20.0 * math.log10(v[len(v) // 2])
        return min(max(self.target_db - med_db, self.lo_db), self.hi_db)

    def feed(self, chunk: bytes) -> float:
        """The linear gain for this chunk (the chunk is counted before it is levelled)."""
        self._hear(chunk)
        want = self.want_db()
        if want is not None:
            step = self.rate * (len(chunk) / 2) / float(self.sr)
            self.g_db += max(-step, min(step, want - self.g_db))
        return 10.0 ** (self.g_db / 20.0)


def follow_rider(prefill: bytes, sr: int, gain0: float) -> "GainRider | None":
    """The rider for this line, or None (switched off, or not Crissa's voice)."""
    try:
        from loudness import who_of
    except ImportError:
        def who_of(w):
            return str(w or "").split("@")[0].strip().lower()
    if not (FOLLOW_LINE and PLAY_MATCH_LOUD and who_of(_AIR_WHO) in FOLLOW_WHO):
        return None
    if _setup_run_id():
        return None                          # ONE LEVEL THROUGH SETUP: the kept gain, never a moving one
    return GainRider(gain0, sr, target_db=PLAY_TARGET_DB, allow_cut=PLAY_ALLOW_CUT, prefill=prefill)


def _speech_med_rms(pcm: bytes, sr: int = 24000, floor: float = 0.02) -> float | None:
    """Median hop RMS of voiced 20 ms hops. None when the buffer is pad."""
    n = len(pcm) // 2
    if n < int(sr * 0.04):
        return None
    a = array.array("h")
    a.frombytes(pcm[: n * 2])
    hop = max(1, int(sr * 0.02))
    voiced: list[float] = []
    for i in range(0, n - hop, hop):
        acc = 0
        for x in a[i : i + hop]:
            acc += x * x
        rms = math.sqrt(acc / hop) / 32768.0
        if rms >= floor:
            voiced.append(rms)
    if len(voiced) < 8:
        return None
    voiced.sort()
    return voiced[len(voiced) // 2]


# ONE LEVEL THROUGH SETUP (round 17, the User 2026-10-13, .101 round 16: "substantial volume bump in mid speech";
# house-speak.err had each of Lila's lines levelled on its own - play-loud gain 0.33, 0.26, 0.23, 0.28, 0.29, up to
# 3 dB line to line - each gain read off that line's own first second). In a pack, while Setup runs
# (<state home>/init-run.json status "running"), a voice keeps ONE gain: the first line it says in that run is measured
# as before, its gain is kept in <state home>/run/setup-level.json under the run's id and the voice (who, engine and
# target), and every later line, piece and chunk of that voice in the run plays at that gain, so nothing steps from line
# to line or at a piece seam. Another run, the house, or a file that cannot be read: each line is measured, as before.
# Kill: CRISSA_SETUP_ONE_LEVEL=0. Round 19 (lib/loudness ONE LOUDNESS THROUGH SETUP): the coach's lines keep their gain
# in the same file under the same keys, read off a whole line, and that replaces this one (read off a line's start).
SETUP_LEVEL_FILE = "setup-level.json"
_LEVEL: dict = {"run": None, "key": None, "gain": None}


def _setup_level_on() -> bool:
    return not _HOUSE and os.environ.get("CRISSA_SETUP_ONE_LEVEL", "1").strip().lower() not in (
        "0", "off", "false", "no")


def _setup_run_id() -> str:
    """The id of the Setup run going on now in this pack ("" when none): Init's own state file, read once a process."""
    if _LEVEL["run"] is None:
        _LEVEL["run"] = ""
        if _setup_level_on():
            try:
                st = json.loads((_crissa_home() / "init-run.json").read_text(encoding="utf-8"))
                if isinstance(st, dict) and st.get("status") == "running":
                    _LEVEL["run"] = str(st.get("run_id") or "")
            except (OSError, ValueError):
                pass
    return _LEVEL["run"]


def _setup_level_key() -> str:
    try:
        from loudness import who_of
    except ImportError:
        def who_of(w):
            return str(w or "").split("@")[0].strip().lower()
    return "%s|%s|%.1f" % (who_of(_AIR_WHO), _LINE.get("engine") or "", PLAY_TARGET_DB)


def _setup_level_path() -> Path:
    return _crissa_home() / "run" / SETUP_LEVEL_FILE


def setup_level_gain() -> float | None:
    """The gain this voice keeps through the Setup run going on now, or None (no run, not kept yet, switched off)."""
    run = _setup_run_id()
    if not run:
        return None
    key = _setup_level_key()
    if _LEVEL["key"] == key and _LEVEL["gain"] is not None:
        return _LEVEL["gain"]
    try:
        d = json.loads(_setup_level_path().read_text(encoding="utf-8"))
        g = float((d.get("gains") or {})[key]) if d.get("run_id") == run else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        g = None
    if g is not None and 0.05 <= g <= _PLAY_MAX_GAIN:
        _LEVEL.update(key=key, gain=g)
        return g
    return None


def setup_level_keep(gain: float) -> None:
    """Keep the gain this voice's first Setup line was measured at, for the rest of the run (atomic write)."""
    run = _setup_run_id()
    if not run:
        return
    key = _setup_level_key()
    _LEVEL.update(key=key, gain=float(gain))
    try:                                     # round 19: the shared, locked write; a coach's whole line may replace it
        from loudness import setup_gain_keep, setup_one_loudness_on
    except ImportError:
        setup_gain_keep = None
    if setup_gain_keep is not None and setup_one_loudness_on():
        if setup_gain_keep(_crissa_home(), run, key, float(gain), "start"):
            print("play-loud: %s keeps gain %.2f for the rest of Setup" % (key, gain), file=sys.stderr, flush=True)
        return
    p = _setup_level_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or d.get("run_id") != run:
            d = {}
    except (OSError, ValueError):
        d = {}
    gains = dict(d.get("gains") or {}) if d else {}
    if key in gains:
        return                               # another line of this voice kept it first: that one stands
    gains[key] = round(float(gain), 4)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(".%s.%d.tmp" % (p.name, os.getpid()))
        tmp.write_text(json.dumps({"run_id": run, "gains": gains, "at": time.time()}) + "\n", encoding="utf-8")
        os.replace(tmp, p)
        print("play-loud: %s keeps gain %.2f for the rest of Setup" % (key, gain), file=sys.stderr, flush=True)
    except OSError as e:
        print("play-loud: Setup's one level not kept (%s)" % type(e).__name__, file=sys.stderr, flush=True)


# ONE GAIN PER VOICE OUTSIDE SETUP (round 20, the User 2026-10-14, .101 round 19: "volume went lower and higher" -
# Setup's lines held one gain, conversation lines were levelled one by one: 0.38, 0.33, ...). In a pack, outside a Setup
# run, a voice plays at ONE gain (lib/loudness ONE GAIN PER VOICE FOR THE SESSION): Setup's whole-line measure where it
# has one, else her first line's start, replaced once by the first whole line of hers with VOICE_LINE_MIN_S of speech
# (measured on a thread at the stream's end, at most LEVEL_LINE_CAP_S of it, so the tail's alignment never waits).
# The house: unchanged. Kill: CRISSA_VOICE_ONE_LEVEL=0.
_VLEVEL: dict = {"key": None, "gain": None}
LEVEL_LINE_CAP_S = 12.0


def _voice_level_on() -> bool:
    if _HOUSE or _setup_run_id():
        return False
    try:
        from loudness import voice_one_level_on
    except ImportError:
        return False
    return voice_one_level_on()


def voice_level_gain() -> float | None:
    """The one gain this voice keeps outside Setup, or None (none kept yet, the house, switched off)."""
    if not _voice_level_on():
        return None
    key = _setup_level_key()
    if _VLEVEL["key"] == key and _VLEVEL["gain"] is not None:
        return _VLEVEL["gain"]
    try:
        from loudness import voice_gain
        g, _how = voice_gain(_crissa_home(), key)
    except Exception:  # noqa: BLE001 - an unreadable level measures the line, as before
        g = None
    if g is not None:
        _VLEVEL.update(key=key, gain=g)
    return g


def _level_keep(gain: float) -> None:
    """A line's first measure: Setup's one level in a Setup run, else the voice's one level (round 20)."""
    setup_level_keep(gain)
    if not _voice_level_on():
        return
    key = _setup_level_key()
    _VLEVEL.update(key=key, gain=float(gain))
    try:
        from loudness import voice_gain_keep
        if voice_gain_keep(_crissa_home(), key, float(gain), "start"):
            print("play-loud: %s keeps gain %.2f for the session" % (key, gain), file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001
        pass


def level_line(pcm: bytes, sr: int) -> None:
    """A whole line of hers just made: its measure becomes the voice's one gain where only a line's start stood
    (Setup's file in a Setup run, the session's outside one). Never on the house."""
    if _HOUSE or not pcm or not PLAY_MATCH_LOUD:
        return
    try:
        import loudness as L
        if L.voiced_s(pcm, sr) < L.VOICE_LINE_MIN_S:
            return
        g = L.line_gain(pcm, sr, PLAY_TARGET_DB)
        if g is None:
            return
        g = min(max(g, L.MIN_GAIN if PLAY_ALLOW_CUT else 1.0), L.MAX_GAIN)
        key, home, run = _setup_level_key(), _crissa_home(), _setup_run_id()
        if run:
            if (_setup_level_on() and L.setup_one_loudness_on() and L.setup_gain(home, run, key)[1] != "line"
                    and L.setup_gain_keep(home, run, key, g, "line")):
                print("play-loud: %s keeps gain %.2f for the rest of Setup (a whole line)" % (key, g),
                      file=sys.stderr, flush=True)
            return
        if _voice_level_on() and L.voice_gain(home, key)[1] != "line" and L.voice_gain_keep(home, key, g, "line"):
            print("play-loud: %s keeps gain %.2f for the session (a whole line)" % (key, g), file=sys.stderr, flush=True)
    except Exception as e:  # noqa: BLE001 - a level never stops her line
        print("play-loud: the whole line was not measured (%s)" % type(e).__name__, file=sys.stderr, flush=True)


def level_line_bg(pcm: bytes, sr: int) -> None:
    if _HOUSE or not pcm:
        return
    cap = int(LEVEL_LINE_CAP_S * sr) * 2
    threading.Thread(target=level_line, args=(bytes(pcm[:cap]), sr), name="level-line", daemon=True).start()


def boost_play_pcm(pcm: bytes, sr: int = 24000, gain: float | None = None
                   ) -> tuple[bytes, float]:
    """Raise quiet PCM to PLAY_TARGET_DB speech-median. Same sample count.

    `gain` set: apply that linear gain (stream chunks after the first measure).
    Returns (pcm, gain_used). gain 1.0 = unchanged bytes when possible.
    While a pack's Setup runs, a voice's first measured gain is kept for the run (ONE LEVEL THROUGH SETUP)."""
    if not pcm or not PLAY_MATCH_LOUD:
        return pcm, 1.0
    measured = gain is None
    kept = None
    session = None
    if gain is None:
        kept = gain = setup_level_gain()
    if gain is None:
        session = kept = gain = voice_level_gain()          # round 20: the voice's one gain outside Setup
    if gain is None:
        med = _speech_med_rms(pcm, sr)
        if med is None or med <= 0:
            return pcm, 1.0
        med_db = 20.0 * math.log10(med)
        if med_db >= PLAY_TARGET_DB - _PLAY_DEADBAND_DB and not (
                PLAY_ALLOW_CUT and med_db > PLAY_TARGET_DB + _PLAY_DEADBAND_DB):
            _level_keep(1.0)
            return pcm, 1.0
        gain = 10.0 ** ((PLAY_TARGET_DB - med_db) / 20.0)
        gain = min(max(gain, 0.1 if PLAY_ALLOW_CUT else 1.0), _PLAY_MAX_GAIN)
        _level_keep(gain)
    if 0.98 <= gain <= 1.02:
        return pcm, 1.0
    n = len(pcm) // 2
    a = array.array("h")
    a.frombytes(pcm[: n * 2])
    lim = _PLAY_LIMIT * 32767.0
    out = array.array("h")
    for x in a:
        y = float(x) * gain
        if y > lim or y < -lim:
            y = lim * math.tanh(y / lim)
        if y > 32767.0:
            y = 32767.0
        elif y < -32767.0:
            y = -32767.0
        out.append(int(round(y)))
    if measured:
        print("play-loud gain=%.2f target=%.1f dB%s" % (
            gain, PLAY_TARGET_DB, " (the session's one level)" if session is not None else
            (" (Setup's one level)" if kept else "")), flush=True)
    return out.tobytes(), gain


def stretch_pcm(pcm: bytes, sr: int, tempo: float) -> bytes:
    """The buffered path's atempo: the whole clip through ffmpeg once, before
    paplay, so tempo (and the Composer's rate) apply there too. Measured
    2026-09-13: "Bob is better" with align-whole-line-first on played at
    the voice's speed while the dial said 0.6 — the short consonants then fell
    under MIN_HOLD and merged away ("failed to articulate")."""
    if not pcm or abs(float(tempo) - 1.0) < 0.01:
        return pcm
    try:
        r = subprocess.run(
            ["ffmpeg", "-loglevel", "quiet", "-f", "s16le", "-ar", str(sr), "-ac", "1",
             "-i", "pipe:0", "-filter:a", atempo_chain(tempo), "-f", "s16le", "pipe:1"],
            input=pcm, capture_output=True, timeout=60,
        )
        return r.stdout if r.returncode == 0 and r.stdout else pcm
    except Exception:  # noqa: BLE001  — fail open: the raw clip still plays
        return pcm


# DUCK THE OTHERS (the User 2026-09-13 05:4x: "half mute the background when this
# player is playing"). House speakers already take turns on the speech lock;
# what can talk over the Composer's audio is the gateways' own TTS. While a
# Composer-spawned line (Say, tiles drill) plays, every sink input already on
# the speech sink is set to HOUSE_SPEAK_DUCK_PCT (the conductor passes 50;
# 0 = off) and restored on exit. Our own paplay arrives after the snapshot.
def sink_index(name: str) -> str | None:
    za = _za()
    if za is not None:
        return za.sink_index(name)
    try:
        out = subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return None
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1] == name:
            return parts[0]
    return None


def parse_sink_inputs(text: str) -> list[dict]:
    """[{index, sink, volume_pct, name}] from `pactl list sink-inputs`."""
    here = Path(__file__).resolve().parent.parent / "lib"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    from audio_sink import parse_sink_inputs as _parse
    return _parse(text)


def _boost_paplay(sink: str) -> None:
    """Own thread: WirePlumber restores paplay at the last duck (0.125)."""
    here = Path(__file__).resolve().parent.parent / "lib"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    from audio_sink import boost_paplay
    try:
        boost_paplay(sink, pct=100, wait_s=2.0)
    except Exception:  # noqa: BLE001
        pass


def _boost_stream(za, sink: str, stream) -> None:
    """Own thread: the shim's boost, pinned to THIS line's player by pid."""
    try:
        za.boost_player(sink, pct=100, timeout_s=2.0, stream=stream)
    except Exception:  # noqa: BLE001
        pass


class _ShimPlayer:
    """A crissa_audio Stream in the shape voice_stream_play / paplay() already
    drive (`.stdin.write/close`, `.wait`, `.poll`, `.kill`), so the air clock's
    loops are untouched. A write to a player that has gone raises
    BrokenPipeError, exactly as a Popen's stdin does — that is what stops
    MouthAir being fed for a line nobody hears."""

    class _In:
        def __init__(self, stream):
            self._s = stream

        def write(self, chunk: bytes) -> None:
            if not self._s.write(chunk):
                raise BrokenPipeError("player gone")

        def close(self) -> None:
            self._s.end()

    def __init__(self, stream):
        self._s = stream
        self.stdin = self._In(stream)
        self.pid = stream.pid

    def poll(self):
        return self._s.poll()

    def wait(self, timeout: float | None = None) -> int:
        return self._s.wait(timeout)

    def kill(self) -> None:
        self._s.kill()


class Ducked:
    def __init__(self, sink: str, pct: int):
        self.sink, self.pct, self.was = sink, int(pct), []
        self._za_duck = None

    def __enter__(self):
        if self.pct <= 0 or self.pct >= 100:
            return self
        za = _za()
        if za is not None:
            # duck_others keeps this class's rules: 0 and >= 100 are off, and
            # the player itself is never ducked (restoring it muted the next line).
            self._za_duck = za.duck_others(self.sink, self.pct).__enter__()
            n = len(self._za_duck._was)
            if n:
                print("ducked %d sink input(s) to %d%%" % (n, self.pct), flush=True)
            return self
        here = Path(__file__).resolve().parent.parent / "lib"
        if str(here) not in sys.path:
            sys.path.insert(0, str(here))
        from audio_sink import is_paplay_input, list_sink_inputs
        idx = sink_index(self.sink)
        try:
            lst = list_sink_inputs()
        except Exception:  # noqa: BLE001
            return self
        for si in lst:
            if idx is not None and si["sink"] != idx:
                continue
            if is_paplay_input(si):
                continue  # never duck the mouth — restore would mute the next line
            if si["volume_pct"] is None:
                continue
            self.was.append((si["index"], si["volume_pct"]))
            subprocess.run(["pactl", "set-sink-input-volume", si["index"], "%d%%" % max(0, min(100, self.pct))], capture_output=True, timeout=5)
        if self.was:
            print("ducked %d sink input(s) to %d%%" % (len(self.was), self.pct), flush=True)
        return self

    def __exit__(self, *exc):
        if self._za_duck is not None:
            d, self._za_duck = self._za_duck, None
            d.__exit__(*exc)
            return False
        for index, pct in self.was:
            subprocess.run(["pactl", "set-sink-input-volume", index, "%d%%" % pct], capture_output=True, timeout=5)
        self.was = []
        return False


# HER VOICE IS IN THE PLAYER'S PIPE WHEN ITS WRITE RETURNS (2026-10-13, round 17 on .101: in conversation her mouth ran
# ~0.5 s ahead of her voice, by a different amount on each line, while the tester's sentence was in sync). The player's
# stdin was a default Popen pipe, which Python buffers: a write smaller than the buffer stays in this process until the
# buffer fills. Measured on this machine (tests/test_voice_pipe_flush_20261013.py: 48 hops of 1000 bytes, 20.8 ms apart,
# into this pipe, a timestamping reader at the far end): Python 3.12.13 gives the pipe its st_blksize, 4096 bytes, and
# the hops arrived 4000 bytes at a time, the first 83.5 ms after its write (an 8192-byte buffer, 3.12's
# io.DEFAULT_BUFFER_SIZE: 8000 at a time, 167 ms); Python 3.14.4 gives it 131072 bytes, and the 1 s line arrived whole
# at its close, its first hop 979 ms after its write. Flushed: every hop within 0.1 ms. The sheet stamps each row by the
# bytes WRITTEN, and round 17's stamp hold kept the sink 80 ms from dry by that count, so the sink ran dry while the
# hold thought it fed it and every row after the hold led her voice (the same test, a held line through
# voice_stream_play against a simulated server: 43 ms under PipeWire's rule and 188 ms under PulseAudio's for a 0.42 s
# hold; 0.1 ms flushed). The drill and Setup play a whole file (no pipe): in sync. Every write into the player and into
# the tempo stage is flushed now; BufferedWriter.flush also finishes a short write, where a raw (bufsize=0) write could
# stop part-way. THE HOUSE TOO: rail-voice's ear bridge runs this script on /usr/bin/python3 (3.14 here since April), so
# the house's replies went to the player in pieces of up to 131072 bytes (2.7 s of 24 kHz audio), a shorter line whole
# at its close, while the Composer's own Says run on the conductor's 3.12 (4096). Both go as written now: on the wall
# her voice starts sooner after a reply opens and her rows sit on it. Audio8's chunks and the crissa_audio shim already
# flushed. Kill: HOUSE_SPEAK_PIPE_FLUSH=0 (round 17's buffering, on the next line).
def pipe_flush_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_PIPE_FLUSH", "1").strip().lower() not in ("0", "false", "no", "off")


# (b30, 12-16 the 7.1 s silence in r52610-2-p4: her player ran dry mid-line with the voice already made) THE WRITE TIMES:
# every write into her player is timed (how long it blocked) and the air clock records, per write, when it came, the gap
# since the one before, the bytes and how much voice was queued ahead of the ear before it (negative = dry). The line log
# gets a summary + the notable writes (a block, a wait, a low queue) + every 10th, capped, so the next real reading names
# the step that went still: the write itself (the player / sink stalled) or the wait before it (the voice reader).
# HOUSE_SPEAK_WRITE_TIMES, default 1; 0 = no record.
WRITE_TIMES_CAP = 120          # notable writes kept per line; and as many sampled ones
WRITE_SLOW_S = 0.05            # a write that blocked this long is notable
WRITE_WAIT_S = 0.5             # this long since the write before is notable
WRITE_LOW_S = 0.5              # less voice than this queued ahead of the ear is notable
_LAST_WRITE: list = [0.0, 0.0, 0]    # [start, seconds blocked, bytes] of the last write into her player


def write_times_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_WRITE_TIMES", "1").strip().lower() not in ("0", "false", "no", "off", "")


class _FlushedPipe:
    """A Popen stdin whose every write is in the reader's pipe before write() returns. BufferedWriter.flush finishes a
    short write; a raw (bufsize=0) write can stop part-way and lose half a sample, which turns her voice to noise."""

    def __init__(self, f):
        self._f = f

    def write(self, b) -> int:
        t = time.time()
        n = self._f.write(b)
        self._f.flush()
        _LAST_WRITE[0], _LAST_WRITE[1], _LAST_WRITE[2] = t, time.time() - t, len(b)      # (b30 WRITE TIMES) cheap: 3 numbers
        return n

    def __getattr__(self, name):
        return getattr(self._f, name)


def _flushed(f):
    """`f` handing every write to its reader at once (the default); `f` as it was with HOUSE_SPEAK_PIPE_FLUSH=0."""
    if f is None or isinstance(f, _FlushedPipe) or not pipe_flush_on():
        return f
    return _FlushedPipe(f)


def _pipe_player(argv: list, env: dict | None = None) -> subprocess.Popen:
    """A raw player reading her voice on its stdin (the streamed path's player), every write handed over at once."""
    p = subprocess.Popen(argv, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    p.stdin = _flushed(p.stdin)
    return p


def _tempo_filter(sr: int, tempo: float) -> subprocess.Popen | None:
    """ffmpeg atempo stage between the voice's PCM and paplay; None when tempo==1."""
    if abs(tempo - 1.0) < 0.01:
        return None
    p = subprocess.Popen(
        ["ffmpeg", "-loglevel", "quiet", "-f", "s16le", "-ar", str(sr), "-ac", "1",
         "-i", "pipe:0", "-filter:a", atempo_chain(tempo), "-f", "s16le", "pipe:1"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    p.stdin = _flushed(p.stdin)          # her voice goes into the tempo stage as it is written too (2026-10-13)
    return p


# THE WHOLE LINE IS ALIGNED WHEN THE VOICE HAS MADE IT, NOT WHEN THE PLAYER HAS NEARLY PLAYED IT (NN, .101 2026-10-11).
# A streamed voice with no sentence stamps (Pocket, the pack's CPU voice) is read as fast as the player drains its
# pipe: at tempo 1.0 there is no ffmpeg stage, so the read loop runs at playback pace and the whole-line alignment
# was asked for only when the last bytes went into the player, about 2 s before the line ENDED. Every hop before
# that was the letter clock - the lip-sync test line (7.5 s) spoke on it for its first ~5.5 s, and a line cut short
# never got an alignment at all ("aligned" in the line log named only its tail). On .101 Pocket had made the 7.5 s
# test line 3.0 s into its air, while the paced read ends about 1.9 s before the line ends (a 64 KB pipe, 1.4 s of
# audio, plus paplay's 0.5 s buffer; an estimate, not a measurement), so the stamp lands about 2.5 s earlier there,
# and a line cut after the voice finished it still gets one. The stream is read on its own thread
# (lib/turbo_stream.TurboReader, the reader the Turbo stamps use) and the whole line is aligned the moment the
# voice's last chunk arrives. A body that is not chunked, a Turbo line with stamps, or the house: unchanged.
# On in a pack, off on the house (its replies carry Turbo's sentence stamps); HOUSE_MOUTH_ALIGN_EARLY=1|0 forces it.
def align_early_on() -> bool:
    raw = os.environ.get("HOUSE_MOUTH_ALIGN_EARLY", "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return not _HOUSE


class _EarlyClock:
    """The whole streamed line, collected as it arrives on the reader thread; `attach(air)` aligns it once the
    voice has finished (the reader's EOF), off the audio path. Never raises into the line.

    With `marks` (Pocket's piece marks, round 11): each piece is aligned the moment its end mark arrives (a _MarkClock),
    so the sheet is stamped piece by piece while the voice is still making the rest; the whole line is aligned at the
    end only when a piece failed or no mark came (an older voice server)."""

    def __init__(self, resp, marks: bool = False):
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        import turbo_stream
        self.whole = bytearray()
        self.attached = False
        self.mc = _MarkClock(int(resp.headers.get("X-Sample-Rate") or 24000)) if marks else None
        self._last_end = 0
        self.reader = turbo_stream.TurboReader(resp, on_piece=self._got,
                                               on_mark=self._mark if self.mc is not None else None)

    def _got(self, index, start, end, data) -> None:
        first = not self.whole
        self.whole.extend(data)                      # the reader thread only; read after `done`
        if first:
            try:
                self.t_first = time.monotonic()      # Pocket's pace: audio made per second from its first audio
            except Exception:  # noqa: BLE001
                pass
        self.t_last = time.monotonic()               # (77 11-28) when the voice's latest audio came (pocket_pace_made_on)

    def _mark(self, index, end, text) -> None:
        start, self._last_end = self._last_end, int(end)
        self.mc.marked(int(index), start, int(end), bytes(self.whole[start:end]), text)

    def attach(self, air: "MouthAir") -> None:
        self.attached = True
        if self.mc is not None:
            self.mc.attach(air)

        def _go():
            try:
                self.reader.done.wait()
                if self.mc is not None and not self.reader.error and getattr(self, "t_first", None) and not _HOUSE:
                    # (77 11-28, his Wall 10:15: a queued piece read 0.99x though Pocket's own log made it at 4.1x) the
                    # wait above ends when the line is ATTACHED (put on the air), not when the voice finished; a piece
                    # queued behind another counted its wait to play as making time. HOUSE_SPEAK_POCKET_PACE_MADE=1: the
                    # pace is measured to the voice's last audio. Off = today.
                    _end_t = getattr(self, "t_last", None) if pocket_pace_made_on() else None
                    secs = (float(_end_t) if _end_t is not None else time.monotonic()) - self.t_first
                    if _end_t is not None:
                        _LINE["pocket_made_s"] = round(secs, 2)
                    if secs > 0.5:
                        # round 19: what Pocket MADE, the quiet its seams dropped included (the stream's `cut`); its
                        # pace is how fast it makes, and cutting silence it made never made it slower
                        _made = len(self.whole) + int(getattr(self.reader, "cut", 0) or 0)
                        _pace = _made / 2.0 / float(self.mc.sr or 24000) / secs
                        _LINE["pocket_pace"] = round(_pace, 2)
                        _made_s = _made / 2.0 / float(self.mc.sr or 24000)
                        if pocket_pace_made_on() and _made_s < POCKET_PACE_SAVE_MIN_S:
                            # (ae's N3) a line this short says little of Pocket's pace, and the saved number delays her
                            # next first word (_pocket_first_wait): not saved
                            _LINE["pocket_pace_not_saved"] = "short (%.1f s)" % _made_s
                        else:
                            self._save_after = _pace     # saved with the pieces' margins once they are all stamped
                if self.reader.error or not self.whole or not mouth_align_on():
                    return                       # the end of the line keeps its own (fail-open) path
                done = self.mc is not None and self.mc.finish(bytes(self.whole))
                if getattr(self, "_save_after", None) is not None:
                    late = [p[1] - p[2] for p in (_LINE.get("pieces") or [])[1:] if p[1] > p[2]]
                    save_pocket_pace(self._save_after, max(late) if late else 0.0)
                if done:
                    return                       # every piece stamped as it came; nothing left to align
                if self.mc is not None and self.mc._fell_back:
                    return                       # the mark clock already aligned the whole line
                air.arm_clock(bytes(self.whole), _AIR_TEXT, tempo=TEMPO)
            except Exception as e:  # noqa: BLE001
                print("mouth clock: early alignment off for this line (%s: %s)" % (type(e).__name__, e),
                      file=sys.stderr, flush=True)
        threading.Thread(target=_go, daemon=True, name="early-clock").start()


def _early_clock_for(resp, marks: bool = False):
    """An _EarlyClock reading `resp`, or None (switched off, or the body is not chunked). Never raises."""
    try:
        if not align_early_on():
            return None
        if str(resp.headers.get("Transfer-Encoding") or "").strip().lower() != "chunked":
            return None
        marks = bool(marks) and str(resp.headers.get("X-Voice-Engine") or "").strip().lower() == "pocket"
        ec = _EarlyClock(resp, marks=marks)
        _LINE["align_early"] = True
        if marks:
            _LINE["piece_marks"] = True
        return ec
    except Exception as e:  # noqa: BLE001
        print("mouth clock: early alignment off for this line (%s: %s)" % (type(e).__name__, e),
              file=sys.stderr, flush=True)
        return None


def _piece_clock_for(sent: str, resp, sr: int):
    """(clock, reader) when sentence stamps are on and the streamed voice is Turbo, else None. Never raises."""
    try:
        if not (align_pieces_on() and voice_is_turbo() and mouth_align_on()):
            return None
        lib = Path(__file__).resolve().parent.parent / "lib"
        if str(lib) not in sys.path:
            sys.path.insert(0, str(lib))
        import turbo_stream
        cut = turbo_stream.pieces(sent.strip(), turbo_stream.min_piece_chars())
        if not cut:
            return None
        strip = getattr(_SP, "strip_bracket_tags", None) if _SP is not None else None
        texts = [(strip(t)[0] if strip else t) for t in cut]
        pc = _PieceClock(texts, sr)
        _LINE["piece_count"] = len(texts)          # NOT "pieces": that key is the per-piece LIST the clock note reads (11-09: an int there raised at air.close and held the speech lock)
        return pc, turbo_stream.TurboReader(resp, on_piece=pc.arrived)
    except Exception as e:  # noqa: BLE001
        print("mouth clock: sentence stamps off for this line (%s: %s)" % (type(e).__name__, e),
              file=sys.stderr, flush=True)
        return None


class _PieceClock:
    """Turbo's sentences, stamped one by one as they arrive (HOUSE_MOUTH_ALIGN_PIECES, the User 2026-10-10).

    `arrived` runs on the reader thread for each finished piece; one worker aligns them in order (rail-align
    takes one line at a time anyway) and hands the stamped prefix to the line's MouthAir. A piece count that
    does not match the cut, a failed alignment or a broken stream falls back to the whole-line alignment at
    the end, which is exactly the old path."""

    def __init__(self, texts: list[str], sr: int):
        self.texts = list(texts)
        self.sr = int(sr or 24000)
        self.raw = bytearray()
        self.ends: list[int] = []
        self.words: dict[int, list] = {}
        self.ms: list[float] = []
        self.air: "MouthAir | None" = None
        self.failed = False
        self.mismatch = False
        self.ended = False
        self.whole: bytes | None = None
        self._fell_back = False
        self._lock = threading.Lock()
        self.first = threading.Event()
        self._q: "queue.Queue" = queue.Queue()
        threading.Thread(target=self._work, daemon=True, name="piece-clock").start()

    def arrived(self, idx: int, start: int, end: int, pcm: bytes) -> None:
        self.raw.extend(pcm)
        self.ends.append(end)
        if idx >= len(self.texts):
            self.mismatch = True
            return
        self._q.put((idx, start, bytes(pcm)))

    def _work(self) -> None:
        while True:
            idx, start, pcm = self._q.get()
            if self.failed or self.mismatch:
                self.first.set()
                continue
            try:
                body = json.dumps({"text": self.texts[idx], "sr": self.sr,
                                   "pcm16_b64": base64.b64encode(pcm).decode("ascii")}).encode()
                req = urllib.request.Request(MOUTH_ALIGN_URL, data=body,
                                             headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=8.0) as r:
                    out = json.loads(r.read())
                if not out.get("ok"):
                    raise RuntimeError(out.get("error") or "align refused")
                off = start / 2.0 / float(self.sr)
                self.words[idx] = [dict(w, a=w["a"] + off, b=w["b"] + off,
                                        chars=[dict(c, a=c["a"] + off, b=c["b"] + off)
                                               for c in (w.get("chars") or [])] or None)
                                   for w in out["words"]]
                self.ms.append(float(out.get("ms") or 0.0))
                self.commit()
            except Exception as e:  # noqa: BLE001
                self.failed = True
                print("mouth clock: sentence %d align failed (%s: %s), the whole line will align"
                      % (idx + 1, type(e).__name__, e), file=sys.stderr, flush=True)
                self.fallback()
            finally:
                if idx == 0:
                    self.first.set()

    def commit(self) -> None:
        with self._lock:
            air = self.air
            if air is None or self.failed or self.mismatch or self._fell_back:
                return
            k = 0
            while k in self.words:
                k += 1
            if k == 0:
                return
            words = [w for i in range(k) for w in self.words[i]]
            air.set_piece_clock(bytes(self.raw[:self.ends[k - 1]]), " ".join(self.texts[:k]), words,
                                partial=k < len(self.texts) or bool(getattr(self, "more", False)), tempo=TEMPO,
                                note="%d of %d, %.0f ms last" % (k, len(self.texts), self.ms[-1] if self.ms else 0))

    def attach(self, air: "MouthAir") -> None:
        self.air = air
        self.commit()

    def end(self, whole: bytes, reader=None) -> None:
        """The stream is over. Fall back now when the cut and the chunks disagree or a sentence failed."""
        self.whole = whole
        self.ended = True
        got = len(reader.ends) if reader is not None else len(self.ends)
        if reader is not None and getattr(reader, "error", None):
            self.mismatch = True
        if got != len(self.texts):
            self.mismatch = True
        if self.mismatch or self.failed:
            self.fallback()

    def fallback(self) -> None:
        with self._lock:
            air, whole = self.air, self.whole
            if self._fell_back or air is None or whole is None:
                return
            self._fell_back = True
        air._clock_text = None
        air._clock_partial = False
        air.arm_clock(whole, _AIR_TEXT, tempo=TEMPO)


# POCKET'S PIECES ARE STAMPED AS THEY ARE MADE (round 11, the .101 lips, 2026-10-12: "lips are trying but not close").
# The early clock (NN) aligns a Pocket line only once Pocket has made all of it: on .101 a 375-character answer was
# aligned 13.75 s into its 25.7 s, so its first half spoke on the letter clock (22 % against his marks where the aligned
# clock scores 58 %). Pocket cuts the line into ~80-character chunks itself; asked for "marks", it names each chunk's
# end in the stream (lib/turbo_stream piece marks), and each chunk is aligned against its own text the moment it has
# all arrived - the same job as Turbo's sentence stamps, on Pocket's own cut. On in a pack (with the early clock), never
# on the house (Turbo); HOUSE_MOUTH_POCKET_MARKS=1|0 forces it. A server that sends no marks: today's early clock.
def pocket_marks_on() -> bool:
    raw = os.environ.get("HOUSE_MOUTH_POCKET_MARKS", "").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw not in ("1", "true", "yes", "on") and not align_early_on():
        return False
    return _main_name() == "pocket"


# ONE LINE PER PIECE, ONCE (round 17, 2026-10-13): the piece worker and the end of the stream (finish) both commit, and
# each read `_said` before either set it, so a one-piece line logged its piece twice ("pieces": [[1, 0.45, ...],
# [1, 0.46, ...]]: both one-piece lines of the round-17 bench at Pocket's free pace). The duplicate counted as a LATER
# piece that was late, so the next line's round-13 wait (_pocket_first_wait) held her first word 0.8 s for nothing: first
# sound 1.47 s on that line against 0.65-0.67 s on the others. The check and the note are one step now. Kill:
# HOUSE_SPEAK_PIECE_ONCE=0.
PIECE_ONCE = os.environ.get("HOUSE_SPEAK_PIECE_ONCE", "1").strip().lower() not in ("0", "false", "no", "off")


class _MarkClock(_PieceClock):
    """Pocket's chunks as pieces: the texts arrive with the marks, in order, so the cut is never guessed."""

    def __init__(self, sr: int):
        super().__init__([], sr)
        self.more = True                 # the stream is still open: later chunks keep the letter clock
        self._say_lock = threading.Lock()
        self.voice_at: dict = {}         # piece index -> seconds into its own audio where her voice begins (round 17)

    def marked(self, idx: int, start: int, end: int, pcm: bytes, text: str) -> None:
        if idx != len(self.texts) or not str(text).strip():
            self.mismatch = True         # out of order or empty: the whole line aligns at the end
            return
        self.texts.append(str(text))
        self.arrived(idx, start, end, pcm)       # to the aligner first: the onset below must not delay its stamp
        if not _HOUSE:
            self.voice_at[idx] = _voice_onset_s(pcm, self.sr)

    def commit(self) -> None:
        super().commit()
        if PIECE_ONCE:
            with self._say_lock:
                self._say()
        else:
            self._say()

    def _say(self) -> None:
        air = self.air
        k = 0
        while k in self.words:
            k += 1
        if air is None or k <= getattr(self, "_said", 0) or self.failed or self.mismatch:
            return
        # one line per stamped piece: when it landed against when its audio plays (heard seconds from the first sample)
        bps = 2.0 * float(self.sr) * float(TEMPO or 1.0)
        for i in range(getattr(self, "_said", 0), k):
            a = (self.ends[i - 1] if i else 0) / bps
            b = self.ends[i] / bps
            # when it is heard, the pauses before it included (sheet_gaps_on: a dry player moved it later)
            try:
                g = float(air._gap_at(int(a * 1000.0 / MOUTH_HOP_MS)))
            except Exception:  # noqa: BLE001
                g = 0.0
            a, b = a + g, b + g
            at = time.time() - float(air.air_at)
            print("mouth clock: piece %d stamped %.2fs into the line (its audio %.2f-%.2fs)"
                  % (i + 1, at, a, b), file=sys.stderr, flush=True)
            if not isinstance(_LINE.get("pieces"), list):
                _LINE["pieces"] = []
            if not _HOUSE and len(_LINE["pieces"]) < 40:
                # the line log keeps each piece's margin (round 12): [piece, stamped s, its audio from, to]; a stamp
                # after its audio began spoke that much on the letter clock
                _LINE["pieces"].append([i + 1, round(at, 2), round(a, 2), round(b, 2)])
                v = self.voice_at.get(i)
                if v is not None:
                    # round 17: when her VOICE in this piece is heard (its own lead-in quiet and any silence held for its
                    # stamp included), so the line can say how long her voice, not the piece's first sample, ran unstamped
                    a0 = (self.ends[i - 1] if i else 0) / bps
                    try:
                        gv = float(air._gap_at(int((a0 + v / float(TEMPO or 1.0)) * 1000.0 / MOUTH_HOP_MS)))
                    except Exception:  # noqa: BLE001
                        gv = g
                    _LINE.setdefault("piece_voice", []).append([i + 1, round(a0 + v / float(TEMPO or 1.0) + gv, 2)])
        self._said = k

    def finish(self, whole: bytes, wait_s: float = 8.0) -> bool:
        """The stream is over. True when every chunk is stamped (the final commit says the line is whole)."""
        self.whole = whole
        self.ended = True
        t0 = time.time()
        while time.time() - t0 < wait_s and not (self.failed or self.mismatch) and len(self.words) < len(self.texts):
            time.sleep(0.02)
        if self.failed or self.mismatch or not self.texts or len(self.words) < len(self.texts) \
                or (self.ends and self.ends[-1] != len(whole)):
            return False
        self.more = False
        self.commit()
        return True


# A SLOW POCKET WAITS A BEAT FOR ITS FIRST STAMP (round 13, .101 under load: "lips falling behind on reading", 3 of a
# 5-piece reading's pieces playing before their stamps). A piece is stamped only once Pocket has made all of it; on a
# busy CPU Pocket runs barely ahead of the player, so every early piece plays unstamped. When her last Pocket line (kept
# in the logs folder, younger than POCKET_PACE_AGE_S) was slow (under POCKET_SLOW_PACE x real time) or had a piece after
# the first play more than POCKET_LATE_S before its stamp, her first word waits for the first piece's stamp, up to POCKET_FIRST_WAIT_S: Pocket keeps making while she waits,
# so every later piece gains that margin. A fast Pocket, or no line yet, never waits (no cost on a free CPU). The line
# log names `pocket_pace` and `first_wait_s`. Pack only; HOUSE_POCKET_FIRST_WAIT_S=0 is off.
POCKET_FIRST_WAIT_S = float(os.environ.get("HOUSE_POCKET_FIRST_WAIT_S", "0.8") or 0)
POCKET_SLOW_PACE = float(os.environ.get("HOUSE_POCKET_SLOW_PACE", "1.6") or 0)
POCKET_PACE_AGE_S = float(os.environ.get("HOUSE_POCKET_PACE_AGE_S", "600") or 0)
POCKET_LATE_S = float(os.environ.get("HOUSE_POCKET_LATE_S", "0.25") or 0)   # a later piece this late last time: wait


POCKET_PACE_SAVE_MIN_S = 3.0   # (with the switch) a line under this much sound never saves its pace


def pocket_pace_made_on() -> bool:
    """(77 11-28) Pocket's pace measured from its first audio to its LAST audio, not to the moment the line goes on the air
    (a piece queued behind another counted its wait to play), and never saved from a line under 3 s of sound (the saved
    number sets her next first word's wait, ae's N3). On with HOUSE_SPEAK_POCKET_PACE_MADE=1, and with HOUSE_SPEAK_ANNOUNCED=1
    (build 23's one switch family). Off = today."""
    return (os.environ.get("HOUSE_SPEAK_POCKET_PACE_MADE", "0").strip().lower() in ("1", "true", "yes", "on")
            or announced_on())


def _pocket_pace_file() -> Path:
    return LINE_LOG.parent / "pocket-pace.json"


def save_pocket_pace(pace: float, late_s: float = 0.0) -> None:
    """Her last Pocket line: its pace, and how long its latest piece after the first played before its stamp."""
    try:
        f = _pocket_pace_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps({"pace": round(float(pace), 3), "late_s": round(float(late_s), 2),
                                   "at": round(time.time(), 1)}))
        os.replace(tmp, f)
    except Exception:  # noqa: BLE001
        pass


def last_pocket_pace() -> dict | None:
    try:
        d = json.loads(_pocket_pace_file().read_text())
        if time.time() - float(d.get("at") or 0) > POCKET_PACE_AGE_S:
            return None
        return {"pace": float(d["pace"]), "late_s": float(d.get("late_s") or 0.0)}
    except Exception:  # noqa: BLE001
        return None


def _pocket_first_wait(mc, reader, t_open: float, first_hop_ms: float, sr: int) -> None:
    """Hold her first word for the first piece's stamp when Pocket was slow on her last line. Never raises."""
    try:
        if POCKET_FIRST_WAIT_S <= 0:
            return
        last = last_pocket_pace()
        if last is None or mc.first.is_set():
            return
        _LINE["pocket_before"] = last
        pace = last["pace"]
        if pace >= POCKET_SLOW_PACE and last["late_s"] <= POCKET_LATE_S:
            return
        t0 = time.time()
        mc.first.wait(POCKET_FIRST_WAIT_S)
        _LINE["first_wait_s"] = round(time.time() - t0, 2)
        print("mouth clock: Pocket was slow on her last line (%.2fx real time, a piece %.2fs late): her first word "
              "waited %.2fs for its stamp" % (pace, last["late_s"], time.time() - t0), file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001 - never cost her the line
        pass


# HER VOICE WAITS FOR ITS STAMP, IN SILENCE SHE ALREADY HAS (round 17, 2026-10-13, .101: "her lips are saying
# something not in the reading. Detached fully"; "3 of 6 pieces stamped before they played"; every short line "0 of 1").
# A Pocket piece can be stamped only once Pocket has made all of it, its mark has come and the aligner has answered;
# until then the glass shows the letter guess, and measured on this machine with the kit's own Pocket and aligner
# (docs/checkpoints/round17-lips-20261013) the guess showed the wrong shape on 81 % of the open-mouth rows it covered
# (636 of 787 over five lines with Pocket at real time; 63-90 % a piece).
# Every piece opens with Pocket's own lead-in quiet (0.4-1.0 s), and the sink plays it while the stamp is made; only
# what the stamp needs BEYOND that quiet costs anything. So: before the first voiced hop of a piece that is not stamped
# yet is written, house-speak waits for its stamp; while the sink still has audio (the pad, her quiet) nothing is added;
# when it is about to run dry, one hop of silence at a time is written and the sheet moves by exactly that (a sheet gap
# that is known, not guessed: the sink never runs dry, so no sound server's restart buffering can move her voice). At
# most STAMP_HOLD_S of silence before her first piece's voice and STAMP_HOLD_NEXT_S before a later piece's (between
# sentences); a piece whose clock failed or fell back is not waited for. Pack only (Pocket's marks); the round-13 wait
# before the pad is not needed with it. The line log says `stamp_hold` [[piece, silence added s, waited s, at her
# audio's s], ...] and the player's lip clock says the total. Kill: HOUSE_SPEAK_STAMP_HOLD=0 (the round-16 path, with
# the round-13 wait).
# OFF BY DEFAULT, HOUSE_SPEAK_STAMP_HOLD=1 TURNS IT ON (2026-10-13: round 17 did not pass on .101, her mouth "~0.5 s
# early even at the slider's end" in conversation and by a different amount each line; round 16 was in sync at lip sync
# 0). Read from the code, the hold moves every row after it by exactly the silence it writes (_flush's pts0 carries
# gap_s; _restamp cuts at the hold's hop and reads _gap_at; the rows before it keep their clock; air_at moves only by
# the first-feed arm feed() also does), so the sheet is right. What the hold needs and this file cannot prove is that
# silence written is heard on time: it runs the sink near dry on purpose, and the buffered pipe ran it dry
# (tests/test_voice_pipe_flush_20261013.py). The pipe is flushed and the margin is 0.2 s now, but how a sound server
# recovers from an underrun and how late a busy CPU wakes this thread are measured on .101, not here: the kit plays
# round 16's path until a .101 reading with =1 says the hold keeps her mouth on her voice. The house never holds.
STAMP_HOLD_S = float(os.environ.get("HOUSE_SPEAK_STAMP_HOLD_S", "1.0") or 0)
STAMP_HOLD_NEXT_S = float(os.environ.get("HOUSE_SPEAK_STAMP_HOLD_NEXT_S", "0.5") or 0)
# The audio kept in the sink while she waits: HOUSE_SPEAK_STAMP_HOLD_LOW_S, 0.2 s (round 17: 0.08). The server takes
# one graph quantum a cycle, 1024 frames at 48 kHz (21.3 ms) by default and up to 2048 (42.7 ms, clock.max-quantum),
# and with less than a quantum queued it plays silence and keeps what it has (PipeWire 1.6.2's pulse server, read
# 2026-10-13; PulseAudio then waits to refill its prebuf). The player reads its pipe when the server asks, every ~20 ms
# (pulse.default.req). The hold looks every 5 ms, on a CPU Pocket keeps busy on .101. 80 ms covered a quantum and a
# request with ~17 ms to spare for a late wakeup; 0.2 s leaves ~137 ms and stays under the 0.5 s the player's
# --latency-msec lets the server queue. Its cost: when the hold writes silence, her voice after it starts up to 0.12 s
# later than at 0.08 s, and the sheet moves with it.
STAMP_HOLD_LOW_S = float(os.environ.get("HOUSE_SPEAK_STAMP_HOLD_LOW_S", "0.2") or 0)
STAMP_VOICE_RMS = 0.01      # her voice: Pocket's lead-in quiet reads ~0.0005, her speech 0.02-0.2 (full scale 1)
# THE FIRST PIECE WAITS FOR ITS STAMP (round 20, the User 2026-10-14, .101 round 19: "lips are amazing" at Setup's own
# +41.7, but "missed front of sentence a couple times"; her lip clock read "first stamp 0.57-0.91 s into the line" on the
# reading's pieces). A line's FIRST piece opens with Pocket's lead-in quiet (0.4-1.0 s), and its stamp came 0.57-0.91 s
# in: on the lines where the quiet was the shorter of the two, her first words played on the letter guess. Later pieces
# are made ahead of the voice (Pocket at 1.8-2.1x real time on .101) and were stamped before they played. So the default
# in a pack now holds ONLY a line's first piece, by the round-17 hold above (silence is written only once her own quiet
# is spent, the sheet moves by exactly what is written), capped at STAMP_HOLD_FIRST_S (0.6 s: the reported stamps less
# the shortest quiet). HOUSE_SPEAK_STAMP_HOLD=1 holds every piece (round 17); =0 is round 18-19's path (no hold).
STAMP_HOLD_FIRST_S = float(os.environ.get("HOUSE_SPEAK_STAMP_HOLD_FIRST_S", "0.6") or 0)


def stamp_hold_on() -> str:
    """The hold's mode: "all" (HOUSE_SPEAK_STAMP_HOLD=1, every piece), "first" (=first: a line's first piece, the
    pack's default rounds 20-27), "" (the default since round 28, or the house: no hold). Round 28 (.101 2026-10-17):
    round 22's "hold off, perfect" never shipped and round 27 held each first piece 0.52-0.58 s; with it off, "no
    pause". HOUSE_SPEAK_STAMP_HOLD=first brings round 27 back."""
    if _HOUSE:
        return ""
    v = os.environ.get("HOUSE_SPEAK_STAMP_HOLD", "0").strip().lower()
    if v in ("1", "true", "yes", "on", "all"):
        return "all" if (STAMP_HOLD_S > 0 or STAMP_HOLD_NEXT_S > 0) else ""
    if v == "first":
        return "first" if STAMP_HOLD_FIRST_S > 0 else ""
    return ""


def stamp_hold_pre_s() -> float:
    """How far before her voice her mouth is shown: the line's sheet lead + the tune's longest pad + 2 hops of per-class
    prep (the rows the stamp must reach before they are due). Clamped to 0.1-0.5 s."""
    try:
        pad = max(int(float(os.environ.get("HOUSE_MOUTH_SENT_PAD", "0") or 0)),
                  int(float(os.environ.get("HOUSE_MOUTH_WORD_PAD", "0") or 0))) + 2
        return max(0.1, min(0.5, max(0.0, sheet_lead_s()) + pad * MOUTH_HOP_MS / 1000.0))
    except Exception:  # noqa: BLE001
        return 0.3


def _hop_rms(pcm, a: int, b: int) -> float:
    """RMS (full scale 1) of s16le samples pcm[a:b] (byte offsets, even)."""
    seg = array.array("h")
    seg.frombytes(bytes(pcm[a:b - ((b - a) % 2)]))
    if not seg:
        return 0.0
    return math.sqrt(sum(map(int.__mul__, seg, seg)) / len(seg)) / 32768.0


def _voice_onset_s(pcm: bytes, sr: int) -> float | None:
    """Seconds into `pcm` where her voice begins (the first semiframe hop at STAMP_VOICE_RMS), None for none."""
    try:
        hb = max(2, int(int(sr) * MOUTH_HOP_MS / 1000.0) * 2)
        for a in range(0, len(pcm) - 1, hb):
            if _hop_rms(pcm, a, min(len(pcm), a + hb)) >= STAMP_VOICE_RMS:
                return a / 2.0 / float(sr)
    except Exception:  # noqa: BLE001
        pass
    return None


class _StampHold:
    """The writer's side of HER VOICE WAITS FOR ITS STAMP. `write(raw, out)` replaces `sink.write(out); air.feed(out)`
    (raw: the voice's own bytes, out: the same samples as played); `wpos` counts the voice bytes written."""

    def __init__(self, mc, air, sink, sr: int, mode: str = "all"):
        self.mc, self.air, self.sink, self.sr = mc, air, sink, int(sr or 24000)
        self.mode = mode or "all"
        self.hop_b = max(2, int(air.hop) * 2)
        self.pre_b = int(round(stamp_hold_pre_s() * self.sr / air.hop)) * self.hop_b
        self.wpos = 0
        self.decided: set = set()
        self.held: list = []

    def _piece_at(self, pos: int):
        ends = list(self.mc.ends)
        k = sum(1 for e in ends if e <= pos)
        return k, (ends[k] if k < len(ends) else None)

    def _free(self, k: int) -> bool:
        mc = self.mc
        return (getattr(mc, "_said", 0) > k or mc.failed or mc.mismatch or getattr(mc, "_fell_back", False)
                or self._cap(k) <= 0)

    def _cap(self, k: int) -> float:
        if self.mode == "first":
            return STAMP_HOLD_FIRST_S if k == 0 else 0.0           # round 20: a line's first piece only
        return STAMP_HOLD_S if k == 0 else STAMP_HOLD_NEXT_S

    def _emit(self, raw: bytes, out: bytes) -> None:
        if out:
            self.sink.write(out)        # handed to the player before feed() stamps it (_pipe_player, 2026-10-13)
            self.air.feed(out)
        self.wpos += len(raw)

    def _voice(self, raw: bytes, pos: int, stop: int):
        """The raw index (on the sheet's hop grid) of the first voiced hop in raw[pos:stop], or None."""
        here = self.wpos
        i = pos + ((-here) % self.hop_b)                   # the first hop boundary at or after `here`
        if i > pos and _hop_rms(raw, pos, min(stop, i)) >= STAMP_VOICE_RMS:
            return pos
        while i < stop:
            if _hop_rms(raw, i, min(stop, i + self.hop_b)) >= STAMP_VOICE_RMS:
                return i
            i += self.hop_b
        return None

    def write(self, raw: bytes, out: bytes) -> None:
        pos, n = 0, len(raw)
        while pos < n:
            k, end = self._piece_at(self.wpos)
            stop = n if end is None else min(n, pos + max(2, end - self.wpos))
            if k not in self.decided:
                if self._free(k):
                    self.decided.add(k)
                else:
                    v = self._voice(raw, pos, stop)
                    if v is not None:
                        cut = max(pos, v - self.pre_b)
                        self._emit(raw[pos:cut], out[pos:cut])
                        pos = cut
                        self._hold(k)
                        self.decided.add(k)
                        continue
            self._emit(raw[pos:stop], out[pos:stop])
            pos = stop

    def _hold(self, k: int) -> None:
        air = self.air
        cap = self._cap(k)
        lat = MOUTH_LATENCY_MS / 1000.0
        hop_s = air.hop / float(self.sr)
        zero = b"\x00" * self.hop_b
        t0, added, started = time.time(), 0.0, False
        try:
            while not self._free(k):
                if air.sheet_end() - (time.time() + lat) > STAMP_HOLD_LOW_S:
                    time.sleep(0.005)
                    continue
                if added + hop_s > cap + 1e-9:
                    break
                if not started:
                    started = True
                    if not air._armed:                  # nothing of hers fed yet: arm the clock as feed() would
                        air._armed = True
                        air.air_at = max(air.air_at, time.time() + lat)
                        air._post_lead_prefix()
                    air._flush()                        # the rows so far keep the clock they were made on
                    try:
                        from mouth_viseme import REST, class_index
                        air._q.put_nowait({"air_at": air.air_at, "air_until": None, "sr": air.sr,
                                           "hop_ms": MOUTH_HOP_MS, "pts0": round(air.sheet_end() - sheet_lead_s(), 4),
                                           "rms": [0.0], "visemes": [class_index(REST)], "speaker": _AIR_WHO})
                    except Exception:  # noqa: BLE001 - the last row stays up for the wait, as in a dry sink
                        pass
                self.sink.write(zero)
                air.gap_s += hop_s
                idx = air.samples // air.hop
                if air._gaps and air._gaps[-1][0] == idx:
                    air._gaps[-1] = (idx, air.gap_s)
                else:
                    air._gaps.append((idx, air.gap_s))
                added += hop_s
        except Exception as e:  # noqa: BLE001 - never cost her the line
            print("mouth clock: stamp hold off (%s: %s)" % (type(e).__name__, e), file=sys.stderr, flush=True)
        waited = time.time() - t0
        self.held.append([k + 1, round(added, 3), round(waited, 2), round(self.wpos / 2.0 / self.sr, 3)])
        _LINE["stamp_hold"] = self.held[:40]
        _LINE["stamp_hold_s"] = round(sum(h[1] for h in self.held), 3)
        if added > 0 or waited >= 0.05:
            print("mouth clock: piece %d's voice waited %.2fs for its stamp (%.2fs of silence added)"
                  % (k + 1, waited, added), file=sys.stderr, flush=True)


# A SHORT LINE IS ONE PIECE (round 27, .101 2026-10-16: "pause between phrases not sentences ... just one" - her first
# clause, 52-60 characters, came out as two Pocket pieces, cut at 40 so she starts sooner, and the second started 0.58 s
# after the first ended, twice: "after bake ... cookies"). Her first spoken line is already only a clause (the bridge
# speaks the rest as its own lines, prespoken), so cutting it again buys nothing and costs a pause mid-phrase. A line of
# ONE_PIECE_MAX characters or fewer is asked for whole ("chunk_first_max": 0). A pack only (the house's voice is not
# Pocket). Kill: HOUSE_SPEAK_ONE_PIECE_MAX=0.
ONE_PIECE_MAX = int(os.environ.get("HOUSE_SPEAK_ONE_PIECE_MAX", "80") or 0)


def one_piece(text: str) -> bool:
    return (not _HOUSE) and ONE_PIECE_MAX > 0 and 0 < len(str(text or "").strip()) <= ONE_PIECE_MAX


# VOICE PACING ON LONG LINES (way 2 B, 2026-11-28, opus for crissa-84, dark). HOUSE_SPEAK_VOICE_PACE_S=N (> 0): a line of
# HOUSE_SPEAK_VOICE_PACE_MIN_CHARS (300) or more asks its voice to make its sound only N seconds ahead of playback (the voice
# service's pace_ahead_s; the first clip is never held, a floor of HOUSE_SPEAK_VOICE_PACE_FLOOR_S (2) ends it), so the card
# it shares with the drawn head is not taken for the first 10-12 s of every long line. Only with the drawn head on (its
# ready path) unless HOUSE_SPEAK_VOICE_PACE_TILES=1: a paced line's whole sound is in only near its end, so the tiles' mouth
# clock is aligned late. The buffered path (a slow first clip) plays only after all of it is in: it tells the voice to stop
# pacing (POST /pace). Off (0) = today, byte for byte.
def voice_pace_fields(text: str, env=None, drawn: bool = False) -> dict:
    e = os.environ if env is None else env
    try:
        n = float(e.get("HOUSE_SPEAK_VOICE_PACE_S", "0") or 0)
        floor = float(e.get("HOUSE_SPEAK_VOICE_PACE_FLOOR_S", "2") or 2)
        min_chars = int(float(e.get("HOUSE_SPEAK_VOICE_PACE_MIN_CHARS", "300") or 300))
    except ValueError:
        return {}
    if n <= 0 or len(str(text or "")) < min_chars:
        return {}
    if not drawn and str(e.get("HOUSE_SPEAK_VOICE_PACE_TILES", "0")).strip().lower() not in ("1", "true", "yes", "on"):
        return {}
    return {"pace_ahead_s": n, "pace_floor_s": floor, "pace_id": "hs-%d-%d" % (os.getpid(), int(time.time() * 1000))}


def _voice_pace_off(pid: str) -> None:
    """(way 2 B) Tell the voice to make the rest of this line at once (a thread; a voice without /pace ignores it)."""
    base = VOICE_URL.rsplit("/stream", 1)[0] if VOICE_URL.endswith("/stream") else ""
    if not (pid and base):
        return

    def _go() -> None:
        try:
            req = urllib.request.Request(base + "/pace", data=json.dumps({"id": pid, "off": True}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=1.0).read()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=_go, daemon=True, name="voice-pace-off").start()


def voice_stream_play(text: str, voice: str, sink: str) -> tuple[int, int, bytes]:
    """Stream the voice's PCM straight into paplay as chunks arrive.

    Returns (bytes_played, sample_rate, full_pcm_buffer). First audible
    sound ~the voice's first hop (<1s) instead of full-clip synthesis (6-14s).
    The 400ms lead pad still fronts playback so the waking sink eats
    silence, not words.
    """
    if not VOICE_URL:
        raise RuntimeError("no streamed voice on this machine (VOICE_URL / house config voice_url)")
    marks = pocket_marks_on()
    said = _voice_text(text, "voice stream")
    _pace = voice_pace_fields(said, drawn=bool(_FLASHHEAD.get("ready"))) if not one_piece(said) else {}   # (way 2 B)
    body = json.dumps(dict({"text": said, "voice": voice},
                           **({"marks": True} if marks else {}),
                           **({"chunk_first_max": 0} if one_piece(said) else {}),
                           **_pace)).encode()
    req = urllib.request.Request(
        VOICE_URL, data=body, headers={"Content-Type": "application/json"},
        method="POST",
    )
    # Prefer quality over chop: if first audio is late, abort stream so caller
    # (ear-bridge) can type on the wall — User 2026-08-06: degraded voice worse
    # than text. Never fall through to Qwen for free-air.
    timeout = _voice_timeout(default="45")
    first_ms = float(os.environ.get("HOUSE_SPEAK_FIRST_CHUNK_MS", "2500"))
    t_open = time.time()
    _LINE["t_voice_open"] = round(t_open, 3)
    resp = urllib.request.urlopen(req, timeout=timeout)
    sr = int(resp.headers.get("X-Sample-Rate") or 24000)
    if resp.headers.get("X-Voice"):        # the voice server names the voice it speaks with (Pocket, 2026-10-07)
        print("voice: %s speaks this line as %s (for %s)" % (resp.headers.get("X-Voice-Engine") or "the voice",
                                                            resp.headers.get("X-Voice"), voice), flush=True)
    pc = _piece_clock_for(text[:800], resp, sr)
    if pc is not None:
        pc, resp = pc
    early = _early_clock_for(resp, marks) if pc is None else None    # NN: aligned as it is made (Pocket: by piece)
    if early is not None:
        resp = early.reader
    prebuf_ms = int(os.environ.get("HOUSE_SPEAK_PREBUF_MS", "500"))
    read_bytes = int(os.environ.get("HOUSE_SPEAK_READ_BYTES", "48000"))  # ~1s @24k
    # Drain the voice fully when first hop is slow OR HOUSE_SPEAK_BUFFER=1, then
    # single paplay — avoids tight write-loop spin under GPU starvation.
    force_buf = os.environ.get("HOUSE_SPEAK_BUFFER", "0") in ("1", "true", "yes")
    min_pcm = int(os.environ.get("HOUSE_SPEAK_MIN_PCM", "12000"))
    buf = bytearray()
    first = _http_read(resp, read_bytes)
    if not first:
        try:
            resp.close()
        except Exception:
            pass
        return 0, sr, b""
    buf.extend(first)
    first_hop_ms = (time.time() - t_open) * 1000.0
    _LINE["t_first_bytes"] = round(time.time(), 3)
    slow = first_hop_ms > first_ms
    if slow_keeps_stream(slow, force_buf):
        _LINE["slow_kept_stream_ms"] = round(first_hop_ms)
        print("voice: first sound after %.1f s (the voice was making the piece before); this piece keeps its name and "
              "its drawing" % (first_hop_ms / 1000.0), file=sys.stderr, flush=True)
        slow = False
    if _pace and (slow or force_buf):
        _voice_pace_off(_pace["pace_id"])                    # (way 2 B) played only once all of it is in: no pacing
    if _pace:
        _LINE["voice_pace_s"] = _pace["pace_ahead_s"]
    starve_s = tail_starve_ms() / 1000.0
    ready = bool(_FLASHHEAD.get("ready"))                    # (a2) her sound waits for the drawn head's first pictures
    exact = abs(TEMPO - 1.0) < 0.01 and not (getattr(early, "mc", None) is not None and stamp_hold_on())
    join = _join_for(sr, bytes(buf)) if (ready and exact and not (slow or force_buf)) else None     # (b) the rest of a reply
    if join is not None:
        resp = _ReadAhead(resp, read_bytes, join.add, on_eof=join.end)
    prep = None
    if join is None and (_hold_waiting() or (ready and not (slow or force_buf))):
        _PIECE_TEXT["text"] = text                           # (R1) est_s for the sized start (read by _prepared_for)
        _PIECE_TEXT["sink"] = sink                           # (stored lines) where a stored line is played
        prep = _prepared_for(sr)                             # PREPARE AND HOLD (2026-11-24): drawn while his turn may go on
    if prep is not None:
        _HOLD["prep"] = prep
        prep.add(bytes(buf))
        resp = _ReadAhead(resp, read_bytes, prep.add, on_eof=(prep.end if ready else None))
    elif _hold_waiting() and not (slow or force_buf):
        # (11-25, prepare and hold on the TILES route, 09's EAR_BRIDGE_PREPARE_HOLD_TILES) no drawn head to feed, but her voice
        # is still read to its end while the line is held, so the voice service is never kept waiting on this line's stream
        resp = _ReadAhead(resp, read_bytes, lambda b: None)
    _wait_release()                                          # held lines wait here for the bridge's go; others go on at once
    if prep is not None:
        if not ready:
            prep.stop()                                      # (a2 keeps feeding it until the first pictures are drawn)
        if slow or force_buf:
            prep.cancel()                                    # the buffered path stamps its own air: the line is drawn afresh
            prep = None
        else:
            _release_lead(prep)
    if slow or force_buf:
        # Finish download without starting paplay mid-starve
        while True:
            chunk = _http_read(resp, read_bytes)
            if not chunk:
                break
            buf.extend(chunk)
        try:
            resp.close()
        except Exception:
            pass
        # Hearable clip (incl. ~0.8s "I'm here.") always plays; skip was <1s.
        if not pcm_is_playable(bytes(buf), min_pcm=min_pcm):
            print(
                f"voice-degraded first_hop_ms={first_hop_ms:.0f} bytes={len(buf)} — skip play",
                flush=True,
            )
            return 0, sr, bytes(buf)
        # Play full clip once (no stream underrun)
        if not RENDER_ONLY:
            _unmute_line_sink(sink)
        env = os.environ.copy()
        env["PULSE_SINK"] = sink
        tmp = Path(tempfile.mkstemp(suffix=".wav", prefix="voice-buf-")[1])
        # tempo applies here too (it did not: the buffered clip played at the voice's own
        # speed). The clock then runs on the stretched bytes at tempo 1.
        buf = bytearray(stretch_pcm(bytes(buf), sr, TEMPO))
        buf = bytearray(boost_play_pcm(bytes(buf), sr)[0])
        try:
            pcm_to_wav(bytes(buf), tmp, sr=sr, tempo=1.0)   # stretched once, above
            # HOUSE_SPEAK_BUFFER=1 is "align the whole line first": wait for
            # the aligner as long as it takes (bounded). With the 0.6 s wait a
            # long line was posted from the raw letter clock — unaligned, no
            # min-hold, 1-hop flashes (the User 2026-09-13 03:4x, the sentence).
            paplay(tmp, sink, pcm=bytes(buf), sr=sr, clock_tempo=1.0,
                   align_wait_s=(float(os.environ.get("HOUSE_ALIGN_WAIT_BUFFERED_S", "8")) if force_buf else None))
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except TypeError:
                try:
                    tmp.unlink()
                except OSError:
                    pass
        print(f"ok {_main_name()}-buffered bytes={len(buf)} sr={sr} first_hop_ms={first_hop_ms:.0f}", flush=True)
        return len(buf), sr, bytes(buf)

    _unmute_line_sink(sink)
    env = os.environ.copy()
    env["PULSE_SINK"] = sink
    pa_yield()
    # Hold the shared PA/voice lock only while paplay occupies the sink.
    speech_cm = _speech_lock_cm(180.0)
    speech_cm.__enter__()
    try:
        _mic_broadcast_check("after_lock")
    except _MicYieldAbort:
        _mic_cancel_prep(prep, join)
        try:
            resp.close()
        except Exception:
            pass
        speech_cm.__exit__(None, None, None)
        _M = _mic_in_use_mod()
        rc = _M.YIELD_RC if _M is not None else 75
        _line_end(rc, "mic_in_use")
        raise SystemExit(rc)
    overlap = prep is not None and ready and pad_overlap_on()                 # (e) the pad runs during the draw
    if prep is not None and ready and not overlap:
        _wait_drawn(prep)                                    # (a2) her first pictures drawn (or the cap), then play
        if join is None:
            _wait_player(prep)                               # (a3) and in the player's hands (or its cap)
        if not announced_on():
            prep.stop()                                      # (ANNOUNCED: the prepare road carries the line to its end)
    # The ear's gate opens here as it always has (the pad is silence, so being
    # deaf through it is free). The value we hand it is the GLASS's clock: the
    # instant the sink will start her voice, which is still ~440ms away.
    if pc is not None and ALIGN_FIRST_WAIT_S > 0:
        pc.first.wait(ALIGN_FIRST_WAIT_S)          # her first sentence's stamp, before her first word
    mc = getattr(early, "mc", None) if early is not None else None
    hold_on = mc is not None and stamp_hold_on()            # round 17: her voice waits for its stamp, in her quiet
    ahead = _AheadPcm(sr) if (flashhead_early_on() and not hold_on and abs(TEMPO - 1.0) < 0.01) else None
    if ahead is not None:                                    # the drawn head's copy of her sound, as it is made (2026-11-24)
        ahead.add(bytes(buf))
        resp = _ReadAhead(resp, read_bytes, ahead.add)
    if mc is not None and not _HOUSE and not hold_on:
        _pocket_first_wait(mc, early.reader, t_open, first_hop_ms, sr)
    _lead_plan = LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0                  # (build 29 part I-3) seconds to her first sound as planned now
    if prep is not None and join is None:
        _lead_plan += aimed_extra_s(prep, time.time(), LEAD_SILENCE_MS / 1000.0)         # plus the wait for the drawing's aim
    lift_hold(lead_s=_lead_plan)                             # the LAST gate: after the wait for the first pictures, before the air stamp and the drawing's schedule
    air_at = time.time() + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0
    if join is not None:
        air_at = max(air_at - LEAD_SILENCE_MS / 1000.0, join.t + sheet_lead_s())    # (b) the joined time
    _M_pre = _mic_in_use_mod()
    _defer_air_gate = bool(overlap and join is None and _M_pre is not None and _M_pre.speak_mode() != "0")
    _air_gate_opened = False
    if not _defer_air_gate:
        _mouth_air(True, air_at=air_at)
        _air_gate_opened = True
    _air_arm(air_at)
    try:
        za = _za()
        if za is not None:
            # own_session=False IS THE LAW HERE, pinned by a test: say_stop_all
            # and abort_mouth SIGTERM this process's GROUP, and that is what
            # cuts her voice. A player in its own session would outlive the
            # stop and play out its latency buffer.
            stream = za.open_stream(sr, 1, sink, latency_ms=max(100, prebuf_ms) + int(flashhead_lead_ms()),
                                    own_session=False)
            player = _ShimPlayer(stream)
            threading.Thread(target=_boost_stream, args=(za, sink, stream), daemon=True).start()
        else:
            # every write below (the pad, her voice, the hold's silence) is in the player's pipe when write() returns
            # (2026-10-13, HOUSE_SPEAK_PIPE_FLUSH; see _pipe_player)
            player = _pipe_player(
                ["paplay", f"--device={sink}", "--raw", f"--rate={sr}",
                 "--channels=1", "--format=s16le",
                 f"--latency-msec={max(100, prebuf_ms) + int(flashhead_lead_ms())}"],
                env=env,
            )
            threading.Thread(target=_boost_paplay, args=(sink,), daemon=True).start()
    except Exception:
        _mouth_air(False, air_at=air_at, air_until=time.time())
        _air_disarm()
        speech_cm.__exit__(None, None, None)
        raise
    played = len(buf)
    air: "MouthAir | None" = None
    filt = _tempo_filter(sr, TEMPO)
    pump = None
    if filt is not None:
        def _pump():
            try:
                while True:
                    out = filt.stdout.read(read_bytes)
                    if not out:
                        break
                    player.stdin.write(out)
                    if air is not None:
                        air.feed(out)
            except (BrokenPipeError, OSError):
                pass

        pump = threading.Thread(target=_pump, daemon=True)
    _yielded_mic = False
    try:
        lead_s = LEAD_SILENCE_MS / 1000.0
        t_pad = time.time()
        if join is not None:
            # (b) heard exactly where the service placed the rest of her reply: the pad is cut to fit
            jp = _join_pad_s(join, t_pad, sheet_lead_s(), MOUTH_LATENCY_MS / 1000.0)
            if jp is None:
                _LINE["join_late_s"] = round(t_pad - (join.t + sheet_lead_s() - MOUTH_LATENCY_MS / 1000.0), 3)
                print("drawn head: too late for the joined time; the rest plays as its own line", file=sys.stderr, flush=True)
                join.abandon()
                join = None
            else:
                lead_s = jp
                join.played = True
        if overlap and join is None:
            # (e) silence while the first pictures are drawn, then at least the full pad; her voice right after
            lead_s = _pad_while_drawn(prep, player.stdin.write, sr, t_pad, lead_s)
            if not announced_on():
                prep.stop()                                  # (ANNOUNCED: the prepare road carries the line to its end)
            pad = b""
            _mic_w = [lead_s]
            _mic_broadcast_check("pre_air", pad_write=player.stdin.write, sr=sr, t_pad=t_pad, written=_mic_w)
            lead_s = _mic_w[0]
            _mouth_air(True, air_at=t_pad + lead_s + MOUTH_LATENCY_MS / 1000.0)
            _air_gate_opened = True
        else:
            if overlap and not announced_on():
                prep.stop()
            _mic_broadcast_check("pre_air")
            pad = b"\x00" * (2 * int(sr * lead_s))
            if not _air_gate_opened:
                _mouth_air(True, air_at=t_pad + lead_s + MOUTH_LATENCY_MS / 1000.0)
                _air_gate_opened = True
        _aim = aimed_extra_s(prep, t_pad, lead_s) if (prep is not None and join is None) else 0.0
        if prep is not None and join is None and announced_on():
            # (ANNOUNCED, ae's condition) at least ANNOUNCED_MIN_PAD_S of silence before her first sound, so the schedule
            # and the announce below reach the service and the player before her voice does
            _firm = firm_air_margin_s()                      # (FIRM AIR) after a hold: the margin her first bytes need
            if _firm > 0:
                _LINE["firm_air_s"] = _firm
            _floor = announced_min_pad_s(later=_inreply(prep)) + _firm - (t_pad + lead_s - time.time())
            if _floor > _aim:
                _LINE["pad_floor_s"] = round(_floor, 3)
                _aim = _floor
        if _aim > 0.0:
            # (ANNOUNCED) the drawing's aim for this queued piece is later than today's air time: she waits, in silence
            pad += b"\x00" * (2 * int(sr * _aim))
            lead_s += _aim
            _mouth_air(True, air_at=t_pad + lead_s + MOUTH_LATENCY_MS / 1000.0)
        # The pad goes STRAIGHT to paplay, bypassing atempo — so this stamp is
        # plain wall-clock and the first voice sample lands one pad later.
        air_at = t_pad + lead_s + MOUTH_LATENCY_MS / 1000.0
        _t_stamp = time.time()                              # (FIRM AIR) the steps below are timed from here
        player.stdin.write(pad)
        _air_arm(air_at)
        _LINE["path"] = "stream"
        if MOUTH_AIR:
            air = MouthAir(air_at, sr)
            if prep is not None:
                prep.schedule(air_at - sheet_lead_s())     # before any of her sound reaches the player: the prepared line is this one
                _air_step("scheduled", _t_stamp)
                if ahead is not None and prep.scheduled and join is None:
                    ahead.fh_line = prep.line              # (HOUSE_FLASHHEAD_LINE_BY_NAME) the player opens THIS line by name
                if prep.scheduled and announced_on():
                    _snd = getattr(prep, "sound_s", None)
                    _t0 = air_at - sheet_lead_s()
                    prep.announced_ok = _announce(prep.line, "scheduled", _t0,
                                                  end=(_t0 + _snd) if _snd is not None else None)   # (ANNOUNCED) before any row
                    _air_step("announced", _t_stamp)
                    _LINE["fh_line"] = prep.line
                    air._on_retime = _retimer(prep)
                    if prep.announced_ok:
                        # (ANNOUNCED, one road) no sound rows to the mailbox for this line: neither the drawn head's copy
                        # nor the sheet's own (MouthAir carries none when _pcm_ahead is set)
                        if ahead is not None:
                            ahead.mute = True
                        air._pcm_ahead = True
                        _LINE["one_road"] = True
                    elif not prep.announced_ok:
                        prep.stop()                        # the player did not take the announce: today's two roads
            if ahead is not None:
                air._pcm_ahead = True
                ahead.start(air)
            if pc is not None:
                pc.attach(air)
            elif early is not None:
                early.attach(air)
        if pump:
            pump.start()
        sink_in = filt.stdin if filt is not None else player.stdin
        hold = _StampHold(mc, air, sink_in, sr, hold_on) if (hold_on and air is not None and filt is None) else None
        # Prefill: first chunk already in buf
        prefill_need = 2 * int(sr * prebuf_ms / 1000.0)
        prefill = bytearray(buf)
        starved = False

        def _pull_chunk(phase: str) -> bytes | None:
            nonlocal starved, played
            t_chunk = time.time()
            try:
                chunk = _http_read(resp, read_bytes, timeout_s=starve_s)
            except TimeoutError:
                starved = True
                gap_ms = (time.time() - t_chunk) * 1000.0
                print(
                    f"voice-tail-starve gap_ms={gap_ms:.0f} bytes={len(buf)} phase={phase}",
                    flush=True,
                )
                return None
            if not chunk:
                return None
            prefill.extend(chunk)
            buf.extend(chunk)
            played += len(chunk)
            return chunk

        while len(prefill) < prefill_need:
            if _pull_chunk("prefill") is None:
                break
        # Crissa's voice pads ~1.6 s of near-silence; 500 ms prefill cannot
        # measure speech. Keep pulling until a voiced median exists or 2 s.
        loud_need = 2 * int(sr * 2.0)
        while (not starved and PLAY_MATCH_LOUD
               and _speech_med_rms(bytes(prefill), sr) is None
               and len(prefill) < loud_need):
            if _pull_chunk("loud") is None:
                break
        play_gain = 1.0
        rider = None
        _air_step("prefill", _t_stamp)
        if prefill:
            boosted, play_gain = boost_play_pcm(bytes(prefill), sr)
            if hold is not None:
                hold.write(bytes(prefill), boosted)
            else:
                sink_in.write(boosted)
                if air is not None and filt is None:
                    air.feed(boosted)
            rider = follow_rider(bytes(prefill), sr, play_gain)    # None unless HOUSE_SPEAK_FOLLOW_LINE=1, Crissa
        while not starved:
            t_chunk = time.time()
            try:
                chunk = _http_read(resp, read_bytes, timeout_s=starve_s)
            except TimeoutError:
                starved = True
                gap_ms = (time.time() - t_chunk) * 1000.0
                print(
                    f"voice-tail-starve gap_ms={gap_ms:.0f} bytes={len(buf)} phase=stream",
                    flush=True,
                )
                break
            if not chunk:
                break
            if rider is not None:                  # Crissa, HOUSE_SPEAK_FOLLOW_LINE=1: the gain follows the line
                play_gain = rider.feed(chunk)
            out, _ = boost_play_pcm(chunk, sr, gain=play_gain)
            if hold is not None:
                hold.write(chunk, out)
            else:
                sink_in.write(out)
                if air is not None and filt is None:
                    air.feed(out)
            buf.extend(chunk)
            played += len(chunk)
        level_line_bg(bytes(buf), sr)              # round 20: a whole line sets the voice's one gain (a thread)
        # THE VOICE HAS FINISHED GENERATING. `buf` is now the whole utterance, and
        # the pump is still feeding the player (and the mouth) for the rest of
        # the audio -- the voice runs faster than realtime, so that tail is most of
        # the line. Align it now and the remaining hops get real boundaries.
        #
        # The two clocks compose rather than fight, and this is measured, not
        # hoped for. Accuracy against the User's marks by fifth of the line:
        #
        #     fifth      0-20   20-40   40-60   60-80   80-100
        #     letter     39.6%   10.4%   10.4%   12.5%   38.8%
        #     aligned    62.5%   45.8%   68.8%   45.8%   65.3%
        #
        # The guess is at its best in the opening fifth, where no drift has
        # accumulated, COLLAPSES to 10% through the middle, then recovers at
        # the closing pause -- drift piling up and resetting, which is exactly
        # the User's "starts together but lips fall out of sync quick". The aligned
        # clock arrives for the later hops, so each covers the other's worst
        # stretch. Even arriving 40% in, the whole line scores 46.1% against
        # the letter clock's 22.4%.
        #
        # Raw voice bytes, so the alignment is pre-atempo -- hence tempo=.
        if air is not None and pc is not None and buf:
            pc.end(bytes(buf), resp)               # sentence stamps; the whole line only on a mismatch
        elif air is not None and early is not None and early.attached:
            pass                                   # aligned on the reader's EOF already (NN, _EarlyClock)
        elif air is not None and mouth_align_on() and buf:
            air.arm_clock(bytes(buf), _AIR_TEXT, tempo=TEMPO)
        try:
            sink_in.close()
        except (BrokenPipeError, OSError):
            pass
        if filt is not None:
            filt.wait(timeout=60)
            pump.join(timeout=60)
            player.stdin.close()
        player.wait(timeout=300)
    except _MicYieldAbort:
        _yielded_mic = True
        _mic_cancel_prep(prep, join)
        if filt is not None:
            try:
                filt.terminate()
            except Exception:
                pass
        if player.poll() is None:
            try:
                player.terminate()
            except Exception:
                pass
        _M = _mic_in_use_mod()
        rc = _M.YIELD_RC if _M is not None else 75
        _line_end(rc, "mic_in_use")
        raise SystemExit(rc)
    except (BrokenPipeError, OSError):
        pass
    finally:
        # air_until is the SCHEDULE end — when the last sample is heard — not
        # when paplay's process exits.
        air_until = time.time()
        if air is not None:
            air_at = air.air_at          # the self-corrected one
            air_until = air.sheet_end()          # + the pauses (sheet_gaps_on; 0 when off)
            close_air_safely(air, air_until)     # a raise in the close must never skip the lock release below (11-09)
        if (not _yielded_mic) or _air_gate_opened:
            _mouth_air(False, air_at=(None if _yielded_mic else air_at), air_until=air_until,
                       air_firm=(not _yielded_mic))
        _air_disarm()
        try:
            resp.close()
        except Exception:
            pass
        if player.poll() is None:
            try:
                player.stdin.close()
            except Exception:
                pass
            try:
                player.wait(timeout=10)
            except Exception:
                player.kill()
        try:
            speech_cm.__exit__(None, None, None)
        except Exception:
            pass
    print(
        f"ok {_main_name()}-stream bytes={played} sr={sr} first_hop_ms={first_hop_ms:.0f}",
        flush=True,
    )
    return played, sr, bytes(buf)


def char_spans_on() -> bool:
    """Use the aligner's per-character onsets, or spread a word by viseme weight?

    ON since 2026-09-21, when intake started keeping `chars`. It is a switch
    and not a law because the two paths schedule DIFFERENTLY and the better one
    is a measurement, not a deduction: with chars a word takes fill_word_timed
    (CONS_HOLD acts, consonants take their measured onsets), without it
    fill_word spreads the word by viseme weight.

    Off: HOUSE_MOUTH_CHAR_SPANS=0 — the pre-09-21 behaviour, with the chars
    left on disk. Flip it between two drill passes on the same film to see
    which your face prefers; the same-pass metrics disagree (chars raise
    `consonants seen`, which is DURATION, while `closures hit` is PLACEMENT),
    so judge on the glass and on r together, not on one number.
    """
    return os.environ.get("HOUSE_MOUTH_CHAR_SPANS", "1").strip() not in ("0", "false", "no")


def timeline_words_heard(path: Path, tempo: float) -> list:
    """[{w, a, b}] in HEARD seconds from a film timeline (a/b in film frames at its fps).
    The drill stretches the voice by `tempo` once, so film second t is heard at t / tempo."""
    try:
        tl = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    fps = float(tl.get("fps") or 24.0) or 24.0
    k = max(0.01, float(tempo or 1.0))
    out = []
    for w in tl.get("words") or []:
        try:
            a, b = float(w["a"]) / fps / k, float(w["b"]) / fps / k
        except (KeyError, TypeError, ValueError):
            continue
        if b < a:
            a, b = b, a
        row = {"w": str(w.get("w") or ""), "a": round(a, 4), "b": round(b, 4)}
        # CARRY THE CHARACTER SPANS (2026-09-21) — same frames -> heard
        # seconds conversion as the word. Without them char_spans_for_timing
        # hands schedule() a list of Nones and the whole word falls to
        # fill_word: no CONS_HOLD, no measured consonant onsets. A timeline
        # minted before 09-21 has no `chars` and simply keeps that behaviour.
        chars = []
        for c in (w.get("chars") or []):
            try:
                ca, cb = float(c["a"]) / fps / k, float(c["b"]) / fps / k
            except (KeyError, TypeError, ValueError):
                continue
            if cb < ca:
                ca, cb = cb, ca
            chars.append({"c": str(c.get("c") or ""), "a": round(ca, 4), "b": round(cb, 4)})
        if chars:
            row["chars"] = chars
        out.append(row)
    return out


def pack_plays_heard() -> bool:
    """A pack's buffered lines (say, piper, openai, kokoro) feed the mouth the bytes it hears (2026-10-05).
    The house keeps its own path byte for byte. Kill: CRISSA_MOUTH_STRETCHED=0."""
    if _HOUSE:
        return False
    return os.environ.get("CRISSA_MOUTH_STRETCHED", "1").strip().lower() not in ("0", "false", "no", "off")


def play_heard(pcm: bytes, sr: int, out: Path, sink: str, keep: bool = False) -> bytes:
    """Stretch ONCE and give paplay and the mouth the same bytes, as the streamed voice's buffered path does. pcm_to_wav
    stretched only the file, so MouthAir hopped the raw bytes and a pack's mouth ran ~20 % past the sound at
    tempo 1.2 (2026-10-05, the Mac). stretch_pcm returns the raw bytes when ffmpeg fails, and then those are what
    plays. The temp file goes when the line ends unless the caller asked for it (`keep`). Returns the bytes heard."""
    pcm = stretch_pcm(pcm, sr, TEMPO)
    pcm_to_wav(pcm, out, sr=sr, tempo=1.0)
    try:
        paplay(out, sink, pcm=pcm, sr=sr, clock_tempo=1.0)
    finally:
        if not keep:
            Path(out).unlink(missing_ok=True)
    return pcm


def pcm_to_wav(pcm: bytes, path: Path, sr: int = 24000, tempo: float | None = None) -> float:
    """`tempo` None = HOUSE_SPEAK_TEMPO on raw voice bytes; 1.0 = the bytes are
    already heard-time (the buffered path stretches once, up front, so the
    mouth clock and the file share the same bytes — 2026-09-13: stretching
    here AND there played 43 s of sound against a 26 s sheet).

    Returns the tempo it APPLIED: when ffmpeg is missing or fails, the line plays at normal speed and the
    mouth clock must be told 1.0, not the tempo it asked for (2026-10-04: a Mac with no ffmpeg crashed here)."""
    t = float(TEMPO if tempo is None else tempo)
    applied = 1.0
    if abs(t - 1.0) >= 0.01 and pcm:
        try:
            r = subprocess.run(
                ["ffmpeg", "-loglevel", "quiet", "-f", "s16le", "-ar", str(sr), "-ac", "1",
                 "-i", "pipe:0", "-filter:a", atempo_chain(t), "-f", "s16le", "pipe:1"],
                input=pcm, capture_output=True, timeout=60,
            )
            if r.returncode == 0 and r.stdout:
                pcm, applied = r.stdout, t
            else:
                print("tempo skipped (ffmpeg exit %s): played at normal speed" % r.returncode, file=sys.stderr, flush=True)
        except (OSError, subprocess.SubprocessError) as e:
            print("tempo skipped (ffmpeg: %s): played at normal speed" % type(e).__name__, file=sys.stderr, flush=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        # Startup-delay pad (User 2026-08-04): the sink wakes from suspend
        # and eats the first syllables — lead with silence so words survive.
        w.writeframes(b"\x00" * (2 * int(sr * LEAD_SILENCE_MS / 1000.0)))
        w.writeframes(pcm)
    return applied


# HER VOICE IN THE WALL PAGE (2026-10-05, lib/crissa_page_audio): with CRISSA_AUDIO_AT=page in a pack,
# a buffered line's WAV goes to the page that shows her, the page plays it and answers when its first
# sample is heard, on this machine's clock, and that answer is the line's air_at. No page that can play,
# or no answer within CRISSA_PAGE_ACK_S: the host plays it, as before. The house never takes this path
# (mode() is `host` whenever is_house()), so its lines are byte for byte what they were.
PAGE_ACK_S = float(os.environ.get("CRISSA_PAGE_ACK_S", "1.5"))
_PAGE_LINE: dict = {}


def _page_client():
    """A Client for the player's page audio, or None (host mode, the house, or no module)."""
    if _HOUSE:
        return None
    try:
        import crissa_page_audio as zpa
    except ImportError:
        return None
    if not zpa.enabled():
        return None
    return zpa.Client(_player_url())


def _page_line_stop() -> None:
    """A line that ends early (a stop, a signal) is cancelled in the page too."""
    c, lid = _PAGE_LINE.pop("client", None), _PAGE_LINE.pop("id", None)
    if c is not None and lid:
        c.cancel(lid)


def _page_send(path: Path, text: str) -> tuple[float, float] | None:
    """(start_at, seconds) when the page took the line, else None (the host plays it)."""
    c = _page_client()
    if c is None or not c.watching():
        return None
    try:
        wav = path.read_bytes()
        with wave.open(str(path), "rb") as w:
            secs = w.getnframes() / float(w.getframerate() or 1)
    except (OSError, wave.Error, EOFError):
        return None
    lid = c.push(wav, LEAD_SILENCE_MS / 1000.0, text)
    if not lid:
        return None
    _PAGE_LINE.update(client=c, id=lid)
    start_at = c.wait_air(lid, PAGE_ACK_S)
    if start_at is None:
        _page_line_stop()
        print("page did not answer in %.1f s: the host plays this line" % PAGE_ACK_S, file=sys.stderr, flush=True)
        return None
    return start_at, secs


def _page_wait_out(start_at: float, secs: float) -> None:
    """Hold the line (and the speech lock) until the page has played it out."""
    end = start_at + secs
    while True:
        left = end - time.time()
        if left <= 0:
            break
        time.sleep(min(left, 0.1))
    c, lid = _PAGE_LINE.pop("client", None), _PAGE_LINE.pop("id", None)
    if c is not None and lid:
        c.done(lid)


def paplay(path: Path, sink: str, pcm: bytes | None = None,
           sr: int = 24000, clock_tempo: float | None = None,
           align_wait_s: float | None = None) -> None:
    """Buffered mouth (HOUSE_SPEAK_BUFFER=1, or a slow first hop).

    Same air clock as the stream path. The whole envelope is known up front
    here, so it is published in one POST before a sample is heard.
    """
    _wait_release()                                  # a held line plays nothing before its release (prepare and hold)
    env = os.environ.copy()
    env["PULSE_SINK"] = sink
    if not RENDER_ONLY:                 # render only: no sink, no announcer cut, no speech lock (nothing plays here)
        _unmute_line_sink(sink)
        pa_yield()
        hold_until_not_before()
    with (contextlib.nullcontext() if RENDER_ONLY else _speech_lock_cm(180.0)):
        if not RENDER_ONLY:
            try:
                _mic_broadcast_check("buffered_lock")
            except _MicYieldAbort:
                _M = _mic_in_use_mod()
                rc = _M.YIELD_RC if _M is not None else 75
                _line_end(rc, "mic_in_use")
                raise SystemExit(rc)
        # pcm_to_wav() writes the same LEAD_SILENCE pad into the file, so the
        # first voice sample is one pad past the moment paplay starts.
        lift_hold(lead_s=LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0)      # (build 29 part I-3) the last gate before the air stamp (buffered road)
        air_at = time.time() + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0
        air = None
        _LINE["path"] = "buffered"
        if MOUTH_AIR and pcm:
            air = MouthAir(air_at, sr)
            # Before feed(), because this path publishes the whole envelope in
            # one pass -- an alignment that lands after it has nothing to fix.
            # clock_tempo=1.0 when `pcm` is already stretched (the buffered voice)
            air.arm_clock(pcm, _AIR_TEXT,
                          wait_s=(MOUTH_ALIGN_WAIT_S if align_wait_s is None else align_wait_s),
                          tempo=clock_tempo)
        if not RENDER_ONLY:
            try:
                _mic_broadcast_check("buffered_pre_air")
            except _MicYieldAbort:
                _M = _mic_in_use_mod()
                rc = _M.YIELD_RC if _M is not None else 75
                _line_end(rc, "mic_in_use")
                raise SystemExit(rc)
        # The page path, after the aligner's wait for the same reason as the stamp below.
        page = _page_send(path, _AIR_TEXT) if not _HOUSE else None
        if air is not None:
            # STAMP THE AIR AFTER THE WAIT. air_at was taken before arm_clock,
            # which blocks for the aligner (1.3 s on a long line, up to 8 s on
            # the buffered path) — every hop then sat that far ahead of the
            # sound: "video talking to a different script" on the sentence,
            # invisible on Bob (2026-09-13 05:0x). Nothing has been posted yet.
            air_at = time.time() + LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0
            if page is not None:
                # the page's own answer: the file's first sample, plus the file's lead pad
                air_at = page[0] + LEAD_SILENCE_MS / 1000.0
            air.air_at = air_at
            if not _HOUSE and getattr(air, "_aligned_t", None):
                # THE BUFFERED LINE'S STAMP AGAINST ITS REAL FIRST SAMPLE (round 12, .101 read "aligned 0.02-0.08 s
                # after her first sample" off the test line): the landing was logged against the air time guessed
                # BEFORE the aligner's wait, so a line aligned 0.4 s before she spoke read as +0.05. Negative = the
                # whole line was stamped before her first sample.
                _LINE["aligned_after_s"] = round(float(air._aligned_t) - air_at, 2)
            air.feed(pcm)
            emote_from_last_word(air)
        elif page is not None:
            air_at = page[0] + LEAD_SILENCE_MS / 1000.0
        if page is not None:
            _LINE["path"] = "page"
            _LINE["air_at"] = round(air_at, 3)          # the page's, not the guess MouthAir was built with
            _LINE["page_start_at"] = round(page[0], 3)
        _mouth_air(True, air_at=air_at)
        _air_arm(air_at)
        za = _za()
        try:
            if RENDER_ONLY:
                r = subprocess.CompletedProcess([], 0, "", "")   # the caller plays --out somewhere else
            elif page is not None:
                _page_wait_out(*page)
                r = subprocess.CompletedProcess([], 0, "", "")
            elif za is not None:
                # Same group as this process (own_session=False), for the same
                # reason as the stream: a Say-stop signals the group. And a
                # handle, not the blocking play_file, so the boost gets a pid.
                stream = za.start_file(path, sink, own_session=False)
                threading.Thread(target=_boost_stream, args=(za, sink, stream), daemon=True).start()
                try:
                    rc = stream.wait(300)
                except subprocess.TimeoutExpired:
                    stream.kill()
                    raise
                r = subprocess.CompletedProcess([], rc, "", stream.stderr_text() if rc else "")
            else:
                threading.Thread(target=_boost_paplay, args=(sink,), daemon=True).start()
                r = subprocess.run(
                    ["paplay", f"--device={sink}", str(path)],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=300,
                )
        finally:
            air_until = time.time()
            if air is not None:
                air_until = air.sheet_end()
                air.close(air_until)
            _mouth_air(False, air_at=air_at, air_until=air_until, air_firm=True)
            _air_disarm()
    if r.returncode != 0:
        raise RuntimeError(f"paplay failed ({sink}): {(r.stderr or r.stdout)[:300]}")


# Said to the person when a PACK has no voice (never on the house: _crissa_tts_cfg hands the house None first). Plain
# words only (the User 2026-10-07): no command, no setting name. lib/crissa_voice_install installs her voice at setup.
NO_VOICE = ("no voice on this machine: she answers in text. Crissa installs one when it starts; you can retry from "
            "the Connect page.")


_STREAMED = {"name": "", "announcer_chain": [], "backup_chain": []}   # the pack's streamed voice (the log names it)


def _main_name() -> str:
    """The streamed voice's name in the log and in `ok <name>-stream`: a pack's own (turbo, pocket), else MAIN."""
    return _STREAMED["name"] or MAIN


def _crissa_tts_cfg() -> dict | None:
    """The voice seam's choice for this line: a cfg dict, {} = nothing can speak (a pack: text only), or None = the
    house's own streamed voice -> backup path.

    The house keeps its streamed voice unless it names an engine (CRISSA_TTS, agent.json, a Mac). A pack ALWAYS asks the seam
    (2026-10-06, crissatest: an unnamed voice fell through to the house's GPU ports, which no install has): its voice
    tier's chain (lib/crissa_voice_tiers: Turbo or Multilingual on a GPU machine, Pocket on the CPU, else Kokoro, `say`, a
    named Piper model), else {}. A pack on a streamed voice (Turbo, Multilingual, Pocket: the same /stream contract) gets None
    too, with VOICE_URL pointed at its own module server and the log naming the voice. A pack that names its own streamed voice
    (VOICE_URL) gets that path back when the seam has nothing."""
    if _HOUSE and not (os.environ.get("CRISSA_TTS") or (_crissa_home_dir() / "agent.json").is_file() or _on_mac()):
        return None
    here = Path(__file__).resolve().parent.parent / "lib"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    try:
        import crissa_tts
    except ImportError:
        return None if _HOUSE else {}
    # demand=True: this is a line, so a held voice the ladder falls back to is started for it (round 17, 2026-10-13,
    # lib/crissa_voice_demand; a pack only, kill CRISSA_VOICE_ENGINES_ON_DEMAND=0)
    cfg = crissa_tts.config(demand=True)
    if cfg.get("engine") in getattr(crissa_tts, "STREAMED", ()):
        # A PACK WHOSE VOICE IS STREAMED (Turbo, Multilingual, Pocket) SPEAKS THROUGH THE HOUSE'S OWN STREAMED PATH (2026-10-06):
        # the module's server speaks the same /stream contract, so first sound comes after the first chunk, not the
        # whole line. The tier's backup and announcer come with it; what it passed over is said here and kept.
        global VOICE_URL, BACKUP, ANNOUNCER
        VOICE_URL = str(cfg.get("url") or VOICE_URL)
        _STREAMED["name"] = str(cfg["engine"])
        _STREAMED["announcer_chain"] = [str(a) for a in (cfg.get("announcer_chain") or [])]
        backup = [b for b in (cfg.get("backup") or []) if b in crissa_tts.ENGINES and b != cfg["engine"]]
        if backup and not os.environ.get("HOUSE_SPEAK_BACKUP"):
            BACKUP = backup[0]
            _STREAMED["backup_chain"] = backup     # every one is asked in order, not just the first (2026-10-07)
        if cfg.get("announcer") and not os.environ.get("HOUSE_SPEAK_ANNOUNCER"):
            ANNOUNCER = str(cfg["announcer"]).lower()
        for why in cfg.get("passed") or []:
            print("voice: passed over %s" % why, file=sys.stderr, flush=True)
        crissa_tts.note_choice(cfg)
        return None
    for why in cfg.get("passed") or []:
        print("voice: passed over %s; %s speaks" % (why, cfg.get("engine") or "nothing"), file=sys.stderr, flush=True)
    if cfg.get("passed"):
        crissa_tts.note_choice(cfg)
    if not cfg and (_HOUSE or VOICE_URL):
        return None
    return cfg


def _try_crissa_tts(spoken: str, voice: str, play, min_pcm: int, cfg: dict | None = None, play_chunks=None) -> int | None:
    """rc when the seam owns this line (0 spoken, 1 failed or nothing can speak), None = the voice path.

    Named and failed is rc 1, never a fall-through to the voice: an install that named an
    engine has no streamed voice, and a line that fails loudly beats one that waits 90 s on a
    port nobody serves."""
    if cfg is None:
        cfg = _crissa_tts_cfg()
    if cfg is None:
        return None
    if not cfg:
        print(NO_VOICE, file=sys.stderr, flush=True)
        print("text-only: " + NO_VOICE, flush=True)
        return 1
    import crissa_tts
    # Audio8 (the User 2026-10-08): the house's pieces by default (72 characters a request, the announcer under
    # 160, the first playing while the next renders: first sound ~4 s measured); with CRISSA_AUDIO8_STREAM=1,
    # /api/tts/stream plays from its first chunk through play_chunks (house-speak's raw player) when the stream
    # keeps real time, else it is cancelled and the pieces speak. Turbo, Multilingual and Pocket never reach this:
    # _crissa_tts_cfg returns None and the streamed path speaks them. Kill the pieces path: CRISSA_AUDIO8_SENTENCE=0.
    if (str(cfg.get("engine") or "") == "audio8"
            and os.environ.get("CRISSA_AUDIO8_SENTENCE", "1") != "0"):
        try:
            return crissa_tts.speak_audio8(spoken, voice, cfg, play, min_pcm, play_chunks=play_chunks)
        except crissa_tts.TTSError as e:
            print(f"tts fail (audio8): {e}", file=sys.stderr, flush=True)
            return 1
    try:
        pcm, sr = crissa_tts.synth(spoken, voice, cfg)
    except crissa_tts.TTSError as e:
        print(f"tts fail ({cfg.get('engine')}): {e}", file=sys.stderr, flush=True)
        return 1
    if len(pcm) < min_pcm:
        print(f"tts fail ({cfg.get('engine')}): short ({len(pcm)} bytes)", file=sys.stderr, flush=True)
        return 1
    return play(pcm, sr, "tts-" + str(cfg.get("engine")))


def _crissa_home_dir() -> Path:
    here = Path(__file__).resolve().parent.parent / "lib"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    try:
        import crissa_home
        return crissa_home.HOME
    except ImportError:
        return Path(os.environ.get("CRISSA_HOME") or (Path.home() / ".crissa")).expanduser()


def _tool_hold_blocks(voice: str) -> str | None:
    """If house-tool-hold is active and voice not allow-listed, return reason."""
    raw = os.environ.get("HOUSE_TOOL_HOLD", "/tmp/house-tool-hold.json" if _HOUSE else "")
    if not raw:
        return None
    hold = Path(raw)
    if not hold.is_file():
        return None
    try:
        # import sibling script as module path
        import importlib.util

        p = Path(__file__).resolve().parent / "house-tool-hold.py"
        spec = importlib.util.spec_from_file_location("house_tool_hold", p)
        if not spec or not spec.loader:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ok, why = mod.speak_allowed(voice)
        return None if ok else why
    except Exception:
        # fail-open only if hold file unreadable; prefer quiet
        try:
            d = json.loads(hold.read_text())
            until = float(d.get("until") or 0)
            if until and time.time() < until:
                return f"held:{d.get('reason') or 'tool'}"
        except Exception:
            return None
        return None


def line_pieces(text: str) -> list[str]:
    """A LONG LINE IS READ IN PIECES, in a pack (round 14, 2026-10-12, .101: a reading "Cut at 799 of 6667
    characters"): the streamed voice takes VOICE_TEXT_CAP characters a line, so a longer line is read as consecutive
    pieces of at most talk.speak.piece_chars (config/crissa-talk.json, default 760; lib/crissa_talk.split_pieces), each
    ending on a sentence and each its own line with its own mouth sheet. Nothing is dropped. One piece: as before.
    The house keeps one line (cut at the cap with a note) unless its caller asks for pieces: HOUSE_SPEAK_HOUSE_PIECES=1
    (2026-10-23, the demo lap: "about 2 1/4 to 3 1/2 minutes ... without overflow" - the 902-character case brief was
    cut to 704 on air; the lap sets it for her lines, every other house line is as before). Kill:
    CRISSA_SPEAK_PIECE_CHARS=0 or piece_chars 0; a piece never splits again (HOUSE_SPEAK_PIECE)."""
    house_pieces = os.environ.get("HOUSE_SPEAK_HOUSE_PIECES", "0").strip().lower() in ("1", "true", "yes", "on")
    if ((_HOUSE and not house_pieces) or os.environ.get("HOUSE_SPEAK_PIECE")
            or len(text or "") <= VOICE_TEXT_CAP - 20):
        return [text]
    try:
        import crissa_talk
        size = crissa_talk.piece_size()
        return crissa_talk.split_pieces(text, size) if size > 0 else [text]
    except Exception as e:  # noqa: BLE001 - a missing module is one line, as before
        print("pieces: none (%s)" % type(e).__name__, file=sys.stderr, flush=True)
        return [text]


def _argv_without_text(argv: list[str]) -> list[str]:
    out, skip = [], False
    for a in argv:
        if skip:
            skip = False
            continue
        if a in ("--text", "--text-file"):
            skip = True
            continue
        if a.startswith("--text=") or a.startswith("--text-file="):
            continue
        out.append(a)
    return out


def speak_pieces(pieces: list[str], argv: list[str]) -> int:
    """Each piece is said by this script again, in turn, in this process group: a stop (the group's SIGTERM) ends the
    piece on the air and every piece after it. The pieces' own output reaches the caller, line by line. 0 when every
    piece spoke; else the last piece's failing code (later pieces still play: nothing is dropped)."""
    base = [sys.executable, str(Path(__file__).resolve())] + _argv_without_text(argv)
    total = sum(len(p) for p in pieces)
    print("line pieces: %d chars as %d pieces (%s)" % (total, len(pieces), ", ".join(str(len(p)) for p in pieces)),
          file=sys.stderr, flush=True)
    _line_log("pieces", chars=total, pieces=len(pieces), sizes=[len(p) for p in pieces])
    rc_all, cur = 0, {"p": None}

    def _stop(signum, frame):  # noqa: ARG001 - the group's stop: end the piece on the air, say no more
        p = cur["p"]
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass
        sys.exit(128 + int(signum))

    try:
        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
    except (ValueError, OSError):
        pass
    for i, piece in enumerate(pieces):
        fd, tmp = tempfile.mkstemp(prefix="speak-piece-", suffix=".txt")
        os.close(fd)
        try:
            Path(tmp).write_text(piece, encoding="utf-8")
            env = dict(os.environ, HOUSE_SPEAK_PIECE="%d/%d" % (i + 1, len(pieces)))
            env.pop("HOUSE_SPEAK_SMILE_TAIL", None)
            if _SHEET_SMILE and i == len(pieces) - 1:
                env["HOUSE_SPEAK_SMILE_TAIL"] = str(_SHEET_SMILE)       # the line's emote is worn after its LAST piece
            cur["p"] = subprocess.Popen(base + ["--text-file", tmp], env=env)
            rc = cur["p"].wait()
            cur["p"] = None
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if rc != 0:
            rc_all = rc
            print("line pieces: piece %d of %d ended %d" % (i + 1, len(pieces), rc), file=sys.stderr, flush=True)
    return rc_all


def speak_held(text: str, argv: list[str]) -> int | None:
    """THE LINE HOLDS WHERE SHE CANNOT BE PAINTED WELL (lib/speech_hold; the User 2026-11-16 06:10). Only on a bench whose library has
    HOUSE_SPEECH_HOLD on and a <clip>.silent.json for the clip on its playhead. The line is cut at sentence and comma breaks; everything
    between two holds is ONE piece (said by this script again, like speak_pieces); before a piece the bench's live frame is read and the piece
    waits while the clip is in, or would run into, a span; the piece after a hold resumes in the library's style. None = nothing to hold: the
    line is said as before."""
    try:
        import speech_hold as SH
    except ImportError:
        return None
    pose_dir = os.environ.get("HOUSE_POSE_DIR", "")
    port = os.environ.get("HOUSE_CONDUCTOR_PORT", "")
    if not pose_dir or not port or not SH.on(pose_dir) or os.environ.get("HOUSE_CONDUCTOR_ROLE", "") != "bench":
        return None
    clip, f0 = SH.playhead(port)
    if not clip or f0 is None:
        return None
    try:
        inv = json.loads((Path(pose_dir) / "inventory.json").read_text(encoding="utf-8"))
        row = (inv.get("clips") or inv).get(clip) or {}
    except (OSError, ValueError, AttributeError):
        row = {}
    spans = SH.load_spans(pose_dir, str(row.get("file") or ("clip-%s.mp4" % clip)))
    if not spans:
        return None
    fps = float(row.get("fps") or 24.0)
    lead = float(SH.lib_value("HOUSE_SPEECH_HOLD_LEAD_S", pose_dir, "0.9") or 0.9)    # her first sound after a piece is asked for
    frags = SH.fragments(text)
    n_frames = SH.load_n(pose_dir, str(row.get("file") or ("clip-%s.mp4" % clip)))     # a loop comes round: its spans on the next pass
    plan = SH.plan(frags, spans, f0, fps, n_frames=n_frames, lead_s=lead)
    if not plan or (len(plan) == 1 and plan[0]["hold"] is None):
        return None
    style = SH.resume_style(pose_dir)
    log = os.environ.get("HOUSE_SPEECH_HOLD_LOG", "").strip()
    base = [sys.executable, str(Path(__file__).resolve())] + _argv_without_text(argv)
    print("speech hold: %d piece(s) over %d span(s) on %s from f%d, resume %s" % (len(plan), len(spans), clip, f0, style), file=sys.stderr, flush=True)
    cur = {"p": None}

    def _stop(signum, frame):  # noqa: ARG001 - the group's stop: end the piece on the air, say no more
        p = cur["p"]
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass
        sys.exit(128 + int(signum))

    try:
        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
    except (ValueError, OSError):
        pass
    rc_all, n_hold = 0, 0
    for i, piece in enumerate(plan):
        got = SH.wait_before(port, clip, spans, frags[piece["frags"][0]], fps, lead_s=lead, n_frames=n_frames)
        said = piece["text"]
        # the line was CUT here for a span (planned) or had to wait (live): either way she resumes in the library's style
        if i > 0 and (got is not None or piece.get("hold") is not None):
            said = SH.resume_text(style, piece, frags, n_hold, SH.bridges(pose_dir))
            n_hold += 1
        rowlog = {"t": round(time.time(), 3), "clip": clip, "piece": i + 1, "of": len(plan), "said": said, "style": style,
                  "hold": got, "frame_at_start": SH.playhead(port)[1], "lead_s": round(lead, 2)}
        print("speech hold: piece %d/%d%s: %s" % (i + 1, len(plan), (" after %.2f s held (%s)" % (got["held_s"], got["why"])) if got else "",
                                                 said[:80]), file=sys.stderr, flush=True)
        if log:
            try:
                with open(log, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rowlog) + "\n")
            except OSError:
                pass
        fd, tmp = tempfile.mkstemp(prefix="speak-held-", suffix=".txt")
        os.close(fd)
        try:
            Path(tmp).write_text(said, encoding="utf-8")
            env = dict(os.environ, HOUSE_SPEECH_HOLD_CHILD="1", HOUSE_SPEAK_PIECE="%d/%d" % (i + 1, len(plan)))
            env.pop("HOUSE_SPEAK_SMILE_TAIL", None)
            if _SHEET_SMILE and i == len(plan) - 1:
                env["HOUSE_SPEAK_SMILE_TAIL"] = str(_SHEET_SMILE)
            t_spawn = time.time()
            cur["p"] = subprocess.Popen(base + ["--text-file", tmp], env=env)
            # HER REAL START-UP (measured 2026-11-16: 7-13 s to first sound when lines queue on the one voice), read on this piece: the time
            # until the bench is on the air becomes the lead for the next pieces' holds
            while cur["p"].poll() is None and time.time() - t_spawn < 30.0:
                try:
                    if SH.bench_state(port).get("on_air"):
                        lead = max(0.3, min(15.0, time.time() - t_spawn))
                        break
                except Exception:  # noqa: BLE001 - no reading, keep the lead
                    break
                time.sleep(0.05)
            rc = cur["p"].wait()
            cur["p"] = None
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if rc != 0:
            rc_all = rc
    return rc_all


# A VOICE OVERRUN IS COUNTED (builder S for foreman ff, 2026-11-29; his Wall 08:15: one 692-character piece of hers came back
# from Pocket as 83.7 s of sound, about twice its text). HOUSE_SPEAK_VOICE_OVERRUN_LOG=1: when the sound a line received
# from Pocket is longer than the bound for its text, max(4 s, 1.8 x characters / 16.5), the line log carries "voice_overrun"
# {text, chars, audio_s, bound_s}, so a gate report can count it. 1.8, not the service's per-chunk 2.2: a whole line spreads
# one chunk's babble over all its words (the 08:15 line was 1.95 x the median pace; his worst good Pocket line of 244 since
# 11-08 is 1.72 x). Off = today.
VOICE_OVERRUN_X, VOICE_OVERRUN_MIN_S, VOICE_CHARS_PER_S = 1.8, 4.0, 16.5


def voice_overrun_log_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_VOICE_OVERRUN_LOG", "0").strip().lower() in ("1", "true", "yes", "on")


def note_voice_overrun(text: str, nbytes: int, sr: int, engine: str | None = None) -> bool:
    """True (and the line log's voice_overrun) when Pocket's sound for this text ran past its bound. Never raises."""
    try:
        if not voice_overrun_log_on():
            return False
        eng = str(engine if engine is not None else (_LINE.get("engine") or "")).lower()
        if "pocket" not in eng:
            return False
        t = str(text or "").strip()
        audio_s = float(nbytes) / 2.0 / float(sr or 24000)
        bound = max(VOICE_OVERRUN_MIN_S, VOICE_OVERRUN_X * len(t) / VOICE_CHARS_PER_S)
        if audio_s <= bound:
            return False
        _LINE["voice_overrun"] = {"text": t[:300], "chars": len(t), "audio_s": round(audio_s, 2), "bound_s": round(bound, 2)}
        print("voice: overrun, %.1f s of sound for %d characters (bound %.1f s)" % (audio_s, len(t), bound),
              file=sys.stderr, flush=True)
        return True
    except Exception:  # noqa: BLE001
        return False


def main() -> int:
    import time  # tool-hold check

    ap = argparse.ArgumentParser()
    ap.add_argument("--text", default="")
    ap.add_argument("--text-file", type=Path, default=None)
    ap.add_argument("--voice", default="crissa")
    ap.add_argument(
        "--engine",
        default=None,
        help="auto|voice (the streamed voice) or a machine engine (default HOUSE_SPEAK_ENGINE or auto)",
    )
    ap.add_argument("--sink", default=None, help="Pulse sink (default: VOICE_SINK or pactl default)")
    ap.add_argument("--prepare-hold", action="store_true",
                    help='fetch her voice now, play nothing until "go" on stdin (the ear\'s bridge, prepare and hold)')
    ap.add_argument("--expect-release-at", type=float, default=0.0,
                    help="a held line: the wall time the bridge expects to release it (B3: the drawn head starts on the loop "
                         "frame on the glass then)")
    ap.add_argument("--fh-line", default="",
                    help="(HOUSE_SPEAK_ANNOUNCED) the bridge's name for this piece, used for the drawing and the player")
    ap.add_argument("--prepare-hold-max-s", type=float, default=30.0,
                    help="a held line never released within this many seconds ends unheard")
    ap.add_argument("--yield-on-mic", action="store_true",
                    help="(HOUSE_SPEAK_MIC_HOLD=1) exit 75 unheard if the bare-metal mic-in-use flag is busy before broadcast")
    ap.add_argument("--out", type=Path, default=None, help="optional wav keep path")
    ap.add_argument("--wav", type=Path, default=None,
                    help="TILES DRILL (2026-09-13): play this file's own audio (any media, "
                         "ffmpeg decodes it) instead of the voice — aligned whole-line, tempo 1 — "
                         "so the tiles walk a filmed harvest's real voice")
    ap.add_argument("--words", type=Path, default=None,
                    help="TILES DRILL: the film's timeline (visemes/<stem>.timeline.json: words with "
                         "a/b in film frames at fps) — the sheet walks these, no aligner")
    ap.add_argument("--tempo", type=float, default=None,
                    help="playback speed, pitch-preserving (default env HOUSE_SPEAK_TEMPO or 1.0)")
    ap.add_argument(
        "--ref-fallback",
        action="store_true",
        help="if the voice is down, play its ref wav (not the text)",
    )
    ap.add_argument(
        "--force",
        action="store_true",
        help="speak even during house-tool-hold (rare)",
    )
    ap.add_argument(
        "--pa-yield",
        action="store_true",
        help="cut a running PA line (SIGTERM + requeue) and exit",
    )
    ap.add_argument(
        "--not-before",
        type=float,
        default=0.0,
        help="unix time: synth now, paplay no earlier (vocative sit-up)",
    )
    ap.add_argument(
        "--bare-wake",
        action="store_true",
        help="fixed scripted bare wake ack (eligible for stored 'Hey.' fast path and relief-valve bypass)",
    )
    args = ap.parse_args()
    _LINE["bare_wake"] = bool(getattr(args, "bare_wake", False))
    raw_buffer_env = os.environ.get("HOUSE_SPEAK_BUFFER", "0")
    _venv = resolve_voice_env(VOICE_ALIASES.get(args.voice.strip().lower(), args.voice.strip().lower()))
    if _venv:
        os.environ.update(_venv)
        print("voice switches: " + " ".join("%s=%s" % (k.replace("HOUSE_MOUTH_", "").lower(), v)
                                            for k, v in sorted(_venv.items())), file=sys.stderr, flush=True)
    _LINE["t_args"] = round(time.time(), 3)
    _FH_NAME["name"] = str(getattr(args, "fh_line", "") or "").strip()[:80]
    _pc = str(os.environ.get("HOUSE_SPEAK_PIECE") or "")
    if _FH_NAME["name"] and _pc.count("/") == 1 and _pc.replace("/", "").isdigit() and not _pc.startswith("1/"):
        _FH_NAME["name"] += "-s" + _pc.split("/")[0]  # (ANNOUNCED) a line this script cut into pieces: NAME-s1, NAME-s2 ...
    reply_piece_note("start", now=_LINE.get("t_process"))     # (INREPLY, with its switch only)
    lift_arm(args.not_before)   # (build 29 part I-3) head up before the clip bows, BEFORE the loop clock is read from the player below
    prime_sheet_lead()   # resolve the lead before any sound: never a wait inside the hop stream
    prime_tune()         # and the rest of the tune, off the same answer (2026-09-27)
    prime_flashhead_lead()   # her sound later for the drawn head, only when the player says it is on and answering
    if args.pa_yield:
        print(f"pa_yield={int(bool(pa_yield()))}", flush=True)
        return 0
    if args.tempo is not None:
        global TEMPO
        TEMPO = args.tempo
    text = args.text
    if args.text_file:
        text = args.text_file.read_text(encoding="utf-8").strip()
    if not text:
        print("missing text", file=sys.stderr)
        return 2
    _sw_rc = _try_stored_wake_ack(args, text, raw_buffer_env)
    if _sw_rc is not None:
        return _sw_rc
    if args.not_before and args.not_before > 0:
        global _NOT_BEFORE
        _NOT_BEFORE = float(args.not_before)
        # Drain the voice during the sit-up so the prefix is not added after land.
        os.environ["HOUSE_SPEAK_STREAM"] = "0"
        os.environ["HOUSE_SPEAK_BUFFER"] = "1"
    global _SHEET_SMILE, _SHEET_LOUD_MASK
    _st = _sheet_tags()
    if _st is not None:
        text, _SHEET_SMILE = _st.pop_emote(text)      # [smile] / [smirk] / [frown] leave the line here, before it is cut into pieces; the name is kept
        _SHEET_SMILE = _SHEET_SMILE or os.environ.get("HOUSE_SPEAK_SMILE_TAIL") or None     # the last piece of a line that carried one
    _HOLD["max_s"] = float(args.prepare_hold_max_s or 30.0)
    _HOLD["expect_release_at"] = float(args.expect_release_at or 0.0) or None      # (B3) the bridge's expected "go" (09)
    _MIC_YIELD["on"] = bool(getattr(args, "yield_on_mic", False))
    if not os.environ.get("HOUSE_SPEAK_PIECE") and not os.environ.get("HOUSE_SPEECH_HOLD_CHILD"):
        if os.environ.get("HOUSE_CONDUCTOR_ROLE", "") == "bench":
            _wait_release()                          # a bench's speech hold plays its own pieces: released first
        held = speak_held(text, _argv_unheld(sys.argv[1:]))           # SPEECH HOLDS (lib/speech_hold, the library's HOUSE_SPEECH_HOLD, dark): None = as before
        if held is not None:
            return held
    pieces = line_pieces(text)
    if len(pieces) > 1:
        _wait_release()                              # pieces are their own processes: they start only once released
        return speak_pieces(pieces, _argv_unheld(sys.argv[1:]))
    _LINE["chars"] = len(text)
    _CUT["text"] = text                  # a cut keeps the line as asked, whole (cut_note)

    global _AIR_TEXT, _AIR_WHO
    # Must be armed before any mouth opens: a name-interrupt killpg's this
    # process group, and the default handler would skip every `finally`.
    try:
        signal.signal(signal.SIGTERM, _air_sigterm)
        signal.signal(signal.SIGINT, _air_sigterm)
    except (ValueError, OSError):
        pass
    voice = VOICE_ALIASES.get(args.voice.strip().lower(), args.voice.strip().lower())
    # Mouth / aligner never sees [laugh] etc. — Turbo keeps tags only on the TTS line.
    _mouth_text = _st.mouth_line(text) if _st is not None else text      # under the sheet-tag switch a [laugh] is "ha ha ha" to her mouth, never to her voice
    if _SP is not None and hasattr(_SP, "strip_bracket_tags"):
        mouth_src, _k, _u = _SP.strip_bracket_tags(_mouth_text)
    else:
        mouth_src = _mouth_text
    _AIR_TEXT = cap_text(mouth_src, MOUTH_TEXT_CAP, "mouth")
    _SHEET_LOUD_MASK = _st.loud_word_mask(_mouth_text) if _st is not None else None      # per word of the mouth line; the voice never sees the tags
    _AIR_WHO = _ROLL_WHO.get(voice, voice) or "crissa"
    # A BENCH SAY IS NOT THE HOUSE TALKING (2026-09-15). The Composer's bench
    # conductor spawns this with HOUSE_SPEAK_WHO_TAG=bench. The ear gate must
    # stay exactly as it is — speaking / deaf_until is how STT vetoes the echo,
    # and the room SHOULD go deaf while a tuning line plays out of the same
    # speakers — but the wall's caption is not the bench's business. So the
    # one writer keeps writing and the readers filter: who becomes
    # "crissa@bench" and the glass skips it.
    _tag = (os.environ.get("HOUSE_SPEAK_WHO_TAG") or "").strip().lower()
    if _tag:
        _AIR_WHO = "%s@%s" % (_AIR_WHO, _tag)
    _calm, _calm_src = resolve_calm(_AIR_WHO)
    if _calm > 0:
        os.environ["HOUSE_MOUTH_CALM_HOPS"] = str(_calm)
        print("calm merge %d hops - %s" % (_calm, _calm_src), file=sys.stderr, flush=True)
    global PLAY_TARGET_DB, PLAY_ALLOW_CUT
    if PLAY_MATCH_LOUD:
        PLAY_TARGET_DB, PLAY_ALLOW_CUT = play_target_for(_AIR_WHO)
    if not args.force:
        blocked = _tool_hold_blocks(voice)
        if blocked:
            print(f"skipped tool_hold voice={voice} ({blocked})", flush=True)
            return 0
    try:
        sink = resolve_sink(args.sink)
    except Exception as e:  # noqa: BLE001 — crissa_audio.SinkNotFound, shim on only
        if type(e).__name__ != "SinkNotFound":
            raise
        # Before the duck, the lock and any air stamp: nothing has moved.
        print("refused sink: %s" % e, flush=True)
        return 3
    try:
        _duck = Ducked(sink, int(float(os.environ.get("HOUSE_SPEAK_DUCK_PCT", "0") or 0)))
        _duck.__enter__()
        import atexit
        atexit.register(_duck.__exit__, None, None, None)
    except Exception:  # noqa: BLE001
        pass
    engine = pick_engine(args.engine)
    # THE LOG NAMES THE ENGINE THAT SPEAKS (2026-10-06, crissatest: Kokoro spoke and the line named the streamed voice).
    # The seam decides first; only the house's own path keeps pick_engine's choice.
    tts_cfg = _crissa_tts_cfg() if not args.wav else None
    if tts_cfg is not None:
        engine = str(tts_cfg.get("engine") or "none")
    _LINE["engine"] = _STREAMED["name"] or engine
    print(f"voice={voice} sink={sink} engine={_LINE['engine']}", flush=True)
    min_pcm = int(os.environ.get("HOUSE_SPEAK_MIN_PCM", "12000"))
    if args.wav:
        # the pacer car: the harvest's own voice through the same clock
        try:
            dec = subprocess.run(
                ["ffmpeg", "-loglevel", "quiet", "-i", str(args.wav), "-vn", "-f", "s16le",
                 "-ar", "24000", "-ac", "1", "pipe:1"], capture_output=True, timeout=120)
            pcm = dec.stdout
        except Exception as e:  # noqa: BLE001
            print(f"wav decode fail: {e}", file=sys.stderr)
            return 2
        if len(pcm) < min_pcm:
            print("wav decode fail: short", file=sys.stderr)
            return 2
        # the drill honours HOUSE_SPEAK_TEMPO (tempo x rate from the conductor,
        # which paces the film the same): stretch once here, clock at 1
        pcm = stretch_pcm(pcm, 24000, TEMPO)
        if args.words:
            global _GIVEN_WORDS
            _GIVEN_WORDS = timeline_words_heard(args.words, TEMPO)
            if not _GIVEN_WORDS:
                print("drill: --words %s has no usable words — the aligner stands in" % args.words,
                      file=sys.stderr, flush=True)
        # THE FILM'S OWN VOICE IS NOT LEVELLED (the User 2026-09-18 pm: "the volume boost hurt my
        # ears"): the drill plays the harvest exactly as the film plays it — measured, the
        # boost had lifted harvest-talk-back 7.5 dB (−25.8 → −18.3) with its peaks crushed to
        # −1 dB by the limiter. What the User heard from the clip is what the drill says.
        # Kill HOUSE_SPEAK_DRILL_MATCH_LOUD=1 restores the levelling on this path.
        if os.environ.get("HOUSE_SPEAK_DRILL_MATCH_LOUD", "0").strip().lower() in ("1", "true", "on", "yes"):
            pcm = boost_play_pcm(pcm, 24000)[0]
        elif os.environ.get("HOUSE_SPEAK_WAV_LEVEL", "0").strip().lower() in ("1", "true", "on", "yes"):
            # round 40 N22: a line of HER voice rendered ahead (her opener), not a film: levelled as her live lines are
            pcm = boost_play_pcm(pcm, 24000)[0]
        # ...BUT A FILM LOUDER THAN THE VOICE BAND MAY BE CUT DOWN TO IT (the User 2026-10-03, "say textbox not the clip
        # voice is so much softer ... can barely hear it"): the -26 band was read off clip-talk-back-harvest, the one film
        # at -26; every other take in both libraries sits at -11 to -14 median, 12-15 dB over a levelled Say. A cut
        # crushes no peak and hurts no ear. HOUSE_SPEAK_FILM_TO_BAND=1 (a bench drop-in; off = the film as it is).
        if os.environ.get("HOUSE_SPEAK_FILM_TO_BAND", "0").strip().lower() in ("1", "true", "on", "yes"):
            from loudness import apply_gain, gain_to
            _g = gain_to(pcm, 24000, PLAY_TARGET_DB, allow_cut=True)
            if _g < 1.0:
                pcm = apply_gain(pcm, _g)
                print("film track cut %.1f dB to the voice band" % (20.0 * math.log10(_g)), file=sys.stderr, flush=True)
        out = args.out or Path(tempfile.mkstemp(suffix=".wav", prefix="house-drill-")[1])
        pcm_to_wav(pcm, out, sr=24000, tempo=1.0)
        paplay(out, sink, pcm=pcm, sr=24000, clock_tempo=1.0,
               align_wait_s=float(os.environ.get("HOUSE_ALIGN_WAIT_BUFFERED_S", "8")))
        print(f"ok drill bytes={len(pcm)} sr=24000 src={args.wav} clock={_CLOCK_HOW or 'letter clock (no alignment landed)'}", flush=True)
        return 0
    turbo = voice_is_turbo()
    spoken = normalize_for_voice(text, keep_turbo_tags=turbo)
    # backups and the announcer are never Turbo: they get the line with no [tag] (else they say "laugh")
    spoken_plain = normalize_for_voice(text, keep_turbo_tags=False) if turbo else spoken
    if turbo and _SP is not None and hasattr(_SP, "classify_bracket_tags"):
        known, _unk = _SP.classify_bracket_tags(text or "")
        if known:
            print(
                "turbo-tags for TTS: %s" % ", ".join("[%s]" % k for k in known),
                file=sys.stderr,
                flush=True,
            )

    def _play(pcm: bytes, sr: int, tag: str, note: str = "") -> int:
        _wait_release()                              # prepare and hold: nothing is played before the release
        pcm = boost_play_pcm(pcm, sr)[0]
        out = args.out or Path(tempfile.mkstemp(suffix=".wav", prefix="house-speak-")[1])
        if pack_plays_heard():
            pcm = play_heard(pcm, sr, out, sink, keep=bool(args.out))
            extra = f" note={note}" if note else ""
            print(f"ok {tag} bytes={len(pcm)} sr={sr} out={out}{extra}", flush=True)
            return 0
        applied = pcm_to_wav(pcm, out, sr=sr)
        paplay(out, sink, pcm=pcm, sr=sr, clock_tempo=applied)
        extra = f" note={note}" if note else ""
        print(f"ok {tag} bytes={len(pcm)} sr={sr} out={out}{extra}", flush=True)
        return 0

    def _play_chunks(chunks, sr: int, tag: str) -> int:
        """Play PCM chunks as they arrive (Audio8's stream, the User 2026-10-08): one raw paplay on the sink, the
        first chunk is the first sound. Where the page plays the sound, the chunks are gathered and played whole."""
        _wait_release()                              # prepare and hold: nothing is played before the release
        lift_hold(lead_s=LEAD_SILENCE_MS / 1000.0 + MOUTH_LATENCY_MS / 1000.0)      # (build 29 part I-3) chunks road: the first chunk is the first sound
        if pack_plays_heard():
            return _play(b"".join(chunks), sr, tag)
        player = subprocess.Popen(
            ["paplay", f"--device={sink}", "--raw", f"--rate={sr}", "--channels=1", "--format=s16le",
             "--latency-msec=100"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        total, t0, first_at = 0, time.time(), None
        try:
            for chunk in chunks:
                if not chunk:
                    continue
                if first_at is None:
                    first_at = time.time()
                player.stdin.write(boost_play_pcm(chunk, sr)[0])
                player.stdin.flush()
                total += len(chunk)
        finally:
            try:
                player.stdin.close()
            except OSError:
                pass
            player.wait(timeout=120)
        if first_at is None:
            print(f"tts fail (audio8): the stream carried no audio", file=sys.stderr, flush=True)
            return 1
        print(f"ok {tag} bytes={total} sr={sr} first_sound_ms={int((first_at - t0) * 1000)}", flush=True)
        return 0

    def _try_house(name: str) -> int | None:
        """This machine's own engine (lib/house_voices) says the line; None when it cannot."""
        fn = _house_engine(name)
        if fn is None:
            return None
        try:
            pcm, sr = fn(spoken_plain, voice, cap_text)
        except Exception as e:
            print(f"{name} fail: {e}", flush=True)
            return None
        if len(pcm) < min_pcm:
            print(f"{name} fail: short ({len(pcm)} bytes)", flush=True)
            return None
        return _play(pcm, sr, name)

    def _try_backup() -> int | None:
        """The main voice did not speak: the machine's named backup does, and the log says which.

        A pack's streamed voice asks its tier's WHOLE backup chain in order (ship review 2026-10-07: Turbo's
        [pocket, kokoro, say] was cut to Pocket alone, so a pack without Pocket fell silent with `say` right there)."""
        chain = list(_STREAMED.get("backup_chain") or []) if _STREAMED["name"] else []
        if not chain or os.environ.get("HOUSE_SPEAK_BACKUP"):
            chain = [BACKUP] if BACKUP else []
        if not chain:
            return None
        if len(chain) == 1 and not _STREAMED["name"] and _house_engine(chain[0]) is not None:
            return _try_house(chain[0])           # a machine's own backup, as before
        main = _main_name()                    # a pack names its streamed voice (Turbo, Pocket); else this machine's
        for b in chain:
            print(f"{main} miss — backup {b} speaks", flush=True)
            try:
                rc = (_try_house(b) if _house_engine(b) is not None
                      else _try_crissa_tts(spoken_plain, voice, _play, min_pcm, {"engine": b}))
            except Exception as e:  # noqa: BLE001  made but not played (2026-10-07): the next backup, and the log says why
                print(f"backup {b} fail: {e}", flush=True)
                rc = 1
            if rc != 0:
                continue
            print(f"voice: {main.capitalize()} did not speak this line; {b} spoke it", file=sys.stderr, flush=True)
            if _STREAMED["name"]:
                try:                              # on screen too: the status mark says who stood in and for whom
                    import crissa_tts
                    crissa_tts._note_spoke(b, main, "%s did not speak this line" % main)
                except Exception:  # noqa: BLE001
                    pass
            return 0
        return None

    # THE VOICE SEAM (2026-09-28): a named engine (CRISSA_TTS, or the `tts` block of
    # <crissa home>/agent.json) speaks the line and hands its PCM to _play, the same
    # buffered route a backup takes — MouthAir builds her mouth from whatever audio it
    # gets. Unset (the house) never imports the module: its streamed voice -> backup as before.
    tts_rc = _try_crissa_tts(spoken, voice, _play, min_pcm, tts_cfg, play_chunks=_play_chunks) if tts_cfg is not None else None
    if tts_rc is not None:
        return tts_rc

    if ANNOUNCER and ANNOUNCER not in (MAIN, "voice") and voice in ("announcer",):
        # the machine's announcer voice says the announcer's lines (a pack on a streamed voice: Kokoro); the house names none
        print(f"announcer line — {ANNOUNCER}", flush=True)
        chain = _STREAMED.get("announcer_chain") or []
        if not _HOUSE and chain:
            # a pack (2026-10-06): the announcer's own order through the seam (Pocket, Kokoro, say)
            rc = _try_crissa_tts(spoken_plain, voice, _play, min_pcm, {"engine": chain[0], "announcer_chain": chain})
        else:
            rc = (_try_house(ANNOUNCER) if _house_engine(ANNOUNCER) is not None
                  else _try_crissa_tts(spoken_plain, voice, _play, min_pcm, {"engine": ANNOUNCER}))
        if rc == 0:
            return rc
        print(f"announcer {ANNOUNCER} did not speak — {_main_name()}", flush=True)

    if engine != MAIN and _house_engine(engine) is not None:
        rc = _try_house(engine)
        if rc is not None:
            return rc
        print(f"{engine} miss — {_main_name()}", flush=True)

    try:
        # STREAMING playback (User 2026-08-04: 6-14s of buffered synthesis
        # read as "nothing" — first sound must land in ~1s). Chunks play as
        # The voice produces them; the lead-silence pad still wakes the sink.
        streamed = 0
        sr = 24000
        buf = b""
        stream_on = os.environ.get("HOUSE_SPEAK_STREAM", "1") != "0"
        _zs = _za() if stream_on else None
        if _zs is not None and not _zs.can_stream():
            # a Mac with no ffplay: afplay reads files, so the line is buffered whole (2026-09-28)
            stream_on = False
        if stream_on:
            streamed, sr, buf = voice_stream_play(spoken, voice, sink)
        if streamed >= min_pcm:
            note_voice_overrun(spoken, streamed, sr)         # (P3) a gate report counts these
            out = args.out
            if out:
                pcm_to_wav(buf, out, sr=sr)
            print(f"ok {_main_name()}-stream bytes={streamed} sr={sr}"
                  + (f" out={out}" if out else ""), flush=True)
            return 0
        if pcm_is_playable(buf, min_pcm=min_pcm):
            # Stream path already downloaded a complete clip (skip-play leftover).
            # Play it — do not fight the voice a second time under a full GPU.
            return _play(buf, sr, _main_name())
        # short/failed stream → the robust buffered path (normalize + retry)
        pcm, sr, note = voice_pcm_robust(text, voice, keep_turbo_tags=turbo)
        if len(pcm) < min_pcm:
            raise RuntimeError(f"{_main_name()} returned short audio ({len(pcm)} bytes)")
        # THE ENVELOPE MUST BE THE AUDIO THE SINK PLAYS. This path is reached
        # only when the stream FAILED, so `buf` is the short/empty leftover that
        # failed `pcm_is_playable` — `pcm` is the good retry from
        # voice_pcm_robust. Passing buf wrote the right wav and then built her
        # mouth from the wrong bytes: MouthAir got a truncated envelope, so on
        # every slow-voice turn her mouth barely moved while the full line played.
        # The wav and the envelope have to come from the same buffer.
        return _play(pcm, sr, _main_name(), note)
    except Exception as e:
        print(f"{_main_name()} fail: {e}", flush=True)
        why, made = why_failed(e)
        if engine == MAIN or engine != BACKUP:      # a backup already tried first is not asked twice
            rc = _try_backup()
            if rc is not None:
                return rc
        if not args.ref_fallback:
            backups = " -> ".join(_STREAMED.get("backup_chain") or []) or BACKUP or "none"
            if made:
                print(
                    "no speech engine answered (voice %s, backup %s): %s. Start them, name another engine "
                    "(CRISSA_TTS), or pass --ref-fallback for ref-wav only." % (
                        VOICE_URL or "not configured", backups, why),
                    file=sys.stderr,
                )
            else:
                print(
                    "she could not be heard: %s (her voice: %s at %s; backup %s)" % (
                        why, _main_name().capitalize(),
                        (VOICE_URL or "not configured").rsplit("/stream", 1)[0].replace("http://", ""), backups),
                    file=sys.stderr,
                )
            return 1
        # ref fallback — audible identity, not the requested text.
        # The voice's own ref, then Crissa's; the house adds its own order (lib/house_voices).
        candidates = (_HV.ref_candidates(voice, REFS) if _HV is not None
                      else [REFS / f"{voice}.wav", REFS / "crissa.wav"])
        wav = next((p for p in candidates if p.is_file()), None)
        if not wav:
            print("no ref wav", file=sys.stderr)
            return 1
        paplay(wav, sink)
        print(f"ok ref-fallback {wav} (text NOT spoken)", flush=True)
        return 0


def _line_end(rc, ended: str) -> None:
    if _LINE.get("_ended"):
        return
    _LINE["_ended"] = True
    reply_piece_note("end")                          # (INREPLY, with its switch only) the next piece reads it
    t0 = _LINE.get("_t0")
    _line_log("end", rc=rc, ended=ended, clock=_CLOCK_HOW or "letter",
              ms=round((time.time() - t0) * 1000) if t0 else None)


def _warm_wait(stream=None) -> int | None:
    """A WARM house-speak (dd 11-25, G2: a new house-speak process took 0.3-0.6 s to start before her voice was even asked,
    on the path to her first sound, drawn head or tiles). `--warm` (the only argument): the process starts, loads, and waits
    on stdin for one JSON line {"argv": [...]}, the arguments it would have been started with (the bridge's handshake, 09);
    then it runs as if started with them now (its line log and clock start at that line). A closed stdin (EOF, or an empty
    line) = not needed: it ends at once, nothing logged, nothing played. None = go on; an int = exit with it."""
    if sys.argv[1:] != ["--warm"]:
        return None
    stream = sys.stdin if stream is None else stream
    t = time.time()
    line = stream.readline()
    if not str(line).strip():
        return 0
    try:
        real = [str(a) for a in json.loads(line)["argv"]]
    except (ValueError, KeyError, TypeError):
        print("warm: the line is not {\"argv\": [...]}", file=sys.stderr, flush=True)
        return 2
    if "--warm" in real:
        return 2
    sys.argv = [sys.argv[0]] + real
    _LINE["warm_waited_s"] = round(time.time() - t, 3)
    return None


def _logged_main() -> int:
    warm = _warm_wait()
    if warm is not None:
        return warm
    _LINE["_t0"] = time.time()
    _LINE["by"] = _parent_name()
    _LINE["who_tag"] = os.environ.get("HOUSE_SPEAK_WHO_TAG") or None
    argv = sys.argv[1:]
    _LINE["voice"] = argv[argv.index("--voice") + 1] if "--voice" in argv[:-1] else None
    _LINE["drill"] = "--wav" in argv
    _start_hold(argv)
    _line_log("start")
    try:
        rc = main()
    except SystemExit as e:
        _line_end(e.code if isinstance(e.code, int) else 1, "exit")
        raise
    except BaseException as e:
        _line_end(1, "exception %s" % type(e).__name__)
        raise
    _line_end(rc, "return")
    return rc


if __name__ == "__main__":
    raise SystemExit(_logged_main())
