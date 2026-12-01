"""HOUSE_MOUTH_PHONE_SHARES (the User 2026-10-30 via house-rails-6a): unset = the even phone split, unchanged; set =
each word's phones split its span by the learned weights; a file that does not read = even."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import mouth_clock as MC  # noqa: E402


def _line():
    sr = 16000
    t = np.arange(int(sr * 1.2)) / sr
    audio = (0.3 * np.sin(2 * np.pi * 180 * t) * ((t > 0.2) & (t < 1.0))).astype(np.float32)
    return [["TH", "EH", "TDN"], ["MBP", "OH"]], audio, sr, [(0.2, 0.6), (0.6, 1.0)]


def test_unset_is_the_even_split(monkeypatch):
    monkeypatch.delenv("HOUSE_MOUTH_PHONE_SHARES", raising=False)
    wv, a, sr, sp = _line()
    assert MC.phone_shares() is None
    even = MC.hops_phoned(wv, a, sr, word_spans=sp, span_hop_ms=20)
    monkeypatch.setenv("HOUSE_MOUTH_PHONE_SHARES", "/nonexistent/shares.json")
    assert MC.phone_shares() is None
    assert MC.hops_phoned(wv, a, sr, word_spans=sp, span_hop_ms=20) == even


def test_weights_move_the_cut(monkeypatch, tmp_path):
    wv, a, sr, sp = _line()
    monkeypatch.setenv("HOUSE_MOUTH_TH_OUTSIDE", "0")      # 2026-11-12: a word's first TH now stands outside the span (th-outside); the weights are tested inside it
    monkeypatch.delenv("HOUSE_MOUTH_PHONE_SHARES", raising=False)
    even = MC.hops_phoned(wv, a, sr, word_spans=sp, span_hop_ms=20)
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"weights": {"TH": 0.5, "EH": 1.0, "TDN": 1.0, "MBP": 1.0, "OH": 3.0}, "position": {}}))
    monkeypatch.setenv("HOUSE_MOUTH_PHONE_SHARES", str(f))
    got = MC.hops_phoned(wv, a, sr, word_spans=sp, span_hop_ms=20)
    # the first word only: the line's last shape is the tail fade's (test_no_filler_into_pause reloads mouth_timing)
    th, eh = MC.class_index("TH"), MC.class_index("EH")
    assert got.count(th) < even.count(th) and got.count(eh) >= even.count(eh)
    assert MC.share_cuts(["MBP", "OH"], MC.phone_shares()) == [0.25, 1.0]
