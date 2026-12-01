"""An inheriting class before a ROUNDER wears the rounder's NORMAL (the User 2026-11-12 on "Lou": "what is WOO@setup? Shouldn't that want for L narrow?";
house-rails-38): since MP 6.0 rule 18 / stage 5 a rounder's @setup is its ENDING. Before the open vowels the opener stands. Kill HOUSE_MOUTH_INHERIT_ROUNDER_NORMAL=0.
SINCE THE USER'S 11-12 PICKS ("F5 and F6 just in order like the others") the ending list (HOUSE_MOUTH_ROUND_ENDING_CLASSES) is EMPTY by default: OH / WOO's
@setup is an opener again, so an inheriting class wears it like any vowel's; the rule below only acts for a class put back on the list ("OH,WOO")."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


def load(monkeypatch, **env):
    monkeypatch.delenv("HOUSE_MOUTH_INHERIT_ROUNDER_NORMAL", raising=False)
    monkeypatch.delenv("HOUSE_MOUTH_ROUND_ENDING_CLASSES", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import mouth_viseme
    return importlib.reload(mouth_viseme)


def test_by_default_the_rounders_opener_like_every_vowel(monkeypatch):
    V = load(monkeypatch)
    assert V.ROUND_ENDING_CLASSES == ()
    for cls, v in (("L", "WOO"), ("L", "OH"), ("KG", "OH"), ("H", "WOO")):
        assert V.inherit_key(cls, [v], []) == v + "@setup", (cls, v)


def test_before_a_listed_rounder_the_normal(monkeypatch):
    V = load(monkeypatch, HOUSE_MOUTH_ROUND_ENDING_CLASSES="OH,WOO")
    for cls, v in (("L", "WOO"), ("L", "OH"), ("KG", "OH"), ("H", "WOO"), ("Y", "WOO")):          # Lou, low, go, who, you
        assert V.inherit_key(cls, [v], []) == v, (cls, v)


def test_before_an_open_vowel_the_opener_stands(monkeypatch):
    V = load(monkeypatch)
    assert V.inherit_key("L", ["EE"], []) == "EE@setup"
    assert V.inherit_key("H", ["EE", "TDN"], []) == "EE@setup"
    assert V.inherit_key("KG", ["Aa"], []) == "Aa@setup"


def test_the_vowel_before_them_closing_keeps_its_setup(monkeypatch):
    V = load(monkeypatch, HOUSE_MOUTH_ROUND_ENDING_CLASSES="OH,WOO")
    assert V.inherit_key("L", [None], ["WOO"]) == "WOO@setup"            # a rounder's @setup IS its closing shape


def test_kill_restores_the_opener(monkeypatch):
    V = load(monkeypatch, HOUSE_MOUTH_INHERIT_ROUNDER_NORMAL="0", HOUSE_MOUTH_ROUND_ENDING_CLASSES="OH,WOO")
    assert V.inherit_key("L", ["WOO"], []) == "WOO@setup"


def test_sz_own_a_station_with_no_sz_cell_paints_tdn_in_its_own_bin(monkeypatch):
    # S/Z unfolded on the normal row (the User 2026-11-12); a turned / down face has no S/Z cell (config station_cells) and wears its family's TDN tile
    # in the SAME bin, as before the unfold - never the front S/Z tile
    load(monkeypatch)
    import mouth_playlist
    P = importlib.reload(mouth_playlist)
    pl = {"index": {"profile/0/TDN": "t.png", "forward/0/S/Z": "s.png", "forward/0/TDN": "f.png"},
          "frames": [{"pitch_bin": "profile", "yaw_bin": "0"}, {"pitch_bin": "forward", "yaw_bin": "0"}]}
    assert P.lookup(pl, 0, "S/Z") == "t.png" and P.lookup(pl, 1, "S/Z") == "s.png"
    V = load(monkeypatch, HOUSE_MOUTH_SZ_OWN="0")
    assert "S/Z" not in V.CLASS_FALLBACK
