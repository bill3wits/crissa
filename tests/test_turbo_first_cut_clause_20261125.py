"""Turbo's first cut and the chunker's clause cut (2026-11-25, house-rails-09; his question: "she pauses before 'ships
were safe' ... could we chunk at the nearest comma ahead of chunk limits?"). Every seam between two Turbo clips is a
pause (0.15-0.5 s measured), and the old space fallback put one inside a phrase. Off (the defaults) = the old chunking
byte for byte; on: a short first chunk (chunk_first_max) and cuts at a comma or BEFORE a clause word, never at a bare
space (chunk_clause). No model, no GPU: nothing here loads torch."""
from __future__ import annotations

import importlib.util
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICE = ROOT / "modules" / "voice"
sys.path.insert(0, str(VOICE))
from crissa_voice import chunker  # noqa: E402

# her real long replies (the measured set, share TRACK-A-voice-chunks-20261125-09)
LINES = [
    "Good morning. I was reading about the old lighthouse keepers, who climbed the same stairs every night to keep the "
    "lamp burning until the ships were safe.",
    "So here is the thing about this little office, it gets the morning light on one side and the afternoon light on "
    "the other, and I turn to follow it all day long while I keep talking to you about whatever comes next.",
    "Okay, so let me show you what I mean. The teeth, the lips and the jaw all have to land exactly where her own mouth "
    "would be, every single time she speaks.",
    "Okay, so the variables are all set, and I think we can jam on this one for a while, then we can look at the turned "
    "takes together and pick the best of them before lunch.",
    "I was thinking about the plan for this week, and honestly, I believe we can finish the whole thing by Friday "
    "afternoon, if nothing else comes up.",
    "The beige hue on the waters of the loch impressed all, including the French queen, before she heard that symphony "
    "again.",
]


def _old_split_long(s: str, max_chars: int) -> list[str]:
    """The cut as it was on main before this branch, kept here as the reference for 'off = today'."""
    out = []
    while max_chars > 0 and len(s) > max_chars:
        cut = s.rfind(", ", 0, max_chars)
        if cut < max_chars // 3:
            cut = s.rfind(" ", 0, max_chars)
        if cut <= 0:
            break
        out.append(s[:cut + 1].strip())
        s = s[cut + 1:].strip()
    if s:
        out.append(s)
    return out


def _server():
    spec = importlib.util.spec_from_file_location("crissa_turbo_server_fc", VOICE / "scripts" / "crissa-turbo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _corpus():
    rng = random.Random(20261125)
    words = ("the lamp burning until ships were safe and but who which because so when keepers, night, every stairs "
             "climbed old reading morning Okay, honestly, whatever comes next. I we she Friday afternoon.").split()
    out = list(LINES)
    for _ in range(300):
        out.append(" ".join(rng.choice(words) for _ in range(rng.randint(3, 70))))
    return out


def test_off_is_the_old_cut_byte_for_byte():
    for t in _corpus():
        for mx in (0, 30, 80, 220):
            assert chunker.split_long(t, mx) == _old_split_long(t, mx)
            assert chunker.split_long(t, mx, clause=False) == _old_split_long(t, mx)


def test_off_keeps_todays_lighthouse_cut():
    """the fault he heard, kept as it is when the switch is off"""
    assert chunker.chunk_text(LINES[0], 0, 0, 80) == [
        "Good morning.", "I was reading about the old lighthouse keepers,",
        "who climbed the same stairs every night to keep the lamp burning until the", "ships were safe."]


def test_clause_cuts_before_until_not_inside_the_phrase():
    assert chunker.chunk_text(LINES[0], 0, 0, 80, clause=True) == [
        "Good morning.", "I was reading about the old lighthouse keepers,",
        "who climbed the same stairs every night to keep the lamp burning", "until the ships were safe."]


def test_clause_never_cuts_at_a_bare_space():
    pat = re.compile(r"^(?:%s)\b" % "|".join(chunker.CLAUSE_WORDS), re.I)
    for t in _corpus():
        for mx in (30, 80, 220):
            ch = chunker.split_long(t, mx, clause=True)
            assert " ".join(ch).split() == t.split()                     # every word kept, in order
            for a, b in zip(ch, ch[1:]):
                assert a.endswith(",") or pat.match(b), (mx, a, b)    # a comma, or before a clause word


def test_clause_leaves_a_sentence_whole_when_nothing_can_cut_it():
    s = "Bright copper kettles gleamed beside warm woollen mittens near brown paper packages tied up in strings today"
    assert len(s) > 80 and chunker.split_long(s, 80, clause=True) == [s]


def test_clause_cuts_past_the_limit_rather_than_at_a_space():
    s = "Bright copper kettles gleamed beside warm woollen mittens near brown paper packages tied up, and the rest"
    assert chunker.split_long(s, 40, clause=True)[0].endswith("tied up,")


def test_first_max_cuts_only_the_first_chunk():
    ch = chunker.chunk_text(LINES[3], 0, 0, 220, 80, clause=True)
    assert len(ch[0]) <= 80 and ch[0] == "Okay, so the variables are all set,"
    assert ch[1:] == ["and I think we can jam on this one for a while, then we can look at the turned takes together and "
                      "pick the best of them before lunch."]


def test_turbo_defaults_are_todays_chunking():
    srv = _server()
    st = dict(srv.DEFAULTS)
    assert st["chunk_first_max"] == 0 and st["chunk_clause"] is False
    for t in LINES:
        assert srv.chunks_for(t, st=st) == chunker.chunk_text(srv.prepare_text(t), 0, 0, 80, 0)


def test_turbo_reads_the_first_cut_and_the_clause_cut_from_its_settings():
    srv = _server()
    st = dict(srv.DEFAULTS, chunk_max=220, chunk_first_max=80, chunk_clause=True)
    assert srv.chunks_for(LINES[0], st=st) == [
        "Good morning.", "I was reading about the old lighthouse keepers, who climbed the same stairs every night to keep "
        "the lamp burning until the ships were safe."]
    assert srv.chunks_for(LINES[3], st=st)[0] == "Okay, so the variables are all set,"
    st2 = dict(st, chunk_clause="off")
    assert srv.chunks_for(LINES[3], st=st2)[0] == "Okay, so the variables are all set,"


def test_a_request_knob_wins_over_the_settings():
    srv = _server()
    st = dict(srv.DEFAULTS, chunk_max=220, chunk_first_max=80, chunk_clause=True)
    assert srv.chunks_for(LINES[3], {"first_max": 0}, st=st) == [srv.prepare_text(LINES[3])]   # 0 = whole, as Pocket
    assert srv.chunks_for(LINES[0], {"max": 80, "clause": False, "first_max": 0}, st=st)[2].endswith("until the")


def test_a_settings_table_without_the_new_keys_is_todays_chunking():
    """crissa-multilingual.py swaps DEFAULTS for its own table"""
    srv = _server()
    st = {"chunk_first_min": 0, "chunk_min": 0, "chunk_max": 80}
    assert srv.chunks_for(LINES[0], st=st) == chunker.chunk_text(srv.prepare_text(LINES[0]), 0, 0, 80, 0)


def test_the_request_parser_takes_the_two_knobs_and_never_a_bool_as_a_number():
    src = (VOICE / "scripts" / "crissa-turbo.py").read_text()
    assert '("first_min", "min", "max", "first_max")' in src
    assert 'not isinstance(req.get("chunk_" + k), bool)' in src
    assert 'knobs["clause"] = req["chunk_clause"]' in src
