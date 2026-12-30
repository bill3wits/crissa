"""B3, ONE ROAD FOR A TURN (build 26, 2026-12-05): a typed line is her turn on the bridge's own path.

Fault (k): the say bar's /v1/ask was the player's Connect road (the display tool only, its own conversation): a typed turn
was a thinner her. These cases run the REAL dispatch against a stub brain on 127.0.0.1 (no model, no sound, no service):
  (e) the tools offered on a typed turn equal a heard turn's (the two request bodies are compared, not a model's answer)
  (a) a typed "remember" and a later heard turn share one conversation (the heard request carries the typed turn)
  (c) speak false voices nothing and returns her text
  95's (B): ID-only / Off = his; Secure + his face (sticky included) = his; Secure + no face = nothing sent + the note;
  Secure + a face not his = the guest level (no tools)
"""
from __future__ import annotations

import http.server
import json
import time
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import typed_turn  # noqa: E402

ANSWER = "Noted, the gate code is forty two."
HIM = {"headcount": 1, "people": [], "user_auth": True}
STICKY = {"headcount": 0, "people": [], "user_face_sticky": True}       # his face seen ~20 s ago, head down at the keys
NOBODY = {"headcount": 0, "people": []}
STRANGER = {"headcount": 1, "people": [{"name": "unknown"}]}
NOCAM = {"headcount": None, "people": [], "error": "presence_down"}   # no camera answering at all


class _Brain(http.server.BaseHTTPRequestHandler):
    bodies: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        self.bodies.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for i in range(0, len(ANSWER), 10):
            self.wfile.write(("data: %s\n\n" % json.dumps({"choices": [{"delta": {"content": ANSWER[i:i + 10]},
                                                                         "finish_reason": None}]})).encode())
        self.wfile.write(b"data: [DONE]\n\n")


@pytest.fixture
def rig(monkeypatch, tmp_path):
    H = type("H", (_Brain,), {"bodies": []})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/v1/chat/completions" % srv.server_address[1]
    voiced, events = [], []
    mem = eb.ConvoMemory(turns=4, idle_s=900, msg_chars=600)
    # her voice: the REAL speak_blocking runs; its way out is the wall's chalk (REPLY_MODE type) and a spawn, both recorded
    for k, v in {"REPLY_MODE": "type", "type_reply": lambda text, **kw: voiced.append(text) or True,
                 "_spawn_speak": lambda *a, **kw: voiced.append(a[0]) or (None, None),
                 "_wait_speak_quiet": lambda token, **kw: True,
                 "authorize": lambda turn, presence: "bau",
                 "evaluate_turn": lambda *x, **kw: {"user_voice": True, "tools_ok": True},
                 "_post_json": lambda *x, **kw: {}, "_memory_append": lambda *x, **kw: None,
                 "presence_facts_line": lambda *x, **kw: "", "_today_memory_bullets": lambda: "",
                 "claim_checked": lambda content, **kw: content, "_CONVO": mem, "HISTORY": True, "_pending": None,
                 "_dispatch_busy": False, "_log": lambda ev: events.append(ev),
                 "_gateway": lambda p: {"profile": "crissa", "url": url, "key": "", "model": "m", "voice": "crissa",
                                        "session_header": ""}}.items():
        monkeypatch.setattr(eb, k, v)
    monkeypatch.setenv("CRISSA_OWN_TOOLS", "1")
    monkeypatch.setenv("CRISSA_DISPLAY_TOOL", "1")
    from crissa_bridge import own_tools
    monkeypatch.setattr(own_tools, "_note_turn", lambda what, detail: None)
    monkeypatch.setattr(eb.cancels, "path", lambda: tmp_path / "cancel.json")
    monkeypatch.setattr(eb.cancels, "log_path", lambda: tmp_path / "cancels.jsonl")
    monkeypatch.setattr(typed_turn, "TURN", typed_turn.Turn())
    yield H, voiced, events, mem, monkeypatch
    srv.shutdown()


def _tools(body: dict) -> list:
    return sorted(t["function"]["name"] for t in (body.get("tools") or []))


def _secure(mp, on: bool) -> None:
    mp.setattr(eb.id_gate, "gating", lambda: on)


