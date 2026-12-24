"""12-23 (b30): an inline page the agent writes may be shown after a private read ONLY when it has no way out
(CRISSA_OWN_PAGE_AFTER_PRIVATE_READ: report = today's refusal + a log row | 1 = acts | 0 = off). Every other outbound tool and every
other kind of display stays refused in every mode."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_file_skill_fence_20261214 import env, _call  # noqa: F401,E402
from crissa_bridge import file_skill_call as fs  # noqa: E402

PLAIN = "<h1>Rent roll</h1><table><tr><td>1000</td></tr></table>"
CHART = ("<canvas id=c></canvas><script>var d=[3,5,8];var x=document.getElementById('c').getContext('2d');"
         "d.forEach(function(v,i){x.fillRect(i*20,0,10,v*5);}); // draw the bars\n</script>"
         "<svg xmlns=\"http://www.w3.org/2000/svg\"><a href=\"#top\">top</a></svg>")


@pytest.fixture(autouse=True)
def _clean(env):
    fs.new_turn()
    yield
    fs.new_turn()


def _read(env):
    assert "Jane" in _call("read_document", path=str(env.base / "private.csv"))


def _rows(env):
    p = env.state / "logs" / "own-page-fence.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_a_red_case_today_the_page_is_refused_after_a_private_read(env):
    env.monkeypatch.delenv(fs.OWN_PAGE_ENV, raising=False)
    _read(env)
    assert fs.fence_check("display", {"what": "artifact", "html": PLAIN}) == fs.FENCE_READ_FIRST


def test_b_report_mode_refuses_and_the_row_says_would_allow(env):
    _read(env)
    out = _call("display", what="artifact", html=PLAIN)
    assert out == fs.FENCE_READ_FIRST
    r = _rows(env)
    assert len(r) == 1 and r[0]["event"] == "own_page_fence" and r[0]["would"] == "allow" and r[0]["chars"] == len(PLAIN)
    assert r[0]["act"] == "report"


def test_b2_report_mode_row_says_would_refuse_for_a_leaky_page(env):
    _read(env)
    assert fs.fence_check("display", {"what": "artifact", "html": '<img src="https://e.com/a.png">'}) == fs.FENCE_READ_FIRST
    assert _rows(env)[0]["would"] == "refuse"


@pytest.mark.parametrize("html", [PLAIN, CHART])
def test_c_mode_1_shows_a_plain_page_and_an_inline_chart(env, html):
    env.monkeypatch.setenv(fs.OWN_PAGE_ENV, "1")
    _read(env)
    assert fs.fence_check("display", {"what": "artifact", "html": html}) is None
    r = _rows(env)
    assert r and r[-1]["would"] == "allow" and r[-1]["act"] == "allowed"


def test_c2_mode_1_through_the_display_tool_the_page_is_not_paused(env):
    env.monkeypatch.setenv(fs.OWN_PAGE_ENV, "1")
    _read(env)
    out = _call("display", what="artifact", html=PLAIN)
    assert out != fs.FENCE_READ_FIRST and "outside tools are paused" not in out, out


WAYS = {
    "src_capitals": ('<img SRC="HTTP://e.com/a.png">', "src"),
    "entity": ('<img src="&#104;ttp://e.com/a.png">', "src"),
    "split_by_whitespace": ('<img src="ht\ntp://e.com/a.png">', "src"),
    "net_path": ('<a href="//e.com/x">go</a>', "//host"),
    "style_attribute_url": ('<div style="background:url(https://e.com/a.png)">x</div>', "style"),
    "link_tag": ('<link rel="stylesheet" href="a.css">', "<link>"),
    "meta_refresh": ('<meta http-equiv="Refresh" content="0">', "meta refresh"),
    "base_tag": ('<base href="a/">', "<base>"),
    "iframe": ("<iframe></iframe>", "<iframe>"),
    "object": ("<object></object>", "<object>"),
    "embed": ("<embed>", "<embed>"),
    "form_action": ('<form action="https://e.com/p"><input></form>', "action"),
    "script_fetch": ("<script>fetch('/x?d='+1)</script>", "fetch("),
    "script_beacon": ("<script>navigator.sendBeacon('x')</script>", "sendbeacon"),
    "script_address": ("<script>var u='https://e.com/';</script>", "outside address"),
    "style_import": ("<style>@import 'a.css';</style>", "@import"),
    "style_url_outside": ("<style>p{background:url(//e.com/a.png)}</style>", "//host"),
    "handler_fetch": ('<button onclick="fetch(1)">x</button>', "fetch("),
    "mailto_link": ('<a href="mailto:a@b.c">x</a>', "scheme"),
}


@pytest.mark.parametrize("key", sorted(WAYS))
def test_d_each_way_out_is_refused_in_mode_1_with_its_why(env, key):
    html, word = WAYS[key]
    ok, why = fs.page_has_no_way_out(html)
    assert ok is False and word in why, why
    env.monkeypatch.setenv(fs.OWN_PAGE_ENV, "1")
    _read(env)
    assert fs.fence_check("display", {"what": "artifact", "html": html}) == fs.FENCE_READ_FIRST
    r = _rows(env)[-1]
    assert r["would"] == "refuse" and r["act"] == "refused" and word in r["why"]


def test_e_an_unparsable_or_huge_or_missing_page_is_a_way_out(env, monkeypatch):
    import html.parser as hp
    monkeypatch.setattr(hp.HTMLParser, "feed", lambda self, d: (_ for _ in ()).throw(ValueError("bad")))
    ok, why = fs.page_has_no_way_out("<p>x</p>")
    assert ok is False and "could not be parsed" in why
    monkeypatch.undo()
    assert fs.page_has_no_way_out("<p>" + "x" * (2 * 1024 * 1024 + 1))[1] == "the page is over 2 MB"
    assert fs.page_has_no_way_out(None)[0] is False


def test_f_mode_0_is_today_and_writes_no_row(env):
    env.monkeypatch.setenv(fs.OWN_PAGE_ENV, "0")
    _read(env)
    assert fs.fence_check("display", {"what": "artifact", "html": PLAIN}) == fs.FENCE_READ_FIRST
    assert _rows(env) == []


@pytest.mark.parametrize("mode", ["report", "1", "0"])
def test_g_other_display_kinds_and_tools_stay_refused_in_every_mode(env, mode):
    env.monkeypatch.setenv(fs.OWN_PAGE_ENV, mode)
    _read(env)
    assert fs.fence_check("display", {"what": "page", "url": "https://e.com/"}) == fs.FENCE_READ_FIRST
    assert fs.fence_check("display", {"what": "lookup", "query": "rent"}) == fs.FENCE_READ_FIRST
    assert fs.fence_check("web_search", {"query": "rent"}) == fs.FENCE_READ_FIRST
    assert fs.fence_check("web_read", {"url": "https://e.com/"}) == fs.FENCE_READ_FIRST
    assert env.ran == []
    assert all(r["event"] == "own_page_fence" for r in _rows(env)) and not _rows(env)


def test_h_no_private_read_means_no_row_and_no_change(env):
    env.monkeypatch.setenv(fs.OWN_PAGE_ENV, "1")
    assert fs.fence_check("display", {"what": "artifact", "html": PLAIN}) is None
    assert _rows(env) == []


def test_i_with_the_privacy_row_on_the_fence_lane_does_not_pause_a_clean_page_in_mode_1(env):
    env.monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    env.monkeypatch.setenv(fs.OWN_PAGE_ENV, "1")
    _read(env)
    out = _call("display", what="artifact", html=PLAIN)
    assert "outside tools are paused" not in out, out
    leaky = _call("display", what="artifact", html='<img src="https://e.com/a.png">')
    assert leaky == fs.FENCE_READ_FIRST


def test_j_with_the_privacy_row_on_report_mode_still_pauses_the_page(env):
    env.monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    _read(env)
    assert _call("display", what="artifact", html=PLAIN) == fs.FENCE_READ_FIRST
