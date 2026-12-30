"""12-26 (build 31, S79). Why a document reader dumps the template's whole field list as 'not found' beside real facts
(ns2B1-lease-1 job-3: 16 checked facts and all 42 lines 'not found'; the fill after it wrote 15 Not stated rows where the first wrote 1):
the chain kept COUNTS only, so the reply could not be read afterwards. Invented text only; a stand-in reader, no brain, no port.

WHAT THIS PINS
  - the code never makes a not-found line itself: a reply with no not_found list, or one cut at the token limit, leaves the list EMPTY;
    every line of the list is a line the reader wrote (the field names are in its brief; a reader that copies them is the only way in);
  - CRISSA_READER_REPLY_KEPT (code default 0): per reader part, in the job's own record: the finish reason, the reply's length, whether
    it parsed whole / was salvaged / was unusable, the counts found / not found, and `all_fields_not_found_beside_facts`; the reply's
    text only under the Office rule (a length mark while Office holds a document open, text otherwise, only in <job>.chain.json, which
    job_queue.clear removes with the record at an Office close);
  - the reader's asks are the base's to the character, switch 0 or 1;
  - the next job's failing test (xfail strict): a not-found line for a field the same reader holds a fact for."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_helpers_20261216 import docs, _reply  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, job_queue, office_clean  # noqa: E402

FIELDS = ["Purchase price: Finding", "Occupancy: Finding", "Seller: Finding"]
GOOD = [{"fact": "Purchase price", "figure": "$9,600,000", "place": "line 2", "quote": "Purchase price: $9,600,000"},
        {"fact": "Occupancy", "figure": "94.5%", "place": "line 4", "quote": "Occupancy: 94.5% as of November 2026"}]
# the sha256 of the two messages the reader sends for memo.txt with FIELDS, as the base commit 78b7383ed builds them
BASE_ASK_SHA = "289ef4f0f7e9eb56529a713c5d686b53341e248e699874caa8a02886326d77df"


def _run(ask, **kw):
    return helpers_call.run_helper("price and occupancy", "memo.txt", tools=("read_document",), roots=kw.pop("roots"), ask=ask,
                                   user=True, asked=kw.pop("asked", FIELDS), **kw)


# ------------------------------------------------------------------ the code does not make a not-found line
def test_a_reply_with_no_not_found_list_leaves_the_list_empty(docs):
    r = _run(lambda m: json.dumps({"facts": GOOD}), roots=[docs])
    assert r["not_found"] == [] and r["not_found_all"] == [] and len(r["facts"]) == 2


def test_a_reply_cut_at_the_token_limit_leaves_the_list_empty_not_full(docs):
    cut = '{"facts": [' + json.dumps(GOOD[0]) + ", " + json.dumps(GOOD[1]) + ', {"fact": "Seller", "fig'
    r = _run(lambda m: cut, roots=[docs])
    assert r["cut"] is True and len(r["facts"]) == 2 and r["not_found"] == [] and r["not_found_all"] == []


def test_every_line_of_the_list_is_a_line_the_reader_wrote(docs):
    r = _run(lambda m: _reply(GOOD, not_found=["Seller: Finding", "Something else"]), roots=[docs])
    assert r["not_found_all"] == ["Seller: Finding", "Something else"]


# ------------------------------------------------------------------ the switch and the record
def test_the_switch_defaults_to_off_and_reads_one_and_zero():
    assert helpers_call.reply_kept_on({}) is False
    assert helpers_call.reply_kept_on({"CRISSA_READER_REPLY_KEPT": "1"}) is True
    assert helpers_call.reply_kept_on({"CRISSA_READER_REPLY_KEPT": "0"}) is False
    assert helpers_call.reply_kept_on({"CRISSA_READER_REPLY_KEPT": "text"}) is True
    assert [helpers_call.reply_kept_mode({"CRISSA_READER_REPLY_KEPT": v}) for v in ("0", "1", "text", "TEXT", "bogus", "")] == ["0", "1", "text", "text", "0", "0"]
    assert helpers_call.reply_kept_mode({}) == "0"


def test_off_the_result_has_no_new_key(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "0")
    r = _run(lambda m: _reply(GOOD), roots=[docs])
    assert not ({"reply_record", "reply_text", "all_fields_not_found_beside_facts"} & set(r))


def test_on_each_part_has_its_record(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "text")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    rep = _reply(GOOD, not_found=["Seller: Finding"])
    r = _run(lambda m: rep, roots=[docs])
    (rec,) = r["reply_record"]
    assert rec == {"part": 1, "of": 1, "finish": "", "reply_chars": len(rep), "parsed": "whole", "facts_in_reply": 2, "facts_kept": 2,
                   "not_found": 1, "fields_not_found": 1, "fields_asked": 3, "all_fields_not_found_beside_facts": False}
    assert r["all_fields_not_found_beside_facts"] is False and r["reply_text"] == [rep]


def test_the_flag_is_true_when_every_field_is_listed_beside_facts(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    r = _run(lambda m: _reply(GOOD, not_found=FIELDS), roots=[docs])
    assert r["reply_record"][0]["all_fields_not_found_beside_facts"] is True and r["all_fields_not_found_beside_facts"] is True
    assert "reply_text" not in r                                         # at 1: shape only


def test_every_field_listed_with_no_fact_is_not_the_flag(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    r = _run(lambda m: _reply([], not_found=FIELDS), roots=[docs])
    assert r["all_fields_not_found_beside_facts"] is False and r["reply_record"][0]["fields_not_found"] == 3


def test_a_salvaged_and_an_unusable_reply_are_told_apart(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    r = _run(lambda m: '{"facts": [' + json.dumps(GOOD[0]) + ', {"fact": "Occ', roots=[docs])
    assert r["reply_record"][0]["parsed"] == "salvaged"
    r = _run(lambda m: "I could not read it.", roots=[docs])
    assert r["reply_record"][0]["parsed"] == "none" and r["reply_record"][0]["facts_in_reply"] == 0


def test_the_finish_reason_is_read_from_the_brain_reply(docs, monkeypatch):
    import io
    import urllib.request
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    monkeypatch.setattr(helpers_call, "brain_endpoint", lambda: ("http://127.0.0.1:1/v1/chat/completions", "m"))
    body = json.dumps({"choices": [{"message": {"content": _reply(GOOD)}, "finish_reason": "length"}]}).encode()
    seen = []

    class _R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: seen.append(req.data) or _R(body))
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS, gate=None)
    assert r["reply_record"][0]["finish"] == "length" and len(seen) == 1


def test_at_one_no_reply_text_exists_in_the_result_the_chain_file_or_the_home(docs, monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    monkeypatch.setattr(job_chain, "HOME", str(tmp_path / "home"))
    r = _run(lambda m: _reply(GOOD, not_found=["Seller: Finding"]), roots=[docs])
    assert "reply_text" not in r and r["reply_record"]
    job_chain.save_facts("job-8", [r])
    raw = (tmp_path / "home" / "jobs" / "job-8.chain.json").read_text(encoding="utf-8")
    assert "reply_text" not in raw and "reply_record" in raw
    assert all("reply_text" not in p.read_text(encoding="utf-8", errors="replace") for p in (tmp_path / "home").rglob("*") if p.is_file())


# ------------------------------------------------------------------ the Office rule
def test_in_office_the_text_is_a_length_mark(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "text")
    monkeypatch.setattr(office_clean, "active", lambda **k: True)
    rep = _reply(GOOD, not_found=["Seller: Finding"])
    r = _run(lambda m: rep, roots=[docs])
    assert r["reply_text"] == ["[office: %d chars]" % len(rep)]
    assert "Purchase price" not in json.dumps(r["reply_text"])
    assert r["reply_record"][0]["reply_chars"] == len(rep)             # shape stays


def test_the_text_rests_only_in_the_job_side_file_and_goes_with_the_record(docs, monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "text")
    monkeypatch.setattr(office_clean, "active", lambda **k: False)
    monkeypatch.setattr(job_chain, "HOME", str(tmp_path / "home"))
    monkeypatch.setattr(job_queue, "HOME", str(tmp_path / "home"))
    r = _run(lambda m: _reply(GOOD), roots=[docs])
    (tmp_path / "home" / "jobs").mkdir(parents=True)
    (tmp_path / "home" / "jobs" / "job-9.json").write_text("{}", encoding="utf-8")
    job_chain.save_facts("job-9", [r])
    side = tmp_path / "home" / "jobs" / "job-9.chain.json"
    saved = json.loads(side.read_text(encoding="utf-8"))["docs"][0]
    assert saved["reply_text"] == r["reply_text"] and saved["reply_record"] == r["reply_record"]
    assert oct(side.stat().st_mode & 0o777) == "0o600"
    others = [p.name for p in (tmp_path / "home").rglob("*") if p.is_file() and p.name != "job-9.json" and p != side]
    assert others == []                                                  # no other file anywhere carries it
    job_queue._unlink("job-9")
    assert not side.exists()                                             # an Office close removes it with the record


def test_off_save_facts_is_what_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(job_chain, "HOME", str(tmp_path / "home"))
    job_chain.save_facts("job-1", [{"file": "a.txt", "facts": [], "not_found": ["x"]}])
    d = json.loads((tmp_path / "home" / "jobs" / "job-1.chain.json").read_text(encoding="utf-8"))["docs"][0]
    assert "reply_text" not in d and "reply_record" not in d


# ------------------------------------------------------------------ nothing the reader is asked changes
@pytest.mark.parametrize("on", ["0", "1"])
def test_the_reader_asks_are_the_base_to_the_character(docs, monkeypatch, on):
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", on)
    msgs = []
    _run(lambda m: msgs.append(m) or _reply(GOOD), roots=[docs])
    assert hashlib.sha256(json.dumps(msgs, sort_keys=True).encode()).hexdigest() == BASE_ASK_SHA


def test_the_body_sent_to_the_brain_is_unchanged(docs, monkeypatch):
    import io
    import urllib.request
    monkeypatch.setattr(helpers_call, "brain_endpoint", lambda: ("http://127.0.0.1:1/v1/chat/completions", "m"))
    bodies = {}
    for on in ("0", "1"):
        monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", on)
        b = json.dumps({"choices": [{"message": {"content": _reply(GOOD)}, "finish_reason": "stop"}]}).encode()

        class _R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0, _b=b: (bodies.setdefault(on, req.data) if b'"chat_template_kwargs"' in (req.data or b"") else 0, _R(_b))[1])
        helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS, gate=None)
    assert bodies["0"] == bodies["1"] and json.loads(bodies["0"]).keys() == {"model", "messages", "temperature", "max_tokens", "chat_template_kwargs"}


# ------------------------------------------------------------------ the next job's failing test
@pytest.mark.xfail(strict=True, reason="S79 finding (next job, the foreman rules): helpers_call.py line ~1370 removes a not-found line only when it "
                   "equals a FACT's one-line text, never a template field's label, so a reader that holds a fact for a field and also lists the "
                   "field as not found keeps both")
def test_a_field_the_reader_holds_a_fact_for_is_not_also_not_found(docs):
    facts = [dict(GOOD[0], fact="Purchase price: Finding - $9,600,000")]
    r = _run(lambda m: _reply(facts, not_found=["Purchase price: Finding"]), roots=[docs])
    assert r["facts"] and "Purchase price: Finding" not in r["not_found_all"]
