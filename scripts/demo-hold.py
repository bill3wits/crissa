#!/usr/bin/env python3
"""Loopback switch for Dev mode, the tuning demo, and Record your lines.

Bind is 127.0.0.1 only. POST {"mode": true|false} opens or closes the
gate. {"demo": true|false} starts or stops the scripted lap, and only
while Dev mode is on. {"hold": true|false} and {"dev": true|false} are
the pause and the extra beats. GET /v1/demo-hold returns the status the
panel paints. GET /v1/demo-lines lists each question and whether a wav
is saved. POST a mono 16-bit wav with the header X-Demo-Line to store
one question. GET /v1/demo-lines/<id> returns that wav for playback.
Stopping writes the lap's off file. This process does not pause
Listening and does not home the wall.
"""
from __future__ import annotations

import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

import demo_hold  # noqa: E402
import demo_lines  # noqa: E402

from urllib.parse import urlparse

# A machine may also reach the panel by its own LAN names: config/house-machine.json `panel_origins`
# (comma-separated origins; the house's file names its two). A pack carries no such file: loopback only.
try:
    import crissa_home as _zh
    _ORIGINS = {o.strip() for o in _zh.house_value("panel_origins").split(",") if o.strip()}
except Exception:  # noqa: BLE001
    _ORIGINS = set()


def _origin_ok(origin: str) -> bool:
    """Loopback pages only (the panel and the wall are on this machine), or one of the house's named hosts."""
    if origin in _ORIGINS:
        return True
    try:
        host = (urlparse(origin).hostname or "").lower()
    except ValueError:
        return False
    return host in ("127.0.0.1", "localhost")


# THE DEMO HELPER KEEPS THE PANEL'S DOOR (CP audit B10, 2026-11-12). It had no face gate and no record, and it parsed
# any content type, so a cross-site text/plain POST (no CORS preflight) could start the scripted lap. Now, while the
# switch is on: the loopback guard first (lib/crissa_guard, the same rule as the panel); /v1/demo-hold takes JSON only
# (415 otherwise, which forces a preflight on any other page); a key that STARTS something (Dev mode on, Demo on, Extra
# beats, Record a line) asks the kit's one face gate (crissa_menu.face_gate: Security Off = open, On = his face,
# Secure / Double Secure = granted, the 11-09 ruling); stopping the lap, Dev mode off and the hold stay open (what only
# stops or quiets her is open to anyone). Every POST writes one dated row (lib/crissa_audit). The callers over HTTP are
# the two panel pages only; the lap itself and xspaces_live read demo_hold's files in-process, never this port.
# Kill CRISSA_DEMO_HOLD_GATE=0 (the old door).
import os as _os  # noqa: E402

GATE_OFFS = ("0", "off", "false", "no")


def gate_on() -> bool:
    return str(_os.environ.get("CRISSA_DEMO_HOLD_GATE", "1")).strip().lower() not in GATE_OFFS


def demo_gate_name(path: str, body: dict) -> str:
    """'' = open to anyone (a stop, Dev mode off, the hold); else the face gate's name."""
    if path == "/v1/demo-lines":
        return "demo_lines"
    b = body if isinstance(body, dict) else {}
    keys = set(b)
    opens = (b.get("demo") is False or str(b.get("demo")).lower() == "false",
             b.get("mode") is False or str(b.get("mode")).lower() == "false")
    if keys and keys <= {"demo", "mode", "hold"} and all(
            k == "hold" or (k == "demo" and opens[0]) or (k == "mode" and opens[1]) for k in keys):
        return ""
    return "demo_start"


def face_refused(name: str) -> dict | None:
    if not name:
        return None
    try:
        import crissa_menu
    except ImportError:
        return None
    got = crissa_menu.face_gate(name)
    return None if got is None else dict(got, note=got.get("error"))


