"""B3 on the player's side (build 26, 2026-12-05): /v1/ask sends a typed line to the bridge's /v1/turn when a bridge
answers there, and stays on the Connect road with no bridge (d: a Wall-only install, the Flexible Wall), with the
route off on the bridge (404), or with HOUSE_ASK_TO_BRIDGE=0. A stub bridge on 127.0.0.1; the player module is loaded
in a child (its import has globals of its own), never started."""
from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
import importlib.util, json, os, sys
root = sys.argv[1]
sys.path[:0] = [os.path.join(root, "lib"), os.path.join(root, "scripts")]
spec = importlib.util.spec_from_file_location("hc_ask_probe", os.path.join(root, "scripts", "house-conductor.py"))
m = importlib.util.module_from_spec(spec)
sys.argv = ["house-conductor.py"]
spec.loader.exec_module(m)
got = m.bridge_turn("Remember the gate code is 42.", "glass", False, timeout=5)
callers = ["glass", "demo", "phone", "agent", "connect", "accept", "ear", "", "wall", "ask"]
print("ASKPROBE " + json.dumps({"url": m.bridge_turn_url(), "got": got,
                                "takes": {c: m.ask_to_bridge_by(c) for c in callers}}))
"""


def _bridge(code=200):
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):  # noqa: N802
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))))
            raw = json.dumps({"ok": True, "sent": True, "reply": "Noted.", "road": "bridge"}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def _probe(tmp_path, health: str, **env) -> dict:
    e = dict(os.environ, VO_HEAR_HEALTH_URL=health, HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path / "cfg"), **env)
    out = subprocess.run([sys.executable, "-c", PROBE, str(ROOT)], capture_output=True, text=True, env=e, timeout=180)
    line = [x for x in out.stdout.splitlines() if x.startswith("ASKPROBE ")]
    assert line, out.stdout[-2000:] + out.stderr[-2000:]
    return json.loads(line[0].split(" ", 1)[1])


def test_a_typed_line_goes_to_the_bridges_turn_route(tmp_path):
    srv, seen = _bridge()
    try:
        r = _probe(tmp_path, "http://127.0.0.1:%d/health" % srv.server_address[1])
    finally:
        srv.shutdown()
    assert r["url"].endswith("/v1/turn")
    assert seen == [("/v1/turn", {"text": "Remember the gate code is 42.", "by": "glass", "speak": False})]
    assert r["got"][0] == 200 and r["got"][1]["reply"] == "Noted."


def test_d_no_bridge_or_the_route_off_keeps_the_connect_road(tmp_path):
    srv, seen = _bridge()
    port = srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    assert _probe(tmp_path, "http://127.0.0.1:%d/health" % port)["got"] is None          # nothing answering
    assert _probe(tmp_path, "")["got"] is None                                          # no bridge address at all
    srv2, seen2 = _bridge(code=404)                                                     # EAR_BRIDGE_TYPED_TURN=0
    try:
        assert _probe(tmp_path, "http://127.0.0.1:%d/health" % srv2.server_address[1])["got"] is None
        r = _probe(tmp_path, "http://127.0.0.1:%d/health" % srv2.server_address[1], HOUSE_ASK_TO_BRIDGE="0")
        assert r["got"] is None and r["url"] == ""
    finally:
        srv2.shutdown()


def test_the_ask_route_tries_the_bridge_before_the_connect_road():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    body = src.split('text = str(body.get("text") or "").strip()[:2000]', 1)[1]
    assert body.index("if bridge_turn_url() and ask_to_bridge_by(") < body.index("if not crissa_agent.configured(crissa_agent.load()):")


def test_r1_only_the_glass_goes_to_her_full_road(tmp_path):
    """R1 (95): the demo lap, the phone, an agent's verb, connect, accept, the ear, the egress audit (no by) and the
    browser Wall stay on the Connect road; only the glass's box is forwarded (HOUSE_ASK_TO_BRIDGE_BY, default glass)."""
    srv, seen = _bridge()
    try:
        r = _probe(tmp_path, "http://127.0.0.1:%d/health" % srv.server_address[1])
        r2 = _probe(tmp_path, "http://127.0.0.1:%d/health" % srv.server_address[1], HOUSE_ASK_TO_BRIDGE_BY="glass,wall")
    finally:
        srv.shutdown()
    assert r["takes"] == {"glass": True, "demo": False, "phone": False, "agent": False, "connect": False,
                          "accept": False, "ear": False, "": False, "wall": False, "ask": False}
    assert r2["takes"]["wall"] is True and r2["takes"]["demo"] is False


def test_r1_the_ask_route_gates_the_forward_on_the_caller():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    body = src.split('text = str(body.get("text") or "").strip()[:2000]', 1)[1]
    gate = body[:body.index("if not crissa_agent.configured(crissa_agent.load()):")]
    assert "if bridge_turn_url() and ask_to_bridge_by(" in gate
