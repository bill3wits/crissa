"""b28 R3 (kit half): the Krew model box offers the kit's own brain presets, the 27B dense one first, and names no machine
path. A preset that is not on this computer is a row with its tested repo (the box's Pull), never a download here."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_panel_krew_models as km  # noqa: E402


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _list_every_model(monkeypatch):
    """These tests use tiny stand-in weights; the size filter (tests/test_krew_models_min_size_20261210.py) is off here."""
    monkeypatch.setenv("CRISSA_KREW_MODELS_MIN_GB", "0")


def _card(argv, timeout=5.0):
    return "24000, 1000, 23000\n" if "memory.total" in " ".join(argv) else ""


def _hub(tmp_path, names):
    hub = tmp_path / "hub"
    for org_name in names:
        snap = hub / ("models--" + org_name.replace("/", "--")) / "snapshots" / "abc"
        snap.mkdir(parents=True)
        (snap / "config.json").write_text(json.dumps({"architectures": ["Qwen3ForCausalLM"]}), encoding="utf-8")
        (snap / "model.safetensors").write_bytes(b"\0" * 2048)
    return hub


def test_the_27b_dense_preset_is_first_even_when_it_is_not_on_the_computer(tmp_path):
    hub = _hub(tmp_path, ["Org/Aardvark-LM"])
    v = km.view(tmp_path / "home", roots=[hub], run=_card, port_n=8005)
    first = v["models"][0]
    assert first["preset"] == "qwen38-27b" and first["present"] is False
    assert first["repo"] == "nvidia/Qwen3.8-27B-NVFP4" and first["label"] == "Qwen3.8 27B dense"
    assert first["path"].startswith("preset:")
    ids = [r.get("preset") for r in v["models"] if r.get("preset")]
    assert ids[0] == "qwen38-27b" and "qwen4" in ids
    assert v["models"][-1]["label"] == "Aardvark-LM"


def test_a_preset_that_is_on_disk_is_the_row_on_disk_and_sorts_first(tmp_path):
    hub = _hub(tmp_path, ["Org/Aardvark-LM", "nvidia/Qwen3.8-27B-NVFP4"])
    v = km.view(tmp_path / "home", roots=[hub], run=_card, port_n=8005)
    first = v["models"][0]
    assert first["preset"] == "qwen38-27b" and first["present"] is True and "snapshots" in first["path"]
    assert [r["repo"] for r in v["models"]].count("nvidia/Qwen3.8-27B-NVFP4") == 1


def test_nothing_in_the_view_names_a_machine_path_and_the_choice_refuses_a_preset_row(tmp_path):
    hub = _hub(tmp_path, [])
    v = km.view(tmp_path / "home", roots=[hub], run=_card, port_n=8005)
    assert "/data" not in json.dumps(v) and "/home/" not in json.dumps(v)
    home = tmp_path / "state"
    (home / "panel.d").mkdir(parents=True)
    (home / "panel.d" / "krew.json").write_text(json.dumps({"id": "krew", "tiles": []}), encoding="utf-8")
    r = km.write_choice("preset:qwen38-27b", home, roots=[hub], run=_card, port_n=8005, unit_dir=tmp_path / "u")
    assert r["ok"] is False and not (tmp_path / "u").exists()
