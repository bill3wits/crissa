"""b31 12-28: the set-aside of a fill's own earlier pair can always come back. A tmp folder, no brain, no network."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import template_fill as TF  # noqa: E402


def _pair(d: Path, stem: str):
    a, b = d / (stem + "-DRAFT.xlsx"), d / (stem + "-DRAFT.review.json")
    a.write_bytes(b"draft " + stem.encode())
    b.write_text("record " + stem)
    return a, b


def test_a_stop_in_the_middle_of_the_write_puts_the_pair_back(tmp_path, monkeypatch):
    a, b = _pair(tmp_path, "one")

    def mid(name, args, **k):
        TF._drop_pair(tmp_path, a)
        assert not a.exists()
        raise KeyboardInterrupt()                                   # not an Exception: the settle still happens
    monkeypatch.setattr(TF, "_run_inner", mid)
    with pytest.raises(KeyboardInterrupt):
        TF.run("fill_template", {})
    assert a.read_bytes() == b"draft one" and b.read_text() == "record one" and not list(tmp_path.glob(".*.replaced"))


def test_a_write_that_went_through_removes_the_set_aside(tmp_path, monkeypatch):
    a, b = _pair(tmp_path, "one")

    def ok(name, args, **k):
        TF._drop_pair(tmp_path, a)
        TF._CALL.wrote = True
        return "done"
    monkeypatch.setattr(TF, "_run_inner", ok)
    TF.run("fill_template", {})
    assert not a.exists() and not list(tmp_path.glob(".*.replaced"))


def test_a_kill_is_healed_at_the_next_touch_and_a_live_real_file_is_left_alone(tmp_path):
    a, b = _pair(tmp_path, "one")
    c, d = _pair(tmp_path, "two")
    import os
    os.replace(a, tmp_path / (".one-DRAFT.xlsx.replaced"))           # a kill left the aside, the real file is gone: fresh process state
    os.replace(b, tmp_path / (".one-DRAFT.review.json.replaced"))
    os.replace(c, tmp_path / (".two-DRAFT.xlsx.replaced"))
    c.write_bytes(b"the person's own")                                 # the real file exists: the aside is left for the person
    back = TF.heal_asides(tmp_path)
    assert sorted(back) == ["one-DRAFT.review.json", "one-DRAFT.xlsx"] and a.read_bytes() == b"draft one" and b.read_text() == "record one"
    assert c.read_bytes() == b"the person's own" and (tmp_path / ".two-DRAFT.xlsx.replaced").is_file()


def test_two_fills_interleaved_do_not_touch_each_others_set_aside(tmp_path):
    a, _ = _pair(tmp_path, "one")
    c, _ = _pair(tmp_path, "two")
    seen = {}
    go, done = threading.Event(), threading.Event()

    def other():
        TF._CALL.stash = []
        TF._drop_pair(tmp_path, c)                                     # in flight: its real file is gone on purpose
        go.set()
        done.wait(5)
        seen["other"] = list(TF._stash())
        TF._settle_stash(True)
    t = threading.Thread(target=other)
    t.start()
    go.wait(5)
    TF._CALL.stash = []
    assert TF.heal_asides(tmp_path) == []                              # the other call's set-aside is not put back under it
    TF._drop_pair(tmp_path, a)
    TF._settle_stash(False)                                            # this call fails: only its own comes back
    assert a.read_bytes() == b"draft one" and not c.exists()
    done.set()
    t.join()
    assert len(seen["other"]) == 2 and not list(tmp_path.glob(".*.replaced")) and not c.exists()


def test_at_the_shipped_value_a_fill_scans_and_renames_nothing(monkeypatch):
    """(foreman 12-28) at CRISSA_JOB_OPEN_LOOP = 0 an ordinary fill never looks for set-aside files: the call sits behind the switch."""
    import inspect
    src = inspect.getsource(TF)
    i = src.index("heal_asides(out_root)")
    assert "CRISSA_JOB_OPEN_LOOP" in src[i - 260:i]
