"""(b30 12-17, his 'bad display or doc') a self-correction in the ask, a search hit that is a dictionary page, and a page's
menus and sign-in lines. Fakes only: no network, no model, no sound."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import own_tools  # noqa: E402

rs = pytest.importorskip("crissa_bridge.reading_source")

HIS = "Chris, will you start to read from Great Expectation? I'm sorry. Start to read from Anna Karenina."

CAMBRIDGE = """<!doctype html><html><head><title>GREAT | English meaning - Cambridge Dictionary</title>
<script>var x=1;</script></head><body>
<header class="site-header"><a>Facebook</a><a>Instagram</a><a>X</a></header>
<div class="cdo-nav"><ul><li>Cambridge Dictionary +Plus</li><li>My profile</li><li>+Plus help</li><li>Log out</li></ul></div>
<div class="login-box"><span>Log in</span> / <span>Sign up</span></div>
<div class="share-bar"><p>Facebook</p><p>Instagram</p><p>X</p></div>
<main><h1>great</h1><p>adjective (BIG)</p><p>Your browser doesn't support HTML5 audio</p>
<p>Add to word list</p><p>Great means very large in size, amount or degree, and this sentence stands for the real definition body.</p>
<p>A great many people came to the meeting that evening, filling every seat in the hall and standing at the back.</p></main>
<footer><p>Cookies and privacy</p></footer></body></html>"""


def test_his_sentence_names_anna_karenina():
    n = rs.named_text(HIS)
    assert n and n["title"] == "Anna Karenina"


def test_a_title_never_runs_across_a_sentence_end():
    assert rs.named_text("Read Great Expectations. Then tell me a joke.")["title"] == "Great Expectations"
    assert rs.named_text("read Genesis, no, read Exodus chapter 2")["book"] == "exodus"
    assert rs.named_text("read No Country for Old Men")["title"] == "No Country for Old Men"


def test_self_correct_off_keeps_today(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_READ_SELF_CORRECT", "0")
    assert rs.named_text(HIS)["title"] != "Anna Karenina"


def test_the_clutter_pass_keeps_only_the_main_text():
    title, text = own_tools._html_text(CAMBRIDGE)
    assert "real definition body" in text and "great many people" in text
    for junk in ("Facebook", "Log in", "Sign up", "Cookies", "Log out", "My profile", "doesn't support", "Add to word list"):
        assert junk not in text, junk
    assert len(text) < 400


def test_main_text_off_is_today(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_WEB_MAIN_TEXT", "0")
    _t, text = own_tools._html_text(CAMBRIDGE)
    assert "doesn't support" in text and "great many people" in text


def test_a_page_without_main_drops_class_clutter_and_repeats():
    html = ("<html><body><div class='top-menu'><p>Home</p></div><div id='cookie-banner'>We use cookies</div>"
            "<div><p>Home</p><p>Home</p><p>Home</p><p>The body of the article is here and it is long enough to be prose, "
            "with several clauses and a full stop.</p></div></body></html>")
    _t, text = own_tools._html_text(html)
    assert "body of the article" in text and "Home" not in text and "cookies" not in text.lower()


def test_a_results_page_keeps_its_links():
    html = "<html><body><nav><a href='/x'>menu</a></nav><ol><li><a href='/ebooks/1399'>Anna Karenina</a></li></ol></body></html>"
    _t, text = own_tools._html_text(html, links=True)
    assert "[/ebooks/1399]" in text


class FakeResp:
    def __init__(self, body, ctype="text/html; charset=utf-8"):
        self.body, self.headers = body.encode(), {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body


def _fake_net(monkeypatch, pages):
    class Op:
        def open(self, req, timeout=0):
            for k, v in pages.items():
                if k in req.full_url:
                    return FakeResp(v)
            raise AssertionError("unexpected fetch " + req.full_url)
    monkeypatch.setattr(own_tools.urllib.request, "build_opener", lambda *a: Op())
    monkeypatch.setattr(own_tools, "_public", lambda h: True)
    monkeypatch.setattr(own_tools, "_permit", lambda *a, **k: None)
    monkeypatch.setattr(own_tools, "_results_page", lambda u: False)
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "http://search.invalid")
    monkeypatch.setattr(own_tools, "web_search", lambda q, n=None, opener=None: "1. Great - https://dictionary.cambridge.org/dictionary/english/great\n")


@pytest.fixture
def search_rig(monkeypatch):
    _fake_net(monkeypatch, {"dictionary.cambridge.org": CAMBRIDGE})
    monkeypatch.setattr(rs, "web_urls", lambda n: [])


def test_a_dictionary_hit_is_never_taken(search_rig):
    n = rs.Named(title="Great Expectation", chapter=None, book="", author="")
    assert rs.step_web(n, time.time() + 30) is None


def test_a_dictionary_hit_is_refused_even_when_the_title_is_one_word(search_rig):
    n = rs.Named(title="Great", chapter=None, book="", author="")
    assert rs.step_web(n, time.time() + 30) is None


def test_a_hit_whose_page_title_holds_the_title_is_taken(monkeypatch):
    page = ("<html><head><title>Anna Karenina by Leo Tolstoy - Full Text</title></head><body><main><h1>Anna Karenina</h1>"
            "<p>Happy families are all alike; every unhappy family is unhappy in its own way, said the opening line.</p>"
            "</main></body></html>")
    _fake_net(monkeypatch, {"texts.example.org": page})
    monkeypatch.setattr(own_tools, "web_search", lambda q, n=None, opener=None: "1. x - https://texts.example.org/ak\n")
    monkeypatch.setattr(rs, "web_urls", lambda n: [])
    d = rs.step_web(rs.Named(title="Anna Karenina", chapter=None, book="", author=""), time.time() + 30)
    assert d and d["ref"] == "https://texts.example.org/ak" and "Happy families" in d["text"]


def test_a_hit_that_mentions_but_is_not_the_title_is_refused(monkeypatch):
    page = "<html><head><title>Russian novels, a list</title></head><body><main><p>%s</p></main></body></html>" % ("Many books. " * 40)
    _fake_net(monkeypatch, {"texts.example.org": page})
    monkeypatch.setattr(own_tools, "web_search", lambda q, n=None, opener=None: "1. x - https://texts.example.org/list\n")
    monkeypatch.setattr(rs, "web_urls", lambda n: [])
    assert rs.step_web(rs.Named(title="Anna Karenina", chapter=None, book="", author=""), time.time() + 30) is None


def test_gutenberg_is_tried_with_a_near_title(monkeypatch):
    seen = []
    search_hit = "<html><body><ol><li><a href='/ebooks/1400'>Great Expectations</a></li></ol></body></html>"
    miss = "<html><body><p>No results.</p></body></html>"

    def fetch(url):
        seen.append(url)
        if "ebooks/search" in url:
            return search_hit if "Expectations" in url else miss
        return "Great Expectations\n\nChapter I. My father's family name being Pirrip, and my Christian name Philip."
    monkeypatch.setattr(own_tools, "_fetch", fetch)
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "")
    monkeypatch.setattr(own_tools, "web_read_doc", lambda url, find="", title="": ("", {"title": title, "text": "Great Expectations body"}))
    d = rs.step_web(rs.Named(title="Great Expectation", chapter=None, book="", author=""), time.time() + 30)
    assert d and d["ref"].endswith("/ebooks/1400")
    assert any("Expectations" in u for u in seen)


def test_the_page_title_reaches_the_doc(monkeypatch):
    _fake_net(monkeypatch, {"dictionary.cambridge.org": CAMBRIDGE})
    fail, doc = own_tools.web_read_doc("https://dictionary.cambridge.org/dictionary/english/great", title="Anything")
    assert doc and "Cambridge" in doc["page_title"] and doc["first_line"]


def test_a_clear_call_says_taking_it_down_never_putting_up(monkeypatch):
    from crissa_bridge import display_call
    c = display_call.Calls()
    c.calls = {0: {"name": "display", "args": '{"what": "clear"}'}}
    assert display_call.is_clear_call(c.partial_arg("display", "what"))
    assert display_call.TAKING_DOWN_LINE == "Taking it down."
    assert not display_call.is_clear_call("sheet")
    monkeypatch.setenv("EAR_BRIDGE_CLEAR_CALL_LINE", "0")
    assert not display_call.is_clear_call("clear")
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text()
    assert src.count("display_call.is_clear_call(") >= 2          # both the brain's line and the title fallback
