"""b30 12-21: the review's re-run turns the rounding fact off for ITS OWN thread only; a live turn's calculation in another
thread during that window still carries the fact. No brain runs here."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call as C  # noqa: E402
from crissa_bridge import review_call  # noqa: E402


def test_other_thread_keeps_round_fact_during_rerun(monkeypatch):
    monkeypatch.delenv(C.ROUND_FACT_ENV, raising=False)
    inside, release, seen = threading.Event(), threading.Event(), {}

    def slow(name, args):
        seen["rerun"] = C.round_fact_on()
        inside.set()
        release.wait(5)
        return "ok"

    monkeypatch.setattr(C, "_run_inner", slow)
    t = threading.Thread(target=review_call.rerun, args=({"a": 1},))
    t.start()
    assert inside.wait(5)
    other = C.round_fact_on()          # a live turn's thread, inside the window
    release.set()
    t.join(5)
    assert seen["rerun"] is False      # the re-run itself still takes the plain text
    assert other is True               # the other thread keeps its fact
    assert C.round_fact_on() is True   # and the window closes


def test_window_clears_after_error(monkeypatch):
    monkeypatch.delenv(C.ROUND_FACT_ENV, raising=False)
    monkeypatch.setattr(C, "_run_inner", lambda n, a: (_ for _ in ()).throw(ValueError("x")))
    assert review_call.rerun({}).startswith("ERROR")
    assert C.round_fact_on() is True
