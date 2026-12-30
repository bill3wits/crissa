"""THE JUDGE ON EVERY DELIVERABLE (build 30, T6; CRISSA_JUDGE_BACKGROUND, default 0 = dark; needs CRISSA_JOB_QUEUE).

His direction 12-16: every file Crissa writes is born DRAFT by code; a judge clears it to CHECKED in the background; it keeps its
place under the Priority setting (with Speech first the stamp may not clear during a conversation: 'this is fine'); a third stamp,
APPROVED, is a person's. With the switch off everything is build 29: the check runs in line right after fill_template.

  QUEUE    the bridge no longer runs review_deliverable in line after a fill: it files a 'judge' job on job_queue and the turn goes on.
  JOB      one step: review_call's deterministic check (every figure traced, sums re-added, placeholders found) and, when
           CRISSA_REVIEW_SUB is on, the blind sub. Before each brain call it asks lib/face_first_gate.py in the lane 'other'
           (it holds while Crissa is on the air, up to its own cap; a gate that cannot read state never blocks).
  OTHER FILES  a file the file skill writes is born DRAFT too (the name carries -DRAFT, a stamp sits inside where the format
           allows) and gets the same job. A file with no fill record (prose) cannot be traced by code: the judge records
           'needs a person' and clears nothing.
  APPROVED approve_deliverable (the identified User, by voice): writes -APPROVED beside the CHECKED copy with the person and the
           time. Never automatic; refuses a file that is not CHECKED.
  RECORD   one line per verdict in <state home>/logs/judge.jsonl (in Office: the shape only, no file name).
"""
from __future__ import annotations

import datetime
import json
import os
import time
from pathlib import Path

from . import job_queue, review_call, review_stamp
from .home import HOME
from .local_docs import USER_LEVELS, cap_tool_output

ENV = "CRISSA_JUDGE_BACKGROUND"
NAME = "approve_deliverable"
JUDGE_LIMIT_S = 900.0
_ASKER = {"level": None, "voice": False, "person": ""}
GATE_FACTORY = None                       # tests set it; None = lib/face_first_gate.Gate(enabled=True)
_GATE: dict = {"g": None}

APPROVE_TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": ("Approve a file the checker has cleared: writes a copy marked APPROVED (with the person and the time) beside the "
                    "CHECKED copy. Only on the User's own spoken word, such as 'approve it'; never by yourself. Refuses a file that is "
                    "not CHECKED. Works only for the identified User."),
    "parameters": {"type": "object", "properties": {
        "deliverable": {"type": "string", "description": "The CHECKED file's name, as the checker's result gave it"}},
        "required": ["deliverable"]}}}
GLOSS = "approve_deliverable (a person's APPROVED copy beside the CHECKED one)"


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on") and job_queue.on(e)


