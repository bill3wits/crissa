"""Stage 5, the two-step vowel (the User 2026-11-12: setups "persist ... roughly 1/4 of full phoneme duration"; OH / WOO "set up bigger than they
end ... the ending shape is the one that hits at 25%"; "yes that rule is right"). stage5_part() is lifted from scripts/house-conductor.py by AST."""
from _patch_not_dials import not_dials_text  # the tuple read as Python (f9 11-24)
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)
G: dict = {"STAGE5_FIRST": ("EE", "EH", "AH", "Ah", "Aa"), "STAGE5_LAST": ("OH", "WOO")}
for n in TREE.body:
    if isinstance(n, ast.FunctionDef) and n.name == "stage5_part":
        exec(ast.get_source_segment(SRC, n), G)
stage5_part = G["stage5_part"]
SEMI = 1 / 48


def test_open_vowels_lead_with_the_setup_for_a_quarter():
    # a 0.4 s EE: setup for the first 0.1 s, then the normal tile
    assert stage5_part("EE", 10.0, 10.4, 10.05, SEMI) == "setup"
    assert stage5_part("EE", 10.0, 10.4, 10.12, SEMI) == "normal"
    assert stage5_part("Aa", 10.0, 10.4, 10.39, SEMI) == "normal"


def test_rounders_end_on_the_setup_cell_for_the_last_quarter():
    assert stage5_part("OH", 10.0, 10.4, 10.05, SEMI) == "normal"
    assert stage5_part("WOO", 10.0, 10.4, 10.31, SEMI) == "setup"


def test_at_least_one_semiframe_and_short_notes_stay_normal():
    # a 0.06 s EH: a quarter is 15 ms < one semiframe -> the setup gets one semiframe
    assert stage5_part("EH", 0.0, 0.06, 0.01, SEMI) == "setup"
    assert stage5_part("EH", 0.0, 0.06, 0.03, SEMI) == "normal"
    # a note no longer than one semiframe wears the normal tile
    assert stage5_part("EE", 0.0, SEMI, 0.0, SEMI) == "normal"
    assert stage5_part("MBP", 0.0, 0.4, 0.0, SEMI) == "normal" and stage5_part("EE", 1.0, 1.0, 1.0, SEMI) == "normal"


def test_cell_lookup_reads_a_raw_cell_through_the_bins():
    import mouth_playlist as mp
    pl = {"frames": [{"pitch_bin": "forward", "yaw_bin": "15"}], "index": {mp.index_key("forward", "0", "EE@setup"): "t/ee-setup.png"}}
    assert mp.cell_lookup(pl, 0, "EE@setup") == "t/ee-setup.png"
    assert mp.cell_lookup(pl, 0, "OH@setup") is None and mp.cell_lookup({"frames": []}, 0, "EE@setup") is None


def test_wiring():
    assert 'STAGE5 = os.environ.get("HOUSE_MOUTH_STAGE5", "1")' in SRC
    not_dials = not_dials_text(SRC)
    assert '"STAGE5"' in not_dials and '"STAGE5_FRAC"' in not_dials
    assert "rel = self._stage5(pl, klass, rel)" in SRC and 'ph._stage_override = _st' in SRC
