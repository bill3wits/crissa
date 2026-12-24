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


def save_facts(jid: str, results: list) -> int:
    docs, n = [], 0
    for r in results or []:
        facts = [{"fact": f.get("fact", ""), "figure": f.get("figure", ""), "place": f.get("place", ""),
                  "file": f.get("file") or r.get("file") or "",
                  **({"kind": f["kind"]} if f.get("kind") else {}), **({"cut": True} if f.get("cut") else {})} for f in (r.get("facts") or [])]
        n += len(facts)
        docs.append({"file": r.get("file") or r.get("document") or "", "facts": facts,
                     "calcs": [{"label": c.get("label", ""), "result": str(c.get("result") or "")[:300]} for c in (r.get("calcs") or [])],
                     "not_found": list(r.get("not_found") or [])[:12], "error": str(r.get("error") or "")[:160]})
    p = _side(jid)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"docs": docs, "sums": [], "values": {}}), encoding="utf-8")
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


def _facts_text(d: dict, deal_by_name: dict | None = None) -> str:
    """deal_by_name (a compare): {document file name: its deal's folder}, so each DOCUMENT line names its deal first."""
    lines = []
    for doc in d.get("docs") or []:
        f = Path(str(doc.get("file") or "?")).name
        lines.append("DOCUMENT %s" % ("%s/%s" % (deal_by_name.get(f) or "?", f) if deal_by_name is not None else f))
        for f in doc.get("facts") or []:
            lines.append("- %s = %s [%s]" % (f.get("fact"), f.get("figure") or "(no figure)", f.get("place")))
        for c in doc.get("calcs") or []:
            lines.append("- worked out: %s -> %s" % (c.get("label"), c.get("result")))
        if doc.get("not_found"):
            lines.append("- not found: %s" % "; ".join(doc["not_found"]))
    for s in d.get("sums") or []:
        lines.append("- SUM %s -> %s" % (s.get("label"), s.get("result")))
    t = "\n".join(lines)
    return t[:MAX_FACT_CHARS] + ("\n[cut]" if len(t) > MAX_FACT_CHARS else "")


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
def _ask(system: str, user: str, *, label: str, max_tokens: int = 2500) -> dict:
    from . import helpers_call, job_queue
    try:
        job_queue.gate_wait(label)                               # never while she speaks or a reply is in flight
    except Exception:  # noqa: BLE001
        pass
    tmo = float(os.environ.get("CRISSA_JOB_CHAIN_ASK_S", "240") or 240)
    o = None
    for attempt in (0, 1):                                       # one answer that is not one JSON object is asked once more, never ends the job
        reply = helpers_call.ask_brain([{"role": "system", "content": system},
                                        {"role": "user", "content": user if not attempt else user + "\n\nYour last answer was not one JSON object. Reply with the ONE JSON object only."}],
                                       timeout=tmo, max_tokens=max_tokens)
        o = helpers_call._json_obj(reply)
        if o is not None:
            return o
    raise ValueError("the brain's answer could not be read")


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
    return FILL_SYSTEM.replace(_FILL_KINDS, _FILL_KINDS_VIEW, 1) if on and _FILL_KINDS in FILL_SYSTEM else FILL_SYSTEM


def _not_given(v: str) -> bool:
    try:
        from . import job_hold
        return bool(job_hold.is_not_in_documents(v))
    except Exception:  # noqa: BLE001
        return not str(v).strip()


