"""b31 12-27 (S100 mend 1): B DOES NOT LOOP; THE SILENT DROP IS SAID (CRISSA_FILL_NOT_READ_SAID); a cut fill call can start the short job.

Points 1 and 6 of the mend: a tool whose call arrives cut twice in one turn ends the tool rounds (one kit line, no third ask, no 400 road); a
cut fill_template whose template path can be read goes to the short job (1 only; report logs); a paper the fill or review job did not read is
RECORDED (name + a fixed-word reason), footnoted on the DRAFT, counted in the kit's done line, and the review will not stamp CHECKED while one
is recorded. Fakes only: no brain, no network, no port."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
os.environ.setdefault("CRISSA_HOME", tempfile.mkdtemp(prefix="crissa-ear-tests-"))
os.environ.setdefault("RAIL_STT_TURN_JSONL", "0")
os.environ["HOUSE_VOICE_CACHE_URL"] = ""
os.environ["HOUSE_HEAR_HEALTH_URL"] = ""

from crissa_bridge import board_call as BC, display_call as DC, job_chain, job_queue, library as L, local_docs, not_read, review_call, template_fill  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402

GW = {"url": "http://example.invalid/v1", "key": "k", "profile": "crissa"}
CUT = '{"template_path": "Projects/Lantern Wharf/template_issue_list.xlsx", "values": {"clause_1": "Lease s. 2, the term is thirty-s'
_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    st = tmp_path / "state"
    for m in (L, BC, local_docs, template_fill, job_queue):
        monkeypatch.setattr(m, "HOME", st)
    for k in ("CRISSA_PROJECTS", "CRISSA_FILL_SHORT_CALL", not_read.ENV, DC.CUT_ENV, "CRISSA_TEMPLATE_OUT_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv(local_docs.SWITCH_ENV, "1")
    monkeypatch.setenv(template_fill.SWITCH_ENV, "1")
    for m in (BC, local_docs, template_fill, review_call):
        m.note_asker("bau", True)
    yield st


def _xlsx(path: Path, rows: list):
    def cell(r, c, v):
        return '<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % ("ABCDEFGH"[c], r, v)
    body = "".join('<row r="%d">%s</row>' % (i, "".join(cell(i, j, v) for j, v in enumerate(r))) for i, r in enumerate(rows, 1))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook %s><sheets><sheet name="S" sheetId="1" r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets></workbook>' % _NS)
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet %s><sheetData>%s</sheetData></worksheet>' % (_NS, body))


def folder(home, n_docs, name="Wide"):
    d = home / "documents" / "Projects" / name
    d.mkdir(parents=True)
    for i in range(1, n_docs + 1):
        (d / ("%02d_paper.txt" % i)).write_text("Paper %d states %d.\n" % (i, i))
    _xlsx(d / "template_list.xlsx", [["Row", "Call"], ["A", "{{a_call}}"], ["B", "{{b_call}}"]])
    return d


class Queue:
    def __init__(self, monkeypatch):
        self.jobs = []
        monkeypatch.setattr(job_queue, "on", lambda *a, **k: True)
        monkeypatch.setattr(job_queue, "run", self.run)

    def run(self, name, args):
        self.jobs.append(args)
        return "Started job-1 in the background."


# ------------------------------------------------------------------ point 1: B does not loop
def _rig(monkeypatch, mode_cut=True):
    asks, logs = [], []
    monkeypatch.setattr(eb, "_log", logs.append)
    monkeypatch.setitem(DC._JWLOG, "fn", logs.append)
    monkeypatch.setattr(eb, "_env_http_timeout", lambda *a, **k: 0.0)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "1")

    def fake_stream(url, payload, **kw):
        asks.append(json.loads(json.dumps(payload)))
        c = kw.get("calls")
        if c is not None:
            c.fold([{"index": 0, "id": "c%d" % len(asks), "function": {"name": "fill_template", "arguments": CUT}}])   # the brain's call is cut again
        return ""
    monkeypatch.setattr(eb, "_stream_chat_text", fake_stream)
    return asks, logs


def _turn(monkeypatch):
    first = DC.Calls()
    first.fold([{"index": 0, "id": "c0", "function": {"name": "fill_template", "arguments": CUT}}])
    payload = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "fill it"}],
               "tools": [{"type": "function", "function": {"name": "fill_template"}}]}
    said = []
    out = eb._display_round(payload, "", first, GW, None, {}, None, said.append)
    return out, said


def test_two_cut_calls_of_one_tool_end_the_rounds_with_one_kit_line(monkeypatch):
    asks, logs = _rig(monkeypatch)
    out, said = _turn(monkeypatch)
    assert len(asks) == 1                                                       # one ask after the first cut; the second cut ends it (no third ask)
    assert out.endswith(DC.COULD_NOT_FINISH) and DC.COULD_NOT_FINISH == "I couldn't finish that."
    assert said and said[-1].endswith(DC.COULD_NOT_FINISH)
    assert any(r.get("event") == "tool_rounds_ended_cut_twice" and r.get("name") == "fill_template" for r in logs)
    assert any(r.get("event") == "tool_call_cut" for r in logs)


def test_no_400_road_every_history_call_is_valid_json(monkeypatch):
    asks, _ = _rig(monkeypatch)
    _turn(monkeypatch)
    for pl in asks:
        for m in pl["messages"]:
            for tc in m.get("tool_calls") or []:
                json.loads(tc["function"]["arguments"])


def test_the_forced_fill_push_does_not_ask_again_after_a_cut(monkeypatch):
    asks, _ = _rig(monkeypatch)
    from crissa_bridge import job_hold
    monkeypatch.setattr(job_hold, "turn_is_job", lambda: True)
    monkeypatch.setattr(eb, "_fill_push_decision", lambda *a, **k: "push")
    _turn(monkeypatch)
    assert all(not isinstance(p.get("tool_choice"), dict) for p in asks)        # never the forced named fill_template ask


def test_the_cut_kill_switch_keeps_todays_road(monkeypatch):
    monkeypatch.setenv(DC.CUT_ENV, "0")
    asks, logs = _rig(monkeypatch)
    monkeypatch.setattr(eb, "OWN_TOOL_ROUNDS", 2)
    _turn(monkeypatch)
    assert not any(r.get("event") == "tool_rounds_ended_cut_twice" for r in logs)


def test_a_cut_fill_with_a_readable_template_path_starts_the_job_at_1(home, monkeypatch):
    d = folder(home, 3)
    q = Queue(monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_SHORT_CALL", "1")
    cut = '{"template_path": "Projects/Wide/template_list.xlsx", "values": {"a_call": "Lease s. 2, the term is thirty-s'
    c = DC.Calls()
    c.fold([{"index": 0, "id": "f", "function": {"name": "fill_template", "arguments": cut}}])
    rows = []
    monkeypatch.setitem(DC._JWLOG, "fn", rows.append)
    ran = DC.run(c, "http://127.0.0.1:1")
    assert "Started job-1" in ran[0]["result"] and len(q.jobs) == 1 and not DC.cut_names(ran)
    assert any(r["event"] == "fill_cut_short_started" for r in rows)
    assert d


def test_a_cut_fill_at_report_is_logged_as_would_and_is_still_a_cut_row(home, monkeypatch):
    folder(home, 3)
    q = Queue(monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_SHORT_CALL", "report")
    cut = '{"template_path": "Projects/Wide/template_list.xlsx", "values": {"a_call": "x'
    c = DC.Calls()
    c.fold([{"index": 0, "id": "f", "function": {"name": "fill_template", "arguments": cut}}])
    rows = []
    monkeypatch.setitem(DC._JWLOG, "fn", rows.append)
    ran = DC.run(c, "http://127.0.0.1:1")
    assert DC.cut_names(ran) == ["fill_template"] and not q.jobs and any(r["event"] == "fill_cut_short_would" for r in rows)


# ------------------------------------------------------------------ point 6: the silent drop
def test_the_limit_records_the_papers_left_out_on_the_typed_the_bulk_and_the_short_road(home, monkeypatch):
    d = folder(home, 11)
    q = Queue(monkeypatch)
    src = d / "template_list.xlsx"
    assert job_chain.start_fill_job(src)
    nr = q.jobs[-1]["args"]["not_read"]
    assert [x["name"] for x in nr] == ["09_paper.txt", "10_paper.txt", "11_paper.txt"] and {x["why"] for x in nr} == {"limit"}
    a = {"template_path": "Projects/Wide/template_list.xlsx", "jobs": [{"document": "Projects/Wide/01_paper.txt", "brief": "x"}]}
    job_chain._add_folder_docs(a)
    assert len(a["jobs"]) == 8 and [x["name"] for x in a["not_read"]] == ["09_paper.txt", "10_paper.txt", "11_paper.txt"]
    monkeypatch.setenv("CRISSA_FILL_SHORT_CALL", "1")
    r = job_chain.short_to_job({"template_path": "Projects/Wide/template_list.xlsx"})
    assert "Started" in r and q.jobs[-1]["args"]["not_read"]


def test_the_kill_switch_records_nothing(home, monkeypatch):
    d = folder(home, 11)
    q = Queue(monkeypatch)
    monkeypatch.setenv(not_read.ENV, "0")
    job_chain.start_fill_job(d / "template_list.xlsx")
    assert "not_read" not in q.jobs[-1]["args"]


def test_reasons_are_a_closed_set_and_the_cap_and_unreadable_papers_are_named():
    d = {"docs": [{"file": "/x/a.pdf", "facts": [{"fact": "f"}], "error": ""}, {"file": "/x/b.pdf", "facts": [], "error": "could not open the file"},
                  {"file": "/x/c.bin", "facts": [], "error": "unsupported kind"}, {"file": "/x/d.txt", "facts": [{"fact": "g"}], "error": ""}]}
    sent = "DOCUMENT a.pdf\n- f = 1 [p1]\n[cut]"
    nr = not_read.of_job(d, {"not_read": [{"name": "z.txt", "why": "limit"}]}, sent)
    got = {x["name"]: x["why"] for x in nr}
    assert got == {"z.txt": "limit", "b.pdf": "unreadable", "c.bin": "unsupported", "d.txt": "cap"}
    assert all(x["why"] in not_read.REASONS for x in nr)
    assert not_read.entry("q", "free text from a document")["why"] == "unreadable"


def _draft(home, monkeypatch, nr):
    out = home / "outputs"
    out.mkdir(parents=True)
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    d = folder(home, 2)
    template_fill.set_not_read(nr, not_read.footnote(nr) if nr else "")
    try:
        r = template_fill.run(template_fill.NAME, {"template_path": "Projects/Wide/template_list.xlsx", "output_name": "x", "values": {"a_call": "Yes", "b_call": "No"}})
    finally:
        template_fill.set_not_read(None, "")
    return r, out, d


def test_the_draft_carries_a_footnote_naming_the_papers_and_the_record_lists_them(home, monkeypatch):
    nr = [{"name": "09_paper.txt", "why": "limit"}, {"name": "10_paper.txt", "why": "cap"}]
    r, out, _ = _draft(home, monkeypatch, nr)
    assert r.startswith("Wrote"), r
    f = next(p for p in out.iterdir() if p.suffix == ".xlsx")
    with zipfile.ZipFile(f) as z:
        text = z.read("xl/worksheets/sheet1.xml").decode()
    assert "Not read" in text and "09_paper.txt" in text and "10_paper.txt" in text and "eight-paper" in text
    rec = json.loads(next(p for p in out.iterdir() if p.name.endswith(".review.json")).read_text())
    assert [x["name"] for x in rec["not_read"]] == ["09_paper.txt", "10_paper.txt"] and "read_as" not in rec


def test_a_draft_with_all_papers_read_has_no_not_read_line(home, monkeypatch):
    r, out, _ = _draft(home, monkeypatch, [])
    f = next(p for p in out.iterdir() if p.suffix == ".xlsx")
    with zipfile.ZipFile(f) as z:
        assert "Not read" not in z.read("xl/worksheets/sheet1.xml").decode()
    assert "not_read" not in json.loads(next(p for p in out.iterdir() if p.name.endswith(".review.json")).read_text())


def test_the_review_will_not_stamp_checked_while_a_paper_is_not_read(home, monkeypatch):
    nr = [{"name": "09_paper.txt", "why": "limit"}]
    r, out, _ = _draft(home, monkeypatch, nr)
    draft = next(p.name for p in out.iterdir() if p.suffix == ".xlsx")
    res = review_call.run("review_deliverable", {"deliverable": draft}, out_dir=out)
    assert "NOT READ" in res and "09_paper.txt" in res and not any("CHECKED" in p.name for p in out.iterdir() if p.suffix == ".xlsx")
    assert any("NOT READ" in f for f in review_call.LAST_DETAIL.get("flags") or [])


def test_the_review_at_report_logs_would_and_does_not_add_the_flag(home, monkeypatch):
    nr = [{"name": "09_paper.txt", "why": "limit"}]
    r, out, _ = _draft(home, monkeypatch, nr)
    draft = next(p.name for p in out.iterdir() if p.suffix == ".xlsx")
    monkeypatch.setenv(not_read.ENV, "report")
    rows = []
    monkeypatch.setitem(DC._JWLOG, "fn", rows.append)
    review_call.run("review_deliverable", {"deliverable": draft}, out_dir=out)
    assert not any("NOT READ" in f for f in review_call.LAST_DETAIL.get("flags") or []) and any(r["event"] == "review_not_read_would" for r in rows)


def test_the_done_line_tail_counts_the_papers():
    assert not_read.done_tail([]) == ""
    assert "3 papers were not read" in not_read.done_tail([{"name": "a", "why": "limit"}] * 3)
    assert "1 paper was not read" in not_read.done_tail([{"name": "a", "why": "limit"}])


# ------------------------------------------------------------------ mend 2: held, timeout, no text, part, compare
def test_a_paper_held_for_heat_is_recorded_with_the_word_held(home, monkeypatch, tmp_path):
    from crissa_bridge import helpers_call
    monkeypatch.setattr(job_chain, "HOME", home)
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(tmp_path / "no-such.json"))
    helpers_call.note_asker("bau", True)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "memo.txt").write_text("Price: $9,600,000.\n")
    (docs / "second.txt").write_text("Rent: $5,000.\n")
    cfg = helpers_call.config()
    cfg["heat_wait_s"] = 0
    r = helpers_call.run_helpers([{"document": "memo.txt", "brief": "price"}, {"document": "second.txt", "brief": "rent"}], roots=[docs], cfg=cfg,
                                 ask=lambda m: pytest.fail("no helper may start hot"), heat=lambda: {"cpu": 86.0, "half": 80.0, "card": 60.0},
                                 sleep=lambda s: None, user=True)
    assert len(r["held"]) == 2
    job_chain.save_facts("jheld", [x for x in r["results"] if x], held=r["held"])
    nr = not_read.of_job(job_chain._load("jheld"), {})
    assert [(x["name"], x["why"]) for x in nr] == [("memo.txt", "held"), ("second.txt", "held")]


def test_the_hand_over_in_helpers_call_passes_the_held_papers():
    import inspect
    from crissa_bridge import helpers_call
    assert "held=r.get(\"held\")" in inspect.getsource(helpers_call.job_step)


def test_timeout_and_no_text_and_part_have_their_own_words():
    d = {"docs": [{"file": "/x/slow.pdf", "facts": [], "error": "stopped: past its time limit"},
                  {"file": "/x/scan.pdf", "facts": [], "error": "scan.pdf has no readable text (a scanned page needs OCR, not built yet)"},
                  {"file": "/x/big.docx", "facts": [{"fact": "A"}, {"fact": "B"}, {"fact": "C"}], "error": ""}]}
    d["docs"].append({"file": "/x/empty.xlsx", "facts": [], "error": "the helper found nothing it could prove", "parts": 1, "answered": 1})      # read (1 of 1 parts answered), gave nothing: still read
    sent = "DOCUMENT big.docx\n- A = 1 [p1]\n[cut]"
    got = {x["name"]: (x["why"], x.get("share")) for x in not_read.of_job(d, {}, sent)}
    assert got == {"slow.pdf": ("timeout", None), "scan.pdf": ("no_text", None), "big.docx": ("part", "1 of 3 facts")}
    assert "big.docx (read in part, 1 of 3 facts)" in not_read.footnote(not_read.of_job(d, {}, sent))


def test_a_compare_job_records_the_papers_past_the_limit(monkeypatch):
    a = {"template_path": "t.xlsx", "jobs": [{"document": "deal_a/%02d.txt" % i, "brief": "x"} for i in range(10)]}
    monkeypatch.setattr(job_chain, "is_compare", lambda x: True)
    monkeypatch.setattr(job_chain, "wants_chain", lambda x: True)
    monkeypatch.setattr(job_chain, "deals_of", lambda x: ["a"])
    monkeypatch.setattr(job_chain, "_folder_of", lambda d: "a")
    job_chain.validate(a)
    assert [x["name"] for x in a["not_read"]] == ["08.txt", "09.txt"]


def test_no_core_list_ships_in_the_folder_facts_worker():
    import inspect
    from crissa_bridge import folder_facts
    src = inspect.getsource(folder_facts)
    assert "CPUS" not in src and "sched_setaffinity" not in src
    cfg = json.loads((ROOT / "config" / "crissa-switches.json").read_text())
    assert not [x for x in cfg["switches"] if "FOLDER_FACTS_CPUS" in x["name"]]


# ------------------------------------------------------------------ mend 3
def test_the_helpers_numbers_decide_never_a_sentence():
    same = "the helper found nothing it could prove"
    d = {"docs": [{"file": "/x/cover.docx", "facts": [], "error": same, "parts": 2, "answered": 2},          # read, nothing in it: READ
                  {"file": "/x/dead.pdf", "facts": [], "error": same, "parts": 3, "answered": 0},            # no part answered: not read
                  {"file": "/x/half.pdf", "facts": [{"fact": "f"}], "error": "", "parts": 4, "answered": 1}]}   # some parts: in part
    got = {x["name"]: (x["why"], x.get("share")) for x in not_read.of_job(d, {})}
    assert got == {"dead.pdf": ("error", None), "half.pdf": ("part", "1 of 4 parts")}


def test_a_helper_whose_every_part_fails_returns_no_part_answered(tmp_path, monkeypatch):
    from crissa_bridge import helpers_call
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(tmp_path / "no-such.json"))
    helpers_call.note_asker("bau", True)
    docs = tmp_path / "d"
    docs.mkdir()
    (docs / "memo.txt").write_text("Price: $9,600,000.\n")

    def boom(m):
        raise RuntimeError("brain down")
    r = helpers_call.run_helper("price", "memo.txt", roots=[docs], ask=boom, user=True)
    assert r["parts"] == 1 and r["answered"] == 0 and r["error"].startswith("no part of the paper was answered")
    ok = helpers_call.run_helper("price", "memo.txt", roots=[docs], ask=lambda m: json.dumps({"facts": [], "calcs": [], "not_found": []}), user=True)
    assert ok["answered"] == ok["parts"] == 1 and ok["error"]                      # read; nothing in it
    d = {"docs": [dict(file="/x/memo.txt", facts=[], error=r["error"], parts=r["parts"], answered=r["answered"]),
                  dict(file="/x/cover.txt", facts=[], error=ok["error"], parts=ok["parts"], answered=ok["answered"])]}
    assert [(x["name"], x["why"]) for x in not_read.of_job(d, {})] == [("memo.txt", "error")]


def test_save_facts_keeps_the_numbers(home, monkeypatch):
    monkeypatch.setattr(job_chain, "HOME", home)
    job_chain.save_facts("jn", [{"file": "a.txt", "facts": [], "parts": 3, "answered": 1, "error": ""}])
    assert job_chain._load("jn")["docs"][0]["parts"] == 3 and job_chain._load("jn")["docs"][0]["answered"] == 1


def test_an_eml_beside_the_template_is_named_unsupported_on_every_road(home, monkeypatch):
    d = folder(home, 3)
    (d / "old_scans_from_the_landlord.zip").write_text("From: a@b.c\n\nbody\n")
    q = Queue(monkeypatch)
    job_chain.start_fill_job(d / "template_list.xlsx")
    assert {"name": "old_scans_from_the_landlord.zip", "why": "unsupported"} in q.jobs[-1]["args"]["not_read"]
    a = {"template_path": "Projects/Wide/template_list.xlsx", "jobs": [{"document": "Projects/Wide/01_paper.txt", "brief": "x"}]}
    job_chain._add_folder_docs(a)
    assert {"name": "old_scans_from_the_landlord.zip", "why": "unsupported"} in a["not_read"]
