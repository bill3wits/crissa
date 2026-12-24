"""b30 12-18 saycheck: a spoken answer in an open document job is traced figure by figure (spoken_trace)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

import pytest  # noqa: E402

from crissa_bridge import local_docs, office_clean, review_ledger, spoken_trace as st, template_fill  # noqa: E402

MEMO = ("Purchase price $9,600,000. Net operating income 552,800. Occupancy 91.67% (22 of 24 units occupied).\n"
        "Loan $6,240,000 at 6.25%, 30 year amortization. Minimum DSCR 1.20x. Broker memo NOI $573,000.")


@pytest.fixture()
def home(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "Deal One"
    docs.mkdir(parents=True)
    (docs / "memo.txt").write_text(MEMO, encoding="utf-8")
    out = tmp_path / "outputs"
    out.mkdir()
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(template_fill, "HOME", str(tmp_path), raising=False)
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    monkeypatch.delenv("CRISSA_SPOKEN_TRACE", raising=False)
    monkeypatch.delenv("CRISSA_SPOKEN_TRACE_SCOPE", raising=False)
    review_ledger.clear()
    st.clear()
    yield tmp_path
    review_ledger.clear()
    st.clear()


def _read(home):
    review_ledger.note_read({"path": str(home / "documents" / "Projects" / "Deal One" / "memo.txt")}, "text")


def _calc(label, result, **args):
    review_ledger.note_calc(dict({"action": "expr", "label": label}, **args), result)


def src(user="", msgs=None):
    return st.Sources(user, msgs)


# ---- the spoken tolerance, defined once, tested on both sides --------------------------------------------------------------------
def test_spoken_rounding_traces(home):
    _read(home)
    _calc("DSCR", "Result: 1.199005 (exact: 1.19900477398)", expression="552800 / 461049.04")
    _calc("max loan", "Max loan: $6,234,824.83", expression="x")
    s = src()
    ok = ["about 1.2 times", "$553 thousand", "roughly 92 percent", "$6.23 million", "about $6,234,800", "$9.6 million", "$552,800",
          "1.199x", "91.7 occupancy"]
    for t in ok:
        tr = st.trace_reply("The number is %s." % t, s)
        assert tr["figures"], t
        assert not tr["untraced"], (t, [r["raw"] for r in tr["untraced"]])


def test_spoken_rounding_does_not_trace_what_is_not_there(home):
    _read(home)
    _calc("DSCR", "Result: 1.199005 (exact: 1.19900477398)", expression="552800 / 461049.04")
    s = src()
    for t in ["1.3 times", "$560 thousand", "93 percent", "$9.4 million", "$6.5 million", "$553,900", "1.25x", "$574,000"]:
        tr = st.trace_reply("The number is %s." % t, s)
        assert tr["untraced"], t


def test_a_figure_the_user_said_is_his(home):
    _read(home)
    assert st.trace_reply("At $9.4 million it fails.", src())["untraced"]
    assert not st.trace_reply("At $9.4 million it fails.", src("What if the price were $9.4 million?"))["untraced"]
    # the bridge's own record block rides inside the User's message: it is not his words
    block = "[Record kept by the bridge for this job, not words the User said.] price $9.4 million"
    msgs = [{"role": "user", "content": "How is it? " + block}]
    assert st.trace_reply("At $9.4 million it fails.", src("How is it?", msgs))["untraced"]


def test_calculation_inputs_and_results_trace(home):
    _read(home)
    _calc("sizing", "Loan: 6,000,000", expression="6000000 * 1.0")
    s = src()
    assert not st.trace_reply("A $6 million loan.", s)["untraced"]
    assert not st.trace_reply("It comes to $6,000,000.", s)["untraced"]


def test_arithmetic_of_two_traced_figures_traces_but_not_a_ratio(home):
    _read(home)
    s = src()
    r = st.trace_reply("The price is $9,600,000 and the loan is $6,240,000, so the equity is $3,360,000.", s)
    assert [x["status"] for x in r["figures"]][-1] == "derived", r["figures"]
    r = st.trace_reply("The loan is $6,240,000 on a $9,600,000 price, which is 65 percent.", s)      # a ratio is never traced
    assert any(x["raw"] == "65%" for x in r["untraced"])


def test_years_small_counts_times_and_unit_numbers_are_not_figures(home):
    _read(home)
    s = src()
    r = st.trace_reply("Three things in 30 seconds, about 90 words, by 2026, units 204 and 306, page 4 of 24, step 12.", s)
    assert not r["figures"], [x["raw"] for x in r["figures"]]


def test_counts_in_documents_trace(home):
    _read(home)
    s = src()
    assert not st.trace_reply("22 of 24 units are occupied.", s)["untraced"]
    assert st.trace_reply("23 units are occupied.", s)["untraced"]


# ---- the state words ----------------------------------------------------------------------------------------------------------------
def test_state_words_come_from_the_record():
    only_checked = st.state_of(["- summary: CHECKED copy written (a-CHECKED.xlsx); the check traced every figure"])
    draft = st.state_of(["- summary: DRAFT written (a-DRAFT.xlsx); the check has not run yet, so it is NOT checked"])
    both = st.state_of(["- summary: APPROVED copy written (a-APPROVED.xlsx)"])
    assert st.wrong_states("The approved copy is saved as a-CHECKED.xlsx.", only_checked)
    assert not st.wrong_states("The checked copy is saved.", only_checked)
    assert not st.wrong_states("Say the word and I will approve it.", only_checked)       # the verb is an offer, not a claim
    assert st.wrong_states("Yes, it's checked.", draft)
    assert not st.wrong_states("The approved copy is saved.", both)
    assert not st.wrong_states("The approved copy is saved.", {"any": False})                # no file on record: nothing to compare
    assert st.fix_state_words("The approved copy is saved.", only_checked) == "The checked copy is saved."
    assert "approved" not in st.fix_state_words("It's approved.", draft)
    # a true sentence is never a claim (found in the live proof: "hasn't been checked yet", "it only becomes an approved copy if you say so")
    for ok in ["The summary hasn't been checked yet.", "It is not checked.", "It becomes an approved copy only if you give the word.",
               "Once it is approved I will stamp it.", "Say approve it and I will stamp it.", "The draft is not approved."]:
        assert not st.wrong_states(ok, draft), ok
        assert st.fix_state_words(ok, only_checked) == ok
    assert st.fix_state_words("Say the word and it becomes an approved copy.", only_checked) == "Say the word and it becomes an approved copy."


# ---- the turn ------------------------------------------------------------------------------------------------------------------------
def test_report_mode_logs_and_changes_nothing(home, monkeypatch):
    _read(home)
    rows = []
    asked = []
    out = st.apply("Renegotiate below $9.4 million.", user_text="?", messages=[], ask=lambda n: asked.append(n) or "x", clean=lambda t: t,
                   log=rows.append)
    assert out == "Renegotiate below $9.4 million." and not asked
    assert rows[0]["acted"] == "would_repair" and rows[0]["untraced"] == 1 and rows[0]["trace_mode"] == "report"


def test_off_and_no_open_job_change_nothing(home, monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    asked = []
    ask = lambda n: asked.append(n) or "x"      # noqa: E731
    assert st.apply("Below $9.4 million.", user_text="", messages=[], ask=ask, clean=lambda t: t) == "Below $9.4 million."   # no document read
    assert not asked
    _read(home)
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "off")
    assert st.apply("Below $9.4 million.", user_text="", messages=[], ask=ask, clean=lambda t: t) == "Below $9.4 million."
    assert not asked


def test_on_one_repair_round_and_the_repair_is_traced_again(home, monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    _read(home)
    notes = []

    def ask(note):
        notes.append(note)
        return "Renegotiate the loan, the price is $9,600,000."

    out = st.apply("Renegotiate below $9.4 million.", user_text="", messages=[], ask=ask, clean=lambda t: t)
    assert out == "Renegotiate the loan, the price is $9,600,000."
    assert len(notes) == 1 and "$9.4 million" in notes[0] and "$9,600,000" in notes[0]       # the nearest real figure is handed back
    assert "nearest" in notes[0] or "closest" in notes[0]


def test_on_a_figure_that_still_does_not_trace_is_marked_an_estimate(home, monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    _read(home)
    calls = []
    rows = []

    def ask(note):
        calls.append(1)
        return "Walk, or renegotiate below $9.4 million so it works."

    out = st.apply("Renegotiate below $9.4 million.", user_text="", messages=[], ask=ask, clean=lambda t: t, log=rows.append)
    assert len(calls) == 1                                           # one round, never a loop
    assert "my estimate, not from the documents" in out and "$9.4 million" in out
    assert out.count("my estimate") == 1
    assert rows[-1]["acted"].startswith("marked_estimate") and rows[-1]["rounds"] == 1


def test_on_a_failed_repair_is_never_silence(home, monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    _read(home)

    def boom(note):
        raise RuntimeError("brain down")

    out = st.apply("Walk, or go below $9.4 million.", user_text="", messages=[], ask=boom, clean=lambda t: t)
    assert out.strip() and "$9.4 million" in out and "my estimate" in out
    out2 = st.apply("Walk, or go below $9.4 million.", user_text="", messages=[], ask=lambda n: "   ", clean=lambda t: t)
    assert out2.strip() and "my estimate" in out2


def test_on_the_state_word_is_repaired_and_then_forced_by_code(home, monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    _read(home)
    out_dir = Path(template_fill.output_dir())
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sum-CHECKED.xlsx").write_bytes(b"x")
    (out_dir / "sum-DRAFT.xlsx").write_bytes(b"x")
    (out_dir / "sum-DRAFT.review.json").write_text(json.dumps({"output": "sum-DRAFT.xlsx", "template": "summary.xlsx", "made_at": __import__("time").time(),
                                                               "reviews": 1, "deals": [review_ledger.snapshot_all()["reads"][0]["deal"]]}))
    s = src()
    assert s.state["checked"] and not s.state["approved"], s.deliverables
    out = st.apply("Yes. The approved copy is saved.", user_text="", messages=[], ask=lambda n: "The approved copy is saved beside the draft.",
                   clean=lambda t: t)
    assert "approved" not in out and "checked copy" in out


def test_office_row_keeps_shape_not_text(home, monkeypatch):
    _read(home)
    rows = []
    st.apply("Renegotiate below $9.4 million, the closest is $9,100,000.", user_text="", messages=[], ask=lambda n: "x", clean=lambda t: t, log=rows.append)
    row = rows[0]
    red = office_clean.redact(row)
    flat = json.dumps(red)
    assert "9.4" not in flat and "9,100,000" not in flat and "Renegotiate" not in flat
    assert red["untraced"] == row["untraced"] and red["figures"] == row["figures"] and red["ms"] == row["ms"]


def test_estimate_mark_lands_after_the_figure_without_double_punctuation():
    r = st.mark_estimates("Go below $9.4 million.", [{"raw": "$9.4 million"}])
    assert r == "Go below $9.4 million, my estimate, not from the documents."
    r = st.mark_estimates("Below $9.4 million the test passes, so walk.", [{"raw": "$9.4 million"}])
    assert r == "Below $9.4 million, my estimate, not from the documents, the test passes, so walk."


def test_first_clause_hold_only_in_on_mode_with_a_figure(home, monkeypatch):
    _read(home)
    assert not st.hold_first_clause("It is $9.4 million.")                      # report: nothing held
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    assert st.hold_first_clause("It is $9.4 million.")
    assert st.hold_first_clause("Yes, it's approved.")
    assert not st.hold_first_clause("Here is the verdict.")
    review_ledger.clear()
    assert not st.hold_first_clause("It is $9.4 million.")                      # no job open


def test_scope_row_is_logged_not_repaired_by_default(home, monkeypatch):
    _read(home)
    _calc("DSCR both units", "Result: 1.355", expression="x")
    r = st.trace_reply("Lease both vacant units and DSCR is 1.355x.", src())
    assert r["scope"] and not r["untraced"]
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    asked = []
    out = st.apply("Lease both vacant units and DSCR is 1.355x.", user_text="", messages=[], ask=lambda n: asked.append(n) or "x", clean=lambda t: t)
    assert not asked and out.startswith("Lease both")
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE_SCOPE", "1")
    st.apply("Lease both vacant units and DSCR is 1.355x.", user_text="", messages=[], ask=lambda n: asked.append(n) or "Lease both, DSCR is 1.355x.", clean=lambda t: t)
    assert asked and "calculation 1" in asked[0]                                 # the calculation's own label and inputs go back to the brain


def test_a_hedged_one_digit_figure_traces_to_a_calculation_only_and_only_when_close(home):
    _read(home)
    _calc("loan cut", "Loan reduction needed: $5,175.18", expression="6240000 - 6234824.82")
    s = src()
    assert not st.trace_reply("Trim the loan by about $5,000.", s)["untraced"]               # 3.4 percent from 5,175
    assert st.trace_reply("Trim the loan by $5,000.", s)["untraced"]                          # said as exact: one digit is no precision
    assert st.trace_reply("Trim the loan by about $4,000.", s)["untraced"]                    # 23 percent off
    assert st.trace_reply("Cut the price by about $600,000.", s)["untraced"]                 # near nothing a calculation gave


def test_a_difference_is_made_from_the_source_figures_not_the_spoken_ones(home):
    _read(home)
    _calc("max loan", "Max loan: $6,234,824.83", expression="x")
    s = src()
    r = st.trace_reply("The loan can be $6,234,825, about $5,200 less than the $6.24 million proposed.", s)
    assert not r["untraced"], [(x["raw"], x["status"]) for x in r["figures"]]
    r = st.trace_reply("The loan can be $6,234,825, about $4,000 less than the $6.24 million proposed.", s)
    assert [x["raw"] for x in r["untraced"]] == ["$4,000"]


def test_a_unit_said_once_covers_the_pair(home):
    _read(home)
    s = src()
    r = st.trace_reply("A loan of $9.6 million instead of $6.24.", s)             # the memo says 6,240,000: $6.24 is that, said short
    assert not r["untraced"], [(x["raw"], x["status"]) for x in r["figures"]]
    r = st.trace_reply("A loan of $9.6 million instead of $6.31.", s)
    assert [x["raw"] for x in r["untraced"]] == ["$6.31"]


def test_the_log_row_says_which_kind_of_place_traced_each_figure(home):
    _read(home)
    rows = []
    st.apply("The price is $9,600,000 and the loan is $6,240,000, so the equity is $3,360,000.", user_text="", messages=[], ask=lambda n: "x",
             clean=lambda t: t, log=rows.append)
    assert "doc:2" in rows[0]["via"] and "derived:1" in rows[0]["via"] and "$3,360,000" in rows[0]["loose"]
    flat = json.dumps(office_clean.redact(rows[0]))
    assert "3,360,000" not in flat


def test_a_rounded_figure_is_not_cleared_by_a_difference_of_unrelated_figures(home):
    """A difference of two figures lands near almost any rounded number: '$6,000 smaller' must not clear because 39,000 - 33,000 is 6,000,
    nor '$6.1 million' because some two big figures differ by about that."""
    _read(home)
    _calc("rents", "Result: 39,000 and 33,000", expression="39000 + 33000")
    s = src()
    assert st.trace_reply("Rents are $39,000 and $33,000. A loan about $6,000 smaller does it.", s)["untraced"]
    assert [x["raw"] for x in st.trace_reply("Down to about $6.1 million.", s)["untraced"]] == ["$6.1 million"]
    assert not st.trace_reply("NOI is $552,800 and the memo says $573,000, a gap of $20,200.", s)["untraced"]          # exact: said to the unit
    _calc("max loan", "Max loan: $6,234,824.83", expression="x")
    s2 = src()
    assert not st.trace_reply("The loan is $6,240,000, so $6,234,825 is about $5,200 less.", s2)["untraced"]           # rounded, operands in the sentence
    assert st.trace_reply("The loan is $6,234,825. Separately, about $5,200 matters.", s2)["untraced"]              # operands in another sentence
