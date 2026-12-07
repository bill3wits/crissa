"""The ear's ONE long-lived recorder (12-05, build 26, house-rails-28; the foreman's ruling, dark until his ear).

Found 12-05 (share RESULT-20261205-tiles-in-ghost-read.md, item h): the room ear started a fresh `parec` for EVERY
0.3 s frame (ear_loop._capture_frame -> audio.record_seconds), plus two `pactl` calls to re-resolve the source:
about 80 PulseAudio events a second, which kept GNOME's media-keys daemon at 44 % of a core.
CRISSA_EAR_ONE_RECORDER=1 keeps ONE parec open and takes each frame from it. These tests hold:
  - over 10 s of frames the recorder is started ONCE (today: once a frame, 33);
  - a frame is equal to today's on the same signal (rate, channels, format, length, content) and never older;
  - a recorder that stops (or goes silent) is an error for that frame and is replaced on the next;
  - a changed source (the echo canceller reloaded or gone) restarts the recorder on the new one;
  - the ear's listen lock is held while a frame is read and released after, also on an error; stop ends the parec;
  - switch off = today, byte for byte in the calls made.
Nothing here records sound: parec and pactl are fakes on PATH (tests/ear/fakes).
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from crissa_ear import audio, capture

FAKES = Path(__file__).resolve().parent / "fakes"
SR = 16000
FRAME = 0.3


@pytest.fixture
def fake(monkeypatch, tmp_path):
    log = tmp_path / "parec.log"
    monkeypatch.setenv("PATH", str(FAKES) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setenv("FAKE_PAREC_LOG", str(log))
    for k in ("FAKE_PAREC_MODE", "FAKE_PAREC_DIE_AFTER_S", "FAKE_PAREC_HANG", "CRISSA_EAR_ONE_RECORDER",
              "CRISSA_EAR_DEAD_MIC_RAISES", "CRISSA_EAR_ONE_RECORDER_STALL_S", "CRISSA_EAR_ONE_RECORDER_RESOLVE_S"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(capture, "_pulse", None)
    try:
        from crissa_ear import voice_cache

        monkeypatch.setattr(voice_cache, "offer", lambda *a, **k: None)
    except Exception:
        pass
    yield SimpleNamespace(log=log, starts=lambda: _starts(log), devices=lambda: _devices(log))
    close = getattr(audio, "close_frame_recorders", None)
    if close:
        close()


def _lines(log: Path) -> list[str]:
    return log.read_text().splitlines() if log.exists() else []


def _starts(log: Path) -> int:
    return len(_lines(log))


def _devices(log: Path) -> list[str]:
    return [ln.split(" ", 1)[1] for ln in _lines(log)]


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:   # a zombie is not alive
        return Path("/proc/%d/stat" % pid).read_text().split()[2] != "Z"
    except OSError:
        return False


def _loop_and_cfg():
    from crissa_ear.ear_loop import EarLoop

    return EarLoop(), SimpleNamespace(mic="fake_src", sample_rate=SR)


def _frames_for(seconds: float, monkeypatch, on: bool) -> list:
    if on:
        monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    else:
        monkeypatch.delenv("CRISSA_EAR_ONE_RECORDER", raising=False)
    loop, cfg = _loop_and_cfg()
    lock = threading.Lock()
    out = []
    t_end = time.time() + seconds
    while time.time() < t_end:
        wav, err = loop._capture_frame(seconds=FRAME, cfg=cfg, listen_lock=lock)
        assert err is None, err
        out.append(wav)
    return out


def test_ten_seconds_of_frames_start_the_recorder_once(fake, monkeypatch):
    frames = _frames_for(10.0, monkeypatch, on=True)
    assert len(frames) >= 30                       # about 33 frames of 0.3 s
    assert fake.starts() == 1, "the recorder was started %d times for %d frames" % (fake.starts(), len(frames))


def test_switch_off_is_today_one_parec_a_frame(fake, monkeypatch):
    frames = _frames_for(1.5, monkeypatch, on=False)
    assert fake.starts() == len(frames)            # today: a fresh parec for every frame
    assert getattr(audio, "_RECORDERS", {}) == {}  # and no long-lived recorder exists


def test_frames_equal_todays_on_the_same_signal(fake, monkeypatch):
    today = audio.record_seconds(FRAME, mic="fake_src", sample_rate=SR)
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    one = [audio.record_frame(FRAME, mic="fake_src", sample_rate=SR) for _ in range(4)]
    for f in one:
        assert f.dtype == today.dtype == np.float32
        assert f.shape == today.shape == (int(FRAME * SR),)
        assert np.array_equal(f, today)            # the DC signal, sample for sample
    assert fake.devices() == ["fake_src", "fake_src"]   # one for today's frame, one for all four


def test_a_frame_is_never_older_than_todays(fake, monkeypatch):
    """Each sample of the clock signal is the time it was written (ms mod 30000). Today a frame starts after the call
    (a fresh parec); a frame from the long-lived recorder starts at the call too: what waited in the pipe is dropped."""
    monkeypatch.setenv("FAKE_PAREC_MODE", "clock")
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)          # warm: the recorder is up
    time.sleep(0.5)                                                    # the loop busy elsewhere: 0.5 s waits in the pipe
    for _ in range(3):
        t_call = int(time.time() * 1000) % 30000
        f = audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
        first = int(round(float(f[0]) * 32768.0))
        age_ms = (t_call - first) % 30000
        if age_ms > 15000:
            age_ms -= 30000                        # written after the call: negative age
        assert age_ms <= 25, "the frame starts %d ms before the call (one 20 ms chunk allowed)" % age_ms
        time.sleep(0.2)


def test_half_samples_never_shift_the_frame(fake, monkeypatch):
    """The fake writes odd-sized pieces; dropping what waited must keep whole samples (DC stays DC)."""
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    want = np.float32(1234 / 32768.0)
    for i in range(6):
        f = audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
        assert np.all(f == want), "frame %d is not the DC signal: a half sample shifted it" % i
        time.sleep(0.013 * (i + 1))


def test_a_recorder_that_stops_is_an_error_then_replaced(fake, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    monkeypatch.setenv("FAKE_PAREC_DIE_AFTER_S", "0.5")
    audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)          # 0.3 s: still alive
    with pytest.raises(audio.DeadRecorder):
        audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)      # ends at 0.5 s inside this frame
    assert fake.starts() == 1
    f = audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)      # replaced, never left dead
    assert fake.starts() == 2
    assert f.shape == (int(FRAME * SR),)


def test_a_silent_recorder_is_an_error_then_replaced(fake, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER_STALL_S", "0.5")
    monkeypatch.setenv("FAKE_PAREC_HANG", "1")
    t0 = time.time()
    with pytest.raises(audio.DeadRecorder):
        audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
    assert time.time() - t0 < FRAME + 0.5 + 1.0
    pid = int(_lines(fake.log)[0].split()[0])
    time.sleep(0.3)
    assert not _pid_alive(pid), "the silent parec was left running"
    monkeypatch.delenv("FAKE_PAREC_HANG")
    audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
    assert fake.starts() == 2


def test_the_dead_rule_kill_pads_with_zeros_as_today(fake, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    monkeypatch.setenv("CRISSA_EAR_DEAD_MIC_RAISES", "0")
    monkeypatch.setenv("FAKE_PAREC_DIE_AFTER_S", "0.1")
    f = audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
    assert f.shape == (int(FRAME * SR),)
    assert float(f[-1]) == 0.0


def test_a_changed_source_restarts_the_recorder_on_it(fake, monkeypatch):
    """The echo canceller reloaded or gone: the source the ear records from changes; the recorder follows it."""
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER_RESOLVE_S", "0")
    src = {"name": "crissa_aec_source"}
    monkeypatch.setattr(audio, "_capture_from", lambda dev: src["name"])
    audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
    audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
    src["name"] = "fake_src"
    audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
    assert fake.devices() == ["crissa_aec_source", "fake_src"]
    pid0 = int(_lines(fake.log)[0].split()[0])
    time.sleep(0.3)
    assert not _pid_alive(pid0), "the recorder on the old source was left running"


def test_the_source_is_not_asked_every_frame(fake, monkeypatch):
    """Today two pactl calls a frame re-resolve the source; the one recorder asks at most every RESOLVE_S (2 s)."""
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    calls = []
    real = audio.resolve_mic
    monkeypatch.setattr(audio, "resolve_mic", lambda m="auto": (calls.append(m), real(m))[1])
    t_end = time.time() + 3.0
    n = 0
    while time.time() < t_end:
        audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
        n += 1
    assert n >= 9 and len(calls) <= 3, "resolved %d times for %d frames" % (len(calls), n)


def test_the_listen_lock_is_held_while_reading_and_released_after(fake, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    loop, cfg = _loop_and_cfg()
    lock = threading.Lock()
    seen = {}

    def peek():
        time.sleep(0.15)
        seen["mid"] = lock.locked()

    th = threading.Thread(target=peek)
    th.start()
    wav, err = loop._capture_frame(seconds=FRAME, cfg=cfg, listen_lock=lock)
    th.join()
    assert err is None and wav is not None
    assert seen["mid"] is True
    assert not lock.locked()
    # another holder (the one-shot /v1/listen) keeps the frame out, as today
    lock.acquire()
    try:
        assert loop._capture_frame(seconds=FRAME, cfg=cfg, listen_lock=lock) == (None, "mic_busy")
    finally:
        lock.release()
    # and an error releases it too
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER_STALL_S", "0.3")
    monkeypatch.setenv("FAKE_PAREC_HANG", "1")
    audio.close_frame_recorders()
    wav, err = loop._capture_frame(seconds=FRAME, cfg=cfg, listen_lock=lock)
    assert wav is None and err
    assert not lock.locked()


def test_stop_ends_the_recorder(fake, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_ONE_RECORDER", "1")
    audio.record_frame(FRAME, mic="fake_src", sample_rate=SR)
    pid = int(_lines(fake.log)[0].split()[0])
    assert _pid_alive(pid)
    audio.close_frame_recorders()
    time.sleep(0.3)
    assert not _pid_alive(pid)
    assert audio._RECORDERS == {}


def test_the_ear_loop_closes_the_recorder_when_it_ends():
    """_run's own finally closes it (a stop, an idle close, a max-open close)."""
    src = (Path(__file__).resolve().parents[2] / "modules" / "ear" / "crissa_ear" / "ear_loop.py").read_text()
    body = src.split("    def _run(\n", 1)[1].split("    def _run_fixed(", 1)[0]
    tail = body.rsplit("        finally:", 1)[1]
    assert "close_frame_recorders" in tail
