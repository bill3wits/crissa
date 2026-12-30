"""A MEMO IS WRITTEN FROM THE LIST IT SUMMARISES (build 31, 24 Dec, CRISSA_FILL_MEMO_FROM_LIST).

The fault (rounds r31b / r31c, 10 of 10 matters' memos; r31m): a job fills an issue list (a table, one row a clause), and the next job
of the same matter fills a memo of lone fields. The memo's fields that restate a row of the list ("liability cap as drafted", the
top issues) were asked afresh from the facts and came out different from the list: another clause, another figure, no quotation.

What this module does, from the structure of the files only (no word list, nothing of any one matter):
  - find_list: the filled list of the SAME deal in the outputs folder: the newest record whose template is a table of rows and whose
    rows cite clause numbers (two rows at least). Not this job's own template; none = the job is untouched.
  - rows_text: each row of that list as it stands (its title and the standard it is read against, then each cell under its column
    name), cut at a row end at MAX_CHARS. The memo's ask carries this text (mode 1); the brain judges which field goes with which row.
  - contradictions: after the memo is filled, a memo field that goes with a row (the field's label and the row's title name the same
    thing: the review's own meaning rule, `review_call.concepts`; a tie pairs nothing) and gives another clause number than the row, or
    figures none of which is in the row, is named. Facts only; it changes nothing.
CRISSA_FILL_MEMO_FROM_LIST: report (default) = the job file says which rows WOULD be shown and the contradictions are looked for; the
ask is unchanged | 1 = the ask carries the list's rows, and the list's own figures and clause numbers are a source for the memo |
0 = nothing here runs (the ask is the text of before, to the character)."""
from __future__ import annotations

import json
import re
from pathlib import Path

ENV = "CRISSA_FILL_MEMO_FROM_LIST"
WORKED_ENV = "CRISSA_MEMO_ROWS_WORKED_OUT"
MAX_CHARS = 12000
MIN_CLAUSE_ROWS = 2
_DOTTED = re.compile(r"(?<![\w.,$])((?:[A-Za-z]\.)?\d+(?:\.\d+)+)(?![\w%]|[.,]\d)")
_CLAUSE_WORD = re.compile(r"\b(?:clauses?|sections?|articles?|paragraphs?)\s+([A-Za-z]?\.?\d+(?:\.\d+)*)", re.I)

HEAD = "THE ISSUE LIST OF THIS MATTER, ALREADY FILLED AND REVIEWED (%s; each row as it stands):"
TAIL = ("A field of this template that restates a row of that list (the same clause, the same term or the same figure) is written from "
        "that row: the clause number, the figure and the quoted words are the row's own, and its finding is carried as it stands. Which "
        "field goes with which row is yours to judge. A field the list does not speak of is written from the facts, as before.")


def mode(env=None) -> str:
    """CRISSA_FILL_MEMO_FROM_LIST: report (default) | 1 | 0."""
    import os
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def worked_out_mode(env=None) -> str:
    """CRISSA_MEMO_ROWS_WORKED_OUT: '0' (ships tonight; the ask is the base's, to the character) | 'report' (the job file says which sums WOULD stand
    under which row; the ask is unchanged) | '1' (the ask shows, under each list row, the list's own calculations that CARRY that row as a recorded key,
    and, in one block after the rows, those that carry none; no title is matched by its words)."""
    import os
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_MEMO_ROWS_WORKED_OUT", "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


WORKED_MAX = 3000       # characters the worked-out lines may add to the memo's ask (they come out of the papers' room under CRISSA_READ_EVERY_PAPER)
OTHER_HEAD = "OTHER FIGURES THE LIST'S CALCULATIONS WORKED OUT (made for no one row):"
WORKED_TAIL = " A line with an arrow in it is one of the list's own calculations: its name, then what it worked out."


def row_ask_text(titles: list) -> str:
    """The sums ask's added text at 1: the printed row titles, and that a calculation may carry the row it is worked out for (a fact of the
    template; it names no answer)."""
    return ("\n\nTHE CHECKLIST'S ROWS: " + "; ".join(titles) + ". A calculation made for one of these rows carries a key \"row\" whose value is that "
            "row's title exactly as printed here; a calculation made for no one row has no \"row\" key.")


