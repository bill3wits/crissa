"""THE JOB CHAIN (build 30, CRISSA_JOB_CHAIN, default on; 0 = the helpers job ends after the helpers, as before).

Found live 12-16 11:50: the brain started a 'helpers' job and nothing went on after the helpers (no sums, no template, no DRAFT, no judge),
and then said it had done them. Now a helpers job that is given a TEMPLATE (args.template, optional args.output_name) goes on by itself,
three real steps on the job record and the board:

  1  helpers read the documents (helpers_call; the facts are kept in <jobs>/<id>.chain.json, code-checked each)
  2  the sums: the calculations the helpers listed already ran (in their own page); then up to MAX_SUM_ROUNDS brain turns ask for the
     further ones a template field needs (a figure of one document with a figure of another), and CODE runs them through the
     calculator (helpers_call._run_calc: the Office gate, the review ledger, the judge can re-run them)
  3  the fill: ONE brain turn maps facts + sums to the template's fields (JSON only, no tools: a free-form mapping from fact labels
     to field names is not reliable by code), CODE then calls fill_template; a field without a source says 'Not stated'. The file is
     born DRAFT; the judge is queued by the same hand-off the turn's fill uses (judge_call.enqueue_for).

Every brain turn waits on the Priority gate + the quiet start (job_queue.gate_wait): never while she speaks or a reply is in flight.
A failure at any step ends the job with a TRUE line ('The template could not be filled: ...'): ChainStop carries the sentence.
Nothing here writes outside the one outputs folder, and the template is read only from the documents folders (fill_template's own rules).

THE COMPARE JOB (12-16, CRISSA_JOB_COMPARE, default on; 0 = a compare ask is a plain helpers job): a helpers job with compare: true and
the documents of TWO deals (each deal in its own folder, e.g. two practice deals) and no template goes on the same three steps with the
kit's own compare-and-recommend template (written by code into <jobs>/compare-template/ and read from there only): the helpers' facts of
both deals side by side, the sums for each, then ONE brain turn fills the table and a recommendation from those facts and sums only.
The file is born DRAFT and the judge clears it, like any fill. Deal A / deal B are the two folders, named by code.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path

from .home import HOME

ENV = "CRISSA_JOB_CHAIN"
COMPARE_ENV = "CRISSA_JOB_COMPARE"
COMPARE_NAME = "compare_and_recommend.md"
COMPARE_TEMPLATE = """# Compare and recommend: {{deal_a_name}} and {{deal_b_name}}

| Figure | {{deal_a_name}} | {{deal_b_name}} |
| --- | --- | --- |
| Asking price | {{deal_a_price}} | {{deal_b_price}} |
| Units | {{deal_a_units}} | {{deal_b_units}} |
| Occupied units, rent roll | {{deal_a_occupied_rent_roll}} | {{deal_b_occupied_rent_roll}} |
| Occupied units, offering memo | {{deal_a_occupied_memo}} | {{deal_b_occupied_memo}} |
| Annual rent, rent roll | {{deal_a_annual_rent}} | {{deal_b_annual_rent}} |
| Net operating income, T-12 | {{deal_a_noi}} | {{deal_b_noi}} |
| Cap rate on the asking price | {{deal_a_cap_rate}} | {{deal_b_cap_rate}} |
| Loan amount | {{deal_a_loan}} | {{deal_b_loan}} |
| Annual debt service | {{deal_a_debt_service}} | {{deal_b_debt_service}} |
| Debt service coverage (DSCR) | {{deal_a_dscr}} | {{deal_b_dscr}} |
| Lender's DSCR covenant | {{deal_a_covenant}} | {{deal_b_covenant}} |

## Where the memo and the records differ
- {{deal_a_name}}: {{deal_a_differences}}
- {{deal_b_name}}: {{deal_b_differences}}

## What the documents do not state
- {{deal_a_name}}: {{deal_a_not_stated}}
- {{deal_b_name}}: {{deal_b_not_stated}}

## Recommendation
{{recommendation}}

## Reasons
{{reasons}}

## Risks to check before an offer
{{risks}}
"""
MAX_SUM_ROUNDS = 4       # the longest chain the calculator needs is three (equity -> payment -> cap rate / DSCR / cash-on-cash) plus one round to retry a refusal
BULK_ENV = "CRISSA_FILL_BULK_TO_JOB"
BULK_MIN_VALUES = 4
MAX_CALCS = 8
MAX_FACT_CHARS = 14000
SIDE_SUFFIX = ".chain.json"
NOT_STATED = "Not stated"


class ChainStop(Exception):
    """A step that cannot go on: .line is the plain sentence said and kept as the job's line."""

    def __init__(self, line: str):
        super().__init__(line)
        self.line = line


