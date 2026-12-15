"""b29 (12-15, the pose's first seconds, line r83108-0-p7: 727 chars, 43.5 s, on air with NO bank). In the hug-knees pose a LONG first piece waits for two shown
chunks (a floor bank) before it goes on air; the pose's own loop is the pause. Short piece, desk road, a later piece, and the kill switches keep one chunk. Model-free."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_sp = importlib.util.spec_from_file_location("house_speak_long_floor", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(hs)

LONG = "x" * 727                      # his r83108-0-p7
SHORT = "x" * 90
POSE = {"key": "v2-knees-loop-multitask", "frame": 0, "at": 100.0, "fps": 24.0, "frames": 259}
DESK = dict(POSE, key="v2-listen-screen")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("CRISSA_KNEES_LONG_FLOOR", "CRISSA_KNEES_POSE_STALL", "CRISSA_KNEES_LONG_PIECE_S", "CRISSA_KNEES_LONG_CHUNKS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(hs, "_LINE", {})
    monkeypatch.setattr(hs, "_PIECE_TEXT", {"text": LONG})
    monkeypatch.setattr(hs, "_HOLD", {"on": False})
    monkeypatch.setattr(hs, "brain_busy", lambda env=None, get=None: 0)


def test_a_long_piece_in_the_pose_waits_for_two_chunks_and_a_short_one_for_one():
    assert hs.pose_long_chunks(LONG, POSE["key"]) == 2
    assert hs.pose_long_chunks(SHORT, POSE["key"]) == 1
    assert hs.pose_long_chunks(LONG, DESK["key"]) == 1               # the desk road is untouched
    assert hs.pose_long_chunks("x" * 132, POSE["key"]) == 1          # 8.0 s of speech is not over 8 s
    assert hs.pose_long_chunks("x" * 140, POSE["key"]) == 2


def test_the_kill_switches(monkeypatch):
    monkeypatch.setenv("CRISSA_KNEES_LONG_FLOOR", "0")
    assert hs.pose_long_chunks(LONG, POSE["key"]) == 1
    monkeypatch.delenv("CRISSA_KNEES_LONG_FLOOR")
    monkeypatch.setenv("CRISSA_KNEES_POSE_STALL", "0")
    assert hs.pose_long_chunks(LONG, POSE["key"]) == 1


def test_the_service_is_told_two_chunks(monkeypatch):
    monkeypatch.setattr(hs, "_WALL", {"d": {"flashhead": {"on": True, "loop": dict(POSE)}}})
    assert hs.loop_start_fields(now=100.0)["ready_chunks"] == 2
    monkeypatch.setattr(hs, "_WALL", {"d": {"flashhead": {"on": True, "loop": dict(DESK)}}})
    assert hs.loop_start_fields(now=100.0)["ready_chunks"] == 1


class _Prep:
    refused, declined, full_chunks = "", "", None

    def __init__(self, per_s=1.0):
        self.t = 0.0
        self.per_s = per_s

    def retry(self):
        return True

    def shown_s(self):
        return 1.12 * min(2, int(self.t / self.per_s))          # a chunk lands every per_s seconds


def _wait(monkeypatch, loop, text=LONG):
    monkeypatch.setattr(hs, "_WALL", {"d": {"flashhead": {"on": True, "loop": dict(loop)}}})
    hs.loop_start_fields(now=100.0)
    monkeypatch.setattr(hs, "_PIECE_TEXT", {"text": text})
    p, t = _Prep(), [0.0]

    def sleep(s):
        t[0] += s
        p.t = t[0]
    return hs._wait_drawn(p, cap_s=10.0, clock=lambda: t[0], sleep=sleep)


def test_the_wait_costs_one_more_chunks_drawing(monkeypatch):
    one = _wait(monkeypatch, DESK)
    two = _wait(monkeypatch, POSE)
    assert 0.9 <= one <= 1.1 and 1.9 <= two <= 2.1                    # about +1 s: where it is set = need in _wait_drawn
    assert hs._LINE["pose_floor_chunks"] == 2
    assert _wait(monkeypatch, POSE, SHORT) == pytest.approx(one, abs=0.05)


def test_a_later_long_piece_in_the_pose_waits_for_the_floor_too(monkeypatch):
    """12-15 07:45 p5 (730 chars, a later piece, ONE chunk banked): 3 to 9 s in the bank was under what the player's fetch needs. The floor is for EVERY long
    piece in the pose; CRISSA_KNEES_LONG_FLOOR_LATER=0 gives the later piece its old road."""
    monkeypatch.setattr(hs, "inreply_why", lambda *a, **k: (True, "an earlier piece is on the air"))
    monkeypatch.setattr(hs, "pauses_mode", lambda *a, **k: "silent")
    two = _wait(monkeypatch, POSE)
    assert 1.9 <= two <= 2.1 and hs._LINE["pose_floor_chunks"] == 2
    hs._LINE.clear()
    monkeypatch.setenv("CRISSA_KNEES_LONG_FLOOR_LATER", "0")
    assert _wait(monkeypatch, POSE) == pytest.approx(_wait(monkeypatch, DESK), abs=0.05)


# ---- the replay: the service's own chunk rows (flashhead.log), the bank over time, card-free ----------------------------------------------
# t0 = the piece's first sound ('scheduled' first_sound_heard_at); chunk ci (ci >= 1) holds shown pictures for video [(ci-1) x 1.12, ci x 1.12): it must be in hand
# by t0 + (ci-1) x 1.12. in hand = ready_at - needed_at is the SLACK; a floor of n chunks adds (n-1) x 1.12 s of pictures drawn BEFORE the sound starts.
P5 = (1797338715.037, [714.88, 715.885, 716.883, 717.885, 718.885, 719.901, 720.903, 721.902])          # 07:45:15 p5 (later piece, light decoder, brain on the card)
P7 = (1797328138.784, [138.626, 139.67, 140.697, 141.706, 142.708, 143.712, 144.723, 145.74, 146.775])  # 04:48:58 p7
CHUNK = 1.12


def _in_hand(t0, ready, floor_chunks):
    """seconds of pictures in hand ahead of the playhead at each chunk's landing, under a floor of floor_chunks banked before the sound."""
    out = []
    for i, r in enumerate(ready, start=1):
        r = r + 1797338000 if r < 1e6 else r
        needed = t0 + (i - 1) * CHUNK
        out.append(round((needed - r) + (floor_chunks - 1) * CHUNK, 3))
    return out


@pytest.mark.parametrize("piece", [P5, P7])
def test_replay_one_chunk_start_dips_under_a_chunk_in_hand_and_the_floor_of_two_never_does(piece):
    t0, ready = piece
    ready = [r if r > 1e6 else (1797338000 + r if piece is P5 else 1797328000 + r) for r in ready]
    one = _in_hand(t0, ready, 1)
    two = _in_hand(t0, ready, 2)
    assert min(one) < CHUNK                 # today: under one chunk in hand at the start (0.16 s at the first landing)
    assert min(two) >= CHUNK                # the floor: never under one chunk in hand
