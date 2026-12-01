"""THE PAINTER'S HOOK FOR THE A2F SIZE CHOICE (house-rails-3d 2026-11-14): HousePlayhead._a2f_size, lifted from the conductor's source (the module is
a server; never imported here). It wears the size file's cell only when it is THIS note's own class and the playlist has it; else today's tile."""
import ast, sys, types
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "scripts" / "house-conductor.py").read_text()


def _fn():
    for n in ast.walk(ast.parse(SRC)):
        if isinstance(n, ast.FunctionDef) and n.name == "_a2f_size":
            return "\n".join(l[4:] if l.startswith("    ") else l for l in ast.get_source_segment(SRC, n).splitlines())
    raise KeyError


def _run(cell, lookup, klass, rel="t/normal.png", i=10, monkeypatch=None, key="crissa-phone-talk-map-1", take="crissa-phone-talk-map-1"):
    asked = []

    def size_cell_at(slot, clip=None):
        asked.append(clip)
        return cell if (slot == 2 * i and clip == take) else None
    monkeypatch.setitem(sys.modules, "a2f_sheet", types.SimpleNamespace(size_cell_at=size_cell_at))
    monkeypatch.setitem(sys.modules, "mouth_playlist", types.SimpleNamespace(cell_lookup=lambda pl, f, c: lookup.get(c)))
    g = {}
    exec(_fn(), g)
    got = g["_a2f_size"](types.SimpleNamespace(i=i, key=key), {}, klass, rel)
    assert asked == [key]                    # the hook always says which clip is on the glass
    return got


def test_wears_its_own_class_cell(monkeypatch):
    assert _run("Aa@setup", {"Aa@setup": "t/small.png"}, "Aa", monkeypatch=monkeypatch) == "t/small.png"


def test_never_another_class_and_never_a_missing_cell(monkeypatch):
    assert _run("EE@loud", {"EE@loud": "t/big.png"}, "Aa", monkeypatch=monkeypatch) is None
    assert _run("Aa@loud", {}, "Aa", monkeypatch=monkeypatch) is None


def test_no_cell_is_today(monkeypatch):
    assert _run(None, {}, "Aa", monkeypatch=monkeypatch) is None
    assert _run("Aa@setup", {"Aa@setup": "t/normal.png"}, "Aa", monkeypatch=monkeypatch) is None   # the same tile: nothing to change


def test_the_switch_is_dark_by_default():
    assert 'A2F_SIZE = os.environ.get("HOUSE_MOUTH_A2F_SIZE", "0")' in SRC
    assert "_sz = self._a2f_size(pl, klass, rel) if (A2F_SIZE and rel and not band) else None" in SRC


def test_a_scroll_frame_never_wears_talk_map_1s_cell(monkeypatch):
    """the dev pair, 2026-11-14: talk-map-1's size file was on while she spoke over crissa-phone-scroll (crissa-a2f-a9)"""
    assert _run("Aa@loud", {"Aa@loud": "t/big.png"}, "Aa", key="crissa-phone-scroll", monkeypatch=monkeypatch) is None
    assert _run("Aa@loud", {"Aa@loud": "t/big.png"}, "Aa", key="crissa-phone-talk-map-1", monkeypatch=monkeypatch) == "t/big.png"
    assert 'size_cell_at(int(self.i) * 2, clip=getattr(self, "key", None))' in SRC
