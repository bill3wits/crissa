"""B30 job chain (CRISSA_JOB_CHAIN): a helpers job given a template goes on by itself: helpers -> sums (calculator, by code) ->
fill (ONE brain turn maps, code fills) -> DRAFT -> the judge job -> CHECKED. Fake brain only: no port, no card."""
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
from crissa_bridge import (board_call, calculate_call, helpers_call, job_chain, job_queue, judge_call, local_docs,  # noqa: E402
                           review_ledger, review_stamp)

EVENTS: list = []


def _brain(fail_fill=False, fail_sums=False, bad_json=False, values=None):
    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("You are a careful reader"):
            EVENTS.append("ask:helper")
            return json.dumps({"facts": [
                {"fact": "Property name", "figure": "Harbor Plaza", "place": "Summary!B1", "quote": "Harbor Plaza"},
                {"fact": "Asking price", "figure": "16,000,000", "place": "Summary!B2", "quote": "16000000"},
                {"fact": "Net operating income", "figure": "1,040,000", "place": "Summary!B3", "quote": "1040000"}],
                "calcs": [], "not_found": []})
        if system.startswith("You prepare the calculations"):
            EVENTS.append("ask:sums")
            if fail_sums:
                raise OSError("brain down")
            assert "FIELDS: price, cap, name, sqft" in user or "price" in user
            if "SUM Cap rate" in user:
                return json.dumps({"calcs": []})
            return json.dumps({"calcs": [{"label": "Cap rate", "action": "cap_rate", "args": {"noi": 1040000, "value": 16000000}}]})
        EVENTS.append("ask:fill")
        if fail_fill:
            raise OSError("brain down")
        if bad_json:
            return "no json here"
        assert "SUM Cap rate" in user
        return json.dumps({"values": values or {"price": "$16,000,000", "cap": "6.5000%", "name": "Harbor Plaza"}})
    return ask


@pytest.fixture()
def jc(tmp_path, monkeypatch):
    h = RL._home(tmp_path, monkeypatch)
    RL._deal(h)
    RL._tmpl(h)
    for m in (job_queue, board_call, judge_call, job_chain):
        monkeypatch.setattr(m, "HOME", h)
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    monkeypatch.setenv("CRISSA_JUDGE_BACKGROUND", "1")
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(tmp_path / "none.json"))
    monkeypatch.delenv("CRISSA_JOB_CHAIN", raising=False)
    monkeypatch.delenv("HOUSE_FACE_FIRST", raising=False)
    monkeypatch.setattr(job_queue, "HEAT_READ", lambda: None)
    monkeypatch.setattr(helpers_call, "read_heat", lambda: {})
    helpers_call.note_asker("bau", True)
    calculate_call.note_asker("bau", True)
    monkeypatch.setattr(helpers_call, "ask_brain", _brain())
    EVENTS.clear()
    real_gate = job_queue.gate_wait
    monkeypatch.setattr(job_queue, "gate_wait", lambda label="job": (EVENTS.append("gate:" + label), None)[1])
    job_queue.reset_for_tests()
    job_queue.note_asker("bau", True)
    judge_call.note_asker("bau", True, "the User")
    judge_call.register()
    helpers_call.register_on(job_queue)
    review_ledger.clear()
    yield h
    job_queue.reset_for_tests()
    review_ledger.clear()


def _args(**k):
    a = {"jobs": [{"document": "deal.xlsx", "brief": "name, price, NOI", "calculate": True}],
         "template": "summary-template.xlsx", "output_name": "summary"}
    a.update(k)
    return a


def _run(args, steps=None):
    jid = job_queue.enqueue("helpers", args, steps)
    job_queue.drain()
    return jid, job_queue.status(jid)


