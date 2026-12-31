"""A JOB THAT OUTLIVES A TURN (build 30, T5; CRISSA_JOB_QUEUE, default 0 = dark).

Today a job is a dozen tool rounds inside ONE turn. This is one small background queue inside the bridge process: a job is a
kind (a function the bridge registered), its arguments and a checklist of steps. enqueue() returns at once; a single worker
thread (one job at a time by default, CRISSA_JOB_WORKERS) runs the steps while Crissa talks with the User about something else.

  STATE     one JSON file per job under <state home>/jobs/<id>.json, written whole (temp file + os.replace). A job left 'running'
            when the bridge stops is picked up again at the bridge's start and resumes at its FIRST UNFINISHED STEP (resume()).
  KINDS     register_kind(kind, fn, label=, default_steps=, tool_ok=, done_line=). fn(job, step_index, step_title) -> str | dict
            ({"result": ..., "line": ...}); raising fails the job. The judge (judge_call.py) and, by one line of glue, the
            helpers page (the Opus seat's run_helpers) register here by name.
  EVERY STEP  a heat check first (k10temp: Tctl over 85 C or a CCD over 90 C = WAIT, never fail; no sensor = no wait), then the
            cancel flag and the job's time limit (time spent waiting for the heat does not count) are read.
  SHOWN     the checklist is mirrored on the board (board_call's one state file, one heading per job); a screen sink (set by the
            bridge when CRISSA_WORK_ON_SCREEN is on) gets one small 'note' step per event; a done line goes to the announcer the
            bridge set (the same speech road the document job's done line uses; nothing new is invented here).
  TOOLS     start_background_job, job_status, cancel_job: the identified User only. A kind with tool_ok=False (the judge) is never
            startable by the brain.
  OFFICE    clear(reason) removes every job record (an Office close calls it); results kept in a job are one plain line each.
Stdlib only. Nothing here opens a document or calls a brain: the kinds do.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from .home import HOME, PACK_ROOT
from .local_docs import USER_LEVELS, cap_tool_output

ENV = "CRISSA_JOB_QUEUE"
WORKERS_ENV = "CRISSA_JOB_WORKERS"
LIMIT_ENV = "CRISSA_JOB_LIMIT_S"
DEFAULT_LIMIT_S = 1800.0
TCTL_MAX_C = 85.0
CCD_MAX_C = 90.0
HEAT_POLL_S = 5.0
KEEP_FINISHED = 40
MAX_STEPS = 12
MAX_RESULT = 1500
TOOLS = ("start_background_job", "job_status", "cancel_job")

NOW = time.time
SLEEP = time.sleep
_LOCK = threading.RLock()
_COND = threading.Condition(_LOCK)
_KINDS: dict = {}
_ASKER = {"level": None, "voice": False}
_STATE = {"autostart": False, "threads": [], "busy": 0, "cancel": set(), "stop": False}
_SINKS = {"screen": None, "announce": None, "work": None}
LISTENERS: list = []


def _flag(name: str, default: str) -> bool:
    return str(os.environ.get(name, default)).strip().lower() not in ("0", "false", "no", "off", "")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def jobs_dir() -> Path:
    return Path(HOME) / "jobs"


# ---------------------------------------------------------------- heat
def read_k10temp(base="/sys/class/hwmon"):
    """{'tctl': C, 'ccd': [C, ...]} from the k10temp sensor, or None (no sensor, unreadable)."""
    try:
        for h in sorted(Path(base).glob("hwmon*")):
            try:
                if (h / "name").read_text().strip() != "k10temp":
                    continue
            except OSError:
                continue
            tctl, ccd = None, []
            for lab in sorted(h.glob("temp*_label"), key=lambda p: int(re.sub(r"\D", "", p.name) or 0)):
                try:
                    name = lab.read_text().strip()
                    v = int((h / lab.name.replace("_label", "_input")).read_text().strip()) / 1000.0
                except (OSError, ValueError):
                    continue
                if name == "Tctl":
                    tctl = v
                elif name.startswith("Tccd"):
                    ccd.append(v)
            if tctl is not None or ccd:
                return {"tctl": tctl, "ccd": ccd}
    except OSError:
        return None
    return None


HEAT_READ = read_k10temp


def heat_hot(r) -> bool:
    if not r:
        return False
    if r.get("tctl") is not None and r["tctl"] > TCTL_MAX_C:
        return True
    return any(c > CCD_MAX_C for c in (r.get("ccd") or []))


def _heat_wait(job_id: str) -> float:
    """Wait while the chip is hot; returns the seconds waited. Never raises, never fails a job."""
    waited = 0.0
    while True:
        try:
            r = HEAT_READ()
        except Exception:  # noqa: BLE001 - an unreadable sensor is no wait
            r = None
        if not heat_hot(r) or _cancelled(job_id) or _STATE["stop"]:
            return waited
        SLEEP(HEAT_POLL_S)
        waited += HEAT_POLL_S


# ---------------------------------------------------------------- kinds and listeners
def register_kind(kind: str, fn, *, label: str = "", default_steps=None, tool_ok: bool = True, done_line=None,
                  uses_brain=False, one_step=False, validate=None) -> None:
    """fn(job, step_index, step_title) -> str | {"result": str, "line": str}. default_steps: a list, or a callable(args) -> list.
    done_line: callable(job) -> str, the sentence said when the job ends (default: a plain one).
    one_step: True = the kind's one step does all its work, so lines the brain adds to the checklist are ignored (CRISSA_JOB_ONE_STEP=0 undoes).
    validate: callable(args) -> '' | refusal sentence, asked by start_background_job BEFORE the job is filed (b30 job chain).
    uses_brain: True (or a callable(job) -> bool) = a step of this kind calls the local brain: the queue waits on the Priority gate
    (lib/face_first_gate.py, lane 'other') before EACH such step, so brain traffic starts only in Crissa's pauses / between turns
    (measured 12-16: any traffic at :8000 while she speaks breaks the drawn face). The kind 'helpers' must be registered uses_brain=True."""
    with _LOCK:
        _KINDS[str(kind)] = {"fn": fn, "label": label or str(kind), "default_steps": default_steps, "tool_ok": bool(tool_ok),
                             "done_line": done_line, "uses_brain": uses_brain, "one_step": bool(one_step), "validate": validate}


def kinds() -> list:
    with _LOCK:
        return sorted(_KINDS)


GATE_FACTORY = None                       # tests set it; None = lib/face_first_gate.Gate(enabled=True)
_GATE: dict = {"g": None}


def _gate():
    if GATE_FACTORY is not None:
        return GATE_FACTORY()
    if _GATE["g"] is None:
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import face_first_gate
        _GATE["g"] = face_first_gate.Gate(enabled=_flag("CRISSA_JOB_GATE", "1"))
    return _GATE["g"]


ABSOLUTE_BACKSTOP = 4.0                    # a job is failed when its whole clock time passes this many times its working limit, waits or not
_WAITING = {"n": 0, "since": 0.0, "total": 0.0}
_WLOCK = threading.Lock()


@contextlib.contextmanager
def waiting():
    """Time spent WAITING on a hold (the Priority gate, the quiet hold, a heat hold) inside a job: the wall clock while at least one waiter waits.
    The job's limit counts working time, so these seconds are taken off it (b31 S103 mend 1)."""
    with _WLOCK:
        if _WAITING["n"] == 0:
            _WAITING["since"] = NOW()
        _WAITING["n"] += 1
    try:
        yield
    finally:
        with _WLOCK:
            _WAITING["n"] -= 1
            if _WAITING["n"] == 0:
                _WAITING["total"] += max(0.0, NOW() - _WAITING["since"])


