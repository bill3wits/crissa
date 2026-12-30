"""The check after the work, for a draft the open loop wrote (b31 12-28, part of CRISSA_JOB_OPEN_LOOP; nothing here runs at 0).

A finished document is born a DRAFT; an independent check clears it. The check is a SECOND BLIND PASS (the open loop run again from
nothing, with no sight of the first result) and a COMPARISON BY THE BRAIN of the two item lists, row by row, using a plain-words page
(skills/documents/compare-two-drafts.md, the office's own page of that name replaces it). A row that is on one side only, or that differs,
goes to ONE third BLIND pass (a fresh conversation, the same goal, papers, skills and tools, asked for those keys alone, shown neither
earlier answer and not told anyone differed); then ONE request sets the three answers side by side as three unnamed colleagues and says,
per row, which agree. A row is settled only when exactly two of the three agree and the third pass gave an answer of its own.
Code keeps the promises only: the person's gate before every request, the budgets, the permission gate on the write, fail closed (a
comparison that cannot be read, a pass that failed or was cut, a draft changed since it was made: the file stays a DRAFT, never CHECKED
by default). No sentence in this file tells the brain about a kind of figure, clause, date or mistake.
"""
from __future__ import annotations

import datetime
import json
import os
import logging
import random
import re
import time
from itertools import permutations
from pathlib import Path

from . import open_loop

PAGE = "compare-two-drafts.md"
NAME = "differences"
AGREE = "agreement"
VALUE_CAP = 12000                  # a value longer than this is not compared: the row is unsettled and the file stays a DRAFT
COMPARE_MAX_TOKENS = 8000          # one comparison reply, thinking included (the working pass keeps its own roomy budget)
_TOOL = {"type": "function", "function": {
    "name": NAME, "description": "Account for every row shown: list in `same` the keys where the two drafts agree in substance, and in `rows` the keys where they differ. Each key exactly once.",
    "parameters": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {
        "key": {"type": "string"}, "a": {"type": "string"}, "b": {"type": "string"}, "what_differs": {"type": "string"}},
        "required": ["key", "a", "b", "what_differs"]}}, "same": {"type": "array", "items": {"type": "string"}}}, "required": ["rows", "same"]}}}
_AGREE_TOOL = {"type": "function", "function": {
    "name": AGREE, "description": "For every row shown, say which colleagues gave the same answer in substance.",
    "parameters": {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {
        "key": {"type": "string"}, "agree": {"type": "string", "enum": ["AB", "AC", "BC", "ABC", "none"]}}, "required": ["key", "agree"]}}},
        "required": ["rows"]}}}
THREE_LINE = ("Three colleagues each filled in the same form from the same papers, working apart. For every row below, say which of them gave the "
              "same answer in substance: AB, AC, BC, ABC (all three) or none. Answer for every row shown, each once. A difference of wording "
              "alone is not a difference.")
SAME_FORM = ("The last reply to this could not be read. Answer with the differences tool and account for every key shown, written exactly as it "
             "stands between the == marks, each exactly once: in `same` when the two drafts agree in substance, in `rows` when they differ.")
THREE_FORM = ("The last reply to this could not be read. Answer with the agreement tool: one row for every key shown, written exactly as it stands "
              "between the == marks, each exactly once, and in `agree` only the letters of the colleagues who agree: AB, AC, BC, ABC or none.")
SECOND_LINE = "no answer was given"
CHANGED_SAY = "the draft was changed after it was made, so the check did not touch it; a new check can be asked for"
ALL_NS_SAY = "nothing was found in the papers for any row; a person should look"
SAID_HOW = "changed in conversation"                      # b31 12-29: a row a talk turn changed on the draft: its basis, stated
SAID_SOURCE = "changed in conversation, not by the job"


class CheckFailed(Exception):
    """The check could not be made; the file stays a DRAFT and the person is told so."""


class Unreadable(CheckFailed):
    """A comparison reply that is not in the form asked: asked once more, then closed. Carries its SHAPE only."""

    def __init__(self, why, fault, given, agree=None):
        super().__init__(why)
        self.fault, self.given, self.agree = fault, given, agree


class Cancelled(CheckFailed):
    """The person stopped the check: nothing is rewritten or stamped."""


class Changed(CheckFailed):
    """The draft is not the file the open loop wrote."""


def compare_page(user_dir=None) -> str:
    """The instruction: the shipped page, replaced by an office's own page of the same file name."""
    text = (open_loop.PAGES_DIR / PAGE).read_text(encoding="utf-8")
    if user_dir is None:
        try:
            from . import skills
            user_dir = Path(skills.ROOT)
        except Exception:  # noqa: BLE001
            user_dir = None
    if user_dir is not None:
        p = Path(user_dir) / PAGE
        if p.is_file() and not p.is_symlink():
            text = p.read_text(encoding="utf-8", errors="replace")
    return text.strip()


def _args_of(m: dict, name: str):
    """The arguments (a dict) of the named tool call in a reply message, or None."""
    for c in m.get("tool_calls") or []:
        fn = (c or {}).get("function") or {}
        if fn.get("name") == name:
            try:
                a = json.loads(fn.get("arguments") or "{}")
            except (ValueError, TypeError):
                a = {}
            if isinstance(a, dict):
                return a
    return None


def _rows_of(m: dict, name: str):
    """The `rows` list of the named tool call in a reply message, or None when there is none in the form asked."""
    for c in m.get("tool_calls") or []:
        fn = (c or {}).get("function") or {}
        if fn.get("name") == name:
            try:
                a = json.loads(fn.get("arguments") or "{}")
            except (ValueError, TypeError):
                a = {}
            rows = a.get("rows") if isinstance(a, dict) else None
            if isinstance(rows, str):
                try:
                    rows = json.loads(rows)
                except ValueError:
                    rows = None
            if isinstance(rows, list):
                return rows
    return None


class Asker:
    """Every request of the check but the passes' own: gate first, the stop read again after the gate, counted, timed, under the check's own budget."""

    def __init__(self, url, model, post, before, left, is_cancelled):
        self.url, self.model, self.post, self.before, self.left, self.is_cancelled = url, model, post, before, left, is_cancelled
        self.requests, self.secs = 0, []
        self.last_same = None
        self.doc = ""                      # the file's name, for the log row (the log leaves it out in Office mode)

    def _stopped(self):
        if self.is_cancelled and self.is_cancelled():
            raise Cancelled("cancelled")

    def ask(self, text: str, tool=None, name: str = NAME) -> list:
        """-> the rows of the named call. Raises CheckFailed: no call, a call that cannot be read, a reply cut by length, a failed request."""
        tool = tool or _TOOL
        msgs = [{"role": "user", "content": text}]
        for attempt in (1, 2):
            self._stopped()
            self.requests += 1
            if self.before:
                self.before()
            self._stopped()                                  # a stop said during the wait at the gate: the request is not sent
            left = self.left()
            if left is not None and left < open_loop.MIN_REQUEST_S:
                raise CheckFailed("the time limit of the check was reached")
            timeout = open_loop.REQUEST_TIMEOUT_S if left is None else min(open_loop.REQUEST_TIMEOUT_S, left)
            body = {"model": self.model, "messages": msgs, "tools": [tool], "temperature": open_loop.TEMPERATURE, "top_p": open_loop.TOP_P,
                    "max_tokens": COMPARE_MAX_TOKENS, "chat_template_kwargs": {"enable_thinking": True}}
            t0 = time.time()
            try:
                j = self.post(body, timeout)
            except (open_loop.HttpRefused, open_loop.TimedOut) as exc:
                raise CheckFailed("a comparison request failed (%s)" % type(exc).__name__)
            self.secs.append(round(time.time() - t0, 1))
            ch = (j.get("choices") or [{}])[0]
            m = ch.get("message") or {}
            if ch.get("finish_reason") == "length":
                raise CheckFailed("a comparison reply was cut by length")
            rows = _rows_of(m, name)
            if rows is not None:
                a = _args_of(m, name) or {}
                self.last_same = a.get("same") if isinstance(a.get("same"), list) else None
                return rows
            if attempt == 1:
                msgs = msgs + [{"role": "assistant", "content": m.get("content") or ""},
                               {"role": "user", "content": "Send your answer with the %s tool." % name}]
        raise CheckFailed("the comparison gave no answer in the form asked")

    def read_twice(self, text: str, tool, name: str, form: str, asked: int, read):
        """-> read(rows). A reply that cannot be read is logged by its shape and asked for ONE more time (the same request, the same order,
        with the form wanted said after it, never an answer), under the same gate, stop and time budget; then closed."""
        for attempt in (1, 2):
            rows = self.ask(text if attempt == 1 else text + "\n\n" + form, tool, name)
            try:
                return read(rows)
            except Unreadable as exc:
                _log_unreadable(self.doc, name, exc, attempt, asked)
                if attempt == 2:
                    raise

    def compare(self, text: str) -> list:
        return self.ask(text, _TOOL, NAME)


