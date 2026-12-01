"""Show Krew (the User 2026-11-09: "separate out any Krew only services as invisible with a toggle for interested
parties. That plugin could itself turn those on with same flag"): default off, POST /v1/settings turns it on, the
environment wins, krew's installer writing the same key into panel.json is honoured, and the lamp never counts a
hidden tile."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import crissa_panel_conf as conf  # noqa: E402
import test_crissa_panel as base  # noqa: E402
import test_crissa_panel_addons as addons_t  # noqa: E402


def test_default_off_and_the_file_and_the_env(tmp_path):
    p = tmp_path / "panel.json"
    assert conf.settings({}, p) == {"show_krew": False}
    p.write_text(json.dumps({"port": 8097, "show_krew": True}))           # krew's installer writes this key
    assert conf.settings({}, p)["show_krew"] is True
    assert conf.settings({"CRISSA_PANEL_KREW_SHOW": "0"}, p)["show_krew"] is False
    assert conf.settings({"CRISSA_PANEL_KREW_SHOW": "1"}, tmp_path / "none.json")["show_krew"] is True


def test_set_setting_keeps_every_other_key_and_refuses_unknown(tmp_path):
    p = tmp_path / "panel.json"
    p.write_text(json.dumps({"port": 8197, "tiles": [{"unit": "x"}]}))
    assert conf.set_setting("show_krew", "on", {}, p)["show_krew"] is True
    d = json.loads(p.read_text())
    assert d == {"port": 8197, "tiles": [{"unit": "x"}], "show_krew": True}
    with pytest.raises(ValueError):
        conf.set_setting("port", 1, {}, p)


def test_over_http_hidden_by_default_then_shown(tmp_path):
    m = base.Machine(tmp_path, addons_t.addon_units(tmp_path / "install"))
    m.env.pop("CRISSA_PANEL_KREW_SHOW", None)
    addons_t.install(m)
    s = base.Server(m)
    try:
        d = s.get("/v1/services")
        assert not [r for r in d["services"] if r.get("addon") == "krew"]
        krew = [a for a in d["areas"] if a["id"] == "krew"][0]
        assert krew["shown"] is False and krew["held"] >= 4
        assert not [a for a in d["fleet"]["attention"]["asks"] if str(a["unit"]).startswith("agent-")]
        assert s.get("/v1/settings")["settings"] == {"show_krew": False}
        code, out = s.post("/v1/settings", {"show_krew": True})
        assert code == 200 and out["settings"]["show_krew"] is True
        assert json.loads((m.state / "panel.json").read_text())["show_krew"] is True
        d = s.get("/v1/services")
        assert [r for r in d["services"] if r.get("addon") == "krew"]
        assert [a for a in d["areas"] if a["id"] == "krew"][0]["shown"] is True
        code, out = s.post("/v1/settings", {"port": 1})
        assert code == 400 and "port" in out["error"]
    finally:
        s.stop()
