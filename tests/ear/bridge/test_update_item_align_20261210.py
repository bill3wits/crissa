"""b28 B6: the agent's update_item tool reports and runs the same one-step plan (no new tool)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import test_align_20261210 as A  # noqa: E402
import crissa_item_update as iu  # noqa: E402
from crissa_bridge import update_item_call as U  # noqa: E402


def test_status_says_what_the_one_step_would_do(tmp_path):
    r = A.Rig(tmp_path, models="wrong1")
    U.note_asker("bau", True)
    out = U.run("update_item", {"action": "status"}, item=r.item, aw=r.aw)
    assert ("To bring everything in line, one step: Runner 0.46.2 to 0.46.3 (6 GB). Test engine: 1 file to replace (0 GB). "
            "Workflows: 1 to replace.") in out


def test_update_runs_the_alignment_and_never_says_it_worked_yet(tmp_path):
    r = A.Rig(tmp_path, models="wrong1")
    U.note_asker("bau", True)
    out = U.run("update_item", {"action": "update"}, item=r.item, aw=r.aw, spawn=lambda fn: fn())
    assert r.cur() == A.NEW and r.wf() == A.WF_NEW
    assert "ON TRIAL" in out and "worked" in out
    st = U.run("update_item", {"action": "status"}, item=r.item, aw=r.aw)
    assert "ON TRIAL" in st and "goes back by itself" in st


def test_update_with_only_files_behind_still_runs(tmp_path):
    r = A.Rig(tmp_path, current=A.NEW, models="wrong1")
    U.note_asker("bau", True)
    out = U.run("update_item", {"action": "update"}, item=r.item, aw=r.aw, spawn=lambda fn: fn())
    assert r.m1() == A.M1 and "ON TRIAL" in out


def test_a_guest_never_aligns(tmp_path):
    r = A.Rig(tmp_path, models="wrong1")
    U.note_asker("guest", False)
    out = U.run("update_item", {"action": "update"}, item=r.item, aw=r.aw, spawn=lambda fn: fn())
    assert "only for the person" in out and r.cur() == A.OLD_V


def test_nothing_behind_says_there_is_nothing_to_update(tmp_path):
    r = A.Rig(tmp_path, current=A.NEW, models="right", wf="right")
    U.note_asker("bau", True)
    assert U.run("update_item", {"action": "update"}, item=r.item, aw=r.aw) == \
        "There is no newer tested version, so nothing is updated."
