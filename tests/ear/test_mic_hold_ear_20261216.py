"""Build 30, 12-16 ~14:20 (his words: "the broadcaster must key in on the quickest signal for mic in use"): the ear's half of
the mic-in-use hold (crissa_ear/mic_hold.py). The first speech frame of an episode over her line goes to the bridge at once,
with the ear's own evidence about her echo (the residue meter); a held episode is the one that cut her (Probe.hold): a blip
tells the bridge no turn comes, speech that carries on reaches the ring whole with barge_id. Stub frames only: no model, sound
or network (a probe with a stand-in bridge never tells a real one). Kill EAR_BRIDGE_MIC_HOLD=0."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from crissa_ear import barge as EB, ear_loop, mic_hold as MH

FRAME_S = 0.3


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_WORDS_ONLY", "1")
    monkeypatch.setenv("CRISSA_BARGE_TRIM", "0")
    monkeypatch.setenv("CRISSA_EAR_MIC_HOLD_LEARNED", "0")      # the merged residue rule; learned-first: its own file
    monkeypatch.setenv("CRISSA_MIC_HOLD_LOOK_GATE", "0")        # b30 12-17: the hold's report looks: their own file
    MH.METER.clear()
    yield
    MH.METER.clear()


def _wait(pred, s=3.0):
    end = time.time() + s
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return bool(pred())


# ---- the residue meter: her echo, after the canceller ------------------------------------------------------------------
def _episode(m, eid, dbs, hers, t0=1000.0):
    for i, d in enumerate(dbs):
        m.frame(d, True, True, eid, now=t0 + i * FRAME_S)
    return m.episode_end(eid, hers)


def test_an_onset_under_her_residue_is_her_echo():
    m = MH.ResidueMeter()
    assert _episode(m, "e1", [-40, -41, -39], True) == 3
    assert _episode(m, "e2", [-40, -42, -40], True) == 3
    v = m.verdict(-37.0, now=1002.0)
    assert v["basis"] == "residue" and v["floor_db"] == -40.0 and v["echo"] is True
    assert m.verdict(-30.0, now=1002.0)["echo"] is False                       # MARGIN_DB (6) over her median


def test_only_episodes_the_looks_found_hers_teach_it():
    m = MH.ResidueMeter()
    assert _episode(m, "his", [-20.0] * 6, False) == 0                         # someone's words, a cut or a hold
    for i in range(6):
        m.frame(-20.0, True, False, "off-air", now=1000 + i)                   # off the air
        m.frame(-60.0, False, True, "quiet", now=1000 + i)                     # no speech
        m.frame(-25.0, True, True, None, now=1000 + i)                         # no episode
    m.episode_end("off-air", True)
    m.episode_end("quiet", True)
    assert m.verdict(-35.0, now=1011)["basis"] == "no_history"


def test_no_history():
    m = MH.ResidueMeter()
    assert m.verdict(-40.0)["echo"] is True and m.verdict(-40.0)["basis"] == "no_history"
    assert m.verdict(-30.0)["echo"] is False
    assert m.verdict(None)["echo"] is True


def test_old_residue_is_forgotten():
    m = MH.ResidueMeter()
    _episode(m, "e1", [-40] * 6, True, t0=1000.0)
    assert m.verdict(-37.0, now=1000.0 + MH.KEEP_S + 10)["basis"] == "no_history"


# ---- Probe.hold --------------------------------------------------------------------------------------------------------
def _probe(answer=None):
    told, mic = [], []

    def tell(body):
        told.append(body)
        return {"ok": True}

    def mic_tell(body, timeout=None):
        mic.append((time.time(), body))
        return dict(answer) if answer is not None else None

    p = EB.Probe(look=lambda pcm, sr: {"text": "", "ms": 1.0}, judge=lambda t, a, b: {"strength": 0, "why": "stub"},
                 tell=tell, mic=mic_tell)
    return p, told, mic


def test_hold_makes_the_episode_the_one_that_cut_her():
    p, told, _ = _probe()
    eid = p.begin()
    assert p.wants(eid) and p.hold(eid) is True
    assert p.fired(eid) and not p.wants(eid) and p.hold(eid) is False
    p.end(eid, "idle")
    assert _wait(lambda: told)
    assert told[0]["phase"] == "end" and told[0]["turn"] is False and told[0]["cut_why"] == "mic_hold"


def test_a_hold_after_the_episode_went_idle_tells_its_end_at_once():
    p, told, _ = _probe()
    eid = p.begin()
    p.end(eid, "idle")
    assert p.hold(eid) is True
    assert _wait(lambda: told) and told[0]["turn"] is False and len(told) == 1


def test_hers_only_reads_the_looks():
    p, told, _ = _probe()
    eid = p.begin()
    assert p.hers_only(eid) is False                                           # no look yet
    p._cover[eid] = {"looks": 2, "someone": False}
    assert p.hers_only(eid) is True
    p._cover[eid]["someone"] = True
    assert p.hers_only(eid) is False
    e2 = p.begin()
    p._cover[e2] = {"looks": 2, "someone": False}
    p.hold(e2)
    assert p.hers_only(e2) is False                                            # a held episode is never her residue


def test_a_probe_with_a_stand_in_bridge_never_tells_a_real_one():
    p = EB.Probe(look=lambda pcm, sr: {}, judge=lambda *a: {}, tell=lambda b: {})
    assert p.mic_on({"phase": "mic_on"}) is None


# ---- the loop: fake VAD streams -----------------------------------------------------------------------------------------
def _run(monkeypatch, speech, answer, db_on=-20.0):
    """EarLoop._run on stub frames (one bool per 0.3 s frame, her line on the air throughout). Returns (probe, told, mic,
    metas, frame capture times)."""
    monkeypatch.setenv("RAIL_STT_HANGOVER_SEC", "0.6")
    monkeypatch.setenv("RAIL_STT_EAR_OPEN_FRAMES", "2")
    monkeypatch.setattr(ear_loop, "her_air_now", lambda now=None: True)
    monkeypatch.setattr(ear_loop, "detect_speech_spans",
                        lambda wav, sr, **kw: [SimpleNamespace(start=0.1, end=0.3)] if float(wav[0]) > 0 else [])
    from crissa_ear import mic_select, voice_live
    monkeypatch.setattr(voice_live, "kick", lambda pcm, sr: None)
    monkeypatch.setattr(mic_select, "rms_db", lambda w: (db_on if (w is not None and len(w) and float(w[0]) > 0) else -60.0))
    p, told, mic = _probe(answer)
    el = ear_loop.EarLoop()
    monkeypatch.setattr(el, "_hear_session_open", lambda: True)
    monkeypatch.setattr(el, "_barge_armed", lambda: True)
    monkeypatch.setattr(el, "_barge_probe", lambda cfg: (setattr(el, "_probe", p) or p))
    fed = {"i": 0, "at": []}
    done = threading.Event()

    def cap(*, seconds, cfg, listen_lock):
        i = fed["i"]
        fed["i"] += 1
        p.idle()
        if i >= len(speech) + 12:
            done.set()
            time.sleep(0.05)
        fed["at"].append(time.time())
        time.sleep(0.02)
        on = speech[i] if i < len(speech) else False
        return np.full(4800, 0.1 if on else 0.0, np.float32), None

    monkeypatch.setattr(el, "_capture_frame", cap)
    metas = []

    def pc(wav, sr, voice_fut=None):
        m = dict(ear_loop.decode_meta())
        metas.append({**m, "dur": round(len(wav) / sr, 1)})
        return {"text": "his words" if m.get("barge_id") else "", "reason": "stub"}

    el.open(cfg=SimpleNamespace(sample_rate=16000, mic="auto", live_ear_url=""), process_chunk=pc,
            listen_lock=threading.Lock(), chunk_sec=12, idle_timeout_sec=600, max_open_sec=3600, frame_sec=FRAME_S,
            hangover_sec=0.6, max_utter_sec=20)
    assert done.wait(10)
    _wait(lambda: not el.status().get("decoding"))
    el.close("test")
    return p, told, mic, metas, fed["at"]


def test_the_first_speech_frame_tells_the_bridge_at_once(monkeypatch):
    speech = [False] * 8 + [True] * 6
    p, told, mic, metas, at = _run(monkeypatch, speech, {"held": True})
    assert mic, "no mic_on"
    t_sent, body = mic[0]
    assert body["phase"] == "mic_on" and body["id"]
    # sent while the frame after the first speech frame was being captured: within one frame of the speech's end-of-frame
    assert t_sent - at[8] < FRAME_S + 0.1
    assert len(mic) == 1                                                       # one notice per episode
    # held: the utterance is the one that cut her (whole, barge_id) and the bridge hears it had words
    assert len(metas) == 1 and metas[0].get("barge_id") == body["id"]
    assert _wait(lambda: [b for b in told if b["phase"] == "end"])
    assert [b for b in told if b["phase"] == "end"][0]["turn"] is True


def test_a_blip_tells_the_bridge_no_turn_comes(monkeypatch):
    speech = [False] * 8 + [True] + [False] * 6                                # one frame: an "mm", a cough
    p, told, mic, metas, at = _run(monkeypatch, speech, {"held": True})
    assert len(mic) == 1 and metas == []
    assert _wait(lambda: [b for b in told if b["phase"] == "end"])
    end = [b for b in told if b["phase"] == "end"][0]
    assert end["turn"] is False and end["why"] == "no_utterance" and end["id"] == mic[0][1]["id"]


def test_not_held_nothing_changes(monkeypatch):
    speech = [False] * 8 + [True] * 6
    p, told, mic, metas, at = _run(monkeypatch, speech, {"held": False})
    assert len(mic) == 1 and not p.fired(mic[0][1]["id"])
    assert not any(m.get("barge_id") for m in metas)


def test_her_echo_teaches_the_meter_and_her_next_onset_is_not_held(monkeypatch):
    # her echo: short stretches the looks find hers (the stub's looks hear nothing of anyone's) at -40 dB; then an onset at
    # the same level is called hers, and the bridge is told so
    speech = ([True, True, False, False, False] * 3) + [False] * 4 + [True] * 6
    p, told, mic, metas, at = _run(monkeypatch, speech, {"held": False}, db_on=-40.0)
    assert len(mic) == 4
    assert mic[0][1]["basis"] == "no_history" and mic[0][1]["echo"] is True    # under NO_FLOOR_DB
    assert mic[-1][1]["basis"] == "residue" and mic[-1][1]["echo"] is True and mic[-1][1]["floor_db"] == -40.0


def test_switch_off_sends_nothing(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_MIC_HOLD", "0")
    speech = [False] * 8 + [True] * 6
    p, told, mic, metas, at = _run(monkeypatch, speech, {"held": True})
    assert mic == [] and not any(m.get("barge_id") for m in metas)
