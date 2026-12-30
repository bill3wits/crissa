"""12-29 (build 31, open item 4: a fill job took several turns to start). Invented text only; a stand-in brain, no port.
The fault (live 12-29): a list the check had cleared, made on another day, refused every start whose output name was not in the User's words
of that turn; the name the refusal showed was the last by file name, not the newest. Now: the start is refused only in the turn in which the
talk road has just refused a rewrite of that cleared list (S19 d); a name that is taken is given a fresh one when the job is filed."""
from __future__ import annotations

import hashlib
import json
import sys
import threading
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
from crissa_bridge import job_chain, job_queue, template_fill  # noqa: E402

SW = "CRISSA_TALK_REFILL_ONE_ROAD"
ASK = "so we need to fill in the list for these papers. Can you pull that out of the folder?"
MORE_THAN_THREE = {n: "x %s" % n for n in ("note_3", "note_4", "note_6", "note_7")}


@pytest.fixture(autouse=True)
def _turn(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")
    job_queue.reset_turn_starts()
    yield
    job_queue.reset_turn_starts()


def _start(name=None):
    args = dict(FR.ARGS)
    args.pop("output_name", None)
    if name is not None:
        args["output_name"] = name
    return job_queue.run("start_background_job", {"kind": "helpers", "args": args})


def _files(law) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (law / "outputs").iterdir() if p.is_file()}


def _newest_job():
    return [j for j in job_queue._all() if j.get("kind") == "helpers"][-1]


def _age(law):
    """The cleared list and its job are from another day; nothing of them is 'own' any more."""
    for p in (law / "outputs").glob("*.review.json"):
        r = json.loads(p.read_text())
        r["made_at"] = float(r["made_at"]) - 4 * 86400
        p.write_text(json.dumps(r))
    for p in (law / "jobs").glob("job-*.json"):
        if p.name.endswith(".chain.json"):
            continue
        j = json.loads(p.read_text())
        j["finished"] = float(j.get("finished") or 0) - 4 * 86400
        p.write_text(json.dumps(j))
    template_fill._OWN.clear()


# ------------------------------------------------------------------ the 05:18:58 turn
def test_a_plain_ask_beside_a_cleared_list_of_another_day_starts_at_once(law, monkeypatch):
    TR._clean(law, monkeypatch)
    _age(law)
    TR._words(monkeypatch, ASK)
    n = len(TR._jobs())
    out = _start("issue_list_for_the_folder.xlsx")                     # a name the brain made up; no name was said
    assert out.startswith("Started") and len(TR._jobs()) == n + 1, out


@pytest.mark.parametrize("words", ["Yeah, go ahead and do the second. The latter.", "No, let's just redo the list.", "yes"])
def test_a_short_answer_starts_at_once(law, monkeypatch, words):
    TR._clean(law, monkeypatch)
    _age(law)
    TR._words(monkeypatch, words)
    assert _start("another-list").startswith("Started")


# ------------------------------------------------------------------ S19 d, and the flag is this turn's and this thread's
def test_a_refused_rewrite_then_a_start_in_the_same_turn_is_still_refused(law, monkeypatch):
    TR._clean(law, monkeypatch)
    TR._words(monkeypatch, "Please rewrite every row so the wording is shorter and plainer.")
    assert "The check has cleared this list" in TR._talk(MORE_THAN_THREE)
    n = len(TR._jobs())
    out = _start("issue-list-plain")
    assert out.startswith("NOT STARTED") and "the check has cleared it" in out and len(TR._jobs()) == n, out


def test_the_refused_rewrite_does_not_reach_the_next_turn(law, monkeypatch):
    TR._clean(law, monkeypatch)
    _age(law)                                                          # past the duplicate guard's 600 s (job_queue._dup_of, not this job's)
    TR._words(monkeypatch, "Please rewrite every row.")
    TR._talk(MORE_THAN_THREE)
    job_queue.reset_turn_starts()                                      # the next USER turn
    TR._words(monkeypatch, "yes")
    assert _start("issue-list-plain").startswith("Started")


def test_the_refused_rewrite_does_not_reach_another_thread(law, monkeypatch):
    TR._clean(law, monkeypatch)
    _age(law)                                                          # past the duplicate guard's 600 s (job_queue._dup_of, not this job's)
    TR._words(monkeypatch, "Please rewrite every row.")
    TR._talk(MORE_THAN_THREE)
    got = []

    def other():
        got.append(job_chain.cleared_fill_refusal(dict(FR.ARGS, output_name="p"), "yes"))
        job_queue.reset_turn_starts()                                  # another conversation's new turn does not clear this one's

    t = threading.Thread(target=other)
    t.start()
    t.join()
    assert got == [None]
    assert _start("issue-list-plain").startswith("NOT STARTED")


# ------------------------------------------------------------------ A2: a started fill never replaces or removes an existing list
def _taken(law) -> list:
    return sorted(n for n in _files(law) if n.endswith(".xlsx"))


