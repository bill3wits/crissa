"""28 Dec (build 31, CRISSA_FACTS_FIT_FACTS_FIRST 0 | 1; ships 0): A FACTS BLOCK OVER ITS CAP DROPS THE NOT-FOUND TAILS BEFORE ANY FACT LINE.

Found in the Harborline sums ask: each paper kept its head and its "- not found:" line whole and the FACT lines were cut to fit, so the brain saw 2 to
14 of about 200 fact lines while about 11,000 characters went to the same labels listed 15 times. At 1, over the cap, the not-found lines go first and
no line takes their place (the brain read a closing line as "do not compute" in 1 of 6 rounds; the count of labels no paper gave goes to the log row); under the cap nothing changes; still over, today's cut with today's marker. Invented papers only."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import job_chain  # noqa: E402

ENV = "CRISSA_FACTS_FIT_FACTS_FIRST"
CAP = 2100
LABELS = ["Rent: Value", "Rent: Notes", "Price: Value", "Price: Notes", "Loan: Value", "Loan: Notes", "Term: Value", "Term: Notes"]


def _doc(name, n_facts, found, calcs=0, width=40):
    """A paper with n facts; its not-found list = every label except the ones it `found`."""
    return {"file": name, "facts": [{"fact": "Fact %s %02d" % (name[:3], i), "figure": "%d" % (1000 + i) + "x" * width, "place": "page %d" % (i + 1)} for i in range(n_facts)],
            "calcs": [{"label": "calc %d" % k, "result": "%d" % (k + 1)} for k in range(calcs)],
            "not_found": [x for x in LABELS if x not in found]}


def _d(n=4, n_facts=6, found_by_one=("Rent: Value",), width=40):
    docs = [_doc("paper_%d_demo.pdf" % i, n_facts, set(found_by_one) if i == 0 else set(), calcs=1 if i == 1 else 0, width=width) for i in range(n)]
    return {"docs": docs, "sums": [{"label": "Sum A", "result": "5"}]}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.delenv("CRISSA_READ_EVERY_PAPER", raising=False)
    monkeypatch.delenv("CRISSA_FILL_DOC_LABELS", raising=False)


def _text(monkeypatch, value, d, cap, every):
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    monkeypatch.setattr(job_chain, "MAX_FACT_CHARS", cap)
    return job_chain._facts_text(d, None, every=every)


def _tails(t):
    return [x for x in t.split("\n") if x.startswith("- not found:")]


def _facts(t):
    return [x for x in t.split("\n") if x.startswith("- Fact ")]


# ------------------------------------------------------------------ the switch
def test_the_switch_ships_zero_with_paperwork():
    w = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert w["env"][ENV] == "0" and len(w["why"][ENV]) > 200
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text())
    assert any(ENV in json.dumps(v) for v in docs.values())
    assert not job_chain.facts_fit_on({}) and job_chain.facts_fit_on({ENV: "1"}) and not job_chain.facts_fit_on({ENV: "report"})


# ------------------------------------------------------------------ at 0 and under the cap: the text of before
@pytest.mark.parametrize("every", ["0", "1"])
def test_at_zero_the_block_is_as_it_was_and_unset_is_zero(monkeypatch, every):
    d = _d()
    a = _text(monkeypatch, "0", d, 1500, every)
    assert a == _text(monkeypatch, None, d, 1500, every)
    assert "not found in any paper" not in a


def test_at_zero_the_over_cap_block_is_byte_equal_to_the_base_commit(monkeypatch):
    # sha256 of the block made by the base commit's job_chain.py (3c1ed13e2 + part 1) on this fixture, both modes
    got = [hashlib.sha256(_text(monkeypatch, "0", _d(), 1500, e).encode()).hexdigest()[:16] for e in ("0", "1")]
    assert got == GOLDEN


GOLDEN = ["60ee21652c1148cd", "2a317f4adee1e9b1"]


@pytest.mark.parametrize("every", ["0", "1"])
def test_under_the_cap_one_is_byte_equal_to_zero(monkeypatch, every):
    d = _d(n_facts=2)
    a0 = _text(monkeypatch, "0", d, 20000, every)
    a1 = _text(monkeypatch, "1", d, 20000, every)
    assert a0 == a1 and len(_tails(a1)) == 4


# ------------------------------------------------------------------ over the cap at 1
@pytest.mark.parametrize("every,cap", [("1", CAP), ("0", 1700)])
def test_over_the_cap_the_tails_go_before_any_fact(monkeypatch, every, cap):
    d = _d()
    t0 = _text(monkeypatch, "0", d, cap, every)
    full = sum(len(x["facts"]) for x in d["docs"])

    t1 = _text(monkeypatch, "1", d, cap, every)
    assert _tails(t1) == [] and len(_facts(t1)) >= len(_facts(t0))
    if every == "1":
        assert len(_facts(t0)) < full and len(_facts(t1)) == full and "[cut]" not in t1
    else:
        assert len(_facts(t1)) > len(_facts(t0))
    if every == "1":
        assert "- worked out: calc 0 -> 1" in t1 and "Sum A -> 5" in t1


@pytest.mark.parametrize("every", ["0", "1"])
def test_no_line_takes_the_place_of_the_dropped_tails(monkeypatch, every):
    for found in (("Rent: Value",), ()):
        t1 = _text(monkeypatch, "1", _d(found_by_one=found), CAP, every)
        assert "not found" not in t1 and _tails(t1) == []


@pytest.mark.parametrize("every", ["0", "1"])
@pytest.mark.parametrize("part", [{}, {"parts": 2, "answered": 1}, {"parts": 2, "answered": 2, "cut_parts": 1}])
def test_a_paper_read_in_part_changes_nothing_the_tails_still_go(monkeypatch, every, part):
    d = _d()
    d["docs"][1].update(part)
    t1 = _text(monkeypatch, "1", d, CAP, every)
    assert "not found" not in t1 and _tails(t1) == []
    if every == "1":
        assert len(_facts(t1)) == sum(len(x["facts"]) for x in d["docs"])


def test_still_over_it_is_todays_cut_with_todays_marker(monkeypatch):
    d = _d(n_facts=30)
    t1 = _text(monkeypatch, "1", d, 1500, "1")
    assert "- [cut] " in t1 and " more facts of this paper are not shown" in t1 and _tails(t1) == []
    t1b = _text(monkeypatch, "1", d, 1500, "0")
    assert t1b.count("\n[cut]") == 1 and "not found" not in t1b


def test_the_fitted_block_never_passes_the_cap_by_more_than_its_sum_lines(monkeypatch):
    t1 = _text(monkeypatch, "1", _d(n_facts=30), 1500, "1")
    sums = "\n- %s Sum A -> 5" % job_chain.sum_word()
    assert len(t1) <= 1500 + len(sums) + 1


def test_only_the_not_found_kind_of_line_is_dropped(monkeypatch):
    d = _d()
    t0 = _text(monkeypatch, "0", d, 20000, "1")
    t1 = _text(monkeypatch, "1", d, CAP, "1")
    keep = [x for x in t0.split("\n") if not x.startswith("- not found:")]
    assert t1.split("\n") == keep


# ------------------------------------------------------------------ the log row
def test_the_log_row_is_counts_only(monkeypatch):
    from crissa_bridge import display_call
    rows: list = []
    monkeypatch.setitem(display_call._JWLOG, "fn", rows.append)
    monkeypatch.setenv("CRISSA_READ_EVERY_PAPER", "1")
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setattr(job_chain, "MAX_FACT_CHARS", CAP)
    job_chain._facts_text(_d())
    r = [x for x in rows if x.get("event") == "facts_fit_facts_first"]
    assert len(r) == 1
    assert set(r[0]) == {"event", "papers", "facts_total", "chars_before", "tails_dropped", "cap", "shared", "facts_shown", "chars_after", "labels_in_no_paper"}
    assert r[0]["papers"] == 4 and r[0]["facts_total"] == 24 and r[0]["facts_shown"] == 24 and r[0]["tails_dropped"] == 4 and r[0]["labels_in_no_paper"] == 7
    assert r[0]["chars_after"] < r[0]["chars_before"]
    assert all(not isinstance(v, str) or v == "facts_fit_facts_first" for v in r[0].values())
    rows.clear()
    monkeypatch.setattr(job_chain, "MAX_FACT_CHARS", 20000)
    job_chain._facts_text(_d())
    assert not [x for x in rows if x.get("event") == "facts_fit_facts_first"]          # under the cap: no row


def test_every_user_of_the_block_goes_through_the_one_fit_function():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "job_chain.py").read_text()
    assert src.count("def _fit_missing_count") == 1 and src.count("def _shared_facts_text") == 1
    assert src.count("MAX_FACT_CHARS") == 4 and "[:MAX_FACT_CHARS]" not in src            # the cap is read by _facts_text (and the room's today-cap) only
