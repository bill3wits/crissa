"""Build 31 pre-cut check (2026-12-29): the standard selectable local brains (Qwen4 35B, Qwen3.8 27B, Inkling-2-Mini)
carry local licence copies where their repositories ship a LICENSE file, and both THIRD-PARTY-NOTICES.md and CREDITS.md
record them cleanly."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config"
LIC = CFG / "crissa-licences"
BRAINS_LIC = "config/crissa-licences/brains/"


def _pulls() -> list[dict]:
    return json.loads((CFG / "tested-pulls.json").read_text(encoding="utf-8"))["pulls"]


def test_standard_qwen_rows_define_license_file_under_brains():
    rows = {r["id"]: r for r in _pulls() if r.get("kind") == "brain"}
    for rid in ("qwen4", "qwen38-27b"):
        lf = rows[rid].get("license_file", "")
        assert lf.startswith(BRAINS_LIC), (rid, lf)


def test_every_license_file_exists_non_empty_and_matches_listed_license_size():
    rows = [r for r in _pulls() if r.get("license_file")]
    assert rows
    for r in rows:
        p = ROOT / r["license_file"]
        assert p.is_file(), (r["id"], r["license_file"])
        size = p.stat().st_size
        assert size > 0, (r["id"], r["license_file"])
        lic_entries = [f for f in r.get("files", []) if f.get("path") == "LICENSE"]
        if lic_entries:
            assert size == lic_entries[0]["size"], (r["id"], size, lic_entries[0]["size"])


def test_notices_and_credits_name_the_standard_local_brains_and_files():
    notices = (LIC / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8")
    credits = (LIC / "CREDITS.md").read_text(encoding="utf-8")
    for repo in (
        "RadixArk/Qwen4-35B-A3B-NVFP4",
        "nvidia/Qwen3.8-27B-NVFP4",
        "thinkingmachines/Inkling-2-Mini",
    ):
        assert repo in notices, repo
        assert repo in credits, repo
    assert "Apache-2.0-Qwen4-35B-A3B.txt" in notices
    assert "Apache-2.0-Qwen3.8-27B.txt" in notices
    assert "thinkingmachines.ai/model-acceptable-use-policy" in notices


def test_inkling_sets_use_restriction_for_acceptable_use_policy():
    rows = {r["id"]: r for r in _pulls() if r.get("kind") == "brain"}
    assert rows["inkling"].get("use_restriction") is True
