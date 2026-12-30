"""THE KIT SHOWS THE DELIVERABLE (build 31, 12-27; switch CRISSA_DELIVERABLE_SHOWN = 0 | report | 1, ships report).

His words (12-27): the display is the assistant's tool for the screen; a spoken answer is a summary of what the screen holds.
A fill, fix or review job that has finished a sheet or a memo puts a SKELETON of it on the display, by code, from the written file and its
review record: the file's name, DRAFT or CHECKED, the counts (rows, flagged, starred, papers not read), then the rows as a compact table,
the flagged rows first. No brain call decides it; no word list reads a row. The brain is told ONE fact (note()) while the skeleton is up,
so a reply need not recite the rows.

THE EXISTING GATE, NEVER WIDENED: the skeleton is posted only when the display tool is on, the asker is the identified User, the Office
pause (privacy_calls.gate) lets it by, the tool pack's gate (tool_gate_call.decide_call) lets it by, and, because the rows are the User's
own document, the secure-room check lets it by. Not permitted = nothing is shown and nothing is said about it (one log row says why).
WHAT IT MAY REPLACE: nothing on the screen, its own earlier skeleton (the title carries TITLE_PREFIX, and the title is remembered), or the
job's own work page ('Work on screen', the page a job leaves up when it ends). Any other card (a document the person opened, a reading,
the board, a page) is never replaced; a screen that cannot be read is treated as taken.

SIZE: at most MAX_ROWS rows are shown (flagged first, then starred, then the sheet's own order), a label is cut at MAX_LABEL, a value at
MAX_VALUE (a long finding shows its head and its last sentence), and the whole text is held to MAX_CHARS; the rest is counted: '72 more
rows are in the file'. A 102-row sheet is therefore a screen of 30 rows and a count.

report (shipped): nothing is shown and nothing changes; one log row ('deliverable_shown_would') says what would be shown, whether the
gate would have let it, and the done line's length. Office mode: the log rows keep shape (counts, sizes), never a file name or a row.
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SWITCH_ENV = "CRISSA_DELIVERABLE_SHOWN"
TITLE_PREFIX = "Deliverable: "
WORK_PAGE_TITLE = "Work on screen"
MAX_ROWS = 30
MAX_LABEL = 40
MAX_VALUE = 110
MAX_CHARS = 5200
HEAD_CHARS = 48
TAIL_CHARS = 64
MAX_REASONS = 3                                  # lines of "Held because:" (then "N more")
PENDING_MAX_S = 900.0                            # a skeleton kept ready for the User's next recognised turn is kept this long (15 minutes), then dropped
RESHOW_BLOCK_S = 300.0                           # a work page the User asked to see again in the last 5 minutes is never covered
NOBODY = "nobody checked in the room"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

_STATE: dict = {"title": "", "sk": None, "t": 0.0, "log": None, "get_screen": None, "post": None, "url": "",
                "found": None, "job": None, "sig": None, "would": None, "pending": None}
_LOCK = threading.Lock()
_SHOW_LOCK = threading.Lock()                    # the screen is read and the skeleton posted as one step (two jobs ending together)


# ---------------------------------------------------------------- the switches
def mode(env=None) -> str:
    """'0' | 'report' | '1'. Ships report; an empty or unknown value reads as report (never as acting)."""
    e = os.environ if env is None else env
    v = str(e.get(SWITCH_ENV, "report")).strip().lower()
    if v in ("0", "off", "false", "no"):
        return "0"
    return "1" if v in ("1", "on", "true", "yes") else "report"


# THE BRAIN-FACING TEXT (exact; the foreman rehearses it on both brains before the switch acts).
NOTE_FMT = ("The kit has put the deliverable on the display: \"%s\" (%s, %s; %s; %d of %d rows shown). "
            "Its rows are on the screen in front of the person now.")


def _note_line(sk: dict) -> str:
    """The one fact for the brain (facts only: which file, what it is, how many rows are shown and how many held; nothing about how to answer)."""
    return NOTE_FMT % (sk["name"], sk["kind"], sk["status"], _counts_line(sk), len(sk["rows"]), sk["n_rows"])


# ---------------------------------------------------------------- reading the written file
def _split_row(line: str) -> list:
    cells = re.split(r"(?<!\\)\|", line.strip())
    if cells and cells[0].strip() == "":
        cells = cells[1:]
    if cells and cells[-1].strip() == "":
        cells = cells[:-1]
    return [c.replace("\\|", "|").strip() for c in cells]


def _first_sheet_rows(path: Path) -> list:
    """The first sheet's rows as lists of cell text (the file's own reader; one source). [] when it cannot be read."""
    from . import local_docs
    text, _meta = local_docs.read_xlsx(Path(path))
    rows, seen = [], False
    for ln in str(text or "").splitlines():
        if ln.startswith("## Sheet:"):
            if seen:
                break
            seen = True
            continue
        if not ln.startswith("|") or re.match(r"^\|\s*(?:---\s*\|\s*)+$", ln.strip()):
            continue
        rows.append(_split_row(ln))
    return rows


def _norm(t) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(t or "").lower())


def _clip(t: str, n: int) -> str:
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[: max(1, n - 1)].rstrip() + "…"


def _long_value(t: str) -> str:
    """A cell: whole when short; a long finding shows its head and its LAST sentence (a conclusion comes last in prose)."""
    t = " ".join(str(t or "").split())
    if len(t) <= MAX_VALUE:
        return t
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", t) if p.strip()]
    tail = parts[-1] if len(parts) > 1 else ""
    if not tail:
        return _clip(t, MAX_VALUE)
    return _clip(t, HEAD_CHARS).rstrip("…").rstrip() + " … " + _clip(tail, TAIL_CHARS)


def _is_counter(col: list) -> bool:
    vals = [c for c in col if str(c).strip()]
    return bool(vals) and sum(1 for c in vals if re.fullmatch(r"\d{1,3}", str(c).strip())) >= max(1, int(len(vals) * 0.8))


def _nice(cell: str, fields: list) -> str:
    """The value as the fill wrote it: when a cell holds the same figure or words as a record field, the record's own text ("$461,049.04",
    "5.76%") in place of the reader's raw cell (461049.04, 0.057583). A figure matches on its digits, or on a percent within 0.2 %."""
    k = _norm(cell)
    if not k:
        return str(cell)
    for f in fields:
        if _norm(f.get("value")) == k:
            return str(f.get("value"))
    try:
        x = float(str(cell).replace(",", "").replace("$", "").strip())
    except ValueError:
        return str(cell)
    for f in fields:
        v = str(f.get("value") or "").strip()
        m = re.fullmatch(r"\$?(-?[\d,]*\.?\d+)\s*(%|x)?", v)
        if not m:
            continue
        y = float(m.group(1).replace(",", ""))
        y = y / 100.0 if m.group(2) == "%" else y
        if y and abs(x - y) <= 0.002 * abs(y):
            return v
    return str(cell)


