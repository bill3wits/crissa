"""The mouth-patch key: which globals are in it, and that a diagnostic never re-keys a store (2026-12-03, build 25).

FOUND (foreman 02, on .101): HOUSE_CONDUCTOR_STALL_WATCH=1 set the global STALL_PASS_LOG, which _patch_dial_names puts into
every key, so with the watch on the player asked for mouths under a key the bake never wrote: every row a miss. The
fix keeps the name with its OFF value pinned (_PATCH_KEY_PINNED), so an existing store's key bytes are unchanged.

THE GUARD: the names below are today's key, frozen. A new global that joins the key changes every store's key. If it
changes pixels, add it here on purpose (a re-key of every store). If not (a log, a timer, a switch for WHEN), add it to
_PATCH_NOT_DIALS, prefix it with an underscore, or pin it in _PATCH_KEY_PINNED."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
import importlib.util, json, os, sys
root = sys.argv[1]
sys.path[:0] = [os.path.join(root, "lib"), os.path.join(root, "scripts")]
spec = importlib.util.spec_from_file_location("hc_key_probe", os.path.join(root, "scripts", "house-conductor.py"))
m = importlib.util.module_from_spec(spec)
sys.argv = ["house-conductor.py"]
spec.loader.exec_module(m)
print("KEYPROBE " + json.dumps({"names": m._patch_dial_names(), "digest": m.patch_dials_print()}))
"""

