"""The work sheet's walkthrough ships at its fastest pace, says when the work is already done, and the manual names the dial.

His words 12-23: "Let's set that finance template tool default to its highest play speed. See if it keeps up with her.
It could be confusing when she is complete [but they] see it working so long ... the tool call finishes well before the
display walkthrough"; "She should know to tell them of the dial should they complain. Just default we ship set to fastest
so they learn". The work is never slowed by the sheet; only the replay's stay on each step changes."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "display" / "crissa-work.html").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "lib"))


def _options():
    sel = re.search(r'<select id="selDwell".*?</select>', PAGE, re.S).group(0)
    return re.findall(r'<option value="(\d+)"( selected)?>([^<]+)</option>', sel)


def test_the_shipped_pace_is_the_fastest_one_the_dial_offers():
    opts = _options()
    timed = [int(v) for v, _, _ in opts if int(v) > 0]
    chosen = [int(v) for v, s, _ in opts if s]
    assert chosen == [min(timed)], (chosen, timed)


def test_the_dial_still_offers_every_pace_and_manual():
    assert [int(v) for v, _, _ in _options()] == [1500, 3000, 5000, 0]


def test_a_persons_own_choice_of_pace_is_still_kept():
    assert 'localStorage.getItem("work_dwell")' in PAGE and 'localStorage.setItem("work_dwell"' in PAGE


def test_the_sheet_says_when_the_work_is_done_and_it_is_only_replaying():
    assert "function workDone(" in PAGE
    assert "The work is done. This is the replay" in PAGE
    assert "Replaying the steps so far" in PAGE
    assert "replayed calmly" not in PAGE


def test_the_fill_tools_manifest_names_the_pace_dial_and_the_manual_prints_it():
    import crissa_manual as m
    man = json.loads((ROOT / "modules" / "tools" / "fill_template" / "tool.json").read_text(encoding="utf-8"))
    tell = man.get("tell") or ""
    assert "Pace" in tell and "Fast" in tell and "never slowed" in tell
    assert not re.search(r"\b(she|her)\b", tell, re.I)
    page = m.tools_page(m.tool_rows(ROOT, {}))
    assert "Good to know: " + tell.rstrip(".") in page


def test_a_manifest_without_tell_prints_no_such_line():
    import crissa_manual as m
    rows = [r for r in m.tool_rows(ROOT, {}) if not r.get("tell")]
    assert rows and "Good to know" not in m.tools_page(rows)
