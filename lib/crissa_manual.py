"""HER MANUAL: what she can do, kept current as pages she can look up (build 30, the User 12-17: "organized workspace,
context/memory, skills inventory and tools loading scheme ... all our tools and software README.md files for quick
retrieval ... how will that tie into her managing of its contents").

Three pages are written under <home>/memory/manual/ and read by BOTH of her lookups (the knowledge lane's `manual`
source, and the bridge's own keyword index when the lane is down):

    tools.md      every tool manifest (modules/tools/*/tool.json) by area: name, what it is for, its switch, what it touches
    skills.md     every skill: the kit's (modules/ear/skills/*) and her own (<home>/skills/*), name and when to use it
    workspace.md  the Library (folders and counts), Projects (each one's goal and plan state), the Intake lists

and the tools list of memory/docs/tools-catalog.md is made from the same manifests. A page is rewritten only when its words
change, so a source newer than the index is the only reason an index re-reads one.

THE ANSWER to "what can you do" / "what is in your workspace" is `inventory_text()`: tools by area, the skills, the
Library / Projects / Intake counts; short, one sheet when long. It reads files only, calls nothing, starts nothing.

Pure stdlib. Kill: CRISSA_MANUAL=0 (no pages are written, no inventory is answered by this module).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ON_ENV = "CRISSA_MANUAL"
DIR = "manual"
PAGES = ("tools.md", "skills.md", "workspace.md")
CATALOG = "tools-catalog.md"
SHEET_CHARS = 1500

# which area a tool belongs to (a manifest may name its own: "area"); anything else is listed under Other
AREAS = (
    ("Documents", ("read_document", "add_document", "list_documents", "fill_template", "read_source", "make_folder",
                   "append_to_file", "review_deliverable", "approve_deliverable", "make_practice_deal", "calculate",
                   "file-brief", "doc-to-deliverable", "write_file")),
    ("Projects and jobs", ("project", "start_background_job", "job_status", "cancel_job", "ask_helpers", "board",
                           "light-board", "blackboard", "team")),
    ("Memory and lookup", ("recall", "remember", "todo")),
    ("Showing things", ("display", "impress_drive", "render")),
    ("The web", ("web_read", "web_read_deep", "web_search")),
    ("Own skills", ("skill", "self_tools", "update-item", "update_item")),
)
_SKILL_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def _pack(pack=None) -> Path:
    return Path(pack) if pack else Path(__file__).resolve().parent.parent


def _home(home=None) -> Path:
    if home:
        return Path(home)
    try:
        import crissa_home  # noqa: PLC0415
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def _text(p: Path, n: int = 400_000) -> str:
    try:
        if p.is_symlink() or not p.is_file() or p.stat().st_size > n:
            return ""
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _one(s, n: int = 220) -> str:
    return " ".join(str(s or "").split())[:n]


# ---- tools -------------------------------------------------------------------------------------------------------------
def area_of(tool_id: str, manifest: dict | None = None) -> str:
    named = _one((manifest or {}).get("area"), 40)
    if named:
        return named
    for area, ids in AREAS:
        if tool_id in ids:
            return area
    if tool_id.startswith("wall_"):
        return "The Wall's verbs"
    return "Other"


def _touches(perm: dict) -> str:
    bits = []
    if perm.get("calls_out"):
        bits.append("goes outside only when permitted")
    if perm.get("writes_local"):
        bits.append("writes files" + (" (confined)" if perm.get("writes_confined") else ""))
    if perm.get("spends"):
        bits.append("spends")
    if perm.get("shows"):
        bits.append("shows on the Wall")
    if not bits:
        bits.append("reads only")
    return ", ".join(bits)


def tool_rows(pack=None, env=None) -> list:
    """One row per manifest: id, title, area, provides, switch (env, default, and whether it is on now), touches,
    plus the manifest's own `verbs` and `when` when it carries them."""
    e = os.environ if env is None else env
    out = []
    root = _pack(pack) / "modules" / "tools"
    try:
        dirs = sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return out
    for d in dirs:
        try:
            m = json.loads(_text(d / "tool.json") or "{}")
        except ValueError:
            continue
        if not isinstance(m, dict) or not m.get("id"):
            continue
        sw = m.get("switch") if isinstance(m.get("switch"), dict) else {}
        envname = str(sw.get("env") or "")
        default = str(sw.get("default") or "on").lower()
        have = str(e.get(envname, "")).strip().lower() if envname else ""
        if have:
            state = "off" if have in ("0", "false", "no", "off") else "on"
        else:
            state = "off" if default in ("off", "0", "false", "no") else "on"
        tid = str(m["id"])
        out.append({"id": tid, "title": _one(m.get("title")), "area": area_of(tid, m),
                    "provides": [str(x) for x in (m.get("provides") or [])][:8], "kind": str(m.get("kind") or "tool"),
                    "switch": envname, "default": default, "state": state,
                    "touches": _touches(m.get("permissions") if isinstance(m.get("permissions"), dict) else {}),
                    "verbs": _one(m.get("verbs"), 120) if not isinstance(m.get("verbs"), list)
                    else ", ".join(str(x) for x in m["verbs"])[:120],
                    "when": _one(m.get("when"), 200),
                    # a fact a person may need told (12-23, the work sheet's Pace dial): printed as "Good to know"
                    "tell": _one(m.get("tell"), 400)})
    return out


