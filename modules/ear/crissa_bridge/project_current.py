"""(b31 12-24, the User's words: 'switch project folders ... a projects mindset and a cron to keep them current.') THE CURRENT PROJECT.

Several projects sit side by side under <documents>/Projects (projects.py). ONE of them is the current project:

  - the `project` tool's verb switch (name) sets it, current says which it is and how it stands, leave ends it; an open sets it too
    (so the plain ask 'switch to the X project', which is an open, does). It is kept in <state home>/project-current.json, so it is
    still the current project after a restart, and it stays until the next switch. Only the identified User's turn changes it.
  - later asks work inside it: a project verb given no name works on it; a loose name that two projects answer means its file
    (job_chain.unique_file, which answers with the full path); the spoken 'fill the <template>' takes its template; the User's
    turns carry one note (note(): the project, its folder, its state, a few file names; in Office the counts and no file name),
    so the brain picks its paths from that folder; and a bare file name that is not found is answered with its full path in the
    current project (local_docs). A bare name is never read from the current project silently: a read's record and a job's list
    keep the path they were given and open it again later, so a path must mean the same file after the next switch.
  - THE KEEP-CURRENT JOB (refresh / keep_all / on_job / start): after work in a project its PLAN.md gets a part under the heading
    '## Kept current': one State line, the files made, the work done, what is open. Everything in it is read from records the bridge
    already has: the folder's listing, the plan's pieces, the outputs folder's review records (<name>.review.json), the job queue's
    records. No brain ask, no outside call, and never a figure, a value, a check's reason or a line a brain wrote: names, states and
    counts only. It runs when a job ends (the queue's own listener), when the plan is written, and on a timer in the bridge
    (every five minutes as shipped). PLAN.md is written only when its kept part would CHANGE (so a quiet
    project's file keeps its date) and only inside Projects (projects._write: a temp file and os.replace; a link is refused).
    The job never ADDS a file to a folder: a folder that has no PLAN.md (documents dropped in by hand) gets none from it, and its
    state is still said from the records (the note, the verb current); the kept part appears the day a plan is written there
    (one switch, the last named below, lets the job make the PLAN.md itself after the first work). The work-done lines are kept
    in the file itself, so they outlive the job records (the queue keeps forty, and an Office close removes them all).

Nothing here leaves the machine and nothing is deleted. An Office close leaves the pointer and the files (they are the User's).
CRISSA_PROJECT_CURRENT, default 1 (0 = none of it: the tool, the reads and PLAN.md are as before).
CRISSA_PROJECT_CURRENT_NOTE, default 1 (0 = the note alone is left out of the turns; the switch still works).
CRISSA_PROJECT_KEEP_S, default 300 (the seconds between the timer's passes; 0 = no timer, a job's end still keeps the plan).
CRISSA_PROJECT_KEEP_NEW_PLAN, default 0 (1 = after work in a folder that has no PLAN.md the keep-current job makes one)."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from . import folder_facts, library, projects

ENV = "CRISSA_PROJECT_CURRENT"
NOTE_ENV = "CRISSA_PROJECT_CURRENT_NOTE"
KEEP_ENV = "CRISSA_PROJECT_KEEP_S"
NEW_PLAN_ENV = "CRISSA_PROJECT_KEEP_NEW_PLAN"
KEEP_DEFAULT_S = 300.0
FIRST_WAIT_S = 90.0                # the first timer pass: after the bridge is ready, never on a turn's path
VERBS = ("switch", "current", "leave")
KEPT = "## Kept current"
KEPT_LEAD = ("Crissa keeps this part from the records of the work: files made, jobs run, what is open. It is written again when "
             "something changes; write your own notes above it.")
MAX_LOG = 30
MAX_FILES = 12
MAX_OPEN = 20
MAX_RECORDS = 300
NOTE_NAMES_MAX = 6
NOTE_CACHE_S = 15.0
END_EVENTS = ("done", "failed", "cancelled")
_OFF = ("0", "off", "false", "no", "")
_LOCK = threading.RLock()
_CACHE: dict = {"key": None, "t": 0.0, "text": ""}
_KEEPER: dict = {"stop": threading.Event(), "thread": None}
_REC: dict = {}                    # review record file -> (its time and size, the few keys read here): a record is parsed once
_REC_KEYS = ("output", "template", "template_path", "draft")

TOOL_MORE = (" The CURRENT project: switch (name) makes that project the current one, and later asks work inside its folder, its "
             "PLAN and its documents until the next switch; current says which project is current and how it stands; leave ends "
             "it (no project is current, nothing is removed). A verb given no name works on the current project.")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return projects.on(e) and str(e.get(ENV, "1")).strip().lower() not in _OFF


def note_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(NOTE_ENV, "1")).strip().lower() not in _OFF


def keep_s(env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(str(e.get(KEEP_ENV, "300")).strip() or KEEP_DEFAULT_S))
    except ValueError:
        return KEEP_DEFAULT_S


def new_plan_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(NEW_PLAN_ENV, "0")).strip().lower() in ("1", "on", "true", "yes")


def tool(base: dict) -> dict:
    """The `project` tool with the three verbs added: a copy; the base tool is never changed in place."""
    t = json.loads(json.dumps(base))
    f = t["function"]
    f["description"] = f["description"] + TOOL_MORE
    f["parameters"]["properties"]["verb"]["enum"] = list(f["parameters"]["properties"]["verb"]["enum"]) + list(VERBS)
    return t


def forget() -> None:
    with _LOCK:
        _CACHE.update(key=None, t=0.0, text="")


def _slim(rec: dict) -> dict:
    """The few keys of a review record this file reads: names and counts. The record's fields, values and reasons are not held."""
    out = {k: str(rec.get(k) or "") for k in _REC_KEYS}
    out["reviews"] = int(rec.get("reviews") or 0)
    out["flags"] = max(len(rec.get("last_reasons") or []), len(rec.get("last_flags") or []))
    ol = rec.get("open_loop") if isinstance(rec.get("open_loop"), dict) else {}
    if ol.get("papers"):                                  # b31 12-29: what the open-loop check's state is read from: keys and row names, no value
        from . import open_loop_check
        oc = rec.get("open_check") if isinstance(rec.get("open_check"), dict) else {}
        raw_open = oc.get("rows_open") if isinstance(oc.get("rows_open"), (list, tuple)) else []
        raw_said = ol.get("said") if isinstance(ol.get("said"), dict) else {}
        said = {str(k): True for k in raw_said}
        out["loop"] = {"open_loop": {"papers": True, "said": said},
                       "open_check": {"status": str(oc.get("status") or ""), "rows_open": list(raw_open), "pass_failed": bool(oc.get("pass_failed"))} if oc else {},
                       "status": str(rec.get("status") or ""), "output": out.get("output", ""), "draft": out.get("draft", ""),
                       "fields": [{"name": str(k), "footnote": open_loop_check.row_label(rec, k)} for k in list(raw_open) + list(said)]}
    return out