def shape_of(value) -> str:
    """The shape of an answer, never its text, in every mode: every letter is shown as a, every digit as 9, any other mark as # (spaces and
    plain separators stay), cut to 40 characters. A, B and C are masked too: a stray letter of prose could not be told from a colleague's."""
    return "".join("9" if c.isdigit() else "a" if c.isalpha() else " " if c.isspace() else c if c in ",;/&+-." else "#" for c in str(value)[:40])


def _log_unreadable(doc: str, request: str, exc: Unreadable, attempt: int, asked: int) -> None:
    """Shape, never text: the fault, the row counts, and the shape of the offending agree answer (shape_of)."""
    try:
        from . import judge_call
        more = {} if exc.agree is None else {"agree": shape_of(exc.agree)}
        judge_call._log(doc, "comparison unreadable", request=request, fault=exc.fault, attempt=attempt, rows_asked=asked, rows_given=exc.given, **more)
    except Exception:  # noqa: BLE001 - a log row is never worth a failed check
        pass


def read_agree(value):
    """The `agree` answer by its letters: two or three of A B C in any order and case, with plain separators (space , ; / & + - "and"),
    the word "colleague(s)" allowed before a letter; NONE (a full stop allowed). -> frozenset of letters, or None when it is anything else."""
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    if re.fullmatch(r"none\.?", text):
        return frozenset()
    words = [w for w in re.split(r"[\s,;/&+\-]+", text) if w]
    letters = ""
    for i, w in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if re.fullmatch(r"[abc]+", w):
            letters += w.upper()
        elif w == "and" and letters and re.fullmatch(r"[abc]+|colleagues?", nxt):
            continue
        elif w in ("colleague", "colleagues") and re.fullmatch(r"[abc]+", nxt):
            continue
        else:
            return None
    if len(letters) < 2 or len(set(letters)) != len(letters):
        return None
    return frozenset(letters)


def _side(it) -> str:
    if not it:
        return "(no answer)"
    return "value: %s | work: %s | source: %s" % (str(it.get("value") or ""), str(it.get("work") or "")[:600] or "-", str(it.get("source") or "")[:300] or "-")


def _render(pairs, flip: bool) -> str:
    a, b = ("y", "x") if flip else ("x", "y")
    out = []
    for key, x, y in pairs:
        pair = {"x": x, "y": y}
        out.append("== %s ==\nDraft A: %s\nDraft B: %s" % (key, _side(pair[a]), _side(pair[b])))
    return "\n\n".join(out)


def compare(asker: Asker, pairs: list, page: str, rnd=random) -> tuple:
    """pairs: [(key, item x, item y)]. -> ({key: what_differs}, order) where order says which side was shown as draft A (random per request).
    Fails closed: a reply row whose key is not one shown, or a row that is not a row, is a comparison that could not be read."""
    flip = rnd.random() < 0.5
    keys = {k for k, _x, _y in pairs}

    def read(rows):
        same = asker.last_same
        if not isinstance(same, list) or any(not isinstance(x, str) for x in same):
            raise Unreadable("the comparison did not say which rows agree", "no list of the rows that agree", len(rows))      # a reply of no rows settles nothing: every row shown must be accounted for
        got = {}
        for r in rows:
            if not isinstance(r, dict):
                raise Unreadable("the comparison gave a row that is not a row", "not a row", len(rows))
            k = str(r.get("key") or "").strip()
            if k not in keys:
                raise Unreadable("the comparison named a row that was not shown", "unknown row", len(rows) + len(same))
            if k in got:
                raise Unreadable("the comparison named a row twice", "doubled row", len(rows) + len(same))
            got[k] = {"a": str(r.get("a") or ""), "b": str(r.get("b") or ""), "what_differs": str(r.get("what_differs") or "")}
        same = [x.strip() for x in same]
        if set(same) - keys:
            raise Unreadable("the comparison did not account for every row shown, each once", "unknown row", len(got) + len(same))
        if len(set(same)) != len(same) or set(same) & set(got):
            raise Unreadable("the comparison did not account for every row shown, each once", "doubled row", len(got) + len(same))
        if (set(same) | set(got)) != keys:
            raise Unreadable("the comparison did not account for every row shown, each once", "missing row", len(got) + len(same))
        return got
    got = asker.read_twice(page + "\n\n" + _render(pairs, flip), _TOOL, NAME, SAME_FORM, len(keys), read)
    return got, {"A": "y" if flip else "x", "B": "x" if flip else "y"}


def three_way(asker: Asker, rows: list, rnd=random) -> tuple:
    """rows: [(key, draft item, second item, third item)]: ONE request sets the three answers side by side as three unnamed colleagues in a random
    order (recorded) and asks which agree. -> ({key: frozenset of the sources that agree: draft / second / third}, order {'A': source, ...}).
    Every row shown must be answered, once, with one of the forms asked; anything else is a comparison that could not be read (CheckFailed)."""
    perms = list(permutations(("draft", "second", "third")))
    order = perms[min(len(perms) - 1, int(rnd.random() * len(perms)))]
    letters = dict(zip("ABC", order))
    src = {k: {"draft": d, "second": s2, "third": t} for k, d, s2, t in rows}
    text = [THREE_LINE]
    for k, d, s2, t in rows:
        text.append("== %s ==\n%s" % (k, "\n".join("Colleague %s: %s" % (L, _side(src[k][letters[L]])) for L in "ABC")))

    def read(got):
        out = {}
        for r in got:
            if not isinstance(r, dict):
                raise Unreadable("the comparison gave a row that is not a row", "not a row", len(got))
            k = str(r.get("key") or "").strip()
            if k not in src:
                raise Unreadable("the comparison of three answers could not be read", "unknown row", len(got))
            if k in out:
                raise Unreadable("the comparison of three answers could not be read", "doubled row", len(got))
            ag = read_agree(r.get("agree"))
            if ag is None:
                raise Unreadable("the comparison of three answers could not be read", "bad agree value", len(got), r.get("agree"))
            out[k] = frozenset(letters[L] for L in ag)
        if set(out) != set(src):
            raise Unreadable("the comparison of three answers did not account for every row", "missing row", len(got))
        return out
    out = asker.read_twice("\n\n".join(text), _AGREE_TOOL, AGREE, THREE_FORM, len(src), read)
    return out, dict(letters)


def _vals(it) -> str:
    return str((it or {}).get("value") or "").strip() or SECOND_LINE


