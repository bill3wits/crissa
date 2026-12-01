"""The pack Wall's Krew key opens krew's dashboard when the add-on names one (the User 2026-11-16), else the panel."""
from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "lib" / "house_wall_ascii.py").read_text(encoding="utf-8")


def _fn():
    body = "def krew_key_board_url" + SRC.split("def krew_key_board_url")[1].split("\ndef open_url")[0]
    ns = {"os": __import__("os")}
    exec(body, ns)
    return ns["krew_key_board_url"]


def _fake(monkeypatch, tiles):
    a = types.SimpleNamespace(view=lambda cfg, regs: {"tiles": tiles})
    c = types.SimpleNamespace(load=lambda: {})
    monkeypatch.setitem(sys.modules, "crissa_panel_addons", a)
    monkeypatch.setitem(sys.modules, "crissa_panel_conf", c)


def test_addon_dashboard_tile_gives_the_board(monkeypatch):
    _fake(monkeypatch, [{"unit": "krew-dashboard.service", "href": "http://127.0.0.1:9129/"}])
    assert _fn()() == "http://127.0.0.1:9129/"            # no framework word in a shipped file: the tile's own board_path adds to it
    _fake(monkeypatch, [{"unit": "krew-dashboard.service", "href": "http://127.0.0.1:9129/", "board_path": "board"}])
    assert _fn()() == "http://127.0.0.1:9129/board"


def test_no_addon_means_the_panel(monkeypatch):
    _fake(monkeypatch, [])
    assert _fn()() == ""


def test_kill_switch(monkeypatch):
    _fake(monkeypatch, [{"unit": "krew-dashboard.service", "href": "http://127.0.0.1:9129/"}])
    monkeypatch.setenv("HOUSE_WALL_KREW_KEY_BOARD", "0")
    assert _fn()() == ""


def test_rail_key_uses_it_for_krew_only():
    assert 'if name == "krew":' in SRC and "url = krew_key_board_url() or url" in SRC
