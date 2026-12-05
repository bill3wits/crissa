"""Her kit source reads the install's CHANGELOG.md, so 'what is new in this version' has a source (build 25, demo)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "knowledge", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_knowledge import sources  # noqa: E402


def test_kit_source_reads_changelog(tmp_path):
    (tmp_path / "README.md").write_text("readme\n")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## 1.0.25\n- she answers her name fast\n")
    refs = {d["title"]: d for d in sources.collect_kit({"pack": str(tmp_path)}, {})}
    assert "CHANGELOG.md" in refs
    assert "answers her name" in refs["CHANGELOG.md"]["text"]
