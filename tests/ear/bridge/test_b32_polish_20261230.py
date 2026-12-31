"""Build 32 Slice 7 (2.0.1 Follow-Up Polish — 6 concrete fixes) tests."""
from __future__ import annotations

import json
import random
import re
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


# =====================================================================
# Fix 1: Double -DRAFT suffix (v3_DRAFT-DRAFT.xlsx)
# =====================================================================
@pytest.mark.parametrize("name,tag,want", [
    ("v3_DRAFT.xlsx", "DRAFT", "v3-DRAFT.xlsx"),
    ("v3_DRAFT.xlsx", "CHECKED", "v3-CHECKED.xlsx"),
    ("v3 draft.xlsx", "DRAFT", "v3-DRAFT.xlsx"),
    ("v3-draft.xlsx", "CHECKED", "v3-CHECKED.xlsx"),
    ("v3_checked.docx", "APPROVED", "v3-APPROVED.docx"),
    ("v3 APPROVED.md", "DRAFT", "v3-DRAFT.md"),
    ("deal_DRAFT_2.xlsx", "DRAFT", "deal_2-DRAFT.xlsx"),
    ("deal-draft-2.xlsx", "CHECKED", "deal-2-CHECKED.xlsx"),
    ("deal approved 3.xlsx", "DRAFT", "deal 3-DRAFT.xlsx"),
    ("v3_DRAFT-DRAFT.xlsx", "DRAFT", "v3-DRAFT.xlsx"),
    ("v3 draft_checked.xlsx", "APPROVED", "v3-APPROVED.xlsx"),
    ("draft_memo.xlsx", "DRAFT", "draft_memo-DRAFT.xlsx"),
    ("memo_draft_final.xlsx", "DRAFT", "memo_draft_final-DRAFT.xlsx"),
])
def test_fix1_tag_name_strips_trailing_stamp_only(name, tag, want):
    from crissa_bridge import review_stamp
    assert review_stamp.tag_name(name, tag) == want


def test_fix1_tag_of_allows_any_sep_case_insensitive():
    from crissa_bridge import review_stamp
    assert review_stamp.tag_of("v3_DRAFT.xlsx") == "DRAFT"
    assert review_stamp.tag_of("v3 draft.xlsx") == "DRAFT"
    assert review_stamp.tag_of("v3-checked.docx") == "CHECKED"
    assert review_stamp.tag_of("v3_approved.md") == "APPROVED"
    assert review_stamp.tag_of("draft_memo.xlsx") == ""


def test_fix1_job_chain_stamp_end_allows_any_sep_case_insensitive():
    from crissa_bridge import job_chain
    assert job_chain._STAMP_END.sub("", "v3_DRAFT") == "v3"
    assert job_chain._STAMP_END.sub("", "v3 draft") == "v3"
    assert job_chain._STAMP_END.sub("", "v3-approved") == "v3"
    assert job_chain._STAMP_END.sub("", "v3_CHECKED") == "v3"
    assert job_chain._STAMP_END.sub("", "draft_memo") == "draft_memo"
    assert job_chain._list_base("v3_DRAFT.xlsx") == "v3"
    assert job_chain._list_base("v3 draft.xlsx") == "v3"


def test_fix1_template_fill_next_free_name_normalizes_stamp(tmp_path):
    from crissa_bridge import template_fill
    (tmp_path / "v3_DRAFT.xlsx").write_bytes(b"a")
    assert template_fill._next_free_name(tmp_path, tmp_path / "v3_DRAFT.xlsx") == "v3-2-DRAFT.xlsx"
    assert template_fill._next_free_name(tmp_path, tmp_path / "v3 draft.xlsx") == "v3-2-DRAFT.xlsx"
    assert template_fill._next_free_name(tmp_path, tmp_path / "v3_checked.xlsx") == "v3-2-CHECKED.xlsx"
    assert template_fill._next_free_name(tmp_path, tmp_path / "v3 approved.docx") == "v3-2-APPROVED.docx"
    assert template_fill._next_free_name(tmp_path, tmp_path / "draft_memo.xlsx") == "draft_memo-2.xlsx"


