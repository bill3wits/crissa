"""Text → viseme *classes* (the strip's instruments). Timing is the caller's.

The house's speech engine does not emit phoneme timestamps. The *shapes* come from the
sentence (text exists before the first PCM byte). The *clock* is the 20 ms
PCM envelope house-speak already posts (pts = sink time).

English ~44 phones collapse to ~13 visual classes (Preston-Blair). The
classes are universal; which filmed tile holds which class is the avatar.
The Conductor indexes the strip by class, then loudness among that class.
Unlabelled hubs, missing classes, and Composer level-holds fall back to
loudness of the whole strip.

Authority: docs/MOUTH-INSTRUMENTS.md. Do not pip-install g2p.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

# Short names on the wire and in the picker. Order is stable: rest=0 matches
# the retired 4-still bank's rest, so a leftover int 0 still means closed.
CLASSES = (
    "rest",
    "MBP",
    "FV",
    "TH",
    "TDN",
    "L",
    "R",
    "KG",
    "S/Z",
    "SH/CH",
    "EE",
    "EH",
    "ER",
    "AH",
    "OH",
    "WOO",
    "Y",
    "H",
    # Appended, never inserted: rest=0 stays closed. Mid-sentence pause is
    # rest-open (the User 2026-09-03: open mid-sentence, period/end closed).
    "rest-open",
)
# HIS DECIDED CLASSES (round 41, the User 2026-10-21 on his phoneme map; config/phoneme-families.json `family_v2`):
# a true open Ah (father, lot, the start of five, the laugh) and Aa (cat, the start of now) are NEW, appended so no wire
# id moves; today's AH tile is his Uh; TDN with S/Z and H with Y merge (one tile each: TDN's and H's). A class with no
# tile yet paints CLASS_FALLBACK's (never blank). ON by default since round 41 (crissa-b3 2026-10-22: the User
# confirmed the sheets, "perfect mouths", and they were made with V2 on; shipping it off would ship mouths he never
# saw). A library with no Ah/Aa tile (Lila's, the phone's baked packs) paints AH there, as before. Kill:
# HOUSE_MOUTH_CLASSES_V2=0 (today's nineteen). Its own switch, apart from the speller's (HOUSE_MOUTH_PHONES).
CLASSES_V2 = os.environ.get("HOUSE_MOUTH_CLASSES_V2", "1").strip().lower() in ("1", "true", "on", "yes")
if CLASSES_V2:
    CLASSES = CLASSES + ("Ah", "Aa")
CLASS_FALLBACK = {"Ah": "AH", "Aa": "AH"}
V2_NEW_CLASSES = ("Ah", "Aa")                  # the two round-41 shapes a pack may lack (phone_sheet.pack_has_v2 asks by these)
CLASSES_SET = frozenset(CLASSES)
CLASS_INDEX = {c: i for i, c in enumerate(CLASSES)}
REST_OPEN_NAME = "rest-open"

# THE FINAL CLASS SET (the User 2026-11-05, config/harvest-plan-crissa.json `final_classes_20261105`): "You can remove Er
# from the list. R will do. You could say the word 'girl' at the end of Far like fargirl and no one could tell"; "reduce
# complexity if no quality dropoff. Certainly then if no detectable tradeoffs, right?"; "KG do inherit"; "L inherits so no
# combine"; "R cannot combine"; "R must hold no matter what follows"; "L does not". Measured the same morning on her takes
# (lips/2 inside the aligned spans): ER corners 0.341 / aperture 0.052, R 0.316 / 0.053 - the four axes cannot tell them
# apart (the house law allows the merge).
#   own-tile hits   MBP FV TH SH/CH TDN R   - a tile of their own; R HOLDS: its own tile for its whole span, never the
#                                              coming vowel's look, never a donor to a merge (lib/mouth_timing HOLD)
#   inheriting      KG H Y L                - NO tile of their own: at paint time they wear the NEXT vowel's S opener
#                                              (<V>@setup) for their span (an inheriting hit before a vowel = the opener
#                                              comes early); before an own-tile hit, that hit's shape; at a pause or the
#                                              line's end the vowel before them closing (its @setup), else rest-open;
#                                              then the old chain, so a library with no opener tiles paints as before
#   vowels S/M/L    EE EH AH OH WOO Ah Aa   - seven (ER is gone); Ah / Aa are vowels to the clock too (mouth_timing)
#   rest, rest-open unchanged. S/Z -> TDN and Y -> H were folded in round 41 (the phone map); this fold adds ER -> R.
# THE WIRE IS STABLE: CLASSES is append-only, ER keeps its id (12) for old sheets, packs and picks files, and is read as
# its heir everywhere a class is read (viseme_of, class_of_phone, the look tags, the picks migration, the grid's order).
# ONE SWITCH for the whole fold, HOUSE_MOUTH_CLASSES_V3: unset / 1 = the ruling; 0 = the tree as it was, byte for byte
# (pinned by tests/test_class_fold_20261105.py on goldens read off 4a6ec8d82). The stamper (mouth_timing), the painter
# (mouth_playlist), the grid (clip-doctor-shell), the picker (harvest_pick) and the installer (pose-install-picks) all
# read the key set from here and nowhere else.
CLASSES_V3 = os.environ.get("HOUSE_MOUTH_CLASSES_V3", "1").strip().lower() not in ("0", "false", "off", "no")
RETIRED = {"ER": "R"} if CLASSES_V3 else {}          # a retired class -> its heir (read time); the id stays on the wire
# THE FOLDS HE AGREED TO, FINISHED (the User 2026-11-15: "we did not get all the ones I agreed to I just left it. Maybe now is the right time to
# simplify all we can"; of S/Z and TDN: "width changes with following in all the same ways too / by nature they bin"; "sEE sEW, tEE tOO, mE,
# mOO - ALL SAME"). His 11-05 class set already said S/Z -> TDN and Y -> H, but only the phone map did it: S/Z and Y stayed classes on the sheet
# and S/Z wore a tile of its own wherever a library had one. Under HOUSE_MOUTH_CLASSES_V4 both are RETIRED like ER: read as their heir everywhere
# a class is read; their ids stay on the wire (CLASSES is append-only). DARK, default 0 = the V3 tree byte for byte. Needs V3.
CLASSES_V4 = CLASSES_V3 and os.environ.get("HOUSE_MOUTH_CLASSES_V4", "0").strip().lower() in ("1", "true", "on", "yes")
if CLASSES_V4:
    RETIRED = dict(RETIRED, **{"S/Z": "TDN", "Y": "H"})
OWN_HITS = ("MBP", "FV", "TH", "SH/CH", "TDN", "R")   # the hits with a tile of their own
INHERIT = ("KG", "H", "Y", "L") if CLASSES_V3 else ()  # the hits that wear the next vowel's opener (no tile of their own)
HOLD = frozenset({"R"}) if CLASSES_V3 else frozenset()  # "R must hold no matter what follows"
if CLASSES_V3:
    CLASS_FALLBACK = dict(CLASS_FALLBACK, R="ER")      # an R with no tile paints the ER tile the library had: never blank


def heir_of(cls):
    """A class as it is read today: a retired class (ER) is its heir (R); everything else itself. None stays None."""
    if cls is None:
        return None
    return RETIRED.get(str(cls), cls)


def active_classes() -> list:
    """CLASSES less the retired ones - the key set the grid, the picker and the installer agree on."""
    return [c for c in CLASSES if c not in RETIRED]


def is_inheriting(cls) -> bool:
    return str(cls) in INHERIT


# AN INHERITING CLASS BEFORE A ROUNDER WEARS THE ROUNDER'S NORMAL (the User 2026-11-12 on "Lou": "what is WOO@setup? Shouldn't that want for L narrow?";
# "Woo setup would be correct after the L narrow but would come after the Woo as per our newer formulation"; crissa-38): since MP 6.0 rule 18 and
# stage 5 the rounders' @setup cell is their ENDING (the small closing pucker), so "the coming vowel's opener" would put the ending BEFORE the vowel.
# Before OH / WOO an inheriting class (KG H Y L) wears the rounder's normal; the vowel then plays normal -> ending. Before the open vowels nothing
# changes (their @setup is still the opener); "the vowel before them closing" keeps <V>@setup (for a rounder that IS its closing shape).
# Kill HOUSE_MOUTH_INHERIT_ROUNDER_NORMAL=0 (the opener for every vowel, as before).
# THE ROUNDERS WITH AN ENDING (the User 2026-11-12 ~11:55, picking from the sheet: "Keep it simple go with Blue f86 and 88"; "Go looks perfect at 255
# and 256"; earlier "F5 and F6 just in order like the others"): OH and WOO are vowels like the others - <V>@setup then <V>, in order - so the list of
# rounders whose @setup cell is an ENDING (MP 6.0 rule 18 / stage 5's last quarter / the grid's "ending" label / the inherit-normal rule above) is EMPTY
# by default. ONE setting restores any of it: HOUSE_MOUTH_ROUND_ENDING_CLASSES=OH,WOO (the 11-12 morning build), =OH (OH only).
ROUND_ENDING_CLASSES = tuple(c.strip() for c in os.environ.get("HOUSE_MOUTH_ROUND_ENDING_CLASSES", "").split(",") if c.strip() in ("OH", "WOO"))
INHERIT_ROUNDER_NORMAL = os.environ.get("HOUSE_MOUTH_INHERIT_ROUNDER_NORMAL", "1").strip().lower() not in ("0", "false", "off", "no")


def inherit_key(cls, following=None, preceding=None):
    """The key an inheriting class (KG H Y L) paints FIRST under the fold, or None (not inheriting, or the fold is off).
    `following` = the classes after its run, in order (rests included; a None is a pause); `preceding` = the classes
    before it, in order. The next vowel's opener (<V>@setup); past another inheriting class; an own-tile hit = that hit;
    a pause / rest / line end with nothing before = the previous vowel closing (its @setup), else rest-open.
    UNKNOWN IS NOT EMPTY (review 2026-11-05): with NO context at all (`following` and `preceding` both None - a Composer
    class hold, a bench's lookup_tile, a turn library's bin, the guard that asks whether a bin holds a class) there is no
    inherit key and the class paints its own chain; rest-open is the answer only for a KNOWN empty neighbourhood (both
    lists given, nothing but pauses either side). Before this an H with no neighbourhood painted the rest-open tile
    every library has, in the line's prep window and for the whole line-initial run after it."""
    if not CLASSES_V3 or str(cls) not in INHERIT:
        return None
    if following is None and preceding is None:
        return None
    for nc in following or ():
        nc = heir_of(nc)
        if nc is None or str(nc).lower().startswith("rest"):
            break
        if nc in INHERIT:
            continue
        if nc in LOOK_OF and nc != "R":              # a vowel: its S opener, early
            if INHERIT_ROUNDER_NORMAL and nc in ROUND_ENDING_CLASSES:
                return str(nc)                       # a rounder's @setup is its ENDING (rule 18 / stage 5): before it, its NORMAL ("Lou": L -> WOO -> ending)
            return f"{nc}{LOOK_SEP}{SETUP}"
        return str(nc)                               # an own-tile hit: its shape
    for pc in reversed(list(preceding or ())):
        pc = heir_of(pc)
        if pc is None or str(pc).lower().startswith("rest"):
            break
        if pc in LOOK_OF and pc != "R":
            return f"{pc}{LOOK_SEP}{SETUP}"          # the vowel before it, closing
        if pc in HOLD:
            return str(pc)                           # an R stood where the vowel was ("girl": the L after it wears R)
    return REST_OPEN_NAME


