"""b28 B7 part 2(a): the Control Panel's bottom section takes its heading from the installed plug-in's own name
(lib/crissa_panel_addons.py over the manifest's title, the same name lib/crissa_plugins.installed() lists), and shows nothing
when none is installed. No fixed pack name in the shipped panel settings."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_panel_addons as pa  # noqa: E402
import crissa_plugins as zp  # noqa: E402


def _cfg(folder):
    return {"addons": {"paths": [str(folder)]}}


def _put(folder, pid, title, tile=None, **extra):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (pid + ".json")).write_text(json.dumps(dict({"schema": pa.SCHEMA, "id": pid, "title": title,
                                                           "tiles": [dict({"unit": "x-one.service", "label": "One"}, **(tile or {}))]},
                                                          **extra)))


def test_the_heading_is_the_plug_ins_own_name(tmp_path):
    _put(tmp_path / "panel.d", "acme", "Acme")
    v = pa.view(_cfg(tmp_path / "panel.d"), [{"unit": "x-one.service", "role": "service"}])
    assert v["sections"] == ["Acme services"] and {t["section"] for t in v["tiles"]} == {"Acme services"}


def test_it_is_the_name_the_plug_in_list_gives(tmp_path):
    _put(tmp_path / "panel.d", "acme", "Acme")
    v = pa.view(_cfg(tmp_path / "panel.d"), [{"unit": "x-one.service", "role": "service"}])
    name = zp.installed(tmp_path)[0]["name"]
    assert v["sections"] == [name + " services"]


def test_a_plug_in_that_names_its_own_sections_keeps_them(tmp_path):
    _put(tmp_path / "panel.d", "acme", "Acme", tile={"section": "Acme boards"}, sections=["Acme boards"])
    v = pa.view(_cfg(tmp_path / "panel.d"), [{"unit": "x-one.service", "role": "service"}])
    assert v["sections"] == ["Acme boards"]


def test_with_none_installed_there_is_no_heading(tmp_path):
    v = pa.view(_cfg(tmp_path / "panel.d"), [])
    assert v["sections"] == [] and v["tiles"] == [] and v["installed"] == []


def test_the_shipped_settings_hold_no_pack_name_in_the_section():
    cfg = json.loads((ROOT / "config" / "crissa-panel.json").read_text())
    assert "krew" not in str(cfg["addons"].get("section", "")).lower()