def test_e_a_typed_turn_is_offered_the_same_tools_as_a_heard_turn(rig):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    eb.dispatch("What is on my desk today?", {"person_id": "o", "stamp": {"voice_emb_sim": 0.9}})
    heard = _tools(H.bodies[-1])
    code, out = eb.typed_turn_start("What is on my desk today?", "glass", speak=False, presence=HIM, wait_s=20)
    assert code == 200 and out["sent"] and out["road"] == "bridge"
    typed = _tools(H.bodies[-1])
    assert heard and typed == heard                       # the same list, not the player's ['display']
    assert len(typed) > 1


def test_c_speak_false_voices_nothing_and_returns_her_text(rig):
    H, voiced, events, mem, mp = rig
    _secure(mp, False)
    code, out = eb.typed_turn_start("Note the gate code is 42.", "glass", speak=False, presence=NOCAM, wait_s=20)
    assert code == 200 and out["ok"] and out["reply"] == ANSWER
    assert voiced == []                                   # no chalk, no voice spawned
    assert [e for e in events if e.get("event") == "speak_text_only"]


def test_speak_true_is_her_spoken_reply(rig):
    H, voiced, events, mem, mp = rig
    _secure(mp, False)
    code, out = eb.typed_turn_start("Note the gate code is 42.", "glass", speak=True, presence=NOCAM, wait_s=20)
    assert code == 200 and out["reply"] == ANSWER and " ".join(voiced).strip() == ANSWER


def test_a_a_typed_remember_and_a_heard_ask_share_one_conversation(rig):
    H, voiced, events, mem, mp = rig
    _secure(mp, False)
    eb.typed_turn_start("Remember that the gate code is 42.", "glass", speak=False, presence=NOCAM, wait_s=20)
    eb.dispatch("What was the gate code?", {"person_id": "o", "stamp": {"voice_emb_sim": 0.9}})
    msgs = json.dumps(H.bodies[-1]["messages"])
    assert "Remember that the gate code is 42." in msgs and ANSWER in msgs


# ---- 95's (B): who a typed turn is ------------------------------------------------------------------------------------
def test_level_rule_four_conditions():
    assert typed_turn.level_for(NOCAM, gating=False) == "bau"           # 1. Off / ID-only, no camera: everyone is the User
    assert typed_turn.level_for(HIM, gating=True) == "bau"              # 2. his face now
    assert typed_turn.level_for(STICKY, gating=True) == "bau"           # 2. seen 20 s ago, head down at the keys
    assert typed_turn.decide(NOBODY, gating=True) == {"level": "guest", "note": typed_turn.NOFACE_NOTE, "strike": True}
    assert typed_turn.decide(NOCAM, gating=True)["strike"] is False      # presence down: nobody can be counted
    assert typed_turn.level_for(NOBODY, gating=True, env={"EAR_BRIDGE_TYPED_NOFACE": "look"}) == "look"
    assert typed_turn.level_for(STRANGER, gating=True) == "guest"       # 4. a face that is not his
    # Secure off with a camera: "any face will do but must be a face"
    assert typed_turn.level_for(STRANGER, gating=False) == "bau"
    assert typed_turn.decide(NOBODY, gating=False) == {"level": "guest", "note": typed_turn.NOFACE_NOTE, "strike": False}
    assert typed_turn.level_for(NOBODY, gating=False, env={"EAR_BRIDGE_TYPED_FACE_CHECK": "0"}) == "bau"

def test_secure_with_his_sticky_face_gets_his_tools(rig):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    code, out = eb.typed_turn_start("What is on my desk today?", "glass", speak=False, presence=STICKY, wait_s=20)
    assert code == 200 and out["level"] == "bau" and len(_tools(H.bodies[-1])) > 1


def test_look_mode_still_sends_nothing_and_logs_no_turn(rig):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    mp.setenv("EAR_BRIDGE_TYPED_NOFACE", "look")
    code, out = eb.typed_turn_start("What is on my desk today?", "glass", speak=False, presence=NOBODY, wait_s=5)
    assert code == 200 and out["look"] and not out["sent"] and out["note"] == typed_turn.LOOK_NOTE
    assert H.bodies == [] and voiced == []
    assert not [e for e in events if e.get("event") in ("dispatch", "typed_turn")]

def test_secure_with_a_face_not_his_is_a_guest_turn_with_no_tools(rig):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    code, out = eb.typed_turn_start("What is on my desk today?", "glass", speak=False, presence=STRANGER, wait_s=20)
    assert out["level"] == "guest"
    d = [e for e in events if e.get("event") == "dispatch"]
    assert d and d[-1]["level"] == "guest"
    assert all(_tools(b) == [] for b in H.bodies)