def test_helpers_then_sums_then_fill_then_the_judge_clears_it(jc):
    jid, j = _run(_args(), ["the brain's own", "made-up", "labels", "all done"])
    assert [s["title"] for s in j["steps"]][1:] == ["Run the sums the summary needs", "Fill the summary as a draft"]   # not the brain's lines
    assert j["state"] == "done" and [s["state"] for s in j["steps"]] == ["done"] * 3
    assert j["line"] == "Done: the summary is filled as a draft, 1 of 4 fields said Not stated (sqft); the checker is on it."
    assert (jc / "outputs" / "summary-DRAFT.xlsx").is_file()
    # the judge job was queued by the hand-off and drained: CHECKED
    judges = [x for x in job_queue._all() if x["kind"] == "judge"]
    assert len(judges) == 1 and judges[0]["state"] == "done"
    assert (jc / "outputs" / "summary-CHECKED.xlsx").is_file()
    assert review_stamp.read_stamp(jc / "outputs" / "summary-CHECKED.xlsx").startswith("CHECKED")
    rec = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())
    assert {f["name"]: f["value"] for f in rec["fields"]}["sqft"] == "Not stated"
    assert len(rec["reads"]) >= 1 and len(rec["calcs"]) == 1          # the judge can trace the read and the sum
    assert "6.5" in j["steps"][1]["result"] or "1 sum" in j["steps"][1]["result"]


def test_every_brain_turn_waits_on_the_gate_first_and_nothing_runs_unordered(jc):
    _run(_args())
    asks = [i for i, e in enumerate(EVENTS) if e.startswith("ask:")]
    assert [EVENTS[i] for i in asks] == ["ask:helper", "ask:sums", "ask:sums", "ask:fill"]   # 12-23: no remark ask (sqft reads Not stated, but it is a lone field, not a table row's cell: never put to the brain)
    for i in asks[1:]:
        assert EVENTS[i - 1].startswith("gate:"), EVENTS            # a gate wait (Priority + quiet start) right before each chained turn
    assert EVENTS[0].startswith("gate:")


def test_old_shape_without_a_template_ends_after_the_helpers_with_todays_line(jc):
    jid, j = _run({"jobs": [{"document": "deal.xlsx", "brief": "price"}]}, ["x", "y"])
    assert len(j["steps"]) == 1 and j["state"] == "done"
    assert j["line"] == "The helpers finished: they went through 1 of 1 document, and 3 facts checked against their pages."
    assert not list((jc / "outputs").glob("*")) if (jc / "outputs").exists() else True
    assert "ask:sums" not in EVENTS and not [x for x in job_queue._all() if x["kind"] == "judge"]


def test_kill_switch_off_is_the_old_job(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_CHAIN", "0")
    jid, j = _run(_args())
    assert len(j["steps"]) == 1 and j["line"].startswith("The helpers finished")
    assert "ask:fill" not in EVENTS


def test_a_failed_fill_ends_the_job_with_a_true_line(jc, monkeypatch):
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(fail_fill=True))
    jid, j = _run(_args())
    assert j["state"] == "failed" and [s["state"] for s in j["steps"]] == ["done", "done", "failed"]
    assert j["line"].startswith("The template could not be filled: ")
    assert job_queue.done_line(j) == j["line"] and "helpers finished" not in job_queue.done_line(j)
    assert not list((jc / "outputs").glob("*")) if (jc / "outputs").exists() else True
    assert not [x for x in job_queue._all() if x["kind"] == "judge"]


def test_unreadable_answer_for_the_fill_is_a_true_failure(jc, monkeypatch):
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(bad_json=True))
    jid, j = _run(_args())
    assert j["state"] == "failed" and "could not be filled" in j["line"]


def test_a_failed_sums_step_says_so_and_nothing_after_it_ran(jc, monkeypatch):
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(fail_sums=True))
    jid, j = _run(_args())
    assert j["state"] == "failed" and [s["state"] for s in j["steps"]] == ["done", "failed", "open"]
    assert j["line"].startswith("The sums could not be run")
    assert "ask:fill" not in EVENTS


def test_no_facts_ends_the_job_before_any_sum(jc, monkeypatch):
    monkeypatch.setattr(helpers_call, "ask_brain", lambda m, **k: json.dumps({"facts": [], "calcs": [], "not_found": ["price"]}))
    jid, j = _run(_args())
    assert j["state"] == "failed" and "found no facts" in j["line"] and [s["state"] for s in j["steps"]][1:] == ["open", "open"]


def test_a_missing_template_is_refused_at_the_start_not_after_the_reading(jc):
    job_queue.note_asker("bau", True)
    out = job_queue.run("start_background_job", {"kind": "helpers", "args": _args(template="nope.xlsx")})
    assert "could not be found" in out and "nothing was started" in out
    assert job_queue._all() == []
    ok = job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
    assert ok.startswith("Started job-1") and "NOT STARTED" in ok


