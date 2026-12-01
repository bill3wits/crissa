"""The measure (the User 2026-11-01: "she should be an expert at those things ... Measure it: a fixed set of 20
questions per source ... Report how many she answers right with the source cited, before vs after").

config/knowledge-questions.json: per source, questions with the file the answer lives in (`ref`, a regular expression
on the hit's ref or title) and what a right answer contains (`answer`, a regular expression).

Two readings, both written to <state home>/knowledge/measures/:
  retrieval  no model: does the index put the right file in the top N, and is the answer in those passages? This is
             the floor she stands on: with the file in front of her she can cite it.
  agent      with a Connect endpoint (lib/crissa_agent): each question asked twice, BEFORE (no tool) and AFTER (the
             recall tool on this index), graded on the answer regex and on whether she named the source file.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import index as ix, paths, sources

QUESTIONS = paths.CONFIG / "knowledge-questions.json"


SAMPLE_FILES = paths.CONFIG / "sample-files"
SAMPLE_MEMORY = paths.CONFIG / "sample-memory.jsonl"
# The files and memory question sets ask about SAMPLES the module ships (config/sample-files, config/sample-memory.jsonl),
# not about anyone's own files: they are indexed under their own source names for the measure and dropped after, so
# the person's index is as it was. The question file names which source a set is asked against (`source`) and whether
# the query is filtered to it (`filter`: the release and krew copies compete with the kit's own docs otherwise).
SAMPLE_SOURCES = {"files": "files-sample", "memory": "memory-sample"}


def questions(path: Path | None = None) -> dict:
    d = json.loads((path or QUESTIONS).read_text(encoding="utf-8"))
    return {k: v for k, v in (d.get("sources") or {}).items() if isinstance(v, dict) and isinstance(v.get("rows"), list)}


def index_samples(idx: ix.Index) -> None:
    """The sample files and memories, as their own sources (dropped by drop_samples)."""
    docs = []
    for p in sorted(SAMPLE_FILES.glob("*.md")) if SAMPLE_FILES.is_dir() else []:
        docs.append({"ref": "sample:" + p.name, "title": p.name, "mtime": p.stat().st_mtime,
                     "text": p.read_text(encoding="utf-8")})
    idx.upsert(SAMPLE_SOURCES["files"], docs)
    if SAMPLE_MEMORY.is_file():
        idx.upsert(SAMPLE_SOURCES["memory"], [{"ref": "sample:memories", "title": "her memories (sample)",
                                                "mtime": SAMPLE_MEMORY.stat().st_mtime,
                                                "text": sources._memories_text(SAMPLE_MEMORY)}])


def drop_samples(idx: ix.Index) -> None:
    for s in SAMPLE_SOURCES.values():
        idx.drop_source(s)


def _hit_names(h: dict) -> str:
    return "%s %s %s" % (h.get("ref") or "", h.get("title") or "", h.get("heading") or "")


def retrieval(home: Path | None = None, *, n: int = 5, embedder="auto", only=None, qpath: Path | None = None,
              extra: list | None = None) -> dict:
    from . import embed
    home = Path(home) if home else paths.home()
    emb = embed.make() if embedder == "auto" else embedder
    idx = ix.Index(home / "knowledge" / "index.db", emb)
    ex = sources.krew_indexes(home, lock_repo=str(getattr(emb, "lock", {}).get("repo") or "") if emb else "") \
        if extra is None else extra
    out: dict = {"n": n, "model": emb.name if emb else "none (BM25 only)", "sources": {}, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    try:
        index_samples(idx)
        for src, spec in questions(qpath).items():
            if only and src not in only:
                continue
            rows = spec["rows"]
            flt = str(spec.get("source") or src) if spec.get("filter") else None
            res = []
            for r in rows:
                hits = idx.query(str(r["q"]), n, extra=ex, source=flt)
                found = next((i for i, h in enumerate(hits) if re.search(str(r.get("ref") or ""), _hit_names(h), re.I)), None)
                ans = any(re.search(str(r.get("answer") or ""), str(h.get("text") or ""), re.I) for h in hits) if r.get("answer") else None
                res.append({"q": r["q"], "found_at": found, "answerable": ans,
                            "top": [{"source": h["source"], "ref": h["ref"], "heading": h["heading"]} for h in hits[:3]]})
            out["sources"][src] = {"asked": len(res), "found": sum(1 for x in res if x["found_at"] is not None),
                                   "found_first": sum(1 for x in res if x["found_at"] == 0),
                                   "answerable": sum(1 for x in res if x["answerable"]), "rows": res,
                                   "note": str(spec.get("note") or "")}
    finally:
        drop_samples(idx)
        idx.close()
    out["total"] = {"asked": sum(s["asked"] for s in out["sources"].values()),
                    "found": sum(s["found"] for s in out["sources"].values()),
                    "answerable": sum(s["answerable"] for s in out["sources"].values())}
    return out


def agent(cfg: dict, home: Path | None = None, *, n: int = 5, only=None, qpath: Path | None = None, limit: int | None = None,
          log=print, ask=None) -> dict:
    """Before / after through lib/crissa_agent.ask. `cfg` is the Connect config (crissa_agent.load()). The AFTER ask
    carries one tool, recall(query), answered from this index; a cited source = the answer names the ref's file name."""
    from ._shared import shared
    A = shared("crissa_agent")
    ask = ask or A.ask
    home = Path(home) if home else paths.home()
    from . import embed
    emb = embed.make()
    idx = ix.Index(home / "knowledge" / "index.db", emb)
    ex = sources.krew_indexes(home, lock_repo=str(emb.lock.get("repo")) if emb else "")
    tool = [{"type": "function", "function": {"name": "recall", "description":
             "Look something up in what you know (your docs, the camera's, your install, the User's files). Cite the file.",
             "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}]
    system = ("Answer in one or two sentences. For any question about Crissa, krew, your agent framework, your camera, "
              "your own install or the User's files, call recall FIRST and answer from what it returns, naming the file "
              "you used (its name). If recall finds nothing, say so.")

    def on_tool(name, args):
        hits = idx.query(str((args or {}).get("query") or ""), n, extra=ex)
        if not hits:
            return "found nothing"
        return "\n\n".join("[%d] %s:%s%s\n%s" % (i + 1, h["source"], h["ref"], (" > " + h["heading"]) if h["heading"] else "",
                                                 re.sub(r"\s+", " ", h["text"])[:1200]) for i, h in enumerate(hits))
    out: dict = {"n": n, "sources": {}, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": emb.name if emb else "none"}
    try:
        index_samples(idx)
        for src, spec in questions(qpath).items():
            if only and src not in only:
                continue
            rows = spec["rows"]
            res = []
            for r in rows[:limit] if limit else rows:
                row = {"q": r["q"]}
                for mode in ("before", "after"):
                    try:
                        said = ask(str(r["q"]), cfg, system_extra=system if mode == "after" else "Answer in one or two sentences.",
                                   tools=tool if mode == "after" else None, on_tool=on_tool if mode == "after" else None,
                                   timeout=90.0)
                    except Exception as e:  # noqa: BLE001
                        said = "ERROR %s: %s" % (type(e).__name__, str(e)[:120])
                    right = bool(re.search(str(r.get("answer") or ""), said or "", re.I)) if r.get("answer") else None
                    cited = bool(re.search(str(r.get("ref") or ""), said or "", re.I)) if r.get("ref") else None
                    row[mode] = {"said": (said or "")[:400], "right": right, "cited": cited}
                    if log:
                        log("  [%s/%s] %s -> right=%s cited=%s" % (src, mode, r["q"][:50], right, cited))
                res.append(row)
            out["sources"][src] = {"asked": len(res),
                                   "before_right": sum(1 for x in res if x["before"]["right"]),
                                   "after_right": sum(1 for x in res if x["after"]["right"]),
                                   "after_right_cited": sum(1 for x in res if x["after"]["right"] and x["after"]["cited"]),
                                   "rows": res}
    finally:
        drop_samples(idx)
        idx.close()
    return out


def write(report: dict, kind: str, home: Path | None = None) -> Path:
    home = Path(home) if home else paths.home()
    d = home / "knowledge" / "measures"
    d.mkdir(parents=True, exist_ok=True)
    p = d / ("%s-%s.json" % (kind, time.strftime("%Y%m%d-%H%M%S")))
    p.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return p


def table(report: dict, kind: str) -> str:
    lines = ["| source | asked | %s |" % ("found in top N | first | answerable" if kind == "retrieval" else
                                           "right before | right after | right + cited after"), "|---|---|---|---|---|"]
    for src, s in report["sources"].items():
        if kind == "retrieval":
            lines.append("| %s | %d | %d | %d | %d |%s" % (src, s["asked"], s["found"], s["found_first"], s["answerable"],
                                                        (" " + s["note"]) if s.get("note") else ""))
        else:
            lines.append("| %s | %d | %d | %d | %d |" % (src, s["asked"], s["before_right"], s["after_right"], s["after_right_cited"]))
    return "\n".join(lines)
