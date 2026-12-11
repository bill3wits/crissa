#!/usr/bin/env python3
"""HER FACE FIRST: the labeling hop in front of her brain (2026-12-06, job 5c; since build 28 the kit's stack starts it, ONLY while an
add-on pack is installed whose configs name its address: lib/crissa_forwarder.py; her own turns never go through it).

A caller that cannot set a header (OpenMausBot's openai-compat driver fixes its headers in code; an add-on pack's fallback entry
cannot be proven to carry one) points at the kit's `forwarder` port instead of her brain's. This hop adds `x-house-lane: other`, asks lib/face_first_gate.Gate for permission (held while she is on the air, released into
her pauses, capped), then forwards the request unchanged and streams the answer back chunk by chunk (SSE stays intact). It fails OPEN:
if the gate cannot be built or raises, the request is forwarded at once. It never changes a body, a path or an answer.

LANE: everything that arrives on this port is lane `other`, whatever header it carries (the hop's own start flag --lane-all-other,
which the kit's unit passes; only the pack's fallback entry points here, so this is true by construction). The Priority setting is read
by the gate at every request: on Speech a request is held while she is on the air; on Tasks it passes at once.

Its own switch: it REFUSES to start unless HOUSE_FACE_FIRST_FORWARDER=1. The gate itself is separate (HOUSE_FACE_FIRST=1; with it off
the hop only labels). usage: HOUSE_FACE_FIRST_FORWARDER=1 [HOUSE_FACE_FIRST=1] face-first-forwarder.py [--port N] [--upstream URL] [--lane-all-other]
(the port and the upstream default to the kit's port table and the kit's local brain address)
"""
from __future__ import annotations

import argparse
import http.client
import importlib.util
import os
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LANE = "other"
HOP = ("connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length")


def load_gate_module():
    p = Path(__file__).resolve().parents[1] / "lib" / "face_first_gate.py"
    spec = importlib.util.spec_from_file_location("face_first_gate", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["face_first_gate"] = mod
    spec.loader.exec_module(mod)
    return mod


def make_handler(upstream: str, gate, label: str = "forwarder"):
    u = urllib.parse.urlparse(upstream)
    host, port = u.hostname, u.port or 80

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"          # the body is close-delimited: a stream needs no length

        def log_message(self, *a):
            pass

        def _go(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else b""
            try:
                if gate is not None:
                    gate.admit(lane=LANE, label=label)
            except Exception:  # noqa: BLE001 - fail open: the gate never costs a request
                pass
            hdr = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            hdr["x-house-lane"] = LANE
            if body:
                hdr["Content-Length"] = str(len(body))
            try:
                c = http.client.HTTPConnection(host, port, timeout=600)
                c.request(self.command, self.path, body=body or None, headers=hdr)
                r = c.getresponse()
            except Exception as e:  # noqa: BLE001
                msg = ("upstream: %s" % e).encode()
                self.send_response(502)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(msg)
                return
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.end_headers()
            try:
                while True:
                    chunk = r.read1(8192)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                c.close()

        do_GET = do_POST = do_PUT = do_DELETE = _go

    return H


def _lib():
    p = str(Path(__file__).resolve().parents[1] / "lib")
    if p not in sys.path:
        sys.path.insert(0, p)


def _default_port() -> int:
    """The kit's port table's `forwarder` (lib/crissa_ports; an offset moves it with the rest)."""
    _lib()
    import crissa_ports
    return crissa_ports.port("forwarder")


def _default_upstream() -> str:
    """The kit's own local brain address, without /v1 (lib/crissa_forwarder.upstream); the paths pass through unchanged."""
    _lib()
    import crissa_forwarder
    return crissa_forwarder.upstream()


def build_gate():
    """The gate, or None (label only) when HOUSE_FACE_FIRST is off or the module cannot be built."""
    try:
        mod = load_gate_module()
        return mod.Gate() if mod.enabled_from_env() else None
    except Exception:  # noqa: BLE001
        return None


def main(argv=None) -> int:
    if os.environ.get("HOUSE_FACE_FIRST_FORWARDER", "0").strip().lower() not in ("1", "true", "on", "yes"):
        print("face-first-forwarder: HOUSE_FACE_FIRST_FORWARDER is not 1: not starting", file=sys.stderr)
        return 3
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=_default_port())
    ap.add_argument("--upstream", default=_default_upstream())
    ap.add_argument("--lane-all-other", action="store_true",
                    help="every request on this port is lane `other` (always true of this hop; the flag states it in the unit)")
    a = ap.parse_args(argv)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.upstream, build_gate()))
    srv.daemon_threads = True
    print("face-first-forwarder: 127.0.0.1:%d -> %s (gate %s)" % (a.port, a.upstream, "on" if build_gate() else "off: label only"), file=sys.stderr, flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
