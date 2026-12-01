"""2026-11-30 (the User, 09:48: "agree to those defaults"): the kit ships the lip-sync lead WITHOUT the glass follow. Under heavy
card load the follow (round 45, lib/crissa_lipsync.glass_follow) carried the lead up to its 600 ms ceiling within one reading;
the set value alone holds. config/crissa-mouth.json carries CRISSA_LIPSYNC_GLASS_FOLLOW "0" (the kit's CRISSA_ name after the
export); every process of a kit reads it (the player by the launcher's env, the others from the file); the environment's 1
restores the follow; the source tree keeps the code default (on) for the house and its tests."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
import json, sys
sys.path.insert(0, "lib")
import crissa_lipsync as LS
print(json.dumps({"follow": LS.glass_follow_on()}))
"""


def _tree(tmp: Path, with_machine: bool = False) -> Path:
    tree = tmp / "tree"
    (tree / "lib").mkdir(parents=True)
    (tree / "config").mkdir()
    for name in ("crissa_lipsync.py", "crissa_home.py"):
        shutil.copy(ROOT / "lib" / name, tree / "lib" / name)
    shutil.copy(ROOT / "config" / "crissa-mouth.json", tree / "config" / "crissa-mouth.json")
    if with_machine:
        (tree / "config" / "house-machine.json").write_text("{}")
    return tree


def _follow(tree: Path, home: Path, extra: dict | None = None) -> bool:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "CRISSA_HOME": str(home)}
    env.update(extra or {})
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=str(tree), env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-800:]
    return json.loads(out.stdout.strip().splitlines()[-1])["follow"]


def test_the_kit_mouth_file_ships_the_follow_off():
    env = json.loads((ROOT / "config" / "crissa-mouth.json").read_text(encoding="utf-8"))["env"]
    assert env["CRISSA_LIPSYNC_GLASS_FOLLOW"] == "0"


def test_a_kit_process_without_the_env_reads_off_and_the_env_restores_it(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    tree = _tree(tmp_path)
    assert _follow(tree, home) is False
    assert _follow(tree, home, {"CRISSA_LIPSYNC_GLASS_FOLLOW": "1"}) is True


def test_the_source_tree_keeps_the_code_default(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert _follow(_tree(tmp_path, with_machine=True), home) is True
