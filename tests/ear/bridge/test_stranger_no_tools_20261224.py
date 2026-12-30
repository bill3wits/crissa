"""A PERSON WHO IS NOT RECOGNISED: POLITE TALK, NO TOOLS (build 31, the User 2026-12-24: "Stranger gets polite talk but no
tools"; "default mode would have camera even laptops have camera ... we collect at init. Same with voice").

THE RECORD TEST'S TURN (2.0.0, 09:05:48, Security ID-only, no camera, no voice print): "search the web for the Cape Penrose
Lighthouse and tell me what you find" was sent with the line "ask them plainly to look at the camera ... and do not act" AND
the public tools in the same request; the answer was "I'll need you at the camera for a moment". These cases build that
request again (the real crissa_reply against a stand-in brain: no model, network, camera or sound):

  CRISSA_STRANGER_NO_TOOLS=1  the request carries no tool at all, the note says the person is not recognised, to talk
                              politely, that no tools are available this turn, and how the User is recognised ON THIS
                              COMPUTER (the face only where one was saved and a camera answers; the voice only where one
                              was saved); an ask to read is answered by one plain line, nothing is fetched
  =0 (the code's default)     today's request, byte for byte (the kill switch)
  the recognised User's turn  the same request with the switch on and off
  Security On and Off         untouched

FINDING (CRISSA_LABEL_AFTER_NAME, report-only): a request said in one breath with the name has no voice label today, because
the ear's row carries the name and the bridge's turn does not. The last three cases pin today, the report row and the fix.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import crissa_home  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import house_commands, id_gate, user_mode  # noqa: E402

UID = "sam"
RECORD_ASK = "search the web for the Cape Penrose Lighthouse and tell me what you find"
READ_ASK = "Could you read from Genesis?"
NOCAM = {"headcount": None, "people": [], "error": "presence_down"}          # the record test's presence, every turn
EMPTY_DESK = {"headcount": 0, "people": [], "face": {"source": "idle", "n_faces": 0, "fixed": True}}   # a camera, nobody
TOOLS_ALL = [{"type": "function", "function": {"name": n, "description": "Does %s." % n}}
             for n in ("display", "web_read", "web_search", "recall", "read_document")]
VEC = [0.1] * 16


def _face(age=0.4, name=UID, sim=0.74):
    return {"headcount": 1, "people": [],
            "face": {"locked": name, "faces": [{"name": name, "sim": sim}], "n_faces": 1, "source": "visor", "age_s": age}}


@pytest.fixture()
def box(tmp_path, monkeypatch):
    """A kit's state home in tmp_path. box(mode, face=, voice=) saves the Security choice and what Setup saved."""
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    monkeypatch.setattr(crissa_home, "HOME", tmp_path)
    monkeypatch.setattr("crissa_bridge.home.HOME", tmp_path)
    monkeypatch.setattr(id_gate, "EAR", tmp_path / "ear")
    monkeypatch.setenv("HOUSE_USER_ID", UID)
    monkeypatch.setenv("CRISSA_IDENTITY", str(tmp_path / "identity"))
    for k in ("CRISSA_SECURITY_DEFAULT_IDONLY", "CRISSA_NO_CAMERA", "EAR_BRIDGE_READ_SOURCE_NO_GRANT", "EAR_BRIDGE_DEBUG_DUMP",
              "CRISSA_STRANGER_NO_TOOLS", "CRISSA_LABEL_AFTER_NAME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")            # the shipped values of 2.0.0
    monkeypatch.setenv("EAR_BRIDGE_PROMPT_CLEAN", "1")
    monkeypatch.setenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", "1")
    monkeypatch.setenv("EAR_BRIDGE_READ_SOURCE", "1")
    monkeypatch.setattr(id_gate, "ACT_FACE_WAIT_S", 0.0)
    (tmp_path / "ear").mkdir(exist_ok=True)

    def set_(mode="id_only", face=False, voice=False):
        (tmp_path / "security.json").write_text(json.dumps({"mode": mode}))
        crissa_home._SEC_CACHE.clear()
        person = tmp_path / "identity" / "people" / UID
        (person / "voice").mkdir(parents=True, exist_ok=True)
        (person / "person.json").write_text(json.dumps({"id": UID, "role": "user"}))
        for f in (person / "voice").glob("*.json"):
            f.unlink()
        if voice:
            (person / "voice" / "v1.json").write_text(json.dumps({"encoding": VEC}))
        (tmp_path / "enroll.json").write_text(json.dumps({"owner": UID, "faces": [VEC] if face else []}))
        user_mode._PRINTS.update(at=None)
        user_mode._STORE_USER.clear()
        id_gate.grace_end("test")
        id_gate.turn_text("")
        return tmp_path
    return set_


