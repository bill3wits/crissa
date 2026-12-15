"""The work sheet arms itself for a document job (14 Dec, his live run: 'running the tool but dont see it ... I did not ask her
to display': 12 tool calls, an empty step buffer, because the sheet armed only on a phrase). CRISSA_WORK_ON_SCREEN_AUTO
(default 1; 0 = the phrase only, as before). The first local document tool call of the turn arms it, in any round, for the
identified User only; the first step opens the sheet; nothing the brain or the file sees changes."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import test_work_on_screen_20261213 as T  # noqa: E402
import crissa_work_steps as ws  # noqa: E402

NO_PHRASE = "Review the deal package please."


@pytest.fixture(autouse=True)
def _fresh():
    from crissa_bridge import display_call
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    yield
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)


def _run(tmp, monkeypatch, *, on=True, auto="1", **kw):
    sent, buf = [], ws.Buffer()
    orig = T._env

    def env(mp, t, o):
        r = orig(mp, t, o)
        if auto is None:
            mp.delenv("CRISSA_WORK_ON_SCREEN_AUTO", raising=False)
        else:
            mp.setenv("CRISSA_WORK_ON_SCREEN_AUTO", auto)
        return r
    monkeypatch.setattr(T, "_env", env)
    res, out = T.replay(tmp, monkeypatch, on=on, post=T.make_post(sent, buf), asked=NO_PHRASE, **kw)
    return res, sent, buf


def test_the_switch_reads_default_on_and_zero_is_the_phrase_only():
    assert ws.auto_on({"CRISSA_WORK_ON_SCREEN": "1"}) is True
    assert ws.auto_on({"CRISSA_WORK_ON_SCREEN": "1", "CRISSA_WORK_ON_SCREEN_AUTO": "0"}) is False
    assert ws.auto_on({"CRISSA_WORK_ON_SCREEN_AUTO": "1"}) is False          # the mode itself off: nothing
    assert ws.auto_on({}) is False


def test_a_document_job_with_no_phrase_arms_the_sheet_and_the_first_step_is_the_first_tool(tmp_path, monkeypatch):
    res, sent, buf = _run(tmp_path, monkeypatch, auto=None)               # default
    assert len(sent) == len(T.CALLS) == 28
    assert sent[0].get("new_job") is True and sent[0]["step"]["tool"] == T.CALLS[0]["name"]
    assert not any(b.get("new_job") for b in sent[1:])
    assert len(buf) == 28


def test_the_kill_value_is_the_phrase_only_as_before(tmp_path, monkeypatch):
    res, sent, buf = _run(tmp_path, monkeypatch, auto="0")
    assert sent == []


def test_a_guest_or_a_silent_voice_never_arms_it(tmp_path, monkeypatch):
    for level, voice in (("guest", True), ("silent", False), ("bau", False), (None, False)):
        _, sent, _ = _run(tmp_path / ("g%s%s" % (level, voice)), monkeypatch, level=level, voice=voice) if (tmp_path / ("g%s%s" % (level, voice))).mkdir() is None else (None, None, None)
        assert sent == [], (level, voice)


def test_the_mode_off_arms_nothing(tmp_path, monkeypatch):
    _, sent, _ = _run(tmp_path, monkeypatch, on=False)
    assert sent == []


def test_parity_the_brain_and_the_file_see_the_same_with_it_on(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    r_on, sent_on, _ = _run(a, monkeypatch, auto="1")
    r_off, sent_off, _ = _run(b, monkeypatch, auto="0")
    assert sent_on and not sent_off and r_on == r_off


def test_any_round_arms_it_and_a_non_document_call_does_not():
    from crissa_bridge import display_call, local_docs
    local_docs.note_asker("bau", True)
    import os
    os.environ["CRISSA_WORK_ON_SCREEN"] = "1"
    os.environ.pop("CRISSA_WORK_ON_SCREEN_AUTO", None)
    try:
        assert display_call.work_auto([{"name": "skill"}, {"name": "display"}]) is False
        assert not display_call._WOS["armed"]
        assert display_call.work_auto([{"name": "skill"}, {"name": "read_document"}]) is True
        assert display_call._WOS["armed"] and display_call._WOS["new_job"] is True
        assert display_call.work_auto([{"name": "read_document"}]) is False       # already armed: not twice
    finally:
        os.environ.pop("CRISSA_WORK_ON_SCREEN", None)


def test_a_lone_calculate_arms_nothing_but_inside_an_armed_job_it_shows():
    from crissa_bridge import display_call, local_docs
    import os
    local_docs.note_asker("bau", True)
    os.environ["CRISSA_WORK_ON_SCREEN"] = "1"
    os.environ.pop("CRISSA_WORK_ON_SCREEN_AUTO", None)
    try:
        assert display_call.work_auto([{"name": "calculate"}, {"name": "calculate"}]) is False
        assert not display_call._WOS["armed"]
        assert display_call.work_auto([{"name": "list_documents"}]) is True
        assert display_call._WOS["armed"]                                       # then its calculate steps ride the armed job as before
    finally:
        os.environ.pop("CRISSA_WORK_ON_SCREEN", None)
