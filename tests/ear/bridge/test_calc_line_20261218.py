"""b30 12-18 demo rehearsal: the tools paragraph tells her that every worked-out figure comes from calculate first."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import own_tools  # noqa: E402


def test_calculate_line_is_in_the_paragraph_only_with_the_tool():
    with_calc = own_tools.tools_paragraph(["recall", "calculate", "display"])
    assert own_tools.CALC_LINE in with_calc
    assert "comes from calculate" in with_calc
    assert own_tools.CALC_LINE not in own_tools.tools_paragraph(["recall", "display"])


def test_line_states_what_to_do_without_a_ban_list():
    low = own_tools.CALC_LINE.lower()
    assert "calculate" in low and "source figures" in low
    assert "never" not in low and "don't" not in low and "do not" not in low