def _rig(monkeypatch):
    asks: list[dict] = []
    logs: list[dict] = []

    def brain(url, payload, **kw):
        asks.append(json.loads(json.dumps(payload)))
        out = "The Cape Penrose Lighthouse is a lighthouse."
        if kw.get("on_delta"):
            kw["on_delta"](out)
        return out
    monkeypatch.setattr(eb, "_stream_chat_text_raw", brain)
    monkeypatch.setattr(eb, "_log", logs.append)
    monkeypatch.setattr(eb, "_get", lambda url, timeout=1.0: {})
    monkeypatch.setitem(eb._TURN_FLAGS, "resume", False)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: TOOLS_ALL)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "",
                                                   "model": "m", "voice": "crissa", "session_header": ""})
    return asks, logs


def _names(ask: dict) -> list:
    return sorted(t["function"]["name"] for t in ask.get("tools") or [])


def _sys(ask: dict) -> str:
    return str(ask["messages"][0]["content"])


# ---- the record test's turn ------------------------------------------------------------------------------------------

def test_the_record_turn_carries_no_tool_and_names_no_camera(box, monkeypatch):
    """RED on 2.0.0: the request carried web_read + web_search beside 'look at the camera ... do not act'."""
    box("id_only")                                                       # no camera, nothing saved: the record install
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    asks, logs = _rig(monkeypatch)
    eb.crissa_reply(RECORD_ASK, person_id=None, presence=NOCAM, level="bau", user_voice=False)
    assert len(asks) == 1
    assert "tools" not in asks[0] and asks[0].get("tool_choice") == "none"
    s = _sys(asks[0])
    assert s.startswith(id_gate.STRANGER_NOTE)
    assert "is not recognised as the User" in s and "politely" in s and "No tools are available this turn" in s
    assert "look at the camera" not in s and "face at the camera" not in s and "face needs to be at the camera" not in s
    assert id_gate.HOW_NOTHING in s and id_gate.NO_CAMERA_FACT in s
    assert " Your tools:" not in s and "web_search" not in s             # no tools paragraph for tools that are not there
    assert eb.display_call.NO_SCREEN_LINE not in s and eb.display_call.SCREEN_HABIT_LINE not in s   # the old 'face ... at the camera to show it'
    assert not any(e.get("event") == "public_only_tools" for e in logs)
    row = next(e for e in logs if e.get("event") == "stranger_no_tools")
    assert row["camera"] is False and row["ways"] == [] and row["level"] == "bau"


def test_the_kill_switch_is_todays_request(box, monkeypatch):
    box("id_only")
    asks, logs = _rig(monkeypatch)                                       # the switch unset: the code's default is today
    eb.crissa_reply(RECORD_ASK, person_id=None, presence=NOCAM, level="bau", user_voice=False)
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "0")
    eb.crissa_reply(RECORD_ASK, person_id=None, presence=NOCAM, level="bau", user_voice=False)
    assert asks[0] == asks[1]
    assert _names(asks[0]) == ["web_read", "web_search"] and "tool_choice" not in asks[0]
    assert "look at the camera for a moment and say it again" in _sys(asks[0])
    assert not any(e.get("event") == "stranger_no_tools" for e in logs)


def test_the_recognised_users_turn_is_unchanged(box, monkeypatch):
    box("id_only", face=True, voice=True)
    asks, logs = _rig(monkeypatch)
    monkeypatch.setattr(eb, "_get", lambda url, timeout=1.0: _face())
    for v in ("0", "1"):
        monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", v)
        eb.crissa_reply(RECORD_ASK, person_id=UID, presence=_face(), level="bau", user_voice=True)
    assert asks[0] == asks[1]
    assert _names(asks[1]) == sorted(t["function"]["name"] for t in TOOLS_ALL)
    assert "the User's face is at the camera now" in _sys(asks[1])
    assert not any(e.get("event") == "stranger_no_tools" for e in logs)


