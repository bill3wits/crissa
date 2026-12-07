"""Her window sits against her page while a display call has it open (his words 12-05: 'can we have her align her
display popup to right edge of doc? I have it on max so a right edge should work at any sixze'). Ported from the house
glass (share GLASS-POP-DOC-EDGE-20261205) into the kit's copy, build 26. Pure checks: no window, no X server."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import wall_qt_black as b  # noqa: E402

TREE = '''
     0x3a00003 "Genesis 1": ("127.0.0.1__letter" "Crissa")  1042x1348+0+0  +2329+46
        0x3a00004 (has no name): ()  10x10+0+0  +2329+46
     0x3a00099 "small": ("127.0.0.1__letter" "Crissa")  50x50+0+0  +10+10
'''


def test_the_page_edge_is_read_from_the_page_window_and_ignores_small_helpers():
    assert b.doc_left_from_tree(TREE) == 2329
    assert b.doc_left_from_tree('     0x1 "x": ("127.0.0.1__letter" "Crissa")  50x50+0+0  +7+7') is None
    assert b.doc_left_from_tree("") is None and b.doc_left_from_tree(None) is None


def test_with_no_page_window_or_no_xwininfo_the_kits_letter_formula_is_used():
    assert b.letter_left(3440, 1440) == 2329
    assert b.doc_left_edge(3440, 1440, run=lambda: "") == (2329, "formula")
    def boom():
        raise FileNotFoundError("xwininfo")          # a kit without x11-utils: never an error, the formula
    assert b.doc_left_edge(3440, 1440, run=boom) == (2329, "formula")
    assert b.doc_left_edge(3440, 1440, run=lambda: TREE) == (2329, "window")


def test_the_right_edge_stays_on_the_page_at_every_size():
    W, H, right = 3440, 1440, (2329, 1300)
    for w, h in ((380, 570), (500, 750), (722, 1083), (960, 1440)):
        x, y = b.right_anchored_pos(right, w, h, W, H)
        assert x + w == 2329 or x == 0, (w, h, x)
        assert y + h == 1300 or y == 0, (w, h, y)


def test_the_switch_is_on_by_default_and_off_by_zero():
    assert b.pop_doc_edge_on({}) is True
    assert b.pop_doc_edge_on({"HOUSE_WALL_QT_POP_DOC_EDGE": "0"}) is False


def test_closing_her_opened_render_forgets_the_page_edge():
    src = (ROOT / "lib" / "wall_qt_black.py").read_text()
    body = src[src.index("    def _uniform_close(self):"):src.index("    def _uniform_close(self):") + 400]
    assert "self.panel.right, self.panel.right_by_hand = None, False" in body
    assert "self._doc_edge_tick()" in src
