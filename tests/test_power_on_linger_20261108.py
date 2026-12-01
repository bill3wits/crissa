"""Start at power-on (the User 2026-11-08): set_login(on) also turns linger on; off undoes ONLY what Crissa turned on; a refusal
falls back to at-login with the reason; kill CRISSA_LINGER=0. A stub loginctl/systemctl: nothing here touches the machine."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import pytest  # noqa: E402
import crissa_service as zs  # noqa: E402


class Stub:
    def __init__(self, lingering=False, refuse=False):
        self.lingering, self.refuse, self.calls = lingering, refuse, []

    def __call__(self, argv, timeout=30.0):
        self.calls.append(list(argv))
        if argv[0] == "loginctl":
            if argv[1] == "show-user":
                return 0, "yes\n" if self.lingering else "no\n", ""
            if self.refuse:
                return 1, "", "Interactive authentication required."
            self.lingering = argv[1] == "enable-linger"
            return 0, "", ""
        return 0, "", ""                                   # systemctl


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("CRISSA_LINGER", raising=False)
    monkeypatch.setattr(zs, "manager", lambda platform=None: "systemd")
    f = tmp_path / "crissa-launcher.service"
    f.write_text("[Unit]\n")
    monkeypatch.setattr(zs, "service_file", lambda platform=None, env=None: f)
    monkeypatch.setattr(zs, "_login_user", lambda: "someone")


def _loginctl(st, verb):
    return [c for c in st.calls if c[0] == "loginctl" and c[1] == verb]


def test_on_turns_linger_on_and_off_turns_it_off_again_when_crissa_did_it(tmp_path):
    st = Stub(lingering=False)
    out = zs.set_login(True, home=tmp_path, run=st)
    assert out["ok"] and st.lingering and _loginctl(st, "enable-linger") and "turns on" in out["note"]
    off = zs.set_login(False, home=tmp_path, run=st)
    assert off["ok"] and st.lingering is False and _loginctl(st, "disable-linger")


def test_linger_already_on_is_left_on_when_crissa_turns_off(tmp_path):
    st = Stub(lingering=True)                              # his machine: crew, ops and krew start at power-on because of it
    zs.set_login(True, home=tmp_path, run=st)
    assert not _loginctl(st, "enable-linger")
    off = zs.set_login(False, home=tmp_path, run=st)
    assert st.lingering is True and not _loginctl(st, "disable-linger")
    assert "left start-before-login as it was" in off["note"]


def test_a_second_on_after_crissas_own_keeps_it_crissas(tmp_path):
    st = Stub(lingering=False)
    zs.set_login(True, home=tmp_path, run=st)
    zs.set_login(True, home=tmp_path, run=st)              # already lingering now, but it was Crissa's doing
    zs.set_login(False, home=tmp_path, run=st)
    assert st.lingering is False


def test_a_refusal_falls_back_to_login_and_says_why(tmp_path):
    st = Stub(lingering=False, refuse=True)
    out = zs.set_login(True, home=tmp_path, run=st)
    assert out["ok"] is True and out["linger"] is False
    assert "starts at each login" in out["note"] and "Interactive authentication required" in out["note"]
    assert zs.login_wanted(tmp_path) is True                # the at-login choice stands


def test_killed_touches_no_linger(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_LINGER", "0")
    st = Stub(lingering=False)
    out = zs.set_login(True, home=tmp_path, run=st)
    assert not any(c[0] == "loginctl" for c in st.calls) and out["note"] == "Crissa starts at each login."


def test_macos_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(zs, "manager", lambda platform=None: "launchd")
    st = Stub()
    out = zs.set_login(True, home=tmp_path, run=st)
    assert not any(c[0] == "loginctl" for c in st.calls) and out["ok"] is not None


# ---- the split: boot headless, the window unit, attach-session --------------------------------------------------
def test_the_window_unit_waits_for_the_graphical_session_and_calls_attach_session():
    txt = zs.window_unit_text("/usr/bin/python3")
    assert "WantedBy=graphical-session.target" in txt and "Type=oneshot" in txt
    assert "--attach-session" in txt and "After=graphical-session.target" in txt


def test_install_writes_and_enables_the_window_unit_with_the_login_choice(tmp_path, monkeypatch):
    monkeypatch.setattr(zs, "launch_argv", lambda args, python=None: ["/usr/bin/python3", "x.py"])
    f = zs.service_file()
    st = Stub()
    zs.set_login(True, home=tmp_path, run=st)
    out = zs.install(home=tmp_path, start=False, run=st)
    assert (f.with_name(zs.WINDOW_UNIT)).is_file()
    assert any(c[-2:] == ["enable", zs.WINDOW_UNIT] for c in st.calls), st.calls
    st2 = Stub()
    zs.set_login(False, home=tmp_path, run=st2)
    assert any(c[-2:] == ["disable", zs.WINDOW_UNIT] for c in st2.calls)
    assert out["ok"]
    zs.uninstall(run=st2, home=tmp_path)
    assert not f.with_name(zs.WINDOW_UNIT).exists()


def _crissa():
    import importlib.util
    spec = importlib.util.spec_from_file_location("crissa_launcher_t", ROOT / "scripts" / "crissa.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_a_service_start_with_no_display_is_headless_not_exit_2(monkeypatch):
    z = _crissa()
    env = {"CRISSA_SERVICE": "systemd"}
    assert z.boot_headless(env, "linux") is True
    assert z.boot_headless(dict(env, DISPLAY=":0"), "linux") is False, "a session exists: the desk starts as ever"
    assert z.boot_headless({}, "linux") is False, "by hand with no display: the old plain exit with its words"
    assert z.boot_headless(dict(env, CRISSA_BOOT_HEADLESS="0"), "linux") is False


def test_attach_session_asks_the_launcher_for_the_wall_then_shows_the_window():
    z = _crissa()
    asked, shown = [], []
    rc = z.attach_session_cmd(object(), home="/h", request=lambda h, n, a: asked.append((h, n, a)) or {"ok": True, "job": "j1"},
                              window=lambda a: shown.append(a) or 0)
    assert asked == [("/h", "wall", "start")] and len(shown) == 1 and rc == 0
    z.attach_session_cmd(object(), home="/h", request=lambda h, n, a: {"ok": False, "error": "not running"}, window=lambda a: 0)