def _value_column(rest: list, cols: list, rec: dict) -> int | None:
    """The value column, from the file's structure and the fill record (no header word): the column whose cells are most often the VALUE of a
    record field (the cells the fill wrote). A field that has a companion ('x' and 'x_note') is the value field of the pair, and where such
    pairs exist only they count, so a column of notes (which the record also holds as fields) does not win on length or on count. None = no
    record to read it from (the caller then takes the widest)."""
    fields = [f for f in rec.get("fields") or [] if isinstance(f, dict) and _norm(f.get("value"))]
    if not fields or not rest or not cols:
        return None
    names = {str(f.get("name") or "") for f in fields}
    base = {n for n in names if n and any(m != n and m.startswith(n + "_") for m in names)}

    def score(c: int, only_base: bool) -> int:
        n = 0                                                                   # cells that are the value of a record field (a repeated word counts per row)
        for cell in cols[c]:
            k = _norm(cell)
            if k and any(_norm(f.get("value")) == k and (not only_base or f.get("name") in base) for f in fields):
                n += 1
        return n
    sc = [score(c, bool(base)) for c in rest]
    if not max(sc) and base:
        sc = [score(c, False) for c in rest]
    if not max(sc):
        return None
    tied = [c for c, x in zip(rest, sc) if x == max(sc)]
    return max(tied, key=lambda c: sum(len(str(x)) for x in cols[c]))            # equal counts (one column per kind of field): the widest, which carries the call


