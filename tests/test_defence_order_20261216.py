"""b30 12-16 (his 14:35 to 14:43, 'fast gives up quicker is all ... the max loops delay in a row flag is all'): lib/defence_order.py,
CRISSA_LADDER_BY_MODE. ONE ladder for both modes: catch-up pause clip -> stitch hold -> size steps -> tiles. The Look up row sets only how many
catch-up pause clips may come in a row: Smooth 3, Fast 1; busy with tasks 1 in either mode. Only pause clips count; on time resets."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import defence_order as D  # noqa: E402

ENV = {}

# (mode, busy, used on this piece, pause clips in a row, size steps left) -> next rung (behind = True)
TABLE = [
    ("smooth", False, (), 0, 2, "pause"),
    ("smooth", False, (), 2, 2, "pause"),
    ("smooth", False, (), 3, 2, "stitch"),                    # the 4th in a row is not a pause clip
    ("smooth", False, ("pause",), 1, 2, "stitch"),
    ("smooth", False, ("pause", "stitch"), 1, 2, "size"),
    ("smooth", False, ("pause", "stitch", "size"), 1, 1, "size"),   # every step
    ("smooth", False, ("pause", "stitch", "size"), 1, 0, "tiles"),
    ("smooth", False, ("stitch",), 3, 0, "tiles"),
    ("smooth", True, (), 0, 2, "pause"),                      # busy: one in a row, the rest of the ladder the same
    ("smooth", True, (), 1, 2, "stitch"),
    ("smooth", True, ("stitch",), 1, 2, "size"),
    ("smooth", True, ("stitch",), 1, 0, "tiles"),
    ("fast", False, (), 0, 2, "pause"),                       # the same ladder ...
    ("fast", False, (), 1, 2, "stitch"),                      # ... it gives up the pause clips sooner
    ("fast", False, ("stitch",), 1, 2, "size"),
    ("fast", False, ("pause", "stitch"), 0, 0, "tiles"),
    ("fast", True, (), 0, 2, "pause"),
    ("fast", True, (), 1, 0, "stitch"),
    ("fast", True, ("stitch",), 1, 0, "tiles"),
]


@pytest.mark.parametrize("mode,busy,used,row,size_left,want", TABLE)
def test_the_table(mode, busy, used, row, size_left, want):
    assert D.next_rung(mode, busy, True, used=used, pauses_in_row=row, size_left=size_left, env=ENV) == want


def test_not_behind_is_no_rung():
    for mode in ("smooth", "fast"):
        for busy in (False, True):
            assert D.next_rung(mode, busy, False, env=ENV) == "none"


def test_the_limits():
    assert [D.pause_max(m, ENV, b) for m in ("smooth", "fast") for b in (False, True)] == [3, 1, 1, 1]
    assert D.ORDER == ("pause", "stitch", "size", "tiles")
    assert D.pause_max("anything else", ENV) == 3                  # unknown = Smooth (today's default)


def test_the_dials():
    env = {"CRISSA_LADDER_SMOOTH_MAX": "2", "CRISSA_LADDER_FAST_MAX": "0", "CRISSA_LADDER_BUSY_MAX": "0"}
    assert D.next_rung("smooth", False, True, pauses_in_row=2, size_left=0, env=env) == "stitch"
    assert D.next_rung("smooth", False, True, pauses_in_row=1, size_left=0, env=env) == "pause"
    assert D.next_rung("fast", False, True, size_left=0, env=env) == "stitch"
    assert D.next_rung("smooth", True, True, size_left=0, env=env) == "stitch"
    assert D.pause_max("smooth", {"CRISSA_LADDER_SMOOTH_MAX": "x"}) == 3
    assert D.pause_max("fast", {"CRISSA_LADDER_BUSY_MAX": "5"}, busy=True) == 1     # busy never allows more than the mode's own


def test_the_row_resets_on_time():
    r = D.PauseRow()
    assert r.note_pause() == 1 and r.note_pause() == 2
    r.on_time()
    assert r.n == 0


def test_switch_default_on():
    assert D.on({}) and not D.on({"CRISSA_LADDER_BY_MODE": "0"})


def test_mode_reader(tmp_path, monkeypatch):
    assert D.mode_now({"HOUSE_WORK_RETURN_RISE": "1"}) == "smooth"
    assert D.mode_now({"HOUSE_WORK_RETURN_RISE": "0"}) == "fast"
    p = tmp_path / "prefs.json"
    p.write_text(json.dumps({"lift": "fast"}))
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(p))
    monkeypatch.setenv("HOUSE_WALL_PREFS", str(tmp_path / "none.json"))
    monkeypatch.delenv("HOUSE_WORK_RETURN_RISE", raising=False)
    import work_return_beat
    monkeypatch.setattr(work_return_beat, "_prefs_paths", lambda: [str(p)])
    assert D.mode_now({}) == "fast"
    p.write_text(json.dumps({"lift": "smooth", "x": 1}))
    assert D.mode_now({}) == "smooth"


def test_jobs_busy(tmp_path):
    d = tmp_path / "jobs"
    d.mkdir()
    assert not D.jobs_busy({}, folder=str(d))
    (d / "job-1.json").write_text(json.dumps({"state": "done"}))
    (d / "job-1.chain.json").write_text(json.dumps({"steps": []}))
    assert not D.jobs_busy({}, folder=str(d))
    (d / "job-2.json").write_text(json.dumps({"state": "running"}))
    assert D.jobs_busy({}, folder=str(d))
    old = time.time() - 4000
    os.utime(d / "job-2.json", (old, old))          # a running file a crash left behind
    assert not D.jobs_busy({}, folder=str(d))
    assert D.jobs_busy({"CRISSA_LADDER_JOB_FRESH_S": "5000"}, folder=str(d))


def test_brain_other():
    assert not D.brain_other(1, {}) and D.brain_other(2, {})
    assert D.brain_other(1, {"CRISSA_LADDER_BRAIN_OTHER_N": "1"})


# ---- house-speak's wiring: the valve's decision passes the limit (scripts/house-speak.py _ladder_limit) ------------------------------------
def _hs():
    sys.path[:0] = [str(Path(__file__).resolve().parent)]
    import test_relief_valve_20261205 as T  # noqa: PLC0415
    return T.hs


def _limit(hs, d, path, mode="smooth", busy=False, monkeypatch=None, vs=None):
    monkeypatch.setattr(D, "mode_now", lambda env=None: mode)
    monkeypatch.setattr(D, "jobs_busy", lambda env=None, now=None, folder=None: busy)
    return hs._ladder_limit(dict(d), vs, path=path, now=1000.0)


HOLD = {"act": "hold", "hold_s": 2.0, "why": "a pause"}


@pytest.mark.parametrize("mode,busy,allowed", [("smooth", False, 3), ("fast", False, 1), ("smooth", True, 1), ("fast", True, 1)])
def test_house_speak_counts_pause_clips_in_a_row(tmp_path, monkeypatch, mode, busy, allowed):
    hs = _hs()
    monkeypatch.delenv("CRISSA_LADDER_BY_MODE", raising=False)
    p = tmp_path / "row.json"
    acts = [_limit(hs, HOLD, p, mode, busy, monkeypatch)["act"] for _ in range(allowed + 2)]
    assert acts == ["hold"] * allowed + ["none", "none"]
    d = _limit(hs, HOLD, p, mode, busy, monkeypatch)
    assert d["skip"] == "ladder_limit" and d["was"] == "hold" and d["pauses_in_row"] == allowed
    # a piece on time resets the row
    assert _limit(hs, {"act": "none", "why": "no need"}, p, mode, busy, monkeypatch)["pauses_in_row"] == 0
    assert _limit(hs, HOLD, p, mode, busy, monkeypatch)["act"] == "hold"


def test_house_speak_tiles_and_limit_skips_keep_the_row(tmp_path, monkeypatch):
    hs = _hs()
    p = tmp_path / "row.json"
    assert _limit(hs, HOLD, p, "fast", False, monkeypatch)["act"] == "hold"
    assert _limit(hs, {"act": "tiles"}, p, "fast", False, monkeypatch)["act"] == "tiles"
    assert _limit(hs, {"act": "none", "skip": "spacing"}, p, "fast", False, monkeypatch)["act"] == "none"
    assert _limit(hs, HOLD, p, "fast", False, monkeypatch)["skip"] == "ladder_limit"


def test_house_speak_brain_serving_another_is_busy(tmp_path, monkeypatch):
    hs = _hs()
    p = tmp_path / "row.json"
    assert _limit(hs, HOLD, p, "smooth", False, monkeypatch, vs={"brain_reqs": 2})["ladder_busy"] is True
    assert _limit(hs, HOLD, p, "smooth", False, monkeypatch, vs={"brain_reqs": 2})["skip"] == "ladder_limit"


def test_house_speak_switch_off_is_as_merged(tmp_path, monkeypatch):
    hs = _hs()
    monkeypatch.setenv("CRISSA_LADDER_BY_MODE", "0")
    p = tmp_path / "row.json"
    assert all(_limit(hs, HOLD, p, "fast", True, monkeypatch)["act"] == "hold" for _ in range(5))
    assert not p.exists()


def test_house_speak_an_old_row_is_a_new_start(tmp_path, monkeypatch):
    hs = _hs()
    p = tmp_path / "row.json"
    p.write_text(json.dumps({"n": 5, "t": 1000.0 - 500}))
    assert _limit(hs, HOLD, p, "fast", False, monkeypatch)["act"] == "hold"