def paper_paths(stored: list, roots=None) -> list:
    """The papers of a pass, each stored path read again from the person's own folders (a link or a moved file is refused) and never a file this
    kit wrote (a DRAFT, a CHECKED copy, a working copy): the same list for every pass."""
    from . import local_docs
    out = []
    for p in stored:
        try:
            src, err = local_docs.resolve_readable_file(str(p), roots=roots, read_outputs=True)
        except Exception:  # noqa: BLE001
            continue
        if src is None or err or open_loop.own_output(src):
            continue
        out.append(Path(src))
    if not out:
        raise CheckFailed("no paper of the job can be read now")
    return out


def check(*, rec: dict, template: Path, goal: str, papers_paths: list, url: str, model: str, post, before=None, budget_s=None, waited=None,
          roots=None, run_calc=None, note_open=None, note_read=None, is_cancelled=None, window=None, pages=None, user_dir=None, rnd=random,
          out_dir=None, full_items=None, doc_name="") -> dict:
    """The steps. -> the outcome (never written here): {'draft', 'second', 'third', 'final', 'agreed', 'differing', 'settled', 'unsettled',
    'passes', 'tasks', 'keys', ...} or raises CheckFailed (Cancelled when the person stopped it)."""
    t0 = time.time()
    w0 = float((waited or (lambda: 0.0))())

    def left():
        return None if budget_s is None else float(budget_s) - (time.time() - t0 - (float((waited or (lambda: 0.0))()) - w0))
    ol = rec.get("open_loop") or {}
    items0 = ol.get("items") or {}
    asked_only = list(ol["asked"]) if ol.get("asked") else None          # a fix round: the rows it asked, no others
    draft = {k: dict(v, key=k) for k, v in items0.items() if isinstance(v, dict)}
    said = set(ol.get("said") or {})                                     # rows changed in conversation: kept as written, never settled away
    cut_rows = set()                                         # a row whose whole answer is not kept: it cannot be compared
    for k, v in draft.items():
        f = (full_items or {}).get(k)
        if isinstance(f, dict) and str(f.get("value") or "")[:600] == str(v.get("value") or ""):
            v.update({kk: str(f.get(kk) or "") for kk in open_loop.FULL_KEYS})
        elif len(str(v.get("value") or "")) >= 600:
            cut_rows.add(k)
    if cut_rows:                                             # a value at the record's cut length with no whole answer kept: it would be rewritten short
        raise CheckFailed("the whole answers of this draft were not kept, so the check could not be made; a new job is needed")
    page = compare_page(user_dir)
    asker = Asker(url, model, post, before, left, is_cancelled)
    asker.doc = str(doc_name or "")
    passes = {}

    def blind(name, only=None):
        lf = left()
        if lf is not None and lf < open_loop.MIN_REQUEST_S:
            raise CheckFailed("the time limit of the check was reached")
        if is_cancelled and is_cancelled():
            raise Cancelled("cancelled")
        use = paper_paths(papers_paths, roots)                       # every pass: read again, never a file this kit wrote
        try:
            w = open_loop.work(papers_paths=use, template_paths=[template], goal=goal, url=url, model=model, post=post, before=before,
                               budget_s=lf, waited=waited, roots=roots, run_calc=run_calc, note_open=note_open, note_read=note_read,
                               is_cancelled=is_cancelled, window=window, pages=pages, user_dir=user_dir, only_keys=only)
        except Exception as exc:  # noqa: BLE001
            raise CheckFailed("the %s pass failed (%s)" % (name, type(exc).__name__))
        sm = w["summary"]
        passes[name] = {"seconds": sm["seconds"], "requests": sm["requests"], "stop": sm["stop"], "cuts": sm.get("cuts") or {}}
        if sm["stop"] == "cancelled":
            raise Cancelled("cancelled")
        return w
    # a. the second blind pass: the same goal, papers, template, skills and tools; nothing of the first result
    w2 = blind("second", only=asked_only)
    if w2["summary"]["stop"] != "finished" or not w2["items"]:
        raise CheckFailed("the second pass was cut or gave nothing (%s)" % w2["summary"]["stop"])
    tasks = [t for t in w2["tasks"] if t.get("asked", True)]
    keys = [t["rawkey"] for t in tasks]
    all_keys = [t["rawkey"] for t in w2["tasks"]]
    flds = {str(f.get("name")) for f in rec.get("fields") or [] if isinstance(f, dict) and f.get("name")}
    if (asked_only is not None and set(keys) != set(asked_only)) or [k for k in draft if k not in all_keys] \
            or [k for k in keys if k not in draft and flds and k not in flds]:
        raise CheckFailed("the form changed since the draft was made, so the rows of the two passes cannot be matched; a new job is needed")
    second = {t["rawkey"]: w2["items"][t["key"]] for t in tasks if t["key"] in w2["items"]}
    # b. the comparison by the brain; a key on one side only is a difference by code, before any request, and no reply can settle it by leaving it out
    absent = [k for k in keys if (k in draft) != (k in second)]
    both = [k for k in keys if k in draft and k in second]
    uncompared = [k for k in both if k in cut_rows or len(_vals(draft[k])) > VALUE_CAP or len(_vals(second[k])) > VALUE_CAP]
    both = [k for k in both if k not in uncompared]
    differing = {k: {"a": _vals(draft.get(k)), "b": _vals(second.get(k)), "what_differs": "an answer on one side only", "a_is": "draft", "order": None} for k in absent}
    for k in uncompared:
        differing[k] = {"a": _vals(draft.get(k)), "b": _vals(second.get(k)), "what_differs": "too long to compare", "a_is": "draft", "order": None}
    n0, k0 = asker.requests, len(asker.secs)
    if both:
        got, order = compare(asker, [(k, draft[k], second[k]) for k in both], page, rnd)
        for k, r in got.items():
            differing[k] = dict(r, a_is="draft" if order["A"] == "x" else "second", order=order)
    passes["compare"] = {"seconds": round(sum(asker.secs[k0:]), 1), "requests": asker.requests - n0}
    agreed = [k for k in both if k not in differing]
    # c. settle, once: a third blind pass for the differing keys alone, then ONE comparison of the three
    third_items, settled, unsettled, agree_order = {}, {}, list(uncompared), None
    if differing and any(k not in uncompared for k in differing):
        dk = [k for k in keys if k in differing and k not in uncompared]
        try:
            w3 = blind("third", only=dk)
            if w3["summary"]["stop"] == "finished" and {t["rawkey"] for t in w3["tasks"] if t.get("asked", True)} != set(dk):
                raise CheckFailed("the third pass was asked for other rows than the check named")
            if w3["summary"]["stop"] == "finished":
                third_items = {t["rawkey"]: w3["items"][t["key"]] for t in w3["tasks"] if t.get("asked", True) and t["key"] in w3["items"]}
            else:
                passes["third"]["failed"] = "the third pass was cut (%s)" % w3["summary"]["stop"]
        except Cancelled:
            raise
        except CheckFailed as exc:
            passes["third"] = {"seconds": 0, "requests": 0, "failed": str(exc)}
        agree = {}
        rows3 = [(k, draft.get(k), second.get(k), third_items[k]) for k in dk if k in third_items and len(_vals(third_items[k])) <= VALUE_CAP]
        n1, k1 = asker.requests, len(asker.secs)
        if rows3:
            agree, agree_order = three_way(asker, rows3, rnd)         # a comparison that cannot be read is a check that could not be made (CheckFailed)
        passes.setdefault("settle", {"seconds": round(sum(asker.secs[k1:]), 1), "requests": asker.requests - n1})
        for k in dk:
            ag = agree.get(k)
            if k not in said and k in third_items and len(_vals(third_items[k])) <= VALUE_CAP and ag and len(ag) == 2 and "third" in ag:
                by = next(iter(ag - {"third"}))
                it = draft.get(k) if by == "draft" else second.get(k)
                if it is not None:
                    settled[k] = {"value": _vals(it), "by": by, "pair": sorted(ag), "third": _vals(third_items[k])}
                    continue
            unsettled.append(k)
    final = {}
    for t in tasks:
        k = t["rawkey"]
        base = draft.get(k)
        if k in uncompared:                                  # too long to compare: left exactly as the draft holds it (whole, never a cut form)
            if k in draft:
                final[k] = draft[k]
            continue
        if k in settled and settled[k]["by"] == "second":
            base = second[k]
        if base is not None:
            final[k] = base
    return {"draft": draft, "second": second, "third": third_items, "final": final, "agreed": agreed, "differing": differing, "settled": settled,
            "unsettled": unsettled, "uncompared": uncompared, "all_keys": all_keys, "asked_only": asked_only, "passes": passes, "tasks": w2["tasks"], "w2": w2, "keys": keys, "agree_order": agree_order,
            "said": sorted(said), "seconds": round(time.time() - t0, 1), "requests": sum(p.get("requests", 0) for k, p in passes.items() if k != "compare") + asker.requests}