def tag_inherit(classes: list) -> list:
    """Per note of a class sequence (None = a pause), the key an inheriting class paints first, else None."""
    out = []
    for i, c in enumerate(classes):
        out.append(inherit_key(c, classes[i + 1:], classes[:i]) if c is not None else None)
    return out

# CONSONANT LOOKS (the User 2026-11-02: "Two types of MBP the kind puckered in front of Woo and the spread out relaxed kind
# in front of Ee and Eh ... both will get wider now we dont need to split the difference"; measured by crissa-ac on
# 3,308 spans: before WOO/OH every consonant sits on WOO's own frames, before ER/R on ER's, MBP and FV keep their
# closure; MP 6-two). A consonant takes the look of the vowel coming next: "wide", "narrow", or "relaxed" at a pause.
# ONE NARROW LOOK (the User 2026-11-03, "they both pucker ... agree ... 1 narrow"; ac's measure, her own frames: WOO corners 0.316 /
# aperture 0.016, ER 0.333 / 0.018, a 0.3-quartile-step corner difference and nothing on the aperture; consonant contexts pooled:
# before WOO 0.317 / 0.033, before ER/R 0.330 / 0.019, before wide 0.349 / 0.051 - ER sits with WOO, not with wide): the
# old "woo" and "er" looks are ONE, "narrow". The coming vowel's own tile (WOO or ER) still carries the corner difference.
# A tile for a look is indexed "<CLASS>@<look>"; look_key_chain is the ONE fall-through every reader uses (the playlist
# lookup, the installer, the phone bake): the look's own pick, else the narrow vowel's own tile (woo/er, not MBP/FV),
# else the wide pick (relaxed), else today's tile. A library with no look picks paints exactly as before.
# Uh's side is HOUSE_MOUTH_LOOK_UH (wide, as measured; his grouping 11-02 put it narrow: "woo" until ac confirms).
LOOKS = ("wide", "narrow", "relaxed")
LOOK_VOWEL = {"narrow": "WOO"}               # the narrow vowel a chain ends on when the caller does not name the coming one
LOOK_KEEP = frozenset({"MBP", "FV"})          # a closed family keeps its own (puckered) closure
# THE NARROW BINS (crissa-ac's measure 11-02, bins.json, store-master measurements/two-trees-20261102): before a
# narrow vowel the lips sort the rest into a CLOSED pucker and an OPEN pucker (~3 quartile boxes apart in aperture).
# R IS AN OPEN PUCKER (the User 2026-11-03, "do we have R and ER in the pucker group? I think they belong there"): R's own
# frames read corners 0.329 / aperture 0.048 (two-trees targets), with KG / H / L (0.30-0.31 / 0.046-0.057), so R joins
# PUCK-O. ER stays a vowel with its own tile: a consonant before ER takes the bin, then ER itself; the ER context differs
# from the WOO context by a quarter of a quartile step on both axes (0.330/0.019 vs 0.317/0.033), under the eye's step.
# TH IS ITS OWN NARROW SHAPE (the User 2026-11-04, after stamping Crissa Mobile by eye: "th must be separate from the other
# TDN for narrow ... with the exception of a bad th or two we have improved noticeably"): TH leaves the closed pucker bin
# and takes its own narrow cell (TH@narrow); TDN and S/Z stay PUCK-C.
PUCKER_BIN = {"TDN": "PUCK-C", "S/Z": "PUCK-C",
              "KG": "PUCK-O", "Y": "PUCK-O", "H": "PUCK-O", "L": "PUCK-O", "SH/CH": "PUCK-O", "R": "PUCK-O"}
if CLASSES_V3:
    PUCKER_BIN.pop("R")                           # R holds its own tile (its narrow cell is its own: R@narrow), never the bin's
LOOK_SEP = "@"
NARROW_FAMILY = {"S/Z": "TDN"}                  # a class whose family paints with another class's tiles (v2 "TDN+S/Z") takes that class's narrow cell
NARROW_FAMILY_ON = os.environ.get("HOUSE_MOUTH_NARROW_FAMILY", "1").strip().lower() not in ("0", "false", "off", "no")
_UH_LOOK = os.environ.get("HOUSE_MOUTH_LOOK_UH", "wide").strip().lower()
LOOK_OF = {"WOO": "narrow", "OH": "narrow", "ER": "narrow", "R": "narrow",
           "EE": "wide", "EH": "wide", "Ah": "wide", "Aa": "wide", "AH": "narrow" if _UH_LOOK in ("woo", "narrow") else "wide"}
for _retired in RETIRED:
    LOOK_OF.pop(_retired, None)                   # ER is gone from the vowel table under the fold (R stays: the narrow driver)
OLD_LOOKS = ("woo", "er")                     # the two looks before 2026-11-03: read as "narrow", rewritten on the next write


def migrate_key(key: str) -> str:
    """"PUCK-C@woo" / "MBP@er" -> "...@narrow"; under the fold a retired class's key is its heir's ("ER" -> "R", "ER@down" ->
    "R@down", "ER@setup" / "ER@loud" -> "R": a hit has one tile, so the S and L rows fold into R's M); every other key unchanged."""
    k = str(key)
    if LOOK_SEP in k:
        c, lk = k.rsplit(LOOK_SEP, 1)
        if lk in OLD_LOOKS:
            lk = "narrow"
        if c in RETIRED:
            c = RETIRED[c]
            if lk in (SETUP, SETUP2, LOUD):
                return c
        if lk == SETUP2 and RULING_ROWS and c in wide_vowels():
            lk = LOUD                    # THE RULING (2026-11-06): "setup 3" was where the big shapes went; @setup2 is read as 3 big
        return f"{c}{LOOK_SEP}{lk}"
    return RETIRED.get(k, k)


def lib_switch(name: str, pose_dir=None) -> bool:
    """A library-level switch: the environment first, else a `NAME=1` line in the library's own turn-fill.env (as
    pose-install-picks reads HOUSE_INSTALL_NO_STATION_DONOR). Default OFF."""
    on = ("1", "true", "yes", "on")
    v = os.environ.get(name)
    if v is not None and v.strip() != "":
        return v.strip().lower() in on
    if pose_dir:
        try:
            for ln in (Path(pose_dir) / "turn-fill.env").read_text(encoding="utf-8").splitlines():
                if ln.startswith(name + "="):
                    return ln.split("=", 1)[1].strip().lower() in on
        except OSError:
            pass
    return False


def retired_slots(index: dict) -> dict:
    """THE ONE RULE FOR A RETIRED CLASS'S PLAYLIST SLOT (crissa-da 2026-11-15; crissa-49's GO): {key: heir key} for every index
    slot whose class is retired (ER; S/Z and Y under HOUSE_MOUTH_CLASSES_V4) while its heir holds a slot in the same bin. The painter
    reads the class as its heir, so that slot is never worn; it only made the tile judge fail a fresh library ("cut from a loop") that
    his own library, folded by hand-era installs, never shows. A retired slot whose heir has NO slot stays (it is still the bin's only
    tile for that sound). Callers: pose-install-picks under HOUSE_INSTALL_FOLD_RETIRED (env or the library's turn-fill.env)."""
    out = {}
    keys = set(str(k) for k in (index or {}))
    for k in keys:
        if "/" not in k:
            continue
        b, klass = k.rsplit("/", 1)
        base = klass.split(LOOK_SEP, 1)[0]
        if base not in RETIRED:
            continue
        heir = "%s/%s" % (b, migrate_key(klass))
        if heir != k and heir in keys:
            out[k] = heir
    return out


def fold_report(m: dict) -> list:
    """What migrate_map WOULD fold in a picks file's map, without folding it: [{from, to, rows}] per key that moves (the old @woo /
    @er spellings and, under the fold, every retired class's key). Empty = the file is already in today's spelling. The dry run
    the User's rule asks for before a write (CLAUDE.md: a hand reports before it folds)."""
    out = []
    for k, rows in (m or {}).items():
        nk = migrate_key(k)
        if nk != str(k):
            out.append({"from": str(k), "to": nk, "rows": len(rows or [])})
    return out


