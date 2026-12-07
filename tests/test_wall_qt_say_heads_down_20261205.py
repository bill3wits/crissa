"""Go to text = heads-down HOLD (build 26, the player's hold op; 95 09:31: "release when Go to text goes off or the Wall
leaves home"). A real SayBar under offscreen Qt, a stub player on 127.0.0.1 recording /v1/tool-work bodies."""
from __future__ import annotations

import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
import wall_qt_say as say  # noqa: E402


def _player():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            seen.append((self.path, body))
            raw = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


class UI:
    def __init__(self):
        self.state = "home"

    def showing(self):
        return True


class Host:
    def __init__(self):
        self.win = QtWidgets.QWidget()
        self.ui = UI()


def _ops(seen):
    return [b.get("op") for p, b in seen if p == "/v1/tool-work"]


def _wait(seen, n, s=3.0):
    t = time.time() + s
    while time.time() < t and len(_ops(seen)) < n:
        time.sleep(0.05)
    return _ops(seen)


@pytest.fixture
def bar(monkeypatch):
    monkeypatch.delenv("HOUSE_WALL_QT_SAY_HEADS_DOWN", raising=False)
    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    srv, seen = _player()
    host = Host()
    b = say.SayBar(host, "http://127.0.0.1:%d" % srv.server_address[1], lambda *a: None)
    yield b, host, seen
    srv.shutdown()


def test_go_to_text_on_holds_off_releases(bar):
    b, host, seen = bar
    b.set_text_mode(True)
    assert _wait(seen, 1) == ["hold"]
    b.set_text_mode(False)
    assert _wait(seen, 2) == ["hold", "release"]


def test_leaving_home_releases_and_coming_back_holds_again(bar):
    b, host, seen = bar
    b.set_text_mode(True)
    _wait(seen, 1)
    host.ui.state = "face"
    b.sync()
    assert _wait(seen, 2) == ["hold", "release"]
    b.sync()                                   # still away: nothing more
    time.sleep(0.3)
    assert _ops(seen) == ["hold", "release"]
    host.ui.state = "home"
    b.sync()
    assert _wait(seen, 3) == ["hold", "release", "hold"]


def test_switched_on_away_from_home_holds_nothing_until_home(bar):
    b, host, seen = bar
    host.ui.state = "face"
    b.set_text_mode(True)
    time.sleep(0.3)
    assert _ops(seen) == []
    host.ui.state = "home"
    b.sync()
    assert _wait(seen, 1) == ["hold"]


def test_the_switch_off_sends_nothing(bar, monkeypatch):
    b, host, seen = bar
    monkeypatch.setenv("HOUSE_WALL_QT_SAY_HEADS_DOWN", "0")
    b.set_text_mode(True)
    b.set_text_mode(False)
    time.sleep(0.3)
    assert _ops(seen) == []
