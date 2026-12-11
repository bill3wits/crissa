"""12-10 (his ask: a program icon on the desktop to start it with a double click): crissa_window.install_dock also writes
Crissa.desktop on the person's desktop, once, trusted; CRISSA_DESKTOP_ICON=0 = none. Injected `run`, temp home: no real gio,
gsettings or xdg call."""
from __future__ import annotations

import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_home  # noqa: E402
import crissa_window as W  # noqa: E402

PY, LAUNCH = "/opt/crissa/.venv/bin/python", Path("/opt/crissa/scripts/crissa.py")


@pytest.fixture(autouse=True)
def _not_the_house(monkeypatch):
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)


class Rig:
    def __init__(self, tmp, xdg=True, make_desktop=True):
        self.home, self.state, self.apps = tmp / "home", tmp / "state", tmp / "apps"
        self.desk = self.home / "Desktop"
        self.home.mkdir()
        if make_desktop:
            self.desk.mkdir()
        self.ran, self.xdg = [], xdg
        self.env = {"HOME": str(self.home), "CRISSA_APPS_DIR": str(self.apps), "CRISSA_DESKTOP_ICON": "1", "CRISSA_DOCK_PIN": "0"}

    def run(self, argv, **kw):
        self.ran.append(argv)
        if argv[:1] == ["xdg-user-dir"]:
            return types.SimpleNamespace(returncode=0 if self.xdg else 1, stdout=str(self.desk) + "\n" if self.xdg else "")
        return types.SimpleNamespace(returncode=0, stdout="")

    def install(self, **kw):
        return W.install_dock(PY, LAUNCH, home=self.state, env=dict(self.env, **kw), run=self.run)


def test_written_once_with_the_right_exec_mode_and_trusted_call(tmp_path):
    r = Rig(tmp_path)
    out = r.install()
    f = r.desk / "Crissa.desktop"
    assert out["desktop"] == str(f) and f.is_file()
    assert 'Exec="%s" "%s" --window\n' % (PY, LAUNCH) in f.read_text()
    assert f.read_text() == (r.apps / "crissa.desktop").read_text()
    assert os.stat(f).st_mode & 0o777 == 0o755
    assert ["gio", "set", str(f), "metadata::trusted", "true"] in r.ran
    assert W.desktop_file_name() == "Crissa.desktop"
    assert W._read(r.state / W.DOCK_RECORD)["desktop_once"] is True


def test_the_fallback_is_home_desktop_when_xdg_says_nothing(tmp_path):
    r = Rig(tmp_path, xdg=False)
    assert r.install()["desktop"] == str(r.desk / "Crissa.desktop")


def test_switch_zero_writes_no_desktop_file(tmp_path):
    r = Rig(tmp_path)
    out = r.install(CRISSA_DESKTOP_ICON="0")
    assert out["desktop"] == "" and not (r.desk / "Crissa.desktop").exists() and (r.apps / "crissa.desktop").is_file()
    assert not any(a[:1] == ["gio"] for a in r.ran)


def test_never_on_the_house(tmp_path, monkeypatch):
    r = Rig(tmp_path)
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: True)
    assert r.install()["ok"] is False and not (r.desk / "Crissa.desktop").exists()


def test_not_recreated_after_the_person_deletes_it(tmp_path):
    r = Rig(tmp_path)
    r.install()
    (r.desk / "Crissa.desktop").unlink()
    out = r.install()
    assert out["desktop"] == "" and not (r.desk / "Crissa.desktop").exists()


def test_remove_dock_removes_it_only_when_ours(tmp_path):
    r = Rig(tmp_path)
    r.install()
    W.remove_dock(home=r.state, env=r.env, run=r.run)
    assert not (r.desk / "Crissa.desktop").exists()
    mine = r.desk / "Crissa.desktop"
    mine.write_text("the person's own file")                # not ours: the record names none
    (tmp_path / "b").mkdir()
    r2 = Rig(tmp_path / "b")
    other = r2.desk / "Crissa.desktop"
    other.write_text("the person's own file")
    W.remove_dock(home=r2.state, env=r2.env, run=r2.run)
    assert other.read_text() == "the person's own file"


def test_a_missing_desktop_folder_is_a_quiet_skip(tmp_path):
    r = Rig(tmp_path, make_desktop=False)
    out = r.install()
    assert out["ok"] is True and out["desktop"] == "" and out["desktop_why"] == "no desktop folder"
    assert not r.desk.exists()
    assert "desktop_once" not in W._read(r.state / W.DOCK_RECORD)


def test_a_failed_trust_call_is_not_an_error(tmp_path):
    r = Rig(tmp_path)

    def run(argv, **kw):
        if argv[:1] == ["gio"]:
            raise OSError("no gio")
        return r.run(argv, **kw)
    out = W.install_dock(PY, LAUNCH, home=r.state, env=r.env, run=run)
    assert out["ok"] and (r.desk / "Crissa.desktop").is_file()
