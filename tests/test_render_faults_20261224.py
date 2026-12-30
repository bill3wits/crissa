"""b31 J13: five render-page faults from the 12-24 scan (A chip that promises a face rest nothing does; B the From line;
C engine-file Pull ignores offline mode; D a runner refusal as a number; F the Keep hover). No card, no runner, no network."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_render_comfy as rc  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_pull as rpull  # noqa: E402
import crissa_render_runner as rr  # noqa: E402

PAGE = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")


# ---- A ---------------------------------------------------------------------------------------------------------------
def _face_row(env=None):
    rows = {e["id"]: e for e in rp.engines(21.0, env=dict({"CRISSA_RENDER_FACE_GIB": "13"}, **(env or {})))["engines"]}
    return rows["qwen-image-2512"]


def test_a_face_row_is_not_a_promise():
    r = _face_row()
    assert r["fit"] == "face" and r["can_rest"] is False
    assert "not enough room" in r["why"].lower() and "cannot step them down yet" in r["why"]     # names no key that does not exist
    assert "fits if" not in r["why"].lower()


def test_a_fitting_row_needs_no_rest():
    rows = {e["id"]: e for e in rp.engines(21.0)["engines"]}
    assert rows["sdxl"]["can_rest"] is True              # fits outright: clickable as ever


def test_a_face_row_is_the_old_promise_with_the_switch_off():
    r = _face_row({"CRISSA_RENDER_FACE_CHIP_HONEST": "0"})
    assert r["can_rest"] is True and r["why"] == "Fits with the agent's face on tiles while it draws."


def test_the_page_only_clicks_a_row_that_can_rest():
    assert "e.can_rest" in PAGE
    assert "fits if the agent's face rests" not in PAGE


# ---- B ---------------------------------------------------------------------------------------------------------------
def test_from_line_names_the_newest_release_page_when_the_press_takes_the_newest(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_RENDER_NEWEST_RUNNER", raising=False)
    st = rr.status(tmp_path)
    assert st["state"] == "missing"
    assert st["source"] != rr.source_url() and st["source"].endswith("/releases")
    assert rr.pin()["repo"] in st["source"]


def test_from_line_is_the_tested_pin_when_the_choice_is_off(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_RENDER_NEWEST_RUNNER", "0")
    assert rr.status(tmp_path)["source"] == rr.source_url()


def test_from_line_switch_off_is_the_old_line(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_RENDER_NEWEST_RUNNER", "1")
    monkeypatch.setenv("CRISSA_RENDER_FROM_TRUE", "0")
    assert rr.status(tmp_path)["source"] == rr.source_url()


# ---- C ---------------------------------------------------------------------------------------------------------------
def test_engine_file_pull_refuses_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    row = {"engine": "sdxl", "label": "SDXL", "files": []}
    monkeypatch.setattr(rpull, "row_for", lambda *_a, **_k: row)
    got = rpull.start("sdxl", tmp_path, env={"CRISSA_OFFLINE": "1"}, ticked=True)
    assert got["ok"] is False and "offline" in got["error"].lower()


def test_engine_file_pull_offline_switch_off(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(rpull, "row_for", lambda *_a, **_k: {"engine": "sdxl", "label": "SDXL"})
    monkeypatch.setattr(rpull, "check", lambda *a, **k: called.append(1) or ([], 0, 0))
    got = rpull.start("sdxl", tmp_path, env={"CRISSA_OFFLINE": "1", "CRISSA_RENDER_PULL_OFFLINE": "0"}, ticked=True)
    assert called and got["ok"] is True


# ---- D ---------------------------------------------------------------------------------------------------------------
def test_refusal_text_to_plain_words():
    w = rc.refusal_words("REFUSED: MemAvailable 20 GB is under 35 GB\n", 4, {})
    assert "20 GB" in w and "35 GB" in w and "code 4" not in w
    assert "CRISSA_RENDER_MEM_FLOOR_GB" in w or "render-runner.json" in w     # says where the figure comes from
    assert "already in use" in rc.refusal_words("REFUSED: port 8460 is already in use", 2, {})
    assert "another picture" in rc.refusal_words("REFUSED: you do not hold the card lock. Run: x", 3, {}).lower() or \
        "lock" in rc.refusal_words("REFUSED: you do not hold the card lock. Run: x", 3, {}).lower()
    assert "code 9" in rc.refusal_words("", 9, {})                               # nothing said: the old line


def test_refusal_switch_off_is_the_old_line():
    assert rc.refusal_words("REFUSED: x", 4, {"CRISSA_RENDER_RUNNER_REASON": "0"}) == "ComfyUI did not come up (its runner ended, code 4)."


def test_the_floor_is_a_stated_value(tmp_path):
    cfg = json.loads((ROOT / "config" / "crissa-render-runner.json").read_text())
    assert "mem_avail_min_note" in cfg
    assert rc.mem_floor_env({"CRISSA_RENDER_MEM_FLOOR_GB": "20"}) == "20"
    assert rc.mem_floor_env({}) == ""


# ---- F ---------------------------------------------------------------------------------------------------------------
def test_keep_hover_names_the_folder(tmp_path):
    v = rp.view(tmp_path, free=None, updates=[], engine_updates=[])
    assert v["keep_dir"] == str(tmp_path / "render" / "kept")
    assert "keep_dir" in PAGE and "Saved to your renders folder." not in PAGE