_SPLIT = None


def clean_result(res: str) -> str:
    """A calculation's result as the memo's ask shows it, without the calculator's own words: its limit / value lead, the printed standard it
    quotes, the exact figure, the ISO date in brackets and its note on public holidays. What is left is the sentence of figures."""
    import re
    t = " ".join(str(res or "").split())
    t = re.sub(r"\s*\(exact: [^)]*\)", "", t)
    t = re.sub(r"\s*\(\d{4}-\d{2}-\d{2}(?:, [A-Za-z]+)?\)", "", t)
    t = re.sub(r"\s*\(whole calendar months first, then the days left\)", "", t)
    t = re.sub(r"^Result:\s*", "", t)
    t = re.sub(r"\s*Standard as printed: .*$", "", t)
    m = re.match(r"Limit:\s*(.*?)\.\s+Value:\s*(.*?)\.\s+(?=[A-Z0-9])", t)
    if m:                                             # the limit and the figure, in plain words and not as the calculator's two labels
        t = "The limit is %s and the figure is %s; %s" % (m.group(1), m.group(2), t[m.end():])
    parts = re.split(r"(?<=[a-z0-9\)%\"])\.\s+(?=[A-Z0-9])", t)
    keep = [x for x in parts if not re.match(r"(Standard as printed)\b", x) and "not known to this calculation" not in x
            and "public holidays" not in x.lower()]
    t = ". ".join(x.rstrip(".") for x in keep).strip()
    return t + ("." if t and not t.endswith(".") and not t.endswith(")") else "")


def worked_out_lines(found: dict, dropped: dict | None = None) -> tuple:
    """(by_row, other): by_row = {row title: [line]} for a calculation of the list's record that CARRIES the row it was worked out for (the
    sums step recorded it as a key; it must equal a printed title: row_block.exact_row), other = [line] for every calculation with no row
    (older records, a free calculation): they are shown in one block after the rows and tied to no row. A line = '<the calculation's name> ->
    <its result, cleaned>'; a result already shown is not shown again. No title is matched by its words anywhere. Cut to WORKED_MAX characters:
    the block tied to no row goes first (its oldest line first), then the lines of rows from the template's last row upward (each row's oldest first); what went
    is counted into `dropped` ({count, rows: {title: n}, other: n}). A row's own cells are never cut. No judgement of what a line is about."""
    from . import row_block
    titles = [r["title"] for r in found.get("rows") or []]
    by_row: dict = {}
    other: list = []
    seen: set = set()
    for c in (found.get("record") or {}).get("calcs") or []:
        if not isinstance(c, dict):
            continue
        lab, res = " ".join(str(c.get("label") or "").split()), clean_result(row_block._strip_label(" ".join(str(c.get("label") or "").split()), " ".join(str(c.get("result") or "").split())))
        lab = lab[:-len(": limit check")] if lab.lower().endswith(": limit check") else lab
        t = row_block.exact_row(c.get("row"), titles)
        if not lab or not res or (t, res) in seen:
            continue
        seen.add((t, res))
        line = "%s -> %s" % (lab, res)
        (by_row.setdefault(t, []) if t else other).append(line)
    over = sum(len(x) + 3 for v in by_row.values() for x in v) + sum(len(x) + 3 for x in other) - WORKED_MAX
    gone: dict = {}
    n_other = 0
    while over > 0 and other:                         # the block tied to no row goes FIRST, its oldest line first (the lines under a row are kept longest)
        over -= len(other.pop(0)) + 3
        n_other += 1
    for t in reversed(titles):                        # then the rows' lines, from the template's LAST row upward, each row's oldest line first
        while over > 0 and by_row.get(t):
            over -= len(by_row[t].pop(0)) + 3
            gone[t] = gone.get(t, 0) + 1
    by_row = {t: v for t, v in by_row.items() if v}
    if dropped is not None and (gone or n_other):
        dropped.update({"count": sum(gone.values()) + n_other, "rows": gone, "other": n_other})
    return by_row, other


