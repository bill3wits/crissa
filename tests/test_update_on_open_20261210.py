"""Auto-update on open, with its checkbox (the owner's words 12-08: auto-update is on, with a checkbox to turn it off).
Laid by hand on the owner's install 12-08, ported 12-10 with the foreman's rules:
 (a) never while the agent is on the air or a job runs; (b) only a release the Update button would offer and install
 (same checks: newer, gate, checksum, the disk gate); (c) never on the house, never with CRISSA_UPDATE_ON_OPEN=0;
 (d) unticked: opening does nothing by itself and the button works as before; (e) a failed install-on-open changes
 nothing and says one plain line; the icon still opens the window. CPU only, a fake systemd, no network."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import crissa_home  # noqa: E402
import crissa_update as U  # noqa: E402
from test_kit_update_20261128 import _release, _world  # noqa: E402


def _ready(tmp_path, monkeypatch):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    _release(rels, "1.0.23-local")
    monkeypatch.setenv(U.DIR_ENV, str(rels))
    monkeypatch.delenv("CRISSA_UPDATE_ON_OPEN", raising=False)
    monkeypatch.setattr(U, "ROOT", old)
    return home, old, rels


def _open(home, old, ran, **kw):
    kw.setdefault("state_fn", lambda: {})
    kw.setdefault("disk", lambda p: (50 << 30, 450 << 30))
    return U.open_install(home, root=old, run=lambda a, t: (ran.append(a), (0, ""))[1], **kw)


def test_the_box_defaults_to_ticked_and_the_choice_is_stored(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_UPDATE_ON_OPEN", raising=False)
    assert U.auto_on_open(home=tmp_path) is True
    U.set_auto_on_open(False, tmp_path)
    assert U.auto_on_open(home=tmp_path) is False
    assert json.loads((tmp_path / U.SETTINGS).read_text())["auto_on_open"] is False
    U.set_auto_on_open(True, tmp_path)
    assert U.auto_on_open(home=tmp_path) is True


def test_view_tells_the_panel_the_box_state(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    assert U.view(home, root=old)["auto_on_open"] is True
    U.set_auto_on_open(False, home)
    assert U.view(home, root=old)["auto_on_open"] is False


def test_opening_installs_the_release_on_offer(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    ran = []
    out = _open(home, old, ran)
    assert out["started"] is True and "1.0.23-local" in out["line"]
    assert ran and ran[0][:4] == ["systemd-run", "--user", "--collect", "--unit"]
    assert "--sha8" in ran[0] and "--now" not in ran[0], "the same unit the button starts, never a forced restart"


def test_unticked_opening_does_nothing_and_the_button_still_works(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    U.set_auto_on_open(False, home)
    ran = []
    out = _open(home, old, ran)
    assert out["started"] is False and out["line"] == "" and ran == []
    offer = U.view(home, root=old)["offer"]
    got = U.start("install", home, sha8=offer["sha8"], run=lambda a, t: (ran.append(a), (0, ""))[1])
    assert got["ok"] is True and ran, "the Update button works as before"


def test_the_switch_kills_it_and_the_house_never_runs_it(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    ran = []
    monkeypatch.setenv("CRISSA_UPDATE_ON_OPEN", "0")
    assert _open(home, old, ran)["started"] is False
    monkeypatch.delenv("CRISSA_UPDATE_ON_OPEN")
    monkeypatch.setattr(crissa_home, "is_house", lambda: True)
    assert _open(home, old, ran)["started"] is False
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    monkeypatch.setenv(U.ON_ENV, "0")
    assert _open(home, old, ran)["started"] is False
    assert ran == []


def test_the_switch_kills_it_even_with_the_box_ticked(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    U.set_auto_on_open(True, home)
    monkeypatch.setenv("CRISSA_UPDATE_ON_OPEN", "off")
    ran = []
    assert _open(home, old, ran)["started"] is False and ran == []


def test_never_while_the_agent_is_on_the_air(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    ran = []
    out = _open(home, old, ran, state_fn=lambda: {"mouth": {"speaking": True}})
    assert out["started"] is False and ran == [] and "busy" in out["line"]
    import time
    (home / "logs").mkdir()
    (home / "logs" / "house-speak-lines.jsonl").write_text("{}\n")
    os.utime(home / "logs" / "house-speak-lines.jsonl", (time.time() - 10, time.time() - 10))
    out = _open(home, old, ran, state_fn=lambda: {})
    assert out["started"] is False and ran == [], "she spoke a moment ago"
    assert not any(w in out["line"].lower().split() for w in ("she", "her")), "no pronoun for the agent"


def test_never_while_a_job_runs(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    import time
    p = home / "cache" / "mouth-patch" / "a"
    p.mkdir(parents=True)
    (p / "progress.json").write_text(json.dumps({"done": False, "jobs_done": 1, "total": 9}))
    os.utime(p / "progress.json", (time.time() - 5, time.time() - 5))
    ran = []
    assert _open(home, old, ran)["started"] is False and ran == []
    (p / "progress.json").unlink()
    (home / U.STATE).write_text(json.dumps({"step": "backup", "ok": True, "t": time.time(), "lines": []}))
    out = _open(home, old, ran)
    assert out["started"] is False and ran == [], "an update is already running"


def test_the_same_disk_gate_as_the_button(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    ran = []
    out = _open(home, old, ran, disk=lambda p: (440 << 30, 60 << 30))
    assert out["started"] is False and ran == []
    assert "disk" in out["line"] and "Free room" in out["line"]


def test_only_a_release_the_button_would_offer(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    for sub in list(rels.iterdir()):
        sub.rename(rels / ("x" + sub.name))
    _release(rels, "1.0.21-local")                      # older than the build that runs
    _release(rels, "1.0.24-local", gate=None)           # no gate line
    d = _release(rels, "1.0.25-local")                  # checksum file that does not match
    (d / (json.loads((d / "release.json").read_text())["kit"] + ".sha256")).write_text("0" * 64 + "  x\n")
    import shutil
    for sub in rels.glob("x*"):
        shutil.rmtree(sub)
    ran = []
    out = _open(home, old, ran)
    assert out["started"] is False and ran == [] and out["line"] == ""


def test_a_failed_start_says_one_plain_line_and_changes_nothing(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    out = U.open_install(home, root=old, state_fn=lambda: {}, disk=lambda p: (50 << 30, 450 << 30),
                         run=lambda a, t: (1, "systemd-run refused"))
    assert out["started"] is False and "was not installed" in out["line"] and "\n" not in out["line"]
    assert not (tmp_path / "crissa-1.0.23-local").exists() and (old / "VERSION").read_text().strip() == "1.0.22-local"


def test_an_unreadable_releases_folder_never_raises(tmp_path, monkeypatch):
    home, old, rels = _ready(tmp_path, monkeypatch)
    monkeypatch.setattr(U, "view", lambda *a, **k: (_ for _ in ()).throw(OSError("gone")))
    out = U.open_install(home, root=old, state_fn=lambda: {}, run=lambda a, t: (0, ""))
    assert out["started"] is False and out["line"] and "\n" not in out["line"]


def test_the_icon_press_calls_it_and_still_opens(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("crissa_launcher_uoo", ROOT / "scripts" / "crissa.py")
    Z = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(Z)
    said = []
    monkeypatch.setattr(Z, "_notify", lambda t: said.append(t))
    monkeypatch.setattr(Z, "_log", lambda *a, **k: None)
    monkeypatch.setattr(U, "open_install", lambda *a, **k: {"started": True, "line": "Installing Crissa 9."})
    Z.offer_update_on_open({})
    assert said == ["Installing Crissa 9."]
    monkeypatch.setattr(U, "open_install", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    Z.offer_update_on_open({})                          # raises nothing: the window still opens
    assert len(said) == 2 and "\n" not in said[1]
    calls = []
    monkeypatch.setattr(Z, "offer_update_on_open", lambda env: calls.append(env))
    monkeypatch.setattr(Z, "_window_cmd", lambda *a, **k: 1)
    Z.window_cmd(None)
    assert len(calls) == 1, "the dock press (no env handed in) offers the update, then opens the window"
    Z.window_cmd(None, env={})
    assert len(calls) == 1, "a caller with its own env (a test, a fenced run) is never offered an install"


def test_the_panel_server_has_the_auto_action(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("zpanel_uoo", ROOT / "scripts" / "crissa-panel-server.py")
    P = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(P)
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    monkeypatch.setenv(U.ON_ENV, "1")
    monkeypatch.setattr(P, "_state_home", lambda: tmp_path)
    code, out = P.update_post({"action": "auto", "on": False})
    assert code == 200 and out["ok"] is True and out["auto_on_open"] is False
    assert U.auto_on_open(home=tmp_path) is False
    code, out = P.update_post({"action": "auto", "on": True})
    assert U.auto_on_open(home=tmp_path) is True


def test_both_panel_pages_carry_the_checkbox_and_press_auto():
    for name in ("crissa-panel.html", "voiceonly-panel.html"):
        page = (ROOT / "display" / name).read_text(encoding="utf-8")
        assert 'id="updAuto"' in page and "Install updates when Crissa opens" in page
        assert 'press({action:"auto", on:!!c.checked})' in page
        assert 'v.auto_on_open !== false' in page
