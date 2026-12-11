"""A2-fix (build 28): a loader that finds ZERO valid manifests changes nothing (never "no tools at all").

With CRISSA_TOOL_LOADER=1 and no manifest anywhere, the tool list stays exactly as with the loader off and one line is
logged. One or more manifests: as before. Nothing here touches the real home."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
from crissa_bridge import display_call  # noqa: E402
from crissa_bridge import tool_loader as L  # noqa: E402

TOOLS = [{"function": {"name": "recall"}}, {"function": {"name": "render"}}]


@pytest.fixture
def empty(monkeypatch, tmp_path):
    d = tmp_path / "none"
    d.mkdir()
    monkeypatch.setenv("CRISSA_TOOLS_DIR", str(d))
    monkeypatch.setattr(L, "HOME", tmp_path / "home")
    return tmp_path


def test_zero_manifests_changes_nothing_and_logs_one_line(empty, capsys):
    assert L.statuses() == []
    assert L.offered(TOOLS) == TOOLS
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "no manifests" in err


def test_a_stray_wall_only_file_means_nothing(empty):
    """b28: no installer option writes a wall-only marker, so none is read: a file of that name changes nothing."""
    (empty / "home" / "tools.d").mkdir(parents=True)
    (empty / "home" / "tools.d" / ".wall-only").write_text("")
    assert L.offered(TOOLS) == TOOLS


def test_with_a_manifest_the_loader_behaves_as_before(empty):
    m = json.loads((ROOT / "modules" / "tools" / "recall" / "tool.json").read_text())
    m["needs"] = {"wall": [], "hardware": ["gpu"], "services": [], "env": ["NEVER_SET_X"]}
    d = empty / "none" / "recall"
    d.mkdir()
    (d / "tool.json").write_text(json.dumps(m))
    assert [t["function"]["name"] for t in L.offered(TOOLS)] == ["render"]
