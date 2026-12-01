"""SHEET TAGS: SHE SAYS WHEN SHE IS LOUD (crissa-a2f + crissa-3d, 2026-11-14; dark: HOUSE_MOUTH_SHEET_TAGS=1).

The User 2026-11-14 (via crissa-3d): "Loud ... goes for widest"; "Can we have Crissa emote ... she could throw a smile or tag with
excitedly or loudly and that triggers big 3rd rank." Her brain writes the line, so it knows. Three tags, and the "!":

    [loudly] / [excitedly]   from the tag to the end of its sentence, her open vowels wear the 3rd rank (<V>@loud; never @setup)
    a word ending in "!"     that word is loud (measured on talk-map-1's shouts against her film: 5 of 8 notes wear @loud)
    [smile]                  a NON-VERBAL smile: after the line's last word her mouth wears the library's smile SERIES, tile by tile, on whatever
                             render she is on (the User 2026-11-15: "smile should trigger a *series of tiles* rendered anchored to her face";
                             "we have a flourish with crissa herself in it, smile non-verbal is mouth tiles on that render"). It is not the
                             filmed smile flourish and cues nothing.

The tags never reach a voice: Turbo keeps its own three ([laugh] [chuckle] [cough]) and an unknown [word] is passed to it to try, so
under the switch these are taken out of the voice line (lib/speakable.for_turbo_tts); the mouth line never carried any [tag].
Nothing here needs Audio2Face. The loud spans ride the mouth mailbox's `clock` note as seconds after air_at ("loud": "1.20-1.85,2.40-3.10")
and the painter asks loud_at(). Off = every function here is a no-op for the line: the text is untouched and no span is posted."""
from __future__ import annotations

import os
import re

LOUD_TAGS = frozenset({"loudly", "excitedly"})
SMILE_TAG = "smile"
# EMOTES SHE CAN INVOKE FROM HER LINE (the User 2026-11-15: "expressions that can be invoked by emotions"; "smile, smirk, frown ... we can invoke
# in emotes straight from crissa"): a silent one is a SERIES cell of that name in the library, worn after the line's last word. The default list;
# a library's HOUSE_MOUTH_EMOTES line (comma separated) names its own. A name with no cell in the library wears today's rest.
EMOTES = ("smile", "smirk", "frown")


def emotes() -> frozenset:
    raw = os.environ.get("HOUSE_MOUTH_EMOTES", "")
    got = [x.strip().lower() for x in raw.split(",") if x.strip()]
    return frozenset(got or EMOTES)


SHEET_TAGS = LOUD_TAGS | frozenset(EMOTES)
_RE_TAG = re.compile(r"\[([A-Za-z][\w-]*)\]")
_CLOCK_KEY = "loud"
_CLOCK_CHARS = 120               # mouth_mailbox keeps a clock string to 120 characters


def on() -> bool:
    return os.environ.get("HOUSE_MOUTH_SHEET_TAGS", "0").strip().lower() in ("1", "true", "on", "yes")


def _tidy(t: str) -> str:
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\s+([.,!?;:])", r"\1", t).strip()


def strip(text: str) -> str:
    """the line without the three sheet tags; every other [tag] is left exactly as it was"""
    mine = LOUD_TAGS | emotes()
    return _tidy(_RE_TAG.sub(lambda m: " " if m.group(1).lower() in mine else m.group(0), text or ""))


def pop_emote(text: str) -> tuple:
    """(the line without its emote tags, the LAST emote named or None): [smile] / [smirk] / [frown] ... leave the line here"""
    found = [None]
    mine = emotes()

    def repl(m):
        if m.group(1).lower() in mine:
            found[0] = m.group(1).lower()
            return " "
        return m.group(0)

    out = _RE_TAG.sub(repl, text or "")
    return (_tidy(out) if found[0] else (text or "")), found[0]


def pop_smile(text: str) -> tuple:
    """(the line without [smile], whether it was there): the 11-14 name, kept for its callers"""
    out, name = pop_emote(text)
    return out, bool(name)


# A LAUGH IS A SOUND SHE MAKES, SO HER MOUTH MAKES IT TOO (the User 2026-11-15, on the dev Composer: "Her mouth does not move for the laugh. not at
# all."). Turbo voices [laugh] and [chuckle]; the mouth line had every [tag] removed, so the sheet and the aligner had no words under that sound and
# she rested through it. Under the switch the MOUTH line (never the voice line) carries stand-in words there, which the speller spells and the
# aligner places on the laugh's own sound.
VOICED_TAGS = {"laugh": "ha ha ha", "chuckle": "heh heh", "shush": "shh"}       # Turbo voices [shush] too (his 11-15 list: "maybe a Shh")


def mouth_line(text: str) -> str:
    """the line for the mouth and the aligner: Turbo's voiced tags become the words of their sound; every other [tag] is left for the caller to strip"""
    return _RE_TAG.sub(lambda m: " " + VOICED_TAGS[m.group(1).lower()] + " " if m.group(1).lower() in VOICED_TAGS else m.group(0), text or "")


def _tokens(text: str) -> list:
    from mouth_viseme import word_tokens
    return word_tokens(_RE_TAG.sub(" ", text or "").lower())


