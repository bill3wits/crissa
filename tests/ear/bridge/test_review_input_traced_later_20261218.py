"""Acceptance (12-18): a calculation made early with a rounded figure the brain carried in its head (552800 / 461049) was flagged
'uses 461049, in no source it read' even when the file's own debt service ($461,049.04) is traced by the mortgage calculation made
LATER, the file's figures all trace, and the early calculation is a scratch sum. An input that the checked calculations of the
same record give is not 'in no source'. A guessed input that NO checked calculation gives still flags (the 14-Dec tests)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_live_run_2_20261214 import rig, _later, _review, DRAFT  # noqa: E402,F401


def _early_calc_with_rounded_input(rig):
    rec = json.loads(rig["path"].read_text())
    rec["calcs"][0] = dict(rec["calcs"][0], args={"action": "expr", "expression": "552800 / 461049", "label": "DSCR"},
                           result="Result: 1.199005 (exact: 1.19900487801)")
    rig["path"].write_text(json.dumps(rec))


def test_an_early_calculation_with_a_figure_a_later_checked_calculation_gives_is_scratch(rig):
    _early_calc_with_rounded_input(rig)
    _later(rig)
    res, d = _review(rig)
    assert d["verdict"] == "CHECKED", d["flags"]


def test_a_guessed_input_no_checked_calculation_gives_still_flags(rig):
    rec = json.loads(rig["path"].read_text())
    rec["calcs"][0] = dict(rec["calcs"][0], args={"action": "expr", "expression": "552800 / 454541", "label": "DSCR"},
                           result="Result: 1.216 (exact: 1.2162)")
    rig["path"].write_text(json.dumps(rec))
    for f in rec["fields"]:
        if f["name"] == "annual_debt_service":
            f["value"] = "$454,541"
    rig["path"].write_text(json.dumps(rec))
    _later(rig)
    res, d = _review(rig)
    assert d["verdict"] == "FAILED" and any("454" in f for f in d["flags"])