@pytest.mark.parametrize("mode", ["on", "off"])
def test_security_on_and_off_are_untouched(box, monkeypatch, mode):
    box(mode)
    asks, _ = _rig(monkeypatch)
    for v in ("0", "1"):
        monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", v)
        eb.crissa_reply(RECORD_ASK, person_id=None, presence=NOCAM, level="bau", user_voice=False)
    assert asks[0] == asks[1] and _names(asks[1]) == ["web_read", "web_search"]


# ---- who is on that road ---------------------------------------------------------------------------------------------

def test_who_is_a_stranger(box, monkeypatch):
    box("id_only")
    assert id_gate.stranger_turn("bau", False) is False                  # the switch unset: nobody
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    assert id_gate.stranger_turn("bau", False) is True and id_gate.stranger_turn("allow", False) is True
    assert id_gate.stranger_turn("guest", False) is True                 # a typed line with nobody at the camera
    assert id_gate.stranger_turn("bau", True) is False                   # recognised: the face, its grace, or the voice
    for lv in ("silent", "deny", "soft", "legacy", ""):
        assert id_gate.stranger_turn(lv, False) is False
    box("on")
    assert id_gate.stranger_turn("guest", False) is False and id_gate.stranger_turn("bau", False) is False
    box("off")
    assert id_gate.stranger_turn("guest", False) is False and id_gate.stranger_turn("bau", False) is False


def test_recognition_itself_is_not_changed(box, monkeypatch):
    """The rule reads the verdict the bridge already has; it adds no bar. The face alone is the User (no voice asked), the
    voice label alone is the User (no face asked), with the switch on as with it off."""
    home = box("id_only", face=True, voice=True)
    now = time.time()
    said = "what is on my list today"
    (home / "ear" / "speaker-labels.jsonl").write_text(
        json.dumps({"ts": now - 1, "text": said, "who": UID, "via": "voice", "sim": 0.58, "at": now}) + "\n")
    for v in ("0", "1"):
        monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", v)
        id_gate.grace_end("test")
        id_gate.turn_text("")
        assert id_gate.owner_verdict(_face(), {})["tools_ok"] is True            # his face, no voice label at all
        id_gate.grace_end("test")
        id_gate.turn_text(said)
        ev = id_gate.owner_verdict(EMPTY_DESK, {})                               # the camera away, his voice named
        assert ev["tools_ok"] is True and ev["auth_reason"] == "id_only_voice"
        id_gate.turn_text("something nobody labelled")
        assert id_gate.owner_verdict(EMPTY_DESK, {})["tools_ok"] is False


# ---- the note says how the User is recognised on THIS computer ----------------------------------------------------------

@pytest.mark.parametrize("face,voice,presence,want,camera_word", [
    (True, True, EMPTY_DESK, "HOW_FACE_OR_VOICE", True),
    (True, False, EMPTY_DESK, "HOW_FACE", True),
    (False, True, EMPTY_DESK, "HOW_VOICE", False),
    (False, False, EMPTY_DESK, "HOW_NOTHING", False),
    (True, True, NOCAM, "HOW_VOICE", False),             # a face was saved, no camera answers now: the voice is the way
    (False, True, NOCAM, "HOW_VOICE", False),            # Setup with no camera: "Crissa knows you by your voice"
    (True, False, NOCAM, "HOW_NOTHING", False),
])
def test_the_note_is_built_from_this_computers_facts(box, monkeypatch, face, voice, presence, want, camera_word):
    box("id_only", face=face, voice=voice)
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    note = id_gate.stranger_note(id_gate.camera_answers(presence))
    assert note.startswith(id_gate.STRANGER_NOTE) and note.endswith("\n")
    assert getattr(id_gate, want) in note
    assert ("at the camera" in note) is camera_word
    assert (id_gate.NO_CAMERA_FACT in note) is (presence is NOCAM)
    assert "look at the camera" not in note
    for other in ("HOW_FACE_OR_VOICE", "HOW_FACE", "HOW_VOICE", "HOW_NOTHING"):
        if other != want:
            assert getattr(id_gate, other) not in note


def test_no_camera_by_the_launchers_flag_and_by_presences_own_word(box, monkeypatch):
    box("id_only", face=True, voice=True)
    assert id_gate.camera_answers(EMPTY_DESK) is True and id_gate.camera_answers(NOCAM) is False
    assert id_gate.camera_answers({}) is False and id_gate.camera_answers(None) is False
    none = dict(EMPTY_DESK, visit_lamp_info={"secure_offer": {"ok": False, "kind": "none", "camera": "none"}})
    assert id_gate.camera_answers(none) is False
    monkeypatch.setenv("CRISSA_NO_CAMERA", "1")
    assert id_gate.camera_answers(EMPTY_DESK) is False


