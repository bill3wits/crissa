"""(b) A reply is one drawing, the slot's side (lib/flashhead_live.py, 2026-11-25, G2): with HOUSE_FLASHHEAD_JOIN=1 the line's
end is also the service's sound_until, so the drawn head paints through the pause before a joined rest (whose own rows
arrive only when it plays) and the rest's rows stay in the same line. Off = the line ends at its own rows, as today."""
from __future__ import annotations

import base64
import importlib.util
from pathlib import Path

import numpy as np

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("cut_tests_js", ROOT / "tests" / "test_flashhead_cut_20261125.py")
TC = importlib.util.module_from_spec(_s)
_s.loader.exec_module(TC)
T0, FPS, FRAME, MOUTH = TC.T0, TC.FPS, TC.FRAME, TC.MOUTH


class Svc(TC.Svc):
    """The service: pictures for 6 s of line, and its sound reaching T0 + 4.9 (a rest joined after a 2 s clause)."""

    def get(self, path):
        got = super().get(path)
        if path != "/health":
            got["sound_until"] = T0 + 4.9
        return got


def _clause(tmp_path, monkeypatch, on):
    if on:
        monkeypatch.setenv("HOUSE_FLASHHEAD_JOIN", "1")
    else:
        monkeypatch.delenv("HOUSE_FLASHHEAD_JOIN", raising=False)
    (tmp_path / "flashhead.json").write_text('{"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}')
    live = FL.Live(library=tmp_path, transport=Svc(range(150)), start=False, clock=lambda: T0)
    live.feed([[T0, base64.b64encode(np.zeros(int(2.0 * 24000), "<i2").tobytes()).decode("ascii")]], 24000)
    live.pump()
    return live


def test_off_the_line_ends_at_its_own_rows(tmp_path, monkeypatch):
    live = _clause(tmp_path, monkeypatch, on=False)
    assert live.in_line(T0 + 1.9) and not live.in_line(T0 + 2.2)
    assert live.paint(FRAME, MOUTH, T0 + 0.01)[1] == ""
    # (the conductor asks the drawn head only inside the line: in_line is the gate)


def test_on_the_drawn_head_paints_through_the_pause_to_the_joined_rest(tmp_path, monkeypatch):
    live = _clause(tmp_path, monkeypatch, on=True)
    assert live.in_line(T0 + 2.2) and live.in_line(T0 + 4.8) and not live.in_line(T0 + 5.0)
    for k in range(0, 120, 7):
        assert live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)[1] == ""           # drawn, the pause included
    # the rest's own rows, when it plays at the joined time, keep the same line
    rest = T0 + 2.4
    live.feed([[rest, base64.b64encode(np.zeros(int(2.5 * 24000), "<i2").tobytes()).decode("ascii")]], 24000)
    assert live.state()["line"] == "%.3f" % T0 and live.lines_drawn == 1 and live.let_go == 0


def test_a_cut_ends_the_joined_line_at_the_cut(tmp_path, monkeypatch):
    live = _clause(tmp_path, monkeypatch, on=True)
    live.cut(T0 + 1.0)
    assert not live.in_line(T0 + 2.2)
    live.pump()                                                                 # a later answer does not undo the cut
    assert not live.in_line(T0 + 2.2)