def test_job_status_states_done_running_not_started_and_nothing_else(jc):
    jid = job_queue.enqueue("helpers", _args())
    t = job_queue.run("job_status", {"job": jid})
    assert t.count("NOT STARTED") == 3 and "Nothing of this job has been done yet." in t
    job_queue.drain()
    t2 = job_queue.run("job_status", {"job": jid})
    assert t2.count("DONE") >= 3 and "Done so far, and nothing else:" in t2 and "NOT STARTED" not in t2


def test_job_status_of_a_stopped_job_names_the_failed_step(jc, monkeypatch):
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(fail_sums=True))
    jid, j = _run(_args())
    t = job_queue.run("job_status", {"job": jid})
    assert "FAILED" in t and "NOT STARTED" in t and "Stopped because: The sums could not be run" in t
    assert "Done so far, and nothing else: Helpers read deal.xlsx." in t


def test_the_facts_file_goes_with_the_job_and_with_an_office_clear(jc):
    jid, j = _run(_args())
    side = jc / "jobs" / (jid + ".chain.json")
    assert side.is_file() and (side.stat().st_mode & 0o777) == 0o600
    assert job_queue.clear("office close") >= 1
    assert not side.exists() and not list((jc / "jobs").glob("*.json"))


def test_a_guest_cannot_start_it_and_a_guest_turn_midway_does_not_stop_it(jc):
    job_queue.note_asker("guest", False)
    assert "works only for the person" in job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
    job_queue.note_asker("bau", True)
    jid = job_queue.enqueue("helpers", _args())
    import crissa_bridge.template_fill as tf
    tf.note_asker("guest", False)                                   # someone else speaks while the job runs
    job_queue.drain()
    assert job_queue.status(jid)["state"] == "done"


def test_the_tool_description_tells_the_brain_to_pass_the_template(jc):
    t = [x for x in job_queue.tools() if x["function"]["name"] == "start_background_job"][0]
    d = t["function"]["parameters"]["properties"]["args"]["description"]
    assert "template" in d and "output_name" in d and "FILLED TEMPLATE" in d


def test_the_office_gate_refusal_of_the_fill_is_a_true_line(jc, monkeypatch):
    from crissa_bridge import tool_gate_call
    monkeypatch.setattr(tool_gate_call, "decide_call", lambda name, args, who="user": "NOT DONE: Office mode will not run %s." % name if name == "fill_template" else None)
    jid, j = _run(_args())
    assert j["state"] == "failed" and "Office mode will not run fill_template" in j["line"]


def test_job_status_carries_the_checked_facts_so_a_continuation_never_uses_invented_figures(jc):
    """Live 12-16 11:53: a foreground turn called job_status, then wrote a calculate with figures of its own. The status now hands over the
    helpers' checked facts (with their cites), and the chain's own sums and fill inputs are exactly those facts, never the brain's numbers."""
    seen = {}
    base = _brain()

    def spy(messages, *, timeout, max_tokens):
        if messages[0]["content"].startswith(("You prepare", "You fill")):
            seen.setdefault("prompts", []).append(messages[1]["content"])
        return base(messages, timeout=timeout, max_tokens=max_tokens)
    helpers_call.ask_brain = spy
    jid, j = _run(_args())
    t = job_queue.run("job_status", {"job": jid})
    assert "CHECKED FACTS FROM THE HELPERS" in t and "Asking price = 16,000,000 [" in t and "Summary!B2" in t
    assert "never invent" in t
    for p in seen["prompts"]:                                       # the sums' and the fill's input = the helpers' facts, nothing else
        assert "Asking price = 16,000,000 [Summary!B2]" in p and "Net operating income = 1,040,000" in p
    assert "1250000" not in t and "62500" not in t
    # a job with no template keeps its facts for the status too
    jid2, j2 = _run({"jobs": [{"document": "deal.xlsx", "brief": "price"}]})
    assert "Asking price = 16,000,000" in job_queue.run("job_status", {"job": jid2})
    # the list of recent jobs stays short: no facts block
    assert "CHECKED FACTS" not in job_queue.run("job_status", {})
