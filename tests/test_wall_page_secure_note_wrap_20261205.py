"""Fault (f), 12-05 (his screenshot 06:26, "unsightly wraparound ... secure ended message"): on the browser Wall the
Security row's note "Secure ended (a click); Security is On." orphaned "On." because the corner's column is capped at 17em
(.modewrap) and the note took 100% of it. Now the note may run wider than the chips, right-aligned to the corner's edge
(overflowing to the left), one line when it fits within about 34em / 40vw."""
import re
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "display" / "voiceonly-home.html").read_text(encoding="utf-8")


def _rule(sel: str) -> str:
    m = [x for x in re.finditer(re.escape(sel) + r"\{([^}]*)\}", PAGE)]
    assert m, sel
    return m[-1].group(1)


def test_the_secure_note_runs_wider_than_the_chips_on_one_line():
    r = _rule(".modewrap .sec-row .sec-note")
    assert "width:max-content" in r and "max-width:min(34em,40vw)" in r and "flex:0 0 auto" in r


def test_it_comes_after_the_old_rules_so_it_wins():
    assert PAGE.index(".modewrap .sec-row .sec-note{") > PAGE.index(".sec-row .sec-note{flex:1 1 100%")
