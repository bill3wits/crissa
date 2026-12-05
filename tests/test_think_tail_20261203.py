"""An answer written twice around a stray '</think>' is said once (build 25, foreman 02's order 12-03; switch
EAR_BRIDGE_THINK_TAIL_DOUBLE, on in the shipped defaults). Shapes from her brain's real replies (turn 0023, the served
path, streamed): the copy after the mark is dropped; new words after the mark, or a tool call, still go through."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import think_tail  # noqa: E402

ANSWER = ('Ah, got it. So the pronunciation is more like "ZHOY-uh noh-EL." The "J" in French sounds like the English "zh" '
          'in "measure," not a "J." The "x" in Joyeux is silent.')
DOUBLED = ANSWER + "\n</think>\n\n" + ANSWER
LEAD_THEN_NEW = "Hey, let me check my notes on that one for you.</think>The light board splits a small job into pieces for your team."


def test_the_check_on_the_real_shapes():
    assert think_tail.check(DOUBLED) == ("cut", len(ANSWER) + 1)
    assert think_tail.check(LEAD_THEN_NEW) is None                   # new words after the mark
    assert think_tail.check(ANSWER) is None                          # no mark
    assert think_tail.check("Sure.</think>Sure.") is None            # under four words before the mark: not this shape
    assert think_tail.check("<think>planning a lot here</think>" + ANSWER) is None    # a real think block
    held = ANSWER + "</think>\n\nAh, got"
    assert think_tail.check(held) == ("hold", len(ANSWER))
    assert think_tail.speakable_prefix(held) == ANSWER
    assert think_tail.check(held, done=True) == ("cut", len(ANSWER))   # the stream ended on a copy's opening
    assert think_tail.check(ANSWER + "</think>\n\nThanks", done=True) is None
    assert think_tail.check(ANSWER + "</think>", done=True) is None   # a lone mark: the tag strip takes it, no drop logged


class _R:
    def __init__(self, frames):
        self.headers = {"Content-Type": "text/event-stream"}
        self._b = "".join(frames).encode()
        self.left = None

    def read(self, n):
        out, self._b = self._b[:n], self._b[n:]
        self.left = len(self._b)
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _frames(text, step=7, tool=False):
    out = ['data: %s\n\n' % json.dumps({"choices": [{"delta": {"content": text[i:i + step]}, "finish_reason": None}]})
           for i in range(0, len(text), step)]
    if tool:
        out.append('data: %s\n\n' % json.dumps({"choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "c1", "type": "function", "function": {"name": "recall", "arguments": json.dumps({"q": "x"})}}]},
            "finish_reason": None}]}))
    return out + ['data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n', "data: [DONE]\n\n"]


def _stream(monkeypatch, text, armed=True, tool=False):
    from crissa_bridge import ear_bridge as eb
    if armed:
        monkeypatch.setenv("EAR_BRIDGE_THINK_TAIL_DOUBLE", "1")
    else:
        monkeypatch.delenv("EAR_BRIDGE_THINK_TAIL_DOUBLE", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_RUNAWAY_GUARD", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_DEBUG_DUMP_DIR", raising=False)
    seen: list = []
    monkeypatch.setattr(eb, "_log", lambda rec: seen.append(rec))
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _R(_frames(text, tool=tool)))
    deltas: list = []
    meta: dict = {}
    out = eb._stream_chat_text("http://x/v1/chat/completions", {}, meta=meta, on_delta=deltas.append)
    return out, meta, deltas, seen


def test_the_copy_after_the_mark_is_never_spoken(monkeypatch):
    out, meta, deltas, seen = _stream(monkeypatch, DOUBLED)
    assert out == ANSWER and meta.get("think_tail_cut") is True
    assert 0 < meta["think_tail_dropped_chars"] < 80                            # ended once six words of the copy came
    assert max(d.count("Ah, got it") for d in deltas) == 1                    # no delta ever carried the second copy
    cut = [x for x in seen if x.get("event") == "think_tail_cut"]
    assert len(cut) == 1 and cut[0]["kept"] == len(ANSWER) + 1 and "Ah, got it" in cut[0]["dropped"]


def test_new_words_after_the_mark_are_spoken(monkeypatch):
    out, meta, deltas, seen = _stream(monkeypatch, LEAD_THEN_NEW)
    assert out == LEAD_THEN_NEW and "think_tail_cut" not in meta
    assert "your team" in deltas[-1]
    assert not [x for x in seen if x.get("event") == "think_tail_cut"]


def test_a_tool_call_after_the_mark_goes_through(monkeypatch):
    """The 09:19 shape: a lead-in, the mark, then a tool call (its own stream frames): nothing is dropped."""
    text = "Hey, let me look that up for you.</think>"
    out, meta, deltas, seen = _stream(monkeypatch, text, tool=True)
    assert out.startswith("Hey, let me look that up for you.") and not [x for x in seen if x.get("event") == "think_tail_cut"]


def test_off_the_reply_is_as_before(monkeypatch):
    out, meta, deltas, seen = _stream(monkeypatch, DOUBLED, armed=False)
    assert out == DOUBLED and "think_tail_cut" not in meta and deltas[-1] == DOUBLED


def test_build_25_ships_it_on_with_its_words():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert d["env"]["EAR_BRIDGE_THINK_TAIL_DOUBLE"] == "1" and "EAR_BRIDGE_THINK_TAIL_DOUBLE" in d["why"]
    words = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    assert "EAR_BRIDGE_THINK_TAIL_DOUBLE" in json.dumps(words)
    assert not think_tail.on({})                                     # the code default stays off
