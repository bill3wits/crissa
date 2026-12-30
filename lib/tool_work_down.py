"""HEADS DOWN WHILE SHE WORKS A TOOL (2026-11-29, step 1 of the share's DESIGN-20261129-human-beats-instead-of-fallback.md).

His words: "Especially if toolcall as we simply should animate that to heads down working." Before this a tool call moved
nothing on a desk Wall: the player's tool move (/v1/ft-desk) acts only from a FaceTime close-up, and a desk library has
none, so after her lead-in ("Pulling up Genesis one for you.") she sat still for up to 9 s until the reading began.

What it does, on the player (the ear bridge says when, modules/ear/crissa_bridge/tool_work.py):
  DOWN  the bridge asks once a tool call has started AND her lead-in has been said (or none came). The player waits
        until her mouth is off the air for SETTLE_S, then fades (the existing 0.5 s camera fade) from the loop she is on to
        a WORKING FILM of her library and loops it. The film, in order: the library's role `tool_heads_down` (one key or a
        list), else the library's own work loops on her hub (the loops of a pool whose name says work: Graph.core_set
        working=True), else its role `tool_work`; never the same film twice running. A library with none of these: nothing.
        The move goes through Sequencer.insert, so can_take is the rule that allows it; it never changes hub and never
        cues a slide (`wake` stays the only way up to the other hub).
  UP    the answer is coming (the bridge's first words after the tool round), a line is being announced to the drawn
        head, a line's loop clock is read, her mouth starts painting, a wake, his voice (the bridge hears him), or no
        answer in MAX_S: she comes back to the PLATE = the loop on her hub the drawn head has start stills for (the
        library's flashhead.json `loops`), else her declared listen loop, else the loop she left. Within PLAY_ON_S of the
        film's end she plays on to it (every film ends on the plate) and the plate loop starts at that seam; else a 0.5 s
        fade to the plate's frame 0. Asked while the fade down is still running: the fade finishes, then the fade up.
  CLOCK while she is down or coming up, the loop clock the drawing service is sent names WHERE SHE WILL LAND (the plate,
        frame 0, at the landing time), never the working film on the glass, so the first drawn picture starts on the
        plate's start still (ro-f000) and the service does not log loop_start_skipped.
  ONE DOWN PER ASK: any UP clears the ask; anything else that moves her (a queued cue, the Composer) and she stands aside.

Her rules stay: she never speaks from the working film (a line on the air brings her up first), flourishes are not
touched (a working film is a loop), a conversation's flourish hold is untouched (loops are never held), she holds still
while he talks (the bridge does not ask while he is speaking and asks UP when he starts).

Dark: HOUSE_TOOL_WORK_DOWN=1 (the player and the ear bridge read the same name). Off = no state, no route, no change.
Dials: HOUSE_TOOL_WORK_SETTLE_S (0.3), HOUSE_TOOL_WORK_MAX_S (60), HOUSE_TOOL_WORK_PLAY_ON_S (1.0), HOUSE_TOOL_WORK_PLATE (a
loop key: the plate, when the library's own record does not name one).

THE SCRIPTED MOVES OF THE HEADS-DOWN ROUND (2026-11-29, build 23's wait bridge; dark: HOUSE_TOOL_WORK_ROLES=1). Two optional
library roles: `back_to_work` (a film from the plate down to her work, played for the DOWN in place of the plain fade to the
working film, which then follows at its end) and `look_up` (a film played for the UP, which ends on the plate; the landing is
its end). A library that names neither, or the switch off: today's fades, unchanged.

THE STALL (2026-11-29, build 23's wait bridge; his words: "wrap the needed stall sequence into 23 ... get a few kinds to
randomize"; "Use those only if flashHead can't paint her ... Just buy time until she can paint"). Dark: HOUSE_STALL_PLAY=1.
The player's POST /v1/stall {"need_s", "line"} plays ONE clip of the library's role `stall` (a pool: random, never the one
just played) by the 0.5 s fade from her plate loop, and queues the plate after it, ONLY when the wait is between
HOUSE_STALL_MIN_S (1.2) and HOUSE_STALL_MAX_S (9.0: ONE stall inside the wait, the rest of it on the plate), she is on her plate loop, off the air, in no move and not at her work,
the library names a stall clip, and the last stall ended HOUSE_STALL_GAP_S (8) or more ago. While it is in flight the loop
clock names the landing (the plate, frame 0, at its end). {"op": "end"} (he speaks, a wake, the pictures came early, her
mouth on the air) brings her to the plate within the 0.5 s fade. A stall clip, a look_up and a back_to_work clip pass the
conversation and speech-tail holds only while they are in flight (Sequencer.wait_pass).
"""
from __future__ import annotations

import math
import os
import random
import threading
import time
import wave
from pathlib import Path

import globe_tools

SWITCH = "HOUSE_TOOL_WORK_DOWN"
GLOBE_ENV = "HOUSE_POSE_FOLLOWS_GLOBE"
GLOBE_VOICE_HOLD_S = 2.0
GLOBE_RETRY_BACKOFF_S = 5.0
ROLE_FIRST = "tool_heads_down"     # a library may name its heads-down film(s) for a tool round
ROLE_LAST = "tool_work"            # the classic tool moment (work-multitask's role)
FPS = 24.0


def on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(SWITCH, "0")).strip().lower() in ("1", "true", "yes", "on")


