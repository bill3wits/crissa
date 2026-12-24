"""b30 12-17 (CRISSA_BARGE_NAME_MENTION): her name said in passing ("I told Chris about it.") is not a call. A look whose only
cue is her name LAST in the window, with no comma or sentence end before it, holds (strength 1, never a cut by itself); a later
slid window of the same stretch that STARTS with her name is the same mention. report (default) keeps today's verdict and writes
name_mention on the row; 1 holds; 0 is today. The whole-turn judge (judge_words, the bridge's turn-level rule) is unchanged."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from crissa_ear import barge as EB  # noqa: E402

HER = "Sure. The weather tomorrow looks mild in the morning, with clouds building after lunch."


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(EB, "HOME", tmp_path / "home")
    monkeypatch.setattr(EB, "words_only_on", lambda env=None: True)
    for k in ("CRISSA_BARGE_LOG_LOOKS", "CRISSA_BARGE_NAME_MENTION", "CRISSA_NAME_BY_SENTENCE", "CRISSA_BARGE_WORDS_TO_CUT"):
        monkeypatch.delenv(k, raising=False)
    EB.reset_settings()
    yield tmp_path / "home"
    EB.reset_settings()


def _rows(home):
    p = home / "logs" / "barge.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _run(texts, windows=None):
    """Offer each text as the episode's next look; windows = [(t0, t1)] (default: a growing then sliding 1.2 s window)."""
    texts = list(texts)
    # every 0.3 s; the window grows 0.6, 0.9, 1.2 s from the stretch's start (t0 1.0), then slides (from the 4th look)
    windows = windows or [(1.6 + 0.3 * i - min(0.6 + 0.3 * i, 1.2), 1.6 + 0.3 * i) for i in range(len(texts))]
    cur = {}
    p = EB.Probe(look=lambda pcm, sr: {"text": cur["t"], "ms": 1.0}, judge=lambda text, t0, t1: EB.judge_words(text, HER),
                 tell=lambda body: {"cut": True})
    eid = p.begin()
    for t, (t0, t1) in zip(texts, windows):
        cur["t"] = t
        p.offer(eid, np.zeros(160, np.float32), 16000, t0, t1)
        assert p.idle()
        if p.fired(eid):
            break
    return p, eid


def test_a_break_before_the_name_is_read_off_the_raw_text():
    assert EB.name_after_a_break("Thanks, Chris.") and EB.name_after_a_break("That's good. Chris.")
    assert not EB.name_after_a_break("I told Chris.") and not EB.name_after_a_break("Chris.")
    assert not EB.name_after_a_break("Did you see Krista?")


def test_the_named_verdict_says_where_the_name_stood():
    assert EB.judge_words("I told Chris.", HER)["place"] == "last"
    assert EB.judge_words("Chris, stop reading.", HER)["place"] == "first"
    assert EB.judge_words("Hey Chris.", HER)["place"] == "greet"


def test_the_whole_turn_judge_is_unchanged_in_every_mode(monkeypatch):
    for mode in ("report", "1", "0"):
        monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", mode)
        v = EB.judge_words("I told Chris.", HER)
        assert v["strength"] == 2 and v["why"] == "named" and "name_mention" not in v


def test_on_a_mention_holds_and_the_slid_window_is_the_same_mention(monkeypatch, home):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "1")
    p, eid = _run(["I.", "I told.", "I told Chris.", "I told Chris.", "Told Chris.", "Chris, he liked.", "He liked it."])
    assert not p.fired(eid)
    looks = [r for r in _rows(home) if r.get("event") == "look"]
    assert [r.get("name_mention") for r in looks if r.get("name_mention")] == ["hold", "hold", "hold", "same"]
    assert all(r["why"] in ("name_mention", "same_mention") for r in looks if r.get("name_mention"))


def test_on_a_name_first_in_a_window_that_has_not_slid_still_cuts(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "1")
    p, eid = _run(["Chris, stop reading."])
    assert p.fired(eid)


def test_on_a_name_first_after_a_slide_cuts_when_no_mention_was_held(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "1")
    p, eid = _run(["So.", "So that.", "So that was.", "Chris, stop."])
    assert p.fired(eid)


def test_on_a_comma_before_the_name_greeting_or_stop_word_still_cuts(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "1")
    for texts in (["Thanks.", "Thanks, Chris."], ["Hey Chris."], ["Okay. Chris."], ["I told Chris.", "Stop."]):
        p, eid = _run(texts)
        assert p.fired(eid), texts


def test_on_a_held_mention_never_confirms_a_cut(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "1")
    p, eid = _run(["I told Chris.", "Told Chris.", "Old Chris.", "I told Chris about it."])
    assert not p.fired(eid) and eid in p._mention


def test_report_keeps_the_cut_and_writes_what_it_would_do(home):
    p, eid = _run(["I.", "I told Chris."])
    assert p.fired(eid)
    cut = [r for r in _rows(home) if r.get("event") == "cut"]
    assert len(cut) == 1 and cut[0]["name_mention"] == "would=hold"


def test_off_is_today_with_no_row(monkeypatch, home):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "0")
    p, eid = _run(["I told Chris."])
    assert p.fired(eid)
    assert all("name_mention" not in r for r in _rows(home))


# -- his subject / object rule in the ear (12-17 12:2x): her name FIRST, going straight on into words ABOUT her, is a mention
@pytest.mark.parametrize("text", ["Chris called me anyway.", "Crissa is reading the book.", "Crissa reads well.",
                                  "Krista is here."])
def test_name_first_about_her_holds(monkeypatch, home, text):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "1")
    p, eid = _run([text])
    assert not p.fired(eid)
    looks = [r for r in _rows(home) if r.get("name_mention")]
    assert looks and looks[0]["name_mention"] == "hold" and looks[0]["why"] == "name_mention"


@pytest.mark.parametrize("text", ["Chris, stop.", "Crissa stop", "Crissa what time is it", "Crissa can you hear me",
                                  "Chris thanks", "Crissa, is that right?", "Crissa I was reading"])
def test_name_first_to_her_still_cuts(monkeypatch, text):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "1")
    p, eid = _run([text])
    assert p.fired(eid)


def test_name_first_about_her_report_cuts_as_today_with_a_row(monkeypatch, home):
    monkeypatch.setenv("CRISSA_BARGE_NAME_MENTION", "report")
    p, eid = _run(["Chris called me anyway."])
    assert p.fired(eid)
    assert [r.get("name_mention") for r in _rows(home) if r.get("name_mention")][0] == "would=hold"
