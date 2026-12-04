"""A results page is known by its path or its search key, not by 'search' anywhere in the address (2026-12-03 review of 1.0.23:
/research/ pages kept every link address, and she read them aloud)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import own_tools as O  # noqa: E402


@pytest.mark.parametrize("u", ["https://www.gutenberg.org/ebooks/search/?query=genesis", "https://html.duckduckgo.com/html/?q=bible",
                               "https://en.wikisource.org/wiki/Bible", "https://www.bing.com/search?q=x",
                               "https://yandex.com/search/?text=x", "https://en.wikipedia.org/w/index.php?search=moon",
                               "http://127.0.0.1:8888/search?q=x&format=html", "https://example.com/?s=word"])
def test_results_pages(u):
    assert O._results_page(u)


@pytest.mark.parametrize("u", ["https://example.org/research/paper", "https://www.searchlight.org/history",
                               "https://example.org/a?searchable=1", "https://www.gutenberg.org/ebooks/1342",
                               "https://en.wikipedia.org/wiki/Query_language", "not a url ::"])
def test_plain_pages(u):
    assert not O._results_page(u)
