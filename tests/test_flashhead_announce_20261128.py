"""(e4 2026-11-28, contract rows 6-9; the 10:14 fault: a queued piece's line was never held by the slot and her tiles painted
it) A LINE EXISTS WHEN IT IS ANNOUNCED. HOUSE_FLASHHEAD_ANNOUNCE=1: house-speak announces each piece by name and t0 on the
player's POST /v1/flashhead/announce; the slot opens it from the announcement (at once when nothing is open, else at its own t0
once the line in hand has stopped sounding), its rows only add sound, and no row rule or empty sheet closes it before its end.
Off = today. Model-free: the slot without a service, a fake clock."""
from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import flashhead_live as FL  # noqa: E402

SR = 24000


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _rows(t0, n, name="", row_s=0.1):
    blob = base64.b64encode(b"\x01\x00" * int(SR * row_s)).decode()
    return [([round(t0 + i * row_s, 4), blob, name] if name else [round(t0 + i * row_s, 4), blob]) for i in range(n)]


def _slot(monkeypatch, on=True, t=1000.0):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LINE_BY_NAME", "1")
    monkeypatch.setenv("HOUSE_FLASHHEAD_ANNOUNCE", "1" if on else "0")
    monkeypatch.delenv("HOUSE_FLASHHEAD_EMPTY_SHEET_KEEPS", raising=False)
    clock = Clock(t)
    return FL.Live(url="http://127.0.0.1:9", start=False, clock=clock), clock


def test_off_rows_and_empty_sheets_act_as_today(monkeypatch):
    live, clock = _slot(monkeypatch, on=False)
    live.feed(_rows(1000.0, 30, "A"), SR)
    clock.t = 1000.5
    live.feed([], SR)
    assert live._line is None                                     # today's close on an empty sheet
    assert "announced" not in live.state()


def test_an_announcement_opens_its_line_at_once_when_nothing_is_open(monkeypatch):
    live, clock = _slot(monkeypatch)
    out = live.announce("r7-p1", 1000.4)
    assert out["ok"] and out["state"] == "open" and live._line == "r7-p1" and live._t0 == 1000.4
    live.feed(_rows(1000.4, 20, "r7-p1"), SR)                      # ONE ROAD: rows never extend it
    assert live._line == "r7-p1" and live._end == 1000.4
    assert live.announce("r7-p1", 1000.4, end=1003.1)["state"] == "retimed" and live._end == 1003.1


def test_the_queued_piece_opens_at_its_t0_when_the_line_before_has_ended(monkeypatch):
    """his 10:14 reading: piece 3 announced while piece 2 still sounds; it must be the line in hand at its own t0."""
    live, clock = _slot(monkeypatch)
    live.announce("p2", 1000.0, end=1004.0)                        # piece 2: 4 s of sound
    clock.t = 1001.0
    assert live.announce("p3", 1004.77)["state"] == "pending"
    clock.t = 1003.5
    live.feed([], SR)                                              # an empty read mid piece 2: never closes it
    assert live._line == "p2"
    clock.t = 1004.77
    live.feed([], SR)
    assert live._line == "p3" and live._t0 == 1004.77 and live._ann == "p3"


def test_rows_never_open_close_or_extend_an_announced_line(monkeypatch):
    live, clock = _slot(monkeypatch)
    live.announce("p1", 1000.0, end=1001.0)
    live.feed(_rows(1010.0, 5, "other"), SR)                       # another line's rows
    live.feed(_rows(1006.0, 5), SR)                                # an unnamed row far past the gap
    live.feed(_rows(990.0, 3), SR)                                 # rows from before its start
    assert live._line == "p1" and live._end == 1001.0 and live._pending == []      # nothing posted on the slot's road


def test_the_next_announced_line_opens_at_its_own_t0_not_on_its_rows(monkeypatch):
    live, clock = _slot(monkeypatch)
    live.announce("p1", 1000.0, end=1003.0)
    live.announce("p2", 1003.8, end=1009.0)
    live.feed(_rows(1003.8, 5, "p2"), SR)                          # its rows ahead of its time: not an opening
    assert live._line == "p1"
    clock.t = 1003.8
    live.feed([], SR)
    assert live._line == "p2" and live._ann == "p2" and live._end == 1009.0


