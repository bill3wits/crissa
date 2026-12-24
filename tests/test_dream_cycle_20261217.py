"""b30: the nightly dream, report only. A tmp home and a fake brain; nothing live is touched."""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import dream  # noqa: E402

DAY = "2026-12-16"
GOOD = json.dumps({"summary": "He asked about the Pacific Palms deal and a reading.",
                   "keep": [{"note": "Pacific Palms underwriting runs in the background.", "why": "a standing habit"}],
                   "drop": [{"note": "a repeated greeting", "why": "no value"}],
                   "proposals": [{"target": "soul", "change": "Say the job name when a job finishes.", "why": "he asked twice"}],
                   "contradictions": []})


def _home(tmp: Path) -> Path:
    h = tmp / "home"
    (h / "logs").mkdir(parents=True)
    (h / "memory").mkdir()
    rows = [
        {"event": "session_utt", "text": "Please run the underwriting job on Pacific Palms.", "ts": DAY + "T09:00:00"},
        {"event": "reply", "reply": "Starting it in the background now.", "ts": DAY + "T09:00:02"},
        {"event": "own_tool", "name": "remember", "result": "kept: x", "ts": DAY + "T09:01:00"},
        {"event": "own_tool", "name": "read_document", "args": "{}", "result": "SECRET-DOC-TEXT", "ts": DAY + "T10:00:00"},
        {"event": "reply", "reply": "SECRET-REPLY about the document", "ts": DAY + "T10:00:03"},
        {"event": "session_utt", "text": "[office: 40 chars]", "ts": DAY + "T10:05:00"},
        {"event": "session_utt", "text": "Thanks, that is all for today.", "ts": DAY + "T11:00:00"},
        {"event": "reply", "reply": "You are welcome, see you tomorrow.", "ts": DAY + "T11:00:02"},
    ]
    (h / "logs" / "bridge.log").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (h / "memory" / "memories.jsonl").write_text(json.dumps({"day": DAY, "note": "old", "at": 1}) + "\n")
    (h / "documents" / "Scratch").mkdir(parents=True)
    (h / "documents" / "Scratch" / "a.md").write_text("scratch idea")
    (h / "board.json").write_text(json.dumps({"lines": [{"t": "check the memo", "m": ""}]}))
    return h


def _snap(h: Path) -> dict:
    return {str(p.relative_to(h)): p.read_bytes() for p in sorted(h.rglob("*")) if p.is_file() and "memory/dream" not in str(p)}


def test_digest_skips_office_and_document_spans(tmp_path):
    h = _home(tmp_path)
    text, st = dream.digest(h, DAY)
    assert "Pacific Palms" in text and "see you tomorrow" in text and "scratch idea" in text and "check the memo" in text
    assert "SECRET" not in text and "[office" not in text
    assert st["skipped_office_or_doc"] == 3


def test_digest_is_bounded(tmp_path):
    h = _home(tmp_path)
    with (h / "logs" / "bridge.log").open("a") as f:
        for i in range(500):
            f.write(json.dumps({"event": "session_utt", "text": "long line number %d " % i + "x" * 200, "ts": DAY + "T12:00:00"}) + "\n")
    text, _ = dream.digest(h, DAY, limit=3000)
    assert len(text) <= 3000


def test_report_mode_writes_only_the_dream_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DREAM", "report")
    h = _home(tmp_path)
    before = _snap(h)
    r = dream.run_night(h, DAY, ask=lambda s, u: GOOD)
    assert r["ok"]
    assert _snap(h) == before                      # memories, board, scratch, to-do: all untouched
    d = h / "memory" / "dream" / DAY
    assert {p.name for p in d.iterdir()} == {"summary.md", "keep.jsonl", "drop.jsonl", "proposals.jsonl", "three-day.md", "run.json"}
    assert json.loads((d / "keep.jsonl").read_text().splitlines()[0])["why"]
    assert json.loads((d / "run.json").read_text())["counts"]["keep"] == 1


def test_dry_writes_nothing(tmp_path):
    h = _home(tmp_path)
    r = dream.run_night(h, DAY, dry=True, ask=lambda s, u: GOOD)
    assert r["ok"] and r["answer"]["keep"] and not (h / "memory" / "dream").exists()


def test_bad_answer_is_one_logged_failure(tmp_path):
    h = _home(tmp_path)
    before = _snap(h)
    for bad in ("not json", "{}", json.dumps({"summary": "long enough summary here", "proposals": [{"target": "x", "change": "y"}]})):
        r = dream.run_night(h, DAY, ask=lambda s, u, b=bad: b)
        assert not r["ok"] and r["why"].startswith("failed")
    assert _snap(h) == before
    assert set(p.name for p in (h / "memory" / "dream" / DAY).iterdir()) == {"run.json"}


def test_brain_down_is_a_failure_not_a_crash(tmp_path):
    h = _home(tmp_path)

    def boom(s, u):
        raise OSError("refused")
    assert not dream.run_night(h, DAY, ask=boom)["ok"]


