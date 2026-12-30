"""12-26 (build 31 wave 11, S74). THE HOLD'S FIX LINE REACHES THE ROW-FIX ASK.
The stored rehearsals ns1B1-lease-1, ns2A1-lease-1 and ns2A1-lease-3 (invented lease): the Not stated row 8 was held 'NO QUOTE - the row reads Not
stated and names no document and no clause it searched'; the checker wrote a fix line for it (kept in last_fixes), and the row-fix ask
(job_chain.fix_rows_ask) printed only the reason: the fix round sent the same row back unchanged in 3 of 3 tries. ONE new switch
CRISSA_FIX_ROWS_FIX_LINE (0 | 1, code default 0, shipped 0): at 1 each held row's block carries its own fix line under the reason, once, in one fixed form,
for the hold kinds the table in fix_line_shown marks as lines that state facts and what would prove the row; at 0 the ask is the old one to the character."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_fix_line_in_force_20261226 as FL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import fix_line_shown as fls  # noqa: E402
from crissa_bridge import job_chain, review_call  # noqa: E402

SW = "CRISSA_FIX_ROWS_FIX_LINE"

# the stored hold of ns1B1-lease-1 / ns2A1-lease-1 / ns2A1-lease-3 (row 8, invented lease), as the review record kept it
STORED_REASON = {"kind": "NO QUOTE", "field": "finding_8", "value": "Not stated. No clause in any docum",
                 "says": "the row reads Not stated and names no document and no clause it searched", "where": "02_office_lease_invented.docx"}
STORED_FIX = ("finding_8: if the row reads Not stated, say in the row's own words which documents (by name) or which clauses were searched; then "
              "ask for this template to be filled again (only the rows named here are rewritten; every other row is kept as it is)")
STORED_VALUE = ("Not stated. No clause in any document addresses a tenant audit right over the landlord's operating-expense records. The firm's "
                "standard requires at least 12 months after each yearly statement for the tenant to audit.")
STORED_TAIL = (
    "FIX THESE ROWS. The checker held each row below and says why under it; the draft's every other row is kept as it is. Write each row again as "
    "the instruction above asks for a row, from the lines of the documents shown under it: the clause number, the words of the clause between "
    "double quotation marks letter for letter, then what they mean. Answer with the values of these fields only.\n"
    "- finding_8 = " + STORED_VALUE + "\n"
    "  The checker: NO QUOTE - the row reads Not stated and names no document and no clause it searched [02_office_lease_invented.docx]")


def _held(reason, fields=("finding_8",), value=STORED_VALUE):
    rec = {"status": "DRAFT", "reviews": 1, "last_reasons": [reason],
           "fields": [{"name": f, "value": value if f == "finding_8" else "x"} for f in fields]}
    return job_chain.held_from_record("issue-list-filled-DRAFT.xlsx", rec, list(fields))


def _ask(monkeypatch, held, mode):
    if mode is None:
        monkeypatch.delenv(SW, raising=False)
    else:
        monkeypatch.setenv(SW, mode)
    monkeypatch.setattr(job_chain, "fields_line", lambda named, template, roots: ", ".join(named))
    monkeypatch.setattr(job_chain, "printed_user_line", lambda template, roots: "PRINTED\n")
    return job_chain.fix_rows_ask({}, held, ["finding_8"], "t.xlsx", [])


def _rows_part(ask):
    return ask[ask.index("FIX THESE ROWS"):]


def test_the_switch_ships_zero():
    assert fls.mode({}) == "0"
    assert fls.mode({SW: "1"}) == "1"
    assert fls.mode({SW: "zzz"}) == "0"


def test_zero_the_ask_is_the_stored_one_to_the_character_even_when_the_record_carries_a_fix_line(monkeypatch):
    for reason in (STORED_REASON, dict(STORED_REASON, fix=STORED_FIX)):
        for mode in (None, "0"):
            assert _rows_part(_ask(monkeypatch, _held(reason), mode)) == STORED_TAIL


def test_one_the_row_carries_its_fix_line_once_under_the_reason_with_its_field_name_and_without_the_ask_again_tail(monkeypatch):
    ask = _ask(monkeypatch, _held(dict(STORED_REASON, fix=STORED_FIX)), "1")
    tail = _rows_part(ask)
    assert tail.startswith(STORED_TAIL + "\n"), tail
    line = tail[len(STORED_TAIL) + 1:]
    assert line == ("  To put it right: finding_8: if the row reads Not stated, say in the row's own words which documents (by name) or "
                    "which clauses were searched"), line
    assert ask.count("To put it right:") == 1 and "filled again" not in ask


def test_one_the_old_wording_of_the_tail_goes_too(monkeypatch):
    fix = "finding_8: copy the words between the quotation marks letter for letter from the clause; then fill again under a new name"
    line = fls.ask_line(dict(STORED_REASON, kind="MISQUOTE", fix=fix))
    assert line == "  To put it right: finding_8: copy the words between the quotation marks letter for letter from the clause", line


def test_one_a_record_without_a_fix_line_adds_nothing(monkeypatch):
    assert _rows_part(_ask(monkeypatch, _held(STORED_REASON), "1")) == STORED_TAIL
    assert fls.ask_line(dict(STORED_REASON, fix="")) == ""


def test_one_each_held_row_gets_its_own_line_and_only_when_its_kind_is_marked_shown(monkeypatch):
    held = _held(dict(STORED_REASON, fix=STORED_FIX), fields=("finding_8", "finding_9"))
    r2 = {"kind": "OCR ONLY", "field": "finding_9", "value": "", "says": "s", "where": "w",          # b31 S78: a kind still hidden (the period join kinds are reworded)
          "fix": "finding_9: replace 9 with 8 (3 periods x 2)"}
    held["reasons"].append(r2)
    held["all_named"].append("finding_9")
    held["named"].append("finding_9")
    held["held"]["finding_9"] = "9"
    monkeypatch.setenv(SW, "1")
    monkeypatch.setattr(job_chain, "fields_line", lambda named, template, roots: ", ".join(named))
    monkeypatch.setattr(job_chain, "printed_user_line", lambda template, roots: "PRINTED\n")
    ask = job_chain.fix_rows_ask({}, held, ["finding_8", "finding_9"], "t.xlsx", [])
    assert ask.count("To put it right:") == 1 and "replace 9 with 8" not in ask      # a line that names the answer to give is never shown


# ---------------------------------------------------------------------------------------------------------------- the table
def _kinds_of_the_checker() -> set:
    from crissa_bridge import absence_claims, verdict_checks
    kinds = set(review_call.QUOTE_KINDS) | {review_call.SILENT_KIND, review_call.IN_FORCE_KIND, review_call.QUOTE_NOT_RUN_KIND,
                                            review_call.CHANGE_CELL_KIND, review_call.LIMIT_CONTRADICTED_KIND, review_call.CLAUSE_COLUMN_KIND,
                                            absence_claims.KIND, "STANDARD MET BY NUMBER", "DATE NOT TRACED", "NOT TRACED", "MISMATCH", "COPIED",
                                            "OCR ONLY", "PLACEHOLDER left", "TOTAL", "CHECK NOT MADE"}
    src = Path(verdict_checks.__file__).read_text(encoding="utf-8")
    import re
    kinds |= set(re.findall(r'"kind": "([A-Z][A-Z ]+)"', src))
    return kinds


def test_the_table_decides_every_kind_the_checker_can_hold_with_and_a_kind_nobody_decided_is_not_shown():
    kinds = _kinds_of_the_checker()
    assert kinds - set(fls.SHOWN) == set(), "a hold kind with no decision in fix_line_shown.SHOWN: %s" % sorted(kinds - set(fls.SHOWN))
    assert all(isinstance(v, bool) for v in fls.SHOWN.values())
    assert fls.shown("A KIND NOBODY DECIDED") is False and fls.shown("") is False and fls.shown(None) is False


def test_the_lines_that_state_facts_and_what_proves_the_row_are_shown_and_the_ones_that_name_the_answer_are_not():
    shown = {k for k, v in fls.SHOWN.items() if v}
    # b31 S78: the kinds whose line was reworded as a fact (test_fix_lines_as_facts_20261226) join the shown ones; the others stay hidden
    assert shown == {"MISQUOTE", "QUOTE NOT AT THE CITED CLAUSE", "QUOTE OF TEXT NOT READ", "NO QUOTE", "QUOTE NOT IN FORCE",
                     "NOT PROVED SILENT", "ABSENCE CLAIM", "COPIED"} | set(fls.REWORDED), shown
    for k in ("NOT TRACED", "MISMATCH", "OCR ONLY", "CLAUSE COLUMN", "QUOTATION PROOF NOT RUN", "PLACEHOLDER left", "TOTAL", "CHECK NOT MADE"):
        assert fls.SHOWN[k] is False, k


# ---------------------------------------------------------------------------------------------------------------- the checker records it
def _go(home, monkeypatch, mode):
    if mode is None:
        monkeypatch.delenv(SW, raising=False)
    else:
        monkeypatch.setenv(SW, mode)
    return FL._go(home, monkeypatch, "0")


def _strip_fix(res):
    out = json.loads(json.dumps(res, default=str))
    for w in out["why"]:
        w.pop("fix", None)
    return json.dumps(out, sort_keys=True)


def test_at_zero_the_checker_result_is_the_old_one_to_the_character_and_no_reason_carries_a_fix(home, monkeypatch):
    z = _go(home, monkeypatch, "0")
    n = _go(home, monkeypatch, None)
    assert json.dumps(z, sort_keys=True, default=str) == json.dumps(n, sort_keys=True, default=str)
    assert all("fix" not in w for w in z["why"]) and z["why"]


def test_at_one_each_reason_carries_the_fix_line_written_for_it_and_nothing_else_moves(home, monkeypatch):
    z = _go(home, monkeypatch, "0")
    o = _go(home, monkeypatch, "1")
    assert _strip_fix(o) == _strip_fix(z)
    assert [w["field"] for w in o["why"]] == ["finding_3"]
    assert o["why"][0]["fix"] == next(x for x in o["fixes"] if x.startswith("finding_3")), o["why"]


def test_the_fix_line_of_one_reason_is_never_given_to_another(home, monkeypatch):
    o = _go(home, monkeypatch, "1")
    assert len({w["fix"] for w in o["why"] if "fix" in w}) == len([w for w in o["why"] if "fix" in w])


def test_the_paired_list_is_a_plain_list_to_everything_that_reads_it():
    why = {"m": {"kind": "NO QUOTE", "field": "f"}}
    fx = fls.PairedFixes(why, on=True)
    fx.seen("m")
    fx.append("f: a")
    fx.append("g: b")                                  # a second fix after one reason never lands on that reason again
    fx += ["t"]
    assert list(fx) == ["f: a", "g: b", "t"] and why["m"]["fix"] == "f: a"
    off = fls.PairedFixes(why={"m": {}}, on=False)
    off.seen("m")
    off.append("x")
    assert list(off) == ["x"] and "fix" not in off._why["m"]


def test_every_fix_line_check_writes_follows_the_hold_it_belongs_to():
    """The pairing is made where the line is written: each fixes.append( in check() sits within 12 lines below the reason( call of its hold."""
    lines = Path(review_call.__file__).read_text(encoding="utf-8").split("\n")
    start = next(i for i, x in enumerate(lines) if x.startswith("def check(record"))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("def ") or lines[i].startswith("# ----"))
    sites = [i for i in range(start, end) if "fixes.append(" in lines[i]]
    assert len(sites) >= 25
    for i in sites:
        assert any("reason(" in x for x in lines[max(start, i - 12):i]), "line %d: a fix line with no hold registered above it" % (i + 1)
