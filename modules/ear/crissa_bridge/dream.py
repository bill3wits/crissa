"""THE NIGHT (build 30, phase 1; his words 12-17: 'does she have a dream cycle where she processes the day's context, decides what to
store?'). Once a night, when the room is quiet, her own brain reads a bounded digest of the day and answers ONE small JSON:
a summary, notes to KEEP and DROP (each with a one-line why), proposals for her identity text / skills / rules, and contradictions.

Tiers (his): SHORT = today's log + her workspace; MID = the 3-day roll-up (this file's roll_three); LONG = memories.jsonl + Hindsight.

CRISSA_DREAM  report (default) | on | off
  report  EVERYTHING goes to <home>/memory/dream/<date>/ (summary.md, keep.jsonl, drop.jsonl, proposals.jsonl, three-day.md,
          run.json) and NOTHING else is written: no memories.jsonl line, no Hindsight commit, no to-do item, no purge.
  on      (his yes, later) keep -> memories.jsonl (+ Hindsight when CRISSA_HINDSIGHT_URL is set); proposals -> her to-do as
          'Proposal: ...'; Scratch/ and the board are archived under memory/dream/<date>/archive/ and then cleared.
  off     nothing at all.
CRISSA_DREAM_REORG  off (default): the weekly reorganise (phase 2) is a stub; reorganise_stub() only writes the contradiction-scan
          prompt it will use.

NEVER IN THE DIGEST: a row logged in Office with a document open (office_clean keeps shape, not text: any '[office: N chars]'
mark is skipped), any document tool's row, and the reply rows that follow one until the next time he spoke (a Secure-room
document's text can sit in a reply). A bad brain answer is one logged failure in run.json and no writes beyond the report.
The brain is the one the bridge uses (agent.json); a small max_tokens and a timeout. Never run from a test against a live brain.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import time
import urllib.request
from pathlib import Path

DIGEST_CHARS = int(os.environ.get("CRISSA_DREAM_DIGEST_CHARS", "12000") or 12000)
MAX_TOKENS = int(os.environ.get("CRISSA_DREAM_MAX_TOKENS", "3000") or 3000)
TIMEOUT_S = float(os.environ.get("CRISSA_DREAM_TIMEOUT_S", "180") or 180)
DOC_TOOLS = frozenset({"read_document", "fill_template", "list_documents", "review_deliverable", "read_source", "add_document"})
LIVE_EVENTS = frozenset({"session_utt", "reply", "dispatch", "speak", "reading_start"})
QUIET_S = 180.0
TARGETS = ("soul", "skill", "rule")
SYSTEM = ("You are Crissa, doing your nightly review of your own day. You are given a digest of the day: what was said, what you "
          "did, what you wrote down, the board, your to-do and your scratch folder. Decide what is worth keeping for the long "
          "term (facts, decisions, preferences, people, open commitments), what can be dropped, and whether your own identity "
          "text, skills or working rules should change. Answer with ONE JSON object only, no other text: "
          '{"summary": "3-6 plain sentences about the day", '
          '"keep": [{"note": "one self-contained line", "why": "one line"}], '
          '"drop": [{"note": "...", "why": "..."}], '
          '"proposals": [{"target": "soul|skill|rule", "change": "...", "why": "..."}], '
          '"contradictions": ["two notes that disagree, one line"]}. '
          "Keep at most 8 notes. Propose only what the day showed. Empty lists are fine.")
CONTRADICTION_PROMPT = ("Below are your long-term notes, one per line with an id. Find pairs that contradict each other. For each "
                        "pair answer {\"a\": id, \"b\": id, \"newer_wins\": true|false, \"why\": \"...\"}: true only when a later "
                        "agreement plainly replaces the older note; false means the User must rule. Then propose a merged, "
                        "simpler grouping by topic. Answer ONE JSON object: {\"pairs\": [...], \"groups\": [{\"topic\": \"...\", "
                        "\"ids\": [...], \"merged\": \"...\"}]}.")


def mode(env=None) -> str:
    v = str((os.environ if env is None else env).get("CRISSA_DREAM", "report")).strip().lower()
    return v if v in ("report", "on", "off") else "report"


def reorg_on(env=None) -> bool:
    return str((os.environ if env is None else env).get("CRISSA_DREAM_REORG", "off")).strip().lower() in ("1", "on", "true", "yes")


def _jsonl(p: Path):
    try:
        with p.open(encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    yield r
    except OSError:
        return


def _is_office_row(r: dict) -> bool:
    return any(isinstance(v, str) and v.startswith("[office") for v in r.values())


def owner_only_on(env=None) -> bool:
    return str((os.environ if env is None else env).get("CRISSA_DREAM_OWNER_ONLY", "1")).strip().lower() not in ("0", "off", "false", "no")


def _owner(home: Path) -> str:
    """The enrolled User's person id (user.json in the state home, the kit's own reader); '' when none is named."""
    try:
        try:
            from . import crissa_home as _H          # the pack's vendored copy
        except ImportError:
            import crissa_home as _H
        return str(_H.owner_id(home) or "").strip().lower()
    except Exception:  # noqa: BLE001
        return ""


def _not_owner(r: dict, owner: str) -> bool:
    """A spoken row (session_utt) whose voice is not the owner's: no pid, or another pid. Typed rows stay."""
    if r.get("typed") or r.get("kind") == "typed" or r.get("route") == "typed":
        return False
    return str(r.get("pid") or "").strip().lower() != owner


