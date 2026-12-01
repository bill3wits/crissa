"""The narrow look at runtime (the User 2026-11-12: "It does not appear to be using any narrow tiles for the hits before Woo and Oh"): a hit
whose next vowel-or-R before a pause is WOO / OH / R asks for its @narrow cell; the played line's jobs carry the look so the build bakes it.
narrow_look() / line_jobs() are lifted from scripts/house-conductor.py by AST (the module starts a conductor on import)."""
from _patch_not_dials import not_dials_text  # the tuple read as Python (f9 11-24)
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def lift(name):
    for n in TREE.body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            g: dict = {}
            exec(ast.get_source_segment(SRC, n), g)
            return g[name]
    raise AssertionError(name)


narrow_look = lift("narrow_look")
line_jobs = lift("line_jobs")


def test_a_hit_before_woo_oh_or_r_is_narrow():
    assert narrow_look("MBP", ["WOO"]) == "narrow"
    assert narrow_look("TDN", ["OH", "WOO"]) == "narrow"
    assert narrow_look("KG", ["R"]) == "narrow"
    assert narrow_look("FV", ["EE"]) is None and narrow_look("SH/CH", ["Aa"]) is None


def test_a_pause_stops_the_look_and_vowels_rests_take_none():
    assert narrow_look("MBP", ["rest-open", "WOO"]) is None
    assert narrow_look("MBP", [None, "OH"]) is None
    assert narrow_look("WOO", ["OH"]) is None and narrow_look("rest-open", ["WOO"]) is None and narrow_look("MBP", []) is None
    assert narrow_look("TDN", ["L", "OH"]) == "narrow"            # a hit before another hit then the vowel: the vowel decides


def test_line_jobs_carry_the_look_when_asked_and_stay_three_wide_otherwise():
    ticks = [(0.0, "t", 10), (1.0, "t", 34)]
    rows = [[0.0, 0, "MBP"], [0.1, 0, "OH"]]
    cls = lambda t: "MBP" if t < 0.1 else "OH"      # noqa: E731
    plain = line_jobs(rows, ticks, cls)
    assert plain and all(len(j) == 3 for j in plain)
    looked = line_jobs(rows, ticks, cls, lambda t: "narrow" if t < 0.1 else "")
    assert ("t", 10, "MBP", "narrow") in looked
    assert any(j[2] == "OH" and j[3] == "" for j in looked)


def test_wiring_switch_lookup_rekey_and_build():
    assert 'NARROW_LIVE = os.environ.get("HOUSE_MOUTH_NARROW_LIVE", "1")' in SRC
    not_dials = not_dials_text(SRC)
    assert '"NARROW_LIVE"' in not_dials
    assert "self._pl_hit = playlist_lookup(pl, self.i, vis, **_ctx, **_lk_now)" in SRC
    assert '(_lk_now.get("look") != getattr(self, "_pl_look", None))' in SRC      # a look change re-picks inside a class
    assert "ph._look_override = lo" in SRC and "ph._look_override = None" in SRC
