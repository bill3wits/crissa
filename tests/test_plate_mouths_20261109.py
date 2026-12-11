"""The Building plate also shows the mouths build (H night 2026-11-09, "no loader bar"): the pictures were done, 3709 of
3709, and the mouth-patch prefill - the longest build of a first start - had nothing on the glass."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import crissa_build as zb  # noqa: E402
import crissa_wall_key as wk  # noqa: E402


def _built(mouths):
    return {"running": False, "loops_done": True, "loops_total": 4, "loops_built": 4, "mouths": mouths}


def test_the_plate_shows_the_mouths_while_they_build(monkeypatch):
    monkeypatch.delenv("CRISSA_PLATE_MOUTHS", raising=False)
    pv = zb.plate_view(_built({"running": True, "pct": 40, "loops": 7, "loops_done": 2, "done": False, "stopped": ""}))
    assert pv["show"] and pv["title"].startswith("Building Crissa's mouths") and pv["line"] == "2 of 7 loops" and pv["done"] == 0.4
    text = wk.building_text(pv)
    assert "Building Crissa's mouths" in text and "2 of 7 loops" in text and "40%" in text and "timing sharpens" in text


def test_a_count_past_its_total_never_reads_100(monkeypatch):
    """65,296 jobs of 37,632 (173 %) was the real reading at 18 min: the bar follows the loops, and holds under 100."""
    pv = zb.plate_view(_built({"running": True, "pct": 173, "loops": 7, "loops_done": 2, "done": False, "stopped": ""}))
    assert pv["done"] == 0.28 and wk.building_text(pv).count("100%") == 0
    pv = zb.plate_view(_built({"running": True, "pct": 99, "loops": 0, "loops_done": 0}))
    assert pv["done"] == 0.99


def test_it_goes_away_when_done_stopped_or_the_process_is_gone(monkeypatch):
    for m in ({"running": True, "done": True}, {"running": True, "stopped": "budget"}, {"running": False, "pct": 60},
              None, {}):
        assert zb.plate_view(_built(m)) == {"show": False}, m


def test_the_kill_and_the_pictures_first(monkeypatch):
    monkeypatch.setenv("CRISSA_PLATE_MOUTHS", "0")
    assert zb.plate_view(_built({"running": True, "pct": 40, "loops": 7, "loops_done": 2})) == {"show": False}
    monkeypatch.delenv("CRISSA_PLATE_MOUTHS")
    # her pictures still building: that plate, not the mouths
    b = {"running": True, "loops_done": False, "loops_total": 4, "loops_built": 1, "loops_counted": True, "name": "Crissa",
         "mouths": {"running": True, "pct": 40, "loops": 7, "loops_done": 2}}
    pv = zb.plate_view(b)
    assert pv["show"] and "mouths" not in pv and "pictures" in pv["line"]


def test_mouths_view_carries_the_loops(tmp_path, monkeypatch):
    import json
    import os
    monkeypatch.delenv("HOUSE_MOUTH_PATCH_DISK_DIR", raising=False)
    d = tmp_path / "cache" / "mouth-patch" / "p"
    d.mkdir(parents=True)
    (d / "progress.json").write_text(json.dumps({"total": 200, "jobs_done": 50, "done": False, "stopped": "",
                                                 "pid": os.getpid(), "loops": ["a", "b", "c"], "loops_done": ["a"], "at": 1.0}))
    m = zb.build_view(home=tmp_path)["mouths"]
    assert m["loops"] == 3 and m["loops_done"] == 1 and m["running"]
    assert zb.plate_view(dict(zb.build_view(home=tmp_path), running=False, loops_done=True))["line"] == "1 of 3 loops"
