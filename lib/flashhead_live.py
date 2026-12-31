"""FlashHead pictures on the Wall: the conductor's side of the drawing service (2026-11-24, slice 1, DARK).

WHAT THIS IS. SoulX-FlashHead draws her head area from the sound of her voice. The drawing runs in its own process
(scripts/flashhead-service.py, in FlashHead's own environment, on the card); this module runs INSIDE the conductor
and never loads a model or torch. It does three things:

  feed(rows, sr)          the voice's timed sound rows ([[pts0, base64 s16le], ...], straight off /v1/mouth, the same
                          rows the Wav2Lip slot was given) are queued and sent to the service on loopback by a helper
                          thread, so the paint loop never waits on the network;
  (helper thread)         the service's finished pictures come back with their place in the line (picture k of the
                          line is shown at t0 + k / fps, t0 = the line's first sound) and are kept in a small buffer;
  paint(frame, mouth, now)  the picture for `now` is pasted into the head-area box with a soft edge and (out, "") is
                          returned; when there is no picture for that moment the frame comes back unchanged with a
                          plain reason (service not answering, picture late, head box unknown), and the conductor's
                          stored-tile strip paints instead. A miss is counted and never raises.

THE SAME CONTRACT AS lib/w2l.Live, so the conductor's existing slot (HOUSE_W2L) holds it: the fields the conductor
reads (ok, err, provider, sess.load_s, ms, misses, gens, holds, fps) are all here. `fps` is accepted and ignored:
pictures are picked by time, at the service's own rate (25 a second).

THE HEAD-AREA BOX comes from the library, never from a number typed here: <library>/flashhead.json
    {"head_box": [x, y, w, h], "frame_wh": [W, H], "still": "anchor.png"}
`head_box` is in the pixels of a `frame_wh` picture and is scaled to the frame being painted. With no file, the box the
service reports (it reads the same file to cut its still) is used; with neither, every frame is a miss with the reason
"head box unknown".

Switch: HOUSE_W2L=flashhead (conductor). Address: HOUSE_FLASHHEAD_URL (default http://127.0.0.1:8392).
Kill: HOUSE_W2L=off (the default), or POST /v1/mouth-tune {"w2l": "off"}. Checkpoint:
docs/checkpoints/flashhead-wall-mode-20261124/README.md.
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

import pose_outline as _po


def _default_url() -> str:
    """the drawing service's address from the one port table (lib/crissa_ports "flashhead"), so an install that moves its ports moves this too"""
    try:
        import crissa_ports as _zp
        return _zp.url("flashhead")
    except Exception:  # noqa: BLE001 - a pack always carries the port table; this only guards a broken import
        return ""


DEFAULT_URL = _default_url()
BOX_FILE = "flashhead.json"
# The soft edge, as a share of the box's width. 0.088 is the 11-23 trial's paste (44 px of feather on a 500 px head
# cut, scripts/wall_paste.py there), the one that was looked at on film; tunable without a code change.
FEATHER = float(os.environ.get("HOUSE_FLASHHEAD_FEATHER", "0.088") or 0.088)
POLL_S = float(os.environ.get("HOUSE_FLASHHEAD_POLL_S", "0.04") or 0.04)
# A sound row further than this past the line's end (or before its start) begins a NEW line: the mailbox swaps one
# line's rows for the next without an empty read in between, so a gap is the only sign the conductor gets.
LINE_GAP_S = float(os.environ.get("HOUSE_FLASHHEAD_LINE_GAP_S", "2.0") or 2.0)
STALE_ROW_S = float(os.environ.get("HOUSE_FLASHHEAD_STALE_ROW_S", "2.0") or 2.0)
KEEP_S = 3.0          # pictures more than this far behind the clock are dropped
RETRY_S = 1.0         # a service that did not answer is asked again after this long
HEALTH_EVERY_S = 5.0  # how often the helper asks the service for its box and readiness
# NEVER A FLASH (the owner 2026-11-24: "for the illusion of concious avatar we cannot allow even one of these mouths to
# flash"): a line is all drawn head, or all tiles, or drawn head then ONE let-go; never back and forth.
#   HOLD: inside a line, once the drawn head has painted a frame, a frame with no picture (late, the service silent, her head
#         moving, the face lost, her mouth outside the box) repeats the last painted picture, for at most this long in a row;
#   LET GO: past that, the line is handed to today's paint (tiles / her film) for the rest of it, once, and never taken back;
#   TAKEOVER: the drawn head may start a line only this soon after its first sound; later, the whole line stays on the tiles.
HOLD_CAP_S = float(os.environ.get("HOUSE_FLASHHEAD_HOLD_MS", "320") or 320) / 1000.0
TAKEOVER_S = float(os.environ.get("HOUSE_FLASHHEAD_TAKEOVER_MS", "240") or 240) / 1000.0


# THE PAINTED-PICTURE LOG (G4, dd 11-25, DARK): with HOUSE_FLASHHEAD_K_LOG=1 the slot records, per frame of the line in
# hand, which drawn picture k it painted (a hold records the held k again), and state() reports what was painted, what was
# never painted between the first and the last, and how many frames repeated a picture: "never shown" is then counted by
# the painter itself, not guessed from a proof's capture (which samples at about the drawing's own rate). Off = today.
K_LOG_CAP = 4000      # frames kept per line (about 80 s at 48 a second); older ones dropped


def line_by_name_on() -> bool:
    """(opus 11-27, the 1.0.20 gate's cause C: in both runs every piece starting < LINE_GAP_S after the one before was let
    go) HOUSE_FLASHHEAD_LINE_BY_NAME=1: a row that names its drawing-service line (house-speak's prepared line, carried on
    /v1/mouth) opens THAT line under its own name, and a row of the line in hand never closes it by the gap; rows with no
    name follow today's rules. Off = today."""
    return os.environ.get("HOUSE_FLASHHEAD_LINE_BY_NAME", "0") == "1"


def takeover_after_fetch_on() -> bool:
    """(opus 11-27, the 1.0.21 gate's wake case: 0 % drawn) every line opens in this slot about 0.15 s AFTER its first sound
    (its rows reach the player then), so its pictures can only be fetched after that; the takeover window ran from the
    painter's first ask, and a first fetch that took 0.25 s (28 pictures decoded while the conductor was busy) left the line
    to the tiles with its pictures in hand. HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH=1: the window starts at the first ask made
    after the slot's first answer for this line (no later than TAKEOVER_FETCH_S after the line's first sound, so a silent
    service still leaves it). Nothing is painted without its picture either way. Off = today."""
    return os.environ.get("HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH", "0") == "1"


TAKEOVER_FETCH_S = float(os.environ.get("HOUSE_FLASHHEAD_TAKEOVER_FETCH_MS", "600") or 600) / 1000.0


def gap_from_sound_on() -> bool:
    """(opus 11-27, case 8: a 663-character piece glued to the line before it) with HOUSE_FLASHHEAD_GAP_FROM_SOUND=1 a new line
    starts when a row comes LINE_GAP_S past the line's SOUND (its own rows, and with join on the joined sound the service
    says it reaches), never past its tail pictures (B2 loop_end): the next piece of her reply, prepared by house-speak as
    its own line at the service, was glued to the old line's name inside the 2.24 s tail, the service refused those rows
    as stale, and the slot let the whole piece go. Off = today (the tail counts)."""
    return os.environ.get("HOUSE_FLASHHEAD_GAP_FROM_SOUND", "0") == "1"


def refused_not_down_on() -> bool:
    """(opus 11-27, case 8 with prespeak: three long pieces on tiles, their house-speak told "not answering") with
    HOUSE_FLASHHEAD_REFUSED_NOT_DOWN=1 a 400 on /line/feed (the service ANSWERED and refused this line: busy, stale) leaves
    THAT line to the tiles once and its rows are not sent again; the service stays up. Off = today: any error marks the
    service down, the refused rows are re-sent every RETRY_S and refused again, so one refused line kept the drawn head
    "not answering" for its whole length and every piece house-speak started meanwhile skipped the drawing."""
    return os.environ.get("HOUSE_FLASHHEAD_REFUSED_NOT_DOWN", "0") == "1"


def join_on() -> bool:
    """(b) A REPLY IS ONE DRAWING (2026-11-25, G2): with HOUSE_FLASHHEAD_JOIN=1 the line's end is also what the service says its
    sound reaches (/pictures sound_until): the rest of her reply, joined there by house-speak before its own sound rows exist,
    keeps the line (and the drawn head) through the pause between her clauses. Off = the line ends at its own rows, as today."""
    return os.environ.get("HOUSE_FLASHHEAD_JOIN", "0") == "1"


def loop_on() -> bool:
    """(B1-B3, 2026-11-25) HOUSE_FLASHHEAD_LOOP_ANCHORS=1: the line starts on the loop frame on the glass and ends on the one
    there at its last picture; the slot paints the drawn head to the line's last TAIL picture (the service's line_end_at) and
    DISSOLVES in over DISSOLVE_S at its first picture and out over DISSOLVE_S before its end. Off = today."""
    return os.environ.get("HOUSE_FLASHHEAD_LOOP_ANCHORS", "0") == "1"


DISSOLVE_S = float(os.environ.get("HOUSE_FLASHHEAD_DISSOLVE_MS", "320") or 320) / 1000.0


def stop_dissolve_s() -> float:
    """(BUILD 25 A4, 2026-12-04) HOUSE_FLASHHEAD_STOP_DISSOLVE_S: on a stop / barge her sound stops at once, but the drawn square's
    last picture dissolves out over this many seconds (0.2-0.3) over the loop frame underneath, not in one frame. Unset / 0 /
    junk = today's one-frame drop. Read per call so a drop-in needs no code."""
    try:
        return max(0.0, min(1.0, float(os.environ.get("HOUSE_FLASHHEAD_STOP_DISSOLVE_S", "0") or 0)))
    except ValueError:
        return 0.0


def announce_on() -> bool:
    """(e4 2026-11-28, contract rows 6-9: "a line exists when it is ANNOUNCED, not when its sound happens to arrive")
    HOUSE_FLASHHEAD_ANNOUNCE=1: house-speak announces each piece by name and t0 (the player's POST /v1/flashhead/announce);
    the slot opens it from the announcement, its rows only add sound, and no row rule or empty sheet closes it before its own
    end. Unannounced lines: today's rules, byte for byte. Dark: today = 0."""
    return os.environ.get("HOUSE_FLASHHEAD_ANNOUNCE", "0") == "1"


def open_tick_on() -> bool:
    """(b26 2026-12-05, E5: arm-v2-drop, the load dropped mid-reply) HOUSE_FLASHHEAD_OPEN_TICK=1 (with HOUSE_FLASHHEAD_ANNOUNCE=1):
    a pending announced line is opened by Live.tick(), which the player calls on EVERY frame and every poll of the mouth, not
    only from feed() (non-empty sound rows) and paint() (a paintable frame of a line in hand). In the arm the piece announced
    for t0 328.021 opened at 332.004: the glass was on a flourish whose frames never reach the slot, and the line in hand had
    ended, so in_line() was False and nothing ticked. Dark: today = 0."""
    return os.environ.get("HOUSE_FLASHHEAD_OPEN_TICK", "0") == "1"


def late_join_on() -> bool:
    """(b26 2026-12-05, E5) HOUSE_FLASHHEAD_LATE_JOIN=1 (with HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH=1): a line that OPENS late is
    not judged by 'this frame is at X s' before its first fetch has come back. The wait for that first fetch (TAKEOVER_FETCH_S)
    counts from the moment the line opened when that is later than its t0, so the pictures the service already drew are fetched
    and the line joins at its own current time; a line with nothing to show, or a silent service, is left as before. Dark: today = 0."""
    return os.environ.get("HOUSE_FLASHHEAD_LATE_JOIN", "0") == "1"


def empty_sheet_keeps_on() -> bool:
    """(e4 2026-11-28, JOB 1) HOUSE_FLASHHEAD_EMPTY_SHEET_KEEPS=1: an empty read of the sheet never closes a line whose own
    sound end is still ahead of now (a line whose sound has ended still closes on it, as before). Dark: today = 0."""
    return os.environ.get("HOUSE_FLASHHEAD_EMPTY_SHEET_KEEPS", "0") == "1"


def tail_shown_on() -> bool:
    """(fault nn, 12-05, crissa-28 for foreman 95; share RESULT-20261205-nn-drawn-line-tail-cut.md) HOUSE_FLASHHEAD_TAIL_SHOWN=1:
    with loop anchors on and the service's tail end known (line_end_at), a line is KEPT through its drawn tail - the quiet
    pictures after her sound where her mouth closes and her face settles onto the loop frame (B1-B3) - and dissolves out over
    DISSOLVE_S before it, instead of being closed by the first empty sheet at her sound's end (49 of 51 lines on his Wall 12-05).
    The tail is NOT her speaking: in_line() reads False in it, in_tail() True. The next line's start (announced at its own t0, or
    a row of another line), his speech (the ear's VAD, ear_round) and a stop (tail_cut) end it at once; a mailbox cut as before.
    Dark: today = 0 (a line ends at its sound, e4's JOB 1 keep unchanged)."""
    return os.environ.get("HOUSE_FLASHHEAD_TAIL_SHOWN", "0") == "1"


