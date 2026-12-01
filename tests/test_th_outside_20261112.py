"""TH stands outside the voice (the User 2026-11-12: "The setup swallows the sound everytime"; "a blind choice one frame before hit will work
everytime"; "the Th sound is not detected like the rest as it is high pitch with zero under it"): a word's first TH takes the frame before its
voiced span, a final TH the frame after; the span goes to the other sounds. Kill HOUSE_MOUTH_TH_OUTSIDE=0."""
import importlib
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SR, HOP = 16000, 1000.0 / 48


def _sheet(words, spans, monkeypatch, on=True):
    monkeypatch.setenv("HOUSE_MOUTH_PHONES", "1")
    if on:
        monkeypatch.delenv("HOUSE_MOUTH_TH_OUTSIDE", raising=False)
    else:
        monkeypatch.setenv("HOUSE_MOUTH_TH_OUTSIDE", "0")
    import mouth_clock
    importlib.reload(mouth_clock)
    t = np.arange(int(2.0 * SR)) / SR
    audio = np.where((t > 0.2) & (t < 1.8), 0.4 * np.sin(2 * np.pi * 180 * t), 0.0).astype(np.float32)
    ids = mouth_clock.hops_phoned(words, audio, SR, hop_ms=HOP, word_spans=spans, text="x.", span_hop_ms=HOP)
    return [mouth_clock.class_index.__globals__["CLASSES"][i] for i in ids]


def _h(sec):
    return int(round(sec * 1000.0 / HOP))


def test_a_first_th_takes_the_frame_before_the_voice(monkeypatch):
    s, e = 0.6, 0.6 + 8 * HOP / 1000.0
    names = _sheet([["TH", "AH"]], [(s, e)], monkeypatch)
    a = _h(s)
    assert names[a - 2] == "TH" and names[a - 1] == "TH"           # the one film frame before the span
    assert "TH" not in names[a:_h(e)]                                # the voiced span is the vowel's alone
    assert names[a] == "AH"


def test_a_final_th_takes_the_frame_after(monkeypatch):
    s, e = 0.6, 0.6 + 8 * HOP / 1000.0
    names = _sheet([["MBP", "OH", "TH"]], [(s, e)], monkeypatch)
    b = _h(e)
    assert names[b] == "TH" and names[b + 1] == "TH" and "TH" not in names[_h(s):b]


def test_no_room_before_keeps_the_old_split(monkeypatch):
    w1 = (0.6, 0.6 + 6 * HOP / 1000.0)
    w2 = (w1[1], w1[1] + 8 * HOP / 1000.0)                           # the second word abuts the first: no silence for its TH
    names = _sheet([["MBP", "AH"], ["TH", "EE"]], [w1, w2], monkeypatch)
    assert "TH" in names[_h(w2[0]):_h(w2[1])]


def test_off_is_the_sheet_as_before(monkeypatch):
    s, e = 0.6, 0.6 + 8 * HOP / 1000.0
    names = _sheet([["TH", "AH"]], [(s, e)], monkeypatch, on=False)
    a = _h(s)
    assert names[a - 1] != "TH" and names[a] == "TH"