def reset() -> None:
    """Tests, and a restart in small: what is held in memory goes; the pointer file stays."""
    forget()
    with _LOCK:
        _REC.clear()
    _KEEPER["stop"] = threading.Event()
    _KEEPER["thread"] = None


# ---------------------------------------------------------------- the pointer

def path() -> Path:
    return Path(library.HOME) / "project-current.json"


def _load() -> dict:
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(".%s.%d.tmp" % (p.name, os.getpid()))
    tmp.write_text(json.dumps(d), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def remembered() -> str:
    """The name the pointer holds, whether or not its folder is there."""
    return str(_load().get("name") or "") if on() else ""


def name() -> str:
    """The current project's folder name; '' when there is none or its folder is not in Projects now."""
    n = remembered()
    if n and n in projects.names():
        return n
    if n and "/" in n and projects.pages_on():          # b31 12-28: a project below a fund / client folder is kept by its path below Projects
        d = projects.root() / n
        wp = projects._pages()
        if wp.is_project_dir(d) and not wp.inside_project(projects, d) and wp.rel_of(projects, d) == n:
            return n
    return ""


def folder() -> Path | None:
    n = name()
    return (projects.root() / n) if n else None


def set_current(n: str) -> str:
    """Make the project n current; returns the name that was current before ('' for none)."""
    with _LOCK:
        old = _load()
        prev = str(old.get("name") or "")
        if prev != n:
            _save({"name": n, "since": time.time(), "before": prev})
            try:
                from . import job_hold
                job_hold.switch_deal("Projects/" + n)
            except Exception:  # noqa: BLE001
                pass
        forget()
    return prev


def _key(d: Path) -> str:
    """What the pointer holds for a project folder: its name, or (a project below a fund / client folder) its path below Projects."""
    if d.parent == projects.root() or not projects.pages_on():
        return d.name
    try:
        return projects._pages().rel_of(projects, d)
    except (OSError, ValueError):
        return d.name


def opened(d: Path) -> None:
    """projects.v_open's call: an opened project is the current one. Never raises."""
    try:
        if on():
            set_current(_key(d))
    except Exception:  # noqa: BLE001
        pass


def _since() -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(_load().get("since") or 0)))
    except (TypeError, ValueError, OverflowError):
        return ""