def names_a_paper(source: str, paper_names: list, name_only: bool = False) -> bool:
    """A plain existence check on the document name: the text says the name (or its stem, or its sheet-table prefix) of one of the job's papers,
    as a whole token (a short stem does not match inside another word). name_only: only the whole file name, with its extension, counts."""
    s = str(source or "").lower()
    for n in paper_names:
        p = Path(str(n))
        for form in ({p.name.lower()} if name_only else {p.name.lower(), p.stem.lower(), open_loop.slug(p.stem, 24)}):
            if form and re.search(r"(?<![a-z0-9])" + re.escape(form) + r"(?![a-z0-9])", s):
                return True
    return False


def item_names_a_paper(it: dict, paper_names: list) -> bool:
    """Counted, not a gate: the item's source or work names a paper of the job; its value counts only with the file's name and extension."""
    return any(names_a_paper(it.get(k), paper_names) for k in ("source", "work")) or names_a_paper(it.get("value"), paper_names, name_only=True)


def has_basis(it: dict) -> bool:
    """The one condition of the item: its source or its work has text."""
    return bool(str((it or {}).get("source") or "").strip() or str((it or {}).get("work") or "").strip())


def _is_ns(it) -> bool:
    return str((it or {}).get("how") or "").lower() == "not stated"


_WHO = {"draft": "first pass", "second": "second pass", "third": "third pass"}


def _says(names) -> str:
    n = [_WHO[x] for x in names]
    return " and the ".join(n) if len(n) < 3 else ", ".join(n[:-1]) + " and the " + n[-1]


def _src(it) -> str:
    return str((it or {}).get("source") or "no source named")[:200]


def notes_for(out: dict) -> dict:
    """{raw key: plain-words note} for the file: a settled row names the two passes that agreed and what the other gave; an unsettled row gives every answer."""
    notes = {}
    for k, s in out["settled"].items():
        pair = [x for x in ("draft", "second", "third") if x in s["pair"]]
        other = [x for x in ("draft", "second", "third") if x not in pair][0]
        oit = {"draft": out["draft"], "second": out["second"], "third": out["third"]}[other].get(k)
        notes[k] = "The %s agreed on this value; the %s gave %s (%s)." % (_says(pair), _WHO[other], _vals(oit), _src(oit))
    for k in out["unsettled"]:
        parts = ["%s: %s (%s)" % (_WHO[n], _vals(it) if it else SECOND_LINE, _src(it))
                 for n, it in (("draft", out["draft"].get(k)), ("second", out["second"].get(k)), ("third", out["third"].get(k))) if it]
        lead = "The independent passes did not agree and the person decides. "
        if k in (out.get("said") or ()):
            lead = "The value changed in conversation is kept; the independent passes did not both read it, so the person decides. "
        notes[k] = lead + "; ".join(parts) + "."
    return notes


def counts(out: dict) -> dict:
    """How the rows stand, honestly, in this order: the papers do not state; agreed at once by two independent passes; settled two of three;
    then of the rows with an answer, those whose basis names a paper by its file name and those that give working."""
    ns = [k for k in out["keys"] if _is_ns(out["final"].get(k))]
    names = list(out.get("paper_names") or [])
    ans = [k for k in out["keys"] if k in out["final"] and k not in ns]
    return {"not_stated": len(ns), "agreed_at_once": len([k for k in out["agreed"] if k not in ns]), "settled": len([k for k in out["settled"] if k not in ns]),
            "names_paper": len([k for k in ans if item_names_a_paper(out["final"][k], names)]),
            "gives_working": len([k for k in ans if str(out["final"][k].get("work") or "").strip()])}


def basis_lists(out: dict) -> dict:
    """The lists behind the two last counts (keys only): the record keeps them, nothing is decided by them."""
    names = list(out.get("paper_names") or [])
    ans = [k for k in out["keys"] if k in out["final"] and not _is_ns(out["final"][k])]
    return {"name_a_paper": [k for k in ans if item_names_a_paper(out["final"][k], names)],
            "give_working": [k for k in ans if str(out["final"][k].get("work") or "").strip()]}


def _plural(n: int, w: str = "row") -> str:
    return "%d %s%s" % (n, w, "" if n == 1 else "s")


def counts_say(c: dict) -> str:
    return "%d the papers do not state, %d agreed at once by two independent passes, %d settled two of three, %d name a paper of the job, %d give working" % (
        c["not_stated"], c["agreed_at_once"], c["settled"], c.get("names_paper", 0), c.get("gives_working", 0))


def verdict(out: dict, paper_names: list, unplaced=()) -> tuple:
    """-> (CHECKED | DRAFT, [open row keys], [reasons in plain words])."""
    reasons = []
    miss = [k for k in out["keys"] if k not in out["final"]]
    if miss:
        reasons.append("%s no answer (%s)" % (_plural(len(miss)) + (" has" if len(miss) == 1 else " have"), ", ".join(miss[:6])))
    out["paper_names"] = list(paper_names)
    nosrc = [k for k, it in out["final"].items() if not _is_ns(it) and not has_basis(it)]
    if nosrc:
        reasons.append("%s give no source and no working (%s)" % (_plural(len(nosrc)), ", ".join(nosrc[:6])))
    unc = list(out.get("uncompared") or [])
    if unc:
        reasons.append("%s could not be compared (an answer is too long to compare) (%s)" % (_plural(len(unc)), ", ".join(unc[:6])))
    uns = [k for k in out["unsettled"] if k not in unc]
    if uns:
        reasons.append("%s not settled (%s)" % (_plural(len(uns)), ", ".join(uns[:6])))
    unchecked = [k for k in (out.get("all_keys") or []) if k not in out["keys"]] if out.get("asked_only") else []
    if unchecked:
        reasons.append("only %s of %s were checked (%s); the others stay as they were, for a person" % (len(out["keys"]), len(out["all_keys"]), ", ".join(out["keys"][:6])))
    un = [k for k in unplaced if k in out["keys"]]
    if un:
        reasons.append("%s could not be placed in the form (%s)" % (_plural(len(un)), ", ".join(un[:6])))
    ns_all = bool(out["keys"]) and all(str((out["final"].get(k) or {}).get("how") or "").lower() == "not stated" for k in out["keys"])
    if ns_all:
        reasons.append(ALL_NS_SAY)
    open_keys = sorted(set(miss) | set(nosrc) | set(out["unsettled"]) | set(un) | set(unchecked) | (set(out["keys"]) if ns_all else set()))
    return ("DRAFT" if reasons else "CHECKED"), open_keys, reasons


