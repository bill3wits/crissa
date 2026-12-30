"""S86 (build 31, 12-27): NO CAMERA, EXPORTS BY THE AGENT (CRISSA_EXPORT_NO_CAMERA = report | password | voice | 0).
On a computer whose camera does not answer, an export by the agent was always refused (no face can ever be fresh) and a typed
line was the User with no proof. Now: a per-session login-password proof (or this turn's voice match at the everyday bar) lets
an export go; a typed line is a guest until the password was given once. A covered or turned-away camera is NOT "no camera".
Nothing live: presence, the camera, the password check and the panel are fakes; no port."""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tool_gate as G  # noqa: E402
import crissa_export_no_camera as X  # noqa: E402
from crissa_bridge import tool_gate_call as TGC  # noqa: E402
from crissa_bridge import typed_turn as TT  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    for k in ("CRISSA_EXPORT_NO_CAMERA", "CRISSA_NO_CAMERA", "CRISSA_EXPORT_FRESH_FACE"):
        monkeypatch.delenv(k, raising=False)
    X._reset()
    return tmp_path


def P(**k):
    base = {"reads_local": False, "writes_local": False, "calls_out": False, "calls_local_service": False, "shows": False,
            "spends": False}
    base.update(k)
    base["office"] = G.derive_office(base)
    return base


# --------------------------------------------------------------------------------------------- A. the switch and its modes
def test_the_switch_ships_report_and_reads_four_values(monkeypatch):
    assert X.switch({}) == "report"
    assert X.switch({"CRISSA_EXPORT_NO_CAMERA": "password"}) == "password"
    assert X.switch({"CRISSA_EXPORT_NO_CAMERA": "VOICE"}) == "voice"
    assert X.switch({"CRISSA_EXPORT_NO_CAMERA": "0"}) == "0"
    assert X.switch({"CRISSA_EXPORT_NO_CAMERA": "off"}) == "0"
    assert X.switch({"CRISSA_EXPORT_NO_CAMERA": "nonsense"}) == "report"


def test_a_panel_choice_acts_and_the_kill_switch_beats_it(home):
    ok, why = X.set_choice("voice", "panel", home)
    assert ok, why
    assert X.mode(home, {}) == "voice"
    assert X.mode(home, {"CRISSA_EXPORT_NO_CAMERA": "password"}) == "voice"          # the person's own pick over the shipped value
    assert X.mode(home, {"CRISSA_EXPORT_NO_CAMERA": "0"}) == "0"                     # the kill switch ends it
    assert X.set_choice("both", "panel", home)[0] is False
    assert X.set_choice("password", "", home)[0] is False                            # a surface is named, never nobody


def test_no_choice_means_the_switch_value(home):
    assert X.mode(home, {}) == "report"
    assert X.mode(home, {"CRISSA_EXPORT_NO_CAMERA": "password"}) == "password"


# --------------------------------------------------------------------------------------------- B. no camera is a FACT, never a timeout
NONE_OFFER = {"headcount": 0, "people": [], "visit_lamp_info": {"secure_offer": {"ok": False, "kind": "none", "camera": "none"}}}


def test_a_covered_camera_or_one_looking_away_is_a_camera():
    covered = {"headcount": 0, "people": [], "face": {"fixed": True}}
    turned_away = {"headcount": 0, "people": [], "visit_lamp_info": {"secure_offer": {"camera": "motor"}}}
    for p in (covered, turned_away, {"headcount": 1, "people": []}, {"headcount": 0, "people": []}):
        assert X.camera_state(p, {}) == "camera"


def test_no_camera_is_the_launchers_flag_or_presence_answering_that_it_has_none():
    assert X.camera_state(NONE_OFFER, {}) == "none"
    assert X.camera_state({"headcount": 1}, {"CRISSA_NO_CAMERA": "1"}) == "none"       # the launcher's own --no-camera fact
    assert X.camera_state(None, {"CRISSA_NO_CAMERA": "1"}) == "none"


def test_presence_down_slow_or_silent_is_unknown_never_no_camera():
    for p in (None, {}, {"headcount": None, "people": [], "error": "presence_down"}, {"error": "timeout"}, {"ok": True}):
        assert X.camera_state(p, {}) == "unknown", p


def test_the_pick_is_ignored_unless_the_machine_has_no_camera(home):
    X.set_choice("voice", "panel", home)
    assert X.mode(home, {}, state="none") == "voice"
    assert X.mode(home, {}, state="camera") == "report"
    assert X.mode(home, {}, state="unknown") == "report"
    assert X.mode(home, {"CRISSA_EXPORT_NO_CAMERA": "0"}, state="none") == "0"


# --------------------------------------------------------------------------------------------- C. the password proof
def _post_ok(path, body, timeout=8.0):
    _post_ok.calls.append((path, dict(body)))
    return {"ok": True, "held": True}


_post_ok.calls = []


def _post_refused(path, body, timeout=8.0):
    return {"ok": False, "error": "refused"}


def test_the_proof_is_the_existing_password_check_and_kept_nowhere(home):
    _post_ok.calls.clear()
    assert X.proven() is False
    got = X.give("a-secret", post=_post_ok, now=1000.0)
    assert got["ok"] is True and X.proven(now=1001.0) is True
    ops = [(p, b.get("op")) for p, b in _post_ok.calls]
    assert ops[0] == ("/v1/visit_lamp", "hold") and ("/v1/visit_lamp", "release") in ops      # lib/crissa_menu.prove_with_password
    assert "a-secret" not in json.dumps(got) and "a-secret" not in json.dumps(X.state())
    assert not list(home.rglob("*")) or "a-secret" not in "".join(p.read_text(errors="ignore") for p in home.rglob("*") if p.is_file())


def test_a_wrong_password_proves_nothing(home):
    got = X.give("wrong", post=_post_refused, now=1000.0)
    assert got["ok"] is False and "not accepted" in got["error"] and X.proven(now=1001.0) is False
    assert X.give("", post=_post_ok)["ok"] is False