def test_the_voice_is_named_only_while_it_can_recognise(box, monkeypatch):
    box("id_only", face=True, voice=True)
    assert id_gate.recognised_by(True) == ["face", "voice"]
    monkeypatch.setattr(id_gate, "VOICE_FALLBACK", False)                # CRISSA_ACT_VOICE_FALLBACK=0: face only
    assert id_gate.recognised_by(True) == ["face"] and id_gate.recognised_by(False) == []


def test_round_17s_own_line_is_not_touched(box, monkeypatch):
    box("id_only", face=True, voice=True)
    was = (id_gate.reply_line(True), id_gate.reply_line(False))
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    assert (id_gate.reply_line(True), id_gate.reply_line(False)) == was
    box("off")
    assert "Security is Off" in id_gate.reply_line(False)
    box("on")
    assert id_gate.reply_line(False) == ""


def test_the_bridges_own_go_on_keeps_todays_request(box, monkeypatch):
    """Nobody spoke on a resume ("Go on." is the bridge's), so no voice can be named for it: it is not a stranger's turn."""
    box("id_only", face=False, voice=True)
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    asks, logs = _rig(monkeypatch)
    monkeypatch.setitem(eb._TURN_FLAGS, "resume", True)
    eb.crissa_reply("Go on.", person_id=None, presence=NOCAM, level="bau", user_voice=False)
    assert _names(asks[0]) == ["web_read", "web_search"] and id_gate.STRANGER_NOTE not in _sys(asks[0])
    assert not any(e.get("event") == "stranger_no_tools" for e in logs)


# ---- an ask to read: one plain line, nothing fetched ---------------------------------------------------------------------

def _read_turn(presence, level="bau"):
    rm: dict = {}
    out = eb.crissa_reply(READ_ASK, person_id=None, presence=presence, level=level, user_voice=False,
                        system_note=eb.READ_ASK_NOTE + eb.READ_SCRIPTURE_NOTE, reply_meta=rm)
    return out, rm


def test_a_reading_ask_from_a_stranger_fetches_nothing_and_says_the_line(box, monkeypatch):
    box("id_only", face=False, voice=True)
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    asks, logs = _rig(monkeypatch)
    monkeypatch.setattr(eb.reading_source, "resolve", lambda *a, **k: pytest.fail("nothing is fetched for a stranger"))
    out, rm = _read_turn(NOCAM)
    assert asks == [] and out == id_gate.LINE_VOICE and "camera" not in out
    assert rm.get("read_no_grant") == "see"
    row = next(e for e in logs if e.get("event") == "read_no_grant")
    assert row["road"] == "see" and row.get("stranger") is True


def test_the_reading_ask_with_the_switch_off_is_todays_fetch(box, monkeypatch):
    box("id_only", face=False, voice=True)
    asks, logs = _rig(monkeypatch)
    out, _ = _read_turn(NOCAM)
    assert asks and _names(asks[0]) == ["web_read", "web_search"]        # the public tools, as 2.0.0
    assert not any(e.get("event") == "read_no_grant" for e in logs)


@pytest.mark.parametrize("face,voice,camera,want", [
    (True, True, True, "LINE_FACE_OR_VOICE"), (True, False, True, "LINE_FACE"), (False, True, True, "LINE_VOICE"),
    (True, True, False, "LINE_VOICE"), (False, False, True, "LINE_NOTHING"), (True, False, False, "LINE_NOTHING"),
])
def test_the_spoken_line_names_a_camera_only_where_it_recognises(box, monkeypatch, face, voice, camera, want):
    box("id_only", face=face, voice=voice)
    line = id_gate.stranger_line(camera)
    assert line == getattr(id_gate, want)
    assert ("camera" in line) is (face and camera)
    assert " her " not in (" " + line.lower() + " ") and " she " not in (" " + line.lower() + " ")


