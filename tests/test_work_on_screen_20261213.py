"""Work seen on screen, slice 1 (build 29 part P). A sharing mode, off by default (CRISSA_WORK_ON_SCREEN).

The work runs at full speed exactly as before; each local tool step is also sent as one step event; the sheet at /work
replays the steps calmly. These tests hold: the parity of the tools' own output with the mode on and off, off = nothing,
the guest refusal, the loopback rule, the scanned-PDF wording, the clearing, the buffer caps, a failed send, the page."""
from __future__ import annotations

import ast
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_work_steps as ws  # noqa: E402

FIXTURE_DEAL = ROOT / "tests" / "fixtures" / "rehearsal_deal_20261212"
CALLS = json.loads((ROOT / "tests" / "fixtures" / "work_on_screen_calls_20261213.json").read_text())["calls"]
ASK = "Review the deal package and show your work on the screen."


# ---- a rig: the recorded calls through the real bridge code, in a sandbox -------------------------------------------------
def _env(monkeypatch, tmp: Path, on: bool):
    docs, out = tmp / "documents", tmp / "outputs"
    shutil.copytree(FIXTURE_DEAL, docs)
    out.mkdir()
    for k in ("CRISSA_LOCAL_DOCS", "CRISSA_TEMPLATE_TOOL", "CRISSA_CALCULATE_TOOL"):
        monkeypatch.setenv(k, "1")
    monkeypatch.setenv("CRISSA_DOCS_ROOTS", str(docs))
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    monkeypatch.setenv("CRISSA_PDF_OCR", "0")                 # the scanned roof notice is the no-text-layer case: this computer's tesseract (read since build 30) must not read it
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1" if on else "0")
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN_AUTO", "0")     # these cases are the phrase road; the automatic road has its own file (14 Dec)
    from crissa_bridge import calculate_call, local_docs, template_fill
    monkeypatch.setattr(local_docs, "HOME", tmp)
    monkeypatch.setattr(template_fill, "HOME", tmp)
    return docs, out


def _asker(level="bau", voice=True):
    from crissa_bridge import calculate_call, local_docs, template_fill
    for m in (local_docs, template_fill, calculate_call):
        m.note_asker(level, voice)


def replay(tmp: Path, monkeypatch, *, on: bool, post, asked=ASK, level="bau", voice=True, calls=None):
    """Every recorded call, in its round, through display_call.run. Returns [(name, result)] with the sandbox path as {T}."""
    from crissa_bridge import display_call
    docs, out = _env(monkeypatch, tmp, on)
    _asker(level, voice)
    display_call.work_begin(asked)
    ran_all = []
    rounds = {}
    for c in (calls or CALLS):
        rounds.setdefault(c["round"], []).append(c)
    for rnd, cs in sorted(rounds.items()):
        batch = display_call.Calls()
        batch.fold([{"index": i, "id": "c%d_%d" % (rnd, i),
                     "function": {"name": c["name"], "arguments": json.dumps(c["args"]).replace("{D}", str(docs))}}
                    for i, c in enumerate(cs)])
        display_call.work_round(rnd)
        ran_all += display_call.run(batch, "http://127.0.0.1:8223/v1/display-tool", post=post)
    display_call.work_end()
    return [(r["name"], str(r["result"]).replace(str(tmp), "{T}")) for r in ran_all], out


def make_post(sent: list, buf=None, shown: list | None = None):
    """A stand-in for the player: the display tool answers shown; /v1/work-step goes into a real Buffer."""
    shown = [] if shown is None else shown

    def post(url, body):
        if url.endswith("/v1/work-step"):
            sent.append(body)
            if buf is not None:
                if body.get("new_job"):
                    buf.new_job()
                seq = buf.add(body.get("step"))
                return {"ok": seq is not None, "seq": seq}
            return {"ok": True}
        shown.append(body)
        import crissa_display
        return {"ok": True, "result": crissa_display.run(body.get("arguments") or {}, apply_card=lambda b: (200, {"ok": True}),
                                                          open_sheet=lambda u: {"ok": True}, close_sheet=lambda: True)}
    return post


def docx_xml(out: Path) -> bytes:
    f = next(out.glob("*.docx"))
    with zipfile.ZipFile(f) as z:
        return z.read("word/document.xml")


