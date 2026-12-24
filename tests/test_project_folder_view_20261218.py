"""b30 12-18 (fillroad, S2): 'open the X project and show me what is in the folder' answers with what IS in the folder (documents and
templates by name and kind, fit for speech) and puts a plain list on the glass through the display tool's own artifact / document call.
A tmp home, no network, no port: the display post is a stand-in."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import board_call as BC  # noqa: E402
from crissa_bridge import display_call, library as L, local_docs, projects as P  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "HOME", tmp_path / "state")
    monkeypatch.setattr(BC, "HOME", tmp_path / "state")
    monkeypatch.setattr(local_docs, "HOME", tmp_path / "state")
    monkeypatch.delenv("CRISSA_PROJECTS", raising=False)
    monkeypatch.delenv("CRISSA_PROJECT_FOLDER_VIEW", raising=False)
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    P.note_asker("bau", True)
    BC.note_asker("bau", True)
    BC.CHANGED["text"] = None
    P.SHOWN.clear()
    yield tmp_path / "state"
    BC.CHANGED["text"] = None


def _xlsx(path: Path, text: str):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="S" sheetId="1" r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>%s</t></is></c></row></sheetData></worksheet>' % text)


def make_folder(home, name="Deal One"):
    d = home / "documents" / "Projects" / name
    d.mkdir(parents=True)
    (d / "01_offering_memo_deal_one.pdf").write_bytes(b"%PDF-1.4 x")
    (d / "05_sales_comps_deal_one.csv").write_text("a,b\n1,2\n")
    _xlsx(d / "02_rent_roll_deal_one.xlsx", "units")
    (d / "template_ic_memo_deal_one.md").write_text("Name: {{deal_name}}\n")
    _xlsx(d / "summary_sheet.xlsx", "{{noi}}")                    # a template by its fields, not by its name
    return d


def test_open_names_the_files_and_not_the_empty_plan(home):
    make_folder(home)
    out = P.v_open({"name": "deal one"})
    assert "empty" not in out.lower().split("files")[0]
    for w in ("offering memo", "rent roll", "sales comps", "ic memo", "summary sheet"):
        assert w in out
    assert "5 files" in out and "3 documents" in out and "2 templates" in out
    assert "/" not in out and ".pdf" not in out                  # names fit for speech, no path dump


def test_empty_plan_is_mentioned_last_or_not_at_all(home):
    make_folder(home)
    out = P.v_open({"name": "Deal One"})
    assert out.index("offering memo") < (out.lower().index("plan") if "plan" in out.lower() else 10 ** 6)


def test_plain_ask_open_shows_the_page_and_says_the_files(home):
    make_folder(home)
    seen = []
    P.SHOW_HOOK = lambda title, html, md: seen.append((title, html, md)) or "shown"
    ask = P.parse("open the Deal One project and show me what is in the folder")
    assert ask == {"op": "open", "name": "Deal One"}
    say = P.turn(ask)
    assert "3 documents" in say and "offering memo" in say
    assert len(seen) == 1 and seen[0][0] == "Deal One"
    html = seen[0][1]
    for f in ("01_offering_memo_deal_one.pdf", "02_rent_roll_deal_one.xlsx", "05_sales_comps_deal_one.csv",
              "template_ic_memo_deal_one.md", "summary_sheet.xlsx"):
        assert f in html
    assert html.lower().count("template") >= 2              # a mark per template
    assert "<table" in html


def test_what_is_in_the_folder_ask_is_a_plain_ask_too(home):
    make_folder(home)
    for t in ("what is in the Deal One folder?", "Crissa, what's in the Deal One folder", "show me the Deal One folder"):
        assert P.parse(t) == {"op": "open", "name": "Deal One"}, t
    assert P.parse("what is in the oven") is None


def test_view_is_a_document_when_artifacts_are_off(home, monkeypatch):
    make_folder(home)
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "0")
    posted = []
    display_call.show_folder("http://x/v1/display-tool", "Deal One", "<table></table>", "- a\n- b",
                             post=lambda url, body: posted.append(body) or {"result": "shown: x"})
    assert posted[0]["arguments"]["what"] == "document" and "- a" in posted[0]["arguments"]["text"]
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    display_call.show_folder("http://x/v1/display-tool", "Deal One", "<table></table>", "- a",
                             post=lambda url, body: posted.append(body) or {"result": "shown: x"})
    assert posted[1]["arguments"]["what"] == "artifact"


def test_hidden_blocked_and_unsupported_files_are_not_listed(home):
    d = make_folder(home)
    (d / ".hidden.pdf").write_bytes(b"x")
    (d / "movie.mp4").write_bytes(b"x")
    (d / ".env").write_text("K=V")
    out = P.v_open({"name": "Deal One"})
    assert "hidden" not in out and "movie" not in out and "5 files" in out


def test_a_plan_with_pieces_is_said_last(home):
    make_folder(home)
    P.run("project", {"verb": "plan", "name": "Deal One", "pieces": [{"title": "Read", "owner": "crissa"}, {"title": "Fill", "owner": "crissa"}]})
    out = P.v_open({"name": "Deal One"})
    assert "offering memo" in out and out.index("offering memo") < out.lower().index("2 piece")


def test_switch_off_is_the_old_answer(home, monkeypatch):
    make_folder(home)
    monkeypatch.setenv("CRISSA_PROJECT_FOLDER_VIEW", "0")
    assert "plan is empty" in P.v_open({"name": "Deal One"})


def test_office_mode_view_is_a_local_page_only(home):
    make_folder(home)
    html = P.folder_page("Deal One", P.folder_rows(P.root() / "Deal One"))[0]
    assert "http://" not in html and "https://" not in html and "<script" not in html.lower()


def test_empty_folder(home):
    d = home / "documents" / "Projects" / "Blank"
    d.mkdir(parents=True)
    out = P.v_open({"name": "Blank"})
    assert "no files" in out.lower()


def test_any_folder_she_may_read_uses_the_file_skill_fence(home, monkeypatch):
    make_folder(home)
    rows, why = P.rows_for_path(str(home / "documents" / "Projects" / "Deal One"))
    assert rows and not why
    rows, why = P.rows_for_path("/etc")
    assert not rows and why


def test_a_word_every_document_carries_is_left_out_of_the_spoken_names(home):
    d = home / "documents" / "Projects" / "Harbor"
    d.mkdir(parents=True)
    for n in ("a_lease_sample.pdf", "b_rent_roll_sample.csv", "c_loan_terms_sample.txt"):
        (d / n).write_text("x")
    out = P.v_open({"name": "Harbor"})
    assert "sample" not in out and "lease" in out and "rent roll" in out


# ---- 'fill the <template>' as a plain ask: the one road is the background job
def test_fill_ask_parses_and_a_value_change_does_not(home):
    for t in ("Fill the underwriting summary template for it.", "fill the IC memo template", "Crissa, fill out the summary template please",
              "fill in the template", "Start a background job to review the Pacific Palms documents and fill the underwriting summary template, then tell me when it is done."):
        assert P.parse(t) and P.parse(t)["op"] == "fill", t
    for t in ("fill the practice template with a 6.5 percent rate", "fill the template and make the rate 7", "what is a template"):
        assert not (P.parse(t) or {}).get("op") == "fill", t


def test_fill_ask_starts_the_job_for_the_open_projects_template(home, monkeypatch):
    from crissa_bridge import job_queue
    make_folder(home)
    started = []
    monkeypatch.setattr(job_queue, "on", lambda *a, **k: True)
    monkeypatch.setattr(job_queue, "run", lambda name, args: started.append((name, args)) or "Started job-1 in the background")
    P.v_open({"name": "Deal One"})
    say = P.turn(P.parse("fill the ic memo template for it"))
    assert "On it" in say and "Deal One" in say and "background" in say
    name, args = started[0]
    assert name == "start_background_job" and args["kind"] == "helpers"
    assert args["args"]["template"] == "Projects/Deal One/template_ic_memo_deal_one.md"
    docs = sorted(Path(x["document"]).name for x in args["args"]["jobs"])
    assert docs == ["01_offering_memo_deal_one.pdf", "02_rent_roll_deal_one.xlsx", "05_sales_comps_deal_one.csv"]   # never a template


def test_fill_ask_with_no_unique_template_goes_to_the_brain(home, monkeypatch):
    from crissa_bridge import job_queue
    make_folder(home)
    monkeypatch.setattr(job_queue, "on", lambda *a, **k: True)
    monkeypatch.setattr(job_queue, "run", lambda *a, **k: "Started job-1")
    assert P.turn(P.parse("fill the template")) is None                 # two templates here: the words do not name one
    assert P.turn(P.parse("fill the nothing like it template")) is None
    monkeypatch.setenv("CRISSA_PROJECT_FILL_ASK", "0")
    assert (P.parse("fill the ic memo template") or {}).get("op") != "fill"
