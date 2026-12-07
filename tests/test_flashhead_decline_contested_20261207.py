"""12-07 job 14 (his 'Why did you stop?' 02:48:10): after a DECLINE the next piece's arrival counts as contested for decline_contested_s, so
the existing sized hold keeps its SOUND for its pictures (what he sees meanwhile: the rest loop, mouth closed, silent: a pause; never a voice
over a still mouth). Stamps: p4's last chunk 5.8 s old (not fresh, 3 s), a decline 0.2 s old. Off (0) / no decline = today's answers."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_service_decl", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _hub(**cfg):
    clk = Clock(1000.0)
    h = S.Hub(25.0, 28, 512, None, dict(S.DEFAULTS, sized_hold_quiet=True, **cfg), clock=clk)
    h.draw_s, h.draw_dec, h.draw_at = [1.4], "full", 1000.0 - 5.8     # the last chunk was slow but 5.8 s ago
    return h, clk


def test_a_piece_asked_just_after_a_decline_is_contested():
    h, clk = _hub()
    assert h._card_contested()[0] is False                           # today: stale, not held
    h.decline_at = clk.t - 0.2
    assert h._card_contested()[0] is True


def test_the_decline_expires():
    h, clk = _hub()
    h.decline_at = clk.t - (h.decline_contested_s + 1)
    assert h._card_contested()[0] is False


def test_no_decline_answers_as_before_and_off_is_today():
    h, clk = _hub()
    assert h.decline_at < 0
    for last, dec, fresh in ((1.16, "full", 0.5), (1.85, "full", 0.5), (1.85, "full", 5.8), (1.47, "light", 2.0)):
        h.draw_s, h.draw_dec, h.draw_at = [last], dec, clk.t - fresh
        base = h._card_contested()
        off, oc = _hub(decline_contested_s=0.0)
        off.decline_at = oc.t - 0.2                                   # even with a decline stamped, off = today
        off.draw_s, off.draw_dec, off.draw_at = [last], dec, oc.t - fresh
        assert off._card_contested() == base
