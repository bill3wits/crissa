"""b30 M1: the Control Panel's quiet poll (his yes 12-16). While no unit file changes, the registry check and the Off
plan reuse the unit names and ask `show` only for this install's units; any change in the unit folders = the full read."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import crissa_units as zu  # noqa: E402

KIT = "/opt/kit"


def _unit(d: Path, name: str, exe: str) -> None:
    (d / name).write_text(f"[Service]\nExecStart={exe}\n")


class FakeSystemd:
    """Answers systemctl from the unit files in one folder; counts what was asked."""

    def __init__(self, d: Path):
        self.d, self.calls = d, []

    def __call__(self, argv, timeout=60.0):
        self.calls.append(argv)
        args = argv[2:]
        if args[:3] == ["show", "-p", "UnitPath"]:
            return 0, str(self.d) + "\n", ""
        if args[:3] == ["show", "-p", "Version"]:
            return 0, "255\n", ""
        if args[0] == "list-unit-files":
            return 0, "".join(f"{p.name} enabled enabled\n" for p in sorted(self.d.glob("*.service"))), ""
        if args[0] == "show":
            units = [a for a in args[1:] if not a.startswith("-p")]
            out = []
            for u in units:
                f = self.d / u
                exe = f.read_text().split("ExecStart=")[1].strip() if f.exists() else ""
                out.append(f"Id={u}\nLoadState=loaded\nActiveState=active\nSubState=running\nType=simple\n"
                           f"FragmentPath={f}\nUser=\nExecStart={{ path={exe} ; argv[]={exe} }}\nTriggeredBy=\n"
                           f"Triggers=\nUnitFileState=enabled\n")
            return 0, "\n".join(out), ""
        return 1, "", "unexpected " + " ".join(args)

    def count(self, what: str) -> int:
        return sum(1 for a in self.calls if a[2] == what)

    def shown(self) -> list:
        return [u for a in self.calls if a[2] == "show" and a[3] != "-p" for u in a[3:] if not u.startswith("-p")]


def _rules():
    return zu.Rules(scopes=("user",), name_prefixes=(), exec_markers=(KIT + "/",))


def _setup(tmp_path, monkeypatch, on="1"):
    monkeypatch.setenv("CRISSA_UNITS_QUIET_POLL", on)
    zu._QUIET.clear()
    zu._UNIT_PATHS.clear()
    d = tmp_path / "units"
    d.mkdir()
    _unit(d, "kit-ear.service", KIT + "/ear.py")
    _unit(d, "kit-face.service", KIT + "/face.py")
    for i in range(40):
        _unit(d, f"other-{i:02d}.service", "/usr/bin/other")
    return d, FakeSystemd(d)


def test_quiet_poll_is_on_by_default_and_zero_turns_it_off():
    assert zu.quiet_poll_on({}) is True
    assert zu.quiet_poll_on({"CRISSA_UNITS_QUIET_POLL": "0"}) is False


def test_unchanged_files_skip_the_full_list_and_ask_only_this_installs_units(tmp_path, monkeypatch):
    d, run = _setup(tmp_path, monkeypatch)
    first = zu.discover(run, notes={"notes": {}}, rules=_rules())
    assert [r["unit"] for r in first] == ["kit-ear.service", "kit-face.service"]
    assert run.count("list-unit-files") == 1
    run.calls.clear()
    for _ in range(3):
        again = zu.discover(run, notes={"notes": {}}, rules=_rules())
        assert [r["unit"] for r in again] == ["kit-ear.service", "kit-face.service"]
    assert run.count("list-unit-files") == 0
    assert sorted(set(run.shown())) == ["kit-ear.service", "kit-face.service"]


def test_a_new_unit_file_brings_the_full_read_back(tmp_path, monkeypatch):
    d, run = _setup(tmp_path, monkeypatch)
    zu.discover(run, notes={"notes": {}}, rules=_rules())
    time.sleep(0.01)
    _unit(d, "kit-new.service", KIT + "/new.py")
    run.calls.clear()
    rows = zu.discover(run, notes={"notes": {}}, rules=_rules())
    assert "kit-new.service" in [r["unit"] for r in rows]
    assert run.count("list-unit-files") == 1


def test_an_edited_unit_file_is_read_again(tmp_path, monkeypatch):
    d, run = _setup(tmp_path, monkeypatch)
    zu.discover(run, notes={"notes": {}}, rules=_rules())
    _unit(d, "other-07.service", KIT + "/moved-into-the-kit.py")
    os.utime(d / "other-07.service", ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    rows = zu.discover(run, notes={"notes": {}}, rules=_rules())
    assert "other-07.service" in [r["unit"] for r in rows]


def test_an_enable_link_in_a_wants_folder_counts_as_a_change(tmp_path, monkeypatch):
    d, run = _setup(tmp_path, monkeypatch)
    zu.discover(run, notes={"notes": {}}, rules=_rules())
    w = d / "default.target.wants"
    w.mkdir()
    before = zu._QUIET["user"]["fp"]
    (w / "kit-ear.service").symlink_to(d / "kit-ear.service")
    assert zu.unit_dirs_fingerprint("user", run) != before


def test_transient_scopes_do_not_count_as_a_change(tmp_path, monkeypatch):
    d, run = _setup(tmp_path, monkeypatch)
    zu.discover(run, notes={"notes": {}}, rules=_rules())
    before = zu.unit_dirs_fingerprint("user", run)
    (d / "run-p123.scope").write_text("[Scope]\n")
    assert zu.unit_dirs_fingerprint("user", run) == before


def test_off_reads_everything_every_time_as_before(tmp_path, monkeypatch):
    d, run = _setup(tmp_path, monkeypatch, on="0")
    for _ in range(2):
        rows = zu.discover(run, notes={"notes": {}}, rules=_rules())
        assert [r["unit"] for r in rows] == ["kit-ear.service", "kit-face.service"]
    assert run.count("list-unit-files") == 4          # reachable + names, twice
    assert len(set(run.shown())) == 42


def test_same_rows_on_and_off(tmp_path, monkeypatch):
    d, run = _setup(tmp_path, monkeypatch)
    zu.discover(run, notes={"notes": {}}, rules=_rules())
    on = zu.discover(run, notes={"notes": {}}, rules=_rules())
    monkeypatch.setenv("CRISSA_UNITS_QUIET_POLL", "0")
    off = zu.discover(run, notes={"notes": {}}, rules=_rules())
    assert on == off
