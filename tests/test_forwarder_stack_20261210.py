"""b28 R5 / R6: the brain hop for an add-on pack's own work ships with the kit, and the stack starts it ONLY while such a pack is
installed. No process starts here: the launcher plan is read, the unit text is built, every command goes through an injected
runner, every upstream is a stub on an ephemeral port bound to loopback."""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_forwarder as fw  # noqa: E402
import crissa_ports  # noqa: E402

FWD = "http://127.0.0.1:%d/v1" % crissa_ports.DEFAULTS["forwarder"]


def _home(tmp_path, address=FWD, pack=True):
    home = tmp_path / "state"
    (home / "panel.d").mkdir(parents=True)
    (home / "knowledge.d").mkdir(parents=True)
    if pack:
        hh = tmp_path / "packhome"
        (hh / "profiles" / "bash").mkdir(parents=True)
        (hh / "profiles" / "bash" / "config.yaml").write_text(
            "model:\n  base_url: http://127.0.0.1:8005/v1\nfallback_model:\n  - provider: custom\n    model: ops\n"
            "    base_url: %s\n" % address)
        (home / "panel.d" / "pack.json").write_text(json.dumps({"id": "pack", "tiles": []}))
        (home / "knowledge.d" / "pack.json").write_text(json.dumps({"id": "pack", "pack_home": str(hh)}))
    return home


def test_the_port_is_in_the_kits_one_table_and_the_script_ships():
    assert crissa_ports.DEFAULTS["forwarder"] == 8001
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text())["packages"]
    shipped = [n for n, p in pk.items() if "face-first-forwarder.py" in json.dumps(p.get("scripts", []))]
    assert shipped == ["crissa-avatar"], shipped
    assert "crissa_forwarder.py" in pk["crissa-avatar"]["lib"] and "crissa_brain_state.py" in pk["crissa-avatar"]["lib"]


def test_not_wanted_with_no_pack_or_a_pack_that_does_not_use_it_or_the_switch_off(tmp_path):
    assert fw.wanted(_home(tmp_path / "a", pack=False), env={}) is False
    assert fw.wanted(_home(tmp_path / "b", address="http://127.0.0.1:8000/v1"), env={}) is False
    assert fw.wanted(_home(tmp_path / "c"), env={"CRISSA_FORWARDER": "0"}) is False
    assert fw.wanted(_home(tmp_path / "d"), env={}) is True


def test_the_child_row_is_a_small_service_row_and_names_the_flags(tmp_path):
    home = _home(tmp_path)
    ports = {"forwarder": 8001}
    row = fw.child("py", ROOT, ports, {"X": "1"}, home=home, env={})
    assert row["name"] == "forwarder" and row["port"] == 8001
    assert row["argv"][:2] == ["py", str(ROOT / "scripts" / "face-first-forwarder.py")]
    assert row["argv"][row["argv"].index("--port") + 1] == "8001"
    assert row["argv"][row["argv"].index("--upstream") + 1] == "http://127.0.0.1:8000"
    assert "--lane-all-other" in row["argv"]
    assert row["env"]["HOUSE_FACE_FIRST_FORWARDER"] == "1" and row["env"]["HOUSE_FACE_FIRST"] == "1" and row["env"]["X"] == "1"
    assert fw.child("py", ROOT, ports, {}, home=_home(tmp_path / "n", pack=False), env={}) is None


def _plan(monkeypatch, home):
    import crissa_home
    monkeypatch.setattr(crissa_home, "HOME", home)
    spec = importlib.util.spec_from_file_location("crissa_launcher_fwd", ROOT / "scripts" / "crissa.py")
    z = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(z)
    a = argparse.Namespace(face="crissa", audio_at="host", port_offset=0, voice=None, with_aligner=False, with_tts=False,
                           with_asr=False, with_warm=False, asr_url="", tts="", tts_url="", no_desk=True,
                           with_turbo=False, with_multilingual=False, with_pocket=False, with_audio8=False)
    return z, z.plan(a, env_in={})