def enabled(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def compare_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(COMPARE_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def is_compare(args) -> bool:
    """A compare job: compare given, no template of the User's own (the User's template wins)."""
    a = args if isinstance(args, dict) else {}
    return (compare_on() and bool(a.get("compare")) and str(a.get("compare")).strip().lower() not in ("0", "false", "no")
            and not str(a.get("template") or a.get("template_path") or "").strip())


def template_of(args) -> str:
    a = args if isinstance(args, dict) else {}
    own = str(a.get("template") or a.get("template_path") or "").strip()
    return own or (COMPARE_NAME if is_compare(a) else "")


def rec_template(rec) -> str:
    """The template a review record was made from, as the person's own file: the open loop's record names it as source_template when its
    template_path is the working copy (a form with blank cells is written through a placeholder twin). Else the record's template_path."""
    r = rec if isinstance(rec, dict) else {}
    return str(r.get("source_template") or r.get("template_path") or "")


def _twins_dir() -> Path:
    """b31 12-28: where an open-loop job keeps the working copy of a blank-cell form, one folder per job (job_queue removes it with the record)."""
    return Path(HOME) / "jobs" / "open-loop-twins"


def _compare_dir() -> Path:
    return Path(HOME) / "jobs" / "compare-template"


def _ensure_compare_template() -> Path:
    """The kit's compare template, written by code into the jobs folder (never a documents folder); its folder is the only root."""
    d = _compare_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / COMPARE_NAME
    try:
        same = p.read_text(encoding="utf-8") == COMPARE_TEMPLATE
    except OSError:
        same = False
    if not same:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(COMPARE_TEMPLATE, encoding="utf-8")
        os.replace(tmp, p)
    return d


def _roots(args):
    return [_ensure_compare_template()] if is_compare(args) else None


def _job_docs(args) -> list:
    a = args if isinstance(args, dict) else {}
    items = a.get("jobs") if isinstance(a.get("jobs"), list) else a.get("briefs")
    return [str(x.get("document") or "").strip() for x in (items or []) if isinstance(x, dict) and str(x.get("document") or "").strip()]


def _folder_of(doc: str) -> str:
    """The deal a document belongs to = the name of the folder it sits in (resolved by read_document's own rules); '' = not found."""
    from . import local_docs
    try:
        src, err = local_docs.resolve_readable_file(doc)
    except Exception:  # noqa: BLE001
        return ""
    return "" if err or src is None else src.parent.name


def _deal_map(args) -> dict:
    """{document file name: its deal's folder name} for a compare job's documents."""
    return {Path(d).name: _folder_of(d) for d in _job_docs(args)}


def deals_of(args) -> list:
    """The deals' folder names, in the order their documents were given."""
    out = []
    for d in _job_docs(args):
        f = _folder_of(d)
        if f and f not in out:
            out.append(f)
    return out


def _deal_keys(args) -> list:
    """The ledger keys of the deals this job's documents belong to (one for an ordinary fill, both for a compare job)."""
    from . import local_docs, review_ledger
    out = []
    for d in _job_docs(args):
        try:
            src, err = local_docs.resolve_readable_file(d)
        except Exception:  # noqa: BLE001
            continue
        if src is not None and not err:
            k = review_ledger.deal_key(str(src))
            if k not in out:
                out.append(k)
    return out


def wants_chain(args) -> bool:
    return enabled() and bool(template_of(args))


def _speak(name: str) -> str:
    try:
        from . import judge_call
        return judge_call._speakable(name)
    except Exception:  # noqa: BLE001
        return re.sub(r"[-_.]+", " ", Path(name).stem).strip() or name


def template_title(args) -> str:
    if is_compare(args):
        return "compare and recommend memo"
    n = Path(template_of(args)).stem
    n = re.sub(r"(?i)^template[ _-]*|[ _-]*template$", "", n)
    return re.sub(r"[-_.]+", " ", n).strip() or "template"


def output_name(args) -> str:
    a = args if isinstance(args, dict) else {}
    raw = str(a.get("output_name") or "").strip()
    if not raw and is_compare(a):
        dl = deals_of(a)
        raw = "compare-and-recommend" + ("-%s-vs-%s" % (dl[0], dl[1]) if len(dl) == 2 else "")
    if not raw:
        raw = template_title(args).replace(" ", "-") + "-filled"
    raw = Path(raw).name
    from . import review_stamp as _rs_mark
    raw = _rs_mark.strip_mark(raw, "job output name")                      # b31 S108: only the review's own write puts CHECKED in a file name
    for ext in (".xlsx", ".docx", ".md", ".txt", ".csv", ".html", ".htm", ".tsv"):
        if raw.lower().endswith(ext):
            raw = raw[: -len(ext)]
    raw = re.sub(r"[^A-Za-z0-9 _.-]", "-", raw).strip(" .-_") or "filled"
    return raw[:100]


def steps_for(args) -> list:
    t = template_title(args)
    return ["Run the sums the %s needs" % t, "Fill the %s as a draft" % t]


def validate(args) -> str:
    """'' = go; else the plain refusal start_background_job returns at once (the brain must not claim a job that cannot run)."""
    a = args if isinstance(args, dict) else {}
    if not wants_chain(a):
        return ""
    from . import local_docs, template_fill
    if not is_compare(a):
        _fix_names(a)
        _add_folder_docs(a)
    if not template_fill.on():
        return "The template tool is switched off here, so a template cannot be filled; nothing was started."
    if is_compare(a):
        missing = [Path(d).name for d in _job_docs(a) if not _folder_of(d)]
        if missing:
            return "The document %s could not be found in the documents folders; nothing was started." % missing[0]
        _record_not_read(a, [Path(x).name for x in _job_docs(a)[read_limit():]])      # a compare job: the same record (S103 mend 1: all of them at CRISSA_READ_EVERY_PAPER = 1)
        n = len(deals_of(a))
        if n != 2:
            return ("A compare needs the documents of two deals, each deal in its own folder; these documents are in %d folder%s, so "
                    "nothing was started." % (n, "" if n == 1 else "s"))
        return ""
    src, err = local_docs.resolve_readable_file(template_of(a))
    if err or src is None:
        return "The template %s could not be found in the documents folders (%s); nothing was started." % (
            Path(template_of(a)).name, str(err or "not found")[:120])
    if src.suffix.lower() not in template_fill.TEMPLATE_EXT:
        return "The template %s is not a kind that can be filled; nothing was started." % src.name
    return ""


# ------------------------------------------------------------------ the facts, kept on disk between steps
def _side(jid: str) -> Path:
    return Path(HOME) / "jobs" / (str(jid) + SIDE_SUFFIX)


def save_facts(jid: str, results: list, held=None) -> int:
    docs, n = [], 0
    for r in results or []:
        facts = [{"fact": f.get("fact", ""), "figure": f.get("figure", ""), "place": f.get("place", ""),
                  "file": f.get("file") or r.get("file") or "",
                  **({"kind": f["kind"]} if f.get("kind") else {}), **({"cut": True} if f.get("cut") else {}),
                  **({"clause": f["clause"]} if f.get("clause") else {}),
                  **({"field": str(f["field"])[:120]} if f.get("field") else {})} for f in (r.get("facts") or [])]
        n += len(facts)
        docs.append({"file": r.get("file") or r.get("document") or "", "facts": facts,
                     "calcs": [{"label": c.get("label", ""), "result": str(c.get("result") or "")[:300]} for c in (r.get("calcs") or [])],
                     "not_found": list(r.get("not_found") or [])[:12], "error": str(r.get("error") or "")[:160],
                     **({"no_text": True} if r.get("no_text") else {}),
                     **({"sha": str(r["sha"])[:64]} if r.get("sha") else {}),      # b31 S108 mend 6: the paper's bytes
                     **({"cut_parts": int(r["cut_parts"])} if r.get("cut_parts") else {}), **({"dropped": int(r["dropped"])} if r.get("dropped") else {}),      # S103 mend 1
                     **({"attachments": [str(x)[:120] for x in r["attachments"]][:30]} if r.get("attachments") else {}),      # S103 mend 1: a mail's attachments, named, never opened      # S103: the reader's count of recognised characters was 0
                     **({"parts": int(r["parts"]), "answered": int(r.get("answered") or 0)} if r.get("parts") else {}),      # S100 mend 3: the numbers not_read decides from
                     # b31: the reader's whole not-found list (never shown; readers_of reads it) and its count of facts that carried nothing
                     **({"not_found_all": list(r.get("not_found_all") or [])[:200]} if len(r.get("not_found_all") or []) > 12 else {}),
                     **({"empty": int(r.get("empty") or 0)} if r.get("empty") else {}),
                     # b31 law-quote: the cited places' own words (a checklist-shaped form only), the facts kept for their quoted words, and
                     # the tracked changes / comments / footnotes of a Word file that was read as accepted
                     **({"words": [dict(w) for w in r["words"] if isinstance(w, dict)]} if r.get("words") else {}),
                     **({"clauses": [dict(w) for w in r["clauses"] if isinstance(w, dict)]} if r.get("clauses") else {}),
                     **({"head": [str(x)[:260] for x in r["head"][:10]]} if r.get("head") else {}),
                     **({"tables": dict(r["tables"])} if isinstance(r.get("tables"), dict) and r["tables"] else {}),     # b31 reader-table
                     **({"promoted": int(r["promoted"])} if r.get("promoted") else {}),
                     **({"fact_field": dict(r["fact_field"])} if isinstance(r.get("fact_field"), dict) and r["fact_field"] else {}),     # b31 S82
                     # b31 S79 (CRISSA_READER_REPLY_KEPT): what each reader part answered, as a record; its text only by the Office rule
                     **({"reply_record": [dict(w) for w in r["reply_record"] if isinstance(w, dict)]} if r.get("reply_record") else {}),
                     **({"reply_text": [str(w) for w in r["reply_text"]]} if r.get("reply_text") else {}),
                     **({"read_as": dict(r["read_as"])} if isinstance(r.get("read_as"), dict) and r.get("read_as") else {})})
    p = _side(jid)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    side = {"docs": docs, "sums": [], "values": {}}
    if held:
        side["held"] = [{"document": str(h.get("document") or "")[:200], "why": str(h.get("why") or "")[:60]} for h in held if isinstance(h, dict)][:40]      # not_read: never started (held for heat)
    tmp.write_text(json.dumps(side), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    return n


def _load(jid: str) -> dict:
    try:
        d = json.loads(_side(jid).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _store(jid: str, d: dict) -> None:
    p = _side(jid)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def _fact_line(doc: dict, f: dict, lab: dict, words: bool) -> str:
    """One fact's line of the facts text (the one function: the first sums ask and the retry's recorded facts both use it)."""
    fig = f.get("figure") or "(no figure)"
    if words and f.get("kind") == "quote" and f.get("figure"):
        fig = '"%s"' % f["figure"]
    return "- %s = %s [%s%s%s]" % (f.get("fact"), fig, _doc_label_head(doc, lab), f.get("place"),
                                   (", clause %s" % f["clause"]) if words and f.get("clause") else "")


def _facts_text(d: dict, deal_by_name: dict | None = None, words: bool = False, docs_as: str | None = None, sums_skip=None, every: str | None = None, info: dict | None = None) -> str:
    """deal_by_name (a compare): {document file name: its deal's folder}, so each DOCUMENT line names its deal first.
    words (b31 law-quote, the fill of a checklist-shaped form only): a fact's place is followed by the clause it stands under, and a
    statement that is the document's own quoted words stands between quotation marks. False = the text of before, to the character.
    docs_as (b31 doc-governs): None = what CRISSA_FILL_DOC_LABELS says; '1' = on, '0' = off. On, and only with words: the documents stand
    in the order of their own dates, each DOCUMENT line carries the document's own title and its own opening lines, and every fact's
    bracket starts with that title.
    sums_skip (b31 row-block, CRISSA_FILL_ROW_SUMS): the positions in d["sums"] whose lines stand with their rows instead; left out here.
    With CRISSA_FILL_LIMIT_SUMS on the SUM lines stand past the cap: they are the last lines of the text, and twenty of them were cut
    off by it, so the brain never saw its own sums (it listed them again, round after round) and the fill never saw the right ones."""
    lines = []
    from . import read_every_paper as _rep0
    if deal_by_name is None and (every if every is not None else _rep0.mode()) == "1":
        d = dict(d, docs=sorted(d.get("docs") or [], key=lambda x: (Path(str(x.get("file") or "?")).name.lower(), str(x.get("file") or ""))))     # S103 mend 1: a fixed order, run to run (the folder's sorted file names), never the brain's list or a thread's finish
    titled = (docs_as if docs_as is not None else doc_labels_mode()) == "1" and words and deal_by_name is None
    lab = doc_labels(d) if titled else {}
    blocks: list = []                                  # b31 S103: one entry per paper (its header, its fact lines, its worked-out and not-found lines)
    for doc in (ordered_docs(d) if titled else (d.get("docs") or [])):
        f = Path(str(doc.get("file") or "?")).name
        blk = {"head": "DOCUMENT %s" % ("%s/%s" % (deal_by_name.get(f) or "?", f) if deal_by_name is not None else f)
               + _doc_title_tail(doc, lab, True), "facts": [], "tail": []}
        lines.append(blk["head"])
        for f in doc.get("facts") or []:
            blk["facts"].append(_fact_line(doc, f, lab, words))
        lines.extend(blk["facts"])
        for c in doc.get("calcs") or []:
            blk["tail"].append("- worked out: %s -> %s" % (c.get("label"), c.get("result")))
        blk["nf"] = None
        if doc.get("not_found"):
            blk["nf"] = "- not found: %s" % "; ".join(doc["not_found"])
            blk["tail"].append(blk["nf"])
        lines.extend(blk["tail"])
        blk["labels"] = [str(x) for x in doc.get("not_found") or []]
        blocks.append(blk)
    n_body = len(lines)
    skip = set(sums_skip or ())
    for i, s in enumerate(d.get("sums") or []):
        if i not in skip:
            lines.append("- %s %s -> %s" % (sum_word(), s.get("label"), s.get("result")))
    t = "\n".join(lines)
    cap = MAX_FACT_CHARS + (DOC_LABELS_EXTRA_CHARS if titled else 0)       # the titles and opening lines cost room: the cap grows by what they cost
    from . import read_every_paper as _rep
    shared = bool(blocks) and (every if every is not None else _rep.mode()) == "1"
    before = None
    if blocks and facts_fit_on():                                      # b31 12-28 (CRISSA_FACTS_FIT_FACTS_FIRST 1): over the cap, the not-found tails go before any fact line
        sums_past = len(lines) > n_body and _sums_past_cap()
        if shared:
            over = sum(len("\n".join([b["head"]] + b["facts"] + b["tail"])) + 1 for b in blocks) > _rep.block_total(len(blocks), cap)
        else:
            over = len("\n".join(lines[:n_body]) if sums_past else t) > cap
        if over:
            before = _fit_measure(blocks, lines[:n_body], cap, shared)
            missing = _fit_missing_count(blocks)
            sum_lines = lines[n_body:]
            lines = []
            for b in blocks:
                b["tail"] = [x for x in b["tail"] if x is not b["nf"]]
                lines.extend([b["head"]] + b["facts"] + b["tail"])
            n_body = len(lines)
            lines.extend(sum_lines)
            t = "\n".join(lines)
    if shared:
        out = _shared_facts_text(blocks, lines[n_body:], cap, info)           # b31 S103: each paper keeps its own share of the room
        if before is not None and every is None:
            _fit_log(before, out, blocks, missing)
        return out
    if len(lines) > n_body and _sums_past_cap():
        body = "\n".join(lines[:n_body])
        out = "\n".join(x for x in (body[:cap] + ("\n[cut]" if len(body) > cap else ""), "\n".join(lines[n_body:])) if x)
    else:
        out = t[:cap] + ("\n[cut]" if len(t) > cap else "")
    if before is not None and every is None:
        _fit_log(before, out, blocks, missing)
    return out


FACTS_FIT_ENV = "CRISSA_FACTS_FIT_FACTS_FIRST"


def facts_fit_on(env=None) -> bool:
    """(CRISSA_FACTS_FIT_FACTS_FIRST, ships 0; b31 12-28.) 1 = a facts block over its cap drops each paper's not-found line first, before any fact line is cut
    (no line is written in its place; the count of labels no paper gave goes to the log row). 0 = the block as it was, to the character."""
    e = os.environ if env is None else env
    return str(e.get(FACTS_FIT_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _job_row(row: dict) -> None:
    """One shape-only log row of a job step. The job's own writer (display_call.set_job_work_log, set by the bridge's job queue start) when there is one;
    else the bridge's own `_log` where the bridge module is loaded in this process (a rig that runs the job code in-process and never starts the queue
    wrote no row at all: the 12-28 rounds sp10 / sp11). Never raises."""
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is None:
            import sys
            eb = sys.modules.get((__package__ or "crissa_bridge") + ".ear_bridge")
            fn = getattr(eb, "_log", None) if eb is not None else None
        if fn is not None:
            fn(row)
    except Exception:  # noqa: BLE001 - a log row is never worth a failed job
        pass


def _fit_missing_count(blocks: list) -> int:
    """How many labels EVERY paper's not-found line has (found in no paper): a count for the log row, never a line of the ask. 0 when a paper has no line.
    Exact string equality of the readers' own labels."""
    if not blocks or any(not b.get("nf") for b in blocks):
        return 0
    return len([x for x in dict.fromkeys(blocks[0].get("labels") or []) if all(x in (b.get("labels") or []) for b in blocks[1:])])


def _fit_measure(blocks: list, body_lines: list, cap: int, shared: bool) -> dict:
    return {"papers": len(blocks), "facts_total": sum(len(b["facts"]) for b in blocks), "chars_before": len("\n".join(body_lines)),
            "tails_dropped": sum(1 for b in blocks if b.get("nf")), "cap": int(cap), "shared": bool(shared)}


def _fit_log(before: dict, out: str, blocks: list, missing: int) -> None:
    """One shape-only row per fitted block (counts; no label, figure or word of a document)."""
    try:
        from collections import Counter
        have = Counter(out.split("\n"))
        shown = 0
        for b in blocks:
            for x in b["facts"]:
                if have[x] > 0:
                    have[x] -= 1
                    shown += 1
        _job_row(dict(before, event="facts_fit_facts_first", facts_shown=shown, chars_after=len(out), labels_in_no_paper=int(missing)))
    except Exception:  # noqa: BLE001
        pass


def _shared_facts_text(blocks: list, sum_lines: list, cap: int, info: dict | None = None, reserve: int = 0) -> str:
    """(CRISSA_READ_EVERY_PAPER = 1.) The facts text with a share of the room for EACH paper: a paper whose lines fit its share is given whole, a
    longer one is cut alone, by whole fact lines (its header, its worked-out and not-found lines stay), and the cut says how many facts of
    that paper are not shown. Every fact line keeps its paper's header and its place. The job's own SUM lines stand last, whole."""
    from . import read_every_paper as _rep
    sizes = [len("\n".join([b["head"]] + b["facts"] + b["tail"])) + 1 for b in blocks]
    total = _rep.block_total(len(blocks), cap) - int(reserve)
    out: list = []
    got = _rep.shares(sizes, total)
    if info is not None:
        info.update(total=total, per_paper=[{"file": b["head"][9:][:80], "chars": z, "share": g, "facts": len(b["facts"])} for b, z, g in zip(blocks, sizes, got)])
    for b, share in zip(blocks, got):
        whole = [b["head"]] + b["facts"] + b["tail"]
        if sum(len(x) + 1 for x in whole) <= share:
            out.extend(whole)
            continue
        fixed = sum(len(x) + 1 for x in [b["head"]] + b["tail"])
        mark = "- [cut] %d more facts of this paper are not shown"
        room = share - fixed - len(mark % 9999) - 1
        keep, used = [], 0
        for x in b["facts"]:
            if used + len(x) + 1 > room:
                break
            keep.append(x)
            used += len(x) + 1
        out.append(b["head"])
        out.extend(keep)
        out.append(mark % (len(b["facts"]) - len(keep)))
        out.extend(b["tail"])
    out.extend(sum_lines)
    return "\n".join(out)


def _set_read_room(template, roots, fields, wt: str) -> dict:
    """CRISSA_READ_EVERY_PAPER report / 1: the facts text's room from the serving brain's window (a loopback GET of its /v1/models) less the rest of the
    fill ask, the reply and a margin; today's cap when the window cannot be read. Returns the numbers for the log row. Never raises."""
    try:
        from . import helpers_call, read_every_paper as _rep
        if _rep.mode() == "0":
            return {}
        other = len(fill_system()) + len(fill_rules(template, roots)) + len(fields_line(fields, template, roots)) + len(printed_user_line(template, roots)) + len(wt or "") + 2000
        info = _rep.room_chars(helpers_call.brain_context_tokens(), other, FILL_QUOTE_TOKENS, MAX_FACT_CHARS + DOC_LABELS_EXTRA_CHARS)
        _rep.set_room(info["chars"] if info.get("ctx_tokens") else None)
        return info
    except Exception:  # noqa: BLE001
        return {}


def _log_read_every_fill(jid: str, d: dict, words: bool, sums_skip, room: dict | None = None) -> None:
    """One row per fill ask (CRISSA_READ_EVERY_PAPER report or 1): per paper its characters and share, the block as it is sent and as 1 gives it."""
    try:
        from . import read_every_paper as _rep
        if _rep.mode() == "0":
            return
        info: dict = {}
        today = len(_facts_text(d, None, words=words, sums_skip=sums_skip, every="0"))
        would = len(_facts_text(d, None, words=words, sums_skip=sums_skip, every="1", info=info))
        _rep.log_fill(jid, info.get("per_paper") or [], today, would, info.get("total") or 0, room)
    except Exception:  # noqa: BLE001
        pass


def calculate_call_date_actions() -> tuple:
    """b31 limit-clean: the calculator's date actions (a sum of one is a source of figures for a limit sum's value)."""
    from . import calculate_call
    return calculate_call.DATE_ACTIONS


def _limit_key_for(c: dict, d: dict) -> str:
    """b31 limit-clean: the identity of a limit_check for this job ('' when the limit sums are off or c is another action)."""
    if not calculate_call_limit_on():
        return ""
    from . import row_block
    return row_block.limit_key(c, [x.get("title") for x in d.get("row_index") or []])


def _limit_figures_key(k: str) -> tuple:
    """b31 limit-direction: (the key of a limit sum without its kind, the kind's direction) for a limit_key of a row's sum; ('', '') for a
    sum that names no row of the template or whose kind is none."""
    from . import calculate_call
    parts = str(k or "").split("|")
    if len(parts) < 7 or not parts[-1].startswith("row:"):
        return "", ""
    return "|".join(parts[:2] + parts[3:]), calculate_call.limit_direction(parts[2])


def _limit_contradicted_note(d: dict, fk: str, label: str, kinds: list) -> None:
    """(b31 S25) What the list's record is told about a contradicted limit (never shown to the fill): d['limit_contradicted_info'] =
    [{row, label, kinds, figures}], once a figures key."""
    try:
        from . import review_call
        e = review_call.limit_contradicted_entry(fk, label, kinds)
        e["fk"] = fk
        if not any(x.get("fk") == fk for x in d.setdefault("limit_contradicted_info", [])):
            d["limit_contradicted_info"].append(e)
    except Exception:  # noqa: BLE001
        pass


def _limit_disagree(d: dict, calcs: list) -> list:
    """b31 limit-direction: one row's figures must not stand with two opposite kinds. A limit sum the job holds, or one just listed, for the
    same row with the same figures and units as another whose kind points the other way (at_most / less_than against at_least / more_than) is
    a contradiction: neither is shown to the fill, the row's keys join the unproven list, d['limit_proof'] counts it with its reason, and
    the sum repair does not ask it again. Returns the calcs that stay (the same list when nothing disagrees; '' key = another action)."""
    if not calcs or not calculate_call_limit_on():
        return calcs
    groups: dict = {}
    for x in d.get("sums") or []:
        fk, dr = _limit_figures_key(x.get("limit_key"))
        if fk and dr:
            groups.setdefault(fk, {"dirs": set(), "keys": set(), "fresh": [], "label": str(x.get("label") or "")})["dirs"].add(dr)
            groups[fk]["keys"].add(str(x["limit_key"]))
    gone = set(d.get("limit_contradicted") or [])
    keep: list = []
    for c in calcs:
        k = _limit_key_for(c, d)
        fk, dr = _limit_figures_key(k)
        if not (fk and dr):
            keep.append(c)
            continue
        if fk in gone:
            d["limit_repeats"] = int(d.get("limit_repeats") or 0) + 1
            continue
        g = groups.setdefault(fk, {"dirs": set(), "keys": set(), "fresh": [], "label": str(c.get("label") or (c.get("args") or {}).get("label") or "")})
        g["dirs"].add(dr)
        g["keys"].add(k)
        g["fresh"].append(c)
        keep.append(c)
    out = keep
    for fk, g in groups.items():
        if len(g["dirs"]) < 2:
            continue
        from . import review_limits
        d.setdefault("limit_contradicted", []).append(fk)
        d.setdefault("limit_unproven_keys", []).extend(sorted(g["keys"]))
        _limit_contradicted_note(d, fk, g["label"], [str(k).split("|")[2] for k in sorted(g["keys"]) if len(str(k).split("|")) > 2])
        review_limits.count_unproven(d, g["label"], "two sums for one row point opposite ways")
        d["sums"] = [x for x in d.get("sums") or [] if str(x.get("limit_key") or "") not in g["keys"]]
        out = [c for c in out if not any(c is f for f in g["fresh"])]
    return out


def _limit_prior_load(d: dict, args: dict, template: str, roots, fields: list, titles: list) -> None:
    """(b31 S17 d) A fix round starts from a held draft: the limit sums that draft's own job made (its record's calcs) are the FIRST round's. d['limit_prior']
    = {figures key: {key, dir, label, result}} for each; {} when there is no held draft, the fix road is off, or the limit sums are. Never raises."""
    d["limit_prior"] = {}
    d.pop("limit_day_prior", None)
    try:
        if not calculate_call_limit_on() or not fix_rows_on() or not quote_job(args):
            return
        rf = held_draft(args, template, roots, fields)
        if rf is None:
            return
        from . import calculate_call, row_block
        for x in (rf["rec"].get("limit_contradicted") or []):          # b31 S25: a limit the held draft's job found contradicted stays named on the next list
            if isinstance(x, dict) and not any(y.get("row") == x.get("row") and y.get("figures") == x.get("figures") for y in d.setdefault("limit_contradicted_info", [])):
                d["limit_contradicted_info"].append(dict(x))
        for x in (rf["rec"].get("calcs") or []):
            a = x.get("args") if isinstance(x, dict) and isinstance(x.get("args"), dict) else {}
            if str(a.get("action") or "").strip().lower() != "limit_check":
                continue
            if calculate_call.limit_dates_on() and (a.get("value_date") or a.get("limit_date")):          # b31 S40: a day relation is carried, not a prior kind
                if _limit_day_row(row_block.limit_key({"action": "limit_check", "label": a.get("label"), "args": a}, titles)):
                    d.setdefault("limit_day_prior", []).append({"label": a.get("label"), "action": "limit_check", "args": dict(a)})
                continue
            k = row_block.limit_key({"action": "limit_check", "label": a.get("label"), "args": a}, titles)
            fk, dr = _limit_figures_key(k)
            if fk and dr and fk not in d["limit_prior"]:
                d["limit_prior"][fk] = {"key": k, "dir": dr, "label": str(a.get("label") or ""), "result": str(x.get("result") or "")}
    except Exception:  # noqa: BLE001 - never worse than today's road
        d["limit_prior"] = {}


def _limit_prior_side(d: dict, first: dict, k: str, dr: str) -> str:
    """(b31 S60) At CRISSA_FILL_LIMIT_DIRECTION 1, for a fresh limit sum (key k, direction dr) that points the other way from the first round's sum: 'fresh'
    when the row's own kind (the chain's direction answer) says the fresh one is right, 'first' when it says the first round's is, '' when the answer
    gives the row no kind for this limit (or the switch is not 1): today's road. Never raises."""
    ldm = _limit_direction()
    if ldm.mode() != "1":
        return ""
    try:
        from . import calculate_call
        pr = str(k).split("|")
        titles = [x.get("title") for x in d.get("row_index") or []]
        title = titles[int(pr[-1][4:])] if pr[-1].startswith("row:") and int(pr[-1][4:]) < len(titles) else None
        if len(pr) > 5 and calculate_call.limit_units_differ({"unit": pr[3], "value_unit": pr[4], "limit_unit": pr[5]}):
            return ""                                              # b31 S65: no acting across units
        rk, _why = ldm.kind_for(d.get("limit_direction"), d.get("limit_direction_unjudged"), title, _float_or_none(pr[1]))
        rdir = calculate_call.limit_direction(rk) if rk != "unknown" else ""
        if not rdir:
            return ""
        return "fresh" if dr == rdir else ("first" if first["dir"] == rdir else "")
    except Exception:  # noqa: BLE001
        return ""


def _limit_prior_refuse(d: dict, calcs: list) -> list:
    """(b31 S17 d, S23 d2) S10's contradiction rule carried ACROSS rounds. A limit sum of a fix round for the SAME row and figures as the first
    round's, with the OPPOSITE direction, makes NEITHER a sum: the fresh one is dropped, the first one is not shown to the fill, both keys join
    the unproven list, d['limit_contradicted'] holds the figures (no later round asks them again), d['limit_proof'] counts it with the two
    kinds named, and d['limit_prior_refused'] keeps the record ({label, kept (the first round's key), refused (this round's key), kinds,
    held}). A kind that has no direction (not one the limit tool allows) is no disagreement: it passes and the call refuses it as before.
    The calcs that stay."""
    prior = d.get("limit_prior") or {}
    if not prior or not calcs:
        return calcs
    keep: list = []
    gone = set(d.get("limit_contradicted") or [])
    for c in calcs:
        k = _limit_key_for(c, d)
        fk, dr = _limit_figures_key(k)
        first = prior.get(fk) if fk else None
        if not first or not dr or first["dir"] == dr:
            keep.append(c)
            continue
        side = _limit_prior_side(d, first, k, dr)                  # b31 S60 (CRISSA_FILL_LIMIT_DIRECTION 1): which sum agrees with the row's own kind
        if side == "fresh":                                        # the first job's sum was turned: the one that agrees is kept, the turned one is not shown
            d.setdefault("limit_prior_replaced", []).append({"label": first["label"], "dropped": first["key"], "kept": k})
            d["sums"] = [x for x in d.get("sums") or [] if str(x.get("limit_key") or "") != first["key"]]
            keep.append(c)
            continue
        d["limit_repeats"] = int(d.get("limit_repeats") or 0) + 1
        if side == "first":                                        # the fresh sum is the turned one: it alone is dropped, nothing cancels
            _silent_drop(d, {"guard": "prior", "round": d.get("limit_round"), "label": str(c.get("label") or first["label"])[:120], "dropped": k,
                             "prior": first["key"], "prior_result": str(first.get("result") or "")[:200]})
            _limit_direction_drop(d, first, k)
            continue
        kinds = [str(first["key"]).split("|")[2], k.split("|")[2]]
        d.setdefault("limit_prior_refused", []).append({"label": first["label"], "kept": first["key"], "refused": k, "kinds": kinds, "held": True})
        _silent_drop(d, {"guard": "prior", "round": d.get("limit_round"), "label": str(c.get("label") or first["label"])[:120], "dropped": k,
                         "prior": first["key"], "prior_result": str(first.get("result") or "")[:200]})      # b31 S50 (data only)
        _limit_direction_drop(d, first, k)                                                                       # b31 S55 (report; data only): which side agrees with the row's kind
        if fk in gone:
            continue
        gone.add(fk)
        from . import review_limits
        d.setdefault("limit_contradicted", []).append(fk)
        d.setdefault("limit_unproven_keys", []).extend([first["key"], k])
        _limit_contradicted_note(d, fk, first["label"], kinds)
        review_limits.count_unproven(d, first["label"], "the first round and the fix round give the same figures opposite kinds (%s, %s)" % tuple(kinds))
        d["sums"] = [x for x in d.get("sums") or [] if str(x.get("limit_key") or "") != first["key"]]
    return keep


def _limit_day_row(k) -> str:
    """b31 S40: the row ('row:N') of a limit_key that is a day relation; '' for any other key."""
    p = str(k or "").split("|")
    return p[-1] if len(p) >= 7 and p[2] == "days" and p[-1].startswith("row:") else ""


def _limit_number_row(k) -> str:
    """b31 S40: the row ('row:N') of a limit_key that is a number limit sum; '' for any other key."""
    p = str(k or "").split("|")
    return p[-1] if len(p) >= 7 and p[2] != "days" and p[-1].startswith("row:") else ""


def _limit_day_rows(d: dict) -> set:
    """b31 S40: the rows for which the chain holds a day relation (a sum of this job, or one carried from the held draft's job)."""
    return {r for r in (_limit_day_row(x.get("limit_key")) for x in d.get("sums") or []) if r}


def _limit_withheld_note(d: dict, label: str, key: str) -> None:
    d.setdefault("limit_withheld", []).append({"label": str(label)[:80], "key": str(key), "reason": "day_relation_stands"})


def _limit_day_withheld(d: dict, c: dict) -> bool:
    """b31 S40 (CRISSA_FILL_LIMIT_DATES): True (and recorded) when c is a number limit sum for a row for which the chain holds a day relation:
    the day relation wins, the number sum is not made. The row is the one the kit already knows (the limit key); no word is read."""
    from . import calculate_call
    if not calculate_call.limit_dates_on():
        return False
    k = _limit_key_for(c, d)
    r = _limit_number_row(k)
    if r and r in _limit_day_rows(d):
        _limit_withheld_note(d, str(c.get("label") or (c.get("args") or {}).get("label") or ""), k)
        return True
    return False


def _limit_day_purge(d: dict) -> None:
    """b31 S40: number limit sums already listed for a row that now holds a day relation are withheld (taken out of d['sums'], recorded)."""
    from . import calculate_call
    if not calculate_call.limit_dates_on():
        return
    rows = _limit_day_rows(d)
    if not rows:
        return
    keep: list = []
    for x in d.get("sums") or []:
        if _limit_number_row(x.get("limit_key")) in rows:
            _limit_withheld_note(d, str(x.get("label") or ""), str(x.get("limit_key") or ""))
        else:
            keep.append(x)
    d["sums"] = keep


def _limit_day_first(calcs: list) -> list:
    """b31 S40: the day relations of a round are run before its number limit sums (the order of the others is kept)."""
    from . import calculate_call
    if not calculate_call.limit_dates_on():
        return calcs
    def isday(c):
        a = c.get("args") if isinstance(c.get("args"), dict) else {}
        return str(c.get("action") or "").strip().lower() == "limit_check" and bool(a.get("value_date") or a.get("limit_date"))
    return sorted(calcs, key=lambda c: 0 if isday(c) else 1)


def _limit_day_carry(d: dict) -> None:
    """b31 S40: a fix round is given the chain's day relation for a row as the held draft's job made it (d['limit_day_prior'], from the record's calcs):
    it joins d['sums'] (marked carried) with the sentence worked out again, so the row's block shows it without a new ask."""
    prior = d.pop("limit_day_prior", None) or []
    if not prior:
        return
    from . import helpers_call, row_block
    titles = [x.get("title") for x in d.get("row_index") or []]
    held = _limit_keys_held(d)
    for c in prior:
        k = row_block.limit_key(c, titles)
        if not k or k in held:
            continue
        std = row_block.standard_for(d.get("row_index"), str(c.get("label") or ""))
        a = {x: y for x, y in c["args"].items() if x != "limit_kind"}
        r = helpers_call._run_calc({"label": c.get("label"), "action": "limit_check", "args": dict(a, **({"standard": std} if std else {}))})
        if not r or str(r.get("result") or "").startswith(_NO_RUN):
            continue
        d.setdefault("sums", []).append({"label": r.get("label", ""), "result": str(r["result"])[:600], "limit_key": k, "carried": True})
        held.add(k)


def _limit_keys_held(d: dict) -> set:
    """b31 limit-clean: the limit sums the job holds and the ones that failed the proof."""
    return {str(x["limit_key"]) for x in d.get("sums") or [] if x.get("limit_key")} | set(d.get("limit_unproven_keys") or [])


def calculate_call_limit_dates_on() -> bool:
    """b31 S41: CRISSA_FILL_LIMIT_DATES (with the limit sums on)."""
    from . import calculate_call
    return calculate_call.limit_dates_on()


def calculate_call_limit_on() -> bool:
    """b31 row-block: CRISSA_FILL_LIMIT_SUMS (the calculator's limit action is on)."""
    from . import calculate_call
    return calculate_call.limit_actions_on()


def _sums_past_cap() -> bool:
    """b31 row-block: with the limit sums on (a job then makes a sum for most rows, twenty in all) the SUM lines are not cut by the facts cap.
    b31 limit-clean: the same with the date sums on (a date sum stood among the last lines and was cut as well).
    b31 S54: the same with the Period-join sums on (they stand among the last lines too)."""
    from . import calculate_call, typed_rows
    return calculate_call.limit_actions_on() or calculate_call.date_actions_on() or typed_rows.period_join_sums_on()


DOC_LABELS_ENV = "CRISSA_FILL_DOC_LABELS"
DOC_LABELS_EXTRA_CHARS = 5000    # b31 doc-governs: room added to the facts cap when the documents are named (measured over the stored runs: the facts grow by 3 to 4.5 thousand characters)
DOC_LABEL_CHARS = 32      # a bracket names its document by at most this many characters of its title


def doc_labels_mode(env=None) -> str:
    """(CRISSA_FILL_DOC_LABELS, code default 0; b31 12-24 doc-governs.) For a job that kept the documents' own words: 1 = the documents
    stand in the order of their own dates, each DOCUMENT line carries the document's own title (and, in the facts, its own opening lines
    as written), and each fact's and each words line's bracket starts with that title, so an amendment's 'clause 2' cannot read as the
    lease's; report = the same is worked out and its size written to the job file (doc_labels), the ask is unchanged; 0 = the ask of
    before, to the character. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(DOC_LABELS_ENV, "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_DATE_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(%s)\s*,?\s+(\d{4})\b" % "|".join(_MONTHS), re.I)
_DATE_MDY = re.compile(r"\b(%s)\s+(\d{1,2})(?:st|nd|rd|th)?\s*,\s*(\d{4})\b" % "|".join(_MONTHS), re.I)
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _first_date(lines) -> tuple | None:
    """(year, month, day) of the first date a document's opening lines write, in the forms '9 September 2024', 'September 9, 2024' and
    '2024-09-09' (a form's reading, not a meaning); None when it writes none."""
    for ln in lines or []:
        hits = []
        for m in _DATE_DMY.finditer(ln):
            hits.append((m.start(), (int(m.group(3)), _MONTHS.index(m.group(2).lower()) + 1, int(m.group(1)))))
        for m in _DATE_MDY.finditer(ln):
            hits.append((m.start(), (int(m.group(3)), _MONTHS.index(m.group(1).lower()) + 1, int(m.group(2)))))
        for m in _DATE_ISO.finditer(ln):
            hits.append((m.start(), (int(m.group(1)), int(m.group(2)), int(m.group(3)))))
        if hits:
            return min(hits)[1]
    return None


def _norm_line(x: str) -> str:
    return " ".join(str(x).lower().split())


def doc_labels(d: dict) -> dict:
    """{file name: {'title': the document's own first line that no other document shares, cut at 80, '' when it has none; 'label':
    the short label for a bracket (the title; the title and the file name when two documents share a title; the file name when there is
    no title); 'open': the opening lines, verbatim, without a line another document also opens with (a banner printed on every page
    of several)}}. Found by position: the lines a document writes above its first numbered line (helpers_call.document_head)."""
    docs = d.get("docs") or []
    count: dict = {}
    for doc in docs:
        for ln in {_norm_line(x) for x in (doc.get("head") or [])}:
            count[ln] = count.get(ln, 0) + 1
    out: dict = {}
    for doc in docs:
        name = Path(str(doc.get("file") or "?")).name
        own = [str(x) for x in (doc.get("head") or []) if count.get(_norm_line(x), 0) < 2 or len(docs) < 2]
        out[name] = {"title": own[0][:80].strip() if own else "", "open": own}
    seen: dict = {}
    for v in out.values():
        seen[v["title"].lower()] = seen.get(v["title"].lower(), 0) + 1
    for name, v in out.items():
        if not v["title"]:
            v["label"] = name
        elif seen[v["title"].lower()] > 1:
            v["label"] = "%s (%s)" % (v["title"], name)
        else:
            v["label"] = v["title"]
    return out


def ordered_docs(d: dict) -> list:
    """The job's documents in the order of their own dates where each writes one in its opening lines; a document that writes none keeps
    the place it had when read (the dated ones fill the dated places in date order). A stable order."""
    docs = list(d.get("docs") or [])
    dated = [(i, _first_date(x.get("head"))) for i, x in enumerate(docs)]
    slots = [i for i, dt in dated if dt]
    order = [docs[i] for i, _ in sorted(((i, dt) for i, dt in dated if dt), key=lambda t: (t[1], t[0]))]
    out = list(docs)
    for slot, doc in zip(slots, order):
        out[slot] = doc
    return out


def _doc_label_head(doc: dict, lab: dict) -> str:
    """'<title>: ' for a bracket; '' when the labels are off (lab empty) or the document has none."""
    v = lab.get(Path(str(doc.get("file") or "?")).name)
    if not (v and v.get("title")):
        return ""
    lb = v["label"]
    if len(lb) > DOC_LABEL_CHARS:                       # the bracket's label is the title's first words; the DOCUMENT line holds it whole
        cut = lb[:DOC_LABEL_CHARS]
        if lb[DOC_LABEL_CHARS] != " ":                  # the cut falls inside a word: drop the part word
            cut = cut.rsplit(" ", 1)[0]
        lb = cut.rstrip(" ,;:-") or lb[:DOC_LABEL_CHARS]
        if "(" in v["label"] and v["label"].endswith(")"):
            lb += " " + v["label"][v["label"].rindex("("):]
    return "%s: " % lb


def _doc_title_tail(doc: dict, lab: dict, opening: bool) -> str:
    """What follows 'DOCUMENT <file>': the document's own title, and in the facts its own opening lines as written."""
    v = lab.get(Path(str(doc.get("file") or "?")).name)
    if not v or not v.get("title"):
        return ""
    t = ' - titled "%s"' % v["title"]
    rest = v["open"][1:]
    if opening and rest:
        t += "; its own opening lines, as written: %s" % " / ".join('"%s"' % x for x in rest)
    return t


MAX_WORDS_CHARS = 12000
WORDS_HEAD = ("THE DOCUMENTS' OWN WORDS at the places the facts cite (each line: the place and the clause it stands under, then the text "
              "exactly as the document writes it):")


def _words_text(d: dict, docs_as: str | None = None) -> str:
    """The cited places' own words, one line a place, per document (helpers_call.place_words; kept in the job's fact file). '' when the
    job kept none. Cut at MAX_WORDS_CHARS at a line end, and the cut is said."""
    lines: list = []
    named = 0           # (the foreman, 12-24) the characters the documents' titles add: they do not use the cap either, so naming a document never cuts a place's words
    titled = (docs_as if docs_as is not None else doc_labels_mode()) == "1"
    lab = doc_labels(d) if titled else {}
    for doc in (ordered_docs(d) if titled else (d.get("docs") or [])):
        ws = [w for w in (doc.get("words") or []) if isinstance(w, dict) and str(w.get("text") or "").strip()]
        if not ws:
            continue
        lines.append("DOCUMENT %s" % Path(str(doc.get("file") or "?")).name + _doc_title_tail(doc, lab, False))
        named += len(_doc_title_tail(doc, lab, False)) + len(_doc_label_head(doc, lab)) * len(ws)
        for w in ws:
            lines.append("[%s%s%s] %s" % (_doc_label_head(doc, lab), w.get("place"), (", clause %s" % w["clause"]) if w.get("clause") else "", " ".join(str(w["text"]).split())))
    if not lines:
        return ""
    out, used = [WORDS_HEAD], len(WORDS_HEAD)
    room = MAX_WORDS_CHARS + named + sum(int((doc.get("tables") or {}).get("added") or 0) for doc in d.get("docs") or []
                                 if isinstance(doc.get("tables"), dict) and doc["tables"].get("shown"))     # b31 reader-table: the rows carried by code do not use the cap
    for ln in lines:
        if used + len(ln) + 1 > room:
            out.append("[cut: the words of the further places are not shown]")
            break
        out.append(ln)
        used += len(ln) + 1
    return "\n".join(out)


def read_as_lines(d: dict) -> list:
    """One line per Word file of this job that was read as accepted ('<file>: read as accepted; N tracked changes, M comments not
    shown.'), for the filled file's face and the job's result. [] when no document had any."""
    try:
        from . import helpers_call
        out = []
        for doc in d.get("docs") or []:
            if isinstance(doc.get("read_as"), dict) and doc["read_as"]:
                ln = helpers_call.read_as_line(Path(str(doc.get("file") or "?")).name, doc["read_as"])
                if ln:
                    out.append(ln)
        return out
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------ the whole clauses a checklist row points to (b31 clause-whole, S1)
WHOLE_HEAD = ("THE WHOLE CLAUSES THE CHECKLIST'S ROWS POINT TO. Each line is a numbered clause of a document exactly as that document writes it, with "
              "every sub-clause under it. After a row's own clauses come the clauses they name by number, the document's own definition of a "
              "capitalised term the row's printed text uses, and the clauses that use that term, each marked in brackets. What a row's clauses "
              "state is stated, whether or not a fact names it; a clause listed under an earlier row is not repeated:")


def clause_whole_for_job(d: dict, args: dict, template: str, roots, fields: list, show: bool, only_fields=None, with_sums: bool = False) -> tuple:
    """(text, shown) for a quote job. The documents are read again (the readers' own call), the checklist's rows come from the template,
    and helpers_call.clause_whole picks each row's whole clauses by structure. The job file records what was shown (clause_whole: per row
    the pointed clauses, the labels shown, the ones dropped by the cap; clause_shown: the numbered lines of each document that stand whole
    among what the fill is shown, for the checker). show False = counted and recorded only, the ask is not changed. ('', {}) on any trouble.
    b31 row-block: only_fields (the row-fix ask) = only the rows that hold one of these fields, as ONE block with the same caps; what it shows
    is recorded as clause_whole_rows / clause_shown_rows (nothing but the clause lines goes to that ask, so no place's words count as shown),
    and the first fill's record is left alone. with_sums (CRISSA_FILL_ROW_SUMS) = each sum whose label names a row stands in that row's block
    (row_block.place); the rows' sums are counted on the job (row_sums)."""
    try:
        from . import helpers_call as hc, local_docs, review_call
        units: list = []
        for doc in _job_docs(args):
            path, err = local_docs.resolve_readable_file(doc, roots=roots, read_outputs=True)
            if err or path is None:
                continue
            try:
                units += review_call.units_of(path, {})
            except Exception:  # noqa: BLE001
                continue
        rows = review_call.template_rows(template, fields, roots)
        if only_fields is not None:
            only = set(only_fields)
            rows = [r for r in rows if any(f in only for _c, f in r.get("fields") or [])]
        sums = None
        if with_sums and rows:
            from . import row_block
            sums = row_block.place(d.get("sums") or [], [r["title"] for r in rows])
            d["row_sums"] = {"placed": len(sums["placed_idx"]), "unplaced": len(sums["unplaced"]), "unplaced_labels": sums["unplaced"][:20],
                             "placed_idx": sums["placed_idx"], "rows": sums["counts"]}
        if not rows or (not units and not sums):
            return "", {}
        names = [Path(str(x.get("file") or "?")).name for x in (ordered_docs(d) if doc_labels_mode() == "1" else (d.get("docs") or []))]
        order = names[::-1] if doc_labels_mode() == "1" else names           # the newest governing document first, where its own dates give the order
        facts = [(Path(str(x.get("file") or "?")).name, f) for x in d.get("docs") or [] for f in x.get("facts") or []]
        _ifs_on = _in_force_shown().on()              # b31 in-force-shown (CRISSA_FILL_IN_FORCE_SHOWN): a later document's clause that names the pointed clause stands first
        _judge = _later_effect_judge(d, args, template, roots, fields) if _ifs_on else None      # b31 S33 (CRISSA_FILL_LATER_EFFECT): the brain's reading of what each later clause does
        whole = (hc.clause_whole(rows, units, facts, order, in_force=True, **({"judge": _judge} if _judge is not None else {})) if _ifs_on else hc.clause_whole(rows, units, facts, order)) if units else {"rows": [], "shown": {}, "chars": 0, "cut": False}
        words = {Path(str(x.get("file") or "?")).name: x.get("words") or [] for x in d.get("docs") or []} if only_fields is None else {}
        shown = hc.shown_clause_labels(units, words, whole if show else None)
        _k = "_rows" if only_fields is not None else ""
        d["clause_whole" + _k] = {"shown_in_ask": bool(show), "chars": whole["chars"], "cut": whole["cut"], "rows": [
            dict({"title": r["title"][:60], "pointed": r["pointed"][:12], "labels": [b["label"] for b in r["blocks"]][:40],
                  "see": [x["label"] for x in r["see"]][:20], "dropped": [(x["file"], x["label"], x["kind"]) for x in r["dropped"]][:20]},
                 **({"later_first": [(b["file"], b["label"]) for b in r["blocks"] if b.get("kind") == "changer"][:6]} if _ifs_on else {})) for r in whole["rows"]]}
        d["clause_shown" + _k] = shown
        if struck_shown_on() and show:                        # b31 nda-holds (row 11): a pointed clause the accepted text no longer has, struck in full, is said so in the row's block
            _st = struck_clauses(_job_docs(args), roots)
            for r in whole["rows"]:
                _hit = [(f, lb) for f, lb in struck_under(_st, r["pointed"]) if lb not in {b["label"] for b in r["blocks"]}]
                if _hit:
                    r["struck"] = _hit
        if sums is not None and sums["by_row"]:
            _text = _whole_text(d, whole if (show and whole["chars"]) else {"rows": []}, sums["by_row"], [r["title"] for r in rows])
        else:
            _text = _whole_text(d, whole) if show and whole["chars"] else ""
        try:        # b31 S31: the record keeps the facts of the block that was shown (data only; the ask, the lists and the stamps are not touched)
            d["clause_whole" + _k]["block_chars"] = len(_text)
            d["clause_whole" + _k]["later_left_out"] = len({(x["file"], x["label"]) for r in whole["rows"] for x in r["dropped"] if x.get("kind") == "changer"})
        except Exception:  # noqa: BLE001
            pass
        return _text, shown
    except Exception:  # noqa: BLE001 - the ask stands as it was
        return "", {}


def _whole_text(d: dict, whole: dict, sums: dict | None = None, order: list | None = None) -> str:
    """The block of whole clauses, row by row. b31 row-block: sums = {row title: [SUM lines]} (CRISSA_FILL_ROW_SUMS) puts each row's sums at the
    end of its block (a row with sums and no clauses gets a block of its own, in the template's order); with no clauses at all the head
    is the sums' own. None = the text of before, to the character."""
    sums = sums or {}
    clauses = any(r["blocks"] or r["see"] or r["dropped"] or r.get("struck") for r in whole["rows"])
    out = [(WHOLE_HEAD + (_row_block().SUMS_TAIL if sums else "")) if clauses else _row_block().SUMS_HEAD]
    rows = list(whole["rows"])
    have = {r["title"] for r in rows}
    rows += [{"title": t, "blocks": [], "see": [], "dropped": []} for t in (order or []) if t in sums and t not in have]
    for r in rows:
        if not r["blocks"] and not r["see"] and not r["dropped"] and not sums.get(r["title"]) and not r.get("struck"):
            continue
        out.append("ROW %s" % r["title"])
        last = None
        for b in r["blocks"]:
            if b["file"] != last:
                last = b["file"]
                out.append("DOCUMENT %s" % b["file"])
            how = {"named": "[named by clause %s] " % b["by"], "definition": '[definition of "%s"] ' % b["by"], "uses": '[uses "%s"] ' % b["by"]}.get(b["kind"], "")
            if b.get("note"):                                         # b31 in-force-shown: facts about which document names which
                how = b["note"] + " "
            out.append("%s%s" % (how, " ".join(str(b["text"]).split())))     # a clause's line starts with its own number
        for sf, sl in r.get("struck") or []:                       # b31 nda-holds (row 11): only with CRISSA_FILL_STRUCK_SHOWN
            out.append("[clause %s of %s %s]" % (sl, sf, STRUCK_MARK[1:-1]))
        if r["see"]:
            out.append("(also points to, listed under an earlier row: %s)" % ", ".join(sorted({x["label"] for x in r["see"]})[:12]))
        _lost = [x for x in r["dropped"] if x.get("kind") != "changer"]
        if _lost:
            out.append("[not shown, past the size limit: %s]" % ", ".join(sorted({x["label"] or "?" for x in _lost})[:12]))
        out.extend(sums.get(r["title"]) or [])
    _later = sorted({(x["file"], x["label"]) for r in rows for x in r["dropped"] if x.get("kind") == "changer"})
    if _later:                                                     # b31 S27 (CRISSA_FILL_IN_FORCE_SHOWN): pairs dropped whole from the end, said once
        out.append("[%d later clause%s not shown, past the size limit]" % (len(_later), "" if len(_later) == 1 else "s"))
    return "\n".join(out)


def _row_block():
    from . import row_block
    return row_block


def _in_force_shown():
    from . import in_force_shown
    return in_force_shown


def _later_effect():
    from . import later_effect
    return later_effect


def _later_effect_judge(d: dict, args: dict, template: str, roots, fields: list):
    """(b31 S33 / S35, CRISSA_FILL_LATER_EFFECT report | 1; None at 0) The callable clause_whole gives the units (a later clause toward an earlier document)
    the later documents hold: it asks the brain ONCE per unit in this chain (a unit already in the job's record, or in the held draft's record of a fix round, is never asked again),
    keeps every answer in the job's record (later_effect; later_effect_would at report, later_effect_dropped at 1; later_effect_cost) and returns
    the judged pairs. It never raises: a failed ask leaves every pair of it 'unclear' and the job goes on."""
    le = _later_effect()
    if le.mode() == "0":
        return None

    def judge(cands: list):
        try:
            prior = le.plain(d.get("later_effect"))
            if not prior and fix_rows_on():                       # a fix round is a new job: the held draft's record has what the first fill's chain judged
                try:
                    _hd = held_draft(args, template, roots, fields)
                    prior = le.plain(((_hd or {}).get("rec") or {}).get("later_effect"))
                except Exception:  # noqa: BLE001
                    prior = []
            new, cost = le.judge(cands, prior, lambda sysm, usr, rfmt: _ask(sysm, usr, label="later-effect", max_tokens=le.ANSWER_TOKENS, response_format=rfmt))
            allr = prior + new
            d["later_effect"] = allr
            _c = d.get("later_effect_cost") or {"calls": 0, "chars": 0, "pairs": 0}
            d["later_effect_cost"] = {k: int(_c.get(k, 0)) + int(cost.get(k, 0)) for k in ("calls", "chars", "pairs")}
            d.pop("later_effect_would", None)
            d.pop("later_effect_dropped", None)
            d["later_effect_would" if le.mode() == "report" else "later_effect_dropped"] = le.would_drop(allr)
            return le.judged_map(le.records(dict(d, later_effect=allr)) if le.subject_mode() == "1" else allr)      # b31 12-28: at 1 the subject pairs of the chain stand beside them
        except Exception:  # noqa: BLE001 - the ask stands as it was; at 1 no pair is judged, so none stands
            return {}
    judge.unjudged = d.setdefault("later_effect_unjudged", [])        # b31 S35: the readers append each unit they met with no judgement (data only)
    return judge


def _row_card():
    from . import row_card
    return row_card


def _row_card_run(d: dict, args: dict, template: str, roots, fields: list, own: bool = False) -> None:
    """(b31 S43, CRISSA_FILL_ROW_CARD report; nothing at 0) The card of the checklist's rows: asked of the brain once for a chain, before the first sums
    ask; a row the job record or the held draft's record (a fix round) already holds is never asked again. Kept in the job's record (row_card,
    row_card_unjudged, row_card_cost). own (b31 12-28, CRISSA_FILL_SUBJECT_PAIRS 1 with the card switch at 0): the card is made for the subject pairs alone and kept under its
    own keys (row_card_subject, row_card_subject_unjudged, row_card_subject_cost), so no other rule that reads row_card sees it. Never raises: a failed ask leaves its rows unjudged and the job goes on."""
    rc = _row_card()
    if (rc.mode() != "report" and not own) or (rc.mode() == "report" and own) or is_compare(args):
        return
    _k, _ku, _kc = ("row_card_subject", "row_card_subject_unjudged", "row_card_subject_cost") if own else ("row_card", "row_card_unjudged", "row_card_cost")
    try:
        from . import helpers_call as hc, local_docs, review_call
        rows = review_call.template_rows(template, fields, roots)
        if not rows:
            return
        views = [rc.row_view(r) for r in rows]
        prior, prior_unj = list(d.get(_k) or []), list(d.get(_ku) or [])
        if not prior and not prior_unj and fix_rows_on():           # a fix round is a new job: the held draft's record has the first fill's card
            try:
                _hd = held_draft(args, template, roots, fields)
                _rec = (_hd or {}).get("rec") or {}
                prior, prior_unj = list(_rec.get(_k) or []), list(_rec.get(_ku) or [])
            except Exception:  # noqa: BLE001
                prior, prior_unj = [], []
        cat: list = []
        if rc.todo(views, prior, prior_unj):
            units: list = []
            for doc in _job_docs(args):
                path, err = local_docs.resolve_readable_file(doc, roots=roots, read_outputs=True)
                if err or path is None:
                    continue
                try:
                    units += review_call.units_of(path, {})
                except Exception:  # noqa: BLE001
                    continue
            names = [Path(str(x.get("file") or "?")).name for x in (ordered_docs(d) if doc_labels_mode() == "1" else (d.get("docs") or []))]
            cat = rc.catalog(units, names)
        new, unj, cost = rc.run(views, cat, prior, prior_unj, lambda sysm, usr, rfmt: _ask(sysm, usr, label="row-card", max_tokens=rc.ANSWER_TOKENS, response_format=rfmt))
        d[_k] = prior + new
        d[_ku] = prior_unj + unj
        d[_kc] = cost
    except Exception:  # noqa: BLE001 - the sums go on as they were
        return


def _subject_card_run(d: dict, args: dict, template: str, roots, fields: list) -> None:
    """(b31 12-28) ONE switch is the cure: at CRISSA_FILL_SUBJECT_PAIRS 1 with the card switch off, the card is made for the subject pairs alone. Only a job that
    can have a pair: a checklist-shaped form (quote_job: the template's printed table cells, the structure the fill already tests). A finance job makes no call."""
    if _later_effect().subject_mode() == "1" and _later_effect().mode() != "0" and _in_force_shown().on() and quote_job(args):
        _row_card_run(d, args, template, roots, fields, own=True)


def _subject_pairs_run(d: dict, args: dict, template: str, roots, fields: list) -> bool:
    """(b31 12-28, CRISSA_FILL_SUBJECT_PAIRS report | 1; nothing at 0) The SUBJECT UNITS of the chain (a later clause the row card lists beside clauses of an
    earlier, tied document, which names none of them by number) asked of the brain once, from a closed list; a unit the job record or the held draft's record
    (a fix round) already holds is never asked again. Needs the row card (CRISSA_FILL_ROW_CARD report) and the in-force and later-effect switches on.
    Kept in the job's record: later_effect_subject, later_effect_subject_cost, subject_pairs_would. Never raises: a failed ask leaves its units unclear.
    Returns True when the record changed."""
    le = _later_effect()
    if le.subject_mode() == "0" or le.mode() == "0" or not _in_force_shown().on() or is_compare(args) or not quote_job(args) or not (d.get("row_card") or d.get("row_card_subject")):
        return False
    try:
        from . import helpers_call as hc, local_docs, review_call
        prior = list(d.get("later_effect_subject") or [])
        if not prior and fix_rows_on():
            try:
                _hd = held_draft(args, template, roots, fields)
                _rec = (_hd or {}).get("rec") or {}
                prior = list(_rec.get("later_effect_subject") or [])
            except Exception:  # noqa: BLE001
                prior = []
        units: list = []
        for doc in _job_docs(args):
            path, err = local_docs.resolve_readable_file(doc, roots=roots, read_outputs=True)
            if err or path is None:
                continue
            try:
                units += review_call.units_of(path, {})
            except Exception:  # noqa: BLE001
                continue
        if not units:
            return False
        ctx = _in_force_shown().context(units)
        names = [Path(str(x.get("file") or "?")).name for x in (ordered_docs(d) if doc_labels_mode() == "1" else (d.get("docs") or []))]
        order = names[::-1] if doc_labels_mode() == "1" else names
        files = [f for f in order if f in ctx[0]] + [f for f in ctx[0] if f not in order]
        cands = le.subject_candidates(ctx, files, d.get("row_card") or d.get("row_card_subject"))
        defs = {f: hc._wh_defs(ctx[0].get(f) or []) for f in files}
        new, cost = le.judge_subject(cands, prior, defs, lambda sysm, usr, rfmt: _ask(sysm, usr, label="later-effect-subject", max_tokens=le.SUBJECT_ANSWER_TOKENS, response_format=rfmt))
        allr = prior + new
        d["later_effect_subject"] = allr
        _c = d.get("later_effect_subject_cost") or {"calls": 0, "chars": 0, "pairs": 0}
        d["later_effect_subject_cost"] = {k: int(_c.get(k, 0)) + int(cost.get(k, 0)) for k in ("calls", "chars", "pairs")}
        d["subject_pairs_would"] = le.subject_would(allr)
        return True
    except Exception:  # noqa: BLE001 - the chain goes on as it was
        return False


def _limit_direction():
    from . import limit_direction
    return limit_direction


def _job_units(args: dict, roots) -> list:
    """(b31 S55) The reading units of every document the job was given (those that cannot be read are left out). Never raises."""
    from . import local_docs, review_call
    units: list = []
    for doc in _job_docs(args):
        try:
            path, err = local_docs.resolve_readable_file(doc, roots=roots, read_outputs=True)
            if err or path is None:
                continue
            units += review_call.units_of(path, {})
        except Exception:  # noqa: BLE001
            continue
    return units


def _limit_direction_run(jid: str, d: dict, args: dict, template: str, roots, fields: list) -> None:
    """(b31 S55, CRISSA_FILL_LIMIT_DIRECTION report | 1; nothing at 0) Which way each checklist row's limit runs, asked of the brain once for a chain, before the
    first sums ask: for each row whose printed standard holds a number, the limit, what a clause counts, a number that meets, one that fails, and whether the
    limit itself meets; code derives the kind. A row the job record or the held draft's record (a fix round) already holds is never asked again. Kept in the
    job's record (limit_direction, limit_direction_unjudged, limit_direction_cost); value 1 acts on it in the sums (b31 S60: _limit_direction_apply). Never raises: a failed ask leaves its rows unjudged and the job goes on."""
    ldm = _limit_direction()
    if not ldm.on() or is_compare(args):
        return
    try:
        from . import review_call, row_card
        rows = review_call.template_rows(template, fields, roots)
        if rows:
            views = ldm.row_views(rows)
            prior, prior_unj = list(d.get("limit_direction") or []), list(d.get("limit_direction_unjudged") or [])
            if not prior and not prior_unj and fix_rows_on():           # a fix round is a new job: the held draft's record has the first fill's answer
                try:
                    _rec = (held_draft(args, template, roots, fields) or {}).get("rec") or {}
                    prior, prior_unj = list(_rec.get("limit_direction") or []), list(_rec.get("limit_direction_unjudged") or [])
                except Exception:  # noqa: BLE001
                    prior, prior_unj = [], []
            card = {row_card.row_key(r): r for r in d.get("row_card") or [] if isinstance(r, dict)}
            pend = ldm.todo(views, prior, prior_unj)
            units = _job_units(args, roots) if pend and any((card.get(row_card.row_key(v)) or {}).get("clauses") for _n, v in pend) else []
            new, unj, cost = ldm.run(views, lambda v: ldm.clause_texts(units, (card.get(row_card.row_key(v)) or {}).get("clauses")) if units else [], prior, prior_unj,
                                     lambda sysm, usr, rfmt: _ask(sysm, usr, label="limit-direction", max_tokens=ldm.ANSWER_TOKENS, response_format=rfmt))
            d["limit_direction"] = prior + new
            d["limit_direction_unjudged"] = prior_unj + unj
            d["limit_direction_cost"] = cost
        if d.get("limit_direction") or d.get("limit_direction_unjudged"):
            _store(jid, d)
    except Exception:  # noqa: BLE001 - the sums go on as they were
        return


def _limit_direction_would(d: dict, calcs: list, rnd: int, cut: bool = False) -> None:
    """(b31 S55, report | 1; DATA ONLY) d['limit_direction_would'] gets one line for every number limit sum the brain lists in a sums answer: the row's derived
    kind against the listed kind (agree / would_override / unknown / no_row). Nothing is read by any ask; nothing acts. cut=True: the sums the calculation cap
    cut from the round's tail (b31 S60), each line marked cut. Never raises."""
    ldm = _limit_direction()
    if not ldm.on():
        return
    try:
        from . import row_block
        titles = [x.get("title") for x in d.get("row_index") or []]
        for c in calcs:
            a = c.get("args") if isinstance(c, dict) and isinstance(c.get("args"), dict) else {}
            if str(c.get("action") or "").strip().lower() != "limit_check" or a.get("value") in (None, "") or a.get("limit") in (None, ""):
                continue
            k = row_block.match_row(str(c.get("label") or a.get("label") or ""), titles)
            n = lambda v: _float_or_none(v)  # noqa: E731
            line = ldm.would(d.get("limit_direction"), d.get("limit_direction_unjudged"),
                             {"label": c.get("label") or a.get("label"), "title": titles[k] if k is not None else None,
                              "value": n(a.get("value")), "limit": n(a.get("limit")), "kind": a.get("limit_kind"),
                              "unit": a.get("unit"), "value_unit": a.get("value_unit"), "limit_unit": a.get("limit_unit")})
            line["round"] = rnd
            line["limit_key"] = row_block.limit_key(c, titles)
            if cut:
                line["cut"] = True
            if len(d.setdefault("limit_direction_would", [])) < 300:
                d["limit_direction_would"].append(line)
    except Exception:  # noqa: BLE001
        return


def _limit_direction_apply(d: dict, calcs: list) -> list:
    """(b31 S60, CRISSA_FILL_LIMIT_DIRECTION 1; nothing at 0 and report) The acting road. A number limit sum whose label names a row of the template, whose row's
    answer holds the sum's limit with a derived kind, and whose listed kind points the OPPOSITE way from it (at_most / less_than against at_least / more_than; b31 S65: a difference of strictness alone or two units the calculator does not read as one never acts, each is recorded: limit_direction_strictness, limit_direction_unit), is run with the ROW's kind: its args take it, the
    brain's own kind is kept beside it (d['limit_direction_applied'] = [{label, row, listed, used}]) and the result line says so (_run_guarded_calc). A sum
    with no row, a row with no kind, a limit the answer does not hold, a day relation or a kind of no meaning is left as listed. Returns the calcs that
    were changed. The one function of the sums step and the sum repair. Never raises."""
    ldm = _limit_direction()
    if ldm.mode() != "1" or not calcs:
        return []
    done: list = []
    try:
        from . import row_block
        titles = [x.get("title") for x in d.get("row_index") or []]
        for c in calcs:
            a = c.get("args") if isinstance(c, dict) and isinstance(c.get("args"), dict) else {}
            if str(c.get("action") or "").strip().lower() != "limit_check" or a.get("value") in (None, "") or a.get("limit") in (None, ""):
                continue
            k = row_block.match_row(str(c.get("label") or a.get("label") or ""), titles)
            if k is None:
                continue
            rk, _why = ldm.kind_for(d.get("limit_direction"), d.get("limit_direction_unjudged"), titles[k], _float_or_none(a.get("limit")))
            ak = ldm.canon(a.get("limit_kind"))
            if rk == "unknown" and _why == ldm.NO_CLAUSES and ak and len(d.setdefault("direction_not_judged", [])) < 300:
                d["direction_not_judged"].append({"label": str(c.get("label") or a.get("label") or ""), "row": titles[k], "listed": ak, "why": ldm.NO_CLAUSES})      # b31 S80: no clause lines in the row's ask: the sum runs as listed
            if rk == "unknown" or not ak or ak == rk:
                continue
            word = ldm.would_word(ak, rk, a)                      # b31 S65: a sum runs with the row's kind only for a REVERSED direction, in one unit
            if word != "would_override":
                key, line = (("limit_direction_unit", {"label": str(c.get("label") or a.get("label") or ""), "row": titles[k],
                               "value_unit": str(a.get("value_unit") or a.get("unit") or ""), "limit_unit": str(a.get("limit_unit") or a.get("unit") or "")})
                             if word == "unit" else
                             ("limit_direction_strictness", {"label": str(c.get("label") or a.get("label") or ""), "row": titles[k], "listed": ak, "derived": rk}))
                if len(d.setdefault(key, [])) < 300:
                    d[key].append(line)
                continue
            c["args"] = dict(a, limit_kind=rk)
            c["_limit_kind_listed"] = ak
            done.append(c)
            if len(d.setdefault("limit_direction_applied", [])) < 300:
                d["limit_direction_applied"].append({"label": str(c.get("label") or a.get("label") or ""), "row": titles[k], "listed": ak, "used": rk})
    except Exception:  # noqa: BLE001 - never worse than the listing as it stands
        return done
    return done


def _float_or_none(v):
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def _limit_direction_drop(d: dict, first: dict, k: str) -> None:
    """(b31 S55, report | 1; DATA ONLY) d['limit_direction_drops'] gets one line for a drop by the fix round's prior guard: which side (kept = the first job's sum,
    refused = the fix round's) agrees with the row's derived kind. Never raises."""
    ldm = _limit_direction()
    if not ldm.on():
        return
    try:
        pk, pr = str(first["key"]).split("|"), str(k).split("|")
        titles = [x.get("title") for x in d.get("row_index") or []]
        title = titles[int(pr[-1][4:])] if pr[-1].startswith("row:") and int(pr[-1][4:]) < len(titles) else None
        rk, _why = ldm.kind_for(d.get("limit_direction"), d.get("limit_direction_unjudged"), title, _float_or_none(pr[1]))
        d.setdefault("limit_direction_drops", []).append({"label": first["label"], "kept": first["key"], "refused": k, "row_kind": rk,
                                                          "agrees": ldm.drop_side(d.get("limit_direction"), d.get("limit_direction_unjudged"), title, _float_or_none(pr[1]), pk[2], pr[2])})
    except Exception:  # noqa: BLE001
        return


def _absence():
    from . import absence_claims
    return absence_claims


def _absence_run(jid: str, d: dict, args: dict, template: str, roots, fields: list, values: dict, rf) -> None:
    """(b31 S71, CRISSA_FILL_ABSENCE_CLAIMS report | 1; nothing at 0) After the fill's values are final and before the checker: ONE strict-schema question
    reads the list's finding cells and answers, per cell, the points the finding says the documents do not address. Kept in the job's record
    (absence_asked, absence_unjudged, absence_cost); the list's record carries them to the checker (template_fill.set_absence). A fix round asks only
    for the cells it rewrote: the held draft's answer stands for a cell whose words are as they were. Never raises: a failed ask leaves its cells
    unjudged and the job goes on."""
    am = _absence()
    for k in ("absence_asked", "absence_unjudged", "absence_cost", "absence_judged"):
        d.pop(k, None)
    if not am.on():
        return
    try:
        from . import verdict_checks
        layout = verdict_checks.detect_columns_by_structure(template, list(fields), roots=roots)
        cl = am.cells(layout.get("rows") or [], values)
        if not cl:
            return
        rec0 = (rf or {}).get("rec") or {}
        prior = [r for r in rec0.get("absence_asked") or [] if isinstance(r, dict)]
        ask = lambda sysm, usr, rfmt: _ask(sysm, usr, label="absence-%s" % jid, max_tokens=am.ANSWER_TOKENS, response_format=rfmt)
        want_call = am.call_mode() != "0"                        # b31 S76 (CRISSA_REVIEW_CALL_AGAINST_SUMS): the same question also gives each finding's call
        new, unj, cost = am.run(cl, prior, [], ask, names=am.document_names(d), call=want_call)
        kept = [r for r in prior if any(c["field"] == r.get("field") and am.sha(c["finding"]) == r.get("sha") for c in cl)
                and (not want_call or r.get("call") in am.CALLS)]
        recs = kept + new
        # b31 S72: the SECOND question, one strict-schema ask per list of points, over the kit's candidate clauses
        from . import review_call, review_ledger
        units, _n = review_call.source_units(list(review_ledger.snapshot()["reads"]), roots, template_path=str(template))
        spans = review_call._proof_spans(review_call.clause_spans(units))
        prior_j = [e for e in rec0.get("absence_judged") or [] if isinstance(e, dict)]
        kept_j, plan = am.plan(recs, spans, review_call.concepts, prior_j)
        judged, unj2, cost2 = am.run2(plan, ask)
        for k in ("calls", "chars"):
            cost[k] += cost2[k]
        cost["seconds"] = round(cost["seconds"] + cost2["seconds"], 3)
        d["absence_asked"], d["absence_unjudged"], d["absence_cost"] = recs, unj + unj2, cost
        d["absence_judged"] = kept_j + judged
    except Exception:  # noqa: BLE001 - the fill goes on as it was
        return


STRUCK_SHOWN_ENV = "CRISSA_FILL_STRUCK_SHOWN"
STRUCK_MARK = "[struck out in full by a tracked change; the accepted text has no such line]"


def struck_shown_on(env=None) -> bool:
    """(CRISSA_FILL_STRUCK_SHOWN, code default 0; b31 nda-holds.) 1 = a clause that a tracked change strikes out in FULL carries that fact
    where the clause is shown: in a row's block of whole clauses (a clause the row points to that the accepted text no longer has) and in the
    row-fix ask's 'Clause N reads' lines. 0 = the asks of before, to the character."""
    e = os.environ if env is None else env
    return str(e.get(STRUCK_SHOWN_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def struck_clauses(docs, roots=None) -> dict:
    """{file name: {clause label: True}} for each Word file of `docs` (paths, or a job's d['docs']) whose tracked changes strike a numbered
    clause line out in full (the file's own record: kind deleted, the whole line, the clause number it stood under). {} on any trouble."""
    out: dict = {}
    try:
        from . import local_docs
        for x in docs or []:
            doc = str(x.get("file") or "") if isinstance(x, dict) else str(x or "")
            if not doc.strip():
                continue
            path, err = local_docs.resolve_readable_file(doc, roots=roots, read_outputs=True)
            if err or path is None or path.suffix.lower() != ".docx" or path.name in out:
                continue
            rl = local_docs.docx_redline(path)
            labs = {str(c.get("clause") or "").lower(): True for c in (rl or {}).get("changes") or []
                    if isinstance(c, dict) and c.get("kind") == "deleted" and c.get("whole") and c.get("clause")}
            if labs:
                out[path.name] = labs
    except Exception:  # noqa: BLE001
        return out
    return out


def struck_under(struck: dict, pointed) -> list:
    """[(file, label)] of the struck clauses that a row's pointed labels are or hold ('7' holds '7.1'), in the document's order."""
    out: list = []
    for fname, labs in (struck or {}).items():
        for lab in labs:
            if any(lab == str(p).lower() or lab.startswith(str(p).lower() + ".") for p in pointed or []) and (fname, lab) not in out:
                out.append((fname, lab))
    return out


def mark_struck_lines(text: str, struck: dict) -> str:
    """The row-fix ask's 'Clause N reads (who): ...' lines: a line of a clause that a document's tracked change strikes out in full, in
    the document that line names, carries STRUCK_MARK after the document's name."""
    def one(m):
        lab, who = m.group(1).lower(), m.group(2)
        hit = any(lab in labs and (fname in who) for fname, labs in struck.items())
        return "%s%s" % (m.group(0)[:-2], " " + STRUCK_MARK + ": ") if hit else m.group(0)
    return re.sub(r"(?m)^  Clause (\S+) reads \((.*?)\): ", one, str(text or ""))


def facts_for_status(jid: str, limit: int = 3800) -> str:
    """The saved checked facts and sums of a job, one line each with its cite, for job_status (capped)."""
    d = _load(jid)
    if not d.get("docs"):
        return ""
    t = _facts_text(d)
    t = t[:limit] + ("\n[cut]" if len(t) > limit else "")
    if d.get("not_stated"):                                        # b30 12-19: a question about "Not stated" is answered from the record
        t += "\nFIELDS THE FILE SAYS NOT STATED (the documents do not answer them): %s." % "; ".join(d["not_stated"])
    return t


# ------------------------------------------------------------------ a brain turn
SUM_LABEL_ENV = "CRISSA_FILL_SUM_LABEL"
SUM_WORD = "SUM"                      # the kit's own label of a worked-out line in the facts text (the brain copied it into a client's file: 'The SUM confirms ...')
SUM_WORD_1 = "CALCULATED"
_FILL_SUM_PHRASES = (("and the SUMS worked out by the calculator", "and the CALCULATED lines worked out by the calculator"),
                     ("A figure of a SUM is worked out and not stated in the documents: write it plainly, as the SUM gives it",
                      "A figure of a CALCULATED line is worked out and not stated in the documents: write it plainly, as the line gives it"),
                     ("first look for a SUM that answers it", "first look for a CALCULATED line that answers it"),
                     ("only when a SUM gives it", "only when a CALCULATED line gives it"))


def sum_label_mode(env=None) -> str:
    """(CRISSA_FILL_SUM_LABEL, code default 0; ships report; b31 S108.) 1 = the label of a worked-out line in the facts text the fill reads is
    CALCULATED, not SUM (the facts text, the row blocks and the fill instruction say so together); report = the text is as it was and one log row
    says how many written values carry the bare word SUM; 0 = as it was."""
    e = os.environ if env is None else env
    v = str(e.get(SUM_LABEL_ENV, "0")).strip().lower()
    return "1" if v in ("1", "true", "yes", "on") else ("report" if v == "report" else "0")


def sum_word() -> str:
    return SUM_WORD_1 if sum_label_mode() == "1" else SUM_WORD


def _sum_word_report(jid: str, values: dict) -> None:
    """report / 1: a row for the fill: how many written values carry the kit's own label word SUM (a fact of the text, as the kit writes it)."""
    try:
        if sum_label_mode() == "0":
            return
        hit = sorted(f for f, v in (values or {}).items() if re.search(r"\bSUM\b", str(v or "")))
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn({"event": "fill_sum_word" if sum_label_mode() == "1" else "fill_sum_word_would", "job": jid, "n": len(hit), "fields": hit[:20]})
    except Exception:  # noqa: BLE001
        pass


SUMS_ROOM_ENV = "CRISSA_SUMS_RETRY_ROOM"
SUMS_ROOM_CAP = 8000      # tokens: the most the retry of a cut sums answer may ask for


def sums_room_on(env=None) -> bool:
    """(CRISSA_SUMS_RETRY_ROOM, code default 1; b31 S108.) 1 = a sums answer that came back cut at the token limit (the brain's own finish reason
    'length') is asked once more with twice the room; it acts only where the job would otherwise fail. 0 = the second ask has the room of the first."""
    e = os.environ if env is None else env
    return str(e.get(SUMS_ROOM_ENV, "1")).strip().lower() in ("1", "true", "yes", "on")


def _finish_row(label: str, attempt: int, max_tokens: int, finish: str, reply: str, parsed: bool) -> None:
    """One log row for each brain answer of a job step (the talk turns have theirs in display_call): finish reason, room, size, whether it parsed."""
    try:
        from . import display_call
        if str(os.environ.get(display_call.FINISH_LOG_ENV, "1")).strip().lower() in ("0", "off", "false", "no", ""):
            return
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn({"event": "job_brain_answer", "label": label, "attempt": attempt, "finish": finish or "unknown", "max_tokens": max_tokens,
                "chars": len(str(reply or "")), "parsed": bool(parsed)})
    except Exception:  # noqa: BLE001
        pass


def _ask(system: str, user: str, *, label: str, max_tokens: int = 2500, response_format: dict | None = None) -> dict:
    from . import helpers_call, job_queue
    try:
        job_queue.gate_wait(label)                               # never while she speaks or a reply is in flight
    except Exception:  # noqa: BLE001
        pass
    tmo = float(os.environ.get("CRISSA_JOB_CHAIN_ASK_S", "240") or 240)
    o = None
    _kw = {"response_format": response_format} if response_format is not None else {}
    mt, cut_at = max_tokens, []
    room = str(label).startswith("sums-")                      # b31 S108: the sums step's own label; only its second ask may have more room
    for attempt in (0, 1):                                       # one answer that is not one JSON object is asked once more, never ends the job
        helpers_call._FINISH.value = ""
        reply = helpers_call.ask_brain([{"role": "system", "content": system},
                                        {"role": "user", "content": user if not attempt else user + "\n\nYour last answer was not one JSON object. Reply with the ONE JSON object only."}],
                                       timeout=tmo, max_tokens=mt, **_kw)
        o = helpers_call._json_obj(reply)
        fin = str(getattr(helpers_call._FINISH, "value", "") or "")
        _finish_row(label, attempt, mt, fin, reply, o is not None)
        if o is not None:
            return o
        if fin == "length":
            cut_at.append(mt)
            if room and not attempt and sums_room_on():
                mt = min(mt * 2, max(SUMS_ROOM_CAP, mt))         # b31 S108: a cut answer's second ask has twice the room (same words, bounded, once)
    if cut_at:
        raise ValueError("the brain's answer was cut off at its length limit (%s tokens) and could not be read" % " and then ".join(str(x) for x in cut_at))
    raise ValueError("the brain's answer could not be read")



def _sums_system() -> str:
    """b31 date-math (CRISSA_FILL_DATE_SUMS): SUMS_SYSTEM, with the date actions named when the switch is on; as it was when off."""
    from . import review_dates, review_limits
    return review_limits.sums_system(review_dates.sums_system(SUMS_SYSTEM))


def _date_ask_line() -> str:
    """b31 date-math: the labelled 'Date of this review' line for the sums ask and the fill ask ('' with the switch off)."""
    from . import review_dates
    return review_dates.ask_line()


def _limit_ask_text(d: dict, args: dict) -> str:
    """b31 limit-sum (CRISSA_FILL_LIMIT_SUMS): the template's printed standards for the sums ask, so a row whose standard sets a number as a limit
    can get its limit sum; they are also kept on the job as the printed text a sum's input may be traced to. '' with the switch off (the ask
    is as it was) and for a compare job or a template that prints no row text."""
    from . import review_limits
    if not review_limits.limit_sums_on() or is_compare(args):
        return ""
    t = printed_cells_lines(template_of(args), _roots(args))
    if t:
        d["printed_text"] = t
    return review_limits.ask_text(printed_user_line(template_of(args), _roots(args)))

SUMS_SYSTEM = (
    "You prepare the calculations a template needs. You see the FIELDS of the template and the FACTS found in the documents (each with its "
    "figure exactly as the document writes it) and the sums already worked out. List the further calculations a field needs that no fact or "
    "sum already gives. Never work a figure out yourself and never use a figure that is not in the facts or the sums above. "
    "A difference or gap between two figures that a summary, discrepancy or risk field will quote is a calculation too. "
    "Each calculation is {\"label\": \"...\", \"action\": one of expr | cap_rate | mortgage, \"args\": {...}}. Arguments are plain numbers (no $, no commas, no %%): "
    "expr: {\"expression\": \"9600000 / 24\"}; cap_rate: {\"noi\": annual NOI, \"value\": price, optional \"annual_debt_service\" and \"equity_invested\" (they give DSCR and cash-on-cash)}; "
    "mortgage: {\"principal\": loan, \"annual_rate_pct\": 6.25, \"years\": 30} (years = the amortization period the payment is figured over, never the loan's term or maturity). The payment or annual debt service of a loan that has an amortization period is always the mortgage calculation over that period; loan times rate is the payment only for a loan the documents call interest-only. Every argument is either a figure copied from a fact or the exact number of an earlier SUM's result; never a figure you worked out in your head, never a name or a label: "
    "a derived input (price minus loan, a sum of two facts) gets its OWN expr calculation first, and the next round uses its result. A later calculation may use the result of an earlier SUM. "
    "A field that no document states but that follows from figures the facts state (a ratio, a coverage, a return, a payment, a gap, a share, a total) is a calculation: list it, so the file can show it as worked out, with its inputs. Only a field no figure of the facts can answer is \"not in the documents\". "
    "A field that is a ratio, a coverage, a return or a payment is a calculation unless a fact or a SUM already gives it (cap_rate with noi, value, annual_debt_service and equity_invested gives the cap rate, the DSCR and the cash-on-cash together). "
    "Reply with ONE compact JSON object and nothing else, the fields first so each is answered before the calculations: "
    "{\"fields\": {\"<field name>\": \"fact | SUM | calc below | not in the documents\", ...every field once}, \"calcs\": [...]} and {\"calcs\": []} when nothing more is needed.")

COMPARE_SYSTEM = (
    "You compare two property deals, DEAL A and DEAL B, and fill a compare-and-recommend memo. You see its FIELD NAMES, the FACTS found "
    "in each deal's documents (the DOCUMENT line names the deal's folder first) and the SUMS worked out by the calculator. A deal_a_ field "
    "takes DEAL A's facts only, a deal_b_ field DEAL B's only. A figure is copied exactly as a fact writes it or as a sum's result gives "
    "it, with no rounding and no figure of your own. differences: where a deal's offering memo and its rent roll, T-12 or term sheet "
    "give different figures for the same thing, each with both figures. not_stated: what a field or a lender condition needs that no "
    "document of that deal states (a warranty, a page that could not be read). recommendation: one or two sentences naming the deal "
    "you recommend, or neither, and why, using only figures already in the table. reasons: two to four short points. risks: what to "
    "check before an offer. A field no fact or sum answers is \"Not stated\". "
    "Reply with ONE compact JSON object and nothing else: {\"values\": {\"field_name\": \"text\", ...}} with every field name once.")

FILL_SYSTEM = (
    "You fill a template. You see its FIELD NAMES and the FACTS found in the documents and the SUMS worked out by the calculator. "
    "For every field give the text that goes in it. A figure must be copied exactly as a fact writes it or as a sum's result gives it; do not "
    "work anything out, do not round, do not use outside knowledge. A figure of a SUM is worked out and not stated in the documents: write it plainly, as the SUM gives it (the file adds the star and the note with its inputs itself). "
    "A field no fact or sum answers is \"Not stated\", written plainly too: first look for a SUM that answers it. "
    "A field that asks for a name, an address or a lender takes it from the facts as the document writes it. A field that asks for a summary, "
    "a discrepancy, risks or open questions is two to four short plain sentences written from the facts and sums only: every figure in it is "
    "copied exactly as a fact or a sum writes it (a difference between two figures appears only when a SUM gives it), and a thing the "
    "documents say is missing or unverified is named as that. "
    "Reply with ONE compact JSON object and nothing else: {\"values\": {\"field_name\": \"text\", ...}} with every field name once.")


# 12-23 (the foreman): a recommendation and the main issues are written from the facts, like a summary. The brain itself answered a memo's
# 'recommendation' with Not stated in 3 of 4 law rehearsals: the instruction's list of such fields did not name it.
FILL_VIEW_ENV = "CRISSA_FILL_VIEW_FIELDS"
FILL_VIEW_DEFAULT = "1"      # 12-23: seven rehearsals at 1 (vf23-*): Recommendation written 4 of 4, Pacific Palms 25 of 25 right 3 of 3
_FILL_KINDS = "A field that asks for a summary, a discrepancy, risks or open questions is "
_FILL_KINDS_VIEW = "A field that asks for a summary, a discrepancy, risks, open questions, the main issues or a recommendation is "


def fill_system(env=None) -> str:
    """The fill instruction. CRISSA_FILL_VIEW_FIELDS = 1: its list of fields written from the facts also names the main issues and a
    recommendation; 0: FILL_SYSTEM to the character."""
    e = os.environ if env is None else env
    on = str(e.get(FILL_VIEW_ENV, FILL_VIEW_DEFAULT)).strip().lower() in ("1", "true", "yes", "on")
    t = FILL_SYSTEM.replace(_FILL_KINDS, _FILL_KINDS_VIEW, 1) if on and _FILL_KINDS in FILL_SYSTEM else FILL_SYSTEM
    if sum_label_mode(e) == "1":
        for a_, b_ in _FILL_SUM_PHRASES:
            t = t.replace(a_, b_)
    return t


def _not_given(v: str) -> bool:
    try:
        from . import job_hold
        return bool(job_hold.is_not_in_documents(v))
    except Exception:  # noqa: BLE001
        return not str(v).strip()


def _payment_disagrees(c: dict, d: dict) -> str:
    """'' = fine. A calculation that takes an annual debt service takes the Annual Debt Service of a mortgage SUM of this job (the job's
    own or a helper's), or a figure a document states. 12-19, four rehearsals in eleven: loan times rate, the interest alone, went into the
    coverage and the return, and the check cleared the file because each sum was right arithmetic. The rule itself lives in calc_checks
    (b31: the calculator's one road); this reads the job's data for it."""
    try:
        from . import calc_checks, review_call
        a = c.get("args") if isinstance(c.get("args"), dict) else {}
        got = a.get("annual_debt_service")
        if got in (None, ""):
            return ""
        results = [str(sm.get("result") or "") for sm in d.get("sums") or []]
        for doc in d.get("docs") or []:
            results += [str(x.get("result") or "") for x in doc.get("calcs") or [] if isinstance(x, dict)]
        facts = [f for doc in d.get("docs") or [] for f in doc.get("facts") or [] if isinstance(f, dict)]
        io = any(calc_checks.IO_RE.search("%s %s" % (f.get("fact") or "", f.get("quote") or "")) for f in facts)
        figures = [t for f in facts for t in review_call.numbers(str(f.get("figure") or ""))]
        return calc_checks.payment_disagrees(got, results, io, figures)
    except Exception:  # noqa: BLE001 - never worse than no rule
        return ""


def _inputs_without_source(c: dict, d: dict) -> list:
    """The inputs of a requested calculation that are neither a figure of a checked fact nor of an earlier SUM (a divisor or a calendar
    number is not a figure). The judge refuses such a calculation afterwards; here it is refused before it is run and kept.
    The test lives in calc_checks (b31: the calculator's one road)."""
    try:
        from . import calc_checks
        doc, calc = _source_numbers(d)
        return calc_checks.inputs_without_source(c, doc, calc)
    except Exception:  # noqa: BLE001
        return []


def _gated_fill(a: dict, roots=None) -> str:
    """fill_template through the same gate as her own calls (one road, a second caller like the helpers' calculator):
    the gate is asked first, every time; a refusal is the answer."""
    from . import template_fill
    try:
        from . import tool_gate_call
        with tool_gate_call.job_road():
            stop = tool_gate_call.decide_call(template_fill.NAME, a, "user")
    except Exception:  # noqa: BLE001
        stop = "NOT DONE: the permission check could not be loaded"
    if stop is not None:
        return "fill_template not run: %s" % str(stop)[:200]
    return template_fill.run(template_fill.NAME, a, roots=roots)


# ------------------------------------------------------------------ the row's printed cells (b30 12-23, law fill reliability)
ROW_CELLS_ENV = "CRISSA_FILL_ROW_CELLS"
ROW_CELLS_DEFAULT = "1"
PRINTED_MAX = 120


def row_cells_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ROW_CELLS_ENV, ROW_CELLS_DEFAULT)).strip().lower() in ("1", "true", "yes", "on")


def _xlsx_printed_rows(cells: dict, ph) -> list:
    """[(row title, [(column header, printed text)])] for the TABLE ROWS of a workbook (the rows _xlsx_table_labels reads): the row's
    cells that hold words and no placeholder, each with its column's header, the title cell left out."""
    colkey = lambda c: (len(c), c)
    rows: dict = {}
    for (sh, col, row), text in cells.items():
        rows.setdefault((sh, row), {})[col] = text
    out: list = []
    for (sh, row), rc in sorted(rows.items()):
        heads = {c: _xlsx_header_row(cells, ph, sh, c, row) for c, t in rc.items() if ph.search(t)}
        heads = {c: hr for c, hr in heads.items() if hr}
        if len(heads) < 2:
            continue
        hrow = min(heads.values())                       # the table's header row, read above a column that has fields
        title = _row_title([rc[c] for c in sorted(rc, key=colkey)], ph)
        fixed = []
        for col in sorted(rc, key=colkey):
            t = rc[col]
            if not t or ph.search(t) or t == title or not re.search(r"[A-Za-z]", t):
                continue
            head = cells.get((sh, col, hrow)) or ""
            if head.strip():
                fixed.append((" ".join(head.split()), " ".join(t.split())))
        if title and fixed:
            out.append((" ".join(title.split()), fixed))
    return out


def _md_printed_rows(text: str, ph) -> list:
    out: list = []
    split = lambda ln: [c.strip() for c in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
    hdr = None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            hdr = None
            continue
        cs = split(line)
        if i + 1 < len(lines) and re.match(r"^\|?\s*:?-{3,}", lines[i + 1].strip()) and not any(ph.search(c) for c in cs):
            hdr = cs
            continue
        if hdr is None or re.match(r"^:?-{3,}", cs[0] if cs else ""):
            continue
        if sum(1 for j, c in enumerate(cs) if ph.search(c) and j < len(hdr) and hdr[j]) < 2:
            continue
        title = _row_title(cs, ph)
        fixed = [(hdr[j], c) for j, c in enumerate(cs) if j < len(hdr) and hdr[j] and c and c != title and not ph.search(c) and re.search(r"[A-Za-z]", c)]
        if title and fixed:
            out.append((" ".join(title.split()), fixed))
    return out


def printed_cells(template: str, roots=None) -> list:
    """[(row title, [(column header, the text the template prints in that cell)])] for each table row that has printed text beside its
    fields: the template's own words, already in the file. [] on any trouble, or with CRISSA_FILL_ROW_CELLS off."""
    if not row_cells_on():
        return []
    try:
        from . import local_docs, review_call, template_fill
        src, err = local_docs.resolve_readable_file(template, roots=roots)
        if err or src is None:
            return []
        ph = re.compile(template_fill.PLACEHOLDER_RE)
        if src.suffix.lower() == ".xlsx":
            cells = {}
            for place, text in review_call._xlsx_cells(src):
                m = re.match(r"^(.+)!([A-Z]+)(\d+)$", place)
                if m:
                    cells[(m.group(1), m.group(2), int(m.group(3)))] = text
            return _xlsx_printed_rows(cells, ph)
        text, _m = local_docs.extract_document_text(src)
        return _md_printed_rows(str(text), ph)
    except Exception:  # noqa: BLE001
        return []


def printed_cells_lines(template: str, roots=None) -> str:
    """One line per row: '<row title>: <column header> = <printed text>; ...' (each text cut at PRINTED_MAX); '' when none."""
    out = []
    for title, fixed in printed_cells(template, roots):
        out.append("- %s: %s" % (title[:60], "; ".join("%s = %s" % (h[:40], t[:PRINTED_MAX]) for h, t in fixed)))
    return "\n".join(out)


HELPER_PRINTED = (" THE TEMPLATE PRINTS THESE CELLS ITSELF, so they are already in the file and are not a fact of any document (each line: the row, then "
                  "the printed cell with its column heading):\n%s\nReport one fact for EACH field this document answers, in the sense of the field's "
                  "column heading: a field whose heading asks for a clause or reference gets a fact that gives the number of the clause dealing with the "
                  "row's subject, and a field whose heading asks for a finding or a note gets a fact that gives this document's own terms and figures on "
                  "that subject, in its words. Say in each fact whose statement it is: the party the place names as the one that carries, owes or does it. A document that holds only the text the template prints for that row has no fact for the field: list the "
                  "field in not_found.")
FILL_PRINTED = ("A table row's fields are listed with the row's PRINTED CELLS: text the template prints itself, already in the file and stated by "
                "the template, so it is never reported as missing. A field of that row takes what the documents state on the row's subject, in the sense "
                "of its column heading, and the printed text is the measure for it: a field that asks for a finding states what the document under review "
                "provides on the subject and whether it meets the printed text, in the words of that document. When the documents do not state the "
                "subject, the field is \"Not stated\". ")
_FILL_PRINTED_LAST = "When the documents do not state the subject, the field is \"Not stated\". "
# b31 law-quote (the foreman's rulings 12-24: the quote goes IN the Finding cell: the clause number + the shortest decisive quote of the
# contract + what it means for the row's subject; the Note cell stays blank unless the template asks; "Not stated" says what was searched).
# With CRISSA_FILL_QUOTE on this text takes the place of FILL_PRINTED's last sentence. It says what to do; it holds no list of don'ts.
FILL_QUOTE = ("Where a row has a field that asks for a clause or reference, the row's finding is written from THE DOCUMENTS' OWN WORDS listed "
              "after the facts and has three parts, in this order: the number of the clause that decides the row's subject, as its line gives "
              "it; then, between double quotation marks, the shortest run of that line's words that decides the subject, copied letter for "
              "letter; then what those words mean for the subject and whether that meets the row's printed text. Quotation marks hold only "
              "words copied from one of those lines. When no clause deals with the row's subject, the clause field gives the clause that was "
              "searched (the one the row's printed cells or the facts point to), and the finding begins with Not stated, says what was "
              "searched and quotes in the same way what that clause does cover. A field that asks for a note or a remark is \"Not stated\" "
              "unless the row's printed cells ask for something in it. In a row with no such clause field, a field the documents do not "
              "state is \"Not stated\". ")
_CITE_PLAIN = "the number of the clause that decides the row's subject, as its line gives it; then,"
_CITE_NAMED = ("the number of the clause that decides the row's subject, as its line gives it, with the name of the document that line "
               "stands in (the title of its DOCUMENT heading, or its file name); then,")
assert _CITE_PLAIN in FILL_QUOTE
FILL_WHOSE = ("A fact states what its own document says about whoever its words name: what a party says it carries, does or promises on its own "
              "account is that party's own statement. A field about the terms of a draft takes the draft's terms and the standard they are measured "
              "against; a party's own statement about itself is neither, so it stays out of that field. A field that asks for a party's own answer "
              "takes that party's own statement. ")


def fill_rules(template: str = "", roots=None, env=None, names_doc: bool = False) -> str:
    """The fill instruction's two further sentences (CRISSA_FILL_ROW_CELLS): where a field's row has printed cells, and whose a fact is.
    '' for a template with no table row that has printed cells (an underwriting summary, a memo): its instruction is the one of before.
    b31 law-quote (CRISSA_FILL_QUOTE on): the first of the two ends with FILL_QUOTE in place of its last sentence.
    b31 fix-sources (names_doc, CRISSA_FILL_CITE_NAMES_DOC; step_fill sets it): FILL_QUOTE asks for the clause number with its document's name."""
    if not (row_cells_on(env) and printed_cells(template, roots)):
        return ""
    printed = FILL_PRINTED
    try:
        from . import helpers_call
        if helpers_call.quote_on(env) and FILL_PRINTED.endswith(_FILL_PRINTED_LAST):
            printed = FILL_PRINTED[:-len(_FILL_PRINTED_LAST)] + (FILL_QUOTE.replace(_CITE_PLAIN, _CITE_NAMED, 1) if names_doc else FILL_QUOTE)
    except Exception:  # noqa: BLE001
        printed = FILL_PRINTED
    return " " + printed + FILL_WHOSE


def quote_job(args, env=None) -> bool:
    """b31 law-quote: this job keeps and shows the documents' own words (CRISSA_FILL_QUOTE on, and its template is a checklist-shaped
    form: table rows with printed cells, the same reading that gives the fill its two further sentences). Never a compare job."""
    try:
        from . import helpers_call
        if not helpers_call.quote_on(env) or is_compare(args) or not template_of(args):
            return False
        return bool(row_cells_on(env) and printed_cells(template_of(args), _roots(args)))
    except Exception:  # noqa: BLE001
        return False


def printed_user_line(template: str, roots=None) -> str:
    t = printed_cells_lines(template, roots)
    return ("PRINTED CELLS OF THE TABLE ROWS (the template's own text, already in the file):\n%s\n\n" % t) if t else ""



def _placeholders(template: str, roots=None) -> list:
    try:
        from . import review_call
        roots = review_call._copied_roots(template, roots)          # a working copy in the kit's own folders is readable here as there
    except Exception:  # noqa: BLE001
        pass
    r = _gated_fill({"template_path": template, "inspect_only": True}, roots=roots)
    m = re.search(r"placeholders \((\d+)\):\s*(.+)$", r, re.S)
    if not m:
        raise ChainStop("The template could not be filled: %s" % r[:160])
    return [x.strip() for x in m.group(2).strip().rstrip(".").split(",") if x.strip()]


# ------------------------------------------------------------------ the steps
_NO_RUN = ("calculate stopped", "calculate works only", "calculate:", "not run")


def uncovered_fields(fields: list, labels: dict, d: dict) -> list:
    """The template's fields no fact label and no sum RESULT speaks of (by the review's own meaning rule). A sum's label is not read: a
    label can promise a figure (DSCR, cash-on-cash) its result never states, and the brain stopped on that promise (12-18 rehearsal)."""
    from . import review_call
    seen: set = set()
    for doc in d.get("docs") or []:
        for f in doc.get("facts") or []:
            seen |= review_call.concepts(str(f.get("fact") or ""))
        for c in doc.get("calcs") or []:
            seen |= review_call.concepts(re.sub(r"[\d$,.%|]+", " ", str(c.get("result") or "")))      # a RESULT states, a label only promises
    for sm in d.get("sums") or []:
        seen |= review_call.concepts(re.sub(r"[\d$,.%|]+", " ", str(sm.get("result") or "")))
    out = []
    for f in fields:
        want = review_call.concepts(str((labels or {}).get(f) or "") + " " + re.sub(r"[_.]+", " ", str(f)))
        if want and not (want & seen):
            out.append(f)
    return out


_DERIVED_WORDS = {"dscr", "coverage", "cash", "return", "yield", "service", "payment", "irr", "npv", "multiple", "ratio", "cap", "debt", "ltv"}


def derived_uncovered(fields: list, labels: dict, d: dict) -> list:
    """The uncovered fields that are calculated (a ratio, a coverage, a return, a payment: named by the calculator's own output words);
    a text field (a summary, a risk list) is the fill's, never a sum's.
    b31 limit-clean (CRISSA_FILL_CALC_BY_STRUCTURE, code default 0): with it on no word list picks them: [] (a title word such as 'Liability cap'
    made a table row of a checklist count as a calculated field); the brain judges which uncovered field is a calculation, from the second
    wording of uncovered_line."""
    out = []
    if calc_by_structure_on():
        return out
    for f in uncovered_fields(fields, labels, d):
        toks = set(_tok("%s %s" % ((labels or {}).get(f) or "", f)))
        if toks & _DERIVED_WORDS:
            out.append(f)
    return out


CALC_STRUCTURE_ENV = "CRISSA_FILL_CALC_BY_STRUCTURE"


def calc_by_structure_on(env=None) -> bool:
    """(CRISSA_FILL_CALC_BY_STRUCTURE, code default 0.) 1 = no word list picks the calculated fields: neither the sums step (derived_uncovered)
    nor the fill's override (prefer_calculations). 0 = the list of derived words picks them in both, as before."""
    e = os.environ if env is None else env
    return str(e.get(CALC_STRUCTURE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def uncovered_line(fields: list, labels: dict, d: dict) -> str:
    miss = uncovered_fields(fields, labels, d)
    if not miss:
        return ""
    derived = derived_uncovered(fields, labels, d)
    if derived:
        return ("\n\nNO SUM STATES YET: " + ", ".join("%s [%s]" % (f, (labels or {}).get(f) or f) for f in derived) +
                ". List ONE calculation for each of these fields (one calculation can serve several only when its action returns each of them: "
                "mortgage gives the monthly payment and the annual debt service; cap_rate with annual_debt_service and equity_invested gives the cap rate, the DSCR and the cash-on-cash). "
                "Take every input from a fact or from the result of a SUM above; a payment or equity it needs that no SUM states yet is its own calculation in this list or the next round.")
    return ("\n\nNO FACT AND NO SUM STATES YET: " + ", ".join(miss) + ". A field of these that is a ratio, a coverage, a return or a payment "
            "is a calculation to list now (its inputs are figures of a fact or of a SUM above); one that is in no document stays as it is.")


# ------------------------------------------------------------------ the job's real steps on the work page (b30 12-19, CRISSA_JOB_WORK_STEPS)
def _work(jid: str, event: str = "step", **kw) -> bool:
    try:
        from . import job_queue
        return job_queue.work(event, jid, **kw)
    except Exception:  # noqa: BLE001 - the page is never worth a failed job
        return False


def _work_sum(jid: str, c: dict, r: dict) -> None:
    """One 'calculate' step for a sum the chain ran (the calculator's own detail: inputs, formula, headline)."""
    try:
        if not _work(jid, "active"):
            return
        from . import calculate_call, helpers_call, job_queue
        helpers_call._work_calc(job_queue, jid, r, calculate_call.take_detail())
    except Exception:  # noqa: BLE001
        pass


def _field_source(name: str, value: str, d: dict) -> str:
    """Where a written value came from, in plain words: the document and place of the fact that states it, or the sum that worked it out.
    The record's own origin of the field decides which is looked for first. A fact counts only when its figure IS the value, or stands in
    it whole (4 characters or more, not inside a longer word or number): a blank source is better than a wrong one."""
    raw = str(value or "").strip()
    v = re.sub(r"[\s,$]", "", raw).lower()
    if not v or v == "notstated":
        return ""

    def fact() -> str:
        part = ""
        for doc in d.get("docs") or []:
            for f in doc.get("facts") or []:
                fr = str(f.get("figure") or "").strip()
                fig = re.sub(r"[\s,$]", "", fr).lower()
                if not fig:
                    continue
                where = "%s %s" % (Path(str(f.get("file") or doc.get("file") or "")).name, f.get("place") or "")
                if fig == v:
                    return where
                if not part and len(fr) >= 4 and re.search(r"(?<![\w.])" + re.escape(fr) + r"(?![\w])", raw):
                    part = where
        return part

    def calc() -> str:
        for sm in d.get("sums") or []:
            if raw and raw in str(sm.get("result") or ""):
                return "calculate: %s" % (sm.get("label") or "a sum")
        return ""

    if str((d.get("origins") or {}).get(name) or "") == "calculation":
        return calc() or fact()
    return fact() or calc()


def _work_fill(jid: str, args: dict, d: dict, values: dict, fields: list, w: dict, detail: dict) -> None:
    """The ONE 'fill' step: every field with its value and source, exactly the payload the page draws (the filler's own detail)."""
    try:
        if not _work(jid, "active"):
            return
        det = dict(detail or {})
        det.update(ok=True, written=True, template=det.get("template") or Path(template_of(args)).name,
                   output=det.get("output") or w.get("name"), filled=det.get("filled", len(fields)), found=det.get("found", len(fields)),
                   missing=det.get("missing") or [])
        mk = {str(x.get("name")): {k: x[k] for k in ("starred", "mark", "footnote", "shown") if k in x}
              for x in (det.get("fields") or []) if isinstance(x, dict)}          # the filler's own marks (the star, the footnote)
        _bl = set(d.get("blank_remarks") or [])
        det["fields"] = [dict({"name": f, "value": values.get(f, NOT_STATED),
                               "source": BLANK_SOURCE if f in _bl else _field_source(f, values.get(f, ""), d)},
                              **mk.get(f, {})) for f in fields]
        _work(jid, "step", tool="fill_template", args={"template_path": template_of(args)}, result="Wrote %s" % w.get("name"), detail=det)
    except Exception:  # noqa: BLE001
        pass


def _run_guarded_calc(c: dict, d: dict) -> tuple:
    """One requested calculation through the guards that come before a run (an input with no source, a debt service no mortgage SUM gives)
    and the calculator. (row, why): row = {"label", "result" (cut at 300), "_run": the calculator's own answer} for a calculation that ran;
    why = (the name to ask again under, the reason) for one that was refused or did not run; (None, None) when the calculator gave nothing.
    The one road of step_sums and of the sum repair."""
    from . import helpers_call
    bad_in = _inputs_without_source(c, d)
    if bad_in:                                       # an input of a figure the brain worked out in its head is refused BEFORE it runs
        lab = str(c.get("label") or c.get("action") or "calculation")[:80]
        return None, (lab, "the figure %s is in no fact and no SUM" % ", ".join(bad_in[:3]))
    why_pay = _payment_disagrees(c, d)
    if why_pay:                                      # refused BEFORE it runs, named, asked for again
        return None, (str(c.get("label") or c.get("action") or "calculation")[:80], why_pay)
    if str(c.get("action") or "").strip().lower() == "limit_check":        # b31 row-block: the sentence quotes the standard the row prints (CRISSA_FILL_LIMIT_SUMS)
        from . import row_block
        std = row_block.standard_for(d.get("row_index"), str(c.get("label") or ""))
        if std:
            c["args"] = dict(c["args"] if isinstance(c.get("args"), dict) else {}, standard=std)
        from . import review_limits                      # b31 limit-clean: a limit sum is made only for a limit the row's standard prints and a value the documents state
        a_ = c.get("args") if isinstance(c.get("args"), dict) else {}
        if calculate_call_limit_dates_on() and (a_.get("value_date") or a_.get("limit_date")):
            why_form = review_limits.dates_form_refusal(a_)      # b31 S41: a day ask refused for its FORM is told to the brain and its days stay free for the right form
            if why_form:
                review_limits.count_unproven(d, str(c.get("label") or ""), why_form)
                return None, (str(c.get("label") or c.get("action") or "calculation")[:80], why_form)
        why_proof = review_limits.limit_unproven(c, d, std)
        if why_proof:
            review_limits.count_unproven(d, str(c.get("label") or ""), why_proof)
            return None, None
        _rec_src = _limit_source_note(c, d)         # b31 S44 (CRISSA_FILL_LIMIT_SOURCE report | 1): where the value stands among the row card's clauses
        _acted = _limit_source_act(c, d, _rec_src)  # b31 S46 (CRISSA_FILL_LIMIT_SOURCE 1): a would_refuse sum is not run (None at 0 and report)
        if _acted is not None:
            return _acted
        _acted = _limit_sum_in_force(c, d)           # b31 S77 (CRISSA_FILL_LIMIT_SUM_IN_FORCE report | 1): a sum is not made on a clause a later clause names (None at 0 and report)
        if _acted is not None:
            return _acted
        review_limits.count_made(d)
    r = helpers_call._run_calc(c)
    if not r:
        return None, None
    res = str(r.get("result") or "")[:(600 if str(c.get("action") or "").strip().lower() == "limit_check" else 300)]      # a limit sentence with the standard is longer than 300
    label = r.get("label", "")
    if res.startswith(_NO_RUN):
        return None, (label or "calculation", res[:120])
    if c.get("_limit_kind_listed") and str((c.get("args") or {}).get("limit_kind") or ""):        # b31 S60: a sum run with the row's kind says so
        res += _limit_direction().note(c["_limit_kind_listed"], _limit_direction().canon(c["args"]["limit_kind"]))
    return {"label": label, "result": res, "_run": r}, None


def _memo_row_ask(args: dict, fields: list, cmp_: bool) -> tuple:
    """(titles, the sums ask's added text): CRISSA_MEMO_ROWS_WORKED_OUT = 1 only; ([], '') at 0 and report, for a compare job and for a template with
    no table rows, so the ask is the base's to the character. The row is asked of the brain as STRUCTURE (a key of the calculation) and kept only
    when it equals a printed row title."""
    try:
        from . import memo_rows, review_call
        if cmp_ or memo_rows.worked_out_mode() != "1":
            return [], ""
        tpl, roots = template_of(args), _roots(args)
        if not memo_rows.memo_beside(tpl, roots):                  # no memo template beside this one: no memo is made from this list, the ask is the base's
            return [], ""
        tabs = set(table_fields(tpl, roots))
        if [f for f in fields if f not in tabs]:                  # a template with a lone field is a summary or a memo: the list's row key is for a list (the shape memo_rows finds)
            return [], ""
        titles = [str(r["title"]) for r in review_call.template_rows(tpl, fields, roots) if r.get("title")]
        if len(titles) < memo_rows.MIN_CLAUSE_ROWS:
            return [], ""
        return titles, memo_rows.row_ask_text(titles)
    except Exception:  # noqa: BLE001
        return [], ""


def _row_titles_for_sums(d: dict, args: dict, fields: list) -> list:
    """b31 row-block: the checklist's row titles, and each row's printed standard kept on the job (row_index), for a sum's label to be matched to a
    row. [] with both switches off (the limit sums, the row sums), for a compare job and for a template with no table rows."""
    from . import calculate_call, review_call, row_block
    if is_compare(args) or not (calculate_call.limit_actions_on() or row_block.row_sums_on()):
        return []
    try:
        d["row_index"] = row_block.index_of(review_call.template_rows(template_of(args), fields, _roots(args)))
    except Exception:  # noqa: BLE001
        d["row_index"] = []
    return [x["title"] for x in d["row_index"]]


def _limit_source_note(c: dict, d: dict):
    """(b31 S44, CRISSA_FILL_LIMIT_SOURCE report | 1; nothing at 0) One record for a limit sum made with numbers: where its value's figure stands among the
    clauses of the row's card. Returns the record (None when none was made). Never raises, never refuses."""
    from . import limit_source, row_block
    if not limit_source.on():
        return None
    try:
        a = c.get("args") if isinstance(c.get("args"), dict) else {}
        titles = [x.get("title") for x in d.get("row_index") or []]
        ri = row_block.match_row(str(c.get("label") or ""), titles)
        title = titles[ri] if ri is not None else None
        rec = limit_source.judge_sum(a, title, d.get("row_card"), _later_effect().records(d), limit_source.current(), d.get("sums"))
        if rec is not None:
            rec["limit_key"] = row_block.limit_key(c, titles)
            limit_source.note(d, rec)
            if _later_effect().subject_mode() == "report":                  # b31 12-28 (data only): what the verdict would be if the subject pairs stood
                _w = limit_source.judge_sum(a, title, d.get("row_card"), _later_effect().records(d, force=True), limit_source.current(), d.get("sums"))
                _ws = d.setdefault("limit_source_subject_would", [])
                if _w is not None and _w.get("verdict") != rec.get("verdict") and len(_ws) < limit_source.RECORDS_MAX:
                    _ws.append({"row": rec.get("row"), "limit_key": rec.get("limit_key"), "today": rec.get("verdict"), "would": _w.get("verdict"), "found_in": _w.get("found_in")})
        return rec
    except Exception:  # noqa: BLE001 - a record that cannot be made is no record; the sum goes on as it was
        return None


def _limit_source_act(c: dict, d: dict, rec) -> tuple | None:
    """(b31 S46, CRISSA_FILL_LIMIT_SOURCE 1) The acting road. A sum whose record says would_refuse is not run: (None, (label, the one sentence built
    from the record)) is the calculator's refusal the sums step tells in its DID NOT RUN line, and the key is not filed as held, so one corrected ask is
    accepted. A second would_refuse of the same key makes no sum: (None, None), as a limit sum that failed the proof, and the job counts it unproven
    (the row goes to the list as not proven; no loop). None = the sum goes on (0, report, proved, cannot_tell)."""
    from . import limit_source, review_limits
    if not limit_source.acts() or not isinstance(rec, dict) or rec.get("verdict") != "would_refuse":
        return None
    sentence = limit_source.refusal_sentence(rec)
    if not sentence:
        return None
    lab = str(c.get("label") or c.get("action") or "calculation")[:80]
    key = str(rec.get("limit_key") or "") or lab
    held = d.setdefault("limit_source_refused", {})
    held[key] = int(held.get(key) or 0) + 1
    if held[key] == 1:
        rec["acted"] = "not run"
        return None, (lab, sentence)
    rec["acted"] = "not proven"
    review_limits.count_unproven(d, lab, "the value's figure stands only in a clause that a later clause changes")
    return None, None


def _limit_sum_in_force(c: dict, d: dict) -> tuple | None:
    """(b31 S77, CRISSA_FILL_LIMIT_SUM_IN_FORCE report | 1; nothing at 0) A limit sum whose value stands only in clauses that a later clause of the chain's own
    later-effect record names is not made on them. report: d['limit_sum_not_in_force'] gets one record (label, row, clause, file, struck_by, words, figures) and the sum goes on.
    1: as the source rule's acting road: the first time (None, (label, the sentence)) is the DID NOT RUN line's form and the key is not filed as held; a second
    time of the same key makes no sum (None, None) and counts it unproven (no loop). Never raises. None = the sum goes on."""
    from . import limit_source, review_limits, row_block
    if not limit_source.sum_on():
        return None
    try:
        a = c.get("args") if isinstance(c.get("args"), dict) else {}
        titles = [x.get("title") for x in d.get("row_index") or []]
        ri = row_block.match_row(str(c.get("label") or ""), titles)
        rec = limit_source.not_in_force(a, titles[ri] if ri is not None else None, d.get("row_card"), _later_effect().records(d), limit_source.current())
        if rec is None:
            return None
        lab = str(c.get("label") or c.get("action") or "calculation")[:80]
        rec["label"] = lab
        rows = d.setdefault("limit_sum_not_in_force", [])
        if len(rows) < limit_source.RECORDS_MAX:
            rows.append(rec)
        if not limit_source.sum_acts():
            return None
        key = str(row_block.limit_key(c, titles) or "") or lab
        held = d.setdefault("limit_sum_not_in_force_refused", {})
        held[key] = int(held.get(key) or 0) + 1
        if held[key] == 1:
            rec["acted"] = "not run"
            return None, (lab, limit_source.not_in_force_sentence(rec, a))
        rec["acted"] = "not proven"
        review_limits.count_unproven(d, lab, "the value's figure stands only in a clause that a later clause names")
        return None, None
    except Exception:  # noqa: BLE001 - a record that cannot be made is no record; the sum goes on as it was
        return None


def _job_number(name: str):
    """The trailing number of a job's name ('job-3' -> 3); None when it has none."""
    m = re.search(r"(\d+)$", str(name or ""))
    return int(m.group(1)) if m else None


def _limit_source_earlier(jid: str, d: dict) -> None:
    """(b31 S50, CRISSA_FILL_LIMIT_SOURCE report | 1; DATA ONLY) d['limit_source_refused_before'] = {limit_key: [{job, acted}]}: a key this chain's
    source record calls would_refuse that an EARLIER job of the same run (a chain file of the same folder with a lower job number) already
    recorded as would_refuse. 'acted' = what that job did ('not run', 'not proven', None at report). Nothing is read by any ask; nothing acts.
    Never raises."""
    from . import limit_source
    if not limit_source.on():
        return
    try:
        keys = {str(r.get("limit_key")) for r in d.get("limit_source") or [] if isinstance(r, dict) and r.get("verdict") == "would_refuse" and r.get("limit_key")}
        mine = _job_number(jid)
        if not keys or mine is None:
            return
        found: dict = {}
        for f in sorted(_side(jid).parent.glob("*" + SIDE_SUFFIX)):
            name = f.name[:-len(SIDE_SUFFIX)]
            n = _job_number(name)
            if name == str(jid) or n is None or n >= mine:
                continue
            try:
                other = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for r in (other.get("limit_source") or []) if isinstance(other, dict) else []:
                if isinstance(r, dict) and r.get("verdict") == "would_refuse" and str(r.get("limit_key")) in keys:
                    item = {"job": name, "acted": r.get("acted")}
                    if item not in found.setdefault(str(r["limit_key"]), []):
                        found[str(r["limit_key"])].append(item)
        if found:
            d["limit_source_refused_before"] = found
    except Exception:  # noqa: BLE001 - a record that cannot be made is no record
        return


def _silent_drop(d: dict, rec: dict) -> None:
    """(b31 S50, CRISSA_FILL_LIMIT_SOURCE report | 1; DATA ONLY) d['limit_silent_drops'] gets one record for a sum a guard drops without any DID NOT RUN
    line ('told': False). Never raises."""
    try:
        from . import limit_source
        if limit_source.on():
            d.setdefault("limit_silent_drops", []).append(dict(rec, told=False))
    except Exception:  # noqa: BLE001
        return


def _calcs_cut(d: dict, rnd, cut: list) -> None:
    """(b31 S50, CRISSA_FILL_LIMIT_SOURCE report | 1; DATA ONLY) d['calcs_cut']: each calculation the MAX_CALCS cap cut from the tail of a sums round
    (round, label, action, limit_key where it is a limit sum). Never raises."""
    try:
        from . import limit_source, row_block
        if not cut or not limit_source.on():
            return
        titles = [x.get("title") for x in d.get("row_index") or []]
        for c in cut:
            if not isinstance(c, dict):
                continue
            a = c.get("args") if isinstance(c.get("args"), dict) else {}
            item = {"round": rnd, "label": str(c.get("label") or a.get("label") or "")[:120], "action": str(c.get("action") or "")}
            lk = row_block.limit_key(c, titles)
            if lk:
                item["limit_key"] = lk
            d.setdefault("calcs_cut", []).append(item)
    except Exception:  # noqa: BLE001
        return


def _limit_source_prepare(jid: str, args: dict):
    """(b31 S44, CRISSA_FILL_LIMIT_SOURCE report) What the rule reads of the chain's documents (None at 0 and for a compare job). Where the later-effect
    ask is made at all (the in-force switch on and CRISSA_FILL_LATER_EFFECT not 0) it is made HERE, once, ahead of the first sums ask: the fill's
    block then finds every unit judged and asks nothing again. Never raises: a chain that cannot be read has no context and the rule cannot tell."""
    from . import limit_source
    if not (limit_source.on() or limit_source.sum_on()) or is_compare(args):          # b31 S77: the in-force rule for a sum reads the same context
        return None
    try:
        from . import helpers_call as hc, local_docs, review_call
        d = _load(jid)
        if not d.get("docs"):
            return None
        template, roots = template_of(args), _roots(args)
        fields = _placeholders(template, roots)
        units: list = []
        for doc in _job_docs(args):
            path, err = local_docs.resolve_readable_file(doc, roots=roots, read_outputs=True)
            if err or path is None:
                continue
            try:
                units += review_call.units_of(path, {})
            except Exception:  # noqa: BLE001
                continue
        if not units:
            return None
        ctx = limit_source.context(units)
        if ctx["on"]:
            names = [Path(str(x.get("file") or "?")).name for x in (ordered_docs(d) if doc_labels_mode() == "1" else (d.get("docs") or []))]
            order = names[::-1] if doc_labels_mode() == "1" else names
            spans = ctx["spans"]
            files = [f for f in order if f in spans] + [f for f in spans if f not in order]
            cands = hc.later_effect_cands(_in_force_shown().context(units), files) if spans else []
            if cands:
                judge = _later_effect_judge(d, args, template, roots, fields)
                if judge is not None:
                    judge(cands)
                    _store(jid, d)
        return ctx
    except Exception:  # noqa: BLE001
        return None


def step_sums(job: dict) -> dict:
    ctx = _limit_source_prepare(job["id"], job.get("args") or {})
    from . import limit_source
    with limit_source.scope(ctx):
        return _step_sums(job)


def _sums_figures_text(jid: str, rnd: int, d: dict, args: dict, fields: list, calcs: list) -> str:
    """(b31 12-28, CRISSA_SUMS_ASK_FIGURES 1) The text the retry gets beside its DID NOT RUN line: for each refused operand that equals exactly a key of
    the template's field list, the fact lines the reading recorded for that field's label (the first ask's own lines) or that no paper recorded a figure.
    '' at 0 (the retry is as it was). One log row of COUNTS, never a figure or a word of a document."""
    try:
        from . import sums_ask_figures as _saf
        if not _saf.on() or not calcs or is_compare(args):          # a compare job: both deals' facts could stand under one key and the DOCUMENT lines do not name the deal as the first ask's do: today's retry
            return ""
        text, counts = _saf.block(d, calcs, fields, field_labels(template_of(args), _roots(args)), lambda doc, f: _fact_line(doc, f, {}, False),
                                  lambda doc: "DOCUMENT %s" % Path(str(doc.get("file") or "?")).name)
        _job_row(dict(counts, event="sums_retry_figures", job=jid, round=rnd, added_chars=len(text)))
        return text
    except Exception:  # noqa: BLE001 - the retry goes out as it was
        return ""


def _step_sums(job: dict) -> dict:
    jid, args = job["id"], job.get("args") or {}
    from . import limit_source
    d = _load(jid)
    if not d.get("docs"):
        raise ChainStop("The sums could not be run: the helpers' facts were not kept for this job.")
    cmp_ = is_compare(args)
    fields = _placeholders(template_of(args), _roots(args))
    head = _deals_head(args) if cmp_ else ""
    ran = 0
    failed: dict = {}                                    # label -> why: a calculation the calculator refused is NOT a sum; it is asked for again
    refused_calc: dict = {}                              # b31 12-28: label -> the refused calculation itself (its operands), for CRISSA_SUMS_ASK_FIGURES
    limit_text = _limit_ask_text(d, args)
    titles = _row_titles_for_sums(d, args, fields)                                          # b31 row-block: [] unless the limit sums or the row sums are on
    if not cmp_:
        from . import typed_rows as _tr
        if _tr.period_join_sums_on():
            try:
                _pj_docs = _job_docs(args)                     # b31 S51: the paths the job was given (the kept facts hold a bare file name, which no reopen finds)
                if _tr.run_period_join_calcs(d, _pj_docs, template_of(args), _roots(args), fields):
                    _store(jid, d)
            except Exception:  # noqa: BLE001
                pass
    _limit_prior_load(d, args, template_of(args), _roots(args), fields, titles)       # b31 S17 d: the first round's limit sums of the held draft
    _limit_day_carry(d)                                                                # b31 S40: the held draft's day relation stands in this round's sums
    seen_limits = _limit_keys_held(d)
    memo_titles, memo_row_ask = _memo_row_ask(args, fields, cmp_)      # b31 memo-vs-list mend 2 (CRISSA_MEMO_ROWS_WORKED_OUT 1): each calculation may name the row it is for
    form_failed: dict = {}
    _row_card_run(d, args, template_of(args), _roots(args), fields)                      # b31 S43 (CRISSA_FILL_ROW_CARD report): what each checklist row is about, asked once for the chain
    _subject_card_run(d, args, template_of(args), _roots(args), fields)
    if d.get("row_card") or d.get("row_card_unjudged") or d.get("row_card_subject"):
        _store(jid, d)
    if _subject_pairs_run(d, args, template_of(args), _roots(args), fields):                # b31 12-28 (CRISSA_FILL_SUBJECT_PAIRS report | 1): which earlier clause a later clause changes with no number named
        _store(jid, d)
    _limit_direction_run(jid, d, args, template_of(args), _roots(args), fields)          # b31 S55 (CRISSA_FILL_LIMIT_DIRECTION report): which way each row's limit runs, asked once for the chain
    for rnd in range(MAX_SUM_ROUNDS):
        ask = "%sFIELDS: %s\n\n%s" % (head, fields_line(fields, template_of(args), _roots(args)), _facts_text(d, _deal_map(args) if cmp_ else None))
        ask += uncovered_line(fields, field_labels(template_of(args), _roots(args)), d)
        ask += _date_ask_line()
        ask += limit_text
        ask += memo_row_ask
        if failed:
            ask += ("\n\nDID NOT RUN (the calculator refused them): " + "; ".join("%s: %s" % (k, v) for k, v in failed.items()) +
                    ". Give each again with arguments that are figures of a fact or of a SUM listed above; a calculation that needs the "
                    "result of another goes in a later round, after that SUM is listed.")
            ask += _sums_figures_text(jid, rnd + 1, d, args, fields, [refused_calc[k] for k in failed if k in refused_calc])      # b31 12-28 (CRISSA_SUMS_ASK_FIGURES 1): what the reading recorded for a refused field name
        try:
            o = _ask(_sums_system(), ask, label="sums-%s" % jid, max_tokens=2600)
        except Exception as exc:  # noqa: BLE001
            raise ChainStop("The sums could not be run: %s." % (str(exc)[:100] or type(exc).__name__))
        calcs = [c for c in (o.get("calcs") or []) if isinstance(c, dict)]
        _calcs_cut(d, rnd + 1, calcs[MAX_CALCS:])                    # b31 S50 (data only): what the cap cuts is recorded
        if calculate_call_limit_on():
            _limit_direction_would(d, calcs[MAX_CALCS:], rnd + 1, cut=True)        # b31 S60 (report | 1; data only): the cut sums' kinds against the row's
        calcs = calcs[:MAX_CALCS]
        if limit_source.on():
            d["limit_round"] = rnd + 1                                # b31 S50 (data only): the round a drop below happened in
        keys: dict = {}
        if calcs and calculate_call_limit_on():          # b31 row-block: a limit_check the job already holds is answered from the first (nothing new is listed, nothing counted)
            from . import row_block
            _limit_direction_would(d, calcs, rnd + 1)                  # b31 S55 (report; data only): the row's kind against each listed kind
            _limit_direction_apply(d, calcs)                           # b31 S60 (CRISSA_FILL_LIMIT_DIRECTION 1): a sum runs with its row's kind; the listed kind is kept beside it
            fresh: list = []
            for c in calcs:
                k = row_block.limit_key(c, titles)
                if k and (k in seen_limits or k in keys.values()):
                    d["limit_repeats"] = int(d.get("limit_repeats") or 0) + 1
                    _silent_drop(d, {"guard": "repeat", "round": rnd + 1, "label": str(c.get("label") or "")[:120], "dropped": k,
                                     "held_as": "unproven" if k in (d.get("limit_unproven_keys") or []) else "sum"})      # b31 S50 (data only)
                    continue
                if k:
                    keys[id(c)] = k
                fresh.append(c)
            fresh = [c for c in fresh if not _limit_day_withheld(d, c)]      # b31 S40: a number limit sum of a row that holds a day relation is withheld
            fresh = _limit_prior_refuse(d, fresh)         # b31 S17 d: the first round's sum for the same figures stands
            calcs = _limit_disagree(d, fresh)             # b31 limit-direction: two sums of one row that point opposite ways make neither
            seen_limits.update(d.get("limit_unproven_keys") or [])
            calcs = _limit_day_first(calcs)               # b31 S40: a round's day relations run before its number limit sums
        if not calcs:
            if derived_uncovered(fields, field_labels(template_of(args), _roots(args)), d):
                continue                                  # derived fields are still stated by no sum: ask again, naming them
            break
        for c in calcs:
            if id(c) in keys and _limit_day_withheld(d, c):         # b31 S40: a day relation made earlier in this round wins over this number sum
                continue
            if memo_titles:
                from . import row_block as _rb
                c["_row"] = _rb.exact_row(c.get("row"), memo_titles)
            r, why = _run_guarded_calc(c, d)
            if why:
                failed[why[0]] = why[1]
                refused_calc[why[0]] = c
                if id(c) in keys and calculate_call_limit_dates_on():
                    form_failed[why[0]] = keys[id(c)]         # b31 S41: its key is not filed as held; the same two days asked again in the right form run
                continue
            if r is None:
                if id(c) in keys:
                    seen_limits.add(keys[id(c)])          # b31 limit-clean: a limit sum that failed the proof is not asked for again, round after round
                    d.setdefault("limit_unproven_keys", []).append(keys[id(c)])
                continue
            label = r.get("label", "")
            failed.pop(label, None)
            refused_calc.pop(label, None)
            d.setdefault("sums", []).append(dict({"label": label, "result": r["result"]}, **({"limit_key": keys[id(c)]} if id(c) in keys else {}),
                                                 **({"date_calc": True} if str(c.get("action") or "").strip().lower() in calculate_call_date_actions() else {})))
            if id(c) in keys:
                seen_limits.add(keys[id(c)])
                for _fl in [x for x, kk in form_failed.items() if kk == keys[id(c)]]:
                    form_failed.pop(_fl, None)
                    failed.pop(_fl, None)                  # b31 S41: the day ask told as refused for its form ran in the right form
                _limit_day_purge(d)                       # b31 S40: a day relation just listed withholds the row's number sums listed before it
            ran += 1
            _work_sum(jid, c, r["_run"])
        _store(jid, d)
    _limit_source_earlier(jid, d)                             # b31 S50 (data only): a would_refuse key an earlier job of the run already held
    if d.get("limit_repeats") or d.get("row_index") or d.get("limit_source_refused_before") or d.get("calcs_cut") or d.get("limit_silent_drops"):
        _store(jid, d)                                        # b31 row-block: what the last round recorded (repeats left out, the rows' standards)
    helped = sum(len(x.get("calcs") or []) for x in d["docs"])
    miss = derived_uncovered(fields, field_labels(template_of(args), _roots(args)), d)
    left = len(failed) + len(miss)
    total = ran + helped
    return {"result": "%d sum%s run by the calculator (%d by the helpers inside their documents, %d across documents); %d not run%s." % (
        total, "" if total == 1 else "s", helped, ran, left, (": " + ", ".join(miss)) if miss else ""), "line": ""}


def sum_values(d: dict) -> list:
    """[(value name, value text, the sum's result)] for every named value a SUM's own result states ('Cap Rate: 5.7583%', 'Annual Debt
    Service: $461,049.04'): the calculator names what it returns, so this reads names from the result, never from a label."""
    out = []
    for sm in d.get("sums") or []:
        res = str(sm.get("result") or "")
        for part in res.split(" | "):
            m = re.match(r"^([A-Za-z][A-Za-z \-/]{1,40}?)(?: \([^)]*\))?:\s*(\S+)", part.strip())
            if m and not part.startswith(("WARNING", "Result")) and re.search(r"\d", m.group(2)):
                out.append((m.group(1).strip(), m.group(2).rstrip(".,;"), res))
    return out


def _figure_only(text: str) -> bool:
    """A value that is one figure and at most three plain words with it ('$461,049.04', '21,600 SF', '2.731%'): the typed value of a figure
    cell. Prose that holds a figure ('Clause 12.1 caps the liability at three months') is not one."""
    from . import review_call
    t = str(text or "")
    return len(review_call.numbers(t)) == 1 and len(_tok(re.sub(r"[\d$,.%()+/-]|\bx\b", " ", t))) <= 3


def prefer_calculations(values: dict, fields: list, labels: dict, d: dict, tables=None) -> list:
    """A calculated field takes the job's own calculation over a document's claim of the same figure: where a SUM's result names a value for
    a field whose own words contain that name (Cap Rate, DSCR, Annual Debt Service) and the field holds a figure or nothing, the sum's value
    is written. [{field, was, now, sum}] of what was changed, and the document's figure goes into the text field about risks or
    discrepancies. The calculator's own named values decide, never a deal's names. b31 limit-clean: (A, always on) a field of a table row
    (tables, the template's own structure: a row with a cell in two or more columns) is a finding, a clause reference or a note, never a
    calculated figure, and a field that holds prose is not a figure cell: neither is overwritten. (B, CRISSA_FILL_CALC_BY_STRUCTURE 1) no list
    of words picks the fields: any other figure field may take a sum; at 0 the list of derived words still does."""
    from . import review_call
    changed = []
    named = [(n, v, r, review_call.concepts(n)) for n, v, r in sum_values(d)]
    tables = set(tables or ())
    by_structure = calc_by_structure_on()
    for f in fields:
        cur0 = str(values.get(f) or "").strip()
        if f in tables or (cur0 and cur0.lower() != NOT_STATED.lower() and not _figure_only(cur0)):
            continue                                       # guard A, always on: a table row's cell and a prose value are never overwritten
        if not by_structure and not (set(_tok("%s %s" % ((labels or {}).get(f) or "", f))) & _DERIVED_WORDS):
            continue                                       # switch 0: the list of words still picks the fields that may take a sum
        want = review_call.concepts(str((labels or {}).get(f) or "") + " " + re.sub(r"[_.]+", " ", str(f)))
        best = None
        for n, v, r, c in named:
            if c and c <= want and (best is None or len(c) > len(best[3])):
                best = (n, v, r, c)
        if not best:
            continue
        cur = str(values.get(f) or "").strip()
        if cur and cur.lower() != NOT_STATED.lower():
            a, b = review_call.numbers(cur), review_call.numbers(best[1])
            if a and b and review_call._match(a[0][0], a[0][1], a[0][2], b[0][0], b[0][1], b[0][2]):
                continue
        values[f] = best[1]
        changed.append({"field": f, "was": cur, "now": best[1], "sum": best[2][:120]})
    for ch in changed:
        logging.getLogger(__name__).info("job sum outranks the written figure: %s %r -> %r", ch["field"], ch["was"], ch["now"])
        if ch["was"] and ch["was"].lower() != NOT_STATED.lower():
            for g in fields:
                if re.search(r"risk|discrepan|note", g, re.I) and g in values:
                    values[g] = (str(values[g]).strip() + " " if str(values[g]).strip().lower() != NOT_STATED.lower() else "") + (
                        "A document states %s for %s; this job's own calculation gives %s, and that is the figure written." % (
                            ch["was"], re.sub(r"[_.]+", " ", ch["field"]), ch["now"]))
                    break
    return changed


REMARK_ENV = "CRISSA_FILL_REMARK_BLANK"
REMARK_MAX_FIELDS = 60
BLANK_SOURCE = "left blank: room for a remark, nothing to add"
REMARK_SYSTEM = (
    "You sort the fields of a template that the documents did not answer. Reply with JSON only: "
    "{\"remark\": [field names]}. A field goes in remark only when it is optional room for an extra comment or note of "
    "the writer, and the finished document reads complete with that field empty. A field the document needs filled "
    "stays out of the list: a figure, a date, a name, a term, a clause, a finding, an answer, a recommendation, a summary, "
    "a list of issues, a yes or no. It will read Not stated. When unsure, leave the field out."
)


def remark_mode(env=None) -> str:
    """CRISSA_FILL_REMARK_BLANK: report (default: the extra ask runs and the record says which fields WOULD be left blank) | 1 (acts) | 0 (no ask)."""
    e = os.environ if env is None else env
    v = str(e.get(REMARK_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report"


def _remark_fields(jid: str, args: dict, template: str, roots, no_answer: list) -> list:
    """The fields (of those with no answer) that the brain names as room for the writer's own remark. ONE small ask after the fill; only
    names that were asked are taken; any error or other shape = []. More than REMARK_MAX_FIELDS = no ask."""
    if not no_answer or len(no_answer) > REMARK_MAX_FIELDS:
        return []
    try:
        # 12-23 (the foreman): ONLY A TABLE ROW'S CELL CAN BE LEFT BLANK. A lone field of a template ('Roof Warranty Expiration', a memo's
        # 'Recommendation') is something the document needs: it is never put to the brain and reads Not stated. (The brain named the lone
        # roof-warranty date a remark in 3 of 3 runs, and a memo's four lost fields once in 6: share TOOLS/REMARK-ASK-MATRIX-B30-20261223.)
        tabs = table_fields(template, roots)
        no_answer = [f for f in no_answer if f in tabs]
        if not no_answer:
            return []
        lab = field_labels(template, roots)
        lines = "\n".join("- %s: %s" % (f, lab.get(f) or re.sub(r"[_.\s-]+", " ", f).strip()) for f in no_answer)
        o = _ask(REMARK_SYSTEM, "TEMPLATE: %s\nFIELDS WITH NO ANSWER (name: label):\n%s" % (template_title(args), lines),
                 label="remark-%s" % jid, max_tokens=400)
        got = o.get("remark") if isinstance(o, dict) else None
        if not isinstance(got, list):
            return []
        asked = set(no_answer)
        out: list = []
        for x in got:
            x = x.strip() if isinstance(x, str) else None
            if x in asked and x not in out:
                out.append(x)
        return [f for f in no_answer if f in out]
    except Exception:  # noqa: BLE001
        return []


def not_stated_names(fields: list, labels: dict, spoken_max: int = 3) -> dict:
    """The fields that read Not stated, in plain words: the template's own label where it has one (short), else the field's name with its
    underscores as spaces. {'all': [every name], 'spoken': 'a, b, c and 2 more'}."""
    names = []
    for f in fields:
        lab = " ".join(str((labels or {}).get(f) or "").split())
        lab = lab if 0 < len(lab) <= 40 else re.sub(r"[_.]+", " ", f).strip()
        names.append(lab.lower())
    head = names[:spoken_max]
    sp = ", ".join(head)
    if len(names) > spoken_max:
        sp += " and %d more" % (len(names) - spoken_max)
    return {"all": names, "spoken": sp}


# ------------------------------------------------------------------ a fix of a held draft repairs only the rows the checker named (b31 fix-rows)
FIX_ROWS_ENV = "CRISSA_FILL_FIX_ROWS"
FIX_ROWS_MAX_ROUNDS = 2          # row-fix rounds a file gets by themselves; after that it stays a DRAFT until a new ask
ROW_FIX_HEAD = ("FIX THESE ROWS. The checker held each row below and says why under it; the draft's every other row is kept as it is. "
                "Write each row again as the instruction above asks for a row, from the lines of the documents shown under it: "
                "the clause number, the words of the clause between double quotation marks letter for letter, then what they mean. "
                "Answer with the values of these fields only.")
HEADING_SUBS_MAX = 8      # b31 check-holes (d): a named clause that is only a heading shows at most this many sub-clause lines, beyond the six-line cap
_SAYS_CLAUSE = re.compile(r"(?i)\bclause\s+([A-Za-z]?\.?\d+(?:\.\d+)*)")


def fix_rows_on(env=None) -> bool:
    """(CRISSA_FILL_FIX_ROWS, code default 0; b31 12-24 fix-rows.) 1 = a fill asked for a template whose latest draft in the outputs folder is
    HELD by the checker with named rows repairs ONLY those rows (the held draft's own values are the start; one ask carries the named fields,
    each with the checker's reason and the documents' own lines); 0 = a whole new fill, as before."""
    e = os.environ if env is None else env
    return str(e.get(FIX_ROWS_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _row_field(raw: str, fields: list) -> str:
    """The template field a checker reason names ('finding_3', or 'clause_1 has 3.1 inside its text'); '' when it names none."""
    s = str(raw or "").strip()
    byl = {f.lower(): f for f in fields}
    if s.lower() in byl:
        return byl[s.lower()]
    return byl.get(s.split(" ", 1)[0].lower(), "") if s else ""


def _limit_contradicted_kind() -> str:
    from . import review_call
    return review_call.LIMIT_CONTRADICTED_KIND


def _nrm_log(event: str, **kw) -> None:
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn(dict(event=event, **kw))
    except Exception:  # noqa: BLE001
        pass


def _protect_unheld(held: dict, fields: list, values: dict, origins: dict) -> list:
    """(b31 S108.) Every row the check did not hold is the held list's own value again, by code: the round's answer for it is ignored. Returns the rows
    whose new value differed (logged, never shown to the brain). A row the held list never had is left as the round wrote it."""
    ignored = []
    for f in fields:
        if f in held["named"] or f not in held["held"]:
            continue
        hv = held["held"][f]
        if str(values.get(f, "")).strip() != str(hv).strip():
            ignored.append(f)
        values[f] = hv
        if f in held.get("origins", {}):
            origins[f] = held["origins"][f]
        else:
            origins.pop(f, None)
    return ignored


def _figs(text) -> set:
    """The numbers a cell states, as floats (commas and signs out): '$1,040,000' and '6.5000%' give {1040000.0, 6.5}."""
    out = set()
    for m in re.findall(r"\d[\d,]*\.?\d*", str(text or "")):
        try:
            out.add(round(float(m.replace(",", "").rstrip(".")), 6))
        except ValueError:
            continue
    return out


def _person_stop_text(args, ocr_rows: list, user_rows: list, again: bool) -> str:
    """(b31 S108 mend 2.) The plain failure for a list whose every hold is of a kind a round cannot clear; each kind says its own reason."""
    limit_rows = [f for f in user_rows if f not in ocr_rows]
    parts = []
    if limit_rows:
        parts.append("two sums of the same figures say opposite things about the standard of %s" % ", ".join(limit_rows[:8]))
    if ocr_rows:
        parts.append("the figure of %s is found on a scanned (OCR) page alone" % ", ".join(ocr_rows[:8]))
    if limit_rows and not ocr_rows and not again:
        return "The %s is held for a person to decide: %s. Another round would only make a third sum." % (template_title(args), parts[0])      # the S25 text, as it was
    tail = ("Writing the list again cannot clear that, so nothing was written. " if again else "Another round cannot clear that, so nothing was written. ")
    look = "A person has to look at the scanned page" if ocr_rows else "A person has to decide"
    if again and ocr_rows:
        look += ", or a clean copy of the paper has to be added"
    return "The %s is held for a person to decide: %s. %s%s." % (template_title(args), "; ".join(parts), tail, look)


_REOPENED: dict = {}


def _reopen_all(held: dict | None, d: dict, jid: str = "") -> dict | None:
    """(b31 S108 mend 6, every value.) A paper that was not read whole and is read whole later re-opens EVERY row that was filled while it was not
    whole: the held draft's not-read entry for a paper this job read whole (same name and bytes) means the round is a whole fill, every row asked from
    the whole read, nothing kept 'as read'. Returns None for that round, else the held draft as it was."""
    try:
        from . import not_read as _nrr
        hit = _nrr.reopened(((held or {}).get("rec") or {}).get("not_read"), d)
        if held is not None and hit:
            _nrm_log("fix_round_reopen_all_rows", job=jid, papers=[x.get("name") for x in hit][:12])
            _REOPENED[str(jid)] = held                 # its person-rows (a scanned page alone, a contradicted limit) keep their held values, as in a fix round
            return None
    except Exception:  # noqa: BLE001
        pass
    return held


def _same_papers(rec: dict, args) -> bool:
    """(b31 S108 mend 1.) The job reads the papers the held list's record says it read (a record with none names none: the same)."""
    had = {Path(str(x)).name for x in (rec.get("papers") or [])}
    now = {Path(str(x)).name for x in job_papers(args)}
    return (not had) or had == now


def _hold_figs(held: dict, f: str) -> set:
    """The figures the review's own reasons for row f name (its 'X has <figures> ...' field text, its value, its says): a round may change these."""
    out = set()
    for r in held.get("reasons") or []:
        if not isinstance(r, dict) or str(r.get("field") or "").split(" ", 1)[0].lower() != f.lower():
            continue
        fld = str(r.get("field") or "")
        out |= _figs(fld.split(" has ", 1)[1] if " has " in fld else "") | _figs(r.get("value")) | _figs(r.get("says"))
    return out


def _keep_removed(held: dict, named: list, values: dict, origins: dict, whole: bool = False) -> list:
    """(b31 S108 mend 3, every value.) A fix round may change the figure(s) the review's reasons NAME for a held row, and never the row's other
    figures: on the whole-fill road (`whole`) a round that drops or changes any other figure of the held value keeps the held text; on any road a
    round that leaves the row with no figure at all keeps it. The round's answer goes to the record (`fix_removed`), so the review sees the held
    row again. Returns [{'field', 'old', 'asked'}]."""
    out = []
    for f in named:
        hv = held["held"].get(f)
        nv = values.get(f)
        if hv is None or nv is None or str(hv).strip() == str(nv).strip():
            continue
        lost = _figs(hv) - _figs(nv)
        if lost and (not _figs(nv) or (whole and (lost - _hold_figs(held, f)))):
            out.append({"field": f, "old": str(hv)[:300], "asked": str(nv)[:300]})
            values[f] = hv
            if f in held.get("origins", {}):
                origins[f] = held["origins"][f]
    return out


def stale_rows(rec: dict, held_values: dict, values: dict, changed: list) -> list:
    """(b31 S108 mend 1.) Rows the round did not change that were worked out from a figure of a row it did change: a calculation of the list's own
    record whose arguments hold a figure of the changed row's OLD value (and not of its new one), and an unchanged row whose value states that
    calculation's result. Data only: [{'field', 'because', 'calc'}]."""
    out = []
    calcs = [c for c in (rec.get("calcs") or []) if isinstance(c, dict)]
    for ch in changed:
        old_f, new_f = _figs(held_values.get(ch)), _figs(values.get(ch))
        gone = old_f - new_f
        if not gone:
            continue
        for c in calcs:
            args = c.get("args") if isinstance(c.get("args"), dict) else {}
            used = set()
            for v in args.values():
                used |= _figs(v)
            if not (used & gone):
                continue
            res = _figs(c.get("result"))
            for f, v in values.items():
                if f in changed or f == ch or not (res & _figs(v)):
                    continue
                if {"field": f, "because": ch, "calc": str(c.get("label") or c.get("args", {}).get("label") or "")[:80]} not in out:
                    out.append({"field": f, "because": ch, "calc": str(c.get("label") or "")[:80]})
    return out


def held_draft(args: dict, template: str, roots, fields: list) -> dict | None:
    """The row-fix road is decided from the RECORD, never from the User's words: the latest record in the outputs folder of a draft of this
    template. {'file', 'rec', 'held', 'origins', 'named', 'all_named', 'reasons', 'round'} when that draft is a DRAFT held with reasons that name rows of
    this template; None when there is none (the whole fill of before). 'named' is empty when the bound is reached (see FIX_ROWS_MAX_ROUNDS)."""
    from . import local_docs, template_fill
    src, err = local_docs.resolve_readable_file(template)
    if err or src is None:
        return None
    best, best_t = None, -1.0
    for p in sorted(template_fill.output_dir().glob("*.review.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or not rec.get("template_path"):
            continue
        try:
            same = Path(rec_template(rec)).resolve() == src.resolve()
        except OSError:
            same = False
        if same and float(rec.get("made_at") or 0) > best_t and (not talk_refill_on() or job_made(rec)):      # b31 talk-refill: the base of a fix round is the job's own list, never a partial list a talk turn wrote
            best, best_t = (p, rec), float(rec.get("made_at") or 0)
    if best is None:
        return None
    held = held_from_record(best[0].name.replace(".review.json", ""), best[1], fields)
    return _relist_change_cells(held, best[1], roots, fields)


def _relist_change_cells(held: dict | None, rec: dict, roots, fields: list) -> dict | None:
    """(b31 S23 c2) A list held only because it holds no listing of the other side's tracked changes (review_call.NO_LISTING_SAYS) is made again
    in EVERY change cell, not the first one alone: the named rows grow by every change cell of the form, each with the same reason, and the fix
    ask carries the listing the job's own read made (held['relist']). Any other hold: the held draft as it came."""
    if not held or not held.get("all_named"):
        return held
    try:
        from . import review_call
        if not any(str(r.get("says") or "") == review_call.NO_LISTING_SAYS and str(r.get("kind") or "") == review_call.CHANGE_CELL_KIND for r in held["reasons"]):
            return held
        cells = [c for c in review_call.change_cell_fields(rec, roots) if c in fields]
        if not cells:
            return held
        first = next(r for r in held["reasons"] if str(r.get("says") or "") == review_call.NO_LISTING_SAYS)
        names, reasons = list(held["all_named"]), list(held["reasons"])
        for c in cells:
            if c not in names:
                names.append(c)
                reasons.append(dict(first, field=c, value=held["held"].get(c, "")))
        held = dict(held, all_named=names, reasons=reasons, relist=True)
        held["named"] = [] if held["round"] >= FIX_ROWS_MAX_ROUNDS else list(names)
    except Exception:  # noqa: BLE001 - never worse than today's road
        return held
    return held


def held_from_record(name: str, rec: dict, fields: list) -> dict | None:
    """The row-fix start from one review record (see held_draft); None when the record is not a held DRAFT naming rows of these fields."""
    if str(rec.get("status") or "") != "DRAFT" or int(rec.get("reviews") or 0) < 1:
        return None                                       # the latest is checked, approved, or not yet checked: a fresh fill
    reasons = [r for r in (rec.get("last_reasons") or []) if isinstance(r, dict)]
    named, keep = [], []
    user_rows: list = []
    ocr_rows: list = []
    for r in reasons:
        f = _row_field(r.get("field"), fields)
        if f and str(r.get("kind") or "") == _limit_contradicted_kind():      # b31 S25: a contradicted limit is for the User; another round only makes a third sum
            if f not in user_rows:
                user_rows.append(f)
            continue
        if f and str(r.get("kind") or "") == "OCR ONLY":     # b31 S108 mend 1 (every value): a figure found only on a scanned page is never cleared by a round; a person looks at the scan
            if f not in user_rows:
                user_rows.append(f)
            if f not in ocr_rows:
                ocr_rows.append(f)
            continue
        if f and f not in named:
            named.append(f)
            keep.append(r)
    if not named and not user_rows:
        return None
    if not named:
        return {"file": name, "rec": rec, "held": {str(x.get("name")): str(x.get("value") if x.get("value") is not None else "") for x in (rec.get("fields") or []) if isinstance(x, dict) and x.get("name")},
                "origins": {str(x.get("name")): x.get("origin") for x in (rec.get("fields") or []) if isinstance(x, dict) and x.get("origin")}, "named": [], "all_named": list(user_rows), "reasons": [], "round": FIX_ROWS_MAX_ROUNDS, "user_rows": user_rows, "ocr_rows": ocr_rows}
    rounds = int((rec.get("fix_rows") or {}).get("round") or 0) if isinstance(rec.get("fix_rows"), dict) else 0
    held = {str(x.get("name")): str(x.get("value") if x.get("value") is not None else "")
            for x in (rec.get("fields") or []) if isinstance(x, dict) and x.get("name")}
    origins = {str(x.get("name")): x.get("origin") for x in (rec.get("fields") or []) if isinstance(x, dict) and x.get("origin")}
    return {"file": name, "rec": rec, "held": held, "origins": origins,
            "named": [] if rounds >= FIX_ROWS_MAX_ROUNDS else named, "all_named": named, "reasons": keep, "round": rounds}


def _row_clause_lines(d: dict, held: dict, field: str, reason: dict) -> str:
    """b31 S58 (CRISSA_CLAUSE_WITH_DOCUMENT): the per-row clause lines. 0 = _row_clause_lines_today; report = the same, and the job's record gets what
    the lookup with the document the row's words name would show (d['clause_with_document'][field]); 1 = that lookup is the answer."""
    from . import clause_doc
    mode = clause_doc.mode()
    today = _row_clause_lines_today(d, held, field, reason)
    if mode == "0" or fix_sources_on():              # (the sources road shows a clause from every document that has it)
        return today
    try:
        new, rec = _row_lines_with_document(d, held, field, reason, today)
    except Exception:  # noqa: BLE001 - never worse than today's lines
        return today
    d.setdefault("clause_with_document", {})[field] = rec
    return new if mode == "1" else today


def _row_clause_lines_today(d: dict, held: dict, field: str, reason: dict) -> str:
    """For one named row: the documents' own line of each clause the checker's reason names, the held value cites, or the same row's clause
    cell holds. '' when there is nothing to show. (b31 fix-sources, CRISSA_FIX_ROWS_SOURCES on: _row_source_lines, every document's line.)"""
    if fix_sources_on():
        return _row_source_lines(d, held, field, reason)
    from . import review_call
    lines: dict = {}
    for x in d.get("docs") or []:
        for c in x.get("clauses") or []:
            if isinstance(c, dict) and c.get("label"):
                lines.setdefault(str(c["label"]).lower(), (Path(str(x.get("file") or "")).name, str(c.get("text") or "")))
    labs: list = []
    for m in _SAYS_CLAUSE.finditer(str(reason.get("says") or "") + " " + str(reason.get("where") or "")):
        labs.append(m.group(1).lower())
    labs += review_call.clause_labels(held.get(field, ""))
    m = re.match(r"^(.*?)_(\d+)$", field)
    if m:                                                  # the row's own clause cell ('clause_3' beside 'finding_3')
        for g, v in held.items():
            m2 = re.match(r"^(.*?)_(\d+)$", g)
            if g != field and m2 and m2.group(2) == m.group(2):
                bare = re.sub(r"(?i)^clause\s+", "", v.strip())
                labs += [bare.lower()] if _CLAUSE_REF.fullmatch(bare) else review_call.cell_labels(v)
    out: list = []
    for floor in (40, 0):                  # a bare heading ('12. Limitation of Liability') says nothing, unless it is all there is
        seen: set = set()
        for lab in labs:
            if lab in seen or lab not in lines or len(out) >= 6 or len(lines[lab][1]) < floor:
                continue
            seen.add(lab)
            out.append("  Clause %s reads (%s): %s" % (lab.upper() if lab[:1].isalpha() else lab, lines[lab][0], lines[lab][1][:500]))
        if out:
            break
    shown = {m.group(1).lower() for m in (re.match(r"  Clause (\S+) reads", x) for x in out) if m}
    for lab in dict.fromkeys(labs):        # b31 check-holes (d): a named clause whose own line is a bare heading shows its sub-clauses too
        if lab not in lines or len(lines[lab][1]) >= 40:
            continue
        subs = [k for k in lines if k.startswith(lab + ".") and lines[k][0] == lines[lab][0] and "." not in k[len(lab) + 1:] and k not in shown]
        if not subs:
            continue
        if lab not in shown:                                # the heading's own line, then its sub-clauses
            shown.add(lab)
            out.append("  Clause %s reads (%s): %s" % (lab.upper() if lab[:1].isalpha() else lab, lines[lab][0], lines[lab][1][:500]))
        for k in subs[:HEADING_SUBS_MAX]:                   # (outside the six-line cap; at most HEADING_SUBS_MAX a heading)
            shown.add(k)
            out.append("  Clause %s reads (%s): %s" % (k.upper() if k[:1].isalpha() else k, lines[k][0], lines[k][1][:300]))
    return "\n".join(out)


_LINE_HEAD = re.compile(r"^  Clause (\S+) reads \((.*?)\): ", re.M)


def _row_lines_with_document(d: dict, held: dict, field: str, reason: dict, today: str) -> tuple:
    """b31 S58: the per-row clause lines with each cited clause taken from the document the row's own words name beside it (clause_doc: the
    kit's document matcher over the words next to the number). (text, record): `text` is what CRISSA_CLAUSE_WITH_DOCUMENT=1 shows; record =
    {today, with_document: ['<clause> | <file>', ...], documents: {clause: the file the words name | 'no document named'}}. A number whose
    words name no document, or one that has no clause of that number, is looked up as before (the first document that has it). A reason that
    carries a later clause (later / later_clause, or later_clauses) has that clause's own words shown first."""
    from . import clause_doc, review_call
    by_doc: dict = {}
    first: dict = {}
    for x in d.get("docs") or []:
        name = Path(str(x.get("file") or "")).name
        for c in x.get("clauses") or []:
            if isinstance(c, dict) and c.get("label"):
                lab = str(c["label"]).lower()
                by_doc.setdefault(name, {}).setdefault(lab, str(c.get("text") or ""))
                first.setdefault(lab, name)
    titles = {n: v.get("title") for n, v in doc_labels(d).items()}
    have = lambda lab: {n for n, cs in by_doc.items() if lab in cs}                       # noqa: E731
    labs: list = []                                          # (clause number, the document its words name | None)
    docs_rec: dict = {}

    def note(lab: str, f) -> None:
        labs.append((lab, f))
        if f or docs_rec.get(lab) in (None, clause_doc.NO_DOCUMENT):
            docs_rec[lab] = f or clause_doc.NO_DOCUMENT

    txt = str(reason.get("says") or "") + "\n" + str(reason.get("where") or "")
    sm = [(m.group(1).lower(), m.start(), m.end()) for m in _SAYS_CLAUSE.finditer(txt)]
    for i, (lab, _s, _e) in enumerate(sm):
        note(lab, clause_doc.document_named(txt, sm, i, titles, have(lab)))
    hv = held.get(field, "")
    hm = clause_doc.cited_spans(hv, titles)                # a figure in running words ('nine (9) months') is no clause label here; a number after a document's name ('Amendment 7') is a citation
    for i, (lab, _s, _e) in enumerate(hm):
        note(lab, clause_doc.document_named(hv, hm, i, titles, have(lab)))
    dropped: list = []
    for lab, s0, e0 in clause_doc.label_matches(hv):       # what the old reading took for clause labels and this one drops (record only)
        if lab not in {lb for lb, _s1, _e1 in hm} and lab not in dropped:
            dropped.append(lab)
    m = re.match(r"^(.*?)_(\d+)$", field)
    if m:                                                  # the row's own clause cell
        for g, v in held.items():
            m2 = re.match(r"^(.*?)_(\d+)$", g)
            if g != field and m2 and m2.group(2) == m.group(2):
                bare = re.sub(r"(?i)^clause\s+", "", v.strip())
                cell = [bare.lower()] if _CLAUSE_REF.fullmatch(bare) else clause_doc.cell_cited(v, titles)       # b31 S62: the cell is read through the same reader as the held value
                for lab in cell:
                    note(lab, clause_doc.document_for_label(v, lab, titles, have(lab)))
                for lab in review_call.cell_labels(v):
                    if lab not in cell and lab not in dropped:
                        dropped.append(lab)

    named_for: dict = {}
    for lab0, f0 in labs:
        if f0:
            named_for.setdefault(lab0, set()).add(f0)

    def pick(lab: str, f):
        f = f or (next(iter(named_for[lab])) if len(named_for.get(lab, ())) == 1 else None)      # the row's words name one document for this number somewhere: every mention is that one
        if f and lab in by_doc.get(f, {}):
            return f, by_doc[f][lab]
        return (first[lab], by_doc[first[lab]][lab]) if lab in first else None

    def fmt(lab: str, f: str, text: str) -> str:
        return "  Clause %s reads (%s): %s" % (lab.upper() if lab[:1].isalpha() else lab, f, text)

    later: list = []                                       # the later clauses the reason carries, shown first
    for it in ([{"file": reason.get("later"), "clause": reason.get("later_clause")}] if reason.get("later") and reason.get("later_clause") else []) + [
            x for x in (reason.get("later_clauses") or []) if isinstance(x, dict)]:
        lf, lc = str(it.get("file") or ""), str(it.get("clause") or "").lower()
        if lc in by_doc.get(lf, {}) and (lc, lf) not in [(a, b) for a, b, _t in later]:
            later.append((lc, lf, by_doc[lf][lc]))
    out: list = []
    keys: set = set()
    for floor in (40, 0):                  # a bare heading says nothing, unless it is all there is
        seen: set = {(a, b) for a, b, _t in later}
        for lab, f in labs:
            p = pick(lab, f)
            if p is None or (lab, p[0]) in seen or len(out) >= 6 or len(p[1]) < floor:
                continue
            seen.add((lab, p[0]))
            out.append((lab, p[0], p[1][:500]))
        if out:
            break
    keys = {(a, b) for a, b, _t in out} | {(a, b) for a, b, _t in later}
    for lab, f in list(dict.fromkeys(labs)):               # a named clause whose own line is a bare heading shows its sub-clauses too
        p = pick(lab, f)
        if p is None or len(p[1]) >= 40:
            continue
        subs = [k for k in by_doc[p[0]] if k.startswith(lab + ".") and "." not in k[len(lab) + 1:] and (k, p[0]) not in keys
                and (f or first.get(k) == p[0])]
        if not subs:
            continue
        if (lab, p[0]) not in keys:
            keys.add((lab, p[0]))
            out.append((lab, p[0], p[1][:500]))
        for k in subs[:HEADING_SUBS_MAX]:
            keys.add((k, p[0]))
            out.append((k, p[0], by_doc[p[0]][k][:300]))
    lines = [fmt(a, b, t[:500]) for a, b, t in later] + [fmt(a, b, t) for a, b, t in out]
    text = "\n".join(lines)
    heads = lambda t: ["%s | %s" % (a.lower(), b) for a, b in _LINE_HEAD.findall(t)]       # noqa: E731
    return text, {"today": heads(today), "with_document": heads(text), "documents": docs_rec, "dropped_as_figures": dropped}


def _fix_line_of(reason: dict) -> str:
    """b31 S74 (CRISSA_FIX_ROWS_FIX_LINE, 0 | 1, ships 0): the hold's own fix line under its reason ('' at 0, for a kind the table does not show, or
    when the record kept none)."""
    from . import fix_line_shown
    return fix_line_shown.ask_line(reason) if fix_line_shown.mode() == "1" else ""


def fix_rows_ask(d: dict, held: dict, fields: list, template: str, roots, extra: str = "") -> str:
    """The ONE ask of the row-fix road: only the named fields, each with its held value, the checker's reason and the documents' own lines.
    extra (b31 row-block): the block of whole clauses and sums of exactly these rows, after the rows ('' = the ask of before)."""
    named = list(held["named"])
    rows = []
    for f, r in zip(held["all_named"], held["reasons"]):
        if f not in named:
            continue
        head = "- %s = %s" % (f, " ".join(held["held"].get(f, "").split())[:700] or NOT_STATED)
        why = "  The checker: %s - %s%s" % (r.get("kind") or "FLAG", r.get("says") or "", (" [%s]" % r["where"]) if r.get("where") else "")
        lines = _row_clause_lines(d, held["held"], f, r)
        if struck_shown_on() and lines:                       # b31 nda-holds (row 11): a clause a tracked change struck in full is said so where it is shown
            lines = mark_struck_lines(lines, struck_clauses([str(ev.get("path") or "") for ev in ((held.get("rec") or {}).get("reads") or [])
                                                             if isinstance(ev, dict)], roots))
        fixl = _fix_line_of(r)
        rows.append(head + "\n" + why + (("\n" + fixl) if fixl else "") + (("\n" + lines) if lines else ""))
    if held.get("relist"):                                  # b31 S23 c2: the change cells are made again from the job's own listing of the other side's tracked changes
        from . import helpers_call as _hc
        extra = "\n\n".join(x for x in (extra, _hc.redline_into("", d)) if x)
    return "FIELDS: %s\n\n%s%s\n%s" % (fields_line(named, template, roots), printed_user_line(template, roots), ROW_FIX_HEAD, "\n".join(rows)) + (("\n\n" + extra) if extra else "")


def _record_fix_rows(w: dict, held: dict, fixed: list, left: list, kept: list | None = None, shown_fix: dict | None = None) -> None:
    """The new file's record carries how many row-fix rounds it has had (the bound is decided from the record)."""
    try:
        from . import review_call
        path = Path(str(w["out_dir"])) / str(w["name"])
        rec = review_call.load_record(path)
        if rec is not None:
            rec["fix_rows"] = {"round": int(held["round"]) + 1, "from": held["file"], "fixed": list(fixed), "held": list(left)}
            if kept is not None:                                  # b31 fix-sources: the rows kept for a source the new value dropped (switch on)
                rec["fix_rows"]["kept_for_source"] = list(kept)
            if shown_fix:                                         # b31 row-block: the clause lines the re-written rows were shown whole (the checker reads them per row)
                rec["clause_shown_fix"] = shown_fix
            old = held.get("rec") if isinstance(held.get("rec"), dict) else {}      # b31 check-holes (c): the kept rows trace as they did, so the held
            seen_r = {(r.get("path"), r.get("sheet") or "", r.get("page_start"), r.get("page_end")) for r in rec.get("reads") or [] if isinstance(r, dict)}
            seen_c = {(json.dumps(c.get("args"), sort_keys=True), c.get("result")) for c in rec.get("calcs") or [] if isinstance(c, dict)}
            reads, calcs = list(rec.get("reads") or []), list(rec.get("calcs") or [])            # record's calcs and reads are carried (no twins)
            for r in old.get("reads") or []:
                k = (r.get("path"), r.get("sheet") or "", r.get("page_start"), r.get("page_end")) if isinstance(r, dict) else None
                if k is not None and k not in seen_r:
                    seen_r.add(k)
                    reads.append(r)
            for c in old.get("calcs") or []:
                k = (json.dumps(c.get("args"), sort_keys=True), c.get("result")) if isinstance(c, dict) else None
                if k is not None and k not in seen_c:
                    seen_c.add(k)
                    calcs.append(c)
            rec["reads"], rec["calcs"] = reads, calcs
            review_call._save_record(path, rec)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ b31 fix-sources: the fix round keeps every source the held row cites
FIX_SOURCES_ENV = "CRISSA_FIX_ROWS_SOURCES"
CITE_NAMES_DOC_ENV = "CRISSA_FILL_CITE_NAMES_DOC"
FIX_SOURCES_LINES_MAX = 12      # the fix ask shows at most this many clause lines a row (it was six, from one document: two documents that both cite a clause 2 need room)


def fix_sources_on(env=None) -> bool:
    """(CRISSA_FIX_ROWS_SOURCES, code default 0; b31 12-24 fix-sources.) 1 = the row-fix ask shows every place the held value cites, in every
    document that has it, each line named by its document, the newest document first; and a row whose new value no longer names a document
    or a clause the held value named is not taken (the held row stays, named on the record as kept_for_source). 0 = the ask of before."""
    e = os.environ if env is None else env
    return str(e.get(FIX_SOURCES_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def cite_names_doc_on(env=None) -> bool:
    """(CRISSA_FILL_CITE_NAMES_DOC, code default 0; b31 12-24 fix-sources.) 1 = when more than one document of a quote job has numbered
    clauses, the fill's quote instruction asks for the document's name beside the clause number; 0 = the instruction of before."""
    e = os.environ if env is None else env
    return str(e.get(CITE_NAMES_DOC_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def docs_with_clauses(d: dict) -> int:
    """How many of the job's documents have at least one numbered clause line."""
    return sum(1 for x in d.get("docs") or [] if any(isinstance(c, dict) and c.get("label") for c in x.get("clauses") or []))


def _title_words(s: str) -> list:
    return re.findall(r"[a-z0-9]+", str(s or "").lower())


def docs_named(d: dict, text: str) -> set:
    """The file names of the documents a text names: its file name, or a word of its own title (four letters or more) that
    no other document's title holds ('First Amendment' names the amendment; 'Lease', in both titles, names neither). Facts of
    writing, never a meaning."""
    lab = doc_labels(d)
    return docs_named_by_titles({name: v.get("title") for name, v in lab.items()}, text)


def docs_named_by_titles(titles: dict, text: str) -> set:
    """docs_named over {file name: title} (the matcher alone; b31 S58 gives the checker, which reads its documents' own opening lines, the same one)."""
    low = str(text or "").lower()
    hay = set(_title_words(text))
    toks = {name: set(_title_words(t)) for name, t in titles.items()}
    out: set = set()
    for name, ws in toks.items():
        if name.lower() in low:
            out.add(name)
            continue
        own = {w for w in ws if len(w) >= 4 and not any(w in o for n2, o in toks.items() if n2 != name)}
        if own & hay:
            out.add(name)
    return out


def _source_label(d: dict, doc: dict, lab: dict) -> str:
    name = Path(str(doc.get("file") or "?")).name
    t = (lab.get(name) or {}).get("title") or ""
    return "%s, %s" % (t, name) if t else name


def _cited_labels(value: str) -> list:
    """The clause numbers a held value CITES: a number after the word clause / section / article, or a dotted number ('4.2', 'B.2'). A bare
    whole number elsewhere in the words ('Lease Year 1', 'a 3 percent rise') is a figure, not a citation, and shows no clause."""
    from . import clause_doc
    return clause_doc.cited_labels(value)                  # b31 S58: the one reader of a citation (clause_doc.cited_spans)


def _row_source_lines(d: dict, held: dict, field: str, reason: dict) -> str:
    """b31 fix-sources: for one named row, the line of EVERY clause the checker's reason names, the held value cites or the row's clause
    cell holds, in EVERY document that has a clause of that number (a lease's clause 2 and an amendment's clause 2 both), each labelled
    '(title, file)', the newest document first (the order the job's documents carry in their own opening lines). A bare heading shows its
    sub-clauses as before. At most FIX_SOURCES_LINES_MAX lines, then the heading's sub-clauses."""
    from . import review_call
    lab = doc_labels(d)
    docs = list(reversed(ordered_docs(d)))
    lines: dict = {}                                       # label -> [(document label, text)] newest document first
    for x in docs:
        for c in x.get("clauses") or []:
            if isinstance(c, dict) and c.get("label"):
                lines.setdefault(str(c["label"]).lower(), []).append((_source_label(d, x, lab), str(c.get("text") or ""), Path(str(x.get("file") or "")).name))
    labs: list = []
    for m in _SAYS_CLAUSE.finditer(str(reason.get("says") or "") + " " + str(reason.get("where") or "")):
        labs.append(m.group(1).lower())
    labs += _cited_labels(held.get(field, ""))
    m = re.match(r"^(.*?)_(\d+)$", field)
    if m:
        for g, v in held.items():
            m2 = re.match(r"^(.*?)_(\d+)$", g)
            if g != field and m2 and m2.group(2) == m.group(2):
                bare = re.sub(r"(?i)^clause\s+", "", v.strip())
                labs += [bare.lower()] if _CLAUSE_REF.fullmatch(bare) else _cited_labels(v)
    out: list = []
    for floor in (40, 0):                  # a bare heading says nothing, unless it is all there is
        seen: set = set()
        for lb in labs:
            if lb in seen or lb not in lines or max(len(t) for _w, t, _f in lines[lb]) < floor:
                continue
            seen.add(lb)
            for who, text, _f in lines[lb]:           # (a clause is shown in every document that has it, when any of them says more than a heading)
                if len(out) < FIX_SOURCES_LINES_MAX:
                    out.append("  Clause %s reads (%s): %s" % (lb.upper() if lb[:1].isalpha() else lb, who, text[:500]))
        if out:
            break
    shown = {(m.group(1).lower(), m.group(2)) for m in (re.match(r"  Clause (\S+) reads \((.*?)\): ", x) for x in out) if m}
    for lb in dict.fromkeys(labs):         # a heading's own line is bare: its sub-clauses show too (as before, outside the cap)
        for who, text, fname in lines.get(lb, []):
            if len(text) >= 40:
                continue
            subs = [(k, w2, t2) for k, v2 in lines.items() if k.startswith(lb + ".") and "." not in k[len(lb) + 1:]
                    for w2, t2, f2 in v2 if f2 == fname and (k, w2) not in shown]
            if not subs:
                continue
            if (lb, who) not in shown:
                shown.add((lb, who))
                out.append("  Clause %s reads (%s): %s" % (lb.upper() if lb[:1].isalpha() else lb, who, text[:500]))
            for k, w2, t2 in subs[:HEADING_SUBS_MAX]:
                shown.add((k, w2))
                out.append("  Clause %s reads (%s): %s" % (k.upper() if k[:1].isalpha() else k, w2, t2[:300]))
    if _in_force_shown().on() and reason.get("later") and reason.get("later_clause"):     # b31 in-force-shown: the later clause the check names, first
        _lc = str(reason["later_clause"]).lower()
        _own = [(who, text) for who, text, fname in lines.get(_lc, []) if fname == reason["later"]]
        _new = ["  Clause %s reads (%s): %s" % (_lc.upper() if _lc[:1].isalpha() else _lc, who, text[:500]) for who, text in _own[:1]]
        out = [x for x in _new if x not in out] + out
    return "\n".join(out)


def _holds_label(have: set, lab: str) -> bool:
    """A clause number is held by a value that names it, one of its sub-clauses, or the clause it is a sub-clause of."""
    return any(h == lab or h.startswith(lab + ".") or lab.startswith(h + ".") for h in have)


def lost_sources(d: dict, held_value: str, new_value: str, reason: dict | None = None) -> dict:
    """What the new value of a row no longer names that the held value named: {'clauses': [...], 'documents': [file names]}. A clause the
    checker's own reason names is the thing it asked to be put right and may be replaced; every other clause number, and every document
    the held value names, must still be named. Only a number that is a numbered line of a document the job read counts as a clause."""
    from . import review_call
    r = reason or {}
    asked = set(review_call.clause_labels(str(r.get("says") or "") + " " + str(r.get("where") or "")))
    have = set(review_call.clause_labels(new_value))
    known = {str(c["label"]).lower() for x in d.get("docs") or [] for c in x.get("clauses") or [] if isinstance(c, dict) and c.get("label")}
    lost_c = [lab for lab in dict.fromkeys(review_call.clause_labels(held_value))      # (only a number that is a numbered line of a document read: '3.00 %' is not a clause)
              if lab in known and lab not in asked and not _holds_label(have, lab)]
    lost_d = sorted(docs_named(d, held_value) - docs_named(d, new_value))
    return {"clauses": lost_c, "documents": lost_d}


def kept_rows_for_source(d: dict, rf: dict, base: dict, got: dict, fixed: list) -> list:
    """The rows of this fix round whose new value dropped a source the held value named: [{field, clauses, documents}] (the held row stays)."""
    out: list = []
    why = {f: r for f, r in zip(rf["all_named"], rf["reasons"])}
    for f in fixed:
        try:
            lost = lost_sources(d, str(base.get(f) or ""), str(got.get(f) or ""), why.get(f))
        except Exception:  # noqa: BLE001 - a check that could not be made keeps nothing back, and says nothing it cannot back
            continue
        if lost["clauses"] or lost["documents"]:
            out.append({"field": f, "clauses": lost["clauses"], "documents": lost["documents"]})
    return out


def unchanged_by_code(d: dict, template: str, roots, values: dict, only: list | None = None) -> dict:
    """(CRISSA_FILL_UNCHANGED_BY_CODE, b31 S17 b, S23 b2) {change cell: the sentence} for each filled change cell beside a clause the listing of the
    other side's tracked changes shows NO change to (and, unless the fill wrote Not stated, no comment). Code writes it from the listing,
    whatever the fill wrote (that is kept in d['fill_said'], never shown); it is no gap, no fact the documents lack, and it is never counted or
    said as 'Not stated'. {} with the switch off, no listing, a cut listing, or on any trouble."""
    try:
        from . import review_call, review_ledger
        if not review_call.unchanged_by_code_on():
            return {}
        snap = review_ledger.snapshot()
        rec = {"template_path": template, "reads": list(snap["reads"]), "read_as": read_as_lines(d),
               "fields": [{"name": k, "value": v} for k, v in values.items()]}
        units, _n = review_call.source_units(list(rec["reads"]), roots, template_path=str(template))
        kept: list = []
        got = review_call.unchanged_change_cells(rec, units, roots, kept)
        if kept:                                                           # b31 S23 b2-guard: cells that trace to a listed change stay the fill's
            d.setdefault("fill_kept", {}).update({k["field"]: k["mark"] for k in kept if only is None or k["field"] in only})
        out = {c["field"]: review_call.UNCHANGED_TEXT for c in got if only is None or c["field"] in only}
        for c in got:                                                      # b31 S23 b2: what the fill wrote there is kept in the job's record (fill_said), never shown
            if c["field"] in out and c.get("said") and c["said"] != NOT_STATED:
                d.setdefault("fill_said", {})[c["field"]] = c["said"]
        return out
    except Exception:  # noqa: BLE001 - never worse than the brain's own answer
        return {}


def step_fill(job: dict) -> dict:
    """The fill step. S103 mend 1: the facts text's room (CRISSA_READ_EVERY_PAPER) is set from the serving brain for this step only."""
    from . import read_every_paper
    try:
        return _step_fill_inner(job)
    finally:
        read_every_paper.set_room(None)


def _step_fill_inner(job: dict) -> dict:
    jid, args = job["id"], job.get("args") or {}
    d = _load(jid)
    if not d.get("docs"):
        raise ChainStop("The template could not be filled: the helpers' facts were not kept for this job.")
    template = template_of(args)
    cmp_ = is_compare(args)
    roots = _roots(args)
    fields = _placeholders(template, roots)
    head = _deals_head(args) if cmp_ else ""
    qj = (not cmp_) and quote_job(args)                       # b31 law-quote: the documents' own words go to this ask (a checklist-shaped form)
    wt = _words_text(d) if qj else ""
    from . import helpers_call as _hc
    wt = wt if cmp_ else _hc.redline_into(wt, d)               # b31 N4: a Word file's tracked changes, listed (CRISSA_JOB_REDLINE)
    _cw = ""
    if qj:                                                      # b31 clause-whole (CRISSA_FILL_CLAUSE_WHOLE): the whole clauses the checklist's rows point to
        _cw, _cw_shown = clause_whole_for_job(d, args, template, roots, fields, _hc.clause_whole_on(), with_sums=_row_block().row_sums_on())
        if _cw:
            wt = (wt + "\n\n" if wt else "") + _cw
    _placed = ((d.get("row_sums") or {}).get("placed_idx") or None) if (_cw and _row_block().row_sums_on()) else None     # b31 row-block: these sums stand with their rows
    from . import memo_rows
    mfound, mlone = memo_rows.for_job(args, template, roots, fields)     # b31 memo-rows: a memo of lone fields goes with the matter's filled list
    if mfound is not None and memo_rows.mode() == "1":
        wt = (wt + "\n\n" if wt else "") + memo_rows.rows_text(mfound)
        d["list_text"] = memo_rows.source_text(mfound)
    view = d
    if qj and wt and facts_plain_mode() != "0":           # b31 law-repair, fault 2: the facts that only repeat a field's name (CRISSA_FILL_FACTS_PLAIN)
        try:
            kept, n_out = plain_facts(d, list(field_labels(template, roots).values()))
            if facts_plain_mode() == "1":
                view = kept
                d["facts_plain"] = {"left_out": n_out}
            else:
                d["facts_plain"] = {"would_leave_out": n_out}
        except Exception:  # noqa: BLE001
            view = d
    if qj and wt and doc_labels_mode() == "report":
        try:        # b31 doc-governs: report only: the ask of today is sent; the size of the labelled one is kept in the job file
            _old_n = len(_facts_text(view, None, words=True, docs_as="0")) + len(wt)
            _new_n = len(_facts_text(view, None, words=True, docs_as="1")) + len(_words_text(d, docs_as="1"))
            d["doc_labels"] = {"chars_now": _old_n, "chars_if_on": _new_n,
                               "order_now": [Path(str(x.get("file"))).name for x in (d.get("docs") or [])],
                               "order_if_on": [Path(str(x.get("file"))).name for x in ordered_docs(d)]}
        except Exception:  # noqa: BLE001
            pass
    rf = None                                                   # b31 fix-rows: the held draft of this template, when the road is on
    if qj and fix_rows_on():        # (the foreman 12-24) a job that kept the documents' own words only: the fix ask's words are a clause row's; a finance sheet fills whole, as before
        try:
            rf = _reopen_all(held_draft(args, template, roots, fields), d, jid)
        except Exception:  # noqa: BLE001
            rf = None
    _fix_whole = bool(rf is not None and qj and _row_block().fix_whole_on() and _hc.clause_whole_on())      # b31 row-block (CRISSA_FIX_ROWS_WHOLE)
    if rf is not None and qj and not _fix_whole and (d.get("clause_whole") or {}).get("shown_in_ask"):      # b31 clause-whole: a row-fix ask carries no whole clauses; the record says what it did carry
        clause_whole_for_job(d, args, template, roots, fields, False)
    _fix_block = ""
    if rf is not None and qj and rf["named"] and (_fix_whole or _row_block().row_sums_on()):
        # b31 row-block: the rows the ask re-writes carry the block the first fill carried for them (the same function, the same caps), and their sums
        _fix_block, _fix_shown = clause_whole_for_job(d, args, template, roots, fields, _fix_whole, only_fields=list(rf["named"]), with_sums=_row_block().row_sums_on())
        if _fix_whole:      # the record: kept rows keep what the first fill showed (the held draft's own list), the re-written rows what this ask showed
            _held_shown = (rf.get("rec") or {}).get("clause_shown")
            if isinstance(_held_shown, dict) and _held_shown:
                d["clause_shown"] = _held_shown
            else:
                d.pop("clause_shown", None)
            d["clause_shown_fix"] = {"fields": list(rf["named"]), "shown": _fix_shown}
    if rf is not None and not rf["named"] and rf.get("user_rows"):      # b31 S25 + S108 mend 2: held only for rows a round cannot clear (a limit two sums contradict; a figure a scanned page alone has): a person decides, no round is made
        raise ChainStop(_person_stop_text(args, rf.get("ocr_rows") or [], rf["user_rows"], again=False))
    _prot = None
    if rf is None and not cmp_:
        try:
            _prot = _reopen_all(held_draft(args, template, roots, fields), d, jid)
        except Exception:  # noqa: BLE001
            _prot = None
        if (_prot is not None and not _prot["named"] and _prot.get("user_rows") and _same_papers(_prot["rec"], args)):      # b31 S108 mend 2 (every value): every hold is of a kind a fill cannot clear: writing the list again clears none of them
            raise ChainStop(_person_stop_text(args, _prot.get("ocr_rows") or [], _prot["user_rows"], again=True))
    if rf is not None and not rf["named"]:
        raise ChainStop("The %s is still a DRAFT after %d row-fix rounds, so nothing more was written. Rows still held: %s. A third try needs a new ask from the User." % (
            template_title(args), rf["round"], ", ".join(rf["all_named"][:8])))
    _room_info: dict = {}
    if rf is None:
        _room_info = _set_read_room(template, roots, fields, wt)           # S103 mend 2: a compare gets the room too (its blocks are shared by the same rule)
    if rf is None and not cmp_:
        _log_read_every_fill(jid, view, bool(qj), _placed, _room_info)           # b31 S103: report / 1: the papers' sizes and shares, the block as sent and as every-paper gives it
    _cite_docs = bool(qj and cite_names_doc_on() and docs_with_clauses(d) > 1)      # b31 fix-sources: a clause reference names its document when two documents have numbered clauses
    _typed_verdict_meta: dict | None = None
    _typed_blank_remarks: set = set()
    try:
        from . import typed_rows as _tr, verdict_checks as _vc
        if rf is not None:
            _sys_prompt = fill_system() + fill_rules(template, roots, names_doc=_cite_docs)
            _usr_prompt = fix_rows_ask(d, rf, fields, template, roots, _fix_block)
            _ask_label = "fixrows-%s" % jid
            _ask_max = FILL_QUOTE_TOKENS
        else:
            _sys_prompt = COMPARE_SYSTEM if cmp_ else fill_system() + fill_rules(template, roots, names_doc=_cite_docs)
            _usr_prompt = "%sFIELDS: %s\n\n%s%s%s" % (
                head, fields_line(fields, template, roots), "" if cmp_ else printed_user_line(template, roots),
                _facts_text(view, _deal_map(args) if cmp_ else None, words=bool(qj), sums_skip=_placed),
                (("\n\n" + wt) if wt else "") + _date_ask_line(),
            )
            _ask_label = "fill-%s" % jid
            _ask_max = FILL_QUOTE_TOKENS if qj else 3000
        _qf_rows, _qf_rfmt = [], None
        if qj and not cmp_ and not _tr.on():        # b31 S57 (CRISSA_FILL_QUOTE_FIELD): the judged rows are answered as clause / quote / meaning (a strict schema)
            from . import quote_field as _qf
            if _qf.on():
                _asked = list(rf["named"]) if rf is not None else list(fields)
                _qf_rows = _qf.rows_of(template, fields, roots, only=[f for f in _asked] if rf is not None else None)
                if not _qf_rows and _qf.declared(template, roots) is None:      # b31 quote-field-column: the fall back to the ask of 0 is seen (shape only: the template's file name)
                    _nrm_log("quote_field_undeclared", job=jid, template=os.path.basename(str(template)))
                if _qf_rows:
                    _qf_docs = _qf.document_names(d)                  # S70: each pair names the DOCUMENT it was copied from, from the job's own list
                    _sys_prompt, _usr_prompt = _qf.system(_sys_prompt), _qf.add_rows_line(_usr_prompt, _qf_rows, _qf_docs)
                    _qf_rfmt = _qf.response_format(_qf_rows, _asked, _qf_docs)
        if _tr.save_prompts_on():
            _pa = _tr.save_fill_prompts(_side(jid), "fixrows" if rf is not None else "fill", _sys_prompt, _usr_prompt)
            d.setdefault("prompt_audit", []).append(_pa)
            _store(jid, d)
        if qj and not cmp_ and _tr.on():
            _layout = _vc.detect_columns_by_structure(template, fields, roots=roots)
            _reads = [{"path": p} for p in _job_docs(args)]      # b31 S51: the paths the job was given, not the kept facts' bare file names
            _cat = _tr.build_catalog(_reads, template, roots, d, read_as=read_as_lines(d))
            _only_rks = None
            if rf is not None and rf.get("named"):
                _named_set = set(rf["named"])
                _only_rks = [
                    r["row_key"] for r in _layout["rows"]
                    if any(r.get(k) in _named_set for k in ("clause_field", "change_field", "finding_field", "note_field"))
                ] or None
            _tsys, _tusr = _tr.wrap_shipped_prompts(_sys_prompt, _usr_prompt, _layout, _cat, only_row_keys=_only_rks)
            if _tr.save_prompts_on():
                _tr.save_fill_prompts(_side(jid), ("fixrows-typed" if rf is not None else "fill-typed"), _tsys, _tusr)
            _schema = _tr.build_verdict_json_schema(_layout, _cat, only_row_keys=_only_rks)
            _rfmt = {"type": "json_schema", "json_schema": {"name": "checklist_verdict_rows", "schema": _schema, "strict": True}}
            _t_obj = _ask(_tsys, _tusr, label=_ask_label, max_tokens=_ask_max, response_format=_rfmt)
            _prev_tv = ((rf.get("rec") or {}).get("typed_verdict") or {}) if rf is not None else {}
            _merged_rows = dict(_prev_tv.get("typed_rows") or {})
            if isinstance(_t_obj, dict):
                _merged_rows.update({k: v for k, v in _t_obj.items() if isinstance(v, dict)})
            _vals_rendered, _typed_blank_remarks = _tr.render_typed_rows(_merged_rows, _layout, _cat)
            o = {"values": _vals_rendered}
            _ind_dirs = _prev_tv.get("independent_directions")
            _ind_err = str(_prev_tv.get("independent_directions_error") or "")
            if _tr.limit_dir_second_on() and _ind_dirs is None and not _ind_err:
                try:
                    _dsys, _dusr = _tr.build_direction_prompt(_layout)
                    _dschema = _tr.build_direction_schema([r["row_key"] for r in _layout["rows"]])
                    _drfmt = {"type": "json_schema", "json_schema": {"name": "standard_directions", "schema": _dschema, "strict": True}}
                    _ind_dirs = _ask(_dsys, _dusr, label="dircheck-%s" % jid, max_tokens=1600, response_format=_drfmt)
                    if not isinstance(_ind_dirs, dict):
                        _ind_err = "non-object response"
                except Exception as _dexc:  # noqa: BLE001 - fail closed: record error explicitly
                    _ind_dirs = None
                    _ind_err = "%s: %s" % (type(_dexc).__name__, str(_dexc)[:120])
            _typed_verdict_meta = {
                "typed_rows": _merged_rows,
                "independent_directions": _ind_dirs,
                "independent_directions_error": _ind_err,
                "struck_span_ids": sorted(sid for sid, sp in _cat.spans.items() if sp.is_struck),
                "span_clause_map": {sid: sp.clause_label for sid, sp in _cat.spans.items() if sp.clause_label},
            }
        else:
            o = _ask(_sys_prompt, _usr_prompt, label=_ask_label, max_tokens=_ask_max, response_format=_qf_rfmt)
    except Exception as exc:  # noqa: BLE001
        raise ChainStop("The template could not be filled: %s." % (str(exc)[:100] or type(exc).__name__))
    _nr: list = []                                              # S100 mend 1 point 6: the papers this job did not read, named (CRISSA_FILL_NOT_READ_SAID)
    try:
        from . import not_read as _nrm
        if _nrm.mode() != "0":
            _nr = _nrm.merge(_ocr_timeout_not_read(d),                                                # b31 S108: a paper whose OCR ran out of time is not read, whatever the notes said
                             _nrm.of_job(d, args, _usr_prompt if rf is None else ""),
                             [x for x in ((rf.get("rec") or {}).get("not_read") or []) if isinstance(x, dict) and x not in _nrm.reopened([x], d)] if rf is not None else None)      # a fix round keeps what the held draft's record says, except a paper this round read whole (b31 S108 mend 5: an entry belongs to the read that made it)
            if _nr:
                d["not_read"] = list(_nr)
                _nrm.log("fill_not_read" if _nrm.on() else "fill_not_read_would", job=jid, n=len(_nr), names=[x["name"] for x in _nr], why=sorted({x["why"] for x in _nr}))
    except Exception:  # noqa: BLE001
        _nr = []
    if _qf_rows:                                    # b31 S57: the cells of the judged rows are composed from their fields (the quotation proof then proves each quotation)
        _qvals, _qrec = _qf.merge(o, _qf_rows, clause_ok=set(rf["named"]) if rf is not None else None, held=rf["held"] if rf is not None else None)
        o, d["quote_field"] = dict(o, values=_qvals), _qrec
        _qrec["rows"] = {f: o["rows"][f] for f in _qrec["composed"] if isinstance(o.get("rows"), dict) and isinstance(o["rows"].get(f), dict)}   # b31 S69: the pairs each cell was composed from, for the figure repair
    got = o.get("values") if isinstance(o.get("values"), dict) else {}
    rf_fixed: list = []
    rf_kept: list | None = None
    if rf is not None:                                          # only the named rows take the answer; every other row is the held draft's, letter for letter
        base = {f: rf["held"].get(f, NOT_STATED) for f in fields}
        got, _refused = apply_repair(base, got, rf["named"])
        rf_fixed = [f for f in rf["named"] if str(got.get(f) or "").strip() != str(base.get(f) or "").strip()]
        d["fix_rows"] = {"from": rf["file"], "round": rf["round"] + 1, "named": list(rf["named"]), "fixed": list(rf_fixed), "refused": list(_refused)}
        if fix_sources_on():          # b31 fix-sources: a row whose new value drops a document or clause the held value named is NOT taken
            rf_kept = kept_rows_for_source(d, rf, base, got, rf_fixed)
            for _k in rf_kept:
                got[_k["field"]] = base[_k["field"]]
            rf_fixed = [f for f in rf_fixed if f not in {k["field"] for k in rf_kept}]
            d["fix_rows"]["fixed"] = list(rf_fixed)
            d["fix_rows"]["kept_for_source"] = rf_kept
    low = {str(k).strip().lower(): v for k, v in got.items()}
    values = {}
    for f in fields:
        v = got.get(f, low.get(f.lower()))
        s = str(v).strip() if v is not None else ""
        try:
            from . import review_stamp
            if review_stamp.marks_on():
                s = review_stamp.strip_star(s)[0].strip()         # the star is set by code from the origin, never by the brain
        except Exception:  # noqa: BLE001
            pass
        values[f] = s or NOT_STATED
        if not cmp_ and len(s) <= 60 and _not_given(s):          # 'Not provided', 'N/A', 'None provided' ...: one word for a field the documents do not answer
            values[f] = NOT_STATED
    if cmp_:
        dl = deals_of(args)                                      # the deals' names are code's, never the brain's
        for k, v in zip(("deal_a_name", "deal_b_name"), dl):
            if k in values:
                values[k] = v
    dropped: list = []
    origins: dict = {}
    overrides = [] if (cmp_ or rf is not None) else prefer_calculations(values, fields, field_labels(template, roots), d, table_fields(template, roots))
    _answered = {f for f in fields if values.get(f) != NOT_STATED}   # what the fill answered: a value the source check then drops is a missing FACT, never a remark
    if source_check_on() and not cmp_:
        d["printed_text"] = printed_cells_lines(template, roots)
        if rf is not None:           # the rows that were not named keep their held origin; only the named rows are traced again
            origins = {f: rf["origins"][f] for f in fields if f in rf["origins"] and f not in rf["named"]}
            values, org2, dropped = _trace_and_repair(d, values, list(rf["named"]), head, cmp_, args, jid)
            origins.update(org2)
        else:
            values, origins, dropped = _trace_and_repair(d, values, fields, head, cmp_, args, jid)
    _removed: list = []
    _stale: list = []
    _reo = _REOPENED.pop(str(jid), None)
    if _reo is not None and not cmp_ and _reo.get("user_rows"):
        _keep_rows = [f for f in fields if f not in _reo["user_rows"]]      # the same function a fix round uses: the rows NOT named are put back; here the named are every row but the person-rows
        _ign = _protect_unheld(dict(_reo, named=_keep_rows, held=_reo.get("held") or {}), fields, values, origins)
        d["fix_protected"] = {"from": _reo.get("file"), "held_rows": _keep_rows, "ignored": _ign, "reopened": True}
        _nrm_log("fix_round_unheld_ignored", job=jid, n=len(_ign), fields=_ign[:20])
    if not cmp_ and ((rf is not None and rf["named"]) or (_prot is not None and _prot["named"])):
        _hd = rf if rf is not None else _prot
        if rf is None:          # b31 S108 (every value of every switch): a fix round changes ONLY the held rows, whatever the kind of sheet
            _ign = _protect_unheld(_prot, fields, values, origins)
            d["fix_protected"] = {"from": _prot["file"], "held_rows": list(_prot["named"]), "ignored": _ign}
            _nrm_log("fix_round_unheld_ignored", job=jid, n=len(_ign), fields=_ign[:20])
        _removed = _keep_removed(_hd, [f for f in _hd["named"] if not any(str(x).startswith(f.replace("_", " ") + " (") for x in (dropped or []))], values, origins, whole=(rf is None))      # (a figure the source check itself dropped is the kit's own finding, not a removal by the round)      # b31 S108 mend 1: a round cannot clear a hold by removing the held value
        if _removed:
            d["fix_removed"] = _removed
            _nrm_log("fix_round_removed_held_value", job=jid, fields=[x["field"] for x in _removed])
            if rf is not None:
                rf_fixed[:] = [f for f in rf_fixed if f not in {x["field"] for x in _removed}]
                d["fix_rows"]["fixed"] = list(rf_fixed)
        _chg = [f for f in _hd["named"] if str(values.get(f, "")).strip() != str(_hd["held"].get(f, "")).strip()]
        _stale = stale_rows(_hd["rec"], _hd["held"], values, _chg)
        if _stale:
            d["stale_rows"] = _stale
            _nrm_log("fix_round_stale_rows", job=jid, rows=_stale[:12])
    if qj and not cmp_ and (rf is None or rf["named"]):
        coded = unchanged_by_code(d, template, roots, values, list(rf["named"]) if rf is not None else None)
        for f in coded:
            origins[f] = "code"
            values[f] = coded[f]
    if mfound is not None:
        memo_rows.note(d, mfound, mlone, values, field_labels(template, roots))
    blank: list = []
    rmode = remark_mode()
    if not cmp_ and rmode != "0" and rf is None:
        _no_ans = [f for f in fields if values.get(f) == NOT_STATED and f not in _answered]
        if _no_ans:
            blank = _remark_fields(jid, args, template, roots, _no_ans)
    if blank and rmode == "1":
        for f in blank:
            values[f] = ""
            origins.pop(f, None)
    if not cmp_:
        _sum_word_report(jid, values)                                               # b31 S108 (CRISSA_FILL_SUM_LABEL report): how many values carry the bare word SUM
        _absence_run(jid, d, args, template, roots, fields, values, rf)         # b31 S71 (CRISSA_FILL_ABSENCE_CLAIMS): the points each finding says the documents do not address, asked once
    from . import tool_gate_call, template_fill
    a = {"template_path": template, "output_name": output_name(args), "values": values}
    try:
        with tool_gate_call.job_road():
            stop = tool_gate_call.decide_call(template_fill.NAME, a, "user")
    except Exception:  # noqa: BLE001
        stop = "NOT DONE: the permission check could not be loaded"
    if stop is not None:
        raise ChainStop("The template could not be filled: %s" % str(stop)[:140])
    from . import review_ledger
    review_ledger.declare_deals(_deal_keys(args))                # the deliverable's deals are the job's, not a guess from read order
    template_fill.set_origins(origins)                           # each value's origin goes into the draft's record
    template_fill.set_blank_ok(set(blank) if (blank and rmode == "1") else None)       # code's word, never an argument the brain can pass
    template_fill.set_readers(None if cmp_ else readers_of(d, template, roots))      # b31: what each reader reported as not found
    template_fill.set_clause_shown(d.get("clause_shown") if qj else None)           # b31 clause-whole: the numbered lines the fill was shown whole
    template_fill.set_later_effect(_later_effect().records(d) if qj else None, d.get("later_effect_unjudged") if qj else None)           # b31 S33: what the brain judged each later clause to do (the review reads it)
    template_fill.set_row_card(d.get("row_card"), d.get("row_card_unjudged"), d.get("row_card_cost"))           # b31 S43: the card travels with the list's review record
    template_fill.set_subject_pairs(d.get("later_effect_subject") if qj else None, d.get("later_effect_subject_cost"), d.get("limit_source_subject_would"), d.get("row_card_subject"), d.get("row_card_subject_cost"))           # b31 12-28: CRISSA_FILL_SUBJECT_PAIRS (data only at 0)
    template_fill.set_limit_direction(d.get("limit_direction"), d.get("limit_direction_unjudged"), d.get("limit_direction_cost"))           # b31 S55: the answer travels with the list's review record
    template_fill.set_absence(d.get("absence_asked"), d.get("absence_unjudged"), d.get("absence_cost"), d.get("absence_judged"))           # b31 S71: the points travel with the list's review record
    face = read_as_lines(d)                                      # b31 law-quote: a redline read as accepted is said on the file's face
    template_fill.set_face_notes(face or None)
    from . import not_read as _nrm2
    template_fill.set_not_read(_nr if _nrm2.on() else None, _nrm2.footnote(_nr) if _nrm2.on() else "")      # S100 mend 1 point 6: the Notes block's line and the record's list
    template_fill.set_made_by("job" if talk_refill_on() else None)        # b31 talk-refill: the record says a job made this list
    template_fill.set_papers(job_papers(args))                            # b31 S108: the papers this job read, kept on the record (data only)
    template_fill.set_fix_notes(d.get("fix_removed"), d.get("stale_rows"))      # b31 S108 mend 1: data only, for the review
    template_fill.set_limit_contradicted([{k: v for k, v in x.items() if k != "fk"} for x in d.get("limit_contradicted_info") or []])      # b31 S25: the record names them
    template_fill.set_limit_source(d.get("limit_source"))               # b31 S44: one record per limit sum (data only)
    template_fill.set_typed_verdict(_typed_verdict_meta)
    try:
        from . import job_queue as _jq_c
        if not _jq_c.begin_write(jid):                  # b31 S108 mend 6/8: the cancel is read and the write marked under one lock: no file, no review record, or a refused cancel
            raise ChainStop("cancelled before the write")
        res = _gated_fill(a, roots)
    finally:
        template_fill.set_limit_contradicted(None)
        template_fill.set_limit_source(None)
        review_ledger.clear_declared()
        template_fill.set_origins(None)
        template_fill.set_blank_ok(None)
        template_fill.set_readers(None)
        template_fill.set_clause_shown(None)
        template_fill.set_later_effect(None)
        template_fill.set_subject_pairs(None)
        template_fill.set_row_card(None)
        template_fill.set_limit_direction(None)
        template_fill.set_absence(None)
        template_fill.set_face_notes(None)
        template_fill.set_not_read(None, "")
        template_fill.set_made_by(None)
        template_fill.set_papers(None)
        template_fill.set_fix_notes(None, None)
        template_fill.set_typed_verdict(None)
    w = template_fill.take_written()
    try:
        from . import job_queue as _jq_w
        if w:
            _jq_w.note_written(jid, str(w.get("name") or ""))          # b31 S108 mend 7: the write is the point of no return for a cancel
        else:
            _jq_w.clear_written(jid)                                   # nothing was written: a cancel is heard again
    except Exception:  # noqa: BLE001
        pass
    _tf_detail = template_fill.take_detail() if _work(jid, "active") else {}
    if not w:
        raise ChainStop("The template could not be filled: %s" % re.sub(r"\s+", " ", res)[:160])
    n_ns = sum(1 for v in values.values() if v == NOT_STATED)
    n_blank = len(blank) if rmode == "1" else 0
    d["values"], d["written"], d["origins"], d["overrides"] = values, w, origins, overrides
    if n_blank:
        d["blank_remarks"] = list(blank)
    elif blank and rmode == "report":
        d["blank_remarks_report"] = list(blank)
    _store(jid, d)
    if rf is not None:
        _record_fix_rows(w, rf, rf_fixed, [f for f in rf["named"] if f not in rf_fixed], rf_kept, d.get("clause_shown_fix"))
    queued = ""
    try:
        from . import judge_call, review_call
        if review_call.loop_on() and judge_call.on():
            jj = judge_call.enqueue_for(w["name"], w["out_dir"])
            queued = jj or ""
    except Exception:  # noqa: BLE001
        queued = ""
    _work_fill(jid, args, d, values, fields, w, _tf_detail)       # the fill, then the checker's job joins the same sheet
    if queued:
        _work(jid, "link", other=queued)
    name = template_title(args)
    ns_names = not_stated_names([f for f in fields if values.get(f) == NOT_STATED], field_labels(template, roots))
    d["not_stated"] = ns_names["all"]
    _store(jid, d)
    ns_say = (", %d of %d fields said Not stated (%s)" % (n_ns, len(fields), ns_names["spoken"])) if n_ns else ""
    nr_say = (", " + _nrm2.count_phrase(_nr)) if (_nr and _nrm2.on()) else ""      # S103: the count stands before any list the queue's 400-character cut can take
    line = ("Done: the %s is filled as a draft%s%s; the checker is on it." % (name, nr_say, ns_say)
            if queued else
            "Done: the %s is filled as a draft%s%s; the checker could not be queued, so it stays a draft." % (name, nr_say, ns_say))
    if rf is not None:
        _left = [f for f in rf["named"] if f not in rf_fixed]
        line = ("Done: the %s is a new draft made from %s%s: %d of the %d rows the checker held were rewritten%s, the other %d rows are kept as they were; "
                "it is a DRAFT until the checker has cleared it, %s." % (
                    name, rf["file"], nr_say, len(rf_fixed), len(rf["named"]), (" (still as held: %s)" % ", ".join(_left[:6])) if _left else "",
                    len(fields) - len(rf["named"]), "and the checker is on it" if queued else "and the checker could not be queued"))
    src_note = (" No source for a figure in %s, so those read Not stated." % ", ".join(dropped[:6])) if dropped else ""
    blank_say = (", %d left blank (room for a remark)" % n_blank) if n_blank else ""
    face_say = (" READ AS ACCEPTED (the file says so in its Notes): " + " ".join(face)) if face else ""
    fx_say = (" Row fix %d of %d: %d of %d held rows rewritten (%s), %d still as held (%s), %d other rows kept letter for letter; a DRAFT until the checker clears it." % (
        rf["round"] + 1, FIX_ROWS_MAX_ROUNDS, len(rf_fixed), len(rf["named"]), ", ".join(rf_fixed[:8]) or "none",
        len(rf["named"]) - len(rf_fixed), ", ".join(f for f in rf["named"] if f not in rf_fixed)[:120] or "none",
        len(fields) - len(rf["named"]))) if rf is not None else ""
    return {"result": "Wrote %s (%d of %d fields filled, %d Not stated%s%s); checker job %s.%s%s%s" % (
        w["name"], len(fields) - n_ns - n_blank, len(fields), n_ns, (": " + "; ".join(ns_names["all"])) if n_ns else "", blank_say, queued or "not queued", src_note, face_say, fx_say),
        "line": line}


# ------------------------------------------------------------------ every value traces to a fact or a sum (b30 12-18, fillroad)
FILL_QUOTE_TOKENS = 4500     # a finding with its clause, quotation and meaning is longer than a bare one: room for fourteen rows and more
SOURCE_ENV = "CRISSA_JOB_FILL_SOURCE_CHECK"


def source_check_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SOURCE_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


REPAIR_SEES_ENV = "CRISSA_FILL_REPAIR_SEES"
FACTS_PLAIN_ENV = "CRISSA_FILL_FACTS_PLAIN"
_CLAUSE_REF = re.compile(r"(?:[A-Za-z]\.)?\d+(?:\.\d+)+")


def repair_sees_mode(env=None) -> str:
    """(CRISSA_FILL_REPAIR_SEES, code default 0, the kit ships 1; b31 12-24 law-repair.) For a job that kept the documents' own words:
    1 = a figure written as a clause number that is a numbered line of a document the job read is traced to that document (the stored
    rounds: 11 of 12 first fills went to the repair ask only because 'Clause 7.4' stood in no fact), a figure inside the documents' own
    words at a cited place is a document figure, and the repair ask holds what the first fill saw; report = the same is worked out and
    written to the job file (repair_report), nothing changes; 0 = as before. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(REPAIR_SEES_ENV, "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


def facts_plain_mode(env=None) -> str:
    """(CRISSA_FILL_FACTS_PLAIN, default report; b31 12-24 law-repair, fault 2.) The facts a reader wrote as the NAME of a field with the
    answer beside it ('Finding for Term length = three (3) years') are left out of the fill's facts when THE DOCUMENTS' OWN WORDS hold
    their place: the fill then writes from the document's line, not from a ready answer. 1 = left out of the ask; report = counted in the
    job file (facts_plain), the ask is unchanged; 0 = off. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(FACTS_PLAIN_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def _clause_nums(d: dict) -> frozenset:
    """The numbered lines (clause labels, lower case) of every document the job read, as the reader kept them. Empty for a job that kept none."""
    return frozenset(str(c.get("label") or "").lower() for x in d.get("docs") or [] for c in (x.get("clauses") or [])
                     if isinstance(c, dict) and c.get("label"))


def plain_facts(d: dict, labels) -> tuple:
    """(a copy of d without the facts that only repeat a field's name whose place the words block holds, how many were left out)."""
    from . import helpers_call
    labs = [str(x) for x in (labels or []) if str(x).strip()]
    left = 0
    docs = []
    for doc in d.get("docs") or []:
        held = {str(w.get("place")) for w in (doc.get("words") or []) if isinstance(w, dict) and str(w.get("text") or "").strip()}
        keep = []
        for f in doc.get("facts") or []:
            if held and str(f.get("place")) in held and helpers_call.names_only(str(f.get("fact") or ""), labs):
                left += 1
            else:
                keep.append(f)
        docs.append(dict(doc, facts=keep))
    return dict(d, docs=docs), left


def apply_repair(values: dict, got: dict, named) -> tuple:
    """(the values with ONLY the named rows replaced by the repair's answer, [the rows the answer changed that were not named]). An empty
    answer for a named row changes nothing. By code: a repair never makes a row it was not asked about different."""
    named = list(named)
    new = dict(values)
    for f in named:
        v = str((got or {}).get(f) or "").strip()
        if v:
            new[f] = v
    refused = [f for f, v in (got or {}).items() if f not in named and str(v if v is not None else "").strip() != str(values.get(f, "")).strip()]
    return new, refused


def _source_numbers(d: dict) -> tuple:
    """(document numbers, calculation numbers): the figures of the helpers' checked facts, and of the sums worked out by the calculator."""
    from . import review_call
    doc, calc = [], []
    if repair_sees_mode() == "1":
        for x in d.get("docs") or []:
            for w in x.get("words") or []:        # b31 law-repair: the document's own words at a place a fact cites are a document's figures
                if isinstance(w, dict):
                    doc += review_call.numbers(str(w.get("text") or ""))
    for x in d.get("docs") or []:
        for f in x.get("facts") or []:
            doc += review_call.numbers("%s %s" % (f.get("fact", ""), f.get("figure", "")))
        for c in x.get("calcs") or []:
            calc += review_call.numbers("%s %s" % (c.get("label", ""), c.get("result", "")))
    for sm in d.get("sums") or []:
        calc += review_call.numbers("%s %s" % (sm.get("label", ""), sm.get("result", "")))
    doc += review_call.numbers(str(d.get("list_text") or ""))         # b31 memo-rows: the list's own rows are a source for the memo that goes with it
    doc += review_call.numbers(str(d.get("printed_text") or ""))      # b30 12-23: a figure the template itself prints in a row is a source, as a fact is
    return doc, calc


def _sig_numbers(value: str) -> list:
    """The figures of a value that need a source: not a year, and three digits or a mark ($ . %) with them."""
    import re as _re
    from . import review_call
    return [(v, dd, raw) for v, dd, raw in review_call.numbers(value)
            if not review_call._year(raw) and (len(_re.sub(r"\D", "", raw)) >= 3 or _re.search(r"[.%$]", raw))]


def _origin(value: str, doc, calc, facts_norm: str, clauses=frozenset()) -> tuple:
    """(origin, [untraced raw figures]): none | document | calculation | words. clauses: the numbered lines of the documents read
    (b31 law-repair, CRISSA_FILL_REPAIR_SEES 1): a figure written as a clause number that is one of them is a reference, traced to the document."""
    from . import review_call
    if not str(value).strip() or str(value).strip().lower() == NOT_STATED.lower():
        return "none", []
    bad, via_calc = [], False
    for v, dd, raw in _sig_numbers(value):
        if clauses and raw.lower() in clauses and _CLAUSE_REF.fullmatch(raw):
            continue
        if any(review_call._match(v, dd, raw, sv, sd, sr) for sv, sd, sr in doc):
            continue
        if any(review_call._match(v, dd, raw, sv, sd, sr) for sv, sd, sr in calc):
            via_calc = True
            continue
        bad.append(raw)
    if bad:
        return "untraced", bad
    if via_calc:
        return "calculation", []
    if _sig_numbers(value) or review_call._norm(value) in facts_norm:
        return "document", []
    return "words", []


SUM_REPAIR_ENV = "CRISSA_FILL_SUM_REPAIR"
SUM_REPAIR_USER = ("\n\nTHESE VALUES QUOTE A FIGURE THAT IS IN NO FACT AND NO SUM. For each such figure that follows from figures of the facts or "
                   "the sums above, list the calculation that gives it. A figure that follows from nothing above gets no calculation.\n")


def sum_repair_mode(env=None) -> str:
    """CRISSA_FILL_SUM_REPAIR: 1 (default: a value that quotes a figure its calculation gives is kept, worked out) | report (the round runs and
    is logged, nothing changes) | 0 (no round)."""
    e = os.environ if env is None else env
    v = str(e.get(SUM_REPAIR_ENV, "1")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    if v == "report":
        return "report"
    return "1"


def _sum_repair(d: dict, values: dict, fields: list, bad: dict, org: dict, args: dict, jid: str, doc, calc, facts_norm: str) -> tuple:
    """ONE round before the repair ask: the brain lists the calculation behind each figure it worked out in its head; each is run through the
    guards of step_sums. Mode 1: the sums that ran join d['sums'] (marked repair) and every bad value is traced again; a value whose figures
    all trace is kept. report: the same is worked out on the side and written to d['sum_repair_report']. Any error = today's road.
    Returns the (doc, calc) numbers to trace against from here on."""
    mode = sum_repair_mode()
    try:
        from . import review_call
        ask = "FIELDS: %s\n\n%s%s%s" % (fields_line(list(bad), template_of(args), _roots(args)), _facts_text(d), SUM_REPAIR_USER,
                                        "\n".join("- %s = %s (no source: %s)" % (f, values[f], ", ".join(b)) for f, b in bad.items()))
        o = _ask(SUMS_SYSTEM, ask, label="sumfix-%s" % jid, max_tokens=1200)
        calcs = [c for c in (o.get("calcs") or []) if isinstance(c, dict)]
        _calcs_cut(d, "repair", calcs[MAX_CALCS:])         # b31 S50 (data only)
        calcs = calcs[:MAX_CALCS]
        rows = []
        _limit_direction_apply(d, calcs)                   # b31 S60 (CRISSA_FILL_LIMIT_DIRECTION 1): a sum runs with its row's kind
        calcs = [c for c in calcs if not _limit_day_withheld(d, c)]      # b31 S40: a number limit sum of a row that holds a day relation is withheld
        calcs = _limit_prior_refuse(d, calcs)              # b31 S17 d: the first round's sum for the same figures stands
        calcs = _limit_disagree(d, calcs)                  # b31 limit-direction: opposite kinds for one row's figures make neither
        held = _limit_keys_held(d)
        for c in calcs:
            lk = _limit_key_for(c, d)                      # b31 limit-clean: a limit sum the job holds (or that failed the proof) is not made again
            if lk and lk in held:
                d["limit_repeats"] = int(d.get("limit_repeats") or 0) + 1
                continue
            r, why = _run_guarded_calc(c, d)
            if r is None or why:
                if lk and r is None and not why:
                    held.add(lk)
                    d.setdefault("limit_unproven_keys", []).append(lk)
                continue                                   # refused or failed: dropped here, no second round
            row = dict({"label": r["label"], "result": r["result"], "repair": True}, **({"limit_key": lk} if lk else {}),
                       **({"date_calc": True} if str(c.get("action") or "").strip().lower() in calculate_call_date_actions() else {}))
            if lk:
                held.add(lk)
            rows.append(row)
            if mode == "1":
                d.setdefault("sums", []).append(row)
                _limit_day_purge(d)
                _work_sum(jid, c, r["_run"])
        if not rows:
            return doc, calc
        extra = []
        for row in rows:
            extra += review_call.numbers("%s %s" % (row["label"], row["result"]))
        calc2 = calc + extra if mode == "report" else _source_numbers(d)[1]
        kept = {}
        for f in list(bad):
            o2, untraced = _origin(values[f], doc, calc2, facts_norm, _clause_nums(d) if repair_sees_mode() == "1" else frozenset())
            if not untraced:
                kept[f] = o2
        if mode == "report":
            d["sum_repair_report"] = {"would_keep": sorted(kept), "calculations": [{"label": x["label"], "result": x["result"]} for x in rows],
                                      "asked": {f: list(b) for f, b in bad.items()}}
            return doc, calc
        for f, o2 in kept.items():
            org[f] = o2
            bad.pop(f)
        return doc, calc2
    except Exception:  # noqa: BLE001 - never worse than today's road
        return doc, calc


def _plain_view(d: dict, args, template: str, roots) -> dict:
    """The facts the fill is shown: d itself, or (CRISSA_FILL_FACTS_PLAIN 1, a job that kept the words) a copy without the facts that only
    repeat a field's name where the words block holds their place."""
    try:
        if facts_plain_mode() == "1" and quote_job(args) and any(x.get("words") for x in d.get("docs") or []):
            return plain_facts(d, list(field_labels(template, roots).values()))[0]
    except Exception:  # noqa: BLE001
        pass
    return d


# b31 law-repair: with the documents' own words kept, the figures' fix text names them as a source
REPAIR_FIX_QUOTE = ("FIX THESE VALUES. Each has a figure that is in no fact, no SUM and no line of THE DOCUMENTS' OWN WORDS; write the value "
                    "again as the instruction above asks, with only figures copied as a fact, a SUM or one of those lines writes them, or "
                    "without the figure, or Not stated.\n")


def _repair_row_lines(d: dict, value: str, untraced: list) -> str:
    """For one named row: the line each clause its value cites really reads (the documents' own numbered lines), and a plain word for a
    clause number no document read has. '' when there is nothing to say."""
    from . import review_call
    lines = {}
    for x in d.get("docs") or []:
        for c in x.get("clauses") or []:
            if isinstance(c, dict) and c.get("label"):
                lines.setdefault(str(c["label"]).lower(), str(c.get("text") or ""))
    out = []
    for lab in review_call.clause_labels(value)[:6]:
        if lab in lines:
            out.append("  Clause %s reads: %s" % (lab.upper() if lab[:1].isalpha() else lab, lines[lab]))
    for raw in untraced:
        if _CLAUSE_REF.fullmatch(raw) and raw.lower() not in lines:
            out.append("  No document read has a clause numbered %s." % raw)
    return "\n".join(out)


def _repair_quote_rows(d: dict, template: str, roots, fields: list, named: list) -> list:
    """(b31 S69, CRISSA_FILL_QUOTE_FIELD 1) The rows the figure repair asks in the quote field's schema: [] at 0 and for a row the fill did not compose."""
    try:
        from . import quote_field as _qf
        return _qf.repair_rows(template, fields, roots, (d.get("quote_field") or {}).get("rows"), named)
    except Exception:  # noqa: BLE001
        return []


def _repair_quote_cells(d: dict, o: dict, qrows: list, got: dict) -> dict:
    """(b31 S69) {finding field: (clause field, clause cell), or (None, None) when the earlier pairs stand} for each re-asked row the repair answered as an entry; got gets the row's composed finding
    cell (the same composer as the fill's). The answer's own pairs when it has some, else the row's earlier pairs with the answer's meaning. A row the
    answer leaves out or breaks keeps what the free-text 'values' of the answer gave, as before."""
    from . import quote_field as _qf
    held, ans, out = (d.get("quote_field") or {}).get("rows") or {}, o.get("rows") if isinstance(o.get("rows"), dict) else {}, {}
    for r in qrows:
        e = _qf.repair_entry(ans.get(r["finding"]), held[r["finding"]])
        if e is None:
            continue
        c, f, _n = _qf.cells(e)
        got[r["finding"]] = f
        out[r["finding"]] = (r["clause"], c) if e is ans.get(r["finding"]) else (None, None)     # the clause cell follows only pairs the repair itself gave
        held[r["finding"]] = e
    return out


def _note_repair(d: dict, named: list, refused: list, sees: bool, chars: int) -> None:
    d["repair"] = {"named": list(named), "refused": list(refused), "sees_words": bool(sees), "ask_chars": int(chars)}


def _trace_and_repair(d: dict, values: dict, fields: list, head: str, cmp_: bool, args: dict, jid: str) -> tuple:
    """Every figure of every value must be one of the helpers' checked figures or of a calculation. A value with a figure that is neither
    is given back to the brain ONCE with the figures named; what still has none reads Not stated. (values, {field: origin}, [dropped fields]).
    b31 law-repair (CRISSA_FILL_REPAIR_SEES): a clause number that is a numbered line of a document read is traced; the repair ask holds
    what the first fill saw; only the rows named take the repair's answer."""
    from . import review_call
    doc, calc = _source_numbers(d)
    facts_norm = review_call._norm(_facts_text(d))
    mode = repair_sees_mode()
    clauses = _clause_nums(d) if mode == "1" else frozenset()
    org, bad = {}, {}
    would: list = []
    for f in fields:
        org[f], untraced = _origin(values[f], doc, calc, facts_norm, clauses)
        if untraced:
            bad[f] = untraced
        elif mode == "report":
            _o, u2 = _origin(values[f], doc, calc, facts_norm)
            would += [x for x in u2 if _CLAUSE_REF.fullmatch(x)]
    if mode == "report":
        d["repair_report"] = {"clause_numbers_that_would_trace": sorted(set(would))}
    if bad and not cmp_ and sum_repair_mode() != "0":
        doc, calc = _sum_repair(d, values, fields, bad, org, args, jid, doc, calc, facts_norm)
    if bad and not cmp_:
        tmpl, roots = template_of(args), _roots(args)
        wt = _words_text(d) if (mode == "1" and quote_job(args)) else ""
        rows = []
        for f, b in bad.items():
            extra = _repair_row_lines(d, values[f], b) if wt else ""
            rows.append("- %s = %s (no source: %s)%s" % (f, values[f], ", ".join(b), ("\n" + extra) if extra else ""))
        if wt:
            view = _plain_view(d, args, tmpl, roots)
            ask = "FIELDS: %s\n\n%s%s%s\n\n%s%s\n%s" % (
                fields_line(list(bad), tmpl, roots), printed_user_line(tmpl, roots), _facts_text(view, None, words=True), "\n\n" + wt,
                "", REPAIR_FIX_QUOTE.rstrip("\n"), "\n".join(rows))
            system, mt = fill_system() + fill_rules(tmpl, roots), FILL_QUOTE_TOKENS
            qrows, rkw = _repair_quote_rows(d, tmpl, roots, list(values), list(bad)), {}
            if qrows:                  # b31 S69 (CRISSA_FILL_QUOTE_FIELD): a row composed from pairs is re-asked in the same shape, never in free text
                from . import quote_field as _qf
                qdocs = _qf.document_names(d)                  # the job's own documents, as the fill is given them (S70)
                system, ask = _qf.system(system), _qf.add_rows_line(ask, qrows, qdocs)
                rkw = {"response_format": _qf.response_format(qrows, list(bad), qdocs)}
        else:
            ask = ("FIELDS: %s\n\n%s\n\nFIX THESE VALUES. Each has a figure that is in no fact and no SUM; write the value again with only figures "
                   "copied as a fact or a SUM writes them, or without the figure, or Not stated.\n%s" % (
                       ", ".join(bad), _facts_text(d), "\n".join(rows)))
            system, mt = fill_system(), 1500
        named = list(bad)
        try:
            o = _ask(system, ask, label="fixfill-%s" % jid, max_tokens=mt, **(rkw if wt else {}))
            got = o.get("values") if isinstance(o.get("values"), dict) else {}
            qcells = _repair_quote_cells(d, o, qrows, got) if wt and qrows else {}
            new, refused = apply_repair(values, got, named)
            _note_repair(d, named, refused, bool(wt), len(ask))
            if qcells:
                d["repair"]["quote_rows"] = sorted(qcells)
            for f in named:
                v = str(got.get(f) or "").strip()
                if v:
                    values[f] = new[f]
                    if f in qcells and qcells[f][0]:
                        values[qcells[f][0]] = qcells[f][1]      # the row's clause cell follows the pairs the repair gave
                    org[f], untraced = _origin(v, doc, calc, facts_norm, clauses)
                    if not untraced:
                        bad.pop(f)
                    else:
                        bad[f] = untraced
        except Exception:  # noqa: BLE001
            pass
    dropped = []
    for f, untraced in bad.items():
        dropped.append("%s (%s)" % (f.replace("_", " "), ", ".join(untraced[:2])))
        values[f] = NOT_STATED
        org[f] = "none"
    return values, org, dropped


def _deals_head(args) -> str:
    dl = deals_of(args)
    return "DEAL A = %s\nDEAL B = %s\n\n" % (dl[0], dl[1]) if len(dl) == 2 else ""


# ------------------------------------------------------------------ the helpers know the fields (b30 12-18, fillroad)

def _row_label(header: str, title: str, n: int) -> str:
    """A table field's label: '<row title>: <column header>' when the row has a title with words, else '<column header> (row n)'."""
    header = " ".join(header.split())[:30]
    if title:
        return "%s: %s" % (" ".join(title.split())[:60], header)
    return "%s (row %d)" % (header, n)


def _row_title(cells_in_order, ph) -> str:
    """The first cell of a row, left to right, that holds words (a letter) and no placeholder."""
    for t in cells_in_order:
        if t and re.search(r"[A-Za-z]", t) and not ph.search(t):
            return t
    return ""


def _xlsx_header_row(cells: dict, ph, sh: str, col: str, row: int) -> int:
    """The row number of a column's header above `row`: the first text cell without a placeholder going up (0 = none)."""
    for r in range(row - 1, 0, -1):
        t = cells.get((sh, col, r)) or ""
        if t.strip() and not ph.search(t):
            return r
    return 0


def _xlsx_table_labels(cells: dict, ph) -> dict:
    """{placeholder: label} for the fields of TABLE ROWS of a workbook: a row with placeholders in two or more cells whose columns each have a
    header (the first text cell without a placeholder above it). A row with one placeholder cell is not a table row and is left alone."""
    def colkey(c):
        return (len(c), c)
    rows: dict = {}
    for (sh, col, row), text in cells.items():
        rows.setdefault((sh, row), {})[col] = text
    out: dict = {}
    for (sh, row), rc in sorted(rows.items()):
        heads = {}
        for col, text in rc.items():
            if ph.search(text):
                hr = _xlsx_header_row(cells, ph, sh, col, row)
                if hr:
                    heads[col] = hr
        if len(heads) < 2:
            continue
        title = _row_title([rc[c] for c in sorted(rc, key=colkey)], ph)
        for col, hr in heads.items():
            n = sum(1 for r in range(hr + 1, row + 1) if ph.search(cells.get((sh, col, r)) or ""))
            for name in ph.findall(rc[col]):
                out.setdefault(name, _row_label(cells[(sh, col, hr)], title, n))
    return out


def _md_table_labels(text: str, ph) -> dict:
    """The same for a document's tables (read as '| a | b |' lines with a '---' line under the header): a row with placeholders in two or
    more cells; each of its fields takes '<row title>: <column header>'."""
    out: dict = {}
    split = lambda ln: [c.strip() for c in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
    hdr, count = None, 0
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.strip().startswith("|"):
            hdr = None
            continue
        cs = split(line)
        if i + 1 < len(lines) and re.match(r"^\|?\s*:?-{3,}", lines[i + 1].strip()) and not any(ph.search(c) for c in cs):
            hdr, count = cs, 0
            continue
        if hdr is None or re.match(r"^:?-{3,}", cs[0] if cs else ""):
            continue
        ph_cells = [j for j, c in enumerate(cs) if ph.search(c) and j < len(hdr) and hdr[j]]
        if ph_cells:
            count += 1
        if len(ph_cells) < 2:
            continue
        title = _row_title(cs, ph)
        for j in ph_cells:
            for name in ph.findall(cs[j]):
                out.setdefault(name, _row_label(hdr[j], title, count))
    return out


def field_labels(template: str, roots=None, _tables: set | None = None) -> dict:
    """{placeholder: the words the template prints beside it}: the cell to its left (or above) in a workbook, the rest of its line or table
    row in a document or text file. The placeholder's own name ('interest_rate_and_term') says less than the label ('Interest Rate / Amort /
    Term'). {} on any trouble."""
    out: dict = {}
    try:
        from . import local_docs, review_call, template_fill
        src, err = local_docs.resolve_readable_file(template, roots=roots)
        if err or src is None:
            return {}
        ph = re.compile(template_fill.PLACEHOLDER_RE)
        header_on = str(os.environ.get("CRISSA_FIELD_LABELS_HEADER", "1")).strip().lower() not in ("0", "false", "no", "off", "")
        if src.suffix.lower() == ".xlsx":
            cells = {}
            for place, text in review_call._xlsx_cells(src):
                m = re.match(r"^(.+)!([A-Z]+)(\d+)$", place)
                if m:
                    cells[(m.group(1), m.group(2), int(m.group(3)))] = text
            for (sh, col, row), text in cells.items():
                for name in ph.findall(text):
                    left = chr(ord(col[-1]) - 1) if len(col) == 1 and col > "A" else ""
                    lab = cells.get((sh, left, row)) or cells.get((sh, col, row - 1)) or ""
                    if lab and not ph.search(lab):
                        out.setdefault(name, " ".join(lab.split())[:80])
            if header_on:                                # a TABLE ROW's fields: '<row title>: <column header>', over any left / above label
                _tl = _xlsx_table_labels(cells, ph)
                out.update(_tl)
                if _tables is not None:
                    _tables.update(_tl)
        else:
            text, _m = local_docs.extract_document_text(src)
            late: dict = {}                              # a line with several placeholders: the words just before each, used only if no line of its own labels it
            for line in str(text).splitlines():
                names = ph.findall(line)
                if len(set(names)) > 1:
                    pos = 0
                    for m in ph.finditer(line):
                        before = " ".join(re.sub(r"[|:]+", " ", line[pos:m.start()]).split())[-60:]
                        if before:
                            late.setdefault(m.group(1), before)
                        pos = m.end()
                elif names:
                    lab = " ".join(re.sub(r"[|:]+", " ", ph.sub(" ", line)).split())[:80]
                    for name in names:
                        if lab:
                            out.setdefault(name, lab)
            for name, lab in late.items():
                out.setdefault(name, lab)
            if header_on:
                _tl = _md_table_labels(str(text), ph)
                out.update(_tl)
                if _tables is not None:
                    _tables.update(_tl)
    except Exception:  # noqa: BLE001
        return out
    return out


def table_fields(template: str, roots=None) -> set:
    """The placeholders that are a TABLE ROW's cells (a row with placeholders in two or more columns under a header): the template's own
    structure, read by field_labels' table readers. set() on any trouble, or with CRISSA_FIELD_LABELS_HEADER off."""
    t: set = set()
    try:
        field_labels(template, roots, _tables=t)
    except Exception:  # noqa: BLE001
        return set()
    return t


def fields_line(fields: list, template: str, roots=None) -> str:
    """The FIELDS line of a prompt: each name with the template's own label for it in brackets."""
    lab = field_labels(template, roots)
    return ", ".join("%s [%s]" % (f, lab[f]) if lab.get(f) and lab[f].lower().replace(" ", "_") != f.lower() else f for f in fields)

LABELS_PER_CALL = 60            # the labels one helper call carries (as always)


def label_parts(args) -> int:
    """(b31 S108 LABELS, CRISSA_READ_EVERY_PAPER) How many calls per paper the template's labels take: 1 when they fit one call, and always 1 unless the switch is 1."""
    from . import read_every_paper
    if not read_every_paper.on():
        return 1
    try:
        n = len(_placeholders(template_of(args), _roots(args)))
    except Exception:  # noqa: BLE001
        return 1
    return max(1, (n + LABELS_PER_CALL - 1) // LABELS_PER_CALL)


def labels_not_asked(args) -> int:
    """How many of the template's labels today's single call leaves out (the count the report row names)."""
    try:
        return max(0, len(_placeholders(template_of(args), _roots(args))) - LABELS_PER_CALL)
    except Exception:  # noqa: BLE001
        return 0


def field_words(args, part: int = 0) -> list:
    """The labels of the template's fields as the helpers' brief names them (the template's own label, else the field's name in plain
    words), the first 60. [] when the job has no template or the template cannot be inspected."""
    try:
        fields = _placeholders(template_of(args), _roots(args))
    except Exception:  # noqa: BLE001
        return []
    lab = field_labels(template_of(args), _roots(args))
    return [w for w in ((lab.get(f) or re.sub(r"[_.\s-]+", " ", f)).strip() for f in fields[part * LABELS_PER_CALL:(part + 1) * LABELS_PER_CALL]) if w]


def readers_of(d: dict, template: str, roots=None) -> list:
    """b31 12-24, for the review's silent-row check: what each document's reader reported as NOT FOUND, as FIELD NAMES, and how many of
    its facts carried nothing: [{file, not_found: [field], empty}]. A not-found line is matched to a field by the template's own label
    (the words code gave the reader: 'Indemnity: Finding'), the line being that label or starting with it. Lines that match no field
    are left out, so no free text of a reader goes into the record."""
    _n = lambda s: re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()   # noqa: E731
    try:
        lab = field_labels(template, roots)
        by_label = {}
        for f in _placeholders(template, roots):
            by_label.setdefault(_n(lab.get(f) or re.sub(r"[_.\s-]+", " ", f)), f)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for doc in d.get("docs") or []:
        hit = set()
        for line in list(doc.get("not_found") or []) + list(doc.get("not_found_all") or []):
            n = _n(line)
            for L, f in by_label.items():
                if L and (n == L or n.startswith(L + " ")):
                    hit.add(f)
        if hit or doc.get("empty"):
            out.append({"file": Path(str(doc.get("file") or "?")).name, "not_found": sorted(hit), "empty": int(doc.get("empty") or 0)})
    return out


FIELD_LIST_LEAD = " These are the template's fields, the things to look for in this document: "     # b31 S82: the one new brain-facing sentence's lead


def _fact_field_on() -> bool:
    from . import helpers_call
    return helpers_call.fact_field_on()


def field_brief(args, part: int = 0) -> str:
    """The brain writes each helper's brief BEFORE it knows the template's fields, so a field its brief did not name (address, lender, a
    risk list) is never looked for. The fields' own names are added to every brief by code: each helper reports what ITS document states
    for any of them. '' when the job has no template or the template cannot be inspected."""
    try:
        fields = _placeholders(template_of(args), _roots(args))
    except Exception:  # noqa: BLE001
        return ""
    lab = field_labels(template_of(args), _roots(args))
    words = [(lab.get(f) or re.sub(r"[_.\s-]+", " ", f)).strip() for f in fields][part * LABELS_PER_CALL:(part + 1) * LABELS_PER_CALL]
    base = (" ALSO, for each of these template fields, report the fact this document states for it (the figure or words as the document "
            "writes them); a field this document does not state goes in not_found: " + "; ".join(w for w in words if w) + ".") if words else ""
    if base and _fact_field_on():             # b31 S82: the labels stand once, as a plain list of what to look for; the schema's enum holds them
        base = (FIELD_LIST_LEAD + "; ".join(w for w in words if w) + "." + " ALSO, for each of these template fields, report the fact this "
                "document states for it (the figure or words as the document writes them).")
    pc = printed_cells_lines(template_of(args), _roots(args)) if base else ""
    return base + (HELPER_PRINTED % pc if pc else "")


def _tok(s: str) -> list:
    return [t for t in re.split(r"[^a-z0-9]+", str(s or "").lower()) if t]


def _in_current_project(rels: list) -> list:
    """Of these paths (relative to the documents folder), the ones inside the current project (project_current.py); [] for none or no
    current project."""
    try:
        from . import project_current
        n = project_current.name()
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rels if n and Path(r).parts[:2] == ("Projects", n)]


def unique_file(raw: str):
    """The ONE file in the documents folders a loose name points at: the file whose name holds every word of the guess ('underwriting
    summary template' for 'template_underwriting_summary.xlsx'), or, when the guess has extra words (a deal's name added), the file all
    of whose words are in the guess, clearly better than every other. Same folder as the guess when it names one, same extension when
    one is given; None when none or several."""
    from . import local_docs
    g = Path(str(raw or "").strip())
    want, ext = _tok(g.stem), g.suffix.lower()
    if not want:
        return None
    gdir = [x for x in g.parent.parts if x not in (".", "/")]
    cands = []
    try:
        for root in local_docs._allowed_roots():
            for _m, rel, _p, _sz in local_docs._scan_root(root):
                if ext and Path(rel).suffix.lower() != ext:
                    continue
                cands.append(rel)
    except Exception:  # noqa: BLE001
        return None
    hits = [r for r in cands if set(want) <= set(_tok(Path(r).stem))]
    if len(hits) > 1:
        hits = _in_current_project(hits) or hits      # b31 12-24: several projects hold such a file; the current project's is meant
    if len(hits) == 1:
        return hits[0]
    if hits:
        return None
    pool = [r for r in cands if not gdir or list(Path(r).parent.parts[-len(gdir):]) == gdir] or cands
    scored = []
    for r in pool:
        ft = [t for t in _tok(Path(r).stem) if not t.isdigit()]
        if ft:
            scored.append((len(set(ft) & set(want)) / len(set(ft)), r))
    scored.sort(reverse=True)
    if scored and scored[0][0] >= 0.75 and (len(scored) == 1 or scored[1][0] <= scored[0][0] - 0.2):
        return scored[0][1]
    return None


def _fix_names(a: dict) -> None:
    """A template or document name that points at exactly one file is that file (the args dict is changed in place, before the job is filed)."""
    from . import local_docs
    for key in ("template", "template_path"):
        t = str(a.get(key) or "").strip()
        if t:
            src, err = local_docs.resolve_readable_file(t)
            if err or src is None:
                u = unique_file(t)
                if u:
                    a[key] = u
    items = a.get("jobs") if isinstance(a.get("jobs"), list) else a.get("briefs")
    for it in items or []:
        if isinstance(it, dict) and str(it.get("document") or "").strip():
            src, err = local_docs.resolve_readable_file(str(it["document"]))
            if err or src is None:
                u = unique_file(str(it["document"]))
                if u:
                    it["document"] = u


def bulk_to_job(args) -> str | None:
    """THE ONE ROAD (his ruling 12-18): a whole template filled from documents is the background job, steady, and she can be asked another
    question while it runs. fill_template called in the turn with values for half the template's fields or more (four values at least),
    for a template that sits beside documents, starts that job by code and answers with its start line; the call writes nothing. A change
    of a few values, a template with no documents beside it, a refused start: None = the call goes on as it always did (CRISSA_FILL_BULK_TO_JOB=0
    = never handed over)."""
    if str(os.environ.get(BULK_ENV, "1")).strip().lower() in ("0", "false", "no", "off", "") or not enabled():
        return None
    a = args if isinstance(args, dict) else {}
    vals = a.get("values") if isinstance(a.get("values"), dict) else {}
    n = sum(1 for v in vals.values() if v is not None and str(v).strip())
    if a.get("inspect_only") or n < BULK_MIN_VALUES:
        return None
    try:
        from . import job_queue, local_docs, template_fill
        if not job_queue.on() or not template_fill.on():
            return None
        raw = str(a.get("template_path") or "")
        src, err = local_docs.resolve_readable_file(raw)
        if err or src is None or src.suffix.lower() not in template_fill.TEMPLATE_EXT:
            return None
        if n * 2 < len(_placeholders(raw)):
            return None
        res = start_fill_job(src, str(a.get("output_name") or ""))
        if res is None:
            if getattr(_REFUSED, "raw", None):                               # b31 S108 mend 1 (every value): a refused start writes nothing in this turn; ONE_ROAD = 1 answers from the record, 0 with the queue's own text
                return refused_state(src) if (talk_refill_on() and "started in this turn" not in _REFUSED.raw) else _REFUSED.raw
            return None
        return ("A whole template filled from documents runs as a background job (steadier, and the User can ask something else meanwhile): "
                "nothing was written in this turn. " + res)
    except Exception:  # noqa: BLE001
        return None


_REFUSED = threading.local()      # b31 S108: the text job_queue refused the last start with ('NOT STARTED...'), set by start_fill_job; a record, never shown


def refused_state(src: Path) -> str:
    """(b31 S108, CRISSA_TALK_REFILL_ONE_ROAD.) What a fill call that was refused as a duplicate answers with: the state of the job on this template
    and of the list it made, read from the job queue and the list's record. Facts only: it names no answer to give."""
    from . import job_queue
    act = _active_fill(src)
    key = str(src.resolve())
    board = [j for j in job_queue._all() if j.get("kind") == "helpers" and job_queue._template_key(j.get("args") or {}) == key]
    j = act or (board[-1] if board else None)
    parts = ["No second job was started and nothing was written in this turn."]
    if j is not None:
        st = str(j.get("state") or "")
        parts.append("The job on this template, %s, is %s." % (j.get("id"), st if st != "queued" else "queued (waiting to start)"))
    try:
        by_key, tails = _template_lists(src)
    except Exception:  # noqa: BLE001
        by_key, tails = {}, []
    if tails:
        k = max(tails, key=lambda t: float(by_key[t][1].get("made_at") or 0))
        stem, rec = by_key[k]
        held = [str((r or {}).get("field") or "") for r in (rec.get("last_reasons") or []) if isinstance(r, dict)]
        checked = str(rec.get("status") or "").startswith("CHECKED")
        flags = ("%d flag%s" % (len(held), "" if len(held) == 1 else "s")) + ((": " + ", ".join(h for h in held[:10] if h)) if held else "")
        parts.append("Its list %s is %s (%s)." % (_list_name(rec, stem), "CHECKED" if checked else "a DRAFT", flags))
    elif j is not None and str(j.get("state") or "") in ("queued", "running"):
        parts.append("It has made no list yet.")
    else:
        parts.append("No list from a job is on record for this template.")
    return " ".join(parts)


def job_papers(args) -> list:
    """(b31 S108.) The papers a fill job reads, as its own list names them, in its order; [] for a compare job (two folders)."""
    try:
        return [] if is_compare(args) else _job_docs(args)
    except Exception:  # noqa: BLE001
        return []


def prior_papers(src: Path) -> list:
    """(b31 S108, CRISSA_TALK_REFILL_ONE_ROAD.) The papers the NEWEST list a job made from this template read, when that list still holds rows (the
    only list a fix round is started for); [] for none. Read from the list's record (its `papers`), never from words."""
    try:
        from . import template_fill
        best, best_t = [], -1.0
        for p in sorted(template_fill.output_dir().glob("*.review.json")):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
                same = bool(isinstance(rec, dict) and rec.get("template_path") and Path(rec_template(rec)).resolve() == src.resolve())
            except (OSError, ValueError):
                continue
            if same and job_made(rec) and rec.get("papers") and float(rec.get("made_at") or 0) > best_t:
                best, best_t = ([str(x) for x in rec["papers"]] if rec.get("last_reasons") else []), float(rec.get("made_at") or 0)
        return best
    except Exception:  # noqa: BLE001
        return []


def _keep_papers(docs: list, named: list, root: Path) -> tuple:
    """(kept, left): the folder's papers that the caller named, in the caller's order; left = the others. (docs, []) when none of the names is in the folder."""
    by_rel = {str(q.relative_to(root)): q for q in docs}
    by_name = {}
    for q in docs:
        by_name.setdefault(q.name, q)
    kept: list = []
    for n in named:
        q = by_rel.get(str(n)) or by_name.get(Path(str(n)).name)
        if q is not None and q not in kept:
            kept.append(q)
    if not kept:
        return docs, []
    return kept, [q for q in docs if q not in kept]


def refused_state_for(job_args) -> str:
    """(b31 S108.) refused_state for the template a start_background_job call names; a plain fact when the template cannot be found."""
    try:
        from . import local_docs
        src, err = local_docs.resolve_readable_file(str(template_of(job_args if isinstance(job_args, dict) else {}) or ""))
        if src is not None and not err:
            return refused_state(src)
    except Exception:  # noqa: BLE001
        pass
    return "No second job was started."


def start_fill_job(src: Path, output_name: str = "", checklist: "Path | None" = None, papers: "list | None" = None) -> str | None:
    """Start the filling job for a template and every document beside it (one road: helpers, sums, fill, judge). The start line, or None
    when it did not start (no documents beside it, the queue off, a refusal). checklist (b31 12-27, S100 C): a file of the same folder the
    job reads FIRST, so the eight-document limit never drops it. A folder with more than eight documents logs one 'fill_docs_over_limit' row
    (the ones not read)."""
    _REFUSED.raw = None
    try:
        from . import job_queue, local_docs
        root = next((r for r in local_docs._allowed_roots() if r == src.parent or r in src.parent.parents), None)
        docs = folder_docs(src)
        if checklist is not None:
            ck = Path(checklist).resolve()
            docs = [ck] + [q for q in docs if q.resolve() != ck]
        if root is None or not docs or not job_queue.on():
            return None
        _named = list(papers) if papers else (prior_papers(src) if talk_refill_on() else [])       # b31 S108: the papers the call names; a fix round reads the set of the round it fixes
        _left_out: list = []
        if _named:
            _ck = [docs[0]] if checklist is not None else []
            _kept_p, _left_out = _keep_papers(docs[len(_ck):], _named, root)
            docs = _ck + _kept_p
        _over_limit_row(src, docs)
        _lim = read_limit()                                    # b31 S103: CRISSA_READ_EVERY_PAPER = 1 reads every paper; else the eight of before
        _log_read_every(src, docs)
        job = {"kind": "helpers", "args": {
            "jobs": [{"document": str(q.relative_to(root)), "brief": "Every fact this document states that the template asks for.", "calculate": True}
                     for q in docs[:_lim]],
            "template": str(src.relative_to(root))}}
        if str(output_name or "").strip():
            job["args"]["output_name"] = str(output_name).strip()
        if _named:
            job["args"]["papers_fixed"] = True
        _record_not_read(job["args"], [q.name for q in docs[_lim:]])      # the papers the held list's own record names as not read stay on it (a fix round merges them)
        _record_not_read(job["args"], [q.name for q in _left_out], "not_named")         # b31 S108 mend 2: a paper the caller did not name is not read, and the sheet says exactly that
        _record_not_read(job["args"], unsupported_siblings(src), "unsupported")
        res = str(job_queue.run("start_background_job", job))
        if not res.startswith("Started"):
            _REFUSED.raw = res if res.startswith("NOT STARTED") else None
            return None
        return res
    except Exception:  # noqa: BLE001
        return None


FILL_DOC_LIMIT = 8      # documents a fill job reads (start_fill_job, _add_folder_docs); the facts text is capped at MAX_FACT_CHARS (+ DOC_LABELS_EXTRA_CHARS)


def read_limit() -> int:
    """The papers a fill job reads: all of them with CRISSA_READ_EVERY_PAPER = 1 (the helpers in batches, each paper its own share of the facts
    text), else FILL_DOC_LIMIT."""
    from . import read_every_paper
    return 10 ** 6 if read_every_paper.on() else FILL_DOC_LIMIT


def _log_read_every(src: Path, docs: list) -> None:
    """report / 1: one row at the start: the folder's papers, what a job reads today, the batches reading them all makes."""
    from . import read_every_paper
    if read_every_paper.mode() != "0" and len(docs) > 0:
        read_every_paper.log_start(src.name, [q.name for q in docs], FILL_DOC_LIMIT if not read_every_paper.on() else len(docs), key=str(src))


def unsupported_siblings(src: Path) -> list:
    """The files beside a template that are of a kind the kit does not read (a .eml, a .zip): folder_docs never lists them, and they are named
    in not_read as `unsupported` (S100 mend 3). Hidden, blocked and secret-like names and data files are not named."""
    from . import local_docs
    out = []
    try:
        for q in sorted(src.parent.iterdir(), key=lambda p: p.name.lower()):
            if q.name.startswith(".") or not q.is_file() or q.resolve() == src.resolve():
                continue
            if q.suffix.lower() in local_docs.supported_ext() or q.suffix.lower() in (".json", ".yaml", ".yml", ".md"):
                continue
            if local_docs._is_blocked_path(q.resolve()) or local_docs._skill_secret(q.resolve()):
                continue
            out.append(q.name)
    except Exception:  # noqa: BLE001
        return out
    return out


def _ocr_timeout_not_read(d: dict) -> list:
    """(b31 S108; follows CRISSA_FILL_NOT_READ_SAID.) One `timeout` entry for each paper of the job whose scanned pages' OCR ran out of time on its last
    read (the reader's own fact, local_docs.ocr_timed_out): the notes the reader returned are not text of the paper, so it was not read."""
    from . import local_docs, not_read
    out = []
    for doc in (d or {}).get("docs") or []:
        f = str((doc or {}).get("file") or "")
        pages = local_docs.ocr_timed_out(f) if f else []
        if pages:
            out.append(not_read.entry(f, "timeout", "page%s %s" % ("" if len(pages) == 1 else "s", ", ".join(str(x) for x in pages[:6]))))
    return out


def _record_not_read(args: dict, names: list, why: str = "limit") -> None:
    """S100 mend 1 point 6: the papers the limit left out go on the job's args (CRISSA_FILL_NOT_READ_SAID; off = nothing recorded)."""
    from . import not_read
    if names and not_read.mode() != "0":
        not_read.add_limit(args, names, why)


def _over_limit_row(src: Path, docs: list) -> None:
    """One log row when a folder holds more documents than a job reads: which are not read. Log only; no job is changed."""
    try:
        if len(docs) > read_limit():
            from . import display_call
            fn = display_call._JWLOG["fn"]
            if fn is not None:
                fn({"event": "fill_docs_over_limit", "template": src.name, "n_docs": len(docs), "limit": FILL_DOC_LIMIT,
                    "dropped": [q.name for q in docs[read_limit():]]})
    except Exception:  # noqa: BLE001
        pass


def short_to_job(args) -> str | None:
    """(b31 12-27, S100 C; CRISSA_FILL_SHORT_CALL.) fill_template called with a template and NO values (and not inspect_only) is the
    background job of the typed road: the kit gathers every document beside the template by code (folder_docs), so the brain names none and
    writes no value. An optional `checklist` (a file name in the same folder) is read first. 1 = starts the job and answers with its start
    line, which says which documents it reads and which it does not (the limit); report = None and one 'fill_short_would' row; 0 = None.
    None = the call goes on as it always did. A named checklist that is not in the folder is a plain fact and no job."""
    from . import template_fill
    mode = template_fill.short_call_mode()
    if mode == "0" or not enabled():
        return None
    a = dict(args) if isinstance(args, dict) else {}
    vals = a.get("values")
    if a.get("inspect_only") or (isinstance(vals, dict) and any(v is not None and str(v).strip() for v in vals.values())) \
            or (vals and not isinstance(vals, dict)):
        return None
    try:
        from . import display_call, job_queue, local_docs
        if not job_queue.on() or not template_fill.on() or not str(a.get("template_path") or "").strip():
            return None
        _fix_names(a)
        src, err = local_docs.resolve_readable_file(str(a.get("template_path")))
        if err or src is None or src.suffix.lower() not in template_fill.TEMPLATE_EXT:
            return None
        try:                                       # mend 1 point 5: the SAME places function bulk_to_job uses: a file with no places is no template
            _n_places = len(_placeholders(str(a.get("template_path"))))
        except ChainStop:
            _n_places = 0
        if _n_places == 0:
            if mode == "1":
                return "NOT STARTED: the file %s has no places to fill (0 placeholders), so no fill job was started." % src.name
            _fn = display_call._JWLOG["fn"]
            if _fn is not None:
                _fn({"event": "fill_short_no_places_would", "template": src.name})
            return None
        docs = folder_docs(src)
        if not docs:
            return None
        ck_raw = str(a.get("checklist") or "").strip()
        ck = None
        if ck_raw:
            hit = [q for q in docs if q.name.lower() == Path(ck_raw).name.lower()]
            if not hit:
                u = unique_file(ck_raw)
                f2, e2 = local_docs.resolve_readable_file(u) if u else (None, "x")
                hit = [f2] if f2 is not None and not e2 and f2.parent == src.parent.resolve() and f2.resolve() != src.resolve() else []
            ck = hit[0] if hit else None
            if ck is None and mode == "1":
                return ("NOT STARTED: the checklist %s is not in the folder of the template %s; the documents there are: %s."
                        % (Path(ck_raw).name, src.name, ", ".join(q.name for q in docs[:20])))
        order = ([ck] + [q for q in docs if q != ck]) if ck is not None else list(docs)
        if mode == "report":
            fn = display_call._JWLOG["fn"]
            if fn is not None:
                fn({"event": "fill_short_would", "template": src.name, "n_docs": len(order), "docs": [q.name for q in order[:FILL_DOC_LIMIT]],
                    "over_limit": max(0, len(order) - FILL_DOC_LIMIT), "checklist": ck.name if ck is not None else None})
            return None
        res = start_fill_job(src, str(a.get("output_name") or ""), checklist=ck)
        if res is None:
            if getattr(_REFUSED, "raw", None):                               # b31 S108 mend 1 (every value): as the bulk road
                return refused_state(src) if (talk_refill_on() and "started in this turn" not in _REFUSED.raw) else _REFUSED.raw
            return None
        read, left = order[:read_limit()], order[read_limit():]
        tail = " The job reads %d document%s of the template's folder: %s." % (len(read), "" if len(read) == 1 else "s", ", ".join(q.name for q in read))
        if left:
            tail += " Not read (the job takes %d documents at most): %s." % (FILL_DOC_LIMIT, ", ".join(q.name for q in left))
        return ("A whole template filled from documents runs as a background job (steadier, and the User can ask something else meanwhile): "
                "nothing was written in this turn. " + res + tail)
    except Exception:  # noqa: BLE001
        return None


def folder_docs(src: Path) -> list:
    """The documents that sit beside a template (its own folder, not below it): never the template, another template, a README / PLAN or a
    data file. Resolved paths, sorted by name."""
    from . import local_docs
    out = []
    for _m, _r, p_, _sz in sorted(local_docs._scan_root(src.parent), key=lambda t: t[1]):
        q = Path(p_)
        if q.parent != src.parent.resolve() or q == src.resolve() or q.name.lower() in ("readme.md", "plan.md"):
            continue
        if q.suffix.lower() in (".json", ".yaml", ".yml") or "template" in q.name.lower() or _has_fields(q):
            continue
        out.append(q)
    return out


def _add_folder_docs(a: dict) -> None:
    """The fields' answers can be in any document of the template's folder, and the brain's list is its guess (one memo was left out in 1 of 6
    runs): the documents beside the template that the list does not name are added, up to the eight a job takes. CRISSA_JOB_FILL_FOLDER_DOCS=0 = the list as given."""
    if str(os.environ.get("CRISSA_JOB_FILL_FOLDER_DOCS", "1")).strip().lower() in ("0", "false", "no", "off", ""):
        return
    if a.get("papers_fixed"):                       # b31 S108: the set was named (a fix round reads the papers of the round it fixes): nothing is added to it
        return
    from . import local_docs
    try:
        src, err = local_docs.resolve_readable_file(template_of(a))
        items = a.get("jobs") if isinstance(a.get("jobs"), list) else a.get("briefs")
        if err or src is None or not isinstance(items, list):
            return
        root = next((r for r in local_docs._allowed_roots() if r == src.parent or r in src.parent.parents), None)
        if root is None:
            return
        have = set()
        for it in items:
            if isinstance(it, dict) and str(it.get("document") or "").strip():
                f, e = local_docs.resolve_readable_file(str(it["document"]))
                if f is not None and not e:
                    have.add(f.resolve())
        _lim = read_limit()
        _left = [Path(str(it.get("document"))).name for it in items[8:] if isinstance(it, dict) and it.get("document")] if _lim <= FILL_DOC_LIMIT else []
        _all = folder_docs(src)
        _log_read_every(src, _all)
        for q in _all:
            if q.resolve() not in have and len(items) < _lim:
                items.append({"document": str(q.relative_to(root)), "brief": "Every fact this document states that the template asks for.", "calculate": True})
            elif q.resolve() not in have:
                _left.append(q.name)
        _record_not_read(a, _left)
        _record_not_read(a, unsupported_siblings(src), "unsupported")
    except Exception:  # noqa: BLE001
        return


def _has_fields(p: Path) -> bool:
    try:
        from . import template_fill
        if p.suffix.lower() not in template_fill.TEMPLATE_EXT or p.stat().st_size > 2_000_000:
            return False
        fill = template_fill._fill_docx if p.suffix.lower() == ".docx" else (
            template_fill._fill_xlsx if p.suffix.lower() == ".xlsx" else template_fill._fill_text)
        return bool(fill(p, None, {})[0])
    except Exception:  # noqa: BLE001
        return False


def run_step(job: dict, step_index: int) -> dict:
    """Steps after the helpers (index 1 = sums, 2 = fill)."""
    if step_index == 1:
        return step_sums(job)
    return step_fill(job)


# ------------------------------------------------------------------ b31 talk-refill (S12): one road for a correction of a list a job made
TALK_REFILL_ENV = "CRISSA_TALK_REFILL_ONE_ROAD"
TALK_EDIT_MAX = 3      # rows a talk call may change by itself on a job's list; more rows than this is a re-write of the list, which is the job's


def talk_refill_on(env=None) -> bool:
    """(CRISSA_TALK_REFILL_ONE_ROAD, code default 0; b31 12-25 S12.) 1 = fill_template called in a talk turn for a template whose latest
    list in the outputs folder was made by a job does not re-write that list: the rows the check held go through the job's own fix round
    (row block and all), a call that sends more than TALK_EDIT_MAX rows that differ from the list writes nothing, and a call that sends
    up to TALK_EDIT_MAX differing rows, IN ALL since the job made the list, change exactly those rows on top of the job's list (starred, named in the reply and the record's talk_edit).
    0 = the call writes the list it is given, as before."""
    e = os.environ if env is None else env
    return str(e.get(TALK_REFILL_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def job_made(rec) -> bool:
    """A list record a job made: the job's own marker, or what only a job's fill leaves in a record (the readers' not-found lists, the clause
    lines the ask showed whole, a fix round's count)."""
    return isinstance(rec, dict) and (str(rec.get("made_by") or "") == "job" or any(k in rec for k in ("readers", "clause_shown", "fix_rows")))


def _latest_list_record(src: Path):
    """(file stem, record) of the newest record made by a job from this template in the outputs folder (a partial list a talk turn wrote is
    not the base of anything); None when there is none."""
    from . import template_fill
    best, best_t = None, -1.0
    for p in sorted(template_fill.output_dir().glob("*.review.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
            same = bool(isinstance(rec, dict) and rec.get("template_path") and Path(rec_template(rec)).resolve() == src.resolve())
        except (OSError, ValueError):
            continue
        if same and float(rec.get("made_at") or 0) > best_t and job_made(rec):
            best, best_t = (p.name.replace(".review.json", ""), rec), float(rec.get("made_at") or 0)
    return best


def _template_lists(src: Path) -> tuple:
    """(lists by key, tails): every list a job made from this template in the outputs folder, one entry per list (the checked copy's record when
    there is one), and the tails = the lists no other list was made from. A list is made from another by a fix round (fix_rows.from) or by a
    talk edit (talk_edit.on, else talk_edit.from); both are written by code, no words are read. Each entry: key -> (stem, record)."""
    by_key, _stem_key, tails = _template_scan(src)
    return by_key, tails


def _template_scan(src: Path) -> tuple:
    """(lists by key, record stem -> key, tails): the scan behind _template_lists."""
    from . import template_fill
    by_key: dict = {}
    stem_key: dict = {}
    for p in sorted(template_fill.output_dir().glob("*.review.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
            same = bool(isinstance(rec, dict) and rec.get("template_path") and Path(rec_template(rec)).resolve() == src.resolve())
        except (OSError, ValueError):
            continue
        if not same or not job_made(rec):
            continue
        stem = p.name[:-len(".review.json")]
        key = Path(str(rec.get("output") or stem)).stem
        stem_key[stem] = key
        cur = by_key.get(key)
        if cur is None or (str(rec.get("status") or "").startswith("CHECKED") and not str(cur[1].get("status") or "").startswith("CHECKED")):
            by_key[key] = (stem, rec)
    parents = set()
    for _key, (_stem, rec) in by_key.items():
        te = rec.get("talk_edit") if isinstance(rec.get("talk_edit"), dict) else None
        par = (te.get("on") or te.get("from")) if te else ((rec.get("fix_rows") or {}).get("from") if isinstance(rec.get("fix_rows"), dict) else None)
        if par and stem_key.get(str(par), str(par)) != _key:                 # a list written again under its own name is not its own parent
            parents.add(stem_key.get(str(par), str(par)))
    tails = sorted((k for k in by_key if k not in parents), key=lambda k: float(by_key[k][1].get("made_at") or 0))
    if by_key and not tails:                                                 # a ring in the records: the newest list is the tail
        tails = [max(by_key, key=lambda k: float(by_key[k][1].get("made_at") or 0))]
    return by_key, stem_key, tails


def _talk_parent_key(rec: dict, by_key: dict, stem_key: dict):
    """The key of the list a road copy was made on (its record's talk_edit.on, else talk_edit.from); None for a list that is no road copy."""
    te = rec.get("talk_edit") if isinstance(rec.get("talk_edit"), dict) else None
    if not te:
        return None
    par = str(te.get("on") or te.get("from") or "")
    k = stem_key.get(par, par)
    return k if k in by_key else None


def _newest_road_copy_key(by_key: dict, stem_key: dict, key: str):
    """(b31 S29) The newest road copy of the chain the list `key` belongs to, or None when `key` is itself the newest or the chain has no road copy.
    A chain = the job's list and every copy the road made from it, read from the records' own links (talk_edit.on / .from), never from file names."""
    root, seen = key, set()
    while root in by_key and root not in seen:
        seen.add(root)
        par = _talk_parent_key(by_key[root][1], by_key, stem_key)
        if par is None:
            break
        root = par
    chain, grew = {root}, True
    while grew:
        grew = False
        for k, (_st, rec) in by_key.items():
            if k not in chain and _talk_parent_key(rec, by_key, stem_key) in chain:
                chain.add(k)
                grew = True
    copies = [k for k in chain if k != root]
    if not copies:
        return None
    newest = max(copies, key=lambda k: float(by_key[k][1].get("made_at") or 0))
    return None if newest == key else newest


def _list_name(rec: dict, stem: str) -> str:
    return str(rec.get("checked_file") or rec.get("output") or stem)


def pick_list(src: Path, named: str = "") -> tuple:
    """THE LIST THE PERSON IS WORKING ON (b31 S19 c), by the records' structure: (stem, record, None) or (None, None, [names]) when two or more
    lists are open and nothing in the call settles which. In order: the list the call names (its file name); the tail of the chain a talk edit
    was made on; the only tail. No word of the turn is read."""
    by_key, tails = _template_lists(src)
    if not by_key:
        return None, None, []
    n = Path(str(named or "")).stem.lower() if named else ""
    if n:
        for k, (stem, rec) in by_key.items():
            if n in {stem.lower(), k.lower(), Path(str(rec.get("checked_file") or "-")).stem.lower(), Path(str(rec.get("output") or "-")).stem.lower()}:
                return stem, rec, None
    talked = [k for k in tails if isinstance(by_key[k][1].get("talk_edit"), dict)]
    pool = talked or tails
    if len(pool) == 1:
        return by_key[pool[0]][0], by_key[pool[0]][1], None
    return None, None, [_list_name(by_key[k][1], by_key[k][0]) for k in pool]


def cleared_list(rec) -> bool:
    """The check has cleared this list: it was checked and holds no row (the road's own test of a cleared list)."""
    return bool(isinstance(rec, dict) and int(rec.get("reviews") or 0) >= 1 and not rec.get("last_reasons"))


# b31 12-29: typography alone is no change (j6new1: a call re-sent a row with its dashes retyped and it was filed as a changed row). An explicit
# table, never a Unicode folding: letters, digits, signs, decimal points, commas and units stay as they are.
_TYPOGRAPHY = str.maketrans({**{c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"},
                             **{c: "'" for c in "\u2018\u2019\u201a\u201b"}, **{c: '"' for c in "\u201c\u201d\u201e\u201f"},
                             "\u2026": "..."})


def _same_cell(a, b) -> bool:
    from . import review_stamp
    plain = lambda v: " ".join(review_stamp.strip_star(str(v or ""))[0].translate(_TYPOGRAPHY).split())     # split(): no-break and repeated spaces too
    return plain(a) == plain(b)


def start_fix_round(src: Path, output_name: str = "") -> tuple:
    """The road's own start of the job for a list with held rows and fix rounds left: (start line | None, one plain sentence of the true reason
    when it did not start). A start for a stated reason of the record, so the User's words of this turn do not decide it; never while a job
    for the template is queued or running (job_queue.active_fill_for)."""
    try:
        from . import job_queue
        act = job_queue.active_fill_for({"template": str(src)}) or job_queue.active_fill_for({"template": src.name})
        if act is not None:
            return None, ("The job %s for this template is still %s, so no second one is started; its result is the new draft and follows by itself."
                          % (act["id"], "queued" if act.get("state") == "queued" else "running"))
        with job_queue.system_start():
            line = start_fill_job(src, output_name)
        if line:
            return line, ""
        return None, "The job could not be started: the template has no documents beside it, or the job queue is off."
    except Exception:  # noqa: BLE001
        return None, "The job could not be started."


def _active_fill(src: Path):
    try:
        from . import job_queue
        return job_queue.active_fill_for({"template": str(src)}) or job_queue.active_fill_for({"template": src.name})
    except Exception:  # noqa: BLE001
        return None


def _named_list_template(raw: str):
    """When the call's path names a list a job made (a file of the outputs folder, by its record), the template that list was made from; else None."""
    from . import template_fill
    n = Path(str(raw or "")).stem.lower()
    if not n:
        return None
    for p in sorted(template_fill.output_dir().glob("*.review.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and job_made(rec) and rec.get("template_path") and n in {
                p.name[:-len(".review.json")].lower(), Path(str(rec.get("output") or "-")).stem.lower(), Path(str(rec.get("checked_file") or "-")).stem.lower()}:
            return Path(rec_template(rec))
    return None


def _made_say(stem: str, rec: dict) -> str:
    """(b31 S30) The opening sentence of a talk-road answer about a list. A list the job made: as always. A road copy (its record carries
    talk_edit): its record's facts, the job's list it is a copy of and the rows changed in conversation."""
    te = rec.get("talk_edit") if isinstance(rec, dict) and isinstance(rec.get("talk_edit"), dict) else None
    if te is None:
        return "The list %s was made by a job from the documents." % stem
    n = len(te.get("rows") or [])
    return "The list %s is a copy of the job's list %s with %d row(s) changed in conversation." % (stem, str(te.get("from") or te.get("on") or ""), n)


def _rows_only_round(src: Path) -> bool:
    """(b31 S108) True when the fix round of this template asks the held rows alone (a checklist-shaped form with the row-fix road on); False when it
    makes the whole list again (and the kit then puts the rows the check did not hold back as they were: _protect_unheld)."""
    try:
        return bool(fix_rows_on() and quote_job({"template": str(src)}))
    except Exception:  # noqa: BLE001
        return False


class _RefusedTemplate(ChainStop):
    """Raised when a blank-template record's source_template/src fails resolve_readable_file."""


def _talk_refill_template(src: Path, named: str, raw: str, rec: dict) -> tuple[list, str, list | None, dict | None, Path | None]:
    """Resolve the template path and placeholders for talk_refill.
    For a blank-template open-loop record (whose source_template has no {{placeholders}}), use its existing working_copy twin
    (or recreate one via open_loop.blank_twin without mutating source_template).
    -> (fields, tpl_path, roots, twin_meta, created_twin_dir)."""
    import shutil
    import uuid
    from . import local_docs, review_call
    wc = str(rec.get("working_copy") or "").strip() if isinstance(rec, dict) else ""
    src_tpl = str(rec.get("source_template") or "").strip() if isinstance(rec, dict) else ""
    ol = rec.get("open_loop") if isinstance(rec, dict) and isinstance(rec.get("open_loop"), dict) else {}
    if wc:
        wcp = Path(wc)
        if wcp.is_file():
            wroots = review_call._copied_roots(wc, None)
            try:
                f = _placeholders(wc, roots=wroots)
                if f:
                    return f, wc, wroots, {"source_template": src_tpl or str(src), "working_copy": wc}, None
            except ChainStop:
                pass
    if not (wc or src_tpl):
        try:
            tpl0 = str(src) if named else raw
            f = _placeholders(tpl0)
            return f, tpl0, None, None, None
        except ChainStop:
            if not ol.get("papers"):
                raise
    from . import open_loop
    base_raw = src_tpl if src_tpl else str(src)
    base_src, base_err = local_docs.resolve_readable_file(base_raw)
    if base_err or base_src is None or not base_src.is_file():
        raise _RefusedTemplate("The source template could not be read safely.")
    tasks, _text, _form, fillable = open_loop.read_template(base_src)
    if fillable:
        f = _placeholders(str(base_src))
        return f, str(base_src), None, None, None
    if not tasks:
        raise ChainStop("The template could not be filled: no blank answer cells were found.")
    twin_dir = _twins_dir() / ("talk-" + uuid.uuid4().hex[:12])
    try:
        twin_dir.mkdir(parents=True, exist_ok=True)
        twin, _bad = open_loop.blank_twin(base_src, [dict(t, rawkey=t["key"]) for t in tasks], twin_dir)
        wroots = review_call._copied_roots(str(twin), None)
        f = _placeholders(str(twin), roots=wroots)
    except Exception:
        shutil.rmtree(twin_dir, ignore_errors=True)
        raise
    if not f:
        shutil.rmtree(twin_dir, ignore_errors=True)
        return [], str(twin), wroots, None, None
    return f, str(twin), wroots, {"source_template": str(base_src), "working_copy": str(twin)}, twin_dir


def talk_refill(args) -> dict | None:
    """The talk road of fill_template for a list a job made. None = not applicable (the call goes on as it always did). Else a dict:
    {'result': text} = the call writes nothing and this is its answer; or {'args': the call to run, 'prefix': text, 'edit': {...}} = the call
    runs with the job's list as its start and the changed rows put on it (talk_refill_done then fixes the new record).
    b31 S19: the list is the one the person is working on (pick_list); at the fix rounds' cap (or when no round can run) a small edit of rows
    the check does not hold is written; every sentence says only what the code will do."""
    if not talk_refill_on():
        return None
    a = args if isinstance(args, dict) else {}
    created_twin_dir: Path | None = None
    try:
        from . import local_docs, template_fill
        if a.get("inspect_only") or not isinstance(a.get("values"), dict):
            return None
        raw = str(a.get("template_path") or "")
        src, err = local_docs.resolve_readable_file(raw)
        named = ""
        if err or src is None or src.suffix.lower() not in template_fill.TEMPLATE_EXT or _under(src, template_fill.output_dir()):
            tsrc = _named_list_template(raw)
            if tsrc is None:
                return None
            src, named = tsrc, raw
        stem, rec, ask = pick_list(src, named)
        if stem is None:
            if ask:
                return {"result": ("More than one list made from this template is open: %s. Nothing was written and no job was started. "
                                   "Ask the User which list they mean, then call fill_template again with template_path set to that list's file name." % ", ".join(ask[:5]))}
            return None
        redir_n = 0
        by_key2, stem_key2, _t2 = _template_scan(src)
        key0 = next((k for k, v in by_key2.items() if v[0] == stem), None)
        newest_key = _newest_road_copy_key(by_key2, stem_key2, key0) if key0 else None
        if newest_key:                                                   # b31 S29: the spoken changes of a chain are one set, applied on its newest copy
            stem, rec = by_key2[newest_key]
            redir_n = len((rec.get("talk_edit") or {}).get("rows") or []) if isinstance(rec.get("talk_edit"), dict) else 0
        fields, tpl_path, tpl_roots, twin_meta, created_twin_dir = _talk_refill_template(src, named, raw, rec)
        if not fields:
            return None
        sent_raw = {str(k).strip(): str(v) for k, v in a["values"].items() if str(k).strip() and v is not None and str(v).strip()}
        sent, _taken, unused = template_fill.map_values(sent_raw, set(fields))
        old = {str(x.get("name")): str(x.get("value") if x.get("value") is not None else "")
               for x in (rec.get("fields") or []) if isinstance(x, dict) and x.get("name")}
        differ = [f for f in fields if f in sent and not _same_cell(sent[f], old.get(f, ""))]
        hold_rec, hold_stem = rec, stem
        if int(rec.get("reviews") or 0) < 1 and isinstance(rec.get("talk_edit"), dict):       # an edit not yet checked: what the list it was made on holds still holds
            by_key, _t = _template_lists(src)
            base = next((v for k, v in by_key.items() if v[0] == str(rec["talk_edit"].get("on") or "") or k == str(rec["talk_edit"].get("on") or "")), None)
            if base:
                hold_stem, hold_rec = base
        held = held_from_record(hold_stem, hold_rec, fields)
        held_all = list(held["all_named"]) if held else []
        held_diff = [f for f in differ if f in held_all]
        free_diff = [f for f in differ if f not in held_all]
        head = _made_say(stem, rec) + " "
        if newest_key:
            head += ("The newest copy of this list is %s; this call was read against it, so the count is that of the chain: the earlier %d changed row(s) are on it. " % (stem, redir_n))
        unk = _unknown_fields_say(list(unused), fields)                  # b31 S28: a field name the list does not have is named, and nothing is written for it
        if unk:
            head += unk + " "
        prev_rows0 = [str(x) for x in ((rec.get("talk_edit") or {}).get("rows") or [])] if isinstance(rec.get("talk_edit"), dict) else []
        if held_all:
            coming, why_none = False, ""
            if held["named"]:
                line, why_not = start_fix_round(src, _next_chain_name(str(rec.get("output") or stem)))           # b31 S24: a fix round never takes its file name from a talk call's words, and never the held list's own file: it takes the next name of the job's chain
                coming = bool(line) or _active_fill(src) is not None
                body = (("The check holds %d row(s): %s. The job's own fix round re-asks exactly those rows from the documents, each with its whole clause "
                         "lines, and every other row keeps its value; the text this call sends for a held row is not used. %s" if _rows_only_round(src) else
                         "The check holds %d row(s): %s. The job's own fix round reads the documents again and makes the list again; only these rows can take a new value, "
                         "and every other row keeps the value it has now; the text this call sends for a held row is not used. %s") % (
                            len(held_all), ", ".join(held_all[:10]),
                            (line + " The fix round ends with a new draft that is checked.") if line else why_not))
                why_none = why_not
            elif held.get("ocr_rows") and set(held["ocr_rows"]) == set(held.get("user_rows") or []):
                why_none = ("The check holds %s only because the figure is found on a scanned (OCR) page alone. A fix round cannot clear that, so no fix round will run; "
                            "a person has to look at the scanned page." % ", ".join(held["ocr_rows"][:6]))
            elif held.get("user_rows"):
                why_none = "The check holds %s for a person to decide (two sums of the same figures disagree); no fix round will run." % ", ".join(held["user_rows"][:6])
            else:
                why_none = "The fix rounds are used up (%d), so no further fix round will run." % held["round"]
            if coming:
                if free_diff:
                    body += (" Rows this call sends that differ from the list and are not held (%s) were not written; after the fix round has ended "
                             "they can be sent again, at most %d rows in all. %s" % (", ".join(free_diff[:10]), TALK_EDIT_MAX, _left_say(prev_rows0)))
                return {"result": head + "Nothing was written by this call. " + body}
            if held_diff or not differ:
                lead = ("Nothing was written by this call: it sends the held row(s) %s, and a held row is not changed by a call. " % ", ".join(held_diff[:10])) if held_diff else (
                    ("Nothing was written for the field it names. Every other value this call sends is already in the list. " if sent else "Nothing was written. ") if unk else
                    "Nothing was written: every value this call sends is already in the list. ")
                _ocr_only = bool(held.get("ocr_rows")) and set(held["ocr_rows"]) == set(held.get("user_rows") or []) and not held["named"]      # b31 S108: held only by OCR-only rows
                return {"result": head + lead + ("The check still holds %d row(s) after %d fix rounds: %s. " % (len(held_all), held["round"], ", ".join(held_all[:10]))
                                                 if not (held["named"] or _ocr_only) else "The check holds %d row(s): %s. " % (len(held_all), ", ".join(held_all[:10])))
                        + (_cap_facts(held["round"]) if not (held["named"] or _ocr_only) else why_none + " A held row stays held: no job will change it now, and only the User, reading it against the documents, can decide about it.")
                        + " " + (("Rows the check does not hold can be changed on the User's word, at most %d rows in all over every call: call fill_template with "
                                  "only those rows' fields and their new values, without a held row. " % TALK_EDIT_MAX) if len(prev_rows0) < TALK_EDIT_MAX else "")
                        + _left_say(prev_rows0)}
            # no round will run and every row this call changes is free: the small edit below is written on top of the list, the held rows stay held
        from . import open_loop_check                                   # b31 12-29: an open-loop list states its own check's state, not the row review's
        state = open_loop_check.talk_state(rec, template_fill.output_dir())
        still = open_loop_check.still_open(rec, template_fill.output_dir(), free_diff) if state is not None else ""
        if not differ:
            if state is not None:
                return {"result": head + (("Nothing was written for the field it names. " + ("Every other value this call sends is already in the list. " if sent else "")
                                           if unk else "Nothing was written: every value this call sends is already in the list. ") + state + still)}
            return {"result": head + (("Nothing was written for the field it names. Every other value this call sends is already in the list, and the check holds no row of it."
                                      if sent else "Nothing was written.") if unk else
                                      "Nothing was written: every value this call sends is already in the list, and the check holds no row of it.")}
        prev = rec.get("talk_edit") if isinstance(rec.get("talk_edit"), dict) else {}          # the rows already changed in talk since the job made the list
        prev_rows = [str(x) for x in prev.get("rows") or []]
        total = list(dict.fromkeys(prev_rows + free_diff))
        if len(total) > TALK_EDIT_MAX:
            loop_list = state is not None
            still = open_loop_check.still_open(rec, template_fill.output_dir(), []) if loop_list else ""
            if not held_all and cleared_list(rec):                                          # the check has cleared this list
                note_refused_rewrite(src)
                return {"result": head + ("The check has cleared this list. Nothing was written and no job was started: this call sends %d row(s) that differ from it (%s). "
                                          "The list is kept as it is. A new list from the documents is made by start_background_job when the User asks for one. To change a row on the User's word, call fill_template "
                                          "with only that row's field and its new value; at most %d rows in all may be changed in conversation on a list the job made. %s" % (
                                              len(free_diff), ", ".join(free_diff[:10]), TALK_EDIT_MAX,
                                              ("%d row(s) are already changed on this list (%s) and this call tried %d. " % (len(prev_rows), ", ".join(prev_rows[:10]), len(free_diff))
                                               + _left_say(prev_rows, loop_list)) if prev_rows else _left_say(prev_rows, loop_list))) + still}
            return {"result": head + ("Nothing was written: this call sends %d row(s) that differ from the list (%s)%s, which makes %d rows changed in conversation on a list the job "
                                      "made from the documents; at most %d rows in all, over every call since the job made it, may be changed in conversation. The list is as it was. "
                                      "To change a row on the User's word, call fill_template with only that row's field and its new value; every other row keeps the job's value. "
                                      "To make the list again from the documents, start the job. %s" % (
                                          len(free_diff), ", ".join(free_diff[:10]),
                                          ("; %d row(s) were already changed in conversation: %s" % (len(prev_rows), ", ".join(prev_rows[:10]))) if prev_rows else "",
                                          len(total), TALK_EDIT_MAX,
                                          ("This call tried %d more; " % len(free_diff)) + _left_say(prev_rows, loop_list))) + still}
        import time as _t
        day = _t.strftime("%Y-%m-%d")
        dates = {str(k): str(v) for k, v in (prev.get("dates") or {}).items() if k in prev_rows}
        for f in free_diff:
            dates[f] = day
        merged = {f: old[f] for f in fields if f in old and old[f].strip()}
        for f in free_diff:
            merged[f] = sent[f]
        origins = {str(x["name"]): x["origin"] for x in (rec.get("fields") or []) if isinstance(x, dict) and x.get("origin") and x.get("name") not in free_diff}
        template_fill.set_origins(origins)
        template_fill.set_readers(rec.get("readers"))
        template_fill.set_clause_shown(rec.get("clause_shown"))
        template_fill.set_later_effect(rec.get("later_effect"), rec.get("later_effect_unjudged"))             # b31 S33: a talk edit of a job-made list keeps the pairs that job judged
        template_fill.set_row_card(rec.get("row_card"), rec.get("row_card_unjudged"), rec.get("row_card_cost"))
        template_fill.set_subject_pairs(rec.get("later_effect_subject"), rec.get("later_effect_subject_cost"), rec.get("limit_source_subject_would"), rec.get("row_card_subject"), rec.get("row_card_subject_cost"))
        template_fill.set_limit_direction(rec.get("limit_direction"), rec.get("limit_direction_unjudged"), rec.get("limit_direction_cost"))
        template_fill.set_made_by("job")
        template_fill.set_limit_contradicted(rec.get("limit_contradicted"))
        template_fill.set_limit_source(rec.get("limit_source"))
        template_fill.set_talk_edited({f: dates.get(f, day) for f in total})
        try:                                                       # the deliverable's papers-not-read survive a talk edit: the record and the footnote are written again
            from . import not_read as _nrt
            if _nrt.on() and rec.get("not_read"):
                template_fill.set_not_read(rec["not_read"], _nrt.footnote(rec["not_read"]))
        except Exception:  # noqa: BLE001
            pass
        template_fill.set_blank_ok({f for f in fields if f in old and not old[f].strip()} or None)       # a remark room the job left empty stays empty
        run_args = dict(a, values=merged)
        run_args["output_name"] = _fresh_output_name(output_name(a), str(rec.get("output") or stem))      # b31 S24 round 2: no edit lands on a file that is a list already
        if twin_meta is not None:
            run_args["template_path"] = tpl_path
        elif named:
            run_args["template_path"] = str(src)
        plan = {"args": run_args,
                "edit": {"from": str(prev.get("from") or stem), "on": stem, "rows": total, "count": len(total), "dates": {f: dates.get(f, day) for f in total}},
                "rec": rec,
                "prefix": (unk + " " if unk else "") + (("The newest copy of this list is %s; the change was made on it, so the new copy carries the earlier %d changed row(s) too. " % (stem, redir_n)) if newest_key else "") + (_made_say(stem, rec) + " This call changes %d row(s) on it, %s; the other %d rows keep the job's values. "
                           "In all %d row(s) of this list have been changed in conversation since the job made it (%s); at most %d are allowed. %s "
                           "%s %s" % (
                               len(free_diff), ", ".join(free_diff), len(merged) - len(free_diff), len(total), ", ".join(total), TALK_EDIT_MAX,
                               _left_say(total, state is not None),
                               "The changed rows are written on the User's word, starred with a footnote, and checked like every row." if state is None else
                               "The changed rows' text was sent by this call in conversation and does not come from the job; it is kept as written, starred with a "
                               "footnote. The new draft is not checked yet. " + state + still,
                               ("The check still holds %d row(s) that this call did not change (%s): the list stays a DRAFT until the User settles them. %s "
                                % (len(held_all), ", ".join(held_all[:10]),
                                   _cap_facts(held["round"]) if not held["named"] else
                                   "%s %d of %d fix rounds are used." % (why_none, held["round"], FIX_ROWS_MAX_ROUNDS))) if held_all else ""))}
        if tpl_roots is not None:
            plan["roots"] = tpl_roots
        if twin_meta is not None:
            plan["twin_meta"] = twin_meta
        if created_twin_dir is not None:
            plan["created_twin_dir"] = str(created_twin_dir)
        created_twin_dir = None
        return plan
    except _RefusedTemplate as exc:
        return {"result": "Nothing was written: %s" % str(exc)[:200]}
    except Exception:  # noqa: BLE001 - a road that could not be read leaves the call as it was
        return None
    finally:
        if created_twin_dir is not None:
            import shutil
            shutil.rmtree(created_twin_dir, ignore_errors=True)


def _unknown_fields_say(names: list, fields: list) -> str:
    """(b31 S28) The names a call sent that the list has no field for, said as a fact with the list's own pattern of note fields read from the record."""
    names = [str(n) for n in names if str(n).strip()]
    if not names:
        return ""
    pats = []
    for f in fields:
        m = re.match(r"^(.*?)(\d+)$", str(f))
        if m and m.group(1) and (m.group(1) + "N") not in pats:
            pats.append(m.group(1) + "N")
    notes = [p for p in pats if "note" in p.lower()]
    tail = (" its note fields are named %s." % ", ".join(notes[:3])) if notes else ((" its numbered fields are named %s." % ", ".join(pats[:6])) if pats else "")
    return " ".join("The list has no field named %s;%s" % (n, tail) if tail else "The list has no field named %s." % n for n in names[:3])


def _cap_facts(rounds_used: int) -> str:
    """(b31 S24, one source) What is true of a held row once the fix rounds are used up: the cap sentence and the edit's answer both say it from here."""
    return ("The fix rounds are used up (%d), so no further fix round will run. A held row stays held: no job will change it now, and only the User, "
            "reading it against the documents, can decide about it." % rounds_used)


_STAMP_END = re.compile(r"(?i)[-_ ](?:DRAFT|CHECKED|APPROVED)$")


def _list_base(name: str) -> str:
    """A list file's name without its extension and stamp: the key a list is known by in the outputs folder."""
    st = Path(str(name or "")).stem
    return _STAMP_END.sub("", st).strip().lower()


def _bases_in_outputs() -> set:
    from . import template_fill
    try:
        return {_list_base(p.name) for p in template_fill.output_dir().iterdir() if p.is_file() and not p.name.endswith(".review.json")}
    except OSError:
        return set()


def _next_chain_name(held_output: str) -> str:
    """(b31 S24 round 2, S28) The next name of the job's own chain for a list: its name without stamp and without a trailing version, then v<highest taken + 1>
    (v2 first). The version is read with a hyphen, a space or an underscore before it; the next name keeps the list's own separator and letter case and
    counts above the highest version under any of those separators. Never a file that exists."""
    st = Path(str(held_output or "")).stem
    st = _STAMP_END.sub("", st).strip()
    m = re.match(r"(?i)^(.*?)([-_ ])v\d+$", st)
    sep = m.group(2) if m else "-"
    base = (m.group(1) if m else st).strip() or "list"
    taken = _bases_in_outputs()
    top = max([int(g.group(1)) for t in taken for g in [re.match(r"^" + re.escape(base.lower()) + r"[-_ ]v(\d+)$", t)] if g] or [1])
    return "%s%sv%d" % (base, sep, top + 1)


def _fresh_output_name(asked: str, held_output: str) -> str:
    """The file name a road write may use: the call's own name when no list of that name exists, else the next name of the chain of the list it is made on."""
    if asked and _list_base(asked) and _list_base(asked) not in _bases_in_outputs():
        return asked
    return _next_chain_name(held_output)


def _left_say(done: list, open_loop_list: bool = False) -> str:
    """(b31 S24) How many rows of the list are changed in conversation and how many are left, counted from the record's talk_edit rows."""
    n = len(done)
    left = max(0, TALK_EDIT_MAX - n)
    if open_loop_list:                  # b31 12-29: the code cannot know who worded a row's text, so on such a list it is not said to be the User's
        s = "%d of the %d rows this list allows to be changed in conversation are changed; %d left." % (min(n, TALK_EDIT_MAX), TALK_EDIT_MAX, left)
        if left == 0:
            s += (" No more rows can be changed on this list: a later call changes nothing. A new list made from the documents by a job carries none "
                  "of the rows changed in conversation.")
        return s
    s = "%d of the %d rows this list allows for the User's own words, said in conversation, are changed; %d left. These rows are for what the User says in conversation." % (min(n, TALK_EDIT_MAX), TALK_EDIT_MAX, left)
    if left == 0:
        s += (" No more rows can be changed on this list: a later call changes nothing. A new list made from the documents by a job carries none of the "
              "User's notes; they would have to be said again.")
    return s


def _under(p: Path, d: Path) -> bool:
    try:
        p.resolve().relative_to(Path(d).resolve())
        return True
    except (ValueError, OSError):
        return False


def _plain_name(x: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", Path(str(x or "")).stem.lower() if "." in str(x or "") else str(x or "").lower()).split())


_REWRITE_REFUSED = threading.local()     # templates whose cleared list the talk road refused to rewrite in THIS user turn, on this turn's thread only


def note_refused_rewrite(src: Path) -> None:
    got = getattr(_REWRITE_REFUSED, "keys", None)
    if got is None:
        got = _REWRITE_REFUSED.keys = set()
    got.add(str(Path(src).resolve()))


def forget_refused_rewrites() -> None:
    """A new USER turn starts (job_queue.reset_turn_starts)."""
    _REWRITE_REFUSED.keys = set()


def _made_at(rec) -> float:
    try:
        return float(rec.get("made_at") or 0)
    except (TypeError, ValueError):
        return 0.0


def fresh_fill_args(args: dict, others: list) -> tuple:
    """(CRISSA_TALK_REFILL_ONE_ROAD; b31 12-29.) The args a fill job is filed with: as given when the name it would write is free, else a copy
    with the next free name of that name's chain, so a new job never replaces or removes a file that is there (template_fill treats a same-name
    draft written in the last OWN_WINDOW_S as its own). Taken = every list in the outputs folder and the names of the jobs in `others` (queued
    or running). -> (args, None | (the name that was taken, the new name, its extension))."""
    from . import template_fill
    ext = Path(str(template_of(args) or "")).suffix.lower()
    if ext not in template_fill.TEMPLATE_EXT:
        ext = ".md" if is_compare(args) else ".xlsx"

    def final(a) -> str:
        return template_fill.clean_output_name(output_name(a) + ext)

    taken = _bases_in_outputs() | {_list_base(final(o)) for o in others}
    asked = final(args)
    if _list_base(asked) not in taken:
        return args, None
    stem = _STAMP_END.sub("", Path(asked).stem).strip()[:90]
    new = _next_chain_name(stem + ext)
    while _list_base(new + ext) in taken:
        m = re.match(r"(?i)^(.*[-_ ]v)(\d+)$", new)
        new = "%s%d" % (m.group(1), int(m.group(2)) + 1)
    return dict(args, output_name=new), (stem, new, ext)


def cleared_fill_refusal(job_args, words: str) -> str | None:
    """(CRISSA_TALK_REFILL_ONE_ROAD, b31 S19 d.) The brain's own start of a fill job in the SAME user turn in which the talk road has refused a
    rewrite of this template's cleared list (note_refused_rewrite): None when the start may go on, else the refusal text. It goes on when the
    job's own output_name is in the User's words of this turn. In any other turn a start goes on: no words are read, and a new list never takes
    an existing list's name (fresh_fill_args). The road's own start (job_queue.system_start) never comes here."""
    try:
        from . import job_queue, local_docs
        a = job_args if isinstance(job_args, dict) else {}
        raw = str(template_of(a) or "").strip()
        src, err = local_docs.resolve_readable_file(raw) if raw else (None, "x")
        if err or src is None:
            return None
        key = str(src.resolve())
        if key not in getattr(_REWRITE_REFUSED, "keys", ()):
            return None
        board = [j for j in job_queue._all() if j.get("kind") == "helpers" and j.get("state") == "done" and job_queue._template_key(j.get("args") or {}) == key]
        if not board:
            return None
        by_key, _tails = _template_lists(src)
        cleared = [(st, r) for st, r in by_key.values() if cleared_list(r)]
        if not cleared:
            return None
        name = _plain_name(a.get("output_name") or "")
        if name and name in " ".join(re.sub(r"[^a-z0-9]+", " ", str(words or "").lower()).split()):
            return None
        stem, rec = max(cleared, key=lambda x: (_made_at(x[1]), x[0]))          # the newest list by made_at, never the last by file name
        return ("NOT STARTED: the list %s was made by a job from these documents and the check has cleared it. No new fill is started in this turn: "
                "nothing was written and no job was started. That list is kept. A new list is made when the User asks for one. To change a row on the "
                "User's word, call fill_template with only that row's field and its new value; at most %d rows in all may be changed in conversation. %s" % (
                    stem, TALK_EDIT_MAX, _left_say([str(x) for x in ((rec.get("talk_edit") or {}).get("rows") or [])] if isinstance(rec.get("talk_edit"), dict) else [])))
    except Exception:  # noqa: BLE001 - a guard never costs a start it cannot read
        return None


def talk_refill_done(tr: dict) -> None:
    """After the call ran with a talk_refill plan: put the job's start state back, and write what the new record owes the old one (reads and
    calculations the check traces from, the deals, the call's rows by name)."""
    try:
        from . import review_call, template_fill
        template_fill.set_origins(None)
        template_fill.set_readers(None)
        template_fill.set_clause_shown(None)
        template_fill.set_later_effect(None)
        template_fill.set_subject_pairs(None)
        template_fill.set_row_card(None)
        template_fill.set_limit_direction(None)
        template_fill.set_made_by(None)
        template_fill.set_limit_contradicted(None)
        template_fill.set_limit_source(None)
        template_fill.set_talk_edited(None)
        template_fill.set_blank_ok(None)
        template_fill.set_not_read(None, "")
        created_dir = tr.get("created_twin_dir")
        def _drop_created_twin() -> None:
            if created_dir:
                import shutil
                shutil.rmtree(created_dir, ignore_errors=True)
        w = dict(template_fill.WRITTEN)
        if not w.get("name"):
            _drop_created_twin()
            return
        path = Path(str(w["out_dir"])) / str(w["name"])
        new = review_call.load_record(path)
        if new is None:
            _drop_created_twin()
            return
        old = tr.get("rec") or {}
        for key in ("reads", "calcs"):
            seen = {json.dumps(x, sort_keys=True, default=str) for x in new.get(key) or []}
            new[key] = list(new.get(key) or []) + [x for x in old.get(key) or [] if json.dumps(x, sort_keys=True, default=str) not in seen]
        for key in ("deal", "deals"):
            if old.get(key):
                new[key] = old[key]
        if isinstance(old.get("fix_rows"), dict) and not new.get("fix_rows"):          # b31 S19: the fix rounds used stay counted on the edited list (the cap does not start again)
            new["fix_rows"] = dict(old["fix_rows"])
        if old.get("read_as") and not new.get("read_as"):          # b31 S17 c: the listing of the other side's changes goes with the edit
            new["read_as"] = list(old["read_as"])
        tm = tr.get("twin_meta") if isinstance(tr.get("twin_meta"), dict) else None
        if tm:
            for key in ("source_template", "working_copy"):
                if tm.get(key):
                    new[key] = tm[key]
        new["made_by"] = "job"
        new["talk_edit"] = dict(tr["edit"])
        review_call._save_record(path, new)
    except Exception:  # noqa: BLE001
        pass