def _office() -> bool:
    """Is the Privacy row in Office (fail closed: on and not readable = Office)? False with the Privacy row off."""
    try:
        from . import privacy_calls
        if not privacy_calls.on():
            return False
        m = privacy_calls._mod()
        return True if m is None else str(m.mode(privacy_calls.HOME)) == "office"
    except Exception:  # noqa: BLE001
        return True


# ---------------------------------------------------------------- the facts (records only)

def _n(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _is_project(d: Path) -> bool:
    try:
        return d.is_dir() and not d.is_symlink() and d.parent.resolve() == projects.root().resolve() and not d.name.startswith(".")
    except OSError:
        return False


def _project_of(raw) -> Path | None:
    """The project folder a file path lies in (a path as a job or a review record holds it), or None."""
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        p = Path(s).expanduser()
        if not p.is_absolute():
            p = library.docs_dir() / p
        p = Path(os.path.realpath(p))
        r = projects.root().resolve()
        if r not in p.parents:
            return None
        d = projects.root() / p.relative_to(r).parts[0]
        return d if _is_project(d) else None
    except (OSError, ValueError, IndexError):
        return None


def _records() -> list:
    """The outputs folder's review records, newest last: [(record, outputs folder)]. Read only."""
    try:
        from . import template_fill
        out = template_fill.output_dir()
        files = sorted(out.glob("*.review.json"), key=lambda p: p.stat().st_mtime)[-MAX_RECORDS:]
    except Exception:  # noqa: BLE001
        return []
    recs, seen = [], set()
    for sc in files:
        try:
            st = sc.stat()
            key, stamp = str(sc), (st.st_mtime_ns, st.st_size)
            with _LOCK:
                held = _REC.get(key)
            if held is None or held[0] != stamp:
                rec = json.loads(sc.read_text(encoding="utf-8"))
                held = (stamp, _slim(rec) if isinstance(rec, dict) else {})
                with _LOCK:
                    _REC[key] = held
        except (OSError, ValueError, TypeError):
            continue
        seen.add(key)
        if held[1].get("output") and held[1].get("template_path"):
            recs.append((held[1], out))
    with _LOCK:
        for key in [k for k in _REC if k not in seen]:
            _REC.pop(key, None)
    return recs


def _jobs() -> list:
    try:
        from . import job_queue
        return list(job_queue._all())
    except Exception:  # noqa: BLE001
        return []


def _job_items(job: dict) -> list:
    a = job.get("args") if isinstance(job.get("args"), dict) else {}
    items = a.get("jobs") if isinstance(a.get("jobs"), list) else a.get("briefs")
    return [str(x.get("document") or "").strip() for x in (items or []) if isinstance(x, dict) and str(x.get("document") or "").strip()]


def _job_template(job: dict) -> str:
    a = job.get("args") if isinstance(job.get("args"), dict) else {}
    return str(a.get("template") or a.get("template_path") or "").strip()


def _job_projects(job: dict, recs: list) -> list:
    """The project folders a job's own paths lie in (its template, its documents; a check job: the template its file was filled from)."""
    a = job.get("args") if isinstance(job.get("args"), dict) else {}
    paths = [_job_template(job)] + _job_items(job)
    if job.get("kind") == "judge" and str(a.get("name") or "").strip():
        nm = Path(str(a["name"])).name
        paths += [rec["template_path"] for rec, _o in recs if str(rec.get("output")) == nm]
    out = []
    for s in paths:
        d = _project_of(s)
        if d is not None and d not in out:
            out.append(d)
    return out


def _job_what(job: dict) -> str:
    """What a job is, from its kind and its file names; never its title, its steps or its line (a brain may have written those)."""
    a = job.get("args") if isinstance(job.get("args"), dict) else {}
    docs, tpl = _job_items(job), _job_template(job)
    if tpl:
        return "fill %s from %s" % (Path(tpl).name, _n(len(docs), "document"))
    if docs:
        return "read %s" % _n(len(docs), "document")
    if job.get("kind") == "judge" and str(a.get("name") or "").strip():
        return "check %s" % Path(str(a["name"])).name
    return "a %s job" % re.sub(r"[^a-z0-9_-]+", "", str(job.get("kind") or "").lower())[:24]


def _stamp(t) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(t)))
    except (TypeError, ValueError, OverflowError):
        return time.strftime("%Y-%m-%d %H:%M")


