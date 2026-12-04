"""team: her own tool for background work (2026-12-03, foreman 02; plan share PLAN-20261203-super-agent-integration.md
section 5). DARK: offered only with CRISSA_TEAM=1.

THREE VERBS, nothing else:
    file     hand one job to her team, in plain words, with a short title. It returns AT ONCE: the job runs in the
             background and never holds a spoken turn.
    state    how her jobs stand (one, or the newest few).
    result   a finished job's text.
When a job ends she has ONE line to say ("The team finished <title>."); the bridge says it when she is idle in an open
session and he is not talking (announcer below), never over him and never over her own line.

THE BACKEND (the first one): a local openmausbot 0.1.187 server (CRISSA_TEAM_URL: no default; unset = the tool is
not offered and a job is refused, so a team never lands on whatever happens to answer a guessed port) whose
OpenAI-compatible engine is pointed at the DOOR's team route (lib/crissa_door.py: http://127.0.0.1:<door>/team/v1), so
its bots reach her brain only between her turns and only with the tools a team needs to hand work between its own
bots. A job runs as `openmausbot run <lead> --message-file ask.txt --on-input stop --export <job>/export`:
    a bot that would need a person (a permission, a credential, a question) STOPS the job: it ends as refused;
    the job's folder (<state home>/team/jobs/<id>) holds the ask, the run's output, the export and result.txt.
The runner is its own process group, so a bridge restart does not end a job; state / result settle a finished job
from its files.

Switches: CRISSA_TEAM=1 (offer the tool), CRISSA_TEAM_CMD (the openmausbot command; default on PATH),
CRISSA_TEAM_URL, CRISSA_TEAM_LEAD (the bot a job goes to; "Lead"), CRISSA_TEAM_TIMEOUT ("30m"),
CRISSA_TEAM_MAX (jobs at once, 2), CRISSA_TEAM_ANNOUNCE=0 (no spoken line; state still says it)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .home import HOME

ON_ENV = "CRISSA_TEAM"
ROOT = HOME / "team"
JOBS = ROOT / "jobs"
SAID = ROOT / "said.json"
ASK_MAX = 4000
TITLE_MAX = 60
RESULT_CHARS = 2000
LIST_N = 5
_LOCK = threading.Lock()

ASK_HEAD = ("A job from Crissa for her team. Work only in words: no shell, no browser, no files, no outside service. "
            "If a teammate helps, ask them and wait for their answer. Return only the finished text, plain words, at "
            "most 1,500 characters. If the job cannot be done in words, say so in one sentence.\n\nTitle: %s\n\nJob:\n%s\n")

TOOL = {"type": "function", "function": {
    "name": "team",
    "description": ("Your own team of helper bots for work that can take minutes (drafting, summarising, comparing, "
                    "planning). verb=file hands them one job and returns at once: say one short line that it is "
                    "filed, then carry on; you will be told when it is done. verb=state says how your jobs stand. "
                    "verb=result gives a finished job's text. Never file a job he did not ask for."),
    "parameters": {"type": "object", "properties": {
        "verb": {"type": "string", "enum": ["file", "state", "result"]},
        "job": {"type": "string", "description": "file: what the team should do, in plain words, with every fact it "
                                                 "needs (it cannot see this conversation)"},
        "title": {"type": "string", "description": "file: a short name for the job, a few words"},
        "id": {"type": "string", "description": "state / result: the job's id; leave out for the newest"},
    }, "required": ["verb"]}}}
GLOSS = "team (hand a longer job to your helper bots in the background; ask how it stands; get its result)"


def _env(k: str, d: str) -> str:
    return str(os.environ.get(k, d) or d).strip()


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def url(env=None) -> str:
    """The team server's address (CRISSA_TEAM_URL), or '' when none is named."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_TEAM_URL") or "").strip()


def tools() -> list:
    return [TOOL] if on() and url() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == "team"


def command() -> str:
    c = _env("CRISSA_TEAM_CMD", "openmausbot")
    c = c if os.path.sep in c else (shutil.which(c) or "")
    return c if c and os.path.isfile(c) and os.access(c, os.X_OK) else ""


def run(name: str, args: dict) -> str:
    """One call, done: the line she reads back. A failure is a NOT DONE line, never raised."""
    a = args if isinstance(args, dict) else {}
    try:
        verb = str(a.get("verb") or "").strip().lower()
        if verb == "file":
            return file_job(str(a.get("job") or ""), str(a.get("title") or ""))
        if verb == "state":
            return state(str(a.get("id") or ""))
        if verb == "result":
            return result(str(a.get("id") or ""))
        return "NOT DONE: verb is file, state or result"
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: %s" % type(e).__name__