def outcome_record(out: dict, status: str, open_keys: list, failed: str = "") -> dict:
    """Shapes and counts only: the keys of the rows, never their text."""
    ps = out["passes"] if out else {}
    return {"status": status, "passes": {k: {"seconds": v.get("seconds"), "requests": v.get("requests"), **({"failed": v["failed"]} if v.get("failed") else {})} for k, v in ps.items()},
            "rows_differing": sorted((out or {}).get("differing") or []), "rows_settled": sorted((out or {}).get("settled") or []),
            "rows_unsettled": sorted((out or {}).get("unsettled") or []), "rows_open": open_keys, "pass_failed": failed,
            "counts": counts(out) if out else {}, "basis": basis_lists(out) if out else {},
            "order": {k: v.get("order") for k, v in ((out or {}).get("differing") or {}).items() if v.get("order")},
            "three_way_order": (out or {}).get("agree_order") or {}}


def _unchanged(path: Path, ol: dict) -> None:
    """The check touches only the file the open loop wrote: its sha256 is the one the record holds. Raises Changed."""
    want = str(ol.get("sha256") or "")
    try:
        have = open_loop.sha_of(path)
    except OSError:
        raise Changed("the file is no longer there")
    if not want:
        raise Changed("the draft's record does not say what the file held when it was made, so the check did not touch it; a new job is needed")
    if have != want:
        raise Changed(CHANGED_SAY)


def clear_draft(path: Path, rec: dict, c: dict, oc: dict, today: str = "") -> str:
    """The existing review's road for clearing a draft: a new file carrying the CHECKED name and stamp beside the draft (it stays), a record
    file for it, and the draft's own record pointing at it. -> the CHECKED file's name."""
    from . import review_call, review_stamp
    date = today or datetime.date.today().isoformat()
    n = c["agreed_at_once"] + c["settled"] + c["not_stated"]
    stamp = "CHECKED %s - %s: %s" % (date, _plural(n), counts_say(c))
    dst = path.with_name(review_stamp.tag_name(path.name, "CHECKED"))
    if dst.exists():
        raise CheckFailed("%s already exists; existing files are never overwritten" % dst.name)
    review_stamp.stamp_file(path, dst, stamp, detail="%s | draft: %s" % (stamp, path.name))
    rec2 = dict(rec, status="CHECKED", checked_on=date, traced=n, draft=path.name, checked_file=dst.name, open_check=oc)
    with open(review_call.record_path(dst), "x", encoding="utf-8") as f:
        json.dump(rec2, f, indent=1)
    rec.update(status="DRAFT (checked copy: %s)" % dst.name, open_check=oc)
    review_call._save_record(path, rec)
    return dst.name


def run_for_draft(path: Path, *, url, model, post, before=None, budget_s=None, waited=None, is_cancelled=None, gated=True, run_calc=None,
                  note_open=None, note_read=None, window=None, pages=None, user_dir=None, rnd=random, today="", before_write=None,
                  note_written=None, clear_written=None) -> dict:
    """The whole check of one draft the open loop wrote, from its record: the steps, the write of what changed (through the permission gate when
    gated, the draft replaced in place under its own name), the CHECKED copy by the review's own road when nothing is open. Never raises: a check
    that could not be made is {'status': 'DRAFT', 'failed': why}. -> {'status', 'failed', 'changed', 'open_keys', 'reasons', 'oc', 'out', 'file', 'rec'}."""
    from . import review_call, review_ledger, review_stamp, template_fill
    path = Path(path)
    try:
        template_fill.heal_asides(path.parent)               # a kill in the middle of an earlier write is healed at the next touch
    except Exception:  # noqa: BLE001
        pass
    rec = review_call.load_record(path) or {}
    ol = rec.get("open_loop") or {}
    res = {"status": "DRAFT", "failed": "", "changed": False, "open_keys": [], "reasons": [], "oc": {}, "out": None, "file": path.name, "rec": rec}

    def failed(why, save=True):
        res["failed"] = why
        res["oc"] = outcome_record(res["out"], "DRAFT", [], why)
        if res.get("to_correct"):
            res["oc"]["not_written"] = res["to_correct"]            # what the check found and could not write: kept in the record, whole
        if save and path.is_file():                                  # never a record beside a file that is not there
            try:
                rec["open_check"] = res["oc"]
                review_call._save_record(path, rec)
            except Exception:  # noqa: BLE001
                pass
        return res

    def stopped():
        if is_cancelled and is_cancelled():
            raise Cancelled("cancelled")
    if not (ol.get("papers") and ol.get("template") and rec.get("fields") is not None):
        return failed("the draft's record does not say how it was made")
    if (path.with_name(review_stamp.tag_name(path.name, "CHECKED"))).exists() or str(rec.get("status") or "").startswith("DRAFT (checked copy"):
        return failed("this draft already has a checked copy", save=False)
    wc = str(rec.get("working_copy") or "")
    if wc and not Path(wc).exists():
        return failed(open_loop.GONE_SAY % "fixed", save=False)
    try:
        _unchanged(path, ol)
        papers = [Path(p) for p in ol["papers"]]
        roots = [Path(r) for r in ol["roots"]] if ol.get("roots") else None
        template = Path(ol["template"])
        with review_ledger.scoped():
            for c in rec.get("calcs") or []:
                review_ledger.note_calc(c.get("args") or {}, c.get("result") or "", label=c.get("label") or "")
            out = check(rec=rec, template=template, goal=str(ol.get("goal") or ""), papers_paths=papers, url=url, model=model, post=post, before=before,
                        budget_s=budget_s, waited=waited, roots=roots, run_calc=run_calc, note_open=note_open, note_read=note_read,
                        is_cancelled=is_cancelled, window=window, pages=pages, user_dir=user_dir, rnd=rnd, full_items=open_loop.load_full_items(path), doc_name=path.name)
            res["out"] = out
            status, open_keys, reasons = verdict(out, [p.name for p in papers], ol.get("unplaced") or [])
            if out["differing"]:                                   # the outcome is written through the permission gate like any write
                stopped()
                _unchanged(path, ol)
                notes = notes_for(out)
                w = {"tasks": out["tasks"], "items": {t["key"]: out["final"][t["rawkey"]] for t in out["tasks"] if t["rawkey"] in out["final"]},
                     "summary": {"stop": ol.get("stop"), "cuts": ol.get("cuts") or {}}}
                keep = None
                if ol.get("asked"):                                # a fix round's draft: the rows it did not ask stay as they are
                    flds = [f for f in rec.get("fields") or [] if isinstance(f, dict) and f.get("name")]
                    keep = {"values": {f["name"]: f.get("value") for f in flds}, "origins": {f["name"]: f["origin"] for f in flds if f.get("origin")}}
                stem = path.stem[: -len("-DRAFT")] if review_stamp.tag_of(path.name) == "DRAFT" else path.stem
                template_fill._OWN[str(path)] = (time.time(), template_fill._epoch())     # this job's own draft, known by the record and its sha256: replaced in place
                res["to_correct"] = {k: {"draft": _vals(out["draft"].get(k)), "second": _vals(out["second"].get(k)) if k in out["second"] else None,
                                         "third": _vals(out["third"].get(k)) if k in out["third"] else None,
                                         "settled_value": (out["settled"].get(k) or {}).get("value")} for k in out["differing"]}
                from . import job_trust
                said, before_rec = ol.get("said") or {}, rec
                if said:
                    template_fill.set_talk_edited(said)             # a row changed in conversation keeps that mark through the rewrite
                try:
                  with job_trust.active():                           # a thread-wide trust the check job already runs inside (job_queue); it is not bound to a file. The tie to this one file comes from the sha and same-name checks (_unchanged, newp != path); the permission gate is still asked
                    _r, _v, _o, _m = open_loop.write_filled(w, str(template), stem, roots, ol.get("deal_keys") or [],
                                                            ol.get("paper_names") or [p.name for p in papers], gated=gated, before_write=before_write,
                                                            out_dir=path.parent, twin_root=ol.get("twin_root") or None, keep=keep, open_rows=notes)
                finally:
                    if said:
                        template_fill.set_talk_edited(None)
                    wr = template_fill.take_written()
                    if not wr:
                        template_fill._OWN.pop(str(path), None)
                        if clear_written:
                            clear_written()
                if not wr:
                    return failed("the check found %d row%s to correct and could not write %s: %s" % (len(res["to_correct"]), "" if len(res["to_correct"]) == 1 else "s",
                                  "it" if len(res["to_correct"]) == 1 else "them", re.sub(r"\s+", " ", str(_r))[:120]))
                res["to_correct"] = None
                if note_written:
                    note_written(str(wr.get("name") or ""))
                newp = Path(wr["out_dir"]) / wr["name"]
                if newp != path:
                    return failed("the corrected draft was written under another name (%s); the first stays as it was" % wr["name"])
                open_loop._patch_record(wr, w, str(ol.get("goal") or ""), template, extra={k: ol.get(k) for k in ("papers", "roots", "output_name", "deal_keys", "paper_names", "twin_root", "said")})
                rec = review_call.load_record(path) or {}
                if said and before_rec.get("talk_edit"):
                    rec["talk_edit"] = before_rec["talk_edit"]
                    review_call._save_record(path, rec)
                ol = rec.get("open_loop") or {}
                res["rec"] = rec
        oc = outcome_record(out, status, open_keys)
        res.update(status=status, open_keys=open_keys, reasons=reasons, oc=oc)
        stopped()
        if status == "CHECKED":
            _unchanged(path, ol)
            res["file"] = clear_draft(path, rec, counts(out), oc, today)
        else:
            rec["open_check"] = oc
            review_call._save_record(path, rec)
    except Changed as exc:
        res["changed"] = True
        return failed(str(exc)[:160])
    except CheckFailed as exc:
        return failed(str(exc)[:160])
    except Exception as exc:  # noqa: BLE001
        res["crashed"] = True
        return failed("%s: %s" % (type(exc).__name__, str(exc)[:120]))
    return res


