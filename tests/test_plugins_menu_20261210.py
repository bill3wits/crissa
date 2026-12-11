"""A10 step 3: the menu's krew_open action. One board = exactly as today; more than one = the action answers with the list
(id, name, url) so a Wall can show a chooser. The Qt menu and the Wall page are NOT changed here."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_home  # noqa: E402
import crissa_krew_button as kb  # noqa: E402
import crissa_menu  # noqa: E402
import crissa_plugins  # noqa: E402

KREW = {"unit": "krew-dashboard.service", "url": "http://127.0.0.1:9129/"}
SAMPLE = {"unit": "sample-dashboard.service", "url": "http://127.0.0.1:9300/"}
ROWS = [{"id": "krew", "name": "Krew", "board": KREW}, {"id": "sample", "name": "Sample Pack", "board": SAMPLE},
        {"id": "docs-only", "name": "Docs", "board": None}]


@pytest.fixture
def M(monkeypatch):
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    monkeypatch.setattr(kb, "on", lambda env=None: True)
    monkeypatch.setattr(crissa_plugins, "installed", lambda home=None: list(ROWS))
    pressed = []
    monkeypatch.setattr(kb, "press", lambda **k: pressed.append(k.get("target")) or {"ok": True, "url": (k.get("target") or KREW)["url"]})
    return pressed


def test_one_board_acts_exactly_as_today(M, monkeypatch):
    monkeypatch.setattr(kb, "boards", lambda tiles=None: [KREW])
    got = crissa_menu.act("krew_open")
    assert got == {"ok": True, "url": KREW["url"]} and M == [None]


def test_two_boards_answer_with_the_list_and_press_nothing(M, monkeypatch):
    monkeypatch.setattr(kb, "boards", lambda tiles=None: [KREW, SAMPLE])
    got = crissa_menu.act("krew_open")
    assert got["ok"] is True and got["choose"] == [
        {"id": "krew", "name": "Krew", "url": KREW["url"]}, {"id": "sample", "name": "Sample Pack", "url": SAMPLE["url"]}]
    assert M == []


def test_choosing_one_by_id_presses_that_board(M, monkeypatch):
    monkeypatch.setattr(kb, "boards", lambda tiles=None: [KREW, SAMPLE])
    got = crissa_menu.act("krew_open", {"board": "sample"})
    assert got["url"] == SAMPLE["url"] and M == [SAMPLE]


def test_an_unknown_id_is_the_list_again(M, monkeypatch):
    monkeypatch.setattr(kb, "boards", lambda tiles=None: [KREW, SAMPLE])
    assert "choose" in crissa_menu.act("krew_open", {"board": "nope"}) and M == []


def test_switch_off_is_as_before(M, monkeypatch):
    monkeypatch.setattr(kb, "on", lambda env=None: False)
    assert crissa_menu.act("krew_open")["ok"] is False
