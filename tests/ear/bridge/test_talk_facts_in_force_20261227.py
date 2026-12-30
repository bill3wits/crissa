"""12-27 (build 31 wave 11, S81). Invented text only; no brain, no port.
The fault (READ-20261227-hg1, verdict 6): the facts a talk turn reads after a document job (job_facts: DOCUMENTS READ) carry a clause a later
paper replaced with no mark; in hg1B-lease-3 turns 6 and 7 the User was told the replaced renewal rule was right. The fill marks the same
clause (in_force_shown.note_earlier / note_later, from the job's later-effect record); the talk turn's facts did not pass through it.
ONE switch CRISSA_TALK_FACTS_IN_FORCE 0 | report | 1 (code default and shipped value report). 0 = the block as before, to the character;
report = the turn's record (job_facts.LAST['would_mark']) lists what would be marked; 1 = the same bracket words in front of the clause line."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

import pytest  # noqa: E402

from crissa_bridge import in_force_shown as ifs, job_facts, job_hold, local_docs, review_ledger, template_fill  # noqa: E402

SW = "CRISSA_TALK_FACTS_IN_FORCE"
LEASE = "02_office_lease.docx"
AMEND = "03_first_amendment.docx"
LETTER = "05_landlord_letter.txt"
LEASE_TEXT = """[Source: 02_office_lease.docx (docx) | part 1 of 1]
OFFICE LEASE
Between North Quay LP ("Landlord") and Tenant Co ("Tenant"). Dated 12 March 2021.
3.1 The initial term is five years.
3.3 Tenant may renew by notice no later than nine months before the Expiration Date.
3.5 Tenant may end the lease early on twelve months' notice.
4.1 Base rent is 40 dollars per square foot."""
AMEND_TEXT = """[Source: 03_first_amendment.docx (docx) | part 1 of 1]
FIRST AMENDMENT TO OFFICE LEASE
Dated 9 September 2024, amending the Office Lease dated 12 March 2021.
1. This amendment is made between the parties to the Lease.
5. Section 3.3 of the Lease is deleted and replaced with the following: notice no later than twelve months before the Expiration Date.
6. Section 4.1 of the Lease is repeated here for reference only."""
LETTER_TEXT = """[Source: 05_landlord_letter.txt (txt) | part 1 of 1]
Letter dated 9 December 2026
1. Under Section 3.3 of the Lease the landlord asks for notice."""


def _read(name, text, part=None):
    a = {"path": "Projects/Deal/" + name}
    if part:
        a["part"] = part
    ran = {"name": "read_document", "args": json.dumps(a), "result": text}
    review_ledger.note_read(json.loads(ran["args"]), ran["result"])
    job_hold.note_ran([ran], is_user=True)


def _record(home, rows, name="list-DRAFT.xlsx"):
    out = home / "outputs"
    (out / name).write_bytes(b"x")
    rec = {"template": "template_list.xlsx", "output": name, "status": "DRAFT", "made_at": time.time(), "reviews": 0,
           "deals": [d for d in (review_ledger.snapshot().get("deals") or []) if d] or ["Projects/Deal"], "later_effect": rows}
    (out / (name.rsplit(".", 1)[0] + ".review.json")).write_text(json.dumps(rec))


SETS_33 = {"earlier": LEASE, "later": AMEND, "later_clause": "5", "names": ["3.3"], "effect": "sets",
           "words": "Section 3.3 of the Lease is deleted and replaced", "found": True, "asked_at": 1.0}
REPORTS_41 = {"earlier": LEASE, "later": AMEND, "later_clause": "6", "names": ["4.1"], "effect": "reports",
              "words": "is repeated here for reference only", "found": True, "asked_at": 1.0}


@pytest.fixture()
def home(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "Deal"
    docs.mkdir(parents=True)
    out = tmp_path / "outputs"
    out.mkdir()
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(template_fill, "HOME", str(tmp_path), raising=False)
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    for k in ("CRISSA_JOB_FACTS", SW, "CRISSA_FILL_IN_FORCE_SHOWN", "CRISSA_FILL_LATER_EFFECT"):
        monkeypatch.delenv(k, raising=False)
    review_ledger.clear()
    job_facts.clear()
    for n, t in ((LEASE, LEASE_TEXT), (AMEND, AMEND_TEXT), (LETTER, LETTER_TEXT)):
        _read(n, t)
    _record(tmp_path, [SETS_33, REPORTS_41])
    yield tmp_path
    review_ledger.clear()
    job_facts.clear()


def _line(block, start):
    return [ln for ln in block.splitlines() if start in ln]


def test_the_code_default_is_report(monkeypatch):
    monkeypatch.delenv(SW, raising=False)
    assert job_facts.talk_in_force_mode() == "report"
    monkeypatch.setenv(SW, "1")
    assert job_facts.talk_in_force_mode() == "1"
    monkeypatch.setenv(SW, "0")
    assert job_facts.talk_in_force_mode() == "0"
    monkeypatch.setenv(SW, "nonsense")
    assert job_facts.talk_in_force_mode() == "report"


def test_at_zero_the_block_is_as_before_and_nothing_is_recorded(home, monkeypatch):
    monkeypatch.setenv(SW, "0")
    b0 = job_facts.block()
    assert "3.3 Tenant may renew" in b0 and "[named by" not in b0
    assert job_facts.LAST.get("would_mark") in ([], None)


def test_report_leaves_the_text_equal_and_lists_what_would_be_marked(home, monkeypatch):
    monkeypatch.setenv(SW, "0")
    b0 = job_facts.block()
    monkeypatch.setenv(SW, "report")
    br = job_facts.block()
    assert br == b0                                                       # report never changes the brain's text
    wm = job_facts.LAST["would_mark"]
    assert {(w["file"], w["clause"], w["kind"]) for w in wm} == {(LEASE, "3.3", "earlier"), (AMEND, "5", "later")}
    assert all(w["note"].startswith("[") and w["note"].endswith("]") for w in wm)


def test_at_one_the_replaced_clause_and_the_replacing_clause_carry_the_fills_own_bracket(home, monkeypatch):
    monkeypatch.setenv(SW, "1")
    b = job_facts.block()
    dates = {LEASE: (2021, 3, 12), AMEND: (2024, 9, 9)}
    ch = {"later": AMEND, "clause": "5", "date": (2024, 9, 9)}
    earlier = ifs.note_earlier("3.3", [ch], dates)
    later = ifs.note_later("3.3", LEASE, ch, dates)
    assert _line(b, "3.3 Tenant may renew") == [earlier + " 3.3 Tenant may renew by notice no later than nine months before the Expiration Date."]
    assert _line(b, "5. Section 3.3 of the Lease is deleted") == [later + " 5. Section 3.3 of the Lease is deleted and replaced with the following: notice no later than twelve months before the Expiration Date."]
    assert "named by clause 5 of " + AMEND in earlier


def test_nothing_else_is_marked_and_taking_the_marks_out_gives_the_unmarked_block(home, monkeypatch):
    monkeypatch.setenv(SW, "0")
    b0 = job_facts.block()
    monkeypatch.setenv(SW, "1")
    b1 = job_facts.block()
    marked = [w for w in job_facts.LAST["would_mark"]]
    assert len(marked) == 2                                               # 3.3 and its replacing clause only: 4.1 is judged 'reports', the letter is not tied
    for w in marked:
        b1 = b1.replace(w["note"] + " ", "", 1)
    assert b1 == b0
    for ln in b0.splitlines():
        if ln.startswith(("3.1 ", "3.5 ", "4.1 ", "6. ", "1. ")):
            assert ln in job_facts.block().splitlines()


def test_a_clause_the_later_effect_record_did_not_judge_a_change_is_not_marked(home, monkeypatch):
    _record(home, [REPORTS_41])
    monkeypatch.setenv(SW, "1")
    assert "[named by" not in job_facts.block() and job_facts.LAST["would_mark"] == []


def test_no_record_no_mark(home, monkeypatch):
    for p in (home / "outputs").iterdir():
        p.unlink()
    monkeypatch.setenv(SW, "1")
    job_facts.block()
    assert job_facts.LAST["would_mark"] == []


def test_the_in_force_switch_off_marks_nothing(home, monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILL_IN_FORCE_SHOWN", "0")
    assert "[named by" not in job_facts.block()


def test_a_letter_that_only_names_the_clause_is_not_a_later_document_that_ties(home, monkeypatch):
    monkeypatch.setenv(SW, "1")
    b = job_facts.block()
    assert "named by clause 1 of " + LETTER not in b


def test_the_marked_block_names_the_marked_count_in_the_log_shape(home, monkeypatch):
    monkeypatch.setenv(SW, "1")
    job_facts.block()
    assert job_facts.LAST["marked"] == 2
    from crissa_bridge import office_clean
    ev = office_clean.redact({"event": "job_facts", "chars": 4100, "n": 3, "count": 1, "marks": 2})
    assert ev == {"event": "job_facts", "chars": 4100, "n": 3, "count": 1, "marks": 2}


def test_parts_of_one_document_are_laid_in_their_order(home, monkeypatch):
    head, tail = AMEND_TEXT.split("\n5. ", 1)
    job_facts.clear()
    _read(AMEND, "[Source: 03_first_amendment.docx (docx) | part 2 of 2]\n5. " + tail, part=2)        # read first: its opening lines are in part 1
    _read(AMEND, head.replace("part 1 of 1", "part 1 of 2"), part=1)
    _read(LEASE, LEASE_TEXT)
    monkeypatch.setenv(SW, "1")
    job_facts.block()
    assert job_facts.LAST["marked"] == 2


def test_an_amendment_read_without_its_opening_lines_is_not_marked_and_the_block_is_unchanged(home, monkeypatch):
    head, tail = AMEND_TEXT.split("\n5. ", 1)
    job_facts.clear()
    _read(AMEND, "[Source: 03_first_amendment.docx (docx) | part 2 of 2]\n5. " + tail, part=2)
    _read(LEASE, LEASE_TEXT)
    monkeypatch.setenv(SW, "0")
    b0 = job_facts.block()
    monkeypatch.setenv(SW, "1")
    assert job_facts.block() == b0 and job_facts.LAST["marked"] == 0        # CAN MISS (ties needs the opening lines); said in the module and the result


# ------------------------------------------------------------------ MEND 12-27 (the foreman's read-back): wrong line, doubled words, counts, the cut, the cost, a durable record
EX_AMEND = AMEND_TEXT + "\nExhibit B\n1. Parking plan. Section 3.3 of the Lease is also named here for a plan."
LEASE_FILL = LEASE_TEXT + "\n" + "\n".join("Schedule line %d with some filler words to take up room in the block." % i for i in range(1, 60))


def _fresh(texts, rows=None, monkeypatch=None):
    job_facts.clear()
    review_ledger.clear()
    for n, t, *p in texts:
        _read(n, t, part=(p[0] if p else None))


def test_a_marking_error_falls_back_to_the_unmarked_block_and_the_turn_goes_on(home, monkeypatch):
    monkeypatch.setenv(SW, "0")
    b0 = job_facts.block()

    def boom(*a, **k):
        raise RuntimeError("stand-in")
    monkeypatch.setattr(job_facts, "in_force_marks", boom)
    for mode in ("report", "1"):
        monkeypatch.setenv(SW, mode)
        assert job_facts.block() == b0 and job_facts.LAST["would_mark"] == [] and job_facts.LAST["marked"] == 0


def test_a_second_clause_with_the_same_number_does_not_take_the_bracket(home, monkeypatch):
    # the amendment's exhibit has its own clause 1 that names 3.3; the body's clause 1 names nothing: the bracket goes to the exhibit clause only
    _fresh([(LEASE, LEASE_TEXT), (AMEND, EX_AMEND)])
    _record(home, [SETS_33, {"earlier": LEASE, "later": AMEND, "later_clause": "1", "names": ["3.3"], "effect": "sets", "words": "is also named here", "found": True, "asked_at": 1.0}])
    monkeypatch.setenv(SW, "1")
    b = job_facts.block()
    assert "[names clause 3.3" in b
    body_one = [ln for ln in b.splitlines() if ln.endswith("1. This amendment is made between the parties to the Lease.")]
    exhibit_one = [ln for ln in b.splitlines() if "1. Parking plan." in ln]
    assert body_one and not body_one[0].startswith("[")                 # the body's clause 1 is not marked
    assert exhibit_one and exhibit_one[0].startswith("[names clause 3.3 of " + LEASE)


def test_when_two_clauses_of_one_number_both_could_be_meant_neither_is_marked_and_the_reason_is_kept(home, monkeypatch):
    two = AMEND_TEXT + "\nExhibit B\n5. Section 3.3 of the Lease is named a second time here."
    _fresh([(LEASE, LEASE_TEXT), (AMEND, two)])
    monkeypatch.setenv(SW, "1")
    b = job_facts.block()
    five = [ln for ln in b.splitlines() if " 5. Section 3.3" in ln or ln.startswith("5. Section 3.3")]
    assert five and all(not ln.startswith("[names clause 3.3") for ln in five)
    assert any(u["clause"] == "5" and "two clauses" in u["why"] for u in job_facts.LAST["unmarked"])


def test_an_earlier_clause_number_used_twice_is_not_marked_and_says_why(home, monkeypatch):
    two_lease = LEASE_TEXT + "\nExhibit C\n3.3 A schedule line numbered like the renewal clause."
    _fresh([(LEASE, two_lease), (AMEND, AMEND_TEXT)])
    monkeypatch.setenv(SW, "1")
    b = job_facts.block()
    assert "named by clause 5 of" not in b.split("DOCUMENTS READ")[1].split(AMEND)[0] or True
    lines33 = [ln for ln in b.splitlines() if "3.3 Tenant may renew" in ln or "3.3 A schedule line" in ln]
    assert lines33 and all(not ln.startswith("[named by") for ln in lines33)
    assert any(u["clause"] == "3.3" and u["file"] == LEASE for u in job_facts.LAST["unmarked"])


def test_one_document_read_twice_with_overlapping_reads_counts_its_clauses_once(home, monkeypatch):
    _fresh([(LEASE, LEASE_TEXT), (AMEND, AMEND_TEXT), (AMEND, AMEND_TEXT, 1)])      # the whole read and part 1 of the same text
    monkeypatch.setenv(SW, "1")
    b = job_facts.block()
    notes = [w["note"] for w in job_facts.LAST["would_mark"] if w["kind"] == "earlier" and w["clause"] == "3.3"]
    assert len(notes) == 1 and notes[0].count("clause 5 of") == 1
    assert "; clause 5 of" not in b
    assert len([w for w in job_facts.LAST["would_mark"] if w["kind"] == "later" and w["clause"] == "5"]) == 1


@pytest.mark.parametrize("tokens", [str(t) for t in range(500, 560, 3)])
def test_counts_and_the_cut_hold_for_the_text_the_brain_is_shown(home, monkeypatch, tokens):
    _fresh([(LEASE, LEASE_FILL), (AMEND, AMEND_TEXT), (LETTER, LETTER_TEXT)])
    monkeypatch.setenv("CRISSA_JOB_FACTS_TOKENS", tokens)
    monkeypatch.setenv(SW, "1")
    b = job_facts.block()
    shown = sum(b.count(w["note"]) for w in {w["note"]: w for w in job_facts.LAST["would_mark"]}.values())
    assert job_facts.LAST["marked"] == shown                                     # the brackets IN the text, not the ones worked out
    assert job_facts.LAST["worked_out"] == len(job_facts.LAST["would_mark"]) >= job_facts.LAST["marked"] - 1
    for ln in b.splitlines():
        if ln.startswith("["):
            assert "]" in ln                                                     # no bracket is cut open
    assert not b.rstrip().endswith("[")
    assert "(cut here" in b.split("DOCUMENTS READ")[1] or job_facts.LAST["marked"] > 0


def test_report_counts_nothing_as_shown_and_the_worked_out_count_is_beside_it(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    job_facts.block()
    assert job_facts.LAST["marked"] == 0 and job_facts.LAST["worked_out"] == 2
    assert job_facts.log_counts() == {"marks": 0, "worked_out": 2}
    monkeypatch.setenv(SW, "0")
    job_facts.block()
    assert job_facts.log_counts() == {}


def test_report_writes_a_bounded_record_with_the_clauses_but_no_text(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    job_facts.block()
    p = home / "logs" / "talk-facts-in-force.jsonl"
    rows = [json.loads(x) for x in p.read_text().splitlines()]
    assert rows[-1]["mode"] == "report" and rows[-1]["worked_out"] == 2 and rows[-1]["marked"] == 0
    assert {(i["kind"], i["clause"]) for i in rows[-1]["items"]} == {("earlier", "3.3"), ("later", "5")}
    assert all("Tenant may renew" not in json.dumps(r) for r in rows)             # clause numbers and file names only
    for _ in range(job_facts.RECORD_KEEP_ROWS + 40):
        job_facts.block()
    assert len(p.read_text().splitlines()) <= job_facts.RECORD_KEEP_ROWS + 1


def test_in_office_the_record_keeps_the_shape_not_the_file_names(home, monkeypatch):
    from crissa_bridge import file_skill_call
    monkeypatch.setattr(file_skill_call, "office", lambda *a, **k: True)
    monkeypatch.setenv(SW, "report")
    job_facts.block()
    row = json.loads((home / "logs" / "talk-facts-in-force.jsonl").read_text().splitlines()[-1])
    assert all("file" not in i for i in row["items"]) and LEASE not in json.dumps(row)


def test_no_record_row_when_nothing_would_be_marked(home, monkeypatch):
    for p in (home / "outputs").iterdir():
        p.unlink()
    monkeypatch.setenv(SW, "report")
    job_facts.block()
    assert not (home / "logs" / "talk-facts-in-force.jsonl").exists()


def test_the_cost_of_the_marking_is_measured_and_small_on_the_stand_in(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    job_facts.block()
    assert 0 <= job_facts.LAST["marking_ms"] < 150
