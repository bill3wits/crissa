"""(opus 11-27, the 1.0.21 gate's door case: a 2.75 s pause) round 26's prespeak_rest armed the whole rest of her reply as
ONE piece (631 characters, cut on the finished reply); the stream reader, engaged before its stream was marked done, cut its
first piece at the last sentence end inside its window (522) and then the rest (108): the prespoken voice was thrown away
and the piece spoken fresh. Now the reader says EXACTLY the text armed for its first piece when the stream holds it there
(prefer_first), and prespeak_rest returns what it armed. Model-free."""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402

CLAUSE = "Here is a short story about a cat."
REST = " ".join("The cat found sentence number %d under the old blue door." % i for i in range(10))   # under one chunk


def _read(monkeypatch, prefer):
    monkeypatch.setenv("EAR_BRIDGE_PRESPEAK_PIECES", "0")
    spoken = []
    r = eb.StreamReader(lambda p: (spoken.append(p), time.sleep(0.05)), lambda: True, engage=100, first=120, chunk=760,
                        limit=16000)
    if prefer:
        r.prefer_first(REST)
    r.feed(CLAUSE + " " + REST)
    r.clause_said(CLAUSE)
    time.sleep(0.6)                           # the reader cuts while its stream is still open (the door case)
    r.finish(CLAUSE + " " + REST)
    r.join(10)
    return spoken


def test_without_the_armed_text_the_open_stream_is_cut_in_two(monkeypatch):
    spoken = _read(monkeypatch, prefer=False)
    assert len(spoken) == 2 and " ".join(spoken) == REST                  # today: 9 sentences, then the last one


def test_the_armed_first_piece_is_said_exactly(monkeypatch):
    spoken = _read(monkeypatch, prefer=True)
    assert spoken == [REST]                                                # one piece = the prespoken text


def test_an_armed_text_the_stream_does_not_hold_is_ignored(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PRESPEAK_PIECES", "0")
    spoken = []
    r = eb.StreamReader(lambda p: spoken.append(p), lambda: True, engage=100, first=120, chunk=760, limit=16000)
    r.prefer_first("Something she never said.")
    r.feed(CLAUSE + " " + REST)
    r.clause_said(CLAUSE)
    r.finish(CLAUSE + " " + REST)
    r.join(10)
    assert " ".join(spoken) == REST


def test_prespeak_rest_returns_the_text_it_armed(monkeypatch):
    armed = []
    monkeypatch.setattr(eb.prespeak.PRE, "arm", lambda text, token, since, **k: armed.append(text))
    monkeypatch.setattr(eb, "READ_CHUNK", 760)
    assert eb.prespeak_rest(REST, "crissa", 0, clause="x") == REST and armed == [eb.spoken_form(REST)]
    assert eb.prespeak_rest("", "crissa", 0) is None


def test_the_same_words_spaced_differently_still_say_the_armed_text(monkeypatch):
    """(the fix re-run's door case: armed 744 characters, the stream's rest 743, the same words) the armed text is said."""
    monkeypatch.setenv("EAR_BRIDGE_PRESPEAK_PIECES", "0")
    spoken = []
    streamed = REST.replace(". The", ".\nThe", 3).replace("old blue", "old  blue")     # the stream's own spacing
    r = eb.StreamReader(lambda p: (spoken.append(p), time.sleep(0.05)), lambda: True, engage=100, first=120, chunk=760,
                        limit=16000)
    r.prefer_first(REST)
    r.feed(CLAUSE + " " + streamed)
    r.clause_said(CLAUSE)
    time.sleep(0.6)
    r.finish(CLAUSE + " " + streamed)
    r.join(10)
    assert spoken == [REST]
