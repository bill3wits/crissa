"""12-07, record test of 26 (show-read): "Please read from Genesis and put it on the screen for me." was read as the title
"Genesis and put it", nothing was found and nothing was read. The ask to show it is never part of the title."""
import pytest

from crissa_bridge import reading_source as r


@pytest.mark.parametrize("ask,title,chapter", [
    ("Please read from Genesis and put it on the screen for me.", "Genesis", None),
    ("Read me Genesis chapter one and put it on the screen.", "Genesis", 1),
    ("Can you read from Genesis one and show it on the wall when you do?", "Genesis", 1),
])
def test_the_ask_to_show_is_no_part_of_the_title(ask, title, chapter):
    n = r.named_text(ask)
    assert (n["title"], n["chapter"]) == (title, chapter), n


def test_a_title_with_and_in_it_is_left_whole():
    assert r.named_text("read Pride and Prejudice")["title"] == "Pride and Prejudice"
    assert r.named_text("read War and Peace and put it on the screen")["title"] == "War and Peace"
