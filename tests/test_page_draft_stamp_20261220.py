"""b30 12-20 (his 'we were supposed to have a draft stamp for when non reviewed'): a page the brain composes and shows carries the tool's
own red DRAFT bar; it comes off only on the tool's evidence (a CHECKED output file with its record). No brain, no screen: fakes only."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crissa_display as ZD  # noqa: E402
from crissa_bridge import display_call, page_stamp, review_stamp  # noqa: E402

BASE = "5c7429078"
BODY = "<h1>Pacific Palms</h1><table><tr><td>DSCR</td><td>1.31</td></tr></table><p>I checked the rent roll.</p>"


@pytest.fixture(autouse=True)
def rig(monkeypatch, tmp_path):
    out = tmp_path / "outputs"
    out.mkdir()
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")
    monkeypatch.delenv("CRISSA_PAGE_DRAFT_STAMP", raising=False)
    monkeypatch.delenv("CRISSA_PAGE_SHAPES", raising=False)
    rows = []
    page_stamp.set_log(rows.append)
    yield out, rows
    page_stamp.set_log(None)


def _record(out: Path, name: str, **kw):
    """A file and its record the way review_call writes them."""
    (out / name).write_bytes(b"x")
    rec = {"status": "CHECKED", "checked_on": "2026-12-20", "traced": 61, "checked_file": name}
    rec.update(kw)
    rp = out / (Path(name).stem + ".review.json")
    rp.write_text(json.dumps(rec), encoding="utf-8")
    return rp


def _card_html(args):
    p = ZD.plan(page_stamp.apply(args))
    assert "error" not in p
    return p["card"]["html"], p


def _art(html, title="Pacific Palms - Recommendation"):
    return {"what": "artifact", "title": title, "html": html}


# ---- the red bar
@pytest.mark.parametrize("html", [BODY, "<!doctype html><html><head><title>t</title></head><body>" + BODY + "</body></html>"])
def test_no_file_named_gets_one_red_bar_at_top_of_body(html):
    doc, _ = _card_html(_art(html))
    assert doc.count('id="crissa-page-stamp"') == 1
    assert review_stamp.DRAFT_TEXT in doc and review_stamp.DRAFT_RGB in doc
    m = re.search(r"<body[^>]*>\s*(<div id=\"crissa-page-stamp\")", doc)
    assert m, doc[:600]
    assert 'data-stamp="draft"' in doc and "font:700 18px" in doc


def test_both_variants_are_plain_and_distinct():
    a, b = page_stamp.draft_bar(1), page_stamp.draft_bar(2)
    assert a != b and review_stamp.DRAFT_TEXT in a and review_stamp.DRAFT_TEXT in b
    for bar in (a, b, page_stamp.checked_bar(["x"])):
        assert "<script" not in bar.lower() and "http" not in bar.lower() and "url(" not in bar.lower()


# ---- the evidence
def test_cleared_checked_file_gives_grey_line_from_record(rig):
    out, rows = rig
    _record(out, "uw-CHECKED.xlsx")
    doc, _ = _card_html(_art("<p>Done: see uw-CHECKED.xlsx</p>"))
    assert review_stamp.checked_text("2026-12-20", 61) in doc
    assert 'data-stamp="checked"' in doc and review_stamp.DRAFT_TEXT not in doc
    assert "#" + review_stamp.QUIET_RGB in doc and "font-weight:700" not in doc.split("crissa-page-stamp")[1].split("</div>")[0]
    assert rows[-1]["stamp"] == "checked" and rows[-1]["file"] == "uw-CHECKED.xlsx"


def test_title_may_name_the_file(rig):
    out, _ = rig
    _record(out, "uw-CHECKED.xlsx")
    doc, _ = _card_html(_art("<p>ok</p>", title="uw-CHECKED.xlsx"))
    assert 'data-stamp="checked"' in doc


@pytest.mark.parametrize("case", ["draft_file", "failed", "no_record", "mismatch", "unreadable", "bad_date", "also_names_draft"])
def test_everything_else_is_red(rig, case):
    out, rows = rig
    if case == "draft_file":
        (out / "uw-DRAFT.xlsx").write_bytes(b"x")
        (out / "uw-DRAFT.review.json").write_text(json.dumps({"status": "DRAFT"}))
        html = "<p>uw-DRAFT.xlsx</p>"
    elif case == "failed":
        _record(out, "uw-CHECKED.xlsx", status="FAILED")
        html = "<p>uw-CHECKED.xlsx</p>"
    elif case == "no_record":
        html = "<p>uw-CHECKED.xlsx</p>"
    elif case == "mismatch":
        _record(out, "uw-CHECKED.xlsx", checked_file="other-CHECKED.xlsx")
        html = "<p>uw-CHECKED.xlsx</p>"
    elif case == "unreadable":
        rp = _record(out, "uw-CHECKED.xlsx")
        rp.write_text("{not json")
        html = "<p>uw-CHECKED.xlsx</p>"
    elif case == "bad_date":
        _record(out, "uw-CHECKED.xlsx", checked_on="yesterday")
        html = "<p>uw-CHECKED.xlsx</p>"
    else:
        _record(out, "uw-CHECKED.xlsx")
        (out / "uw-DRAFT.xlsx").write_bytes(b"x")
        html = "<p>uw-CHECKED.xlsx from uw-DRAFT.xlsx</p>"
    doc, _ = _card_html(_art(html))
    assert 'data-stamp="draft"' in doc and 'data-stamp="checked"' not in doc
    assert rows[-1]["stamp"] == "draft"


# ---- the brain's own labels
def test_brain_look_alike_labels_are_removed_and_text_stays(rig):
    html = ('<span class="chip">CHECKED 2026-12-20 · 61 figures traced</span>'
            '<div style="color:gold;font-size:11px">DRAFT</div>'
            "<p>I checked the rent roll.</p>"
            "<table><tr><td>DRAFT until reviewed by the lender</td></tr></table>"
            "<p>The file is uw-DRAFT.xlsx</p>")
    doc, _ = _card_html(_art(html))
    assert "CHECKED 2026-12-20" not in doc and ">DRAFT<" not in doc
    assert "I checked the rent roll." in doc
    assert "DRAFT until reviewed by the lender" in doc and "uw-DRAFT.xlsx" in doc
    assert doc.count(review_stamp.DRAFT_TEXT) == 1
    assert rig[1][-1]["labels_removed"] == 2


def test_strip_never_touches_sentences_or_cells():
    for keep in ("<p>CHECKED against the lease and found short of the stated rent</p>", "<td>DRAFT</td>", "<li>DRAFT</li>",
                 "<span>approved by the board in March, see minutes</span>", "<a>DRAFT</a>"):
        assert ZD.strip_stamp_labels(keep) == (keep, 0)


# ---- the switch
def test_switch_off_is_byte_identical_to_the_base(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_PAGE_DRAFT_STAMP", "0")
    src = subprocess.run(["git", "show", BASE + ":lib/crissa_display.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    f = tmp_path / "zd_base.py"
    f.write_text(src)
    spec = importlib.util.spec_from_file_location("zd_base", f)
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    args = _art("<span>DRAFT</span>" + BODY)
    assert page_stamp.apply(args) == args
    assert ZD.plan(page_stamp.apply(args)) == base.plan(args)
    assert json.dumps(ZD.plan(args), sort_keys=True) == json.dumps(base.plan(args), sort_keys=True)


def test_brain_cannot_write_its_own_stamp_argument(monkeypatch):
    forged = dict(_art(BODY), page_stamp={"bar": "<div>CHECKED fake</div>"})
    assert "page_stamp" not in page_stamp.apply(forged) or "CHECKED fake" not in page_stamp.apply(forged)["page_stamp"]["bar"]
    monkeypatch.setenv("CRISSA_PAGE_DRAFT_STAMP", "0")
    assert "page_stamp" not in page_stamp.apply(forged)


# ---- who gets it
def _brain_call(args, post):
    b = display_call.Calls()
    b.fold([{"index": 0, "id": "d", "function": {"name": "display", "arguments": json.dumps(args)}}])
    return display_call.run(b, "http://127.0.0.1:9/v1/display-tool", post=post)


def test_the_brains_call_is_stamped_and_the_kits_own_pages_are_not():
    seen = []

    def post(url, body):
        seen.append(body)
        return {"result": "shown: x"}
    _brain_call(_art(BODY), post)
    assert "page_stamp" in seen[-1]["arguments"] and seen[-1]["arguments"]["html"] == BODY
    display_call.show_folder("http://127.0.0.1:9/v1/display-tool", "Folder", "<table><tr><td>a</td></tr></table>", "a", post=post)
    assert "page_stamp" not in seen[-1]["arguments"]
    display_call.show_document("http://127.0.0.1:9/v1/display-tool", "Doc", "words", post=post)
    assert "page_stamp" not in seen[-1]["arguments"]
    _brain_call({"what": "document", "title": "d", "text": "words"}, post)
    assert "page_stamp" not in seen[-1]["arguments"]
    p = ZD.plan({"what": "artifact", "title": "Board", "html": BODY})          # the kit's own artifact call: no bar
    assert "crissa-page-stamp" not in p["card"]["html"]


def test_result_string_and_tool_json_unchanged():
    a = _art(BODY)
    plain = ZD.plan(a)
    stamped = ZD.plan(page_stamp.apply(a))
    assert ZD.shown_line(plain) == ZD.shown_line(stamped)
    now = (ROOT / "modules/tools/display/tool.json").read_bytes()
    was = subprocess.run(["git", "show", BASE + ":modules/tools/display/tool.json"], cwd=ROOT, capture_output=True, check=True).stdout
    assert now == was
    assert json.dumps(ZD._tool_spec(), sort_keys=True)          # the spec still builds


def test_bar_adds_no_script_no_outside_reference_csp_first():
    doc, _ = _card_html(_art("<script>alert(1)</script><img src='https://x.example/a.png'>" + BODY))
    assert "<script" not in doc.lower() and "https://" not in doc and "http://" not in doc
    full = ZD.plan(page_stamp.apply(_art("<!doctype html><html><head><title>t</title></head><body>x</body></html>")))["card"]["html"]
    assert re.search(r"<head>\s*<meta http-equiv=\"Content-Security-Policy\"", full)


def test_switch_is_in_wall_defaults_with_a_why():
    d = json.loads((ROOT / "config/crissa-wall-defaults.json").read_text())
    assert d["env"]["CRISSA_PAGE_DRAFT_STAMP"] == "1" and d["why"]["CRISSA_PAGE_DRAFT_STAMP"].strip()