def log_rows(home: Path, day: str) -> dict:
    """The day's turns from bridge.log, minus Office rows and a document's reply span."""
    asked, replied, tools, kept = [], [], [], []
    skipped = 0
    in_doc = False
    dropped = False        # (b30 12-18) a dropped non-owner line takes its whole exchange with it: her reply and that turn's tools
    owner = _owner(home) if owner_only_on() else ""      # no owner named yet = nothing to compare against
    for r in _jsonl(home / "logs" / "bridge.log"):
        if not str(r.get("ts") or "").startswith(day):
            continue
        ev = r.get("event")
        if _is_office_row(r):
            skipped += 1
            continue
        if ev == "session_utt":
            dropped = bool(owner and _not_owner(r, owner))
            if dropped:
                skipped += 1
                continue
            in_doc = False
            t = " ".join(str(r.get("text") or "").split())
            if len(t) > 3:
                asked.append(t[:240])
        elif ev in ("own_tool", "reply") and dropped:
            skipped += 1
        elif ev == "own_tool":
            name = str(r.get("name") or "")
            if name in DOC_TOOLS:
                in_doc = True
                skipped += 1
            elif name == "remember":
                kept.append(str(r.get("result") or "")[:200])
            else:
                tools.append("%s: %s" % (name, " ".join(str(r.get("result") or "").split())[:100]))
        elif ev == "reply":
            if in_doc:
                skipped += 1
            else:
                t = " ".join(str(r.get("reply") or "").split())
                if len(t) > 3:
                    replied.append(t[:240])
    return {"asked": asked, "replied": replied, "tools": tools, "remembered": kept, "skipped": skipped}


def _mtime_day(p: Path) -> str:
    return _dt.datetime.fromtimestamp(p.stat().st_mtime).date().isoformat()


