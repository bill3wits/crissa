"""b30 12-21: the work page's Finished card names the CHECKED file when a review step in the buffer carries a checked_file for the last
fill's output (the filmed take of 12-21 showed the DRAFT file name only). Display only: no switch. The page's own helper
finishedFile() is run under node on step lists; with no node the logic rows skip and the text rows still hold."""
import json, re, shutil, subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "display" / "crissa-work.html").read_text()
NODE = shutil.which("node")


def _helper():
    m = re.search(r"function finishedFile\(\) \{.*?\n\}\n", HTML, re.S)
    assert m, "the page has a finishedFile() helper"
    return m.group(0)


def _run(steps):
    js = "const steps = %s;\n%s\nconsole.log(JSON.stringify(finishedFile()));" % (json.dumps(steps), _helper())
    return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout)


FILL = {"stage": "template_fill", "payload": {"output": "underwriting-summary-filled.xlsx", "filled": 25, "found": 25}}
REV = {"stage": "review", "payload": {"deliverable": "underwriting-summary-filled.xlsx", "checked_file": "underwriting-summary-filled-CHECKED.xlsx"}}


def test_finished_card_uses_the_helper_and_says_checked():
    body = HTML.split('step.stage === "finished"', 1)[1].split("foot = \"Complete\"", 1)[0]
    assert "finishedFile()" in body and "checked" in body


@pytest.mark.skipif(NODE is None, reason="no node")
def test_a_checked_copy_is_named_with_the_word_checked():
    r = _run([FILL, REV])
    assert r == {"name": "underwriting-summary-filled-CHECKED.xlsx", "checked": True, "filled": 25, "found": 25}


@pytest.mark.skipif(NODE is None, reason="no node")
def test_no_review_step_shows_the_fill_output_as_today():
    assert _run([FILL]) == {"name": "underwriting-summary-filled.xlsx", "checked": False, "filled": 25, "found": 25}


@pytest.mark.skipif(NODE is None, reason="no node")
def test_a_review_of_another_file_or_without_a_checked_file_changes_nothing():
    other = {"stage": "review", "payload": {"deliverable": "other.xlsx", "checked_file": "other-CHECKED.xlsx"}}
    held = {"stage": "review", "payload": {"deliverable": "underwriting-summary-filled.xlsx", "checked_file": ""}}
    assert _run([FILL, other, held])["checked"] is False
    assert _run([])is None