def test_fix1_job_facts_deliverables_matches_checked_with_underscore_or_space_draft(tmp_path, monkeypatch):
    from crissa_bridge import job_facts
    monkeypatch.setattr(job_facts, "_outputs_dir", lambda: tmp_path)
    monkeypatch.setattr(job_facts, "_running_checks", lambda: {})
    (tmp_path / "v3-CHECKED.xlsx").write_bytes(b"x")
    (tmp_path / "memo-APPROVED.docx").write_bytes(b"x")
    now = time.time()
    monkeypatch.setattr(job_facts, "_records", lambda deals, n: [
        {"template": "tpl1.xlsx", "output": "v3_DRAFT.xlsx", "made_at": now},
        {"template": "tpl2.docx", "output": "memo draft.docx", "made_at": now},
    ])
    lines = job_facts.deliverables(["d1"], now=now)
    assert any("CHECKED copy written (v3-CHECKED.xlsx)" in line for line in lines), lines
    assert any("APPROVED copy written (memo-APPROVED.docx)" in line for line in lines), lines


# =====================================================================
# Fix 2: open_loop_check 3-way ABC agreement & compare-two-drafts.md
# =====================================================================
class _FakeLoop:
    def __init__(self, third_val, agree_letters, said=()):
        self.third_val = third_val
        self.agree_letters = agree_letters
        self.said = set(said)

    def _run_blind(self, label, only=None):
        if label == "second":
            return {
                "tasks": [{"key": "notes", "rawkey": "notes", "asked": True}],
                "items": {"notes": {"value": "Risk B then Risk A", "source": "doc.pdf", "work": ""}},
                "summary": {"stop": "finished", "seconds": 0.1, "requests": 1},
            }
        return {
            "tasks": [{"key": "notes", "rawkey": "notes", "asked": True}],
            "items": {"notes": {"value": self.third_val, "source": "doc.pdf", "work": ""}},
            "summary": {"stop": "finished", "seconds": 0.1, "requests": 1},
        }


class _FakeAsker:
    def __init__(self, url, model, post, before, left, is_cancelled, agree_letters="ABC"):
        self.requests = 0
        self.secs = []
        self.agree_letters = agree_letters
        self.doc = ""
        self.last_same = []

    def read_twice(self, prompt, tool, name, same_form, n_keys, read):
        from crissa_bridge import open_loop_check
        self.requests += 1
        self.secs.append(0.1)
        if name == open_loop_check.NAME:
            return read([{"key": "notes", "a": "Risk A and Risk B", "b": "Risk B then Risk A", "what_differs": "wording"}])
        return read([{"key": "notes", "agree": self.agree_letters}])


def _run_three_way_case(monkeypatch, agree_letters, said=()):
    from crissa_bridge import open_loop, open_loop_check
    fake_loop = _FakeLoop("Risk A, Risk B", agree_letters, said=said)

    def fake_work(**kwargs):
        only = kwargs.get("only_keys")
        return fake_loop._run_blind("third" if only else "second", only=only)

    monkeypatch.setattr(open_loop, "work", fake_work)
    monkeypatch.setattr(open_loop_check, "paper_paths", lambda pp, roots: [Path("doc.pdf")])
    monkeypatch.setattr(open_loop_check, "compare_page", lambda ud: "Compare page")
    monkeypatch.setattr(
        open_loop_check,
        "Asker",
        lambda url, model, post, before, left, is_cancelled: _FakeAsker(url, model, post, before, left, is_cancelled, agree_letters=agree_letters),
    )

    rec = {
        "open_loop": {
            "items": {"notes": {"value": "Risk A and Risk B", "source": "doc.pdf", "work": ""}},
            "said": list(said),
        },
        "fields": [{"name": "notes"}],
    }
    return open_loop_check.check(
        rec=rec,
        template=Path("tpl.xlsx"),
        goal="fill",
        papers_paths=["doc.pdf"],
        url="http://127.0.0.1",
        model="stub",
        post=lambda *a, **k: {},
        rnd=random.Random(0),
    )


def test_fix2_three_way_abc_agreement_stays_unsettled_fail_closed(monkeypatch):
    res = _run_three_way_case(monkeypatch, "ABC")
    assert "notes" in res["unsettled"], res
    assert "notes" not in res["settled"], res


