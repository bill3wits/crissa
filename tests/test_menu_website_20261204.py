"""Build 25, 2026-12-04 (the User: "relabel that linkout from Store to Website" / "Drop Krew as it also links to CP"):
the Store place says Website and opens https://crissa.ai/; Krew is offered only with a page of its own. One test per copy:
the player's view, the Tk key's places row, the browser Wall page, the Wall page's own key. Kill CRISSA_MENU_WEBSITE=0."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import crissa_home as H  # noqa: E402
import crissa_menu as M  # noqa: E402
import crissa_wall_key as K  # noqa: E402


def test_the_view_says_website_and_opens_the_site(monkeypatch):
    monkeypatch.delenv("CRISSA_MENU_WEBSITE", raising=False)
    monkeypatch.delenv("CRISSA_COMPOSER_URL", raising=False)
    monkeypatch.setattr(H, "composer_url", lambda env=None, paths=None: H.COMPOSER_STORE + "/store/")
    got = M.composer_place("http://127.0.0.1:8100")
    assert got == {"url": "https://crissa.ai/", "label": "Website"}
    monkeypatch.setenv("CRISSA_MENU_WEBSITE", "0")
    got = M.composer_place("http://127.0.0.1:8100")
    assert got["label"] == "Store" and got["url"].startswith("https://store.zoeyos.dev/store/?from=")


def test_the_view_hides_krew_without_a_page_of_its_own(monkeypatch):
    monkeypatch.delenv("CRISSA_MENU_WEBSITE", raising=False)
    monkeypatch.setattr(M, "krew_board_url", lambda: "")
    panel = "http://127.0.0.1:8097/"
    assert M.krew_view(panel, {"unavailable": []})["hide"] is True              # opens the panel
    assert M.krew_view("", {"unavailable": []})["hide"] is True                 # no address
    assert M.krew_view(panel, {"unavailable": [{"id": "krew", "why": "x"}]})["hide"] is True
    monkeypatch.setattr(M, "krew_board_url", lambda: panel)
    assert M.krew_view(panel, {"unavailable": []})["hide"] is True              # the panel's own address
    monkeypatch.setattr(M, "krew_board_url", lambda: "http://127.0.0.1:9129/")
    assert M.krew_view(panel, {"unavailable": []}) == {"label": "Krew", "url": "http://127.0.0.1:9129/", "why": ""}
    monkeypatch.setenv("CRISSA_MENU_WEBSITE", "0")
    assert "hide" not in M.krew_view(panel, {"unavailable": []})


def test_the_tk_key_row_follows_the_view():
    view = {"composer": {"url": "https://crissa.ai/", "label": "Website"}, "panel": {"url": "http://p/", "label": "Control Panel"},
            "krew": {"label": "Krew", "url": "http://p/", "why": "", "hide": True}}
    assert K.place_items(view) == [("Website", "composer", True), ("Control Panel", "panel", True)]
    view["krew"] = {"label": "Krew", "url": "http://k/", "why": ""}
    assert [r[1] for r in K.place_items(view)] == ["composer", "panel", "krew"]


def test_the_browser_wall_page_skips_a_hidden_krew():
    src = (ROOT / "display" / "crissa-wall.html").read_text(encoding="utf-8")
    assert "if (!kw.hide) places.appendChild(kkey);" in src
    assert 'cp0.label || "Composer"' in src                     # the label is the view's, so it reads Website


def test_the_wall_pages_own_key_says_website(monkeypatch):
    src = (ROOT / "scripts" / "voiceonly-home-server.py").read_text(encoding="utf-8")
    assert 'return "Website", "Website' in src and "crissa_home.website_on()" in src
    monkeypatch.delenv("CRISSA_MENU_WEBSITE", raising=False)
    assert H.website_on() is True
    monkeypatch.setenv("CRISSA_MENU_WEBSITE", "0")
    assert H.website_on() is False