FROZEN = [
    "A2F_SIZE", "ABORT_FPS", "ABORT_TAIL_S", "AGENT_STILL_ON", "ASK_SPEAK_CHECK_S", "ASK_WAIT_NOTE_S", "AUTHORING",
    "AUTHORING_GET", "AUTO_FACE_SQUARE", "BAKE_SPREAD", "BENCH_IGNORES_PAUSE", "BENCH_REPLAY", "BEND_ROI",
    "BOOT_CAMP_LIFT", "BOOT_CRISSA_REST", "CACHE_DROP_ON_LEAVE", "CHIN_HOLD", "CHIN_KEEP_DROP", "CLASS_SCALE_ON",
    "CLEAN_EXIT_JOIN_S", "CLIP_FADE_FROM_DRAWN", "CLIP_FADE_FROM_DRAWN_ROLES", "CLIP_FADE_HOLD_KEY", "CONV_HOLD_ON_LOAD", "CLEAN_EXIT_ON", "CLIP_FPS", "CLIP_FRAME_ROUTE", "CLIP_H", "CLIP_HEADER", "CLIP_W",
    "COMPOSER_COMBOS", "COMPOSER_DIAL_SET", "COMPOSER_PATHS", "COMPOSER_TRANSPORT", "COMPOSER_WORN",
    "CONV_FROM_BRIDGE", "CONV_HOLD", "DISTINCT_ONLY", "DISTINCT_REFRESH_S", "DOOR_GLANCE_KEY", "DRILL_FILM_WORDS",
    "DRILL_HOLD_ZERO", "DRILL_LIP_KEY", "DRILL_LOOP_WRAP", "DRILL_MUTE", "DRILL_PACER", "DRILL_STAPLE",
    "DRILL_TEXT_CAP", "DRILL_WORDS_FROM_TIMELINE", "EDGE_DISK", "EDGE_PREFETCH", "EDGE_STAT_V", "EMOTES",
    "ERASE_FILMED_LIPS", "FACE_CROP_TAG", "FACE_DIALS_ON", "FACE_HEADER", "FOLD_SKIN_CACHE", "FOLD_SKIN_HI",
    "FOLD_SKIN_LO", "FPS", "FRONT3D", "FRONT3D_ANCHOR", "FRONT3D_EDGE", "FRONT3D_FRONT_TO", "FRONT3D_JAW",
    "FRONT3D_PASTE", "FRONT3D_PASTE_HAND", "FRONT3D_REGION_W", "FRONT3D_SCOPE", "FRONT3D_TURN_FROM", "FRONT3D_TURN_W",
    "FRONT_SKIN", "GLASS_LAG_FRESH_S", "HEADBACK_FROM", "HEADBACK_TO", "HELD_SAY_PAINTS", "HOME", "HOST",
    "HOUSE_POLL_BG", "HUB_SET_FALLBACK_ON", "IDLE_AFTER_S", "IDLE_FPS", "IDLE_REST_ON_TAKES", "IS_BENCH", "IS_HOUSE",
    "JAW_ALPHA_TALL", "JAW_CHEEK_INSET", "JAW_FILL", "JAW_FILL_BEND", "JAW_FILL_CAP", "JAW_FILL_MAX", "JAW_FILL_NOSE",
    "JAW_FILL_TURNED", "JAW_WEIGHT", "JPEG_Q", "KEY_BY_EFFECT", "KIT_PREFERRED", "LANDING_CHECK", "LANDING_TONE",
    "LEAD_SEMIS", "LINE_NO_SELF_CUT", "LINE_SHARE", "LIP_MARKS_HONOUR_FLAG", "LOAD_RECORD", "LOOPBACK_GUARD",
    "LOOPS_FILM", "LOUD_BAKE", "MAILBOX", "MAPS_KEEP_GUARD", "MAPS_PICTURE_GUARD", "MESH_ANY_SIZE", "MESH_ARM", "MESH_BACK_FROM",
    "MESH_BACK_TO", "MESH_CHIN_KEEP", "MESH_FAST", "MESH_FEATHER", "MESH_FROM", "MESH_JAW", "MESH_LIPS_FULL",
    "MESH_LOG", "MESH_OWN_JAW", "MESH_OWN_JAW_MAX_YAW", "MESH_PLACE", "MESH_REGION", "MESH_RENDER3D",
    "MESH_RENDER3D_BAND", "MESH_SHADE", "MESH_SOFT_CHIN_PX", "MESH_TO", "MIC_CHUNK_MAX", "MIRROR_SUFFIX",
    "MIRROR_TAG", "MOUTH_ALPHA", "MOUTH_ANCHOR", "MOUTH_BOW", "MOUTH_BOW_ONE_PICKER", "MOUTH_BOW_REST_FILMED",
    "MOUTH_BOX_HEADER", "MOUTH_CARRY_FADE", "MOUTH_CARRY_FLOOR", "MOUTH_CHEEKS_PIN", "MOUTH_CHIN_PIN",
    "MOUTH_CHIN_PIN_HI", "MOUTH_CHIN_PIN_LO", "MOUTH_CHIN_STILL_ONLY", "MOUTH_CHIN_TALK_OPEN", "MOUTH_CLASSES_V3",
    "MOUTH_CLIP_TALLY", "MOUTH_CORE", "MOUTH_CUT_ROI", "MOUTH_DEEP_HOLE", "MOUTH_DOWNTURN", "MOUTH_EDGE_S",
    "MOUTH_FACE_HALF", "MOUTH_FIT", "MOUTH_FIT_UNDER_PIXEL", "MOUTH_FLOOR", "MOUTH_HEADBACK_FADE", "MOUTH_HOLE",
    "MOUTH_IDLE_REST", "MOUTH_IDLE_REST_PAUSED", "MOUTH_JAW_CUT", "MOUTH_LANDED_ROI", "MOUTH_LIPS_ALL",
    "MOUTH_LIPS_FEATHER_S", "MOUTH_LIPS_GROW_S", "MOUTH_LIPS_JAW", "MOUTH_LIPS_MASK", "MOUTH_LIPS_REGION_S",
    "MOUTH_LIPS_SCALE", "MOUTH_LIPS_SKIN", "MOUTH_NECK_CUT", "MOUTH_NECK_MARGIN", "MOUTH_NOSE_EMA", "MOUTH_NOSE_U",
    "MOUTH_NOSE_V", "MOUTH_NUDGE_ALL", "MOUTH_NUDGE_REF_S", "MOUTH_PAINT_ALL", "MOUTH_PIN", "MOUTH_PIN_CELLS",
    "MOUTH_PIN_HOLD", "MOUTH_PL_NO_STRIP", "MOUTH_POLL_S", "MOUTH_REST_OPEN_FILMED", "MOUTH_SAG_K", "MOUTH_SCALE",
    "MOUTH_SIZE", "MOUTH_SIZE_HI", "MOUTH_SIZE_LEVEL", "MOUTH_SIZE_LO", "MOUTH_SKIN_ROI", "MOUTH_SPEAKER_GATE",
    "MOUTH_TAIL_S", "MOUTH_TUNE_READINGS", "MOUTH_TURN_CHORD_DEG", "MOUTH_TURN_DEPTH", "MOUTH_TURN_FILL",
    "MOUTH_TURN_FIX", "MOUTH_TURN_MASK_FROM", "MOUTH_TURN_MAX_YAW", "MOUTH_TURN_PLACE", "MOUTH_TURN_TRI",
    "MOUTH_TURN_U", "MOUTH_TURN_V", "MOUTH_WARP", "MOUTH_WINDUP", "MUTE_SINK", "NECK_CUT_JAW", "NOSE_EMA_TRACK",
    "NOSE_KEEP_DEPTH", "NOSE_KEEP_GROW", "NOSE_RES_DBG", "NOSE_ZERO_LAG", "NOSTRIL_NO_MESH_FILM", "ONE_RESAMPLE",
    "ON_AIR_FLAG", "OWN_MAILBOX", "PACER_LEAD_F", "PACER_MEDIAN_F", "PACER_MIN_R", "PACER_PACE_RATE", "PACER_SHUT_X",
    "PACER_SOUND", "PACER_TRACE", "PACK_IDLE", "PAGE_AUDIO", "PAINT_EPOCH", "PASTE_FRAME_ONCE", "PATCH_CONTENT_KEY", "PEG_FACE3D",
    "PEG_FACE3D_DIGEST", "PIN_CHIN_FADE", "PIN_CHIN_KEEP", "PIN_PICTURE_KEY", "PIP_W2L", "PITCH_FOLD",
    "PITCH_FOLD_FROM", "PITCH_FOLD_HOLD_S", "PITCH_FOLD_MP", "PITCH_FOLD_MP_AT", "PITCH_FOLD_OWN_SHAPE",
    "PITCH_FOLD_RAW", "PITCH_FOLD_REPICK", "PITCH_FOLD_SEEK_FRESH", "PITCH_FOLD_SKIN", "PITCH_FOLD_TO", "PITCH_LIFT",
    "PITCH_TERM", "PITCH_TERM_K", "PITCH_TERM_KC", "PITCH_TERM_TC", "PLAYER_SEMI", "PLAYLIST_KEEP_ASPECT",
    "PLAYLIST_PAD", "PLAYLIST_PAD_Y", "PLAYLIST_TONE", "PLAYLIST_TONE_SKIN", "PLAYLIST_TONE_SKIN_DOWN", "PLAY_RATE",
    "PL_MTIME", "POSE_FOLD_IN", "POSE_FOLD_OUT", "POSE_HANDOVER", "POSE_PER_FRAME", "POSE_SET", "POSE_YAW_K", "PREBAKE_DRAWN_QUIET", "PREBAKE_DRAWN_QUIET_S", "PREBAKE_JOB_KB",
    "PREBAKE_LINES_ON_AIR", "PREBAKE_LINE_CTX", "PREBAKE_LINE_SLICE", "PREBAKE_SIZED", "PREBAKE_STAMP", "PREBAKE_STAMP_DIR", "PREBAKE_TOTAL_CTX",
    "PROFILE_FRONT_FILMED", "PROFILE_KEEP_DEPTH", "PROFILE_KEEP_GROW", "PROFILE_NO_CHIN_CUT", "RENDER_FPS",
    "REPIN_CPU_QUOTA", "REPIN_FOUND_MIN", "RESAMPLE_KERNEL", "REST_DWELL_MAX_S", "REST_DWELL_MIN_S",
    "REST_OPEN_FILM_FRAMES", "ROLE", "SEAT_LOCK_ON", "SEMI_COUNT_ON", "SEMI_GRID", "SERIES_ONCE_S", "SERIES_SLICE_S",
    "SHEET_TAGS", "SLIDE_PAINT", "SMILE_S", "SPEAK_LOG_MAX", "SPEAK_LOG_ON", "SPEAK_WEDGE_S", "SPEECH_TAIL_HOLD_S",
    "STAGE5_FIRST", "STAGE5_LAST", "STALE_DROP", "STALL_LAND", "STALL_PASS_LOG", "STALL_PLAN", "STALL_PLAY",
    "STALL_SPOKEN", "TILE_EDGE_TIGHT", "TILE_PREFETCH", "TILE_PREFETCH_MAX", "TILES_GHOST", "TILE_SIDE_FIX", "TIMED_NO_HOLD",
    "TOOL_WORK_DOWN", "TRIAD_NUDGE", "TRI_PICTURE_GUARD", "TUNER_DIALS", "TUNER_FILM_SOLVE", "TUNER_HANDS_BACK", "TUNER_WHO",
    "TURN_BAND_HOLD", "TURN_BEND_ON", "TURN_DUMP", "TURN_EDGE_ON", "TURN_FILL_SIDE", "TURN_FRONT_MAX",
    "TURN_MAP_ISOLATE", "TURN_NOSTRIL", "TURN_OWN_TAKE_FIRST", "TURN_PIN_AXES", "TURN_PURE", "TURN_REACH",
    "TURN_TRI_ON", "UP_CHIN_CUT", "USER_TALK_CUT_S", "USER_TALK_ENTER", "USER_TALK_FADE_S", "USER_TALK_KEY",
    "USER_TALK_LEAVE", "VEL_HI", "VEL_LO", "VEL_SEEK_FRESH", "VISEMES", "VISEME_LEAD_MS", "VOCATIVE_AT_SEAM",
    "VOCATIVE_FAMILIAR", "VOCATIVE_KEY", "W2L_CPU_GRID", "W2L_FPS", "W2L_MODE", "W2L_RETRY_S", "WAKE_GREET_HOLD_S",
    "WALL_PAGE", "WARM_LOW", "WIDEN_TILE_MOUTH", "WORK_GLANCE_KEY", "WORN_WINS_ENV", "YAW_SIGN",
]
# b31 12-24: MAPS_KEEP_GUARD, PASTE_FRAME_ONCE, TRI_PICTURE_GUARD (b29 c2484883a, the cold first paint) and POSE_SET (b29 b61a559c9, the pose set)
# joined the key in build 29, which is published: every store was re-keyed then. They are added here to say so; the key itself is unchanged.


