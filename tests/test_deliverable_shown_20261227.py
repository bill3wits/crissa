"""b31 12-27 CRISSA_DELIVERABLE_SHOWN (S109): the kit puts a skeleton of a finished sheet or memo on the display; the brain is given one
fact while it is up; the shape of every spoken reply is measured. Real files from the 12-27 spoken round (tests/ear/bridge/fixtures/
deliverable_shown: invented demo papers, trimmed records), a fake screen, a fake display road: nothing is opened on a real screen."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
os.environ.setdefault("CRISSA_HOME", tempfile.mkdtemp(prefix="crissa-ear-tests-"))
os.environ["HOUSE_VOICE_CACHE_URL"] = ""
os.environ["HOUSE_HEAR_HEALTH_URL"] = ""

from crissa_bridge import deliverable_shown as D  # noqa: E402
from crissa_bridge import display_call, job_queue  # noqa: E402

FIX = ROOT / "tests" / "ear" / "bridge" / "fixtures" / "deliverable_shown"
SW = D.SWITCH_ENV
REAL_PRECALL = display_call.precall


def _rec(name: str) -> dict:
    return json.loads((FIX / (Path(name).stem + ".review.json")).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(SW, raising=False)
    monkeypatch.delenv("CRISSA_SPOKEN_ANSWER_HABIT", raising=False)
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "0")
    D.forget()
    D._STATE.update(log=None, get_screen=None, post=None, url="", would=None, pending=None)


class Rig:
    """A fake display road and a fake screen; the gate is the real one unless a test replaces it."""

    def __init__(self, monkeypatch, tmp_path, screen=None, permitted=True, fake=True):
        self.posts, self.rows = [], []
        self.screen = screen if screen is not None else {"up": False}
        self.out = tmp_path / "outputs"
        self.out.mkdir(parents=True, exist_ok=True)
        for f in FIX.iterdir():
            shutil.copy(f, self.out / f.name)
        if fake:
            monkeypatch.setattr(D, "_gate", lambda args, text, turn=False: "" if permitted else "the room is not Secure")
        monkeypatch.setattr(D, "_office", lambda: False)

    def post(self, url, body):
        self.posts.append(body)
        return {"result": "shown: %s (document, 20 lines)" % body["arguments"].get("title")}

    def job(self, name, kind="judge"):
        return {"id": "job-9", "kind": kind, "args": {"name": name, "out_dir": str(self.out)}, "created": 0.0}

    def run(self, name, **kw):
        return D.show_for_job(self.job(name), get_screen=lambda: self.screen, post=self.post, url="http://x/v1/display-tool",
                              log=self.rows.append, done_words=kw.get("done_words", 0))


# ---------------------------------------------------------------- the switch
def test_mode_values():
    assert D.mode({}) == "report"                                  # ships report
    assert D.mode({SW: "0"}) == "0" and D.mode({SW: "off"}) == "0"
    assert D.mode({SW: "1"}) == "1" and D.mode({SW: "on"}) == "1"
    assert D.mode({SW: ""}) == "report" and D.mode({SW: "banana"}) == "report"   # unknown never acts


def test_shipped_values_in_wall_defaults():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert d["env"][SW] == "report" and d["env"]["CRISSA_SPOKEN_ANSWER_HABIT"] == "0"
    assert d["why"][SW] and d["why"]["CRISSA_SPOKEN_ANSWER_HABIT"]
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    flat = json.dumps(docs)
    assert SW in flat and "CRISSA_SPOKEN_ANSWER_HABIT" in flat


# ---------------------------------------------------------------- the skeleton
def test_sheet_skeleton_counts_and_status():
    sk = D.skeleton(FIX / "underwriting_summary_pacific_palms-CHECKED.xlsx", _rec("underwriting_summary_pacific_palms-CHECKED.xlsx"))
    assert sk["kind"] == "sheet" and sk["status"].startswith("CHECKED, 43 figures")
    assert sk["n_rows"] == 25 and sk["n_not_read"] == 0 and sk["title"] == D.TITLE_PREFIX + sk["name"]
    labels = [r["label"] for r in sk["rows"]]
    assert "Annual Debt Service" in labels and "Notes" not in labels            # the notes foot is not a row
    assert not any(r["label"].startswith(("rate %", "03_loan")) for r in sk["rows"])
    assert sk["n_starred"] >= 3 and all(r["star"] for r in sk["rows"][: sk["n_starred"]])   # starred rows first


def test_flagged_rows_first_and_marked():
    name = "lantern_wharf_issue_list_draft2-CHECKED.xlsx"
    rec = _rec(name)
    field = next(f for f in rec["fields"] if f["name"] == "finding_4")
    rec["last_reasons"] = [{"kind": "MISMATCH", "field": "finding_4", "value": field["value"], "says": "x", "where": ""}]
    rec["last_flags"] = ["MISMATCH"]
    sk = D.skeleton(FIX / name, rec)
    assert sk["rows"][0]["flag"] and sk["rows"][0]["label"] == "Early termination right"
    assert sk["n_flagged"] == 1
    assert "[!] Early termination right" in D.render_text(sk)


def test_long_finding_shows_head_and_last_sentence():
    sk = D.skeleton(FIX / "lantern_wharf_issue_list_draft2-CHECKED.xlsx", _rec("lantern_wharf_issue_list_draft2-CHECKED.xlsx"))
    row = next(r for r in sk["rows"] if r["label"] == "Early termination right")
    assert " … " in row["value"] and row["value"].endswith("standard.") and len(row["value"]) <= D.MAX_VALUE + 10


def test_papers_not_read_from_the_job_and_from_the_check():
    name = "investment_summary_harborline_v2-DRAFT.xlsx"
    sk = D.skeleton(FIX / name, _rec(name))
    assert sk["n_not_read"] == 10 and sk["status"].startswith("DRAFT")
    sk2 = D.skeleton(FIX / name, _rec(name), not_read=[{"name": "a.pdf", "why": "limit"}, {"name": "b.eml", "why": "unsupported"}])
    assert sk2["n_not_read"] == 2                                              # the job's own list wins


def test_a_102_row_sheet_is_bounded(tmp_path):
    rows = [["Field", "Value"]] + [["Row %d" % i, "value %d" % i] for i in range(1, 103)] + [["Notes", ""], ["* a note line", ""], ["more note", ""]]
    p = tmp_path / "big-DRAFT.xlsx"
    _xlsx(p, rows)
    sk = D.skeleton(p, {})
    assert sk["n_rows"] == 102 and len(sk["rows"]) == D.MAX_ROWS and sk["more"] == 72
    text = D.render_text(sk)
    assert len(text) <= D.MAX_CHARS and "72 more rows are in the file" in text
    assert "Row 31" not in text and "Row 30" in text                          # sheet order after the (here absent) flagged rows
    assert D.skeleton(tmp_path / "x.pdf", {}) is None                          # a kind with no structure


def test_memo_skeleton_from_headings_and_label_pairs():
    sk = D.skeleton(FIX / "lantern_wharf_review_memo_draft-DRAFT.docx", _rec("lantern_wharf_review_memo_draft-DRAFT.docx"))
    assert sk["kind"] == "memo" and sk["doc_title"].startswith("ALDER")
    labels = [r["label"] for r in sk["rows"]]
    assert "Premises" in labels and "Security deposit" in labels and "Recommendation" in labels
    assert not any(l.lower().startswith("draft") for l in labels)               # the stamp line is not a heading
    assert next(r for r in sk["rows"] if r["label"] == "Security deposit")["value"] == "$108,500.00"


def test_html_is_escaped_and_names_the_file():
    sk = D.skeleton(FIX / "underwriting_summary_pacific_palms-CHECKED.xlsx", _rec("underwriting_summary_pacific_palms-CHECKED.xlsx"))
    sk["rows"][0]["value"] = "<script>x</script>"
    h = D.render_html(sk)
    assert "<script>" not in h and "&lt;script&gt;" in h and sk["name"] in h


# ---------------------------------------------------------------- showing it
def test_report_shows_nothing_and_logs_what_would_be(monkeypatch, tmp_path):
    r = Rig(monkeypatch, tmp_path)
    row = r.run("underwriting_summary_pacific_palms-DRAFT.xlsx", done_words=31)
    assert r.posts == [] and row["event"] == "deliverable_shown_would" and row["permitted"] is True
    assert row["rows"] == 25 and row["done_line_words"] == 31 and row["would_replace"] == "nothing"
    assert D._STATE["sk"] is None                                              # nothing is recorded as shown


def test_switch_zero_is_silent(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "0")
    r = Rig(monkeypatch, tmp_path)
    assert r.run("underwriting_summary_pacific_palms-DRAFT.xlsx") == {} and r.posts == [] and r.rows == []


def test_one_posts_the_skeleton_through_the_display_road(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    row = r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert len(r.posts) == 1 and row["event"] == "deliverable_shown" and row["result_ok"]
    b = r.posts[0]
    assert b["name"] == "display" and b["arguments"]["what"] == "document" and b["arguments"]["secure"] is True
    assert b["arguments"]["title"].startswith(D.TITLE_PREFIX) and "Annual Debt Service" in b["arguments"]["text"]
    assert "-CHECKED" in b["arguments"]["title"] or "-DRAFT" in b["arguments"]["title"]
    assert D._STATE["title"] == b["arguments"]["title"]


def test_the_checked_copy_is_shown_when_one_was_written(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert "-CHECKED.xlsx" in r.posts[0]["arguments"]["title"] and "CHECKED, 43 figures" in r.posts[0]["arguments"]["text"]


def test_artifact_road_carries_the_record_stamp(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    r = Rig(monkeypatch, tmp_path)
    r.run("investment_summary_harborline_v2-DRAFT.xlsx")                       # no CHECKED copy: the page names a DRAFT file
    a = r.posts[0]["arguments"]
    assert a["what"] == "artifact" and "<table>" in a["html"] and 'data-stamp="draft"' in a["page_stamp"]["bar"]


def test_not_permitted_shows_nothing_and_says_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path, permitted=False)
    row = r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert r.posts == [] and row["permitted"] is False and row["why"] == "the room is not Secure" and D._STATE["sk"] is None


@pytest.mark.parametrize("screen,posts", [
    ({"up": False}, 1),
    ({"up": True, "title": D.TITLE_PREFIX + "older-DRAFT.xlsx"}, 1),             # the kit's own earlier skeleton
    ({"up": True, "title": D.WORK_PAGE_TITLE}, 1),                              # the job's work page
    ({"up": True, "title": "Lease 2021", "doc": "the lease text"}, 0),          # a document the person opened
    ({"up": True, "title": "Board"}, 0),
    (None, 0),                                                                  # unreadable = taken
])
def test_what_it_may_replace(monkeypatch, tmp_path, screen, posts):
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    r.screen = screen
    row = r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert len(r.posts) == posts
    if not posts:
        assert row["permitted"] is False and row["why"].startswith("the screen")


def test_office_log_keeps_shape_not_the_name(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "report")
    r = Rig(monkeypatch, tmp_path)
    monkeypatch.setattr(D, "_office", lambda: True)
    row = r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert "file" not in row and row["rows"] == 25
    assert "Pacific" not in json.dumps(row)


def test_a_helpers_job_finds_its_newest_deliverable(monkeypatch, tmp_path):
    from crissa_bridge import job_chain, job_facts
    r = Rig(monkeypatch, tmp_path)
    monkeypatch.setattr(job_facts, "_outputs_dir", lambda: r.out)
    monkeypatch.setattr(job_chain, "_deal_keys", lambda a: ["/x/Projects/Deal"])
    now = 1798400000.0
    for f in r.out.glob("*.review.json"):
        d = json.loads(f.read_text())
        d["made_at"] = now - 5000                                              # all older than the job ...
        f.write_text(json.dumps(d))
    p = r.out / "underwriting_summary_pacific_palms-DRAFT.review.json"
    d = json.loads(p.read_text())
    d["made_at"] = now + 3                                                     # ... but this one
    p.write_text(json.dumps(d))
    monkeypatch.setattr(job_facts.time, "time", lambda: now + 10)
    job = {"id": "job-1", "kind": "helpers", "args": {"template": "t.xlsx", "jobs": []}, "created": now}
    got = D.find_for_job(job)
    assert got and got["path"].name == "underwriting_summary_pacific_palms-CHECKED.xlsx"
    assert D.find_for_job(dict(job, kind="hello")) is None


def test_listener_only_on_done_of_helpers_or_judge(monkeypatch):
    seen = []
    monkeypatch.setattr(D, "show_for_job", lambda job, **kw: seen.append(job["id"]))
    D.on_job("step_done", {"id": "a", "kind": "judge"})
    D.on_job("done", {"id": "b", "kind": "other"})
    monkeypatch.setenv(SW, "0")
    D.on_job("done", {"id": "c", "kind": "judge"})
    assert seen == []
    monkeypatch.delenv(SW)
    import time
    D.on_job("done", {"id": "d", "kind": "judge", "steps": [], "title": "t", "state": "done"})
    time.sleep(0.3)
    assert seen == ["d"]


def test_start_registers_once_and_off_does_not(monkeypatch):
    monkeypatch.setattr(job_queue, "LISTENERS", [])
    assert D.start() and D.start() and job_queue.LISTENERS.count(D.on_job) == 1
    monkeypatch.setenv(SW, "0")
    monkeypatch.setattr(job_queue, "LISTENERS", [])
    assert D.start() is False and job_queue.LISTENERS == []


# ---------------------------------------------------------------- B: the one fact
def _shown(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    r.run("investment_summary_harborline_v2-DRAFT.xlsx")
    return r


def test_note_is_one_fact_when_the_skeleton_is_up(monkeypatch, tmp_path):
    r = _shown(monkeypatch, tmp_path)
    t = r.posts[0]["arguments"]["title"]
    line = D.note(lambda: {"up": True, "title": t})
    assert line.startswith(" The kit has put the deliverable on the display: ")
    assert "investment_summary_harborline_v2-DRAFT.xlsx" in line and "10 papers not read" in line and line.endswith("Its rows are on the screen in front of the person now.")
    assert not any(w in line.lower() for w in ("say ", "answer ", "do not", "don't", "never", "should", "must"))     # a fact, never an instruction


def test_note_is_nothing_when_nothing_shows(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    assert D.note(lambda: {"up": True, "title": "x"}) == ""                    # nothing was shown
    r = _shown(monkeypatch, tmp_path)
    assert D.note(lambda: {"up": True, "title": "A lease"}) == ""               # the person opened something else since
    assert D.note(lambda: {"up": False}) == "" and D.note(lambda: None) == ""


def test_the_bridge_carries_the_note_and_the_rows_of_shape():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert "deliverable_shown.note(None, _log)" in src and "deliverable_shown.reply_row(content" in src
    assert "deliverable_shown.start(_log, get_screen or _screen_now, DISPLAY_TOOL_URL, post=post)" in src and "deliverable_shown.show_pending(_log)" in src and "habit_note" not in src


# ---------------------------------------------------------------- C: shape, habit
def test_reply_row_counts_words_and_sentences_only(monkeypatch, tmp_path):
    rows = []
    row = D.reply_row("The file is a draft. Two rows are flagged! Want the list?", job_done=True, log=rows.append)
    assert row["words"] == 12 and row["sentences"] == 3 and row["skeleton_showing"] is False and row["job_done_turn"] is True
    assert "text" not in row and rows == [row]
    r = _shown(monkeypatch, tmp_path)
    assert D.reply_row("Short.", log=rows.append)["skeleton_showing"] is True
    monkeypatch.setenv(SW, "0")
    assert D.reply_row("Short.") == {}


# ================================================================ MEND 1 (the foreman's read-back, points 1 to 10)
def _rig_real_gate(monkeypatch, tmp_path, **kw):
    """A rig whose gate is the real `_gate` (so the display tool's own function and the room check run), with the fakes the box does not have."""
    from crissa_bridge import tool_gate_call
    r = Rig(monkeypatch, tmp_path, fake=False, **kw)
    monkeypatch.setattr(display_call, "_is_user_now", lambda: True)
    monkeypatch.setattr(display_call, "precall", lambda name, args, out, mark_turn=True: None)
    monkeypatch.setattr(tool_gate_call, "secure_room_check", lambda *a, **k: None)
    return r


def test_1_report_writes_no_page_stamp_row_and_only_its_own_row(monkeypatch, tmp_path):
    from crissa_bridge import page_stamp
    seen = []
    monkeypatch.setattr(page_stamp, "_LOG", {"fn": seen.append})
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    monkeypatch.setenv(SW, "report")
    r = Rig(monkeypatch, tmp_path)
    monkeypatch.setattr(D, "_office", lambda: True)
    row = r.run("investment_summary_harborline_v2-DRAFT.xlsx")
    assert seen == [] and r.rows == [row] and r.posts == []
    assert "harborline" not in json.dumps(r.rows).lower()                       # Office: shape only, not the file's name


def test_1b_at_one_the_page_is_stamped_just_before_the_post(monkeypatch, tmp_path):
    from crissa_bridge import page_stamp
    seen = []
    monkeypatch.setattr(page_stamp, "_LOG", {"fn": seen.append})
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    r.run("investment_summary_harborline_v2-DRAFT.xlsx")
    assert len(seen) == 1 and seen[0]["event"] == "page_stamp" and len(r.posts) == 1


def test_2_nobody_checked_in_the_room_shows_nothing_and_keeps_it_ready(monkeypatch, tmp_path):
    from crissa_bridge import tool_gate_call
    monkeypatch.setenv(SW, "1")
    r = _rig_real_gate(monkeypatch, tmp_path)
    monkeypatch.setattr(tool_gate_call, "ROOM_SECURE", lambda: False)
    monkeypatch.setattr(tool_gate_call, "FACE_NOW", lambda: (False, None))
    row = r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert r.posts == [] and row["permitted"] is False and row["why"] == D.NOBODY and row["kept_s"] == 900
    assert D._STATE["pending"] and D._STATE["sk"] is None


@pytest.mark.parametrize("room,face,ok", [(True, (False, None), True), (False, (True, 4.0), True), (False, (False, None), False)])
def test_2b_room_secure_or_fresh_face_lets_it_by(monkeypatch, tmp_path, room, face, ok):
    from crissa_bridge import tool_gate_call
    monkeypatch.setenv(SW, "1")
    _rig_real_gate(monkeypatch, tmp_path)
    monkeypatch.setattr(tool_gate_call, "ROOM_SECURE", lambda: room)
    monkeypatch.setattr(tool_gate_call, "FACE_NOW", lambda: face)
    assert (D._gate({"what": "document"}, "x") == "") is ok
    assert D._gate({"what": "document"}, "x", turn=True) == ""                  # a recognised turn is the check of the person


def test_2c_the_pending_show_comes_at_the_next_recognised_turn_and_is_bounded(monkeypatch, tmp_path):
    import time
    from crissa_bridge import tool_gate_call
    monkeypatch.setenv(SW, "1")
    r = _rig_real_gate(monkeypatch, tmp_path)
    monkeypatch.setattr(tool_gate_call, "ROOM_SECURE", lambda: False)
    monkeypatch.setattr(tool_gate_call, "FACE_NOW", lambda: (False, None))
    r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    D._STATE.update(get_screen=lambda: r.screen, post=r.post, url="http://x", log=r.rows.append)
    assert D.show_pending(r.rows.append) is True
    for _ in range(40):
        if r.posts:
            break
        time.sleep(0.05)
    assert len(r.posts) == 1 and D._STATE["pending"] is None                   # shown with no room check: the turn is the check
    assert D.show_pending() is False                                           # only once
    r2 = _rig_real_gate(monkeypatch, tmp_path / "b")
    D._STATE["pending"] = {"job": r2.job("underwriting_summary_pacific_palms-DRAFT.xlsx"), "t": time.time() - D.PENDING_MAX_S - 5}
    assert D.show_pending(r2.rows.append) is False and r2.rows[0]["event"] == "deliverable_pending_dropped"


def test_3_the_value_column_is_the_one_the_fill_wrote_not_the_widest():
    n = "r-harborline-v2-DRAFT.xlsx"
    sk = D.skeleton(FIX / n, _rec(n))
    text = D.render_text(sk)
    assert "Asking price: $11,250,000" in text and "Property name: HARBORLINE COMMONS" in text and "Year built / renovated: 1998 / renovated 2016" in text
    assert "Stated in the broker flyer" not in text                            # the reviewer notes column is never the value
    assert "T-12 net operating income (EGI less tot…: $742,600" in text


def test_3b_the_records_own_text_replaces_the_readers_raw_figure():
    n = "r-palms-held-DRAFT.xlsx"
    text = D.render_text(D.skeleton(FIX / n, _rec(n)))
    assert "Annual Debt Service: $461,049.04" in text and "Going-In Cap Rate (T-12): 5.7583%" in text and "0.057583" not in text


def test_3c_an_issue_list_shows_the_finding_with_its_call_not_the_clause_column():
    n = "r-lease-issues-CHECKED.xlsx"
    text = D.render_text(D.skeleton(FIX / n, _rec(n)))
    assert "Rent charged:" in text and "This does not meet the standard." in text and "(02_office_lease_invented.docx)" in text
    assert "Audit right: Clause" not in text


def test_4_a_held_row_shows_its_reason_in_plain_words_and_is_marked():
    n = "r-palms-held-DRAFT.xlsx"
    sk = D.skeleton(FIX / n, _rec(n))
    text = D.render_text(sk)
    assert sk["n_flagged"] == 1 and sk["rows"][0]["flag"] and sk["rows"][0]["label"].startswith("Key Risks")
    assert "Held because:" in text and "confirm from a second non-OCR source" in text and "OCR ONLY" not in text and "_" not in text.split("Rows:")[1].split("\n\n")[0]
    n = "r-harborline-v2-DRAFT.xlsx"
    text = D.render_text(D.skeleton(FIX / n, _rec(n)))
    assert "no document states it; a calculation gives it" in text


def test_4b_shown_first_is_said_only_when_a_row_is_marked():
    n = "r-palms-held-DRAFT.xlsx"
    rec = _rec(n)
    rec["last_reasons"] = [{"kind": "MISMATCH", "field": "no_such_field", "value": "", "says": "the figure is off"}]
    sk = D.skeleton(FIX / n, rec)
    text = D.render_text(sk)
    assert sk["n_flagged"] == 0 and sk["n_held"] == 1 and "shown first" not in text and "Held because:" in text and "the figure is off" in text
    many = _rec(n)
    many["last_reasons"] = [{"kind": "x", "field": "f%d" % i, "value": "", "says": "reason-%d" % i} for i in range(5)]
    t2 = D.render_text(D.skeleton(FIX / n, many))
    assert "- 2 more" in t2 and "reason-3" not in t2 and "reason-2" in t2


def _shown_one(monkeypatch, tmp_path, name="underwriting_summary_pacific_palms-DRAFT.xlsx"):
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    r.run(name)
    D._STATE.update(get_screen=lambda: r.screen, log=r.rows.append, post=r.post, url="http://x/v1/display-tool")
    r.screen = {"up": True, "title": D._STATE["title"]}
    return r


def test_5_never_stale_a_changed_record_takes_the_skeleton_down_and_draws_it_again(monkeypatch, tmp_path):
    import time
    r = _shown_one(monkeypatch, tmp_path, "underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert "-CHECKED" in D._STATE["title"]                                       # the fixture's CHECKED copy was chosen
    (r.out / "underwriting_summary_pacific_palms-CHECKED.xlsx").unlink()           # the file is replaced: the DRAFT is shown now ...
    (r.out / "underwriting_summary_pacific_palms-CHECKED.review.json").unlink()
    assert D.note() == "" and D._STATE["sk"] is None                              # ... the old line is gone with the old page
    for _ in range(40):
        if len(r.posts) >= 2:
            break
        time.sleep(0.05)
    assert len(r.posts) == 2 and "-DRAFT" in r.posts[1]["arguments"]["title"] and any(x["event"] == "deliverable_stale" for x in r.rows)
    r.screen = {"up": True, "title": D._STATE["title"]}
    assert "DRAFT" in D.note()


def test_5b_the_file_gone_or_the_page_gone_forgets_it(monkeypatch, tmp_path):
    r = _shown_one(monkeypatch, tmp_path)
    r.screen = {"up": True, "title": "Something else"}                            # another page was shown
    assert D.note() == "" and D._STATE["sk"] is None
    r = _shown_one(monkeypatch, tmp_path)
    for f in r.out.glob("underwriting_summary_pacific_palms*"):
        f.unlink()
    assert D.note() == "" and D._STATE["sk"] is None and any(x["event"] == "deliverable_gone" for x in r.rows)


def test_5c_skeleton_showing_cannot_stay_true_once_the_page_is_gone(monkeypatch, tmp_path):
    r = _shown_one(monkeypatch, tmp_path)
    assert D.reply_row("One.", get_screen=lambda: r.screen)["skeleton_showing"] is True
    r.screen = {"up": False}                                                       # the person closed it
    assert D.reply_row("One.", get_screen=lambda: r.screen)["skeleton_showing"] is False and D._STATE["sk"] is None
    assert D.reply_row("One.", get_screen=lambda: r.screen)["skeleton_showing"] is False


def test_5d_at_report_the_note_can_be_measured(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "report")
    r = Rig(monkeypatch, tmp_path)
    r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    rows = []
    assert D.note(log=rows.append) == "" and rows[0]["event"] == "deliverable_note_would"
    assert D.reply_row("Hi.", log=rows.append)["skeleton_showing"] is False and rows[-1]["skeleton_would"] is True


def test_6_the_artifact_road_is_Home_only_and_the_office_road_is_secure(monkeypatch, tmp_path):
    from crissa_bridge import tool_gate_call
    monkeypatch.setenv("CRISSA_HTML_ARTIFACT", "1")
    sk = D.skeleton(FIX / "underwriting_summary_pacific_palms-DRAFT.xlsx", {})
    monkeypatch.setattr(tool_gate_call, "_rules", lambda: {"secure_room": False})
    assert D._args_for(sk, tmp_path)["what"] == "artifact"
    monkeypatch.setattr(tool_gate_call, "_rules", lambda: {"secure_room": True})
    a = D._args_for(sk, tmp_path)
    assert a["what"] == "document" and a["secure"] is True


def test_7_the_gate_is_the_display_tools_own_function_called():
    import inspect
    run_src = inspect.getsource(display_call._run)
    assert "precall(c[\"name\"], args, out)" in run_src
    for own in ("privacy_calls.gate(", "desk_round.outside_paused(", "tool_gate_call.decide_call("):
        assert own not in run_src                                                  # a check added to the tool round is added to precall, which the skeleton runs
    pre = inspect.getsource(display_call.precall)
    assert all(x in pre for x in ("fence_check", "privacy_calls.gate", "desk_round.outside_paused", "decide_call", "note_reader", "mark_secure"))
    assert "display_call.precall(" in inspect.getsource(D._gate) and "job_road" in inspect.getsource(D._gate)


def test_7b_gate_refusal_by_the_display_tools_function_and_office_records(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    r = _rig_real_gate(monkeypatch, tmp_path)
    monkeypatch.setattr(display_call, "precall", lambda name, args, out, mark_turn=True: "NOT DONE: a desk pass is running")
    assert D._gate({"what": "document"}, "x", turn=True) == "refused by the display tool's own gate"
    monkeypatch.setattr(display_call, "precall", lambda name, args, out, mark_turn=True: None)
    from crissa_bridge import privacy_calls
    calls = []
    monkeypatch.setattr(privacy_calls, "on", lambda: True)
    monkeypatch.setattr(privacy_calls, "note_open", lambda n, a: calls.append(("open", n)))
    monkeypatch.setattr(privacy_calls, "after", lambda ran: calls.append(("after", ran[0]["name"])))
    monkeypatch.setattr(D, "_gate", lambda a, t, turn=False: "")
    r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert calls == [("open", "read_document"), ("after", "display")] and len(r.posts) == 1


def test_8_never_another_jobs_work_page(monkeypatch, tmp_path):
    import time
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    r.screen = {"up": True, "title": D.WORK_PAGE_TITLE}
    monkeypatch.setattr(D, "_other_job_busy", lambda job: True)
    row = r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert r.posts == [] and row["why"] == "the screen holds the work page of another job"
    monkeypatch.setattr(D, "_other_job_busy", lambda job: False)
    monkeypatch.setitem(display_call._RESHOW, "t", time.time())                  # the User just asked to see the steps again
    assert r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")["why"] == "the screen holds a work page the User asked to see again"
    monkeypatch.setitem(display_call._RESHOW, "t", 0.0)
    r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    assert len(r.posts) == 1


def test_8b_reading_the_screen_and_posting_is_one_step(monkeypatch, tmp_path):
    import inspect
    assert "with _SHOW_LOCK" in inspect.getsource(D.show_for_job)


def test_9_the_line_to_the_brain_ends_with_the_screen_fact():
    assert D.NOTE_FMT.endswith("Its rows are on the screen in front of the person now.") and "can see" not in D.NOTE_FMT


def test_size_cut_takes_rows_not_the_tail(monkeypatch, tmp_path):
    rows = [["Field", "Value"]] + [["Row %d" % i, "x" * 105 + " word%d." % i] for i in range(1, 60)]
    p = tmp_path / "wide-DRAFT.xlsx"
    _xlsx(p, rows)
    sk = D.skeleton(p, {})
    monkeypatch.setattr(D, "MAX_CHARS", 1500)
    t = D.render_text(sk)
    assert len(t) <= 1500 and t.rstrip().endswith("sheet's own order.")
    n = int(t.rsplit("more rows", 1)[0].split()[-1])
    assert n > sk["more"] and len(t.splitlines()) < 30                         # rows were cut, the count line was kept and counts them


# ---- 10: the habit (own_tools.spoken_turn_note, ear_bridge._system_rules)
HABIT_WORDS = ("A spoken answer is heard, not read: it is said in a few sentences, and detail that is in a file stays in the file. "
               "A story, a poem or a text the User asks to hear is said whole.")


def test_10_habit_at_zero_every_byte_is_today(monkeypatch):
    """Built from the code path with the switch UNSET (not from a copy of the old formula); the two sha1 prefixes are the BASE module's text."""
    import hashlib
    from crissa_bridge import ear_bridge, own_tools
    monkeypatch.delenv("CRISSA_SPOKEN_ANSWER_HABIT", raising=False)
    for pc, base in (("1", "bfec058aeffa"), ("0", "5b4b6c1bc721")):
        monkeypatch.setenv("EAR_BRIDGE_PROMPT_CLEAN", pc)
        t = ear_bridge._system_rules()
        assert hashlib.sha1(t.encode()).hexdigest()[:12] == base
        assert pc == "0" or "(a story, a poem, an answer)" in t
    monkeypatch.setenv("CRISSA_SPOKEN_ANSWER_HABIT", "0")
    monkeypatch.setenv("EAR_BRIDGE_PROMPT_CLEAN", "1")
    assert hashlib.sha1(ear_bridge._system_rules().encode()).hexdigest()[:12] == "bfec058aeffa"
    monkeypatch.delenv("CRISSA_SPOKEN_ANSWER_HABIT", raising=False)
    assert own_tools.spoken_turn_note(["read_document", "calculate"]) == "\n\n[Bridge note:" + own_tools.SPOKEN_LINE + own_tools.CALC_LINE + "]"
    assert own_tools.spoken_turn_note(["recall"]) == "" and own_tools.spoken_turn_note([]) == ""


def test_n1_the_kits_show_leaves_the_turn_fence_alone(monkeypatch, tmp_path):
    from crissa_bridge import file_skill_call as fsk, tool_gate_call
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_FILE_SKILL_TURN_FENCE", "1")
    _rig_real_gate(monkeypatch, tmp_path)
    monkeypatch.setattr(display_call, "precall", REAL_PRECALL)
    monkeypatch.setattr(tool_gate_call, "ROOM_SECURE", lambda: True)
    monkeypatch.setitem(fsk._TURN, "outside_call", False)
    monkeypatch.setitem(fsk._TURN, "read_outside", False)
    monkeypatch.setattr(fsk, "_fence_on", lambda: True, raising=False)
    D._gate({"what": "document", "title": "t", "text": "x"}, "x")
    assert fsk._TURN["outside_call"] is False
    # the display tool's own call keeps today's behaviour (marks the turn when the fence is on and the road is an outside one)
    assert "mark_turn: bool = True" in __import__("inspect").getsource(display_call.precall)
    assert "mark_turn: bool = True" in __import__("inspect").getsource(fsk.fence_check)
    assert "mark_turn=False" in __import__("inspect").getsource(D._gate)


def test_n1b_fence_check_marks_only_when_asked(monkeypatch):
    from crissa_bridge import file_skill_call as fsk
    monkeypatch.setitem(fsk._TURN, "outside_call", False)
    monkeypatch.setitem(fsk._TURN, "read_outside", False)
    a = {"what": "document", "title": "t", "text": "x"}
    fsk.fence_check("web_search", {"query": "q"}, mark_turn=False)
    assert fsk._TURN["outside_call"] is False
    fsk.fence_check("web_search", {"query": "q"})
    marked = fsk._TURN["outside_call"]
    fsk._TURN["outside_call"] = False
    fsk.fence_check("web_search", {"query": "q"}, mark_turn=False)
    assert fsk._TURN["outside_call"] is False                              # and a read after a no-mark call goes
    assert fsk.fence_check("read_document", {"path": "x"}, mark_turn=False) in (None,) or marked is False


@pytest.mark.parametrize("mode_v,room,calls_room,calls_face", [("report", False, 0, 0), ("0", False, 0, 0), ("1", True, 1, 0), ("1", False, 1, 1)])
def test_n2_face_check_counts(monkeypatch, tmp_path, mode_v, room, calls_room, calls_face):
    from crissa_bridge import tool_gate_call
    monkeypatch.setenv(SW, mode_v)
    _rig_real_gate(monkeypatch, tmp_path)
    n = {"room": 0, "face": 0}
    monkeypatch.setattr(tool_gate_call, "ROOM_SECURE", lambda: (n.__setitem__("room", n["room"] + 1) or room))
    monkeypatch.setattr(tool_gate_call, "FACE_NOW", lambda: (n.__setitem__("face", n["face"] + 1) or (True, 3.0)))
    D._gate({"what": "document"}, "x")
    assert (n["room"], n["face"]) == (calls_room, calls_face)


def test_10b_habit_at_one_is_the_foremans_line_in_place_of_the_document_line(monkeypatch):
    from crissa_bridge import ear_bridge, own_tools
    monkeypatch.setenv("CRISSA_SPOKEN_ANSWER_HABIT", "1")
    assert own_tools.HABIT_LINE == " " + HABIT_WORDS
    low = own_tools.HABIT_LINE.lower()
    assert "screen" not in low and "display" not in low and not any(ch.isdigit() for ch in low)      # mend 3: no claim about a screen, no word count
    assert own_tools.spoken_turn_note([]) == "\n\n[Bridge note:" + own_tools.HABIT_LINE + "]"                       # a turn with no tool, too
    n = own_tools.spoken_turn_note(["read_document", "calculate"])
    assert own_tools.HABIT_LINE in n and own_tools.SPOKEN_LINE not in n and own_tools.CALC_LINE in n
    monkeypatch.setenv("EAR_BRIDGE_PROMPT_CLEAN", "1")
    t = ear_bridge._system_rules()
    assert "(a story or a poem)" in t and "(a story, a poem, an answer)" not in t
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert "(payload.get(\"tools\") or own_tools.habit_on()) and level in USER_LEVELS" in src


def _xlsx(path: Path, rows: list) -> None:
    wb = ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
          '<sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>')
    body = []
    for r, row in enumerate(rows, 1):
        cells = "".join('<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (chr(65 + c), r, v) for c, v in enumerate(row))
        body.append('<row r="%d">%s</row>' % (r, cells))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheetData>%s</sheetData></worksheet>' % "".join(body))


def test_m3_start_row_and_the_rigs_start_is_the_bridges_function(monkeypatch):
    import inspect
    from crissa_bridge import ear_bridge, job_queue
    monkeypatch.setenv(SW, "1")
    rows = []
    assert "_start_deliverable_shown()" in inspect.getsource(ear_bridge.main)              # main() starts it by THIS function, nothing else
    monkeypatch.setattr(ear_bridge, "_log", rows.append)
    monkeypatch.setattr(job_queue, "LISTENERS", [])
    assert ear_bridge._start_deliverable_shown(get_screen=lambda: {"up": False}, post=lambda u, b: None) is True
    assert D.on_job in job_queue.LISTENERS and rows[0]["event"] == "deliverable_shown_start" and rows[0]["listening"] is True
    assert D._STATE["post"] is not None and D._STATE["get_screen"]() == {"up": False}
    monkeypatch.setenv(SW, "0")
    assert ear_bridge._start_deliverable_shown() is False and rows[-1]["listening"] is False


def test_m3_screen_sentence_only_while_the_kit_knows(monkeypatch, tmp_path):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv("CRISSA_SPOKEN_ANSWER_HABIT", "1")
    r = Rig(monkeypatch, tmp_path)
    assert D.note(lambda: {"up": False}) == ""                                     # nothing shown: no screen sentence at all
    r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    r.screen = {"up": True, "title": D._STATE["title"]}
    line = D.note(lambda: r.screen)
    assert "underwriting_summary_pacific_palms" in line and "rows" in line and "on the screen in front of the person now" in line
    r.screen = {"up": True, "title": "Another card"}                                # the page is gone: the sentence goes with it
    assert D.note(lambda: r.screen) == ""


def test_m4_the_bridge_passes_no_reader_and_the_started_one_is_used(monkeypatch, tmp_path):
    """note() / reply_row with None read the screen through the reader registered at start (live: the player's; rig: its own), so the sentence
    needs a confirmed post AND the page still read there; a failed post gives none."""
    import inspect
    from crissa_bridge import ear_bridge
    src = inspect.getsource(ear_bridge)
    assert "deliverable_shown.note(None, _log)" in src and "log=_log, get_screen=None)" in src
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    D._STATE.update(get_screen=lambda: r.screen)                                    # what start() registers
    r.run("underwriting_summary_pacific_palms-DRAFT.xlsx")
    D._STATE.update(get_screen=lambda: r.screen)
    r.screen = {"up": True, "title": D._STATE["title"]}
    assert "on the screen in front of the person now" in D.note(None, r.rows.append)
    assert D.reply_row("x.", get_screen=None)["skeleton_showing"] is True
    r.screen = {"up": True, "title": "Another card"}                                # replaced: the reader notices, the sentence stops
    assert D.note(None, r.rows.append) == ""
    D.forget()
    r2 = Rig(monkeypatch, tmp_path / "b")
    r2.post = lambda url, body: {"error": "no"}                                    # a failed post
    D.show_for_job(r2.job("underwriting_summary_pacific_palms-DRAFT.xlsx"), get_screen=lambda: r2.screen, post=r2.post, url="u", log=r2.rows.append)
    D._STATE.update(get_screen=lambda: {"up": True, "title": "Deliverable: x"})
    assert D.note(None, r2.rows.append) == "" and D._STATE["sk"] is None


def test_m5_the_fact_names_the_file_and_the_rows_shown_and_says_nothing_of_answers(monkeypatch, tmp_path):
    r = _shown_one(monkeypatch, tmp_path, "underwriting_summary_pacific_palms-DRAFT.xlsx")
    line = D.note(None, r.rows.append)
    sk = D._STATE["sk"]
    assert ("%d of %d rows shown" % (len(sk["rows"]), sk["n_rows"])) in line and sk["name"] in line
    low = line.lower()
    assert not any(w in low for w in ("answer", "say ", "read ", "words", "sentence", "aloud", "short"))


def test_m5_the_fact_rides_next_to_the_ask_not_in_the_system_text():
    import inspect
    from crissa_bridge import ear_bridge
    src = inspect.getsource(ear_bridge)
    i = src.index('_dsn = deliverable_shown.note(None, _log)')
    assert 'payload["messages"][0]["content"] += _dsn' not in src[i:i + 600]
    j = src.index('if _dsn:                                    # mend 5')
    assert '"\\n\\n[Bridge note:" + _dsn + "]"' in src[j:j + 500]
    assert src.index('_dsn = ""') < i


def test_m5_the_reply_row_counts_shown_values_said_again_by_the_rows_own_values(monkeypatch, tmp_path):
    r = _shown_one(monkeypatch, tmp_path, "underwriting_summary_pacific_palms-DRAFT.xlsx")
    sk = D._STATE["sk"]
    vals = [x["value"] for x in sk["rows"] if len(D._alnum(x["value"])) >= 5][:3]
    said = "Here it is. " + " and ".join(v.split(" … ")[0] for v in vals) + "."
    row = D.reply_row(said, get_screen=None)
    assert row["rows_shown"] == len(sk["rows"]) and row["rows_repeated"] >= len(vals) - 1 and row["rows_repeated"] >= 1
    quiet = D.reply_row("The memo is a draft and two rows are held.", get_screen=None)
    assert quiet["rows_repeated"] == 0 and "text" not in quiet
    D.forget()
    assert "rows_shown" not in D.reply_row("x.", get_screen=None)                # nothing shown: no count


def test_m5_report_or_zero_changes_no_byte_the_brain_reads(monkeypatch):
    """SHOWN=report / 0 and HABIT=0: note() is empty, so nothing is added next to the ask; the system rules are the base text."""
    import hashlib
    from crissa_bridge import ear_bridge
    for v in ("report", "0"):
        monkeypatch.setenv(SW, v)
        D.forget()
        assert D.note(lambda: {"up": True, "title": "Deliverable: x"}) == ""
    monkeypatch.delenv("CRISSA_SPOKEN_ANSWER_HABIT", raising=False)
    monkeypatch.setenv("EAR_BRIDGE_PROMPT_CLEAN", "1")
    assert hashlib.sha1(ear_bridge._system_rules().encode()).hexdigest()[:12] == "bfec058aeffa"


def _asked_with_note(monkeypatch, tmp_path, ask):
    """The User's message as the bridge builds it at the mend-5 line: the ask, then the fact inside the bridge's own mark."""
    monkeypatch.setenv(SW, "1")
    r = Rig(monkeypatch, tmp_path)
    r.run("r-palms-held-DRAFT.xlsx")
    D._STATE.update(get_screen=lambda: r.screen)
    r.screen = {"up": True, "title": D._STATE["title"]}
    note = D.note(None, r.rows.append)
    assert note and "shown first" in note
    return note, ask + "\n\n[Bridge note:" + note + "]"


def test_m6_the_fact_rides_inside_the_bridges_own_mark():
    import inspect
    from crissa_bridge import ear_bridge
    src = inspect.getsource(ear_bridge)
    j = src.index('if _dsn:                                    # mend 5')
    assert '+ "\\n\\n[Bridge note:" + _dsn + "]"' in src[j:j + 500]


def test_m6_his_words_give_back_exactly_the_users_words(monkeypatch, tmp_path):
    from crissa_bridge import todo_carry
    ask = "Read me the rows aloud, please."
    note, msg = _asked_with_note(monkeypatch, tmp_path, ask)
    assert msg != ask and todo_carry.his_words(msg) == ask


def test_m6_the_read_aloud_ask_is_the_same_with_and_without_the_note(monkeypatch, tmp_path):
    from crissa_bridge import todo_carry
    ask = "Read the rows to me aloud."
    note, msg = _asked_with_note(monkeypatch, tmp_path, ask)
    assert todo_carry.asks_for_a_part(todo_carry.his_words(msg)) is todo_carry.asks_for_a_part(ask) is False
    assert todo_carry.asks_for_a_part(ask + " " + note) is True                  # without the mark the note's 'shown first' reads as a named part
    assert todo_carry.asked_to_read(todo_carry.his_words(msg)) == todo_carry.asked_to_read(ask)


def test_m6_spoken_trace_counts_none_of_the_notes_figures(monkeypatch, tmp_path):
    from crissa_bridge import spoken_trace
    ask = "Is it checked?"
    note, msg = _asked_with_note(monkeypatch, tmp_path, ask)
    words = spoken_trace.user_words(ask, [{"role": "user", "content": msg}])
    assert words.split("\n")[0] == ask and words.split("\n")[1].strip() == ask and not any(ch.isdigit() for ch in words)