TAIL_EAR_GRACE_S = float(os.environ.get("HOUSE_FLASHHEAD_TAIL_EAR_GRACE_S", "0.4") or 0.4)   # her own last sound may reach the ear
TAIL_EAR_POLL_S = 0.1


def _tail_ear_url() -> str:
    """The ear's /health (its VAD's in_utterance / user_speaking), from the one port table; HOUSE_FLASHHEAD_TAIL_EAR_URL wins."""
    u = os.environ.get("HOUSE_FLASHHEAD_TAIL_EAR_URL")
    if u:
        return u
    try:
        import crissa_ports as _zp  # noqa: PLC0415
        return _zp.url("stt").rstrip("/") + "/health"
    except Exception:  # noqa: BLE001 - no table: no ear watch (the next line and a stop still cut a tail)
        return ""


def ear_hears_him(health) -> bool:
    """The ear's /health answer says a person is speaking now (its VAD), the same fields the bridge reads."""
    e = health.get("ear") if isinstance(health, dict) else None
    return bool(isinstance(e, dict) and (e.get("in_utterance") or e.get("user_speaking") is True))


def pose_seam_on(env=None) -> bool:
    """(12-15, his: 'rest mask over lips at first then revert to correct'; the foreman's film of a reading from the pose) POSE FILMS ONLY. The film's face in the
    pose has the eyes down and a closed mouth, so the paste's cross-fade (DISSOLVE_S) shows a double face at a piece's start and the film's face between two
    pieces. With this on: a pose loop's first picture is CUT IN at full strength, may go up POSE_PREROLL_S before the line's t0, and a line's end is held while
    the next piece is announced (POSE_SEAM_HOLD_S). The desk keeps every dissolve. CRISSA_FLASHHEAD_POSE_SEAM, default 1; 0 = today."""
    return str((os.environ if env is None else env).get("CRISSA_FLASHHEAD_POSE_SEAM", "1")).strip().lower() not in ("0", "off", "false", "no", "")


def _seam_dial(name: str, default: float, env=None) -> float:
    try:
        return max(0.0, min(10.0, float((os.environ if env is None else env).get(name, default))))
    except (TypeError, ValueError):
        return float(default)


def pose_preroll_s(env=None) -> float:
    return _seam_dial("CRISSA_FLASHHEAD_POSE_PREROLL_S", 0.25, env)


def pose_seam_hold_s(env=None) -> float:
    return _seam_dial("CRISSA_FLASHHEAD_POSE_SEAM_HOLD_S", 3.0, env)


def due_hold_on(env=None) -> bool:
    """(b30 DUE HOLD; his 12-16 13:02 'she just fell to tiles': r42502-7-p4's second chunk was done at the service 0.03 s after
    the late picture's hold (HOLD_CAP_S, 0.32 s) ran out, and the whole piece went to the tiles for 15 s) when the service says
    the line's next chunk is due (/pictures next_due_at) within DUE_HOLD_S of the hold's end, the last picture is held until it
    arrives (+ DUE_FETCH_S for the fetch), never more than DUE_HOLD_MAX_S past the hold's own cap. CRISSA_FLASHHEAD_DUE_HOLD,
    default 1; 0 = today."""
    return str((os.environ if env is None else env).get("CRISSA_FLASHHEAD_DUE_HOLD", "1")).strip().lower() not in (
        "0", "off", "false", "no", "")


def _due_dial(name: str, default: float, env=None) -> float:
    try:
        return max(0.0, float((os.environ if env is None else env).get(name, default)))
    except (TypeError, ValueError):
        return default


def due_hold_s(env=None) -> float:
    return _due_dial("CRISSA_FLASHHEAD_DUE_HOLD_S", 0.2, env)


def due_fetch_s(env=None) -> float:
    return _due_dial("CRISSA_FLASHHEAD_DUE_FETCH_S", 0.15, env)


def due_hold_max_s(env=None) -> float:
    return _due_dial("CRISSA_FLASHHEAD_DUE_HOLD_MAX_S", 0.5, env)


def pose_hold_s(env=None) -> float:
    """(12-14, the closed mouth in the pose) HOUSE_FLASHHEAD_POSE_HOLD_MS (default 800; 0 = off): on a POSE film a late picture is held this long before the
    line is let go (the desk's cap is HOLD_CAP_S, 0.32 s: the pose has no tiles to fall to, a let-go there is a closed mouth under her voice)."""
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get("HOUSE_FLASHHEAD_POSE_HOLD_MS", "800") or 0)) / 1000.0
    except (TypeError, ValueError):
        return 0.8


def under_sound_hold_s(env=None) -> float:
    """(12-18, his 'check that sequence none of it is frozen mouth') CRISSA_FLASHHEAD_UNDER_SOUND_HOLD_S, default 0.8 (the pose's own late-picture bridge since
    12-14; the desk keeps its 0.32): the longest a drawn picture is HELD on air while her sound plays. Before, an announced next piece stretched the pose's
    hold under her voice to POSE_SEAM_HOLD_S (3 s): a frozen mouth. Holds after a line's last sound (the join between pieces) are not touched. 0 = off."""
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get("CRISSA_FLASHHEAD_UNDER_SOUND_HOLD_S", 0.8)))
    except (TypeError, ValueError):
        return 0.8


def _under_sound_cap(cap: float, env=None) -> float:
    us = under_sound_hold_s(env)
    return min(float(cap), max(us, HOLD_CAP_S)) if us > 0.0 else float(cap)


SILENT_GUESS = "silent-guess"          # lib/mouth_playlist.SILENT_GUESS: a class filled from a silent film's own frames (a closed mouth), not a speaking tile


def speaking_tiles(pl) -> bool | None:
    """(12-18) Does this clip's playlist carry at least one SPEAKING tile? False = every class but rest is a silent guess (the three hug-knees loops: 20 of 21
    classes 'silent-guess', closed lips cut from the loop's own film); None = unknown (no playlist / no 'how'): the caller keeps today's paint."""
    how = pl.get("how") if isinstance(pl, dict) else None
    if not isinstance(how, dict) or not how:
        return None
    for k, v in how.items():
        if str(k).split("/")[-1] == "rest":
            continue
        if str(v) != SILENT_GUESS:
            return True
    return False


def film_not_silent_tiles_on(env=None) -> bool:
    """(12-18, his 'tiles are cpu and so if they are not available you play loops. never that tile or whatever it was') CRISSA_FLASHHEAD_FILM_NOT_SILENT_TILES,
    default 1: where the drawn head does not paint a frame of a film with no speaking tiles (speaking_tiles False), the player shows her film, never the stored
    silent tile. 0 = today (the silent tile is pasted)."""
    return str((os.environ if env is None else env).get("CRISSA_FLASHHEAD_FILM_NOT_SILENT_TILES", "1")).strip().lower() not in (
        "0", "off", "false", "no", "")


def prefetch_on(env: dict | None = None) -> bool:
    """(b30, his 12-16 'pesky first sentence jump') CRISSA_FLASHHEAD_PREFETCH, default 1: the voice says a piece is COMING
    (announce state 'coming', before its pad) and the slot fetches that piece's first pictures while the line in hand is still
    in its tail, so they are in hand when the piece opens. Cause: the long part of a reading opened only at its own t0 (the
    piece before held to then) and its first pictures came 0.21 s after her voice. 0 = today (fetched only once it opens)."""
    return str((os.environ if env is None else env).get("CRISSA_FLASHHEAD_PREFETCH", "1")).strip().lower() not in (
        "0", "off", "false", "no", "")


COMING_KEEP_S = 20.0             # a coming piece that never opens is let go after this long


def prefetch_n() -> int:
    """CRISSA_FLASHHEAD_PREFETCH_N (default 56 = two chunks): the most pictures of a coming piece decoded ahead; the rest
    come by the slot's normal fetch once it opens."""
    try:
        return max(1, int(float(os.environ.get("CRISSA_FLASHHEAD_PREFETCH_N", "56") or 56)))
    except (TypeError, ValueError):
        return 56


def early_publish_n() -> int:
    """(12-14) HOUSE_FLASHHEAD_EARLY_PUBLISH (default 28 = one chunk of pictures; 0 = off, as before): the pictures of a fetch that comes with many (a piece drawn
    ahead) are published to the painter after this many are decoded, not after all of them. No effect on a fetch with fewer."""
    try:
        return max(0, int(float(os.environ.get("HOUSE_FLASHHEAD_EARLY_PUBLISH", "28") or 0)))
    except (TypeError, ValueError):
        return 28


def dead_line_on() -> bool:
    """(builder S for foreman ff, 2026-11-29, R2 of share DESIGN-20261129-wait-bridge-for-build-23.md) HOUSE_FLASHHEAD_DEAD_LINE=1:
    when the slot lets a line go (a hold past HOLD_CAP_S, or the service refused its sound) it tells the service, POST
    /line/let_go {"line"}, so no card goes to a line nobody paints (pre-check B: 15 s of card for piece 3 after its let-go,
    while piece 4 waited and fell to tiles). Never a cancel: a cancel drops the queued piece too. Dark: today = 0."""
    return os.environ.get("HOUSE_FLASHHEAD_DEAD_LINE", "0") == "1"


def left_let_go_on() -> bool:
    """(b26 2026-12-05, fault B of his load test 17:23-17:27) HOUSE_FLASHHEAD_LEFT_LET_GO=1 (with HOUSE_FLASHHEAD_DEAD_LINE=1):
    A LINE LEFT TO THE TILES IS NOT DRAWN. A line whose first asks find no picture for TAKEOVER_S is left to the tiles for
    good ('left', never back and forth), but the service was not told, so it drew that line unseen to its end (his 17:25:04
    line 1796509504.074: left at 0.44 s, about 52 s of card) while the piece queued beside it (p7) waited, started 20.6 s
    late with 4 chunks in hand and fell to tiles at 16 s. With this switch a 'left' line is let go at the service as a
    let-go line is (R2, POST /line/let_go): nothing more is drawn for it and the card draws the NEXT piece. Dark: today = 0."""
    return dead_line_on() and os.environ.get("HOUSE_FLASHHEAD_LEFT_LET_GO", "0") == "1"


def short_keep_on() -> bool:
    """(12-14, his callout case: a 6-letter 'On it.' while the brain was on the card) HOUSE_FLASHHEAD_SHORT_LINE_KEEP=1: A LINE WHOSE SOUND FITS THE PICTURES
    ALREADY DRAWN neither waits for nor is let go for its quiet tail. The pictures after the sound's end (the mouth closing) are the slow ones: with the brain
    on the card one chunk takes 1.9 s for 1.12 s of film and the tail chunk cannot come in time, the line was let go at 1.44 s and the rest of it was painted
    by the tile route. With this switch the last drawn picture stays to the line's end, then the film's own frame shows, and the service is told to draw no
    more of it (the card goes to the next piece). Dark: today = 0."""
    return os.environ.get("HOUSE_FLASHHEAD_SHORT_LINE_KEEP", "0") == "1"


# HER STORED LINES (builder S for foreman ff, 2026-11-29; share DESIGN-20261129-stored-lines.md). HOUSE_SPEAK_STORED_NOTICE=1
# in the player's env: a line announced as stored:<library>/<id> is drawn from its stored pictures on disk
# (<CRISSA_HOME>/flashhead/stored-lines/<library>/<id>/pics, made ahead by scripts/flashhead-stored-lines.py), with NO call to
# the drawing service (no feed, no pictures asked, no end, no cancel, no let-go), so the service goes on drawing the held
# piece. Dark: today = 0 (such a name is then an ordinary line).
STORED_PREFIX = "stored:"


def stored_on() -> bool:
    return (os.environ.get("HOUSE_SPEAK_STORED_NOTICE", "0") == "1"
            or os.environ.get("HOUSE_SPEAK_STORED_WAKE_ACK", "0") == "1")


def is_stored(name) -> bool:
    return bool(name) and str(name).startswith(STORED_PREFIX) and stored_on()


def stored_dir(name: str) -> Path | None:
    rest = str(name)[len(STORED_PREFIX):]
    if rest.count("/") != 1 or ".." in rest:
        return None
    home = os.environ.get("CRISSA_HOME")
    if home:
        base = Path(home).expanduser()
    else:
        try:
            import crissa_home  # noqa: PLC0415
            base = Path(crissa_home.HOME)
        except Exception:  # noqa: BLE001
            base = Path.home() / ".crissa"
    return base / "flashhead" / "stored-lines" / rest