# ---- parity: the mode changes nothing the brain or the file sees ----------------------------------------------------------
def test_parity_tool_returns_and_filled_file_are_identical_with_the_switch_0_and_1(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    sent_off, sent_on, buf = [], [], ws.Buffer()
    r0, out0 = replay(a, monkeypatch, on=False, post=make_post(sent_off))
    r1, out1 = replay(b, monkeypatch, on=True, post=make_post(sent_on, buf))
    assert [n for n, _ in r0] == [c["name"] for c in CALLS] and len(r0) == 28
    assert r0 == r1, "every tool return string is byte for byte what it is with the mode off"
    assert docx_xml(out0) == docx_xml(out1)
    assert len(list(out1.glob("*.docx"))) == 1 and len(list(out0.glob("*.docx"))) == 1
    assert sent_off == [], "off: no step event"
    assert len(sent_on) == 28 - 0, "one step event per tool call (the display wrap-up included)"
    assert len(buf) == 28


def test_the_steps_carry_the_structured_detail_not_scraped_prose(tmp_path, monkeypatch):
    sent, buf = [], ws.Buffer()
    replay(tmp_path, monkeypatch, on=True, post=make_post(sent, buf))
    steps = buf.since(0)
    stages = [s["stage"] for s in steps]
    assert stages[0] == "folder" and stages.count("meta") == 4
    assert {"folder", "meta", "doc", "table", "scan_limit", "calc", "template_inspect", "template_fill", "display"} <= set(stages)
    assert set(steps[0]) == set(ws.FIELDS)
    folder = steps[0]["payload"]["files"]
    assert any(f["name"].startswith("01_offering") for f in folder) and all({"name", "size", "when"} <= set(f) for f in folder)
    calc = [s for s in steps if s["stage"] == "calc"]
    assert calc and all(s["payload"]["formula"] and s["payload"]["headline"] for s in calc)
    dscr = next(s for s in calc if s["payload"].get("label") == "DSCR" and s["payload"].get("action") == "expr")
    assert dscr["payload"]["verdict_kind"] == "fail" and "BELOW" in dscr["payload"]["verdict"] and dscr["flag"]
    ltv = next(s for s in calc if s["payload"].get("label") == "LTV")
    assert ltv["payload"]["verdict_kind"] == "pass" and not ltv["flag"]
    fill = next(s for s in steps if s["stage"] == "template_fill")
    assert fill["payload"]["found"] == fill["payload"]["filled"] == 25 and len(fill["payload"]["fields"]) == 25
    srcs = {f["name"]: f["source"] for f in fill["payload"]["fields"]}
    assert any(v.startswith("calculate #") for v in srcs.values()) or any(srcs.values()), "a literal match names its source"


def test_scanned_pdf_step_says_no_readable_text_layer(tmp_path, monkeypatch):
    sent, buf = [], ws.Buffer()
    replay(tmp_path, monkeypatch, on=True, post=make_post(sent, buf))
    scan = [s for s in buf.since(0) if s["stage"] == "scan_limit"]
    assert len(scan) == 1 and "no readable text layer" in scan[0]["payload"]["message"].lower()
    assert "roof" in scan[0]["payload"]["file"] and "no readable text layer" in scan[0]["flag"]
    html = (ROOT / "display" / "crissa-work.html").read_text()
    assert "no readable text layer" in html.lower(), "the page says it plainly too"


# ---- off = nothing --------------------------------------------------------------------------------------------------------
def test_off_records_no_step_and_the_detail_hand_over_stays_empty(tmp_path, monkeypatch):
    sent = []
    replay(tmp_path, monkeypatch, on=False, post=make_post(sent))
    from crissa_bridge import calculate_call, local_docs, template_fill
    assert sent == [] and not ws.BUF.since(0)
    assert local_docs.LAST_DETAIL == {} and template_fill.LAST_DETAIL == {} and calculate_call.LAST_DETAIL == {}
    assert ws.enabled({}) is False and ws.enabled({"CRISSA_WORK_ON_SCREEN": "0"}) is False
    assert ws.enabled({"CRISSA_WORK_ON_SCREEN": "1"}) is True


def test_the_mode_needs_the_users_words_and_the_switch(tmp_path, monkeypatch):
    sent = []
    replay(tmp_path, monkeypatch, on=True, post=make_post(sent), asked="Review the deal package please.")
    assert sent == [], "no ask to see the work, no step"


def test_the_phrase_detector():
    from crissa_bridge import display_call
    for t in ("show your work", "Show me your work on the screen", "walk me through it on screen", "work on screen please",
              "Please show your work."):
        assert display_call.work_on_screen_heard(t), t
    for t in ("", "what is the weather", "I work on a screen all day long at the office", "show me the deal"):
        assert not display_call.work_on_screen_heard(t), t


def test_routes_answer_off_and_the_page_is_served_only_when_on():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'if head == "/work" and crissa_work_steps.enabled() and crissa_display.on():' in src
    assert src.count('return self._page("crissa-work.html"') == 1
    for head in ('if head == "/v1/work-steps":', 'if head == "/v1/work-step":'):
        block = src.split(head, 1)[1].split("return self._json(200", 1)[0]
        assert "work on screen is off here" in block and "404" in block and "crissa_work_steps.enabled()" in block


# ---- guest refused; loopback only -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("level,voice", [("guest", True), ("silent", False), ("bau", False), (None, False)])
def test_a_guest_never_gets_the_mode(tmp_path, monkeypatch, level, voice):
    sent = []
    res, _ = replay(tmp_path, monkeypatch, on=True, post=make_post(sent), level=level, voice=voice)
    assert sent == [], "no step for a guest, and the tools refused as before"
    assert any("works only for the person who is identified" in r for n, r in res if n != "display")


def test_a_refused_call_never_makes_a_step():
    assert ws.build_step("read_document", {}, "read_document works only for the person who is identified here; nothing was read.", {}) is None
    assert ws.build_step("calculate", {}, "calculate works only for the person who is identified here; nothing was calculated.", {}) is None


def test_loopback_only_by_the_existing_origin_check():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    for head in ('if head == "/v1/work-steps":', 'if head == "/v1/work-step":'):
        block = src.split(head, 1)[1].split("return self._json(200", 1)[0]
        assert block.index("connect_origin_ok(self.headers)") < block.index("crissa_work_steps.enabled()")
        assert "only this machine's pages may do that" in block
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "connect_origin_ok")
    ns: dict = {}
    exec(compile(ast.Module([fn], []), "x", "exec"), ns)
    ok = ns["connect_origin_ok"]
    assert ok({}) and ok({"Origin": "http://127.0.0.1:8223"}) and ok({"Origin": "http://localhost:1"})
    assert not ok({"Origin": "https://evil.example"}) and not ok({"Origin": "null"})
    # the bridge only ever posts to the player it already talks to, by the loopback address of DISPLAY_TOOL_URL
    from crissa_bridge import display_call
    assert display_call._work_base("http://127.0.0.1:8223/v1/display-tool") == "http://127.0.0.1:8223"


