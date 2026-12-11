"""b28 step 5: the whole chain, stubs only. Two stub brains on ephemeral loopback ports, the REAL forwarder code in process on a third,
and a tiny client that follows the same rule the pack's profile config states (primary, then fallback_model in order, one try each
= api_max_retries 1). Nothing real is started; every port is bound inside the test."""
from __future__ import annotations

import importlib.util
import json
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import face_first_gate as gate_mod  # noqa: E402

CONFIG = """model:
  provider: custom
  base_url: {crew}
  default: crew
agent:
  api_max_retries: 1
fallback_model:
  - provider: custom
    model: ops
    base_url: {fwd}
  - provider: custom
    model: ops
    base_url: {ops}
"""


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _brain(name):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
            body = json.dumps({"choices": [{"message": {"content": name}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _hop(upstream_port, state, tmp_path, monkeypatch, cap=30):
    spec = importlib.util.spec_from_file_location("ffwd_e2e", ROOT / "scripts" / "face-first-forwarder.py")
    f = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(f)
    gate = gate_mod.Gate(state_fn=lambda: dict(state), enabled=True, max_wait_s=cap, poll_s=0.01)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), f.make_handler("http://127.0.0.1:%d" % upstream_port, gate))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _chain(text: str):
    """(primary base_url, [fallback base_urls in order], retries) read off the config text, as the pack's runtime reads it."""
    primary = re.search(r"^model:\n(?:[ \t]+.*\n)*?[ \t]+base_url:\s*(\S+)", text, re.M).group(1)
    fb = re.search(r"^fallback_model:\n((?:[ \t]+.*\n)+)", text, re.M).group(1)
    return primary, re.findall(r"base_url:\s*(\S+)", fb), int(re.search(r"api_max_retries:\s*(\d+)", text).group(1))


def _ask(text: str, timeout=10) -> str:
    primary, fallbacks, retries = _chain(text)
    last = None
    for base in [primary] + fallbacks:
        for _ in range(retries):
            try:
                req = urllib.request.Request(base + "/chat/completions", data=b"{}", headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read())["choices"][0]["message"]["content"]
            except (urllib.error.URLError, ConnectionError, OSError) as e:
                last = e
    raise AssertionError("no brain answered: %r" % last)


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(tmp_path / "prio.json"))
    monkeypatch.setenv("HOUSE_FACE_FIRST_LOG", str(tmp_path / "log"))
    r = {"state": {"on_air": False, "in_pause": False}, "servers": []}
    r["prio"] = lambda v: (tmp_path / "prio.json").write_text(json.dumps({"priority": v}))

    def up(name):
        s = _brain(name)
        r["servers"].append(s)
        return s

    r["up"], r["hop"] = up, lambda ops, **k: r["servers"].append(_hop(ops.server_address[1], r["state"], tmp_path, monkeypatch, **k)) or r["servers"][-1]
    yield r
    for s in r["servers"]:
        s.shutdown()


def _url(port):
    return "http://127.0.0.1:%d/v1" % port


def test_crew_up_crew_answers(rig):
    crew, ops = rig["up"]("crew"), rig["up"]("ops")
    hop = rig["hop"](ops)
    cfg = CONFIG.format(crew=_url(crew.server_address[1]), fwd=_url(hop.server_address[1]), ops=_url(ops.server_address[1]))
    assert _ask(cfg) == "crew"


def test_crew_down_ops_answers_through_the_forwarder(rig):
    ops = rig["up"]("ops")
    hop = rig["hop"](ops)
    seen = []
    orig = hop.RequestHandlerClass.do_POST
    hop.RequestHandlerClass.do_POST = lambda self: (seen.append("hop"), orig(self))[1]
    cfg = CONFIG.format(crew=_url(_free_port()), fwd=_url(hop.server_address[1]), ops=_url(ops.server_address[1]))
    assert _ask(cfg) == "ops" and seen == ["hop"]


def test_crew_down_and_the_forwarder_down_too_ops_direct_answers(rig):
    ops = rig["up"]("ops")
    cfg = CONFIG.format(crew=_url(_free_port()), fwd=_url(_free_port()), ops=_url(ops.server_address[1]))
    assert _ask(cfg) == "ops"


def test_every_brain_down_is_a_plain_failure_not_a_hang(rig):
    cfg = CONFIG.format(crew=_url(_free_port()), fwd=_url(_free_port()), ops=_url(_free_port()))
    t0 = time.monotonic()
    with pytest.raises(AssertionError):
        _ask(cfg)
    assert time.monotonic() - t0 < 5


def test_priority_speech_and_on_the_air_the_request_waits_then_is_released(rig):
    ops = rig["up"]("ops")
    hop = rig["hop"](ops)
    rig["prio"]("speech")
    rig["state"].update(on_air=True, in_pause=False)
    cfg = CONFIG.format(crew=_url(_free_port()), fwd=_url(hop.server_address[1]), ops=_url(ops.server_address[1]))
    got = []
    th = threading.Thread(target=lambda: got.append(_ask(cfg)), daemon=True)
    th.start()
    time.sleep(0.4)
    assert got == [], "held while she is on the air"
    rig["state"]["in_pause"] = True
    th.join(5)
    assert got == ["ops"]


def test_priority_tasks_does_not_wait_even_on_the_air(rig):
    ops = rig["up"]("ops")
    hop = rig["hop"](ops)
    rig["prio"]("tasks")
    rig["state"].update(on_air=True, in_pause=False)
    cfg = CONFIG.format(crew=_url(_free_port()), fwd=_url(hop.server_address[1]), ops=_url(ops.server_address[1]))
    t0 = time.monotonic()
    assert _ask(cfg) == "ops" and time.monotonic() - t0 < 3


def test_work_on_crews_own_brain_is_not_held(rig):
    """What Priority Speech does NOT do: Crew's own brain answers at once while she is on the air."""
    crew, ops = rig["up"]("crew"), rig["up"]("ops")
    hop = rig["hop"](ops)
    rig["prio"]("speech")
    rig["state"].update(on_air=True, in_pause=False)
    cfg = CONFIG.format(crew=_url(crew.server_address[1]), fwd=_url(hop.server_address[1]), ops=_url(ops.server_address[1]))
    t0 = time.monotonic()
    assert _ask(cfg) == "crew" and time.monotonic() - t0 < 3


def test_the_config_the_chain_test_reads_is_the_shape_the_installer_writes():
    """The text above is the installer's (crew/config/brain-presets.json forwarder + ops, retries 1): the tab's reader accepts it."""
    import crissa_brain_state as bs
    text = CONFIG.format(crew="http://127.0.0.1:8005/v1", fwd="http://127.0.0.1:8001/v1", ops="http://127.0.0.1:8000/v1")
    assert bs._has_chain(text)