def note_asker(level, user_voice, person: str = "") -> None:
    _ASKER["level"], _ASKER["voice"], _ASKER["person"] = level, bool(user_voice), str(person or "")


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def tools() -> list:
    return [APPROVE_TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


# ---------------------------------------------------------------- the Priority gate
# The queue waits on lib/face_first_gate.py (lane 'other') before each step of a kind registered uses_brain (job_queue.gate_wait);
# the judge's kind says it uses the brain only when the blind sub is on, so the gate is asked once, before the step.
GATE_FACTORY = None                       # kept for old callers; the queue's own factory is job_queue.GATE_FACTORY


def gate_wait(label: str = "judge") -> None:
    job_queue.gate_wait(label)


def _gated_ask(messages):
    return review_call.ask_brain(messages)


def _uses_brain(job: dict) -> bool:
    a = job.get("args") or {}
    if a.get("open_check"):
        return True                                           # the check after the open loop asks the brain
    try:
        rec = review_call.load_record(Path(str(a.get("out_dir"))) / str(a.get("name")))
        if not rec:
            return False
        return review_call.sub_on() or (review_call.meaning_mode() == "report" and review_call.meaning_possible(rec))
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- the record
def _office() -> bool:
    try:
        from . import file_skill_call
        return bool(file_skill_call.office())
    except Exception:  # noqa: BLE001
        return False


def _log(name: str, verdict: str, **kw) -> None:
    try:
        p = Path(HOME) / "logs" / "judge.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        row = {"ts": round(time.time(), 1), "verdict": verdict}
        if not _office():
            row["file"] = name
            if kw.get("dir"):
                row["dir"] = str(kw.pop("dir"))
        row.update(kw)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _speakable(name: str) -> str:
    from . import job_hold
    return job_hold.speakable_name(name)


def needs_person_line(name: str) -> str:
    return "The file %s is a draft that needs a person to read it; nothing here can check it." % _speakable(name)


# ---------------------------------------------------------------- the job
def register() -> None:
    """The 'judge' kind on the queue (the bridge calls it at its start). Not open to the brain's start_background_job."""
    job_queue.register_kind("judge", _step, label="Check the file", tool_ok=False, uses_brain=_uses_brain)


def is_open_loop_draft(name: str, out_dir: str) -> bool:
    """True when the draft's record says the open loop wrote it (CRISSA_JOB_OPEN_LOOP): the old row review is not run on it."""
    try:
        rec = review_call.load_record(Path(str(out_dir)) / str(name))
        return bool(rec and (rec.get("open_loop") or {}).get("papers"))
    except Exception:  # noqa: BLE001
        return False


def enqueue_for(name: str, out_dir: str):
    """File a judge job for one DRAFT: the job id, or None (off, or not the identified User's turn)."""
    if not on() or not _is_user():
        return None
    try:                                                       # b31 12-28: a draft the open loop wrote is checked by its own check, never by the row review
        if is_open_loop_draft(name, out_dir):
            from . import open_loop_check
            return open_loop_check.enqueue(name, out_dir)      # its job id, or None when it has none to queue (a check is queued or the file is checked)
    except Exception:  # noqa: BLE001
        return None
    try:
        return job_queue.enqueue("judge", {"name": str(name), "out_dir": str(out_dir)},
                                 ["Check the figures in %s" % _speakable(name)], limit_s=JUDGE_LIMIT_S,
                                 title="check of %s" % _speakable(name))
    except Exception:  # noqa: BLE001 - a judge that cannot be queued leaves a plain DRAFT
        return None


def _meaning_counts(rd: dict) -> dict:
    """(b30 12-23, D) the counts of the meaning question for the judge log (never its words)."""
    return {k: rd[k] for k in ("meaning_asked", "meaning_no") if k in rd}


def _step(job: dict, i: int, title: str):
    a = job.get("args") or {}
    if a.get("open_check"):                                    # a draft the open loop wrote: a second blind pass and a comparison, not the row review
        from . import open_loop_check
        return open_loop_check.step(job)
    name, out_dir = str(a.get("name") or ""), Path(str(a.get("out_dir") or ""))
    path = out_dir / name
    if not path.is_file():
        _log(name, "file gone")
        return {"result": "the file is no longer there", "line": ""}
    if not review_call.load_record(path):                      # prose, or any file the checker has no fill record for
        _log(name, "needs a person", dir=str(out_dir))
        return {"result": "needs a person", "line": needs_person_line(name)}
    try:
        from . import privacy_calls
        privacy_calls.note_open("review_deliverable", {})
    except Exception:  # noqa: BLE001
        pass
    with review_call.trusted():
        res, rd = review_call.run_detail("review_deliverable", {"deliverable": name}, out_dir=out_dir, ask=_gated_ask)
    if rd.get("deliverable"):
        job_queue.work("step", job.get("id"), tool="review_deliverable", args={"deliverable": name}, result=str(res)[:600], detail=rd)   # b30 12-19: the check on the work page
    if not rd.get("deliverable"):
        _log(name, "not run")
        return {"result": "not run: %s" % res[:120], "line": "The file %s stays a draft: the check did not run." % _speakable(name)}
    n = int(rd.get("traced") or 0)
    if rd.get("verdict") == "CHECKED":
        _log(name, "CHECKED", traced=n, **_meaning_counts(rd))
        f = rd.get("checked_file") or name
        return {"result": "CHECKED: %d figure%s traced; wrote %s" % (n, "" if n == 1 else "s", f),
                "line": "Done. The file %s is checked: %d figure%s traced to the documents." % (
                    _speakable(f), n, "" if n == 1 else "s")}
    k = len(rd.get("flags") or [])
    _log(name, "FAILED", flags=k)
    # (b30 12-18, S4) the verdict carries its REASONS: per flag the field, the value written, the kind, what the source says and where,
    # one compact line each (ten fit in the queue's 1,500 characters); the spoken line names the first flag in plain words.
    whys = rd.get("why") or [review_call.flag_reason(f) for f in (rd.get("flags") or [])]
    head = "FAILED: %d problem%s; stays a draft" % (k, "" if k == 1 else "s")
    spoken = rd.get("spoken") or "The check found %d problem%s in %s, so it stays a draft." % (k, "" if k == 1 else "s", _speakable(name))
    return {"result": head + "\n" + review_call.reasons_text(whys, 10, 135), "line": spoken}


# ---------------------------------------------------------------- born DRAFT (the file skill's writes)
def born_draft_on() -> bool:
    return on() and _is_user()


def draft_name(name: str) -> str:
    return review_stamp.tag_name(name, "DRAFT")


def stamp_data(data: bytes, suffix: str) -> bytes:
    try:
        return review_stamp.stamp_bytes(data, suffix, review_stamp.DRAFT_TEXT)[0]
    except Exception:  # noqa: BLE001 - the name still says DRAFT
        return data


# ---------------------------------------------------------------- APPROVED
def _last_judge_row(name: str):
    """The newest judge.jsonl row for a file name, or None (Office rows carry no name, so they never match)."""
    try:
        rows = [json.loads(x) for x in (Path(HOME) / "logs" / "judge.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return None
    mine = [r for r in rows if r.get("file") == name and r.get("verdict") != "APPROVED"]
    return mine[-1] if mine else None


def _approve(args: dict, out_dir, today: str, clock: str) -> str:
    if not _is_user():
        return "approve_deliverable works only for the person who is identified here; nothing was approved."
    from . import template_fill
    root = (out_dir or template_fill.output_dir()).resolve()
    nm = str(args.get("deliverable") or "").strip()
    if not nm or "/" in nm or "\\" in nm or ".." in nm or nm.startswith("."):
        return "approve_deliverable needs the CHECKED file's plain file name in the outputs folder."
    path = (root / nm).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return "Refused: the file is not in the outputs folder."
    row = None
    if not path.is_file():                              # a prose draft the file skill wrote lives where it was written
        row = _last_judge_row(nm)
        if row and row.get("verdict") == "needs a person" and row.get("dir"):
            path = (Path(row["dir"]) / nm).resolve()
            root = path.parent
    if not path.is_file():
        return "No file %s in the outputs folder, and the judge has not finished reading a file of that name." % nm
    tag = review_stamp.tag_of(path.name)
    unchecked = False
    if tag == "DRAFT":
        row = row or _last_judge_row(path.name)
        if row and row.get("verdict") == "needs a person":
            if path.stat().st_mtime > float(row.get("ts") or 0) + 1:
                return "%s changed after the judge went over it; wait for the judge to go over it again." % path.name
            unchecked = True
    if tag == "APPROVED":
        return "%s is already an APPROVED copy; nothing to do." % path.name
    if tag != "CHECKED" and not unchecked:
        return "%s is not CHECKED, so it cannot be approved. Only a file the checker has cleared can be." % path.name
    dst = root / review_stamp.tag_name(path.name, "APPROVED")
    if dst.exists():
        return "%s already exists; an approved copy is never overwritten." % dst.name
    now = datetime.datetime.now()
    date = today or now.strftime("%Y-%m-%d")
    clk = clock or now.strftime("%H:%M")
    person = _ASKER["person"] or "the User"
    stamp = (review_stamp.approved_unchecked_text if unchecked else review_stamp.approved_text)(date, clk, person)
    where = review_stamp.stamp_file(path, dst, stamp, detail="%s | checked copy: %s" % (stamp, path.name))
    if not unchecked:
        rec = review_call.load_record(path) or {}
        rec.update(status="APPROVED", approved_by=person, approved_at="%s %s" % (date, clk), checked_file=path.name, approved_file=dst.name)
        with open(review_call.record_path(dst), "x", encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
    _log(dst.name, "APPROVED", by=person)
    return ("APPROVED: wrote %s (%s; stamp: %s). The original stays. Tell the User in one plain sentence that it is approved."
            % (dst.name, where, stamp))


def run(name: str, args, *, out_dir=None, today: str = "", clock: str = "") -> str:
    a = args if isinstance(args, dict) else {}
    try:
        raw = _approve(a, out_dir, today, clock)
    except Exception as exc:  # noqa: BLE001
        raw = "approve_deliverable stopped: %s" % type(exc).__name__
    return cap_tool_output(raw, 1500)