def loud_word_mask(text: str) -> list:
    """one bool per word of the MOUTH line (the line with every [tag] removed, as mouth_viseme.word_tokens cuts it): the word is loud.
    A loud tag marks from itself to the end of its sentence; a word ending in "!" marks itself. A line whose words cannot be counted the
    same way in pieces as whole marks nothing."""
    from mouth_viseme import ends_sentence
    raw = text or ""
    whole = _tokens(raw)
    out: list = []
    loud = False
    pos = 0
    for m in list(_RE_TAG.finditer(raw)) + [None]:
        seg = raw[pos:(m.start() if m else len(raw))]
        for tok in _tokens(seg):
            bang = tok.rstrip("\"')] ").endswith("!")
            out.append(bool(loud or bang))
            if ends_sentence(tok):
                loud = False
        if m is not None:
            if m.group(1).lower() in LOUD_TAGS:
                loud = True
            pos = m.end()
    return out if len(out) == len(whole) else [False] * len(whole)


def loud_spans(word_spans, mask) -> list:
    """[(a, b)] seconds: the loud words' own spans, neighbours joined. `word_spans` may cover only the first words of the line."""
    out: list = []
    for (a, b), is_loud in zip(word_spans or [], mask or []):
        if not is_loud or b is None or a is None or float(b) <= float(a):
            continue
        a, b = float(a), float(b)
        if out and a - out[-1][1] <= 0.12:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def encode(spans) -> str:
    """"1.20-1.85,2.40-3.10": whole spans only, as many as fit the mailbox's clock note"""
    s = ""
    for a, b in spans or []:
        part = "%.2f-%.2f" % (float(a), float(b))
        nxt = part if not s else s + "," + part
        if len(nxt) > _CLOCK_CHARS:
            break
        s = nxt
    return s


def decode(s) -> list:
    out = []
    for part in str(s or "").split(","):
        a, sep, b = part.strip().partition("-") if not part.strip().startswith("-") else ("", "", "")
        try:
            if sep and float(b) > float(a):
                out.append((float(a), float(b)))
        except ValueError:
            continue
    return out


def clock_note(spans) -> dict:
    """what house-speak adds to the line's `clock` note; {} when there is nothing loud"""
    s = encode(spans)
    return {_CLOCK_KEY: s} if s else {}


def loud_at(clock, air_at, now) -> bool:
    """THE PAINTER'S QUESTION: is the instant `now` inside a loud span of the line on the air? False for anything missing or wrong."""
    try:
        if not isinstance(clock, dict) or air_at is None or not clock.get(_CLOCK_KEY):
            return False
        t = float(now) - float(air_at)
        return any(a <= t < b for a, b in decode(clock[_CLOCK_KEY]))
    except (TypeError, ValueError):
        return False


# ---- THE NON-VERBAL SMILE (2026-11-15) -------------------------------------------------------------------------------------------------
SMILE_KEY = "smile"              # the mailbox clock note's key AND the library's cell: <pitch bin>/<yaw bin>/smile = an ORDERED list of tiles
SMILE_S = 1.25                   # how long the series takes; a library's HOUSE_MOUTH_SMILE_S line changes it


def smile_seconds() -> float:
    try:
        v = float(os.environ.get("HOUSE_MOUTH_SMILE_S", "") or SMILE_S)
        return v if 0.2 <= v <= 6.0 else SMILE_S
    except ValueError:
        return SMILE_S


EMOTE_KEY = "emote"             # the clock note: "<name>@<start>-<end>", seconds after air_at; the name is also the library's cell key


def emote_note(name: str, start_s: float, dur_s: float | None = None) -> dict:
    """what house-speak adds to the clock note: which emote and its span ({"emote": "smirk@5.20-6.45"})"""
    d = smile_seconds() if dur_s is None else float(dur_s)
    a = max(0.0, float(start_s))
    return {EMOTE_KEY: "%s@%.2f-%.2f" % (str(name or SMILE_TAG).lower(), a, a + d)}


def smile_note(start_s: float, dur_s: float | None = None) -> dict:
    return emote_note(SMILE_TAG, start_s, dur_s)


def emote_at(clock, air_at, now):
    """THE PAINTER'S QUESTION: (the emote's name = its cell key, how far through it `now` is, 0 <= x < 1); None when there is none now"""
    try:
        if not isinstance(clock, dict) or air_at is None or not clock.get(EMOTE_KEY):
            return None
        name, _, span = str(clock[EMOTE_KEY]).partition("@")
        t = float(now) - float(air_at)
        for a, b in decode(span):
            if a <= t < b and name:
                return name, (t - a) / (b - a)
        return None
    except (TypeError, ValueError):
        return None


def smile_frac(clock, air_at, now):
    got = emote_at(clock, air_at, now)
    return got[1] if got else None


def series_tile(tiles, frac):
    """the tile of an ordered series at `frac` of its time, each tile an equal share; None for an empty series"""
    tiles = list(tiles or [])
    if not tiles or frac is None:
        return None
    return tiles[min(len(tiles) - 1, max(0, int(float(frac) * len(tiles))))]