def _payment_disagrees(c: dict, d: dict) -> str:
    """'' = fine. A calculation that takes an annual debt service takes the Annual Debt Service of a mortgage SUM of this job (the job's
    own or a helper's), or a figure a document states. 12-19, four rehearsals in eleven: loan times rate, the interest alone, went into the
    coverage and the return, and the check cleared the file because each sum was right arithmetic. A job whose mortgage SUMS give two
    payments (two loans) is left alone; so is a loan a fact calls interest-only."""
    try:
        from . import review_call
        a = c.get("args") if isinstance(c.get("args"), dict) else {}
        got = a.get("annual_debt_service")
        if got in (None, ""):
            return ""
        gv = float(str(got).replace(",", "").replace("$", ""))
        results = [str(sm.get("result") or "") for sm in d.get("sums") or []]
        for doc in d.get("docs") or []:
            results += [str(x.get("result") or "") for x in doc.get("calcs") or [] if isinstance(x, dict)]
        pays = set()
        for res in results:
            m = re.search(r"Monthly Payment:.*?Annual Debt Service:\s*\$?([\d,]+(?:\.\d+)?)", res)
            if m:
                pays.add(m.group(1).replace(",", ""))
        if len(pays) > 1:
            return ""
        if len(pays) == 1:
            pay = float(next(iter(pays)))
            if abs(gv - pay) <= 0.5:
                return ""
            return "annual_debt_service %s is not the Annual Debt Service the mortgage SUM gives (%s): use the mortgage SUM's figure" % (
                got, review_call._commas("%.2f" % pay))
        facts = [f for doc in d.get("docs") or [] for f in doc.get("facts") or [] if isinstance(f, dict)]
        if any(re.search(r"interest[- ]only", "%s %s" % (f.get("fact") or "", f.get("quote") or ""), re.I) for f in facts):
            return ""
        for f in facts:                                   # a document states the debt service itself
            for v, dd, raw in review_call.numbers(str(f.get("figure") or "")):
                if abs(v - gv) <= 0.5:
                    return ""
        return ("annual_debt_service %s comes from no mortgage SUM and no document states it: run mortgage first (principal, annual_rate_pct, "
                "years = the amortization period) and use its Annual Debt Service" % got)
    except Exception:  # noqa: BLE001 - never worse than no rule
        return ""


def _inputs_without_source(c: dict, d: dict) -> list:
    """The inputs of a requested calculation that are neither a figure of a checked fact nor of an earlier SUM (a divisor or a calendar
    number is not a figure). The judge refuses such a calculation afterwards; here it is refused before it is run and kept."""
    try:
        from . import review_call
        args = dict(c.get("args") if isinstance(c.get("args"), dict) else {}, action=str(c.get("action") or ""))
        doc, calc = _source_numbers(d)
        have = doc + calc
        bad = []
        for v, dd, raw in review_call.calc_inputs(args):
            if abs(v) in review_call.UNIT_CONSTANTS and float(v).is_integer():
                continue
            if not any(review_call._match(v, dd, raw, sv, sd, sr) for sv, sd, sr in have):
                bad.append(raw)
        return bad
    except Exception:  # noqa: BLE001
        return []


def _gated_fill(a: dict, roots=None) -> str:
    """fill_template through the same gate as her own calls (one road, a second caller like the helpers' calculator):
    the gate is asked first, every time; a refusal is the answer."""
    from . import template_fill
    try:
        from . import tool_gate_call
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
FILL_WHOSE = ("A fact states what its own document says about whoever its words name: what a party says it carries, does or promises on its own "
              "account is that party's own statement. A field about the terms of a draft takes the draft's terms and the standard they are measured "
              "against; a party's own statement about itself is neither, so it stays out of that field. A field that asks for a party's own answer "
              "takes that party's own statement. ")


def fill_rules(template: str = "", roots=None, env=None) -> str:
    """The fill instruction's two further sentences (CRISSA_FILL_ROW_CELLS): where a field's row has printed cells, and whose a fact is.
    '' for a template with no table row that has printed cells (an underwriting summary, a memo): its instruction is the one of before."""
    return (" " + FILL_PRINTED + FILL_WHOSE) if row_cells_on(env) and printed_cells(template, roots) else ""


def printed_user_line(template: str, roots=None) -> str:
    t = printed_cells_lines(template, roots)
    return ("PRINTED CELLS OF THE TABLE ROWS (the template's own text, already in the file):\n%s\n\n" % t) if t else ""



