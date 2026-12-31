"""(b31 12-28, CRISSA_WORKSPACE_PAGES, ships 0 = nothing here is used: the skill list, the `project` tool's description and the folder a new
project gets are as they were.) The workspace layer of the `project` tool:
  new   also writes AGENT.md (the folder's memory: eight fixed sections, the first three filled from the call) from the template
        modules/ear/skills/AGENT-TEMPLATE.md (an office's own copy in <state home>/skills/ wins; a missing or broken template = the
        built-in eight headings, never a failed project), and takes `under` = a relative folder path below Projects (a fund and
        stage, a client), made if missing, fenced like every other path of the tool;
  note  replaces ONE named section of AGENT.md, or appends a dated line to it: the brain keeps the memory through the tool;
        it never touches PLAN.md, sources or any other file;
  open / switch  hand AGENT.md back to the brain with the plan (capped);
  example  copies the example office (examples/example-office) into Projects/Example-Office, never overwriting a file.
Every verb runs through projects.run, so the identified-User gate applies to all of them. Nothing here writes into a sources folder: a path
with a folder named sources, drafts or notes, or inside an existing project, is refused for a new project, and `note` writes only the AGENT.md
at the top of a project folder the tool made (a folder holding both PLAN.md and README.md, never one below another project). The verb
`example` is the one road that adds demo papers, and only into the example office's own folders."""
from __future__ import annotations

import copy
import os
import re
import time
from pathlib import Path

from . import library, skills
from .home import PACK_ROOT

try:
    from . import crissa_example_office as E     # the pack's vendored copy (the manifest's `vendor`)
except ImportError:                              # the source tree keeps it in lib/
    import sys as _sys0
    _sys0.path.append(str(Path(__file__).resolve().parents[3] / "lib"))
    import crissa_example_office as E

ENV = "CRISSA_WORKSPACE_PAGES"
HEADINGS = ("What this is", "Who it is for", "Where things are", "Done", "Open gaps", "Next step", "Dates that matter", "Decisions")
DATED = HEADINGS[3:]                       # the first three sections hold no dated lines
TEMPLATE_NAME = "AGENT-TEMPLATE.md"
AGENT = "AGENT.md"
TAIL_MAX = 2400
NOTE_MAX = 1500
MAX_DEPTH = 6
BARRED = ("sources", "drafts", "notes")       # folders of a project: a new project is never made in or under one, and none is found in one
BUILTIN = ("# AGENT.md: {name}\n\n## What this is\n{goal}\n\n## Who it is for\n{for_whom}\n\n## Where things are\n{where}\n\n"
           "## Done\n*One dated line per finished piece: its PLAN.md number, its file name, DRAFT or CHECKED.*\n\n"
           "## Open gaps\n*One dated line each: what is missing, what it is waiting on (a paper, a person, a date), and what would close it.*\n\n"
           "## Next step\n*One line, with its PLAN.md number if it has one, and who takes it.*\n\n"
           "## Dates that matter\n*Each date with its source. A reminder, not the calendar: a person enters the date there, and a second person checks it.*\n\n"
           "## Decisions\n*The date, who decided, what, and why in a few words.*\n")
TOOL_MORE = (" With the workspace pages on: new also takes under (a relative folder path below Projects, such as a fund and stage or a client; "
             "made if missing) and writes AGENT.md, the folder's memory; note (name, section: one of the eight headings of AGENT.md, text, "
             "how: append a dated line or replace the section) keeps what was learned or decided in AGENT.md and touches nothing else; "
             "open also gives you AGENT.md; example (office: finance, legal, medical, both or all) copies the example office into Projects.")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def tool(base: dict) -> dict:
    t = copy.deepcopy(base)
    f = t["function"]
    f["description"] = f["description"] + TOOL_MORE
    p = f["parameters"]["properties"]
    p["verb"]["enum"] = list(p["verb"]["enum"]) + ["note", "example"]
    p["under"] = {"type": "string", "description": "new: a relative folder path below Projects to make it in, e.g. a fund and stage or a client"}
    p["section"] = {"type": "string", "description": "note: the AGENT.md section: " + ", ".join(HEADINGS)}
    p["text"] = {"type": "string", "description": "note: the text to keep"}
    p["how"] = {"type": "string", "enum": ["append", "replace"], "description": "note: append a dated line (the default) or replace the section"}
    p["office"] = {"type": "string", "enum": ["finance", "legal", "medical", "both", "all"], "description": "example: which example office to copy"}
    return t


