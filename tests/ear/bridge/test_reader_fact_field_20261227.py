"""12-27 (build 31, S82). A reader copies the brief's list of labels: with the reply kept as text, 11 of 84 readers listed every template field as
not found (9 are word-for-word copies of the brief's own sentence 'a field this document does not state goes in not_found: <all the labels>').
CRISSA_READER_FACT_FIELD (code default 0, ships 0; brain-facing: six rehearsals before any 1). At 1 the reader answers by a closed schema:
each fact carries `field` = an enum of the job's labels + "none"; not_found is an array of the same enum; the brief no longer carries the labels
in a copy-ready sentence (one plain list, said once). The kit drops from not_found a label a kept fact is tagged with (the enum key, no word
match), and says so in the reader's record. Invented text only; a stand-in reader, no brain, no port.

WHAT THIS PINS
  - 0 = the base to the character (the S79 hash), request body and brief;
  - 1: the schema, the one new brief sentence, the tie by the enum key only, the record, a cut reply that still salvages its facts with their
    field, and everything downstream (readers_of, the fill's facts text) reading the same stored shape."""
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
from crissa_bridge import helpers_call, job_chain  # noqa: E402

ENV = "CRISSA_READER_FACT_FIELD"
FIELDS = ["Purchase price: Finding", "Occupancy: Finding", "Seller: Finding"]
BASE_ASK_SHA = "289ef4f0f7e9eb56529a713c5d686b53341e248e699874caa8a02886326d77df"   # the S79 hash: memo.txt, FIELDS, the base's two messages
G1 = {"fact": "Purchase price is $9,600,000", "figure": "$9,600,000", "place": "line 2", "quote": "Purchase price: $9,600,000",
      "field": FIELDS[0]}
G2 = {"fact": "Occupancy is 94.5%", "figure": "94.5%", "place": "line 4", "quote": "Occupancy: 94.5% as of November 2026", "field": FIELDS[1]}


def _run(ask, **kw):
    return helpers_call.run_helper("price and occupancy", "memo.txt", tools=("read_document",), roots=kw.pop("roots"), ask=ask,
                                   user=True, asked=kw.pop("asked", FIELDS), **kw)


def _dl(r):
    return [d["label"] for d in r["fact_field"]["not_found_dropped"]]


def _reply_nf(facts, nf=None) -> str:
    return json.dumps({"facts": facts, "calcs": [], "not_found": nf or []})


# ------------------------------------------------------------------ the switch
def test_the_switch_defaults_to_off_and_reads_one_and_zero():
    assert helpers_call.fact_field_on({}) is False
    assert helpers_call.fact_field_on({ENV: "1"}) is True
    assert helpers_call.fact_field_on({ENV: "0"}) is False
    assert [helpers_call.fact_field_on({ENV: v}) for v in ("on", "true", "bogus", "")] == [True, True, False, False]


# ------------------------------------------------------------------ 0 = the base
def test_at_zero_the_asks_are_the_base_to_the_character(docs, monkeypatch):
    monkeypatch.setenv(ENV, "0")
    msgs = []
    _run(lambda m: msgs.append(m) or _reply_nf([G1]), roots=[docs])
    assert hashlib.sha256(json.dumps(msgs, sort_keys=True).encode()).hexdigest() == BASE_ASK_SHA


def test_at_zero_the_result_has_no_field_key_and_nothing_new(docs, monkeypatch):
    monkeypatch.setenv(ENV, "0")
    r = _run(lambda m: _reply_nf([G1], [FIELDS[0]]), roots=[docs])
    assert all("field" not in f for f in r["facts"]) and "fact_field" not in r
    assert r["not_found_all"] == [FIELDS[0]]                      # at 0 the tie is not made: the base keeps both


def _bodies(docs, monkeypatch, on, reply):
    import io
    import urllib.request
    monkeypatch.setattr(helpers_call, "brain_endpoint", lambda: ("http://127.0.0.1:1/v1/chat/completions", "m"))
    monkeypatch.setenv(ENV, on)
    got = []
    b = json.dumps({"choices": [{"message": {"content": reply}, "finish_reason": "stop"}]}).encode()

    class _R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0, _b=b: (got.append(json.loads(req.data)), _R(_b))[1])
    helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS, gate=None)
    return got


def test_at_zero_the_body_sent_to_the_brain_has_no_schema(docs, monkeypatch):
    body = _bodies(docs, monkeypatch, "0", _reply_nf([G1]))[0]
    assert body["max_tokens"] == 3000
    assert set(body) == {"model", "messages", "temperature", "max_tokens", "chat_template_kwargs"}


