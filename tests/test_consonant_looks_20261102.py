"""Consonant looks (the User 2026-11-02; house-rails-ac's measure; MP 6-two): the keys, the one fall-through chain, the
speller's tag from the next vowel, and that a library with no look picks paints exactly as before."""
import importlib, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import mouth_viseme as V  # noqa: E402
import mouth_playlist as MP  # noqa: E402


def test_the_chain_puts_the_look_first_and_todays_tile_last():
    assert V.look_key_chain("TDN", "wide") == ("TDN@wide", "TDN")
    # ONE NARROW LOOK (the User 2026-11-03, "they both pucker ... agree ... 1 narrow"): the key, the bin's key, the coming vowel's own tile
    assert V.look_key_chain("TDN", "narrow") == ("TDN@narrow", "PUCK-C@narrow", "WOO", "TDN")
    # ER carried its own corner difference until the class fold (2026-11-05, "fargirl"): ER is R, so the rung is R's tile (where the
    # ER picks live now), then the ER tile a library not yet migrated still has, then the narrow vowel
    fam = ("TDN@narrow",) if getattr(V, "NARROW_FAMILY_ON", False) else ()       # 2026-11-12: S/Z takes its family's (TDN's) narrow cell first
    assert V.look_key_chain("S/Z", "narrow", "ER") == (("S/Z@narrow", "PUCK-C@narrow") + fam + ("R", "ER", "WOO", "S/Z") if V.CLASSES_V3 else ("S/Z@narrow", "PUCK-C@narrow") + fam + ("ER", "S/Z"))
    assert V.look_key_chain("SH/CH", "narrow", "OH") == ("SH/CH@narrow", "PUCK-O@narrow", "OH", "SH/CH")
    assert V.look_key_chain("MBP", "narrow") == ("MBP@narrow", "MBP")         # a closed family keeps its closure
    assert V.look_key_chain("FV", "narrow", "ER") == ("FV@narrow", "FV")
    assert V.look_key_chain("L", "relaxed") == ("L@relaxed", "L@wide", "L")
    assert V.look_key_chain("EE", "wide") == ("EE",)                          # vowels carry no look
    assert V.look_key_chain("TDN", None) == ("TDN",)
    assert V.look_key_chain("TDN", "woo") == V.look_key_chain("TDN", "narrow")   # a caller still saying woo or er is saying narrow
    assert V.look_key_chain("TDN", "er") == V.look_key_chain("TDN", "narrow")


def test_the_speller_tags_the_next_vowel_before_a_pause():
    seq = ["MBP", "WOO", "TDN", "EE", None, "S/Z", "KG", "R", "EE", "L"]
    assert V.tag_looks(seq) == ["narrow", None, "wide", None, None, "narrow", "narrow", "wide", None, "relaxed"]
    assert V.tag_looks(["SH/CH", "OH"]) == ["narrow", None]
    assert V.tag_looks(["TDN", "ER"]) == (["narrow", "relaxed"] if V.CLASSES_V3 else ["narrow", None])   # under the fold the ER note is an R note
    assert V.tag_looks(["TDN", "rest", "EE"]) == ["relaxed", None, None]
    assert V.tag_vowels(["MBP", "WOO", "S/Z", "ER", "L", "EE"]) == (["WOO", None, "R", "EE", "EE", None] if V.CLASSES_V3 else ["WOO", None, "ER", None, "EE", None])


def test_old_woo_and_er_keys_read_as_narrow():
    assert V.migrate_key("PUCK-C@woo") == "PUCK-C@narrow" and V.migrate_key("MBP@er") == "MBP@narrow" and V.migrate_key("MBP@wide") == "MBP@wide"
    m = V.migrate_map({"MBP@woo": [1], "MBP@er": [2], "PUCK-C@er": [3], "FV@narrow": [9], "FV@woo": [8], "TDN@wide": [4], "EE": [5]})
    assert m == {"MBP@narrow": [1, 2], "PUCK-C@narrow": [3], "FV@narrow": [9, 8], "TDN@wide": [4], "EE": [5]}, m   # one column: @narrow's, then @woo's, then @er's - nothing dropped
    assert V.migrate_map({"EE": [1]}) == {"EE": [1]}


def test_split_and_key_round_trip():
    assert V.split_look("MBP@narrow") == ("MBP", "narrow")
    assert V.split_look("MBP@woo") == ("MBP@woo", None)                       # the old spelling is migrated on read, no longer a look
    assert V.split_look("MBP") == ("MBP", None)
    assert V.split_look("MBP@nope") == ("MBP@nope", None)
    assert V.look_key("TDN", "wide") == "TDN@wide" and V.look_key("TDN", None) == "TDN"


PL = {"frames": [{"i": 0, "pitch_bin": "forward", "yaw_bin": "0"}],
      "index": {"forward/0/TDN": "t.png", "forward/0/WOO": "w.png", "forward/0/MBP@narrow": "mw.png", "forward/0/MBP": "m.png"}}


def test_the_playlist_lookup_follows_the_chain():
    assert MP.lookup(PL, 0, "TDN", "narrow") == "w.png"
    assert MP.lookup(PL, 0, "MBP", "narrow") == "mw.png"
    assert MP.lookup(PL, 0, "MBP", "wide") == "m.png"


def test_no_look_and_no_look_picks_paint_as_before():
    assert MP.lookup(PL, 0, "TDN") == "t.png"
    assert MP.lookup(PL, 0, "TDN", "wide") == "t.png"
    assert MP.lookup(PL, 0, "MBP") == "m.png"


def test_the_kill_switch_drops_the_look(monkeypatch):
    monkeypatch.setenv("HOUSE_MOUTH_LOOKS", "0")
    m = importlib.reload(MP)
    try:
        assert m.lookup(PL, 0, "TDN", "narrow") == "t.png"
    finally:
        monkeypatch.delenv("HOUSE_MOUTH_LOOKS")
        importlib.reload(MP)
