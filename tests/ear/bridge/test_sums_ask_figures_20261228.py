"""28 Dec (build 31, CRISSA_SUMS_ASK_FIGURES 0 | 1; ships 0): THE SUMS RETRY STATES WHAT THE READING RECORDED FOR A REFUSED FIELD NAME.

Found in the Harborline fill: the brain gave the calculator the template's field KEYS ("loan_amount / 11250000"), the calculator refused them,
the retry named the refusal but showed no figure, and the brain answered with no calculations. At 1 the retry also states, as facts only, for each
refused operand that equals exactly a key of the field list, the fact lines the reading recorded for that field (the first ask's own lines) or
that no paper recorded a figure. Invented papers and figures only; a fake ask stands in for the brain, the calculator's refusal is stubbed."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import job_chain, sums_ask_figures as saf  # noqa: E402

ENV = "CRISSA_SUMS_ASK_FIGURES"
FIELDS = ["asking_price", "loan_amount", "ds_amort", "cap_rate", "notes_text", "ltv"]
LABELS = {"asking_price": "Asking price: Value", "loan_amount": "Loan amount: Value", "ds_amort": "Debt service: Value",
          "cap_rate": "Cap rate: Value", "notes_text": "Notes: Value", "ltv": "Loan to value: Value"}


def _d():
    return {"docs": [
        {"file": "flyer_demo.pdf", "facts": [{"fact": "Asking price", "figure": "$4,100,000", "place": "page 1", "field": "Asking price: Value"},
                                            {"fact": "Quoted occupancy", "figure": "94%", "place": "page 1", "field": "none"}],
         "calcs": [], "not_found": ["Loan amount: Value", "Debt service: Value"]},
        {"file": "terms_demo.pdf", "facts": [{"fact": "Loan amount", "figure": "$2,600,000", "place": "page 2", "field": "Loan amount: Value"},
                                            {"fact": "Loan amount (revised)", "figure": "$2,550,000", "place": "page 3", "field": "Loan amount: Value"}],
         "calcs": [], "not_found": ["Asking price: Value", "Debt service: Value", "Cap rate: Value"]},
    ], "sums": []}


def _calc(label, expr):
    return {"label": label, "action": "expr", "args": {"expression": expr}}


def _drive(monkeypatch, value, answers, d=None, own_writer=True):
    """Run _step_sums with a scripted brain; the first answer lists `answers[0]` calcs, which the stub calculator refuses when they name a field."""
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    d = d if d is not None else _d()
    asks: list = []
    scripted = list(answers)

    def fake_ask(system, user, **kw):
        asks.append(user)
        return {"fields": {}, "calcs": scripted.pop(0) if scripted else []}

    def fake_calc(c, dd):
        ops = saf.operands(c)
        bad = [o for o in ops if not re.fullmatch(r"[\d.]+", o) and re.search(r"[A-Za-z_]", o)]
        if bad:
            return None, (c["label"], "unknown symbol '%s'" % bad[0])
        return {"label": c["label"], "result": "ok", "_run": {}}, None

    rows: list = []
    from crissa_bridge import display_call
    if own_writer:
        monkeypatch.setitem(display_call._JWLOG, "fn", rows.append)
    monkeypatch.setattr(job_chain, "_ask", fake_ask)
    monkeypatch.setattr(job_chain, "_load", lambda jid: d)
    monkeypatch.setattr(job_chain, "_store", lambda jid, dd: None)
    monkeypatch.setattr(job_chain, "_placeholders", lambda t, roots=None: list(FIELDS))
    monkeypatch.setattr(job_chain, "field_labels", lambda t, roots=None, _tables=None: dict(LABELS))
    monkeypatch.setattr(job_chain, "template_of", lambda a: "t.xlsx")
    monkeypatch.setattr(job_chain, "_roots", lambda a: [])
    monkeypatch.setattr(job_chain, "_run_guarded_calc", fake_calc)
    monkeypatch.setattr(job_chain, "_work_sum", lambda *a, **k: None)
    monkeypatch.setattr(job_chain, "_limit_source_prepare", lambda jid, args: None)
    try:
        job_chain._step_sums({"id": "job-1", "args": {}})
    except Exception as exc:  # noqa: BLE001 - what follows the loop is not under test
        if asks == []:
            raise
        _ = exc
    return asks, rows


REFUSED = [[_calc("LTV", "loan_amount / asking_price"), _calc("Gap", "asking_price_result - 2600000")]]


# ------------------------------------------------------------------ the switch
def test_the_switch_ships_zero_with_paperwork():
    w = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert w["env"][ENV] == "0" and len(w["why"][ENV]) > 200
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text())
    assert any(ENV in json.dumps(v) for v in docs.values())
    assert not saf.on({}) and saf.on({ENV: "1"}) and not saf.on({ENV: "report"})


# ------------------------------------------------------------------ at 0 the retry is as it was
def test_at_zero_the_retry_is_the_first_ask_plus_the_old_line_and_nothing_else(monkeypatch):
    asks, rows = _drive(monkeypatch, "0", REFUSED)
    assert len(asks) >= 2
    old_line = ("\n\nDID NOT RUN (the calculator refused them): LTV: unknown symbol 'loan_amount'; Gap: unknown symbol 'asking_price_result'"
                ". Give each again with arguments that are figures of a fact or of a SUM listed above; a calculation that needs the "
                "result of another goes in a later round, after that SUM is listed.")
    assert asks[1] == asks[0] + old_line
    assert not [r for r in rows if r.get("event") == "sums_retry_figures"]


def test_an_unset_switch_is_zero(monkeypatch):
    a0, _ = _drive(monkeypatch, None, REFUSED)
    a1, _ = _drive(monkeypatch, "0", REFUSED)
    assert a0 == a1


# ------------------------------------------------------------------ at 1
def test_at_one_the_first_ask_is_unchanged_and_the_retry_carries_the_recorded_lines(monkeypatch):
    base, _ = _drive(monkeypatch, "0", REFUSED)
    asks, rows = _drive(monkeypatch, "1", REFUSED)
    assert asks[0] == base[0]
    extra = asks[1][len(base[1]):]
    assert asks[1].startswith(base[1])
    # the recorded lines are the first ask's own lines, byte for byte
    for line in ("DOCUMENT terms_demo.pdf", "- Loan amount = $2,600,000 [page 2]", "- Loan amount (revised) = $2,550,000 [page 3]",
                 "DOCUMENT flyer_demo.pdf", "- Asking price = $4,100,000 [page 1]"):
        assert line in extra and line in asks[0]
    assert "- Quoted occupancy" not in extra                      # a fact tagged for no field of a refused name is not shown


def test_the_added_lines_are_exactly_the_header_the_names_and_the_fact_lines(monkeypatch):
    base, _ = _drive(monkeypatch, "0", REFUSED)
    asks, _r = _drive(monkeypatch, "1", REFUSED)
    extra = asks[1][len(base[1]):]
    assert extra == (saf.HEADER +
                     "\nloan_amount [Loan amount: Value]:\nDOCUMENT terms_demo.pdf\n- Loan amount = $2,600,000 [page 2]\n- Loan amount (revised) = $2,550,000 [page 3]"
                     "\nasking_price [Asking price: Value]:\nDOCUMENT flyer_demo.pdf\n- Asking price = $4,100,000 [page 1]")
    body = [x for x in extra.split("\n") if x.strip()]
    for x in body:
        assert x == saf.HEADER.strip() or x.startswith(("DOCUMENT ", "- ")) or re.fullmatch(r"[a-z_]+ \[[^\]]+\]:", x), x


def test_no_added_line_says_which_figure_to_take(monkeypatch):
    asks, _r = _drive(monkeypatch, "1", REFUSED)
    extra = asks[1][asks[1].index(saf.HEADER.strip()):]
    for word in (" use ", "Use ", "should", "take the", "pick", "choose", "correct", "latest", "revised figure", "best"):
        assert word not in extra.replace("Loan amount (revised)", "")
    assert "calculator" in saf.HEADER.lower() and "figure" in saf.HEADER.lower()


def test_a_near_miss_name_gets_todays_line_unchanged(monkeypatch):
    near = [[_calc("Gap", "asking_price_result - 2600000"), _calc("Upper", "ASKING_PRICE / 2"), _calc("Other", "loan_amnt / 3")]]
    base, _ = _drive(monkeypatch, "0", near)
    asks, rows = _drive(monkeypatch, "1", near)
    assert asks[1] == base[1]
    r = [x for x in rows if x.get("event") == "sums_retry_figures"]
    assert r and r[0]["exact_keys"] == 0 and r[0]["added_chars"] == 0


def test_a_key_every_paper_lists_as_not_found_says_no_figure_was_read(monkeypatch):
    asks, rows = _drive(monkeypatch, "1", [[_calc("DS", "ds_amort * 2")]])
    assert "\nds_amort [Debt service: Value]:\n- no figure was read for it in any paper" in asks[1]
    r = [x for x in rows if x.get("event") == "sums_retry_figures"][0]
    assert r["exact_keys"] == 1 and r["no_figure"] == 1 and r["with_facts"] == 0


def test_a_key_with_no_record_adds_nothing(monkeypatch):
    base, _ = _drive(monkeypatch, "0", [[_calc("X", "ltv * 2")]])
    asks, rows = _drive(monkeypatch, "1", [[_calc("X", "ltv * 2")]])
    assert asks[1] == base[1]                          # ltv: in no paper's not-found list and tagged by no fact: no link, no statement
    r = [x for x in rows if x.get("event") == "sums_retry_figures"][0]
    assert r["exact_keys"] == 1 and r["no_link"] == 1


def test_the_log_row_holds_counts_only(monkeypatch):
    _a, rows = _drive(monkeypatch, "1", REFUSED)
    r = [x for x in rows if x.get("event") == "sums_retry_figures"][0]
    assert set(r) == {"event", "job", "round", "calcs", "exact_keys", "with_facts", "no_figure", "no_link", "fact_lines", "added_chars"}
    assert r["calcs"] == 2 and r["exact_keys"] == 2 and r["with_facts"] == 2 and r["fact_lines"] == 3
    assert not any(isinstance(v, str) and ("$" in v or "Loan" in v) for v in r.values())


def test_operands_are_names_in_the_expression_and_string_arguments_by_structure():
    c = {"action": "cap_rate", "args": {"noi": "t12_noi", "value": 4100000, "label": "x y"}}
    assert saf.operands(c) == ["t12_noi", "x y"]
    assert saf.operands(_calc("a", "loan_amount / (asking_price - 3)")) == ["loan_amount", "asking_price"]
    assert saf.operands(_calc("a", "12 x ")) == []


def test_the_fact_line_function_is_the_one_the_first_ask_uses():
    doc = {"file": "a.pdf"}
    f = {"fact": "Rate", "figure": "6.1%", "place": "page 4"}
    assert job_chain._fact_line(doc, f, {}, False) == "- Rate = 6.1% [page 4]"
    assert job_chain._facts_text({"docs": [dict(doc, facts=[f])]}) == "DOCUMENT a.pdf\n- Rate = 6.1% [page 4]"


def test_an_untagged_fact_named_exactly_by_the_rows_title_is_a_recorded_fact(monkeypatch):
    d = _d()
    for doc in d["docs"]:
        for f in doc["facts"]:
            f.pop("field", None)
    asks, rows = _drive(monkeypatch, "1", [[_calc("LTV", "loan_amount / 1")]], d)
    assert "\nloan_amount [Loan amount: Value]:\nDOCUMENT terms_demo.pdf\n- Loan amount = $2,600,000 [page 2]" in asks[1]
    assert "Loan amount (revised)" not in asks[1].split(saf.HEADER.strip())[1]          # exact equality only: a longer name is no match


# ------------------------------------------------------------------ MEND 1
def test_a_paper_read_in_part_gets_no_no_figure_line(monkeypatch):
    d = _d()
    d["docs"][0].update({"parts": 2, "answered": 1})
    base, _ = _drive(monkeypatch, "0", [[_calc("DS", "ds_amort * 2")]], _d())
    asks, rows = _drive(monkeypatch, "1", [[_calc("DS", "ds_amort * 2")]], d)
    assert "no figure was read" not in asks[1] and asks[1] == base[1]
    r = [x for x in rows if x.get("event") == "sums_retry_figures"][0]
    assert r["no_figure"] == 0 and r["no_link"] == 1


def test_a_compare_job_gets_todays_retry(monkeypatch):
    monkeypatch.setattr(job_chain, "is_compare", lambda a: True)
    monkeypatch.setattr(job_chain, "_deals_head", lambda a: "")
    monkeypatch.setattr(job_chain, "_deal_map", lambda a: {})
    base, _ = _drive(monkeypatch, "0", REFUSED)
    asks, rows = _drive(monkeypatch, "1", REFUSED)
    assert asks[1] == base[1] and not [x for x in rows if x.get("event") == "sums_retry_figures"]


def test_a_missing_module_cannot_fail_the_retry_at_zero(monkeypatch):
    import builtins
    real = builtins.__import__

    def deny(name, globals=None, locals=None, fromlist=(), level=0):
        if "sums_ask_figures" in (fromlist or ()) or name.endswith("sums_ask_figures"):
            raise ImportError("not laid")
        return real(name, globals, locals, fromlist, level)
    monkeypatch.setattr(builtins, "__import__", deny)
    assert job_chain._sums_figures_text("job-1", 2, _d(), {}, FIELDS, [_calc("a", "loan_amount / 2")]) == ""


# ------------------------------------------------------------------ MEND 1 (6): the fit's row is written on the job's real path
def _fake_bridge(monkeypatch):
    """A rig that runs the job code in-process and never starts the queue: display_call has no job writer; the bridge module is loaded and has `_log`."""
    import types
    from crissa_bridge import display_call
    rows: list = []
    monkeypatch.setitem(display_call._JWLOG, "fn", None)
    mod = types.ModuleType("crissa_bridge.ear_bridge")
    mod._log = rows.append
    monkeypatch.setitem(sys.modules, "crissa_bridge.ear_bridge", mod)
    return rows


def test_the_sums_ask_builder_writes_the_fit_row_end_to_end(monkeypatch):
    monkeypatch.setenv("CRISSA_FACTS_FIT_FACTS_FIRST", "1")
    monkeypatch.setenv("CRISSA_READ_EVERY_PAPER", "1")
    monkeypatch.setattr(job_chain, "MAX_FACT_CHARS", 700)
    d = _d()
    for doc in d["docs"]:
        doc["facts"] = doc["facts"] * 12
    rows = _fake_bridge(monkeypatch)
    asks, _own = _drive(monkeypatch, "0", [[]], d, own_writer=False)
    monkeypatch.setenv("CRISSA_FACTS_FIT_FACTS_FIRST", "1")
    r = [x for x in rows if x.get("event") == "facts_fit_facts_first"]
    assert r and r[0]["tails_dropped"] == 2 and r[0]["facts_shown"] > 0 and r[0]["chars_after"] < r[0]["chars_before"]
    assert "- not found" not in asks[0]


def test_the_row_goes_to_the_job_writer_when_there_is_one(monkeypatch):
    from crissa_bridge import display_call
    got: list = []
    monkeypatch.setitem(display_call._JWLOG, "fn", got.append)
    job_chain._job_row({"event": "x"})
    assert got == [{"event": "x"}]
