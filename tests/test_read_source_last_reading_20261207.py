"""12-07, his test of 26: (a) 'Just read chapter one, testing stuff here.' took the title 'testing stuff here'; (b) 'read it
again' / 'read chapter one' with no book named did not fall back to the conversation's last reading ('Genesis 1').
Plain state, no embeddings. Kill: EAR_BRIDGE_READ_LAST_TITLE=0."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import pytest  # noqa: E402

from crissa_bridge import reading_source as rs  # noqa: E402


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_READ_LAST_TITLE", raising=False)
    rs.LAST.update(named=None, private=False, at=0.0)


def _remember(title="Genesis", chapter=1, book="genesis", private=False):
    rs.LAST.update(named=rs.Named(title=title, chapter=chapter, book=book, author=""), private=private, at=time.time())


@pytest.mark.parametrize("ask", ["Just read chapter one, testing stuff here.", "read chapter one", "read it again",
                                 "Just read it again", "read that again for me", "read the same chapter again"])
def test_an_ask_with_no_book_is_not_a_title(ask):
    assert rs.named_text(ask).get("bare") is True


@pytest.mark.parametrize("ask,title,chapter", [("read Genesis chapter 2", "Genesis", 2),
                                               ("read chapter one of Genesis", "Genesis", 1), ("read Walden", "Walden", None)])
def test_a_named_book_still_wins(ask, title, chapter):
    n = rs.named_text(ask)
    assert not n.get("bare") and (n["title"], n["chapter"]) == (title, chapter)


def test_the_last_reading_fills_the_missing_book():
    _remember()
    n = rs.named_for("Just read chapter one, testing stuff here.")
    assert (n["title"], n["chapter"], n["book"]) == ("Genesis", 1, "genesis") and rs.display_title(n) == "Genesis 1"
    _remember(chapter=3)
    assert rs.named_for("read it again")["chapter"] == 3                 # the same chapter again
    assert rs.named_for("read chapter one")["chapter"] == 1               # his chapter, her book


def test_nothing_remembered_is_nothing_named():
    assert rs.named_for("read it again") is None


def test_an_old_reading_is_not_remembered():
    _remember()
    rs.LAST["at"] = time.time() - rs.LAST_TTL_S - 5
    assert rs.named_for("read it again") is None


def test_a_private_reading_is_never_filled_into_a_public_turn():
    _remember(title="my tax notes", chapter=None, book="", private=True)
    assert rs.named_for("read it again", private=False) is None
    assert rs.named_for("read it again", private=True)["title"] == "my tax notes"


def test_the_switch_keeps_todays_reading(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_READ_LAST_TITLE", "0")
    assert not rs.named_text("read it again").get("bare")                 # today: 'it' is a title
