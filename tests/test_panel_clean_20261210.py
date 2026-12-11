"""The Control Panel's Clean House card (build 28, part B4): server actions clean_survey / clean_remove over the module
(lib/crissa_panel_clean.py) and the page script, read as text (the panel is not driven here: its drive stamp is stale).
Fakes for the module's roots; temp folders only."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_clean_house_20261210 as C  # noqa: E402
import crissa_clean_house as ch  # noqa: E402
import crissa_panel_clean as pc  # noqa: E402

JS = (ROOT / "display" / "crissa-panel-clean.js").read_text(encoding="utf-8")
ON = {"CRISSA_PANEL_CLEAN_HOUSE": "1"}
world = C.world


def test_off_is_the_default_and_both_routes_404():
    assert pc.on({}) is False
    assert pc.panel_get(env={})[0] == 404 and pc.panel_post({"action": "clean_survey"}, env={})[0] == 404


def test_clean_survey_returns_rows_sizes_hovers_and_the_total(world):
    roots, _ = world
    code, out = pc.panel_post({"action": "clean_survey"}, roots=roots, env=ON)
    assert code == 200 and out["ok"]
    rows = {x["id"]: x for x in out["rows"]}
    old = rows["version:render-runner:v0.40.0"]
    assert old["size"] and old["tick"] and "older version" in old["hover"].lower()
    kept = rows["version:render-runner:v0.46.3"]
    assert not kept["tick"] and "In use now" in kept["hover"]
    assert not rows["model:checkpoints/spare.safetensors"]["tick"]            # a model is never ticked for the person
    assert out["freeable"] == ch.survey(roots)["freeable"] and out["freeable_text"].endswith(("KB", "MB", "GB"))


def test_clean_remove_needs_the_confirm_and_removes_only_the_ticked(world):
    roots, _ = world
    code, out = pc.panel_post({"action": "clean_remove", "ids": ["log:old.log"]}, roots=roots, env=ON)
    assert not out["ok"] and (roots.home / "logs" / "old.log").exists()
    code, out = pc.panel_post({"action": "clean_remove", "ids": ["log:old.log"], "confirm": True}, roots=roots, env=ON)
    assert out["ok"] and out["removed"] == ["log:old.log"] and out["freed"] == 300 and not (roots.home / "logs" / "old.log").exists()
    assert all(x["id"] != "log:old.log" for x in out["rows"]) and (roots.home / "logs" / "security.jsonl").exists()


def test_a_model_goes_only_through_model_ids(world):
    roots, _ = world
    spare = roots.models / "checkpoints" / "spare.safetensors"
    pc.panel_post({"action": "clean_remove", "ids": ["model:checkpoints/spare.safetensors"], "confirm": True}, roots=roots, env=ON)
    assert spare.exists()
    code, out = pc.panel_post({"action": "clean_remove", "model_ids": ["model:checkpoints/spare.safetensors"], "confirm": True},
                              roots=roots, env=ON)
    assert out["removed"] == ["model:checkpoints/spare.safetensors"] and not spare.exists()


def test_a_forged_or_non_text_id_and_an_unknown_action_are_harmless(world):
    roots, tp = world
    code, out = pc.panel_post({"action": "clean_remove", "ids": [7, None, "../../x", {"a": 1}], "confirm": True}, roots=roots, env=ON)
    assert out["ok"] and out["removed"] == []
    assert pc.panel_post({"action": "rm_rf"}, roots=roots, env=ON)[1]["ok"] is False


def test_live_roots_reads_nothing_it_is_not_given(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    (h / "agent.json").write_text(json.dumps({"model": "m"}))
    r = pc.live_roots(h, {"CRISSA_HOME": str(h)})
    assert r.home == h and r.install is not None and r.items and r.items[0].base == h / "render" / "runner"
    assert str(r.models).startswith(str(h))
    assert any("agent.json" not in t and '"m"' in t for t in r.config_texts())


def test_the_server_page_is_byte_for_byte_when_off_and_carries_the_card_when_on(tmp_path):
    import test_crissa_panel as base
    m = base.Machine(tmp_path, {"user": {}})
    for rel in ("lib/crissa_panel_clean.py", "display/crissa-panel-clean.js"):
        (m.root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, m.root / rel)
    head = ("sys.argv=['x']; import importlib.util as u; s=u.spec_from_file_location('srv','scripts/crissa-panel-server.py');"
            " mod=u.module_from_spec(s); s.loader.exec_module(mod); import os;")
    code = head + " print(json.dumps([mod.page_bytes().decode('utf-8','replace').count('cleanjs'), mod.clean_get()[0], mod.clean_post({})[0]]))"
    m.env.pop("CRISSA_PANEL_CLEAN_HOUSE", None)
    assert m.py(code) == [0, 404, 404]
    m.env["CRISSA_PANEL_CLEAN_HOUSE"] = "1"          # on: only the page is read here (the routes' work is the module's, tested above)
    assert m.py(head + " print(json.dumps([mod.page_bytes().decode('utf-8','replace').count('cleanjs')]))")[0] == 1
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text()
    assert 'if path == "/v1/clean":\n                return self._json(*clean_get())' in src
    assert 'if path == "/v1/clean":\n                return self._json(*clean_post(body))' in src


def test_the_page_asks_once_lists_models_under_a_fold_and_never_ticks_them():
    assert "Free the ticked room" in JS and '"Remove "+n+" thing"' in JS and "confirm:true" in JS
    assert "<details" in JS or 'el("details")' in JS and "Models (" in JS
    assert "cb.checked=!model&&!!x.tick" in JS                        # a model box starts unticked
    assert "cb.disabled=!x.removable" in JS                            # a kept row cannot be ticked
    assert "model_ids" in JS and "clean_remove" in JS
    assert "confirm(" not in JS.replace("confirm:true", "") and "alert(" not in JS
    import re
    text = re.sub(r"/\*.*?\*/", "", JS, flags=re.S)                 # the file's own comment says "her or she" in a rule
    assert not re.search(r"\b(her|she)\b", text, re.I)
    assert "Freed " in JS