# ------------------------------------------------------------------ 1: the closed schema
def test_at_one_the_body_carries_a_closed_schema_whose_enum_is_the_labels_and_none(docs, monkeypatch):
    body = _bodies(docs, monkeypatch, "1", _reply_nf([G1]))[0]
    assert body["max_tokens"] == 3600                              # the limit grows by the tags (a tag is about 46 characters a fact); 3000 at 0
    rf = body["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    sch = rf["json_schema"]["schema"]
    assert sch["additionalProperties"] is False and set(sch["required"]) >= {"facts", "not_found"}
    fact = sch["properties"]["facts"]["items"]
    assert fact["additionalProperties"] is False
    assert fact["properties"]["field"]["enum"] == FIELDS + ["none"]
    assert set(fact["required"]) == {"field", "fact", "figure", "place", "quote"}
    assert sch["properties"]["not_found"]["items"]["enum"] == FIELDS
    assert list(fact["properties"])[0] == "field"                  # the field is named first: the extraction is made for it


def test_at_one_the_enum_has_each_label_once_and_no_job_without_a_template_gets_a_schema(docs, monkeypatch):
    import io
    import urllib.request
    monkeypatch.setattr(helpers_call, "brain_endpoint", lambda: ("http://127.0.0.1:1/v1/chat/completions", "m"))
    monkeypatch.setenv(ENV, "1")
    got = []
    b = json.dumps({"choices": [{"message": {"content": _reply_nf([])}, "finish_reason": "stop"}]}).encode()

    class _R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=0: (got.append(json.loads(req.data)), _R(b))[1])
    helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS + [FIELDS[0]], gate=None)
    helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=None, gate=None)
    assert got[0]["response_format"]["json_schema"]["schema"]["properties"]["not_found"]["items"]["enum"] == FIELDS
    assert "response_format" not in got[1]                         # a reader with no template fields is asked as before


def test_at_one_only_the_shape_example_of_the_system_text_gains_the_field_key(docs, monkeypatch):
    msgs = {}
    for on in ("0", "1"):
        monkeypatch.setenv(ENV, on)
        helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS,
                                ask=lambda m, on=on: msgs.setdefault(on, m) and _reply_nf([]))
    s0, s1 = msgs["0"][0]["content"], msgs["1"][0]["content"]
    assert msgs["0"][1] == msgs["1"][1]                             # the user message (brief, document, places) is the same
    assert s1.replace('{"field": "...", ', "{", 1) == s0               # the sample gains the key, nothing else: no sentence is added
    assert s1.count('"field": "..."') == 1