def migrate_map(m: dict) -> dict:
    """A picks file's map with its old @woo / @er keys read as @narrow and, under the fold, a retired class's keys read as its
    heir's. Where more than one spelling holds picks, the rows are kept as RANKS of the one column - the key's own spelling first
    (@narrow's; R's own), then the folded ones (@woo's, then @er's; ER's rows after R's own), a record that is the same clip and
    frame once - so nothing is dropped. Returns a NEW dict."""
    out: dict = {}
    spell: dict = {}
    for k, rows in (m or {}).items():
        sk = str(k)
        nk = migrate_key(sk)
        c, lk = (sk.rsplit(LOOK_SEP, 1) + [""])[:2] if LOOK_SEP in sk else (sk, "")
        rank = (0 if nk == sk else 1 if lk == "woo" else 2 if lk == "er" else 1, 0 if c not in RETIRED else 1)
        spell.setdefault(nk, []).append((rank, sk, rows))
    for nk, parts in spell.items():
        if len(parts) == 1 and parts[0][1] == nk:
            out[nk] = parts[0][2]
            continue
        merged, seen = [], set()
        for _rank, _sk, rows in sorted(parts, key=lambda p: p[0]):
            for r in (rows or []):
                key = (r.get("clip"), r.get("f")) if isinstance(r, dict) else None
                if key is not None and key in seen:
                    continue
                seen.add(key)
                merged.append(r)
        out[nk] = merged
    return out


def split_look(key: str) -> tuple:
    """"MBP@woo" -> ("MBP", "woo"); "MBP" -> ("MBP", None); an unknown look -> (key, None)."""
    k = str(key or "")
    if LOOK_SEP in k:
        c, lk = k.rsplit(LOOK_SEP, 1)
        if lk in LOOKS:
            return c, lk
    return k, None


def look_key(cls: str, look: str | None) -> str:
    return f"{cls}{LOOK_SEP}{look}" if look in LOOKS else str(cls)


def look_key_chain(cls: str, look: str | None, vowel: str | None = None) -> tuple:
    """The index keys a class paints from under a look, in order (see the block above): <CLASS>@narrow, the bin's @narrow, the
    COMING vowel's own tile (`vowel`, a narrow vowel; WOO when the caller does not name it), <CLASS>@wide for relaxed, today's."""
    cls = str(heir_of(cls))
    vowel = heir_of(vowel)
    if look in OLD_LOOKS:
        look = "narrow"                           # a caller still saying woo / er is saying narrow
        vowel = vowel or LOOK_VOWEL["narrow"]
    if cls in HOLD:
        # R HOLDS (the User 2026-11-05, "R must hold no matter what follows"): its own tile for its whole span, never the
        # coming vowel's look and never the bin's; its narrow cell (R@narrow, a legal key under the fold) is its own shape
        return (look_key(cls, "narrow"), cls) if look == "narrow" else (cls,)
    if look not in LOOKS or cls in LOOK_OF or cls in (REST_OPEN_NAME, "rest"):
        return (cls,)
    out = [look_key(cls, look)]
    if look in LOOK_VOWEL and cls not in LOOK_KEEP:
        if cls in PUCKER_BIN:
            out.append(look_key(PUCKER_BIN[cls], look))
        if NARROW_FAMILY_ON and cls in NARROW_FAMILY:
            # S/Z IS TDN'S FAMILY (crissa-38 Fable's review 2026-11-12: "S/Z before OH/WOO/R has no S/Z@narrow and no PUCK-C@narrow -> wears
            # the WOO vowel tile, not TDN@narrow"; his v2 merged TDN+S/Z): the family's own narrow cell comes before the vowel's tile.
            out.append(look_key(NARROW_FAMILY[cls], look))
        if vowel and vowel in HOLD:
            # THE FOLD (review 2026-11-05): a hit before an ER was painted off the ER tile; the ER picks live under R now, so
            # the rung is R's tile, then the ER tile a library not yet migrated still carries, then the narrow vowel as before
            out.append(vowel)
            if CLASS_FALLBACK.get(vowel):
                out.append(CLASS_FALLBACK[vowel])
        out.append(vowel if vowel and LOOK_OF.get(vowel) == "narrow" and vowel != "R" else LOOK_VOWEL[look])
    if look == "relaxed":
        out.append(look_key(cls, "wide"))
    out.append(cls)
    return tuple(out)


# THE GRID'S COLUMNS (crissa-46, 2026-11-03): the narrow group is ONE table, derived here from the bins above, so the
# Composer grid never copies a class list. Order: the two puckers, then the closures that keep their own.
# A NARROW REST-OPEN (the User 2026-11-04, "give me a narrow rest open"): the barely parted mouth before a narrow vowel has its own
# cell beside TH, MBP and FV.
NARROW_COLUMNS = tuple(dict.fromkeys(list(PUCKER_BIN.values()) + ["MBP", "FV", "TH"] + (["R"] if CLASSES_V3 else []) + ["rest-open"]))
NARROW_LOOKS = tuple(LOOK_VOWEL)               # ("narrow",)


# THE SETUP RANK (the User 2026-11-03, "twin tables with two ranks for double move wide shapes"; round-two plan 5): a wide vowel's
# column holds two ranks, the APEX (the bare class, today's pick) and a SETUP (lips parting on the way, never more open than its
# apex). The setup rank's key is "<CLASS>@setup". The two-step paint walk is stage 5; the key and the table are here.
SETUP = "setup"


def wide_vowels() -> list:
    """The vowels whose look is wide, in CLASSES order (the ones that take a setup rank)."""
    return [c for c in CLASSES if LOOK_OF.get(c) == "wide"]


def sml_vowels() -> list:
    """The vowels that take the S and L rows, in CLASSES order: every class with a look that is a vowel (R is the consonant that
    drives the narrow look). Eight before the fold (EE EH ER AH OH WOO Ah Aa), SEVEN under it (ER is R, 2026-11-05). Everything
    else has one tile, in M."""
    return [c for c in CLASSES if c in LOOK_OF and c != "R"]


def narrow_vowels() -> dict:
    """{look: [vowel classes]} for the narrow looks - WOO and OH (and ER before the fold); R is a consonant that drives the look."""
    return {lk: [c for c in CLASSES if LOOK_OF.get(c) == lk and c != "R"] for lk in NARROW_LOOKS}


def pucker_bins() -> dict:
    """{bin: [member families]} from PUCKER_BIN, the ONE table (PUCK-C: TDN S/Z; PUCK-O: KG Y H L SH/CH, and R before the fold)."""
    out: dict = {}
    for fam, b in PUCKER_BIN.items():
        out.setdefault(b, []).append(fam)
    return out


# THE STATION ROWS (the User 2026-11-05: "At least one down, one profile, and a narrow hits rank, in addition to the 2 or 3-stage
# setups in three rows of normal 1st row shapes"): a shape's heads-down and turned versions are ROWS of the one matrix, keyed
# <CLASS>@down / <CLASS>@turn (and <CLASS>@up for a library whose home is heads-down); the installer puts them on that station's
# bins only, the normal row fills every bin. Which row paints at runtime is the two dials: the tilt fold (HOUSE_PITCH_FOLD_IN/OUT)
# and the yaw hand-off (HOUSE_TURN_FRONT_MAX) - the thresholds are not fixed here; the rows are named by them on the page.
STATION_LOOKS = {"down": "desk", "turn": "profile", "up": "forward", "downturn": "downturn"}   # downturn = the LOWER-turned row (L-L / L-R, the User 2026-11-06)
SETUP2 = "setup2"                                # the retired third stage ("setup 3", 2026-11-05 am): old files still load, no row draws it
# S / M / L (the User 2026-11-05 pm, with the vowel columns on his screen: "Only in the widest vowels as in picture should there be
# multiple rows. All the rest have but one tile to store. These get three. It goes S, M, L with whichever style getting at least ONE
# SEMI-frame hit ... even if there is merely one frame of room for a wide vowel (never) then we get the opener in and the standard in
# for normal speech. If it is yelling, then will always be room for the three semi-frames. Of course if a whisper then only the first
# Small mouth mover tile will be needed"): the top of the matrix is three rows, S (opener, <V>@setup - the old setup key, so today's
# setup picks move into it unchanged), M (standard, the plain <C> - what paints in normal speech, every existing pick stays) and
# L (loud, <V>@loud, NEW). Only the EIGHT vowels (EE EH ER Uh OH WOO Ah Aa) have an S and an L cell; every other family has its one
# tile in M. ONE TILE PER CELL: a stamp into a cell that already holds this library's record REPLACES it (the shell keeps the old
# record in the file's "replaced" list). The runtime does not paint @loud yet (stage 5): see docs/MOUTH-MATRIX.md.
LOUD = "loud"


def station_of_key(key: str) -> tuple:
    """("MBP", "desk") for MBP@down; (key, None) for anything else."""
    k = str(key or "")
    if LOOK_SEP in k:
        c, lk = k.rsplit(LOOK_SEP, 1)
        if lk in STATION_LOOKS:
            return c, STATION_LOOKS[lk]
    return k, None


def column_key_ok(key: str) -> bool:
    """A grid column key the stamp may write: a class, <class-or-narrow-bin>@<look> for a consonant (never a vowel),
    <vowel>@setup (S) / <vowel>@loud (L) for the eight S/M/L vowels, <wide vowel>@setup2 (retired; old files still load),
    or <class>@down / @turn / @up (the station rows)."""
    k = str(key)
    c0, st = station_of_key(k)
    if st:
        return c0 in CLASSES and c0 not in RETIRED
    if k.endswith(LOOK_SEP + SETUP2):
        return k[: -len(LOOK_SEP + SETUP2)] in wide_vowels()
    if k.endswith(LOOK_SEP + SETUP):
        return k[: -len(LOOK_SEP + SETUP)] in sml_vowels()
    if k.endswith(LOOK_SEP + LOUD):
        return k[: -len(LOOK_SEP + LOUD)] in sml_vowels()
    c, lk = split_look(key)
    if lk is None:
        return str(key) in CLASSES and str(key) not in RETIRED
    # a vowel takes no look; R drives the narrow look and, under the fold, has a narrow cell of its OWN (R@narrow): the one key
    # the matrix refused before the fold, and the last one - after it no matrix key is refused
    if (c in LOOK_OF and not (c in HOLD and lk == "narrow")) or c == "rest":
        return False
    # rest-open has a narrow box (the User 2026-11-04 "give me a narrow rest open"): it is in NARROW_COLUMNS, and nowhere else
    return c in NARROW_COLUMNS or (c in CLASSES and c != REST_OPEN_NAME)