def test_a_typed_line_with_nobody_at_the_camera_gets_no_fetched_reading(box, monkeypatch):
    box("id_only", face=True, voice=True)
    seen = {}

    def guest(user_text, system="", **kw):
        seen["sys"] = system
        return "I can chat."
    monkeypatch.setattr(eb, "crissa_guest_complete", guest)
    monkeypatch.setattr(eb, "_log", lambda e: None)
    fetched = []
    monkeypatch.setattr(eb, "_read_source_turn", lambda *a, **k: fetched.append(k.get("private")) or "In the beginning")
    assert eb.crissa_reply("read me Genesis", person_id=None, presence=EMPTY_DESK, level="guest") == "In the beginning"
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    assert eb.crissa_reply("read me Genesis", person_id=None, presence=EMPTY_DESK, level="guest") == "I can chat."
    assert fetched == [False]                                            # only the switch-off turn fetched
    box("on")                                                            # Security On's guest: untouched
    assert eb.crissa_reply("read me Genesis", person_id=None, presence=EMPTY_DESK, level="guest") == "In the beginning"


# ---- a spoken refusal on a computer with no camera never asks for one ----------------------------------------------------

def test_a_command_on_a_computer_with_no_camera_is_not_asked_to_look(box, monkeypatch):
    home = box("id_only", face=False, voice=True)
    said, ran, logs = [], [], []
    monkeypatch.setattr(house_commands, "try_handle_utterance", lambda *a, **k: ran.append(a[0]) or True)
    fetches = []
    fetch = lambda: fetches.append(1) or NOCAM  # noqa: E731
    # today (the switch off): the ask to look, the wait, the camera line
    monkeypatch.setenv("CRISSA_FACE_SEQ_WAIT_S", "0")
    assert id_gate.house_command("voice off", {}, NOCAM, speak=said.append, log=logs.append, fetch=fetch) is True
    assert said[0] == crissa_home.FACE_SEQ_ASK and "camera" in said[-1] and ran == []
    said.clear()
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    assert id_gate.house_command("voice off", {}, NOCAM, speak=said.append, log=logs.append, fetch=fetch) is True
    assert said == [id_gate.LINE_VOICE] and ran == []
    assert logs[-1]["event"] == "house_cmd_face_refused" and logs[-1]["why"] == "no_camera"
    # the User's voice, named by the ear for this turn, runs it with no camera at all
    now = time.time()
    (home / "ear" / "speaker-labels.jsonl").write_text(
        json.dumps({"ts": now - 1, "text": "voice off", "who": UID, "via": "voice", "sim": 0.61, "at": now}) + "\n")
    id_gate.turn_text("voice off")
    assert id_gate.house_command("voice off", {}, NOCAM, speak=said.append, log=logs.append, fetch=fetch) is True
    assert ran == ["voice off"]
    # with a camera answering, the face-match sequence is today's
    said.clear()
    id_gate.turn_text("")
    assert id_gate.house_command("voice off", {}, EMPTY_DESK, speak=said.append, log=logs.append,
                                 fetch=lambda: EMPTY_DESK) is True
    assert said[0] == crissa_home.FACE_SEQ_ASK


def test_a_tool_event_refused_with_no_camera_says_the_plain_line(box, monkeypatch):
    box("id_only", face=False, voice=True)
    assert id_gate.act_line("no_camera") == crissa_home.FACE_SEQ_NO_CAMERA       # today
    assert id_gate.refuse_line("Only your voice can confirm that.") == crissa_home.FACE_SEQ_FAIL
    monkeypatch.setenv("CRISSA_STRANGER_NO_TOOLS", "1")
    assert id_gate.act_line("no_camera") == id_gate.LINE_VOICE
    assert id_gate.act_line("not_seen") == crissa_home.FACE_SEQ_FAIL             # a camera that answers: today's line
    assert id_gate.act_line("stale") == crissa_home.FACE_SEQ_FAIL


# ---- FINDING: a request said in one breath with the name has no voice label ----------------------------------------------

HEARD = "Hey, Crissa, search the web for the Cape Penrose Lighthouse and tell me what you find."    # the record test's wake row


def _named_request(home, sim=0.58, who=UID):
    """The ear's rows for the pickup as heard (with the name); the bridge's turn is the words after the name."""
    now = time.time()
    (home / "ear" / "speaker-labels.jsonl").write_text(
        json.dumps({"ts": now - 2, "text": HEARD, "who": None, "at": now - 2}) + "\n"
        + json.dumps({"ts": now - 2, "text": HEARD, "who": who, "via": "voice", "sim": sim, "at": now - 1}) + "\n")
    assert eb.wake_match(HEARD)["residual"].lower().startswith("search the web")
    id_gate.grace_end("test")
    id_gate.turn_text(RECORD_ASK)                                        # what the bridge decides the turn on


