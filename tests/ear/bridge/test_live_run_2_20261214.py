"""LIVE RUN 2 (14 Dec 14:53, his first real document job with the review loop): faults 1 and 2.

FAULT 2 fixture = that run's own record (tests/fixtures/live_run_2_20261214/review.json: the invented Pacific Palms deal only).
The check listed three flags; two were cured by two sums made AFTER the fill (831000-792000, 573000-552800); the third was a
scratch calculation with a guessed debt service (454540.8) that the real mortgage calculation replaced. The brain never asked
for a second check. Cure: (b) a scratch sum that fed no field is a note, not a flag; (a) the bridge re-runs the check once at
the job's end. FAULT 1: a skill read inside a job never takes the sheet from the work page."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import (calculate_call, display_call, job_hold, local_docs, review_call, review_ledger,  # noqa: E402
                           review_stamp, skills, template_fill)

FIX = ROOT / "tests" / "fixtures" / "live_run_2_20261214"
DEAL = ROOT / "tests" / "fixtures" / "rehearsal_deal_20261212"
DRAFT = "underwriting_summary_pacific_palms_filled-3-DRAFT.xlsx"


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    h = tmp_path / "home"
    monkeypatch.setattr(local_docs, "HOME", h)
    monkeypatch.setattr(template_fill, "HOME", h)
    for k in ("CRISSA_LOCAL_DOCS", "CRISSA_TEMPLATE_TOOL", "CRISSA_CALCULATE_TOOL", "CRISSA_REVIEW_LOOP", "EAR_BRIDGE_JOB_HOLD"):
        monkeypatch.setenv(k, "1")
    for k in ("CRISSA_REVIEW_SUB", "CRISSA_DOCS_ROOTS", "CRISSA_TEMPLATE_OUT_DIR", "CRISSA_WORK_ON_SCREEN",
              "CRISSA_REVIEW_SCRATCH_CALC", "EAR_BRIDGE_JOB_END_RECHECK"):
        monkeypatch.delenv(k, raising=False)
    for m in (local_docs, template_fill, calculate_call, review_call):
        m.note_asker("bau", True)
    review_ledger.clear()
    job_hold.reset()
    docs, out = h / "documents" / "DEAL", h / "outputs"
    shutil.copytree(DEAL, docs)
    out.mkdir(parents=True)
    shutil.copy(FIX / "draft.xlsx", out / DRAFT)
    rec = json.loads((FIX / "review.json").read_text().replace("{D}", str(docs)))
    later = rec.pop("later_calcs")
    now = time.time()
    rec["made_at"] = now - 60
    rec["reviews"] = 0                      # the live run's first check is made by the test itself
    for c in rec["calcs"] + rec["reads"]:
        c["ts"] = now - 61
    (out / DRAFT.replace(".xlsx", ".review.json")).write_text(json.dumps(rec))
    return {"out": out, "docs": docs, "rec": rec, "later": later, "path": out / DRAFT.replace(".xlsx", ".review.json")}


def _later(rig):
    """The two sums the brain made after the fill, as the ledger holds them."""
    for c in rig["later"]:
        review_ledger.note_calc(c["args"], c["result"])


def _patch_record(rig, **edits):
    rec = json.loads(rig["path"].read_text())
    for f in rec["fields"]:
        if f["name"] in edits:
            f["value"] = edits[f["name"]]
    rig["path"].write_text(json.dumps(rec))


def _review(rig):
    res = review_call.run("review_deliverable", {"deliverable": DRAFT}, out_dir=rig["out"])
    return res, review_call.take_detail()


# ---------------------------------------------------------------- fault 2 (b): a scratch sum is a note, not a flag
def test_the_runs_second_check_with_the_scratch_sum_clears_to_checked(rig):
    _later(rig)
    res, d = _review(rig)
    assert d["verdict"] == "CHECKED", res
    assert (rig["out"] / DRAFT.replace("-DRAFT", "-CHECKED")).is_file() and (rig["out"] / DRAFT).is_file()
    assert any("scratch" in n and "calculation 1" in n for n in d["notes"]), d["notes"]


def test_the_first_check_alone_still_flags_only_the_two_figures_not_yet_summed(rig):
    res, d = _review(rig)
    assert d["verdict"] == "FAILED"
    assert not any("calculation 1" in f for f in d["flags"]), d["flags"]
    assert any("$39,000" in f for f in d["flags"]) and any("$20,200" in f for f in d["flags"])


def test_switch_zero_is_today_the_scratch_sum_flags_again(rig, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SCRATCH_CALC", "0")
    _later(rig)
    res, d = _review(rig)
    assert d["verdict"] == "FAILED" and any("calculation 1" in f and "454540.8" in f for f in d["flags"])


def test_a_figure_in_a_field_that_is_really_untraced_stays_draft_and_says_so(rig):
    _later(rig)
    _patch_record(rig, rent_roll_actual_annual_rent="$777,777 annualized in-place rent")
    res, d = _review(rig)
    assert d["verdict"] == "FAILED" and any("rent_roll_actual_annual_rent" in f and "777,777" in f for f in d["flags"])
    assert not list(rig["out"].glob("*CHECKED*.xlsx"))


def test_a_figure_that_only_the_scratch_sum_gives_is_used_so_it_flags(rig):
    """Adversarial: DSCR 1.216x exists only in the guessed-debt-service calculation: a field that shows it must not pass."""
    _later(rig)
    _patch_record(rig, dscr_t12="1.216x on actual T-12 NOI")
    res, d = _review(rig)
    assert d["verdict"] == "FAILED"
    assert any("calculation 1" in f for f in d["flags"]), d["flags"]


def test_the_guessed_input_itself_in_a_field_flags(rig):
    _later(rig)
    _patch_record(rig, annual_debt_service="$454,541")
    res, d = _review(rig)
    assert d["verdict"] == "FAILED" and any("454" in f for f in d["flags"])


# ---------------------------------------------------------------- fault 2 (a): the bridge re-runs the check at the job's end
def _first_check_noted(rig):
    res, d = _review(rig)
    job_hold.note_review(d)
    return d


def test_job_end_recheck_runs_once_when_sums_came_after_the_check(rig):
    _first_check_noted(rig)
    _later(rig)
    assert display_call.end_recheck("") is True
    assert (rig["out"] / DRAFT.replace("-DRAFT", "-CHECKED")).is_file() and (rig["out"] / DRAFT).is_file()
    line = job_hold.take_done_line()
    assert line.startswith("Done. The file") and "is checked" in line
    assert display_call.end_recheck("") is False                       # once: nothing new after it


def test_job_end_recheck_does_nothing_when_nothing_came_after_the_check(rig):
    _first_check_noted(rig)
    assert display_call.end_recheck("") is False
    assert "stays a draft" in job_hold.take_done_line()


def test_job_end_recheck_that_still_fails_reports_the_second_verdict(rig):
    _first_check_noted(rig)
    _later(rig)
    _patch_record(rig, rent_roll_actual_annual_rent="$777,777 annualized in-place rent")
    assert display_call.end_recheck("") is True
    line = job_hold.take_done_line()
    assert "stays a draft" in line and not list(rig["out"].glob("*CHECKED*.xlsx"))


def test_job_end_recheck_switch_zero_never_runs(rig, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_END_RECHECK", "0")
    _first_check_noted(rig)
    _later(rig)
    assert display_call.end_recheck("") is False


def test_job_end_recheck_never_runs_for_a_guest(rig):
    _first_check_noted(rig)
    _later(rig)
    review_call.note_asker("guest", False)
    assert display_call.end_recheck("") is False


# ---------------------------------------------------------------- fault 2 (c): what the clip threw away is in the log
def test_the_lost_markup_is_summed_for_the_log_and_never_run():
    from crissa_bridge import tool_markup
    t = ('<tool_call><function=review_deliverable><parameter=deliverable>x-DRAFT.xlsx</parameter></function></tool_call>')
    s = tool_markup.lost_summary(t)
    assert s.startswith("review_deliverable: ") and "x-DRAFT.xlsx" in s and len(s) < 400
    assert tool_markup.lost_summary("") == ""


# ================================================================ FAULT 1: the skill page took the sheet from the work page
HIS_SENTENCE = ("Do you pull up the the the tool that lets us see your steps and the source docs? You had that up yesterday. "
                "Something wrong here.")
PLAYER = "http://127.0.0.1:8223/v1/display-tool"


def _skill_calls(action, name="doc-to-deliverable"):
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "s1", "function": {"name": "skill", "arguments": json.dumps({"action": action, "name": name})}}])
    return c


def _post_rig(buf=None):
    sent, shown = [], []
    import crissa_work_steps as ws
    buf = buf if buf is not None else ws.Buffer()
    sys.path.insert(0, str(ROOT / "tests"))
    import test_work_on_screen_20261213 as T
    return sent, shown, buf, T.make_post(sent, buf, shown)


@pytest.fixture()
def arm(rig, monkeypatch):
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1")
    monkeypatch.delenv("CRISSA_SKILL_READ_IN_JOB", raising=False)
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    display_call._RESHOW["t"] = 0.0
    display_call._ASKED["t"] = ""
    yield
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    display_call.work_end()


def _shown_docs(shown):
    return [b for b in shown if (b.get("arguments") or {}).get("what") == "document"]


def test_a_skill_show_inside_an_armed_job_is_read_not_put_on_the_sheet(arm):
    sent, shown, buf, post = _post_rig()
    display_call.work_begin("Review the Pacific Palms deal documents and fill in the underwriting summary template for me?")
    display_call._WOS.update(armed=True, new_job=True)                  # the first document tool armed it (work_auto)
    ran = display_call.run(_skill_calls("show"), PLAYER, post=post)
    assert not _shown_docs(shown), "the sheet is not taken: the work page stays up"
    res = ran[0]["result"]
    assert not res.startswith("shown") and "doc-to-deliverable" in res and "never read" in res.lower() or "do not read" in res.lower()
    assert len(res) > 400, "the brain still gets the skill's text"
    assert any(s["tool"] == "skill" and s["stage"] == "note" and "doc-to-deliverable" in s["title"] for s in buf.since(0))


def test_a_skill_show_with_no_job_still_takes_the_sheet(arm):
    sent, shown, buf, post = _post_rig()
    display_call.work_begin("What skills do you have?")
    ran = display_call.run(_skill_calls("show"), PLAYER, post=post)
    assert len(_shown_docs(shown)) == 1 and ran[0]["result"].startswith("shown on the sheet")


def test_a_skill_show_when_he_asks_to_see_the_skill_takes_the_sheet_even_in_a_job(arm):
    sent, shown, buf, post = _post_rig()
    display_call.work_begin("Pull up the doc to deliverable skill on the screen for me.")
    display_call._WOS.update(armed=True, new_job=True)
    display_call.run(_skill_calls("show"), PLAYER, post=post)
    assert len(_shown_docs(shown)) == 1


def test_the_read_verb_gives_the_text_and_never_shows(arm):
    sent, shown, buf, post = _post_rig()
    display_call.work_begin("Tell me about your skills")
    ran = display_call.run(_skill_calls("read"), PLAYER, post=post)
    assert not shown and len(ran[0]["result"]) > 400 and not ran[0]["result"].startswith("NOT DONE")
    assert "read" in skills.TOOL["function"]["parameters"]["properties"]["action"]["enum"]
    assert "action=read" in skills.TOOL["function"]["description"]


def test_a_skill_read_is_still_a_skill_read_for_the_never_read_aloud_rule(arm):
    assert skills.read_a_skill([{"name": "skill", "args": json.dumps({"action": "read", "name": "x"}), "result": "x"}]) is True
    assert job_hold._is_job_call({"name": "skill", "args": json.dumps({"action": "read", "name": "doc-to-deliverable"})}) is True


def test_skill_read_in_job_switch_zero_is_today(arm, monkeypatch):
    monkeypatch.setenv("CRISSA_SKILL_READ_IN_JOB", "0")
    sent, shown, buf, post = _post_rig()
    display_call.work_begin("Review the deal documents please.")
    display_call._WOS.update(armed=True, new_job=True)
    ran = display_call.run(_skill_calls("show"), PLAYER, post=post)
    assert len(_shown_docs(shown)) == 1 and ran[0]["result"].startswith("shown on the sheet")


# ---- (b) his words bring the Work on screen page back with the last job's replay
def test_his_sentence_brings_the_work_page_back(arm):
    sent, shown, buf, post = _post_rig()
    assert display_call.work_reshow_heard(HIS_SENTENCE) is True
    assert display_call.work_reshow(HIS_SENTENCE, PLAYER, post=post) is True
    page = [b for b in shown if (b.get("arguments") or {}).get("what") == "page"]
    assert len(page) == 1 and page[0]["arguments"]["url"] == "http://127.0.0.1:8223/work" and page[0]["arguments"]["title"] == "Work on screen"


@pytest.mark.parametrize("said", ["show me your steps", "I want to see your work", "show me what you did", "show me the sources",
                                  "bring up the work screen", "pull up the sources you used"])
def test_the_ways_he_asks_for_the_work_page(said):
    assert display_call.work_reshow_heard(said) is True


@pytest.mark.parametrize("said", ["what are the steps to bake bread", "work on the report tomorrow", "read the source of the river",
                                  "Hey, can you review the deal documents and fill in the template", "pull up a skill for me", ""])
def test_other_sentences_do_not(said):
    assert display_call.work_reshow_heard(said) is False


def test_the_work_page_comes_back_for_the_identified_user_only_and_with_the_switch(arm, monkeypatch):
    sent, shown, buf, post = _post_rig()
    review_call.note_asker("guest", False)
    local_docs.note_asker("guest", False)
    assert display_call.work_reshow(HIS_SENTENCE, PLAYER, post=post) is False and not shown
    local_docs.note_asker("bau", True)
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "0")
    assert display_call.work_reshow(HIS_SENTENCE, PLAYER, post=post) is False and not shown
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1")
    monkeypatch.setenv("CRISSA_WORK_PAGE_RESHOW", "0")
    assert display_call.work_reshow(HIS_SENTENCE, PLAYER, post=post) is False and not shown


def test_the_same_ask_heard_again_within_a_few_seconds_posts_once(arm):
    sent, shown, buf, post = _post_rig()
    assert display_call.work_reshow(HIS_SENTENCE, PLAYER, post=post) is True
    assert display_call.work_reshow(HIS_SENTENCE, PLAYER, post=post) is False        # the speculative restarts of the same turn
    assert len([b for b in shown if (b.get("arguments") or {}).get("what") == "page"]) == 1


# ================================================================ REGRESSION from 79e47192d (his repeat 15:27:53: the job never started)
LOST = ("<tool_call> <function=skill> <parameter=action> read </parameter> <parameter=name> doc-to-deliverable </parameter> "
        "</function> </tool_call>")
HIS_ASK = "can you do the review the Pacific Palms deal documents and fill the underwriting summary template?"


def _run1(name, args, post=None):
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "x", "function": {"name": name, "arguments": json.dumps(args)}}])
    return display_call.run(c, PLAYER, post=post)[0]["result"]


@pytest.fixture()
def sk(monkeypatch):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    monkeypatch.delenv("CRISSA_SKILL_NAMELESS", raising=False)
    skills._TURN.update(hit="", said="")
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    display_call._ASKED["t"] = ""
    yield
    skills._TURN.update(hit="", said="")


# (1) a read or show with NO NAME never dead-ends
def test_a_nameless_read_takes_the_skill_the_turns_own_match_named(sk):
    skills._TURN["hit"] = "doc-to-deliverable"
    res = _run1("skill", {"action": "read"})
    assert not res.startswith("NOT DONE") and "doc-to-deliverable" in res and len(res) > 400


def test_a_nameless_read_takes_the_one_skill_his_words_fit(sk):
    skills.turn_text(HIS_ASK, ["list_documents", "read_document", "fill_template", "calculate", "skill"])
    res = _run1("skill", {"action": "read"})
    assert not res.startswith("NOT DONE") and len(res) > 400, res[:200]


@pytest.mark.parametrize("act", ["read", "show"])
def test_a_nameless_call_nothing_fits_gets_the_list_and_one_do_sentence(sk, act):
    skills._TURN["said"] = "good morning"
    res = _run1("skill", {"action": act})
    assert res.startswith("NOT DONE") and "doc-to-deliverable" in res and "update-item" in res
    assert "action=%s" % act in res and "name" in res


def test_a_nameless_show_in_a_job_with_a_resolved_name_is_a_read_step(sk, monkeypatch):
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1")
    skills._TURN["hit"] = "doc-to-deliverable"
    display_call.work_begin(HIS_ASK)
    display_call._WOS.update(armed=True, new_job=True)
    sent, shown, buf, post = _post_rig()
    res = _run1("skill", {"action": "show"}, post=post)
    assert not _shown_docs(shown) and len(res) > 400
    assert any("doc-to-deliverable" in s["title"] for s in buf.since(0))


def test_the_schema_tells_the_brain_to_name_the_skill_for_read():
    d = skills.TOOL["function"]
    assert "doc-to-deliverable" in d["parameters"]["properties"]["name"]["description"]
    assert "name" in d["description"] and "action=read" in d["description"]


def test_nameless_switch_zero_is_today(sk, monkeypatch):
    monkeypatch.setenv("CRISSA_SKILL_NAMELESS", "0")
    skills._TURN["hit"] = "doc-to-deliverable"
    assert _run1("skill", {"action": "read"}) == "NOT DONE: no skill named "


# (3) list_documents' query: case, separators, every word
def _list(q, monkeypatch, tmp_path):
    h = tmp_path / "home"
    monkeypatch.setattr(local_docs, "HOME", h)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    docs = h / "documents" / "DEMO-REHEARSAL-DEAL-20261212"
    shutil.copytree(DEAL, docs)
    monkeypatch.delenv("CRISSA_DOCS_ROOTS", raising=False)
    local_docs.note_asker("bau", True)
    return local_docs.run("list_documents", {"folder": "documents", "query": q})


@pytest.mark.parametrize("q,want", [("pacific palms", "01_offering_memo_pacific_palms_invented.pdf"),
                                    ("Pacific-Palms", "05_sales_comps_pacific_palms_invented.csv"),
                                    ("rent roll t12", "02_rent_roll_and_t12_pacific_palms_invented.xlsx"),
                                    ("roof inspection", "04_scanned_roof_inspection_notice_invented.pdf"),
                                    ("template underwriting", "template_underwriting_summary.xlsx")])
def test_the_query_matches_every_word_ignoring_case_and_separators(q, want, monkeypatch, tmp_path):
    assert want in _list(q, monkeypatch, tmp_path)


def test_a_query_with_a_word_that_is_in_no_name_finds_nothing(monkeypatch, tmp_path):
    assert "no matching files" in _list("pacific palms zebra", monkeypatch, tmp_path)


def test_query_switch_zero_is_today(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_LIST_QUERY_WORDS", "0")
    assert "no matching files" in _list("pacific palms", monkeypatch, tmp_path)


# (2) the lost markup: parse and run, narrowly
def test_this_runs_lost_call_parses_clean():
    from crissa_bridge import tool_markup
    assert tool_markup.parse_run(LOST) == [("skill", {"action": "read", "name": "doc-to-deliverable"})]
    assert tool_markup.runnable(LOST) == [("skill", {"action": "read", "name": "doc-to-deliverable"})]


@pytest.mark.parametrize("raw", [
    "<tool_call><function=fill_template><parameter=template_path>/x.xlsx</parameter></function></tool_call>",
    "<tool_call><function=web_read><parameter=url>http://x.example</parameter></function></tool_call>",
    "<tool_call><function=skill><parameter=action>save</parameter><parameter=name>x</parameter></function></tool_call>",
    "<tool_call><function=skill><parameter=action>show</parameter><parameter=name>x</parameter></function></tool_call>",
    "<tool_call><function=skill><parameter=action>read</parameter><parameter=bogus>1</parameter></function></tool_call>",
    "<tool_call><function=skill><parameter=action>read</parameter></function></tool_call><tool_call><function=list_documents></function></tool_call>",
    "<tool_call><function=read_document><parameter=path>/x.pdf</parameter></function></tool_call> and then more words",
    "<function=skill><parameter=action>read</parameter>",
    "",
])
def test_anything_else_stays_dropped(raw):
    from crissa_bridge import tool_markup
    assert tool_markup.runnable(raw) is None


def test_a_read_only_local_call_written_as_text_runs():
    from crissa_bridge import tool_markup
    ok = "<tool_call><function=list_documents><parameter=folder>all</parameter></function></tool_call>"
    assert tool_markup.runnable(ok) == [("list_documents", {"folder": "all"})]
    rd = "<tool_call><function=read_document><parameter=path>/x/a.pdf</parameter></function></tool_call>"
    assert tool_markup.runnable(rd) == [("read_document", {"path": "/x/a.pdf"})]


def test_markup_run_switch_zero_runs_nothing(monkeypatch):
    from crissa_bridge import tool_markup
    monkeypatch.setenv("EAR_BRIDGE_TOOL_MARKUP_RUN", "0")
    assert tool_markup.runnable(LOST) is None


def test_the_hook_folds_the_lost_call_into_the_rounds_calls_once():
    from crissa_bridge import ear_bridge as eb
    meta = {"tool_markup": True, "tool_markup_raw": LOST}
    calls = display_call.Calls()
    assert eb._markup_to_calls(meta, calls) is True
    assert [(c["name"], json.loads(c["args"])) for c in calls.calls.values()] == [("skill", {"action": "read", "name": "doc-to-deliverable"})]
    assert not meta.get("tool_markup") and meta.get("markup_run_done")
    calls2 = display_call.Calls()
    meta["tool_markup"], meta["tool_markup_raw"] = True, LOST
    assert eb._markup_to_calls(meta, calls2) is False                     # once per turn: never a loop
    meta2 = {"tool_markup": True, "tool_markup_raw": "<tool_call><function=fill_template></function></tool_call>"}
    assert eb._markup_to_calls(meta2, display_call.Calls()) is False and meta2.get("tool_markup")


# (4) THE REPLAY: this turn's calls through the real round code; after the cures the job reaches read_document / fill_template
def test_the_whole_turn_replayed_reaches_the_documents_and_arms_the_job(rig, monkeypatch):
    from crissa_bridge import tool_markup
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1")
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", str(rig["docs"].parent))
    skills._TURN.update(hit="", said="")
    skills.turn_text(HIS_ASK, ["list_documents", "read_document", "fill_template", "calculate", "skill"])
    display_call.work_begin(HIS_ASK)
    sent, shown, buf, post = _post_rig()
    r1 = _run1("skill", {"action": "read"}, post=post)                       # no name: the brain's first call
    assert not r1.startswith("NOT DONE: no skill named")
    r2 = _run1("list_documents", {"query": "pacific palms"}, post=post)       # 0 files before the cure
    assert "(0 file(s))" not in r2 and "pacific_palms" in r2
    r3 = _run1("skill", {"action": "list"}, post=post)
    assert "doc-to-deliverable" in r3
    r4 = _run1("skill", {"action": "read"}, post=post)                        # again without a name
    assert not r4.startswith("NOT DONE: no skill named")
    run = tool_markup.runnable(LOST)                                           # the brain's own right call, written as text
    assert run
    r5 = _run1(run[0][0], run[0][1], post=post)
    assert "doc-to-deliverable" in r5 and not _shown_docs(shown)
    f = next(l for l in r2.splitlines() if "01_offering" in l).split(" | ")[-1].strip()
    c6 = display_call.Calls()
    c6.fold([{"index": 0, "id": "x6", "function": {"name": "read_document", "arguments": json.dumps({"path": f})}}])
    ran6 = display_call.run(c6, PLAYER, post=post)
    r6 = ran6[0]["result"]
    job_hold.note_ran(ran6, is_user=True)                                       # what the bridge's round loop does after each round
    assert "Source: 01_offering_memo" in r6 or "INVENTED" in r6
    assert job_hold.active() or job_hold.record_note(is_user=True), "the job hold armed"


# ================================================================ THE JOB RUNS OUT OF ROUNDS BEFORE THE FILL (bench three-l4-ask2-5)
BENCH_RAN = ([{"name": "skill", "result": "Skill doc-to-deliverable ..."}, {"name": "list_documents", "result": "(5 file(s))"},
              {"name": "board", "result": "The board is set (9 lines)."},
              {"name": "read_document", "result": "File not found: DEMO-REHEARSAL-DEAL-20261212/01_offering_memo_pacific_palms_invented.pdf"}]
             + [{"name": "read_document", "result": "[Source: x (pdf)]"}] * 6
             + [{"name": "fill_template", "result": "Template template_underwriting_summary.xlsx placeholders (25): a, b"}]
             + [{"name": "calculate", "result": "Result: 400,000"}] * 6)


def test_the_round_cap_is_a_switch_default_twelve(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_JOB_ROUNDS", raising=False)
    assert job_hold.job_rounds() == 12
    monkeypatch.setenv("EAR_BRIDGE_JOB_ROUNDS", "8")
    assert job_hold.job_rounds() == 8
    monkeypatch.setenv("EAR_BRIDGE_JOB_ROUNDS", "junk")
    assert job_hold.job_rounds() == 12


def test_the_push_is_due_when_documents_were_read_and_no_real_fill_ran(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    monkeypatch.delenv("EAR_BRIDGE_JOB_FILL_PUSH", raising=False)
    assert job_hold.fill_push_due(BENCH_RAN) is True
    assert job_hold.fill_push_due(BENCH_RAN + [{"name": "fill_template", "result": "Wrote /x/out-DRAFT.xlsx (filled 25 of 25)"}]) is False
    assert job_hold.fill_push_due([{"name": "calculate", "result": "Result: 4"}]) is False       # not a document job
    monkeypatch.setenv("EAR_BRIDGE_JOB_FILL_PUSH", "0")
    assert job_hold.fill_push_due(BENCH_RAN) is False


def test_the_push_payload_forces_fill_template_by_name_with_the_do_line():
    second = {"model": "m", "tools": [{"function": {"name": "board"}}, {"function": {"name": "fill_template"}}],
              "tool_choice": "none", "messages": [{"role": "system", "content": "SYS"}, {"role": "user", "content": "go"}]}
    out = job_hold.push_payload(second, [{"type": "function", "function": {"name": "fill_template"}}])
    assert out["tool_choice"] == {"type": "function", "function": {"name": "fill_template"}}
    assert [t["function"]["name"] for t in out["tools"]] == ["fill_template"]
    assert "Write the template now with the figures you have; mark anything missing as Not stated" in out["messages"][0]["content"]
    assert second["tool_choice"] == "none"                                          # the caller's payload is untouched


def test_the_board_is_not_offered_in_a_job_turn_but_is_in_a_normal_turn(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    from crissa_bridge import ear_bridge as eb
    tools = [{"function": {"name": "board"}}, {"function": {"name": "read_document"}}]
    names = lambda ts: [t["function"]["name"] for t in ts]                           # noqa: E731
    assert names(eb._job_turn_tools(tools, HIS_ASK)) == ["read_document"]
    assert names(eb._job_turn_tools(tools, "put three things on the board")) == ["board", "read_document"]
    monkeypatch.setenv("EAR_BRIDGE_JOB_NO_BOARD", "0")
    assert names(eb._job_turn_tools(tools, HIS_ASK)) == ["board", "read_document"]
    assert job_hold.job_ask("Review the deal documents and fill the template please") is True
    assert job_hold.job_ask("what is the weather") is False


def test_a_relative_path_as_list_documents_prints_it_resolves(rig, monkeypatch):
    rel = "DEAL/01_offering_memo_pacific_palms_invented.pdf"
    r = local_docs.run("read_document", {"path": rel})
    assert not r.startswith("File not found") and "INVENTED" in r.upper()
    monkeypatch.setenv("CRISSA_DOC_REL_PATH", "0")
    assert local_docs.run("read_document", {"path": rel}).startswith("File not found")
    monkeypatch.delenv("CRISSA_DOC_REL_PATH")
    assert local_docs.run("read_document", {"path": "../../../etc/passwd"}).startswith(("File not found", "Refused"))


# ================================================================ ONE CLEAN PAIR PER JOB; THE DONE LINE LAST
def _tr(tmp_path, monkeypatch):
    import test_review_loop_20261214 as R
    sys.path.insert(0, str(ROOT / "tests" / "ear" / "bridge"))
    monkeypatch.setattr(display_call, "_auto_review", lambda *a, **k: None)
    h = R._home(tmp_path, monkeypatch)
    template_fill._OWN.clear()
    return R, h


def _fill(R, h, name="summary", values=None):
    R._deal(h)
    t = R._tmpl(h)
    return R._bridge("fill_template", {"template_path": str(t), "output_name": name, "values": values or R.GOOD})


def test_a_refill_in_the_same_job_replaces_its_own_draft_and_its_record(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "tests" / "ear" / "bridge"))
    R, h = _tr(tmp_path, monkeypatch)
    _fill(R, h)
    out = h / "outputs"
    (out / "summary-DRAFT.review.json").write_text(json.dumps({"status": "DRAFT", "fields": [], "reviews": 1}))
    r2 = _fill(R, h)
    assert "Wrote" in r2 and "summary-DRAFT.xlsx" in r2
    assert sorted(p.name for p in out.glob("summary*")) == ["summary-DRAFT.review.json", "summary-DRAFT.xlsx"]
    assert json.loads((out / "summary-DRAFT.review.json").read_text())["reviews"] == 0      # a fresh record, the old one gone


def test_a_refill_after_a_checked_copy_leaves_one_clean_pair(tmp_path, monkeypatch):
    R, h = _tr(tmp_path, monkeypatch)
    _fill(R, h)
    (h / "outputs" / "summary-CHECKED.xlsx").write_bytes(b"x")              # a checked copy of the first draft
    (h / "outputs" / "summary-CHECKED.review.json").write_text("{}")
    _fill(R, h, name="summary-DRAFT")                                   # the brain's name already ends in the stamp
    names = sorted(p.name for p in (h / "outputs").glob("summary*"))
    assert names == ["summary-DRAFT.review.json", "summary-DRAFT.xlsx"], names


def test_a_file_from_an_earlier_job_keeps_the_collision_number_before_the_stamp(tmp_path, monkeypatch):
    R, h = _tr(tmp_path, monkeypatch)
    _fill(R, h)
    template_fill._OWN.clear()                                          # a new process / an earlier job: not this job's own
    r = _fill(R, h)
    assert "Wrote" in r and "summary-2-DRAFT.xlsx" in r
    assert (h / "outputs" / "summary-DRAFT.xlsx").is_file() and (h / "outputs" / "summary-2-DRAFT.xlsx").is_file()
    template_fill._OWN.clear()
    assert "summary-3-DRAFT.xlsx" in _fill(R, h)


def test_a_checked_name_from_the_brain_is_stamped_draft(tmp_path, monkeypatch):
    R, h = _tr(tmp_path, monkeypatch)
    assert "summary-DRAFT.xlsx" in _fill(R, h, name="summary-CHECKED")


def test_one_pair_switch_zero_is_today(tmp_path, monkeypatch):
    R, h = _tr(tmp_path, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_ONE_PAIR", "0")
    _fill(R, h)
    assert "never overwritten" in _fill(R, h) and "summary-2-DRAFT.xlsx" in _fill(R, h)


def test_the_done_line_comes_last_so_the_spoken_lead_in_stays_first(monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    job_hold.reset()
    job_hold.note_fill({"written": True, "output": "out-DRAFT.xlsx", "filled": 4, "missing": []})
    lead = "Yes, I'll review the Pacific Palms deal documents and fill in the template. Let me start by pulling the files."
    got = eb._job_hold_reply(lead, lead, {"messages": []}, {"profile": "crissa", "url": "x", "key": ""}, None, {}, None, lambda t: None)
    assert got.startswith("Yes, I'll review")
    assert got.index("Let me start") < got.index("Done.")


def test_her_words_end_at_a_whole_sentence_before_the_done_line(monkeypatch):
    """The real-brain runs spoke 'The loa Done.': her own words are cut back to the last sentence end; with none, the line alone."""
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    gw = {"profile": "crissa", "url": "x", "key": ""}
    job_hold.reset()
    job_hold.note_fill({"written": True, "output": "out-DRAFT.xlsx", "filled": 4, "missing": []})
    cut = "Yes, I'll review the documents. The summary is filled. The loa"
    got = eb._job_hold_reply(cut, cut, {"messages": []}, gw, None, {}, None, lambda t: None)
    assert "The loa" not in got and got.startswith("Yes, I'll review the documents. The summary is filled. Done.")
    job_hold.reset()
    job_hold.note_fill({"written": True, "output": "out-DRAFT.xlsx", "filled": 4, "missing": []})
    long = "Yes, I'll review the documents. " + "word " * 200
    got = eb._job_hold_reply(long, long, {"messages": []}, gw, None, {}, None, lambda t: None)
    assert got.startswith("Yes, I'll review the documents. Done.") and "word" not in got
    job_hold.reset()
    job_hold.note_fill({"written": True, "output": "out-DRAFT.xlsx", "filled": 4, "missing": []})
    got = eb._job_hold_reply("no sentence end here", "no sentence end here", {"messages": []}, gw, None, {}, None, lambda t: None)
    assert got.startswith("Done.")
