"""b30 12-23 (the foreman): A RECOMMENDATION IS WRITTEN FROM THE FACTS, like a summary. In the law-office rehearsals the brain itself
answered the memo's 'recommendation' with Not stated in 3 of 4 runs (bf23-law-1, -3, -4; asks.jsonl): the fill instruction names the
fields written from the facts as 'a summary, a discrepancy, risks or open questions' and says every other field no fact answers is Not
stated. CRISSA_FILL_VIEW_FIELDS = 1: that list also names 'the main issues or a recommendation'. 0 = the instruction as it was, to the
character. Nothing else of the instruction changes."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import job_chain  # noqa: E402

OLD = "A field that asks for a summary, a discrepancy, risks or open questions is two to four short plain sentences"
NEW = "A field that asks for a summary, a discrepancy, risks, open questions, the main issues or a recommendation is two to four short plain sentences"


def test_off_is_the_instruction_as_it_was():
    assert job_chain.fill_system({"CRISSA_FILL_VIEW_FIELDS": "0"}) == job_chain.FILL_SYSTEM and OLD in job_chain.FILL_SYSTEM


def test_on_names_the_two_more_kinds_and_changes_nothing_else():
    s = job_chain.fill_system({"CRISSA_FILL_VIEW_FIELDS": "1"})
    assert NEW in s and OLD not in s
    assert s.replace(NEW, OLD) == job_chain.FILL_SYSTEM


def test_the_default_is_the_shipped_value():
    assert job_chain.fill_system({}) == job_chain.fill_system({"CRISSA_FILL_VIEW_FIELDS": job_chain.FILL_VIEW_DEFAULT})


def test_the_fill_and_the_fix_ask_use_it(monkeypatch):
    import inspect
    src = inspect.getsource(job_chain)
    assert "COMPARE_SYSTEM if cmp_ else fill_system()" in src and "system, mt = fill_system() + fill_rules(tmpl, roots), FILL_QUOTE_TOKENS" in src and "system, mt = fill_system(), 1500" in src and '_ask(system, ask, label="fixfill-' in src      # b31 law-repair: the repair ask is built as one of two, both with the fill's own system text