def test_the_proof_ends_with_the_session_an_office_close_and_a_bridge_start(home):
    for why in ("session_end", "office_close"):
        X.give("pw", post=_post_ok, now=1000.0)
        assert X.proven(now=1001.0)
        X.end(why)
        assert X.proven(now=1002.0) is False, why
    X.give("pw", post=_post_ok, now=1000.0)
    X._reset()                                                         # a bridge start is a fresh module
    assert X.proven(now=1001.0) is False


def test_the_proof_has_a_ceiling_for_a_session_that_never_closes(home, monkeypatch):
    monkeypatch.setenv("CRISSA_EXPORT_PROOF_IDLE_MIN", "0")
    X.give("pw", post=_post_ok, now=1000.0)
    assert X.proven(now=1000.0 + X.MAX_AGE_S - 1) is True
    assert X.proven(now=1000.0 + X.MAX_AGE_S + 1) is False


def test_the_bridge_ends_the_proof_at_session_end_and_office_close():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert 'crissa_export_no_camera.end("session_end")' in src.replace("X.end", "crissa_export_no_camera.end") or \
        'export_no_camera_end("session_end")' in src
    assert 'export_no_camera_end("office_close")' in src


# --------------------------------------------------------------------------------------------- D. the road: which proof lets a file out
def test_password_mode_needs_the_proof_and_ignores_the_voice():
    assert X.road("password", voice_matched=True, now=1.0) == ""
    X.give("pw", post=_post_ok, now=1.0)
    assert X.road("password", voice_matched=False, now=2.0) == "password"


def test_voice_mode_takes_this_turns_voice_match_and_a_given_password():
    assert X.road("voice", voice_matched=False, now=1.0) == ""
    assert X.road("voice", voice_matched=True, now=1.0) == "voice"
    X.give("pw", post=_post_ok, now=1.0)
    assert X.road("voice", voice_matched=False, now=2.0) == "password"


def test_report_and_zero_never_open_a_road():
    X.give("pw", post=_post_ok, now=1.0)
    for m in ("report", "0", ""):
        assert X.road(m, voice_matched=True, now=2.0) == ""


def test_would_says_what_each_road_would_have_decided():
    assert X.would(voice_matched=False, now=1.0) == {"password": "refuse", "voice": "refuse"}
    assert X.would(voice_matched=True, now=1.0) == {"password": "refuse", "voice": "allow"}
    X.give("pw", post=_post_ok, now=1.0)
    assert X.would(voice_matched=False, now=2.0) == {"password": "allow", "voice": "allow"}


# --------------------------------------------------------------------------------------------- E. the gate's decision
def test_decide_export_base_is_unchanged_without_the_new_arguments():
    send = P(sends_file=True)
    d = G.decide_export("mail_send", send, {}, fresh_face=False)
    assert d.action == G.NEEDS_FACE and d.sentence.startswith("NOT DONE: mail_send needs a fresh look at the User's face first")
    assert G.decide_export("mail_send", send, {}, fresh_face=True).action == G.ALLOW


def test_a_no_camera_road_allows_and_names_itself():
    send = P(sends_file=True)
    d = G.decide_export("mail_send", send, {}, fresh_face=False, no_camera_road="password")
    assert d.action == G.ALLOW and "no camera" in d.why and "password" in d.why
    d = G.decide_export("mail_send", send, {}, fresh_face=False, no_camera_road="voice")
    assert d.action == G.ALLOW and "voice only" in d.why


def test_a_no_camera_refusal_names_the_proof_asked_and_no_pronoun():
    send = P(sends_file=True)
    pw = G.decide_export("mail_send", send, {}, fresh_face=False, no_camera_mode="password")
    vo = G.decide_export("mail_send", send, {}, fresh_face=False, no_camera_mode="voice")
    assert pw.action == vo.action == G.NEEDS_FACE
    assert "login password" in pw.sentence and "no camera" in pw.sentence.lower()
    assert "voice" in vo.sentence and "no camera" in vo.sentence.lower()
    for s in (pw.sentence, vo.sentence):
        assert " she " not in (" " + s.lower() + " ") and " her " not in (" " + s.lower() + " ")
        assert "look at it" not in s                                  # no asking for a look no camera can take


def test_a_listed_export_and_a_fresh_face_still_go_first():
    send = P(sends_file=True)
    assert G.decide_export("mail_send", send, {}, fresh_face=True, no_camera_mode="password").why == "fresh face"
    assert G.decide_export("mail_send", send, {}, listed=True, no_camera_mode="password").action == G.ALLOW


# --------------------------------------------------------------------------------------------- F. the bridge's check
@pytest.fixture
def gate(monkeypatch, home):
    monkeypatch.setattr(TGC, "HOME", home)
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_SECURE_ROOM_DOCS", "0")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "1")
    class Gate(dict):
        def __setitem__(self, k, v):                         # a voice match is STAMPED at the turn's start (F6): setting it notes a turn
            super().__setitem__(k, v)
            if k == "voice":
                TGC.note_turn({}, "a turn")
    st = Gate(cam=False, voice=False, looks=[])
    monkeypatch.setattr(TGC, "FACE_NOW", lambda: (False, None))
    monkeypatch.setattr(TGC, "LOOK_ASK", lambda why: st["looks"].append(why))
    monkeypatch.setattr(TGC, "NO_CAMERA_NOW", lambda: not st["cam"], raising=False)       # True only for the FACT "no camera" (cam False = none)
    monkeypatch.setattr(TGC, "VOICE_STAMP", lambda: dict.__getitem__(st, "voice"), raising=False)
    monkeypatch.setattr(TGC, "state", lambda: ("home", True, True))
    TGC.EXPORT_LISTS.clear()
    TGC._LOCAL.clear()
    TGC._TURN.update(voice=False, sim=None, chars=0, t=None, nc_voice=False)
    yield st
    TGC._TURN.update(voice=False, sim=None, chars=0, t=None, nc_voice=False)
    TGC.EXPORT_LISTS.clear()
    TGC._LOCAL.clear()


def _rows(home):
    p = home / "logs" / "tool-gate-report.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


BASE_SENTENCE_START = "NOT DONE: web_search needs a fresh look at the User's face first"


