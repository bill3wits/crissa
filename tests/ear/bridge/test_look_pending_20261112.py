"""The ear's "a look is in flight" mark covers the aim only (the User 2026-11-12: "swivel camera that BAU requires
constant facefinder ID mode during conversation").

11-12 04:51-05:01: the ear stamped every turn of the open conversation pending_look (the mark ran from the session's
open to its drop), so user_mode read his live face as not fresh on all 57 turns and the face never decided, while the
visor re-read it every ~2 s (face age 0-2 s on the 15 turns the look held). Kill CRISSA_LOOK_PENDING_FOLLOWS_PRESENCE=0."""
from __future__ import annotations

import importlib
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "lib"))

# The 15 turns of 11-12 04:51:38-04:54:17 while the look held: (his face sim, face age s, his voice sim), from
# ~/.crissa/logs/ear-bridge.jsonl dispatch user_auth.
HELD_1112 = [(0.589, 1.11, 0.586), (0.524, 1.7, 0.48), (0.498, 0.01, 0.526), (0.435, 1.9, 0.526), (0.435, 0.85, 0.61),
             (0.561, 1.95, 0.349), (0.536, 0.25, 0.585), (0.647, 0.01, 0.519), (0.647, 1.5, 0.525),
             (0.467, 0.01, 0.525), (0.467, 1.98, 0.533), (0.468, 1.15, 0.558), (0.489, 0.31, 0.571),
             (0.492, 1.36, 0.581), (0.557, 0.01, 0.581)]


def _eb():
    return importlib.import_module("crissa_bridge.ear_bridge")


def _presence(sim, age, *, f2f=True, pending=False, session_held=True):
    return {
        "f2f": f2f,
        "face": {"ok": True, "ts": time.time() - age, "age_s": age, "source": "visor", "n_faces": 1,
                 "faces": [{"name": "sam", "sim": sim}], "names": {"sam": sim}, "locked": None,
                 "f2f": f2f, "pending_look": pending},
        "user": {"session_held": session_held},
        "user_auth": True,
    }


def test_no_conversation_no_mark(monkeypatch):
    eb = _eb()
    monkeypatch.setitem(eb.__dict__, "_session_looking", False)
    assert eb._look_pending({}) is False


def test_mark_holds_through_the_aim(monkeypatch):
    eb = _eb()
    monkeypatch.setitem(eb.__dict__, "_session_looking", True)
    monkeypatch.setitem(eb.__dict__, "_session_look_at", time.time() - 1.0)
    # presence has not started the look yet (no f2f): the ear's mark stands
    assert eb._look_pending(_presence(0.6, 9.0, f2f=False)) is True
    assert eb._mark_look_pending(_presence(0.6, 9.0, f2f=False))["pending_look"] is True


def test_presence_landed_ends_the_mark_at_once(monkeypatch):
    eb = _eb()
    monkeypatch.setitem(eb.__dict__, "_session_looking", True)
    monkeypatch.setitem(eb.__dict__, "_session_look_at", time.time() - 1.0)
    p = _presence(0.6, 0.5, f2f=True, pending=False)
    assert eb._look_pending(p) is False
    assert "pending_look" not in eb._mark_look_pending({"f2f": True, "face": {"f2f": True, "pending_look": False}})


def test_mark_ends_after_the_grace_whatever_presence_says(monkeypatch):
    eb = _eb()
    monkeypatch.setitem(eb.__dict__, "_session_looking", True)
    monkeypatch.setitem(eb.__dict__, "_session_look_at", time.time() - eb.LOOK_PENDING_GRACE_S - 1.0)
    assert eb._look_pending(_presence(0.6, 0.5, f2f=False)) is False
    # presence's own in-flight reading still counts
    assert eb._look_pending({"face": {"pending_look": True}}) is False   # not f2f: the ear's mark is off; user_mode reads presence's own