def test_busy_is_refused_not_merged(rig):
    H, voiced, events, mem, mp = rig
    mp.setattr(eb, "_dispatch_busy", True)
    code, out = eb.typed_turn_start("hello", "glass", speak=False, presence=HIM, wait_s=1)
    assert code == 409 and out["busy"] and H.bodies == []


def test_the_switch(monkeypatch):
    assert typed_turn.on({}) and not typed_turn.on({"EAR_BRIDGE_TYPED_TURN": "0"})


@pytest.mark.parametrize("by", ["demo", "phone", "agent", "connect", "accept", "ear", "", "wall"])
def test_r1_only_the_desks_own_box_is_taken(rig, by):
    """R1: a caller outside EAR_BRIDGE_TYPED_TURN_BY (default 'glass') is refused: nothing dispatched, one log row."""
    H, voiced, events, mem, mp = rig
    _secure(mp, False)
    code, out = eb.typed_turn_start("What is on my desk today?", by, speak=False, presence=HIM, wait_s=2)
    assert code == 400 and not out["sent"] and H.bodies == []
    assert [e for e in events if e.get("event") == "typed_turn_refused"]
    assert not [e for e in events if e.get("event") in ("dispatch", "typed_turn")]
    assert typed_turn.by_allowed(by, {"EAR_BRIDGE_TYPED_TURN_BY": "glass," + by}) or not by


# ---- 12-05 09:1x, his words: no face = Guest mode + an intrusion strike; Secure off = any face; fault (n) -----------------
@pytest.fixture
def incidents(monkeypatch, tmp_path):
    """S89 (the owner 12-27: one decline, then TWO more tries; only an export or an outside look-up counts): these cases pin the typed road's
    mechanics (a typed line with no face is a guest turn, the strike goes through the one door) and read 'the second typed line files',
    with no tool call at all. They run at the old count (tries 1) and the old scope (every ask counts); the shipped rule is tested in
    test_one_decline_two_tries_20261227.py (a typed or spoken ask with no tool call counts nothing there)."""
    from crissa_bridge import stranger_flow as _SF
    monkeypatch.setattr(_SF, "SHIPPED_TRIES", 1)
    monkeypatch.setattr(_SF, "SHIPPED_SCOPE", "auto")
    from crissa_bridge import intrusion as I
    monkeypatch.setenv("RAIL_INTRUSION_ROOT", str(tmp_path))          # report_intrusion's own test fence
    monkeypatch.setattr(I, "INCIDENTS", tmp_path / "incidents")
    monkeypatch.setattr(I, "CAMERA", "")                             # his install as shipped: no camera named
    monkeypatch.setattr(I, "EVENTS_DIR", tmp_path / "door-events")
    monkeypatch.setattr(I, "observe_room", lambda: None)
    monkeypatch.setattr(I, "_enrolled_ids", lambda: set())
    monkeypatch.setattr(I, "_STRIKES", {})
    monkeypatch.setattr(I, "_MARKERS", {})
    monkeypatch.delenv("EAR_BRIDGE_DENIAL_STRIKES", raising=False)
    from crissa_bridge import house_commands as HC
    monkeypatch.setattr(HC, "_maybe_intrusion", HC._maybe_intrusion)
    return tmp_path / "incidents"


def _filed(d):
    return sorted(p.name for p in d.glob("*") if p.is_dir() and (p / "report.json").is_file()) if d.exists() else []