def test_cancel_drops_a_pending_one_and_closes_an_open_one_and_stale_is_refused(monkeypatch):
    live, clock = _slot(monkeypatch)
    live.announce("p1", 1000.0, end=1003.0)
    live.announce("p2", 1003.8)
    assert live.announce("p2", state="cancelled")["state"].startswith("dropped") and live._ann_pending is None
    assert live.announce("p1", state="cancelled")["state"] == "closed" and live._line is None
    clock.t = 1010.0
    assert live.announce("old", 1007.0)["ok"] is False            # its first sound 3 s ago: the last reply's leftovers


# ---- the player's endpoint ------------------------------------------------------------------------------------------
_h = importlib.util.spec_from_file_location("fh_lead_helpers_ann", ROOT / "tests" / "test_flashhead_sound_lead_20261124.py")
H = importlib.util.module_from_spec(_h)
_h.loader.exec_module(H)


class _AnnSlot(H._Slot):
    def __init__(self):
        super().__init__(True)
        self.calls = []

    def announce(self, name, t0=None, state="scheduled", end=None):
        self.calls.append((name, t0, state) if end is None else (name, t0, state, end))
        return {"ok": True, "line": name, "state": "open"}


def _ns(mode, slot, monkeypatch):
    ns = H._field_ns(mode, slot=slot, monkeypatch=monkeypatch)
    # build 29 (the filmed rise): the route asks work_return_beat.on() before it lifts the head early; this lift does not carry that
    # module, so the test names it with the rise OFF (the route's own answer is what these cases pin)
    import types as _types
    ns["work_return_beat"] = _types.SimpleNamespace(on=lambda: False)
    ns["_work_rise_early"] = lambda *a, **k: None
    return H._lift({"_flashhead_announce", "_flashhead_field", "_w2l_device", "_w2l_live", "_flashhead_loop_clock"}, ns)


def test_the_endpoint_is_404_when_off_and_hands_the_announcement_to_the_slot_when_on(monkeypatch):
    slot = _AnnSlot()
    monkeypatch.setenv("HOUSE_FLASHHEAD_ANNOUNCE", "0")
    ns = _ns("flashhead", slot, monkeypatch)
    assert ns["_flashhead_announce"]({"line": "p1", "t0": 1.0})[0] == 404 and slot.calls == []
    monkeypatch.setenv("HOUSE_FLASHHEAD_ANNOUNCE", "1")
    code, out = ns["_flashhead_announce"]({"line": "p1", "t0": 1.0, "state": "scheduled"})
    assert code == 200 and out["state"] == "open" and slot.calls == [("p1", 1.0, "scheduled")]
    ns["_flashhead_announce"]({"line": "p1", "t0": 1.0, "end": 4.5})
    assert slot.calls[-1] == ("p1", 1.0, "scheduled", 4.5)                  # the line's end goes through
    assert _ns("off", _AnnSlot(), monkeypatch)["_flashhead_announce"]({"line": "p1", "t0": 1.0})[0] == 404


def test_the_route_is_not_an_authoring_route_and_is_loopback_only():
    cond = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = cond.index("AUTHORING_POST = frozenset({")
    assert "/v1/flashhead/announce" not in cond[i:cond.index("})", i)]
    assert "if head == _ANNOUNCE_ROUTE:\n            if not _peer_is_loopback(self.client_address):" in cond


def test_a_cancel_goes_on_to_the_service_for_any_name_and_takes_the_split_pieces(monkeypatch):
    live, clock = _slot(monkeypatch)
    assert live.announce("never-seen", state="cancelled")["state"] == "unknown here" and "never-seen" in live._cancel
    live.announce("r1-t9-p2-s2", 1000.0, end=1002.0)              # house-speak's own split of piece p2
    assert live.announce("r1-t9-p2", state="cancelled")["state"] == "closed"
    assert live._line is None and {"r1-t9-p2", "r1-t9-p2-s2"} <= set(live._cancel)


def test_a_retime_without_an_end_moves_the_end_by_the_same_delta(monkeypatch):
    live, clock = _slot(monkeypatch)
    live.announce("p1", 1000.0, end=1004.0)
    assert live.announce("p1", 1000.3)["state"] == "retimed"
    assert live._t0 == 1000.3 and abs(live._end - 1004.3) < 1e-9
