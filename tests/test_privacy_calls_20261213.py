"""Build 29 part Q, slice B (2026-12-13): the bridge's calls into the Privacy row (modules/ear/crissa_bridge/privacy_calls.py and its
hooks in display_call.py / ear_bridge.py), the one sentence of the display tool, and the panel's face check on leaving Office.
Temp homes only; the copy buffer is ALWAYS a stub; no network (every tool that could reach out is replaced); no port."""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import crissa_privacy_mode as P  # noqa: E402
from crissa_bridge import display_call as D  # noqa: E402
from crissa_bridge import own_tools, privacy_calls as PC  # noqa: E402
import test_work_on_screen_20261213 as W  # noqa: E402

DEAL = ROOT / "tests" / "fixtures" / "rehearsal_deal_20261212"
BRIDGE = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")


@pytest.fixture
def rig(monkeypatch, tmp_path):
    """Switch on, a brain on this computer, a temp state home, the buffer stubbed, nothing reaches out."""
    cleared = []
    monkeypatch.setattr(P, "clear_copy_buffer", lambda *a, **k: cleared.append(1) or "stub")
    monkeypatch.setattr(PC, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    for k in ("CRISSA_SEARCH_KILL", "CRISSA_AGENT_URL", "CRISSA_AGENT_PRESET"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "agent.json").write_text(json.dumps({"url": "http://127.0.0.1:8000/v1", "preset": "local"}))
    P._CACHE.clear()
    wentout = []

    def boom(*a, **k):
        wentout.append(a)
        return "WENT OUT"
    for n in ("web_search", "web_read", "web_read_deep", "add_document"):
        monkeypatch.setattr(own_tools, n, boom)
    monkeypatch.setenv("CRISSA_SEARCH_URL", "http://searx.office.example:8080")
    monkeypatch.setenv("CRISSA_FIRECRAWL_URL", "http://fire.office.example:3002")
    monkeypatch.setenv("CRISSA_OWN_TOOLS", "1")
    return type("Rig", (), {"home": tmp_path, "cleared": cleared, "went": wentout})


def office(home):
    ok, why = P.set_mode("office", "test", home, {"CRISSA_PRIVACY_MODE": "1"})
    assert ok, why


def call(name, args, post=None):
    c = D.Calls()
    c.fold([{"index": 0, "id": "t1", "function": {"name": name, "arguments": json.dumps(args)}}])
    return D.run(c, "http://127.0.0.1:1/v1/display-tool", post=post or (lambda u, b: {"ok": True, "result": "shown: x (document, 1 lines) in the sheet on the right of the screen"}))


def log_lines(home):
    p = home / "logs" / "outside_lookups.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _docs(monkeypatch, home):
    docs = home / "documents"
    import shutil
    shutil.copytree(DEAL, docs)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", str(docs))
    from crissa_bridge import local_docs, template_fill
    monkeypatch.setattr(local_docs, "HOME", home)
    monkeypatch.setattr(template_fill, "HOME", home)
    local_docs.note_asker("bau", True)
    return docs


# ---- ruling: the switch off = no call into the module at all
def test_switch_off_never_touches_the_module_and_the_prompt_is_byte_for_byte(monkeypatch, tmp_path):
    class Boom:
        def __getattr__(self, n):
            raise AssertionError("the privacy module was asked while the switch is off: " + n)
    monkeypatch.setitem(sys.modules, "crissa_privacy_mode", Boom())
    monkeypatch.delenv("CRISSA_PRIVACY_MODE", raising=False)
    monkeypatch.setattr(PC, "HOME", tmp_path)
    assert PC.on() is False and PC.gate("web_search", {"query": "x"}) is None and PC.close("x") is None
    PC.note_open("read_document", {"path": "/a.pdf"})
    PC.after([{"name": "web_search", "args": "{}", "result": "ok"}])
    assert PC.prompt_lines() == ""
    monkeypatch.setattr(own_tools, "web_search", lambda *a, **k: "found")
    monkeypatch.setenv("CRISSA_SEARCH_URL", "http://searx.example:1")
    monkeypatch.setenv("CRISSA_OWN_TOOLS", "1")
    r = call("web_search", {"query": "rates"})
    assert r[0]["result"] == "found" and not r[0].get("paused")
    from crissa_bridge import ear_bridge as eb
    assert eb.system_text() == eb._system_rules()
    eb.privacy_close("bridge start", board=False)                       # a no-op, no module call
    assert not (tmp_path / "privacy_mode.json").exists()


# ---- ruling 7: the lines added to the brain's instructions
def test_the_brain_gets_the_ask_back_line_in_both_modes_and_the_lock_line_only_while_locked(rig, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    base = eb._system_rules()
    t = eb.system_text()
    assert t.startswith(base) and PC.ASK_LINE in t and PC.LOCK_LINE not in t
    assert PC.ASK_LINE == ("Repeat an ask back briefly before acting on it, and check with the User whenever the request or where it "
                           "goes is unclear.")
    office(rig.home)
    P.note_doc_opened("/a.pdf", rig.home, {"CRISSA_PRIVACY_MODE": "1"})
    t = eb.system_text()
    assert PC.ASK_LINE in t and t.endswith(PC.LOCK_LINE)
    assert PC.LOCK_LINE == "Local documents are open: outside tools are paused until the documents are closed."
    import re
    assert not re.search(r"\b(?:don'?t|never|do not)\b", PC.ASK_LINE + PC.LOCK_LINE, re.I)       # dos and facts, no don'ts


# ---- ruling 4: a document opened, shown or not
def test_read_document_and_fill_template_note_the_document_and_list_documents_does_not(rig, monkeypatch):
    docs = _docs(monkeypatch, rig.home)
    call("list_documents", {"folder": "documents"})
    assert P.documents_open(rig.home, os.environ) == []
    f = str(docs / "01_offering_memo_pacific_palms_invented.pdf")
    call("read_document", {"path": f, "list_only": True})
    assert P.documents_open(rig.home, os.environ) == [f]
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(rig.home / "out"))
    (rig.home / "out").mkdir()
    t = str(docs / "template_underwriting_summary.xlsx")
    call("fill_template", {"template_path": t, "inspect_only": True})
    assert P.documents_open(rig.home, os.environ) == [f, t]


# ---- ruling 5 + 6: every outbound road is paused while Office holds a document, and says so
OUTBOUND = [("web_search", {"query": "rates in Ohio"}), ("web_read", {"url": "https://example.org/a"}),
            ("web_read_deep", {"url": "https://example.org/b"}), ("add_document", {"url": "https://example.org/c"}),
            ("display", {"what": "page", "url": "https://example.org/d"}), ("display", {"what": "lookup", "query": "rates"}),
            ("update_item", {"action": "update"}), ("team", {"verb": "file", "job": "do it", "title": "t"})]
LOCAL = [("add_document", {"text": "a note", "title": "n"}), ("display", {"what": "document", "text": "hi"}),
         ("update_item", {"action": "status"}), ("team", {"verb": "state", "id": "x"}), ("recall", {"query": "q"}),
         ("read_document", {"path": "/x.pdf"}), ("fill_template", {}), ("calculate", {})]


@pytest.mark.parametrize("name,args", OUTBOUND)
def test_every_outbound_road_pauses_in_office_with_a_document_open(rig, name, args):
    office(rig.home)
    P.note_doc_opened("/clients/deal.pdf", rig.home, os.environ)
    res = PC.gate(name, args)
    assert res and "paused while documents are open" in res and res.startswith("NOT DONE")
    rows = log_lines(rig.home)
    assert rows and rows[-1]["outcome"] == "paused" and rows[-1]["mode"] == "office"


@pytest.mark.parametrize("name,args", OUTBOUND)
def test_the_same_roads_run_in_home_and_in_office_with_no_document(rig, name, args):
    assert PC.gate(name, args) is None
    office(rig.home)
    assert PC.gate(name, args) is None and log_lines(rig.home) == []


@pytest.mark.parametrize("name,args", LOCAL)
def test_local_roads_are_never_paused(rig, name, args):
    office(rig.home)
    P.note_doc_opened("/clients/deal.pdf", rig.home, os.environ)
    assert PC.gate(name, args) is None and PC.outbound(name, args) is None


def test_the_whole_road_office_read_then_search_paused_tools_withheld_then_close(rig, monkeypatch):
    from crissa_bridge import tool_loader as TL
    docs = _docs(monkeypatch, rig.home)
    office(rig.home)
    monkeypatch.setattr(TL, "HOME", rig.home)
    assert TL._network_ok(dict(os.environ)) is True                      # office, nothing open yet
    f = str(docs / "01_offering_memo_pacific_palms_invented.pdf")
    call("read_document", {"path": f, "list_only": True})
    assert P.locked(rig.home, os.environ) and TL._network_ok(dict(os.environ, CRISSA_SEARCH_KILL="0")) is False
    r = call("web_search", {"query": "rates in Ohio"})
    assert r[0]["paused"] is True and "paused while documents are open" in r[0]["result"] and rig.went == []
    assert [x["outcome"] for x in log_lines(rig.home)] == ["paused"]
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "clear_session_board", lambda: rig.cleared.append("board"))
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    eb._CONVO.add("what is in the memo", "It is a memo about a property in Ohio.")
    assert eb._CONVO.messages()
    assert PC.close_heard("close the documents")
    eb.privacy_close("spoken close")
    assert not P.locked(rig.home, os.environ) and TL._network_ok(dict(os.environ)) is True
    assert rig.cleared == [1, "board"]                                    # the buffer once, then the session-clear road once
    assert eb._CONVO.messages() == []                                     # the conversation starts fresh
    assert call("web_search", {"query": "rates"})[0]["result"] == "WENT OUT"
    eb._CONVO.add("a", "b")