def _placeholders(template: str, roots=None) -> list:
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
    a text field (a summary, a risk list) is the fill's, never a sum's."""
    out = []
    for f in uncovered_fields(fields, labels, d):
        toks = set(_tok("%s %s" % ((labels or {}).get(f) or "", f)))
        if toks & _DERIVED_WORDS:
            out.append(f)
    return out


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
    r = helpers_call._run_calc(c)
    if not r:
        return None, None
    res = str(r.get("result") or "")[:300]
    label = r.get("label", "")
    if res.startswith(_NO_RUN):
        return None, (label or "calculation", res[:120])
    return {"label": label, "result": res, "_run": r}, None


def step_sums(job: dict) -> dict:
    jid, args = job["id"], job.get("args") or {}
    d = _load(jid)
    if not d.get("docs"):
        raise ChainStop("The sums could not be run: the helpers' facts were not kept for this job.")
    cmp_ = is_compare(args)
    fields = _placeholders(template_of(args), _roots(args))
    head = _deals_head(args) if cmp_ else ""
    ran = 0
    failed: dict = {}                                    # label -> why: a calculation the calculator refused is NOT a sum; it is asked for again
    for rnd in range(MAX_SUM_ROUNDS):
        ask = "%sFIELDS: %s\n\n%s" % (head, fields_line(fields, template_of(args), _roots(args)), _facts_text(d, _deal_map(args) if cmp_ else None))
        ask += uncovered_line(fields, field_labels(template_of(args), _roots(args)), d)
        if failed:
            ask += ("\n\nDID NOT RUN (the calculator refused them): " + "; ".join("%s: %s" % (k, v) for k, v in failed.items()) +
                    ". Give each again with arguments that are figures of a fact or of a SUM listed above; a calculation that needs the "
                    "result of another goes in a later round, after that SUM is listed.")
        try:
            o = _ask(SUMS_SYSTEM, ask, label="sums-%s" % jid, max_tokens=2600)
        except Exception as exc:  # noqa: BLE001
            raise ChainStop("The sums could not be run: %s." % (str(exc)[:100] or type(exc).__name__))
        calcs = [c for c in (o.get("calcs") or []) if isinstance(c, dict)][:MAX_CALCS]
        if not calcs:
            if derived_uncovered(fields, field_labels(template_of(args), _roots(args)), d):
                continue                                  # derived fields are still stated by no sum: ask again, naming them
            break
        for c in calcs:
            r, why = _run_guarded_calc(c, d)
            if why:
                failed[why[0]] = why[1]
                continue
            if r is None:
                continue
            label = r.get("label", "")
            failed.pop(label, None)
            d.setdefault("sums", []).append({"label": label, "result": r["result"]})
            ran += 1
            _work_sum(jid, c, r["_run"])
        _store(jid, d)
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


def prefer_calculations(values: dict, fields: list, labels: dict, d: dict) -> list:
    """A derived field takes the job's own calculation over a document's claim of the same figure: where a SUM's result names a value for
    a calculated field (a ratio, a coverage, a return, a payment) and the field says something else (a quoted figure, or Not stated), the sum's
    value is written. [{field, was, now, sum}] of what was changed, and the document's figure goes into the text field about risks or
    discrepancies. The calculator's own named values decide, never a deal's names."""
    from . import review_call
    changed = []
    named = [(n, v, r, review_call.concepts(n)) for n, v, r in sum_values(d)]
    for f in fields:
        toks = set(_tok("%s %s" % ((labels or {}).get(f) or "", f)))
        if not (toks & _DERIVED_WORDS):
            continue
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


def step_fill(job: dict) -> dict:
    jid, args = job["id"], job.get("args") or {}
    d = _load(jid)
    if not d.get("docs"):
        raise ChainStop("The template could not be filled: the helpers' facts were not kept for this job.")
    template = template_of(args)
    cmp_ = is_compare(args)
    roots = _roots(args)
    fields = _placeholders(template, roots)
    head = _deals_head(args) if cmp_ else ""
    try:
        o = _ask(COMPARE_SYSTEM if cmp_ else fill_system() + fill_rules(template, roots), "%sFIELDS: %s\n\n%s%s" % (head, fields_line(fields, template, roots), "" if cmp_ else printed_user_line(template, roots), _facts_text(d, _deal_map(args) if cmp_ else None)),
                 label="fill-%s" % jid, max_tokens=3000)
    except Exception as exc:  # noqa: BLE001
        raise ChainStop("The template could not be filled: %s." % (str(exc)[:100] or type(exc).__name__))
    got = o.get("values") if isinstance(o.get("values"), dict) else {}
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
    overrides = [] if cmp_ else prefer_calculations(values, fields, field_labels(template, roots), d)
    _answered = {f for f in fields if values.get(f) != NOT_STATED}   # what the fill answered: a value the source check then drops is a missing FACT, never a remark
    if source_check_on() and not cmp_:
        d["printed_text"] = printed_cells_lines(template, roots)
        values, origins, dropped = _trace_and_repair(d, values, fields, head, cmp_, args, jid)
    blank: list = []
    rmode = remark_mode()
    if not cmp_ and rmode != "0":
        _no_ans = [f for f in fields if values.get(f) == NOT_STATED and f not in _answered]
        if _no_ans:
            blank = _remark_fields(jid, args, template, roots, _no_ans)
    if blank and rmode == "1":
        for f in blank:
            values[f] = ""
            origins.pop(f, None)
    from . import tool_gate_call, template_fill
    a = {"template_path": template, "output_name": output_name(args), "values": values}
    try:
        stop = tool_gate_call.decide_call(template_fill.NAME, a, "user")
    except Exception:  # noqa: BLE001
        stop = "NOT DONE: the permission check could not be loaded"
    if stop is not None:
        raise ChainStop("The template could not be filled: %s" % str(stop)[:140])
    from . import review_ledger
    review_ledger.declare_deals(_deal_keys(args))                # the deliverable's deals are the job's, not a guess from read order
    template_fill.set_origins(origins)                           # each value's origin goes into the draft's record
    template_fill.set_blank_ok(set(blank) if (blank and rmode == "1") else None)       # code's word, never an argument the brain can pass
    try:
        res = _gated_fill(a, roots)
    finally:
        review_ledger.clear_declared()
        template_fill.set_origins(None)
        template_fill.set_blank_ok(None)
    w = template_fill.take_written()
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
    line = ("Done: the %s is filled as a draft%s; the checker is on it." % (name, ns_say)
            if queued else
            "Done: the %s is filled as a draft%s; the checker could not be queued, so it stays a draft." % (name, ns_say))
    src_note = (" No source for a figure in %s, so those read Not stated." % ", ".join(dropped[:6])) if dropped else ""
    blank_say = (", %d left blank (room for a remark)" % n_blank) if n_blank else ""
    return {"result": "Wrote %s (%d of %d fields filled, %d Not stated%s%s); checker job %s.%s" % (
        w["name"], len(fields) - n_ns - n_blank, len(fields), n_ns, (": " + "; ".join(ns_names["all"])) if n_ns else "", blank_say, queued or "not queued", src_note),
        "line": line}


# ------------------------------------------------------------------ every value traces to a fact or a sum (b30 12-18, fillroad)
SOURCE_ENV = "CRISSA_JOB_FILL_SOURCE_CHECK"


def source_check_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SOURCE_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _source_numbers(d: dict) -> tuple:
    """(document numbers, calculation numbers): the figures of the helpers' checked facts, and of the sums worked out by the calculator."""
    from . import review_call
    doc, calc = [], []
    for x in d.get("docs") or []:
        for f in x.get("facts") or []:
            doc += review_call.numbers("%s %s" % (f.get("fact", ""), f.get("figure", "")))
        for c in x.get("calcs") or []:
            calc += review_call.numbers("%s %s" % (c.get("label", ""), c.get("result", "")))
    for sm in d.get("sums") or []:
        calc += review_call.numbers("%s %s" % (sm.get("label", ""), sm.get("result", "")))
    doc += review_call.numbers(str(d.get("printed_text") or ""))      # b30 12-23: a figure the template itself prints in a row is a source, as a fact is
    return doc, calc