# ---------------------------------------------------------------- the paths
def is_project_dir(d: Path) -> bool:
    """A folder the project tool made: a real folder holding both PLAN.md and README.md as real files."""
    try:
        return (d.is_dir() and not d.is_symlink() and (d / "PLAN.md").is_file() and not (d / "PLAN.md").is_symlink()
                and (d / "README.md").is_file() and not (d / "README.md").is_symlink())
    except OSError:
        return False


def inside_project(P, d: Path) -> bool:
    """Does any folder above d (below Projects), by its real path, hold a project? (d itself is not asked.)"""
    rr = P.root().resolve()
    for q in d.resolve().parents:
        if q == rr or rr not in q.parents:
            break
        if is_project_dir(q):
            return True
    return False


def under_dir(P, raw) -> Path:
    """The folder a new project goes in: Projects itself, or a relative path below it, fenced like every other path of the tool.
    A refusal is the tool's own (ValueError, 'project stopped: ValueError')."""
    s = str(raw or "").strip()
    r = P.root()
    if not s:
        return r
    if s[0] in "/\\~" or re.match(r"^[A-Za-z]:", s) or "\x00" in s:
        raise ValueError("outside Projects")
    segs = [x.strip() for x in re.split(r"[\\/]+", s) if x.strip() not in ("", ".")]
    if not segs or len(segs) > MAX_DEPTH or any(x == ".." for x in segs):
        raise ValueError("outside Projects")
    out = r
    for x in segs:
        c = library.safe_name(x)[:60]
        if x.lower() in BARRED or c.lower() in BARRED:
            raise ValueError("outside Projects")
        if c == "Untitled" and x.lower() != "untitled":
            raise ValueError("outside Projects")
        out = out / c
        if out.is_symlink():
            raise ValueError("outside Projects")
    rr = r.resolve()
    if rr not in out.resolve().parents:
        raise ValueError("outside Projects")
    if is_project_dir(out) or inside_project(P, out):               # a project is never made inside another project
        raise ValueError("outside Projects")
    return out


def rel_of(P, d: Path) -> str:
    return d.resolve().relative_to(P.root().resolve()).as_posix()


def nested_projects(P) -> list:
    """[Path] of the projects below a fund / client folder (not the top-level ones), in sorted order."""
    return [d for d in _walk_projects(P) if d.parent != P.root()]


def _walk_projects(P) -> list:
    """Every project folder below Projects: made by the tool (PLAN.md and README.md), never inside a sources / drafts / notes folder, and the
    walk does not go down into a project."""
    found = []
    base = P.root()
    for dirpath, dirnames, files in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d.lower() not in BARRED and not (Path(dirpath) / d).is_symlink())
        depth = len(Path(dirpath).relative_to(base).parts)
        if depth > MAX_DEPTH:
            dirnames[:] = []
        if depth >= 1 and is_project_dir(Path(dirpath)):
            found.append(Path(dirpath))
            dirnames[:] = []
    return found


def find_nested(P, query: str):
    """A project folder below a fund / client folder (a folder holding PLAN.md), by its exact name or by every word of the query."""
    q = P._clean(query, 120)
    if not q:
        return None
    found = _walk_projects(P)
    for d in found:
        if d.name.lower() in (q.lower(), P.folder_name(q).lower()):
            return d
    want = [w for w in library._words(q) if w not in library._SKIP | {"project", "projects"}]
    if not want:
        return None
    for d in found:
        if set(want) <= set(library._words(d.name)):
            return d
    return None