def _probe(watch: str) -> dict:
    env = dict(os.environ, HOUSE_CONDUCTOR_STALL_WATCH=watch)
    env.pop("PYTHONPATH", None)
    out = subprocess.run([sys.executable, "-c", PROBE, str(ROOT)], capture_output=True, text=True, env=env, timeout=300)
    line = [x for x in out.stdout.splitlines() if x.startswith("KEYPROBE ")]
    assert line, out.stderr[-2000:]
    return json.loads(line[-1][len("KEYPROBE "):])


def test_the_key_names_are_the_frozen_list():
    got = _probe("0")["names"]
    new, gone = sorted(set(got) - set(FROZEN)), sorted(set(FROZEN) - set(got))
    assert not new, "new globals joined the mouth-patch key (every store re-keys): %s; see this file's note" % new
    assert not gone, "globals left the mouth-patch key (every store re-keys): %s" % gone


def test_the_stall_watch_never_re_keys_a_store():
    off, on = _probe("0"), _probe("1")
    assert "STALL_PASS_LOG" in off["names"]                    # kept in the key: an existing store's bytes are unchanged
    assert off["digest"] == on["digest"]


def test_every_key_reads_the_pinned_items():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert '_PATCH_KEY_PINNED = {"STALL_PASS_LOG": False}' in src
    assert "(n, g.get(n)) for n in _patch_dial_names()" not in src      # no key built from the raw values
