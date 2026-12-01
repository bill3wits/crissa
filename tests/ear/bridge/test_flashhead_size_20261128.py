"""11-28 (the User: "make the square follow the window size"): with CRISSA_FLASHHEAD_SIZE_TIERS=1 the bridge picks the
drawn square for a line from her tile's height on the glass when the line starts, and hands it to her speaker as
HOUSE_FLASHHEAD_WANT_SIZE (the service ignores it today). Off = the speaker spawned exactly as before."""
from __future__ import annotations

import json
import os
import time

from crissa_bridge import ear_bridge as B
from crissa_bridge import flashhead_size as F


def _anchors(home, h, age=0.0):
    p = home / F.ANCHORS_FILE
    p.write_text(json.dumps({"pip": [10, 1168, 409, 230], "ft_box": [100, 100, h * 16 / 9, h]}), encoding="utf-8")
    t = time.time() - age
    os.utime(p, (t, t))


def test_the_tiers_on_his_glass():
    rows = F.table(None)
    assert [r["size"] for r in rows] == [448, 384, 320]
    assert F.tier_for(890, rows) == 448, "beside a page today"
    assert F.tier_for(570, rows) == 384, "the opened pop"
    assert F.tier_for(460, rows) == 384, "beside a page, capped at 2x her corner"
    assert F.tier_for(230, rows) == 320, "her corner"
    assert F.tier_for(None, rows) is None and F.tier_for(0, rows) is None and F.tier_for("x", rows) is None


def test_a_home_table_wins_and_a_bad_one_is_ignored(tmp_path):
    (tmp_path / F.TABLE_FILE).write_text(json.dumps({"tiers": [{"min_tile_h": 300, "size": 384},
                                                                {"min_tile_h": 50, "size": 320}]}))
    rows = F.table(tmp_path)
    assert rows[-1]["min_tile_h"] == 0, "every height gets a square"
    assert F.tier_for(890, rows) == 384 and F.tier_for(100, rows) == 320
    (tmp_path / F.TABLE_FILE).write_text(json.dumps({"tiers": [{"min_tile_h": 300, "size": 333}]}))
    assert [r["size"] for r in F.table(tmp_path)] == [448, 384, 320]
    (tmp_path / F.TABLE_FILE).write_text("{not json")
    assert [r["size"] for r in F.table(tmp_path)] == [448, 384, 320]


def test_her_tile_height_from_the_walls_anchor(tmp_path):
    assert F.tile_h(tmp_path) is None, "no Wall"
    _anchors(tmp_path, 460)
    assert F.tile_h(tmp_path) == 460
    _anchors(tmp_path, 460, age=F.STALE_S + 5)
    assert F.tile_h(tmp_path) is None, "a stale Wall is unknown"
    (tmp_path / F.ANCHORS_FILE).write_text(json.dumps({"pip": [1, 2, 3, 4]}))
    assert F.tile_h(tmp_path) is None, "the Wall's switch off: no ft_box"


def test_the_speaker_env(tmp_path):
    _anchors(tmp_path, 890)
    assert F.speak_env(tmp_path, base={}) is None, "off"
    env = F.speak_env(tmp_path, base={F.ON_ENV: "1", "KEEP": "x"})
    assert env == {F.ON_ENV: "1", "KEEP": "x", F.WANT_ENV: "448"}
    _anchors(tmp_path, 230)
    assert F.speak_env(tmp_path, base={F.ON_ENV: "1"})[F.WANT_ENV] == "320"


class _P:
    def __init__(self, *a, **k):
        _P.calls.append((a, k))
        for i, v in enumerate(a[0] if a else []):      # the line's text file: removed, the test leaves nothing in /tmp
            if v == "--text-file":
                try:
                    os.unlink(a[0][i + 1])
                except OSError:
                    pass


def test_the_spawn_off_is_todays_call(monkeypatch, tmp_path):
    _P.calls = []
    monkeypatch.delenv(F.ON_ENV, raising=False)
    monkeypatch.setattr(B.subprocess, "Popen", _P)
    B._spawn_speak("Hello.", "turbo")
    B._spawn_speak("Hello.", "turbo", hold=True)
    assert all("env" not in k for _a, k in _P.calls)


def test_the_spawn_on_carries_the_size_from_the_lines_start(monkeypatch, tmp_path):
    _P.calls = []
    monkeypatch.setenv(F.ON_ENV, "1")
    monkeypatch.setattr(B, "HOME", tmp_path)
    monkeypatch.setattr(B.subprocess, "Popen", _P)
    _anchors(tmp_path, 890)
    B._spawn_speak("Hello.", "turbo")
    _anchors(tmp_path, 230)                    # her tile goes home; the next line, not this one, gets the small square
    B._spawn_speak("Again.", "turbo", hold=True)
    assert [k["env"][F.WANT_ENV] for _a, k in _P.calls] == ["448", "320"]
    (tmp_path / F.ANCHORS_FILE).unlink()
    B._spawn_speak("Unknown.", "turbo")
    assert "env" not in _P.calls[-1][1], "unknown size: spawned as today"
