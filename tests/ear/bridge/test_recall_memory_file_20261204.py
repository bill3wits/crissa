"""A fact saved by remember is reachable by recall at once, even when the knowledge lane has not re-read memory yet
(demo cases 12-04: remember-cold 0 of 5). Switch CRISSA_RECALL_MEMORY_FILE."""
from __future__ import annotations

import json

from crissa_bridge import own_tools as O


def _setup(monkeypatch, tmp_path, lane):
    monkeypatch.setattr(O, "MEMORIES", tmp_path / "memories.jsonl")
    monkeypatch.setattr(O, "recall_lane", lambda q, opener=None: lane)
    O.MEMORIES.write_text(json.dumps({"at": 1, "day": "2026-12-04", "note": "The User's parking spot is number 54."}) + "\n")


def test_off_lane_answer_is_returned_as_before(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, "found nothing for: parking spot number")
    monkeypatch.delenv(O.MEM_FILE_ENV, raising=False)
    assert O.recall("parking spot number") == "found nothing for: parking spot number"


def test_on_saved_note_is_added_to_the_lane_answer(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, "found nothing for: parking spot number")
    monkeypatch.setenv(O.MEM_FILE_ENV, "1")
    out = O.recall("parking spot number")
    assert "number 54" in out


def test_on_unrelated_query_adds_nothing(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, "found: lease text")
    monkeypatch.setenv(O.MEM_FILE_ENV, "1")
    assert O.recall("monthly rent") == "found: lease text"
