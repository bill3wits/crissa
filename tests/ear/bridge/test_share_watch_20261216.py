"""b30 D7, the share watcher (modules/ear/crissa_bridge/share_watch.py; CRISSA_SHARE_WATCH, default off): a new file or folder in her
documents folders is OFFERED once it stops growing (aloud without names by default, on screen with names, in her next User-level
turns), never read to be offered; what was there at the start is not offered; a guest's turn never carries it; the Office record
keeps no names."""
from __future__ import annotations

import builtins
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import home, office_clean, share_watch as W  # noqa: E402

import time  # noqa: E402
T = time.time()                                  # the tests' clock: real time, so file times and "now" agree
CFG = {"poll_s": 5.0, "settle_s": 4.0, "offer_minutes": 30.0, "say_names": False, "max_entries": 2000}


@pytest.fixture()
def box(tmp_path, monkeypatch):
    d = tmp_path / "documents"
    d.mkdir()
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(home, "HOME", h)
    monkeypatch.setenv(W.SWITCH_ENV, "1")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    W.reset()
    said, shown = [], []
    W.set_sinks(said.append, shown.append)
    yield {"dir": d, "home": h, "said": said, "shown": shown}
    W.set_sinks(None, None)
    W.reset()


def _old(p: Path, age: float = 100.0):
    t = os.stat(p).st_mtime - age
    os.utime(p, (t, t))


def _tick(box, now):
    return W.tick(dirs=[box["dir"]], now=(T + now) if now < 1e8 else now, cfg=CFG)


def test_what_was_there_at_the_start_is_not_offered(box):
    (box["dir"] / "old-memo.pdf").write_bytes(b"%PDF-1.4")
    t = os.stat(box["dir"] / "old-memo.pdf").st_mtime
    assert _tick(box, t + 100) == [] and _tick(box, t + 200) == [] and box["said"] == []


def test_a_new_document_is_offered_once_when_it_has_settled(box):
    _tick(box, 1000.0)                                           # baseline: empty
    f = box["dir"] / "memo.pdf"
    f.write_bytes(b"%PDF-1.4 x")
    now = os.stat(f).st_mtime
    assert _tick(box, now + 1) == []                             # first seen: pending
    offers = _tick(box, now + 6)                                 # unchanged for settle_s, and old enough
    assert len(offers) == 1 and box["said"] == ["A new document arrived in your documents. Shall I read it?"]
    assert box["shown"] == ["A new document arrived: memo.pdf"]
    assert _tick(box, now + 20) == [] and len(box["said"]) == 1  # once


def test_a_file_still_growing_is_not_offered_yet(box):
    _tick(box, 1000.0)
    f = box["dir"] / "big.pdf"
    f.write_bytes(b"%PDF-1.4 a")
    now = os.stat(f).st_mtime
    _tick(box, now + 1)
    with f.open("ab") as fh:
        fh.write(b"more")
    now2 = os.stat(f).st_mtime
    assert _tick(box, now2 + 1) == []                            # it changed: the wait starts again
    assert len(_tick(box, now2 + 6)) == 1


def test_a_deal_folder_is_one_offer_and_a_template_is_named(box):
    _tick(box, 1000.0)
    deal = box["dir"] / "Pacific Palms"
    deal.mkdir()
    for n in ("01_memo.pdf", "02_rent_roll.xlsx", "template_ic_memo.docx", "notes.bin", ".DS_Store"):
        (deal / n).write_bytes(b"x")
    (deal / "big.pdf.part").write_bytes(b"x")                    # still being copied
    for p in deal.iterdir():
        _old(p)
    _old(deal)
    t0 = os.stat(deal).st_mtime + 100                            # 'now' in the files' own clock
    _tick(box, t0)
    assert _tick(box, t0 + 10) == []                             # a .part file inside: not settled
    (deal / "big.pdf.part").rename(deal / "big.pdf")
    _old(deal / "big.pdf")
    _tick(box, t0 + 20)
    offers = _tick(box, t0 + 30)
    assert len(offers) == 1 and offers[0]["docs"] == 4
    assert box["said"] == ["A new folder arrived in your documents, with 4 documents. Shall I read them and fill the template?"]
    assert "Pacific Palms" in box["shown"][0] and "Pacific Palms" not in box["said"][0]


