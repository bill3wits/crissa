"""Fault (ll), 2026-12-05 (his words 13:19 "logs are not rolling"): the feed's open row GROWS from its start.

His reading of 13:17:47-13:19:13 (tests/fixtures/her-words-reading-20261205.json: the row's text and timed pieces,
copied read only from his her-words.json) is replayed at +10 / +40 / +80 s. Today the feed sends a ~480-character
window that slides with her voice, so the Wall's open block keeps one size at the floor and never climbs. With
CRISSA_LOG_OPEN_GROWS on, the open row is a growing prefix from the row's start to (at least) her voice; `voice_n`
still marks her voice; a closed row is unchanged; off = today byte for byte (the window's output frozen from
build26-20261205 c6eec90b4 in the fixture's `window_today`).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _kit import kit, load as load_kit  # noqa: E402

FEED = "scripts/voiceonly-home-server.py"
FX = json.loads((ROOT / "tests" / "fixtures" / "her-words-reading-20261205.json").read_text(encoding="utf-8"))
TEXT = FX["text"]
T0 = float(FX["ts"])
_F: dict = {}


def feed():
    if "m" not in _F:
        _F["m"] = load_kit(FEED, "vo_feed_open_row_grows")
    return _F["m"]


def _open_at(t):
    """The row as the feed read it at time t: pieces begun by t, a piece's end only once it has passed."""
    ps = [[a, b, c, (e if e is not None and e <= t else None)] for a, b, c, e in FX["pieces"] if c <= t]
    return {"rid": "h1", "ts": T0, "at": T0, "text": TEXT, "state": "open", "said_n": None, "pieces": ps, "why": ""}


def _cut():
    return {"rid": "h1", "ts": T0, "at": FX["cut_at"], "text": TEXT, "state": "cut", "said_n": 1177,
            "pieces": FX["pieces"], "why": "over_line_stop"}


def _rows(tmp_path, row, now):
    p = tmp_path / "her-words.json"
    p.write_text(json.dumps({"v": 1, "rows": [row]}))
    return feed().her_words_rows(now=now, path=p)


@pytest.fixture()
def grows(monkeypatch):
    monkeypatch.setattr(feed(), "OPEN_ROW_GROWS", True)


def _body(shown):
    return shown[:-2] if shown.endswith(" …") else shown


def test_the_open_reading_grows_from_its_start(tmp_path, grows):
    F = feed()
    lens = []
    for s in (10, 40, 80):
        now = T0 + s
        r = _rows(tmp_path, _open_at(now), now)[0]
        voice = F._voice_at(_open_at(now), now)
        body = _body(r["text"])
        assert r["open"] and not r["text"].startswith("…"), s          # starts AT the row's start
        assert TEXT.startswith(body), s                                   # a prefix of the reading
        assert len(body) >= voice, (s, len(body), voice)                  # up to (at least) her voice
        assert r["voice_n"] <= voice and voice - r["voice_n"] < 25, (s, r["voice_n"], voice)
        assert r["text"][:r["voice_n"]] == TEXT[:r["voice_n"]]            # the marker sits on her spoken word
        assert r["voice_n"] == 0 or r["text"][r["voice_n"] - 1] != " "
        lens.append(len(body))
    assert lens[0] < lens[1] < lens[2], lens                              # the block GROWS: it climbs
    assert lens[2] > 2 * (F.HER_BACK + F.HER_AHEAD), lens


def test_a_closed_row_is_unchanged_by_the_switch(tmp_path, monkeypatch):
    F = feed()
    on_off = []
    for v in (True, False):
        monkeypatch.setattr(F, "OPEN_ROW_GROWS", v)
        on_off.append(_rows(tmp_path, _cut(), FX["cut_at"] + 5)[0])
    assert on_off[0] == on_off[1]
    assert on_off[0]["text"] == FX["window_today"]["cut"]["text"]
    assert on_off[0]["said_n"] == FX["window_today"]["cut"]["said_n"]


def test_switch_off_is_today_byte_for_byte(tmp_path, monkeypatch):
    F = feed()
    monkeypatch.setattr(F, "OPEN_ROW_GROWS", False)
    for s in (10, 40, 80):
        r = _rows(tmp_path, _open_at(T0 + s), T0 + s)[0]
        assert r["text"] == FX["window_today"][str(s)]["text"], s
        assert r["voice_n"] == FX["window_today"][str(s)]["voice_n"], s


def test_a_very_long_reading_is_cut_from_the_top_by_whole_steps(tmp_path, grows):
    F = feed()
    long = " ".join("Verse %d of the reading goes on for a while here." % i for i in range(600))
    def at(v, now):
        row = {"rid": "h2", "ts": T0, "at": T0, "text": long, "state": "open", "said_n": None,
               "pieces": [[0, v, T0, now - 1]], "why": ""}
        return _rows(tmp_path, row, now)[0]
    a = at(F.HER_GROW_CAP - 400, T0 + 100)
    assert not a["text"].startswith("…")                                  # under the cap: the whole start
    b = at(F.HER_GROW_CAP + 100, T0 + 200)
    c = at(F.HER_GROW_CAP + 900, T0 + 260)
    assert b["text"].startswith("… Verse ") and c["text"].startswith("… Verse ")  # cut at a sentence's start
    assert b["text"][:40] == c["text"][:40]                                # stable inside a step: no sliding
    assert len(c["text"]) > len(b["text"])                                 # and still growing
    assert len(b["text"]) <= F.HER_GROW_CAP + F.HER_AHEAD + 8


def test_the_switch_reads_its_env_and_defaults_off():
    src = kit(FEED).read_text(encoding="utf-8")
    assert 'OPEN_ROW_GROWS = os.environ.get("CRISSA_LOG_OPEN_GROWS", "0")' in src