def test_zero_and_report_are_the_base_to_the_byte(monkeypatch, gate, home):
    for v in ("0", "report"):
        monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", v)
        X.give("pw", post=_post_ok, now=1.0)
        gate["voice"] = True
        out = TGC.decide_call("web_search", {"query": "x"})
        assert out.startswith(BASE_SENTENCE_START) and "login password" not in out and "no camera" not in out.lower()
        assert gate["looks"], "the base still turns the camera"
        gate["looks"].clear()


def test_report_writes_what_password_and_voice_would_have_decided(monkeypatch, gate, home):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "report")
    gate["voice"] = True
    TGC.decide_call("web_search", {"query": "Maple Court NOI 552,800"})
    rows = [r for r in _rows(home) if r.get("check") == "export_no_camera"]
    assert rows and rows[-1]["mode"] == "report" and rows[-1]["would_password"] == "refuse" and rows[-1]["would_voice"] == "allow"
    assert "552,800" not in json.dumps(rows)


def test_report_writes_no_line_when_a_camera_answers(monkeypatch, gate, home):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "report")
    gate["cam"] = True
    TGC.decide_call("web_search", {"query": "x"})
    assert not [r for r in _rows(home) if r.get("check") == "export_no_camera"]


def test_password_mode_refuses_then_allows_after_the_proof_and_stops_at_session_end(monkeypatch, gate):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "password")
    out = TGC.decide_call("web_search", {"query": "x"})
    assert out and "login password" in out and gate["looks"] == []             # no look is asked of a camera that is not there
    X.give("pw", post=_post_ok)
    assert TGC.decide_call("web_search", {"query": "x"}) is None
    X.end("session_end")
    assert TGC.decide_call("web_search", {"query": "x"})


def test_voice_mode_follows_this_turns_voice_match(monkeypatch, gate):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "voice")
    out = TGC.decide_call("web_search", {"query": "x"})
    assert out and "voice" in out and "no camera" in out.lower()
    gate["voice"] = True
    assert TGC.decide_call("web_search", {"query": "x"}) is None


def test_a_job_never_rides_a_voice_match(monkeypatch, gate):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "voice")
    gate["voice"] = True
    out = TGC.decide_call("web_search", {"query": "x"}, who="job")
    assert out and out.startswith("WAIT")
    # F6: the real job roads call with who="user"; their own marker (road="job") is what refuses the voice road
    with TGC.job_road():
        out = TGC.decide_call("web_search", {"query": "x"}, "user")
    assert out and "voice" in out
    assert TGC.decide_call("web_search", {"query": "x"}, "user") is None


def test_the_voice_stamp_belongs_to_the_turn_that_made_the_call(monkeypatch, gate):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "voice")
    gate["voice"] = True
    assert TGC.decide_call("web_search", {"query": "x"}) is None
    TGC._TURN["nc_voice"] = False                              # a later turn, noted with no match
    assert TGC.decide_call("web_search", {"query": "x"})
    gate["voice"] = True
    TGC._TURN["t"] = 1.0                                       # a stamp from long ago is another turn's
    assert TGC.decide_call("web_search", {"query": "x"})


def test_the_job_road_call_sites_carry_the_marker():
    d = ROOT / "modules" / "ear" / "crissa_bridge"
    for f, n in (("job_chain.py", 2), ("desk_round.py", 1), ("helpers_call.py", 1)):
        src = (d / f).read_text(encoding="utf-8")
        assert src.count("tool_gate_call.job_road()") == n, f


def test_a_camera_that_answers_keeps_the_face_rule_in_every_mode(monkeypatch, gate):
    gate["cam"] = True
    for v in ("password", "voice"):
        monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", v)
        X.give("pw", post=_post_ok)
        gate["voice"] = True
        out = TGC.decide_call("web_search", {"query": "x"})
        assert out and out.startswith(BASE_SENTENCE_START)
        assert gate["looks"], "the camera is asked to look"
        gate["looks"].clear()


def test_the_panels_choice_acts_in_the_bridge(monkeypatch, gate, home):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "report")
    X.set_choice("voice", "panel", home)
    gate["voice"] = True
    assert TGC.decide_call("web_search", {"query": "x"}) is None


# --------------------------------------------------------------------------------------------- G. the typed line
NOCAM = NONE_OFFER
DOWN = {"headcount": None, "people": [], "error": "presence_down"}
HIM = {"headcount": 1, "people": [], "user_auth": True}
BAU = {"level": "bau", "note": "", "strike": False}


def test_typed_line_is_as_today_at_report_and_zero(home):
    for v in ("report", "0"):
        d = TT.no_camera_adjust(dict(BAU), NOCAM, "id_only", env={"CRISSA_EXPORT_NO_CAMERA": v}, home=home)
        assert d == BAU


def test_typed_line_is_a_guest_until_the_password_was_given(home):
    for v in ("password", "voice"):
        env = {"CRISSA_EXPORT_NO_CAMERA": v}
        d = TT.no_camera_adjust(dict(BAU), NOCAM, "id_only", env=env, home=home)
        assert d["level"] == "guest" and d["strike"] is False and "login password" in d["note"]
        X.give("pw", post=_post_ok)
        assert TT.no_camera_adjust(dict(BAU), NOCAM, "id_only", env=env, home=home) == BAU
        X.end("test")


def test_typed_line_with_presence_down_or_unknown_is_as_today(home):
    for v in ("password", "voice"):
        env = {"CRISSA_EXPORT_NO_CAMERA": v}
        assert TT.no_camera_adjust(dict(BAU), DOWN, "id_only", env=env, home=home) == BAU
        assert TT.no_camera_adjust(dict(BAU), {}, "id_only", env=env, home=home) == BAU


def test_typed_line_with_a_camera_answering_is_untouched(home):
    env = {"CRISSA_EXPORT_NO_CAMERA": "password"}
    assert TT.no_camera_adjust(dict(BAU), HIM, "id_only", env=env, home=home) == BAU


def test_typed_line_under_security_off_is_untouched(home):
    env = {"CRISSA_EXPORT_NO_CAMERA": "password"}
    assert TT.no_camera_adjust(dict(BAU), NOCAM, "off", env=env, home=home) == BAU


