"""(round 2 A) The desk's nightly timer is installed by the launcher's own installer for every install, and removed by its uninstall. The timer does nothing until
the User's setting is on (tests/ear/bridge/test_desk_round_20261214.py). Unit text and the installer's list; a fake systemctl."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_service as S  # noqa: E402
import crissa_desk_units as U  # noqa: E402


class Fake:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, timeout=0):
        self.calls.append(list(argv))
        return 0, "", ""


def _env(tmp_path, **kw):
    return dict({"CRISSA_SYSTEMD_USER_DIR": str(tmp_path / "units"), "CRISSA_LAUNCHAGENTS_DIR": str(tmp_path / "agents"),
                 "CRISSA_APPS_DIR": str(tmp_path / "apps")}, **kw)


def test_the_unit_text_is_the_same_for_every_install():
    t, s = U.timer_text(), U.service_text("/kit/scripts/desk-round.py", "/usr/bin/python3")
    assert "OnCalendar=*-*-* *:00,15,30,45:00" in t and "Persistent=false" in t and "WantedBy=timers.target" in t
    assert "Unit=" not in t and "02:00" not in t
    assert "Type=oneshot" in s and "/kit/scripts/desk-round.py --nightly" in s and "CPUQuota=300%" in s
    assert U.TIMER == "crissa-desk-nightly.timer" and U.SERVICE == "crissa-desk-nightly.service"      # not the desk Wall's crissa-desk.service name space


def test_install_writes_both_units_and_enables_the_timer(tmp_path):
    run = Fake()
    out = S.install([], home=tmp_path, run=run, platform="linux", env=_env(tmp_path), python="/py")
    d = tmp_path / "units"
    assert out["ok"] and (d / U.TIMER).read_text() == U.timer_text() and "--nightly" in (d / U.SERVICE).read_text()
    assert ["systemctl", "--user", "enable", "--now", U.TIMER] in run.calls
    assert run.calls.index(["systemctl", "--user", "daemon-reload"]) < run.calls.index(["systemctl", "--user", "enable", "--now", U.TIMER])


def test_the_kill_switch_writes_nothing(tmp_path):
    run = Fake()
    S.install([], home=tmp_path, run=run, platform="linux", env=_env(tmp_path), python="/py") if False else None
    import os
    os.environ["CRISSA_DESK"] = "0"
    try:
        S.install([], home=tmp_path, run=run, platform="linux", env=_env(tmp_path), python="/py")
    finally:
        del os.environ["CRISSA_DESK"]
    assert not (tmp_path / "units" / U.TIMER).exists() and not any(U.TIMER in c for c in run.calls)


def test_uninstall_removes_them(tmp_path):
    env = _env(tmp_path)
    S.install([], home=tmp_path, run=Fake(), platform="linux", env=env, python="/py")
    run = Fake()
    S.uninstall(run=run, platform="linux", env=env, home=tmp_path)
    assert ["systemctl", "--user", "disable", "--now", U.TIMER] in run.calls
    assert not (tmp_path / "units" / U.TIMER).exists() and not (tmp_path / "units" / U.SERVICE).exists()


def test_a_mac_installs_nothing_of_it(tmp_path):
    run = Fake()
    S.install([], home=tmp_path, run=run, platform="darwin", env=_env(tmp_path), python="/py")
    assert not any(U.TIMER in " ".join(c) for c in run.calls)