def pose_follows_globe_on(env=None) -> bool:
    """(build 31, 2026-12-29) HOUSE_POSE_FOLLOWS_GLOBE: her pose follows the Wall globe's gold tool/job signal.
    Ships 0: byte-for-byte today's player (no globe reads in tick, no warm hook, /v1/stall untouched)."""
    env = os.environ if env is None else env
    return str(env.get(GLOBE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def hold_on(env=None) -> bool:
    """(build 26, 12-05) the hold op: {"op": "hold"} keeps her heads-down until {"op": "release"} (Go to text).
    HOUSE_TOOL_WORK_HOLD (default 0)."""
    env = os.environ if env is None else env
    return str(env.get("HOUSE_TOOL_WORK_HOLD", "0")).strip().lower() in ("1", "true", "yes", "on")


def _dial(name: str, default: float, lo: float, hi: float) -> float:
    try:
        return max(lo, min(hi, float(os.environ.get(name, str(default)) or default)))
    except (TypeError, ValueError):
        return default


def settle_s() -> float:
    return _dial("HOUSE_TOOL_WORK_SETTLE_S", 0.3, 0.0, 5.0)


def max_s() -> float:
    return _dial("HOUSE_TOOL_WORK_MAX_S", 60.0, 1.0, 600.0)


def play_on_s() -> float:
    return _dial("HOUSE_TOOL_WORK_PLAY_ON_S", 1.0, 0.0, 5.0)


def down_at_seam(env=None) -> str:
    """(After-26 item 1, R5) HOUSE_TOOL_WORK_DOWN_AT_SEAM: the way DOWN waits for the seam (the anchor) of the loop she is
    on instead of the 0.5 s fade from wherever that loop stands. '' (unset / 0, the default) = today byte for byte;
    'hold' = only the hold's downs (Go to text, which is what leaving Render re-asks); 'all' (1) = a tool round's too."""
    env = os.environ if env is None else env
    v = str(env.get("HOUSE_TOOL_WORK_DOWN_AT_SEAM", "0")).strip().lower()
    return "all" if v in ("1", "true", "yes", "on", "all") else ("hold" if v == "hold" else "")


def down_seam_s() -> float:
    """The longest wait for that seam (default 11 s: one pass of a 259-frame desk loop); a seam further off = today's fade."""
    return _dial("HOUSE_TOOL_WORK_DOWN_SEAM_S", 11.0, 0.0, 60.0)


JOB_HOLD_BY = "document job"       # (CRISSA_JOB_AT_SCREEN) the bridge's hold for a document job: it releases it itself
JOB_HOLD_MAX_S = 90.0              # ... and if the bridge never does (it died), the player lets her up after this long
ROLES_SWITCH = "HOUSE_TOOL_WORK_ROLES"
ROLE_LOOK_UP = "look_up"           # played for the UP from heads-down when the library names it
ROLE_BACK_TO_WORK = "back_to_work"  # played for the DOWN when the library names it
STALL_SWITCH = "HOUSE_STALL_PLAY"
ROLE_STALL = "stall"               # the stall pool: short films that start and end on the plate


def _is_on(name: str, env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(name, "0")).strip().lower() in ("1", "true", "yes", "on")


def roles_on(env=None) -> bool:
    return _is_on(ROLES_SWITCH, env)


def stall_on(env=None) -> bool:
    return _is_on(STALL_SWITCH, env)


def stall_min_s() -> float:
    return _dial("HOUSE_STALL_MIN_S", 1.2, 0.0, 30.0)


KNEES_RECOVERY_SWITCH = "CRISSA_KNEES_RECOVERY_WAY_DOWN"


def knees_recovery_on(env=None) -> bool:
    """(12-16, his ruling 'a compute recover must not be sip water until a return to forward transition plays'; default ON, 0 = as before) in the hug-knees
    pose a compute-recovery pause that the pose's own loop cannot cover is the WAY DOWN film (her return to forward), voice held; no desk pause clip is
    ever played from the pose or while its way down / way up is on the glass."""
    env = os.environ if env is None else env
    return str(env.get(KNEES_RECOVERY_SWITCH, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def stall_max_s() -> float:
    return _dial("HOUSE_STALL_MAX_S", 9.0, 0.0, 60.0)     # (11-29, pre-check B: 4.5 refused the 4-7 s waits) ONE stall inside


ANY_LISTEN_SWITCH = "HOUSE_STALL_ANY_LISTEN"
STALL_FLOURISH_WAIT_S = 1.0        # (ANY_LISTEN) a listening flourish in motion: the stall waits for its end this long at most


def any_listen_on(env=None) -> bool:
    """(2026-11-29) a stall asked while she is on ANOTHER loop of her listening pool lands her on the plate first; on a
    listening flourish that ends within 1.0 s it waits for that end. Off = only from the plate loop, as merged."""
    return _is_on(ANY_LISTEN_SWITCH, env)


def listen_pool_keys(graph, hub) -> set:
    """Every clip on this hub in a pool whose name says listen (not work): her listening pool, loops and flourishes."""
    out = set()
    for name, keys in (getattr(graph, "pools", None) or {}).items():
        n = str(name).lower()
        if "listen" not in n or "work" in n:
            continue
        for k in keys or []:
            if (graph.row(k) or {}).get("start") == hub and graph.compose_ok(k):
                out.add(k)
    return out


STALL_PLAN_SWITCH = "HOUSE_STALL_PLAN"
STALL_FADE_S = 0.5                 # the player's camera fade (USER_TALK_FADE_S)
PLATE_NEAR_FRAMES = 2              # "within a frame or two of frame 0": the plate op answers at once


def stall_plan_on(env=None) -> bool:
    return _is_on(STALL_PLAN_SWITCH, env)


def stall_reserve_s() -> float:
    return _dial("HOUSE_STALL_RESERVE_S", 6.0, 0.5, 60.0)


def stall_heard_s() -> float:
    return _dial("HOUSE_STALL_HEARD_S", 1.5, 0.0, 30.0)


def stall_learn_late_on() -> bool:
    """(11-29, round 3: every stall landed 0.88 s after the lands_at its reply promised) the reply's lands_at adds the
    lateness the player MEASURED on its last landings. Kill HOUSE_STALL_LEARN_LATE=0 (the frame arithmetic alone)."""
    return str(os.environ.get("HOUSE_STALL_LEARN_LATE", "1")).strip().lower() not in ("0", "false", "no", "off")


LAND_SWITCH = "HOUSE_STALL_LAND"


def stall_land_on(env=None) -> bool:
    """(2026-11-29, his ruling: "Why wait for anchor ... let it pick from the earliest possible frame near ... No needless
    gaps") {op: land}: she leaves the stall the moment her pictures are ready, by the 0.5 s fade, and lands on her plate
    loop AT THE FRAME the held piece was drawn for: the film goes to the pictures, nothing is redrawn. Off = today."""
    return _is_on(LAND_SWITCH, env)


def stall_whole_on(env=None) -> bool:
    """(2026-12-04, his pause films) a stall clip whose inventory row says "whole": true is left only at its end: {op: land}
    answers its natural end and moves nothing. Read at call time. Kill HOUSE_STALL_WHOLE=0 = every clip is left as before."""
    env = os.environ if env is None else env
    return str(env.get("HOUSE_STALL_WHOLE", "1")).strip().lower() not in ("0", "false", "no", "off")


def inreply_chain_on(env=None) -> bool:
    """(2026-12-05, his "She should not throw a hang on during a brief pause") house-speak's in-reply silent fill asks with
    {"chain": {"hold", "avoid"}}: inside one hold the gap between stalls does not apply, the wait may pass the one-stall
    ceiling (the clips are chained, one at a time), and the pick avoids the clips already played in that hold. Same switch
    as house-speak's half, HOUSE_SPEAK_INREPLY_SILENT_FILL (default 0: a chain is ignored = today)."""
    env = os.environ if env is None else env
    return str(env.get("HOUSE_SPEAK_INREPLY_SILENT_FILL", "0")).strip().lower() in ("1", "true", "yes", "on")


def relief_valve_on(env=None) -> bool:
    """(b26 2026-12-05, THE RELIEF VALVE phase 1; share DESIGN-20261205-relief-valve.md) house-speak's valve asks with
    {"chain": {..., "valve": {"key", "reps", "hold_s"}}}: a PLANNED hold plays the library's hold-at-the-anchor clip
    (HOUSE_RELIEF_VALVE_HOLD_KEY, default v2-pause-hold) `reps` times, is never refused for the gap between stalls, and may
    be left at any frame by the land (it is at the anchor all through, so never "whole"); a valve ACTION clip (rungs 2-4)
    is the in-reply chain's pick, never the hold clip. Same switch as house-speak's half, HOUSE_RELIEF_VALVE (default 0:
    the "valve" part of a chain is ignored = today)."""
    env = os.environ if env is None else env
    on = ("1", "true", "yes", "on")
    # (the redraw-late hold, HOUSE_STALL_FOLLOW_GLASS_HOLD: the same planned hold, asked by house-speak's stale-start road)
    return (str(env.get("HOUSE_RELIEF_VALVE", "0")).strip().lower() in on
            or str(env.get("HOUSE_STALL_FOLLOW_GLASS_HOLD", "0")).strip().lower() in on)


START_FOLLOWS_GLASS_SWITCH = "HOUSE_STALL_START_FOLLOWS_GLASS"


def start_follows_glass_on(env=None) -> bool:
    """(b26 2026-12-05, the stale start at a pause's end; share LOOKUP-20261205-eyes-forward-at-resume.md) the play answer
    says when the clip it started is left only at its end ("whole": true, with the plate it lands on), so house-speak can
    move the held piece's drawing onto that landing (listen frame 0) while the clip plays. Same switch as house-speak's half
    (default 0: the answer is today's, byte for byte). Read at call time."""
    env = os.environ if env is None else env
    return str(env.get(START_FOLLOWS_GLASS_SWITCH, "0")).strip().lower() in ("1", "true", "yes", "on")


FILL_NOT_ROLES = ("look_up", "back_to_work", "tool_work")    # her heads-down round's own moves are never a pause


def fill_clips(graph, hub, context: str = "paused") -> list:
    """(INREPLY chain; his words 12-05 14:33: "I'd prefer it simply runs a flourish for falling behind" / "sips, tucks hair,
    maybe any of them is fine") the clips a pause may be filled with: EVERY flourish of the library that starts and ends on
    this hub (the stall pool's and the bag's alike), formal, not a keeper, not one of her heads-down moves. The optional
    per-clip tag `fill` in its inventory row: "speech" = only while she speaks, "paused" = only in a pause, absent = both;
    `context` is where the fill is ("paused": a fall-behind wait between pieces)."""
    if not hub:
        return []
    skip = set()
    for r, ks in (getattr(graph, "roles", None) or {}).items():
        if r in FILL_NOT_ROLES:
            skip.update([ks] if isinstance(ks, str) else list(ks or []))
    out = []
    for k, row in sorted((getattr(graph, "clips", None) or {}).items()):
        if (str(row.get("role") or "") != "flourish" or row.get("start") != hub or row.get("end") != hub or k in skip
                or row.get("keeper") or not graph.compose_ok(k) or graph.casual(k)):
            continue
        tag = str(row.get("fill") or "").strip().lower()
        if tag in ("speech", "paused") and tag != context:
            continue
        out.append(k)
    return out


def pause_first(graph) -> tuple:
    """(INREPLY chain, 14:41: his "that is the one to trigger for pause ... the 50% pause clip as it looks like a swallow") the
    library's FIRST-CHOICE pause clip and its weight: ONE setting, library.json roles.pause_first (+ roles.pause_first_weight),
    the env HOUSE_STALL_PAUSE_FIRST / HOUSE_STALL_PAUSE_FIRST_WEIGHT first; defaults v2-stall-glance (4.1 s, from the anchor
    down to -10.3 and back; his eye 12-05: "okay I like the looks ddown"; v2-fl-bow, 9.3 s, stays in the pool) and 0.5. Flips with no code (a library or drop-in edit, read
    at the player's start)."""
    roles = getattr(graph, "roles", None) or {}
    key = str(os.environ.get("HOUSE_STALL_PAUSE_FIRST") or roles.get("pause_first") or "v2-stall-glance").strip()
    try:
        w = float(os.environ.get("HOUSE_STALL_PAUSE_FIRST_WEIGHT") or roles.get("pause_first_weight") or 0.5)
    except (TypeError, ValueError):
        w = 0.5
    return key, max(0.0, min(1.0, w))


def stall_gap_s() -> float:
    return _dial("HOUSE_STALL_GAP_S", 8.0, 0.0, 600.0)


def role_clips(graph, role: str, hub) -> list:
    """The clips a library names for `role` that she may play where she sits: on this hub and on the wall (any clip role)."""
    if not hub or not hasattr(graph, "role_pool"):
        return []
    return [k for k in graph.role_pool(role) if (graph.row(k) or {}).get("start") == hub and graph.compose_ok(k)]


def stall_pool_report(graph, hub, where: str = "") -> str:
    """One plain line for the player's start log (2026-11-29): the stall pool it found on this hub, or why it is empty, so a
    gate proves the pool before any case runs. Read only."""
    where = (" (%s)" % where) if where else ""
    named = list((getattr(graph, "roles", None) or {}).get(ROLE_STALL) or [])
    named = [named] if isinstance(named, str) else named
    if not named:
        return "stall pool: 0 clips: the library names no '%s' role%s" % (ROLE_STALL, where)
    pool = role_clips(graph, ROLE_STALL, hub)
    if pool:
        return "stall pool: %d clips on %s: %s%s" % (len(pool), hub, ", ".join(pool), where)
    have = [k for k in named if k in (getattr(graph, "clips", None) or {})]
    if not have:
        return "stall pool: 0 clips: the role names %s, none of them in this library's inventory%s" % (", ".join(named), where)
    off = ["%s (starts on %s%s)" % (k, (graph.row(k) or {}).get("start"), "" if graph.compose_ok(k) else ", not on the wall")
           for k in have]
    return "stall pool: 0 clips on %s: %s%s" % (hub, "; ".join(off), where)


def _wait_pass(seq, key, keep: bool) -> None:
    """Let `key` through the conversation and speech-tail holds while it is in flight (Sequencer.wait_pass), or stop."""
    if seq is None or not key:
        return
    ws = getattr(seq, "wait_pass", None)
    if ws is None:
        ws = set()
        try:
            seq.wait_pass = ws
        except Exception:  # noqa: BLE001
            return
    (ws.add if keep else ws.discard)(key)


# THE PLAYER'S HOOKS (2026-11-29, round 2's 10:33:01: the first plan for a film decoded it on the HTTP thread inside the
# stall's lock; house-speak's 0.4 s ran out and the render tick waited on the lock): ready(key) = is that film decoded
# already; warm(keys) = decode these on the warm thread. Attached by the player at its start (HOUSE_STALL_PLAY). With
# them a stall picks WARM films only and asks the warm thread for a cold one; with none (tests, a bench) films are read as
# before.
_HOOKS: dict = {"ready": None, "warm": None}


def attach(ready=None, warm=None) -> None:
    _HOOKS.update(ready=ready, warm=warm)


def _is_warm(key, ready=None) -> bool:
    r = ready if ready is not None else _HOOKS["ready"]
    if r is None:
        return True                                         # no hook: read as before
    try:
        return bool(r(key))
    except Exception:  # noqa: BLE001 - unknown is cold: never decode under the lock
        return False


def _hooked() -> bool:
    return _HOOKS["ready"] is not None


def _want_warm(keys) -> None:
    w = _HOOKS["warm"]
    if w is None:
        return
    try:
        w([k for k in keys if k])
    except Exception:  # noqa: BLE001 - a warm ask never stops an answer
        pass


def _say(what: str) -> None:
    """(11-29, round 2: the gate's checker found 'player: 0 started, 0 ended' for a stall that played) one line in the
    player's own log, the conductor's action() format: 'stall: started ...', 'stall: landed on ...', 'stall: ended early'."""
    try:
        print("[conductor] stall: %s" % what, flush=True)
    except Exception:  # noqa: BLE001 - a log line never stops a paint
        pass


def _landed_line(plate, now, since, planned, line) -> str:
    off = now - float(planned) if planned is not None else 0.0
    when = "on time" if abs(off) <= 2.0 / FPS else "%+.2f s off lands_at" % off
    return "landed on %s frame 0 after %.2f s (asked for line %s), %s" % (plate, max(0.0, now - float(since)), line or "-", when)


def _drop_rows(seq, ids) -> None:
    ids = {i for i in ids or () if i}
    if seq is not None and ids:
        seq._q = [r for r in seq._q if r.get("id") not in ids]


SPOKEN_SWITCH = "HOUSE_STALL_SPOKEN"
SPOKEN_ROLES = ("stall", "notice", "thanks", "work_warning")   # the pools a spoken sequence draws from
FROM_WORK = "work_warning"                                    # starts HEADS-DOWN (its first frame), ends on the plate


def spoken_on(env=None) -> bool:
    """(2026-11-29) THE SPOKEN STALL: rendered films of her with their own sound ("Hang on for me.", "Okay, thanks.", the
    work warning), played as pool clips by one plan / play of a SEQUENCE; house-speak plays each film's wav at its start.
    Off = the stall as before, byte for byte."""
    return _is_on(SPOKEN_SWITCH, env)


def sound_of(graph, key: str, lib_dir) -> tuple:
    """(path or None, seconds or None, why): the wav a row names in `sound` (a file beside the film in the library folder).
    A row that names none is silent ('' why); one whose file is missing gives why = 'missing <file>'."""
    s = str((graph.row(key) or {}).get("sound") or "").strip()
    if not s:
        return None, None, ""
    p = Path(s) if os.path.isabs(s) else Path(str(lib_dir or ".")) / s
    if not p.is_file():
        return None, None, "missing %s" % s
    secs = None
    try:
        with wave.open(str(p), "rb") as w:
            secs = w.getnframes() / float(w.getframerate() or 1)
    except Exception:  # noqa: BLE001 - not a plain wav: the row's own length, if it says one
        try:
            secs = float((graph.row(key) or {}).get("sound_s"))
        except (TypeError, ValueError):
            secs = None
    return os.path.abspath(str(p)), (round(secs, 3) if secs is not None else None), ""   # ABSOLUTE: the player's library


def spoken_pool(graph, role: str, hub, lib_dir) -> tuple:
    """(keys she may play, keys whose wav is missing) for a spoken role on this hub."""
    keys, missing = [], []
    for k in role_clips(graph, role, hub):
        (missing if sound_of(graph, k, lib_dir)[2] else keys).append(k)
    return keys, missing


def spoken_pool_report(graph, hub, lib_dir) -> str:
    """One start-log line: each spoken pool with its count, and any film left out for a missing wav."""
    parts = []
    for role in SPOKEN_ROLES[1:]:
        keys, miss = spoken_pool(graph, role, hub, lib_dir)
        parts.append("%s %d%s" % (role, len(keys), (" (left out, wav missing: %s)" % ", ".join(miss)) if miss else ""))
    return "spoken pools on %s: %s (%s)" % (hub, ", ".join(parts), lib_dir)


def film_key(x) -> str:
    """A library's loop name ("clip-v2-listen-screen") as a clip key ("v2-listen-screen")."""
    x = str(x or "").strip()
    return x[len("clip-"):] if x.startswith("clip-") else x


def loop_on(graph, key: str, hub) -> bool:
    """A loop she may be in, on this hub (the Graph's own test, from its public answers)."""
    if not key or not hub:
        return False
    row = graph.row(key) or {}
    return row.get("start") == hub and graph.compose_ok(key) and graph.role(key) == "loop"


def films(graph, hub) -> list:
    """Her working films on this hub, in the order above (the first source that names any)."""
    first = [k for k in graph.role_pool(ROLE_FIRST) if loop_on(graph, k, hub)] if hasattr(graph, "role_pool") else []
    if first:
        return first
    work = [k for k in (graph.core_set(hub, working=True) if hasattr(graph, "core_set") else []) if loop_on(graph, k, hub)]
    if work:
        return work
    return [k for k in (graph.role_pool(ROLE_LAST) if hasattr(graph, "role_pool") else []) if loop_on(graph, k, hub)]


def plate_for(graph, hub, anchors=(), left: str | None = None) -> str | None:
    """Where she comes back to: HOUSE_TOOL_WORK_PLATE when it names a loop on her hub, a loop on her hub with drawn-head
    start stills (the library's flashhead.json `loops`), her declared listen loop, the loop she left, her talking rest."""
    named = str(os.environ.get("HOUSE_TOOL_WORK_PLATE", "") or "").strip()
    for k in ([named] if named else []) + [film_key(a) for a in anchors or ()]:
        if loop_on(graph, k, hub):
            return k
    lk = getattr(graph, "listen_loop", None)
    if lk and loop_on(graph, lk, hub):
        return lk
    if left and loop_on(graph, left, hub):
        return left
    try:
        return graph.talk_rest_for(hub)
    except Exception:  # noqa: BLE001
        return None


def _note_line(what: str, why: str) -> None:
    """(14 Dec, his live run: the log showed only what the bridge ASKED, never where she went) one clocked line for each
    move she makes herself: down, up, landed, stood aside, refused. HOUSE_TOOL_WORK_LOG=0 = silent, as before."""
    if str(os.environ.get("HOUSE_TOOL_WORK_LOG", "1")).strip().lower() in ("0", "off", "false", "no"):
        return
    print("[tool-work] %s %s: %s" % (time.strftime("%H:%M:%S"), what, why), flush=True)


class ToolWork:
    """The one state. HTTP threads ask (down / up); the render thread ticks; the loop clock reads. One lock."""

    def __init__(self, clock=time.time, rng=None, note=None) -> None:
        self.clock, self.rng = clock, (rng or random.Random())
        self.note = note or _note_line
        self.lock = threading.RLock()
        self.want = False          # a DOWN is asked and not yet answered
        self.since = 0.0
        self.by = ""
        self.film: str | None = None        # the working film she is on, or fading to
        self.left: str | None = None        # the loop she left for it
        self.down_at = 0.0
        self.land: dict | None = None       # {"key", "at", "how": fade | seam | after_down, "why"}
        self.off_air_at: float | None = None
        self.last_film: str | None = None
        self.last = ""                      # the last thing it did, for status
        self.via: str | None = None         # (HOUSE_TOOL_WORK_ROLES) the back_to_work film she plays on the way down
        self._rows: list = []               # queue rows the scripted moves left behind (dropped when the round ends)
        self._seq = None
        self._passed: set = set()           # keys let through the holds while in flight
        self.held = False                   # (HOUSE_TOOL_WORK_HOLD) Go to text: down until released
        self._rewant = False                # the current DOWN is the hold's own return, not an asked one
        self.hold_by = ""
        self.seam: dict | None = None       # (DOWN_AT_SEAM) the working film queued for the seam of the loop she is on
        self._globe_down = False            # (HOUSE_POSE_FOLLOWS_GLOBE) current DOWN came from the globe signal
        self._globe_cache: dict = {}        # cached reads shared with globe_tools
        self._globe_voice_until = 0.0       # hold-off after wake/voice before globe may send her down again
        self._globe_warmed = False          # warm() called at most once per globe spell
        self._globe_backoff_until = 0.0     # back-off after a failed globe-initiated _down()

    # ---- asked (HTTP thread) ------------------------------------------------
    def ask_down(self, by: str = "", tool: str = "") -> dict:
        with self.lock:
            was_globe = self._globe_down
            self._globe_down = False
            if self.film is not None or self.land is not None:
                if was_globe and self.film is not None and self.land is None:
                    self.since = self.clock()
                return self.status(why="already down")
            self.want, self.since, self.by = True, self.clock(), str(by or tool or "tool")[:60]
            self.off_air_at, self._rewant = None, False
            self.last = "asked down (%s)" % self.by
            self.note("tool-work", self.last)
            return self.status()

    def ask_hold(self, by: str = "") -> dict:
        """(HOUSE_TOOL_WORK_HOLD) down, and she stays there: no time-out, a plain "up" does not lift it. Renews."""
        with self.lock:
            if not hold_on():
                return self.status(why="no hold op")
            self.held, self.hold_by = True, str(by or "hold")[:60]
            self._globe_down = False
            if self.film is not None and self.land is None:
                self.since = self.clock()
                self.last = "held (%s)" % self.hold_by
                self.note("tool-work", self.last)
                return self.status()
            if self.land is None:
                self.want, self.since, self.by = True, self.clock(), self.hold_by
                self.off_air_at = None
                self.last = "asked down and held (%s)" % self.hold_by
                self.note("tool-work", self.last)
            return self.status()

    def ask_release(self, ph, why: str, anchors=()) -> dict:
        """The hold ends: she comes up through the plate, as an "up"."""
        with self.lock:
            self.held = False
        return self.ask_up(ph, why, anchors)

    def ask_up(self, ph, why: str, anchors=()) -> dict:
        """The answer is coming (or anything else that ends the round): she comes up now."""
        with self.lock:
            if pose_follows_globe_on() and str(why or "") in ("wake", "voice"):
                self._globe_voice_until = max(self._globe_voice_until, self.clock() + GLOBE_VOICE_HOLD_S)
                self._globe_down = False
            if self.held:
                return self.status(why="held")
            self.want = False
            self._seam_drop("up asked before the seam (%s)" % why)
            if self.film is None:
                if self.land is None:
                    self.last = "up asked, she was not down (%s)" % why
                    self.note("tool-work", self.last)
                return self.status()
            if self.land is None:
                self._up(ph, why, anchors)
            return self.status()

    def up_by(self, ph, film: str, why: str, anchors=()) -> dict | None:
        """(HOUSE_STALL_SPOKEN) she is down at her work: come UP by `film` (the work warning: its first frame heads-down, its
        last the plate), the plate after it; the landing as a look_up's. None = not down (or still going down)."""
        with self.lock:
            if self.film is None or self.land is not None:
                return None
            cam = getattr(ph, "_cam", None)
            if cam and cam.get("to") in (self.film, self.via):
                return None                                 # the fade down is still running
            g = ph.seq.graph
            plate = plate_for(g, g.start(self.film) or ph.seq.here, anchors, self.left)
            if not plate:
                return None
            self.want = False
            if self._rows:
                _drop_rows(ph.seq, self._rows)
                self._rows = []
            self._fade_up(ph, plate, self.clock(), why, look_up=film)
            if self.land is None:
                return None
            if self.land.get("via") != film:
                return dict(self.land)                      # the film was not taken: she comes up by the plain fade
            self.last = "up (%s): by %s to %s, lands %.2f" % (why, film, plate, self.land["at"])
            self.note("tool-work", self.last)
            return dict(self.land)

    # ---- the render thread --------------------------------------------------
    def tick(self, ph, busy: bool = False, anchors=(), ready=None, home=None, warm=None) -> None:
        """Once a render pass: go down when asked and off the air; finish a landing; stand aside if moved. ready(key):
        is that film decoded already (the route warms them on its own thread; the render thread never decodes one).
        home / warm: used only when HOUSE_POSE_FOLLOWS_GLOBE is on."""
        now = self.clock()
        globe_snap = None
        if pose_follows_globe_on() and home is not None:
            # Read disk outside self.lock so HTTP handlers never wait on glob/JSON reads.
            gt = globe_tools.tools_state(
                home, now, tool_min_s=globe_tools.tool_min_s(),
                cache=self._globe_cache, read_tool=globe_tools.working_turn_on())
            th_on = globe_tools.thinking_active(home, now, cache=self._globe_cache)
            globe_snap = (gt, th_on)
        do_warm = False
        try:
            with self.lock:
                if self.land is not None:
                    self._landing(ph, now, anchors)
                    return
                globe_want_down = False
                if globe_snap is not None:
                    gt, th_on = globe_snap
                    globe_want_down = (gt["tool"] is not None) or (gt["job"] is not None and not th_on)
                    suppressed = (self._on_air(ph, busy) or (now < self._globe_voice_until)
                                  or (now < self._globe_backoff_until) or bool(getattr(ph, "_cam", None)))
                    if globe_want_down:
                        if (not suppressed and self.film is None and self.land is None
                                and self.seam is None and not self.want):
                            self.want = True
                            self._globe_down = True
                            self.since = now
                            self.off_air_at = None
                            self._rewant = False
                            self.by = "globe: " + (gt["job_id"] or gt["tool_name"] or "tools")
                            self.last = "globe down (%s)" % self.by
                            self.note("tool-work", self.last)
                            if warm is not None and not self._globe_warmed:
                                do_warm = True
                                self._globe_warmed = True
                    else:
                        self._globe_warmed = False
                        self._globe_backoff_until = 0.0
                        if self._globe_down and not self.held:
                            self._globe_down = False
                            self._seam_drop("globe turn" if th_on else "globe clear")
                            if self.film is not None and self.land is None:
                                self._up(ph, "globe turn" if th_on else "globe clear", anchors)
                                return
                            if self.want:
                                self.want = False
                                self.off_air_at = None
                if self.film is not None:
                    cam = getattr(ph, "_cam", None)
                    fading_down = bool(cam and cam.get("to") in (self.film, self.via) and cam.get("to"))
                    if ph.key not in (self.film, self.via) and not fading_down:
                        self._clear("stood aside: %s moved her" % (ph.key or "something"))
                        return
                    if self._on_air(ph, busy):
                        self._up(ph, "on air", anchors)            # she never speaks from the working film
                        return
                    if now - self.since > max_s() and not self.held and not (self._globe_down and globe_want_down):
                        self._up(ph, "no answer in %.0f s" % max_s(), anchors)
                    elif self.held and self.hold_by == JOB_HOLD_BY and now - self.since > JOB_HOLD_MAX_S:
                        self.held = False                           # a document job's hold the bridge never released (it died)
                        self._up(ph, "job hold: no release in %.0f s" % JOB_HOLD_MAX_S, anchors)
                    return
                if self.seam is not None and self._seam_pass(ph, now, busy, ready):
                    return
                if not self.want:
                    if not (self.held and not getattr(getattr(ph, "seq", None), "conversation", False)):
                        return
                    self.want, self.since, self.off_air_at = True, now, None     # held: back down once off the air
                    self.last = "held: going back down"
                    self._rewant = True
                if self._rewant and getattr(getattr(ph, "seq", None), "conversation", False):
                    self.want, self._rewant = False, False                     # a conversation opened: its own rules
                    self.last = "held: a conversation is open, she stays up"
                    return
                if now - self.since > max_s() and not self.held and not (self._globe_down and globe_want_down):
                    self.want = False
                    self._globe_down = False
                    self.last = "let go: never off the air in %.0f s" % max_s()
                    return
                if self.held and self.hold_by == JOB_HOLD_BY and now - self.since > JOB_HOLD_MAX_S:
                    self.want, self.held = False, False
                    self.last = "let go: a document job's hold, never off the air in %.0f s" % JOB_HOLD_MAX_S
                    self.note("tool-work", self.last)
                    return
                if self._on_air(ph, busy) or getattr(ph, "_cam", None):
                    self.off_air_at = None
                    return
                if self.off_air_at is None:
                    self.off_air_at = now
                if now - self.off_air_at < settle_s():
                    return
                self._down(ph, now, ready)
        finally:
            if do_warm:
                try:
                    warm()
                except Exception:  # noqa: BLE001 - a warm ask never stops a paint
                    pass

    def holds(self, ph) -> bool:
        """At a loop's seam: keep looping the working film (no core turn, no deal) while she works."""
        with self.lock:
            return bool(self.film is not None and self.land is None and ph.key == self.film)

    def clock_for(self, ph, frames_of, anchors=()) -> dict | None:
        """The loop clock for a line starting now, when she is down or landing: the plate, frame 0, at the landing.
        A line's clock read while she is down IS the answer: she comes up now; never while HELD (a hold is lifted by its
        release or her mouth on the air, so a voice-over's read moves nothing). None = the glass's own clock is right."""
        with self.lock:
            if self.film is not None and self.land is None:
                if self.held:
                    return None                             # (build 27, item 15) held: a plain "up", refused as ask_up's
                self.want = False
                self._up(ph, "a line's loop clock", anchors)
            land = self.land
            if land is None:
                return None
            if ph.key == land["key"] and not getattr(ph, "_cam", None) and self.clock() >= float(land["at"]):
                return None                                 # landed: the glass's clock is the truth
            try:
                n = len(frames_of(land["key"]) or [])
            except Exception:  # noqa: BLE001
                n = 0
            if n <= 0:
                return None
            return {"key": land["key"], "frame": 0, "at": round(float(land["at"]), 4), "fps": FPS, "frames": n}

    def status(self, why: str = "") -> dict:
        with self.lock:
            out = {"ok": True, "want": self.want, "film": self.film, "land": dict(self.land) if self.land else None,
                   "last": self.last, "held": self.held, "hold_op": hold_on()}
            if self.seam is not None:
                out["seam"] = {"film": self.seam["film"], "at": round(float(self.seam["at"]), 2)}
            if why:
                out["why"] = why
            return out

    # ---- inside the lock ---------------------------------------------------
    def _on_air(self, ph, busy: bool) -> bool:
        try:
            return bool(busy or ph.mouth.painting())
        except Exception:  # noqa: BLE001 - unknown is on the air: never go down over her
            return True

    def _clear(self, why: str) -> None:
        self.want, self.film, self.left, self.land, self.off_air_at = False, None, None, None, None
        self._globe_down = False
        self._globe_warmed = False
        self._seam_drop(why)
        self._scripted_done()
        self.last = why
        self.note("tool-work", why)

    def _seam_drop(self, why: str) -> None:
        """(DOWN_AT_SEAM) the wait for the seam is over without her going down: its queue row goes."""
        s, self.seam = self.seam, None
        if s is None:
            return
        _drop_rows(s.get("seq"), [s.get("id")])
        self.off_air_at = None                              # a new settle before any new way down
        self.last = "seam wait ended: %s" % why
        self.note("tool-work", self.last)

    def _seam_pass(self, ph, now: float, busy: bool, ready=None) -> bool:
        """(DOWN_AT_SEAM) one render pass while the working film waits in the queue for the seam of the loop she is on
        (Playhead._advance takes a queued row there: Sequencer.take_cue, then play). True = this pass is done (still
        waiting, or she is down now); False = the wait ended and the rules below decide as they do today."""
        s = self.seam
        if ph.key == s["film"]:                             # the seam took it: she is down, by her loop's own anchor
            self.left, self.film, self.down_at, self.last_film = s["left"], s["film"], now, s["film"]
            self.want, self.seam = False, None
            self.last = "down at the seam: %s -> %s (%s)" % (self.left, self.film, self.by)
            self.note("tool-work", self.last)
            return True
        conv = self._rewant and getattr(getattr(ph, "seq", None), "conversation", False)
        if conv or self._on_air(ph, busy) or getattr(ph, "_cam", None) or ph.key != s["left"]:
            self._seam_drop("a line, a conversation or another move came first")
            return False
        wrapped = int(ph.i) < int(s["i"])                   # the loop came round and the row was not played
        s["i"] = int(ph.i)
        if wrapped or now > float(s["cap"]):
            # never left up by a seam that did not take her (a row someone cleared, a refused play, a held film): today's fade
            self._seam_drop("the seam passed and she stayed on %s" % s["left"] if wrapped else "no seam in time")
            self._down(ph, now, ready, at_seam=False)
        return True

    def _scripted_done(self) -> None:
        """(HOUSE_TOOL_WORK_ROLES) the round is over: rows it queued go, its clips stop passing the holds."""
        if self._seq is not None:
            _drop_rows(self._seq, self._rows)
            for k in list(self._passed):
                _wait_pass(self._seq, k, False)
        self.via, self._rows, self._passed = None, [], set()

    def _scripted(self, ph, role: str, avoid=(), ready=None) -> str | None:
        """A clip of the library's `role` she may play here now, or None (switch off, none named, none decoded, or none
        fits). ready(key): is it decoded already (the render thread never decodes one; the route's warm thread does)."""
        if not roles_on():
            return None
        g = ph.seq.graph
        pool = [k for k in role_clips(g, role, g.start(ph.key) or ph.seq.here) if k not in avoid]
        try:
            pool = [k for k in pool if (ready(k) if ready is not None else ph.lib.frames(k) is not None)]
        except Exception:  # noqa: BLE001 - unreadable: today's move
            return None
        return self.rng.choice(pool) if pool else None

    def _cue_now(self, ph, key: str, now: float) -> bool:
        """Insert `key` at the front, let it pass the holds, and take it now (True), or leave nothing behind (False)."""
        seq = ph.seq
        self._seq = seq
        rec = seq.insert(key, now, ttl=0, front=True, by="tool-work")
        if not rec.get("taken"):
            return False
        _wait_pass(seq, key, True)
        cued = seq.take_cue(now)
        if cued != key:
            _drop_rows(seq, [rec.get("id")])
            _wait_pass(seq, key, False)
            return False
        self._passed.add(key)
        return True

    def _queue_after(self, ph, key: str, now: float) -> None:
        rec = ph.seq.insert(key, now, ttl=0, front=True, by="tool-work")
        if rec.get("taken"):
            self._rows.append(rec.get("id"))

    def _down(self, ph, now: float, ready=None, at_seam: bool = True) -> None:
        seq = ph.seq
        g = seq.graph
        if g.role(ph.key) != "loop":
            return                                          # a flourish or a slide plays to its end first
        hub = g.start(ph.key)
        pool = films(g, hub)
        if not pool:
            if self._globe_down:
                self._globe_backoff_until = now + GLOBE_RETRY_BACKOFF_S
            self.want = False
            self._globe_down = False
            self.last = "no working film in this library: she stays"
            self.note("tool-work", self.last)
            return
        if ready is not None:
            warm = [k for k in pool if ready(k)]
            if not warm:
                return                                      # still decoding off the render thread: the next pass asks again
            pool = warm
        choice = [k for k in pool if k not in (self.last_film, ph.key)] or [k for k in pool if k != ph.key] or pool
        film = self.rng.choice(choice)
        via = self._scripted(ph, ROLE_BACK_TO_WORK, avoid=(ph.key, film), ready=ready)
        if via and self._cue_now(ph, via, now):
            # (HOUSE_TOOL_WORK_ROLES) the library's own way down: its back_to_work film, then the working film at its end
            self._queue_after(ph, film, now)
            self.left, self.film, self.via, self.down_at, self.last_film = ph.key, film, via, now, film
            self.want = False
            ph._arm_cam(via, kind="fade")
            self.last = "down: %s -> %s -> %s (%s)" % (self.left, via, film, self.by)
            self.note("tool-work", self.last)
            return
        mode = down_at_seam() if at_seam else ""
        if mode == "all" or (mode == "hold" and self.held):
            # (After-26 item 1, R5) HER LOOP RUNS ON TO ITS ANCHOR: the working film is queued for the seam of the loop she
            # is on (Sequencer.insert never cuts; Playhead._advance takes it at the wrap), not faded to from mid-loop
            arr = ph.lib.frames(ph.key)
            n = len(arr) if arr is not None else 0
            left_s = (n - int(ph.i)) / FPS if n else 0.0
            if n and left_s <= down_seam_s():
                rec = seq.insert(film, now, ttl=0, front=True, by="tool-work")
                if rec.get("taken"):
                    self.seam = {"film": film, "left": ph.key, "id": rec.get("id"), "seq": seq, "i": int(ph.i),
                                 "at": float(ph.i_at) + left_s, "cap": now + left_s + 2.0}
                    self.last = "down at the seam in %.1f s: %s -> %s (%s)" % (left_s, ph.key, film, self.by)
                    self.note("tool-work", self.last)
                    return
        rec = seq.insert(film, now, ttl=0, front=True, by="tool-work")
        if not rec.get("taken"):
            if self._globe_down:
                self._globe_backoff_until = now + GLOBE_RETRY_BACKOFF_S
            self.want = False
            self._globe_down = False
            self.last = "refused: %s" % rec.get("why")
            self.note("tool-work", self.last)
            return
        cued = seq.take_cue(now)
        if cued != film:
            seq._q = [r for r in seq._q if r.get("id") != rec.get("id")]
            if self._globe_down:
                self._globe_backoff_until = now + GLOBE_RETRY_BACKOFF_S
            self.want = False
            self._globe_down = False
            self.last = "not taken now (%s): she stays" % (cued or seq.reason)
            self.note("tool-work", self.last)
            return
        self.left, self.film, self.down_at, self.last_film = ph.key, film, now, film
        self.want = False
        ph._arm_cam(film, kind="fade")
        self.last = "down: %s -> %s (%s)" % (self.left, film, self.by)
        self.note("tool-work", self.last)

    def _up(self, ph, why: str, anchors) -> None:
        """Arm the way back to the plate and say where and when she lands."""
        self._globe_down = False
        g = ph.seq.graph
        hub = g.start(self.film) or ph.seq.here
        plate = plate_for(g, hub, anchors, self.left)
        if not plate:
            self._clear("up (%s): no plate on %s; she stays where she is" % (why, hub))
            return
        cam = getattr(ph, "_cam", None)
        now = self.clock()
        if self._rows:
            _drop_rows(ph.seq, self._rows)                  # (ROLES) the working film queued behind back_to_work: not now
            self._rows = []
        lu = self._scripted(ph, ROLE_LOOK_UP, avoid=(self.film, self.via, plate)) if roles_on() else None
        lu_s = self._len_s(ph, lu)
        if cam and cam.get("to") and cam.get("to") in (self.film, self.via):
            # the fade down is still running: it finishes, then the fade up (no pop back mid-dissolve)
            at = float(cam["t0"]) + 2.0 * float(cam["dur"]) + lu_s
            self.land = {"key": plate, "at": at, "how": "after_down", "why": why}
            if lu:
                self.land["look_up"] = lu
        else:
            arr = ph.lib.frames(ph.key)
            n = len(arr) if arr is not None else 0
            left_s = (n - int(ph.i)) / FPS if n else 99.0
            rec = None
            if n and left_s <= play_on_s():
                # near its end: the film plays on to the plate and the plate loop starts at that seam
                rec = ph.seq.insert(plate, now, ttl=0, front=True, by="tool-work")
                if lu and rec.get("taken"):
                    # (ROLES) the look_up plays at the seam, then the plate
                    self._seq = ph.seq
                    self._rows.append(rec.get("id"))
                    r2 = ph.seq.insert(lu, now, ttl=0, front=True, by="tool-work")
                    if r2.get("taken"):
                        _wait_pass(ph.seq, lu, True)
                        self._passed.add(lu)
                    else:
                        lu, lu_s = None, 0.0
            if rec and rec.get("taken"):
                self.land = {"key": plate, "at": float(ph.i_at) + left_s + lu_s, "how": "seam", "why": why}
                if lu:
                    self.land["via"] = lu
            else:
                self._fade_up(ph, plate, now, why, look_up=lu)
                if self.land is None:
                    return
        self.last = "up (%s): %s by %s, lands %.2f" % (why, plate, self.land["how"], self.land["at"])
        self.note("tool-work", self.last)

    def _len_s(self, ph, key) -> float:
        if not key:
            return 0.0
        try:
            arr = ph.lib.frames(key)
            return (len(arr) / FPS) if arr is not None else 0.0
        except Exception:  # noqa: BLE001
            return 0.0

    def _fade_up(self, ph, plate: str, now: float, why: str, look_up: str | None = None) -> None:
        seq = ph.seq
        if look_up and self._cue_now(ph, look_up, now):
            # (HOUSE_TOOL_WORK_ROLES) the library's own way up: its look_up film, the plate at its end
            self._queue_after(ph, plate, now)
            ph._arm_cam(look_up, kind="fade")
            cam = getattr(ph, "_cam", None) or {}
            at = float(cam.get("t0", now)) + float(cam.get("dur", 0.5)) + self._len_s(ph, look_up)
            self.land = {"key": plate, "at": at, "how": "look_up", "via": look_up, "why": why}
            return
        rec = seq.insert(plate, now, ttl=0, front=True, by="tool-work")
        cued = seq.take_cue(now) if rec.get("taken") else None
        if cued != plate:
            if rec.get("taken"):
                seq._q = [r for r in seq._q if r.get("id") != rec.get("id")]
            self._clear("up (%s): %s not taken (%s); she stays" % (why, plate, rec.get("why") or cued or seq.reason))
            return
        ph._arm_cam(plate, kind="fade")
        cam = getattr(ph, "_cam", None) or {}
        self.land = {"key": plate, "at": float(cam.get("t0", now)) + float(cam.get("dur", 0.5)), "how": "fade", "why": why}

    def _landing(self, ph, now: float, anchors) -> None:
        land = self.land
        cam = getattr(ph, "_cam", None)
        if land["how"] == "after_down":
            if cam and cam.get("to") and cam.get("to") in (self.film, self.via):
                return                                      # still fading down
            if ph.key in (self.film, self.via):
                why = land["why"]
                self.land = None
                self._fade_up(ph, land["key"], now, why, look_up=land.get("look_up"))
                if self.land is not None:
                    self.land["why"] = why
                return
            self._clear("stood aside: %s moved her" % (ph.key or "something"))
            return
        if cam and cam.get("to") == land["key"]:
            return                                          # the fade up is running
        if cam and land.get("via") and cam.get("to") == land["via"]:
            return                                          # (ROLES) the fade into the look_up is running
        if ph.key == land["key"] and now >= float(land["at"]):
            self._clear("landed on %s" % land["key"])
            return
        if ph.key not in (self.film, land["key"], self.via, land.get("via")):
            self._clear("stood aside: %s moved her" % (ph.key or "something"))
        elif land["how"] == "seam" and now > float(land["at"]) + 1.0 and ph.key == self.film:
            self._clear("the seam passed and she stayed on %s" % self.film)


class Stall:
    """THE STALL (HOUSE_STALL_PLAY, above): one short plate-to-plate film for a wait the drawing needs. The HTTP thread asks
    (ask / end, under the one lock, as ToolWork.ask_up does); the render thread ticks; the loop clock reads."""

    def __init__(self, clock=time.time, rng=None, note=None) -> None:
        self.clock, self.rng = clock, (rng or random.Random())
        self.note = note or (lambda what, why: None)
        self.lock = threading.RLock()
        self.key: str | None = None          # the stall clip in flight (fading in, playing, or landing)
        self.plate: str | None = None
        self.lands_at: float | None = None   # when she is back on the plate, frame 0
        self.row_id = None                   # the plate's queue row, taken at the stall's end
        self.line = ""
        self.need_s: float | None = None
        self.how = ""
        self.last_key: str | None = None
        self.last_end_at: float | None = None
        self.last = ""
        self._seq = None
        self.reserved: dict | None = None    # (HOUSE_STALL_PLAN) {"pick", "until", "need"}: planned, not yet played
        self.plating: dict | None = None     # (HOUSE_STALL_PLAN) {"key", "at"}: the plate fade, no stall in flight
        self.heard_at: float | None = None   # the last "he speaks" end the bridge posted
        self._where: dict = {}               # (ANY_LISTEN) set by _refuse: how the stall starts {"how", "plate", "end_at"}
        self.wait_for: str | None = None     # (ANY_LISTEN) the listening flourish whose end the stall waits for
        self.from_key: str | None = None     # (the log) the loop she left, how she entered, when she moved, the planned landing
        self.enter = ""
        self.started_at: float | None = None
        self.asked_at: float | None = None
        self.planned_at: float | None = None
        # (11-29, round 3) the TRUE times, measured by the tick, for house-speak through {op: status}
        self.landed_at: float | None = None  # when the tick first saw her on the plate after the last stall
        self.lands_at_now: float | None = None   # the landing as the playhead's own clock says it now
        self.late_s = 0.0                    # the lateness learned from the last landings (seconds past the frame arithmetic)
        self.fade_late_s = 0.0               # (LAND) how late a fade's end shows on the glass, learned from starts and lands
        self.lander: dict | None = None      # (LAND) {"frame", "at", "plate", "arm_at", "phase", "from", ...}
        self.bias_used = 0.0                 # what the current stall's lands_at added for it
        self.n = 0                           # the current stall's frames
        self.last_hold: str | None = None    # (INREPLY chain) the hold the last chained stall was played for
        self.planned: str | None = None      # (b26 relief valve) the planned hold clip in flight (left at the exact time)

    # ---- asked (HTTP thread) ------------------------------------------------
    def ask(self, ph, need_s, line: str = "", anchors=(), busy: bool = False, tool=None, ready=None, chain=None) -> dict:
        """Play one stall now, or say plainly why not (played None: the caller carries on as today). `chain` (INREPLY,
        inreply_chain_on): {"hold", "avoid"} from house-speak's in-reply fill."""
        with self.lock:
            now = self.clock()
            try:
                need = float(need_s)
            except (TypeError, ValueError):
                return self._no("need_s is not a number of seconds")
            self.line = str(line or "")[:80]
            ch = chain if (isinstance(chain, dict) and inreply_chain_on()) else None
            if ch is None and isinstance(chain, dict) and isinstance(chain.get("valve"), dict) and relief_valve_on():
                ch = chain                              # (b26 relief valve) the valve's own ask, the in-reply fill off
            if ch is not None and not (isinstance(ch.get("valve"), dict) and relief_valve_on()):
                ch = {k: v for k, v in ch.items() if k != "valve"}
            self.planned = None
            _pw = self._pose_ask(ph, need, now, busy, tool, ch)
            if _pw is not None:
                return _pw
            why = self._refuse(ph, need, now, anchors, busy, tool, chain=ch)
            if why:
                return self._no(why)
            v = (ch or {}).get("valve") if isinstance((ch or {}).get("valve"), dict) else None
            bplan = self._breath_plan(ph, ready, v) if (v is not None and v.get("breath")) else None
            if bplan is not None and bplan.get("loop"):
                out = self._no("her loop: a %.2f s breath is under the loop rung" % float(bplan["asked_s"]))
                out["breath"] = {k: bplan[k] for k in ("chain", "clip_s", "remainder", "remainder_s", "chain_s", "asked_s", "rounded_up", "pool", "cold", "last_clip")}
                return out
            if bplan is not None:
                pick, n, why = bplan["first"], bplan["first_n"], ""        # (b26 BREATH CLIPS) his picked clips, whole, chained
            else:
                pick, n, why = self._pick(ph, ready, avoid=list((ch or {}).get("avoid") or []), chain=ch)
            if why:
                return self._no(why)
            reps = 1
            if v is not None and v.get("key") and pick == str(v.get("key")) and n > 0:
                # (b26 relief valve) a hold longer than the hold clip: the clip again ("repeat", it starts and ends on the
                # anchor) or her loop after one ("loop"); the land leaves it at the exact time either way
                try:
                    hs = float(v.get("hold_s") or 0.0)
                except (TypeError, ValueError):
                    hs = 0.0
                if str(v.get("long") or "repeat") == "repeat" and hs > 0:
                    reps = max(1, min(8, int(math.ceil(hs / (n / FPS) - 1e-6))))
            if bplan is not None:
                out = self._start(ph, pick, n, need, now, reps=1, then=bplan["then"])
                if out.get("played"):
                    out["breath"] = {"chain": bplan["chain"], "clip_s": bplan["clip_s"], "remainder": bplan["remainder"],
                                     "remainder_s": bplan["remainder_s"], "chain_s": bplan.get("chain_s"), "asked_s": bplan.get("asked_s"),
                                     "rounded_up": bool(bplan.get("rounded_up")), "pool": bplan.get("pool"), "cold": bplan.get("cold"),
                                     "last_clip": bplan.get("last_clip")}
            else:
                out = self._start(ph, pick, n, need, now, reps=reps)
            if ch is not None and out.get("played"):
                self.last_hold = str(ch.get("hold") or "")
                out["chain"] = True
                out["first_choice"] = bool(getattr(self, "_first_choice", False))
                if v is not None and bplan is not None:
                    self.planned = pick                          # (b26 BREATH CLIPS) the whole chain is the planned hold: left at the exact time
                    out["valve"] = {"planned": True, "reps": 1, "clip_s": round(n / FPS, 3), "breath": True}
                    out.pop("whole", None)
                elif v is not None:
                    self.planned = pick if (v.get("key") and pick == str(v.get("key"))) else None
                    out["valve"] = {"planned": bool(self.planned), "reps": reps, "clip_s": round(n / FPS, 3)}
                    out.pop("whole", None)                  # (b26 relief valve) the hold is left at the exact time
            return out

    def _in_pose(self, ph) -> bool:
        """(12-14, CRISSA_KNEES_POSE_STALL, default on) the glass is on a loop of the hug-knees pose (the pose rule's own switch decides whether there is one)."""
        try:
            if os.environ.get("CRISSA_KNEES_POSE_STALL", "1").strip().lower() in ("0", "false", "no", "off", ""):
                return False
            f = getattr(getattr(ph, "seq", None), "knees_pose_loop", None)
            return bool(callable(f) and f(ph.key))
        except Exception:  # noqa: BLE001
            return False

    def _pose_ask(self, ph, need: float, now: float, busy: bool, tool, ch):
        """(12-14, his ruling: 'there is no catch up time waster there ... it should pause the broadcast', 'it must plan the end of sentence to catch up') in
        the POSE there is no pause clip: the pose's own loop is the time waster. The answer is the loop on the glass as `played`, lands_at = now + need (capped at
        the relief valve's max), and NOTHING changes on the glass: she sits in the loop, mouth at rest, silent, and house-speak's existing hold keeps the next
        sound back until the pictures are in hand. The decision of WHEN (a sentence end) stays the valve's. None = not in the pose: the desk road."""
        rs = self._recovery_state(ph)
        if rs is not None and rs["state"] in ("down", "up", "pending"):
            return self._recovery_ask(ph, rs, need, now, ch, "already moving")        # (12-16) a second ask while the move is on the glass: the same film's end
        if not self._in_pose(ph):
            return None
        if need < stall_min_s():
            return self._no("a %.2f s wait is under %.1f s: a plain pause on her loop" % (need, stall_min_s()))
        if tool is not None and (tool.want or tool.film is not None or tool.land is not None):
            return self._no("she is heads down at her work")
        if getattr(ph, "_cam", None):
            return self._no("a move is running on the glass")
        if self._on_air(ph, busy):
            return self._no("she is on the air")
        try:
            cap = float(os.environ.get("HOUSE_RELIEF_VALVE_MAX_S", "16") or 16.0)
        except (TypeError, ValueError):
            cap = 16.0
        line = str(getattr(self, "line", "") or "")
        if line != getattr(self, "_pose_line", None):
            self._pose_line, self._pose_used = line, 0.0              # the ceiling is PER PIECE: a second ask for the same piece adds to what the first took
        room = cap - float(getattr(self, "_pose_used", 0.0))
        try:
            cover = min(max(room, 0.0), max(0.0, float(os.environ.get("CRISSA_KNEES_RECOVERY_LOOP_MAX_S", "0") or 0)))   # the loop rung's reach (his 12-16 ruling: default 0 = no loop hold, the way down always)
        except (TypeError, ValueError):
            cover = max(room, 0.0)
        if rs is not None and rs["state"] == "pose" and (room <= 0.05 or need > cover):
            return self._recovery_ask(ph, rs, need, now, ch, "a %.1f s wait is more than her loop's hold covers (%.1f s left of %.0f s)" % (need, max(room, 0.0), cap))
        if room <= 0.05:
            return self._no("the pose hold has used its %.0f s ceiling for this piece" % cap)
        held, capped = (need, False) if need <= room else (room, True)
        self._pose_used = float(getattr(self, "_pose_used", 0.0)) + held
        self.last = "pose stall: her loop %s for %.2f s%s" % (ph.key, held, " (capped)" if capped else "")
        self.note("stall", self.last)
        out = {"ok": True, "played": ph.key, "key": ph.key, "lands_at": round(now + held, 4), "pose_loop": True, "first_choice": False, "capped": capped}
        if ch is not None:
            out["chain"] = True
            if isinstance(ch.get("valve"), dict):
                out["valve"] = {"planned": False, "reps": 1, "clip_s": 0.0}
        return out

    def _recovery_state(self, ph):
        """(12-16, CRISSA_KNEES_RECOVERY_WAY_DOWN) the pose's state for a recovery pause: the Sequencer's dict (state pose | down | up | pending), or None."""
        try:
            if not knees_recovery_on():
                return None
            f = getattr(getattr(ph, "seq", None), "knees_recovery_state", None)
            r = f(ph.key) if callable(f) else None
            return r if isinstance(r, dict) else None
        except Exception:  # noqa: BLE001
            return None

    def _way_down_s(self, ph, rs: dict) -> float:
        """Seconds from now to the end of the way down for a glass in the pose (the seam to its start + its film), as the player will play it
        (the lift-hold's own arithmetic: CRISSA_KNEES_MOVE_NOW starts it at once by a short melt; reverse = the film's length; melt / cut = no film)."""
        import crissa_knees_loops as zk
        mode = zk.way_down_mode()
        if zk.move_now_on():
            seam = 0.0 if mode == "cut" else (zk.melt_s() if mode == "melt" else zk.entry_melt_s())
        else:
            arr = ph.lib.frames(ph.key)
            seam = max(0.0, ((len(arr) if arr is not None else 0) - int(ph.i)) / FPS)
        film_s = 0.0
        if mode == "reverse":
            f = ph.lib.frames(rs["down"])
            film_s = (len(f) / FPS) if f is not None else 0.0
        return seam + film_s

    def _transit_left_s(self, ph, rs: dict) -> float:
        """What is left of a way down / way up that is already on the glass (or armed)."""
        if rs["state"] == "pending":
            return self._way_down_s(ph, rs)
        arr = ph.lib.frames(ph.key)
        return max(0.0, ((len(arr) if arr is not None else 0) - int(ph.i)) / FPS)

    def _recovery_refuse(self, ph) -> str:
        """(12-16) a DESK pause clip (a stall, a pause, a spoken film) is never played from the pose, nor while its way down / way up is on the glass."""
        rs = self._recovery_state(ph)
        if rs is None:
            return ""
        return {"pose": "she is in the hug-knees pose: no desk pause clip from it (her way down is the pause)",
                "pending": "her way down from the hug-knees pose is about to play: no desk pause clip first",
                "down": "her way down from the hug-knees pose is on the glass: a desk pause clip waits for the forward desk",
                "up": "her way up into the hug-knees pose is on the glass: no desk pause clip"}.get(rs["state"], "")

    def _recovery_ask(self, ph, rs: dict, need: float, now: float, ch, why: str):
        """(12-16) the recovery pause in the pose is the WAY DOWN: the delay clip is her return to forward. It is marked on the Sequencer (decided + armed: the
        player's frame step starts it at once), the answer names it as `played`, lands_at = its end (its length counts toward the need), and `key` is the DESK
        loop she will be on, so a held piece is drawn again for the desk, never pasted over the pose's pictures. A desk pause clip may follow only from the
        forward desk (the next ask finds her there)."""
        seq = ph.seq
        if rs["state"] == "pose":
            wd = self._way_down_s(ph, rs)
            ok = bool(seq.knees_force_down(now)) and bool(seq.knees_arm())
            if not ok:
                return self._no("the pose could not be asked for its way down")
        else:
            wd = self._transit_left_s(ph, rs)
        up = rs["state"] == "up"
        self.last = "pose recovery: %s (%s), %.2f s of a %.2f s wait" % ("the way up is on the glass" if up else "the way down", why, wd, need)
        self.note("stall", self.last)
        out = {"ok": True, "played": rs["up"] if up else rs["down"], "lands_at": round(now + wd, 4), "way_down": not up, "pose_loop": False,
               "first_choice": False, "film_s": round(wd, 3), "why": self.last}
        if not up and rs.get("desk"):
            out["key"] = rs["desk"]
        if ch is not None:
            out["chain"] = True
            if isinstance(ch.get("valve"), dict):
                out["valve"] = {"planned": False, "reps": 1, "clip_s": round(wd, 3)}
        return out

    def _breath_plan(self, ph, ready, v):
        """(b26 BREATH CLIPS, HOUSE_RELIEF_VALVE_BREATH_CLIPS; his words 06:30 'those 4 or 5 i picked') the breath's fill: whole action
        clips of the library's `breath` role (else its stall role), chained pin to pin on the anchor, never the same twice running; what
        is left under every clip is her loop (< loop_max) or the plain hold clip again. None = not on / no clip fits whole: the plain
        hold as today. {"first","first_n","then":[(key,n)...],"chain","clip_s","remainder","remainder_s"}. Never raises."""
        try:
            import relief_valve as rvl
            if not rvl.breath_clips_on():
                return None
            g = ph.seq.graph
            hub = g.start(ph.key) or ph.seq.here
            keys = role_clips(g, "breath", hub) or role_clips(g, ROLE_STALL, hub)
            hold_key = str(v.get("key") or "")
            lens = {}
            cold = []                                    # (b26 12-06) the keys left out because their film was not decoded yet
            for k in keys:
                if k == hold_key:
                    continue
                if _hooked() and not _is_warm(k, ready):
                    _want_warm([k])
                    cold.append(k)
                    continue
                arr = ph.lib.frames(k)
                if arr is not None and len(arr) > 0:
                    lens[k] = len(arr) / FPS
            hs = float(v.get("hold_s") or 0.0)
            ru = rvl.breath_round_up_on()
            plan = rvl.plan_breath_chain(hs, lens, hold_key=hold_key, last=str(self.last_key or ""), rng=self.rng,
                                         loop_max=rvl.loop_max_s(), lead_s=(STALL_FADE_S if ru else 0.0),
                                         round_up_min_s=(rvl.breath_min_s() if ru else 0.0),
                                         nearest=bool(ru and rvl.breath_nearest_on()))
            def _pi(d):
                return dict(d, pool=sorted(lens), cold=list(cold), last_clip=str(self.last_key or ""))
            if not plan["chain"]:
                if not ru:
                    return None
                # (t3, cb's read-back) a breath's ask NEVER reaches the ordinary pick (it may play any stall clip, t2's +8.8 s):
                # <= loop_max = her loop, no clip; under the minimum = the plain hold ONCE, whole; the true length goes back
                if hs <= rvl.loop_max_s():
                    return _pi({"loop": True, "chain": [], "clip_s": [], "remainder": "loop", "remainder_s": round(hs, 3),
                                "chain_s": round(hs, 3), "asked_s": round(hs, 3), "rounded_up": False, "then": []})
                hn = 0
                try:
                    hn = len(ph.lib.frames(hold_key)) if hold_key else 0
                except Exception:  # noqa: BLE001
                    hn = 0
                if hn <= 0:
                    return None
                hl = hn / FPS
                total = max(hs, hl + STALL_FADE_S)
                rem = round(max(0.0, total - hl - STALL_FADE_S), 3)
                return _pi({"chain": [hold_key], "clip_s": [round(hl, 3)], "remainder": "loop" if rem > 0.05 else "none",
                            "remainder_s": rem, "chain_s": round(total, 3), "asked_s": round(hs, 3), "rounded_up": True,
                            "first": hold_key, "first_n": hn, "then": []})
            frames = {k: len(ph.lib.frames(k)) for k in plan["chain"]}
            then = [(k, frames[k]) for k in plan["chain"][1:]]
            if plan["remainder"] == "hold" and hold_key:
                try:
                    hn = len(ph.lib.frames(hold_key))
                except Exception:  # noqa: BLE001
                    hn = 0
                if hn > 0:
                    reps = max(1, min(8, int(math.floor(plan["remainder_s"] / (hn / FPS) + 1e-6))))
                    then += [(hold_key, hn)] * reps
                    plan = dict(plan, chain_s=round(plan["chain_s"] + max(plan["remainder_s"], reps * hn / FPS), 3))      # (t3) whole holds, the rest on her loop: never shorter than the ask
            return _pi(dict(plan, first=plan["chain"][0], first_n=frames[plan["chain"][0]], then=then, asked_s=round(hs, 3)))
        except Exception:  # noqa: BLE001 - the plain hold is the fallback
            return None

    def plan(self, ph, need_s, anchors=(), busy: bool = False, tool=None, ready=None) -> dict:
        """(HOUSE_STALL_PLAN) every check but "she is on the air"; the pick is RESERVED for HOUSE_STALL_RESERVE_S (6) and
        nothing plays: the stored notice can be said first and the stall is sure to follow it."""
        with self.lock:
            now = self.clock()
            try:
                need = float(need_s)
            except (TypeError, ValueError):
                return self._no_plan("need_s is not a number of seconds")
            r = self.reserved
            if r is not None and now <= float(r["until"]) and r.get("reply") and self.key is None:
                # (11-29, round 2: a retried plan read "a stall is reserved ... for 5.3 s more" as a failure) the same plan
                # again while its reservation lives: granted again, the same pick, the life left
                out = dict(r["reply"], why="already reserved", life_s=round(float(r["until"]) - now, 3))
                self.last = "stall %s already reserved, %.1f s left" % (r["pick"], float(r["until"]) - now)
                self.note("stall", self.last)
                return out
            why = self._refuse(ph, need, now, anchors, busy, tool, air=False)
            if why:
                return self._no_plan(why)
            pick, n, why = self._pick(ph, ready)
            if why:
                return self._no_plan(why)
            self.reserved = {"pick": pick, "until": now + stall_reserve_s(), "need": need}
            self.last = "stall %s reserved for a %.2f s wait, %.0f s" % (pick, need, stall_reserve_s())
            self.note("stall", self.last)
            out = {"ok": True, "pick": pick, "frames": n, "fps": FPS, "fade_s": STALL_FADE_S,
                   "why": "reserved for %.0f s" % stall_reserve_s()}
            if any_listen_on():
                # (ANY_LISTEN) how far from now she would land if played now: the fade (or the flourish's end) + the stall
                w = self._where
                lead = max(0.0, float(w["end_at"]) - now) if w.get("how") == "after_flourish" else 0.0
                fade = 0.0 if w.get("how") == "after_flourish" else STALL_FADE_S
                out.update(fade_s=fade, lead_s=round(lead, 3), lands_in_s=round(lead + fade + n / FPS, 3),
                           plate=w.get("plate") or ph.key, via=w.get("how") or "plate")
            if stall_land_on():
                out["land"] = True                          # (LAND) house-speak leaves the clip for the pictures
            self.reserved["reply"] = dict(out)              # (a first plan answers as before; a repeat adds life_s)
            return out

    def play_pick(self, ph, pick, line: str = "", anchors=(), busy: bool = False, tool=None, heard: bool = False) -> dict:
        """(HOUSE_STALL_PLAN) play the reserved pick now, or say plainly why not."""
        with self.lock:
            now = self.clock()
            r = self.reserved
            if not r:
                return self._no("no stall is reserved")
            if str(pick or "") != r["pick"]:
                return self._no("%s is not the reserved pick (%s)" % (pick or "nothing", r["pick"]))
            if now > float(r["until"]):
                self.reserved = None                        # its life ran out: cleared
                return self._no("the reservation of %s ran out %.1f s ago" % (r["pick"], now - float(r["until"])))
            # (11-29, pre-check B: "play: she is on the air" then "no stall is reserved" 0.2 s later) a refusal for a
            # passing reason KEEPS the reservation; only a play that starts, an explicit end or its life clears it
            if heard or (self.heard_at is not None and now - self.heard_at < stall_heard_s()):
                return self._no("he is speaking")
            self.line = str(line or "")[:80]
            why = self._refuse(ph, float(r["need"]), now, anchors, busy, tool, own_reservation=True)
            if why:
                return self._no(why)
            if not _is_warm(r["pick"]):
                _want_warm([r["pick"]])                     # (11-29) never decoded here; the reservation is kept
                return self._no("%s is not warm yet" % r["pick"])
            try:
                arr = ph.lib.frames(r["pick"])
            except Exception:  # noqa: BLE001
                arr = None
            n = len(arr) if arr is not None else 0
            if n <= 0:
                return self._no("%s has no frames" % r["pick"])
            out = self._start(ph, r["pick"], n, float(r["need"]), now)
            if out.get("played"):
                self.reserved = None                        # it started: the reservation is spent
            return out

    def plate_now(self, ph, anchors=(), tool=None) -> dict:
        """(HOUSE_STALL_PLAN) no stall in flight: fade her to her plate's frame 0 (the 0.5 s fade) and name the landing on the
        loop clock; within a frame or two of frame 0 already: lands_at = now, nothing moves."""
        with self.lock:
            now = self.clock()

            def no(why):
                self.last = "no plate: %s" % why
                self.note("stall", self.last)
                return {"ok": True, "lands_at": None, "why": why}
            if self.key is not None:
                return no("a stall is in flight (%s)" % self.key)
            if tool is not None and (tool.want or tool.film is not None or tool.land is not None):
                return no("she is heads down at her work")
            if ph is None or not getattr(ph, "seq", None):
                return no("no player")
            _rr = self._recovery_refuse(ph)                 # (12-16) the plate fade is a desk move: never from the pose
            if _rr:
                return no(_rr)
            cam = getattr(ph, "_cam", None)
            if cam and self.plating and cam.get("to") == self.plating["key"]:
                return {"ok": True, "lands_at": round(float(self.plating["at"]), 3), "why": "the plate fade is running"}
            if cam:
                return no("a move is running on the glass")
            seq = ph.seq
            g = seq.graph
            if g.role(ph.key) != "loop":
                return no("%s is not a loop (a flourish or a slide plays to its end)" % (ph.key or "nothing"))
            plate = plate_for(g, g.start(ph.key), anchors, None)
            if not plate:
                return no("no plate on %s" % g.start(ph.key))
            if ph.key == plate and int(ph.i) <= PLATE_NEAR_FRAMES:
                self.plating = None
                return {"ok": True, "lands_at": round(now, 3), "why": "already at frame %d of %s" % (int(ph.i), plate)}
            rec = seq.insert(plate, now, ttl=0, front=True, by="stall-plate")
            cued = seq.take_cue(now) if rec.get("taken") else None
            if cued != plate:
                if rec.get("taken"):
                    _drop_rows(seq, [rec.get("id")])
                return no("%s not taken (%s)" % (plate, rec.get("why") or cued or seq.reason))
            ph._arm_cam(plate, kind="fade")
            c = getattr(ph, "_cam", None) or {}
            self.plating = {"key": plate, "at": float(c.get("t0", now)) + float(c.get("dur", STALL_FADE_S))}
            self.last = "plate: %s -> %s frame 0 at %.2f" % (ph.key, plate, self.plating["at"])
            self.note("stall", self.last)
            return {"ok": True, "lands_at": round(self.plating["at"], 3), "why": "fading to %s frame 0" % plate}

    # ---- inside the lock (the stall's pick and start) ---------------------------------
    def _pick(self, ph, ready=None, avoid=None, chain=None):
        """(pick, frames, why): the pool pick, random and never the one just played (INREPLY chain: from every flourish of
        the hub allowed in a pause, fill_clips, never one in `avoid`)."""
        g = ph.seq.graph
        hub = g.start(ph.key)
        short = chain is not None and str(chain.get("rung") or "") == "short"
        pool = role_clips(g, ROLE_STALL, hub) if chain is None else fill_clips(g, hub, str(chain.get("context") or "paused"))
        if short:
            # (THE PAUSE LADDER, rung 2) the short swallow: the library's role pause_short, empty until his take fills it
            # (b26 relief valve, 95's ruling 12-05 16:3x) the library's pause_short clips ON THEIR OWN (the hold at the anchor,
            # v2-pause-hold, is not a flourish of the fill pool), never the one just played in this hold
            pool = [k for k in role_clips(g, "pause_short", hub) if k not in (avoid or [])]
        if not pool:
            return None, 0, ("the library names no stall clip on %s" % hub if chain is None
                             else "the library names no pause_short clip on %s" % hub if short
                             else "the library names no flourish for a pause on %s" % hub)
        if _hooked():
            # (11-29) WARM films only: a cold one is asked of the warm thread, never decoded here (inside the lock)
            warm = [k for k in pool if _is_warm(k, ready)]
            if not warm:
                _want_warm(pool)
                return None, 0, "%s is not warm yet" % pool[0]
            if len(warm) < len(pool):
                _want_warm([k for k in pool if k not in warm])
            pool = warm
        elif ready is not None:
            warm = [k for k in pool if ready(k)]
            pool = warm or pool
        pick = (g.pool_pick(ROLE_STALL, self.rng) if hasattr(g, "pool_pick") else "") if chain is None else ""
        if chain is None and (pick not in pool or (pick == self.last_key and len(pool) > 1)):
            last = (getattr(g, "_pool_last", None) or {}).get(ROLE_STALL) or self.last_key
            pick = self.rng.choice([k for k in pool if k != last] or pool)
        v = (chain or {}).get("valve") if chain is not None else None
        if isinstance(v, dict) and v.get("key"):
            # (b26 relief valve) the PLANNED hold: the library's hold-at-the-anchor clip, never another (no prop: his "without
            # water or cough"); missing or cold = refused, said plainly (house-speak then holds on her plate)
            k = str(v["key"])
            if _hooked() and not _is_warm(k, ready):
                _want_warm([k])
                return None, 0, "%s is not warm yet" % k
            try:
                arr = ph.lib.frames(k)
            except Exception:  # noqa: BLE001
                arr = None
            n = len(arr) if arr is not None else 0
            if n <= 0:
                return None, 0, "the library has no hold clip %s" % k
            self._first_choice = False
            return k, n, ""
        if chain is not None:
            rest = [k for k in pool if k not in (avoid or [])]
            if not rest:                                # (INREPLY chain) never one clip twice in a hold
                return None, 0, "every pause clip has played in this hold (%d)" % len(pool)
            first, w = pause_first(g)
            self._first_choice = False
            if int(chain.get("n") or 1) == 1 and not short and first in rest and self.rng.random() < w:
                pick, self._first_choice = first, True  # (INREPLY chain) the first-choice pause clip, about w of the time
            else:
                others = [k for k in rest if k != first] if int(chain.get("n") or 1) == 1 else rest
                pick = self.rng.choice(others or rest)  # (INREPLY chain) any other, never one played in this hold
        try:
            arr = ph.lib.frames(pick)
        except Exception:  # noqa: BLE001
            arr = None
        n = len(arr) if arr is not None else 0
        if n <= 0:
            return None, 0, "%s has no frames" % pick
        return pick, n, ""

    def _start(self, ph, pick: str, n: int, need: float, now: float, reps: int = 1, then=()) -> dict:
        seq = ph.seq
        plate = ph.key
        where = self._where if any_listen_on() else {}
        if where.get("plate"):
            plate = where["plate"]                          # (ANY_LISTEN) she lands on the plate loop, not the loop she left
        if where.get("how") == "after_flourish":
            return self._start_after_flourish(ph, pick, n, need, now, plate, float(where["end_at"]))
        rec = seq.insert(pick, now, ttl=0, front=True, by="stall")
        if not rec.get("taken"):
            return self._no("refused: %s" % rec.get("why"))
        self._seq = seq
        _wait_pass(seq, pick, True)                     # the conversation and speech-tail holds let it through
        cued = seq.take_cue(now)
        if cued != pick:
            _drop_rows(seq, [rec.get("id")])
            _wait_pass(seq, pick, False)
            return self._no("not taken now (%s)" % (cued or seq.reason))
        self.plating = None
        ph._arm_cam(pick, kind="fade")
        cam = getattr(ph, "_cam", None) or {}
        back = seq.insert(plate, now, ttl=0, front=True, by="stall")   # the plate at its end (every stall ends there)
        self.row_id = back.get("id") if back.get("taken") else None
        for _ in range(max(1, int(reps)) - 1):
            seq.insert(pick, now, ttl=0, front=True, by="stall")   # (b26 relief valve) the hold clip again, before the plate
        extra_n = 0
        for k2, n2 in reversed(list(then)):                         # (b26 BREATH CLIPS) the next whole clips, then the plate: each insert
            seq.insert(k2, now, ttl=0, front=True, by="stall")      # goes to the FRONT, so the last one is inserted first
            extra_n += int(n2)
        self.key, self.plate, self.need_s, self.how = pick, plate, need, "playing"
        self.bias_used = self.late_s if stall_learn_late_on() else 0.0
        self.lands_at = (float(cam.get("t0", now)) + float(cam.get("dur", 0.5)) + (max(1, int(reps)) * n + extra_n) / FPS
                         + self.bias_used)
        self.from_key, self.enter, self.started_at, self.asked_at, self.planned_at = (
            ph.key, "fade %.1f s" % float(cam.get("dur", STALL_FADE_S)), None, now, self.lands_at)
        self.n, self.landed_at, self.lands_at_now = n * max(1, int(reps)) + extra_n, None, self.lands_at
        self.last = "stall %s for a %.2f s wait (%s): back on %s at %.2f" % (pick, need, self.line or "-", plate,
                                                                            self.lands_at)
        self.last = self._inside(need, now) + self.last
        self.note("stall", self.last)
        out = {"ok": True, "played": pick, "lands_at": round(self.lands_at, 3),
               "why": self._inside(need, now) + "a %.1f s wait: %s, then %s frame 0" % (need, pick, plate)}
        if stall_land_on():
            out["land"] = True
        self._whole_note(ph, pick, plate, out)
        return out

    def _start_after_flourish(self, ph, pick: str, n: int, need: float, now: float, plate: str, end_at: float) -> dict:
        """(ANY_LISTEN) the stall is taken at the flourish's own end (it ends on the plate: no fade), the plate after it."""
        seq = ph.seq
        rec = seq.insert(pick, now, ttl=0, front=True, by="stall")
        if not rec.get("taken"):
            return self._no("refused: %s" % rec.get("why"))
        self._seq = seq
        _wait_pass(seq, pick, True)
        at = seq.index_of(rec.get("id"))
        back = seq.insert(plate, now, ttl=0, by="stall", at=(at + 1) if at is not None and at >= 0 else None)
        self.row_id = back.get("id") if back.get("taken") else None
        self._pick_row = rec.get("id")
        self.plating = None
        self.wait_for = ph.key
        self.key, self.plate, self.need_s, self.how = pick, plate, need, "after %s" % ph.key
        self.bias_used = self.late_s if stall_learn_late_on() else 0.0
        self.lands_at = end_at + n / FPS + self.bias_used
        self.from_key, self.enter, self.started_at, self.asked_at, self.planned_at = (
            ph.key, "no fade", None, now, self.lands_at)
        self.n, self.landed_at, self.lands_at_now = n, None, self.lands_at
        self.last = "stall %s after %s ends (%.2f s wait, %s): back on %s at %.2f" % (
            pick, ph.key, need, self.line or "-", plate, self.lands_at)
        self.last = self._inside(need, now) + self.last
        self.note("stall", self.last)
        out = {"ok": True, "played": pick, "lands_at": round(self.lands_at, 3),
               "why": self._inside(need, now) + "a %.1f s wait: %s at the end of %s, then %s frame 0" % (need, pick, ph.key, plate)}
        if stall_land_on():
            out["land"] = True
        self._whole_note(ph, pick, plate, out)
        return out

    def _whole_note(self, ph, pick: str, plate: str, out: dict) -> None:
        """(HOUSE_STALL_START_FOLLOWS_GLASS) the answer carries "follow_glass" (house-speak's half acts only on it, or on its
        own env), and a clip left only at its end (HOUSE_STALL_WHOLE and its row's "whole"), which lands on `plate` frame 0
        at lands_at whatever a land asks, says so. Off = nothing added."""
        if not start_follows_glass_on():
            return
        out["follow_glass"] = True
        if not stall_whole_on():
            return
        try:
            whole = bool((ph.seq.graph.row(pick) or {}).get("whole"))
        except Exception:  # noqa: BLE001 - unknown: not whole (house-speak learns it from the land answer instead)
            whole = False
        if whole:
            out["whole"] = True
            out["key"] = plate

    def _inside(self, need: float, now: float) -> str:
        """(11-29) a wait longer than the stall itself: ONE stall plays, the rest of the wait she is on the plate."""
        if self.lands_at is not None and need > (float(self.lands_at) - now) + 0.05:
            return "one stall inside a %.1f s wait (the rest on the plate): " % need
        return ""

    def land(self, ph, loop_frame, at=None, line: str = "", anchors=(), busy: bool = False, tool=None) -> dict:
        """(HOUSE_STALL_LAND) she leaves the stall (or the loop she is on) by the 0.5 s fade so that frame `loop_frame` of
        her plate loop shows at `at` (default: as soon as the fade can), and the loop runs on from there. Answers the REAL
        time that frame will be on the glass."""
        with self.lock:
            now = self.clock()

            def no(why):
                self.last = "no land: %s" % why
                self.note("stall", self.last)
                return {"ok": False, "lands_at": None, "loop_frame": None, "from": None, "clip_played_s": None, "why": why}
            if ph is None or not getattr(ph, "seq", None):
                return no("no player")
            if self._on_air(ph, busy):
                return no("she is on the air")
            _rs = self._recovery_state(ph)
            if _rs is not None and _rs["state"] in ("down", "up", "pending"):
                # (12-16) her way down / way up is on the glass: the voice waits for its end; nothing is moved (a later land finds her at the desk)
                _left = self._transit_left_s(ph, _rs)
                return {"ok": True, "lands_at": round(max(float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else now, now + _left), 4),
                        "loop_frame": loop_frame, "from": ph.key, "clip_played_s": None, "way_down": True, "why": "her move to the %s is on the glass: it runs to its end" % ("pose" if _rs["state"] == "up" else "desk")}
            if self._in_pose(ph):
                return no("she is in the pose: her loop runs on, no land onto the desk plate")      # (12-14) a land would fade her out of the pose
            if tool is not None and (tool.film is not None or tool.want or tool.land is not None):
                return no("she is heads down at her work")
            g = ph.seq.graph
            cam = getattr(ph, "_cam", None)
            here = ph.key
            o = getattr(self, "other", None)
            from_spoken = False
            if o is not None and getattr(o, "items", None):
                cur = next((i for i in o.items if i["key"] in (ph.key, cam.get("to") if cam else None)), None)
                if cur is None or cur["role"] != ROLE_STALL:
                    return no("her words are not cut (%s is playing)" % (cur["key"] if cur else "a spoken film"))
                o._abandon_for_land(ph)                     # the stall part of a spoken sequence: the rest is not played
                from_spoken = True
            plate = plate_for(g, g.start(here) or ph.seq.here, anchors, None)
            if not plate:
                return no("no plate on %s" % (g.start(here) or "?"))
            try:
                n_plate = len(ph.lib.frames(plate) or [])
            except Exception:  # noqa: BLE001
                n_plate = 0
            if n_plate <= 0:
                return no("%s has no frames" % plate)
            try:
                N = int(loop_frame) % n_plate
            except (TypeError, ValueError):
                return no("loop_frame is not a frame number")
            in_stall = self.key is not None and (here == self.key or (cam and cam.get("to") == self.key))
            if not in_stall and not from_spoken:
                if cam:
                    return no("a move is running on the glass")
                if g.role(here) != "loop" or not (here == plate or here in listen_pool_keys(g, g.start(here))):
                    return no("she is on %s, not on her listening films" % (here or "nothing"))
            if in_stall and not from_spoken and stall_whole_on() and self.lands_at is not None \
                    and not (getattr(self, "planned", None) and self.key == self.planned) \
                    and (g.row(self.key) or {}).get("whole") and now < float(self.lands_at) - 1.0 / FPS:
                # (HOUSE_STALL_WHOLE) a pause film that may only be left at its last frame: no lander, the answer is its end
                self.last = "land asked: %s is a whole clip, left at its end %.2f" % (self.key, float(self.lands_at))
                self.note("stall", self.last)
                out = {"ok": True, "lands_at": round(float(self.lands_at), 3), "loop_frame": N, "from": here,
                       "clip_played_s": round(now - float(self.started_at), 3) if self.started_at is not None else None,
                       "whole": True, "why": "%s is left only at its end" % self.key}
                if start_follows_glass_on():
                    out["follow_glass"] = True              # (HOUSE_STALL_START_FOLLOWS_GLASS) house-speak's half acts
                return out
            dur, late = STALL_FADE_S, max(0.0, float(self.fade_late_s))
            try:
                T = float(at) if at is not None else now + dur + late
            except (TypeError, ValueError):
                T = now + dur + late
            if not in_stall and here == plate:
                # already on the plate loop: if the loop's own clock brings frame N within 2 frames at T, nothing moves
                try:
                    f_at_t = (int(ph.i) + (T - float(ph.i_at)) * FPS) % n_plate
                    d = min(abs(f_at_t - N), n_plate - abs(f_at_t - N))
                except (TypeError, ValueError):
                    d = 99
                if d <= 2 and T >= now:
                    self.landed_at = self.lands_at_now = T
                    return {"ok": True, "lands_at": round(T, 3), "loop_frame": N, "from": here, "clip_played_s": None,
                            "why": "she is on %s and frame %d comes round by itself" % (plate, N)}
            arm_at = T - dur - late
            if arm_at < now:
                arm_at, T = now, now + dur + late
            played = round(now - float(self.started_at), 3) if (in_stall and self.started_at is not None) else None
            if from_spoken and cam and cam.get("to") == here:
                return no("a move is running on the glass")
            self.lander = {"frame": N, "at": T, "lands_at": T, "plate": plate, "arm_at": arm_at, "phase": "pending",
                           "from": self.key if in_stall else here, "line": str(line or "")[:80], "asked_at": now}
            if in_stall:
                self.lands_at = self.lands_at_now = T
            self.landed_at = None
            self.last = "land asked: %s frame %d at %.2f (from %s)" % (plate, N, T, self.lander["from"])
            self.note("stall", self.last)
            if arm_at <= now:
                self._land_arm(ph, now)
                if self.lander is None:
                    return no(self.last)
            L = self.lander
            return {"ok": True, "lands_at": round(float(L["lands_at"]), 3), "loop_frame": N, "from": L["from"],
                    "clip_played_s": played, "why": "%s frame %d at %.2f" % (plate, N, float(L["lands_at"]))}

    def _learn_fade(self, raw: float) -> None:
        raw = max(0.0, min(1.0, float(raw)))
        self.fade_late_s = raw if self.fade_late_s <= 0.0 else round(0.5 * self.fade_late_s + 0.5 * raw, 3)

    def _land_arm(self, ph, now: float) -> None:
        """Start the fade to the plate loop's frame N (inside the lock; the films are warm: nothing is decoded)."""
        L = self.lander
        seq = ph.seq
        if self.key is not None:
            _drop_rows(seq, [self.row_id])                  # the clip's own way to plate frame 0 is not taken
            self.row_id = None
        rec = seq.insert(L["plate"], now, ttl=0, front=True, by="stall-land")
        cued = seq.take_cue(now) if rec.get("taken") else None
        if cued != L["plate"]:
            if rec.get("taken"):
                _drop_rows(seq, [rec.get("id")])
            self.lander = None
            self.last = "land: %s not taken (%s)" % (L["plate"], rec.get("why") or cued or seq.reason)
            self.note("stall", self.last)
            return
        ph._arm_cam(L["plate"], kind="fade")
        cam = getattr(ph, "_cam", None)
        if isinstance(cam, dict):
            cam["frame"] = int(L["frame"])                  # the player starts the loop at this frame (house-conductor)
            try:
                arr = ph.lib.frames(L["plate"])
                if arr is not None and len(arr) > int(L["frame"]) and "dest" in cam:
                    fr = arr[int(L["frame"])]
                    cam["dest"] = fr.copy() if hasattr(fr, "copy") else fr
            except Exception:  # noqa: BLE001
                pass
            L["armed_at"] = float(cam.get("t0", now))
            L["fade_s"] = float(cam.get("dur", STALL_FADE_S))
        else:
            L["armed_at"], L["fade_s"] = now, STALL_FADE_S
        L["clip_s"] = round(now - float(self.started_at), 2) if (self.key is not None and self.started_at) else None
        L["phase"] = "fading"
        if self.key is not None:
            self.how = "landing early"

    def _land_tick(self, ph, busy: bool) -> bool:
        """(LAND) True = handled this pass (the rest of the tick waits)."""
        L = self.lander
        now = self.clock()
        cam = getattr(ph, "_cam", None)
        if L["phase"] == "pending":
            if now < float(L["arm_at"]):
                return False                                # the clip (or the loop) plays on until the fade must start
            if self._on_air(ph, busy):
                self.lander = None
                self.last = "land dropped: she is on the air"
                return False
            self._land_arm(ph, now)
            return True
        if cam and cam.get("to") == L["plate"]:
            return True                                     # the fade is running
        if ph.key == L["plate"]:
            off = now - float(L["lands_at"])
            when = "on time" if abs(off) <= 2.0 / FPS else "%+.2f s" % off
            _say("left %s at %s s for %s frame %d (asked for line %s), %s" % (
                L["from"], ("%.2f" % L["clip_s"]) if L.get("clip_s") is not None else "-", L["plate"], int(L["frame"]),
                L["line"] or "-", when))
            self._learn_fade(now - (float(L.get("armed_at", now)) + float(L.get("fade_s", STALL_FADE_S))))
            self.landed_at = self.lands_at_now = now
            self.lander = None
            if self.key is not None:
                self._done("landed early on %s frame %d" % (L["plate"], int(L["frame"])))
            return True
        self.lander = None                                  # something else moved her
        self.last = "land dropped: %s moved her" % (ph.key or "something")
        return False

    def end(self, ph, why: str = "asked", by: str | None = None) -> dict:
        """He speaks, a wake, the pictures came early, her mouth on the air: back on the plate within the 0.5 s fade.
        `by` (HOUSE_STALL_PLAN, the route passes the post's own): only his FIRST WORD ("bridge: barge") and the tool-work
        hearing poll ("bridge: tool work") mean he is speaking NOW; a finished transcript ("bridge: heard") arrives after he
        has stopped, so it ends a stall in flight as before but neither marks him speaking nor clears a reservation
        (11-29, the notice case: plan, then "play: he is speaking" right after his question had ended). by None = the
        rule before (any 'speak' / 'heard' / wake)."""
        with self.lock:
            w = str(why or "").lower()
            b = str(by or "").lower()
            done_talking = by is not None and b.endswith("heard")
            speaking = (b.endswith("barge") or b.endswith("tool work") or w == "wake") if by is not None else (
                "speak" in w or "heard" in w or w == "wake")
            if speaking:
                self.heard_at = self.clock()                # (HOUSE_STALL_PLAN) a planned stall is not played over him
            if not done_talking:
                self.reserved = None                        # an explicit end clears a reservation (11-29)
            if self.key is None:
                return dict(self.status(), why="no stall playing")
            self._end(ph, why, who=by or why)
            return self.status()

    # ---- the render thread --------------------------------------------------
    def tick(self, ph, busy: bool = False) -> None:
        with self.lock:
            if self.lander is not None and self._land_tick(ph, busy):
                return
            if self.plating is not None:
                cam = getattr(ph, "_cam", None)
                if not (cam and cam.get("to") == self.plating["key"]):
                    if ph.key != self.plating["key"] or self.clock() >= float(self.plating["at"]):
                        self.plating = None                 # landed, or something else moved her
            if self.key is None:
                return
            if self.wait_for is not None:
                # (ANY_LISTEN) the stall is queued for the flourish's end
                if ph.key == self.wait_for:
                    if self._on_air(ph, busy):
                        _drop_rows(ph.seq, [getattr(self, "_pick_row", None)])
                        self._done("on air before %s began: dropped" % self.key)
                    elif self.clock() > float(self.lands_at or 0) + 1.0:
                        _drop_rows(ph.seq, [getattr(self, "_pick_row", None)])
                        self._done("%s never ended: dropped" % self.wait_for)
                    return
                self.wait_for = None
            now = self.clock()
            cam = getattr(ph, "_cam", None)
            to = cam.get("to") if cam else None
            if to is not None and to == self.plate:
                return                                      # the fade out (an early end) is running
            in_stall = ph.key == self.key or to == self.key
            if in_stall and self._on_air(ph, busy):
                self._end(ph, "on air")                     # she never speaks over a stall
                return
            if to == self.key:
                return                                      # the fade in is running
            if ph.key == self.key and self.started_at is None:
                self.started_at = now
                _say("started %s at frame 0 (from %s, %s)" % (self.key, self.from_key or "?", self.enter or "fade"))
                if self.enter.startswith("fade") and self.planned_at is not None and self.n:
                    # (LAND) how late the fade's end showed: a land's fade is armed that much earlier
                    raw = now - (float(self.planned_at) - float(self.bias_used) - self.n / FPS)
                    self._learn_fade(raw)
            if ph.key == self.key and self.n:
                # the playhead's own clock: the frames left from the frame on the glass
                try:
                    self.lands_at_now = float(ph.i_at) + max(0, self.n - int(ph.i)) / FPS
                except (TypeError, ValueError):
                    pass
            if ph.key == self.plate:
                _say(_landed_line(self.plate, now, self.started_at or self.asked_at or now, self.planned_at, self.line))
                self.landed_at = self.lands_at_now = now
                if self.how == "playing" or str(self.how).startswith("after "):
                    # (11-29) learn how late a whole stall lands against its frame arithmetic (not after an early end)
                    raw = now - (float(self.planned_at) - float(self.bias_used)) if self.planned_at is not None else 0.0
                    raw = max(0.0, min(1.5, raw))
                    self.late_s = raw if self.late_s <= 0.0 else round(0.5 * self.late_s + 0.5 * raw, 3)
                self._done("landed on %s" % self.plate)
                return
            if ph.key == self.key:
                if now > float(self.lands_at or now) + 1.0:
                    self._done("%s ran past its landing" % self.key)
                return
            self._done("stood aside: %s moved her" % (ph.key or "something"))

    def holds(self) -> bool:
        with self.lock:
            return self.key is not None

    def clock_for(self, ph, frames_of) -> dict | None:
        """While a stall is in flight: the plate, frame 0, at the landing. None = the glass's own clock is right."""
        with self.lock:
            L = self.lander
            if L is not None:
                try:
                    n = len(frames_of(L["plate"]) or [])
                except Exception:  # noqa: BLE001
                    n = 0
                return {"key": L["plate"], "frame": int(L["frame"]), "at": round(float(L["lands_at"]), 4), "fps": FPS,
                        "frames": n} if n > 0 else None
            if self.key is None and self.plating is not None:
                p = self.plating
                if ph.key == p["key"] and not getattr(ph, "_cam", None) and self.clock() >= float(p["at"]):
                    return None
                try:
                    n = len(frames_of(p["key"]) or [])
                except Exception:  # noqa: BLE001
                    n = 0
                return {"key": p["key"], "frame": 0, "at": round(float(p["at"]), 4), "fps": FPS, "frames": n} if n > 0 else None
            if self.key is None or not self.plate or self.lands_at is None:
                return None
            if ph.key == self.plate and not getattr(ph, "_cam", None) and self.clock() >= float(self.lands_at):
                return None
            try:
                n = len(frames_of(self.plate) or [])
            except Exception:  # noqa: BLE001
                n = 0
            if n <= 0:
                return None
            return {"key": self.plate, "frame": 0, "at": round(float(self.lands_at), 4), "fps": FPS, "frames": n}

    def status(self, why: str = "") -> dict:
        with self.lock:
            out = {"ok": True, "playing": self.key, "plate": self.plate,
                   "lands_at": round(self.lands_at, 3) if self.lands_at is not None else None,
                   "line": self.line, "how": self.how, "last": self.last, "last_end_at": self.last_end_at,
                   "started_at": round(self.started_at, 3) if self.started_at is not None and self.key else None,
                   "lands_at_now": round(self.lands_at_now, 3) if self.lands_at_now is not None else None,
                   "landed_at": round(self.landed_at, 3) if self.landed_at is not None else None,
                   "late_s": round(self.late_s, 3)}
            if self.lander is not None:
                out.update(lands_at_now=round(float(self.lander["lands_at"]), 3), loop_frame=int(self.lander["frame"]),
                           landing="pending" if self.lander["phase"] == "pending" else "fading")
            if why:
                out["why"] = why
            return out

    # ---- inside the lock ---------------------------------------------------
    def _no(self, why: str) -> dict:
        self.last = "no stall: %s" % why
        self.note("stall", self.last)
        return {"ok": True, "played": None, "lands_at": None, "why": why}

    def _no_plan(self, why: str) -> dict:
        self.last = "no stall planned: %s" % why
        self.note("stall", self.last)
        return {"ok": True, "pick": None, "frames": 0, "fps": FPS, "why": why}

    def _refuse(self, ph, need: float, now: float, anchors, busy: bool, tool, air: bool = True,
                own_reservation: bool = False, chain=None) -> str:
        _rr = self._recovery_refuse(ph)                            # (12-16) never a desk pause clip from the pose
        if _rr:
            return _rr
        if self.key is not None:
            return "a stall is already playing (%s)" % self.key
        o = getattr(self, "other", None)
        if o is not None and o.busy(now):
            return "a spoken sequence is in flight or reserved"     # (HOUSE_STALL_SPOKEN) never two at once
        r = self.reserved
        if r is not None and now <= float(r["until"]) and not own_reservation:
            return "a stall is reserved (%s) for %.1f s more" % (r["pick"], float(r["until"]) - now)
        if need < stall_min_s():
            return "a %.2f s wait is under %.1f s: a plain pause on her loop" % (need, stall_min_s())
        if need > stall_max_s() and chain is None:
            return "a %.2f s wait is over %.1f s: her loop or heads-down, never a chain" % (need, stall_max_s())
        same_hold = chain is not None and self.last_hold is not None and str(chain.get("hold") or "") == self.last_hold
        same_hold = same_hold or (chain is not None and isinstance(chain.get("valve"), dict))   # (b26 relief valve) planned
        if self.last_end_at is not None and now - self.last_end_at < stall_gap_s() and not same_hold:
            return "the last stall ended %.1f s ago (at least %.0f s apart)" % (now - self.last_end_at, stall_gap_s())
        o_end = getattr(o, "last_end_at", None) if o is not None else None
        if o_end is not None and now - o_end < stall_gap_s():   # (SPOKEN) a sequence's stall counts for the gap too
            return "the last stall ended %.1f s ago (at least %.0f s apart)" % (now - o_end, stall_gap_s())
        if tool is not None and (tool.want or tool.film is not None or tool.land is not None):
            return "she is heads down at her work"
        if ph is None or not getattr(ph, "seq", None):
            return "no player"
        if getattr(ph, "_cam", None):
            return "a move is running on the glass"
        if air and self._on_air(ph, busy):
            return "she is on the air"
        g = ph.seq.graph
        self._where = {}
        if g.role(ph.key) != "loop":
            if any_listen_on() and ph.key in listen_pool_keys(g, g.start(ph.key)):
                # (ANY_LISTEN) a flourish of her listening pool in motion: it ends on the plate; wait for that if it is near
                plate = plate_for(g, g.start(ph.key), anchors, None)
                arr = ph.lib.frames(ph.key)
                n = len(arr) if arr is not None else 0
                left = (n - int(ph.i)) / FPS if n else 99.0
                if not plate:
                    return "no plate on %s" % g.start(ph.key)
                if left > STALL_FLOURISH_WAIT_S:
                    return "%s, a flourish of her listening pool, is still moving for %.1f s (the stall waits %.1f s at most)" % (
                        ph.key, left, STALL_FLOURISH_WAIT_S)
                self._where = {"how": "after_flourish", "plate": plate, "end_at": float(ph.i_at) + left}
                return ""
            return "%s is not a loop (a flourish or a slide plays to its end)" % (ph.key or "nothing")
        plate = plate_for(g, g.start(ph.key), anchors, None)
        if not plate or ph.key != plate:
            if any_listen_on() and plate and ph.key in listen_pool_keys(g, g.start(ph.key)):
                # (ANY_LISTEN) another loop of her listening pool: the fade lands on the stall's frame 0, which IS the plate
                self._where = {"how": "from_listen_loop", "plate": plate}
                return ""
            return "she is on %s, not on her plate %s" % (ph.key, plate)
        return ""

    def _on_air(self, ph, busy: bool) -> bool:
        try:
            return bool(busy or ph.mouth.painting())
        except Exception:  # noqa: BLE001 - unknown is on the air
            return True

    def _end(self, ph, why: str, who: str | None = None) -> None:
        seq = ph.seq
        if self.wait_for is not None and ph.key == self.wait_for:
            # (ANY_LISTEN) it has not begun: the flourish ends on its own, the stall and its plate row are dropped
            _drop_rows(seq, [getattr(self, "_pick_row", None)])
            self._done("ended before it began (%s)" % why)
            return
        cam = getattr(ph, "_cam", None)
        now = self.clock()
        if cam and cam.get("to") == self.key:
            # still dissolving in: the same dissolve lands on the plate instead (the stall's frame 0 IS the plate)
            cam["to"] = self.plate
            try:
                arr = ph.lib.frames(self.plate)
                if arr is not None and len(arr) and "dest" in cam:
                    cam["dest"] = arr[0].copy() if hasattr(arr[0], "copy") else arr[0]
            except Exception:  # noqa: BLE001
                pass
            _drop_rows(seq, [self.row_id])
            self.row_id = None
            self.lands_at = float(cam["t0"]) + float(cam["dur"])
        elif ph.key == self.key:
            _drop_rows(seq, [self.row_id])
            self.row_id = None
            rec = seq.insert(self.plate, now, ttl=0, front=True, by="stall")
            cued = seq.take_cue(now) if rec.get("taken") else None
            if cued != self.plate:
                if rec.get("taken"):
                    _drop_rows(seq, [rec.get("id")])
                self._done("end (%s): %s not taken (%s)" % (why, self.plate, rec.get("why") or cued or seq.reason))
                return
            ph._arm_cam(self.plate, kind="fade")
            c2 = getattr(ph, "_cam", None) or {}
            self.lands_at = float(c2.get("t0", now)) + float(c2.get("dur", 0.5))
        else:
            return                                          # already on the plate or landing there
        _say("ended early by %s after %.2f s" % (who or why, max(0.0, now - float(self.started_at or self.asked_at or now))))
        self.how = "ended (%s)" % why
        self.last = "stall %s ended (%s): back on %s at %.2f" % (self.key, why, self.plate, self.lands_at)
        self.note("stall", self.last)

    def _done(self, why: str) -> None:
        if self._seq is not None:
            _drop_rows(self._seq, [self.row_id])
            _wait_pass(self._seq, self.key, False)
        self.wait_for = None
        self.last_key, self.last_end_at = self.key, self.clock()
        self.key, self.plate, self.lands_at, self.row_id, self.how = None, None, None, None, ""
        self.last = why
        self.note("stall", why)


class Spoken:
    """THE SPOKEN STALL (HOUSE_STALL_SPOKEN, 2026-11-29; his ruling: her scripted lines are RENDERED FILMS of her with their
    own sound). One plan / play of a SEQUENCE of pool clips, e.g. ["notice", "stall", "thanks"] or ["work_warning"]:
      - each item is a role (stall, notice, thanks, work_warning: a pool, random, never the one it played last) or a clip key
        of one of those pools; a film whose row names a `sound` wav that is missing is never picked;
      - from the plate (or another loop of her listening pool, with ANY_LISTEN): the 0.5 s fade to the first film's frame 0,
        the rest queued back to back at the plate seams with no fade, the plate after the last; every film passes the
        conversation and speech-tail holds while it is in flight (Sequencer.wait_pass);
      - work_warning starts HEADS-DOWN (its first frame is the heads-down still, its last the plate): it is played only while
        she is down at her work (the tool-work state), by the 0.5 s fade from her working film, and lands her UP on the plate
        through that state (ToolWork.up_by), alone in its sequence;
      - the reply names each film's first MOVING frame (starts_at), its frames, its wav and the wav's length; house-speak
        plays each wav at its starts_at with no mouth sheet, so nothing paints over her filmed mouth;
      - the loop clock names the plate, frame 0, at lands_at; {op: end} ends the whole sequence (the 0.5 s fade to the plate).
    The HTTP thread asks, the render thread ticks, the loop clock reads; one lock."""

    def __init__(self, clock=time.time, rng=None, note=None, stall=None) -> None:
        self.clock, self.rng = clock, (rng or random.Random())
        self.note = note or (lambda what, why: None)
        self.lock = threading.RLock()
        self.stall = stall                   # the plain stall's state: never both at once, one gap between stalls
        self.items: list = []                # in flight: [{key, role, starts_at, frames, sound, sound_s}]
        self.plate: str | None = None
        self.lands_at: float | None = None
        self.rows: list = []                 # queue rows it put there (the later films and the plate)
        self.via_tool = None                 # the tool-work state, when a work warning brings her up
        self.reserved: dict | None = None    # {"sequence", "picks", "until"}
        self.last_of: dict = {}              # role -> the key it played last (no immediate repeat)
        self.last_end_at: float | None = None
        self.last = ""
        self._seq = None
        self.from_key: str | None = None     # (the log) as the Stall's
        self.started_at: float | None = None
        self.asked_at: float | None = None
        self.planned_at: float | None = None
        self.line = ""

    # ---- read -----------------------------------------------------------------
    def busy(self, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        with self.lock:
            return bool(self.items) or bool(self.reserved and now <= float(self.reserved["until"]))

    def status(self, why: str = "") -> dict:
        with self.lock:
            out = {"ok": True, "playing": [i["key"] for i in self.items], "plate": self.plate,
                   "lands_at": round(self.lands_at, 3) if self.lands_at is not None else None, "last": self.last}
            if why:
                out["why"] = why
            return out

    def clock_for(self, ph, frames_of) -> dict | None:
        """In flight: the plate, frame 0, at the landing (the tool-work state names it for a work warning)."""
        with self.lock:
            if not self.items or self.via_tool is not None or not self.plate or self.lands_at is None:
                return None
            if ph.key == self.plate and not getattr(ph, "_cam", None) and self.clock() >= float(self.lands_at):
                return None
            try:
                n = len(frames_of(self.plate) or [])
            except Exception:  # noqa: BLE001
                n = 0
            return {"key": self.plate, "frame": 0, "at": round(float(self.lands_at), 4), "fps": FPS, "frames": n} if n else None

    # ---- asked (HTTP thread) ------------------------------------------------
    def plan(self, ph, sequence, anchors=(), tool=None, lib_dir=None, ready=None) -> dict:
        """Every check but 'on the air'; the picks are RESERVED for HOUSE_STALL_RESERVE_S; nothing plays."""
        with self.lock:
            now = self.clock()
            seq_in = self._sequence(sequence)
            if isinstance(seq_in, str):
                return self._no_plan(seq_in)
            r = self.reserved
            if r is not None and now <= float(r["until"]) and not self.items:
                if list(seq_in) in (r["sequence"], r["picks"], r.get("asked")) and r.get("reply"):
                    # (11-29, round 2) the same plan again while it lives: granted again, the life left
                    return dict(r["reply"], why="already reserved", life_s=round(float(r["until"]) - now, 3))
                self.reserved = None                        # a DIFFERENT sequence replaces the reservation
            asked = list(seq_in)
            seq_in, dropped = self._reduce(ph, seq_in, lib_dir)
            if not seq_in:
                return self._no_plan("the library names no film for %s" % self._left_out(dropped))
            why = self._refuse(ph, seq_in, now, anchors, tool, air=False, busy=False)
            if why:
                return self._no_plan(why)
            picks, why = self._picks(ph, seq_in, lib_dir, ready)
            if why:
                return self._no_plan(why)
            self.reserved = {"sequence": list(seq_in), "asked": asked, "picks": [p["key"] for p in picks],
                             "until": now + stall_reserve_s()}
            fade = STALL_FADE_S
            total = fade + sum(p["frames"] for p in picks) / FPS
            self.last = "spoken %s reserved for %.0f s%s" % ("+".join(self.reserved["picks"]), stall_reserve_s(),
                                                             (" (no film for %s: left out)" % self._left_out(dropped)) if dropped else "")
            self.note("stall", self.last)
            main = next((p for p in picks if p["role"] == ROLE_STALL), picks[0])
            out = {"ok": True, "pick": main["key"], "frames": main["frames"], "sequence": self.reserved["picks"],
                    "spoken": any(p.get("sound") for p in picks), "picks": self.reserved["picks"],
                    "items": [dict(p, starts_at=None) for p in picks], "fps": FPS, "fade_s": fade,
                    "lands_in_s": round(total, 3), "left_out": dropped,
                    "why": "reserved for %.0f s%s" % (stall_reserve_s(),
                                                      ("; no film for %s" % self._left_out(dropped)) if dropped else ""),
                   "life_s": round(stall_reserve_s(), 3)}
            if stall_land_on() and any(p["role"] == ROLE_STALL for p in picks):
                out["land"] = True                          # (LAND) a land during its stall part leaves for the pictures
            self.reserved["reply"] = dict(out)
            return out

    def play(self, ph, sequence, line: str = "", anchors=(), busy: bool = False, tool=None, heard: bool = False,
             heard_at=None, lib_dir=None, ready=None) -> dict:
        """Play the sequence now (its reservation when there is one), or say plainly why not; a refusal for a passing reason
        keeps the reservation."""
        with self.lock:
            now = self.clock()
            seq_in = self._sequence(sequence)
            if isinstance(seq_in, str):
                return self._no(seq_in)
            r = self.reserved
            if r is not None and now > float(r["until"]):
                self.reserved = r = None
            if r is not None and list(seq_in) not in (r["sequence"], r["picks"], r.get("asked")):
                return self._no("another spoken sequence is reserved (%s)" % "+".join(r["picks"]))
            if r is None:
                seq_in, dropped = self._reduce(ph, seq_in, lib_dir)
                if not seq_in:
                    return self._no("the library names no film for %s" % self._left_out(dropped))
            else:
                seq_in = list(r["sequence"])
            if heard or (heard_at is not None and now - float(heard_at) < stall_heard_s()):
                return self._no("he is speaking")
            why = self._refuse(ph, seq_in, now, anchors, tool, air=True, busy=busy, own=r is not None)
            if why:
                return self._no(why)
            if r is not None:
                picks, why = self._picks(ph, r["picks"], lib_dir, None)
            else:
                picks, why = self._picks(ph, seq_in, lib_dir, ready)
            if why:
                return self._no(why)
            left = ph.key
            out = self._start_from_work(ph, picks, now, tool, anchors) if picks[0]["role"] == FROM_WORK else \
                self._start(ph, picks, now, anchors)
            if out.get("played"):
                self.from_key, self.started_at, self.asked_at, self.planned_at, self.line = (
                    left, None, now, self.lands_at, str(line or "")[:80])
                self.reserved = None
                for p in picks:
                    self.last_of[p["role"]] = p["key"]
                self.last = "spoken %s (%s): back on %s at %.2f" % ("+".join(p["key"] for p in picks), line or "-",
                                                                   self.plate, self.lands_at)
                self.note("stall", self.last)
            return out

    def end(self, ph, why: str = "asked") -> dict:
        """The whole sequence ends: back on the plate within the 0.5 s fade; a reservation is cleared."""
        with self.lock:
            self.reserved = None
            if not self.items:
                return self.status(why="no spoken sequence playing")
            seq = ph.seq
            now = self.clock()
            keys = [i["key"] for i in self.items]
            cam = getattr(ph, "_cam", None)
            _drop_rows(seq, self.rows)
            self.rows = []
            if self.via_tool is not None:
                tw = self.via_tool
                with tw.lock:
                    if tw._rows:
                        _drop_rows(seq, tw._rows)
                        tw._rows = []
                    if cam and cam.get("to") in keys:
                        cam["to"] = self.plate               # still dissolving in: the same dissolve lands on the plate
                        self.lands_at = float(cam["t0"]) + float(cam["dur"])
                    elif ph.key in keys and self._fade_plate(ph, now):
                        pass
                    if tw.land is not None:
                        tw.land.update(at=self.lands_at, how="fade")
                        tw.land.pop("via", None)
            elif cam and cam.get("to") in keys:
                cam["to"] = self.plate                       # every film's frame 0 is the plate: the same dissolve lands there
                try:
                    arr = ph.lib.frames(self.plate)
                    if arr is not None and len(arr) and "dest" in cam:
                        cam["dest"] = arr[0].copy() if hasattr(arr[0], "copy") else arr[0]
                except Exception:  # noqa: BLE001
                    pass
                self.lands_at = float(cam["t0"]) + float(cam["dur"])
            elif ph.key in keys:
                self._fade_plate(ph, now)
            _say("ended early by %s after %.2f s" % (why, max(0.0, now - float(self.started_at or self.asked_at or now))))
            self.last = "spoken ended (%s): back on %s at %.2f" % (why, self.plate, self.lands_at or now)
            self.note("stall", self.last)
            return self.status()

    # ---- the render thread --------------------------------------------------
    def tick(self, ph, busy: bool = False) -> None:
        with self.lock:
            if not self.items:
                return
            keys = [i["key"] for i in self.items]
            cam = getattr(ph, "_cam", None)
            to = cam.get("to") if cam else None
            if to == self.plate and ph.key != self.plate:
                return                                      # the fade to the plate (an early end) is running
            if (ph.key in keys or to in keys) and self._on_air(ph, busy):
                self.end(ph, "on air")                      # she never speaks with a drawn mouth over her filmed one
                return
            if to in keys:
                return
            now = self.clock()
            if ph.key == keys[0] and self.started_at is None:
                self.started_at = now
                _say("started %s at frame 0 (from %s, fade %.1f s)" % ("+".join(keys), self.from_key or "?", STALL_FADE_S))
            if ph.key == self.plate and (self.via_tool is None or self.via_tool.land is None):
                _say(_landed_line(self.plate, now, self.started_at or self.asked_at or now, self.planned_at, self.line))
                self._done("landed on %s" % self.plate)
                return
            if ph.key in keys or ph.key == (self.via_tool.film if self.via_tool is not None else None):
                if self.lands_at is not None and self.clock() > float(self.lands_at) + 1.5:
                    self._done("ran past its landing on %s" % ph.key)
                return
            if ph.key == self.plate:
                return                                      # the tool-work state is finishing its landing
            self._done("stood aside: %s moved her" % (ph.key or "something"))

    # ---- inside the lock ---------------------------------------------------
    def _sequence(self, sequence):
        if isinstance(sequence, str):
            sequence = [sequence]
        if not isinstance(sequence, (list, tuple)) or not sequence or not all(isinstance(x, str) and x for x in sequence):
            return "a sequence is a list of roles (%s) or clip keys" % ", ".join(SPOKEN_ROLES)
        if len(sequence) > 6:
            return "a sequence holds at most 6 films"
        return [str(x) for x in sequence]

    def _reduce(self, ph, seq_in, lib_dir):
        """(sequence, dropped roles): a SPOKEN role (notice, thanks) the library has no playable film for is left out, so a
        library with no spoken films plans the plain stall as before (spoken false). Stall and work_warning are kept: their
        own refusals say why."""
        g = ph.seq.graph if ph is not None and getattr(ph, "seq", None) else None
        if g is None:
            return list(seq_in), []
        hub = g.start(ph.key) or ph.seq.here
        out, dropped = [], []
        self._dropped_why = {}
        for item in seq_in:
            if item in ("notice", "thanks"):
                keys, missing = spoken_pool(g, item, hub, lib_dir)
                if not keys:
                    dropped.append(item)
                    if missing:
                        self._dropped_why[item] = "wav missing: %s" % ", ".join(missing)
                    continue
            out.append(item)
        return out, dropped

    def _left_out(self, dropped) -> str:
        why = getattr(self, "_dropped_why", {}) or {}
        return ", ".join("%s (%s)" % (d, why[d]) if d in why else d for d in dropped)

    def _role_of(self, g, item: str, hub):
        if item in SPOKEN_ROLES:
            return item, None
        for role in SPOKEN_ROLES:
            if item in role_clips(g, role, hub):
                return role, item
        return None, None

    def _picks(self, ph, seq_in, lib_dir, ready):
        """([{key, role, frames, sound, sound_s}], why)."""
        g = ph.seq.graph
        hub = g.start(ph.key) or ph.seq.here
        out, used = [], set()
        for i, item in enumerate(seq_in):
            role, key = self._role_of(g, item, hub)
            if role is None:
                return [], "%s is no role and no clip of a spoken pool on %s" % (item, hub)
            if role == FROM_WORK and (i != 0 or len(seq_in) != 1):
                return [], "a work warning plays alone (it starts heads-down)"
            if key is None:
                pool, missing = spoken_pool(g, role, hub, lib_dir)
                if _hooked() and pool:
                    warm = [k for k in pool if _is_warm(k, ready)]
                    if not warm:
                        _want_warm(pool)
                        return [], "%s is not warm yet" % pool[0]
                    if len(warm) < len(pool):
                        _want_warm([k for k in pool if k not in warm])
                    pool = warm
                elif ready is not None:
                    pool = [k for k in pool if ready(k)] or pool
                pool = [k for k in pool if k not in used] or pool
                if not pool:
                    return [], "the library names no %s film on %s%s" % (
                        role, hub, (" (wav missing: %s)" % ", ".join(missing)) if missing else "")
                last = self.last_of.get(role) or (getattr(self.stall, "last_key", None) if role == ROLE_STALL else None)
                key = self.rng.choice([k for k in pool if k != last] or pool)
            else:
                p, _s, miss = sound_of(g, key, lib_dir)
                if miss:
                    return [], "%s: its wav is %s" % (key, miss)
                if not _is_warm(key, ready):
                    _want_warm([key])
                    return [], "%s is not warm yet" % key
            try:
                arr = ph.lib.frames(key)
            except Exception:  # noqa: BLE001
                arr = None
            n = len(arr) if arr is not None else 0
            if n <= 0:
                return [], "%s has no frames" % key
            snd, secs, _ = sound_of(g, key, lib_dir)
            text = str((g.row(key) or {}).get("text") or "").strip() or None   # the words she says in it (her own, for the ear)
            out.append({"key": key, "role": role, "frames": n, "sound": snd, "sound_s": secs, "text": text})
            used.add(key)
        return out, ""

    def _refuse(self, ph, seq_in, now, anchors, tool, air: bool, busy: bool, own: bool = False) -> str:
        _rr = self.stall._recovery_refuse(ph) if self.stall is not None else ""
        if _rr:
            return _rr                                                  # (12-16) no spoken pause film from the pose either
        if self.items:
            return "a spoken sequence is already playing (%s)" % "+".join(i["key"] for i in self.items)
        if not own and self.reserved and now <= float(self.reserved["until"]):
            return "a spoken sequence is reserved (%s)" % "+".join(self.reserved["picks"])
        st = self.stall
        if st is not None and (st.key is not None or (st.reserved and now <= float(st.reserved["until"]))):
            return "a stall is in flight or reserved"
        if ph is None or not getattr(ph, "seq", None):
            return "no player"
        if ROLE_STALL in seq_in:
            ends = [x for x in (self.last_end_at, getattr(st, "last_end_at", None)) if x is not None]
            if ends and now - max(ends) < stall_gap_s():
                return "the last stall ended %.1f s ago (at least %.0f s apart)" % (now - max(ends), stall_gap_s())
        if getattr(ph, "_cam", None):
            return "a move is running on the glass"
        if air and self._on_air(ph, busy):
            return "she is on the air"
        down = tool is not None and (tool.film is not None or tool.want or tool.land is not None)
        g = ph.seq.graph
        if seq_in[0] == FROM_WORK or self._role_of(g, seq_in[0], g.start(ph.key))[0] == FROM_WORK:
            if tool is None or tool.film is None or tool.land is not None or ph.key != tool.film:
                return "a work warning plays only while she is down at her work"
            return ""
        if down:
            return "she is heads down at her work"
        if g.role(ph.key) != "loop":
            return "%s is not a loop (a flourish or a slide plays to its end)" % (ph.key or "nothing")
        plate = plate_for(g, g.start(ph.key), anchors, None)
        if not plate:
            return "no plate on %s" % g.start(ph.key)
        if ph.key != plate and not (any_listen_on() and ph.key in listen_pool_keys(g, g.start(ph.key))):
            return "she is on %s, not on her plate %s" % (ph.key, plate)
        return ""

    def _start(self, ph, picks, now, anchors) -> dict:
        seq = ph.seq
        g = seq.graph
        plate = plate_for(g, g.start(ph.key), anchors, None) or ph.key
        first = picks[0]["key"]
        rec = seq.insert(first, now, ttl=0, front=True, by="spoken")
        if not rec.get("taken"):
            return self._no("refused: %s" % rec.get("why"))
        self._seq = seq
        for p in picks:
            _wait_pass(seq, p["key"], True)
        cued = seq.take_cue(now)
        if cued != first:
            _drop_rows(seq, [rec.get("id")])
            for p in picks:
                _wait_pass(seq, p["key"], False)
            return self._no("not taken now (%s)" % (cued or seq.reason))
        ph._arm_cam(first, kind="fade")
        cam = getattr(ph, "_cam", None) or {}
        t = float(cam.get("t0", now)) + float(cam.get("dur", STALL_FADE_S))
        rows = []
        for i, p in enumerate(picks[1:]):
            r2 = seq.insert(p["key"], now, ttl=0, at=i, by="spoken")
            if r2.get("taken"):
                rows.append(r2.get("id"))
        back = seq.insert(plate, now, ttl=0, at=len(picks) - 1, by="spoken")
        if back.get("taken"):
            rows.append(back.get("id"))
        items = []
        for p in picks:
            items.append(dict(p, starts_at=round(t, 3)))
            t += p["frames"] / FPS
        self.items, self.rows, self.plate, self.lands_at, self.via_tool = items, rows, plate, t, None
        out = {"ok": True, "played": first, "items": [dict(i) for i in items], "lands_at": round(t, 3),
               "why": "%s from the plate, then %s frame 0" % ("+".join(p["key"] for p in picks), plate)}
        if stall_land_on() and any(p["role"] == ROLE_STALL for p in picks):
            out["land"] = True
        return out

    def _start_from_work(self, ph, picks, now, tool, anchors) -> dict:
        key = picks[0]["key"]
        land = tool.up_by(ph, key, "work warning", anchors)
        if land is None:
            return self._no("she could not come up by %s now" % key)
        if land.get("via") != key:
            return self._no("%s was not taken; she comes up by the plain fade (lands %.2f)" % (key, float(land["at"])))
        _wait_pass(ph.seq, key, True)
        self._seq = ph.seq
        cam = getattr(ph, "_cam", None) or {}
        t = float(cam.get("t0", now)) + float(cam.get("dur", STALL_FADE_S))
        self.items = [dict(picks[0], starts_at=round(t, 3))]
        self.rows, self.plate, self.lands_at, self.via_tool = [], land["key"], float(land["at"]), tool
        return {"ok": True, "played": key, "items": [dict(i) for i in self.items], "lands_at": round(self.lands_at, 3),
                "why": "%s from her work, then %s frame 0 (she is up, listening)" % (key, self.plate)}

    def _abandon_for_land(self, ph) -> None:
        """(LAND) a land during the stall part of a sequence: the rest of it is not played; the Stall lands her."""
        with self.lock:
            if self._seq is not None:
                _drop_rows(self._seq, self.rows)
                for i in self.items:
                    _wait_pass(self._seq, i["key"], False)
            if any(i["role"] == ROLE_STALL for i in self.items):
                self.last_end_at = self.clock()
            self.items, self.rows, self.lands_at, self.via_tool = [], [], None, None
            self.last = "spoken: left for a land"
            self.note("stall", self.last)

    def _fade_plate(self, ph, now) -> bool:
        seq = ph.seq
        rec = seq.insert(self.plate, now, ttl=0, front=True, by="spoken")
        cued = seq.take_cue(now) if rec.get("taken") else None
        if cued != self.plate:
            if rec.get("taken"):
                _drop_rows(seq, [rec.get("id")])
            return False
        ph._arm_cam(self.plate, kind="fade")
        c = getattr(ph, "_cam", None) or {}
        self.lands_at = float(c.get("t0", now)) + float(c.get("dur", STALL_FADE_S))
        return True

    def _on_air(self, ph, busy: bool) -> bool:
        try:
            return bool(busy or ph.mouth.painting())
        except Exception:  # noqa: BLE001
            return True

    def _done(self, why: str) -> None:
        if self._seq is not None:
            _drop_rows(self._seq, self.rows)
            for i in self.items:
                _wait_pass(self._seq, i["key"], False)
        if any(i["role"] == ROLE_STALL for i in self.items):
            self.last_end_at = self.clock()
        self.items, self.rows, self.lands_at, self.via_tool = [], [], None, None
        self.last = why
        self.note("stall", why)

    def _no(self, why: str) -> dict:
        self.last = "no spoken sequence: %s" % why
        self.note("stall", self.last)
        return {"ok": True, "played": None, "items": [], "lands_at": None, "why": why}

    def _no_plan(self, why: str) -> dict:
        self.last = "no spoken sequence planned: %s" % why
        self.note("stall", self.last)
        return {"ok": True, "picks": [], "items": [], "fps": FPS, "lands_in_s": None, "why": why}


STATE = ToolWork()
STALL = Stall()
SPOKEN = Spoken(stall=STALL)
STALL.other = SPOKEN
