"""THE EMOTE STARTS WHERE HER LAST WORD ENDS (house-rails-da 2026-11-15; the bench readout: 'speech: filmed rest ... clock None' ~0.5 s after the last
word, then the smile). house-speak makes the note right after the whole file is fed - from the end of her last voiced hop through the file's trailing
silence to the smile's end - stamps it into the posts already queued, and every later post carries it. Kill HOUSE_SPEAK_EMOTE_EARLY=0."""
import ast
import queue
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEAK = (ROOT / "scripts" / "house-speak.py").read_text()


def _lift(name):
    for n in ast.walk(ast.parse(SPEAK)):
        if isinstance(n, ast.FunctionDef) and n.name == name:
            return ast.get_source_segment(SPEAK, n)
    raise KeyError(name)


def test_the_note_runs_from_her_last_voiced_hop_and_reaches_the_queued_posts(monkeypatch):
    sys.path.insert(0, str(ROOT / "lib"))
    import sheet_tags as T
    g = {"os": __import__("os"), "_SHEET_SMILE": "smile", "_sheet_tags": lambda: T}
    exec(_lift("emote_from_last_word"), g)
    air = types.SimpleNamespace(air_at=100.0, last_voiced_end=lambda: 103.25, sheet_end=lambda: 103.70, _q=queue.Queue())
    air._q.put({"rms": [0.1], "clock": {"how": "letter"}})
    monkeypatch.delenv("HOUSE_SPEAK_EMOTE_EARLY", raising=False)
    g["emote_from_last_word"](air)
    assert air._emote_note == T.emote_note("smile", 3.25, 0.45 + T.smile_seconds())
    it = air._q.get_nowait()
    assert it["clock"]["emote"] == air._emote_note["emote"] and it["clock"]["how"] == "letter"
    t0 = 100.0
    assert T.emote_at(air._emote_note, t0, t0 + 3.30)[0] == "smile"        # the first trailing-silence row already wears it
    assert T.emote_at(air._emote_note, t0, t0 + 3.10) is None              # a pause INSIDE the line does not


def test_kill_switch_and_every_post_carries_it():
    assert 'HOUSE_SPEAK_EMOTE_EARLY' in _lift("emote_from_last_word")
    assert 'payload["clock"] = {**self._emote_note' in SPEAK and "emote_from_last_word(air)" in SPEAK
