"""12-26 (build 31 wave 11, S42). Invented text only; no brain, no port, no rehearsal folder read.
THE PIN: the pair CRISSA_FILL_IN_FORCE_SHOWN + CRISSA_FILL_LATER_EFFECT ships ON (1 / 1): with no environment set the in-force reading is on and the
later-effect mode is "1"; the shipped config says the same; and with CRISSA_FILL_IN_FORCE_SHOWN=0 (the kill value) the kit makes no later-effect ask
and the block, the proof and the fix lines are those of the switch-off kit (the older inert pins set 0 explicitly)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_fix_sources_20261224 as FS  # noqa: E402
import test_later_effect_20261225 as LET  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import in_force_shown as ifs, later_effect as le, review_call  # noqa: E402

SW, LE = LET.SW, LET.LE


def test_with_no_environment_set_the_pair_is_on(monkeypatch):
    monkeypatch.delenv(SW, raising=False)
    monkeypatch.delenv(LE, raising=False)
    assert ifs.on() is True and le.mode() == "1"
    assert ifs.on({}) is True and le.mode({}) == "1"


def test_the_kill_values_still_turn_each_off():
    assert ifs.on({SW: "0"}) is False
    assert le.mode({LE: "0"}) == "0" and le.mode({LE: "report"}) == "report"


def test_the_shipped_values_are_one_and_one():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][SW] == "1" and cfg["env"][LE] == "1"
    assert "26 Dec" in cfg["why"][SW] and "26 Dec" in cfg["why"][LE]


def test_with_the_in_force_switch_at_zero_the_job_makes_no_later_effect_ask(law, monkeypatch):
    calls = []
    monkeypatch.setattr(le, "judge", lambda *a, **k: calls.append(1) or ([], {"calls": 0, "chars": 0, "pairs": 0}))
    monkeypatch.delenv(LE, raising=False)                                          # the later-effect switch as it ships (1)
    monkeypatch.setenv(SW, "0")
    gold = json.loads(RB.GOLDEN.read_text())
    assert json.loads(json.dumps(RB._scenario(law, monkeypatch), sort_keys=True)) == gold
    assert calls == []


def test_with_the_in_force_switch_at_zero_the_block_the_proof_and_the_fix_lines_are_those_of_the_switch_off_kit(home, monkeypatch):
    for q in (LET.Q_AMEND, LET.Q_LETTER, FS.OLD_ONLY):
        rec, draft = LET._rec(home, monkeypatch, q, LET.JUDGED, sw="0", le_mode="0")      # the switch-off kit, both set 0 explicitly
        off = json.dumps(LET._check(home, rec, draft), sort_keys=True, default=str)
        rec, draft = LET._rec(home, monkeypatch, q, LET.JUDGED, sw="0", le_mode="0")
        monkeypatch.delenv(LE, raising=False)                                              # the later-effect switch as it ships
        assert json.dumps(LET._check(home, rec, draft), sort_keys=True, default=str) == off, q
        assert le.admits("a", "1", "b", "2") is True
