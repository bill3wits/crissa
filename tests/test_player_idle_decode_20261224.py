"""Build 31, player-idle (12-24): THE IDLE PLAYER DECODES A FILM FRAME ONLY WHEN IT PAINTS ONE.

Measured on a scratch kit (share TOOLS/PLAYER-IDLE-BENCH-B31-20261224): an idle, watched player spent most of its paint
thread in Reel.__getitem__ (cv2.imdecode of the stored clip frame). The loop ticks 60 times a second for the mouth;
with nothing on air 36 of those 60 ticks keep the last JPEG (HOUSE_CONDUCTOR_DISTINCT_ONLY, 2026-10-10), yet every one
of them still decoded the clip frame first and threw it away.

These tests run the REAL loop: `Playhead.run` is cut out of scripts/house-conductor.py and run on a stand-in playhead
with a stepped clock, a real Reel (JPEG frames, the real cv2) and a counting decoder. No library, no service, no port.
"""
import ast
import textwrap
import threading
import types
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

ROOT = Path(__file__).resolve().parents[1]
CONDUCTOR = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(CONDUCTOR)
LIB_TREE = ast.parse((ROOT / "lib" / "conductor.py").read_text(encoding="utf-8"))
SWITCH = "HOUSE_CONDUCTOR_DECODE_ON_PAINT"


