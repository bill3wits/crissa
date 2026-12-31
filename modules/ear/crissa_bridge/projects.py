"""(b30 12-17, his words: 'if we are working through anything we can put a placeholder in it. How about a skill to set up a new
project folder ... If we discuss a project, she can rough it out and loop through it with some work breakdown plan inside the folder
for review handoffs.') PROJECTS: a folder per piece of work, next to Library and Intake.

    <documents>/Projects/<Project name>/
        README.md   what it is, for whom, status
        PLAN.md     the work breakdown: numbered pieces, each with an owner (Crissa / You), a status (open / doing / for review /
                    done) and a one-line handoff note
        notes/      dated notes ('park this in <project>' drops one here)
        drafts/     Crissa's deliverables (stamped DRAFT by the review loop)
        sources/    copies from Library or Intake (never a move)

The tool `project` (verbs new | list | open | plan | step | park) is the brain's; plain asks ('new project X', 'open the X project',
'park this in X', 'what projects do we have') are answered with no brain ask (parse(), the bridge's _projects_turn). 'open' puts the
plan's open pieces on the board through board_call's own state, so the board and the folder say the same thing.
Writes are confined to Projects/ (a name is cleaned, a path is resolved and checked, a link is refused); every write is a temp file and
os.replace; there is NO delete verb (a project is parked, never removed). An Office close does not touch these files (they are the
User's); the board's copy is cleared by the board's own close step, as before. The identified User's turn only.

CRISSA_PROJECTS, default 1 (0 = nothing changes: no tool, no asks, no folder).

(b31 12-24) THE CURRENT PROJECT is project_current.py's (CRISSA_PROJECT_CURRENT, default 1): three more verbs (switch | current | leave),
an open makes the project current, a verb given no name works on the current project, and every plan written here keeps the part
'## Kept current' that the keep-current job writes under the pieces. Off = this file behaves as it did."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from . import board_call, library
from .local_docs import cap_tool_output

ENV = "CRISSA_PROJECTS"
VIEW_ENV = "CRISSA_PROJECT_FOLDER_VIEW"
FILL_ENV = "CRISSA_PROJECT_FILL_ASK"
NAME = "project"
VERBS = ("new", "list", "open", "plan", "step", "park")
STATUSES = ("open", "doing", "for review", "done")
OWNERS = {"crissa": "Crissa", "user": "You", "you": "You", "him": "You", "me": "Crissa", "i": "Crissa"}
MAX_PIECES = 30
MAX_TEXT = 400
USER_LEVELS = ("bau", "allow", "legacy")
_ASKER = {"level": None, "voice": False}
_LOCK = threading.RLock()
SUBDIRS = ("notes", "drafts", "sources")

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": ("The User's projects: one folder each under Projects, with a README and a PLAN (the work breakdown). Verbs: new "
                    "(name, goal, for_whom), list, open (name: puts the plan's open pieces on the board), plan (name, pieces: the "
                    "whole breakdown, each piece with title, owner crissa or user, an optional note; rough it out from the talk "
                    "or revise it, the pieces' states are kept), step (name, piece: the number or some words, status: open / "
                    "doing / for review / done, note: the one-line handoff), park (name, note: a dated note kept in the "
                    "project). Nothing is ever deleted. Works only for the identified User."),
    "parameters": {"type": "object", "properties": {
        "verb": {"type": "string", "enum": list(VERBS)},
        "name": {"type": "string", "description": "the project's name"},
        "goal": {"type": "string", "description": "new / plan: what the project is for, in a sentence"},
        "for_whom": {"type": "string", "description": "new: who it is for"},
        "pieces": {"type": "array", "description": "plan: the numbered pieces of the work breakdown, in order",
                   "items": {"type": "object", "properties": {
                       "title": {"type": "string"},
                       "owner": {"type": "string", "enum": ["crissa", "user"]},
                       "status": {"type": "string", "enum": list(STATUSES)},
                       "note": {"type": "string", "description": "the one-line handoff note"}},
                       "required": ["title"]}},
        "piece": {"type": "string", "description": "step: the piece's number or some of its words"},
        "status": {"type": "string", "enum": list(STATUSES), "description": "step: the piece's new state"},
        "note": {"type": "string", "description": "step / park: the handoff line, or the note to keep"}},
        "required": ["verb"]}}}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _current():
    """project_current when its switch is on, else None (b31 12-24). Imported late: that module reads this one."""
    try:
        from . import project_current
        return project_current if project_current.on() else None
    except Exception:  # noqa: BLE001
        return None


def tools() -> list:
    if not on():
        return []
    pc = _current()
    base = _pages().tool(TOOL) if pages_on() else TOOL      # b31 12-28 (CRISSA_WORKSPACE_PAGES, ships 0)
    return [pc.tool(base)] if pc else [base]


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def pages_on(env=None) -> bool:
    """(b31 12-28, CRISSA_WORKSPACE_PAGES, ships 0) AGENT.md, `under`, the verbs note and example, AGENT.md read back on open. 0 = as before."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_WORKSPACE_PAGES", "0")).strip().lower() in ("1", "true", "yes", "on")