def to_page(jid: str, name: str, state: str, why: str = "", open_rows=(), checked_file: str = "") -> None:
    """The check's state as one step of the job's work page: pending | not_made | open | passed. The page never guesses it."""
    try:
        from . import job_queue
        job_queue.work("step", jid, tool="open_check", args={"deliverable": name}, result="",
                       detail={"deliverable": name, "state": state, "why": why, "open_rows": list(open_rows), "checked_file": checked_file})
    except Exception:  # noqa: BLE001 - the page is never worth a failed check
        pass


def step(job: dict):
    """The judge job's step for a draft the open loop wrote (job args carry open_check): -> {'result', 'line'}."""
    from . import brain_signal, helpers_call, job_queue, judge_call, review_call, review_ledger
    a = job.get("args") or {}
    name, out_dir = str(a.get("name") or ""), Path(str(a.get("out_dir") or ""))
    path = out_dir / name
    spoken = judge_call._speakable(name)
    jid = str(job.get("id") or "")
    if not path.is_file():
        judge_call._log(name, "file gone")
        to_page(jid, name, "not_made", "the file is no longer there")
        return {"result": "the file is no longer there", "line": ""}
    try:
        from . import privacy_calls
        privacy_calls.note_open("review_deliverable", {})
    except Exception:  # noqa: BLE001
        pass
    try:
        url, model = helpers_call.brain_endpoint()                  # loopback only, or it raises
    except Exception:  # noqa: BLE001
        judge_call._log(name, "check could not be made")
        to_page(jid, name, "not_made", "there is no brain on this machine")
        return {"result": "the check could not be made: no brain on this machine", "line": "The file %s stays a draft: the check could not be made." % spoken}

    def before():
        job_queue.gate_wait("open check")

    def post(body, timeout=None):
        with brain_signal.working("job"):
            return open_loop.post_json(url, body, timeout)

    def before_write():
        if not job_queue.begin_write(jid):
            raise Cancelled("cancelled before the write")
    lim = float(job.get("limit_s") or job_queue.DEFAULT_LIMIT_S)
    used0 = max(0.0, time.time() - float(job.get("started") or time.time()) - float(job.get("waited_s") or 0))
    cancelled = (lambda: job_queue.is_cancelling(job)) if hasattr(job_queue, "is_cancelling") else None
    with review_call.trusted():
        r = run_for_draft(path, url=url, model=model, post=post, before=before, budget_s=open_loop.DEADLINE_SHARE * lim - used0, waited=job_queue.waited_total,
                          is_cancelled=cancelled, gated=True, run_calc=open_loop._calc_runner(True), note_open=open_loop.make_note_open(),
                          note_read=lambda p, t: review_ledger.note_read({"path": str(p)}, t or "ok"), before_write=before_write,
                          note_written=lambda nm: job_queue.note_written(jid, nm), clear_written=lambda: job_queue.clear_written(jid))
    oc, f = r["oc"], r["file"]
    cn = oc.get("counts") or {}
    cnt = {"rows_differing": len(oc.get("rows_differing") or []), "rows_settled": len(oc.get("rows_settled") or []),
           "rows_unsettled": len(oc.get("rows_unsettled") or []), "passes": len(oc.get("passes") or {})}
    if r["failed"]:
        judge_call._log(name, "check could not be made", **cnt)
        why = "something went wrong inside the check" if r.get("crashed") else r["failed"]
        if r.get("to_correct") and not r["changed"]:
            why = "rows to correct were found and could not be written"
        to_page(jid, name, "not_made", why)
        if r["changed"]:
            return {"result": "the check did not touch the file: %s" % r["failed"],
                    "line": "The file %s was changed after it was made, so the check did not touch it. A new check can be asked for." % spoken}
        if r.get("to_correct"):
            n = len(r["to_correct"])
            return {"result": "the check could not be made: %s" % r["failed"],
                    "line": "The check found %d row%s to correct in %s and could not write %s, so it stays a draft; what it found is kept in its record." % (
                        n, "" if n == 1 else "s", spoken, "it" if n == 1 else "them")}
        return {"result": "the check could not be made: %s" % r["failed"], "line": "The file %s stays a draft: the check could not be made." % spoken}
    if r["status"] == "CHECKED":
        judge_call._log(name, "CHECKED", **cnt)
        to_page(jid, name, "passed", checked_file=f)
        return {"result": "CHECKED: %s; wrote %s" % (counts_say(cn), f),
                "line": "Done. The file %s is checked: %s." % (judge_call._speakable(f), counts_say(cn))}
    k = len(r["open_keys"])
    judge_call._log(name, "FAILED", flags=k, **cnt)
    to_page(jid, name, "open", "; ".join(r["reasons"])[:300], r["open_keys"])
    named = " (%s)" % rows_say([row_label(r["rec"], x) for x in r["open_keys"]]) if open_loop.on() and r["open_keys"] else ""   # b31 12-29: by name
    return {"result": "OPEN: %s; stays a draft; %s" % (_plural(k), "; ".join(r["reasons"])[:600]),
            "line": "The check found %s open in %s%s, so it stays a draft. %s" % (_plural(k), judge_call._speakable(f), named, ("The papers do not state %d; two passes agreed at once on %d, and %d were settled two of three; %d name a paper of the job and %d give working." % (
                cn.get("not_stated", 0), cn.get("agreed_at_once", 0), cn.get("settled", 0), cn.get("names_paper", 0), cn.get("gives_working", 0))) if cn else "")}


def _same_open_check(name: str, out_dir: str) -> str:
    """The id of a check already queued or running for this file (a second hand-off must not queue a second one), else ''."""
    from . import job_queue
    for j in job_queue._all():
        a = j.get("args") or {}
        if j.get("kind") == "judge" and a.get("open_check") and a.get("name") == str(name) and a.get("out_dir") == str(out_dir) and j.get("state") in ("queued", "running"):
            return str(j.get("id") or "")
    return ""


