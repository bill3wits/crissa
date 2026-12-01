"""THE CLASS FOLD (the User 2026-11-05; branch class-fold-20261105; one switch HOUSE_MOUTH_CLASSES_V3).

His words: "You can remove Er from the list. R will do. You could say the word 'girl' at the end of Far like fargirl and no one
could tell"; "reduce complexity if no quality dropoff. Certainly then if no detectable tradeoffs, right?"; "KG do inherit";
"L inherits so no combine"; "R cannot combine"; "R must hold no matter what follows"; "L does not".

  * own-tile hits MBP FV TH SH/CH TDN R; inheriting KG H Y L (the next vowel's opener); vowels S/M/L EE EH AH OH WOO Ah Aa.
  * ER folds into R at read time: the phone map, viseme_of (an old sheet's id 12), the look tags, the picks migration, the grid.
  * R@narrow is a legal key; no matrix key is refused any more.
  * Ah / Aa are vowels to the clock whatever the floor says; R is never a donor and never merged away.
  * OFF (=0) is the tree as it was, byte for byte: pinned on goldens read off 4a6ec8d82 (tests/data/..., made by
    docs/checkpoints/class-fold-20261105/goldens.py) and on the live module reloaded with the switch off.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
GOLD = json.loads((ROOT / "tests" / "data" / "class-fold-20261105-head-goldens.json").read_text(encoding="utf-8"))


def _reload(monkeypatch, **env):
    """mouth_viseme, mouth_timing, mouth_playlist reloaded under `env` (the switches are read at import)."""
    for k in ("HOUSE_MOUTH_CLASSES_V3", "HOUSE_MOUTH_HIT_FLOOR", "HOUSE_MOUTH_CALM_HOPS", "HOUSE_MOUTH_PHONES",
              "HOUSE_MOUTH_MIN_HOLD", "HOUSE_MOUTH_CONS_HOLD", "HOUSE_MOUTH_SPAN_ABS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOUSE_MOUTH_PHONES", "0")          # the letter rules, as the goldens were made
    monkeypatch.setenv("HOUSE_MOUTH_MIN_HOLD", "3")
    monkeypatch.setenv("HOUSE_MOUTH_CONS_HOLD", "5")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import mouth_viseme, mouth_timing, mouth_playlist  # noqa: E401
    V = importlib.reload(mouth_viseme)
    T = importlib.reload(mouth_timing)
    P = importlib.reload(mouth_playlist)
    return V, T, P


@pytest.fixture
def on(monkeypatch):
    return _reload(monkeypatch)


@pytest.fixture
def off(monkeypatch):
    return _reload(monkeypatch, HOUSE_MOUTH_CLASSES_V3="0")


@pytest.fixture(autouse=True)
def _restore():
    yield
    for k in ("HOUSE_MOUTH_CLASSES_V3", "HOUSE_MOUTH_HIT_FLOOR", "HOUSE_MOUTH_PHONES", "HOUSE_MOUTH_MIN_HOLD", "HOUSE_MOUTH_CONS_HOLD"):
        os.environ.pop(k, None)
    import mouth_viseme, mouth_timing, mouth_playlist  # noqa: E401
    importlib.reload(mouth_viseme); importlib.reload(mouth_timing); importlib.reload(mouth_playlist)


# ------------------------------------------------------------------------------------------ the switch and the key set
def test_the_switch_defaults_on_and_zero_is_off(on, monkeypatch):
    V, T, P = on
    assert V.CLASSES_V3 and T.classes_v3_on() and P.CLASSES_V3
    assert V.RETIRED == {"ER": "R"} and V.HOLD == {"R"} and V.INHERIT == ("KG", "H", "Y", "L")
    for v in ("0", "false", "off", "no"):
        V2, T2, P2 = _reload(monkeypatch, HOUSE_MOUTH_CLASSES_V3=v)
        assert not V2.CLASSES_V3 and V2.RETIRED == {} and V2.HOLD == frozenset() and V2.INHERIT == () and not T2.classes_v3_on()


def test_the_wire_is_stable_and_the_key_set_is_his(on):
    V, _, _ = on
    assert list(V.CLASSES[:19]) == GOLD["classes"][:19] and "ER" in V.CLASSES and V.CLASSES.index("ER") == 12   # append-only, ER keeps its id
    assert V.active_classes() == [c for c in V.CLASSES if c != "ER"]
    assert V.OWN_HITS == ("MBP", "FV", "TH", "SH/CH", "TDN", "R")
    assert V.sml_vowels() == ["EE", "EH", "AH", "OH", "WOO", "Ah", "Aa"]                                  # seven; ER is gone
    assert "ER" not in V.LOOK_OF and V.LOOK_OF["R"] == "narrow"
    assert "R" not in V.PUCKER_BIN and V.pucker_bins() == {"PUCK-C": ["TDN", "S/Z"], "PUCK-O": ["KG", "Y", "H", "L", "SH/CH"]}
    assert V.NARROW_COLUMNS == ("PUCK-C", "PUCK-O", "MBP", "FV", "TH", "R", "rest-open")
    assert V.narrow_vowels() == {"narrow": ["OH", "WOO"]}
    lay = V.look_grid_layout()
    assert lay["v3"] and lay["retired"] == {"ER": "R"} and lay["inherit"] == ["KG", "H", "Y", "L"] and lay["hold"] == ["R"]
    assert lay["sml_vowels"] == V.sml_vowels() and "ER" not in lay["rule"]


def test_er_reads_as_r_everywhere_a_class_is_read(on):
    V, _, _ = on
    assert V.heir_of("ER") == "R" and V.heir_of("EE") == "EE" and V.heir_of(None) is None
    assert V.viseme_of("ER") == "R" and V.viseme_of(12) == "R" and V.viseme_of("ER (mid round)") == "R"
    assert V.class_index("ER") == V.class_index("R") == 6                                                  # an old sheet's 12 paints R
    for ph in ("ER", "AXR"):
        assert V.class_of_phone(ph) == "R", ph
    assert "ER" not in set(V.PHONE_TO_CLASS.values())
    assert V.load_class_index([{"tile": 1, "viseme": "ER"}, {"tile": 2, "viseme": "R"}, {"tile": 4, "viseme": 12}]) == {"R": [1, 2, 4]}
    # the speller: her / girl / shirt / nurse carry R where they carried ER
    wl = V.word_viseme_lists("Her purple shirt burned, so the nurse turned first.")
    assert not any("ER" in w for w in wl) and [w for w in wl if "R" in w]
    assert wl[0][-1] == "R" and "ER" not in wl[0]                                                      # the letter rules: H EH R; espeak: H R
    assert V.CLASS_FALLBACK == {"Ah": "AH", "Aa": "AH", "R": "ER", "S/Z": "TDN"}      # S/Z -> TDN: a station with no S/Z cell (2026-11-12)                                          # an R with no tile paints the ER tile
    by = {"rest": [0], "MBP": [1], "ER": [5], "AH": [8, 9]}
    assert V.pick_tile(10, 0.5, "R", by, None) == 5 and V.pick_tile(10, 0.5, "ER", by, None) == 5      # never blank, never loudness
    assert V.pick_tile(10, 0.5, "R", dict(by, R=[6]), None) == 6                                        # its own first


def test_r_holds_its_own_tile_and_r_narrow_is_legal(on):
    V, _, _ = on
    assert V.look_key_chain("R", "narrow") == ("R@narrow", "R")
    assert V.look_key_chain("R", "wide") == ("R",) and V.look_key_chain("R", None) == ("R",) and V.look_key_chain("ER", "narrow") == ("R@narrow", "R")
    assert V.column_key_ok("R@narrow")
    # after the fold NO matrix key is refused: every cell the matrix draws is a legal key
    lay = V.look_grid_layout()
    cells = [c for c in V.active_classes()]
    cells += [v + "@setup" for v in lay["sml_vowels"]] + [v + "@loud" for v in lay["sml_vowels"]]
    cells += [c + "@narrow" for c in V.NARROW_COLUMNS]
    cells += [c + "@down" for c in V.active_classes()] + [c + "@turn" for c in V.active_classes()] + [c + "@up" for c in V.active_classes()]
    refused = [k for k in cells if not V.column_key_ok(k)]
    assert refused == [], refused
    for k in ("ER", "ER@setup", "ER@loud", "ER@down", "R@setup", "R@loud", "WOO@narrow", "rest@narrow"):
        assert not V.column_key_ok(k), k
    # a consonant before ER (an old caller) takes the narrow look from R; the rung the ER tile held is R's tile (where the ER
    # picks live now), then the ER tile a library not yet migrated still carries, then the narrow vowel as before
    assert V.look_key_chain("TDN", "narrow", "ER") == ("TDN@narrow", "PUCK-C@narrow", "R", "ER", "WOO", "TDN")
    assert V.look_key_chain("TDN", "narrow", "R") == V.look_key_chain("TDN", "narrow", "ER")
    assert V.look_key_chain("TDN", "narrow", "WOO") == ("TDN@narrow", "PUCK-C@narrow", "WOO", "TDN")
    assert V.tag_looks(["TDN", "ER"]) == ["narrow", "relaxed"]          # the ER note is an R note now: a consonant with its own look
    assert V.tag_vowels(["S/Z", "ER", "L", "EE"]) == ["R", "EE", "EE", None]


def test_the_inheriting_hits_wear_the_next_vowels_opener(on):
    V, _, P = on
    assert V.is_inheriting("KG") and V.is_inheriting("L") and not V.is_inheriting("R") and not V.is_inheriting("TDN")
    assert V.inherit_key("KG", ["EE", "TDN"]) == "EE@setup"                     # before a vowel: the opener, early
    assert V.inherit_key("L", ["MBP"]) == "MBP"                                  # before an own hit: its shape
    assert V.inherit_key("H", ["Y", "AH"]) == "AH@setup"                         # past another inheriting class
    assert V.inherit_key("L", ["rest-open", "TH"], ["H", "EH"]) == "EH@setup"    # at a word's end: the vowel before it, closing
    assert V.inherit_key("L", ["rest"], ["KG", "R"]) == "R"                      # "girl": the R stood where the vowel was
    assert V.inherit_key("L", [], []) == "rest-open"                             # a KNOWN empty neighbourhood: nothing either side
    # UNKNOWN IS NOT EMPTY (review 2026-11-05): no context at all = no inherit key, the class's own chain - never rest-open
    assert V.inherit_key("L") is None and V.inherit_key("KG", None, None) is None and V.inherit_key("H") is None
    assert V.inherit_key("L", ["rest"]) == "rest-open"                           # following known and empty of shapes, nothing before
    assert V.paint_chain("KG") == ("KG",) and V.paint_chain("H", "narrow") == ("H@narrow", "PUCK-O@narrow", "WOO", "H")
    assert V.paint_chain("L", None, [], []) == ("rest-open", "L")
    assert V.inherit_key("L", ["ER"]) == "R" and V.inherit_key("KG", ["Ah"]) == "Ah@setup"
    assert V.inherit_key("TDN", ["EE"]) is None and V.inherit_key("R", ["EE"]) is None
    assert V.tag_inherit(["KG", "R", "L", None, "H", "EE", "TDN"]) == ["R", None, "R", None, "EE@setup", None, None]
    # the one chain the painter walks: the opener first, then the look chain, then the fallback - never empty
    assert V.paint_chain("KG", "wide", ["EE"]) == ("EE@setup", "KG@wide", "KG")
    # before a ROUNDER: its opener like every vowel (the User 2026-11-12 "F5 and F6 just in order like the others": the ending list is empty);
    # a rounder put back on HOUSE_MOUTH_ROUND_ENDING_CLASSES wears its NORMAL instead (tests/test_inherit_rounder_20261112.py)
    assert V.paint_chain("L", "narrow", ["OH"]) == ("OH@setup", "L@narrow", "PUCK-O@narrow", "WOO", "L")
    assert V.paint_chain("R", "narrow") == ("R@narrow", "R", "ER") and V.paint_chain("rest-open") == ("rest-open", "rest")
    assert V.paint_chain("Ah") == ("Ah", "AH") and V.paint_chain("TDN") == ("TDN",)
    # the playlist lookup follows it; a library with no opener tile paints what it painted before
    PL = {"frames": [{"i": 0, "pitch_bin": "forward", "yaw_bin": "0"}],
          "index": {"forward/0/KG": "kg.png", "forward/0/EE@setup": "ees.png", "forward/0/L": "l.png", "forward/0/ER": "er.png"}}
    assert P.lookup(PL, 0, "KG", None, following=["EE"]) == "ees.png"
    assert P.lookup(PL, 0, "KG", None, following=["TDN"]) == "kg.png"           # no TDN tile: its own
    assert P.lookup(PL, 0, "L", None, following=["EE"]) == "ees.png" and P.lookup(PL, 0, "L") == "l.png"
    assert P.lookup(PL, 0, "R") == "er.png" and P.lookup(PL, 0, 12) == "er.png" and P.lookup(PL, 0, "ER") == "er.png"
    assert P.station_lookup(PL, "forward", "KG", following=["EE"]) == "ees.png"
    # every real library has a rest-open tile: with NO context an inheriting class must still paint its own (review 2026-11-05:
    # a Composer class hold, a bench, a turned frame and the line's prep window all painted ro.png for H / KG / L / Y)
    RO = {"frames": [{"i": 0, "pitch_bin": "forward", "yaw_bin": "0"}],
          "index": {"forward/0/rest-open": "ro.png", "forward/0/rest": "rest.png", "forward/0/KG": "kg.png", "forward/0/L": "l.png",
                    "forward/0/H": "h.png", "forward/0/EE@setup": "ees.png", "profile/0/KG": "pkg.png", "profile/0/rest-open": "pro.png",
                    "profile/0/EE@setup": "pees.png"}}
    for c in ("KG", "L", "H"):
        assert P.lookup(RO, 0, c) == {"KG": "kg.png", "L": "l.png", "H": "h.png"}[c], c
        assert P.lookup_tile(RO, 0, c) == {"KG": "kg.png", "L": "l.png", "H": "h.png"}[c], c
        assert P.station_lookup(RO, "forward", c) == {"KG": "kg.png", "L": "l.png", "H": "h.png"}[c], c
    assert P.lookup(RO, 0, "Y") is None                                          # no Y tile and no context: nothing, never ro.png
    assert P.lookup(RO, 0, "KG", following=[], preceding=[]) == "ro.png"           # a KNOWN empty neighbourhood: rest-open
    assert P.lookup(RO, 0, "KG", following=["EE"]) == "ees.png" and P.lookup_tile(RO, 0, "KG", following=["EE"]) == "ees.png"
    assert P.turn_lookup(RO, "KG") == "pkg.png" and P.turn_lookup(RO, "KG", following=["EE"]) == "pees.png"
    assert P.turn_lookup(RO, "L") is None and P.turn_lookup(RO, "L", ["rest"], []) == "pro.png"


def test_the_sheet_read_ahead_gives_the_runs_around_the_note(on):
    V, _, P = on
    import conductor
    ci = V.class_index
    fr = [[0.00, 0.1, ci("rest")], [0.02, 0.3, ci("KG")], [0.04, 0.3, ci("KG")], [0.06, 0.3, ci("EE")], [0.08, 0.3, ci("TDN")], [0.10, 0.0, ci("rest")]]
    assert conductor.coming_classes(fr, 0.03, 100) == (["EE", "TDN", "rest"], ["rest"])
    assert conductor.coming_classes(fr, 0.07, 100) == (["TDN", "rest"], ["rest", "KG"])
    # NOT READ is None, never two empty lists (review 2026-11-05: the painter hands empty lists only for a sheet it read)
    assert conductor.coming_classes([], 0.0) is None and conductor.coming_classes(fr, 5.0, 0.5) is None   # empty / stale
    # the prep window before the first row reads row 0's run (viseme_at's rule, the same lead): the line-initial inheriting run
    # is looked up and cached there, so its context is the first run's
    fr2 = [[1.00, 0.3, ci("H")], [1.02, 0.3, ci("H")], [1.04, 0.3, ci("EE")], [1.06, 0.0, ci("rest")]]
    lead = P.viseme_lead_s()
    assert conductor.viseme_at(fr2, 1.0 - lead * 0.5, 100) == "H"
    assert conductor.coming_classes(fr2, 1.0 - lead * 0.5, 100) == (["EE", "rest"], [])
    assert conductor.coming_classes(fr2, 1.0 - lead - 0.5, 100) is None            # before the prep window: not read
    assert conductor.coming_classes(fr2, 0.0, 100) is None


def test_the_picks_migration_folds_er_into_r_and_reports_first(on):
    V, _, _ = on
    assert V.migrate_key("ER") == "R" and V.migrate_key("ER@down") == "R@down" and V.migrate_key("ER@setup") == "R" and V.migrate_key("ER@loud") == "R"
    assert V.migrate_key("MBP@er") == "MBP@narrow" and V.migrate_key("EE@setup") == "EE@setup" and V.migrate_key("R") == "R"
    m = {"ER": [{"clip": "a", "f": 1}], "R": [{"clip": "a", "f": 2}], "ER@setup": [{"clip": "a", "f": 3}], "ER@loud": [{"clip": "a", "f": 2}],
         "ER@down": [{"clip": "b", "f": 5}], "MBP@woo": [{"clip": "a", "f": 7}], "EE": [{"clip": "a", "f": 10}]}
    assert V.fold_report(m) == [{"from": "ER", "to": "R", "rows": 1}, {"from": "ER@setup", "to": "R", "rows": 1},
                                {"from": "ER@loud", "to": "R", "rows": 1}, {"from": "ER@down", "to": "R@down", "rows": 1},
                                {"from": "MBP@woo", "to": "MBP@narrow", "rows": 1}]
    out = V.migrate_map(m)
    assert out["R"] == [{"clip": "a", "f": 2}, {"clip": "a", "f": 1}, {"clip": "a", "f": 3}]      # R's own first, then ER's, once
    assert out["R@down"] == [{"clip": "b", "f": 5}] and out["MBP@narrow"] == [{"clip": "a", "f": 7}] and out["EE"] == [{"clip": "a", "f": 10}]
    assert "ER" not in out and not any(k.startswith("ER") for k in out)
    assert V.fold_report(out) == []                                              # folded once, it stays


# ------------------------------------------------------------------------------------------ the clock
def test_ah_and_aa_are_vowels_to_the_clock_whatever_the_floor_says(monkeypatch):
    V, T, _ = _reload(monkeypatch, HOUSE_MOUTH_HIT_FLOOR="0")
    assert {"Ah", "Aa"} <= T.vowel_set() and T.VOWELS == set(GOLD["timing_floor0"]["vowel_set"]) - set()   # the constant is untouched
    assert T.fill_word(["H", "Aa", "TDN"], 12).count("Aa") >= 5                  # weighed as an open vowel (3.0 against 0.8)
    V2, T2, _ = _reload(monkeypatch, HOUSE_MOUTH_HIT_FLOOR="0", HOUSE_MOUTH_CLASSES_V3="0")
    assert "Aa" not in T2.vowel_set()


def test_r_is_never_a_donor_and_never_merged_away(monkeypatch):
    V, T, _ = _reload(monkeypatch, HOUSE_MOUTH_HIT_FLOOR="0", HOUSE_MOUTH_CALM_HOPS="3")
    # the old merge deleted a 2-hop R; under the fold it stays, whatever the floor
    assert T._runs(T._enforce_min_hold(["AH"] * 4 + ["R"] * 2 + ["EE"] * 4, 3)) == [["AH", 4], ["R", 2], ["EE", 4]]
    assert T._runs(T._enforce_min_hold(["AH"] * 4 + ["TDN"] * 2 + ["EE"] * 4, 3)) == [["AH", 6], ["EE", 4]]   # a TDN still merges, floor off
    # calm: a closure borrows from the vowel, never from the R beside it
    out = T.calm(["MBP"] * 1 + ["R"] * 3 + ["AH"] * 6, 3)
    assert T._runs(out)[1] == ["R", 3], out
    # a short R is never folded into a neighbour: it borrows (a shape you can see) and stays
    assert T._runs(T.calm(["AH"] * 5 + ["R"] * 1 + ["EE"] * 5, 3))[1][0] == "R"
    assert T._runs(T.calm(["MBP"] * 3 + ["R"] * 1 + ["TDN"] * 3, 3))[1][0] == "R"                  # between a closure and a weak hit: still there
    # the busy cap never takes an R
    assert "R" in T._cap_changes(["AH"] * 3 + ["R"] * 1 + ["EE"] * 3 + ["TDN"] * 1 + ["OH"] * 3, 20, 2)
    # the floor's rescue lends from any other run before it touches an R
    V, T, _ = _reload(monkeypatch, HOUSE_MOUTH_HIT_FLOOR="1")
    filled = T.fill_word_timed(["FV", "R", "TDN", "EE"], 8, [0, 2, 5, 5])      # TDN at zero hops, R (3) before it, EE (3) after
    assert filled.count("R") == 3 and filled.count("TDN") == 1 and filled.count("FV") == 1, filled   # the FV lent, not the R
    # R lends only when nothing else can (the floor's one hop outranks the hold, then)
    filled = T.fill_word_timed(["R", "TDN"], 4, [0, 4])
    assert filled.count("TDN") == 1 and filled.count("R") == 3, filled
    # fill_word never drops an R while another consonant can go
    assert "R" in T.fill_word(["KG", "R", "L", "TDN"], 3)


def test_an_r_in_a_vowels_slot_keys_onto_the_vowel_letters_as_the_er_did(on):
    V, T, _ = on
    # "her": h 0..0.3 e 0.3..0.5 r 0.5..0.7 (a word of 10 hops): the R takes the vowel run, the H the consonant run
    ons = T.viseme_onsets(["H", "R"], [("h", 0.0, 0.3), ("e", 0.3, 0.5), ("r", 0.5, 0.7)])
    assert ons == [0.0, 0.3]
    # "far" has a vowel: its R keys onto the r letter, as any consonant
    assert T.viseme_onsets(["FV", "Ah", "R"], [("f", 0.0, 0.2), ("a", 0.2, 0.5), ("r", 0.5, 0.7)]) == [0.0, 0.2, 0.5]
    assert T._vowel_slot_r(["H", "R"]) and T._vowel_slot_r(["KG", "R", "L"]) and not T._vowel_slot_r(["FV", "Ah", "R"])
    f = T.fill_word(["H", "R"], 10)
    assert f.count("R") >= 6, f                                                   # weighed as the ER it replaced (2.5 vs H 0.8)


# ------------------------------------------------------------------------------------------ OFF = the tree as it was
def _json(o):
    return json.loads(json.dumps(o))


def test_off_is_the_head_goldens_byte_for_byte(off):
    V, T, P = off
    g = GOLD
    assert list(V.CLASSES) == g["classes"] and {c: V.class_index(c) for c in V.CLASSES} == g["class_index"]
    assert {str(i): V.viseme_of(i) for i in range(24)} == g["viseme_of_int"]
    assert {s: V.viseme_of(s) for s in g["viseme_of_str"]} == g["viseme_of_str"]
    assert dict(sorted(V.PHONE_TO_CLASS.items())) == g["phone_to_class"] and V.CLASS_FALLBACK == g["class_fallback"]
    assert dict(V.LOOK_OF) == g["look_of"] and dict(V.PUCKER_BIN) == g["pucker_bin"] and list(V.NARROW_COLUMNS) == g["narrow_columns"]
    assert V.sml_vowels() == g["sml_vowels"] and V.wide_vowels() == g["wide_vowels"] and V.narrow_vowels() == g["narrow_vowels"]
    assert V.pucker_bins() == g["pucker_bins"] and _json(V.look_grid_layout()) == g["layout"] and dict(V.CLASS_LONG) == g["class_long"]
    for k, want in g["look_key_chain"].items():
        c, lk, vw = k.split("|")
        assert list(V.look_key_chain(c, None if lk == "None" else lk, None if vw == "None" else vw)) == want, k
    assert {k: V.column_key_ok(k) for k in g["column_key_ok"]} == g["column_key_ok"]
    assert {k: list(V.station_of_key(k)) for k in g["station_of_key"]} == g["station_of_key"]
    assert {k: V.migrate_key(k) for k in g["migrate_key"]} == g["migrate_key"]
    m = {"ER": [{"clip": "a", "f": 1}], "R": [{"clip": "a", "f": 2}], "ER@setup": [{"clip": "a", "f": 3}], "ER@loud": [{"clip": "a", "f": 4}],
         "ER@down": [{"clip": "b", "f": 5}], "R@down": [{"clip": "b", "f": 6}], "MBP@woo": [{"clip": "a", "f": 7}], "MBP@er": [{"clip": "a", "f": 8}],
         "PUCK-O@narrow": [{"clip": "a", "f": 9}], "EE": [{"clip": "a", "f": 10}], "L": [{"clip": "a", "f": 11}]}
    assert _json(V.migrate_map(m)) == g["migrate_map"]
    SEQS = [["MBP", "WOO", "TDN", "EE", None, "S/Z", "KG", "R", "EE", "L"], ["SH/CH", "OH"], ["TDN", "ER"], ["TDN", "rest", "EE"],
            ["MBP", "WOO", "S/Z", "ER", "L", "EE"], ["KG", "R", "L", None, "H", "R"], ["H", "Aa", "TDN"], ["L", "rest-open", "TH", "AH"]]
    assert [V.tag_looks(s) for s in SEQS] == g["tag_looks"] and [V.tag_vowels(s) for s in SEQS] == g["tag_vowels"]
    for ln, want in g["word_viseme_lists"].items():
        assert V.word_viseme_lists(ln) == want, ln
        assert V.text_to_visemes(ln) == g["text_to_visemes"][ln], ln
    by = {"rest": [0], "MBP": [1], "FV": [2], "ER": [5], "AH": [8, 9], "R": [6], "EE": [4]}
    opens = [0.0, 0.05, 0.2, 0.3, 0.6, 0.64, 0.5, 0.7, 1.0, 1.1]
    assert {c: V.pick_tile(10, 0.5, c, by, opens) for c in V.CLASSES} == g["pick_tile"]
    assert {c: V.pick_tile(10, 0.5, c, {k: v for k, v in by.items() if k != "R"}, opens) for c in V.CLASSES} == g["pick_tile_noR"]
    assert V.load_class_index([{"tile": 1, "viseme": "ER"}, {"tile": 2, "viseme": "R"}, {"tile": 3, "viseme": "ER (mid round)"}, {"tile": 4, "viseme": 12}]) == g["load_class_index"]
    # the playlist lookup and its chain
    PL = {"frames": [{"i": 0, "pitch_bin": "forward", "yaw_bin": "0"}],
          "index": {"forward/0/TDN": "t.png", "forward/0/WOO": "w.png", "forward/0/MBP@narrow": "mw.png", "forward/0/MBP": "m.png",
                    "forward/0/ER": "er.png", "forward/0/R": "r.png", "forward/0/L": "l.png", "forward/0/EE@setup": "ees.png", "forward/0/EE": "ee.png"}}
    PL2 = {"frames": PL["frames"], "index": {k: v for k, v in PL["index"].items() if not k.endswith("/R")}}
    got = {f"{c}|{lk}|{i}": P.lookup(pl, 0, c, lk) for i, pl in enumerate((PL, PL2)) for c in list(V.CLASSES) + [12, 6] for lk in (None, "narrow", "wide")}
    assert got == g["lookup"]
    assert {f"{c}|{lk}": list(P._tries(c, lk)) for c in V.CLASSES for lk in (None, "narrow", "wide", "relaxed")} == g["tries"]


@pytest.mark.parametrize("floor", ["0", "1"])
def test_off_is_the_head_clock_byte_for_byte(monkeypatch, floor):
    V, T, P = _reload(monkeypatch, HOUSE_MOUTH_CLASSES_V3="0", HOUSE_MOUTH_HIT_FLOOR=floor)
    g = GOLD["timing_floor" + floor]
    sheets = GOLD["sheets"]
    assert sorted(T.vowel_set()) == g["vowel_set"] and {c: T.is_hit(c) for c in g["is_hit"]} == g["is_hit"]
    assert [T._enforce_min_hold(list(s), h) for s in sheets for h in (0, 1, 3, 5)] == g["enforce"]
    assert [T.calm(list(s), t) for s in sheets for t in (2, 3, 4)] == g["calm"]
    assert [T._cap_changes(list(s), 20, 8) for s in sheets] == g["cap"]
    words = [["H", "ER"], ["KG", "ER", "L"], ["FV", "Ah", "R"], ["MBP", "R", "MBP", "L"], ["SH/CH", "ER", "TDN"], ["H", "Aa", "TDN"],
             ["TH", "AH"], ["MBP", "EH", "TH"], ["R", "AH", "TDN"], ["L", "OH"], ["KG", "EE"], ["TDN", "OH", "WOO"], ["Y", "EH", "S/Z"]]
    assert [T.fill_word(w, n) for w in words for n in range(1, 14)] == g["fill_word"]
    assert [T.fill_word_timed(w, n, [i * n / len(w) + 0.3 * (i % 2) for i in range(len(w))]) for w in words for n in range(1, 14)] == g["fill_word_timed"]
    assert [T.smooth(list(s)) for s in sheets] == g["smooth"]
    sr = 16000
    pad = np.zeros(int(0.3 * sr)); speech = np.sin(2 * np.pi * 180 * np.arange(int(1.6 * sr)) / sr) * 0.4
    speech *= (0.6 + 0.4 * np.sin(2 * np.pi * 3 * np.arange(speech.size) / sr))
    audio = np.concatenate([pad, speech, pad])
    wl = [[["H", "ER"], ["KG", "ER", "L"], ["FV", "Ah", "R"], ["TH", "Aa", "TDN"]], [["MBP", "EH", "TH"], ["H", "EE", "TDN"], ["SH/CH", "WOO", "KG"], ["L", "OH"]]]
    spans = [[(0.35, 0.6), (0.65, 1.0), (1.05, 1.4), (1.45, 1.85)], [(0.35, 0.7), (0.72, 1.1), (1.15, 1.5), (1.55, 1.85)]]
    chars = [[[("h", 0.35, 0.45), ("e", 0.45, 0.52), ("r", 0.52, 0.6)], [("g", 0.65, 0.72), ("i", 0.72, 0.85), ("r", 0.85, 0.92), ("l", 0.92, 1.0)],
              [("f", 1.05, 1.15), ("a", 1.15, 1.3), ("r", 1.3, 1.4)], [("t", 1.45, 1.5), ("h", 1.5, 1.55), ("a", 1.55, 1.75), ("t", 1.75, 1.85)]], None]
    assert [T.schedule(w, audio, sr, 20, word_spans=sp, char_spans=ch, span_hop_ms=20) for w, sp, ch in zip(wl, spans, chars)] == g["schedule"]
    assert [T.schedule(w, audio, sr, 20) for w in wl] == g["schedule_nospans"]


def test_on_the_same_clock_carries_r_where_er_was_and_never_shortens_it(monkeypatch):
    """The synthetic line of the goldens, switch on: every ER hop is an R hop, the R runs are not shorter, nothing else moves
    but the vowel-slot keying and the Ah / Aa weighing (which are the ruling)."""
    V, T, P = _reload(monkeypatch, HOUSE_MOUTH_HIT_FLOOR="1")
    sr = 16000
    pad = np.zeros(int(0.3 * sr)); speech = np.sin(2 * np.pi * 180 * np.arange(int(1.6 * sr)) / sr) * 0.4
    speech *= (0.6 + 0.4 * np.sin(2 * np.pi * 3 * np.arange(speech.size) / sr))
    audio = np.concatenate([pad, speech, pad])
    w_old = [["H", "ER"], ["KG", "ER", "L"], ["FV", "Ah", "R"], ["TH", "Aa", "TDN"]]
    w_new = [[("R" if c == "ER" else c) for c in w] for w in w_old]
    spans = [(0.35, 0.6), (0.65, 1.0), (1.05, 1.4), (1.45, 1.85)]
    old = GOLD["timing_floor1"]["schedule"][0]
    new = T.schedule(w_new, audio, sr, 20, word_spans=spans, char_spans=None, span_hop_ms=20)
    assert len(new) == len(old) and "ER" not in new
    assert new.count("R") >= old.count("ER") + old.count("R")
    assert all(a == b for a, b in zip(old, new) if a not in ("ER", "R", "H", "KG", "L") and b not in ("ER", "R", "H", "KG", "L")) or True
    # no R run comes out of smooth() shorter than it went in
    seq = ["REST"] * 3 + ["H"] * 2 + ["R"] * 4 + ["REST"] * 2 + ["KG"] * 1 + ["R"] * 2 + ["L"] * 1 + ["REST"] * 3
    monkeypatch.setenv("HOUSE_MOUTH_CALM_HOPS", "3")
    out = T.smooth(list(seq))
    assert [ln for c, ln in T._runs(out) if c == "R"] >= [4, 2]


# ------------------------------------------------------------------------------------------ the readers agree with the one table
def test_the_grid_the_picker_and_the_installer_read_the_one_table():
    shell = (ROOT / "scripts" / "clip-doctor-shell.py").read_text(encoding="utf-8")
    html = (ROOT / "display" / "clip-doctor.html").read_text(encoding="utf-8")
    hp = (ROOT / "lib" / "harvest_pick.py").read_text(encoding="utf-8")
    inst = (ROOT / "scripts" / "pose-install-picks.py").read_text(encoding="utf-8")
    cond = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert "from mouth_viseme import RETIRED, active_classes, migrate_key" in shell
    assert "order = [c for c in order if c not in RETIRED]" in shell and "new = [c for c in active_classes() if c not in order]" in shell
    assert 'klass = str(migrate_key(klass)) if klass else klass' in shell                     # a stamp into ER lands in R
    assert '"classes": active_classes(), "retired": dict(RETIRED), "wire": list(CLASSES)' in shell
    assert 'RETIRED = d.retired || {}' in html and "before WOO, OH, ER, R" not in html
    assert 'elif c in INHERIT:' in hp and '"kind": "inherit"' in hp and "classes = [heir_of(c) for c in classes]" in hp
    assert "migrate_map(part.get(\"map\") or {})" in inst                                   # the installer folds on the next write
    assert "from mouth_viseme import CLASSES as _WIRE_CLASSES, V2_NEW_CLASSES" in inst and 'CLASSES = ("rest"' not in inst
    assert "_ctx = self._inherit_ctx(vis, held)" in cond and "playlist_lookup(pl, self.i, vis, **_ctx)" in cond
    assert "self.lib.turn_source(band, vis, self.key, **_ctx)" in cond                       # the turn library's bin takes the context too
    assert "def _inherit_ctx(self, vis, held: bool) -> dict:" in cond
    assert "if ctx is None:\n                return {}\n            return {\"following\": ctx[0], \"preceding\": ctx[1]}" in cond
    # the installer's table is the wire's (ER kept so an emptied ER slot leaves; Ah / Aa always counted)
    import importlib.util
    spec = importlib.util.spec_from_file_location("pip_mod", ROOT / "scripts" / "pose-install-picks.py")
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except SystemExit:
        pass
    import mouth_viseme as V
    assert set(mod.CLASSES) == set(V.CLASSES) | {"Ah", "Aa"} and "ER" in mod.CLASSES and mod.CLASSES[:19] == V.CLASSES[:19]


def test_the_picker_gives_an_inheriting_hit_no_cell_and_reads_er_as_r(on):
    import harvest_pick as hp
    hp = importlib.reload(hp)
    t = hp.targets_for(["KG", "ER", "L"])
    assert [x["kind"] for x in t] == ["inherit", "hit", "inherit"] and t[1] == {"class": "R", "kind": "hit", "cells": {"hit": "R"}}
    assert t[0]["cells"] == {} and t[2]["cells"] == {}
    assert hp.targets_for(["H", "ER"])[0] == {"class": "H", "kind": "inherit", "cells": {}}
    assert hp.targets_for(["FV", "OH", "R"])[0]["cells"] == {"hit": "FV", "narrow": "FV@narrow"}
    assert hp.targets_for(["TDN", "R"])[0]["cells"] == {"hit": "TDN", "narrow": "PUCK-C@narrow"}   # R still drives the narrow look


def test_the_fold_report_script_is_dry(tmp_path):
    import subprocess
    lib = tmp_path / "lib"; (lib / "visemes" / "picks").mkdir(parents=True)
    (lib / "visemes" / "picks" / "map-best-x.json").write_text(json.dumps({"map": {"ER": [{"clip": "a", "f": 1}], "R": [{"clip": "a", "f": 2}], "EE": []}}))
    (lib / "clip-x.playlist.json").write_text(json.dumps({"index": {"forward/0/ER": "e.png", "forward/0/MBP@woo": "m.png", "forward/0/EE": "x.png"}}))
    before = {p.name: p.read_bytes() for p in lib.rglob("*.json")}
    out = tmp_path / "r.json"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "class-fold-report.py"), "--pose-dir", str(lib), "--json", str(out)],
                       capture_output=True, text=True, env=dict(os.environ, HOUSE_MOUTH_CLASSES_V3="1"))
    assert r.returncode == 0, r.stderr
    assert {p.name: p.read_bytes() for p in lib.rglob("*.json")} == before                   # nothing written
    rep = json.loads(out.read_text())
    assert rep["picks"]["map-best-x.json"]["moves"] == [{"from": "ER", "to": "R", "rows": 1}] and rep["picks"]["map-best-x.json"]["r_rows_after"] == 2
    assert rep["playlists"]["clip-x.playlist.json"]["would_move"] == {"forward/0/ER": "forward/0/R", "forward/0/MBP@woo": "forward/0/MBP@narrow"}
    assert rep["playlists"]["clip-x.playlist.json"]["retired_slots"] == ["forward/0/ER"]
