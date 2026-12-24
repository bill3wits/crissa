"""The 'What you can make' line (build 30, CRISSA_CAN_MAKE_LINE): built from the turn's tools and switches."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import can_make, skills  # noqa: E402

TOOLS = ["fill_template", "review_deliverable", "calculate", "display", "start_background_job"]


def test_text_from_a_fake_tool_list_and_switches():
    t = can_make.line(TOOLS, env={}, yes=())
    assert t.startswith(can_make.HEAD)
    assert "filled .xlsx/.docx" in t and "template" in t and "fill_template" in t or "template (on)" in t       # (12-18) the formats come from the tool
    assert "off: switch CRISSA_FILE_SKILL" in t          # write_file not offered, its manifest switch is off
    assert "off: switch CRISSA_REVIEW_PDF_EXPORT" in t
    assert "No tool writes a new PDF or Word source document of a real deal" in t
    assert "INVENTED practice deal" in t                                    # (b30) the practice deal tool's kind
    assert "answer from this line" in t


def test_follows_a_switch_flip():
    off = can_make.line(TOOLS, env={}, yes=())
    on = can_make.line(TOOLS + ["write_file"], env={"CRISSA_FILE_SKILL": "1", "CRISSA_REVIEW_PDF_EXPORT": "1"}, yes=())
    assert "off: switch CRISSA_FILE_SKILL" in off and "off: switch CRISSA_FILE_SKILL" not in on
    assert "CRISSA_REVIEW_PDF_EXPORT" in off and "CRISSA_REVIEW_PDF_EXPORT" not in on


def test_needs_the_users_yes_and_unavailable():
    t = can_make.line(TOOLS, env={}, yes=("calculate",))
    assert "needs the User's yes" in t
    assert "not available this turn" in can_make.line([], env={"CRISSA_JOB_QUEUE": "1"}, yes=())


def test_length_cap_and_off_switch():
    assert len(can_make.line(TOOLS + ["write_file"], env={"CRISSA_FILE_SKILL": "1"}, yes=())) <= can_make.CAP + len(can_make.ANSWER)
    assert can_make.line(TOOLS, env={"CRISSA_CAN_MAKE_LINE": "0"}, yes=()) == ""
    assert can_make.on({}) is True


def test_no_dont_lists_and_skills_line_unchanged():
    t = can_make.line(TOOLS, env={}, yes=())
    assert "never" not in t.lower() and "don't" not in t.lower()
    assert skills.listed_line([]) == ""
    assert skills.LINE_HEAD.startswith(" Your skills (written steps")