def test_today_a_named_request_is_never_recognised_by_voice(box, monkeypatch):
    """Pinned as it is (the switch at 0): the row's words carry the name, the turn's do not, so no label is found."""
    home = box("id_only", face=True, voice=True)
    monkeypatch.setenv("CRISSA_LABEL_AFTER_NAME", "0")
    _named_request(home)
    assert id_gate.turn_label() is None
    ev = id_gate.owner_verdict(EMPTY_DESK, {})
    assert ev["tools_ok"] is False and "voice_after_name" not in ev
    id_gate.turn_text("and tell me what you find")                       # a follow-up pickup with no name does match
    (home / "ear" / "speaker-labels.jsonl").write_text(json.dumps(
        {"ts": time.time() - 1, "text": "and tell me what you find", "who": UID, "via": "voice", "sim": 0.58,
         "at": time.time()}) + "\n")
    assert id_gate.owner_verdict(EMPTY_DESK, {})["tools_ok"] is True


def test_report_is_the_default_and_changes_nothing_but_the_row(box, monkeypatch):
    home = box("id_only", face=True, voice=True)
    monkeypatch.delenv("CRISSA_LABEL_AFTER_NAME", raising=False)
    assert id_gate.label_after_name() == "report" and id_gate.label_after_name({"CRISSA_LABEL_AFTER_NAME": "1"}) == "1"
    _named_request(home)
    assert id_gate.turn_label() is None
    ev = id_gate.owner_verdict(EMPTY_DESK, {})
    assert ev["tools_ok"] is False and ev["user_voice"] is False         # not acted on
    assert ev["voice_after_name"] == 0.58                                # what the dispatch row will show
    assert "voice_after_name" not in id_gate.owner_verdict(_face(), {})  # a recognised turn carries no such key


def test_armed_the_label_is_found_by_the_words_after_the_name(box, monkeypatch):
    home = box("id_only", face=True, voice=True)
    monkeypatch.setenv("CRISSA_LABEL_AFTER_NAME", "1")
    _named_request(home)
    assert id_gate.turn_label()["who"] == UID
    ev = id_gate.owner_verdict(EMPTY_DESK, {})
    assert ev["tools_ok"] is True and ev["auth_reason"] == "id_only_voice" and "voice_after_name" not in ev
    _named_request(home, sim=0.44)                                       # the same bar: under 0.50 is not the User
    assert id_gate.owner_verdict(EMPTY_DESK, {})["tools_ok"] is False
    _named_request(home, who="guest7")                                   # the same speaker: another voice is not the User
    assert id_gate.owner_verdict(EMPTY_DESK, {})["tools_ok"] is False
    _named_request(home)
    id_gate.turn_text("what is the time")                                # the same words: another turn does not match
    assert id_gate.turn_label() is None


# ---- the shipped value -------------------------------------------------------------------------------------------------

def test_it_ships_on_and_the_code_default_is_today():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert d["env"].get("CRISSA_STRANGER_NO_TOOLS") == "1" and d["why"].get("CRISSA_STRANGER_NO_TOOLS")
    assert id_gate.stranger_rule_on({}) is False and id_gate.stranger_rule_on({"CRISSA_STRANGER_NO_TOOLS": "1"}) is True
    assert id_gate.stranger_rule_on({"CRISSA_STRANGER_NO_TOOLS": "0"}) is False
    assert "CRISSA_LABEL_AFTER_NAME" not in d["env"]                     # report-only: nothing ships armed


def test_the_notes_words_are_plain_facts_and_what_to_do():
    texts = [id_gate.STRANGER_NOTE, id_gate.NO_CAMERA_FACT, id_gate.HOW_FACE_OR_VOICE, id_gate.HOW_FACE, id_gate.HOW_VOICE,
             id_gate.HOW_NOTHING, id_gate.LINE_FACE_OR_VOICE, id_gate.LINE_FACE, id_gate.LINE_VOICE, id_gate.LINE_NOTHING]
    for t in texts:
        low = " " + t.lower() + " "
        for w in (" her ", " she ", " hers ", " do not ", " don't ", " never ", " house "):
            assert w not in low, (w, t)
