"""G1: FlashHead's service environment built from the lock (scripts/flashhead-env-setup.py, 2026-11-24). Nothing is
installed here: the commands and the checks only."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_env_setup", ROOT / "scripts" / "flashhead-env-setup.py")
E = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E)


def test_the_lock_pins_the_faster_base():
    v = E.lock_versions(E.LOCK.read_text())
    assert v["torch"] == "2.14.1+cu130" and v["torchao"] == "0.18.0+cu130" and v["triton"] == "3.8.0"
    assert all("==" in l for l in E.LOCK.read_text().splitlines() if l.strip() and not l.startswith("#"))
    assert len(v) > 100


def test_the_commands_build_a_new_venv_from_the_lock(tmp_path):
    venv, inst = E.commands(tmp_path / "env", offline=True, uv="uv")
    assert venv == ["uv", "venv", "--python", "3.11", str(tmp_path / "env"), "--offline"]
    assert inst[:5] == ["uv", "pip", "install", "--python", str(tmp_path / "env" / "bin" / "python")]
    assert inst[inst.index("-r") + 1] == str(E.LOCK) and E.TORCH_INDEX in inst and "--offline" in inst
    assert "--offline" not in E.commands(tmp_path / "env", offline=False)[1]


def test_a_used_folder_is_refused_and_a_mismatch_is_named(tmp_path, capsys):
    (tmp_path / "x").write_text("x")
    assert E.main(["--dir", str(tmp_path), "--dry-run"]) == 2
    assert "not empty" in capsys.readouterr().err
    assert E.compare({"torch": "2.14.1+cu130", "torchao": "0.18.0+cu130", "triton": "3.8.0", "torchvision": "0.29.1+cu130"},
                     E.lock_versions(E.LOCK.read_text())) == []
    assert E.compare({"torch": "2.7.1+cu128"}, {"torch": "2.14.1+cu130"}) == ["torch is 2.7.1+cu128, the lock says 2.14.1+cu130"]


def test_a_dry_run_prints_and_does_nothing(tmp_path, capsys):
    assert E.main(["--dir", str(tmp_path / "new"), "--offline", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "uv venv --python 3.11" in out and "dry run: nothing done" in out and not (tmp_path / "new").exists()


def test_sageattention_is_an_option_off_by_default_and_pinned(tmp_path):
    assert len(E.commands(tmp_path / "env", offline=False)) == 2              # off: the lock alone, as before
    cmds = E.commands(tmp_path / "env", offline=True, uv="uv", sage=True)
    assert len(cmds) == 3 and E.SAGE_PIN == "sageattention==1.0.6"
    assert cmds[2][:3] == ["uv", "pip", "install"] and "--no-deps" in cmds[2] and E.SAGE_PIN in cmds[2]
    assert "--offline" in cmds[2]
