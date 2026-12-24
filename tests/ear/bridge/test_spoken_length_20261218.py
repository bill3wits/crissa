"""b30 12-18 demo grounding: answers are spoken; a time asked for is a word budget; no time = the verdict first, short."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import own_tools  # noqa: E402


def test_the_line_rides_next_to_the_ask_with_the_document_tools_only(monkeypatch):
    monkeypatch.delenv("CRISSA_SPOKEN_LENGTH", raising=False)
    monkeypatch.delenv("CRISSA_SPOKEN_SLOT", raising=False)
    assert own_tools.SPOKEN_LINE in own_tools.spoken_turn_note(["recall", "read_document", "calculate"])
    assert own_tools.spoken_turn_note(["recall", "display"]) == ""                           # a story or a chat keeps its length
    assert own_tools.SPOKEN_LINE not in own_tools.tools_paragraph(["read_document"])         # once, beside the ask
    monkeypatch.setenv("CRISSA_SPOKEN_SLOT", "system")
    assert own_tools.SPOKEN_LINE in own_tools.tools_paragraph(["recall", "read_document"])
    assert own_tools.spoken_turn_note(["read_document"]) == ""


def test_the_figures_are_the_stated_rate_and_the_line_has_no_ban_list():
    low = own_tools.SPOKEN_LINE.lower()
    assert "160 words a minute" in low and "one minute is 160 words" in low and "thirty seconds 80" in low
    assert "90 words or fewer" in low and "verdict" in low
    assert "never" not in low and "don't" not in low and "do not" not in low and " her " not in low and " she " not in low


def test_switch_off(monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_LENGTH", "0")
    assert own_tools.spoken_turn_note(["read_document"]) == ""
    monkeypatch.setenv("CRISSA_SPOKEN_SLOT", "system")
    assert own_tools.SPOKEN_LINE not in own_tools.tools_paragraph(["read_document"])


def test_the_calculator_line_is_also_said_beside_the_ask(monkeypatch):
    monkeypatch.delenv("CRISSA_CALC_AT_ASK", raising=False)
    assert own_tools.CALC_LINE in own_tools.spoken_turn_note(["read_document", "calculate"])
    assert own_tools.CALC_LINE not in own_tools.spoken_turn_note(["read_document"])        # only where the tool is offered
    assert own_tools.CALC_LINE not in own_tools.spoken_turn_note(["calculate", "display"])  # and where a document job can be
    monkeypatch.setenv("CRISSA_CALC_AT_ASK", "0")
    assert own_tools.CALC_LINE not in own_tools.spoken_turn_note(["read_document", "calculate"])
