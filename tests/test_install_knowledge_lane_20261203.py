"""install.sh installs her knowledge lane (2026-12-03 review of 1.0.23: README, CHANGELOG and INSTALL promise it, install.sh ran eight
module installs and not this one, so a stranger's recall fell back to the bridge's keyword index and Setup showed no 'Your files';
the record test installed it by hand)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SH = ROOT / "config" / "crissa-public-templates" / "crissa" / "install.sh"


def test_install_sh_installs_the_knowledge_lane():
    t = SH.read_text(encoding="utf-8")
    assert ".venv/bin/python modules/knowledge/scripts/crissa-knowledge.py --install" in t
    assert t.index("crissa-knowledge.py --install") > t.index("crissa-render.py")      # after the module env exists


def test_the_script_it_names_exists_under_its_shipped_name():
    assert (ROOT / "modules" / "knowledge" / "scripts" / "crissa-knowledge.py").is_file()   # the kit's export renames crissa -> crissa


def test_uv_is_fetched_into_the_place_the_script_looks():
    """2026-12-03, a fresh tiles install with XDG_DATA_HOME set: uv's installer put uv in $XDG_DATA_HOME/../bin and install.sh
    stopped with 'could not fetch uv'. The installer is told where: ~/.local/bin, where the script and its message look."""
    t = SH.read_text(encoding="utf-8")
    assert t.count('UV_INSTALL_DIR="$HOME/.local/bin" sh') == 2