def test_names_are_spoken_only_when_the_settings_say_so(box):
    _tick(box, 1000.0)
    f = box["dir"] / "loan.pdf"
    f.write_bytes(b"%PDF")
    _old(f)
    cfg = dict(CFG, say_names=True)
    W.tick(dirs=[box["dir"]], now=T + 2000.0, cfg=cfg)
    W.tick(dirs=[box["dir"]], now=T + 2010.0, cfg=cfg)
    assert box["said"] == ["A new document arrived in your documents (loan.pdf). Shall I read it?"]


def test_hidden_temporary_and_unreadable_kinds_are_not_offered(box):
    _tick(box, 1000.0)
    for n in (".secret.pdf", "~$memo.docx", "x.crdownload", "photo.heic"):
        (box["dir"] / n).write_bytes(b"x")
        _old(box["dir"] / n)
    _tick(box, 2000.0)
    assert _tick(box, 2010.0) == [] and box["said"] == []


def test_the_offer_reaches_her_user_turns_only_and_expires(box):
    _tick(box, 1000.0)
    f = box["dir"] / "memo.pdf"
    f.write_bytes(b"%PDF")
    _old(f)
    _tick(box, 2000.0)
    _tick(box, 2010.0)
    line = W.facts_line("bau", now=T + 2020.0, cfg=CFG)
    assert "memo.pdf" in line and "nothing has been read yet" in line and "If the User says yes" in line
    assert W.facts_line("guest", now=T + 2020.0, cfg=CFG) == "" and W.facts_line("silent", now=T + 2020.0, cfg=CFG) == ""
    assert W.facts_line("bau", now=T + 2010.0 + 31 * 60, cfg=CFG) == ""


def test_nothing_is_opened_to_make_an_offer(box, monkeypatch):
    _tick(box, 1000.0)
    deal = box["dir"] / "deal"
    deal.mkdir()
    (deal / "memo.pdf").write_bytes(b"%PDF")
    _old(deal / "memo.pdf")
    _old(deal)
    real_open = builtins.open
    opened = []

    def spy(file, *a, **k):
        if str(file).startswith(str(box["dir"])):
            opened.append(str(file))
        return real_open(file, *a, **k)
    monkeypatch.setattr(builtins, "open", spy)
    real_rb = Path.read_bytes

    def rb(self):
        if str(self).startswith(str(box["dir"])):
            pytest.fail("a document was read")
        return real_rb(self)
    monkeypatch.setattr(Path, "read_bytes", rb)
    _tick(box, 2000.0)
    assert len(_tick(box, 2010.0)) == 1 and opened == []


def test_the_record_keeps_names_at_home_and_shape_only_in_office(box, monkeypatch):
    _tick(box, 1000.0)
    for i, office in enumerate((False, True)):
        monkeypatch.setattr(office_clean, "active", lambda **k: office)
        f = box["dir"] / ("m%d.pdf" % i)
        f.write_bytes(b"%PDF")
        _old(f)
        _tick(box, 2000.0 + i * 100)
        _tick(box, 2010.0 + i * 100)
    recs = [json.loads(x) for x in (box["home"] / "logs" / "share-watch.jsonl").read_text().splitlines()]
    assert recs[0]["names"] == ["m0.pdf"] and "names" not in recs[1] and recs[1]["docs"] == 1


def test_off_by_default_and_off_starts_nothing(monkeypatch):
    monkeypatch.delenv(W.SWITCH_ENV, raising=False)
    assert not W.on() and W.start() is None and W.facts_line("bau") == ""


def test_the_bridge_starts_it_and_its_turns_carry_the_line():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    main_src = src[src.index("\ndef main() -> int:"):]
    assert "\n    _start_job_queue()\n" in main_src and "\n    _start_share_watch()\n" in main_src   # b31 (eef06a944 ..): other starts sit between them
    assert "clock_line(level) + _share_offer_line(level)" in src
    assert 'tag="share_offer"' in src
    cfg = json.loads((ROOT / "config" / "share-watch.json").read_text())
    assert cfg["say_names"] is False and cfg["settle_s"] >= 2
