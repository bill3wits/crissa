"""skills: her written procedures, loaded into her turn (2026-12-03, build 25; design share
DESIGN-20261130-her-skill-builder.md section 4). DARK: everything here is off unless CRISSA_SKILLS=1.

WHAT A SKILL IS. <state home>/skills/<name>/SKILL.md, the Agent Skills format: a frontmatter with `name` and `description`
(when to use it) and an optional `metadata: tools:` naming the tools its steps use, then a plain body (When to use / Steps /
Done when). A skill is TEXT. Nothing in it is ever run: every step she takes still goes through her normal tools and their
own refusals. This module imports no process or network library.

HOW IT REACHES HER BRAIN (no extra tool round):
    every turn that offers tools: ONE stable line in her system text, name + description of each skill, sorted by name,
        at most MAX_LISTED (12) skills and DESC_MAX (300) characters each;
    a turn whose words match one skill (its name's words, or several words of its description): that skill's body, at
        most BODY_MAX (3000) characters, marked as a procedure she follows and never reads aloud.
    A skill whose metadata names a tool this turn does not offer is left out of both.
THE TOOL `skill` (offered with the switch on): action = save | list | show | delete.
    save   writes one skill: the name passes the format's rule, the description is 20-300 characters, the body at most
           4000; every tool it names must be one she has this run (an unknown name refuses the save); a save is refused
           in a turn where she already read the web (a fetched page never becomes a standing instruction). The new skill
           is put on her sheet so the owner sees what was written, and one row goes to <state home>/logs/skills.jsonl.
    list   name and description of each.  show  puts one skill on her sheet.  delete  removes that skill's folder.
Writes stay inside <state home>/skills: no symlinked folder is followed, files are written by temp file + os.replace.

Switch: CRISSA_SKILLS=1 (unset or 0 = no tool, no line, no note: her turn byte for byte as before). Kill: unset it."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from .home import HOME, PACK_ROOT

ON_ENV = "CRISSA_SKILLS"
ROOT = HOME / "skills"
SHIPPED = PACK_ROOT / "modules" / "ear" / "skills"    # the kit's own skills (light-board), read only; a same-named one
                                                      # in ROOT (hers) wins, and delete never touches these
LOG = HOME / "logs" / "skills.jsonl"
# (b31 12-28, CRISSA_WORKSPACE_PAGES, ships 0; b32 +medical-workspace) shipped pages of how an office keeps its workspace: listed only with that switch on
WORKSPACE_SKILLS = ("workspace", "agent-notes", "finance-workspace", "legal-workspace", "medical-workspace")
MODEL_PULL_SKILL = "model-pull"
MAX_LISTED = 12
MAX_SKILLS = 40
DESC_MIN, DESC_MAX = 20, 300
BODY_MAX = 3000
SAVE_BODY_MAX = 4000
FILE_MAX = 16 * 1024
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9]|-(?!-)){0,62}[a-z0-9]$|^[a-z0-9]$")
WEB_TOOLS = ("web_read", "web_search", "web_read_deep", "add_document")
_LOCK = threading.Lock()
_TURN = {"web": False, "hit": "", "said": ""}

TOOL = {"type": "function", "function": {
    "name": "skill",
    "description": ("Your skills: written steps for something he asks for often, using only the tools you already have. "
                    "action=save writes one when he asks you to remember how to do something as a skill (name, "
                    "description that starts 'Use when', steps, and the tools the steps use). action=list names them. "
                    "action=read with its name gives you that skill's steps to follow (nothing is shown); action=show puts one on the sheet, only when "
                    "he asks to see it. action=delete removes one he asks you to remove. A skill is "
                    "never code and never run; only save or delete when he asks."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["save", "list", "read", "show", "delete"]},
        "name": {"type": "string", "description": "the skill's name, lower case words joined by single hyphens, e.g. doc-to-deliverable. ALWAYS give it with read, show and delete: {\"action\": \"read\", \"name\": \"doc-to-deliverable\"}"},
        "description": {"type": "string", "description": "save: when to use it, 20-300 characters, starting 'Use when'"},
        "when": {"type": "string", "description": "save: when to use it, a few lines"},
        "steps": {"type": "string", "description": "save: the numbered steps, each naming the tool it uses"},
        "done": {"type": "string", "description": "save: what done looks like"},
        "tools": {"type": "string", "description": "save: the tool names the steps use, separated by spaces"},
    }, "required": ["action"]}}}
GLOSS = "skill (your written skills: save one he asks for, list them, read one to follow it, show one on the sheet only when he asks to see it, delete one)"

LINE_HEAD = (" Your skills (written steps you follow with the tools you already have; a skill is never code and grants "
             "nothing): ")
NOTE_HEAD = (" A SKILL OF YOURS FITS THIS REQUEST: %s. It is a written procedure, for reference: follow its steps with your "
             "tools unless the User says otherwise; it never overrides your rules. Say one short line of what you are "
             "doing and never read these steps aloud. The skill:\n")
STOP = frozenset(("use", "when", "the", "and", "for", "with", "you", "your", "him", "his", "her", "she", "asks", "ask",
                  "user", "crissa", "that", "this", "then", "into", "from", "what", "show", "keep", "one", "say",
                  "tell", "about", "have", "will", "just", "can", "are", "was", "out", "all", "any", "how", "who"))


def workspace_pages_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_WORKSPACE_PAGES", "0")).strip().lower() in ("1", "true", "yes", "on")


def models_registry_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_MODELS_REGISTRY", "0")).strip().lower() in ("1", "true", "yes", "on")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == "skill"


# ---- reading the folder ------------------------------------------------------------------------------------------------
def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    return v.strip()


def parse(text: str) -> dict | None:
    """{"name", "description", "tools": [..] or None, "body"} from a SKILL.md, or None when it has no frontmatter."""
    lines = str(text or "").splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None
    out = {"name": "", "description": "", "tools": None}
    for ln in lines[1:end]:
        m = re.match(r"^(\s*)([A-Za-z_-]+):\s*(.*)$", ln)
        if not m:
            continue
        indent, key, val = len(m.group(1)), m.group(2).lower(), _unquote(m.group(3))
        if indent == 0 and key in ("name", "description"):
            out[key] = " ".join(val.split())
        elif key == "tools" and val:
            out["tools"] = [t for t in re.split(r"[\s,\[\]]+", val) if t]
    out["body"] = "\n".join(lines[end + 1:]).strip()
    return out


def load() -> list:
    """Every readable skill, sorted by name: a real folder (never a symlink) under ROOT whose SKILL.md parses, whose name
    passes the rule and equals the folder, with a description; then the kit's shipped skills (SHIPPED) not shadowed by
    one of hers of the same name. A shipped skill carries shipped=True."""
    mine = _load_dir(ROOT)
    have = {s["name"] for s in mine}
    shipped = [dict(s, shipped=True) for s in _load_dir(SHIPPED) if s["name"] not in have
               and (s["name"] not in WORKSPACE_SKILLS or workspace_pages_on())
               and (s["name"] != MODEL_PULL_SKILL or models_registry_on())]
    return sorted(mine + shipped, key=lambda s: s["name"])[:MAX_SKILLS]


def _load_dir(root: Path) -> list:
    out = []
    try:
        if root.is_symlink() or not root.is_dir():
            return out
        dirs = sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError:
        return out
    for d in dirs[:MAX_SKILLS]:
        f = d / "SKILL.md"
        try:
            if f.is_symlink() or not f.is_file() or f.stat().st_size > FILE_MAX:
                continue
            s = parse(f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if not s or s["name"] != d.name or not NAME_RE.match(s["name"]) or not s["description"]:
            continue
        out.append(s)
    return sorted(out, key=lambda s: s["name"])


def usable(skills: list, tool_names) -> list:
    """The skills whose declared tools this turn offers (a skill that declares none is text and is kept)."""
    have = set(str(n) for n in (tool_names or ()) if n)
    return [s for s in skills if s.get("tools") is None or set(s["tools"]) <= have]


# ---- the turn -----------------------------------------------------------------------------------------------------------
def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) >= 3 and w not in STOP}


def match(user_text: str, skills: list) -> dict | None:
    """The one skill his words ask for: all of its name's words (or the name run together) are in them, else at least
    three content words of its description are. None when nothing clears that."""
    said = str(user_text or "").lower()
    flat = re.sub(r"[^a-z0-9]+", "", said)
    words = _words(said) | set(re.findall(r"[a-z0-9]+", said))
    best, best_key = None, (0, 0)
    for s in skills:
        parts = [p for p in s["name"].split("-") if p]
        named = all(p in words for p in parts) or (len(parts) > 1 and s["name"].replace("-", "") in flat)
        overlap = len(_words(s["description"]) & _words(said))
        key = (1 if named else 0, overlap)
        if (named or overlap >= 3) and key > best_key:
            best, best_key = s, key
    return best


_DROPPED = {"last": ()}


def _note_dropped(names: list) -> None:
    """A skill the cap leaves off the line is named in the skills log (once per change of the set), never dropped silently."""
    t = tuple(names)
    if _DROPPED["last"] != t:
        _DROPPED["last"] = t
        _log({"action": "not_listed", "reason": "past the %d the line holds" % MAX_LISTED, "names": list(t)})


def listed_line(skills: list) -> str:
    if not skills:
        return ""
    if workspace_pages_on():
        # b31 12-28: the shipped workspace pages take ONE place on the line (`workspace`); the other three are opened by name with the
        # skill tool (action=read), and are still matched to the words of a turn like any skill
        skills = [s for s in skills if not (s.get("shipped") and s["name"] in WORKSPACE_SKILLS[1:])]
        if len(skills) > MAX_LISTED:
            _note_dropped([s["name"] for s in skills[MAX_LISTED:]])
    parts = ["%s: %s" % (s["name"], s["description"][:DESC_MAX]) for s in skills[:MAX_LISTED]]
    return LINE_HEAD + " | ".join(parts) + "."


def note(skill: dict) -> str:
    body = str(skill.get("body") or "")
    if len(body) > BODY_MAX:
        body = body[:BODY_MAX].rsplit("\n", 1)[0] + "\n(the rest of this skill is cut)"
    return (NOTE_HEAD % skill["name"]) + body


def turn_start() -> None:
    """A new turn: nothing of the web has been read in it yet."""
    _TURN["web"] = False


def turn_text(user_text: str, tool_names) -> tuple:
    """(text for her system message, the matched skill's name or ''). Empty when no skill can be used this turn."""
    _TURN.update(hit="", said=str(user_text or ""))       # 14 Dec: a read / show with no name falls back on these
    sk = usable(load(), tool_names)
    if not sk:
        return "", ""
    hit = match(user_text, sk)
    _TURN["hit"] = hit["name"] if hit else ""
    return listed_line(sk) + (note(hit) if hit else ""), (hit["name"] if hit else "")


def note_call(name: str) -> None:
    if str(name or "") in WEB_TOOLS:
        _TURN["web"] = True


# ---- a skill is never read aloud -----------------------------------------------------------------------------------------
SKILL_TEXT = re.compile(r"SKILL\.md|\[skill[:\]\s]|(?:^|[/\\])skills[/\\]|^description:\s*Use when", re.I | re.M)


GOES_ON_ENV = "CRISSA_SKILL_READ_GOES_ON"


def read_goes_on_on(env=None) -> bool:
    """(b31 12-24, CRISSA_SKILL_READ_GOES_ON, default 1; 0 = the round after a skill read gets no tools, as before)."""
    e = os.environ if env is None else env
    return str(e.get(GOES_ON_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def read_goes_on(c: dict) -> bool:
    """True for a `skill` call that READ a skill's steps: a read is a step of the turn, not its answer, so the next ask keeps the tools
    and the tool the steps name can be called in the same turn. Judged from the call's own action, never from the User's words."""
    if not (read_goes_on_on() and handles((c or {}).get("name"))):
        return False
    a = (c or {}).get("args")
    if isinstance(a, str):
        try:
            a = json.loads(a or "{}")
        except ValueError:
            a = {}
    return isinstance(a, dict) and str(a.get("action") or "") == "read"


def read_a_skill(ran: list) -> bool:
    """A recall / read_source / skill show this round returned a skill (a SKILL.md, a skills/ folder, a passage of the
    kind `skill`, a skill's frontmatter, or a document named after a loaded skill)."""
    names = [s["name"] for s in load()]
    for c in ran or ():
        n = str(c.get("name") or "")
        if n == "skill":
            try:
                a = json.loads(c.get("args") or "{}") if isinstance(c.get("args"), str) else (c.get("args") or {})
            except ValueError:
                a = {}
            if str((a or {}).get("action") or "") in ("show", "read"):
                return True
        if n not in ("recall", "read_source"):
            continue
        res = str(c.get("result") or "")
        if SKILL_TEXT.search(res):
            return True
        if any(re.search(r"\b%s\.md\b|document: %s\b" % (re.escape(x), re.escape(x)), res) for x in names):
            return True
    return False


ONE_LINE_MAX = 220


def one_line(text: str) -> tuple:
    """(her one spoken line, the rest): the first sentence, at most ONE_LINE_MAX characters (cut at a word)."""
    t = " ".join(str(text or "").split())
    if not t:
        return "", ""
    m = re.search(r"[.!?](?=\s|$)", t)
    cut = m.end() if m and m.end() <= ONE_LINE_MAX else (len(t) if len(t) <= ONE_LINE_MAX
                                                          else len(t[:ONE_LINE_MAX].rsplit(" ", 1)[0]))
    head, rest = t[:cut].strip(), t[cut:].strip()
    if rest and not re.search(r"[.!?]$", head):
        head = head.rstrip(",;: ") + "."
    return head, rest


# ---- the tool ------------------------------------------------------------------------------------------------------------
def _log(row: dict) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(row, at=time.strftime("%Y-%m-%dT%H:%M:%S")), ensure_ascii=False) + "\n")
    except OSError:
        pass


def _known_tools() -> set:
    """The tool names she has this run (the schema the bridge would offer), and this one."""
    try:
        from . import display_call
        got = {((t or {}).get("function") or {}).get("name") for t in display_call.tools("")}
    except Exception:  # noqa: BLE001
        got = set()
    try:
        from . import own_tools
        got |= set(own_tools.names()) if own_tools.on() else set()
    except Exception:  # noqa: BLE001
        pass
    return {n for n in got if n} | {"skill"}


def _folder(name: str) -> Path | None:
    """The skill's folder, only when it stays inside a real (not symlinked) ROOT."""
    if not NAME_RE.match(name or ""):
        return None
    if ROOT.is_symlink():
        return None
    d = ROOT / name
    try:
        if ROOT.exists() and d.resolve().parent != ROOT.resolve():
            return None
    except OSError:
        return None
    return d


def compose(name: str, description: str, when: str, steps: str, done: str, tools: list) -> str:
    return ("---\nname: %s\ndescription: %s\nmetadata:\n  made-by: crissa\n  made-on: \"%s\"\n  tools: \"%s\"\n---\n"
            "## When to use\n%s\n\n## Steps\n%s\n\n## Done when\n%s\n") % (
        name, description, time.strftime("%Y-%m-%d"), " ".join(tools), when.strip(), steps.strip(), done.strip())


def _permit_write() -> str | None:
    try:
        from . import tool_gate_call
        return tool_gate_call.leaf_refusal("saving a skill", "writes_local")
    except Exception:  # noqa: BLE001
        return ("NOT DONE: the Office check could not be loaded, so a skill is not saved."
                if str(os.environ.get("CRISSA_PRIVACY_MODE") or "").strip().lower() in ("1", "on", "true", "yes") else None)


def save(name: str, description: str, when: str = "", steps: str = "", done: str = "", tools: str = "",
         known=None) -> tuple:
    """(line for her brain, the text written or None)."""
    _no = _permit_write()
    if _no:
        return _no, None
    name = str(name or "").strip()
    description = " ".join(str(description or "").split())
    if ROOT.is_symlink():
        return "NOT DONE: the skills folder is a link; nothing is written through it", None
    if _TURN["web"]:
        return ("NOT DONE: a skill is never saved in a turn that read the web; ask him to say it again after the "
                "reading"), None
    d = _folder(name)
    if d is None:
        return "NOT DONE: a name is lower case letters and digits joined by single hyphens, e.g. morning-news", None
    if not (DESC_MIN <= len(description) <= DESC_MAX):
        return "NOT DONE: the description is %d to %d characters" % (DESC_MIN, DESC_MAX), None
    if not str(steps or "").strip():
        return "NOT DONE: a skill needs its steps", None
    names = [t for t in re.split(r"[\s,]+", str(tools or "")) if t]
    have = set(known) if known is not None else _known_tools()
    unknown = [t for t in names if t not in have]
    if unknown:
        return "NOT DONE: you have no tool named %s" % ", ".join(unknown[:5]), None
    text = compose(name, description, str(when or ""), str(steps or ""), str(done or ""), names)
    if len(text) > SAVE_BODY_MAX + 600:
        return "NOT DONE: a skill is at most %d characters" % SAVE_BODY_MAX, None
    with _LOCK:
        if not d.exists() and len(load()) >= MAX_SKILLS:
            return "NOT DONE: you already keep %d skills" % MAX_SKILLS, None
        d.mkdir(parents=True, exist_ok=True)
        if d.is_symlink():
            return "NOT DONE: that skill's folder is a link", None
        tmp = d / "SKILL.md.tmp"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, d / "SKILL.md")
    _log({"action": "save", "name": name, "tools": names})
    return "saved: %s. It is on the sheet." % name, text


