"""(A) his live 1.0.18, 11-26: after a 48 s joined reply (line 1795694346.736), the next reply's rows arrived while the old
rows were still on /v1/mouth; the slot flipped between the old line and the new one on every feed (the service logged "a new
line came" back and forth, dropped the new line's chunk and drew the STALE line for 36 chunks). Now: a row heard long ago
never opens a line in the slot, and the service refuses a new line whose first sound is past by more than STALE_LINE_S."""
import base64
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import flashhead_live as FL  # noqa: E402

OLD_T0, NEW_T0, NOW = 1795694346.736, 1795694401.344, 1795694400.05


def _b64(seconds, sr=24000):
    return base64.b64encode(np.zeros(int(seconds * sr), "<i2").tobytes()).decode()


class Svc:
    def __init__(self):
        self.lines = []

    def get(self, path):
        if path == "/health":
            return {"ok": True, "ready": True}
        return {"line": None, "fps": 25.0, "pictures": []}

    def post(self, path, body):
        if path == "/line/feed":
            self.lines.append(body.get("line"))
        return {"ok": True}


def test_old_rows_on_the_mouth_never_take_the_slot_from_the_new_line(tmp_path):
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [0, 0, 100, 100], "frame_wh": [320, 180]}))
    svc = Svc()
    clock = [NOW]
    live = FL.Live(library=tmp_path, transport=svc, start=False, clock=lambda: clock[0])
    old_rows = [[OLD_T0 + i * 1.0, _b64(1.0)] for i in range(52)]          # the joined reply, all heard
    new_rows = [[NEW_T0 + i * 1.0, _b64(1.0)] for i in range(3)]
    for _ in range(6):                                                    # the player hands the whole list each time
        live.feed(old_rows + new_rows, 24000)
        live.pump()
        clock[0] += 0.12
    sent = [x for x in svc.lines if x]
    assert sent and set(sent) == {"%.3f" % NEW_T0}, sent


def test_the_service_refuses_a_new_line_whose_first_sound_is_long_past():
    _s = importlib.util.spec_from_file_location("svc_stale", ROOT / "tests" / "test_flashhead_service_20261124.py")
    TS = importlib.util.module_from_spec(_s)
    _s.loader.exec_module(TS)
    hub = TS._hub(TS.Clock(NOW))
    b = base64.b64encode(np.full(16000, 3000, "<i2").tobytes()).decode()
    hub.feed({"line": "new", "t0": NOW + 1.3, "sr": 16000, "rows": [[NOW + 1.3, b]]})
    try:
        hub.feed({"line": "%.3f" % OLD_T0, "t0": OLD_T0, "sr": 16000, "rows": [[OLD_T0, b]]})
        raise AssertionError("a line 54 s in the past was taken")
    except TS.S.BadRequest as e:
        assert "stale" in str(e)
    assert hub.sound.line == "new"


def test_every_line_the_slot_opens_carries_the_loop_clock(tmp_path, monkeypatch):
    # C, his live 1.0.18 (11-26): only house-speak's prepared lines carried it; the rest of a reply started the old way
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [0, 0, 100, 100], "frame_wh": [320, 180]}))
    bodies = []

    class S2(Svc):
        def post(self, path, body):
            if path == "/line/feed":
                bodies.append(body)
            return {"ok": True}
    live = FL.Live(library=tmp_path, transport=S2(), start=False, clock=lambda: NEW_T0 - 1.0)
    live.loop_clock_fn = lambda: {"key": "v2-listen-screen", "frame": 10, "at": NEW_T0 - 2.0, "fps": 24.0, "frames": 259}
    live.feed([[NEW_T0, _b64(1.0)]], 24000)
    live.pump()
    live.feed([[NEW_T0 + 1.0, _b64(1.0)]], 24000)
    live.pump()
    assert bodies[0]["loop_clock"]["frames"] == 259 and "loop_clock" not in bodies[1]     # once per line
    monkeypatch.delenv("HOUSE_FLASHHEAD_LOOP_ANCHORS")
    bodies.clear()
    live2 = FL.Live(library=tmp_path, transport=S2(), start=False, clock=lambda: NEW_T0 - 1.0)
    live2.loop_clock_fn = live.loop_clock_fn
    live2.feed([[NEW_T0, _b64(1.0)]], 24000)
    live2.pump()
    assert "loop_clock" not in bodies[0]                                                    # off: as before
