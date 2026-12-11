"""B6 step 6: Clean House lists what a brought-in-line set leaves behind, like any other leftover (tmp roots only)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_align_20261210 as A  # noqa: E402
import crissa_clean_house as ch  # noqa: E402
import crissa_item_update as iu  # noqa: E402


def _roots(r):
    return ch.Roots(home=r.home, items=[r.item], models=r.models, install=ROOT)


def _rows(r):
    return {x["id"]: x for x in ch.survey(_roots(r))["rows"]}


def test_a_failed_alignment_leaves_its_built_runner_and_half_files_as_ordinary_leftovers(tmp_path):
    r = A.Rig(tmp_path, models="wrong1", fetch_kw={"fail": "connection reset"})
    assert not iu.align(r.aw)["ok"]
    rows = _rows(r)
    assert rows["version:render-runner:%s" % A.NEW]["removable"] and rows["version:render-runner:%s" % A.NEW]["kind"] == "old-version"
    assert not [x for x in rows if "aligned" in x]                 # nothing was switched, so no earlier file exists
    left = r.models / ".partial" / "diffusion_models"
    left.mkdir(parents=True, exist_ok=True)
    (left / "m1.safetensors").write_bytes(b"half")
    assert _rows(r)["partial:model:diffusion_models/m1.safetensors"]["removable"]


def test_earlier_files_are_listed_in_use_on_trial_and_removable_after(tmp_path):
    r = A.Rig(tmp_path, models="wrong1")
    assert iu.align(r.aw)["ok"]
    rows = _rows(r)
    m = rows["earlier:model:diffusion_models/m1.safetensors.aligned-old"]
    w = rows["earlier:workflow:render-runner:a.json"]
    assert m["in_use"] and not m["removable"] and w["in_use"] and "On trial" in m["why_kept"]
    assert m["title"] == "An earlier model file (diffusion_models/m1.safetensors), kept for Go back"
    assert not any(x["kind"] == "model" and x["id"].endswith(".aligned-old") for x in rows.values())
    assert iu.confirm_trial(r.item)["ok"]
    rows = _rows(r)
    assert rows[m["id"]]["removable"] and rows[w["id"]]["removable"]
    got = ch.remove(_roots(r), [m["id"], w["id"]], confirm=True)
    assert got["removed"] == [m["id"], w["id"]]
    assert not Path(m["path"]).exists() and not Path(w["path"]).exists()
    assert r.m1() == A.M1                                            # the new file is untouched
    back = iu.rollback(r.item)
    assert not back["ok"] and "cannot go back as a whole" in back["why"]


def test_a_workflow_file_in_the_kits_folder_is_never_listed_or_removed(tmp_path):
    r = A.Rig(tmp_path)
    assert iu.align(r.aw)["ok"]
    assert not [x for x in _rows(r).values() if str(r.wf_use) in x["path"]]
