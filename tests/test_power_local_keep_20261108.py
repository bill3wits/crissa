"""A person's own keep list for All OS Off (2026-11-08, the User via 1c): the house kept its store host, tunnel and site up when Off
(lib/house_os_power SITE_KEEP, the User 10-26 "Keep the site, tunnel and store host up when the house is Off. Agree."), the kit's switch
kept only its panel. `<state home>/power.local.json` {"keep": {"<unit>": "<why>"}} carries the same protection in the product's form.
Kill CRISSA_POWER_LOCAL_KEEP=0 (CRISSA_POWER_LOCAL_KEEP in the kit)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_os_power as P  # noqa: E402

SITE = {"zoeyos-site.service": "the public site (crissa.ai, zoeyos.dev) - the landing on :8204",
        "cloudflared-zoeyos.service": "the tunnel that carries the public site and the store to the internet",
        "house-clip-doctor.service": "the store host (store.zoeyos.dev: packs, the interest form, privacy) - also the Composer"}


def row(unit, active="active", scope="user"):
    return {"unit": unit, "scope": scope, "active": active, "sub": "running", "type": "simple", "why": "test"}


def power(tmp_path, monkeypatch, keepfile=None, text=None, env=None):
    f = tmp_path / "power.local.json"
    if keepfile is not None:
        f.write_text(json.dumps(keepfile))
    if text is not None:
        f.write_text(text)
    monkeypatch.setenv("CRISSA_POWER_LOCAL", str(f))
    monkeypatch.delenv(P.LOCAL_KEEP_SWITCH, raising=False)
    monkeypatch.setenv(P.HOUSE_SWITCH, "1")      # tests run on the house tree: its refusal is not what is under test (the runner below is a fake)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    cfg = {"_state": str(tmp_path), "self_unit": "crissa-panel.service"}
    return P.Power(cfg=cfg, rules=object())


ROWS = [row("crissa-panel.service"), row("zoeyos-site.service"), row("cloudflared-zoeyos.service"), row("house-clip-doctor.service"),
        row("crissa-wall.service"), row("krew-gateway.service")]


def test_the_file_keeps_his_units_and_prints_why_in_plan_status_and_off(tmp_path, monkeypatch):
    pw = power(tmp_path, monkeypatch, {"keep": SITE})
    p = pw.plan(rows=ROWS)
    kept = {r["unit"]: r["why"] for r in p["keep"]}
    assert set(SITE) <= set(kept) and all(kept[u] == w for u, w in SITE.items())          # the house's why texts, verbatim
    assert {r["unit"] for r in p["stop"]} == {"crissa-panel.service", "crissa-wall.service", "krew-gateway.service"} or \
           {r["unit"] for r in p["stop"]} >= {"crissa-wall.service", "krew-gateway.service"}
    assert not any(r["unit"] in SITE for r in p["stop"])
    assert {k["unit"]: k["why"] for k in pw.panel_view()["keep"]}["house-clip-doctor.service"] == SITE["house-clip-doctor.service"]


def test_the_shipped_keep_holds_the_site_when_no_local_file_exists(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_POWER_LOCAL", str(tmp_path / "missing.json"))
    monkeypatch.delenv(P.LOCAL_KEEP_SWITCH, raising=False)
    monkeypatch.setenv(P.HOUSE_SWITCH, "1")
    cfg = {"_state": str(tmp_path), "self_unit": "crissa-panel.service", "os_power": {"keep": SITE}}
    pw = P.Power(cfg=cfg, rules=object())
    assert pw.keep_error == ""
    plan = pw.plan(rows=ROWS)
    assert set(SITE) <= {r["unit"] for r in plan["keep"]}
    assert not any(r["unit"] in SITE for r in plan["stop"])


def test_the_panel_file_names_the_same_three_units_the_house_keeps():
    import house_os_power as hop
    panel = json.loads((ROOT / "config" / "crissa-panel.json").read_text(encoding="utf-8"))
    assert panel["os_power"]["keep"] == hop.SITE_KEEP


def test_no_file_changes_nothing(tmp_path, monkeypatch):
    pw = power(tmp_path, monkeypatch)
    assert pw.local_keep == {} and pw.keep_error == "" and pw.refused() == ""
    assert {r["unit"] for r in pw.plan(rows=ROWS)["stop"]} >= set(SITE)                  # the site is stopped, as before


@pytest.mark.parametrize("text", ["{not json", '{"keep": ["a.service"]}', '{"keep": {"a.service": ""}}', '[]', '{"keep": {"": "why"}}'])
def test_a_malformed_file_fails_closed_and_off_stops_nothing(tmp_path, monkeypatch, text):
    pw = power(tmp_path, monkeypatch, text=text)
    assert pw.keep_error and pw.refused() and "nothing is stopped" in pw.refused()
    calls = []

    def run(argv, t=0):
        calls.append(argv)
        raise AssertionError("a refused Off must not touch the service manager")
    rep = pw.all_off(run=run)
    assert rep["ok"] is False and "keep list is unusable" in rep["error"] and calls == []
    assert pw.plan(rows=ROWS)["keep_error"] == pw.keep_error


def test_the_kill_switch_ignores_the_file_even_a_bad_one(tmp_path, monkeypatch):
    pw = power(tmp_path, monkeypatch, text="{not json", env={P.LOCAL_KEEP_SWITCH: "0"})
    assert pw.local_keep == {} and pw.keep_error == "" and pw.refused() == ""


def test_on_never_starts_a_kept_unit_it_did_not_stop(tmp_path, monkeypatch):
    pw = power(tmp_path, monkeypatch, {"keep": {"house-clip-doctor.service": "the store host"}})
    snap = {"ts": "t", "units": [{"unit": "house-clip-doctor.service", "scope": "user", "sub": "running"},
                                 {"unit": "krew-gateway.service", "scope": "user", "sub": "running"}]}
    pw.snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    pw.snapshot_path.write_text(json.dumps(snap))
    pw.discover = lambda run=None: [row("krew-gateway.service", active="inactive"), row("house-clip-doctor.service")]
    started = []

    def run(argv, t=0):
        if "start" in argv:
            started.extend(a for a in argv if a.endswith((".service", ".timer")))
        return 0, "", ""
    pw.all_on(run=run, settle_s=0, sleep=lambda s: None)
    assert "krew-gateway.service" in started and "house-clip-doctor.service" not in started
