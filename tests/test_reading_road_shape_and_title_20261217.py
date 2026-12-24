"""(b30 12-17, his live reading 11:14) the reading-source road opens the Reader shape too, and the ear's stray question
mark after 'read from' is no part of the title ('from? The Iliad')."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules" / "ear"))
from crissa_bridge import display_call, reading_source  # noqa: E402


def test_stray_question_mark_after_read_from():
    assert reading_source.named_text("Will you read from? The Iliad, Chapter One.")["title"] == "The Iliad"
    assert reading_source.named_text("Can you read me from? Genesis.")["book"] == "genesis"
    assert reading_source.named_text("Read The Iliad, Chapter One.")["title"] == "The Iliad"


def test_reading_shape_helper(monkeypatch):
    monkeypatch.delenv("CRISSA_PAGE_SHAPES", raising=False)
    monkeypatch.delenv("CRISSA_READING_SHAPE", raising=False)
    assert "shape" not in display_call.reading_shape({"what": "document"})
    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")
    assert display_call.reading_shape({"what": "document"})["shape"] == "reader"
    monkeypatch.setenv("CRISSA_READING_SHAPE", "letter")
    assert display_call.reading_shape({"what": "document"})["shape"] == "letter"


def test_the_reading_source_road_uses_it():
    src = (Path(__file__).resolve().parent.parent / "modules/ear/crissa_bridge/ear_bridge.py").read_text()
    assert 'display_call.reading_shape({"what": "document", "title": doc["title"], "text": doc["text"]})' in src