# THE RULING (the User 2026-11-06, indelible; docs/MOUTH-MATRIX.md, MP 11.ap P5): the top section's ranks are 1 = SETUP (<C>@setup),
# 2 = NORMAL (<C>), 3 = BIG (<V>@loud) on the WIDE vowels only; "setup 2 / setup 3" and @setup2 retired; KG, H and Y are ONE merged cell
# (they look alike and inherit), L its own inheriting cell. Rank 1 is drawn for the vowels only (the User 2026-11-07: a hit needs no setup tile - white it out); an inheriting class wears
# the NEXT vowel's setup at paint time, so its setup box is whited out (10.z 6: "the grid should white those cells out, not ask for them"),
# as are rest and rest-open. One tile per cell, a stamp replaces, the size judge as S/M/L. Kill HOUSE_MOUTH_RULING_ROWS=0 (the two layouts
# of 2026-11-05 as they were).
RULING_ROWS = CLASSES_V3 and os.environ.get("HOUSE_MOUTH_RULING_ROWS", "1").strip().lower() not in ("0", "false", "off", "no")   # rides on the fold
MERGED_CELL = ("KG", "H", "Y")


def ruling_setup_classes() -> list:
    """The classes with a rank-1 setup box under the ruling: the S/M/L VOWELS only (the User 2026-11-07: "Not to say MBP need any setups. White all
    those out, they are correctly not chosen" - "everything gets 1 and 2" is TIMING: two semiframes fit in one film frame, so a setup always fits before
    its normal, not a tile per class). Every hit's setup box is whited out, as the inheriting classes' and the rests' are."""
    return [c for c in sml_vowels() if c not in RETIRED]


def ruling_key_ok(key: str) -> bool:
    """A key the ruling's top section may write: <C>@setup for ruling_setup_classes, <V>@loud for the wide vowels, else column_key_ok."""
    k = str(key)
    if k.endswith(LOOK_SEP + SETUP):
        return k[: -len(LOOK_SEP + SETUP)] in ruling_setup_classes()
    if k.endswith(LOOK_SEP + LOUD):
        return k[: -len(LOOK_SEP + LOUD)] in wide_vowels()
    if k.endswith(LOOK_SEP + SETUP2):
        return False                                             # retired by the ruling
    return column_key_ok(k)


def look_grid_layout() -> dict:
    """{wide: [class...], narrow: {look: [bin...]}} the Composer's look columns come from. Wide = every class that
    can take a look + the vowels and rests, as the grid lists them today."""
    out = {"narrow": {lk: list(NARROW_COLUMNS) for lk in NARROW_LOOKS}, "stations": dict(STATION_LOOKS), "setup2": SETUP2,
            "sml": {"s": SETUP, "l": LOUD}, "sml_vowels": sml_vowels(),
            "wide_can": [c for c in CLASSES if c not in LOOK_OF and c not in ("rest", REST_OPEN_NAME)],
            "wide_vowels": wide_vowels(), "narrow_vowels": narrow_vowels(), "bins": pucker_bins(), "closed": sorted(LOOK_KEEP, key=["MBP", "FV"].index),
            "rule": "narrow = before WOO OH ER R; wide = before EE EH Uh Ah Aa"}
    if RULING_ROWS:
        out.update({"ruling": True, "ruling_setup": ruling_setup_classes(), "ruling_big": wide_vowels(), "merged": list(MERGED_CELL)})
    if CLASSES_V3:   # the fold's own keys ride only under the fold: off, the layout is today's byte for byte
        out.update({"v3": True, "retired": dict(RETIRED), "own_hits": list(OWN_HITS), "inherit": list(INHERIT), "hold": sorted(HOLD),
                    "rule": "narrow = before WOO OH R; wide = before EE EH Uh Ah Aa"})
    return out


def look_of_next(next_cls: str | None) -> str:
    """The look a consonant takes from the class coming next (a vowel, or R); "relaxed" when none follows."""
    return LOOK_OF.get(str(heir_of(next_cls) or ""), "relaxed")


def tag_vowels(classes: list, gap_max: int = 12) -> list:
    """Per note, the COMING vowel (or R) the look came from - the class look_key_chain's `vowel` names; None for a vowel, a rest, a
    pause, or a consonant with nothing after it before a pause. A retired class (ER) reads as its heir."""
    classes = [heir_of(c) for c in classes]
    out = []
    n = len(classes)
    for i, c in enumerate(classes):
        got = None
        if not (c is None or c in LOOK_OF and c != "R" or c in ("rest", REST_OPEN_NAME)):
            for j in range(i + 1, min(n, i + 1 + gap_max)):
                nc = classes[j]
                if nc is None or nc in ("rest", REST_OPEN_NAME):
                    break
                if nc in LOOK_OF:
                    got = nc; break
        out.append(got)
    return out


def tag_looks(classes: list, gap_max: int = 12) -> list:
    """Per note of a class sequence (one entry per note, None = a pause), the look each consonant takes: the next
    vowel-or-R within gap_max notes before a pause, else "relaxed"; vowels and rests get None. A retired class reads as its heir."""
    classes = [heir_of(c) for c in classes]
    out = []
    n = len(classes)
    for i, c in enumerate(classes):
        if c is None or c in LOOK_OF and c != "R" or c in ("rest", REST_OPEN_NAME):
            out.append(None); continue
        look = "relaxed"
        for j in range(i + 1, min(n, i + 1 + gap_max)):
            nc = classes[j]
            if nc is None or nc in ("rest", REST_OPEN_NAME):
                break
            if nc in LOOK_OF:
                look = LOOK_OF[nc]; break
        out.append(look)
    return out


def paint_chain(cls, look=None, following=None, preceding=None, vowel=None) -> tuple:
    """THE ONE CHAIN the painter walks for a note (2026-11-05): an inheriting class's key first (inherit_key: the next vowel's
    opener, the next own hit, the previous vowel closing, rest-open), then the look chain (look_key_chain), then the class's
    fallback (CLASS_FALLBACK: Ah/Aa -> AH, R -> ER), rest-open -> rest. Never empty, never blank: the last key is the class
    itself or its fallback, which is what the library painted before."""
    cls = str(heir_of(cls))
    out: list = []
    ik = inherit_key(cls, following, preceding)
    if ik:
        out.append(ik)
    out.extend(look_key_chain(cls, look, vowel))
    if cls == REST_OPEN_NAME:
        out.append("rest")
    fb = CLASS_FALLBACK.get(cls)
    if fb:
        out.append(fb)
    return tuple(dict.fromkeys(out))


# Retired 4-still names, now aliases of the 13-class shorts. Tests and any
# leftover hop that still says "aa" land on the open-jaw class, not a still.
REST, REST_OPEN, AA, EE, OH = "rest", "rest-open", "AH", "EE", "OH"

# Mark tool flags label≠geom when a "closed" class sits above this openness.
# Same cutoff here: MBP/rest pick among tiles that actually look shut.
CLOSED = frozenset({"MBP", "rest"})
CLOSED_OPEN = 0.40

# Human labels in mouth-strip.labels.json (mark UI / score). Short is the
# instrument; the parenthetical is for the eye.
CLASS_LONG = {
    "MBP": "MBP (lips shut)",
    "FV": "FV (lip to teeth)",
    "TH": "TH (tongue to teeth)",
    "TDN": "TDN (tongue tip)",
    "L": "L (tongue up)",
    "R": "R (and ER since 2026-11-05: fargirl)",
    "KG": "KG (back)",
    "S/Z": "S/Z (teeth close)",
    "SH/CH": "SH/CH (pursed)",
    "EE": "EE (wide)",
    "EH": "EH (mid)",
    "ER": "ER (mid round)",
    "AH": "AH (open jaw)",
    "OH": "OH (rounded open)",
    "WOO": "WOO (rounded)",
    "Y": "Y (ya)",
    "H": "H (smaller, constricted)",
    "rest": "rest",
    "rest-open": "rest (open, mid-sentence)",
    "Ah": "Ah (true open: father)",
    "Aa": "Aa (cat, now)",
}
if CLASSES_V2:
    CLASS_LONG["AH"] = "Uh (cut, about)"
if not CLASSES_V3:
    CLASS_LONG["R"] = "R"

# Sentence-final punct. Comma is mid-sentence (open rest), not this.
_SENTENCE_END = re.compile(r'[.!?]+["\'\)]*\s*$')
# Keep trailing punct on the token so ends_sentence can see it.
_WORD_TOKEN = re.compile(
    r"[A-Za-z0-9']+(?:['’][A-Za-z0-9]+)*[^\sA-Za-z0-9']*"
)


def ends_sentence(token: str) -> bool:
    """True after . ! ? — closed rest. False for comma / no punct — open rest."""
    return bool(_SENTENCE_END.search(token or ""))


def word_tokens(text: str) -> list[str]:
    """Words with trailing punct still attached. Aligners usually strip it."""
    return _WORD_TOKEN.findall(text or "")


# PHONEME FAMILIES ARE DATA (the User 2026-10-21: "let's map every phoneme to its phonetic family of sounds"): every
# phoneme of the three alphabets the house touches - CMUdict ARPAbet, espeak-ng -x, misaki/IPA - and the letter rules'
# own phones, each with its family (= the mouth class) today and under his v2 set, in config/phoneme-families.json.
# PHONE_TO_CLASS, DIPHTHONG and ESPEAK_PHONE are read from it, never a second copy here.
FAMILIES_PATH = Path(os.environ.get("HOUSE_PHONEME_FAMILIES") or
                     Path(__file__).resolve().parents[1] / "config" / "phoneme-families.json")
