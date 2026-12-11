"""RENDER ON BY DEFAULT in build 26 (plan item 5 of PLAN-20261205-render-included-in-26.md; his decision 12-05: "We can wait
on build until render is included"). The shipped wall defaults turn the Render page, its comfy engine, her creative briefs,
both pulls, the face hold and the Krew button ON for a stranger; no card = a grey row with the reason in the hover and NO
pull offered; no visible word says her. NO NETWORK, NO CARD."""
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
KEYS = ["CRISSA_RENDER_PAGE", "CRISSA_RENDER_COMFY", "CRISSA_RENDER_PULL",
        "CRISSA_RENDER_RUNNER_PULL", "CRISSA_RENDER_FACE_HOLD", "CRISSA_KREW_BUTTON"]


def test_every_render_default_is_on_with_its_why():
    for k in KEYS:
        assert DEFAULTS["env"].get(k) == "1", k
        assert k in DEFAULTS["why"], k


def test_a_fresh_install_gets_them_and_the_modules_read_them():
    env = {}
    out = T.apply(env)
    assert not out["problems"]
    for k in KEYS:
        assert env.get(k) == "1", k
    from crissa_bridge import render_call
    import crissa_render_comfy as rc, crissa_render_pull as pu, crissa_render_runner as rr, crissa_krew_button as kb
    assert rp.on(env) and not rp.creative_on(env) and rp.face_hold_on(env)   # creative ships off (b28 D4)
    assert render_call.on(env) and not render_call.creative_on(env)
    assert rc.on(env) and pu.on(env) and rr.on(env) and kb.on(env)


def test_the_persons_own_off_wins_and_the_kill_works():
    env = {"CRISSA_RENDER_PAGE": "0"}
    T.apply(env)
    assert env["CRISSA_RENDER_PAGE"] == "0" and not rp.on(env)
    env2 = {"CRISSA_WALL_DEFAULTS": "0"}
    T.apply(env2)
    assert not rp.on(env2)


def test_stub_and_house_engines_stay_off():
    env = {}
    T.apply(env)
    assert not rp.stub_on(env) and not rp.house_engines_on(env)


def _on_env(tmp_path):
    env = {"CRISSA_HOME": str(tmp_path / "home")}
    T.apply(env)
    return env


def test_no_card_is_a_grey_row_with_its_reason_and_no_pull_offered(tmp_path):
    env = _on_env(tmp_path)
    d = rp.engines(None, env, h=tmp_path / "home", wait=False)
    rows = [e for e in d["engines"] if e.get("kind") == "comfy"]
    assert rows
    for e in rows:
        assert e["fit"] == "nocard" and not e["wired"]
        assert "graphics card" in e["why"]
        assert "pull" not in e and "runner" not in e      # nothing to press, nothing downloaded without a click


def test_with_a_card_and_no_runner_the_row_offers_the_pull_behind_a_tick(tmp_path):
    env = _on_env(tmp_path)
    d = rp.engines(40.0, env, h=tmp_path / "home", wait=False)
    e = [r for r in d["engines"] if r.get("kind") == "comfy"][0]
    assert not e["wired"] and e["runner"]["state"] in ("missing", "failed") and e["runner"]["tick"]


def test_the_render_key_hover_names_no_pronoun(tmp_path, monkeypatch):
    import crissa_menu as M
    env = _on_env(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    v = M.render_view("http://127.0.0.1:1", tmp_path / "home")
    text = json.dumps(v["render"]).lower()
    assert " her " not in " " + text.replace(".", " ").replace('"', " ") + " "
