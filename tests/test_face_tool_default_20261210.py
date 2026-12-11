"""b28 E5: the glass menu's face-size helper defaults to the kit's own script, never a path of the house's share."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import wall_qt_menu_v2 as M  # noqa: E402


def test_default_helper_is_the_kits_own_and_names_the_state_home(tmp_path):
    env = {"CRISSA_HOME": str(tmp_path), "HOME": str(tmp_path)}
    tool = M.face_tool_path(env)
    assert tool == ROOT / "scripts" / "crissa-face-size.py" and tool.is_file()
    cmd = M.face_tool_cmd(448, env)
    assert cmd[0] == sys.executable and cmd[1] == str(tool) and cmd[-1] == "448" and "--home" in cmd
    assert M.face_tool_cmd("tiles", env)[-1] == "tiles"
    src = (ROOT / "lib" / "wall_qt_menu_v2.py").read_text(encoding="utf-8")
    assert "agents" + "/network" not in src and '"agents" /' not in src


def test_a_named_script_still_runs_under_bash(tmp_path):
    sh = tmp_path / "face-size.sh"
    sh.write_text("#!/bin/sh\n")
    env = {"HOUSE_WALL_QT_FACE_SIZE_SH": str(sh), "HOME": str(tmp_path)}
    assert M.face_tool_cmd(384, env) == ["bash", str(sh), "384"]


def test_an_unoffered_size_is_refused(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        M.face_tool_cmd(300, {"HOME": str(tmp_path)})