# ---- clearing -------------------------------------------------------------------------------------------------------------
def test_cleared_by_a_new_job_by_clear_and_the_conductor_clears_on_display_clear_and_session_clear():
    b = ws.Buffer()
    for i in range(3):
        b.add({"tool": "calculate", "stage": "calc", "title": "t%d" % i, "payload": {}})
    assert len(b) == 3
    b.new_job()
    assert len(b) == 0 and b.job == 1
    b.add({"tool": "x", "stage": "note", "title": "t", "payload": {}})
    assert b.add({"tool": "x", "stage": "note", "title": "t", "payload": {}}) == 2, "a new job restarts the numbering"
    b.clear()
    assert len(b) == 0 and not b.opened
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'if str((args or {}).get("what") or "").strip().lower() == "clear":\n        crissa_work_steps.clear()' in src
    assert "crissa_work_steps.clear()           # build 29 part P: the card is down" in src
    # the session clear is the bridge's own take_down: a display clear at the player
    bridge = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert "ok, res = display_call.take_down(DISPLAY_TOOL_URL)" in bridge


# ---- caps -----------------------------------------------------------------------------------------------------------------
def test_buffer_caps_hold():
    b = ws.Buffer()
    for i in range(ws.MAX_STEPS + 25):
        b.add({"tool": "calculate", "stage": "calc", "title": "t" * 500, "payload": {"x": "y" * 50000}})
    assert len(b) == ws.MAX_STEPS and b.dropped == 25
    s = b.since(0)[0]
    assert len(s["title"]) <= 160
    assert len(json.dumps(s["payload"]).encode()) <= ws.MAX_PAYLOAD_BYTES
    assert len(s["payload"]["x"]) <= ws.MAX_TEXT_CHARS
    p = ws.fit_payload({"files": [{"name": str(i)} for i in range(500)], "text": "z" * 100000, "other": "q" * 100000})
    assert len(p["files"]) <= ws.MAX_ITEMS
    assert len(json.dumps(p).encode()) <= ws.MAX_PAYLOAD_BYTES
    assert b.since(ws.MAX_STEPS - 1) == b.since(ws.MAX_STEPS - 1) and len(b.since(ws.MAX_STEPS - 1)) == 1


