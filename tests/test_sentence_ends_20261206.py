"""b26 12-06 (cb's ruling 'GO on A'): under load a piece ends ONLY at a sentence end (the window grows to the first one, cap 530), an
abbreviation is never one, a single sentence over the cap is one piece, a prepared piece is re-cut when the load is first read (R2), and the
valve record carries the breath pool and the cold-skipped keys. Pure functions and stubs: no card, port, model or sound."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

eb = pytest.importorskip("crissa_bridge.ear_bridge")


@pytest.fixture
def loaded(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SENTENCE_ENDS", "1")
    monkeypatch.setattr(eb, "_load_chunk", lambda chunk, path=None, now=None: min(chunk, 200))


def _cuts(text, chunk=760, done=True):
    out, pos = [], 0
    while True:
        piece, npos = eb.next_reading_piece(text, pos, target=chunk, chunk=chunk, done=done)
        if piece is None or npos == pos:
            return out
        out.append(piece)
        pos = npos
        if pos >= len(text):
            return out


S1 = "In the beginning God created the heaven and the earth."
S2 = "And the earth was without form, and void; and darkness was upon the face of the deep, and the Spirit moved."
LONG = ("Of Man's first disobedience, and the fruit of that forbidden tree whose mortal taste brought death into the world, and all our woe, "
        "with loss of Eden, till one greater Man restore us, and regain the blissful seat, sing heavenly Muse, that on the secret top of "
        "Oreb, or of Sinai, didst inspire that shepherd who first taught the chosen seed in the beginning how the heavens and earth rose out of Chaos.")


@pytest.mark.parametrize("text,ends", [
    ("Edited by Dr. Joseph Raben. Then more.", 2),
    ("Mr. Smith and Mrs. Jones met Ms. Lee and Prof. Kay vs. Dr. No. It ended.", 2),
    ("J. R. R. Tolkien wrote it. Done.", 2),
    ("She met Martin Luther King Jr. He spoke. Next.", 3),
    ("He said so, Jr. said that too. Next.", 2),
    ("Paper, ink, etc. and more. Next.", 2),
    ("Item No. 5 is here. Next.", 2),
    ("Hello there. How are you? Fine!", 3),
    ("The train left at 5 p.m. the next day. Done.", 2),            # (cb) a lower-case word after the mark: never an end
    ("It was approx. ten men who came. Done.", 2),
    ('"Stop." he said. Next.', 2),
    ("Wait! she cried, and ran. Done.", 2),
    ("It was 9 a.m. Then it rained. Done.", 3),                      # a Capital after a.m. / p.m.: an end
])
def test_the_abbreviation_guard(text, ends):
    assert len(eb.real_ends(text)) == ends, eb.real_ends(text)


def test_off_by_default_is_todays_cut(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SENTENCE_ENDS", raising=False)
    monkeypatch.setattr(eb, "_load_chunk", lambda chunk, path=None, now=None: min(chunk, 200))
    cuts = _cuts(LONG)
    assert any(not c.rstrip().endswith((".", "!", "?")) for c in cuts), "today's cut ends at a word inside the long sentence"


def test_loaded_pieces_end_only_at_sentence_ends_and_nothing_is_lost(loaded):
    text = " ".join([S1, S2, S1, S2, LONG, S1])
    cuts = _cuts(text)
    assert all(c.rstrip().endswith(".") for c in cuts), cuts
    assert " ".join(cuts).split() == text.split()                      # nothing skipped, nothing repeated


def test_the_window_grows_to_the_first_sentence_end_up_to_the_cap(loaded):
    text = S1 + " " + LONG + " " + S2
    first = _cuts(text, chunk=760)[0]
    assert first.endswith("Chaos.") or first.endswith("earth."), first


def test_a_single_sentence_over_the_cap_is_one_piece_never_cut_never_repeated(loaded, monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SENTENCE_CAP", "300")
    huge = LONG + " " + LONG.replace("Of Man's", "Of Woman's")
    huge = huge.replace("Chaos. Of Woman's", "Chaos, of Woman's")
    text = huge + " Short end."
    cuts = _cuts(text)
    assert cuts[0] == huge.strip() and cuts[-1] == "Short end.", [c[-20:] for c in cuts]
    assert len(cuts) == 2


def test_dr_never_ends_a_loaded_piece(loaded):
    text = ("The poem was edited, with long notes on every book and canto of it, by the editor Dr. Joseph Raben of the college. "
            + S1 + " " + S2 + " " + S1 + " Next sentence follows.")
    cuts = _cuts(text)
    assert all(not c.endswith("Dr.") for c in cuts) and "Dr. Joseph Raben" in " ".join(cuts[0].split())


def test_not_done_waits_while_the_sentence_is_still_arriving(loaded):
    piece, pos = eb.next_reading_piece(S1 + " " + LONG[:250], 0, target=60, chunk=760, done=False)
    assert piece == S1 or piece is None


def test_the_quiet_cut_is_untouched_by_the_switch(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SENTENCE_ENDS", "1")
    monkeypatch.setattr(eb, "_load_chunk", lambda chunk, path=None, now=None: chunk)          # no load
    a = _cuts(" ".join([S1, S2] * 12), chunk=300)
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SENTENCE_ENDS")
    assert a == _cuts(" ".join([S1, S2] * 12), chunk=300)


# ---- R2: a piece prepared before the load was known is dropped and re-cut from the same pos -----------------------------------------
def _reader(want_text, pos=0):
    r = eb.StreamReader.__new__(eb.StreamReader)
    r.chunk = 760
    r.first = 760
    r.pieces = []
    r._want = {pos: want_text}
    r._done = True
    return r


def test_a_prepared_piece_is_dropped_when_the_load_is_first_read(loaded):
    big = " ".join([S1, S2, S1, S2, S1, S2])
    r = _reader(big)
    assert len(big) > 200
    assert r._wanted(big + " tail.", 0) is None and 0 not in r._want        # dropped, pos untouched


def test_a_prepared_piece_in_quiet_is_still_said_as_armed(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_SENTENCE_ENDS", "1")
    monkeypatch.setattr(eb, "_load_chunk", lambda chunk, path=None, now=None: chunk)
    big = " ".join([S1, S2, S1, S2, S1, S2])
    r = _reader(big)
    assert r._wanted(big + " tail.", 0) == (big, len(big))


def test_a_short_prepared_piece_survives_the_load(loaded):
    r = _reader(S1)
    assert r._wanted(S1 + " more.", 0) == (S1, len(S1))


def test_r2_is_off_with_the_switch_off(monkeypatch):
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_SENTENCE_ENDS", raising=False)
    monkeypatch.setattr(eb, "_load_chunk", lambda chunk, path=None, now=None: min(chunk, 200))
    big = " ".join([S1, S2, S1, S2, S1, S2])
    r = _reader(big)
    assert r._wanted(big + " tail.", 0) == (big, len(big))


# ---- the valve record: the breath's pool and the keys left out as cold --------------------------------------------------------------
def test_the_breath_plan_names_its_pool_and_the_cold_keys(monkeypatch):
    import importlib
    twd = importlib.import_module("tool_work_down")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_BREATH_CLIPS", "1")
    lens = {"fist": 76, "sip-quick": 77, "swallow": 89, "hair": 163, "hold": 79}
    ph = SimpleNamespace(lib=SimpleNamespace(frames=lambda k: [0] * lens[k]), key="plate",
                         seq=SimpleNamespace(graph=SimpleNamespace(start=lambda k: "h"), here="h"))
    monkeypatch.setattr(twd, "role_clips", lambda g, role, hub: ["fist", "sip-quick", "swallow", "hair"] if role == "breath" else [])
    monkeypatch.setattr(twd, "_hooked", lambda: True)
    monkeypatch.setattr(twd, "_want_warm", lambda keys: None)
    cls = [c for c in vars(twd).values() if isinstance(c, type) and hasattr(c, "_breath_plan")][0]
    obj = cls.__new__(cls)
    obj.last_key, obj.rng = "sip-quick", __import__("random").Random(1)
    ready = lambda k: k in ("swallow", "hair")
    plan = obj._breath_plan(ph, ready, {"key": "hold", "hold_s": 3.632, "breath": True})
    assert plan["pool"] == ["hair", "swallow"] and plan["cold"] == ["fist", "sip-quick"] and plan["last_clip"] == "sip-quick"
    none = obj._breath_plan(ph, lambda k: False, {"key": "hold", "hold_s": 3.632, "breath": True})
    assert none["chain"] == ["hold"] and none["pool"] == [] and none["cold"] == ["fist", "sip-quick", "swallow", "hair"]


def test_the_record_carries_pool_and_cold():
    import importlib
    rv = importlib.import_module("relief_valve")
    out = rv.log_fields({"act": "hold", "pool": ["a"], "cold": ["b"], "last_clip": "c"}) if hasattr(rv, "log_fields") else {}
    assert out.get("pool") == ["a"] and out.get("cold") == ["b"] and out.get("last_clip") == "c"


# ---- cb's read-back 12-06 ----------------------------------------------------------------------------------------------------------
BASE = LONG[:-1] + ", and " + LONG[0].lower() + LONG[1:]
LONG500 = BASE[:515].rsplit(" ", 1)[0] + " end."
SHORT50 = "And God said, Let there be light: and there was."


def test_a_long_sentence_armed_under_load_is_said_as_armed_with_no_recut(loaded, monkeypatch):
    logged = []
    monkeypatch.setattr(eb, "_log", lambda d: logged.append(d))
    assert 300 < len(LONG) < 530 and "." not in LONG[:-1]
    rest = LONG + " Next one."
    r = _reader(LONG)
    got = r._wanted(rest, 0)
    assert got == (LONG, len(LONG)), got
    assert [d for d in logged if d.get("event") == "reading_recut"] == []
    assert 0 in r._want


def test_a_piece_prepared_in_quiet_then_load_is_still_dropped_and_logged(loaded, monkeypatch):
    logged = []
    monkeypatch.setattr(eb, "_log", lambda d: logged.append(d))
    big = " ".join([S1, S2, S1, S2, S1, S2])
    r = _reader(big)
    assert r._wanted(big + " tail.", 0) is None
    assert [d["event"] for d in logged] == ["reading_recut"] and logged[0]["recut_chars"] > 0


def test_a_short_sentence_before_a_long_one_is_cut_alone(loaded):
    assert len(LONG500) <= 530 and len(SHORT50) + 1 + len(LONG500) > 530 and len(SHORT50) < 200 // 3 + 20
    text = SHORT50 + " " + LONG500 + " Then more."
    cuts = _cuts(text)
    assert cuts[0] == SHORT50 and cuts[1] == LONG500, [c[:30] for c in cuts]


def test_a_short_sentence_before_a_medium_one_still_jumps_when_under_the_cap(loaded):
    text = SHORT50 + " " + LONG + " Then more."
    cuts = _cuts(text)
    assert cuts[0] == SHORT50 + " " + LONG, [c[:30] for c in cuts]
