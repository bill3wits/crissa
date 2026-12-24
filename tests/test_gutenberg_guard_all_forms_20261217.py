"""(b30 12-17) the Gutenberg number guard knows every address form: his 09:14 reading guessed
/cache/epub/13996/pg13996.txt ('The Divine Fire') for Anna Karenina (1399); the guard knew only /ebooks/N."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules" / "ear"))
from crissa_bridge import own_tools as o  # noqa: E402


def test_cache_epub_guess_is_refused(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_GUTENBERG_GUARD_ALL_FORMS", raising=False)
    o._GB_SEEN.clear()
    assert o._fetch("https://www.gutenberg.org/cache/epub/13996/pg13996.txt").startswith("NOT DONE: do not guess")
    o._GB_SEEN.add("1399")
    assert "was not in the search results" in o._fetch("https://www.gutenberg.org/cache/epub/13996/pg13996.txt")
    assert "was not in the search results" in o._fetch("https://www.gutenberg.org/files/13996/13996-0.txt")
    o._GB_SEEN.clear()


def test_switch_off_keeps_old_forms_only(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_GUTENBERG_GUARD_ALL_FORMS", "0")
    monkeypatch.setattr(o, "_public", lambda h: False)          # no network: stop right after the guard
    o._GB_SEEN.clear()
    assert "not on the public internet" in o._fetch("https://www.gutenberg.org/cache/epub/13996/pg13996.txt")
    assert o._fetch("https://www.gutenberg.org/ebooks/135").startswith("NOT DONE: do not guess")
