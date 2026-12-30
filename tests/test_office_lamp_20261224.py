"""The Office lamp on the glass (build 31, 12-24; scan A25 "No Office / privacy lamp on the glass").

In Office with a local document open nothing leaves the machine; the glass now SHOWS that state: a small steady chip on
Crissa's picture, fed from the privacy module's own readers, and nothing there otherwise.

THE TRAP OF 12-19 (a Wall feature drawn but never fed under the Qt glass) is the reason for the last tests here: the state
is changed ONLY by the privacy module's own writers (set_mode, note_doc_opened, close_documents); it is read by the feed
thread the glass itself starts (taken from the glass's own thread list); it is painted by the glass's own film thread and
handed to a real GlassWindow, offscreen. Temp homes only; the copy-and-paste buffer is always a stub; no port, no sound.
"""
from __future__ import annotations

import io
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
if os.environ.get("WALL_QT_PYSIDE_PATH"):
    sys.path.insert(0, os.environ["WALL_QT_PYSIDE_PATH"])

import house_wall_ascii_render as R   # noqa: E402
import crissa_egress as E   # noqa: E402
import crissa_privacy_mode as P   # noqa: E402

NOW = 1798100000.0
GREY = (176, 176, 176, 255)


@pytest.fixture(autouse=True)
def fenced(monkeypatch, tmp_path):
    """A temp state home, the privacy row on (as the kit ships it), the real copy buffer never touched."""
    cleared = []
    monkeypatch.setattr(P, "clear_copy_buffer", lambda *a, **k: cleared.append(1) or "stub")
    for k in ("CRISSA_OFFICE_LAMP", "CRISSA_SEARCH_KILL", "CRISSA_AGENT_URL", "CRISSA_AGENT_PRESET", "CRISSA_WORKING_DOT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    P._CACHE.clear()
    R._WORKING.update(since=None, at=0.0, kind=None)
    return cleared


@pytest.fixture
def L():
    import crissa_office_lamp as lamp
    lamp.reset()
    yield lamp
    lamp.reset()


def _office(home):
    (home / "agent.json").write_text(json.dumps({"url": "http://127.0.0.1:8000/v1", "preset": "local"}))
    ok, why = P.set_mode("office", "panel", home)
    assert ok, why


def _lum(px):
    return 0.2126 * px[0] + 0.7152 * px[1] + 0.0722 * px[2]


def _pixels(im):
    b = im.convert("RGB").tobytes()
    return [tuple(b[i:i + 3]) for i in range(0, len(b), 3)]


def _box_mean(im, box):
    data = _pixels(im.crop(tuple(box)))
    return sum(_lum(p) for p in data) / max(1, len(data))


# ---------------------------------------------------------------- the fact: only the privacy module's own state lights it

def test_dark_until_fed_and_dark_in_home_with_a_document_open(L, tmp_path):
    assert L.lit(NOW) is False and L.bucket(NOW) == 0
    assert P.note_doc_opened("/matter/lease.pdf") == 1          # Home: a document open locks nothing
    assert L.feed(NOW) is False and L.lit(NOW) is False


def test_office_alone_is_dark_a_document_open_lights_it_the_close_puts_it_out(L, tmp_path, fenced):
    _office(tmp_path)
    assert L.feed(NOW) is False and L.lit(NOW) is False         # Office, nothing open: roads are open
    P.note_doc_opened("/matter/lease.pdf")
    assert P.locked() is True and E.killed() is True            # the module's fact and the gate's answer
    assert L.feed(NOW + 1) is True and L.lit(NOW + 1) is True and L.bucket(NOW + 1) == 1
    got = P.close_documents()
    assert got["closed"] and fenced                             # the close ran (stub buffer)
    assert L.feed(NOW + 2) is False and L.lit(NOW + 2) is False and L.bucket(NOW + 2) == 0


def test_back_to_home_with_the_document_still_open_puts_it_out(L, tmp_path):
    _office(tmp_path)
    P.note_doc_opened("/matter/lease.pdf")
    assert L.feed(NOW) is True
    assert P.set_mode("home", "panel", tmp_path) == (True, "")
    assert L.feed(NOW + 1) is False and L.lit(NOW + 1) is False


def test_a_feed_gone_quiet_never_leaves_the_lamp_claiming(L, tmp_path):
    _office(tmp_path)
    P.note_doc_opened("/matter/lease.pdf")
    assert L.feed(NOW) is True and L.lit(NOW + L.FRESH_S - 0.1) is True
    assert L.lit(NOW + L.FRESH_S + 0.1) is False                # no fresh fact = no claim
    assert L.bucket(NOW + L.FRESH_S + 0.1) == 0


def test_the_gate_not_answering_closed_keeps_it_dark_and_says_so_once(L, tmp_path, monkeypatch):
    _office(tmp_path)
    P.note_doc_opened("/matter/lease.pdf")
    monkeypatch.setattr(E, "killed", lambda *a, **k: False)     # the outbound gate does not answer "closed"
    rows = []
    assert L.feed(NOW, log=rows.append) is False and L.lit(NOW) is False
    assert L.feed(NOW + 1, log=rows.append) is False
    odd = [r for r in rows if "office_lamp_odd" in r]
    assert len(odd) == 1 and "gate" in odd[0]


def test_a_privacy_module_that_cannot_be_read_is_dark_never_an_error(L, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError("no")
    monkeypatch.setattr(P, "locked", boom)
    assert L.feed(NOW) is False and L.lit(NOW) is False


def test_kill_switch_reads_nothing_and_draws_nothing(L, tmp_path, monkeypatch):
    _office(tmp_path)
    P.note_doc_opened("/matter/lease.pdf")
    assert L.feed(NOW) is True
    monkeypatch.setenv("CRISSA_OFFICE_LAMP", "0")
    monkeypatch.setattr(P, "locked", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read while the switch is off")))
    assert L.on() is False and L.feed(NOW + 1) is False and L.lit(NOW + 1) is False and L.bucket(NOW + 1) is None
    src = (Image.new("RGBA", (380, 570), GREY), (0, 0))
    assert R.with_working_dot(src, 0, NOW + 1) is src           # the very object: the picture is what it was


def test_ships_on_in_code_and_in_the_defaults_file_with_its_why(L):
    assert L.on({}) is True and L.on({"CRISSA_OFFICE_LAMP": "0"}) is False
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert d["env"].get("CRISSA_OFFICE_LAMP") == "1" and "Office" in d["why"]["CRISSA_OFFICE_LAMP"]


def test_one_log_row_per_change_and_it_names_no_document(L, tmp_path):
    rows = []
    _office(tmp_path)
    L.feed(NOW, log=rows.append)
    P.note_doc_opened("/matter/Stock Purchase Agreement.pdf")
    for i in range(1, 5):
        L.feed(NOW + i, log=rows.append)
    P.close_documents()
    for i in range(5, 8):
        L.feed(NOW + i, log=rows.append)
    lamp_rows = [json.loads(r.split(" ", 1)[1]) for r in rows if r.startswith("office_lamp ")]
    assert [r["to"] for r in lamp_rows] == ["on", "off"]
    assert lamp_rows[0]["documents"] == 1 and lamp_rows[1]["documents"] == 0
    assert "Stock" not in "".join(rows) and "/matter" not in "".join(rows)


# ---------------------------------------------------------------- the words

def test_the_words_say_office_document_open_roads_closed_and_name_no_person(L):
    assert L.TEXTS[0] == "Office: a document is open, outside roads are closed"
    for t in L.TEXTS:
        low = " " + t.lower().replace(",", " ").replace(":", " ") + " "
        assert t.startswith("Office")
        assert " her " not in low and " she " not in low and " hers " not in low
    assert all(len(a) > len(b) for a, b in zip(L.TEXTS, L.TEXTS[1:]))      # longest first: the first that fits is used


def test_the_longest_words_that_fit_the_picture_are_used(L):
    assert L.words_for(1100) == L.TEXTS[0]                      # a large Face only picture: the whole sentence
    assert L.words_for(380) == "Office: document open, outside closed"      # Face only at the dial's 1.0
    assert L.words_for(320) == "Office: outside closed"                     # the Wall's corner tile
    assert L.words_for(150) == L.TEXTS[-1]                      # the corner tile: the mark and one word
    for fw in (150, 240, 380, 448, 570, 760, 1100, 1440):
        x0, y0, x1, y1 = L.box(fw, int(fw * 1.5), 0)
        assert 0 < x0 < x1 < fw and 0 < y0 < y1 < max(48, fw * 0.2), (fw, (x0, y0, x1, y1))
        assert (x1 - x0) <= L.WIDTH_SHARE * fw + 1 or L.words_for(fw) == L.TEXTS[-1]        # a mark, not a banner


# ---------------------------------------------------------------- the drawing

def _lit(L, home, now=NOW):
    _office(home)
    P.note_doc_opened("/matter/lease.pdf")
    assert L.feed(now) is True


def test_the_chip_is_a_dark_plate_with_pale_words_top_centre_inside_the_frame(L, tmp_path):
    src = (Image.new("RGBA", (380, 570), GREY), (7, 9))
    dark = R.with_working_dot(src, 0, NOW)
    assert dark is src                                          # nothing lit, the dot off: the very object
    _lit(L, tmp_path)
    out = R.with_working_dot(src, 0, NOW)
    assert out is not src and out[1] == (7, 9) and out[0].size == (380, 570)
    assert src[0].getpixel((190, 20)) == GREY                   # drawn on a copy: the kept picture is untouched
    x0, y0, x1, y1 = L.box(380, 570, 0)
    assert abs((x0 + x1) / 2.0 - 190) <= 1.0 and y0 >= 6 and y1 < 570 * 0.12
    assert _box_mean(out[0], (x0, y0, x1, y1)) < _lum(GREY) - 60                 # a dark plate on the picture
    px = _pixels(out[0].crop((x0, y0, x1, y1)))
    pale = [p for p in px if min(p) > 200]
    assert len(pale) > 40                                       # the words and the mark, pale
    assert all(max(p) - min(p) < 40 for p in px)                # NO COLOUR: never read as the globe's gold or mint
    outside = out[0].copy()
    outside.paste(GREY, (x0 - 2, y0 - 2, x1 + 2, y1 + 2))
    assert outside.tobytes() == src[0].tobytes()                # nothing is painted outside the chip's box


def test_on_the_wall_tile_the_chip_sits_inside_the_frame_not_the_shadow(L, tmp_path):
    _lit(L, tmp_path)
    M = R.FT_SHADOW_M
    w, h = 300 + 2 * M, 200 + 2 * M
    x0, y0, x1, y1 = L.box(w, h, M)
    assert x0 >= M and x1 <= w - M and y0 >= M
    out = R.with_working_dot((Image.new("RGBA", (w, h), GREY), (0, 0)), M, NOW)
    assert _box_mean(out[0], (x0, y0, x1, y1)) < _lum(GREY) - 40
    assert out[0].getpixel((M // 2, M // 2)) == GREY and out[0].getpixel((w // 2, M // 2)) == GREY


def test_the_globe_keeps_its_three_looks_and_the_chip_never_touches_it(L, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_WORKING_DOT", "1")
    src = (Image.new("RGBA", (380, 570), GREY), (0, 0))
    cx, cy, d = R.working_dot_geometry(380, 570)
    before = R.with_working_dot(src, 0, NOW)[0]
    _lit(L, tmp_path)
    after = R.with_working_dot(src, 0, NOW)[0]
    r = int(d * 3)
    orb = (int(cx) - r, int(cy) - r, int(cx) + r, int(cy) + r)
    assert before.crop(orb).tobytes() == after.crop(orb).tobytes()               # the same orb, pixel for pixel
    x0, y0, x1, y1 = L.box(380, 570, 0)
    assert y1 < orb[1]                                          # the chip is at the top, the globe at the bottom


# ---------------------------------------------------------------- the feed is wired on the glass's own thread path

def _glass():
    pytest.importorskip("PySide6", reason="PySide6 is not installed: the Qt glass tests are skipped")
    import wall_qt_glass as G
    return G


def test_the_glass_starts_the_lamps_own_feed_thread_and_so_does_the_tk_wall():
    import house_wall_ascii as W
    G = _glass()
    named = {name: fn for fn, name in G.state_threads(W)}
    assert named["qt-office"] is W.t_office                     # the list run() starts, not a text search
    assert named["qt-work"] is W.t_work
    src = (ROOT / "lib" / "wall_qt_glass.py").read_text()
    assert "for target, name in state_threads(wall):" in src    # and run() starts exactly that list
    assert "(t_office, (st,))" in (ROOT / "lib" / "house_wall_ascii.py").read_text()


def _jpeg(w=736, h=400):
    b = io.BytesIO()
    Image.new("RGB", (w, h), GREY[:3]).save(b, "JPEG", quality=90)
    return b.getvalue()


class _Chrome:
    """Stand-in for the glass's corner state: which view is up. Nothing else of the chrome is driven here."""
    which = None
    wallpaper = False
    black = None

    def __init__(self, state):
        self.state = state


def _layer_mean(win, box, lum=True):
    qimg, _x, _y = win.layers["ft"]
    x0, y0, x1, y1 = box
    tot = n = 0
    for y in range(y0, y1, 2):
        for x in range(x0, x1, 2):
            c = qimg.pixelColor(x, y)
            tot += _lum((c.red(), c.green(), c.blue()))
            n += 1
    return tot / max(1, n)


@pytest.mark.parametrize("state,margin", [("face", 0), ("home", R.FT_SHADOW_M)])
def test_on_the_qt_glass_the_lamp_follows_the_privacy_modules_writers(L, tmp_path, monkeypatch, state, margin):
    """Face only (the view a document job is watched in) and the Wall's own tile. A STILL picture throughout: the lamp
    itself must wake the film thread, and nothing but the privacy module's writers changes the state."""
    G = _glass()
    import house_wall_ascii as W
    import wall_backend
    import wall_film_proc
    from PySide6.QtWidgets import QApplication
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("HOUSE_WALL_QT_BLACK_MODES", "1")
    monkeypatch.setattr(wall_film_proc, "enabled", lambda: False)       # no film child in a test
    monkeypatch.setattr(W, "_prefs", lambda: {})
    monkeypatch.setattr(W, "log", lambda _m: None)
    QApplication.instance() or QApplication([])
    out_q: queue.Queue = queue.Queue(maxsize=8)
    win = wall_backend.GlassWindow("window", (1280, 720), out_q, {})
    win._glass_state = state
    st = W.State()
    with st.lock:
        st.frame = _jpeg()
    feed = {name: fn for fn, name in G.state_threads(W)}["qt-office"]   # the function the glass itself starts
    threads = [threading.Thread(target=feed, args=(st,), daemon=True),
               threading.Thread(target=G._render, args=(st, out_q, win.W, win.H, _Chrome(state)), daemon=True)]
    for t in threads:
        t.start()
    st.frame_event.set()

    def pump_until(cond, limit=6.0):
        end = time.time() + limit
        while time.time() < end:
            win._pump()
            if "ft" in win.layers and cond():
                return True
            time.sleep(0.03)
        return False

    try:
        assert pump_until(lambda: True), "the film thread never handed the glass a picture"
        qimg = win.layers["ft"][0]
        box = L.box(qimg.width(), qimg.height(), margin)
        base = _layer_mean(win, box)
        assert base > 90                                                   # the picture itself, no plate
        _office(tmp_path)
        time.sleep(0.8)
        win._pump()
        assert abs(_layer_mean(win, box) - base) < 8                       # Office alone, nothing open: no lamp
        P.note_doc_opened("/matter/lease.pdf")                             # the bridge's own call at a document open
        assert pump_until(lambda: _layer_mean(win, box) < base - 40), "a document is open in Office and the glass shows no lamp"
        assert P.close_documents()["closed"]                               # the bridge's own call at the close
        assert pump_until(lambda: abs(_layer_mean(win, box) - base) < 8), "the documents closed and the lamp stayed"
    finally:
        st.stop.set()
        st.frame_event.set()
        for t in threads:
            t.join(3)
        win.close()