def _sig_numbers(value: str) -> list:
    """The figures of a value that need a source: not a year, and three digits or a mark ($ . %) with them."""
    import re as _re
    from . import review_call
    return [(v, dd, raw) for v, dd, raw in review_call.numbers(value)
            if not review_call._year(raw) and (len(_re.sub(r"\D", "", raw)) >= 3 or _re.search(r"[.%$]", raw))]


def _origin(value: str, doc, calc, facts_norm: str) -> tuple:
    """(origin, [untraced raw figures]): none | document | calculation | words."""
    from . import review_call
    if not str(value).strip() or str(value).strip().lower() == NOT_STATED.lower():
        return "none", []
    bad, via_calc = [], False
    for v, dd, raw in _sig_numbers(value):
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
        calcs = [c for c in (o.get("calcs") or []) if isinstance(c, dict)][:MAX_CALCS]
        rows = []
        for c in calcs:
            r, why = _run_guarded_calc(c, d)
            if r is None or why:
                continue                                   # refused or failed: dropped here, no second round
            row = {"label": r["label"], "result": r["result"], "repair": True}
            rows.append(row)
            if mode == "1":
                d.setdefault("sums", []).append(row)
                _work_sum(jid, c, r["_run"])
        if not rows:
            return doc, calc
        extra = []
        for row in rows:
            extra += review_call.numbers("%s %s" % (row["label"], row["result"]))
        calc2 = calc + extra if mode == "report" else _source_numbers(d)[1]
        kept = {}
        for f in list(bad):
            o2, untraced = _origin(values[f], doc, calc2, facts_norm)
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