def test_a_guest_verdict_stays_a_guest(home):
    env = {"CRISSA_EXPORT_NO_CAMERA": "password"}
    g = {"level": "guest", "note": "x", "strike": False}
    X.give("pw", post=_post_ok)
    assert TT.no_camera_adjust(dict(g), NOCAM, "id_only", env=env, home=home) == g


def test_the_bridge_asks_the_adjust_on_the_typed_road():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert "typed_turn.no_camera_adjust(" in src


def test_the_bridges_hook_reads_the_fact_and_presence_down_is_not_it(monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.delenv("CRISSA_NO_CAMERA", raising=False)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: NONE_OFFER)
    assert eb._export_no_camera_now() is True
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {"headcount": 0, "people": [], "face": {"fixed": True}})
    assert eb._export_no_camera_now() is False
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {"headcount": None, "people": [], "error": "presence_down"})
    assert eb._export_no_camera_now() is False
    def boom(*a, **k):
        raise OSError("timeout")
    monkeypatch.setattr(eb, "_get", boom)
    assert eb._export_no_camera_now() is False


def test_presence_down_on_a_camera_machine_is_the_base_refusal_with_either_pick(monkeypatch, home):
    """The mend: with the real hook, a presence that does not answer must never open the password or voice road."""
    from crissa_bridge import ear_bridge as eb
    monkeypatch.delenv("CRISSA_NO_CAMERA", raising=False)
    monkeypatch.setattr(TGC, "HOME", home)
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    monkeypatch.setenv("CRISSA_SECURE_ROOM_DOCS", "0")
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "1")
    monkeypatch.setattr(TGC, "FACE_NOW", lambda: (False, None))
    monkeypatch.setattr(TGC, "LOOK_ASK", lambda why: None)
    monkeypatch.setattr(TGC, "state", lambda: ("home", True, True))
    monkeypatch.setattr(TGC, "NO_CAMERA_NOW", eb._export_no_camera_now)
    monkeypatch.setattr(TGC, "VOICE_STAMP", lambda: True)                    # a recording that matches
    TGC.note_turn({}, "a turn")
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {"headcount": None, "people": [], "error": "presence_down"})
    X.give("pw", post=_post_ok)
    for pick in ("voice", "password"):
        X.set_choice(pick, "panel", home)
        out = TGC.decide_call("web_search", {"query": "x"})
        assert out and out.startswith(BASE_SENTENCE_START), pick
    monkeypatch.setattr(eb, "_get", lambda *a, **k: NONE_OFFER)              # presence answers "no camera": the new road
    assert TGC.decide_call("web_search", {"query": "x"}) is None


def test_the_bridge_refuses_the_password_unless_the_fact_is_no_camera(monkeypatch, home):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "HOME", home)
    X.set_choice("password", "panel", home)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {"headcount": None, "error": "presence_down"})
    code, out = eb.export_proof_give({"password": "pw"})
    assert code == 409 and out["ok"] is False and not X.proven()