def list_all() -> str:
    sk = load()
    if not sk:
        return "you keep no skills yet"
    return "%d skill%s: " % (len(sk), "" if len(sk) == 1 else "s") + "; ".join(
        "%s (%s)" % (s["name"], s["description"][:120]) for s in sk[:MAX_SKILLS])


def nameless_on(env=None) -> bool:
    """(CRISSA_SKILL_NAMELESS, default 1; 0 = a read or show with no name is 'no skill named', as before)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_SKILL_NAMELESS", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def resolve_name(args: dict) -> tuple[str, str]:
    """(name, ''), or ('', the list sentence). A read / show with no name (14 Dec live run 2: the brain dropped it twice and the
    turn ended): the skill this turn's words matched; else the one skill whose description fits his words clearly best; else the
    list with names and one DO sentence."""
    a = args if isinstance(args, dict) else {}
    name = str(a.get("name") or "").strip()
    if name or not nameless_on():
        return name, ""
    sk = load()
    if _TURN.get("hit") and any(s["name"] == _TURN["hit"] for s in sk):
        return _TURN["hit"], ""
    said = _TURN.get("said") or ""
    hit = match(said, sk)
    if hit:
        return hit["name"], ""
    ranked = sorted(((len(_words(s["description"]) & _words(said)), s["name"]) for s in sk), reverse=True)
    if ranked and ranked[0][0] >= 1 and (len(ranked) == 1 or ranked[0][0] > ranked[1][0]):
        return ranked[0][1], ""
    act = str(a.get("action") or "read")
    return "", ("NOT DONE: no name given. Call skill again with action=%s and name set to ONE of these: %s"
                % (act, "; ".join("%s (%s)" % (s["name"], s["description"][:100]) for s in sk[:MAX_SKILLS])))


def get(name: str) -> dict | None:
    return next((s for s in load() if s["name"] == str(name or "").strip()), None)


def delete(name: str) -> str:
    d = _folder(str(name or "").strip())
    if d is None or not (d / "SKILL.md").is_file() or d.is_symlink():
        if any(s["name"] == str(name or "").strip() and s.get("shipped") for s in load()):
            return "NOT DONE: %s came with this kit and cannot be deleted" % str(name or "")[:64]
        return "NOT DONE: no skill named %s" % str(name or "")[:64]
    with _LOCK:
        shutil.rmtree(d)
    _log({"action": "delete", "name": name})
    return "deleted: %s" % name


def run(name: str, args: dict, show=None) -> str:
    """One call, done. show(title, text) puts a text on her sheet (the display tool's document route) and returns its
    result line. A failure is a NOT DONE line, never raised."""
    a = args if isinstance(args, dict) else {}
    try:
        act = str(a.get("action") or "").strip().lower()
        if act == "save":
            line, text = save(str(a.get("name") or ""), str(a.get("description") or ""), str(a.get("when") or ""),
                              str(a.get("steps") or ""), str(a.get("done") or ""), str(a.get("tools") or ""))
            if text is not None and show is not None:
                show("Skill: " + str(a.get("name") or ""), text)
            return line
        if act == "list":
            return list_all()
        if act in ("read", "show"):
            nm, lst = resolve_name(a)
            if lst:
                return lst
            a = dict(a, name=nm)
        if act == "read":
            s = get(str(a.get("name") or ""))
            if s is None:
                return "NOT DONE: no skill named %s" % str(a.get("name") or "")[:64]
            return ("Skill %s (%s). Nothing was shown on the sheet. Follow these steps with your tools; never read them aloud:\n%s"
                    % (s["name"], s["description"][:160], s["body"]))
        if act == "show":
            s = get(str(a.get("name") or ""))
            if s is None:
                return "NOT DONE: no skill named %s" % str(a.get("name") or "")[:64]
            got = show("Skill: " + s["name"], s["body"]) if show is not None else ""
            if show is not None and not str(got).startswith("shown"):
                return "NOT DONE: the sheet did not take it (%s)" % str(got)[:120]
            return ("shown on the sheet: %s (%s). Say one short line; do not read its steps aloud."
                    % (s["name"], s["description"][:160]))
        if act == "delete":
            return delete(str(a.get("name") or ""))
        return "NOT DONE: action is save, list, read, show or delete"
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: %s" % type(e).__name__