def test_fix2_three_way_two_of_three_with_third_settles_and_without_third_or_said_stays_unsettled(monkeypatch):
    # With random.Random(0), check which letters map to which sources and test all pairs + said
    from crissa_bridge import open_loop_check
    from itertools import permutations
    perms = list(permutations(("draft", "second", "third")))
    rnd = random.Random(0)
    rnd.random()  # compare flip
    order = perms[min(len(perms) - 1, int(rnd.random() * len(perms)))]
    letters = dict(zip("ABC", order))
    third_L = next(L for L, s in letters.items() if s == "third")
    other_Ls = [L for L in "ABC" if L != third_L]

    # 2-of-3 including third settles
    res2 = _run_three_way_case(monkeypatch, "".join(sorted([third_L, other_Ls[0]])))
    assert "notes" in res2["settled"] and "notes" not in res2["unsettled"]

    # 2-of-3 NOT including third stays unsettled
    res_no3 = _run_three_way_case(monkeypatch, "".join(sorted(other_Ls)))
    assert "notes" in res_no3["unsettled"] and "notes" not in res_no3["settled"]

    # ABC when key is in said (User-spoken override) stays unsettled
    res_said = _run_three_way_case(monkeypatch, "ABC", said=("notes",))
    assert "notes" in res_said["unsettled"] and "notes" not in res_said["settled"]


def test_fix2_compare_two_drafts_skill_guidance_and_invariants():
    text = (ROOT / "modules" / "ear" / "skills" / "documents" / "compare-two-drafts.md").read_text(encoding="utf-8")
    assert len(text) <= 3000
    assert not re.search(r"\b(?:her|she)\b", text, re.I)
    assert "wording" in text.lower() and "ordering" in text.lower() and "grouping" in text.lower()
    assert "factual conflict" in text.lower()
    assert "single-value" in text.lower() and "strict" in text.lower()


# =====================================================================
# Fix 3: local_docs custom formats, open_loop._num(), answer-form.md
# =====================================================================
def _styles_xml(num_fmts: list[tuple[int, str]], xf_fids: list[int]) -> bytes:
    nfs = "".join(f'<numFmt numFmtId="{fid}" formatCode="{code}"/>' for fid, code in num_fmts)
    xfs = "".join(f'<xf numFmtId="{fid}"/>' for fid in xf_fids)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<numFmts count="{len(num_fmts)}">{nfs}</numFmts>'
        f'<cellXfs count="{len(xf_fids)}">{xfs}</cellXfs>'
        '</styleSheet>'
    ).encode("utf-8")


def test_fix3_xlsx_custom_currency_mult_and_positive_section():
    from crissa_bridge import local_docs
    xml = _styles_xml(
        [
            (164, "$#,##0;[Red]($#,##0.000)"),
            (165, "[$€-407] #,##0.00;-[$€-407] #,##0.000"),
            (166, "[$£-809]#,##0"),
            (167, '0.00&quot;x&quot;;(0.000&quot;x&quot;);&quot;-&quot;'),
            (168, r"0.0\X"),
            (169, "0.00%;(0.000%)"),
            (170, '0.00&quot; per $100&quot;'),
            (171, '&quot;$&quot;#,##0'),
            (172, r"\$#,##0.00"),
        ],
        [5, 7, 41, 42, 43, 44, 164, 165, 166, 167, 168, 169, 170, 171, 172],
    )
    kinds = local_docs.xlsx_style_kinds_from_bytes(xml)
    assert local_docs._xlsx_format_number("9600000", kinds[0]) == "$9,600,000 [9600000]"
    assert local_docs._xlsx_format_number("9600000.5", kinds[1]) == "$9,600,000.50 [9600000.5]"
    assert local_docs._xlsx_format_number("1234", kinds[2]) == "1,234 [1234]"
    assert local_docs._xlsx_format_number("1234", kinds[3]) == "$1,234 [1234]"
    assert local_docs._xlsx_format_number("1234.56", kinds[4]) == "1,234.56 [1234.56]"
    assert local_docs._xlsx_format_number("1234.56", kinds[5]) == "$1,234.56 [1234.56]"
    assert local_docs._xlsx_format_number("9600000", kinds[6]) == "$9,600,000 [9600000]"
    assert local_docs._xlsx_format_number("-500", kinds[6]) == "-$500 [-500]"
    assert local_docs._xlsx_format_number("1200.5", kinds[7]) == "€1,200.50 [1200.5]"
    assert local_docs._xlsx_format_number("900", kinds[8]) == "£900 [900]"
    assert local_docs._xlsx_format_number("1.199", kinds[9]) == "1.20x [1.199]"
    assert local_docs._xlsx_format_number("1.199", kinds[10]) == "1.2X [1.199]"
    assert local_docs._xlsx_format_number("0.065", kinds[11]) == "6.50% [0.065]"
    assert 12 not in kinds  # 0.00" per $100" must NOT be misclassified as currency
    assert local_docs._xlsx_format_number("9600", kinds[13]) == "$9,600 [9600]"
    assert local_docs._xlsx_format_number("9600.5", kinds[14]) == "$9,600.50 [9600.5]"
    assert local_docs._xlsx_format_number("NaN", kinds[6]) == "NaN"