# --------------------------------------------------------------------------------------------- H. the Control Panel row
def _panel(monkeypatch, home, camera):
    """camera: True = a camera answers, False = the fact no camera, None = unknown (presence did not say)."""
    spec = importlib.util.spec_from_file_location("crissa_panel_nocam_t", ROOT / "scripts" / "crissa-panel-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "_state_home", lambda: home)
    monkeypatch.setattr(m, "_camera_state_now", lambda: "unknown" if camera is None else ("camera" if camera else "none"), raising=False)
    return m


def test_the_row_says_not_switched_on_yet_at_report(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    code, v = m.no_camera_export_get()
    assert code == 200 and v["ok"] and v["acting"] == "report" and v["greyed"] is False
    assert v["state"] == "Not switched on yet: today a file cannot be let out without a camera."


def test_the_row_is_greyed_with_its_reason_when_a_camera_answers(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=True)
    code, v = m.no_camera_export_get()
    assert v["greyed"] is True
    assert v["reason"] == "This computer has a camera: a fresh look at the User's face is what lets a file out."
    code, out = m.no_camera_export_post({"choice": "password"})
    assert code == 409 and out["ok"] is False and X.choice(home) == ""             # nothing written


def test_the_row_has_a_third_greyed_state_for_unknown_and_refuses_a_pick(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=None)
    code, v = m.no_camera_export_get()
    assert v["greyed"] is True and v["unknown"] is True
    assert v["reason"] == "The camera's state could not be read just now: a file cannot be let out until it can."
    code, out = m.no_camera_export_post({"choice": "voice"})
    assert code == 409 and out["ok"] is False and X.choice(home) == ""
    code, out = m.no_camera_export_post({"password": "x"})
    assert code == 409


def test_the_hover_of_choice_one_names_the_eight_hours(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    code, v = m.no_camera_export_get()
    assert "eight hours pass" in v["choices"][0]["hover"]


def test_the_row_writes_the_choice_through_the_one_door_and_shows_the_acting_state(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    monkeypatch.setattr(m, "_verify_login_password", lambda pw: {"ok": pw == "right", "error": "That password was not accepted."}, raising=False)
    code, out = m.no_camera_export_post({"choice": "voice", "password": "right"})
    assert code == 200 and out["acting"] == "voice" and X.choice(home) == "voice"
    assert "voice" in out["state"].lower()
    code, out = m.no_camera_export_post({"choice": "password", "password": "right"})
    assert out["acting"] == "password" and X.choice(home) == "password"
    code, out = m.no_camera_export_post({"choice": "banana", "password": "right"})
    assert code == 400 and X.choice(home) == "password"
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    assert "crissa_export_no_camera.set_choice(" in src and "tuning.local.json" not in src.split("def no_camera_export_post")[1].split("\ndef ")[0]


def test_the_row_in_the_kill_state_says_so(monkeypatch, home):
    monkeypatch.setenv("CRISSA_EXPORT_NO_CAMERA", "0")
    m = _panel(monkeypatch, home, camera=False)
    code, v = m.no_camera_export_get()
    assert v["acting"] == "0" and "switched off" in v["state"].lower()


def test_the_row_text_has_two_choices_two_hover_sentences_and_no_pronoun(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    code, v = m.no_camera_export_get()
    assert v["title"] == "No camera on this computer: letting a file out needs"
    assert [c["label"] for c in v["choices"]] == ["The login password, once a session", "A voice match only"]
    for c in v["choices"]:
        assert len([s for s in c["hover"].split(".") if s.strip()]) <= 3
    assert "recording" in v["choices"][1]["hover"]
    for s in [v["title"], v["state"]] + [c["hover"] for c in v["choices"]]:
        low = " " + s.lower() + " "
        assert " she " not in low and " her " not in low


def test_the_password_box_names_the_account_and_what_it_is_for(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    code, v = m.no_camera_export_get()
    box = v["password_box"]
    assert "login password" in box["label"] and "to let Crissa send or copy a file out" in box["label"]
    assert "no camera on this computer" in box["label"] and "never kept" in box["label"]
    assert v["account"] and v["account"] in box["label"]


def test_the_password_key_posts_to_the_bridge_and_never_logs_it(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    sent = []
    monkeypatch.setattr(m, "_bridge_export_proof", lambda pw: sent.append(pw) or {"ok": True}, raising=False)
    logged = []
    monkeypatch.setattr(m, "log", lambda s: logged.append(str(s)))
    code, out = m.no_camera_export_post({"password": "hunter2"})
    assert code == 200 and out["ok"] and sent == ["hunter2"]
    assert "hunter2" not in json.dumps(out) and "hunter2" not in " ".join(logged)


def test_the_page_carries_the_row_and_the_script():
    html = (ROOT / "display" / "crissa-panel.html").read_text(encoding="utf-8")
    assert 'id="noCamRow"' in html
    js = (ROOT / "display" / "crissa-panel-nocamera.js").read_text(encoding="utf-8")
    assert "/v1/no-camera-export" in js
    srv = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    assert "crissa-panel-nocamera.js" in srv and '"/v1/no-camera-export"' in srv


# --------------------------------------------------------------------------------------------- I. the registry
def test_the_switch_is_registered():
    wd = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert wd["env"]["CRISSA_EXPORT_NO_CAMERA"] == "report" and len(wd["why"]["CRISSA_EXPORT_NO_CAMERA"]) > 80
    assert "CRISSA_EXPORT_NO_CAMERA" in (ROOT / "config" / "crissa-switches.json").read_text(encoding="utf-8")
    assert "CRISSA_EXPORT_NO_CAMERA" in (ROOT / "config" / "owed-verdicts.json").read_text(encoding="utf-8")


# =============================================================================================== MEND 2 (the security read-back, 12-27)
import os  # noqa: E402
from email.message import Message  # noqa: E402
import io  # noqa: E402


def _handler(m, body: dict, origin: str = "", path: str = "/v1/no-camera-export"):
    """The REAL panel Handler, driven without a socket: _do_post reads headers, rfile and answers through _json."""
    raw = json.dumps(body).encode()
    h = m.Handler.__new__(m.Handler)
    h.headers = Message()
    h.headers["Content-Length"] = str(len(raw))
    h.headers["Content-Type"] = "application/json"
    h.headers["Host"] = "127.0.0.1:%s" % (m.CFG.get("port") or 8097)
    if origin:
        h.headers["Origin"] = origin
    h.rfile = io.BytesIO(raw)
    h.path = path
    h.client_address = ("127.0.0.1", 50000)
    got = {}
    h._guard = lambda: True
    h._json = lambda code, obj: got.update(code=code, obj=obj) or setattr(h, "_last_obj", obj)
    h._audit_ctx = None
    h._last_code = 0
    h._last_obj = None
    h._do_post()
    return got


def _pick_file(home):
    p = home / "export_no_camera.json"
    return p.read_bytes() if p.exists() else None


def _verify_with(monkeypatch, m, accept: str | None):
    calls = []

    def v(pw):
        calls.append(pw)
        return {"ok": pw == accept, "error": "" if pw == accept else "That password was not accepted."}
    monkeypatch.setattr(m, "_verify_login_password", v, raising=False)
    return calls


def test_F1_a_pick_with_no_password_stores_nothing(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    _verify_with(monkeypatch, m, "right")
    before = _pick_file(home)
    got = _handler(m, {"choice": "voice"})                       # no Origin, no password
    assert got["code"] in (400, 403) and got["obj"]["ok"] is False and _pick_file(home) == before == None
    X.set_choice("password", "test", home)
    before = _pick_file(home)
    for body in ({"choice": "voice"}, {"choice": "voice", "password": "wrong"}, {"choice": "", "password": "wrong"}):
        got = _handler(m, body)
        assert got["obj"]["ok"] is False
        assert _pick_file(home) == before                        # byte for byte


def test_F1_a_pick_with_the_right_password_is_stored_and_cleared(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    calls = _verify_with(monkeypatch, m, "right")
    got = _handler(m, {"choice": "voice", "password": "right"})
    assert got["code"] == 200 and X.choice(home) == "voice"
    assert "right" not in json.dumps(got["obj"])
    got = _handler(m, {"choice": "", "password": "right"})
    assert got["code"] == 200 and X.choice(home) == ""
    assert calls == ["right", "right"]


def test_F1_under_security_on_the_password_stands_in_for_the_face_on_this_row(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    assert m.panel_gate_name("/v1/no-camera-export", {"choice": "voice"}) == ""        # the face gate is not asked here
    _verify_with(monkeypatch, m, "right")
    import crissa_menu
    monkeypatch.setattr(crissa_menu, "face_gate", lambda name: {"ok": False, "face": "refused", "error": "no face", "why": "no face"})   # Security On, no face can be seen
    got = _handler(m, {"choice": "voice", "password": "right"})
    assert got["code"] == 200 and X.choice(home) == "voice"                              # no face can ever be seen: the password is the proof
    got = _handler(m, {"choice": "password", "password": "wrong"})
    assert got["obj"]["ok"] is False and X.choice(home) == "voice"


def test_F1_no_pick_is_taken_while_a_camera_answers_or_the_state_is_unknown(monkeypatch, home):
    for cam in (True, None):
        m = _panel(monkeypatch, home, camera=cam)
        _verify_with(monkeypatch, m, "right")
        got = _handler(m, {"choice": "voice", "password": "right"})
        assert got["code"] == 409 and X.choice(home) == ""


def test_F5_the_audit_row_names_the_choice_and_never_the_password():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text(encoding="utf-8")
    keys = src.split("AUDIT_TARGET_KEYS = (")[1].split(")")[0]
    assert '"choice"' in keys and '"password"' not in keys


# ---- F3: the bridge's door and the lockout
def test_F3_the_bridge_route_refuses_an_origin_and_any_content_type_but_json(monkeypatch, home):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "HOME", home)
    X.set_choice("password", "panel", home)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: NONE_OFFER)
    code, out = eb.export_proof_give({"password": "pw"}, origin="http://127.0.0.1:9999", content_type="application/json")
    assert code == 403 and not X.proven()
    code, out = eb.export_proof_give({"password": "pw"}, origin="", content_type="text/plain")
    assert code == 415 and not X.proven()
    code, out = eb.export_proof_give({"password": "pw"}, origin="", content_type="")
    assert code == 415


def test_F3_five_wrong_passwords_in_a_row_lock_the_door_for_ten_minutes(monkeypatch, home):
    for i in range(5):
        got = X.verify("bad", post=_post_refused, now=1000.0 + i)
        assert got["ok"] is False and not got.get("locked")
    got = X.verify("good", post=_post_ok, now=1010.0)
    assert got["ok"] is False and got["locked"] is True and "ten minutes" in got["error"]
    assert X.verify("good", post=_post_ok, now=1004.0 + 601.0)["ok"] is True
    X._reset()
    for i in range(4):
        X.verify("bad", post=_post_refused, now=2000.0 + i)
    assert X.verify("good", post=_post_ok, now=2010.0)["ok"] is True          # a right one resets the count
    for i in range(4):
        X.verify("bad", post=_post_refused, now=2020.0 + i)
    assert not X.verify("good", post=_post_ok, now=2030.0).get("locked")


def test_F3_a_presence_that_did_not_answer_is_not_a_wrong_password(monkeypatch, home):
    def down(path, body, timeout=8.0):
        raise OSError("down")
    for i in range(8):
        X.verify("pw", post=down, now=3000.0 + i)
    assert X.verify("pw", post=_post_ok, now=3020.0)["ok"] is True


def test_F3_the_panels_password_posts_count_too(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    monkeypatch.undo() if False else None
    monkeypatch.setattr(m, "_camera_state_now", lambda: "none", raising=False)
    monkeypatch.setattr(m, "_state_home", lambda: home)
    seen = []
    monkeypatch.setattr(X, "verify", lambda pw, **k: seen.append(pw) or {"ok": False, "error": "That password was not accepted."})
    m._verify_login_password = lambda pw: X.verify(pw)
    for _ in range(3):
        _handler(m, {"choice": "voice", "password": "x"})
    assert seen == ["x", "x", "x"] and X.choice(home) == ""


# ---- F2: more ends of the proof
def test_F2_the_proof_ends_after_the_idle_time_with_no_turn(monkeypatch, home):
    monkeypatch.delenv("CRISSA_EXPORT_PROOF_IDLE_MIN", raising=False)
    X.give("pw", post=_post_ok, now=1000.0)
    assert X.proven(now=1000.0 + 29 * 60)
    assert not X.proven(now=1000.0 + 31 * 60)
    X.give("pw", post=_post_ok, now=1000.0)
    X.touch(now=1000.0 + 20 * 60)                                  # a turn
    assert X.proven(now=1000.0 + 31 * 60)
    assert not X.proven(now=1000.0 + 51 * 60)


def test_F2_idle_zero_means_no_idle_end_and_the_cap_stays(monkeypatch, home):
    monkeypatch.setenv("CRISSA_EXPORT_PROOF_IDLE_MIN", "0")
    X.give("pw", post=_post_ok, now=1000.0)
    assert X.proven(now=1000.0 + 5 * 3600)
    assert not X.proven(now=1000.0 + X.MAX_AGE_S + 1)


def test_F2_a_turn_touches_the_proof(monkeypatch, home):
    X.give("pw", post=_post_ok, now=time.time() - 25 * 60)
    TGC.note_turn({"level": "bau"}, "a turn")
    assert X.proven() and X.state()["last"] > time.time() - 5


def test_F2_day_end_and_screen_lock_end_the_proof(monkeypatch, home):
    from crissa_bridge import ear_bridge as eb
    import crissa_day_end as DE
    monkeypatch.delenv("CRISSA_NO_CAMERA", raising=False)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: NONE_OFFER)
    monkeypatch.setattr(DE, "read_state", lambda *a, **k: {"away": False})
    X.give("pw", post=_post_ok)
    assert eb._export_no_camera_now() is True and X.proven()
    locked = dict(NONE_OFFER, user={"auth_reason": "host_locked", "host_unlocked": False})
    monkeypatch.setattr(eb, "_get", lambda *a, **k: locked)
    eb._export_no_camera_now()
    assert not X.proven()
    X.give("pw", post=_post_ok)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: NONE_OFFER)
    monkeypatch.setattr(DE, "read_state", lambda *a, **k: {"away": True, "why": "day"})
    eb._export_no_camera_now()
    assert not X.proven()
    X.give("pw", post=_post_ok)
    monkeypatch.setattr(DE, "read_state", lambda *a, **k: {"away": False})
    monkeypatch.setattr(eb, "_get", lambda *a, **k: dict(NONE_OFFER))       # no lock signal at all = unknown, the proof stands
    eb._export_no_camera_now()
    assert X.proven()


def test_F2_the_hover_says_every_end_and_who_is_the_user_while_it_stands(monkeypatch, home):
    m = _panel(monkeypatch, home, camera=False)
    code, v = m.no_camera_export_get()
    h = v["choices"][0]["hover"]
    assert "until the session ends, thirty minutes pass with no turn, or eight hours pass" in h
    assert "while it stands, anyone typing at this computer is treated as the user" in h.lower()


def test_F2_the_idle_switch_is_registered():
    wd = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert wd["env"]["CRISSA_EXPORT_PROOF_IDLE_MIN"] == "30" and len(wd["why"]["CRISSA_EXPORT_PROOF_IDLE_MIN"]) > 60
    assert "CRISSA_EXPORT_PROOF_IDLE_MIN" in (ROOT / "config" / "crissa-switches.json").read_text(encoding="utf-8")
    assert "CRISSA_EXPORT_PROOF_IDLE_MIN" in (ROOT / "config" / "owed-verdicts.json").read_text(encoding="utf-8")


# ---- F4, F7
def test_F4_unknown_state_answers_the_unknown_reason_on_the_bridge(monkeypatch, home):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setattr(eb, "HOME", home)
    monkeypatch.delenv("CRISSA_NO_CAMERA", raising=False)
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {"headcount": None, "error": "presence_down"})
    code, out = eb.export_proof_give({"password": "pw"})
    assert code == 409 and out["error"] == X.REASON_UNKNOWN
    monkeypatch.setattr(eb, "_get", lambda *a, **k: {"headcount": 1, "people": []})
    code, out = eb.export_proof_give({"password": "pw"})
    assert code == 409 and out["error"] == X.REASON_CAMERA


def test_F7_the_owed_verdict_is_whole_and_says_the_pick_acts():
    rows = json.loads((ROOT / "config" / "owed-verdicts.json").read_text(encoding="utf-8"))
    rows = rows if isinstance(rows, list) else rows.get("rows") or rows.get("items") or list(rows.values())
    row = [r for r in rows if isinstance(r, dict) and r.get("switch") == "CRISSA_EXPORT_NO_CAMERA"][0]
    assert row["what"].rstrip().endswith(".") and "typed line" in row["what"] and "pick" in row["what"]


# =============================================================================================== MEND 3: the stranger flow beside the typed guest
def _typed_guest_trap(turn):
    """What crissa_reply carries for the owner's TYPED line that the no-camera rule made a guest: typed meta (no person id, no voice stamp),
    presence that does not answer (no camera), a stranger turn by the guest level."""
    return {"stranger": True, "turn": turn, "struck": False, "hunt_t0": None, "voice": None,
            "presence": {"headcount": None, "people": [], "error": "presence_down"},
            "meta": {"person_id": "", "stamp": {}, "typed": True, "by": "glass", "typed_level": "guest", "session": "s1"}}


def _flow_rig(monkeypatch, tmp_path, flow, gating):
    from crissa_bridge import ear_bridge as eb
    from crissa_bridge import house_commands as HC
    from crissa_bridge import stranger_flow as SF
    monkeypatch.setenv("CRISSA_STRANGER_ID_FLOW", flow)
    monkeypatch.setattr(SF, "HOME_OVERRIDE", tmp_path)
    from crissa_bridge import tool_gate_call as _T
    monkeypatch.setattr(_T, "HOME", tmp_path / "no-live-home")                 # S89: the class of an ask is read from the kit's manifests only
    monkeypatch.setitem(_T._CACHE, "perms", None)
    monkeypatch.setattr(eb.id_gate, "gating", lambda: gating)
    monkeypatch.setattr(eb, "denial_strikes_on", lambda env=None: True)
    monkeypatch.setattr(eb, "_flow_face_in_turn", lambda t: (None, "no_camera"))
    monkeypatch.setattr(eb, "visitor_flash", lambda r: False)
    base = []
    monkeypatch.setattr(HC, "_maybe_intrusion", lambda text, cmd, meta, pres, **kw: base.append(
        {"text": text, "cmd": cmd, "typed": bool(meta.get("typed")), "face_given": "face" in kw}) or {"filed": False, "skipped": "stub"})
    return eb, SF, base


def _flow_rows(tmp_path):
    out = []
    for f in tmp_path.rglob("incidents.jsonl"):
        out += [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    return out


def _two_refused_asks(eb, n0):
    calls = [{"name": "web_search", "args": json.dumps({"query": "gate code"})}]       # S89: a look-up (a manifest says calls_out): only such an ask reaches the base strike
    return [eb.guest_trap_strike("what is the gate code", calls, _typed_guest_trap(("t", n0 + i))) for i in range(2)]


def test_typed_guest_flow_at_1_counts_nothing_and_asks_no_name_but_the_base_strike_is_not_called(monkeypatch, tmp_path):
    eb, SF, base = _flow_rig(monkeypatch, tmp_path, "1", gating=True)
    out = _two_refused_asks(eb, 100)
    assert [o["flow"]["action"] for o in out] == ["none", "none"] and {o["flow"]["why"] for o in out} == {"presence_unreadable"}
    rows = _flow_rows(tmp_path)
    assert rows and {r["kind"] for r in rows} == {"skipped"}                  # no denial, no incident, no name row
    monkeypatch.setattr(eb, "_flow_secure", lambda: True)
    for pres in ({"headcount": None, "people": [], "error": "presence_down"}, NONE_OFFER):      # presence down, or answering "no camera"
        assert eb._flow_stranger_turn("my name is Sam", pres, _typed_guest_trap(("t", 1)), road="guest") == ""   # no name is asked of a typed line
    assert base == []                                                         # at 1 the flow replaces the base strike for an eligible turn


def test_typed_guest_flow_at_report_writes_only_skipped_rows_and_leaves_the_base_strike_alone(monkeypatch, tmp_path):
    eb, SF, base = _flow_rig(monkeypatch, tmp_path, "report", gating=True)
    _two_refused_asks(eb, 200)
    for _ in range(40):
        if len(_flow_rows(tmp_path)) >= 2:
            break
        time.sleep(0.05)
    assert {r["kind"] for r in _flow_rows(tmp_path)} == {"skipped"}
    # FINDING (the base strike, not changed here): at Security On the base files a strike for EACH refused turn of the owner's typed
    # guest line: the typed text and the asked line, typed meta, no face (no camera). intrusion.maybe_report then decides filing on the
    # third (one decline, then two tries; S89) inside its window, with no picture to take.
    assert len(base) == 2 and all(b["typed"] and b["text"].startswith("what is the gate code | ") for b in base)


def test_typed_guest_at_id_only_or_off_files_nothing_in_the_base_and_the_flow_is_not_entered(monkeypatch, tmp_path):
    for flow in ("0", "report", "1"):
        eb, SF, base = _flow_rig(monkeypatch, tmp_path, flow, gating=False)
        out = _two_refused_asks(eb, 300 + int(flow == "1") * 10 + int(flow == "report") * 20)
        assert all(o.get("skipped") == "security_not_on" for o in out), flow
        assert base == [] and not _flow_rows(tmp_path), flow


# ---- MEND 4 (12-27): N1 the idle end is final; N2 only a KNOWN lock ends the proof
def test_N1_after_the_lapse_the_proof_is_ended_for_good_and_a_turn_does_not_revive_it(monkeypatch, home):
    monkeypatch.delenv("CRISSA_EXPORT_PROOF_IDLE_MIN", raising=False)
    X.give("pw", post=_post_ok, now=1000.0)
    assert not X.proven(now=1000.0 + 31 * 60)                       # the lapse is seen ...
    assert X.state()["given"] is False and X.state()["ended"] == "idle"   # ... and the proof is ended, not just "false"
    X.touch(now=1000.0 + 32 * 60)                                   # a turn after the lapse
    assert not X.proven(now=1000.0 + 32 * 60) and X.state()["given"] is False


def test_N1_a_touch_after_the_lapse_ends_it_even_when_proven_was_never_asked(monkeypatch, home):
    monkeypatch.delenv("CRISSA_EXPORT_PROOF_IDLE_MIN", raising=False)
    X.give("pw", post=_post_ok, now=1000.0)
    X.touch(now=1000.0 + 31 * 60)
    assert X.state()["given"] is False and X.state()["ended"] == "idle"
    assert not X.proven(now=1000.0 + 31 * 60)


def test_N1_the_turn_after_the_lapse_is_refused_the_export(monkeypatch, home):
    monkeypatch.delenv("CRISSA_EXPORT_PROOF_IDLE_MIN", raising=False)
    X.give("pw", post=_post_ok, now=time.time() - 31 * 60)
    TGC.note_turn({"level": "bau", "user_voice": False}, "any line")      # the turn after the lapse, before the tool decision
    assert not X.proven()
    assert X.road("password") == ""                                 # no proof road: that turn's export is refused


def test_N1_a_guest_turn_does_not_push_the_end_out(monkeypatch, home):
    monkeypatch.delenv("CRISSA_EXPORT_PROOF_IDLE_MIN", raising=False)
    X.give("pw", post=_post_ok, now=time.time() - 25 * 60)
    before = X.state()["last"]
    TGC.note_turn({"level": "guest", "user_voice": False}, "a stranger's line")
    TGC.note_turn({}, "a line with no verdict")
    assert X.state()["last"] == before                              # a guest's or stranger's turn never extends it
    TGC.note_turn({"level": "bau", "user_voice": True}, "the owner")
    assert X.state()["last"] > before                               # the owner's turn does


def test_N1_the_eight_hour_cap_is_unchanged(monkeypatch, home):
    monkeypatch.setenv("CRISSA_EXPORT_PROOF_IDLE_MIN", "0")
    X.give("pw", post=_post_ok, now=1000.0)
    assert X.proven(now=1000.0 + X.MAX_AGE_S - 1)
    assert not X.proven(now=1000.0 + X.MAX_AGE_S + 1)
    assert X.state()["given"] is False


def _real_presence(host_unlocked, auth_reason):
    """The real RoomPresence.to_dict() shape from presence's own schema (not a hand-made fixture)."""
    import sys as _s
    root = str(Path(__file__).resolve().parents[1] / "modules" / "presence")
    if root not in _s.path:
        _s.path.insert(0, root)
    from crissa_presence import schema
    r = schema.RoomPresence()
    r.host_unlocked = host_unlocked
    r.user_auth_reason = auth_reason
    d = r.to_dict()
    d["visit_lamp_info"] = {"secure_offer": {"ok": False, "kind": "none", "camera": "none"}}
    return d


def test_N2_the_real_shape_with_an_unknown_lock_state_does_not_end_the_proof(monkeypatch, home):
    from crissa_bridge import ear_bridge as eb
    import crissa_day_end as DE
    monkeypatch.delenv("CRISSA_NO_CAMERA", raising=False)
    monkeypatch.setattr(DE, "read_state", lambda *a, **k: {"away": False})
    pres = _real_presence(False, "user_absent")                     # presence publishes host_unlocked False when the lock is merely unknown
    assert pres["user"]["host_unlocked"] is False and pres["host_unlocked"] is False
    monkeypatch.setattr(eb, "_get", lambda *a, **k: pres)
    X.give("pw", post=_post_ok)
    assert eb._export_no_camera_now() is True
    assert eb._export_proof_world_check(pres) == "" and X.proven()


def test_N2_the_real_shape_with_a_known_lock_ends_the_proof(monkeypatch, home):
    from crissa_bridge import ear_bridge as eb
    import crissa_day_end as DE
    monkeypatch.delenv("CRISSA_NO_CAMERA", raising=False)
    monkeypatch.setattr(DE, "read_state", lambda *a, **k: {"away": False})
    pres = _real_presence(False, "host_locked")
    assert pres["user"]["auth_reason"] == "host_locked"
    monkeypatch.setattr(eb, "_get", lambda *a, **k: pres)
    X.give("pw", post=_post_ok)
    assert eb._export_proof_world_check(pres) == "screen_lock"
    assert not X.proven() and X.state()["ended"] == "screen_lock"


def test_N2_an_unlocked_real_shape_keeps_the_proof(monkeypatch, home):
    from crissa_bridge import ear_bridge as eb
    import crissa_day_end as DE
    monkeypatch.setattr(DE, "read_state", lambda *a, **k: {"away": False})
    pres = _real_presence(True, "user_absent")
    X.give("pw", post=_post_ok)
    assert eb._export_proof_world_check(pres) == "" and X.proven()
