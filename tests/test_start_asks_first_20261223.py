"""Build 30 (the User 2026-12-23: "The software will not do it on its own", "except for setup of course"): after Setup has
finished on this home, a start that finds a part missing (packages, segno, espeak-ng, the voice, the aligner) installs
NOTHING by itself: it says what is missing, the one key or command, and that nothing is downloaded until the person acts.
Before Setup has finished every road is as it was. CRISSA_START_ASKS_FIRST = 1 (default) | report | 0.
Pure: stand-ins for every install, no network, no service, no real package manager."""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_espeak as E  # noqa: E402
import crissa_home as H  # noqa: E402

VOICE_LINE = ("Crissa has no voice installed. Open the Connect page and press Retry voice install. "
              "Nothing is downloaded until you press it.")
ALIGNER_LINE = ("Better mouths are on and the aligner is not installed. Tick Better mouths on the Connect page to "
                "install it. Nothing is downloaded until you do.")
ESPEAK_TAIL = " Nothing is installed until you run it."


def _launcher():
    spec = importlib.util.spec_from_file_location("crissa_launcher_asks", ROOT / "scripts" / "crissa.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _setup(home: Path, done: bool):
    home.mkdir(parents=True, exist_ok=True)
    (home / "init.json").write_text(json.dumps({"done": done}))


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("CRISSA_START_ASKS_FIRST", "CRISSA_PACKAGE_INSTALL", "CRISSA_PACKAGE_CHECK", "CRISSA_EXTRA_INSTALL",
              "CRISSA_ESPEAK_INSTALL", "CRISSA_ALIGNER_AT_START", "CRISSA_PACKAGE_INSTALLED", "HOUSE_ESPEAK_DIR"):
        monkeypatch.delenv(k, raising=False)


# ---- the helper -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw,want", [(None, "1"), ("1", "1"), ("report", "report"), ("REPORT", "report"), ("0", "0"),
                                      ("off", "0"), ("no", "0"), ("junk", "1"), ("", "1")])
def test_the_mode(raw, want):
    env = {} if raw is None else {"CRISSA_START_ASKS_FIRST": raw}
    assert H.start_asks_mode(env) == want


def test_setup_finished_reads_init_json(tmp_path):
    assert H.setup_finished(tmp_path) is False                      # no file
    _setup(tmp_path, False)
    assert H.setup_finished(tmp_path) is False
    _setup(tmp_path, True)
    assert H.setup_finished(tmp_path) is True
    (tmp_path / "init.json").write_text("{not json")
    assert H.setup_finished(tmp_path) is False


def test_asks_only_after_setup_and_only_in_mode_1(tmp_path):
    assert H.start_asks_first("voice", env={}, home_dir=tmp_path) is False            # Setup not finished: today
    _setup(tmp_path, True)
    assert H.start_asks_first("voice", env={}, home_dir=tmp_path) is True
    assert H.start_asks_first("voice", env={"CRISSA_START_ASKS_FIRST": "0"}, home_dir=tmp_path) is False


def test_report_mode_logs_one_line_and_does_not_ask(tmp_path):
    _setup(tmp_path, True)
    seen = []
    got = H.start_asks_first("aligner", env={"CRISSA_START_ASKS_FIRST": "report"}, home_dir=tmp_path, log=seen.append)
    assert got is False and seen == ["a start would ask first: aligner"]
    seen.clear()
    _setup(tmp_path, False)                                                           # before Setup: no line either
    assert H.start_asks_first("aligner", env={"CRISSA_START_ASKS_FIRST": "report"}, home_dir=tmp_path, log=seen.append) is False
    assert seen == []


# ---- D4: packages and segno (scripts/crissa.py) -------------------------------------------------------------------
def _packages(monkeypatch, tmp_path, done):
    z = _launcher()
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    H.HOME = tmp_path                                  # the launcher reads crissa_home.HOME at call time
    monkeypatch.setattr(H, "HOME", tmp_path)
    _setup(tmp_path, done)
    monkeypatch.setattr(z, "missing_packages", lambda python=None: ["opencv-python-headless", "numpy"])
    monkeypatch.setattr(z, "venv_python", lambda root=None: None)
    return z