def _pages():
    from . import workspace_pages
    return workspace_pages


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def prompt_line() -> str:
    if pages_on():
        return ("When the User talks through a piece of work, offer a project: project new (pass under for a company, fund, clinic, or client "
                "folder when there are several), then rough out the work breakdown with project plan (numbered pieces, an owner each) and ask "
                "the User to review the first cut. Keep AGENT.md current with project note, and mark a piece 'for review' with a one-line note "
                "when it is ready; read the project's PLAN before you revise it. Skills: 'workspace' and 'new-project'.")
    return ("When the User talks through a piece of work, offer a project: project new, then rough out the work breakdown with "
            "project plan (numbered pieces, an owner each) and ask the User to review the first cut. Mark a piece 'for review' with a "
            "one-line note when it is ready for them; read the project's PLAN before you revise it. 'new-project' is the skill.")


# ---------------------------------------------------------------- the folders

def root() -> Path:
    return library.docs_dir() / "Projects"


def ensure() -> None:
    root().mkdir(parents=True, exist_ok=True)


def _clean(s, n: int = MAX_TEXT) -> str:
    return " ".join(str(s or "").split())[:n]


def _write(p: Path, text: str) -> None:
    """One file, whole, in the Projects tree only: a temp file and os.replace."""
    r = root().resolve()
    q = p.parent.resolve() / p.name
    if r not in q.parents or p.is_symlink() or p.parent.is_symlink():
        raise ValueError("outside Projects")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(".%s.%d.tmp" % (p.name, os.getpid()))
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)


def names() -> list[str]:
    try:
        return sorted(d.name for d in root().iterdir() if d.is_dir() and not d.is_symlink() and not d.name.startswith("."))
    except OSError:
        return []


def folder_name(name: str) -> str:
    return library.safe_name(name)[:60]


def find(query: str) -> Path | None:
    d = _find_top(query)
    if d is None and pages_on():                 # b31 12-28: a project below a fund / client folder (made with `under`)
        d = _pages().find_nested(sys.modules[__name__], query)
    return d


def _find_top(query: str) -> Path | None:
    """The project folder a name points at: the exact name, else every word of the query is in the folder's name."""
    q = _clean(query, 120)
    if not q:
        return None
    for n in names():
        if n.lower() == q.lower() or n.lower() == folder_name(q).lower():
            return root() / n
    want = [w for w in library._words(q) if w not in library._SKIP | {"project", "projects"}]
    if not want:
        return None
    for n in names():
        if set(want) <= set(library._words(n)):
            return root() / n
    return None


# ---------------------------------------------------------------- PLAN.md

PIECE = re.compile(r"^\s*(\d+)\.\s+\[(open|doing|for review|done)\]\s+\((Crissa|You)\)\s+(.*?)(?:\s+(?:--|—)\s+handoff:\s*(.*))?\s*$")


def _plan_out(d: Path, goal: str, pieces: list) -> str:
    """The text PLAN.md gets: the plan, and under it the part the keep-current job keeps (b31 12-24; none with the switch off, or for
    a project nothing was done in)."""
    text = _plan_text(d.name, goal, pieces)
    pc = _current()
    return pc.plan_with_kept(d, text, goal, pieces) if pc else text


def _plan_text(name: str, goal: str, pieces: list) -> str:
    out = ["# Plan: %s" % name, "", "Goal: %s" % (goal or "(not said yet)"), "",
           "Owner is Crissa or You. Status is open, doing, for review or done. Each line ends with the handoff note.", ""]
    for i, p in enumerate(pieces, 1):
        out.append("%d. [%s] (%s) %s%s" % (i, p["status"], p["owner"], p["title"], (" -- handoff: " + p["note"]) if p.get("note") else ""))
    return "\n".join(out) + "\n"