@pytest.mark.parametrize("raw,want", [
    ("6.50% [0.065]", 0.065),
    ("$9,600,000 [9600000]", 9600000.0),
    ("-$500.00 [-500]", -500.0),
    ("1.20x [1.199]", 1.199),
    ("€1,200.50 [1200.5]", 1200.5),
    ("2:30 [0.1041666]", 0.1041666),
    ("1,234.56 [1234.56]", 1234.56),
    ("1.199x", 1.199),
    ("2.5X", 2.5),
    ("£900", 900.0),
    ("6.5%", 6.5),
    ("Note [1]", None),
    ("See Memo [2]", None),
    ("FY2025 [3]", None),
    ("x", None),
    ("N/A", None),
    (None, None),
])
def test_fix3_open_loop_num_extracts_bracketed_raw_and_ratio_suffix(raw, want):
    from crissa_bridge.open_loop import Papers
    got = Papers._num(raw)
    if want is None:
        assert got is None
    else:
        assert got == pytest.approx(want)


def test_fix3_answer_form_threshold_precision_and_invariants():
    text = (ROOT / "modules" / "ear" / "skills" / "documents" / "answer-form.md").read_text(encoding="utf-8")
    assert len(text) <= 3000
    assert not re.search(r"\b(?:her|she)\b", text, re.I)
    assert "threshold or limit" in text.lower()
    assert "unrounded" in text.lower()


# =====================================================================
# Fix 4: job_queue._dup_of short-answer false refusal
# =====================================================================
def _seed_done_job(monkeypatch, state="done", finished=None, tpl="uw.xlsx"):
    from crissa_bridge import job_queue
    now = time.time()
    job = {
        "id": "job-1",
        "kind": "helpers",
        "state": state,
        "finished": now - 10.0 if finished is None else finished,
        "args": {"template": tpl},
    }
    monkeypatch.setattr(job_queue, "_all", lambda: [job])
    monkeypatch.setattr(job_queue, "NOW", lambda: now)
    monkeypatch.setattr(job_queue, "_fill_job", lambda k, a: k == "helpers" and bool((a or {}).get("template")))
    monkeypatch.setenv("CRISSA_JOB_DUP_GUARD", "1")
    return job


@pytest.mark.parametrize("words", [
    "the latter",
    "the first one",
    "yes",
    "go ahead",
    "please do",
    "do that",
    "sure",
    "ok start",
    "rewrite it",
])
def test_fix4_dup_of_allows_short_go_after_done(monkeypatch, words):
    from crissa_bridge import display_call, job_queue
    _seed_done_job(monkeypatch, state="done")
    monkeypatch.setitem(display_call._ASKED, "t", words)
    assert job_queue._dup_of("helpers", {"template": "uw.xlsx"}) is None


@pytest.mark.parametrize("words", [
    "Good.",
    "Thanks.",
    "Okay.",
    "Got it.",
    "Great.",
    "Sounds good.",
    "Yes, thanks.",
    "Good, thanks.",
    "Good, how is it going?",
    "yeah, thanks",
    "sure, thanks",
    "yup, got it",
    "Yes, how is it going?",
    "Is the second one done?",
    "the second one is done",
])
def test_fix4_dup_of_still_refuses_passive_ack_after_done(monkeypatch, words):
    from crissa_bridge import display_call, job_queue
    job = _seed_done_job(monkeypatch, state="done")
    monkeypatch.setitem(display_call._ASKED, "t", words)
    assert job_queue._dup_of("helpers", {"template": "uw.xlsx"}) == job


