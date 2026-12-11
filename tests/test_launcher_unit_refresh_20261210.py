"""(b28 E5) An install made before 1.0.28 has its launcher unit pinning the names the kit's own defaults / tuning files
filled (34 on one install), so a later default change never reaches it. The kit drops exactly those lines once, at its own
start: only Environment= lines whose name is in the filled set, nothing else, a backup first, on a copy in these tests."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import crissa_service as S  # noqa: E402

UNIT = ('[Unit]\nDescription=Crissa launcher\n\n[Service]\nType=simple\nWorkingDirectory=' + str(S.ROOT) + '\n'
        'Environment="A_DEFAULT=1"\nEnvironment="MY_OWN=keep"\nEnvironment="B_TUNED=two words"\n'
        'Environment="CRISSA_SERVICE=systemd"\nExecStart="/py" "x.py"\n\n[Install]\nWantedBy=default.target\n')


def test_only_the_filled_names_leave():
    text, gone = S.drop_filled_pins(UNIT, {"A_DEFAULT", "B_TUNED"})
    assert gone == ["A_DEFAULT", "B_TUNED"]
    assert 'MY_OWN=keep' in text and 'CRISSA_SERVICE=systemd' in text and 'ExecStart="/py" "x.py"' in text
    assert "A_DEFAULT" not in text and "B_TUNED" not in text


def test_nothing_to_drop_leaves_the_text_byte_for_byte():
    text, gone = S.drop_filled_pins(UNIT, {"NOT_THERE"})
    assert gone == [] and text == UNIT


def test_refresh_rewrites_a_copy_once_with_a_backup_and_reloads(tmp_path):
    units = tmp_path / "units"
    units.mkdir()
    f = units / S.UNIT
    f.write_text(UNIT, encoding="utf-8")
    calls = []
    out = S.refresh_launcher_unit(tmp_path / "home", {"A_DEFAULT"}, unit_file=f, run=lambda a, t=0: calls.append(a) or (0, "", ""))
    assert out["removed"] == ["A_DEFAULT"] and "A_DEFAULT" not in f.read_text()
    assert [p.name for p in units.iterdir() if ".bak-" in p.name], "a dated backup beside it"
    assert any("daemon-reload" in " ".join(c) for c in calls)
    again = S.refresh_launcher_unit(tmp_path / "home", {"A_DEFAULT"}, unit_file=f, run=lambda a, t=0: calls.append(a) or (0, "", ""))
    assert again["removed"] == [] and again["why"] == "already done"


def test_the_switch_leaves_it_alone(tmp_path):
    f = tmp_path / S.UNIT
    f.write_text(UNIT, encoding="utf-8")
    out = S.refresh_launcher_unit(tmp_path / "home", {"A_DEFAULT"}, unit_file=f, env={"CRISSA_UNIT_REFRESH": "0"})
    assert out["removed"] == [] and f.read_text() == UNIT


def test_no_unit_file_is_not_an_error(tmp_path):
    out = S.refresh_launcher_unit(tmp_path / "home", {"A"}, unit_file=tmp_path / "absent.service")
    assert out["removed"] == []


def test_the_launcher_calls_it_at_its_start():
    src = (Path(__file__).resolve().parents[1] / "scripts" / "crissa.py").read_text(encoding="utf-8")
    assert "crissa_service.refresh_launcher_unit(" in src


def test_another_installs_unit_is_never_touched(tmp_path):
    f = tmp_path / S.UNIT
    other = UNIT.replace(str(S.ROOT), "/somewhere/else")
    f.write_text(other, encoding="utf-8")
    out = S.refresh_launcher_unit(tmp_path / "home", {"A_DEFAULT"}, unit_file=f)
    assert out["removed"] == [] and f.read_text() == other