def workspace(home: Path, day: str) -> dict:
    """Board, to-do, scratch, notes, Projects / Library changes by mtime. Names for files; text only from her own small scratch,
    notes and board lines (never a document the User brought)."""
    out = {"board": [], "todo": [], "scratch": [], "notes": [], "changed": []}
    try:
        b = json.loads((home / "board.json").read_text(encoding="utf-8"))
        for it in ((b.get("lines") if isinstance(b, dict) else b) or [])[:30]:
            t = it.get("t") if isinstance(it, dict) else it
            if t:
                out["board"].append(" ".join(str(t).split())[:140])
    except (OSError, ValueError, AttributeError):
        pass
    for r in _jsonl(home / "memory" / "todo.jsonl"):
        if not r.get("done"):
            out["todo"].append(str(r.get("text") or "")[:140])
    docs = home / "documents"
    for sub, key in (("Scratch", "scratch"),):
        d = docs / sub
        if d.is_dir():
            for p in sorted(d.rglob("*"))[:40]:
                if p.is_file() and p.suffix.lower() in (".md", ".txt", ".json"):
                    try:
                        out[key].append("%s: %s" % (p.name, " ".join(p.read_text(encoding="utf-8", errors="replace").split())[:200]))
                    except OSError:
                        pass
    pr = docs / "Projects"
    if pr.is_dir():
        for p in sorted(pr.rglob("*"))[:400]:
            try:
                if p.is_file() and _mtime_day(p) == day:
                    rel = str(p.relative_to(pr))
                    if "/notes/" in "/" + rel:
                        out["notes"].append("%s: %s" % (rel, " ".join(p.read_text(encoding="utf-8", errors="replace").split())[:200]))
                    else:
                        out["changed"].append("Projects/" + rel)
            except OSError:
                pass
    lib = docs / "Library"
    if lib.is_dir():
        for p in sorted(lib.rglob("*"))[:400]:
            try:
                if p.is_file() and _mtime_day(p) == day:
                    out["changed"].append("Library/" + p.name)
            except OSError:
                pass
    return out


