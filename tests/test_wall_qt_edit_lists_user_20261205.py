"""(i) 12-05, his words: "Edit names should offer User also not only guests. Makes no sense I had to Add me to edit me.
Edit should get me to my edit". The glass's Edit list draws the User first (the kit's guests.user) and his row goes to
the same screen as Add > It's me (MenuHost._who_me). Drawn on a stand-in host: no window, no Qt event loop."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
m = pytest.importorskip("wall_qt_menu")


def _host(view):
    drawn, went = [], []
    h = SimpleNamespace(view=view, page="", lay=SimpleNamespace(addStretch=lambda *a: None))
    h._keys = lambda on: None
    h._clear = lambda: drawn.clear()
    h._label = lambda text, emph=False: drawn.append(("label", text))
    h._row = lambda text, fn: drawn.append(("row", text, fn))
    h._finish = lambda: None
    h._who_me = lambda: went.append("me")
    h._show_one_guest = lambda r: went.append(r["person_id"])
    h._show_main = lambda: went.append("main")
    return h, drawn, went


GUESTS = {"label": "Edit guest list", "ok": True, "list": [{"person_id": "ann", "display": "Ann", "voice": 1, "face": 2}],
          "access": {}, "user": {"person_id": "sam", "display": "Sam", "label": "Sam (you)"}}


def test_the_user_is_the_first_row_and_goes_to_his_own_edit():
    h, drawn, went = _host({"guests": GUESTS, "voice_id": {"label": "Voice ID", "who": {"me": {"label": "It's me"}}}})
    m.MenuHost._show_guests(h)
    rows = [d for d in drawn if d[0] == "row"]
    assert [r[1] for r in rows] == ["Sam (you)", "Ann", "Back"]
    rows[0][2]()
    assert went == ["me"]


def test_no_user_row_without_the_kit_naming_him_or_without_voice_id():
    for view in ({"guests": dict(GUESTS, user={}), "voice_id": {"label": "Voice ID"}}, {"guests": GUESTS}):
        h, drawn, _ = _host(view)
        m.MenuHost._show_guests(h)
        assert [d[1] for d in drawn if d[0] == "row"] == ["Ann", "Back"]
