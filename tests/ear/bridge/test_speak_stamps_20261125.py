"""Bridge-side timing stamps (2026-11-25, house-rails-09 with house-rails-1d): where the 0.5-1.0 s between her clause's text
and her sound goes. The bridge logs `clause_stamps` (clause in hand; his quiet wait ends at the next speak_stamps' t_enter) and `speak_stamps` (line handed to
speak_blocking -> Popen called -> Popen returned, with house-speak's pid to join its own line-log stamps). Logs only:
nothing she does changes."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()


def test_the_clause_path_stamps_when_her_clause_is_in_hand():
    """her quiet wait = speak_stamps.t_enter (the clause is handed over right after it) - clause_stamps.t_clause"""
    assert '"event": "clause_stamps", "t_clause": round(time.time(), 3)' in SRC


def test_every_spoken_line_stamps_its_spawn_with_the_pid():
    assert '"event": "speak_stamps"' in SRC
    for k in ('"t_enter"', '"t_popen"', '"t_spawned"', '"enter_to_popen_ms"', '"popen_ms"', '"pid"'):
        assert k in SRC, k


def test_the_bridge_still_imports():
    import importlib
    import crissa_bridge.ear_bridge as B
    importlib.reload(B)
    assert callable(B.speak_blocking)
