"""B30 T5: a job that outlives a turn (CRISSA_JOB_QUEUE). One small queue in the bridge process; fake kinds only, no brain, no port."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import board_call, job_queue  # noqa: E402


@pytest.fixture()
def q(tmp_path, monkeypatch):
    monkeypatch.setattr(job_queue, "HOME", tmp_path)
    monkeypatch.setattr(board_call, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    monkeypatch.setenv("CRISSA_BOARD", "1")
    monkeypatch.setattr(job_queue, "HEAT_READ", lambda: None)
    job_queue.reset_for_tests()
    job_queue.note_asker("bau", True)
    board_call.note_asker("bau", True)
    yield job_queue
    job_queue.reset_for_tests()


def _fake(log):
    def fn(job, i, title):
        log.append((job["id"], i, title))
        return "did %s" % title
    return fn


def test_off_by_default_nothing_offered(monkeypatch):
    monkeypatch.delenv("CRISSA_JOB_QUEUE", raising=False)
    assert job_queue.on() is False
    assert job_queue.tools() == []
    assert job_queue.handles("start_background_job") is False


def test_enqueue_runs_steps_in_order_and_persists_one_file_per_job(q, tmp_path):
    log = []
    q.register_kind("fake", _fake(log))
    jid = q.enqueue("fake", {"x": 1}, ["one", "two", "three"])
    assert q.status(jid)["state"] == "queued"
    q.drain()
    st = q.status(jid)
    assert st["state"] == "done"
    assert [s["state"] for s in st["steps"]] == ["done"] * 3
    assert [t for _j, _i, t in log] == ["one", "two", "three"]
    f = tmp_path / "jobs" / ("%s.json" % jid)
    assert f.is_file() and json.loads(f.read_text())["state"] == "done"
    assert not list((tmp_path / "jobs").glob("*.tmp"))


def test_enqueue_returns_at_once_while_a_worker_thread_does_the_work(q):
    gate = threading.Event()
    q.register_kind("slow", lambda job, i, t: (gate.wait(5), "ok")[1])
    t0 = time.time()
    jid = q.enqueue("slow", {}, ["a"])
    assert time.time() - t0 < 1.0
    q.start()
    for _ in range(100):
        if q.status(jid)["state"] == "running":
            break
        time.sleep(0.02)
    assert q.status(jid)["state"] == "running"
    gate.set()
    assert q.wait_idle(5)
    assert q.status(jid)["state"] == "done"


def test_one_job_at_a_time_by_default(q):
    live, peak = [0], [0]
    lk = threading.Lock()

    def fn(job, i, t):
        with lk:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lk:
            live[0] -= 1
        return "x"
    q.register_kind("c", fn)
    for _ in range(3):
        q.enqueue("c", {}, ["a", "b"])
    q.start()
    assert q.wait_idle(10)
    assert peak[0] == 1


def test_a_failing_step_fails_the_job_and_records_why(q):
    def fn(job, i, t):
        if i == 1:
            raise RuntimeError("boom")
        return "ok"
    q.register_kind("bad", fn)
    jid = q.enqueue("bad", {}, ["a", "b", "c"])
    q.drain()
    st = q.status(jid)
    assert st["state"] == "failed" and "boom" in st["error"]
    assert [s["state"] for s in st["steps"]] == ["done", "failed", "open"]


def test_cancel_a_queued_job_and_a_job_between_steps(q):
    q.register_kind("k", lambda job, i, t: (q.cancel(job["id"]) if i == 0 else None, "x")[1])
    a = q.enqueue("k", {}, ["a", "b"])
    q.drain()
    assert q.status(a)["state"] == "cancelled"
    assert q.status(a)["steps"][1]["state"] == "open"
    b = q.enqueue("k", {}, ["a"])
    assert "cancel" in q.cancel(b).lower()
    assert q.status(b)["state"] == "cancelled"
    q.drain()
    assert q.status(b)["steps"][0]["state"] == "open"


def test_restart_resumes_a_running_job_at_its_first_unfinished_step(q, tmp_path):
    log = []
    q.register_kind("fake", _fake(log))
    jid = q.enqueue("fake", {}, ["one", "two", "three"])
    p = tmp_path / "jobs" / ("%s.json" % jid)
    d = json.loads(p.read_text())
    d["state"] = "running"
    d["steps"][0].update(state="done", result="r1")
    p.write_text(json.dumps(d))
    q.reset_for_tests(keep_kinds=True)          # a fresh process: nothing in memory
    q.resume()
    q.drain()
    assert [t for _j, _i, t in log] == ["two", "three"]
    assert q.status(jid)["state"] == "done"


def test_heat_over_the_limit_waits_and_never_fails(q, monkeypatch):
    seq = iter([{"tctl": 88.0, "ccd": [70.0]}, {"tctl": 70.0, "ccd": [92.0]}, {"tctl": 70.0, "ccd": [70.0]}])
    sleeps = []
    monkeypatch.setattr(q, "HEAT_READ", lambda: next(seq))
    monkeypatch.setattr(q, "SLEEP", lambda s: sleeps.append(s))
    q.register_kind("fake", _fake([]))
    jid = q.enqueue("fake", {}, ["a"])
    q.drain()
    assert q.status(jid)["state"] == "done"
    assert len(sleeps) == 2


def test_no_sensor_means_no_wait(q, monkeypatch):
    monkeypatch.setattr(q, "HEAT_READ", lambda: None)
    monkeypatch.setattr(q, "SLEEP", lambda s: pytest.fail("must not wait"))
    q.register_kind("fake", _fake([]))
    jid = q.enqueue("fake", {}, ["a"])
    q.drain()
    assert q.status(jid)["state"] == "done"


def test_heat_reader_parses_k10temp_labels(tmp_path):
    h = tmp_path / "hwmon3"
    h.mkdir()
    (h / "name").write_text("k10temp\n")
    for n, lab, v in ((1, "Tctl", 61250), (3, "Tccd1", 55000), (4, "Tccd2", 91500)):
        (h / ("temp%d_label" % n)).write_text(lab + "\n")
        (h / ("temp%d_input" % n)).write_text(str(v) + "\n")
    r = job_queue.read_k10temp(tmp_path)
    assert r["tctl"] == 61.25 and r["ccd"] == [55.0, 91.5]
    assert job_queue.heat_hot(r) is True
    assert job_queue.heat_hot({"tctl": 80.0, "ccd": [89.0]}) is False
    assert job_queue.read_k10temp(tmp_path / "nothing") is None


def test_time_limit_fails_a_job_but_heat_waiting_does_not_count(q, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(q, "NOW", lambda: clock[0])
    q.register_kind("t", lambda job, i, t: (clock.__setitem__(0, clock[0] + 100), "x")[1])
    jid = q.enqueue("t", {}, ["a", "b", "c"], limit_s=150)
    q.drain()
    st = q.status(jid)
    assert st["state"] == "failed" and "time limit" in st["error"]
    assert [s["state"] for s in st["steps"]] == ["done", "done", "open"]


def test_the_checklist_is_mirrored_on_the_board_and_marked(q):
    q.register_kind("fake", _fake([]), label="Fake work")
    jid = q.enqueue("fake", {}, ["read the memo", "sum it"])
    txt = board_call.render()
    assert "Fake work" in txt and "read the memo" in txt and "sum it" in txt
    q.drain()
    txt = board_call.render()
    assert txt.count("[done]") == 2
    assert jid in txt


def test_the_screen_sink_gets_each_event_when_set(q):
    got = []
    q.set_screen_sink(lambda step: got.append(step))
    q.register_kind("fake", _fake([]), label="Fake work")
    q.enqueue("fake", {}, ["a", "b"])
    q.drain()
    titles = [s["title"] for s in got]
    assert any("a" in t for t in titles) and any("finished" in t.lower() or "done" in t.lower() for t in titles)
    assert all(s["stage"] == "note" and s["tool"] == "job" for s in got)


def test_a_done_line_goes_to_the_announcer_once(q):
    lines = []
    q.set_announcer(lambda line: lines.append(line))
    q.register_kind("fake", _fake([]), label="Fake work")
    q.enqueue("fake", {}, ["a"])
    q.drain()
    assert len(lines) == 1 and lines[0].startswith("Done.")
    assert " she " not in (" " + lines[0].lower() + " ") and "her " not in lines[0].lower()


def test_a_kind_can_name_its_own_done_line(q):
    lines = []
    q.set_announcer(lines.append)
    q.register_kind("fake", lambda j, i, t: {"result": "r", "line": "The file x is checked."}, label="F")
    q.enqueue("fake", {}, ["a"])
    q.drain()
    assert lines == ["The file x is checked."]


def test_tools_start_status_cancel_for_the_identified_user_only(q):
    q.register_kind("fake", _fake([]), label="Fake", default_steps=["s1", "s2"])
    names = [t["function"]["name"] for t in q.tools()]
    assert set(names) == {"start_background_job", "job_status", "cancel_job"}
    out = q.run("start_background_job", {"kind": "fake", "args": {}})
    import re
    m = re.search(r"job-\d+", out)
    jid = m.group(0) if m else None
    assert jid and "s1" in out and "s2" in out
    q.drain()
    assert "done" in q.run("job_status", {"job": jid}).lower()
    q.note_asker("guest", False)
    assert "only for the person" in q.run("start_background_job", {"kind": "fake", "args": {}})
    assert "only for the person" in q.run("job_status", {"job": jid})
    assert "only for the person" in q.run("cancel_job", {"job": jid})


def test_a_kind_not_open_to_the_tool_is_refused_there(q):
    q.register_kind("inner", _fake([]), tool_ok=False)
    assert "inner" not in json.dumps(q.tools())
    assert "unknown" in q.run("start_background_job", {"kind": "inner", "args": {}}).lower()


def test_job_status_without_an_id_lists_recent_jobs(q):
    q.register_kind("fake", _fake([]), label="Fake")
    a = q.enqueue("fake", {}, ["a"])
    q.drain()
    assert a in q.run("job_status", {})


def test_clear_removes_jobs_for_an_office_close(q, tmp_path):
    q.register_kind("fake", _fake([]))
    q.enqueue("fake", {}, ["a"])
    q.drain()
    q.clear("privacy_close")
    assert not list((tmp_path / "jobs").glob("*.json"))


def test_a_uses_brain_kind_waits_on_the_gate_in_lane_other_before_each_step(q, monkeypatch):
    seen = []

    class G:
        def admit(self, lane=None, **kw):
            seen.append(("gate", lane))

    monkeypatch.setattr(q, "GATE_FACTORY", lambda: G())
    q.register_kind("helpers", lambda j, i, t: (seen.append(("step", i)), "ok")[1], uses_brain=True)
    q.register_kind("plain", lambda j, i, t: (seen.append(("plain", i)), "ok")[1])
    q.enqueue("helpers", {}, ["a", "b"])
    q.enqueue("plain", {}, ["a"])
    q.drain()
    assert seen == [("gate", "other"), ("step", 0), ("gate", "other"), ("step", 1), ("plain", 0)]


def test_a_gate_that_fails_never_blocks_a_brain_step(q, monkeypatch):
    class G:
        def admit(self, **kw):
            raise RuntimeError("no state")

    monkeypatch.setattr(q, "GATE_FACTORY", lambda: G())
    q.register_kind("helpers", _fake([]), uses_brain=True)
    jid = q.enqueue("helpers", {}, ["a"])
    q.drain()
    assert q.status(jid)["state"] == "done"


def test_helpers_max_defaults_to_three_and_the_state_home_wins(q, tmp_path):
    assert q.helpers_max() == 3
    (tmp_path / "job-queue.json").write_text('{"helpers_max": 2}')
    assert q.helpers_max() == 2