def tools_page(rows: list) -> str:
    lines = ["# Tools, by area", "",
             "Every tool this install ships, from its manifest. A tool that is off here is named as off: say so rather "
             "than promise it.", ""]
    by = {}
    for r in rows:
        by.setdefault(r["area"], []).append(r)
    order = [a for a, _ in AREAS] + sorted(a for a in by if a not in {x for x, _ in AREAS})
    for area in order:
        if area not in by:
            continue
        lines += ["## " + area, ""]
        for r in by[area]:
            # one heading per tool: an index keeps each tool as a passage of its own
            lines += ["### " + r["id"], ""]
            bit = "%s: %s." % (r["id"], r["title"].rstrip("."))
            if r["verbs"]:
                bit += " Verbs: %s." % r["verbs"]
            if r["when"]:
                bit += " Use when: %s." % r["when"].rstrip(".")
            if r.get("tell"):
                bit += " Good to know: %s." % r["tell"].rstrip(".")
            # the page says what the manifest says (the default); whether a switch is set on this install is the bridge's live read
            bit += " %s; %s." % (r["touches"].capitalize(), "on by default" if r["default"] not in ("off", "0", "false", "no")
                                 else "off until %s is set" % (r["switch"] or "its switch"))
            lines += [bit, ""]
    return "\n".join(lines).rstrip() + "\n"


# ---- skills ------------------------------------------------------------------------------------------------------------
def skill_rows(pack=None, home=None) -> list:
    """{name, description, where} for each real SKILL.md: her own (<home>/skills) first, then the kit's. A symlink is skipped."""
    out, seen = [], set()
    for where, root in (("hers", _home(home) / "skills"), ("kit", _pack(pack) / "modules" / "ear" / "skills")):
        try:
            if root.is_symlink() or not root.is_dir():
                continue
            dirs = sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink())
        except OSError:
            continue
        for d in dirs:
            lines = _text(d / "SKILL.md", 64 * 1024).splitlines()
            if not lines or lines[0].strip() != "---":
                continue
            name = desc = ""
            for ln in lines[1:60]:
                if ln.strip() == "---":
                    break
                if ln.startswith("name:"):
                    name = _one(ln.split(":", 1)[1].strip().strip("\"'"), 64)
                elif ln.startswith("description:"):
                    desc = _one(ln.split(":", 1)[1].strip().strip("\"'"), 400)
            if name == d.name and _SKILL_NAME.match(name) and desc and name not in seen:
                seen.add(name)
                out.append({"name": name, "description": desc, "where": where})
    return out


def skills_page(rows: list) -> str:
    lines = ["# Skills", "", "A skill is a written procedure followed with the tools. Own skills are the ones made here "
             "or given; the kit's come with it.", ""]
    for r in rows:
        lines.append("- %s (%s): %s" % (r["name"], "made here" if r["where"] == "hers" else "the kit's", r["description"]))
    if not rows:
        lines.append("- none found")
    return "\n".join(lines) + "\n"


# ---- workspace ---------------------------------------------------------------------------------------------------------
def _count_files(d: Path, cap: int = 5000) -> int:
    n = 0
    try:
        for _dp, _dn, fn in os.walk(d):
            n += sum(1 for f in fn if not f.startswith("."))
            if n >= cap:
                break
    except OSError:
        pass
    return n