def _made_lines(d: Path, recs: list) -> tuple:
    """(lines, how many are not checked, the names of the templates filled): one line per deliverable filled from this project's
    templates whose file is in the outputs folder now. States and counts; never a reason's words."""
    from . import review_stamp
    mine = [(rec, out) for rec, out in recs if _project_of(rec.get("template_path")) == d]
    drafts = {}
    for rec, out in mine:                               # the newest record per draft name; a checked copy's own record is told by its draft
        nm = str(rec["output"])
        if review_stamp.tag_of(nm) in ("CHECKED", "APPROVED"):
            nm = rec["draft"] or review_stamp.tag_name(nm, "DRAFT")
            drafts.setdefault(nm, (rec, out, False))
        else:
            drafts[nm] = (rec, out, True)
    lines, unchecked, filled = [], 0, set()
    for nm, (rec, out, own) in drafts.items():
        approved, checked = review_stamp.tag_name(nm, "APPROVED"), review_stamp.tag_name(nm, "CHECKED")
        if (out / approved).exists():
            lines.append("- %s: APPROVED copy written" % approved)
        elif (out / checked).exists():
            lines.append("- %s: CHECKED copy written" % checked)
        elif not (out / nm).exists():
            continue                                    # the file is not in the outputs folder now: not a file made any more
        else:
            unchecked += 1
            from . import open_loop_check
            st = open_loop_check.state(rec["loop"], out) if rec.get("loop") else None
            if st:
                lines.append("- %s: %s" % (nm, {
                    "open": "DRAFT, NOT checked: the check left %s open: %s" % (_n(len(st[2]), "row"), open_loop_check.rows_say(st[2])),
                    "failed": "DRAFT, NOT checked: the check could not be made", "draft": "DRAFT, NOT checked: the check did not clear it",
                    "checked": "DRAFT, NOT checked: the checked copy is not there",
                    "running": "DRAFT, the check has not finished", "not run": "DRAFT, the check has not run yet"}[st[0]]))
            elif not own or not rec["reviews"]:
                lines.append("- %s: DRAFT, the check has not run yet" % nm)
            else:
                lines.append("- %s: DRAFT, NOT checked: the check held it with %s" % (nm, _n(rec["flags"], "flag")))
        filled.add(rec["template"])
    return lines[-MAX_FILES:], unchecked, filled


