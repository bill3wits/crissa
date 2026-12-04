"""A mouth-build child that died is started again even when a line starts or ends inside the watcher's pause (2026-12-03 review
of 1.0.23: mouth_patch_prefill_hold set a dead child to None, and _prefill_watch skips None, so the build never came back and
first tiles painted slower until a restart). Read from the conductor's source, as the prebake tests do."""
from __future__ import annotations

from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def test_the_hold_leaves_a_dead_build_for_the_watcher():
    hold = SRC.split("def mouth_patch_prefill_hold(on_air: bool) -> None:", 1)[1].split("\ndef ", 1)[0]
    dead = hold.split("if p.poll() is not None:", 1)[1].split("\n", 2)[1]
    assert "return" in dead and '_PATCH_PREFILL["proc"] = None' not in hold


def test_the_watcher_starts_again_only_what_it_still_holds():
    watch = SRC.split("def _prefill_watch() -> None:", 1)[1].split("\ndef ", 1)[0]
    assert "if p is None or p.poll() is None or p.returncode == 0:" in watch
    assert '_PATCH_PREFILL["proc"] = q' in watch
