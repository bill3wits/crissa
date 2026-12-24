"""b30 12-18 THE EAR'S TURN KEEPS WHAT THE EAR KNEW (CRISSA_EAR_TURN_FACTS, on). At 08:46 a line said over her reading reached
the bridge without its first word (a name), so it was taken as said to her; the first look of the episode had other words,
and nothing kept said where the name went: no audio, no trim seconds, no look words in the turn. Now a turn over her line
carries `ear_facts`: when the ear opened, the episode's onset, the seconds trimmed off its front, each look's words and
verdict. Data only: nothing heard or done changes. Stub looks, invented lines; no model, sound or network."""
from __future__ import annotations

import time

import numpy as np
import pytest

from crissa_ear import barge as EB
from crissa_ear import ear_loop

W = np.zeros(4800, dtype=np.float32)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_MIC_HOLD_LOOK_GATE", "1")
    monkeypatch.delenv("CRISSA_EAR_TURN_FACTS", raising=False)
    monkeypatch.setattr(EB, "record", lambda row: None)
    yield


def _wait(pred, s=3.0):
    end = time.time() + s
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.005)
    return bool(pred())


def _probe(texts):
    seq = list(texts)

    def look(pcm, sr):
        return {"text": seq.pop(0) if seq else "", "ms": 1.0}

    def judge(t, a, b):
        return {"strength": 0, "why": "side_talk", "alien": 2} if t else {"strength": 0, "why": "no_words"}

    return EB.Probe(look=look, judge=judge, tell=lambda b: {"cut": True}, mic=lambda body, timeout=None: None)


def test_the_switch_is_on_by_default_and_has_a_kill():
    assert EB.turn_facts_on({}) is True
    assert EB.turn_facts_on({"CRISSA_EAR_TURN_FACTS": "0"}) is False


def test_the_probe_keeps_each_looks_words_and_the_onset():
    p = _probe(["", "so could you check"])
    eid = p.begin()
    p.gate_start(eid, 100.0, lambda: None)
    for t1 in (100.3, 100.6):
        assert p.offer(eid, W, 16000, t1 - 0.6, t1, 100.0)
        assert _wait(lambda: p.idle())
    f = p.turn_facts(eid)
    assert f["episode"] == eid and f["onset_ts"] == 100.0 and f["fired"] is False
    assert [x["text"] for x in f["looks"]] == ["", "so could you check"]
    assert f["looks"][1]["why"] == "side_talk" and f["looks"][1]["t0"] == 100.0 and f["heard_from"] == 100.0
    assert p.turn_facts(None) == {} and p.turn_facts("unknown")["looks"] == []


def test_the_looks_kept_are_capped():
    p = _probe(["a b c"] * 12)
    eid = p.begin()
    for i in range(12):
        p.offer(eid, W, 16000, 100.0 + i * 0.3, 100.6 + i * 0.3, 100.0)
        _wait(lambda: p.idle())
    assert len(p.turn_facts(eid)["looks"]) <= 8


class _P:
    """A probe that did not cut her (the 08:46 shape: the bridge's hold cut her line, the probe did not fire)."""
    def __init__(self, fired=False):
        self._f = fired
    def settle(self, eid, timeout=0): pass
    def fired(self, eid): return self._f
    def heard_from(self, eid): return 1001.0
    def hers_through(self, eid, end): return False
    def tell_end(self, eid, turn, why=""): pass
    def turn_facts(self, eid):
        return {"episode": eid, "onset_ts": 1001.2, "heard_from": 1001.0, "fired": self._f,
                "looks": [{"t0": 1001.0, "t1": 1001.6, "text": "so could you", "why": "side_talk", "strength": 0}]}


def _decode(monkeypatch, probe, env=None):
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    seen = []
    el = ear_loop.EarLoop()
    el._probe = probe
    sr = 16000
    wav = np.zeros(int(2.1 * sr), dtype=np.float32)
    meta = {"barge_episode": "b9", "speech_start_ts": 1000.5, "speech_end_ts": 1002.0}

    def pc(w, s, voice_fut=None):
        seen.append((len(w), dict(ear_loop.decode_meta())))
        return {"text": "could you check the lamp"}

    el._decode_q.put((wav, sr, 2.1, pc, meta, None))
    el._decode_q.put(None)
    el._stop.set()
    el._decode_loop()
    return seen[0]


def test_a_turn_that_did_not_cut_her_carries_the_ears_facts(monkeypatch):
    n, m = _decode(monkeypatch, _P(fired=False))
    f = m["ear_facts"]
    assert n == int(2.1 * 16000)                                       # the whole utterance decoded, as before
    assert f["open_ts"] == 1000.5 and f["trimmed_s"] == 0.0 and f["onset_ts"] == 1001.2 and f["fired"] is False
    assert f["looks"][0]["text"] == "so could you"


def test_a_trimmed_turn_says_how_much_was_trimmed_and_where_it_opened(monkeypatch):
    n, m = _decode(monkeypatch, _P(fired=True))
    f = m["ear_facts"]
    assert f["open_ts"] == 1000.5                                       # before the trim: where the ear opened
    assert f["trimmed_s"] == round(1001.0 - EB.TRIM_LEAD_S - 1000.5, 2) == m["barge_trimmed_s"]
    assert m["speech_start_ts"] > f["open_ts"]


def test_the_kill_leaves_the_turn_as_it_was(monkeypatch):
    n, m = _decode(monkeypatch, _P(fired=False), {"CRISSA_EAR_TURN_FACTS": "0"})
    assert "ear_facts" not in m and n == int(2.1 * 16000)


def test_the_ear_server_copies_the_facts_into_the_turn():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "modules" / "ear" / "crissa_ear" / "server.py").read_text(encoding="utf-8")
    assert 'd["ear_facts"] = _m["ear_facts"]' in src