def facts(d: Path, plan: tuple | None = None, recs: list | None = None, jobs: list | None = None) -> dict:
    """What the records say of one project, as plain lists. Never raises for a missing file; reads only."""
    from . import local_docs
    goal, pieces = plan if plan is not None else projects.read_plan(d)
    recs = _records() if recs is None else recs
    jobs = _jobs() if jobs is None else jobs
    docs, templates, drafts = [], [], []
    try:
        rows = sorted(local_docs._scan_root(d), key=lambda r: r[1].lower())
    except Exception:  # noqa: BLE001
        rows = []
    for _m, rel, _p, _sz in rows:
        parts = Path(rel).parts
        if len(parts) == 1 and parts[0].lower() in projects.NOTE_NAMES:
            continue
        if parts[0] == "notes":
            continue
        if parts[0] == "drafts":
            drafts.append(rel)
        elif "template" in parts[-1].lower():
            templates.append(rel)
        else:
            docs.append(rel)
    made, unchecked, filled = _made_lines(d, recs)
    log, running = [], []
    for j in jobs:
        if d not in _job_projects(j, recs):
            continue
        st = str(j.get("state") or "")
        if st in END_EVENTS:
            log.append("- %s %s %s: %s" % (_stamp(j.get("finished")), j.get("id"), st, _job_what(j)))
        elif st in ("queued", "running"):
            running.append("- %s %s: %s" % (j.get("id"), st, _job_what(j)))
    open_ = ["- piece %d (%s, %s): %s" % (i, p["owner"], p["status"], p["title"]) for i, p in enumerate(pieces, 1) if p["status"] != "done"]
    open_ += ["- template not filled yet: %s" % t for t in templates if Path(t).name not in filled]
    open_ += [ln.split(":", 1)[0].replace("- ", "- not checked: " if ": DRAFT, NOT checked: the check " in ln and ": the check held " not in ln
                                          else "- not checked yet: ", 1) for ln in made if ": DRAFT" in ln]
    open_ += running
    return {"name": d.name, "goal": goal, "pieces": pieces, "docs": docs, "templates": templates, "drafts": drafts, "made": made,
            "unchecked": unchecked, "log": log, "running": running, "open": open_[:MAX_OPEN]}


def state_line(f: dict) -> str:
    """One short line: the folder, the plan, what was made, what runs."""
    pieces = f["pieces"]
    out = "%s, %s." % (_n(len(f["docs"]), "document"), _n(len(f["templates"]), "template"))
    if not pieces:
        out += " Plan: no pieces yet."
    else:
        todo = sum(1 for p in pieces if p["status"] != "done")
        rev = sum(1 for p in pieces if p["status"] == "for review")
        out += " Plan: %d of %s open%s." % (todo, _n(len(pieces), "piece"), (", %d for your review" % rev) if rev else "")
    n = len(f["made"]) + len(f["drafts"])
    if n:
        out += " Files made: %d%s." % (n, (", %d not checked" % f["unchecked"]) if f["unchecked"] else "")
    else:
        out += " Nothing made yet."
    if f["running"]:
        out += " Jobs waiting or running: %d." % len(f["running"])
    return out


# ---------------------------------------------------------------- the kept part of PLAN.md

def _split(text: str) -> tuple:
    """(the plan above the kept part, the kept part or '')."""
    m = re.search(r"^%s\s*$" % re.escape(KEPT), text, re.M)
    if not m:
        return text, ""
    return text[:m.start()], text[m.start():]


def _old_log(tail: str) -> list:
    out, inside = [], False
    for ln in tail.splitlines():
        if ln.strip() == "Work done:":
            inside = True
            continue
        if inside:
            if ln.startswith("- "):
                out.append(ln.rstrip())
            else:
                inside = False
    return out


def _kept(f: dict, old_log: list, now: float | None = None) -> str:
    log = sorted(set(old_log) | set(f["log"]))[-MAX_LOG:]
    out = [KEPT, "", KEPT_LEAD, "", "State: %s" % state_line(f), "As of: %s" % _stamp(time.time() if now is None else now)]
    made = list(f["made"]) + ["- drafts folder: %s" % Path(x).name for x in f["drafts"][:MAX_FILES]]
    for head, lines in (("Files made:", made), ("Work done:", log), ("Open:", f["open"])):
        if lines:
            out += ["", head] + lines
    return "\n".join(out) + "\n"


