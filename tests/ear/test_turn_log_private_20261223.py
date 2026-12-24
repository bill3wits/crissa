"""b30 12-23 (review 12-18, ear page section 3): the ear's turn log files are private, and in Office with a document open the looks'
words (ear_facts) are not written. (a) the file is made 0600 and an existing one is tightened at start; a chmod that fails is
logged once and stops nothing. (b) Office + a document open: the looks keep count, times, scores, never `text`
(CRISSA_EAR_FACTS_OFFICE_TEXT, ships on; 0 = as before). Invented lines; no model, sound or network."""
from __future__ import annotations

import json
import os
import stat

import pytest

from crissa_ear import turn_log as TL

FACTS = {"episode": "e1", "heard_from": 1.0, "fired": False,
         "looks": [{"t0": 1.0, "t1": 1.5, "text": "the lease says rent is nine hundred", "why": "her_words", "strength": 0}]}


def _mode(p):
    return stat.S_IMODE(os.stat(p).st_mode)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.delenv("CRISSA_EAR_FACTS_OFFICE_TEXT", raising=False)
    monkeypatch.setattr(TL, "_chmod_logged", False)
    (tmp_path / "state").mkdir()
    return tmp_path / "state"


def _state(home, mode, docs):
    (home / "privacy_mode.json").write_text(json.dumps({"mode": mode, "docs": docs}))


def _rows(p):
    return [json.loads(x) for x in p.read_text().splitlines()]


def test_a_new_file_is_made_0600_even_under_a_loose_umask(tmp_path):
    old = os.umask(0o002)
    try:
        p = tmp_path / "turns.jsonl"
        TL.TurnLog(jsonl=p).append({"text": "hi"})
    finally:
        os.umask(old)
    assert _mode(p) == 0o600


def test_an_existing_loose_file_is_tightened_at_start_and_never_loosened(tmp_path):
    p = tmp_path / "turns.jsonl"
    p.write_text("")
    os.chmod(p, 0o664)
    TL.TurnLog(jsonl=p)
    assert _mode(p) == 0o600
    os.chmod(p, 0o400)
    TL.TurnLog(jsonl=p)
    assert _mode(p) == 0o400


def test_a_failing_chmod_is_logged_once_and_stops_nothing(tmp_path, monkeypatch, caplog):
    p = tmp_path / "turns.jsonl"
    p.write_text("")
    os.chmod(p, 0o664)
    monkeypatch.setattr(TL, "_chmod_logged", False)

    def boom(*a, **k):
        raise PermissionError("no")
    monkeypatch.setattr(TL.os, "chmod", boom)
    with caplog.at_level("WARNING", logger="crissa_ear.turn_log"):
        log = TL.TurnLog(jsonl=p)
        log.append({"text": "one"})
        log.append({"text": "two"})
    assert len([r for r in caplog.records if "0600" in r.getMessage()]) == 1
    assert len(_rows(p)) == 2


def test_home_keeps_the_looks_words(home, tmp_path):
    _state(home, "home", [])
    p = tmp_path / "t.jsonl"
    TL.TurnLog(jsonl=p).append({"text": "x", "ear_facts": FACTS})
    assert _rows(p)[0]["ear_facts"]["looks"][0]["text"].startswith("the lease")


def test_office_with_a_document_open_drops_the_words_and_keeps_the_shape(home, tmp_path):
    _state(home, "office", ["/x/lease.docx"])
    p = tmp_path / "t.jsonl"
    TL.TurnLog(jsonl=p).append({"text": "x", "ear_facts": FACTS})
    lk = _rows(p)[0]["ear_facts"]["looks"][0]
    assert "text" not in lk and lk["t0"] == 1.0 and lk["t1"] == 1.5 and lk["why"] == "her_words" and lk["strength"] == 0
    assert "lease" not in p.read_text()


def test_office_with_no_document_open_is_as_before(home, tmp_path):
    _state(home, "office", [])
    p = tmp_path / "t.jsonl"
    TL.TurnLog(jsonl=p).append({"text": "x", "ear_facts": FACTS})
    assert "text" in _rows(p)[0]["ear_facts"]["looks"][0]


def test_the_switch_at_zero_is_as_before(home, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_FACTS_OFFICE_TEXT", "0")
    _state(home, "office", ["/x/lease.docx"])
    p = tmp_path / "t.jsonl"
    TL.TurnLog(jsonl=p).append({"text": "x", "ear_facts": FACTS})
    assert "text" in _rows(p)[0]["ear_facts"]["looks"][0]


def test_the_privacy_row_off_is_as_before(home, tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_PRIVACY_MODE")
    _state(home, "office", ["/x/lease.docx"])
    p = tmp_path / "t.jsonl"
    TL.TurnLog(jsonl=p).append({"text": "x", "ear_facts": FACTS})
    assert "text" in _rows(p)[0]["ear_facts"]["looks"][0]


def test_the_ring_entry_is_not_changed_by_the_scrub(home, tmp_path):
    _state(home, "office", ["/x/lease.docx"])
    log = TL.TurnLog(jsonl=tmp_path / "t.jsonl")
    log.append({"text": "x", "ear_facts": FACTS})
    assert FACTS["looks"][0]["text"] and "text" in log.list(1)[0]["ear_facts"]["looks"][0]