def _sheet_rows(path: Path, rec: dict | None = None) -> tuple:
    """(rows, header_seen) for a sheet: [{label, value, text}] from the sheet's own structure (the header row, a counter column skipped,
    the label = the first text column, the value = the column the fill record's values sit in; the widest text column only when there is no
    record). Note rows (a first cell opening with '*') and a foot of note lines are not rows."""
    rec = rec if isinstance(rec, dict) else {}
    raw = [r for r in _first_sheet_rows(path) if any(str(c).strip() for c in r)]
    if not raw:
        return [], False
    ncol = max(len(r) for r in raw)
    raw = [r + [""] * (ncol - len(r)) for r in raw]
    hi = next((i for i, r in enumerate(raw) if sum(1 for c in r if str(c).strip()) >= max(2, (ncol + 1) // 2)), 0)
    body = [r for r in raw[hi + 1:] if not str(r[0]).strip().startswith("*")]
    while ncol > 2 and body and sum(1 for c in body[-1] if str(c).strip()) <= 1:      # a foot of one-cell lines is the sheet's notes
        body.pop()
    cols = list(zip(*body)) if body else []
    start = 1 if cols and _is_counter(list(cols[0])) and ncol > 2 else 0
    label_c = start
    rest = list(range(label_c + 1, ncol))
    if not rest:
        value_c = label_c
    else:
        value_c = _value_column(rest, cols, rec)
        if value_c is None:
            value_c = max(rest, key=lambda c: sum(len(str(x)) for x in cols[c]) if cols else 0)
    fields = [f for f in rec.get("fields") or [] if isinstance(f, dict)]
    rows = []
    for r in body:
        lab = str(r[label_c]).strip()
        val = str(r[value_c]).strip() if value_c != label_c else ""
        if not lab and not val:
            continue
        rows.append({"label": lab, "value": _nice(val, fields) if val else "", "text": " ".join(str(c) for c in r), "cells": [str(c) for c in r]})
    if value_c != label_c:                          # a block of two or more rows with no value at the foot is the sheet's notes, not rows
        k = len(rows)
        while k > 0 and not rows[k - 1]["value"]:
            k -= 1
        if len(rows) - k >= 2:
            rows = rows[:k]
    return rows, True


def _para_text(p: ET.Element) -> str:
    return "".join((t.text or "") for t in p.iter(_W + "t")).strip()


def _para_bold(p: ET.Element) -> bool:
    runs = [r for r in p.iter(_W + "r") if any((t.text or "").strip() for t in r.iter(_W + "t"))]
    if not runs:
        return False
    for r in runs:
        b = r.find("./%srPr/%sb" % (_W, _W))
        if b is None or str(b.get(_W + "val") or "1").lower() in ("0", "false"):
            return False
    return True


def _para_heading(p: ET.Element) -> bool:
    st = p.find("./%spPr/%spStyle" % (_W, _W))
    s = str(st.get(_W + "val") or "") if st is not None else ""
    return s.lower().startswith(("heading", "title")) or _para_bold(p)


def _is_stamp_line(t: str) -> bool:
    """The deliverable's own stamp line at the top of a memo (DRAFT, or CHECKED / APPROVED with its date): not a heading."""
    from . import review_stamp
    return t.startswith(review_stamp.DRAFT_TEXT) or bool(re.match(r"^(?:CHECKED|APPROVED)\b.*\d{4}-\d{2}-\d{2}", t))


def _memo_rows(path: Path) -> tuple:
    """(title, rows) of a memo from its own structure: a heading is a paragraph in a heading style or all bold; a paragraph ending in ':'
    followed by a paragraph is a label and its value; a section with no such pair is one row (the heading and its first sentence)."""
    from . import local_docs
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(local_docs.read_zip_member_capped(zf, "word/document.xml"))
    body = root.find(_W + "body")
    paras = []
    for b in (local_docs._docx_body_blocks(body) if body is not None else []):
        if b.tag == _W + "p":
            t = _para_text(b)
            if t:
                paras.append((t, _para_heading(b)))
        elif b.tag == _W + "tbl":
            for ln in local_docs._docx_table_lines(b):
                cells = _split_row(ln)
                if len(cells) >= 2 and not set("".join(cells)) <= set("- "):
                    paras.append(("\x00" + cells[0] + "\x00" + cells[1], False))
    title, rows, sec, pairs, i = "", [], "", 0, 0
    first_para = ""
    sec_first = ""

    def close():
        if sec and not pairs and sec_first:
            rows.append({"label": sec, "value": sec_first, "text": sec + " " + sec_first, "cells": [sec_first]})
    while i < len(paras):
        t, head = paras[i]
        i += 1
        if t.startswith("\x00"):
            _x, a, b2 = t.split("\x00", 2)
            rows.append({"label": a, "value": b2, "text": a + " " + b2, "cells": [b2]})
            pairs += 1
            continue
        if head:
            if _is_stamp_line(t):
                continue
            if not title and not sec:
                title = t
                continue
            close()
            sec, pairs, sec_first = t, 0, ""
            if re.match(r"^notes?$", t.strip(), re.I):
                sec = ""
            continue
        if not sec:
            first_para = first_para or t
            continue
        if t.startswith("*"):
            continue
        if t.endswith(":") and i < len(paras) and not paras[i][1] and not paras[i][0].startswith("\x00"):
            val = paras[i][0]
            i += 1
            rows.append({"label": t[:-1], "value": val, "text": t + " " + val, "cells": [val]})
            pairs += 1
            continue
        if not sec_first:
            sec_first = t
    close()
    return title, rows


# ---------------------------------------------------------------- the skeleton
def _readable(name: str) -> str:
    return " ".join(str(name or "").replace("_", " ").split())


def _reasons(rec: dict) -> list:
    """The check's flags that are about a field (the NOT READ flag is about papers: it is counted apart)."""
    out = []
    for f in rec.get("last_reasons") or []:
        if isinstance(f, dict) and str(f.get("kind") or "").upper() != "NOT READ":
            out.append(f)
    if not out:
        for f in rec.get("last_flags") or []:
            if isinstance(f, dict) and str(f.get("kind") or "").upper() != "NOT READ":
                out.append(f)
    return out


def _papers_not_read(rec: dict, not_read) -> list:
    """The papers not read: the job's own list when it has one, else the check's NOT READ flag."""
    names = [str((x or {}).get("name") or "") for x in (not_read or []) if isinstance(x, dict)]
    if [n for n in names if n]:
        return [n for n in names if n]
    for f in rec.get("last_flags") or []:
        s = str(f if not isinstance(f, dict) else (f.get("says") or ""))
        if s.upper().startswith("NOT READ") or (isinstance(f, dict) and str(f.get("kind") or "").upper() == "NOT READ"):
            tail = s.rsplit(":", 1)[-1] if ":" in s else ""
            nr = [x.strip() for x in tail.split(",") if x.strip()]
            if not nr:
                m = re.search(r"(\d+)\s+papers?", s)
                nr = ["?"] * (int(m.group(1)) if m else 1)
            return nr
    return []


def _field_of(rec: dict, name: str) -> dict:
    fs = [f for f in rec.get("fields") or [] if isinstance(f, dict)]
    for f in fs:
        if str(f.get("name") or "") == name:
            return f
    tok = str(name or "").split()[0] if str(name or "").split() else ""        # a flag may name its field first in a sentence
    for f in fs:
        if tok and str(f.get("name") or "") == tok:
            return f
    return {}


def _row_for(rows: list, value: str, taken: set) -> int | None:
    """The row a flagged or starred value sits in: a row with that value as a cell first, then (a value of six or more characters) a row
    that holds it. A row is marked once."""
    v = _norm(value)
    if not v:
        return None
    for i, r in enumerate(rows):
        if i not in taken and v in {_norm(c) for c in (r.get("cells") or [r["value"]])}:
            return i
    if len(v) >= 6:
        for i, r in enumerate(rows):
            if i not in taken and v in _norm(r["text"]):
                return i
    return None


def _status_words(name: str, rec: dict, n_held: int, running: bool) -> str:
    from . import review_stamp
    tag = review_stamp.tag_of(name)
    if tag == "CHECKED":
        n = rec.get("traced")
        return "CHECKED, %s figure%s traced" % (n, "" if n == 1 else "s") if isinstance(n, int) else "CHECKED"
    if tag == "APPROVED":
        return "APPROVED"
    if running:
        return "DRAFT, the check has not finished"
    from . import open_loop_check                        # b31 12-29: a list the open loop wrote states its own check
    st = open_loop_check.state(rec)
    if st and st[0] != "not run":
        return {"open": "DRAFT, %d row%s open after the check: %s" % (len(st[2]), "" if len(st[2]) == 1 else "s", open_loop_check.rows_say(st[2])),
                "failed": "DRAFT, the check could not be made", "checked": "DRAFT, a checked copy was made",
                "draft": "DRAFT, not cleared by the check", "running": "DRAFT, the check has not finished"}[st[0]]
    if not int(rec.get("reviews") or 0):
        return "DRAFT, not yet checked"
    return "DRAFT, held by the check with %d flag%s" % (n_held, "" if n_held == 1 else "s") if n_held else "DRAFT, held by the check"


def skeleton(path, record: dict | None = None, not_read=None, running: bool = False) -> dict | None:
    """The skeleton of one written file: {name, kind, status, n_rows, n_flagged (rows marked), n_held (the check's flags), held (their
    reasons in plain words), n_starred, n_not_read, rows (shown), more, title} or None. Pure: nothing is shown."""
    p = Path(path)
    rec = record if isinstance(record, dict) else {}
    ext = p.suffix.lower()
    try:
        if ext in (".xlsx", ".xlsm"):
            rows, _h = _sheet_rows(p, rec)
            kind, doc_title = "sheet", ""
        elif ext == ".docx":
            doc_title, rows = _memo_rows(p)
            kind = "memo"
        else:
            return None
    except Exception:  # noqa: BLE001 - a file that cannot be read is not shown
        return None
    if not rows:
        return None
    nr = _papers_not_read(rec, not_read)
    reasons = _reasons(rec)
    taken: set = set()
    held = []
    for f in reasons:
        fld = _field_of(rec, str(f.get("field") or ""))
        val = str(f.get("value") or "") or str(fld.get("value") or "")
        i = _row_for(rows, val, taken)
        if i is not None:
            taken.add(i)
            rows[i]["flag"] = True
        label = rows[i]["label"] if i is not None else _readable(fld.get("name") or str(f.get("field") or ""))
        why = str(f.get("fix") or "").strip() or ("%s: %s" % (label, str(f.get("says") or "").strip()))
        held.append(_clip(" ".join(why.split()).replace("_", " "), 200))
    starred_taken: set = set(taken)
    for f in rec.get("fields") or []:
        if isinstance(f, dict) and f.get("starred") and f.get("mark") and _norm(f.get("value")):
            i = _row_for(rows, f["value"], starred_taken)
            if i is not None:
                starred_taken.add(i)
                if i not in taken:
                    rows[i]["star"] = True
    for r in rows:
        r["flag"] = bool(r.get("flag"))
        r["star"] = bool(r.get("star")) and not r["flag"]
        r["label"] = _clip(r["label"], MAX_LABEL)
        r["value"] = _long_value(r["value"]) if r["value"] else "-"
    n_flag = sum(1 for r in rows if r["flag"])
    n_star = sum(1 for r in rows if r["star"])
    order = [r for r in rows if r["flag"]] + [r for r in rows if r["star"]] + [r for r in rows if not (r["flag"] or r["star"])]
    shown = order[:MAX_ROWS]
    sk = {"name": p.name, "kind": kind, "doc_title": _clip(doc_title, 80), "status": _status_words(p.name, rec, len(reasons), running),
          "n_rows": len(rows), "n_flagged": n_flag, "n_held": len(reasons), "held": held, "n_starred": n_star, "n_not_read": len(nr),
          "rows": [{k: r[k] for k in ("label", "value", "flag", "star")} for r in shown], "more": max(0, len(rows) - len(shown))}
    sk["title"] = TITLE_PREFIX + p.name
    return sk


def _counts_line(sk: dict) -> str:
    bits = ["%d row%s" % (sk["n_rows"], "" if sk["n_rows"] == 1 else "s")]
    if sk["n_flagged"]:
        bits.append("%d flagged, shown first" % sk["n_flagged"])
    if sk["n_starred"]:
        bits.append("%d starred (worked out or not stated)" % sk["n_starred"])
    bits.append("%d paper%s not read" % (sk["n_not_read"], "" if sk["n_not_read"] == 1 else "s"))
    return "; ".join(bits)


def _held_lines(sk: dict) -> list:
    h = list(sk.get("held") or [])
    if not h:
        return []
    out = ["Held because:"] + ["- " + x for x in h[:MAX_REASONS]]
    if len(h) > MAX_REASONS:
        out.append("- %d more" % (len(h) - MAX_REASONS))
    return out


def _fit_rows(sk: dict, build) -> tuple:
    """(rows, more): the rows that fit the size bound with everything else of the text (the count line stays; rows are cut, not the tail)."""
    rows, more = list(sk["rows"]), sk["more"]
    while rows and len(build(rows, more)) > MAX_CHARS:
        rows.pop()
        more += 1
    return rows, more


def _text(sk: dict, rows: list, more: int) -> str:
    out = ["%s" % sk["name"], "Status: %s" % sk["status"], "Rows: %s" % _counts_line(sk)] + _held_lines(sk) + [""]
    for r in rows:
        mark = "[!] " if r["flag"] else ("[*] " if r["star"] else "    ")
        out.append("%s%s: %s" % (mark, r["label"], r["value"]))
    if more:
        out += ["", "%d more row%s %s in the file, in the sheet's own order." % (more, "" if more == 1 else "s", "is" if more == 1 else "are")]
    return "\n".join(out)


def render_text(sk: dict) -> str:
    """The skeleton as plain lines (the document card). Held to MAX_CHARS by cutting rows, never the tail."""
    rows, more = _fit_rows(sk, lambda r, m: _text(sk, r, m))
    return _text(sk, rows, more)


def _html_body(sk: dict, rows: list, more: int) -> str:
    e = _html.escape
    body = ["<h2>%s</h2>" % e(sk["name"]), "<p>%s</p>" % e("Status: %s. Rows: %s." % (sk["status"], _counts_line(sk)))]
    hl = _held_lines(sk)
    if hl:
        body.append("<p>%s</p><ul>%s</ul>" % (e(hl[0]), "".join("<li>%s</li>" % e(x[2:]) for x in hl[1:])))
    body.append("<table><thead><tr><th></th><th>Row</th><th>Value or call</th></tr></thead><tbody>")
    for r in rows:
        body.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % ("!" if r["flag"] else ("*" if r["star"] else ""), e(r["label"]), e(r["value"])))
    body.append("</tbody></table>")
    if more:
        body.append("<p>%s</p>" % e("%d more row%s in the file, in the sheet's own order." % (more, "" if more == 1 else "s")))
    return "".join(body)


def render_html(sk: dict) -> str:
    """The skeleton as one small table (the artifact card). The page names the file by its exact name, so the page stamp's bar is the
    record's (red DRAFT, grey CHECKED), not this text's."""
    rows, more = _fit_rows(sk, lambda r, m: _html_body(sk, r, m))
    return _html_body(sk, rows, more)
# ---------------------------------------------------------------- finding the file of a job
def _newest_file(out_dir: Path, name: str) -> str:
    """The copy of this deliverable to show: its CHECKED (or APPROVED) copy when one was written, else the DRAFT."""
    from . import review_stamp
    base = re.sub(r"-(DRAFT|CHECKED|APPROVED)(?=\.[^.]+$)", "", name)
    for tag in ("APPROVED", "CHECKED"):
        n = review_stamp.tag_name(base, tag)
        if (out_dir / n).is_file():
            return n
    return name if (out_dir / name).is_file() else ""


def _sig(out_dir: Path, name: str):
    """What the shown skeleton was built from: the copy chosen, and the times of that file and of its record. None = no file now."""
    use = _newest_file(Path(out_dir), name)
    if not use:
        return None

    def mt(p: Path) -> int:
        try:
            return p.stat().st_mtime_ns
        except OSError:
            return 0
    return (use, mt(Path(out_dir) / use), mt(Path(out_dir) / (Path(use).stem + ".review.json")))


def find_for_job(job: dict) -> dict | None:
    """{path, record, out_dir, name, sig, running, others}: the newest deliverable this job made (judge: the file it checked; helpers: the
    newest record of the job's deals made after the job was filed). None = none."""
    from . import job_facts
    kind = str(job.get("kind") or "")
    a = job.get("args") or {}
    recs: list = []
    if kind == "judge":
        out_dir, name = Path(str(a.get("out_dir") or "")), str(a.get("name") or "")
    elif kind == "helpers" and (a.get("template") or a.get("compare")):
        from . import job_chain
        out_dir = job_facts._outputs_dir()
        if not out_dir:
            return None
        recs = [r for r in job_facts._records(job_chain._deal_keys(a), time.time())
                if float(r.get("made_at") or 0) >= float(job.get("created") or 0) - 2.0]
        if not recs:
            return None
        recs.sort(key=lambda r: float(r.get("made_at") or 0))
        name = str(recs[-1].get("output") or "")
    else:
        return None
    if not name or not Path(out_dir).is_dir():
        return None
    out_dir = Path(out_dir)
    use = _newest_file(out_dir, name)
    if not use:
        return None
    rec = {}
    for cand in (use, name):
        try:
            rec = json.loads((out_dir / (Path(cand).stem + ".review.json")).read_text(encoding="utf-8"))
            if isinstance(rec, dict):
                break
        except (OSError, ValueError):
            rec = {}
    running = False
    try:
        running = name in job_facts._running_checks()
    except Exception:  # noqa: BLE001
        pass
    return {"path": out_dir / use, "record": rec if isinstance(rec, dict) else {}, "out_dir": out_dir, "name": name,
            "sig": _sig(out_dir, name), "running": running, "others": max(0, len(recs) - 1)}


# ---------------------------------------------------------------- the gate, the screen, the show
def _office() -> bool:
    try:
        from . import tool_gate_call
        return tool_gate_call.state()[0] == "office"
    except Exception:  # noqa: BLE001
        return True                                 # unreadable = the safer side: shape only


def _log(row: dict, log=None) -> None:
    fn = log or _STATE.get("log")
    if fn is None:
        return
    try:
        fn(row)
    except Exception:  # noqa: BLE001 - a log row is never worth a failed job
        pass


def _other_job_busy(job: dict) -> bool:
    """Another job is queued or running (so the work page on the screen may be its page). Unknown = busy."""
    try:
        from . import job_queue
        mine = str(job.get("id") or "")
        return any(str(j.get("id")) != mine and j.get("state") in ("queued", "running") for j in job_queue._all())
    except Exception:  # noqa: BLE001
        return True


def _is_own(sc: dict | None, job: dict | None = None) -> tuple:
    """(may_replace, what) for the card on the screen now. None (unreadable) = taken. The work page is replaced only when no other job is
    queued or running and the User has not asked to see it again lately."""
    if sc is None:
        return False, "the screen could not be read"
    if not sc.get("up"):
        return True, "nothing"
    t = str(sc.get("title") or sc.get("doc_title") or "")
    if t and (t == _STATE.get("title") or t.startswith(TITLE_PREFIX)):
        return True, "the kit's own skeleton"
    if t == WORK_PAGE_TITLE:
        from . import display_call
        if time.time() - float(display_call._RESHOW.get("t", 0.0) or 0.0) < RESHOW_BLOCK_S:
            return False, "a work page the User asked to see again"
        if job is None or _other_job_busy(job):
            return False, "the work page of another job"
        return True, "the job's work page"
    return False, "a card the User may have opened"


def _gate(args: dict, text: str, turn: bool = False) -> str:
    """'' when the display tool's OWN gate (display_call.precall, the one function its tool round runs) lets this call by, and the room is
    checked now; else the plain reason. Nothing here widens a rule. `turn` = a recognised turn of the User is running right now (the pending
    show): that turn is the check of the person."""
    from . import display_call, tool_gate_call
    if not display_call.on():
        return "the display tool is off"
    if not display_call._is_user_now():
        return "the asker is not the identified User"
    with tool_gate_call.job_road():
        r = display_call.precall("display", args, [], mark_turn=False)
    if r is not None:
        return "refused by the display tool's own gate"
    if tool_gate_call.secure_room_check("display", text, tool_gate_call.ROOM_TOOL_LINE) is not None:
        return "the room is not Secure"
    if not turn:                                     # this runs minutes after the User's last turn: up to 30 rows never go to an empty room or a stranger
        if mode() != "1":
            return ""                                # report and 0 show nothing, so they ask nothing (no room read, no face check)
        if bool(tool_gate_call._call(tool_gate_call.ROOM_SECURE, False)):
            return ""
        if not bool(tool_gate_call._call(tool_gate_call.FACE_NOW, (False, None))[0]):     # the face check only when the room is not Secure
            return NOBODY
    return ""


def _args_for(sk: dict, out_dir: Path, stamp: bool = False) -> dict:
    """The display call. The artifact road (the page stamp's bar, from the record) in Home; where the Office rule needs a Secure room the
    document road, which carries the secure mark the Wall hides it by. `stamp` only just before the post: a page never shown writes no row."""
    from . import display_call, page_stamp, tool_gate_call
    lib = display_call._lib()
    office_rule = bool(tool_gate_call._rules().get("secure_room"))
    if lib is not None and lib.artifact_on() and not office_rule:
        args = {"what": "artifact", "title": sk["title"], "html": render_html(sk)}
        return page_stamp.apply(args, out_dir=out_dir) if stamp else args
    return {"what": "document", "title": sk["title"], "text": render_text(sk), "secure": True}


def show_for_job(job: dict, *, get_screen=None, post=None, url: str = "", log=None, done_words: int = 0, now=None, turn: bool = False) -> dict:
    """One job's end. Returns the decision row (also logged). report: nothing is posted and no page is stamped. Never raises."""
    m = mode()
    row: dict = {"event": "deliverable_shown_would" if m == "report" else "deliverable_shown", "job": str(job.get("id") or ""),
                 "kind": str(job.get("kind") or ""), "mode": m, "done_line_words": int(done_words)}
    if m == "0":
        return {}
    try:
        found = find_for_job(job)
        if not found:
            row["why"] = "no sheet or memo of this job"
            _log(row, log)
            return row
        sk = skeleton(found["path"], found["record"], (job.get("args") or {}).get("not_read"), found["running"])
        if sk is None:
            row["why"] = "a kind with no sheet or memo structure"
            _log(row, log)
            return row
        row.update({"status": sk["status"].split(",")[0], "rows": sk["n_rows"], "shown_rows": len(sk["rows"]), "flagged": sk["n_flagged"],
                    "held": sk["n_held"], "starred": sk["n_starred"], "not_read": sk["n_not_read"], "chars": len(render_text(sk))})
        if not _office():
            row["file"] = sk["name"]
        why = _gate(_args_for(sk, found["out_dir"], stamp=False), render_text(sk), turn)
        row["permitted"] = not why
        if why:
            row["why"] = why
            if why == NOBODY and m == "1":                # kept ready, rebuilt from the file when the User's next recognised turn comes
                with _LOCK:
                    _STATE["pending"] = {"job": {"id": job.get("id"), "kind": "judge", "args": {"name": found["name"], "out_dir": str(found["out_dir"])}},
                                         "t": now if now is not None else time.time()}
                row["kept_s"] = int(PENDING_MAX_S)
            _log(row, log)
            return row
        with _SHOW_LOCK:                                  # read the screen and post as one step
            sc_fn = get_screen or _STATE.get("get_screen")
            ok, what = _is_own(sc_fn() if sc_fn else None, job)
            row["screen"] = what
            if not ok:
                row["permitted"] = False
                row["why"] = "the screen holds " + what
                _log(row, log)
                return row
            if m == "report":
                row["would_check"] = "room or face"
                row["would_replace"] = what
                with _LOCK:
                    _STATE["would"] = {"sk": sk, "t": now if now is not None else time.time()}
                _log(row, log)
                return row
            from . import display_call, privacy_calls
            if privacy_calls.on():                        # Office: the document's rows are on the screen, so a document is open
                privacy_calls.note_open("read_document", {"path": str(found["path"])})
                from . import office_clean
                office_clean.note_open()
            args = _args_for(sk, found["out_dir"], stamp=True)
            res = display_call._post_tool(url or _STATE.get("url") or "", {"name": "display", "arguments": args}, timeout=5.0,
                                          post=post or _STATE.get("post"))
            if privacy_calls.on():
                privacy_calls.after([{"name": "display", "args": args, "result": res}])
            row["result_ok"] = not str(res).startswith("NOT DONE")
            if row["result_ok"]:
                with _LOCK:
                    _STATE.update(title=sk["title"], sk=sk, t=(now if now is not None else time.time()), pending=None,
                                  found={"out_dir": str(found["out_dir"]), "name": found["name"]}, sig=found["sig"],
                                  job={"id": job.get("id"), "kind": "judge", "args": {"name": found["name"], "out_dir": str(found["out_dir"])}})
            else:
                row["why"] = str(res)[:80]
        _log(row, log)
        return row
    except Exception as exc:  # noqa: BLE001
        row["why"] = "error %s" % type(exc).__name__
        _log(row, log)
        return row


def on_job(event, job) -> None:
    """The queue's listener: a job that ended shows its deliverable (in a thread of its own; the queue never waits). Never raises."""
    try:
        if event != "done" or not isinstance(job, dict) or mode() == "0":
            return
        if str(job.get("kind") or "") not in ("helpers", "judge"):
            return
        try:
            from . import job_queue
            words = len(str(job_queue.done_line(job)).split())
        except Exception:  # noqa: BLE001
            words = 0
        threading.Thread(target=show_for_job, args=(dict(job),), kwargs={"done_words": words}, name="deliverable-shown", daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def start(log=None, get_screen=None, url: str = "", post=None) -> bool:
    """The bridge's call at its start: the queue's listener. False when the switch is 0."""
    try:
        _STATE.update(log=log, get_screen=get_screen, url=url, post=post)
        if mode() == "0":
            _log({"event": "deliverable_shown_start", "mode": "0", "listening": False})
            return False
        from . import job_queue
        if on_job not in job_queue.LISTENERS:
            job_queue.LISTENERS.append(on_job)
        _log({"event": "deliverable_shown_start", "mode": mode(), "listening": True, "queue_on": bool(job_queue.on())})   # one row at the bridge's start: the proof the hook was reached
        return True
    except Exception:  # noqa: BLE001
        return False


def show_pending(log=None) -> bool:
    """At the start of a turn of the User that was recognised: a skeleton kept ready (the room was not checked when the job ended) is built
    again from the file and shown now, in a thread. Kept for PENDING_MAX_S (15 minutes) after the job's end, then dropped. True = started."""
    if mode() != "1":
        return False
    with _LOCK:
        p, _STATE["pending"] = _STATE.get("pending"), None
    if not p:
        return False
    if time.time() - float(p.get("t") or 0.0) > PENDING_MAX_S:
        _log({"event": "deliverable_pending_dropped", "why": "older than %d minutes" % int(PENDING_MAX_S // 60)}, log)
        return False
    threading.Thread(target=show_for_job, args=(p["job"],), kwargs={"turn": True, "log": log}, name="deliverable-pending", daemon=True).start()
    return True


# ---------------------------------------------------------------- B: the one fact the brain is given
def _shows_ours(sc) -> bool:
    return bool(isinstance(sc, dict) and sc.get("up") and _STATE.get("title")
                and str(sc.get("title") or sc.get("doc_title") or "") == _STATE["title"])


def forget() -> None:
    with _LOCK:
        _STATE.update(title="", sk=None, t=0.0, found=None, job=None, sig=None)


def note(get_screen=None, log=None) -> str:
    """ONE factual line while the kit's skeleton is up on the display ('' when none; no line at report, one log row says what it would be).
    The screen is read now (1.5 s at most). Never stale: a screen that no longer shows the skeleton, a file that is gone, or a file or record
    that changed since it was drawn = no line and the skeleton is forgotten (a changed file is drawn again from the new one)."""
    m = mode()
    if m == "0":
        return ""
    try:
        if m == "report":
            w = _STATE.get("would")
            if w and time.time() - float(w.get("t") or 0.0) <= 600.0:
                sk = w["sk"]
                _log({"event": "deliverable_note_would", "chars": len(_note_line(sk))}, log)
            return ""
        sk = _STATE.get("sk")
        if not sk:
            return ""
        fn = get_screen or _STATE.get("get_screen")
        sc = fn() if fn else None
        if not _shows_ours(sc):
            if sc is not None:
                forget()
                _log({"event": "deliverable_gone", "why": "the screen no longer shows it"}, log)
            return ""
        found = _STATE.get("found") or {}
        cur = _sig(Path(found.get("out_dir") or "."), str(found.get("name") or "")) if found else None
        if cur is None:
            forget()
            _log({"event": "deliverable_gone", "why": "the file is gone"}, log)
            return ""
        if cur != _STATE.get("sig"):
            job = _STATE.get("job")
            forget()
            _log({"event": "deliverable_stale", "why": "the file or its record changed", "drawn_again": bool(job)}, log)
            if job:
                threading.Thread(target=show_for_job, args=(job,), kwargs={"turn": True, "log": log, "get_screen": fn}, name="deliverable-redraw", daemon=True).start()
            return ""
        line = " " + _note_line(sk)
        _log({"event": "deliverable_note", "chars": len(line)}, log)
        return line
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- C: the shape of a spoken reply, measured
def reply_row(text: str, *, job_done: bool = False, log=None, get_screen=None) -> dict:
    """One log row per spoken reply: words, sentences, whether the skeleton is showing now. Shape only; the text is never kept and never cut.
    `skeleton_showing` is read from the screen (only while a skeleton is remembered); a screen that no longer shows it forgets it."""
    m = mode()
    if m == "0":
        return {}
    showing = False
    if _STATE.get("sk"):
        fn = get_screen or _STATE.get("get_screen")
        if fn is None:
            showing = True
        else:
            sc = fn()
            if _shows_ours(sc):
                showing = True
            elif sc is not None:
                forget()
    t = str(text or "")
    shown_sk = _STATE.get("sk") if showing else ((_STATE.get("would") or {}).get("sk") if m == "report" else None)
    row = {"event": "reply_shape", "words": len(t.split()), "sentences": len([s for s in re.split(r"(?<=[.!?])\s+", t.strip()) if s]),
           "skeleton_showing": showing, "job_done_turn": bool(job_done)}
    if shown_sk:                                          # shape only: how many of the shown rows' own values the reply says again (a count, never the text)
        row["rows_shown"] = len(shown_sk["rows"])
        row["rows_repeated"] = _repeated(t, shown_sk)
    if m == "report":
        row["skeleton_would"] = bool(_STATE.get("would"))
    _log(row, log)
    return row


def _alnum(x) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(x or "").lower())


def _repeated(text: str, sk: dict) -> int:
    """How many shown rows have their value (or a part of it, where the card clips a long one) said again in `text`. By the rows' own values:
    no word list; a value under five letters or figures is too short to tell and is not counted."""
    t = _alnum(text)
    n = 0
    for r in sk.get("rows") or []:
        parts = [_alnum(p) for p in str(r.get("value") or "").split(" … ")]
        if any(len(p) >= 5 and p in t for p in parts):
            n += 1
    return n
