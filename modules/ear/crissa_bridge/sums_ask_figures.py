"""THE SUMS RETRY STATES WHAT THE READING RECORDED (b31 12-28; switch CRISSA_SUMS_ASK_FIGURES = 0 | 1, ships 0).

In a long template's sums step the brain gave the calculator a FIELD NAME (the template's own key, e.g. loan_amount) where it takes a figure,
the calculator refused it, and the retry named the refusal but showed no figure, so the brain gave up (0 calculations). At 1 the retry also
states, as FACTS and for each refused operand that equals EXACTLY a key of the template's field list, the fact lines the reading recorded for
that field's label (a fact tagged with it, or a fact named exactly by the label or by the table row's title; the same lines, by the same function,
as the first ask showed them), or that none of the papers recorded a figure for it.
It never says which figure to take and never computes. An operand that is no exact key adds nothing. A key whose label the reading did not record
(no tagged fact, no fact named by the label or the row's title, not in every paper's not-found list, or a paper read in part) adds nothing either: no link, no statement.
0 = the retry is as it was, to the character. This file reads no file and asks nobody; the facts come from the job's own record."""
from __future__ import annotations

import ast
import os
import re

ENV = "CRISSA_SUMS_ASK_FIGURES"

HEADER = ("\n\nTHE CALCULATOR TAKES FIGURES AND REFUSES A FIELD NAME. What the reading recorded for each field name that a refused "
          "calculation used:")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _whole(doc: dict) -> bool:
    from . import read_every_paper
    return read_every_paper.whole(doc)


def operands(c: dict) -> list:
    """The names a requested calculation gives the calculator: each name in an expression and each string argument, in order, once."""
    out: list = []
    args = c.get("args") if isinstance(c, dict) and isinstance(c.get("args"), dict) else {}
    for k, v in args.items():
        if not isinstance(v, str):
            continue
        if k == "expression":
            try:
                names = [n.id for n in ast.walk(ast.parse(v.strip(), mode="eval")) if isinstance(n, ast.Name)]
            except SyntaxError:
                names = []
            out.extend(names)
        else:
            out.append(v.strip())
    return list(dict.fromkeys(x for x in out if x))


def field_label(key: str, labels: dict) -> str:
    """The words the helpers' brief gave for a field (job_chain.field_words): the template's own label, else the key in plain words."""
    return ((labels or {}).get(key) or re.sub(r"[_.\s-]+", " ", key)).strip()


def block(d: dict, calcs: list, fields: list, labels: dict, line_of, head_of) -> tuple:
    """(the text added to the retry, the counts). line_of(doc, fact) = the first ask's own fact line; head_of(doc) = its DOCUMENT line."""
    keys = set(fields)
    seen: list = []
    for c in calcs:
        for o in operands(c):
            if o in keys and o not in seen:
                seen.append(o)
    counts = {"calcs": len(calcs), "exact_keys": len(seen), "with_facts": 0, "no_figure": 0, "no_link": 0, "fact_lines": 0}
    parts: list = []
    for key in seen:
        label = field_label(key, labels)
        names = {label, label.split(": ", 1)[0]}          # the template's own text: the label and, for a table row's cell, the row's title
        lines: list = []
        for doc in d.get("docs") or []:
            mine = [f for f in doc.get("facts") or [] if f.get("field") == label or f.get("fact") in names]
            if mine:
                lines.append(head_of(doc))
                lines.extend(line_of(doc, f) for f in mine)
                counts["fact_lines"] += len(mine)
        if lines:
            counts["with_facts"] += 1
            parts.append("\n%s [%s]:\n%s" % (key, label, "\n".join(lines)))
        elif d.get("docs") and all(label in (doc.get("not_found") or []) and _whole(doc) for doc in d["docs"]):
            counts["no_figure"] += 1
            parts.append("\n%s [%s]:\n- no figure was read for it in any paper" % (key, label))
        else:
            counts["no_link"] += 1
    return ((HEADER + "".join(parts)) if parts else ""), counts
