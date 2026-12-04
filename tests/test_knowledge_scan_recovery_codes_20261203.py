"""Her 'your files' scan skips sign-in recovery material by its name (build 25, 2026-12-03): recovery codes, backup
codes, and anything named for MFA, 2FA, OTP or TOTP, a file or a whole folder (which is also left out of its parent's
row). modules/knowledge/crissa_knowledge/scan.py SECRET_WORDS. No model, network service or sound; a tmp_path folder."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "knowledge", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_knowledge import scan  # noqa: E402


@pytest.mark.parametrize("name", ["github-recovery-codes.txt", "Backup-codes-crissa.txt", "recovery_code.md",
                                  "backupcodes.txt", "MFA", "2fa-setup.md", "otp_seeds.txt", "notes/TOTP.txt",
                                  "my mfa.txt"])
def test_these_names_are_secret(name):
    assert scan.secret_name(name)


@pytest.mark.parametrize("name", ["recipes.md", "hotpot.md", "photos-backup.md", "recovery-plan.md", "codes-of-conduct.md",
                                  "travel-plan.md", "MFA/notes.md"])
def test_these_are_not(name):
    assert not scan.secret_name(name)                     # a folder is judged when it is walked, not in a file's path


def test_a_walk_skips_them_and_a_folder_named_mfa(tmp_path):
    root = tmp_path / "Documents"
    (root / "MFA").mkdir(parents=True)
    (root / "MFA" / "notes.md").write_text("inside the MFA folder")
    (root / "github-recovery-codes.txt").write_text("abcd-efgh")
    (root / "Backup-codes-crissa.txt").write_text("1234 5678")
    (root / "recipes.md").write_text("Soup.")
    st: dict = {}
    docs = list(scan.iter_docs([str(root)], st))
    refs = [d["ref"] for d in docs]
    assert refs == ["folder:" + str(root), str(root / "recipes.md")]
    row = docs[0]["text"]
    assert "recipes.md" in row and "MFA" not in row and "recovery" not in row and "Backup" not in row
    assert st["skipped_secret"] == 3
