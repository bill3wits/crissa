"""Spoken-text hygiene for every house mouth.

User 2026-08-06: announcer and anyone in speech mode must not read symbols
or long IDs aloud. Tables/code/URLs stay on the wall; speech is prose.

  "task t8732a088 done"  →  "task done"   (keys dropped, no tails)
  bare UUID / sha        →  dropped
  pipes, fences, URLs    →  stripped or "a link"

Import from scripts (house-speak, house-keeper) and plugins; rail-voice
ear_bridge can load the same file by path.
"""
from __future__ import annotations

import os
import re
from typing import Match

# A DOT BETWEEN DIGITS NEVER ENDS A SENTENCE (round 17, the User 2026-10-13, .101: "What model are you?" was answered
# "grok-4." - the id grok-4.20-0309-non-reasoning lost "20-0309-non-reasoning" as a machine key, and the "4." left
# behind ended her sentence for every splitter after it; 3.14159265 went the same way, to "3."). A machine key is never
# taken to start inside a dotted number (just after "<digit>."), and a stamp dropped right after one takes its own
# hyphen with it: grok-4.20-0309-non-reasoning -> grok-4.20. Kill: HOUSE_SPEAKABLE_NUMBER_DOT=0 (the old patterns).
_NUMBER_DOT = os.environ.get("HOUSE_SPEAKABLE_NUMBER_DOT", "1").strip().lower() not in ("0", "false", "no", "off")
_NOT_IN_NUMBER = r"(?<!\d\.)" if _NUMBER_DOT else ""

# Tokens that look like machine IDs (hex runs, UUIDs, board card ids t+hex, etc.)
_RE_UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_RE_SHA = re.compile(_NOT_IN_NUMBER + r"\b[0-9a-fA-F]{7,40}\b")
# t8732a088, card-ab12cd, task_9f3a2c1b — letter prefix optional
_RE_TASKISH = re.compile(
    r"\b(?:task|card|ticket|issue|commit|sha|id)[\s#:_\-]*"
    r"([A-Za-z]{0,3}[0-9A-Fa-f]{6,})\b",
    re.I,
)
_RE_HEX_TOKEN = re.compile(_NOT_IN_NUMBER + r"\b[A-Za-z]{0,2}[0-9A-Fa-f]{6,}\b")
_RE_LONG_ALNUM = re.compile(_NOT_IN_NUMBER + (r"(?:(?<=\d)-)?" if _NUMBER_DOT else "")
                            + r"\b(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{12,}\b")
_RE_PATH = re.compile(r"(?:^|[\s\"'(])(/[\w./+~@%-]{6,})")
_RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.\w+\b")


def _tail3(tok: str) -> str:
    alnum = re.sub(r"[^A-Za-z0-9]", "", tok or "")
    if not alnum:
        return ""
    # Speak last 3 as individual-ish syllables the voice can clear: "a o eight"
    return alnum[-3:].lower()


def _id_phrase(tok: str, label: str = "an ID") -> str:
    """Drop machine keys entirely (User 2026-08-25). Do not speak tails."""
    return ""


def _hex_idify(m: Match[str]) -> str:
    tok = m.group(0)
    digits = sum(c.isdigit() for c in tok)
    # pure words / short numbers stay
    if digits < 2 and not re.search(r"[a-fA-F]", tok):
        return tok
    # short readable words like "room12" — keep if mostly letters and short
    if len(tok) < 6:
        return tok
    letters = sum(c.isalpha() for c in tok)
    if letters >= 4 and digits <= 2 and len(tok) <= 8:
        return tok
    # Bare hex/sha: do not say "an ID ending in e2b" (2026-08-25 PA lock-in).
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", tok):
        return ""
    return _id_phrase(tok, "an ID")


_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S | re.I)
_THINK_OPEN = re.compile(r"<think>.*$", re.S | re.I)   # an opener with no close: nothing after it is speech
_THINK_TAGS = re.compile(r"</?think>", re.I)


def strip_thinking(text: str) -> str:
    """Reasoning never reaches the mouth. The agent runtime's chunker strips <think> on
    the streaming path; this is the belt for every other caller (PA lines,
    house-speak, a reply pasted into a tool)."""
    t = _THINK_BLOCK.sub(" ", text or "")
    t = _THINK_OPEN.sub(" ", t)
    t = _THINK_TAGS.sub(" ", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()



# ---------------------------------------------------------------------------
# Times, money, dates (2026-10-06 voice bake-off). The port rule below used to
# eat clock times ("3:45 PM" -> "3 a port PM") and the symbol sweep dropped "$"
# ("$1,284.50" -> "1,284.50") and "/" in dates ("11/02/2026" -> "11 02 2026").
# They are lifted out before the sweep and put back afterwards: as written for
# display (wall, type, logs keep "3:45 PM"), as words for the mouth. Words are
# our own few lines, not num2words (LGPL), so the file ships anywhere.
# ---------------------------------------------------------------------------
_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
         "fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_SCALES = ((10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand"))