def _names(d: Path, k: int = 10) -> list:
    try:
        return sorted(p.name for p in d.iterdir() if not p.name.startswith("."))[:k]
    except OSError:
        return []


def _meta(readme: str, key: str) -> str:
    m = re.search(r"^%s:\s*(.+)$" % re.escape(key), readme, re.M)
    return _one(m.group(1), 160) if m else ""


def workspace(home=None) -> dict:
    """Counts and names, read from the folders and the Projects' README and PLAN files. Names and headline lines only:
    no document's text is copied."""
    docs = _home(home) / "documents"
    lib, pro, inn = docs / "Library", docs / "Projects", docs / "Intake"
    out = {"library": [], "projects": [], "intake": {}}
    try:
        subs = sorted(p for p in lib.iterdir() if p.is_dir() and not p.name.startswith(".")) if lib.is_dir() else []
    except OSError:
        subs = []
    for s in subs:
        out["library"].append({"name": s.name, "files": _count_files(s), "names": _names(s)})
    loose = [p for p in lib.iterdir() if p.is_file() and not p.name.startswith(".")] if lib.is_dir() else []
    if loose:
        out["library"].append({"name": "(loose)", "files": len(loose), "names": sorted(p.name for p in loose)[:10]})
    try:
        projs = sorted(p for p in pro.iterdir() if p.is_dir() and not p.name.startswith(".")) if pro.is_dir() else []
    except OSError:
        projs = []
    for p in projs:
        rd = _text(p / "README.md", 64 * 1024)
        pl = _text(p / "PLAN.md", 64 * 1024)
        out["projects"].append({"name": p.name, "what": _meta(rd, "What it is"), "for": _meta(rd, "For whom"),
                                "status": _meta(rd, "Status"), "pieces": _meta(rd, "Pieces"),
                                "goal": _meta(pl, "Goal"), "drafts": _count_files(p / "drafts")})
    if inn.is_dir():
        waiting = [p for p in inn.iterdir() if not p.name.startswith(".") and p.name not in ("Done", "Refused")]
        out["intake"] = {"waiting": len(waiting), "done": _count_files(inn / "Done"), "refused": _count_files(inn / "Refused"),
                         "names": sorted(p.name for p in waiting)[:10]}
    return out


def workspace_page(w: dict) -> str:
    lines = ["# Workspace", "", "Where things are kept: the Library (what the User gave to keep), Projects (a folder "
             "per piece of work), the Intake (files waiting to be taken in).", "", "## Library", ""]
    if w["library"]:
        for r in w["library"]:
            lines.append("- %s: %d file(s)%s" % (r["name"], r["files"], (": " + ", ".join(r["names"])) if r["names"] else ""))
    else:
        lines.append("- empty")
    lines += ["", "## Projects", ""]
    if w["projects"]:
        for r in w["projects"]:
            bits = [x for x in (r["what"], ("for " + r["for"]) if r["for"] else "", r["status"], r["pieces"],
                                ("goal: " + r["goal"]) if r["goal"] else "") if x]
            lines.append("- %s%s" % (r["name"], (": " + "; ".join(bits)) if bits else ""))
    else:
        lines.append("- none yet")
    i = w["intake"]
    lines += ["", "## Intake", "",
              ("- %d waiting, %d taken in, %d refused%s" % (i["waiting"], i["done"], i["refused"],
                                                           (": " + ", ".join(i["names"])) if i["names"] else ""))
              if i else "- no Intake folder"]
    return "\n".join(lines) + "\n"


# ---- the pages and the catalog -----------------------------------------------------------------------------------------
def catalog_text(pack=None, home=None, env=None) -> str:
    """memory/docs/tools-catalog.md: the live tool list (names by area, a skill list). Replaces the old five-tool line."""
    rows = tool_rows(pack, {})
    sk = skill_rows(pack, home)
    by = {}
    for r in rows:
        by.setdefault(r["area"], []).append(r["id"] + ("" if r["default"] not in ("off", "0", "false", "no") else " (off by default)"))
    lines = ["Tools (%d): %s." % (len(rows), " | ".join("%s: %s" % (a, ", ".join(v)) for a, v in sorted(by.items())))
             if rows else "Tools: recall, read_source, remember, add_document, web_read.",
             "Crissa Tools uses Crissa's connection.",
             "Krew's skills stack on Crissa. Krew uses the Crew model from the Core tab when one is assigned, "
             "and Crissa's connection when it is not."]
    if sk:
        lines.append("Skills (%d): " % len(sk) + " | ".join("%s: %s" % (s["name"], s["description"][:300]) for s in sk) + ".")
    return "\n".join(lines) + "\n"