def test_fix4_dup_of_respects_kill_switch_and_template_key(monkeypatch, tmp_path):
    from crissa_bridge import display_call, job_queue, local_docs
    tpl = tmp_path / "UW.xlsx"
    tpl.write_bytes(b"x")
    monkeypatch.setattr(local_docs, "resolve_readable_file", lambda raw: (tpl, "") if "uw" in raw.lower() else (None, "missing"))
    job = _seed_done_job(monkeypatch, state="done", tpl="UW.xlsx")
    monkeypatch.setitem(display_call._ASKED, "t", "Good.")
    assert job_queue._dup_of("helpers", {"template": str(tpl)}) == job

    monkeypatch.setenv("CRISSA_JOB_DUP_GUARD", "0")
    assert job_queue._dup_of("helpers", {"template": "UW.xlsx"}) is None


# =====================================================================
# Fix 5: Pre-call false "Starting that now" speech
# =====================================================================
def test_fix5_kill_switch_defaults_on_and_documented():
    from crissa_bridge import rehearsal_fixes
    wd = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert wd["env"]["CRISSA_JOB_START_CLAIM_CHECK"] == "1"
    assert "CRISSA_JOB_START_CLAIM_CHECK" in wd["why"]
    assert not re.search(r"\b(?:her|she)\b", wd["why"]["CRISSA_JOB_START_CLAIM_CHECK"], re.I)
    cd = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    # Find CRISSA_JOB_START_CLAIM_CHECK in nested config-docs structure
    found = None
    for sec in cd.values():
        if isinstance(sec, dict) and "CRISSA_JOB_START_CLAIM_CHECK" in sec:
            found = sec["CRISSA_JOB_START_CLAIM_CHECK"]
            break
    assert found is not None, "CRISSA_JOB_START_CLAIM_CHECK missing from config-docs.json"
    assert not re.search(r"\b(?:her|she)\b", json.dumps(found), re.I)
    assert rehearsal_fixes.job_start_claim_on() is True


def test_fix5_check_job_start_claim_behavior(monkeypatch):
    from crissa_bridge import rehearsal_fixes
    monkeypatch.setenv("CRISSA_JOB_START_CLAIM_CHECK", "1")
    rm_ref = {"job_start_refused": "NOT STARTED: job-1 is still running for /secret/path/lease.xlsx.\nsecret doc prose"}

    # False pre-call claim replaced with safe mapped refusal (no paths or doc prose leaked)
    out, ch = rehearsal_fixes.check_job_start_claim("Starting that now.", rm_ref)
    assert ch is True
    assert "did not start" in out.lower() and "already queued or running" in out.lower()
    assert "/secret/path" not in out and "lease.xlsx" not in out and "secret doc prose" not in out

    # Non-claim sentence preserved, false claim sentence dropped
    out2, ch2 = rehearsal_fixes.check_job_start_claim("I checked the folder. I've started the job for you.", rm_ref)
    assert ch2 is True and out2.startswith("I checked the folder.") and "i've started" not in out2.lower()

    # Unknown refusal string maps to safe fallback without echoing path/doc name
    rm_unk = {"job_start_refused": "Refused /private/client/nda.docx because clause 4"}
    out_u, ch_u = rehearsal_fixes.check_job_start_claim("Starting that now.", rm_unk)
    assert ch_u is True and "nda.docx" not in out_u and "/private/" not in out_u and "clause 4" not in out_u

    # Non-claim status statement must NOT trigger job-start claim check
    assert rehearsal_fixes.has_job_start_claim("The draft is queued for checking.") is False
    assert rehearsal_fixes.check_job_start_claim("The draft is queued for checking.", rm_ref) == ("The draft is queued for checking.", False)

    # Negative guard leaves honest denials alone
    for honest in ("I couldn't start that job.", "I did not start it.", "I'm not starting a second job."):
        out_h, ch_h = rehearsal_fixes.check_job_start_claim(honest, rm_ref)
        assert ch_h is False and out_h == honest

    # finish_reason == length with empty text -> honest refusal
    rm_len = dict(rm_ref, finish_reason="length")
    out_l, ch_l = rehearsal_fixes.check_job_start_claim("", rm_len)
    assert ch_l is True and "did not start" in out_l.lower()

    # finish_reason == length with short non-claim -> appends honest refusal
    out_l2, ch_l2 = rehearsal_fixes.check_job_start_claim("Understood.", rm_len)
    assert ch_l2 is True and out_l2.startswith("Understood.") and "did not start" in out_l2.lower()

    # Turn where a job DID start -> untouched
    rm_ok = dict(rm_ref, job_started_in_turn=True)
    assert rehearsal_fixes.check_job_start_claim("Starting that now.", rm_ok) == ("Starting that now.", False)

    # Kill switch 0 -> untouched
    monkeypatch.setenv("CRISSA_JOB_START_CLAIM_CHECK", "0")
    assert rehearsal_fixes.check_job_start_claim("Starting that now.", rm_ref) == ("Starting that now.", False)


