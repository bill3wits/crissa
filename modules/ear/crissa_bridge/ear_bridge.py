#!/usr/bin/env python3
"""Ear bridge — STT → voice lock + auth → Crissa → Cosy.

Anti-berserk:
  - drop turns stamped tts_echo_veto (WeSpeaker vs crissa_her_tts bank)
  - poll via=ear,stt only — Argus door prose stays on omni, not wake
  - one in-flight Crissa call; coalesce follow-ups
  - no STT mute timer — mouth identity is an embedding, not a clock
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from difflib import SequenceMatcher

from . import own_voice
from . import id_gate                         # round 17: the Security setting (On / ID-only / Off)
from . import callouts, connect, thinking
from . import cancels, heard_roll, over_line   # round 15: the cancel record, the heard roll, said over her line
from . import think_gate                       # 11-25: <home>/run/brain-busy.json while her brain thinks (dark)
try:
    from . import crissa_procgroup as _PG      # the pack's vendored copy (the manifest's `vendor`)
except ImportError:                            # the source tree keeps it in lib/
    import sys as _sys_pg
    _sys_pg.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "lib"))
    import crissa_procgroup as _PG
from . import brain_signal                    # b30 12-18: brain starting / done to the drawing service
from . import card_plan                        # b30 S1: turn events to the drawing service's card report (report only)
from . import consider                         # step 3 (2026-11-12): her short think before she answers, REPORT-ONLY
from . import reasoning_first                  # build 26: side-ask prefix + main-turn reasoning cap, both dark
from . import empty_reply                     # b31 12-24: the empty-reply line, cured cause by cause (CRISSA_EMPTY_REPLY_CURES)
from . import deliverable_shown                # b31 12-27 (CRISSA_DELIVERABLE_SHOWN): the kit puts the finished sheet or memo on the display; the reply's shape is measured
from . import display_truth                   # b31 12-27: the bridge's own notes are not his words; the sheet's facts (CRISSA_DISPLAY_TRUTH)
from . import quiet_state                     # b30 F1: when background brain work may start (CRISSA_QUIET_START)
from . import spoken_source                 # b30 12-22: a spoken source is named by its publication alone (EAR_BRIDGE_SPOKEN_SOURCE_NAME)
from . import held_over                      # 12-15: what he said over her that took no turn (visibility only)
from . import cut_rework                     # b30 12-17: the rework of a cut answer (his 'add it to her next reply')
from . import after_end                      # b30 12-17: after the end she still has ears (his 'is that to me?')
from . import held_act                       # build 30: words judged to her over a reading are taken at her next sentence end
from . import continuation_yield              # build 30: his continuation over her first seconds is the rest of his turn
from . import mic_hold                        # build 30: a voice over her answer holds her at the ear's first frame
from . import mouth_pause                     # build 30 12-18: the hold pauses her voice, the turn's work goes on (dark)
from . import wind_down                       # build 30 12-22: a sustained, loud-enough voice winds her down (report by default)
from . import announce_yield                  # b30 12-21: every line she speaks by herself obeys the mic (EAR_BRIDGE_MIC_ANNOUNCE_SCOPE)
from . import judge_facts                     # b30 step B1 12-23: what the bridge knows at a 'to me?' ask, logged (EAR_BRIDGE_JUDGE_FACTS)
from . import own_verdict                     # b30 12-22: the ear's one own-voice verdict on a pickup over her line (EAR_OWN_VERDICT, report)
from . import asked_answered                  # b31 K1: a short reply right after Crissa's own question is its answer (EAR_BRIDGE_ASKED_ANSWERED, report)
from . import echo_line                       # b31 M3: Crissa's own sound coming back (EAR_BRIDGE_OVER_LINE_ECHO, report)
from . import who_addressed                   # b31 K1: who the words over a line were said to, for the judge (EAR_BRIDGE_OVER_LINE_WHO, report)
from . import sentence_yield                  # build 30 12-19: a sentence of her answer is not started over his voice (report)
from . import barge as asr_barge               # round 17: the first word over her line cuts her (crissa_ear/barge.py)
from .home import HOME, EAR, pack_script
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .house_commands import (
    command_may_execute,
    match_control,
    pending_phase,
    try_handle_utterance,
)
from .ttfs import (
    _clause_number_on,
    first_speakable_clause,
    rest_after_clause,
    sse_delta_text,
    spoken_from_reply,
)
from .hear_gate import classify_hear, is_scratch, is_user_pid, media_turn, wake_media
from .hear_gate import apply_join_speaker, join_least_trust_on   # round 46: a joined ask keeps its least-trusted voice
from .user_mode import (
    GUEST_SYSTEM,
    guest_system,
    prompt_clean_on,
    authed_owner,
    evaluate_turn,
    is_user_auth_only,
    load_house_mode,
    user_id_from_mode,
    user_voice_prints,
)
from .occupancy_llm import chat as occupancy_chat
from .wake import barge_match, her_name_in_text, stop_only, user_near_wake, wake_match
from .wake import name_shown_taken_on, taken_text
from .wake import _NAME as _HER_NAME
from . import team                            # 12-03: her team for background jobs (team.py, CRISSA_TEAM=1)
from . import sheet_down                      # build 26 (mm): his closing line takes her stopped reading's sheet down
from . import speculate                       # round 17: her turn before his is final, her mouth after (speculate.py)
from . import her_words                       # round 18: her reply on the Wall's log as it streams (her_words.py)
from . import rehearsal_fixes                  # build 25 item 24: lead-in rest, unbacked save claim, serving name
from . import runaway                         # 12-03: a reply that repeats one sentence is cut at its first copy (dark)
from . import think_tail                      # build 25: an answer written twice around a stray </think> is said once
from . import wake_answer                     # build 25 (A1): her short answer to her name, at once ('Hey.' / 'Hang on.')
from . import turn_lines                      # build 26 (gg) + (hh): 'Okay. What's up?' after the auth; the working line
from . import wake_state                      # build 26 (jj): 'Hey.' / 'Hang on.' by the grant's state, not at random (dark)
from . import self_tools                      # 12-03: a question about her own tools answered from her tool table (dark)
from . import can_make                        # build 30: one line of what she can make (CRISSA_CAN_MAKE_LINE)
from . import skills                          # build 25: her written skills in her turn; never read aloud (CRISSA_SKILLS=1)
from . import pace                            # way 2 A (11-28, dark): her brain written in bursts kept ahead of her voice
from . import privacy_calls                    # build 29 part Q: the Privacy row (dark, CRISSA_PRIVACY_MODE)
from . import display_call                    # round 26: her display tool on a spoken turn (display_call.py)
from . import tool_round_dedup                # 2026-12-05 fault (ff): a tool round never says her words twice
from . import tool_work                       # 2026-11-29: heads down while a tool round runs (HOUSE_TOOL_WORK_DOWN, dark)
from . import work_warning                    # 2026-11-29: he speaks while she works: the scripted warning (dark)
from . import need_now, priority_line                   # b30 12-23: Tasks says a short line and keeps his words; Speech no line (EAR_BRIDGE_PRIORITY_LINE)
from . import speech_wins_work                # b30 12-23: Speech: his words win over work in hand (EAR_BRIDGE_SPEECH_WINS_WORK)
from . import cut_work_todo                  # b30 12-23: work his words cut is marked unfinished on the to-do (EAR_BRIDGE_CUT_WORK_TODO)
from . import todo_carry                      # 2026-11-27: his whole ask after a tool, and the next turn (dark)
from . import own_tools                       # cut 15: her own tools and recent days (own_tools.py)
from . import tool_markup                     # cut 6: tool-call markup is never spoken (tool_markup.py)
from . import prespeak                        # round 26: the rest of a reply starts while her clause plays
from . import typed_turn                      # build 26 (B3): a typed turn on her own road (typed_turn.py)
from . import guest_traps                     # build 26: a guest's tools are refusing stand-ins (guest_traps.py)
from . import stranger_flow                   # build 31 S84: ask the name, count denials, the plate (CRISSA_STRANGER_ID_FLOW)
from . import public_tools                    # build 26: what a non-User may reach (public_tools.py, dark)
from . import update_item_call                # build 28: the governed update tool (dark); told who is asking on every turn
from . import enquiry_drafts                  # build 29 part Y: enquiry drafts for the owner (CRISSA_ENQUIRY_DRAFTS=1, dark)
from . import local_docs                      # build 29: local PDF/XLSX/DOCX reader (dark); User only
from . import camera_call                     # build 31: room camera still frame (CRISSA_CAMERA_TOOL=1, dark); User only, nothing kept
from . import brain_flags_call                # build 32 §2: allowlisted Easy-mode brain lane flags (CRISSA_PANEL_BRAIN_FLAGS=1, dark)
from . import model_registry_call             # build 32 §3: dynamic model registry (CRISSA_MODELS_REGISTRY=1, dark)
from . import config_change_call              # build 32 §5: switch config proposals (CRISSA_PROPOSE_CONFIG_TOOL=1, dark)
from . import template_fill                   # build 29: bounded template filler (dark); User only
from . import job_facts                       # b30 12-18: the open job's working facts, built by code, in every turn
from . import spoken_trace                    # b30 12-18 (saycheck): a spoken answer's figures are traced before the voice has the rest
from . import office_clean                    # build 29 part Q2: Office keeps no document text on disk (behind CRISSA_PRIVACY_MODE)
from . import job_hold                        # build 29 part S: a document job is not thrown away by more speech (EAR_BRIDGE_JOB_HOLD, dark)
from . import calculate_call                  # build 29: safe local math/finance calculator (dark); User only
from . import practice_deal                   # build 30: an INVENTED practice deal package (Home only); User only
from . import board_call                      # build 29 her working board (CRISSA_BOARD, default 1): one state file, on the sheet and in her prompt
from . import blackboard_call                 # build 30 interactive blackboard (CRISSA_BLACKBOARD=1, dark): spatial dark canvas on the Black Wall
from . import impress_call                    # build 30 G3 (CRISSA_DESKTOP_CONTROL=1, dark): Layer A Impress UNO control + fast stop
from . import file_skill_call                 # build 29 her file skill (CRISSA_FILE_SKILL, dark): new folders / files; User only
from . import job_queue, judge_call           # build 30: a job that outlives a turn (CRISSA_JOB_QUEUE); the judge in the background (CRISSA_JUDGE_BACKGROUND)
from . import review_call                     # build 29 review loop (CRISSA_REVIEW_LOOP): check a DRAFT, write CHECKED; User only
from . import read_from_here                  # b30 12-17: the letter sheet's 'Read from here' reads from that spot
from . import library                         # b30 12-17: her library, bookmark and intake (CRISSA_LIBRARY)
from . import projects                        # b30 12-17: her Projects folders and plans (CRISSA_PROJECTS)
from . import project_current                 # b31 12-24: the current project and its keep-current job (CRISSA_PROJECT_CURRENT)
from . import reading_source                  # build 26: a reading comes from a source (reading_source.py, dark)
from . import prepare_hold                    # 2026-11-24: her first clause prepared while his turn may go on (dark)

# THE SESSION IS ITS SPEAKER'S (the User 2026-10-10, .101: with the 180 s session any speech in the room kept it open and
# was taken as her conversation - test 10's no-wake sentences became `session_utt` minutes after the last wake). A
# follow-up is taken (and extends the session) only when the voice print says it is the speaker who woke her, or the
# words name her. A session opened by an unknown voice takes follow-ups that are unknown too, never another person's.
# Kill EAR_BRIDGE_SESSION_OWNER_ONLY=0.
SESSION_OWNER_ONLY = os.environ.get("EAR_BRIDGE_SESSION_OWNER_ONLY", "1").strip() != "0"
# NO STAMP IS NOT ANOTHER VOICE, AND THE USER TAKES A GUEST'S SESSION (MM, .101 2026-10-11: a question after a bare
# "Hey Crissa" was dropped as session_skip_other). A short turn often has no voice print at all (own_voice `no_emb`),
# so the owner was whatever the short wake was stamped with: a None wake then refused the User's own stamped
# question, and a User wake refused his next unstamped one. Now a turn with no stamp may always follow (it keeps the
# speaker of the turn before it, as a session turn always has), and the User's own voice takes a session that an
# unknown voice (no stamp, or a scratch s<n>) opened. A known other voice is still not her conversation.
# Kill EAR_BRIDGE_SESSION_NONE_FOLLOWS=0 (the 2026-10-10 rule).
SESSION_NONE_FOLLOWS = os.environ.get("EAR_BRIDGE_SESSION_NONE_FOLLOWS", "1").strip() != "0"


def session_follow_ok(owner: str | None, speaker: str | None, text: str, user: str | None = None) -> bool:
    """May this turn continue the open session? Its owner's voice, a turn with no stamp, the User's voice in a
    session an unknown voice opened, or speech that names her. `user`: the User's id (user_mode.user_id_from_mode)."""
    if not SESSION_OWNER_ONLY or not id_gate.gating():   # round 17: ID-only / Off - the person at this computer
        return True
    if _HER_NAME.search(text or ""):
        return True
    if not SESSION_NONE_FOLLOWS:
        if owner:
            return bool(speaker) and speaker == owner
        return not speaker
    if not speaker:
        return True                                  # no stamp: never counted as another voice
    if owner and speaker == owner:
        return True
    return session_takes_owner(owner, speaker, user)


def session_takes_owner(owner: str | None, speaker: str | None, user: str | None) -> bool:
    """Does this turn make the User the session's owner? His own voice, in a session an unknown voice opened."""
    if not (SESSION_OWNER_ONLY and SESSION_NONE_FOLLOWS and speaker and user):
        return False
    return is_user_pid(speaker, user) and (not owner or is_scratch(owner))

# Session lamp for logs / health. Voice ID does not read this.
_hear_session = {"open": False, "ts": 0.0}


def _set_hear_session(open_: bool) -> None:
    _hear_session["open"] = bool(open_)
    _hear_session["ts"] = time.time()
    if not open_:
        held_over.clear()                      # 12-15: his words over her are dropped with the session
        export_no_camera_end("session_end")    # 12-27 S86: the login-password proof of a camera-less computer ends with the session
        id_gate.grace_end("session_end")       # round 20: the face grace lasts only while the session is open
        view_call_reset()                      # round 20: the next session opens on the close view again


def hear_session_open() -> bool:
    return bool(_hear_session.get("open"))

from .settings import port as _port_num, url as _port_url

_STT = (os.environ.get("RAIL_STT_URL") or "").rstrip("/") or _port_url("stt")   # the given ear wins (2026-11-25)
_PRESENCE_BASE = _port_url("presence")
_PLAYER = os.environ.get("CRISSA_PLAYER", _port_url("player")).rstrip("/")
STT_TURNS = os.environ.get("EAR_BRIDGE_TURNS", _STT + "/v1/turns?n=30&via=ear,stt")
STT_HEALTH = os.environ.get("EAR_BRIDGE_STT_HEALTH", _STT + "/health")
STT_VOICE = os.environ.get("EAR_BRIDGE_VOICE_LOCK", _STT + "/v1/house/voice")
PRESENCE = os.environ.get("EAR_BRIDGE_PRESENCE", _PRESENCE_BASE + "/v1/presence")
F2F_URL = os.environ.get(
    "EAR_BRIDGE_F2F",
    (
        PRESENCE[: -len("/v1/presence")] + "/v1/f2f"
        if PRESENCE.rstrip("/").endswith("/v1/presence")
        else _PRESENCE_BASE + "/v1/f2f"
    ),
)
# THE AGENT IS THE CONNECT ENDPOINT (2026-10-09): the house posted to one framework's gateway, read its key
# and persona from the framework's profile folder and named its session header. A pack reads all of that
# from <crissa home>/agent.json through crissa_bridge.connect, at call time, so a change on the Connect page
# reaches the next turn with no restart. Guest chat goes to the same endpoint with no persona and no tools.
# These two stay as names for the handful of places that log them; `_gateway()` is the live read.
CRISSA_URL = connect.endpoint("crissa")["url"]
CRISSA_KEY = connect.endpoint("crissa")["key"]

# The glass: the player serves /v1/screen (what is on the Wall) and /v1/mouth (is a line on the air).
SCREEN_URL = os.environ.get("EAR_BRIDGE_SCREEN", _PLAYER + "/v1/screen")
ACTION_URL = os.environ.get("EAR_BRIDGE_ACTION", _PLAYER + "/v1/action")
# The house's kiosk tab: at a session's end the house asked its home server to navigate the browser tab back to the
# Wall ("kiosk_wall"). A Crissa Wall has no kiosk to move - the desk Wall and the /wall page ARE the glass, and the
# player answers /v1/action only while Init runs - so the call 404'd at every session end (.101, 2026-10-10, with
# --no-desk and with the desk). It is made only where a kiosk is named: EAR_BRIDGE_ACTION set, or
# EAR_BRIDGE_WALL_HOME=1; a 404 from it is "no kiosk here", logged once, quietly.
WALL_HOME = (os.environ.get("EAR_BRIDGE_WALL_HOME", "1" if os.environ.get("EAR_BRIDGE_ACTION") else "0")
             .strip().lower() in ("1", "true", "yes", "on"))
_wall_home_absent = {"said": False}
# The mouth: is a line on the air right now from ANY spawner (the Composer's /v1/say, the player, this
# bridge)? `_speaking` only knows this bridge's own lines, so a Composer line at tts_sim 0.81 passed the
# echo gate as "idle_mouth" and hit the wall as a STRANGER with garbled words (the User 2026-09-11 "wrong
# words totally"). Fail open (False) when the player is away.
MOUTH_URL = os.environ.get("EAR_BRIDGE_MOUTH", _PLAYER + "/v1/mouth")
_HOUSE_AIR_CACHE = {"t": 0.0, "on": False}


def house_mouth_on_air(now: float | None = None, tail_s: float = 8.0, lead_s: float = 0.3) -> bool:
    """True inside [air_at − lead, air_until + tail] as the wall's /v1/mouth reports it.

    tail 8 s, not 0.6: the STT turn lands seconds after the line ends (measured
    2026-09-11: a 0.71 tts_sim Composer line still passed with a 0.6 s tail).
    The gate also needs is_mouth_echo (voice similarity), so his own words
    right after her line are not eaten by this window."""
    now = time.time() if now is None else float(now)
    if now - _HOUSE_AIR_CACHE["t"] < 0.4:
        return bool(_HOUSE_AIR_CACHE["on"])
    on = False
    try:
        m = _get(MOUTH_URL, timeout=0.6) or {}
        air_at = m.get("air_at")
        if air_at is not None:
            until = m.get("air_until")
            on = (float(air_at) - lead_s) <= now and (until is None or now <= float(until) + tail_s)
    except Exception:  # noqa: BLE001
        on = False
    _HOUSE_AIR_CACHE["t"] = now
    _HOUSE_AIR_CACHE["on"] = on
    return on
DOC_WINDOW = Path(os.environ.get("EAR_BRIDGE_DOC_WINDOW", str(pack_script("doc-window.sh"))))

# Her mouth is the pack's own speaker (scripts/house-speak.py ships in the player package).
HOUSE_SPEAK = Path(os.environ.get("HOUSE_SPEAK", str(pack_script("house-speak.py"))))
# HER LINES RUN ON THIS BRIDGE'S PYTHON, NOT ON WHATEVER `python3` THE PATH FINDS (2026-10-13, round 17 on .101: the
# bridge runs on the ear's env, Python 3.12.15; that machine's system python3 is 3.14.4). The player's own lines
# (the tester, Setup) run house-speak on the player's interpreter (house-conductor: sys.executable); a reply ran on
# another one, whose pipe buffer is 131072 bytes against 3.12's 4096 (scripts/house-speak.py now flushes every write,
# so that alone no longer moves her voice) and whose packages are that machine's own (house-speak's lip clock,
# lib/mouth_timing, needs numpy; the ear's env carries it). EAR_BRIDGE_SPEAK_PYTHON names another; `python3` puts
# the PATH lookup back.
SPEAK_PYTHON = os.environ.get("EAR_BRIDGE_SPEAK_PYTHON", "").strip() or sys.executable or "python3"
CONDUCTOR_CUE = os.environ.get("EAR_BRIDGE_CONDUCTOR_CUE", _PLAYER + "/v1/cue")
CONDUCTOR_STATE = os.environ.get("EAR_BRIDGE_CONDUCTOR_STATE", _PLAYER + "/v1/state")
CONDUCTOR_VOCATIVE = os.environ.get("EAR_BRIDGE_CONDUCTOR_VOCATIVE", _PLAYER + "/v1/vocative")
CONDUCTOR_GREET_CANCEL = os.environ.get("EAR_BRIDGE_CONDUCTOR_GREET_CANCEL", _PLAYER + "/v1/greet-cancel")
# (build 29 part I-4) THE READY NOTICE: a line of room speech that is NOT addressed to her is told to the player, send-only, so that after a
# quiet gap she can be ready for a few seconds (no flourish, up from heads-down). It opens no turn, changes no gate and reads nothing back;
# a daemon thread posts it with a 1 s limit and every error is dropped. Kill EAR_BRIDGE_READY_NOTICE=0 (and the player's own HOUSE_LIFT_READY=0).
CONDUCTOR_READY = os.environ.get("EAR_BRIDGE_CONDUCTOR_READY", _PLAYER + "/v1/ready")
READY_NOTICE = os.environ.get("EAR_BRIDGE_READY_NOTICE", "1").strip().lower() not in ("0", "off", "false", "no")


def ready_notice(url: str | None = None, post=None) -> None:
    """Tell the player, send-only and off the ear's own thread, that room speech not meant for her was heard."""
    def _go() -> None:
        try:
            (post or _post_json)(url or CONDUCTOR_READY, {"by": "ear"}, timeout=1.0)
        except Exception:  # noqa: BLE001 - never in the ear's way
            pass
    threading.Thread(target=_go, name="ear-bridge-ready", daemon=True).start()

# THE CLOSE VIEW IS THE CONNECTION (round 20, the User 2026-10-14: "close view looks phenominal but i think we want it to
# be the quick connect screen. She is too busy for f2f on a longer call. No switchback from mutitasking. Close will be
# only for initial connection screen"). The wake's close-up (cue_user_talk) is the connection screen. Once she starts on
# his request (dispatch: a real turn, not a resume), she moves to the multitasking view - the player's /v1/ft-desk, the
# same move a tool call makes on the house - no sooner than CLOSE_CONNECT_MIN_S after the close-up began, and stays
# there for the rest of the call: a name-call inside the same session is answered where she is, never a new close-up.
# The session's end resets it (_set_hear_session), so the next wake opens close again. On a turn with no close-up the
# player's answer is "skipped" and nothing moves. Kill EAR_BRIDGE_CLOSE_CONNECT_ONLY=0 (round 19: close until a tool).
CLOSE_CONNECT_ONLY = os.environ.get("EAR_BRIDGE_CLOSE_CONNECT_ONLY", "1").strip().lower() not in ("0", "off", "false", "no")
CLOSE_CONNECT_MIN_S = float(os.environ.get("EAR_BRIDGE_CLOSE_CONNECT_MIN_S", "2.0") or 0)
CONDUCTOR_FT_DESK = os.environ.get("EAR_BRIDGE_CONDUCTOR_FT_DESK", _PLAYER + "/v1/ft-desk")
# HEADS DOWN WHILE SHE WORKS A TOOL (2026-11-29, tool_work.py): the player's /v1/tool-work, told DOWN once a tool call has
# started and her lead-in is said, UP when the answer comes, the turn ends or he speaks. Dark: HOUSE_TOOL_WORK_DOWN=1.
CONDUCTOR_TOOL_WORK = os.environ.get("EAR_BRIDGE_CONDUCTOR_TOOL_WORK", _PLAYER + "/v1/tool-work")
tool_work.configure(lambda: tool_work.Turn(post=lambda b: _post_json(CONDUCTOR_TOOL_WORK, b, timeout=2.0),
                                           hearing=lambda: ear_still_hearing(), log=lambda ev: _log(ev),
                                           air=lambda: _mouth_air_at(),   # W1: the player's /v1/mouth air_at
                                           heard=lambda why: stall_end(why, by="tool work"),
                                           blocked=lambda: work_warning.STATE.listening(),   # no DOWN while she warns
                                           is_user=lambda: _is_identified_user()))               # the job hold: the User only
def _is_identified_user() -> bool:
    """(CRISSA_JOB_AT_SCREEN) the asker is the identified User: the document tools' own check (a guest never gets the hold)."""
    from . import local_docs
    return bool(local_docs._is_user())


# THE WORKING LINE IN A TOOL CALL (build 26 (hh), turn_lines.py; dark: EAR_BRIDGE_TOOL_WORKING_LINE=1)
turn_lines.configure(speak=lambda line, tok, gw: _speak_working_line(line, tok, gw),
                     hearing=lambda: ear_still_hearing() or user_speaking_now(),
                     busy=lambda: bool(_speaking or _speak_proc is not None or _speak_lock.locked()),
                     cancelled=lambda tok: _cancel_token != tok, blocked=lambda: work_warning.STATE.listening(),
                     log=lambda ev: _log(ev), lines=lambda: turn_lines.working_lines(_talk_cfg()))
# A STALL IN FLIGHT ENDS WHEN HE SPEAKS (2026-11-29, build 23's wait bridge; integrator for foreman ff). house-speak asks the
# player for a short stall clip at a piece boundary (HOUSE_SPEAK_STALL_POST -> POST /v1/stall {need_s, line}); the player
# has no fresh signal that the owner is speaking, so the bridge ends it wherever it learns he speaks: the heads-down turn's
# hearing poll (the point that already sends her UP for the tool move), the ear's first word (/v1/barge phase cut, whether
# or not it may cut her line) and a heard turn whose words reach her. One POST {"op": "end", "why": "he speaks"} on a short
# timeout, off the caller's thread, at most one per STALL_END_DEBOUNCE_S (one utterance), errors swallowed and logged.
# Dark: EAR_BRIDGE_STALL_END=1 (default 0 = today: nothing posted). The player's URL: EAR_BRIDGE_CONDUCTOR_STALL.
CONDUCTOR_STALL = os.environ.get("EAR_BRIDGE_CONDUCTOR_STALL", _PLAYER + "/v1/stall")
STALL_END_TIMEOUT_S = float(os.environ.get("EAR_BRIDGE_STALL_END_TIMEOUT_S", "0.5") or 0.5)
STALL_END_DEBOUNCE_S = float(os.environ.get("EAR_BRIDGE_STALL_END_DEBOUNCE_S", "1.0") or 0.0)
STALL_END_SPAWN = True
_STALL_END_LAST = {"at": 0.0}


def stall_end_on() -> bool:
    return os.environ.get("EAR_BRIDGE_STALL_END", "0").strip().lower() in ("1", "true", "yes", "on")


def stall_end(why: str = "he speaks", *, by: str = "", spawn: bool | None = None) -> bool:
    """He speaks: a stall in flight on the player ends (back on her plate within its 0.5 s fade). True when a POST was
    sent (or started); False off, or inside the debounce. Never raises: a missing player is logged, nothing more."""
    if not stall_end_on():
        return False
    now = time.time()
    if now - float(_STALL_END_LAST.get("at") or 0.0) < STALL_END_DEBOUNCE_S:
        return False
    _STALL_END_LAST["at"] = now
    body = {"op": "end", "why": str(why or "he speaks"), "by": "bridge: %s" % (by or "?")}

    def _go() -> None:
        try:
            r = _post_json(CONDUCTOR_STALL, body, timeout=STALL_END_TIMEOUT_S) or {}
            ev = {"event": "stall_end", "why": body["why"], "by": body["by"], "playing": r.get("playing"),
                  "last": r.get("last"), "said": r.get("why")}
        except Exception as e:  # noqa: BLE001 - no player, a 404 (its switch off), a timeout: no fault of the ear
            ev = {"event": "stall_end", "why": body["why"], "by": body["by"], "error": type(e).__name__}
        _log(ev)

    if STALL_END_SPAWN if spawn is None else spawn:
        threading.Thread(target=_go, name="stall-end", daemon=True).start()
    else:
        _go()
    return True
# W1 (2026-11-29): which line speak_blocking is saying - her answer (LINE), a callout, or the scripted warning - for the
# heads-down turn (only her answer brings her up at its air) and the warning (only her answer ends her work).
_LINE_KIND = threading.local()


def _line_kind() -> str:
    return getattr(_LINE_KIND, "kind", None) or tool_work.LINE


def _gateway_tool_event() -> None:
    """A gateway's tool event frame (its agent runs the tool; W3): the turn's first tool round. Its stream marks no
    round's end (progress frames come all through a tool), so only the first event of a turn opens a round here."""
    t = tool_work.TURN
    if t is not None and t.rounds == 0:
        t.tool("tool event")
    if work_warning.STATE.rounds == 0:
        work_warning.STATE.tool("tool event")
_CALL_VIEW: dict = {"close_at": 0.0, "moved": False}


def view_call_reset() -> None:
    _CALL_VIEW.update(close_at=0.0, moved=False)


def view_close_opened(now: float | None = None) -> None:
    """The wake's close-up was cued: the call starts on the close view."""
    _CALL_VIEW.update(close_at=time.time() if now is None else float(now), moved=False)


def view_keeps_multitask() -> bool:
    """This call already moved to the multitasking view: a name-call does not bring the close-up back."""
    return CLOSE_CONNECT_ONLY and bool(_CALL_VIEW.get("moved"))


def view_to_multitask(why: str = "request", post=None, sleep=time.sleep, spawn=True) -> bool:
    """She has started on his request: to the multitasking view, once per call (see THE CLOSE VIEW IS THE CONNECTION).
    True when the move was sent now (on a thread unless spawn=False)."""
    if not CLOSE_CONNECT_ONLY or _CALL_VIEW.get("moved"):
        return False
    _CALL_VIEW["moved"] = True
    t0 = float(_CALL_VIEW.get("close_at") or 0.0)
    wait = max(0.0, t0 + CLOSE_CONNECT_MIN_S - time.time()) if t0 else 0.0

    def _go() -> None:
        if wait > 0:
            sleep(wait)
        try:
            r = (post or _post_json)(CONDUCTOR_FT_DESK, {"by": why}, timeout=3.0) or {}
        except Exception as e:  # noqa: BLE001 - a missing player is no fault of the turn
            r = {"error": type(e).__name__}
        _log({"event": "view_multitask", "why": why, "waited_s": round(wait, 2), "dest": r.get("dest"),
              "skipped": r.get("skipped"), "now": r.get("now"), "error": r.get("error")})
    if spawn:
        threading.Thread(target=_go, daemon=True, name="view-multitask").start()
    else:
        _go()
    return True
# THE READING VIEW (the User 2026-10-15 on .101: "I prefer this view over the other reader. Could we make this the
# preferred for reading?"): an ask to read aloud keeps her on the close-up she opened the call on ("close", the default)
# unless the person's preference is "multitask". Read at the moment of the move, so a start costs nothing: env
# EAR_BRIDGE_READING_VIEW, else <home>/reading-view.json {"view": "close"|"multitask"}. Kill: EAR_BRIDGE_READING_VIEW=multitask.
READING_VIEWS = ("close", "multitask", "down")   # (build 27, item 15) "down": a shown reading is read heads-down (read_down)


def reading_view(env=None, home: Path | None = None) -> str:
    env = os.environ if env is None else env
    v = str(env.get("EAR_BRIDGE_READING_VIEW") or "").strip().lower()
    if v not in READING_VIEWS:
        try:
            d = json.loads((Path(home or HOME) / "reading-view.json").read_text(encoding="utf-8"))
            v = str((d or {}).get("view") or "").strip().lower()
        except (OSError, ValueError, AttributeError):
            v = ""
    return v if v in READING_VIEWS else "close"


def view_for_request(user: str, env=None, home: Path | None = None) -> bool:
    """Move to the multitasking view for this request? Not for an ask to read aloud while the preference is close."""
    if read_aloud_ask(user) and reading_view(env, home) == "close":
        _log({"event": "view_kept_close", "why": "reading view: close"})
        return False
    return True


# A HEADS-DOWN READING (build 27, after-26 item 15; dark: the reading view "down", default "close" = nothing here runs): a
# shown reading is read heads-down, her voice over her working film. The player's hold op keeps her there, each piece's
# house-speak gets HOUSE_SPEAK_VOICE_OVER=1, his stop and the reading's end release her. Optional occasional glance up:
# set EAR_BRIDGE_READ_GLANCE_S > 0 (default 0 = no forced pauses at paragraphs; spaced by EAR_BRIDGE_READ_GLANCE_EVERY_S).
# Only while the player answers held AND on a working film: the op off (HOUSE_TOOL_WORK_HOLD), no such film in the library
# or no player = the reading as today.
READ_GLANCE_S = float(os.environ.get("EAR_BRIDGE_READ_GLANCE_S", "0") or 0)        # 0 = no glance: down to the end
READ_GLANCE_EVERY_S = float(os.environ.get("EAR_BRIDGE_READ_GLANCE_EVERY_S", "45.0") or 0)
_READ_DOWN: dict = {"want": False, "on": False, "token": None}


def read_down(on_: bool, why: str = "reading", wait_s: float = 2.0) -> bool:
    """Hold her heads-down for a reading's next piece (True = held on a working film: a voice-over), or release her."""
    was, _READ_DOWN["on"] = _READ_DOWN["on"], False
    r: dict = {}
    try:
        end = time.time() + wait_s
        while on_:                            # asked until the fade down is armed (she may be on the air or landing)
            r = _post_json(CONDUCTOR_TOOL_WORK, {"op": "hold", "by": "reading"}, timeout=2.0) or {}
            if not r.get("held") or (r.get("film") and not r.get("land")) or time.time() >= end:
                break
            time.sleep(0.2)
        _READ_DOWN["on"] = bool(on_ and r.get("held") and r.get("film") and not r.get("land"))
        if (was or r.get("held")) and not _READ_DOWN["on"]:
            _post_json(CONDUCTOR_TOOL_WORK, {"op": "release", "why": why, "by": "reading"}, timeout=2.0)
    except Exception as e:  # noqa: BLE001 - no player, or its route off (404): the reading as today
        r = {"error": type(e).__name__}
    if on_ or was:
        _log({"event": "read_down", "on": _READ_DOWN["on"], "why": why, "film": r.get("film"), "error": r.get("error")})
    if not on_:
        _READ_DOWN["want"] = False
    return _READ_DOWN["on"]


CONDUCTOR_COMMS = os.environ.get("EAR_BRIDGE_CONDUCTOR_COMMS", _PLAYER + "/v1/comms")
CONDUCTOR_HOME = os.environ.get("EAR_BRIDGE_CONDUCTOR_HOME", _PLAYER + "/v1/home")
DISPLAY_TOOL_URL = os.environ.get("EAR_BRIDGE_DISPLAY_TOOL", _PLAYER + "/v1/display-tool")   # round 26
OWN_TOOL_GUARD = os.environ.get("EAR_BRIDGE_OWN_TOOL_GUARD", "1").strip().lower() not in ("0", "false", "no", "off")
# C (2026-11-25): a speculative turn whose tool calls only READ keeps its line before the tool (the draft's clause, held at
# her mouth's gate) and its calls wait for his turn to be final, instead of the whole turn being stopped and asked again.
# A call that writes (remember, add_document) keeps today's rule. Dark: EAR_BRIDGE_SPEC_TOOL_KEEP=1.
SPEC_TOOL_KEEP = os.environ.get("EAR_BRIDGE_SPEC_TOOL_KEEP", "0").strip().lower() in ("1", "true", "yes", "on")
READ_ONLY_TOOLS = ("display", "recall", "read_source", "web_read", "web_search", "web_read_deep")   # the last two: A4 11-27, offered only with their endpoints
# THE MODEL'S REASONING IS NOT THE WALL'S THINKING PULSE (2026-11-10, live on 1.0.12: every reading turn came back empty): EAR_BRIDGE_THINKING is the
# pulse switch (settings.py "thinking", ON in the kit) - cut 6 first read it as the model's reasoning dial, so enable_thinking went True on his box, the ops
# model reasoned 4 s and returned '' (finish length). The model's dial has its own name; the default is False, as it was before cut 6.
AGENT_THINKING = os.environ.get("EAR_BRIDGE_AGENT_THINKING", "0").strip().lower() in ("1", "true", "yes", "on")
OWN_TOOL_ROUNDS = int(os.environ.get("EAR_BRIDGE_OWN_TOOL_ROUNDS", "3") or 0)   # cut 15: asks after a round of her own tools
# HER IN-BETWEEN WORDS (A4 round 2, 2026-11-27, crissa-05 builder): with =1, words she writes in a LATER round of her
# own tools that ends in another tool call are not spoken (her first clause is always kept). Dark: unset / 0 = today.
MIDTEXT_WHOLE = os.environ.get("EAR_BRIDGE_MIDTEXT_WHOLE", "0").strip().lower() in ("1", "true", "yes", "on")
MIDTEXT_HOLD_CHARS = int(os.environ.get("EAR_BRIDGE_MIDTEXT_HOLD_CHARS", "0") or 0)   # 0 = held to the ask's end


def whole_sentences(text: str) -> str:
    """Only the complete sentences of `text` (what follows its last sentence end goes); '' when none is complete."""
    t = (text or "").strip()
    ends = [m.end() for m in re.finditer(r"[.!?][\"')\]\u201d\u2019]*(?=\s|$)", t)]
    return t[: ends[-1]].strip() if ends else ""


def speakable(text: str) -> bool:
    """A line with a letter or a digit in it (". ." is never handed to her voice)."""
    return bool(re.search(r"[^\W_]", text or ""))


TOOL_MIDTEXT_DROP = os.environ.get("EAR_BRIDGE_TOOL_MIDTEXT_DROP", "0").strip().lower() in ("1", "true", "yes", "on")
# A SHOWN READING'S HEAD IS ONLY WHAT SHE SAYS (build 24, crissa-77, gate B of kit 1.0.23 pass 3, 2026-11-28 22:26:28):
# beside the display call her brain wrote '[Spoke while working] "Sure, pulling up Genesis one now."\n</think>' (a thought
# that leaked past its reasoning parser, under a label of its own). It became the head of the reading, the finished reply
# no longer began with the lead-in already on the air, ttfs.rest_after_clause gave "" (rest_empty) and none of the 3,884
# shown characters was read. With this on: a round's words up to its last </think> and a leading [label] are never
# spoken, and a shown reading whose head is not the clause already said goes as an after-tool reply (said whole after
# that clause), so it can never be matched away. Dark: EAR_BRIDGE_SHOWN_READ_HEAD_CLEAN=1.
SHOWN_READ_HEAD_CLEAN = os.environ.get("EAR_BRIDGE_SHOWN_READ_HEAD_CLEAN", "0").strip().lower() in ("1", "true", "yes", "on")
# (77 11-29) EAR_BRIDGE_PACE_AFTER_OWN_TOOL (default 1; acts only with EAR_BRIDGE_PACE=1 AND EAR_BRIDGE_PACE_TOOLS=1):
# the answer after her own tools (web_read, recall), which keeps the tools offered, is paced like the answer after a
# display. 0 = the ask after her own tools is never paced (as 1c37f193a).
PACE_AFTER_OWN_TOOL = os.environ.get("EAR_BRIDGE_PACE_AFTER_OWN_TOOL", "1").strip().lower() not in ("0", "false", "no", "off")
_LEAK_LABEL = re.compile(r"^\s*\[[^\]\n]{1,40}\]\s*")


def leaked_thought_out(text: str) -> str:
    """A round's words with a leaked thought taken out: everything up to the last </think>, then one leading [label]."""
    s = str(text or "")
    if "</think>" in s:
        s = s.rsplit("</think>", 1)[1]
    s = _LEAK_LABEL.sub("", s, count=1)
    return s.strip()


def _starts_with_clause(text: str, clause: str) -> bool:
    want = [c for c in str(clause or "").casefold() if c.isalnum()]
    have = [c for c in str(text or "").casefold() if c.isalnum()]
    return bool(want) and have[:len(want)] == want
# Desk FT lean-in. Vocative-from-work cues wake, not these.
USER_TALK_KEY = "laptop-closeup-eyes-down"
USER_TALK_ENTER = "laptop-closeup-enter"
USER_TALK_ENTER_SEC = 6.04
VOCATIVE_KEY = "wake"
PA_PLAY = Path(os.environ.get("HOUSE_ANNOUNCE_PLAY", str(HOME / "announce-play.json"))).expanduser()
# Voice-Only wall: type replies when the voice is busy/down (the User 2026-08-06).
# auto = try voice then chalk; type = always chalk; voice = voice only
REPLY_MODE = os.environ.get("EAR_BRIDGE_REPLY_MODE", "auto").strip().lower()
# Where a typed reply goes when the voice is down ("" = nowhere: the house chalked on its face shell)
FACE_CHALK = os.environ.get("EAR_BRIDGE_FACE_CHALK", "").rstrip("/")
# The voice service's health ("" = ask nothing: house-speak picks the voice and falls back by itself)
# and the stop that cuts a line on the air: the player's /v1/stop (house-speak's own process is
# killed first; this reaches a line another spawner started).
COSY_HEALTH = os.environ.get("COSY_HEALTH", os.environ.get("EAR_BRIDGE_VOICE_HEALTH", ""))
COSY_ABORT = os.environ.get("COSY_ABORT", os.environ.get("EAR_BRIDGE_VOICE_ABORT", _PLAYER + "/v1/stop"))


def _crissa_voice() -> str:
    """Her voice pin for house-speak (EAR_BRIDGE_CRISSA_VOICE; else "crissa": lib/crissa_tts picks the engine)."""
    return os.environ.get("EAR_BRIDGE_CRISSA_VOICE", "").strip() or "crissa"


CRISSA_VOICE = _crissa_voice()


def _gateway(profile: str) -> dict:
    """HTTP target + mouth pin: the Connect endpoint, read now, for every profile the wake grammar knows.
    The house gave each crew member its own gateway; a pack has one agent, and who was addressed rides in
    the prompt overlay (`_overlay_for`), as a summon always did."""
    p = (profile or "crissa").strip().lower() or "crissa"
    if p == "argus":
        p = "crissa"           # the camera look is Crissa's
    e = connect.endpoint(p)
    if p == "crissa":
        e["voice"] = CRISSA_VOICE
    return e


def _overlay_for(http_profile: str, addressed: str | None) -> str:
    if addressed and prompt_clean_on():
        name = addressed.strip().capitalize()
        return (                                   # 2026-11-29: no board or card to send it with (EAR_BRIDGE_PROMPT_CLEAN)
            f" User addressed {name} by name. You are Crissa, not {name}. "
            "Do not impersonate them or speak as them. "
            f"Say in one sentence that you heard it was for {name}."
        )
    if addressed:
        name = addressed.strip().capitalize()
        who = addressed.strip().lower()
        return (
            f" User addressed {name} by name. You are Crissa, not {name}. "
            "Do not impersonate them or speak as them. "
            "If tools are allowed this turn: file one card on the board for "
            f"{who} with the user's residual ask. "
            f"One spoken sentence that {name} is on it. They log as themselves "
            "and will page you. If tools are locked: say you heard them and "
            "need User voice to send the work."
        )
    if http_profile == "ada":
        return (
            " Free-air via the house ear. You are Ada, board owner — not Crissa. "
            "Speak one or two short sentences. Presence writes are not yours. "
            "Docker consultants only when tools are allowed this turn."
        )
    if http_profile == "argus":
        return (
            " Free-air via the house ear. Argus is gone. You are Crissa. "
            "If they ask about the camera or the room, look yourself. "
            "Do not write occupancy. One or two short sentences."
        )
    return ""


def _target_from_meta(meta: dict) -> tuple[dict, str | None]:
    """Return (gateway, addressed) for this turn.

    summon → Crissa HTTP, addressed = named crew.
    direct ada/argus → their gateway, same ear, User does not switch apps.
    """
    route = str(meta.get("route") or "direct").strip().lower()
    named = str(meta.get("profile") or "crissa").strip().lower() or "crissa"
    addressed = meta.get("addressed")
    if isinstance(addressed, str):
        addressed = addressed.strip().lower() or None
    else:
        addressed = None
    if route == "summon":
        return _gateway("crissa"), addressed or named
    return _gateway(named), None


def _wake_meta(wm: dict, t: dict, session_id: str) -> dict:
    route = str(wm.get("route") or "direct")
    profile = str(wm.get("profile") or "crissa")
    return {
        "kind": wm.get("kind"),
        "person_id": t.get("person_id"),
        "stamp": t.get("stamp"),
        "text": t.get("text"),
        "session_id": session_id,
        "profile": profile,
        "route": route,
        "addressed": profile if route == "summon" else None,
    }
# How often ear-bridge re-polls STT turns. Not random — fixed interval.
# Lower = faster log/dispatch after a turn lands (CPU/HTTP cost rises slightly).
POLL = float(os.environ.get("EAR_BRIDGE_POLL", "0.2"))
# 2026-11-25 (dd's ranked list, item 5; share TRACK-A-first-sound-chain-20261125-09.md): the poll is also when his turn is
# seen landing and when her turn is found final, so each costs up to one POLL. EAR_BRIDGE_POLL_FAST (seconds, dark: 0 =
# today) polls that fast ONLY while it matters: the ear in an utterance or decoding, a turn being gathered, or a
# speculative turn of hers waiting for his to be final. Otherwise POLL as before.
POLL_FAST = float(os.environ.get("EAR_BRIDGE_POLL_FAST", "0") or 0)
_STAMPS: dict = {}                     # 11-25: schedule_dispatch's timings, read by the next dispatch event


def next_poll_s(status: dict | None, gathering: bool, fast: float | None = None, base: float | None = None) -> float:
    """The sleep before the next poll: `fast` while his turn is in play (see POLL_FAST), else `base`."""
    fast = POLL_FAST if fast is None else float(fast)
    base = POLL if base is None else float(base)
    if fast <= 0 or fast >= base:
        return base
    st = status if isinstance(status, dict) else {}
    try:
        spec = speculate.in_flight()
    except Exception:  # noqa: BLE001
        spec = False
    return fast if (gathering or st.get("in_utterance") or st.get("decoding") or spec) else base
# Ear is VAD-endpointed (frame 0.3s + hangover). Turns land as whole utterances.
# Gather stitches residual ask chunks; bare "Zoe." does NOT wait 6s for a
# follow-on (the User 2026-08-12: that BARE_WAKE_SEC hold was deleted).
CHUNK_PERIOD = float(os.environ.get("EAR_BRIDGE_CHUNK_PERIOD", "2.0"))
GATHER_SEC = float(os.environ.get("EAR_BRIDGE_GATHER_SEC", "2.5"))
# Hard ceiling on how far a still-talking the User can push the window out.
GATHER_MAX = float(os.environ.get("EAR_BRIDGE_GATHER_MAX", "9.0"))
# Trailing silence (s) at the end of a block that means "he actually stopped".
TAIL_SILENCE = float(os.environ.get("EAR_BRIDGE_TAIL_SILENCE", "0.25"))
# Quiet needed before dispatching when the block ended cleanly — keeps short
# commands snappy instead of paying the full GATHER_SEC wait.
# This starts the LLM (predict). It is not when Cosy starts.
FLUSH_FAST = float(os.environ.get("EAR_BRIDGE_FLUSH_FAST", "1.2"))
# Quiet after last user speech before Cosy starts a *reply*. TTFS still
# streams the first clause during the wait; paplay holds for this many
# seconds so a thinking pause is not a non-sequitur. Vocative Yeah? uses
# skip_quiet (sit-up already covers). the User 2026-09-15: 2s, keep TEN VAD.
SPEAK_QUIET_SEC = float(os.environ.get("EAR_BRIDGE_SPEAK_QUIET_SEC", "2.0"))
# Cosy argv used to slice at 500 chars — that chopped reports. 4096 tok ≈ 16k chars.
SPEAK_CHARS = int(os.environ.get("EAR_BRIDGE_SPEAK_CHARS", "16000"))
# A LONG ANSWER IS READ IN PIECES (round 14, 2026-10-12, .101: "Cut at 799 of 6667 characters", a Moby-Dick reading
# stopped after 53 s). house-speak cuts any ONE line at its 800-character voice cap (scripts/house-speak.py
# VOICE_TEXT_CAP; the house's own bridge hands it a whole reply and is cut there too), so the bridge hands a long answer
# over a piece at a time, each ending on a sentence (else a word) and at most READ_CHUNK characters, up to SPEAK_CHARS in
# all - the bound the house already had. Between pieces a vocative still stops her (abort_mouth moves the cancel token).
# The size is the talk dial speak.piece_chars (config/crissa-talk.json). Kill EAR_BRIDGE_READ_CHUNK=0 (one line, as before).
def _piece_chars() -> int:
    """The piece size: EAR_BRIDGE_READ_CHUNK, else the talk dial speak.piece_chars (lib/crissa_talk, the speaker's own
    dial, so the bridge and house-speak cut alike), else 760."""
    raw = os.environ.get("EAR_BRIDGE_READ_CHUNK")
    if raw is not None and raw.strip():
        try:
            return int(float(raw))
        except ValueError:
            pass
    try:
        from .home import PACK_ROOT
        import sys as _sys
        lib = str(PACK_ROOT / "lib")
        if lib not in _sys.path:
            _sys.path.insert(0, lib)
        import crissa_talk
        return int(crissa_talk.piece_size())
    except Exception:  # noqa: BLE001 - no talk settings here: the default
        return 760


READ_CHUNK = _piece_chars()
# ... AND READ WHILE IT IS STILL ARRIVING (round 14, .101: "Understood." in 680 ms, then 45 s of silence while the model
# wrote 6,667 characters): once her first clause is said and the answer past it holds READ_ENGAGE characters, the rest
# is read as it streams in - first piece at READ_FIRST characters, then full pieces - and the reply is not sent through
# a revise turn (a follow-up that is not a vocative waits, as behind any line of hers). Kill EAR_BRIDGE_READ_STREAM=0.
READ_STREAM = os.environ.get("EAR_BRIDGE_READ_STREAM", "1").strip().lower() not in ("0", "false", "no", "off")
READ_ENGAGE = int(os.environ.get("EAR_BRIDGE_READ_ENGAGE", "300"))
ABANDON_HELD = os.environ.get("EAR_BRIDGE_ABANDON_HELD", "1").strip().lower() not in ("0", "false", "no", "off")
READ_FIRST = int(os.environ.get("EAR_BRIDGE_READ_FIRST", "240"))
# WHAT SHE SAID IS IN THE NEXT TURN (round 14, .101: "What book was that?" right after a Moby-Dick reading was answered
# with another book). The house's agent keeps each conversation itself (its session header); an endpoint with no
# session header (a plain chat API: xAI, Claude, a local server) remembers nothing, so the bridge sends the last
# HISTORY_TURNS exchanges (4) of the owner's own turns with each question - his words and what she actually said, each
# clipped to HISTORY_MSG_CHARS (600: the User, "she keeps up pretty well when we don't have too much in her context") -
# while the last one is under HISTORY_IDLE_S old. A reading is kept as its opening and where she stopped, so "what book
# was that?" and "go on" have what they need. A guest's turns are never kept or sent. Kill EAR_BRIDGE_HISTORY=0.
HISTORY = os.environ.get("EAR_BRIDGE_HISTORY", "1").strip().lower() not in ("0", "false", "no", "off")
HISTORY_TURNS = int(os.environ.get("EAR_BRIDGE_HISTORY_TURNS", "4"))
HISTORY_IDLE_S = float(os.environ.get("EAR_BRIDGE_HISTORY_IDLE_S", "900"))
HISTORY_MSG_CHARS = int(os.environ.get("EAR_BRIDGE_HISTORY_MSG_CHARS", "600"))
# 15s gap after the last speaker's sentence (him or her) for a tag-on.
# Then session_end (camera home + Speaker None). Wake word to reopen.
# Do not drop mid-dispatch / mid-mouth — Cosy can run longer than this.
# EAR_BRIDGE_LISTEN_SEC is the old unit name; SESSION_SEC wins if both set.
SESSION_SEC = float(
    os.environ.get("EAR_BRIDGE_SESSION_SEC")
    or os.environ.get("EAR_BRIDGE_LISTEN_SEC")
    or "60"
)


def session_idle_should_drop(
    now: float,
    session_until: float,
    *,
    live: bool = False,
    gather: bool = False,
) -> bool:
    """True when the idle clock may close the session.

    Comms Hold is not a freeze: it only made session_until later (idle_sec).
    live is session_live(now); gather is an in-flight gather window.
    """
    if not session_until or now <= session_until:
        return False
    if live or gather:
        return False
    return True
_session_extend_until = 0.0


def session_open_needs_look(was: float, looking: bool) -> bool:
    """Does this spoken turn take the open's camera look? (12-07, his test of 26: 'it has me as Guest ... no FF tried to
    auth me'.) Always at an open (was == 0). Also when the window is open WITHOUT a look: the after-reply extension reopens a
    dropped session (a typed line's reply did), the camera is at home, and the next spoken turn read a 38 s old face stamp.
    Kill EAR_BRIDGE_LOOK_ON_REOPEN=0 = the old rule (a look only when the window opens)."""
    if not was:
        return True
    if os.environ.get("EAR_BRIDGE_LOOK_ON_REOPEN", "1") == "0":
        return False
    return not looking


# Set by POST /v1/session/pause and /v1/session/open (wall chip toggle).
# The poll loop consumes them so hold_session/drop_session stay the only
# open/close. Open is the chip equivalent of a bare wake word — no extra
# utterance required. It does not speak "Here."
_session_pause_req = False
_session_open_req = False
# POST /v1/session/hold {on: true|false}. None = no pending request.
# Consumed in the poll like pause/open. Name is comms_hold everywhere
# (not hold_session, not tool-hold, not hold_flourishes). Hold stops only
# the idle expiry; explicit pause still drop_session, which clears it.
_session_hold_req = None
_comms_hold = False
# Comms Hold is a DURATION, not a freeze (Grok plan 2026-09-09, the User: "Held
# and countdown from 60 min"): while held the quiet window is COMMS_HOLD_SEC
# instead of SESSION_SEC. Speech re-arms it like any session. Both glasses
# draw HELD mm:ss from comms_hold_until (= session_until while held) on
# /health. The idle drop is the same drop_session as BAU and clears the hold.
COMMS_HOLD_SEC = float(
    os.environ.get("EAR_BRIDGE_COMMS_HOLD_SEC")
    or os.environ.get("EAR_BRIDGE_HOLD_SEC")
    or "3600"
)
_session_until_pub = 0.0   # loop mirror of session_until for /health


def idle_sec(comms_hold: bool) -> float:
    """The quiet window: 60 s BAU, 3600 s while Comms Hold is on."""
    return COMMS_HOLD_SEC if comms_hold else SESSION_SEC


# HER QUESTION WAITS FOR THE ANSWER (round 26, .101 2026-10-16: "Looks like you're near Charlotte ... does that sound
# right?" and the session closed 20 s later with his "yes" unheard; the 20 s window caught him three times that morning).
# A reply of hers that ends on a question keeps the session QUESTION_SEC after her voice ends (the 20 s window stays for
# every other reply, the User's own 2026-10-14 call). Kill: EAR_BRIDGE_QUESTION_SEC=0.
QUESTION_SEC = float(os.environ.get("EAR_BRIDGE_QUESTION_SEC", "45") or 0)


def asked_question(said: str) -> bool:
    return str(said or "").rstrip(" \"')\u201d").endswith("?")


def after_reply_sec(said: str, comms_hold: bool) -> float:
    """The quiet window after one of her replies: longer when it asked them something."""
    base = idle_sec(comms_hold)
    _ASKED["open"] = asked_question(said)          # her question waits for an answer (NO REPLY below)
    if QUESTION_SEC > 0 and _ASKED["open"]:
        return max(base, QUESTION_SEC)
    return base


# NO REPLY (round 26, .101 2026-10-16: she asked "What can we do today?", heard nothing, and the session closed in
# silence at 09:31:06; the User: "handle no reply"). When the session ends on a question of hers that no turn answered,
# she says one short line that she is still there and how to reach her, and the log says the same. Never twice for one
# question. Kill: EAR_BRIDGE_NO_REPLY_LINE=0.
_ASKED: dict = {"open": False}
NO_REPLY_ON = os.environ.get("EAR_BRIDGE_NO_REPLY_LINE", "1").strip().lower() not in ("0", "false", "no", "off")


def no_reply_line(name: str = "") -> str:
    """Never her own name aloud (her voice must not wake her); the log line under it names her."""
    return "I didn't hear an answer. I'm here whenever you need me."


def note_turn_answered() -> None:
    _ASKED["open"] = False
    asked_answered.KEPT.answered()              # b31 K1: the kept question has its answer


# A LATE ANSWER STILL COUNTS (round 27, .101 2026-10-16: she asked "What's your favorite thing to do on a sunny day?",
# said her no-reply line 45 s later, and his "Sorry, I do like to go to the beach..." 24 s after that was dropped as
# paused; the User: "it just goes to paused"). For LATE_ANSWER_S after her no-reply line the next turn is heard as in
# the session, once - the reply is clearly to her question - without her name. Kill: EAR_BRIDGE_LATE_ANSWER_S=0.
LATE_ANSWER_S = float(os.environ.get("EAR_BRIDGE_LATE_ANSWER_S", "60") or 0)


def late_answer_open(now: float | None = None) -> bool:
    """True once, within LATE_ANSWER_S of her no-reply line: the turn being heard now answers her question."""
    until = float(_ASKED.get("late_until") or 0.0)
    now = time.time() if now is None else float(now)
    if LATE_ANSWER_S <= 0 or not until or now > until:
        return False
    _ASKED["late_until"] = 0.0
    return True


def say_no_reply(name: str, speak=None) -> str:
    """At a session's end: her line when her question went unanswered ("" when nothing is said)."""
    if not (NO_REPLY_ON and _ASKED.get("open")):
        return ""
    _ASKED["open"] = False
    _ASKED["late_until"] = time.time() + LATE_ANSWER_S
    line = no_reply_line(name)
    threading.Thread(target=(speak or (lambda t: speak_blocking(t, skip_quiet=True))), args=(line,),
                     name="no-reply", daemon=True).start()
    return line
# voice_on() is an HTTP GET and the loop runs at POLL=0.2s. Cache it, and keep
# the edge separately: a Voice toggle must land in PAUSED on the EDGE, not on
# whatever someone happens to say next (the User 2026-08-28).
_voice_cache_val: bool | None = None
_voice_cache_ts = 0.0
# Spoken twin of the wall's LISTENING chip. In-session only — pausing an
# already-paused ear is a no-op, and the wake word is the way back.
_VOICE_PAUSE = re.compile(r"(?i)^\W*(?:voice[\s,\-]*pause|pause[\s,\-]*voice)\W*$")
ECHO_RATIO = float(os.environ.get("EAR_BRIDGE_ECHO_RATIO", "0.55"))
LOG = Path(
    os.environ.get(
        "EAR_BRIDGE_LOG",
        str(HOME / "logs" / "ear-bridge.jsonl"),
    )
).expanduser()
SPEAK_LOG = Path(
    os.environ.get(
        "HOUSE_SPEAK_LOG",
        str(HOME / "logs" / "house-speak.jsonl"),
    )
).expanduser()
TTS_GATE = Path(
    os.environ.get(
        "HOUSE_TTS_GATE",
        str(HOME / "tts-gate.json"),
    )
).expanduser()


def own_voice_gate_paths() -> list[Path]:
    """The gate files that name her lines: this bridge's (TTS_GATE, HOUSE_TTS_GATE when set) and house-speak's
    (`house-tts-gate.json`, lib/audio_sink's name in the state home)."""
    out = [TTS_GATE, HOME / "tts-gate.json", HOME / "house-tts-gate.json"]
    return list(dict.fromkeys(out))          # round 14: house-speak's file is read whatever HOUSE_TTS_GATE names


HOUSE_MEMORY = Path(
    os.environ.get(
        "HOUSE_MEMORY_SCRIPT",
        str(pack_script("house_memory.py")),
    )
).expanduser()

# Free-air overlay only - the agent keeps its own persona (connect.system_prompt). Keep short.
SYSTEM = (
    "Free-air channel: every word is spoken aloud in clear American English only. "
    "Never use Chinese or any other language unless the User explicitly asks for it. "
    "Conversational, contractions, little expression — not a briefing. "
    "No markdown or tool dumps. "
    "Presence: when asked who/how many, state named people first, then unknowns. "
    # the User 2026-08-12: CALLOUT = tool-result info only (hard rule).
    "CALLOUT RULE: When you use any tool this turn, your spoken reply is a "
    "CALLOUT of the tool result only — pure information (counts, names, "
    "states, facts). Lead with the fact. One or two short sentences max. "
    "Forbidden in callouts: tool names, 'I checked', 'board survey complete', "
    "'looking up', 'here is the full picture', walking him through the screen, "
    "or offering to go through details. "
    "Example callout: 'Zero ready, zero running. Twenty-one done today.' "
    "Tools run silently; the callout is the only speech after tools. "
    "Board survey = your board tool; new work = one card on the board, "
    "to the orchestrator unless the user names someone. "
    "Long material: one-line callout + put body on the wall (team_display). "
    "No tool this turn: still answer briefly in plain chat. "
    "FIRST SENTENCE: confirm you understood the ask in one short clause, "
    "then the answer. Cosy starts on that sentence. Do not talk over him. "
    "If he keeps talking after that sentence, do not finish a guess that "
    "no longer matches — the remainder must follow what he actually said. "
    "AUTH: a camera glance (door entry ID) does not drop User AUTH. "
    "Hold it until you cannot find him — not because the frame is empty "
    "or someone else is in the doorway."
)

# HER INSTRUCTIONS WITHOUT THE HOUSE (EAR_BRIDGE_PROMPT_CLEAN=1, 2026-11-29, builder B2 for foreman ff; the owner: "remove
# the house leftovers from her instructions"). SYSTEM above names a board tool, cards, an orchestrator, team_display, the
# wall and Cosy, none of which she has, and its CALLOUT RULE ("Long material: one-line callout + put body on the wall")
# sent "Tell me a story" to the screen 8 times of 10 in the offline replays. On: the same rules in product words, and one
# paragraph that says only what is true of her. Off = SYSTEM byte for byte.
SYSTEM_LANGUAGE = ("Every word you say is spoken aloud, in clear American English only. Never use Chinese or any other "
                   "language unless the User explicitly asks for it. ")
# 12-07 (his: 'a habit we used to have but lost'): when unsure what was asked, or a request seems off (a title that does not
# look like a title), say it back first and wait for his yes. Kill EAR_BRIDGE_SAY_BACK=0.
SAY_BACK_RULE = ("When you are unsure what was asked, or the request seems off (a title that does not look like a title), say it back "
                 "first: \"I think you asked me to ..., is that right?\" and wait for their answer before you do it. ")
if os.environ.get("EAR_BRIDGE_SAY_BACK", "1").strip().lower() not in ("0", "false", "no", "off"):
    SYSTEM_LANGUAGE += SAY_BACK_RULE
SYSTEM_PRESENCE = "Presence: when asked who/how many, state named people first, then unknowns. "
SYSTEM_SPOKEN = (
    "Be conversational, with contractions, not a briefing; no markdown, no tool names, and never read out a raw tool "
    "result. After a "
    "tool, lead with the fact in a sentence or two. When he asks you to tell or explain something, say it aloud "
    "yourself, however long it is; use the sheet only when he asks to see, show or read a text, or when a list or "
    "steps are better read than heard. When he asks you to read a text aloud, %s; the reading is done from the sheet. ")
# (2026-11-29, candidate B's pre-check 09:56:20: "Tell me a story ... lighthouse keeper" asked a third time got "I'm sorry,
# but I can't tell that story." three times running; her two earlier stories sat in her history as "[read aloud: ...]"
# beside the rule above that a text read aloud is FETCHED and never typed by her.) What she makes up is hers to say, every
# time; only an existing text is fetched.
SYSTEM_SPOKEN_OWN = (
    "Be conversational, with contractions, not a briefing; no markdown, no tool names, and never read out a raw tool "
    "result. After a tool, lead with the fact in a sentence or two. When he asks you to tell, make up or explain "
    "something (a story, a poem, an answer), say it aloud yourself in your own words, however long it is and however "
    "often he asks, the same thing again included: it needs no page and no tool. Use the sheet only when he asks to "
    "see, show or read a text, or when a list or steps are better read than heard. When he asks you to read an existing "
    "text aloud (scripture, a book, an article), %s; the reading is done from the sheet. ")
READ_ROUTE_SHOW = "fetch it and show it with one web_read call with show=true (do not repeat the text yourself)"
READ_ROUTE_DISPLAY = "fetch it with web_read and show it with display (what=document)"
SYSTEM_FIRST = (
    "FIRST SENTENCE: confirm you understood the ask in one short clause, then the answer. Your voice starts on that "
    "sentence. Do not talk over him. If he keeps talking after that sentence, do not finish a guess that no longer "
    "matches — the remainder must follow what he actually said. ")
SYSTEM_AUTH = ("AUTH: a camera glance (door entry ID) does not drop User AUTH. Hold it until you cannot find him — not "
               "because the frame is empty or someone else is in the doorway.")


def _desk_say(line: str) -> bool:
    """(the desk) the ONE done line of an on-request pass; False = the next answer to the User carries it. (b31 12-24, CRISSA_DESK_PRIVATE,
    default 1) It is said only while the identified User is in the room, and by the announcer's road every background line uses (it waits
    for quiet and obeys the microphone like an answer line). Off: as built 12-14, said at once when no one is mid-sentence."""
    try:
        from . import desk_round
        if desk_round.private_on():
            if not _mail_user_in_room():
                return False
            _job_announce(line, tag="desk_done")
            return True
        if ear_still_hearing() or user_speaking_now() or _speaking or _speak_proc is not None or _speak_lock.locked():
            return False
        speak_blocking(line, voice=None, chalk_title="crissa")
        return True
    except Exception:  # noqa: BLE001
        return False


def _desk_heard(token, began=None) -> None:
    """(the desk, b31 12-24, CRISSA_DESK_REISSUE_S) an answer of the turn `token`, which began at `began`, reached the User: if that turn's
    request carried the desk's page-ready sentence, the sentence is used up now; until then a request built within about 30 s carries it again
    (a turn cut and sent again used to lose it). One comparison when nothing is carried. Never raises."""
    try:
        from . import desk_round
        desk_round.sentence_heard(turn=token, began=began)
    except Exception:  # noqa: BLE001
        pass


def system_text() -> str:
    """Her turn's system rules: SYSTEM, or with EAR_BRIDGE_PROMPT_CLEAN=1 the same rules without the house.
    (build 29 part Q: with CRISSA_PRIVACY_MODE=1 the Privacy row's lines follow; off, nothing is added.)"""
    from . import desk_round                      # (the desk) the one edit of this file: its once-a-day sentence, and its one speaker
    if desk_round.say_hook is None:
        desk_round.say_hook = _desk_say
    return (_system_rules() + (privacy_calls.prompt_lines() if privacy_calls.on() else "")
            + (" " + file_skill_call.prompt_line() + file_skill_call.matter_line() if file_skill_call.on() else "")
            + desk_round.prompt_line(is_user=file_skill_call._is_user(), turn=_cancel_token))   # (the desk) ONE sentence, once: the page is ready; '' when off / nothing pending / not the User; carried again if this turn is cut before an answer is heard


def _system_rules() -> str:
    if not prompt_clean_on():
        return SYSTEM
    route = READ_ROUTE_SHOW if own_tools.web_read_show_on() else READ_ROUTE_DISPLAY
    own = SYSTEM_SPOKEN_OWN % route
    if own_tools.habit_on():                           # b31 12-27 (CRISSA_SPOKEN_ANSWER_HABIT): the system text and the habit line agree on what is said at length
        own = own.replace("(a story, a poem, an answer)", "(a story or a poem)")
    return (SYSTEM_LANGUAGE + SYSTEM_PRESENCE + own
            + (TOOL_ONLY_THIS_TURN.strip() + " " if TOOL_ONLY_THIS_TURN_ON else "") + SYSTEM_FIRST + SYSTEM_AUTH)


REVISE_SYSTEM = (
    "Free-air channel: every word is spoken aloud in clear American English only. "
    "You already said the first sentence aloud. Do not repeat it. "
    "He kept talking after that sentence. Speak ONLY the corrected remainder. "
    "If the first sentence is now wrong, one short correction then the real "
    "answer. No markdown, no tool dumps, no Chinese."
)

_speak_lock = threading.Lock()
_speaking = False
_SPOKE: dict = {"end": 0.0}                    # step 3 features (2026-11-12): when her last line ended
_TURN_FLAGS: dict = {"resume": False}          # b30 12-17: this dispatch is the resume road's (no words of his)
_TURN_READING: dict = {"token": None, "on": False}   # b30 12-17: the turn on the air is a reading (dispatch notes it)
_TURN_OWN: dict = {"token": None, "owner": False}   # b30 12-23: the turn in flight is the owner's (cut_work_todo)
_LAST_CUT: dict = {"reading": False, "why": "", "at": 0.0}   # b30 12-17: what the last cut stopped


def resume_cut_line_only_on() -> bool:
    """b30 12-17 (14:24:10): the resume road continues the cut line only. Kill EAR_BRIDGE_RESUME_CUT_LINE_ONLY=0."""
    return os.environ.get("EAR_BRIDGE_RESUME_CUT_LINE_ONLY", "1").strip().lower() not in ("0", "false", "no", "off")


def _job_near(now: float | None = None) -> bool:
    """b30 12-17 (after_end.py): a job of hers is running, or its results were kept (it was just reported)."""
    try:
        if job_hold.active(now) or job_hold._REC.get("items") or job_hold._REC.get("fill") or job_hold._REC.get("review"):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        return any(str(j.get("state")) in ("queued", "running") for j in job_queue._all())
    except Exception:  # noqa: BLE001
        return False


def _after_end_open(why: str) -> None:
    """b30 12-17 (after_end.py, EAR_BRIDGE_AFTER_END): the session ended; for 3 minutes his lines are still judged."""
    try:
        if after_end.note_end(time.time(), why):
            _log({"event": "after_end_window", "why": why, "s": after_end.judge_s(), "mode": after_end.mode()})
    except Exception as e:  # noqa: BLE001
        _log({"event": "after_end_error", "where": "open", "error": str(e)[:120]})


def _after_end_hear(t: dict, text: str, now: float, wake: bool) -> str:
    """b30 12-17 (after_end.py): one line heard with the session closed. Returns the reopen's turn ('' = today's road)."""
    try:
        st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
        pid = t.get("person_id") or st.get("person_id") or ""
        r = after_end.hear(text, pid=pid, uid=user_id_from_mode(), now=now, wake=wake, work_open=_job_near(now))
    except Exception as e:  # noqa: BLE001 - never worse than today's skip
        _log({"event": "after_end_error", "where": "hear", "error": str(e)[:120]})
        return ""
    if r.get("act") == "judge":                  # b31 12-29 (EAR_BRIDGE_AFTER_END_BRAIN = 1): the brain says whose the line is
        _after_end_ask(t, text, now, r)
        return ""
    judge = r.pop("judge", None)                 # report: asked beside the word rule, nothing changes
    if judge:
        _after_end_ask(t, text, now, dict(judge, word=r.get("act")))
    return _after_end_act(r, text, pid)


def _this_machine(url: str) -> bool:
    """Does a request to this address stay on this computer? A loopback host, no user@ part, and no proxy in the way."""
    try:
        u = urllib.parse.urlsplit(str(url or ""))
        if "@" in u.netloc or not _guard.loopback_url(url):
            return False
        proxy = urllib.request.getproxies().get(u.scheme)
        return not proxy or bool(urllib.request.proxy_bypass(u.netloc)) or _guard.loopback_url(proxy)
    except Exception:  # noqa: BLE001 - unsure = no send
        return False


def _brain_busy() -> bool:
    """A job or a turn has the brain: the after-end line is left to the word rule."""
    try:
        return bool(_dispatch_busy or job_hold._JOB.get("open")
                    or any(str(j.get("state")) == "running" for j in job_queue._all()))
    except Exception:  # noqa: BLE001
        return True


def _after_end_row(tag: dict, verdict: str | None, locked: bool, **more) -> None:
    """What the brain said beside what was (or would be) done. No words while Office holds a document open."""
    would = {"to_me": "reopen", "unsure": "ask", "not_to_me": "quiet"}.get(verdict or "")
    _log({"event": "after_end_brain", "mode": "report" if tag.get("report") else "on", "verdict": verdict, "would": would,
          **({"word": tag["word"]} if tag.get("word") else {}),
          **({} if locked else {"text": str(tag.get("text") or "")[:80]}), **more})


def _after_end_ask(t: dict, text: str, now: float, j: dict) -> None:
    """One short ask of the brain about this line, on its own thread; _after_end_due() takes the answer."""
    locked = _office_locked()
    tag = {"wid": j["wid"], "n": j["n"], "report": bool(j.get("report")), "word": j.get("word"), "text": text,
           "locked": locked, "turn": dict(t)}
    try:
        gw = _gateway("crissa")                    # read once: the address checked is the address sent to
        if not _this_machine(gw["url"]):
            why = "not_this_machine"             # words said after a session never leave this machine
        elif _brain_busy():
            why = "busy"
        else:
            doc = bool(sheet_down.STATE.get("title"))
            after_end.ask_start(lambda m: _consider_ask(m, ask="after_end", timeout=after_end.ASK_LIMIT_S, gw=gw,
                                                        signal=not tag["report"],    # report: no 'brain starting'
                                                        retry=False),                # one send: it has a time limit
                                after_end.brain_messages(_last_reply, doc or _job_near(now)), **tag)
            return
    except Exception as e:  # noqa: BLE001 - never worse than today
        _log({"event": "after_end_error", "where": "ask", "error": str(e)[:120]})
        why = "error"
    after_end.ask_clear()
    if tag["report"]:
        after_end.judged(tag["wid"], tag["n"])   # the word rule has handled these lines: the next ask carries only newer ones
    if why != "not_this_machine" or after_end.first_refusal(tag["wid"]):
        _after_end_row(tag, None, locked, fail=why)
    if not tag["report"]:
        _after_end_act(after_end.answer(tag["wid"], tag["n"], None, uid=user_id_from_mode(), now=now), text,
                       t.get("person_id"))


def _after_end_due(now: float, *, session: bool) -> dict | None:
    """Takes a finished (or timed-out) ask. Returns the turn to hear when the brain says the lines were to her."""
    try:
        got = after_end.ask_due()
        if not got:
            return None
        locked = _office_locked()
        stale = "privacy" if locked != got["locked"] else "session" if session else \
            "" if after_end.current(got["wid"], got["n"]) else "overtaken"
        _after_end_row(got, got["verdict"], locked or got["locked"], ms=got["ms"],
                       **({"fail": got["fail"]} if got["fail"] else {}), **({"stale": stale} if stale else {}))
        if got["report"]:
            after_end.judged(got["wid"], got["n"])
            return None
        if stale:
            return None
        r = after_end.answer(got["wid"], got["n"], got["verdict"], uid=user_id_from_mode(), now=now)
        turn = got["turn"]
        said = _after_end_act(r, got["text"], turn.get("person_id"))
        return dict(turn, text=said) if said else None
    except Exception as e:  # noqa: BLE001
        _log({"event": "after_end_error", "where": "due", "error": str(e)[:120]})
        return None


def _after_end_act(r: dict, text: str, pid) -> str:
    """Do what after_end said: log it, speak the check, or return the reopen's turn ('' = nothing to hear)."""
    act = r.get("act")
    if act == "none":
        return ""
    locked = _office_locked()                    # Office with a document open: these rows hold shape, no words
    _log({"event": "after_end", "act": act, "why": r.get("why"), **({} if locked else {"text": text[:80]}), "pid": pid,
          **({"report": True} if r.get("report") else {}), **({"lines": r["lines"]} if "lines" in r else {})})
    if act == "close":
        _after_end_cleared(r.get("why") or "")
    if act == "ask" and not r.get("report"):
        line = r.get("say") or "Is that to me?"
        _log({"event": "session_check", "say": line})
        threading.Thread(target=speak_blocking, args=(line,), name="after-end-check", daemon=True).start()
    if act == "reopen":
        _log({"event": "session_reopen", "why": "to_her_after_end", "lines": r.get("lines"),
              **({"report": True} if r.get("report") else {}),
              **({} if locked else {"turn": (r.get("turn") or "")[:200]})})
        if not r.get("report"):
            return r.get("turn") or text
    return ""


_AE_CLEAR: dict = {"n": 0}


def _office_locked() -> bool:
    try:
        m = privacy_calls._mod() if privacy_calls.on() else None
        return bool(m and m.locked())
    except Exception:  # noqa: BLE001
        return True                              # unsure: never hold a privacy close


def _after_end_cleared(why: str) -> None:
    """The window ended without a reopen: the end's held clear (the job's kept results) goes now, unless a session is open."""
    try:
        if float(globals().get("_session_until_pub") or 0.0) > time.time():
            return
        if job_hold.clear("session_end"):
            _log({"event": "after_end_clear", "why": why, "what": "job record"})
    except Exception as e:  # noqa: BLE001
        _log({"event": "after_end_error", "where": "clear", "error": str(e)[:120]})


def _after_end_watch() -> None:
    """Waits out the window (or its early end), then the held clear."""
    _AE_CLEAR["n"] += 1
    gen = _AE_CLEAR["n"]

    def _w() -> None:
        while after_end.live() and _AE_CLEAR["n"] == gen:
            time.sleep(2.0)
        if _AE_CLEAR["n"] != gen:
            return
        time.sleep(3.0)                          # the loop's mirror of an open session catches up
        if after_end.state().get("closed") in ("yes", "opened", "called"):
            return                               # the session goes on: its job's results with it
        after_end.close("timed_out")
        _after_end_cleared("window_over")

    threading.Thread(target=_w, name="after-end-watch", daemon=True).start()
_last_reply = ""
# What she said and when, for own_voice rule 1 (2026-09-30: she answered her own replies for a minute).
_SAY = own_voice.SayLog()
_dispatch_lock = threading.Lock()
_dispatch_busy = False
_pending: tuple[str, dict] | None = None
_speak_proc: subprocess.Popen | None = None
_cancel_token = 0
_last_user_speech = 0.0


# A FINISHED ANSWER IS KEPT WHEN THE FOLLOW-UP ONLY RESTATES THE ASK (the User 2026-09-28):
# at 10:41 "show me the board" was answered in full, then "Her display is a display tool."
# landed while the first clause waited for quiet, and predict_revise re-sent both lines as a
# new turn - the finished answer was never spoken and the re-run sent the helper off course.
# A short line with no question, correction or new ask is a restatement: keep the answer.
# Kill EAR_BRIDGE_KEEP_ANSWER=0 (every follow-up re-asks, as before).
KEEP_ANSWER = os.environ.get("EAR_BRIDGE_KEEP_ANSWER", "1").strip().lower() not in ("0", "false", "no", "off")
_NEW_ASK = re.compile(
    r"\?|\b(no|not|don'?t|actually|instead|wait|rather|wrong|also|then|next|another|other|"
    r"different|stop|cancel|change|switch|what|how|why|who|where|when|can you|could you|"
    r"please|and)\b",
    re.I,
)


def followup_restates(extra: str, max_words: int = 12) -> bool:
    """True when a follow-up line adds nothing to the ask it follows."""
    t = (extra or "").strip()
    words = re.findall(r"[\w']+", t)
    if not words or len(words) > max_words:
        return False
    return not _NEW_ASK.search(t)


def coalesce_followup(
    old: tuple[str, dict] | None,
    user: str,
    meta: dict,
    *,
    vocative: bool,
) -> tuple[str, dict]:
    """Append a continuation onto the in-flight line. A vocative replaces."""
    user = (user or "").strip()
    meta = dict(meta or {})
    if old is None or vocative or not user:
        return user, meta
    old_u = (old[0] or "").strip()
    if not old_u:
        return user, meta
    joined = f"{old_u} {user}".strip()
    m = dict(old[1] or {})
    m.update({k: v for k, v in meta.items() if v is not None})
    m["text"] = joined
    apply_join_speaker(m, old[1], meta)       # round 46: never a more trusted voice (hear_gate.join_speaker)
    return joined, m


def remainder_revise_user(spoken: str, extra: str, draft_rest: str) -> str:
    """User turn for a remainder edit after the first clause already aired."""
    parts = [f'Already said aloud: "{(spoken or "").strip()}"']
    if (extra or "").strip():
        parts.append(f'He continued: "{extra.strip()}"')
    if (draft_rest or "").strip():
        parts.append(f'Draft remainder (may be wrong): "{draft_rest.strip()}"')
    parts.append("Speak only the corrected remainder. Do not repeat the first sentence.")
    return "\n".join(parts)


def _pending_text() -> str:
    with _dispatch_lock:
        if not _pending:
            return ""
        return str(_pending[0] or "").strip()


def _take_pending() -> tuple[str, dict] | None:
    global _pending
    with _dispatch_lock:
        nxt = _pending
        _pending = None
        return nxt


# THE LOOK IS IN FLIGHT ONLY UNTIL IT LANDS (the User 2026-11-12: "swivel camera that BAU requires constant facefinder ID
# mode during conversation"). The ear used to stamp every turn of an open conversation "a look is in flight"
# (`_session_looking` is set at the open and cleared only at the drop), so on a swivel camera his live face - re-read
# every ~2 s while the look held (face age 0-2 s on 11-12 04:51-04:54) - never decided a turn: user_mode read
# fresh=False on all 57 turns of 04:51-05:01. Now the ear's own mark covers only the aim (LOOK_PENDING_GRACE_S after it
# asked for the look) and only while presence has not yet said the look landed (face block f2f true, pending_look
# false); after that presence's own reading stands. Kill: CRISSA_LOOK_PENDING_FOLLOWS_PRESENCE=0 (the whole-session mark).
LOOK_PENDING_GRACE_S = float(os.environ.get("CRISSA_LOOK_PENDING_GRACE_S", "12") or 12)


def _look_pending_follows_presence() -> bool:
    return os.environ.get("CRISSA_LOOK_PENDING_FOLLOWS_PRESENCE", "1").strip().lower() not in ("0", "false", "no", "off")


def _look_pending(presence: dict | None = None, now: float | None = None) -> bool:
    """Is the conversation's camera look still on its way (the ear's mark), for evaluate_turn's look_pending."""
    if not globals().get("_session_looking"):
        return False
    if not _look_pending_follows_presence():
        return True
    p = presence if isinstance(presence, dict) else {}
    buf = p.get("face") if isinstance(p.get("face"), dict) else {}
    if (buf.get("f2f") or p.get("f2f")) and not (buf.get("pending_look") or p.get("pending_look")):
        return False                              # presence: the look is on him and its scan is in
    t = time.time() if now is None else float(now)
    at = float(globals().get("_session_look_at") or 0.0)
    return bool(at and (t - at) < LOOK_PENDING_GRACE_S)


def _mark_look_pending(presence):
    """The presence dict a turn reads, with the ear's in-flight mark added while _look_pending says so."""
    if isinstance(presence, dict) and _look_pending(presence):
        presence = dict(presence)
        presence["pending_look"] = True
    return presence


# A HELD TURN IS SHOWN AND SAID ONCE, NEVER SILENT (the User 2026-11-12: 7 of his turns at 04:55-04:58 were held
# await_voice - his face in the room, his voice under the bar - and dropped with no sign; "Did that fail to go
# through?"). Every held turn is written to the Wall's log (heard_roll: "not sent - not sure that was you"), and the
# first of a conversation is said once (HELD_SAY), so he knows to say it again. Kill EAR_BRIDGE_HELD_NOTICE=0.
HELD_REASONS = ("await_voice",)
HELD_SAY = os.environ.get("EAR_BRIDGE_HELD_SAY", "I'm not sure that was you. Say it again?")
_held_said = {"on": False}


def _held_notice_on() -> bool:
    return os.environ.get("EAR_BRIDGE_HELD_NOTICE", "1").strip().lower() not in ("0", "false", "no", "off")


def _held_notice(user: str, pid, ev: dict, speak=None) -> str:
    """Show a held turn on the Wall's log; say HELD_SAY once a conversation. Returns what was done ('' nothing)."""
    if not _held_notice_on() or str((ev or {}).get("auth_reason") or "") not in HELD_REASONS:
        return ""
    try:
        heard_roll.note(str(pid or "?"), user, "not sent - not sure that was you")
    except Exception:  # noqa: BLE001
        pass
    if _held_said["on"] or not HELD_SAY.strip():
        return "shown"
    _held_said["on"] = True
    _log({"event": "held_notice", "user": (user or "")[:120], "say": HELD_SAY})
    try:
        (speak or (lambda t: speak_blocking(t, post_cooldown=1.2)))(HELD_SAY)
    except Exception as e:  # noqa: BLE001
        _log({"event": "held_notice_error", "error": type(e).__name__})
    return "said"


# THE ARRIVAL SCRIPT'S KEEP AND RESEND (build 26, fault (qq); wake_state.py states 3-5; EAR_BRIDGE_HELD_RESEND with
# EAR_BRIDGE_WAKE_ACK_BY_STATE, default 0 = the held line above, as today). His 13:59:27 test: "She actually did get my face a
# second later, can we resend the last sentence once locked and she can answer as first exchange". A held turn addressed to
# her is kept; 'Hang on.' once, silence until the FaceID lock, 'Got it.', then the request as if first; no lock in the
# window = the request at the guest level by the guest road. The script only speaks and holds; presence decides the grant.
from .user_mode import _face_authed_user, is_occupancy_slot as _is_occupancy_slot   # noqa: E402  (qq) the face guard


def _arrival_grant(meta: dict) -> str:
    """The User's level now ('' none): the ready line's own test (authorize at a User level) AND his face at the camera
    (presence's face of the User; another named face clears it). Never a guest, never FaceFinder or a look alone."""
    try:
        presence = _get(PRESENCE, timeout=0.45) or {}
    except Exception:  # noqa: BLE001 - presence unread: not granted yet
        return ""
    stamp = meta.get("stamp") if isinstance(meta.get("stamp"), dict) else {}
    level = authorize({"person_id": meta.get("person_id"), "stamp": stamp}, presence)
    if not turn_lines.user_level(level):
        return ""
    try:
        his = bool(_face_authed_user(presence, str(user_id_from_mode(load_house_mode()) or "").strip().lower())[0])
    except Exception:  # noqa: BLE001
        his = False
    return str(level) if his else ""


def voice_user_stale_face(ev: dict) -> bool:
    """12-07 (his: 'why it does not go to FF mode and attempt to auth me'): his VOICE matched him but the face stamp is stale
    ('user_absent' with user_voice true, his face not seen): the arrival script holds it like await_voice and asks the look,
    instead of sending it on as a Guest. Kill EAR_BRIDGE_HELD_STALE_FACE=0."""
    if os.environ.get("EAR_BRIDGE_HELD_STALE_FACE", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    e = ev or {}
    return str(e.get("auth_reason") or "") == "user_absent" and bool(e.get("user_voice")) and not e.get("user_face_ok")


def face_grant_possible(presence) -> bool:
    """12-07 (cb's ruling with the script's default on): the script holds a turn only when a face grant can arrive: presence
    answered and reports an open, not blind, camera (a fixed webcam counts: its look names a face). No camera, a blind one or
    presence unread = answered at once as before. Read from the turn's own presence answer, no new call.
    Kill EAR_BRIDGE_HELD_NEEDS_CAMERA=0."""
    if os.environ.get("EAR_BRIDGE_HELD_NEEDS_CAMERA", "1").strip().lower() in ("0", "false", "no", "off"):
        return True
    p = presence if isinstance(presence, dict) else {}
    return p.get("camera_open") is True and p.get("camera_blind") is not True


def _arrival_holds(ev: dict, presence: dict | None = None) -> bool:
    """(qq) a turn this script would hold: never asked of her brain (no consider ask) before the grant."""
    return wake_state.held_resend_on() and face_grant_possible(presence) and (str((ev or {}).get("auth_reason") or "") in HELD_REASONS
                                            or voice_user_stale_face(ev))


def _arrival_keep(user: str, meta: dict, pid, ev: dict, presence: dict | None = None) -> str:
    """A held turn addressed to her is kept by the script: 'start' (start its thread after the dispatch ends) | 'kept' (the
    running script takes the newest) | '' (not kept: the held line as today)."""
    if not _arrival_holds(ev, presence):
        return ""
    m = meta or {}
    try:
        uid = str(user_id_from_mode(load_house_mode()) or "").strip().lower()
    except Exception:  # noqa: BLE001
        uid = ""
    p = str(pid or (m.get("stamp") or {}).get("person_id") or "").strip().lower()
    why = ""
    _stale = voice_user_stale_face(ev) and p == uid
    if m.get("guest") or (str((ev or {}).get("level") or "") == "guest" and not _stale) or p == "guest":
        why = "guest"
    elif p and p != uid and p not in ("unknown", "none") and not _is_occupancy_slot(p):
        why = "other_voice"
    elif m.get("typed"):
        why = "typed"
    elif not (m.get("has_ask") or m.get("kind") == "session" or hear_session_open()):
        why = "not_addressed"
    if why:
        _log({"event": "arrival", "state": "not_kept", "why": why, "ms": 0})
        return ""
    start = wake_state.ARRIVAL.keep(user, m, ev=ev, t=time.time(), n0=heard_words_n())
    try:
        heard_roll.note(str(pid or "?"), user, "held: waiting on the look")
    except Exception:  # noqa: BLE001
        pass
    return "start" if start else "kept"


def _arrival_say(line: str) -> None:
    """'Hang on.' / 'Got it.': over him on purpose (his words under it are his turn, never a barge of hers)."""
    wake_answer.ACK.begin()
    try:
        speak_blocking(line, post_cooldown=0.3, skip_quiet=True)
    finally:
        wake_answer.ACK.end()


RESEND_KEYS = ("held_resend", "resend_level")


def resend_level(resend: str, fresh: str) -> tuple[str, bool]:
    """(qq) The level a resent turn runs at: LOWER-ONLY (Law 1: a level is never raised by a flag in meta). The kept meta's
    resend_level was granted about 50 ms earlier in the script's thread and is a dict any code can copy, so dispatch's FRESH
    authorize of this turn rules: a User level stands only while the fresh one is a User level too; else 'guest' (the
    give-up's road: the stand-ins, the attempt counted). A 'guest' resend stays guest whatever the fresh result.
    Returns (level, lowered)."""
    if not turn_lines.user_level(resend):
        return "guest", False
    if not turn_lines.user_level(fresh):
        return "guest", True
    return str(resend), False


def resend_clean(meta: dict) -> dict:
    """(qq) A copy of `meta` without the resend's keys: only the script's own dispatch reads them, once."""
    m = meta or {}
    if not any(k in m for k in RESEND_KEYS):
        return m
    return {k: v for k, v in m.items() if k not in RESEND_KEYS}


def _arrival_resend(user: str, meta: dict, level: str, info: dict, *, event: str = "held_resend") -> bool:
    """The kept request dispatched AS IF FIRST at `level` (the lock's, or 'guest' at the give-up)."""
    global _dispatch_busy
    m = dict(meta or {}, held_resend=True, resend_level=level)
    end = time.time() + 3.0
    while True:
        with _dispatch_lock:
            if not _dispatch_busy:
                _dispatch_busy = True
                _reply_begin()
                asr_barge.AIR.answer_begin()
                speculate.begin(user, resend_clean(m), _cancel_token)   # a restart re-dispatches this meta: no resend keys
                break
        if time.time() > end:
            _log({"event": "arrival", "state": "cancelled", "why": "busy", "ms": None})
            wake_state.ARRIVAL.resend_done(time.time())
            return False
        time.sleep(0.05)
    _log(dict({"event": event, "user": (user or "")[:120], "level": level}, **(info or {})))

    def _go() -> None:
        try:
            (_dispatch_guarded if DISPATCH_GUARD_ON else dispatch)(user, m)   # b30 12-23 R7: guarded like the spoken road
        finally:
            wake_state.ARRIVAL.resend_done(time.time())

    threading.Thread(target=_go, name="ear-bridge-held-resend", daemon=True).start()
    return True


def _arrival_give_up(k: dict) -> None:
    """No lock in the window: his request at the GUEST level by the guest road (stand-ins, the attempt counted), no line."""
    _arrival_resend(k["user"], dict(k.get("meta") or {}, held_giveup=True), "guest",
                    {"grant_ms": None, "cut_in": False, "dropped_repeat": bool(k.get("repeat"))}, event="held_giveup")


def _arrival_new_turn(level: str, meta: dict) -> None:
    """A new turn of his dispatched at a real level before the grant ends the keep (the newest wins)."""
    if (meta or {}).get("held_resend") or str(level or "") == "silent":
        return
    if wake_state.ARRIVAL.cancel("new_turn"):
        _log({"event": "arrival", "state": "cancelled", "why": "new_turn", "ms": None, "level": level})


def _arrival_run() -> None:
    wake_state.run_held(
        arrival=wake_state.ARRIVAL,
        grant=lambda: _arrival_grant((wake_state.ARRIVAL.peek() or {}).get("meta") or {}),
        begun=lambda since, n0: wake_state.speech_begun(since, status=speculate.ear_status, words=heard_words_n, n0=n0),
        say=_arrival_say, resend=lambda u, m, lv, info: _arrival_resend(u, m, lv, info), give_up=_arrival_give_up,
        log=_log, wait_s=wake_state.held_wait_s())


# HIS WORDS OVER HER LAST WORDS OPEN HIS NEXT TURN (the User 2026-11-12: "This way I can speak at the tail end of her reply
# naturally but still get it over to her"). Once her reply has all arrived and at most TAIL_S of it is left to say, words
# over her line with no stop word and not her name (those cut at the ear, as before) are not put to the over-line ask
# and never cut her: they are queued as his next turn, joined with what he says after, and that turn tells her model he
# began it while she was finishing (TAIL_NOTE). Kill: EAR_BRIDGE_OVER_LINE_TAIL=0. EAR_BRIDGE_OVER_LINE_TAIL_S (3).
TAIL_S = float(os.environ.get("EAR_BRIDGE_OVER_LINE_TAIL_S", "3") or 3)
TAIL_NOTE = (" He began saying this while you were finishing your last sentence: it is his next turn, not an interruption."
             " Answer it, and do not repeat what you had just said.")
_REPLY = {"done_at": 0.0, "chars": 0}


def _tail_on() -> bool:
    return os.environ.get("EAR_BRIDGE_OVER_LINE_TAIL", "1").strip().lower() not in ("0", "false", "no", "off")


def _reply_begin() -> None:
    _REPLY.update(done_at=0.0, chars=0)


def _ff_turn(open_: bool, reply_done: bool = False) -> None:
    """(her face first, design §8) the voice-turn-open record for the gate: written only when HOUSE_FACE_FIRST_SIGNAL names a file.
    Never raises."""
    try:
        sp = os.environ.get("HOUSE_FACE_FIRST_SIGNAL", "").strip()
        if not sp:
            return
        tp = os.environ.get("HOUSE_FACE_FIRST_TURN_FILE", "").strip() or (sp + ".turn")
        tmp = "%s.%d.tmp" % (tp, os.getpid())           # the same record lib/face_first_signal.publish_turn writes (no import: the bridge ships alone)
        with open(tmp, "w") as _f:
            json.dump({"t": round(time.time(), 3), "open": bool(open_), "reply_done": bool(reply_done)}, _f)
        os.replace(tmp, tp)
    except Exception:  # noqa: BLE001
        pass


def _reply_done(chars: int) -> None:
    _REPLY.update(done_at=time.time(), chars=int(chars or 0))
    _ff_turn(True, reply_done=True)


def _open_row_air_state(rows: list[dict], now: float) -> tuple[float | None, float | None]:
    """(open_air_at, air_until) for the newest open bridge row from the local tts-gate files (zero network calls).
    Returns (None, None) when no gate files exist or no open bridge row exists; (-1.0, None) when gate files exist
    but none reports this open row as airing yet (e.g. still rendering FlashHead or holding on mic)."""
    say_open = [r for r in (rows or []) if r.get("end") is None and r.get("src") == "say" and str(r.get("text") or "").strip()]
    if not say_open:
        return None, None
    gates = _held_act_gates()
    if not gates:
        return None, None
    r = say_open[-1]
    start = float(r.get("start") or 0.0)
    text = str(r.get("text") or "").strip()
    for g in gates:
        try:
            if not g.get("speaking"):
                continue
            air_at = g.get("air_at")
            if air_at is None:
                continue
            aa = float(air_at)
            lr = str(g.get("last_reply") or "").strip()
            au = float(g["air_until"]) if g.get("air_until") is not None else None
            if aa >= start - 1.5 or (lr and (text.startswith(lr[:50]) or lr.startswith(text[:50]))):
                return (aa if aa <= now else -1.0), au
        except (TypeError, ValueError):
            continue
    return -1.0, None


def _in_her_tail(spoken_chars: int | None = None) -> bool:
    """Her reply has all arrived and no more than TAIL_S of it is left to say."""
    if not _tail_on() or not float(_REPLY.get("done_at") or 0.0) or not (_speaking or _speak_proc is not None):
        return False
    try:
        if spoken_chars is None:
            now = time.time()
            rows = _SAY.rows()
            open_air_at, air_until = _open_row_air_state(rows, now)
            if air_until is not None and (air_until - now) > TAIL_S:
                return False
            spoken_chars = int(cancels.position(rows, now=now, open_air_at=open_air_at).get("spoken_chars") or 0)
        left = int(_REPLY.get("chars") or 0) - int(spoken_chars)
    except Exception:  # noqa: BLE001 - unknown is the over-line ask, as before
        return False
    return left <= TAIL_S * cancels.CHARS_PER_S


def _tail_queue(user: str, meta: dict) -> None:
    """His words over her last words: his next turn, marked, never a cut."""
    global _pending
    who = str(meta.get("person_id") or (meta.get("stamp") or {}).get("person_id") or "?")
    meta = dict(meta, began_over_her_tail=True, over_line_done=True)
    heard_roll.note(who, user, "said over her last words: answered next")
    _log({"event": "over_line_tail", "user": (user or "")[:100]})
    with _dispatch_lock:
        if _dispatch_busy:
            _pending = coalesce_followup(_pending, user, meta, vocative=False)
            return
    schedule_dispatch(user, meta)


# 12-07 (his test of 26: 'interrupt not working a few times ... I said no interrupt word but my sentence printed. Should she handle that once her
# turn ends?'): his OWN voice over her answer, no interrupt word and no name, in a gap between her pieces (she is not audibly speaking at that instant, so
# her model is never asked) used to fall to side talk: printed on the Wall as room speech and never answered ('No, no. Listen, you said opposite weight.'
# 03:17:17; 'Why.' 03:21:39). Now, for the User's voice inside the open session (listening not paused), a real utterance (3 words or more, or a lone
# question word) is queued as his next turn by the road CONTINUE used, and answered when her line ends; the turn note says it was said over her line, so she
# may ask 'were you talking to me?' when it does not fit. Another voice, a guest, a paused ear or a one-word filler stay side talk; a case where her model
# heard the words and ruled IGNORE is untouched. (Over-line CONTINUE was withdrawn 12-03 for its model's flaky choice and made-up clock answers; this is a
# plain rule with no model choice, and the clock line now exists.) Kill EAR_BRIDGE_SIDE_TALK_KEEP_USER=0.
KEEP_QWORDS = ("why", "how", "what", "when", "where", "who", "really", "seriously", "meaning")
KEPT_NOTE = (" He said this while you were speaking, with no interrupt word, and you finished your line first: it is his next turn."
             " It may be for you or for someone else. Answer it if it fits; if it does not fit what you were saying, ask him"
             " 'were you talking to me?' before you do anything.")


def keep_user_on() -> bool:
    return os.environ.get("EAR_BRIDGE_SIDE_TALK_KEEP_USER", "1").strip().lower() not in ("0", "false", "no", "off")


def keep_user_words(text: str) -> bool:
    """A real utterance: 3 words or more, or a lone question word. Pure."""
    t = (text or "").strip()
    if len(re.findall(r"[A-Za-z0-9']+", t)) >= 3:
        return True
    return t.strip(" .?!,").lower() in KEEP_QWORDS


def keep_user_ok(pid, uid, text: str, paused: bool, sess_open: bool) -> bool:
    """May this side-talk drop be kept as the User's next turn? His own voice, session open, ear not paused, a real utterance. Pure."""
    return bool(keep_user_on() and sess_open and not paused and is_user_pid(pid, uid) and keep_user_words(text))


def _keep_queue(user: str, meta: dict) -> None:
    """His words over her line, kept: his next turn, marked, answered when her line ends (CONTINUE's road)."""
    global _pending
    who = str(meta.get("person_id") or "?")
    meta = dict(meta, said_over_her_line=True, over_line_done=True)
    heard_roll.note(who, user, "said over her line: answered after it")
    _log({"event": "side_talk_kept", "text": (user or "")[:100], "pid": who})
    with _dispatch_lock:
        if _dispatch_busy:
            _pending = coalesce_followup(_pending, user, meta, vocative=False)
            return
    schedule_dispatch(user, meta)


def _get(url: str, timeout: float = 3.0) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode())


def ear_still_hearing() -> bool:
    """True while the ear is packing speech or Audio8 is still decoding it.

    speak_blocking used to wait only on the last completed turn. ASR of a
    long Shure take is 1–5 s with the capture loop stuck, then Cosy started
    on a stale quiet flag and talked over him.
    """
    try:
        d = _get(STT_HEALTH, timeout=0.35)
    except Exception:
        return False
    e = d.get("ear") if isinstance(d, dict) else None
    if not isinstance(e, dict):
        return False
    return bool(e.get("in_utterance") or e.get("decoding"))


def user_speaking_now() -> bool:
    """rail-stt's early 'the user is speaking' flag (RAIL_STT_USER_FLAG, not on main yet): False when absent,
    so until it lands a callout is never dropped for him speaking."""
    try:
        d = _get(STT_HEALTH, timeout=0.35)
    except Exception:
        return False
    e = d.get("ear") if isinstance(d, dict) else None
    return bool(isinstance(e, dict) and e.get("user_speaking") is True)


def ear_still_decoding() -> bool:
    """True only while ASR is in flight. Keyboard VAD is not this."""
    try:
        d = _get(STT_HEALTH, timeout=0.35)
    except Exception:
        return False
    e = d.get("ear") if isinstance(d, dict) else None
    if not isinstance(e, dict):
        return False
    return bool(e.get("decoding"))


def request_session_look(
    *,
    on: bool,
    person_id: str | None = None,
    reason: str | None = None,
) -> dict:
    """Snap the door camera when a Crissa session opens. Home on session_end.

    Fire-and-forget from the poll loop. Presence ignores leftover STT/impulse
    looks; this POST is the look trigger.
    """
    on = bool(on)
    body: dict = {
        "on": on,
        "look": on,
        "reason": reason or ("session_open" if on else "session_end"),
        "person_id": person_id,
    }
    if on:
        # Session look is the User desk (hour 6). Do not copy beam_hour —
        # that kept the camera on the door while he said good morning.
        # Secure watches the door: a wake must not FaceFinder the desk.
        try:
            p = _get(PRESENCE, timeout=0.45) or {}
            lamp = str(p.get("visit_lamp") or "").strip().lower()
            # Law 1: skip FaceFinder only while Secure. Held AUTH / a fresh
            # visor lock are not a skip (the User 2026-09-05; sticky-AUTH).
            # Presence ff_at_beam_blocked is sage-only; this matches it.
            if lamp == "sage":
                return {
                    "ok": True,
                    "skipped": "secure",
                    "look": False,
                    "f2f": False,
                }
            snd = p.get("sound") if isinstance(p.get("sound"), dict) else {}
            if not body.get("person_id"):
                pid = str(snd.get("person_id") or "").strip().lower() or None
                if pid:
                    body["person_id"] = pid
        except Exception:
            pass
    try:
        return _post_json(F2F_URL, body, timeout=1.5)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}:{e}"[:160]}


def _env_http_timeout(name: str, default: float) -> float | None:
    """urllib timeout seconds. <=0 / none / inf = no deadline (keep the call)."""
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        v = default
    else:
        s = str(raw).strip().lower()
        if s in ("none", "inf", "infinite"):
            return None
        try:
            v = float(s)
        except ValueError:
            v = default
    if v <= 0:
        return None
    return v


def _post_json(
    url: str,
    payload: dict,
    *,
    key: str = "",
    timeout: float | None = 90.0,
    session_id: str | None = None,
) -> dict:
    data = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    hdr = connect.session_header()
    if session_id and hdr:
        headers[hdr] = session_id
    privacy_calls.brain_gate(url)                   # build 31: in Office nothing is posted to a brain that is not on this computer
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


# THE ANSWER AFTER A TOOL IS THE REPLY (the User 2026-09-30, "find why the final answer wasn't spoken").
# The gateway streams one text for the whole turn: what she says while reaching for a tool ("good catch,
# let me pull up Scout's activity ... Let me pull up the logs"), then, after the tool, her answer. The
# callout cap keeps the FIRST two sentences of that text, so two sentences of preamble were the whole
# spoken reply and the answer was cut: 07:58 on 09-30 he heard only the preamble of a 782-char answer;
# 9 of 13 turns shaped "text, tool, text" since 09-27 lost their answer this way. The stream marks each
# tool (an `event:` line naming a tool call), so the reply is the text after the LAST mark, the cap counts the
# answer's sentences, and the first clause she already said is not matched against it (it is not a
# prefix of the answer; a failed match there is silence). Kill EAR_BRIDGE_ANSWER_AFTER_TOOL=0.
ANSWER_AFTER_TOOL = os.environ.get("EAR_BRIDGE_ANSWER_AFTER_TOOL", "1").strip().lower() not in ("0", "false", "no", "off")
# A TOOL'S ANSWER SURVIVES HIS TALKING OVER THE WAIT (armed by the User 2026-09-30: "keep a held answer as
# one short line spoken after I stop talking"). When a turn ran a tool the thing is already done (the
# board is up), and a long wait is when he talks: at 08:21 "The board's up on the screen." was dropped because
# he spoke during the 25 s, and his words were re-asked as one turn with the first. Now the finished
# after-tool answer is kept as ONE short line (held_line), spoken once he is quiet (speak_blocking waits
# for quiet), and his words stay pending and become the next turn. Kill EAR_BRIDGE_KEEP_TOOL_ANSWER=0.
KEEP_TOOL_ANSWER = os.environ.get("EAR_BRIDGE_KEEP_TOOL_ANSWER", "1").strip().lower() not in ("0", "false", "no", "off")
HELD_LINE_MAX = 140


def held_line(reply: str, limit: int = HELD_LINE_MAX) -> str:
    """The first sentence of a kept answer, cut at a word if it runs long."""
    t = re.sub(r"\s+", " ", (reply or "").strip())
    m = re.match(r"(.+?[.!?])(?:\s|$)", t)
    line = (m.group(1) if m else t).strip()
    if len(line) > limit:
        cut = line.rfind(" ", 0, limit)
        line = line[:cut if cut > 40 else limit].rstrip(" ,;:-") + "."
    return line


# SHE SAYS FILED / SHOWN / DONE ONLY WHEN A TOOL REPLY CONFIRMS IT (armed by the User 2026-09-30). Her
# hands' result ends with `confirmed:` lines built from what the tools actually replied (crissa
# lib/hands_confirm.py). Before a reply is spoken, a sentence that claims an effect with no `confirmed:`
# line behind it in THIS SESSION's tool replies is dropped and "I could not confirm that." is said instead
# (09-28 "I've filed it as a card for Ada", 09-30 "Filed it as a research card with Ada": no card).
# The session, not the turn: "the board's up on the screen" one turn after her hands put it up is true.
# A session with no confirming reply confirms nothing. If the turn ran a tool but its replies cannot be read yet,
# the reply passes and `claim_unverifiable` is logged - never a false "could not confirm" on a real
# filing. Kill EAR_BRIDGE_CLAIM_CHECK=0.
CLAIM_CHECK = os.environ.get("EAR_BRIDGE_CLAIM_CHECK", "1").strip().lower() not in ("0", "false", "no", "off")
_HANDS_CONFIRM: dict = {}


# Tool events seen in the agent's stream: 0 after a turn that ran tools = the stream carries none, and the
# callouts (L) stay quiet with a mark on /health instead of a phrase that never comes.
_TOOL_EVENTS = {"seen": 0}


def _hands_confirm():
    if "mod" not in _HANDS_CONFIRM:
        mod = None
        try:
            import importlib.util
            path = Path(__file__).resolve().parents[3] / "lib" / "hands_confirm.py"
            if path.is_file():
                spec = importlib.util.spec_from_file_location("house_hands_confirm", path)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
        except Exception:  # noqa: BLE001 - no library, no check: she speaks as before
            mod = None
        _HANDS_CONFIRM["mod"] = mod
    return _HANDS_CONFIRM["mod"]


def session_tool_replies(session_id: str | None, profile: str = "crissa",
                         db: Path | None = None) -> tuple[list[str], list[str]] | None:
    """(every tool reply of the session, those of its newest turn), from the agent's session store when one is
    named (EAR_BRIDGE_SESSION_DB, a sqlite file with a `messages` table; the house read its framework's).
    None = unreadable, which the claim check reads as "cannot confirm either way"."""
    if not session_id:
        return None
    import sqlite3
    named = os.environ.get("EAR_BRIDGE_SESSION_DB", "").strip()
    if db is None and not named:
        return None
    path = db or Path(named).expanduser()
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1.5)
        try:
            rows = con.execute("select role, content from messages where session_id=? order by id", (session_id,)).fetchall()
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return None
    last_user = max((i for i, r in enumerate(rows) if r[0] == "user"), default=-1)
    return ([r[1] or "" for r in rows if r[0] == "tool"],
            [r[1] or "" for r in rows[last_user + 1:] if r[0] == "tool"])


def claim_checked(content: str, *, session_id: str | None, profile: str = "crissa", after_tool: bool = False,
                  replies: list[str] | None = None, turn_replies: list[str] | None = None) -> str:
    """`content` with every unconfirmed claim replaced by one plain line; unchanged when nothing is claimed."""
    hc = _hands_confirm() if CLAIM_CHECK else None
    if hc is None or not (content or "").strip():
        return content
    try:
        kinds = hc.claims(content)
        if not kinds:
            return content
        if replies is None:
            got = session_tool_replies(session_id, profile)
            replies, turn_replies = got if got is not None else (None, None)
        if turn_replies is None:
            turn_replies = replies
        if replies is None or (after_tool and not turn_replies):
            _log({"event": "claim_unverifiable", "claims": kinds, "reply": content[:120]})
            return content
        miss = hc.unconfirmed(content, hc.effects_in(replies))
        if not miss:
            return content
        kept = hc.strip_claims(content, miss)
        out = (kept + " I could not confirm that.").strip()
        _log({"event": "claim_unconfirmed", "claims": miss, "said": content[:160], "spoken": out[:160]})
        return out
    except Exception as e:  # noqa: BLE001 - the check never costs her the reply
        _log({"event": "claim_check_error", "error": str(e)[:120]})
        return content


class AfterTool(str):
    """A reply that is the answer AFTER a tool ran - not a continuation of the first spoken clause."""
    after_tool = True


def split_after_tool(acc: str, mark: int) -> tuple[str, bool]:
    """(text to shape into the reply, was it cut at a tool mark). The whole text when there is no mark,
    when nothing followed the tool, or when the switch is off."""
    if not ANSWER_AFTER_TOOL or mark <= 0 or mark > len(acc or ""):
        return acc or "", False
    post = (acc or "")[mark:]
    return (post, True) if post.strip() else (acc or "", False)


# WHEN THE CHAT SERVICE SAYS NO (the User 2026-10-12, .101 round 10: an expired xAI key answered "HTTP 400: Incorrect
# API key" and she said "Crissa's desk is quiet. Try once more." on every turn, a line that named the house's face and
# said nothing about the cause). A refused key (401/403, or a 400 whose body names the key) is said as such, with where
# to fix it; any other failure is "I couldn't reach my chat service". Neither line names anyone: the kit's speaker is
# whoever her_name() says. The body is read once (error_body); it is never spoken, and since round 13 it is logged
# masked (logged_body: key-shaped runs become ***). Kill: EAR_BRIDGE_KEY_REFUSED_SAY=0 (the old line).
KEY_REFUSED_LINE = "My chat key was refused. Check it in Connect, then ask me again."
GATEWAY_DOWN_LINE = "I couldn't reach my chat service. Try once more."
# words that NAME THE KEY (a 401 needs none): "permission denied", "forbidden" or "unauthorized" alone do not
_KEY_WORDS = re.compile(r"api[ _-]?key|incorrect key|invalid key|invalid[_ ]x[_-]?api|"
                        r"key (?:is |was )?(?:invalid|incorrect|expired|revoked|missing)", re.I)


def _http_code(err: BaseException) -> int | None:
    code = getattr(err, "code", None)
    try:
        return int(code) if code is not None else None
    except (TypeError, ValueError):
        return None


def key_refused(err: BaseException) -> bool:
    """True when the chat service refused the key: HTTP 401, or a 400 or 403 whose body names the key. A bare 403 is not
    a refused key (.101 2026-10-12: one 403 in 405 ms between turns where the same key worked said "My chat key was
    refused"): it is the service not answering this once, asked once more quietly (quiet_retry_ok)."""
    got = getattr(err, "_crissa_key_refused", None)
    if got is not None:
        return bool(got)                  # the body is read once: a second ask gets the first answer
    got = _key_refused(err)
    try:
        setattr(err, "_crissa_key_refused", got)
    except Exception:  # noqa: BLE001
        pass
    return got


def error_body(err: BaseException) -> str:
    """The HTTP error's body, read once and kept on the error (a second read of an HTTPError is empty)."""
    got = getattr(err, "_crissa_body", None)
    if got is not None:
        return got
    body = ""
    try:
        raw = err.read() if hasattr(err, "read") else b""        # type: ignore[attr-defined]
        body = (raw or b"").decode("utf-8", "replace")[:2000]
    except Exception:  # noqa: BLE001  an unreadable body is an empty one
        body = ""
    try:
        setattr(err, "_crissa_body", body)
    except Exception:  # noqa: BLE001
        pass
    return body


# A key-shaped run of characters, masked before a body is logged (a provider can echo a key prefix).
_KEYISH = re.compile(r"(?:sk|xai|key|pk|rk)[-_][A-Za-z0-9_\-]{6,}|Bearer\s+\S+|[A-Za-z0-9_\-]{32,}")


def logged_body(err: BaseException, n: int = 300) -> str:
    """The error body for the log: one line, masked, at most n characters (round 13: .101's three 400s had none)."""
    return _KEYISH.sub("***", " ".join(error_body(err).split()))[:n]


def _key_refused(err: BaseException) -> bool:
    code = _http_code(err)
    if code == 401:
        return True
    if code in (400, 403):
        return bool(_KEY_WORDS.search(error_body(err)))
    return False


# HER MODEL SAID NO TO THE REQUEST (round 17, .101 2026-10-13 05:54: both "Keep reading" turns got HTTP 403 with
# {"code": "permission-denied", "error": "I'm sorry, I can't help with that request."} in ~0.6 s, the key fine on every
# other turn, and she said "I couldn't reach my chat service" - the User thought the key or the network had broken).
# A 400/403/451 that does not name the key and whose body is a refusal (an apology, a policy or safety word, or a bare
# permission-denied that names no model, team, access or billing) is the model declining THIS request: it is said as
# that, logged as `gateway_refusal`, and never asked again (the same request is refused the same way). A real reach
# error keeps GATEWAY_DOWN_LINE. Kill: EAR_BRIDGE_REFUSAL_SAY=0 (round 16: the reach line, one quiet retry).
REFUSAL_LINE = "My model declined that one."
SERVICE_LINES = (REFUSAL_LINE, GATEWAY_DOWN_LINE, KEY_REFUSED_LINE)   # what she says about the service, not an answer
_REFUSAL_WORDS = re.compile(r"can'?t (?:help|assist) with|cannot (?:help|assist) with|(?:unable|not able) to (?:help|assist)|"
                            r"i'?m sorry|content (?:policy|filter|moderation)|usage (?:policy|policies|guidelines)|"
                            r"safety (?:system|filter|policy)|moderation|flagged|refus", re.I)
_PERMISSION_DENIED = re.compile(r"permission[-_ ]denied", re.I)
_ACCOUNT_WORDS = re.compile(r"\b(?:model|team|access|credits?|billing|quota|region|plan|subscription)\b", re.I)


def refusal_on() -> bool:
    return os.environ.get("EAR_BRIDGE_REFUSAL_SAY", "1").strip().lower() not in ("0", "false", "no", "off")


def model_refused(err: BaseException) -> bool:
    """True when the chat service declined this request's content (see REFUSAL_LINE), never for a refused key."""
    if not refusal_on() or _http_code(err) not in (400, 403, 451) or key_refused(err):
        return False
    body = error_body(err)
    if _REFUSAL_WORDS.search(body):
        return True
    return _http_code(err) == 403 and bool(_PERMISSION_DENIED.search(body)) and not _ACCOUNT_WORDS.search(
        _PERMISSION_DENIED.sub(" ", body))


# A REFUSAL IN THE STREAM (round 17, the Claude preset, the User 2026-10-13: "add the Claude preset"). Anthropic's
# safety classifiers decline with HTTP 200 and stop_reason "refusal"; through its OpenAI-compatible layer that arrives as
# the stream's finish_reason, read as "refusal" or OpenAI's "content_filter" (lib/crissa_agent.REFUSAL_FINISH). It is
# the same thing as round 17's refused body: she says REFUSAL_LINE (after her first clause when that was already said),
# it is logged as `gateway_refusal` with the finish_reason, never as a reach error, and it is not kept in her history.
# Kills: EAR_BRIDGE_REFUSAL_SAY=0 (round 17's whole refusal path), CRISSA_CONNECT_CLAUDE_PRESET=0 (this part).
class Declined(str):
    """A reply the model declined after her first clause was said: the clause, then REFUSAL_LINE."""
    declined = True


def claude_on() -> bool:
    try:
        return bool(connect.A.claude_preset_on())
    except Exception:  # noqa: BLE001  a Connect without the Claude preset: none of it applies
        return False


def finish_refused(meta: dict | None) -> bool:
    """Did the stream end as a refusal (finish_reason refusal / content_filter)?"""
    if not meta or not refusal_on() or not claude_on():
        return False
    try:
        return bool(connect.A.refusal_finish(meta.get("finish_reason")))
    except Exception:  # noqa: BLE001
        return False


def declined_reply(clause: str | None) -> str:
    """What she says for a refusal in the stream: REFUSAL_LINE, after the clause she already said (so the rest after
    that clause is the refusal line, not silence)."""
    c = str(clause or "").strip()
    return Declined(c + " " + REFUSAL_LINE) if c else REFUSAL_LINE


# CLAUDE'S WIRE (round 17, the Claude preset). Anthropic's OpenAI-compatible layer answers a temperature below 1 (any
# non-default sampling value on its current models) with HTTP 400, and the vLLM-only chat_template_kwargs means nothing
# there. Sent anyway, every process's first Claude turn paid a 400 and a second ask (repair_after_400) before her first
# word; to Anthropic's host they are never sent (every caller: her reply, a guest, the revise turn, the over-line ask).
# Kill: CRISSA_CONNECT_CLAUDE_PRESET=0 (the 400 and the repair, as before).
_CLAUDE_DROPS = ("temperature", "top_p", "chat_template_kwargs")


def claude_wire(body: dict, url: str) -> list[str]:
    """Drop what Anthropic's compatibility layer refuses or ignores, on its host only; the keys dropped."""
    try:
        host = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower()
    except ValueError:
        return []
    if not (host == "anthropic.com" or host.endswith(".anthropic.com")) or not claude_on():
        return []
    dropped = [k for k in _CLAUDE_DROPS if k in body]
    for k in dropped:
        body.pop(k, None)
    return dropped


# WHAT A PLAIN CHAT API REFUSES (round 13, .101 2026-10-12): three HTTP 400s in a row on turns that were not the User's
# own voice, while his own turns worked. Those turns carry `tool_choice: "none"` (the guest lock) with no `tools`,
# which an OpenAI-style public API may refuse, and the vLLM-only `chat_template_kwargs`. A public API runs no tools
# it was not sent, so `tool_choice` is never sent to one without `tools`; and a 400 that is not the key is asked ONCE
# more without the optional keys it names (or the vendor keys, when it names none), before anything is spoken; the
# endpoint then keeps that shape for the rest of the process. Kill: EAR_BRIDGE_PAYLOAD_REPAIR=0.
_PUBLIC_CHAT_HOSTS = ("api.x.ai", "api.openai.com", "api.anthropic.com", "generativelanguage.googleapis.com",
                      "openrouter.ai", "api.groq.com", "api.mistral.ai", "api.deepseek.com")
_OPTIONAL_KEYS = ("tools", "tool_choice", "chat_template_kwargs", "temperature", "max_tokens")   # tools: round 26
_ENDPOINT_DROPS: dict[tuple[str, str], set] = {}


def payload_repair_on() -> bool:
    return os.environ.get("EAR_BRIDGE_PAYLOAD_REPAIR", "1").strip().lower() not in ("0", "false", "no", "off")


def _public_host(url: str) -> bool:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == h or host.endswith("." + h) for h in _PUBLIC_CHAT_HOSTS)


def shape_payload(payload: dict, url: str) -> list[str]:
    """Before the call: drop what this endpoint refused before, and `tool_choice` without `tools` on a public API."""
    if not payload_repair_on():
        return []
    dropped = []
    for k in sorted(_ENDPOINT_DROPS.get((url, str(payload.get("model") or "")), ())):
        if k in payload:
            payload.pop(k, None)
            dropped.append(k)
    if "tool_choice" in payload and not payload.get("tools") and _public_host(url):
        payload.pop("tool_choice", None)
        dropped.append("tool_choice")
    return dropped


def repair_after_400(err: BaseException, payload: dict, url: str, *, spoken: bool) -> list[str]:
    """After an HTTP 400 that is not a refused key and before any of the answer was spoken: the optional keys to drop
    for ONE more ask (removed from `payload` and remembered for this endpoint), or [] for no retry."""
    if not payload_repair_on() or spoken or _http_code(err) != 400 or key_refused(err):
        return []
    # Round 17, the Claude preset: a 400 that is a refusal (Anthropic's "Output blocked by content filtering policy")
    # is refused the same way however the request is shaped - said at once, never re-asked.
    if claude_on() and model_refused(err):
        return []
    body = error_body(err).lower()
    named = [k for k in _OPTIONAL_KEYS if k in payload and (k in body or k.replace("_", " ") in body)]
    if "tool_choice" in payload and not payload.get("tools") and "tool" in body and "tool_choice" not in named:
        named.append("tool_choice")
    if not named:
        named = [k for k in ("chat_template_kwargs",) if k in payload]
        if "tool_choice" in payload and not payload.get("tools") and _public_host(url):
            named.append("tool_choice")
    for k in named:
        payload.pop(k, None)
    if named:
        _ENDPOINT_DROPS.setdefault((url, str(payload.get("model") or "")), set()).update(named)
    return named


RETRY_FRESH_S = float(os.environ.get("EAR_BRIDGE_RETRY_FRESH_S", "6") or 0)


def quiet_retry_ok(err: BaseException, *, spoken: bool, elapsed_s: float) -> bool:
    """Ask the chat service once more? Only an HTTP 403 / 429 / 5xx that is not a refused key, before any of the answer
    was spoken, within RETRY_FRESH_S of the question."""
    code = _http_code(err)
    if RETRY_FRESH_S <= 0 or spoken or elapsed_s > RETRY_FRESH_S or code is None:
        return False
    if model_refused(err):
        return False                      # round 17: a refusal is refused again (.101: the retry was the second 403)
    if code == 403 or code == 429 or 500 <= code < 600:
        return not key_refused(err)
    return False


def gateway_error_line(who: str | None, refused: bool) -> str:
    """What she says when the chat call failed (see KEY_REFUSED_LINE)."""
    if os.environ.get("EAR_BRIDGE_KEY_REFUSED_SAY", "1").strip().lower() in ("0", "off", "false", "no"):
        return f"{(who or 'them').capitalize()}'s desk is quiet. Try once more."
    return KEY_REFUSED_LINE if refused else GATEWAY_DOWN_LINE


_FINISH_RE = re.compile(rb'"finish_reason"\s*:\s*"(\w+)"')


# A DUMP OF WHAT HER BRAIN IS SENT (EAR_BRIDGE_DEBUG_DUMP_DIR=<folder>, 2026-11-29, builder B2 for foreman ff; a DEBUG
# seam for a gate run, OFF by default and never in the shipped defaults): every ask of _stream_chat_text writes one json
# file - the request body as sent (messages, tools, sampling), the raw reply text, the tool calls collected, the reply
# meta (finish_reason ...), the error if any, the times. The key is never written (it is not in the body).
_DUMP_SEQ = {"n": 0}
_DUMP_LOCK = threading.Lock()


def _debug_dump_dir() -> str:
    return str(os.environ.get("EAR_BRIDGE_DEBUG_DUMP_DIR", "") or "").strip()


def _stream_chat_text(url: str, payload: dict, **kw) -> str:
    with brain_signal.working("brain request"):   # b30 12-18: the drawn head learns 'brain starting' first
        _t0, _out, _err = time.time(), "", None
        try:
            _out = _stream_chat_text_dumped(url, payload, **kw)
            return _out
        except BaseException as _e:  # noqa: BLE001 - one row, then raised as before
            _err = _e
            raise
        finally:
            display_call.answer_row(payload, kw, _out, _err, int((time.time() - _t0) * 1000))   # b31 12-27 (S100 B): one row per brain answer, with its finish reason


def _stream_chat_text_dumped(url: str, payload: dict, **kw) -> str:
    d = _debug_dump_dir()
    if not d or (privacy_calls.on() and office_clean.skip_dump()):    # part Q2: no request file while Office holds a document open
        return _stream_chat_text_raw(url, payload, **kw)
    with _DUMP_LOCK:
        _DUMP_SEQ["n"] += 1
        n = _DUMP_SEQ["n"]
    t0 = time.time()
    rec: dict = {"seq": n, "t_sent": round(t0, 3), "url": url, "session_id": kw.get("session_id"),
                 "request": json.loads(json.dumps(camera_call.sanitize_payload(payload), default=str))}
    try:
        out = _stream_chat_text_raw(url, payload, **kw)
        rec["reply"] = str(out)
        return out
    except BaseException as e:  # noqa: BLE001 - written, then raised as before
        rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:300])
        raise
    finally:
        rec["ms"] = int((time.time() - t0) * 1000)
        c = kw.get("calls")
        try:
            rec["tool_calls"] = [dict(x) for x in (c.done() if c is not None else [])]
        except Exception:  # noqa: BLE001
            rec["tool_calls"] = None
        m = kw.get("meta")
        rec["meta"] = {k: v for k, v in (m or {}).items() if isinstance(v, (str, int, float, bool, type(None)))}
        try:
            Path(d).mkdir(parents=True, exist_ok=True)
            (Path(d) / ("%d-%04d.json" % (int(t0 * 1000), n))).write_text(json.dumps(rec, indent=1, default=str),
                                                                          encoding="utf-8")
        except OSError:
            pass                                    # a dump never stops her answer


def _think_tail_cut(acc: str, m: int, meta, session_id) -> str:
    """(build 25, EAR_BRIDGE_THINK_TAIL_DOUBLE) the reply ends at the stray mark; the copy after it is logged, not said."""
    _log({"event": "think_tail_cut", "seq": _DUMP_SEQ["n"] if _debug_dump_dir() else None, "session": session_id,
          "chars": len(acc), "kept": m, "dropped": acc[m:m + 160]})
    if meta is not None:
        meta["think_tail_cut"] = True
        meta["think_tail_dropped_chars"] = len(acc) - m
    return acc[:m].rstrip()


def _stream_chat_text_raw(
    url: str,
    payload: dict,
    *,
    key: str = "",
    timeout: float | None = 90.0,
    session_id: str | None = None,
    on_delta=None,
    on_tool=None,
    on_tool_info=None,
    meta: dict | None = None,
    stop=None,
    calls=None,
) -> str:
    """OpenAI-style SSE. stop(), when given and true, ends the read early with what has come (round 15: the turn is
    being asked again). on_delta(accum) after each content piece. meta, when given, gets "finish_reason" (round 15:
    "length" means the reply stopped on its token budget, mid-sentence).

    If the server ignores stream=true and returns JSON, that still works —
    on_delta fires once with the full text (no TTFS win).

    on_tool(len(accum)) fires at each tool event frame (`event: <...>.tool.progress`, connect.tool_event): the text
    before the LAST such mark is what she said while reaching for a tool, the text
    after it is her answer (see AfterTool).
    """
    privacy_calls.brain_gate(url)                   # build 31: in Office nothing is sent to a brain that is not on this computer
    body = dict(payload)
    body["stream"] = True
    claude_wire(body, url)                          # round 17: no temperature to Anthropic's compatibility layer
    data = json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    hdr = connect.session_header()
    if session_id and hdr:
        headers[hdr] = session_id
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    acc = ""
    _st = {"sent": time.time(), "hdr": None, "first": False}          # 11-25 stamps: her reply's model call
    if on_delta is not None:
        _od = on_delta

        def on_delta(*a, **k):                                         # noqa: F811 - the same callback, stamped once
            if not _st["first"]:
                _st["first"] = True
                _log({"event": "model_stamps", "t_sent": round(_st["sent"], 3),
                      "headers_ms": int(((_st["hdr"] or _st["sent"]) - _st["sent"]) * 1000),
                      "first_delta_ms": int((time.time() - _st["sent"]) * 1000)})
            return _od(*a, **k)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        _st["hdr"] = time.time()
        ct = (r.headers.get("Content-Type") or "").lower()
        if "event-stream" not in ct:
            raw = r.read().decode()
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                return ""
            acc = _extract_chat_text(obj)
            if calls is not None and isinstance(obj, dict):
                calls.message(obj)                  # round 26: her display tool's call in a whole reply
            if meta is not None:
                try:
                    meta["finish_reason"] = (obj.get("choices") or [{}])[0].get("finish_reason")
                except Exception:  # noqa: BLE001
                    pass
            if tool_markup.on():
                _full = acc
                acc, _marked = tool_markup.clip(acc)
                if _marked and meta is not None:
                    meta["tool_markup"] = True
                    meta["tool_markup_lost"] = tool_markup.lost_summary(_full[len(acc):])
                    meta["tool_markup_raw"] = _full[len(acc):][:2000]
            if think_tail.on():
                _r = think_tail.check(acc, done=True)
                if _r is not None and _r[0] == "cut":
                    acc = _think_tail_cut(acc, _r[1], meta, session_id)
            if on_delta and acc:
                on_delta(acc)
            return acc
        buf = b""
        tool_data_next = False  # L: the data line after a tool event carries {tool, label, status}
        _guard = runaway.on()
        _tt = think_tail.on()
        _tt_open = _tt                            # build 25: still watching for a stray </think> seam
        _ran = False
        while not _ran:
            if stop is not None and stop():
                if meta is not None:
                    meta["abandoned"] = True
                return tool_markup.clip(acc)[0] if tool_markup.on() else acc
            chunk = r.read(256)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if on_tool and connect.is_tool_event_line(line):
                    _TOOL_EVENTS["seen"] += 1
                    on_tool(len(acc))
                    tool_data_next = on_tool_info is not None
                    continue
                if tool_data_next and line.startswith(b"data:"):
                    tool_data_next = False
                    try:
                        on_tool_info(json.loads(line[5:].decode("utf-8", errors="replace").strip() or "{}"))
                    except Exception:
                        pass
                    continue
                if calls is not None:
                    calls.line(line)                # round 26: her display tool's call, folded as it streams
                if meta is not None and b"finish_reason" in line:
                    fm = _FINISH_RE.search(line)
                    if fm:
                        meta["finish_reason"] = fm.group(1).decode("ascii", "replace")
                piece = sse_delta_text(line.decode("utf-8", errors="replace"))
                if piece is None:
                    continue
                if piece == "":
                    break
                acc += piece
                if _guard and re.search(r"[.!?\n\[\]:]", piece):            # a sentence end, or a bracket line
                    _rc = runaway.check(acc)
                    if _rc is not None:
                        _c, _why = _rc
                        _log({"event": "runaway_cut", "why": _why, "chars": len(acc), "kept": _c, "copy": acc[:_c][-120:],
                              "line": acc[_c:_c + 120] if _why == "written_tool" else ""})
                        acc = acc[:_c].rstrip()
                        if meta is not None:
                            meta["runaway"] = True
                        _ran = True
                if _tt_open and not _ran and "</think>" in acc.lower():
                    _r = think_tail.check(acc)
                    if _r is None:
                        _tt_open = False                                # new words after the mark: spoken as before
                    elif _r[0] == "cut":
                        acc = _think_tail_cut(acc, _r[1], meta, session_id)
                        _tt_open = False
                        _ran = True
                if on_delta:
                    _spk = tool_markup.speakable_prefix(acc) if tool_markup.on() else acc
                    if _tt_open:
                        _spk = think_tail.speakable_prefix(_spk)        # a tail after the mark waits for its verdict
                    on_delta(runaway.speakable_prefix(_spk) if _guard else _spk)
                if _ran:
                    break
    if tool_markup.on():
        _held = tool_markup.speakable_prefix(acc) != acc     # the last on_delta left a trailing '<...' waiting
        _full = acc
        acc, _marked = tool_markup.clip(acc)
        if _marked:
            if meta is not None:
                meta["tool_markup"] = True
                meta["tool_markup_lost"] = tool_markup.lost_summary(_full[len(acc):])
                meta["tool_markup_raw"] = _full[len(acc):][:2000]
        elif _held and on_delta and acc:
            on_delta(acc)                                   # it was not a tag: it is spoken now
    if _tt_open and not _ran and acc:
        _r = think_tail.check(acc, done=True)
        if _r is not None and _r[0] == "cut":
            acc = _think_tail_cut(acc, _r[1], meta, session_id)
        elif think_tail.speakable_prefix(acc) != acc and on_delta:
            on_delta(acc)                                   # a held tail was new words after all: spoken now
    if _guard and not _ran and on_delta and acc and runaway.speakable_prefix(acc) != acc:
        on_delta(acc)                                       # a held '[...' line was not a tool call: it is spoken now
    return acc


def _job_turn_tools(tools: list, user_text: str) -> list:
    """(EAR_BRIDGE_JOB_NO_BOARD, default 1) A document job's turn does not offer the board (live run 2 bench: with it the brain worked
    serially, read one, mark one, and the rounds ran out before the fill); the work page is the job's board. A board already up stays."""
    if not job_hold._flag("EAR_BRIDGE_JOB_NO_BOARD") or not job_hold.on() or not job_hold.job_ask(user_text):
        return tools
    return [t for t in tools if str(((t or {}).get("function") or {}).get("name") or "") != "board"]


def _queue_tools_again() -> bool:
    """(EAR_BRIDGE_QUEUE_TOOL_ROUNDS, default 1, 12-18) the ask after a queue tool (job_status ...) keeps the tools, as after her other own
    tools. Off = it was asked with tool_choice none, and a brain that wanted another call wrote it as text (the film's turn 2)."""
    return os.environ.get("EAR_BRIDGE_QUEUE_TOOL_ROUNDS", "1").strip().lower() not in ("0", "false", "no", "off", "")


def _markup_to_calls(meta: dict, calls, where: str = "") -> bool:
    """(14 Dec live run 2, EAR_BRIDGE_TOOL_MARKUP_RUN) The call she wrote as text is folded into this round's calls when it is
    read-only and local (tool_markup.runnable: the reasons are there); it then runs through the same rounds and the same gate as a
    real call. Once per turn. True = folded: no re-ask, the loop goes on to run it."""
    if calls is None or meta.get("markup_run_done") or not meta.get("tool_markup"):
        return False
    run = tool_markup.runnable(str(meta.get("tool_markup_raw") or ""))
    if not run:
        return False
    for i, (name, args) in enumerate(run):
        calls.fold([{"index": i, "id": "markup%d" % i, "function": {"name": name, "arguments": json.dumps(args)}}])
    meta.pop("tool_markup", None)
    meta.pop("tool_markup_raw", None)
    meta.pop("tool_markup_lost", None)
    meta["markup_run_done"] = True
    _log({"event": "tool_markup_run", "tools": [n for n, _a in run]})
    _log({"event": "markup_call_run", "where": where, "tools": [n for n, _a in run]})
    return True


def _markup_first_round(payload: dict, head: str, gw: dict, session_id, meta: dict, stop, on_delta, pace_ahead=None):
    """(12-18) The FIRST ask of a turn (or a retry ask) wrote a well-formed read-only call as text and ran none: the same parser
    folds it into a real call and the turn goes through its rounds and its gate as for any call. (True, the whole reply) when it
    ran; (False, "") when nothing was runnable (the caller re-asks, as before). Once per turn (_markup_to_calls)."""
    if not (tool_markup.on() and meta.get("tool_markup") and payload.get("tools")):
        return False, ""
    calls = display_call.Calls()
    if not _markup_to_calls(meta, calls, where="first_ask"):
        return False, ""
    if OWN_TOOL_GUARD and not _all_public([str(c.get("name") or "") for c in calls.calls.values()]):
        speculate.tool_guard(id_gate.tool_guard(lambda n: None, lambda: _get(PRESENCE, timeout=1.0), _log))(len(head or ""))
    return True, _display_round(payload, head or "", calls, gw, session_id, meta, stop, on_delta, pace_ahead=pace_ahead)


def _markup_reask(payload: dict, msgs: list, head: str, gw: dict, session_id, meta: dict, stop, on_delta) -> str:
    """Her last ask came back with tool-call markup written as text (cut 6, tool_markup.py): ask ONCE more, no tool (tool_choice none), with
    the note to answer in plain words from the results. Returns what she says (the words before the markup stay in `head`)."""
    _lost = meta.pop("tool_markup_lost", "")
    meta.pop("tool_markup", None)
    again = dict(payload, messages=list(msgs) + ([{"role": "assistant", "content": head}] if head else [])
                 + [{"role": "user", "content": display_truth.own_note(tool_markup.FINAL_NOTE)}], tool_choice="none")
    _log({"event": "tool_markup_reask", "profile": gw["profile"], "words_before": len(head), "lost": _lost})

    def _m(acc2: str) -> None:
        on_delta((head + " " + acc2).strip() if head else acc2)
    try:
        out = _stream_chat_text(gw["url"], again, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                session_id=session_id, on_delta=_m, meta=meta, stop=stop, calls=None)
    except Exception as e:  # noqa: BLE001
        _log({"event": "tool_markup_reask_error", "profile": gw["profile"], "error": str(e)[:200]})
        return ""
    meta.pop("tool_markup", None)                              # asked once: never twice
    return out


def _job_hold_reply(content: str, raw: str, payload: dict, gw: dict, session_id, rm: dict, stop, on_delta) -> str:
    """(build 29 part S items 4 and 5, EAR_BRIDGE_JOB_HOLD) The turn's closing words. A file written this turn gets the
    bridge's own done line (unless the reply already names the file). A turn where a tool ran never ends on the empty-reply
    line: the ask is made again (at most CONTINUE_MAX times) with the job's finished results in front of it, so the turn
    goes on to the next round."""
    if job_hold.recheck_on() and display_call.end_recheck(DISPLAY_TOOL_URL):
        _log({"event": "job_end_recheck", "profile": gw["profile"]})     # live run 2: the second check ran by itself
    line = job_hold.take_done_line()
    if line:
        name = re.search(r"file (.+?) is written", line)
        _norm = lambda t: re.sub(r"[\s_\-]+", " ", str(t or "")).strip().lower()     # noqa: E731
        if name and _norm(name.group(1)) in _norm(content):
            return content
        rm["job_done"] = True                      # part S3: the skills one-line rule does not cut this turn's closing words
        _log({"event": "job_done_line", "line": line[:200], "model": (content or "")[:120]})
        # (14 Dec live run 2) the done line goes LAST: her lead-in was already on the air, and a reply that does not begin with it
        # left the rest unspoken (rest_empty: 'the reply does not begin with the clause'); the log joined it the same way
        _body = " ".join(content.split())[:600] if (content or "").strip() else ""
        if _body and job_hold.one_pair_order_on():
            # her own words end at a WHOLE sentence before the done line (the 600 cut, or a stream that stopped mid-word, was
            # spoken as 'The loa Done.' in the real-brain runs): cut back to the last sentence end; none = the done line alone
            _ends = [m.end() for m in re.finditer(r"[.!?][\"')\]]*(?=\s|$)", _body)]
            _body = _body[: _ends[-1]].strip() if _ends else ""
            return (_body + " " + line) if _body else line
        return (line + " " + _body) if _body else line
    if (content or "").strip() or not rm.get("tools_ran") or (stop is not None and stop()):
        return content
    _log({"event": "fallback_raw", "where": "tools_ran", "raw": job_hold.raw_clip(raw)})
    for n in range(job_hold.CONTINUE_MAX):
        note = display_truth.own_note(job_hold.CONTINUE_NOTE + (job_hold.record_note(is_user=local_docs._is_user()) or ""))
        again = dict(payload, messages=list(payload["messages"]) + [{"role": "user", "content": note}])
        again.pop("tool_choice", None)
        c2 = display_call.Calls() if again.get("tools") else None
        _log({"event": "job_continue", "n": n + 1})
        try:
            more = _stream_chat_text(gw["url"], again, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                     session_id=session_id, on_delta=None, meta=rm, stop=stop, calls=c2)
            if c2:
                more = _display_round(again, more, c2, gw, session_id, rm, stop, on_delta)
        except Exception as e:  # noqa: BLE001 - the turn still ends in a line
            _log({"event": "job_continue_error", "error": str(e)[:200]})
            break
        line = job_hold.take_done_line()
        if line:
            return line
        if not c2:
            rm["last_round_words"] = more or ""        # b31 12-24 (empty_reply.py): this ask ended with no call: its words are the last
        more = spoken_from_reply(re.sub(r"<think>[\s\S]*?</think>", " ", more or "", flags=re.I))
        if more.strip():
            return more.strip()
        if stop is not None and stop():
            break
    return content


def _spoken_trace_reply(content: str, user_text: str, payload: dict, gw: dict, session_id, rm: dict, stop, level: str) -> str:
    """(b30 12-18, CRISSA_SPOKEN_TRACE, spoken_trace.py) The figures of the finished reply, in a turn of an open document job, are traced
    against the documents read, the calculations run and the User's words; an untraced figure or a state word the records do not show
    gets ONE repair round (the brain is handed its draft and the record), else it is spoken marked as an estimate. `report` (shipped)
    logs what it would have done and changes nothing. A turn whose closing words are the bridge's own done line is not traced."""
    if (spoken_trace.mode() == "off" or not (content or "").strip() or rm.get("job_done") or (stop is not None and stop())
            or not (level in USER_LEVELS and local_docs._is_user())):
        return content

    def _ask(note: str) -> str:
        again = dict(payload, messages=list(payload["messages"]) + [{"role": "assistant", "content": content},
                                                                     {"role": "user", "content": display_truth.own_note(note)}])
        again.pop("tool_choice", None)
        c2 = display_call.Calls() if again.get("tools") else None
        more = _stream_chat_text(gw["url"], again, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                 session_id=session_id, on_delta=None, meta={}, stop=stop, calls=c2)
        if c2:
            more = _display_round(again, more, c2, gw, session_id, rm, stop, lambda _b: None)
        return more

    return spoken_trace.apply(content, user_text=user_text, messages=payload.get("messages"), ask=_ask, log=_log,
                              clean=lambda t: _for_display(spoken_from_reply(re.sub(r"</?think>", " ", re.sub(r"<think>[\s\S]*?</think>", " ", t, flags=re.I), flags=re.I))))


def _runaway_finish(payload: dict, head: str, gw: dict, session_id, meta: dict, stop, on_delta) -> str:
    """Her ask ran away (runaway.py: one sentence over and over, or a tool call written as text) and was cut; `head` is what
    it kept, already on the air. The turn is FINISHED (foreman 02, 2026-12-03, his 'that has looped on me twice'): asked
    ONCE more, the kept text as her words (the repeated sentence once, never its copies) and runaway.NOTE, or NOTE_LEAD when
    the kept text only promised a look-up, with her tools. The second ask is HELD, not spoken as it streams, so a second
    run-away is never on the air: its words go out whole once it ended well (a tool call goes on to its round, which
    speaks as usual). A second run-away, an empty answer or an error: she says runaway.GIVE_UP. Returns her whole reply.
    Kill: EAR_BRIDGE_RUNAWAY_RETRY=0."""
    meta.pop("runaway", None)
    head = (head or "").strip()
    lead = runaway.lead_in_only(head)
    again = dict(payload, messages=list(payload["messages"]) + ([{"role": "assistant", "content": head}] if head else [])
                 + [{"role": "user", "content": display_truth.own_note(runaway.NOTE_LEAD if lead else runaway.NOTE)}])
    _log({"event": "runaway_retry", "profile": gw["profile"], "kept": len(head), "lead_in": lead})

    def _say(more: str) -> None:
        on_delta((head + " " + more).strip() if head else more)
    c2 = display_call.Calls() if again.get("tools") else None
    why, more = "", ""
    try:
        more = _stream_chat_text(gw["url"], again, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                 session_id=session_id, on_delta=None, meta=meta, stop=stop, calls=c2)
        if meta.pop("runaway", None):
            why = "ran_away"
        elif c2:
            if more.strip():
                _say(more)
            more = _display_round(again, more, c2, gw, session_id, meta, stop, _say)
        elif tool_markup.on() and meta.get("tool_markup"):
            _mk_ok, _mk_out = _markup_first_round(again, more, gw, session_id, meta, stop, _say)
            more = _mk_out if _mk_ok else (more + " " + _markup_reask(again, again["messages"], more, gw, session_id, meta, stop, _say)).strip()
        elif more.strip():
            _say(more)
        if not why and not more.strip():
            why = "empty"
    except Exception as e:  # noqa: BLE001 - the turn still ends in a line of hers
        why = "error"
        _log({"event": "runaway_retry_error", "profile": gw["profile"], "error": str(e)[:200]})
    if why and not (stop is not None and stop()):
        _log({"event": "runaway_give_up", "profile": gw["profile"], "why": why})
        _say(runaway.GIVE_UP)
        return (head + " " + runaway.GIVE_UP).strip()
    _log({"event": "runaway_retry_done", "profile": gw["profile"], "why": why or "ok", "chars": len(more)})
    return (head + " " + more).strip() if head else more.strip()

# A READING COMES FROM A SOURCE (EAR_BRIDGE_READ_SOURCE, reading_source.py; share DESIGN-20261205-readings-from-a-source.md)
def read_memory_catch_on() -> bool:
    """(H1) EAR_BRIDGE_READ_MEMORY_CATCH=1: a long reading with no source and no from-memory opener is never spoken as is."""
    return os.environ.get("EAR_BRIDGE_READ_MEMORY_CATCH", "0").strip().lower() in ("1", "true", "yes", "on")


def _offer_title(system_note: str) -> str:
    m = re.search(re.escape(READ_OFFER_NOTE.split("%s")[0]) + r"(.+?)\.(?:\s|$)", system_note or "")
    return m.group(1).strip() if m else ""


def _named_title(user_text: str, title: str = "") -> str:
    n = reading_source.named_for(user_text, title)
    return reading_source.display_title(n) if n else (title or "that")


def empty_reply_cause(where: str, raw: str, before_plan: str, rm: dict) -> str:
    """(b31 12-24, CRISSA_READ_NOT_FOUND_PLAIN) WHY a turn ended in the empty-reply line, from facts the turn holds. Roads that reach it
    (crissa_reply, the two `return` sites): the brain sent nothing / only a think block (no_output / thinking_only); the planning-sentence
    filter dropped the whole reply (planning_dropped; cured by EAR_BRIDGE_NEVER_EMPTIED / SAY_KEEPS when on); a later stage emptied it
    (display clean, job hold, spoken trace: emptied_later); the callout trim emptied it (callout_trim); a reading whose text was not
    found (reading_not_found: cured by the miss line when the switch is on)."""
    if str(rm.get("reading_source") or "") == "none":
        return "reading_not_found"
    if where == "callout":
        return "callout_trim"
    if not (raw or "").strip():
        return "no_output"
    if not (before_plan or "").strip():
        return "thinking_only"
    try:
        planned_away = not spoken_from_reply(before_plan).strip()
    except Exception:  # noqa: BLE001
        planned_away = False
    return "planning_dropped" if planned_away else "emptied_later"


def _log_empty_reply(where: str, raw: str, before_plan: str, rm: dict, gw: dict) -> None:
    if not (reading_source.not_found_on() or empty_reply.on()):
        return
    try:
        _log({"event": "empty_reply", "where": where, "cause": empty_reply_cause(where, raw, before_plan, rm),
              "profile": (gw or {}).get("profile"), "raw_chars": len(raw or ""), "plan_chars": len(before_plan or "")})
    except Exception:  # noqa: BLE001 - a log row never changes the turn
        pass


def _empty_reply_end(where: str, raw: str, before_plan: str, rm: dict, gw: dict, stop, *, tools: bool, after_tool: bool,
                     reading: bool = False) -> tuple[str, str]:
    """(b31 12-24, empty_reply.py, CRISSA_EMPTY_REPLY_CURES) A turn with nothing left to say: (what it says, how). A stopped turn owes
    nothing (''); the words written after the last tool are the answer (how = 'after_tool_words': the caller sends them on through the
    checks of any answer; never on a reading ask, whose own filter dropped them); else one plain line that says what happened, or the
    old line where no cause is known. Switch off = the old line and the old row."""
    if not empty_reply.on():
        _log_empty_reply(where, raw, before_plan, rm, gw)
        return empty_reply.OLD_LINE, "old_line"
    try:
        stopped = bool(rm.get("abandoned")) or bool(stop is not None and stop())
        tail = ""
        if tools and not stopped and not reading:
            tail = empty_reply.after_tool_words(before_plan, last_round=rm.get("last_round_words"), after_tool=after_tool)
            tail = _for_display(strip_tool_record(tail)) if tail else ""
        line, cause, how = empty_reply.end(empty_reply_cause(where, raw, before_plan, rm), stopped=stopped,
                                           asked_again=bool(rm.get("empty_asked_again")), written=str(rm.get("written_form") or ""),
                                           tools=tools, tail=tail)
        _log({"event": "empty_reply_cured" if how == "after_tool_words" else "empty_reply", "where": where, "cause": cause, "how": how,
              "profile": (gw or {}).get("profile"), "raw_chars": len(raw or ""), "plan_chars": len(before_plan or ""),
              "finish": rm.get("finish_reason"), "asked_again": bool(rm.get("empty_asked_again")), "tools": bool(tools),
              "said_chars": len(line)})
        return line, how
    except Exception as e:  # noqa: BLE001 - the turn still ends in a line
        _log({"event": "empty_reply_error", "error": str(e)[:200]})
        return empty_reply.OLD_LINE, "old_line"


def _said_in_sentences(written: str, payload: dict, gw: dict, session_id, rm: dict, stop) -> str:
    """(b31 12-24, empty_reply.py) The reply was only a table or a code block, so the display clean removed every character of it. The
    brain is handed its own reply and asked ONCE for the same answer as spoken sentences (empty_reply.SAY_IT_NOTE, no tool); '' when
    that brought no words either: the turn then ends in the plain line that names what came (rm['written_form'])."""
    rm["written_form"] = empty_reply.written_kind(written)
    if not empty_reply.say_it_on():
        return ""                                  # CRISSA_EMPTY_REPLY_CURES=plain: no new words to the brain; the line names what came
    again = dict(payload, messages=list(payload["messages"]) + [{"role": "assistant", "content": written},
                                                                 {"role": "user", "content": display_truth.own_note(empty_reply.SAY_IT_NOTE)}],
                 tool_choice="none")
    try:
        more = _stream_chat_text(gw["url"], again, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                 session_id=session_id, on_delta=None, meta=rm, stop=stop, calls=None)
    except Exception as e:  # noqa: BLE001 - the turn still ends in a line
        _log({"event": "empty_reply_say_it_error", "profile": gw["profile"], "error": str(e)[:200]})
        return ""
    more = _for_display(spoken_from_reply(empty_reply.words(more)))
    if not more.strip() or (stop is not None and stop()):
        return ""
    _log({"event": "empty_reply_cured", "where": "display_clean", "cause": "written_form", "how": "said_in_sentences",
          "profile": gw["profile"], "kind": rm.pop("written_form", ""), "raw_chars": len(written), "said_chars": len(more)})
    return more


def _read_not_found(payload, name: str, gw, session_id, rm: dict, stop, on_delta, rec: dict | None = None) -> str:
    """Nothing found: one ask, no tools; she may recite at her judgement only if she OPENS by saying it is from memory
    (held until the opener is seen); a long answer without one is dropped for one line (never a silent recital).
    (b31 12-24, CRISSA_READ_NOT_FOUND_PLAIN) `rec` = resolve()'s record: a chapter past the end of a known book is answered with the
    book's length and NO brain ask (the brain cannot recite what does not exist); every other miss, whatever the brain's reply (empty, a
    short line, a dropped recital, an error), ends in reading_source.not_found_line (the title understood, where it looked, the next
    step), and a row `read_not_found` says why. Only a recital that OPENS from memory is spoken as the brain gave it."""
    plain = reading_source.not_found_on() and rec is not None
    if plain:
        _nn = rec.get("named") or {}
        _line = reading_source.not_found_line(name, _nn, rec)
        _asked = list(_nn.get("chapters") or []) + ([_nn["chapter"]] if _nn.get("chapter") else [])
        _total = reading_source.BIBLE_CHAPTERS.get(str(_nn.get("book") or ""))
        if _total and _asked and max(_asked) > _total:
            _log({"event": "read_not_found", "why": "past_the_end", "named": name[:80], "chapters_in_book": _total, "asked": _asked[:6]})
            return _line
    ask = dict(payload, messages=[dict(payload["messages"][0], content=str(payload["messages"][0].get("content") or "")
                                       + reading_source.NOT_FOUND_NOTE % name)] + list(payload["messages"][1:]))
    ask.pop("tools", None)
    ask.pop("tool_choice", None)
    _rb = reply_budget(reading=True)
    if _rb:
        ask["max_tokens"] = _rb
    box: dict = {"ok": None}

    def _d(acc: str) -> None:
        if box["ok"] is None:
            if reading_source.opens_from_memory(acc):
                box["ok"] = True
            elif len(acc) >= READ_SHORT_CHARS:
                box["ok"] = False
                return
            else:
                return
        if box["ok"]:
            on_delta(acc)
    _err = False
    try:
        out = _stream_chat_text(gw["url"], ask, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                session_id=session_id, on_delta=_d, meta=rm,
                                stop=lambda: box["ok"] is False or bool(stop is not None and stop()))
    except Exception as e:  # noqa: BLE001 - the miss line stands in (switch on); off = the error goes up as before
        if not plain or (stop is not None and stop()):
            raise
        _err = True
        out = ""
    out = str(out or "").strip()
    if plain and not reading_source.opens_from_memory(out):
        why = ("brain_error" if _err else "empty" if not out
               else "recital_dropped" if (box["ok"] is False or len(out) >= READ_SHORT_CHARS) else "short_line_replaced")
        if why == "recital_dropped":
            _log({"event": "read_memory_caught", "where": "not_found", "chars": len(out)})
        _log({"event": "read_not_found", "why": why, "named": name[:80], "tried": rec.get("tried") or []})
        return _line
    if box["ok"] is False or (len(out) >= READ_SHORT_CHARS and not reading_source.opens_from_memory(out)):
        _log({"event": "read_memory_caught", "where": "not_found", "chars": len(out)})
        return reading_source.say_back_miss(name, "I couldn't find %s in your files, my knowledge or on the web." % name)
    if reading_source.opens_from_memory(out):
        reading_source.note_recital(name)
    return out


def _read_source_turn(payload, user_text: str, gw, session_id, rm: dict, stop, on_delta, *, private: bool,
                      title: str = "", pre=None) -> str | None:
    """EAR_BRIDGE_READ_SOURCE: find the text before the brain is asked (reading_source.resolve), show it by the display
    tool's own document call, and read it by the read-from-shown road; the brain gets ONE short lead-in ask (no tools).
    payload / gw None (a guest's turn): no brain ask, a fixed lead-in. None = fall back to today's road."""
    t0 = time.time()
    try:
        doc, rec = pre if pre else reading_source.resolve(user_text, private=private, title=title)
    except Exception as e:  # noqa: BLE001
        _log({"event": "reading_source_error", "error": "%s: %s" % (type(e).__name__, str(e)[:160])})
        return None
    name = (doc or {}).get("title") if pre else _named_title(user_text, title)
    if rec.get("named") is None:
        return None                                       # no title to look for: today's road
    if doc is None:
        rm["reading_source"] = "none"
        _log({"event": "reading_source", "step": "none", "tried": rec.get("tried"), "named": rec.get("named"),
              "private": private, "ms": int((time.time() - t0) * 1000)})
        if payload is None or gw is None:
            if reading_source.not_found_on():
                return reading_source.not_found_line(name, rec.get("named"), rec)       # b31 12-24: what it looked for, where, what next
            return reading_source.say_back_miss(name, reading_source.NOT_FOUND_LINE % name)
        return _read_not_found(payload, name, gw, session_id, rm, stop, on_delta, rec)
    dargs = display_call.reading_shape({"what": "document", "title": doc["title"], "text": doc["text"]})   # b30 12-17: the Reader
    if doc.get("step") in ("workspace", "knowledge") or doc.get("step") == "library":          # b30 RULE 1: HIS file, shown and said, needs the Secure room
        _wait = _secure_room_say("read_source", doc["text"])
        if _wait:
            rm["reading_source"] = doc["step"]
            rm["finish_reason"] = "stop"
            on_delta(_wait)
            return _wait
        try:
            if _tgc.secure_room_mode() != "off":
                dargs["secure"] = True                          # the card is marked: hidden if the room stops being Secure
        except Exception:  # noqa: BLE001
            pass
    res = display_call._post_tool(DISPLAY_TOOL_URL, {"name": "display", "arguments": dargs}, timeout=20.0)
    if not str(res).startswith("shown"):
        _log({"event": "reading_source_not_shown", "step": doc["step"], "result": str(res)[:160]})
        return None
    ran = [reading_source.shown_entry(doc, dargs, res)]
    if doc.get("lib"):
        library.begin_reading(doc, _screen_now)             # b30 12-17: the bookmark follows the reading
    board_pin_new_page(json.dumps(dargs))
    own_tools.note_ran(ran)
    if todo_carry.carry_on():
        todo_carry.CARRY.note_ran(ran)
    _title, _text = todo_carry.shown_text(ran)
    _text, _rc = reading_source.voice_text(_text, user_text)     # b30 12-17 (CRISSA_READING_CLEAN): the reading starts at the text
    if _rc:
        _log({"event": "reading_clean", "title": _title[:80], **_rc})
    _voice, _nums = todo_carry.text_for_voice(_text, _title)
    line, asks = "", 0
    if payload is not None and gw is not None:
        ask = dict(payload, messages=list(payload["messages"]) + [
            {"role": "user", "content": display_truth.own_note(reading_source.LEAD_NOTE % (doc["title"], doc["where"]))}], max_tokens=40)
        ask.pop("tools", None)
        ask.pop("tool_choice", None)
        reasoning_first.strip_cap(ask)
        try:
            asks = 1
            line = _stream_chat_text(gw["url"], ask, key=gw["key"], timeout=6.0, session_id=None)
        except Exception as e:  # noqa: BLE001 - the fixed lead-in stands in
            _log({"event": "reading_source_lead_error", "error": type(e).__name__})
    lead = reading_source.clean_lead_in(line, doc) or reading_source.lead_in_fallback(doc)
    if doc.get("place_note"):
        lead = doc["place_note"] + " " + lead      # (b30 12-18, CRISSA_READ_ASKED_PLACE) the asked place was not found: said first
    rm["read_from_shown"] = True
    _READ_DOWN["want"] = reading_view() == "down"     # (item 15) this turn's long reading may be read heads-down
    rm["reading_source"] = doc["step"]
    rm["finish_reason"] = "stop"
    reading_source.recital_clear()
    _log({"event": "reading_source", "step": doc["step"], "ref": str(doc.get("ref") or "")[:160], "chars": len(_voice),
          "ms": int((time.time() - t0) * 1000), "brain_asks": asks, "private": private, "tried": rec.get("tried"),
          "lead_in": lead[:80], "numbers_dropped": _nums})
    head = lead + "\n\n" + _voice
    her_words.reading(reading_source.log_line(doc), lead)   # b30 12-17: the log gets one line, not the read text
    valve_known_note(head, doc.get("title") or "")    # (b26 relief valve) a known text: the valve predicts it
    on_delta(head)
    return head


def _library_turn(user_text: str, payload, gw, session_id, rm: dict, stop, on_delta, screen=None) -> str | None:
    """(b30 12-17, library.py, CRISSA_LIBRARY) the User's library and intake asks, answered here with no brain ask: 'what's in my
    library', 'save this book', 'keep reading the Iliad' / 'where were we' (from the saved place, out of the library file), 'that's a
    study', 'what's in my intake', 'take in the new files'. None = not one of these (or a text that is not in the library): today's road."""
    ask = library.parse(user_text)
    if not ask:
        return None
    op = ask["op"]
    say = None
    try:
        if op == "list":
            say = library.list_line()
        elif op == "intake_list":
            say = library.intake_line()
        elif op == "intake_take":
            say = library.take_in()
        elif op == "kind":
            say = library.kind_line(ask["kind"])
        elif op == "save":
            sc = (screen() if callable(screen) else _screen_now()) or {}
            n = reading_source.LAST.get("named") or {}
            fresh = time.time() - float(reading_source.LAST.get("at") or 0) < reading_source.LAST_TTL_S
            title = ask.get("title") or (str(n.get("title") or "") if fresh else "") or str(sc.get("doc_title") or "")
            ref = str(reading_source.LAST.get("ref") or "") if fresh and not ask.get("title") else ""
            say = library.save_text(title, str(n.get("author") or "") if fresh and not ask.get("title") else "", ask.get("kind", ""), ref)
        elif op == "continue":
            sc = (screen() if callable(screen) else _screen_now()) or {}
            fresh = time.time() - float(reading_source.LAST.get("at") or 0) < reading_source.LAST_TTL_S
            shown = str(sc.get("doc_title") or sc.get("title") or "") if sc.get("up") else ""
            e = library.pick_continue(ask.get("title", ""), shown, last_recent=fresh and bool(reading_source.LAST.get("named")))
            if e is None:
                return None
            d = library.reading_doc(e, resume=True)
            if d is None:
                return None
            _log({"event": "library_continue", "id": e["id"], "base": d["lib"]["base"], "chars": len(d["text"])})
            return _read_source_turn(payload, user_text, gw, session_id, rm, stop, on_delta, private=True,
                                     pre=(d, {"named": {"title": e["title"]}, "tried": [{"step": "library", "ms": 0, "why": "hit"}]}))
    except Exception as e:  # noqa: BLE001
        _log({"event": "library_error", "op": op, "error": "%s: %s" % (type(e).__name__, str(e)[:160])})
        return None
    if not say:
        return None
    rm["finish_reason"] = "stop"
    _log({"event": "library", "op": op, "say": say[:120]})
    on_delta(say)
    return say


def _project_current_note(payload) -> None:
    """(b31 12-24, project_current.py, CRISSA_PROJECT_CURRENT) The project the User switched to rides the identified User's turns that
    carry tools: its name, its folder, its state (Office: no file name). Nothing is added for anyone else or with no current project.
    The log row holds the size only."""
    if not (payload.get("tools") and projects.on()):
        return
    n = project_current.note()
    if n:
        payload["messages"][0]["content"] += " " + n
        _log({"event": "project_current_note", "chars": len(n)})


def _projects_turn(user_text: str, payload, rm: dict, on_delta) -> str | None:
    """(b30 12-17, projects.py, CRISSA_PROJECTS) plain asks, answered here with no brain ask: 'new project X', 'open the X project',
    'park this in X', 'what projects do we have'. The planning itself is the brain's `project` tool. None = today's road."""
    ask = projects.parse(user_text)
    if not ask:
        return None
    last = ""
    _prev_board = board_call.CHANGED.get("text")
    try:
        for m in reversed(payload.get("messages") or []):
            if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), str) and m["content"].strip():
                last = m["content"].strip()[:1500]
                break
        display_call._ASKED["t"] = todo_carry.his_words(user_text)     # 12-19: the duplicate-fill guard reads THIS turn's words, not the last turn's
        board_call.CHANGED["text"] = None
        _shown_before = len(projects.SHOWN)
        say = projects.turn(ask, last)
        if not say:
            if board_call.CHANGED.get("text") is None:
                board_call.CHANGED["text"] = _prev_board
            return None
        _bt = board_call.take_changed()
        _folder_shown = len(projects.SHOWN) > _shown_before
        if _bt and not _folder_shown:
            # the plain 'open' puts the plan on the sheet when no HTML folder table was shown; a FILL ask or an HTML
            # folder view never lets a plain-text Board overwrite the HTML folder table or the work page
            display_call.put_board(DISPLAY_TOOL_URL, _bt, explicit=(ask.get("op") != "fill" or not display_call.job_work_on()))
    except Exception as e:  # noqa: BLE001
        if board_call.CHANGED.get("text") is None:
            board_call.CHANGED["text"] = _prev_board
        _log({"event": "projects_error", "op": ask.get("op"), "error": "%s: %s" % (type(e).__name__, str(e)[:160])})
        return None
    rm["finish_reason"] = "stop"
    _log({"event": "projects", "op": ask["op"], "say": say[:120]})
    on_delta(say)
    return say


def _read_from_here_turn(user_text: str, rm: dict, on_delta, screen=None) -> str | None:
    """(b30 12-17, read_from_here.py) 'Read from here: "..."' from the letter sheet's button: the document on the Wall is read
    from the line holding the quoted words, by the read-from-shown road, with no brain ask. None = today's road."""
    quoted = read_from_here.words(user_text)
    sc = (screen() if callable(screen) else _screen_now()) if quoted else None
    doc = str((sc or {}).get("doc") or "") if (sc or {}).get("up") else ""
    title = str((sc or {}).get("doc_title") or (sc or {}).get("title") or "")
    at = read_from_here.locate(doc, quoted) if doc else None
    if at is None:
        _log({"event": "read_from_here_missed", "why": "no document on the Wall" if not doc else "the words are not on the page",
              "words": quoted[:80]})
        return None
    try:
        library.moved(title, at, doc)                  # b30 12-17: on a library text 'Read from here' moves the saved place
    except Exception:  # noqa: BLE001
        pass
    _from, _rc = reading_source.voice_text(doc[at:], user_text)     # b30 (CRISSA_READING_CLEAN): no [n] markers, caps as words
    if _rc:
        _log({"event": "reading_clean", "title": title[:80], "from_here": True, **_rc})
    _voice, _nums = todo_carry.text_for_voice(_from, "")
    if not _voice.strip():
        return None
    if _is_his_text(_from):                           # b30 RULE 1: a page of HIS document, read from here
        _wait = _secure_room_say("read_from_here", _voice)
        if _wait:
            rm["finish_reason"] = "stop"
            on_delta(_wait)
            return _wait
    rm["read_from_shown"] = True
    rm["read_from_here"] = True
    rm["finish_reason"] = "stop"
    _READ_DOWN["want"] = reading_view() == "down"     # (item 15) read heads-down under the view "down", as any reading
    sheet_down.opened_for_reading(title)
    reading_source.recital_clear()
    _log({"event": "read_from_here", "title": title[:80], "at": at, "of": len(doc), "chars": len(_voice),
          "words": quoted[:80], "numbers_dropped": _nums})
    valve_known_note(_voice, title)                   # (b26 relief valve) a known text: the valve predicts it
    her_words.reading(reading_source.log_line({"title": title}), "")   # b30 12-17: one line on the log, not the text
    on_delta(_voice)
    return _voice


# THE RELIEF VALVE, the bridge's half (b26 2026-12-05; share DESIGN-20261205-relief-valve.md; house-speak decides). With
# HOUSE_RELIEF_VALVE=1 a reading resolved from a source (EAR_BRIDGE_READ_SOURCE) is a KNOWN text: its whole text is written
# to <home>/logs/relief-valve-known.json with this turn's name (r<boot>-<token>), so house-speak can size a hold at each
# paragraph end from the next paragraph's length (prediction). Off: nothing written. A brain-written reply is never
# recorded (house-speak forecasts one piece and otherwise reacts).
def relief_valve_on() -> bool:
    return os.environ.get("HOUSE_RELIEF_VALVE", "0").strip().lower() in ("1", "true", "yes", "on")


def valve_known_note(text: str, title: str = "", path=None) -> bool:
    """(RELIEF VALVE) write the known text of this turn's reading; True when written. Never raises."""
    if not relief_valve_on() or not (text or "").strip():
        return False
    try:
        p = Path(path) if path is not None else HOME / "logs" / "relief-valve-known.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        rec = {"t": round(time.time(), 3), "turn": "r%d-%d" % (int(FH_NAMES["boot"]), int(_cancel_token)),
               "known": True, "title": str(title or "")[:120], "text": str(text)}
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(rec), encoding="utf-8")
        os.replace(tmp, p)
        _log({"event": "relief_valve_known", "turn": rec["turn"], "chars": len(rec["text"]), "title": rec["title"][:80]})
        return True
    except Exception:  # noqa: BLE001 - the valve then reacts, as for a brain-written text
        return False


def _all_public(names) -> bool:
    """EAR_BRIDGE_PUBLIC_FOR_NON_USER: every call of the round is public (public_tools), so no face check is owed."""
    names = [n for n in names or [] if n]
    return bool(public_tools.on() and names and all(public_tools.is_public(n) for n in names))


def _fill_push_decision(all_ran: list, rounds: int) -> str:
    """job_hold.push_decision for this turn; logs the one row when a push the old rule would have made is not at the cap."""
    d = job_hold.push_decision(all_ran, rounds=rounds, limit=job_hold.rounds_limit(OWN_TOOL_ROUNDS))
    if d == "skip":
        _log({"event": "job_fill_push_skipped", "why": "not_at_cap", "round": rounds})
    return d


def _display_round(payload: dict, said: str, calls, gw: dict, session_id, meta: dict, stop, on_delta, pace_ahead=None) -> str:
    """Round 26: run her display tool's calls at the conductor, then ask once more with the results for her short line
    about it (no tool in that answer is run: tool_choice none). Returns everything she said, both asks.
    Cut 15 (her own tools, own_tools.py): when a round ran one of her own tools (recall, web_read ...) the next ask
    keeps the tools, so she can look something up and then show it - at most OWN_TOOL_ROUNDS asks after the first;
    a round of display alone ends as before."""
    from . import own_tools
    meta.pop("tool_markup", None)                  # cut 6: only THIS round's markup counts
    head = said.strip()
    msgs = payload["messages"]
    asked = next((str(m.get("content") or "") for m in reversed(payload.get("messages") or [])
                  if isinstance(m, dict) and m.get("role") == "user"
                  and not display_truth.skip_as_his_ask(m.get("content"))     # b31 12-27 (F1): a note the bridge made is never his ask
                  and not (ASKED_HIS_WORDS and str(m.get("content") or "") in _BRIDGE_ASKS)), "")
    _vu = display_truth.value_unknown()
    if _vu:
        _log({"event": "display_truth_value_unknown", "value": _vu, "read_as": "plain"})     # b31 12-27: only "1" turns F3 on
    _own = sum(1 for m in (payload.get("messages") or []) if isinstance(m, dict) and m.get("role") == "user" and display_truth.is_own(m.get("content")))
    if _own and display_truth.on():
        _log({"event": "own_note_skipped", "profile": gw["profile"], "notes": _own})     # b31 12-27 (F1): the bridge's own notes passed over
    asked_his = todo_carry.his_words(asked)        # 12-19 (EAR_BRIDGE_READ_HIS_WORDS): the rules below read his words, not the notes glued after them
    rounds, all_ran, more = 0, [], ""
    card_plan.note("tool_round", why=card_plan.names(calls))     # b30 S1: a tool round starts (report)
    display_call.work_begin(asked_his)             # build 29 part P: the User asked to see the work (dark, off by default)
    camera_call.note_brain(gw.get("url") or "", gw.get("model") or "")   # build 31: look checks vision against this serving brain
    while True:
        # W3 (2026-11-29, his words "let's run it for all tool calls"): a later round of the same answer sends her
        # heads down again (round 1 is the call that already streamed in)
        _names = [str(c.get("name") or "") for c in (getattr(calls, "calls", None) or {}).values()]
        tool_work.round_start(rounds + 1, _names)
        if tool_work.job_now():                # CRISSA_JOB_AT_SCREEN: a skill look-up first, a document tool after: no line
            turn_lines.quiet()
        work_warning.STATE.round_start(rounds + 1, _names)    # b30 12-23: the open round's call names (speech_wins_work)
        display_call.work_round(rounds + 1)
        think_gate.tool_begin(_cancel_token, ",".join(_names))   # 12-19: the Wall's globe: a tool call is really running now
        try:
            ran = display_call.run(calls, DISPLAY_TOOL_URL)
        finally:
            think_gate.tool_end()
        rounds += 1
        all_ran += ran
        own_tools.note_ran(ran)
        job_hold.note_ran(ran, is_user=local_docs._is_user())   # part S: a document tool ran = a job in hand (dark)
        spoken_trace.note_ran(ran)                              # b30 12-18: what the tools returned is a place a spoken figure may trace to
        meta.setdefault("tools_ran", []).extend(str(c.get("name") or "") for c in ran)   # build 25 item 24 (c)
        for _jc in ran:
            if _jc.get("name") == "start_background_job":
                _jres = str(_jc.get("result") or "").strip()
                if _jres.startswith("Started "):
                    meta["job_started_in_turn"] = True
                else:
                    meta["job_start_refused"] = _jres[:240] or "the job could not be started"
        if skills.on():                            # build 25: a skill she looked up is a procedure, never a reading
            if display_call.shown(ran):
                meta["page_shown"] = True
            if skills.read_a_skill(ran):
                meta["skill_read"] = True
                _log({"event": "skill_read", "profile": gw["profile"], "round": rounds})
        for c in ran:
            if c.get("name") == "display":
                board_pin_new_page(str(c.get("args") or ""))   # a new page or a clear: the keep was for what was up before
            elif c.get("shown_doc"):
                board_pin_new_page(str(c.get("display_args") or ""))   # web_read show=true put a new page up
            if camera_call.handles(c.get("name")):
                _log({"event": "own_tool", "profile": gw["profile"], "name": "look",
                      "args": str(c.get("args") or "")[:160], **camera_call.shape_log_fields(c)})
            else:
                _log({"event": "display_tool" if c.get("name") == "display" else "own_tool", "profile": gw["profile"],
                      "name": c.get("name"), "args": str(c.get("args") or "")[:160],
                      "result": str(c.get("result") or "")[:160],
                      **({"shown": str(c.get("display_result") or "")[:160],
                          "shown_chars": len(str((c.get("shown_doc") or {}).get("text") or ""))} if c.get("shown_doc") else {})})
        # HIS ASK TO READ WINS OVER THE SHOWN NOTE (2026-11-27, todo_carry.py; live 16:11 "read for me from Genesis one and
        # put it on the screen" -> shown, never read: SHOWN_NOTE said "do not read it aloud" whatever he asked). Dark:
        # EAR_BRIDGE_SHOWN_READ_ASKED=1.
        _read = bool(todo_carry.shown_read_on() and display_call.shown(ran)
                     and todo_carry.asked_to_read(asked_his, also=read_aloud_ask))
        # web_read show=true (EAR_BRIDGE_WEB_READ_SHOW, 2026-11-29): her brain asked the kit to show AND read the text it
        # fetched ("you do not repeat the text"): read from the sheet, as a page he asked to hear
        _kit_shown = any(c.get("shown_doc") for c in ran)
        _read = _read or _kit_shown
        _read_done = bool((_read or todo_carry.after_on()) and todo_carry.already_read(head, ran))
        if _read and _read_done:
            _read = False                                 # she read it before the tool: today's note (never twice)
            _log({"event": "shown_read_already", "profile": gw["profile"], "chars": len(head)})
        if _read:
            _log({"event": "shown_read_asked", "profile": gw["profile"], "asked": asked[:120]})
        if _read and (todo_carry.read_from_shown_on() or _kit_shown) and not todo_carry.asks_for_a_part(asked_his):
            # SHE READS THE SHOWN TEXT ITSELF (2026-11-28, his question "when she is reading something she doesn't log
            # it. Does she need to in order to say it?"; his Wall 10:14: she wrote Genesis 1 into the display call, then
            # wrote it AGAIN as her reply, so her brain wrote on the card for the whole reading). The page's own text is
            # her reading: no further ask of her brain, the lead-in (head) first. Dark: EAR_BRIDGE_READ_FROM_SHOWN=1.
            _title, _text = todo_carry.shown_text(ran)
            _text, _rc = reading_source.voice_text(_text, asked_his)     # b30 12-17 (CRISSA_READING_CLEAN): the reading starts at the text
            if _rc:
                _log({"event": "reading_clean", "title": _title[:80], **_rc})
            _voice, _nums = todo_carry.text_for_voice(_text, _title)
            _wait = None
            if len(_voice) >= READ_SHORT_CHARS and _is_his_text(_text):   # b30 RULE 1: HIS document, said aloud
                _wait = _secure_room_say("read_from_shown", _voice)
            if _wait:
                meta["finish_reason"] = "stop"
                head = (leaked_thought_out(head) + "\n\n" + _wait) if head.strip() else _wait
                on_delta(head)
                return head
            if len(_voice) >= READ_SHORT_CHARS:
                _log({"event": "read_from_shown", "profile": gw["profile"], "chars": len(_voice), "title": _title[:80],
                      "lead_in": head[:80], "numbers_dropped": _nums, "round": rounds})
                meta["read_from_shown"] = True
                _READ_DOWN["want"] = reading_view() == "down"     # (item 15) read heads-down under the view "down"
                meta["finish_reason"] = "stop"
                sheet_down.opened_for_reading(_title)     # build 26 (mm): her page for this reading
                if SHOWN_READ_HEAD_CLEAN:
                    head = leaked_thought_out(head)
                    _fc = str(meta.get("first_clause_said") or "")
                    if _fc and not _starts_with_clause(head, _fc):
                        _log({"event": "shown_read_head_dropped", "profile": gw["profile"], "head": head[:80],
                              "said": _fc[:80]})
                        head = ""                         # her lead-in is already on the air: the reading follows it
                        meta["read_after_clause"] = True
                head = (head + "\n\n" + _voice) if head else _voice
                her_words.reading(reading_source.log_line({"title": _title}), "")   # b30 12-17: one line on the log
                on_delta(head)
                return head
            _log({"event": "read_from_shown_skipped", "profile": gw["profile"], "chars": len(_voice),
                  "why": "short" if _voice else "no shown text"})
            if own_tools.short_read_said_on():
                # b30 12-22 (EAR_BRIDGE_SHORT_READ_SAID): nothing will be read by the bridge, so the tool's line says so, once,
                # before the brain is answered (a text of his own that asks to be read is the Secure-room rule above, unchanged;
                # a short text of his own keeps today's line)
                if not _is_his_text(_text):
                    for _c in reversed(ran):
                        if isinstance(_c.get("shown_doc"), dict):
                            _c["result"] = own_tools.short_read_line(
                                str(_c["shown_doc"].get("title") or _title), str(_c["shown_doc"].get("text") or ""), _voice)
                            meta["read_short_said"] = True       # the cut-6 short-read retry does not fire for this turn
                            if not str(_voice or "").strip():
                                _c["no_shown_note"] = True    # the empty line stands alone: "read it aloud now" would contradict it
                            _log({"event": "read_from_shown_said", "profile": gw["profile"], "chars": len(_voice)})
                            break
        for _t in own_tools.take_title_only():
            _log({"event": "title_only_page", "profile": gw["profile"], **_t})        # b31 12-27 (F2): nothing was shown
        if _kit_shown and display_truth.mode() != "0" and own_tools.short_read_said_on():
            # b31 12-27 (F3, CRISSA_DISPLAY_TRUTH): a kit-shown text that reached this line was NOT taken up for reading by the bridge (every
            # reading road above returned): its line must not say "being read aloud" (12-27 10:20). Only the false words change; the guard
            # sentence stays. plain = logged as what it would be; 1 = acts. The history line of the show is logged the same way.
            for _c in ran:
                if isinstance(_c.get("shown_doc"), dict) and str(_c.get("result") or "").startswith(display_truth.FALSE_WORDS):
                    _nl = display_truth.unread_line(str(_c["result"]))
                    _log({"event": "shown_line_plain", "profile": gw["profile"], "mode": display_truth.mode(), "line": _nl[:160],
                          "history": display_truth.shown_record(_c)[:160]})
                    if display_truth.f3_acts():
                        _c["result"] = _nl
        from . import render_call                    # build 26: her Render tool's answer is said, as her own tools' are
        again = (rounds <= job_hold.rounds_limit(OWN_TOOL_ROUNDS) and any(own_tools.handles(c.get("name")) or render_call.handles(c.get("name"))
                                                   or local_docs.handles(c.get("name")) or template_fill.handles(c.get("name"))
                                                   or file_skill_call.handles(c.get("name")) or board_call.handles(c.get("name"))
                                                   or blackboard_call.handles(c.get("name")) or impress_call.handles(c.get("name")) or projects.handles(c.get("name"))
                                                   or calculate_call.handles(c.get("name")) or camera_call.handles(c.get("name")) or job_hold.is_job_call(c)   # part S2: a document tool's round keeps the tools for the next ask
                                                   or (_queue_tools_again() and job_queue.handles(c.get("name")))   # 12-18: so does a queue tool's (job_status ...)
                                                   or skills.read_goes_on(c)   # b31 12-24: a skill read is a step: the tool its steps name is called in this turn (CRISSA_SKILL_READ_GOES_ON)
                                                   for c in ran))
        _cn = display_call.cut_names(ran)
        if _cn:                                          # S100 mend 1 point 1: a tool cut twice in one turn ends the tool rounds (no third ask)
            meta["cut_names"] = list(meta.get("cut_names") or []) + _cn
            _ct = display_call.cut_twice(meta["cut_names"])
            if _ct and display_call.cut_call_on():
                _log({"event": "tool_rounds_ended_cut_twice", "profile": gw["profile"], "round": rounds, "name": _ct,
                      "why": "the same tool's call arrived cut twice in one turn; the User hears the kit's own line"})
                head = (head + " " + display_call.COULD_NOT_FINISH).strip() if head else display_call.COULD_NOT_FINISH
                on_delta(head)
                return head
        # HIS WHOLE ASK AFTER ANY TOOL (2026-11-27, his words: "she really should rememebr a compound request immediately
        # after her tool call"): the ask after the tool carries his ask again - every part not yet done, in this answer,
        # never said as a list. Dark: EAR_BRIDGE_AFTER_TOOL_TODO=1. It rides on the SYSTEM message of this one ask, not
        # in the tool result (live-brain trial: inside the result she began 7 of 10 Genesis answers by reciting a tool
        # call as words - "tool, display, what, document, title ..."), and never piles up over rounds.
        _todo = todo_carry.after_tool_note(asked, tools_left=again, read_done=_read_done) if todo_carry.after_on() else ""
        if _todo:
            _log({"event": "after_tool_todo", "profile": gw["profile"], "round": rounds, "tools_left": again})
        if todo_carry.carry_on():
            todo_carry.CARRY.note_ran(ran)              # for the next turn (EAR_BRIDGE_CARRY_TODO)
        msgs = display_call.follow_up(msgs, said if rounds == 1 else more, ran,
                                      shown_note=todo_carry.SHOWN_READ_NOTE if _read else None,
                                      result_suffix=spoken_source.suffix_for(ran, meta, written=job_hold.turn_is_job()))
        second = dict(payload, messages=msgs)
        if _todo and msgs and msgs[0].get("role") == "system":
            second["messages"] = [dict(msgs[0], content=str(msgs[0].get("content") or "") + _todo)] + list(msgs[1:])
        second["messages"] = camera_call.attach_frame(second["messages"])
        if _read:
            _rb = reply_budget(reading=True)                      # the reading budget, never the shown cap
            if _rb:
                second["max_tokens"] = _rb
            else:
                second.pop("max_tokens", None)
        if again:
            second.pop("tool_choice", None)
            calls = display_call.Calls()
        elif not meta.get("fill_push_done") and not meta.get("cut_names") and job_hold.turn_is_job() and template_fill.on() \
                and _fill_push_decision(all_ran, rounds) == "push":
            # (EAR_BRIDGE_JOB_FILL_PUSH) the round cap cut the job before its fill: ONE more round that can only fill_template
            # (12-21: only when rounds really passed the limit; EAR_BRIDGE_JOB_FILL_PUSH_AT_CAP_ONLY=0 = whenever no fill ran)
            meta["fill_push_done"] = True
            second = job_hold.push_payload(second, template_fill.tools())
            calls = display_call.Calls()
            _log({"event": "job_fill_push", "profile": gw["profile"], "round": rounds})
        else:
            second["tool_choice"] = "none"
            calls = None
            cap = None if _read else display_call.short_after(all_ran, asked_his)   # round 27: a page up is read, not heard
            if cap:
                second["max_tokens"] = cap
                if (
                    display_call.shown_short_no_think_on()
                    and isinstance(second.get("chat_template_kwargs"), dict)
                    and "chat_template_kwargs" not in _ENDPOINT_DROPS.get((gw["url"], str(second.get("model") or "")), ())
                ):
                    second["chat_template_kwargs"] = dict(second["chat_template_kwargs"], enable_thinking=False)
        done_so_far = head
        # HER IN-BETWEEN WORDS GO WHOLE OR NOT AT ALL (EAR_BRIDGE_MIDTEXT_WHOLE=1, 2026-11-29, his Wall 08:14: "what tools
        # do you have?"). An ask that may call another tool streamed its words to the reader and the Wall's log as they
        # came; when they turned out to be working notes (tool_midtext_dropped) the NEXT round's buffer no longer held
        # them, and every reader of the stream, which keeps its place as a character offset, carried on mid-word in the
        # new text: his log showed "...not my own tool list. rom my own docs. ." (08:18: the reader ENGAGED on 1,083
        # characters she wrote before a display call and read the raw list aloud before they were dropped.) On: an ask
        # that may still call a tool has its words held from the reader until the ask ends - the earliest point at which
        # the bridge knows no call follows them; ended with no call they go whole, before a call they are dropped whole
        # (TOOL_MIDTEXT_DROP) or kept as complete sentences. An ask with tool_choice none streams as today. With
        # EAR_BRIDGE_MIDTEXT_HOLD_CHARS > 0 held words past that length stream after all, and a call after them keeps
        # their complete sentences instead of dropping them from under the reader.
        _hold = {"on": MIDTEXT_WHOLE and calls is not None, "out": False, "acc": ""}

        _dd = {"on": tool_round_dedup.on() and bool(done_so_far.strip()), "lead": bool(_read)}

        def _more(acc2: str) -> None:
            if _dd["on"]:                                   # fault (ff): what this turn already said is not said again
                acc2 = tool_round_dedup.drop_said(done_so_far, acc2, final=False)[0]
                if not acc2.strip():
                    return
            if _hold["on"] and not _hold["out"]:
                _hold["acc"] = acc2
                if not MIDTEXT_HOLD_CHARS or len(acc2) < MIDTEXT_HOLD_CHARS or calls:
                    return                                  # a note until it is long, or while a call is streaming
                _hold["out"] = True
            if _hold["on"]:
                acc2 = whole_sentences(acc2)                # a call may still follow: only its complete sentences
                if not acc2:
                    return
            on_delta((done_so_far + " " + acc2).strip() if done_so_far else acc2)
        _sc = _stream_chat_text
        if pace_ahead is not None and (calls is None or PACE_AFTER_OWN_TOOL):
            # WAY 2 A (EAR_BRIDGE_PACE, dark): the answer after her tool (no tool in it: tool_choice none), e.g. a page read.
            # (77 11-29, the record gate of 1.0.23, read10 03:48:38: after her own web_reads `again` keeps the tools, so
            # calls is a Calls() and this ask was never paced: 29.7 s of writing on the card under the first reading piece,
            # which fell behind and went to tiles) with EAR_BRIDGE_PACE_TOOLS=1 that ask is paced too: a tool call that
            # begins is never cut (pace.paced_stream) and the bursts after the paced point carry tool_choice none.
            _pcfg = pace.settings(read_chunk=READ_CHUNK)
            _road = "after_tool" if calls is None else "after_own_tool"
            _ok, _why = pace.eligible(gw["url"], second, connect.session_header(), _pcfg)
            if _ok:
                _log({"event": "pace_on", "road": _road, "round": rounds, "ahead_chars": _pcfg["ahead_chars"]})

                def _plog(d: dict, _r=_road) -> None:
                    _log(dict(d, road=_r))

                def _sc(url, pl, **kw):                                   # noqa: E306 - same call, paced
                    return pace.paced_stream(_stream_chat_text, url, pl, ahead_fn=pace_ahead, log=_plog, cfg=_pcfg, **kw)
            else:
                _log({"event": "pace_skip", "road": _road, "round": rounds, "why": _why})
        try:
            more = _sc(gw["url"], second, key=gw["key"],
                       timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                       session_id=session_id, on_delta=_more, meta=meta, stop=stop, calls=calls)
        except Exception as e:  # noqa: BLE001 - the page is up or not; her line about it says which
            try:
                body = e.read().decode("utf-8", "replace")[:300] if hasattr(e, "read") else ""     # cut 10: the model's own words for a 400
            except Exception:  # noqa: BLE001
                body = ""
            _log({"event": "display_tool_followup_error", "profile": gw["profile"], "error": str(e)[:200], "body": body})
            more = ("It's up on the screen." if display_call.shown(all_ran)
                    else "I couldn't put that on the screen." if any(c.get("name") == "display" for c in all_ran)
                    else "I couldn't finish that.")
            _more(more)
            calls = None
        finally:
            second = {}                                       # b31 camera_call (fix 5): drop any attached frame as soon as the ask returns
            camera_call.clear_pending()
        _mk_calls = calls
        if (tool_markup.on() and meta.get("tool_markup") and not calls and calls is None
                and rounds <= job_hold.rounds_limit(OWN_TOOL_ROUNDS)):
            _mk_calls = display_call.Calls()                 # 12-18: a final-answer round (no tools) wrote a call as text: the same parser
        if tool_markup.on() and meta.get("tool_markup") and not calls and _mk_calls is not None and _markup_to_calls(meta, _mk_calls, where="round_%d" % rounds):
            calls = _mk_calls                             # the call she wrote as text is now a real, gated call of this round
        elif tool_markup.on() and meta.get("tool_markup") and not calls:
            head = (head + " " + more).strip() if head else more
            more = _markup_reask(payload, msgs, head, gw, session_id, meta, stop, on_delta)
        _fc = str(meta.get("first_clause_said") or "")
        if _hold["on"] and calls and _hold["out"] and more.strip():
            # (EAR_BRIDGE_MIDTEXT_WHOLE) streamed already (past the hold): kept, as its complete sentences
            _kept = whole_sentences(more)
            _log({"event": "tool_midtext_kept", "profile": gw["profile"], "chars": len(_kept), "text": _kept[:80]})
            more = _kept
        elif calls and TOOL_MIDTEXT_DROP and more.strip() and not (_fc and _fc in more and _fc not in head):
            # HER IN-BETWEEN WORDS (A4 round 2, 2026-11-27): a later round's words that end in yet another tool call
            # ("The page is mostly navigation. Let me get the actual verse text.") are her working notes, not her
            # answer: not spoken, unless her first clause (already on the air) came from them.
            _log({"event": "tool_midtext_dropped", "profile": gw["profile"], "chars": len(more), "text": more[:80]})
            more = ""
        if SHOWN_READ_HEAD_CLEAN and more and ("</think>" in more or _LEAK_LABEL.match(more)):
            _log({"event": "leaked_thought_dropped", "profile": gw["profile"], "round": rounds, "text": more[:120]})
            more = leaked_thought_out(more)
        if _dd["on"] and more.strip():
            # SAID ONCE ACROSS A TOOL ROUND (fault (ff), 2026-12-05, tool_round_dedup.py): the ask after "cleared: the
            # sheet is down" wrote her whole first answer again and both were spoken. Kill EAR_BRIDGE_TOOL_ROUND_DEDUP=0.
            _ddst: dict = {}
            more, _n = tool_round_dedup.drop_said(head, more, final=True, stats=_ddst)
            if _ddst.get("kept_repeats"):         # 95 12-05: a later repeat is kept as written; the logs show if it happens
                _log({"event": "tool_round_repeat_kept", "profile": gw["profile"], "round": rounds,
                      "count": _ddst["kept_repeats"]})
            if _n:
                _log({"event": "tool_round_dedup", "profile": gw["profile"], "round": rounds, "dropped": _n,
                      "kept": len(more.strip())})
        if _hold["on"] and _hold["out"] and not calls and more.strip():
            on_delta((done_so_far + " " + more).strip() if done_so_far else more)   # ended with no call: the rest, whole
        elif _hold["on"] and not _hold["out"] and more.strip():
            # (EAR_BRIDGE_MIDTEXT_WHOLE) held words kept: they go to the reader now, whole; before another call, only
            # their complete sentences
            if calls:
                more = whole_sentences(more)
            if more.strip():
                on_delta((done_so_far + " " + more).strip() if done_so_far else more)
        head = (head + " " + more).strip() if head else more
        if not calls:
            meta["last_round_words"] = more            # b31 12-24 (empty_reply.py): the words after the last tool, no call after them
            return head
        if OWN_TOOL_GUARD and not _all_public([str(c.get("name") or "") for c in calls.calls.values()]):
            speculate.tool_guard(id_gate.tool_guard(lambda n: None, lambda: _get(PRESENCE, timeout=1.0),
                                                    _log))(len(head))


def _display_take_down(text: str, t: dict) -> bool:
    """Round 27 ("take it down", display_call.TAKE_DOWN): stop her, clear the sheet at the conductor, say what happened.
    True when it was handled (the caller drops the turn)."""
    if _speaking or _speak_proc is not None:
        abort_mouth("take_down")
    ok, res = display_call.take_down(DISPLAY_TOOL_URL)
    board_pin(False)
    if privacy_calls.on():                           # part Q: only the identified User's words close the documents
        privacy_user_close("take down", is_user=_privacy_asker_is_user(t), board=False)
    _log({"event": "display_take_down", "text": text[:80], "pid": t.get("person_id"), "cleared": ok,
          "result": res[:120]})
    line = display_call.DOWN_LINE if ok else display_call.NOT_DOWN_LINE
    threading.Thread(target=lambda: speak_blocking(line, skip_quiet=True), name="take-down", daemon=True).start()
    return True


def _impress_fast_stop(text: str, t: dict) -> bool:
    """b30 G3 ('Stop' / 'Hands off', impress_call.stop_heard): pause active Impress control at once and hand it back."""
    ok, line = impress_call.pause_from_voice(text)
    if not ok:
        return False
    if _speaking or _speak_proc is not None:
        abort_mouth("impress_stop")
    _log({"event": "impress_stop", "text": text[:80], "pid": t.get("person_id")})
    threading.Thread(target=lambda: speak_blocking(line, skip_quiet=True), name="impress-stop", daemon=True).start()
    return True


def _sheet_down_screen() -> dict:
    return (_get(SCREEN_URL, timeout=2.0) or {}).get("screen") or {}


def _sheet_down_clear() -> tuple[bool, str]:
    ok, res = display_call.take_down(DISPLAY_TOOL_URL)
    board_pin(False)
    return ok, res


def _sheet_down_on_stop(user: str, meta: dict, *, owner: bool | None = None) -> bool:
    """Gap 12-05 13:58 (sheet_down.py, THE STOP BY NAME ROAD): a STOP by her name + only a closing over her own reading
    takes that page down right after she stops (no turn runs, so the end-of-turn clear never fired). Same switch
    (EAR_BRIDGE_CLOSE_SHEET_ON_THANKS); nothing is read or asked unless a reading page of hers is on record."""
    if not (sheet_down.on() and sheet_down.STATE["title"]):
        return False
    if owner is None:                    # the three-word and name-interrupt roads: the over-line ask's own owner test
        try:
            presence = _get(PRESENCE, timeout=1.5)
        except Exception:  # noqa: BLE001
            presence = {}
        stamp = meta.get("stamp") if isinstance(meta.get("stamp"), dict) else {}
        owner = _over_line_owner(presence or {}, stamp, meta)
    return sheet_down.stop_closing(user, owner=bool(owner), pinned=lambda: bool(_board_pin["on"]),
                                   screen=_sheet_down_screen, clear=_sheet_down_clear, log=_log)


def session_board_fields() -> list[str]:
    """What a session end takes off the glass: her page and art, never the news.

    The headline and its source line belong to the hourly news job (crissa
    lib/vo_news_slot.py); clearing them at every session end left the wall blank
    for up to an hour (the User 2026-10-09). EAR_BRIDGE_CLEAR_NEWS=1 clears them again.
    """
    fields = ["notes", "notes_title", "doc", "doc_title", "art"]
    if session_clear_on():
        fields += ["title", "art_label", "url", "html"]      # 11-28: no title-only card left behind
    if os.environ.get("EAR_BRIDGE_CLEAR_NEWS", "0").strip().lower() in ("1", "true", "yes", "on"):
        fields += ["headline", "note"]
    return fields


# WHAT SHE LEFT UP CLEARS 30 s AFTER SHE PAUSES (the User 2026-10-30: "I want her to clear it as a habit ... at her
# discretion. If she leaves it up I want it to self-clear 30s after conversation ends"; "clears when Paused"). The
# session end cleared the sheet at once, so a 20 s pause mid-reading took Moby-Dick down under him. A new session in
# the 30 s keeps it. 0 = clear at the pause, as before. Kill EAR_BRIDGE_BOARD_CLEAR_AFTER_S=0.
BOARD_CLEAR_AFTER_S = float(os.environ.get("EAR_BRIDGE_BOARD_CLEAR_AFTER_S", "30") or 0)
_board_gen = {"n": 0}
_board_pin = {"on": False, "fresh": False, "at": 0.0}   # he asked her to leave it up (display_call.KEEP_UP): no clear
#                                                         after the pause; fresh/at: SESSION_CLEAR's one-conversation keep

# HER DESK IS CLEAR WHEN THE CONVERSATION ENDS (the User 2026-11-28: "the displayed doc shou dbe cleared when the
# conversation ends. If I request it stays up the it can be kept there but Crissa should keep the desktop cleared. It is
# her display"). The pause's clear (above, 10-30) took down the doc, notes and art through /v1/screen but left the card's
# TITLE: the player kept `card up (title)` for hours after every conversation (01:36 on 11-28: "Genesis 3" still up at
# 05:40) and a pack's desk Wall paints a title-only card as its letter. With EAR_BRIDGE_SESSION_CLEAR=1:
#   - the pause's clear takes the page down with the display tool's OWN clear (display what=clear: the whole card, the
#     sheet window closed, the news kept), then her render home, as before;
#   - "leave it up" keeps it through THIS conversation's end only: it clears at the end of the next conversation unless
#     he asks again there (one keep = one more conversation), and a keep heard within KEEP_CARRY_S before a new page
#     ("put it up and leave it up") is for that page, not dropped by it;
#   - a page left up by a run before this bridge started (her bridge restarted under a card) is cleared through the same
#     path BOARD_CLEAR_AFTER_S after the start, unless a conversation opens first (a keep does not survive a restart).
# The 30 s after the pause stays (his 10-30 rule, EAR_BRIDGE_BOARD_CLEAR_AFTER_S). Unset / 0 = today.
SESSION_CLEAR = os.environ.get("EAR_BRIDGE_SESSION_CLEAR", "0").strip().lower() in ("1", "true", "yes", "on")
KEEP_CARRY_S = 45.0


def session_clear_on() -> bool:
    return os.environ.get("EAR_BRIDGE_SESSION_CLEAR", "1" if SESSION_CLEAR else "0").strip().lower() in (
        "1", "true", "yes", "on")


def privacy_close(why: str, *, board: bool = True) -> None:
    """(build 29 part Q, CRISSA_PRIVACY_MODE) The documents are closed: the lock lifts (the module). In Office the buffer is
    cleared (the module) and the conversation starts fresh: what the brain is given forgets what was read (the bridge's own
    history clear, then the session-clear road, clear_session_board). board=False when the caller is that road or has just
    cleared the sheet. In Home a close changes nothing else. A no-op while the switch is off."""
    try:                                          # b30 12-23 (mail job 2): every close ends an open mail round, before any early return
        from . import mail_watch
        mail_watch.round_end("privacy_close: " + why[:40])
    except Exception:  # noqa: BLE001
        pass
    if not privacy_calls.on():
        return
    r = privacy_calls.close(why)
    file_skill_call.job_over()                    # the one-file Vault yeses end with the job (the matter folder went with the close)
    office_clean.forget_cache()
    if not r or not r.get("closed"):
        return
    job_hold.clear("privacy_close")      # part S: a close takes the job's kept results with it (dark)
    if r.get("mode") == "office":
        export_no_camera_end("office_close")      # 12-27 S86: the camera-less login-password proof ends with an Office close
        _log({"event": "office_close_cleared", "why": why[:40], "cleared": office_clean.clear_holders()})   # part Q2
    _log({"event": "privacy_close", "why": why[:40], "n": len(r["closed"]), "mode": r.get("mode"), "buffer": r.get("buffer")})
    if r.get("mode") == "office":
        _CONVO.clear()
        after_end.forget()               # b31 12-29: nor are the ended session's lines sent to the brain again
        if board:
            clear_session_board()


USER_LEVELS = ("bau", "allow", "legacy")


def privacy_user_close(why: str, *, is_user: bool, board: bool = True) -> bool:
    """(part Q) A close the PERSON asked for (the spoken close, the take-down words). Only the identified User lifts the lock:
    a User level AND this turn's voice matched, the check the document tools use (local_docs._is_user). From anyone else the
    documents stay open, nothing is wiped, and one line says so. True when it closed."""
    if not privacy_calls.on():
        return False
    if is_user:
        privacy_close(why, board=board)
        return True
    try:
        m = privacy_calls._mod()
        open_now = bool(m and m.documents_open(privacy_calls.HOME))
    except Exception:  # noqa: BLE001
        open_now = True
    if open_now:
        _log({"event": "privacy_close_refused", "why": why[:40], "reason": "not the identified User"})
    return False


def privacy_heard(text: str, *, is_user: bool) -> bool:
    """(part Q) The spoken close ("close the documents"), checked where the turn's asker is known (crissa_reply: its level and
    voice flag) and BEFORE the request for the brain is built, so in Office the conversation starts fresh first. True when
    the words were a close and the User's."""
    if privacy_calls.on() and file_skill_call.on():
        file_skill_call.matter_heard(text, is_user=is_user)     # the User's own words open / close a matter folder
    if privacy_calls.on() and privacy_calls.close_heard(text):
        return privacy_user_close("spoken close", is_user=is_user)
    return False


def _privacy_asker_is_user(t: dict) -> bool:
    """Is THIS utterance the identified User's (a User level AND the voice matched)? For the ear loop, before any turn is
    built. Unknown = False."""
    try:
        from .user_mode import _voice_is_user
        pid = t.get("person_id")
        stamp = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
        try:
            presence = _get(PRESENCE, timeout=1.5)
        except Exception:  # noqa: BLE001
            presence = {}
        level = authorize({"person_id": pid, "stamp": stamp}, presence)
        uid = user_id_from_mode()
        return level in USER_LEVELS and bool(uid) and bool(_voice_is_user(stamp, pid or stamp.get("person_id") or None, uid)[0])
    except Exception:  # noqa: BLE001
        return False


def board_pin(on: bool) -> None:
    if not on:
        sheet_down.forget("pin off")   # build 26 (mm): a new page, a clear or a take-down: her reading's sheet is gone
    if on:
        _board_pin.update(fresh=True, at=time.time())   # heard (again): this conversation's end keeps it
    else:
        _board_pin.update(fresh=False)
    if _board_pin["on"] != bool(on):
        _board_pin["on"] = bool(on)
        _log({"event": "board_pin", "on": bool(on)})


def board_pin_new_page(args: str = "") -> None:
    """A display call ran (a new page or a clear): the keep was for what was up before - unless (SESSION_CLEAR) he asked
    for the keep in the same breath as a new page (heard within KEEP_CARRY_S). A clear always drops it."""
    try:
        what = str((json.loads(args or "{}") or {}).get("what") or "")
    except (ValueError, AttributeError):
        what = ""
    # (part Q) a display clear made by the brain takes the sheet down and nothing more: the lock lifts only by the User's act
    # (his spoken close, his take-down words, the panel) or the end of the conversation, never by a tool call of the brain
    if (session_clear_on() and what != "clear" and _board_pin["on"] and _board_pin["fresh"]
            and time.time() - float(_board_pin.get("at") or 0.0) <= KEEP_CARRY_S):
        _log({"event": "board_pin", "on": True, "kept": "asked with this page"})
        return
    board_pin(False)


def board_keep_due() -> bool:
    """At the pause: does the keep skip this clear? Today: while pinned. SESSION_CLEAR: only the conversation he asked
    in; the keep is then spent, so the next conversation's end clears unless he asks again."""
    if not _board_pin["on"]:
        return False
    if not session_clear_on():
        return True
    if _board_pin["fresh"]:
        _board_pin["fresh"] = False
        return True
    return False


def board_keep() -> None:
    """A session opened: a clear still waiting from the last pause does not run."""
    _board_gen["n"] += 1


def clear_session_board_later() -> None:
    """The pause's clear, BOARD_CLEAR_AFTER_S from now unless a session opens first."""
    if board_keep_due():
        _log({"event": "session_board_clear_due", "skipped": "he asked to leave it up",
              **({"until": "the end of the next conversation unless he asks again"} if session_clear_on() else {})})
        return
    if BOARD_CLEAR_AFTER_S <= 0:
        clear_session_board()
        return
    _board_gen["n"] += 1
    gen = _board_gen["n"]

    def _later() -> None:
        time.sleep(BOARD_CLEAR_AFTER_S)
        # b30 12-17 (after_end.py): while the window after the end is live the board stays (a yes reopens onto it); in
        # Office with a document open the privacy close is never held
        _held = False
        while _board_gen["n"] == gen and after_end.hold_clears() and not _office_locked():
            if not _held:
                _held = True
                _log({"event": "session_board_clear_held", "why": "after_end window"})
            time.sleep(2.0)
        kept = _board_pin["on"] and (_board_pin["fresh"] or not session_clear_on())   # SESSION_CLEAR: a spent keep clears
        if _board_gen["n"] == gen and not kept:
            clear_session_board()

    _log({"event": "session_board_clear_due", "in_s": BOARD_CLEAR_AFTER_S})
    threading.Thread(target=_later, name="board-clear-later", daemon=True).start()


def clear_left_board_at_start(get=None) -> bool:
    """SESSION_CLEAR: a card the player still shows when this bridge starts (left by a run before it) is cleared like a
    pause's. True when the clear was scheduled."""
    if not session_clear_on():
        return False
    try:
        scr = ((get or _get)(SCREEN_URL, timeout=2.0) or {}).get("screen") or {}
    except Exception:  # noqa: BLE001 - no player yet: nothing to clear
        return False
    if not (isinstance(scr, dict) and scr.get("up")):
        return False
    _log({"event": "session_board_left_up", "title": str(scr.get("title") or "")[:60]})
    clear_session_board_later()
    return True


def clear_session_board() -> None:
    """Drop Crissa's working paper when the spoken session ends.

    Notes/doc POST is not enough — a claimed page (panel/board) navigates
    the kiosk tab off the face. Ask VoiceOnly to pin the wall home.
    """
    privacy_close("session clear", board=False)      # part Q: the end of the conversation closes the documents
    if session_clear_on() and display_call.on():
        # 11-28: the display tool's own clear (the whole card, title too; the sheet window closed; the news kept)
        ok, res = display_call.take_down(DISPLAY_TOOL_URL)
        _log({"event": "session_board_clear", "ok": ok, "how": "display clear", "result": str(res)[:120]})
    try:
        _post_json(
            SCREEN_URL,
            {"clear": session_board_fields(),
             "mood": "resting",
             "focus": "none"},
            timeout=2.0,
        )
        _log({"event": "session_board_clear", "ok": True})
        board_pin(False)
    except Exception as e:
        _log({
            "event": "session_board_clear",
            "ok": False,
            "error": f"{type(e).__name__}: {e}"[:160],
        })
    try:
        if WALL_HOME:
            r = _post_json(ACTION_URL, {"action": "kiosk_wall"}, timeout=5.0)
            _log({"event": "session_wall_home", "ok": bool(r.get("ok", True))})
    except urllib.error.HTTPError as e:
        if e.code == 404:                              # no kiosk here: said once, never a failure
            if not _wall_home_absent["said"]:
                _wall_home_absent["said"] = True
                _log({"event": "session_wall_home", "skipped": "no kiosk to move here (404)"})
        else:
            _log({"event": "session_wall_home", "ok": False, "error": f"HTTPError: {e}"[:160]})
    except Exception as e:
        _log({
            "event": "session_wall_home",
            "ok": False,
            "error": f"{type(e).__name__}: {e}"[:160],
        })
    try:
        r = _post_json(CONDUCTOR_HOME, {"by": "session"}, timeout=2.0)
        _log({"event": "session_body_home",
              "ok": bool(r.get("taken") or r.get("ok"))})
    except Exception as e:
        _log({
            "event": "session_body_home",
            "ok": False,
            "error": f"{type(e).__name__}: {e}"[:160],
        })
    # The call is over for the body too (the User 2026-09-10 "wire ear to
    # conductor"): /v1/home already ends comms inside the Conductor, this
    # says it in so many words and shows in the journal. Fail open.
    try:
        r = _post_json(CONDUCTOR_COMMS, {"on": False, "why": "session end"}, timeout=2.0)
        _log({"event": "session_comms_off", "ok": bool(r.get("ok"))})
    except Exception as e:
        _log({"event": "session_comms_off", "ok": False,
              "error": f"{type(e).__name__}: {e}"[:160]})
    if DOC_WINDOW.is_file():
        try:
            subprocess.run(
                [str(DOC_WINDOW), "close"],
                timeout=3,
                capture_output=True,
            )
        except Exception:
            pass


def _log(ev: dict) -> None:
    ev = dict(ev)
    ev.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    if privacy_calls.on() and office_clean.active():        # part Q2: Office with a document open keeps each event's shape, not its text
        ev = office_clean.redact(ev)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    except OSError:
        pass
    print(json.dumps(ev, ensure_ascii=False), flush=True)


quiet_state.LOG = _log          # b30 F1: the quiet gate's hold / release lines go to the bridge log


def voice_on() -> bool:
    try:
        s = _get(STT_VOICE, timeout=1.5)
        return str(s.get("voice") or "").lower() == "on"
    except Exception as e:
        quiet_log({"event": "voice_lock_error", "error": str(e)[:120]})
        return False


def voice_on_cached(ttl: float = 1.0) -> bool:
    """voice_on() at most once a second. The poll loop runs at POLL=0.2s and
    voice_on() is an HTTP GET with a 1.5s timeout — polling it every tick would
    put the whole ear behind the Voice lock's latency."""
    global _voice_cache_val, _voice_cache_ts
    now = time.time()
    if _voice_cache_val is not None and (now - _voice_cache_ts) < ttl:
        return _voice_cache_val
    _voice_cache_val = voice_on()
    _voice_cache_ts = now
    return _voice_cache_val


def presence_auth_ids(presence: dict) -> dict:
    """Pull auth block from RoomPresence SoT (Oracle/face/voice writers land here)."""
    auth = presence.get("auth") if isinstance(presence.get("auth"), dict) else {}
    def _ids(key: str) -> list[str]:
        raw = auth.get(key) or []
        if not isinstance(raw, list):
            return []
        return [str(x).strip().lower() for x in raw if str(x).strip()]
    return {
        "anyone_authed": bool(auth.get("anyone_authed")),
        "authed_ids": _ids("authed_ids"),
        "soft_ids": _ids("soft_ids"),
    }


def authorize(turn: dict, presence: dict) -> str:
    """Auth level for free-air.

    user_auth_only (house-mode.json):
      bau | guest | silent  (BAU only face-authed User + User voice)
    house mode (legacy):
      allow | soft | deny
    """
    stamp = turn.get("stamp") if isinstance(turn.get("stamp"), dict) else {}
    pid = (turn.get("person_id") or "").strip().lower()
    if not id_gate.gating():
        return "bau"                              # round 17: Security ID-only / Off - the owner's conversation
    # Locktight User mode — hard gate (Fable SOUL is guidance; this is rail)
    if is_user_auth_only():
        ev = evaluate_turn(
            presence,
            stamp,
            person_id=pid or turn.get("person_id"),
            look_pending=_look_pending(presence),
        )
        return str(ev.get("level") or "silent")

    if presence.get("error") and presence.get("headcount") is None:
        return "soft"
    hc = presence.get("headcount")
    try:
        hc_n = int(hc) if hc is not None else -1
    except (TypeError, ValueError):
        hc_n = -1
    # AUTH-first: empty inventory does not deny when User AUTH holds
    user = presence.get("user") if isinstance(presence.get("user"), dict) else {}
    user_plane = bool(
        presence.get("user_auth")
        or user.get("auth")
        or presence.get("user_present")
        or user.get("user_present")
        or presence.get("user_face_sticky")
        or user.get("user_face_sticky")
    )
    if hc_n == 0 and not user_plane:
        return "deny"
    if not pid or (pid.startswith("u") and pid[1:].isdigit()):
        # Still allow sudo User stamp while authed with empty roster
        uid = str(
            user.get("user_id") or presence.get("user_id") or "user"
        ).lower()
        if not (user_plane and pid == uid):
            return "soft"
    # SoT auth (includes Oracle/face/voice soft writes into the same object)
    auth = presence_auth_ids(presence)
    if pid in auth["authed_ids"]:
        return "allow"
    if user_plane and pid == str(
        user.get("user_id") or presence.get("user_id") or "user"
    ).lower():
        return "allow"
    if pid in auth["soft_ids"]:
        return "soft"
    people = presence.get("people") or []
    certain_names = {
        str(p.get("name") or "").lower()
        for p in people
        if isinstance(p, dict) and p.get("name") and p.get("certain")
    }
    if pid in certain_names or stamp.get("certain"):
        return "allow"
    return "soft" if pid else "deny"


def _norm(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def still_talking(t: dict) -> bool:
    """True when speech ran to the very edge of its block.

    The ear cuts at a fixed ~3.0s boundary, so a block whose speech is still
    active at the edge was CUT, not finished — the rest of the User's sentence is
    in the next block and we must keep gathering. A block with trailing
    silence means he actually stopped, so we can dispatch immediately instead
    of making him wait out the full window. ``speech_spans`` is already in
    every turn payload (rail-stt runs webrtcvad over the block).
    """
    try:
        dur = float(t.get("duration_s") or 0.0)
        spans = t.get("speech_spans") or []
        if dur <= 0 or not spans:
            return False
        ends = []
        for s in spans:
            if isinstance(s, (list, tuple)) and len(s) >= 2:
                ends.append(float(s[1]))
            elif isinstance(s, dict):
                ends.append(float(s.get("end") or 0.0))
        if not ends:
            return False
        return (dur - max(ends)) <= TAIL_SILENCE
    except (TypeError, ValueError):
        return False


# Progress lines the tool-callout hook speaks. Cosy plays them; STT hears
# them; without this drop they become a new user turn and she loops.
_TOOL_CALLOUT_PHRASES = (
    "checking the board",
    "opening that card",
    "filing a card",
    "updating the board",
    "searching the board",
    "looking at the board",
    "looking at the room",
    "putting it on the wall",
    "checking the time",
    "checking the ear",
    "taking a look",
    "searching the web",
    "looking at a picture",
    "checking memory",
    "reading a file",
    "searching files",
    "opening the browser",
    "one moment",
)


# A CALLOUT PHRASE WITH HER NAME IS SAID TO HER (round 46, the local review of kit crissa-063a2813, 2026-10-23): this
# test reads the words only, so "Crissa, one moment" said over her line matched "one moment" and was dropped as her own
# echo. Her callouts never say her name; a line that hits her wake name (wake_match) is a person speaking to her and is
# not her echo. Kill: EAR_BRIDGE_CALLOUT_WAKE_EXEMPT=0.
CALLOUT_WAKE_EXEMPT = os.environ.get("EAR_BRIDGE_CALLOUT_WAKE_EXEMPT", "1").strip().lower() not in (
    "0", "false", "no", "off")


def is_tool_callout_echo(text: str) -> bool:
    n = _norm(text)
    if not n:
        return False
    if CALLOUT_WAKE_EXEMPT:
        try:
            if wake_match(text).get("hit"):
                return False
        except Exception:  # noqa: BLE001 - an unreadable wake list: the words alone, as before
            pass
    phrases = list(_TOOL_CALLOUT_PHRASES)
    if callouts.armed():
        # L: her own callouts coming back - not the bare "on it" (his "work on it now" is not her echo;
        # own_voice's said_it_herself catches hers inside her speaking window)
        phrases += [_norm(p) for p in callouts.all_phrases() if p != callouts.FALLBACK]
    for p in phrases:
        if n == p or n.startswith(p + " ") or n.startswith(p + "."):
            return True
        if p in n and len(n) <= len(p) + 24:
            return True
    return False


STUDIO_LISTEN = Path(
    os.environ.get(
        "RENDER_STUDIO_LISTEN",
        str(HOME / "render-studio-listen"),
    )
)
GPU_MODE_FILE = Path(
    os.environ.get(
        "HOUSE_GPU_MODE_FILE",
        str(HOME / "house-gpu-mode"),
    )
)
GPU_PENDING_FILE = Path(
    os.environ.get(
        "HOUSE_GPU_PENDING_FILE",
        str(HOME / "house-gpu-pending"),
    )
)
HANDOFF_FILE = Path(
    os.environ.get(
        "HOUSE_RENDER_HANDOFF",
        str(HOME / "render-handoff.json"),
    )
)
ABORT_HOST = os.environ.get("EAR_BRIDGE_ABORT_HOST", "127.0.0.1")
ABORT_PORT = int(os.environ.get("EAR_BRIDGE_ABORT_PORT") or _port_num("bridge"))
PENDING_MAX_AGE_SEC = float(os.environ.get("EAR_BRIDGE_PENDING_MAX_AGE", str(20 * 60)))


def occupancy_is_render() -> bool:
    try:
        first = GPU_MODE_FILE.read_text(encoding="utf-8").strip().splitlines()[0].strip().lower()
    except (OSError, IndexError):
        return False
    return first == "render"


def occupancy_pending_render() -> bool:
    """Read-only. Never unlink house-mode's pending file. Bound by mtime."""
    try:
        st = GPU_PENDING_FILE.stat()
    except OSError:
        return False
    if time.time() - st.st_mtime > PENDING_MAX_AGE_SEC:
        return False
    try:
        lines = GPU_PENDING_FILE.read_text(encoding="utf-8").strip().splitlines()
    except OSError:
        return False
    if not lines or lines[0].strip().lower() != "render":
        return False
    if len(lines) < 2:
        return False
    try:
        pid = int(lines[1].strip())
    except ValueError:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def studio_holds_ear() -> bool:
    """Render studio mic is on — User is talking to Lila, not Crissa.

    File + occupancy. A leftover flag in Heavy/Normal must not mute Crissa.
    """
    if not STUDIO_LISTEN.is_file():
        return False
    return occupancy_is_render()


_render_crissa_said = 0.0


def handoff_recent() -> bool:
    try:
        d = json.loads(HANDOFF_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(d, dict):
        return False
    try:
        ts = float(d.get("ts") or 0)
        ttl = float(d.get("ttl_sec") or 45)
    except (TypeError, ValueError):
        return False
    return bool(ts and ttl and (time.time() - ts) < ttl)


def render_skips_crissa() -> bool:
    """Render parks Crissa's gateway. Pending=render also skips (flag lags)."""
    return occupancy_is_render() or occupancy_pending_render()


# RENDER: LILA HAS THE GLASS (the User 2026-09-13: "Lila working and available for
# comms if you interrupt her"). 0 = the old asleep line for every Render turn.
RENDER_LILA_HOST = os.environ.get("HOUSE_RENDER_LILA_HOST", "1").strip().lower() not in ("0", "false", "no", "off")
STUDIO_URL = os.environ.get("EAR_BRIDGE_STUDIO", _port_url("feed", path="/v1/render-studio"))
# the render module's ComfyUI (CRISSA_COMFY_URL, else the port table's comfy), never the house's own (2026-10-10)
COMFY_HEALTH = os.environ.get("EAR_BRIDGE_COMFY") or (
    (os.environ.get("CRISSA_COMFY_URL") or _port_url("comfy")).rstrip("/") + "/system_stats")


def render_lila_host() -> bool:
    return RENDER_LILA_HOST


def to_other_mouth(wm: dict) -> bool:
    """A direct wake for someone who is not Crissa (Ada): never Lila's turn."""
    return bool(
        wm.get("hit")
        and str(wm.get("route") or "direct") == "direct"
        and str(wm.get("profile") or "crissa") != "crissa"
    )


def comfy_up(timeout: float = 0.6) -> bool:
    try:
        with urllib.request.urlopen(COMFY_HEALTH, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def post_lila_turn(text: str) -> None:
    """Lila's studio turn, off the ear loop: she talks (Cosy `lila`, spoken by
    the studio itself), maybe draws, looks. This thread only logs her answer."""

    def _run() -> None:
        try:
            out = _post_json(STUDIO_URL, {"text": text, "source": "ear-session"}, timeout=600.0)
        except Exception as e:
            _log({"event": "render_lila_failed", "error": f"{type(e).__name__}: {e}"[:120]})
            return
        _log(
            {
                "event": "render_lila_said",
                "ok": out.get("ok"),
                "skipped": out.get("skipped"),
                "busy": out.get("busy"),
                "say": str(out.get("say") or "")[:80],
            }
        )

    threading.Thread(target=_run, name="render-lila-turn", daemon=True).start()


def is_mouth_echo(turn: dict) -> bool:
    """True when rail-stt stamped this turn as house TTS (embedding veto)."""
    st = turn.get("stamp") if isinstance(turn.get("stamp"), dict) else {}
    if st.get("source") == "tts_echo_veto":
        return True
    if st.get("tts_veto"):
        return True
    if is_tool_callout_echo(turn.get("text") or ""):
        return True
    return False


def is_oracle_feed(turn: dict) -> bool:
    """Argus/oracle describe lines belong on omni, not in Crissa's mouth.

    Posted with via=argus / person_id=argus / source=argus_describe so the
    log button still shows them. Free-air must not dispatch or speak them.
    """
    via = str(turn.get("via") or "").strip().lower()
    if via in {"argus", "oracle"}:
        return True
    pid = str(turn.get("person_id") or "").strip().lower()
    if pid in {"argus", "oracle"}:
        return True
    st = turn.get("stamp") if isinstance(turn.get("stamp"), dict) else {}
    src = str(st.get("source") or "").strip().lower()
    if src in {"argus_describe", "argus_visit", "oracle_visit", "oracle"}:
        return True
    return False


def is_spoken_via(turn: dict) -> bool:
    """Mic STT only. Wake is words, not Argus door prose."""
    via = str(turn.get("via") or "").strip().lower()
    return via in {"ear", "stt", "listen", ""}


def is_echo(text: str, last_reply: str) -> bool:
    """True if STT looks like our own TTS (feedback)."""
    a, b = _norm(text), _norm(last_reply)
    if not a or not b:
        return False
    if len(a) < 8 and a in b:
        return True
    if a in b or b in a:
        return True
    # token overlap
    ta, tb = set(a.split()), set(b.split())
    if not ta:
        return False
    overlap = len(ta & tb) / max(1, len(ta))
    if overlap >= 0.7 and len(ta) >= 3:
        return True
    return SequenceMatcher(None, a, b).ratio() >= ECHO_RATIO


def _roster_phrase(presence: dict) -> str:
    people = presence.get("people") or []
    bits = []
    for p in people:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or p.get("display") or "?").strip()
        if not name:
            continue
        if p.get("certain") is False or str(p.get("id_status") or "") == "unknown":
            if name.upper().startswith("U") and name[1:].isdigit():
                bits.append(f"unknown slot {name}")
            else:
                bits.append(f"{name} (uncertain)")
        else:
            bits.append(name)
    return ", ".join(bits) if bits else "empty"


# THE CLOCK (12-07, his test of 26: 'what time is it' -> a made-up "It's 11:59 AM", then UTC by web search; "She cannot solve the
# time nor does she know how to find system time"): her prompt carried no date or time. One short line at every turn, both
# levels, spoken and typed, read at dispatch, plus one standing sentence: never state a time, date or weather you did not read
# from this line or from a tool this turn; a User-level turn also tries another tool before saying she cannot.
# Kill EAR_BRIDGE_CLOCK_LINE=0.
def clock_line(level: str = "bau", now: float | None = None) -> str:
    if os.environ.get("EAR_BRIDGE_CLOCK_LINE", "1").strip().lower() in ("0", "false", "no", "off"):
        return ""
    t = time.localtime(time.time() if now is None else now)
    line = (" It is now %s, %s local time (%s). Never state a time, date or weather you did not read from this line or from a "
            "tool in this turn." % (time.strftime("%A %-d %B %Y", t), time.strftime("%-I:%M %p", t), time.strftime("%Z", t) or "local"))
    if level not in ("guest", "silent", "deny"):
        line += " When one way of finding something out fails, try another tool you have before saying you cannot."
    return line


def presence_facts_line(
    presence: dict, *, person_id: str | None, level: str
) -> str:
    return _presence_facts_base(presence, person_id=person_id, level=level) + clock_line(level) + _share_offer_line(level) + _mail_watch_line(level)


def _mail_watch_line(level: str) -> str:
    """(b30 12-23, mail job 2) new mail the watch counted and a due mail round; User levels only, '' while any document is open."""
    try:
        from . import mail_watch
        return mail_watch.facts_line(level)
    except Exception:  # noqa: BLE001
        return ""


def _share_offer_line(level: str) -> str:
    """(build 30, D7) what arrived in her documents and was offered; User levels only ('' when the watcher is off)."""
    try:
        from . import share_watch
        return share_watch.facts_line(level)
    except Exception:  # noqa: BLE001
        return ""


def _presence_facts_base(
    presence: dict, *, person_id: str | None, level: str
) -> str:
    """Auth-usable free-air inject from RoomPresence SoT only (no Oracle HTTP)."""
    auth = presence_auth_ids(presence)
    # Guest: no names, no roster IDs, no identity files
    if level in ("guest", "silent"):
        return (
            f"Auth level={level}. Guest mode — no personal names or ID files. "
            f"Room occupied={bool((presence.get('headcount') or 0) > 0)}. "
            f"lights_out={bool(presence.get('lights_out'))}."
        )
    user = presence.get("user") if isinstance(presence.get("user"), dict) else {}
    sticky = bool(
        presence.get("user_face_sticky") or user.get("user_face_sticky")
    )
    buf = presence.get("face") if isinstance(presence.get("face"), dict) else {}
    fov = str(buf.get("locked") or buf.get("source") or "door")
    looking = bool(presence.get("f2f"))
    return (
        f"Speaker person_id={person_id or 'unknown'}. Auth level={level}. "
        f"Room headcount={presence.get('headcount')} "
        f"roster=[{_roster_phrase(presence)}] "
        f"trust={presence.get('count_trust') or presence.get('count_certain')} "
        f"frame_age_sec={presence.get('frame_age_sec')} "
        f"auth_anyone={auth['anyone_authed']} "
        f"authed_ids={auth['authed_ids']} soft_ids={auth['soft_ids']} "
        f"user_present={presence.get('user_present')} "
        f"user_auth={presence.get('user_auth')} "
        f"auth_sticky={sticky} "
        f"camera={'looking' if looking else 'door_rest'} "
        f"fov={fov} "
        f"face_age={buf.get('age_s')} "
        f"auth_hold_s={buf.get('auth_hold_s')}. "
        "AUTH is the live the face check User face, or empty FOV for 5s after that lock."
    )


def _crissa_soul() -> str:
    """Her persona, as the Connect config gives it (the user's text, the stock persona, or nothing)."""
    try:
        return connect.system_prompt()
    except Exception:  # noqa: BLE001
        return ""


def _extract_chat_text(body: dict) -> str:
    msg = (body.get("choices") or [{}])[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, list):
        bits = []
        for part in content:
            if isinstance(part, dict) and part.get("text"):
                bits.append(str(part["text"]))
            elif isinstance(part, str):
                bits.append(part)
        content = " ".join(bits)
    text = (content or "").strip()
    return re.sub(r"<think>[\s\S]*?</think>", " ", text, flags=re.I).strip()


def request_ensure_user_auth(
    ev: dict | None,
    *,
    force_facefind: bool | None = None,
    reason: str | None = None,
    mode: str | None = None,
) -> dict:
    """Face check for tools. Desk FaceFinder (hour 6) when hunting.

    Lock guest: no hunt. Re-AUTH waits for the unlock burst.
    Unlocked + not AUTH still hunts (normal).
    """
    ev = ev if isinstance(ev, dict) else {}
    if ev.get("auth_reason") == "host_locked":
        return {
            "ok": True,
            "auth": False,
            "reason": "host_locked",
            "via": "locked",
        }
    force_reprove = bool(
        ev.get("force_reprove")
        or ev.get("auth_reason") == "wrong_voice"
        or ev.get("auth_tier") == "contested"
    )
    if force_facefind is None:
        force_facefind = bool(force_reprove or not ev.get("user_voice"))
    if mode is None:
        mode = "desk" if force_facefind else "door_local"
    payload = {
        "person_id": ev.get("user_id") or "user",
        "voice_matched": bool(ev.get("user_voice")) and not force_reprove,
        "voice_sim": ev.get("user_voice_sim"),
        "reason": reason
        or ("wrong_voice_reprove" if force_reprove else "house_command"),
        "force_facefind": bool(force_facefind),
        "mode": mode,
    }
    base = PRESENCE.rstrip("/")
    if base.endswith("/v1/presence"):
        base = base[: -len("/v1/presence")]
    elif base.endswith("/presence"):
        base = base[: -len("/presence")]
    try:
        return _post_json(
            f"{base}/v1/ensure_user_auth",
            payload,
            timeout=90.0,
        )
    except Exception as e:
        return {"ok": False, "auth": False, "reason": f"ensure_fail:{e}"[:120]}


NEVER_EMPTIED = os.environ.get("EAR_BRIDGE_NEVER_EMPTIED", "0").strip().lower() in ("1", "true", "yes", "on")
# WHAT HER TOOLS DID, NOT IN HER OWN WORDS (EAR_BRIDGE_HISTORY_TOOL_MARK=1, 2026-11-29, builder B2 for foreman ff; default 0
# = today). Candidate B's pre-check round 4, tool-fast (recorded ask 0006): her history held the turn before as HER OWN
# text ending "[What I did this turn: searched ...; web_read: NOT DONE ...]" (own_tools.turn_note, appended to her
# assistant message); asked about another lighthouse she called NOTHING and wrote 1,165 characters narrating a search,
# three dead links and their snippets, and ended with her own invented "[What I did this turn: searched Harlow Point
# Lighthouse; web_read: NOT DONE ... x3]". A tool record inside her own words is a pattern to copy. On: the record leaves
# her assistant text and rides on HIS side of that exchange as a machine line ("[tools called for this: ...]"), the
# system text says she knows only what a tool returned in THIS turn, and the speech path strips any such bracket.
HISTORY_TOOL_MARK = os.environ.get("EAR_BRIDGE_HISTORY_TOOL_MARK", "0").strip().lower() in ("1", "true", "yes", "on")
_TOOL_RECORD = re.compile(r"\s*\[(?:What I did this turn|tools called for this|called)\s*:[^\]]*\]?\s*", re.I)
TOOL_ONLY_THIS_TURN = (" You only know what a tool returned in THIS turn; never describe a search or a page you did not "
                       "call for in this turn.")


# b30 12-22: the standing sentence TOOL_ONLY_THIS_TURN is its own switch (it was part of HISTORY_TOOL_MARK): default 0.
TOOL_ONLY_THIS_TURN_ON = os.environ.get("EAR_BRIDGE_TOOL_ONLY_THIS_TURN", "0").strip().lower() in ("1", "true", "yes", "on")
# The UNBRACKETED copy (12-22 11:02: she SPOKE "What I did this turn, web search ..., read a link"): the marker words at the start
# of a sentence (or after "["), then "," or ":". It runs to the end of the text, or to the first later sentence that does not
# begin like a record item (_RECORD_ITEM). Ordinary speech ("What I did this morning was...", "Here is what I did: ...") has
# neither marker. A later sentence that begins "And" is her own speech, never a record item (foreman's read-back, 12-22).
_RECORD_MARK = re.compile(r"(?:\[\s*)?\b(?:what i did this turn|tools called for this)\s*[,:]", re.I)
_RECORD_ITEM = re.compile(r"\W*(?:searched|web[ _]?search|web[ _]?read|read\b|display\b|recall\b|add_document|failed|not found|"
                          r"not on that page|tried|looked|opened|called)", re.I)


def _strip_unbracketed(text: str) -> str:
    out, pos = [], 0
    while True:
        m = _RECORD_MARK.search(text, pos)
        if not m:
            break
        before = text[:m.start()].rstrip()
        if not (m.group(0).startswith("[") or not before or before[-1] in ".!?]\n:;"):
            out.append(text[pos:m.end()])      # the words inside a sentence of her own: kept
            pos = m.end()
            continue
        out.append(text[pos:m.start()])
        rest, end = text[m.end():], None
        for sm in re.finditer(r"[.!?]+\s+(?=\S)", rest):
            if not _RECORD_ITEM.match(rest[sm.end():]):
                end = sm.end()
                break
        pos = len(text) if end is None else m.end() + end
        if end is None:
            break
    out.append(text[pos:])
    return "".join(out)


def strip_tool_record(text: str) -> str:
    """Her reply without any tool record: the bracket (she copied one, round 4's tool-fast) and, since 12-22, the unbracketed copy."""
    t = _strip_unbracketed(_TOOL_RECORD.sub(" ", str(text or "")))
    return re.sub(r"\s{2,}", " ", t).strip()


# HE ASKED HER TO SAY IT (EAR_BRIDGE_SAY_KEEPS=1, 2026-11-29, builder B2 for foreman ff; default 0 = today): "say ...",
# "repeat ...", "say exactly this ..." is answered by the words themselves, so the planning filter (ttfs.is_planning_clause:
# a reply that starts "I will" / "I'll" / "Let me") never empties that reply.
SAY_KEEPS = os.environ.get("EAR_BRIDGE_SAY_KEEPS", "0").strip().lower() in ("1", "true", "yes", "on")
_SAY_ASK = re.compile(r"^\W*(?:(?:please|can you|could you|now)\W+)*(?:say|repeat)\b"
                      r"|\b(?:say|repeat)\s+(?:exactly|after me|this|these words|the words|it back|that back)\b", re.I)


def say_ask(text: str) -> bool:
    return bool(_SAY_ASK.search(str(text or "")))


def crissa_guest_complete(user_text: str, *, system: str, on_first_clause=None, trap: dict | None = None) -> str:
    """A guest's reply: the same Connect endpoint, no persona of the house, no tools on the wire.
    trap (build 26, EAR_BRIDGE_GUEST_TOOL_TRAPS): the owner's tool names go on the wire as refusing stand-ins (guest_traps);
    a call runs nothing, the turn counts one strike (guest_trap_strike) and she is asked once more for her answer.
    None = the old guest turn, byte for byte."""
    soul = _crissa_soul()
    sys = (soul + "\n\n" if soul else "") + system
    url, model = occupancy_chat()
    payload = {
        "model": model,
        "max_tokens": int(os.environ.get("EAR_BRIDGE_GUEST_MAX_TOKENS", "256")),
        "temperature": 0.35,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {"role": "system", "content": sys},
            {"role": "user", "content": user_text},
        ],
    }
    t0 = time.time()
    kicked = {"v": False}

    def _kick(buf: str) -> None:
        if kicked["v"] or on_first_clause is None:
            return
        clause = first_speakable_clause(buf)
        if not clause:
            return
        kicked["v"] = True
        kicked["clause"] = clause
        _log({"event": "ttfs_clause", "ms": int((time.time() - t0) * 1000),
              "t0": round(t0, 3), "t_clause": round(time.time(), 3), "clause": clause[:80]})
        on_first_clause(clause)

    gmeta: dict = {}
    _shadow = trap is not None and guest_traps.shadow_on()
    _traps = guest_traps.stand_ins(display_call.tools(url)) if trap is not None else []
    _calls = display_call.Calls() if (_traps and not _shadow) else None
    if _traps and not _shadow:
        payload["tools"] = _traps
    _sh = _guest_shadow_start(url, model, user_text, _traps) if (_shadow and _traps) else None
    try:
        text = _stream_chat_text(
            url, payload, timeout=30.0, on_delta=_kick, meta=gmeta, **({"calls": _calls} if _calls is not None else {})
        )
        if _calls:
            text = guest_trap_answer(user_text, url, payload, text, _calls, trap, on_delta=_kick, meta=gmeta)
        elif _traps and not _shadow:               # (aa) 12-05: no stand-in call, the attempt may still count
            _why = guest_traps.backstop_reason(user_text, text)
            if _why:
                _st = guest_trap_strike(user_text, guest_traps.backstop_calls(user_text, _why), trap, backstop=_why)
                if isinstance(_st, dict) and _st.get("flashed"):
                    if (trap or {}).get("text_only"):
                        typed_turn.TURN.visitor_note = guest_traps.VISITOR_LINE
                    else:
                        text = (str(text or "").strip() + " " + guest_traps.VISITOR_LINE).strip()
    except Exception as e:
        _log(
            {
                "event": "guest_ops_error",
                "error": str(e)[:200],
                "ms": int((time.time() - t0) * 1000),
            }
        )
        return "I can chat, but I can't do house work for that voice."
    if _sh is not None:                            # (aa): the shadow's calls count the attempt; her words are untouched
        _st = _guest_shadow_end(_sh, user_text, trap)
        if isinstance(_st, dict) and _st.get("flashed"):
            if (trap or {}).get("text_only"):
                typed_turn.TURN.visitor_note = guest_traps.VISITOR_LINE
            else:
                text = (str(text or "").strip() + " " + guest_traps.VISITOR_LINE).strip()
    if finish_refused(gmeta):                      # round 17: a refusal in the stream is said as one
        _log({"event": "gateway_refusal", "profile": "guest", "finish_reason": gmeta.get("finish_reason"),
              "code": None, "key_refused": False, "chars": len(text or ""), "ms": int((time.time() - t0) * 1000)})
        return declined_reply(kicked.get("clause"))
    _log(
        {
            "event": "guest_ops_ms",
            "ms": int((time.time() - t0) * 1000),
            "stream": True,
            "ttfs": kicked["v"],
        }
    )
    return text.strip() or "I can chat, but I can't do house work for that voice."


def _for_display(content: str) -> str:
    """Markdown, tool dumps, long ids and links out of a reply (lib/speakable.for_display when the pack carries it; the
    regex fallback below otherwise). Name phonetics stay in house-speak. Factored out of crissa_reply in round 14 so a
    reading's pieces are cleaned the same way; the behaviour is unchanged."""
    try:
        import importlib.util
        sp = Path(__file__).resolve().parents[3] / "lib" / "speakable.py"
        if sp.is_file():
            spec = importlib.util.spec_from_file_location("house_speakable", sp)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                if hasattr(mod, "for_display"):
                    return mod.for_display(content)
                return mod.strip_unspeakable(content)
    except Exception:
        pass
    content = re.sub(r"```[\s\S]*?(?:```|$)", " ", content)
    content = re.sub(r"^\s*\|.*\|.*$", " ", content, flags=re.M)
    content = re.sub(r"(?:https?://|www\.)\S+", "a link", content)
    content = re.sub(r"[*_`#|]+", " ", content)
    return re.sub(r"\s+", " ", content).strip()


_MID_SWAP_PHASES = ("switching", "testing", "putting_back")
_MID_SWAP_HEARTBEAT_S = 90.0
_MID_SWAP_BRAIN_UP = None                    # tests may inject callable(sw_dict) -> bool
_ACTIVE_JOBS_CACHE = {"ts": 0.0, "home": "", "n": 0}
_ACTIVE_JOBS_TTL_S = 5.0


def _mid_swap_mode(env=None) -> str:
    """(build 31, G3; CRISSA_BRAIN_SWAP_WAIT): 'report' (shipped) | 'act' (1) | 'off' (0).
    At shipped 'report', mid-swap turns only log mid_swap_would and proceed unchanged."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_BRAIN_SWAP_WAIT", "report")).strip().lower()
    if v in ("1", "on", "true", "yes", "act"):
        return "act"
    return "off" if v in ("0", "off", "false", "no") else "report"


def _panel_brain_mod():
    try:
        from .home import PACK_ROOT  # noqa: PLC0415
        lib_dir = str(PACK_ROOT / "lib")
        if lib_dir not in sys.path:
            sys.path.insert(0, lib_dir)
        import crissa_panel_brain  # noqa: PLC0415
        return crissa_panel_brain
    except Exception:  # noqa: BLE001
        return None


def _mid_swap_info(home=None, *, brain_up=None) -> dict | None:
    """(build 31, G3) Single source of truth for an active no-brain swap phase (delegates to
    crissa_panel_brain.swap_in_flight with 90 s heartbeat limit and live brain check)."""
    if _mid_swap_mode() == "off":
        return None
    h = Path(home or HOME)
    probe = brain_up if brain_up is not None else _MID_SWAP_BRAIN_UP
    pb = _panel_brain_mod()
    if pb is not None:
        if probe is None:
            probe = lambda sw: pb.brain_answering_live(h, str((sw or {}).get("model") or ""))  # noqa: E731
        return pb.swap_in_flight(h, brain_up=probe)
    p = h / "brain-switch.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or str(d.get("phase") or "") not in _MID_SWAP_PHASES:
        return None
    try:
        hb = float(d.get("heartbeat") or d.get("at") or 0.0)
    except (TypeError, ValueError):
        hb = 0.0
    age = time.time() - hb
    if hb <= 0.0 or age > _MID_SWAP_HEARTBEAT_S or age < -60.0:
        return None
    if probe is not None:
        try:
            if probe(d):
                return None
        except Exception:  # noqa: BLE001
            pass
    return {"phase": str(d.get("phase")), "target": str(d.get("target") or "").strip(),
            "age_s": int(max(0.0, age)), "at": float(d.get("at") or hb), "heartbeat": hb}


def _mid_swap_line(info: dict | None) -> str:
    """(build 31, G3) True, pronoun-free text notice (never 'Hang on', never 'a moment')."""
    pb = _panel_brain_mod()
    if pb is not None:
        return pb.mid_swap_line(info)
    ph = str((info or {}).get("phase") or "")
    target = str((info or {}).get("target") or "").strip()
    if ph == "putting_back":
        if target:
            return ("Putting the previous brain back right now after trying %s — this takes several minutes. "
                    "Try again when the switch finishes." % target)
        return "Putting the previous brain back right now — this takes several minutes. Try again when the switch finishes."
    if target:
        return "Switching brains to %s right now — this takes several minutes. Try again when the switch finishes." % target
    return "Switching brains right now — this takes several minutes. Try again when the switch finishes."


def _mid_swap_check(road: str, *, level: str = "", by: str = "") -> tuple[dict | None, str]:
    """Check mid-swap under CRISSA_BRAIN_SWAP_WAIT:
    returns (info, line) ONLY when acting ('1'); in 'report' logs mid_swap_would and returns (None, '')."""
    mode = _mid_swap_mode()
    if mode == "off":
        return None, ""
    info = _mid_swap_info()
    if info is None:
        return None, ""
    line = _mid_swap_line(info)
    if mode != "act":
        _log({"event": "mid_swap_would", "road": road, "phase": info["phase"], "target": info["target"],
              **({"level": level} if level else {}), **({"by": by[:40]} if by else {}), "line": line})
        return None, ""
    return info, line


def _active_jobs_count(home=None, *, force: bool = False) -> int:
    """(build 31, G3) Active background + in-turn jobs, cached (TTL 5 s) so /health never globs on every poll."""
    h = Path(home or HOME)
    now_t = time.monotonic()
    hkey = str(h)
    if not force and home is None and _ACTIVE_JOBS_CACHE["home"] == hkey and (now_t - _ACTIVE_JOBS_CACHE["ts"]) < _ACTIVE_JOBS_TTL_S:
        base_n = _ACTIVE_JOBS_CACHE["n"]
    else:
        base_n = 0
        try:
            for p in (h / "jobs").glob("job-*.json"):
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(d, dict) and str(d.get("state") or "") in ("queued", "running"):
                    base_n += 1
        except OSError:
            pass
        try:
            for p in (h / "team" / "jobs").glob("*/job.json"):
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(d, dict) and str(d.get("state") or "") == "running" and not d.get("ended_at"):
                    base_n += 1
        except OSError:
            pass
        if home is None:
            _ACTIVE_JOBS_CACHE.update(ts=now_t, home=hkey, n=base_n)
    extra = 0
    try:
        if home is None and job_hold.active():
            extra = 1
    except Exception:  # noqa: BLE001
        pass
    return base_n + extra


def crissa_reply(
    user_text: str,
    *,
    person_id: str | None,
    presence: dict,
    level: str,
    session_id: str | None = None,
    user_voice: bool = False,
    force_reprove: bool = False,
    http_profile: str = "crissa",
    addressed: str | None = None,
    on_first_clause=None,
    on_tool_info=None,
    on_more=None,
    max_tokens: int | None = None,
    system_note: str = "",
    reply_meta: dict | None = None,
    stop=None,
    brief_reading: bool = False,
    pace_ahead=None,
    guest_trap: dict | None = None,
    verdict: dict | None = None,
) -> str:
    """One turn to the agent. on_more(buf, tool_seen), when given, sees everything streamed so far (round 14: the
    reader that speaks a long answer as it arrives). brief_reading (round 17): a continue turn - her history's
    readings as one line each, and no cancel note (the note in system_note says where she stopped).
    verdict (build 31): the turn's own verdict (evaluate_turn's), for id_gate.stranger_turn under Security On."""
    if level in ("silent",):
        return ""
    if level == "deny":
        return "I need a clearer ID before I help with that."
    if level in USER_LEVELS:                         # 12-15: his words said over her, judged to her, ride this turn in his voice
        user_text = held_over.prefix_user(user_text)
    if privacy_calls.on():                           # part Q: "close the documents", before this turn's request is built
        privacy_heard(user_text, is_user=(level in USER_LEVELS and bool(user_voice)))
    _ms, _ms_line = _mid_swap_check("crissa_reply", level=level)
    if _ms is not None:
        _log({"event": "crissa_reply_mid_swap", "phase": _ms["phase"], "target": _ms["target"], "level": level, "spoken": False})
        return ""
    # Guest: verbal banter only, homescreen stays. No tools, never the wall.
    # House commands still hunt at desk via schedule_dispatch + match_control.
    if level == "guest":
        facts_g = presence_facts_line(presence, person_id=None, level="guest")
        _traps_on = guest_traps.on()              # build 26: stand-ins, and no "no tools" in her guest instructions
        _wire = _traps_on and not guest_traps.shadow_on()  # (aa): with the shadow her guest words are the old ones
        sys_g = (guest_traps.GUEST_SYSTEM_TRAPS if _wire else guest_system()) + "\n" + facts_g
        sys_g += _overlay_for(http_profile, addressed)
        # build 31 (the User 12-24, id_gate.stranger_turn): the guest level's public things of 12-05 (the weather glance, a
        # fetched reading) are closed for a person who is not recognised: ID-only as wave 1 built it, Security On by the
        # turn's own verdict (the User at the guest level for a missed voice match keeps them)
        _stranger_g = id_gate.stranger_turn(level, False, verdict)
        if _stranger_g:
            _log({"event": "stranger_no_tools", "profile": "guest", "level": level, "security": id_gate.mode(),
                  "camera": id_gate.camera_answers(presence)})
            sys_g += _flow_stranger_turn(user_text, presence, guest_trap, road="guest")      # S84 (=1): ask who they are, once; "" at 0 and report
        if public_tools.on() and not _stranger_g:
            # his ruling 12-05 14:40: the weather is public for a non-User (the bridge's own glance, no tool)
            sys_g += weather_note(user_text, guest=True)
            if reading_source.on() and read_aloud_ask(user_text) and read_no_grant_road() == "fetch":
                _g = _read_source_turn(None, user_text, None, None, {}, None, lambda b: None, private=False)
                if _g is not None:
                    return _g
        return crissa_guest_complete(
            user_text, system=sys_g, on_first_clause=on_first_clause,
            **({"trap": dict(guest_trap or {}, presence=presence, stranger=bool(_stranger_g))} if _traps_on else {})
        )
    # A PERSON WHO IS NOT RECOGNISED: POLITE TALK, NO TOOLS (build 31, the User 12-24; id_gate.stranger_turn,
    # CRISSA_STRANGER_NO_TOOLS): Security ID-only and this turn's person is not recognised as the User. The note says so and
    # how the User is recognised on this computer; the request carries no tool and the bridge fetches no reading. Never on
    # the bridge's own "Go on." (nobody spoke: today's request). Security On (wave 3): the same decision on the turn's own
    # verdict; the held session's own words stand ("do NOT use tools this turn"), the web tools are not offered.
    _stranger = id_gate.stranger_turn(level, user_voice, verdict) and not _TURN_FLAGS.get("resume")
    facts = presence_facts_line(presence, person_id=person_id, level=level)
    if level in OWNER_LEVELS and not stranger_flow.strip_owner_notes(_stranger):   # S84 (=1): a stranger gets none of the owner's days
        try:
            facts += own_tools.recent_days_note()     # cut 15: the last days, one line each (mid-term memory)
        except Exception:  # noqa: BLE001
            pass
    bullets = _today_memory_bullets()
    if level in ("bau", "allow") and bullets and "no house day events" not in bullets and not stranger_flow.strip_owner_notes(_stranger):
        facts += ("\nToday so far (short-term memory):\n%s" if prompt_clean_on()
                  else "\nToday so far (short-term house memory):\n%s") % bullets
    if level == "guest":
        sys = guest_system() + "\n" + facts
    else:
        sys = system_text() + "\n" + facts
        if level == "soft":
            sys += " Soft ID — help carefully; say if you're unsure who is speaking."
        if level in ("bau", "allow") and not id_gate.gating():
            _id_line = (id_gate.stranger_note(id_gate.camera_answers(presence))
                        if _stranger else id_gate.reply_line(user_voice))
            sys = _id_line + sys + id_gate.label_note(text=user_text)   # round 17/20
        elif level in ("bau", "allow"):
            if user_voice and prompt_clean_on():
                # 2026-11-29 (EAR_BRIDGE_PROMPT_CLEAN): the same rule without "house service", the wall or the board
                sys = (
                    "THIS TURN IS THE SIGNED-IN USER — not guest mode. His face is known and this turn's voice "
                    "matched. Full service. Use your tools now for anything he asks that needs one. "
                    "Do not refuse. Do not offer instead of doing. Do not say "
                    "guest mode. Ignore memory that you are a guest.\n"
                    + sys
                    + " The User is signed in by this turn's voice — full service is allowed. Use your tools this turn."
                )
            elif user_voice:
                # Ear is the authority. Hindsight/SOUL guest text must not win.
                sys = (
                    "THIS TURN IS BAU — not guest mode. The User is face-sticky "
                    "and this-turn voice matched. Full house service. Use tools "
                    "now for anything they ask (documents, wall, board, files). "
                    "Do not refuse. Do not offer instead of doing. Do not say "
                    "guest mode. Ignore memory that you are a guest.\n"
                    + sys
                    + " User is authenticated with this-turn voice — full house "
                    "service is allowed. Execute with tools this turn."
                )
            elif prompt_clean_on():
                sys += (" Face-only session — chat is fine; do NOT use tools this turn (display, memory write, "
                        "system). Tools need the User's voice.")
            else:
                sys += (
                    " Face sticky session only — chat OK; do NOT use tools "
                    "(the board, display, memory write, system). Tools need User voice."
                )
    sys += _overlay_for(http_profile, addressed)
    _cancel_note = cancels.context_note(user=user_text)   # round 15 (g): the house agent's shape, once
    try:                    # b30 12-17 (cut_rework.py, CRISSA_CUT_REWORK): the rework of a cut answer, in the same slot, not used up
        if cut_rework.pending():
            _rw, _rw_why = cut_rework.note_for(user_text, resume=bool(_TURN_FLAGS.get("resume")))   # a no-words resume: her point goes on
            _log({"event": "cut_todo", "act": "note" if _rw else "culled", "why": _rw_why, "chars": len(_rw),
                  "mode": cut_rework.mode()})
            if _rw and cut_rework.mode() == "on" and not cancels.stop_question(user_text, cancels.latest()):
                _cancel_note = _rw
    except Exception as _rwe:  # noqa: BLE001 - today's note
        _log({"event": "cut_todo_error", "error": str(_rwe)[:120]})
    if READING_CLOSE and _READING_STATE.get("drop_note"):
        _READING_STATE["drop_note"] = False
        _cancel_note = ""                            # round 16: he ended it ("for good"); nothing to go on from
    elif _cancel_note and reading_closed_since(float((cancels.latest() or {}).get("ts") or 0)):
        _cancel_note = ""
    if brief_reading and CONTINUE_POSITION:
        _cancel_note = ""                            # round 17: used up here; the continue note says where she is
    if _cancel_note:
        sys += " The previous spoken reply was interrupted and cancelled." + _cancel_note
    if system_note:
        sys += system_note           # round 15: "go on" after a reading says where she stopped and asks for the next part
    elif not _cancel_note and _gate_notice() == "interrupted":
        sys += (
            " The previous spoken reply was interrupted and cancelled. "
            "Do not continue it. Answer only this turn."
        )
    gw = _gateway(http_profile)
    sys += model_line(gw)                          # round 16: her own model, from Connect's config
    payload = {
        "model": gw["model"],
        # Thinking ON burns completion tokens first — keep room for spoken content.
        # Override with EAR_BRIDGE_MAX_TOKENS; default matches Crissa profile max_tokens.
        # Round 15: the talk dial reply.max_tokens (EAR_BRIDGE_MAX_TOKENS overrides it), a reading's own budget.
        "max_tokens": int(max_tokens) if max_tokens else reply_budget(),
        "temperature": 0.35,
        "chat_template_kwargs": {"enable_thinking": AGENT_THINKING},   # False = a spoken turn does not reason first (ops: required); EAR_BRIDGE_AGENT_THINKING=1 for a trial
        # the owner's recent exchanges when the endpoint keeps none (round 14, history_for)
        "messages": [{"role": "system", "content": sys}]
        + history_for(level, gw, brief_reading=bool(brief_reading and CONTINUE_POSITION))
        + [{"role": "user", "content": user_text}],
    }
    if not payload["max_tokens"]:
        del payload["max_tokens"]                     # 0 on the dial: no cap of ours
    # Round 15 (the User: "limit prompt to 10k tok or so"): what is sent stays under reply.context_tokens; the oldest
    # history goes first, never the system prompt or the turn.
    payload["messages"], _dropped = fit_context(payload["messages"], context_cap())
    if _dropped:
        _log({"event": "context_trimmed", "dropped": _dropped, "est_tokens": est_tokens(payload["messages"])})
    # HARD tool lock: guest, contested, or any turn without this-turn User voice.
    # session_held alone never grants tools (2026-08-12 guest board inject).
    if (
        level in ("guest", "silent", "deny")
        or force_reprove
        or not user_voice
        or level not in ("bau", "allow", "legacy")
    ):
        # tool_choice=none suppresses tools at the API layer.
        payload["tool_choice"] = "none"
    _public_only = False
    if _stranger:
        _log({"event": "stranger_no_tools", "profile": gw["profile"], "level": level, "security": id_gate.mode(),
              "camera": id_gate.camera_answers(presence), "ways": id_gate.recognised_by(id_gate.camera_answers(presence))})
    if ("tool_choice" in payload and public_tools.on() and level not in ("guest", "silent", "deny")
            and read_no_grant_road() == "fetch" and not _stranger):
        # EAR_BRIDGE_PUBLIC_FOR_NON_USER (his ruling 12-05 14:40): a turn without his ID may reach only what is public
        _pub = public_tools.only_public(display_call.tools(gw["url"]))
        if _pub:
            del payload["tool_choice"]
            payload["tools"] = _pub
            payload["messages"][0]["content"] += own_tools.tools_paragraph([public_tools._name(t) for t in _pub])
            _public_only = True
            _log({"event": "public_only_tools", "profile": gw["profile"], "tools": [public_tools._name(t) for t in _pub],
                  "level": level, "user_voice": bool(user_voice)})
    # HER DISPLAY TOOL (round 26, display_call.py): offered on a turn whose tools are allowed, else she is told she
    # cannot show anything this turn (.101: "pulling it up now" three times with no tool)
    try:
        from . import job_queue as _jq_turn
        _jq_turn.reset_turn_starts()                   # b31 S108 mend 1: the bound on job starts is per USER turn (this function runs once a turn, spoken or typed)
    except Exception:  # noqa: BLE001
        pass
    update_item_call.note_asker(level, user_voice)     # build 28: update_item runs only for the identified User
    local_docs.note_asker(level, user_voice)           # build 29: read_document runs only for the identified User
    camera_call.note_asker(level, user_voice)          # build 31: look runs only for the identified User
    brain_flags_call.note_asker(level, user_voice)     # build 32 §2: adjust_brain_lane runs only for the identified live User
    model_registry_call.note_asker(level, user_voice)  # build 32 §3: model_registry mutations run only for the identified live User
    config_change_call.note_asker(level, user_voice)   # build 32 §5: propose_config_change confirmations run only for the identified live User
    template_fill.note_asker(level, user_voice)        # build 29: fill_template runs only for the identified User
    calculate_call.note_asker(level, user_voice)       # build 29: calculate runs only for the identified User
    practice_deal.note_asker(level, user_voice)        # build 30: the INVENTED practice deal, only for the identified User
    board_call.note_asker(level, user_voice)           # build 29 her board: only for the identified User
    blackboard_call.note_asker(level, user_voice)      # build 30 blackboard: only for the identified User
    projects.note_asker(level, user_voice)             # b30 12-17 projects: only for the identified User
    impress_call.note_asker(level, user_voice)         # build 30 G3 Impress drive: only for the identified User
    file_skill_call.note_asker(level, user_voice)      # build 29 her file skill: writes only for the identified User
    review_call.note_asker(level, user_voice)          # build 29 review loop: the check runs only for the identified User
    job_queue.note_asker(level, user_voice)            # build 30: a background job starts only for the identified User
    judge_call.note_asker(level, user_voice, person_id or "")   # build 30: the judge's queue and APPROVED, the identified User only
    try:
        from . import tool_gate_call
        tool_gate_call.note_turn(verdict, user_text)   # build 31 (CRISSA_APPROVAL_NAMES_RISK): this turn's own proof of the person, for an approval
    except Exception:  # noqa: BLE001
        pass
    from . import helpers_call
    helpers_call.note_asker(level, user_voice)         # build 30 T3/T4: helpers run only for the identified User
    _d_tools = (display_call.tools(gw["url"])
                if level not in ("guest", "silent", "deny") and not _public_only and not _stranger else [])
    _job_turn = bool(_d_tools) and job_hold.on() and job_hold._flag("EAR_BRIDGE_JOB_NO_BOARD") and job_hold.job_ask(user_text)
    _dsn = ""                                          # b31 mend 5: the kit-shown deliverable fact of this turn (set below, said next to the ask)
    if _job_turn:
        _d_tools = _job_turn_tools(_d_tools, user_text)
    if _d_tools and "tool_choice" not in payload and prompt_clean_on():
        payload["tools"] = _d_tools                # 2026-11-29: the paragraph names exactly the schema's tools
        payload["messages"][0]["content"] += own_tools.tools_paragraph(
            [((t or {}).get("function") or {}).get("name") for t in _d_tools])
        payload["messages"][0]["content"] += display_call.SCREEN_HABIT_LINE
    elif _d_tools and "tool_choice" not in payload:
        payload["tools"] = _d_tools
        if any(own_tools.handles(((t or {}).get("function") or {}).get("name")) for t in _d_tools):
            payload["messages"][0]["content"] += own_tools.prompt_line()   # cut 15; + one search line when web_search is set (A4, 11-27)
        payload["messages"][0]["content"] += display_call.SCREEN_HABIT_LINE
    elif _d_tools:
        payload["messages"][0]["content"] += display_call.NO_SCREEN_LINE
    if self_tools.on() and self_tools.asks_about_own_tools(user_text):
        # 12-08 (CRISSA_SELF_TOOLS_ANSWER, on unless 0): 'what are your tools?' is answered from THIS turn's own tool table, not
        # from recall (12-02 12:41: recall found a docs page with no tool list and she read it out)
        payload["messages"][0]["content"] += self_tools.note(payload.get("tools") or [], own_tools.TOOL_GLOSS)
        _log({"event": "self_tools_note", "tools": [((x or {}).get("function") or {}).get("name") for x in payload.get("tools") or []],
              "user": user_text[:80]})
    if skills.on():
        # build 25 (CRISSA_SKILLS, dark): one line naming her skills on a turn that offers tools, and the body of the one
        # his words ask for (skills.py). Off: nothing here runs, her turn byte for byte as before.
        skills.turn_start()
        if payload.get("tools"):
            _sk_text, _sk_hit = skills.turn_text(user_text, [((x or {}).get("function") or {}).get("name")
                                                             for x in payload.get("tools") or []])
            if _sk_text:
                payload["messages"][0]["content"] += _sk_text
                _log({"event": "skills_line", "skill": _sk_hit, "chars": len(_sk_text)})
            if _sk_hit and reply_meta is not None:
                reply_meta["skill_note"] = _sk_hit         # this turn's answer is never read at length (skills.one_line)
    if payload.get("tools") and can_make.on():
        # build 30 (CRISSA_CAN_MAKE_LINE, default on): what she can make, built from this turn's tools and switches
        payload["messages"][0]["content"] += can_make.line([((x or {}).get("function") or {}).get("name") for x in payload["tools"]])
    if board_call.on() and board_call._is_user() and not _job_turn:
        # build 29 (CRISSA_BOARD, default 1): her working board rides every turn of the identified User until it is cleared
        # (nothing is added while it is empty); the sheet shows the same state (display_call)
        payload["messages"][0]["content"] += " " + board_call.prompt_line()        # her DO line, the User's turns only
        _brd = board_call.note()
        if _brd:
            payload["messages"][0]["content"] += _brd
            _log({"event": "board_note", "chars": len(_brd)})
    if payload.get("tools") and level in USER_LEVELS and local_docs._is_user() and not _job_turn:
        deliverable_shown.show_pending(_log)                   # a skeleton kept ready (nobody was checked in the room) is shown now: this turn is the User's, recognised
        _dsn = deliverable_shown.note(None, _log)       # b31 12-27 (CRISSA_DELIVERABLE_SHOWN, acts at 1): ONE fact while the kit's skeleton is on the display; said next to the ask (mend 5), with the length line
    if payload.get("tools") and projects.on() and projects._is_user() and not _job_turn:
        payload["messages"][0]["content"] += " " + projects.prompt_line()      # b30 12-17: offer a project when work is talked through
    _project_current_note(payload)                     # b31 12-24: the current project, the User's turns only
    _bb_line = blackboard_call.prompt_line() if (payload.get("tools") and blackboard_call._is_user()) else ""
    if _bb_line:
        payload["messages"][0]["content"] += " " + _bb_line
        _bbn = blackboard_call.note() if blackboard_call.on() else ""
        if _bbn:
            payload["messages"][0]["content"] += _bbn
            _log({"event": "blackboard_note", "chars": len(_bbn)})
    if impress_call.active():
        _impn = impress_call.note()
        if _impn:
            payload["messages"][0]["content"] += " " + _impn
            _log({"event": "impress_note", "chars": len(_impn)})
    if payload.get("tools") and display_call.work_reshow(user_text, DISPLAY_TOOL_URL):
        # (14 Dec live run 2, CRISSA_WORK_PAGE_RESHOW) he asked for her steps / sources: the Work on screen page is up again
        payload["messages"][0]["content"] += (" The Work on screen page (your steps and the source documents of the last job) is up on the "
                                              "sheet again. Say one short line that it is up. Do not read it aloud and do not put a skill or "
                                              "any other page on the sheet.")
        _log({"event": "work_page_reshown", "user": user_text[:80]})
    if enquiry_drafts.on() and payload.get("tools"):
        # build 29 part Y (CRISSA_ENQUIRY_DRAFTS, dark): the enquiry-draft wordings, the User's turn about an enquiry only
        _eq_text = enquiry_drafts.turn_text(user_text, local_docs._is_user())
        if _eq_text:
            payload["messages"][0]["content"] += _eq_text
            _log({"event": "enquiry_drafts_note", "chars": len(_eq_text)})
    if (payload.get("tools") or own_tools.habit_on()) and level in USER_LEVELS and local_docs._is_user():
        # b31 12-27 (CRISSA_SPOKEN_ANSWER_HABIT, ships 0): at 1 the habit line is said on every turn of the User, tools or none
        if _dsn:                                    # mend 5 (27 Dec): the fact was in the system text, where a long text loses its middle; the 18-run round saw it fired 57 times and still read rows aloud
            payload["messages"][-1]["content"] = str(payload["messages"][-1]["content"]) + "\n\n[Bridge note:" + _dsn + "]"     # the bridge's own mark (todo_carry.NOTE_MARKERS): not the User's words
        _sn = own_tools.spoken_turn_note([((t or {}).get("function") or {}).get("name") for t in payload.get("tools") or []])
        if _sn:                                     # b30 12-18: a spoken answer has a length (item 3); next to the ask, where it is read
            payload["messages"][-1]["content"] = str(payload["messages"][-1]["content"]) + _sn
    if job_facts.on() and level in USER_LEVELS and local_docs._is_user():
        # b30 12-18 (CRISSA_JOB_FACTS): while a document job is open, the facts of it ride every turn, built from the tool results
        # and records (job_facts.py); the chat's 600-character clip stays for ordinary chat. A log line carries the size only.
        _jf = job_facts.block()
        if _jf:
            if job_facts.slot() == "turn":              # next to the ask, where the brain reads last (a 20,000-character system text loses its middle)
                payload["messages"][-1]["content"] = str(payload["messages"][-1]["content"]) + "\n\n" + job_facts.turn_wrap(_jf)
            else:
                payload["messages"][0]["content"] += _jf
            _log(dict({"event": "job_facts", "chars": len(_jf), "n": job_facts.LAST["reads"], "count": len(job_facts.LAST["dropped"])},
                      **job_facts.log_counts()))   # b31 S81: counts only (marks = the brackets in the shown text, worked_out beside it)
    _d_calls = {"c": None}
    _d_offered = bool(payload.get("tools"))
    _read_first = READ_ASK_NOTE in (system_note or "")
    _rs_private = bool(payload.get("tools")) and not _public_only     # his files and the lane: the User's turn only
    _rs_fetch = (reading_source.on() and _read_first and not payload.get("tools") and read_no_grant_road() == "fetch"
                 and not _stranger)
    if ((_stranger or read_retry_needs_tools() or reading_source.on()) and _read_first and not payload.get("tools")
            and not _rs_fetch):
        # EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS: an ask to read on a turn with no tools never reaches the brain (14:07)
        _road = read_no_grant_road()
        _log({"event": "read_no_grant", "profile": gw["profile"], "road": "see", "dial": _road, "level": level,
              "user_voice": bool(user_voice), "user": (user_text or "")[:80], **({"stranger": True} if _stranger else {})})
        if reply_meta is not None:
            reply_meta["read_no_grant"] = "see"
        if _stranger:                               # build 31: the line follows this computer's facts, names no camera where none answers
            return id_gate.stranger_line(id_gate.camera_answers(presence))
        return READ_NO_GRANT_LINE
    t0 = time.time()
    kicked = {"v": False}

    def _kick(buf: str) -> None:
        if kicked["v"] or on_first_clause is None:
            return
        clause = first_speakable_clause(buf)
        if not clause:
            return
        if (rehearsal_fixes.save_claim_on() and rehearsal_fixes.has_save_claim(clause)
                and not rehearsal_fixes.saved_in(rm.get("tools_ran"))):
            return        # build 25 item 24 (c): a "noted" clause waits; the finished reply decides (claim_checked)
        if (rehearsal_fixes.job_start_claim_on() and rehearsal_fixes.has_job_start_claim(clause)
                and not rm.get("job_started_in_turn")):
            return        # build 32 polish: a job-start claim clause waits until start_background_job returns
        if spoken_trace.hold_first_clause(clause):
            return        # b30 12-18 (CRISSA_SPOKEN_TRACE=on): a first clause with a figure or a state word waits for the trace
        kicked["v"] = True
        kicked["clause"] = clause
        if TOOL_MIDTEXT_DROP:
            rm["first_clause_said"] = clause      # A4 round 2: never drop the words her first clause came from
        _log({
            "event": "ttfs_clause",
            "profile": gw["profile"],
            "ms": int((time.time() - t0) * 1000),
            "t0": round(t0, 3), "t_clause": round(time.time(), 3),
            "clause": clause[:80],
        })
        on_first_clause(clause)

    rm = reply_meta if reply_meta is not None else {}   # round 17: the finish_reason is read on every turn
    intro = {"text": "", "how": "", "b2": None, "b1": None, "closed": False}   # 11-25: her words before the sheet
    _intro_lock = threading.Lock()
    try:
        tool_mark = {"at": 0, "seen": False}

        reading_ask = bool(READ_ASK_NOTE in (system_note or "")) and (READ_FILTER_ON or READ_HOLD_ON)
        _h1 = bool(read_memory_catch_on() and _read_first and payload.get("tools")
                   and not reading_source.from_memory(user_text))

        def _delta(buf: str) -> None:
            if reading_ask and not rm.get("read_from_shown"):
                # (11-28, EAR_BRIDGE_READ_FROM_SHOWN) the shown text read by the bridge is the page's own words, never
                # her self-talk: not filtered (the filter would drop a verse like "I will make him a helper")
                buf = clean_reading(buf, final=False)             # cut 8: her own self-talk is never spoken
                if READ_HOLD_ON and len(buf) < READ_SHORT_CHARS and not rm.get("abandoned"):
                    return                                        # held: not yet a reading (a summary / announcement is never spoken)
                if _h1 and not rm.get("h1_free") and not (tool_mark["seen"] or bool(_d_calls.get("c"))):
                    # (H1) EAR_BRIDGE_READ_MEMORY_CATCH: a reading she writes herself is spoken only once it says it is
                    # from memory (her own opener); else held for the one say-or-fetch retry below
                    if reading_source.opens_from_memory(buf):
                        rm["h1_free"] = True
                    else:
                        rm["h1_held"] = len(buf)
                        return
            _kick(buf)
            if on_more is not None:
                on_more(buf, tool_mark["seen"])

        def _intro_set(line: str, how: str) -> None:
            with _intro_lock:
                if intro["text"] or kicked["v"] or intro["closed"] or not line:
                    return
                intro.update(text=line, how=how)
            rm["intro_clause"] = line         # build 25 item 24 (b): the clause on the air is scripted, not her model's
            _log({"event": "display_intro", "profile": gw["profile"], "how": how,
                  "ms": int((time.time() - t0) * 1000), "line": line[:80]})
            _delta(line)

        def _display_first(name: str) -> None:
            """A tool call is streaming in before any word of hers: her one short line now. display: B1, B2 after the
            wait (EAR_BRIDGE_DISPLAY_INTRO); any other tool: B1 only, within TOOL_INTRO_WAIT_S (EAR_BRIDGE_TOOL_INTRO)."""
            if job_hold.first_call(name):      # part S3b: a document job: heads down at once, no late "Hang on."
                tool_work.job_round()
            tool_work.tool(name)               # 2026-11-29: she goes heads down once her lead-in is said (dark)
            if tool_work.job_now():            # CRISSA_JOB_AT_SCREEN: a document job is done at the screen: no working line
                turn_lines.quiet()
            else:
                turn_lines.tool(name)          # build 26 (hh): nothing of hers in this turn yet: the working line (dark)
            work_warning.STATE.tool(name)      # 2026-11-29: a tool round of hers is running (any tool)
            if kicked["v"]:
                return
            disp = name == "display"
            if not (display_call.intro_on() if disp else display_call.tool_intro_on()):
                return
            t_tool = time.time()

            def _b1() -> None:
                note = display_call.INTRO_ASK if disp else display_call.TOOL_INTRO_ASK
                ask = dict(payload, messages=list(payload["messages"]) + [{"role": "user", "content": note}],
                           max_tokens=40, stream=True)
                ask.pop("tools", None)
                ask.pop("tool_choice", None)
                reasoning_first.strip_cap(ask)             # build 26: a side ask never carries the reasoning cap
                try:
                    line = display_call.clean_intro(reasoning_first.side_ask(
                        lambda body: _stream_chat_text(gw["url"], body, key=gw["key"], timeout=3.0, session_id=None),
                        ask, "", ask="display_intro" if disp else "tool_intro", log=_log))
                    if disp or time.time() - t_tool <= display_call.TOOL_INTRO_WAIT_S:
                        if disp and display_call.is_clear_call(_d_calls["c"].partial_arg("display", "what") if _d_calls["c"] else ""):
                            line = display_call.TAKING_DOWN_LINE
                        _intro_set(line, "brain" if disp else "brain:" + str(name))
                    else:
                        _log({"event": "display_intro_late", "tool": name, "ms": int((time.time() - t_tool) * 1000)})
                except Exception as e:  # noqa: BLE001 - B2 covers display; any other tool: today's behaviour
                    _log({"event": "display_intro_error", "error": str(e)[:160]})

            if not disp:
                def _topic() -> None:          # dd 11-25: no line in time = his topic from the call's own arguments
                    time.sleep(display_call.INTRO_FALLBACK_S)
                    _intro_set(display_call.tool_topic_line(name, _d_calls["c"]), "topic:" + str(name))
                intro["b1"] = threading.Thread(target=_b1, name="tool-intro-b1", daemon=True)
                intro["b1"].start()
                intro["b2"] = threading.Thread(target=_topic, name="tool-intro-topic", daemon=True)
                intro["b2"].start()            # the round waits for it (below); a line from B1 may still come first
                return

            def _b2() -> None:
                time.sleep(display_call.INTRO_FALLBACK_S)
                c = _d_calls["c"]
                if display_call.is_clear_call(c.partial_arg("display", "what") if c else ""):
                    _intro_set(display_call.TAKING_DOWN_LINE, "title")
                    return
                _intro_set(display_call.intro_from_title(c.partial_arg("display", "title") if c else ""), "title")
            threading.Thread(target=_b1, name="display-intro-b1", daemon=True).start()
            intro["b2"] = threading.Thread(target=_b2, name="display-intro-b2", daemon=True)
            intro["b2"].start()

        def _call():
            _d_calls["c"] = display_call.Calls(on_first=_display_first) if payload.get("tools") else None
            _sc = _stream_chat_text
            if pace_ahead is not None:
                # WAY 2 A (EAR_BRIDGE_PACE, dark, pace.py): written in bursts kept a margin ahead of her voice
                _pcfg = pace.settings(read_chunk=READ_CHUNK)
                _ok, _why = pace.eligible(gw["url"], payload, connect.session_header(), _pcfg)
                if _ok:
                    def _sc(url, pl, **kw):                               # noqa: E306 - same call, paced
                        return pace.paced_stream(_stream_chat_text, url, pl, ahead_fn=pace_ahead, log=_log, cfg=_pcfg, **kw)
                else:
                    _log({"event": "pace_skip", "why": _why})
            return _sc(
                gw["url"],
                payload,
                key=gw["key"],
                timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                session_id=session_id,
                on_delta=_delta,
                on_tool=speculate.tool_guard(                  # round 17: no tool before his turn is final
                    id_gate.tool_guard(lambda n: (tool_mark.update(at=n, seen=True), _gateway_tool_event())[0],
                                       lambda: _get(PRESENCE, timeout=1.0), _log)),   # round 17: ID-only, his face
                on_tool_info=on_tool_info,
                meta=rm,
                stop=stop,
                calls=_d_calls["c"],
            )
        _shaped = shape_payload(payload, gw["url"])
        if _shaped:
            _log({"event": "gateway_payload", "profile": gw["profile"], "dropped": _shaped})
        if not speculate.before_ask():           # round 17: a turn that reached for a tool is asked again only once final
            _log({"event": "spec_tool_not_asked", "profile": gw["profile"], "user": user_text[:80]})
            return ""
        if reasoning_first.apply_cap(payload, _log):      # build 26 (EAR_BRIDGE_THINK_CAP, dark): a main turn keeps its reasoning, capped
            _log({"event": "gateway_payload", "profile": gw["profile"], "think_cap": payload["custom_params"]["thinking_budget"]})
        _rs_out = None
        if read_from_here.on() and read_from_here.words(user_text):
            _rs_out = _read_from_here_turn(user_text, rm, _delta)      # b30: the sheet's button; None = today's road
        if _rs_out is None and library.on() and _rs_private:
            _rs_out = _library_turn(user_text, payload, gw, session_id, rm, stop, _delta)     # b30 12-17: her library; None = today's road
        if _rs_out is None and projects.on() and _rs_private:
            _rs_out = _projects_turn(user_text, payload, rm, _delta)       # b30 12-17: her projects; None = today's road
        if _read_first and (reading_source.on() or read_memory_catch_on()):
            payload["messages"][0]["content"] += reading_source.MEMORY_INSTINCT   # his words: she says when it is from memory
        if _rs_out is None and reading_source.on() and _read_first:
            _ptitle = _offer_title(system_note)
            if _ptitle or not reading_source.from_memory(user_text):
                if speculate.on() and speculate.uncommitted():
                    if speculate.wait_tools_final() == "cancelled":
                        raise speculate.SpecTool("cancelled")     # he went on: the whole utterance is asked instead
                _rs_out = _read_source_turn(payload, user_text, gw, session_id, rm, stop, _delta, private=_rs_private,
                                            title=_ptitle)
            else:
                _log({"event": "reading_source", "step": "memory", "why": "his ask says from memory",
                      "user": user_text[:80]})
        try:
            content = _rs_out if _rs_out is not None else _call()
        except Exception as e0:
            if reasoning_first.cap_refused(e0, payload, _log):
                content = _call()                         # the server refused the cap fields: asked again without them
            # ONE QUIET RETRY (2026-10-12, .101: a lone 403 in 405 ms): an HTTP refusal that does not name the key, while
            # nothing of the answer has been spoken and the turn is still fresh, is asked once more before she says
            # anything. Kill: EAR_BRIDGE_RETRY_FRESH_S=0.
            elif quiet_retry_ok(e0, spoken=kicked["v"], elapsed_s=time.time() - t0):
                _log({"event": "gateway_retry", "profile": gw["profile"], "error": str(e0)[:200],
                      "body": logged_body(e0), "ms": int((time.time() - t0) * 1000)})
                content = _call()
            else:
                # A 400 THE REQUEST CAUSED (round 13): asked once more without the keys it names (repair_after_400).
                _fixed = repair_after_400(e0, payload, gw["url"], spoken=kicked["v"])
                if not _fixed:
                    raise
                _log({"event": "gateway_repair", "profile": gw["profile"], "error": str(e0)[:200],
                      "body": logged_body(e0), "dropped": _fixed, "ms": int((time.time() - t0) * 1000)})
                content = _call()
        if (empty_reply.on() and _rs_out is None and not _read_first and not _d_calls["c"] and not tool_mark["seen"]
                and not kicked["v"] and empty_reply.no_words(content) and not rm.get("abandoned") and not rm.get("runaway")
                and not rm.get("tool_markup") and not finish_refused(rm) and not (stop is not None and stop())):
            # b31 12-24 (empty_reply.py; the record, 12-16 16:09, 'Yes, please.': 14 s of work, then the empty line aloud): the brain
            # sent no word and no call. The SAME request is asked ONCE more (no new words to the brain); silent twice ends in the
            # plain line that says so (_empty_reply_end). A reading ask keeps its own retries. Kill CRISSA_EMPTY_REPLY_CURES=0.
            _fin0, _raw0 = rm.get("finish_reason"), len(content or "")
            rm["empty_asked_again"] = True
            content = _call()
            _log({"event": "empty_reply_reask", "profile": gw["profile"], "finish": _fin0, "raw_chars": _raw0,
                  "got": "call" if _d_calls["c"] else ("nothing" if empty_reply.no_words(content) else "words"),
                  "ms": int((time.time() - t0) * 1000)})
        if _d_calls["c"]:
            # HER OWN CALLS PASS THE SAME GATES (cut 15, 2026-10-29): a plain chat endpoint (Claude, xAI, a local server)
            # sends her tool calls as `tool_calls` deltas, never the gateway's tool event, so on_tool's guards - no tool
            # before his turn is final, and ID-only's face check (FaceFinder at his seat on a camera that turns) - never
            # ran for them. They run here, before a call is done; refused, the turn says the face line (ActRefused).
            # Kill EAR_BRIDGE_OWN_TOOL_GUARD=0.
            if OWN_TOOL_GUARD:
                _names = [str(c.get("name") or "") for c in _d_calls["c"].calls.values()]
                if SPEC_TOOL_KEEP and _names and all(n in READ_ONLY_TOOLS for n in _names):
                    _w = speculate.wait_tools_final()          # C: her line stays the draft's; the calls wait for final
                    _log({"event": "spec_tool_kept", "tools": _names, "result": _w})
                    rm.setdefault("tools_ran", []).extend(_names)      # build 25 item 24 (c): her speculated call counts
                    if _w == "cancelled":
                        raise speculate.SpecTool("cancelled")   # he went on: dropped, the whole turn is already queued
                if not _all_public(_names):         # EAR_BRIDGE_PUBLIC_FOR_NON_USER: a public fetch needs no face
                    speculate.tool_guard(id_gate.tool_guard(lambda n: None, lambda: _get(PRESENCE, timeout=1.0),
                                                            _log))(len(content))
            if intro["b2"] is not None:
                intro["b2"].join(max(display_call.INTRO_FALLBACK_S + 0.5, display_call.TOOL_INTRO_WAIT_S))   # decided first
            if intro["b1"] is not None and not intro["text"]:
                intro["b1"].join(display_call.TOOL_INTRO_WAIT_S)
            with _intro_lock:
                intro["closed"] = True                   # nothing late lands in the middle of her reply
            if content.strip() and os.environ.get("EAR_BRIDGE_LOG_WORDS_BEFORE_TOOL", "0") == "1":
                # (77 11-28) her first ask's own words before its tool call, as she wrote them (the lead-in lost at his
                # Wall's 10:14:47 could not be read from the log: these words were never logged). Log only. Dark.
                _log({"event": "words_before_tool", "profile": gw["profile"], "chars": len(content),
                      "text": content.strip()[:160], "tools": [str(c.get("name") or "") for c in _d_calls["c"].calls.values()]})
            if (intro["text"] and content.strip() and (todo_carry.intro_before_read_on() or todo_carry.read_from_shown_on())
                    and (reading_ask or todo_carry.asked_to_read(user_text, also=read_aloud_ask))
                    and not clean_reading(content, final=True).strip()):
                # HER LEAD-IN IS SAID FIRST (2026-11-28, his Wall 10:14:47: "Pulling up Genesis 1 for you." was made and
                # never said). PINNED: her first ask wrote self-talk before its tool call ("I'll pull up Genesis 1."); it
                # took the lead-in's place as the head below, then the reading filter dropped it, so neither was said and
                # her first words were the text. Those words are all self-talk: the lead-in is the head. Dark:
                # EAR_BRIDGE_INTRO_BEFORE_READ=1 (and with EAR_BRIDGE_READ_FROM_SHOWN=1).
                _log({"event": "intro_before_read", "profile": gw["profile"], "dropped": content.strip()[:80],
                      "intro": intro["text"][:80]})
                content = ""
            if intro["text"] and not content.strip():
                content = intro["text"]                  # 11-25: her words before the sheet are the head of her reply
            content = _display_round(payload, content, _d_calls["c"], gw, session_id, rm, stop,
                                     tool_work.on_answer(_delta), pace_ahead=pace_ahead)   # its first words: she comes up
        elif rm.get("runaway") and runaway.on() and runaway.retry_on() and not (stop is not None and stop()):
            # 12-03 (his 'that has looped on me twice'): her first ask ran away and was cut: the turn is finished, asked once
            # more with her kept words, else one plain line (_runaway_finish). Kill EAR_BRIDGE_RUNAWAY_RETRY=0.
            content = _runaway_finish(payload, content, gw, session_id, rm, stop, _delta)
        elif tool_markup.on() and rm.get("tool_markup"):
            # cut 6: the first ask wrote its tool call as text and ran none; a runnable call is run (12-18), else asked once more for words
            _mk_ok, _mk_out = _markup_first_round(payload, content, gw, session_id, rm, stop, _delta, pace_ahead=pace_ahead)
            content = _mk_out if _mk_ok else (content + " " + _markup_reask(payload, payload["messages"], content, gw, session_id, rm, stop, _delta)).strip()
        elif _d_offered and "tools" not in payload:
            display_call.refused(gw["url"])      # the endpoint refused `tools` (repair_after_400): not offered again
        content, after_tool = split_after_tool(content, tool_mark["at"])
        content = content.strip()
        if SHOWN_READ_HEAD_CLEAN and rm.get("read_after_clause"):
            after_tool = True                             # said whole after the clause on the air, never matched to it
        if reading_ask and not rm.get("read_from_shown"):
            content = clean_reading(content, final=True).strip()
        _h1_hit = bool(_h1 and rm.get("h1_held") and not rm.get("h1_free") and not rm.get("read_from_shown")
                       and not _d_calls.get("c") and not (stop is not None and stop()))
        if _h1_hit:
            # (H1) a long reading with no source and no from-memory opener: ONE retry asks her to say so or to fetch
            _log({"event": "read_memory_caught", "where": "first_answer", "chars": len(content)})
            _p3 = dict(payload, messages=list(payload["messages"]) + [{"role": "assistant", "content": content},
                                                                       {"role": "user", "content": display_truth.own_note(reading_source.SAY_OR_FETCH)}])
            _c3 = display_call.Calls() if _p3.get("tools") else None
            rm["h1_held"] = 0
            _more3 = _stream_chat_text(gw["url"], _p3, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                       session_id=session_id, on_delta=_delta, meta=rm, stop=stop, calls=_c3)
            if _c3:
                _more3 = _display_round(_p3, _more3, _c3, gw, session_id, rm, stop, _delta)
            if rm.get("read_from_shown") or rm.get("h1_free") or reading_source.opens_from_memory(_more3):
                content = str(_more3 or "").strip()
            else:
                _nm3 = _named_title(user_text, _offer_title(system_note))
                content = reading_source.say_back_miss(_nm3, "I couldn't find %s on a page." % _nm3)
                _log({"event": "read_memory_caught", "where": "retry", "chars": len(str(_more3 or ""))})
        _retry_due = (not _h1_hit and not rm.get("reading_source") and READ_RETRY_ON and not rm.get("read_from_shown") and READ_ASK_NOTE in (system_note or "") and (len(content) < READ_SHORT_CHARS or READ_REFUSED.match(content))
                and rm.get("finish_reason") != "length" and not rm.get("abandoned") and not (stop is not None and stop())
                and not (read_retry_needs_tools() and not payload.get("tools")))     # never a fetch note to no tools
        if _retry_due and rm.get("read_short_said"):
            # b30 12-22 (EAR_BRIDGE_SHORT_READ_SAID): the bridge itself gave the brain the short / empty line this turn, so the answer is
            # short because the text is short (or the page was empty and the brain already retried inside its tool rounds): no second ask
            _log({"event": "read_short_retry_skipped", "profile": gw["profile"], "chars": len(content), "why": "short_text_said"})
        if _retry_due and not rm.get("read_short_said"):
            _head = "" if (READ_HOLD_ON and reading_ask) else content       # held, so never spoken: the retry's text REPLACES a short first answer
            _p2 = dict(payload, messages=list(payload["messages"]) + ([{"role": "assistant", "content": content}] if content else [])
                       + [{"role": "user", "content": display_truth.own_note(READ_RETRY_NOTE)}])
            _log({"event": "read_short_retry", "profile": gw["profile"], "chars": len(content)})
            _c2 = display_call.Calls() if _p2.get("tools") else None
            _forced_done = False
            if (READ_ASK_FORCE_TOOL and _p2.get("tools") and not _d_calls.get("c") and not tool_mark.get("seen")
                    and any(((t or {}).get("function") or {}).get("name") == "web_read" for t in _p2["tools"])):
                # EAR_BRIDGE_READ_ASK_FORCE_TOOL (12-04, record test 25): a read ask whose first answer had NO tool call is asked
                # once with web_read forced, before the plain-words retry (which turns "no tool" into a recitation from memory).
                _pf = dict(_p2, tool_choice={"type": "function", "function": {"name": "web_read"}})
                _cf = display_call.Calls()

                def _df(acc2: str) -> None:
                    _delta((_head + " " + acc2).strip() if _head else acc2)
                _morf = _stream_chat_text(gw["url"], _pf, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                          session_id=session_id, on_delta=_df, meta=rm, stop=stop, calls=_cf)
                _log({"event": "read_ask_forced_tool", "profile": gw["profile"], "called": bool(_cf), "chars_first": len(content)})
                if _cf:
                    _morf = _display_round(_pf, _morf, _cf, gw, session_id, rm, stop, _df)
                    content = (_head + " " + _morf).strip() if _head else _morf.strip()
                    if reading_ask:
                        content = clean_reading(content, final=True).strip()
                    _forced_done = True

            if not _forced_done:
                def _d2(acc2: str) -> None:
                    _delta((_head + " " + acc2).strip() if _head else acc2)
                _more2 = _stream_chat_text(gw["url"], _p2, key=gw["key"], timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
                                           session_id=session_id, on_delta=_d2, meta=rm, stop=stop, calls=_c2)
                if _c2:
                    _more2 = _display_round(_p2, _more2, _c2, gw, session_id, rm, stop, _d2)
                elif tool_markup.on() and rm.get("tool_markup"):
                    _mk_ok, _mk_out = _markup_first_round(_p2, _more2, gw, session_id, rm, stop, _d2)
                    _more2 = _mk_out if _mk_ok else (_more2 + " " + _markup_reask(_p2, _p2["messages"], _more2, gw, session_id, rm, stop, _d2)).strip()
                content = (_head + " " + _more2).strip() if _head else _more2.strip()
                if reading_ask:
                    content = clean_reading(content, final=True).strip()
        if (_read_first and reading_source.on() and not rm.get("read_from_shown")
                and reading_source.opens_from_memory(content)):
            reading_source.note_recital(_named_title(user_text, _offer_title(system_note)))   # his "no, pull it" may follow
    except Exception as e:
        if isinstance(e, speculate.SpecTool):     # round 17: a tool before his turn was final - the read stopped, no tool
            _spec_tool_restart(str(e), user_text)
            return ""
        if isinstance(e, id_gate.ActRefused):     # round 17, Security ID-only: a tool call without his face at the camera
            _log({"event": "tool_refused_no_face", "profile": gw["profile"], "why": str(e),
                  "ms": int((time.time() - t0) * 1000)})
            return id_gate.act_line(str(e))
        if isinstance(e, privacy_calls.BrainNotHere):   # build 31: Office is on and the brain is elsewhere - nothing was sent
            _log({"event": "brain_not_here", "profile": gw["profile"], "why": str(e)[:200],
                  "ms": int((time.time() - t0) * 1000)})
            return getattr(e, "say", "") or privacy_calls.BRAIN_NOT_HERE_SAY      # build 31: offline mode and kill-search speak their own sentence
        if model_refused(e):                      # round 17: the model declined it - not a reach error
            _log({"event": "gateway_refusal", "profile": gw["profile"], "error": str(e)[:200],
                  "code": _http_code(e), "key_refused": False, "body": logged_body(e),
                  "ms": int((time.time() - t0) * 1000)})
            return REFUSAL_LINE
        refused = key_refused(e)
        _log(
            {
                "event": "gateway_error",
                "profile": gw["profile"],
                "error": str(e)[:200],
                "key_refused": bool(refused),
                # the provider's own words (masked, one line): .101's three 400s logged none (round 13)
                "body": logged_body(e) if _http_code(e) is not None else None,
                "ms": int((time.time() - t0) * 1000),
            }
        )
        return gateway_error_line(addressed or gw["profile"], refused)
    finally:
        # 12-06: a turn that ends ANY way (a dropped speculative tool, a refusal, an error) closes the intro: the title /
        # topic fallback thread still asleep must not log or say a stale lead-in after the turn is gone
        with _intro_lock:
            intro["closed"] = True
    if finish_refused(rm):                         # round 17: the model declined in the stream (see Declined)
        _log({"event": "gateway_refusal", "profile": gw["profile"], "finish_reason": rm.get("finish_reason"),
              "code": None, "key_refused": False, "chars": len(content), "ms": int((time.time() - t0) * 1000)})
        return declined_reply(kicked.get("clause"))
    _reply_done(len(content or ""))               # the tail rule: all of her reply has arrived
    _filler = consider.filler_opener(content or "") if consider.mode() != "off" else ""
    if _filler:                                    # step 3, report-only: a reply that opens with filler, logged (a day's count)
        _log({"event": "filler_opener", "opener": _filler, "reply": (content or "")[:80]})
    _log(
        {
            "event": "gateway_ms",
            "profile": gw["profile"],
            "addressed": addressed,
            "ms": int((time.time() - t0) * 1000),
            "stream": True,
            "ttfs": kicked["v"],
            "after_tool": bool(after_tool),
        }
    )
    # Speak answer only — never reasoning/thinking fields (the User: none spoken)
    # Drop leaked think blocks if parser left them in content
    _raw_reply = content or ""
    content = re.sub(r"<think>[\s\S]*?</think>", " ", content, flags=re.I)
    content = re.sub(r"</?think>", " ", content, flags=re.I)
    _before_plan = content
    content = spoken_from_reply(content)
    if SAY_KEEPS and _before_plan.strip() and not content.strip() and say_ask(user_text):
        # (candidate B's pre-check, said-right 12:55:30: "say exactly this. I will read it till you live" -> her brain
        # said the words, and the planning filter took "I will ..." for her planning: an empty reply, the stock "I heard
        # you, but I have nothing useful to say.") when he asked her to SAY something, her words are the answer
        content = re.sub(r"\s+", " ", _before_plan).strip()
        _log({"event": "say_kept", "profile": gw["profile"], "chars": len(content)})
    elif (NEVER_EMPTIED and _before_plan.strip() and not content.strip()
          and not (_d_calls.get("c") or tool_mark.get("seen"))):
        # EAR_BRIDGE_NEVER_EMPTIED (2026-11-29): the planning rule drops a leading "I will / I'll / Let me" sentence only
        # when something is left, or when a tool call follows it this turn (a lead-in). A whole reply like "I'll keep
        # that in mind." is her answer: spoken as it is, never the empty-reply line.
        content = re.sub(r"\s+", " ", _before_plan).strip()
        _log({"event": "never_emptied", "profile": gw["profile"], "chars": len(content), "text": content[:80]})
    if HISTORY_TOOL_MARK and content:
        content = strip_tool_record(content)      # never say a tool record, should her reply ever carry one
    # Framework exceptions are not dialogue (the User 2026-08-04: "API call failed
    # after 3 retries: Connection error." went out her mouth verbatim). Keep
    # the raw words in the journal for the janitor/steward flow; speak human.
    if re.match(
        r"\s*(?:API call failed|Traceback \(most recent call last\)|"
        r"[A-Za-z_.]+(?:Error|Exception)\b)",
        content,
    ):
        _log({"event": "gateway_error_reply", "raw": content[:400]})
        return "My brain link hiccuped — give me a second and ask again."
    # Strip accidental markdown / tool-ish dumps / long IDs for the typed
    # reply + logs. Name phonetics (Ada→ā′də) stay in house-speak / Cosy —
    # never in the logged/typed string (the User 2026-08-13).
    _pre_display = content
    content = _for_display(content)
    if (empty_reply.on() and not content.strip() and not empty_reply.no_words(_pre_display)
            and not (stop is not None and stop())):
        # b31 12-24 (empty_reply.py): only a table or code: asked once for sentences, with the reply as the brain wrote it (its lines kept)
        content = _said_in_sentences(_before_plan.strip() or _pre_display, payload, gw, session_id, rm, stop)
    # Drop CJK if model slips into Chinese (Cosy will speak whatever we pass)
    if re.search(r"[\u4e00-\u9fff]", content):
        content = re.sub(r"[\u4e00-\u9fff]+", " ", content)
        content = re.sub(r"\s+", " ", content).strip()
        if not content or len(content) < 8:
            content = "Sorry — let me say that in English. What do you need?"
    if job_hold.on():
        content = _job_hold_reply(content, _before_plan, payload, gw, session_id, rm, stop, _delta)   # part S items 4, 5
    content = _spoken_trace_reply(content, user_text, payload, gw, session_id, rm, stop, level)   # b30 12-18 (saycheck)
    if not content:
        content, _jsc = rehearsal_fixes.check_job_start_claim(content, rm)
        if _jsc:
            _log({"event": "job_start_claim_unbacked", "profile": gw["profile"],
                  "finish_reason": rm.get("finish_reason"), "changed": True,
                  "reason_kind": rehearsal_fixes.job_start_refusal_kind(rm.get("job_start_refused")),
                  "chars": len(content)})
            return AfterTool(content) if after_tool else content
        if job_hold.on():
            _log({"event": "fallback_raw", "where": "empty", "raw": job_hold.raw_clip(_before_plan)})
        # b31 12-24 (empty_reply.py): by its cause. A stopped turn owes nothing; the words after the last tool are the answer and go
        # on through the checks below; else one plain line that says what happened (the old line where no cause is known)
        _end_line, _end_how = _empty_reply_end("empty", _raw_reply, _before_plan, rm, gw, stop, after_tool=bool(after_tool),
                                               tools=bool(rm.get("tools_ran") or _d_calls.get("c") or tool_mark.get("seen")),
                                               reading=bool(_read_first))
        if _end_how != "after_tool_words":
            return _end_line
        content = _end_line
    # An answer speaks in full (the User 2026-10-02); the callout trim is for tool-result callouts only, and
    # a model answer is not one - so no cap here.
    _pre_callout = content
    content = _spoken_tool_callout(content)
    if not content:
        content, _jsc = rehearsal_fixes.check_job_start_claim(content, rm)
        if _jsc:
            _log({"event": "job_start_claim_unbacked", "profile": gw["profile"],
                  "finish_reason": rm.get("finish_reason"), "changed": True,
                  "reason_kind": rehearsal_fixes.job_start_refusal_kind(rm.get("job_start_refused")),
                  "chars": len(content)})
            return AfterTool(content) if after_tool else content
        if job_hold.on():
            _log({"event": "fallback_raw", "where": "callout", "raw": job_hold.raw_clip(_pre_callout)})
        _log_empty_reply("callout", _raw_reply, _pre_callout, rm, gw)
        return "I heard you, but I have nothing useful to say."
    content = claim_checked(content, session_id=session_id, profile=gw["profile"], after_tool=after_tool)
    content, _jsc = rehearsal_fixes.check_job_start_claim(content, rm)
    if _jsc:
        _log({"event": "job_start_claim_unbacked", "profile": gw["profile"],
              "finish_reason": rm.get("finish_reason"), "changed": True,
              "reason_kind": rehearsal_fixes.job_start_refusal_kind(rm.get("job_start_refused")),
              "chars": len(content)})
    content, _sc = rehearsal_fixes.check_save_claim(content, rm.get("tools_ran"))
    if _sc:
        _log({"event": "save_claim_unbacked", "profile": gw["profile"], "tools": list(rm.get("tools_ran") or []),
              "spoken": content[:160]})
    if level in USER_LEVELS and local_docs._is_user():
        deliverable_shown.reply_row(content, job_done=bool(rm.get("job_done")), log=_log, get_screen=None)     # b31 12-27: one shape row per spoken reply (never cuts it)
    return AfterTool(content) if after_tool else content


# THE REVISE TURN SPEAKS, IT DOES NOT ACT (the User 2026-09-30: "block tool calls in the
# revise-the-rest-of-the-reply turn only"). 10:16 that turn - "he kept talking, say the corrected rest" - reached
# for her hands again and ran the display tool a third time: 65 more seconds of silence on a turn whose whole
# job is one sentence. The gateway has no per-request way to withhold tools from its agent, so the bridge
# enforces it: the prompt says no tools, and the first tool event frame ends the read. Closing the
# stream is how the gateway learns (it interrupts the agent on an SSE disconnect), and the turn returns TEXT
# ONLY - the draft it was asked to correct, else what she had said before reaching. Kill
# EAR_BRIDGE_REVISE_NO_TOOLS=0 (the revise turn may use tools again).
REVISE_NO_TOOLS = os.environ.get("EAR_BRIDGE_REVISE_NO_TOOLS", "1").strip().lower() not in ("0", "false", "no", "off")
REVISE_NO_TOOLS_LINE = " Do not call any tool in this turn: answer from what you already know."
REVISE_BRIEF_LINE = (
    " Reply in 1-2 short spoken sentences only. No preamble such as 'Below is the complete final version', "
    "no Markdown headings, no bullets, and no bold or italic formatting."
)


def revise_max_tokens() -> int:
    """Token cap for remainder_revise (default 180; 0 restores reply_budget() or 4096)."""
    raw = os.environ.get("EAR_BRIDGE_REVISE_MAX_TOKENS", "180").strip()
    try:
        n = int(float(raw)) if raw != "" else 180
    except ValueError:
        n = 180
    if n <= 0:
        return reply_budget() or 4096
    return n


def revise_brief_on() -> bool:
    """Keep remainder_revise brief, plain speech with markdown stripped and length-cut tail dropped."""
    return os.environ.get("EAR_BRIDGE_REVISE_BRIEF", "1").strip().lower() not in ("0", "false", "no", "off")


def _strip_revise_markdown(text: str) -> str:
    """Strip stray Markdown headings, bullets, numbered-list prefixes, and bold/italic markers for speech."""
    lines = []
    for raw in (text or "").splitlines():
        ln = raw.strip()
        if not ln:
            continue
        ln = re.sub(r"^#{1,6}\s+", "", ln)
        ln = re.sub(r"^[-*\u2022+]\s+", "", ln)
        ln = re.sub(r"^\d+[.)]\s+", "", ln)
        if ln:
            lines.append(ln)
    out = " ".join(lines)
    out = re.sub(r"\*\*([^*]+)\*\*", r"\1", out)
    out = re.sub(r"__([^_]+)__", r"\1", out)
    out = re.sub(r"(?<!\w)\*(\S(?:[^*]*\S)?)\*(?!\w)", r"\1", out)
    out = out.replace("`", "")
    return re.sub(r"\s+", " ", out).strip()


class _ReviseToolCall(Exception):
    """The revise turn reached for a tool; the read stops here."""


def crissa_revise_remainder(
    *,
    spoken: str,
    extra: str,
    draft_rest: str,
    http_profile: str = "crissa",
    session_id: str | None = None,
    on_first_clause=None,
) -> str:
    """Regenerate the unspoken rest after he continued mid-reply."""
    gw = _gateway(http_profile)
    max_tok = revise_max_tokens()
    brief = revise_brief_on()
    sys_msg = (
        REVISE_SYSTEM
        + (REVISE_NO_TOOLS_LINE if REVISE_NO_TOOLS else "")
        + (REVISE_BRIEF_LINE if brief else "")
    )
    payload = {
        "model": gw["model"],
        "max_tokens": max_tok,
        "temperature": 0.35,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {"role": "system", "content": sys_msg},
            {
                "role": "user",
                "content": remainder_revise_user(spoken, extra, draft_rest),
            },
        ],
    }
    t0 = time.time()
    kicked = {"v": False}
    heard = {"text": ""}
    req_meta: dict = {}

    def _no_tools(_at: int) -> None:
        raise _ReviseToolCall()

    def _kick(buf: str) -> None:
        if kicked["v"] or on_first_clause is None:
            return
        clause = first_speakable_clause(_strip_revise_markdown(buf) if brief else buf)
        if not clause:
            return
        kicked["v"] = True
        _log(
            {
                "event": "ttfs_clause",
                "profile": gw["profile"],
                "ms": int((time.time() - t0) * 1000),
                "t0": round(t0, 3), "t_clause": round(time.time(), 3),
                "clause": clause[:80],
                "revise": True,
            }
        )
        on_first_clause(clause)

    def _delta(buf: str) -> None:
        heard["text"] = buf
        _kick(buf)

    reasoning_first.apply_cap(payload, _log)      # build 26 (EAR_BRIDGE_THINK_CAP, dark): no tools here, only reasoning to bound
    if isinstance(payload.get("max_tokens"), (int, float)) and payload["max_tokens"] > max_tok:
        payload["max_tokens"] = max_tok

    def _ask_rest() -> str:
        return _stream_chat_text(
            gw["url"],
            payload,
            key=gw["key"],
            timeout=_env_http_timeout("EAR_BRIDGE_CRISSA_TIMEOUT", 0.0),
            session_id=session_id,
            on_delta=_delta,
            on_tool=_no_tools if REVISE_NO_TOOLS else None,
            meta=req_meta,
        ).strip()

    try:
        try:
            content = _ask_rest()
        except Exception as e_cap:
            if not reasoning_first.cap_refused(e_cap, payload, _log):
                raise
            content = _ask_rest()                 # the server refused the cap fields: once more without them
    except _ReviseToolCall:
        # the stream is closed (the `with` in _stream_chat_text), which interrupts the agent on the gateway
        content = ((draft_rest or "").strip() or heard["text"].strip())
        _log({"event": "revise_tool_blocked", "profile": gw["profile"],
              "ms": int((time.time() - t0) * 1000), "chars": len(content),
              "kept": "draft" if (draft_rest or "").strip() else "said_before_the_tool"})
    except Exception as e:
        _log(
            {
                "event": "revise_error",
                "profile": gw["profile"],
                "error": str(e)[:200],
                "ms": int((time.time() - t0) * 1000),
            }
        )
        return (draft_rest or "").strip()
    content = re.sub(r"<think>[\s\S]*?</think>", " ", content, flags=re.I)
    content = re.sub(r"</?think>", " ", content, flags=re.I)
    if brief:
        content = _strip_revise_markdown(content)
    content = spoken_from_reply(content)
    if brief and req_meta.get("finish_reason") == "length":
        content = _drop_partial_tail(content)
    _log(
        {
            "event": "revise_ms",
            "profile": gw["profile"],
            "ms": int((time.time() - t0) * 1000),
            "stream": True,
            "ttfs": kicked["v"],
            "chars": len(content),
            "max_tokens": max_tok,
            "finish_reason": req_meta.get("finish_reason"),
        }
    )
    return (content or "").strip()


CALLOUT_MAX = 220


def _spoken_tool_callout(content: str, *, callout: bool = False) -> str:
    """Reduce a TOOL-RESULT CALLOUT to info only (strip process / offers), short, ending at a sentence.

    The User 2026-10-02: an ordinary answer is NOT a callout - it gets no cap and speaks in full. Since
    2026-08-12 this ran on every free-air reply and cut it to two sentences and then 220 raw characters, so her
    answers stopped mid-word ("...persisted there, so when", 681 chars returned, 220 spoken). Only a caller
    that is speaking a tool result passes callout=True; everything else comes back as it went in.
    """
    if not callout:
        return (content or "").strip()
    t = (content or "").strip()
    # Drop process / framing openers (repeat until stable)
    for _ in range(3):
        nt = re.sub(
            r"^(?:okay[,.]?\s+|alright[,.]?\s+|sure[,.]?\s+|got it[,.]?\s+|done[,.]?\s+)?"
            r"(?:board survey complete[.!]?\s*|"
            r"here(?:'s| is) the full picture[^.]{0,40}[.!]?\s*|"
            r"i(?:'ve| have)? (?:just )?(?:checked|looked(?: that)? up|surveyed|"
            r"pulled|loaded|opened)[^.]{0,100}[.!]\s*|"
            r"looking (?:that|it) up[^.]{0,40}[.!]\s*|"
            r"let me (?:check|look|pull|file)[^.]{0,80}[.!]\s*|"
            r"the (?:kan ?ban )?board is (?:now )?(?:up|showing|visible)[^.]{0,80}[.!]\s*)",
            "",
            t,
            count=1,
            flags=re.I,
        ).strip()
        if nt == t:
            break
        t = nt
    # Drop trailing offers / capability tours (common after tool results)
    t = re.sub(
        r"\s*(?:want me to|would you like me to|shall i|i can also|"
        r"happy to walk|go through the details|walk through)[^?]*\??\s*$",
        "",
        t,
        flags=re.I,
    ).strip()
    # Drop "it's pointing to the board at a link" style junk
    t = re.sub(r"\s*(?:at a link|the link is|http\S+)\s*", " ", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.")
    if not t:
        return ""
    # Callout length: up to 2 sentences within CALLOUT_MAX chars, always ending at a sentence; a first
    # sentence that alone runs long is cut at its last whole word and closed - never mid-word.
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", t) if p.strip()]
    out = ""
    for p in parts[:2]:
        cand = (out + " " + p).strip()
        if len(cand) > CALLOUT_MAX:
            break
        out = cand
    if not out and parts:
        first = parts[0]
        cut = first.rfind(" ", 0, CALLOUT_MAX)
        out = (first[:cut] if cut > 0 else first[:CALLOUT_MAX]).rstrip(" ,;:-") + "."
    return out


def _reset_speech_logs() -> None:
    """New process = new session. Do not replay last week's mouth.

    Truncates the jsonl the Control Panel tails, empties the TTS gate
    last_reply, and clears leftover chalkboard text. Journal history stays
    in systemd; this is the live speech surface.
    """
    for p in (LOG, SPEAK_LOG):
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("", encoding="utf-8")
        except OSError:
            pass
    _write_tts_gate(speaking=False, last_reply="", deaf_until=0.0)
    try:
        req = urllib.request.Request(
            FACE_CHALK,
            data=json.dumps({"kind": "clear", "target": "chalk"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=2)
    except Exception:
        pass


def _write_tts_gate(
    *,
    speaking: bool,
    last_reply: str,
    deaf_until: float,
    notice: str = "",
) -> None:
    """Let rail-stt drop Cosy echo from the turn log (shared gate file)."""
    try:
        TTS_GATE.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": "house_tts_gate/v1",
            "speaking": bool(speaking),
            "last_reply": (last_reply or "")[:800],
            "who": "crissa",
            "deaf_until": float(deaf_until),
            "notice": (notice or "")[:80],
            "updated_ts": time.time(),
        }
        TTS_GATE.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    except OSError:
        pass


def _gate_notice() -> str:
    """Mic/TTS-gate notice, if still fresh (name-interrupt toast)."""
    try:
        if not TTS_GATE.is_file():
            return ""
        g = json.loads(TTS_GATE.read_text(encoding="utf-8"))
        if not isinstance(g, dict):
            return ""
        notice = str(g.get("notice") or "").strip().lower()
        if not notice:
            return ""
        ts = float(g.get("updated_ts") or 0.0)
        if ts and (time.time() - ts) > 8.0:
            return ""
        return notice
    except Exception:
        return ""


# HER NAME AND A STOP STOP HER AT ONCE, WHATEVER THE VOICE PRINT SAYS (round 16, .101 2026-10-13 00:40:39: "Crissa,
# stop." came with no voice print, `pid null` under the ear's identity hold, so the name-interrupt refused it and it
# went to the model over her line: ~5 s, ~10 s when the first try was dropped; "Chris, stop." with a print stopped her
# at once). Kill: EAR_BRIDGE_NAME_STOP_ANY_VOICE=0 (round 15: any media flag or a scratch voice holds it back).
NAME_STOP_ANY_VOICE = os.environ.get("EAR_BRIDGE_NAME_STOP_ANY_VOICE", "1").strip().lower() not in (
    "0", "false", "no", "off")


# A PAUSE IS FRESH for this long after her last stop or pause (cancels.json): his continue lifts it (hear_gate, round
# 16 (c)). Kill: EAR_BRIDGE_PAUSE_LIFT=0 (hear_gate reads it too).
PAUSE_LIFT_S = float(os.environ.get("EAR_BRIDGE_PAUSE_LIFT_S", "600"))


def resume_pending(now: float | None = None) -> bool:
    """Was she stopped or paused within PAUSE_LIFT_S?"""
    try:
        rec = cancels.latest()
        ts = float(rec.get("ts") or 0.0)
    except Exception:  # noqa: BLE001
        return False
    now = time.time() if now is None else float(now)
    return bool(ts) and 0.0 <= now - ts <= PAUSE_LIFT_S


def name_interrupt_hit(
    text: str,
    *,
    speaking: bool,
    busy: bool,
    stamp: dict | None = None,
    person_id: str | None = None,
) -> bool:
    """True when she is on the air (or generating) and he said her name.

    TV / scratch vocative must not cut her off — same test as unpause
    (cf3ef85). Pause means her mouth and her reflexes, not only the LLM.
    """
    if not (speaking or busy):
        return False
    pid = str(person_id or (stamp or {}).get("person_id") or "").strip()
    if not NAME_STOP_ANY_VOICE and (media_turn(stamp) or is_scratch(pid)):
        return False
    wm = barge_match(text)        # round 14: wake_match, then her name as the ear writes it over her line ("Chris")
    if wm.get("would_by_sentence"):   # b30 CRISSA_NAME_BY_SENTENCE=report: the name in one sentence would have stopped her
        _log({"event": "name_by_sentence", "would": "barge", "where": "name_interrupt", "mode": "report",
              "text": str(text)[:120], "residual": str(wm.get("would_residual") or "")[:100], "pid": pid or None})
    elif wm.get("hit") and wm.get("by") == "sentence":
        _log({"event": "name_by_sentence", "would": "barge", "where": "name_interrupt", "mode": "on",
              "text": str(text)[:120], "pid": pid or None})
    if not wm.get("hit"):
        return False
    if _name_about_her(text, "name_interrupt"):
        return False                 # b30 his 12-17 rule: her name as a sentence's subject or object is talk ABOUT her
    if NAME_STOP_ANY_VOICE:
        # round 16: only the media gate's own verdict (TV-shaped sound) holds a barge-in back - an identity hold on a
        # short line with no voice print is not media (hear_gate.wake_media) - and a voice the ear could not name may
        # stop her with her name, never ask her something over her line
        if wake_media(stamp):
            return False
        if is_scratch(pid) and not stop_only(str(wm.get("residual") or "")):
            return False
    profile = str(wm.get("profile") or "").strip().lower()
    route = str(wm.get("route") or "direct").strip().lower()
    return profile == "crissa" and route == "direct"


_pa_yield_at = 0.0


def pa_yield_for_hear(gate: dict, *, session_open: bool = False) -> None:
    """Cut a running PA line on vocative, User-at-mic, or Active session speech.

    house-speak yields before Cosy paplay. That never ran when pause skipped
    the reply (measured 2026-08-28 16:50: PA on, user_ready, crissa_skip).
    Active/LISTENING used to wait for Cosy (2–4 s first hop) when the turn
    had no voice stamp yet (16:59:14 pid null). Subprocess — rails do not
    import crissa. Non-blocking: the yield waits up to 1.5s for paplay
    death and must not stall the ear loop.
    """
    user_mic = bool(gate.get("user_ready") or gate.get("user"))
    if not (gate.get("unpause") or user_mic or session_open):
        return
    if not PA_PLAY.is_file() or not HOUSE_SPEAK.is_file():
        return
    global _pa_yield_at
    now = time.time()
    if now - _pa_yield_at < 1.2:
        return
    _pa_yield_at = now
    try:
        subprocess.Popen(
            [SPEAK_PYTHON, str(HOUSE_SPEAK), "--pa-yield"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        why = (
            "unpause"
            if gate.get("unpause")
            else ("user_ready" if user_mic else "session_open")
        )
        _log({"event": "pa_yield", "why": why})
    except Exception:
        pass


# b30 12-23 (review finding 6, R6): A CUT THE PERSON DID NOT ASK FOR KEEPS THE WORDS WAITING TO BE ANSWERED; A DROP IS ALWAYS LOGGED.
# EAR_BRIDGE_CUT_KEEPS_QUEUE = report (default: the queue is wiped as before, a `pending_drop` row says what mode 1 would keep) | 1 (kept
# unless the cut is the person's own stop) | 0 (today's bytes: wiped, no row). THE TABLES BELOW ARE BY NAME, never a pattern.
CUT_OWN_STOPS = frozenset({
    "name_interrupt", "job_cut", "take_down", "impress_stop", "house-mode", "over_line_stop", "sentence_yield_stop",
    "priority_line_yes", "work_warning_yes", "read_from_here",
    "barge_asr", "barge_turn",          # his new words replace the turn: today's law, unchanged
})
CUT_KEEPS_REASONS = frozenset({         # cuts he did not ask for: the mic hold, the inline yield, the pause cap, the speak timeout
    "mic_hold", "mic_hold_pause_max", "speak_timeout", "mic_in_use_cancel", "sentence_yield_join", "announce_yield",
    # the foreman's ruling 12-23 on the reasons the builder found in neither list: a pause or a yield is not a stop
    "wind_down", "held_over_pause", "continuation_yield", "sentence_yield_pause", "over_line_pause",
})
# DROP, as today (the foreman's ruling 12-23): every other reason: heard_over_act (the words heard over the line are acted on now and
# replace what waited), speech_wins_work (the person's words cut the work), over_line_ignore / _continue, the bare default "interrupt".


def _cut_keeps_mode() -> str:
    # EAR_BRIDGE_CUT_KEEPS_QUEUE = report (default: wiped as before + a pending_drop row) | 1 (a cut the person did not ask for keeps the queued words) | 0 (today, no row)
    v = str(os.environ.get("EAR_BRIDGE_CUT_KEEPS_QUEUE", "report") or "report").strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report"


def _cut_pending_row(reason: str, words) -> dict | None:
    """The row for a cut that finds words in _pending (None: nothing queued, or mode 0). Mode 1 + a kept cut = `pending_kept`."""
    if not words:
        return None
    mode_ = _cut_keeps_mode()
    if mode_ == "0":
        return None
    keep = str(reason) in CUT_KEEPS_REASONS and str(reason) not in CUT_OWN_STOPS
    text = str(words[0] or "")
    return {"event": "pending_kept" if (mode_ == "1" and keep) else "pending_drop", "reason": str(reason),
            "chars": len(text), "would_keep": bool(keep), "head": text[:60], "mode": mode_}


def abort_mouth(reason: str = "interrupt") -> None:
    """Stop Cosy + paplay. Mic notice: interrupted. Do not finish the old line."""
    global _speaking, _speak_proc, _pending, _cancel_token
    try:                                         # b30 12-23 (cut_work_todo.py): work his words cut is marked unfinished, BEFORE the token moves
        _cw = cut_work_todo.on_cut(
            reason, work_warning.STATE,
            owner=bool(_TURN_OWN.get("owner")) and _TURN_OWN.get("token") == work_warning.STATE.token,
            reading=bool(_TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on")))
        if _cw:
            _log(_cw)
    except Exception:  # noqa: BLE001
        pass
    _mp = mouth_pause.PAUSE.cancel(reason)    # b30 12-18: a paused line becomes this cancel (mouth_pause.py)
    if _mp is not None:
        _mouth_pause_record(_mp, reason)
    if impress_call.active():
        impress_call.pause_from_voice(f"abort: {reason}")
    if _speaking or _speak_proc is not None:
        # THE CANCEL RECORD (round 15 (g), cancels.py): where she stopped, for the glass's log and the next turn
        try:
            try:                                     # b30 12-17: was the line cut a reading? (the resume road reads it)
                _LAST_CUT.update(reading=bool(held_act.reading_now(_cancel_token) or (
                    _TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on"))), why=reason, at=time.time())
            except Exception:  # noqa: BLE001
                _LAST_CUT.update(reading=False, why=reason, at=time.time())
            _rec = cancels.record(reason, _SAY.rows())
            try:                                     # b30 12-17 (cut_rework.py): his words cut her answer: a to-do for the rework
                _is_reading = bool(held_act.reading_turn(_cancel_token) or (
                    _TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on")))
                if _rec and cut_rework.on_cut(_rec, reason, reading=_is_reading):
                    _log({"event": "cut_todo", "act": "finish", "why": reason, "mode": cut_rework.mode()})
            except Exception:  # noqa: BLE001
                pass
            if _rec:
                _log({"event": "cancel", "why": reason, "summary": _rec.get("summary"),
                      "last_sentence": _rec.get("last_sentence"), "spoken_chars": _rec.get("spoken_chars")})
                heard_roll.note("crissa", _rec.get("summary") or "", "cancelled", kind="cancel")
        except Exception as _ce:  # noqa: BLE001 - a record never keeps her talking
            _log({"event": "cancel_record_error", "error": str(_ce)[:160]})
            _rec = None
        her_words.cut(_rec, reason)           # round 18: the log marks the rest of her row as not said
    _cancel_token += 1
    prespeak.PRE.drop()                       # round 26: a rest started during her clause goes unheard too
    prepare_hold.PREP.drop()                  # a prepared first clause too (2026-11-24)
    if announced_on():
        threading.Thread(target=fh_cancel_older, args=(_cancel_token, reason), daemon=True, name="fh-cancel").start()
    proc = _speak_proc
    _speak_proc = None
    if proc is not None:
        _PG.stop_now(proc)                    # b30 12-18: its own group only when it leads one, else the one process; never pid 1
    try:
        req = urllib.request.Request(
            COSY_ABORT,
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=1.0)
    except Exception:
        pass
    _speaking = False
    _SPOKE["end"] = time.time()   # step 3 features: when her line ended
    with _dispatch_lock:
        _cut_row = _cut_pending_row(reason, _pending)
        if not (_cut_row is not None and _cut_row["event"] == "pending_kept"):
            _pending = None
    if _cut_row is not None:
        _log(_cut_row)
    _write_tts_gate(
        speaking=False,
        last_reply="",
        deaf_until=0.0,
        notice="interrupted",
    )
    _log({"event": "interrupt", "reason": reason})


def pause_mouth(reason: str, bid: str) -> bool:
    """(b30 12-18, mouth_pause.py, EAR_BRIDGE_MIC_HOLD_KEEPS_WORK) Her voice and the line's drawn pieces stop now and her face
    goes back to listening, as abort_mouth does, but the cancel token stays: the turn's brain call and tool rounds go on and
    the line waits for the verdict (speak_blocking). Where she stopped is kept for a cancel record written only if the pause
    becomes a cancel. False = no voice process on the air (nothing to pause: the caller cancels as before)."""
    global _speaking, _speak_proc
    proc = _speak_proc
    if proc is None:
        return False
    at = time.time()
    mouth_pause.PAUSE.start(bid, why=reason, at=at, token=_cancel_token, pid=getattr(proc, "pid", None), rows=_SAY.rows())
    prespeak.PRE.drop()                       # a rest armed during the line is said again from the cut, not from its arm
    prepare_hold.PREP.drop()
    if announced_on():                        # the line's own drawn pieces (this token) are cancelled too
        threading.Thread(target=fh_cancel_older, args=(_cancel_token + 1, reason), daemon=True, name="fh-cancel").start()
    _speak_proc = None
    _PG.stop_now(proc)                        # b30 12-18: its own group only when it leads one, else the one process; never pid 1
    try:
        urllib.request.urlopen(urllib.request.Request(COSY_ABORT, data=b"{}", headers={"Content-Type": "application/json"},
                                                      method="POST"), timeout=1.0)
    except Exception:
        pass
    _speaking = False
    _SAY.end(at)
    _SPOKE["end"] = at
    _write_tts_gate(speaking=False, last_reply="", deaf_until=0.0, notice="interrupted")
    _log({"event": "mouth_pause", "id": bid, "why": reason, "token": _cancel_token})
    return True


def _mouth_pause_record(mp: dict, reason: str) -> None:
    """A pause became a cancel: the cancel record as abort_mouth writes it, of where she stopped (the pause's rows and time)."""
    why = str(mp.get("why") or reason)
    try:
        try:
            _LAST_CUT.update(reading=bool(held_act.reading_now(_cancel_token) or (
                _TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on"))), why=why, at=float(mp.get("at") or 0))
        except Exception:  # noqa: BLE001
            _LAST_CUT.update(reading=False, why=why, at=float(mp.get("at") or 0))
        _rec = cancels.record(why, list(mp.get("rows") or []), now=float(mp.get("at") or 0) or None)
        try:
            _is_reading = bool(held_act.reading_turn(_cancel_token) or (
                _TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on")))
            if _rec and cut_rework.on_cut(_rec, why, reading=_is_reading):
                _log({"event": "cut_todo", "act": "finish", "why": why, "mode": cut_rework.mode()})
        except Exception:  # noqa: BLE001
            pass
        if _rec:
            _log({"event": "cancel", "why": why, "summary": _rec.get("summary"), "last_sentence": _rec.get("last_sentence"),
                  "spoken_chars": _rec.get("spoken_chars"), "paused_s": round(time.time() - float(mp.get("at") or 0), 2)})
            heard_roll.note("crissa", _rec.get("summary") or "", "cancelled", kind="cancel")
        her_words.cut(_rec, why)
    except Exception as _ce:  # noqa: BLE001 - a record never keeps her talking
        _log({"event": "cancel_record_error", "error": str(_ce)[:160]})
    _log({"event": "mouth_pause_end", "id": mp.get("id"), "act": "cancel", "why": str(reason or "")[:60],
          "paused_s": round(time.time() - float(mp.get("at") or 0), 2)})


def _mouth_pause_on_barge(snap: dict) -> None:
    """barge.STATE's change hook: a cut record that ends in took / dropped / lost turns a pause into today's cancel AT ONCE
    (before the joined turn or the stop is dispatched); going on waits for the tick (the resume's quiet)."""
    if not mouth_pause.PAUSE.paused():
        return
    got = mouth_pause.PAUSE.settle(str(snap.get("state") or ""), str(snap.get("id") or ""), due=False, now=time.time())
    if got == "cancel":
        abort_mouth(mic_hold.CUT_WHY)


asr_barge.STATE.on_change = _mouth_pause_on_barge


def _mouth_pause_tick(now: float) -> bool:
    """(the ear loop, before _barge_tick) A pause in flight: she goes on when the cut record's resume is due and nobody is
    talking (no "Go on." turn: the line says itself again from the top of its sentence); took / dropped / lost or the cap:
    today's cancel. True = a pause is in flight (the resume road waits)."""
    if not mouth_pause.PAUSE.paused():
        return False
    snap = asr_barge.STATE.snapshot()
    st = str(snap.get("state") or "")
    due = st == "resume" and now >= float(snap.get("resume_at") or 0.0) and not ear_still_hearing()
    got = mouth_pause.PAUSE.settle(st, str(snap.get("id") or ""), due=due, now=now)
    if got == "go_on":
        asr_barge.STATE.went_on("her paused line goes on")
        mouth_pause.PAUSE.go_on(str(snap.get("why") or ""))
        _log({"event": "mouth_pause_go_on", "id": snap.get("id"), "why": snap.get("why"),
              "paused_s": round(now - float(mouth_pause.PAUSE.current().get("at") or now), 2)})
    elif got == "cancel":
        abort_mouth(mic_hold.CUT_WHY)
    return mouth_pause.PAUSE.paused()


# ---- b30 12-22: WIND DOWN on a sustained, loud-enough voice (wind_down.py; EAR_BRIDGE_WIND_DOWN = report | 1 | 0) ----
_WD = wind_down.Watch()
_WD_LAST: dict = {}                              # the ear's last first-frame notice: {"bid", "onset", "at"}
_WD_FACING: dict = {"ok": None, "ts": None, "asked": 0.0, "n_faces": None, "n_ts": None}
_WD_LAST: dict = {"db": None}                   # b30 B1: the level of the last slow-stop decision (a log fact for the judges)
_WD_POLL_S = 0.05
_WD_NOWORD_QUIET_S = 6.0


def _wd_outcome(*, route: str = "", action: str = "", to_her=None, no_words: bool = False, count: bool = False) -> None:
    """ONE wind_down_outcome row for the open episode (None open = nothing). Never raises, never changes a road."""
    try:
        if wind_down.mode() == "0":
            return
        row = _WD.outcome(time.time(), route=route, action=action, to_her=to_her, no_words=no_words, count=count)
        if row:
            _log({"event": "wind_down_outcome", **row})
    except Exception:  # noqa: BLE001
        pass


def _wd_scope() -> tuple:
    """(in_scope, line_key, kind): a line of this bridge is sounding, a conversation is open, no work warning, no hold or
    pause in flight. Answer, reading and her own announce lines."""
    try:
        proc = _speak_proc
        if proc is None or not _speaking:
            return False, None, ""
        if not barge_scope()[0] or not hear_session_open():
            return False, None, ""
        if work_warning.STATE.warning_on_air():
            return False, None, ""
        if mouth_pause.PAUSE.paused():
            return False, None, ""
        cur = mic_hold.HOLD.current()
        if cur.get("state") == "held" and time.time() - float(cur.get("at") or 0) <= mic_hold.HELD_MAX_S:
            return False, None, ""
        _bs = asr_barge.STATE.snapshot()
        _bst = str(_bs.get("state") or "")
        if _bst == "cut":                          # a cut still waiting for its words
            return False, None, ""
        if _bst == "heard" and time.time() - float(_bs.get("heard_at") or 0.0) <= wind_down.heard_s():
            return False, None, ""                 # b30 12-23: 'heard' is in flight only briefly; an old one never silences the rule
        kind = "reading" if (_TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on")) else (
            "answer" if _dispatch_busy else "announce")
        return True, getattr(proc, "pid", None) or id(proc), kind
    except Exception:  # noqa: BLE001
        return False, None, ""


def _wd_facing_poll(now: float) -> None:
    """The presence service's facing fact, asked at most once a second and never on the watcher's own thread."""
    if not wind_down.facing_on() or now - float(_WD_FACING.get("asked") or 0) < 1.0:
        return
    _WD_FACING["asked"] = now

    def _go() -> None:
        try:
            pres = _get(PRESENCE, timeout=0.4) or {}
            f = pres.get("facing")
            if isinstance(f, dict) and f.get("ts") is not None:
                _WD_FACING.update(ok=bool(f.get("ok")), ts=float(f["ts"]))
            fc = pres.get("face") if isinstance(pres.get("face"), dict) else {}
            if fc.get("n_faces") is not None:                 # b30 B1: the same read, the faces in view (a log fact)
                _WD_FACING.update(n_faces=fc.get("n_faces"), n_ts=time.time())
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=_go, name="wind-down-facing", daemon=True).start()


def _wind_down_tick(now: float, state: dict | None = None) -> dict | None:
    """One look (about every 50 ms): feed the flag to the rule; on a decision write the row and (mode 1) act."""
    m = wind_down.mode()
    if m == "0":
        return None
    ok, key, kind = _wd_scope()
    if state is None:
        state = _mic_flag_read()
    if ok:
        _wd_facing_poll(now)
    row = _WD.feed(now, state, line_key=key, in_scope=ok, facing=_WD_FACING.get("ok"), facing_ts=_WD_FACING.get("ts"))
    if row is None:
        return None
    _WD_LAST["db"] = row.get("db")
    try:
        spoken = int(cancels.position(_SAY.rows()).get("spoken_chars") or 0)
    except Exception:  # noqa: BLE001
        spoken = None
    base = {"event": "wind_down", "id": row["id"], "sustain_s": row["held_s"], "need_s": row["need_s"], "db": row["db"],
            "echo_db": row["echo_db"], "over_db": row["over_db"], "facing": row["facing"], "line": kind, "chars": spoken}
    if m != "1":
        _log({**base, "act": "would"})
        return row
    if not wind_down.ear_tags_episode():
        _WD.mark_acted("blocked")
        _log({**base, "act": "blocked", "why": "the ear does not tag a voice already going (wind_down.ear_tags_episode)"})
        return row
    try:
        _wind_down_act(row, base)
    except Exception as e:  # noqa: BLE001 - any error = today's behaviour
        _log({**base, "act": "error", "error": str(e)[:120]})
    return row


def _wind_down_act(row: dict, base: dict) -> None:
    """Mode 1: a short fade, then the mouth_pause road for this hold whatever KEEPS_WORK says (the cancel token does not
    move), and a hold with why wind_down in mic_hold.HOLD so the road after the pause is the existing one."""
    proc = _speak_proc
    fd = wind_down.fade(getattr(proc, "pid", None)) if proc is not None else {"faded": False, "why": "no_proc"}
    bid = str(_WD_LAST.get("bid") or row["id"])
    onset = None
    try:
        onset = float(_WD_LAST.get("onset")) if _WD_LAST.get("onset") is not None else None
    except (TypeError, ValueError):
        onset = None
    snap = asr_barge.AIR.snapshot()
    ans = snap[-1] if snap else None
    answering = bool(_dispatch_busy)
    paused = bool(answering and pause_mouth(wind_down.CUT_WHY, bid))
    if not paused:
        abort_mouth(wind_down.CUT_WHY)
    t_cut = time.time()
    asr_barge.STATE.cut(bid, partial="", via="mic", answering=answering, now=t_cut, cut_why=mic_hold.CUT_WHY)
    _barge_keep_session(t_cut)
    mic_hold.HOLD.start(bid, onset_ts=onset, at=t_cut, answer=ans, turn=continuation_yield.current_turn(), why=wind_down.CUT_WHY)
    _WD.mark_acted("paused")
    _log({**base, "act": "paused", "paused": paused, "fade": fd})
    _wd_tell_ear(bid, onset)                  # b30 12-22: the ear is told, once, that this voice is the episode that paused her


def _wd_tell_ear(bid: str, onset) -> None:
    """The one tell to the ear (POST <ear>/v1/ear/hold {id, why: wind_down, onset_ts}) on its own thread, never blocking the
    pause. The ear's answer {ok, how}: ok = the episode is now the one that cut her (its decode carries barge_id, its end is
    told); not ok / no answer / over the limit = ONE `wind_down_tag` row ok false and the hold is ended as a blip so nothing is
    left stuck 'held' and her line resumes."""
    threading.Thread(target=_wd_tell_run, args=(bid, onset), name="wind-down-tag", daemon=True).start()


def _wd_tell_run(bid: str, onset) -> None:
    """The body of the tell (own thread in production; a test calls it directly)."""
    t0 = time.time()
    ans, err = None, ""
    try:
        req = urllib.request.Request(_STT + "/v1/ear/hold", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"id": bid, "why": wind_down.CUT_WHY, "onset_ts": onset}).encode("utf-8"))
        with urllib.request.urlopen(req, timeout=wind_down.tag_timeout_s()) as r:
            ans = json.loads(r.read().decode() or "{}")
    except Exception as e:  # noqa: BLE001 - a failed tell is a row and a resume, never a stuck pause
        err = str(e)[:100]
    ok = bool(isinstance(ans, dict) and ans.get("ok"))
    _log({"event": "wind_down_tag", "id": bid, "ok": ok, "how": (ans or {}).get("how") if isinstance(ans, dict) else None,
          "why": err or ((ans or {}).get("why") if isinstance(ans, dict) else None),
          "ms": round((time.time() - t0) * 1000.0, 1)})
    if not ok:
        try:
            barge_from_ear({"phase": "end", "id": bid, "turn": False, "why": "wind_down_tag_failed",
                            "cut_why": mic_hold.CUT_WHY})   # the existing end road: no words = a blip, she goes on
        except Exception as e:  # noqa: BLE001
            _log({"event": "wind_down_tag_resume_error", "id": bid, "error": str(e)[:120]})


def _wind_down_loop() -> None:
    quiet_since = None
    while True:
        time.sleep(_WD_POLL_S)
        try:
            now = time.time()
            if wind_down.mode() == "0":
                time.sleep(1.0)
                continue
            _wind_down_tick(now)
            # an episode whose voice is over and whose words never came to a judge (report mode has no hold to end it)
            if _WD.open_id(now):
                st = _mic_flag_read() or {}
                if not st.get("in_use"):
                    quiet_since = quiet_since or now
                    if now - quiet_since >= _WD_NOWORD_QUIET_S:
                        _wd_outcome(no_words=True)
                        quiet_since = None
                else:
                    quiet_since = None
            else:
                quiet_since = None
        except Exception:  # noqa: BLE001 - the watcher never takes the bridge down
            time.sleep(1.0)


def _start_wind_down() -> None:
    if wind_down.mode() == "0":
        return
    threading.Thread(target=_wind_down_loop, name="wind-down", daemon=True).start()
    _log({"event": "wind_down_armed", "mode": wind_down.mode(), "margin_db": wind_down.margin_db(),
          "sustain_s": wind_down.sustain_s(), "facing_s": wind_down.sustain_facing_s()})


def barge_scope() -> tuple[bool, str]:
    """Is the line on the air one the ear's first word may cut (round 17, asr_barge)? Only this bridge's own lines -
    her replies, her readings, her callouts and acks: the announcer's board lines and Lila (Setup's host, the house's
    Render studio) are other processes' house-speak and never this bridge's, and while Setup walks (init-run.json
    running) nothing of hers is cut: Setup's lines are Setup's. (True, why) / (False, why)."""
    if not asr_barge.on():
        return False, "off"
    if not (_speaking or _speak_proc is not None):
        return False, "not_speaking"
    if setup_running():
        return False, "setup"
    return True, "her_line"


def barge_from_ear(body: dict) -> dict:
    """POST /v1/barge from the ear: {"phase": "cut", "id", "text", ...} stops her now; {"phase": "end", "id", "turn"}
    says how the utterance that cut her ended. The cut reads no voice print and changes no identity: the turn that
    follows is attributed by the normal path."""
    phase = str((body or {}).get("phase") or "cut")
    bid = str((body or {}).get("id") or "")
    now = time.time()
    if phase == "heard_over":
        # 12-15: words he said over her that opened no turn. Printed (2a), judged by the side-talk road (2b); never a cut, never a turn
        _ho_text = str(body.get("text") or "")
        if _backchannel_quiet(_ho_text, "heard_over", body.get("person_id")):
            return {"ok": True, "kept": False, "why": "backchannel"}
        _ho_frames = int(body.get("frames") or 0)
        _ho_strength = int(body.get("strength") or 0)
        _ho_filter = os.environ.get("CRISSA_EAR_HELD_ECHO_FILTER", "1").strip().lower() not in ("0", "off", "false", "no")
        if _ho_filter and _ho_frames == 1 and _ho_strength == 0 and len(_ho_text.split()) <= 1:
            # b30 12-19: a single 0.3 s frame that never opened an utterance and read 1 non-stop word is a click/typing scrap
            _log({"event": "heard_over_dropped", "why": "single_frame_one_word", "text": _ho_text[:80]})
            return {"ok": True, "kept": False, "why": "single_frame_one_word"}
        row = held_over.note(_ho_text, session_open=hear_session_open(),
                             office_active=bool(privacy_calls.on() and office_clean.active()), say_rows=_SAY.rows(),
                             match=own_voice.text_match, now=now, ear_says_echo=bool(body.get("echo")))
        if row:
            _log({"event": "heard_over", "text": row["text"][:120]})
            if asr_barge.STATE.other_turn("his words came after the cut"):   # b30 12-17 (14:24:10): his words, not a blip
                _log({"event": "barge_resume_dropped", "why": "words heard over", "text": row["text"][:80]})
            if held_over.eval_on():
                threading.Thread(target=_held_over_eval, args=(row["text"],), name="held-over-eval", daemon=True).start()
        return {"ok": True, "kept": bool(row)}
    if phase == "held_long":
        return _held_long(body, now)
    if phase == "mic_on":
        card_plan.note("mic_on", why=bid)          # b30 S1: his mic opened (report)
        _sentence_yield_onset(body, now)           # b30 12-19: the sentence yield reads the same notice (never cuts)
        return _mic_hold_onset(body, now)
    if phase == "end":
        card_plan.note("mic_end", why=bid)         # b30 S1: his mic closed (report)
        _sentence_yield_end(bid, bool(body.get("turn")), now)
        _held = asr_barge.STATE.same(bid) and asr_barge.STATE.cur.get("cut_why") == mic_hold.CUT_WHY
        got = asr_barge.STATE.ended(bid, turn=bool(body.get("turn")), why=str(body.get("why") or ""),
                                    cut_why=str(body.get("cut_why") or ""), now=now)
        _log({"event": "barge_end", "id": bid, "turn": bool(body.get("turn")), "why": body.get("why"), "next": got})
        if _held:
            _mic_hold_end(bid, bool(body.get("turn")), got, now)
        return {"ok": True, "next": got}
    if asr_barge.STATE.same(bid):
        return {"ok": True, "cut": True, "again": True}
    stall_end("he speaks", by="barge")    # 2026-11-29: his first word ends a stall in flight, cut or not (dark)
    ok, why = barge_scope()
    if ok and work_warning.STATE.warning_on_air() and not barge_match(str(body.get("text") or "")).get("hit"):
        # 2026-11-29: over her scripted warning his "stop it" / "pause it" is his ANSWER (work_warning hears the whole
        # turn); only her name cuts the warning line
        ok, why = False, "work_warning"
    if not ok:
        _log({"event": "barge_refused", "id": bid, "why": why, "text": str(body.get("text") or "")[:80]})
        return {"ok": True, "cut": False, "why": why}
    answering = bool(_dispatch_busy)
    abort_mouth("barge_asr")
    t_cut = time.time()
    asr_barge.STATE.cut(bid, partial=str(body.get("text") or ""), via="asr", answering=answering, now=t_cut,
                        cut_why=str(body.get("why") or ""))
    _barge_keep_session(t_cut)
    onset = body.get("onset_ts")
    if body.get("why") == "named":
        _name_taken(str(body.get("text") or ""), "barge_named", body.get("person_id"))     # b30 (dark)
    _log({"event": "barge_cut", "id": bid, "text": str(body.get("text") or "")[:120], "why": body.get("why"),
          "look_ms": body.get("look_ms"), "abort_ms": round((t_cut - now) * 1000.0, 1),
          "since_onset_s": round(t_cut - float(onset), 3) if onset else None, "answering": answering})
    return {"ok": True, "cut": True, "why": why}


def _mic_hold_onset(body: dict, now: float) -> dict:
    """Build 30 (mic_hold.py, EAR_BRIDGE_MIC_HOLD, default 1): the ear's first speech frame of a voice over her line. When
    the rules hold, her line is cut NOW (round 17's cut, before any word: abort_mouth and a cut record waiting for the
    ear's end report) and the ear is answered held, so the episode is the one that cut her."""
    bid = str(body.get("id") or "")
    _WD_LAST["bid"], _WD_LAST["onset"], _WD_LAST["at"] = bid, body.get("onset_ts"), now     # b30 12-22 wind_down: the voice's id
    try:
        onset = float(body.get("onset_ts")) if body.get("onset_ts") is not None else None
    except (TypeError, ValueError):
        onset = None
    snap = asr_barge.AIR.snapshot()
    ans = snap[-1] if snap else None
    try:
        warning = bool(work_warning.STATE.warning_on_air())
    except Exception:  # noqa: BLE001
        warning = False
    if mic_hold.report_only(body):
        # (b30 learned first) her echo level is not learned on this machine yet: what the hold WOULD do, logged, never done
        _we = body.get("would_echo")
        wgo, wwhy = mic_hold.HOLD.decide(echo=bool(body.get("echo") if _we is None else _we), session_open=hear_session_open(),
                                         scope=barge_scope(), answering=bool(_dispatch_busy), answer=ans, warning=warning,
                                         onset_ts=onset, now=now)
        if wwhy not in ("off", "not_speaking"):
            _log({"event": "mic_hold_would", "id": bid, "would_hold": bool(wgo), "why": wwhy, "db": body.get("db"),
                  "basis": body.get("basis"), "learned_lines": body.get("learned_lines"), "need_lines": body.get("need_lines"),
                  "report": mic_hold.report_why(body)})
        return {"ok": True, "held": False, "why": mic_hold.report_why(body)}
    go, why = mic_hold.HOLD.decide(echo=bool(body.get("echo")), session_open=hear_session_open(), scope=barge_scope(),
                                   answering=bool(_dispatch_busy), answer=ans, warning=warning, onset_ts=onset, now=now)
    if not go or not bid:
        if why not in ("off", "not_speaking"):
            _log({"event": "mic_hold_not", "id": bid, "why": why, "db": body.get("db"), "floor_db": body.get("floor_db"),
                  "basis": body.get("basis")})
        return {"ok": True, "held": False, "why": why}
    answering = bool(_dispatch_busy)
    paused = bool(mouth_pause.on() and answering and pause_mouth(mic_hold.CUT_WHY, bid))   # b30 12-18: the work goes on
    if not paused:
        abort_mouth(mic_hold.CUT_WHY)
    t_cut = time.time()
    asr_barge.STATE.cut(bid, partial="", via="mic", answering=answering, now=t_cut, cut_why=mic_hold.CUT_WHY)
    _barge_keep_session(t_cut)
    mic_hold.HOLD.start(bid, onset_ts=onset, at=t_cut, answer=ans, turn=continuation_yield.current_turn())
    _log({"event": "mic_hold", "id": bid, "t_cut": round(t_cut, 3), "onset_ts": round(onset, 3) if onset else None,
          "since_onset_s": round(t_cut - onset, 3) if onset else None,
          "since_sent_s": round(t_cut - float(body.get("sent_at") or t_cut), 3),
          "since_first_s": round((onset or t_cut) - float((ans or {}).get("first") or (onset or t_cut)), 2),
          "db": body.get("db"), "floor_db": body.get("floor_db"), "basis": body.get("basis"), "paused": paused})
    return {"ok": True, "held": True, "why": why}


def _mic_hold_end(bid: str, turn: bool, got: str, now: float) -> None:
    """The ear's end report for a held episode: no words = a blip (she goes on by round 17's resume; MAX_BLIPS of them
    within the window disarm the hold for a while); words = their turn is on the ring (_mic_hold_turn)."""
    if turn:
        _log({"event": "mic_hold_words", "id": bid, "next": got})
        return
    if mic_hold.HOLD.current(bid).get("why") == wind_down.CUT_WHY:
        _wd_outcome(no_words=True)                # b30 12-22: a wind-down hold that ended with no words
    disarmed = mic_hold.HOLD.blip(now)
    _log({"event": "mic_hold_blip", "id": bid, "next": got, "disarmed_s": mic_hold.DISARM_S if disarmed else None})


def _wd_unknown_voice(t: dict, text: str, route: tuple | None = None) -> bool:
    """The turn of a WIND-DOWN hold whose own-voice verdict (ear_facts.own, own_verdict.decide) is NOBODY, or UNMATCHED with a print
    under the ear's low dial, with no name / wake / stop word in the words. Only with EAR_BRIDGE_WIND_DOWN_UNKNOWN = resume."""
    try:
        if wind_down.unknown_mode() != "resume" or mic_hold.HOLD.current().get("why") != wind_down.CUT_WHY:
            return False
        own = own_verdict.read(t)
        if own is None:
            return False
        exempt = bool(barge_match(text).get("hit") or wake_match(text).get("hit") or stop_only(text))
        would, _why = own_verdict.decide(own, exempt=exempt)
        if would in ("refuse", "no_inherit"):
            _log({"event": "wind_down_unknown_voice", "class": own.get("class"), "sim_person": own.get("sim_person"),
                  "low_sim": own.get("low_sim"), "would": would, "mode": wind_down.unknown_mode(),
                  "route_act": route[0] if route else None, "route_why": route[1] if route else None})   # b30 B4: what the hold's road had answered
            return True
    except Exception:  # noqa: BLE001 - a failed check is today's road
        pass
    return False


def _mic_hold_turn(t: dict, text: str, now: float, gate: dict, sess_open: bool, owner: str | None, meta: dict) -> bool:
    """Build 30: the words of an utterance that held her line (mic_hold.route). True = taken here; False = today's road
    (her name, a stop word)."""
    st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
    spk = t.get("person_id") or st.get("person_id")
    try:
        s0 = float(t.get("speech_start_ts")) if t.get("speech_start_ts") is not None else None
    except (TypeError, ValueError):
        s0 = None
    try:
        _user = user_id_from_mode() if SESSION_NONE_FOLLOWS else None
    except Exception:  # noqa: BLE001
        _user = None
    rows = _SAY.rows()
    echo = bool(t.get("echo")) or held_over.is_echo(" ".join(text.split()), held_over.her_lines(rows, now),
                                                    own_voice.text_match, bool(t.get("echo")))
    if mic_hold.HOLD.current() and _backchannel_quiet(text, "mic_hold", spk):
        # b30 12-17/12-21: a backchannel over her resumes immediately once his interjection ends; no answer
        mic_hold.HOLD.settle("aside")
        _wait = 0.0 if speculate.inline_no_wait_on() else THREE_WORD_RESUME_S
        due = asr_barge.STATE.aside("mic hold: backchannel", wait_s=_wait)
        _log({"event": "mic_hold_turn", "act": "aside", "why": "backchannel", "text": text[:80], "pid": str(spk or ""),
              "resume_in_s": _wait if due else None})
        _wd_outcome(route="aside", action="backchannel", to_her=False)    # b30 12-22 (no text; once per episode)
        return True
    act, why = mic_hold.HOLD.route(
        text, s0=s0, speaker=(str(spk) if spk else None), follow_ok=session_follow_ok(owner, spk, text, _user),
        word_strength=_barge_turn_words(t, text), echo=echo,
        named=bool(barge_match(text).get("hit") or wake_match(text).get("hit")), stop=bool(stop_only(text)))
    if act != "pass" and _wd_unknown_voice(t, text, (act, why)):
        # b30 12-22: the one place the own-voice verdict acts, and only to UNDO a wind-down pause: her line resumes and the words
        # go the road a voice with no hold takes (noted as said over her line, another voice: no 'to her?' ask, never guidance)
        act, why = "aside", "another_voice"
        _wd_outcome(route="aside", action="unknown_voice", to_her=False, count=True)
    _log({"event": "mic_hold_turn", "act": act, "why": why, "text": text[:80], "pid": str(spk or "")})
    _wd_outcome(route=act, action=why, to_her={"pass": True, "join": True, "aside": False}.get(act))   # b30 12-22 (no text)
    if act == "pass":
        mic_hold.HOLD.settle("pass")              # b30 12-18 R1: the hold is settled here (it stayed 'held' and refused every later one)
        if mouth_pause.PAUSE.paused():
            abort_mouth(mic_hold.CUT_WHY)         # b30 12-18: her name or a stop: the paused line is today's cancel, now
        return False
    who = str(spk or "?")
    m = dict(meta or {}, text=text, kind="session", person_id=spk or (meta or {}).get("person_id"),
             stamp=t.get("stamp") or (meta or {}).get("stamp"), over_line_done=True, **_own_meta(t))
    mic_hold.HOLD.settle(act)
    if act == "join":
        # the continuation rule's own joining: his first part (the turn she was answering) + these words, one turn
        cur = mic_hold.HOLD.current()
        continuation_yield.start(text, cur.get("turn") or continuation_yield.current_turn(),
                                 dict(m, continuation_yield=True, inline_interrupt=True), now)
        joined, jm = continuation_yield.take()
        asr_barge.STATE.took("mic hold: the rest of his turn")
        heard_roll.note(who, text, "the rest of his turn: she stopped to take all of it")
        _log({"event": "mic_hold_join", "joined": joined[:160]})
        if joined:
            schedule_dispatch(joined, jm)
        return True
    if act == "aside":
        heard_roll.note(who, text, "said over her line: she goes on", lane="room")
        row = held_over.note(text, session_open=hear_session_open(),
                             office_active=bool(privacy_calls.on() and office_clean.active()), say_rows=rows,
                             match=own_voice.text_match, now=now, ear_says_echo=echo)
        if row and held_over.eval_on() and why not in ("another_voice", "unstamped_turn_known_voice"):
            threading.Thread(target=_held_over_eval, args=(row["text"],), name="held-over-eval", daemon=True).start()
        due = asr_barge.STATE.aside("mic hold: %s" % why, wait_s=THREE_WORD_RESUME_S)
        _log({"event": "barge_aside", "why": "mic hold: %s" % why, "resume_in_s": THREE_WORD_RESUME_S if due else None})
        return True
    threading.Thread(target=_three_word_run, args=(text, m), name="ear-bridge-mic-hold-judge", daemon=True).start()
    return True


def _ask_rule_log(got: dict) -> None:
    """b30 step B3 (EAR_BRIDGE_OVER_LINE_ASK_WORDS = report): the one row over_line.decide hands back when the word list changed
    the model's answer. Report only; a failure here changes nothing."""
    try:
        row = got.pop("ask_rule_row", None) if isinstance(got, dict) else None
        if row:
            _log(dict(row))
    except Exception:  # noqa: BLE001 - report only
        pass


def _asked_line_end(text: str, said: bool, token) -> None:
    """b31 K1 (asked_answered.py; EAR_BRIDGE_ASKED_ANSWERED = report | 1 | 0): a line of Crissa's left the air. How it ended (with a
    question to the listener or not) is kept with its time; every later line replaces it. A reading's own text is not a question
    to the listener (the go-on question after a reading is); a cut line (`said` False) is no question asked. Data only; 0 = nothing
    kept. Never raises: a kept fact never costs a line."""
    try:
        if asked_answered.mode() == "0":
            return
        reading = bool(held_act.reading_turn(token) or (_TURN_READING.get("token") == token and _TURN_READING.get("on")))
        if reading and str(text or "").strip() == GO_ON_ASK:
            reading = False
        asked_answered.KEPT.line_ended(text, said=bool(said), reading=reading, at=float(_SPOKE.get("end") or time.time()))
    except Exception:  # noqa: BLE001
        pass


def _asked_answered_turn(text: str, now: float) -> dict | None:
    """b31 K1: an in-session turn the listener's-word list is about to skip. The kept fact is asked: did Crissa's last line end
    with a question to the listener, inside the window (the bridge's own wait for an answer, QUESTION_SEC)? One `asked_answered`
    row says what WOULD be decided and why. Mode 1 inside the window: the fact is returned and the turn goes to the brain as the
    answer (no word of it is read here). report, 0, no question open, or any failure: None = the list's skip stands."""
    try:
        m = asked_answered.mode()
        if m == "0":
            return None
        fact = asked_answered.KEPT.fact(now, speaking=bool(_speaking), line_end=float(_SPOKE.get("end") or 0.0))
        window = asked_answered.window_s(QUESTION_SEC)
        would, why = asked_answered.decide(fact, window)
        act = "answer" if (m == "1" and would == "answer") else "skip"
        _log({"event": "asked_answered", "mode": m, "text": str(text)[:40], "would": would, "act": act, "why": why,
              "age_s": fact.get("age_s"), "window_s": window, "question": str(fact.get("question") or "")[:120]})
        if act == "answer":
            return {"question": str(fact.get("question") or ""), "age_s": fact.get("age_s")}
    except Exception as e:  # noqa: BLE001 - the list's skip stands
        try:
            _log({"event": "asked_answered_error", "error": type(e).__name__})
        except Exception:  # noqa: BLE001
            pass
    return None


def _asked_answered_note(meta: dict) -> str:
    """b31 K1: the note of a turn that answers Crissa's own question (mode 1 only; EAR_BRIDGE_ASKED_ANSWERED_NOTE=0 holds it back).
    It states the question and the seconds; the brain reads the turn's words and judges. "" in every other case."""
    try:
        f = meta.get("answers_question") if isinstance(meta, dict) else None
        if not f or asked_answered.mode() != "1" or not asked_answered.note_on():
            return ""
        n = asked_answered.note(f)
        if n:
            _log({"event": "asked_answered_note", "chars": len(n), "age_s": f.get("age_s")})
        return n
    except Exception:  # noqa: BLE001 - a note never costs a turn
        return ""


_WHO_SEEN: dict = {"ts": 0.0, "n": None, "names": ()}     # b31 K1: the last short presence read for the WHO facts
WHO_ROOM_KEEP_S = 2.0
WHO_ROOM_WAIT_S = 0.35


def _who_room(now: float) -> dict:
    """b31 K1: the room as the presence service has it, for the WHO facts: {"ts", "n" (faces in view; None = no camera or not
    read), "names" (people it is certain of, and the named faces)}. ONE short read, kept WHO_ROOM_KEEP_S; asked only when a
    pickup over a line is judged. A slot label or an uncertain row names nobody."""
    if now - float(_WHO_SEEN.get("ts") or 0.0) <= WHO_ROOM_KEEP_S:
        return dict(_WHO_SEEN)
    pres = _get(PRESENCE, timeout=0.3) or {}
    face = pres.get("face") if isinstance(pres.get("face"), dict) else {}
    names = []
    for p in pres.get("people") or []:
        if isinstance(p, dict) and p.get("certain") and str(p.get("id_status") or "") != "unknown":
            names.append(str(p.get("name") or p.get("display") or ""))
    for f in face.get("faces") or []:
        if isinstance(f, dict) and f.get("name"):
            names.append(str(f.get("name")))
    _WHO_SEEN.update(ts=now, n=face.get("n_faces"), names=tuple(x for x in names if x))
    return dict(_WHO_SEEN)


class _Who:
    """b31 K1 (who_addressed.py; EAR_BRIDGE_OVER_LINE_WHO = report | 1 | 0): the evidence about WHO one judged pickup was said to.
    Built from what the bridge holds: its own reader of Crissa's name in the words, the turn being answered and its speaker, the
    ear's stamp on this pickup, the session clock, and the room (one short presence read, fetched on its own thread from the
    start). Mode 1 waits for the room (WHO_ROOM_WAIT_S at most) and adds the WHO sentences to the facts line the judge is told;
    report reads it only when the row is written, AFTER the judge, so the judge's road is as fast as before; 0 = nothing.
    The print stays a fact, never a gate. Never raises: a failure is today's road."""

    def __init__(self, user: str, meta: dict, where=None) -> None:
        self.user, self.meta, self.mode, self.room, self.th, self._f, self.told = str(user or ""), meta or {}, "0", {}, None, None, False
        self.where, self.echo, self.echo_told = where if isinstance(where, dict) else {}, "0", False
        try:
            self.echo = echo_line.mode()               # b31 M3: Crissa's own sound coming back (the line on the air is `where`)
        except Exception:  # noqa: BLE001
            self.echo = "0"
        try:
            self.mode = who_addressed.mode()
            if self.mode != "0":
                self.th = threading.Thread(target=self._read, name="ear-bridge-who-room", daemon=True)
                self.th.start()
        except Exception:  # noqa: BLE001
            self.mode = "0"

    def _read(self) -> None:
        try:
            self.room = _who_room(time.time())
        except Exception:  # noqa: BLE001 - no room read: nothing is said about the room
            self.room = {}

    def facts(self) -> dict:
        if self._f is not None:
            return self._f
        if self.th is not None:
            self.th.join(WHO_ROOM_WAIT_S)
        now = time.time()
        room = dict(self.room or {})
        turn = continuation_yield.current_turn()
        try:
            uid = str(user_id_from_mode() or "").strip().lower()
        except Exception:  # noqa: BLE001
            uid = ""
        partner = str(turn.get("pid") or uid or "").strip().lower()
        # names as the identity store and Setup hold them; a bare id such as "user" names nobody (after_end.user_name)
        p_names = [after_end.user_name(partner)] if partner else []
        if partner and partner == uid:
            _dn = str(id_gate.display_name(partner) or "").strip()
            if _dn and _dn.lower() not in ("the user", "someone", partner):     # display_name's own fallbacks are not names
                p_names.append(_dn)
        try:
            from . import reading_keep
            name_role = reading_keep.name_role
        except Exception:  # noqa: BLE001 - not read
            name_role = None
        try:
            role = name_role(self.user) if name_role else None
        except Exception:  # noqa: BLE001 - not read
            role = None
        others = []
        for n in room.get("names") or ():
            try:
                if name_role and name_role(str(n)):      # Crissa's own name is never "another person"
                    continue
            except Exception:  # noqa: BLE001
                pass
            others.append(after_end.user_name(str(n)) or "")
        stamped = self.meta.get("person_id") if self.meta.get("own_class") == "HIS" else None   # only the ear's own stamp
        ts = float(room.get("ts") or 0.0)
        until = float(globals().get("_session_until_pub") or 0.0)
        self._f = who_addressed.collect(
            self.user, name_role=role, partner_names=p_names, other_names=others, voice_person=stamped, partner=partner or None,
            session_open=(until > now) if until else None,
            since_turn_s=(now - float(turn["at"])) if turn.get("at") else None,
            n_people=room.get("n"), people_age_s=(now - ts) if ts else None)
        return self._f

    def kw(self, kw: dict) -> dict:
        """The keywords for over_line.decide: in mode 1, and only where the facts line is told, that line with the WHO sentences
        (+ the room principle) and, with EAR_BRIDGE_OVER_LINE_ECHO = 1, the sentences about Crissa's own sound coming back."""
        out = kw
        try:
            if self.mode == "1" and isinstance(out, dict) and "facts" in out:
                self.told = True
                out = dict(out, facts=who_addressed.line(str(out.get("facts") or ""), self.facts(), room=True))
        except Exception:  # noqa: BLE001 - today's road
            self.told, out = False, kw
        try:
            if self.echo == "1" and isinstance(out, dict) and "facts" in out:
                told = echo_line.line(str(out.get("facts") or ""), self.user, self.where)
                self.echo_told = told != " ".join(str(out.get("facts") or "").split())
                out = dict(out, facts=told)
        except Exception:  # noqa: BLE001 - today's road
            self.echo_told = False
        return out

    def row(self, fr: dict) -> dict:
        """The judge row's extra fields: `who` (the facts) and the line (`would_who_line` in report, `who_line` in mode 1);
        `would_echo_line` (report) or `echo_line` + `echo_told` (mode 1)."""
        out: dict = {}
        try:
            if self.mode != "0":
                f = self.facts()
                ln = who_addressed.line(str((fr or {}).get("facts_line") or ""), f, room=True)
                out.update({"who": f, "who_line": ln, "who_told": bool(self.told)} if self.mode == "1" else {"who": f, "would_who_line": ln})
        except Exception as e:  # noqa: BLE001
            out = {"who_error": type(e).__name__}
        try:
            if self.echo != "0":
                base = str((fr or {}).get("facts_line") or "")
                if self.mode == "1" and out.get("who_line") is not None:
                    base = str(out["who_line"])
                ln = echo_line.line(base, self.user, self.where)
                out.update({"echo_line": ln, "echo_told": bool(self.echo_told)} if self.echo == "1" else {"would_echo_line": ln})
        except Exception as e:  # noqa: BLE001
            out["echo_error"] = type(e).__name__
        return out


def _judge_facts_row(own, where=None) -> dict:
    """b30 step B1 (judge_facts.py): the facts of one 'to me?' ask, for the judge's log row: {"facts": dict, "facts_line": str}.
    Read from what the bridge already holds (the ear's own-voice verdict as the turn carried it, the slow stop's hold, the
    facing fact and faces of the presence read, a reading, her place in the line): no brain call, no wait, no new read of the
    network. Nothing here is told to a model or gates anything. EAR_BRIDGE_JUDGE_FACTS=0: {} (rows as before). A failure is
    swallowed: {"facts_error": <exception type>}; the judge runs as it did."""
    if not judge_facts.on():
        return {}
    try:
        now = time.time()
        hold = mic_hold.HOLD.current()
        paused = bool(hold) and hold.get("why") == wind_down.CUT_WHY
        ts = _WD_FACING.get("ts")
        nts = _WD_FACING.get("n_ts")
        reading = bool(held_act.reading_turn(_cancel_token)
                       or (_TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on")))
        f = judge_facts.collect(
            own, wind_down_paused=paused, wd_db=_WD_LAST.get("db"), facing=_WD_FACING.get("ok"),
            facing_age_s=(now - float(ts)) if ts is not None else None,
            n_faces=_WD_FACING.get("n_faces") if (nts is not None and now - float(nts) <= 5.0) else None,
            reading=reading, position=where)
        return {"facts": f, "facts_line": judge_facts.line(f)}
    except Exception as e:  # noqa: BLE001 - a log fact never costs a judge
        return {"facts_error": type(e).__name__}


def _over_line_facts_args(fr: dict) -> tuple[dict, dict]:
    """b30 step B2 (EAR_BRIDGE_OVER_LINE_FACTS = report | 1 | 0): (the keywords for over_line.decide, the extra fields of the judge's
    row) from the row _judge_facts_row built. 1 = the judge is told the facts line (only when the collector ran: a failed or
    switched-off collector is today's road); report = today's road + `would_line` on the row (nothing computed twice, no
    brain call); 0 = nothing. Never raises."""
    try:
        m = over_line.facts_mode()
        if "facts_line" not in fr or not isinstance(fr.get("facts"), dict):
            return {}, {}
        if m == "1":
            return {"facts": str(fr["facts_line"]), "own_class": fr["facts"].get("class")}, {}
        if m == "report":
            return {}, {"would_line": str(fr["facts_line"])}
    except Exception:  # noqa: BLE001 - today's road
        pass
    return {}, {}


def _own_judged(got: dict, user: str, fr: dict) -> bool:
    """b30 step B2: the judge answered OWN (mode 1): one `judge_own_line` row {text, facts}, True = no room-talk row for these words.
    On the person's own matched voice (over_line.decide: own_vs_his) one `judge_own_vs_his` row instead and False: it is plain
    IGNORE. Never raises."""
    try:
        if got.get("own"):
            _log({"event": "judge_own_line", "text": user[:100], "facts": fr.get("facts")})
            return True
        if got.get("own_vs_his"):
            _log({"event": "judge_own_vs_his", "text": user[:100], "facts": fr.get("facts")})
    except Exception:  # noqa: BLE001
        pass
    return False


def _own_meta(t) -> dict:
    """b30 step B1: the ear's own-voice verdict of this turn, as meta keys a judge row reads (own_class / own_sim as the session
    meta carries them, and the whole verdict for the facts). {} when the turn has none or EAR_OWN_VERDICT=0. Never raises."""
    try:
        o = own_verdict.read(t) if own_verdict.mode() != "0" else None
        return {"own_class": o.get("class"), "own_sim": o.get("sim_person"), "own_verdict": dict(o)} if o else {}
    except Exception:  # noqa: BLE001
        return {}


def _own_to_judge_hook(t: dict, text: str, bt: bool, base: dict | None) -> str:
    """b30 step B4 (EAR_BRIDGE_OWN_TO_JUDGE = 1, with EAR_OWN_VERDICT = 1): a turn the own-voice verdict would have refused is
    handed to the over-line judge instead, with its facts (the verdict rides the meta). A turn that cut or held the line
    settles a hold still in flight and takes the three-word road; any other turn takes the over-line road. Each runs on its
    own thread: the poll loop never waits for the judge. Returns the road's name. The words are never dropped here."""
    m = dict(base or {})
    m.update(_own_meta(t))
    m.update(kind="session", person_id=t.get("person_id"), stamp=t.get("stamp"), text=text, over_line_done=True)
    if bt:
        try:
            if mic_hold.holds_now():
                mic_hold.HOLD.settle("judge")
        except Exception:  # noqa: BLE001 - a hold that cannot be settled here ends by its own clock
            pass
        threading.Thread(target=_three_word_run, args=(text, m), name="ear-bridge-own-judge-three", daemon=True).start()
        return "three_word"
    threading.Thread(target=_over_line_run, args=(text, m), name="ear-bridge-own-judge", daemon=True).start()
    return "over_line"


# a look (the ear's heard-over notice) opens no utterance, so it has no print: the facts say so (class NO_PRINT)
_LOOK_OWN = {"class": "NO_PRINT", "why": "look_no_utterance"}


def _where_now() -> dict | None:
    try:
        return cancels.position(_SAY.rows())
    except Exception:  # noqa: BLE001
        return None


def _meta_own(meta) -> dict | None:
    """The ear's own-voice verdict a judge's meta carries (key own_verdict), or None."""
    o = meta.get("own_verdict") if isinstance(meta, dict) else None
    return o if isinstance(o, dict) else None


def _held_over_ask(msgs: list) -> str | None:
    """The held road's OWN short ask of her model (not over_line: that answers 'should this cut her line?'): one word, no
    tools, a few tokens, a short timeout; no answer = None (UNSURE)."""
    gw = _gateway("crissa")
    payload = {"model": gw["model"], "messages": msgs, "max_tokens": held_over.ASK_MAX_TOKENS, "temperature": 0.0}
    if not _public_host(gw["url"]):
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    shape_payload(payload, gw["url"])
    try:
        return _stream_chat_text(gw["url"], payload, key=gw["key"], timeout=held_over.ASK_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001 - UNSURE
        _log({"event": "heard_over_ask_error", "error": str(e)[:160]})
        return None


def _held_over_verdict(text: str) -> str:
    rows = _SAY.rows()
    lines = [str(r.get("text") or "") for r in rows if str(r.get("text") or "").strip()][-2:]
    return held_over.parse_ask(_held_over_ask(held_over.ask_messages(text, lines)))


def _held_over_eval(text: str) -> None:
    """2b: the held road's own question to her model: were these words a reply to what she was saying (TO), talk elsewhere
    (NOT), or UNSURE. NOT = a quiet note in the log, nothing more. UNSURE = shown as heard, nothing more. TO = she does not
    stop and no turn opens: the words are put in front of the user text of her next turn, in his voice; if her reply has
    ended and he says nothing more within ALONE_S they go alone as his turn."""
    try:
        v = _held_over_verdict(text)
    except Exception as e:  # noqa: BLE001 - never worse than not judged
        _log({"event": "heard_over_eval_error", "error": str(e)[:120]})
        return
    held_over.judge(text, v)
    _log({"event": "heard_over_" + {"TO": "to_her", "NOT": "not_to_her"}.get(v, "unsure"), "text": text[:80],
          **_judge_facts_row(_LOOK_OWN, _where_now())})
    if v != "TO":
        return
    if held_act.on():
        # build 30 (held_act.py, his 12-16 'doesnt the sentence get through for her to me eval?'): over a reading she takes
        # his words at her next sentence end; otherwise they ride her next turn or go alone once she is done, never dropped
        go, why = _held_act_wanted(text)
        if go:
            _held_act_run(text)
        else:
            _held_over_wait_alone(text, why)
        return
    end = time.time() + 30.0
    while time.time() < end and (_speaking or _speak_proc is not None or _dispatch_busy):
        time.sleep(0.4)                         # her line / reply goes on; the next piece carries his words (given once)
        if not held_over.followup_pending(text):
            return
    time.sleep(held_over.ALONE_S)
    line = held_over.take_alone(text)
    if line and hear_session_open() and not (_speaking or _dispatch_busy):
        schedule_dispatch(line, {"over_line_done": True, "held_over": True})


def _her_line_busy() -> bool:
    return bool(_speaking or _speak_proc is not None or _dispatch_busy)


def _held_over_wait_alone(text: str, why: str = "") -> None:
    """(held_act on) Words judged TO her that are not acted on at a sentence end: they ride her next turn (held_over.prefix_user)
    or, once her reply has ended and he has said nothing more for ALONE_S, go alone as his turn. Never given up while she is
    still speaking (the 30 s cap dropped 'That's good.' over an 83 s reading piece, 12-16 16:02); WAIT_MAX_S bounds the wait."""
    end = time.time() + held_act.WAIT_MAX_S
    while time.time() < end:
        if not held_over.followup_pending(text):
            return                                  # a turn of hers took them (prefix_user), or the session ended
        if _her_line_busy():
            time.sleep(0.4)
            continue
        time.sleep(held_over.ALONE_S)
        if _her_line_busy() or not held_over.followup_pending(text):
            continue
        if not hear_session_open():
            _log({"event": "heard_over_dropped", "why": "session_closed", "text": text[:80]})
            return
        line = held_over.take_alone(text)
        if line:
            if why == "instant_road" and len(line.split()) <= 1 and stop_only(line):
                _log({"event": "heard_over_dropped", "why": "stale_stop_word", "text": line[:80]})
                return
            _log({"event": "heard_over_alone", "text": line[:80], "why": why})
            schedule_dispatch(line, {"over_line_done": True, "held_over": True})
        return
    _log({"event": "heard_over_dropped", "why": "wait_max", "text": text[:80]})


def _held_act_wanted(text: str) -> tuple[bool, str]:
    """Is this TO verdict acted on at her next sentence end? Only over a READING (a long answer read piece by piece, an ask to
    read, a go-on) in an open session; her name and a stop word stay on the ear's instant road."""
    if not held_act.on():
        return False, "off"
    if not _her_line_busy():
        return False, "not_speaking"
    if not held_act.reading_now(_cancel_token):
        return False, "not_reading"
    try:
        if stop_only(text) or barge_match(text).get("hit") or wake_match(text).get("hit"):
            return False, "instant_road"
    except Exception:  # noqa: BLE001 - unknown: not this road
        return False, "instant_road"
    if not hear_session_open():
        return False, "no_session"
    if _reading_keeps(text, "heard_over"):
        return False, "reading_kept"           # b30 reading_keep: a remark rides her next turn or goes once she is done
    return True, "reading"


def _held_act_gates() -> list:
    out = []
    for p in own_voice_gate_paths():
        try:
            g = json.loads(Path(p).read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            continue
        if isinstance(g, dict):
            out.append(g)
    return out


def _held_act_run(text: str) -> None:
    """His words over the reading, judged TO her: she stops at the next sentence end (held_act.plan, from the line's start on
    the air and the reading's pace; MAX_WAIT_S at most), and his words go to her as his turn with a note (held_act.turn_note):
    an acknowledgement is answered in a few words and the reading goes on by itself; anything else is answered, then she offers
    to go on. One act at a time: words judged while one waits are taken by it."""
    if not held_act.claim():
        _log({"event": "heard_over_act_joined", "text": text[:80]})
        return
    try:
        _held_act_wait_and_go(text)
    finally:
        held_act.release()


def _held_act_wait_and_go(text: str) -> None:
    token = _cancel_token
    t0 = time.time()
    rows = _SAY.rows()
    line = held_act.line_on_air(rows, _held_act_gates())
    proc0 = _speak_proc
    cps = held_act.pace(rows, since=t0 - 600.0, now=t0)
    if line:
        p = held_act.plan(line["text"], line["air_at"], t0, cps)
    else:
        p = {"at": t0, "upto": None, "why": "between_pieces"}
    _log({"event": "heard_over_act_wait", "text": text[:80], "why": p["why"], "wait_s": round(p["at"] - t0, 2),
          "cps": round(cps, 1), "air": bool(line and line.get("air")), "upto": p.get("upto"),
          "line_chars": len(line["text"]) if line else 0})
    edge = False
    while time.time() < p["at"]:
        if _cancel_token != token:
            # something else stopped her first (her name, a stop word, a turn): the words stay his, for her next turn
            _log({"event": "heard_over_act_overtaken", "text": text[:80]})
            _held_over_wait_alone(text, "overtaken")
            return
        if not held_over.followup_pending(text):
            return
        if proc0 is not None and _speak_proc is not proc0:
            edge = True                              # the piece ended by itself: a sentence end
            break
        time.sleep(0.05)
    if _cancel_token != token:
        _held_over_wait_alone(text, "overtaken")
        return
    texts = held_over.take_fresh()
    if not texts:
        return
    if line and p.get("upto") is not None and not edge and _speak_proc is proc0:
        held_act.stopped_at(line["text"], int(p["upto"]))
    then = held_act.resume_meta()
    cut = _her_line_busy()
    if cut:
        abort_mouth("heard_over_act")
    joined = " ".join(" ".join(texts).split())
    k = held_act.kind(joined)
    meta = {"over_line_done": True, "held_over": True, "held_act": k, "text": joined}
    if k == "ack" and cut and then:
        meta["held_act_then"] = then
    _log({"event": "heard_over_act", "text": joined[:120], "kind": k, "why": "piece_edge" if edge else p["why"],
          "cut": cut, "waited_s": round(time.time() - t0, 2), "goes_on": bool(meta.get("held_act_then"))})
    schedule_dispatch(joined, meta)


def _held_long(body: dict, now: float) -> dict:
    """2c (EAR_BRIDGE_HELD_PAUSE, default 0): the ear says talk over her has lasted PAUSE_MIN_S. Her line is paused by the
    existing cut-and-resume road (a cut that gives her no turn) and goes on by itself after the quiet dial or the longest
    pause. The words so far are judged by the side-talk road: to her = she stays stopped (a turn as today's rules make it);
    not to her = she may ask once, politely, for it to be turned down. Her own voice is dropped first (text match against her
    recent lines; it cannot catch her echo when the ear's look misread it past the match). NOT PROVEN LIVE."""
    ok, why = barge_scope()
    rows = _SAY.rows()
    key = rows[-1].get("start") if rows else None
    text = " ".join(str(body.get("text") or "").split())
    if text and held_over.is_echo(text, held_over.her_lines(rows, now), own_voice.text_match, bool(body.get("echo"))):
        return {"ok": True, "paused": False, "why": "her own voice"}
    if not ok or not held_over.pause_plan(float(body.get("held_s") or 0), int(body.get("words") or 0),
                                          session_open=hear_session_open(),
                                          office_active=bool(privacy_calls.on() and office_clean.active()),
                                          line_key=key, state=_HELD_PAUSE):
        return {"ok": True, "paused": False}
    bid = "held:%s" % str(body.get("id") or key)
    abort_mouth("held_over_pause")
    asr_barge.STATE.cut(bid, partial="", via="held", answering=bool(_dispatch_busy), now=time.time(), cut_why="held_long")
    _barge_keep_session(time.time())
    due = asr_barge.STATE.aside("talk not to her", wait_s=held_over.resume_wait(0.0))
    _log({"event": "held_over_pause", "id": bid, "resume_in_s": held_over.PAUSE_QUIET_S if due else None})
    threading.Thread(target=_held_pause_verdict, args=(text, int(body.get("words") or 0)), name="held-pause-verdict",
                     daemon=True).start()
    return {"ok": True, "paused": True}


def _held_pause_verdict(text: str, words: int) -> None:
    try:
        v = _held_over_verdict(text) if text else "UNSURE"
    except Exception:  # noqa: BLE001
        v = "UNSURE"
    _fr = _judge_facts_row(_LOOK_OWN, _where_now())
    if _fr:                                        # b30 B1: a row for the facts only; EAR_BRIDGE_JUDGE_FACTS=0 writes none
        _log({"event": "heard_over_pause_verdict", "text": (text or "")[:80], "verdict": v, "words": words, **_fr})
    if v == "TO":
        asr_barge.STATE.took("held talk was to her")      # she stays stopped: his words are a turn as today's rules make it
        return
    if v == "NOT" and held_over.ask_plan(False, True, words, held_over.PAUSE_STATE):
        speak_blocking(held_over.ASK_LINE, skip_quiet=False)    # waits for the room's quiet; then she goes on from the sentence's top


_HELD_PAUSE: dict = {}


def _barge_aside(bt: bool, why: str, text: str = "") -> None:
    """The turn that cut her gave her no turn (asr_barge RESUME): she goes on by herself after RESUME_S. Round 18
    (words only): when its words only stop or hold her ("Hold on.", "Wait.") she stays stopped whoever said them - the
    interrupt words cut with no voice check, and going on over "hold on" would undo it ("go on" resumes)."""
    if not bt:
        return
    if HOLD_SETTLE_ON_ASIDE:
        _hold_refused()              # b30 12-23 R8: a held episode's turn that ended without a route settles the hold
    if text and asr_barge.words_only_on() and stop_only(text):
        asr_barge.STATE.took("stop (%s)" % why)
        _log({"event": "barge_stop", "text": text[:60], "why": why})
        return
    due = asr_barge.STATE.aside(why)
    _log({"event": "barge_aside", "why": why, "resume_in_s": asr_barge.RESUME_S if due else None,
          "state": asr_barge.STATE.snapshot().get("state")})


# b30 12-23 (review finding 8, R8): kill switch EAR_BRIDGE_HOLD_SETTLE_ON_ASIDE=0 (default 1) = today (no settle from _barge_aside).
HOLD_SETTLE_ON_ASIDE = os.environ.get("EAR_BRIDGE_HOLD_SETTLE_ON_ASIDE", "1").strip().lower() not in ("0", "false", "no", "off")


def _hold_refused() -> None:
    """b30 12-22 evening: the own-voice gate dropped the turn of a held episode (wind-down OR first-frame hold) before
    _mic_hold_turn. Without this the hold stayed 'held' until HELD_MAX_S, no outcome row was written and nothing counted toward a
    disarm. Now: one blip (state 'blip', counted toward the hold's disarm), and for a wind-down hold the outcome row
    (action refused_nobody) counted toward the wind-down disarm. Her line's resume is _barge_aside's, just before. Never raises."""
    try:
        if not mic_hold.holds_now():             # the hold's own 'still counts' rule (the age limit)
            return
        cur = mic_hold.HOLD.current()
        was_wd = cur.get("why") == wind_down.CUT_WHY
        disarmed = mic_hold.HOLD.blip(time.time())
        _log({"event": "mic_hold_blip", "id": cur.get("id"), "next": "refused_nobody",
              "disarmed_s": mic_hold.DISARM_S if disarmed else None})
        if was_wd:
            _wd_outcome(route="refused", action="refused_nobody", to_her=False, count=True)
    except Exception:  # noqa: BLE001
        pass


def _barge_turn_words(t: dict, text: str) -> int:
    """The ear's word rule (crissa_ear.barge.judge_words: words only, no voice print) on a whole turn, against what she
    was saying while it was spoken: 0 = hers or a listener's word, 1-2 = someone's. 2 when the rule is not here."""
    try:
        from crissa_ear.barge import judge_words
    except Exception:  # noqa: BLE001 - a bridge without the ear beside it: any words are someone's
        return 2
    try:
        s1 = float(t.get("speech_end_ts") or t.get("ts") or time.time())
        s0 = float(t.get("speech_start_ts") or (s1 - float(t.get("duration_s") or 2.0)))
        gates = own_voice_gate_paths()       # (not the phrase the round-13 test anchors on: that one is the main loop's)
        _SAY.sync_gates(gates)
        got = judge_words(text, _SAY.spoken_during(s0, s1))
        if got.get("name_by_sentence") or got.get("by") == "sentence":   # b30 CRISSA_NAME_BY_SENTENCE (the ear's rule)
            _nbs_row(text, "ear_judge:" + str(got.get("name_by_sentence") or got.get("why")),
                     "on" if got.get("by") == "sentence" else "report")
        return int(got.get("strength", 2))
    except Exception:  # noqa: BLE001
        return 2


_NBS_SEEN: dict = {}


def _nbs_row(text: str, would: str, mode: str) -> None:
    """One name_by_sentence row per heard text (the whole-turn judge runs more than once on one turn)."""
    key = (str(text)[:120], would)
    now = time.time()
    for k in [k for k, at in _NBS_SEEN.items() if now - at > 30]:
        _NBS_SEEN.pop(k, None)
    if key in _NBS_SEEN:
        return
    _NBS_SEEN[key] = now
    _log({"event": "name_by_sentence", "would": would, "where": "turn_words", "mode": mode, "text": str(text)[:120]})


def _barge_turn_cut(t: dict, text: str, now: float) -> bool:
    """A whole turn with someone's words over her line that the ear's looks did not cut (the look lane missed it, or an
    older ear): it cuts her now, before anything else is decided, as a look would have - no over-line ask. Its words are
    judged as a look's are (a whole utterance is its own confirmation, so one word of someone's is enough); what is hers
    goes on to the old path. True when it cut."""
    ok, why = barge_scope()
    words_only = asr_barge.words_only_on()
    if not ok and why == "not_speaking" and words_only and _dispatch_busy and text and not setup_running():
        # round 18: between her pieces (or while a tool works) she is still answering: an interrupt word said there
        # stops the rest of the answer, as one said over a line does (before, it was queued and answered after it)
        s1 = float(t.get("speech_end_ts") or t.get("ts") or now)
        ok = asr_barge.AIR.verdict(float(t.get("speech_start_ts") or s1), now)[0]
    # round 18 (words only): an interrupt word or her name (2); anything else over her answer is side talk, never a cut
    if not ok or not text or _barge_turn_words(t, text) < (2 if words_only else 1):
        return False
    answering = bool(_dispatch_busy)
    abort_mouth("barge_turn")
    key = "turn:" + turn_key(t)
    try:
        from crissa_ear.barge import judge_words as _jw
        _cw = str(_jw(text, _SAY.spoken_during(float(t.get("speech_start_ts") or now), now)).get("why") or "")
    except Exception:  # noqa: BLE001
        _cw = ""
    asr_barge.STATE.cut(key, partial=text, via="turn", answering=answering, now=time.time(), cut_why=_cw)
    asr_barge.STATE.is_turn({"barge_id": key})
    _barge_keep_session(time.time())
    _log({"event": "barge_cut", "id": key, "text": text[:120], "via": "turn", "answering": answering,
          "since_heard_s": round(time.time() - now, 3)})
    return True


def _own_exempt(t: dict, text: str) -> bool:
    """b30 12-22 (own_verdict.py): is this turn's text her name, a wake word or a stop / interrupt word? Those are cut by WORDS
    (the look lane, _barge_turn_cut), whatever the voice: the verdict never reduces them. The same word rule _barge_turn_words
    asks (judge_words, strength 2), without its log row. A word check that fails is not an exemption."""
    if barge_match(text).get("hit") or wake_match(text).get("hit") or stop_only(text):
        return True
    try:
        from crissa_ear.barge import judge_words
        s1 = float(t.get("speech_end_ts") or t.get("ts") or time.time())
        s0 = float(t.get("speech_start_ts") or (s1 - float(t.get("duration_s") or 2.0)))
        gates = own_voice_gate_paths()       # (not the phrase the round-13 test anchors on: that one is the main loop's)
        _SAY.sync_gates(gates)
        return int(judge_words(text, _SAY.spoken_during(s0, s1)).get("strength", 0)) >= 2
    except Exception:  # noqa: BLE001
        return False


def _played_voice_words(t: dict, text: str) -> bool:
    """build 31 (EAR_PRINT_IS_FACT report | 1 | 0, place "played_voice"; the 12-23 review's finding 5). A turn the ear's voice
    print stamped as the PLAYED voice is dropped while a line is on the air, whatever its words: the name or "stop" said
    inside a chunk that is mostly the played voice is lost with it. True (only at 1) = the turn holds the name, or a stop or
    hold word, that the line being said does NOT hold (own_voice.stops_her, the name pattern of the session rule): the words
    decide, as they do for every other voice, and the turn is not dropped here. report: today's drop + one
    `print_fact_would` row. A turn with no such word, or one the print did not stamp, is today's road. Never raises."""
    try:
        m = own_verdict.print_fact_mode()
        st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
        if m == "0" or not (st.get("source") == "tts_echo_veto" or st.get("tts_veto")):
            return False
        s1 = float(t.get("speech_end_ts") or t.get("ts") or time.time())
        s0 = float(t.get("speech_start_ts") or (s1 - float(t.get("duration_s") or 2.0)))
        gates = own_voice_gate_paths()       # (not the phrase the round-13 test anchors on: that one is the main loop's)
        _SAY.sync_gates(gates)
        spoken = _SAY.spoken_during(s0, s1) or ""
        named = bool(_HER_NAME.search(text or "")) and not _HER_NAME.search(spoken)
        stops = bool(own_voice.stops_her(text, spoken))
        if not (named or stops):
            return False                     # no such word, or the line being said holds it: the played voice coming back
        why = "named" if named else "stop"
        sim = (st.get("tts_veto") or {}).get("tts_fp_sim") if isinstance(st.get("tts_veto"), dict) else None
        if own_verdict.print_fact_on("played_voice"):
            t["print_fact_words"] = True     # the own-voice rule for a played-voice stamp stands down for this turn too
            _log({"event": "mouth_drop_pass", "why": "name_or_stop_word", "text": text[:80], "tts_sim": sim, "word_why": why})
            return True
        if m == "report":
            _log({"event": "print_fact_would", "place": "played_voice", "did": "mouth_drop", "would": "the words decide",
                  "text": text[:80], "tts_sim": sim, "word_why": why})
    except Exception as e:  # noqa: BLE001 - today's drop, and it is said
        try:
            _log({"event": "print_fact_error", "place": "played_voice", "error": "%s: %s" % (type(e).__name__, str(e)[:140])})
        except Exception:  # noqa: BLE001
            pass
    return False


def _side_talk_turn(t: dict, text: str, now: float, gate: dict | None = None, sess_open: bool = False) -> bool:
    """Round 18 (asr_barge SIDE TALK): words without an interrupt word or her name, said while she answers a turn, are
    side talk - not a cut, not a turn, not queued, not put to the over-line ask - and go to the Wall's log as room speech
    (one heard-roll row, lane "room") and nowhere else. Setup's lines and a pending confirm or countdown keep today's
    path (an answer she asked for). True when the turn was side talk (the caller drops it)."""
    if not text or not asr_barge.side_talk_on() or setup_running():
        return False
    try:
        if pending_phase() in ("await_confirm", "countdown"):
            return False
    except Exception:  # noqa: BLE001
        pass
    if _barge_turn_words(t, text) >= 2:
        return False              # an interrupt word or her name is never side talk (heard late, it takes today's path)
    try:
        s1 = float(t.get("speech_end_ts") or t.get("ts") or now)
        s0 = float(t.get("speech_start_ts") or (s1 - float(t.get("duration_s") or 0.0)))
    except (TypeError, ValueError):
        s0 = now
    side, why = asr_barge.AIR.verdict(s0, now)
    if not side:
        if why in ("his_turn_going_on", "answering_her_end"):
            _log({"event": "side_talk_not", "why": why, "text": text[:80]})
        return False
    # .101 round 28 (the User 15:0x: "Could you put that on the screen?" over her reading was dropped as side talk; "She
    # was supposed to get the ambiguous ones for eval herself as she is not busy during broadcasts ... She should be able
    # to stop it herself"): while her line plays, words with no name or interrupt word go to her model (over_line.py:
    # PAUSE / STOP / CONTINUE / IGNORE) instead of the room's log. Kill EAR_BRIDGE_SIDE_TALK_ASK=0.
    if (os.environ.get("EAR_BRIDGE_SIDE_TALK_ASK", "1").strip().lower() not in ("0", "false", "off", "no")
            and over_line.mode() == "model" and (_speaking or _speak_proc is not None)):
        _log({"event": "side_talk_to_her", "text": text[:80], "why": why, "since_start_s": round(now - s0, 2)})
        return False
    st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
    who = str(t.get("person_id") or st.get("person_id") or "?")
    try:
        if gate is not None and keep_user_ok(who, user_id_from_mode(), text, bool(gate.get("paused")), bool(sess_open)):
            _keep_queue(text, {"person_id": t.get("person_id") or st.get("person_id"), "stamp": t.get("stamp"), "text": text})
            return True
    except Exception as _ke:  # noqa: BLE001 - never worse than today's drop
        _log({"event": "side_talk_keep_error", "error": str(_ke)[:120]})
    heard_roll.note(who, text, "side talk", lane="room", now=s0)
    _log({"event": "side_talk", "text": text[:80], "pid": who, "why": why, "since_start_s": round(now - s0, 2)})
    return True


def _work_warning_turn(t: dict, text: str, now: float, gate: dict, sess_open: bool, owner: str | None,
                       meta: dict) -> bool:
    """2026-11-29 (work_warning.py, EAR_BRIDGE_WORK_WARNING=1): a whole turn heard while a turn of hers is in flight.
    While her warning is up, it is his answer (her name keeps today's cut). Else, in the WORKING case only (a tool round
    running after her lead-in was spoken, nothing of hers on the air), his words are held and she warns that answering
    pauses the work. True = the turn is taken here (the caller drops it); False = today's path, untouched."""
    st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
    try:
        s0 = float(t.get("speech_start_ts")) if t.get("speech_start_ts") is not None else None
    except (TypeError, ValueError):
        s0 = None
    named = bool(barge_match(text).get("hit") or wake_match(text).get("hit"))
    _plm = priority_line.mode()                   # b30 12-23: report (default) | 1 | 0
    if named and _plm != "1":
        if _plm == "report":
            _priority_row(text, s0, named=True)   # report: today's cut, one row for the evidence
        return False                              # her name: today's cut (it ends a warning with the turn)
    if not (gate.get("crissa_hears") or sess_open):
        return False
    spk = t.get("person_id") or st.get("person_id")
    try:
        _user = user_id_from_mode() if SESSION_NONE_FOLLOWS else None
    except Exception:  # noqa: BLE001
        _user = None
    if not session_follow_ok(owner, spk, text, _user):
        return False                              # another voice in the room: never his answer, never held
    if _plm == "1":
        return _priority_line_turn(t, text, s0, named, spk, meta)
    if work_warning.STATE.listening():
        return work_warning.STATE.hear(text, s0=s0, log=_log)
    if stop_only(text) or work_warning.listener_word(text):
        return False
    if asr_barge.words_only_on() and _barge_turn_words(t, text) >= 2:
        return False                              # one of her cut words: today's cut
    ok, why = work_warning.STATE.working(token=_cancel_token, busy=bool(_dispatch_busy),
                                         speaking=bool(_speaking or _speak_proc is not None), s0=s0,
                                         line_end=float(_SPOKE.get("end") or 0.0))
    if _plm == "report":
        _priority_row(text, s0, named=False, ok_why=(ok, why))
        if ok:
            _speech_wins_report(text, spk)        # b30 12-23: report only: the row job 4 would write under Speech
    if not ok:
        if why not in ("no turn", "not busy", "no tool round"):
            _log({"event": "work_warning_not", "why": why, "text": text[:80]})
        return False
    if not work_warning.STATE.fire():
        return False
    heard_roll.note(str(spk or "?"), text, "held: she asks first whether to pause her work")
    threading.Thread(target=_work_warning_run, args=(text, dict(meta, text=text), str(spk or "?")),
                     name="work-warning", daemon=True).start()
    return True


def _priority_held(text: str, named: bool) -> tuple[str, str]:
    """(held, residual): what of his is held: 'request' | 'name only' | 'none'. The fact is the wake matcher's own residual."""
    resid = str(barge_match(text).get("residual") or "").strip() if named else ""
    if named:
        return ("request" if resid else "name only"), resid
    return ("request" if str(text or "").strip() else "none"), resid


def _priority_row(text: str, s0, *, named: bool, ok_why=None, prio: str | None = None) -> tuple[bool, str]:
    """b30 12-23: the `priority_line` row for one candidate turn (report and 1); returns working()'s answer."""
    if ok_why is None:
        ok_why = work_warning.STATE.working(token=_cancel_token, busy=bool(_dispatch_busy),
                                            speaking=bool(_speaking or _speak_proc is not None), s0=s0,
                                            line_end=float(_SPOKE.get("end") or 0.0))
    ok, why = ok_why
    held, _resid = _priority_held(text, named)
    try:
        doc = bool(job_hold.active())
    except Exception:  # noqa: BLE001
        doc = False
    _log(priority_line.row(desk=work_warning.STATE, text=text, s0=s0, prio=(prio or priority_line.priority()),
                           pl_mode=priority_line.mode(), why=why, held=held, doc_job=doc))
    return ok, why


def _priority_line_turn(t: dict, text: str, s0, named: bool, spk, meta: dict) -> bool:
    """b30 12-23 (EAR_BRIDGE_PRIORITY_LINE=1): one turn heard while a turn of hers is in flight. Speech: no line, today's road.
    Tasks, WORKING case: his words are HELD; a request waits silently, a bare name gets the queue line at once; later remarks
    are added in order. A stop word or the name again is today's cut (False). True = taken here."""
    W = work_warning.STATE
    H = priority_line.HELD
    held, resid = _priority_held(text, named)
    if named and resid and _name_residual_stops(resid):
        return False                              # "Crissa, stop" / a closing: today's cut
    if W.listening() or H.taking():
        if named or stop_only(text):
            return False                          # the name again, or a stop word: today's cut
        if work_warning.listener_word(text):
            return True                           # "mm": heard, not a request, not added
        if W.listening():
            return W.hear(text, s0=s0, log=_log)
        if H.add(text):
            _log({"event": "priority_line_heard", "what": "queued", "text": text[:80]})
        heard_roll.note(str(spk or "?"), text, "held: the work goes on; answered after")
        return True
    if not named:
        if stop_only(text) or work_warning.listener_word(text):
            return False
        if asr_barge.words_only_on() and _barge_turn_words(t, text) >= 2:
            return False                          # one of her cut words: today's cut
    prio = priority_line.priority()
    ok, why = _priority_row(text, s0, named=named, prio=prio)
    if not ok:
        if why not in ("no turn", "not busy", "no tool round"):
            _log({"event": "work_warning_not", "why": why, "text": text[:80]})
        return False
    if prio != "tasks":
        return _speech_wins_turn(text, named, spk, meta)   # Speech: job 4 (switch EAR_BRIDGE_SPEECH_WINS_WORK); else today's road
    keep = text
    if named and resid and barge_match(text).get("via") == "barge":
        keep = speculate.carry_end_mark(text, "Hey Crissa, " + resid)
    H.begin(W.token, "" if held == "name only" else keep, dict(meta, text=keep))
    heard_roll.note(str(spk or "?"), text, "held: the work goes on; answered after")
    threading.Thread(target=_priority_line_run, args=("queue" if held == "name only" else "request", dict(meta, text=text),
                                                      str(spk or "?")), name="priority-line", daemon=True).start()
    return True


def _speech_wins_spawn(fn, *args) -> None:
    threading.Thread(target=fn, args=args, name="speech-wins-work", daemon=True).start()


def _speech_wins_facts() -> tuple[str, int, bool]:
    """(fact, rounds, ask): the showing step's fact, the rounds so far, and whether words-over-work's verdict is asked first."""
    W = work_warning.STATE
    f = speech_wins_work.fact(W.round_names(), W.fill_written_now())
    return f, int(W.rounds), bool(not f and mouth_pause.words_over_work() == "1")


def _speech_wins_report(text: str, spk) -> None:
    """Report only (EAR_BRIDGE_PRIORITY_LINE=report): the row job 4 would write for these words under Priority speech."""
    if speech_wins_work.mode() == "0" or priority_line.priority() == "tasks":
        return
    f, rounds, ask = _speech_wins_facts()
    # the foreman 12-23: a report NEVER asks the brain (a row, not a brain call during a turn): the row says the verdict would be asked first
    _log(speech_wins_work.row(mode_="report", would_=(speech_wins_work.ASK_FIRST if ask else speech_wins_work.would(f)), fact_=f,
                              rounds=rounds, text=text))


def _speech_wins_turn(text: str, named: bool, spk, meta: dict) -> bool:
    """b30 12-23 (job 4): the WORKING case under Priority speech, Priority line mode 1. True = taken here; False = today's road.
    A name is today's cut (False). Showing step (a fact): job 1's road with LINE_NEARLY, at once. Else the verdict first when
    words-over-work is 1, else the cut + the words dispatched. Report: the row only."""
    swm = speech_wins_work.mode()
    if swm == "0" or named:
        return False
    W = work_warning.STATE
    f, rounds, ask = _speech_wins_facts()
    if swm == "report":                           # a report never asks the brain: the row says the verdict would be asked first
        _log(speech_wins_work.row(mode_="report", would_=(speech_wins_work.ASK_FIRST if ask else speech_wins_work.would(f)), fact_=f,
                                  rounds=rounds, text=text))
        return False
    m = dict(meta, text=text)
    if f:
        _log(speech_wins_work.row(mode_="1", would_=speech_wins_work.would(f), fact_=f, rounds=rounds, text=text))
        priority_line.HELD.begin(W.token, text, m)
        heard_roll.note(str(spk or "?"), text, "held: nearly done; answered after")
        _speech_wins_spawn(_priority_line_run, "nearly", dict(m), str(spk or "?"))
        return True
    _speech_wins_spawn(_speech_wins_act, text, m, str(spk or "?"), ask, rounds, _cancel_token)
    return True


def _speech_wins_act(text: str, meta: dict, who: str, ask: bool, rounds: int, token: int) -> None:
    """The cut (job 3 marks the work on the to-do) and his words dispatched at once; a NOT verdict keeps the work instead."""
    v = ""
    if ask:
        try:
            v = _held_over_verdict(text)
        except Exception:  # noqa: BLE001 - not judged = cut
            v = "UNSURE"
    _log(speech_wins_work.row(mode_="1", would_=speech_wins_work.would("", v), fact_="", rounds=rounds, text=text))
    if v == "NOT":
        heard_roll.note(who, text, "said over her work: not to her; the work goes on", lane="room")
        return
    if _cancel_token == token:
        abort_mouth("speech_wins_work")           # job 3's row marks the work unfinished, before the token moves
    heard_roll.note(who, text, "said over her work: she stopped to answer")
    schedule_dispatch(text, dict(meta, speech_wins_work=True))


def _priority_line_run(case: str, meta: dict, who: str) -> None:
    W = work_warning.STATE
    voice = W.voice

    def _speak(line: str) -> None:
        _LINE_KIND.kind = tool_work.WARNING
        try:
            speak_blocking(line, voice=voice)       # the same road and line kind as the old warning
        finally:
            _LINE_KIND.kind = None

    def _resend(joined: str, m: dict) -> None:
        heard_roll.note(who, joined, "his reply asked for attention now: she stopped the work to answer")
        schedule_dispatch(joined, m)

    priority_line.run(W, case, speak=_speak, lift=tool_work.lift, redown=tool_work.redown,
                      token_now=lambda: _cancel_token, log=_log,
                      ask=_need_now_ask, cut=_priority_line_cut, resend=_resend)


def _need_now_ask(msgs: list) -> str | None:
    """Job 2: the verdict's ask goes by the held-over road (its token and time limits). Never while anything is on the air."""
    if _speaking or _speak_proc is not None:
        return None                                  # UNSURE: no ask over a line on the air
    return _held_over_ask(msgs)


def _priority_line_cut() -> None:
    """Job 2: his reply asks for attention now: the work is cut (job 3's row marks it on the to-do, once)."""
    abort_mouth("priority_line_yes")


def _work_warning_run(held: str, meta: dict, who: str) -> None:
    W = work_warning.STATE
    voice = W.voice

    def _speak(line: str) -> None:
        _LINE_KIND.kind = tool_work.WARNING
        try:
            speak_blocking(line, voice=voice)       # waits for his quiet; her own words to her ear (the say log)
        finally:
            _LINE_KIND.kind = None

    def _carry(asked: str) -> None:
        if todo_carry.carry_on():
            todo_carry.CARRY.paused(asked, W.lead)
            _log({"event": "work_warning_carry", "asked": str(asked)[:80]})

    def _resend() -> None:
        heard_roll.note(who, held, "she paused her work to answer this")
        schedule_dispatch(held, dict(meta, work_warning_yes=True))

    def _dropped() -> None:
        heard_roll.note(who, held, "not sent: she kept working")
        _log({"event": "work_warning_dropped", "held": held[:120]})

    W.run(held, speak=_speak, lift=tool_work.lift, redown=tool_work.redown,
          cancel=lambda: abort_mouth("work_warning_yes"), resend=_resend, carry=_carry, dropped=_dropped,
          token_now=lambda: _cancel_token, log=_log)


def _continuation_yield_turn(t: dict, text: str, now: float, gate: dict, sess_open: bool, owner: str | None,
                              meta: dict) -> bool:
    """Build 30 (EAR_BRIDGE_CONTINUATION_YIELD, default 1; continuation_yield.py): his words, within a few seconds of the first
    sound of her answer and from the speaker who owns that turn, are the REST OF HIS TURN: she stops at the end of the piece she
    is on (at most 1.5 s), and one turn (his first part + this) is asked. Never the over-line ask. True = taken here."""
    if not continuation_yield.on() or setup_running() or not text:
        return False
    if not (sess_open or gate.get("crissa_hears")):
        return False                              # outside her conversation these words are not his turn's rest
    try:
        if pending_phase() in ("await_confirm", "countdown"):
            return False                          # an answer she asked for
    except Exception:  # noqa: BLE001
        pass
    st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
    spk = t.get("person_id") or st.get("person_id")
    try:
        s1 = float(t.get("speech_end_ts") or t.get("ts") or now)
        s0 = float(t.get("speech_start_ts") or (s1 - float(t.get("duration_s") or 0.0)))
    except (TypeError, ValueError):
        s0 = now
    snap = asr_barge.AIR.snapshot()
    named = bool(barge_match(text).get("hit") or wake_match(text).get("hit"))
    try:
        _user = user_id_from_mode() if SESSION_NONE_FOLLOWS else None
    except Exception:  # noqa: BLE001
        _user = None
    rows = _SAY.rows()
    echo = bool(t.get("echo")) or held_over.is_echo(" ".join(text.split()), held_over.her_lines(rows, now),
                                                    own_voice.text_match, bool(t.get("echo")))
    go, why = continuation_yield.decide(
        text, s0=s0, answer=(snap[-1] if snap else None), turn=continuation_yield.current_turn(),
        speaker=(str(spk) if spk else None), follow_ok=session_follow_ok(owner, spk, text, _user),
        word_strength=_barge_turn_words(t, text), echo=echo, named=named, stop=bool(stop_only(text)),
        busy=bool(_dispatch_busy), now=now)
    if not go:
        if why not in ("off", "no_open_answer", "before_her_sound", "after_window", "her_name", "stop_word"):
            _log({"event": "continuation_not", "why": why, "text": text[:80]})
        return False
    m = dict(meta or {}, text=text, kind="session", person_id=t.get("person_id") or (meta or {}).get("person_id"),
             stamp=t.get("stamp") or (meta or {}).get("stamp"), over_line_done=True, continuation_yield=True)
    if not continuation_yield.start(text, continuation_yield.current_turn(), m, now):
        _log({"event": "continuation_more", "text": text[:80]})
        return True                                # the cut is already on its way; the words are added to the one turn
    _log({"event": "continuation_yield", "text": text[:80], "why": why, "since_first_s": round(
        s0 - float((snap[-1] or {}).get("first") or s0), 2), "pid": str(spk or "")})
    heard_roll.note(str(spk or "?"), text, "the rest of his turn: she stops to take all of it")
    threading.Thread(target=_continuation_yield_run, name="continuation-yield", daemon=True).start()
    return True


def _continuation_yield_run() -> None:
    """The cut at the piece's edge (never later than PIECE_MAX_S), then the one joined turn is asked. The cancel record is the
    usual one (abort_mouth -> cancels.record), so the turn carries what she had said and where she stopped."""
    edge = continuation_yield.wait_piece_edge(lambda: _speak_proc, _speak_proc)
    abort_mouth("continuation_yield")
    joined, m = continuation_yield.take()
    _log({"event": "continuation_cut", "edge": edge, "joined": joined[:160]})
    if joined:
        schedule_dispatch(joined, m)


def _barge_tick(now: float) -> None:
    """A cut that gave her no turn: she goes on by herself once RESUME_S has passed and nobody is talking (asr_barge)."""
    if _mouth_pause_tick(now):                # b30 12-18: a paused line waits for its verdict; no "Go on." turn
        return
    snap = asr_barge.STATE.cur
    st = snap.get("state")
    if st not in ("resume", "cut", "heard"):
        return
    busy = bool(_dispatch_busy or _speaking or _speak_proc is not None)
    if not busy and st == "resume" and now >= float(snap.get("resume_at") or 0.0):
        busy = ear_still_hearing()
    got = asr_barge.STATE.due(now, busy)
    if got == "resume":
        meta = asr_barge.STATE.resume_meta()
        _log({"event": "barge_resume", "why": asr_barge.STATE.snapshot().get("why"), "pid": (meta or {}).get("person_id"),
              "level": (meta or {}).get("resume_level")})
        if meta:
            schedule_dispatch(asr_barge.RESUME_TEXT, meta)
    elif got:
        _log({"event": "barge_" + got, **asr_barge.STATE.snapshot()})


THREE_WORD_RESUME_S = float(os.environ.get("EAR_BRIDGE_THREE_WORD_RESUME_S", "3") or 3)


def _three_word_run(user: str, meta: dict) -> None:
    """.101 round 28 (the User 2026-10-17: "build the three word barge rights on .101. Pause only to resume when quiet if
    was not to her. Just politely pausing ... resumes without permission on quiet 3s"): three words of someone's over her
    line stopped her (the ear, why "three_words"); her model says whether they were to her (over_line.decide):
      IGNORE    not to her: she goes on by herself after THREE_WORD_RESUME_S of quiet, no word from her
      CONTINUE  to her, not urgent: she goes on after the quiet, and his words are answered after her line
      STOP      to her, a request: done now (her line stays stopped)
      PAUSE     a hold: she stays paused; "go on" resumes"""
    global _pending
    who = str(meta.get("person_id") or "?")
    where = cancels.position(_SAY.rows())
    _fr = _judge_facts_row(_meta_own(meta), where)
    _kw, _extra = _over_line_facts_args(_fr)
    _who = _Who(user, meta, where)                       # b31 K1: who the words were said to (report: the row only)
    got = over_line.decide(user, where, _over_line_ask, request=str(cancels._REQ.get("text") or ""),
                           stop_only=stop_only, **_who.kw(_kw))
    _ask_rule_log(got)
    act = got.get("action") or "IGNORE"
    _log({"event": "three_word_barge", "user": user[:100], "action": act, "by": got.get("by"),
          "spoken_chars": where.get("spoken_chars"), **_fr, **_extra, **_who.row(_fr)})
    _own = _own_judged(got, user, _fr)
    _wd_outcome(route="judge", action=str(act), to_her=wind_down.to_her_from_judge(act))
    if act == "PAUSE":
        asr_barge.STATE.took("paused (three words: a hold)")
        heard_roll.note(who, user, "said over her line: she paused")
        return
    if act == "STOP":
        asr_barge.STATE.took("turn (three words: to her)")
        heard_roll.note(who, user, "said over her line: she stopped to do it")
        if not got.get("closing"):                 # fault (kk): her name + a closing stops her, nothing asked
            schedule_dispatch(user, dict(meta, over_line_done=True, inline_interrupt=True))
        else:
            _sheet_down_on_stop(user, meta)        # 12-05 13:58 gap: her reading's page comes down after the stop
        return
    if act == "CONTINUE":
        with _dispatch_lock:
            _pending = coalesce_followup(_pending, user, dict(meta, over_line_done=True), vocative=False)
        heard_roll.note(who, user, "said over her line: answered after it")
    elif not _own:                                 # b30 B2: her own speech coming back is no room talk
        heard_roll.note(who, user, "side talk", lane="room")
    due = asr_barge.STATE.aside("three words, %s" % act.lower(), wait_s=THREE_WORD_RESUME_S)
    _log({"event": "barge_aside", "why": "three words, %s" % act.lower(),
          "resume_in_s": THREE_WORD_RESUME_S if due else None, "state": asr_barge.STATE.snapshot().get("state")})


def _barge_keep_session(now: float) -> None:
    """The person who cut her is mid-sentence: the session stays open for their turn (the ear's engaged hangover, and
    the session follow-up that answers it), from now, as after any line of hers."""
    globals()["_session_extend_until"] = max(float(globals().get("_session_extend_until") or 0.0),
                                             now + idle_sec(bool(globals().get("_comms_hold"))))
    _set_hear_session(True)


# THIS MACHINE ONLY (round 46, the local review of kit crissa-063a2813, 2026-10-23): the bridge's port took a POST from
# any page in the buyer's browser - a form post could stop her (/v1/abort, /v1/barge), pause or hold the session, and a
# page that rebinds its name to 127.0.0.1 could read /health. Every handler runs the shared loopback guard first
# (guard.py, a byte-equal copy of lib/crissa_guard.py); the ear, the player and house-mode send none of the headers it
# refuses. The bridge ships only in the kit: on by default. Kill: CRISSA_LOOPBACK_GUARD=0.
from . import guard as _guard

# The biggest body the bridge reads is a barge cut's JSON, whose only long field is the words heard so far; nothing it
# handles is longer than SPEAK_CHARS characters (its longest line), at most 4 bytes each in UTF-8. A Content-Length
# over that, negative or not a number is refused 400 unread. Dial: EAR_BRIDGE_BODY_MAX (bytes; 0 = no size cap).
try:
    BODY_MAX = int(os.environ.get("EAR_BRIDGE_BODY_MAX", str(SPEAK_CHARS * 4)) or 0)
except ValueError:
    BODY_MAX = SPEAK_CHARS * 4


class _AbortHandler(BaseHTTPRequestHandler):
    """Loopback abort for house-mode. Same process as abort_mouth globals."""

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        return

    def _body(self) -> bytes | None:
        """The request body, or None after a 400 for a bad Content-Length (round 46)."""
        n = _guard.body_length(self.headers, BODY_MAX if BODY_MAX > 0 else None)
        if n is None:
            self.close_connection = True
            self._send(400, {"ok": False, "error": "bad Content-Length"})
            return None
        return self.rfile.read(n) if n > 0 else b""

    def _send(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if not _guard.check(self):
            return
        path = self.path.split("?")[0]
        if path == "/v1/visitor":
            # build 26 (guest_traps): the "Visitor recorded" picture, served only while it is up, by its one-time key
            from urllib.parse import parse_qs as _pqs, urlparse as _pup
            page = guest_traps.FLASH.page((_pqs(_pup(self.path).query).get("k") or [""])[0])
            if page is None:
                self._send(404, {"ok": False, "error": "not found"})
                return
            raw = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == "/v1/heard_over":
            # 12-15: the Wall's log reads his words over her that took no turn (quiet note rows; none in Office with a document open)
            quiet = bool(privacy_calls.on() and office_clean.active())
            self._send(200, {"ok": True, "rows": [] if quiet else held_over.log_rows()})
            return
        if path == "/v1/export_proof":
            self._send(200, export_proof_view())
            return
        if path == "/v1/turn" and typed_turn.on():
            ph_ = typed_turn.TURN.phase
            self._send(200, {"ok": True, "phase": ph_, "note": typed_turn.HUNT_NOTE if ph_ == "hunting" else ""})
            return
        if path == "/health":
            open_ = hear_session_open()
            _ms = _mid_swap_info()
            self._send(
                200,
                {
                    "ok": True,
                    "speaking": bool(_speaking),
                    "session_open": open_,
                    "paused": not open_,
                    "dispatch_busy": bool(_dispatch_busy),
                    "brain_switching": bool(_ms),
                    "brain_switch_phase": (_ms or {}).get("phase", ""),
                    "jobs_active": _active_jobs_count(),
                    "comms_hold": bool(globals().get("_comms_hold")),
                    # HELD mm:ss on both glasses counts this down (epoch s)
                    "comms_hold_until": (
                        float(globals().get("_session_until_pub") or 0.0)
                        if globals().get("_comms_hold") else 0.0
                    ),
                    "comms_hold_sec": COMMS_HOLD_SEC,
                    "speak_quiet_sec": speculate.gap(SPEAK_QUIET_SEC),     # round 17: the kit's gap (speculate.py)
                    "flush_fast_sec": FLUSH_FAST,
                    "speculate": speculate.snapshot(),
                    # the Connect seam: is an agent connected, and does its stream carry tool events
                    "agent_connected": connect.connected(),
                    "tool_events_seen": _TOOL_EVENTS["seen"],
                    "callouts": ("on" if (callouts.armed() and _TOOL_EVENTS["seen"]) else
                                 ("waiting for tool events" if callouts.armed() else "off")),
                    # round 17: one of her conversation lines is on the air and the ear's first word may cut it
                    "barge": bool(barge_scope()[0]),
                    # (b30 M6) which optional web tools are set up (addresses never said): Setup's This computer line
                    "web": {"search": bool(own_tools.search_url()), "deep": bool(own_tools.deep_url())},
                },
            )
            return
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not _guard.check(self):
            return
        path = self.path.split("?")[0]
        if path == "/v1/abort":
            try:
                abort_mouth("house-mode")
            except Exception:
                pass
            self._send(200, {"ok": True})
            return
        if path == "/v1/barge":
            raw = self._body()
            if raw is None:
                return
            try:
                body = json.loads(raw or b"{}")
            except Exception:
                body = {}
            try:
                self._send(200, barge_from_ear(body if isinstance(body, dict) else {}))
            except Exception as e:  # noqa: BLE001 - the old path stands
                self._send(200, {"ok": False, "cut": False, "why": "error: %s" % str(e)[:80]})
            return
        if path == "/v1/export_proof":
            raw = self._body()
            if raw is None:
                return
            try:
                body = json.loads(raw or b"{}")
            except Exception:
                body = {}
            code, out = export_proof_give(body if isinstance(body, dict) else {}, origin=self.headers.get("Origin") or "",
                                          content_type=self.headers.get("Content-Type") or "")
            body = None
            self._send(code, out)
            return
        if path == "/v1/turn" and typed_turn.on():
            raw = self._body()
            if raw is None:
                return
            try:
                body = json.loads(raw or b"{}")
            except Exception:
                body = {}
            body = body if isinstance(body, dict) else {}
            code, out = typed_turn_start(str(body.get("text") or ""), str(body.get("by") or "typed"),
                                         speak=body.get("speak") is not False)
            self._send(code, out)
            return
        if path == "/v1/session/pause":
            # Wall LISTENING chip / CP. Does NOT touch the mic — Voice off is
            # a different switch for a different job (private conversation).
            # The loop consumes this within POLL so drop_session() stays the
            # single place a session closes.
            globals()["_session_open_req"] = False
            globals()["_session_pause_req"] = True
            self._send(200, {"ok": True, "paused": True})
            return
        if path == "/v1/session/open":
            # Wall PAUSED chip. Same as a bare vocative: session_open, desk
            # look, no extra words, no "Here." Mic stays wherever the CP left it.
            globals()["_session_pause_req"] = False
            globals()["_session_open_req"] = True
            self._send(200, {"ok": True, "paused": False})
            return
        if path == "/v1/session/hold":
            # Comms hold. Stops only the idle expiry. Does NOT touch the mic.
            # The loop consumes this within POLL. Arming with no session is
            # ignored there; drop_session clears the flag.
            raw = self._body()
            if raw is None:
                return
            try:
                body = json.loads(raw or b"{}")
            except Exception:
                body = {}
            if not isinstance(body, dict) or "on" not in body:
                self._send(400, {"ok": False, "error": "on required"})
                return
            on = body.get("on")
            if not isinstance(on, bool):
                self._send(400, {"ok": False, "error": "on must be bool"})
                return
            globals()["_session_hold_req"] = on
            self._send(200, {"ok": True, "comms_hold": on})
            return
        self._send(404, {"ok": False, "error": "not found"})


def _team_idle() -> bool:
    """A team job's line may be said: a session is open, she is not speaking or answering, he is not talking."""
    return (hear_session_open() and not _speaking and _speak_proc is None and not _speak_lock.locked()
            and not _dispatch_busy and not user_speaking_now())


def start_abort_listener(port: int | None = None) -> bool:
    """Daemon thread. Bind failure must not take the ear down."""
    p = ABORT_PORT if port is None else int(port)
    try:
        srv = ThreadingHTTPServer((ABORT_HOST, p), _AbortHandler)
    except OSError as e:
        _log({"event": "abort_listen_fail", "port": p, "error": str(e)[:80]})
        return False
    t = threading.Thread(target=srv.serve_forever, name="ear-bridge-abort", daemon=True)
    t.start()
    _log({"event": "abort_listen", "port": p, "host": ABORT_HOST})
    return True


def _memory_append(kind: str, text: str, **meta: object) -> None:
    """Best-effort short-term day log (scripts/house_memory.py when the pack ships it; absent = none)."""
    if not HOUSE_MEMORY.is_file():
        return
    if privacy_calls.on() and office_clean.skip_memory():     # part Q2: nothing of an Office span enters the day log
        return
    try:
        subprocess.run(
            [
                "python3",
                str(HOUSE_MEMORY),
                "append",
                "--kind",
                kind,
                "--text",
                (text or "")[:500],
                "--source",
                "ear-bridge",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except Exception:
        pass


def _today_memory_bullets() -> str:
    if not HOUSE_MEMORY.is_file():
        return ""
    try:
        r = subprocess.run(
            ["python3", str(HOUSE_MEMORY), "today"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return (r.stdout or "").strip()[:800]
    except Exception:
        return ""


def _cosy_up() -> bool:
    if not COSY_HEALTH:
        return True          # no voice health named: house-speak picks the voice and falls back by itself
    try:
        with urllib.request.urlopen(COSY_HEALTH, timeout=1.5) as r:
            if r.status != 200:
                return False
            body = json.loads(r.read().decode() or "{}")
            return bool(body.get("ok", True))
    except Exception:
        return False


def type_reply(text: str, *, title: str = "crissa") -> bool:
    """Voice-Only typed mouth — 20pt chalk on face-shell (TTS fallback)."""
    t = (text or "").strip()
    if not t or not FACE_CHALK:
        return False
    try:
        req = urllib.request.Request(
            FACE_CHALK,
            data=json.dumps(
                {
                    "kind": "chalk",
                    "typed": True,
                    "role": "reply",
                    "title": title,
                    "text": t[:4000],
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            ok = 200 <= r.status < 300
        _log({"event": "type_reply", "ok": ok, "chars": len(t), "title": title})
        return ok
    except Exception as e:
        _log({"event": "type_reply_error", "error": str(e)[:160]})
        return False


def _wait_mic_quiet(token: int):
    """b30 (EAR_BRIDGE_START_ON_MIC_QUIET): wait until the ear's live mic stamp says he has been quiet for
    speculate.mic_quiet_s() (or inline_mic_quiet_s() on an inline interrupt wrap-in), at most speculate.mic_cap_s().
    Returns 'quiet' | 'cap' | 'off' | 'no_ear', or None when the turn was cancelled meanwhile. One log row per wait
    (`mic_quiet_wait`) when it waited or the cap opened."""
    if not speculate.mic_quiet_on():
        return "off"
    need = speculate.inline_mic_quiet_s() if speculate.inline_active() else speculate.mic_quiet_s()
    cap = speculate.mic_cap_s()
    t0 = time.time()
    why, seen = "quiet", False
    while True:
        if _cancel_token != token:
            return None
        st = speculate.ear_status()
        if st is None or "voice_at" not in st:
            why = "no_ear"
            break
        if not speculate.mic_busy(st, need):
            break
        seen = True
        if time.time() - t0 >= cap:
            why = "cap"
            break
        time.sleep(0.05)
    waited = time.time() - t0
    if seen or why != "quiet":
        _log({"event": "mic_quiet_wait", "waited_ms": int(waited * 1000), "why_open": why, "need_s": round(need, 3)})
    return why


# BARE-METAL MIC IN USE FLAG (build 30, 12-19; lib/mic_in_use.py).
def _mic_flag_mod():
    try:
        from . import mic_in_use as M
        return M
    except ImportError:
        pass
    try:
        from crissa_ear import mic_in_use as M
        return M
    except ImportError:
        pass
    try:
        lib = str(Path(__file__).resolve().parents[3] / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import mic_in_use as M
        return M
    except Exception:  # noqa: BLE001
        return None


def _mic_flag_read():
    M = _mic_flag_mod()
    return M.read_state() if M is not None else None


def _mic_yield_rc() -> int:
    M = _mic_flag_mod()
    return int(M.YIELD_RC) if M is not None else 75


def mic_yield_mode() -> str:
    """EAR_BRIDGE_MIC_YIELD_MODE = 'inline' (default: hold the next piece unheard while the mic is in use; if his
    words are only an interjection / backchannel or no words came, continue immediately with zero cancel; if he adds
    new context, a question or a request, cancel queued pieces into cut_rework and wrap his context into an immediate
    inline amended reply with no new-request pause) | 'cancel' (immediate cancel on bare-metal mic busy) | 'hold'
    (swallow and wait in sentence_yield for 'Got it. I was going to say,')."""
    v = str(os.environ.get("EAR_BRIDGE_MIC_YIELD_MODE", "inline")).strip().lower()
    if v in ("cancel", "abort", "interrupt"):
        return "cancel"
    if v in ("hold", "wait", "yield"):
        return "hold"
    return "inline"


def _mic_in_use_cancel(text: str, token: int, *, why: str = "mic_in_use_cancel") -> None:
    """Treat a bare-metal mic-in-use hold as a clean interrupt of her unsent broadcast:
    collect the unsent text into cut_rework's to-do, record & show the cancelled message, and cancel the reply."""
    is_reading = bool(held_act.reading_turn(token) or (_TURN_READING.get("token") == token and _TURN_READING.get("on")))
    sentence_yield.GATE.mark_unsaid(text)
    req_text = str(cancels._REQ.get("text") or "")
    try:
        if cut_rework.collect_unsent(text, request=req_text, why=why, reading=is_reading):
            _log({"event": "cut_todo", "act": "unsent", "why": why, "chars": len(text), "mode": cut_rework.mode()})
    except Exception:  # noqa: BLE001
        pass
    try:
        _rec = cancels.record(why, _SAY.rows())
        if _rec:
            cut_rework.on_cut(_rec, why, reading=is_reading, unsent=text)
            _log({"event": "cancel", "why": why, "summary": _rec.get("summary"),
                  "last_sentence": _rec.get("last_sentence"), "spoken_chars": _rec.get("spoken_chars")})
            heard_roll.note("crissa", _rec.get("summary") or "Held back while you spoke", "cancelled", kind="cancel")
        else:
            heard_roll.note("crissa", "Held back while you spoke", "cancelled", kind="cancel")
        her_words.cut(_rec, why)
    except Exception as _ce:  # noqa: BLE001
        _log({"event": "cancel_record_error", "error": str(_ce)[:160]})
    _log({"event": "mic_in_use_cancel", "why": why, "unsent_chars": len(text)})
    abort_mouth(why)


def _collect_remaining_unsents(text: str, pos: int, *, chunk: int, why: str = "mic_in_use_cancel") -> None:
    """Collect any remaining unsent queued pieces past `pos` into cut_rework's to-do (bounded by MAX_UNSENTS)."""
    if not text or pos >= len(text) or cut_rework.pending() is None:
        return
    req = str(cancels._REQ.get("text") or "")
    p = pos
    for _ in range(cut_rework.MAX_UNSENTS):
        nxt, np = next_reading_piece(text, p, target=chunk, chunk=chunk, done=True)
        if not nxt:
            break
        cleaned = _piece_clean(nxt)
        if cleaned:
            cut_rework.collect_unsent(cleaned, request=req, why=why)
        if np <= p:
            break
        p = np


def _want_yield_on_mic(token: int) -> bool:
    """Pass --yield-on-mic to house-speak when HOUSE_SPEAK_MIC_HOLD is acting ('1') and this line is in scope
    (either mic_yield_mode in ('inline', 'cancel') or EAR_BRIDGE_SENTENCE_YIELD=='1')."""
    M = _mic_flag_mod()
    if M is None or M.speak_mode() != "1":
        return False
    if announce_yield.active() and announce_yield.scope_on():
        return bool(_announce_scope()[0])         # b30 12-21: her own lines too (job done, working line, hang-on, callout)
    if mic_yield_mode() not in ("inline", "cancel") and sentence_yield.mode() != "1":
        return False
    ok, _why = _sentence_yield_scope(token)
    return bool(ok)


def _announce_scope() -> tuple[bool, str]:
    """May a line the bridge speaks by itself wait for / yield to his voice? (b30 12-21, announce_yield.py) Only inside a
    conversation, not an explicit reading, not under her work warning, no mic hold or pause in flight. The speaking thread
    marks the line (announce_yield.line)."""
    if not announce_yield.scope_on():
        return False, "off"
    if not announce_yield.active():
        return False, "not_announce_line"
    if not hear_session_open():
        return False, "no_session"
    if not asr_barge.on() or setup_running():
        return False, "out_of_scope"
    try:
        if work_warning.STATE.warning_on_air():
            return False, "work_warning"
    except Exception:  # noqa: BLE001
        pass
    if mic_hold.holds_now() or mouth_pause.PAUSE.paused():
        return False, "mic_hold_holds"
    return True, "announce_line"


def _announce_cancel(text: str, token: int, why: str = "announce_yield") -> None:
    """His real sentence came over a line she speaks by herself: the line leaves the air unheard and its FACT rides into his
    turn on the cut to-do (cut_rework: 'unsent lines'), never said again. Moves the cancel token like any cut."""
    sentence_yield.GATE.mark_unsaid(text)
    try:
        if cut_rework.collect_unsent(text, request="", why=why):
            _log({"event": "cut_todo", "act": "unsent", "why": why, "chars": len(text), "mode": cut_rework.mode()})
    except Exception:  # noqa: BLE001
        pass
    _log({"event": "announce_yield", "act": "carried", "why": why, "chars": len(text)})
    abort_mouth(why)


def _announce_gate(text: str, token: int):
    """Before a line she speaks by herself starts (b30 12-21): is his voice on the microphone now? Acting ('1'): the line is
    held unheard (the sentence yield's wait, inline: no 'Got it.'); report: one row. Returns the text to say, or None
    (the line left the air and was carried)."""
    ok, why = _announce_scope()
    if not ok:
        return text
    M = _mic_flag_mod()
    mode = M.speak_mode() if M is not None else "0"
    if mode not in ("1", "report"):
        return text
    now = time.time()
    mf = _mic_flag_read()
    if mf is None:
        return text
    busy, bwhy = sentence_yield._mic_flag_busy(mf, now)
    if not busy:
        return text
    eid = sentence_yield.mic_eid(mf, now)
    if mode == "report":
        if sentence_yield.GATE.would_start(eid):
            _log({"event": "announce_yield", "act": "would", "kind": announce_yield.active(), "why": bwhy, "chars": len(text)})
        return text
    snap = asr_barge.AIR.snapshot()
    first = (snap[-1] if snap else {}).get("first")
    prespeak.PRE.drop()
    if mic_yield_mode() == "cancel":
        _announce_cancel(text, token, why="announce_yield")
        announce_yield.mark_dropped()
        return None
    out = _sentence_yield_wait(text, token, eid, first, "mic_in_use", inline=True, announce=True)
    if out is None:
        announce_yield.mark_dropped()
    return out


# THE SENTENCE YIELD (build 30, 12-19; sentence_yield.py; EAR_BRIDGE_SENTENCE_YIELD = 0 | report (default) | 1).
def _sentence_yield_scope(token: int) -> tuple[bool, str]:
    """May a sentence of her answer be swallowed for his voice? Only this bridge's own answer line, in a conversation, with an
    answer in hand, not an explicit reading turn, not under her work warning, with no mic hold or pause in flight."""
    if _line_kind() != tool_work.LINE:
        return False, "not_answer_line"
    if not _dispatch_busy:
        return False, "no_answer"
    if held_act.reading_turn(token) or (_TURN_READING.get("token") == token and _TURN_READING.get("on")):
        return False, "reading"
    if not hear_session_open():
        return False, "no_session"
    if not asr_barge.on() or setup_running():
        return False, "out_of_scope"
    try:
        if work_warning.STATE.warning_on_air():
            return False, "work_warning"
    except Exception:  # noqa: BLE001
        pass
    if mic_hold.holds_now() or mouth_pause.PAUSE.paused():
        return False, "mic_hold_holds"
    return True, "answer_line"


def _sentence_yield_onset(body: dict, now: float) -> None:
    """The ear's first speech frame over her line, read by the sentence yield. Acting mode: the prespoken rest (which plays by
    itself the moment the clause before it ends) is dropped unheard, so it cannot start over his voice."""
    try:
        m = sentence_yield.mode()
        if m == "0":
            return
        counted = sentence_yield.GATE.note_onset(str(body.get("id") or ""), body, now)
        if counted and m == "1":
            ok, _why = _sentence_yield_scope(_cancel_token)
            if ok:
                prespeak.PRE.drop()
    except Exception as e:  # noqa: BLE001 - never worse than today
        _log({"event": "sentence_yield_error", "where": "onset", "error": str(e)[:120]})


def _sentence_yield_end(bid: str, turn: bool, now: float) -> None:
    try:
        if sentence_yield.mode() == "0":
            return
        if not sentence_yield.GATE.note_end(bid, turn, now):
            return
        w = sentence_yield.GATE.would_current()
        if w and w.get("id") == bid and not w.get("ended_logged"):
            w["ended_logged"] = True
            _log({"event": "sentence_yield", "act": "would_release", "id": bid, "turn": bool(turn),
                  "waited_s": round(now - float(w.get("at") or now), 2)})
    except Exception as e:  # noqa: BLE001
        _log({"event": "sentence_yield_error", "where": "end", "error": str(e)[:120]})


def _sentence_yield_gate(text: str, token: int):
    """Before a sentence of her answer starts: is somebody else's voice on the microphone now (the bare-metal mic-in-use
    flag OR the ear's mic_on notice, basis learned, not her echo, not ended)? Report: log and go on. Acting: in
    mic_yield_mode=='inline' with HOUSE_SPEAK_MIC_HOLD=1, pauses unheard until his words land, continuing immediately
    if only an interjection/no-words or cancelling queued pieces into cut_rework and wrapping in inline if substantive;
    in 'cancel' mode, cancels immediately into cut_rework; in 'hold' mode, swallows and waits in sentence_yield.
    A sentence on the air is never cut by this."""
    if announce_yield.active() and announce_yield.scope_on():
        try:
            return _announce_gate(text, token)       # b30 12-21: her own lines (never the answer-line rules below)
        except Exception as e:  # noqa: BLE001 - never worse than today
            _log({"event": "sentence_yield_error", "where": "announce_gate", "error": str(e)[:120]})
            return text
    m = sentence_yield.mode()
    _M_gate = _mic_flag_mod()
    _bm_mode = mic_yield_mode() if (_M_gate is not None and _M_gate.speak_mode() == "1") else ""
    if m == "0" and _bm_mode not in ("inline", "cancel"):
        return text
    try:
        ok, why = _sentence_yield_scope(token)
        if not ok:
            return text
        now = time.time()
        mf = _mic_flag_read()
        if _bm_mode in ("inline", "cancel") and mf is not None:
            _b_now, _ = sentence_yield._mic_flag_busy(mf, now)
            if _b_now:
                if _bm_mode == "cancel":
                    _mic_in_use_cancel(text, token, why="mic_in_use_cancel")
                    return None
                prespeak.PRE.drop()
                snap = asr_barge.AIR.snapshot()
                first = (snap[-1] if snap else {}).get("first")
                eid = sentence_yield.mic_eid(mf, now)
                return _sentence_yield_wait(text, token, eid, first, "mic_in_use", inline=True)
        if m == "0":
            return text
        st = None
        if sentence_yield.GATE.onset:
            try:
                st = speculate.ear_status()
            except Exception:  # noqa: BLE001
                st = None
        active, vwhy = sentence_yield.GATE.voice_now(now, st, mic_flag=mf)
        if not active:
            return text
        snap = asr_barge.AIR.snapshot()
        first = (snap[-1] if snap else {}).get("first")
        on_rec = dict(sentence_yield.GATE.onset)
        eid = str(on_rec.get("id") or "")
        basis = on_rec.get("basis")
        since_s = round(now - float(on_rec.get("at") or now), 2) if on_rec.get("at") else None
        if not eid or vwhy.startswith("mic_"):
            if not eid:
                eid = sentence_yield.mic_eid(mf, now)
            if isinstance(mf, dict):
                basis = mf.get("basis") or basis or "mic_flag"
                va = float(mf.get("voice_at") or 0.0)
                if va:
                    since_s = round(now - va, 2)
        if m == "report":
            if sentence_yield.GATE.would_start(eid):
                sentence_yield.GATE.hold_start(eid, answer_first=first, turn=continuation_yield.current_turn(),
                                               state="would")
                _log({"event": "sentence_yield", "act": "would_hold", "id": eid, "why": vwhy, "chars": len(text),
                      "basis": basis, "since_onset_s": since_s})
            return text
        return _sentence_yield_wait(text, token, eid, first, vwhy)
    except Exception as e:  # noqa: BLE001 - never worse than today
        _log({"event": "sentence_yield_error", "where": "gate", "error": str(e)[:120]})
        return text


def _sentence_yield_wait(text: str, token: int, eid: str, first, vwhy: str, *, inline: bool = False, announce: bool = False):
    G = sentence_yield.GATE
    t0 = time.time()
    # b30 12-21: a line she speaks by herself answers no turn of his: the hold carries NO turn (so his words are never joined to an old one)
    G.hold_start(eid, answer_first=first, turn={} if announce else continuation_yield.current_turn(), now=t0, piece=text,
                 inline=inline, announce=announce)
    _log({"event": "sentence_yield", "act": "hold", "id": eid, "why": vwhy, "chars": len(text),
          **({"inline": True} if inline else {}), **({"announce": True} if announce else {})})
    cap = sentence_yield.max_s()
    ex = sentence_yield.judge_s()
    was_mic = str(vwhy).startswith("mic_")
    quiet_since = 0.0
    last_poll = 0.0
    last_ear_poll = 0.0
    st = None
    why = "cap"
    while True:
        if _cancel_token != token:
            G.mark_unsaid(text)
            G.end_hold("cancelled")
            _log({"event": "sentence_yield", "act": "dropped", "id": eid, "waited_s": round(time.time() - t0, 2)})
            return None
        h = G.current()
        if h.get("outcome"):
            why = str(h.get("why") or "")
            break
        now = time.time()
        deadline = t0 + cap
        if h.get("words_at"):
            deadline = max(deadline, float(h["words_at"]) + ex) if h.get("judging") else deadline
        if now >= deadline:
            G.settle(sentence_yield.PLAIN, "cap")
            why = "cap"
            break
        mf = _mic_flag_read() if was_mic else None
        if now - last_poll >= (0.05 if was_mic else 0.25):
            last_poll = now
            if (not was_mic) or (now - last_ear_poll >= 0.25):
                last_ear_poll = now
                try:
                    st = speculate.ear_status()
                except Exception:  # noqa: BLE001
                    st = None
            act, vw = G.voice_now(now, st, mic_flag=mf)
            if act:
                quiet_since = 0.0
            elif not G.current().get("outcome"):
                if was_mic:
                    if not quiet_since:
                        quiet_since = now
                    if (now - quiet_since) >= sentence_yield.TURN_ARRIVE_S:
                        G.settle(sentence_yield.PLAIN, "no_words")
                        continue
                else:
                    G.settle(sentence_yield.PLAIN, "no_words" if vw != "voice_gone" else "voice_gone")
                    continue
        time.sleep(0.05)
    out = str(G.current().get("outcome") or sentence_yield.PLAIN)
    waited = round(time.time() - t0, 2)
    if out == sentence_yield.PASS:
        end = time.time() + 1.0                    # today's name / stop road cuts her in the turn loop: give it a moment
        while time.time() < end and _cancel_token == token:
            time.sleep(0.05)
        out = sentence_yield.DROP if _cancel_token != token else sentence_yield.PLAIN
    _log({"event": "sentence_yield", "act": "resume" if out != sentence_yield.DROP else "dropped", "id": eid,
          "outcome": out, "why": why, "waited_s": waited})
    G.end_hold("done")
    if out == sentence_yield.DROP or _cancel_token != token:
        G.mark_unsaid(text)
        return None
    if was_mic and _cancel_token == token:
        # Let the trailing post_quiet window of the just-decoded interjection clear so house-speak doesn't bounce rc 75 on it.
        _q_end = time.time() + 1.0
        while time.time() < _q_end and _cancel_token == token:
            _mf2 = _mic_flag_read()
            if _mf2 is None:
                break
            _b2, _w2 = sentence_yield._mic_flag_busy(_mf2, time.time())
            if not _b2 or _w2 != "post_quiet":
                break
            time.sleep(0.05)
    if out == sentence_yield.GOT_IT:
        return sentence_yield.resume_text(text)
    return text


def _sentence_yield_turn(t: dict, text: str, now: float, gate: dict, sess_open: bool, owner: str | None, meta: dict) -> bool:
    """The words of an utterance that arrived while a sentence is swallowed (or, in report, would have been): the existing
    mic_hold route(). True = taken here; False = today's road (her name, a stop word, no hold, report mode)."""
    G = sentence_yield.GATE
    h = G.current()
    inline_hold = bool(h.get("inline")) and G.holding()
    announce_hold = bool(h.get("announce")) and G.holding()      # b30 12-21: a line she speaks by herself, held for his voice
    live = (sentence_yield.mode() == "1" or inline_hold) and G.holding()
    would = (not inline_hold) and sentence_yield.mode() == "report" and h.get("state") == "would" and not h.get("outcome") \
        and now - float(h.get("at") or 0) < 30.0
    if not (live or would):
        return False
    st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
    spk = t.get("person_id") or st.get("person_id")
    try:
        s0 = float(t.get("speech_start_ts")) if t.get("speech_start_ts") is not None else None
    except (TypeError, ValueError):
        s0 = None
    try:
        _user = user_id_from_mode() if SESSION_NONE_FOLLOWS else None
    except Exception:  # noqa: BLE001
        _user = None
    rows = _SAY.rows()
    echo = bool(t.get("echo")) or held_over.is_echo(" ".join(text.split()), held_over.her_lines(rows, now),
                                                    own_voice.text_match, bool(t.get("echo")))
    back = _backchannel_quiet(text, "sentence_yield", spk) or (inline_hold and over_line.listener_only(text))
    if back:
        act, why = "aside", "ack_only"
    else:
        act, why = G.route.route(
            text, s0=s0, speaker=(str(spk) if spk else None), follow_ok=session_follow_ok(owner, spk, text, _user),
            word_strength=_barge_turn_words(t, text), echo=echo,
            named=bool(barge_match(text).get("hit") or wake_match(text).get("hit")), stop=bool(stop_only(text)))
    oc = sentence_yield.outcome_for_route(act, why)
    if announce_hold and act == "join":
        act, why, oc = "judge", "announce_no_turn", "judge"      # a line of hers answers no turn: nothing to join (never an old turn)
    if inline_hold and act == "aside" and oc == sentence_yield.GOT_IT:
        oc = sentence_yield.PLAIN                    # inline mode: pure interjection/backchannel continues immediately!
    row = {"event": "sentence_yield", "act": "route", "route": act, "why": why, "outcome": oc, "text": text[:80],
           "pid": str(spk or ""), "waited_s": round(now - float(h.get("at") or now), 2),
           **({"inline": True} if inline_hold else {}), **({"announce": True} if announce_hold else {})}
    if would:
        _log(dict(row, act="would_route", would=True))
        G.settle(oc, why)
        return False                                  # report: nothing changes
    _log(row)
    who = str(spk or "?")
    m = dict(meta or {}, text=text, kind="session", person_id=spk or (meta or {}).get("person_id"),
             stamp=t.get("stamp") or (meta or {}).get("stamp"), over_line_done=True, **_own_meta(t))
    held_piece = str(h.get("piece") or "")
    if oc == sentence_yield.PASS:
        if announce_hold and held_piece and announce_yield.scope_on():
            # b30 12-22: a NAMED ask (or a stop word) over a held line she speaks by herself: the surest "to her" there is. The
            # held line leaves the air unheard and its fact is CARRIED now, BEFORE today's road (below, same millisecond) builds
            # his turn's prompt; settled DROP so the waiting thread returns None at once (no 1.0 s wait, never said first).
            # No abort_mouth: nothing is on the air, and a token move here would cancel the fresh dispatch of his turn.
            sentence_yield.GATE.mark_unsaid(held_piece)
            try:
                if cut_rework.collect_unsent(held_piece, request="", why="announce_yield"):
                    _log({"event": "cut_todo", "act": "unsent", "why": "announce_yield", "chars": len(held_piece),
                          "mode": cut_rework.mode()})
            except Exception:  # noqa: BLE001
                pass
            _log({"event": "announce_yield", "act": "carried", "why": "announce_yield", "chars": len(held_piece)})
            G.settle(sentence_yield.DROP, why)
            return False                              # today's road dispatches his turn once
        G.settle(sentence_yield.PASS, why)
        return False                                  # her name / a stop word: today's road, unchanged
    if act == "join":
        if inline_hold and held_piece:
            _mic_in_use_cancel(held_piece, _cancel_token, why="sentence_yield_join")
        else:
            abort_mouth("sentence_yield_join")        # nothing is on the air; the waiting sentence sees the moved token
        cur = G.route.current()
        continuation_yield.start(text, cur.get("turn") or continuation_yield.current_turn(),
                                 dict(m, continuation_yield=True, inline_interrupt=True), now)
        joined, jm = continuation_yield.take()
        heard_roll.note(who, text, "the rest of his turn: she waited for all of it")
        _log({"event": "sentence_yield", "act": "join", "joined": joined[:160]})
        G.settle(sentence_yield.DROP, why)
        if joined:
            schedule_dispatch(joined, jm)
        return True
    if oc == sentence_yield.GOT_IT and act == "aside":
        heard_roll.note(who, text, "said over her line: she says so and goes on", lane="room")
        G.settle(sentence_yield.GOT_IT, why)
        return True
    if oc == sentence_yield.PLAIN:
        heard_roll.note(who, text, "said over her line: she goes on", lane="room")
        if not back:
            row2 = held_over.note(text, session_open=hear_session_open(),
                                  office_active=bool(privacy_calls.on() and office_clean.active()), say_rows=rows,
                                  match=own_voice.text_match, now=now, ear_says_echo=echo)
            if row2 and held_over.eval_on() and why not in ("another_voice", "unstamped_turn_known_voice"):
                threading.Thread(target=_held_over_eval, args=(row2["text"],), name="held-over-eval", daemon=True).start()
        G.settle(sentence_yield.PLAIN, why)
        return True
    G.words_in(now, judging=True)                     # a remark of his: her model says whether it was to her
    threading.Thread(target=_sentence_yield_judge, args=(text, m),
                     kwargs={"inline": inline_hold, "held_piece": held_piece, "announce": announce_hold},
                     name="ear-bridge-sentence-yield-judge", daemon=True).start()
    return True


def _sentence_yield_judge(user: str, meta: dict, *, inline: bool = False, held_piece: str = "", announce: bool = False) -> None:
    """The three-word road's own judge (over_line.decide), mapped to what a swallowed sentence does."""
    global _pending
    G = sentence_yield.GATE
    who = str(meta.get("person_id") or "?")
    where = None
    _fr, _extra, _who = {}, {}, None
    try:
        where = cancels.position(_SAY.rows())
        _fr = _judge_facts_row(_meta_own(meta), where)
        _kw, _extra = _over_line_facts_args(_fr)
        _who = _Who(user, meta, where)                   # b31 K1: who the words were said to (report: the row only)
        got = over_line.decide(user, where, _over_line_ask, request=str(cancels._REQ.get("text") or ""), stop_only=stop_only, **_who.kw(_kw))
        _ask_rule_log(got)
    except Exception as e:  # noqa: BLE001 - not judged = not to her
        _log({"event": "sentence_yield", "act": "judge_error", "error": str(e)[:120]})
        got = {"action": "IGNORE", "by": "error"}
        if not _fr:
            _fr = _judge_facts_row(_meta_own(meta), where)
    act = str(got.get("action") or "IGNORE").upper()
    late = not G.holding()
    _log({"event": "sentence_yield", "act": "judge", "action": act, "by": got.get("by"), "late": late,
          "user": user[:100], **({"inline": True} if inline else {}),
          **_fr, **_extra, **(_who.row(_fr) if _who is not None else {})})
    _own = _own_judged(got, user, _fr)
    oc = sentence_yield.outcome_for_judge(act)
    if announce and act in ("STOP", "CONTINUE", "PAUSE"):
        # b30 12-21: a real sentence over a line she speaks by herself: the line leaves the air (its fact rides the cut to-do,
        # never said again) and his words go as ONE inline turn; a hold with no ask ('wait') carries the line and goes quiet
        heard_roll.note(who, user, "said over her line: it was held back, he is answered first")
        if not late:
            _announce_cancel(held_piece, _cancel_token)
        if act != "PAUSE" and not got.get("closing"):
            schedule_dispatch(user, dict(meta, over_line_done=True, inline_interrupt=True))
        elif act != "PAUSE":
            _sheet_down_on_stop(user, meta)
        if not late:
            G.settle(sentence_yield.DROP, "judge " + act.lower())
        return
    if act == "STOP" or (inline and act == "CONTINUE"):
        heard_roll.note(who, user, "said over her line: wrapping in inline" if inline else "said over her line: she stopped to do it")
        if not late:
            if inline and held_piece:
                _mic_in_use_cancel(held_piece, _cancel_token, why="sentence_yield_stop")
            else:
                abort_mouth("sentence_yield_stop")
        if not got.get("closing"):
            schedule_dispatch(user, dict(meta, over_line_done=True, inline_interrupt=True))
        else:
            _sheet_down_on_stop(user, meta)
        oc = sentence_yield.DROP
    elif act == "PAUSE":
        heard_roll.note(who, user, "said over her line: she paused")
        if not late:
            abort_mouth("sentence_yield_pause")
    elif act == "CONTINUE":
        with _dispatch_lock:
            _pending = coalesce_followup(_pending, user, dict(meta, over_line_done=True), vocative=False)
        heard_roll.note(who, user, "said over her line: answered after it")
    elif not _own:                                 # b30 B2: her own speech coming back is no room talk
        heard_roll.note(who, user, "side talk", lane="room")
    if not late:
        G.settle(oc, "judge " + act.lower())


def _wait_speak_quiet(token: int, *, quiet_need: float | None = None) -> bool:
    """True once the ear is idle and quiet_need has passed since last speech.

    False on name-interrupt, or if the deadline hits while he is still talking.
    SPEAK_QUIET_SEC (2s) is the mouth start — LLM/TTFS may already be running.
    Round 17 (speculate.py), in a pack: the quiet is turn.gap_s (0.3 s), his turn must be final (the ear quiet for
    turn.final_s), and a cancelled speculation never passes (CRISSA_SPEAK_GAP_S=2 puts the 2.0 s back).
    """
    global _cancel_token
    if typed_turn.TURN.text_only(token):      # B3: nothing is voiced, so nothing waits for his quiet
        return True
    _inline = speculate.inline_active()
    need = (0.0 if _inline else speculate.gap(SPEAK_QUIET_SEC)) if quiet_need is None else float(quiet_need)
    spec = speculate.on()
    t_call = time.time()
    deadline = t_call + max(8.0, need + 12.0)
    mic_why = _wait_mic_quiet(token)                 # b30: his voice at the mic holds her start (and his turn's commit)
    if mic_why is None:
        return False
    while time.time() < deadline:
        if _cancel_token != token:
            return False
        if speculate.refuse(token):
            _cancel_token += 1 if _cancel_token == token else 0   # its turn read the moved token: move it once more
            return False
        if (speculate.held() or not speculate.final_ok()) if spec else ear_still_hearing():
            time.sleep(0.05)
            continue
        if (time.time() - _last_user_speech) >= need:
            return _quiet_wait_passed(token, t_call, need, spec)
        time.sleep(0.05)
    return (
        _cancel_token == token
        and not ((speculate.held() or not speculate.final_ok()) if spec else ear_still_hearing())
        and (time.time() - _last_user_speech) >= need
        and _quiet_wait_passed(token, t_call, need, spec)
    )


# THE QUIET WAIT ON THE LOG (2026-11-30, the User: "exclude forced pause from metric"): one `quiet_wait` record each time
# her mouth's gate opens, so a first-word number can be counted from the END of the forced pause (the gate report reads
# `t_open`) and the pause is reported on its own: the dial in force (`final_s`, turn.final_s), the gap after his turn
# reached the bridge (`gap_s`), when the ear last heard him (`speech_at`, 0 when unknown) and the wait it made
# (`forced_s` = t_open - speech_at). Kill EAR_BRIDGE_QUIET_WAIT_LOG=0 (no record; the gate is unchanged either way).
QUIET_WAIT_LOG = os.environ.get("EAR_BRIDGE_QUIET_WAIT_LOG", "1").strip().lower() not in ("0", "off", "false", "no")


def _quiet_wait_passed(token: int, t_call: float, need: float, spec: bool) -> bool:
    at = speculate.last_speech_at() if spec else 0.0
    _inline = speculate.inline_active()
    ok = speculate.commit(token)
    if ok and QUIET_WAIT_LOG:
        now = time.time()
        try:
            fs = speculate.inline_final_s() if (_inline and spec) else (speculate.turn_final_s() if spec else 0.0)
            dial = speculate.inline_final_s() if (_inline and spec) else (speculate.final_s() if spec else 0.0)
        except Exception:  # noqa: BLE001
            fs = dial = 0.0
        _log({"event": "quiet_wait", "t_open": round(now, 3), "t_call": round(t_call, 3),
              "turn_at": round(float(_last_user_speech or 0.0), 3), "speech_at": round(at, 3),
              "final_s": round(float(dial), 3), "gap_s": round(float(need), 3), "speculate": bool(spec),
              "forced_s": round(now - at, 3) if at else None,
              **({"inline": True} if _inline else {}),
              **({"unfinished": True, "turn_wait_s": round(float(fs), 3),
                  "unfinished_why": speculate.unfinished_why(speculate.judged_text(speculate._CUR.get("rec")))}
                 if spec and not _inline and fs > dial else {})})
    return ok


def _speak_callout(phrase: str, token: int, gw: dict, turn=None) -> None:
    """L: one callout. Dropped - never queued - when he is speaking (rail-stt's user flag, once it lands), when
    the turn was cancelled, when her mouth is still busy after callouts.wait_s(), or when her first clause
    (arrived meanwhile) says the same; a name interrupt cuts it like any line."""
    if callouts.grace_s() > 0:
        time.sleep(callouts.grace_s())
    deadline = time.time() + callouts.wait_s()
    why = "mouth_busy"
    while time.time() < deadline:
        if _cancel_token != token:
            why = "cancelled"
            break
        if user_speaking_now():
            why = "user_speaking"
            break
        if not (_speaking or _speak_proc is not None or _speak_lock.locked()):
            why = ""
            break
        time.sleep(0.05)
    if not why and turn is not None and turn.repeats_clause(phrase):
        why = "her_clause"
    if not why and speculate.on():
        speculate.note_tool()                     # round 17: her mouth opens on a final turn only (speculate.py)
        if not _wait_speak_quiet(token):
            why = "not_final"
    if why:
        _log({"event": "callout_dropped", "phrase": phrase, "why": why})
        return
    _LINE_KIND.kind = tool_work.CALLOUT       # 2026-11-29: a callout is not her answer (W3: down again after it)
    try:
        with announce_yield.line("callout"):           # b30 12-21: obeys the mic like an answer line
            speak_blocking(phrase, voice=gw.get("voice"), chalk_title=gw.get("profile") or "crissa", skip_quiet=True)
    finally:
        _LINE_KIND.kind = None


NO_PRINT_LINE = "I don't know your voice yet. Run Voice ID from the menu."
NO_PRINT_SAID = HOME / "no-voice-print-said.json"


def not_said_no_print() -> bool:
    """True the first time only (per state home, until a print exists and goes again): the notice is said once."""
    if NO_PRINT_SAID.is_file():
        return False
    try:
        NO_PRINT_SAID.write_text(json.dumps({"said_at": time.time(), "line": NO_PRINT_LINE}), encoding="utf-8")
    except OSError:
        pass
    return True


def speak_blocking(
    text: str,
    *,
    post_cooldown: float | None = None,
    voice: str | None = None,
    chalk_title: str = "crissa",
    skip_quiet: bool = False,
    not_before: float | None = None,
    bare_wake: bool = False,
) -> None:
    """Speak (Cosy) and/or type on face-shell when mouth is busy/down.

    REPLY_MODE: auto (default) = Cosy then type on fail; type = wall only;
    voice = Cosy only (legacy).

    Waits until the ear is idle (not in an utterance, not decoding) plus
    SPEAK_QUIET_SEC trailing quiet so a thinking pause is not a reply.
    Name-interrupt (abort_mouth) cancels this call. skip_quiet: vocative
    sit-up ack — Cosy prefix is already ~3 s; waiting quiet pushes "Yeah?"
    past the clip. TTFS first-clause already waited before calling with
    skip_quiet=True.
    """
    global _speaking, _last_reply, _speak_proc
    if not text.strip():
        return
    if MIDTEXT_WHOLE and not speakable(text):
        _log({"event": "speak_skipped", "why": "no letter or digit", "text": text[:40]})
        return                                # 2026-11-29: a scrap like ". ." never reaches her voice
    t_enter = time.time()                     # 11-25 stamps: the line handed to speak_blocking
    token = _cancel_token
    if typed_turn.TURN.text_only(token):      # B3: Go to text: her words go back as text, nothing voiced, no mouth
        typed_turn.TURN.collect(text)
        _last_reply = text
        _log({"event": "speak_text_only", "chars": len(text)})
        return
    if token != _cancel_token:
        return
    _sy_text = _sentence_yield_gate(text, token)   # b30 12-19: not started over his voice (EAR_BRIDGE_SENTENCE_YIELD)
    if _sy_text is None:
        return
    text = _sy_text
    # Queue until his voice stops. Cap covers one follow-up utterance plus
    # the 2s mouth start. Name-interrupt aborts immediately.
    # SPEAK_QUIET_SEC is the mouth; FLUSH_FAST is LLM dispatch (predict).
    if not skip_quiet:
        if not _wait_speak_quiet(token):
            if _cancel_token != token:
                _log({"event": "speak_cancelled", "phase": "wait_quiet"})
                return
            _log({"event": "speak_held_user_talking", "chars": len(text)})
            return
    if _cancel_token != token:
        return
    _kind = _line_kind()
    if work_warning.STATE.wait_behind(lambda: _cancel_token != token, _kind):   # 2026-11-29: behind her warning
        if _cancel_token != token:
            _log({"event": "speak_cancelled", "phase": "behind_work_warning"})
            return
    mode = REPLY_MODE if REPLY_MODE in ("auto", "type", "voice") else "auto"
    _yield_tries = 0
    while True:
        _mic_yielded = False
        with _speak_lock:
            if _cancel_token != token:
                return
            _speaking = True
            _last_reply = text
            _SAY.begin(text)
            her_words.on_air(text)                # round 18: where she is in her row on the log
            asr_barge.AIR.line_on(answering=bool(_dispatch_busy))      # round 18: her answer is on the air (side talk)
            tool_work.line_on(_kind)              # 2026-11-29 (W1): her answer's line: up at its air (dark)
            turn_lines.line_on()                  # build 26 (hh): she has said something this turn
            work_warning.STATE.line_on(_kind)     # 2026-11-29: her answer on the air: she is not working any more
            # Mouth-open for the wall is Cosy paplay (house-speak), not synth start.
            ok = False
            typed = False
            # Type-only or Cosy clearly down: skip GPU fight, write the wall.
            force_type = mode == "type" or (mode == "auto" and not _cosy_up())
            if force_type:
                typed = type_reply(text, title=chalk_title)
                ok = typed
                _log({"event": "speak_typed", "reason": "mode_or_cosy_down", "ok": ok})
                _speaking = False
                _SPOKE["end"] = time.time()   # step 3 features: when her line ended
                asr_barge.AIR.line_off()
                tool_work.line_off(_kind)
                work_warning.STATE.line_off(_kind)
                # Wall chalk is not speech. Empty last_reply so logs/PA do not
                # treat a Cosy-down type as a spoken line.
                _write_tts_gate(speaking=False, last_reply="", deaf_until=0.0)
                return
            # Mouth-open for the wall is Cosy paplay (house-speak), not this
            # moment — logs/synth lead the air by seconds.
            tmp: Path | None = None
            quiet_state.line_begin()                   # b30 F1: she is on a line (background brain work waits)
            _row_open = True                           # b30 12-18: a pause that ended in a cancel closed her row already
            try:
                if not HOUSE_SPEAK.is_file():
                    _log({"event": "speak_missing", "path": str(HOUSE_SPEAK)})
                else:
                    pin = (voice or CRISSA_VOICE).strip() or CRISSA_VOICE
                    spoken = spoken_form(text)
                    while True:                    # b30 12-18: a paused line goes on from its sentence's top
                        t0 = time.time()
                        _prep = None if not_before else prepare_hold.PREP.take(spoken, token, log=_log)   # prepared while he spoke
                        if _prep is not None:
                            proc, tmp = _prep
                            _pre = None
                        else:
                            _pre = None if not_before else prespeak.PRE.take(spoken, token)   # round 26: started during her clause
                        if _prep is not None:
                            pass
                        elif _pre is not None:
                            proc, tmp = _pre
                            _log({"event": "prespeak_used", "chars": len(spoken)})
                        else:
                            proc, tmp = _spawn_speak(spoken, pin, not_before, bare_wake=bare_wake)
                        _log({"event": "speak_stamps", "t_enter": round(t_enter, 3), "t_popen": round(t0, 3),
                              "t_spawned": round(time.time(), 3), "enter_to_popen_ms": int((t0 - t_enter) * 1000),
                              "popen_ms": int((time.time() - t0) * 1000), "prespeak": _pre is not None,
                              "pid": getattr(proc, "pid", None), "chars": len(spoken)})   # joins house-speak's line log by pid
                        _LINE_START.update(t=t0, text=spoken)   # 11-25: and WHICH line (prespeak waits for its clause's own)
                        _speak_proc = proc
                        # house-speak blocks until paplay ends. A 4096-tok report
                        # can run many minutes (≈10 chars/s spoken).
                        speak_timeout = max(120.0, min(1800.0, 8.0 + len(spoken) / 10.0))
                        try:
                            out, _ = proc.communicate(timeout=speak_timeout)
                        except subprocess.TimeoutExpired:
                            abort_mouth("speak_timeout")
                            out = ""
                        _speak_proc = None
                        rc = proc.returncode if proc.returncode is not None else -1
                        ok = speak_ok(rc, out)
                        _mp = None if _cancel_token != token else mouth_pause.PAUSE.cut_line(getattr(proc, "pid", None))
                        if _cancel_token != token:
                            ok = False
                            _log({"event": "speak_cancelled", "phase": "paplay", "ms": int((time.time() - t0) * 1000)})
                        elif rc == _mic_yield_rc() and _yield_tries < 3:
                            # b30 12-19: house-speak saw the bare-metal mic-in-use flag BEFORE airing any audio.
                            # Nothing was played: drop the unsaid row, release _speak_lock, and wait in sentence_yield.
                            _mic_yielded = True
                            ok = True
                            _row_open = False
                            _SAY.drop_last(text)
                            prespeak.PRE.drop()
                            _log({"event": "sentence_yield", "act": "bare_metal_yield", "chars": len(spoken),
                                  "ms": int((time.time() - t0) * 1000)})
                        elif _mp is not None:
                            ok, _go = _mouth_pause_wait(_mp, spoken, t0, token, _kind)
                            if _go:
                                if tmp is not None:
                                    tmp.unlink(missing_ok=True)
                                    tmp = None
                                spoken, not_before = _go, None
                                _speaking = True
                                _last_reply = _go
                                _SAY.begin(_go)
                                her_words.on_air(_go)
                                continue
                            _row_open = False
                        else:
                            _log(
                                {
                                    "event": "speak",
                                    "rc": rc,
                                    "ms": int((time.time() - t0) * 1000),
                                    "ok": ok,
                                    "chars": len(spoken),
                                    "out": (out or "")[:160],
                                    **_piece_ends(spoken),
                                }
                            )
                        break
            except Exception as e:
                _log({"event": "speak_error", "error": str(e)[:160]})
                ok = False
            finally:
                if tmp is not None:
                    try:
                        tmp.unlink(missing_ok=True)
                    except Exception:
                        pass
                _speak_proc = None
                _speaking = False
                if not _mic_yielded:
                    _SPOKE["end"] = time.time()   # step 3 features: when her line ended
                quiet_state.line_end()
                if _row_open:
                    _SAY.end()
                her_words.off_air()
                asr_barge.AIR.line_off()
                tool_work.line_off(_kind)             # 2026-11-29 (W3): after a callout mid-round she goes down again
                work_warning.STATE.line_off(_kind)
                cancelled = _cancel_token != token
                if not _mic_yielded:
                    _asked_line_end(text, bool(ok) and not cancelled, token)   # b31 K1: how this line ended is kept (data only)
                # Busy Cosy / fail → type the same reply on Voice-Only surface
                # Do not type a cancelled line — the interrupt already posted notice.
                if not ok and mode == "auto" and not cancelled:
                    typed = type_reply(text, title=chalk_title)
                    _log({"event": "speak_fallback_type", "ok": typed})
                    ok = ok or typed
                if not cancelled and not _mic_yielded:
                    _write_tts_gate(speaking=False, last_reply=text, deaf_until=0.0)
        if not _mic_yielded:
            return
        _ym = mic_yield_mode()
        if _ym == "cancel":
            if announce_yield.active() and announce_yield.scope_on():
                _announce_cancel(text, token)
                announce_yield.mark_dropped()
                return
            _mic_in_use_cancel(text, token, why="mic_in_use_cancel")
            return
        _yield_tries += 1
        snap = asr_barge.AIR.snapshot()
        first = (snap[-1] if snap else {}).get("first")
        mf = _mic_flag_read()
        eid = sentence_yield.mic_eid(mf, time.time())
        _ann = bool(announce_yield.active() and announce_yield.scope_on())
        _sy_text = _sentence_yield_wait(text, token, eid, first, "mic_in_use", inline=(_ym == "inline" or _ann), announce=_ann)
        if _sy_text is None:
            if _ann:
                announce_yield.mark_dropped()
            return
        text, not_before = _sy_text, None


def _words_over_work(extra: str) -> bool:
    """(b30 12-18, mouth_pause.py, EAR_BRIDGE_WORDS_OVER_WORK, default 0) Words of his queued while she works on a tool turn
    and nothing of hers is on the air: by the turn-taking rule they end the turn's stream and the turn is asked again. 'report':
    her model's "to me?" verdict (the held road's own short ask) is logged with what it would have done, today's rule runs.
    '1': a NOT verdict keeps the work: these words come off the queue and go to the room's log. True = keep the work."""
    mode = mouth_pause.words_over_work()
    if mode == "0":
        return False
    t = getattr(tool_work, "TURN", None)
    if not (job_hold.active() or int(getattr(t, "rounds", 0) or 0) > 0):
        return False
    if mode == "report":
        threading.Thread(target=_words_over_work_judge, args=(extra, False), name="words-over-work", daemon=True).start()
        return False
    return _words_over_work_judge(extra, True)


def _words_over_work_judge(extra: str, act: bool) -> bool:
    global _pending
    try:
        v = _held_over_verdict(extra)
    except Exception as e:  # noqa: BLE001 - not judged = today's rule
        _log({"event": "words_over_work", "error": str(e)[:120]})
        return False
    would = "keep_work" if v == "NOT" else "ask_again"
    _facts = _judge_facts_row(None, _where_now())
    if not act or v != "NOT":
        _log({"event": "words_over_work", "mode": "1" if act else "report", "verdict": v, "would": would,
              "act": "today", "extra": extra[:80], **_facts})
        return False
    with _dispatch_lock:
        if not _pending or str(_pending[0] or "").strip() != extra:
            _log({"event": "words_over_work", "mode": "1", "verdict": v, "act": "today", "why": "more words came",
                  "extra": extra[:80]})
            return False
        who = str((_pending[1] or {}).get("person_id") or "?")
        _pending = None
    heard_roll.note(who, extra, "said over her work: not to her; the work goes on", lane="room")
    _log({"event": "words_over_work", "mode": "1", "verdict": v, "would": would, "act": "keep_work", "extra": extra[:80],
          **_facts})
    return True


def _mouth_pause_wait(mp: dict, spoken: str, t0: float, token: int, kind) -> tuple[bool, str | None]:
    """(b30 12-18, mouth_pause.py) The line on the air was paused: wait for the verdict. (ok, rest): rest = what she says
    again (from the top of the sentence she was in); None = the line ends here (cancelled, or nothing of it left).
    A callout or a working line is not said again. No verdict within the cap: today's cancel."""
    said = aired_part(spoken, float(mp.get("at") or t0) - t0)
    rest = mouth_pause.rest_from_sentence_top(spoken, said)
    _log({"event": "mouth_pause_line", "id": mp.get("id"), "chars": len(spoken), "said_chars": len(said),
          "rest_chars": len(rest), "ms": int((float(mp.get("at") or t0) - t0) * 1000)})
    got = mouth_pause.PAUSE.wait(lambda: _cancel_token == token, mouth_pause.max_s())
    if got == "timeout":
        abort_mouth("mic_hold_pause_max")
        return False, None
    if got != "go_on" or _cancel_token != token:
        return False, None
    if kind != tool_work.LINE or not speakable(rest):
        _log({"event": "mouth_pause_line_done", "id": mp.get("id"), "why": "nothing to say again" if kind == tool_work.LINE
              else "a callout is not said again"})
        return True, None
    return False, rest


_LINE_START: dict = {"t": 0.0, "text": ""}   # round 26: when the line now speaking was started, and its text


def spoken_form(text: str) -> str:
    """What speak_blocking hands house-speak for this text (its SPEAK_CHARS cap)."""
    return text[:SPEAK_CHARS] if SPEAK_CHARS > 0 else text


# B3 (2026-11-25, dd; the zero-seam start): a PREPARED line is told when the bridge expects to release it
# (`--expect-release-at`, epoch s), so house-speak can ask the drawing service for the loop frame on the glass then.
# Dark: EAR_BRIDGE_PREPARE_RELEASE_AT=1 (off = today's argv; on needs a house-speak that knows the flag). A later release
# (he speaks on) drops and redraws the line as before; the guess's error is logged at the release (release_late_ms).
PREPARE_RELEASE_AT = os.environ.get("EAR_BRIDGE_PREPARE_RELEASE_AT", "0").strip().lower() in ("1", "true", "yes", "on")


def expected_release_at(now: float | None = None, status: dict | None = None) -> float:
    """When her mouth's gate is expected to open for the turn now in hand, on the release's own clock (_wait_speak_quiet):
    his turn's arrival + the gap; under speculation also the ear's last heard speech + final_s (a turn still in an
    utterance or decoding: now + final_s), plus half a poll (final is decided on the bridge's poll). Never before now."""
    now = time.time() if now is None else float(now)
    t = float(_last_user_speech or now) + speculate.gap(SPEAK_QUIET_SEC)
    if speculate.on():
        st = speculate.ear_status() if status is None else status
        fs = speculate.turn_final_s()
        if st and (st.get("in_utterance") or st.get("decoding")):
            t = max(t, now + fs)
        elif st:
            try:
                at = float(st.get("speech_at") or 0.0)
            except (TypeError, ValueError):
                at = 0.0
            if at:
                t = max(t, at + fs)
        t += POLL / 2.0
    return max(t, now)


# ANNOUNCED LINES, the bridge's half (2026-11-28, build 23; share CONTRACT-20261128-announced-lines-and-queue.md).
# EAR_BRIDGE_ANNOUNCED=1 (default off = today byte for byte): every piece the bridge hands to house-speak gets ONE name for
# life, r<boot>-<cancel token>-p<order> (--fh-line; house-speak uses it for the drawing service and the player, with
# HOUSE_SPEAK_ANNOUNCED=1), and on a cut / barge every name handed out under an older token and not yet fully said is
# cancelled by name at the player (POST /v1/flashhead/announce {"line", "state": "cancelled"}; the player's slot passes
# the cancel to the drawing service), even when its house-speak was killed before it could say so itself.
FH_NAMES: dict = {"seq": {}, "out": [], "boot": int(time.time()) % 100000}   # out: [{"name", "token", "t", "proc"}]
FH_NAMES_KEEP_S = 300.0


def announced_on() -> bool:
    return os.environ.get("EAR_BRIDGE_ANNOUNCED", "0").strip().lower() in ("1", "true", "yes", "on")


def fh_name_for(token: int) -> str:
    """The next piece's name under this turn's token: r<boot>-<token>-p<order> (the boot part: a restarted bridge, whose
    tokens start again at 0, never reuses a name the service or the player may still hold)."""
    n = int(FH_NAMES["seq"].get(token, 0)) + 1
    FH_NAMES["seq"][token] = n
    return "r%d-%d-p%d" % (int(FH_NAMES["boot"]), int(token), n)


def _announce_url() -> str:
    base = MOUTH_URL.split("/v1/", 1)[0] if "/v1/" in MOUTH_URL else MOUTH_URL.rstrip("/")
    return base + "/v1/flashhead/announce"


def fh_cancel_older(token: int, why: str = "", post=None) -> list:
    """(ANNOUNCED) Cancel by name every piece handed out under a token older than `token` that was not fully said (its
    house-speak still running, or ended without rc 0). Returns the names cancelled. Never raises."""
    if not announced_on():
        return []
    now = time.time()
    keep, gone = [], []
    for e in FH_NAMES["out"]:
        if now - float(e.get("t") or now) > FH_NAMES_KEEP_S:
            continue                                   # long over
        if int(e.get("token", 0)) >= int(token):
            keep.append(e)
            continue
        proc = e.get("proc")
        rc = proc.poll() if proc is not None else None
        if rc == 0:
            continue                                   # said to its end: nothing to drop
        gone.append(e["name"])
    FH_NAMES["out"] = keep
    for name in gone:
        body = {"line": name, "state": "cancelled"}
        try:
            if post is not None:
                post(body)
            else:
                req = urllib.request.Request(_announce_url(), data=json.dumps(body).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                urllib.request.urlopen(req, timeout=0.3).close()
        except Exception:  # noqa: BLE001 - a cancel that cannot be said: the service's own TTL drops the line
            pass
    if gone:
        _log({"event": "fh_cancel", "names": gone[:12], "why": why, "token": int(token)})
    return gone


def _spawn_speak(spoken: str, pin: str, not_before: float | None = None, hold: bool = False,
                 release_at: float | None = None, bare_wake: bool = False):
    """Start house-speak on `spoken` with this voice: (proc, its text file). `hold`: prepared and held until "go" on its
    stdin (prepare_hold.py); `release_at` (held lines, B3): when the bridge expects to release it."""
    cmd = [SPEAK_PYTHON, str(HOUSE_SPEAK), "--voice", pin]
    # --text-file so a report is not chopped at 500 chars / ARG_MAX.
    fd, tmp_path = tempfile.mkstemp(prefix="ear-speak-", suffix=".txt")
    os.close(fd)
    tmp = Path(tmp_path)
    tmp.write_text(spoken, encoding="utf-8")
    cmd.extend(["--text-file", str(tmp)])
    if bare_wake:
        cmd.append("--bare-wake")
    if not_before and float(not_before) > 0:
        cmd.extend(["--not-before", f"{float(not_before):.3f}"])
    elif _want_yield_on_mic(_cancel_token):
        cmd.append("--yield-on-mic")
    # 11-28 (flashhead_size, CRISSA_FLASHHEAD_SIZE_TIERS=1): the drawn square for THIS line, from her tile's size on the
    # glass now; chosen at the line's start, never inside it. Off or unknown: no env, the spawn exactly as before.
    env_kw = {}
    try:
        from . import flashhead_size
        fs_env = flashhead_size.speak_env(HOME)
    except Exception:  # noqa: BLE001 - a size is never worth her line
        fs_env = None
    if fs_env is not None:
        env_kw["env"] = fs_env
        _log({"event": "flashhead_want_size", "size": fs_env.get(flashhead_size.WANT_ENV)})
    if _READ_DOWN["on"] and _READ_DOWN["token"] == _cancel_token and not hold:
        # (item 15) a piece of a heads-down reading: her voice over the working film (house-speak: no sheet, no drawn line)
        env_kw["env"] = dict(env_kw.get("env") or os.environ, HOUSE_SPEAK_VOICE_OVER="1")
    _fh = ""
    if announced_on():
        _tok = int(_cancel_token)
        fh_cancel_older(_tok, "a newer turn")       # a turn moved on since the last piece: its leftovers by name
        _fh = fh_name_for(_tok)
        cmd.extend(["--fh-line", _fh])
    if hold:
        cmd.append("--prepare-hold")
        if release_at:
            cmd.extend(["--expect-release-at", f"{float(release_at):.3f}"])
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                start_new_session=True, **env_kw)
        if _fh:
            FH_NAMES["out"].append({"name": _fh, "token": int(_cancel_token), "t": time.time(), "proc": proc})
        return proc, tmp
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
                            **env_kw)
    if _fh:
        FH_NAMES["out"].append({"name": _fh, "token": int(_cancel_token), "t": time.time(), "proc": proc})
    return proc, tmp


def _mouth_air_at() -> float | None:
    try:
        a = (_get(MOUTH_URL, timeout=0.6) or {}).get("air_at")
        return float(a) if a is not None else None
    except Exception:  # noqa: BLE001
        return None


def clause_line_held(clause: str) -> bool:
    """(E3 fix 1, EAR_BRIDGE_PRESPEAK_RECOVER) True while the clause's OWN line is the one started and its house-speak
    still runs: until it is on the air, its start is held by a pause house-speak and the player know (the stall, the
    valve's planned hold, the redraw-late hold). prespeak's wait covers that hold instead of giving up at 8 s."""
    p = _speak_proc
    if p is None or _LINE_START.get("text") != spoken_form(clause):
        return False
    try:
        return p.poll() is None
    except Exception:  # noqa: BLE001
        return False


def clause_line_start(clause: str, floor: float):
    """When her clause's OWN line was started in this turn (speak_blocking's spawn), else None: the line on record must
    be the clause's text and started at or after `floor` (the turn's start). 2026-11-25: any other line (her last line,
    hours old in the player's air_at; a tool callout of this turn) never opens the rest."""
    s = _LINE_START
    t = float(s.get("t") or 0.0)
    if s.get("text") != spoken_form(clause) or t < float(floor or 0.0):
        return None
    return t


def prespeak_rest(rest: str, voice: str | None, token: int, clause: str = "", floor: float = 0.0) -> str | None:
    """Round 26 (prespeak.py): start the rest of a reply while her clause is on the air. 2026-11-25 (G2 by crissa-1d;
    30 of 86 starts in her own log of 11-09..11-23): armed while the clause still waited for his quiet, it read the
    PREVIOUS line's start and the rest was heard first, then the clause, then the rest again. Now it waits for the
    clause's own line, started in this turn (clause_line_start); the give-up is unchanged."""
    if typed_turn.TURN.text_only(token):      # B3: a text-only turn starts no voice ahead
        return None
    t = (rest or "").strip()
    if t and READ_CHUNK > 0 and len(t) > READ_CHUNK and prespeak_pieces_on():
        # (opus 11-27) a long rest is said in pieces (speak_long): its FIRST piece is prespoken here, the next ones there
        t, _ = next_reading_piece(t, 0, target=READ_CHUNK, chunk=READ_CHUNK, done=True)
        t = (t or "").strip()
    if not t or (READ_CHUNK > 0 and len(t) > READ_CHUNK):
        return None
    pin = (voice or CRISSA_VOICE).strip() or CRISSA_VOICE
    since = (lambda: clause_line_start(clause, floor)) if clause else float(_LINE_START.get("t") or 0.0)
    prespeak.PRE.arm(spoken_form(t), token, since,
                     spawn=lambda txt: _spawn_speak(txt, pin), air_at=_mouth_air_at,
                     token_now=lambda: _cancel_token, log=_log,
                     held=(lambda: clause_line_held(clause)) if clause else None)   # E3 fix 1
    return t                                  # (opus 11-27) the text armed: a stream reader says exactly this first


def speak_ok(rc: int, out: str | None) -> bool:
    """Did house-speak SPEAK the line? Its own status line says so: "ok <engine>..." at the start of a line (ok
    pocket-stream, ok tts-pocket, ok kokoro-buffered ...), rc 0. "ok ref-fallback" played a reference clip, NOT the
    text, and "text-only:" spoke nothing. THE STATUS LINE IS FOUND WHEREVER IT IS (the User 2026-10-10, .101 round 4
    CC: `speak ok false` and `speak_fallback_type ok false` for lines Pocket spoke - house-speak-lines.jsonl rc 0,
    engine pocket - because a pack's voice prints its switches and its voice lines first, so the "ok " the old test
    looked for sat past the first 400 characters)."""
    if rc != 0:
        return False
    lines = [ln.strip().lower() for ln in str(out or "").splitlines()]
    if any(ln.startswith("ok ref-fallback") or ln.startswith("text-only:") for ln in lines):
        return False
    return any(ln.startswith("ok ") or ln.startswith("ok cosy") or " spoke" in (" " + ln) for ln in lines)


def wake_ack_name(meta: dict) -> str:
    """the face check's BEST GUESS at who just spoke — not a green lock.

    the User 2026-08-28: "after wake word, as soon as face says best guess the User.
    Sounded like me — real life like." So this deliberately does not wait for a
    strong letter: his voice embed sits around 0.45 and rarely clears the 0.55
    floor, while the face runs 0.75-0.85. Face is the source; the turn's own
    pid is taken first because it is free and already on the stamp.

    Returns "" when nobody is named, and the ack stays generic. Never guesses a
    name it was not given — being called someone else's name is worse than
    being called nothing.

    ONLY THE EAR NAMES THE USER (the User 2026-10-10, .101 round 4 BB: a guest's wake - pid None, guest_rails true -
    logged `named: <name>` and was answered "Yeah, <name>?"). The face's best guess and presence's last speaker are
    not this turn's voice: with nobody in view, the speaker block still named the User from the turn before, and a
    stranger was greeted by the User's name. So a speaker the ear did not name as the User (no pid, another pid, a
    guest turn) gets the nameless ack. EAR_BRIDGE_WAKE_NAME_FROM_FACE=1 brings the face's guess back (the house's 08-28
    rule) for a turn with no pid that is not on guest rails.
    """
    uid = (user_id_from_mode() or "").strip().lower()
    if not uid:
        return ""
    if meta.get("guest_rails"):
        return ""            # the ear put this turn on guest rails: never the User's name
    pid = str(meta.get("person_id") or "").strip().lower()
    if pid == uid:
        return uid
    if pid:
        return ""            # someone else is speaking; do not call them the User
    if meta.get("is_user") is False:
        return ""            # this mouth is not him (wife), even with no pid
    if os.environ.get("EAR_BRIDGE_WAKE_NAME_FROM_FACE", "0").strip().lower() not in ("1", "true", "yes", "on"):
        return ""            # the ear did not name the User: nameless
    try:
        # Measured 2026-08-28: this endpoint answers in ~1.2ms, so it costs
        # nothing against Cosy's ~2.5s prefix. Short timeout anyway — a slow
        # presence must never delay the ack, it just makes it generic.
        p = _get(PRESENCE, timeout=0.4)
    except Exception:
        return ""
    if not isinstance(p, dict):
        return ""
    # Occupancy user_auth is mill leftover, not Speaker. Visor guess only.
    buf = p.get("face") if isinstance(p.get("face"), dict) else {}
    if str(buf.get("locked") or "").strip().lower() == uid:
        return uid
    faces = buf.get("faces") if isinstance(buf.get("faces"), list) else []
    for rec in faces:
        if not isinstance(rec, dict):
            continue
        if str(rec.get("name") or "").strip().lower() == uid:
            return uid
    spk = p.get("speaker") if isinstance(p.get("speaker"), dict) else {}
    if str(spk.get("person_id") or "").strip().lower() == uid:
        return uid
    return ""


def cue_user_talk(named: bool | None = None, out: dict | None = None) -> bool:
    """Name-call from work: POST /v1/vocative (cue then abort). Fail open.

    Conductor gates: already Authed → vocative-up; else wake.
    Laptop-closeup stays desk FT. Glass poseGo("wake") stays a FEED.live no-op.
    `named`: whether the ear named the User on this turn - the player's greet says the name only then (BB,
    2026-10-10); `out` gets the player's answer (its "greet" is the line it will say).
    """
    body = {"by": "vocative"}
    if named is not None:
        body["named"] = bool(named)
    try:
        r = _post_json(
            CONDUCTOR_VOCATIVE,
            body,
            # Enter dental warmup used to exceed 1 s, so this timed out,
            # Yeah, the User? still spoke, and conductor later said Hey the User.
            timeout=8.0,
        )
    except urllib.error.HTTPError as e:
        r = {}
        try:
            r = json.loads(e.read().decode())
        except Exception:
            r = {"taken": False, "why": "http-%s" % e.code}
        _log({
            "event": "cue_user_talk",
            "ok": bool(r.get("taken")),
            "key": VOCATIVE_KEY,
            "why": (r or {}).get("why"),
            "http": e.code,
        })
        return bool(r.get("taken"))
    except Exception as e:
        _log({
            "event": "cue_user_talk",
            "ok": False,
            "error": f"{type(e).__name__}:{e}"[:160],
        })
        return False
    taken = bool(isinstance(r, dict) and r.get("taken"))
    if out is not None and isinstance(r, dict):
        out.update(r)
    abort = (r or {}).get("abort") if isinstance(r, dict) else None
    _log({
        "event": "cue_user_talk",
        "ok": taken,
        "key": (r or {}).get("key") or VOCATIVE_KEY,
        "auth_held": (r or {}).get("auth_held"),
        "when": (r or {}).get("when"),
        "why": (r or {}).get("why"),
        "abort": (abort or {}).get("action") if isinstance(abort, dict) else None,
        "played": (abort or {}).get("played") if isinstance(abort, dict) else None,
    })
    return taken


def _presence_auth_held() -> bool:
    """AUTH already held — same precheck as FF-at-beam. Do not wait the sit-up."""
    try:
        p = _get(PRESENCE, timeout=0.45) or {}
    except Exception:
        return False
    if str(p.get("visit_lamp") or "").strip().lower() == "sage":
        return True
    if p.get("user_auth"):
        return True
    buf = p.get("face") if isinstance(p.get("face"), dict) else {}
    uid = str(p.get("user_id") or "user").strip().lower()
    locked = str(buf.get("locked") or "").strip().lower()
    try:
        age = float(buf["age_s"]) if buf.get("age_s") is not None else None
    except (TypeError, ValueError):
        age = None
    return bool(locked == uid and (age is None or age <= 2.5))


def vocative_ack_hold_sec(cued: bool, *, auth_held: bool = False) -> float:
    """When paplay of the vocative ack may start. Default 0 — greet now.

    Sit-up still cues in parallel. Waiting the 6.04 s enter (cap 8 s) was
    the measured 8–10 s Yeah? on AUTH and the same freeze for a stranger.
    A person answers while they turn; she does too, Authed or not.

    EAR_BRIDGE_WAKE_ACK_HOLD_SEC restores the old closeup wait (0–8).
    A failed cue must not wait. auth_held is kept so callers stay honest.
    """
    if auth_held:
        return 0.0
    raw = (os.environ.get("EAR_BRIDGE_WAKE_ACK_HOLD_SEC") or "").strip()
    if raw:
        try:
            return max(0.0, min(8.0, float(raw)))
        except (TypeError, ValueError):
            pass
    return 0.0


# NO "YEAH?" OVER HIS ASK (round 28, .101 2026-10-17 05:31:57-58: "Hey, Crissa." then "Help me plan dinner." one second
# later; her "Yeah?" was on the air while he spoke and his reply was 1.5 s behind it). After a wake the ear watches
# its own capture (in an utterance, or decoding one) for ACK_WAIT_S: if he goes on speaking there is no ack - her own
# "Yeah?" is not said, and the conductor's close-up greet (held WAKE_GREET_HOLD_S there) is cancelled. A bare name
# still gets its ack, ACK_WAIT_S later at most. Kill: EAR_BRIDGE_ACK_WAIT_S=0.
def ack_wait_s() -> float:
    try:
        return max(0.0, float(os.environ.get("EAR_BRIDGE_ACK_WAIT_S", "1.2")))
    except ValueError:
        return 1.2


# THE SKIP NEEDS WORDS (his Wall, kit 1.0.18, 11-27 03:59:18 and 03:59:45, User mode: a bare "Hey, Crissa." got no
# answer). The ear's busy flags (in_utterance / decoding) were up inside the 1.2 s, NOTHING was heard after, and the ack
# was skipped: the flags go up on room sound or a breath the ear then drops. So the ack is skipped only when WORDS
# reach her after the wake (a heard turn, counted in the poll loop). The flags alone only HOLD the ack: once the ear is
# quiet again for ACK_QUIET_S with no words (from ACK_LATE_S on), or the flags stay up to ACK_LATE_MAX_S (stuck), she
# says it late. Kill: EAR_BRIDGE_ACK_NEEDS_WORDS=0 (the flags alone skip it, as before).
ACK_LATE_S = "2.0"
ACK_LATE_MAX_S = "6.0"
ACK_QUIET_S = "0.5"
_HEARD_WORDS = {"n": 0}


def note_heard_words(text: str) -> None:
    """The poll loop: a turn with words reached her (counted for the wake ack's skip)."""
    if (text or "").strip():
        _HEARD_WORDS["n"] += 1


def heard_words_n() -> int:
    return int(_HEARD_WORDS["n"])


def ack_needs_words() -> bool:
    return os.environ.get("EAR_BRIDGE_ACK_NEEDS_WORDS", "1").strip().lower() not in ("0", "off", "false", "no")


def _ack_dial(name: str, default: str) -> float:
    try:
        return max(0.0, float(os.environ.get(name, default)))
    except ValueError:
        return float(default)


def asked_after_wake(wait_s: float, hearing=None, sleep=time.sleep, clock=time.time, words=None,
                     out: dict | None = None) -> bool:
    """True when he goes on after the wake (he is asking, not waiting for her): words reach her within the wait.

    out (optional) gets why: "words" (skip) | "quiet" (nothing heard: the ack now) | "late_quiet" (the ear was busy,
    went quiet, no words: the ack late) | "late_stuck" (the ear stayed busy to the cap, no words: the ack late) |
    "flags" (the kill: busy flags alone skip it), and waited_s / saw_hearing."""
    o = out if isinstance(out, dict) else {}
    if wait_s <= 0:
        return False
    hear = hearing or ear_still_hearing
    t0 = clock()
    if not ack_needs_words():
        end = t0 + wait_s
        while clock() < end:
            if hear():
                o.update(why="flags", waited_s=round(clock() - t0, 2), saw_hearing=True)
                return True
            sleep(0.1)
        o.update(why="quiet", waited_s=round(clock() - t0, 2), saw_hearing=False)
        return False
    count = words or heard_words_n
    n0 = count()
    late = max(wait_s, _ack_dial("EAR_BRIDGE_ACK_LATE_S", ACK_LATE_S))
    cap = max(late, _ack_dial("EAR_BRIDGE_ACK_LATE_MAX_S", ACK_LATE_MAX_S))
    quiet_need = _ack_dial("EAR_BRIDGE_ACK_QUIET_S", ACK_QUIET_S)
    saw = False
    quiet_since = None
    while True:
        el = clock() - t0
        if count() != n0:
            o.update(why="words", waited_s=round(el, 2), saw_hearing=saw)
            return True
        h = bool(hear())
        if h:
            saw = True
            quiet_since = None
        elif quiet_since is None:
            quiet_since = el
        if el >= wait_s and not saw:
            o.update(why="quiet", waited_s=round(el, 2), saw_hearing=False)
            return False
        if saw and el >= late and quiet_since is not None and el - quiet_since >= quiet_need:
            o.update(why="late_quiet", waited_s=round(el, 2), saw_hearing=True)
            return False
        if el >= cap:
            o.update(why="late_stuck", waited_s=round(el, 2), saw_hearing=saw)
            return False
        sleep(0.1)


# THE WAKE ACK VARIES (the User 2026-10-30: "Hey is good if we can vary it just random. With name too <User> of course";
# "random Yeah in there as well"): each value is a list split on "|", one picked at random per wake. The named list is
# said only when the ear named the User (wake_ack_name, the 10-10 rule); {name} is the User's own. One value = no variety.
WAKE_ACK_BARE = "Hey.|Hey there.|Yeah?|Hi."
WAKE_ACK_NAMED = "Hey, {name}.|Hey there, {name}.|Yeah, {name}?|Hi, {name}."
# THE NAME ONLY SOMETIMES (the User 2026-10-30: "even with the ID which i like we can still make name only occasionally"):
# when the ear named the User, this share of wakes uses the named list and the rest the bare one. A dial, his word
# "occasionally" read as about one wake in three; EAR_BRIDGE_WAKE_NAME_SHARE=1 = always (the 10-10 behaviour), 0 = never.
WAKE_NAME_SHARE = "0.33"


def name_this_wake() -> bool:
    """Whether a wake the ear named the User says his name this time (WAKE_NAME_SHARE, at random)."""
    import random
    try:
        share = float(os.environ.get("EAR_BRIDGE_WAKE_NAME_SHARE", WAKE_NAME_SHARE))
    except ValueError:
        share = float(WAKE_NAME_SHARE)
    return random.random() < share


def pick_wake_ack(raw: str, fallback: str, name: str = "") -> str:
    """One variant of a "|"-separated ack list, at random; {name} filled when given."""
    import random
    opts = [x.strip() for x in str(raw or "").split("|") if x.strip()] or [fallback]
    return random.choice(opts).replace("{name}", name)


def _wake_cue_beside() -> None:
    """The close-up cue beside the short line (EAR_BRIDGE_WAKE_CUE_ASYNC); a taken cue cancels the conductor's greet."""
    try:
        if cue_user_talk(named=False, out={}):
            view_close_opened()
            try:
                _post_json(CONDUCTOR_GREET_CANCEL, {"by": "ear"}, timeout=1.0)
            except Exception:  # noqa: BLE001  an older player: its greet stands
                pass
            _log({"event": "wake_cue_beside", "greet_cancelled": True})
    except Exception as e:  # noqa: BLE001
        _log({"event": "wake_cue_beside", "error": str(e)[:120]})


def ack_after_entry_mode(env: dict | None = None) -> str:
    """(b30 12-18, his 07:1x 'put it after ... so the flashhead gets its start', '*only on entry* not everywhere or latency
    will soar') EAR_BRIDGE_ACK_AFTER_ENTRY: 1 (the default) | report | 0."""
    e = os.environ if env is None else env
    v = str(e.get("EAR_BRIDGE_ACK_AFTER_ENTRY", "1")).strip().lower()
    return "off" if v in ("0", "off", "false", "no") else "report" if v == "report" else "on"


def _ack_after_entry(meta: dict) -> None:
    """ONLY ON ENTRY: her name called her in from the day's end (the away flag, lib/crissa_day_end), so her walk-in film is
    on the glass and a line said now is drawn where nobody sees it (12-18 07:12: 'Hey.' sounded 07:12:32, she stood in place
    07:12:38). The short greeting waits for the flag to say she is here, at most CRISSA_DAY_END_WAKE_WAIT_S, then goes out on
    her own voice road so the drawn head starts it where she stands. In the room (no flag) this is one cached file read and
    nothing waits. A phone call is not an entry. Never raises."""
    try:
        mode = ack_after_entry_mode()
        if mode == "off":
            return
        import crissa_day_end as _de
        st = _de.read_state()
        if not st.get("away") or str(st.get("why") or "day") != "day":
            return
        row = {"event": "ack_after_entry", "walking": str(st.get("walking") or ""), "session_id": meta.get("session_id")}
        if mode != "on":
            _log(dict(row, state="would_wait"))
            return
        t0, cap = time.time(), _de.wake_wait_s()
        while time.time() - t0 < cap and _de.read_state().get("away"):
            time.sleep(0.1)
        _log(dict(row, state="waited", here=not _de.read_state().get("away"), ms=int((time.time() - t0) * 1000)))
    except Exception:  # noqa: BLE001 - the greeting is never lost to the flag
        pass


def bare_wake_ack(meta: dict) -> None:
    """Museum pattern: bare name → fixed short ack, NO LLM; session stays open.

    Measured fail 2026-08-01: empty residual flushed as user='Yes?' into Crissa LLM,
    then TTS deaf ate the User's real question even when he waited for her answer.
    User-talk vocative always says this. Sit-up cues in parallel; paplay
    does not wait for the closeup (the User 2026-09-05 — greet while turning).
    Override EAR_BRIDGE_BARE_WAKE_TEXT if Cosy mangles the question mark.
    EAR_BRIDGE_WAKE_ACK_HOLD_SEC restores a closeup wait (0–8 s).
    """
    _ack_after_entry(meta)                          # b30 12-18: on ENTRY only, after her walk-in (EAR_BRIDGE_ACK_AFTER_ENTRY)
    gw, addressed = _target_from_meta(meta)
    short = wake_answer.on() and not addressed      # build 25 (A1): the short line; nothing below waits on who is speaking
    _words0 = heard_words_n()                       # build 26 (gg): his words since the wake skip the ready line
    who = "" if short else wake_ack_name(meta)      # resolve ONCE: the log must match the mouth (short: no identity read at all)
    if addressed:
        text = f"{addressed.capitalize()} — one moment."
        pin = CRISSA_VOICE
        title = "crissa"
    else:
        # Do not use "I'm here." — Cosy has collapsed I'm to a near-silent
        # clip (measured 2026-07-31). Bare wake must be audible.
        by_state = short and wake_state.on()      # (jj): by the grant's state, not at random
        text = ((wake_state.HANG_ON if meta.get("has_ask") else wake_state.pick_hey()) if by_state
                else wake_answer.pick() if short else pick_wake_ack(os.environ.get("EAR_BRIDGE_BARE_WAKE_TEXT", WAKE_ACK_BARE), "Yeah?"))
        # Once the face check has a best guess, she uses his name — she recognised
        # who called her, the way a person in the room would. No name, no
        # guess: the generic ack stands.
        if who and name_this_wake():
            text = pick_wake_ack(os.environ.get("EAR_BRIDGE_WAKE_ACK_NAMED", WAKE_ACK_NAMED), "Yeah, {name}?",
                                 who.capitalize())
        pin = gw["voice"]
        title = gw["profile"]
    # the ack's TEXT is logged, never its audio (the User 2026-10-10, BB): what she says to whom is on the record
    _log(
        {
            "event": "bare_wake_ack",
            "session_id": meta.get("session_id"),
            "pid": meta.get("person_id"),
            "guest_rails": bool(meta.get("guest_rails")),
            "profile": meta.get("profile"),
            "route": meta.get("route"),
            "addressed": addressed,
            "named": who or None,
            "ack": text,
            "short_line": short,
            "has_ask": bool(meta.get("has_ask")),
        }
    )
    cue = {}
    if view_keeps_multitask():
        # round 20: this call is already on the multitasking view - she answers where she is, no new close-up
        cued = False
        _log({"event": "view_keeps_multitask", "session_id": meta.get("session_id")})
    elif short and wake_answer.cue_async_on():
        # A1b: the cue (a post to the conductor, up to 8 s) runs BESIDE the short line: the line never waits on it. If the
        # cue lands, the conductor's greet is cancelled at once (one mouth) - the short line is the answer.
        cued = False
        threading.Thread(target=_wake_cue_beside, args=(), name="wake-cue", daemon=True).start()
    else:
        cued = cue_user_talk(named=bool(who), out=cue)
        if cued:
            view_close_opened()
    if cued and not addressed:
        # Conductor covers the lean-in (Connecting / Authenticating) and
        # says Hey the User when the close-up loop starts. Yeah? on top of
        # that was a second mouth. It names the User only when the ear did (named=who).
        _log({"event": "bare_wake_ack_deferred", "to": "conductor",
              "session_id": meta.get("session_id"), "ack": cue.get("greet") or text})
        globals()["_session_extend_until"] = time.time() + idle_sec(bool(globals().get("_comms_hold")))
        _aw: dict = {}
        if meta.get("has_ask") or asked_after_wake(ack_wait_s(), out=_aw):   # round 28: he asked (with the name, or went on) - no greet
            try:
                _post_json(CONDUCTOR_GREET_CANCEL, {"by": "ear"}, timeout=1.0)
            except Exception:  # noqa: BLE001  an older player: its greet stands
                pass
            _log({"event": "wake_ack_skipped", "why": "asked", "to": "conductor", "session_id": meta.get("session_id"),
                  "wait": _aw.get("why"), "waited_s": _aw.get("waited_s"), "short_line": bool(short and meta.get("has_ask"))})
            if not (short and meta.get("has_ask")):
                return
            # A1: her name WITH a request in one breath still gets the short line - ours alone: the conductor's greet is
            # cancelled above (one mouth), the request goes on as its own turn
        else:
            return
    # .101 round 28 (the User 14:59, "Hey, Crissa! Help me plan dinner." in one breath: "Yeah?" landed inside her answer):
    # the ask came with the name, so there is nothing to wait for - no "Yeah?".
    _aw = {}
    if not addressed and ((meta.get("has_ask") and not short) or (not meta.get("has_ask") and asked_after_wake(ack_wait_s(), out=_aw))):   # round 28: no "Yeah?" over his ask (A1: the short line is said over it)
        _log({"event": "wake_ack_skipped", "why": "asked", "session_id": meta.get("session_id"),
              "wait": _aw.get("why"), "waited_s": _aw.get("waited_s")})
        globals()["_session_extend_until"] = time.time() + idle_sec(bool(globals().get("_comms_hold")))
        return
    if _aw.get("why") in ("late_quiet", "late_stuck"):
        # 11-27: the ear was busy after the wake but no words came - she answers the bare name, late
        _log({"event": "wake_ack_late", "why": _aw.get("why"), "waited_s": _aw.get("waited_s"),
              "session_id": meta.get("session_id"), "ack": text})
    # A1: the short line reads no presence (the call could wait up to 0.45 s on the identity side): hold 0 unless the
    # kit's own EAR_BRIDGE_WAKE_ACK_HOLD_SEC asks for a wait
    if short and wake_state.on() and meta.get("has_ask"):   # (jj) name + request: 'Hang on.' only for a real wait
        _wake_request_hang_on(meta, voice=pin, title=title)
        return
    hold = vocative_ack_hold_sec(cued, auth_held=True if short else _presence_auth_held())
    not_before = (time.time() + hold) if hold > 0 else None
    if short:
        wake_answer.ACK.begin()                 # his words while it is on the air are his turn (schedule_dispatch)
    try:
        speak_blocking(
            text,
            post_cooldown=1.0,
            voice=pin,
            chalk_title=title,
            skip_quiet=True,
            not_before=not_before,
            bare_wake=bool(short),
        )
    finally:
        if short:
            wake_answer.ACK.end()
    globals()["_session_extend_until"] = time.time() + idle_sec(bool(globals().get("_comms_hold")))
    if short and wake_state.on():             # (jj): after 'Hey.', by the grant's state (replaces (gg) here)
        _wake_by_state_after(meta, voice=pin, title=title, words0=_words0, t_hey_end=time.time())
        return
    _wake_ready_after(meta, short=short, addressed=addressed, voice=pin, title=title, words0=_words0)   # (gg), dark


def _wake_ready_granted(meta: dict) -> bool:
    """(gg) the User's level now, as a turn of the waking speaker would be ruled (bau / allow / legacy; never Guest)."""
    try:
        presence = _get(PRESENCE, timeout=0.45) or {}
    except Exception:  # noqa: BLE001 - presence unread: not granted yet
        return False
    stamp = meta.get("stamp") if isinstance(meta.get("stamp"), dict) else {}
    return turn_lines.user_level(authorize({"person_id": meta.get("person_id"), "stamp": stamp}, presence))


def _wake_ready_after(meta: dict, *, short: bool, addressed, voice, title: str, words0: int) -> None:
    """(gg) THE READY LINE (turn_lines.py, EAR_BRIDGE_WAKE_READY_LINE, dark): her name alone, an auth wait at the wake,
    her short line said; once the auth grants the User (and he has not spoken), 'Okay. What's up?' with the short line's
    ack window (his words over it are his turn; never a barge of hers); listening counts from its end."""
    why = turn_lines.ready_wanted(meta, short=short, addressed=addressed, gating=id_gate.gating())
    if why:
        if why != "off":
            _log({"event": "wake_ready_skipped", "why": why, "session_id": meta.get("session_id")})
        return

    def _say(line: str) -> None:
        wake_answer.ACK.begin()
        try:
            speak_blocking(line, post_cooldown=1.0, voice=voice, chalk_title=title, skip_quiet=True)
        finally:
            wake_answer.ACK.end()
        globals()["_session_extend_until"] = time.time() + idle_sec(bool(globals().get("_comms_hold")))

    turn_lines.ready_after_auth(
        granted=lambda: _wake_ready_granted(meta), words=heard_words_n, n0=words0, hearing=ear_still_hearing,
        busy=lambda: bool(_dispatch_busy or _speaking or _speak_lock.locked()), speak=_say,
        log=lambda ev: _log(dict(ev, session_id=meta.get("session_id"))), line=turn_lines.ready_line(_talk_cfg()))


def _wake_ready_prep_start(line: str, pin, title: str):
    """(jj) PREPARE the ready line while 'Hang on.' plays (prepare_hold: house-speak --prepare-hold fetches her voice and
    hands its sound to the drawing service, plays nothing until 'go'). Started only once 'Hang on.' has been taken by its own
    speak_blocking (a take of another text kills a held line). Returns a handle (dict) or None (prepare route off)."""
    try:
        if not prepare_hold.wanted(MOUTH_URL.rsplit("/v1/", 1)[0], log=_log):
            return None
    except Exception:  # noqa: BLE001 - no player answer: no prepare, today's path
        return None
    spoken, tok, t_call = spoken_form(line), _cancel_token, time.time()
    h = {"text": spoken, "stop": threading.Event(), "started": False}
    hang = spoken_form(wake_state.HANG_ON)
    _pin = (pin or CRISSA_VOICE).strip() or CRISSA_VOICE

    def _go() -> None:
        end = time.time() + 4.0
        while time.time() < end and not h["stop"].is_set():
            if _LINE_START.get("text") == hang and float(_LINE_START.get("t") or 0.0) >= t_call:
                break
            time.sleep(0.02)
        else:
            return
        if h["stop"].is_set() or _cancel_token != tok:
            return
        h["started"] = prepare_hold.PREP.start(spoken, tok, log=_log, spawn=lambda t: _spawn_speak(t, _pin, hold=True))

    threading.Thread(target=_go, name="wake-ready-prep", daemon=True).start()
    return h


def _wake_ready_prep_drop(h) -> None:
    """(jj) the prepared ready line is never heard: kill it, only if it is still ours (a clause of his turn may hold PREP)."""
    if not h:
        return
    h["stop"].set()
    prepare_hold.PREP.drop_if(h["text"])


def _wake_ready_start_watch(t_call: float, t_grant, meta: dict) -> None:
    """(jj) log when the ready line's SOUND begins (the player's /v1/mouth air_at for the new line), not only its end."""
    def _w() -> None:
        try:
            before = _mouth_air_at()
        except Exception:  # noqa: BLE001
            before = None
        end = t_call + 10.0
        while time.time() < end:
            a = _mouth_air_at()
            if a is not None and a != before and a >= t_call - 0.3:
                _log({"event": "wake_ready_start", "air_at": round(a, 3), "start_after_call_s": round(a - t_call, 3),
                      "start_after_grant_s": None if t_grant is None else round(a - float(t_grant), 3),
                      "session_id": meta.get("session_id")})
                return
            time.sleep(0.05)
        _log({"event": "wake_ready_start", "air_at": None, "why": "no air_at within 10 s", "session_id": meta.get("session_id")})

    threading.Thread(target=_w, name="wake-ready-start", daemon=True).start()


def _wake_by_state_after(meta: dict, *, voice, title: str, words0: int, t_hey_end: float) -> None:
    """(jj) after 'Hey.' (wake_state.after_hey): the grant there = nothing more; else 'Hang on.', the ready line prepared,
    said at the grant, dropped when his speech has begun. The hear gate already had him (guest_rails false) = granted."""
    sid = meta.get("session_id")

    def _say(line: str) -> None:
        wake_answer.ACK.begin()                 # his words over it are his turn; never a barge of hers
        try:
            speak_blocking(line, post_cooldown=1.0, voice=voice, chalk_title=title, skip_quiet=True)
        finally:
            wake_answer.ACK.end()
        globals()["_session_extend_until"] = time.time() + idle_sec(bool(globals().get("_comms_hold")))

    wake_state.after_hey(
        t_hey_end=t_hey_end,
        granted=lambda: (not meta.get("guest_rails")) or _wake_ready_granted(meta),
        status=speculate.ear_status, words=heard_words_n, n0=words0, hearing=ear_still_hearing,
        busy=lambda: bool(_dispatch_busy or _speaking or _speak_lock.locked()), say=_say,
        prepare=lambda line: _wake_ready_prep_start(line, voice, title), drop=_wake_ready_prep_drop,
        log=lambda ev: _log(dict(ev, session_id=sid)), ready_line=turn_lines.ready_line(_talk_cfg()),
        wait_s=turn_lines.ready_wait_s(), started=lambda t_call, t_grant: _wake_ready_start_watch(t_call, t_grant, meta))


def note_first_clause() -> None:
    """(jj) a clause of her answer is in hand (the name + request path reads it)."""
    wake_state.note_first_clause()


def _wake_request_hang_on(meta: dict, *, voice, title: str) -> None:
    """(jj) her name with a request: 'Hang on.' only when her first clause is late (wake_state.request_hang_on)."""
    _ms, _ = _mid_swap_check("wake_hang_on")
    if _ms is not None:
        return
    t0 = time.time()

    def _say(line: str) -> None:
        wake_answer.ACK.begin()
        try:
            with announce_yield.line("hang_on"):       # b30 12-21: obeys the mic like an answer line
                speak_blocking(line, post_cooldown=1.0, voice=voice, chalk_title=title, skip_quiet=True)
        finally:
            wake_answer.ACK.end()

    wake_state.request_hang_on(t0=t0, speaking=lambda: bool(_speaking), say=_say,
                               log=lambda ev: _log(dict(ev, session_id=meta.get("session_id"))),
                               wait_s=wake_state.hang_on_wait_s(),
                               script=lambda: wake_state.ARRIVAL.active() or wake_state.ARRIVAL.resend is not None,
                               job=job_hold.job_streaming if job_hold.on() else None)
    globals()["_session_extend_until"] = time.time() + idle_sec(bool(globals().get("_comms_hold")))


def _speak_working_line(line: str, token: int, gw) -> None:
    """(hh) the working line (turn_lines.py): a scripted line like a callout (W3: heads down again after it); dropped
    when the turn was cancelled or his turn is not final (round 17's quiet wait)."""
    gw = gw if isinstance(gw, dict) else {}
    if _cancel_token != token:
        _log({"event": "tool_working_skipped", "why": "cancelled", "line": line})
        return
    if speculate.on():
        speculate.note_tool()
        if not _wait_speak_quiet(token):
            _log({"event": "tool_working_skipped", "why": "not_final", "line": line})
            return
    _LINE_KIND.kind = tool_work.CALLOUT
    try:
        with announce_yield.line("working_line"):      # b30 12-21: obeys the mic like an answer line
            speak_blocking(line, voice=gw.get("voice"), chalk_title=gw.get("profile") or "crissa", skip_quiet=True)
    finally:
        _LINE_KIND.kind = None



# ---- round 14 (2026-10-12): a long answer read in pieces, as it arrives, and remembered ----------------------------

_PIECE_END = re.compile(r"[.!?…][\"'”’)\]]*(?=\s|$)")


def _piece_ends(text: str) -> dict:
    """(b26, his 12-06 test: a resume 'at a word' could not be read, the speak row carried chars only) EAR_BRIDGE_LOG_PIECE_ENDS=1 (default 0:
    nothing added) puts the piece's first and last 30 characters on its speak row, so the next test shows where each piece began and ended."""
    if os.environ.get("EAR_BRIDGE_LOG_PIECE_ENDS", "0").strip().lower() not in ("1", "true", "yes", "on"):
        return {}
    t = " ".join(str(text or "").split())
    return {"first30": t[:30], "last30": t[-30:]}


def _load_chunk(chunk: int, path=None, now=None) -> int:
    """(b26 PERIODS UNDER LOAD, HOUSE_RELIEF_VALVE_SHARE > 0, repo default 0 = off) a piece's size while the valve reads load: the
    reading is cut into sentence-sized pieces (HOUSE_RELIEF_VALVE_LOAD_PIECE_CHARS, 200 characters, about 12 s), so every open is
    a period where the valve's hold is taken. house-speak writes <home>/logs/relief-valve-load.json {loaded, until} at each
    piece's open (`until` = that piece's own time + the 20 s stand rule); a stale or quiet signal, no file, or the dial off
    leaves `chunk` as it is. Never raises."""
    try:
        if float(os.environ.get("HOUSE_RELIEF_VALVE_SHARE", "0") or 0) <= 0:
            return chunk
        t = time.time() if now is None else float(now)
        # two writers, two files (house-speak at each open; the drawing service the moment its median turns slow, HOUSE_FLASHHEAD_LOAD_NOTE):
        # loaded if EITHER says so and still stands. With an explicit path (tests) only that file is read.
        ps = [Path(path)] if path is not None else [HOME / "logs" / "relief-valve-load.json", HOME / "logs" / "relief-valve-load-svc.json"]
        for p in ps:
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - this one is absent or unreadable
                continue
            if rec.get("loaded") and t <= float(rec.get("until") or 0.0):
                n = int(float(os.environ.get("HOUSE_RELIEF_VALVE_LOAD_PIECE_CHARS", "200") or 200))
                return max(60, min(int(chunk), n))
    except Exception:  # noqa: BLE001 - no signal: today's size
        pass
    return chunk


def sentence_ends_on() -> bool:
    """(b26, cb's ruling 12-06 'GO on A') HOUSE_RELIEF_VALVE_SENTENCE_ENDS=1 (default 0 = today's cut, byte for byte): while the valve reads
    load a piece ends ONLY at a sentence end, an abbreviation is never one, and a piece prepared before the load was known is cut again."""
    return os.environ.get("HOUSE_RELIEF_VALVE_SENTENCE_ENDS", "0").strip().lower() in ("1", "true", "yes", "on")


def sentence_cap_chars() -> int:
    """HOUSE_RELIEF_VALVE_SENTENCE_CAP (530): the longest window a sentence-ended piece grows to (about what one breath carries at rho 1.33)."""
    try:
        return max(60, int(float(os.environ.get("HOUSE_RELIEF_VALVE_SENTENCE_CAP", "530") or 530)))
    except ValueError:
        return 530


_ABBR_ALWAYS = {"dr", "mr", "mrs", "ms", "prof", "st", "vs"}              # never a sentence end
_ABBR_BEFORE_LOWER = {"jr", "sr", "etc", "e.g", "i.e", "no", "a.m", "p.m"}               # an end only when a Capital (or nothing) follows


def real_ends(text: str, limit: int | None = None) -> list[int]:
    """The sentence ends of `text` (offsets after the closing mark) with the abbreviation guard (b26 12-06): "Dr.", "Mr.", "Mrs.", "Ms.",
    "Prof.", "St.", "vs." and a single capital initial ("J. R. R. Tolkien") are never an end; "Jr.", "Sr.", "etc.", "e.g.", "i.e." and
    "No." (before a digit) are one only when a Capital word follows. A guard only: nothing about what is SPOKEN changes."""
    out: list[int] = []
    for m in _PIECE_END.finditer(text if limit is None else text[:limit]):
        e = m.end()
        pre = text[:m.start() + 1].rstrip("\"'”’)]")
        tok = re.split(r"\s", pre)[-1] if pre else ""
        low = tok.lower().rstrip(".").lstrip("(\"'“‘[")
        nxt = text[e:].lstrip()
        nw = nxt[:1]
        if nw and nw.islower():
            continue            # (cb 12-06) a mark followed by a LOWER-CASE word is never a sentence end: "5 p.m. the", "approx. ten", '"Stop." he said'
        if text[m.start():m.start() + 1] == ".":
            if low in _ABBR_ALWAYS:
                continue
            if re.fullmatch(r"[A-Z]", tok.lstrip("(\"'“‘[").rstrip(".")) and nw.isupper():
                continue                                        # an initial: "J. R. R. Tolkien"
            if low == "no" and nw.isdigit():
                continue
            if low in _ABBR_BEFORE_LOWER and low != "no" and nw and not nw.isupper():
                continue
        out.append(e)
    return out


def _sentence_piece(tail: str, chunk: int, done: bool, cap: int):
    """(sentence mode, loaded) -> the offset where the piece ends, or None to wait / fall back. The last real sentence end inside the window
    when it is past a third of it; else the first one beyond the window up to `cap`; a SINGLE sentence over the cap is one piece to its end
    (never cut, never repeated: the valve's rule `whole` sends it to the tiles). -1 = wait for more text."""
    window = real_ends(tail, chunk)
    if not done:
        window = [e for e in window if e < len(tail)]
    if window and window[-1] >= chunk // 3:
        return window[-1]
    for e in real_ends(tail):
        if e <= chunk:
            continue
        if not done and e >= len(tail):
            break
        if e > cap and window:
            return window[-1]       # (cb 12-06) the jump would pass the cap: the short sentence alone now, the long one with its own breath next
        return e
    if done:
        return len(tail) if (len(tail) <= cap or not window) else window[-1]
    return -1


def next_reading_piece(rest: str, pos: int, *, target: int, chunk: int, done: bool) -> tuple[str | None, int]:
    """The next piece of `rest` (the answer after her first clause) from `pos`, or (None, pos) to wait for more.

    A piece ends at the last COMPLETE sentence end within `chunk` characters once `target` characters are there (or
    the answer has ended); a sentence longer than `chunk` ends at a word. Never mid-word, nothing skipped: the next
    piece starts where this one ended."""
    chunk0 = chunk
    chunk = _load_chunk(chunk)                           # (b26 periods under load) sentence-sized while the valve reads load
    if chunk != chunk0:
        target = min(target, chunk)
    tail = rest[pos:]
    lead = len(tail) - len(tail.lstrip())
    tail = tail.lstrip()
    if not tail:
        return None, pos
    start = pos + lead
    if chunk != chunk0 and paragraph_cut_on():
        # (the User 2026-12-09) runtime fallback UNDER LOAD ONLY: never cut at paragraphs when quiet.
        # Under load, a piece may end at its first paragraph end so the valve can catch up cleanly.
        pe = _paragraph_end_in(tail[:chunk], tail, done)
        if pe is not None:
            return tail[:pe].strip(), start + pe
    if chunk != chunk0 and sentence_ends_on() and not (done and len(tail) <= chunk):
        # (b26 12-06, A) loaded: a piece ends ONLY at a sentence end (the window grows to the first one, up to the cap); a longer single
        # sentence is one piece. Nothing here cuts at a word, so no resume ever falls inside a sentence.
        if not done and len(tail) < target:
            return None, pos
        e = _sentence_piece(tail, chunk, done, sentence_cap_chars())
        if e is not None and e >= 0:
            return tail[:e].strip(), start + e
        if e == -1 and len(tail) <= 2 * sentence_cap_chars():
            return None, pos                              # the sentence is still arriving
    if done and len(tail) <= chunk:
        return tail.strip(), len(rest)
    if not done and len(tail) < target:
        return None, pos
    window = tail[:chunk]
    ends = [m.end() for m in _PIECE_END.finditer(window)]
    if not done:
        ends = [e for e in ends if e < len(tail)]       # a sentence end at the very edge may still be growing
    if ends and (ends[-1] >= min(target, chunk) // 3 or len(tail) <= chunk):
        e = ends[-1]
        return tail[:e].strip(), start + e
    if len(tail) > chunk:
        if paragraph_cut_on():
            # (b26 relief valve) a sentence longer than a piece ends at its last comma, not at a word
            cm = [m.end() for m in _COMMA_END.finditer(window)]
            if cm and cm[-1] > chunk // 3:
                return tail[:cm[-1]].strip(), start + cm[-1]
        sp = window.rfind(" ")
        e = sp if sp > chunk // 3 else chunk
        return tail[:e].strip(), start + e
    if done:
        return tail.strip(), len(rest)
    return None, pos


_COMMA_END = re.compile(r"[,;:][\"'”’)\]]*(?=\s)")
_PARA_BREAK = re.compile(r"\n[ \t]*\n")
_CHAPTER_LINE = re.compile(r"(?im)^[ \t]*(?:chapter|book|part|psalm|canto)\s+[0-9ivxlcdm]+\b")


PARA_CUT_MIN = 120


def paragraph_cut_on() -> bool:
    """HOUSE_RELIEF_VALVE_PARAGRAPH_CUT=1 (its own switch, default 0 = today's cut, byte for byte)."""
    return os.environ.get("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", "0").strip().lower() in ("1", "true", "yes", "on")


def _paragraph_end_in(window: str, tail: str, done: bool):
    """(PARAGRAPH CUT) the offset in tail where the first paragraph inside window ends, or None: a blank line (one at the
    very end of what has arrived only once the stream is done), or the start of a chapter heading's line. A paragraph of
    under PARA_CUT_MIN characters is not cut off by itself (it rides with the next: a stanza, a line of dialogue), nor is
    one that is only a heading (it opens the paragraph after it)."""
    cands = [m.start() for m in _PARA_BREAK.finditer(window) if done or m.end() < len(tail)]
    cands += [m.start() for m in _CHAPTER_LINE.finditer(window) if m.start() > 0]
    for e in sorted(set(cands)):
        body = tail[:e].strip()
        if len(body) < PARA_CUT_MIN or ("\n" not in body and _CHAPTER_LINE.match(body)):
            continue
        return e
    return None


def _words_key(text: str) -> str:
    """(opus 11-27) a text's letters and digits only, lower case: two cuts of the same words compare equal."""
    return re.sub(r"[^0-9a-z]+", "", (text or "").lower())


def _reading_rest(buf: str, clause: str | None) -> str:
    """The streamed answer after her first clause, think blocks out (an open one ends the usable text)."""
    t = re.sub(r"<think>[\s\S]*?</think>", " ", buf or "", flags=re.I)
    k = t.lower().find("<think>")
    if k >= 0:
        t = t[:k]
    return rest_after_clause(t, clause) if clause else ""


def _piece_clean(text: str) -> str:
    """One piece of a reading cleaned as a whole reply is (think tags, markdown and links, CJK)."""
    t = re.sub(r"</?think>", " ", text or "", flags=re.I)
    if HISTORY_TOOL_MARK:
        t = strip_tool_record(t)                      # 2026-11-29: a tool record is never read aloud
    t = _for_display(t)
    if re.search(r"[一-鿿]", t):
        t = re.sub(r"[一-鿿]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


her_words.set_cleaner(_piece_clean)               # round 18: her row on the log reads as her pieces are cleaned


# ---- round 15 (2026-10-12): what the chat is asked for, and where a stopped reading stopped ------------------------

def _talk_cfg() -> dict:
    """The talk settings (lib/crissa_talk: config/crissa-talk.json, <home>/talk.json, the env overrides), or {}."""
    try:
        from .home import PACK_ROOT
        import sys as _sys
        lib = str(PACK_ROOT / "lib")
        if lib not in _sys.path:
            _sys.path.insert(0, lib)
        import crissa_talk
        return crissa_talk.load()
    except Exception:  # noqa: BLE001 - no talk settings: the defaults below
        return {}


def _as_int(v, default: int) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def reply_budget(*, reading: bool = False, cfg: dict | None = None) -> int:
    """max_tokens for a turn: talk reply.max_tokens (4096; EAR_BRIDGE_MAX_TOKENS overrides), and for a reading the
    smaller reply.reading_tokens (1000; EAR_BRIDGE_READING_TOKENS) - "go on" fetches the next part. 0 = no cap."""
    c = ((cfg if cfg is not None else _talk_cfg()).get("reply") or {})
    env = os.environ.get("EAR_BRIDGE_MAX_TOKENS", "").strip()
    total = _as_int(env, 4096) if env else _as_int(c.get("max_tokens"), 4096)
    if reading:
        env_r = os.environ.get("EAR_BRIDGE_READING_TOKENS", "").strip()
        r = _as_int(env_r, 1000) if env_r else _as_int(c.get("reading_tokens"), 1000)
        if r > 0:
            total = min(total, r) if total > 0 else r
    return total


def context_cap(cfg: dict | None = None) -> int:
    """The most a turn sends, in tokens: talk reply.context_tokens (10000; EAR_BRIDGE_CONTEXT_TOKENS). 0 = no cap."""
    env = os.environ.get("EAR_BRIDGE_CONTEXT_TOKENS", "").strip()
    if env:
        return _as_int(env, 10000)
    return _as_int(((cfg if cfg is not None else _talk_cfg()).get("reply") or {}).get("context_tokens"), 10000)


def est_tokens(messages: list[dict]) -> int:
    """About 4 characters a token, plus a few a message (no tokenizer for every provider; this errs on the high side
    for English prose). Multimodal list content counts text parts plus a fixed allowance per image."""
    total = 0
    for m in messages:
        c = m.get("content")
        if isinstance(c, list):
            parts = 0
            for p in c:
                if isinstance(p, dict) and p.get("type") == "image_url":
                    parts += 3000
                elif isinstance(p, dict):
                    parts += len(str(p.get("text") or "")) // 4
                else:
                    parts += len(str(p or "")) // 4
            total += parts + 4
        else:
            total += len(str(c or "")) // 4 + 4
    return total


def fit_context(messages: list[dict], cap: int) -> tuple[list[dict], int]:
    """`messages` with the OLDEST history dropped until the estimate is under `cap`: never the system prompt (first)
    or the turn (last); history goes in user/assistant pairs. Returns (messages, dropped messages)."""
    if cap <= 0 or est_tokens(messages) <= cap or len(messages) <= 2:
        return messages, 0
    head, hist, last = messages[:1], list(messages[1:-1]), messages[-1:]
    dropped = 0
    while hist and est_tokens(head + hist + last) > cap:
        n = 2 if len(hist) >= 2 and hist[0].get("role") == "user" else 1
        del hist[:n]
        dropped += n
    return head + hist + last, dropped


_READ_ASK = re.compile(r"\b(read|reading|recite|chapter|passage|paragraph|verse|page)\b", re.I)
_GO_ON = re.compile(
    r"\b(go on|keep going|keep reading|read on|continue|carry on|left off|where (?:you|we) (?:were|stopped)|"
    r"pick (?:it |that )?(?:back )?up|resume|start (?:it |that )?(?:again|over)|"
    r"next (?:part|bit|page|paragraph|section))\b", re.I)


# ---- round 16 (2026-10-13, .101 00:41): a stopped reading never comes back on its own -------------------------------
# .101: "Okay, you can stop for good. Tell me what model you're using." stopped her; "what LLM are you?" was answered
# (and used up the one-time cancel note); then the ear heard "Rock four chat." for "Grok 4 chat?" and she read the next
# Moby-Dick sentence - her history still held the reading's own text, and nothing told the model not to go on. Now:
#   - a stop that ends it ("for good", "that's enough", "no more", ...) closes the reading;
#   - a turn on another subject that is answered after a stop closes it too;
#   - a closed reading stays in her history as one line that says it is closed (not its text to carry on from);
#   - every turn that is not an explicit continue carries "do not continue an earlier reading unless asked".
# Only an explicit continue ("go on", "continue", "where you left off", "start again", "keep reading") resumes.
# Kill: EAR_BRIDGE_READING_CLOSE=0.
READING_CLOSE = os.environ.get("EAR_BRIDGE_READING_CLOSE", "1").strip().lower() not in ("0", "false", "no", "off")
_STOP_FOR_GOOD = re.compile(
    r"\b(for good|that'?s enough|enough (?:for now|of that|reading)|stop reading|no more|we'?re done|i'?m done|"
    r"don'?t (?:continue|go on|keep reading|read)|forget (?:it|the reading|the book|that))\b", re.I)
# b30 12-17 (14:24:08, his 'Thanks, Chrissy. You can stop there.' and the reading came back): an ask to stop that is a
# close - 'you can stop (there)', 'stop there / here', 'thanks, that's all', 'that'll do' - ends the reading for good too.
# A bare 'stop' / 'wait' stays a pause ('go on' resumes). Kill EAR_BRIDGE_STOP_ASK_CLOSES=0.
_STOP_ASK_CLOSES = re.compile(
    r"\b(?:(?:you\s+can|you\s+may|we\s+can|let'?s|ok(?:ay)?,?|please|just)\s+stop(?:\s+(?:there|here|now|it|that))?|"
    r"stop\s+(?:there|here|right\s+there)|that'?s\s+(?:all|it)(?:\s+for\s+now)?(?!\w|\s*\?)|that\s+will\s+do|that'?ll\s+do|"
    r"that'?s\s+(?:good|fine|plenty)\s+for\s+now)\b", re.I)


def stop_ask_closes_on() -> bool:
    return os.environ.get("EAR_BRIDGE_STOP_ASK_CLOSES", "1").strip().lower() not in ("0", "false", "no", "off")
# round 38 (.101 round 37: "Can you display that document" closed her reading as a new subject): the document she is
# reading from, shown or named, is the reading too
_ABOUT_READING = re.compile(r"\b(book|story|novel|author|chapter|passage|poem|page|paragraph|reading|read|wrote|"
                            r"written|title|document|doc|text)\b", re.I)
_TITLE_SKIP = {"continued", "understood", "starting", "passage", "chapter", "paragraph", "reading", "here", "opening"}
GO_ON_REOPENS = os.environ.get("EAR_BRIDGE_GO_ON_REOPENS", "1").strip().lower() not in ("0", "false", "no", "off")
ASK_WINS = os.environ.get("EAR_BRIDGE_ASK_WINS", "1").strip().lower() not in ("0", "false", "no", "off")
NO_RESUME_NOTE = (" Earlier you read something aloud to them. Don't wander back into it on your own; answer what they "
                  "just said - unless they ask you to read or go on; then do it, from where you stopped if they say so. "
                  "If you are not sure which they mean, ask them (\"Want me to pick up where I stopped?\"); never "
                  "simply refuse.")   # round 38, the User: "unless specified or the like ... A bit unnerving"
# EAR_BRIDGE_PROMPT_CLEAN (2026-11-29): a long answer of her own is filed as a "reading" too; the note no longer says she
# READ it, and says a story asked for again is told again
NO_RESUME_NOTE_CLEAN = (" Earlier you read or told something long aloud to them. Don't wander back into it on your own; answer "
                        "what they just said - unless they ask you to read or go on; then do it, from where you stopped if "
                        "they say so. If they ask for a story or an answer again, tell it again in your own words. If you "
                        "are not sure which they mean, ask them (\"Want me to pick up where I stopped?\"); never simply "
                        "refuse.")


# THE READING STUB (14 Dec, his live drill 13:12-13:20: "repeat after me", six short sentences): _READ_ASK matches the bare word "read",
# so a sentence he asked her to echo ("I read the lease yesterday") made a short echo a READING turn; it was filed as a reading, and
# the next unrelated turn rewrote it in her history as "[I was reading ... aloud; that reading is closed.]" - twice, so the brain
# was told the drill had ended. A reply is now filed as a reading (and may be dropped for a stub) only when it is long (more than
# one piece), or is at least EAR_BRIDGE_READING_MIN_CHARS (default 300) on a turn that asks to read, or was stopped, or continues
# a reading. 0 = as before (every reading turn is filed). A real long reading is stubbed as today.
READING_MIN_CHARS_DEFAULT = 300


def reading_min_chars() -> int:
    try:
        return max(0, int(float(os.environ.get("EAR_BRIDGE_READING_MIN_CHARS", "") or READING_MIN_CHARS_DEFAULT)))
    except ValueError:
        return READING_MIN_CHARS_DEFAULT


def file_as_reading(read_turn: bool, said: str, *, stopped: bool = False, continuing: bool = False) -> bool:
    """Is this reply worth keeping as a reading in her history (open for a go-on, a stub when closed)?"""
    n = len(str(said or ""))
    if n > READ_CHUNK > 0:
        return True                      # a long answer of her own: as before
    if not read_turn:
        return False
    m = reading_min_chars()
    return m <= 0 or continuing or bool(stopped) or n >= m


def no_resume_note() -> str:
    return NO_RESUME_NOTE_CLEAN if prompt_clean_on() else NO_RESUME_NOTE


_READING_STATE: dict = {"closed_at": 0.0, "why": ""}


def reading_closed_since(ts: float) -> bool:
    """True when a reading recorded at `ts` has been closed after it."""
    return READING_CLOSE and float(_READING_STATE.get("closed_at") or 0) >= float(ts or 0) > 0


def close_reading(why: str, now: float | None = None) -> None:
    """Close her last reading: "go on" no longer finds it and her history keeps it as a closed line."""
    if not READING_CLOSE:
        return
    # ONE STEP WITH THE CANCEL RECORD (round 16, the race on live: the next turn still got "[Context from your
    # interrupted spoken reply]" when cancel.json could not be read back): the close retires the pending cancel note
    # itself, and the next turn drops any note that is pending then, whichever came first, with no file read.
    _READING_STATE.update(closed_at=time.time() if now is None else float(now), why=str(why)[:40], drop_note=True)
    try:
        cancels.context_note(consume=True)
    except Exception:  # noqa: BLE001 - the note is a help, never a failure
        pass
    try:
        _CONVO.close_reading()
    except Exception:  # noqa: BLE001
        pass
    _log({"event": "reading_closed", "why": why})


def note_stop_words(text: str) -> bool:
    """His words with a stop: one that ends it ("for good", "that's enough") closes the reading. True when it did."""
    if READING_CLOSE and text and _STOP_FOR_GOOD.search(text):
        close_reading("stop_for_good")
        return True
    if READING_CLOSE and text and stop_ask_closes_on() and _STOP_ASK_CLOSES.search(text):
        close_reading("stop_ask")
        return True
    return False


_SHOW_IT = re.compile(r"\b(show|display|put|open|bring)\b.{0,24}\b(it|that|this)\b", re.I)   # round 38


def about_reading(text: str, rec: dict | None) -> bool:
    """Is this turn about her reading (so it does not close it)? A continue, an ask to read, a word about books or
    reading, showing it ("display that", round 38), or a word of its title."""
    t = text or ""
    if _GO_ON.search(t) or _READ_ASK.search(t) or _ABOUT_READING.search(t) or _SHOW_IT.search(t):
        return True
    words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", str((rec or {}).get("title") or ""))} - _TITLE_SKIP
    return any(w.lower() in words for w in re.findall(r"[A-Za-z]{4,}", t))


# HER OWN MODEL (round 16, .101: "what LLM are you?" -> "I'm Grok 4", where Connect says grok-4.20-0309-non-reasoning):
# one short line from Connect's config - the model id and who serves it - so she answers that truthfully. Never a
# literal: the line is built from the endpoint she is using. Kill: EAR_BRIDGE_MODEL_LINE=0.
MODEL_LINE = os.environ.get("EAR_BRIDGE_MODEL_LINE", "1").strip().lower() not in ("0", "false", "no", "off")
_PROVIDERS = (("x.ai", "xAI"), ("anthropic.com", "Anthropic"), ("openai.com", "OpenAI"),
              ("googleapis.com", "Google"), ("mistral.ai", "Mistral"), ("groq.com", "Groq"),
              ("openrouter.ai", "OpenRouter"), ("deepseek.com", "DeepSeek"))


# HER MODEL'S NAME, SAID ALOUD (round 17, .101 2026-10-13 05:57: "What model are you?" -> "grok-4.", Connect's model is
# grok-4.20-0309-non-reasoning: the id is a machine key, and its build stamp went out with the speech cleaner and took
# the ".20" with it). The model line also gives the id's spoken form - the family named, the version kept, date and
# build stamps dropped: "Grok 4.20, non-reasoning" - and the exact id stays in the line for an ask for the exact id.
# Kill: EAR_BRIDGE_MODEL_SPOKEN=0 (round 16's line, the id alone).
MODEL_SPOKEN = os.environ.get("EAR_BRIDGE_MODEL_SPOKEN", "1").strip().lower() not in ("0", "false", "no", "off")
_FAMILY_SAY = {"gpt": "GPT", "grok": "Grok", "claude": "Claude", "llama": "Llama", "qwen": "Qwen", "gemini": "Gemini",
               "gemma": "Gemma", "mistral": "Mistral", "mixtral": "Mixtral", "deepseek": "DeepSeek", "phi": "Phi",
               "glm": "GLM", "kimi": "Kimi", "command": "Command", "olmo": "OLMo", "granite": "Granite"}
# CLAUDE'S NAMES (round 17, the Claude preset, 2026-10-13): claude-haiku-5-5 is "Claude Haiku 5.5" (never "claude haiku
# five five"); an id of the older shape (claude-3-5-sonnet-20241022) puts the tier after the version, and it is said
# that way too, "Claude 3.5 Sonnet", not "Claude 3.5, sonnet". Kill: CRISSA_CONNECT_CLAUDE_PRESET=0 (the older shape as
# before).
_CLAUDE_TIERS = ("haiku", "sonnet", "opus", "fable", "mythos")
MODEL_SPOKEN_CLAUDE = claude_on()
_STAMP = re.compile(r"^(?:\d{4}|\d{6}|\d{8}|latest)$", re.I)       # 0309, 202405, 20250929, latest
_VERSION = re.compile(r"^\d+(?:\.\d+)*[a-z]?$", re.I)              # 4, 4.20, 3.5, 4o


def spoken_model(model: str) -> str:
    """A model id as it is said aloud: grok-4.20-0309-non-reasoning -> "Grok 4.20, non-reasoning"; claude-sonnet-4-5-
    20250929 -> "Claude Sonnet 4.5"; gpt-4o-mini -> "GPT 4o, mini". A provider prefix ("x-ai/") and date / build
    stamps are dropped. "" when nothing is left."""
    m = str(model or "").strip().split("/")[-1].split(":")[0]
    toks = [t for t in re.split(r"[-_\s]+", m) if t]
    # a dated id's YYYY-MM-DD (2024-08-06) is three tokens: drop it whole
    out, i = [], 0
    while i < len(toks):
        if re.fullmatch(r"\d{4}", toks[i]) and i + 2 < len(toks) and all(re.fullmatch(r"\d{2}", x) for x in toks[i + 1:i + 3]):
            i += 3
            continue
        out.append(toks[i])
        i += 1
    toks = [t for t in out if not _STAMP.match(t)]
    if not toks:
        return ""
    name: list[str] = []
    while toks and not _VERSION.match(toks[0]):
        t = toks.pop(0)
        name.append(_FAMILY_SAY.get(t.lower(), t.capitalize() if t.isalpha() and t.islower() else t))
    ver: list[str] = []
    while toks and _VERSION.match(toks[0]):
        ver.append(toks.pop(0))
    if len(ver) > 1 and all(v.isdigit() and len(v) <= 2 for v in ver):
        ver = [".".join(ver)]                                           # claude-...-4-5 -> 4.5
    head = " ".join(name + ver).strip()
    rest = "-".join(toks)
    if MODEL_SPOKEN_CLAUDE and name == ["Claude"] and rest.lower() in _CLAUDE_TIERS:
        head, rest = head + " " + rest.capitalize(), ""                # claude-3-5-sonnet -> "Claude 3.5 Sonnet"
    return (head + (", " + rest if rest else "")).strip(", ") if head else rest


def model_line(gw: dict) -> str:
    """" You run on the language model "<model>" from <provider>. ..." from the endpoint in use; "" without a model."""
    if not MODEL_LINE:
        return ""
    model = str((gw or {}).get("model") or "").strip()
    if not model or len(model) > 120:
        return ""
    host = (urllib.parse.urlsplit(str((gw or {}).get("url") or "")).hostname or "").lower()
    if host in ("127.0.0.1", "localhost", "::1") or host.startswith("192.168.") or host.endswith(".local"):
        who = "an engine on this computer or its own network"
    else:
        who = next((name for dom, name in _PROVIDERS if host == dom or host.endswith("." + dom)), host or "your provider")
    if rehearsal_fixes.serving_name_on() and rehearsal_fixes.is_serving_name(model):
        label = model.split("/")[-1]
        if rehearsal_fixes.clarity_on() and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,39}", label):
            # build 29 part J: the label is stated as the start name (a fact), the engine's own report is passed when read
            return rehearsal_fixes.clarity_line(who, label, rehearsal_fixes.engine_report((gw or {}).get("url")))
        return rehearsal_fixes.serving_line(who)      # build 25 item 24 (d): 'ops' is a serving label, never her name
    said = spoken_model(model) if MODEL_SPOKEN else ""
    if said and said.lower() != model.lower():
        return (' You run on the language model "%s" from %s; said aloud, its name is "%s". If they ask which model or '
                "LLM you are, say exactly that spoken name; give the exact id only if they ask for the exact id."
                % (model, who, said))
    return (' You run on the language model "%s" from %s. If they ask which model or LLM you are, say exactly that.'
            % (model, who))


def _bare_title(title: str) -> str:
    """A title without the "(continued)" marks a continuation adds (round 16: they stacked on .101)."""
    return re.sub(r"(\s*\(continued\))+\s*$", "", str(title or "")).strip()


def _short_title(title: str, n: int = 100) -> str:
    """The bare title in at most n characters, cut at its last sentence end inside them (else a word): a closed
    reading's line names it without carrying any of its text."""
    t = " ".join(_bare_title(title).split())
    if len(t) <= n:
        return t
    head = t[:n]
    ends = [m.end() for m in _PIECE_END.finditer(head)]
    if ends:
        return head[: ends[-1]].strip()
    return head[: head.rfind(" ")].strip() if " " in head else head


def reading_record(mem: "ConvoMemory | None" = None, now: float | None = None) -> dict | None:
    """Where her last reading (or stopped answer) stands, for "go on": the ear's cancel record (cancels.py,
    <home>/cancel.json: title / last_sentence / next_sentence / summary) when it is the newest and under HISTORY_IDLE_S
    old, else this bridge's own memory of a reading she finished or was stopped in."""
    now = time.time() if now is None else now
    mine = mem.last_reading(now=now) if mem is not None else None
    try:
        rec = cancels.latest() if cancels.on() else {}
    except Exception:  # noqa: BLE001 - the cancel record is a help, never a failure
        rec = {}
    ts = float(rec.get("ts") or 0) if isinstance(rec, dict) else 0.0
    if mine and reading_closed_since(float(mine.get("ts") or 0)):
        mine = None                                       # round 16: closed by "for good" or a new subject
    if ts and reading_closed_since(ts):
        ts = 0.0
    if (ts and now - ts <= HISTORY_IDLE_S and (rec.get("last_sentence") or rec.get("summary"))
            and ts >= float((mine or {}).get("ts") or 0) - 60):   # its own stop is noted just before the turn ends
        return {"title": _bare_title(rec.get("title") or rec.get("request") or ""),
                "last_sentence": rec.get("last_sentence") or "",
                "next_sentence": rec.get("next_sentence") or "", "summary": rec.get("summary") or "",
                "stopped": True, "ts": ts, "source": "cancel"}
    return mine


# A "GO ON" SENDS WHERE SHE IS, NEVER THE TEXT (round 17, .101 2026-10-13 05:54: both "Keep reading" turns were refused
# by xAI - 403 "I'm sorry, I can't help with that request." - while the first ask to read streamed fine and every other
# turn worked). The continue turn carried about 1,500 characters of the book (her history's reading, the cancel note's
# "said", the last sentence twice, the next one) and asked for what follows "word for word": the shape of asking a model
# to reproduce a long text it was handed, which a provider's filter blocks whatever the text is. The kit holds no text
# of its own (she reads from the model's own knowledge, as the first ask does), so a continue now looks like that
# first ask: the title and a place of a few words (ANCHOR_WORDS) - the end of the last sentence she said and the start
# of the one she was cut off in. Her history keeps each reading as one line with that place, and the cancel note (its
# "said") is not added on that turn. Kill: EAR_BRIDGE_CONTINUE_POSITION=0 (round 16's note, history and cancel note).
CONTINUE_POSITION = os.environ.get("EAR_BRIDGE_CONTINUE_POSITION", "1").strip().lower() not in (
    "0", "false", "no", "off")
ANCHOR_WORDS = 8


def _tail_words(text: str, n: int = ANCHOR_WORDS) -> str:
    w = " ".join(str(text or "").split()).split(" ")
    return " ".join(w[-n:]).strip()


def _head_words(text: str, n: int = ANCHOR_WORDS) -> str:
    w = " ".join(str(text or "").split()).split(" ")
    return " ".join(w[:n]).strip()


def position_note(last: dict) -> str:
    """The continue turn's note (CONTINUE_POSITION): what she was reading and where she stopped, in a few words."""
    title = _short_title(str(last.get("title") or "")) or "a text"
    note = " You were reading aloud to them: %s They asked you to go on." % title
    tail = _tail_words(last.get("last_sentence") or "")
    if tail:
        note += ' You stopped just after the words "...%s".' % tail
    head = _head_words(last.get("next_sentence") or "")
    if head:
        note += ' You were cut off in the sentence that begins "%s ..."; start again at the start of it.' % head
    return note + (" Read on aloud from there as you did before. Do not go back over what you already read, and do "
                   "not say where you are.")


# A FIRST ASK TO READ READS ON (round 20, .101 2026-10-14 08:57: "You start reading from Moby Dick." -> "Call me
# Ishmael." and nothing more, `rest_empty`; the User waited 19 s and said "Continue."; round 18's first reading stopped
# after one 259-character piece the same way). Only a continue carried a note (position_note); a first ask went to the
# model as a plain chat turn, and a voice chat's brief answer to "read X" is its first line. A first ask now carries
# READ_ASK_NOTE: read the text itself aloud from its start, at length, as one long answer the reader says piece by
# piece (READ_CHUNK) up to the reading budget. Kill: EAR_BRIDGE_READ_ASK_NOTE=0.
READ_ASK_NOTE_ON = os.environ.get("EAR_BRIDGE_READ_ASK_NOTE", "1").strip().lower() not in ("0", "false", "no", "off")
# The note goes only with an ask to read a text ALOUD (READ_ALOUD_ASK), never with any turn _READ_ASK matches ("did you
# read my email?" is a question, not a reading).
BOOKS = (r"(?:genesis|exodus|leviticus|deuteronomy|psalms?|proverbs|ecclesiastes|isaiah|jeremiah|lamentations|ezekiel|revelation"
         r"|romans|galatians|ephesians|philippians|colossians|hebrews|moby[- ]dick|(?:the )?(?:book|gospel) (?:of|according to) \w+)")
# (a bare John, Mark, Luke, James, Job, Ruth ... is a person: "read John's email" is not a reading)
READ_ALOUD_ASK = re.compile(
    r"\b(?:start|begin|keep|go on)\s+reading\b"
    r"|\b(?:read|recite)\s+(?:me\s+|us\s+)?(?:aloud|out loud|to me|to us|from\b|the (?:opening|start|beginning|first|next)\b"
    r"|a (?:story|poem|chapter|passage|page|bit|little)\b|some\b|chapter\b)"
    r"|\b(?:read|recite)\b.{0,60}\b(?:aloud|out loud|to me|to us)\b"
    # 2026-11-09 ("Just pull up Genesis" got a dictionary answer: the ask never counted as a reading): pull up / bring up / open / read a
    # named book or a named kind of text is a reading; "pull up the weather" is not
    r"|\b(?:pull up|bring up|open(?: up)?|read(?: me| us)?)\s+(?:the\s+)?(?:book\s+of\s+)?" + BOOKS + r"\b"
    r"|\b(?:pull up|bring up|open up)\s+(?:the\s+|a\s+)?(?:chapter|passage|poem|story|verse|psalm|text)\b"
    r"|\b(?:read|recite)\b[^.?!]{1,60}(?-i:\bby\s+[A-Z][a-z]+\s+[A-Z][a-z]+)", re.I)     # "read If by Rudyard Kipling" (a title by a named author)


def read_aloud_ask(text: str) -> bool:
    return bool(READ_ALOUD_ASK.search(text or ""))


# WEATHER (the User 2026-10-15 on .101: asked "weather" with no location set, the model drafted "It's 72 and sunny
# right now" - made up - then said "checking the weather" and nothing). A turn that asks about the weather carries the
# face shell's own glance (/v1/house "weather", wttr.in for the location the person gave), or, with no location, an
# order to say so and ask for their town - never a guess. "I live in X" / "my town is X" / "set my location to X" (or
# "I'm in X" in a weather turn) writes <home>/weather.json, which the face shell reads on its next glance.
# Kills: EAR_BRIDGE_WEATHER_NOTE=0, EAR_BRIDGE_WEATHER_TOWN=0.
WEATHER_NOTE_ON = os.environ.get("EAR_BRIDGE_WEATHER_NOTE", "1").strip().lower() not in ("0", "false", "no", "off")
# b30 12-18 (his live demo 08:45): the notes that follow from WHAT HE ASKED (the weather glance, the saved town, the read-aloud ask)
# were worked out from the turn's words once; a turn re-run after a mic hold (resume, "Go on.") has only "Go on." for words, so the
# notes were lost and she looked the weather up for a town nobody named. The re-run now takes the same notes from the ask that
# was cut (rerun_ask_notes: ONE place that builds them). Kill: CRISSA_TURN_NOTES_ON_RERUN=0.
TURN_NOTES_RERUN_ON = os.environ.get("CRISSA_TURN_NOTES_ON_RERUN", "1").strip().lower() not in ("0", "false", "no", "off")
TURN_NOTES_RERUN_S = 120.0
_NOTE_ASK: dict = {"text": "", "at": 0.0}      # the last fresh (not re-run) ask

WEATHER_TOWN_ON = os.environ.get("EAR_BRIDGE_WEATHER_TOWN", "1").strip().lower() not in ("0", "false", "no", "off")
WEATHER_ASK = re.compile(r"\b(?:weather|forecast|temperature|raining|snowing|sunny|umbrella"
                         r"|how (?:hot|cold|warm) is it)\b", re.I)
_TOWN_TAIL = r"\s+([A-Za-z][A-Za-z .'-]{1,40}?)\s*(?:[.,!?]|$)"
TOWN_SET = re.compile(r"\b(?:i\s+live\s+in|my\s+(?:town|city|location)\s+is|(?:set|change)\s+(?:my\s+)?"
                      r"(?:weather\s+)?location\s+to)" + _TOWN_TAIL, re.I)
TOWN_IN = re.compile(r"\b(?:i'?m|i\s+am)\s+(?:actually\s+|really\s+|now\s+|currently\s+|just\s+)?in"   # round 26:
                     + _TOWN_TAIL, re.I)                                       # "I'm actually in Huntersville"
WEATHER_NO_LOCATION = (" They asked about the weather. You do not know where they are, so you have no weather at all. "
                       "Say you don't have their location yet and ask for their town. Never guess or make up weather.")


def spoken_town(text: str) -> str:
    """The town a turn names for the weather, or ""."""
    t = text or ""
    m = TOWN_SET.search(t) or (TOWN_IN.search(t) if WEATHER_ASK.search(t) else None)
    town = (m.group(1) if m else "").strip(" .'-")
    if not town or town.lower() in ("the", "here", "the house", "my house", "my room", "the kitchen"):
        return ""
    return town


def set_weather_town(town: str, home: Path | None = None) -> bool:
    if not (WEATHER_TOWN_ON and town):
        return False
    try:
        path = Path(home or HOME) / "weather.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"location": town, "by": "spoken", "at": round(time.time(), 1)}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        return False
    _log({"event": "weather_town", "town": town})
    return True


# THE LOCATION GUESS (the User 2026-10-16: "can we check system for location info vs adding to scripted questions?"):
# the clock's zone is a whole coast and the OS location services need a permission prompt, so with no town saved her
# first weather turn asks wttr.in where this connection is (the weather service already sees the address on every
# fetch) and she ASKS whether that is right - no weather is given for a guess. A yes on the next turn (within
# GUESS_TTL_S) saves it as the town; another town saves that. Kill EAR_BRIDGE_WEATHER_GUESS=0.
WEATHER_GUESS_ON = os.environ.get("EAR_BRIDGE_WEATHER_GUESS", "1").strip().lower() not in ("0", "false", "no", "off")
GUESS_TTL_S = 300.0
_GUESS: dict = {"place": "", "at": 0.0}
YES = re.compile(r"^\s*(?:yes|yeah|yep|yup|correct|right|that'?s (?:right|correct|it)|it is|sure)\b", re.I)


def guess_place(fetch=None) -> str:
    """Where wttr.in places this connection ("" when it cannot be read)."""
    if not WEATHER_GUESS_ON:
        return ""
    try:
        if fetch is not None:
            raw = fetch()
        else:
            import crissa_egress
            req = urllib.request.Request("https://wttr.in/?format=%l", headers={"User-Agent": "crissa-bridge/1.0"})
            with crissa_egress.urlopen(req, 4.0, "the weather glance") as r:
                raw = r.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - no guess: she asks for the town
        return ""
    place = " ".join(str(raw or "").split()).strip()
    if not place or len(place) > 80 or "unknown" in place.lower() or "<" in place:
        return ""
    return place


def confirm_guess(text: str, now: float | None = None, home: Path | None = None) -> str:
    """A yes to her last location guess saves it; returns the town saved, else ""."""
    now = time.time() if now is None else float(now)
    place = str(_GUESS.get("place") or "")
    if not place or now - float(_GUESS.get("at") or 0) > GUESS_TTL_S or not YES.search(text or ""):
        return ""
    _GUESS.update(place="", at=0.0)
    return place if set_weather_town(place, home) else ""


# A TOWN JUST GIVEN GETS ITS WEATHER AT ONCE (round 26, .101 2026-10-16: his "yes" to her guess saved the town and she
# asked "I can tell you the weather now if you want" - a second ask; and the face shell's glance still held the old
# town's reading). The turn that saves a town after a weather ask reads that town's weather itself (wttr.in, the face
# shell's own source) and she gives it. Kill: EAR_BRIDGE_TOWN_WEATHER=0.
TOWN_WEATHER_ON = os.environ.get("EAR_BRIDGE_TOWN_WEATHER", "1").strip().lower() not in ("0", "false", "no", "off")


def town_weather(town: str, fetch=None) -> str:
    """"Sunny +70°F"-style words for a town now, or "" (no answer, an unknown place)."""
    if not (TOWN_WEATHER_ON and town):
        return ""
    try:
        if fetch is not None:
            raw = fetch(town)
        else:
            import crissa_egress
            url = "https://wttr.in/%s?format=%%C+%%t" % urllib.parse.quote(town)
            req = urllib.request.Request(url, headers={"User-Agent": "crissa-bridge/1.0"})
            with crissa_egress.urlopen(req, 4.0, "the weather for the town just named") as r:
                raw = r.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return ""
    txt = " ".join(str(raw or "").split()).strip()
    if not txt or len(txt) > 80 or "unknown" in txt.lower() or "<" in txt or "sorry" in txt.lower():
        return ""
    return txt


def town_note(town: str, asked: bool, fetch=None) -> tuple[str, bool]:
    """(the note for a turn that saved a town, whether it carries the weather): its weather now when the weather was
    what they wanted."""
    if asked:
        w = town_weather(town, fetch)
        if w:
            return (" They told you their town: %s. It is saved. Right now in %s it is: %s. Give them that weather in a "
                    "few words now; never add anything this line does not say." % (town, town, w)), True
    return (" They just told you their town for the weather: %s. It is saved; say so in a few words and, if they asked "
            "earlier, that you can tell them the weather now." % town), False


def _saved_weather_place(home: Path | None = None) -> str:
    """The town saved for the weather (Setup, or said aloud): "" when none. 12-07: with one saved and the glance failed, she
    must not ask for the town. Kill EAR_BRIDGE_WEATHER_SAVED_DOWN=0."""
    if os.environ.get("EAR_BRIDGE_WEATHER_SAVED_DOWN", "1").strip().lower() in ("0", "false", "no", "off"):
        return ""
    try:
        d = json.loads((Path(home or HOME) / "weather.json").read_text(encoding="utf-8"))
        return str((d or {}).get("location") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


WEATHER_PLACE_RULE = (" Never pick a town yourself. If no town is known, ask for it.")


def _weather_town_line(home: Path | None = None) -> str:
    """The saved town, named, so a lookup searches that town ("" when none or the switch is off)."""
    if not TURN_NOTES_RERUN_ON:
        return ""
    place = _saved_weather_place(home)
    return (" Their town is %s." % place) if place else ""


def weather_note(text: str, fetch=None, guess=None, home: Path | None = None, guest: bool = False) -> str:
    """The note a weather turn carries ("" = not a weather turn)."""
    if not (WEATHER_NOTE_ON and WEATHER_ASK.search(text or "")):
        return ""
    note = _weather_note_body(text, fetch, guess, home, guest)
    if note and TURN_NOTES_RERUN_ON and not re.search(r"\bask (?:for|whether)\b", note, re.I):
        note += WEATHER_PLACE_RULE
    if note and TURN_NOTES_RERUN_ON:
        note += _weather_town_line(home)
    return note


def rerun_ask_notes(read_note_present: bool = False, now: float | None = None, **kw) -> str:
    """The notes a re-run of a turn carries (a resume after a hold): the ones that follow from the ask that was cut, taken from
    that ask's words, not from "Go on." (the weather note with the saved town; the read-aloud ask note)."""
    if not (TURN_NOTES_RERUN_ON and _NOTE_ASK.get("text")):
        return ""
    if (now or time.time()) - float(_NOTE_ASK.get("at") or 0) > TURN_NOTES_RERUN_S:
        return ""
    ask = str(_NOTE_ASK["text"])
    out = weather_note(ask, **kw)
    if (not read_note_present) and READ_ASK_NOTE_ON and read_aloud_ask(ask):
        out += READ_ASK_NOTE + (READ_SCRIPTURE_NOTE if READ_SCRIPTURE_HINT.search(ask) else "")
    return out


def _weather_note_body(text: str, fetch=None, guess=None, home: Path | None = None, guest: bool = False) -> str:
    try:
        w = ((fetch or _get)(_port_url("face_shell", path="/v1/house"), 4.0) or {}).get("weather") or {}
    except Exception:  # noqa: BLE001 - no face shell: say she does not know, never guess
        w = {}
    txt = str(w.get("text") or "").strip()
    if not (w.get("ok") and txt) and "weather off" in str(w.get("mark") or ""):
        # b30: the Wall's repeating weather read is off (Control Panel, outside reads); a question in a turn is one-off and
        # permitted by the asking: the saved town's weather is read once, here (behind the outbound lock)
        _town = _saved_weather_place(home)
        txt = town_weather(_town) if _town else ""
        if txt:
            w = {"ok": True}
    if w.get("ok") and txt:
        return (" They asked about the weather. Right now where they are it is: %s. Say it in a few words; never add "
                "anything this line does not say." % txt)
    if "no location" in str(w.get("mark") or ""):
        place = guess_place(guess) if WEATHER_GUESS_ON else ""
        if place:
            _GUESS.update(place=place, at=time.time())
            return (" They asked about the weather. You do not know their town yet. From their internet connection it "
                    "looks like they are near %s. Ask whether that is right, in a few words. Do not give any weather "
                    "until they confirm. Never guess or make up weather." % place)
        return WEATHER_NO_LOCATION
    if _saved_weather_place(home):
        return (" They asked about the weather. Their town is already saved, but the weather service is not answering "
                "just now. Say that the weather service is not answering and that they can try again later. Do not ask "
                "for their town. Never guess or make up weather."
                + ("" if guest else " You may look the weather up for their saved town with web_search or web_read, and say "
                   "where you read it."))
    return (" They asked about the weather and the weather could not be read just now. Say so briefly. Never guess or "
            "make up weather.")


READ_ASK_NOTE = (" They asked you to read aloud. Read the text itself aloud from its beginning, at length: several "
                 "paragraphs in this one answer. Do not stop after the first line, do not introduce or summarize it, and "
                 "do not ask whether to go on. Begin your answer with the text's own first words: no \"Understood\", no announcement. "
                 "A name alone (\"pull up Walden\", \"read If by Kipling\") is the same ask - not a request to show it on a screen or to tell about it: "
                 "read its words aloud; fetch them with web_read if you do not have them. If a fetch answers 404 or comes back empty, try the obvious other "
                 "address (Project Gutenberg: the -0.txt or .txt.utf-8 form) or a search before you say you could not find it. For a book, search Project Gutenberg for its title "
                 "FIRST (https://www.gutenberg.org/ebooks/search/?query=the+title) to learn its ebook number - never guess a number - then fetch that book's text. "
                 "A fetched book opens with a licence header and a table of contents: never read those; use web_read's find on the first chapter's heading (for example CHAPTER 1) "
                 "and begin with the book's own first sentence. For a single poem or short piece (not a whole book), do not search Project Gutenberg: try "
                 "https://en.wikisource.org/wiki/<the title> first; if that page is a list of works, open the one by that author (each link shows its address), "
                 "and use web_read's find on the piece's own first line. "
                 "Say nothing about your own fetching or corrections: only the text.")
# THE SCRIPTURE ADDRESS IS FOR SCRIPTURE ONLY (cut 8, 2026-11-11, live: "read Moby Dick, chapter one" -> the model's FIRST fetch was bible-api.com/genesis%201, copied from this
# very note, then it apologised aloud for the wrong book): the example rides along only when the ask names a book of scripture.
KIT_NEXT_NOTE = (" If you read that text to its end, go on with its next part: call web_read with show=true for the "
                 "next chapter (one call), then say one short line and stop; never type the text yourself.")
READ_SCRIPTURE_NOTE = (" For scripture, https://bible-api.com/genesis%201 works: the book, %20, the chapter.")
READ_SCRIPTURE_HINT = re.compile(r"\b(?:genesis|exodus|leviticus|deuteronomy|psalms?|proverbs|ecclesiastes|isaiah|jeremiah|lamentations|ezekiel|revelation|romans|galatians|ephesians"
                                 r"|philippians|colossians|hebrews|bible|scripture|(?:the )?(?:book|gospel) (?:of|according to) \w+)\b", re.I)
# A READING ASK ANSWERED IN A LINE IS ASKED ONCE MORE (cut 6, 2026-11-09, real-model trial on ops: "Just pull up Genesis" -> "Genesis." and a
# 267-character snippet in 2 of 5 runs): an answer under READ_SHORT_CHARS to a read-aloud ask is followed by one more ask for the text from its
# first line, word for word (tools stay offered, so the text can be fetched). Kill EAR_BRIDGE_READ_RETRY=0.
# SHE SAYS THE TEXT, NOT HER WORK (cut 8, 2026-11-11, live: 'Ishmael begins by explaining how his gloom ... [a summary] I'm sorry, but that was the wrong text. The user asked for Moby Dick,
# not Genesis. Let me fetch the correct text. Call me Ishmael.'): in a read-aloud turn (a) a sentence that is the model's own self-talk (an apology, 'Let me fetch', 'The user asked',
# 'I fetched', 'That was the wrong ...') is dropped before speech and from what is kept; (b) the answer is HELD until it is a reading (READ_SHORT_CHARS characters of text) - a
# short first answer (a summary, an announcement) is never spoken, the one retry's text REPLACES it. Kills: EAR_BRIDGE_READ_FILTER=0, EAR_BRIDGE_READ_HOLD=0.
READ_FILTER_ON = os.environ.get("EAR_BRIDGE_READ_FILTER", "1").strip().lower() not in ("0", "false", "no", "off")
READ_HOLD_ON = os.environ.get("EAR_BRIDGE_READ_HOLD", "1").strip().lower() not in ("0", "false", "no", "off")
_VERBS = r"(?:fetch|get|pull|read|try|look|find|start|begin|check|correct|grab|search|use)"
_SELFTALK = re.compile(r"^\s*(?:i'?m sorry|sorry,|i apologi[sz]e|unfortunately\b|let me " + _VERBS + r"\b|i'?ll " + _VERBS + r"\b|i will " + _VERBS + r"\b|the user\b|that was the wrong|that wasn'?t the"
                       r"|i (?:fetched|need to|should|am going to|have fetched|just fetched|found)\b|understood\b|the (?:web )?page\b|the web\b|the text (?:came|did|returned)"
                       r"|it (?:looks|seems) like (?:the|that)\b|here (?:is|are|'s) (?:the|your)\b)", re.I)
_SELFTALK_STARTS = ("i'm sorry", "i am sorry", "sorry", "i apologize", "unfortunately", "let me", "i'll", "i will", "the user", "that was", "that wasn't", "i fetched", "i need", "i should",
                    "i am going", "i found", "understood", "the page", "the web", "the text", "it looks", "it seems", "here is", "here are", "here's")


def clean_reading(text: str, final: bool = False) -> str:
    """The text without the model's own self-talk sentences (see READ_FILTER_ON). A trailing fragment that could still turn into one waits (unless `final`)."""
    if not READ_FILTER_ON or not text:
        return text
    kept, last = [], 0
    for m in _SENT_END.finditer(text):
        seg = text[last:m.end()]
        last = m.end()
        if not _SELFTALK.match(seg):
            kept.append(seg)
    tail = text[last:]
    if tail.strip():
        t = tail.strip().lower()
        if _SELFTALK.match(tail):
            if final:
                tail = ""
            else:
                tail = ""                                    # a self-talk sentence still arriving: not spoken
        elif not final and len(t) <= 24 and any(o.startswith(t) for o in _SELFTALK_STARTS):
            tail = ""                                        # could still become one: wait for the next piece
        kept.append(tail)
    return "".join(kept)


READ_RETRY_ON = os.environ.get("EAR_BRIDGE_READ_RETRY", "1").strip().lower() not in ("0", "false", "no", "off")
READ_ASK_FORCE_TOOL = os.environ.get("EAR_BRIDGE_READ_ASK_FORCE_TOOL", "0").strip().lower() in ("1", "true", "yes", "on")
READ_SHORT_CHARS = int(os.environ.get("EAR_BRIDGE_READ_SHORT_CHARS", "600") or 600)
READ_REFUSED = re.compile(r"^\s*(?:i'?m sorry|sorry|unfortunately|i (?:don'?t|do not|can'?t|cannot|am unable|'m unable|couldn'?t)\b"
                          r"|(?:understood|okay|ok|sure|alright)\b[.,!]?\s+(?:i'?ll|i will|let me|i need|i'?m going)"
                          r"|the user\b|i (?:fetched|need to|will|am going to|have fetched)\b|the (?:web )?page\b|the web\b|let me\b)", re.I)
READ_RETRY_NOTE = ("Read it aloud now, from its first line, word for word. If you do not have the text, fetch it with web_read first; "
                   "if that fails, try the obvious other address or a search. Begin with the text's own first words: no commentary, no report on the page.")
# HIS WORDS, NOT THE BRIDGE'S (EAR_BRIDGE_ASKED_HIS_WORDS=1, 2026-11-29, candidate B's pre-check, show-read 09:56:51): her
# first answer was short, so the bridge asked again with READ_RETRY_NOTE as the user message; the tool round then took
# THAT as "what he asked", and "from its first line" read as naming a part of the text (todo_carry.asks_for_a_part):
# the shown page was never read from the sheet and her brain wrote two verses instead. On: a tool round's `asked` is the
# last user message that is not one of the bridge's own asks. Off = today.
ASKED_HIS_WORDS = os.environ.get("EAR_BRIDGE_ASKED_HIS_WORDS", "0").strip().lower() in ("1", "true", "yes", "on")
# NO FETCH NOTE TO A BRAIN WITH NO TOOLS (2026-12-05, his 14:07 reading: "Could you read from Genesis?" came on a held
# session with tools_ok false, so the payload had no tools; READ_ASK_NOTE and then READ_RETRY_NOTE told that brain to
# "fetch it with web_read", it could not, and it wrote Genesis 1 from memory, 3,608 characters; share
# DESIGN-20261205-readings-from-a-source.md). EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS=1: (1) the retry is never sent to a
# payload with no tools; (2) a first ask to read on a turn with no tools never reaches the brain: it takes the NO_GRANT
# road, dial EAR_BRIDGE_READ_SOURCE_NO_GRANT = fetch (default, HIS RULING 14:40: "weather, reading all fine ... no local
# file access" for a non-User) | see. "fetch" = PUBLIC only: with EAR_BRIDGE_PUBLIC_FOR_NON_USER=1 the no-ID turn is offered
# the public tools (public_tools.PUBLIC: a web fetch / search, show=true of the fetched text) and the brain reads as at
# 13:57, at its judgement; with EAR_BRIDGE_READ_SOURCE=1 the bridge fetches the public text itself (the web step only).
# With neither on, the turn has no tools and "fetch" falls back to "see". "see" = one line, the established ID-only
# wording id_gate.ACT_FACE_LINE ("I need to see your face at the camera before I do that."): no fetch, no recital.
# Off = today, byte for byte.
def read_retry_needs_tools() -> bool:
    return os.environ.get("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", "0").strip().lower() in ("1", "true", "yes", "on")


def read_no_grant_road() -> str:
    v = os.environ.get("EAR_BRIDGE_READ_SOURCE_NO_GRANT", "fetch").strip().lower()
    return v if v in ("see", "fetch") else "fetch"


READ_NO_GRANT_LINE = id_gate.ACT_FACE_LINE
READ_OFFER_NOTE = " The text they mean is %s."           # reading_source: his 'from memory' takes a not-found offer
_BRIDGE_ASKS = (READ_RETRY_NOTE, tool_markup.FINAL_NOTE, runaway.NOTE, runaway.NOTE_LEAD)


def reading_turn(text: str, mem: "ConvoMemory | None" = None, reopen: bool = True) -> tuple[bool, str]:
    """(is this a reading?, a note for her system prompt). "Go on" / "continue" / "where you left off" after a reading
    continues it from the sentence after the one she stopped on; an ask to read is a reading (its own budget).
    reopen=False (b30 12-17: the resume road's own 'Go on.', not his word): a closed reading stays closed."""
    t = text or ""
    last = reading_record(mem) if mem is not None else None
    if last is None and mem is not None and GO_ON_REOPENS and reopen and _GO_ON.search(t):
        # round 38 (.101 round 37, the User): an explicit go-on reopens her last reading where she stopped, closed or
        # not - a close was hers ("for good", a new subject), and his "continue" is his word over it
        last = mem.last_reading(closed_too=True)
        if last:
            _READING_STATE.update(closed_at=0.0, why="")
            mem.reopen_reading()
            _log({"event": "reading_reopened", "title": str(last.get("title") or "")[:80]})
    if last and _GO_ON.search(t) and CONTINUE_POSITION:
        return True, position_note(last)
    if last and _GO_ON.search(t):
        note = (" You were reading aloud to them: %s They asked you to go on. You stopped right after: \"%s\" "
                "Continue reading from the very next sentence of that same text, word for word. Do not repeat "
                "what you already read, do not summarize, and do not say where you are; just read."
                % (last.get("title") or last.get("summary") or "a text", last.get("last_sentence") or ""))
        if last.get("next_sentence"):
            note += " (The sentence you were in was: \"%s\" - start with it.)" % last["next_sentence"][:300]
        return True, note
    return bool(_READ_ASK.search(t)), ""


SPEAK_CPS = float(os.environ.get("EAR_BRIDGE_SPEAK_CPS", "14"))      # her speaking rate, characters a second
SPEAK_LEAD_S = float(os.environ.get("EAR_BRIDGE_SPEAK_LEAD_S", "1.5"))  # a line's start before its first word


def aired_part(piece: str, elapsed_s: float) -> str:
    """How much of `piece` was said when it was stopped `elapsed_s` after it was handed to the voice: the voice's
    start, then SPEAK_CPS characters a second, cut back to the last sentence end (else word) inside that."""
    if sentence_yield.GATE.take_unsaid(piece):     # b30 12-19: a sentence swallowed for his voice and then dropped: none said
        return ""
    n = int(max(0.0, elapsed_s - SPEAK_LEAD_S) * SPEAK_CPS)
    if n >= len(piece):
        return piece
    head = piece[:n]
    ends = [m.end() for m in _PIECE_END.finditer(head)]
    if _clause_number_on():                  # round 17: the cut at "4." of "4.20" is not a sentence end (ttfs)
        ends = [e for e in ends if not (e < len(piece) and piece[e].isdigit() and e >= 2 and head[e - 2].isdigit())]
    if ends:
        return head[: ends[-1]].strip()
    sp = head.rfind(" ")
    return head[:sp].strip() if sp > 0 else ""


def _drop_partial_tail(text: str) -> str:
    """A reply cut by its token budget ends mid-sentence: keep it to its last sentence end."""
    t = (text or "").rstrip()
    ends = [m.end() for m in _PIECE_END.finditer(t)]
    return t[: ends[-1]] if ends and ends[-1] < len(t) else t


class Said(str):
    """What she said, and whether a stop cut it short."""
    stopped = False


GO_ON_ASK = os.environ.get("EAR_BRIDGE_GO_ON_ASK", "Shall I go on?").strip()
# A READING GOES ON BY ITSELF (cut 7, the User 2026-11-10: "pausing at Shall I go on? ... we want streaming with me getting barge priority"): a reading
# that ran into its token budget used to STOP and ask. Now, when nothing stopped it (no barge, no new turn, the cancel token unchanged, nothing
# waiting from him), she goes on through the same resume path round 17 uses after a barge (schedule_dispatch "Go on." with barge_resume), at most
# READ_AUTOGO_MAX times in a row; his barge cuts her at once as before (the token moves) and his words win over the continuation. Past the limit, or
# when the answer was empty, she asks as before. Kill: EAR_BRIDGE_READ_AUTOGO=0.
READ_AUTOGO_ON = os.environ.get("EAR_BRIDGE_READ_AUTOGO", "1").strip().lower() not in ("0", "false", "no", "off")
READ_AUTOGO_MAX = int(os.environ.get("EAR_BRIDGE_READ_AUTOGO_MAX", "6") or 6)
READ_AUTOGO_MIN_CHARS = 200
_AUTOGO: dict = {"n": 0, "at": 0.0, "next": None}

# A READING GOES ON FROM ITS OWN TEXT, NOT FROM THE MODEL'S MEMORY (cut 7, the User 2026-11-10, live on 1.0.12: "Okay. Go ahead. Read it from where you left off." and the
# barge "Go on." both made the model read Genesis again from verse 1, with the position note in the turn - measured 6 of 6 on ops). The bridge keeps the reading's
# whole reply and what was said of it; on a go-on or a barge resume it finds where the cut fell in that text and says the rest at once, with NO model call, from the
# start of the sentence she was in. When the stored text is spent (or was never stored) the model path runs as before, now with the last 400 characters said quoted in
# its note (measured: the long quote moves the model on instead of back to the start). Kill: EAR_BRIDGE_RESUME_FROM_TEXT=0.
READ_RESUME_ON = os.environ.get("EAR_BRIDGE_RESUME_FROM_TEXT", "1").strip().lower() not in ("0", "false", "no", "off")
_READ_STORE: dict = {"reply": "", "said": "", "at": 0.0, "length": False}
_SENT_END = re.compile(r"[.!?][\"')\]]*\s+")


def _norm_map(t: str) -> tuple[str, list[int]]:
    out, idx = [], []
    for i, ch in enumerate(t.lower()):
        if ch.isalnum():
            out.append(ch)
            idx.append(i)
    return "".join(out), idx


def resume_rest(store: dict | None = None, now: float | None = None) -> str:
    """What is left of the stored reading after what was said, from the start of the sentence she was in; "" = nothing stored, no match, or the text is spent."""
    st = _READ_STORE if store is None else store
    reply, said = str(st.get("reply") or ""), str(st.get("said") or "")
    if not READ_RESUME_ON or not reply or not said or (time.time() if now is None else now) - float(st.get("at") or 0) > 1800:
        return ""
    nr, ir = _norm_map(reply)
    ns, _ = _norm_map(said)
    tail = ns[-80:]
    if len(tail) < 20:
        return ""
    pos = nr.rfind(tail)
    if pos < 0:
        return ""
    end = pos + len(tail)
    cut = ir[end - 1] + 1                                   # in `reply`, just after the last letter said
    if str(said).rstrip()[-1:] in ".!?\"')]":                 # she had said the sentence's end: take its punctuation too
        while cut < len(reply) and reply[cut] in ".!?\"')]":
            cut += 1
    head = reply[:cut]
    start = 0 if not head.strip() else cut
    if head.rstrip() and head.rstrip()[-1] not in ".!?\"')]":
        ends = list(_SENT_END.finditer(head))
        start = ends[-1].end() if ends else 0              # cut inside a sentence: say that sentence again from its start
    rest = reply[start:].strip()
    return rest if len(rest) >= 40 else ""


# A STORE CUT SHORT BY THE CUT (2026-12-03, foreman 02; found by the ci-skip triage's resume test): a cut stops her
# brain's stream, so a typed reading cut early keeps only what had arrived (about 350 characters in the test); the go-on
# said that and the reading just ended. Such a store (the stream stopped with no finish_reason of its own) is marked
# `short` and read as a budget cut: the stored rest is said, then go_on_by_herself queues one more go-on, which finds the
# store spent and continues by the model path with the quoted tail (the 11-10 design), under the same go-on limit.
# A shown page (finish_reason "stop": the whole page is stored) and a finished reply are never short.
# Kill: EAR_BRIDGE_READ_SHORT_GOON=0.
READ_SHORT_GOON = os.environ.get("EAR_BRIDGE_READ_SHORT_GOON", "1").strip().lower() not in ("0", "false", "no", "off")


def cut_short(stopped: bool, finish_reason, det: bool) -> bool:
    """Was this reading's stored text cut short by the cut (its stream stopped before her brain finished)?"""
    return bool(READ_SHORT_GOON and stopped and not det and finish_reason not in ("stop", "length"))


def note_reading_store(reply: str, said: str, *, det: bool, length: bool, now: float | None = None,
                       short: bool = False) -> None:
    """Keep this reading for the next go-on: a fresh reading (or a model-made continuation) replaces the store; a continuation made from the store adds what it said (and keeps the store's `short`)."""
    if not READ_RESUME_ON or not str(said or "").strip():
        return
    t = time.time() if now is None else now
    if det and _READ_STORE.get("reply"):
        _READ_STORE.update(said=(str(_READ_STORE.get("said") or "") + " " + str(said)).strip(), at=t, length=bool(length))
    else:
        reply = str(reply or said)
        if short and not re.search(r"[.!?][\"')\]]*\s*$", reply):
            # the stream stopped mid-sentence: the store ends at its last whole sentence, so the stored rest ends clean
            # and the model path, not a fragment, picks up after it
            ends = list(_SENT_END.finditer(reply))
            reply = reply[:ends[-1].end()].rstrip() if ends else reply
        _READ_STORE.update(reply=reply, said=str(said), at=t, length=bool(length), short=bool(short))


def quoted_tail_note() -> str:
    """The fallback's extra words: the last 400 characters said, quoted, when the model must continue (the stored text is spent)."""
    said = str(_READ_STORE.get("said") or "").strip()
    if not READ_RESUME_ON or len(said) < 60:
        return ""
    return (" Already read aloud: <<<%s>>> Your answer must begin with the very next sentence of the same text, the one right after the passage above. "
            "Never start over and never repeat any of it." % said[-400:])


def resume_no_tools(env=None) -> bool:
    """EAR_BRIDGE_RESUME_NO_TOOLS=1: round 17's rule, a resume she makes by herself carries no tools (and no note naming
    one). Default 0 = build 23: the resume keeps the tools of the turn it goes on with. Read per turn."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_RESUME_NO_TOOLS", "0")).strip().lower() in ("1", "true", "yes", "on")


def go_on_by_herself(spoken_user: str, meta: dict, level: str, token: int, said: str) -> bool:
    """True when the reading will go on by itself (the continuation is queued for `_finish_dispatch`); False = ask "Shall I go on?" as before."""
    if not READ_AUTOGO_ON or not asr_barge.on():
        return False
    if _cancel_token != token or _pending or len(str(said or "").strip()) < READ_AUTOGO_MIN_CHARS:
        return False
    now = time.time()
    is_go = bool(_GO_ON.search(spoken_user or ""))
    n = (int(_AUTOGO["n"]) + 1) if (is_go and now - float(_AUTOGO["at"]) < 600) else 1
    if n > READ_AUTOGO_MAX:
        _AUTOGO.update(n=0, at=now, next=None)
        return False
    keep = {k: v for k, v in (meta or {}).items() if k not in ("barge_resume", "resume_level")}
    _AUTOGO.update(n=n, at=now, next=(asr_barge.RESUME_TEXT, {**keep, "barge_resume": True, "resume_level": level or ""}, token))
    _log({"event": "read_autogo", "n": n, "of": READ_AUTOGO_MAX, "chars": len(str(said or ""))})
    return True


def _skill_budget_on() -> bool:
    """(CRISSA_SKILL_SPOKEN_BUDGET, default 1; 0 = skill_one_line cuts every look-up turn's answer to its first line, as before)."""
    return str(os.environ.get("CRISSA_SKILL_SPOKEN_BUDGET", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _skill_asks_on() -> bool:
    """(CRISSA_SKILL_ASKS_SPOKEN, default 1; 0 = a steps-carried turn's answer is cut to its first line even when it asks the User something)."""
    return str(os.environ.get("CRISSA_SKILL_ASKS_SPOKEN", "1")).strip().lower() not in ("0", "false", "no", "off", "")


def _ends_by_asking(text: str) -> bool:
    """True when the answer asks the User something: one of its sentences is a question (a question mark that closes a sentence), its
    own shape, no word list. (12-24 20:0x, the fenced rehearsal skills-q-2: 'Is that right, and who is it for? Once you confirm, I will
    make it.' ends in a statement and was still cut to 'Before I set it up.'; the question need not be the LAST sentence.)"""
    return bool(re.search(r"\?[\"'\u201d\u2019)\]]*(?:\s|$)", str(text or "").strip()))


def skill_one_line(reply, meta: dict, show=None, clause: str = ""):
    """(build 25, CRISSA_SKILLS; Grok's review fix 8) an answer on a turn that carried a skill's steps, or that looked a
    skill up, is never read out at length: her first sentence is said and the rest goes on her sheet (unless this turn
    already put a page up: then it is only dropped from speech). Keeps the answer's kind (after a tool or not)."""
    text = str(reply or "")
    dropped = False
    if clause:
        # demo cases 12-04: her model opened its answer with a repeat of the lead-in already on the air, so the first
        # sentence (the one spoken) was the lead-in and the facts went to the sheet. That sentence is dropped first.
        _head, _tail = skills.one_line(text)
        _f = lambda t: re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()     # noqa: E731
        if _tail and _f(_head) == _f(clause):
            text, dropped = _tail, True
    if (_skill_budget_on() and meta.get("skill_read") and not meta.get("skill_note")
            and own_tools.within_spoken_budget(text, own_tools.AT_LENGTH_FACTOR)):
        # b30 12-18 (a live take): the rule keeps a skill's STEPS from being read aloud at length. An answer within the spoken-length
        # budget on a turn that only looked a skill up is not at length: the summary the User asked to hear is spoken whole.
        if not dropped:
            return reply
        return AfterTool(text) if getattr(reply, "after_tool", False) else text
    if (_skill_asks_on() and meta.get("skill_note") and own_tools.within_spoken_budget(text, own_tools.AT_LENGTH_FACTOR)
            and _ends_by_asking(text)):
        # b31 12-24 (rehearsal): what Crissa ASKS the User is always spoken. A steps-carried answer within the spoken budget that
        # ends by asking was cut to "Before I set it up." and the question went to the sheet: said whole, as a look-up turn's is.
        _log({"event": "skill_question_kept", "skill": meta.get("skill_note") or "", "words": len(text.split())})
        if not dropped:
            return reply
        return AfterTool(text) if getattr(reply, "after_tool", False) else text
    line, rest = skills.one_line(text)
    if not rest:
        if not dropped:
            return reply
        return AfterTool(line) if getattr(reply, "after_tool", False) else line
    res = ""
    if not meta.get("page_shown"):
        title = ("Skill: %s" % meta["skill_note"]) if meta.get("skill_note") else display_truth.skills_title()
        res = (show or (lambda t, x: display_call.show_document(DISPLAY_TOOL_URL, t, x)))(title, rest)
    _log({"event": "skill_one_line", "skill": meta.get("skill_note") or "", "looked_up": bool(meta.get("skill_read")),
          "said": line[:120], "rest_chars": len(rest), "shown": str(res)[:80]})
    return AfterTool(line) if getattr(reply, "after_tool", False) else line


class StreamReader:
    """Reads a long answer aloud while the rest of it is still arriving (round 14). One per turn.

    feed(buf, tool_seen) runs on the stream's thread with everything received so far; clause_said(clause) runs once
    her first clause has been said. It engages only when both hold and the answer past the clause has READ_ENGAGE
    characters - never after a tool event (an after-tool answer has its own path), never once close() has been called.
    finish() marks the end of the stream; join() waits for the last piece. A moved cancel token (a vocative, a stop)
    ends it between pieces; the piece on the air is stopped by the same abort that moved the token."""

    def __init__(self, speak, token_ok, *, engage=None, first=None, chunk=None, limit=None, arm=None):
        self._speak = speak
        self._token_ok = token_ok
        self._arm = arm                       # (EAR_BRIDGE_PRESPEAK_PIECES) arm(cur, nxt, t0): prespeak the next piece
        self._want: dict = {}                 # (opus 11-27) {pos: raw text armed for the piece starting there}
        self.engage_at = READ_ENGAGE if engage is None else engage
        self.first = READ_FIRST if first is None else first
        self.chunk = READ_CHUNK if chunk is None else chunk
        self.limit = SPEAK_CHARS if limit is None else limit
        self._cv = threading.Condition()
        self._buf = ""
        self._clause: str | None = None
        self._said_clause = False
        self._tool = False
        self._done = False
        self._cut_tail = False
        self._closed = False
        self.engaged = False
        self.capped = False
        self.stopped = False
        self.pieces: list[str] = []
        self.first_piece_at: float | None = None
        self._thread: threading.Thread | None = None
        self.title_cb = None                  # round 15: the reading's title for the ear's cancel record
        self._pace_at = None                  # (way 2 A, EAR_BRIDGE_PACE) (start, end, t) of the piece on the air, in rest offsets
        self.blocked = None                   # (build 25, CRISSA_SKILLS) a callable: True = this answer is never read as it streams

    def feed(self, buf: str, tool_seen: bool = False) -> None:
        with self._cv:
            self._buf = buf or ""
            self._tool = self._tool or bool(tool_seen)
            self._maybe_engage()
            self._cv.notify_all()

    def prefer_first(self, text: str) -> None:
        """(opus 11-27, the 1.0.21 gate's door case: round 26 armed the whole rest, 631 characters, cut on the finished
        reply; the reader, engaged before its stream was marked done, cut 522 + 108 and the prespoken piece was thrown away
        for a 2.75 s pause) the text armed elsewhere for this reading's first piece: said exactly, when the stream has it."""
        with self._cv:
            if text and text.strip():
                self._want[0] = text.strip()
            self._cv.notify_all()

    def _wanted(self, rest: str, pos: int):   # under the lock: (piece, npos) for an armed piece the stream now holds
        want = self._want.get(pos)
        if not want:
            return None
        if sentence_ends_on():
            lc = _load_chunk(self.chunk)
            if lc != self.chunk and len(want) > max(lc, 1):
                # (b26 12-06, R2) the load is known now: an armed piece is dropped ONLY when the loaded cutter would cut something else at this
                # pos (a piece prepared before the load was known). One the loaded cutter cuts the same way (a 400-char sentence armed under
                # load) is said as armed, its prespoken voice kept; no reading_recut. pos never moves, so nothing is skipped or said twice.
                try:
                    cut, _np = next_reading_piece(rest, pos, target=(self.first if not self.pieces else self.chunk), chunk=self.chunk, done=self._done)
                except Exception:  # noqa: BLE001 - unknown: keep what was armed
                    cut = None
                if cut is not None and _words_key(cut) != _words_key(want):
                    self._want.pop(pos, None)
                    _log({"event": "reading_recut", "pos": pos, "dropped_chars": len(want), "load_chunk": lc, "recut_chars": len(cut)})
                    return None
        tail = rest[pos:]
        s = tail.lstrip()
        if s.startswith(want) and (len(s) == len(want) or not s[len(want)].isalnum()):
            return want, pos + (len(tail) - len(s)) + len(want)
        # (opus 11-27, the fix re-run's door case: armed 744 characters, the stream's rest said the same in 743, one
        # character of spacing / punctuation apart) the same WORDS at a sentence end of the stream: the armed text is said
        # (its prespoken voice is used), and the reading carries on after that sentence end
        key = _words_key(want)
        if not key:
            return None
        lim = len(s) if self._done else min(len(s), len(want) + 80)
        ends = [m.end() for m in _PIECE_END.finditer(s[:lim])] + ([len(s)] if self._done else [])
        for e in ends:
            k = _words_key(s[:e])
            if k == key:
                return want, pos + (len(tail) - len(s)) + e
            if len(k) > len(key):
                break
        return None

    def clause_said(self, clause: str) -> None:
        with self._cv:
            self._clause = clause
            self._said_clause = True
            self._maybe_engage()
            self._cv.notify_all()

    def _maybe_engage(self) -> None:          # under the lock
        if (self.engaged or self._closed or self._tool or not self._said_clause or not READ_STREAM
                or self.chunk <= 0 or len(_reading_rest(self._buf, self._clause)) < self.engage_at):
            return
        if self.blocked is not None and self.blocked():
            return                            # build 25: a skill's turn says one line and shows the rest
        self.engaged = True
        _log({"event": "reading_start", "chars_so_far": len(self._buf), "chunk": self.chunk})
        if self.title_cb is not None:
            try:
                self.title_cb(self._buf)
            except Exception:  # noqa: BLE001 - naming it is a help, never a failure
                pass
        self._thread = threading.Thread(target=self._run_counted, name="reading", daemon=True)
        self._thread.start()

    def close(self) -> bool:
        """No engagement after this; True when this answer is being read."""
        with self._cv:
            self._closed = True
            return self.engaged

    def finish(self, buf: str | None = None, cut_tail: bool = False) -> None:
        """The stream ended; cut_tail: it ended on its token budget, so its last, unfinished sentence is not read."""
        with self._cv:
            if buf is not None:
                self._buf = buf
            self._cut_tail = bool(cut_tail)
            self._done = True
            self._cv.notify_all()

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def said(self) -> str:
        return " ".join(self.pieces)

    def pace_unsaid(self, rate: float = 15.0):
        """(way 2 A, EAR_BRIDGE_PACE, pace.py) characters of the answer written but not yet said, estimated from the piece
        on the air and her speaking rate (never past that piece's end); None when the answer is not being read as it
        streams (not engaged, stopped, closed by a tool), so nothing ever waits on it."""
        with self._cv:
            if not self.engaged or self.stopped or self._tool or self.capped:
                return None
            rest = len(self._rest_now())
            at = self._pace_at
            if at is None:
                return rest
            a, b, t = at
            said = a + min(b - a, max(0.0, (time.time() - t) * float(rate)))
            return max(0, int(rest - said))

    def _rest_now(self) -> str:                # under the lock: the answer past her clause, as _run reads it
        rest = _reading_rest(self._buf, self._clause)
        if self._done and self._cut_tail:
            rest = _drop_partial_tail(rest)
        return rest

    def _arm_next(self, cur: str, pos: int, used: int, t0: float, over: threading.Event) -> bool:
        """(EAR_BRIDGE_PRESPEAK_PIECES) while `cur` is said: once the piece after it is FINAL (the stream ended, or more
        than a whole piece is already there, so _run will cut the very same text), arm it for prespeak. Gives up when
        `cur` ends, the turn moves or the answer has no next piece. True when armed."""
        nxt = None
        with self._cv:
            while not over.is_set() and self._token_ok():
                rest = self._rest_now()
                tail = rest[pos:].lstrip()
                if self._done or len(tail) > self.chunk:
                    nxt, _ = next_reading_piece(rest, pos, target=self.chunk, chunk=self.chunk, done=self._done)
                    if nxt and nxt.strip():
                        self._want[pos] = nxt.strip()      # (opus 11-27) _run says exactly this, even once the stream ends
                    break
                self._cv.wait(0.25)
        nxt = _piece_clean(nxt) if nxt else ""
        if not nxt or used + len(nxt) > self.limit or over.is_set():
            return False
        return bool(self._arm(cur, nxt, t0))

    def _run_counted(self) -> None:
        """(build 30, held_act) while this answer is read piece by piece, words judged to her are taken at her next sentence end."""
        held_act.reader_on(+1)
        try:
            self._run()
        finally:
            held_act.reader_on(-1)

    def _run(self) -> None:
        pos, total = 0, 0
        while True:
            with self._cv:
                while True:
                    if not self._token_ok():
                        self.stopped = True
                        return
                    rest = _reading_rest(self._buf, self._clause)
                    if self._done and self._cut_tail:
                        rest = _drop_partial_tail(rest)
                    got = self._wanted(rest, pos)
                    if got is not None:
                        piece, npos = got      # (opus 11-27) the armed piece, exactly: its prespoken voice is used
                        break
                    piece, npos = next_reading_piece(rest, pos, target=self.first if not self.pieces else self.chunk,
                                                     chunk=self.chunk, done=self._done)
                    if piece is not None or self._done:
                        break
                    self._cv.wait(0.25)
            if piece is None:
                return
            _pace_from = pos                  # (way 2 A) where this piece starts in the answer, for pace_unsaid
            pos = npos
            piece = _piece_clean(piece)
            if not piece:
                continue
            if total + len(piece) > self.limit:
                self.capped = True
                _log({"event": "reading_cap", "said": total, "limit": self.limit})
                return
            if not self._token_ok():
                self.stopped = True
                return
            if self.first_piece_at is None:
                self.first_piece_at = time.time()
            t_piece = time.time()
            playing = threading.Event()
            if self._arm is not None and prespeak_pieces_on():
                # (opus 11-27, the 1.0.20 gate: every later piece of a STREAMED reading paused 2.2-2.75 s, as none was
                # prespoken; only speak_long armed its next piece) the next piece is armed once it is final in the stream
                threading.Thread(target=self._arm_next, args=(piece, pos, total + len(piece), t_piece, playing),
                                 daemon=True, name="prespeak-next").start()
            self._pace_at = (_pace_from, npos, time.time())    # (way 2 A) the piece on the air from now
            try:
                self._speak(piece)
            finally:
                playing.set()
            if not self._token_ok():
                # stopped during this piece (round 15): keep only what was said, for "go on"
                aired = held_act.aired_override(piece)       # (build 30) stopped by held_act at a sentence end: exactly that
                if aired is None:
                    aired = aired_part(piece, time.time() - t_piece)
                if aired:
                    self.pieces.append(aired)
                try:
                    with self._cv:
                        _cur_rest = self._rest_now()
                    _collect_remaining_unsents(_cur_rest, pos, chunk=self.chunk)
                except Exception:  # noqa: BLE001
                    pass
                self.stopped = True
                return
            self.pieces.append(piece)
            total += len(piece)


def prespeak_pieces_on() -> bool:
    """(opus 11-27, case 8: a 200-word answer paused 2.65-3.13 s between its pieces, each piece's process spawned only when
    the one before it returned, about 1 s of it the voice's first audio) EAR_BRIDGE_PRESPEAK_PIECES=1: every piece of a
    long answer (speak_long) is prespoken while the piece before it plays, as round 26 does for the rest after her first
    clause (prespeak.py: started once that piece is on the air, played when it ends; a stop or a new turn kills it unheard).
    Off = today (one after another)."""
    return prespeak.on() and str(os.environ.get("EAR_BRIDGE_PRESPEAK_PIECES", "0")).strip().lower() in ("1", "on", "true", "yes")


def _arm_next_piece(cur: str, nxt: str, t0: float, token: int, pin: str, wait_s: float = prespeak.WAIT_AIR_S,
                    sleep=time.sleep) -> bool:
    """(EAR_BRIDGE_PRESPEAK_PIECES) arm `nxt` for prespeak once `cur`'s own line has started in this turn (at or after t0);
    gives up after wait_s or on a new turn. True when armed."""
    end = time.time() + wait_s
    while time.time() < end and _cancel_token == token:
        if clause_line_start(cur, t0) is not None:
            prespeak.PRE.arm(spoken_form(nxt), token, lambda: clause_line_start(cur, t0),
                             spawn=lambda txt: _spawn_speak(txt, pin), air_at=_mouth_air_at,
                             token_now=lambda: _cancel_token, log=_log,
                             held=lambda: clause_line_held(cur))   # E3 fix 1: the wait covers a held start
            return True
        sleep(0.05)
    return False


def read_armed_exact_on() -> bool:
    """(12-15, EAR_BRIDGE_READ_ARMED_EXACT, default on) speak_long says the piece it armed for prespeak, not a re-cut of it. Off = today."""
    return str(os.environ.get("EAR_BRIDGE_READ_ARMED_EXACT", "1")).strip().lower() not in ("0", "off", "false", "no")


def speak_long(text: str, *, voice: str | None = None, chalk_title: str = "crissa", skip_quiet: bool = False) -> "Said":
    """speak_blocking for an answer of any length (round 14): longer than READ_CHUNK it is said a piece at a time, each
    ending on a sentence, up to SPEAK_CHARS in all; a vocative between pieces stops the rest. Returns what she said (for
    her history); stopped mid-piece, only the part that was said (round 15, aired_part) and .stopped is set."""
    t = (text or "").strip()
    if not t:
        return Said("")
    token = _cancel_token
    if READ_CHUNK <= 0 or len(t) <= READ_CHUNK:
        t0 = time.time()
        speak_blocking(t, voice=voice, chalk_title=chalk_title, skip_quiet=skip_quiet)
        if _cancel_token != token:
            _ov = held_act.aired_override(t)          # (build 30) stopped by held_act at a sentence end: exactly that
            out = Said(_ov if _ov is not None else aired_part(t, time.time() - t0))
            out.stopped = True
            return out
        return Said(t)
    pos, total, said, stopped = 0, 0, [], False
    pin = (voice or CRISSA_VOICE).strip() or CRISSA_VOICE
    _READ_DOWN["token"] = token
    down = bool(_READ_DOWN["want"]) and not typed_turn.TURN.text_only(token)    # (item 15) a shown reading, view "down"
    last_glance = time.time()
    armed = None                     # (12-15) (pos, piece, next pos): the piece handed to prespeak, said exactly when its turn comes
    while True:
        if armed is not None and armed[0] == pos and read_armed_exact_on():
            # the cut is a function of the load (a smaller chunk when the card is contested): re-cut after the arm it would differ from the prespoken text,
            # the prespoken voice would be thrown away and the rest re-split (run 4, 08:53: a 471-char piece became 187 + 111 + 171, 6.8 s of silence)
            piece, pos = armed[1], armed[2]
        else:
            piece, pos = next_reading_piece(t, pos, target=READ_CHUNK, chunk=READ_CHUNK, done=True)
        armed = None
        if piece is None:
            break
        if total + len(piece) > SPEAK_CHARS:
            _log({"event": "reading_cap", "said": total, "limit": SPEAK_CHARS})
            break
        if _cancel_token != token:
            stopped = True
            break
        down = down and read_down(True)       # held on her working film (again after a glance): this piece is a voice-over
        t0 = time.time()
        if prespeak_pieces_on():
            # (opus 11-27, case 8) the NEXT piece's house-speak starts once this one is on the air: its voice's first audio
            # (about 1 s) is made while she speaks this piece, and it plays the moment this one ends (the speech lock)
            nxt, _npos = next_reading_piece(t, pos, target=READ_CHUNK, chunk=READ_CHUNK, done=True)
            if nxt is not None and total + len(piece) + len(nxt) <= SPEAK_CHARS:
                armed = (pos, nxt, _npos)
                # armed only once THIS piece's own line has started: speak_blocking's take of a prespoken process bumps
                # prespeak's generation, which would cancel an arm made before it (case 8 run long8-four: 0 of 2 armed)
                threading.Thread(target=_arm_next_piece, args=(piece, nxt, t0, token, pin), daemon=True,
                                 name="prespeak-next").start()
        speak_blocking(piece, voice=voice, chalk_title=chalk_title, skip_quiet=skip_quiet if not said else True)
        if _cancel_token != token:
            aired = held_act.aired_override(piece)    # (build 30) stopped by held_act at a sentence end: exactly that
            if aired is None:
                aired = aired_part(piece, time.time() - t0)
            if aired:
                said.append(aired)
            try:
                _collect_remaining_unsents(t, pos, chunk=READ_CHUNK)
            except Exception:  # noqa: BLE001
                pass
            stopped = True
            break
        said.append(piece)
        total += len(piece)
        if (down and READ_GLANCE_S > 0 and _PARA_BREAK.match(t[pos:].lstrip(" \t"))
                and (time.time() - last_glance) >= READ_GLANCE_EVERY_S):
            read_down(False, "paragraph end")     # optional occasional glance up, never at every paragraph
            time.sleep(READ_GLANCE_S)
            last_glance = time.time()
    read_down(False, "his stop" if stopped else "the reading's end")     # (item 15) up through the plate; a no-op when not held
    _log({"event": "speak_pieces", "chars": len(t), "pieces": len(said), "said": sum(len(x) for x in said),
          "stopped": stopped})
    out = Said(" ".join(said))
    out.stopped = stopped
    return out


OWNER_LEVELS = ("bau", "allow", "legacy", "soft")


def _history_said(said: str, *, reading: bool, msg_chars: int, stopped: bool = False) -> str:
    """What goes in her history for a reply: clipped; a reading keeps its opening and where she stopped."""
    t = " ".join((said or "").split())
    clean = prompt_clean_on()                    # 2026-11-29: her own long answer is not a text she READ
    stop_note = "the User stopped her here" if stopped else ("it ends here" if clean else "she stopped here")
    if len(t) <= msg_chars:
        return t + (" [%s]" % stop_note if reading and stopped else "")
    if reading:
        half = max(80, msg_chars // 2)
        head, tail = t[:half], t[-half:]
        head = head[: head.rfind(" ")] if " " in head else head
        tail = tail[tail.find(" ") + 1:] if " " in tail else tail
        return ("%s ... [%s: %d characters; %s:] ... %s" % (head, "said aloud" if clean else "read aloud", len(t),
                                                             stop_note, tail)).strip()
    cut = t[:msg_chars]
    return (cut[: cut.rfind(" ")] if " " in cut else cut) + " ..."


def _opening(text: str, n: int = 220) -> str:
    """The start of a reading - where she names it - to the first sentence end after 40 characters, at most n."""
    t = " ".join((text or "").split())[: n + 40]
    for m in _PIECE_END.finditer(t):
        if m.end() >= 40:
            return t[: m.end()]
    return t[:n]


def _last_sentence(text: str, n: int = 300) -> str:
    t = " ".join((text or "").split())
    ends = [m.end() for m in _PIECE_END.finditer(t)]
    if len(ends) >= 2:
        t = t[ends[-2]:].strip()
    return t[-n:]


class ConvoMemory:
    """The owner's last few exchanges, for an endpoint that keeps no conversation of its own (round 14). Round 15: a
    reading is also kept as its opening (its title) and the last sentence she said, stopped or not, for "go on"."""

    def __init__(self, turns: int | None = None, idle_s: float | None = None, msg_chars: int | None = None):
        self.turns = HISTORY_TURNS if turns is None else turns
        self.idle_s = HISTORY_IDLE_S if idle_s is None else idle_s
        self.msg_chars = HISTORY_MSG_CHARS if msg_chars is None else msg_chars
        self._items: list[tuple[float, str, str, dict | None]] = []
        self._lock = threading.Lock()

    def _expire(self, now: float) -> None:
        if self._items and now - self._items[-1][0] > self.idle_s:
            self._items.clear()

    def add(self, user: str, said: str, *, reading: bool = False, stopped: bool = False, opening: str = "",
            now: float | None = None) -> None:
        u, a = " ".join((user or "").split()), (said or "").strip()
        if not u or not a or self.turns <= 0:
            return
        now = time.time() if now is None else now
        u = u if len(u) <= self.msg_chars else u[: self.msg_chars] + " ..."
        summ = _history_said(a, reading=reading, msg_chars=self.msg_chars, stopped=stopped)
        if HISTORY_TOOL_MARK:
            # 2026-11-29: the record of her tools rides on HIS side of the exchange, never inside her own words
            rec = own_tools.turn_record()
            u = (u + " " + rec) if rec else u
        else:
            summ += own_tools.turn_note()             # cut 15: "[What I did this turn: display: shown ...]"
        # the field names the ear's cancel record uses (round 15: title / last_sentence / summary)
        info = ({"title": opening or _opening(a), "last_sentence": _last_sentence(a), "summary": summ,
                 "stopped": bool(stopped), "ts": now, "source": "memory"} if reading else None)
        with self._lock:
            self._expire(now)
            self._items.append((now, u, summ, info))
            del self._items[: -self.turns]

    def messages(self, now: float | None = None, brief_reading: bool = False) -> list[dict]:
        """The exchanges as chat messages. brief_reading (round 17, a continue turn): a reading is one line - what it
        was and the few words she stopped after - never its text."""
        now = time.time() if now is None else now
        with self._lock:
            self._expire(now)
            out: list[dict] = []
            for _, u, a, info in self._items:
                if brief_reading and info and not info.get("closed"):
                    a = '[I was reading %s aloud; %s just after the words "...%s".]' % (
                        _short_title(info.get("title")) or "something",
                        "the User stopped me" if info.get("stopped") else "I stopped",
                        _tail_words(info.get("last_sentence") or ""))
                out += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
            return out

    def last_reading(self, now: float | None = None, closed_too: bool = False) -> dict | None:
        """The newest reading still remembered: {"title", "last_sentence", "summary", "stopped", "ts"}, or None.
        closed_too (round 38): a closed one too (an explicit go-on reopens it)."""
        now = time.time() if now is None else now
        with self._lock:
            self._expire(now)
            for item in reversed(self._items):
                if item[3]:
                    return None if (item[3].get("closed") and not closed_too) else dict(item[3])
            return None

    def reopen_reading(self) -> None:
        """Round 38: the last reading is open again (an explicit go-on); its line says so no longer."""
        with self._lock:
            for i in range(len(self._items) - 1, -1, -1):
                ts, u, a, info = self._items[i]
                if info:
                    if info.get("closed"):
                        self._items[i] = (ts, u, "[I was reading %s aloud.]" % (_short_title(info.get("title"))
                                                                                or "something"),
                                          {k: v for k, v in info.items() if k != "closed"})
                    return

    def has_reading(self, now: float | None = None) -> bool:
        """Does her history hold a reading, open or closed?"""
        now = time.time() if now is None else now
        with self._lock:
            self._expire(now)
            return any(item[3] for item in self._items)

    def close_reading(self) -> None:
        """Round 16: every reading in her history becomes one closed line - what it was, and that it is closed - so
        the model has no text of it to carry on from."""
        with self._lock:
            for i, (ts, u, a, info) in enumerate(self._items):
                if info and not info.get("closed"):
                    info = dict(info, closed=True)
                    self._items[i] = (ts, u, "[I was reading %s aloud; that reading is closed.]"
                                      % (_short_title(info.get("title")) or "something"), info)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

_CONVO = ConvoMemory()


def history_for(level: str, gw: dict, brief_reading: bool = False) -> list[dict]:
    """The owner's recent exchanges for this turn: only when the endpoint keeps none itself (no session header), only
    on an owner's turn, and never for a guest. brief_reading: a continue turn's view (CONTINUE_POSITION)."""
    if not HISTORY or level not in OWNER_LEVELS or str((gw or {}).get("session_header") or "").strip():
        return []
    return _CONVO.messages(brief_reading=brief_reading) if brief_reading else _CONVO.messages()


def typed_turn_start(text: str, by: str = "typed", *, speak: bool = True, presence: dict | None = None,
                     wait_s: float | None = None) -> tuple[int, dict]:
    """B3, ONE ROAD FOR A TURN: a typed line is her turn on this bridge's own path (dispatch: the same brain, tools,
    history and memory as a heard turn), skipping only the sound gates. Who typed it: typed_turn.level_for (95's (B)).
    speak False = the reply comes back as text, nothing voiced. Returns (http code, body); waits for her reply."""
    global _dispatch_busy
    text = str(text or "").strip()[:2000]
    if not text:
        return 400, {"ok": False, "error": "text required"}
    if not typed_turn.by_allowed(by):         # R1: only the desk's own text boxes; nothing dispatched
        _log({"event": "typed_turn_refused", "by": str(by)[:40]})
        return 400, {"ok": False, "sent": False, "error": "not a caller of this road"}
    _ms, _ms_line = _mid_swap_check("typed_turn", by=by)
    if _ms is not None:                       # (build 31, G3) mid-swap: run local privacy close first, then text notice only (no voice while brain starts)
        _closed = False
        if privacy_calls.on() and privacy_calls.close_heard(text):
            _pres = presence
            if _pres is None:
                try:
                    _pres = _get(PRESENCE, timeout=1.5)
                except Exception:  # noqa: BLE001
                    _pres = {"headcount": None, "people": [], "error": "presence_down"}
            _d = typed_turn.decide(_pres, id_gate.gating())
            _closed = bool(privacy_heard(text, is_user=(_d.get("level") in USER_LEVELS)))
        _log({"event": "typed_turn_mid_swap", "phase": _ms["phase"], "target": _ms["target"], "by": by[:40], "spoken": False,
              **({"closed_documents": True} if _closed else {})})
        return 200, {"ok": True, "sent": False, "switching": True, "spoken": False, "phase": _ms["phase"],
                     "target": _ms["target"], "reply": _ms_line, "note": _ms_line, "speak": False, "road": "mid_swap",
                     **({"closed_documents": True} if _closed else {})}
    typed_turn.TURN.hunt_t0 = None            # build 26: set again only if THIS line's desk look runs (typed_hunt)
    if presence is None:
        try:
            presence = _get(PRESENCE, timeout=1.5)
        except Exception:
            presence = {"headcount": None, "people": [], "error": "presence_down"}
    d = typed_turn.decide(presence, id_gate.gating())
    _export_proof_world_check(presence)                              # day-end / screen lock end the camera-less proof before it is read
    d = typed_turn.no_camera_adjust(d, presence, id_gate.mode())     # 12-27 S86 (CRISSA_EXPORT_NO_CAMERA): no camera = a guest until the password was given
    if typed_turn.wants_hunt(d, id_gate.gating(), presence):
        if typed_turn.HUNT.running:            # one hunt at a time: this line waits for its answer, nothing is sent
            _log({"event": "typed_turn_hunt_busy", "by": by[:40]})
            return 409, {"ok": False, "busy": True, "hunting": True, "note": typed_turn.HUNT_NOTE}
        if not typed_turn.HUNT.cooling():      # an empty hunt in the last minute: the verdict straight from presence
            d, presence = typed_hunt(presence, by)
            if d.get("hunting"):
                _log({"event": "typed_turn_hunt_busy", "by": by[:40]})
                return 409, {"ok": False, "busy": True, "hunting": True, "note": typed_turn.HUNT_NOTE}
        else:
            _log({"event": "typed_turn_hunt_cooling", "by": by[:40]})
    level = d["level"]
    if level == "look":                       # EAR_BRIDGE_TYPED_NOFACE=look: no face under Secure: nothing is sent
        _log({"event": "typed_turn_look", "chars": len(text), "hc": presence.get("headcount")})
        return 200, {"ok": False, "sent": False, "look": True, "note": typed_turn.LOOK_NOTE}
    smeta = {"person_id": "", "stamp": {}, "typed": True, "by": by}
    strike = None
    _traps = guest_traps.on()
    _hunt_t0 = typed_turn.TURN.hunt_t0 if _traps else None
    _face = (lambda: guest_face(_hunt_t0)) if _traps else None
    visitor = False
    if d["strike"]:                           # Secure, no face: an intrusion strike (his words: "intrusion defense")
        strike = secure_denial_strike(text, "typed: no face at the camera (by %s)" % by[:40], smeta, presence,
                                      face=_face)
        visitor = _traps and visitor_flash(strike)
    if level not in ("bau", "allow", "legacy"):
        try:
            from .house_commands import match_control
            cmd_m = match_control(text)
        except Exception:  # noqa: BLE001
            cmd_m = None
        if cmd_m:                             # a gated command typed by a guest: refused, a strike, as the spoken road
            if strike is None:
                strike = secure_denial_strike(text, str(cmd_m.get("cmd") or ""), smeta, presence, face=_face)
                visitor = _traps and visitor_flash(strike)
            _log({"event": "typed_cmd_denied", "cmd": cmd_m.get("cmd"), "level": level, "intrusion": strike})
            return 200, {"ok": True, "sent": False, "denied": True, "level": level, "reply": "",
                         "note": guest_traps.VISITOR_LINE if visitor else "Only the User can run house commands.",
                         "intrusion": strike}
    if read_from_here.on() and read_from_here.stops_on() and read_from_here.words(text):
        _read_here_stop_first(by)                 # b30 12-18: a command: she stops now, then reads from that spot
    with _dispatch_lock:
        if _dispatch_busy:
            # b30 12-18: a refused line is on record (a click that met her answer was lost with no row before)
            _log({"event": "typed_turn_busy", "by": by[:40], "chars": len(text),
                  "read_from_here": bool(read_from_here.words(text))})
            return 409, {"ok": False, "busy": True, "note": "She is answering. Send again in a moment."}
        _dispatch_busy = True
        typed_turn.TURN.begin(_cancel_token, speak)
        _reply_begin()
        if speak:
            _ff_turn(True)                        # (her face first) a voiced typed ask is a turn like a spoken one
        asr_barge.AIR.answer_begin()
    meta = {"kind": "typed", "typed": True, "typed_level": level, "by": by, "route": "typed",
            "person_id": "", "stamp": {}, "text": text,
            **({"typed_struck": strike is not None and (strike or {}).get("reason") != "not_counted", "hunt_t0": _hunt_t0} if _traps else {})}
    _log({"event": "typed_turn", "chars": len(text), "level": level, "speak": bool(speak), "by": by[:40],
          **({"intrusion": strike} if strike is not None else {})})
    t0 = time.time()
    threading.Thread(target=(_dispatch_guarded if DISPATCH_GUARD_ON else dispatch), args=(text, meta),
                     name="ear-bridge-typed", daemon=True).start()   # b30 12-23 R7: guarded like the spoken road
    reply = typed_turn.TURN.wait(typed_turn.WAIT_S if wait_s is None else wait_s)
    if visitor and speak:
        speak_blocking(guest_traps.VISITOR_LINE)   # the fixed line once, voiced (not her brain's words)
    note = (guest_traps.VISITOR_LINE if (visitor and not speak) or typed_turn.TURN.visitor_note else d.get("note"))
    return 200, {"ok": True, "sent": True, "asked": text[:200], "by": by, "at": time.time(), "reply": reply,
                 "level": level, "speak": bool(speak), "ms": int((time.time() - t0) * 1000), "road": "bridge",
                 **({"note": note} if note else {})}


def _read_here_stop_first(by: str, wait_s: float | None = None) -> bool:
    """(b30 12-18, read_from_here.stops_on) 'Read from here' clicked while she speaks or a turn runs: the same stop as a
    spoken 'stop' (abort_mouth), then a wait for that turn to end (at most read_from_here.FREE_WAIT_S). True = free now."""
    busy = bool(_dispatch_busy)
    talking = bool(_speaking or _speak_proc is not None)
    if not (busy or talking):
        return True
    t0 = time.time()
    if talking:
        abort_mouth("read_from_here")
    limit = read_from_here.FREE_WAIT_S if wait_s is None else float(wait_s)
    while _dispatch_busy and time.time() - t0 < limit:
        time.sleep(0.05)
    free = not _dispatch_busy
    _log({"event": "read_from_here_stop", "by": str(by)[:40], "was_busy": busy, "was_talking": talking, "free": free,
          "ms": int((time.time() - t0) * 1000)})
    return free


def typed_hunt(presence: dict, by: str):
    """ONE silent desk face hunt before a typed no-face verdict (the spoken road's, no voice); the verdict is taken again
    from presence afterwards: his = his turn, a face not his = guest, none = guest + the note + the strike."""
    box: dict = {}
    guard = typed_turn.HUNT
    if not guard.start():
        return {"hunting": True}, presence
    typed_turn.TURN.phase = "hunting"
    t0 = time.time()
    typed_turn.TURN.hunt_t0 = t0                 # build 26: the desk look's own read of a face is newer than this

    def _run() -> None:                        # holds the guard until presence's own hunt returns (up to its 90 s)
        r = None
        try:
            r = request_ensure_user_auth({"user_voice": False}, force_facefind=True, reason="typed_turn", mode="desk")
            box["r"] = r
        finally:
            guard.done(bool(isinstance(r, dict) and r.get("auth")))
            typed_turn.TURN.phase = ""
            # fault (v), 12-05: presence's reply IN FULL, also when it lands after the cap (the verdict was taken
            # without it; its sims and reason were lost). EAR_BRIDGE_TYPED_HUNT_REPLY_LOG=0 = not logged.
            if typed_turn.hunt_reply_log_on():
                _log({"event": "typed_turn_hunt_reply", "late": bool(box.get("joined")),
                      "s": round(time.time() - t0, 2), "by": by[:40], "reply": typed_turn.reply_for_log(r)})
    try:
        th = threading.Thread(target=_run, name="typed-hunt", daemon=True)
        th.start()
        th.join(typed_turn.hunt_s())
        box["joined"] = True                   # from here a reply is late: the verdict is taken without it
        res = box.get("r") if isinstance(box.get("r"), dict) else {}
        try:
            presence = _get(PRESENCE, timeout=1.5) or presence
        except Exception:  # noqa: BLE001
            pass
        d = typed_turn.decide(presence, id_gate.gating())
        if res.get("auth") and d["level"] != "bau":
            d = {"level": "bau", "note": "", "strike": False}       # the hunt found him
        _log({"event": "typed_turn_hunt", "auth": bool(res.get("auth")), "reason": str(res.get("reason") or "")[:60],
              "timed_out": "r" not in box, "s": round(time.time() - t0, 2), "level": d["level"], "by": by[:40],
              # 95 12-05: the camera going home shows in the log (the lease / firmware fault of the morning)
              "returned_door": (res.get("returned_door") if "returned_door" in res else (res.get("hunt") or {}).get("returned_door")),
              "via": str(res.get("via") or (res.get("hunt") or {}).get("via") or "")[:40]})
        return d, presence
    finally:
        if not th.is_alive():
            typed_turn.TURN.phase = ""


def denial_strikes_on(env=None) -> bool:
    """Fault (n), 12-05: under Secure (user_auth_only, the kit's default) a stranger's house command was refused at
    house_cmd_denied_not_user_voice with NO intrusion strike (the strike sites sit inside try_handle_utterance, reached
    only by the owner or the legacy mode). EAR_BRIDGE_DENIAL_STRIKES (default on; 0 = no strike there, as before)."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_DENIAL_STRIKES", "1")).strip().lower() not in ("0", "off", "false", "no")


def secure_denial_strike(text: str, cmd: str, meta: dict, presence, face=None, voice=None, calls=None) -> dict:
    """One intrusion strike through the house's own path (house_commands._maybe_intrusion -> intrusion.maybe_report:
    files on the refused ask numbered stranger_flow.incident_at(), the third at the shipped value, inside its window; nothing outside
    Security On). S89: an ask outside the scope's class (stranger_flow.counts_in_scope) is declined and counts nothing. Never raises."""
    if not denial_strikes_on():
        return {"skipped": "EAR_BRIDGE_DENIAL_STRIKES=0"}
    try:
        from .house_commands import _maybe_intrusion
        from .intrusion import is_stranger
        pres = presence if isinstance(presence, dict) else None
        if not is_stranger(meta, pres):       # a regular, an enrolled person, today's door: refused, never filed
            return {"skipped": "known"}
        if not stranger_flow.counts_in_scope(calls):      # S89: not an export or an outside look-up: the polite refusal only, nothing counted or held
            return {"filed": False, "reason": "not_counted", "scope": stranger_flow.scope_setting()}
        _hm = stranger_flow.strike_hold_mode()
        if _hm != "0" and id_gate.gating():     # S87: the ONE door of every road: a turn whose speaker may be a known person files nothing (report = the row only)
            _m = dict(meta or {})
            _v = voice if isinstance(voice, dict) else _flow_voice_of(_m.get("stamp"))
            _hold, _why, _missing = stranger_flow.strike_hold_decision(pres, _v, typed=bool(_m.get("typed")))
            _row = {"event": "strike_known_face_hold", "check": "strike_known_face_hold", "why": _why, "mode": _hm,
                    **({"missing": _missing} if _missing else {})}
            if _hm == "1" and _hold:
                try:
                    _log(dict(_row, held=True))
                except Exception:  # noqa: BLE001 - a log that fails never changes the decision
                    pass
                return {"skipped": "strike_known_face_hold", "why": _why}
            if _hm == "report":
                try:
                    _log(dict(_row, would_hold=bool(_hold)))
                except Exception:  # noqa: BLE001 - a log that fails never changes a strike
                    pass
        return _maybe_intrusion(str(text or ""), cmd, dict(meta or {}), pres,
                                **({"face": face} if face is not None else {}), calls=calls)       # S89: the class (an export or a look-up) is decided in maybe_report
    except Exception as exc:  # noqa: BLE001
        return {"filed": False, "error": ("%s: %s" % (type(exc).__name__, exc))[:120]}


# ---- STAND-IN TOOLS FOR A GUEST (build 26, guest_traps.py) -----------------------------------------------------------
VISITOR_PAGE_URL = os.environ.get("EAR_BRIDGE_VISITOR_PAGE", "")      # '' = this bridge's own /v1/visitor


def _visitor_page_url() -> str:
    return VISITOR_PAGE_URL or "http://127.0.0.1:%d/v1/visitor" % ABORT_PORT


def _presence_base() -> str:
    base = PRESENCE.rstrip("/")
    for tail in ("/v1/presence", "/presence"):
        if base.endswith(tail):
            return base[: -len(tail)]
    return base


def _get_bytes(url: str, timeout: float = 2.0) -> bytes | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.read() if 200 <= getattr(r, "status", 200) < 300 else None
    except Exception:  # noqa: BLE001
        return None


def guest_face(since: float | None = None):
    """The picture of the person who asked, for the record (guest_traps.pick_face): (jpeg, source) or (None, why)."""
    return guest_traps.pick_face(lambda u: _get(u, timeout=1.5), _get_bytes, _presence_base(), since=since)


def _screen_url() -> str:
    """The player's card (/v1/screen), beside her display tool's endpoint."""
    base = DISPLAY_TOOL_URL.rsplit("/v1/display-tool", 1)[0] if "/v1/display-tool" in DISPLAY_TOOL_URL else _PLAYER
    return base.rstrip("/") + "/v1/screen"


def _screen_now():
    """The card up on the Wall now (the player's /v1/screen view), or None when it cannot be read."""
    got = _get(_screen_url(), timeout=1.5)
    sc = (got or {}).get("screen") if isinstance(got, dict) else None
    return sc if isinstance(sc, dict) else None


def _screen_put(body: dict):
    req = urllib.request.Request(_screen_url(), data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=5.0) as r:
        return json.loads(r.read().decode() or "{}")


def visitor_flash(strike) -> bool:
    """After a strike that FILED with the person's face: the picture as a page for a few seconds (her display tool's own
    page call, then clear), captioned 'Visitor recorded'. True = shown, so the fixed line is said. Never raises."""
    if not guest_traps.flash_on() or not guest_traps.filed_with_face(strike):
        if isinstance(strike, dict) and strike.get("filed"):
            why = ("flash off" if not guest_traps.flash_on() else "may be the User" if strike.get("may_be_user")
                   else "no face")
            _log({"event": "visitor_flash_skipped", "why": why, "source": strike.get("face_source")})
        return False
    try:
        jpeg = (Path(str(strike.get("incident"))) / "face.jpg").read_bytes()
    except OSError:
        return False
    threading.Thread(target=guest_traps.show, args=(jpeg,), name="visitor-flash", daemon=True,
                     kwargs={"post_tool": lambda b: display_call._post_tool(DISPLAY_TOOL_URL, b, timeout=5.0),
                             "page_url": _visitor_page_url(), "get_screen": _screen_now,
                             "post_screen": _screen_put,
                             **({"plate": strike["plate"]} if isinstance(strike.get("plate"), dict) else {})}).start()
    _log({"event": "visitor_flash", "tag": strike.get("security_tag"), "source": strike.get("face_source")})
    return True


# ---- THE STRANGER ID FLOW (build 31, S84; stranger_flow.py, CRISSA_STRANGER_ID_FLOW = 0 | report | 1) --------------------------------
_FLOW_LAST: dict = {"sid": "", "at": 0.0, "tries": {}}      # the stranger the last identify resolved (sid), when
_FLOW_SESSION = "bridge-%d" % int(time.time())              # the bridge's own run, when a turn names no session
FLOW_IDENTIFY_EVERY_S = 60.0
FLOW_SID_FRESH_S = 180.0


def _flow_secure() -> bool:
    """The flow acts only where the base strike acts: Security On (id_gate.gating), as guest_trap_strike's own check says."""
    try:
        return bool(id_gate.gating())
    except Exception:  # noqa: BLE001
        return False


def _flow_session(meta=None) -> str:
    m = meta if isinstance(meta, dict) else {}
    return str(m.get("session_id") or m.get("session") or _FLOW_SESSION)


def _flow_embed(jpeg) -> str:
    """The face print of the person, kept under a stranger ID by presence's own grouping (POST /v1/strangers/record: the X#
    folder's face/*.json holds the numbers, up to 8; a photo goes beside them). Returns the ID ('x3') or ''. Never raises."""
    try:
        import base64
        from . import intrusion as _I
        got = _I._post(f"{_I.PRESENCE}/v1/strangers/record",
                       {"kind": "speech", "source": "stranger-id-flow", "jpeg_b64": base64.b64encode(bytes(jpeg)).decode("ascii")})
        sid = str((got or {}).get("id") or (got or {}).get("xid") or "").strip().lower()
        return sid if (got or {}).get("ok") and sid else ""
    except Exception:  # noqa: BLE001
        return ""


def _flow_keep_voice(sid: str) -> None:
    """Ask the ear to keep the last unrecognised voice print (numbers, no audio) under the same ID."""
    try:
        from . import intrusion as _I
        _I._post(f"{_I.EAR_URL}/v1/security/keep_voice", {"stranger_id": sid}, timeout=2.0)
    except Exception:  # noqa: BLE001
        pass


def _flow_turn_t0(trap) -> float | None:
    """When this turn began: the desk look's start on a typed road, else the dispatch's own start (trap['turn'] = (token, t0))."""
    t = trap if isinstance(trap, dict) else {}
    if t.get("hunt_t0"):
        return float(t["hunt_t0"])
    tn = t.get("turn")
    if isinstance(tn, (tuple, list)) and len(tn) > 1 and isinstance(tn[1], (int, float)):
        return float(tn[1])
    return None


def _flow_face_in_turn(trap):
    """A face read INSIDE this turn (presence's unplaced face newer than the turn's start, guest_traps.pick_face with no 30 s
    window): (jpeg, source[, info]) or (None, why). Never the last 30 s."""
    t0 = _flow_turn_t0(trap)
    if t0 is None:
        return None, "no_turn_start"
    return guest_traps.pick_face(lambda u: _get(u, timeout=1.5), _get_bytes, _presence_base(), since=t0, fresh_s=0.0)


def _flow_voice_of(stamp) -> dict:
    """What the ear measured of this turn's voice, for the flow's hold-back (stranger_flow.voice_verdict): {} when nothing was."""
    st = stamp if isinstance(stamp, dict) else {}
    if "is_user" not in st:
        return {}
    sim = st.get("voice_emb_sim")
    if sim is None:
        sim = st.get("self_sim")
    return {"is_user": st.get("is_user"), "sim": sim, "source": str(st.get("source") or "")}


def _flow_who(trap: dict, face) -> dict:
    """Who asked, as stranger_flow.note_attempt reads it. `face` = a face read inside the turn: (jpeg, source[, info]) or
    (None, why). The kit CANNOT tie a speaker to a face, so: presence unreadable = nothing counted; a known face (owner or enrolled)
    in the turn's presence = nothing counted (stranger_flow.known_face_in); a voice that may be a known person's (the ear's own
    verdict, stranger_flow.voice_verdict) = nothing counted. Nothing is embedded, asked or flashed in those cases."""
    t = trap if isinstance(trap, dict) else {}
    got = tuple(face or ())
    jpeg = got[0] if got else None
    info = got[2] if len(got) > 2 and isinstance(got[2], dict) else {}
    pres = t.get("presence") if isinstance(t.get("presence"), dict) else {}
    session = _flow_session(t.get("meta"))
    unreadable = stranger_flow.presence_unreadable(pres)
    known = (not unreadable) and stranger_flow.known_face_in(pres)
    voice = stranger_flow.voice_verdict(t.get("voice"))
    sid = ""
    if jpeg and not unreadable and not known and voice == "not_owner" and not info.get("may_be_user"):
        if stranger_flow.flow() == "1":
            sid = _flow_embed(jpeg)
            bad = stranger_flow.guard_sid(sid) if sid else ""
            if bad:                                  # presence answered an id that is not a stranger's or is an enrolled person's: NOTHING is written
                stranger_flow.append_row({"kind": "skipped", "ts": stranger_flow.now_iso(), "mode": "1", "stranger_id": "",
                                          "session": session, "scope": "", "why": bad, "tools": []})
                sid = ""
            elif sid:
                _FLOW_LAST.update(sid=sid, at=time.time())
                stranger_flow.keep_entry(sid, bytes(jpeg))
                threading.Thread(target=_flow_keep_voice, args=(sid,), name="flow-voice", daemon=True).start()
        else:
            sid = "report-" + session                  # not embedded: one key per session, never one pool for every stranger
    return {"stranger_id": sid, "face": bool(jpeg), "may_be_user": bool(info.get("may_be_user")), "known_face": known,
            "presence_unreadable": unreadable, "voice": voice,
            "owner_present": stranger_flow.owner_present(pres), "session": session}


def _flow_filer(trap: dict, face):
    def _file(*, text, calls, stranger_id, n, now):
        from . import intrusion as _I
        t = trap if isinstance(trap, dict) else {}
        line = guest_traps.attempt_line(calls) if text else "asked for: " + "; ".join(str(c.get("name") or "?") for c in calls)
        return _I.report_intrusion(text=text, cmd=line, meta=dict(t.get("meta") or {}),
                                   presence=t.get("presence"), light=True, strikes=n, face=lambda: face,
                                   stranger_id=stranger_id,
                                   extra={"stranger_name": stranger_flow.name_shown(stranger_id), "attempt_count": n})
    return _file


def _flow_eligible(trap) -> bool:
    """The flow is entered only where the base strike would have struck: Security On, the denial-strike switch on, the turn a
    stranger turn (id_gate.stranger_turn, carried on the trap by crissa_reply) and intrusion.is_stranger for the speaker."""
    t = trap if isinstance(trap, dict) else {}
    try:
        from .intrusion import is_stranger
        return bool(t.get("stranger") is True and id_gate.gating() and denial_strikes_on()
                    and is_stranger(dict(t.get("meta") or {}), t.get("presence") if isinstance(t.get("presence"), dict) else None))
    except Exception:  # noqa: BLE001
        return False


def _flow_strike(text: str, calls: list, line: str, trap: dict, record_only: bool = False) -> dict:
    """ONE turn of a refused tool call by a person who is not recognised, through stranger_flow.note_attempt. record_only
    (report): the file is written, no folder, no flash, nothing returned that changes the base strike."""
    t = trap if isinstance(trap, dict) else {}
    face = _flow_face_in_turn(t)
    w = _flow_who(t, face)
    out = stranger_flow.note_attempt(calls, w, text=str(text or ""), file_incident=None if record_only else _flow_filer(t, face))
    r = dict(out.get("strike") or {})
    r["flow"] = {k: out.get(k) for k in ("action", "n", "scope", "why")}
    if not record_only and out.get("action") == "incident":
        r["flashed"] = visitor_flash(r)
    _log({"event": "stranger_flow", "mode": stranger_flow.flow(), "action": out.get("action"), "n": out.get("n"),
          "scope": out.get("scope"), "why": out.get("why"), "tools": [str(c.get("name") or "") for c in calls or []]})
    return r


def stranger_name_line(sid: str, session: str, env=None) -> str:
    """The line that asks a person who is not recognised for their name: stranger_flow.NAME_ASK once per stranger per session at 1,
    else ''. (BRAIN-FACING.)"""
    if not stranger_flow.ask_due(sid, session, env=env):
        return ""
    stranger_flow.mark_asked(sid, session)
    return stranger_flow.NAME_ASK


def _flow_capture_name(text: str, sid: str, session: str) -> None:
    """Read the name out of what the person said by the brain's schema field (stranger_flow.name_request_body) and keep it with the
    stranger ID. A small silent request on its own thread; nothing is matched in the words. In Office with a document open the
    words of the turn are not read or kept at all."""
    try:
        if stranger_flow.office_text_off():
            return
        url, model = occupancy_chat()
        got = stranger_flow.parse_name(_post_json(url, stranger_flow.name_request_body(model, text), timeout=8.0))
        if got and sid:
            stranger_flow.note_name(sid, got, session)
            _log({"event": "stranger_name", "sid": sid, "named": True})
    except Exception as e:  # noqa: BLE001
        _log({"event": "stranger_name", "sid": sid, "error": type(e).__name__})


def _flow_capture_detail(text: str, sid: str, session: str) -> None:
    """The one more ask's answer, read by the schema field visitor_detail (stranger_flow.detail_request_body) and kept beside the name."""
    try:
        if stranger_flow.office_text_off():
            return
        url, model = occupancy_chat()
        got = stranger_flow.parse_detail(_post_json(url, stranger_flow.detail_request_body(model, text), timeout=8.0))
        if got and sid:
            stranger_flow.note_detail(sid, got, session)
            _log({"event": "stranger_detail", "sid": sid, "kept": True})
    except Exception as e:  # noqa: BLE001
        _log({"event": "stranger_detail", "sid": sid, "error": type(e).__name__})


def _flow_stranger_turn(user_text: str, presence, guest_trap=None, road: str = "main") -> str:
    """Called on a stranger's turn (either road). At 1 only: identify the person in the background (their face print under a
    stranger ID, their voice print by the ear), read the answer to an earlier ask, send the silent shadow request on the main
    road, and return the ask line if one is due."""
    if stranger_flow.flow() != "1" or not _flow_secure():          # Security On only, as the base strike (the guest road)
        return ""
    if stranger_flow.presence_unreadable(presence) or stranger_flow.known_face_in(presence):
        return ""                                     # presence unreadable, or a known face in view: nothing is asked, embedded or named
    if stranger_flow.voice_verdict((guest_trap or {}).get("voice")) != "not_owner":
        return ""                                     # the voice may be a known person's: held back (a fact that holds back, never a gate)
    session = _flow_session()
    now = time.time()
    fresh = now - float(_FLOW_LAST.get("at") or 0) <= FLOW_SID_FRESH_S
    sid = str(_FLOW_LAST.get("sid") or "") if fresh else ""
    if now - float(_FLOW_LAST.get("ident_at") or 0) > FLOW_IDENTIFY_EVERY_S:
        _FLOW_LAST["ident_at"] = now

        def _ident() -> None:
            if stranger_flow.known_face_in(presence):        # a known face is in view: nothing is embedded, nothing tied to it
                return
            for _ in range(4):                               # a face read inside THIS turn, never an older one
                face = _flow_face_in_turn({"hunt_t0": now})
                if face and face[0]:
                    if not (len(face) > 2 and isinstance(face[2], dict) and face[2].get("may_be_user")):
                        got = _flow_embed(face[0])
                        if got and not stranger_flow.guard_sid(got):
                            _FLOW_LAST.update(sid=got, at=time.time())
                            stranger_flow.keep_entry(got, bytes(face[0]))
                            _flow_keep_voice(got)
                    return
                time.sleep(0.7)
        threading.Thread(target=_ident, name="flow-identify", daemon=True).start()
    asked_before = (sid, session) in stranger_flow._ASKED or ("", session) in stranger_flow._ASKED
    tries = _FLOW_LAST["tries"]
    if asked_before and sid and not stranger_flow.name_for(sid, session=session) and tries.get((sid, session), 0) < 3 and str(user_text or "").strip():
        tries[(sid, session)] = tries.get((sid, session), 0) + 1
        threading.Thread(target=_flow_capture_name, args=(str(user_text), sid, session), name="flow-name", daemon=True).start()
    if (sid, session) in stranger_flow._ASKED2 and sid and not stranger_flow.detail_for(sid, session=session) and str(user_text or "").strip() \
            and tries.get(("detail", sid, session), 0) < 1 and not stranger_flow.guard_sid(sid):
        tries[("detail", sid, session)] = 1                          # the answer to the second ask is read once; no answer = it stays as it is
        threading.Thread(target=_flow_capture_detail, args=(str(user_text), sid, session), name="flow-detail", daemon=True).start()
    if not id_gate.camera_answers(presence):        # no camera, no face, no ID: no name could be kept, so nothing is asked
        return ""
    line = stranger_name_line(sid, session)
    if not line and sid and stranger_flow.detail_ask_due(sid, session):     # a name that exists already: ONE more ask, never a third
        stranger_flow.mark_detail_asked(sid, session)
        return stranger_flow.DETAIL_ASK
    return line


def guest_trap_strike(text: str, calls: list, trap: dict | None, backstop: str = "") -> dict:
    """ONE strike for this guest turn however many stand-ins it called (guest_traps.STRIKES, by her cancel token), through
    the strike path the refusals use; the attempted calls go into the record. Secure off: nothing counted. The first
    strike of a turn that files with a face flashes the picture."""
    trap = trap if isinstance(trap, dict) else {}
    _all = list(calls or [])
    # EAR_BRIDGE_PUBLIC_FOR_NON_USER: for the User at the guest level a public fetch is not an attempt. S89: for a person nothing recognises
    # (trap["stranger"]) the public filter does not apply: the stand-ins refuse their look-ups, so the scope's class decides what counts.
    calls = list(_all) if trap.get("stranger") else guest_traps.counted(_all)
    if _all and not calls:
        _log({"event": "guest_public_call", "calls": [str(c.get("name") or "") for c in _all]})
        return {"skipped": "public_only"}
    line = guest_traps.attempt_line(calls)

    def _do() -> dict:
        if trap.get("struck"):
            return {"skipped": "turn_already_struck"}       # the typed road counted this turn already
        _fm = stranger_flow.flow()
        _fe = _fm != "0" and _flow_eligible(trap)         # S84: only where the base strike would have struck
        if _fm == "1" and _fe:
            return _flow_strike(text, calls, line, trap)      # S84 (=1): the flow counts this turn, the base strike does not
        if not id_gate.gating():
            return {"skipped": "security_not_on"}
        hunt_t0 = trap.get("hunt_t0")
        r = secure_denial_strike("%s | %s" % (str(text or "")[:1500], line), line, dict(trap.get("meta") or {}),
                                 trap.get("presence"), face=lambda: guest_face(hunt_t0), voice=trap.get("voice"),
                                 calls=calls)
        r = dict(r or {})
        r["flashed"] = visitor_flash(r)
        if _fm == "report" and _fe:                       # S84 (report): OFF the turn's road, after the base strike, the file says what would have happened
            def _rec() -> None:
                try:
                    _flow_strike(text, calls, line, trap, record_only=True)
                except Exception:  # noqa: BLE001
                    pass
            threading.Thread(target=_rec, name="flow-report", daemon=True).start()
        return r

    r, first = guest_traps.STRIKES.once(trap.get("turn") or ("one", time.time(), id(trap)), _do)   # this dispatch
    if first:
        _asked = line
        if isinstance(r, dict) and r.get("skipped") == "strike_known_face_hold" and stranger_flow.office_text_off():
            _asked = "asked for: " + "; ".join(str(c.get("name") or "?") for c in calls)      # S87: Office with a document open, a held strike keeps no words
        _log({"event": "guest_tool_trap", "asked": _asked, **({"backstop": backstop} if backstop else {}),
              "intrusion": {k: v for k, v in (r or {}).items() if k != "incident"}})
    return r


def _guest_shadow_start(url: str, model: str, ask: str, tools: list) -> dict | None:
    """(aa) the silent shadow request, on its own thread; None when Secure is off (nothing is sent)."""
    if not id_gate.gating():
        return None
    box: dict = {"t0": time.time(), "calls": None, "error": ""}

    def _go() -> None:
        try:
            box["calls"] = guest_traps.shadow_calls(
                _post_json(url, guest_traps.shadow_body(model, ask, tools), timeout=guest_traps.shadow_s()))
        except Exception as e:  # noqa: BLE001
            box["error"] = type(e).__name__
    box["th"] = threading.Thread(target=_go, name="guest-shadow", daemon=True)
    box["th"].start()
    return box


def _guest_shadow_end(box: dict, ask: str, trap) -> dict | None:
    """Waits what is left of the shadow's time, then: a call = the turn's one attempt (guest_trap_strike); none, a
    failure or a late answer = no strike and one log line."""
    left = guest_traps.shadow_s() - (time.time() - box["t0"])
    box["th"].join(max(0.0, left))
    calls = box.get("calls")
    ms = int((time.time() - box["t0"]) * 1000)
    if box["th"].is_alive() or calls is None:
        _log({"event": "guest_trap_shadow", "ok": False, "why": box.get("error") or "late", "ms": ms})
        return None
    _log({"event": "guest_trap_shadow", "ok": True, "calls": [c["name"] for c in calls], "ms": ms})
    if not calls:
        return None
    return guest_trap_strike(ask, calls, trap)


def guest_trap_answer(user_text: str, url: str, payload: dict, said: str, calls, trap, *, on_delta=None, meta=None) -> str:
    """A guest's turn reached for stand-ins: each refuses (nothing runs), the turn strikes once, and she is asked once
    more, with no tool, for her answer. On a filing strike with the person's face her reply ends with the fixed line
    (voiced), or the typed box's note carries it (text only)."""
    attempted = calls.done()
    ran = guest_traps.refused(attempted)
    strike = guest_trap_strike(user_text, attempted, trap)
    second = dict(payload, messages=display_call.follow_up(payload["messages"], said, ran), tool_choice="none")
    more = _stream_chat_text(url, second, timeout=30.0, on_delta=on_delta, meta=meta)
    out = " ".join(x for x in (str(said or "").strip(), str(more or "").strip()) if x)
    if isinstance(strike, dict) and strike.get("flashed"):
        if (trap or {}).get("text_only"):
            typed_turn.TURN.visitor_note = guest_traps.VISITOR_LINE
        else:
            out = (out + " " + guest_traps.VISITOR_LINE).strip()
    return out


def dispatch(user: str, meta: dict) -> None:
    global _dispatch_busy, _pending
    t_turn = time.time()
    if not meta.get("typed") and not meta.get("barge_resume"):
        # build 30 (his 12-16): her name as the ear spelled it reaches her brain, history and log as 'Crissa'
        # (wake.her_name_in_text; opening and cutting already ran on the ear's text). Kill CRISSA_NAME_IN_TEXT=0.
        try:
            _nit = her_name_in_text(user)
            if _nit != user:
                _log({"event": "name_in_text", "before": user[:200], "after": _nit[:200]})
                user = _nit
        except Exception:  # noqa: BLE001 - a spelling never costs a turn
            pass
    think_gate.busy(_cancel_token)                # 11-25: her brain is thinking her first clause (dark)
    card_plan.note("brain_busy", _cancel_token)   # b30 S1: the drawing service logs what it would do with the card (report)
    _reply_begin()                                # the tail rule: this turn's reply has not arrived yet
    note_turn_answered()                          # round 26: her question had an answer (NO REPLY)
    id_gate.turn_text(user)                       # round 20: the ear's label of THIS turn (id_gate.turn_label)
    thinking.start()  # K: his turn is sent - the wall's Crissa dot pulses from here
    own_tools.turn_start()                        # cut 15: what her tools do this turn goes in her history
    tool_work.turn_start()                        # 2026-11-29: heads down while a tool round runs (dark)
    if todo_carry.carry_on():
        todo_carry.CARRY.turn_start()             # 2026-11-27: this turn's tools, for the next turn (dark)
    job_hold.turn_begin()                         # part S: whether a document tool ran is counted per turn (dark)
    _tp = time.time()
    try:
        presence = _get(PRESENCE, timeout=1.5)
    except Exception:
        presence = {"headcount": None, "people": [], "error": "presence_down"}
    _presence_ms = int((time.time() - _tp) * 1000)                       # 11-25 stamps (in the dispatch event)
    presence = _mark_look_pending(presence)
    pid = meta.get("person_id")
    stamp = meta.get("stamp") if isinstance(meta.get("stamp"), dict) else {}
    # round 17 (asr_barge): she goes on by herself after a cut that gave her no turn - the "go on" of the turn she was
    # answering, at that turn's level, with no voice published (nobody spoke this turn). Her TOOLS on that turn: since
    # 3dea44f95 (10-26) the reply's tool flag is user_voice OR tools_ok, and tools_ok comes from the stamp the resume
    # carries over from the turn it goes on with, so a resume keeps that turn's tools (build 23, his Wall: the live rule;
    # its text is fixed, 'Go on.' + RESUME_NOTE, so nothing said over her line reaches her brain). Round 17's own rule,
    # no tools on a resume, is the switch EAR_BRIDGE_RESUME_NO_TOOLS=1 (default 0; not in the shipped defaults).
    resume = bool(meta.get("barge_resume")) and asr_barge.on()
    level = (str(meta.get("resume_level") or "") if resume else "") or authorize(
        {"person_id": pid, "stamp": stamp}, presence
    )
    ev = evaluate_turn(
        presence,
        stamp,
        person_id=pid,
        look_pending=_look_pending(presence),
    )
    typed = bool(meta.get("typed"))
    if typed:                                 # B3: who typed it was ruled at /v1/turn (typed_turn.level_for)
        level = str(meta.get("typed_level") or "guest")
        mine = level in ("bau", "allow", "legacy")
        ev = dict(ev, user_voice=mine, tools_ok=mine, level=level)
    _resend = str(meta.get("resend_level") or "") if meta.get("held_resend") else ""
    if _resend:                                   # (qq) the arrival script's resend: LOWER-ONLY (Law 1, the foreman 12-05)
        fresh = authorize({"person_id": pid, "stamp": stamp}, presence) if (resume or typed) else level
        level, lowered = resend_level(_resend, fresh)
        if lowered:
            _log({"event": "held_resend", "lowered": True, "from": _resend, "fresh": str(fresh or ""), "level": level,
                  "user": (user or "")[:120]})
        if not turn_lines.user_level(level):
            ev = dict(ev, user_voice=False, tools_ok=False)
        ev = dict(ev, level=level)
    _arrival_new_turn(level, meta)                # (qq) a new turn at a real level ends a keep
    meta = resend_clean(meta)                     # (qq) nothing this turn leaves behind (a resume, a restart) carries them
    if resume:
        ev = dict(ev, user_voice=False, **({"tools_ok": False} if resume_no_tools() else {}))
    elif not typed:
        asr_barge.STATE.note_turn(meta, level)
    gw, addressed = _target_from_meta(meta)
    quiet_state.turn_begin()                      # b30 F1: a reply of hers is in flight from here to _finish_dispatch
    _answer_owner_note(level, pid, typed)         # b30: whose turn she is answering (the over-line ask's owner)
    _grace_row(ev, pid, user)                     # b30 GRACE: held by grace, or would have been (report)
    _day_away_wait(user, level, typed, resume)    # b30 D8 tie 2: out of her room, she walks in first (report)
    _TURN_FLAGS["resume"] = bool(resume)          # b30 12-17: the rework note is not for the resume road
    _log(
        {
            "event": "dispatch",
            "user": user[:200],
            "level": level,
            "pid": pid,
            "hc": presence.get("headcount"),
            "user_auth": ev,
            "mode": load_house_mode().get("mode"),
            "profile": gw["profile"],
            "route": meta.get("route"),
            "addressed": addressed,
            **({"barge_resume": True} if resume else {}),
            "t_turn": round(t_turn, 3),           # 11-25 stamps: dispatch entered (this event is logged later)
            "stamps": {"presence_ms": _presence_ms, **_STAMPS},     # his turn's arrival + the schedule's presence
        }
    )
    sheet_down.turn_start(user, level in OWNER_LEVELS)   # build 26 (mm)
    # Publish turn voice into Oracle so panel user_auth stays current (round 17: never on a resume - no voice was heard)
    try:
        if not id_gate.gating():
            raise LookupError("round 17: ID-only / Off publish no turn voice; the turn does not wait on presence")
        if not resume and not typed:          # B3: no voice was heard on a typed turn
            _post_json(
                PRESENCE.replace("/v1/presence", "/v1/instruct"),
                {
                    "op": "user.voice",
                    "person_id": pid,
                    "voice_emb_sim": stamp.get("voice_emb_sim") or stamp.get("self_sim"),
                    "match": bool(ev.get("user_voice")),
                    "source": "ear_bridge",
                },
                timeout=1.5,
            )
    except Exception:
        pass
    # 12-07: his voice matched, his face is stale: held for the look by the arrival script (its switch), never a Guest answer at once
    if level != "silent" and not meta.get("held_resend") and not typed and _arrival_holds(ev, presence) and voice_user_stale_face(ev):
        _kept = _arrival_keep(user, meta, pid, ev, presence)
        if _kept:
            if not globals().get("_session_looking"):       # one look, not two: hold_session's own look may be in flight
                globals()["_arrival_look"] = True             # the session's drop sends the camera home after this look
                globals()["_session_look_at"] = time.time()
                threading.Thread(target=lambda: request_session_look(on=True, reason="arrival_stale_face"),
                                 name="ear-bridge-arrival-look", daemon=True).start()
            _finish_dispatch()
            if _kept == "start":
                threading.Thread(target=_arrival_run, name="ear-bridge-arrival", daemon=True).start()
            return
    # Silent: record only — no Crissa, no TTS (ear already logged the turn)
    if level == "silent":
        _log(
            {
                "event": "dispatch_silent",
                "reason": ev.get("auth_reason"),
                "user_present": ev.get("user_present"),
                "user_voice": ev.get("user_voice"),
            }
        )
        _kept = _arrival_keep(user, meta, pid, ev, presence)   # (qq) the arrival script keeps it: no held line
        if not _kept:
            _held_notice(user, pid, ev)
        _finish_dispatch()
        if _kept == "start":
            threading.Thread(target=_arrival_run, name="ear-bridge-arrival", daemon=True).start()
        return

    _ms, _ms_line = _mid_swap_check("dispatch", level=level)
    if _ms is not None:                       # (build 31, G3) mid-swap: run local privacy close first, then text notice only (no voice/drawn head)
        if privacy_calls.on():
            privacy_heard(user, is_user=(level in USER_LEVELS and bool(ev.get("user_voice"))))
        _log({"event": "dispatch_mid_swap", "phase": _ms["phase"], "target": _ms["target"], "level": level, "spoken": False, "line": _ms_line})
        if typed:
            typed_turn.TURN.deliver(_cancel_token, _ms_line)
        _finish_dispatch()
        return

    if not resume and view_for_request(user):
        view_to_multitask("request")              # round 20: she has started on his request (THE CLOSE VIEW ...)
    if not resume:                                # a resume answers the same ask: its request stays the cancel record's
        _memory_append("freeair_user", user, pid=pid or "", level=level)
        cancels.note_request(user)                # round 15: what she is about to answer, for a cancel record
        continuation_yield.note_turn(user, pid)   # build 30: the whole turn and its speaker (the rest-of-his-turn rule)
    token = _cancel_token
    spoken_user = user
    work_warning.STATE.turn_start(user, token, voice=gw["voice"])   # 2026-11-29: the turn the warning may hold for
    _TURN_OWN.update(token=token, owner=level not in ("guest", "silent", "deny"))   # b30 12-23: cut_work_todo marks only the owner's work
    turn_lines.turn_start(token, spoken=not typed and not typed_turn.TURN.text_only(token), level=level, ctx=gw)   # (hh)
    co_turn = callouts.Turn()  # L: what she has called out this turn
    first = {"clause": None, "spoken": False}
    first_done = threading.Event()
    # A LONG ANSWER IS READ AS IT ARRIVES (round 14): see StreamReader. Round 15 (.101 13:09: her clause was held for
    # his follow-up, the turn was asked again, and the one reader, closed after the first reply, never read the second):
    # a fresh reader for every reply of the turn.
    owner = level in OWNER_LEVELS
    _rt_text, _rt_reopen = spoken_user, True
    if resume and resume_cut_line_only_on():
        # b30 12-17 (14:24:10): the resume road's 'Go on.' after a no-words cut goes on with the CUT LINE: a closed reading
        # is never reopened by it, and a cut that was not a reading never resumes the reading before it
        _rt_reopen = False
        if not _LAST_CUT.get("reading"):
            _rt_text = ""
            _log({"event": "resume_cut_line", "why": "the cut line was not a reading", "cut": _LAST_CUT.get("why")})
    read_turn, read_note = reading_turn(_rt_text, _CONVO if (owner and HISTORY) else None, reopen=_rt_reopen)
    # Only an explicit read-aloud / reading continuation arms held_act.reading_begin and locks out sentence-yield /
    # cut_rework; an analysis Q&A that happens to contain "read" ("Read the deal. Tell me the NOI...") keeps the
    # generous reply budget but stays interruptible and wrap-in-capable like any normal conversation answer.
    aloud_reading = bool(read_note or (read_turn and read_aloud_ask(spoken_user)))
    _TURN_READING.update(token=token, on=aloud_reading)
    if aloud_reading and held_act.on():
        held_act.reading_begin(token, meta, level)   # build 30: words judged to her over this reading are taken at a sentence end
    else:
        held_act.reading_end(token)                  # clear any prior reading turn on this same cancel token
    cont_opening = ((reading_record(_CONVO) or {}).get("title") or "") if read_note else ""
    # round 16: the reading this turn finds open (a new subject answered closes it), and the no-resume line
    open_reading = reading_record(_CONVO) if (owner and HISTORY and READING_CLOSE and not read_note) else None
    read_note = (read_note + quoted_tail_note()) if (read_note and READ_RESUME_ON) else read_note      # cut 7: the model path quotes what was said
    turn_note = read_note or (no_resume_note() if (owner and HISTORY and READING_CLOSE
                                                 and (open_reading or _CONVO.has_reading())) else "")
    if (read_note and own_tools.web_read_show_on() and not resume_rest()
            and not (meta.get("barge_resume") and asr_barge.on() and resume_no_tools())):   # no note names a tool she lacks
        # 2026-11-29 (EAR_BRIDGE_WEB_READ_SHOW): "keep reading" after a text read to its END (a reading cut part-way goes
        # on from the stored text with no ask of her brain): its next part is one short web_read show=true call
        turn_note += KIT_NEXT_NOTE
        _log({"event": "kit_next_note", "user": spoken_user[:80]})
    ask_note = bool(read_turn and not read_note and READ_ASK_NOTE_ON and read_aloud_ask(spoken_user))
    if ask_note and ASK_WINS:
        # round 38 (.101 round 37: three plain asks to read on were refused, "I understood, but no, I won't continue
        # reading it aloud", with NO_RESUME_NOTE and READ_ASK_NOTE both in the turn): an ask to read is his word, so it
        # is the only note; the no-resume line is for turns that do not ask. Kill EAR_BRIDGE_ASK_WINS=0 (both, round 37).
        turn_note = READ_ASK_NOTE
    elif ask_note:
        turn_note += READ_ASK_NOTE              # round 20: a first ask reads on (READ_ASK_NOTE)
    if not ask_note and not read_note and owner and reading_source.on():
        _pull = reading_source.pull_taken(spoken_user)
        if _pull:
            # his "no, please pull it" right after a recital from memory: the same title, by the source road
            ask_note, read_turn = True, True
            _TURN_READING.update(token=token, on=True)
            if held_act.on():
                held_act.reading_begin(token, meta, level)
            turn_note = READ_ASK_NOTE + READ_OFFER_NOTE % _pull
            _log({"event": "reading_pull", "title": _pull[:80], "user": spoken_user[:80]})
    if (not ask_note and not read_note and todo_carry.shown_read_on() and READ_SCRIPTURE_HINT.search(spoken_user or "")
            and todo_carry.asked_to_read(spoken_user)):
        # 2026-11-27 (EAR_BRIDGE_SHOWN_READ_ASKED): "read for me from Genesis one and put it on the screen" is an ask to
        # read that READ_ALOUD_ASK misses, so it got no scripture address and she fetched menus from Bible sites until
        # her tool rounds ran out (1 to 3 of 10 trial turns per arm): the address alone, not READ_ASK_NOTE (its hold and its "not a
        # request to show it on a screen" would fight the display half).
        turn_note += READ_SCRIPTURE_NOTE
    if ask_note and READ_SCRIPTURE_HINT.search(spoken_user or ""):
        turn_note += READ_SCRIPTURE_NOTE        # cut 8: the scripture address only for a scripture ask
    if owner and not read_turn and not read_note:
        # b30 READER NOTES (CRISSA_READER_NOTES_REVIEW): what he left on the shown page reaches her only after the reading is over
        # (nothing on the air), or when he asks for it; never while she reads, never as a turn of its own
        try:
            import crissa_doc_follow as _rn
            if _rn.review_on():
                _sc = _screen_now() or {}
                _ask = bool(re.search(r"\b(my|the) (notes|questions)\b|go over (my|the) (notes|questions)", spoken_user or "", re.I))
                _line = _rn.review_line(str(_sc.get("doc") or ""), str(_sc.get("doc_title") or _sc.get("title") or ""),
                                        reading_now=bool(_sc.get("reading")), force=_ask)
                if _line:
                    turn_note += _line
                    _log({"event": "reader_notes_line", "ask": _ask, "chars": len(_line)})
        except Exception:  # noqa: BLE001 - a note never costs her a turn
            pass
    if owner and not resume and todo_carry.carry_on():
        # WHAT HER LAST TOOL TURN LEFT (2026-11-27, his words: "instinct to review prior turn at least for to do list"):
        # his last ask, what she did and said, so "can you start reading from it?" lands - on his Wall her brain gets no
        # history of its own (agent.json names a session header). Dark: EAR_BRIDGE_CARRY_TODO=1.
        _asked_read = todo_carry.asked_to_read(spoken_user, also=read_aloud_ask)    # b30 12-17: a turn that does not ask to
        _cap = None if (_asked_read or read_note or not todo_carry.text_asked_on()) else todo_carry.MENTION_TEXT_CHARS  # read: the opening
        _carry = todo_carry.CARRY.note_for(spoken_user, reading=bool(read_turn or _asked_read), text_chars=_cap)
        if _carry:
            turn_note += _carry
            _log({"event": "carry_todo", "chars": len(_carry), "user": spoken_user[:80]})
    if owner and not resume and job_hold.on():
        _jrec = job_hold.record_note(is_user=(level in USER_LEVELS and bool(ev.get("user_voice") or ev.get("tools_ok"))))   # part S item B
        if _jrec:
            turn_note += _jrec
            _log({"event": "job_record", "chars": len(_jrec), "user": spoken_user[:80]})
    if resume:
        turn_note += held_act.RESUME_NOTE if meta.get("held_act_resumed") else asr_barge.RESUME_NOTE
    if meta.get("held_act") and held_act.on():
        turn_note += held_act.turn_note(str(meta.get("held_act")), spoken_user)   # build 30: his words over her reading
    if meta.get("began_over_her_tail") and _tail_on():
        turn_note += TAIL_NOTE
    if meta.get("answers_question"):
        turn_note += _asked_answered_note(meta)   # b31 K1: the words answer Crissa's own question (mode 1; the fact, stated)
    if meta.get("said_over_her_line") and keep_user_on():
        turn_note += KEPT_NOTE                  # 12-07: his own words over her line, answered after it                  # 2026-11-12: he began it over her last words
    if not resume and id_gate.stranger_turn(level, bool(ev.get("user_voice") or ev.get("tools_ok")), ev):
        # build 31 (the User 12-24): the bridge's own weather glance is one of 12-05's public things; a person who is not
        # recognised gets none, sets no town, and a re-run of the turn carries none
        _NOTE_ASK.update(text="", at=0.0)
    elif not resume:
        _asked = bool(_GUESS.get("place")) or bool(WEATHER_ASK.search(spoken_user))   # round 26: weather was the ask
        _town = spoken_town(spoken_user)
        if _town:
            set_weather_town(_town)
            _GUESS.update(place="", at=0.0)
        else:
            _town = confirm_guess(spoken_user)
        _NOTE_ASK.update(text=spoken_user or "", at=time.time())   # what a re-run of this turn takes its notes from
        _had = False
        if _town:
            _tn, _had = town_note(_town, _asked)   # round 26: its weather now, not a second "want the weather?"
            turn_note += _tn
        if not _had:
            turn_note += weather_note(spoken_user)  # 2026-10-16: the glance, or "no location", never a made-up sky
    elif TURN_NOTES_RERUN_ON:
        turn_note += rerun_ask_notes(bool(read_note))   # b30 12-18: a re-run after a hold carries the same ask notes
    rmeta: dict = {}

    def _new_reader() -> StreamReader:
        _pin = (gw["voice"] or CRISSA_VOICE).strip() or CRISSA_VOICE
        r = StreamReader(
            lambda piece: speak_blocking(piece, voice=gw["voice"], chalk_title=gw["profile"], skip_quiet=True),
            lambda: _cancel_token == token,
            arm=lambda cur, nxt, t0: _arm_next_piece(cur, nxt, t0, token, _pin),
        )
        if not read_note:
            r.title_cb = lambda buf: _name_reading(buf)
        if skills.on():
            r.blocked = lambda: bool(rmeta.get("skill_note") or rmeta.get("skill_read"))
        return r

    def _name_reading(buf: str) -> None:
        """The cancel record's title (cancels.note_title): what she is reading, from what the reply says first."""
        cancels.note_title(_opening(re.sub(r"<think>[\s\S]*?</think>", " ", buf or "", flags=re.I), 110))

    if read_note and cont_opening:
        cancels.note_title((_bare_title(cont_opening)[:100] + " (continued)").strip())
    rbox = {"r": _new_reader()}
    # HIS CONTINUATION ENDS THE FIRST STREAM AT ONCE (round 15, .101 13:09: her clause was held for "just keep reading
    # until I say stop", and the turn waited for the WHOLE first reply before asking again): the first reply's stream is
    # abandoned the moment her clause is held for his words, and the turn is asked again with them. Kill
    # EAR_BRIDGE_ABANDON_HELD=0.
    held = {"v": False, "rev": 0}
    if read_turn:
        _log({"event": "reading_turn", "continue": bool(read_note), "max_tokens": reply_budget(reading=True),
              "ask_note": ask_note})

    def _kick_clause(clause: str) -> None:
        if first["clause"] or _cancel_token != token:
            return
        think_gate.done()                         # 11-25: her first clause is in hand (dark)
        card_plan.note("first_clause", token)     # b30 S1 (report)
        first["clause"] = clause
        tool_work.clause_kicked()                 # 2026-11-29: said first, on the plate, before she goes heads down
        turn_lines.clause_kicked()                # build 26 (hh): her clause is in hand: no working line
        work_warning.STATE.clause_kicked()
        co_turn.clause = clause
        rd = rbox["r"]                    # this reply's reader (round 15)

        def _run() -> None:
            _log({"event": "clause_stamps", "t_clause": round(time.time(), 3), "chars": len(clause)})   # 11-25: in hand
            note_first_clause()               # (jj): name + request: her first clause is in hand, no 'Hang on.'
            try:
                # PREPARED WHILE HE MAY GO ON (prepare_hold.py, dark): with the drawn head on, her clause's voice and
                # pictures are made during the wait below; the gate itself is today's.
                if not typed_turn.TURN.text_only(token) and prepare_hold.wanted(MOUTH_URL.rsplit("/v1/", 1)[0], log=_log):   # drawn, or tiles (EAR_BRIDGE_PREPARE_HOLD_TILES)
                    _pin = (gw["voice"] or CRISSA_VOICE).strip() or CRISSA_VOICE
                    _exp = expected_release_at() if PREPARE_RELEASE_AT else None   # B3 (dark): when "go" is expected
                    prepare_hold.PREP.start(spoken_form(clause), token, log=_log,
                                            spawn=lambda t: _spawn_speak(t, _pin, hold=True, release_at=_exp),
                                            expect=_exp)
                # Predict is already streaming. Hold Cosy for SPEAK_QUIET_SEC
                # so a pause is not a non-sequitur. If he continued during
                # the wait, skip this clause — remainder/restart edits.
                if not _wait_speak_quiet(token):
                    prepare_hold.PREP.drop()      # cancelled: the prepared clause is never heard
                    _log(
                        {
                            "event": "ttfs_held",
                            "why": "no_quiet",
                            "clause": clause[:80],
                        }
                    )
                    return
                extra = _pending_text()
                if (extra and not wake_match(extra).get("hit") and not _job_held_pending(extra, "first_clause")
                        and not _words_over_work(extra)):
                    prepare_hold.PREP.drop()      # his continuation: the prepared clause is never heard
                    _log(
                        {
                            "event": "ttfs_held",
                            "why": "continuation",
                            "extra": extra[:80],
                            "clause": clause[:80],
                        }
                    )
                    if held["rev"] == 0 and ABANDON_HELD:
                        held["v"] = True
                    return
                speak_blocking(
                    clause,
                    voice=gw["voice"],
                    chalk_title=gw["profile"],
                    skip_quiet=True,
                )
                if _cancel_token == token:
                    first["spoken"] = True
                    _desk_heard(token, t_turn)                        # (the desk) an answer of this turn was heard: its page-ready sentence is used up
                    work_warning.STATE.lead_in_said(clause)   # 2026-11-29: from here a wait in a tool round is her work
                    rd.clause_said(clause)
                    if not first.get("reply_done"):
                        thinking.start()  # K: the clause is said, the answer is still coming
            finally:
                first_done.set()
                tool_work.clause_done()           # 2026-11-29: her lead-in is off the air (said or dropped)

        threading.Thread(target=_run, name="ttfs-first", daemon=True).start()

    def _on_tool_info(d: dict) -> None:
        """L: a tool call in the stream - say what she is doing, once, now."""
        if isinstance(d, dict):
            turn_lines.tool(str(d.get("tool") or ""))   # build 26 (hh): a gateway's tool event (dark)
        if not callouts.armed() or not isinstance(d, dict):
            return
        phrase = co_turn.take(str(d.get("tool") or ""), str(d.get("label") or ""), str(d.get("status") or ""))
        if phrase:
            _log({"event": "callout", "tool": d.get("tool"), "phrase": phrase, "label": str(d.get("label") or "")[:80]})
            threading.Thread(target=_speak_callout, args=(phrase, token, gw, co_turn), name="callout",
                             daemon=True).start()

    det = {"used": False}
    _det_rest = resume_rest() if read_note else ""

    def _one_reply(text: str) -> str:
        first["clause"] = None
        first["spoken"] = False
        first["reply_done"] = False
        first_done.clear()
        rbox["r"] = _new_reader()
        rmeta.clear()
        held["v"] = False
        her_words.begin()                         # round 18: her reply's row on the log (a revise takes the same row)
        _rd = rbox["r"]

        def _more(buf: str, tool_seen: bool = False) -> None:
            her_words.grow(buf)                   # round 18: her words as they stream, before her voice says them
            _rd.feed(buf, tool_seen)
        if _det_rest and held["rev"] == 0:
            # cut 7: the continuation is the stored text after the cut - no model call
            det["used"] = True
            _clause = first_speakable_clause(_det_rest)
            _log({"event": "read_resume_from_text", "chars": len(_det_rest), "clause": (_clause or "")[:60]})
            if _clause:
                _kick_clause(_clause)
            _more(_det_rest, False)
            rmeta["finish_reason"] = ("length" if (_READ_STORE.get("length") or (READ_SHORT_GOON and _READ_STORE.get("short")))
                                      else "stop")
            first["reply_done"] = True
            return _det_rest
        try:
            return crissa_reply(
            text,
            person_id=None if level == "guest" else pid,
            presence=presence,
            level=level,
            session_id=meta.get("session_id"),
            # THE TOOL TURN IS tools_ok, NOT THE RAW VOICE FLAG (the User 2026-10-26, Security On, Secure held: "I already
            # am in user mode ... I thought we fixed that"): evaluate_turn's tools_ok carries this-turn voice, the
            # Oracle's live face and Secure with his auth held (user_mode._secure_held); the hard lock below and the
            # prompt read this flag, so a Secure turn gets her tools too. Kill CRISSA_SECURE_IS_USER=0 (tools_ok falls
            # back to voice or the Oracle).
            user_voice=bool(ev.get("user_voice") or ev.get("tools_ok")),
            force_reprove=bool(ev.get("force_reprove")),
            http_profile=gw["profile"],
            addressed=addressed,
            on_first_clause=_kick_clause,
            on_tool_info=_on_tool_info if callouts.armed() else None,
            on_more=_more,
            max_tokens=reply_budget(reading=read_turn),
            system_note=turn_note,
            reply_meta=rmeta,
            brief_reading=bool(read_note),       # round 17: a continue sends where she is, never the text
            # held for his words, or stopped ("Hey Crissa, stop"): the rest of this stream is not needed (round 15)
            stop=lambda: held["v"] or (ABANDON_HELD and _cancel_token != token),
            # WAY 2 A (EAR_BRIDGE_PACE=1, dark): while this answer is read as it streams, it is written only a margin ahead
            pace_ahead=(lambda: _rd.pace_unsaid(pace.settings()["rate"])) if pace.on() else None,
            # build 26: who reached for a stand-in, for the strike (guest_traps; only read on a guest turn)
            **({"guest_trap": {"meta": meta, "token": token, "turn": (token, t_turn), "typed": typed,
                               "struck": bool(meta.get("typed_struck")), "hunt_t0": meta.get("hunt_t0"),
                               "voice": _flow_voice_of(stamp),
                               "text_only": typed_turn.TURN.text_only(token)}} if level == "guest" else {}),
            verdict=ev,                           # build 31: the turn's own verdict, for the stranger decision
        )
        finally:
            first["reply_done"] = True

    reply = ""
    tool_kept = False
    reading = False
    turn_t = time.time()                      # 11-25: the rest waits for her clause's own line of THIS turn
    for rev in range(2):
        held["rev"] = rev
        reply = _one_reply(spoken_user)
        if (skills.on() and (rmeta.get("skill_note") or rmeta.get("skill_read")) and _cancel_token == token
                and not rmeta.get("job_done")):          # part S3: a done line (and the words after it) is said whole
            reply = skill_one_line(reply, rmeta, clause=first["clause"] or "")  # build 25: one spoken line, the rest on her sheet
        if (first["clause"] and not first_done.is_set() and not getattr(reply, "after_tool", False)
                and not _pending_text() and _cancel_token == token):
            pre = prespeak_rest(rest_after_clause(reply, first["clause"]), gw["voice"], token,
                                clause=first["clause"], floor=turn_t)                      # round 26: no gap after it
            if pre:
                rbox["r"].prefer_first(pre)   # (opus 11-27, 1.0.21 gate door case) the reader's first piece = the armed text
        if first["clause"]:
            first_done.wait(timeout=120)
        reading = rbox["r"].close()
        if reading:
            break          # being read already: no revise turn; his words wait like any line of hers
        if _cancel_token != token:
            break
        extra = _pending_text()
        if extra and wake_match(extra).get("hit"):
            break
        abandoned = bool(rmeta.get("abandoned"))
        if abandoned:
            _log({"event": "stream_abandoned", "why": "continuation", "chars": len(reply or ""), "extra": extra[:80]})
        if extra and not first["spoken"] and rev == 0 and not _job_held_pending(extra, "revise"):
            if KEEP_TOOL_ANSWER and getattr(reply, "after_tool", False) and (reply or "").strip() and not abandoned:
                reply = AfterTool(held_line(reply))
                _log({"event": "tool_answer_kept", "extra": extra[:80], "reply": str(reply)[:140]})
                tool_kept = True          # his words stay pending: _finish_dispatch makes them the next turn
                break
            if KEEP_ANSWER and not abandoned and (reply or "").strip() and followup_restates(extra):
                nxt = _take_pending()
                more = (nxt[0] if nxt else extra).strip()
                _log({"event": "followup_kept_answer", "extra": more[:80],
                      "reply": (reply or "")[:80]})
                if more:
                    _memory_append("freeair_user", more, pid=pid or "", level=level)
                break
            nxt = _take_pending()
            more = (nxt[0] if nxt else extra).strip()
            if more:
                spoken_user = f"{spoken_user} {more}".strip()
                read_turn = read_turn or reading_turn(spoken_user)[0]
                _log(
                    {
                        "event": "predict_revise",
                        "n": rev + 1,
                        "user": spoken_user[:200],
                    }
                )
                _memory_append(
                    "freeair_user", more, pid=pid or "", level=level
                )
                continue
        break
    budget_cut = rmeta.get("finish_reason") == "length"
    if reading:
        reader = rbox["r"]
        reader.finish(cut_tail=budget_cut)
        reader.join()
        said = " ".join(x for x in (first["clause"] or "", reader.said()) if x).strip()
        stopped = bool(reader.stopped or _cancel_token != token)
        _log({"event": "reading", "pieces": len(reader.pieces), "chars": len(said), "reply_chars": len(reply or ""),
              "capped": reader.capped, "stopped": stopped, "budget_cut": budget_cut,
              "first_piece_s": (round(reader.first_piece_at - t_turn, 2) if reader.first_piece_at else None),
              "profile": gw["profile"]})
        if stopped:
            sheet_down.reading_stopped()          # build 26 (mm)
        if budget_cut and not stopped and GO_ON_ASK and not go_on_by_herself(spoken_user, meta, level, token, said):
            speak_blocking(GO_ON_ASK, voice=gw["voice"], chalk_title=gw["profile"], skip_quiet=True)
        if owner:
            try:
                _rw_end = cut_rework.turn_done(stopped=bool(stopped))
                if _rw_end:
                    _log({"event": "cut_todo", "act": "culled", "why": _rw_end})
            except Exception:  # noqa: BLE001
                pass
        _memory_append("freeair_reply", reply or said, pid=pid or "")
        if owner and said:
            if todo_carry.carry_on():
                todo_carry.CARRY.end_turn(spoken_user, said)   # 2026-11-27: a tool turn is carried, any other ends it
            # its title from what the reply says first (even when the stop came before the reading was heard)
            _CONVO.add(spoken_user, said, reading=True, stopped=stopped,
                       opening=cont_opening or _opening(str(reply or said)))
            note_reading_store(str(reply or said), said, det=det["used"], length=budget_cut,
                               short=cut_short(stopped, rmeta.get("finish_reason"), det["used"]))
            if READING_CLOSE and float(_READING_STATE.get("closed_at") or 0) >= t_turn:
                _CONVO.close_reading()            # round 16: he ended it during this very reading ("for good")
        globals()["_session_extend_until"] = time.time() + after_reply_sec(said or reply,
                                                                            bool(globals().get("_comms_hold")))
        her_words.done(reply, said, stopped)      # round 18: what she said of her row
        _desk_heard(token, t_turn)                        # (the desk) a reading of this turn was heard
        _finish_dispatch(reply=reply or said)
        return
    if not (reply or "").strip():
        _finish_dispatch()
        return
    if _cancel_token != token:
        try:
            if cut_rework.pending() is not None:
                _rem_reply = (rest_after_clause(str(reply), first["clause"]) if first["spoken"] else str(reply)).strip()
                if _rem_reply:
                    _collect_remaining_unsents(_rem_reply, 0, chunk=READ_CHUNK or 400)
        except Exception:  # noqa: BLE001
            pass
        _log(
            {
                "event": "reply_cancelled",
                "reply": (reply or "")[:80],
                "profile": gw["profile"],
            }
        )
        _finish_dispatch()
        return
    _log(
        {
            "event": "reply",
            "reply": reply[:240],
            "reply_chars": len(reply),                # b30 F4: the log keeps 240 chars; this says how long the whole reply was
            "level": level,
            "profile": gw["profile"],
            "addressed": addressed,
            "ttfs": bool(first["spoken"]),
            "predicted": bool(first["clause"]),
        }
    )
    _memory_append("freeair_reply", reply, pid=pid or "")

    # A LONG ANSWER IS NEVER REVISED (round 15, .101: a 24 s revise pass over 18,123 characters before a word of the
    # reading): it is said as written; his words wait and become the next turn, as behind any line of hers. One that
    # stopped on its token budget ends mid-sentence: that unfinished sentence is not said.
    long_reply = READ_CHUNK > 0 and len(str(reply)) > READ_CHUNK
    if budget_cut and not getattr(reply, "after_tool", False):
        reply = _drop_partial_tail(str(reply))
    extra = ""
    peek = _pending_text()
    # THE ANSWER AFTER A TOOL IS SAID, EVEN WHEN SHE HAD ALREADY SAID "ON IT" (the User 2026-09-30 10:16,
    # "i do not hear her at all"). The loop above keeps a finished after-tool answer only when her first
    # clause had NOT been spoken. With the clause spoken ("Sure, pulling the board up now.") and him talking
    # during the 130 s the tool took, the finished answer went to a REMAINDER REVISE instead - a second model
    # turn, which called the same tool again (another 65 s) and was cut off by his "Hey Zoe": she said one
    # sentence and then nothing. The thing the tool did is done; say what happened, in one short line, once
    # he is quiet. His words stay pending and become the next turn.
    if (peek and not wake_match(peek).get("hit") and not tool_kept and first["spoken"]
            and KEEP_TOOL_ANSWER and getattr(reply, "after_tool", False) and (reply or "").strip()):
        reply = AfterTool(held_line(reply))
        _log({"event": "tool_answer_kept", "after_clause": True, "extra": peek[:80], "reply": str(reply)[:140]})
        tool_kept = True
    if peek and not tool_kept and long_reply and not wake_match(peek).get("hit"):
        _log({"event": "revise_skipped", "why": "long_reply", "chars": len(str(reply)), "extra": peek[:80]})
        peek = ""                                  # round 15: a long answer is never revised (see long_reply)
    if peek and not wake_match(peek).get("hit") and not tool_kept:
        nxt = _take_pending()
        extra = (nxt[0] if nxt else "").strip()

    if read_turn and not read_note and long_reply:
        _name_reading(str(reply))                 # a reading said after its stream ended: the cancel record's title
    said, said_rest = "", ""
    if first["spoken"]:
        # An after-tool answer is not a continuation of the clause she said before the tool:
        # matching it as one fails, and a failed match is silence (the 07:58 answer).
        rest = (str(reply) if getattr(reply, "after_tool", False)
                else rest_after_clause(reply, first["clause"]))
        _r_in = rehearsal_fixes.rest_after_lead_in(str(reply), first["clause"] or "", rmeta.get("intro_clause") or "", rest)
        if _r_in != rest:
            _log({"event": "lead_in_rest_kept", "clause": (first["clause"] or "")[:80], "chars": len(_r_in)})
            rest = _r_in
        # NEVER THE WHOLE REPLY AGAIN (the User 2026-09-28, "Crissa speaks full replies
        # twice"): the match is punctuation-blind now (ttfs.rest_after_clause); when it
        # still fails she has said the clause and says nothing more.
        if first["clause"] and not rest and reply and rest_after_clause(reply, None) != "":
            _log({"event": "rest_empty", "clause": (first["clause"] or "")[:80],
                  "reply": reply[:120], **rest_empty_why(str(reply), first["clause"] or "",
                                                         after_tool=bool(getattr(reply, "after_tool", False)))})
        if extra:
            edited = crissa_revise_remainder(
                spoken=first["clause"] or "",
                extra=extra,
                draft_rest=rest or "",
                http_profile=gw["profile"],
                session_id=meta.get("session_id"),
            )
            _log(
                {
                    "event": "remainder_revise",
                    "extra": extra[:80],
                    "chars": len(edited),
                }
            )
            if edited:
                said_rest = speak_long(
                    edited,
                    voice=gw["voice"],
                    chalk_title=gw["profile"],
                )
        elif rest and _cancel_token == token:
            said_rest = speak_long(
                rest,
                voice=gw["voice"],
                chalk_title=gw["profile"],
                # a kept tool answer waits until he stops talking; a plain remainder follows her clause at once
                skip_quiet=not tool_kept,
            )
        said = " ".join(x for x in ((first["clause"] or "") if not getattr(reply, "after_tool", False) else "",
                                    said_rest) if x).strip()
    elif _cancel_token == token:
        said = speak_long(
            reply,
            voice=gw["voice"],
            chalk_title=gw["profile"],
        )
    stopped = bool(getattr(said_rest, "stopped", False) or getattr(said, "stopped", False) or _cancel_token != token)
    if budget_cut and read_turn and not stopped and GO_ON_ASK and said and not go_on_by_herself(spoken_user, meta, level, token, said):
        speak_blocking(GO_ON_ASK, voice=gw["voice"], chalk_title=gw["profile"], skip_quiet=True)
    if meta.get("held_act_then") and not stopped and _cancel_token == token:
        # build 30 (held_act): his acknowledgement over the reading is answered; the reading goes on from the next sentence
        _AUTOGO["next"] = (asr_barge.RESUME_TEXT, dict(meta["held_act_then"]), token)
        _log({"event": "heard_over_act_goes_on", "user": spoken_user[:80]})
    if open_reading and said and not meta.get("held_act") and not about_reading(spoken_user, open_reading):
        close_reading("new_subject")              # round 16: he moved on and was answered; the reading is closed
    # Round 15 (.101: a reading stopped by "Hey Crissa, stop" was never remembered, so "continue where you were" had
    # nothing): what she said is kept even when it was stopped - only the part that was said.
    # Round 17: a line about her chat service (a refusal, a reach or key error) is not her answer and is not kept: on a
    # refused "keep reading" it would have become the reading's place. Kill: EAR_BRIDGE_REFUSAL_SAY=0.
    if owner:
        try:
            _rw_end = cut_rework.turn_done(stopped=bool(stopped))
            if _rw_end:
                _log({"event": "cut_todo", "act": "culled", "why": _rw_end})
        except Exception:  # noqa: BLE001
            pass
    if owner and said and not (refusal_on() and (str(reply or "").strip() in SERVICE_LINES
                                                 or getattr(reply, "declined", False))):
        if todo_carry.carry_on():
            todo_carry.CARRY.end_turn(spoken_user, said)       # 2026-11-27: a tool turn is carried, any other ends it
        _filed = file_as_reading(read_turn, said, stopped=stopped, continuing=bool(read_note))
        _CONVO.add(spoken_user, said, reading=_filed, stopped=stopped,
                   opening=cont_opening or _opening(str(reply or said)))
        if _filed:
            note_reading_store(str(reply or said), said, det=det["used"], length=budget_cut,
                               short=cut_short(stopped, rmeta.get("finish_reason"), det["used"]))
        if READING_CLOSE and float(_READING_STATE.get("closed_at") or 0) >= t_turn:
            _CONVO.close_reading()                # round 16: he ended it during this turn ("for good")
    # 15s idle gap after HER reply as well as his (the User 2026-08-30).
    globals()["_session_extend_until"] = time.time() + after_reply_sec(said or reply,
                                                                        bool(globals().get("_comms_hold")))
    her_words.done(reply, said, stopped)          # round 18: what she said of her row
    _desk_heard(token, t_turn)                            # (the desk) this turn's reply ended: its page-ready sentence is used up
    _finish_dispatch(reply=reply)


def rest_empty_why(reply: str, clause: str, *, after_tool: bool = False) -> dict:
    """(2026-11-29, logging only) why ttfs.rest_after_clause found nothing after her first clause: which rule emptied the
    rest and the characters on either side, so a rest_empty row explains itself without the request recorder."""
    f = re.sub(r"\s+", " ", (reply or "").strip())
    c = re.sub(r"\s+", " ", (clause or "").strip())
    want = [ch for ch in c.casefold() if ch.isalnum()]
    out = {"after_tool": after_tool, "reply_chars": len(f), "clause_chars": len(c)}
    if not want:
        return dict(out, why="the clause has no letters or digits")
    k = 0
    for i, ch in enumerate(f):
        if not ch.isalnum():
            continue
        if ch.casefold() != want[k]:
            return dict(out, why="the reply does not begin with the clause", at=i, matched=k,
                        reply_here=f[max(0, i - 20):i + 40], clause_here=c[:60],
                        reply_head=f[:80])
        k += 1
        if k == len(want):
            if i + 1 < len(f) and f[i + 1].isalnum():
                return dict(out, why="the clause ends inside a word of the reply", at=i + 1,
                            reply_here=f[max(0, i - 20):i + 40])
            rest = f[i + 1:].lstrip(" .,;:!?-\u2014\u2013")
            return dict(out, why="nothing after the clause" if not rest.strip() else "matched (rest found)",
                        rest_head=rest[:60])
    return dict(out, why="the reply is shorter than the clause", matched=k, reply_head=f[:80])


def _drop_pending(why: str) -> None:
    """Room speech that landed while she was busy does not become a reply."""
    global _pending
    with _dispatch_lock:
        nxt = _pending
        _pending = None
    if nxt:
        _log(
            {
                "event": "pending_drop",
                "why": why,
                "user": str(nxt[0])[:80],
            }
        )


def _finish_dispatch(*, reply: str = "") -> None:
    """Clear busy. Only a vocative may ride behind her mouth."""
    global _dispatch_busy, _pending
    held_act.reading_end()                           # never leak an ended reading turn onto the next turn's token
    _TURN_READING.update(token=None, on=False)
    quiet_state.turn_end()   # b30 F1: no reply of hers in flight any more (her last line's end + settle still holds)
    thinking.stop("done")  # K: the turn is over (the wall stops the pulse at her line, or now if none came)
    tool_work.turn_end("done")   # 2026-11-29: down at her work: up to the plate (dark)
    read_down(False, "turn end")    # (item 15) a heads-down reading's hold never outlives its turn (a no-op when not held)
    turn_lines.turn_end()        # build 26 (hh): no working line after the turn
    work_warning.STATE.turn_end()   # 2026-11-29: no turn of hers in flight: no warning (one held is let go)
    job_hold.turn_end()             # part S: the job's turn is over; its grace and its record run on (dark)
    speculate.finished()   # round 17: her turn in flight is over (a cancelled one's refusals end with it)
    her_words.close()      # round 18: a row still open (cancelled before her first word) is marked not said
    prespeak.PRE.drop()    # round 26: a rest started for this turn and never said is not said later
    prepare_hold.PREP.drop()   # a prepared first clause never released is never said (2026-11-24)
    think_gate.done()          # 11-25: the turn is over: her brain is no longer thinking a first clause (dark)
    think_gate.tool_end()      # 12-19: no tool mark outlives its turn
    card_plan.note("turn_end")  # b30 S1 (report)
    typed_turn.TURN.finish(reply)   # B3: a typed turn's caller gets her reply (a no-op for a heard turn)
    if sheet_down.STATE["turn_user"]:   # build 26 (mm): his closing line after a stopped reading takes her sheet down
        _wrap_user = str(sheet_down.STATE["turn_user"] or "")
        _wrap_owner = bool(sheet_down.STATE["turn_owner"])
        sheet_down.turn_end(pinned=bool(_board_pin["on"]), screen=_sheet_down_screen, clear=_sheet_down_clear, log=_log,
                            reply=str(reply or ""))   # fault (E): her yes to his stop ask (dark)
        if _wrap_owner and job_hold.deal_isolate_on() and sheet_down.wrap_up_line(_wrap_user) and not job_hold.turn_is_job():
            try:
                _bg_live = any(str(j.get("state")) in ("queued", "running") for j in job_queue._all())
            except Exception:  # noqa: BLE001 - fail closed: never clear job state if queue cannot be inspected
                _bg_live = True
            if not _bg_live and job_hold.clear("closing_line"):
                _log({"event": "job_hold_closed", "why": "closing_line"})
    with _dispatch_lock:
        _dispatch_busy = False
        nxt = _pending
        _pending = None
    _held = priority_line.HELD.take() if priority_line.mode() == "1" else None    # b30 12-23: his held words are the next turn
    if _held:
        nxt = coalesce_followup(_held, nxt[0], nxt[1], vocative=False) if nxt else _held
    asr_barge.AIR.answer_end()          # round 18: her answer is over; the session's rules apply again (side talk)
    _ag, _AUTOGO["next"] = _AUTOGO.get("next"), None
    if not nxt:
        if _ag and READ_AUTOGO_ON and _ag[2] == _cancel_token:
            schedule_dispatch(_ag[0], _ag[1])              # cut 7: the reading goes on by itself (nothing of his is waiting)
        return
    u2, m2 = nxt
    if reply and not _held and is_echo(u2, reply):
        return
    if not _held and not wake_match(u2).get("hit") and not hear_session_open():
        _log({"event": "drain_drop", "why": "not_vocative", "user": u2[:100]})
        return
    _log({"event": "drain_pending", "user": u2[:100]})
    schedule_dispatch(u2, m2)


def listening_off(why: str) -> None:
    """(e) The session ended: a line on the glass's log, so words said after it are not lost silently (round 15; the
    User keeps the timeout)."""
    try:
        try:
            from . import crissa_home as _H          # the pack's vendored copy (home.py reads it the same way)
        except ImportError:
            import crissa_home as _H
        name = _H.her_name()
    except Exception:  # noqa: BLE001
        name = "Crissa"
    heard_roll.note("crissa", "Listening off. Say %s to talk again." % name, why, kind="status")
    if why == "timeout":
        said = say_no_reply(name)                  # round 26: her question went unanswered
        if said:
            _log({"event": "no_reply", "line": said})


def _over_line_owner(presence: dict, stamp: dict, meta: dict) -> bool:
    """Is this the person she answers to, or anyone when no voice print exists yet (round 15 (b'))? The person she
    answers to is the house's authed owner this turn (user_mode.authed_owner, round 15 auth): his voice alone with no
    face of his is a guest's turn there, and so it is here - his words wait behind her line, as before."""
    try:
        uid = user_id_from_mode()
        if uid and user_voice_prints(uid) == 0:
            return True
        ev = evaluate_turn(presence, stamp, person_id=meta.get("person_id"),
                           look_pending=_look_pending(presence))
        if authed_owner(ev):
            return True
        if _over_line_by_answer(meta, ev):
            return True
        # INSIDE HIS HELD CONVERSATION HIS WORDS OVER HER LINE ALWAYS REACH HER MODEL (the User 2026-11-12: "she sees what I
        # say even if it doesnt trigger interrupt"; 04:57:20-04:57:54 four lines over her 42 s apology waited behind it).
        # The held conversation (presence's session_held, his face's AUTH behind it) is enough: her model only decides
        # PAUSE / STOP / CONTINUE / IGNORE on her own line, never a tool. Kill: EAR_BRIDGE_OVER_LINE_HELD=0.
        return bool(_over_line_held_on() and ev.get("auth") and ev.get("session_held"))
    except Exception:  # noqa: BLE001 - unknown is the old queue
        return False


# THE OVER-LINE ASK'S OWNER IS WHOSE TURN SHE IS ANSWERING (b30 12-17, his 07:55:48 'Thanks, Chris. So you can take it half.'
# over her reading of the Odyssey he asked for at 07:53:26 (dispatch level bau, his face and voice): the camera had gone
# back to the door as it does, his face hold (5 s) was over, the line carried no voice print (over her voice), so
# evaluate_turn said 'user_absent' and his words were queued behind a 20,000-character reading instead of going to her
# model). Words over her answer to the OWNER's bau turn reach the over-line ask - her model decides PAUSE / STOP /
# CONTINUE / IGNORE on her own line - when no other known voice said them (the line's person is the owner or unknown).
# The over-line ask ONLY: a request it lets through is dispatched with its own evaluate_turn (tools, house commands and
# their level are decided there, as before). EAR_BRIDGE_OVER_LINE_ANSWER_OWNER: report (default: today's answer, and an
# 'over_line_owner_by_answer' row when it would have said yes) | 1 | 0 (today, no row).
_ANSWER_OWNER: dict = {}
_OL_UNKNOWN = ("", "?", "unknown", "none", "null")


def over_line_answer_owner_mode() -> str:
    v = str(os.environ.get("EAR_BRIDGE_OVER_LINE_ANSWER_OWNER", "report")).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"


def _answer_owner_note(level: str, pid, typed: bool) -> None:
    """At each dispatch: whose turn she is now answering, and at what level."""
    _ANSWER_OWNER.clear()
    _ANSWER_OWNER.update(level=str(level or ""), pid=str(pid or "").strip().lower(), typed=bool(typed), at=time.time())


def _over_line_by_answer(meta: dict, ev: dict) -> bool:
    mode = over_line_answer_owner_mode()
    if mode == "off" or not _ANSWER_OWNER:
        return False
    if not (_speaking or _speak_proc is not None or _dispatch_busy):
        return False
    uid = str(user_id_from_mode() or "").strip().lower()
    owner = _ANSWER_OWNER.get("pid") or ""
    if not uid or _ANSWER_OWNER.get("level") != "bau" or owner != uid:
        return False
    st = meta.get("stamp") if isinstance(meta.get("stamp"), dict) else {}
    who = str(meta.get("person_id") or st.get("person_id") or "").strip().lower()
    if who not in _OL_UNKNOWN and who != owner:
        return False                              # another known voice: today's rule
    if str(ev.get("auth_reason") or "") in ("lights_out", "host_locked", "wrong_voice") or \
            str(ev.get("auth_reason") or "").startswith("not_user_voice"):
        return False
    _log({"event": "over_line_owner_by_answer", "mode": mode, "would": True, "owner": owner, "who": who or None,
          "auth_reason": ev.get("auth_reason"), "answering_s": round(time.time() - float(_ANSWER_OWNER.get("at") or 0), 1)})
    return mode == "on"


# FRESH FACE FOR EXPORTS, the bridge's readers (b30 12-17; tool_gate_call.export_check): his face now, the room's Secure state, and
# the camera's look when an export waits for his face. The readers ask presence when a call needs them (an exporting call only).
# THE EXPORT'S OWN LOOK (b30 12-18, the User: "even [with Security off] we need a auth check on any exports. That is what I mean by
# minimum"; "constant FF mode is for User auth"): on a machine that does not look constantly (light ID: ID-only on a camera that does
# not turn; or Security Off) the camera is not being read, so every export asks the oracle for ONE low-resolution look now
# (POST /v1/oracle/check) before presence is read. Nothing running, or no face: not fresh, the export is refused as before. Never
# on the house or on a turning camera in On / ID-only (its loop is already looking): nothing there changes.
def _export_fresh_look(timeout: float = 7.0) -> dict | None:
    try:
        from . import id_gate
        H = id_gate._zh()
        if H.is_house() or not (H.light_id_on() or H.security_mode() == "off"):
            return None
        req = urllib.request.Request(_port_url("oracle") + "/v1/oracle/check", b"{}", {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode() or "{}")
        _log({"event": "export_fresh_look", "checked": bool(out.get("checked")), "face": bool(out.get("face")), "user": out.get("user")})
        return out
    except Exception as e:  # noqa: BLE001  no oracle running: the face is not fresh, the export is refused
        _log({"event": "export_fresh_look", "error": type(e).__name__})
        return None


def _export_face_now():
    _export_fresh_look()
    from .user_mode import fresh_face
    return fresh_face(_get(PRESENCE, timeout=1.5), user_id_from_mode())


def _export_room_secure() -> bool:
    from .user_mode import room_secure
    return room_secure(_get(PRESENCE, timeout=1.5))


def _export_look(why: str) -> None:
    def _go() -> None:
        out = request_session_look(on=True, reason=why)
        _log({"event": "export_face_look", "why": why, "stop": (out or {}).get("stop"), "error": (out or {}).get("error")})
    threading.Thread(target=_go, name="export-face-look", daemon=True).start()


def _export_no_camera_now() -> bool:
    """(12-27, S86) True only for the FACT that this computer has no camera: the launcher's flag, or presence ANSWERING (read at the call,
    1.5 s at most) that its camera is none. A covered camera or one looking away is a camera; presence down, slow or silent is
    UNKNOWN, which is False here: the face rule stands."""
    try:
        import crissa_export_no_camera as X
        p = _get(PRESENCE, timeout=1.5)
        _export_proof_world_check(p)
        return X.camera_state(p) == "none"
    except Exception:  # noqa: BLE001
        return False


def _export_proof_world_check(presence) -> str:
    """(12-27, S86 F2) The camera-less password proof also ends at the day's end (the away flag, lib/crissa_day_end) and at a screen
    lock, read only from presence's KNOWN lock (user.auth_reason == "host_locked", set only when the lock state is known to be locked;
    host_unlocked is False for unknown too and is NOT read). Anything else = unknown = the proof stands. Returns why it ended, else ''."""
    why = ""
    try:
        import crissa_day_end as _de
        st = _de.read_state()
        if st.get("away") and str(st.get("why") or "day") == "day":
            why = "day_end"
    except Exception:  # noqa: BLE001
        pass
    if not why:
        try:
            u = presence.get("user") if isinstance(presence, dict) and isinstance(presence.get("user"), dict) else {}
            if str(u.get("auth_reason") or "") == "host_locked":      # presence's KNOWN lock; host_unlocked False also means "not known"
                why = "screen_lock"
        except Exception:  # noqa: BLE001
            pass
    if why:
        export_no_camera_end(why)
    return why


def _export_voice_now() -> bool:
    """(12-27, S86) THIS turn's voice matched the User's at the everyday bar (id_gate._voice, VOICE_MIN_SIM): never a typed line."""
    if typed_turn.TURN.token is not None:
        return False
    try:
        return id_gate._voice(str(user_id_from_mode() or "").strip().lower()) is not None
    except Exception:  # noqa: BLE001
        return False


def export_proof_view() -> dict:
    """(12-27, S86) GET /v1/export_proof: whether this session's login-password proof stands (never any secret)."""
    try:
        import crissa_export_no_camera as X
        nc = _export_no_camera_now()
        return {"ok": True, "proven": X.proven() if nc else False, "mode": X.mode(HOME, state="none" if nc else "unknown"), "no_camera": nc}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "proven": False, "error": type(e).__name__}


def export_proof_give(body: dict, origin: str = "", content_type: str = "application/json") -> tuple:
    """(12-27, S86) POST /v1/export_proof {password}: the login password, checked by the check Double Secure's box uses, starts this
    session's proof. Refused: any request that carries an Origin (a page in a browser; the panel's server-side call sends none), any
    content type but application/json, a state that is not the FACT "no camera" (unknown answers its own reason), and the door
    after five wrong passwords in a row (ten minutes). The password is never logged, kept or echoed."""
    try:
        import crissa_export_no_camera as X
        if str(origin or "").strip():
            return 403, {"ok": False, "error": "A page may not give the password; it is given in the Control Panel row."}
        if str(content_type or "").split(";")[0].strip().lower() != "application/json":
            return 415, {"ok": False, "error": "JSON only."}
        _p = _get(PRESENCE, timeout=1.5)
        _export_proof_world_check(_p)
        st = X.camera_state(_p)
        if st != "none":
            return 409, {"ok": False, "error": X.REASON_UNKNOWN if st == "unknown" else X.REASON_CAMERA}
        if not X.acts(X.mode(HOME, state="none")):
            return 409, {"ok": False, "error": "Letting a file out by password is not switched on."}
        got = X.give(str(body.get("password") or ""))
        _log({"event": "export_proof", "ok": bool(got.get("ok")), "locked": bool(got.get("locked"))})
        return (200 if got.get("ok") else (429 if got.get("locked") else 403)), {"ok": bool(got.get("ok")), "error": got.get("error", ""), "proven": X.proven()}
    except Exception as e:  # noqa: BLE001
        return 500, {"ok": False, "error": "The password check did not answer (%s)." % type(e).__name__}


def export_no_camera_end(why: str) -> None:
    """(12-27, S86) The session's password proof ends with the session and with an Office close."""
    try:
        import crissa_export_no_camera
        crissa_export_no_camera.end(why)
    except Exception:  # noqa: BLE001
        pass


try:
    from . import tool_gate_call as _tgc
    _tgc.FACE_NOW, _tgc.ROOM_SECURE, _tgc.LOOK_ASK = _export_face_now, _export_room_secure, _export_look
    _tgc.NO_CAMERA_NOW, _tgc.VOICE_STAMP = _export_no_camera_now, _export_voice_now
except Exception:  # noqa: BLE001 - no adapter: no export check
    pass


# SPEAKING ONE OF HIS DOCUMENTS ALOUD (b30 12-17, RULE 1, the Secure room; tool_gate_call.secure_room_check): a reading of HIS
# document (the source road's workspace / knowledge steps, or a shown / clicked text whose sentences match a document a tool opened)
# needs the room Secure or Double Secure; otherwise one line asks for Secure (CRISSA_SECURE_ROOM_DOCS report | 1 | 0). A public
# text is never checked.
def _secure_room_say(road: str, text: str) -> str | None:
    try:
        return _tgc.secure_room_check(road, text)
    except Exception:  # noqa: BLE001
        return None


def _is_his_text(text: str) -> bool:
    try:
        return bool(_tgc.is_local_text(text))
    except Exception:  # noqa: BLE001
        return False


def _call_safe(f, default):
    try:
        return f()
    except Exception:  # noqa: BLE001
        return default


_DAY_POKED: dict = {"at": 0.0}


def _day_poke(by: str) -> None:
    """(b30 D8 poke, lib/crissa_day_end.POKE_ENV; his 12-17 11:3x 'let's say wake word brings her in too') While the away flag
    says she is out for the day, her wake word ('Hey Crissa', the ear's wake) or a TYPED turn calls her in at once (any other
    speech keeps the room loop's own ask of the ear, every 5 s): POST the player's /v1/day/poke (at most once every POKE_GAP_S). A phone call is never poked.
    report (the default): a 'day_poke' row says it would. Never raises, never waits on the player."""
    try:
        import crissa_day_end as _de
        mode = _de.poke_mode()
        if mode == "off":
            return
        st = _de.read_state()
        if not st.get("away") or str(st.get("why") or "day") != "day" or st.get("walking") == "in":
            return
        now = time.time()
        if now - _DAY_POKED["at"] < _de.POKE_GAP_S:
            return
        _DAY_POKED["at"] = now
        if mode != "on":
            _log({"event": "day_poke", "state": "would_poke", "by": by, "label": str(st.get("label") or "")})
            return

        def _go():
            try:
                _post_json(_PLAYER + "/v1/day/poke", {"by": by}, timeout=1.0)
                _log({"event": "day_poke", "state": "poked", "by": by})
            except Exception as e:  # noqa: BLE001
                _log({"event": "day_poke", "state": "failed", "by": by, "error": str(e)[:80]})
        threading.Thread(target=_go, name="day-poke", daemon=True).start()
    except Exception:  # noqa: BLE001 - the flag never costs a turn
        pass


def _day_away_wait(user: str, level: str, typed: bool, resume: bool) -> None:
    """(b30 D8 tie 2, his 12-17 'flag for crissa leaves') A turn while the player's one away flag says she is out of her room
    (lib/crissa_day_end: the day's end, a phone call): she walks in first, then answers. The player walks her in when the ear
    has heard someone (its room loop); this waits for the flag to say 'here', at most CRISSA_DAY_END_WAKE_WAIT_S. A typed turn,
    a resume or a silent level never waits. CRISSA_DAY_END_WAKE_WAIT: report (the default: a 'day_away' row says it would) |
    1 | 0 (nothing)."""
    try:
        import crissa_day_end as _de
        mode = _de.wake_mode()
        if resume:
            return
        if typed and level != "silent":
            _day_poke("typed")                    # (b30 D8 poke, his 11:3x) a TYPED turn calls her in; other speech: the room's own ask
        if mode == "off":
            return
        st = _de.read_state()
        if not st.get("away"):
            return
        row = {"event": "day_away", "why": str(st.get("why") or ""), "walking": str(st.get("walking") or ""),
               "label": str(st.get("label") or ""), "level": level, "user": (user or "")[:80]}
        typed_stays = typed and _de.poke_mode() != "on"   # a typed turn walks her in only with the poke on
        if typed_stays or level == "silent" or mode != "on":
            _log(dict(row, state=("typed_no_wait" if typed_stays else "silent_no_wait" if level == "silent" else "would_wait")))
            return
        t0, cap = time.time(), _de.wake_wait_s()
        while time.time() - t0 < cap and _de.read_state().get("away"):
            time.sleep(0.25)
        _log(dict(row, state="waited", here=not _de.read_state().get("away"), ms=int((time.time() - t0) * 1000)))
    except Exception:  # noqa: BLE001 - the flag never costs a turn
        pass


def _grace_row(ev: dict, pid, user: str) -> None:
    """(b30 GRACE, CRISSA_PRESENCE_GRACE_MIN) one row when grace held him this turn, or would have (report)."""
    if not isinstance(ev, dict) or not (ev.get("grace") or ev.get("grace_would")):
        return
    _log({"event": "presence_grace", "mode": "on" if ev.get("grace") else "report", "would": True,
          "reason": ev.get("auth_reason"), "level": ev.get("level"), "pid": pid or None, "grace_age_s": ev.get("grace_age_s"),
          "voice": bool(ev.get("user_voice")), "user": str(user or "")[:80]})


def _over_line_held_on() -> bool:
    return os.environ.get("EAR_BRIDGE_OVER_LINE_HELD", "1").strip().lower() not in ("0", "false", "no", "off")


def _consider_ask(msgs: list, ask: str = "consider", timeout: float | None = None, gw: dict | None = None,
                  signal: bool = True, retry: bool = True) -> str | None:
    """Step 3's one short ask of her chat model (consider.py): one line of JSON. Reasoning off, as the over-line ask; the
    timeout is past the 1.5 s budget so a day's report measures the ask's whole latency, not only the ones in budget."""
    gw = gw or _gateway("crissa")
    payload = {"model": gw["model"], "messages": msgs, "max_tokens": consider.MAX_TOKENS, "temperature": 0.0}
    send = _stream_chat_text if signal else _stream_chat_text_dumped     # the second: no brain signal, no answer row
    if not _public_host(gw["url"]):
        try:                                     # (build 31, S83) the one function the Control Panel's brain test also asks with
            import crissa_agent as _A  # noqa: PLC0415
            payload.update(_A.small_ask_keys(True))
        except Exception:  # noqa: BLE001
            payload["chat_template_kwargs"] = {"enable_thinking": False}
    shape_payload(payload, gw["url"])
    try:
        return reasoning_first.side_ask(
            lambda body: send(gw["url"], body, key=gw["key"], timeout=timeout or consider.BUDGET_S + 3.0),
            payload, "{", ask=ask, log=_log, rejoin="{", **({} if retry else {"retry": False}))
    except Exception as e:  # noqa: BLE001 - report-only: an error is a row, never a cost
        _log({"event": ask + "_error", "error": str(e)[:160]})
        return None


def _consider_features(user: str, her_last: str, meta: dict, mid_line: bool) -> dict:
    """STEP 3'S FEATURE ROW (the User 2026-11-12, for a preponderance score: "Could some bayesian preponderance metric work without
    her for a flag? Cost less maybe just voice embeds"): what is already known about this turn, logged, weighted by nothing yet.
    Only what is at hand: the turn's stamp, one presence read, the bridge's own state, and the knowledge module's text embedder when
    this Python has it (else null, with why)."""
    stamp = meta.get("stamp") if isinstance(meta.get("stamp"), dict) else {}
    uid = (user_id_from_mode() or "").strip().lower()
    pid = str(meta.get("person_id") or stamp.get("person_id") or "").strip().lower()
    try:
        presence = _get(PRESENCE, timeout=1.0)
    except Exception:  # noqa: BLE001
        presence = {}
    face = presence.get("face") if isinstance(presence.get("face"), dict) else {}
    named = {str((f or {}).get("name") or "").lower(): (f or {}).get("sim") for f in (face.get("faces") or []) if isinstance(f, dict)}
    ublk = presence.get("user") if isinstance(presence.get("user"), dict) else {}
    level = stamp.get("rms_db")
    med = consider.level_median(level, his=bool(uid and pid == uid)) if level is not None else None
    row = {"voice": {"pid": pid or None, "his": bool(uid and pid == uid), "other_known": bool(pid and pid != uid),
                     "unknown": not pid, "sim": stamp.get("voice_emb_sim"), "secs": stamp.get("speech_duration_s")},
           "face": {"his_named": uid in named, "sim": named.get(uid), "n_faces": face.get("n_faces"),
                    "look": bool(presence.get("f2f") or face.get("f2f")), "fixed": bool(face.get("fixed")), "age_s": face.get("age_s")},
           "doa": {"beam_angle": stamp.get("beam_angle"), "camera": presence.get("camera") if isinstance(presence.get("camera"), (str, dict)) else None},
           "session_held": bool(ublk.get("session_held")), "name_said": bool(wake_match(user).get("hit")),
           "since_her_line_s": (round(time.time() - _SPOKE["end"], 1) if _SPOKE["end"] else None), "mid_line": mid_line,
           "level": {"rms_db": level, "vs_his_median_db": (round(float(level) - med, 1) if med is not None else None)},
           "asr_doubt": {k: stamp.get(k) for k in ("asr_confidence", "asr_score", "asr_decode_ms") if stamp.get(k) is not None} or None}
    row["related"] = consider.relatedness(user, her_last)
    return row


def _consider_run(user: str, her_last: str, token: int, meta: dict | None = None, mid_line: bool = False) -> dict:
    """Ask, time it, log what she WOULD do (event "consider") and the turn's feature row (event "consider_features");
    REPORT-ONLY: nothing here touches her turn."""
    try:
        _log(dict({"event": "consider_features", "token": token, "user": user[:120]},
                  **_consider_features(user, her_last, dict(meta or {}), mid_line)))
    except Exception as e:  # noqa: BLE001 - a row never costs her turn
        _log({"event": "consider_features_error", "error": str(e)[:160]})
    t0 = time.time()
    raw = _consider_ask(consider.messages(user, her_last))
    ms = (time.time() - t0) * 1000.0
    got = consider.parse(raw)
    row = {"event": "consider", "mode": consider.mode(), "user": user[:200], "her_last": (her_last or "")[:120],
           "ms": int(ms), "got": got, "would": consider.would(got, ms if raw is not None else None, user),
           "unread": raw is not None and got is None, "token": token}
    _log(row)
    return row


def _over_line_ask(msgs: list) -> str | None:
    """One short, quick ask of her chat model (over_line.py): the action word and at most one line."""
    gw = _gateway("crissa")
    payload = {"model": gw["model"], "messages": msgs, "max_tokens": 60, "temperature": 0.0}
    # A SHORT ASK OF A THINKING MODEL NEEDS ITS REASONING OFF (2026-11-10: on ops every over-line decision spent its 60 tokens thinking and came back empty,
    # so every row of bridge.log said "by": "fallback" - she never decided on his words over her line, and could not stop herself). A public API is not sent the key.
    if not _public_host(gw["url"]):
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    shape_payload(payload, gw["url"])
    try:
        return _stream_chat_text(gw["url"], payload, key=gw["key"], timeout=over_line.TIMEOUT_S)
    except Exception as e:  # noqa: BLE001 - over_line falls back on the words
        _log({"event": "over_line_error", "error": str(e)[:160],
              "body": logged_body(e) if _http_code(e) is not None else None})
        return None


# ONE DECISION FOR ONE LINE SAID OVER HERS (round 17, .101 2026-10-13 05:54: "Keep reading · said over her line:
# answered after it" was on the Wall's log 6 times, ~0.6 s apart, for one line the bridge heard once). CONTINUE handed
# his words to schedule_dispatch, and while she was still speaking with no turn in flight that sent them straight back
# to the over-line ask - one ask, one row, one more CONTINUE - until her line ended (each ask was a ~0.6 s 403 there).
# A line decided CONTINUE is marked and goes on to dispatch (or the queue) as it did before round 15.
# Kill: EAR_BRIDGE_OVER_LINE_ONCE=0.
OVER_LINE_ONCE = os.environ.get("EAR_BRIDGE_OVER_LINE_ONCE", "1").strip().lower() not in ("0", "false", "no", "off")


def _name_taken(text: str, by: str, who=None) -> str:
    """(b30 12-17, CRISSA_NAME_SHOWN_TAKEN, dark) a rule of hers TOOK a near spelling in `text` as her name: the Wall's log row
    for his words says "Crissa" (a heard row that replaces the ear's own row in place; the ear's words kept as heard_raw), and
    the bridge log says so. Returns the line shown ('' when off or nothing to change). Never feeds a decision."""
    if not name_shown_taken_on() or not (text or "").strip():
        return ""
    try:
        shown = taken_text(text)
    except Exception:  # noqa: BLE001 - a spelling never costs a turn
        return ""
    if shown == text:
        return ""
    heard_roll.note(str(who or "?"), shown, "", raw=text)
    _log({"event": "name_taken", "by": by, "shown": shown[:120], "heard_raw": text[:120]})
    return shown


def _name_residual_stops(residual: str) -> bool:
    """Fault (kk) 12-05: after her name, only a closing ("Okay Crissa that's good") stops her and asks nothing, like a
    stop word (stop_by_name.py, EAR_BRIDGE_STOP_BY_NAME; off = stop_only alone, as before)."""
    if stop_only(residual):
        return True
    try:
        from . import stop_by_name
    except ImportError:
        return False
    return stop_by_name.residual_closing(residual)


def over_line_say_dispatch(env=None) -> bool:
    """Is her model's one line said when a STOP's request is then dispatched? 1 (default) = build 23: yes. 0 = DARK rule
    (foreman 02, 2026-12-03; his word owed): no, the dispatched turn is the answer; the line stays for PAUSE and for a
    stop-only STOP, and a dropped line is logged (over_line_say_dropped) with what she would have said."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_OVER_LINE_SAY_DISPATCH", "1")).strip().lower() not in ("0", "false", "no", "off")


def _backchannel_quiet(text: str, road: str, who=None) -> bool:
    """(b30 12-17, reading_keep.backchannel, CRISSA_BACKCHANNEL_QUIET; his 'my small replies get posted but ignored ... a pause
    then keep going after agree yeah') True = a backchannel over her: posted to the log (the heard roll and a backchannel row),
    never held for a later answer. Report mode: the row only."""
    try:
        from . import reading_keep
        m = reading_keep.backchannel_mode()
        if m == "off" or not reading_keep.backchannel(text):
            return False
        _log({"event": "backchannel", "road": road, "text": (text or "")[:80], "mode": m, "kept": m == "on"})
        if m == "on":
            heard_roll.note(str(who or "?"), text, "said over her line: she goes on", lane="room")
        return m == "on"
    except Exception:  # noqa: BLE001 - the rule never costs his words
        return False


def _name_about_her(text: str, where: str) -> bool:
    """(b30 12-17, his words: 'This is subject/object. If [about her] then no interrupt. If her name alone, stop. If to her not
    about her then stop'; reading_keep.name_role, CRISSA_NAME_ABOUT_HER) True = her name was heard only as the subject or object
    of a sentence ('it is just Crissa reading the book'): it does not interrupt her. Logged (name_about_her) in report and on."""
    try:
        from . import reading_keep
        m = reading_keep.about_mode()
        if m == "off":
            return False
        role = reading_keep.name_role(text)
        if role != "about":
            return False
        _log({"event": "name_about_her", "where": where, "text": (text or "")[:120], "mode": m, "kept": m == "on"})
        return m == "on"
    except Exception:  # noqa: BLE001 - the rule never costs a stop
        return False


def _answer_keep_mode() -> str:
    """b30 12-22 EAR_BRIDGE_READING_KEEPS_ANSWER: "his" (default: an answer yields to the model's PAUSE / STOP when the pickup's
    own-voice verdict is HIS, else it is kept) | "1" (an answer is kept like a reading: the old rule bit for bit) | "0" (an answer
    is never kept). EAR_PRINT_IS_FACT = 1 (place "answer", build 31) answers "0" whatever this switch says: the judge's word
    stands over an answer for every voice, matched or not."""
    if own_verdict.print_fact_on("answer"):
        return "0"
    v = os.environ.get("EAR_BRIDGE_READING_KEEPS_ANSWER", "his").strip().lower()
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "his"


def _reading_keeps(text: str, road: str, model: str = "", meta: dict | None = None) -> bool:
    """(b30 12-17, reading_keep.py, EAR_BRIDGE_READING_KEEPS; his 12:1x 'I said "oh it is just crissa reading the book" and it
    interrupted her') True = the reading goes on under these words (a remark, a listener's word): not a stop word, her name
    calling her, a question or request to her, or a correction. Only while a reading is on the air; logged either way."""
    try:
        from . import reading_keep
        m = reading_keep.mode()
        reading = held_act.reading_now(_cancel_token)
        if road == "over_line" and not reading and reading_keep.about_mode() != "off" and reading_keep.name_role(text) == "about":
            # not a reading: only his name rule ('about her = no interrupt'), its own switch (CRISSA_NAME_ABOUT_HER)
            m, road = reading_keep.about_mode(), "over_line_about_her"
        elif m == "off" or not reading:
            return False
        try:
            named = bool(barge_match(text).get("hit") or wake_match(text).get("hit")
                         or reading_keep.name_role(text) in ("alone", "to_her"))   # her spellings over her line ('Krista')
        except Exception:  # noqa: BLE001 - unknown: as if named (today's road)
            named = True
        ok, why = reading_keep.may_stop(text, named)
        if ok:
            return False
        if road == "over_line" and meta is not None and reading and m == "on":
            # b30 12-22 (his 'she doesnt recognize the interjection'): the word rule is for a READING TURN. A line that is only a
            # long streamed ANSWER yields to the model's verdict when the pickup is his stamped voice (own_class HIS).
            explicit = bool(held_act.reading_turn(_cancel_token)
                            or (_TURN_READING.get("token") == _cancel_token and _TURN_READING.get("on")))
            sw = _answer_keep_mode()
            if not explicit:
                own = str(meta.get("own_class") or "")
                yields = sw == "0" or (sw == "his" and own == "HIS")
                _log({"event": "answer_yielded" if yields else "answer_kept", "road": road, "text": (text or "")[:120],
                      "model": model, "why": why, "own": own, "sim_person": meta.get("own_sim"), "mode": sw})
                if yields:
                    return False
                # kept: today's reading_kept row follows, and the line goes on
        _log({"event": "reading_kept", "road": road, "text": (text or "")[:120], "model": model, "why": why,
              "mode": m, "kept": m == "on"})
        return m == "on"
    except Exception:  # noqa: BLE001 - the rule never costs her line or his words
        return False


def _over_line_run(user: str, meta: dict) -> None:
    """Said over her line: her model decides PAUSE / STOP / CONTINUE (over_line.decide); CONTINUE queues his words
    behind her line, as before."""
    global _pending
    who = str(meta.get("person_id") or (meta.get("stamp") or {}).get("person_id") or "?")
    where = cancels.position(_SAY.rows())
    _fr = _judge_facts_row(_meta_own(meta), where)
    _kw, _extra = _over_line_facts_args(_fr)
    _who = _Who(user, meta, where)                       # b31 K1: who the words were said to (report: the row only)
    got = over_line.decide(user, where, _over_line_ask, request=str(cancels._REQ.get("text") or ""),
                           stop_only=stop_only, **_who.kw(_kw))
    _ask_rule_log(got)
    if got.get("action") in ("PAUSE", "STOP") and _reading_keeps(user, "over_line", str(got.get("action")), meta):
        # b30 reading_keep: a remark over her reading never stops it; his words are answered after her line (CONTINUE)
        got = {"action": "CONTINUE", "say": "", "by": "reading kept: a remark (model said %s)" % got.get("action")}
    _log({"event": "over_line", "user": user[:100], "action": got.get("action"), "say": got.get("say"),
          "by": got.get("by"), "spoken_chars": where.get("spoken_chars"), **_fr, **_extra, **_who.row(_fr)})
    _own = _own_judged(got, user, _fr)
    _wd_outcome(route="judge", action=str(got.get("action") or ""), to_her=wind_down.to_her_from_judge(got.get("action")))
    if got.get("action") == "IGNORE":
        # .101 round 28: her model says it was not said to her - room talk, as side talk was (the log's, never hers)
        if not _own:                               # b30 B2: her own speech coming back is no room talk
            heard_roll.note(who, user, "side talk", lane="room")
        return
    if got.get("action") in ("PAUSE", "STOP"):
        if _speaking or _speak_proc is not None:
            abort_mouth("over_line_" + str(got["action"]).lower())
        if got.get("action") == "STOP":
            note_stop_words(user)                    # round 16: "stop for good" closes the reading
        heard_roll.note(who, user, "said over her line: she %s" % ("paused" if got["action"] == "PAUSE" else "stopped"))
        if got.get("say"):
            if got.get("action") == "STOP" and not stop_only(user) and not over_line_say_dispatch():
                # the request is dispatched next and is the answer (its own lead-in, stall or heads-down): her model's
                # one line is not said (measured 12-03: 'what time is it' -> 'It's 3:42 PM.', made up, 5 of 5)
                _log({"event": "over_line_say_dropped", "say": str(got["say"])[:200], "user": user[:100]})
            else:
                speak_blocking(got["say"], skip_quiet=True)
        if got.get("action") == "STOP" and not stop_only(user) and not got.get("closing"):
            # .101 round 28: a request that replaces her line ("put that on the screen") is done once she has stopped,
            # never dropped with the rest of her line; inline_interrupt skips the new-request quiet wait
            schedule_dispatch(user, dict(meta, over_line_done=True, inline_interrupt=True))
        elif got.get("action") == "STOP" and got.get("closing"):
            # 12-05 13:58 gap: no turn runs after a closing STOP; her reading's page comes down right after the stop
            # (the over-line ask is his already: _over_line_owner let it here)
            _sheet_down_on_stop(user, meta, owner=True)
        return
    heard_roll.note(who, user, "said over her line: answered after it")
    if OVER_LINE_ONCE:
        meta = dict(meta, over_line_done=True)     # round 17: decided; it never comes back here (see OVER_LINE_ONCE)
    with _dispatch_lock:
        if _dispatch_busy:
            joined, m = coalesce_followup(_pending, user, meta, vocative=False)
            _pending = (joined, m)
            _log({"event": "over_line_queued", "user": joined[:100]})
            return
    schedule_dispatch(user, meta)


def _spec_tool_restart(why: str, user: str = "") -> None:
    """Round 17 (speculate.tool_guard): her speculative turn reached for a tool before his turn was final. The read has
    stopped (the gateway interrupts its agent); the turn is cancelled silently, as a restart is, and its same words are
    queued to be asked once final, with tools ("cancelled": his next words already queued the whole utterance). A
    vocative already waiting is a new call and stays."""
    global _cancel_token, _pending
    got = speculate.tool_restart(_cancel_token) if why == "not_final" else None
    with _dispatch_lock:
        if got is not None:
            _cancel_token += 1
            if _pending is None:
                _pending = got
    _log({"event": "spec_tool", "why": why, "user": (user or "")[:80], "ask_at_final": got is not None})


def command_needs_hunt(ev: dict, tier2_cmd: bool) -> bool:
    """Must a house command look for him again (a face / voice hunt) before it runs? The old rule hunted on any turn without THIS utterance's User voice, so a short phrase with a
    low voice match threw away a standing, fresh auth (cut 8, 2026-11-11, live: authed, tier fresh, face present, voice 0.59 on the first turn, then 'confirming it is you' and
    'I could not confirm you'). Now a STANDING auth - auth true for reason 'ok' (or tools_ok), his face present, nothing contested - passes a non-system command without a hunt; a
    system-* command (off, reboot) still needs this turn's voice. Kill: EAR_BRIDGE_STANDING_AUTH=0 (the old rule)."""
    voice_ok = bool(ev.get("user_voice"))
    face_ok = bool(ev.get("user_present") or ev.get("host_unlocked"))
    tools_ok = bool(ev.get("tools_ok"))
    reason = str(ev.get("auth_reason") or "")
    contested = bool(ev.get("force_reprove")) or reason == "wrong_voice" or reason.startswith("not_user_voice")
    if reason == "host_locked":
        return False
    if contested:
        return True
    if (STANDING_AUTH_ON and not tier2_cmd and face_ok and (tools_ok or (bool(ev.get("auth")) and reason == "ok"))):
        return False
    if not voice_ok:
        return True
    return not (tools_ok and face_ok)


STANDING_AUTH_ON = os.environ.get("EAR_BRIDGE_STANDING_AUTH", "1").strip().lower() not in ("0", "false", "no", "off")


def _job_hold_words(user: str, meta: dict, presence: dict, stamp: dict) -> bool:
    """(build 29 part S, EAR_BRIDGE_JOB_HOLD) Words heard while a document job is in hand (job_hold.py). True = handled here:
    a real stop cuts the job at once and keeps the words held behind it; other words from the identified User are queued as
    the next turn, a listener's remark is ignored, a guest's words neither hold nor cut. False = today's road."""
    global _pending
    if not job_hold.active():
        return False
    wm = wake_match(user)
    is_user = bool(_over_line_owner(presence or {}, stamp or {}, meta or {}))
    d = job_hold.decide(user, is_user=is_user, stop_only=stop_only, named=bool(wm.get("hit")),
                        residual=str(wm.get("residual") or ""))
    who = str(meta.get("person_id") or (meta.get("stamp") or {}).get("person_id") or "?")
    if d["do"] == "pass":
        return False
    if d["do"] == "cut":
        _log({"event": "job_cut", "why": d["why"], "user": user[:100]})
        abort_mouth("job_cut")                    # a real stop also drops the words held behind the job
        note_stop_words(user)
        job_hold.clear("stop")
        heard_roll.note(who, user, "said over her job: she stopped")
        return True
    _log({"event": "job_hold", "why": d["why"], "do": d["do"], "user": user[:100]})
    if d["do"] == "ignore":
        heard_roll.note(who, user, "side talk", lane="room")
        return True
    with _dispatch_lock:
        if _dispatch_busy:
            joined, m = coalesce_followup(_pending, user, dict(meta, over_line_done=True), vocative=False)
            _pending = (joined, m)
            _JOB_HELD["text"] = " ".join(str(joined or "").split())     # b30 12-18: the job hold's own queue
            heard_roll.note(who, user, "queued: she answers after this")
            return True
    return False                                  # the turn just ended: an ordinary turn


_JOB_HELD: dict = {"text": ""}     # b30 12-18: the words the job hold queued behind the job now in hand


def _job_held_pending(extra: str, where: str = "") -> bool:
    """(job_hold.keeps_turn_on) The words waiting are the ones the job hold queued behind a job in hand: they are the next
    turn and never end this one (no abandon, no ask again). False = today's continuation rule."""
    if not (job_hold.on() and job_hold.keeps_turn_on() and job_hold.active()):
        return False
    held = _JOB_HELD.get("text") or ""
    if not extra or " ".join(str(extra).split()) != held:
        return False
    _log({"event": "job_hold_keeps_turn", "where": where, "extra": extra[:80]})
    return True


# b30 12-23 (row 9): ONE CRASHED TURN MUST NOT LEAVE THE BRIDGE DEAF. dispatch() has no outer try; _dispatch_busy is cleared only
# by _finish_dispatch(), so an exception inside a turn left busy set for good and no later turn was taken. The thread's target is
# this guard: any exception = one `dispatch_crashed` row + the traceback to the process log + the clean-up a finished turn runs
# (only while busy is still set, so a turn that already cleaned up is never cleaned twice). Nothing is spoken. Kill:
# EAR_BRIDGE_DISPATCH_GUARD=0 (the bare thread as before).
DISPATCH_GUARD_ON = os.environ.get("EAR_BRIDGE_DISPATCH_GUARD", "1").strip().lower() not in ("0", "false", "no", "off")


def _dispatch_guarded(user: str, meta: dict) -> None:
    try:
        dispatch(user, meta)
    except BaseException as e:      # noqa: BLE001 - the guard must never let a turn's crash leave busy set
        try:
            import traceback
            tb = traceback.extract_tb(e.__traceback__)
            last = tb[-1] if tb else None
            _log({"event": "dispatch_crashed", "type": type(e).__name__,
                  "where": (f"{last.name}:{last.lineno}" if last else ""), "user": str(user or "")[:60]})
            traceback.print_exc()
        except Exception:
            pass
        try:
            with _dispatch_lock:
                still_busy = bool(_dispatch_busy)
            if still_busy:
                _finish_dispatch()
        except Exception:
            pass
        if not isinstance(e, Exception):
            raise


def schedule_dispatch(user: str, meta: dict) -> None:
    global _dispatch_busy, _pending, _cancel_token
    _arr_hold = False                             # (qq) a turn the arrival script holds is asked of no brain
    _arr = wake_state.ARRIVAL.incoming(user, time.time())    # (qq) his words after the grant: his repeat, or his next turn
    if _arr == "drop":
        _log(dict({"event": "held_resend", "dropped_repeat": True, "user": (user or "")[:120]},
                  **{k: v for k, v in (wake_state.ARRIVAL.resend or {}).items() if k in ("cut_in",)}))
        heard_roll.note(str(meta.get("person_id") or "?"), user, "a repeat of what she is answering: dropped")
        return
    if _arr == "next":
        meta = dict(meta, over_line_done=True)
        with _dispatch_lock:
            if _dispatch_busy:
                _pending = coalesce_followup(_pending, user, meta, vocative=False)
                _log({"event": "arrival", "state": "next_turn", "why": "after_resend", "ms": None})
                return
    id_gate.turn_text(user)                       # round 20: a house command's voice fallback reads this turn's label
    # Hard-rail house commands (hybrid/voice/system) — before LLM
    _tp = time.time()
    try:
        presence = _get(PRESENCE, timeout=1.5)
    except Exception:
        presence = {}
    _STAMPS.update(t_turn_in=round(_tp, 3), presence_schedule_ms=int((time.time() - _tp) * 1000))   # 11-25 stamps
    presence = _mark_look_pending(presence)
    stamp = meta.get("stamp") if isinstance(meta.get("stamp"), dict) else {}
    if job_hold.on() and (_speaking or _speak_proc is not None or _dispatch_busy) and _job_hold_words(user, meta, presence, stamp):
        return                                    # part S: a document job in hand holds or ignores these words, or a stop cut it
    # SAID OVER HER LINE (round 15 (b'), over_line.py): not queued behind her line, and not a house command while she
    # speaks; her model decides at once. Her name + a stop word never gets here (the name-interrupt stopped her).
    if ((_speaking or _speak_proc is not None) and over_line.mode() != "off"
            and not wake_answer.ACK.active()      # A1: her short 'Hey.' / 'Hang on.' is not an answer: his words are his turn
            and not (OVER_LINE_ONCE and meta.get("over_line_done"))
            and not wake_match(user).get("hit") and _over_line_owner(presence, stamp, meta)):
        if _in_her_tail():
            _tail_queue(user, meta)
            return
        threading.Thread(target=_over_line_run, args=(user, meta), name="ear-bridge-over-line", daemon=True).start()
        return
    # BAU only: face-authed User + User voice (user_auth_only) or legacy allow
    if not id_gate.gating():
        # round 17, Security ID-only / Off (id_gate.house_command): a house command needs his face at the camera
        # (ID-only) or nothing (Off); never a voice, never the desk hunt
        if id_gate.house_command(user, meta, presence, speak=lambda t: speak_blocking(t, post_cooldown=1.2),
                                 log=_log, fetch=lambda: _get(PRESENCE, timeout=1.0)):
            return
    elif is_user_auth_only():
        ev = evaluate_turn(
            presence,
            stamp,
            person_id=meta.get("person_id"),
            look_pending=_look_pending(presence),
        )
        _arr_hold = _arrival_holds(ev, presence)  # (qq)
        # the User 2026-08-11 command Auth:
        #   voice=the User + face sticky → AUTH execute
        #   else → ensure_user_auth (facefind every patrol stop until the User)
        #   else → noAUTH, no execution
        cmd_m = None
        try:
            from .house_commands import match_control

            cmd_m = match_control(user)
        except Exception:
            cmd_m = None
        tier2_cmd = bool(cmd_m and str(cmd_m.get("cmd", "")).startswith("system"))

        def _ensure_auth_for_command() -> dict:
            return request_ensure_user_auth(ev)

        if cmd_m:
            # Commands always require Auth via voice or door-local face chase.
            # Never execute on session_held alone (non-User inject path).
            voice_ok = bool(ev.get("user_voice"))
            face_ok = bool(ev.get("user_present") or ev.get("host_unlocked"))
            tools_ok = bool(ev.get("tools_ok"))
            need_hunt = command_needs_hunt(ev, tier2_cmd)
            if need_hunt:
                _log(
                    {
                        "event": "house_cmd_ensure_auth",
                        "cmd": cmd_m.get("cmd"),
                        "voice_ok": voice_ok,
                        "face_ok": face_ok,
                        "tier2": tier2_cmd,
                    }
                )
                speak_blocking(
                    "One moment — confirming it is you.",
                    post_cooldown=0.4,
                )
                ens = _ensure_auth_for_command()
                _log({"event": "house_cmd_ensure_auth_result", **{
                    k: ens.get(k)
                    for k in ("auth", "reason", "via", "wall_sec", "user_auth")
                }})
                if not ens.get("auth"):
                    speak_blocking(
                        "I could not confirm you. No house command without Auth.",
                        post_cooldown=1.2,
                    )
                    return
                # refresh presence after hunt
                try:
                    presence = _get(PRESENCE, timeout=1.5)
                except Exception:
                    pass
                ev = evaluate_turn(
                    presence,
                    stamp,
                    person_id=meta.get("person_id"),
                    look_pending=_look_pending(presence),
                )
            # HARD: face chase proving User is present must NOT execute a
            # non-User stamp as control inject (tools_ok / this-turn voice).
            from .house_commands import command_may_execute

            if not command_may_execute(ev):
                _denial_strike = secure_denial_strike(
                    user, str(cmd_m.get("cmd") or ""), meta, presence,
                    **({"face": lambda: guest_face(None)} if guest_traps.on() else {}))
                _denial_visitor = guest_traps.on() and visitor_flash(_denial_strike)
                _log(
                    {
                        "event": "house_cmd_denied_not_user_voice",
                        "intrusion": _denial_strike,
                        "cmd": cmd_m.get("cmd"),
                        "reason": ev.get("auth_reason"),
                        "tools_ok": ev.get("tools_ok"),
                        "user_voice": ev.get("user_voice"),
                        "force_reprove": ev.get("force_reprove"),
                        "pid": meta.get("person_id"),
                    }
                )
                speak_blocking(
                    "Only your voice can run house commands.",
                    post_cooldown=1.2,
                )
                if _denial_visitor:
                    speak_blocking(guest_traps.VISITOR_LINE, post_cooldown=1.2)   # build 26: the fixed line, once
                return
            if try_handle_utterance(
                user,
                meta=meta,
                presence=presence,
                speak=lambda t: speak_blocking(t, post_cooldown=1.2),
            ):
                _log({"event": "house_cmd_handled", "user": user[:120]})
                return
            return
        from .house_commands import command_may_execute

        if not command_may_execute(ev):
            # Skip house commands; fall through to guest/silent dispatch
            _log(
                {
                    "event": "house_cmd_skipped_not_bau",
                    "reason": ev.get("auth_reason"),
                    "user": user[:80],
                    "tools_ok": ev.get("tools_ok"),
                }
            )
        else:
            if try_handle_utterance(
                user,
                meta=meta,
                presence=presence,
                speak=lambda t: speak_blocking(t, post_cooldown=1.2),
            ):
                _log({"event": "house_cmd_handled", "user": user[:120]})
                return
    else:
        if try_handle_utterance(
            user,
            meta=meta,
            presence=presence,
            speak=lambda t: speak_blocking(t, post_cooldown=1.2),
        ):
            _log({"event": "house_cmd_handled", "user": user[:120]})
            return
    with _dispatch_lock:
        if _dispatch_busy:
            # Append continuations so a mid-thought fragment is not replaced
            # by the next breath. A vocative replaces (new call).
            vocative = bool(wake_match(user).get("hit"))
            # round 17 (speculate.py): her turn began on the first part of his sentence and has not opened her mouth:
            # cancelled silently (nothing was played) and asked again with the whole utterance when it ends
            _sp = speculate.restart(user, meta, vocative=vocative, token=_cancel_token)
            if _sp is not None:
                _cancel_token += 1
                _pending = _sp
                _log({"event": "spec_restart", "user": _sp[0][:100], "n": _sp[1].get("spec_restart")})
                return
            # 11-25 (his rule, "user never knows the diff"): a piece joined onto a cancelled draft's whole turn (pending from a
            # speculation restart, her mouth never opened) IS sent with it: no "not sent - queued" row on his heard roll
            _restart_pending = bool(_pending and not vocative and (_pending[1] or {}).get("spec_restart"))
            joined, m = coalesce_followup(
                _pending, user, meta, vocative=vocative
            )
            _pending = (joined, m)
            _log({"event": "coalesce", "user": joined[:100],
                  "keep": "vocative" if vocative else "append"})
            if not _restart_pending:
                heard_roll.note(str(meta.get("person_id") or "?"), user, "queued: she answers after this")
            return
        _dispatch_busy = True
        _reply_begin()                        # the tail rule: her new reply has not all arrived
        asr_barge.AIR.answer_begin()          # round 18: a turn is being answered (side talk starts at her first line)
        if not (meta or {}).get("barge_resume") and not (meta or {}).get("inline_interrupt") and cut_rework.pending() is not None:
            meta = dict(meta or {}, inline_interrupt=True)
        speculate.begin(user, meta, _cancel_token)     # round 17: speculative until her mouth's gate says go
    threading.Thread(
        target=(_dispatch_guarded if DISPATCH_GUARD_ON else dispatch), args=(user, meta), name="ear-bridge-dispatch", daemon=True
    ).start()
    if consider.mode() != "off" and not _arr_hold:   # step 3; (qq) never a held turn's: beside her draft, never in its way (report-only: logs, changes nothing)
        threading.Thread(target=_consider_run, args=(user, _last_reply, _cancel_token, dict(meta or {}), bool(_speaking)),
                         name="ear-bridge-consider", daemon=True).start()


def turn_key(t: dict) -> str:
    return f"{t.get('ts')}|{t.get('text')}|{t.get('person_id')}|{t.get('via')}"


# THE TURNS ALREADY SEEN KEEP THE NEWEST (round 46, the local review of kit crissa-063a2813, 2026-10-23): the record was
# a set trimmed with `set(list(seen)[-300:])` - a set has no order, so the "last 300" were 300 at random, and a turn
# the ear still returned (a wake, a command) could fall out and be acted on again on the next poll. It is ordered by
# when each key was first seen now, and the trim keeps the newest. The sizes are the old ones, as dials: SEEN_TRIM_AT
# (500) is when to trim, SEEN_KEEP (300) how many stay; SEEN_KEEP never goes under twice the turns one poll returns
# (STT_TURNS' n=), so every turn the ear can still hand back is still known. Kill: EAR_BRIDGE_SEEN_ORDERED=0 (the set).
def _poll_n(url: str) -> int:
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        return max(1, int((q.get("n") or ["50"])[0]))      # the ear's own default page is 50 (/v1/turns)
    except (ValueError, TypeError):
        return 50


SEEN_TRIM_AT = int(os.environ.get("EAR_BRIDGE_SEEN_TRIM_AT", "500") or 500)
SEEN_KEEP = max(int(os.environ.get("EAR_BRIDGE_SEEN_KEEP", "300") or 300), 2 * _poll_n(STT_TURNS))
SEEN_ORDERED = os.environ.get("EAR_BRIDGE_SEEN_ORDERED", "1").strip().lower() not in ("0", "false", "no", "off")


class SeenTurns:
    """Turn keys already taken, oldest first; trim() drops the oldest (a dict keeps insertion order)."""

    def __init__(self, keys=()) -> None:
        self._d: dict[str, None] = {}
        for k in keys:
            self.add(k)

    def add(self, key: str) -> None:
        self._d[key] = None

    def __contains__(self, key: object) -> bool:
        return key in self._d

    def __len__(self) -> int:
        return len(self._d)

    def __iter__(self):
        return iter(self._d)

    def trim(self, at: int | None = None, keep: int | None = None) -> None:
        at = SEEN_TRIM_AT if at is None else int(at)
        keep = SEEN_KEEP if keep is None else int(keep)
        if len(self._d) > at:
            for k in list(self._d)[: len(self._d) - keep]:
                del self._d[k]


def new_seen():
    """The bridge's record of turns already taken (SeenTurns; the old set under EAR_BRIDGE_SEEN_ORDERED=0)."""
    return SeenTurns() if SEEN_ORDERED else set()


def trim_seen(seen):
    """Trim the record when it is over SEEN_TRIM_AT: the newest SEEN_KEEP stay (the old random set trim when off)."""
    if isinstance(seen, SeenTurns):
        seen.trim()
        return seen
    if len(seen) > SEEN_TRIM_AT:
        return set(list(seen)[-SEEN_KEEP:])
    return seen


# ONLY TURNS NEWER THAN THIS BRIDGE (the User 2026-10-10, .101: on a restart the bridge started before the ear, gave up
# seeding after six seconds of errors, and then took the ear's whole day of turns as new - about ten old "Hey Crissa"
# wakes in one burst). A turn older than the bridge's own start (less TURN_START_SLACK_S) is never acted on, whatever
# the seed did; the seed waits quietly for the ear (SEED_WAIT_S), and the poll's errors are said once a minute.
# Kill EAR_BRIDGE_ONLY_NEW_TURNS=0.
STARTED_AT = time.time()
TURN_START_SLACK_S = 2.0
SEED_WAIT_S = float(os.environ.get("EAR_BRIDGE_SEED_WAIT_S", "180"))
ONLY_NEW_TURNS = os.environ.get("EAR_BRIDGE_ONLY_NEW_TURNS", "1").strip() != "0"
_QUIET: dict = {}


def turn_is_old(t: dict, started: float | None = None) -> bool:
    if not ONLY_NEW_TURNS:
        return False
    try:
        ts = float(t.get("ts") or 0)
    except (TypeError, ValueError):
        return False
    return bool(ts) and ts < (STARTED_AT if started is None else started) - TURN_START_SLACK_S


def quiet_log(ev: dict, every_s: float = 60.0) -> None:
    """A repeating error (the ear not up yet) is logged once, then at most once every `every_s`."""
    k = str(ev.get("event"))
    now = time.time()
    if now - float(_QUIET.get(k) or 0) >= every_s:
        _QUIET[k] = now
        _log(ev)


# HER QUESTION OPENS THE EAR (round 17, the User 2026-10-13, .101: "maybe should start unpaused" - after Setup's ending
# "Hello! What can we do together?" his first words still needed "Hey Crissa"). Inside a conversation the ear already
# stays open after every reply of hers (idle_sec); a line of hers said by something else - Setup's opening line - left
# it closed. Now a line in her own voice that ends in a question mark, said while no conversation is open and not by
# this bridge, opens the ear when it ends: the same open as the LISTENING chip or a bare "Hey Crissa" (the lamp, the
# session's owner rules: the User or a voice the ear could not name, never another known person), but for
# QUESTION_OPEN_S only. A window, not "the next turn": the ear may write one answer as several turns, and the session's
# own rules already handle that; 20 s is time to think and answer an open question, and a room conversation a minute
# later still needs her name. His answer then extends it like any session turn, so the talk goes on as after a wake;
# with no answer it closes and the log says "Listening off". Never while Setup runs (its questions are answered to
# Setup), never on Lila's, the announcer's or a bench line, never on a line that was stopped.
# Kill: EAR_BRIDGE_QUESTION_OPENS=0.
QUESTION_OPENS = os.environ.get("EAR_BRIDGE_QUESTION_OPENS", "1").strip().lower() not in ("0", "false", "no", "off")
QUESTION_OPEN_S = float(os.environ.get("EAR_BRIDGE_QUESTION_OPEN_S", "20") or 20)
QUESTION_GRACE_S = 8.0                        # her line ended at most this long ago
_HER_GATE_WHO = ("crissa", "zoe", "crissa_her_tts")   # house-speak's speaker key for her voice (_AIR_WHO), whatever her name


def her_question_ended(now: float | None = None, paths=None) -> tuple[float, str] | None:
    """(when it ended, the words) of her newest line that ended in a question within QUESTION_GRACE_S, from the gate
    files that name her lines (house-speak's and this bridge's), or None."""
    now = time.time() if now is None else float(now)
    best = None
    for p in (own_voice_gate_paths() if paths is None else paths):
        try:
            g = json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(g, dict) or g.get("speaking") or str(g.get("notice") or "").strip():
            continue
        if str(g.get("who") or "").strip().lower() not in _HER_GATE_WHO:
            continue
        text = str(g.get("last_reply") or "").strip()
        if not text.rstrip("\"'\u201d\u2019)] ").endswith("?"):
            continue
        try:
            end = float(g.get("air_until") or g.get("updated_ts") or 0.0)
        except (TypeError, ValueError):
            continue
        if end and 0.0 <= now - end <= QUESTION_GRACE_S and (best is None or end > best[0]):
            best = (end, text)
    return best


def setup_running() -> bool:
    """Is Setup walking now (<home>/init-run.json status running)? Its own questions are answered to Setup."""
    try:
        d = json.loads((HOME / "init-run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and d.get("status") == "running"


# SHE HOLDS HER ANSWERS WHILE A WALK IS OPEN (round 41, .101 round 40 F4, the User: "Crissa came on so she was listening and
# responding with Lila listen loop still"): Setup holds her by its own means (her microphone is off until Setup's end), but
# an Add/Edit IDs run walks with her microphone on, and the room's side talk reached her and she answered over Lila's page.
# While any walk runs (<home>/init-run.json running: Setup, an IDs run, a Voice ID again) the turns she hears are dropped
# here, like the tool hold: Lila leads, and the walk hears what it needs by its own route (never this bridge). They come
# back the moment the walk ends. Kill: CRISSA_WALK_HOLDS_ANSWERS=0 (round 40: she answered during an IDs run).
def walk_holds_answers() -> bool:
    if os.environ.get("CRISSA_WALK_HOLDS_ANSWERS", "1").strip().lower() in ("0", "off", "false", "no"):
        return False
    return setup_running()


def _tool_hold_active() -> dict | None:
    """Soft pause while enroll/other exclusive tools own mouth+mic."""
    p = Path(os.environ.get("HOUSE_TOOL_HOLD", "/tmp/house-tool-hold.json"))
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text())
        until = float(d.get("until") or 0)
        if until and time.time() < until:
            return d if isinstance(d, dict) else {"held": True}
    except Exception:
        return None
    return None


def _job_announce(line: str, tag: str = "job_done") -> None:
    """(build 30, T5) A background job's done line: said once Crissa and the User are both quiet (up to 3 minutes of waiting; then it is
    only logged, the board and the sheet already show it). Same speech road as every other line (speak_long)."""
    def _go():
        t0 = time.time()
        while time.time() - t0 < 180.0:
            if not (_speaking or _dispatch_busy or _speak_proc is not None) and not user_speaking_now():
                try:
                    with announce_yield.line(tag):     # b30 12-21: obeys the mic like an answer line
                        speak_long(line, skip_quiet=False)
                        _yielded = announce_yield.dropped()
                    _log({"event": tag + ("_yielded" if _yielded else "_spoken"), "line": line[:200]})
                except Exception as exc:  # noqa: BLE001
                    _log({"event": tag + "_speak_failed", "why": type(exc).__name__})
                return
            time.sleep(2.0)
        _log({"event": tag + "_not_spoken", "line": line[:200]})
    threading.Thread(target=_go, name="job-done-line", daemon=True).start()


def _start_deliverable_shown(get_screen=None, post=None) -> bool:
    """The bridge's start of the kit's own show of a finished deliverable (b31 12-27): main() calls it with no arguments; a test rig whose player
    is fenced passes its own screen reader and post (the same function runs, `_log` is read here at call time)."""
    return deliverable_shown.start(_log, get_screen or _screen_now, DISPLAY_TOOL_URL, post=post)


def _start_job_queue() -> None:
    """(build 30, T5 / T6; CRISSA_JOB_QUEUE, default off) the queue's worker, its judge kind, its speech and its screen. Other kinds (the
    helpers page) register themselves on job_queue before this runs."""
    if not job_queue.on():
        return
    judge_call.register()
    from . import helpers_call                       # build 30 T3/T4: kind 'helpers' (uses the brain: waits on the gate per chat)
    helpers_call.register_on(job_queue)
    job_queue.set_announcer(_job_announce)
    job_queue.set_screen_sink(lambda step: display_call.job_step_send(step, DISPLAY_TOOL_URL))
    job_queue.set_work_sink(lambda ev, jid, **kw: display_call.job_work(ev, jid, DISPLAY_TOOL_URL, **kw))   # b30 12-19 CRISSA_JOB_WORK_STEPS
    display_call.set_job_work_log(_log)                      # 12-19: one 'job_work' row per decision (why the work page did or did not open)
    job_queue.start()
    _log({"event": "job_queue_started", "kinds": job_queue.kinds()})


def _start_share_watch() -> None:
    """(build 30, D7; CRISSA_SHARE_WATCH, default off) a new file or folder in her documents folders is offered, once it stops growing:
    aloud on the quiet road (no names by default), on screen with the names, and in her next User-level turns."""
    from . import share_watch
    if not share_watch.on():
        return

    def _screen(msg: str) -> None:
        display_call.job_step_send({"round": 0, "tool": "documents", "title": msg[:160], "stage": "note", "highlight": "",
                                    "source_ref": "", "flag": "", "payload": {"message": msg[:300]}, "ts": time.time()},
                                   DISPLAY_TOOL_URL)
    share_watch.start(announce=lambda line: _job_announce(line, tag="share_offer"), screen=_screen, log=_log)
    _log({"event": "share_watch_started", "folders": len(share_watch.folders())})


def _mail_user_in_room() -> bool:
    """(b30 12-23) the presence read the bridge already uses: is the identified User in the room? No brain call."""
    p = _get(PRESENCE, timeout=0.45) or {}
    user = p.get("user") if isinstance(p.get("user"), dict) else {}
    return bool(p.get("user_auth") or user.get("auth") or p.get("user_present") or user.get("user_present")
                or p.get("user_face_sticky") or user.get("user_face_sticky"))


def _mail_round_end(why: str = "end") -> None:
    """(b30 12-23) A mail round ended (the End key, its hour, any close): the holders are cleared and the conversation starts fresh,
    as an Office close does."""
    try:
        cleared = office_clean.clear_holders()
    except Exception:  # noqa: BLE001
        cleared = ["failed"]
    _log({"event": "mail_round_closed", "why": str(why)[:40], "cleared": cleared})
    _CONVO.clear()
    clear_session_board()


def _start_mail_watch() -> None:
    """(b30 12-23, mail job 2) the mail watch's thread and the round's end hook. The thread looks only with the User's stored yes."""
    from . import mail_watch

    def _screen(msg: str) -> None:
        display_call.job_step_send({"round": 0, "tool": "mail", "title": msg[:160], "stage": "note", "highlight": "",
                                    "source_ref": "", "flag": "", "payload": {"message": msg[:300]}, "ts": time.time()},
                                   DISPLAY_TOOL_URL)
    mail_watch.set_end_hook(_mail_round_end)
    t = mail_watch.start(announce=lambda line: _job_announce(line, tag="mail_watch"), screen=_screen,
                         board=lambda text: display_call.put_board(DISPLAY_TOOL_URL, text), present=_mail_user_in_room, log=_log)
    _log({"event": "mail_watch_started", "thread": bool(t)})


MANUAL_REINDEX_WAIT_S = 120.0


def _reindex_default() -> dict:
    from . import own_tools
    return own_tools.reindex()


def _start_manual_reindex(wait_s: float | None = None, run=None) -> "threading.Thread | None":
    """(build 30, her manual) the tool manifests, skills and workspace pages are made again, and her lookups read what is
    newer, in a thread of its own a couple of minutes after the start: after she is ready, never on a turn's path. Kill
    CRISSA_MANUAL=0. The nightly dream run does the same."""
    try:
        import crissa_manual as _m
        if not _m.on():
            return None
    except Exception:  # noqa: BLE001
        return None

    def _go() -> None:
        try:
            time.sleep(MANUAL_REINDEX_WAIT_S if wait_s is None else wait_s)
            got = (run or _reindex_default)()
            _log({"event": "manual_reindex", "pages": len(got.get("pages") or []), "reread": got.get("reread", 0),
                  "lane": got.get("lane", "")})
        except Exception as ex:  # noqa: BLE001 - never in the bridge's way
            _log({"event": "manual_reindex_failed", "why": str(ex)[:160]})
    t = threading.Thread(target=_go, name="manual-reindex", daemon=True)
    t.start()
    return t


def main() -> int:
    from . import page_stamp
    page_stamp.set_log(_log)                  # b30 12-20: one 'page_stamp' row per stamped page
    _start_job_queue()
    project_current.start(_log)                        # b31 12-24 (CRISSA_PROJECT_CURRENT): the keep-current listener and its timer
    _start_deliverable_shown()                         # b31 12-27 (CRISSA_DELIVERABLE_SHOWN): the queue's listener
    from . import folder_facts as _ff
    _ff.set_log(_log)                                  # b31 12-27 (S100 A, CRISSA_PROJECT_FOLDER_FACTS): the would-be note's log row
    _start_share_watch()
    _start_mail_watch()
    _start_wind_down()
    _start_manual_reindex()
    seen = new_seen()                         # round 46: ordered, the trim keeps the newest (SeenTurns)
    gather_until = 0.0
    buf: list[str] = []
    meta: dict = {}
    session_until = 0.0
    cmd_until = 0.0  # locked-voice window after any vocative for voice-on/off
    last_speech_in_gather = 0.0
    cut_mid_sentence = False
    free_session_id: str | None = None
    session_profile = "crissa"
    session_route = "direct"
    session_addressed: str | None = None
    session_owner: str | None = None          # the speaker who opened the session (2026-10-10)
    _hold_logged = False
    _walk_hold_logged = False                 # round 41 (F4): a walk's hold said once each way
    session_looking = False
    q_seen = 0.0                              # round 17: her last question already acted on (or heard in a session)

    def session_live(now: float) -> bool:
        """One expression of "the session is open".

        The hear gate, the follow-up branch and the expiry check must not
        disagree. MEASURED 2026-08-28 16:41:09: they did. The expiry refused
        to drop the session while she was thinking (gateway 14.6s) or speaking
        (18.0s), so no session_end was ever logged — but the gate read the bare
        `now <= session_until` and reported paused, and the User's follow-up was
        crissa_skip'd. He was deaf-by-mistake for 33s inside a live session.

        MEASURED 2026-08-30 14:20: wake 14:20:29, session_end 14:20:45
        (Yeah? + SESSION_SEC), follow-up ASR 14:20:50 `crissa_skip why:paused`.
        He started talking while the session was still open; the turn landed
        after idle because drop ignored in_utterance (keyboard-VAD fear).
        Hold while the ear is packing/decoding, capped so stuck VAD cannot
        keep LISTENING forever.
        """
        if not session_until:
            return False
        # Comms Hold is not read here: it only lengthened session_until.
        if now <= session_until:
            return True
        # Still thinking or still talking: the turn is not over.
        if _dispatch_busy or _speaking:
            return True
        if (globals().get("_session_extend_until") or 0.0) > now:
            return True
        if ear_still_hearing() and (now - session_until) < 20.0:
            return True
        return False

    def hold_session(now: float, pid: str | None = None, for_s: float | None = None) -> None:
        """Open or extend the spoken session. Camera look only on the open. for_s: a shorter first window (round 17,
        her question opens the ear); any turn in it extends by the usual idle window."""
        nonlocal session_until, session_looking, session_owner
        was = session_until
        until = now + (float(for_s) if for_s else idle_sec(bool(globals().get("_comms_hold"))))
        session_until = max(was, until) if was else until
        _set_hear_session(True)
        if not was and after_end.close("opened"):
            _log({"event": "after_end", "act": "close", "why": "opened"})
        if not session_open_needs_look(was, session_looking):
            return
        if not was:
            board_keep()                            # what she showed stays for the new session
            session_owner = pid or None             # the speaker who opened it (session_follow_ok)
        session_looking = True
        globals()["_session_looking"] = True
        globals()["_session_look_at"] = time.time()  # _look_pending: the ear's in-flight mark runs from here
        def _look_on() -> None:
            out = request_session_look(
                on=True, person_id=pid, reason="session_open"
            )
            _log(
                {
                    "event": "session_look",
                    "on": True,
                    "pid": pid,
                    "hour": (out or {}).get("hour"),
                    "stop": (out or {}).get("stop"),
                    "skipped": (out or {}).get("skipped")
                    or (out or {}).get("skipped_look"),
                    "error": (out or {}).get("error"),
                }
            )

        threading.Thread(
            target=_look_on,
            daemon=True,
            name="session-look-on",
        ).start()

    def drop_session(*, board: bool = True) -> None:
        """Close the spoken session and home the camera."""
        nonlocal session_until, session_looking, session_owner
        nonlocal free_session_id, session_profile, session_route, session_addressed
        session_until = 0.0
        session_owner = None
        if after_end.hold_clears():
            _after_end_watch()                   # b30 12-17: the job's kept results wait for the window's end
        else:
            job_hold.clear("session_end")        # part S: the session's end takes the job's kept results with it (dark)
        globals()["_session_looking"] = False
        _held_said["on"] = False                    # a new conversation may say its held line once again
        globals()["_comms_hold"] = False
        globals()["_session_hold_req"] = None
        _set_hear_session(False)
        free_session_id = None
        session_profile = "crissa"
        session_route = "direct"
        session_addressed = None
        if session_looking or globals().pop("_arrival_look", False):
            session_looking = False
            threading.Thread(
                target=request_session_look,
                kwargs={"on": False, "reason": "session_end"},
                daemon=True,
                name="session-look-off",
            ).start()
        if board:
            clear_session_board_later()

    def end_timed_out_session(now: float) -> bool:
        """One place that declares a timed-out session ended (log row, listening off, the after-end window, the drop).
        Called at the end of a pass and, with the after-end window on, when a line arrives first. Idempotent: once
        dropped, session_until is 0 and nothing more happens."""
        if not session_idle_should_drop(now, session_until, live=session_live(now), gather=bool(gather_until)):
            return False
        _log({"event": "session_end"})
        listening_off("timeout")
        _after_end_open("timeout")
        drop_session(board=True)
        return True

    def keep_by_voice_clock(now: float) -> None:
        """b30 12-17 (after_end.py, EAR_BRIDGE_IDLE_FROM_VOICE): the quiet window counts from the end of her voice (a job-done
        line, a callout), at least 60 s around a job. One place, read before a line is judged and at the end of a pass."""
        nonlocal session_until
        if not (session_until and now > session_until and after_end.voice_clock_on()):
            return
        _ku = after_end.keep_until(session_until, float(_SPOKE.get("end") or 0.0),
                                   idle_sec(bool(globals().get("_comms_hold"))), job=_job_near(now))
        if _ku > session_until:
            _log({"event": "session_kept", "why": "voice_end", "for_s": round(_ku - now, 1), "job": _job_near(now)})
            session_until = _ku

    def settle_timeout_before_line(t: dict, now: float) -> bool:
        """b31 12-29 (EAR_BRIDGE_AFTER_END = 1): a line meets a session whose quiet window has run out but whose end is not yet
        declared (declared at the end of the pass). Declare it first, so the line goes to the after-end judgement and not to
        'paused'. True = the line's speech BEGAN inside the window: this one line is judged as said in the session. The clock is
        not moved here: only a line that is taken extends it, so room speech can never hold the session open."""
        if after_end.mode() != "on" or not session_until or now <= session_until:
            return False
        keep_by_voice_clock(now)
        if not session_idle_should_drop(now, session_until, live=session_live(now), gather=bool(gather_until)):
            return False
        try:
            s0 = float(t.get("speech_start_ts")) if t.get("speech_start_ts") is not None else None
        except (TypeError, ValueError):
            s0 = None
        if s0 is not None and s0 <= session_until:
            _log({"event": "line_in_window", "late_s": round(now - session_until, 1)})
            return True
        end_timed_out_session(now)
        return False

    # Never inherit last week's mouth: truncate speech jsonl + TTS gate +
    # chalkboard. Stuck speaking=true used to deafen omni across a kill.
    try:
        _reset_speech_logs()
    except Exception:
        pass
    privacy_close("bridge start", board=False)      # part Q: a fresh process has no document open
    if session_clear_on():                          # 11-28: a page left up before this start is cleared like a pause's
        threading.Thread(target=clear_left_board_at_start, daemon=True, name="board-left-up").start()
    start_abort_listener()
    if team.on():                                 # 12-03 (CRISSA_TEAM=1, dark): a finished job's one line, when idle
        threading.Thread(target=team.announcer, args=(_team_idle, lambda line: speak_blocking(line, skip_quiet=True)),
                         kwargs={"log": _log}, name="team-lines", daemon=True).start()

    _log(
        {
            "event": "start",
            "poll": POLL,
            "bare_wake": "immediate_ack",
            "gather_sec": GATHER_SEC,
            "session_sec": SESSION_SEC,
            "speak_quiet_sec": speculate.gap(SPEAK_QUIET_SEC),
            "flush_fast_sec": FLUSH_FAST,
            "speculate": speculate.on(),
            "mouth_filter": "tts_echo_veto",
            "own_voice": own_voice.mode(),
            "own_voice_armed": sorted(own_voice.ARMED) if own_voice.mode() == "drop" else [],
            "wake": "vocative-crew+ada+argus",
        }
    )

    # Retry seed — rail-stt may still be binding after joint restart (seed miss
    # re-dispatches history as new wakes; the User 2026-08-09).
    seeded = False
    seed_end = time.time() + SEED_WAIT_S
    attempt = 0
    while time.time() < seed_end:                    # wait for the ear quietly (2026-10-10)
        attempt += 1
        try:
            data = _get(STT_TURNS, timeout=5.0)
            for t in data.get("turns") or []:
                seen.add(turn_key(t))
            seeded = True
            _log({"event": "seed_ok", "n": len(seen), "attempt": attempt})
            break
        except Exception as e:
            quiet_log({"event": "seed_wait", "error": str(e)[:120], "attempt": attempt,
                       "note": "waiting for the ear to answer"}, every_s=30.0)
            time.sleep(1.0)
    if not seeded:
        _log({"event": "seed_gave_up", "note": "turns older than this bridge's start are still skipped"})

    voice_edge_prev: bool | None = None

    while True:
        try:
            now = time.time()
            # A pause REQUEST (wall chip / CP / voice-pause) and the Voice
            # on/off EDGE both close the session now. the User 2026-08-28: a
            # toggle must land in PAUSED, and clicking LISTENING must not wait
            # out the idle window. Voice off used to drop the session only when
            # the NEXT utterance arrived, so a private conversation started
            # with her still nominally listening.
            if globals().get("_session_pause_req"):
                globals()["_session_pause_req"] = False
                globals()["_session_open_req"] = False
                globals()["_session_extend_until"] = 0.0
                if session_until:
                    _log({"event": "session_end", "why": "pause_request"})
                    listening_off("pause_request")
                    _after_end_open("pause_request")
                    drop_session(board=True)
            if globals().get("_session_open_req"):
                globals()["_session_open_req"] = False
                if voice_on_cached():
                    hold_session(now)
                    _log({"event": "session_open", "why": "chip"})
            voice_now = voice_on_cached()
            if voice_edge_prev is not None and voice_now != voice_edge_prev:
                _log({"event": "voice_edge", "on": voice_now})
                globals()["_session_extend_until"] = 0.0
                if session_until:
                    _log({"event": "session_end", "why": "voice_edge"})
                    listening_off("voice_edge")
                    _after_end_open("voice_edge")
                    drop_session(board=True)
            voice_edge_prev = voice_now
            hold_req = globals().get("_session_hold_req")
            if hold_req is not None:
                # After pause/open/voice_edge so explicit pause wins.
                globals()["_session_hold_req"] = None
                want = bool(hold_req)
                if want:
                    if session_until:
                        globals()["_comms_hold"] = True
                        # the open session gets the long window from now
                        session_until = max(session_until, now + COMMS_HOLD_SEC)
                        _log({"event": "comms_hold", "on": True, "sec": COMMS_HOLD_SEC})
                    else:
                        globals()["_comms_hold"] = False
                        _log({"event": "comms_hold", "on": False, "why": "no_session"})
                else:
                    was = bool(globals().get("_comms_hold"))
                    globals()["_comms_hold"] = False
                    if was and session_until:
                        # Release is BAU again: a fresh SESSION_SEC from now.
                        session_until = now + SESSION_SEC
                    if was:
                        _log({"event": "comms_hold", "on": False})
            # Active/LISTENING + mouth open: cut PA now, do not wait for the
            # finished STT turn (that delay was the "took awhile" barge).
            if PA_PLAY.is_file() and session_live(now) and ear_still_hearing():
                pa_yield_for_hear({"user_ready": True}, session_open=True)
            # Enroll / tool hold: do not wake Crissa or speak over the mic
            th = _tool_hold_active()
            if th:
                if not _hold_logged:
                    _log(
                        {
                            "event": "tool_hold_pause",
                            "reason": th.get("reason"),
                            "owner": th.get("owner"),
                            "until_local": th.get("until_local"),
                        }
                    )
                    _hold_logged = True
                # clear in-flight gather so we don't fire after hold ends
                gather_until = 0.0
                buf = []
                meta = {}
                time.sleep(max(POLL, 0.5))
                continue
            if _hold_logged:
                _log({"event": "tool_hold_resume"})
                _hold_logged = False
            if walk_holds_answers():
                if not _walk_hold_logged:
                    _log({"event": "walk_hold", "on": True, "why": "a walk is open (Setup or Add/Edit IDs): Lila leads"})
                    _walk_hold_logged = True
                gather_until = 0.0
                buf = []
                meta = {}
                try:
                    for t in ((_get(STT_TURNS, timeout=4.0) or {}).get("turns") or []):   # heard meanwhile: never answered later
                        seen.add(turn_key(t))
                except (OSError, ValueError):
                    pass
                time.sleep(max(POLL, 0.5))
                continue
            if _walk_hold_logged:
                _log({"event": "walk_hold", "on": False})
                _walk_hold_logged = False
            # HER QUESTION OPENS THE EAR (round 17, QUESTION_OPENS): a question of hers that ended while no
            # conversation was open, said by something other than this bridge (Setup's opening line).
            if session_until or gather_until or _speaking or _speak_proc is not None or _dispatch_busy:
                q_seen = now                      # inside a conversation, or her own reply: nothing to open
            elif QUESTION_OPENS:
                q = her_question_ended(now)
                if q and q[0] > q_seen and voice_on_cached() and not setup_running():
                    q_seen = q[0]
                    if after_end.owns_answer(now):
                        # b30 12-22 (EAR_BRIDGE_AFTER_END_OWNS_ANSWER): the check line 'is that to me?' is the window's own
                        # question; opening a session on it closed the window and threw the held line away.
                        _log({"event": "session_open_skipped", "why": "after_end_owns_answer", "text": q[1][:80]})
                    else:
                        hold_session(now, None, for_s=QUESTION_OPEN_S)
                        _log({"event": "session_open", "why": "her_question", "text": q[1][:80],
                              "for_s": QUESTION_OPEN_S})
            _spec_st = speculate.before_poll()      # round 17: the ear as of now, before this fetch (speculate.py)
            data = _get(STT_TURNS, timeout=4.0)
            new = []
            for t in data.get("turns") or []:
                k = turn_key(t)
                if k in seen:
                    continue
                seen.add(k)
                if turn_is_old(t):                     # the ear's backlog from before this bridge started
                    continue
                # Camera describe stays on omni. Do not journal it as wake.
                if is_oracle_feed(t) or not is_spoken_via(t):
                    continue
                new.append(t)
            new.reverse()
            if not new and (_aet := _after_end_due(time.time(), session=bool(session_until))):
                hold_session(time.time(), _aet.get("person_id"))   # b31 12-29: the brain says it was to her
                new = [_aet]                  # every line since the end, in order, heard as one turn

            for t in new:
                text = (t.get("text") or "").strip()
                if not text:
                    continue
                _bt = asr_barge.STATE.is_turn(t)       # round 17: the utterance that cut her line (asr_barge)
                # Measured mishearings (config/heard-corrections.json), before anything reads the turn.
                try:
                    from .heard_corrections import apply as _heard_fix
                    text = _heard_fix(text)
                except Exception:  # noqa: BLE001 - a broken table never drops a turn
                    pass

                # "Hey" + a near-name from the recognised User is her name (round 16 (d), wake.user_near_wake)
                _nw = user_near_wake(text, ask_ok=bool(_speaking or _speak_proc is not None
                                                        or resume_pending(time.time())))
                if _nw is not None:
                    _st_nw = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
                    _pid_nw = str(t.get("person_id") or _st_nw.get("person_id") or "").strip().lower()
                    if (_pid_nw and _pid_nw == user_id_from_mode() and not wake_media(_st_nw)) \
                            or id_gate.any_voice_wakes(_st_nw):           # round 17: any voice outside Security On
                        _log({"event": "near_name_wake", "heard": text[:80], "text": _nw[:80], "pid": _pid_nw})
                        text = _nw
                        t["text"] = text

                # Always mark seen. House mouth = embedding veto, not a mute clock.
                if is_mouth_echo(t):
                    wm_echo = wake_match(text)
                    # Vocative while her mouth is idle is him, not Cosy
                    # (measured 2026-09-09 06:24: "Hey Zoe, can you hear me?"
                    # tts_sim 0.51, speaking=false, never reached the gate).
                    if not (
                        _speaking or _speak_proc is not None or house_mouth_on_air()
                    ):
                        _log(
                            {
                                "event": "mouth_drop_pass",
                                "why": "idle_mouth",
                                "text": text[:80],
                                "tts_sim": ((t.get("stamp") or {}).get("tts_veto") or {}).get(
                                    "tts_fp_sim"
                                ),
                            }
                        )
                    elif not _played_voice_words(t, text):
                        _log(
                            {
                                "event": "mouth_drop",
                                "text": text[:80],
                                "tts_sim": ((t.get("stamp") or {}).get("tts_veto") or {}).get(
                                    "tts_fp_sim"
                                ),
                            }
                        )
                        _barge_aside(_bt, "her own voice (mouth echo)")
                        continue

                # Her own voice must not come back as a guest (the User 2026-09-30). EAR_BRIDGE_OWN_VOICE=drop
                # arms the rules in EAR_BRIDGE_OWN_VOICE_RULES (1 + 2 by default; rule 3 reports). Checked
                # before the turn touches any session state.
                if own_voice.mode() != "off":
                    try:
                        _st = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
                        _idle = not (_speaking or _speak_proc is not None or house_mouth_on_air())
                        # a barge-in over her line ("hey Chris, stop!") is a vocative too (round 14)
                        _wk = bool(wake_match(text).get("hit")) or (not _idle and bool(barge_match(text).get("hit")))
                        _wk = _wk or _bt              # round 17: the turn that cut her is a barge-in (only her words go)
                        # Every line she said, whoever spoke it (house-speak's gate as well as this bridge's), and
                        # whether this turn's VOICE is the User's (a face alone at a fixed camera is not), round 13.
                        _SAY.sync_gates(own_voice_gate_paths())
                        try:
                            from .user_mode import _voice_is_user
                            _ov_uid = user_id_from_mode()
                            _ov_user = bool(_ov_uid) and bool(_voice_is_user(
                                _st, (t.get("person_id") or _st.get("person_id") or None), _ov_uid)[0])
                        except Exception:  # noqa: BLE001
                            _ov_user = False
                        ov = own_voice.verdict(
                            t, _SAY, guest=not (t.get("person_id") or _st.get("person_id")),
                            idle_wake=(_idle and _wk) or bool(t.get("print_fact_words")), wake=_wk, user_voice=_ov_user)
                    except Exception as e:  # noqa: BLE001 - a filter must never deafen her
                        ov = {"rule": None}
                        _log({"event": "own_voice_error", "error": str(e)[:160]})
                    if ov.get("rule"):
                        _ov_drop = own_voice.drops(ov.get("rule"))
                        _log({"event": "own_voice", "mode": own_voice.mode(),
                              "dropped": _ov_drop, "text": text[:80], **ov})
                        if _ov_drop:
                            if ov.get("rule") == "on_air_not_user":
                                # (d) his attempt may be in it: on the log, marked not sent (round 15)
                                heard_roll.note(str(t.get("person_id") or _st.get("person_id") or "?"), text,
                                                "not sent: taken for her own voice")
                            _barge_aside(_bt, "her own voice (%s)" % ov.get("rule"))
                            continue
                    elif ov.get("strip") is not None and own_voice.mode() == "drop":
                        # his barge-in over her line: only his words go on (round 13)
                        _log({"event": "own_voice_strip", "text": text[:80], "kept": ov["strip"][:80],
                              "match": ov.get("match")})
                        text = ov["strip"]
                        t["text"] = text
                        if not text:
                            _barge_aside(_bt, "her own words only")
                            continue

                # b30 12-22 (own_verdict.py, EAR_OWN_VERDICT = report | 1 | 0): the ear's ONE verdict on a pickup over her line,
                # read once, before any road acts on its words. Report (default): one `own_verdict` row, nothing changes.
                # Mode 1: a NOBODY turn (a low voice print AND the echo level) is dropped here; an UNMATCHED turn with a low
                # print does not inherit the session owner's name (the session block below). Stop words and her name are exempt.
                if own_verdict.gate(t, text, exempt_fn=lambda: _own_exempt(t, text), log=_log) == "refuse":
                    _barge_aside(_bt, "no voice at the echo level (own verdict)")
                    if _bt:
                        _hold_refused()          # b30 12-22 evening: the refused turn of a hold ENDS the hold (it never reaches _mic_hold_turn)
                    continue
                if t.pop("own_judge", None):
                    # b30 step B4 (EAR_BRIDGE_OWN_TO_JUDGE = 1): the print is a fact for the judge, not a gate; nothing is dropped
                    _own_to_judge_hook(t, text, bool(_bt), {"session_id": free_session_id, "profile": session_profile,
                                                           "route": session_route, "addressed": session_addressed})
                    continue
                own_verdict.would_row(t, text, exempt_fn=lambda: _own_exempt(t, text), log=_log, held=bool(_bt),
                                      facts_fn=lambda _o: _judge_facts_row(_o))     # report only: one row, no brain call

                now = time.time()
                # Room speech always counts as hearing (mouth wait, ID, logs).
                # Pause only gates her *reply*.
                globals()["_last_user_speech"] = now
                if not _bt:
                    asr_barge.STATE.other_turn()     # round 17: someone speaks again; no resume of a false cut
                wm = wake_match(text)
                line_in_window = settle_timeout_before_line(t, now)
                sess_open = bool(
                    session_live(now) or line_in_window
                    or (gather_until and now <= gather_until)
                )
                if not sess_open and not wm.get("hit") and late_answer_open(now):
                    sess_open = True                  # round 27: his late answer to her question
                    hold_session(now, t.get("person_id"))
                    _log({"event": "late_answer", "text": text[:80], "pid": t.get("person_id")})
                if not sess_open and after_end.live(now):
                    _ae_turn = _after_end_hear(t, text, now, bool(wm.get("hit")))
                    if _ae_turn:
                        text = _ae_turn               # his yes: every line since the end, in order, as one turn
                        t["text"] = text
                        sess_open = True
                        hold_session(now, t.get("person_id"))
                _uid = user_id_from_mode()
                _np = user_voice_prints(_uid)
                gate = classify_hear(
                    t, session_open=sess_open, uid=_uid,
                    user_has_prints=(None if _np is None else _np > 0),
                    resume_pending=(not sess_open) and resume_pending(now),
                )
                if gate.get("unpause") and wm.get("hit"):
                    hold_session(now, t.get("person_id"))
                if gate.get("resume"):
                    # round 16 (c): his continue lifts the pause; the line goes on as a session turn
                    hold_session(now, t.get("person_id"))
                    sess_open = True
                    _log({"event": "pause_lift", "text": text[:80], "pid": t.get("person_id"),
                          "sole_user": gate.get("sole_user")})
                # Face-shell chat wisp reads these on the turn ring.
                try:
                    t["crissa_hears"] = bool(gate["crissa_hears"])
                    t["log_user"] = bool(gate["log_user"])
                    t["log_room"] = bool(gate["log_room"])
                except Exception:
                    pass
                _log(
                    {
                        "event": "hear_gate",
                        "to_her": gate["to_her"],
                        "paused": gate["paused"],
                        "unpause": gate.get("unpause"),
                        "guest_rails": gate.get("guest_rails"),
                        "user_ready": gate.get("user_ready"),
                        "crissa_hears": gate["crissa_hears"],
                        "log_user": gate["log_user"],
                        "log_room": gate["log_room"],
                        "pid": gate["person_id"],
                        "media": gate["media"],
                        "no_print": gate.get("no_print"),
                    }
                )
                st_heard = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
                _log(
                    {
                        "event": "heard",
                        "text": text[:80],
                        "pid": t.get("person_id"),
                        "via": t.get("via") or "ear",
                        "beam_angle": st_heard.get("beam_angle"),
                        "paused": gate["paused"],
                        "crissa_hears": gate["crissa_hears"],
                    }
                )
                if (READY_NOTICE and gate["paused"] and not gate["crissa_hears"] and not sess_open and not gate.get("unpause")
                        and not wake_match(text).get("hit")):
                    ready_notice()            # (b29 I-4) send-only: room speech, not addressed to her
                if gate["crissa_hears"] or sess_open:
                    after_end.session_line(text, gate["person_id"], _uid)   # b31: what the ended session was about
                    _ff_turn(True)            # (her face first) a voice turn is open from his words
                    quiet_state.heard()       # b30 F1: he was just heard (background brain work waits a few seconds)
                    note_heard_words(text)    # 11-27: words reached her (the wake ack's skip needs these, not the flags)
                    stall_end("he speaks", by="heard")    # 2026-11-29: a stall in flight ends (EAR_BRIDGE_STALL_END, dark)
                pa_yield_for_hear(gate, session_open=sess_open)
                if display_call.keep_heard(text) and (gate["crissa_hears"] or sess_open):
                    board_pin(True)           # "leave it up": the sheet skips the clear after her pause
                if (display_call.take_down_heard(text)
                        and (gate["crissa_hears"] or sess_open or _speaking or _speak_proc is not None or _dispatch_busy)
                        and _display_take_down(text, t)):
                    continue          # round 27: "take it down" is done at once, over her answer too
                if impress_call.active() and impress_call.stop_heard(text) and _impress_fast_stop(text, t):
                    continue          # b30 G3: "Stop" / "Hands off" immediately pauses Impress control and hands it back
                if (not _bt and work_warning.on()
                        and _work_warning_turn(t, text, now, gate, sess_open, session_owner, {
                            "kind": "session", "person_id": t.get("person_id") or meta.get("person_id"),
                            "stamp": t.get("stamp") or meta.get("stamp"), "session_id": free_session_id or meta.get("session_id"),
                            "profile": session_profile, "route": session_route, "addressed": session_addressed})):
                    hold_session(now, t.get("person_id"))   # 2026-11-29: held for her warning, or his answer to it
                    continue
                if (_bt and asr_barge.STATE.cur.get("cut_why") == "three_words" and not wake_match(text).get("hit")
                        and not barge_match(text).get("hit") and not stop_only(text)):
                    # .101 round 28: three words of someone's cut her; her model decides (_three_word_run)
                    _m3 = {**_own_meta(t), "kind": "session", "person_id": t.get("person_id"), "stamp": t.get("stamp"), "text": text,
                           "session_id": free_session_id, "profile": session_profile, "route": session_route,
                           "addressed": session_addressed}
                    threading.Thread(target=_three_word_run, args=(text, _m3), name="ear-bridge-three-words",
                                     daemon=True).start()
                    continue
                if (_bt and asr_barge.STATE.cur.get("cut_why") == mic_hold.CUT_WHY
                        and _mic_hold_turn(t, text, now, gate, sess_open, session_owner, {
                            "kind": "session", "session_id": free_session_id, "profile": session_profile,
                            "route": session_route, "addressed": session_addressed})):
                    hold_session(now, t.get("person_id"))   # build 30: the words of a voice that held her line
                    continue
                if name_interrupt_hit(
                    text,
                    speaking=_speaking or (_speak_proc is not None) or _bt,   # round 17: the turn that cut her
                    busy=_dispatch_busy,
                    stamp=st_heard,
                    person_id=t.get("person_id") or gate.get("person_id"),
                ):
                    _bm = barge_match(text)
                    residual = str(_bm.get("residual") or "").strip()
                    abort_mouth("name_interrupt")
                    gather_until = 0.0
                    buf = []
                    last_speech_in_gather = 0.0
                    cut_mid_sentence = False
                    _stop_only = _name_residual_stops(residual)
                    _name_taken(text, "name_interrupt", t.get("person_id"))      # b30 (dark): the log row says Crissa
                    note_stop_words(text)            # round 16: "stop for good" closes the reading
                    _log(
                        {
                            "event": "name_interrupt",
                            "text": text[:80],
                            "residual": residual[:100],
                            "pid": t.get("person_id"),
                            "via": _bm.get("via"),
                            "stop_only": _stop_only,
                        }
                    )
                    if _stop_only and residual and sheet_down.on() and sheet_down.STATE["title"]:
                        # 12-05 13:58 gap: "Okay Crissa, that's good" over her reading: her page comes down too
                        threading.Thread(target=_sheet_down_on_stop,
                                         args=(text, {"person_id": t.get("person_id"), "stamp": st_heard}),
                                         name="ear-bridge-sheet-down-stop", daemon=True).start()
                    if not residual or _stop_only:
                        continue            # "stop" / "wait" / "one second" after her name: stopped, nothing asked
                    if _bm.get("via") == "barge":
                        # her name as the ear wrote it ("Chris"): the ask below goes on as addressed to her
                        text = speculate.carry_end_mark(text, "Hey Crissa, " + residual)   # b31: keep the heard end mark
                        t["text"] = text
                    # Residual ask: fall through to the vocative path below.
                elif not _bt and _barge_turn_cut(t, text, now):
                    _bt = True        # round 17: the ear's looks missed it; the whole decode cuts her (no over-line ask)
                elif not _bt and _sentence_yield_turn(t, text, now, gate, sess_open, session_owner, {
                        "kind": "session", "session_id": free_session_id, "profile": session_profile,
                        "route": session_route, "addressed": session_addressed}):
                    hold_session(now, t.get("person_id"))   # b30 12-19: his words over a swallowed sentence, routed
                    continue
                elif not _bt and _continuation_yield_turn(t, text, now, gate, sess_open, session_owner, {
                        "kind": "session", "session_id": free_session_id, "profile": session_profile,
                        "route": session_route, "addressed": session_addressed}):
                    hold_session(now, t.get("person_id"))   # build 30: the rest of his turn, taken (she stops at a piece's edge)
                    continue
                elif not _bt and _side_talk_turn(t, text, now, gate, sess_open):
                    continue          # round 18: said over her answer with no interrupt word: the log's, never hers

                now = time.time()
                if cmd_until and now > cmd_until:
                    cmd_until = 0.0
                wm_lock = wake_match(text)
                if wm_lock.get("hit") and not voice_on():
                    # Bare "Hey Crissa" while locked: keep a short window so
                    # the next "voice on" is a house command, not dropped.
                    cmd_until = now + 12.0
                m_lock = match_control(text)
                cmd_lock = (m_lock or {}).get("cmd")
                if cmd_lock in ("voice-on", "voice-off"):
                    allow_lock = bool(wm_lock.get("hit") or cmd_until)
                    if allow_lock:
                        try:
                            presence = _get(PRESENCE, timeout=1.0)
                        except Exception:
                            presence = {}
                        if try_handle_utterance(
                            text,
                            meta={
                                "person_id": t.get("person_id"),
                                "stamp": t.get("stamp"),
                                "text": text,
                            },
                            presence=presence,
                            speak=lambda s: speak_blocking(s, post_cooldown=1.2),
                        ):
                            _log(
                                {
                                    "event": "wake_cmd",
                                    "cmd": cmd_lock,
                                    "text": text[:80],
                                    "pid": t.get("person_id"),
                                }
                            )
                            cmd_until = 0.0 if cmd_lock == "voice-on" else cmd_until
                            continue

                # Confirm / cancel / countdown without wake (verbal only).
                # Confirm requires User voice (handle_control _is_authed + gate
                # here so free-air never injects on sticky alone).
                if pending_phase() in ("await_confirm", "countdown"):
                    try:
                        presence = _get(PRESENCE, timeout=1.0)
                    except Exception:
                        presence = {}
                    stamp_cc = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
                    meta_cc = {
                        "person_id": t.get("person_id"),
                        "stamp": stamp_cc,
                        "text": text,
                    }
                    m_cc = match_control(text)
                    cmd_cc = (m_cc or {}).get("cmd")
                    # cancel: always try (abort is safe). confirm/system: need B.
                    if cmd_cc == "confirm":
                        ev_cc = evaluate_turn(
                            presence,
                            stamp_cc,
                            person_id=t.get("person_id"),
                            look_pending=_look_pending(presence),
                        )
                        if not command_may_execute(ev_cc):
                            _log(
                                {
                                    "event": "confirm_freeair_denied",
                                    "pid": t.get("person_id"),
                                    "reason": ev_cc.get("auth_reason"),
                                    "tools_ok": ev_cc.get("tools_ok"),
                                }
                            )
                            speak_blocking(
                                id_gate.refuse_line("Only your voice can confirm that."),
                                post_cooldown=1.0,
                            )
                            gather_until = 0.0
                            buf = []
                            continue
                    if try_handle_utterance(
                        text,
                        meta=meta_cc,
                        presence=presence,
                        speak=lambda s: speak_blocking(s, post_cooldown=1.0),
                    ):
                        gather_until = 0.0
                        buf = []
                        continue

                if not gate["crissa_hears"]:
                    gather_until = 0.0
                    buf = []
                    last_speech_in_gather = 0.0
                    cut_mid_sentence = False
                    _drop_pending("paused" if gate["paused"] else "not_to_her")
                    _barge_aside(_bt, "paused" if gate["paused"] else "not to her", text)
                    _log(
                        {
                            "event": "crissa_skip",
                            "why": "paused" if gate["paused"] else "not_to_her",
                            "text": text[:80],
                            "pid": gate["person_id"],
                            "guest": gate.get("guest_rails"),
                        }
                    )
                    if gate["paused"] and is_user_pid(gate.get("person_id"), user_id_from_mode()):
                        # (d)/(e) his words after the session ended ("What book was that?"): on the log, not sent
                        heard_roll.note(str(gate.get("person_id") or "?"), text,
                                        "not sent: listening is off, say her name first")
                    continue

                if gate.get("no_print") and wm.get("hit") and not_said_no_print():
                    # Z (the User 2026-10-10): heard as a guest because the User has no voice print yet; said once,
                    # aloud and on the roll (her spoken line is the Wall's caption), then her answer goes on
                    _log({"event": "no_voice_print", "pid": gate["person_id"], "text": text[:80]})
                    speak_blocking(NO_PRINT_LINE, post_cooldown=0.4)

                if render_skips_crissa() and render_lila_host():
                    # RENDER: LILA HAS THE GLASS (the User 2026-09-13). Behind the
                    # gate (a vocative, or a turn inside the live session) the
                    # turn is Lila's: her studio answers on crew. Another
                    # mouth's direct wake (Ada) is not hers and falls through
                    # to its own gateway. Before Comfy is up the turn falls to
                    # the silent branch below (no scripted line, the User 2026-09-14).
                    if to_other_mouth(wm):
                        _log({"event": "render_other_mouth", "profile": wm.get("profile"), "text": text[:80]})
                    elif comfy_up():
                        _log({"event": "render_lila_turn", "vocative": bool(wm.get("hit")), "text": text[:80]})
                        post_lila_turn(text)
                        continue

                if render_skips_crissa() and not (render_lila_host() and to_other_mouth(wm)):
                    # Behind the gate: only vocative / LISTENING turns get a
                    # mouth line. Room chatter and TV stay silent in Render.
                    _log(
                        {
                            "event": "render_crissa_asleep"
                            if not studio_holds_ear()
                            else "studio_hold",
                            "text": text[:80],
                        }
                    )
                    # Nothing is said (the User 2026-09-14: "i want no scripted
                    # announcement of render mode"): Lila is on the glass.
                    continue

                if wm.get("hit"):
                    residual = str(wm.get("residual") or "").strip()
                    free_session_id = f"freeair-{int(now)}"
                    meta = _wake_meta(wm, t, free_session_id)
                    session_profile = str(meta.get("profile") or "crissa")
                    session_route = str(meta.get("route") or "direct")
                    session_addressed = meta.get("addressed")
                    # Hard-rail residual (hybrid/voice/system) even if voice-off
                    if residual:
                        try:
                            pres_cmd = _get(PRESENCE, timeout=1.0)
                        except Exception:
                            pres_cmd = {}
                        if try_handle_utterance(
                            residual,
                            meta=meta,
                            presence=pres_cmd,
                            speak=lambda s: speak_blocking(s, post_cooldown=1.2),
                        ):
                            _log(
                                {
                                    "event": "wake_cmd",
                                    "residual": residual[:100],
                                    "pid": t.get("person_id"),
                                }
                            )
                            hold_session(now, t.get("person_id"))
                            continue
                    # Non-command residual / bare wake needs voice lock for LLM
                    if not voice_on():
                        _log(
                            {
                                "event": "wake_locked",
                                "text": text[:80],
                                "kind": wm.get("kind"),
                            }
                        )
                        continue
                    # Vocative lean-in always says the scripted Yeah? (maybe
                    # more if there is a residual). Open session so a later
                    # ask is free-air follow-up, not a 6s hold.
                    hold_session(now, t.get("person_id"))
                    m = dict(meta)
                    st_w = t.get("stamp") if isinstance(t.get("stamp"), dict) else {}
                    if "is_user" in st_w:
                        m["is_user"] = st_w.get("is_user")
                    m["person_id"] = t.get("person_id")          # THIS turn's speaker, as the ear named it (BB)
                    m["guest_rails"] = bool(gate.get("guest_rails"))
                    has_ask = bool(residual and len(residual.strip()) >= 2)
                    m["has_ask"] = has_ask    # .101 round 28: the ask came with the name - no "Yeah?" (bare_wake_ack)
                    _name_taken(text, "wake", t.get("person_id"))      # b30 (dark): the log row says Crissa
                    _day_poke("wake")                     # b30 D8 poke: out for the day, her name calls her in at once
                    _log(
                        {
                            "event": "wake",
                            "kind": wm.get("kind"),
                            "text": text[:100],
                            "pid": t.get("person_id"),
                            "residual": residual[:100] if has_ask else "",
                            "session_id": free_session_id,
                            "bare_ack": "immediate",
                            "profile": session_profile,
                            "route": session_route,
                            "addressed": session_addressed,
                        }
                    )
                    threading.Thread(
                        target=bare_wake_ack,
                        args=(m,),
                        name="bare-wake-ack",
                        daemon=True,
                    ).start()
                    if not has_ask:
                        continue
                    buf = [residual]
                    last_speech_in_gather = now
                    gather_until = now + GATHER_SEC
                    hold_session(gather_until, t.get("person_id"))
                    continue

                if gather_until and now <= gather_until:
                    if wm.get("kind") != "denied_confusion":
                        buf.append(text)
                        last_speech_in_gather = now
                        cut_mid_sentence = still_talking(t)
                        if join_least_trust_on():
                            # round 46: a later part never lends the ask a more trusted voice (hear_gate.join_speaker)
                            apply_join_speaker(meta, dict(meta), {"person_id": t.get("person_id"),
                                                                  "stamp": t.get("stamp")})
                        elif t.get("person_id"):
                            meta["person_id"] = t.get("person_id")
                            meta["stamp"] = t.get("stamp")
                        # Extend by a full chunk period, not 0.5s: each arriving
                        # block is evidence the User is STILL TALKING, so keep the
                        # window open long enough for the next one to land.
                        gather_until = min(
                            gather_until + CHUNK_PERIOD, now + GATHER_MAX
                        )
                        hold_session(now, t.get("person_id"))
                    continue

                # Session follow-up — real speech (mouth echo already skipped)
                if (session_live(now) or line_in_window) and not gather_until:
                    if not voice_on_cached():
                        drop_session(board=False)
                        continue
                    if _VOICE_PAUSE.match(text):
                        _log({"event": "voice_pause", "text": text[:40]})
                        _log({"event": "session_end", "why": "voice_pause"})
                        listening_off("voice_pause")
                        _after_end_open("voice_pause")
                        drop_session(board=True)
                        continue
                    if wm.get("kind") == "denied_confusion":
                        _barge_aside(_bt, "denied confusion")
                        continue
                    _spk = t.get("person_id") or ((t.get("stamp") or {}).get("person_id") if isinstance(
                        t.get("stamp"), dict) else None)
                    try:
                        _user = user_id_from_mode() if SESSION_NONE_FOLLOWS else None
                    except Exception:  # noqa: BLE001  no User known: the owner rule alone
                        _user = None
                    if not session_follow_ok(session_owner, _spk, text, _user):
                        # another voice in the room: not her conversation, and it does not keep the session open
                        _log({"event": "session_skip_other", "text": text[:60], "pid": _spk, "owner": session_owner})
                        _barge_aside(_bt, "another voice", text)
                        continue
                    if session_takes_owner(session_owner, _spk, _user):
                        _log({"event": "session_owner_taken", "pid": _spk, "was": session_owner})
                        session_owner = _spk
                    # require a bit of content (avoid "Yeah." / "Uh" / "Mm-hmm." loops)
                    # Measured 2026-08-01: "Mm-hmm." bypassed the old list (hyphen)
                    # and got a full Crissa turn mid-session.
                    _tok = (
                        text.lower()
                        .strip()
                        .rstrip(".!?,…")
                        .replace("-", "")
                        .replace(" ", "")
                    )
                    _aa = None
                    if len(text) < 16 and _tok in (
                        "yeah",
                        "yes",
                        "yep",
                        "yup",
                        "uh",
                        "um",
                        "uhhuh",
                        "ok",
                        "okay",
                        "mm",
                        "mmm",
                        "hmm",
                        "mmhmm",
                        "mhm",
                        "mhmm",
                        "right",
                        "sure",
                        "k",
                        "kay",
                    ):
                        # b31 K1 (EAR_BRIDGE_ASKED_ANSWERED): right after Crissa's OWN question the short reply is the answer to
                        # it; the kept fact decides, not this list (mode 1). report / 0: the list's skip stands, as before.
                        _aa = _asked_answered_turn(text, now)
                        if _aa is None:
                            _log({"event": "session_skip_short", "text": text[:40]})
                            _barge_aside(_bt, "a listener's word")
                            continue
                    if _bt and stop_only(text):
                        # round 17: "Stop." / "Wait." over her line - she is stopped already; nothing is asked (round
                        # 14's name-interrupt rule), and a stop for good closes the reading
                        note_stop_words(text)
                        asr_barge.STATE.took("stop")
                        heard_roll.note(str(_spk or "?"), text, "said over her line: she stopped")
                        _log({"event": "barge_stop", "text": text[:60], "pid": _spk})
                        continue
                    _inh = not t.get("own_no_inherit")       # b30 12-22 (mode 1 only): a low-print pickup keeps no owner's name
                    buf = [text]
                    _ov = own_verdict.read(t) if own_verdict.mode() != "0" else None   # the verdict rides the meta to _over_line_run
                    meta = {
                        **({"own_class": _ov.get("class"), "own_sim": _ov.get("sim_person"), "own_verdict": dict(_ov)} if _ov else {}),
                        **({"answers_question": _aa} if _aa else {}),      # b31 K1: the dispatch states the fact to the brain
                        "kind": "session",
                        "person_id": (t.get("person_id") or meta.get("person_id")) if _inh else t.get("person_id"),
                        "stamp": (t.get("stamp") or meta.get("stamp")) if _inh else t.get("stamp"),
                        "text": text,
                        "session_id": free_session_id or meta.get("session_id"),
                        "profile": session_profile,
                        "route": session_route,
                        "addressed": session_addressed,
                    }
                    last_speech_in_gather = now
                    gather_until = now + GATHER_SEC
                    if _bt:
                        # round 17: the turn that cut her is whole (the ear's hangover ended it): sent now, no gather
                        asr_barge.STATE.took("turn")
                        gather_until = now
                        last_speech_in_gather = now - FLUSH_FAST
                    hold_session(now, meta.get("person_id"))
                    _log(
                        {
                            "event": "session_utt",
                            "text": text[:100],
                            "pid": meta.get("person_id"),
                            **({"barge": True} if _bt else {}),
                        }
                    )
                    continue
                _barge_aside(_bt, "no turn for her")

            _barge_tick(time.time())                 # round 17: a false cut goes on by itself (asr_barge)
            now = time.time()
            if gather_until:
                # Wait the full window only when the last block was cut
                # mid-sentence; a block that ended in silence means the User
                # finished, so dispatch fast instead of stalling him.
                user_so_far = " ".join(buf).strip()
                if not user_so_far:
                    # No bare-wake hold — clear empty gather (should be rare)
                    if now > gather_until:
                        gather_until = 0.0
                        last_speech_in_gather = 0.0
                        cut_mid_sentence = False
                        buf = []
                else:
                    need_quiet = GATHER_SEC if cut_mid_sentence else FLUSH_FAST
                    need_quiet = speculate.flush(need_quiet, cut_mid_sentence)   # round 17: 0 while speculating
                    quiet = (
                        (now - last_speech_in_gather) >= need_quiet
                        if last_speech_in_gather
                        else False
                    )
                    if now > gather_until or (quiet and last_speech_in_gather):
                        user = user_so_far
                        gather_until = 0.0
                        last_speech_in_gather = 0.0
                        cut_mid_sentence = False
                        # Last speaker was him — 15s for a tag-on sentence.
                        m = dict(meta)
                        buf = []
                        hold_session(now, m.get("person_id"))
                        schedule_dispatch(user, m)

            speculate.after_poll(_spec_st)          # round 17: this poll's turns are handled: is her turn final?
            _ext = globals().get("_session_extend_until") or 0.0
            if _ext and _ext > session_until:
                session_until = _ext
                globals()["_session_extend_until"] = 0.0
            keep_by_voice_clock(now)
            globals()["_session_until_pub"] = session_until
            end_timed_out_session(now)

            seen = trim_seen(seen)

        except urllib.error.URLError as e:
            quiet_log({"event": "poll_error", "error": str(e)[:120]})
        except Exception as e:
            _log({"event": "loop_error", "error": f"{type(e).__name__}: {e}"[:200]})

        time.sleep(next_poll_s(locals().get("_spec_st"), bool(gather_until)))   # POLL; POLL_FAST while it matters


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        _log({"event": "stop"})
        raise SystemExit(0)
