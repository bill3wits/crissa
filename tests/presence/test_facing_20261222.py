"""b30 12-22: the facing fact (face_engine.facing_from_faces; service._facing_note / facing()). Fixtures only."""
from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "modules" / "presence", ROOT / "modules"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_presence import face_engine as fe  # noqa: E402


def face(nose_x, eye_a=100.0, eye_b=200.0):
    """kps as _five_points makes them: eye, eye, nose, mouth, mouth."""
    return types.SimpleNamespace(kps=[(eye_a, 100.0), (eye_b, 100.0), (nose_x, 150.0), (110.0, 190.0), (190.0, 190.0)])


def test_frontal_true():
    assert fe.facing_from_faces([face(150.0)]) is True
    assert fe.facing_from_faces([face(140.0)]) is True            # inside the middle third
    assert fe.facing_from_faces([face(150.0, eye_a=200.0, eye_b=100.0)]) is True   # either eye order


def test_turned_false():
    assert fe.facing_from_faces([face(185.0)]) is False
    assert fe.facing_from_faces([face(110.0)]) is False


def test_two_faces_false_none_is_no_fact():
    assert fe.facing_from_faces([face(150.0), face(150.0)]) is False
    assert fe.facing_from_faces([]) is None
    assert fe.facing_from_faces(None) is None


def test_missing_points_is_no_fact():
    assert fe.facing_from_faces([types.SimpleNamespace(kps=[(1.0, 1.0)])]) is None
    assert fe.facing_from_faces([types.SimpleNamespace(kps=[(5.0, 1.0), (5.0, 1.0), (5.0, 2.0)])]) is None   # eyes on one spot
    assert fe.facing_from_faces([types.SimpleNamespace()]) is None


def test_service_note_keeps_the_last_fact_when_no_face():
    from crissa_presence import service
    svc = types.SimpleNamespace()
    note = service.PresenceService._facing_note if hasattr(service, "PresenceService") else None
    if note is None:                                   # find the class that owns it
        cls = next(c for c in vars(service).values() if isinstance(c, type) and hasattr(c, "_facing_note"))
        note = cls._facing_note
        get = cls.facing
    else:
        get = service.PresenceService.facing
    note(svc, [face(150.0)])
    f = get(svc)
    assert f["ok"] is True and f["ts"] > 0
    note(svc, [])                                      # no face: the fact is not refreshed, it goes stale by its own time
    assert get(svc)["ts"] == f["ts"]
    note(svc, [face(190.0)])
    assert get(svc)["ok"] is False
