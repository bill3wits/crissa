"""A reply that repeats itself is cut at its first copy (2026-12-03 03:40: 'Hey, let me look that up for you.' written 343 times, 11,666
characters, no tool call; the reading path spoke it until he said stop). modules/ear/crissa_bridge/runaway.py, dark:
EAR_BRIDGE_RUNAWAY_GUARD=1 arms it."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import runaway  # noqa: E402

LOOP = "Hey, let me look that up for you."


def test_the_0340_reply_is_cut_at_its_first_copy():
    text = " ".join([LOOP] * 343)
    c = runaway.cut_at(text)
    assert c is not None and text[:c].strip() == LOOP


def test_two_copies_are_never_cut_and_three_are():
    assert runaway.cut_at(LOOP + " " + LOOP) is None
    assert runaway.cut_at(" ".join([LOOP] * 3)).__class__ is int
    assert runaway.copies() >= 3


def test_a_loop_after_real_words_keeps_the_real_words():
    head = "Sure. The light board is a skill for small jobs. "
    text = head + " ".join(["It splits the work between two helpers."] * 4)
    c = runaway.cut_at(text)
    assert text[:c] == head + "It splits the work between two helpers."


def test_a_two_sentence_loop_is_cut_too():
    block = "Let me check. I am looking now."
    text = "Okay. " + " ".join([block] * 3)
    assert text[:runaway.cut_at(text)] == "Okay. " + block


def test_a_reading_and_short_repeats_are_not_cut():
    reading = ("In the beginning God created the heaven and the earth. And the earth was without form, and void. "
               "And darkness was upon the face of the deep. And the Spirit of God moved upon the face of the waters. "
               "And God said, Let there be light: and there was light.")
    assert runaway.cut_at(reading) is None
    assert runaway.cut_at("Amen. Amen. Amen. Amen.") is None          # under MIN_CHARS: a refrain, not a runaway
    assert runaway.cut_at("Holy, holy, holy is the Lord. Holy, holy, holy is the Lord.") is None


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_RUNAWAY_GUARD", raising=False)
    assert not runaway.on()
    monkeypatch.setenv("EAR_BRIDGE_RUNAWAY_GUARD", "1")
    assert runaway.on()


class _R:
    def __init__(self, lines):
        self.headers = {"Content-Type": "text/event-stream"}
        self._b = "".join(lines).encode()
        self.left = None

    def read(self, n):
        out, self._b = self._b[:n], self._b[n:]
        self.left = len(self._b)
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _lines(n):
    one = 'data: %s\n\n' % json.dumps({"choices": [{"delta": {"content": LOOP + " "}, "finish_reason": None}]})
    return [one] * n + ['data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n', "data: [DONE]\n\n"]


def _stream(monkeypatch, armed: bool):
    from crissa_bridge import ear_bridge as eb
    if armed:
        monkeypatch.setenv("EAR_BRIDGE_RUNAWAY_GUARD", "1")
    else:
        monkeypatch.delenv("EAR_BRIDGE_RUNAWAY_GUARD", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_DEBUG_DUMP_DIR", raising=False)
    monkeypatch.setattr(eb, "_log", lambda rec: seen.append(rec))
    seen: list = []
    r = _R(_lines(343))
    # a response per reader: card_plan's sender thread also calls urlopen (since e87272c7e) and used to eat the one shared response
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda req, timeout=None: r if "http://x/" in str(getattr(req, "full_url", req)) else _R([]))
    deltas: list = []
    meta: dict = {}
    out = eb._stream_chat_text("http://x/v1/chat/completions", {}, meta=meta, on_delta=deltas.append)
    return out, meta, deltas, seen, r


def test_the_stream_ends_at_the_third_copy_and_keeps_one(monkeypatch):
    out, meta, deltas, seen, r = _stream(monkeypatch, armed=True)
    assert out == LOOP and meta.get("runaway") is True
    assert deltas[-1] == LOOP
    assert r.left > 10000                                           # the rest of the stream was never read
    cut = [x for x in seen if x.get("event") == "runaway_cut"]
    assert len(cut) == 1 and cut[0]["kept"] == len(LOOP)


def test_dark_the_stream_is_as_before(monkeypatch):
    out, meta, deltas, seen, r = _stream(monkeypatch, armed=False)
    assert out.count(LOOP) == 343 and "runaway" not in meta
    assert not [x for x in seen if x.get("event") == "runaway_cut"]


def test_build_24_ships_it_on_with_its_words():
    """foreman's ruling 12-03: ON in the kit's defaults (a dark guard does nothing for a stranger), 0 = off; the code default stays off."""
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert d["env"]["EAR_BRIDGE_RUNAWAY_GUARD"] == "1" and "EAR_BRIDGE_RUNAWAY_GUARD" in d["why"]
    words = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    assert "EAR_BRIDGE_RUNAWAY_GUARD" in json.dumps(words)