# ---- jobs on disk -------------------------------------------------------------------------------------------------------
def _read(d: Path) -> dict:
    try:
        return json.loads((d / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(d: Path, job: dict) -> None:
    tmp = d / "job.json.tmp"
    tmp.write_text(json.dumps(job, indent=1), encoding="utf-8")
    os.replace(tmp, d / "job.json")


def _dirs() -> list:
    try:
        return sorted((p for p in JOBS.iterdir() if (p / "job.json").is_file()), key=lambda p: p.name, reverse=True)
    except OSError:
        return []


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def settle(d: Path) -> dict:
    """A running job whose runner has ended is settled from its files: completed / refused / failed, result.txt."""
    job = _read(d)
    if job.get("state") != "running" or _alive(job.get("pid")):
        return job
    out = {}
    try:
        out = json.loads((d / "run.json").read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        out = {}
    rc = job.get("rc")
    text = str(((out.get("reply") or {}) if isinstance(out, dict) else {}).get("text") or "").strip()
    st = str((out or {}).get("state") or "")
    if st == "completed" and text:
        job["state"] = "completed"
        (d / "result.txt").write_text(text + "\n", encoding="utf-8")
    elif rc == 3 or any(w in st.lower() for w in ("need", "input", "cancel", "stop")):
        job["state"] = "refused"
        job["why"] = ("a helper wanted a person's answer (a permission, a sign-in or a question) or the job was "
                      "stopped; nothing was done in its place")
    else:
        job["state"] = "failed"
        log = ""
        try:
            log = (d / "run.log").read_text(encoding="utf-8", errors="replace")[-600:]
        except OSError:
            pass
        m = re.findall(r'"reason":"([^"]{1,160})"', log)
        job["why"] = (m[-1] if m else (st or "the team did not answer")) + (" (exit %s)" % rc if rc is not None else "")
    job["ended_at"] = job.get("ended_at") or time.time()
    job["line"] = say_line(job)
    _write(d, job)
    return job


def say_line(job: dict) -> str:
    t = job.get("title") or "your job"
    if job.get("state") == "completed":
        return "The team finished %s." % t
    if job.get("state") == "refused":
        return "The team stopped %s: a helper wanted a person's answer." % t
    return "The team could not finish %s." % t


def _running() -> int:
    return sum(1 for d in _dirs() if settle(d).get("state") == "running")


def _slug(t: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:32]
    return s or "job"


def file_job(ask: str, title: str, *, popen=None) -> str:
    ask = str(ask or "").strip()
    title = " ".join(str(title or "").split())[:TITLE_MAX].strip(" .")
    if not ask:
        return "NOT DONE: say what the team should do (job)"
    if len(ask) > ASK_MAX:
        return "NOT DONE: the job is longer than %d characters; say it shorter" % ASK_MAX
    if not title:
        title = " ".join(ask.split()[:6])[:TITLE_MAX]
    cmd = command()
    if not cmd:
        return "NOT DONE: no team is installed here"
    if not url():
        return "NOT DONE: no team server is named here (CRISSA_TEAM_URL)"
    with _LOCK:
        cap = int(_env("CRISSA_TEAM_MAX", "2") or 2)
        if _running() >= cap:
            return "NOT DONE: %d team jobs are already running; ask how they stand first" % cap
        jid = time.strftime("%Y%m%d-%H%M%S") + "-" + _slug(title)
        d = JOBS / jid
        d.mkdir(parents=True, exist_ok=False)
        (d / "ask.txt").write_text(ASK_HEAD % (title, ask), encoding="utf-8")
        argv = [cmd, "run", _env("CRISSA_TEAM_LEAD", "Lead"), "--task", "new", "--title", title,
                "--wait", "job", "--timeout", _env("CRISSA_TEAM_TIMEOUT", "30m"),
                "--on-input", "stop", "--on-timeout", "stop", "--export", str(d / "export"), "--force", "--json",
                "--message-file", str(d / "ask.txt")]
        env = dict(os.environ, OPENMAUSBOT_URL=url())
        job = {"id": jid, "title": title, "ask": ask, "filed_at": time.time(), "state": "running", "argv": argv}
        _write(d, job)
        out = open(d / "run.json", "wb")
        err = open(d / "run.log", "wb")
        try:
            p = (popen or subprocess.Popen)(argv, cwd=str(d), stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                                            env=env, start_new_session=True)
        except OSError as e:
            job.update(state="failed", why="the team did not start (%s)" % type(e).__name__, ended_at=time.time())
            job["line"] = say_line(job)
            _write(d, job)
            return "NOT DONE: the team did not start"
        finally:
            out.close()
            err.close()
        job["pid"] = p.pid
        _write(d, job)
    threading.Thread(target=_reap, args=(p, d), name="team-job", daemon=True).start()
    return "FILED with your team as %s. It runs in the background; you will be told when it is done." % title


def _reap(p, d: Path) -> None:
    try:
        rc = p.wait()
    except Exception:  # noqa: BLE001
        rc = None
    job = _read(d)
    job["rc"] = rc
    job["pid"] = None
    _write(d, job)
    settle(d)


def _pick(jid: str):
    ds = _dirs()
    if jid:
        ds = [d for d in ds if d.name == jid or d.name.endswith(jid) or jid.lower() in d.name]
    return ds


def _ago(ts) -> str:
    s = max(0, time.time() - float(ts or time.time()))
    return "%d s" % s if s < 90 else "%d min" % (s // 60)


def state(jid: str = "") -> str:
    ds = _pick(jid)[: (1 if jid else LIST_N)]
    if not ds:
        return "No team jobs%s." % (" with that id" if jid else " yet")
    rows = []
    for d in ds:
        j = settle(d)
        st = j.get("state")
        if st == "running":
            rows.append("%s (%s): running for %s" % (j.get("title"), d.name, _ago(j.get("filed_at"))))
        elif st == "completed":
            rows.append("%s (%s): done %s ago" % (j.get("title"), d.name, _ago(j.get("ended_at"))))
        else:
            rows.append("%s (%s): %s - %s" % (j.get("title"), d.name, st, j.get("why") or ""))
    return "Team jobs: " + "; ".join(rows) + "."


def result(jid: str = "") -> str:
    ds = _pick(jid)
    if not jid:
        ds = [d for d in ds if settle(d).get("state") == "completed"] or ds
    if not ds:
        return "No team jobs%s." % (" with that id" if jid else " yet")
    d = ds[0]
    j = settle(d)
    if j.get("state") != "completed":
        return state(d.name)
    try:
        text = (d / "result.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return "NOT DONE: the result file is missing"
    mark_said(d.name)                                 # he has it now: no separate line for it
    return "Result of %s: %s" % (j.get("title"), text[:RESULT_CHARS])


# ---- the one line she says ----------------------------------------------------------------------------------------------
def _said() -> set:
    try:
        return set(json.loads(SAID.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


def mark_said(jid: str) -> None:
    s = _said()
    if jid in s:
        return
    s.add(jid)
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp = SAID.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(s)[-500:]), encoding="utf-8")
    os.replace(tmp, SAID)


def next_line():
    """(job id, line) of the oldest ended job not yet said, or None."""
    said = _said()
    for d in reversed(_dirs()):
        if d.name in said:
            continue
        j = settle(d)
        if j.get("state") not in (None, "running") and j.get("line"):
            return d.name, j["line"]
    return None


def announce_on() -> bool:
    return on() and _env("CRISSA_TEAM_ANNOUNCE", "1") not in ("0", "off", "false", "no")


def announcer(idle, speak, *, every_s: float = 2.0, quiet_s: float = 3.0, stop=None, log=None) -> None:
    """Say each ended job's line once: only after `idle()` has been true for quiet_s (she is not speaking or
    answering, he is not talking, the session is open). `speak(line)` blocks while she says it."""
    since = None
    while not (stop and stop.is_set()):
        try:
            nxt = next_line() if announce_on() else None
            if nxt and idle():
                since = since or time.time()
                if time.time() - since >= quiet_s:
                    jid, line = nxt
                    mark_said(jid)
                    if log:
                        log({"event": "team_line", "job": jid, "line": line})
                    speak(line)
                    since = None
            else:
                since = None
        except Exception as e:  # noqa: BLE001 - the announcer never takes the bridge down
            if log:
                log({"event": "team_line_failed", "error": type(e).__name__})
        if stop:
            stop.wait(every_s)
        else:
            time.sleep(every_s)
