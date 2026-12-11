"""Digits and number words are one thing when two texts are MATCHED (build 28, plan A12).

Cohere Transcribe writes "Genesis 1", "chapter 21", "the 3rd" where the older ear wrote words, and her own spoken lines may
say either. For MATCHING ONLY (her own voice heard back, the title a reading names against the one found) both sides are put
in one form: zero to twenty, the tens, "twenty one" to "ninety nine" as a number, and "first" to "tenth" as 1st to 10th.
Nothing here edits what a person sees or what is sent to the brain, and the interrupt-word list is not read through it.

A byte-equal copy sits in crissa_bridge/numwords.py (a test holds them equal): the ear and the bridge each stand alone."""
from __future__ import annotations

_UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen twenty").split()
UNITS = {w: str(i) for i, w in enumerate(_UNITS)}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
        "ninety": 90}
ORDINALS = {"first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th", "fifth": "5th", "sixth": "6th",
            "seventh": "7th", "eighth": "8th", "ninth": "9th", "tenth": "10th"}
ONES = {w: i for i, w in enumerate(_UNITS[1:10], 1)}          # one .. nine, the part after a tens word


def canon_word(w: str) -> str:
    """One lower-case word in its matching form ("one" -> "1", "third" -> "3rd", "twenty" -> "20"); any other word as is."""
    return UNITS.get(w) or ORDINALS.get(w) or (str(TENS[w]) if w in TENS else w)


def canon_tokens(tokens: list, compound: bool = True) -> list:
    """The tokens in matching form; with `compound` a tens word and a unit after it ("twenty", "one") become "21"."""
    out: list = []
    i = 0
    while i < len(tokens):
        w = tokens[i]
        if compound and w in TENS and i + 1 < len(tokens) and tokens[i + 1] in ONES:
            out.append(str(TENS[w] + ONES[tokens[i + 1]]))
            i += 2
            continue
        out.append(canon_word(w))
        i += 1
    return out


def canon(norm_text: str) -> str:
    """A text already normalised to lower-case words (a-z, 0-9, spaces) in matching form."""
    return " ".join(canon_tokens(norm_text.split()))


def value(text: str):
    """The number a chapter or verse is said as: "21", "twenty one", "twenty-one", "thirty", "seven" -> int, else None."""
    t = " ".join((text or "").lower().replace("-", " ").split())
    if t.isdigit():
        return int(t)
    got = canon_tokens(t.split())
    return int(got[0]) if len(got) == 1 and got[0].isdigit() else None


NUMBER_WORDS = "|".join(sorted(list(UNITS) + list(TENS), key=len, reverse=True))
# a chapter / verse as said: digits, or number words ("twenty", "twenty one", "twenty-one")
NUMBER_RE = r"(?:\d{1,3}|(?:%s)(?:[\s-]+(?:%s))?)" % (NUMBER_WORDS, "|".join(w for w in ONES))