def test_home_with_the_same_steps_pauses_nothing_and_close_changes_nothing(rig, monkeypatch):
    docs = _docs(monkeypatch, rig.home)
    call("read_document", {"path": str(docs / "01_offering_memo_pacific_palms_invented.pdf"), "list_only": True})
    assert P.documents_open(rig.home, os.environ) and not P.locked(rig.home, os.environ)
    assert call("web_search", {"query": "rates"})[0]["result"] == "WENT OUT"
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "clear_session_board", lambda: rig.cleared.append("board"))
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    eb._CONVO.clear()
    eb._CONVO.add("what is in the memo", "A memo.")
    eb.privacy_close("spoken close")
    assert P.documents_open(rig.home, os.environ) == [] and rig.cleared == []         # no buffer clear, no fresh start
    assert eb._CONVO.messages() != []
    eb._CONVO.clear()


# ---- ruling 6: the list of what went out, both modes
def test_what_went_out_is_logged_sent_or_failed_in_both_modes(rig, monkeypatch):
    call("web_search", {"query": "rates in Ohio"})
    monkeypatch.setattr(own_tools, "web_read", lambda *a, **k: "NOT DONE: no answer")
    call("web_read", {"url": "https://example.org/x"})
    office(rig.home)
    call("web_search", {"query": "second"})
    rows = log_lines(rig.home)
    assert [(r["words"], r["outcome"], r["mode"]) for r in rows] == [
        ("rates in Ohio", "sent", "home"), ("https://example.org/x", "failed", "home"), ("second", "sent", "office")]
    assert rows[0]["where_to"] == "searx.office.example" and rows[1]["where_to"] == "example.org"
    call("recall", {"query": "q"})
    assert len(log_lines(rig.home)) == 3                                  # a local call is never logged