def load_stored(name: str) -> dict | None:
    """{"pics": {k: image}, "fps", "n", "sound_s"} from a stored line's folder, or None (missing or unreadable)."""
    d = stored_dir(name)
    if d is None:
        return None
    try:
        man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        pics = {}
        for p in sorted((d / "pics").glob("*.jpg")):
            img = cv2.imdecode(np.frombuffer(p.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                pics[int(p.stem)] = img
    except (OSError, ValueError):
        return None
    if not pics:
        return None
    return {"pics": pics, "fps": float(man.get("fps") or 25.0), "n": len(pics), "sound_s": float(man.get("sound_s") or 0.0),
            "mtime": (d / "manifest.json").stat().st_mtime}


def paste_cache_on() -> bool:
    """(b26-tiles-ghost-20261205, 95's ruling c(4); SPLIT IN TWO in build 31, 2026-12-24) HOUSE_FLASHHEAD_PASTE_CACHE: paste_head's
    soft-edge mask is made once per box size, edge and border and kept read-only (a GaussianBlur on every drawn frame before: the
    measured saving, 12-05, about 2.3 ms a pass). The same box gives the same mask, so every frame has the same bytes: proven frame
    for frame by tests/test_paste_cache_split_20261224.py (whole lines through paint(), the pose window, the top row, the outline,
    more boxes than the cache keeps, two threads), which is why it is ON as shipped. This switch is the MASK ALONE now; the feed half
    it also used to turn on is feed_skip_announced_on() below. Read per call. Kill: 0 (a blur on every drawn frame, as before)."""
    return os.environ.get("HOUSE_FLASHHEAD_PASTE_CACHE", "1").strip().lower() not in ("0", "false", "no", "off")   # the drawn head's soft-edge mask is made once per box, not blurred again on every frame (the same bytes); 0 = a blur on every drawn frame


def feed_skip_announced_on() -> bool:
    """(build 31, 2026-12-24: the feed half of the old HOUSE_FLASHHEAD_PASTE_CACHE, under its own switch)
    HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED=1: feed() does not walk the sheet's rows for an ANNOUNCED line (they were never marked seen,
    so each feed rebuilt and sorted the whole line's rows only to skip them all; measured 12-05 on a stub: 0.17 ms a pass at 400 rows).
    THE FAULT IT HAD (found 12-24): as one switch with the mask, the return also skipped the rule "another line's sound cuts the drawn
    tail" (HOUSE_FLASHHEAD_TAIL_SHOWN, shipped on after the shortcut was built): the old tail stayed and the new line's row was dropped.
    CURED HERE: the walk is skipped only while the line is NOT in its drawn tail (outside the tail the walk passes over every row,
    so skipping it changes nothing); in the tail it runs as before. The slot's state is the same after every step of scripted and random runs
    (the same test file). Dark all the same: its saving is small and was never measured apart from the mask. Read per call."""
    return os.environ.get("HOUSE_FLASHHEAD_FEED_SKIP_ANNOUNCED", "0") == "1"   # an announced line's sound rows are not walked again on every pass (walked as before while the line is in its drawn tail); dark: small saving, never measured alone


_MASKS: dict = {}          # paste_cache_on: (w, h, edge, solid) -> read-only mask
_MASKS_CAP = 64
_OUTLINES: dict = {}        # (12-15) pose outline masks, read-only


def k_log_on() -> bool:
    return os.environ.get("HOUSE_FLASHHEAD_K_LOG", "0") == "1"


def k_log_summary(rec: list) -> dict:
    """[(k, held), ...] -> {"frames", "pictures", "first", "last", "never_painted", "never_painted_ks", "repeated", "held"}."""
    ks = [k for k, _ in rec]
    if not ks:
        return {"frames": 0, "pictures": 0, "first": None, "last": None, "never_painted": 0, "never_painted_ks": [],
                "repeated": 0, "held": 0}
    seen = set(ks)
    miss = [k for k in range(min(ks), max(ks) + 1) if k not in seen]
    return {"frames": len(ks), "pictures": len(seen), "first": min(ks), "last": max(ks), "never_painted": len(miss),
            "never_painted_ks": miss[:40], "repeated": sum(1 for a, b in zip(ks, ks[1:]) if a == b),
            "held": sum(1 for _, h in rec if h)}


def _url() -> str:
    return (os.environ.get("HOUSE_FLASHHEAD_URL") or DEFAULT_URL).rstrip("/")


# ---- the head-area box ----------------------------------------------------------------------------------------------

def read_box_file(library) -> dict | None:
    """<library>/flashhead.json -> {"box": (x, y, w, h), "frame_wh": (W, H) or None, "still": str}; None when the
    library has no such file or it does not name a usable box."""
    if not library:
        return None
    try:
        d = json.loads((Path(library) / BOX_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rec = _box_record(d)
    if rec is not None and pose_set_on():
        ps = _pose_sets(d)
        if ps:
            rec["pose_sets"] = ps
    return rec


# THE POSE SET (build 29, dark: CRISSA_FLASHHEAD_POSE_SET=1; the service reads the same block, scripts/flashhead-service.py pose_sets_of).
# flashhead.json may name films filmed in another pose that have their OWN head square and fitted still:
#   "pose_sets": {"knees": {"films": [loops], "no_paste": [slides], "head_box": [x, y, w, h], "frame_wh": [W, H], "still": "x.png"}}
# Off (the default): nothing below is read or counted and every path is today's.
def pose_set_on() -> bool:
    return os.environ.get("CRISSA_FLASHHEAD_POSE_SET", "0").strip().lower() in ("1", "true", "yes", "on")


def _fkey(x) -> str:
    x = str(x or "").strip()
    return x[len("clip-"):] if x.startswith("clip-") else x


def _pose_sets(d) -> dict:
    out: dict = {}
    raw = d.get("pose_sets") if isinstance(d, dict) else None
    for name, r in (raw.items() if isinstance(raw, dict) else []):
        if not isinstance(r, dict):
            continue
        rec = _box_record({"head_box": r.get("head_box"), "frame_wh": r.get("frame_wh")})
        films = {_fkey(f) for f in r.get("films") or [] if str(f).strip()}
        if rec is None or not films:
            continue
        anchor = "pose" + re.sub(r"[^a-z0-9]", "", str(name).lower())
        if anchor == "pose":
            continue
        out[str(name)] = {"anchor": anchor, "films": films, "no_paste": {_fkey(f) for f in r.get("no_paste") or [] if str(f).strip()},
                          "rec": rec, "window": _pose_window_of(r), "way_up": _fkey(r.get("way_up")) if r.get("way_up") else ""}
    return out


# THE PASTE WINDOW OF A POSE SET (build 29, 12-14, his live words: "trim the circle overlapping knees"; switch CRISSA_FLASHHEAD_POSE_WINDOW, default 1, read
# only when the pose set is on). The drawn square reaches down over the knees and forearms; the set may say where the paste ENDS, per film, as DATA:
#   "paste_bottom": {"clip-v2-knees-loop-read": 422, ...}   the frame row (in the set's frame size) under which nothing of the drawn head is pasted
#   "paste_feather": 10                                      the soft edge of that bottom line, px (it ends AT paste_bottom; never wider than the default edge)
# Absent = today's paste (a library made before this still works). The top is the square's own: a square that touches the frame's top is solid there.
def pose_window_on() -> bool:
    return os.environ.get("CRISSA_FLASHHEAD_POSE_WINDOW", "1").strip().lower() not in ("0", "false", "no", "off")


def pose_outline_on() -> bool:
    """(12-15, his: 'the shape too wide around her crown') the pose block's paste_outline: the paste hugs her head + hair + bun. Off = the square's paste."""
    return os.environ.get("CRISSA_FLASHHEAD_POSE_OUTLINE", "1").strip().lower() not in ("0", "false", "no", "off")


def _pose_window_of(r) -> dict:
    out: dict = {}
    pb = r.get("paste_bottom") if isinstance(r, dict) else None
    for f, v in (pb.items() if isinstance(pb, dict) else []):
        try:
            if float(v) > 0:
                out[_fkey(f)] = int(round(float(v)))
        except (TypeError, ValueError):
            continue
    try:
        fe = int(round(float((r or {}).get("paste_feather") or 0)))
    except (TypeError, ValueError):
        fe = 0
    top: dict = {}                                    # (12-14) paste_top {film: row}: rows above it are her film (the bun stays hers), soft over paste_top_feather px
    pt = r.get("paste_top") if isinstance(r, dict) else None
    for f, v in (pt.items() if isinstance(pt, dict) else []):
        try:
            if float(v) > 0:
                top[_fkey(f)] = int(round(float(v)))
        except (TypeError, ValueError):
            continue
    try:
        tf = int(round(float((r or {}).get("paste_top_feather") or 20)))
    except (TypeError, ValueError):
        tf = 20
    outl: dict = {}                                   # (12-15) paste_outline {film: [[y, x0, x1], ...]}: the paste is her head's own outline
    po = r.get("paste_outline") if isinstance(r, dict) else None
    for f, v in (po.items() if isinstance(po, dict) else []):
        rows = _po.clean_outline(v)
        if rows:
            outl[_fkey(f)] = rows
    try:
        of = int(round(float((r or {}).get("paste_outline_feather") or _po.FEATHER)))
    except (TypeError, ValueError):
        of = _po.FEATHER
    if not out and not top and not outl:
        return {}
    res = {"bottom": out, "feather": max(0, fe), "top": top, "top_feather": max(1, tf)}
    if outl:
        res["outline"], res["outline_feather"] = outl, max(1, of)      # a block without the data has no such keys: today, byte for byte
    return res


def _box_record(d) -> dict | None:
    if not isinstance(d, dict):
        return None
    try:
        box = tuple(int(round(float(v))) for v in list(d.get("head_box") or d.get("box") or [])[:4])
    except (TypeError, ValueError):
        return None
    if len(box) != 4 or box[2] < 8 or box[3] < 8:
        return None
    fwh = d.get("frame_wh")
    try:
        fwh = (int(fwh[0]), int(fwh[1])) if fwh and len(fwh) == 2 and int(fwh[0]) > 0 and int(fwh[1]) > 0 else None
    except (TypeError, ValueError):
        fwh = None
    return {"box": box, "frame_wh": fwh, "still": str(d.get("still") or "")}


def box_for_frame(rec: dict | None, frame_wh: tuple[int, int]) -> tuple[tuple[int, int, int, int] | None, str]:
    """The record's box in THIS frame's pixels, or (None, reason). A box given at another picture size is scaled; a
    box with no size of its own must already fit this frame."""
    if not rec:
        return None, "head box unknown (no flashhead.json in the library and none from the drawing service)"
    W, H = int(frame_wh[0]), int(frame_wh[1])
    x, y, w, h = rec["box"]
    src = rec.get("frame_wh")
    if src and (src[0], src[1]) != (W, H):
        sx, sy = W / float(src[0]), H / float(src[1])
        x, y, w, h = (int(round(x * sx)), int(round(y * sy)), int(round(w * sx)), int(round(h * sy)))
    if x < 0 or y < 0 or w < 8 or h < 8 or x + w > W or y + h > H:
        return None, "head box is outside this frame (box %d,%d %dx%d on a %dx%d frame)" % (x, y, w, h, W, H)
    return (x, y, w, h), ""


def feather_mask(w: int, h: int, edge: int, solid: tuple[bool, bool, bool, bool] = (False, False, False, False)
                 ) -> np.ndarray:
    """h x w weights, 1 inside and falling to 0 at the box's edge over about `edge` px. `solid` = (top, bottom, left,
    right): a side that lies on the frame's own border stays solid to the edge (there is nothing beyond it to blend
    with, and a fade there would show her film's head through the drawn one)."""
    edge = max(1, int(edge))
    top, bottom, left, right = solid
    m = np.zeros((h, w), np.float32)
    y0, y1 = (0 if top else edge), (h if bottom else h - edge)
    x0, x1 = (0 if left else edge), (w if right else w - edge)
    if y1 <= y0 or x1 <= x0:
        return np.ones((h, w), np.float32)
    m[y0:y1, x0:x1] = 1.0
    m = cv2.GaussianBlur(m, (0, 0), edge / 2.2)
    # the blur pulls a solid side down too; put it back (a side on the frame's border has no seam to hide)
    if top:
        m[:edge, x0:x1] = np.maximum(m[:edge, x0:x1], 1.0)
    if bottom:
        m[h - edge:, x0:x1] = np.maximum(m[h - edge:, x0:x1], 1.0)
    if left:
        m[y0:y1, :edge] = np.maximum(m[y0:y1, :edge], 1.0)
    if right:
        m[y0:y1, w - edge:] = np.maximum(m[y0:y1, w - edge:], 1.0)
    return np.clip(m, 0.0, 1.0)


def paste_head(frame: np.ndarray, pic: np.ndarray, box: tuple[int, int, int, int],
               feather: float | None = None, strength: float = 1.0, window: tuple | None = None) -> np.ndarray:
    """A drawn head picture (any size, BGR) into `box` of a copy of `frame`, with a soft edge; `strength` < 1 blends it
    only partly over the frame (the dissolve). `window` = (end row in the frame, soft edge px) of a pose set: nothing is pasted from that
    row down, and the weights fall to 0 over the edge above it (the knees and arms under the head stay her film)."""
    x, y, w, h = box
    H, W = frame.shape[:2]
    if pic.shape[0] != h or pic.shape[1] != w:
        interp = cv2.INTER_AREA if pic.shape[0] > h else cv2.INTER_LANCZOS4
        pic = cv2.resize(pic, (w, h), interpolation=interp)
    f = FEATHER if feather is None else float(feather)
    edge, solid = max(1, int(round(f * w))), (y == 0, y + h >= H, x == 0, x + w >= W)
    if paste_cache_on():
        mk = (int(w), int(h), edge, solid)
        m = _MASKS.get(mk)
        if m is None:
            if len(_MASKS) >= _MASKS_CAP:
                _MASKS.clear()
            m = feather_mask(w, h, edge, solid=solid)[..., None]
            m.flags.writeable = False
            _MASKS[mk] = m
    else:
        m = feather_mask(w, h, edge, solid=solid)[..., None]
    if window is not None:
        rr = np.arange(h, dtype=np.float32)
        if window[0] is not None:
            end = int(window[0]) - y
            fe = max(1, min(int(window[1]) or edge, edge))
            if end < h:
                m = m * np.clip((float(end) - rr) / float(fe), 0.0, 1.0).astype(np.float32)[:, None, None]
        if len(window) > 2 and window[2]:                 # (12-14) a top row: nothing above it is pasted (the bun and the crown stay the film's)
            t0 = int(window[2]) - y
            te = max(1, int(window[3]) if len(window) > 3 and window[3] else 20)
            if t0 > 0:
                m = m * np.clip((rr - float(t0)) / float(te), 0.0, 1.0).astype(np.float32)[:, None, None]
        if len(window) > 4 and window[4]:                 # (12-15) the head's own outline: the wall beside her crown is outside the paste
            ol, ofe, osc = window[4]
            ok = (id(ol), len(ol), ol[0], ol[-1], int(w), int(h), int(x), int(y), int(ofe), round(float(osc), 4))
            om = _OUTLINES.get(ok)
            if om is None:
                if len(_OUTLINES) >= _MASKS_CAP:
                    _OUTLINES.clear()
                om = _po.outline_mask(ol, (x, y, w, h), ofe, osc)[..., None]
                om.flags.writeable = False
                _OUTLINES[ok] = om
            m = m * om
    if strength < 1.0:
        m = m * max(0.0, float(strength))
    out = frame.copy()
    under = out[y:y + h, x:x + w].astype(np.float32)
    out[y:y + h, x:x + w] = np.clip(pic.astype(np.float32) * m + under * (1.0 - m), 0, 255).astype(np.uint8)
    return out


# ---- the wire to the service -----------------------------------------------------------------------------------------

class HttpTransport:
    """JSON over loopback HTTP. Tests hand Live a fake with the same two methods."""

    def __init__(self, url: str | None = None, timeout: float = 0.5) -> None:
        self.url = (url or _url()).rstrip("/")
        self.timeout = timeout

    def post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read() or b"{}")

    def get(self, path: str) -> dict:
        with urllib.request.urlopen(self.url + path, timeout=self.timeout) as r:
            return json.loads(r.read() or b"{}")


def _samples(blob: str) -> int:
    """How many s16 samples a base64 row carries, without decoding it."""
    n = len(blob) * 3 // 4 - (2 if blob.endswith("==") else 1 if blob.endswith("=") else 0)
    return max(0, n // 2)


class Live:
    """The conductor's slot for FlashHead's pictures. See the module text."""

    is_flashhead = True

    def __init__(self, device: str = "flashhead", fps: float | None = None, library=None, url: str | None = None,
                 transport=None, start: bool = True, clock=time.time) -> None:
        t0 = time.perf_counter()
        self.device = device
        self.url = (url or _url()).rstrip("/")
        self.provider = "flashhead service at %s (CUDA, its own process)" % self.url
        self.ok = True                # the slot is usable; a service that is down is a per-frame miss, not a dead slot
        self.err = ""
        self.fps = float(fps or 0.0)  # read and written by the conductor's grid; pictures are picked by time instead
        self.ms = 0.0
        self.pasted_box = None        # the head box the last paint() pasted into, None when it pasted nothing (11-30)
        self.misses = 0
        self.gens = 0                 # frames painted from a drawn picture
        self.holds = 0                # frames that repeated the last painted picture (see HOLD_CAP_S)
        self.held_why: dict = {}
        self.short_kept = 0           # (12-14) frames of a short line's tail held on its last drawn picture (HOUSE_FLASHHEAD_SHORT_LINE_KEEP)
        self._short_told = None
        self.let_go = 0               # lines handed to today's paint after a hold ran past its cap
        self.let_go_why: dict = {}
        self.lines_drawn = 0          # lines the drawn head took over
        self.lines_left = 0           # lines left wholly to the tiles (the drawn head was not there in time)
        self.left_why: dict = {}
        self.frames_after = 0         # frames of let-go or left lines (today's paint), counted, not misses
        self._ln = "waiting"          # this line: waiting | drawn | let_go | left
        self.first_missing_k = None   # the first picture of this line that was missing while later ones were held
        self._k_log: list = []        # HOUSE_FLASHHEAD_K_LOG: (k painted, held?) per frame of this line
        self._k_seen = None           # the k _look found for this frame
        self._last_k = None
        self._last_pic = None
        self._hold_since = None
        self.why: dict = {}           # miss reasons, counted by their words before any "("
        self._clock = clock
        self.loop_clock_fn = None      # (C) the player's loop clock ({"frame", "at", "fps", "frames"}), set by the conductor
        self._clock_sent: set = set()
        self._tx = transport if transport is not None else HttpTransport(self.url)
        self._lib_box = read_box_file(library)
        self._svc_box: dict | None = None
        # (pose set, dark) the film on the glass, a callable set by the player; the counters and each line's square kind. All idle when off.
        self.film_fn = None
        self.pose = {"slide_refused": 0, "cross_refused_desk_on_pose": 0, "cross_refused_pose_on_desk": 0, "pose_lines": 0}
        self._kinds: dict = {}
        self._carry, self._carry_at = None, 0.0
        self._lock = threading.Lock()
        # the line in flight
        self._line: str | None = None
        self._t0 = 0.0
        self._end = 0.0               # where the line's sound reaches so far (wall time)
        self._svc_end = 0.0           # (b) where the service says it reaches (a joined rest included); 0 = not said
        self._svc_line_end = 0.0      # (B2) where the service says the line's last tail picture ends; 0 = not said
        self._first_paint = None      # (B1) when this line's first drawn picture was painted (the dissolve in)
        self._sr = 24000
        self._seen: set = set()
        self._pending: list = []      # rows not yet sent
        self._ended: list = []        # line ids to tell the service are over
        self._cancel: list = []       # line ids cut on the air: the service drops them (no tail drawn)
        self._let_go_tx: list = []    # (R2) line ids let go: the service draws nothing more for them (its queued piece kept)
        self._stored: dict = {}       # (stored lines) name -> its pictures from disk, read once
        self._cut_at = None           # wall time her line was cut (paint stops the drawn head from here)
        self._first_ask = None        # when the painter first asked for this line (the takeover window starts there)
        self._fetched = False         # (takeover after fetch) the slot has had the service's first answer for this line
        self._opened_at = 0.0         # (E5, LATE_JOIN) the clock time this line was opened in the slot
        self._pics: dict = {}         # k -> BGR picture
        self._pic_fps = 25.0
        self._after = -1              # the last picture index fetched
        # the service
        self._up = None               # None = not asked yet, True / False = the last answer
        self._refused_line = None     # (HOUSE_FLASHHEAD_REFUSED_NOT_DOWN) the line the service refused (400), never re-sent
        # (CRISSA_RENDER_FACE_HOLD, 12-05) set by the player only with that switch on: () -> '' or why the card is busy (a
        # Render page picture is drawing). Read ONCE, when a line opens: a held line is left to the tiles whole (never sent to
        # the service); the line in hand when the hold starts keeps its road. None = today.
        self.card_held_fn = None
        self._card_held_line = None   # the line opened under the hold: no sound sent, no pictures asked
        self._ann = None              # (HOUSE_FLASHHEAD_ANNOUNCE) the line in hand when it was opened by its announcement
        self._ann_pending = None      # (name, t0) announced, not yet open (another line still sounding, or its t0 not come)
        self._coming = None           # (CRISSA_FLASHHEAD_PREFETCH) the piece the voice said is coming: its first pictures are fetched ahead
        self._pre, self._pre_after, self._pre_fps = {}, -1, None
        self.prefetched = 0           # pieces that opened with their pictures already in hand
        self._tail_kept = False       # (HOUSE_FLASHHEAD_TAIL_SHOWN) the line in hand is past its sound, kept for its drawn tail
        self._ear_get = None          # (tail) the ear's /health reader, made on first use
        self._down_why = ""
        self._retry_at = 0.0
        self._health_at = 0.0
        self._ready = False           # the service said it is warm (its /health "ready")
        self._heard_at = None         # clock time of the service's last answer
        self._stop = threading.Event()
        self._thread = None
        self.sess = SimpleNamespace(load_s=time.perf_counter() - t0)
        if start:
            self._thread = threading.Thread(target=self._run, name="flashhead-live", daemon=True)
            self._thread.start()
            if tail_shown_on():
                threading.Thread(target=self._ear_run, name="flashhead-tail-ear", daemon=True).start()

    # ---- sound in (never blocks) -----------------------------------------------------------------------------------
    def feed(self, rows: list, sr: int) -> None:
        """`rows` = [[pts0, base64 s16le], ...] straight off /v1/mouth. Only new rows are queued for the service."""
        with self._lock:
            if announce_on():
                self._open_due(self._clock())
            if not rows:
                if self._line is not None:
                    announced = self._ann is not None and self._ann == self._line
                    if announced and self._end <= self._t0:
                        return                  # (row 9) announced, no sound of it yet: only its end, a cancel or the next one ends it
                    if (empty_sheet_keeps_on() or announced) and self._clock() < self._sound_end():
                        # (e4 11-28, JOB 1, his traced run ~11:02) ONE empty read of the sheet - the mailbox wipes its rows
                        # when a post carries another air_at - closed a DRAWN line with 39 s of its sound still ahead, and
                        # her tiles painted the rest. Its own sound end is ahead: the line is kept; its rows come back.
                        return
                    if (tail_shown_on() and self._tail_kept and self._cut_at is not None
                            and self._clock() < self._cut_at + stop_dissolve_s()):
                        return                  # (fault nn) a cut tail is kept while the stop dissolve (A4) runs
                    if self._in_tail(self._clock()):
                        # (fault nn, HOUSE_FLASHHEAD_TAIL_SHOWN) her sound has ended, her drawn tail has not: kept to its last
                        # tail picture; the next line, his speech or a stop end it at once
                        self._tail_kept = True
                        return
                    if tail_shown_on() and self._tail_kept:
                        # (fault nn) the log says how a kept tail ended
                        self._why_closed(self._close_why if self._cut_at is not None and self._close_why
                                         else "its drawn tail ended", None, None)
                        self._close_line()
                        return
                    self._why_closed("no rows on the sheet", None, None)
                    self._close_line()
                return
            try:
                self._sr = int(sr or self._sr)
            except (TypeError, ValueError):
                pass
            now = self._clock()
            if (self._ann is not None and self._line == self._ann and feed_skip_announced_on()
                    and not self._in_tail(now)):
                # c(4): an announced line takes no row (contract row 8 below): nothing to walk. NOT in its drawn tail (b31, 12-24):
                # there a row of another line cuts the tail at once (contract row 7 below), so the walk runs as before
                return
            fresh = []
            by_name = line_by_name_on()
            for row in rows:
                try:
                    pts, blob = float(row[0]), row[1]
                except (TypeError, ValueError, IndexError):
                    continue
                if not isinstance(blob, str) or not blob:
                    continue
                name = str(row[2]) if (len(row) > 2 and row[2] and by_name) else ""
                key = (round(pts, 4), len(blob))
                if key in self._seen:
                    continue
                if pts < now - STALE_ROW_S and (self._line is None or pts < self._t0 - 0.05):
                    # (A, his live 1.0.18, 11-26) a row heard long ago (the last reply's rows still on /v1/mouth) never
                    # opens a line: once the new line opened, _seen was cleared and the old rows looked fresh, so the
                    # slot flipped between the old line and the new one on every feed (the service: "a new line came")
                    continue
                fresh.append((pts, blob, key, name))
            if not fresh:
                return
            fresh.sort(key=lambda r: r[0])
            for pts, blob, key, name in fresh:
                if (self._line is not None and self._in_tail(now)
                        and (not name or not (name == self._line or name.startswith(self._line + "-s")))
                        and (name or pts >= self._sound_end() - 0.05)):
                    # (fault nn, contract row 7) the next line's start cuts the tail at once: a row of another line (by name),
                    # or an unnamed row past her sound, never waits behind the old line's drawn tail
                    self._why_closed("the next line's sound cuts the tail (%s)" % (name or "%.3f" % pts)[:40], pts,
                                     self._line_end())
                    self._close_line()
                if self._ann is not None and self._line == self._ann:
                    # (contract row 8, ONE ROAD 11-28) an ANNOUNCED line: rows never open, close or extend it (its sound goes
                    # to the service on house-speak's own road, its end comes with its announcement); the next announced line
                    # opens at its own t0 (_open_due)
                    continue
                end = self._sound_end() if gap_from_sound_on() else self._line_end()
                if name and self._line is not None and name != self._line and pts < self._t0 - 0.05:
                    continue                    # the line before's own rows, still on the sheet: never back to it
                if name and self._line is not None and name != self._line:
                    self._why_closed("a row of another line, by name (%s)" % name[:40], pts, end)
                    self._close_line()
                elif not (name and name == self._line) and self._line is not None and (
                        pts < self._t0 - 0.05 or pts > end + LINE_GAP_S):
                    self._why_closed("a row before the line's start" if pts < self._t0 - 0.05 else "a row past the gap",
                                     pts, end)
                    self._close_line()
                if self._line is None:
                    self._open_line(name or ("%.3f" % pts), pts)
                self._seen.add(key)
                self._pending.append([round(pts, 4), blob])
                self._end = max(self._end, pts + _samples(blob) / float(self._sr or 24000))

    def _open_line(self, name: str, t0: float) -> None:
        """Lock held. A new line in hand (a row's, or an announced one's): its sound, pictures and state start afresh."""
        self._line = name
        self._t0 = t0
        self._end = t0
        self._tail_kept = False
        self._svc_end = 0.0
        self._svc_line_end, self._first_paint = 0.0, None
        self._after = -1
        self._pics = {}
        self._next_due = None                  # (b30 DUE HOLD) the service's time for this line's next chunk
        if self._last_pic is not None:
            self._carry, self._carry_at = self._last_pic, self._clock()     # (12-15) the pose's join: covers the new line's fetch gap
        self._ln, self._last_pic, self._hold_since = "waiting", None, None
        self.first_missing_k = None
        self._k_log, self._last_k = [], None
        self._cut_at = None
        self._first_ask = None
        self._fetched = False
        self._opened_at = float(self._clock())
        self._piece0 = (self.gens, self.misses, self.frames_after, self.holds)   # (e4 11-28) the piece's own counts start here
        self._close_why = ""
        st = self._stored.get(name) if is_stored(name) else None
        if self.card_held_fn is not None and st is None:
            self._hold_line(name)
        if self._coming is not None and (self._coming == name or name.startswith(self._coming + "-s")):
            pre, fps = self._pre, self._pre_fps
            self._coming, self._pre, self._pre_after, self._pre_fps = None, {}, -1, None
            if pre and st is None and self._ln != "left":
                # (CRISSA_FLASHHEAD_PREFETCH) the coming piece opens with its first pictures already decoded
                self._pics = dict(pre)
                self._after = max(pre)
                self._pic_fps = fps or self._pic_fps
                self._fetched = True
                self.prefetched += 1
        if st is not None:
            # (stored lines) its pictures are on disk: in hand from the start, nothing is asked of the service
            self._pics = dict(st["pics"])
            self._pic_fps = st["fps"]
            self._after = max(self._pics)
            self._fetched = True
            if loop_on():
                self._svc_line_end = t0 + st["n"] / float(st["fps"])      # the dissolve out at its last picture

    def _hold_line(self, name: str) -> None:
        """Lock held. (CRISSA_RENDER_FACE_HOLD, 95's ruling 12-05) THE CARD IS DRAWING A PICTURE: the line that opens now is
        left to the tiles from its first frame, the slot's own whole-line state ('left', as a line the drawn head was not
        there for), so it is never drawn and then let go. Its sound is not sent and no picture is asked; a line the service
        already holds (prepared by house-speak) is let go there. Never raises."""
        try:
            why = str(self.card_held_fn() or "")
        except Exception:  # noqa: BLE001 - a hold that cannot be read is no hold
            why = ""
        if not why:
            return
        self._ln = "left"
        self.lines_left += 1
        self._count(self.left_why, "the card is drawing a picture (%s)" % why[:80])
        self._card_held_line = name
        self._let_go_tx.append(name)

    # ---- announced lines (e4 11-28, contract rows 6-9; HOUSE_FLASHHEAD_ANNOUNCE) ---------------------------------------
    def coming(self, name: str) -> dict:
        """(CRISSA_FLASHHEAD_PREFETCH) house-speak says this piece is coming (its pictures are drawn, its pad not yet played):
        the slot fetches its first pictures ahead. Asked again, it answers how many are in hand, so her voice can wait for
        them (HOUSE_SPEAK_WAIT_PLAYER_PICTURES). Never raises."""
        try:
            name = str(name or "")
            if not name:
                return {"ok": False, "why": "no line name"}
            if not prefetch_on():
                return {"ok": False, "line": name, "why": "prefetch off"}
            if is_stored(name):
                return {"ok": False, "line": name, "why": "a stored line: in hand from disk"}
            with self._lock:
                if self._line == name:
                    return {"ok": True, "line": name, "state": "open", "in_hand": len(self._pics)}
                if self._coming != name:
                    self._coming, self._pre, self._pre_after, self._pre_fps = name, {}, -1, None
                self._coming_at = float(self._clock())
                return {"ok": True, "line": name, "state": "coming", "in_hand": len(self._pre)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "why": "%s: %s" % (type(e).__name__, str(e)[:80])}

    def _prefetch_round(self) -> None:
        """The helper's round for the coming piece: its first pictures (at most prefetch_n), decoded off the paint loop.
        The service serves only the line it holds, so this answers empty until that piece is the one drawn. Never raises."""
        try:
            with self._lock:
                name, after, have = self._coming, self._pre_after, len(self._pre)
                if name and self._clock() - float(getattr(self, "_coming_at", 0.0) or 0.0) > COMING_KEEP_S:
                    self._coming, self._pre, self._pre_after, self._pre_fps = None, {}, -1, None     # never opened: let go
                    return
                if not name or name == self._line or have >= prefetch_n():
                    return
            got = self._tx.get("/pictures?line=%s&after=%d" % (name, after))
            if not isinstance(got, dict) or str(got.get("line") or "") != name:
                return
            try:
                fps = float(got.get("fps") or 25.0)
            except (TypeError, ValueError):
                fps = 25.0
            new = {}
            for p in got.get("pictures") or []:
                if have + len(new) >= prefetch_n():
                    break
                try:
                    k = int(p["k"])
                    img = cv2.imdecode(np.frombuffer(base64.b64decode(p["jpg"]), np.uint8), cv2.IMREAD_COLOR)
                except (KeyError, TypeError, ValueError):
                    continue
                if img is not None:
                    new[k] = img
            with self._lock:
                if self._coming != name or not new:
                    return
                self._pre.update(new)
                self._pre_after = max(self._pre_after, max(new))
                self._pre_fps = fps
        except Exception:  # noqa: BLE001 - ahead of time only: the piece still fetches its own when it opens
            pass

    def announce(self, name: str, t0=None, state: str = "scheduled", end=None) -> dict:
        """house-speak names a piece, its first sound's stamp (the t0 it posts in /line/schedule) and, once its voice has made it,
        its END (t0 + its sound's length, the same frame); or cancels it. ONE ROAD (ruling 11-28): an announced line takes its
        end from here, never from rows. The same name again re-times it (her air time moved later). Never raises."""
        try:
            name = str(name or "")
            if not name:
                return {"ok": False, "why": "no line name"}
            mine = lambda n: bool(n) and (n == name or n.startswith(name + "-s"))      # NAME and house-speak's split NAME-s2 ...
            if is_stored(name) and str(state or "scheduled") != "cancelled":
                st = self._stored.get(name)
                try:
                    if st is not None and (stored_dir(name) / "manifest.json").stat().st_mtime != st.get("mtime"):
                        st = None                         # made again since (a changed library or voice)
                except (OSError, TypeError):
                    st = None
                if st is None:
                    st = load_stored(name)                # read and decoded here, outside the lock, once per line
                    if st is None:
                        return {"ok": False, "line": name, "why": "no stored pictures for this line"}
                    self._stored[name] = st
            with self._lock:
                now = self._clock()
                if str(state or "scheduled") == "cancelled":
                    self._cancel.append(name)            # to the service too, a name the slot never saw included
                    out = "unknown here"
                    if self._coming is not None and mine(self._coming):
                        self._coming, self._pre, self._pre_after, self._pre_fps = None, {}, -1, None
                    if self._ann_pending and mine(self._ann_pending[0]):
                        self._ann_pending, out = None, "dropped (not yet open)"
                    if mine(self._line):
                        if self._line != name:
                            self._cancel.append(self._line)
                        self._why_closed("cancelled by its announcement", None, None)
                        self._close_line()
                        out = "closed"
                    return {"ok": True, "line": name, "state": out}
                t0 = float(t0)
                end = None if end is None else max(t0, float(end))
                if self._line == name and self._ann == name:
                    moved = t0 - float(self._t0)
                    self._t0 = t0                        # re-timed (the arm step moved her air time later)
                    self._end = end if end is not None else float(self._end) + moved     # (77 row 2) no end: by the same delta
                    return {"ok": True, "line": name, "state": "retimed"}
                if t0 < now - STALE_ROW_S:
                    return {"ok": False, "line": name, "why": "stale: its first sound was %.1f s ago" % (now - t0)}
                self._ann_pending = (name, t0, end)
                self._open_due(now)
                return {"ok": True, "line": name, "state": "open" if self._line == name else "pending"}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "why": "%s: %s" % (type(e).__name__, str(e)[:80])}

    def tick(self, now=None) -> None:
        """(E5, HOUSE_FLASHHEAD_OPEN_TICK) The player's clock reaches the slot on every frame, paintable or not: a pending announced
        line opens at its own t0 once the line in hand has stopped sounding. Cheap (one lock, one test); never raises."""
        try:
            if self._ann_pending is None or not (open_tick_on() and announce_on()):
                return
            with self._lock:
                self._open_due(self._clock() if now is None else float(now))
        except Exception:  # noqa: BLE001
            pass

    def _open_due(self, now: float) -> None:
        """Lock held. The announced line opens: at once when no line is in hand; otherwise at its own t0 once the line in hand
        has stopped sounding (its tail pictures end at that instant; never earlier, so a tail is not cut in her silence)."""
        pend = self._ann_pending
        if pend is None:
            return
        name, t0, end = pend
        if self._line == name:                 # its rows opened it first: it is the announced line from now on
            self._t0 = t0
            if end is not None:
                self._end = end
            self._ann, self._ann_pending = name, None
            return
        if self._line is not None:
            if now < t0 or now < self._sound_end():
                return
            self._why_closed("the next announced line opens (%s)" % name[:40], None, None)
            self._close_line()
        self._open_line(name, t0)
        if end is not None:
            self._end = end
        self._ann, self._ann_pending = name, None

    def _why_closed(self, why: str, pts, end) -> None:
        """Lock held. (opus 11-27, the 1.0.20 gate's long-1: the player opened a second line inside a joined piece and
        nothing said why) HOUSE_FLASHHEAD_K_LOG: one stderr line naming why the line in hand was closed, with its times."""
        self._close_why = why                    # (e4 11-28) for the piece line, always
        if not k_log_on():
            return
        print("[flashhead-slot] %s" % json.dumps({
            "event": "line_closed", "line": self._line, "why": why, "now": round(self._clock(), 3),
            "row_pts": None if pts is None else round(float(pts), 3), "end_used": None if end is None else round(float(end), 3),
            "t0": round(float(self._t0 or 0.0), 3), "own_end": round(float(self._end or 0.0), 3),
            "svc_end": round(float(self._svc_end or 0.0), 3), "svc_line_end": round(float(self._svc_line_end or 0.0), 3),
            "gap_s": LINE_GAP_S}), file=sys.stderr, flush=True)

    def _sound_end(self) -> float:
        """Lock held. Where the line's SOUND ends: its own rows', or with join on the service's (a joined rest), never its
        tail pictures."""
        return max(self._end, self._svc_end) if join_on() else self._end

    def _line_end(self) -> float:
        """Lock held. The line's end: its own rows', or (b, HOUSE_FLASHHEAD_JOIN) the service's when later, or (B2,
        HOUSE_FLASHHEAD_LOOP_ANCHORS) its last tail picture's."""
        e = max(self._end, self._svc_end) if join_on() else self._end
        if loop_on() and self._svc_line_end:
            e = max(e, self._svc_line_end)
        return e

    def _short_fits(self) -> bool:
        """(12-14) the pictures drawn so far reach the line's own sound end: the rest of the line is its quiet tail."""
        with self._lock:
            if self._line is None or not self._pics:
                return False
            se = self._sound_end()
            return se > self._t0 and (max(self._pics) + 1) / float(self._pic_fps) >= (se - self._t0) - 0.5 / float(self._pic_fps)

    def _in_tail(self, now: float) -> bool:
        """Lock held. (HOUSE_FLASHHEAD_TAIL_SHOWN) `now` is past the line's sound and before its last tail picture, the
        service said where that is (loop anchors on), and the line was not cut. Off: never."""
        if not tail_shown_on() or self._line is None or self._cut_at is not None:
            return False
        if not (loop_on() and self._svc_line_end):
            return False
        se = self._sound_end()
        return se > self._t0 and se <= float(now) < self._line_end()

    def _piece_line(self) -> None:
        """Lock held. (e4 11-28, ae's ask; log only, always on) ONE line per piece when it closes: drawn / tiles / bare, its own
        frame counts and why it closed, so his own logs say which pieces she spoke with the drawn head."""
        try:
            g0, m0, a0, h0 = getattr(self, "_piece0", (self.gens, self.misses, self.frames_after, self.holds))
            drawn, tiles, held = self.gens - g0, (self.misses - m0) + (self.frames_after - a0), self.holds - h0
            st = self._ln
            result = ("bare" if drawn == 0 and tiles == 0 else "tiles" if drawn == 0 or st == "left"
                      else "drawn then tiles" if st == "let_go" else "drawn")
            print("[flashhead-piece] %s" % json.dumps({
                "line": self._line, "t0": round(float(self._t0 or 0.0), 3), "end": round(float(self._end or 0.0), 3),
                "result": result, "drawn_frames": drawn, "tile_frames": tiles, "held_frames": held, "state": st,
                "announced": bool(self._ann is not None and self._ann == self._line),
                "why_closed": getattr(self, "_close_why", "") or "", "at": round(self._clock(), 3)}), file=sys.stderr, flush=True)
        except Exception:  # noqa: BLE001 - a log line never breaks the slot
            pass

    def line_waiting(self, now: float) -> bool:
        """(12-15) a line is on the air or announced: open and still sounding, open and announced with its end not yet known (end == t0), or another announced
        line pending. The knees seam reads it: no loop change under a line, and no close of a live announced line."""
        with self._lock:
            if self._ann_pending is not None:
                return True
            if self._line is None:
                return False
            if self._ann is not None and self._ann == self._line and self._end <= self._t0:
                return True
            return float(now) < self._line_end()

    def drop_tail(self, now: float, why: str = "the old line's tail is dropped") -> bool:
        """(12-14, CRISSA_KNEES_DROP_TAIL) the hug-knees move starts: a line whose SOUND is over is closed now, so its last tail picture is not offered on
        the new film (the pose gate refused that frame, one per move). A line still sounding is left alone. True = a line was closed."""
        with self._lock:
            if self._line is None or float(now) < self._sound_end():
                return False
            if self._ann is not None and self._ann == self._line and self._end <= self._t0:
                return False                    # (12-15) announced, its end not yet known: it is ON THE AIR, not a tail
            self._close_why = why
            self._close_line()
            return True

    def _close_line(self) -> None:
        """Lock held. The line is over: forget its sound and pictures; tell the service on the next round."""
        if self._line is not None:
            self._piece_line()
            self._ended.append(self._line)
        self._line = None
        self._ann = None
        self._tail_kept = False
        self._svc_end = 0.0
        self._svc_line_end, self._first_paint = 0.0, None
        self._seen.clear()
        self._pending = []
        self._pics = {}
        self._next_due = None
        self._after = -1
        if self._last_pic is not None:
            self._carry, self._carry_at = self._last_pic, self._clock()     # (12-15) the pose's join: covers the new line's fetch gap
        self._ln, self._last_pic, self._hold_since = "waiting", None, None
        self.first_missing_k = None
        self._k_log, self._last_k = [], None
        self._first_ask = None
        self._fetched = False

    # ---- one picture out --------------------------------------------------------------------------------------------
    def _miss(self, frame, why: str):
        self.misses += 1
        bucket = why.split("(")[0].strip()
        self.why[bucket] = self.why.get(bucket, 0) + 1
        return frame, why

    def in_line(self, now: float) -> bool:
        """Is a line in hand for wall-time `now`: between its first sound and the end of the sound fed so far. The slot's own
        answer (its line, its stamps), not the clock alone; cheap. Between lines, before her first sound: False."""
        with self._lock:
            if tail_shown_on():
                # (fault nn) the drawn tail is not her speaking: "in a line" ends at her sound; in_tail() covers the rest
                return self._line is not None and self._t0 <= float(now) < self._sound_end()
            return self._line is not None and self._t0 <= float(now) < self._line_end()

    def in_tail(self, now: float) -> bool:
        """(HOUSE_FLASHHEAD_TAIL_SHOWN) her sound has ended and the drawn tail of the line is still to be shown at `now`: the
        conductor keeps asking paint(); nothing reads it as her speaking. Off: always False."""
        with self._lock:
            return self._in_tail(float(now))

    def tail_dissolving(self, now: float) -> bool:
        """(HOUSE_FLASHHEAD_TAIL_SHOWN) a tail was cut by a stop or his speech and the stop dissolve (A4) is still running."""
        return tail_shown_on() and self.stop_dissolving(now)

    def tail_cut(self, now: float, why: str) -> bool:
        """(HOUSE_FLASHHEAD_TAIL_SHOWN) A stop, a barge or his speech: the drawn tail ends at `now` (the stop dissolve, A4, as for
        any cut). Never a cancel to the service (its queued next piece stays). True when a tail was cut."""
        try:
            with self._lock:
                if not self._in_tail(float(now)):
                    return False
                self._cut_at = float(now)
                self._tail_kept = True
                line, t0 = self._line, self._t0
                self._close_why = "the tail was cut: %s" % str(why or "")[:60]
            self._trace("tail_cut", line, t0, now, str(why or ""))
            return True
        except Exception:  # noqa: BLE001
            return False

    def ear_round(self, get=None) -> bool:
        """(HOUSE_FLASHHEAD_TAIL_SHOWN) One look at the ear while a tail is shown: his speech (its VAD) ends the tail at once,
        past TAIL_EAR_GRACE_S after her sound (her own last sound may still be reaching the ear). `get` () -> the ear's /health
        answer (tests); None = the ear's own address. True when this round cut the tail. Never raises."""
        try:
            now = self._clock()
            with self._lock:
                if not self._in_tail(now) or now - self._sound_end() < TAIL_EAR_GRACE_S:
                    return False
            if get is None:
                if self._ear_get is None:
                    url = _tail_ear_url()
                    if not url:
                        return False
                    self._ear_get = lambda: HttpTransport(url.rsplit("/", 1)[0], timeout=0.25).get("/" + url.rsplit("/", 1)[1])
                get = self._ear_get
            if ear_hears_him(get()):
                return self.tail_cut(self._clock(), "his speech")
        except Exception:  # noqa: BLE001 - an ear that does not answer cuts nothing
            pass
        return False

    def _ear_run(self) -> None:
        while not self._stop.is_set():
            self.ear_round()
            self._stop.wait(TAIL_EAR_POLL_S)

    def delivering(self, now: float) -> bool:
        """(TILES_GHOST, c(3)) the slot is DRAWING the line in hand at `now`: in line, its state 'drawn' (a picture was painted and
        it was not let go or left), not cut. Cheap; the conductor then asks paint() before any tile choice."""
        with self._lock:
            return (self._line is not None and self._ln == "drawn" and self._cut_at is None
                    and self._t0 <= float(now) < self._line_end())

    def stop_dissolving(self, now: float) -> bool:
        """The line was cut on the air, a drawn picture was painted before it, and `now` is inside the stop dissolve window
        (HOUSE_FLASHHEAD_STOP_DISSOLVE_S): the conductor keeps asking paint() so the square fades instead of vanishing."""
        d = stop_dissolve_s()
        if d <= 0.0:
            return False
        with self._lock:
            cut = self._cut_at
            return (cut is not None and self._last_pic is not None and self._line is not None
                    and cut <= float(now) < cut + d)

    def note_skip(self, reason: str) -> None:
        """The conductor kept her film on a frame the drawn head was eligible for (the head-motion guard): counted as a miss
        with its reason, so the counters tell the truth. Never raises."""
        try:
            self._miss(None, str(reason or "skipped by the painter"))
        except Exception:  # noqa: BLE001
            pass

    def _box(self, frame, film=None) -> tuple:
        rec = self._lib_box or self._svc_box
        if film is not None:
            _k = self._pose_kind(film)
            if _k is not None and _k[0] == "loop":
                rec = _k[2]["rec"]                       # (pose set) a film of the pose is pasted at the pose's own square
        return box_for_frame(rec, (frame.shape[1], frame.shape[0]))

    def _pose_win(self, film, frame=None):
        """(pose window) (end row, edge px) for a loop film of a pose set that names one; None = today's paste."""
        try:
            if film is None or not pose_window_on():
                return None
            k = self._pose_kind(film)
            if k is None or k[0] != "loop":
                return None
            w = k[2].get("window") or {}
            b = (w.get("bottom") or {}).get(_fkey(film))
            tp = (w.get("top") or {}).get(_fkey(film))
            ol = (w.get("outline") or {}).get(_fkey(film)) if pose_outline_on() else None
            if not b and not tp and not ol:
                return None
            fh = (k[2].get("rec") or {}).get("frame_wh")
            sc = (float(frame.shape[0]) / float(fh[1])) if (frame is not None and fh and fh[1]) else 1.0     # a frame of another size: the row scales
            bot = (int(round(b * sc)) if b else None, int(round(int(w.get("feather") or 0) * sc)))
            if not tp and not ol:
                return bot
            win = (bot[0], bot[1], int(round(tp * sc)) if tp else None, int(round(int(w.get("top_feather") or 20) * sc)))
            if ol:
                win = win + ((ol, int(w.get("outline_feather") or _po.FEATHER), sc),)       # (12-15) the head's own outline
            return win
        except Exception:  # noqa: BLE001
            return None

    def _kind_from_service(self, line, ans) -> None:
        """(b29, 12-14, the owner's ghost over the knees on the desk) what a line was REALLY drawn from: the service answers a feed with the anchor it
        started the line from (a pose set's still, a desk loop frame, or none = the base). The paste gate keys on that, never on the glass at feed time: a
        picture is pasted only on a film of the side it was drawn for, so a line handed out in the pose and played on the desk is refused, whatever the
        glass said when it was fed. No pose set, no answer, or no anchor named = the kind the feed named."""
        try:
            sets = self._pose_sets_here()
            if not sets or not isinstance(ans, dict) or "anchor" not in ans:
                return
            a = str(ans.get("anchor") or "")
            lab = next((n for n, st in sets.items() if st.get("anchor") == a), "")
            if self._kinds.get(line) != lab:
                self.pose["kind_from_service"] = self.pose.get("kind_from_service", 0) + 1
            self._kinds[line] = lab
        except Exception:  # noqa: BLE001 - the gate falls back to the kind the feed named
            pass

    def _pose_sets_here(self) -> dict:
        return (self._lib_box or {}).get("pose_sets") or {}

    def _pose_kind(self, film):
        """None = a desk film (or the pose set is off). ("loop" | "slide", set name, the set) for a film the pose set names."""
        for name, st in self._pose_sets_here().items():
            f = _fkey(film)
            if f in st["no_paste"]:
                return "slide", name, st
            if f in st["films"]:
                return "loop", name, st
        return None

    def _same_pose_square(self, a: str, b: str) -> bool:
        sets = self._pose_sets_here()
        ra, rb = (sets.get(a) or {}).get("rec"), (sets.get(b) or {}).get("rec")
        return bool(ra) and ra == rb

    def _pose_loop_film(self, film) -> bool:
        k = self._pose_kind(film)
        return k is not None and k[0] == "loop"

    def _pose_gate(self, line, film) -> str:
        """(pose set) '' = paste may go on; else the plain reason this frame shows her film. A slide of the pose set is never pasted; a line's
        square is of ONE kind (the one it was opened over): the desk square never goes on a pose film, the pose square never on a desk film."""
        k = self._pose_kind(film)
        if k is not None and k[0] == "slide":
            self.pose["slide_refused"] += 1
            return "pose slide: her film shows"
        label = k[1] if k is not None else ""
        if line not in self._kinds and label:
            self.pose["pose_lines"] += 1                 # the first paint named the line's kind before the feed did
        mine = self._kinds.setdefault(line, label)
        if len(self._kinds) > 32:
            for old in list(self._kinds)[:16]:
                self._kinds.pop(old, None)
        if mine == label:
            return ""
        if mine and label and pose_seam_on() and self._same_pose_square(mine, label):
            # (12-15, run 2: a reading's first piece keyed over the WAY UP took the 'knees' set and the glass landed on a 'kneesread' loop: 39 s refused)
            # two sets of ONE sitting pose share the square (same head box and frame): a picture drawn for either is pasted on any loop of either
            self.pose["cross_same_square"] = self.pose.get("cross_same_square", 0) + 1
            return ""
        self.pose["last_refused"] = {"line": str(line)[-24:], "film": str(film), "line_kind": mine or "desk", "t": round(time.time(), 3)}   # (12-14) which frame, which road
        if label:
            self.pose["cross_refused_desk_on_pose"] += 1
            if mine:
                return "pose cross: the '%s' pose square is not pasted on a '%s' film" % (mine, label)
            return "pose cross: the desk square is not pasted on a pose film"
        self.pose["cross_refused_pose_on_desk"] += 1
        return "pose cross: the pose square is not pasted on a desk film"

    def _look(self, frame, mouth, now: float, fail: str | None, film=None):
        """(head box or None, picture or None, why). Reads only; the line's policy is paint()'s."""
        box, why = self._box(frame, film)
        if box is None:
            return None, None, why
        if fail:
            return box, None, fail
        if mouth is None:
            return box, None, "no mouth in shot on this frame"
        try:
            mx, my = float(mouth[0]) + float(mouth[2]) / 2.0, float(mouth[1]) + float(mouth[3]) / 2.0
            inside = box[0] <= mx < box[0] + box[2] and box[1] <= my < box[1] + box[3]
        except (TypeError, ValueError, IndexError):
            inside = True                              # no readable mouth box: the head box alone decides
        if not inside:
            return box, None, "her head has left the head box (mouth at %d,%d)" % (mx, my)
        posed = film is not None and pose_seam_on() and self._pose_loop_film(film)
        with self._lock:
            t0, fps, up, down_why = self._t0, self._pic_fps, self._up, self._down_why
            k = int(math.floor((float(now) - t0) * fps + 1e-6))
            if k < 0:
                if posed and (t0 - float(now)) <= pose_preroll_s() and 0 in self._pics:
                    self._k_seen = 0                   # (12-15) the pose: the drawn face is in place BY the first sound
                    return box, self._pics[0], ""
                return box, None, "before the line's first picture (%.2f s early)" % (t0 - float(now))
            pic = self._pics.get(k)
            have = max(self._pics) if self._pics else -1
        if pic is not None:
            self._k_seen = k                           # read by paint() for the painted-picture log only
            return box, pic, ""
        if up is False:
            return box, None, "drawing service not answering (%s)" % (down_why or self.url)
        if k > have:
            return box, None, "picture late (pictures reach %.2f s of the line, this frame is at %.2f s)" % (
                (have + 1) / fps, k / fps)
        if self.first_missing_k is None:
            self.first_missing_k = k                   # a hole, not lateness: kept for state() (2026-11-24)
        return box, None, "no picture for this moment (%.2f s of the line, picture %d)" % (k / fps, k)

    def _log_k(self, k, held: bool) -> None:
        if k is None:
            return
        with self._lock:
            self._k_log.append((int(k), bool(held)))
            if len(self._k_log) > K_LOG_CAP:
                del self._k_log[:len(self._k_log) - K_LOG_CAP]

    def _trace(self, event: str, line, t0: float, now: float, why: str = "") -> None:
        """HOUSE_FLASHHEAD_K_LOG (dark): one stderr line per decision on a line (drawn / left / let go / cut), with its
        times and the pictures in hand, so a proof can say WHY a line was left (G2, 11-25)."""
        if not k_log_on():
            return
        with self._lock:
            ks = sorted(self._pics)
        print("[flashhead-slot] %s" % json.dumps({"event": event, "line": line, "t0": round(float(t0), 3),
                                                  "now": round(float(now), 3), "since_t0_s": round(float(now) - float(t0), 3),
                                                  "pictures": len(ks), "k_first": ks[0] if ks else None,
                                                  "k_last": ks[-1] if ks else None, "why": why}), file=sys.stderr, flush=True)

    def cut(self, until: float) -> None:
        """HER LINE WAS CUT ON THE AIR (G2, 11-25: 0.2 s of drawn frames were painted after "Crissa, stop" because the
        slot knew only the sound rows posted ahead): from `until` nothing drawn is painted for this line, and the
        service drops it (no line drawn that nobody hears). Never raises."""
        try:
            with self._lock:
                if self._line is None or self._cut_at is not None or float(until) < self._t0 - 0.5:
                    return                    # no line, already cut (the poller repeats it), or a cut of an older line
                self._end = min(self._end, float(until))
                self._svc_end = min(self._svc_end, float(until))
                self._cut_at = float(until)
                line, t0 = self._line, self._t0
                self._cancel.append(line)
            self._trace("cut", line, t0, until, "her line was cut on the air")
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _count(d: dict, why: str) -> None:
        b = why.split("(")[0].strip()
        d[b] = d.get(b, 0) + 1

    def paint(self, frame: np.ndarray, mouth, now: float, fail: str | None = None, film: str | None = None):
        """The drawn picture for wall-time `now` in the head-area box: (out, ""), or (frame, plain reason) = today's paint.
        `fail` = the painter's own reason this frame cannot take a fresh picture (her head moving, the face lost): it is held
        like a missing picture. The line's policy (HOLD_CAP_S, TAKEOVER_S above): never back and forth."""
        t = time.perf_counter()
        self.pasted_box = None                         # the square this call pasted (the player's X-Head-Box, 11-30)
        try:
            if frame is None or getattr(frame, "ndim", 0) != 3:
                return self._miss(frame, "no frame to paint on")
            with self._lock:
                if self._ann_pending is not None:
                    self._open_due(float(now))
                line, t0, state, end = self._line, self._t0, self._ln, self._line_end()
            if line is None:
                return self._miss(frame, "no sound for a line yet")
            if state in ("let_go", "left"):
                self.frames_after += 1
                return frame, ("this line was let go: today's paint to its end" if state == "let_go"
                               else "this line is left to the tiles")
            self._k_seen = None
            if film is not None and self._pose_sets_here():
                _pw = self._pose_gate(line, film)
                if _pw:
                    return frame, _pw              # (pose set) her film shows; the line is not let go or left by this
            box, pic, why = self._look(frame, mouth, now, fail, film)
            _seam = film is not None and pose_seam_on() and self._pose_loop_film(film)
            if pic is None and float(now) >= end:
                if (_seam and box is not None and self._last_pic is not None and self._ann_pending is not None
                        and float(now) - end <= pose_seam_hold_s()):
                    # (12-15) the join in the pose: the next piece is announced, so the last picture stays (never the film's eyes-down face between two
                    # pieces); the next piece's first picture replaces it directly at its t0. Capped, so a next line that never comes cannot freeze her.
                    out = paste_head(frame, self._last_pic, box, window=self._pose_win(film, frame))
                    self.pasted_box = tuple(box)
                    self.holds += 1
                    self.ms = (time.perf_counter() - t) * 1000.0
                    return out, ""
                _cy0, _ca0 = getattr(self, "_carry", None), float(getattr(self, "_carry_at", 0.0) or 0.0)
                if _seam and box is not None and _cy0 is not None and self._ln == "waiting" and -0.05 <= float(now) - _ca0 <= pose_hold_s():
                    out = paste_head(frame, _cy0, box, window=self._pose_win(film, frame))      # (12-15) the new piece's pictures are not fetched yet: the old one's last stays
                    self.pasted_box = tuple(box)
                    self.holds += 1
                    self.ms = (time.perf_counter() - t) * 1000.0
                    return out, ""
                return frame, "after the line's last sound"      # the line is over: today's paint, nothing to count
            if (pic is None and box is not None and self._last_pic is not None and state == "drawn" and self._cut_at is None
                    and short_keep_on() and self._short_fits()):
                # (12-14) a short line's tail: the sound is fully drawn; hold the last picture to the line's end, never a let-go, never a miss
                if self._short_told != line:
                    self._short_told = line
                    if dead_line_on():
                        with self._lock:
                            self._let_go_tx.append(line)       # the card goes to the next piece, not to this line's quiet tail
                out = paste_head(frame, self._last_pic, box, window=self._pose_win(film, frame))
                self.pasted_box = tuple(box)
                self.short_kept += 1
                self.ms = (time.perf_counter() - t) * 1000.0
                return out, ""
            if self._cut_at is not None and float(now) >= self._cut_at:
                _sd = stop_dissolve_s()
                if (_sd > 0.0 and box is not None and self._last_pic is not None
                        and float(now) - self._cut_at < _sd):
                    # (A4) the sound stopped at the cut; the square fades out over the loop frame under it, linearly, never back up
                    _st = 1.0 - (float(now) - self._cut_at) / _sd
                    out = paste_head(frame, self._last_pic, box, strength=_st, window=self._pose_win(film, frame))
                    self.pasted_box = tuple(box)
                    self.ms = (time.perf_counter() - t) * 1000.0
                    return out, ""
                return frame, "her line was cut: today's paint"   # never a drawn mouth after her voice stopped
            # THE TAKEOVER WINDOW COUNTS FROM THE PAINTER'S FIRST ASK, not from the line's first sound row (G2, 11-25: the
            # conductor first asks at her first VOICED frame, 0.39-0.46 s after the row that starts the line with the
            # voice's own silence, and lines with 56-84 pictures in hand were left to the tiles though nothing had painted
            # them yet). A line whose first ask finds a picture is drawn; one whose asks find none for TAKEOVER_S while
            # today's paint carries it stays on the tiles (never back and forth).
            _wait_from = max(t0, self._opened_at) if late_join_on() else t0      # (E5) a late open waits for its first fetch too
            if self._first_ask is None and float(now) >= t0 and (
                    not takeover_after_fetch_on() or self._fetched or float(now) - _wait_from >= TAKEOVER_FETCH_S):
                self._first_ask = float(now)
            late_start = self._first_ask is not None and (float(now) - self._first_ask) > TAKEOVER_S
            if state == "waiting":
                if pic is not None and not late_start:
                    with self._lock:
                        if self._line == line:
                            self._ln = "drawn"
                    self.lines_drawn += 1
                    self._trace("drawn", line, t0, now)
                elif late_start and float(now) >= t0:
                    with self._lock:
                        if self._line == line:
                            self._ln = "left"
                            if left_let_go_on():
                                self._let_go_tx.append(line)   # (b26 fault B) the card draws the next piece, not this one
                    self.lines_left += 1
                    self._count(self.left_why, why or "the drawn head started too late")
                    self._trace("left", line, t0, now, (why or "the drawn head started too late")
                                + ("; a picture WAS there" if pic is not None else ""))
                    self.frames_after += 1
                    return frame, "started too late, line left to the tiles (%s)" % (why or "no picture in time")
                else:
                    _cy = getattr(self, "_carry", None)
                    _ca = float(getattr(self, "_carry_at", 0.0) or 0.0)
                    if _seam and box is not None and _cy is not None and -0.05 <= float(now) - _ca <= _under_sound_cap(pose_hold_s()):
                        # (12-15) a new piece in the pose opened at its t0 and its pictures are not fetched yet: the old piece's last picture stays (the join
                        # shows no film face); the new piece's first picture replaces it directly. (12-18) her sound plays here: capped by
                        # CRISSA_FLASHHEAD_UNDER_SOUND_HOLD_S, never a frozen mouth under her voice
                        out = paste_head(frame, _cy, box, window=self._pose_win(film, frame))
                        self.pasted_box = tuple(box)
                        self.holds += 1
                        self.ms = (time.perf_counter() - t) * 1000.0
                        return out, ""
                    return self._miss(frame, why)      # nothing painted yet on this line: nothing to hold
            if pic is not None and box is not None:
                strength = 1.0
                if loop_on() and DISSOLVE_S > 0:
                    # (B1 / B2) the dissolve: in over DISSOLVE_S from the line's first painted picture, out over DISSOLVE_S
                    # before its last tail picture
                    if self._first_paint is None:
                        self._first_paint = float(now)
                    if not _seam:                           # (12-15) the pose cuts in: no cross-fade between the film's face and the drawn one
                        strength = min(1.0, (float(now) - self._first_paint + 1.0 / 48.0) / DISSOLVE_S)
                    if self._svc_line_end and not _seam:     # (12-15) the pose never fades out: a cut (a cancelled next piece showed a double face)
                        strength = min(strength, max(0.0, (self._svc_line_end - float(now)) / DISSOLVE_S))
                out = paste_head(frame, pic, box, strength=strength, window=self._pose_win(film, frame))
                self.pasted_box = tuple(box)
                self._last_pic, self._hold_since = pic, None
                self._carry = None
                self.ms = (time.perf_counter() - t) * 1000.0
                self.gens += 1
                if k_log_on():
                    self._last_k = self._k_seen
                    self._log_k(self._k_seen, False)
                return out, ""
            # the drawn head painted this line before: hold its last picture, up to the cap, then let go once
            if self._hold_since is None:
                self._hold_since = float(now)
            _cap = HOLD_CAP_S
            if film is not None and pose_hold_s() > 0.0:
                _pk = self._pose_kind(film)
                if _pk is not None and _pk[0] == "loop":
                    _cap = max(HOLD_CAP_S, pose_hold_s())           # (12-14) a pose loop: no tiles to fall to, the last picture is held longer
                    if pose_seam_on() and self._ann_pending is not None:
                        _cap = max(_cap, pose_seam_hold_s())        # (12-15) the next piece is announced: held until it opens
                    _cap = _under_sound_cap(_cap)                   # (12-18) inside her sound: never the 3 s seam hold (a frozen mouth under her voice)
            _due = None
            if due_hold_on() and box is not None and self._last_pic is not None and float(now) - self._hold_since > _cap:
                nd = getattr(self, "_next_due", None)
                cap_end = self._hold_since + _cap
                if (nd is not None and nd <= cap_end + due_hold_s() and float(now) <= nd + due_fetch_s()
                        and float(now) <= cap_end + due_hold_max_s()):
                    _due = nd                                # (b30) the next chunk is nearly done: hold for it, not the tiles
            if box is not None and self._last_pic is not None and (float(now) - self._hold_since <= _cap or _due is not None):
                if _due is not None:
                    why = "held for the next chunk (due %.2f s after the hold's cap)" % (_due - (self._hold_since + _cap))
                    self.due_holds = getattr(self, "due_holds", 0) + 1
                out = paste_head(frame, self._last_pic, box, window=self._pose_win(film, frame))
                self.pasted_box = tuple(box)
                self.holds += 1
                if k_log_on():
                    self._log_k(self._last_k, True)
                self._count(self.held_why, why)
                self.ms = (time.perf_counter() - t) * 1000.0
                return out, ""
            with self._lock:
                if self._line == line:
                    self._ln = "let_go"
                    if dead_line_on():
                        self._let_go_tx.append(line)       # (R2) the service is told at the next round
            self.let_go += 1
            self._count(self.let_go_why, why if box is not None else (why or "head box unknown"))
            self._trace("let_go", line, t0, now, why)
            self.frames_after += 1
            return frame, "let go of the line (%s)" % why
        except Exception as e:  # noqa: BLE001  never raise into the paint loop
            return self._miss(frame, "flashhead paste failed (%s)" % type(e).__name__)

    # ---- the helper thread's round ------------------------------------------------------------------------------------
    def pump(self) -> None:
        """One round with the service: tell it about ended lines, send new sound, fetch new pictures, drop old ones.
        Called by the helper thread every POLL_S; tests call it by hand. Never raises."""
        now = self._clock()
        if tail_shown_on():
            with self._lock:
                if self._line is not None and self._tail_kept and (
                        now >= self._line_end()
                        or (self._cut_at is not None and now >= self._cut_at + stop_dissolve_s())):
                    # (fault nn) the helper ends a kept tail, so no painter frame is needed to close it
                    if self._cut_at is None:
                        self._why_closed("its drawn tail ended", None, None)
                    self._close_line()
        if self._up is False and now < self._retry_at:
            return
        with self._lock:
            ended, self._ended = self._ended, []
            rows, self._pending = self._pending, []
            line, t0, sr, after = self._line, self._t0, self._sr, self._after
        cancels: list = []
        sent_cancels: list = []
        try:
            if now >= self._health_at:
                self._ask_health(now)
            with self._lock:
                cancels, self._cancel = self._cancel, []
            if stored_on():
                # (stored lines) the service never hears of a stored line: no cancel, no end, no let-go, no rows
                cancels = [c for c in cancels if not is_stored(c)]
                ended = [e for e in ended if not is_stored(e)]
                if is_stored(line):
                    rows = []
            for old in cancels:
                self._tx.post("/line/cancel", {"line": old})
                sent_cancels.append(old)
            if self._let_go_tx:
                with self._lock:
                    lets, self._let_go_tx = self._let_go_tx, []
                for old in lets:
                    if old in cancels or is_stored(old):
                        continue
                    try:
                        self._tx.post("/line/let_go", {"line": old})      # (R2) no card for a dead line
                    except Exception:  # noqa: BLE001 - an older service (404) or a lost post: the line is let go anyway
                        pass
            for old in ended:
                if old not in cancels:
                    self._tx.post("/line/end", {"line": old})
            if rows and line is not None:
                body = {"line": line, "t0": t0, "sr": sr, "rows": rows}
                if self.film_fn is not None and self._pose_sets_here():
                    try:                            # (pose set) a line opened over a pose film starts from the pose's own still
                        _k = self._pose_kind(self.film_fn())
                        _lab = _k[1] if (_k is not None and (_k[0] == "loop" or (_k[2].get("way_up") and _fkey(self.film_fn()) == _k[2]["way_up"]))) else ""    # (12-14) the way-up film lands on the pose
                        if line not in self._kinds:
                            self._kinds[line] = _lab
                            if _lab:
                                self.pose["pose_lines"] += 1
                        if self._kinds.get(line):
                            body["anchor"] = self._pose_sets_here()[self._kinds[line]]["anchor"]
                    except Exception:  # noqa: BLE001 - a hint: the line starts as before
                        pass
                if loop_on() and self.loop_clock_fn is not None and line not in self._clock_sent:
                    # (C, his live 1.0.18 11-26: only house-speak's prepared lines carried the loop clock, so the rest of
                    # a reply and every plain line started and ended the old way) every line the slot opens carries it
                    try:
                        c = self.loop_clock_fn()
                    except Exception:  # noqa: BLE001 - a hint; without it the line starts as before
                        c = None
                    if isinstance(c, dict):
                        if c.get("landing"):
                            c = dict(c, at=float(t0))      # (b29, 12-14) drawn for the side a pending move lands on: the clock's frame is the line's own start
                        body["loop_clock"] = c
                    self._clock_sent.add(line)
                if line == self._refused_line or (line is not None and line == self._card_held_line):
                    rows = []                           # refused by the service (switch on), or held for a picture: never sent
                else:
                    try:
                        _ans = self._tx.post("/line/feed", body)
                        self._kind_from_service(line, _ans)
                    except urllib.error.HTTPError as e:
                        if not (refused_not_down_on() and getattr(e, "code", 0) == 400):
                            raise
                        self._refused(line, e)
                    rows = []
            if (line is not None and line != self._refused_line and not is_stored(line)
                    and line != self._card_held_line):
                got = self._tx.get("/pictures?line=%s&after=%d" % (line, after))
                self._kind_from_service(line, got)         # (12-14) the service names the anchor it REALLY drew this line from, whoever fed it (a piece prepared by house-speak is never fed by this slot)
                self._take(line, got)
            if self._coming is not None and prefetch_on():
                self._prefetch_round()                     # (b30) the coming piece's first pictures, ahead of its open
            self._up, self._down_why, self._heard_at = True, "", now
        except Exception as e:  # noqa: BLE001
            with self._lock:
                if rows and line is not None and line == self._line:
                    self._pending = rows + self._pending      # sent again once the service answers
                self._ended = ended + self._ended
                # (12-03 review) a cancel not yet told to the service is told at the next round, as rows and ends are
                self._cancel = [c for c in cancels if c not in sent_cancels] + self._cancel
            self._went_down(now, e)
        self._prune(now)

    def _refused(self, line: str, e: Exception) -> None:
        """(HOUSE_FLASHHEAD_REFUSED_NOT_DOWN) the service answered 400 to this line's sound: the line goes to the tiles
        once (never back and forth: a line not yet painted is left, one painted is let go), the service stays up."""
        why = ""
        try:
            why = str((json.loads(e.read() or b"{}") or {}).get("why") or "")
        except Exception:  # noqa: BLE001
            pass
        why = "the drawing service refused this line" + (" (%s)" % why[:120] if why else "")
        with self._lock:
            self._refused_line = line
            if self._line != line:
                return
            if self._ln == "waiting":
                self._ln = "left"
                self.lines_left += 1
                self._count(self.left_why, why)
            elif self._ln == "drawn":
                self._ln = "let_go"
                self.let_go += 1
                self._count(self.let_go_why, why)
                if dead_line_on():
                    self._let_go_tx.append(line)           # (R2) the service is told at the next round
            t0 = self._t0
        self._trace("refused", line, t0, self._clock(), why)

    def _ask_health(self, now: float) -> None:
        """Raises when the service does not answer (the caller decides what that means)."""
        self._health_at = now + HEALTH_EVERY_S
        h = self._tx.get("/health")
        self._ready = bool(isinstance(h, dict) and h.get("ready"))
        rec = _box_record({"head_box": h.get("head_box"), "frame_wh": h.get("frame_wh")}) if isinstance(h, dict) \
            else None
        if rec:
            self._svc_box = rec

    def _went_down(self, now: float, e: Exception) -> None:
        self._up, self._ready = False, False
        self._down_why = "%s: %s" % (self.url, type(e).__name__)
        self._retry_at = now + RETRY_S

    def ping(self) -> None:
        """Between lines: ask the service how it is, every HEALTH_EVERY_S, so the conductor can tell house-speak
        whether to hold her sound back for the next line. Never raises."""
        now = self._clock()
        if now < self._health_at or (self._up is False and now < self._retry_at):
            return
        try:
            self._ask_health(now)
            self._up, self._down_why, self._heard_at = True, "", now
        except Exception as e:  # noqa: BLE001
            self._went_down(now, e)

    def lead_ready(self) -> bool:
        """True only when the service answered lately AND says it is warm: then her sound may be held back for it.
        A service that is down, warming up or silent for a while = False (her speech never waits for it)."""
        heard = self._heard_at
        return bool(self._up is True and self._ready and heard is not None
                    and self._clock() - heard <= 3 * HEALTH_EVERY_S)

    def _take(self, line: str, got: dict) -> None:
        if not isinstance(got, dict) or str(got.get("line") or "") != line:
            return
        try:
            fps = float(got.get("fps") or 25.0)
        except (TypeError, ValueError):
            fps = 25.0
        new = {}
        early = early_publish_n()
        for p in got.get("pictures") or []:
            try:
                k = int(p["k"])
                buf = np.frombuffer(base64.b64decode(p["jpg"]), np.uint8)
                img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
            except (KeyError, TypeError, ValueError):
                continue
            if img is not None:
                new[k] = img
            if early and len(new) == early and len(got.get("pictures") or []) > early:
                # (12-14, his long reading: a piece drawn ahead came whole, 196 to 252 pictures, and none could be painted until the last was decoded: the
                # mouth missed the first 0.3 s of every long piece) the first chunk's pictures are usable at once; the rest follow in the same call
                with self._lock:
                    if self._line == line:
                        self._pics.update(new)
                        self._fetched = True
        with self._lock:
            if self._line != line:
                return
            self._pic_fps = fps
            if due_hold_on():
                try:
                    nd = got.get("next_due_at")
                    self._next_due = float(nd) if nd is not None else None
                except (TypeError, ValueError):
                    self._next_due = None
            if join_on():
                try:
                    su = got.get("sound_until")
                    self._svc_end = float(su) if su is not None and self._cut_at is None else self._svc_end
                except (TypeError, ValueError):
                    pass
            if loop_on():
                try:
                    le = got.get("line_end_at")
                    if le is not None and self._cut_at is None:
                        self._svc_line_end = float(le)
                except (TypeError, ValueError):
                    pass
            self._pics.update(new)
            self._fetched = True
            if new:
                self._after = max(self._after, max(new))

    def _prune(self, now: float) -> None:
        with self._lock:
            if not self._pics:
                return
            oldest = int(math.floor((now - KEEP_S - self._t0) * self._pic_fps))
            if oldest > 0:
                for k in [k for k in self._pics if k < oldest]:
                    del self._pics[k]

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                busy = self._line is not None or self._ended or self._pending or self._coming is not None
            if busy:
                self.pump()
            else:
                self.ping()
            self._stop.wait(POLL_S)

    def close(self) -> None:
        self._stop.set()

    def state(self) -> dict:
        """For /v1/state: what the slot is doing, in plain words."""
        with self._lock:
            return {"service": self.url, "answering": self._up, "warm": self._ready, "why_down": self._down_why,
                    "line": self._line, "line_state": self._ln, "pictures_held": len(self._pics), "painted": self.gens,
                    "k_lowest": min(self._pics) if self._pics else None,
                    "k_highest": max(self._pics) if self._pics else None, "first_missing_k": self.first_missing_k,
                    "missed": self.misses, "miss_reasons": dict(self.why),
                    "held": self.holds, "held_reasons": dict(self.held_why), "due_holds": getattr(self, "due_holds", 0),
                    "let_go": self.let_go, "let_go_reasons": dict(self.let_go_why), "short_kept": self.short_kept,
                    "lines_drawn": self.lines_drawn, "lines_left_to_tiles": self.lines_left,
                    "coming": self._coming, "coming_in_hand": len(self._pre), "prefetched": self.prefetched,
                    "left_reasons": dict(self.left_why), "frames_on_todays_paint": self.frames_after,
                    **({"pose_set": dict(self.pose)} if self._pose_sets_here() else {}),
                    "head_box_from": "library" if self._lib_box else ("service" if self._svc_box else "none"),
                    **({"k_painted": k_log_summary(self._k_log)} if k_log_on() else {}),
                    **({"announced": self._ann, "announce_pending": list(self._ann_pending) if self._ann_pending else None}
                       if announce_on() else {})}
