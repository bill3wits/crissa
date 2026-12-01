"""AN INHERITING CLASS IS NEVER BORROWED BY THE 3-D PATH (the foreman house-rails-dd, 2026-11-24; the class law THE FINAL CLASS SET, 11-05): with
HOUSE_MOUTH_MASK_LIVE_NO_INHERIT_BORROW=1 a KG / H / Y / L semi draws only a head of its own cell; the service's borrow (H -> rest-open, L -> TDN,
Y -> EE) declines and his tile paints. Dark: off = the borrow as before."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _fn(on):
    i = SRC.index("def _mask_live_inherit_borrowed(")
    g = {"_MASK_LIVE_NO_INHERIT_BORROW": ("inherit" if on is True else on)}
    exec(SRC[i:SRC.index("\n\n\n", i)], g)
    return g["_mask_live_inherit_borrowed"]


def test_the_line_is_the_librarys_default_off():
    assert re.search(r'^_ML_NIB = _front3d_lib_line\("HOUSE_MOUTH_MASK_LIVE_NO_INHERIT_BORROW", "0"\)', SRC, re.M)
    assert SRC.count("if _mask_live_inherit_borrowed(klass, cell):") == 2          # both arm sites: the live arm and AS_TILE


def test_hid_and_low_decline_their_borrow_and_vowels_keep_theirs():
    on, off = _fn(True), _fn(False)
    assert on("H", "rest-open") and on("L", "TDN") and on("Y", "EE") and on("KG", "rest-open")     # "hid", "low", "yes", "cat": borrowed -> his tile
    assert not on("H", "H") and not on("KG@setup", "KG")                                           # a head of its own cell draws
    assert not on("EE", "EE") and not on("Aa", "EH") and not on("EE@setup", "EE")                  # not an inheriting class: the service's rule stands
    assert not off("H", "rest-open")                                                               # off = the borrow as before


def test_across_every_borrowed_pair_declines_and_own_heads_draw():
    across = _fn("across")
    for cls, drawn in (("AH", "Ah"), ("Aa", "EH"), ("AH@setup", "EH"), ("Aa@setup", "EH"), ("Ah@setup", "EH"), ("Aa@loud", "Ah"), ("AH@loud", "Ah"),
                       ("EH@loud", "Ah"), ("EH@setup", "rest-open"), ("S/Z", "EE"), ("rest", "MBP"), ("H", "rest-open"), ("KG", "rest-open"), ("L", "TDN"), ("Y", "EE")):
        assert across(cls, drawn), (cls, drawn)
    for cls, drawn in (("EE@setup", "EE"), ("EE@loud", "EE"), ("Ah@loud", "Ah"), ("OH@setup", "OH"), ("TDN@narrow", "TDN"), ("MBP", "MBP"), ("ER", "R")):
        assert not across(cls, drawn), (cls, drawn)                      # within a class, and ER = R by the class law
    inherit = _fn(True)
    assert inherit("H", "rest-open") and not inherit("Aa", "EH")         # "1" stays the inheriting classes only