def test_packages_after_setup_ask_first_and_run_nothing(monkeypatch, tmp_path, capsys):
    z = _packages(monkeypatch, tmp_path, True)
    ran = []
    rc = z.packages_ready([], env={}, install=lambda miss: ran.append(miss) or (True, "installed"))
    assert rc == 2 and ran == []
    err = capsys.readouterr().err
    assert "Crissa needs its packages installed first (missing: opencv-python-headless, numpy)" in err
    assert "From: https://pypi.org (opencv-python-headless, numpy)" in err
    assert "Nothing is installed until you run it." in err


def test_packages_before_setup_install_as_today(monkeypatch, tmp_path):
    z = _packages(monkeypatch, tmp_path, False)
    ran = []
    try:
        rc = z.packages_ready([], env={}, install=lambda miss: ran.append(miss) or (False, "stop"))
    finally:
        os.environ.pop("CRISSA_PACKAGE_INSTALLED", None)
    assert rc == 2 and len(ran) == 1


def test_packages_report_and_zero_install_as_today(monkeypatch, tmp_path, capsys):
    z = _packages(monkeypatch, tmp_path, True)
    for mode in ("report", "0"):
        ran = []
        try:
            z.packages_ready([], env={"CRISSA_START_ASKS_FIRST": mode},
                             install=lambda miss: ran.append(miss) or (False, "stop"))
        finally:
            os.environ.pop("CRISSA_PACKAGE_INSTALLED", None)
        assert len(ran) == 1, mode
    err = capsys.readouterr().err
    assert err.count("a start would ask first: packages") == 1


def test_segno_after_setup_asks_first(monkeypatch, tmp_path, capsys):
    z = _packages(monkeypatch, tmp_path, True)
    monkeypatch.setattr(z, "missing_extras", lambda python=None: ["segno"])
    monkeypatch.setattr(z, "_in_venv", lambda p=None: True)
    ran = []
    got = z.extras_ready(env={}, install=lambda miss: ran.append(miss) or (True, "installed"))
    assert got == ["segno"] and ran == []
    err = capsys.readouterr().err
    assert "no QR code until segno is installed" in err and "From: https://pypi.org (segno)" in err
    assert "Nothing is installed until you run it." in err


def test_segno_before_setup_and_in_report_install_as_today(monkeypatch, tmp_path, capsys):
    z = _packages(monkeypatch, tmp_path, False)
    monkeypatch.setattr(z, "missing_extras", lambda python=None: ["segno"])
    monkeypatch.setattr(z, "_in_venv", lambda p=None: True)
    ran = []
    z.extras_ready(env={}, install=lambda miss: ran.append(miss) or (False, "x"))
    assert len(ran) == 1
    _setup(tmp_path, True)
    z.extras_ready(env={"CRISSA_START_ASKS_FIRST": "report"}, install=lambda miss: ran.append(miss) or (False, "x"))
    assert len(ran) == 2
    assert "a start would ask first: extras" in capsys.readouterr().err


# ---- D5: espeak-ng ----------------------------------------------------------------------------------------------
def _espeak(monkeypatch, tmp_path, done, env=None):
    monkeypatch.setattr(H, "is_house", lambda *a, **k: False)
    _setup(tmp_path, done)
    runs, logs = [], []

    def run(cmd, **kw):
        runs.append(cmd)
        raise AssertionError("an install command ran: %r" % (cmd,))
    which = lambda n: None if n == "espeak-ng" else "/usr/bin/" + n                  # noqa: E731
    got = E.ensure(tmp_path, env=env or {}, which=which, run=run, log=logs.append, platform="linux",
                   download=lambda *a, **k: (_ for _ in ()).throw(AssertionError("a download ran")))
    return got, runs, logs