def digest(home: Path, day: str, limit: int = DIGEST_CHARS) -> tuple[str, dict]:
    L = log_rows(home, day)
    W = workspace(home, day)
    sec = [("He said", L["asked"]), ("You replied", L["replied"]), ("Tools you used", L["tools"]),
           ("You kept (remember)", L["remembered"]), ("Board", W["board"]), ("To-do (open)", W["todo"]),
           ("Scratch folder", W["scratch"]), ("Project notes today", W["notes"]), ("Files changed today", W["changed"])]
    parts = ["Day: " + day]
    # a fair share per section so the long ones cannot crowd the rest
    share = max(400, limit // max(1, len([1 for _, v in sec if v])))
    for title, rows in sec:
        if not rows:
            continue
        buf, n = [], 0
        for x in rows:
            if n + len(x) + 3 > share:
                buf.append("... (%d more)" % (len(rows) - len(buf)))
                break
            buf.append("- " + x)
            n += len(x) + 3
        parts.append("%s:\n%s" % (title, "\n".join(buf)))
    text = "\n\n".join(parts)[:limit]
    return text, {"turns": len(L["asked"]), "replies": len(L["replied"]), "tools": len(L["tools"]), "skipped_office_or_doc": L["skipped"],
                  "board": len(W["board"]), "todo": len(W["todo"]), "scratch": len(W["scratch"])}


def has_content(stats: dict) -> bool:
    return bool(stats.get("turns") or stats.get("tools") or stats.get("board") or stats.get("scratch"))


# ---- the brain -----------------------------------------------------------------------------------------------------------------
def brain_ask(home: Path, system: str, user: str) -> str:
    """One non-streaming chat call to the bridge's own endpoint (agent.json). Raises on any failure."""
    import sys
    lib = str(Path(__file__).resolve().parents[3] / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_agent as A
    cfg = A.load(home)
    if not cfg.get("url"):
        raise RuntimeError("no brain endpoint in agent.json")
    h = A._headers(cfg, None)
    h["Accept"] = "application/json"
    body = {"model": cfg.get("model") or "default", "stream": False, "max_tokens": MAX_TOKENS, "temperature": 0.3,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "chat_template_kwargs": {"enable_thinking": False}}       # 12-17 first live dry night: the thinking used the whole budget
    no = A.office_brain_refusal(A.chat_url(cfg), home)   # build 31: in Office the digest goes to no brain but this computer's
    if no:
        raise RuntimeError(no)
    req = urllib.request.Request(A.chat_url(cfg), data=json.dumps(body).encode(), headers=h, method="POST")
    with A.crissa_egress.urlopen(req, TIMEOUT_S, "the night run") as r:     # build 31: behind the one outbound gate (kill-search, the Office lock)
        j = json.loads(r.read().decode("utf-8", "replace"))
    return str(j["choices"][0]["message"]["content"] or "")


def parse_answer(text: str) -> dict:
    """Validate the brain's JSON; ValueError on anything off. Lists are bounded, strings trimmed."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        s = s[s.find("{"):] if "{" in s else s
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("no JSON object in the answer")
    d = json.loads(s[a:b + 1])
    if not isinstance(d, dict):
        raise ValueError("the answer is not an object")
    summ = " ".join(str(d.get("summary") or "").split())
    if len(summ) < 10:
        raise ValueError("no summary")

    def notes(k, need_why=True):
        out = []
        for x in d.get(k) or []:
            if not isinstance(x, dict):
                raise ValueError("%s: an item is not an object" % k)
            n = " ".join(str(x.get("note") or "").split())[:500]
            if n:
                out.append({"note": n, "why": " ".join(str(x.get("why") or "").split())[:200]})
        return out[:8 if k == "keep" else 20]

    props = []
    for x in d.get("proposals") or []:
        if not isinstance(x, dict) or str(x.get("target") or "").lower() not in TARGETS:
            raise ValueError("proposals: target must be one of %s" % ", ".join(TARGETS))
        ch = " ".join(str(x.get("change") or "").split())[:300]
        if ch:
            props.append({"target": str(x["target"]).lower(), "change": ch, "why": " ".join(str(x.get("why") or "").split())[:200]})
    contr = [" ".join(str(c).split())[:300] for c in (d.get("contradictions") or []) if str(c).strip()][:10]
    return {"summary": summ[:1200], "keep": notes("keep"), "drop": notes("drop"), "proposals": props[:6], "contradictions": contr}


# ---- outputs -------------------------------------------------------------------------------------------------------------------
def dream_dir(home: Path, day: str) -> Path:
    return home / "memory" / "dream" / day


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)


def roll_three(home: Path, day: str) -> str:
    """The mid-term file: the last three day summaries (this day and the two before) from the dream folders."""
    d0 = _dt.date.fromisoformat(day)
    lines = []
    for k in (2, 1, 0):
        d = (d0 - _dt.timedelta(days=k)).isoformat()
        try:
            s = (dream_dir(home, d) / "summary.md").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        lines.append("## %s\n%s" % (d, s.split("\n", 2)[-1].strip() if s.startswith("#") else s))
    return "# Last three days (to %s)\n\n%s\n" % (day, "\n\n".join(lines) if lines else "Nothing summarised yet.")


def write_report(home: Path, day: str, ans: dict, stats: dict, run: dict) -> Path:
    d = dream_dir(home, day)
    _write(d / "summary.md", "# %s\n\n%s\n" % (day, ans["summary"]))
    for name, key in (("keep.jsonl", "keep"), ("drop.jsonl", "drop"), ("proposals.jsonl", "proposals")):
        _write(d / name, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in ans[key]))
    if ans["contradictions"]:
        _write(d / "contradictions.jsonl", "".join(json.dumps({"note": c}, ensure_ascii=False) + "\n" for c in ans["contradictions"]))
    _write(d / "three-day.md", roll_three(home, day))
    run.update({"stats": stats, "counts": {k: len(ans[k]) for k in ("keep", "drop", "proposals", "contradictions")}})
    _write(d / "run.json", json.dumps(run, indent=1, ensure_ascii=False))
    return d


def retain_hindsight(items: list, day: str, env=None) -> dict:
    """CRISSA_HINDSIGHT_URL set = POST {url}/v1/default/banks/{bank}/memories (the shape the house's own dream uses; bank
    CRISSA_HINDSIGHT_BANK, default 'crissa'). Unset = nothing is sent. Failure is reported, never raised."""
    e = os.environ if env is None else env
    url = str(e.get("CRISSA_HINDSIGHT_URL") or "").strip().rstrip("/")
    if not url or not items:
        return {"retained": 0, "reason": "no endpoint" if not url else "nothing to keep"}
    bank = str(e.get("CRISSA_HINDSIGHT_BANK") or "crissa").strip()
    body = json.dumps({"items": [{"content": x["note"], "context": x.get("why") or "nightly review", "tags": ["crissa", "dream", day],
                                  "document_id": "crissa-%s-%d" % (day, i)} for i, x in enumerate(items)], "async": True}).encode()
    try:
        req = urllib.request.Request("%s/v1/default/banks/%s/memories" % (url, bank), data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        import crissa_egress  # noqa: PLC0415
        with crissa_egress.road_urlopen(req, 60, "the night's kept lines") as r:      # build 31: through the one outbound question
            r.read(200)
        return {"retained": len(items)}
    except Exception as ex:  # noqa: BLE001
        return {"retained": 0, "error": "hindsight: %s" % ex}


def apply_on(home: Path, day: str, ans: dict, *, todo_add=None, env=None) -> dict:
    """CRISSA_DREAM=on only. keep -> memories.jsonl (+ Hindsight); proposals -> to-do; archive then clear Scratch/ and the board."""
    res = {"kept": 0, "proposals": 0, "archived": []}
    mem = home / "memory"
    mem.mkdir(parents=True, exist_ok=True)
    have = {str(r.get("note") or "") for r in _jsonl(mem / "memories.jsonl")}
    with (mem / "memories.jsonl").open("a", encoding="utf-8") as f:
        for x in ans["keep"]:
            if x["note"] in have:
                continue
            f.write(json.dumps({"at": time.time(), "day": day, "note": x["note"], "via": "dream"}, ensure_ascii=False) + "\n")
            res["kept"] += 1
    res["hindsight"] = retain_hindsight(ans["keep"], day, env)
    if todo_add is None:
        from . import todo as _t
        todo_add = _t.add
    for x in ans["proposals"]:
        r = todo_add("Proposal (%s): %s" % (x["target"], x["change"]))
        if str(r).startswith("added"):
            res["proposals"] += 1
    arch = dream_dir(home, day) / "archive"
    import shutil
    for src, name in ((home / "documents" / "Scratch", "Scratch"), (home / "board.json", "board.json")):
        if not src.exists():
            continue
        dst = arch / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)
        # cleared only after the copy is whole
        if src.is_dir():
            for p in sorted(src.rglob("*"), reverse=True):
                (p.rmdir if p.is_dir() else p.unlink)()
        else:
            _write(src, '{"lines": []}')
        res["archived"].append(name)
    return res


def reorganise_stub(home: Path, day: str) -> dict:
    """PHASE 2 (CRISSA_DREAM_REORG, off): only writes the contradiction-scan prompt and the long-term list it would read."""
    if not reorg_on():
        return {"reorg": "off"}
    rows = [dict(id=i, note=str(r.get("note") or "")[:300], day=r.get("day")) for i, r in enumerate(_jsonl(home / "memory" / "memories.jsonl"))]
    d = dream_dir(home, day)
    _write(d / "reorg-prompt.txt", CONTRADICTION_PROMPT + "\n\n" + "\n".join("%d: %s" % (r["id"], r["note"]) for r in rows) + "\n")
    return {"reorg": "stub", "notes": len(rows)}


# ---- the quiet gate ------------------------------------------------------------------------------------------------------------
def quiet(home: Path, now: float | None = None, tail_bytes: int = 600_000) -> tuple[bool, str]:
    """Not quiet: a live row (his words, a reply, a line spoken) in the last QUIET_S seconds, a document open in Office mode."""
    now = time.time() if now is None else now
    try:
        p = json.loads((home / "privacy_mode.json").read_text(encoding="utf-8"))
        if str(p.get("mode")) == "office" and p.get("docs"):
            return False, "a document is open in Office mode"
    except (OSError, ValueError):
        pass
    lg = home / "logs" / "bridge.log"
    try:
        with lg.open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail_bytes))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return True, "no log"
    for ln in reversed(tail):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("event") in LIVE_EVENTS:
            try:
                t = _dt.datetime.fromisoformat(str(r.get("ts"))).timestamp()
            except ValueError:
                continue
            if now - t < QUIET_S:
                return False, "a session is open (%s %.0f s ago)" % (r["event"], now - t)
            break
    return True, "quiet"


# ---- the night -----------------------------------------------------------------------------------------------------------------
def run_night(home: Path, day: str, *, dry: bool = False, ask=None, env=None, todo_add=None) -> dict:
    """One night for <day>. dry = the digest and the model's answer are made but NOTHING is written (the result is returned).
    ask(system, user) -> text is injectable for tests."""
    m = mode(env)
    run = {"day": day, "mode": m, "started": time.time(), "ok": False}
    if m == "off":
        run["why"] = "CRISSA_DREAM=off"
        return run
    text, stats = digest(home, day)
    run["digest_chars"] = len(text)
    if not has_content(stats):
        run.update(ok=True, why="a quiet day: nothing to review", stats=stats)
        return run
    try:
        raw = (ask or (lambda s, u: brain_ask(home, s, u)))(SYSTEM, text)
        ans = parse_answer(raw)
    except Exception as ex:  # noqa: BLE001 - one logged failure, no writes beyond the report
        run.update(why="failed: %s" % str(ex)[:200], stats=stats)
        if not dry:
            _write(dream_dir(home, day) / "run.json", json.dumps(run, indent=1))
        return run
    run.update(ok=True, answer=ans if dry else None)
    if dry:
        run["stats"] = stats
        run["would_write"] = ["summary.md", "keep.jsonl", "drop.jsonl", "proposals.jsonl", "three-day.md", "run.json"]
        return run
    write_report(home, day, ans, stats, run)
    run.update(reorganise_stub(home, day))
    if m == "on":
        run["applied"] = apply_on(home, day, ans, todo_add=todo_add, env=env)
        _write(dream_dir(home, day) / "run.json", json.dumps({**run, "answer": None}, indent=1, ensure_ascii=False, default=str))
    return run


def housekeeping(home: Path, env=None, reindex=None, check=None) -> dict:
    """The night's two chores beside the dream (build 30): her manual is made again and her lookups read what changed
    (own_tools.reindex), and, only when the User turned it on (CRISSA_UPDATES_NIGHTLY, or the panel's tick), ONE updates check
    (lib/crissa_updates_check: it suggests, it installs nothing). Each is its own try: a failure is a line, never an exit."""
    out: dict = {}
    try:
        if reindex is None:
            from . import own_tools
            reindex = own_tools.reindex
        r = reindex()
        out["manual"] = {"pages": len(r.get("pages") or []), "reread": r.get("reread", 0), "lane": r.get("lane", "")}
    except Exception as ex:  # noqa: BLE001
        out["manual"] = {"failed": str(ex)[:160]}
    try:
        import crissa_updates_check as uc
        if uc.nightly(home, env):
            r = (check or uc.check)(home=home, env=env, night=True)
            out["updates"] = {"ok": bool(r.get("ok")), "line": r.get("line") or r.get("error") or ""}
    except Exception as ex:  # noqa: BLE001
        out["updates"] = {"failed": str(ex)[:160]}
    return out