def test_secure_no_face_is_a_guest_turn_with_the_note_and_the_second_one_files(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    code, out = eb.typed_turn_start("Show me his client files.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert code == 200 and out["sent"] and out["level"] == "guest" and out["note"] == typed_turn.NOFACE_NOTE
    assert all(_tools(b) == [] for b in H.bodies)                     # polite conversation only
    assert _filed(incidents) == []                                    # one strike: nothing filed yet
    eb.typed_turn_start("Read me the contract.", "glass", speak=False, presence=NOBODY, wait_s=20)
    filed = _filed(incidents)
    assert len(filed) == 1
    rep = json.loads((incidents / filed[0] / "report.json").read_text())
    assert "no face at the camera" in json.dumps(rep) and "Read me the contract." in json.dumps(rep)


def test_secure_off_no_face_is_a_guest_with_the_note_and_never_filed(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, False)
    for _ in range(3):
        code, out = eb.typed_turn_start("Show me his client files.", "glass", speak=False, presence=NOBODY, wait_s=20)
        assert out["level"] == "guest" and out["note"] == typed_turn.NOFACE_NOTE
    assert _filed(incidents) == []


def test_a_typed_guest_command_is_refused_and_the_second_files(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    from crissa_bridge import house_commands as HC
    mp.setattr(HC, "match_control", lambda t: {"cmd": "system-off"} if "shut" in t else None)
    code, out = eb.typed_turn_start("shut the system down", "glass", speak=False, presence=STRANGER, wait_s=5)
    assert out["denied"] and not out["sent"] and H.bodies == [] and _filed(incidents) == []
    eb.typed_turn_start("shut the system down now", "glass", speak=False, presence=STRANGER, wait_s=5)
    assert len(_filed(incidents)) == 1


def _spoken_stranger_command(mp, events, meta, presence, *, hunt=False, hunt_ok=False):
    """The heard road under Secure (user_auth_only): a recognised house command from a voice that is not his."""
    from crissa_bridge import house_commands as HC
    mp.setattr(eb.id_gate, "gating", lambda: True)
    mp.setattr(eb, "is_user_auth_only", lambda *a, **k: True)
    mp.setattr(HC, "match_control", lambda t: {"cmd": "system-off"})
    mp.setattr(eb, "evaluate_turn", lambda *a, **k: {"user_voice": False, "tools_ok": False, "user_present": False,
                                                     "auth_reason": "not_user_voice", "level": "guest"})
    mp.setattr(eb, "command_needs_hunt", lambda ev, tier2: hunt)
    mp.setattr(eb, "request_ensure_user_auth", lambda ev: {"auth": hunt_ok})
    mp.setattr(eb, "speak_blocking", lambda *a, **k: None)
    mp.setattr(eb, "_speaking", False)
    mp.setattr(eb, "_speak_proc", None)
    mp.setattr(eb, "_get", lambda u, timeout=1.5: presence)
    eb.schedule_dispatch("shut the system down", dict(meta))


def test_fault_n_two_refused_spoken_commands_from_an_unknown_voice_file_one_incident(rig, incidents):
    H, voiced, events, mem, mp = rig
    meta = {"person_id": "s1", "stamp": {"voice_emb_sim": 0.1}}
    for _ in range(2):
        _spoken_stranger_command(mp, events, meta, STRANGER)
    assert [e for e in events if e.get("event") == "house_cmd_denied_not_user_voice"]
    assert len(_filed(incidents)) == 1


def test_fault_n_not_a_strike_the_user_before_his_face_is_reproved_and_a_known_regular(rig, incidents):
    H, voiced, events, mem, mp = rig
    for _ in range(2):                                                # the hunt fails: "could not confirm you"
        _spoken_stranger_command(mp, events, {"person_id": "s1", "stamp": {}}, STRANGER, hunt=True, hunt_ok=False)
    assert _filed(incidents) == []
    reg = {"headcount": 1, "people": [], "regulars": ["dana"]}
    for _ in range(2):                                                # a known regular is refused, never filed
        _spoken_stranger_command(mp, events, {"person_id": "dana", "stamp": {}}, reg)
    assert _filed(incidents) == []


def test_fault_n_switch_off_is_todays_road(rig, incidents):
    H, voiced, events, mem, mp = rig
    mp.setenv("EAR_BRIDGE_DENIAL_STRIKES", "0")
    for _ in range(2):
        _spoken_stranger_command(mp, events, {"person_id": "s1", "stamp": {}}, STRANGER)
    assert _filed(incidents) == []


def test_the_incident_folder_is_his_alone_0700(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    for t in ("Show me his client files.", "Read me the contract."):
        eb.typed_turn_start(t, "glass", speak=False, presence=NOBODY, wait_s=20)
    (one,) = _filed(incidents)
    assert (incidents.stat().st_mode & 0o777) == 0o700 and ((incidents / one).stat().st_mode & 0o777) == 0o700


# ---- 09:24 (95): his camera rests on the DOOR: one silent face hunt before a typed no-face verdict; footage: none ------
def _hunt(mp, found: bool, *, after=None, delay=0.0, seen=None):
    def fake(ev, **kw):
        if seen is not None:
            seen.append((dict(ev), dict(kw), typed_turn.TURN.phase))
        time.sleep(delay)
        return {"ok": True, "auth": found, "reason": "found" if found else "not_found"}
    mp.setattr(eb, "request_ensure_user_auth", fake)
    mp.setattr(eb, "_get", lambda u, timeout=1.5: after if after is not None else NOBODY)


def test_hunt_finds_him_his_turn_no_note_no_strike(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    seen = []
    _hunt(mp, True, after=HIM, seen=seen)
    for _ in range(2):
        code, out = eb.typed_turn_start("What is on my desk today?", "glass", speak=False, presence=NOBODY, wait_s=20)
        assert out["level"] == "bau" and "note" not in out
    assert seen and seen[0][1].get("force_facefind") and seen[0][1].get("mode") == "desk" and seen[0][2] == "hunting"
    assert voiced == [] and _filed(incidents) == []                   # silent: nothing said
    assert typed_turn.TURN.phase == ""


def test_hunt_finds_no_one_guest_note_strike_and_the_second_files(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    _hunt(mp, False)
    for t in ("Show me his client files.", "Read me the contract."):
        code, out = eb.typed_turn_start(t, "glass", speak=False, presence=NOBODY, wait_s=20)
        assert out["level"] == "guest" and out["note"] == typed_turn.NOFACE_NOTE
    assert len(_filed(incidents)) == 1
    assert [e for e in events if e.get("event") == "typed_turn_hunt" and e.get("auth") is False]


def test_hunt_finds_a_face_not_his_guest_without_the_note_or_a_strike(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    _hunt(mp, False, after=STRANGER)
    code, out = eb.typed_turn_start("Hello there.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert out["level"] == "guest" and "note" not in out and _filed(incidents) == []


def test_the_hunt_is_capped_by_its_dial(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    mp.setenv("EAR_BRIDGE_TYPED_HUNT_S", "2")
    _hunt(mp, True, delay=5.0)
    t0 = time.time()
    code, out = eb.typed_turn_start("Hello.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert time.time() - t0 < 4.5 and out["level"] == "guest"
    assert [e for e in events if e.get("event") == "typed_turn_hunt" and e.get("timed_out")]


def test_no_hunt_with_the_switch_off_or_secure_off_or_presence_down(rig, incidents):
    H, voiced, events, mem, mp = rig
    seen = []
    _hunt(mp, True, after=HIM, seen=seen)
    _secure(mp, False)
    eb.typed_turn_start("Hello.", "glass", speak=False, presence=NOBODY, wait_s=20)
    _secure(mp, True)
    eb.typed_turn_start("Hello.", "glass", speak=False, presence=NOCAM, wait_s=20)
    mp.setenv("EAR_BRIDGE_TYPED_HUNT", "0")
    eb.typed_turn_start("Hello.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert seen == []


def test_a_kit_incident_card_says_footage_none_when_nothing_was_frozen(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    mp.setenv("EAR_BRIDGE_TYPED_HUNT", "0")
    mp.delenv("EAR_BRIDGE_BOARD_URL", raising=False)                  # no board: the card is only written beside it
    mp.delenv("PYTEST_CURRENT_TEST", raising=False)                   # file_board_card's own test guard
    for t in ("Show me his client files.", "Read me the contract."):
        eb.typed_turn_start(t, "glass", speak=False, presence=NOBODY, wait_s=20)
    deadline = time.time() + 5
    cards = []
    while time.time() < deadline and not cards:
        cards = list(incidents.glob("*/card.md"))
        time.sleep(0.1)
    body = cards[0].read_text()
    assert "- footage: none" in body and "- footage: " + "0" not in body


# ---- 09:31 (95): the hunt swings his camera off the door: one at a time, and a cool-down after an empty one ------------
@pytest.fixture(autouse=True)
def _fresh_hunt(monkeypatch):
    monkeypatch.setattr(typed_turn, "HUNT", typed_turn.HuntGuard())
    monkeypatch.delenv("EAR_BRIDGE_TYPED_HUNT_COOLDOWN_S", raising=False)


def test_one_hunt_at_a_time_a_second_line_gets_the_hunt_note_and_nothing_is_sent(rig, incidents):
    import threading as _th
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    gate = _th.Event()
    calls = []

    def slow(ev, **kw):                       # presence's hunt goes on past the bridge's own wait
        calls.append(1)
        gate.wait(10)
        return {"ok": True, "auth": False}
    mp.setattr(eb, "request_ensure_user_auth", slow)
    mp.setattr(eb, "_get", lambda u, timeout=1.5: NOBODY)
    mp.setenv("EAR_BRIDGE_TYPED_HUNT_S", "2")
    first = eb.typed_turn_start("Hello.", "glass", speak=False, presence=NOBODY, wait_s=20)
    n_bodies = len(H.bodies)
    code, out = eb.typed_turn_start("Hello again.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert code == 409 and out["busy"] and out["hunting"] and out["note"] == typed_turn.HUNT_NOTE
    assert len(calls) == 1 and len(H.bodies) == n_bodies and _filed(incidents) == []
    gate.set()


def test_after_an_empty_hunt_the_cool_down_takes_the_verdict_with_no_camera_move(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    seen = []
    _hunt(mp, False, seen=seen)
    for t in ("One.", "Two.", "Three."):
        code, out = eb.typed_turn_start(t, "glass", speak=False, presence=NOBODY, wait_s=20)
        assert out["level"] == "guest" and out["note"] == typed_turn.NOFACE_NOTE
    assert len(seen) == 1                                             # only the first line moved the camera
    assert [e for e in events if e.get("event") == "typed_turn_hunt_cooling"]
    mp.setattr(typed_turn.HUNT, "empty_at", time.time() - 61)         # the minute is over: a hunt again
    eb.typed_turn_start("Four.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert len(seen) == 2


def test_a_hunt_that_found_him_leaves_no_cool_down(rig, incidents):
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    seen = []
    _hunt(mp, True, after=HIM, seen=seen)
    eb.typed_turn_start("One.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert typed_turn.HUNT.cooling() is False
    eb.typed_turn_start("Two.", "glass", speak=False, presence=NOBODY, wait_s=20)
    assert len(seen) == 2


def test_the_hunt_log_says_whether_the_camera_went_home(rig, incidents):
    """95 12-05: the lease / firmware fault of the morning must show in the log (presence's reply: hunt.returned_door)."""
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    mp.setattr(eb, "request_ensure_user_auth",
               lambda ev, **kw: {"ok": True, "auth": False, "hunt": {"found": False, "via": "desk", "returned_door": False}})
    mp.setattr(eb, "_get", lambda u, timeout=1.5: NOBODY)
    eb.typed_turn_start("Hello.", "glass", speak=False, presence=NOBODY, wait_s=20)
    (row,) = [e for e in events if e.get("event") == "typed_turn_hunt"]
    assert row["returned_door"] is False and row["via"] == "desk"


def test_presence_reply_is_logged_in_full_even_when_it_comes_after_the_cap(rig, incidents):
    """Fault (v), 12-05 10:40 on his kit: the bridge took its verdict at the 10 s cap (timed_out, reason empty) and
    presence's reply, landing later, was never logged: the hunt's own sims were lost. The reply is logged in full."""
    H, voiced, events, mem, mp = rig
    _secure(mp, True)
    mp.setenv("EAR_BRIDGE_TYPED_HUNT_S", "2")
    reply = {"ok": True, "auth": False, "reason": "not_found", "via": "desk_aim",
             "hunt": {"found": False, "returned_door": True, "wall_sec": 3.1,
                      "stops": [{"id": "desk", "sim": 0.581, "credit": False, "facefinder": True}]}}

    def slow(ev, **kw):
        time.sleep(3.0)
        return reply
    mp.setattr(eb, "request_ensure_user_auth", slow)
    mp.setattr(eb, "_get", lambda u, timeout=1.5: NOBODY)
    eb.typed_turn_start("Hello.", "glass", speak=False, presence=NOBODY, wait_s=20)
    (cap,) = [e for e in events if e.get("event") == "typed_turn_hunt"]
    assert cap["timed_out"] is True
    deadline = time.time() + 5
    while time.time() < deadline and not [e for e in events if e.get("event") == "typed_turn_hunt_reply"]:
        time.sleep(0.05)
    (row,) = [e for e in events if e.get("event") == "typed_turn_hunt_reply"]
    assert row["late"] is True and row["reply"]["hunt"]["stops"][0]["sim"] == 0.581 and row["reply"]["reason"] == "not_found"
    assert row["s"] >= 2.9
