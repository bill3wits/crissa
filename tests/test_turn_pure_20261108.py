"""The turn landing is a pure function of the film frame (the User's standing painter rule; 1c 2026-11-08, engine at 48 step 2).
Two different paint histories must give byte-identical turn anchors, and a turn landing must not mark the paint unsafe for a kept patch."""
from _patch_not_dials import not_dials_text  # the tuple read as Python (f9 11-24)
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import head_frame as HF  # noqa: E402

SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _anchor_after(history, frame_nose, k):
    prev = None
    for n in history:
        prev = HF.ema_nose(prev, n, k)
    return HF.ema_nose(prev, frame_nose, k)


def test_k_zero_gives_the_frames_own_anchor_whatever_was_painted_before():
    frame = [412.5, 233.25]
    a = _anchor_after([[400, 200], [401, 201]], frame, 0.0)
    b = _anchor_after([[10, 900], [3, 4], [50, 60], [7, 7]], frame, 0.0)
    assert a.tobytes() == b.tobytes() == np.asarray(frame, np.float64).tobytes()


def test_the_old_ema_does_depend_on_history_which_is_why_it_could_not_be_baked():
    frame = [412.5, 233.25]
    assert _anchor_after([[400, 200]], frame, 0.35).tobytes() != _anchor_after([[10, 900]], frame, 0.35).tobytes()


def test_the_turn_reads_k_zero_unless_the_kill_is_set(monkeypatch):
    assert "def turn_ema_k() -> float:\n    return 0.0 if TURN_PURE else float(MOUTH_NOSE_EMA)" in SRC
    assert 'HOUSE_MOUTH_TURN_PURE", "1"' in SRC
    assert "ema_nose(_ea[1], anchor, turn_ema_k())" in SRC
    assert "ema_nose(_ea[1], anchor, MOUTH_NOSE_EMA)" not in SRC


def test_a_turn_landing_is_unsafe_only_with_a_live_trailing_ema():
    m = re.search(r"def _tri_landing\(self.*?\n        key = ", SRC, re.S)
    body = m.group(0)
    assert re.search(r"if turn_ema_k\(\) > 0\.0:\n\s+self\._patch_unsafe = True", body)
    assert not re.search(r"\n        self\._patch_unsafe = True", body)


def test_the_key_is_none_only_with_a_live_ema_and_the_switch_is_in_the_signature():
    assert "if turn_ema_k() > 0.0 or getattr(self, \"i\", None) is None:" in SRC
    assert 'k.startswith(("MOUTH_", "TURN_"' in SRC     # TURN_PURE is a key part: flipping the kill is a new key, never a stale hit


def test_the_fold_skin_is_cached_through_tri_cached_with_a_kill():
    assert 'FOLD_SKIN_CACHE = os.environ.get("HOUSE_FOLD_SKIN_CACHE", "1")' in SRC
    assert '_sk2 = self._tri_key("skinfold", rel, None) if FOLD_SKIN_CACHE else None' in SRC


def test_build_and_collector_switches_are_not_patch_dials():
    """Every uppercase plain global is a patch-key dial unless listed: GC_TUNE=1 on the glass read 0 of 375 patches the build made
    (2026-11-08). The switches that change when a picture is made, never which, must stay out of the key."""
    nd = not_dials_text(SRC)
    for name in ("PREBAKE_ALL", "PREBAKE_INHERIT", "GC_TUNE", "GC_THRESHOLD0"):
        assert '"%s"' % name in nd, name