FAMILIES = json.loads(FAMILIES_PATH.read_text(encoding="utf-8"))
_SHEET_ROWS = {**FAMILIES["arpabet"], **FAMILIES["house"]}

# a phone -> its class: a diphthong's row names its onset's family (AY -> AH); DIPHTHONG splits it before this is read
PHONE_TO_CLASS = {ph: row["family"][0] for ph, row in _SHEET_ROWS.items() if row["family"]}

# Two-phone travelling vowels. Flattening them to one class holds her
# mouth still through the glide — the stuck-shape look. the User, 2026-09-01:
# "hi" is H then aye, and aye itself is AEI then EE.
DIPHTHONG = {ph: tuple(row["phones"]) for ph, row in _SHEET_ROWS.items() if len(row["phones"]) == 2}

# Under HOUSE_MOUTH_CLASSES_V2 the same machinery reads his decided column: a family's name becomes the class that
# paints it (Uh = today's AH tile, TDN+S/Z = TDN's, H+Y = H's), and each family has one stand-in phone (the first
# ARPAbet phoneme that is exactly that family), so a glide splits into the phones of ITS picks (five = Ah -> EE, never
# cat's Aa) and every other path (the letter rules, espeak) stays phones -> class.
V2_NAME = {"Uh": "AH", "TDN+S/Z": "TDN", "H+Y": "H"}


def _v2(fam: str) -> str:
    return V2_NAME.get(fam, fam)


V2_PHONE = {}
for _ph, _row in FAMILIES["arpabet"].items():
    if len(_row.get("family_v2") or []) == 1:
        V2_PHONE.setdefault(_row["family_v2"][0], _ph)
# A glide written the old way, as its two phones (his hand calls and the letter rules: five = AE IY), is the glide:
# under v2 it becomes the stand-ins of the glide's own pick (five = Ah EE), never cat's Aa then EE.
_OLD_GLIDE = {tuple(row["phones"]): ph for ph, row in FAMILIES["arpabet"].items() if len(row["phones"]) == 2}


def v2_glides(phones: list[str]) -> list[str]:
    """Under HOUSE_MOUTH_CLASSES_V2: each old-style glide pair in `phones` -> its glide's v2 stand-ins."""
    if not CLASSES_V2:
        return list(phones)
    out, i = [], 0
    while i < len(phones):
        pair = tuple(phones[i:i + 2])
        if len(pair) == 2 and pair in _OLD_GLIDE and _OLD_GLIDE[pair] in DIPHTHONG:
            out.extend(DIPHTHONG[_OLD_GLIDE[pair]])
            i += 2
        else:
            out.append(phones[i])
            i += 1
    return out


SZ_OWN = os.environ.get("HOUSE_MOUTH_SZ_OWN", "1").strip().lower() not in ("0", "false", "off", "no")   # ONE switch: the phone map AND the espeak map below
if CLASSES_V2:
    PHONE_TO_CLASS = {ph: _v2(row["family_v2"][0]) for ph, row in _SHEET_ROWS.items() if row.get("family_v2")}
    # S/Z UNFOLDED ON THE NORMAL ROW (the User 2026-11-12: "still seeing the small mouth at 'chess' in the sses"; "yes to all recommended"): an S / Z phone
    # paints its OWN class again - the picker already fills the S/Z cell (teeth together, lips spread) - where round 41 painted it with TDN's closure tile.
    # The narrow row stays ONE bin (his 10:25 ruling: TDN@narrow serves S/Z through NARROW_FAMILY). Kill HOUSE_MOUTH_SZ_OWN=0 (S/Z -> TDN, as round 41).
    if SZ_OWN:
        # ...and where a row owns no S/Z cell (desk, profile, downturn: config station_cells) an S paints its family's TDN tile in the SAME bin, as it
        # did before the unfold - never a front S/Z tile on a turned face (the family rule his narrow ruling keeps: "internal differences")
        CLASS_FALLBACK["S/Z"] = "TDN"
        PHONE_TO_CLASS.update({ph: "S/Z" for ph, row in _SHEET_ROWS.items() if (row.get("family") or [None])[0] == "S/Z" and row.get("family_v2")})
    DIPHTHONG = {ph: tuple(V2_PHONE[f] for f in row["family_v2"]) for ph, row in _SHEET_ROWS.items()
                 if len(row.get("family_v2") or []) == 2 and all(f in V2_PHONE for f in row["family_v2"])}
# THE FOLD AT THE PHONE MAP (2026-11-05): every phone whose family is a retired class paints the heir - ER, AXR, espeak's 3 / 3: /
# the @-glides' tails all land on R. One place, so the letter rules, espeak and the hand calls agree.
PHONE_TO_CLASS = {ph: RETIRED.get(c, c) for ph, c in PHONE_TO_CLASS.items()}
DIGRAPH = [
    ("TH", "TH"), ("SH", "SH"), ("CH", "CH"), ("PH", "F"), ("CK", "K"),
    ("NG", "NG"), ("OO", "OO"), ("EE", "EE"), ("EA", "EE"), ("OA", "OW"),
    ("IE", "EE"),
    # the User, 2026-09-01: *"need a 'kw' in Quick, 'k' far different"*. QU is not
    # a K — the lips ROUND for the /w/, and a back-K with spread lips is a
    # visibly different mouth. Two phones, so the glide gets its own note.
    ("QU", ("K", "W")),
]
SINGLE = {
    "A": "AE", "E": "EH", "I": "IH", "O": "AA", "U": "AH", "Y": "IY",
    # X is /ks/ — spelling it as a bare K silently ate the /s/ in "fox",
    # which is a whole note of teeth-close missing from the sheet.
    "C": "K", "X": ("K", "S"), "J": "JH", "Q": ("K", "W"),
}

# Whole-word overrides. The letter machine cannot say /ju/ for YOU (OU is
# the /aʊ/ diphthong) or /mi/ for ME (E is EH; silent-e wants len>2).
# FIVE is i_e → AY = AE IY; AE already lands in class AH.
# SHE/HE are the same open-final-e set as ME (≤3 letters).
WORD_G2P = {
    # A HUM IS A CLOSED MOUTH (the User 2026-09-26 on talk-profile-90-b: "tune tosses random ah in there
    # for MM"): espeak reads "hmm" as a spoken syllable, H AH M, and spells "hm" out as letters; her lips
    # are shut for the whole hum (measured: frames 1-17 shut on that take). The table wins over espeak.
    "HMM": ["M"], "HM": ["M"], "MM": ["M"], "MMM": ["M"], "MHM": ["M"], "HMMM": ["M"],
    "YOU": ["Y", "UW"],
    "ME": ["M", "IY"],
    "BE": ["B", "IY"],
    "WE": ["W", "IY"],
    "SHE": ["SH", "IY"],
    "HE": ["HH", "IY"],
    "YE": ["Y", "IY"],
    "FIVE": ["F", "AE", "IY", "V"],
    # /oʊkeɪ/ is two syllables: OW (AO UW) then K EY (EH IY). The letter
    # machine spells O-K-A-Y as AH KG AH EE and the first land is late
    # (the User 2026-09-07: first Okay 1–2 frames late, "a two step").
    "OKAY": ["AO", "UW", "K", "EH", "IY"],
    "OK": ["AO", "UW", "K", "EH", "IY"],
    # Letter A→AE→AH opens the jaw on "var" and "a". Live mouth is
    # V eh R EE eh b l s (the User 2026-09-07). No courtesy vowel before /s/.
    "VARIABLES": ["V", "EH", "R", "IY", "EH", "B", "L", "S"],
    "VARIABLE": ["V", "EH", "R", "IY", "EH", "B", "L"],
    # "all" is oh-l on her face (the User 2026-09-24, after trying ah-l). espeak gives it
    # the same O: as "waters", which he reads w-ah — so this is the word, not the vowel.
    "ALL": ["AO", "L"],
    # "hue" is h-oh-woo on her face (the User 2026-09-24): espeak's Y glide reads as the
    # rounding starting — OH, then WOO.
    "HUE": ["HH", "AO", "UW"],
    # "jam": NO override. jam's middle vowel is read from the take's own phone sheet (the plan's sheet_vowel rule), never typed here. His two lines, as said:
    # 2026-11-14 (typed): "in the English UK accent 'jam' is sh ah mbp. Here and in her west coast accent, jam is Sh Eh MBP."
    # 2026-11-15 (at the picker strip, relayed by crissa-49): "Jam does start with CH ... just should have the Aa in between."
    # Aa's first source stays "cat" / "bat" (the plan's source_words).
}