def test_fix5_ear_bridge_wires_job_start_claim_check():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert 'meta["job_started_in_turn"] = True' in src
    assert 'meta["job_start_refused"]' in src
    assert "rehearsal_fixes.check_job_start_claim(" in src
    assert "rehearsal_fixes.has_job_start_claim(clause)" in src
    assert '"reason_kind": rehearsal_fixes.job_start_refusal_kind(' in src
    assert '"event": "job_start_claim_unbacked", "profile": gw["profile"],\n' in src
    for m in re.finditer(r'"event": "job_start_claim_unbacked"[^}]+}', src):
        assert '"spoken"' not in m.group(0), m.group(0)


# =====================================================================
# Fix 6: "Is it checked now?" unasked rewrite
# =====================================================================
def test_fix6_tool_descriptions_and_job_facts_forbid_unasked_fill_template(monkeypatch, tmp_path):
    from crissa_bridge import job_chain, job_facts, job_queue, open_loop, template_fill
    monkeypatch.setattr(template_fill, "on", lambda *a, **k: True)
    monkeypatch.setattr(job_chain, "talk_refill_on", lambda *a, **k: True)
    monkeypatch.setattr(open_loop, "on", lambda *a, **k: True)

    desc_ol = template_fill.tools()[0]["function"]["description"]
    assert "said by the User in conversation" not in desc_ol
    assert "NEVER call fill_template" in desc_ol
    assert "job_status" in desc_ol and "review_deliverable" in desc_ol
    assert "explicitly asks to edit or change specific rows" in desc_ol
    assert desc_ol.endswith(" A new list made from the documents by a job carries none of these notes, and a list takes 3 of them at most.")

    # Legacy switch-0 wording preserved when open_loop is off
    monkeypatch.setattr(open_loop, "on", lambda *a, **k: False)
    desc_legacy = template_fill.tools()[0]["function"]["description"]
    assert "said by the User in conversation" in desc_legacy

    # job_status description
    monkeypatch.setattr(job_queue, "on", lambda *a, **k: True)
    monkeypatch.setattr(job_queue, "_is_user", lambda *a, **k: True)
    js_desc = next(t["function"]["description"] for t in job_queue.tools() if t["function"]["name"] == "job_status")
    assert "whether it is checked" in js_desc and "what is left open" in js_desc
    assert "never by calling fill_template" in js_desc.lower()

    # job_facts block wording
    from crissa_bridge import review_ledger, review_stamp
    monkeypatch.setattr(job_facts, "_outputs_dir", lambda: tmp_path)
    monkeypatch.setattr(job_facts, "_running_checks", lambda: {})
    monkeypatch.setattr(job_facts, "_records", lambda deals, n: [{"template": "t.xlsx", "output": "t-DRAFT.xlsx", "made_at": time.time()}])
    monkeypatch.setattr(job_facts, "on", lambda *a, **k: True)
    monkeypatch.setattr(job_facts, "talk_in_force_mode", lambda *a, **k: "0")
    monkeypatch.setattr(job_facts, "_reads", lambda deals, now: [{"path": "doc.pdf", "sheet": "", "text": "hello", "ts": now}])
    monkeypatch.setattr(review_ledger, "snapshot", lambda: {"deals": ["d1"], "calcs": []})
    monkeypatch.setattr(review_stamp, "marks_on", lambda *a, **k: True)
    monkeypatch.setattr(open_loop, "on", lambda *a, **k: True)
    blk_on = job_facts.block()
    assert "never call fill_template" in blk_on.lower()
    assert "job_status" in blk_on and "review_deliverable" in blk_on

    monkeypatch.setattr(open_loop, "on", lambda *a, **k: False)
    blk_off = job_facts.block()
    assert "never call fill_template" not in blk_off.lower()
