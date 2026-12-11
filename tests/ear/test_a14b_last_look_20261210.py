"""A14 part 2, step 3 (build 28): THE LAST LOOK. Measured 12-10 on his Wall (capture 115703, try 1): two frames of his
voice reached the ear, ONE look fired at the first frame on a 0.6 s window and read "That's it.", the episode ended idle
(`held_no_open`), and the same stretch decoded as a whole read "Krisa.". An episode that held a frame and is about to end
idle takes ONE last look over the whole episode (the first frame's lead to the frame after the last speech frame, at most
the lane's longest window) before it is dropped; a cut verdict there cuts as any look does; the `held_no_open` row
records that look's text. Kill: CRISSA_EAR_LAST_LOOK=0 (today's behaviour). Stub frames and a stub recogniser only."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from crissa_ear import drop_log

_sp = importlib.util.spec_from_file_location("_r17_loop_helpers", Path(__file__).parent / "test_round17_barge_20261013.py")
_m = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(_m)
_run_loop, _Probe, _wait = _m._run_loop, _m._Probe, _m._wait
F = 4800                                       # one 0.3 s frame of the stub loop


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_DROP_LOG", "1")
    monkeypatch.setenv("CRISSA_BARGE_WORDS_ONLY", "0")
    monkeypatch.delenv("CRISSA_EAR_LAST_LOOK", raising=False)


def _rows():
    p = drop_log.log_path()
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


LONE = [False, True, False, False, False, False]


def test_the_last_look_reads_the_whole_episode_and_cuts(monkeypatch):
    st = _Probe(["That's it.", "Krisa."], strengths={"That's it.": 0, "Krisa.": 2})
    _run_loop(monkeypatch, speech=LONE, probe=st.p)
    assert st.windows[0] == 2 * F and st.windows[1] == 3 * F        # lead + speech frame, then + the frame after it
    cuts = [b for b in st.told if b["phase"] == "cut"]
    assert len(cuts) == 1 and cuts[0]["text"] == "Krisa."
    assert _wait(lambda: [b for b in st.told if b["phase"] == "end"])       # the bridge hears no turn follows


def test_the_row_records_the_last_looks_text(monkeypatch):
    before = len(_rows())
    st = _Probe(["That's it.", "Nothing much."], strengths={"That's it.": 0, "Nothing much.": 0})
    _run_loop(monkeypatch, speech=LONE, probe=st.p)
    new = [r for r in _rows()[before:] if r["why"] == "held_no_open"]
    assert len(new) == 1 and new[0]["look"] == "Nothing much." and len(st.windows) == 2


def test_one_extra_call_per_dropped_episode(monkeypatch):
    st = _Probe([""] * 10)
    _run_loop(monkeypatch, speech=[False, True, False, False, False, False, True, False, False, False], probe=st.p)
    assert len(st.windows) == 4            # two episodes, a first look and a last look each


def test_the_window_never_passes_the_lanes_longest(monkeypatch):
    from crissa_ear import barge
    st = _Probe([""] * 10)
    _run_loop(monkeypatch, speech=[False, True, False, False, True, False, False, False, False, False], probe=st.p)
    assert max(st.windows) <= int(barge.WINDOW_S * 16000) + 1


def test_kill_switch_gives_today(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_LAST_LOOK", "0")
    before = len(_rows())
    st = _Probe(["That's it.", "Krisa."], strengths={"That's it.": 0, "Krisa.": 2})
    _run_loop(monkeypatch, speech=LONE, probe=st.p)
    assert len(st.windows) == 1 and not [b for b in st.told if b["phase"] == "cut"]
    new = [r for r in _rows()[before:] if r["why"] == "held_no_open"]
    assert len(new) == 1 and new[0]["look"] == "That's it."


def test_an_episode_that_opened_takes_no_last_look(monkeypatch):
    st = _Probe(["Sorry"] + [""] * 40, strengths={"Sorry": 1})
    metas, _ = _run_loop(monkeypatch, speech=[False, True, True, True, False, False, False, False], probe=st.p)
    assert len(metas) == 1 and len(st.windows) == 3          # one look per frame of speech, none added at the end


def test_an_episode_already_cut_is_not_looked_at_again(monkeypatch):
    st = _Probe(["Stop."], strengths={"Stop.": 2})
    _run_loop(monkeypatch, speech=LONE, probe=st.p)
    assert len(st.windows) == 1


def test_not_armed_no_last_look(monkeypatch):
    st = _Probe([""] * 10)
    _run_loop(monkeypatch, speech=LONE, probe=st.p, armed=False)
    assert st.windows == []
