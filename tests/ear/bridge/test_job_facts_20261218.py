"""b30 12-18 demo grounding: while a document job is open, the facts of it ride every turn, built by code from what the tools returned."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

import pytest  # noqa: E402

from crissa_bridge import job_facts, job_hold, local_docs, review_ledger, template_fill  # noqa: E402

READ = {"name": "read_document", "args": json.dumps({"path": "Projects/Deal One/02_t12.xlsx"}),
        "result": "[02_t12.xlsx]\nEffective gross income: 820,800\nOperating expenses: 268,000\nNet operating income: 552,800"}
READ2 = {"name": "read_document", "args": json.dumps({"path": "Projects/Deal One/03_terms.pdf"}),
         "result": "Loan: $6,240,000 at 6.25% fixed, 30 year amortization\nMinimum DSCR covenant 1.20x"}


@pytest.fixture()
def home(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "Deal One"
    docs.mkdir(parents=True)
    (docs / "template_summary.xlsx").write_bytes(b"x")
    (docs / "02_t12.xlsx").write_bytes(b"x")
    out = tmp_path / "outputs"
    out.mkdir()
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(template_fill, "HOME", str(tmp_path), raising=False)
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    monkeypatch.delenv("CRISSA_JOB_FACTS", raising=False)
    review_ledger.clear()
    job_facts.clear()
    yield tmp_path
    review_ledger.clear()
    job_facts.clear()


def _read(ran):
    review_ledger.note_read(json.loads(ran["args"]), ran["result"])
    job_hold.note_ran([ran], is_user=True)


def test_nothing_without_a_job(home):
    assert job_facts.block() == ""
    review_ledger.note_calc({"action": "percent"}, "15% of 200 = 30")
    assert job_facts.block() == ""                      # a lone calculation in ordinary chat is not a document job


def test_reads_and_calcs_and_template_not_started(home):
    _read(READ)
    review_ledger.note_calc({"action": "mortgage", "principal": 6240000}, "Annual Debt Service: $461,049.04")
    b = job_facts.block()
    assert "Net operating income: 552,800" in b                       # the text as the tool returned it
    assert "mortgage(principal=6240000) -> Annual Debt Service: $461,049.04" in b
    assert "template summary: not started" in b                       # a template nothing was filled from
    assert "NOT" not in b.split("DELIVERABLES")[0]


def _sidecar(home, name, **kw):
    rec = {"template": "template_summary.xlsx", "output": name, "status": "DRAFT", "made_at": time.time(), "reviews": 0,
           "deals": [d for d in (review_ledger.snapshot().get("deals") or []) if d] or ["Projects/Deal One"]}   # the ledger's own key for the deal read (one file = one deal, by its resolved place)
    rec.update(kw)
    (home / "outputs" / name).write_bytes(b"x")
    (home / "outputs" / (name.rsplit(".", 1)[0] + ".review.json")).write_text(json.dumps(rec))


def test_deliverable_states_come_from_the_records(home):
    _read(READ)
    _sidecar(home, "summary-DRAFT.xlsx")
    assert "DRAFT written (summary-DRAFT.xlsx); the check has not run yet, so it is NOT checked" in job_facts.block()
    _sidecar(home, "summary-DRAFT.xlsx", reviews=1, last_flags=["MISMATCH: rentable_sqft = 21,600 under a different label", "NOT TRACED: dscr has $459 inside its text"])
    b = job_facts.block()
    assert "NOT checked: the check held it with 2 flags (MISMATCH: rentable_sqft" in b and "NOT TRACED: dscr" in b
    _sidecar(home, "summary-DRAFT.xlsx", reviews=1, last_flags=[])
    (home / "outputs" / "summary-CHECKED.xlsx").write_bytes(b"x")
    b = job_facts.block()
    assert "CHECKED copy written (summary-CHECKED.xlsx)" in b and "NOT checked" not in b


def test_flags_degrade_to_the_count_when_no_reasons(home):
    _read(READ)
    _sidecar(home, "summary-DRAFT.xlsx", reviews=1)
    assert "the check held it with 0 flags" in job_facts.block() or "summary-DRAFT.review.json" in job_facts.block()


def test_budget_cuts_then_drops_older_reads_and_says_so(home, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_FACTS_TOKENS", "700")
    _read(dict(READ, result="old figures " + "x" * 3000))
    time.sleep(0.01)
    _read(dict(READ2, args=json.dumps({"path": "Projects/Deal One/04_mid.pdf"}), result="mid figures " + "y" * 3000))
    time.sleep(0.01)
    _read(READ2)
    b = job_facts.block()
    assert len(b) <= 700 * 4 + 400
    assert "Minimum DSCR covenant" in b                                  # the newest read is whole
    assert "(cut here" in b                                              # the next is cut, and says so
    assert "TEXT NOT CARRIED" in b and "02_t12.xlsx" in b                # the oldest is named, its text dropped
    assert job_facts.LAST["dropped"] == ["02_t12.xlsx"] and job_facts.LAST["tokens"] <= 800


def test_switch_off_and_clear(home, monkeypatch):
    _read(READ)
    assert job_facts.block()
    monkeypatch.setenv("CRISSA_JOB_FACTS", "0")
    assert job_facts.block() == ""
    monkeypatch.delenv("CRISSA_JOB_FACTS")
    job_hold.clear("privacy_close")                                     # an Office close, a session's end, a stop
    assert job_facts.block() == ""
    _read(READ)
    job_hold.clear("session_end")
    assert job_facts.block() == ""


def test_a_refused_or_list_read_is_not_kept(home):
    job_hold.note_ran([dict(READ, result="Refused: outside the folders")], is_user=True)
    job_hold.note_ran([{"name": "read_document", "args": json.dumps({"path": "a/b.pdf", "list_only": True}), "result": "pages: 3"}], is_user=True)
    assert job_facts._READS == []
    job_hold.note_ran([READ], is_user=False)                             # not the identified User
    assert job_facts._READS == []


def test_the_bridge_puts_the_block_in_the_system_text_and_logs_size_only():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text()
    i = src.index("job_facts.block()")
    seg = src[i - 400:i + 500]
    assert 'payload["messages"][-1]["content"]' in seg and 'job_facts.turn_wrap(_jf)' in seg and 'payload["messages"][0]["content"] += _jf' in seg
    assert '"chars": len(_jf)' in seg and "_jf[" not in seg and '"text"' not in seg   # the log carries the size, never the text


def test_office_log_keeps_the_event_shape_not_text(home, monkeypatch):
    from crissa_bridge import office_clean
    ev = office_clean.redact({"event": "job_facts", "chars": 4100, "n": 3, "count": 1})
    assert ev == {"event": "job_facts", "chars": 4100, "n": 3, "count": 1}


def test_the_block_rides_next_to_the_ask_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_JOB_FACTS_SLOT", raising=False)
    assert job_facts.slot() == "turn"                                    # measured 12-18: 0 of 8 false claims here, 5 of 8 at the end of the system text
    monkeypatch.setenv("CRISSA_JOB_FACTS_SLOT", "system")
    assert job_facts.slot() == "system"
    assert "not words the User said" in job_facts.turn_wrap(" x")


def test_office_with_a_document_open_writes_no_request_dump_and_a_close_clears_the_store(home, monkeypatch, tmp_path):
    from crissa_bridge import ear_bridge as eb, office_clean, privacy_calls
    dump = tmp_path / "dump"
    dump.mkdir()
    monkeypatch.setenv("EAR_BRIDGE_DEBUG_DUMP_DIR", str(dump))
    monkeypatch.setattr(eb, "_stream_chat_text_raw", lambda url, payload, **kw: "ok")
    monkeypatch.setattr(privacy_calls, "on", lambda *a, **k: True)
    _read(READ)
    payload = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "q\n\n" + job_facts.turn_wrap(job_facts.block())}]}
    monkeypatch.setattr(office_clean, "active", lambda *a, **k: True)           # Office, a document open
    assert eb._stream_chat_text_dumped("http://x/v1", payload) == "ok"
    assert list(dump.iterdir()) == []                                          # the prompt (with the block) is not written anywhere
    monkeypatch.setattr(office_clean, "active", lambda *a, **k: False)         # Home: the dump is the developer's own switch, as before
    eb._stream_chat_text_dumped("http://x/v1", payload)
    assert len(list(dump.iterdir())) == 1
    job_hold.clear("privacy_close")                                            # what the bridge's Office close calls
    assert job_facts.block() == "" and job_facts._READS == []
