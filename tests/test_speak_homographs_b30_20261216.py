"""B30 live fault F5: 'read' after a count or a plural noun of documents is past ('red'); 'job' is always the common noun."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
import speakable as S  # noqa: E402

CASES = [
    ("The helpers went through 3 documents read.", "The helpers went through 3 documents red."),
    ("Of 3 documents, 2 read.", "Of 3 documents, 2 red."),
    ("Done 2 of 3 read.", "Done 2 of 3 red."),
    ("All the pages read fine.", "All the pages red fine."),
    ("See page 3. Read the memo.", "See page 3. Reed the memo."),
    ("Please read the memo.", "Please reed the memo."),
    ("I read it yesterday.", "I red it yesterday."),
    ("Job 2 is done.", "Jahb 2 is done."),
    ("The job finished and the jobs ran.", "The jahb finished and the jahbs ran."),
    ("Background job one is running.", "Background jahb one is running."),
]


@pytest.mark.parametrize("src,want", CASES)
def test_b30(monkeypatch, src, want):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.for_speech(src) == want


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "0")
    for src, _ in CASES:
        assert S.for_speech(src) == src


def test_the_new_spoken_lines_do_not_use_read_as_a_past_participle():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "modules" / "ear" / "crissa_bridge"
    assert "document%s read" not in (root / "helpers_call.py").read_text(encoding="utf-8")
    assert "judge read it" not in (root / "judge_call.py").read_text(encoding="utf-8")
