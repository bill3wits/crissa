"""The player (house-rails-20, 2026-11-15): avatar / setting / look map, the semiframe scrub, the page's wiring."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))


def _jb(monkeypatch, tmp_path, rows):
    looks = tmp_path / "looks.json"
    looks.write_text(json.dumps({"schema": "composer-looks/1", "looks": rows}))
    monkeypatch.setenv("HOUSE_COMPOSER_LIBRARIES", "1")
    monkeypatch.setenv("HOUSE_COMPOSER_LOOKS_FILE", str(looks))
    monkeypatch.setenv("HOUSE_COMPOSER_LIBRARIES_FILE", str(tmp_path / "state.json"))
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    spec = importlib.util.spec_from_file_location("jb_player", ROOT / "scripts" / "composer-jukebox.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _row(agent, fmt, look, roster, d):
    d.mkdir(parents=True, exist_ok=True)
    (d / "inventory.json").write_text(json.dumps({"clips": {}}))
    return {"agent": agent, "format": fmt, "look": look, "name": roster, "dir": str(d), "roster": roster}


def test_avatar_setting_look_map_and_empty(monkeypatch, tmp_path):
    rows = [_row("crissa", "mobile", "v2", "pt-a", tmp_path / "a"), _row("crissa", "mobile", "denim", "pt-b", tmp_path / "b"),
            _row("crissa", "pc", "v2", "pt-c", tmp_path / "c"), _row("bash", "pc", "desk", "pt-d", tmp_path / "d")]
    m = _jb(monkeypatch, tmp_path, rows)
    d = m.player_libs()
    got = {(x["avatar"], x["setting"], x["look"]) for x in d["libs"]}
    assert got == {("Crissa", "mobile", "v2"), ("Crissa", "mobile", "denim"), ("Crissa", "office", "v2"), ("Bash", "office", "desk")}
    assert {"avatar": "Bash", "setting": "mobile"} in d["empty"] and {"avatar": "Lila", "setting": "office"} in d["empty"]
    assert [a["name"] for a in d["avatars"]] == ["Crissa", "Bash", "Lila"]
    assert next(a for a in d["avatars"] if a["name"] == "Crissa")["pic_lib"] == "pt-a"      # mobile big bun first
    assert next(l for l in d["libs"] if l["look"] == "v2")["look_label"] == "big bun"


def test_sched_route_reads_the_library_read_only(monkeypatch, tmp_path):
    m = _jb(monkeypatch, tmp_path, [_row("crissa", "mobile", "v2", "pt-a", tmp_path / "a")])
    v = tmp_path / "a" / "visemes"; v.mkdir()
    (v / "clip-x.sched.json").write_text(json.dumps({"fps": 24, "words": [{"w": "her", "a": 4, "b": 8}], "semis": [{"s": 0, "f": 0, "k": "rest"}, {"s": 1, "f": 0, "k": "EE"}]}))
    assert m.lib_dir("pt-a") == tmp_path / "a"
    assert m.lib_dir("nope") is None


def test_page_has_the_four_up_top_and_semiframe_labels():
    s = (ROOT / "display" / "player.html").read_text()
    assert "<select" not in s                      # the four dropdowns are the top bar's (display/topbar.js), the page itself has none
    assert 'return "f" + f + (s ? "b" : "a")' in s and "var SLOTS = 2;" in s
    for k in ("r-order", "What is in this player", "/composer", "/bench/v1/scrub", "/player/topbar.js", "core loops", "window.TopHooks"):
        assert k in s
    t = (ROOT / "display" / "topbar.js").read_text()
    for k in ("tb-avatar", "tb-look", "tb-kind", "tb-secure", "show secure"):
        assert k in t


def test_old_page_status_line_and_top_filter():
    s = (ROOT / "display" / "clip-doctor.html").read_text()
    assert 'id="t-status"' in s and "var TOPF = " in s and "window.TopHooks = {" in s
    head = s[s.index('<div class="head" id="t-head">'):s.index('<div id="t-status"')]
    assert 'id="t-set"' not in head and 'id="t-bake"' not in head          # nothing in the tab row changes its width


def test_conductor_scrub_semi_is_wired_and_killable():
    s = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'PLAYER_SEMI = os.environ.get("HOUSE_PLAYER_SEMI"' in s and "def sched_class_at" in s
    assert "2 * int(frame) + int(semi)" in s and 'body.get("semi") in (0, 1, "0", "1")' in s