# ---------------------------------------------------------------- AGENT.md
def _template() -> str:
    for p in (skills.HOME / "skills" / TEMPLATE_NAME, skills.SHIPPED / TEMPLATE_NAME):
        try:
            if p.is_file() and not p.is_symlink() and p.stat().st_size <= 8192:
                return p.read_text(encoding="utf-8")
        except OSError:
            continue
    return BUILTIN


def _headings(text: str) -> list:
    return [ln[3:].strip() for ln in text.splitlines() if ln.startswith("## ")]


def agent_text(name: str, goal: str, whom: str, where: str) -> str:
    """AGENT.md for a new folder; the built-in headings when the template is missing or does not carry the eight in order."""
    fill = {"{name}": name, "{goal}": goal or "(not said yet)", "{for_whom}": whom or "(not said yet)", "{where}": where}
    for tpl in (_template(), BUILTIN):
        out = tpl
        for k, v in fill.items():
            out = out.replace(k, v)
        if _headings(out) == list(HEADINGS):
            return out if out.endswith("\n") else out + "\n"
    return BUILTIN


def where_line(P, d: Path) -> str:
    rel = d.relative_to(P.root()).as_posix()
    return ("The folder is Projects/%s. sources holds the papers as received, never edited; drafts holds the deliverables; notes holds the "
            "papers list and workings. PLAN.md lists the pieces of work." % rel)


def _split(text: str):
    """(lines, {heading: (start of the section's body, end)}) of an AGENT.md."""
    lines = text.splitlines()
    marks = [(i, ln[3:].strip()) for i, ln in enumerate(lines) if ln.startswith("## ")]
    spans = {}
    for n, (i, h) in enumerate(marks):
        spans[h] = (i + 1, marks[n + 1][0] if n + 1 < len(marks) else len(lines))
    return lines, spans


def _section(arg: str):
    s = " ".join(str(arg or "").lower().split())
    if not s:
        return None
    for h in HEADINGS:
        if h.lower() == s:
            return h
    hits = [h for h in HEADINGS if h.lower().startswith(s) or s in h.lower()]
    return hits[0] if len(hits) == 1 else None


def _hint_only(body: list) -> bool:
    ls = [x for x in body if x.strip()]
    return all(x.strip().startswith("*") and x.strip().endswith("*") for x in ls)


def _own_agent_md(P, d: Path) -> bool:
    """Is d a project folder the tool made, not below another project, in no sources / drafts / notes folder, and its AGENT.md (if there) the
    file itself and not a link? Every check on the real path."""
    try:
        rr = P.root().resolve()
        rd = d.resolve()
        if d.is_symlink() or rr not in rd.parents or not is_project_dir(d) or inside_project(P, d):
            return False
        if any(x.lower() in BARRED for x in rd.relative_to(rr).parts):
            return False
        f = d / AGENT
        return not f.is_symlink() and (not f.exists() or (f.is_file() and f.resolve().parent == rd))
    except OSError:
        return False


def v_note(P, a: dict) -> str:
    d, bad = P._need(a.get("name"))
    if bad:
        return bad
    sec = _section(a.get("section"))
    if sec is None:
        return "project note: section must be one of: %s. Nothing was changed." % "; ".join(HEADINGS)
    if not _own_agent_md(P, d):
        return "project note: AGENT.md is kept only at the top of a project folder this tool made; nothing was changed."
    raw = str(a.get("text") or "")
    lines_in = [" ".join(x.split()) for x in raw.splitlines() if x.strip()]
    text = "\n".join(("\\" + x) if x.startswith("#") else x for x in lines_in)[:NOTE_MAX]      # a line that would start a heading is plain text
    if not text:
        return "project note needs the text to keep."
    how = str(a.get("how") or "append").strip().lower()
    if how not in ("append", "replace"):
        return "project note: how must be append or replace."
    with P._LOCK:
        f = d / AGENT
        if f.is_symlink():
            return "AGENT.md is a link; nothing was changed."
        if not f.is_file():
            goal, _ = P.read_plan(d)
            fl = P._readme_fields(d)
            P._write(f, agent_text(d.name, goal or fl.get("What it is", ""), fl.get("For whom", ""), where_line(P, d)))
        try:
            old = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return "AGENT.md could not be read; nothing was changed."
        lines, spans = _split(old)
        if sec not in spans:
            return "AGENT.md has no section \"%s\"; nothing was changed." % sec
        i, j = spans[sec]
        if how == "replace":
            body = text.split("\n")
        else:
            add = text.replace("\n", " ")
            if sec in DATED:
                add = "%s %s" % (time.strftime("%Y-%m-%d"), add)
            kept = [] if _hint_only(lines[i:j]) else [x for x in lines[i:j] if x.strip()]
            body = kept + [add]
        new = lines[:i] + body + [""] + lines[j:] if j < len(lines) else lines[:i] + body
        P._write(f, "\n".join(new).rstrip("\n") + "\n")
    return "Kept in AGENT.md of \"%s\", under \"%s\" (%s)." % (d.name, sec, "replaced" if how == "replace" else "added")