def _beside_error(stage: str, exc) -> None:
    """One log row for a failure inside memo_beside (shape only: the stage and the kind of failure; no path, no file name). Never raises."""
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn({"event": "memo_rows_beside_error", "stage": stage, "kind": type(exc).__name__ if isinstance(exc, BaseException) else str(exc)[:40]})
    except Exception:  # noqa: BLE001
        pass


def memo_beside(template: str, roots=None) -> bool:
    """True when the job's own folder holds a second fillable template that has a lone field (one that is not a table row's cell): a memo is made
    from this list, the pair memo_rows.for_job finds from the other side. Data only: each other .docx / .xlsx beside the template is asked
    for its placeholders (inspect only); a file with none is no template. No name or word test. The template path is resolved the way the fill
    resolves it (local_docs.resolve_readable_file with the job's roots: a path relative to a documents folder is found there); a failure
    there is a log row (memo_rows_beside_error), not a silent False. No template beside is an answer, not a failure."""
    try:
        from . import job_chain, local_docs
        me, err = local_docs.resolve_readable_file(str(template), roots=roots)
        if me is None:
            _beside_error("template", "not_found" if str(err).startswith("File not found") else "refused")
            return False
        for p in sorted(me.parent.iterdir()):
            if p == me or p.suffix.lower() not in (".docx", ".xlsx") or not p.is_file():
                continue
            try:
                f = job_chain._placeholders(str(p), roots)
                tabs = set(job_chain.table_fields(str(p), roots))
            except job_chain.ChainStop:
                continue                                   # a paper with no placeholders is no template
            except Exception as exc:  # noqa: BLE001
                _beside_error("sibling", exc)
                continue
            if any(x not in tabs for x in f):
                return True
    except Exception as exc:  # noqa: BLE001
        _beside_error("folder", exc)
    return False


def clause_refs(text: str) -> list:
    """The clause numbers a text names: a dotted number ('7.4', 'B.2') or a bare number after the word clause / section / article."""
    t = str(text or "")
    out = []
    for m in _DOTTED.finditer(t):
        out.append(m.group(1).lower())
    for m in _CLAUSE_WORD.finditer(t):
        out.append(m.group(1).lower().strip("."))
    seen: list = []
    for x in out:
        if x and x not in seen:
            seen.append(x)
    return seen


def _clean(v) -> str:
    from . import review_stamp
    s = str(v if v is not None else "")
    try:
        if review_stamp.marks_on():
            s = review_stamp.strip_star(s)[0]
    except Exception:  # noqa: BLE001
        pass
    return " ".join(s.split())


def _rows_of(record: dict, roots=None) -> list:
    """The record's table rows: [{title, printed, cells: [(column name, value)]}] (the template's own rows; cells with no value left out)."""
    from . import job_chain, review_call
    vals = {str(f.get("name")): _clean(f.get("value")) for f in record.get("fields") or []}
    tpl = str(record.get("template_path") or record.get("template") or "")
    rows = review_call.template_rows(tpl, list(vals), roots)
    if not rows:
        return []
    lab = job_chain.field_labels(tpl, roots)
    out = []
    for r in rows:
        cells = []
        for _col, name in r["fields"]:
            col = (lab.get(name) or name).rsplit(": ", 1)[-1].strip()
            cells.append((col, vals.get(name, ""), name))
        printed = [p for p in r.get("printed") or [] if p and p != r.get("title")]
        out.append({"title": r.get("title") or "", "printed": printed, "cells": cells})
    return out


