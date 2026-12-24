"""b30 12-23 (the foreman): A FIGURE THE WRITER PUT IN BRACKETS TRACES BY ITS SIZE.
The law memo's 'recommendation' / 'top three issues' read Not stated in 6 of 7 rehearsals: the brain wrote 'three months of fees
($54,000), far below the firm's standard of twelve months ($216,000)'; the number reader takes a bracketed figure for an accounting
negative (-54,000), the fact says 54000, the source check found no source and dropped the whole field (run tr23-law-1, asks.jsonl).
THE RULE: brackets round a figure of the WRITTEN value are forgiven (prose brackets or an accounting negative: the notation cannot say
which); a SOURCE's accounting negative still needs a negative value. An explicit minus is never forgiven."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import job_chain, review_call  # noqa: E402

D = {"docs": [{"file": "fees.xlsx", "facts": [{"fact": "Liability cap in dollars as drafted", "figure": "54000", "place": "Fees!D18"},
                                              {"fact": "Liability cap in dollars as promised to client", "figure": "216000", "place": "Fees!D19"},
                                              {"fact": "Net loss for the year", "figure": "(1,200)", "place": "P&L!B9"}]}], "sums": []}


def _org(value):
    doc, calc = job_chain._source_numbers(D)
    return job_chain._origin(value, doc, calc, review_call._norm(job_chain._facts_text(D)))


def test_the_real_sentence_traces():
    o, bad = _org("The liability cap as drafted covers only three months of fees ($54,000), far below the firm's standard of twelve "
                  "months ($216,000).")
    assert bad == [] and o == "document"


def test_bare_brackets_trace_too():
    assert _org("three months of fees (54000), against twelve months (216000)")[1] == []


def test_a_bracketed_figure_with_no_source_is_still_untraced():
    o, bad = _org("three months of fees ($55,000)")
    assert o == "untraced" and bad == ["$55,000"]


def test_a_source_negative_still_needs_a_negative_value():
    m = review_call._match
    (sv, sd, sr), = review_call.numbers("(1,200)")
    assert sv == -1200.0
    (v, d, r), = review_call.numbers("a profit of 1,200")
    assert m(v, d, r, sv, sd, sr) is False                      # the value says +1,200, the source says a loss: not the same
    (v, d, r), = review_call.numbers("a loss (1,200)")
    assert m(v, d, r, sv, sd, sr) is True
    (v, d, r), = review_call.numbers("a loss of -1,200")
    assert m(v, d, r, sv, sd, sr) is True


def test_an_explicit_minus_is_never_forgiven():
    m = review_call._match
    (sv, sd, sr), = review_call.numbers("54000")
    (v, d, r), = review_call.numbers("a change of -54,000")
    assert m(v, d, r, sv, sd, sr) is False


def test_a_bracketed_percent_and_a_rounded_figure_keep_their_rules():
    m = review_call._match
    (sv, sd, sr), = review_call.numbers("0.065")
    (v, d, r), = review_call.numbers("the rate (6.5%)")
    assert m(v, d, r, sv, sd, sr) is True
    (sv, sd, sr), = review_call.numbers("9,600,000")
    (v, d, r), = review_call.numbers("the price ($9.6M)")
    assert m(v, d, r, sv, sd, sr) is True