def _cut_by_section(t: str) -> str:
    """Over the cap: every heading stays, each section is cut on its own and marked (cut); a dated section keeps its newest lines (the end),
    the first three keep their start."""
    lines = t.splitlines()
    marks = [(i, ln[3:].strip()) for i, ln in enumerate(lines) if ln.startswith("## ")]
    if not marks:
        return t[:TAIL_MAX].rsplit("\n", 1)[0] + "\n(the rest of AGENT.md is cut)"
    head, used_h = [], 0                                       # the opening before the first heading: at most 400 characters in all
    for x in lines[:marks[0][0]]:
        if x.strip() and used_h + min(len(x), 200) + 1 <= 400:
            head.append(x[:200])
            used_h += min(len(x), 200) + 1
    allm, marks = marks, marks[:12]                                          # extra headings past twelve are cut too
    per = max(80, (TAIL_MAX - sum(len(x) + 1 for x in head) - sum(len(h) + 12 for _i, h in marks)) // len(marks))
    out = list(head)
    for n, (i, h) in enumerate(marks):
        end = allm[n + 1][0] if n + 1 < len(allm) else len(lines)
        body = [x for x in lines[i + 1:end] if x.strip()]
        order = list(reversed(body)) if h in DATED else list(body)
        kept, used = [], 0
        for x in order:
            if used + len(x) + 1 > per:
                break
            kept.append(x)
            used += len(x) + 1
        cut = len(kept) < len(body)
        if not kept and body:
            kept, cut = [order[0][:per]], True
        out.append("## " + h)
        out += list(reversed(kept)) if h in DATED else kept
        if cut:
            out.append("(cut)")
    r = "\n".join(out)
    if len(r) > TAIL_MAX:                                       # the cap holds in every case
        r = r[:TAIL_MAX - 8].rsplit("\n", 1)[0] + "\n(cut)"
    return r


def agent_tail(P, a: dict) -> str:
    """AGENT.md for the brain, after an open / switch answer: capped like the plan is."""
    try:
        d, bad = P._need(a.get("name"))
        f = None if (bad or d is None) else d / AGENT
        if f is None or f.is_symlink() or not f.is_file():
            return ""
        t = f.read_text(encoding="utf-8", errors="replace").strip()
    except Exception:  # noqa: BLE001
        return ""
    if len(t) > TAIL_MAX:
        t = _cut_by_section(t)
    return "\n\nAGENT.md, the folder's memory (read it first, then check it against the plan):\n" + t


def v_example(P, a: dict) -> str:
    P.ensure()
    res = E.install(E.source_root(PACK_ROOT), P.root(), str(a.get("office") or "both"))
    if res["error"]:
        return "The example office was not copied: %s." % res["error"]
    return ("Copied the example office into Projects/%s: %d files made, %d already there and left alone. Nothing was overwritten. It holds "
            "invented demo folders and papers to try the work on, or to copy as a pattern."
            % (E.TOP, len(res["made"]), len(res["skipped"])))

