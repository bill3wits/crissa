"""b30 M3 (his 12-16 'make any system like mine have same experience at boot by default'): Setup's 'Start Crissa when this computer
turns on' box starts TICKED, and Setup's end records ON when the person left it; unticking is kept; a hand install outside Setup
stays off (LOGIN_DEFAULT); CRISSA_LOGIN_PRESET=0 = as 29. docs/INSTALL.md says the same."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import crissa_init as I  # noqa: E402
import crissa_service as S  # noqa: E402


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(I, "_home", lambda: tmp_path)
    for k in ("CRISSA_LOGIN", "CRISSA_LOGIN_PRESET"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def _fake_install(seen):
    return lambda args, home=None, start=None: seen.append(S.login_wanted(home)) or {"ok": True, "note": "installed"}


def _fake_set(seen_calls, home):
    def f(on, home=None, by=""):
        seen_calls.append((on, by))
        S._write(Path(home) / S.LOGIN_FILE, {"on": bool(on), "by": by})
        return {"ok": True}
    return f


def test_the_box_starts_ticked_until_the_person_chooses(home):
    assert I.login_view()["on"] is True
    S._write(home / S.LOGIN_FILE, {"on": False, "by": "init"})
    assert I.login_view()["on"] is False                                  # unticked is kept


def test_setups_end_records_on_before_installing_when_nothing_was_chosen(home):
    calls, seen = [], []
    out = I.install_service(env={"CRISSA_LAUNCHER_ARGS": "[]"}, install=_fake_install(seen), set_login=_fake_set(calls, home))
    assert calls == [(True, "setup-preset")] and seen == [True]           # the install sees ON, so it enables at login
    assert "start at login: on" in out["note"]


def test_a_choice_already_made_is_never_overwritten(home):
    S._write(home / S.LOGIN_FILE, {"on": False, "by": "init"})
    calls, seen = [], []
    I.install_service(env={"CRISSA_LAUNCHER_ARGS": "[]"}, install=_fake_install(seen), set_login=_fake_set(calls, home))
    assert calls == [] and seen == [False]


def test_the_switch_off_is_as_29(home, monkeypatch):
    monkeypatch.setenv("CRISSA_LOGIN_PRESET", "0")
    calls, seen = [], []
    I.install_service(env={"CRISSA_LAUNCHER_ARGS": "[]", "CRISSA_LOGIN_PRESET": "0"}, install=_fake_install(seen),
                      set_login=_fake_set(calls, home))
    assert calls == [] and seen == [False] and I.login_view()["on"] is False


def test_a_hand_install_outside_setup_stays_off(home):
    assert S.LOGIN_DEFAULT is False and S.login_wanted(home) is False and not S.login_chosen(home)
    assert S.login_chosen(home, env={"CRISSA_LOGIN": "0"})


def test_a_fake_installer_alone_never_touches_the_real_login(home, monkeypatch):
    monkeypatch.setattr(S, "set_login", lambda *a, **k: pytest.fail("the real set_login was reached"))
    I.install_service(env={"CRISSA_LAUNCHER_ARGS": "[]"}, install=lambda args, home=None, start=None: {"ok": True})


def test_the_install_guide_says_what_happens():
    t = (ROOT / "config" / "crissa-public-templates" / "crissa" / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    assert "the box starts\n  ticked" in t and "not started at login unless you choose it" in t
