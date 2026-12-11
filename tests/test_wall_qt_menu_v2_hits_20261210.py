"""Build 28 (lander 3, item 4): the V2 glass menu's HIT DUMP, the hook the real-click drive reads (scripts/wall-qt-drive.py
--menu-v2). Env-gated by HOUSE_WALL_QT_HITS (off = no file, no timer); on, one JSON file beside that name (`.menu`) with the old
page / buttons / panel shape plus `v2` (every drawn control of the new panel in screen coordinates) and `rows`. Proven on the
toolkit's offscreen platform with every poster stubbed (the existing Harness); no window on a real screen."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "lib"))
pytest.importorskip("PySide6")
_sp = importlib.util.spec_from_file_location("_v2base", ROOT / "tests" / "test_wall_qt_menu_v2_20261204.py")
base = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(base)


def _dump(tmp_path, with_env=True):
    hits = tmp_path / "hits.json"
    env = {"HOUSE_WALL_QT_HITS": str(hits)} if with_env else {}
    with base.Harness(base.VIEW, v2=True, env=env) as h:
        h.open()
        h.host._dump_menu()
        f = Path(str(hits) + ".menu")
        return (json.loads(f.read_text()) if f.is_file() else None), h.host.panel.geometry()


def test_off_without_the_variable_no_file(tmp_path):
    d, _ = _dump(tmp_path, with_env=False)
    assert d is None and not list(tmp_path.glob("*.menu*"))


def test_on_lists_every_drawn_control_with_a_box(tmp_path):
    d, _ = _dump(tmp_path)
    ids = {c["id"]: c for c in d["v2"]}
    for want in ("mic", "security", "hdr:website", "hdr:panel", "hdr:close", "view", "brightness"):
        assert any(i == want or i.startswith(want) for i in ids), (want, sorted(ids))
    for c in d["v2"]:
        x0, y0, x1, y1 = c["box"]
        assert x1 > x0 and y1 > y0, c
    assert d["open"] is True and d["page"] == "main" and d["shown"] is True and "panel" in d and "key" in d


def test_rows_in_the_mocks_order_and_labels(tmp_path):
    d, _ = _dump(tmp_path)
    got = [r["id"] for r in d["rows"] if r["kind"] != "sep" or True]
    order = [i for i in got if i in base.MOCK_ORDER]
    assert order == [i for i in base.MOCK_ORDER if i in order] and "mic" in order
    mic = next(c for c in d["v2"] if c["id"] == "mic")
    assert mic["label"] == "Microphone" and mic["row"] == "mic" and mic["live"] is True


def test_a_greyed_control_says_it_is_not_live(tmp_path):
    d, _ = _dump(tmp_path)
    greyed = [c for c in d["v2"] if c["id"] in base.GREYED]
    assert greyed and all(c["live"] is False for c in greyed)


def test_the_boxes_sit_inside_the_panel_in_screen_coordinates(tmp_path):
    d, geo = _dump(tmp_path)
    px0, py0, px1, py1 = d["panel"]
    inside = [c for c in d["v2"] if px0 - 2 <= c["box"][0] and c["box"][2] <= px1 + 2 and py0 - 2 <= c["box"][1] and c["box"][3] <= py1 + 2]
    assert len(inside) >= len(d["v2"]) - 2          # the scroll area may hold a row below the fold; nearly all are inside
    mic = next(c for c in d["v2"] if c["id"] == "mic")
    assert mic in inside


def test_the_drive_carries_the_v2_cases_and_reads_the_dump():
    src = (ROOT / "scripts" / "wall-qt-drive.py").read_text()
    assert '"--menu-v2"' in src and "def c_menu_v2" in src and "def v2c" in src
    assert 'HOUSE_WALL_QT_MENU_V2="1"' in src