def enqueue(name: str, out_dir: str):
    """File the check of one open-loop DRAFT on the judge's own queue kind (same queue, Priority and pause): the job id, or None. A check already
    queued or running for the file is that job's id (never a second); a draft that already has its checked copy gets none."""
    from . import job_queue, judge_call, review_stamp
    if not judge_call.on() or not judge_call._is_user():
        return None
    try:
        again = _same_open_check(name, out_dir)
        if again:
            return again
        if (Path(out_dir) / review_stamp.tag_name(str(name), "CHECKED")).exists():
            return None
        return job_queue.enqueue("judge", {"name": str(name), "out_dir": str(out_dir), "open_check": True},
                                 ["Check %s with a second pass" % judge_call._speakable(name)], limit_s=job_queue.DEFAULT_LIMIT_S,
                                 title="check of %s" % judge_call._speakable(name))
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ a fix asked in conversation (b31 12-29)
def _list_fixed(out_dir: Path, name: str, new: dict):
    """For a write the talk road did not apply to a named list: the newest list of the same template, when the open loop made it and the new
    record names no paper read outside that list's own (a list made from other papers is a new list, not a fix); else None."""
    from . import job_chain, review_call
    tpl = str(new.get("template_path") or "")
    own = review_call.record_path(out_dir / name).name
    best = None
    for p in sorted(out_dir.glob("*.review.json")):
        if p.name == own:
            continue
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict):
            continue
        made = {job_chain.rec_template(rec), str(rec.get("working_copy") or ""), str(out_dir / str(rec.get("output") or "-"))}
        if tpl and tpl in made and (best is None or float(rec.get("made_at") or 0) > float(best.get("made_at") or 0)):
            best = rec
    ol = (best or {}).get("open_loop") or {}
    if not ol.get("papers"):
        return None
    known_full, known_bare = set(), set()
    for x in list(ol["papers"]) + [tpl, ol.get("template") or ""]:
        sx = str(x or "").strip()
        if not sx:
            continue
        px = Path(sx)
        if px.name == sx:
            known_bare.add(px.name)
        else:
            try:
                known_full.add(os.path.normpath(str(px.resolve())))
            except OSError:
                known_full.add(os.path.normpath(sx))
    for r in new.get("reads") or []:
        if not isinstance(r, dict) or r.get("own_output"):
            continue
        sr = str(r.get("path") or "").strip()
        if not sr:
            continue
        pr = Path(sr)
        if pr.name == sr:
            if pr.name not in known_bare:
                return None
        else:
            try:
                full = os.path.normpath(str(pr.resolve()))
            except OSError:
                full = os.path.normpath(sr)
            if full not in known_full and pr.name not in known_bare:
                return None
    return best


def _said_items(items: dict, full: dict | None, values: dict, changed: list) -> dict:
    """The answers of the list that was fixed, whole where they are kept, with each changed row's answer replaced by the value now in the file.
    An unchanged row cut at 600 chars whose whole answer is missing or mismatched is omitted so check() fails closed."""
    from . import job_chain
    out = {}
    changed_set = set(changed)
    for k, v in (items or {}).items():
        if not isinstance(v, dict) or k in changed_set:
            continue
        f = (full or {}).get(k)
        if isinstance(f, dict) and str(f.get("value") or "")[:600] == str(v.get("value") or ""):
            out[k] = f
        elif len(str(v.get("value") or "")) < 600:
            out[k] = v
    for k in changed:
        v = str(values.get(k) or "")
        out[k] = {"value": v, "how": "not stated" if v == job_chain.NOT_STATED else SAID_HOW, "source": SAID_SOURCE, "work": ""}
    return out


def carry_talk_fix(name: str, out_dir, parent: dict | None = None) -> bool:
    """A talk turn's fill_template wrote `name`. When it fixes a list the open loop wrote, its record inherits that list's open_loop block, so
    the routing that is already there (judge_call.enqueue_for, review_deliverable) holds it to the open-loop check and never to the row review.
    parent: the record of the list the talk road applied the call to; None = the road applied it to none. -> True when the record was marked."""
    from . import job_chain, review_call
    out_dir = Path(str(out_dir))
    path = out_dir / str(name)
    new = review_call.load_record(path)
    if not new or new.get("open_loop"):
        return False
    if parent is None:
        parent = _list_fixed(out_dir, str(name), new)
    pol = (parent or {}).get("open_loop") or {}
    if not pol.get("papers"):
        return False
    for tk in ("source_template", "working_copy"):
        if parent.get(tk) and not new.get(tk):
            new[tk] = parent[tk]
    new["open_loop"] = {"papers": pol["papers"]}              # the mark first: whatever fails below leaves a draft the old review never touches
    review_call._save_record(path, new)
    try:
        before = {str(f.get("name")): str(f.get("value") or "") for f in parent.get("fields") or [] if isinstance(f, dict) and f.get("name")}
        after = {str(f.get("name")): str(f.get("value") or "") for f in new.get("fields") or [] if isinstance(f, dict) and f.get("name")}
        changed = [k for k in dict.fromkeys(list(after) + list(before)) if not job_chain._same_cell(after.get(k, ""), before.get(k, ""))]
        changed_set = set(changed)
        src_items = pol.get("items") or {}
        parent_name = Path(str(parent.get("draft") or parent.get("output") or "")).name
        parent_full = open_loop.load_full_items(out_dir / parent_name) if parent_name else None
        items = _said_items(src_items, parent_full, after, changed)
        ol = {k: v for k, v in pol.items() if k not in ("items", "sha256", "whole_answers_saved")}
        if new.get("working_copy"):
            ol["twin_root"] = str(Path(str(new["working_copy"])).parent)
        ol["items"] = {k: {kk: str(v.get(kk) or "")[:600] for kk in open_loop.FULL_KEYS}
                       for k, v in {**src_items, **items}.items() if isinstance(v, dict)}
        if pol.get("whole_answers_saved") is False and any(
            k not in changed_set and isinstance(v, dict) and len(str(v.get("value") or "")) >= 600 for k, v in src_items.items()
        ):
            ol["whole_answers_saved"] = False
        day = datetime.date.today().isoformat()
        ol["said"] = dict(pol.get("said") or {}, **{k: day for k in changed})
        if ol.get("asked"):
            ol["asked"] = sorted(set(ol["asked"]) | set(changed))
        if ol.get("unplaced"):
            ol["unplaced"] = [k for k in ol["unplaced"] if k not in changed]
        whole = open_loop.full_items_path(path)
        tmp = whole.with_name(whole.name + ".tmp")
        tmp.write_text(json.dumps(items, indent=1), encoding="utf-8")
        os.replace(tmp, whole)
        ol["sha256"] = open_loop.sha_of(path)
        new["open_loop"] = ol
        review_call._save_record(path, new)
    except Exception as exc:  # noqa: BLE001 - the bare mark stands: the check says it cannot be made, and the file stays a DRAFT
        try:
            from . import judge_call
            office = judge_call._office()
        except Exception:  # noqa: BLE001
            office = True
        shown = "a draft" if office else path.name
        logging.getLogger(__name__).warning("talk fix: %s could not be prepared for the check (%s)", shown, type(exc).__name__)
    return True


def row_label(rec: dict, key: str) -> str:
    """The row's name as the list's own mark prints it ('* Label: ...'), else the field's name in words."""
    f = next((x for x in (rec or {}).get("fields") or [] if isinstance(x, dict) and str(x.get("name")) == str(key)), {})
    return str(f.get("footnote") or "").lstrip("* ").split(":", 1)[0].strip() or str(key).replace("_", " ")


def rows_say(labels: list) -> str:
    return ", ".join(labels[:10]) + (" and %d more" % (len(labels) - 10) if len(labels) > 10 else "")


