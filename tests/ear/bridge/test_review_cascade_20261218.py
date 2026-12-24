"""J (12-18): the judge's 4 of 7 FAILED. Three were real (a deal whose documents were never read; the figures came from memory).
The fourth had ONE real untraced input (a fee worked out in her head) and three more flags that were only its CONSEQUENCES: a sum that
uses the result of the failed sum. The flag must say so, so the fix names the root, not the consequence."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call, review_call  # noqa: E402


def _run(args):
    calculate_call.note_asker("bau", True)
    return calculate_call._run_inner("calculate", dict(args))


def test_a_flag_for_the_result_of_a_failed_sum_names_the_sum(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    a1 = {"action": "expr", "expression": "3360000 + 46800"}
    a2 = {"action": "expr", "expression": "3406800 / 2"}
    r1, r2 = _run(a1), _run(a2)
    rec = {"calcs": [{"args": a1, "result": r1}, {"args": a2, "result": r2}],
           "fields": [{"name": "cash_on_cash_t12", "value": "$3.41M"}, {"name": "equity", "value": "3360000"}]}
    units = [{"file": "ts.txt", "place": "line 1", "text": "Equity 3,360,000", "ocr": False}]
    (tmp_path / "d.txt").write_text("x")
    out = review_call.check(rec, tmp_path / "d.txt", units=units)
    text = "\n".join(out["flags"] + out["fixes"])
    assert "46800" in text                                           # the root: a figure in no source
    casc = [f for f in out["flags"] if "3406800" in f]
    assert casc and all("result of calculation 1" in f for f in casc), out["flags"]
    assert any("$3.41M" in f and "result of calculation 1" in f for f in out["flags"]), out["flags"]
    assert any("result of calculation 1" in f for f in out["fixes"])
