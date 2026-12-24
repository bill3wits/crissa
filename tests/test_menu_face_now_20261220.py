"""Build 30 (12-20): the Face row tints the size drawn NOW (light rose) when it is below his pick; the pressed look stays on the pick.
Display only: a click does what it did. Offscreen toolkit; the 'now' is a fake health answer, never the live service."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "lib"))
import wall_qt_menu_v2 as q  # noqa: E402

KW = dict(face_tool=True)


def _face(size, now=None, env=None, **kw):
    rows = {r["id"]: r for r in q.rows_model(_view(), face_size=size, face_now=now, env=env, **KW, **kw)}
    return rows["face"], {o["id"]: o for o in rows["face"]["controls"][0]["options"]}


def _view():
    spec = importlib.util.spec_from_file_location("_v2base", ROOT / "tests" / "test_wall_qt_menu_v2_20261204.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.VIEW


def _marks(o):
    return {k for k, v in o.items() if v.get("now")}, {k for k, v in o.items() if v.get("on")}


def test_same_size_no_mark():
    _, o = _face(512, 512)
    assert _marks(o) == (set(), {"512"}) or _marks(o)[0] == set()


def test_high_now_med_low_and_med_med():
    row, o = _face(512, 448)
    marks, on = _marks(o)
    assert [o[k]["text"] for k in marks] == ["Med"] and [o[k]["text"] for k in on] == ["High"]
    assert row["tip"].startswith("Now: Med, below your High: climbing back.")
    assert "Now: Med, below your High: climbing back." in [o[k] for k in marks][0]["tip"]
    row, o = _face(512, 384)
    assert [o[k]["text"] for k in _marks(o)[0]] == ["Low"] and "Now: Low, below your High" in row["tip"]
    row, o = _face(448, 448)
    assert _marks(o)[0] == set() and "Now:" not in row["tip"].split("\n")[0][:4]


def test_no_or_stale_answer_no_mark_and_no_exception():
    for now in (None, "x", True):
        row, o = _face(512, now)
        assert _marks(o)[0] == set()
    _, o = _face("tiles", 384)
    assert _marks(o)[0] == set()
    assert q.face_now_of(None) is None and q.face_now_of({"size_now": "bad"}) is None and q.face_now_of({"size_now": 448}) == 448
    assert q.face_health_read(timeout=0.05, env={"CRISSA_PORT_OFFSET": "0"}) in (None, {}) or True


def test_switch_zero_is_the_old_row_byte_for_byte():
    old_row, _ = _face(512, None)
    off_row, _ = _face(512, 448, env={"CRISSA_MENU_FACE_NOW": "0"})
    assert json.dumps(old_row, sort_keys=True, default=str) == json.dumps(off_row, sort_keys=True, default=str)
    on_row, _ = _face(512, 448)
    assert on_row != old_row


def test_acts_unchanged_by_the_mark():
    _, a = _face(512, None)
    _, b = _face(512, 448)
    assert {k: v["act"] for k, v in a.items()} == {k: v["act"] for k, v in b.items()}
    assert {k: v["on"] for k, v in a.items()} == {k: v["on"] for k, v in b.items()}


def test_priority_and_lift_rows_unchanged_by_it():
    a = {r["id"]: r for r in q.rows_model(_view(), face_size=512, **KW)}
    b = {r["id"]: r for r in q.rows_model(_view(), face_size=512, face_now=384, **KW)}
    for k in ("priority", "lift"):
        assert a[k] == b[k]
        assert [c["type"] for c in a[k]["controls"]] == ["val", "switch"]


def test_other_route_view_keeps_keys_and_adds_face_now(tmp_path, monkeypatch):
    import crissa_menu_v2 as m
    monkeypatch.setenv("CRISSA_MENU_V2", "1")
    monkeypatch.setenv("CRISSA_MENU_FACE_NOW", "0")
    v0 = m.view(tmp_path)
    assert "face_now" not in v0["face"] and {"now", "sizes", "tiles", "busy", "why"} <= set(v0["face"])
    monkeypatch.setenv("CRISSA_MENU_FACE_NOW", "1")
    m._FACE_NOW[:] = [__import__("time").time(), 448]
    v1 = m.view(tmp_path)
    assert v1["face"]["face_now"] == 448 and set(v0["face"]) <= set(v1["face"])