def find_list(deal_keys, template: str, roots=None, out_dir=None):
    """The filled list this job's memo goes with: {file, record, rows, status, reviews} or None. The newest record of the outputs folder
    that belongs to one of this job's deals, is not this template's own, and is a table of rows of which MIN_CLAUSE_ROWS cite a clause."""
    try:
        from . import template_fill
        base = Path(out_dir) if out_dir else template_fill.output_dir()
        want = set(str(k) for k in deal_keys or [])
        if not want or not base.is_dir():
            return None
        best = None
        for p in base.glob("*.review.json"):
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(rec, dict) or not rec.get("fields"):
                continue
            deals = set(str(x) for x in (rec.get("deals") or ([rec["deal"]] if rec.get("deal") else [])))
            if not (deals & want):
                continue
            tpl = str(rec.get("template_path") or rec.get("template") or "")
            if tpl and str(template) and Path(tpl).name == Path(str(template)).name:
                continue
            made = float(rec.get("made_at") or 0)
            if best is not None and made <= best[0]:
                continue
            rows = _rows_of(rec, roots)
            n = sum(1 for r in rows if any(clause_refs(v) or re.fullmatch(r"\d+(?:\.\d+)*", v) for _c, v, _n in r["cells"]))
            if n < MIN_CLAUSE_ROWS:
                continue
            best = (made, {"file": str(rec.get("output") or p.name), "record": rec, "rows": rows,
                           "status": str(rec.get("status") or "").split(" (")[0], "reviews": int(rec.get("reviews") or 0)})
        return best[1] if best else None
    except Exception:  # noqa: BLE001
        return None


def rows_text(found: dict, max_chars: int = MAX_CHARS) -> str:
    """The list's rows as the memo's ask shows them. Cells that read Not stated are named once per row, never copied as findings."""
    from .job_chain import NOT_STATED
    head = HEAD % ("%s, %s%s" % (found["file"], found["status"] or "draft",
                                 (", reviewed %d time%s" % (found["reviews"], "" if found["reviews"] == 1 else "s")) if found["reviews"] else ""))
    worked, other = worked_out_lines(found) if worked_out_mode() == "1" else (None, [])
    if worked is not None:                                  # the worked-out lines are added room, never taken from the rows the base shows
        max_chars += sum(len(ln) + 3 for v in worked.values() for ln in v) + sum(len(x) + 3 for x in other) + len(OTHER_HEAD) + len(WORKED_TAIL) + 2
    lines = [head]
    used = len(head)
    cut = False
    for i, r in enumerate(found["rows"], 1):
        std = ("; ".join(r["printed"]))[:300]
        blk = ["ROW %d: %s%s" % (i, r["title"], (" (the standard: %s)" % std) if std else "")]
        none = []
        for col, v, _n in r["cells"]:
            if not v:
                continue
            if v.lower() == NOT_STATED.lower():
                none.append(col)
            else:
                blk.append("  %s: %s" % (col, v))
        if none:
            blk.append("  Not stated: %s" % ", ".join(none))
        if worked is not None:
            blk += ["  %s" % ln for ln in worked.get(r["title"], [])]
        t = "\n".join(blk)
        if used + len(t) + 1 > max_chars:
            cut = True
            break
        lines.append(t)
        used += len(t) + 1
    if cut:
        lines.append("[cut: the further rows are not shown]")
    if other:
        lines.append(OTHER_HEAD)
        lines += ["  %s" % ln for ln in other]
    extra = WORKED_TAIL if worked is not None and (any(worked.values()) or other) else ""
    return "\n".join(lines) + "\n\n" + TAIL + extra


def source_text(found: dict) -> str:
    """The list's own cell text (what a memo figure or clause number copied from a row is traced to)."""
    return "\n".join("%s %s" % (r["title"], " ".join(v for _c, v, _n in r["cells"])) for r in found["rows"])


def _pair(label: str, rows: list):
    """(the one row whose title names the same thing as the field's label, whole): the review's meaning rule; the shared meanings are at
    least half of the smaller side; a tie or none = (None, False). whole = every meaning of the row's title is in the field's label (the
    field is that row's thing, with qualifiers of its own at most)."""
    from . import review_call
    want = review_call.concepts(label)
    if not want:
        return None, False
    scored = []
    for r in rows:
        c = review_call.concepts(r["title"])
        if not c:
            continue
        sh = want & c
        if sh and len(sh) * 2 >= min(len(want), len(c)):
            scored.append((len(sh) / float(len(want | c)), r, c <= want))
    scored.sort(key=lambda x: -x[0])
    if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None, False
    return scored[0][1], scored[0][2]