# ESPEAK-NG, THE PHONEMES AND NOT THE SPELLING (2026-09-23). The letter rules
# below read spelling: "beige" came out MBP EH EE KG (the -ige is ZH), "hue"
# H AH, "symphony" took an MBP and an FV for its "ph". The pangram harvest
# only covers every class if its phonemes are read, so WHICH comes from
# espeak-ng when HOUSE_MOUTH_G2P=espeak. It is piper's own copy
# (its folder is this machine's config/house-machine.json `espeak_dir`), not a pip install; the file
# is not executable there, so it runs through the dynamic loader. WORD_G2P (the User's hand calls: Okay,
# variables) still wins, and any failure falls back to the letter rules.
#
# DEFAULT OFF: house-speak is exec'd from disk for every line, so an ON default
# would go live on the wall at commit (CLAUDE.md, 09-22).
G2P_ENGINE = os.environ.get("HOUSE_MOUTH_G2P", "rules").strip().lower()
# THE MOUTH SPELLED BY PHONEMES (round 40, the User 2026-10-21: "espeak id say ... At those timings could handle one
# line a frame. Practically free"). HOUSE_MOUTH_PHONES=1 spells each line with ONE espeak-ng call (so the weak forms
# survive: "a" is a#, never the letter's name), keeps apostrophes ("I'll" is not "ill"), pairs espeak's words back to
# the line's by their sounds (espeak joins "in the" into one word and says "9:30" as two), and maps every phone through
# config/phoneme-families.json; house-speak then paints them with the phone sheet (mouth_clock.hops_phoned). Measured
# on 30 lines: WHICH 0.70 -> 0.91, closures missed 11/49 -> 3, ~4 ms a line. espeak-ng is GPL-3.0: it is called as a
# separate program, never bundled. ON by default since round 41 (the User 2026-10-22 on .101's walk, S4: "Lips are
# really good now. Shapes too." ... "ship it on. No doubt"). house-speak is exec'd from disk for every line, so the
# house wall takes it at the ff with no restart. Kill: HOUSE_MOUTH_PHONES=0 (the letter rules); a missing espeak-ng
# still falls back to the letter rules line by line.
PHONES_DEFAULT = "1"
PHONES_ON = os.environ.get("HOUSE_MOUTH_PHONES", PHONES_DEFAULT).strip().lower() in ("1", "true", "on", "yes")
if PHONES_ON:
    G2P_ENGINE = "espeak-line"


def _espeak_dir() -> str:
    """The house's private espeak-ng copy: HOUSE_ESPEAK_DIR, else this machine's config/house-machine.json
    `espeak_dir` (piper's copy). '' = none (a pack: lib/crissa_espeak finds the installed one on PATH)."""
    got = (os.environ.get("HOUSE_ESPEAK_DIR") or "").strip()
    if not got:
        try:
            import crissa_home
            got = crissa_home.house_value("espeak_dir")
        except ImportError:
            got = ""
    return str(Path(got).expanduser()) if got else ""


ESPEAK_DIR = Path(_espeak_dir()) if _espeak_dir() else None
ESPEAK_LOADER = "/lib64/ld-linux-x86-64.so.2"

# espeak-ng `-x` mnemonics (en-us) → the phones PHONE_TO_CLASS already knows.
# Diphthongs take two phones, like DIPHTHONG above; r-coloured vowels keep
# their R, because the lips make it.
ESPEAK_PHONE = {tok: list(row["phones"]) for tok, row in FAMILIES["espeak"].items()}
if CLASSES_V2:                       # each token through his column, as the stand-in phones of its families
    ESPEAK_PHONE = {tok: [V2_PHONE[f] for f in row["family_v2"] if f in V2_PHONE]
                    for tok, row in FAMILIES["espeak"].items()}
    if SZ_OWN:                       # S/Z UNFOLDED (above): espeak's s / z spell their own phone again, never TDN's stand-in "D"
        ESPEAK_PHONE.update({tok: list(row["phones"]) for tok, row in FAMILIES["espeak"].items()
                             if row.get("phones") and all((_SHEET_ROWS.get(ph) or {}).get("family", [None])[0] == "S/Z" for ph in row["phones"])})
_ESPEAK_CACHE: dict[str, list[str] | None] = {}
_ESPEAK_DEAD = False


def espeak_token(tok: str) -> list[str] | None:
    """One `-x` token → phones. Stress marks go, and so do espeak's variant
    suffixes (`@2`, `I#`, `t#`, `O2`, `r-`), except where the digit is the
    phoneme itself (`0`, the lot vowel)."""
    t = tok.replace("'", "").replace(",", "")
    if not t:
        return []
    if CLASSES_V2 and t == "a#":                       # the weak a ("a cat"): a reduced vowel, his Uh
        return [V2_PHONE["Uh"]]
    if t in ESPEAK_PHONE:
        return list(ESPEAK_PHONE[t])
    base = t.rstrip("#-") if t != "0" else t
    if len(base) > 1 and base[-1].isdigit() and base[:-1]:
        base = base[:-1]
    if base in ESPEAK_PHONE:
        return list(ESPEAK_PHONE[base])
    return None


def espeak_parse(line: str) -> list[str] | None:
    """`b_'eI_Z` → ["B", "EH", "IY", "SH"]. None if any token is unknown."""
    out: list[str] = []
    for tok in (line or "").strip().split("_"):
        ph = espeak_token(tok)
        if ph is None:
            return None
        out.extend(ph)
    return out or None


def _espeak_cmd() -> tuple[list[str], dict] | None:
    """How to run espeak-ng here, from lib/crissa_espeak.found() (the one lookup: the house's copy, else the one the
    launcher installed on PATH). None = no espeak-ng (the letter rules)."""
    try:
        import crissa_espeak
    except ImportError:
        return None
    env = dict(os.environ)
    if ESPEAK_DIR is not None:
        env["HOUSE_ESPEAK_DIR"] = str(ESPEAK_DIR)
    found = crissa_espeak.found(env)
    if not found:
        return None
    args = ["-q", "-x", "--sep=_", "-v", "en-us"]
    if ESPEAK_DIR is not None and Path(found).parent == ESPEAK_DIR:    # piper's copy: its own libs and data
        cmd = [found] if os.access(found, os.X_OK) else [ESPEAK_LOADER, found]
        return cmd + args, dict(os.environ, LD_LIBRARY_PATH=str(ESPEAK_DIR),
                                ESPEAK_DATA_PATH=str(ESPEAK_DIR / "espeak-ng-data"))
    return [found] + args, dict(os.environ)


def espeak_words(words) -> dict[str, list[str] | None]:
    """Phones for many words in ONE espeak call (one word per line in, one
    line per word out). Cached for the process; None = use the letter rules."""
    global _ESPEAK_DEAD
    want = [w for w in dict.fromkeys(words) if w and w not in _ESPEAK_CACHE]
    run = _espeak_cmd() if want and not _ESPEAK_DEAD else None
    if want and not run:
        _ESPEAK_DEAD = True
    if want and run:
        import subprocess
        cmd, env = run
        try:
            r = subprocess.run(cmd, input="\n".join(want) + "\n", capture_output=True,
                               text=True, timeout=5, env=env)
            lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
            if r.returncode != 0 or len(lines) != len(want):
                raise RuntimeError("espeak-ng: rc %s, %d lines for %d words" % (
                    r.returncode, len(lines), len(want)))
            for w, ln in zip(want, lines):
                _ESPEAK_CACHE[w] = espeak_parse(ln)
        except (OSError, subprocess.SubprocessError, RuntimeError):
            _ESPEAK_DEAD = True      # once per process; the rules take over
    return {w: _ESPEAK_CACHE.get(w) for w in words}


def g2p(word: str) -> list[str]:
    """English word → phones: the User's WORD_G2P first, then espeak-ng when
    HOUSE_MOUTH_G2P=espeak, else the letter rules below.
    """
    if G2P_ENGINE == "espeak":
        w = re.sub(r"[^A-Z']", "", (word or "").upper()).replace("'", "")
        if w and w not in WORD_G2P:
            ph = espeak_words([w.lower()]).get(w.lower())
            if ph:
                return ph
    if G2P_ENGINE == "espeak-line":                # the apostrophe stays: "I'll" is aI_l, never "ill"
        w = _speller_word(word)
        if w and w.replace("'", "").upper() not in WORD_G2P:
            ph = espeak_words([w]).get(w)
            if ph:
                return ph
    return g2p_rules(word)


def _speller_word(word: str) -> str:
    """A word as espeak should hear it: letters, digits and the apostrophe ("we're", "9:30" keeps its digits)."""
    return re.sub(r"[^a-z0-9':]", "", (word or "").lower().replace("\u2019", "'")).strip("':")


def _phone_cost(a: list[str], b: list[str]) -> float:
    """Edit distance between two phone lists, over the longer one's length (0 = the same sounds)."""
    n, m = len(a), len(b)
    if not n or not m:
        return float(bool(n or m))
    row = list(range(m + 1))
    for i in range(1, n + 1):
        prev, row[0] = row[0], i
        for j in range(1, m + 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
    return row[m] / max(n, m)


def _split_by(phones: list[str], sizes: list[int]) -> list[list[str]]:
    """One espeak word that covers several of ours ("in the" = I_n_D_@2): its phones cut in proportion to each
    word's own spelling."""
    total = max(1, sum(sizes))
    out, at = [], 0
    for k, size in enumerate(sizes):
        end = len(phones) if k == len(sizes) - 1 else min(len(phones), at + max(1, round(size * len(phones) / total)))
        out.append(phones[at:end])
        at = end
    return out


_LINE_CACHE: dict[str, list[list[str]] | None] = {}

# A LONG LINE IS PAIRED IN SECONDS, NOT MINUTES (2026-10-23, the demo lap): the pairing below lets one of our words take
# any run of espeak's words, so its cost grew as words^3 x phones^2 - a 918-character case brief held house-speak on its
# main thread for 163 s after her voice ended (py-spy: espeak_line -> _phone_cost), the player never got its end, and the
# lap's timeout killed the line into ~100 s of dead air. A run cannot be capped: measured on 402 lines, a date takes 7-8
# of espeak's words and an address 10. So the search is PRUNED, exactly: a first pass with runs of at most two
# (_pair_bound) gives a cost the answer cannot exceed, and the full pass skips any step whose cost so far plus its run
# penalty already exceeds it (every cost is >= 0, so such a step is on no path that could win). Same pairing, word for
# word (pinned). Kill: HOUSE_MOUTH_PHONES_PRUNE=0 (the full search).
LINE_PRUNE = os.environ.get("HOUSE_MOUTH_PHONES_PRUNE", "1").strip().lower() not in ("0", "false", "no", "off")


def _pair_dp(alone: list[list[str]], toks: list[list[str]], bound: float, wide: int = 0):
    """(best, back) of the pairing: our word i takes espeak's j..j+k, or espeak's word j covers ours i..i+g; a run of
    k (or g) costs k-1 more. A step is skipped when its cost so far, plus what is left (each run of k shifts the two
    word counts by k-1 and costs at least that, so |words left on one side - the other| more), exceeds `bound`. A run's
    edit distance grows a column per phone instead of being redone per run. `wide` > 0 limits runs (the bound pass)."""
    n, m = len(alone), len(toks)
    inf = float("inf")
    best = [[inf] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple | None]] = [[None] * (m + 1) for _ in range(n + 1)]
    best[0][0] = 0.0
    bound = bound + 1e-9                                  # float sums: the bound's own path must survive
    for i in range(n + 1):
        for j in range(m + 1):
            b0 = best[i][j]
            if b0 == inf or b0 + abs((m - j) - (n - i)) > bound:
                continue
            if i < n:
                a = alone[i]
                col = list(range(len(a) + 1))            # edit distance of a against espeak's j..j+k, a column a phone
                got = 0
                kmax = m - j if not wide else min(m - j, wide)
                for k in range(1, kmax + 1):               # our word i takes espeak's j..j+k
                    if b0 + (k - 1) + abs((m - j - k) - (n - i - 1)) > bound:
                        if (m - j - k) - (n - i - 1) <= 0:  # past the diagonal: every longer run is worse still
                            break
                        col, got = _grow(col, a, toks[j + k - 1]), got + len(toks[j + k - 1])
                        continue
                    col, got = _grow(col, a, toks[j + k - 1]), got + len(toks[j + k - 1])
                    cost = (col[-1] / max(len(a), got)) if (a and got) else float(bool(a or got))
                    c = b0 + cost + (k - 1)
                    if c < best[i + 1][j + k]:
                        best[i + 1][j + k], back[i + 1][j + k] = c, (i, j, 1, k)
            gmax = n - i if not wide else min(n - i, wide)
            for g in range(2, gmax + 1):                   # espeak's word j covers our words i..i+g
                if j >= m or b0 + (g - 1) + abs((m - j - 1) - (n - i - g)) > bound:
                    if j >= m or (m - j - 1) - (n - i - g) >= 0:
                        break
                    continue
                want = [p for w in alone[i:i + g] for p in w]
                c = b0 + _phone_cost(want, toks[j]) + (g - 1)
                if c < best[i + g][j + 1]:
                    best[i + g][j + 1], back[i + g][j + 1] = c, (i, j, g, 1)
    return best, back