_ORD_IRREG = {"one": "first", "two": "second", "three": "third", "five": "fifth",
              "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
_MONTHS = ("January February March April May June July August September October "
           "November December").split()


def num_words(n: int) -> str:
    """12 -> 'twelve', 1284 -> 'one thousand two hundred eighty-four'."""
    n = int(n)
    if n < 0:
        return "minus " + num_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _TENS[t] + ("-" + _ONES[o] if o else "")
    if n < 1000:
        h, r = divmod(n, 100)
        return _ONES[h] + " hundred" + (" " + num_words(r) if r else "")
    for size, name in _SCALES:
        if n >= size:
            q, r = divmod(n, size)
            return num_words(q) + " " + name + (" " + num_words(r) if r else "")
    return str(n)


def ordinal_words(n: int) -> str:
    """2 -> 'second', 15 -> 'fifteenth', 21 -> 'twenty-first'."""
    w = num_words(n)
    head, sep, last = w.rpartition("-") if "-" in w.split(" ")[-1] else w.rpartition(" ")
    if last in _ORD_IRREG:
        last = _ORD_IRREG[last]
    elif last.endswith("y"):
        last = last[:-1] + "ieth"
    else:
        last += "th"
    return head + sep + last


def year_words(y: int) -> str:
    """2026 -> 'twenty twenty-six', 2005 -> 'two thousand five', 1999 -> 'nineteen ninety-nine'."""
    y = int(y)
    if 2000 <= y <= 2009 or not 1100 <= y <= 2099:
        return num_words(y)
    hi, lo = divmod(y, 100)
    if lo == 0:
        return num_words(hi) + " hundred"
    return num_words(hi) + " " + ("oh " + _ONES[lo] if lo < 10 else num_words(lo))


def _decimal_words(raw: str) -> str:
    """'1,284.50' -> 'one thousand two hundred eighty-four point five zero'."""
    raw = raw.replace(",", "")
    whole, _, frac = raw.partition(".")
    out = num_words(int(whole or 0))
    if frac:
        out += " point " + " ".join(_ONES[int(c)] for c in frac)
    return out


# 3:45, 3:45 PM, 10:05:30 a.m., 15:30. Not 10.0.0.5:22 (dotted host) and not a
# 3+ digit tail (:8005 stays a port). Minutes must be 00-59.
_RE_TIME = re.compile(
    r"(?<![\w.:])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)"
    r"(?:\s?([AaPp])\.?\s?[Mm]\b\.?)?"
)
_CUR = {"$": ("dollar", "dollars", "cent", "cents"), "€": ("euro", "euros", "cent", "cents"),
        "£": ("pound", "pounds", "penny", "pence")}
_SCALE_WORD = {"k": "thousand", "m": "million", "mm": "million", "b": "billion", "bn": "billion",
               "thousand": "thousand", "million": "million", "billion": "billion"}
def figures_on() -> bool:
    """(CRISSA_SPEAKABLE_FIGURES, default 1, 12-18) a spoken figure keeps its meaning: '%' is said 'percent', a spaced '=' '/' '+' '×'
    between figures are said, '$6.235 million' is not split, a label colon before a new sentence is a stop. 0 = as before."""
    return os.environ.get("CRISSA_SPEAKABLE_FIGURES", "1").strip().lower() not in ("0", "false", "no", "off")


def ratios_on() -> bool:
    """(CRISSA_SPEAKABLE_RATIOS, default 1, 12-19) a figure with a unit letter is said whole: '1.199x' 'one point one nine nine times',
    '5x' 'five times', '1.20×' 'one point two zero times', '250 bps' 'two hundred fifty basis points', '.5' 'point five',
    '$1.5MM' 'one point five million dollars', 'trailing-12' 'trailing twelve', '16,000-token' 'sixteen thousand token'.
    The screen keeps its figures. 0 = as before."""
    return os.environ.get("CRISSA_SPEAKABLE_RATIOS", "1").strip().lower() not in ("0", "false", "no", "off", "")


# 1.199x, 5x, 1.20×, 250 bps, .5: a figure glued to its unit. A letter or digit after the x (4x4, 0x1F) means it is not a ratio.
_RE_RATIO = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:x|\s?\u00d7)(?!\w)(?!\s*[$(]?\d)")
_RE_BPS = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s?(?:bps|bips)\b", re.I)
_RE_LEAD_DOT = re.compile(r"(?<![\w.,])\.(\d+)(?!\w|\.\d)")
# 'trailing-12' and '16,000-token': the hyphen beside a figure is a space (GPT-4 -> 'GPT 4')
_RE_HYPH_NUM = re.compile(r"(?<=[A-Za-z])-(?=\d{1,6}(?![\w.,]))|(?<=\d)-(?=[A-Za-z])")


def _ratio_say(m: Match[str]) -> str:
    return _decimal_words(m.group(1) + (m.group(2) or "")) + " times"


_RE_MONEY = re.compile(
    r"([$€£])\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?"
    r"(?:\s?(thousand|million|billion|bn|mm|[kKmMbB])\b)?"
)
_RE_MONEY_MM = re.compile(_RE_MONEY.pattern.replace("|mm|", "|mm|MM|"))   # '$1.5MM' (CRISSA_SPEAKABLE_RATIOS)
# a figure of more than two decimals before a scale word ($6.235 million) is one amount, not '$6.23' and a stray 5
_RE_MONEY_SCALED = re.compile(
    r"([$€£])\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{3,}))"
    r"(?:\s?(thousand|million|billion|bn|mm|[kKmMbB])\b)"
)
# US numeric dates with a year: 11/02/2026, 1/5/26. ISO: 2026-10-06.
_RE_DATE_US = re.compile(r"(?<![\w/])(1[0-2]|0?[1-9])/(3[01]|[12]\d|0?[1-9])/(\d{4}|\d{2})(?![\w/])")
_RE_DATE_ISO = re.compile(r"(?<![\w-])(\d{4})-(1[0-2]|0[1-9])-(3[01]|[12]\d|0[1-9])(?![\w-])")


def _say_time(m: Match[str]) -> str:
    h, mi, sec, ap = int(m.group(1)), int(m.group(2)), m.group(3), m.group(4)
    out = num_words(h)
    if mi == 0:
        out += "" if ap else " o'clock" if h <= 12 else " hundred"
    elif mi < 10:
        out += " oh " + _ONES[mi]
    else:
        out += " " + num_words(mi)
    if sec and int(sec):
        out += " and " + num_words(int(sec)) + " seconds"
    if ap:
        out += " a.m." if ap.lower() == "a" else " p.m."
    return out


def _say_money(m: Match[str]) -> str:
    sym, whole, cents, scale = m.group(1), m.group(2), m.group(3), m.group(4)
    one, many, sub1, subn = _CUR[sym]
    n = int(whole.replace(",", ""))
    if scale:
        amount = _decimal_words(whole + ("." + cents if cents else ""))
        return f"{amount} {_SCALE_WORD[scale.lower()]} {many}"
    c = int((cents or "0").ljust(2, "0"))
    if n == 0 and c:
        return f"{num_words(c)} {sub1 if c == 1 else subn}"
    out = f"{num_words(n)} {one if n == 1 else many}"
    if c:
        out += f" and {num_words(c)} {sub1 if c == 1 else subn}"
    return out


def _say_date(month: int, day: int, year: str) -> str:
    y = int(year)
    if len(year) == 2:
        y += 2000
    return f"{_MONTHS[month - 1]} {ordinal_words(day)}, {year_words(y)}"


# Placeholders made only of letters that are not hex digits, so the ID and
# hex sweeps below leave them alone.
_PH_DIGITS = "ghjkmnpqrs"


def _ph(i: int) -> str:
    return "zqxw" + "".join(_PH_DIGITS[int(c)] for c in str(i)) + "wxqz"


_RE_PH = re.compile(r"zqxw([%s]+)wxqz" % _PH_DIGITS)


def _lift_numbers(t: str, spoken: bool = True) -> tuple[str, list[tuple[str, str]]]:
    """Swap times, money and dates for placeholders. Returns (text, [(written, spoken)])."""
    held: list[tuple[str, str]] = []

    def keep(written: str, spoken: str) -> str:
        held.append((written, spoken))
        return " " + _ph(len(held) - 1) + " "

    t = _RE_DATE_ISO.sub(lambda m: keep(m.group(0), _say_date(int(m.group(2)), int(m.group(3)), m.group(1))), t)
    t = _RE_DATE_US.sub(lambda m: keep(m.group(0), _say_date(int(m.group(1)), int(m.group(2)), m.group(3))), t)
    if figures_on():
        t = _RE_MONEY_SCALED.sub(lambda m: keep(m.group(0), _say_money(m)), t)
    t = (_RE_MONEY_MM if (spoken and ratios_on()) else _RE_MONEY).sub(lambda m: keep(m.group(0), _say_money(m)), t)
    if spoken and ratios_on():
        t = _RE_BPS.sub(lambda m: keep(m.group(0), _decimal_words(m.group(1) + (m.group(2) or "")) + " basis points"), t)
        t = _RE_RATIO.sub(lambda m: keep(m.group(0), _ratio_say(m)), t)
        t = _RE_LEAD_DOT.sub(lambda m: keep(m.group(0), "point " + " ".join(_ONES[int(c)] for c in m.group(1))), t)
    t = _RE_TIME.sub(lambda m: keep(m.group(0), _say_time(m)), t)
    return t, held


def _drop_numbers(t: str, held: list[tuple[str, str]], spoken: bool) -> str:
    def put(m: Match[str]) -> str:
        i = int("".join(str(_PH_DIGITS.index(c)) for c in m.group(1)))
        return held[i][1 if spoken else 0] if i < len(held) else ""
    t = _RE_PH.sub(put, t)
    t = re.sub(r"\s+([.,?!])", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


_RE_PLAIN_NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(%|st|nd|rd|th)?(?![\w]|\.\d)")


def numbers_to_words(text: str) -> str:
    """Every number as words, for engines with no text front end of their own.

    Times, money and dates first (as for_speech does), then ordinals (15th),
    percentages, plain integers and decimals. A standalone 1100-2099 reads as a
    year. Digits glued to letters (GPT4, v2, x86) are left alone.
    """
    t, held = _lift_numbers(text or "")
    if ratios_on():
        t = _RE_HYPH_NUM.sub(" ", t)

    def plain(m: Match[str]) -> str:
        whole, frac, suf = m.group(1), m.group(2), m.group(3)
        if suf in ("st", "nd", "rd", "th") and not frac:
            return ordinal_words(int(whole.replace(",", "")))
        if not frac and not suf and "," not in whole and len(whole) == 4 and 1100 <= int(whole) <= 2099:
            return year_words(int(whole))
        w = _decimal_words(whole + (frac or ""))
        return w + (" percent" if suf == "%" else "")

    t = _RE_PLAIN_NUM.sub(plain, t)
    return _drop_numbers(t, held, spoken=True)



# THE (rr) TEXT FIX (2026-12-05, his 14:07 reading: "for you.. In the beginning" and "God s Spirit" on the sheet and the
# feed). CRISSA_SPEAKABLE_TEXT_FIX=1: (1) a paragraph break after text that already ends a sentence adds no second full
# stop; (2) a curly apostrophe (U+2019, U+2018, U+02BC) between two letters becomes a straight ' and is kept (the straight
# one was always kept, so every voice already says it). Quotes elsewhere strip as before. Read at each call; default 0 =
# today, byte for byte.
_RE_CURLY_APOS_IN_WORD = re.compile(r"(?<=[^\W\d_])[\u2019\u2018\u02bc](?=[^\W\d_])")


def _text_fix_on() -> bool:
    return os.environ.get("CRISSA_SPEAKABLE_TEXT_FIX", "0").strip().lower() in ("1", "true", "yes", "on")


# SPOKEN FILE NAMES (b30, PLAN-20261216-build-30 clean-up 12: 'the spoken form drops file names and paths ("a file called a
# file")'). CRISSA_SPOKEN_FILE_NAMES, default 1: SPOKEN, a file name is said by its own words and what it is ('deal-memo.docx'
# -> 'deal memo document', a path ending in 'rent_roll.xlsx' -> 'rent roll spreadsheet'); a name that is mostly an ID is 'a data file'
# and the like; a path that is not a file is 'a path', as before. The SCREEN (for_display) is unchanged. 0 = today ('a file',
# 'a path') when spoken too.
FILE_KINDS = {"docx": "document", "doc": "document", "odt": "document", "rtf": "document",
              "xlsx": "spreadsheet", "xlsm": "spreadsheet", "xls": "spreadsheet", "ods": "spreadsheet", "csv": "spreadsheet",
              "pdf": "PDF", "pptx": "slides", "ppt": "slides", "odp": "slides",
              "txt": "text file", "md": "notes", "json": "data file", "jsonl": "data file",
              "yaml": "settings file", "yml": "settings file", "toml": "settings file", "cfg": "settings file",
              "conf": "settings file", "py": "script", "sh": "script", "log": "log", "wav": "recording",
              "mp3": "recording", "html": "page", "png": "picture", "jpg": "picture", "jpeg": "picture", "mp4": "film"}
_RE_FILE_ANY = re.compile(r"\b([\w][\w.-]*?)\.(" + "|".join(sorted(FILE_KINDS, key=len, reverse=True)) + r")\b", re.I)
_RE_FILE_OLD = re.compile(r"\b[\w.-]+\.(?:md|json|jsonl|ya?ml|py|sh|txt|log|wav|html|toml|cfg|conf)\b", re.I)
_RE_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
_FILE_WORDS_MAX = 8


def spoken_file_names_on() -> bool:
    return os.environ.get("CRISSA_SPOKEN_FILE_NAMES", "1").strip().lower() not in ("0", "off", "false", "no", "")


def spoken_file_name(stem: str, ext: str) -> str:
    """'deal-memo', 'docx' -> 'deal memo document'; a stem that reads as an ID -> 'a data file' / 'an ...'."""
    kind = FILE_KINDS.get(ext.lower(), "file")
    words = [w for w in re.split(r"[-_.\s]+", _RE_CAMEL.sub(" ", stem or "")) if w]
    idish = (not words or len(words) > _FILE_WORDS_MAX
             or any(re.fullmatch(r"[0-9a-fA-F]{8,}", w) and any(c.isdigit() for c in w) for w in words)
             or any(re.fullmatch(r"\d{6,}", w) for w in words))
    if idish:
        return ("an " if kind[0].lower() in "aeiou" else "a ") + kind
    return " ".join(words) + " " + kind


def _spoken_file(m: Match[str]) -> str:
    return " " + spoken_file_name(m.group(1), m.group(2)) + " "


def _spoken_path(m: Match[str]) -> str:
    whole = m.group(0)
    lead = whole[0] if whole[0] in " \t\"'(" else ""
    last = m.group(1).rstrip("/.").rsplit("/", 1)[-1]
    f = _RE_FILE_ANY.fullmatch(last)
    return lead + (spoken_file_name(f.group(1), f.group(2)) if f else "a path")


# ROMAN NUMERALS READ AS NUMBERS (b30, his 12-16 16:03 reading of Great Expectations from the web: 'Chapter I' was read as
# the letter / the word 'I', 'XLIX' as letters). CRISSA_ROMAN_NUMERALS, default 1, SPOKEN only (the voice and the mouth
# read the same words; the screen keeps 'Chapter XIV'): a run of I V X L C D M that is a VALID numeral is read
#   (1) after Chapter / Book / Part / Volume / Act / Scene / Psalm / Section / Canto / Article / Appendix (any case), and a
#       few named series (World War, Phase, Stage, Type, Class, Tier, Title, Fund, Episode, Super Bowl), as the number:
#       'Chapter XIV' -> 'Chapter Fourteen', 'Act iv, scene ii' -> 'Act Four, scene Two';
#   (2) as a heading on its own ('XIV.' at a line's start, or between two sentences: 'the marshes. XIV. It was'), as the
#       number: 'Fourteen.';
#   (3) after a name (a title-cased word: 'Henry VIII', 'Louis XIV', 'Pope John XXIII', 'Thurston Howell III'), as
#       'the Eighth'.
# NEVER touched: the pronoun I in running text ('I said', 'Pip and I', 'the part I like', 'Tell George I said'), a single
# V / X / L / C / D / M mid-sentence ('Vitamin C', 'Medicare Part D', 'Appendix C', 'Malcolm X', 'Model X'), words that
# are not valid numerals (DID, CIVIL, LIVID, MILD) and capital acronyms after a name ('Washington DC', 'John Smith MD',
# 'Studio MIX', 'Apple ML': a numeral with L C D M after a name is read only after a ruler's name or a royal title).
# A single I after a keyword is a numeral only when what follows is not a lower-case word ('Chapter I.', 'Part I of',
# 'Book I, Chapter II'); a single I after a name only after a royal title ('Queen Elizabeth I') or at a clause's end
# ('the reign of Elizabeth I.'). 0 = today, byte for byte.
_ROMAN_VALID = re.compile(r"(?=[MDCLXVI])M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")
_ROMAN_VAL = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_ROMAN_TOKEN = r"(?<![\w'’-])([IVXLCDM]+|[ivxl]+)(?![\w-])(?!['’](?![sS]\b))"   # lower case: i v x l ('mix')
_ROMAN_KEYWORDS = ("chapter", "book", "part", "volume", "vol", "act", "scene", "psalm", "section", "canto", "article",
                   "appendix", "world war", "phase", "stage", "type", "class", "tier", "title", "fund", "episode",
                   "super bowl")
_ROMAN_L_OK = frozenset(("chapter", "psalm", "canto", "book", "volume", "vol", "super bowl"))   # 'Chapter L' = 50
_ROMAN_SERIES = frozenset(("world war", "phase", "stage", "type", "class", "tier", "title", "fund", "episode", "super bowl"))
_RE_ROMAN_KEY = re.compile(r"(?i:\b(" + "|".join(k.replace(" ", r"\s+") for k in sorted(_ROMAN_KEYWORDS, key=len, reverse=True))
                           + r"))(\.?)([ \t]+)" + _ROMAN_TOKEN)        # the keyword in any case, the numeral as written
_ROMAN_I_NEXT_OK = frozenset(("of", "and", "to", "through", "thru", "or", "in"))
# a heading alone: at the text's or a line's start, or after a sentence end (mid-text: two letters and more)
_RE_ROMAN_HEAD_LINE = re.compile(r"(?m)(^[ \t]*)([IVXL]+)(\.+|:|)(?=[ \t]*$|[ \t]+[A-Z\"“'‘])")
_RE_ROMAN_HEAD_MID = re.compile(r"(?<=[.!?][ \t])([IVXL]+)(\.+)(?=[ \t]+[\"“'‘]?[A-Z])")
_ROMAN_ABBREV = frozenset("mr mrs ms dr st jr sr prof gen capt col lt sgt rev hon no vol fig pp p ch sec art etc vs".split())
_ROMAN_TITLES = frozenset("king queen pope emperor empress tsar czar tsarina czarina kaiser prince princess duke duchess "
                          "pharaoh sultan shah saint st lord lady earl count countess archduke grand".split())
_ROMAN_RULERS = frozenset((
    "henry louis charles george edward william richard elizabeth mary james john paul pius leo gregory benedict innocent "
    "clement alexander peter ivan nicholas frederick philip philippe ferdinand napoleon ramses rameses amenhotep thutmose "
    "constantine justinian otto wilhelm friedrich ludwig gustav gustavus carl christian frederik olaf haakon harald "
    "alfonso felipe sancho pedro manuel victor umberto rudolf franz joseph leopold maximilian sigismund casimir "
    "vladimir basil michael andrew david robert kenneth duncan catherine isabella henri francis francois urban "
    "boniface sixtus julius martin adrian hadrian celestine honorius callixtus stephen eugene anne victoria "
    "mehmed suleiman selim murad bayezid ahmed mahmud rama amadeus ptolemy cleopatra antiochus seleucus darius "
    "xerxes artaxerxes cyrus herod agrippa juan carlos sebastian john-paul").split())
_ROMAN_NAME_STOP = frozenset("the a an in on at of and but or to for with by from as if so my our your his her its "
                             "their this that these those all some every each no not chapter book part act scene".split())
_RE_ROMAN_NAME = re.compile(r"(?<![\w'’-])((?:[A-Z][a-z]+\.?[ \t]+)?)([A-Z][a-z]+(?:['’-][A-Za-z]+)?)([ \t]+)"
                            r"([IVXLCDM]+)(?![\w-])(?!['’](?![sS]\b))")


def roman_numerals_on() -> bool:
    return os.environ.get("CRISSA_ROMAN_NUMERALS", "1").strip().lower() not in ("0", "off", "false", "no", "")


def roman_value(tok: str) -> int | None:
    """'XIV' -> 14, 'xlix' -> 49; None when it is not a valid numeral ('DID', 'IIII', 'VX', 'MIL')."""
    t = (tok or "").upper()
    if not t or not _ROMAN_VALID.fullmatch(t):
        return None
    total, prev = 0, 0
    for ch in reversed(t):
        v = _ROMAN_VAL[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total or None


def _cap_words(w: str) -> str:
    return " ".join(p[:1].upper() + p[1:] for p in w.split(" "))


def _next_word(text: str, end: int) -> str:
    """What follows a numeral: '' at the end / a line end / punctuation, else the next word."""
    m = re.match(r"[ \t]*([A-Za-z]+)?", text[end:])
    return (m.group(1) or "") if m else ""


def _single_i_ok_after_key(text: str, end: int) -> bool:
    w = _next_word(text, end)
    return not w or w.lower() in _ROMAN_I_NEXT_OK or (w[:1].isupper() and w != "I")


def spoken_roman_numerals(text: str) -> str:
    """Chapter XIV -> Chapter Fourteen; 'XIV.' as a heading -> 'Fourteen.'; Henry VIII -> Henry the Eighth (the voice
    only). Off (CRISSA_ROMAN_NUMERALS=0) or nothing to read: the text as it is."""
    if not text or not roman_numerals_on() or not re.search(r"[IVXLCDMivxlcdm]", text):
        return text

    def key(m: Match[str]) -> str:
        kw, dot, gap, tok = m.group(1), m.group(2), m.group(3), m.group(4)
        k = " ".join(kw.lower().split())
        if len(tok) == 1 and tok.islower() and k not in ("act", "scene", "canto", "psalm"):
            return m.group(0)                                  # 'the book i read': a lower-case i is a pronoun
        n = roman_value(tok)
        if n is None:
            return m.group(0)
        up = tok.upper()
        if len(up) == 1:
            if up in "CDM" or (up == "L" and k not in _ROMAN_L_OK):
                return m.group(0)                              # 'Vitamin C', 'Part D', 'Appendix C': a letter
            if up == "I" and not _single_i_ok_after_key(text, m.end()) and not (k in _ROMAN_SERIES and kw[:1].isupper()):
                return m.group(0)                              # 'the part I like': the pronoun ('Type I diabetes' reads)
        return kw + dot + gap + _cap_words(num_words(n))

    t = _RE_ROMAN_KEY.sub(key, text)

    def head_line(m: Match[str]) -> str:
        tok = m.group(2)
        n = roman_value(tok)
        if n is None or (len(tok) == 1 and tok == "L"):
            return m.group(0)
        if not m.group(3) and (len(tok) == 1 or re.match(r"[ \t]*\S", t[m.end():])):
            return m.group(0)                                  # no full stop: two letters and more, alone on the line
        if re.match(r"[ \t]+[A-Z]\.", t[m.end():]):            # 'V. S. Naipaul', 'I. M. Pei': initials
            return m.group(0)
        return m.group(1) + _cap_words(num_words(n)) + m.group(3)

    t = _RE_ROMAN_HEAD_LINE.sub(head_line, t)

    def head_mid(m: Match[str]) -> str:
        tok = m.group(1)
        n = roman_value(tok)
        if n is None or (len(tok) == 1 and tok != "I"):
            return m.group(0)                                  # 'Mr. V. Smith': a single V / X / L mid-text is a letter
        if tok == "I" and t[m.start() - 2:m.start() - 1] != ".":
            return m.group(0)                                  # 'Who did? I. Then': after a question it is the pronoun
        before = re.search(r"([A-Za-z]+)\.+[ \t]$", t[max(0, m.start() - 12):m.start()])
        if before and (before.group(1).lower() in _ROMAN_ABBREV or len(before.group(1)) == 1):
            return m.group(0)                                  # 'Mr. I.', 'J. V.': an abbreviation or an initial before
        if re.match(r"[ \t]+[A-Z]\.", t[m.end():]):
            return m.group(0)
        return _cap_words(num_words(n)) + m.group(2)

    t = _RE_ROMAN_HEAD_MID.sub(head_mid, t)

    def name(m: Match[str]) -> str:
        title, nm, gap, tok = m.group(1), m.group(2), m.group(3), m.group(4)
        n = roman_value(tok)
        if n is None or nm.lower() in _ROMAN_NAME_STOP:
            return m.group(0)
        royal = bool(title) and title.strip().rstrip(".").lower() in _ROMAN_TITLES
        ruler = royal or nm.lower() in _ROMAN_RULERS
        if len(tok) == 1 or re.search(r"[LCDM]", tok):
            if not ruler:
                return m.group(0)                              # 'Malcolm X', 'Washington DC', 'Smith MD'
            if tok == "I" and not royal and _next_word(t, m.end()):
                return m.group(0)                              # 'Tell George I said': the pronoun
        return title + nm + gap + "the " + _cap_words(ordinal_words(n))

    return _RE_ROMAN_NAME.sub(name, t)


_RE_LABEL_STOP = re.compile(r"(?<=[a-z])\s*:\s+(?=(?:The|A|An|This|These|Those|That|It|Its|We|I|There)\b)")


def _figure_signs(t: str, spoken: bool) -> str:
    """Signs that carry a figure's meaning. Spoken: '65%' -> '65 percent', and a spaced '=', '/', '+' or a '×' between figures is said
    ('equals', 'divided by', 'plus', 'times'). The screen keeps its own signs."""
    if not spoken:
        return t
    t = re.sub(r"%", " percent ", t)
    L, R = r"((?:[\d)]|wxqz))", r"(?=\$?\(?\d|zqxw)"          # a figure (or a lifted amount) on both sides: a word pair is left alone
    t = re.sub(L + r"\s*×\s*" + R, r"\1 times ", t)
    t = re.sub(L + r"\s+=\s+" + R, r"\1 equals ", t)
    t = re.sub(r"\s+=\s+(?=\$?\(?\d|zqxw)", " equals ", t)        # 'Debt service = $461,049'
    t = re.sub(L + r"\s+/\s+" + R, r"\1 divided by ", t)
    t = re.sub(L + r"\s+\+\s+" + R, r"\1 plus ", t)
    return t


def strip_unspeakable(text: str, *, spoken: bool = False) -> str:
    """Drop / rewrite structures a mouth cannot say cleanly.

    Display owns tables, code, URLs, full IDs. Speech gets titles and
    summaries; machine keys are dropped (User 2026-08-25).

    Times, money and dates survive: as written by default (display), as words
    when spoken=True (the mouth).
    """
    t, held = _lift_numbers(text or "", spoken)
    if spoken and ratios_on():
        t = _RE_HYPH_NUM.sub(" ", t)
    # fenced code, closed OR unclosed — never speakable
    t = re.sub(r"```[\s\S]*?(?:```|$)", " ", t)
    # markdown table rows and |---| separator lines
    t = re.sub(r"^\s*\|.*\|.*$", " ", t, flags=re.M)
    t = re.sub(r"^\s*[|+:\- ]{4,}\s*$", " ", t, flags=re.M)
    # inline code keeps its words, loses the ticks
    t = re.sub(r"`([^`\n]*)`", r"\1", t)
    # URLs
    t = re.sub(r"(?:https?://|www\.)\S+", "a link", t)
    # emails
    t = re.sub(_RE_EMAIL, "an email", t)
    # absolute paths
    _files = spoken_file_names_on()
    if _files and spoken:
        t = re.sub(_RE_PATH, _spoken_path, t)            # (b30) a path to a file is said as the file
    else:
        t = re.sub(_RE_PATH, lambda m: m.group(0)[0] + "a path" if m.group(0)[0] in " \t\"'(" else "a path", t)
    # bare filenames TTS spells (STEWARD-MS-REPORT.md, foo_bar.json)
    if _files and spoken:
        t = _RE_FILE_ANY.sub(_spoken_file, t)            # (b30) said by its words and kind
    else:
        t = _RE_FILE_OLD.sub(" a file ", t)              # the screen and the switch off: as before
    # ports such as :5000 or :8080 — "port five thousand" is long; say "a port"
    t = re.sub(r":\d{2,5}\b", " a port ", t)
    # bare board card ids t_abc123…
    t = re.sub(r"\bt_[0-9a-fA-F]{6,}\b", " ", t)
    # bullets / numbered items → plain sentence starts
    t = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", t, flags=re.M)
    # headings & emphasis marks (after fences so we don't un-fence code)
    t = re.sub(r"[#*_~]+", " ", t)
    # em/en dashes & arrows — TTS often says "dash" or "greater than"
    t = t.replace("—", ", ").replace("–", ", ").replace("→", " to ").replace("⇒", " to ")
    t = t.replace("…", ". ").replace("...", ". ")

    # "task t8732a088" / "card: ab12cd" → drop the key (title/summary stay)
    def _taskish(m: Match[str]) -> str:
        kind = (m.group(0).split()[0] if m.group(0) else "task").lower()
        kind = re.sub(r"[^a-z]", "", kind) or "task"
        if kind in ("sha", "commit", "id"):
            kind = "an ID"
        elif kind in ("task", "card", "ticket", "issue"):
            kind = kind
        else:
            kind = "task"
        return _id_phrase(m.group(1), kind)

    t = _RE_TASKISH.sub(_taskish, t)
    # full UUIDs
    t = _RE_UUID.sub(lambda m: _id_phrase(m.group(0), "an ID"), t)
    # long hex / shas (after taskish so we don't double-rewrite)
    t = _RE_SHA.sub(_hex_idify, t)
    t = _RE_HEX_TOKEN.sub(_hex_idify, t)
    # long opaque tokens (mixed alnum 12+)
    t = _RE_LONG_ALNUM.sub(
        lambda m: _id_phrase(m.group(0), "an ID")
        if sum(c.isdigit() for c in m.group(0)) >= 2
        else m.group(0),
        t,
    )
    # collapse repeated ID phrases
    t = re.sub(r"(?:(?:an ID|task|card) ending in \w+[\s,]*){2,}", "an ID ", t, flags=re.I)
    t = re.sub(r"(?:an ID[\s-]*){2,}", "an ID ", t)

    if figures_on():
        t = _figure_signs(t, spoken)
    # leftover symbols a TTS engine spells letter-by-letter or reads aloud
    t = t.replace("|", " ")
    t = t.replace("\\", " ")
    t = re.sub(r"[{}\[\]<>]", " ", t)
    t = re.sub(r"[@$%^&=+]+" if not figures_on() else r"[@$^&=+]+", " ", t)
    if _text_fix_on():
        # (rr) a curly apostrophe inside a word is an apostrophe ("God’s" -> "God's"), not a quote to strip
        t = _RE_CURLY_APOS_IN_WORD.sub("'", t)
    t = re.sub(r"[\"“”‘’]", " ", t)
    # colons as list glue ("Board: 34 tasks") → pause, not "colon"
    if figures_on():
        t = _RE_LABEL_STOP.sub(". ", t)               # 'Debt service: The term sheet' is two sentences, not 'Debt service, The term sheet'
    t = re.sub(r"\s*:\s*", ", ", t)
    # keep sentence punctuation . , ? ! ' -
    t = re.sub(r"[;]+", ",", t)
    t = re.sub(r"/{2,}", " ", t)
    t = re.sub(r"(?<!\w)/(?!\w)", " ", t)
    # strip any remaining non-prose junk (keeps letters, digits, basic punct)
    t = re.sub(r"[^\w\s.,?!'%-]", " ", t)

    t = re.sub(r"[ \t]+", " ", t)
    if _text_fix_on():
        # (rr) a paragraph break after a sentence that already ended is a space ("for you.\n\nIn" -> "for you. In")
        t = re.sub(r"(?<=[.!?])[ \t]*\n{2,}", " ", t)
    t = re.sub(r"\n{2,}", ". ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # collapse ", ," and trailing commas before period
    t = re.sub(r"(,\s*){2,}", ", ", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*\.", ".", t)
    t = re.sub(r"\s+\.", ".", t)
    t = re.sub(r"\(\s*\)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return _drop_numbers(t, held, spoken)


def clip_for_pa(text: str, max_chars: int = 160) -> str:
    """Hard cap for house PA — prefer sentence end, never trailing ellipsis glyph."""
    t = (text or "").strip()
    if not t:
        return t
    max_chars = max(40, min(int(max_chars), 280))
    if len(t) <= max_chars:
        return t
    cut = t[:max_chars]
    # prefer last sentence boundary
    for sep in (". ", "? ", "! "):
        i = cut.rfind(sep)
        if i >= 40:
            return cut[: i + 1].strip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(".,;: ") + "."


# The Y in Crissa is the pin (the User 2026-09-08: "the y helps them"). The voice
# reads "Zoe" as Zoo. Do not hyphenate to Zoh-ee — that was zooooeeeee.
# Phonetic respell is MOUTH-ONLY — logs, type, wall, memory keep "Crissa" / "Ada".
_RE_CRISSA = re.compile(r"\bCrissa\b", re.I)
_RE_ZOE = re.compile(r"\bZoe\b", re.I)
# Ada: short-a wrong; "AY-duh" → "A Why-duh"; "Aeda" → "Aeeda".
# Mouth form: dictionary ā′də (/ˈeɪ.də/) — the voice says "A-da". the User 2026-08-12.
_RE_ADA = re.compile(r"\bAda\b", re.I)
_CRISSA_SAY = "Crissa"
_ZOE_SAY = "Crissa"
_ADA_SAY = "ā′də"
# Reverse any leak (pipeline or model copy) so typed/logged text is the name.
_RESTORE_NAMES = (
    (re.compile(r"ā['′]d[əa]", re.I), "Ada"),
    (re.compile(r"\bAY-duh\b", re.I), "Ada"),
    (re.compile(r"\bA-da['′]?", re.I), "Ada"),
    (re.compile(r"\bZoh-ee\b", re.I), "Crissa"),
    (re.compile(r"\bZoh\b"), "Zoe"),
)


# CAPITAL WORDS SAID AS WORDS (b30, his 12-20 take: 'cheek - ed for checked'; the voice said the capital 'CHECKED' of a file name's
# stamp as 'cheek-ed' and the lower-case 'checked' right). CRISSA_SPOKEN_CAPS_WORDS, default 1, SPOKEN only (the voice and the
# mouth get the same words; the screen, logs and file names keep their capitals): a word written in ALL CAPITALS is handed to the
# voice in lower case when it is (a) on the stamp list below, any length, or (b) five or more letters with a vowel (LEASE, EBITDA).
# Left as written: four letters or fewer off the list (IC, NOI, DSCR, LTV, REIT, PDF), anything with a digit, single letters, 'I',
# mixed case. 0 = today, byte for byte.
_CAPS_STAMP_WORDS = frozenset(("CHECKED DRAFT FINAL REVIEWED APPROVED SIGNED EXECUTED REDLINE CLEAN COPY VOID PAID DONE SENT OPEN "
                               "HOLD NOTE NOTES SUMMARY MEMO CONFIDENTIAL PRIVILEGED NOT STATED").split())
_RE_CAPS_WORD = re.compile(r"(?<![\w'\u2019])[A-Z]{2,}(?![\w'\u2019])")


def spoken_caps_words_on() -> bool:
    return os.environ.get("CRISSA_SPOKEN_CAPS_WORDS", "1").strip().lower() not in ("0", "off", "false", "no", "")


def _caps_word(m: Match[str]) -> str:
    w = m.group(0)
    if w in _CAPS_STAMP_WORDS or (len(w) >= 5 and any(c in "AEIOU" for c in w)):
        return w.lower()
    return w


# a whole sentence in capitals (a run of three or more capital words, no digits) is lowered word by word when the run holds a
# word the rule above lowers: three letters and more, and the small joining words; two-letter codes (IC) stay as written
_CAPS_JOIN_WORDS = frozenset("OF TO IN ON AT BY OR AN AS IF IS IT NO SO UP WE BE DO HE ME MY".split())
_RE_CAPS_RUN = re.compile(r"(?<![\w'\u2019])[A-Z]{2,}(?:[ \t]+[A-Z]{2,}(?![\w'\u2019])){2,}(?![\w'\u2019])")
_RE_CAPS_RUN_WORD = re.compile(r"[A-Z]{2,}")


def _caps_run(m: Match[str]) -> str:
    run = m.group(0)
    if not any(_caps_word(w) != w.group(0) for w in _RE_CAPS_RUN_WORD.finditer(run)):
        return run
    return _RE_CAPS_RUN_WORD.sub(lambda w: w.group(0).lower() if len(w.group(0)) >= 3 or w.group(0) in _CAPS_JOIN_WORDS else w.group(0), run)


def spoken_caps_words(text: str) -> str:
    """'checked.docx' stamp 'CHECKED' -> 'checked'; 'IC memo', 'DSCR', 'T12' stay (CRISSA_SPOKEN_CAPS_WORDS)."""
    if not text or not spoken_caps_words_on():
        return text
    return _RE_CAPS_WORD.sub(_caps_word, _RE_CAPS_RUN.sub(_caps_run, text))


# BUSINESS ACRONYMS SAID BY THEIR LETTERS (b30, his 12-20 take: 'missed the acronyms often'; the voice guessed a word for NOI, EGI,
# IC, DSCR). CRISSA_SPOKEN_ACRONYMS: 'spaced' (default) = 'NOI' -> 'N O I'; 0 = the text as before, byte for byte. ('dots' is
# accepted and means spaced: 'N.O.I.' is cut mid-sentence by the sentence cutters (crissa_speechq.Sentences, house_announce.pa_pieces),
# which read the last dot plus a space as a sentence end.) The list is DATA: config/crissa-spoken-acronyms.json, with the person's own
# <state home>/spoken-acronyms.local.json merged over it. SPOKEN only: the voice and the mouth sheet get the letters (so the mouth
# shows letter shapes); the screen, logs and the kept reply do not. Runs BEFORE spoken_caps_words: that step lowers capital words of five
# letters and more (EBITDA, CAPEX), which would hide them from this list.
_ACR_CACHE: dict = {}
_ACR_NUM_END = re.compile(r"(?:\d|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
                          r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|"
                          r"thousand|million|billion))[ \t]*$", re.I)
_ACR_QUOTED = re.compile(r"[\"\u201c]([^\"\u201c\u201d\n]{1,60})[\"\u201d]")


def spoken_acronyms_mode(env=None) -> str:
    v = str((os.environ if env is None else env).get("CRISSA_SPOKEN_ACRONYMS", "spaced")).strip().lower()
    return "off" if v in ("0", "off", "false", "no", "") else "spaced"


def _acr_files(env=None) -> tuple:
    e = os.environ if env is None else env
    from pathlib import Path  # noqa: PLC0415
    shipped = e.get("CRISSA_SPOKEN_ACRONYMS_FILE") or str(Path(__file__).resolve().parent.parent / "config" / "crissa-spoken-acronyms.json")
    local = e.get("CRISSA_SPOKEN_ACRONYMS_LOCAL")
    if not local:
        try:
            try:
                import crissa_home  # noqa: PLC0415
            except ImportError:
                from lib import crissa_home  # type: ignore  # noqa: PLC0415
            local = str(Path(crissa_home.HOME) / "spoken-acronyms.local.json")
        except Exception:  # noqa: BLE001
            local = str(Path.home() / ".crissa" / "spoken-acronyms.local.json")
    return shipped, local


def _acr_read(path: str) -> tuple:
    import json  # noqa: PLC0415
    try:
        mt = os.stat(path).st_mtime
    except OSError:
        return (None, {})
    hit = _ACR_CACHE.get(path)
    if hit and hit[0] == mt:
        return hit
    try:
        d = json.loads(open(path, encoding="utf-8").read())
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    _ACR_CACHE[path] = (mt, d)
    return _ACR_CACHE[path]


def spoken_acronym_table(env=None) -> dict:
    """{'letters': [...], 'words': {NAME: respelling}, 'lower_before': {NAME: [heads]}, 'after_number': [...], 'letter_names': {}}"""
    shipped, local = _acr_files(env)
    out = {"letters": [], "words": {}, "lower_before": {}, "after_number": [], "letter_names": {}, "leave": [], "leave_after_number": []}
    for i, path in enumerate((shipped, local)):
        d = _acr_read(path)[1]
        up = lambda xs: [str(x).strip().upper() for x in (xs if isinstance(xs, list) else []) if str(x).strip()]  # noqa: E731
        for n in up(d.get("letters")):
            out["words"].pop(n, None)
            if n in out["leave"]:
                out["leave"].remove(n)
            if n not in out["letters"]:
                out["letters"].append(n)
        for n in up(d.get("leave")):                  # a name said as written: it leaves 'letters' and 'words' too
            if n in out["letters"]:
                out["letters"].remove(n)
            out["words"].pop(n, None)
            if n not in out["leave"]:
                out["leave"].append(n)
        out["leave_after_number"] += [n for n in up(d.get("leave_after_number")) if n not in out["leave_after_number"]]
        for k, v in (d.get("words") if isinstance(d.get("words"), dict) else {}).items():
            k = str(k).strip().upper()
            if k:
                if k in out["letters"]:
                    out["letters"].remove(k)
                if k in out["leave"]:
                    out["leave"].remove(k)
                out["words"][k] = str(v or "")
        for k, v in (d.get("lower_before") if isinstance(d.get("lower_before"), dict) else {}).items():
            out["lower_before"].setdefault(str(k).strip().upper(), [])
            out["lower_before"][str(k).strip().upper()] += [str(x).strip().lower() for x in (v if isinstance(v, list) else [])]
        out["after_number"] += [n for n in up(d.get("after_number")) if n not in out["after_number"]]
        for k, v in (d.get("letter_names") if isinstance(d.get("letter_names"), dict) else {}).items():
            out["letter_names"][str(k).strip().upper()[:1]] = str(v)
        if i == 1:
            for n in up(d.get("remove")):
                if n in out["letters"]:
                    out["letters"].remove(n)
                out["words"].pop(n, None)
                out["lower_before"].pop(n, None)
                if n in out["leave"]:
                    out["leave"].remove(n)
                if n in out["leave_after_number"]:
                    out["leave_after_number"].remove(n)
    return out


def _acr_letters(name: str, names: dict) -> str:
    ls = list(name)
    return " ".join(names[c] if c in names and (len(ls) < 2 or i < len(ls) - 1) else c for i, c in enumerate(ls))


def spoken_acronyms_general_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_SPOKEN_ACRONYMS_GENERAL", "1")).strip().lower() not in ("0", "off", "false", "no", "")


# THE GENERAL PASS (b30, his 12-22: 'pronouncing acronymns'; HBF, HBM, SSDs, GPU, FMS reached the voice as guessed words). After the
# listed names, a whole token of 2 to 4 capital letters (optional s / 's, optional digits glued after: HBM4, DDR5) is said by its
# letters through the same _acr_letters(). The lists are the EXCEPTIONS (data): 'words' (a respelling) and 'leave' /
# 'leave_after_number' (said as written). Never: inside a word, a file name, an email, a path, after $ # @, a short quoted name,
# a token of a run of three or more capital words (shouting), a stamp word (CHECKED, NOTE ...: the capital-words step lowers it),
# a small joining word (IT, NO, SO ...), a name the list keeps for a context (SF, only after a number). CRISSA_SPOKEN_ACRONYMS_GENERAL
# = 0: the 12-20 behaviour, byte for byte.
_ACR_GENERAL = re.compile(r"(?<![\w'\u2019./@#$%])([A-Z]{2,4})(s|['\u2019]s|['\u2019])?(\d+)?(?![\w@])(?!\.\w)")
# (a run's words: two capitals and more, or the one-letter words A and I; the single letters of a spelled-out name are not words)
_ACR_SHOUT_RUN = re.compile(r"(?<![\w'\u2019])(?:[A-Z]{2,}\d*|[AI])(?:[ \t]+(?:[A-Z]{2,}\d*|[AI])(?![\w'\u2019])){2,}(?![\w'\u2019])")


def _acr_general(t: str, tb: dict) -> str:
    quoted = [m.span(1) for m in _ACR_QUOTED.finditer(t)
              if len(m.group(1).split()) <= 5 and all(w[:1].isupper() for w in m.group(1).split())]
    shout = [m.span() for m in _ACR_SHOUT_RUN.finditer(t)]
    keep = set(tb["leave"]) | _CAPS_STAMP_WORDS | _CAPS_JOIN_WORDS | set(tb["after_number"]) | {n for n, v in tb["words"].items() if not v}

    def gen(m: Match[str]) -> str:
        name, suffix, digits = m.group(1), m.group(2) or "", m.group(3) or ""
        if name in keep or any(a <= m.start(1) < b for a, b in quoted) or any(a <= m.start(1) < b for a, b in shout):
            return m.group(0)
        if name in tb["leave_after_number"] and _ACR_NUM_END.search(t[:m.start(1)]):
            return m.group(0)
        base = _acr_letters(name, tb["letter_names"])
        return base + (" " + digits if digits else "") + ("'s" if suffix else "")

    return _ACR_GENERAL.sub(gen, t)


def spoken_acronyms(text: str, env=None) -> str:
    """'the IC memo, NOI is' -> 'the I C memo, N O I is'; 'CAPEX' -> 'capex', 'REIT' -> 'reet'. Whole tokens only, never inside
    a word or a file name, a short quoted name is left alone. CRISSA_SPOKEN_ACRONYMS=0: the text as it is."""
    if not text or spoken_acronyms_mode(env) == "off" or not re.search(r"[A-Za-z]{2}", text):
        return text
    tb = spoken_acronym_table(env)
    names = sorted(set(tb["letters"]) | set(tb["words"]), key=lambda n: (-len(n), n))
    if not names:
        return _acr_general(text, tb) if spoken_acronyms_general_on(env) else text
    quoted = [m.span(1) for m in _ACR_QUOTED.finditer(text)
              if len(m.group(1).split()) <= 5 and all(w[:1].isupper() for w in m.group(1).split())]

    def say(name: str, suffix: str) -> str:
        base = tb["words"][name] if name in tb["words"] else _acr_letters(name, tb["letter_names"])
        if not base:
            return name + suffix
        return base + ("'s" if suffix else "")

    pre = r"(?<![\w'\u2019./@#$%])"
    post = r"(?![\w@])(?!\.\w)"
    alt = "|".join(re.escape(n) for n in names)

    def cap(m: Match[str]) -> str:
        name, suffix = m.group(1), m.group(2) or ""
        if any(a <= m.start(1) < b for a, b in quoted):
            return m.group(0)
        if name in tb["after_number"] and not _ACR_NUM_END.search(text[:m.start(1)]):
            return m.group(0)
        if name in tb["words"] and not tb["words"][name]:
            return m.group(0)
        return say(name, suffix)

    t = re.sub(pre + "(" + alt + r")(s|['\u2019]s|['\u2019])?" + post, cap, text)
    for name, heads in tb["lower_before"].items():
        if heads and (name in tb["letters"] or tb["words"].get(name)):
            hp = "|".join(re.escape(h) for h in sorted(set(heads), key=lambda h: (-len(h), h)))
            t = re.sub(pre + "(" + re.escape(name.lower()) + r")(?=[ \t]+(?:" + hp + r")\b)",
                       lambda m, n=name: say(n, ""), t)
    return _acr_general(t, tb) if spoken_acronyms_general_on(env) else t


def apply_name_phonetics(text: str) -> str:
    """Respell house names the voice mispronounces. Mouth only — never logs/type."""
    t = text or ""
    t = _RE_CRISSA.sub(_CRISSA_SAY, t)
    t = _RE_ZOE.sub(_ZOE_SAY, t)
    t = _RE_ADA.sub(_ADA_SAY, t)
    return t


# HER HOMOGRAPHS (builder S for foreman ff, 2026-11-29; his ear on his Wall: "she needs to pronounce read as 'reed' she
# doesnt know tenses by placement" and "live need Liive L-eye-v ... same reason face drawn 'liv' as i speak"). The voice
# models take plain text and guess; the kit decides first. HOUSE_SPEAK_HOMOGRAPHS=1 (default 0 = today, byte for byte):
# each word in config/speak-homographs.json (a table with context rules by the words around it, the usual first step of a
# text-to-speech front end: Yarowsky 1996; Gorman et al. 2018) is respelled for the VOICE only, never for logs, type or
# her own-words gate. Pocket and Turbo both get their text from for_speech / for_turbo_tts, so both are covered.
_HOMO_CACHE: dict = {}
_HOMO_WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


def homographs_on() -> bool:
    return os.environ.get("HOUSE_SPEAK_HOMOGRAPHS", "0").strip().lower() in ("1", "true", "yes", "on")


def _homograph_table(path: str | None = None) -> dict:
    import json  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415
    p = Path(path or os.environ.get("HOUSE_SPEAK_HOMOGRAPHS_FILE") or
             (Path(__file__).resolve().parent.parent / "config" / "speak-homographs.json"))
    try:
        mt = p.stat().st_mtime
    except OSError:
        return {}
    hit = _HOMO_CACHE.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    try:
        words = {str(k).lower(): v for k, v in (json.loads(p.read_text(encoding="utf-8")).get("words") or {}).items()
                 if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError):
        words = {}
    _HOMO_CACHE[str(p)] = (mt, words)
    return words


def _homo_case(src: str, out: str) -> str:
    if src.isupper() and len(src) > 1:
        return out.upper()
    return out[:1].upper() + out[1:] if src[:1].isupper() else out


_HOMO_BREAK = re.compile(r"[.,;:!?()\u2014\u2013\n]")
_HOMO_ED_NOT = frozenset("""need needed speed feed seed bleed breed weed embed indeed proceed exceed succeed hundred sacred
naked wicked kindred hatred red bed shed sled led fed wed bred fled sped shred""".split())


def _homo_has(words: list, listed) -> bool:
    lst = {str(x).lower() for x in listed or []}
    return any(w in lst for w in words)


def _homo_phrase(words: list, phrases) -> bool:
    """A listed phrase ('last week', 'in the water') opens `words` (lower case)."""
    for ph in phrases or []:
        p = str(ph).lower().split()
        if p and words[:len(p)] == p:
            return True
    return False


def _homo_pastish(w: str, rule: dict) -> bool:
    if w in {str(x).lower() for x in rule.get("past_verbs") or []}:
        return True
    return len(w) >= 5 and w.endswith("ed") and w not in _HOMO_ED_NOT


def _homo_pick(rule: dict, before: str, after: list, prev: list | None = None, ahead: list | None = None) -> str | None:
    """The respelling for one occurrence (None = as written). `before` / `after` are the words that touch it (two ahead);
    `prev` / `ahead` are the words of the same clause around it (nearest first), for the round-two rules."""
    b = (before or "").lower()
    tail = "'" + b.split("'", 1)[1] if "'" in b else ""      # we've -> 've, they'd -> 'd: a listed ending counts
    nxt = [w.lower() for w in after]
    prv = [w.lower() for w in (prev if prev is not None else ([before] if before else []))]
    fwd = [w.lower() for w in (ahead if ahead is not None else after)]
    if "past" in rule:
        past = [x.lower() for x in rule.get("past_after") or []]
        if b in past or (tail and tail in past):
            return rule["past"]
        if b and b in [x.lower() for x in rule.get("past_after_nouns") or []]:
            return rule["past"]                                  # b30 F5: '3 documents read'
        # 12-14 round 2: a bare 'read' is past by a past-time word after it or a past verb in its clause, but only after a
        # subject (I, he, and ...), never after a word that asks for the bare verb (to, will, can, did, please, let ...)
        subj = [x.lower() for x in rule.get("past_subject_before") or []]
        blocked = _homo_has(prv[:2], rule.get("past_blockers")) or (tail and tail in [x.lower() for x in rule.get("past_blockers") or []])
        if b and b in [x.lower() for x in rule.get("past_third_person") or []] and not blocked:
            return rule["past"]
        if b and b in subj and not blocked:
            if _homo_phrase(fwd[:1], ["ago"]) or _homo_has(fwd[:6], rule.get("past_time_after")):
                return rule["past"]
            for i in range(len(fwd[:6])):
                if _homo_phrase(fwd[i:i + 2], rule.get("past_time_phrases")):
                    return rule["past"]
            if any(_homo_pastish(w, rule) for w in prv[1:5] + fwd[:5]):
                return rule["past"]
    _be_live = len(prv) >= 2 and prv[1] in [x.lower() for x in rule.get("be_verbs") or []] and prv[0] in [
        x.lower() for x in rule.get("be_subjects") or []]
    if ("verb" in rule or "noun_before" in rule) and not _be_live:
        # LIVE / LIVES: the noun (their lives) is the long i, the verb after a subject is the short i
        if b in [x.lower() for x in rule.get("noun_before") or []] or (nxt[:1] == ["of"] and b in ("the", "their", "our", "his", "her")):
            return rule.get("noun")
        if b == "of" and len(prv) >= 2 and prv[1] in [x.lower() for x in rule.get("noun_before") or []] + ["loss", "number", "lot", "lots"]:
            return rule.get("noun")                                  # 'millions of lives', 'the loss of lives'
        if b in [x.lower() for x in rule.get("verb_before") or []] and not (
                nxt and nxt[0] in [x.lower() for x in rule.get("long_before") or []]):
            return rule.get("verb")
    if "long" in rule:
        two = " ".join(nxt[:2])
        # 12-23 (his ear: "CNBC's live market updates page"): right after a determiner or a possessive it is the
        # describing word, whatever noun follows ('the live page', "Reuters's live blog"); 'let's' is no possessive
        if b in [x.lower() for x in rule.get("long_after_determiners") or []] or (
                rule.get("long_after_possessive") and tail == "'s" and b != "let's"):
            return rule["long"]
        # round 3 (12-14): 'Is it live', 'are they live' (a be-verb, then a subject); a clause that STARTS 'Live from / at ...';
        # 'live or recorded'; 'live and recorded'
        be = [x.lower() for x in rule.get("be_verbs") or []]
        if len(prv) >= 2 and prv[1] in be and prv[0] in [x.lower() for x in rule.get("be_subjects") or []]:
            return rule["long"]
        if not prv and nxt and nxt[0] in [x.lower() for x in rule.get("long_start_before") or []]:
            return rule["long"]
        if not prv and _homo_phrase(fwd[:3], [" ".join(x.lower().split()) for x in rule.get("long_start_phrase") or []]):
            return rule["long"]
        adv = [x.lower() for x in rule.get("long_after_verbs") or []]
        if prv[:1] and (prv[0] in adv or (len(prv) >= 2 and prv[1] in adv and prv[0] in [x.lower() for x in rule.get("long_after_objects") or []])):
            return rule["long"]                                      # 'plays live', 'stream it live'
        if fwd[:1] == ["or"] and b not in [x.lower() for x in rule.get("verb_before") or []]:
            return rule["long"]
        if any(fwd[:2] == ph.lower().split() for ph in rule.get("long_after_phrase") or []):
            return rule["long"]
        if any(two == ph.lower() for ph in rule.get("long_before_phrase") or []):
            return rule["long"]
        if nxt and nxt[0] in [x.lower() for x in rule.get("long_before") or []]:
            return rule["long"]
        if b in [x.lower() for x in rule.get("long_after") or []]:
            return rule["long"]
    if "substance" in rule:
        # LEAD the metal ('led'): lead paint / pipes / levels, of lead, tested for lead, lead in the water; not the verb,
        # a sales lead, lead time, the lead investor
        if fwd[:1] and fwd[0] in [x.lower() for x in rule.get("not_substance_next") or []]:
            return rule.get("default")
        if fwd[:1] and fwd[0] in [x.lower() for x in rule.get("substance_next") or []]:
            return rule["substance"]
        if _homo_phrase(fwd, rule.get("substance_next_phrase")):
            return rule["substance"]
        if b in [x.lower() for x in rule.get("substance_after") or []]:
            return rule["substance"]
        # round 3: 'The pipes are lead.' = a be-verb, a noun subject (never he / she / I / you / we / they: that is a role), and
        # nothing after it, or only and / or / too ...
        _be = [x.lower() for x in rule.get("be_verbs") or []]
        _who = [x.lower() for x in rule.get("be_not_subjects") or []]
        if any(w in _be for w in prv[:3]) and prv and prv[0] not in _who and not any(
                prv[k] in _who for k in range(min(len(prv), 4)) if k + 1 < len(prv) and prv[k + 1] in _be):
            if not fwd or fwd[0] in [x.lower() for x in rule.get("be_then") or []]:
                return rule["substance"]
        pair = " ".join(reversed(prv[:2]))
        if pair in [x.lower() for x in rule.get("substance_after_phrase") or []]:
            return rule["substance"]
    return rule.get("default")


_NAMED_BEFORE = frozenset("word words term verb noun adjective adverb spelling pronunciation".split())
_NAMED_AFTER = frozenset("means rhymes sounds".split())
_QUOTES = "\"'\u201c\u201d\u2018\u2019`"


def _named_as_word(text: str, toks: list, i: int) -> bool:
    """'the word live', quoted 'live', 'live means / rhymes / sounds': the word is spoken ABOUT, not used."""
    m = toks[i]
    if i > 0 and not text[toks[i - 1].end():m.start()].strip() and toks[i - 1].group(0).lower() in _NAMED_BEFORE:
        return True
    if m.start() > 0 and text[m.start() - 1] in _QUOTES and m.end() < len(text) and text[m.end()] in _QUOTES:
        return True
    return bool(i + 1 < len(toks) and not text[m.end():toks[i + 1].start()].strip()
                and toks[i + 1].group(0).lower() in _NAMED_AFTER)


def apply_homographs(text: str, table: dict | None = None) -> str:
    """Respell the table's words by their context (the voice only). Off: the text as it is.
    ROUND 3: a word named as a word ('the word live') has no context to read: it takes the way the same word was respelled
    in its own sentence or the sentence on either side, when that was ONE way; else it is left to the voice."""
    if not text or (table is None and not homographs_on()):
        return text
    words = table if table is not None else _homograph_table()
    if not words:
        return text
    toks = list(_HOMO_WORD.finditer(text))
    stops = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", text)]

    def _sent(pos: int) -> int:
        return sum(1 for e in stops if e <= pos)

    def _join(a: int, c: int) -> str:
        return text[toks[a].end():toks[c].start()]

    decided: list = []                       # [token index, word, new, named]
    for i, m in enumerate(toks):
        w = m.group(0)
        rule = words.get(w.lower())
        if not rule:
            continue
        if _named_as_word(text, toks, i):
            decided.append([i, w.lower(), None, True])
            continue
        # the word before, only when nothing but spaces sits between (a full stop or comma ends the context)
        before = ""
        if i > 0 and not text[toks[i - 1].end():m.start()].strip():
            before = toks[i - 1].group(0)
        elif i > 0 and re.fullmatch(r"[^A-Za-z\d.!?]*\d[\d,]*(?:\.\d+)?[ \t]*", text[toks[i - 1].end():m.start()] or ""):
            before = "#number"                                  # b30 F5: '3 read' (a digit group is no token)
        after, j, pos = [], i + 1, m.end()
        while j < len(toks) and len(after) < 2 and not text[pos:toks[j].start()].strip():
            after.append(toks[j].group(0))
            pos = toks[j].end()
            j += 1
        # the same clause around it (round two): up to 6 words each way, ended by , . ; : ! ? ( ) or a dash
        prev, k = [], i - 1
        while k >= 0 and len(prev) < 6 and not _HOMO_BREAK.search(_join(k, k + 1)):
            prev.append(toks[k].group(0))
            k -= 1
        ahead, k = [], i + 1
        while k < len(toks) and len(ahead) < 6 and not _HOMO_BREAK.search(_join(k - 1, k)):
            ahead.append(toks[k].group(0))
            k += 1
        if before and (not prev or prev[0] != before):
            prev = [before] + prev
        decided.append([i, w.lower(), _homo_pick(rule, before, after, prev, ahead), False])
    for d in decided:
        if d[3]:
            sn = _sent(toks[d[0]].start())
            ways = {o[2] for o in decided if not o[3] and o[1] == d[1] and o[2] and abs(_sent(toks[o[0]].start()) - sn) <= 1}
            d[2] = next(iter(ways)) if len(ways) == 1 else None
    out, last = [], 0
    for i, _w, new, _n in decided:
        if new:
            m = toks[i]
            out.append(text[last:m.start()])
            out.append(_homo_case(m.group(0), str(new)))
            last = m.end()
    if not out:
        return text
    out.append(text[last:])
    return "".join(out)


def restore_name_spellings(text: str) -> str:
    """Undo mouth phonetics so display/logs show Ada / Crissa / Zoe."""
    t = text or ""
    for pat, name in _RESTORE_NAMES:
        t = pat.sub(name, t)
    return t



# Chatterbox Turbo native paralinguistic tags (house Manual / Turbo README).
# Known tags are allow-through for Turbo TTS. Unknown [word] tags are NOT
# silently dropped: left for TTS and listed so a caller can log them.
TURBO_NATIVE_TAGS = frozenset({"laugh", "chuckle", "cough"})
_RE_BRACKET_TAG = re.compile(r"\[([A-Za-z][\w-]*)\]")
# Placeholder survives strip_unspeakable's symbol purge (word-like only).
_TAG_PH = "zqxwtag{0}wxqz"


def _less_sheet_tags(text: str) -> str:
    """SHEET TAGS ARE FOR HER MOUTH, NEVER A VOICE (2026-11-14, lib/sheet_tags; dark: HOUSE_MOUTH_SHEET_TAGS): [loudly] [excitedly] [smile]
    are taken out before a voice line is built or its tags are counted. Off (the default) = the text as it came, so an unknown [word] still
    reaches Turbo and is logged, as before."""
    try:
        import sheet_tags
        return sheet_tags.strip(text or "") if sheet_tags.on() else (text or "")
    except Exception:  # noqa: BLE001
        return text or ""


def classify_bracket_tags(text: str) -> tuple[list[str], list[str]]:
    """Return (known_names, unknown_names) for every [tag] in text (lowercased)."""
    known: list[str] = []
    unknown: list[str] = []
    text = _less_sheet_tags(text)
    for m in _RE_BRACKET_TAG.finditer(text or ""):
        name = m.group(1).lower()
        if name in TURBO_NATIVE_TAGS:
            known.append(name)
        else:
            unknown.append(name)
    return known, unknown


def strip_bracket_tags(text: str) -> tuple[str, list[str], list[str]]:
    """Remove every [tag] entirely (mouth / aligner / non-Turbo TTS).

    Returns (clean_text, known_names, unknown_names). The word inside the
    brackets is dropped too — otherwise strip_unspeakable's bracket purge
    leaves 'laugh' for the engine to speak aloud.
    """
    known, unknown = classify_bracket_tags(text or "")

    def repl(_m: Match[str]) -> str:
        return " "

    clean = _RE_BRACKET_TAG.sub(repl, text or "")
    clean = re.sub(r"[ \t]+", " ", clean)
    clean = re.sub(r"\s+([.,!?])", r"\1", clean)
    return clean.strip(), known, unknown


def _lift_bracket_tags(text: str) -> tuple[str, list[str]]:
    """Swap [tag] for word-like placeholders so strip_unspeakable keeps them."""
    held: list[str] = []

    def repl(m: Match[str]) -> str:
        held.append(m.group(0))  # full "[laugh]"
        return " " + _TAG_PH.format(len(held) - 1) + " "

    return _RE_BRACKET_TAG.sub(repl, text or ""), held


def _drop_bracket_tags(text: str, held: list[str]) -> str:
    out = text or ""
    for i, tag in enumerate(held):
        out = out.replace(_TAG_PH.format(i), tag)
    return out


def for_mouth(text: str, *, empty_fallback: str = "", max_chars: int | None = None) -> str:
    """Aligner / mouth sheet: no bracket tags (known or unknown)."""
    clean, _known, _unknown = strip_bracket_tags(text or "")
    return for_speech(clean, empty_fallback=empty_fallback, max_chars=max_chars)


def for_turbo_tts(text: str, *, empty_fallback: str = "", max_chars: int | None = None) -> tuple[str, list[str], list[str]]:
    """Turbo TTS line: keep [tag] forms; strip everything else unspeakable.

    Returns (tts_text, known_names, unknown_names). Unknown tags stay in the
    TTS text (not silently dropped) so the engine can try them; callers should
    log unknown_names.
    """
    text = _less_sheet_tags(text)
    known, unknown = classify_bracket_tags(text or "")
    lifted, held = _lift_bracket_tags(text or "")
    t = strip_unspeakable(spoken_roman_numerals(strip_thinking(lifted)), spoken=True)   # (CRISSA_ROMAN_NUMERALS)
    t = spoken_acronyms(t)                                    # (CRISSA_SPOKEN_ACRONYMS) NOI -> N O I, before the capital-words step
    t = spoken_caps_words(t)                                  # (CRISSA_SPOKEN_CAPS_WORDS)
    t = _drop_bracket_tags(t, held)
    t = apply_name_phonetics(t)
    t = apply_homographs(t)                                   # (HOUSE_SPEAK_HOMOGRAPHS) read / live by their context
    if not t.strip() and (text or "").strip():
        t = empty_fallback or "That part is better on a screen than out loud."
    if max_chars is not None:
        t = clip_for_pa(t, max_chars=max_chars)
    return t, known, unknown


def for_display(text: str) -> str:
    """Hygiene for logs, type, wall, memory — real names, no phonetics."""
    t = restore_name_spellings(text or "")
    return strip_unspeakable(t)


def title_for_pa(text: str, max_chars: int = 160) -> str:
    """Board card title for PA — keys stripped, no ID tails."""
    return for_speech(text or "", max_chars=max_chars)


def line_for_pa(title: str, summary: str = "", max_chars: int = 160) -> str:
    """Title plus optional short summary for PA (User 2026-08-25)."""
    title = (title or "").strip()
    summary = (summary or "").strip()
    if summary and summary.lower() not in title.lower():
        raw = f"{title}. {summary}" if title else summary
    else:
        raw = title
    return for_speech(raw, max_chars=max_chars)


def for_speech(
    text: str,
    *,
    empty_fallback: str = "",
    max_chars: int | None = None,
    keep_turbo_tags: bool = False,
) -> str:
    """Mouth pipeline: unspeakable strip + name phonetics + empty guard.

    Do not use this on replies that will be logged or typed. Use for_display
    there; house-speak applies phonetics at the last mile.

    max_chars: when set (PA announcer), clip_for_pa after hygiene so the speech
    engine does not overflow or read mid-cut garbage.

    keep_turbo_tags: when True (Turbo TTS only), preserve [laugh]/[chuckle]/
    [cough] and any other [word] tag for the engine. Default False strips the
    whole tag so other engines never speak the word "laugh". Prefer
    for_turbo_tts / for_mouth at the house-speak seam.
    """
    raw = text or ""
    if keep_turbo_tags:
        t, _k, _u = for_turbo_tts(raw, empty_fallback=empty_fallback, max_chars=max_chars)
        return t
    clean, _k, _u = strip_bracket_tags(raw)
    t = strip_unspeakable(spoken_roman_numerals(strip_thinking(clean)), spoken=True)    # (CRISSA_ROMAN_NUMERALS)
    t = spoken_acronyms(t)                                    # (CRISSA_SPOKEN_ACRONYMS) NOI -> N O I, before the capital-words step
    t = spoken_caps_words(t)                                  # (CRISSA_SPOKEN_CAPS_WORDS)
    t = apply_name_phonetics(t)
    t = apply_homographs(t)                                   # (HOUSE_SPEAK_HOMOGRAPHS) read / live by their context
    if not t and raw.strip():
        return empty_fallback or "That part is better on a screen than out loud."
    if max_chars is not None:
        t = clip_for_pa(t, max_chars=max_chars)
    return t
