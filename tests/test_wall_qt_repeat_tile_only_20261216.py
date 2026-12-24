"""b30 (the foreman's question on his 12-16 rows, 29-33 made/s against the film's 24): while she speaks the player sends a picture
each time her drawn face changes AND each time the film advances; a picture of the SAME film frame redraws only her render tile.
HOUSE_WALL_QT_TILE_ONLY_REPEAT, default on; 0 = every picture whole. A held frame still gets a whole picture every
REPEAT_WHOLE_S, so the room picture's head never freezes."""
from __future__ import annotations

import io
import queue
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import wall_qt_glass as G  # noqa: E402

SRC = (ROOT / "lib" / "wall_qt_glass.py").read_text(encoding="utf-8")


def _jpeg(shade):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (64, 36), (shade, 90, 120)).save(b, "JPEG")
    return b.getvalue()


class _St:
    def __init__(self):
        self.stop = threading.Event()
        self.frame_event = threading.Event()
        self.lock = threading.Lock()
        self.on_air = True
        self.zlevel = 0.5


def _run(monkeypatch, frames, env=None):
    """Drive the glass's own picture loop over scripted (jpeg, clip) pictures; returns the packets it offered."""
    import house_wall_ascii as wall
    import wall_film_proc
    for k, v in dict({"HOUSE_WALL_QT_SPLIT_FINISH": "0", "HOUSE_WALL_QT_FINISH_QIMAGE": "0"}, **(env or {})).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(wall_film_proc, "enabled", lambda: False)
    monkeypatch.setattr(G, "kit_feed_on", lambda: True)
    monkeypatch.setattr(wall, "_prefs", lambda: {"density": 1.0, "brightness": 0.75, "ft_mode": "ft", "ft_bar": False})
    st = _St()
    todo = list(frames)

    def take(_st, _kit):
        if not todo:
            st.stop.set()
            return None, None, None, None, None, [], False
        jpeg, clip = todo.pop(0)
        return jpeg, 1.0, None, clip, None, [], bool(todo)
    monkeypatch.setattr(G, "_take", take)
    q: queue.Queue = queue.Queue(maxsize=64)
    st.frame_event.set()
    t = threading.Thread(target=G._render, args=(st, q, 320, 180, None), daemon=True)
    t.start()
    t.join(timeout=60)
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def _kinds(pkts):
    return ["whole" if "bg" in p else ("tile" if "ft" in p else "other") for p in pkts]


A, B, C = _jpeg(10), _jpeg(120), _jpeg(240)
SAME_FRAME_TWICE = [(A, ("v2-listen-screen", 0, 259, "loop")), (B, ("v2-listen-screen", 0, 259, "loop")),
                    (C, ("v2-listen-screen", 1, 259, "loop"))]


def test_a_repeat_of_the_same_film_frame_redraws_only_her_tile(monkeypatch):
    monkeypatch.setattr(G, "REPEAT_WHOLE_S", 30.0)
    pkts = _run(monkeypatch, SAME_FRAME_TWICE)
    assert _kinds(pkts) == ["whole", "tile", "whole"]
    assert "ft" in pkts[1] and "bg" not in pkts[1] and "stamp" not in pkts[1]


def test_switch_off_makes_every_picture_whole(monkeypatch):
    pkts = _run(monkeypatch, SAME_FRAME_TWICE, env={"HOUSE_WALL_QT_TILE_ONLY_REPEAT": "0"})
    assert _kinds(pkts) == ["whole", "whole", "whole"]


def test_a_held_frame_still_gets_whole_pictures(monkeypatch):
    monkeypatch.setattr(G, "REPEAT_WHOLE_S", 0.0)          # the last whole picture is always 'too old'
    pkts = _run(monkeypatch, SAME_FRAME_TWICE)
    assert _kinds(pkts) == ["whole", "whole", "whole"]


def test_a_picture_with_no_clip_is_always_whole(monkeypatch):
    monkeypatch.setattr(G, "REPEAT_WHOLE_S", 30.0)
    pkts = _run(monkeypatch, [(A, None), (B, None)])
    assert _kinds(pkts) == ["whole", "whole"]


def test_the_default_and_the_speed_row():
    assert G.repeat_tile_only_on({}) is True and G.repeat_tile_only_on({"HOUSE_WALL_QT_TILE_ONLY_REPEAT": "0"}) is False
    assert 0.0 < G.REPEAT_WHOLE_S <= 1.0 / 12.0
    assert '(" tile_only=%d" % tonly) if tonly else ""' in SRC
