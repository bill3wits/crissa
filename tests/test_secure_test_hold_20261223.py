"""The timed TEST hold (12-23): a lock file that lets a restart bring Double Secure back, shipped off.
Stand-ins only: no camera, no PAM, no real presence service."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "presence"))

from crissa_presence import paths as PATHS  # noqa: E402
from crissa_presence import test_hold as TH  # noqa: E402
from crissa_presence import service as S  # noqa: E402

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _data(tmp_path, monkeypatch):
    monkeypatch.setattr(PATHS, "DATA", tmp_path / "data")
    (tmp_path / "data").mkdir()
    monkeypatch.delenv("CRISSA_SECURE_TEST_HOLD", raising=False)
    return tmp_path


def _write_raw(until, made, mode=0o600):
    p = TH.path()
    p.write_text(json.dumps({"until": until, "made": made, "hours": (until - made) / 3600}))
    os.chmod(p, mode)


def test_write_read_cap_expiry_and_refusals():
    rec = TH.write(12, now=NOW)
    assert TH.read(now=NOW + 60)["until"] == NOW + 12 * 3600
    assert oct(TH.path().stat().st_mode & 0o777) == "0o600"
    assert TH.write(13, now=NOW)["hours"] == 12
    with pytest.raises(ValueError):
        TH.write(0, now=NOW)
    assert TH.read(now=NOW + 13 * 3600) is None and not TH.path().exists()      # expired: gone
    _write_raw(NOW + 20 * 3600, NOW)                                            # a hand-made 20 h lock
    assert TH.read(now=NOW + 1) is None and not TH.path().exists()
    _write_raw(NOW + 3600, NOW, mode=0o666)                                     # world-writable
    os.chmod(TH.path(), 0o666)
    assert TH.read(now=NOW + 1) is None and not TH.path().exists()
    assert TH.read() is None and TH.clear() is False
    TH.write(1)
    assert TH.clear() is True and TH.read() is None


class Stub:
    """The smallest stand-in: the real helpers, a recorded Secure-on."""
    _begin_keyboard_hold = S.PresenceService._begin_keyboard_hold
    _kick_test_hold = S.PresenceService._kick_test_hold
    _restore_test_hold = S.PresenceService._restore_test_hold
    _clear_test_hold = S.PresenceService._clear_test_hold
    visit_lamp_release = S.PresenceService.visit_lamp_release
    _visit_secure_off = S.PresenceService._visit_secure_off
    drop_to_guest = S.PresenceService.drop_to_guest

    def __init__(self):
        self._visit_hold = False
        self._visit_hold_at = 0.0
        self._visit_secure_lock = threading.RLock()
        self.on = []

    def _visit_secure_on(self, *, reason="click"):
        self.on.append(reason)

    def get(self):
        return None

    def _set(self, _):
        pass

    def visit_lamp_pub(self):
        return {"hold": self._visit_hold}


def _go(svc):
    svc._kick_test_hold(force=True, wait=0)


def test_start_restores_only_with_switch_and_valid_file(capsys, monkeypatch):
    svc = Stub()
    TH.write(12)
    _go(svc)                                    # switch at 0 (default): nothing
    assert svc._visit_hold is False and svc.on == [] and capsys.readouterr().out == ""
    monkeypatch.setenv("CRISSA_SECURE_TEST_HOLD", "1")
    TH.clear()
    _go(svc)                                    # no file
    assert svc._visit_hold is False and capsys.readouterr().out == ""
    _write_raw(time.time() - 10, time.time() - 3600)
    _go(svc)                                    # expired
    assert svc._visit_hold is False and svc.on == [] and capsys.readouterr().out == ""
    TH.write(12)
    _go(svc)
    assert svc._visit_hold is True and svc.on == ["test_hold"]
    assert "[visit-lamp] SECURE held (test hold, until " in capsys.readouterr().out


def test_pytest_guard_without_force(monkeypatch):
    monkeypatch.setenv("CRISSA_SECURE_TEST_HOLD", "1")
    TH.write(12)
    svc = Stub()
    svc._kick_test_hold()                       # under pytest and not asked: nothing
    assert svc._visit_hold is False


def test_keyboard_hold_uses_the_same_helper():
    import inspect
    src = inspect.getsource(S.PresenceService.visit_lamp_hold)
    assert "_begin_keyboard_hold" in src and "_visit_hold = True" not in src
    assert "_begin_keyboard_hold" in inspect.getsource(S.PresenceService._restore_test_hold)


def test_a_persons_release_clears_a_restart_does_not():
    svc = Stub()
    TH.write(12)
    try:
        svc.drop_to_guest(reason="restart")
    except Exception:
        pass
    assert TH.read() is not None                # a restart-reason drop keeps the lock
    svc._visit_hold = True
    svc.visit_lamp_release()
    assert TH.read() is None
    TH.write(12)
    svc._visit_hold = True
    svc.__dict__["_visit_secure"] = True
    try:
        svc._visit_secure_off(reason="entry_face")      # a face at the door: reported, not obeyed
    except Exception:
        pass
    assert TH.read() is not None
    try:
        svc._visit_secure_off(reason="click")           # the click road
    except Exception:
        pass
    assert TH.read() is None


def _script():
    spec = importlib.util.spec_from_file_location("sh20261223", ROOT / "scripts" / "crissa-secure-hold.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _server(payload):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            b = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_command_set_status_clear(capsys, monkeypatch):
    sh = _script()
    srv = _server({"ok": True, "hold": True})
    try:
        monkeypatch.setenv("CRISSA_PORT_PRESENCE", str(srv.server_address[1]))
        assert sh.main(["set", "--hours", "20"]) == 0
        out = capsys.readouterr().out
        assert "Locked until" in out and "CRISSA_SECURE_TEST_HOLD" in out
        assert TH.read()["hours"] == 12
        assert sh.main(["status"]) == 0 and "Locked until" in capsys.readouterr().out
        assert sh.main(["clear"]) == 0 and TH.read() is None
        assert sh.main(["status"]) == 0 and "Not locked" in capsys.readouterr().out
    finally:
        srv.shutdown()
    srv = _server({"ok": True, "hold": False})
    try:
        monkeypatch.setenv("CRISSA_PORT_PRESENCE", str(srv.server_address[1]))
        assert sh.main(["set"]) == 2
        assert capsys.readouterr().out.strip() == sh.NOT_HELD and not TH.path().exists()
    finally:
        srv.shutdown()
    monkeypatch.setenv("CRISSA_PORT_PRESENCE", "1")          # nothing listens
    assert sh.main(["set"]) == 2
    out = capsys.readouterr().out
    assert len(out.strip().splitlines()) == 1 and "Traceback" not in out and not TH.path().exists()


def test_the_command_never_asks_for_a_password():
    src = (ROOT / "scripts" / "crissa-secure-hold.py").read_text()
    assert "getpass" not in src and "input(" not in src and "verify_password" not in src


def test_a_lock_made_in_the_future_is_refused(tmp_path, monkeypatch):
    """The foreman 12-23: until - made within 12 h is not enough; a 'made' time ahead of the clock is a hand-made longer lock."""
    import json, os, importlib, time
    from crissa_presence import test_hold as th
    p = tmp_path / "secure_test_hold.json"
    monkeypatch.setattr(th, "path", lambda: p)
    now = time.time()
    p.write_text(json.dumps({"until": now + 100 * 3600.0, "made": now + 90 * 3600.0, "hours": 10}))
    os.chmod(p, 0o600)
    assert th.read(now) is None
    assert not p.exists()


def test_the_starts_own_look_missing_does_not_end_a_hold(monkeypatch, capsys):
    """Found live 12-23 17:11: the test hold restored Double Secure, then this start's own token look (nobody at the desk) dropped it.
    Under a hold faces do not matter: a miss burns the token and the hold stays. Without a hold a miss drops to guest, as before."""
    from crissa_presence import visit_lamp as vl
    from crissa_presence import secure_token as stok
    burned, dropped = [], []
    monkeypatch.setattr(vl, "load_token", lambda: {"user": "u1", "hold": True})
    monkeypatch.setattr(vl, "clear_token", lambda: burned.append(1))
    monkeypatch.setattr(stok, "decide", lambda tok, uid: {"act": "reauth", "hold": True})

    class Look(Stub):
        visit_secure_from_token = S.PresenceService.visit_secure_from_token

        def _user_id(self):
            return "u1"

        def _desk_look_once(self, uid, force=False, owner=""):
            return {"found": False, "best_sim": 0.0, "n_faces": 0, "via": "desk"}

        def drop_to_guest(self, *, reason="restart", burn_token=False):
            dropped.append(reason)
            self._visit_hold = False
            return {}

    svc = Look()
    svc._visit_hold = True
    out = svc.visit_secure_from_token(reason="restart_token")
    assert svc._visit_hold is True and dropped == [] and burned == [1]
    assert out.get("via") == "token_miss_held"
    assert "the hold stays" in capsys.readouterr().out
    svc2 = Look()
    out2 = svc2.visit_secure_from_token(reason="restart_token")
    assert dropped == ["token_miss"] and out2.get("via") == "token_miss"