def read_plan(d: Path) -> tuple[str, list]:
    try:
        text = (d / "PLAN.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "", []
    goal, pieces = "", []
    for ln in text.splitlines():
        if ln.startswith("Goal:"):
            goal = ln[5:].strip()
            goal = "" if goal.startswith("(not said") else goal
        m = PIECE.match(ln)
        if m:
            pieces.append({"status": m.group(2), "owner": m.group(3), "title": m.group(4).strip(), "note": (m.group(5) or "").strip()})
    return goal, pieces


def _piece(p, old: dict | None = None) -> dict | None:
    if not isinstance(p, dict):
        return None
    title = _clean(p.get("title"), 140)
    if not title:
        return None
    st = _clean(p.get("status")).lower()
    owner = OWNERS.get(_clean(p.get("owner")).lower()) or (old or {}).get("owner") or "Crissa"
    return {"title": title, "owner": owner,
            "status": st if st in STATUSES else (old or {}).get("status", "open"),
            "note": _clean(p["note"], 160) if "note" in p else (old or {}).get("note", "")}


def _find_piece(pieces: list, ref) -> int | None:
    s = _clean(ref, 120).lower()
    if not s:
        return None
    m = re.fullmatch(r"(?:piece\s+|step\s+|number\s+|#)?(\d+)\.?", s)
    if m:
        i = int(m.group(1)) - 1
        return i if 0 <= i < len(pieces) else None
    for i, p in enumerate(pieces):
        if s in p["title"].lower():
            return i
    want = set(library._words(s)) - library._SKIP
    for i, p in enumerate(pieces):
        if want and want <= set(library._words(p["title"])):
            return i
    return None


def _readme(name: str, goal: str, whom: str, status: str, pieces: list | None = None, started: str = "") -> str:
    n = len(pieces or [])
    done = sum(1 for p in pieces or [] if p["status"] == "done")
    rev = sum(1 for p in pieces or [] if p["status"] == "for review")
    return ("# %s\n\nWhat it is: %s\nFor whom: %s\nStatus: %s\nPieces: %d (%d done, %d for review)\nStarted: %s\n\n"
            "Folders: notes (dated notes), drafts (Crissa's deliverables, stamped DRAFT), sources (copies from the Library or the "
            "Intake). PLAN.md is the work breakdown.\n" % (name, goal or "(not said yet)", whom or "(not said yet)", status, n, done, rev,
                                                          started or time.strftime("%Y-%m-%d")))


def _readme_fields(d: Path) -> dict:
    try:
        t = (d / "README.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    f = {}
    for k in ("What it is", "For whom", "Started"):
        m = re.search(r"^%s: (.*)$" % k, t, re.M)
        f[k] = m.group(1).strip() if m else ""
    return f


def _status_word(pieces: list) -> str:
    if not pieces:
        return "no plan yet"
    if all(p["status"] == "done" for p in pieces):
        return "done"
    if any(p["status"] == "for review" for p in pieces):
        return "waiting on your review"
    return "in progress"


def _refresh_readme(d: Path, pieces: list) -> None:
    f = _readme_fields(d)
    goal, _ = read_plan(d)
    _write(d / "README.md", _readme(d.name, goal or f.get("What it is", ""), f.get("For whom", ""), _status_word(pieces), pieces,
                                    f.get("Started", "")))


# ---------------------------------------------------------------- the board

def board_rows(name: str, pieces: list) -> tuple[list, int]:
    """The plan's open pieces as board rows under one heading; trimmed to fit the board (returns the rows and how many were left off)."""
    todo = [(i, p) for i, p in enumerate(pieces, 1) if p["status"] != "done"]
    rows = [{"t": board_call._clean("Project: %s" % name), "h": True}]
    for i, p in todo:
        rows.append({"t": board_call._clean("%s (%s, %s)" % (p["title"], p["owner"], p["status"])), "m": ""})
    left = 0
    while len(rows) > 1 and board_call._over(rows):
        rows.pop()
        left += 1
    if left and len(rows) > 1:
        rows.pop()
        left += 1
        rows.append({"t": board_call._clean("...%d more in the plan" % left), "m": ""})
    return rows, left


def _on_board(name: str) -> bool:
    return any(board_call._is_heading(r) and r["t"] == board_call._clean("Project: %s" % name) for r in board_call._load())


def to_board(name: str, pieces: list, replace_mine_only: bool = True) -> str:
    """Put this project's section on the board (its own heading section is replaced; other sections stay). '' when the board is off."""
    if not board_call.on():
        return ""
    mine, left = board_rows(name, pieces)
    with board_call._LOCK:
        rows = [dict(r) for r in board_call._load()]
        head = mine[0]["t"]
        i = next((n for n, r in enumerate(rows) if board_call._is_heading(r) and r["t"] == head), None)
        if i is not None:
            end = i + 1
            while end < len(rows) and not board_call._is_heading(rows[end]):
                end += 1
            del rows[i:end]
        else:
            # one project at a time on the chalkboard: another project's section goes when this one is opened
            keep, skip = [], False
            for r in rows:
                if board_call._is_heading(r):
                    skip = r["t"].startswith("Project: ")
                if not skip:
                    keep.append(r)
            rows = keep
        new = rows + mine
        # the other sections must leave room; if they do not, this project's section is trimmed further
        while len(mine) > 2 and board_call._over(new):
            mine.pop()
            left += 1
            new = rows + mine
        if board_call._over(new):
            return " The board is too full to hold the plan; erase something from it first."
        board_call._save(new)
        board_call._changed(new)
    return " On the board: %d lines%s." % (len(mine) - 1, (" (%d more are in the plan)" % left) if left else "")


# ---------------------------------------------------------------- the verbs

def _need(name) -> tuple[Path | None, str]:
    d = find(name)
    if d is None and not _clean(name, 120):
        pc = _current()                      # b31 12-24: a verb given no name works on the current project
        d = pc.folder() if pc else None
    if d is None:
        have = names()
        return None, ("There is no project like \"%s\"." % _clean(name, 60)) + ((" I have: %s." % ", ".join(have[:8])) if have else " There are none yet.")
    return d, ""


def v_new(a: dict) -> str:
    name = folder_name(a.get("name") or "")
    if not name or name == "Untitled":
        return "project new needs a name."
    ensure()
    pages = pages_on()
    base = _pages().under_dir(sys.modules[__name__], a.get("under")) if pages else root()      # b31 12-28: a refused path = 'project stopped: ValueError'
    if (base / name).exists() or (base == root() and any(n.lower() == name.lower() for n in names())):
        return "There is already a project called \"%s\"; nothing was changed." % name
    if pages and name.lower() in _pages().BARRED:
        return "project new: a project cannot be called sources, drafts or notes; nothing was changed."
    d = base / name
    goal, whom = _clean(a.get("goal")), _clean(a.get("for_whom"), 160)
    for s in SUBDIRS:
        (d / s).mkdir(parents=True, exist_ok=True)
    pieces = [p for p in (_piece(x) for x in (a.get("pieces") or [])[:MAX_PIECES]) if p]
    _write(d / "PLAN.md", _plan_out(d, goal, pieces))
    _write(d / "README.md", _readme(name, goal, whom, _status_word(pieces), pieces))
    if pages:
        wp = _pages()
        _write(d / "AGENT.md", wp.agent_text(name, goal, whom, wp.where_line(sys.modules[__name__], d)))
    return ("Made the project \"%s\" in Projects, with a README, a PLAN and folders for notes, drafts and sources. %s" %
            (name, "Next: rough out the plan together." if not pieces else "The plan has %d pieces." % len(pieces))) + (
        (" It is in Projects/%s, with AGENT.md, the folder's memory." % d.relative_to(root()).as_posix()) if pages else "")


def v_list(a: dict) -> str:
    if pages_on():                           # b31 12-28: nested projects below a company / fund / client folder, omitting container-only top folders
        wp = _pages()
        nested = wp.nested_projects(sys.modules[__name__])
        containers = set()
        try:
            rr = root().resolve()
            for d in nested:
                try:
                    parts = d.resolve().relative_to(rr).parts
                    if len(parts) >= 2:
                        containers.add(parts[0])
                except (OSError, ValueError):
                    continue
        except OSError:
            pass
        ns = [(n, root() / n) for n in names() if wp.is_project_dir(root() / n) or n not in containers]
        ns += [(wp.rel_of(sys.modules[__name__], d), d) for d in nested]
    else:
        ns = [(n, root() / n) for n in names()]
    if not ns:
        return "There are no projects yet."
    out = []
    pc = _current()
    cur = pc.name() if pc else ""
    for n, d in ns:
        g, ps = read_plan(d)
        open_n = sum(1 for p in ps if p["status"] != "done")
        out.append("%s: %s, %d open of %d%s" % (n, _status_word(ps), open_n, len(ps), " (current)" if n == cur else ""))
    return "Projects (%d):\n%s" % (len(ns), "\n".join(out))


def v_open(a: dict) -> str:
    d, bad = _need(a.get("name"))
    if bad:
        return bad
    goal, pieces = read_plan(d)
    OPENED["name"] = d.name
    pc = _current()
    if pc:
        pc.opened(d)                         # b31 12-24: an opened project is the current one, kept over a restart
    lead, rows = "", []
    if view_on():
        rows = folder_rows(d)
        lead = folder_sentence(d.name, rows, pieces)               # b30 12-18 (S2): what IS in the folder, first
        if any(not r["note"] for r in rows):
            show_view(d.name, rows)
    if not pieces:
        if lead and rows:
            return lead
        return lead or ("\"%s\" is open, but its plan is empty. Goal: %s. Rough out the breakdown with plan." % (d.name, goal or "not said yet"))
    tail = to_board(d.name, pieces)
    return "%sOpened \"%s\". Goal: %s.%s\n%s" % (lead + "\n" if lead else "", d.name, goal or "not said yet", tail, render_plan(pieces))


def v_plan(a: dict) -> str:
    d, bad = _need(a.get("name"))
    if bad:
        return bad
    goal0, old = read_plan(d)
    ps = a.get("pieces")
    if not isinstance(ps, list) or not ps:
        return "project plan needs the pieces: a list, each with a title and an owner (crissa or user)."
    by_title = {o["title"].lower(): o for o in old}
    new = []
    for x in ps[:MAX_PIECES]:
        t = _clean((x or {}).get("title"), 140).lower() if isinstance(x, dict) else ""
        p = _piece(x, by_title.get(t))
        if p:
            new.append(p)
    if not new:
        return "project plan needs at least one piece with a title."
    goal = _clean(a.get("goal")) or goal0
    with _LOCK:
        _write(d / "PLAN.md", _plan_out(d, goal, new))
        _refresh_readme(d, new)
    tail = to_board(d.name, new) if _on_board(d.name) else ""
    return "The plan for \"%s\" is written (%d pieces); ask the User to review it.%s\n%s" % (d.name, len(new), tail, render_plan(new))


def v_step(a: dict) -> str:
    d, bad = _need(a.get("name"))
    if bad:
        return bad
    with _LOCK:
        goal, pieces = read_plan(d)
        i = _find_piece(pieces, a.get("piece"))
        if i is None:
            return "I cannot find that piece in \"%s\"; the pieces are:\n%s" % (d.name, render_plan(pieces))
        st = _clean(a.get("status")).lower()
        if st and st not in STATUSES:
            return "project step: status must be open, doing, for review or done."
        if st:
            pieces[i]["status"] = st
        if "note" in a and _clean(a.get("note")):
            pieces[i]["note"] = _clean(a.get("note"), 160)
        _write(d / "PLAN.md", _plan_out(d, goal, pieces))
        _refresh_readme(d, pieces)
    p = pieces[i]
    tail = to_board(d.name, pieces) if _on_board(d.name) else ""
    line = "Piece %d of \"%s\" is %s: %s." % (i + 1, d.name, p["status"], p["title"])
    if p["status"] == "for review":
        line += " HANDOFF for the User: %s (%s)%s" % (p["title"], p["owner"], (" - " + p["note"]) if p["note"] else "")
        try:
            _write(d / "notes" / "handoffs.md", _append(d / "notes" / "handoffs.md",
                                                       "%s  piece %d for review: %s%s\n" % (time.strftime("%Y-%m-%d %H:%M"), i + 1, p["title"],
                                                                                           (" - " + p["note"]) if p["note"] else "")))
        except (OSError, ValueError):
            pass
    return line + tail


def _append(p: Path, line: str) -> str:
    try:
        old = p.read_text(encoding="utf-8")
    except OSError:
        old = ""
    return old + line


def park(name: str, note: str) -> str:
    """A dated note into notes/ (the placeholder: 'park this in <project>')."""
    d, bad = _need(name)
    if bad:
        return bad
    note = " ".join(str(note or "").split())[:4000] or "(no text)"
    stamp = time.strftime("%Y-%m-%d %H:%M")
    with _LOCK:
        p = d / "notes" / ("%s.md" % time.strftime("%Y-%m-%d"))
        _write(p, _append(p, "## %s\n%s\n\n" % (stamp, note)))
    return "Parked in \"%s\", notes/%s." % (d.name, p.name)


def v_park(a: dict) -> str:
    return park(a.get("name"), a.get("note"))


def render_plan(pieces: list) -> str:
    return "\n".join("%d. [%s] (%s) %s%s" % (i, p["status"], p["owner"], p["title"], (" -- " + p["note"]) if p["note"] else "")
                     for i, p in enumerate(pieces, 1)) or "(no pieces yet)"


_VERB = {"new": v_new, "list": v_list, "open": v_open, "plan": v_plan, "step": v_step, "park": v_park}


def run(name: str, args) -> str:
    """One call. Never raises."""
    a = args if isinstance(args, dict) else {}
    try:
        if not _is_user():
            return "Projects work only for the person who is identified here; nothing was changed."
        verb = str(a.get("verb") or "").strip().lower()
        pc = _current()
        more = pc._VERB if pc else {}        # b31 12-24: switch | current | leave
        if pages_on():                       # b31 12-28: note | example
            wp = _pages()
            more = dict(more, note=lambda x: wp.v_note(sys.modules[__name__], x), example=lambda x: wp.v_example(sys.modules[__name__], x))
        if verb not in _VERB and verb not in more:
            return "project: verb must be one of %s." % ", ".join(VERBS + tuple(more))
        raw = (_VERB.get(verb) or more[verb])(a)
    except Exception as exc:  # noqa: BLE001
        raw = "project stopped: %s" % type(exc).__name__
    out = cap_tool_output(raw, 2600)
    if verb in ("open", "switch"):
        if pages_on():
            out += _pages().agent_tail(sys.modules[__name__], a)      # b31 12-28: the folder's memory, with the plan
        out += _facts_tail(out, a)
    return out


def _facts_tail(answer: str, a: dict) -> str:
    """b31 12-27 (CRISSA_PROJECT_FOLDER_FACTS, S100 A): the project tool's answer for the BRAIN also lists every file of the folder with its kind
    (folder_facts). Report = nothing added, the row logs what would be; 0 = nothing. The kit's own spoken open line (turn()) never has it."""
    try:
        from . import folder_facts
        fm = folder_facts.mode()
        if fm == "0":
            return ""
        d, bad = _need(a.get("name"))
        if bad or d is None:
            return ""
        pc = _current()
        office = bool(pc and pc._office())
        if fm != "1":                                  # report: built after the turn's path by the one worker, logged; nothing is added
            folder_facts.report_async("open", d, office, answer, opened=True)
            return ""
        txt = folder_facts.open_text(d, office)        # the tool's own answer (asked for): it reads, and warms the turn's cache
        if txt:
            return "\n" + txt
    except Exception:  # noqa: BLE001
        pass
    return ""


# ---------------------------------------------------------------- the folder view (b30 12-18, S2)
# 'open the X project and show me what is in the folder' answered 'its plan is empty' and showed nothing. Now: the files by name and
# kind in one sentence fit for speech, and a plain list on the glass through the display tool's own artifact (or document) call.
# Listing goes through local_docs._scan_root (hidden files, protected names, secret-like names and unsupported kinds are never
# listed) and, for a folder outside Projects, through the file skill's own reach (list_reach): no second rule.
NOTE_NAMES = ("readme.md", "plan.md")
SPOKEN_MAX = 5
SHOW_HOOK = None                 # a test's stand-in: (title, html, markdown) -> result line
OPENED: dict = {"name": ""}     # the project opened last: a spoken "fill the template" means its template
SHOWN: list = []                 # the titles put up, newest last (bounded)
_KIND = {".pdf": "PDF", ".xlsx": "Excel workbook", ".xls": "Excel workbook", ".docx": "Word document", ".csv": "CSV table",
         ".tsv": "table", ".txt": "text", ".md": "text", ".pptx": "slides", ".json": "data", ".yaml": "data", ".yml": "data"}
TEMPLATE_PEEK_BYTES = 2_000_000


def view_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(VIEW_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _is_template(p: Path) -> bool:
    """A template = its name says so, or the file holds {{fields}} (looked at only for the kinds fill_template fills)."""
    if "template" in p.name.lower():
        return True
    try:
        from . import template_fill
        if p.suffix.lower() not in template_fill.TEMPLATE_EXT or p.stat().st_size > TEMPLATE_PEEK_BYTES:
            return False
        fill = template_fill._fill_docx if p.suffix.lower() == ".docx" else (
            template_fill._fill_xlsx if p.suffix.lower() == ".xlsx" else template_fill._fill_text)
        found, _ = fill(p, None, {})
        return bool(found)
    except Exception:  # noqa: BLE001
        return False


def _size_or_pages(p: Path, size: int) -> str:
    from . import local_docs
    if p.suffix.lower() == ".pdf":
        try:
            n = local_docs._pdf_pages_pdfinfo(p)
        except Exception:  # noqa: BLE001
            n = None
        if n:
            return "%d page%s" % (n, "" if n == 1 else "s")
    return local_docs._fmt_size(size)


def _said(fname: str, project: str, template: bool) -> str:
    """A file's name the way it is said: no number in front, no extension, words for the separators; the project's own words and
    'template' are left out when something remains."""
    stem = re.sub(r"^\d+[\s_.-]+", "", Path(fname).stem)
    words = [w for w in re.split(r"[\s_.-]+", stem) if w]
    drop = {w.lower() for w in re.split(r"[\s_.-]+", project) if w} | ({"template"} if template else set())
    kept = [w for w in words if w.lower() not in drop]
    return " ".join(kept if len(kept) >= 1 else words) or Path(fname).stem


def _rows_from(found: list, project: str) -> list:
    rows = []
    for _m, rel, path, size in found:
        base = Path(rel)
        note = base.name.lower() in (NOTE_NAMES + ("agent.md",) if pages_on() else NOTE_NAMES)
        tpl = (not note) and _is_template(path)
        rows.append({"file": rel, "name": _said(base.name, project, tpl), "kind": "Plan" if note else _KIND.get(path.suffix.lower(), "file"),
                     "size": _size_or_pages(path, size), "template": tpl, "note": note})
    docs = [r for r in rows if not r["template"] and not r["note"]]
    if len(docs) >= 3:                       # a word every document's name carries says nothing of which one it is
        sets = [set(w.lower() for w in r["name"].split()) for r in docs]
        common = set.intersection(*sets)
        for r in docs:
            kept = [w for w in r["name"].split() if w.lower() not in common]
            if kept:
                r["name"] = " ".join(kept)
    rows.sort(key=lambda r: (r["note"], r["template"], r["file"].lower()))
    return rows


def folder_rows(d: Path) -> list:
    """The files of a project folder, fenced as list_documents fences them. [] on any trouble."""
    try:
        from . import local_docs
        return _rows_from(local_docs._scan_root(d), d.name)
    except Exception:  # noqa: BLE001
        return []


def rows_for_path(raw: str) -> tuple:
    """(rows, refusal) for ANY folder the file skill lets her list (Vault, Share, the rest): its own list_reach decides."""
    from . import file_skill_call as fs, local_docs
    p, why = fs.list_reach(raw) if fs.on() else (None, "the file skill is off here")
    if p is None:
        d = Path(str(raw)).expanduser()
        try:
            ok = d.is_dir() and any(d.resolve() == r or r in d.resolve().parents for r in local_docs._allowed_roots())
        except OSError:
            ok = False
        if not ok:
            return [], why or "Refused: that folder is outside what can be listed."
        p = d.resolve()
    return _rows_from(local_docs._scan_root(p), p.name), ""


def _names(rows: list) -> str:
    n = [r["name"] for r in rows]
    shown, more = n[:SPOKEN_MAX], len(n) - SPOKEN_MAX
    if more > 0:
        return ", ".join(shown) + " and %d more" % more
    return ", ".join(shown[:-1]) + " and " + shown[-1] if len(shown) > 1 else (shown[0] if shown else "")


def folder_sentence(name: str, rows: list, pieces: list | None = None) -> str:
    docs = [r for r in rows if not r["template"] and not r["note"]]
    tpls = [r for r in rows if r["template"]]
    plain = [r for r in rows if not r["note"]]
    if not plain:
        return "The %s folder holds no files yet." % name if not pieces else ""
    bits = []
    if docs:
        bits.append("%d document%s, %s" % (len(docs), "" if len(docs) == 1 else "s", _names(docs)))
    if tpls:
        bits.append("%d template%s, %s" % (len(tpls), "" if len(tpls) == 1 else "s", _names(tpls)))
    out = "The %s folder holds %d file%s: %s." % (name, len(plain), "" if len(plain) == 1 else "s", "; and ".join(bits))
    if pieces:
        out += " Its plan has %d piece%s, %d still open." % (len(pieces), "" if len(pieces) == 1 else "s",
                                                             sum(1 for p in pieces if p["status"] != "done"))
    return out


def folder_page(title: str, rows: list) -> tuple:
    """(html, markdown): a plain table, no script, no outside address."""
    import html as H
    shown = [r for r in rows if not r["note"]]
    nd, nt = sum(1 for r in shown if not r["template"]), sum(1 for r in shown if r["template"])
    tr = []
    for r in shown:
        mark = '<span class="badge">template</span>' if r["template"] else ""
        tr.append("<tr><td><strong>%s</strong><br><span style=\"color:var(--muted);font-size:.85em\">%s</span></td><td>%s</td><td>%s</td><td>%s</td></tr>"
                  % (H.escape(r["name"]), H.escape(r["file"]), H.escape(r["kind"]), H.escape(r["size"]), mark))
    page = ("<h1>%s</h1><p style=\"color:var(--muted)\">%d file%s: %d document%s, %d template%s</p>"
            "<table><thead><tr><th>Name</th><th>Kind</th><th>Size</th><th></th></tr></thead><tbody>%s</tbody></table>"
            % (H.escape(title), len(shown), "" if len(shown) == 1 else "s", nd, "" if nd == 1 else "s", nt, "" if nt == 1 else "s", "".join(tr)))
    md = "# %s\n\n%s" % (title, "\n".join("- **%s** (%s, %s)%s -- %s" % (r["name"], r["kind"], r["size"], ", template" if r["template"] else "", r["file"])
                                          for r in shown))
    return page, md


def show_view(title: str, rows: list) -> str:
    """Put the list on the glass (a local page; nothing leaves the machine). Never raises; '' when it is not the place to show."""
    try:
        html, md = folder_page(title, rows)
        if SHOW_HOOK is not None:
            res = SHOW_HOOK(title, html, md)
        else:
            import sys
            eb = sys.modules.get("crissa_bridge.ear_bridge")          # the live bridge only; a test or a tool alone shows nothing
            if eb is None:
                return ""
            from . import display_call
            res = display_call.show_folder(eb.DISPLAY_TOOL_URL, title, html, md)
        SHOWN.append(title)
        del SHOWN[:-20]
        return str(res or "")
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- plain asks (no brain ask)

_NEW = re.compile(r"\b(?:(?:start|make|create|set up|begin|open|add)\s+(?:up\s+)?(?:a\s+|the\s+)?new\s+project|new project)\b"
                  r"(?:\s+(?:called|named|for|on|about))?\s*[:,\-]?\s*(?P<n>[^.?!]*)", re.I)
_LISTQ = re.compile(r"\b(?:what|which|list|show(?:\s+me)?|any)\b[^.?!]*\bprojects\b|\bmy projects\b|\bour projects\b", re.I)
_PARK = re.compile(r"\bpark\s+(?:this|that|it|these|those|the above)\s+(?:in|into|under|with|on)\s+(?:the\s+)?(?P<n>[^:,.;—-]+?)"
                   r"(?:\s+project)?\s*(?:[:,.;—-]\s*(?P<note>.+))?$", re.I)
_FOLDERQ = re.compile(r"\b(?:what(?:'s|\s+is|\s+are)?\s+(?:in|inside)|show(?:\s+me)?|open|list)\s+(?:up\s+)?(?:the\s+|my\s+|our\s+)?(?P<n>[^.?!]+?)\s+folder\b", re.I)
_OPEN = re.compile(r"\b(?:open|pull up|bring up|show|go to|switch to|work on)\s+(?:up\s+)?(?:the\s+|my\s+|our\s+)?(?P<n>[^.?!]+?)\s+project\b", re.I)


# ---------------------------------------------------------------- 'fill the <template>' (b30 12-18, one road)
# His ruling: a spoken 'fill the <template>' for the open project is the BACKGROUND job (steady; she can be asked another question while
# it runs; every figure with a source). Said as a plain ask it is answered here with no brain ask, so the brain cannot start it wrongly
# or say it started when it did not. A change of a value ('...with a 6.5 percent rate') is not this ask: it goes to the brain.
_FILLQ = re.compile(r"\b(?:fill(?:\s+in|\s+out)?|complete|do)\s+(?:up\s+)?(?:the\s+|my\s+|our\s+)?(?P<n>[^.?!]*?)\s*\btemplate\b(?P<rest>[^.?!]*)", re.I)
_FILL_REST = re.compile(r"^[\s,]*(?:(?:for|from|on|of|using)\s+)?(?:(?:it|me|us|this|that|them|these|those|the\s+(?:deal|documents?|docs|project|folder|files?|job))\s*)?"
                        r"(?:and\s+(?:check|review)\s+it\s*)?[\s,]*(?:please|now|thanks?|for\s+me)?[\s,]*"
                        r"(?:(?:and\s+)?(?:then\s+)?(?:tell|let)\s+me\s+when\s+(?:it(?:'s|\s+is)?\s+)?(?:done|ready|finished|checked)[\s,.!]*)?$", re.I)


def fill_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(FILL_ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _find_template(words: str) -> tuple:
    """(project folder, template row, source path) of the ONE template the words name, in the project opened last (else in any project);
    (None, None, None) when none or several."""
    try:
        from . import local_docs
    except Exception:  # noqa: BLE001
        return None, None, None
    want = [w for w in re.split(r"[^a-z0-9]+", words.lower()) if w and w not in ("the", "my", "our", "a", "an", "template", "up")]
    last = OPENED.get("name") or ""
    if not last:
        pc = _current()                      # b31 12-24: after a restart nothing was opened yet; the current project is kept
        last = pc.name() if pc else ""
    folders = [root() / last] if last and (root() / last).is_dir() else [root() / n for n in names()]
    hits = []
    for d in folders:
        for r in folder_rows(d):
            if not r["template"]:
                continue
            toks = set(re.split(r"[^a-z0-9]+", Path(r["file"]).stem.lower()))
            if set(want) <= toks:
                hits.append((d, r))
    if len(hits) != 1:
        return None, None, None
    d, r = hits[0]
    return d, r, d / r["file"]


def fill_turn(ask: dict) -> str | None:
    if not fill_on():
        return None
    d, row, src = _find_template(ask.get("name") or "")
    if d is None:
        return None
    from . import job_chain
    res = job_chain.start_fill_job(src)
    if res is None:
        return None
    n = len(job_chain.folder_docs(src))
    return ("On it. The %s is being filled from the %d document%s in the %s folder, as a background job: every figure comes with its source, "
            "and the file stays a draft until the checker clears it. Ask me anything meanwhile; I will say when it is done."
            % (row["name"], n, "" if n == 1 else "s", d.name))


_TRIVIAL_SENT = re.compile(
    r"^(?:hey|hi|hello|ok(?:ay)?|alright|all\s+right|got\s+it|sure|yes|yeah|right|please|thanks?|thank\s+you|"
    r"crissa|chrissa|krista|crissa|zoe)(?:[\s,!.]*(?:hey|hi|hello|ok(?:ay)?|alright|got\s+it|sure|yes|yeah|right|"
    r"please|thanks?|thank\s+you|crissa|chrissa|krista|crissa|zoe))*[\s,.!]*$",
    re.I,
)


def _has_extra_sentence(t: str, m: re.Match) -> bool:
    """True when another substantive sentence lies before or after the sentence containing `m` (e.g.
    'Fill the underwriting summary template for it. So why aren't you using your tools?'). Multi-sentence turns with
    an extra question or request go to the brain so nothing is silently dropped."""
    before = t[:m.start()]
    after = t[m.end():]
    mb = re.search(r"[.?!…]+(.*)$", after)
    if mb:
        tail = mb.group(1).strip()
        if tail and not _TRIVIAL_SENT.match(tail):
            return True
    elif "?" in after:
        tail = after.lstrip(" .?!…,;:-").strip()
        if tail and not _TRIVIAL_SENT.match(tail):
            return True
    mp = re.search(r"^(.*[.?!…]+)", before)
    if mp:
        head = mp.group(1).strip()
        if head and not _TRIVIAL_SENT.match(head):
            return True
    return False


def parse(text: str) -> dict | None:
    """{'op': new|list|open|park, 'name', 'note'}; None = not a projects ask."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 300:
        return None
    m = _NEW.search(t)
    if m:
        if _has_extra_sentence(t, m):
            return None
        return {"op": "new", "name": _clean(m.group("n"), 80).strip(" ,.;:!?\"'")}
    m = _PARK.search(t)
    if m:
        if _has_extra_sentence(t, m):
            return None
        return {"op": "park", "name": _clean(m.group("n"), 80), "note": _clean(m.group("note") or "", 3000)}
    m = _OPEN.search(t)
    if m:
        if _has_extra_sentence(t, m):
            return None
        n = _clean(m.group("n"), 80)
        if n and not re.fullmatch(r"(?:a|new|this|that|every|each|any|my|our)", n, re.I):
            return {"op": "open", "name": n}
    m = _FILLQ.search(t)
    if m and fill_on() and _FILL_REST.match(m.group("rest") or "") and not re.search(r"\d|\bwith\b", t):
        if _has_extra_sentence(t, m):
            return None
        return {"op": "fill", "name": _clean(m.group("n"), 80)}
    m = _FOLDERQ.search(t)
    if m:
        if _has_extra_sentence(t, m):
            return None
        n = _clean(m.group("n"), 80)
        if n and not re.fullmatch(r"(?:a|new|this|that|every|each|any|my|our|documents?|project|projects)", n, re.I):
            return {"op": "open", "name": n}
    m = _LISTQ.search(t)
    if m:
        if _has_extra_sentence(t, m):
            return None
        return {"op": "list"}
    return None


def turn(ask: dict, last_said: str = "") -> str | None:
    """The plain ask answered with one line; None = not ours (an unknown project name falls to the brain's road)."""
    if not on() or not _is_user():
        return None
    op = ask.get("op")
    if op == "list":
        return v_list({})
    if op == "new":
        if not ask.get("name"):
            return "What shall I call the project?"
        out = v_new({"name": ask["name"]})
        return out
    if op == "fill":
        return fill_turn(ask)
    if find(ask.get("name") or "") is None:
        return None
    if op == "open":
        return v_open({"name": ask["name"]})
    if op == "park":
        return park(ask["name"], ask.get("note") or last_said)
    return None
