"""b28 A2 (R4): ONE check for "is the tools pack here" = tool_loader.pack_state, and the Kit tab says which of three
cases it is: built in with the kit, installed from a download (with its tag), absent (a wall-only install).
The panel's pack_present and the loader read the same function. Temp folders only; nothing real is touched."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))

from crissa_bridge import tool_loader as L  # noqa: E402
import crissa_panel_v2 as v2  # noqa: E402


def _manifest(folder: Path, name: str):
    (folder / name).mkdir(parents=True)
    (folder / name / "tool.json").write_text("{}")


def test_built_in_installed_and_absent_are_told_apart(tmp_path):
    kit, home = tmp_path / "kit", tmp_path / "home"
    kit.mkdir(), home.mkdir()
    assert L.pack_state(kit, home) == {"state": "absent", "tag": "", "ids": []}
    _manifest(home / "tools.d", "recall")
    (home / "tools.d" / ".installed.json").write_text(json.dumps({"tag": "v1.0.26", "ids": ["recall"], "sha256": "ab"}))
    got = L.pack_state(kit, home)
    assert got["state"] == "installed" and got["tag"] == "v1.0.26" and got["ids"] == ["recall"]
    _manifest(kit / "modules" / "tools", "recall")
    assert L.pack_state(kit, home)["state"] == "built-in"        # built in wins; the tag is still told
    assert L.pack_state(kit, home)["tag"] == "v1.0.26"
    assert L.pack_state(kit, None)["state"] == "built-in"


def test_a_folder_in_tools_d_with_no_install_record_is_not_the_pack(tmp_path):
    """Krew's own manifests also live in tools.d: only the pack's record makes 'installed from a download'."""
    kit, home = tmp_path / "kit", tmp_path / "home"
    kit.mkdir()
    _manifest(home / "tools.d", "krew_board")
    assert L.pack_state(kit, home)["state"] == "absent"


def test_the_panel_asks_the_same_function(tmp_path):
    assert v2.pack_present(ROOT)["crissa-tools"] is True
    assert v2.pack_present(tmp_path)["crissa-tools"] is False
    home = tmp_path / "home"
    _manifest(home / "tools.d", "recall")
    (home / "tools.d" / ".installed.json").write_text(json.dumps({"tag": "v7", "ids": ["recall"]}))
    assert v2.pack_present(tmp_path, home) == {"crissa-tools": True}
    info = v2.pack_info(tmp_path, home)
    assert info["state"] == "installed" and info["line"] == "Crissa Tools v7: installed from a download."
    assert v2.pack_info(ROOT, None)["line"] == "Crissa Tools: built in with this kit."
    assert v2.pack_info(tmp_path / "none", None)["line"] == \
        "Crissa Tools: not here (a wall-only install). Download it below."


def test_the_kit_tab_carries_the_line(tmp_path):
    cfg = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())
    info = v2.pack_info(ROOT, None)
    kit = [t for t in v2.view(cfg, [], pack_info=info)["tabs"] if t["id"] == "kit"][0]
    assert kit["pack"] == {"state": "built-in", "tag": "", "line": "Crissa Tools: built in with this kit."}
    core = [t for t in v2.view(cfg, [], pack_info=info)["tabs"] if t["id"] == "core"][0]
    assert "pack" not in core
