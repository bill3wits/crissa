"""His gathered turn keeps his best voice (the User 2026-11-12). Round 46's rank stays: a later part never lends the
joined turn a MORE trusted speaker. Kill EAR_BRIDGE_JOIN_BEST_VOICE=0."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "lib"))

# 11-12 04:55:29-04:56:09, voice_emb_p0.jsonl: (seconds, score) of each part; the ear's session gave every part his id.
PARTS_1112 = [(9.3, 0.5538), (10.5, 0.592), (3.9, 0.5963), (3.6, 0.5019), (6.3, 0.5375), (7.8, 0.5661), (3.3, 0.5032),
              (3.9, 0.4983), (2.4, 0.3738)]


def _hg():
    return importlib.import_module("crissa_bridge.hear_gate")


def _part(dur, sim, pid="sam", **st):
    return {"person_id": pid, "stamp": dict({"speech_duration_s": dur, "voice_emb_sim": sim, "source": "voice_emb"}, **st)}


def test_replay_1112_the_gathered_turn_keeps_a_passing_voice(monkeypatch):
    hg = _hg()
    meta = None
    for dur, sim in PARTS_1112:
        p = _part(dur, sim)
        if meta is None:
            meta = dict(p)
        else:
            meta = hg.apply_join_speaker(dict(meta), meta, p, uid="sam")
    assert meta["stamp"]["voice_emb_sim"] == 0.5963                  # the best long part, not the last (0.374)
    um = importlib.import_module("crissa_bridge.user_mode")
    ok, sim = um._voice_is_user(meta["stamp"], "sam", "sam")
    assert ok and sim >= um.USER_VOICE_MIN_SIM


def test_kill_switch_is_round_46(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOIN_BEST_VOICE", "0")
    hg = _hg()
    meta = None
    for dur, sim in PARTS_1112:
        p = _part(dur, sim)
        meta = dict(p) if meta is None else hg.apply_join_speaker(dict(meta), meta, p, uid="sam")
    assert meta["stamp"]["voice_emb_sim"] == 0.3738


def test_a_long_part_outranks_a_short_one_either_way():
    hg = _hg()
    assert hg.join_speaker(_part(1.8, 0.62), _part(4.0, 0.45), uid="sam")["stamp"]["voice_emb_sim"] == 0.45
    assert hg.join_speaker(_part(4.0, 0.45), _part(1.8, 0.62), uid="sam")["stamp"]["voice_emb_sim"] == 0.45


def test_two_short_parts_keep_the_later_as_before():
    hg = _hg()
    assert hg.join_speaker(_part(1.8, 0.62), _part(2.0, 0.30), uid="sam")["stamp"]["voice_emb_sim"] == 0.30


def test_rank_is_untouched_a_guest_never_borrows_his_voice():
    hg = _hg()
    guest_then_him = hg.join_speaker(_part(5.0, 0.20, pid="ted"), _part(5.0, 0.60), uid="sam")
    assert guest_then_him["person_id"] == "ted"                     # round 46: the later, more trusted part lends nothing
    him_then_unknown = hg.join_speaker(_part(5.0, 0.60), _part(5.0, 0.10, pid=None), uid="sam")
    assert him_then_unknown["person_id"] is None                    # a lower rank still demotes, as before
    marked_not_him = hg.join_speaker(_part(5.0, 0.60), _part(5.0, 0.30, is_user=False), uid="sam")
    assert marked_not_him["stamp"]["voice_emb_sim"] == 0.30
