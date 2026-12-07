"""Fault (e), 12-05: the menu's IDs entry (Add / Edit, the old "Add/Edit IDs and Room") opens Setup, and Lila takes the
Wall while it runs (his run 06:13: "it went blank screen no way out"); nothing said so. Now its hovers and the name
box's help do, in few words."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_menu as zm  # noqa: E402

SAY = "Lila takes the Wall while it runs."
GLASS = (ROOT / "lib" / "wall_qt_menu_v2.py").read_text(encoding="utf-8")


def test_the_name_box_help_says_lila_takes_the_wall():
    assert SAY in zm.IDS_HELP


def test_the_glass_ids_hovers_say_it():
    a = GLASS.index("# 6  IDs:")
    body = GLASS[a:GLASS.index("# 7  Where:", a)]
    assert body.count(SAY) == 2
