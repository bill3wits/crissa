"""11-28 (the User: "when we install Wall can we add an icon to start menu? So i can click to start script? on latest? Can
we add an update button somewhere?"): lib/crissa_update.py - the version line, one releases folder, gated releases only,
his click the install word, the cut scripts' safeguards as code (checksum, room, beside, backup, idle restart, proof,
automatic way back), Go back, the start-menu icon on the newest build. Off = nothing. CPU only, a fake systemd."""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_home  # noqa: E402
import crissa_update as U  # noqa: E402

UNIT = "crissa-launcher.service"


def _pack(monkeypatch):
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    monkeypatch.setenv(U.ON_ENV, "1")


def _tar(path: Path, folder: str, version: str, extra: dict | None = None) -> str:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, text in dict({"VERSION": version + "\n", "install.sh": "#!/bin/sh\n"}, **(extra or {})).items():
            data = text.encode()
            ti = tarfile.TarInfo("%s/%s" % (folder, name))
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    path.write_bytes(buf.getvalue())
    sha = hashlib.sha256(buf.getvalue()).hexdigest()
    Path(str(path) + ".sha256").write_text("%s  %s\n" % (sha, path.name))
    return sha


def _release(rels: Path, version: str, gate: str = "passed", **more) -> Path:
    d = rels / version
    d.mkdir(parents=True)
    folder = "crissa-%s" % version
    kit = "%s-linux-x86_64.tar.gz" % folder
    sha = _tar(d / kit, folder, version)
    m = {"version": version, "sha256": sha, "date": "2026-11-29", "kit": kit, "folder": folder,
         "notes": ["her window stays small beside a page"], "limits": ["the drawn square is not sized yet"]}
    if gate is not None:
        m["gate"] = gate
    m.update(more)
    (d / "release.json").write_text(json.dumps(m))
    return d


class FakeSys(U.Sys):
    """systemd, the new kit's installer and her player, on files under a temp folder."""

    def __init__(self, unit_dir: Path, old: Path, proof_ok: bool = True):
        self.unit_dir, self.calls, self.t = unit_dir, [], 1_800_000_000.0
        self.proof_ok, self.restarts = proof_ok, 0
        self.player_after_restart = True
        unit_dir.mkdir(parents=True, exist_ok=True)
        (unit_dir / UNIT).write_text('[Service]\nExecStart=%s/.venv/bin/python %s/scripts/crissa.py --service run\n'
                                     'Environment="CRISSA_HOME=/h/.crissa"\nEnvironment="KIT=%s"\n' % (old, old, old))
        (unit_dir / "crissa-bridge.service.d").mkdir()
        (unit_dir / "crissa-bridge.service.d" / "50-his.conf").write_text("[Service]\nEnvironment=A=1\n")

    def run(self, argv, timeout=600.0, env=None, cwd=None):
        self.calls.append((list(argv), dict(env or {}), cwd))
        if argv[:3] == ["systemctl", "--user", "cat"]:
            return 0, (self.unit_dir / UNIT).read_text()
        if argv[:3] == ["systemctl", "--user", "is-active"]:
            return 0, "active\n"
        if argv[:3] == ["systemctl", "--user", "restart"]:
            self.restarts += 1
            return 0, ""
        if argv[:1] == ["tar"]:
            with tarfile.open(argv[2]) as t:
                t.extractall(argv[4], filter="data")
            return 0, ""
        if argv[:1] == ["./install.sh"]:
            return 0, "installed"
        if argv[-2:] == ["--service", "install"]:
            new = Path(cwd)
            (self.unit_dir / UNIT).write_text('[Service]\nExecStart=%s/.venv/bin/python %s/scripts/crissa.py --service run\n'
                                              % (new, new) + "".join('Environment="%s=%s"\n' % kv for kv in env.items()))
            (self.unit_dir / "crissa-new-lane.service").write_text("[Service]\n")
            return 0, "{}"
        return 0, ""

    def http_ok(self, url, timeout=3.0):
        return self.player_after_restart

    def http_json(self, url, timeout=3.0):
        return {}

    def disk(self, path):
        return 50 << 30, 450 << 30

    def card_free_gb(self):
        return 20.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _world(tmp_path, monkeypatch, proof_ok=True):
    _pack(monkeypatch)
    home, apps, units, rels = tmp_path / "home", tmp_path / "apps", tmp_path / "units", tmp_path / "releases"
    old = tmp_path / "crissa-1.0.22-local"
    (old / "scripts").mkdir(parents=True)
    (old / "VERSION").write_text("1.0.22-local\n")
    home.mkdir()
    (home / "voice-tier.json").write_text('{"settings": {"chunk_max": 220}}')
    apps.mkdir()
    desk = apps / "crissa.desktop"
    desk.write_text('[Desktop Entry]\nName=Crissa\nExec="%s/.venv/bin/python" "%s/scripts/crissa.py" --window\n' % (old, old))
    fs = FakeSys(units, old, proof_ok)
    job = U.Install(home, old, sys_=fs, env={"HOME": str(tmp_path)}, unit=UNIT, unit_dir=units, desktop=desk,
                    player_url="http://127.0.0.1:9")
    monkeypatch.setattr(U.time, "time", lambda: fs.t)
    return home, old, rels, fs, job, desk