def state(rec: dict, out_dir=None) -> tuple | None:
    """(b31 12-29) The one reading of the check's record for every line that states a list's check: (kind, file, open row names, kept row
    names), kind = checked | running | not run | failed | open | draft. None at switch 0 or for a list the open loop did not write (that line
    then says what it always said). out_dir: the outputs folder, to see a queued check and the checked copy; None = from the record alone."""
    from . import review_stamp
    rec = rec if isinstance(rec, dict) else {}
    ol = rec.get("open_loop") if isinstance(rec.get("open_loop"), dict) else {}
    if not open_loop.on() or not ol.get("papers"):
        return None
    name = str(rec.get("draft") or rec.get("output") or "")
    oc = rec.get("open_check") if isinstance(rec.get("open_check"), dict) else {}
    raw_open = oc.get("rows_open") if isinstance(oc.get("rows_open"), (list, tuple)) else []
    rows = [row_label(rec, k) for k in raw_open]
    if out_dir is not None and _same_open_check(name, str(out_dir)):
        kind = "running"
    elif ((Path(str(out_dir)) / review_stamp.tag_name(name, "CHECKED")).exists() if out_dir is not None
          else str(rec.get("status") or "").startswith(("CHECKED", "DRAFT (checked copy"))):
        kind = "checked"
    elif not oc:
        kind = "not run"
    elif oc.get("pass_failed"):
        kind = "failed"
    else:
        kind = "open" if rows else "draft"
    raw_said = ol.get("said") if isinstance(ol.get("said"), dict) else {}
    return kind, name, rows, [row_label(rec, k) for k in sorted((str(k) for k in raw_said))]


def still_open(rec: dict, out_dir, changed: list) -> str:
    """The rows the check left open that a call did not change, as one sentence to follow the state; '' when the check left none open."""
    st = state(rec, out_dir)
    if st is None or st[0] != "open":
        return ""
    left = [row_label(rec, k) for k in (rec.get("open_check") or {}).get("rows_open") or [] if str(k) not in changed]
    return " Still open and not changed by this call: %s." % rows_say(left) if left else ""


def talk_state(rec: dict, out_dir) -> str | None:
    """state() as the sentences of the talk road's answers; None where state() is None."""
    from . import review_stamp
    st = state(rec, out_dir)
    if st is None:
        return None
    kind, name, rows, kept = st
    say = {"running": "The check of %s has not finished. It is a DRAFT." % name,
           "checked": "The check cleared %s; its checked copy is %s." % (name, review_stamp.tag_name(name, "CHECKED")),
           "not run": "%s has not been checked. It is a DRAFT." % name,
           "failed": "The check of %s could not be made. It is a DRAFT." % name,
           "open": "The check left %s of %s open: %s. It is a DRAFT." % (_plural(len(rows)), name, rows_say(rows)),
           "draft": "%s is still a DRAFT after the check." % name}[kind]
    if kept:
        say += " Changed in conversation and kept as written: %s." % rows_say(kept)
    return say


# ------------------------------------------------------------------ the talk tool on an open-loop draft (b31 12-28)
_ANSWERED: dict = {}               # (file, outcome) -> True: the tool already told the person this outcome once; a second call on it asks for a new check
ROW_SAY_CAP = 700


def _check_jobs(name: str, out_dir: str) -> list:
    from . import job_queue
    return [j for j in job_queue._all() if j.get("kind") == "judge" and (j.get("args") or {}).get("open_check")
            and (j.get("args") or {}).get("name") == str(name) and (j.get("args") or {}).get("out_dir") == str(out_dir)]


def _row_lines(rec: dict, keys: list) -> list:
    byname = {str(f.get("name")): f for f in rec.get("fields") or [] if isinstance(f, dict)}
    out = []
    for k in keys:
        f = byname.get(str(k)) or {}
        note = re.sub(r"\s+", " ", str(f.get("footnote") or "")).strip().lstrip("* ").strip()
        out.append(note[:ROW_SAY_CAP] if note else "%s: no answer is kept in the record" % str(k).replace("_", " "))
    return out


def answer_for_tool(name: str, out_dir) -> str:
    """What review_deliverable says for a draft the open loop wrote: the check's own record in plain words; the old row review is never run and
    the draft's old review record is never written. A second call on an outcome already told, with no check queued or running and the draft
    unchanged, queues the check again (never more than the old review's own limit). -> text for the brain."""
    from . import job_queue, judge_call, review_call, review_stamp
    out_dir = Path(str(out_dir))
    path = out_dir / str(name)
    spoken = judge_call._speakable(name)
    rec = review_call.load_record(path) or {}
    ol = rec.get("open_loop") or {}
    oc = rec.get("open_check") or {}
    live = _same_open_check(name, str(out_dir))
    if live:
        st = next((j.get("state") for j in _check_jobs(name, str(out_dir)) if str(j.get("id")) == live), "queued")
        return ("The check of %s has not finished: it is %s. The file is a DRAFT until it does. Say so; do not check it any other way." % (
            spoken, "running" if st == "running" else "queued"))
    chk = path.with_name(review_stamp.tag_name(path.name, "CHECKED"))
    if chk.exists() or str(rec.get("status") or "").startswith("DRAFT (checked copy"):
        cn = oc.get("counts") or {}
        try:
            stamp = review_stamp.read_stamp(chk) if chk.exists() else ""
        except Exception:  # noqa: BLE001
            stamp = ""
        return "CHECKED. %s is checked: %s. The checked file is %s (the draft stays)." % (
            spoken, stamp or (counts_say(cn) if cn else "the check cleared every row"), chk.name)
    key = (str(path), json.dumps(oc, sort_keys=True))
    again = bool(_ANSWERED.get(key))
    _ANSWERED[key] = True
    if not oc:
        jid = enqueue(name, str(out_dir))
        return ("No check of %s has been made yet; one is %s. The file is a DRAFT until it finishes." % (spoken, "queued now" if jid else "not available now (the check is off or not for this person)"))
    changed = False
    try:
        _unchanged(path, ol)
    except Changed:
        changed = True
    except Exception:  # noqa: BLE001
        changed = True
    tail = ""
    if again:
        n_done = len([j for j in _check_jobs(name, str(out_dir)) if j.get("state") not in ("queued", "running")])
        if changed:
            return ("%s was changed after the job made it (a person changed rows), so it stays a DRAFT for the person's approval; a new check "
                    "is not run on it. A new job is needed for a new check." % spoken)
        if n_done >= review_call.MAX_REVIEWS:
            return "%s was checked %d times and is still a DRAFT, so no further check runs. Say in one plain sentence that it is a draft and which rows are open." % (spoken, n_done)
        jid = enqueue(name, str(out_dir))
        if jid:
            return "A new check of %s is queued. The file is a DRAFT until it finishes." % spoken
        tail = " A new check could not be queued."
    fail = str(oc.get("pass_failed") or "")
    if fail:
        return "The check of %s could not be made: %s. The file stays a DRAFT. A new check can be asked for.%s" % (spoken, fail, tail)
    keys = list(oc.get("rows_open") or [])
    cn = oc.get("counts") or {}
    if not keys:
        return "NOT CHECKED: %s is still a DRAFT after the check. %s%s" % (spoken, counts_say(cn) if cn else "", tail)
    agreed = int(cn.get("agreed_at_once", 0)) + int(cn.get("settled", 0)) + int(cn.get("not_stated", 0))
    rows = "\n".join("- %s" % x for x in _row_lines(rec, keys))
    return ("NOT CHECKED: %s is still a DRAFT. Two independent passes agreed on %d rows and %s open; the file cannot be marked checked until the person decides them.\n%s\n"
            "These rows are for the person to decide; ask which answer to keep, do not choose.%s" % (
                spoken, agreed, _plural(len(keys)) + (" is" if len(keys) == 1 else " are"), rows, tail))
