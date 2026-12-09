"""A27 (cb 12-06): the brain card is ON for a stranger: the presets file is inside the kit (no /data path), the model
folders default to the Hugging Face cache plus <home>/models plus what Setup recorded. Scratch home, no house file."""
import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "lib"))


def _bp(monkeypatch, home, hf):
    for k in ("HOUSE_BRAINS_JSON", "CRISSA_PANEL_BRAIN_DIRS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.setenv("HF_HOME", str(hf))
    import brain_picker
    bp = importlib.reload(brain_picker)
    monkeypatch.setattr(bp, "HOUSE_PRESETS", home / "no-such-house-brains.json")
    monkeypatch.setattr(bp, "PRESETS_PATH", bp.KIT_PRESETS)
    return bp


def test_the_kit_file_has_no_machine_path_and_is_packaged():
    txt = (ROOT / "config" / "crissa-brain-presets.json").read_text()
    assert "/data" not in txt and "/home/" not in txt
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text())
    assert "config/crissa-brain-presets.json" in json.dumps(pk)


def test_the_card_default_is_on():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
    assert d.get("CRISSA_PANEL_BRAIN") == "1"


def test_presets_come_from_the_kit_file_and_resolve_in_the_cache_and_home(monkeypatch, tmp_path):
    home, hf = tmp_path / "home", tmp_path / "hf"
    snap = hf / "hub" / "models--nvidia--Qwen3.8-27B-NVFP4-nvidia" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (home / "models" / "inkling-2-mini-20261129").mkdir(parents=True)
    bp = _bp(monkeypatch, home, hf)
    got = {p["key"]: p["env"]["OPS_MODEL"] for p in bp.presets("ops")}
    assert got["qwen38-27b"] == str(snap)
    assert got["inkling"] == str(home / "models" / "inkling-2-mini-20261129")
    assert not any(v.startswith("/data") for v in got.values())


def test_qwen4_is_the_kit_default_and_names_a_folder(monkeypatch, tmp_path):
    bp = _bp(monkeypatch, tmp_path / "home", tmp_path / "hf")
    ps = {p["key"]: p for p in bp.presets("ops")}
    assert bp.default_key() == "qwen4"
    assert ps["qwen4"]["env"]["OPS_MODEL"] == "Qwen4-35B-A3B-NVFP4"
    assert ps["qwen4"]["default"] is True and ps["qwen38-27b"]["default"] is False


def test_a_model_nothing_holds_stays_a_name(monkeypatch, tmp_path):
    bp = _bp(monkeypatch, tmp_path / "home", tmp_path / "hf")
    assert {p["key"]: p["env"]["OPS_MODEL"] for p in bp.presets("ops")}["qwen38-27b"] == "Qwen3.8-27B-NVFP4-nvidia"


def test_a_folder_setup_recorded_is_searched(monkeypatch, tmp_path):
    home = tmp_path / "home"
    (home / "endpoints.d").mkdir(parents=True)
    store = tmp_path / "mymodels"
    (store / "Qwen3.8-27B-NVFP4-nvidia").mkdir(parents=True)
    (home / "endpoints.d" / "local.json").write_text(json.dumps({"url": "http://127.0.0.1:8000/v1", "model": str(store / "other")}))
    (store / "other").mkdir()
    bp = _bp(monkeypatch, home, tmp_path / "hf")
    assert {p["key"]: p["env"]["OPS_MODEL"] for p in bp.presets("ops")}["qwen38-27b"] == str(store / "Qwen3.8-27B-NVFP4-nvidia")


def test_the_house_file_still_wins_in_the_house(monkeypatch, tmp_path):
    monkeypatch.delenv("HOUSE_BRAINS_JSON", raising=False)
    import brain_picker
    bp = importlib.reload(brain_picker)
    assert bp.PRESETS_PATH == (bp.HOUSE_PRESETS if bp.HOUSE_PRESETS.exists() else bp.KIT_PRESETS)
