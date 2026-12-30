"""12-24 (build 31, S2 redline-place; causes D and H of the law-list diagnosis). The fault: the change list named the clause but not the place
inside it (NDA row 6: the written-records proof was struck from 3.1(d), the list said clause 3.1, and the finding put it on (b); 3 of 3 CHECKED
lists, 11 of 13 first drafts), and a cell of 'the other side's change' held a street address from the cover email (row 14) that no listed change
holds. Invented text only; no brain; no folder is read. The words of clause 3.1 and the cells below are copied from the stored invented NDA runs.
1. THE LISTING (CRISSA_JOB_REDLINE_PLACE, 0 | 1): each change line carries the sub-item it sits in and a few words of the accepted text each side.
2. THE CHECK (CRISSA_REVIEW_CHANGE_CELL, 0 | report | 1): a filled change cell is traced to the listed changes and comments; a Not stated cell
   whose clause has a listed change is named."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_redline_shown_20261224 as RS  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, local_docs, review_call  # noqa: E402

_p, _r, _del, _ins, _docx = RS._p, RS._r, RS._del, RS._ins, RS._docx
CLAUSE_31 = ("3.1 Clause 2 does not apply to information that: (a) is or becomes public other than through a breach of this Agreement; "
             "(b) was lawfully known to the Recipient before the Discloser made it available, as shown by the Recipient's written records; "
             "(c) is received from a third party that is free to disclose it; or (d) is developed by the Recipient independently ")


def _nda(path: Path) -> Path:
    """Clause 3.1 as the stored NDA has it: four inline items; the written-records words are struck in (d), and (b) keeps them."""
    body = "".join([
        _p(_r("3. Exclusions")),
        _p(_r(CLAUSE_31), _del(", as shown by the Recipient's written records"), _r("and without use of the Confidential Information.")),
        _p(_r("4. Return")),
        _p(_r("4.1 Within "), _del("ten (10)"), _ins("thirty (30)"), _r(" days after a request the Recipient will return the information.")),
        _p(_r("4.2 The Recipient is bound to:")),
        _p(_r("(a) keep it safe;")),
        _p(_r("(b) use it only for the "), _del("Purpose"), _ins("Project"), _r(".")),
    ])
    return _docx(path, body)


def test_a_change_inside_an_inline_sub_item_names_that_sub_item(tmp_path):
    ch = local_docs.docx_redline(_nda(tmp_path / "n.docx"))["changes"]
    first = ch[0]
    assert first["clause"] == "3.1" and first["place"] == "3.1(d)", first          # the words stood in (d); (b) keeps its own
    assert first["before"].endswith("developed by the Recipient independently") and first["after"].startswith("and without use")


def test_a_change_in_a_lettered_paragraph_names_the_letter_and_a_plain_clause_names_none(tmp_path):
    ch = local_docs.docx_redline(_nda(tmp_path / "n.docx"))["changes"]
    by = {(c["kind"], c["text"]): c for c in ch}
    assert by[("deleted", "Purpose")]["place"] == "4.2(b)" and by[("inserted", "Project")]["place"] == "4.2(b)"
    assert by[("deleted", "ten (10)")]["place"] == "4.1" and by[("deleted", "ten (10)")]["sub"] == ""
    assert by[("deleted", "ten (10)")]["after"].startswith("thirty (30) days after a")     # an insertion is part of the accepted text
    assert by[("inserted", "thirty (30)")]["before"].endswith("Within") and by[("inserted", "thirty (30)")]["after"].startswith("days after")


def test_a_whole_line_and_a_mark_above_clause_one_carry_no_context(tmp_path):
    p = RS._marked(tmp_path / "m.docx")
    ch = local_docs.docx_redline(p)["changes"]
    whole = [c for c in ch if c["whole"]]
    assert whole and all(c["before"] == "" and c["after"] == "" for c in whole)
    assert ch[0]["place"] == "" and ch[0]["clause"] == ""


def test_the_listing_of_before_is_unchanged_to_the_character_unless_the_switch_is_one(tmp_path, monkeypatch):
    rl = local_docs.docx_redline(_nda(tmp_path / "n.docx"))
    for v in (None, "0"):
        if v is None:
            monkeypatch.delenv("CRISSA_JOB_REDLINE_PLACE", raising=False)
        else:
            monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", v)
        lines, _g = helpers_call.redline_lines("n.docx", rl)
        assert lines[1] == '1. [clause 3.1] DELETED, Brand (%s): ", as shown by the Recipient\'s written records"' % RS.D1
        assert "(at: " not in " ".join(lines[1:])
        assert lines[0].startswith("TRACKED CHANGES IN n.docx (the file's own record. The text of this document elsewhere in this ask is read with every change accepted.")
        assert "sub-item" not in lines[0]


def test_at_one_each_line_names_its_place_and_shows_the_accepted_words_around_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", "1")
    lines, got = helpers_call.redline_lines("n.docx", local_docs.docx_redline(_nda(tmp_path / "n.docx")))
    assert "sub-item" in lines[0]
    assert lines[1].startswith('1. [clause 3.1(d)] DELETED, Brand (%s): ", as shown by the Recipient\'s written records" (at: "...' % RS.D1)
    assert "Recipient independently [here] and without use of the..." in lines[1]
    assert any(ln.startswith("4. [clause 4.2(b)] DELETED") for ln in lines) and any("[clause 4.1]" in ln and "ten (10)" in ln for ln in lines)
    assert got["changes"] == got["changes_all"] == 5


def test_the_place_does_not_change_which_changes_the_reader_finds_or_their_order(tmp_path, monkeypatch):
    p = _nda(tmp_path / "n.docx")
    monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", "1")
    on = [(c["n"], c["kind"], c["text"], c["clause"]) for c in local_docs.docx_redline(p)["changes"]]
    monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", "0")
    off = [(c["n"], c["kind"], c["text"], c["clause"]) for c in local_docs.docx_redline(p)["changes"]]
    assert on == off


def test_the_cap_still_cuts_at_a_line_end_with_place_and_says_so(tmp_path, monkeypatch):
    body = "".join(_p(_r("%d. Clause" % i), _r("%d.1 words before " % i), _del("old words number %d" % i, i=i), _ins("new words number %d" % i, i=i + 500),
                     _r(" and words after")) for i in range(1, 80))
    p = _docx(tmp_path / "big.docx", body)
    rl = local_docs.docx_redline(p)
    monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", "0")
    _l0, g0 = helpers_call.redline_lines("big.docx", rl)
    monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", "1")
    l1, g1 = helpers_call.redline_lines("big.docx", rl)
    assert g1["changes"] < g0["changes"] < g1["changes_all"] == 158                  # the place costs room; the cut is honest
    assert l1[-1].startswith("[cut: %d further changes" % (158 - g1["changes"]))
    assert sum(len(x) + 1 for x in l1) <= helpers_call.REDLINE_MAX + 200


def test_the_switch_reads_zero_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_JOB_REDLINE_PLACE", raising=False)
    assert local_docs.redline_place_on() is False
    for v, want in (("1", True), ("on", True), ("0", False), ("off", False), ("junk", False)):
        assert local_docs.redline_place_on({"CRISSA_JOB_REDLINE_PLACE": v}) is want


# ------------------------------------------------------------------ the check
HEAD = ["#", "Checklist item", "Firm's standard position", "Clause reference", "The other side's change", "Finding"]
TITLE = "Issue list for a form returned with changes (template)"
ROWS = [(1, "Exclusions", "The four usual exclusions", "3.1", "Prior knowledge and independent development must each be shown by written records"),
        (2, "Return", "Within no more than 30 days", "4.1", "Return within 30 days"),
        (3, "Addresses", "An address for notices", "11", "The agreement states an address"),
        (4, "Use", "Only for the Purpose", "4.2", "Only for the Purpose")]
LISTED = ["n.docx: read as accepted; its 5 tracked changes were listed for the fill."]


def _case(home, cells, listed=True, title=TITLE, heads=HEAD):
    d = home / "documents"
    _nda(d / "n.docx")
    RL._xlsx(d / "issues.xlsx", {"Issue list": [[title], list(heads)] + [
        [n, t, s, "{{clause_%d}}" % n, "{{change_%d}}" % n, "{{finding_%d}}" % n] for n, t, s, _c, _f in ROWS]})
    vals = {}
    for n, _t, _s, c, f in ROWS:
        vals["clause_%d" % n] = c
        vals["finding_%d" % n] = f
        vals["change_%d" % n] = cells.get(n, "Not stated")
    fields = [{"name": k, "value": v, "starred": False} for k, v in sorted(vals.items())]
    out = home / "outputs"
    out.mkdir(exist_ok=True)
    draft = out / "il-DRAFT.xlsx"
    RL._xlsx(draft, {"Issue list": [[title], list(heads)] + [[n, t, s, vals["clause_%d" % n], vals["change_%d" % n], vals["finding_%d" % n]]
                                                            for n, t, s, _c, _f in ROWS]})
    rec = {"template": "issues.xlsx", "template_path": str(d / "issues.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": fields, "reads": [{"kind": "read", "path": str(d / "n.docx")}], "calcs": [], "marks": {"on": False, "notes": []}}
    if listed:
        rec["read_as"] = list(LISTED)
    return rec, draft


def _chk(home, rec, draft, mode, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_CHANGE_CELL", mode)
    for k in ("CRISSA_REVIEW_SILENT_PROOF", "CRISSA_REVIEW_QUOTE_PROOF"):
        monkeypatch.setenv(k, "0")
    return review_call.check(rec, draft, roots=[home / "documents", home])


GOOD = {1: "Words struck from (d): the written-records proof for independent development", 2: "Return period changed from ten (10) days to thirty (30) days",
        4: "Purpose changed to Project"}
ADDRESS = "88 Cormorant Wharf, Easton City, State of Easton"


def _held(res):
    return [f for f in res["flags"] if f.startswith("CHANGE CELL")]


def _named(res):
    return sorted((r["field"], r["why"]) for r in res.get("change_cell_reasons") or [])


def test_a_cell_with_an_address_that_no_listed_change_holds_is_named_and_a_traced_cell_is_not(home, monkeypatch):
    res = _chk(home, *_case(home, {**GOOD, 3: ADDRESS}), "report", monkeypatch)
    assert _named(res) == [("change_3", "not traced")], res.get("change_cell_reasons")
    assert _held(res) == [] and res["change_cell_would"] == ["change_3"]           # report: named in the record, nothing held
    assert any("change cell" in n for n in res["notes"])


def test_armed_the_cell_is_held_with_a_plain_reason_and_a_fix_line(home, monkeypatch):
    res = _chk(home, *_case(home, {**GOOD, 3: ADDRESS}), "1", monkeypatch)
    f = [x for x in res["flags"] if "change_3" in x]
    assert len(f) == 1 and f[0].startswith("CHANGE CELL NOT TRACED: ") and "88 Cormorant" in f[0]
    assert any("change_3" in x or "clause 11" in x for x in res["fixes"])
    assert {r["field"]: r["status"] for r in res["rows"]}["change_3"] == "CHANGE CELL NOT TRACED"


def test_a_not_stated_cell_where_the_rows_clause_has_a_listed_change_is_named(home, monkeypatch):
    res = _chk(home, *_case(home, {2: "Not stated", 1: GOOD[1], 4: GOOD[4]}), "report", monkeypatch)
    assert _named(res) == [("change_2", "says no change")], res.get("change_cell_reasons")


def test_a_not_stated_cell_where_the_clause_has_no_listed_change_is_right(home, monkeypatch):
    res = _chk(home, *_case(home, GOOD), "report", monkeypatch)
    assert _named(res) == [] and res["change_cell_would"] == []                      # clause 11 has no change, and says Not stated


def test_without_a_listing_nothing_is_traced_and_the_armed_proof_says_it_could_not_check(home, monkeypatch):
    """S17 c (25 Dec): this pin held 'no listing = nothing held'. A list whose record has no listing (a talk-written copy) was cleared by silence with
    the two wrong cells on it; armed, the proof now holds it with a true reason. Report and 0 still hold nothing."""
    res = _chk(home, *_case(home, {**GOOD, 3: ADDRESS}, listed=False), "1", monkeypatch)
    assert len(_held(res)) == 1 and "could not be checked" in _held(res)[0] and _named(res) == []
    assert _held(_chk(home, *_case(home, {**GOOD, 3: ADDRESS}, listed=False), "report", monkeypatch)) == []


def test_at_zero_nothing_is_looked_for_and_the_record_has_no_key(home, monkeypatch):
    res = _chk(home, *_case(home, {**GOOD, 3: ADDRESS}), "0", monkeypatch)
    assert _held(res) == [] and not res.get("change_cell_reasons") and not res.get("change_cell_would")


def test_the_column_is_found_by_the_templates_own_tie_and_no_tie_means_no_check(home, monkeypatch):
    res = _chk(home, *_case(home, {**GOOD, 3: ADDRESS}, title="Issue list"), "report", monkeypatch)
    assert _named(res) == [] and any("change cell" in n and "column" in n for n in res["notes"])      # no tie between the title and a header: said, not guessed


def test_a_clause_number_in_a_cell_is_a_place_and_not_a_figure_to_trace(home, monkeypatch):
    cells = {**GOOD, 3: "No change; clause 4.2 keeps the Purpose and its duties.", 4: "Not stated"}
    res = _chk(home, *_case(home, cells), "report", monkeypatch)
    assert _named(res) == [("change_4", "says no change")], res.get("change_cell_reasons")     # 4.2 is a numbered line of the document: a place, no figure


def test_a_quotation_of_the_document_itself_is_not_an_invented_change(home, monkeypatch):
    cells = {**GOOD, 3: 'No change: clause 4.2 still reads "keep it safe".'}
    res = _chk(home, *_case(home, cells), "report", monkeypatch)
    assert _named(res) == [], res.get("change_cell_reasons")
    cells[3] = 'No change: clause 4.2 still reads "keep it hidden".'                                # words in neither the document nor a change
    assert _named(_chk(home, *_case(home, cells), "report", monkeypatch)) == [("change_3", "not traced")]


def test_a_cell_that_puts_a_change_in_a_sub_item_no_listed_change_sits_in_is_named_only_where_the_listing_names_sub_items(home, monkeypatch):
    wrong = {**GOOD, 1: "Written-records proof deleted from clause 3.1(b)"}
    right = {**GOOD, 1: "Written-records proof deleted from clause 3.1(d)"}
    monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", "1")
    assert _named(_chk(home, *_case(home, wrong), "report", monkeypatch)) == [("change_1", "not traced")]
    assert _named(_chk(home, *_case(home, right), "report", monkeypatch)) == []
    monkeypatch.setenv("CRISSA_JOB_REDLINE_PLACE", "0")                                           # the brain was not shown sub-items: no judgement on one
    assert _named(_chk(home, *_case(home, wrong), "report", monkeypatch)) == []


def test_the_check_is_not_built_on_a_list_of_words():
    """Every pattern the finders hand to `re` is a character-class shape; none spells a header, a matter or a word of the other side's draft."""
    import ast
    import inspect
    import textwrap
    pats = []
    for fn in (review_call.change_cell_check, review_call.change_cell_column, review_call._template_header_text):
        for n in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(fn)))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "re":
                pats += [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    pats.append(review_call._CC_STEM.pattern)
    assert pats and all(not __import__("re").search(r"[a-z]{4,}", __import__("re").sub(r"\\[a-zA-Z]|\[[^\]]*\]", "", x)) for x in pats), pats