def test_off_is_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)
    monkeypatch.setenv(U.ON_ENV, "0")                               # default on since 12-08 (the open-install); 0 is off
    assert U.view(tmp_path) == {"on": False}
    assert U.start("install", tmp_path)["ok"] is False
    monkeypatch.setenv(U.ON_ENV, "1")
    monkeypatch.setattr(crissa_home, "is_house", lambda: True)
    assert U.on() is False, "never on the house"


def test_the_version_line_and_only_gated_newer_releases(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    _release(rels, "1.0.23-local")
    _release(rels, "1.0.24-local", gate=None)                      # no gate line
    _release(rels, "1.0.25-local", gate="failed")
    d = _release(rels, "1.0.26-local")
    (d / (json.loads((d / "release.json").read_text())["kit"] + ".sha256")).write_text("0" * 64 + "  x\n")
    _release(rels, "1.0.21-local")                                 # older than the build that runs
    (home / U.SETTINGS).write_text(json.dumps({"releases": str(rels)}))
    v = U.view(home, root=old)
    assert v["running"]["version"] == "1.0.22-local" and v["running"]["installed_at"]
    assert v["offer"]["version"] == "1.0.23-local" and v["offer"]["notes"] and v["offer"]["limits"]
    assert v["line"] == "You run 1.0.22-local; 1.0.23-local is available."
    why = {r["version"]: r["why"] for r in v["refused"]}
    assert "gate: passed" in why["1.0.24-local"] and "gate: passed" in why["1.0.25-local"]
    assert "does not match" in why["1.0.26-local"] and "not newer" in why["1.0.21-local"]


def test_no_folder_says_so(monkeypatch, tmp_path):
    _pack(monkeypatch)
    monkeypatch.delenv(U.DIR_ENV, raising=False)
    assert "No releases folder" in U.view(tmp_path, root=tmp_path)["note"]


def test_the_install_beside_backup_icon_idle_restart_proof_and_record(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    rel = U.read_release(_release(rels, "1.0.23-local"))
    (home / "logs").mkdir()
    (home / "logs" / "house-speak-lines.jsonl").write_text("{}\n")
    os.utime(home / "logs" / "house-speak-lines.jsonl", (fs.t - 30, fs.t - 30))   # she spoke 30 s ago: wait
    assert job.install(rel, rel["sha8"]) is True
    new = tmp_path / "crissa-1.0.23-local"
    assert (new / "VERSION").read_text().strip() == "1.0.23-local", "beside the old folder"
    assert old.is_dir(), "the old build stays on disk"
    assert str(new) + "/" in desk.read_text() and str(old) not in desk.read_text(), "the start-menu icon: the newest build"
    assert fs.restarts == 1
    waited = [l for l in job.lines if l["step"] == "restart"]
    assert waited and "waiting for her to be idle" in waited[0]["text"], "no restart while she talks"
    bk = U.last_backup(home)
    assert (bk / "units" / UNIT).is_file() and (bk / "units" / "crissa-bridge.service.d" / "50-his.conf").is_file()
    assert (bk / "config" / "voice-tier.json").is_file() and (bk / "icon.desktop").is_file()
    unit = (fs.unit_dir / UNIT).read_text()
    assert 'Environment="KIT=%s"' % new in unit and "CRISSA_HOME=/h/.crissa" in unit, "his settings, old -> new folder"
    rec = json.loads((home / U.RECORD).read_text())["installs"][-1]
    assert rec["version"] == "1.0.23-local" and rec["folder"] == str(new)
    st = json.loads((home / U.STATE).read_text())
    assert st["done"] and st["ok"] and st["step"] == "done"
    assert U.running(new, home)["installed_at"] == rec["at"]


def test_restart_now_does_not_wait(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    rel = U.read_release(_release(rels, "1.0.23-local"))
    (home / "logs").mkdir()
    (home / "logs" / "house-speak-lines.jsonl").write_text("{}\n")
    os.utime(home / "logs" / "house-speak-lines.jsonl", (fs.t, fs.t))
    t0 = fs.t
    assert job.install(rel, rel["sha8"], now_ok=True) is True
    assert fs.t - t0 < 60


def test_a_red_proof_puts_the_previous_build_back(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    rel = U.read_release(_release(rels, "1.0.23-local"))
    monkeypatch.setattr(job, "proof", lambda new, ver: ["her player does not answer"])
    assert job.install(rel, rel["sha8"]) is False
    assert str(old) + "/" in (fs.unit_dir / UNIT).read_text(), "the launcher unit as it was"
    assert not (fs.unit_dir / "crissa-new-lane.service").exists(), "a unit the new build added is set aside"
    assert (fs.unit_dir / "crissa-bridge.service.d" / "50-his.conf").is_file(), "his drop-ins as they were"
    assert str(old) + "/" in desk.read_text(), "the icon as it was"
    assert fs.restarts == 2, "the new build's restart, then the way back's"
    st = json.loads((home / U.STATE).read_text())
    assert st["done"] and st["ok"] is False and "previous build is back" in st["text"]


def test_idle_never_comes_then_everything_is_put_back(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    rel = U.read_release(_release(rels, "1.0.23-local"))
    monkeypatch.setattr(job, "busy", lambda: "she is speaking")
    assert job.install(rel, rel["sha8"]) is False
    assert str(old) + "/" in (fs.unit_dir / UNIT).read_text()


def test_preflight_refusals_change_nothing(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    d = _release(rels, "1.0.23-local")
    rel = U.read_release(d)
    assert job.install(rel, "deadbeef") is False and U.last_backup(home) is None, "the sha he was shown, nothing else"
    kit = d / rel["kit"]
    kit.write_bytes(kit.read_bytes() + b"x")                       # the bytes changed under a matching .sha256 file
    assert job.install(U.read_release(d), rel["sha8"]) is False
    assert "does not match its checksum" in json.loads((home / U.STATE).read_text())["text"]
    assert U.last_backup(home) is None and not (tmp_path / "crissa-1.0.23-local").exists()
    rel2 = U.read_release(_release(rels, "1.0.24-local"))
    monkeypatch.setattr(fs, "disk", lambda p: (95 << 30, 5 << 30))
    assert job.install(rel2, rel2["sha8"]) is False
    assert "free room first" in json.loads((home / U.STATE).read_text())["text"]
    rel3 = U.read_release(_release(rels, "1.0.25-local", gate="pending"))
    assert job.install(rel3, rel3["sha8"]) is False and "gate: passed" in json.loads((home / U.STATE).read_text())["text"]


def test_go_back_button(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    rel = U.read_release(_release(rels, "1.0.23-local"))
    assert job.install(rel, rel["sha8"], now_ok=True) is True
    (home / "voice-tier.json").write_text('{"settings": {"chunk_max": 999}}')
    assert job.go_back(now_ok=True) is True
    assert str(old) + "/" in (fs.unit_dir / UNIT).read_text() and str(old) + "/" in desk.read_text()
    assert json.loads((home / "voice-tier.json").read_text())["settings"]["chunk_max"] == 220


def test_the_icon_points_only_at_the_build_we_replace(tmp_path):
    p = tmp_path / "crissa.desktop"
    p.write_text('Name=Crissa\nExec="/h/crissa-1.0.22-local/.venv/bin/python" "/h/crissa-1.0.22-local/scripts/crissa.py" --window\n')
    assert U.point_dock(p, Path("/h/crissa-1.0.22-local"), Path("/h/crissa-1.0.23-local")) == "pointed"
    assert p.read_text().count("/h/crissa-1.0.23-local/") == 2 and "Name=Crissa" in p.read_text()
    assert U.point_dock(p, Path("/h/crissa-1.0.22-local"), Path("/h/crissa-1.0.23-local")) == "already"
    assert U.point_dock(p, Path("/h/other"), Path("/h/crissa-1.0.24-local")).startswith("refused")
    assert U.point_dock(tmp_path / "none.desktop", Path("/a"), Path("/b")) == "no icon"


def test_his_click_starts_a_unit_of_its_own(monkeypatch, tmp_path):
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    _release(rels, "1.0.23-local")
    monkeypatch.setenv(U.DIR_ENV, str(rels))
    monkeypatch.setattr(U, "ROOT", old)
    offer = U.view(home, root=old)["offer"]
    ran = []
    assert U.start("install", home, sha8="deadbeef", run=lambda a, t: (0, ""))["ok"] is False
    got = U.start("install", home, sha8=offer["sha8"], now_ok=True, run=lambda a, t: (ran.append(a), (0, ""))[1])
    assert got["ok"] and ran[0][:4] == ["systemd-run", "--user", "--collect", "--unit"]
    assert ran[0][-5:] == ["--release", offer["path"], "--sha8", offer["sha8"], "--now"]
    assert U.start("install", home, sha8=offer["sha8"], run=lambda a, t: (0, ""))["ok"] is False, "one at a time"
    assert "already running" in U.start("go-back", home, run=lambda a, t: (0, ""))["error"]


def test_her_conversation_is_read_from_her_own_logs(tmp_path):
    now = time.time()
    (tmp_path / "logs").mkdir()
    b = tmp_path / "logs" / "bridge.log"
    ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - 20))
    b.write_text("noise\n" + json.dumps({"event": "dispatch", "ts": ts}) + "\n")
    assert "a turn" in U.in_conversation(tmp_path, now)
    b.write_text(json.dumps({"event": "speak", "ts": ts}) + "\n")
    assert U.in_conversation(tmp_path, now) == ""
    assert U.in_conversation(tmp_path, now, {"mouth": {"speaking": True}}) == "she is speaking"


def test_the_menu_row_and_both_walls(monkeypatch, tmp_path):
    import crissa_menu as M
    import crissa_wall_key as K
    home, old, rels, fs, job, desk = _world(tmp_path, monkeypatch)
    _release(rels, "1.0.23-local")
    monkeypatch.setenv(U.DIR_ENV, str(rels))
    monkeypatch.setattr(U, "ROOT", old)
    v = M.version_view(home, "http://127.0.0.1:8097/")
    assert v["label"].startswith("Crissa 1.0.22-local, installed ") and "1.0.23-local is ready" in v["label"]
    assert v["url"] == "http://127.0.0.1:8097/#updBox"
    rows = K.menu_items({"version": v}, False)
    assert ("version" in [r[1] for r in rows]) and [r[1] for r in rows].index("version") < [r[1] for r in rows].index("help")
    assert "version" not in [r[1] for r in K.menu_items({}, False)], "off: the menu as before"
    wall = (ROOT / "display" / "crissa-wall.html").read_text(encoding="utf-8")
    assert 'id: "m-version"' in wall


def test_both_panel_pages_carry_the_same_block_and_the_server_routes():
    a = (ROOT / "display" / "crissa-panel.html").read_text(encoding="utf-8")
    b = (ROOT / "display" / "voiceonly-panel.html").read_text(encoding="utf-8")
    for page in (a, b):
        assert '<section class="update" id="updBox" hidden' in page and 'fetch("/v1/update"' in page
    cut = lambda s: s[s.index('<section class="update"'):s.index("</section>", s.index('<section class="update"'))]
    assert cut(a) == cut(b), "a panel look change goes in BOTH pages"
    srv = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    assert 'if path == "/v1/update":\n                code, out = update_view()' in srv
    assert 'if path == "/v1/update":\n                code, out = update_post(body)' in srv
    i = srv.index("refused = face_refused(path, body)")
    assert i < srv.index("code, out = update_post(body)"), "his face first while Security is On"