@pytest.mark.parametrize("after", [False, True], ids=["inside-600s", "after-600s"])
@pytest.mark.parametrize("which", ["DRAFT", "CHECKED", "plain"])
def test_a_started_fill_under_a_taken_name_leaves_every_file_as_it_was(law, monkeypatch, which, after):
    TR._clean(law, monkeypatch)
    old = _taken(law)
    assert any(n.endswith("-DRAFT.xlsx") for n in old) and any(n.endswith("-CHECKED.xlsx") for n in old), old
    base = next(n for n in old if n.endswith("-DRAFT.xlsx"))[:-len("-DRAFT.xlsx")]
    if after:
        for k, (t, e) in list(template_fill._OWN.items()):
            template_fill._OWN[k] = (t - template_fill.OWN_WINDOW_S - 1, e)
    before = _files(law)
    TR._words(monkeypatch, "Make it again.")
    out = _start({"DRAFT": base + "-DRAFT.xlsx", "CHECKED": base + "-CHECKED.xlsx", "plain": base + ".xlsx"}[which])
    assert out.startswith("Started"), out
    job_queue.drain()
    now = _files(law)
    assert {k: now.get(k) for k in before} == before
    assert base + "-v2-DRAFT.xlsx" in now, sorted(now)
    assert ("this job writes %s-v2-DRAFT.xlsx" % base) in out and "kept" in out, out


@pytest.mark.parametrize("which", ["DRAFT", "CHECKED"])
def test_a_list_with_only_one_of_the_two_files_is_kept(law, monkeypatch, which):
    TR._clean(law, monkeypatch)
    out_dir = law / "outputs"
    other = "CHECKED" if which == "DRAFT" else "DRAFT"
    for p in list(out_dir.iterdir()):
        if "-%s." % other in p.name:
            p.unlink()
    base = next(n for n in _taken(law)).rsplit("-", 1)[0]
    before = _files(law)
    assert _start(base).startswith("Started")                            # a system or a talk start: the same one place
    job_queue.drain()
    now = _files(law)
    assert {k: now.get(k) for k in before} == before


def test_a_start_with_no_name_does_not_take_the_name_of_the_list_that_is_there(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    TR._words(monkeypatch, ASK)
    assert _start().startswith("Started")
    job_queue.drain()
    before = _files(law)
    out = _start()
    assert out.startswith("Started"), out
    job_queue.drain()
    now = _files(law)
    assert before and {k: now.get(k) for k in before} == before


def test_two_jobs_filed_before_either_writes_get_two_names(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    a = job_queue.enqueue("helpers", dict(FR.ARGS, output_name="same"))
    b = job_queue.enqueue("helpers", dict(FR.ARGS, output_name="same"))
    names = [job_queue.status(x)["args"]["output_name"] for x in (a, b)]
    assert names == ["same", "same-v2"], names


def test_the_callers_args_are_not_changed_and_a_free_name_is_filed_as_it_is(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    args = dict(FR.ARGS, output_name="Fresh one.xlsx")
    keep = json.dumps(args, sort_keys=True)
    jid = job_queue.enqueue("helpers", args)
    assert json.dumps(args, sort_keys=True) == keep and job_queue.status(jid)["args"]["output_name"] == "Fresh one.xlsx"
    assert "renamed_from" not in job_queue.status(jid)


def test_the_jobs_own_refill_of_its_own_draft_still_replaces_it(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    FR._go(law, monkeypatch, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}])
    one = _taken(law)
    out = template_fill.run(template_fill.NAME, {"template_path": "issues.xlsx", "output_name": one[0], "values": dict(TR._vals(TR._latest(law)), finding_3="again")})
    assert "Wrote" in out and _taken(law) == one, (out, one, _taken(law))


def test_switch_off_files_the_name_as_given_and_says_nothing_more(law, monkeypatch):
    TR._clean(law, monkeypatch)
    base = next(n for n in _taken(law) if n.endswith("-DRAFT.xlsx"))[:-len("-DRAFT.xlsx")]
    monkeypatch.setenv(SW, "0")
    out = _start(base)
    assert out.startswith("Started") and "kept" not in out and _newest_job()["args"]["output_name"] == base, out
    assert "renamed_from" not in _newest_job()


# ------------------------------------------------------------------ A3 and the wording
@pytest.mark.parametrize("made", [{"a-old": 10.0, "b-new": 30.0, "z-none": None}, {"a-new": 30.0, "z-old": 10.0, "m-bad": "?"}])
def test_the_list_named_is_the_newest_by_made_at(law, monkeypatch, made):
    TR._clean(law, monkeypatch)
    lists = {}
    for k, v in made.items():
        rec = {"reviews": 1, "last_reasons": []}
        if v is not None:
            rec["made_at"] = v
        lists[k] = (k, rec)
    monkeypatch.setattr(job_chain, "_template_lists", lambda src: (lists, []))
    job_chain.note_refused_rewrite(law / "documents" / "issues.xlsx")
    out = job_chain.cleared_fill_refusal(dict(FR.ARGS, output_name="p"), "yes")
    assert "the list %s " % max((k for k in made if "new" in k)) in out, out


def test_neither_refusal_asks_the_user_to_say_a_file_name(law, monkeypatch):
    TR._clean(law, monkeypatch)
    TR._words(monkeypatch, "Please rewrite every row.")
    talk = TR._talk(MORE_THAN_THREE)
    start = _start("issue-list-plain")
    for t in (talk, start):
        assert "file name" not in t and "output_name" not in t, t
        assert "is kept" in t and "when the User asks for one" in t, t
