"""Build 28 (lander 3, item 5): THE HELP POP-UP THAT CLOSES BY ITSELF (the Tk Wall's pop-up watch in lib/crissa_wall_key.py).
The watch reads the active window 0.4 s after the pop-up shows and closes the pop-up when it changes. On a desktop whose focus
reaches the pop-up LATE (XWayland), the first read is the window that was active before; the next read is the pop-up itself,
and the old rule closed the pop-up it was watching, as if a click had gone elsewhere. The pure step now takes the pop-up's own
window as one it may land on."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import crissa_wall_key as K  # noqa: E402


def test_first_look_sets_the_base():
    assert K.popup_watch_step(None, 0x40, 0x99) == (0x40, None)
    assert K.popup_watch_step(None, None, 0x99) == (-1, None)


def test_same_or_unreadable_changes_nothing():
    assert K.popup_watch_step(0x40, 0x40, 0x99) == (0x40, None)
    assert K.popup_watch_step(0x40, None, 0x99) == (0x40, None)
    assert K.popup_watch_step(0x40, 0, 0x99) == (0x40, None)


def test_focus_arriving_late_on_the_popup_itself_does_not_close_it():
    base, why = K.popup_watch_step(0x40, 0x99, 0x99)
    assert why is None and base == 0x99
    # and a click elsewhere afterwards still closes it
    base, why = K.popup_watch_step(base, 0x55, 0x99)
    assert why and "0x99" in why and "0x55" in why


def test_another_window_still_closes_it():
    base, why = K.popup_watch_step(0x40, 0x55, 0x99)
    assert why == "the active window went from 0x40 to 0x55"


def test_unknown_base_names_the_window():
    base, why = K.popup_watch_step(-1, 0x55, 0x99)
    assert why and "0x55" in why
