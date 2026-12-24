"""The sit-down look (b30, 12-22): motion in the resting or settled state = one early look; a second within 1 s = none;
switch 0 = none. Made-up frames only."""
import numpy as np

from crissa_presence import idle_gate as G

ROOM = np.full((360, 640, 3), 90, dtype=np.uint8)
MOVED = np.full((360, 640, 3), 200, dtype=np.uint8)


class _Frame:
    def __init__(self, ts, bgr):
        self.ts, self.bgr = ts, bgr


def _resting(t):
    gate = G.IdleGate(enabled=True, clock=lambda: t["now"], settle=True)
    for _ in range(int((G.IDLE_AFTER_S + 2) / 0.5)):
        scan = gate.pick([_Frame(t["now"], ROOM)], t["now"])
        for _f in scan:
            gate.saw(0, t["now"])
        t["now"] += 0.5
    assert gate.resting(t["now"])
    return gate


def test_motion_in_the_resting_state_is_one_early_look(monkeypatch):
    monkeypatch.setenv("CRISSA_SITDOWN_LOOK", "1")
    t = {"now": 1000.0}
    gate = _resting(t)
    assert gate.sitdown_peek(ROOM, t["now"]) == ""                 # the first peek only sets its reference
    t["now"] += 0.5
    assert gate.sitdown_peek(MOVED, t["now"]) == "resting"
    assert gate.early_look and gate.early_looks == 1
    # the next tick scans the newest frame only, once, then the flag is spent
    frames = [_Frame(t["now"] - i * 0.04, MOVED) for i in range(12)]
    assert len(gate.pick(frames, t["now"])) == 1 and not gate.early_look


def test_a_second_motion_within_a_second_is_none(monkeypatch):
    monkeypatch.setenv("CRISSA_SITDOWN_LOOK", "1")
    t = {"now": 1000.0}
    gate = _resting(t)
    gate.sitdown_peek(ROOM, t["now"])
    t["now"] += 0.3
    assert gate.sitdown_peek(MOVED, t["now"]) == "resting"
    gate.early_look = False
    t["now"] += 0.3
    gate.last_motion = gate.last_face = t["now"] - G.IDLE_AFTER_S - 1   # (the tick has not run: still resting)
    assert gate.sitdown_peek(ROOM, t["now"]) == ""                 # a change again, 0.3 s on: inside 1.0 s
    assert gate.early_looks == 1
    t["now"] += 1.0
    gate.last_motion = gate.last_face = t["now"] - G.IDLE_AFTER_S - 1
    assert gate.sitdown_peek(MOVED, t["now"]) == "resting"         # a second later: allowed again
    assert gate.early_looks == 2


def test_switch_zero_is_none(monkeypatch):
    monkeypatch.delenv("CRISSA_SITDOWN_LOOK", raising=False)
    assert G.sitdown_on() is False                                 # ships off
    monkeypatch.setenv("CRISSA_SITDOWN_LOOK", "0")
    t = {"now": 1000.0}
    gate = _resting(t)
    gate.sitdown_peek(ROOM, t["now"])
    t["now"] += 0.5
    assert gate.sitdown_peek(MOVED, t["now"]) == "" and gate.early_looks == 0


def test_no_early_look_when_the_room_is_neither_resting_nor_settled(monkeypatch):
    monkeypatch.setenv("CRISSA_SITDOWN_LOOK", "1")
    t = {"now": 1000.0}
    gate = G.IdleGate(enabled=True, clock=lambda: t["now"], settle=True)     # a fresh start scans at full rate
    gate.sitdown_peek(ROOM, t["now"])
    t["now"] += 0.5
    assert gate.sitdown_peek(MOVED, t["now"]) == ""


def test_the_wait_is_plain_when_the_switch_is_off(monkeypatch):
    from crissa_presence import service as S
    import types
    monkeypatch.delenv("CRISSA_SITDOWN_LOOK", raising=False)
    waits = []
    stop = types.SimpleNamespace(wait=lambda s=None: waits.append(s) or False)
    me = types.SimpleNamespace(_stop=stop)
    S.PresenceService._door_wait(me, 2.0)
    assert waits == [2.0]


def test_the_wait_ends_early_on_a_peek_that_sees_motion(monkeypatch):
    from crissa_presence import service as S
    import types
    monkeypatch.setenv("CRISSA_SITDOWN_LOOK", "1")
    t = {"now": 1000.0}
    gate = _resting(t)
    frames = iter([ROOM, MOVED])
    cam = types.SimpleNamespace(grab=lambda: _Frame(0, next(frames)))
    stop = types.SimpleNamespace(wait=lambda s=None: False)
    me = types.SimpleNamespace(_stop=stop, camera=cam, _idle_gate=lambda: gate)
    # the gate's clock is the test's; the peek uses it by default
    S.PresenceService._door_wait(me, 5.0)
    assert gate.early_looks == 1 and gate.early_look
