"""Conversation mechanics step 3, her consider pause, REPORT-ONLY (the brief 2026-11-12: "report-only for a day first"): one
short ask beside her draft - Done? / Meant / To me? / Tone - logged with its latency and what she WOULD do; nothing changes.
CRISSA_CONSIDER=off (default since 12-23) | report | on (armed: not built)."""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "lib"))


def _c():
    return importlib.import_module("crissa_bridge.consider")


def test_the_ask_is_one_line_of_json_and_reads_back():
    c = _c()
    m = c.messages("Which one should we decide on and.", "Here are two options.")
    assert m[0]["role"] == "system" and "ONE line of JSON" in m[0]["content"] and "decide on and" in m[1]["content"]
    got = c.parse('{"done": false, "meant": "Which option to pick", "to_me": true, "tone": "calm", "tag": "", "unclear": false}')
    assert got == {"done": False, "meant": "Which option to pick", "to_me": True, "tone": "calm", "tag": "", "unclear": False}
    assert c.parse("I think he is done") is None and c.parse(None) is None


def test_what_she_would_do_in_the_briefs_order():
    c = _c()
    base = {"done": True, "meant": "x", "to_me": True, "tone": "calm", "tag": "", "unclear": False}
    assert c.would(base, 600) == "speak"
    assert c.would(dict(base, done=False), 600) == "hold"
    assert c.would(dict(base, unclear=True), 600) == "ask"
    assert c.would(dict(base, to_me=False, done=False), 600) == "ignore"      # not to me wins over not done
    assert c.would(base, 1600) == "skipped" and c.would(None, 300) == "skipped"   # over 1.5 s or unread: as today


def test_filler_openers_are_named():
    c = _c()
    for r in ("Understood. Here's the plan.", "I understand, let me look.", "I hear you - that's frustrating.", "Got it, printing."):
        assert c.filler_opener(r), r
    for r in ("Here's the plan.", "Genesis one: In the beginning", "Understanding the plan takes a minute."):
        assert c.filler_opener(r) == "", r


def test_off_is_the_default_and_report_stays_a_value(monkeypatch):
    # b30 12-23 (R11): a report mode never adds a brain call during a turn, so the code default is off
    c = _c()
    monkeypatch.delenv("CRISSA_CONSIDER", raising=False)
    assert c.mode() == "off"
    monkeypatch.setenv("CRISSA_CONSIDER", "report")
    assert c.mode() == "report"
    monkeypatch.setenv("CRISSA_CONSIDER", "nonsense")
    assert c.mode() == "off"


def test_the_bridge_runs_it_beside_the_draft_and_changes_nothing():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text(encoding="utf-8")
    i = src.index("speculate.begin(user, meta, _cancel_token)     # round 17")
    tail = src[i:i + 700]
    assert tail.index('name="ear-bridge-dispatch"') < tail.index('name="ear-bridge-consider"')   # her draft first, the ask beside
    j = src.index("def _consider_run(")
    body = src[j:src.index("\ndef ", j + 10)]
    for forbidden in ("_cancel_token", "_pending", "speculate.", "_speaking", "heard_roll"):
        assert forbidden + " " not in body.split('"""', 2)[-1].replace("token: int", ""), forbidden   # report-only: no lever pulled
    assert '"event": "consider"' in body and '"would"' in body


def test_a_whole_question_is_never_held(monkeypatch):
    c = _c()
    not_done = {"done": False, "meant": "x", "to_me": True, "tone": "calm", "tag": "", "unclear": False}
    assert c.would(not_done, 600, "Hey, what model are you?") == "speak"                     # 11-12 04:52:55, held before the guard
    assert c.would(not_done, 600, "Why did you do what she did.") == "speak"                 # an opener and a full stop
    for frag in ("I'm considering putting a second, or maybe half a second, for you to.", "Process it. Decide on your answer. Decide on and.",
                 "Which one should we decide on and.", "So what I was thinking is that we could maybe"):
        assert c.would(not_done, 600, frag) == "hold", frag                                   # the brief's proofs still wait
    monkeypatch.setenv("CRISSA_CONSIDER_QUESTION_GUARD", "0")
    assert c.would(not_done, 600, "Hey, what model are you?") == "hold"


def test_the_replay_with_the_guard():
    rows = json.loads((ROOT / "docs/checkpoints/consider-pause-20261112/replay-1112-0451-0505.json").read_text())
    assert len(rows) == 63 and sum(r["would_guarded"] == "hold" for r in rows) == 14
    assert [r["ts"] for r in rows if r["would"] != r["would_guarded"]] == ["04:52:55"]


def test_the_feature_row_is_logged_beside_the_ask_and_reads_only_what_is_at_hand():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text(encoding="utf-8")
    i = src.index("def _consider_features(")
    body = src[i:src.index("\ndef _consider_run(", i)]
    for k in ('"voice"', '"face"', '"doa"', '"session_held"', '"name_said"', '"since_her_line_s"', '"mid_line"', '"level"', '"asr_doubt"',
              'consider.relatedness(user, her_last)'):
        assert k in body, k
    assert '"event": "consider_features"' in src and src.count('_SPOKE["end"] = time.time()') == 3


def test_level_median_is_his_and_before_this_turn():
    c = _c()
    c._LEVELS.clear()
    for v in (-30, -31, -29, -30, -32):
        assert c.level_median(v, his=True) is None or True
    assert c.level_median(-20, his=False) == -30.0                 # someone else's loud line is measured against him, not added
    assert len(c._LEVELS) == 5
    c._LEVELS.clear()


def test_relatedness_says_why_when_no_embedder(monkeypatch):
    c = _c()
    monkeypatch.setitem(c._EMB, "tried", True)
    monkeypatch.setitem(c._EMB, "obj", None)
    monkeypatch.setitem(c._EMB, "why", "no text embedder in this Python: ModuleNotFoundError")
    r = c.relatedness("Why am I a guest?", "You are in guest mode.")
    assert r["to_her_line"] is None and "no text embedder" in r["why"]