def test_off_does_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DREAM", "off")
    h = _home(tmp_path)
    called = []
    dream.run_night(h, DAY, ask=lambda s, u: called.append(1) or GOOD)
    assert not called and not (h / "memory" / "dream").exists()


def test_quiet_day_asks_nothing(tmp_path):
    h = tmp_path / "h"
    (h / "logs").mkdir(parents=True)
    called = []
    r = dream.run_night(h, DAY, ask=lambda s, u: called.append(1) or GOOD)
    assert r["ok"] and not called


def test_three_day_roll(tmp_path):
    h = _home(tmp_path)
    for d, t in (("2026-12-14", "first day"), ("2026-12-15", "second day")):
        (h / "memory" / "dream" / d).mkdir(parents=True)
        (h / "memory" / "dream" / d / "summary.md").write_text("# %s\n\n%s\n" % (d, t))
    dream.run_night(h, DAY, ask=lambda s, u: GOOD)
    t3 = (h / "memory" / "dream" / DAY / "three-day.md").read_text()
    assert "first day" in t3 and "second day" in t3 and "Pacific Palms deal" in t3


def test_on_mode_keeps_proposes_archives_purges(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DREAM", "on")
    monkeypatch.delenv("CRISSA_HINDSIGHT_URL", raising=False)
    h = _home(tmp_path)
    todo = []
    r = dream.run_night(h, DAY, ask=lambda s, u: GOOD, todo_add=lambda t: todo.append(t) or "added: x")
    assert r["applied"]["kept"] == 1 and r["applied"]["proposals"] == 1 and todo[0].startswith("Proposal (soul)")
    assert r["applied"]["hindsight"]["retained"] == 0
    assert "Pacific Palms" in (h / "memory" / "memories.jsonl").read_text()
    d = h / "memory" / "dream" / DAY / "archive"
    assert (d / "Scratch" / "a.md").read_text() == "scratch idea" and "check the memo" in (d / "board.json").read_text()
    assert not (h / "documents" / "Scratch" / "a.md").exists() and json.loads((h / "board.json").read_text()) == {"lines": []}


def test_hindsight_shape(monkeypatch):
    seen = {}

    class R:
        def read(self, n=0):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=0):
        seen["url"], seen["body"] = req.full_url, json.loads(req.data)
        return R()
    monkeypatch.setattr(dream.urllib.request, "urlopen", fake)
    out = dream.retain_hindsight([{"note": "n", "why": "w"}], DAY, {"CRISSA_HINDSIGHT_URL": "http://h:1/"})
    assert out["retained"] == 1 and seen["url"] == "http://h:1/v1/default/banks/crissa/memories"
    assert seen["body"]["items"][0]["content"] == "n"


def test_quiet_gate(tmp_path):
    h = tmp_path / "h"
    (h / "logs").mkdir(parents=True)
    now = time.time()
    ts = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t))  # noqa: E731
    lg = h / "logs" / "bridge.log"
    lg.write_text(json.dumps({"event": "speak", "ts": ts(now - 20)}) + "\n")
    assert not dream.quiet(h, now)[0]
    lg.write_text(json.dumps({"event": "speak", "ts": ts(now - 900)}) + "\n" + json.dumps({"event": "heard", "ts": ts(now - 5)}) + "\n")
    assert dream.quiet(h, now)[0]
    (h / "privacy_mode.json").write_text(json.dumps({"mode": "office", "docs": ["/x/y.pdf"]}))
    assert not dream.quiet(h, now)[0]


def test_script_waits_then_runs_and_gives_up(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("zd", ROOT / "scripts" / "crissa-dream.py")
    zd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(zd)
    h = _home(tmp_path)
    monkeypatch.setattr(dream, "quiet", lambda home: (False, "busy"))
    naps = []
    assert zd.main(["--night", "--date", DAY, "--home", str(h), "--wait-min", "0"], sleep=naps.append) == 75
    seq = iter([(False, "busy"), (True, "quiet")])
    monkeypatch.setattr(dream, "quiet", lambda home: next(seq))
    monkeypatch.setattr(dream, "brain_ask", lambda home, s, u: GOOD)
    assert zd.main(["--night", "--date", DAY, "--home", str(h), "--wait-min", "5"], sleep=naps.append) == 0
    assert naps == [300] and (h / "memory" / "dream" / DAY / "summary.md").is_file()


def test_reorg_is_a_stub_off_by_default(tmp_path, monkeypatch):
    h = _home(tmp_path)
    assert dream.reorganise_stub(h, DAY) == {"reorg": "off"}
    monkeypatch.setenv("CRISSA_DREAM_REORG", "on")
    assert dream.reorganise_stub(h, DAY)["reorg"] == "stub"
    assert "contradict" in (h / "memory" / "dream" / DAY / "reorg-prompt.txt").read_text()


def test_units_ship():
    t = (ROOT / "config/dream/crissa-dream.timer").read_text()
    assert "02:30" in t and "Persistent=true" in t
    s = (ROOT / "config/dream/crissa-dream.service").read_text()
    assert "CRISSA_DREAM=report" in s and "Nice=19" in s and "crissa-dream.py --night" in s