def _made_of(mf: list, rf: list) -> bool:
    """A figure of the row is the sum or the difference of two of the memo's own figures (a shortfall of 162,000 beside a cap of 54,000
    and one of 216,000): the row states the same facts in another form, which is not a contradiction."""
    vals = [abs(x[0]) for x in mf]
    for i, a in enumerate(vals):
        for b in vals[i + 1:]:
            for t in (a + b, abs(a - b)):
                if any(abs(t - abs(r[0])) <= 0.005 * max(1.0, t) for r in rf):
                    return True
    return False


def _related(a: str, b: str) -> bool:
    return a == b or a.startswith(b + ".") or b.startswith(a + ".")


def contradictions(values: dict, labels: dict, lone: list, found: dict) -> list:
    """[{field, row, kind: 'clause' | 'figure', memo: [...], list: [...]}]: a lone field of the memo that goes with a row of the list (by
    title, see _pair) and names clause numbers none of which is the row's (or one it contains), or figures none of which is in the row.
    Facts only; a field that names no clause and no figure is not looked at."""
    from . import job_chain, review_call
    out = []
    for f in lone:
        v = _clean(values.get(f))
        if not v or v.lower() == job_chain.NOT_STATED.lower():
            continue
        row, whole = _pair("%s %s" % (labels.get(f) or "", re.sub(r"[_.]+", " ", f)), found["rows"])
        if row is None:
            continue
        cells = " ".join(c[1] for c in row["cells"])
        mc, rc = clause_refs(v), clause_refs(cells)
        if mc and rc and not any(_related(a, b) for a in mc for b in rc):
            out.append({"field": f, "row": row["title"], "kind": "clause", "memo": mc, "list": rc})
            continue
        if not whole:                         # a figure is compared only where the field is the row's own thing: 'current base rent' (a month) is not 'base rent and yearly increase' (a year)
            continue
        dotted = set(mc) | set(rc)
        mf = [(x, y, z) for x, y, z in job_chain._sig_numbers(v) if z.lower().strip(".") not in dotted]
        rf = [(x, y, z) for x, y, z in job_chain._sig_numbers(cells + " " + " ".join(row["printed"])) if z.lower().strip(".") not in dotted]
        if mf and rf and not any(review_call._match(a[0], a[1], a[2], b[0], b[1], b[2]) for a in mf for b in rf) and not _made_of(mf, rf):
            out.append({"field": f, "row": row["title"], "kind": "figure", "memo": [x[2] for x in mf][:4], "list": [x[2] for x in rf][:6]})
    return out


def for_job(args, template: str, roots, fields: list):
    """(the list this job's memo goes with, the memo's lone fields) or (None, []): not a compare job, the template has a lone field (one
    that is not a table row's cell), and the matter has a filled list (find_list). CRISSA_FILL_MEMO_FROM_LIST=0: always (None, [])."""
    if mode() == "0":
        return None, []
    try:
        from . import job_chain
        if job_chain.is_compare(args):
            return None, []
        tabs = job_chain.table_fields(template, roots)
        lone = [f for f in fields if f not in tabs]
        if not lone:
            return None, []
        found = find_list(job_chain._deal_keys(args), template, roots)
        return (found, lone) if found else (None, [])
    except Exception:  # noqa: BLE001
        return None, []


def note(d: dict, found: dict, lone: list, values: dict, labels: dict) -> None:
    """What the job file keeps (memo_list, memo_vs_list): which list, how many rows, what was shown, and the contradictions found."""
    try:
        shown = mode() == "1"
        d["memo_list"] = {"file": found["file"], "rows": len(found["rows"]), "shown": shown, "ask_chars": len(rows_text(found)), "lone_fields": len(lone)}
        d["memo_vs_list"] = contradictions(values, labels, lone, found)
        if worked_out_mode() != "0":
            dr: dict = {}
            wl, wo = worked_out_lines(found, dr)
            d["memo_list"]["worked_out"] = {"shown": worked_out_mode() == "1", "rows": {t: len(v) for t, v in wl.items()}, "other": len(wo),
                                            "lines": sum(len(v) for v in wl.values()) + len(wo)}
            if dr:
                d["memo_list"]["worked_out"]["dropped"] = dr
    except Exception:  # noqa: BLE001
        pass
