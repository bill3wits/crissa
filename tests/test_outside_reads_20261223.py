"""12-23 (b30): a repeating outside read runs only by a stored permission (audit D1, D2, D3).

The weather glance for the saved town and the daily release read (with the monthly camera pages) ran on a timer with no yes
from anyone. They now run only when `<state home>/outside-reads.json` holds the name switched on (the Control Panel's two
keys). A press of Check for updates and a weather question in a turn still read once. Stand-ins only: a counted fetch, a
tmp state home; no request leaves this machine."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "modules" / "knowledge"
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(MOD))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_egress as E  # noqa: E402
from crissa_knowledge import fetch as KF, refresh as RF, sources as SRC  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "state"
    h.mkdir()
    monkeypatch.setenv("CRISSA_HOME", str(h))
    import crissa_home
    monkeypatch.setattr(crissa_home, "is_house", lambda *a, **k: False)     # this tree is the old house's: a pack is not
    for k in ("CRISSA_OUTSIDE_READS", "CRISSA_OFFLINE", "CRISSA_SEARCH_KILL", "CRISSA_PRIVACY_MODE"):
        monkeypatch.delenv(k, raising=False)
    return h


def _fs(monkeypatch, home):
    spec = importlib.util.spec_from_file_location("face_shell_reads_t", ROOT / "scripts" / "face-shell-server.py")
    fs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fs)
    monkeypatch.setattr(fs, "IS_HOUSE", False)
    monkeypatch.setenv("CRISSA_IDENTITY", str(home / "identity"))
    monkeypatch.setattr(fs.crissa_home, "HOME", home)
    fs._weather_cache.update(ts=0.0, text="", ok=False)
    return fs


def _town(home, place="Lisbon"):
    (home / "weather.json").write_text(json.dumps({"location": place, "by": "setup"}))


# 1 -- a saved town alone starts nothing
def test_a_saved_town_and_no_store_makes_no_fetch(home, monkeypatch):
    fs = _fs(monkeypatch, home)
    asked = []
    monkeypatch.setattr(fs, "fetch_text", lambda url, timeout=5.0: asked.append(url) or "Clear 12°C")
    _town(home)
    got = fs.weather_glance()
    assert asked == [] and got["ok"] is False and got["text"] == ""
    assert "weather off" in got["mark"]


# 2 -- permitted: the 15-minute cache, the address is the one the hover shows
def test_permitted_the_glance_reads_on_its_cache_and_the_address_is_the_hovers(home, monkeypatch):
    import crissa_outside_reads as OR
    fs = _fs(monkeypatch, home)
    asked = []
    monkeypatch.setattr(fs, "fetch_text", lambda url, timeout=5.0: asked.append(url) or "Clear 12°C")
    _town(home)
    E.permit_read("weather", True, "panel", home)
    assert fs.weather_glance()["text"] == "Clear 12°C" and len(asked) == 1
    fs.weather_glance()
    assert len(asked) == 1                                         # inside 15 minutes: the cache
    fs._weather_cache["ts"] = time.time() - 16 * 60
    fs.weather_glance()
    assert len(asked) == 2
    assert asked[0] == OR.weather_url("Lisbon") == "https://wttr.in/Lisbon?format=%C+%t"
    assert OR.weather_url("Lisbon") in OR.view(home, {})["rows"][0]["hover"]


def test_switching_it_off_again_clears_the_cache_and_stops_reading(home, monkeypatch):
    fs = _fs(monkeypatch, home)
    asked = []
    monkeypatch.setattr(fs, "fetch_text", lambda url, timeout=5.0: asked.append(url) or "Clear 12°C")
    _town(home)
    E.permit_read("weather", True, "panel", home)
    fs.weather_glance()
    E.permit_read("weather", False, "panel", home)
    got = fs.weather_glance()
    assert got["text"] == "" and "weather off" in got["mark"] and len(asked) == 1


# 3 -- no town: today's mark, permission on or off
@pytest.mark.parametrize("on", [False, True])
def test_no_town_keeps_todays_no_location_mark(home, monkeypatch, on):
    fs = _fs(monkeypatch, home)
    monkeypatch.setattr(fs, "fetch_text", lambda url, timeout=5.0: pytest.fail("no town: no request"))
    if on:
        E.permit_read("weather", True, "panel", home)
    got = fs.weather_glance()
    assert got["ok"] is False and "no location set" in got["mark"]


# 4 -- the lane's due()
def test_release_and_camera_are_due_only_with_the_permission(home):
    for n in ("release", "camera"):
        assert RF.due(n, {}, home=home) is False
    E.permit_read("release_news", True, "panel", home)
    for n in ("release", "camera"):
        assert RF.due(n, {}, home=home) is True
    for n in ("kit", "memory", "krew", "manual"):                   # unchanged
        assert RF.due(n, {}, home=Path(home)) is True
    # on its periods again: read a moment ago = not due; after its day = due
    st = {"sources": {"release": {"at": 1000.0, "ok": True}}}
    assert RF.due("release", st, 1000.0 + 60, home=home) is False
    assert RF.due("release", st, 1000.0 + 86400 + 1, home=home) is True


def test_mode_zero_and_report_keep_today_in_due(home, monkeypatch):
    monkeypatch.setenv("CRISSA_OUTSIDE_READS", "0")
    assert RF.due("release", {}, home=home) is True
    monkeypatch.setenv("CRISSA_OUTSIDE_READS", "report")
    assert RF.due("camera", {}, home=home) is True


# 5 / 6 -- a due-only run fetches nothing; a named run fetches
def _counted(monkeypatch):
    seen = []

    def tags(repo_url, what="x"):
        seen.append(("tags", repo_url))
        return ["v1.0.1"]

    def page(url, what):
        seen.append(("page", url))
        raise KF.Refused("stand-in")

    def get(url, what, **k):
        seen.append(("get", url))
        raise KF.Refused("stand-in")
    monkeypatch.setattr(KF, "github_tags", tags)
    monkeypatch.setattr(KF, "page", page)
    monkeypatch.setattr(KF, "get", get)
    monkeypatch.setattr(KF, "github_docs", lambda *a, **k: (_ for _ in ()).throw(KF.Refused("stand-in")))
    return seen


def _cfg():
    return {"release": {"repos": {"crissa": "https://github.com/acme/crissa", "krew": "https://github.com/acme/krew"}},
            "camera": {"cameras": [{"match": "cam", "model": "Cam One", "pages": ["https://vendor.example/cam"]}]}}


def test_a_due_only_run_with_no_permission_reads_nothing_outside(home, monkeypatch, tmp_path):
    seen = _counted(monkeypatch)
    monkeypatch.setenv("CRISSA_KNOWLEDGE_CAMERA", "Cam One")
    RF.run(None, home=home, pack=tmp_path / "pack", log=None, embedder=None, cfg=_cfg())
    assert seen == []


def test_a_named_run_still_reads_once(home, monkeypatch, tmp_path):
    seen = _counted(monkeypatch)
    RF.run(["release"], home=home, pack=tmp_path / "pack", log=None, embedder=None, cfg=_cfg())
    assert [k for k, _u in seen].count("tags") == 2


def test_a_due_only_run_with_the_permission_reads(home, monkeypatch, tmp_path):
    seen = _counted(monkeypatch)
    E.permit_read("release_news", True, "panel", home)
    RF.run(None, home=home, pack=tmp_path / "pack", log=None, embedder=None, cfg=_cfg())
    assert any(k == "tags" for k, _u in seen)


# 7 -- freshness
def test_a_release_row_three_days_old_is_ok_while_the_permission_is_off(home):
    now = 10_000_000.0
    st = {"sources": {"release": {"at": now - 3 * 86400, "ok": True, "stats": {"seen": 3}, "label": "x"},
                      "kit": {"at": now - 3 * 86400, "ok": True, "stats": {"seen": 3}, "label": "y"}}}
    rows = {r["source"]: r for r in RF.freshness(st, home, now=now)}
    assert rows["release"]["verdict"] == "ok" and "read when you press Check for updates" in " ".join(rows["release"]["why"] + [str(rows["release"].get("note", ""))])
    assert rows["kit"]["verdict"] == "warn"                            # the other rows are as before
    E.permit_read("release_news", True, "panel", home)
    rows = {r["source"]: r for r in RF.freshness(st, home, now=now)}
    assert rows["release"]["verdict"] == "warn"


# 8 -- the store
def test_the_store_shape_revoke_garbage_and_unknown_names(home, monkeypatch):
    assert E.OUTSIDE_READS == ("weather", "release_news", "headline", "mail_watch", "mail_round")
    assert E.read_permitted("weather", home) is False
    assert E.read_permitted("headline", home) is False
    d = E.permit_read("weather", True, "panel", home)
    p = home / "outside-reads.json"
    assert d["weather"]["on"] is True and d["weather"]["by"] == "panel" and isinstance(d["weather"]["at"], float)
    assert json.loads(p.read_text())["weather"]["on"] is True
    assert oct(p.stat().st_mode & 0o777) == "0o600"
    assert E.read_permitted("weather", home) is True and E.read_permitted("release_news", home) is False
    E.permit_read("headline", True, "panel", home)
    assert E.read_permitted("headline", home) is True
    E.permit_read("weather", False, "panel", home)
    assert E.read_permitted("weather", home) is False
    assert E.read_permitted("nonsense", home) is False
    with pytest.raises(ValueError):
        E.permit_read("nonsense", True, "panel", home)
    p.write_text("{not json")
    assert E.read_permitted("weather", home) is False
    p.write_text(json.dumps(["weather"]))
    assert E.read_permitted("weather", home) is False


def test_modes(home, monkeypatch):
    assert E.reads_mode({}) == "1"
    assert E.reads_mode({"CRISSA_OUTSIDE_READS": "report"}) == "report"
    assert E.reads_mode({"CRISSA_OUTSIDE_READS": "0"}) == "0"
    monkeypatch.setenv("CRISSA_OUTSIDE_READS", "0")
    assert E.read_permitted("weather", home) is True and not (home / "outside-reads.json").exists()
    monkeypatch.setenv("CRISSA_OUTSIDE_READS", "report")
    lines = []
    monkeypatch.setattr(E, "_say", lambda t: lines.append(t))
    E._REPORTED.clear()
    assert E.read_permitted("weather", home) is True and E.read_permitted("weather", home) is True
    assert lines == ["outside read would wait for permission: weather"]      # once an hour a name
    assert E.read_permitted("weather", home, env={"CRISSA_OUTSIDE_READS": "1"}) is False


# 9 -- may_reach
def test_may_reach(home, monkeypatch):
    for k, v in (("CRISSA_OFFLINE", "1"), ("CRISSA_SEARCH_KILL", "1")):
        ok, _w = E.may_reach("http://127.0.0.1:8000/v1", "x", home=home, env={k: v})
        assert ok is True
    ok, why = E.may_reach("https://wttr.in/x", "w", home=home, env={"CRISSA_OFFLINE": "1"})
    assert ok is False and "offline mode is on" in why
    ok, why = E.may_reach("https://wttr.in/x", "w", home=home, env={"CRISSA_SEARCH_KILL": "1"})
    assert ok is False and "kill-search is on" in why
    ok, why = E.may_reach("https://wttr.in/x", "w", repeating="weather", home=home, env={})
    assert ok is False and "weather" in why
    E.permit_read("weather", True, "panel", home)
    assert E.may_reach("https://wttr.in/x", "w", repeating="weather", home=home, env={})[0] is True
    assert E.may_reach("https://wttr.in/x", "w", home=home, env={})[0] is True


def test_the_lanes_get_refuses_offline_without_opening_anything(home, monkeypatch):
    import urllib.request
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("opened"))
    monkeypatch.setattr(E, "urlopen", lambda *a, **k: pytest.fail("opened"))
    with pytest.raises(KF.Refused) as e:
        KF.get("https://api.github.com/x", "the release tags")
    assert "offline mode is on" in str(e.value).lower()     # build 31: the one question answers first, in its own sentence


# 10 -- view()
def _cfg_file(home):
    p = home / "knowledge"
    p.mkdir(exist_ok=True)
    (p / "sources.json").write_text(json.dumps({"release": {"repos": {"crissa": "https://github.com/acme/crissa",
                                                                     "krew": "https://github.com/acme/krew"}}}))


def test_view_words(home, tmp_path):
    import crissa_outside_reads as OR
    _cfg_file(home)
    _town(home, "Lisbon")
    v = OR.view(home, {}, pack=tmp_path / "pack")
    assert [r["name"] for r in v["rows"]] == ["weather", "release_news", "headline"] and OR.SHOWN == ("weather", "release_news", "headline")
    w, r, _h = v["rows"]
    assert w["text"] == "Weather: Off" and r["text"] == "Release news: Off"
    assert w["hover"].startswith("Off. Press to show the weather on the Wall. Reads https://wttr.in/Lisbon?format=%C+%t about every 15 minutes")
    assert "keeps running until you switch it off here" in w["hover"] and "Lisbon" in w["hover"]
    assert "The weather site sees this computer's internet address." in w["hover"]
    assert "https://github.com/acme/crissa" in r["hover"] and "https://github.com/acme/krew" in r["hover"]
    assert "Sent: nothing of yours" in r["hover"] and "Keeps running until you switch it off here" in r["hover"]
    assert "Check for updates" in r["hover"]
    assert v["state"] == "Nothing is read from outside by itself."
    E.permit_read("weather", True, "panel", home)
    E.permit_read("release_news", True, "panel", home)
    v = OR.view(home, {}, pack=tmp_path / "pack")
    w, r, _h = v["rows"]
    assert w["text"] == "Weather: On" and r["text"] == "Release news: On" and w["on"] and r["on"]
    assert w["hover"].startswith("On since ") and w["hover"].endswith("Press to switch it off.")
    assert "keeps running until you switch it off" in w["hover"] and "keeps running until you switch it off" in r["hover"]
    assert v["state"] == "Keeps running until you switch it off."
    allt = json.dumps(v)
    assert not re.search(r"\b(she|her)\b", allt, re.I) and not re.search(r"\d+\.\d+\.\d+", allt)


def test_view_no_town_disables_the_weather_key(home, tmp_path):
    import crissa_outside_reads as OR
    w = OR.view(home, {}, pack=tmp_path / "pack")["rows"][0]
    assert w["disabled"] is True
    assert w["hover"] == ("No town is saved. Type your town in Setup, then press here. It will read https://wttr.in/ "
                          "with your town's name.")


def test_view_names_the_camera_pages_only_when_a_camera_matches(home, tmp_path, monkeypatch):
    import crissa_outside_reads as OR
    pack = tmp_path / "pack"
    (pack / "config").mkdir(parents=True)
    (pack / "config" / "knowledge-release.json").write_text(json.dumps({"repos": {"crissa": "https://github.com/acme/crissa"}}))
    plain = OR.view(home, {}, pack=pack)["rows"][1]["hover"]
    assert "once a month" not in plain
    (home / "knowledge").mkdir(exist_ok=True)
    cams = SRC.config(home).get("camera", {}).get("cameras") or []
    assert cams, "the shipped camera list"
    model = cams[0]["model"]
    (home / "knowledge" / "state.json").write_text(json.dumps({"sources": {"camera": {"at": 1.0, "ok": True, "note": "%s: 2 page(s) indexed" % model}}}))
    with_cam = OR.view(home, {}, pack=pack)["rows"][1]["hover"]
    assert " With your camera, once a month, also: " in with_cam and cams[0]["pages"][0] in with_cam


def test_the_towns_order_is_the_glances(home, monkeypatch):
    import crissa_outside_reads as OR
    fs = _fs(monkeypatch, home)
    ident = home / "identity"
    ident.mkdir()
    (ident / "site.json").write_text(json.dumps({"location": "Porto"}))
    _town(home, "Lisbon")
    assert OR.town(home, identity=ident) == fs.weather_location() == "Porto"
    (ident / "site.json").unlink()
    assert OR.town(home, identity=ident) == fs.weather_location() == "Lisbon"


# 11 -- the panel
def _panel(monkeypatch, home):
    spec = importlib.util.spec_from_file_location("crissa_panel_reads_t", ROOT / "scripts" / "crissa-panel-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "_state_home", lambda: home)
    return m


def test_the_panel_routes_and_page(home, monkeypatch):
    panel = _panel(monkeypatch, home)
    _town(home)
    code, out = panel.outside_reads_get()
    assert code == 200 and [r["name"] for r in out["rows"]] == ["weather", "release_news", "headline"]
    code, out = panel.outside_reads_post({"name": "weather", "on": True})
    assert code == 200 and out["rows"][0]["on"] is True and E.read_permitted("weather", home) is True
    assert json.loads((home / "outside-reads.json").read_text())["weather"]["by"] == "panel"
    code, out = panel.outside_reads_post({"name": "weather", "on": False})
    assert code == 200 and E.read_permitted("weather", home) is False
    code, out = panel.outside_reads_post({"name": "nonsense", "on": True})
    assert code == 400 and E.read_permitted("headline", home) is False        # a name with no key
    code, out = panel.outside_reads_post({"name": "weather", "on": "yes"})
    assert code == 400
    srv = (ROOT / "scripts" / "crissa-panel-server.py").read_text()
    post = srv.split("def _do_post", 1)[1]
    assert post.index("refused = face_refused(path, body)") < post.index('if path == "/v1/outside-reads"')


def test_the_panel_without_a_town_refuses_the_weather_key(home, monkeypatch):
    panel = _panel(monkeypatch, home)
    code, out = panel.outside_reads_post({"name": "weather", "on": True})
    assert code == 409 and E.read_permitted("weather", home) is False


def test_mode_zero_hides_the_row_404s_both_routes_and_the_page_is_as_before(home, monkeypatch):
    panel = _panel(monkeypatch, home)
    monkeypatch.setenv("CRISSA_OUTSIDE_READS", "0")
    assert panel.outside_reads_get()[0] == 404 and panel.outside_reads_post({"name": "weather", "on": True})[0] == 404
    assert b'id="outsidejs"' not in panel.page_bytes()
    monkeypatch.delenv("CRISSA_OUTSIDE_READS")
    assert b'id="outsidejs"' in panel.page_bytes()


def test_the_page_carries_the_row():
    html = (ROOT / "display" / "crissa-panel.html").read_text()
    a = html.index('id="privOutList"')
    assert 'id="outsideRow"' in html and html.index('id="outsideRow"') > a
    assert 'id="bOutWeather"' in html and 'id="bOutRelease"' in html and "outside reads" in html
    assert (ROOT / "display" / "crissa-panel-outside.js").exists()
    js = (ROOT / "display" / "crissa-panel-outside.js").read_text()
    assert "/v1/outside-reads" in js and "aria-pressed" in js


# 12 -- the Wall's row, the three drawers
@pytest.mark.parametrize("mod", ["house_wall_ascii_render", "house_wall_render"])
def test_the_vitals_row_says_the_weather_is_off(mod):
    src = (ROOT / "lib" / (mod + ".py")).read_text()
    assert 'WEATHER_OFF_WORDS = "weather off: Control Panel"' in src
    assert '"weather off" in str(wx.get("mark")' in src
    m = importlib.import_module(mod)
    assert m.WEATHER_OFF_WORDS == "weather off: Control Panel"


def test_the_browser_wall_says_it_too_and_the_kill_covers_it():
    home = (ROOT / "display" / "voiceonly-home.html").read_text()
    assert "weather off: Control Panel" in home and "/weather off/i.test(wx.mark" in home
    import house_wall_ascii_render as r
    assert r.weather_unset_on() is True


# 13 -- the weather turn
def test_a_weather_question_in_a_turn_still_gets_its_answer(home, monkeypatch):
    from crissa_bridge import ear_bridge as EB
    _town(home)
    off = {"weather": {"ok": False, "text": "", "mark": "weather off (Control Panel, outside reads)"}}
    monkeypatch.setattr(EB, "town_weather", lambda town, fetch=None: "Sunny 70°F" if town == "Lisbon" else "")
    note = EB.weather_note("what's the weather", fetch=lambda u, t: off, home=home)
    assert "They asked about the weather. Right now where they are it is: Sunny 70°F" in note
    assert "never add anything this line does not say" in note
    monkeypatch.setattr(EB, "town_weather", lambda town, fetch=None: "")
    note = EB.weather_note("what's the weather", fetch=lambda u, t: off, home=home)
    assert "not answering" in note


# 14 -- upgrade: a saved town reads OFF
def test_an_upgraded_install_with_a_town_and_no_store_reads_off(home):
    _town(home)
    assert E.read_permitted("weather", home) is False and not (home / "outside-reads.json").exists()


# Setup's words
def test_setup_words_say_where_the_key_is():
    page = (ROOT / "display" / "crissa-init.html").read_text()
    assert "To keep it on the Wall, switch Weather on in the Control Panel." in page
    py = (ROOT / "lib" / "crissa_init.py").read_text()
    assert ("Where is the weather for? Type your town or a postcode. Saving looks it up once at wttr.in. "
            "Skip leaves the Wall's outdoor row empty.") in py