def test_the_stack_has_the_forwarder_only_while_such_a_pack_is_installed(tmp_path, monkeypatch):
    z, with_pack = _plan(monkeypatch, _home(tmp_path / "a"))
    assert "forwarder" in [k["name"] for k in with_pack["children"]]
    assert any(r["name"] == "forwarder" for r in z.roster(None, {}, []))
    _z, without = _plan(monkeypatch, _home(tmp_path / "b", pack=False))
    assert "forwarder" not in [k["name"] for k in without["children"]]


def test_her_own_url_is_never_the_forwarder_and_nothing_here_writes_it():
    import crissa_agent
    assert crissa_agent.KINDS["local"]["url"] == "http://127.0.0.1:8000/v1"
    for rel in ("lib/crissa_forwarder.py", "scripts/face-first-forwarder.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "agent.json" not in text and "crissa_agent.load" not in text and "save(" not in text, rel
    assert "forwarder" not in json.dumps(crissa_agent.KINDS)
    assert "8001" not in (ROOT / "lib" / "crissa_agent.py").read_text(encoding="utf-8")


class _Run:
    """systemctl stand-in: start / stop flip is-active; nothing is ever started for real."""

    def __init__(self):
        self.calls, self.active = [], "inactive"

    def __call__(self, argv, timeout=0):
        self.calls.append(list(argv))
        verb = argv[2] if len(argv) > 2 else ""
        if verb == "start":
            self.active = "active"
        elif verb == "stop":
            self.active = "inactive"
        if verb == "is-active":
            return (0 if self.active == "active" else 3, self.active + "\n", "")
        if verb == "show":
            return (0, "4243\n", "")
        return (0, "", "")


def _launcher():
    spec = importlib.util.spec_from_file_location("crissa_launcher_fwd2", ROOT / "scripts" / "crissa.py")
    z = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(z)
    return z


def test_the_unit_is_the_kits_own_desk_unit_started_and_stopped_with_the_stack(monkeypatch, tmp_path):
    z = _launcher()
    monkeypatch.setenv("CRISSA_SYSTEMD_USER_DIR", str(tmp_path / "units"))
    row = fw.child("/usr/bin/python3", ROOT, {"forwarder": 8001}, {}, home=_home(tmp_path), env={})
    run = _Run()
    g = z.Group(tmp_path / "logs", use_units=True, unit_run=run)

    def popen(*a, **k):
        raise AssertionError("a unit start must not fork the child")

    monkeypatch.setattr(z.subprocess, "Popen", popen)
    g.spawn(row["name"], row["argv"], row["env"], row["port"])
    monkeypatch.undo()
    unit = "crissa-forwarder" + ".service"
    text = (tmp_path / "units" / unit).read_text()
    assert "PartOf=crissa-launcher.service" in text and "WantedBy" not in text, "started by the launcher, never by the login"
    assert "--lane-all-other" in text and "HOUSE_FACE_FIRST_FORWARDER=1" in text and "Restart=on-failure" in text
    assert ["systemctl", "--user", "start", unit] in run.calls
    g.stop()
    assert ["systemctl", "--user", "stop", unit] in run.calls


def test_with_no_such_pack_no_unit_is_written_and_nothing_is_started(tmp_path):
    assert fw.child("py", ROOT, {"forwarder": 8001}, {}, home=_home(tmp_path, pack=False), env={}) is None
    assert not list(tmp_path.rglob("*.service"))


# ---- the hop itself: Tasks passes, Speech holds while she is on the air and releases in a pause, the cap lets it through ----------
import http.client  # noqa: E402
import time  # noqa: E402


def _fwd_module():
    spec = importlib.util.spec_from_file_location("face_first_forwarder_b28", ROOT / "scripts" / "face-first-forwarder.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class _Brain(BaseHTTPRequestHandler):
    name = "ops"
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        type(self).seen.append(self.headers.get("x-house-lane"))
        body = json.dumps({"model": self.name, "choices": [{"message": {"content": self.name}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST


def _serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _post(port, headers=None, timeout=10):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    c.request("POST", "/v1/chat/completions", body=b"{}", headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    r = c.getresponse()
    out = json.loads(r.read() or b"{}")
    c.close()
    return out


@pytest.fixture
def hop(tmp_path, monkeypatch):
    """(post(headers) -> answer, state dict, set_priority, upstream-handler) with the real hop in process; stubs only."""
    import face_first_gate as gate_mod
    pf = tmp_path / "prio.json"
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(pf))
    monkeypatch.setenv("HOUSE_FACE_FIRST_LOG", str(tmp_path / "log"))
    state = {"on_air": True, "in_pause": False}

    class Ops(_Brain):
        name, seen = "ops", []

    ops = _serve(Ops)
    f = _fwd_module()
    gate = gate_mod.Gate(state_fn=lambda: dict(state), enabled=True, max_wait_s=30, poll_s=0.01)
    hopsrv = _serve(f.make_handler("http://127.0.0.1:%d" % ops.server_address[1], gate))

    def set_priority(v):
        pf.write_text(json.dumps({"priority": v}))
    yield {"port": hopsrv.server_address[1], "state": state, "prio": set_priority, "ops": Ops, "gate": gate}
    hopsrv.shutdown()
    ops.shutdown()


def test_priority_tasks_is_a_plain_pass_through_even_while_she_is_on_the_air(hop):
    hop["prio"]("tasks")
    t0 = time.monotonic()
    assert _post(hop["port"])["model"] == "ops"
    assert time.monotonic() - t0 < 2.0
    assert hop["ops"].seen == ["other"]


def test_priority_speech_holds_while_on_the_air_and_releases_in_a_pause(hop):
    hop["prio"]("speech")
    got = []
    th = threading.Thread(target=lambda: got.append(_post(hop["port"])), daemon=True)
    th.start()
    time.sleep(0.4)
    assert got == [] and hop["ops"].seen == [], "held while she is on the air"
    hop["state"]["in_pause"] = True
    th.join(5)
    assert got and got[0]["model"] == "ops" and hop["ops"].seen == ["other"]


def test_everything_on_the_port_is_lane_other_whatever_header_it_carries(hop):
    hop["prio"]("speech")
    got = []
    th = threading.Thread(target=lambda: got.append(_post(hop["port"], {"x-house-lane": "her"})), daemon=True)
    th.start()
    time.sleep(0.3)
    assert got == [], "a request that says it is hers is still the pack's work on this port: held"
    hop["state"]["on_air"] = False
    th.join(5)
    assert got and hop["ops"].seen == ["other"]


def test_the_cap_lets_a_held_request_through(tmp_path, monkeypatch):
    import face_first_gate as gate_mod
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(tmp_path / "none.json"))
    monkeypatch.setenv("HOUSE_FACE_FIRST_LOG", str(tmp_path / "log"))

    class Ops(_Brain):
        name, seen = "ops", []

    ops = _serve(Ops)
    f = _fwd_module()
    gate = gate_mod.Gate(state_fn=lambda: {"on_air": True, "in_pause": False}, enabled=True, max_wait_s=0.4, poll_s=0.01)
    srv = _serve(f.make_handler("http://127.0.0.1:%d" % ops.server_address[1], gate))
    t0 = time.monotonic()
    assert _post(srv.server_address[1])["model"] == "ops"
    assert 0.35 <= time.monotonic() - t0 < 5
    srv.shutdown()
    ops.shutdown()


def test_a_gate_that_cannot_read_her_state_fails_open(tmp_path, monkeypatch):
    import face_first_gate as gate_mod
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(tmp_path / "none.json"))

    class Ops(_Brain):
        name, seen = "ops", []

    ops = _serve(Ops)
    f = _fwd_module()

    def broken():
        raise RuntimeError("no state")

    gate = gate_mod.Gate(state_fn=broken, enabled=True, max_wait_s=30, poll_s=0.01)
    srv = _serve(f.make_handler("http://127.0.0.1:%d" % ops.server_address[1], gate))
    assert _post(srv.server_address[1])["model"] == "ops"
    srv.shutdown()
    ops.shutdown()


def test_the_hops_defaults_come_from_the_kits_tables_not_literals():
    f = _fwd_module()
    assert f._default_port() == crissa_ports.port("forwarder") and crissa_ports.DEFAULTS["forwarder"] == 8001
    assert f._default_upstream() == "http://127.0.0.1:8000"
    assert "8001" not in (ROOT / "scripts" / "face-first-forwarder.py").read_text(encoding="utf-8").split('"""', 2)[2]