def audit(path: str, body: dict, name: str, code: int, out: dict) -> None:
    try:
        import crissa_audit
        import crissa_home
        b = body if isinstance(body, dict) else {}
        target = " ".join("%s=%s" % (k, b[k]) for k in ("mode", "demo", "hold", "dev", "id") if k in b)
        gate = "open" if not name else ("passed" if crissa_home.adjust_needs_face(name) else "not asked")
        ok = isinstance(out, dict) and out.get("ok") is not False and code < 400
        crissa_audit.record("demo " + path.rsplit("/", 1)[-1], target=target, by="demo", gate=gate,
                            outcome="%d %s" % (code, "ok" if ok else "failed"),
                            why="" if ok else str((out or {}).get("error") or ""))
    except Exception:  # noqa: BLE001
        pass


def _guard_names() -> tuple:
    return tuple(sorted({(urlparse(o).hostname or "").lower() for o in _ORIGINS} - {""}))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _cors(self) -> None:
        origin = self.headers.get("Origin") or ""
        if _origin_ok(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Demo-Line")

    def _json(self, code: int, body: dict) -> None:
        raw = (json.dumps(body) + "\n").encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self._cors()
        self.end_headers()

    def _read_body(self, limit: int) -> bytes | None:
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._json(400, {"ok": False, "error": "bad length"})
            return None
        if n < 0 or n > limit:
            self._json(413, {"ok": False, "error": "too large"})
            return None
        return self.rfile.read(n)

    def _line_id(self) -> str:
        raw = self.headers.get("X-Demo-Line") or ""
        if not raw and "?" in self.path:
            query = self.path.split("?", 1)[1]
            for part in query.split("&"):
                if part.startswith("id="):
                    raw = part[3:]
                    break
        return raw.strip()

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/v1/demo-hold":
            return self._json(200, demo_hold.status())
        if path == "/v1/demo-lines":
            return self._json(200, demo_lines.list_lines())
        prefix = "/v1/demo-lines/"
        if path.startswith(prefix):
            blob = demo_lines.wav_bytes(path[len(prefix):])
            if blob is None:
                return self._json(404, {"ok": False, "error": "no recording"})
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Cache-Control", "no-store")
            self._cors()
            self.end_headers()
            self.wfile.write(blob)
            return
        return self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        gated = gate_on()
        if gated and path in ("/v1/demo-hold", "/v1/demo-lines"):
            import crissa_guard
            if not crissa_guard.check(self, names=_guard_names()):
                return                                 # 403, its own dated row (crissa_guard.audit_refusal)
        if path == "/v1/demo-hold":
            if gated and (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                out = {"ok": False, "error": "send JSON (Content-Type: application/json)"}
                audit(path, {}, "demo_start", 415, out)
                return self._json(415, out)
            raw = self._read_body(4096)
            if raw is None:
                return
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                return self._json(400, {"ok": False, "error": "bad json"})
            if not isinstance(body, dict):
                return self._json(400, {"ok": False, "error": "want an object"})
            name = demo_gate_name(path, body) if gated else ""
            refused = face_refused(name)
            if refused is not None:
                return self._json(200, refused)        # the face gate wrote its own row
            out = demo_hold.apply_body(body)
            if gated:
                audit(path, body, name, 200, out)
            return self._json(200, out)
        if path == "/v1/demo-lines":
            name = demo_gate_name(path, {}) if gated else ""
            refused = face_refused(name)
            if refused is not None:
                return self._json(200, refused)
            beat_id = self._line_id()
            blob = self._read_body(3_000_000)
            if blob is None:
                return
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype == "application/json":
                try:
                    body = json.loads(blob or b"{}")
                except ValueError:
                    return self._json(400, {"ok": False, "error": "bad json"})
                if not isinstance(body, dict):
                    return self._json(400, {"ok": False, "error": "want an object"})
                beat_id = str(body.get("id") or beat_id)
                try:
                    blob = base64.b64decode(body.get("wav") or "", validate=True)
                except ValueError:
                    return self._json(400, {"ok": False, "error": "bad wav"})
            saved = demo_lines.save_upload(beat_id, blob)
            if gated:
                audit(path, {"id": beat_id}, name, 200 if saved.get("ok") else 422, saved)
            return self._json(200 if saved.get("ok") else 422, saved)
        return self._json(404, {"ok": False, "error": "not found"})


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", demo_hold.PORT), Handler)
    print(f"demo-hold on 127.0.0.1:{demo_hold.PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
