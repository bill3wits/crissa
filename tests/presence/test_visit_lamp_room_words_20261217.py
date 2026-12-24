"""b30 12-17: the ROOM's words on the Secure lamp (his ~09:0x: 'Secure' names the physical space; "add 'room' to the Dot feature hover
notes ... so assurance on exports ignoring this state flag"). The label every surface shows + the hover's sentence, with the export
rule only while CRISSA_EXPORT_FRESH_FACE=1 really runs it."""
from __future__ import annotations

import re

from crissa_presence import visit_lamp as VL


def test_the_labels_say_room():
    assert VL.HOVER[VL.SAGE] == "Secure room" and VL.HOVER[VL.AMBER] == "Not a Secure room"
    assert VL.HOVER_HELD == "Secure room · held"


def test_the_export_rule_shows_only_when_it_runs(monkeypatch):
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "report")
    _c, _w, info = VL.project_color(secure=True, cannot_see=False)
    assert info["hover"] == "Secure room" and "speech is free" in info["detail"] and "leaving" not in info["detail"]
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "1")
    _c, _w, info = VL.project_color(secure=True, cannot_see=False)
    assert info["detail"].endswith(VL.EXPORT_NOTE)
    _c, _w, info = VL.project_color(secure=True, cannot_see=False, hold=True)
    assert info["hover"] == "Secure room · held" and info["detail"].startswith(VL.DETAIL_HELD)
    _c, _w, info = VL.project_color(secure=False, cannot_see=False)
    assert info["hover"] == "Not a Secure room" and info["detail"].startswith(VL.DETAIL[VL.AMBER])


def test_no_her_or_she_in_the_room_words():
    for s in [VL.EXPORT_NOTE, VL.DETAIL_HELD, *VL.DETAIL.values(), *VL.HOVER.values(), VL.HOVER_HELD]:
        assert not re.search(r"\b(her|she|hers|herself)\b", s, re.I), s
