"""His word calls: 2026-11-14 Aa from cat / bat, Ah from father; jam = CH Aa MBP (the User 2026-11-15, superseding the 11-14 'Sh Eh MBP')."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import mouth_viseme as mv  # noqa: E402


def test_jam_is_ch_aa_mbp_alone_and_in_a_line():
    assert mv.word_viseme_lists("jam") == [["SH/CH", "Aa", "MBP"]]
    assert ["SH/CH", "Aa", "MBP"] in mv.word_viseme_lists("the jam is here")


def test_the_plan_seeks_aa_from_cat_or_bat_and_ah_from_father():
    sw = json.loads((ROOT / "config" / "harvest-plan-crissa.json").read_text())["source_words"]
    assert sw["Aa"] == ["cat", "bat"] and sw["Ah"][0] == "father"
