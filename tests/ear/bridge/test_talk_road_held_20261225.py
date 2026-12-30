"""12-25 (build 31, S19 talk-road-held-list). Invented text only; a stand-in brain, no port.
The fault (round r47, 7 of 12 runs with CRISSA_TALK_REFILL_ONE_ROAD on): a list the check still held, its two fix rounds used up: the road
refused EVERY call with 'send them again after the fix round has ended' but no round would come (0 of 28 note edits written); the road took
the NEWEST list a job made, a list the brain had built by itself, and the person's notes went nowhere; and the brain's own job start made a
whole fresh fill beside a list the check had cleared.
(a) at the cap a 1 to 3 row edit of rows the check does not hold is written; (b) no sentence points to a round that will not come;
(c) the list is the one the person works on, by the records' structure; (d) no whole fresh fill beside a cleared list unless the User names a new file."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_quote_20261224 as LQ  # noqa: E402
import test_fill_fix_rows_20261224 as FR  # noqa: E402
import test_talk_refill_20261225 as TR  # noqa: E402
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from test_fill_fix_rows_20261224 import law  # noqa: E402,F401
from crissa_bridge import display_call, job_chain, job_queue  # noqa: E402

SW = "CRISSA_TALK_REFILL_ONE_ROAD"
HELD = ["finding_4", "finding_6", "finding_8"]
NOTES = ["note_3", "note_4", "note_6", "note_7"]


@pytest.fixture(autouse=True)
def _no_bulk(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")


def _records(law):
    return {p.name[:-len(".review.json")]: json.loads(p.read_text()) for p in (law / "outputs").glob("*.review.json")}


def _check(law):
    from crissa_bridge import review_call
    review_call.run("review_deliverable", {"deliverable": TR._latest(law)["output"]})        # S24 r2: an edit is a new copy, so the newest list is the one checked
    return TR._latest(law)


def _capped(law, monkeypatch):
    """A list a job made, held on three rows, both fix rounds used."""
    rec = TR._made(law, monkeypatch)
    rec["fix_rows"] = {"round": 2, "from": "x", "fixed": [], "held": []}
    p = next(q for q in (law / "outputs").glob("*.review.json") if json.loads(q.read_text())["made_at"] == rec["made_at"])
    p.write_text(json.dumps(rec))
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    return rec


# ------------------------------------------------------------------ (a) at the cap a small edit of rows the check does not hold is written
def test_at_the_cap_one_note_on_a_row_the_check_does_not_hold_is_written(law, monkeypatch):
    rec = _capped(law, monkeypatch)
    old = TR._vals(rec)
    started = []
    monkeypatch.setattr(job_chain, "start_fill_job", lambda *a, **k: started.append(1))
    out = TR._talk({"note_3": "Client to confirm with the other side."})
    assert started == [] and "changes 1 row(s) on it, note_3" in out and "Wrote" in out, out
    assert "the list stays a DRAFT" in out
    new = _check(law)
    b = TR._vals(new)
    assert sorted(k for k in old if old[k] != b[k]) == ["note_3"] and b["note_3"] == "Client to confirm with the other side."
    assert new["talk_edit"]["rows"] == ["note_3"] and new["talk_edit"]["on"].startswith("il-")
    assert sorted(r["field"] for r in new["last_reasons"]) == HELD            # the check still holds the same three rows
    assert not new["status"].startswith("CHECKED")
    assert new["fix_rows"]["round"] == 2                                         # the cap does not start again


def test_at_the_cap_the_edits_add_up_and_the_fourth_is_refused_in_true_words(law, monkeypatch):
    _capped(law, monkeypatch)
    for i in (1, 2, 3):
        out = TR._talk({NOTES[i - 1]: "Note %d by the User." % i})
        assert "Wrote" in out, out
    last = TR._latest(law)
    assert last["talk_edit"]["rows"] == ["note_3", "note_4", "note_6"]
    assert [v for k, v in TR._vals(last).items() if k.startswith("note_") and v.endswith("by the User.")] and \
        sum(1 for k, v in TR._vals(last).items() if v.endswith("by the User.")) == 3
    before = TR._outputs(law)
    out = TR._talk({"note_7": "A fourth."})
    assert TR._outputs(law) == before and "Nothing was written" in out and "at most 3 rows in all" in out
    assert "after the fix round has ended" not in out


def test_at_the_cap_a_call_that_includes_a_held_row_writes_nothing_and_says_so(law, monkeypatch):
    _capped(law, monkeypatch)
    before = TR._outputs(law)
    out = TR._talk({"finding_4": "Meets, from memory.", "note_3": "A note."})
    assert TR._outputs(law) == before
    assert "finding_4" in out and "a held row is not changed by a call" in out and "no further fix round will run" in out
    assert "after the fix round has ended" not in out and "send them again" not in out


def test_at_the_cap_more_than_three_cells_write_nothing(law, monkeypatch):
    _capped(law, monkeypatch)
    before = TR._outputs(law)
    out = TR._talk({NOTES[i - 1]: "x%d" % i for i in (1, 2, 3, 4)})
    assert TR._outputs(law) == before and "Nothing was written" in out and "4 row(s) that differ" in out


def test_no_round_can_start_so_a_small_edit_is_written_and_no_sentence_promises_one(law, monkeypatch):
    rec = TR._made(law, monkeypatch)                                           # rounds left, but the job queue cannot start one
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    monkeypatch.setattr(job_chain, "start_fill_job", lambda *a, **k: None)
    out = TR._talk({"note_4": "A note."})
    assert "Wrote" in out and "changes 1 row(s) on it, note_4" in out, out
    assert "after the fix round has ended" not in out


def test_a_round_that_is_coming_still_says_so_and_bounds_the_rows_sent_again(law, monkeypatch):
    rec = TR._made(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    monkeypatch.setattr(job_chain, "start_fill_job", lambda src, name="": "Started job-9.")
    before = TR._outputs(law)
    out = TR._talk(dict(TR._vals(rec), finding_4="Meets.", note_3="A note."))
    assert TR._outputs(law) == before and "Started job-9." in out
    assert "after the fix round has ended they can be sent again, at most 3 rows in all" in out


def test_a_cleared_list_still_takes_twelve_of_twelve_edits_and_stays_checked(law, monkeypatch):
    rec = TR._clean(law, monkeypatch)
    old = TR._vals(rec)
    for i, f in enumerate(("finding_3", "finding_4", "finding_6")):
        out = TR._talk({f: old[f] + " Edit %d." % i})
        assert "Wrote" in out, out
        last = _check(law)
        assert last["talk_edit"]["count"] == i + 1 and last["last_reasons"] == [], last.get("last_reasons")
    assert any(p.name.endswith("CHECKED.xlsx") for p in (law / "outputs").iterdir())


# ------------------------------------------------------------------ (c) the list the person is working on
def _second_list(law, monkeypatch, name):
    """A list the brain made by its own fresh fill (no fix round, no talk edit behind it): held, newer than the first."""
    FR._go(law, monkeypatch, args=dict(FR.ARGS, output_name=name))
    return TR._latest(law)


def test_two_open_lists_and_a_call_that_names_none_get_the_two_names_and_nothing_is_written(law, monkeypatch):
    first = TR._clean(law, monkeypatch)
    second = _second_list(law, monkeypatch, "plain")
    assert second["made_at"] > first["made_at"]
    before = TR._outputs(law)
    out = TR._talk({"note_3": "A note."})
    assert TR._outputs(law) == before
    assert out.startswith("More than one list made from this template is open") and "plain" in out and "il-" in out
    assert "no job was started" in out and "file name" in out


def test_naming_the_list_by_its_file_name_edits_that_list(law, monkeypatch):
    first = TR._clean(law, monkeypatch)
    _second_list(law, monkeypatch, "plain")
    name = first.get("checked_file") or first["output"]
    out = TR._talk({"note_3": "A note."}, template=name)
    assert "Wrote" in out and "changes 1 row(s) on it, note_3" in out, out
    new = TR._latest(law)
    a, b = TR._vals(first), TR._vals(new)
    assert sorted(k for k in a if a[k] != b[k]) == ["note_3"] and new["talk_edit"]["on"].startswith("il-")


def test_the_edit_chain_follows_the_list_it_was_made_on_whatever_a_newer_list_is(law, monkeypatch):
    first = TR._clean(law, monkeypatch)
    old = TR._vals(first)
    TR._talk({"note_3": "First note."})
    edited = TR._latest(law)
    _second_list(law, monkeypatch, "plain")                                 # the brain builds its own list afterwards (r47B1-nda-3)
    out = TR._talk({"note_4": "Second note."})
    assert "Wrote" in out and "In all 2 row(s) of this list have been changed" in out, out
    new = TR._latest(law)
    assert new["talk_edit"]["rows"] == ["note_3", "note_4"] and new["talk_edit"]["from"] == edited["talk_edit"]["from"]
    b = TR._vals(new)
    assert b["note_3"] == "First note." and b["note_4"] == "Second note." and sorted(k for k in old if old[k] != b[k]) == ["note_3", "note_4"]
    again = TR._talk({"note_6": "Third note."})
    assert "In all 3 row(s)" in again
    assert "Nothing was written" in TR._talk({"note_7": "Fourth."})


def test_one_list_is_one_list_a_fix_round_child_does_not_make_two(law, monkeypatch):
    rec = TR._made(law, monkeypatch)
    out = law / "outputs"
    child = json.loads((out / "il-DRAFT.review.json").read_text())             # the shape of r47: v1, then v2 made by a fix round from v1
    child.update(output="il-v2-DRAFT.xlsx", made_at=float(rec["made_at"]) + 5, fix_rows={"round": 1, "from": "il-DRAFT", "fixed": HELD, "held": []})
    (out / "il-v2-DRAFT.review.json").write_text(json.dumps(child))
    src = law / "documents" / "issues.xlsx"
    by_key, tails = job_chain._template_lists(src)
    assert len(by_key) == 2 and tails == ["il-v2-DRAFT"]
    stem, r, ask = job_chain.pick_list(src)
    assert ask is None and stem == "il-v2-DRAFT" and r["fix_rows"]["round"] == 1


def test_a_record_written_again_under_its_own_name_is_one_list(law, monkeypatch):
    TR._made(law, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    FR._go(law, monkeypatch, answers=[{k: LQ.BAR[k] for k in HELD}])           # the fix round of the test world re-writes il-DRAFT in place
    stem, r, ask = job_chain.pick_list(law / "documents" / "issues.xlsx")
    assert ask is None and r["fix_rows"]["round"] == 1


# ------------------------------------------------------------------ (d) no whole fresh fill beside a cleared list by the back door
def _start(name=None):
    args = dict(FR.ARGS)
    args.pop("output_name", None)
    if name:
        args["output_name"] = name
    return job_queue.run("start_background_job", {"kind": "helpers", "args": args})


def test_a_job_start_beside_a_cleared_list_is_refused_with_the_roads_sentence(law, monkeypatch):
    TR._clean(law, monkeypatch)
    TR._words(monkeypatch, "Please rewrite every row so the wording is shorter and plainer.")
    job_queue.reset_turn_starts()
    assert "The check has cleared this list" in TR._talk({n: "x %s" % n for n in NOTES})     # b31 12-29: the guard stands in the turn of a refused rewrite
    n = len(TR._jobs())
    out = _start()
    assert out.startswith("NOT STARTED") and "the check has cleared it" in out and "That list is kept" in out and len(TR._jobs()) == n
    out = _start("issue-list-plain")                                       # a name the brain chose, not the User's
    assert out.startswith("NOT STARTED") and len(TR._jobs()) == n


def test_the_user_naming_a_new_list_lets_the_job_start(law, monkeypatch):
    TR._clean(law, monkeypatch)
    TR._words(monkeypatch, "Make me a new list called plain-version from the documents.")
    n = len(TR._jobs())
    out = _start("plain-version")
    assert "Started" in out and len(TR._jobs()) == n + 1


def test_the_switch_off_and_a_held_list_start_as_before(law, monkeypatch):
    TR._clean(law, monkeypatch)
    TR._words(monkeypatch, "Redo it, plain words.")
    monkeypatch.setenv(SW, "0")
    assert "Started" in _start("whatever")
    monkeypatch.setenv(SW, "1")
    for p in (law / "outputs").iterdir():
        p.unlink()
    TR._made(law, monkeypatch)                                              # a held list: not a cleared one
    assert "Started" in _start("another")


def test_the_roads_own_fix_round_start_is_never_refused_by_a_cleared_list(law, monkeypatch):
    TR._clean(law, monkeypatch)                                             # a cleared list exists ...
    _second_list(law, monkeypatch, "plain")                                 # ... and a held one: its fix round is the system's start
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    TR._words(monkeypatch, "Is it checked now?")
    src = law / "documents" / "issues.xlsx"
    line, why = job_chain.start_fix_round(src, "")
    assert line and "Started" in line, why
