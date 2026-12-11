"""D4: CRISSA_RENDER_CREATIVE ships OFF. The kit has no tool that makes a picture brief (the owner's own box keeps the switch
on by his own drop-in), so with it off nothing on the Render page may point at one: no inbox rows, no 'From the agent'
block, no file / use action. With it on, as before. NO CARD, NO NETWORK."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_render_page as rp  # noqa: E402
import crissa_tuning as T  # noqa: E402

DEFAULTS = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
PAGE = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")


def test_the_default_is_off_with_its_why():
    assert DEFAULTS["env"].get("CRISSA_RENDER_CREATIVE") == "0"
    assert "off" in DEFAULTS["why"]["CRISSA_RENDER_CREATIVE"].lower()


def test_a_stock_install_has_the_page_on_and_creative_off(tmp_path):
    env = {"CRISSA_HOME": str(tmp_path / "home")}
    T.apply(env)
    assert rp.on(env) and not rp.creative_on(env)
    from crissa_bridge import render_call
    assert not render_call.creative_on(env)


def _job(home):
    d = Path(home) / "creative" / "jobs"
    d.mkdir(parents=True)
    (d / "a.json").write_text(json.dumps({"id": "a", "brief": "a lighthouse at dusk"}))


def test_off_means_no_brief_row_no_block_no_action(tmp_path):
    env = {"CRISSA_HOME": str(tmp_path / "home"), "CRISSA_RENDER_PAGE": "1"}
    _job(env["CRISSA_HOME"])
    v = rp.view(h=Path(env["CRISSA_HOME"]), env=env, free=40, updates=[], engine_updates=[])
    assert v["creative"] is False and v["inbox"] == []
    assert "hidden = !v.creative" in PAGE                # the page hides the whole 'From the agent' block on that flag
    got = rp.act("file", {"brief": "x"}, Path(env["CRISSA_HOME"]), env=env)
    assert got["ok"] is False and "CRISSA_RENDER_CREATIVE" in got["error"]


def test_on_is_as_today(tmp_path):
    env = {"CRISSA_HOME": str(tmp_path / "home"), "CRISSA_RENDER_PAGE": "1", "CRISSA_RENDER_CREATIVE": "1"}
    _job(env["CRISSA_HOME"])
    v = rp.view(h=Path(env["CRISSA_HOME"]), env=env, free=40, updates=[], engine_updates=[])
    assert v["creative"] is True and [x["id"] for x in v["inbox"]] == ["a"]