def _has_work(f: dict) -> bool:
    return bool(f["made"] or f["drafts"] or f["log"] or f["running"])


def _same(a: str, b: str) -> bool:
    drop = lambda t: "\n".join(ln for ln in t.strip().splitlines() if not ln.startswith("As of: "))   # noqa: E731
    return drop(a) == drop(b)


def plan_with_kept(d: Path, plan_text: str, goal: str, pieces: list) -> str:
    """projects.py's call when it writes a plan: the plan's text with the kept part under it, brought up to date for these pieces.
    The plan's text alone when the project has no kept part and no work. Never raises."""
    try:
        if not on():
            return plan_text
        try:
            _head, tail = _split((d / "PLAN.md").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            tail = ""
        f = facts(d, plan=(goal, pieces))
        if not tail and not _has_work(f):
            return plan_text
        forget()
        return plan_text.rstrip("\n") + "\n\n" + _kept(f, _old_log(tail))
    except Exception:  # noqa: BLE001
        return plan_text


def refresh(d: Path, recs: list | None = None, jobs: list | None = None) -> bool:
    """Bring one project's PLAN.md up to date. True = the file was written (its kept part changed). Never raises."""
    try:
        if not on() or not _is_project(d):
            return False
        d = projects.root() / d.name                    # one spelling of the folder: the records are matched against it
        with projects._LOCK:
            p = d / "PLAN.md"
            try:
                text, there = p.read_text(encoding="utf-8", errors="replace"), True
            except OSError:
                text, there = "", False
            head, tail = _split(text)
            f = facts(d, recs=recs, jobs=jobs)
            if not tail and not _has_work(f):
                return False
            if not there and not new_plan_on():
                return False                            # no PLAN.md here: the job adds no file to a folder (see the top of this file)
            new = _kept(f, _old_log(tail))
            if tail and _same(tail, new):
                return False
            if not head.strip():
                head = projects._plan_text(d.name, "", [])
            projects._write(p, head.rstrip("\n") + "\n\n" + new)
        forget()
        return True
    except Exception:  # noqa: BLE001 - a link, a full disk, a folder that went away: the bookkeeping never stops a turn or a job
        return False


def keep_all() -> int:
    """One pass over every project (the timer's work). Returns how many plans were written."""
    if not on():
        return 0
    try:
        recs, jobs = _records(), _jobs()
        return sum(1 for n in projects.names() if refresh(projects.root() / n, recs, jobs))
    except Exception:  # noqa: BLE001
        return 0


def on_job(event, job) -> None:
    """The job queue's listener: a job that ended in a project brings that project's plan up to date. Never raises."""
    try:
        if event not in END_EVENTS or not isinstance(job, dict) or not on():
            return
        recs = _records()
        for d in _job_projects(job, recs):
            refresh(d, recs)
    except Exception:  # noqa: BLE001
        pass


def stop() -> None:
    _KEEPER["stop"].set()


def start(log=None, first_wait_s: float | None = None) -> "threading.Thread | None":
    """The bridge's call at its start: the queue's listener, and one daemon thread for the timer pass (none when the period is 0).
    Never raises."""
    try:
        if not on():
            return None
        from . import job_queue
        if on_job not in job_queue.LISTENERS:
            job_queue.LISTENERS.append(on_job)
        period = keep_s()
        if period <= 0:
            return None
        ev = _KEEPER["stop"]

        def body() -> None:
            wait = FIRST_WAIT_S if first_wait_s is None else first_wait_s
            while not ev.wait(wait):
                wait = max(5.0, period)
                n = keep_all()
                if n and log:
                    try:
                        log({"event": "project_kept", "n": n})
                    except Exception:  # noqa: BLE001
                        pass
        t = threading.Thread(target=body, name="project-keep", daemon=True)
        _KEEPER["thread"] = t
        t.start()
        return t
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- the note the brain reads

def note() -> str:
    """One note for the identified User's turn: the current project, its folder, its state and a few of its file names (Office: the
    counts and no file name). '' when there is none, when the note is off, or when the turn is not the identified User's."""
    try:
        if not on() or not note_on() or not projects._is_user():
            return ""
        d = folder()
        if d is None:
            return ""
        office = _office()
        now = time.time()
        with _LOCK:
            if _CACHE["key"] == (d.name, office, folder_facts.mode()) and now - _CACHE["t"] < NOTE_CACHE_S:
                return _CACHE["text"]
        f = facts(d)
        text = ("The current project is \"%s\", in the folder Projects/%s of the documents folder. The User is working in it until "
                "they switch to another: take the documents, the template, the PLAN and the notes they speak of from this folder "
                "first (a file's path there is Projects/%s/ and the file's name), and a project call with no name works on it. "
                "Its state: %s" % (d.name, d.name, d.name, state_line(f)))
        files = [Path(x).name for x in f["docs"] + f["templates"]]
        if files and not office:
            more = len(files) - NOTE_NAMES_MAX
            text += " Its files: %s%s." % (", ".join(files[:NOTE_NAMES_MAX]), (" and %d more" % more) if more > 0 else "")
        fm = folder_facts.mode()                       # b31 12-27 (S100 A): every file with its kind, read from the file
        if fm != "0":
            try:
                if fm == "1":                          # the turn's path: the cache only (50 ms); a worker reads the rest in the background
                    new_files = folder_facts.note_for_turn(d, office)
                    if new_files:
                        text = text.split(" Its files: ")[0] + " " + new_files
                else:                                  # report: the would-be text is built AFTER this turn's path, by the one worker
                    folder_facts.report_async("note", d, office, text)
            except Exception:  # noqa: BLE001 - the note is never worth a failed turn
                pass
        with _LOCK:
            _CACHE.update(key=(d.name, office, fm), t=now, text=text)
        return text
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- the verbs (projects.run calls them for the identified User)

def v_switch(a: dict) -> str:
    if not projects._clean(a.get("name"), 120):
        have = projects.names()
        return "project switch needs the project's name." + ((" I have: %s." % ", ".join(have[:8])) if have else " There are none yet.")
    d, bad = projects._need(a.get("name"))
    if bad:
        return bad
    was = name()
    prev = set_current(_key(d))
    projects.OPENED["name"] = d.name
    goal, pieces = projects.read_plan(d)
    f = facts(d, plan=(goal, pieces))
    rows = projects.folder_rows(d)
    holds = projects.folder_sentence(d.name, rows, None) if any(not r["note"] for r in rows) else ""
    tail = projects.to_board(d.name, pieces) if pieces else ""
    if was == _key(d):
        lead = "\"%s\" is already the current project." % d.name
    else:
        lead = "Now working in \"%s\"%s." % (d.name, (" (before: \"%s\")" % prev) if prev and prev != d.name else "")
    return "%s State: %s%s%s" % (lead, state_line(f), (" " + holds) if holds else "", tail)


def v_current(a: dict) -> str:
    kept = remembered()
    d = folder()
    if d is None:
        have = projects.names()
        if kept:
            return ("The current project was \"%s\", but its folder is not in Projects now; nothing was changed.%s"
                    % (kept, (" I have: %s." % ", ".join(have[:8])) if have else " There are no projects there."))
        return "No project is current." + ((" I have: %s." % ", ".join(have[:8])) if have else " There are none yet.")
    f = facts(d)
    since = _since()
    out = "The current project is \"%s\"%s. State: %s" % (d.name, (" (since %s)" % since) if since else "", state_line(f))
    if f["open"]:
        out += "\nOpen:\n" + "\n".join(f["open"][:8])
    return out


def v_leave(a: dict) -> str:
    kept = remembered()
    if not kept:
        return "No project was current; nothing was changed."
    with _LOCK:
        _save({"name": "", "since": time.time(), "before": kept})
        forget()
    return "Left \"%s\": no project is current now. Its folder and its plan stay as they are." % kept


_VERB = {"switch": v_switch, "current": v_current, "leave": v_leave}
