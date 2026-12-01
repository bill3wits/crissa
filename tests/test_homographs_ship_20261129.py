"""Her homographs' table ships and is found where the kit looks (integrator for foreman ff, 2026-11-29): the crissa-avatar
package carries config/speak-homographs.json beside lib/speakable.py, and lib/speakable.py, laid out as the export lays
the pack (lib/ and config/ under one root), loads the table by its own path resolution. Model-free, no ports."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _export():
    spec = importlib.util.spec_from_file_location("crissa_export_homographs", ROOT / "scripts" / "crissa-export.py")
    X = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(X)
    return X


def test_the_player_package_carries_the_table_beside_speakable():
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text())["packages"]["crissa-avatar"]
    assert "config/speak-homographs.json" in pk["files"]
    X = _export()
    pkgs = json.loads((ROOT / "config" / "crissa-packages.json").read_text())["packages"]
    paths, refusals = X.resolve_code(pkgs, "crissa-avatar")                  # what the export takes for the player pack
    assert "config/speak-homographs.json" in paths and "lib/speakable.py" in paths, refusals


def test_speakable_laid_out_as_the_pack_finds_its_table(tmp_path, monkeypatch):
    (tmp_path / "lib").mkdir()
    (tmp_path / "config").mkdir()
    shutil.copy2(ROOT / "lib" / "speakable.py", tmp_path / "lib" / "speakable.py")
    shutil.copy2(ROOT / "config" / "speak-homographs.json", tmp_path / "config" / "speak-homographs.json")
    monkeypatch.delenv("HOUSE_SPEAK_HOMOGRAPHS_FILE", raising=False)
    spec = importlib.util.spec_from_file_location("speakable_laid_out", tmp_path / "lib" / "speakable.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    table = S._homograph_table()
    assert table, "the table did not load from <pack>/config"
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.apply_homographs("Please read it to me.") != "Please read it to me."