def _grow(col: list[int], a: list[str], phones: list[str]) -> list[int]:
    """The edit-distance column of `a` against a sequence, extended by `phones` (one column a phone)."""
    for ph in phones:
        nxt = [col[0] + 1]
        for r in range(1, len(col)):
            nxt.append(min(col[r] + 1, nxt[r - 1] + 1, col[r - 1] + (a[r - 1] != ph)))
        col = nxt
    return col


def _pair_bound(alone: list[list[str]], toks: list[list[str]]) -> float:
    """A cost the best pairing cannot exceed: the best with runs of at most two (inf when that cannot pair the line)."""
    best, _ = _pair_dp(alone, toks, float("inf"), wide=2)
    return best[len(alone)][len(toks)]


def espeak_line(words: list[str]) -> list[list[str]] | None:
    """Phones per word for a whole line from ONE espeak-ng call, in context, paired back to `words` by sound: a
    dynamic program over (our words, espeak's words) where one of ours may take several of espeak's ("9:30" = nine
    thirty) or one of espeak's may cover several of ours ("for the"), costed against each word's own spelling. None when
    espeak-ng is missing or a word is unknown to it (the caller spells word by word)."""
    key = " ".join(words)
    if key in _LINE_CACHE:
        return _LINE_CACHE[key]
    run = _espeak_cmd() if not _ESPEAK_DEAD else None
    if not run or not words:
        return None
    import subprocess
    cmd, env = run
    try:
        r = subprocess.run(cmd, input=key + "\n", capture_output=True, text=True, timeout=5, env=env)
        toks = [espeak_parse(t) for t in r.stdout.split()]
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or not toks or any(t is None for t in toks):
        _LINE_CACHE[key] = None
        return None
    cite = espeak_words(words)
    alone = [cite.get(w) or [] for w in words]
    n, m = len(words), len(toks)
    best, back = _pair_dp(alone, toks, _pair_bound(alone, toks) if LINE_PRUNE else float("inf"))
    if best[n][m] == float("inf"):
        _LINE_CACHE[key] = None
        return None
    out: list[list[str]] = [[] for _ in range(n)]
    i, j = n, m
    while (i, j) != (0, 0):
        pi, pj, g, k = back[i][j]
        if g == 1:
            out[pi] = [p for t in toks[pj:pj + k] for p in t]
        else:
            for x, part in enumerate(_split_by(toks[pj], [len(w) for w in alone[pi:pi + g]])):
                out[pi + x] = part
        i, j = pi, pj
    _LINE_CACHE[key] = out
    return out


def g2p_rules(word: str) -> list[str]:
    """Rule-based English letters → phones. Crude but honest; no g2p_en /
    phonemizer / nltk on this box, and we do not pip-install them.

    Diphthongs emit TWO phones (aye = AE then IY). Final I/Y as the word's
    only vowel is /aɪ/ ("hi", "I", "my") — not a short IH that would skip
    the open onset.
    """
    w = re.sub(r"[^A-Z]", "", (word or "").upper())
    if w in WORD_G2P:
        return list(WORD_G2P[w])
    if w == "I":
        return ["AE", "IY"]
    vowels = "AEIOU"
    if w.endswith("I") and sum(c in vowels for c in w) == 1:
        stem = g2p(w[:-1]) if w[:-1] else []
        return (stem if stem != ["-"] else []) + ["AE", "IY"]
    if w.endswith("Y") and sum(c in vowels for c in w[:-1]) == 0 and len(w) > 1:
        stem = g2p(w[:-1]) if w[:-1] else []
        return (stem if stem != ["-"] else []) + ["AE", "IY"]
    out: list[str] = []
    i = 0
    while i < len(w):
        hit = False
        for a, pair in DIPHTHONG.items():
            if w.startswith(a, i):
                out.extend(pair)
                i += len(a)
                hit = True
                break
        if hit:
            continue
        for a, b in DIGRAPH:
            if w.startswith(a, i):
                out.extend(b) if isinstance(b, tuple) else out.append(b)
                i += len(a)
                hit = True
                break
        if hit:
            continue
        ch = w[i]
        if ch == "E" and i == len(w) - 1 and len(w) > 2:
            pass  # silent final e
        elif ch == "Y" and i == 0 and i + 1 < len(w) and w[i + 1] in vowels:
            out.append("Y")
        else:
            sub = SINGLE.get(ch, ch)
            out.extend(sub) if isinstance(sub, tuple) else out.append(sub)
        i += 1
    return ["HH" if p == "H" else p for p in (out or ["-"])]


def class_of_phone(phone: str) -> str:
    p = (phone or "-").upper()
    return PHONE_TO_CLASS.get(p, "rest")


def viseme_label(phone: str) -> str:
    """Long name for the mark UI / labels.json. Same string the labeler wrote."""
    return CLASS_LONG.get(class_of_phone(phone), class_of_phone(phone))


def viseme_short(label: str | None) -> str:
    """'AH (open jaw)' → 'AH'; 'S/Z (teeth close)' → 'S/Z'; 'rest' → 'rest'."""
    s = str(label or "rest").strip()
    if not s:
        return "rest"
    if s.startswith("S/Z"):
        return "S/Z"
    if s.startswith("SH/CH"):
        return "SH/CH"
    return s.split()[0]


def viseme_of(v) -> str | None:
    """Canonical short class from a hop: string, labels.json long name, or int.

    Ints 0..len(CLASSES)-1 are CLASSES indices (rest=0). The retired 4-still
    bank also used 0..3 as rest/aa/ee/oh — 0 still means rest; 1..3 would
    collide with MBP/FV/TH, so only leftover hops from *before* the 13-class
    speak path can land wrong, and those hops retire in 0.5 s.
    """
    if v is None or v is False:
        return None
    if isinstance(v, str):
        if not v.strip() or v.strip() == "-":
            return None
        s = viseme_short(v)
        return RETIRED.get(s, s) if s in CLASSES_SET else None     # a retired class is read as its heir (ER -> R, 2026-11-05)
    try:
        i = int(v)
    except (TypeError, ValueError):
        return None
    if 0 <= i < len(CLASSES):
        return RETIRED.get(CLASSES[i], CLASSES[i])                 # an old sheet's id 12 (ER) paints R
    return None


def class_index(v) -> int:
    """Wire id for `/v1/mouth`. The wall ingest is chattr +i and only stores int."""
    name = viseme_of(v)
    return CLASS_INDEX.get(name or "rest", 0)


def expected_hops(text: str, hop_ms: float = 20.0) -> int:
    """ASSUMED ~12.5 letters/s (Yeah, the User? is ~0.9 s / 10 letters)."""
    letters = len(re.sub(r"\s+", "", text or ""))
    sec = max(0.4, letters * 0.08)
    return max(8, int(sec * 1000.0 / max(1.0, hop_ms)))


def text_to_visemes(text: str) -> list[str]:
    """Shape sequence for this sentence.

    Closed mouth at rest and after .!?. The one open-rest is REST_OPEN,
    and only between words (mid-sentence gap). Empty / no vowels is
    closed REST — never a courtesy AH. The line always finishes closed.
    """
    tokens = word_tokens((text or "").lower())
    _prefetch(tokens)
    out: list[str] = []
    for i, tok in enumerate(tokens):
        w = re.sub(r"[^a-z']+", "", tok)
        vs = _word_visemes(w)
        if not vs:
            continue
        out.extend(vs)
        if i < len(tokens) - 1:
            out.append(REST if ends_sentence(tok) else REST_OPEN)
    if not out:
        return [REST]
    if out[-1] == REST_OPEN:
        out[-1] = REST
    elif out[-1] != REST:
        out.append(REST)
    return _collapse(out)


