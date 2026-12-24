"""b30 12-17 (his: 'when she reads just log reading from Iliad and not the same text which is displayed'): a reading is ONE
line on the log (her lead-in + 'Reading: <title> (<where>)'), never the read text. Kill: CRISSA_LOG_READING_LINE=0."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _kit import load as load_kit  # noqa: E402
from crissa_bridge import her_words, reading_source  # noqa: E402

LEAD = "Here is the Iliad, from Project Gutenberg."
BODY = "Sing, goddess, the anger of Peleus' son Achilles. It cost the Achaeans countless woes. " * 5
LINE = "Reading: The Iliad, chapter 1 (gutenberg.org)"


def _fresh(monkeypatch, tmp_path, on="1"):
    monkeypatch.setattr(her_words, "path", lambda: tmp_path / "her-words.json")
    monkeypatch.setenv("CRISSA_LOG_READING_LINE", on)
    her_words.reset()
    her_words.begin(now=100.0)


def _run(reply_lead=LEAD, stopped=False):
    her_words.reading(LINE, reply_lead, now=100.5)
    head = reply_lead + "\n\n" + BODY
    her_words.grow(head + " ", now=101.0)
    her_words.on_air(reply_lead, now=101.0)
    her_words.on_air(BODY[:60], now=102.0)
    if stopped:
        her_words.cut(None, "over_line_stop", now=105.0)
    her_words.done(head, head, stopped, now=106.0)
    return her_words._ROWS[-1]


def test_log_line_shape():
    assert reading_source.log_line({"title": "The Iliad, chapter 1", "where": "gutenberg.org"}) == LINE
    assert reading_source.log_line({"title": "Genesis"}) == "Reading: Genesis"


def test_reading_row_is_lead_and_one_line(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    row = _run()
    assert row["text"] == LEAD + " " + LINE
    assert "Achilles" not in row["text"] and row["state"] == "done"


def test_stopped_reading_says_so(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    row = _run(stopped=True)
    assert row["text"] == LEAD + " " + LINE + " Reading stopped." and row["state"] == "cut"
    assert "Achilles" not in row["text"]


def test_no_lead_in_gives_the_line_alone(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    her_words.reading(LINE, "", now=100.5)
    her_words.grow(BODY + " ", now=101.0)
    her_words.done(BODY, BODY, False, now=106.0)
    assert her_words._ROWS[-1]["text"] == LINE


def test_switch_off_is_today(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path, on="0")
    row = _run()
    assert "Achilles" in row["text"] and LINE not in row["text"]


def test_an_ordinary_reply_is_untouched(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    her_words.grow("It is a fine day. Shall we go out? ", now=101.0)
    her_words.done("It is a fine day. Shall we go out?", "It is a fine day. Shall we go out?", False, now=102.0)
    assert her_words._ROWS[-1]["text"] == "It is a fine day. Shall we go out?"


def test_feed_drops_the_mouth_lines_of_the_reading_text():
    m = load_kit("scripts/voiceonly-home-server.py", "vo_feed_reading_line")
    row = {"rid": "h1", "ts": 100.0, "text": LEAD + " " + LINE, "kind": "speech", "source": "her_words", "reading": True,
           "_t_end": 106.0, "_full": LEAD + " " + LINE, "who": "crissa"}
    mouth = {"who": "crissa", "source": "mouth_air", "text": "Sing, goddess, the anger of Peleus' son Achilles.", "ts": 103.0}
    later = {"who": "crissa", "source": "mouth_air", "text": "Anything else I can do?", "ts": 130.0}
    out = m.her_words_merge([mouth, later], [row])
    texts = [c["text"] for c in out]
    assert mouth["text"] not in texts and later["text"] in texts and row["text"] in texts
