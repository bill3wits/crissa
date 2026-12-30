"""Render with Crissa, the smallest first version (build 26, lib/crissa_render_page.py; CRISSA_RENDER_PAGE, dark).
Design share DESIGN-20261205-render-with-crissa.md; the mock he passed RENDER-MOCK-20261205.html. No card is touched:
the card's free memory is passed in, and only the stub engine draws."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_render_page as rp  # noqa: E402

ON = {"CRISSA_RENDER_PAGE": "1", "CRISSA_RENDER_STUB": "1"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    for k in ("CRISSA_RENDER_PAGE", "CRISSA_RENDER_STUB", "CRISSA_RENDER_HOUSE_ENGINES", "CRISSA_RENDER_DAILY"):
        monkeypatch.delenv(k, raising=False)
    for k, v in ON.items():
        monkeypatch.setenv(k, v)
    return tmp_path


def _open(h):
    rp.set_presence({"state": "open"}, h)


# ---- the switch ------------------------------------------------------------------------------------------------------
def test_off_by_default_no_key_no_tool(monkeypatch):
    monkeypatch.delenv("CRISSA_RENDER_PAGE", raising=False)
    assert rp.on() is False
    import crissa_menu
    assert crissa_menu.render_view("http://127.0.0.1:8100") == {}
    from crissa_bridge import render_call
    assert render_call.tools() == [] and not render_call.handles("render")


def test_the_conductor_answers_only_with_the_switch_on():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert 'if crissa_render_page.on() and (head in ("/render", "/render/") or head.startswith("/v1/render")):' in src
    assert 'if crissa_render_page.on() and head in ("/v1/render", "/v1/render/presence"):' in src


# ---- engines and the card ------------------------------------------------------------------------------------------------
def test_a_stranger_sees_only_the_openly_licensed_engines(env):
    ids = [e["id"] for e in rp.engines(80.0, env={"CRISSA_RENDER_STUB": "0"})["engines"]]
    assert ids == ["sdxl", "qwen-image-2512", "wan22-t2i"]
    house = [e["id"] for e in rp.engines(80.0, env={"CRISSA_RENDER_HOUSE_ENGINES": "1"})["engines"]]
    assert "flux2-turbo" in house and "nemotron-labs-image" in house
    ev = [e for e in rp.engines(80.0, env={"CRISSA_RENDER_HOUSE_ENGINES": "1"})["engines"] if e["id"] == "nemotron-labs-image"][0]
    assert ev.get("eval_only") is True


def test_the_card_check_marks_each_engine(env):
    rows = {e["id"]: e for e in rp.engines(21.0, env={"CRISSA_RENDER_FACE_GIB": "13", "CRISSA_RENDER_STUB": "1"})["engines"]}
    assert rows["sdxl"]["fit"] == "fits"                 # 10 + 4 <= 21
    assert rows["qwen-image-2512"]["fit"] == "face"      # 30 + 4 <= 21 + 13
    assert rows["wan22-t2i"]["fit"] == "no" and "the agent's brain off the card" in rows["wan22-t2i"]["why"]
    assert "cannot step them down yet" in rows["qwen-image-2512"]["why"]      # b31 J13 A: no promise nothing keeps
    big = {e["id"]: e for e in rp.engines(42.1, env={"CRISSA_RENDER_HOUSE_ENGINES": "1", "CRISSA_RENDER_FACE_GIB": "10.9"})["engines"]}
    assert big["nemotron-labs-image"]["fit"] == "no" and "the agent's brain off the card" in big["nemotron-labs-image"]["why"]
    assert big["wan22-t2i"]["fit"] == "face"             # 40 + 4 headroom > 42.1: with her face on tiles (53 free)
    assert big["wan22-t2i"]["why"].startswith("Not enough room on the card now")
    assert big["sdxl"]["fit"] == "fits"                  # 10 + 4 <= 42.1
    edge = {e["id"]: e for e in rp.engines(13.9, env={"CRISSA_RENDER_FACE_GIB": "0"})["engines"]}
    assert edge["sdxl"]["fit"] == "no"                   # 13.9 < 10 + 4: the headroom counts
    assert all(rp.TILES_WORDS in e["hover"] for e in big.values() if e["id"] != "stub")
    assert rows["stub"]["fit"] == "fits" and rows["stub"]["wired"]
    none = {e["id"]: e for e in rp.engines(None, env={"CRISSA_RENDER_STUB": "1"})["engines"]}
    assert none["sdxl"]["fit"] == "nocard" and "No graphics card" in rp.engines(None, env={})["card"]
    assert none["stub"]["fit"] == "fits"


def test_no_real_engine_draws_in_this_version(env):
    h = env
    _open(h)
    rp.act("engine", {"engine": "sdxl"}, h, free=80.0)
    got = rp.act("make", {"brief": "a red cup"}, h, free=80.0)
    assert got["ok"] is False and "not wired" in got["error"]


# ---- the versions --------------------------------------------------------------------------------------------------------
def test_make_again_change_keep_and_every_version_lands_in_order(env):
    h = env
    _open(h)
    a = rp.act("make", {"brief": "a quiet desk", "reason": "his words"}, h, free=None)
    b = rp.act("again", {}, h, free=None)
    c = rp.act("change", {"change": "warmer light"}, h, free=None)
    d = rp.load(h)
    assert [v["n"] for v in d["versions"]] == a["made"] + b["made"] + c["made"] == [1, 2, 3]
    assert d["versions"][1]["brief"] == "a quiet desk"
    assert d["versions"][2]["brief"] == "a quiet desk warmer light" and d["versions"][2]["base"] == 2
    assert d["reason"] == "his words"
    for n in (1, 2, 3):
        assert rp.image_bytes(n, h)[:8] == b"\x89PNG\r\n\x1a\n"
    k = rp.act("keep", {"n": 2}, h)
    assert k["kept"] == 2 and (rp.folder(h) / "kept" / "0002.png").exists()
    assert rp.load(h)["versions"][1]["verdict"] == "keep"


def test_samples_and_a_pick_makes_the_next_version(env):
    h = env
    _open(h)
    got = rp.act("make", {"brief": "a chair", "samples": 4}, h)
    assert len(got["made"]) == 4 and len(rp.load(h)["samples"]) == 4
    rp.act("pick", {"n": got["made"][2]}, h)
    d = rp.load(h)
    assert d["samples"] == [] and d["versions"][-1]["n"] == got["made"][2]


def test_nothing_to_make_says_so(env):
    h = env
    _open(h)
    assert "first" in rp.act("make", {}, h)["error"]
    assert "Nothing" in rp.act("again", {}, h)["error"]
    assert rp.act("explode", {}, h)["ok"] is False


# ---- alone in the dark ----------------------------------------------------------------------------------------------------
def test_alone_she_asks_once_a_session_and_keeps_a_daily_limit(env, monkeypatch):
    h = env
    monkeypatch.setenv("CRISSA_RENDER_DAILY", "2")
    got = rp.act("make", {"brief": "a cup", "by": "crissa"}, h)
    assert got["ok"] is False and got["ask"] is True
    assert rp.act("arm", {"by": "crissa"}, h)["ok"]
    assert rp.act("make", {"brief": "a cup", "by": "crissa"}, h)["ok"]
    assert rp.act("again", {"by": "crissa"}, h)["ok"]
    assert "limit" in rp.act("again", {"by": "crissa"}, h)["error"]
    _open(h)                                            # with the page open he is there: no ask, no limit
    assert rp.act("again", {"by": "crissa"}, h)["ok"]


# ---- one presence -----------------------------------------------------------------------------------------------------------
def test_presence_carries_no_place_and_a_dead_page_is_left(env):
    h = env
    t = 1000.0
    rp.set_presence({"state": "full", "place": {"x": 10, "y": 20, "w": 240, "h": 150}}, h, now=t)
    p = rp.presence(rp.load(h), now=t + 1)
    assert p["state"] == "full" and "place" not in p and "place" not in rp.load(h)["presence"]
    assert rp.presence(rp.load(h), now=t + rp.STALE_S + 0.5)["state"] == "left"      # killed page: no beat
    assert rp.set_presence({"state": "huge"}, h)["ok"] is False


def test_a_job_on_the_card_puts_her_face_on_tiles_and_one_runs_at_a_time(env):
    h = env
    _open(h)
    d = rp.load(h)
    d["job"] = {"engine": "sdxl", "face": rp.JOB_FACE, "started": 1.0}       # a real engine's job still drawing
    rp.save(d, h)
    assert rp.view(h, free=None)["job"]["face"] == "tiles for this job"
    got = rp.act("make", {"brief": "a cup"}, h, free=None)
    assert got["ok"] is False and "One picture at a time" in got["error"]
    d["job"] = None
    rp.save(d, h)
    assert rp.act("make", {"brief": "a cup"}, h, free=None)["ok"]
    assert rp.load(h)["job"] is None                                         # the stub is done at once
    page = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    assert '"  The agent\'s face: " + job.face' in page


def test_the_menu_carries_the_key_and_the_presence(env):
    import crissa_menu
    v = crissa_menu.render_view("http://127.0.0.1:8100", env)
    assert v["render"]["url"] == "http://127.0.0.1:8100/render" and v["render"]["hover"]
    assert v["render_presence"]["state"] == "left"


def test_the_glass_hides_her_window_once_and_goes_back():
    import wall_qt_render_presence as R
    assert R.is_full({"state": "full"}) and not R.is_full({"state": "open"}) and not R.is_full(None)
    act, hidden, before = R.step(False, "face", True)
    assert act == "hide" and hidden is True and before == "face"
    assert R.step(True, "black", True)[0] == ""                       # stays hidden, no second hide
    act, hidden, _ = R.step(True, "black", False)
    assert act == "back" and hidden is False
    assert R.step(False, "home", False)[0] == ""
    assert R.on({"HOUSE_WALL_QT_RENDER_PRESENCE": "0"}) is False
    src = (ROOT / "lib" / "wall_qt_black.py").read_text(encoding="utf-8")
    seg = src[src.index("def _render_tick"):src.index("def _look_tick")]
    assert "p.hide()" in seg and ".move(" not in seg and ".resize(" not in seg      # hidden, never parked or sized


def test_the_wall_page_goes_black_while_render_is_full():
    page = (ROOT / "display" / "crissa-wall.html").read_text(encoding="utf-8")
    assert "function renderPresence(p)" in page and 'fetch("/v1/render/presence"' in page
    assert 'v2Glass({op: "state", state: "black"})' in page and "renderCover(true)" in page


def test_her_box_is_fixed_under_the_viewer_and_drawn_only_while_full():
    page = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    assert 'const want = state === "full" && R.draws;' in page
    assert '"/v1/render/presence"' in page and "sendBeacon" in page
    assert page.index('id="big"') < page.index('id="her"') < page.index('id="strip"')   # attached under the viewer
    assert "--her-w:220px" in page and "aspect-ratio:16/9" in page and "pointer-events:none" in page
    box = page[page.index('<div class="her" id="her"'):]
    assert box.index("</div>") < (box.index("<button") if "<button" in box else 10**9)   # no controls inside it
    assert "place()" not in page and "pip" not in page


def test_every_control_on_the_page_has_a_hover():
    import re
    page = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    body = page.split("<body>", 1)[1].split("<script>", 1)[0]
    for tag in re.findall(r"<(?:button|textarea)\b[^>]*>", body):
        assert "title=" in tag, tag


# ---- her tool ---------------------------------------------------------------------------------------------------------------
def test_her_tool_posts_each_verb_and_says_what_happened(env):
    from crissa_bridge import render_call as rc
    assert rc.handles("render") and rc.tools()[0]["function"]["name"] == "render"
    sent = []

    def post(url, body):
        sent.append((url, body))
        return {"ok": True, "made": [4]}
    out = rc.run("render", {"verb": "make", "prompt": "a cup", "reason": "short"}, "http://127.0.0.1:8100", post=post)
    assert sent[0] == ("http://127.0.0.1:8100/v1/render",
                       {"action": "make", "by": "crissa", "brief": "a cup", "reason": "short"})
    assert "version 4" in out
    assert rc.words_of({"ok": False, "ask": True, "error": "May I?"}).startswith("Ask him first")
    assert rc.body_of({"verb": "change", "change": "warmer"}) == {"action": "change", "by": "crissa", "change": "warmer"}
    assert "verb is" in rc.run("render", {"verb": "delete"}, "http://x", post=post)


def test_her_tool_is_offered_and_its_answer_is_said():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "display_call.py").read_text(encoding="utf-8")
    assert "render_call.tools()" in src and "render_call.handles(c[\"name\"])" in src
    eb = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert "render_call.handles(c.get(\"name\"))" in eb