def test_the_buffer_never_writes_a_disk_or_sleeps():
    src = (ROOT / "lib" / "crissa_work_steps.py").read_text()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    body = code.split('"""', 2)[2]
    for bad in ("open(", "sleep(", "urllib", "socket", "subprocess", "write_text", "os.replace"):
        assert bad not in body, bad
    bridge = (ROOT / "modules" / "ear" / "crissa_bridge" / "display_call.py").read_text()
    wos = bridge.split("# WORK SEEN ON SCREEN", 1)[1].split("def run(calls", 1)[0]
    assert "sleep(" not in wos, "the bridge never waits for the page"


# ---- a failed send never fails a tool ---------------------------------------------------------------------------------------
def test_a_failed_send_never_fails_a_tool(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    ok, _ = replay(a, monkeypatch, on=False, post=make_post([]))

    def boom(url, body):
        if url.endswith("/v1/work-step"):
            raise ConnectionError("player is down")
        return make_post([])(url, body)
    bad, out = replay(b, monkeypatch, on=True, post=boom)
    assert bad == ok and len(list(out.glob("*.docx"))) == 1
    from crissa_bridge import display_call
    assert display_call._WOS["dead"] is True and display_call._WOS["sent"] == 0


def test_a_player_that_says_no_stops_the_sending_for_the_job(tmp_path, monkeypatch):
    seen = []

    def no(url, body):
        if url.endswith("/v1/work-step"):
            seen.append(1)
            return {"ok": False, "error": "off"}
        return make_post([])(url, body)
    replay(tmp_path, monkeypatch, on=True, post=no)
    assert len(seen) == 1, "one refusal, no more tries"


# ---- the step builder -----------------------------------------------------------------------------------------------------
def test_build_step_shapes():
    s = ws.build_step("calculate", {"action": "expr"}, "Result: 5 (exact: 5) | DSCR 1.199x is BELOW the 1.200x minimum by 0.001x",
                      {"ok": True, "action": "expr", "label": "DSCR", "headline": "5", "inputs": {"expression": "2+3"},
                       "formula": "f", "verdict": "DSCR 1.199x is BELOW the 1.200x minimum by 0.001x"}, 3)
    assert s["stage"] == "calc" and s["payload"]["verdict_kind"] == "fail" and s["flag"] and s["round"] == 3
    n = ws.build_step("fill_template", {"template_path": "/a/t.docx"}, "Nothing written: 2 of 3 placeholder(s) have no value",
                      {}, 1)
    assert n["stage"] == "note" and n["flag"]
    assert ws.build_step("display", {"what": "clear"}, "cleared: the sheet is down", None) is None
    assert ws.build_step("remember", {}, "ok", None) is None


def test_guess_sources_is_a_literal_match_only():
    earlier = [{"seq": 2, "stage": "doc", "source_ref": "memo.pdf p.1", "payload": {"text": "Price $9,600,000 total"}},
               {"seq": 5, "stage": "calc", "payload": {"result": "Result: 552,800 (exact: 552800)"}}]
    out = ws.guess_sources([{"name": "a", "value": "$9,600,000"}, {"name": "b", "value": "552,800"},
                            {"name": "c", "value": "Not stated"}, {"name": "d", "value": "unmatched"}], earlier)
    assert [f["source"] for f in out] == ["memo.pdf p.1", "calculate #5", "", ""]


# ---- the page -------------------------------------------------------------------------------------------------------------
PAGE = ROOT / "display" / "crissa-work.html"


def test_page_has_zero_outside_urls_and_fetches_only_its_own_player():
    h = PAGE.read_text()
    assert not re.findall(r"https?://", h), "no outside address of any kind"
    assert not re.search(r"""(?:src|href)\s*=\s*["'](?!#)""", h), "no outside file"
    assert not re.search(r"@import|url\(|WebSocket|XMLHttpRequest|EventSource|sendBeacon|import\(", h)
    fetches = re.findall(r"fetch\(([^,)]*)", h)
    assert fetches and all(f.strip().startswith('"/v1/work-steps') for f in fetches), fetches


def test_page_every_control_carries_a_hover_title():
    h = PAGE.read_text()
    for m in re.finditer(r"<(button|select)\b([^>]*)>", h):
        assert " title=" in " " + m.group(2), m.group(0)
    # controls made in script carry one too
    for js in re.findall(r"""<div class="(?:flag-card|step-row)[^"]*"[^>]*>""", h):
        assert "title=" in js
    for js in re.findall(r"""'<tr class="clickable[^;]*?>""", h):
        assert "title=" in js
    assert 'class="flag-card" data-jump' in h and 'title="Go to the step that raised this"' in h


def test_page_has_no_pronoun_words_in_any_text_a_person_sees():
    h = PAGE.read_text()
    body = re.sub(r"<style>.*?</style>", "", h, flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    assert not re.search(r"\b(her|hers|she|herself)\b", body, re.I)
    assert not re.search(r"\b(her|hers|she|herself)\b", ws.NO_TEXT_LAYER, re.I)


def test_page_defaults_partner_view_and_has_no_narration_control():
    h = PAGE.read_text()
    assert "let showAll = false;" in h and 'id="btnAll"' in h
    assert not re.search(r"narrat", h, re.I)
    for must in ("btnPlay", "btnPrev", "btnNext", "btnReset", "selDwell", "drawn-pointer", "stepList", "flagsAll"):
        assert must in h
    assert 'value="1500" selected' in h and 'value="3000"' in h and 'value="5000"' in h and 'value="0"' in h


def test_the_pointer_is_drawn_inside_the_page_and_no_desktop_control():
    h = PAGE.read_text()
    assert 'id="drawnPointer"' in h and "position:absolute" in h
    assert not re.search(r"xdotool|ydotool|moveTo\(|screenX|window\.open|resizeTo|moveBy", h)


# ---- fix round 12-13 ---------------------------------------------------------------------------------------------------------
def test_no_player_address_means_no_send_and_no_guessed_port():
    from crissa_bridge import display_call
    assert display_call._work_base("") == "" and display_call._work_base("not a url") == ""
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "display_call.py").read_text()
    assert "8223" not in src.split("# WORK SEEN ON SCREEN", 1)[1].split("def run(calls", 1)[0]
    display_call._WOS.update(armed=True, dead=False, new_job=True, round=1)
    called = []
    ok = display_call._work_emit({"name": "calculate"}, {}, "Result: 2", {"ok": True, "action": "expr", "headline": "2"},
                                 "", post=lambda u, b: called.append(u) or {"ok": True})
    display_call._WOS.update(armed=False)
    assert ok is False and called == []


def _display_call(post, armed, monkeypatch, tmp_path):
    from crissa_bridge import display_call
    _env(monkeypatch, tmp_path, armed)
    _asker()
    display_call.work_begin(ASK if armed else "hello")
    b = display_call.Calls()
    b.fold([{"index": 0, "id": "d", "function": {"name": "display", "arguments": json.dumps(
        {"what": "document", "title": "Wrap-up", "text": "line one\nline two"})}}])
    ran = display_call.run(b, "http://127.0.0.1:9/v1/display-tool", post=post)
    display_call.work_end()
    return ran[0]["result"]


def test_armed_wrap_up_does_not_put_up_the_card_and_the_brain_hears_the_same_line(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    shown_off, shown_on, sent, buf = [], [], [], ws.Buffer()
    r_off = _display_call(make_post([], None, shown_off), False, monkeypatch, a)
    r_on = _display_call(make_post(sent, buf, shown_on), True, monkeypatch, b)
    assert len(shown_off) == 1 and shown_off[0]["arguments"]["what"] == "document", "not armed: as before, the card is shown"
    assert shown_on == [], "armed: the window is not moved to the letter"
    assert r_on == r_off and r_on.startswith("shown")
    assert [s["stage"] for s in buf.since(0)] == ["display"], "/work shows the summary as a step"


def test_armed_wrap_up_falls_back_to_the_usual_card_when_the_step_cannot_be_sent(tmp_path, monkeypatch):
    shown = []
    base = make_post([], None, shown)
    r = _display_call(lambda u, b: (_ for _ in ()).throw(OSError("down")) if u.endswith("/v1/work-step") else base(u, b),
                      True, monkeypatch, tmp_path)
    assert len(shown) == 1, "no step went out, so the card is shown the usual way"
    assert r.startswith("shown")
