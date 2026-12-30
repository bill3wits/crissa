"""b31 12-24, THE DESK MERGED INTO 2.0.1 (CRISSA_DESK ships on) and brought up to the rules of 12-24. Each case here was red
against the merged 12-14 code, then green:

  - the page a person reads says "Crissa", and a deliverable's check reads in plain words (no line meant for the brain), with the
    legal bar on it: a check is a first pass over the figures, never an approval
  - the running marker keeps the process's start time beside its pid (the one group helper's start_time): another process given the
    same number is not taken for a pass
  - the pass is its own process: it reads the kit's one switch file itself (scripts/desk-round.py), and --check says what tonight's
    pass would do without running anything
  - the Privacy row (CRISSA_DESK_PRIVATE, default 1): the desk page is one of the User's documents (asked for, it is noted as opened
    and its lines are known as local text); in Office the steps on the screen and the log carry no file name and no brief, and the
    pass does not put the page on the sheet by itself; the done line waits for the identified User in the room and goes by the
    announcer's road
  - nothing is written outside the tray and the state home; every action is refused for a person who is not the identified User
  - the four desk switches are in the kit's one switch file
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import desk_round as D  # noqa: E402
from crissa_bridge import review_call, review_ledger, template_fill  # noqa: E402

COOL = lambda: 50.0          # noqa: E731
NO = lambda h: False         # noqa: E731


class Brain:
    def __init__(self, values=None, mems="MEMORIES: NONE"):
        self.values = values or {}
        self.mems = mems

    def __call__(self, msgs):
        if msgs[0]["content"] == D.JOB_SYSTEM:
            return json.dumps(self.values)
        if msgs[0]["content"] == D.DAY_SYSTEM:
            return "DAY: A quiet day of rent rolls.\n" + self.mems
        return "BRIEF: The tenant asks for a later date.\nNEXT: REPLY: Thank you, the later date works."


@pytest.fixture
def world(tmp_path, monkeypatch):
    home, share = tmp_path / "home", tmp_path / "share"
    home.mkdir()
    share.mkdir()
    for k, v in (("CRISSA_DESK", "1"), ("CRISSA_TEMPLATE_TOOL", "1"), ("CRISSA_REVIEW_LOOP", "1")):
        monkeypatch.setenv(k, v)
    for k in ("CRISSA_REVIEW_SUB", "CRISSA_DESK_PRIVATE", "CRISSA_PRIVACY_MODE"):
        monkeypatch.delenv(k, raising=False)
    D.ensure_desk(share)
    D.say_hook = None
    review_ledger.clear()
    saved = [dict(m._ASKER) for m in (template_fill, review_call)]
    yield home, share
    for m, s in zip((template_fill, review_call), saved):
        m._ASKER.update(s)


def deal(share, price_in_source="$4,500,000"):
    d = D.tray(share) / "Oak Plaza"
    d.mkdir()
    (d / "packet-template.md").write_text("Deal: {{deal_name}}\nPrice: {{price}}\n")
    (d / "offering-memo.txt").write_text("Deal name: Oak Plaza. The asking price is %s.\n" % price_in_source)


def run(world, brain, day=None, **kw):
    home, share = world
    day = day or {"asked": ["what is the rent roll"], "shown": [], "remembered": []}
    return D.run_pass(home, share, brain, mode="request", heat=COOL, office=NO, own_day=lambda d: day, **kw)


# ---------------------------------------------------------------------------------------------- the words a person reads
def test_the_page_and_the_day_page_say_crissa(world):
    home, share = world
    (D.tray(share) / "note.txt").write_text("Please move the meeting to Friday.\n")
    out = run(world, Brain(mems="MEMORIES: The owner likes Friday meetings -- said twice"))
    page = Path(out["page"]).read_text()
    assert "## Crissa's day" in page
    day = (home / "memory" / "docs").glob("desk-day-*.md")
    texts = page + "".join(p.read_text() for p in day)
    for word in (" her ", "Her ", " she ", "She "):
        assert word not in texts, word


def test_a_failed_check_reads_in_plain_words_and_keeps_its_figure(world):
    home, share = world
    deal(share)
    out = run(world, Brain({"deal_name": "Oak Plaza", "price": "$5,100,000"}))      # a figure that is in no source
    page = Path(out["page"]).read_text()
    assert "REVIEW FAILED" in page and "5,100,000" in page and "stays a DRAFT" in page
    for brain_words in ("review_deliverable", "Tell the User", "TO CLEAR EACH", "Fix each one"):
        assert brain_words not in page, brain_words


def test_a_passed_check_is_named_a_first_pass_never_an_approval(world):
    home, share = world
    deal(share)
    out = run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}))
    page = Path(out["page"]).read_text()
    assert "REVIEW PASSED" in page and "CHECKED" in page
    assert "first pass" in page and "never an approval" in page
    assert "review_deliverable" not in page


# ---------------------------------------------------------------------------------------------- the running marker
def test_the_marker_keeps_the_start_time_and_a_reused_number_is_not_a_pass(world):
    home, share = world
    D._mark(home, pid=os.getpid(), mode="request", total=1, done=0, started=__import__("time").time())
    d = json.loads(D._run_path(home).read_text())
    assert isinstance(d.get("start"), int) and d["start"] > 0                 # kept beside the pid, by the marker itself
    assert D.running(home) is not None
    d["start"] = d["start"] - 5                                               # the same number, another process
    D._run_path(home).write_text(json.dumps(d))
    assert D.running(home) is None
    assert D.outside_paused("web_search", {"query": "x"}, home=home) is None  # and so no road is paused for it


def test_a_marker_never_reads_pid_one_as_a_pass(world):
    home, share = world
    D._run_path(home).parent.mkdir(parents=True, exist_ok=True)
    D._run_path(home).write_text(json.dumps({"pid": 1, "started": __import__("time").time(), "total": 1, "done": 0}))
    assert D.running(home) is None


# ---------------------------------------------------------------------------------------------- the pass as a process
def _script(args, tmp_path, defaults: dict | None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CRISSA_DESK")}
    env.update(CRISSA_HOME=str(tmp_path / "h"), CRISSA_TUNING_PATH=str(tmp_path / "no-tuning.json"), CRISSA_WALL_DEFAULTS="1",
               CRISSA_AGENT_URL="http://127.0.0.1:1/v1")                 # a closed port: this script can never reach a real brain from a test
    if defaults is not None:
        f = tmp_path / "defaults.json"
        f.write_text(json.dumps({"env": defaults}))
        env["CRISSA_WALL_DEFAULTS_PATH"] = str(f)
    else:
        env.pop("CRISSA_WALL_DEFAULTS_PATH", None)
    (tmp_path / "share").mkdir(exist_ok=True)
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "desk-round.py")] + args + ["--share", str(tmp_path / "share")],
                          capture_output=True, text=True, env=env, timeout=60)


def test_the_pass_process_reads_the_kits_switch_file_itself(tmp_path):
    r = _script(["--check"], tmp_path, {"CRISSA_DESK": "0"})
    assert r.returncode == 0 and "switched off" in r.stdout, r.stdout + r.stderr
    r = _script(["--check"], tmp_path, {"CRISSA_DESK": "1"})
    assert r.returncode == 0 and "not set on" in r.stdout, r.stdout + r.stderr


def test_check_runs_nothing_and_writes_nothing(tmp_path):
    (tmp_path / "share").mkdir()
    D.ensure_desk(tmp_path / "share")
    (tmp_path / "share" / "Desk" / "note.txt").write_text("a note\n")
    r = _script(["--check"], tmp_path, None)                                  # the shipped switch file
    assert r.returncode == 0 and "would not run" in r.stdout and "1 item" in r.stdout, r.stdout + r.stderr
    assert not (tmp_path / "share" / "Desk" / D.LEDGER).exists() and not list((tmp_path / "share" / "Desk" / "Morning").glob("*"))
    assert not (tmp_path / "h" / "desk").exists()


# ---------------------------------------------------------------------------------------------- the Privacy row
def test_the_desk_page_asked_for_is_one_of_the_users_documents(world, monkeypatch, tmp_path):
    home, share = world
    from crissa_bridge import privacy_calls, tool_gate_call
    (D.tray(share) / "note.txt").write_text("Please move the meeting to Friday, the tenant cannot make Thursday at all.\n")
    out = run(world, Brain())
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setattr(privacy_calls, "HOME", tmp_path / "privacy-home")
    (tmp_path / "privacy-home").mkdir()
    tool_gate_call._LOCAL.clear()
    try:
        monkeypatch.setenv("CRISSA_DESK_PRIVATE", "0")                        # the kill switch: the page is a plain answer, as built 12-14
        text = D.run("desk", {"action": "show"}, home=home, share=share, is_user=True)
        assert text.startswith("Desk page") and privacy_calls._mod().documents_open(tmp_path / "privacy-home") == []
        monkeypatch.delenv("CRISSA_DESK_PRIVATE")
        text = D.run("desk", {"action": "show"}, home=home, share=share, is_user=True)
        assert privacy_calls._mod().documents_open(tmp_path / "privacy-home") == [out["page"]]
        assert tool_gate_call.is_local_text(text.split("\n", 1)[1])
    finally:
        tool_gate_call._LOCAL.clear()
        privacy_calls._UNRECORDED["n"] = 0


def test_in_office_the_screen_and_the_log_carry_no_name_and_no_brief_and_the_page_is_not_put_up(world, monkeypatch):
    home, share = world
    (D.tray(share) / "lease-of-the-oak-plaza.txt").write_text("The tenant asks for a later date.\n")
    deal(share)
    posted = []
    steps = D.make_poster("http://127.0.0.1:1", post=lambda url, body: posted.append(body["step"]) or {"ok": True})
    monkeypatch.setattr(D, "_office_mode", lambda: True)
    out = run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}), steps=steps)
    shown = json.dumps(posted)
    assert posted and "lease-of-the-oak-plaza" not in shown and "Oak Plaza" not in shown and "later date" not in shown
    assert not [s for s in posted if s["stage"] == "display"]                 # the pass does not put the page on the sheet
    assert any("ask" in s["title"].lower() and "desk page" in s["title"].lower() for s in posted)
    log = D.log_path(home).read_text()
    assert "lease-of-the-oak-plaza" not in log and "Oak Plaza" not in log
    assert Path(out["page"]).is_file() and out["read"] == 1                   # the work itself is the same
    # Home: names, briefs and the page, as built
    posted.clear()
    monkeypatch.setattr(D, "_office_mode", lambda: False)
    (D.tray(share) / "second-note.txt").write_text("Another note.\n")
    run(world, Brain(), steps=D.make_poster("http://127.0.0.1:1", post=lambda url, body: posted.append(body["step"]) or {"ok": True}))
    assert "second-note.txt" in json.dumps(posted) and [s for s in posted if s["stage"] == "display"]


def test_the_kill_switch_puts_the_office_screen_back_as_built(world, monkeypatch):
    home, share = world
    (D.tray(share) / "a-note.txt").write_text("The tenant asks for a later date.\n")
    posted = []
    monkeypatch.setattr(D, "_office_mode", lambda: True)
    monkeypatch.setenv("CRISSA_DESK_PRIVATE", "0")
    run(world, Brain(), steps=D.make_poster("http://127.0.0.1:1", post=lambda url, body: posted.append(body["step"]) or {"ok": True}))
    assert "a-note.txt" in json.dumps(posted) and [s for s in posted if s["stage"] == "display"]


def test_the_done_line_waits_for_the_identified_user_and_goes_by_the_announcers_road(monkeypatch):
    from crissa_bridge import ear_bridge as EB
    said, direct = [], []
    monkeypatch.setattr(EB, "_job_announce", lambda line, tag="job_done": said.append((line, tag)))
    monkeypatch.setattr(EB, "speak_blocking", lambda *a, **k: direct.append(a))
    monkeypatch.delenv("CRISSA_DESK_PRIVATE", raising=False)
    monkeypatch.setattr(EB, "_mail_user_in_room", lambda: False)
    assert EB._desk_say("Your desk is done: 2 briefs, 1 draft; the page is up.") is False and not said and not direct
    monkeypatch.setattr(EB, "_mail_user_in_room", lambda: True)
    assert EB._desk_say("Your desk is done: 2 briefs, 1 draft; the page is up.") is True
    assert said == [("Your desk is done: 2 briefs, 1 draft; the page is up.", "desk_done")] and not direct


# ---------------------------------------------------------------------------------------------- only the owner, only the tray
def test_every_action_is_refused_for_a_person_who_is_not_the_identified_user(world):
    home, share = world
    (D.tray(share) / "note.txt").write_text("a note\n")
    started = []
    for a in ({"action": "do"}, {"action": "stop"}, {"action": "show"}, {"action": "keep", "which": "all"},
              {"action": "nightly", "on": True}, {"action": "anything"}):
        r = D.run("desk", a, home=home, share=share, is_user=False, spawn=lambda *x: started.append(x))
        assert r.startswith("NOT DONE") and "identified" in r, (a, r)
    assert not started and D.settings(home)["nightly"] is False and not D.ledger_rows(share)
    assert D.prompt_line(home, is_user=False) == ""


def test_a_whole_pass_writes_only_inside_the_tray_and_the_state_home(world, tmp_path):
    home, share = world
    (D.tray(share) / "note.txt").write_text("Please move the meeting to Friday.\n")
    deal(share)
    before = {p for p in tmp_path.rglob("*")}
    run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}, mems="MEMORIES: Friday meetings -- said twice"))
    new = [p for p in tmp_path.rglob("*") if p not in before and p.is_file()]
    assert new
    tray, outside = D.tray(share).resolve(), []
    for p in new:
        rp = p.resolve()
        if not (str(rp).startswith(str(tray) + os.sep) or str(rp).startswith(str(home.resolve()) + os.sep)):
            outside.append(str(p))
    assert not outside, outside
    assert not [p for p in new if D.tray(share) in p.parents and p.parent.name not in ("Desk", "Drafts", "Morning")]   # originals' folders untouched


def test_the_outside_pause_covers_mail_too(world, monkeypatch):
    home, share = world
    D._mark(home, pid=os.getpid(), mode="request", total=1, done=0, started=__import__("time").time())
    assert D.outside_paused("mail_send", {"draft": "1"}, home=home) == D.PAUSED_SENTENCE
    assert D.outside_paused("mail_list", {}, home=home) == D.PAUSED_SENTENCE
    assert D.outside_paused("calculate", {"expression": "1+1"}, home=home) is None


# ---------------------------------------------------------------------------------------------- the one switch file
def test_the_desk_switches_are_in_the_kits_one_switch_file_and_the_desk_ships_on():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    for name in ("CRISSA_DESK", "CRISSA_DESK_NIGHTLY", "CRISSA_DESK_PAUSE_OUTSIDE", "CRISSA_DESK_PRIVATE"):
        assert d["env"].get(name) == "1", name
        assert d["why"].get(name), name
    assert D.DEFAULTS["nightly"] is False                                     # at night only by the User's own setting
    m = json.loads((ROOT / "modules" / "tools" / "desk" / "tool.json").read_text(encoding="utf-8"))
    assert m["switch"] == {"env": "CRISSA_DESK", "default": "on"} and m["permissions"]["calls_out"] is False
    assert m["permissions"]["export_face"] == "none" and "Her " not in m["title"]