# ---- ruling 2: close roads, no timer
def test_no_timer_on_the_lock(rig):
    office(rig.home)
    P.note_doc_opened("/a.pdf", rig.home, os.environ)
    st = json.loads((rig.home / "privacy_mode.json").read_text())
    st["ts"] = 1.0
    (rig.home / "privacy_mode.json").write_text(json.dumps(st))
    P._CACHE.clear()
    assert P.locked(rig.home, os.environ) and P.locked_fast(rig.home, os.environ)
    src = (ROOT / "lib" / "crissa_privacy_mode.py").read_text() + (ROOT / "modules/ear/crissa_bridge/privacy_calls.py").read_text()
    assert "Timer" not in src and "threading" not in src


@pytest.mark.parametrize("s", ["close the documents", "close the document", "we are done with the documents", "we're done with the documents",
                               "Okay, close these documents.", "I am finished with the document", "shut the documents"])
def test_the_spoken_close_detector_hears_these(s):
    assert PC.close_heard(s)


@pytest.mark.parametrize("s", ["", "read the document", "close the door", "what is in the documents folder", "open the documents",
                               "close the document and then tell me all about the rent roll and the loan terms please"])
def test_the_spoken_close_detector_does_not_hear_these(s):
    assert not PC.close_heard(s)


def test_the_close_roads_are_wired_in_the_bridge():
    tree = ast.parse(BRIDGE)
    fn = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    first = lambda f: ast.unparse(fn[f].body[1] if isinstance(fn[f].body[0], ast.Expr) else fn[f].body[0])
    assert "privacy_close('session clear', board=False)" in first("clear_session_board")
    assert "privacy_user_close('take down', is_user=_privacy_asker_is_user(t), board=False)" in ast.unparse(fn["_display_take_down"])
    assert "privacy_close" not in ast.unparse(fn["board_pin_new_page"])          # the brain's display clear never lifts the lock
    assert 'privacy_close("bridge start", board=False)' in BRIDGE
    zr = BRIDGE[BRIDGE.index("def crissa_reply("):]
    assert zr.index("privacy_heard(user_text") < zr.index("if level == \"guest\":") < zr.index("history_for(level, gw")   # before the request is built
    assert "privacy_heard(text" not in BRIDGE.split("def crissa_reply(")[0].split("def _privacy_asker_is_user")[-1]    # no loop call: the asker is not known there


