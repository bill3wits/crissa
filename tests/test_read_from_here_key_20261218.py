"""b30 12-18 READ FROM HERE on a heading (his 08:5x: 'could not get her with right click to start reading from preface'). Traced in a
headless browser on a copy of the page (share TOOLS/READ-FROM-HERE-TRACE-20261218/rig.py): hovering the one-word heading
'PREFACE.' (78 px wide) put the 95 px 'Read from here' key at its right edge, which clamps to the left, over the word; his right
click landed on the key, so the paragraph menu never opened and nothing was asked. Now the key sits just after a short block's
words, and a right click on the key opens the paragraph's own menu. Invented boxes only."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "display" / "crissa-letter.html").read_text(encoding="utf-8")
SCRIPT = re.findall(r"<script>(.*?)</script>", PAGE, re.S)[0]


def _fn(name: str) -> str:
    m = re.search(r"function %s\(.*?\n}\n" % name, SCRIPT, re.S)
    assert m, name
    return m.group(0)


def _rf_left(cases: list) -> list:
    node = shutil.which("node")
    if not node:
        pytest.skip("no node here")
    js = _fn("rfLeft") + "\nconsole.log(JSON.stringify(%s.map(c => rfLeft(c[0], c[1], c[2]))));" % json.dumps(cases)
    r = subprocess.run([node, "-e", js], text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_key_never_lies_over_a_short_headings_words():
    # the trace's own boxes: the heading 30..108, the key 95 wide, a 1280 window
    [left] = _rf_left([[{"left": 30, "right": 108}, 95, 1280]])
    assert left >= 108                                    # after the words (it was 9: over 30..108)


def test_a_long_paragraph_keeps_the_key_at_its_right_edge():
    [left] = _rf_left([[{"left": 30, "right": 600}, 95, 1280]])
    assert left == 600 - 95 - 4


def test_the_key_stays_inside_the_window():
    [a, b] = _rf_left([[{"left": 1150, "right": 1240}, 95, 1280], [{"left": -500, "right": -400}, 95, 1280]])
    assert a == 1280 - 95 - 28 and b == 4


def test_a_right_click_on_the_key_opens_its_paragraphs_menu():
    i = SCRIPT.index('rf.addEventListener("contextmenu"')
    seg = SCRIPT[i:i + 400]
    assert "blockEl(cur)" in seg and "preventDefault()" in seg and 'new MouseEvent("contextmenu"' in seg
    assert "rfLeft(r, rf.offsetWidth" in SCRIPT


def test_the_page_script_still_parses():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node here")
    r = subprocess.run([node, "--check", "-"], input=SCRIPT, text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
