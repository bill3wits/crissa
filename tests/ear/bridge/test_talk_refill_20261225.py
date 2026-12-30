"""12-25 (build 31, S12 talk-refill). Invented text only; a stand-in brain, no port.
The fault (r42B2-lease-1 v3, r42B2-nda-3 v4): fill_template called in a talk turn for a list a job had made re-wrote the WHOLE list from the
brain's memory, none of the job's row block with it; rows that were right changed, rows moved, and the check proved only that the quoted
words were real at the cited clause.

CRISSA_TALK_REFILL_ONE_ROAD (code default 0 = the call writes the list it is given, as before): the latest list of the template in the
outputs folder was made by a job -> the rows the check held go through the job's own fix round; a call that sends more than three rows that
differ from the list writes nothing; up to three differing rows change exactly those rows on top of the job's list."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
import test_fill_fix_rows_20261224 as FR  # noqa: E402
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from crissa_bridge import display_call, helpers_call, job_chain, job_queue, template_fill  # noqa: E402

law = FR.law
SW = "CRISSA_TALK_REFILL_ONE_ROAD"


@pytest.fixture(autouse=True)
def _no_bulk(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")        # the road of 12-18 (half the fields or more starts a whole job) is not this file's subject


def _talk(values: dict, template: str = "issues.xlsx", **extra) -> str:
    """One fill_template call of a talk turn, through the bridge's own dispatch."""
    calls = type("C", (), {"done": lambda self: [{"id": "c1", "name": "fill_template", "args": json.dumps({"template_path": template, "values": values, "output_name": "talk-fill", **extra})}]})()
    return display_call.run(calls, "")[0]["result"]


def _outputs(jc) -> list:
    return sorted(p.name for p in (jc / "outputs").iterdir())


def _latest(jc) -> dict:
    recs = [json.loads(p.read_text()) for p in (jc / "outputs").glob("*.review.json")]
    return max(recs, key=lambda r: float(r["made_at"]))


def _vals(rec) -> dict:
    return {f["name"]: f["value"] for f in rec["fields"]}


def _made(law, monkeypatch, on=True, first=None):
    """A list made by the job: held (three rows, NO QUOTE) by default."""
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    monkeypatch.setenv(SW, "1" if on else "0")
    FR._go(law, monkeypatch, first=first)
    return _latest(law)


def _clean(law, monkeypatch, on=True):
    return _made(law, monkeypatch, on, first=LQ._values())


# ------------------------------------------------------------------ the marker and the switch
def test_the_job_records_that_it_made_the_list_only_with_the_switch_on(law, monkeypatch):
    on = _made(law, monkeypatch, True)
    assert on["made_by"] == "job" and job_chain.job_made(on)
    off = _made(law, monkeypatch, False)
    assert "made_by" not in off
    assert job_chain.job_made(off)                         # a record of before: the readers' lists a job's fill leaves


def test_switch_off_is_the_code_default_and_the_plan_is_nothing(law, monkeypatch):
    monkeypatch.delenv(SW, raising=False)
    assert not job_chain.talk_refill_on()
    _made(law, monkeypatch, False)
    assert job_chain.talk_refill({"template_path": "issues.xlsx", "values": {"finding_3": "x"}}) is None


def test_the_job_road_is_the_same_to_the_character_with_the_switch_off_and_on(law, monkeypatch):
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    monkeypatch.setenv(SW, "0")
    fills0, _f0, _s0, _st0 = FR._go(law, monkeypatch)
    rec0 = _latest(law)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    ans = [{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}]
    for p in (law / "outputs").iterdir():                              # b31 12-29: a new job never takes a name that is there; each arm starts clean
        p.unlink()
    _f, fixes0, _s, _st = FR._go(law, monkeypatch, answers=[dict(a) for a in ans])
    fixrec0 = _latest(law)
    for p in (law / "outputs").iterdir():
        p.unlink()
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    monkeypatch.setenv(SW, "1")
    fills1, _f1, _s1, _st1 = FR._go(law, monkeypatch)
    rec1 = _latest(law)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    for p in (law / "outputs").iterdir():
        p.unlink()
    _f, fixes1, _s, _st = FR._go(law, monkeypatch, answers=[dict(a) for a in ans])
    fixrec1 = _latest(law)
    assert fills0 == fills1 and fixes0 == fixes1                       # every ask, system text and user text, letter for letter
    for a, b in ((rec0, rec1), (fixrec0, fixrec1)):
        assert _vals(a) == _vals(b) and a["status"] == b["status"] and a["last_flags"] == b["last_flags"]
        assert {k for k in b if k not in a} == {"made_by"}


