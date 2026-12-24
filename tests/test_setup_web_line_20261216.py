"""b30 M6: SearXNG and Firecrawl are not installed by the kit; Setup's This computer summary now says which web tools are set
up, from the bridge's own /health 'web' answer (addresses never shown). Nothing is installed or fetched."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_init as I  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("CRISSA_SETUP_WEB_LINE", raising=False)
    I._WEB_LINE_CACHE.update(at=0.0, text="")


def test_the_four_lines():
    h = lambda s, d: {"ok": True, "web": {"search": s, "deep": d}}
    assert I.web_tools_line(h(True, True)).startswith("Web search and deep page reading on")
    assert "deep page reading not set up" in I.web_tools_line(h(True, False))
    assert "web search not set up" in I.web_tools_line(h(False, True))
    none = I.web_tools_line(h(False, False))
    assert none.startswith("Web search not set up") and "CRISSA_SEARCH_URL" in none and "Configuration" in none


def test_no_address_and_no_her_or_she_in_any_line():
    for line in I.WEB_LINES.values():
        assert "http" not in line and "127.0.0.1" not in line
        words = line.lower().replace("(", " ").replace(")", " ").split()
        assert "her" not in words and "she" not in words


def test_an_older_bridge_or_none_says_nothing(monkeypatch):
    assert I.web_tools_line({"ok": True}) == ""
    monkeypatch.setattr(I.crissa_egress, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("refused")))
    assert I.web_tools_line() == ""


def test_the_switch_off(monkeypatch):
    monkeypatch.setenv("CRISSA_SETUP_WEB_LINE", "0")
    assert I.web_tools_line({"web": {"search": True, "deep": True}}) == ""


def test_it_asks_the_bridge_on_loopback_once_in_five_seconds(monkeypatch):
    import io
    import json
    asked = []

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(url, timeout, what):
        asked.append(url)
        return R(json.dumps({"web": {"search": True, "deep": False}}).encode())
    monkeypatch.setattr(I.crissa_egress, "urlopen", opener)
    assert I.web_tools_line().startswith("Web search on")
    I.web_tools_line()
    assert len(asked) == 1 and asked[0].startswith(I.crissa_ports.url("bridge")) and asked[0].endswith("/health")


def test_this_computers_section_carries_it_when_done(monkeypatch):
    monkeypatch.setattr(I, "web_tools_line", lambda health=None: "Web search not set up: x")
    out = I.one_page_sections({"steps_done": ["machine"], "machine": {"permission": "allow"}})
    assert out["pc"]["web"] == "Web search not set up: x"
    out = I.one_page_sections({"steps_done": [], "machine": {}})
    assert "web" not in out["pc"]


def test_the_page_shows_it_and_the_bridge_reports_it():
    page = (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")
    assert 'if (isDone && st.web) $("op-sum-" + sec.id).textContent += " \\u00b7 " + st.web;' in page
    br = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert '"web": {"search": bool(own_tools.search_url()), "deep": bool(own_tools.deep_url())},' in br
