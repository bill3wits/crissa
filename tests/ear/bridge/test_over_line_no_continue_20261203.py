"""The over-line decision prompt, candidate 3 (foreman 02, 2026-12-03 evening; way (b) after the record test of f53416b1).

The record test's over-time case failed: "What time is it?" said over her reading came back CONTINUE (her model's greedy
choice flips on how far into a sentence she is). Measured off the air on her brain (share
RESULT-20261203-over-line-matrix.md, matrix 2 and 3): today's prompt 10 red cells and 40 made-up clock times; candidate 3
0 red cells, every cell unanimous, 0 made-up answers. Candidate 3 withdraws CONTINUE: a request or question over her is
STOP at every position, a hold or a bare rejection is PAUSE, side talk and "keep going" are IGNORE.

Switch EAR_BRIDGE_OVER_LINE_NO_CONTINUE: 1 = candidate 3's text (ON in the shipped defaults), anything else = c7f1faae's
text, byte for byte. Read per call. Only the system text changes; the user turn, parse() and decide() do not."""
import hashlib
import json
from pathlib import Path

from crissa_bridge import over_line

ROOT = Path(__file__).resolve().parents[3]
OLD_SYS_SHA = "217640534786af10c8c4c18748f7ab7049b9667523cf26ff2f8d337198025e86"   # c7f1faae's system text
OLD_USER_SHA = "d3a1a6b450ced457510392e9b18e91a57c245f1cb5432b07d87ec5838a36acf4"   # the user turn of the call below
CAND3_SHA = "92c8762b15f6d22c565f788157e30231938819d3890378cbeef97801e200d8e3"      # candidate-3.txt as the matrix asked it


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _msgs():
    return over_line.messages("What time is it?", {"said": "x", "next_sentence": "y"}, "r")


def test_off_is_c7f1faae_bytes(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_OVER_LINE_NO_CONTINUE", raising=False)
    m = _msgs()
    assert _sha(m[0]["content"]) == OLD_SYS_SHA
    assert _sha(m[1]["content"]) == OLD_USER_SHA
    for v in ("0", "off", "", "no"):
        monkeypatch.setenv("EAR_BRIDGE_OVER_LINE_NO_CONTINUE", v)
        assert _sha(_msgs()[0]["content"]) == OLD_SYS_SHA


def test_on_is_candidate_3_and_the_user_turn_is_unchanged(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_OVER_LINE_NO_CONTINUE", "1")
    m = _msgs()
    assert _sha(m[0]["content"]) == CAND3_SHA
    assert "Do not write CONTINUE." in m[0]["content"]
    assert _sha(m[1]["content"]) == OLD_USER_SHA
    assert [x["role"] for x in m] == ["system", "user"]


def test_shipped_defaults_turn_it_on_with_words():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert d["env"]["EAR_BRIDGE_OVER_LINE_NO_CONTINUE"] == "1"
    assert "EAR_BRIDGE_OVER_LINE_NO_CONTINUE" in d["why"]
    words = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text())
    assert "EAR_BRIDGE_OVER_LINE_NO_CONTINUE" in json.dumps(words)


def test_decide_on_the_new_words(monkeypatch):
    """parse() and decide() are unchanged: a STOP on a request stops, an IGNORE on 'Keep going' keeps her going, a stray
    CONTINUE is still parsed as before."""
    monkeypatch.setenv("EAR_BRIDGE_OVER_LINE_NO_CONTINUE", "1")
    where = {"said": "In the beginning, God", "next_sentence": "In the beginning, God created the heavens and the earth."}
    assert over_line.decide("What time is it?", where, lambda m: "STOP", stop_only=lambda u: False)["action"] == "STOP"
    assert over_line.decide("Keep going", where, lambda m: "IGNORE", stop_only=lambda u: False)["action"] == "IGNORE"
    assert over_line.decide("Hold on a second", where, lambda m: "PAUSE\nOkay.", stop_only=lambda u: False)["action"] == "PAUSE"
    assert over_line.parse("CONTINUE") == ("CONTINUE", "")
