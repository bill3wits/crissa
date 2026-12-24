"""b30: the dream digest takes spoken lines from the owner only (plus typed turns)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import dream  # noqa: E402

DAY = "2026-12-16"


def _home(tmp: Path) -> Path:
    h = tmp / "home"
    (h / "logs").mkdir(parents=True)
    (h / "memory").mkdir()
    (h / "user.json").write_text(json.dumps({"person_id": "Ann"}))
    rows = [
        {"event": "session_utt", "text": "OWNERLINE please run the memo.", "pid": "ann", "ts": DAY + "T09:00:00"},
        {"event": "session_utt", "text": "NULLPIDLINE tv chatter here.", "pid": None, "ts": DAY + "T09:01:00"},
        {"event": "session_utt", "text": "OTHERPIDLINE someone else talking.", "pid": "joe", "ts": DAY + "T09:02:00"},
        {"event": "session_utt", "text": "TYPEDLINE typed by the owner.", "typed": True, "ts": DAY + "T09:03:00"},
    ]
    (h / "logs" / "bridge.log").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return h


def test_owner_kept_others_dropped(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_DREAM_OWNER_ONLY", raising=False)
    got = dream.log_rows(_home(tmp_path), DAY)
    joined = " | ".join(got["asked"])
    assert "OWNERLINE" in joined
    assert "NULLPIDLINE" not in joined       # pid null dropped
    assert "OTHERPIDLINE" not in joined      # another pid dropped
    assert "TYPEDLINE" in joined             # typed kept
    assert got["skipped"] == 2


def test_switch_zero_keeps_all(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DREAM_OWNER_ONLY", "0")
    joined = " | ".join(dream.log_rows(_home(tmp_path), DAY)["asked"])
    for k in ("OWNERLINE", "NULLPIDLINE", "OTHERPIDLINE", "TYPEDLINE"):
        assert k in joined


def test_no_owner_named_filters_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_DREAM_OWNER_ONLY", raising=False)
    h = _home(tmp_path)
    (h / "user.json").unlink()
    assert "NULLPIDLINE" in " | ".join(dream.log_rows(h, DAY)["asked"])


def test_visitor_exchange_dropped_whole(tmp_path, monkeypatch):
    """A visitor's line, her reply to it and the tools of that turn go together; the owner's turn after it is kept."""
    monkeypatch.delenv("CRISSA_DREAM_OWNER_ONLY", raising=False)
    h = tmp_path / "home"
    (h / "logs").mkdir(parents=True)
    (h / "memory").mkdir()
    (h / "user.json").write_text(json.dumps({"person_id": "Ann"}))
    rows = [
        {"event": "session_utt", "text": "OWNERQ first question", "pid": "ann", "ts": DAY + "T09:00:00"},
        {"event": "reply", "reply": "OWNERA first answer", "ts": DAY + "T09:00:05"},
        {"event": "session_utt", "text": "VISITORQ secret thing", "pid": "joe", "ts": DAY + "T09:01:00"},
        {"event": "own_tool", "name": "remember", "result": "VISITORMEM kept note", "ts": DAY + "T09:01:02"},
        {"event": "own_tool", "name": "web_read", "result": "VISITORTOOL page", "ts": DAY + "T09:01:03"},
        {"event": "reply", "reply": "VISITORA you said secret thing", "ts": DAY + "T09:01:05"},
        {"event": "session_utt", "text": "NULLQ tv chatter", "pid": None, "ts": DAY + "T09:02:00"},
        {"event": "reply", "reply": "NULLA answer to tv", "ts": DAY + "T09:02:05"},
        {"event": "session_utt", "text": "OWNERQ2 second question", "pid": "ann", "ts": DAY + "T09:03:00"},
        {"event": "reply", "reply": "OWNERA2 second answer", "ts": DAY + "T09:03:05"},
    ]
    (h / "logs" / "bridge.log").write_text("".join(json.dumps(r) + "\n" for r in rows))
    got = dream.log_rows(h, DAY)
    every = json.dumps(got)
    for k in ("VISITOR", "NULL"):
        assert k not in every
    for k in ("OWNERQ ", "OWNERA ", "OWNERQ2", "OWNERA2"):
        assert k in every
    monkeypatch.setenv("CRISSA_DREAM_OWNER_ONLY", "0")
    assert "VISITORA" in json.dumps(dream.log_rows(h, DAY))
