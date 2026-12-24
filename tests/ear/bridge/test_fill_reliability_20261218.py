"""C3 (12-18 review): the flagship fill refused 8 of 17 real calls: 3 guessed a template path, 5 sent made-up placeholder names right after
inspect_only had listed the real ones. This replays the SHAPES of those 8 calls against the practice templates make_practice_deal writes
and counts, for each, whether it now WROTE or answered with the exact name(s) to use, so ONE more call lands."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crissa_bridge import local_docs, practice_deal, template_fill  # noqa: E402

REL = "Practice-templates-INVENTED/underwriting_summary_template_invented.xlsx"
REAL = {"deal_name": "Cedar Ridge", "city": "Austin", "units": "18", "occupied_units": "16", "price": "$4,200,000",
        "annual_rent": "$310,000", "egi": "$290,000", "total_expenses": "$120,000", "noi": "$170,000", "cap_rate": "4.05%",
        "loan": "$2,800,000", "debt_service": "$190,000", "dscr": "0.89", "covenant": "1.25"}


def _swap(d, **renames):
    out = dict(d)
    for real, made in renames.items():
        out[made] = out.pop(real)
    return out


# (label, template_path, values, what a good answer must contain: a written file, or these exact names)
SHAPES = [
    ("path 1: templates/underwriting_summary.xlsx", "templates/underwriting_summary.xlsx", REAL, ["Use exactly: " + REL]),
    ("path 2: templates/underwriting_summary_template.xlsx", "templates/underwriting_summary_template.xlsx", REAL, ["Use exactly: " + REL]),
    ("path 3: Templates/Underwriting Summary.xlsx", "Templates/Underwriting Summary.xlsx", REAL, ["Use exactly: " + REL]),
    ("names 1: asking_price, unit_count, net_operating_income, loan_amount", REL,
     _swap(REAL, price="asking_price", units="unit_count", noi="net_operating_income", loan="loan_amount"), "WROTE"),
    ("names 2: property_name for deal_name", REL, _swap(REAL, deal_name="property_name"), ["property_name", "NOT used", "deal_name"]),
    ("names 3: address (no such field) and no city", REL, _swap(REAL, city="address"), ["address", "NOT used", "city"]),
    ("names 4: {{Deal_Name}} and CITY", REL, _swap(REAL, deal_name="{{Deal_Name}}", city="CITY"), "WROTE"),
    ("names 5: noi_t12 AND net_operating_income (both mean noi)", REL,
     dict(_swap(REAL, noi="net_operating_income"), noi_t12="$171,000"), ["NOT used", "noi_t12", "net_operating_income"]),
]


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_LOOP", "1")
    monkeypatch.setenv("CRISSA_XLSX_TYPED", "1")
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", "")
    monkeypatch.setattr(local_docs, "HOME", tmp_path)
    monkeypatch.setattr(template_fill, "HOME", tmp_path)
    docs = tmp_path / "documents"
    docs.mkdir()
    practice_deal.write_templates(docs)
    (docs / "Practice-templates-INVENTED" / "notes.xlsx").write_bytes(b"x")          # a non-template beside them
    template_fill.note_asker("bau", True)
    local_docs.note_asker("bau", True)
    return tmp_path, docs


def _run(rig, i):
    tmp, _docs = rig
    _label, tpl, vals, _want = SHAPES[i]
    return template_fill.run("fill_template", {"template_path": tpl, "output_name": "cedar-%d" % i, "values": vals},
                             out_dir=tmp / "outputs")


def _good(res, want):
    if want == "WROTE":
        return res.startswith("Wrote ")
    return all(w in res for w in want)


def test_the_eight_refused_shapes_now_land_or_answer_with_the_exact_names(rig):
    rows, ok = [], 0
    for i, (label, _t, _v, want) in enumerate(SHAPES):
        res = _run(rig, i)
        good = _good(res, want)
        ok += good
        rows.append("%s | %s | %s" % ("OK " if good else "DEAD", label, res[:230].replace("\n", " ")))
    print("\nREPLAY %d of %d land or answer with the exact names\n" % (ok, len(SHAPES)) + "\n".join(rows))
    assert ok == len(SHAPES), "\n".join(rows)


def test_a_guessed_path_is_never_silently_replaced(rig):
    tmp, _d = rig
    res = _run(rig, 0)
    assert not res.startswith("Wrote") and not (tmp / "outputs").exists() or not list((tmp / "outputs").glob("*"))


def test_a_name_taken_by_meaning_is_said_per_field(rig):
    res = _run(rig, 3)
    for sent, field in (("asking_price", "price"), ("unit_count", "units"), ("net_operating_income", "noi"), ("loan_amount", "loan")):
        assert "%s was filled into %s" % (sent, field) in res, res


def test_a_name_that_means_two_fields_is_refused_with_the_candidates():
    found = {"purchase_price", "sale_price", "noi"}
    mapped, taken, unused = template_fill.map_values({"price": "1", "noi": "2"}, found)
    assert mapped == {"noi": "2"} and not taken
    assert set(unused["price"]) == {"purchase_price", "sale_price"}


def test_per_unit_never_lands_in_a_whole_deal_field():
    mapped, taken, unused = template_fill.map_values({"rent_per_unit": "900"}, {"annual_rent"})
    assert not mapped and "rent_per_unit" in unused


def test_a_long_field_list_gives_only_the_nearest_names():
    found = {"f%02d_item" % i for i in range(40)} | {"purchase_price"}
    _m, taken, unused = template_fill.map_values({"purchse_prise": "1"}, found)
    note = template_fill.key_notes(taken, unused, found)
    assert "purchase_price" in note and "f01_item" not in note and "inspect_only=true lists all" in note


def test_the_tool_description_says_where_templates_are():
    d = template_fill.TOOL["function"]["description"]
    assert "list_documents" in d and "inspect_only" in d and "documents folder" in d
    from crissa_bridge import can_make
    assert "list_documents" in can_make.ANSWER and "inspect_only" in can_make.ANSWER