def test_the_default_ask_falls_back_to_no_schema_when_the_brain_refuses_one(docs, monkeypatch):
    import io
    import urllib.error
    import urllib.request
    monkeypatch.setattr(helpers_call, "brain_endpoint", lambda: ("http://127.0.0.1:1/v1/chat/completions", "m"))
    monkeypatch.setenv(ENV, "1")
    seen = []

    class _R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=0):
        body = json.loads(req.data)
        seen.append("response_format" in body)
        if "response_format" in body:
            raise urllib.error.HTTPError(req.full_url, 400, "no guided json", {}, io.BytesIO(b"{}"))
        return _R(json.dumps({"choices": [{"message": {"content": _reply_nf([G1])}, "finish_reason": "stop"}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS, gate=None)
    assert seen == [True, False] and len(r["facts"]) == 1 and any("schema" in n for n in r["notes"])


# ------------------------------------------------------------------ 1: the tie is the enum key
def test_a_kept_fact_carries_its_field_and_a_key_outside_the_enum_is_none(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    odd = dict(G2, field="Occupancy rate")                          # not an enum key: no word match makes it Occupancy
    r = _run(lambda m: _reply_nf([G1, odd]), roots=[docs])
    assert [f.get("field") for f in r["facts"]] == [FIELDS[0], "none"]
    assert r["fact_field"]["tagged"] == 1 and r["fact_field"]["untagged"] == 1


def test_a_label_a_kept_fact_is_tagged_with_is_dropped_from_not_found_and_the_record_says_so(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    r = _run(lambda m: _reply_nf([G1], [FIELDS[0], FIELDS[2]]), roots=[docs])
    assert r["not_found"] == [FIELDS[2]] and r["not_found_all"] == [FIELDS[2]]
    assert _dl(r) == [FIELDS[0]] and r["fact_field"]["not_found_dropped"][0]["place"] == "line 2"


def test_a_fact_that_is_not_kept_does_not_take_its_label_out_of_not_found(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    bad = dict(G1, quote="Purchase price: $1")                      # the quote is not at the place: the fact is refused
    r = _run(lambda m: _reply_nf([bad], [FIELDS[0]]), roots=[docs])
    assert not r["facts"] and r["not_found_all"] == [FIELDS[0]] and r["fact_field"]["not_found_dropped"] == []


def test_a_field_the_reader_holds_a_fact_for_is_not_also_not_found_at_one(docs, monkeypatch):
    """The S79 xfail (a reader that holds a fact for a field and also lists the field as not found keeps both), made real at 1."""
    monkeypatch.setenv(ENV, "1")
    r = _run(lambda m: _reply_nf([G1], ["Purchase price: Finding"]), roots=[docs])
    assert r["facts"] and "Purchase price: Finding" not in r["not_found_all"] and "Purchase price: Finding" not in r["not_found"]


def test_a_reader_that_lists_every_label_beside_facts_is_cured_by_the_tie_not_by_a_judgement(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    r = _run(lambda m: _reply_nf([G1, G2], FIELDS), roots=[docs])
    assert r["not_found_all"] == [FIELDS[2]]                        # the two answered fields leave the list; the third stays
    assert _dl(r) == FIELDS[:2]


def test_the_record_of_the_reader_says_it_too(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    r = _run(lambda m: _reply_nf([G1], FIELDS), roots=[docs])
    assert [d["label"] for d in r["reply_record"][0]["not_found_dropped"]] == [FIELDS[0]]


# ------------------------------------------------------------------ 1: a cut reply keeps its facts, with their field
def test_a_cut_reply_still_salvages_its_complete_facts_with_their_field(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    cut = '{"facts": [' + json.dumps(G1) + ", " + json.dumps(G2) + ', {"field": "Seller: Finding", "fact": "Sel'
    r = _run(lambda m: cut, roots=[docs])
    assert r["cut"] is True and [f["field"] for f in r["facts"]] == FIELDS[:2] and r["not_found_all"] == []


# ------------------------------------------------------------------ 1: the brief
def _issue_template(jc):
    import test_review_loop_20261214 as RL
    RL._xlsx(jc / "documents" / "issues.xlsx", {"Issues": [
        ["#", "Checklist item", "Standard of the firm", "Clause reference", "Finding", "Note"],
        [1, "Term length", "Initial term of no more than 3 years", "{{clause_1}}", "{{finding_1}}", "{{note_1}}"],
        [2, "Termination for breach", "Cure period of no more than 30 days", "{{clause_2}}", "{{finding_2}}", "{{note_2}}"]]})


from test_job_chain_20261216 import jc  # noqa: E402,F401


def test_at_zero_the_brief_is_the_base_with_its_copy_ready_list(jc, monkeypatch):
    monkeypatch.setenv(ENV, "0")
    _issue_template(jc)
    fb = job_chain.field_brief({"template": "issues.xlsx"})
    words = job_chain.field_words({"template": "issues.xlsx"})
    assert "a field this document does not state goes in not_found: " + "; ".join(words) + "." in fb


def test_at_one_the_brief_names_the_labels_once_as_a_plain_list_and_never_in_a_sentence_to_copy(jc, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    _issue_template(jc)
    fb = job_chain.field_brief({"template": "issues.xlsx"})
    words = job_chain.field_words({"template": "issues.xlsx"})
    assert "goes in not_found:" not in fb
    lst = "; ".join(words)
    assert fb.count(lst) == 1 and fb.count(job_chain.FIELD_LIST_LEAD) == 1
    assert job_chain.FIELD_LIST_LEAD + lst + "." in fb
    assert job_chain.FIELD_LIST_LEAD == " These are the template's fields, the things to look for in this document: "


def test_at_one_the_brief_differs_from_the_base_only_in_that_one_sentence(jc, monkeypatch):
    _issue_template(jc)
    monkeypatch.setenv(ENV, "0")
    base = job_chain.field_brief({"template": "issues.xlsx"})
    monkeypatch.setenv(ENV, "1")
    new = job_chain.field_brief({"template": "issues.xlsx"})
    words = "; ".join(job_chain.field_words({"template": "issues.xlsx"}))
    old_tail = "; a field this document does not state goes in not_found: " + words + "."
    assert old_tail in base
    want = base.replace(old_tail, ".", 1).replace(" ALSO, for each of these template fields",
                                                  job_chain.FIELD_LIST_LEAD + words + "." + " ALSO, for each of these template fields", 1)
    assert new == want and new != base


def test_a_brief_for_a_job_without_a_template_is_empty_at_one_as_at_zero(jc, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    assert job_chain.field_brief({}) == ""


# ------------------------------------------------------------------ downstream reads the same stored shape
def _stored(tmp_path, monkeypatch, with_field):
    monkeypatch.setattr(job_chain, "HOME", str(tmp_path / "home"))
    facts = [{"fact": "Indemnity is capped at fees", "figure": "fees paid", "place": "page 3", "file": "msa.docx", "quote": "x"}]
    if with_field:
        facts[0]["field"] = "Indemnity: Finding"
    job_chain.save_facts("job-1", [{"file": "msa.docx", "facts": facts, "not_found": ["Indemnity: Note"], "not_found_all": ["Indemnity: Note"]}])
    return json.loads((tmp_path / "home" / "jobs" / "job-1.chain.json").read_text(encoding="utf-8"))


def test_save_facts_keeps_a_facts_field_only_when_it_has_one(tmp_path, monkeypatch):
    assert "field" not in _stored(tmp_path, monkeypatch, False)["docs"][0]["facts"][0]
    assert _stored(tmp_path, monkeypatch, True)["docs"][0]["facts"][0]["field"] == "Indemnity: Finding"


def test_save_facts_keeps_the_readers_tie_record_only_when_there_is_one(tmp_path, monkeypatch):
    monkeypatch.setattr(job_chain, "HOME", str(tmp_path / "home"))
    job_chain.save_facts("job-2", [{"file": "a.txt", "facts": [], "not_found": [], "fact_field": {"tagged": 1, "untagged": 0, "not_found_dropped": [{"label": "X", "place": "p"}], "schema_refused": 1, "parts_without_schema": 2}}])
    d = json.loads((tmp_path / "home" / "jobs" / "job-2.chain.json").read_text(encoding="utf-8"))["docs"][0]
    assert d["fact_field"]["not_found_dropped"] == [{"label": "X", "place": "p"}] and d["fact_field"]["schema_refused"] == 1


def test_the_fills_facts_text_is_the_same_with_and_without_the_field_key(tmp_path, monkeypatch):
    a = _stored(tmp_path, monkeypatch, False)
    b = _stored(tmp_path, monkeypatch, True)
    assert job_chain._facts_text(a) == job_chain._facts_text(b)


def test_readers_of_reads_the_stored_shape_unchanged(jc, monkeypatch):
    """The same stored not_found shape at 1 (labels exactly) reads as the label-prefix lines of before: the silent-row check, the Not stated
    proof's reader rule and every other reader of the list are given the same fields."""
    _issue_template(jc)
    lab = job_chain.field_words({"template": "issues.xlsx"})
    old = {"docs": [{"file": "m.docx", "facts": [], "not_found": [lab[3] + " (no clause)", lab[4]], "not_found_all": [lab[3] + " (no clause)", lab[4]]}]}
    new = {"docs": [{"file": "m.docx", "facts": [], "not_found": [lab[3], lab[4]], "not_found_all": [lab[3], lab[4]]}]}
    assert job_chain.readers_of(old, "issues.xlsx") == job_chain.readers_of(new, "issues.xlsx") != []


# ------------------------------------------------------------------ MEND 12-27 (foreman's read-back)
def _refusing_urlopen(monkeypatch, replies, seen):
    import io
    import urllib.error
    import urllib.request
    monkeypatch.setattr(helpers_call, "brain_endpoint", lambda: ("http://127.0.0.1:1/v1/chat/completions", "m"))

    class _R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=0):
        body = json.loads(req.data)
        seen.append(body)
        if "response_format" in body:
            raise urllib.error.HTTPError(req.full_url, 400, "no guided json", {}, io.BytesIO(b"{}"))
        return _R(json.dumps({"choices": [{"message": {"content": replies}, "finish_reason": "stop"}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)


def test_a_refused_schema_is_a_counted_fact_in_the_result_and_in_the_saved_record(docs, monkeypatch, tmp_path):
    monkeypatch.setenv(ENV, "1")
    seen = []
    _refusing_urlopen(monkeypatch, _reply_nf([G1]), seen)
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS, gate=None)
    assert r["fact_field"]["schema_refused"] == 1 and r["fact_field"]["parts_without_schema"] == 1
    monkeypatch.setattr(job_chain, "HOME", str(tmp_path / "home"))
    job_chain.save_facts("job-9", [r])
    d = json.loads((tmp_path / "home" / "jobs" / "job-9.chain.json").read_text(encoding="utf-8"))["docs"][0]
    assert d["fact_field"]["schema_refused"] == 1 and d["fact_field"]["parts_without_schema"] == 1


def test_once_refused_the_rest_of_the_job_is_asked_without_the_schema_at_once(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    seen = []
    _refusing_urlopen(monkeypatch, _reply_nf([G1]), seen)
    jobs = [{"document": "memo.txt", "brief": "price", "fields": FIELDS}, {"document": "memo.txt", "brief": "price", "fields": FIELDS}]
    cfg = dict(helpers_call.config(), helpers_max=1)               # one at a time: the second reader comes after the first refusal
    res = helpers_call.run_helpers(jobs, roots=[docs], user=True, gate=None, cfg=cfg)["results"]
    assert [("response_format" in b) for b in seen if "messages" in b] == [True, False, False]       # 1 refused + retried, then the second reader asks without it at once
    assert res[0]["fact_field"]["schema_refused"] == 1 and res[1]["fact_field"]["schema_refused"] == 0
    assert res[1]["fact_field"]["parts_without_schema"] == 1


def test_the_part_record_says_which_parts_were_asked_without_the_schema(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    seen = []
    _refusing_urlopen(monkeypatch, _reply_nf([G1]), seen)
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS, gate=None)
    assert r["reply_record"][0]["without_schema"] is True


def test_the_fallback_is_not_the_zero_road_and_this_is_what_it_is(docs, monkeypatch):
    """After a refusal the part is asked WITHOUT response_format but still with the new brief's system example (`field` first) and the
    3600 limit; the tag and the drop still run on a reply that writes `field`."""
    monkeypatch.setenv(ENV, "1")
    seen = []
    _refusing_urlopen(monkeypatch, _reply_nf([G1], [FIELDS[0]]), seen)
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, asked=FIELDS, gate=None)
    retry = seen[-1]
    assert "response_format" not in retry and retry["max_tokens"] == 3600 and '"field": "..."' in retry["messages"][0]["content"]
    assert r["facts"][0]["field"] == FIELDS[0] and r["not_found_all"] == [] and _dl(r) == [FIELDS[0]]


def test_the_drop_names_the_fact_that_took_each_label_and_is_kept_per_part(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv("CRISSA_READER_REPLY_KEPT", "1")
    r = _run(lambda m: _reply_nf([G1, G2], FIELDS[:2]), roots=[docs])
    assert r["fact_field"]["not_found_dropped"] == [{"label": FIELDS[0], "place": "line 2", "part": 1}, {"label": FIELDS[1], "place": "line 4", "part": 1}]
    assert r["reply_record"][0]["not_found_dropped"] == r["fact_field"]["not_found_dropped"]


def test_a_label_spelled_none_is_not_a_second_none_in_the_enum(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    labs = ["None", "NONE ", FIELDS[0]]
    rf = helpers_call.fact_field_format(labs, False)["json_schema"]["schema"]
    en = rf["properties"]["facts"]["items"]["properties"]["field"]["enum"]
    assert en == [FIELDS[0], "none"] and rf["properties"]["not_found"]["items"]["enum"] == [FIELDS[0]]
    odd = dict(G1, field="None")                                    # a tag of "none" in any case is the enum's own none: no label is taken
    r = _run(lambda m: _reply_nf([odd], [FIELDS[0]]), roots=[docs], asked=labs)
    assert r["facts"][0]["field"] == "none" and r["not_found_all"] == [FIELDS[0]]


def test_a_duplicate_label_and_a_label_with_quotes_or_a_newline_are_one_exact_enum_key(docs, monkeypatch):
    monkeypatch.setenv(ENV, "1")
    q = 'Term: "Initial" Finding'
    nl = "Rent:\nFinding"
    rf = helpers_call.fact_field_format([q, q, nl], False)["json_schema"]["schema"]
    assert rf["properties"]["not_found"]["items"]["enum"] == [q, nl]
    json.dumps(rf)
    r = _run(lambda m: _reply_nf([dict(G1, field=q)], [q, nl]), roots=[docs], asked=[q, q, nl])
    assert r["facts"][0]["field"] == q and r["not_found_all"] == [nl] and _dl(r) == [q]


def test_the_owed_row_names_the_3600_limit():
    rows = json.loads((ROOT / "config" / "owed-verdicts.json").read_text(encoding="utf-8"))
    rows = rows["rows"]
    row = next(x for x in rows if x.get("id") == "CRISSA_READER_FACT_FIELD")
    assert "3600" in row["judge"] and "3000" not in row["judge"]
