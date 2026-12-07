"""12-07, his words: "could you align the box with the closed Oracle icon? Same length as each other and stack them neatly when Oracle closes".
Pure-function tests of the say box's alignment with the folded camera bar (HOUSE_WALL_QT_SAY_ALIGN_PIP)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

import wall_qt_say as S  # noqa: E402

BAR = {"pip_fold": (10, 1351, 561, 1384)}
OPEN = {"pip_fold": (264, 1075, 308, 1108)}
RECT = (10, 1313, 420, 47)


def test_folded_takes_bar_left_width_and_stands_above_with_gap():
    x, y, w, h = S.align_pip(RECT, BAR, env={})
    assert (x, w, h) == (10, 551, 47)
    assert y + h == 1351 - S.ALIGN_GAP
    assert y + h < 1351          # never over the bar


def test_open_tile_is_todays_placement():
    assert S.align_pip(RECT, OPEN, env={}) == RECT
    assert S.align_pip(RECT, {}, env={}) == RECT
    assert S.align_pip(RECT, None, env={}) == RECT


def test_switch_off_is_todays_placement():
    for v in ("0", "off", "false", "no"):
        assert S.align_pip(RECT, BAR, env={"HOUSE_WALL_QT_SAY_ALIGN_PIP": v}) == RECT


def test_icon_keeps_its_width_but_lifts():
    x, y, w, h = S.align_pip((10, 1320, 40, 40), BAR, widen=False, env={})
    assert (x, w) == (10, 40) and y + h == 1351 - S.ALIGN_GAP


def test_bad_box_is_ignored():
    assert S.align_pip(RECT, {"pip_fold": ("a", 1)}, env={}) == RECT
