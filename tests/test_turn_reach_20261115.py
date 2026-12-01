"""Turn reach (house-rails-20, 2026-11-15): the turned tile's cover and erase fade out by a fraction of the head size from her lips; dark, off = identical."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_turn_reach_is_dark_and_wired_before_the_lips_are_kept_whole():
    s = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'TURN_REACH = float(_front3d_lib_line("HOUSE_MOUTH_TURN_REACH", "0") or 0)' in s
    i = s.index("if TURN_REACH > 0.0 and f.get(\"lips_outer\") is not None:")
    assert s.index('self._step("tri_cover")') > i                                # inside the cover stage ...
    assert s.index("THE TILE'S OWN LIPS ARE KEPT WHOLE") > i                    # ... and before the tile's own lips are put back whole