def test_espeak_after_setup_runs_no_apt_and_no_download(monkeypatch, tmp_path):
    got, runs, logs = _espeak(monkeypatch, tmp_path, True)
    assert got["ok"] is False and runs == []
    assert logs == ["Crissa: better mouths read words by their sounds with espeak-ng, which is not here: "
                    "sudo apt install espeak-ng" + ESPEAK_TAIL]
    assert not (tmp_path / "espeak.json").exists(), "asking is not a failed try"


def test_espeak_before_setup_installs_as_today(monkeypatch, tmp_path):
    monkeypatch.setattr(H, "is_house", lambda *a, **k: False)
    _setup(tmp_path, False)
    runs = []

    class R:
        returncode, stderr, stdout = 1, "x", ""
    got = E.ensure(tmp_path, env={"CRISSA_ESPEAK_UPSTREAM": "0"}, which=lambda n: None if n == "espeak-ng" else "/usr/bin/" + n,
                   run=lambda cmd, **kw: runs.append(cmd) or R(), log=lambda m: None, platform="linux")
    assert runs == [["sudo", "-n", "apt-get", "install", "-y", "espeak-ng"]] and got["ok"] is False


@pytest.mark.parametrize("mode", ["report", "0"])
def test_espeak_report_and_zero_install_as_today(monkeypatch, tmp_path, mode):
    monkeypatch.setattr(H, "is_house", lambda *a, **k: False)
    _setup(tmp_path, True)
    runs, logs = [], []

    class R:
        returncode, stderr, stdout = 1, "x", ""
    E.ensure(tmp_path, env={"CRISSA_START_ASKS_FIRST": mode, "CRISSA_ESPEAK_UPSTREAM": "0"},
             which=lambda n: None if n == "espeak-ng" else "/usr/bin/" + n,
             run=lambda cmd, **kw: runs.append(cmd) or R(), log=logs.append, platform="linux")
    assert len(runs) == 1
    assert (mode == "report") == any("a start would ask first: espeak-ng" in m for m in logs)


# ---- D6: the voice ----------------------------------------------------------------------------------------------
def _voice(monkeypatch, tmp_path, done, env=None):
    z = _launcher()
    import crissa_voice_tiers as VT
    monkeypatch.setattr(VT, "is_house", lambda: False)
    monkeypatch.setattr(H, "is_house", lambda manifest=None: False)
    monkeypatch.setattr(z, "init_needed", lambda env=None: False)
    started = []

    class T:
        def __init__(self, target, name, daemon):
            pass

        def start(self):
            started.append(1)
    monkeypatch.setattr(__import__("threading"), "Thread", T)
    z.LATE_LANES.clear()
    z.LATE_LANES.update({"pocket": {"name": "pocket"}})
    logs = []
    monkeypatch.setattr(z, "_log", lambda msg, plain=None, error=False: logs.append((msg, plain)))
    _setup(tmp_path, done)
    a = argparse.Namespace(no_voice=False, voice=ROOT / "modules" / "voice", tts_url="", tts="",
                           tier={"main": "pocket", "chain": ["pocket", "text"]})
    got = z.install_voice_on_start(a, tmp_path, env=env or {})
    z.LATE_LANES.clear()
    return got, started, logs


def test_voice_after_setup_is_not_installed_and_the_words_are_said(monkeypatch, tmp_path):
    got, started, logs = _voice(monkeypatch, tmp_path, True)
    assert got is False and started == []
    assert [p for _m, p in logs if p] == [VOICE_LINE]


def test_voice_before_setup_installs_as_today(monkeypatch, tmp_path):
    got, started, _logs = _voice(monkeypatch, tmp_path, False)
    assert got is True and started == [1]


@pytest.mark.parametrize("mode", ["report", "0"])
def test_voice_report_and_zero_install_as_today(monkeypatch, tmp_path, mode):
    got, started, logs = _voice(monkeypatch, tmp_path, True, {"CRISSA_START_ASKS_FIRST": mode})
    assert got is True and started == [1]
    assert (mode == "report") == any("a start would ask first: voice" in m for m, _p in logs)


