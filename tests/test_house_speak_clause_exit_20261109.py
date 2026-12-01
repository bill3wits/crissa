"""2026-11-09: every Turbo line raised "'int' object is not iterable" in air.close (the sentence-stamp path stored the piece COUNT in
_LINE["pieces"], the list the clock note reads), the raise skipped the speech-lock release, and the Pocket backup then waited on the lock
its own process held: a clause lived until the user's barge. Kill-free fix: separate key, type guards, a close that never raises."""
from __future__ import annotations

import importlib.util
import time
from pathlib import Path

_SPEAK = Path(__file__).resolve().parents[1] / "scripts" / "house-speak.py"
_spec = importlib.util.spec_from_file_location("house_speak_clause_exit", _SPEAK)
hs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hs)


def test_clock_note_survives_an_int_pieces():
    hs._LINE["pieces"] = 2                       # what the old Turbo stamp path stored
    try:
        note = hs.line_clock_note()
        assert isinstance(note, dict)
    finally:
        hs._LINE.pop("pieces", None)


def test_turbo_stamp_path_keeps_the_count_in_its_own_key():
    src = _SPEAK.read_text(encoding="utf-8")
    assert '_LINE["pieces"] = len(texts)' not in src
    assert '_LINE["piece_count"] = len(texts)' in src


def test_air_close_with_a_one_piece_turbo_line_does_not_raise():
    hs._LINE["pieces"] = 1
    hs._LINE["piece_count"] = 1
    try:
        air = hs.MouthAir(time.time(), 24000)
        air.close(time.time())                   # the call that raised
    finally:
        hs._LINE.pop("pieces", None)
        hs._LINE.pop("piece_count", None)


def test_close_air_safely_swallows_an_injected_raise():
    class Boom:
        def close(self, _t):
            raise TypeError("injected")
    hs.close_air_safely(Boom(), time.time())     # must return


def test_stream_cleanup_closes_the_air_safely_before_it_releases_the_lock():
    src = _SPEAK.read_text(encoding="utf-8")
    body = src.split("def voice_stream_play", 1)[1].split("def pcm_to_wav", 1)[0]
    fin = body.split("    finally:\n        # air_until is the SCHEDULE end", 1)[1]
    assert "close_air_safely(air, air_until)" in fin
    assert "air.close(air_until)" not in fin
    assert fin.index("close_air_safely") < fin.index("speech_cm.__exit__")