# ------------------------------------------------------------------ a talk call that re-writes rows the check had not held
def test_a_call_that_rewrites_the_unheld_rows_of_a_clean_list_writes_nothing(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    assert rec["last_reasons"] == []
    before = _outputs(law)
    v = {f: "Meets. A free re-write of the row from memory, no clause quoted." for f in ("finding_3", "finding_4", "finding_6", "finding_7", "finding_8")}
    out = _talk(v)
    assert _outputs(law) == before                                      # nothing written
    assert "Nothing was written" in out and "5 row(s) that differ" in out
    assert all(f in out for f in v) and "at most 3 rows in all" in out


def test_with_the_switch_off_the_same_call_writes_the_whole_list_as_before(law, monkeypatch):
    _clean(law, monkeypatch, on=False)
    before = _outputs(law)
    v = {f: "Meets. A free re-write of the row from memory, no clause quoted." for f in ("finding_3", "finding_4", "finding_6", "finding_7", "finding_8")}
    old = _vals(_latest(law))
    out = _talk(dict(old, **v))
    assert "Wrote" in out and _outputs(law) != before
    new = _latest(law)
    assert [k for k in _vals(new) if _vals(new)[k] != old[k]] and "talk_edit" not in new and "made_by" not in new


def test_rows_moved_between_rows_write_nothing(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    old = _vals(rec)
    moved = dict(old, finding_3=old["finding_4"], finding_4=old["finding_6"], finding_6=old["finding_7"], finding_7=old["finding_8"], finding_8=old["finding_3"])
    before = _outputs(law)
    out = _talk(moved)
    assert _outputs(law) == before and "Nothing was written" in out and "5 row(s) that differ" in out


# ------------------------------------------------------------------ the held rows go through the job's fix round, row block and all
def test_a_call_for_held_rows_starts_the_fix_round_and_writes_no_list_of_its_own(law, monkeypatch):
    rec = _made(law, monkeypatch)
    assert sorted(r["field"] for r in rec["last_reasons"]) == ["finding_4", "finding_6", "finding_8"]
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    started = []
    monkeypatch.setattr(job_chain, "start_fill_job", lambda src, name="": (started.append(Path(src).name), "Started job-9.")[1])
    before = _outputs(law)
    v = dict(_vals(rec), finding_4="Meets, from memory.", finding_6="Meets, from memory.", finding_3="A row the check had not held.")
    out = _talk(v)
    assert started == ["issues.xlsx"] and _outputs(law) == before
    assert "finding_4, finding_6, finding_8" in out and "fix round" in out and "Started job-9." in out
    assert "not used" in out and "finding_3" in out and "were not written" in out        # the unheld row is named, not written


def test_the_fix_round_started_from_talk_asks_the_held_rows_with_their_clause_lines(law, monkeypatch):
    rec = _made(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    fills, fixes = [], []
    monkeypatch.setattr(helpers_call, "ask_brain", FR._brain(law / "documents", fills, fixes, LQ._values(),
                                                            [{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}]))
    out = _talk(dict(_vals(rec), finding_4="Meets, from memory."))
    assert "Started" in out
    job_queue.drain()
    assert fills == [] and len(fixes) == 1
    u = fixes[0][1]
    assert "FIX THESE ROWS" in u and u.count("\n- finding_") == 3 and "Clause 11.1 reads (msa.docx): " in u
    new = _latest(law)
    a, b = _vals(rec), _vals(new)
    assert sorted(k for k in a if a[k] != b[k]) == ["finding_4", "finding_6", "finding_8"]
    assert b["finding_4"] == LQ.BAR["finding_4"] and new["fix_rows"]["round"] == 1


def test_after_two_fix_rounds_the_call_names_the_rows_and_starts_nothing(law, monkeypatch):
    rec = _made(law, monkeypatch)
    rec["fix_rows"] = {"round": 2}
    p = next(q for q in (law / "outputs").glob("*.review.json") if json.loads(q.read_text())["made_at"] == rec["made_at"])
    p.write_text(json.dumps(rec))
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    started = []
    monkeypatch.setattr(job_chain, "start_fill_job", lambda *a, **k: started.append(1))
    out = _talk(dict(_vals(rec), finding_4="Meets, from memory."))
    assert started == [] and "still holds 3 row(s) after 2 fix rounds" in out


# ------------------------------------------------------------------ a person's own change of a row
def test_one_changed_row_changes_that_row_only_and_keeps_every_other_row_of_the_job(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    old = _vals(rec)
    new_text = LQ.BAR["finding_3"].replace("twelve months", "eighteen months")
    out = _talk({"finding_3": new_text})                                # a partial call: one field only
    assert out.startswith("The list ") and "changes 1 row(s) on it, finding_3" in out and "Wrote" in out
    new = _latest(law)
    b = _vals(new)
    assert sorted(k for k in old if old[k] != b[k]) == ["finding_3"] and b["finding_3"] == new_text
    assert len(b) == len(old)          # no field lost by the partial call
    assert new["talk_edit"]["rows"] == ["finding_3"] and new["talk_edit"]["from"].startswith("il-")
    assert new["made_by"] == "job" and new["reads"] and len(new["reads"]) >= len(rec["reads"])
    assert new.get("clause_shown") == rec.get("clause_shown") and new.get("readers") == rec.get("readers")
    assert new["deal"] == rec["deal"]


def test_three_changed_rows_are_the_most_a_call_may_change_and_four_write_nothing(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    old = _vals(rec)
    three = {f: old[f] + " Added by the User." for f in ("finding_3", "finding_4", "finding_6")}
    out = _talk(three)
    assert "changes 3 row(s)" in out and sorted(k for k in old if _vals(_latest(law))[k] != old[k]) == ["finding_3", "finding_4", "finding_6"]
    before = _outputs(law)
    four = {f: old[f] + " Again." for f in ("finding_3", "finding_4", "finding_6", "finding_7")}
    out = _talk(four)
    assert _outputs(law) == before and "Nothing was written" in out and "4 row(s) that differ" in out


def test_a_call_that_sends_only_what_the_list_already_holds_writes_nothing(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    before = _outputs(law)
    out = _talk(dict(_vals(rec)))
    assert _outputs(law) == before and "already in the list" in out


def test_a_list_the_talk_turn_made_itself_is_not_this_roads(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    LQ._issues(law)
    RL._docx(law / "documents" / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    out = _talk(LQ._values())                                              # no job list for this template: the call goes on as it always did
    assert "Wrote" in out and "talk_edit" not in _latest(law) and "made_by" not in _latest(law)


# ------------------------------------------------------------------ cause 1 (r43B1-nda-1): the base of a correction is the job's last full list
def test_a_partial_list_a_talk_turn_wrote_is_never_the_base_of_the_fix_round(law, monkeypatch):
    rec = _made(law, monkeypatch)                                      # the job's list: held on three rows
    base_vals = _vals(rec)
    monkeypatch.setenv(SW, "0")
    _talk({"finding_4": "Meets, from memory."}, allow_unfilled=True)       # the old road wrote a list of one value (the partial list of r43B1-nda-1 v2)
    partial = _latest(law)
    assert partial["made_at"] != rec["made_at"] and not job_chain.job_made(partial)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    src = law / "documents" / "issues.xlsx"
    fields = job_chain._placeholders("issues.xlsx")
    monkeypatch.setenv(SW, "0")
    h0 = job_chain.held_draft({"template": "issues.xlsx"}, "issues.xlsx", None, fields)
    monkeypatch.setenv(SW, "1")
    h1 = job_chain.held_draft({"template": "issues.xlsx"}, "issues.xlsx", None, fields)
    assert h1 is not None and h1["held"] == base_vals and h1["file"].startswith("il-")
    assert h0 is None or h0["held"] != base_vals                       # before: the partial list was the base


def test_a_second_call_after_a_partial_list_is_still_a_correction_of_the_job_list(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    monkeypatch.setenv(SW, "0")
    _talk({"finding_4": "Meets, from memory."}, allow_unfilled=True)       # a partial list written the old way
    monkeypatch.setenv(SW, "1")
    before = _outputs(law)
    out = _talk({"finding_3": "Meets. Another."})
    assert "changes 1 row(s) on it, finding_3" in out
    new = _latest(law)
    old = _vals(rec)
    assert sorted(k for k in old if _vals(new)[k] != old[k]) == ["finding_3"]       # every other row is the JOB's, not the partial list's


# ------------------------------------------------------------------ cause 2 (r43B1-nda-1 v3): a table of rows that all read Not stated does not clear
def test_a_list_of_rows_that_all_read_not_stated_is_held_row_by_row(law, monkeypatch):
    fields = job_chain._placeholders("issues.xlsx")
    allns = {f: "Not stated" for f in fields}
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    FR._go(law, monkeypatch, first=allns)
    rec = _latest(law)
    assert {v for v in _vals(rec).values()} == {"Not stated"}
    assert rec["last_reasons"], "a list that says nothing is not clear"
    kinds = {r["kind"] for r in rec["last_reasons"]}
    assert "NO QUOTE" in kinds and not rec["status"].startswith("CHECKED")


def test_a_list_with_one_clause_cited_is_judged_as_before(law, monkeypatch):
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    FR._go(law, monkeypatch, first=LQ._values())
    assert _latest(law)["last_reasons"] == []


# ------------------------------------------------------------------ follow-up 12-25: the bound is cumulative, a talk-edited cell is marked, one key tells the list
def test_the_bound_is_cumulative_over_every_call_since_the_job_made_the_list(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    old = _vals(rec)
    _talk({f: old[f] + " One." for f in ("finding_3", "finding_4", "finding_6")})
    first = _latest(law)
    assert first["talk_edit"]["rows"] == ["finding_3", "finding_4", "finding_6"] and first["talk_edit"]["count"] == 3
    assert job_chain.job_made(first)                                       # on purpose: the next call starts from it, and counts what it holds
    before = _outputs(law)
    out = _talk({"finding_7": old["finding_7"] + " Two."})
    assert _outputs(law) == before and "Nothing was written" in out
    assert "3 row(s) were already changed in conversation: finding_3, finding_4, finding_6" in out and "at most 3 rows in all" in out
    out = _talk({"finding_3": old["finding_3"] + " Three."})              # a row already counted costs nothing more
    assert "In all 3 row(s) of this list have been changed in conversation" in out
    again = _latest(law)
    assert again["talk_edit"]["rows"] == ["finding_3", "finding_4", "finding_6"] and again["talk_edit"]["from"] == first["talk_edit"]["from"]


def test_five_calls_cannot_rewrite_the_list(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    old = _vals(rec)
    for f in ("finding_3", "finding_4", "finding_6", "finding_7", "finding_8"):
        _talk({f: old[f] + " Edit."})
    new = _vals(_latest(law))
    assert sorted(k for k in old if new[k] != old[k]) == ["finding_3", "finding_4", "finding_6"]


def test_a_talk_edited_cell_is_starred_with_its_footnote_and_the_date(law, monkeypatch):
    monkeypatch.setenv("CRISSA_DRAFT_MARKS", "1")
    rec = _clean(law, monkeypatch)
    old = _vals(rec)
    _talk({"finding_3": old["finding_3"] + " Edited."})
    new = _latest(law)
    f3 = next(f for f in new["fields"] if f["name"] == "finding_3")
    assert f3["starred"] is True and f3["mark"] == "talk" and f3["shown"].endswith("*")
    day = __import__("time").strftime("%Y-%m-%d")
    assert f3["footnote"] == "* Liability cap: Finding: changed in conversation on %s; the job wrote the other rows." % day
    assert new["talk_edit"]["dates"] == {"finding_3": day}
    f4 = next(f for f in new["fields"] if f["name"] == "finding_4")
    assert not f4.get("starred") or f4.get("mark") != "talk"
    assert [f["name"] for f in new["fields"] if f.get("mark") == "talk"] == ["finding_3"]
    assert any("changed in conversation on " + day in n for n in (new.get("marks") or {}).get("notes", []))
    import zipfile                                                         # what a reader of the CHECKED file sees: the star on the cell, the footnote in the notes
    from crissa_bridge import review_call
    res = review_call.run("review_deliverable", {"deliverable": "talk-fill-DRAFT.xlsx"})
    assert "CHECKED" in res
    checked = sorted((law / "outputs").glob("talk-fill*CHECKED.xlsx")) or sorted((law / "outputs").glob("talk-fill*.xlsx"))
    text = " ".join(zipfile.ZipFile(checked[-1]).read(n).decode("utf-8", "ignore") for n in zipfile.ZipFile(checked[-1]).namelist() if n.endswith(".xml"))
    assert "Edited.*" in text and "changed in conversation on " + day in text and checked[-1].name.endswith("CHECKED.xlsx")


def test_a_pure_job_list_has_no_talk_edit_key_and_an_edited_one_has_it(law, monkeypatch):
    rec = _clean(law, monkeypatch)
    assert "talk_edit" not in rec
    _talk({"finding_3": "Meets. One row."})
    assert _latest(law)["talk_edit"]["count"] == 1


# ------------------------------------------------------------------ round 3: the road's own start, one job a template, the road runs first
def _words(monkeypatch, text):
    monkeypatch.setitem(display_call._ASKED, "t", text)


def _jobs():
    return [j for j in job_queue._all() if j.get("kind") == "helpers"]


def test_the_roads_own_start_is_not_a_duplicate_of_the_job_that_has_just_finished(law, monkeypatch):
    rec = _made(law, monkeypatch)                                        # the job finished a moment ago: the duplicate guard's window is open
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    _words(monkeypatch, "Is it checked now?")                            # the words of the turn carry no instruction
    n = len(_jobs())
    out = _talk(dict(_vals(rec), finding_4="Meets, from memory."))
    assert "Started" in out and len(_jobs()) == n + 1, out
    assert "no new job was started" not in out.lower() and "may already be running" not in out
    # the brain's OWN start on those words is still refused (the guard is unchanged)
    again = job_queue.run("start_background_job", {"kind": "helpers", "args": dict(FR.ARGS, output_name="other")})
    assert again.startswith("NOT STARTED") or "Started" not in again


def test_while_a_job_for_the_template_is_queued_the_road_starts_none_and_says_why(law, monkeypatch):
    rec = _made(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    _words(monkeypatch, "Is it checked now?")
    first = job_queue.enqueue("helpers", dict(FR.ARGS, output_name="running-one"))
    n = len(_jobs())
    out = _talk(dict(_vals(rec), finding_4="Meets, from memory."))
    assert len(_jobs()) == n and ("job %s" % first) in out.replace("The job ", "job ") and "still queued" in out
    assert "may already be running" not in out


def test_one_fill_job_a_template_whatever_the_output_name_and_the_words(law, monkeypatch):
    _made(law, monkeypatch)
    _words(monkeypatch, "Fix it please and fill it again")                # an instruction: the words guard stands aside
    first = job_queue.enqueue("helpers", dict(FR.ARGS, output_name="issue-list-filled-v2"))
    monkeypatch.setenv(SW, "0")
    n = len(_jobs())
    out = job_queue.run("start_background_job", {"kind": "helpers", "args": dict(FR.ARGS, output_name="issue-list-fixed")})
    assert out.startswith("NOT STARTED") and "still queued" in out and len(_jobs()) == n      # b31 S108: at every value (before: a second job at once, r44B1-lease-1); at 0 the one-job guard's own text
    monkeypatch.setenv(SW, "1")
    n = len(_jobs())
    out = job_queue.run("start_background_job", {"kind": "helpers", "args": dict(FR.ARGS, output_name="issue-list-third")})
    assert out.startswith("NOT STARTED") and "is queued (waiting to start)" in out and len(_jobs()) == n


def test_a_call_that_sends_most_fields_for_a_cleared_list_writes_nothing_and_starts_nothing(law, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "1")                     # the road of 12-18 is ON: the talk road still runs first
    rec = _clean(law, monkeypatch)
    old = _vals(rec)
    before, n = _outputs(law), len(_jobs())
    out = _talk({k: v + " Rewritten." for k, v in old.items()})
    assert _outputs(law) == before and len(_jobs()) == n
    assert "The check has cleared this list" in out and "A new list from the documents is made by start_background_job when the User asks for one" in out
    monkeypatch.setenv(SW, "0")                                            # switch off: the call becomes a whole new job, as before
    out = _talk({k: v + " Rewritten." for k, v in old.items()})
    assert "background job" in out and len(_jobs()) == n + 1