def test_the_retry_key_is_not_behind_the_new_switch():
    """The key's road (lib/crissa_init.py, the Connect page's action) never reads the switch."""
    src = (ROOT / "lib" / "crissa_init.py").read_text()
    assert "start_asks_first" not in src and "CRISSA_START_ASKS_FIRST" not in src


# ---- D7: the aligner --------------------------------------------------------------------------------------------
@pytest.fixture()
def A(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path / "home"))
    for k in ("CRISSA_BETTER_MOUTHS", "CRISSA_BETTER_MOUTHS_DEFAULT", "CRISSA_ALIGNER_RAM_RULE", "CRISSA_ALIGNER_WARM"):
        monkeypatch.delenv(k, raising=False)
    import crissa_aligner
    importlib.reload(H)
    mod = importlib.reload(crissa_aligner)
    monkeypatch.setattr(mod.crissa_home, "is_house", lambda *a, **k: False)
    monkeypatch.setattr(mod, "applicable", lambda: True)
    monkeypatch.setattr(mod, "running", lambda: False)
    monkeypatch.setattr(mod, "default_on", lambda ram=None: True)
    monkeypatch.setattr(mod, "installed", lambda: False)
    started = []
    monkeypatch.setattr(mod.threading, "Thread", lambda target, name, daemon, **k: type(
        "T", (), {"start": lambda self: started.append(name)})())
    mod._started = started
    (tmp_path / "home").mkdir(parents=True, exist_ok=True)
    mod._home_dir = tmp_path / "home"
    yield mod
    monkeypatch.undo()
    importlib.reload(H)
    importlib.reload(crissa_aligner)


def test_aligner_after_setup_does_not_install_and_says_the_words(A, capsys):
    _setup(A._home_dir, True)
    A.boot()
    assert A._started == [] and not A.SETTINGS.exists()
    assert ALIGNER_LINE in capsys.readouterr().out


def test_aligner_before_setup_installs_nothing_and_says_nothing(A, capsys):
    _setup(A._home_dir, False)
    A.boot()
    assert A._started == [] and ALIGNER_LINE not in capsys.readouterr().out


def test_aligner_carry_on_of_a_started_install_stays(A, monkeypatch):
    """An install Setup started (by 'init') that a restart cut short is carried on, even with the switch at 1."""
    _setup(A._home_dir, True)
    A.SETTINGS.write_text(json.dumps({"better": True, "by": "init"}))
    monkeypatch.setattr(A, "better", lambda: True)
    A.boot()
    assert "better-mouths-install" in A._started


@pytest.mark.parametrize("mode", ["report", "0"])
def test_aligner_report_and_zero_install_as_today(A, monkeypatch, capsys, mode):
    _setup(A._home_dir, True)
    monkeypatch.setenv("CRISSA_START_ASKS_FIRST", mode)
    A.boot()
    assert "better-mouths-install" in A._started
    out = capsys.readouterr()
    assert ALIGNER_LINE not in out.out
    assert ("a start would ask first: aligner" in out.err) == (mode == "report")


def test_aligner_the_persons_own_choice_still_wins_and_says_nothing(A, capsys):
    _setup(A._home_dir, True)
    A.SETTINGS.write_text(json.dumps({"better": False, "by": "you"}))
    A.boot()
    assert A._started == [] and ALIGNER_LINE not in capsys.readouterr().out


# ---- the files ----------------------------------------------------------------------------------------------------
def test_the_switch_is_registered_and_owed():
    owed = json.loads((ROOT / "config" / "owed-verdicts.json").read_text())
    rows = owed["rows"]
    assert any(r.get("switch") == "CRISSA_START_ASKS_FIRST" for r in rows)
    sw = (ROOT / "config" / "crissa-switches.json").read_text()
    assert '"CRISSA_START_ASKS_FIRST"' in sw