def test_kill_switch_is_the_whole_session_mark(monkeypatch):
    eb = _eb()
    monkeypatch.setenv("CRISSA_LOOK_PENDING_FOLLOWS_PRESENCE", "0")
    monkeypatch.setitem(eb.__dict__, "_session_looking", True)
    monkeypatch.setitem(eb.__dict__, "_session_look_at", time.time() - 600.0)
    assert eb._look_pending(_presence(0.6, 0.5)) is True


def test_every_turn_site_uses_the_helper():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text(encoding="utf-8")
    assert 'look_pending=bool(globals().get("_session_looking"))' not in src
    assert 'presence["pending_look"] = True\n' in src           # only inside _mark_look_pending
    assert src.count('presence["pending_look"] = True') == 1


def _um(monkeypatch):
    um = importlib.import_module("crissa_bridge.user_mode")
    monkeypatch.setattr(um, "ORACLE_FACE_WINS", True)
    monkeypatch.setattr(um, "load_house_mode", lambda force=False: {"mode": "user_auth_only", "user_id": "sam"})
    monkeypatch.setattr(um, "_secure_held", lambda p: False, raising=False)
    return um


def test_replay_1112_the_face_now_reads_live_on_every_held_turn(monkeypatch):
    """11-12 replay: before, every held turn read "a look is in flight"; now the face is live on all 15 (A from his
    face, the look's floor), and it DECIDES (oracle_face, the 0.60 bar) on the 2 at 0.647."""
    um = _um(monkeypatch)
    monkeypatch.setattr(um, "ORACLE_FACE_MIN", 0.60)              # the bar this replay was written at (0.45 since: face-bar-045)
    stamp = {"source": "voice_emb", "person_id": "sam"}
    before, live, decided = 0, 0, 0
    for sim, age, voice in HELD_1112:
        st = dict(stamp, voice_emb_sim=voice)
        marked = dict(_presence(sim, age), pending_look=True)     # what the ear's whole-session mark sent
        old = um.evaluate_turn(marked, st, look_pending=True)
        assert old["oracle_face"] is False and "in flight" in str(old.get("face_why"))
        before += 1
        new = um.evaluate_turn(_presence(sim, age), st, look_pending=False)
        lv, _s, fresh = um._live_face_user(_presence(sim, age), "sam")
        live += int(lv and fresh)
        decided += int(bool(new["oracle_face"]))
        assert new["level"] == "bau"                       # every held turn answered as him
    assert before == 15 and live == 15 and decided == 2


# ---- a held turn is shown and said once (the User 2026-11-12) -------------------------------------------------------
def test_held_turn_is_shown_every_time_and_said_once(monkeypatch):
    eb = _eb()
    noted, said = [], []
    monkeypatch.setattr(eb.heard_roll, "note", lambda who, text, why, **k: noted.append((who, text, why)))
    monkeypatch.setitem(eb._held_said, "on", False)
    ev = {"auth_reason": "await_voice"}
    assert eb._held_notice("It's our tool call, but.", "sam", ev, speak=said.append) == "said"
    assert eb._held_notice("We were considering.", "sam", ev, speak=said.append) == "shown"
    assert said == [eb.HELD_SAY]
    assert [n[2] for n in noted] == ["not sent - not sure that was you"] * 2


def test_only_a_held_turn_gets_the_notice(monkeypatch):
    eb = _eb()
    noted = []
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: noted.append(a))
    assert eb._held_notice("x", "sam", {"auth_reason": "lights_out"}, speak=lambda t: None) == ""
    assert noted == []


def test_held_notice_kill_switch(monkeypatch):
    eb = _eb()
    monkeypatch.setenv("EAR_BRIDGE_HELD_NOTICE", "0")
    assert eb._held_notice("x", "sam", {"auth_reason": "await_voice"}, speak=lambda t: None) == ""


def test_the_session_drop_resets_the_once():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text(encoding="utf-8")
    i = src.index("def drop_session(")
    assert '_held_said["on"] = False' in src[i:i + 900]
    j = src.index('"event": "dispatch_silent"')
    assert "_held_notice(user, pid, ev)" in src[j:j + 400]
