"""b28 A3 item 1: one function answers which add-on manifests are installed, and it reads both folders.

The Krew installer writes <state>/panel.d/krew.json; the tools pack writes <state>/addons.d/crissa-tools.json. The panel's
Krew detection used to look only in addons.d, so a person with the published Krew pack never got the Krew model box."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_panel_addons as pa  # noqa: E402


def _put(home: Path, folder: str, name: str, body: dict) -> None:
    (home / folder).mkdir(parents=True, exist_ok=True)
    (home / folder / name).write_text(json.dumps(body), encoding="utf-8")


KREW = {"schema": "crissa-panel-addon/v1", "id": "krew", "title": "Krew", "tiles": []}


def test_pack_in_panel_d_only_is_found(tmp_path):
    _put(tmp_path, "panel.d", "krew.json", KREW)
    assert [m["id"] for m in pa.installed_manifests(tmp_path)] == ["krew"]
    assert pa.is_installed(tmp_path, "krew")


def test_pack_in_addons_d_only_is_found(tmp_path):
    _put(tmp_path, "addons.d", "krew.json", {"id": "krew"})
    assert pa.is_installed(tmp_path, "krew")


def test_pack_in_both_folders_is_one_entry(tmp_path):
    _put(tmp_path, "panel.d", "krew.json", KREW)
    _put(tmp_path, "addons.d", "krew.json", {"id": "krew"})
    rows = pa.installed_manifests(tmp_path)
    assert [m["id"] for m in rows] == ["krew"]
    assert rows[0]["folder"] == "panel.d"          # the panel's own folder wins


def test_neither_folder_means_not_installed(tmp_path):
    assert pa.installed_manifests(tmp_path) == []
    assert not pa.is_installed(tmp_path, "krew")
    assert not pa.is_installed(None, "krew")


def test_a_broken_manifest_is_skipped_not_fatal(tmp_path):
    (tmp_path / "panel.d").mkdir()
    (tmp_path / "panel.d" / "krew.json").write_text("{nope", encoding="utf-8")
    _put(tmp_path, "addons.d", "other.json", {"id": "other"})
    assert [m["id"] for m in pa.installed_manifests(tmp_path)] == ["other"]
    assert not pa.is_installed(tmp_path, "krew")


def test_the_panel_server_asks_that_one_function():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    body = src.split("def _krew_pack_present", 1)[1].split("\ndef ", 1)[0]
    assert "is_installed" in body
    assert '"addons.d"' not in body