def _trace_and_repair(d: dict, values: dict, fields: list, head: str, cmp_: bool, args: dict, jid: str) -> tuple:
    """Every figure of every value must be one of the helpers' checked figures or of a calculation. A value with a figure that is neither
    is given back to the brain ONCE with the figures named; what still has none reads Not stated. (values, {field: origin}, [dropped fields])."""
    from . import review_call
    doc, calc = _source_numbers(d)
    facts_norm = review_call._norm(_facts_text(d))
    org, bad = {}, {}
    for f in fields:
        org[f], untraced = _origin(values[f], doc, calc, facts_norm)
        if untraced:
            bad[f] = untraced
    if bad and not cmp_ and sum_repair_mode() != "0":
        doc, calc = _sum_repair(d, values, fields, bad, org, args, jid, doc, calc, facts_norm)
    if bad and not cmp_:
        ask = ("FIELDS: %s\n\n%s\n\nFIX THESE VALUES. Each has a figure that is in no fact and no SUM; write the value again with only figures "
               "copied as a fact or a SUM writes them, or without the figure, or Not stated.\n%s" % (
                   ", ".join(bad), _facts_text(d), "\n".join("- %s = %s (no source: %s)" % (f, values[f], ", ".join(b)) for f, b in bad.items())))
        try:
            o = _ask(fill_system(), ask, label="fixfill-%s" % jid, max_tokens=1500)
            got = o.get("values") if isinstance(o.get("values"), dict) else {}
            for f in list(bad):
                v = str(got.get(f) or "").strip()
                if v:
                    values[f] = v
                    org[f], untraced = _origin(v, doc, calc, facts_norm)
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

def field_brief(args) -> str:
    """The brain writes each helper's brief BEFORE it knows the template's fields, so a field its brief did not name (address, lender, a
    risk list) is never looked for. The fields' own names are added to every brief by code: each helper reports what ITS document states
    for any of them. '' when the job has no template or the template cannot be inspected."""
    try:
        fields = _placeholders(template_of(args), _roots(args))
    except Exception:  # noqa: BLE001
        return ""
    lab = field_labels(template_of(args), _roots(args))
    words = [(lab.get(f) or re.sub(r"[_.\s-]+", " ", f)).strip() for f in fields][:60]
    base = (" ALSO, for each of these template fields, report the fact this document states for it (the figure or words as the document "
            "writes them); a field this document does not state goes in not_found: " + "; ".join(w for w in words if w) + ".") if words else ""
    pc = printed_cells_lines(template_of(args), _roots(args)) if base else ""
    return base + (HELPER_PRINTED % pc if pc else "")


def _tok(s: str) -> list:
    return [t for t in re.split(r"[^a-z0-9]+", str(s or "").lower()) if t]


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
            return None
        return ("A whole template filled from documents runs as a background job (steadier, and the User can ask something else meanwhile): "
                "nothing was written in this turn. " + res)
    except Exception:  # noqa: BLE001
        return None


def start_fill_job(src: Path, output_name: str = "") -> str | None:
    """Start the filling job for a template and every document beside it (one road: helpers, sums, fill, judge). The start line, or None
    when it did not start (no documents beside it, the queue off, a refusal)."""
    try:
        from . import job_queue, local_docs
        root = next((r for r in local_docs._allowed_roots() if r == src.parent or r in src.parent.parents), None)
        docs = folder_docs(src)
        if root is None or not docs or not job_queue.on():
            return None
        job = {"kind": "helpers", "args": {
            "jobs": [{"document": str(q.relative_to(root)), "brief": "Every fact this document states that the template asks for.", "calculate": True}
                     for q in docs[:8]],
            "template": str(src.relative_to(root))}}
        if str(output_name or "").strip():
            job["args"]["output_name"] = str(output_name).strip()
        res = str(job_queue.run("start_background_job", job))
        return res if res.startswith("Started") else None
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
        for q in folder_docs(src):
            if q.resolve() not in have and len(items) < 8:
                items.append({"document": str(q.relative_to(root)), "brief": "Every fact this document states that the template asks for.", "calculate": True})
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