def test_a_take_down_by_the_user_closes_the_documents_but_the_brains_display_clear_never_does(rig, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    monkeypatch.setattr(eb, "clear_session_board", lambda: rig.cleared.append("board"))
    monkeypatch.setattr(eb.display_call, "take_down", lambda url, **k: (True, "cleared: the sheet is down"))
    monkeypatch.setattr(eb, "speak_blocking", lambda *a, **k: None)
    monkeypatch.setattr(eb, "_privacy_asker_is_user", lambda t: True)
    office(rig.home)
    P.note_doc_opened("/a.pdf", rig.home, os.environ)
    eb.board_pin_new_page(json.dumps({"what": "clear"}))               # the brain's tool call
    assert P.documents_open(rig.home, os.environ) == ["/a.pdf"] and P.locked(rig.home, os.environ) and rig.cleared == []
    assert eb._display_take_down("take it down", {"person_id": "u"}) is True      # the User's words
    assert P.documents_open(rig.home, os.environ) == [] and rig.cleared == [1]


def test_fix2_office_read_then_the_brains_display_clear_then_a_search_in_the_same_run_is_still_paused(rig, monkeypatch):
    docs = _docs(monkeypatch, rig.home)
    office(rig.home)
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    call("read_document", {"path": str(docs / "01_offering_memo_pacific_palms_invented.pdf"), "list_only": True})
    r = call("display", {"what": "clear"}, post=lambda u, b: {"ok": True, "result": "cleared: the sheet is down"})
    assert r[0]["result"].startswith("cleared")
    eb.board_pin_new_page(json.dumps({"what": "clear"}))               # what the bridge does after the brain's clear
    assert P.locked(rig.home, os.environ)
    r = call("web_search", {"query": "words from the memo"})
    assert r[0]["paused"] is True and rig.went == []
    assert [x["outcome"] for x in log_lines(rig.home)] == ["paused"]


def test_a_bridge_start_closes_what_an_earlier_process_left_open(rig, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    office(rig.home)
    P.note_doc_opened("/left-over.pdf", rig.home, os.environ)
    eb.privacy_close("bridge start", board=False)
    assert not P.locked(rig.home, os.environ) and rig.cleared == [1]


# ---- ruling 9: the work-on-screen sheet keeps working while Office is locked
def test_a_locked_office_does_not_stop_the_work_sheet_or_its_steps(rig, monkeypatch, tmp_path):
    P.note_doc_opened("/seed.pdf", rig.home, os.environ)
    office(rig.home)
    assert P.locked(rig.home, os.environ)
    sent = []
    sandbox = rig.home / "wos"
    sandbox.mkdir()
    res, out = W.replay(sandbox, monkeypatch, on=True, post=W.make_post(sent))
    assert sent and any(b.get("step") for b in sent)                       # the steps were sent
    assert P.locked(rig.home, os.environ)                                  # and Office is still locked
    assert any(r[0] == "display" and r[1].startswith("shown") for r in res)   # the wrap-up sheet opened
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert "crissa_privacy_mode" not in src and "privacy_calls" not in src


# ---- ruling 10: one source for the display tool's sentence
@pytest.mark.parametrize("args", [{"what": "document", "title": "T", "text": "a\nb\nc"}, {"what": "document", "text": "one"},
                                  {"what": "page", "url": "https://example.org/x", "title": "P"}, {"what": "lookup", "query": "rates"}])
def test_the_work_sheet_result_is_the_display_tools_own_sentence(args):
    import crissa_display as zd
    p = zd.plan(args)
    ran = zd.run(args, apply_card=lambda b: (200, {"ok": True}), open_sheet=lambda u: {"ok": True}, close_sheet=lambda: True)
    assert ran == zd.shown_line(p)
    if p["what"] == "document":
        assert D._work_display_result(args) == ran


# ---- ruling 8: leaving Office always needs the face
def _panel(monkeypatch, tmp):
    spec = importlib.util.spec_from_file_location("crissa_panel_privacy_b", ROOT / "scripts" / "crissa-panel-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "_state_home", lambda: tmp)
    return m


def test_leaving_office_asks_for_the_face_whatever_security_says_and_choosing_office_follows_the_old_rule(rig, monkeypatch):
    panel = _panel(monkeypatch, rig.home)
    import crissa_home as H
    import crissa_menu as M
    asked = []
    monkeypatch.setattr(H, "is_house", lambda *a, **k: False)
    monkeypatch.setattr(H, "owner_id", lambda *a, **k: "u1")
    monkeypatch.setattr(M, "_presence", lambda *a, **k: {})
    seen = {"ok": False}
    monkeypatch.setattr(H, "face_sequence", lambda *a, **k: asked.append(1) or {"ok": seen["ok"], "why": "not_seen", "line": "Look at the camera."})
    code, out = panel.privacy_post({"mode": "office"})
    assert code == 200 and out["mode"] == "office" and asked == []          # choosing Office: no forced face
    code, out = panel.privacy_post({"mode": "home"})
    assert code == 200 and out.get("face") == "refused" and "Look at the camera" in out["note"] and asked == [1]
    assert P.mode(rig.home, os.environ) == "office"                         # nothing changed
    seen["ok"] = True
    code, out = panel.privacy_post({"mode": "home"})
    assert code == 200 and out["mode"] == "home" and out["ok"] is True
    monkeypatch.setattr(H, "owner_id", lambda *a, **k: "")                  # no User enrolled yet: nothing to protect
    office(rig.home)
    asked.clear()
    assert panel.privacy_post({"mode": "home"})[1]["mode"] == "home" and asked == []


# ---- the two pages, the drive
def test_the_row_is_on_the_one_panel_page_and_the_feed_page_has_no_route_for_it():
    feed = (ROOT / "scripts" / "voiceonly-home-server.py").read_text()
    assert "/v1/privacy" not in feed and "privacyRow" not in (ROOT / "display" / "voiceonly-panel.html").read_text()
    v2 = (ROOT / "display" / "crissa-panel-v2.js").read_text()
    assert "privacy" not in v2.lower()                                      # the second look rides on the same page, which carries the row


def test_the_drive_has_a_privacy_case():
    src = (ROOT / "scripts" / "panel-drive.py").read_text()
    ast.parse(src)
    assert '--privacy' in src and 'cases.includes("privacy")' in src and 'CRISSA_PRIVACY_MODE' in src


# ---- fix 1: the gate fails closed
def _locked_office(rig):
    office(rig.home)
    P.note_doc_opened("/clients/deal.pdf", rig.home, os.environ)


def test_fix1a_a_failed_log_write_is_printed_and_the_call_is_still_paused(rig, monkeypatch, capsys):
    _locked_office(rig)
    def bad(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(P, "log_outside", bad)
    r = call("web_search", {"query": "x"})
    assert r[0]["paused"] is True and "paused while documents are open" in r[0]["result"] and rig.went == []
    assert "could not be written" in capsys.readouterr().out


def test_fix1b_a_check_that_raises_pauses_with_a_plain_reason(rig, monkeypatch):
    _locked_office(rig)
    def bad(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(P, "may_send", bad)
    r = call("web_search", {"query": "x"})
    assert r[0]["paused"] is True and "the privacy check could not be read" in r[0]["result"] and rig.went == []
    r = call("recall", {"query": "x"})                                   # a local road is not an outbound road
    assert not r[0].get("paused")


def test_fix1c_a_module_that_cannot_be_loaded_pauses_every_outbound_road_loudly(rig, monkeypatch, capsys):
    monkeypatch.setattr(PC, "_mod", lambda: None)
    for name, args in OUTBOUND:
        res = PC.gate(name, args)
        assert res and "the privacy check could not be loaded" in res, name
    assert PC.gate("recall", {"query": "q"}) is None
    r = call("web_search", {"query": "x"})
    assert r[0]["paused"] is True and rig.went == []
    assert "cannot be loaded" in capsys.readouterr().out


def test_fix1d_an_outbound_road_that_cannot_be_classified_is_paused(rig, monkeypatch):
    def bad(*a, **k):
        raise ValueError("x")
    monkeypatch.setattr(PC, "outbound", bad)
    assert "could not be read" in PC.gate("web_search", {"query": "q"})
    assert PC.gate("recall", {"query": "q"}) is None


def test_fix1e_a_document_that_could_not_be_recorded_pauses_the_roads_until_a_close(rig, monkeypatch, capsys):
    docs = _docs(monkeypatch, rig.home)
    office(rig.home)
    real = P.note_doc_opened
    def bad(*a, **k):
        raise OSError("read-only")
    monkeypatch.setattr(P, "note_doc_opened", bad)
    call("read_document", {"path": str(docs / "01_offering_memo_pacific_palms_invented.pdf"), "list_only": True})
    assert "could not be recorded" in capsys.readouterr().out and PC._UNRECORDED["n"] == 1
    r = call("web_search", {"query": "x"})
    assert r[0]["paused"] is True and "could not be recorded" in r[0]["result"] and rig.went == []
    monkeypatch.setattr(P, "note_doc_opened", real)
    PC.close("test")                                                      # a close ends it
    assert PC._UNRECORDED["n"] == 0 and call("web_search", {"query": "x"})[0]["result"] == "WENT OUT"


def test_fix1f_an_unrecorded_document_in_home_does_not_pause_anything(rig, monkeypatch):
    docs = _docs(monkeypatch, rig.home)
    monkeypatch.setattr(P, "note_doc_opened", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    call("read_document", {"path": str(docs / "01_offering_memo_pacific_palms_invented.pdf"), "list_only": True})
    assert call("web_search", {"query": "x"})[0]["result"] == "WENT OUT"
    PC._UNRECORDED["n"] = 0


@pytest.fixture(autouse=True)
def _reset_unrecorded():
    PC._UNRECORDED["n"] = 0
    yield
    PC._UNRECORDED["n"] = 0


# ---- fix 3: the fresh start comes before the turn is built
def test_fix3_close_and_look_up_in_one_sentence_the_request_carries_no_earlier_text(rig, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    monkeypatch.setattr(eb, "clear_session_board", lambda: rig.cleared.append("board"))
    office(rig.home)
    P.note_doc_opened("/clients/deal.pdf", rig.home, os.environ)
    eb._CONVO.clear()
    eb._CONVO.add("what does the loan term sheet say", "The Pacific Palms loan is 62 million at 6.1 percent, due 2031.")
    said = "close the documents and look up the weather"
    assert eb.privacy_heard(said, is_user=True) is True                    # the loop's call, before the turn is dispatched
    gw = {"session_header": ""}
    messages = [{"role": "system", "content": eb.system_text()}] + eb.history_for("bau", gw) + [{"role": "user", "content": said}]
    blob = json.dumps(messages)
    assert "Pacific Palms" not in blob and "62 million" not in blob and "loan term sheet" not in blob
    assert [m["role"] for m in messages] == ["system", "user"]
    assert PC.LOCK_LINE not in messages[0]["content"] and not P.locked(rig.home, os.environ)
    assert call("web_search", {"query": "the weather"})[0]["result"] == "WENT OUT"       # and the look-up may now go
    eb._CONVO.clear()


def test_fix3_a_turn_that_is_not_a_close_leaves_the_history_alone(rig, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    office(rig.home)
    P.note_doc_opened("/clients/deal.pdf", rig.home, os.environ)
    eb._CONVO.clear()
    eb._CONVO.add("earlier", "an earlier answer")
    assert eb.privacy_heard("what is the weather", is_user=True) is False
    assert eb.privacy_heard("close the documents", is_user=False) is False
    assert eb.history_for("bau", {"session_header": ""}) != [] and P.locked(rig.home, os.environ)
    eb._CONVO.clear()


# ---- fix 5: only the identified User's words close the documents
def _office_with_history(rig, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    logged = []
    monkeypatch.setattr(eb, "_log", lambda ev: logged.append(ev))
    monkeypatch.setattr(eb, "clear_session_board", lambda: rig.cleared.append("board"))
    monkeypatch.setattr(eb.display_call, "take_down", lambda url, **k: (True, "cleared: the sheet is down"))
    monkeypatch.setattr(eb, "speak_blocking", lambda *a, **k: None)
    office(rig.home)
    P.note_doc_opened("/clients/deal.pdf", rig.home, os.environ)
    eb._CONVO.clear()
    eb._CONVO.add("what does the term sheet say", "The loan is 62 million.")
    return eb, logged


def test_fix5_a_guest_saying_close_the_documents_changes_nothing(rig, monkeypatch):
    eb, logged = _office_with_history(rig, monkeypatch)
    assert eb.privacy_heard("close the documents", is_user=False) is False
    assert P.locked(rig.home, os.environ) and P.documents_open(rig.home, os.environ) == ["/clients/deal.pdf"]
    assert eb._CONVO.messages() != [] and rig.cleared == []                 # history intact, no buffer clear, no board clear
    assert [e["event"] for e in logged] == ["privacy_close_refused"]
    r = call("web_search", {"query": "the loan terms"})
    assert r[0]["paused"] is True and rig.went == []
    eb._CONVO.clear()


def test_fix5_the_same_words_from_the_identified_user_close_as_before(rig, monkeypatch):
    eb, logged = _office_with_history(rig, monkeypatch)
    assert eb.privacy_heard("close the documents", is_user=True) is True
    assert not P.locked(rig.home, os.environ) and rig.cleared == [1, "board"] and eb._CONVO.messages() == []


def test_fix5_the_take_down_words_follow_the_same_rule(rig, monkeypatch):
    eb, logged = _office_with_history(rig, monkeypatch)
    monkeypatch.setattr(eb, "_privacy_asker_is_user", lambda t: False)
    assert eb._display_take_down("take it down", {"person_id": "guest"}) is True       # the sheet still comes down
    assert P.locked(rig.home, os.environ) and eb._CONVO.messages() != [] and rig.cleared == []
    assert [e["event"] for e in logged if "privacy" in e["event"]] == ["privacy_close_refused"]
    assert call("web_search", {"query": "x"})[0]["paused"] is True
    monkeypatch.setattr(eb, "_privacy_asker_is_user", lambda t: True)
    assert eb._display_take_down("take it down", {"person_id": "user"}) is True
    assert not P.locked(rig.home, os.environ) and rig.cleared == [1]
    eb._CONVO.clear()


def test_fix5_crissa_reply_hands_privacy_heard_the_turns_own_level_and_voice(rig, monkeypatch):
    eb, logged = _office_with_history(rig, monkeypatch)
    seen = []

    class Stop(Exception):
        pass

    def hook(text, is_user):
        seen.append(is_user)
        raise Stop()                                                       # the turn is stopped here: nothing reaches any brain
    monkeypatch.setattr(eb, "privacy_heard", hook)
    for level, voice, want in (("bau", True, True), ("bau", False, False), ("guest", False, False), ("allow", True, True)):
        with pytest.raises(Stop):
            eb.crissa_reply("close the documents", person_id=None, presence={}, level=level, user_voice=voice)
        assert seen[-1] is want, (level, voice)
    eb._CONVO.clear()


def test_fix5_home_changes_nothing(rig, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    P.note_doc_opened("/a.pdf", rig.home, os.environ)
    eb._CONVO.clear()
    eb._CONVO.add("q", "a")
    assert eb.privacy_heard("close the documents", is_user=False) is False
    assert P.documents_open(rig.home, os.environ) == ["/a.pdf"] and eb._CONVO.messages() != [] and rig.cleared == []
    eb._CONVO.clear()