def word_viseme_lists(text: str) -> list[list[str]]:
    """text_to_visemes grouped per word. No rest / rest-open glue.

    This is the `word_visemes` argument mouth_timing.schedule() wants.
    """
    out: list[list[str]] = []
    tokens = word_tokens((text or "").lower())
    if G2P_ENGINE == "espeak-line":
        line = _line_visemes(tokens)
        if line is not None:
            return line
    _prefetch(tokens)
    for tok in tokens:
        w = re.sub(r"[^a-z']+", "", tok)
        vs = _word_visemes(w)
        if vs:
            out.append(vs)
    return out


def viseme_for_hop(visemes: list, hop_i: int, n_expect: int):
    vs = visemes or [REST]
    n = len(vs)
    if n_expect <= 1:
        return vs[0]
    idx = min(n - 1, int(max(0, hop_i) * n / n_expect))
    return vs[idx]


# Voice pad / atempo quiet sits ~0.00–0.02; first voice ~0.12 (measured
# 2026-09-07 on the recut line). Below this the letter clock must not walk.
VOICE_RMS = 0.08


def stamp_voiced(
    visemes: list,
    rms: list[float],
    floor: float = VOICE_RMS,
) -> list:
    """Closed rest on quiet before the first voice and after the last.

    Voice PCM carries ~1 s of pad. Spreading the viseme sheet across those
    hops ate 'Okay' on silence and pushed 'variables' off the end of the
    take. Mid-line quiet (comma) is REST_OPEN. Voiced hops get `visemes`
    spread evenly across the voiced count, not the pad.
    """
    vs = visemes or [REST]
    n = len(rms)
    if n <= 0:
        return []
    voiced = [i for i, x in enumerate(rms) if float(x) >= floor]
    if not voiced:
        return [REST] * n
    lo, hi = voiced[0], voiced[-1]
    nv = len(voiced)
    nvs = len(vs)
    out: list = []
    k = 0
    for i, x in enumerate(rms):
        if i < lo or i > hi:
            out.append(REST)
        elif float(x) < floor:
            out.append(REST_OPEN)
        else:
            out.append(vs[min(nvs - 1, int(k * nvs / nv))])
            k += 1
    return out


def stamp_hops(
    visemes: list,
    n_hops: int,
    rms: list[float] | None = None,
) -> list:
    """One viseme per envelope hop. Energy-weighted when rms is given."""
    if n_hops <= 0:
        return []
    vs = visemes or [REST]
    n = len(vs)
    if rms and len(rms) >= n_hops:
        acc = 0.0
        totals: list[float] = []
        for x in rms[:n_hops]:
            acc += max(0.0, float(x))
            totals.append(acc)
        total = totals[-1] if totals else 0.0
        if total > 1e-9:
            return [vs[min(n - 1, int((a / total) * n))] for a in totals]
    return [viseme_for_hop(vs, i, n_hops) for i in range(n_hops)]


def load_class_index(src) -> dict[str, list[int]]:
    """tile indices per short class, sorted (strip is closed → open)."""
    if isinstance(src, (str, Path)):
        p = Path(src)
        if not p.is_file():
            return {}
        src = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(src, list):
        return {}
    out: dict[str, list[int]] = {}
    for row in src:
        if not isinstance(row, dict):
            continue
        try:
            ti = int(row.get("tile"))
        except (TypeError, ValueError):
            continue
        klass = viseme_of(row.get("viseme") or "rest")
        if not klass:
            continue
        out.setdefault(klass, []).append(ti)
    for k, v in list(out.items()):
        out[k] = sorted(set(v))
    return out


def pick_tile(
    n: int,
    level: float,
    viseme: str | int | None = None,
    by_class: dict[str, list[int]] | None = None,
    opens: list[float] | None = None,
) -> int:
    """Strip index. Class first; loudness among that class; else loudness.

    Missing class in this bank (Crissa's first strip had no ER) is loudness of
    the whole strip, not a neighbour class — do not invent a /r/ from /ah/.
    """
    n = int(n)
    if n <= 1:
        return 0
    lvl = max(0.0, min(1.0, float(level)))
    i_loud = int(round(lvl * (n - 1)))
    klass = viseme_of(viseme) if viseme is not None else None
    if not klass or not by_class:
        return i_loud
    cand = [int(i) for i in by_class.get(klass, []) if 0 <= int(i) < n]
    if not cand and klass in CLASS_FALLBACK:          # a new class with no tile yet: its fallback's, never blank
        klass = CLASS_FALLBACK[klass]
        cand = [int(i) for i in by_class.get(klass, []) if 0 <= int(i) < n]
    if not cand:
        return i_loud
    if klass in CLOSED and opens:
        closed = [
            i for i in cand
            if i < len(opens) and float(opens[i]) <= CLOSED_OPEN
        ]
        if closed:
            cand = closed
        elif klass == "MBP":
            # Live back bank: all 7 MBP labels sit at open 0.74–1.15
            # (word-alignment guessed /m/ on open frames). Do not paint those
            # as /m/ — rest's actually-shut tiles stand in until the shoot
            # fills a real closure.
            rest = [
                int(i) for i in by_class.get("rest", []) if 0 <= int(i) < n
            ]
            rest_closed = [
                i for i in rest
                if i < len(opens) and float(opens[i]) <= CLOSED_OPEN
            ]
            if rest_closed:
                cand = rest_closed
    cand = sorted(set(cand))
    j = int(round(lvl * (len(cand) - 1)))
    return cand[j]


def _prefetch(tokens) -> None:
    """One espeak call for the whole line instead of one per word."""
    if G2P_ENGINE == "espeak":
        espeak_words([re.sub(r"[^a-z]", "", t.lower()) for t in tokens])
    elif G2P_ENGINE == "espeak-line":
        espeak_words([w for w in (_speller_word(t) for t in tokens) if w])


def _line_visemes(tokens: list[str]) -> list[list[str]] | None:
    """word_viseme_lists under HOUSE_MOUTH_PHONES: the line's words in context (espeak_line), the User's WORD_G2P hand
    calls and a lone letter's name still first. Same words kept as the word-by-word path keeps, so the aligner's spans
    pair the same way. None = espeak-ng could not spell the line (word by word then)."""
    keep = [(tok, _speller_word(tok)) for tok in tokens]
    keep = [(tok, w) for tok, w in keep if w and _word_visemes(re.sub(r"[^a-z']+", "", tok))]
    ph = espeak_line([w for _, w in keep])
    if ph is None:
        return None
    out = []
    for (tok, w), phones in zip(keep, ph):
        u = re.sub(r"[^a-z]", "", w)
        if u.upper() in WORD_G2P or (len(u) == 1 and u in LETTER_NAMES and letter_names_on()):
            vs = _word_visemes(re.sub(r"[^a-z']+", "", tok))
        else:
            vs = _collapse([class_of_phone(p) for p in phones]) or _word_visemes(re.sub(r"[^a-z']+", "", tok))
        out.append(vs)
    return out


def phones_status() -> str:
    """For the log: what HOUSE_MOUTH_PHONES is spelling with right now."""
    if not PHONES_ON:
        return "phones: off"
    run = _espeak_cmd()
    return "phones: espeak-ng (%s)" % run[0][0] if run else "phones: no espeak-ng, letter rules"


# A LONE LETTER IS SAID BY ITS NAME (round 13, .101 2026-10-12: on the lip-sync test line the User "missed the last"
# words). A pack has no espeak-ng (the house's is piper's private copy), so its words go through the letter rules, which
# read "p", "b" and "m" as their bare consonants: the test line's "every p, b and m." held her lips shut for 0.79 s
# through "pee, bee" and "em" had no open at all. A one-letter word other than "a" and "I" is spoken as its name, so
# it takes the name's phones (the module's own diphthong spellings: EY = EH IY, AY = AE IY, OW = AO UW). WORD_G2P
# still wins. On in a pack, off on the house (its espeak reads letter names already, and its sheets do not change);
# HOUSE_MOUTH_LETTER_NAMES=1|0 forces it.
LETTER_NAMES = {
    "b": ["B", "IY"], "c": ["S", "IY"], "d": ["D", "IY"], "e": ["IY"], "f": ["EH", "F"], "g": ["JH", "IY"],
    "h": ["EH", "IY", "CH"], "j": ["JH", "EH", "IY"], "k": ["K", "EH", "IY"], "l": ["EH", "L"], "m": ["EH", "M"],
    "n": ["EH", "N"], "o": ["AO", "UW"], "p": ["P", "IY"], "q": ["K", "Y", "UW"], "r": ["AA", "R"], "s": ["EH", "S"],
    "t": ["T", "IY"], "u": ["Y", "UW"], "v": ["V", "IY"], "w": ["D", "AH", "B", "AH", "L", "Y", "UW"],
    "x": ["EH", "K", "S"], "y": ["W", "AE", "IY"], "z": ["Z", "IY"],
}
_LETTER_NAMES: dict = {}


def letter_names_on() -> bool:
    raw = os.environ.get("HOUSE_MOUTH_LETTER_NAMES", "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    if "on" not in _LETTER_NAMES:
        try:
            import crissa_home
            _LETTER_NAMES["on"] = not crissa_home.is_house()
        except Exception:  # noqa: BLE001 - no state home to ask: the rules as they were
            _LETTER_NAMES["on"] = False
    return bool(_LETTER_NAMES["on"])


def _word_visemes(w: str) -> list[str]:
    u = re.sub(r"[^a-z]", "", (w or "").lower())
    if len(u) == 1 and u in LETTER_NAMES and u.upper() not in WORD_G2P and letter_names_on():
        return _collapse([class_of_phone(p) for p in v2_glides(LETTER_NAMES[u])])
    seq = [class_of_phone(p) for p in v2_glides(g2p(w))]
    return _collapse(seq)


def _collapse(seq: list[str]) -> list[str]:
    out: list[str] = []
    for v in seq:
        if not out or out[-1] != v:
            out.append(v)
    return out
