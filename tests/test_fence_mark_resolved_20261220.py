"""20 Dec live fault: 'show me the checked file' read_document('outputs/NAME') (not found by that name; it opened NOTHING) marked the
turn as a private read, so the page that shows the file was refused. A private read is marked on the file REALLY resolved and opened
(CRISSA_FENCE_MARK_RESOLVED, default 1; 0 = the old raw-string rule)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "ear" / "bridge"))
from test_file_skill_fence_20261214 import env, _call, _turn  # noqa: F401,E402
from crissa_bridge import file_skill_call as fs  # noqa: E402

SHOW = {"what": "artifact", "html": "<p>checked</p>"}


def _outputs(env):
    d = env.state / "outputs"
    d.mkdir(exist_ok=True)
    (d / "underwriting-summary-filled-CHECKED.xlsx").write_bytes(b"x")
    (d / "underwriting-summary-filled.csv").write_text("a,b\n1,2\n")
    return d


@pytest.fixture(autouse=True)
def _clean(env):
    fs.new_turn()
    yield
    fs.new_turn()


def test_a_the_live_sequence_allows_the_show(env):
    d = _outputs(env)
    fs.fence_check("read_document", {"path": "outputs/nothere-CHECKED.xlsx"})
    fs.fence_check("list_documents", {"folder": "outputs"})
    assert fs.fence_check("read_document", {"path": str(d / "underwriting-summary-filled-CHECKED.xlsx")}) is None
    assert fs.fence_check("display", SHOW) is None


def test_b_relative_outputs_name_resolves_and_marks_nothing(env):
    _outputs(env)
    out = _call("read_document", path="outputs/underwriting-summary-filled.csv")
    assert "| 1 | 2 |" in out, out
    assert fs.fence_check("display", SHOW) is None


def test_b2_missing_name_answers_with_the_exact_names(env):
    _outputs(env)
    out = _call("read_document", path="outputs/underwriting-summary-filled-CHECKED.csv")
    assert out.startswith("File not found") and "underwriting-summary-filled.csv" in out, out
    assert len(out.splitlines()) == 1


def test_c_a_missing_file_anywhere_marks_nothing(env):
    fs.fence_check("read_document", {"path": str(env.base / "nope.csv")})
    fs.fence_check("read_document", {"path": "nope/nothing.csv"})
    assert fs.fence_check("display", SHOW) is None


def test_d_a_real_private_read_still_pauses_the_show(env):
    assert fs.fence_check("read_document", {"path": str(env.base / "private.csv")}) is None
    assert fs.fence_check("display", SHOW) == fs.FENCE_READ_FIRST


def test_e_outside_call_first_still_refuses_the_private_read(env):
    assert fs.fence_check("display", SHOW) is None
    assert fs.fence_check("read_document", {"path": str(env.base / "private.csv")}) == fs.FENCE_CALL_FIRST


def test_f_kill_switch_restores_the_old_rule(env, monkeypatch):
    monkeypatch.setenv("CRISSA_FENCE_MARK_RESOLVED", "0")
    d = _outputs(env)
    fs.fence_check("read_document", {"path": "outputs/nothere-CHECKED.xlsx"})
    fs.fence_check("read_document", {"path": str(d / "underwriting-summary-filled.csv")})
    assert fs.fence_check("display", SHOW) == fs.FENCE_READ_FIRST


def test_g_a_new_turn_clears_the_mark(env):
    fs.fence_check("read_document", {"path": str(env.base / "private.csv")})
    assert fs.fence_check("display", SHOW) == fs.FENCE_READ_FIRST
    _turn()
    fs.new_turn()
    assert fs.fence_check("display", SHOW) is None