def _put(p: Path, text: str) -> bool:
    """Write only when the words changed (a symlink or an unreadable folder is left alone). True = written."""
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.is_symlink() or p.parent.is_symlink():
            return False
        if p.is_file() and p.read_text(encoding="utf-8") == text:
            return False
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)
        return True
    except OSError:
        return False


def pages(pack=None, home=None, env=None) -> dict:
    """The three pages. A page states the manifests' DEFAULTS, never this process's environment: the bridge, the dream
    timer and the knowledge lane each run with their own, so a page that said 'on' or 'off' would flip with who wrote it.
    The live answer (inventory_text) reads the asking process's own switches."""
    return {"tools.md": tools_page(tool_rows(pack, {})), "skills.md": skills_page(skill_rows(pack, home)),
            "workspace.md": workspace_page(workspace(home))}


def write_pages(home=None, pack=None, env=None) -> dict:
    """Write the three pages and the catalog. -> {"written": [names], "tools": n, "skills": n, "projects": n}."""
    if not on(env):
        return {"written": [], "off": True}
    h = _home(home)
    got = pages(pack, h, env)
    written = [n for n, t in got.items() if _put(h / "memory" / DIR / n, t)]
    if _put(h / "memory" / "docs" / CATALOG, catalog_text(pack, h, env)):
        written.append(CATALOG)
    return {"written": written, "tools": len(tool_rows(pack, {})), "skills": len(skill_rows(pack, h)),
            "projects": len(workspace(h)["projects"])}


def sources(home=None) -> list:
    """The pages' files, for an index to read."""
    d = _home(home) / "memory" / DIR
    return [d / n for n in PAGES if (d / n).is_file()]


# ---- the answer --------------------------------------------------------------------------------------------------------
_ASK = re.compile(r"\b(what (can|do) you do|what (are )?(your|you have) (tools|skills|abilities|powers)|what tools|"
                  r"what skills|your (tools|skills|workspace)|in your workspace|what('| i)?s in your (library|projects|intake)|"
                  r"what do you have|how can you help)\b", re.I)


def is_inventory_ask(text: str) -> bool:
    return bool(_ASK.search(str(text or "")))


def inventory_text(home=None, pack=None, env=None, limit: int = SHEET_CHARS) -> str:
    """The short sheet: tools by area (names), the skills, then the Library / Projects / Intake. The workspace part is kept
    whole and the tools part is cut first when the sheet runs long (the full lists are in the manual's pages)."""
    allrows = tool_rows(pack, env)
    by = {}
    for r in allrows:
        if r["state"] == "on":
            by.setdefault(r["area"], []).append(r["id"])
    w = workspace(home)
    sk = skill_rows(pack, home)
    head = ["Tools by area:"]
    for a in [x for x, _ in AREAS] + ["The Wall's verbs", "Other"]:
        if a in by:
            head.append("- %s: %s" % (a, ", ".join(by[a])))
    idle = [r["id"] for r in allrows if r["state"] != "on"]
    if idle:
        head.append("Present but switched off on this install (%d): %s%s" % (len(idle), ", ".join(idle[:8]),
                                                                          " and more" if len(idle) > 8 else ""))
    head.append("Skills (%d): %s" % (len(sk), ", ".join(s["name"] for s in sk) or "none"))
    i = w["intake"]
    tail = ["Library: %s" % ("; ".join("%s %d" % (r["name"], r["files"]) for r in w["library"]) or "empty"),
            "Projects (%d): %s" % (len(w["projects"]), ", ".join(p["name"] for p in w["projects"]) or "none yet"),
            "Intake: %s" % (("%d waiting, %d taken in, %d refused" % (i["waiting"], i["done"], i["refused"])) if i else "none")]
    tail_text = "\n".join(tail)
    room = max(200, limit - len(tail_text) - 60)
    head_text = "\n".join(head)
    if len(head_text) > room:
        head_text = head_text[:room].rsplit("\n", 1)[0] + "\n(the full lists are in the manual's tools and skills pages)"
    return head_text + "\n" + tail_text