def _top(names: tuple, ns: dict, tree=None) -> dict:
    """Run only the named top-level functions / classes of the player's source (or of `tree`) in `ns`."""
    keep = [n for n in (tree or TREE).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    assert {n.name for n in keep} == set(names), (names, [n.name for n in keep])
    exec(compile(ast.Module(body=keep, type_ignores=[]), "<player defs>", "exec"), ns)
    return ns


def _method(cls: str, name: str) -> str:
    c = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == cls)
    f = next(n for n in c.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return textwrap.dedent("\n".join(CONDUCTOR.splitlines()[f.lineno - 1:f.end_lineno]))


class Clock:
    """time.time / perf_counter / sleep on a stepped clock: a sleep moves it, nothing else does."""

    def __init__(self, stop_after_ticks: int, owner: list):
        self.t, self.sleeps, self.stop_after, self.owner = 1000.0, 0, stop_after_ticks, owner

    def time(self):
        return self.t

    def perf_counter(self):
        return self.t

    def sleep(self, s):
        self.t += max(0.0, float(s))
        self.sleeps += 1
        if self.sleeps >= self.stop_after:
            self.owner[0]._stop = True


class CountingReel:
    """The player's own Reel with a count of the frames it decodes."""

    def __init__(self, reel):
        self.reel, self.decodes, self.nbytes = reel, 0, reel.nbytes

    def __len__(self):
        return len(self.reel)

    def __getitem__(self, i):
        self.decodes += 1
        return self.reel[i]


def _film(n=12, w=96, h=64):
    """n different pictures (a moving bar on a gradient), so every clip frame has its own JPEG."""
    out = []
    for k in range(n):
        f = np.zeros((h, w, 3), np.uint8)
        f[:, :, 0] = np.linspace(20, 200, w, dtype=np.uint8)[None, :]
        f[:, :, 1] = np.linspace(30, 180, h, dtype=np.uint8)[:, None]
        f[:, 4 + 6 * k:10 + 6 * k, 2] = 240
        out.append(f)
    return out


class Mouth:
    frames: list = []
    force = force_class = air_at = vis_t = None
    speaking = False

    def __init__(self, on_air):
        self._on_air = on_air

    def painting(self, now=None):
        return bool(self._on_air())


class StandIn:
    """What `run` reads from a playhead; the composite returns the film frame untouched, as an idle pass does."""

    def __init__(self, reel, air_from_tick=None):
        self._stop, self.key, self.i, self.paints = False, "listen", 0, 0
        self.reel, self.ticks, self.air_from = reel, 0, air_from_tick
        self.mouth = Mouth(self._on_air)
        self.seq = types.SimpleNamespace(private=False, casual_ok=lambda: True,
                                         graph=types.SimpleNamespace(role=lambda k: "loop", casual=lambda k: False))
        self.lib = types.SimpleNamespace(frames=lambda k: self.reel, box=lambda k, i: (10, 20, 30, 12),
                                         _frames={"listen": reel}, rows={})
        self._revoke_casual = False
        self._pending_play = None
        self._cam = self._alert = self._rise = self._base_ki = self._head_box = self._last_drawn_pic = None
        self._painted, self._painted_at, self._clip_accum, self._steps = None, 0.0, 0.0, {}
        self._cv = threading.Condition()
        self.published = None
        self.frame_jpeg = self.frame_pip_jpeg = self.frame_mouth = self.frame_clip = self.frame_head = None
        self.frame_no, self.frame_t = 0, 0.0
        self.published, self.composited = [], []

    def _on_air(self):
        return self.air_from is not None and self.ticks >= self.air_from

    def _poll_ft_release(self):
        self.ticks += 1                     # called once a pass, before the picture is chosen

    def _composite_safe(self, raw, dt):
        assert isinstance(raw, np.ndarray) and raw.shape == (64, 96, 3), "the composite was handed something that is not the film frame"
        self.composited.append((self.key, int(self.i)))
        return raw

    def _advance(self):
        self.i = (int(self.i) + 1) % len(self.reel)

    def __setattr__(self, k, v):
        object.__setattr__(self, k, v)
        if k == "frame_head" and getattr(self, "published", None) is not None:     # the last field the loop sets for a picture
            self.published.append((self.frame_no, self.frame_jpeg, self.frame_clip, self.frame_mouth, v))


def _run(switch_on: bool, ticks: int, air_from_tick=None, rise_n: int = 0, distinct=True):
    """`ticks` passes of the real loop. Returns (stand-in, counting reel, namespace)."""
    owner = [None]
    clock = Clock(ticks, owner)
    ns = {"time": clock, "cv2": cv2, "np": np, "DISTINCT_ONLY": distinct, "DISTINCT_REFRESH_S": 0.5, "_pool_yield": lambda: None,
          "DECODE_ON_PAINT": switch_on, "_NOT_DECODED": object(),
          "RENDER_FPS": 60.0, "IDLE_FPS": 2.0, "CLIP_FPS": 24.0, "PLAY_RATE": 1.0, "JPEG_Q": 86,
          "STALL_PASS": [None], "STALL_PASS_LOG": False, "SEMI_GRID": False, "SEMI_COUNT_ON": False, "_PATCH_PREFILL": {"proc": None},
          "BENCH_PLAYS_CASUAL": False, "TOOL_WORK_DOWN": False, "STALL_PLAY": False, "STALL_SPOKEN": False,
          "alert_sequence": types.SimpleNamespace(alert_on=lambda: False), "MOUTH_BOX_HEADER": True, "CLIP_HEADER": True,
          "CLIP_FADE_FROM_DRAWN": False, "PIP_W2L": "", "COMPOSER_TRANSPORT": False, "DRILL": {}, "INIT_HOLD": {"key": None},
          "SCRUB": {}, "PREBAKE_ALL": False, "PREBAKE_LINES": False, "PAINTED_ON": False, "PACK_IDLE": True,
          "USER_TALK_KEY": "user-talk", "agent_still": lambda now: False, "look_idle": lambda: False,
          "paint_cores": types.SimpleNamespace(pin_thread=lambda name: None)}
    _top(("may_reuse", "Reel"), ns)
    _top(("clip_frames_to_advance",), ns, LIB_TREE)          # the loop's own film clock (lib/conductor.py)
    if any(isinstance(n, ast.FunctionDef) and n.name == "keeps_without_decode" for n in TREE.body):
        _top(("keeps_without_decode",), ns)
    exec(compile(_method("Playhead", "run"), "<Playhead.run>", "exec"), ns)
    reel = CountingReel(ns["Reel"](_film()))
    ph = StandIn(reel, air_from_tick)
    if rise_n:
        frozen = _film()[5]

        def _rise_pic(raw, _ph=ph):                # the real rule's shape: a blend while k < n, then the rise is over
            k = int(_ph.i)
            if k >= rise_n:
                _ph._rise = None
                return raw
            _ph._base_ki = None
            return cv2.addWeighted(frozen, 0.5, raw, 0.5, 0)
        ph._rise, ph._rise_pic = {"n": rise_n}, _rise_pic
    owner[0] = ph
    ns["run"](ph)
    return ph, reel, ns


def test_a_tick_that_keeps_the_last_picture_decodes_no_film_frame():
    """RED before the change: 240 passes at 60 a second decoded 240 film frames for 96 pictures."""
    ph, reel, _ns = _run(True, 240)
    assert ph.paints == len(ph.composited) == len(ph.published)
    assert 90 <= ph.paints <= 100, ph.paints                 # 4 s of film at 24 a second
    assert reel.decodes == ph.paints, "decoded %d film frames for %d pictures" % (reel.decodes, ph.paints)


def test_the_kill_switch_is_the_old_loop_a_decode_every_tick():
    ph, reel, _ns = _run(False, 240)
    assert reel.decodes == 240 and 90 <= ph.paints <= 100


def test_frame_compare_the_published_pictures_are_the_same_with_the_switch_on_and_off():
    """Every published picture (JPEG bytes), its number, its clip stamp and mouth box, and every composite call, in order."""
    for kw in ({}, {"air_from_tick": 60}, {"rise_n": 4}, {"distinct": False}):
        off, _r0, _n0 = _run(False, 300, **kw)
        on, _r1, _n1 = _run(True, 300, **kw)
        assert len(off.published) == len(on.published) and len(on.published) > 50, kw
        assert off.published == on.published, kw             # bytes, order, stamps
        assert off.composited == on.composited, kw
        assert len({p[1] for p in on.published}) >= 12, "the film's pictures must differ for this compare to mean anything"


def test_with_a_voice_on_air_every_tick_decodes_and_paints_as_before():
    ph, reel, _ns = _run(True, 120, air_from_tick=0)
    assert ph.paints == 120 and reel.decodes == 120
    # idle first, then the voice: from that pass on every tick paints
    ph, reel, _ns = _run(True, 120, air_from_tick=60)
    assert reel.decodes == ph.paints and ph.paints > 60 + 20


def test_a_filmed_rise_keeps_the_old_order_so_its_blend_rule_sees_every_tick():
    """While a rise blends, the tick decodes and asks the blend rule as before (the rule clears itself and the frame stamp)."""
    ph, reel, _ns = _run(True, 60, rise_n=4)
    assert ph._rise is None                                  # the rule ended the rise by itself
    assert reel.decodes > ph.paints                          # the first frames took the old road
    assert reel.decodes < 60                                 # and after the rise the kept ticks decode nothing


def test_the_rule_itself_and_its_switch():
    ns = {"DISTINCT_ONLY": True, "DISTINCT_REFRESH_S": 0.5, "DECODE_ON_PAINT": True}
    _top(("may_reuse", "keeps_without_decode"), ns)
    k = ns["keeps_without_decode"]
    assert k(("listen", 7), "listen", 7, air=False, now=10.1, at=10.0, rise=None) is True
    assert k(("listen", 7), "listen", 8, air=False, now=10.1, at=10.0, rise=None) is False     # a new clip frame: decode and paint
    assert k(("listen", 7), "listen", 7, air=True, now=10.1, at=10.0, rise=None) is False      # a voice: every tick
    assert k(("listen", 7), "listen", 7, air=False, now=10.6, at=10.0, rise=None) is False     # the half-second repaint
    assert k(("listen", 7), "listen", 7, air=False, now=10.1, at=10.0, rise={"n": 3}) is False  # a rise in hand
    assert k(None, "listen", 7, air=False, now=10.1, at=10.0, rise=None) is False
    assert k(("listen", 7), "listen", 7, air=False, now=10.1, at=10.0, rise=None, on=False) is False   # the kill
    ns["DISTINCT_ONLY"] = False
    assert k(("listen", 7), "listen", 7, air=False, now=10.1, at=10.0, rise=None) is False     # nothing is kept: nothing to skip
    assert 'DECODE_ON_PAINT = os.environ.get("%s", "1")' % SWITCH in CONDUCTOR


def test_the_loop_never_paints_or_encodes_the_placeholder():
    loop = CONDUCTOR.split("    def run(self) -> None:", 1)[1].split("    def wait_frame(", 1)[0]
    # the older test's lines stay as they were (tests/test_crissa_round4_20261010.py reads them)
    assert "if may_reuse(self._painted, self.key, self.i, air=air, now=now, at=self._painted_at):" in loop
    assert "if reuse:\n                    ok, pip = False, None" in loop
    assert "if PIP_W2L and not reuse:" in loop
    # decided before the decode, and a pass that paints after all takes the real frame first
    assert loop.index("keeps_without_decode(") < loop.index("arr[self.i % len(arr)]")
    assert "if raw is None:" in loop and "the composite never sees a frame that was not decoded" in loop
