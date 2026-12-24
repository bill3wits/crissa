"""b30 2026-12-20 stateful streaming Silero VAD (CRISSA_EAR_SILERO_STATEFUL, default 1):
keeps Silero's LSTM hidden state, residual <512-sample tail, and consecutive-hop counter across
0.3 s ear ticks per named stream ('ear', 'phone'), while batch callers (stream=None) stay stateless."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_ear import ear_loop, vad  # noqa: E402


class _FakeSileroModel:
    """Deterministic stub mimicking Silero OnnxWrapper: remembers call count, chunks seen, and reset_states()."""

    def __init__(self, prob_fn=None) -> None:
        self.prob_fn = prob_fn or (lambda chunk: 0.9 if float(np.max(np.abs(chunk))) > 0.2 else 0.05)
        self.calls: list[np.ndarray] = []
        self.resets = 0
        self.state_sum = 0.0

    def reset_states(self) -> None:
        self.resets += 1
        self.state_sum = 0.0

    def __call__(self, chunk, sr: int):
        arr = chunk.detach().cpu().numpy() if hasattr(chunk, "detach") else np.asarray(chunk, dtype=np.float32)
        self.calls.append(arr.copy())
        p = float(self.prob_fn(arr))
        self.state_sum += p

        class _Scalar:
            def __init__(self, v: float) -> None:
                self._v = v

            def item(self) -> float:
                return self._v

        return _Scalar(p)


@pytest.fixture(autouse=True)
def _clean_streams(monkeypatch):
    monkeypatch.delenv("CRISSA_EAR_SILERO_STATEFUL", raising=False)
    monkeypatch.delenv("RAIL_STT_VAD", raising=False)
    monkeypatch.delenv("RAIL_STT_SILERO_THR", raising=False)
    with vad._STREAMS_LOCK:
        vad._STREAMS.clear()
    yield
    with vad._STREAMS_LOCK:
        vad._STREAMS.clear()


def test_silero_stateful_switch_defaults_on_and_kills_cleanly(monkeypatch):
    assert vad.silero_stateful() is True
    for off in ("0", "false", "no", "off", "OFF"):
        monkeypatch.setenv("CRISSA_EAR_SILERO_STATEFUL", off)
        assert vad.silero_stateful() is False
    monkeypatch.setenv("CRISSA_EAR_SILERO_STATEFUL", "1")
    assert vad.silero_stateful() is True


def test_boundary_straddling_speech_carries_across_0_3s_ticks():
    """Word spanning last 64 ms (2 hops) of tick 1 and first 64 ms (2 hops) of tick 2:
    with min_speech_s=0.10 (need=3 hops = 96 ms), tick 1 stays quiet (click immunity) and tick 2 fires."""
    fake = _FakeSileroModel()
    st = vad._SileroStream(model=fake)
    # 0.3 s = 4800 samples = 9 hops (4608) + 192 tail
    t1 = np.zeros(4800, dtype=np.float32)
    t1[7 * 512 :] = 0.5  # hops 7 & 8 (last 2 full hops + 192 tail samples) are speech
    s1 = st.feed(t1, 16000, min_speech_s=0.10, pad_s=0.05, now=100.0)
    assert s1 == []
    assert st._run == 2
    assert len(st._tail) == 192

    t2 = np.zeros(4800, dtype=np.float32)
    t2[: 2 * 512] = 0.5  # continues into tick 2 -> 3rd hop immediately crosses need=3
    s2 = st.feed(t2, 16000, min_speech_s=0.10, pad_s=0.05, now=100.3)
    assert len(s2) == 1
    assert 0.0 <= s2[0].start < s2[0].end <= 0.3
    assert fake.resets == 0  # LSTM state carried continuously without reset


def test_residual_tail_preserves_every_sample_across_ticks():
    """3 x 4800 = 14400 samples = 28 exact 512-sample hops + 64 remainder, zero samples dropped or zero-padded."""
    fake = _FakeSileroModel(prob_fn=lambda _c: 0.05)
    st = vad._SileroStream(model=fake)
    full = np.arange(14400, dtype=np.float32) / 20000.0
    for i in range(3):
        st.feed(full[i * 4800 : (i + 1) * 4800], 16000, min_speech_s=0.10, pad_s=0.05, now=10.0 + i * 0.3)
    assert len(fake.calls) == 28
    seen = np.concatenate(fake.calls)
    assert np.allclose(seen, full[: 28 * 512])
    assert len(st._tail) == 64
    assert np.allclose(st._tail, full[28 * 512 :])


def test_streams_are_isolated_and_batch_calls_stay_stateless(monkeypatch):
    """Named streams 'ear' and 'phone' hold independent models; stream=None runs stateless _silero_spans."""
    models = {}

    def make_model():
        m = _FakeSileroModel()
        models[len(models)] = m
        return m

    monkeypatch.setattr(vad, "_load_silero_instance", make_model)
    batch_calls = []
    monkeypatch.setattr(vad, "_silero_spans", lambda a, sr, ms, ps: batch_calls.append(len(a)) or [vad.SpeechSpan(0.0, 0.2)])

    # Speech on 'phone' does not advance 'ear'
    loud = np.full(4800, 0.5, dtype=np.float32)
    quiet = np.zeros(4800, dtype=np.float32)
    assert vad.detect_speech_spans(loud, 16000, min_speech_s=0.10, pad_s=0.05, stream="phone")
    assert vad.detect_speech_spans(quiet, 16000, min_speech_s=0.10, pad_s=0.05, stream="ear") == []
    assert len(models) == 2
    assert vad._STREAMS["phone"]._run > 0 and vad._STREAMS["ear"]._run == 0

    # Batch caller (stream=None) uses _silero_spans and never touches stream state
    out = vad.detect_speech_spans(loud, 16000)
    assert len(out) == 1 and batch_calls == [4800]
    assert vad._STREAMS["ear"]._run == 0


def test_gap_and_sample_rate_change_and_reset_stream_clear_state():
    fake = _FakeSileroModel()
    st = vad._SileroStream(model=fake)
    loud = np.full(4800, 0.5, dtype=np.float32)
    st.feed(loud, 16000, min_speech_s=0.10, pad_s=0.05, now=100.0)
    assert fake.resets == 0 and st._run > 0

    # Gap > 5s resets before processing
    st.feed(np.zeros(4800, dtype=np.float32), 16000, min_speech_s=0.10, pad_s=0.05, now=106.5)
    assert fake.resets == 1 and st._run == 0

    # Sample rate switch 16000 -> 8000 resets cleanly
    st.feed(np.zeros(2400, dtype=np.float32), 8000, min_speech_s=0.10, pad_s=0.05, now=106.8)
    assert fake.resets == 2 and st._sr == 8000

    # reset_stream('ear') clears registered stream
    with vad._STREAMS_LOCK:
        vad._STREAMS["ear"] = st
    vad.reset_stream("ear")
    assert fake.resets == 3 and st._tail.size == 0 and st._sr == 0


def test_kill_switch_reverts_stream_to_stateless_silero(monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_SILERO_STATEFUL", "0")
    called = []
    monkeypatch.setattr(vad, "_silero_stream_spans", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not stream")))
    monkeypatch.setattr(vad, "_silero_spans", lambda a, sr, ms, ps: called.append(len(a)) or [vad.SpeechSpan(0.0, 0.1)])
    out = vad.detect_speech_spans(np.zeros(4800, dtype=np.float32), 16000, min_speech_s=0.10, pad_s=0.05, stream="ear")
    assert len(out) == 1 and called == [4800]


def test_stream_error_falls_back_to_stateless_silero(monkeypatch):
    monkeypatch.setattr(vad, "_silero_stream_spans", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(vad, "_silero_spans", lambda a, sr, ms, ps: [vad.SpeechSpan(0.05, 0.25)])
    out = vad.detect_speech_spans(np.zeros(4800, dtype=np.float32), 16000, min_speech_s=0.10, pad_s=0.05, stream="ear")
    assert len(out) == 1 and out[0].start == 0.05


def test_int16_audio_and_negative_only_int16_scaled_cleanly():
    seen_max = []

    def check(chunk):
        seen_max.append(float(np.max(np.abs(chunk))))
        return 0.05

    st = vad._SileroStream(model=_FakeSileroModel(prob_fn=check))
    neg_pcm = np.full(4800, -16384, dtype=np.int16)
    st.feed(neg_pcm, 16000, min_speech_s=0.10, pad_s=0.05, now=1.0)
    assert seen_max and max(seen_max) <= 0.51


def test_ear_loop_status_and_wiring(monkeypatch):
    el = ear_loop.EarLoop()
    st = el.status()
    assert st["silero_stateful"] is True
    monkeypatch.setenv("CRISSA_EAR_SILERO_STATEFUL", "0")
    assert el.status()["silero_stateful"] is False
    el.close("test")

    src = inspect.getsource(ear_loop.EarLoop._run)
    assert 'stream="ear"' in src
    assert 'stream="phone"' in src
    assert '_reset_vad_stream("ear")' in src
    assert "if prev_mic is not None and cur_mic != prev_mic:" in src
