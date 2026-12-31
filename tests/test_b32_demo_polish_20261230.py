"""Build 32 Slice 14 (2026-12-30): four Take 1 live demo fixes.

1. Blackboard `#emptyMsg[hidden] { display: none; }` CSS rule.
2. Wake alias `"acrissa"` (measured 4/4 on owner's "Hey, Crissa" via Cohere Transcribe 2.0 nano) + barge tables.
3. Reader mode `display(what="document")` auto-populate `text` from `path` or recent `read_document`
   (behind `CRISSA_DISPLAY_DOC_AUTOTEXT`, User-only, full precall / secure-room re-gate, `_WOS` Reader bypass).
4. Cross-project `job_hold` / `job_facts` deal isolation + wrap-up closing line release
   (behind `EAR_BRIDGE_JOB_DEAL_ISOLATE`).
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import crissa_display  # noqa: E402
from crissa_bridge import (  # noqa: E402
    display_call,
    job_facts,
    job_hold,
    job_queue,
    local_docs,
    office_clean,
    privacy_calls,
    project_current,
    review_ledger,
    sheet_down,
    template_fill,
    tool_gate_call,
    wake,
)
from crissa_bridge import own_voice  # noqa: E402
from crissa_ear import self_echo  # noqa: E402


# ── Fix 1: Blackboard empty watermark CSS bug ───────────────────────────────────────────────────────────────

def test_blackboard_empty_msg_hidden_css():
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    m_base = re.search(r"#emptyMsg\s*\{[^}]*display\s*:\s*flex[^}]*\}", html, re.S)
    m_hidden = re.search(r"#emptyMsg\[hidden\]\s*\{\s*display\s*:\s*none\s*;?\s*\}", html)
    assert m_base is not None, "#emptyMsg flex rule missing"
    assert m_hidden is not None, "#emptyMsg[hidden] { display: none; } missing"
    assert m_hidden.start() > m_base.end(), "#emptyMsg[hidden] must follow #emptyMsg to win cascade"


# ── Fix 2: Wake alias "acrissa" and barge tables ────────────────────────────────────────────────────────────

def test_acrissa_wakes_and_barge_tables_updated():
    assert "acrissa" in wake.CRISSA_HEARD
    for text in ("Acrissa.", "Hey, Acrissa.", "Acrissa, show me the lease"):
        m = wake.wake_match(text)
        assert m["hit"] is True and m["profile"] == "crissa" and m["route"] == "direct", (text, m)
    assert wake.wake_match("Acrissa.")["residual"] == ""
    assert "show me the lease" in wake.wake_match("Acrissa, show me the lease")["residual"].lower()
    # Mention in mid-sentence must still NOT wake
    assert wake.wake_match("I told Acrissa about the meeting")["hit"] is False
    # Barge tables carry only measured acrissa (no unmeasured akrissa)
    assert "acrissa" in own_voice.BARGE_NAMES and "akrissa" not in own_voice.BARGE_NAMES
    assert "acrissa" in self_echo.BARGE_NAMES and "akrissa" not in self_echo.BARGE_NAMES
    # NOT_HER remains completely disjoint from CRISSA_HEARD
    assert not (set(wake.NOT_HER) & set(wake.CRISSA_HEARD))
    for w in wake.NOT_HER:
        assert wake.wake_match(f"{w.capitalize()}." )["hit"] is False, w


# ── Fix 3: display(what="document") auto-populate text from path or recent read_document ────────────────────

def _make_calls(name: str, args: dict) -> display_call.Calls:
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "call_0", "function": {"name": name, "arguments": json.dumps(args)}}])
    return c


def test_display_tool_schema_includes_optional_path():
    spec = crissa_display._tool_spec({})
    props = spec["function"]["parameters"]["properties"]
    assert "path" in props
    assert props["path"]["type"] == "string"
    assert "path" not in spec["function"]["parameters"]["required"]


def test_display_doc_autotext_from_path_for_user(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "Lantern Wharf"
    docs.mkdir(parents=True)
    letter = docs / "05_landlord_letter.txt"
    letter.write_text("Dear Tenant, please review the revised renewal rent schedule for Suite 400.\n", encoding="utf-8")
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(local_docs, "_is_user", lambda: True)
    monkeypatch.setattr(local_docs, "_allowed_roots", lambda: [tmp_path / "documents"])
    monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "1")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")
    monkeypatch.setenv("CRISSA_SECURE_ROOM_DOCS", "report")
    opened = []
    monkeypatch.setattr(privacy_calls, "note_open", lambda n, a: opened.append((n, dict(a or {}))))
    monkeypatch.setattr(office_clean, "note_open", lambda: opened.append(("office_open", {})))

    posted = []

    def fake_post(url, body):
        posted.append((url, body))
        return {"result": "shown: document, 1 lines"}

    calls = _make_calls("display", {
        "what": "document",
        "shape": "reader",
        "title": "Lantern Wharf Landlord Letter",
        "path": "Projects/Lantern Wharf/05_landlord_letter.txt",
    })
    ran = display_call._run(calls, "http://127.0.0.1:9999/v1/display-tool", post=fake_post)
    assert ran[0]["result"].startswith("shown")
    assert len(posted) == 1
    sent_args = posted[0][1]["arguments"]
    assert "revised renewal rent schedule" in sent_args["text"]
    assert not sent_args["text"].startswith("[Source:")
    assert sent_args["secure"] is True
    assert ("read_document", {"path": "Projects/Lantern Wharf/05_landlord_letter.txt"}) in opened
    assert ("office_open", {}) in opened
    assert any("05_landlord_letter.txt" in str(r.get("path") or "") for r in job_facts._READS)
    assert any("05_landlord_letter.txt" in str(e.get("path") or "") for e in review_ledger.EVENTS if e.get("kind") == "read")
    job_facts.clear()
    review_ledger.clear()


def test_display_doc_autotext_guest_blocked(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "Lantern Wharf"
    docs.mkdir(parents=True)
    (docs / "secret.txt").write_text("CONFIDENTIAL LEASE TERMS DO NOT LEAK.\n", encoding="utf-8")
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(local_docs, "_is_user", lambda: False)
    monkeypatch.setattr(local_docs, "_allowed_roots", lambda: [tmp_path / "documents"])
    monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "1")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")

    posted = []
    calls = _make_calls("display", {
        "what": "document",
        "shape": "reader",
        "title": "Secret",
        "path": "Projects/Lantern Wharf/secret.txt",
    })
    display_call._run(calls, "http://127.0.0.1:9999/v1/display-tool", post=lambda u, b: posted.append(b) or {"result": "error"})
    assert posted[0]["arguments"].get("text", "") == ""


def test_display_doc_autotext_from_recent_read_prefers_title_match(monkeypatch):
    job_facts.clear()
    now = time.time()
    monkeypatch.setattr(local_docs, "_is_user", lambda: True)
    monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "1")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")
    monkeypatch.setenv("CRISSA_SECURE_ROOM_DOCS", "report")
    with job_facts._LOCK:
        job_facts._READS.extend([
            {
                "key": ("Projects/Lantern Wharf/05_landlord_letter.txt", "", None, None, None, None),
                "path": "Projects/Lantern Wharf/05_landlord_letter.txt",
                "sheet": "",
                "ts": now - 20.0,
                "text": "[Source: 05_landlord_letter.txt]\nLantern Wharf renewal rent is $48 per square foot.",
            },
            {
                "key": ("Projects/Lantern Wharf/09_parking_addendum.txt", "", None, None, None, None),
                "path": "Projects/Lantern Wharf/09_parking_addendum.txt",
                "sheet": "",
                "ts": now - 5.0,
                "text": "[Source: 09_parking_addendum.txt]\nParking stalls include 12 reserved spaces.",
            },
        ])
    posted = []
    calls = _make_calls("display", {
        "what": "document",
        "shape": "reader",
        "title": "Lantern Wharf — Landlord's Letter",
    })
    display_call._run(calls, "http://127.0.0.1:9999/v1/display-tool", post=lambda u, b: posted.append(b) or {"result": "shown: document, 1 lines"})
    assert posted[0]["arguments"]["text"] == "Lantern Wharf renewal rent is $48 per square foot."
    assert posted[0]["arguments"]["secure"] is True
    job_facts.clear()


def test_display_doc_autotext_kill_switch_off(monkeypatch):
    job_facts.clear()
    monkeypatch.setattr(local_docs, "_is_user", lambda: True)
    monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "0")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")
    with job_facts._LOCK:
        job_facts._READS.append({
            "key": ("Projects/LW/a.txt", "", None, None, None, None),
            "path": "Projects/LW/a.txt",
            "sheet": "",
            "ts": time.time(),
            "text": "Should not be auto-populated when kill switch is off.",
        })
    posted = []
    calls = _make_calls("display", {"what": "document", "title": "A"})
    display_call._run(calls, "http://127.0.0.1:9999/v1/display-tool", post=lambda u, b: posted.append(b) or {"result": "error"})
    assert "text" not in posted[0]["arguments"]
    job_facts.clear()


def test_display_doc_autotext_respects_secure_room_regate(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "LW"
    docs.mkdir(parents=True)
    (docs / "memo.txt").write_text(
        "This is a private client memo sentence one. Here is private client memo sentence two. And sentence three here.",
        encoding="utf-8",
    )
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(local_docs, "_is_user", lambda: True)
    monkeypatch.setattr(local_docs, "_allowed_roots", lambda: [tmp_path / "documents"])
    monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "1")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")
    monkeypatch.setenv("CRISSA_SECURE_ROOM_DOCS", "1")
    monkeypatch.setattr(tool_gate_call, "_rules", lambda: {"secure_room": True, "fresh_face_exports": False})
    monkeypatch.setattr(tool_gate_call, "ROOM_SECURE", lambda: False)

    posted = []
    calls = _make_calls("display", {
        "what": "document",
        "shape": "reader",
        "title": "Client Memo",
        "path": "Projects/LW/memo.txt",
    })
    ran = display_call._run(calls, "http://127.0.0.1:9999/v1/display-tool", post=lambda u, b: posted.append(b) or {"result": "shown"})
    assert not posted, "non-Secure Office room must block auto-populated local document"
    assert ran[0].get("paused") is True
    assert "Secure" in ran[0]["result"]


def test_display_doc_autotext_short_doc_blocked_in_non_secure_office(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "LW"
    docs.mkdir(parents=True)
    # Every line is < 24 chars so tool_gate_call._chunks() produces zero chunks!
    (docs / "short.txt").write_text("Renewal rent: $48/sf.\nTerm: 5 years.\n", encoding="utf-8")
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(local_docs, "_is_user", lambda: True)
    monkeypatch.setattr(local_docs, "_allowed_roots", lambda: [tmp_path / "documents"])
    monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "1")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")
    monkeypatch.setenv("CRISSA_SECURE_ROOM_DOCS", "1")
    monkeypatch.setattr(tool_gate_call, "_rules", lambda: {"secure_room": True, "fresh_face_exports": False})
    monkeypatch.setattr(tool_gate_call, "ROOM_SECURE", lambda: False)

    posted = []
    calls = _make_calls("display", {
        "what": "document",
        "shape": "reader",
        "title": "Short Terms",
        "path": "Projects/LW/short.txt",
    })
    ran = display_call._run(calls, "http://127.0.0.1:9999/v1/display-tool", post=lambda u, b: posted.append(b) or {"result": "shown"})
    assert not posted, "short local doc (<24 char lines) must still be blocked in non-Secure Office room"
    assert ran[0].get("paused") is True
    assert "Secure" in ran[0]["result"]
    job_facts.clear()
    review_ledger.clear()


def test_display_doc_autotext_from_facts_respects_turn_fence(tmp_path, monkeypatch):
    from crissa_bridge import file_skill_call
    docs = tmp_path / "documents" / "Projects" / "LW"
    docs.mkdir(parents=True)
    priv = docs / "private.txt"
    priv.write_text("Private prior-turn document text that must not cross the turn fence.\n", encoding="utf-8")
    job_facts.clear()
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(local_docs, "_is_user", lambda: True)
    monkeypatch.setattr(local_docs, "_allowed_roots", lambda: [tmp_path / "documents"])
    monkeypatch.setattr(file_skill_call, "office", lambda: False)
    monkeypatch.setattr(file_skill_call, "is_own", lambda p: False)
    monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "1")
    monkeypatch.setenv("CRISSA_FILE_SKILL", "1")
    monkeypatch.setenv("CRISSA_FILE_SKILL_TURN_FENCE", "1")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")
    with job_facts._LOCK:
        job_facts._READS.append({
            "key": (str(priv), "", None, None, None, None),
            "path": str(priv),
            "sheet": "",
            "ts": time.time(),
            "text": "Private prior-turn document text that must not cross the turn fence.",
        })
    file_skill_call.new_turn()
    # Mark an outside call earlier in the turn so reading a private file is fenced
    assert file_skill_call.fence_check("web_search", {"query": "test"}, mark_turn=True) is None
    posted = []
    calls = _make_calls("display", {"what": "document", "shape": "reader", "title": "Private"})
    ran = display_call._run(calls, "http://127.0.0.1:9999/v1/display-tool", post=lambda u, b: posted.append(b) or {"result": "shown"})
    assert not posted, "prior-turn read in job_facts._READS must be blocked by turn fence after outside call"
    assert ran[0].get("paused") is True
    file_skill_call.new_turn()
    job_facts.clear()


def test_strip_header_and_pick_recent_read_edge_cases(monkeypatch):
    assert display_call._strip_source_header("[Source: only_header.txt]") == ""
    assert display_call._strip_source_header("[intake_note]\n[mline]\nActual body line.") == "Actual body line."
    # Title preference applies to same-round `out` reads too
    out = [
        {"name": "read_document", "args": json.dumps({"path": "Projects/LW/05_landlord_letter.txt"}), "result": "Landlord letter body."},
        {"name": "read_document", "args": json.dumps({"path": "Projects/LW/09_parking_addendum.txt"}), "result": "Parking body."},
    ]
    p, t, from_facts = display_call._pick_recent_read("Landlord Letter", out)
    assert p.endswith("05_landlord_letter.txt") and t == "Landlord letter body." and from_facts is False
    # Stale multi-deal job_facts._READS with zero title overlap returns empty instead of leaking unrelated deal
    job_facts.clear()
    now = time.time()
    with job_facts._LOCK:
        job_facts._READS.extend([
            {"key": ("a", "", None, None, None, None), "path": "Projects/Pacific Palms/om.txt", "sheet": "", "ts": now - 120.0, "text": "PP text."},
            {"key": ("b", "", None, None, None, None), "path": "Projects/Harbor/rent.txt", "sheet": "", "ts": now - 90.0, "text": "Harbor text."},
        ])
    p2, t2, _ = display_call._pick_recent_read("Completely Unrelated Title", [], now=now)
    assert p2 == "" and t2 == ""
    job_facts.clear()


def test_wos_armed_preserves_explicit_reader_shape(monkeypatch):
    display_call._WOS.update(armed=True, dead=False, new_job=False, sent=1)
    try:
        monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "1")
        assert display_call._work_display_result({"what": "document", "title": "Summary", "text": "hello"}) is not None
        assert display_call._work_display_result({"what": "document", "shape": "reader", "title": "Letter", "text": "hello"}) is None
        monkeypatch.setenv("CRISSA_DISPLAY_DOC_AUTOTEXT", "0")
        assert display_call._work_display_result({"what": "document", "shape": "reader", "title": "Letter", "text": "hello"}) is not None
    finally:
        display_call._WOS.update(armed=False, dead=False, new_job=False, sent=0)


# ── Fix 4: Isolate stale job_hold / job_facts on project switch + wrap-up closing ───────────────────────────

@pytest.fixture()
def isolated_projects(tmp_path, monkeypatch):
    pp = tmp_path / "documents" / "Projects" / "Pacific Palms"
    lw = tmp_path / "documents" / "Projects" / "Lantern Wharf lease review"
    out = tmp_path / "outputs"
    pp.mkdir(parents=True)
    lw.mkdir(parents=True)
    out.mkdir()
    (pp / "02_t12.xlsx").write_bytes(b"x")
    (lw / "05_landlord_letter.txt").write_text("Lantern Wharf renewal terms.\n", encoding="utf-8")
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(template_fill, "HOME", str(tmp_path), raising=False)
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    monkeypatch.setenv("EAR_BRIDGE_JOB_DEAL_ISOLATE", "1")
    monkeypatch.setattr(job_queue, "_all", lambda: [])
    review_ledger.clear()
    job_hold.reset()
    yield tmp_path, pp, lw, out
    review_ledger.clear()
    job_hold.reset()


def test_project_switch_prunes_stale_job_hold_and_facts(isolated_projects):
    _tmp, pp, _lw, out = isolated_projects
    # Sidecar for Pacific Palms
    (out / "pp-DRAFT.xlsx").write_bytes(b"x")
    (out / "pp-DRAFT.review.json").write_text(json.dumps({
        "template": "underwriting-summary.xlsx",
        "output": "pp-DRAFT.xlsx",
        "status": "DRAFT",
        "made_at": time.time(),
        "reviews": 1,
        "last_flags": ["OPEN: occupancy"],
        "deals": [review_ledger.deal_key(str(pp / "02_t12.xlsx"))],
    }))
    pp_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Pacific Palms/02_t12.xlsx"}),
        "result": "[02_t12.xlsx]\nPacific Palms NOI: 552,800",
    }
    review_ledger.note_read({"path": "Projects/Pacific Palms/02_t12.xlsx"}, pp_read["result"])
    review_ledger.note_calc({"action": "mortgage", "principal": 6240000}, "Pacific Palms ADS: $461,049")
    job_hold.note_ran([pp_read], is_user=True)
    job_hold.note_fill({"written": True, "output": "pp-DRAFT.xlsx", "filled": 10, "missing": [], "fields": []})
    assert "Pacific Palms" in job_facts.block()
    assert "pp-DRAFT.xlsx" in job_facts.block()
    assert "461,049" in job_facts.block()

    # Now switch to Lantern Wharf by reading a document in that folder
    lw_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Lantern Wharf lease review/05_landlord_letter.txt"}),
        "result": "[05_landlord_letter.txt]\nLantern Wharf renewal rent: $48 psf",
    }
    review_ledger.note_read({"path": "Projects/Lantern Wharf lease review/05_landlord_letter.txt"}, lw_read["result"])
    job_hold.note_ran([lw_read], is_user=True)
    rec = job_hold.record_note(is_user=True)
    blk = job_facts.block()
    assert "Lantern Wharf" in rec and "Pacific Palms" not in rec
    assert job_hold._REC["fill"] is None and job_hold._REC["review"] is None
    assert "Lantern Wharf renewal rent" in blk
    assert "Pacific Palms" not in blk
    assert "pp-DRAFT.xlsx" not in blk
    assert "461,049" not in blk


def test_project_switch_respects_running_background_job(isolated_projects, monkeypatch):
    _tmp, pp, _lw, _out = isolated_projects
    pp_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Pacific Palms/02_t12.xlsx"}),
        "result": "Pacific Palms NOI: 552,800",
    }
    job_hold.note_ran([pp_read], is_user=True)
    monkeypatch.setattr(job_queue, "_all", lambda: [
        {"state": "running", "args": {"sources": ["Projects/Pacific Palms/02_t12.xlsx"]}},
    ])
    assert job_hold.switch_deal("Projects/Lantern Wharf lease review") is False
    assert len(job_hold._REC["items"]) == 1


def test_project_switch_kill_switch_off_keeps_prior_deal(isolated_projects, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_DEAL_ISOLATE", "0")
    pp_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Pacific Palms/02_t12.xlsx"}),
        "result": "Pacific Palms NOI: 552,800",
    }
    lw_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Lantern Wharf lease review/05_landlord_letter.txt"}),
        "result": "Lantern Wharf renewal rent: $48 psf",
    }
    job_hold.note_ran([pp_read], is_user=True)
    job_hold.note_ran([lw_read], is_user=True)
    assert len(job_hold._REC["items"]) == 2


def test_multi_deal_same_round_is_not_pruned(isolated_projects):
    pp_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Pacific Palms/02_t12.xlsx"}),
        "result": "Pacific Palms NOI: 552,800",
    }
    lw_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Lantern Wharf lease review/05_landlord_letter.txt"}),
        "result": "Lantern Wharf renewal rent: $48 psf",
    }
    job_hold.note_ran([pp_read, lw_read], is_user=True)
    assert len(job_hold._REC["items"]) == 2


def test_wrap_up_line_matches_closing_phrases():
    for yes in ("Thanks, Crissa. That's all.", "Thanks, Chrissa. If that's all.", "All done.", "We're done.", "That'll do."):
        assert sheet_down.wrap_up_line(yes) is True, yes
    for no in (
        "Thanks.",
        "Thanks, can you check Pacific Palms?",
        "That's good, keep going.",
        "That's all for now, wait, check the rent again",
        "All done, actually hold on.",
        "",
    ):
        assert sheet_down.wrap_up_line(no) is False, no


def test_set_current_switches_job_hold_deal_and_prunes_ledger(isolated_projects, monkeypatch):
    _tmp, pp, _lw, out = isolated_projects
    monkeypatch.setattr(project_current, "path", lambda: _tmp / "project-current.json")
    (out / "pp-DRAFT.xlsx").write_bytes(b"x")
    (out / "pp-DRAFT.review.json").write_text(json.dumps({
        "template": "underwriting-summary.xlsx",
        "output": "pp-DRAFT.xlsx",
        "status": "DRAFT",
        "made_at": time.time(),
        "reviews": 1,
        "last_flags": ["OPEN: occupancy"],
        "deals": [review_ledger.deal_key(str(pp / "02_t12.xlsx"))],
    }))
    pp_read = {
        "name": "read_document",
        "args": json.dumps({"path": "Projects/Pacific Palms/02_t12.xlsx"}),
        "result": "Pacific Palms NOI: 552,800",
    }
    review_ledger.note_read({"path": "Projects/Pacific Palms/02_t12.xlsx"}, pp_read["result"])
    review_ledger.note_calc({"action": "percent"}, "Pacific Palms 15% = 30")
    review_ledger.declare_deals([review_ledger.deal_key(str(pp / "02_t12.xlsx"))])
    job_hold.note_ran([pp_read], is_user=True)
    assert len(job_hold._REC["items"]) == 1
    # Even when prev == "" (no prior current project), switching to Lantern Wharf prunes prior Projects/Pacific Palms state!
    project_current.set_current("Lantern Wharf lease review")
    assert job_hold._REC["items"] == []
    assert job_facts._READS == []
    assert review_ledger.EVENTS == []
    assert review_ledger._DECLARED == []
    assert job_facts.block() == ""
