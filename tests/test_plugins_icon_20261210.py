"""A10 step 2: the icon's press starts EVERY installed plug-in's board (R3), each through the refused() guard, each failure
one line, none blocking; a board that already answers is not started twice; board() still answers the first one."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_krew_button as kb  # noqa: E402

KREW = {"unit": "krew-dashboard.service", "href": "http://127.0.0.1:9129/"}
SAMPLE = {"unit": "sample-dashboard.service", "href": "http://127.0.0.1:9300/"}
THIRD = {"unit": "third-dashboard.service", "href": "http://127.0.0.1:9301/"}
BAD = {"unit": "sample-gateway-dashboard.service", "href": "http://127.0.0.1:9302/"}


class Box:
    def __init__(self, up=(), fail=()):
        self.started, self.up, self.fail = [], set(up), set(fail)

    def probe(self, url):
        return url in self.up

    def start(self, unit):
        self.started.append(unit)
        if unit in self.fail:
            raise RuntimeError("boom")
        self.up.add({KREW["unit"]: KREW["href"], SAMPLE["unit"]: SAMPLE["href"], THIRD["unit"]: THIRD["href"]}[unit])
        return True, ""


def _go(tiles, box):
    return kb.icon_start({}, tiles=tiles, probe=box.probe, start=box.start, sleep=lambda s: None, wait_s=1)


def test_boards_lists_all_and_board_is_the_first():
    tiles = [KREW, SAMPLE, {"unit": "x.service"}, THIRD]
    assert [b["unit"] for b in kb.boards(tiles)] == ["krew-dashboard.service", "sample-dashboard.service", "third-dashboard.service"]
    assert kb.board(tiles) == {"unit": "krew-dashboard.service", "url": "http://127.0.0.1:9129/"}
    assert kb.boards([]) == []


def test_every_board_is_started_once():
    b = Box()
    line = _go([KREW, SAMPLE, THIRD], b)
    assert b.started == ["krew-dashboard.service", "sample-dashboard.service", "third-dashboard.service"]
    assert "the Krew board started" in line and "the Sample board started" in line
    b.started.clear()
    assert _go([KREW, SAMPLE, THIRD], b) == "" and b.started == []


def test_a_board_already_answering_is_not_started():
    b = Box(up={SAMPLE["href"]})
    _go([KREW, SAMPLE], b)
    assert b.started == ["krew-dashboard.service"]


def test_one_failure_is_one_line_and_the_others_still_start():
    b = Box(fail={"krew-dashboard.service"})
    line = _go([KREW, SAMPLE], b)
    assert b.started == ["krew-dashboard.service", "sample-dashboard.service"]
    assert "the Krew board: RuntimeError" in line and "the Sample board started" in line


def test_a_refused_unit_is_never_started_among_others():
    b = Box()
    line = _go([BAD, SAMPLE], b)
    assert b.started == ["sample-dashboard.service"]
    assert "never starts that" in line


def test_the_single_krew_line_is_unchanged():
    assert _go([KREW], Box()) == "the Krew board started"
