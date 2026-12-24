"""12-16, his ask: the WALL chip leaves the top bar for a Menu row; her face box carries one Wall / Face toggle."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))


def test_switch_default_on_and_zero_is_today(monkeypatch):
    import wall_qt_glass as G
    monkeypatch.delenv("CRISSA_WALL_FACE_TOGGLE", raising=False)
    assert G.wall_face_toggle_on()
    monkeypatch.setenv("CRISSA_WALL_FACE_TOGGLE", "0")
    assert not G.wall_face_toggle_on()


def test_every_state_stays_reachable(monkeypatch):
    import wall_qt_glass as G
    monkeypatch.delenv("CRISSA_WALL_FACE_TOGGLE", raising=False)
    assert G.next_state("home", "black") == "black"
    assert G.next_state("black", "home") == "home"
    assert G.next_state("home", "toggle") == "face" and G.next_state("black", "toggle") == "face"
    assert G.next_state("face", "toggle") == "home"
    assert G.next_state("face", "black") == "black"


def test_menu_row_and_plan(monkeypatch):
    import wall_qt_menu as M
    monkeypatch.delenv("CRISSA_WALL_FACE_TOGGLE", raising=False)
    rows = [("item", "Mic", "mic", True, False)]
    assert "wall_black" in [r[2] for r in M.black_rows(rows, "home")]
    assert "wall_black" not in [r[2] for r in M.black_rows(rows, "black")]
    plan = M._plan("wall_black", {}, fullscreen=False, key=None)
    assert plan == {"kind": "state", "state": "black", "title": "Wall off"}
    monkeypatch.setenv("CRISSA_WALL_FACE_TOGGLE", "0")
    assert "wall_black" not in [r[2] for r in M.black_rows(rows, "home")]
