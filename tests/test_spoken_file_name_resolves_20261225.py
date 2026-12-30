"""S26 fault 1 (12-25 drill): a file name as it was SPOKEN ('underwriting summary filled 4.xlsx') reads the one file it names;
several files (DRAFT / CHECKED) are listed newest first and none is read; a not-found list is newest first. No sound, no model."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import local_docs  # noqa: E402


@pytest.fixture
def outs(tmp_path, monkeypatch):
    d = tmp_path / "outputs"
    d.mkdir()
    monkeypatch.setenv(local_docs.OUT_DIR_ENV, str(d))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CRISSA_FENCE_MARK_RESOLVED", raising=False)

    def mk(name, age):
        p = d / name
        p.write_text("x")
        t = time.time() - age
        os.utime(p, (t, t))
        return p
    return mk


def _res(name):
    return local_docs.resolve_readable_file(name, read_outputs=True)


def test_one_file_by_its_spoken_name_is_read(outs):
    want = outs("underwriting-summary-filled-4-CHECKED.xlsx", 10)
    outs("underwriting-summary-filled-2-CHECKED.xlsx", 5000)
    p, err = _res("outputs/underwriting summary filled 4 CHECKED.xlsx")
    assert p == want.resolve() and not err


def test_several_matches_are_listed_newest_first_and_none_is_read(outs):
    outs("underwriting-summary-filled-4-DRAFT.xlsx", 50)
    outs("underwriting-summary-filled-4-CHECKED.xlsx", 10)
    outs("underwriting-summary-filled-4-DRAFT.review.json", 5)
    outs("underwriting-summary-filled-2-CHECKED.xlsx", 5000)
    p, err = _res("outputs/underwriting summary filled 4.xlsx")
    assert p is None
    assert err.index("filled-4-CHECKED.xlsx") < err.index("filled-4-DRAFT.xlsx")
    assert "filled-2" not in err and "review.json" not in err


def test_a_not_found_list_is_newest_first_and_not_cut_alphabetically(outs):
    for i, n in enumerate(["a-underwriting-1.xlsx", "b-underwriting-2.xlsx", "c-underwriting-3.xlsx", "d-underwriting-4.xlsx",
                           "e-underwriting-5.xlsx", "z-underwriting-new.xlsx"]):
        outs(n, 1000 - i * 100)
    outs("z-underwriting-new.xlsx", 1)
    p, err = _res("outputs/underwriting.xlsx")
    assert p is None and "z-underwriting-new.xlsx" in err
    assert err.index("z-underwriting-new.xlsx") < err.index("e-underwriting-5.xlsx")


def test_kill_switch_is_as_before(outs, monkeypatch):
    outs("underwriting-summary-filled-4-CHECKED.xlsx", 10)
    monkeypatch.setenv("CRISSA_FENCE_MARK_RESOLVED", "0")
    p, err = _res("outputs/underwriting summary filled 4 CHECKED.xlsx")
    assert p is None and err.startswith("File not found")
