"""Fault (g), 12-05: with the browser Wall's V2 menu on (body.v2, CRISSA_WALL_PAGE_V2), her page still drew the old mode
chips (#secRow) beside the menu's own Security row. Now: the chips hide under body.v2; the Secure dot's hover names the
mode; the menu's kind page offers ID-only and Off plainly with the laptop note; the IDs hovers say Lila takes the Wall
(fault e's words, the glass's twin). A real-click drive restamp is owed (wall-page drive)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = (ROOT / "display" / "voiceonly-home.html").read_text(encoding="utf-8")
WALL = (ROOT / "display" / "crissa-wall.html").read_text(encoding="utf-8")


def test_the_old_chips_hide_under_the_v2_menu():
    assert "body.v2 #secRow{display:none !important}" in HOME


def test_the_dot_hover_names_the_mode_under_v2():
    a = HOME.index("function paintVisitDot(h)")
    body = HOME[a:HOME.index("var commsHoldTick", a)]
    assert "secModeLabel()" in body and 'classList.contains("v2")' in body


def test_the_kind_page_has_the_laptop_note():
    a = WALL.index("function security(box, sec)")
    body = WALL[a:WALL.index("function securityPassword", a)]
    assert "LAPTOP_NOTE" in body and "A laptop or a camera that does not turn" in WALL


def test_the_ids_hovers_say_lila_takes_the_wall():
    a = WALL.index("// 6 IDs:")
    assert WALL[a:WALL.index("// 7 Where", a)].count("Lila takes the Wall while it runs.") == 3   # Add, Edit (both states)
