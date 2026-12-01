"""S/Z before a narrow vowel wears TDN's narrow cell, never the vowel's tile (Fable's review 2026-11-12; his v2 merged TDN+S/Z). Kill
HOUSE_MOUTH_NARROW_FAMILY=0."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


def _mv(monkeypatch, on=True):
    if on:
        monkeypatch.delenv("HOUSE_MOUTH_NARROW_FAMILY", raising=False)
    else:
        monkeypatch.setenv("HOUSE_MOUTH_NARROW_FAMILY", "0")
    import mouth_viseme
    return importlib.reload(mouth_viseme)


def test_s_z_reaches_tdn_narrow_before_the_vowel_tile(monkeypatch):
    mv = _mv(monkeypatch)
    ch = mv.look_key_chain("S/Z", "narrow", "WOO")
    assert ch.index("TDN@narrow") < ch.index("WOO") and ch[-1] == "S/Z"


def test_other_chains_unchanged_and_off_is_as_before(monkeypatch):
    mv = _mv(monkeypatch)
    assert "TDN@narrow" not in mv.look_key_chain("MBP", "narrow", "WOO")
    assert mv.look_key_chain("TDN", "narrow", "OH")[0] == "TDN@narrow"
    mv = _mv(monkeypatch, on=False)
    assert "TDN@narrow" not in mv.look_key_chain("S/Z", "narrow", "WOO")
    _mv(monkeypatch)