def waited_total() -> float:
    with _WLOCK:
        return float(_WAITING["total"]) + (max(0.0, NOW() - _WAITING["since"]) if _WAITING["n"] else 0.0)


def gate_wait(label: str = "job") -> None:
    """Ask the Priority gate (lane 'other'): holds while Crissa is on the air with Speech first, up to the gate's own cap. A gate
    that cannot be built or read never blocks (it fails open by design)."""
    with waiting():
        _gate_wait_inner(label)


def _gate_wait_inner(label: str) -> None:
    try:
        _gate().admit(lane="other", label=label)
    except Exception:  # noqa: BLE001
        pass
    try:                                                    # b30 F1: also not between two lines of one reply, not while he is heard
        from . import quiet_state
        quiet_state.wait_quiet(label, max_wait_s=float(os.environ.get("CRISSA_JOB_QUIET_MAX_WAIT_S", "600") or 600))
    except Exception:  # noqa: BLE001
        pass


def _uses_brain(job: dict) -> bool:
    with _LOCK:
        u = (_KINDS.get(job.get("kind")) or {}).get("uses_brain")
    try:
        return bool(u(job)) if callable(u) else bool(u)
    except Exception:  # noqa: BLE001
        return False


def config_value(key: str, default=None):
    """A key of config/job-queue.json (the state home's job-queue.json wins). helpers_max = 3: how many helper chats the helpers kind
    may run side by side (the Opus seat's run_helpers reads it here)."""
    for p in (Path(HOME) / "job-queue.json", PACK_ROOT / "config" / "job-queue.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and key in d:
                return d[key]
        except (OSError, ValueError):
            continue
    return default


def helpers_max() -> int:
    try:
        return max(1, int(config_value("helpers_max", 3)))
    except (TypeError, ValueError):
        return 3


def set_screen_sink(fn) -> None:
    _SINKS["screen"] = fn


def set_work_sink(fn) -> None:
    """(b30 12-19, CRISSA_JOB_WORK_STEPS) fn(event, job_id, **kw) -> bool: the work page's rich steps of a background job (display_call.job_work)."""
    _SINKS["work"] = fn


def work(event: str, jid: str, **kw) -> bool:
    """One event to the work page's sink ('begin' | 'step' | 'link' | 'end' | 'active'). Never raises, never waits on the page for long;
    False when no sink is set, the mode is off or the send failed."""
    fn = _SINKS["work"]
    if fn is None:
        return False
    try:
        return bool(fn(event, str(jid or ""), **kw))
    except Exception:  # noqa: BLE001 - the page is never worth a failed job
        return False


def set_announcer(fn) -> None:
    _SINKS["announce"] = fn


def _label(job: dict) -> str:
    with _LOCK:
        k = _KINDS.get(job.get("kind"))
    return (k or {}).get("label") or str(job.get("kind"))


# ---------------------------------------------------------------- the state files
def _path(jid: str) -> Path:
    return jobs_dir() / ("%s.json" % jid)


def _save(job: dict) -> None:
    p = _path(job["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(job), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def _load(jid: str):
    try:
        d = json.loads(_path(jid).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("id") == jid else None
    except (OSError, ValueError):
        return None


def _all() -> list:
    out = []
    try:
        for p in jobs_dir().glob("job-*.json"):
            d = _load(p.stem)
            if d:
                out.append(d)
    except OSError:
        pass
    return sorted(out, key=lambda j: (j.get("seq") or 0))


def _next_seq() -> int:
    return max([int(j.get("seq") or 0) for j in _all()] + [0]) + 1


def _unlink(jid: str) -> bool:
    """The job's record and its side files (<id>.chain.json holds document facts: it goes with the record, an Office close included)."""
    ok = True
    try:
        _path(jid).unlink()
    except OSError:
        ok = False
    try:
        for p in jobs_dir().glob("%s.*.json" % jid):
            try:
                p.unlink()
            except OSError:
                pass
    except OSError:
        pass
    try:                                          # b31 12-28: an open-loop job's working copy of a blank-cell form goes with the record
        import shutil
        from . import job_chain
        shutil.rmtree(job_chain._twins_dir() / str(jid), ignore_errors=True)
    except Exception:  # noqa: BLE001
        pass
    return ok


def _prune() -> None:
    fin = [j for j in _all() if j.get("state") in ("done", "failed", "cancelled")]
    for j in fin[:-KEEP_FINISHED]:
        _unlink(j["id"])


def status(jid: str):
    """The job's record (a copy) or None."""
    with _LOCK:
        return _load(str(jid or ""))


def _cancelled(jid: str) -> bool:
    """A cancel was asked: in memory, or as the mark saved in the job's own record (b31 S108 mend 6: it survives a bridge restart)."""
    if jid in _STATE["cancel"]:
        return True
    j = _load(jid)
    return bool(j and j.get("cancel_asked"))


# ---------------------------------------------------------------- enqueue / cancel
def _written_name(args: dict, stem: str, ext: str) -> str:
    """The file a fill job writes under `stem`, as it will be on disk (born DRAFT while the review loop is on)."""
    from . import job_chain, review_call, review_stamp
    if not job_chain.template_of(args):
        return stem                                   # a compare memo: its type is not known yet
    return review_stamp.tag_name(stem + ext, "DRAFT") if review_call.loop_on() else stem + ext


def enqueue(kind: str, args=None, steps=None, *, limit_s=None, title: str = "") -> str:
    """File a job; returns its id at once. steps: the checklist (plain lines); defaults to the kind's default_steps."""
    with _LOCK:
        k = _KINDS.get(str(kind))
        if k is None:
            raise ValueError("unknown job kind: %s" % kind)
        a = args if isinstance(args, dict) else {}
        st = steps
        if k.get("one_step") and _flag("CRISSA_JOB_ONE_STEP", "1"):
            st = None            # b30 F2: this kind's single step does ALL its work; the brain's own checklist lines would re-run it per line
        if st is None:
            ds = k["default_steps"]
            st = ds(a) if callable(ds) else ds
        st = [str(s).strip()[:120] for s in (st or []) if str(s).strip()][:MAX_STEPS] or [k["label"]]
        try:
            lim = float(limit_s if limit_s is not None else os.environ.get(LIMIT_ENV, DEFAULT_LIMIT_S))
        except ValueError:
            lim = DEFAULT_LIMIT_S
        renamed = None
        if one_at_a_time_on() and _fill_job(str(kind), a):          # b31 12-29: the one place every fill is filed: it never takes a name that is taken
            from . import job_chain
            others = [j.get("args") or {} for j in _all() if j.get("state") in ("queued", "running") and _fill_job(str(j.get("kind")), j.get("args"))]
            a, renamed = job_chain.fresh_fill_args(a, others)
        seq = _next_seq()
        job = {"id": "job-%d" % seq, "seq": seq, "kind": str(kind), "title": (title or k["label"])[:80], "args": a,
               "steps": [{"title": s, "state": "open", "result": ""} for s in st], "state": "queued", "created": NOW(),
               "started": None, "finished": None, "limit_s": lim, "waited_s": 0.0, "error": "", "line": ""}
        if renamed:
            job["renamed_from"], job["writes"] = renamed[0], _written_name(a, renamed[1], renamed[2])
        try:                                       # b31 12-28: the road a fill job was made for is kept in its record; a resume reads it, never the switch as it stands then
            from . import open_loop
            if open_loop.on() and _fill_job(str(kind), a):
                job["road"] = "open_loop"
        except Exception:  # noqa: BLE001
            pass
        _save(job)
        _prune()
        _emit("queued", job)
        if _STATE["autostart"]:
            _ensure_threads()
        _COND.notify_all()
    return job["id"]


def note_written(jid: str, name: str) -> None:
    """(b31 S108 mend 7.) The job's file is written: saved in its record. From here a cancel is refused (the file stands as a DRAFT, its check runs)."""
    with _LOCK:
        job = _load(str(jid or ""))
        if job:
            job["written"] = str(name or "?")[:200]
            _save(job)


WRITING = "(writing)"


def begin_write(jid: str) -> bool:
    """(b31 S108 mend 8.) The check of the cancel and the mark 'writing' under ONE lock: a cancel is either seen here (False: nothing is written, the job
    ends cancelled) or refused after the mark (cancel() answers that the file is being written): no third outcome."""
    with _LOCK:
        if _cancelled(str(jid or "")):
            return False
        job = _load(str(jid or ""))
        if job:
            job["written"] = WRITING
            _save(job)
        return True


def clear_written(jid: str) -> None:
    """The write did not happen (refused, failed): the mark is taken back, so a cancel is heard again."""
    with _LOCK:
        job = _load(str(jid or ""))
        if job and job.get("written") == WRITING:
            job.pop("written", None)
            _save(job)


def cancel(jid: str) -> str:
    with _LOCK:
        job = _load(str(jid or ""))
        if not job:
            return "No such job: %s." % jid
        if job["state"] in ("done", "failed", "cancelled"):
            return "%s is already %s; nothing to cancel." % (job["id"], job["state"])
        if job.get("written"):
            return ("%s has already written %s as a DRAFT; its check runs, and a new fill can be asked for once the check has ended. Nothing was cancelled."
                    % (job["id"], "its file" if job["written"] == WRITING else job["written"]))
        _STATE["cancel"].add(job["id"])
        job["cancel_asked"] = NOW()                     # saved with the job: a restart does not forget it
        _save(job)
        if job["state"] == "queued":
            job.update(state="cancelled", finished=NOW())
            _save(job)
            _emit("cancelled", job)
            return "Cancelled %s before it started." % job["id"]
        return "Cancel noted for %s: it stops before its next step." % job["id"]


# ---------------------------------------------------------------- the worker
def _claim():
    with _LOCK:
        busy = {_template_key(x.get("args") or {}) for x in _all() if x.get("kind") == "helpers" and x.get("state") == "running"}
        for j in _all():
            if j["state"] == "queued" and j["id"] not in _STATE["cancel"] and not j.get("cancel_asked"):
                if j.get("kind") == "helpers" and _template_key(j.get("args") or {}) and _template_key(j.get("args") or {}) in busy:
                    continue                                        # b31 S108 mend 6: one fill of a template runs at a time, at any worker count
                j.update(state="running", started=j.get("started") or NOW())
                _save(j)
                return j["id"]
        for j in _all():
            if j["state"] == "queued" and (j["id"] in _STATE["cancel"] or j.get("cancel_asked")):
                j.update(state="cancelled", finished=NOW())
                _save(j)
                _emit("cancelled", j)
    return None


def _finish(jid: str, state: str, error: str = "") -> None:
    with _LOCK:
        job = _load(jid)
        if not job:
            return
        job.update(state=state, finished=NOW(), error=error[:300])
        _save(job)
        _STATE["cancel"].discard(jid)
    _emit({"done": "done", "failed": "failed", "cancelled": "cancelled"}[state], job)


def _run_job(jid: str) -> None:
    with _LOCK:
        job = _load(jid)
        if not job:
            return
        k = _KINDS.get(job["kind"])
    if k is None:
        _finish(jid, "failed", "no kind named %s is registered" % job["kind"])
        return
    gate_base = waited_total()                     # S103 mend 1: holds waited since this run began are not working time
    for i, step in enumerate(job["steps"]):
        if step["state"] == "done":
            continue
        waited = _heat_wait(jid)
        with _LOCK:
            job = _load(jid)
            if not job:
                return
            job["waited_s"] = float(job.get("waited_s") or 0) + waited
            if _cancelled(jid) or _STATE["stop"]:
                _save(job)
                if _STATE["stop"] and not _cancelled(jid):
                    return                    # the bridge is stopping: the file stays 'running' and resumes at the next start
                _finish(jid, "cancelled")
                return
            used = NOW() - float(job.get("started") or NOW()) - float(job["waited_s"]) - (waited_total() - gate_base)
            _lim = float(job.get("limit_s") or DEFAULT_LIMIT_S)
            if used > _lim or NOW() - float(job.get("started") or NOW()) > _lim * ABSOLUTE_BACKSTOP:
                _save(job)
                _finish(jid, "failed", "time limit of %d s passed" % int(job.get("limit_s") or 0))
                return
            job["steps"][i]["state"] = "running"
            _save(job)
            snap = json.loads(json.dumps(job))
        if _uses_brain(snap):
            gate_wait("%s-%s" % (job["kind"], job["id"]))          # brain traffic starts only in her pauses
        _emit("step_start", snap, i)
        try:
            # b30 12-18: NO job-level brain signal here. A step holds minutes of waiting; the signal is raised only around each real brain
            # request (helpers_call / review_call ask_brain), so the drawn head never hears 'busy' while the brain idles.
            out = k["fn"](snap, i, step["title"])
            line = ""
            if isinstance(out, dict):
                line = str(out.get("line") or "")
                out = out.get("result")
            res = str(out or "")[:MAX_RESULT]
        except Exception as exc:  # noqa: BLE001 - a kind's failure ends the job, never the bridge
            with _LOCK:
                job = _load(jid) or job
                plain = str(getattr(exc, "line", "") or "")          # a chain step that stops says why in plain words
                job["steps"][i].update(state="failed", result=(plain or "%s: %s" % (type(exc).__name__, exc))[:MAX_RESULT])
                job["line"] = plain[:400]                            # never the line of an earlier step that did finish
                _save(job)
            _emit("step_failed", job, i)
            if _cancelled(jid) and "cancelled before the write" in (plain or str(exc)):
                _finish(jid, "cancelled")
                return
            _finish(jid, "failed", plain or "%s: %s" % (type(exc).__name__, exc))
            return
        with _LOCK:
            job = _load(jid) or job
            job["steps"][i].update(state="done", result=res)
            if line:
                job["line"] = line[:400]
            _save(job)
        _emit("step_done", job, i)
    _fj = _load(jid) or {}
    _finish(jid, "cancelled" if (_cancelled(jid) and not _fj.get("written")) else "done")      # b31 S108 mend 6: a cancel asked in the last step still ends the job cancelled


def drain() -> None:
    """Run every claimable job here and now (tests, and a bridge that has no thread)."""
    while True:
        jid = _claim()
        if jid is None:
            return
        from . import job_trust                   # every queued job was started by the identified User's turn
        with job_trust.active():
            _run_job(jid)


def _worker() -> None:
    while not _STATE["stop"]:
        jid = _claim()
        if jid is None:
            with _COND:
                _COND.wait(timeout=2.0)
            continue
        with _LOCK:
            _STATE["busy"] += 1
        try:
            from . import job_trust               # every queued job was started by the identified User's turn
            with job_trust.active():
                _run_job(jid)
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _LOCK:
                _STATE["busy"] -= 1
                _COND.notify_all()


def _ensure_threads() -> None:
    try:
        n = max(1, int(os.environ.get(WORKERS_ENV, "1")))
    except ValueError:
        n = 1
    _STATE["threads"] = [t for t in _STATE["threads"] if t.is_alive()]
    while len(_STATE["threads"]) < n:
        t = threading.Thread(target=_worker, name="job-queue", daemon=True)
        _STATE["threads"].append(t)
        t.start()


def start() -> None:
    """The bridge's start: resume what a stop left running and start the worker. A no-op while the switch is off."""
    if not on():
        return
    _STATE["autostart"], _STATE["stop"] = True, False
    resume()
    _ensure_threads()


def stop() -> None:
    _STATE["stop"] = True
    with _COND:
        _COND.notify_all()


def resume() -> int:
    """Jobs left 'running' go back to the queue; their finished steps stay finished. Returns how many."""
    n = 0
    with _LOCK:
        for j in _all():
            if j["state"] in ("running", "queued") and j.get("cancel_asked"):
                j.update(state="cancelled", finished=NOW())            # b31 S108 mend 6: a cancelled job never runs again, whatever restarted
                _save(j)
                continue
            if j["state"] == "running":
                for s in j["steps"]:
                    if s["state"] == "running":
                        s["state"] = "open"
                j["state"] = "queued"
                _save(j)
                n += 1
        if n:
            _COND.notify_all()
    return n


def wait_idle(timeout: float = 10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        with _LOCK:
            pending = any(j["state"] in ("queued", "running") for j in _all())
            if not pending and _STATE["busy"] == 0:
                return True
        time.sleep(0.02)
    return False


def clear(reason: str = "") -> int:
    """Every job record goes (an Office close); a running job stops before its next step."""
    n = 0
    with _LOCK:
        for j in _all():
            if j["state"] in ("queued", "running"):
                _STATE["cancel"].add(j["id"])
            if _unlink(j["id"]):
                n += 1
    return n


def reset_for_tests(keep_kinds: bool = False) -> None:
    _TURN["starts"] = 0
    _STATE.update(autostart=False, busy=0, stop=True)
    with _COND:
        _COND.notify_all()
    for t in list(_STATE["threads"]):
        t.join(timeout=3.0)
    _STATE.update(threads=[], cancel=set(), stop=False)
    _SINKS.update(screen=None, announce=None)
    LISTENERS.clear()
    if not keep_kinds:
        _KINDS.clear()


# ---------------------------------------------------------------- showing it
def _board_mirror(job: dict) -> None:
    """One heading and one line per step on the board's one state file; a full board is left as it is."""
    try:
        from . import board_call
        if not board_call.on():
            return
        head = "%s: %s" % (job["id"], job.get("title") or _label(job))
        with board_call._LOCK:
            rows = [r for r in board_call._load()]
            i = next((n for n, r in enumerate(rows) if board_call._is_heading(r) and r["t"].startswith(job["id"] + ":")), None)
            mine = [{"t": head[:board_call.MAX_LINE], "h": True}]
            for s in job["steps"]:
                m = {"done": "done", "failed": "wrong"}.get(s["state"], "")
                mine.append({"t": board_call._clean(s["title"]), "m": m})
            if i is None:
                new = rows + mine
            else:
                end = i + 1
                while end < len(rows) and not board_call._is_heading(rows[end]):
                    end += 1
                new = rows[:i] + mine + rows[end:]
            if board_call._over(new):
                return
            board_call._save(new)
            board_call._changed(new)
    except Exception:  # noqa: BLE001 - the board is never worth a failed job
        pass


def done_line(job: dict) -> str:
    if job.get("line"):
        return str(job["line"])
    with _LOCK:
        k = _KINDS.get(job.get("kind")) or {}
    fn = k.get("done_line")
    if fn:
        try:
            t = str(fn(job) or "")
            if t:
                return t
        except Exception:  # noqa: BLE001
            pass
    n = sum(1 for s in job["steps"] if s["state"] == "done")
    if job["state"] == "failed":
        return "The background job %s stopped: %s" % (job.get("title") or _label(job), (job.get("error") or "it did not finish")[:120])
    return "Done. The background job %s is finished: %d of %d steps done." % (job.get("title") or _label(job), n, len(job["steps"]))


def _emit(event: str, job: dict, i: int | None = None) -> None:
    try:
        _board_mirror(job)
    except Exception:  # noqa: BLE001
        pass
    for fn in list(LISTENERS):
        try:
            fn(event, job)
        except Exception:  # noqa: BLE001
            pass
    if event in ("done", "failed", "cancelled"):
        work("end", job.get("id"))                                  # the work page's sheet is let go at the job's end (the page stays up)
    sink = _SINKS["screen"]
    if sink is not None and event in ("step_start", "step_done", "step_failed", "done", "failed", "cancelled"):
        try:
            if event.startswith("step") and i is not None:
                msg = "%s: %s (%s)" % (job.get("title") or _label(job), job["steps"][i]["title"],
                                       {"step_start": "started", "step_done": "done", "step_failed": "failed"}[event])
            else:
                msg = "%s %s" % (job.get("title") or _label(job), "finished" if event == "done" else event)
            sink({"round": 0, "tool": "job", "title": msg[:160], "stage": "note", "highlight": "", "source_ref": "", "flag": "",
                  "payload": {"message": msg[:300]}, "ts": NOW()})
        except Exception:  # noqa: BLE001
            pass
    if event in ("done", "failed") and _SINKS["announce"] is not None:
        try:
            _SINKS["announce"](done_line(job))
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- the tools
def _tool(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": props, "required": req}}}


def tools() -> list:
    if not on():
        return []
    open_kinds = [k for k in kinds() if _KINDS[k]["tool_ok"]]
    return [
        _tool("start_background_job",
              "Start a job that runs in the background while you go on talking with the User. It returns at once with the job's id "
              "and its checklist (also on the board). Kinds: %s. Works only for the identified User." % (", ".join(open_kinds) or "none"),
              {"kind": {"type": "string", "enum": open_kinds or ["none"]},
               "args": {"type": "object", "description": "what the kind needs. helpers: {jobs: [{document, brief, calculate}...]}; when the User asks for a FILLED TEMPLATE (a summary, an analysis sheet) add template (the template file's name in the documents folders) and output_name: the job then reads, works out the sums, fills the template as a draft and has it checked, all by itself. 'Fill the <template>' for the documents of a project or folder is this job: the template and every document of its folder (each with brief 'every fact the template asks for'); do not fill it in the turn. To COMPARE two deals and recommend one, give the documents of both deals (each deal in its own folder) and compare: true, no template: the job reads both, works out the sums for each and writes a compare-and-recommend memo as a draft that is checked. Without a template or compare it only reads the documents."},
               "steps": {"type": "array", "items": {"type": "string"}, "description": "optional: the checklist lines"}},
              ["kind"]),
        _tool("job_status", "Where a background job stands, once start_background_job has returned its id or the User asks how one is going, "
              "whether it is checked, or what is left open (with no job: the recent ones). Read-only: answer status and check questions here or with "
              "review_deliverable, never by calling fill_template. Identified User only.",
              {"job": {"type": "string", "description": "the job id exactly as start_background_job returned it"}}, []),
        _tool("cancel_job", "Stop a background job before its next step. Identified User only.",
              {"job": {"type": "string", "description": "the job id"}}, ["job"]),
    ]


def handles(name: str) -> bool:
    return on() and str(name or "") in TOOLS


def _files_now(job: dict) -> list:
    """The true state of the files a helpers job filled, one line each, from the records (job_facts.deliverables: DRAFT written / the
    check running / CHECKED copy written / held with its reasons). [] for any other kind of job or when the records name none."""
    if job.get("kind") != "helpers":
        return []
    try:
        from . import job_chain, job_facts
        return list(job_facts.deliverables(job_chain._deal_keys(job.get("args")), time.time()))
    except Exception:  # noqa: BLE001 - a status never fails for want of the file lines
        return []


def _describe(job: dict) -> str:
    """What a job REALLY did, from its record: every step DONE / RUNNING / NOT STARTED / FAILED, and a closing line that says nothing
    else was done. (b30: the brain once reported steps it had written itself as done; its own labels are never evidence.)"""
    marks = {"done": "DONE", "failed": "FAILED", "running": "RUNNING", "open": "NOT STARTED"}
    lines = ["%s (%s): %s" % (job["id"], job.get("title") or _label(job), job["state"])]
    for n, s in enumerate(job["steps"], 1):
        lines.append("  %d. %s: %s" % (n, s["title"], marks.get(s["state"], s["state"])))
    if job.get("error"):
        lines.append("  Stopped because: %s" % job["error"])
    done = [s["title"] for s in job["steps"] if s["state"] == "done"]
    if done:
        lines.append("  Done so far, and nothing else: %s." % "; ".join(done))
    else:
        lines.append("  Nothing of this job has been done yet.")
    left = [s["title"] for s in job["steps"] if s["state"] in ("open", "running")]
    if left and job["state"] in ("queued", "running"):
        lines.append("  Not done yet: %s. Report only the steps marked DONE as done." % "; ".join(left))
    files = _files_now(job) if job["state"] == "done" and job.get("line") else []
    if job["state"] == "done" and job.get("line"):
        if files:     # 12-18: the line was written when the job finished ('the checker is on it'); the files' records say how it stands now
            lines.append("  What it said when it finished (written when the job finished; the files below are the state now): %s" % job["line"])
            lines.append("  THE FILES NOW (from the outputs folder and the check's records):")
            lines.extend("  " + f for f in files)
        else:
            lines.append("  What it says it did: %s" % job["line"])
    if job["state"] == "done" and job.get("kind") == "judge":
        # a held file: the check's own reason lines (field, value written, what the source says, where), so a turn says WHY, never guesses
        for s in job["steps"]:
            r = str(s.get("result") or "")
            if r.startswith("FAILED:"):
                lines.append("  The check's reasons (%s):\n%s" % (r.split("\n", 1)[0], r.split("\n", 1)[1] if "\n" in r else "(none recorded)"))
                break
    return "\n".join(lines)


DUP_WINDOW_S = 600.0
_INSTRUCTION = re.compile(r"\b(?:fill|refill|redo|re-?do|re-?run|run|again|another|start|make|build|draft|write|create|generate|produce|"
                          r"do\s+it|do\s+that|try|update|revise|rewrite|change|fix|new\s+one|second\s+(?:draft|copy|pass|fill|run|time|version)|start\s+over)\b", re.I)
_PASSIVE_ACK = re.compile(
    r"^\s*(?:good|okay|ok|thanks|thank\s+you|got\s+it|great|sounds\s+good|looks\s+good|nice|cool|alright|all\s+right|"
    r"perfect|awesome|fine|lovely|understood|noted|cheers|yep,?\s+thanks|yes,?\s+thanks|good,?\s+thanks|"
    r"good,?\s+how\s+is\s+it\s+going|how\s+is\s+it\s+going|how's\s+it\s+going|status|is\s+it\s+done)"
    r"[\s.!?,]*$", re.I)
_SHORT_GO = re.compile(
    r"^\s*(?:yes|yeah|yep|yup|sure|go\s+ahead|please\s+do|do\s+that|do\s+it|ok(?:ay)?\s+start|rewrite(?:\s+it)?|"
    r"(?:the\s+)?(?:latter|former|first|second|third|last|other)(?:\s+one)?)\s*[.!]*\s*$", re.I)


_SYSTEM_START = threading.local()      # b31 talk-refill round 3: the code's own start of a job for a stated reason (a held row with fix rounds left)


@contextlib.contextmanager
def system_start():
    """Inside this block a job start is the SYSTEM's: the duplicate guard, which reads the User's words of the turn, does not apply."""
    _SYSTEM_START.on = True
    try:
        yield
    finally:
        _SYSTEM_START.on = False


def one_at_a_time_on(env=None) -> bool:
    """(CRISSA_TALK_REFILL_ONE_ROAD, code default 0; b31 12-25 S12 round 3.) 1 = a fill job for a template is not started while another fill job
    for the same template is queued or running, whatever the output name or the User's words; 0 = the guard of before (words only)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_TALK_REFILL_ONE_ROAD", "0")).strip().lower() in ("1", "true", "yes", "on")


def _template_key(args) -> str:
    """The template of a job's args as one key: the file it names when it resolves, else its lower-cased name."""
    try:
        from . import job_chain, local_docs
        raw = str(job_chain.template_of(args) or "").strip()
        if not raw:
            return ""
        src, err = local_docs.resolve_readable_file(raw)
        return str(src.resolve()) if (src is not None and not err) else raw.lower()
    except Exception:  # noqa: BLE001
        return ""


def is_cancelling(j: dict) -> bool:
    """(b31 S108 mend 5.) A job whose cancel was asked and has not landed yet (it stops before its next step): it is not a job that is 'still
    running for this template', so a new fill of the template is filed behind it and starts when the cancel has landed (one worker), with no second ask."""
    return bool((str((j or {}).get("id") or "") in _STATE["cancel"] or (j or {}).get("cancel_asked")) and (j or {}).get("state") in ("queued", "running"))


def active_fill_for(args) -> dict | None:
    """The fill job of the same template that is queued or running (the output name does not matter); None when there is none."""
    key = _template_key(args)
    if not key:
        return None
    for j in reversed(_all()):
        if j.get("kind") == "helpers" and j.get("state") in ("queued", "running") and _template_key(j.get("args") or {}) == key and not is_cancelling(j):
            return j
    return None


def _cleared_refusal(args):
    """b31 S19 d (CRISSA_TALK_REFILL_ONE_ROAD): the refusal text for a fill job beside a list the check has cleared, or None."""
    try:
        from . import display_call, job_chain
        return job_chain.cleared_fill_refusal(args, str(display_call._ASKED.get("t") or ""))
    except Exception:  # noqa: BLE001
        return None


def _dup_of(kind: str, args) -> dict | None:
    """(12-19 live take: 'Good.' started a SECOND fill, CRISSA_JOB_DUP_GUARD, default 1; 0 = today) The fill job of the SAME template that is
    running or finished in the last DUP_WINDOW_S, when this turn's words (the User's own, set at the turn's start) carry no instruction
    ('Good.', 'Okay.', 'Thanks.'): the job to answer with, else None. A plain new ask ('fill it again', 'redo it') is an instruction."""
    if str(os.environ.get("CRISSA_JOB_DUP_GUARD", "1")).strip().lower() in ("0", "off", "false", "no", "") or not _fill_job(kind, args):
        return None
    try:
        from . import display_call, job_chain
        words = " ".join(str(display_call._ASKED.get("t") or "").split())
        if not words or _INSTRUCTION.search(words):
            return None                                  # no turn words (no evidence) or a real instruction: today's road
        tpl_key = _template_key(args) or str(job_chain.template_of(args) or "").strip().lower()
        if not tpl_key:
            return None
        now = NOW()
        for j in reversed(_all()):
            jargs = j.get("args") or {}
            j_key = _template_key(jargs) or str(job_chain.template_of(jargs) or jargs.get("template") or "").strip().lower()
            if j.get("kind") != "helpers" or j_key != tpl_key:
                continue
            if j.get("state") in ("queued", "running"):
                return j
            if j.get("state") == "done" and now - float(j.get("finished") or 0) < DUP_WINDOW_S:
                if "?" not in words and _SHORT_GO.match(words) and not _PASSIVE_ACK.match(words):
                    continue
                return j
    except Exception:  # noqa: BLE001 - the guard is never worth a failed start
        return None
    return None


def _refused_text(args) -> str:
    """b31 S108: the answer to a start that is refused because a job for the template is queued, running or just finished: its state, facts only."""
    try:
        from . import job_chain
        return job_chain.refused_state_for(args)
    except Exception:  # noqa: BLE001
        return "No second job was started."


_TURN = {"starts": 0}


def note_turn_start() -> None:
    _TURN["starts"] += 1


def turn_starts() -> int:
    return int(_TURN["starts"])


def reset_turn_starts() -> None:
    """Called once at the start of each USER turn, spoken or typed (ear_bridge.crissa_reply); never at a display round."""
    _TURN["starts"] = 0
    try:
        from . import job_chain
        job_chain.forget_refused_rewrites()          # b31 12-29: a refused rewrite counts in its own turn only
    except Exception:  # noqa: BLE001
        pass


def max_starts_per_turn() -> int:
    """config/job-queue.json `max_starts_per_turn` (shipped 3): the most jobs one talk turn may start by the brain's own calls."""
    try:
        return max(1, int(config_value("max_starts_per_turn", 3)))
    except (TypeError, ValueError):
        return 3


def _fill_job(kind: str, args) -> bool:
    """A helpers job that goes on to fill a template (the chain road): the one kind whose real steps the work page shows."""
    try:
        from . import job_chain
        return kind == "helpers" and bool(job_chain.wants_chain(args if isinstance(args, dict) else {}))
    except Exception:  # noqa: BLE001
        return False


def _facts_block(jid: str) -> str:
    """The finished helpers' CHECKED facts of this job (capped), so a turn that carries a job on works from real figures, never its own."""
    try:
        from . import job_chain
        t = job_chain.facts_for_status(jid)
    except Exception:  # noqa: BLE001
        t = ""
    return ("\n  CHECKED FACTS FROM THE HELPERS (each checked by code against its page; work only from these figures, never invent one; "
            "a figure not listed here is not known yet):\n" + t) if t else ""


def _validate(k: dict, args) -> str:
    fn = k.get("validate")
    if not fn:
        return ""
    try:
        return str(fn(args if isinstance(args, dict) else {}) or "")
    except Exception:  # noqa: BLE001 - a check that breaks never blocks a plain job
        return ""


# ---------------------------------------------------------------- job_status with no job: the running one first (b31 S52, 12-26)
def _status_running_mode() -> str:
    """CRISSA_JOB_STATUS_RUNNING: '1' (the tool returns the running-first text), 'report' (the old text is returned and the new one is
    logged), '' (off: the text of before, to the character)."""
    v = str(os.environ.get("CRISSA_JOB_STATUS_RUNNING", "0")).strip().lower()
    return "1" if v in ("1", "true", "yes", "on") else ("report" if v == "report" else "")


def _making(job: dict) -> str:
    """What a job is making, from its own arguments (the template and the output name of a fill; the file a check reads)."""
    a = job.get("args") if isinstance(job.get("args"), dict) else {}
    out = str(a.get("output_name") or "").strip()
    tpl = str(a.get("template") or "").strip()
    if out or tpl:
        return "the %s" % (out or Path(tpl).stem.replace("_", " "))
    if a.get("name"):
        return "the check of %s" % a["name"]
    return str(job.get("title") or _label(job))


def _copy_line(job: dict) -> str:
    """A finished check job: the copy it made, with its state from the files in the outputs folder the job names ('' when unknown)."""
    a = job.get("args") if isinstance(job.get("args"), dict) else {}
    if job.get("kind") != "judge" or not a.get("name") or not a.get("out_dir"):
        return ""
    try:
        from . import review_stamp
        out_dir = Path(str(a["out_dir"]))
        checked = review_stamp.tag_name(str(a["name"]), "CHECKED")
        if (out_dir / checked).exists():
            return "  %s made a CHECKED copy: %s" % (job["id"], checked)
        return "  %s made no CHECKED copy: %s stays a DRAFT" % (job["id"], a["name"])
    except Exception:  # noqa: BLE001 - a status never fails for want of this line
        return ""


def _status_running_text(jobs: list) -> str:
    running = [j for j in jobs if j.get("state") == "running"]
    waiting = [j for j in jobs if j.get("state") == "queued"]
    finished = [j for j in jobs if j.get("state") not in ("running", "queued")][-5:]
    parts = []
    if running or waiting:
        parts.append("NOT FINISHED (running or waiting to start: what each is making is not written yet, so nothing of it is checked; "
                     "tell the User plainly which is running and which is waiting):")
        for j in reversed(running):
            parts.append("%s is running: it is making %s." % (j["id"], _making(j)))
            parts.append(_describe(j))
        for j in reversed(waiting):
            parts.append("%s is waiting to start: it will make %s." % (j["id"], _making(j)))
            parts.append(_describe(j))
    if finished:
        parts.append("FINISHED (newest first; each copy is named with its job and its state):")
        for j in reversed(finished):
            parts.append(_describe(j))
            c = _copy_line(j)
            if c:
                parts.append(c)
    return "\n".join(parts)


def _status_running_log(text: str) -> None:
    """Report mode: the record of what the running-first text would have been."""
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn({"event": "job_status_running_would", "running": text.count(" is running: it is making "), "waiting": text.count(" is waiting to start: it will make "), "chars": len(text), "text": text[:2500]})
    except Exception:  # noqa: BLE001
        pass


def _with_goal(kind, args):
    """(b31 12-28, CRISSA_JOB_OPEN_LOOP) a fill job carries, as `goal`, only the words of the identified User's own turn that started it
    (the brain's tool call, the bulk hand-over and the fill start all end here). A start made by the system (a fix round) never takes a
    turn's words: it keeps the goal of the job it fixes and is marked `fix_round`. Off = the args as they are, byte for byte."""
    try:
        from . import open_loop
        if not open_loop.on() or not _fill_job(kind, args):
            return args
        if getattr(_SYSTEM_START, "on", False):
            return open_loop.fix_round_args(args)
        if str(args.get("goal") or "").strip():
            return args
        from . import display_call, todo_carry
        if not _is_user():
            return args
        words = todo_carry.his_words(display_call._ASKED.get("t") or "").strip()
        return dict(args, goal=words[:2000]) if words else args
    except Exception:  # noqa: BLE001
        return args


def run(name: str, args) -> str:
    a = args if isinstance(args, dict) else {}
    try:
        if not _is_user():
            raw = "%s works only for the person who is identified here; nothing was done." % name
        elif name == "start_background_job":
            kind = str(a.get("kind") or "")
            with _LOCK:
                k = _KINDS.get(kind)
            if k is None or not k["tool_ok"]:
                raw = "unknown job kind: %s. Kinds: %s." % (kind, ", ".join(x for x in kinds() if _KINDS[x]["tool_ok"]) or "none")
            elif _validate(k, a.get("args")):
                raw = _validate(k, a.get("args"))
            elif _fill_job(kind, a.get("args")) and not getattr(_SYSTEM_START, "on", False) and active_fill_for(a.get("args")) is not None:
                j = active_fill_for(a.get("args"))
                raw = (("NOT STARTED: " + _refused_text(a.get("args"))) if one_at_a_time_on() else        # b31 S108 mend 1: the facts-only answer at ONE_ROAD = 1; the text the one-job guard had at 1 stays at 0
                       ("NOT STARTED: %s is still %s for this template, and a second fill of the same template is not started while one is. "
                        "Tell the User in one plain sentence that the list is being made and the result follows; do not start another.\n%s"
                        % (j["id"], "queued" if j.get("state") == "queued" else "running", _describe(j))))
            elif not getattr(_SYSTEM_START, "on", False) and turn_starts() >= max_starts_per_turn():
                raw = ("NOT STARTED: %d jobs were already started in this turn; the most one turn starts is %d."
                       % (turn_starts(), max_starts_per_turn()))
            elif (one_at_a_time_on() and _fill_job(kind, a.get("args")) and not getattr(_SYSTEM_START, "on", False)
                  and _cleared_refusal(a.get("args")) is not None):
                raw = _cleared_refusal(a.get("args"))
            elif not getattr(_SYSTEM_START, "on", False) and _dup_of(kind, a.get("args")) is not None:
                j = _dup_of(kind, a.get("args"))
                try:
                    from . import display_call
                    fn = display_call._JWLOG["fn"]
                    if fn is not None:
                        fn({"event": "job_start_refused_duplicate", "job": j["id"], "state": j.get("state"), "words": str(display_call._ASKED.get("t") or "")[:80]})
                except Exception:  # noqa: BLE001
                    pass
                raw = (("NOT STARTED: " + _refused_text(a.get("args"))) if one_at_a_time_on() else          # b31 S108 mend 1: facts only at ONE_ROAD = 1; at 0 the base's own text, byte for byte
                       ("NOT STARTED: %s already %s for this template and the User's words ask nothing new, so no second job was made. "
                        "Answer with its status in one plain sentence; start a new one only if the User asks to fill it again.\n%s%s"
                        % (j["id"], "runs" if j.get("state") in ("queued", "running") else "has finished", _describe(j), _facts_block(j["id"]))))
            else:
                steps = a.get("steps") if isinstance(a.get("steps"), list) else None
                jid = enqueue(kind, _with_goal(kind, a.get("args")) if isinstance(a.get("args"), dict) else {}, steps)
                if not getattr(_SYSTEM_START, "on", False):
                    note_turn_start()
                st = status(jid)
                kept = ("\nThe name %s was already taken, so this job writes %s; the earlier file is kept." % (st["renamed_from"], st["writes"])
                        if st.get("renamed_from") else "")
                raw = ("Started %s in the background; it is on the board and runs while you talk. Tell the User in one plain "
                       "sentence that it started. Do not wait for it.%s\n%s" % (jid, kept, _describe(st)))
                if _fill_job(kind, a.get("args")) and work("begin", jid, title=(status(jid) or {}).get("title") or ""):
                    raw += ("\nTHE WORK PAGE IS UP on the sheet and shows each step of this job as it happens, the template filling in "
                            "last. Say in a few words that the User can watch it fill on the sheet. Do not put the board or any other "
                            "page of your own on the sheet for this job.")
        elif name == "job_status":
            if a.get("job"):
                j = status(str(a["job"]))
                raw = _describe(j) if j else "No such job: %s." % a["job"]
                if j:
                    raw += _facts_block(j["id"])
            else:
                js = _all()[-6:]
                raw = "\n".join(_describe(j) for j in js) if js else "No background jobs."
                _mode = _status_running_mode()
                if _mode and js:
                    _new = _status_running_text(_all())
                    if _mode == "1":
                        raw = _new
                    else:
                        _status_running_log(_new)
        elif name == "cancel_job":
            raw = cancel(str(a.get("job") or ""))
        else:
            raw = "Unknown job tool."
    except Exception as exc:  # noqa: BLE001
        raw = "%s stopped: %s" % (name, type(exc).__name__)
    return cap_tool_output(raw, 6000 if name == "job_status" else 2500)
