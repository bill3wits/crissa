#!/usr/bin/env python3
"""FlashHead's drawing service: her voice's sound in, pictures of her head area out, on loopback (2026-11-24, slice 1,
DARK: written and tested with a stand-in drawer; it has NOT been run on the card).

WHERE IT RUNS. In FlashHead's OWN environment (its venv, with torch), never in the conductor. It is kept running and
warm: the first drawing after a start takes 25 to 116 s (the model compiles), after that one chunk of 1.12 s of video
(28 new pictures at 25 a second) takes about 1.1 s at the live setting.

THE LIVE SETTING (measured on his card, 11-23 / 11-24): size 448, four drawing passes, sound guidance 2 on the first
two passes, 28 new pictures a chunk at 25 a second. All of it from the config; nothing typed in the loop.

WHAT IT SAYS ON THE WIRE (JSON over http://127.0.0.1:PORT; lib/flashhead_live.py is the other end):
    GET  /health                    {"ok", "ready", "why", "fps", "size", "head_box", "frame_wh", "line", ...}
    POST /line/feed                 {"line": id, "t0": wall time of the line's first sound, "sr": rate,
                                     "rows": [[pts, base64 s16le], ...]}   a new line id drops the old line
    POST /line/end                  {"line": id}   no more sound is coming: the last part chunk is drawn, then one quiet
                                     chunk so her mouth closes
    GET  /pictures?line=ID&after=K  {"line", "fps", "t0", "pictures": [{"k", "t", "jpg": base64 JPEG}, ...]}
                                     picture k is shown at t0 + k / fps

THE START GATE copies the voice service's (modules/voice/scripts/crissa-turbo.py room()): it refuses to start when the
card's free memory, as Init counts it, is under vram_cap_gb + headroom_gb, and says why in plain words.

INSTALL PATHS come from a config file (--config, else HOUSE_FLASHHEAD_CONFIG, else config/house-flashhead.json beside
this script) and env keys that override it field by field (HOUSE_FLASHHEAD_REPO, _CKPT, _WAV2VEC, _LIBRARY, _PORT).
No path is typed in this file. The head area is cut from the library's still at the box in <library>/flashhead.json.

usage: <FlashHead venv>/bin/python scripts/flashhead-service.py [--config FILE] [--port N] [--check]
       --check   read the config and the library's box, print what would run, and exit (no model, no card)
Checkpoint: docs/checkpoints/flashhead-wall-mode-20261124/README.md.
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np

HERE = Path(__file__).resolve().parent
GiB = 1024 ** 3
DEFAULTS = {
    "host": "127.0.0.1", "port": 8392,
    "repo": "", "ckpt_dir": "", "wav2vec_dir": "", "library": "", "work_dir": "",
    "model_type": "pro", "size": 448, "steps": 4, "cfg": 2.0, "cfg_passes": 2, "seed": 42,
    "vram_cap_gb": 11.0, "headroom_gb": 1.0,
    "jpeg_quality": 92, "idle_s": 1.5, "tail_chunks": 1, "keep_pictures": 300,
    # THE FAST CLEAN ROUTE (2026-11-24, measured in the 11-23 trial): the small decoder (TAEHV, MIT) makes the pictures that
    # are SHOWN, the full decoder makes only the next chunk's lead-in from the last K latent frames (a chunk 1.10 -> 0.92 s
    # at size 448, her skin stays clean). Empty = the full decoder alone. K = 0 is the small decoder's own lead-in: her skin
    # speckles more and more through a line (twice confirmed): for tests only. It decodes all pictures at once: 13.3 GB
    # peak measured at 448, so the card needs tiny_vram_cap_gb + headroom_gb with it.
    "tiny_decoder": "", "tiny_lead_in_full": 3, "tiny_vram_cap_gb": 14.0,
    # PREPARED LINES (2026-11-24, prepare-and-hold): her first line's sound arrives before it is scheduled, while his turn may
    # still go on. Such a line is drawn at most prepare_ahead_s of video ahead, then waits for its schedule or its cancel;
    # one nobody schedules within prepare_ttl_s is dropped.
    "prepare_ahead_s": 3.0, "prepare_ttl_s": 30.0,
    # THE FASTER BASE (G1, 2026-11-24; measured by af in ~/scratch/flashhead-nvfp4-af-20261124, run_quant.py): on a
    # PyTorch 2.10+ / CUDA 13 environment with torchao, `squeeze` "mxfp8" puts the 30 drawing blocks' big Linear layers
    # in MXFP8 (her look kept; NVFP4 everywhere shifted it, so it is not offered), and `rope_real` does the position step
    # in plain float32 sine / cosine (the same maths; the compiler cannot make code for complex numbers). Both OFF = the
    # service exactly as before. An environment without torchao refuses the squeeze in plain words and draws unsqueezed.
    "squeeze": "off", "rope_real": False,
    # THE QUIET LEAD (2026-11-24, the 1.12 s seam): every line's first chunk is drawn with the STILL as its lead-in and
    # the second from her own drawn pictures; the change between them is the biggest picture change of the line (in the
    # Wall frame 5.9-7.8 against a median of 1.6-1.9, at 1.0-1.1 s after her first sound), and one chunk of quiet before
    # her first word hides it (1.7, like any later join). With quiet_lead_chunks = 1 the line's sound starts one chunk of
    # silence BEFORE her first sound: that chunk is drawn and not shown (its pictures have k < 0), so the seam falls at
    # her first sound, where the bench hands over from her film anyway. Her first sound is heard at the same moment; the
    # first shown picture needs one more chunk drawn first, so the house's sound lead must grow by 1.12 s (or prepare and
    # hold covers it). 0 = today, byte for byte.
    "quiet_lead_chunks": 0,
    # (a1) THE QUIET CHUNK DRAWN WHILE IDLE (2026-11-25, G2: a fixed 2.82 s sound lead per line). The quiet lead needs no
    # sound: with prime_quiet_lead on (and quiet_lead_chunks > 0) the service, whenever no line is in hand, resets the
    # drawer to the base still and draws the quiet chunk(s) at once, keeping the drawer's state; the next line that picks
    # the base then starts at its first SHOWN chunk (no reset, no quiet chunk to wait for). Off = today.
    "prime_quiet_lead": False,
    # (builder S 11-29, his ear: "she stalled for the entire Hi Im crissa"; his ask "try to install a keep warm so she never
    # skips") THE WARM START: every line on his Wall starts from the bare start still with no motion behind it (loop_no_lead),
    # so its first chunk moves little and jumps at the seam into chunk 2; the quiet lead cures it but costs a chunk at the
    # line's start. The quiet lead depends only on the start still (its sound is silence), so with warm_start on it is drawn
    # ONCE per start still and decoder route while the card is idle (warm_idle_s after the last chunk), kept (the motion
    # latents and the noise generator: what one chunk hands the next) and stored under <home>/flashhead/warm-starts/<library>/
    # with a manifest (the still's sha, the model and the settings: a change makes it again); every line whose start still
    # has one starts from it: chunk 1 has motion behind it, and nothing more is drawn at the line's start. Needs
    # quiet_lead_chunks > 0 (the lead's length). False = today, byte for byte.
    "warm_start": False, "warm_idle_s": 2.0,
    # (b) A REPLY IS ONE DRAWING (2026-11-25, G2: a 3.5-4 s pause after her first clause). With join_lines on, the rest of a
    # reply (house-speak, started while her clause plays) asks POST /line/join: its sound is placed in the line in hand at
    # the clause's end + a gap, and the drawing carries on through the pause (no new line, no quiet chunk, no lead). To keep
    # that possible, a chunk past the line's sound (the last part chunk, the quiet tail) is drawn only near its deadline
    # (its first picture's time - the slowest recent draw - join_margin_s), never before the line is scheduled (but the
    # first shown chunk). A join is refused when it would lengthen the gap by more than join_max_extra_s. Off = today.
    "join_lines": False, "join_margin_s": 0.3, "join_max_extra_s": 1.2,
    # (opus 11-27, case 8) BUSY ONLY WHILE HEARD: a prepared line was refused "busy" until the line in hand had had no sound
    # for idle_s, but the player's own feed keeps posting that line's rows until her voice ends, so house-speak's one retry
    # (offered when her clause is over) was refused again and her next piece played with no pictures. On = refused only
    # while the line in hand is still being heard (its wall end). Off = today.
    "busy_until_heard": False,
    # (opus 11-27, the 1.0.20 gate's long-1) ONLY A FIRST POST OPENS A JOIN: a rest's later row posts carry no gap_s; one
    # whose line was replaced (a new line came) was taken as a fresh join on the new line at ITS sound end (8.6 s late),
    # the player's rows clashed, the line was let go and the next piece waited 9 s. Now refused. Kill =0.
    "join_first_only": True,
    # (opus 11-27, the 1.0.20 gate's cause D: the door eye-jump) THE ANCHORS' OWN FILM ONLY: the library's loop anchors are
    # frames of ONE film (flashhead.json loop_anchors.loop); the clock names the film on the glass (its key). With this on, a
    # line over any other film starts and ends as before B1 (no anchor), never on an unrelated frame of the same number
    # (door / work films against listen-screen frames: a median change of 6.5-7.9 on the head square). ON by default: the guard
    # for any film without its own set (an unknown key never borrows another film's frame). Kill HOUSE_FLASHHEAD_LOOP_KEY_MATCH=0.
    "loop_key_match": True,
    # (opus 11-27, S4: the opening seam, 1.2-2.1 s between her opening clause and the rest when the rest does not join) THE
    # NEXT LINE PREPARED WHILE THIS ONE IS HEARD: a prepared line that comes while another is on the air is kept beside it
    # (not refused "busy") and its first shown chunk is drawn in the line on the air's slack, the drawer's state saved and
    # put back around it (FlashHeadDrawer.snapshot / restore); when it is scheduled (or the line on the air ends) it takes
    # that line's place with its pictures and its drawer state. Off = today.
    "prepare_next": False,
    # (e4 11-28, his 10:14 reading: the 605-char piece's sound was in hand from 907.15, the service refused it "busy" while the
    # 715 piece was HEARD (drawn by 934.01, heard to 942.73), house-speak offered it again only on its own turn, and it started
    # cold at 942.78: the card idle 8.7 s, every piece after the first cold) A QUEUED PIECE IS PREPARED WHILE THE ONE BEFORE IS
    # HEARD: queued_ahead turns on the S4 next line for it and makes it fit a piece that waits long: its loop start is aimed at
    # the line on the air's end + queue_gap_s (house-speak's own guess is its first-bytes time, 36 s early for that piece), and
    # its prepare_ttl_s counts from when the line before it ends (or from its promotion), not from when it came. A barge's
    # cancel drops it as any prepared line. Off = today.
    # The aim is in the service's own t0 frame: house-speak's stamp = her first sound minus its sheet lead (LineSound's buffer
    # starts with the quiet lead, so wall_end() = t0 + her sound's length). His 10:14 pieces in that frame: 942.40 -> 943.17
    # = 0.77 s between the end of one and the start of the next (air-to-air 0.90 s, sheet leads 0.333 / 0.458 s).
    "queued_ahead": False, "queue_gap_s": 0.77,
    # (e4 11-28, the design's rule 4 "run ahead by a set amount, no more", contract row 2) with queued_ahead: a queued piece is
    # drawn ahead to queue_ahead_s of video (not prepare_ahead_s), and no line is drawn more than lead_cap_s ahead of its air
    # (a cut-in throws away at most that much drawing; the card goes to the next piece instead)
    "queue_ahead_s": 10.0, "lead_cap_s": 10.0,      # (84 11-28: no separate target; a held piece is drawn ahead to the cap)
    # DECIDE AT THE LINE'S START (dd 11-25, G2 case 4: with her brain busy the drawing ran at 1.4-1.7 s a chunk and two lines
    # were let go to her tiles MID-LINE, which his no-flash rule counts as a flash). With decline_slow_s > 0, when a line's
    # first SHOWN chunk takes longer than that to draw, the line is DECLINED before any of its pictures is served: her tiles
    # paint it from its first frame (the slot leaves it at takeover), nothing more is drawn for it, and house-speak stops
    # waiting at once. Measured 11-25: first shown chunks 0.85-1.15 s normally, 1.38-1.72 s with her brain busy; 1.3 is the
    # proposed line. A slowdown that starts mid-line is still the let-go's (once, never back). 0 = off (today).
    "decline_slow_s": 0.0,
    # SETTING C (his pick 11-25: "C but obviously so"): every line starts on the FULL decoder; with the small decoder set
    # (tiny_decoder) it is loaded beside it, in hand as the under-load fallback (FlashHeadDrawer.use). "small" = the light route
    # from the start (before 11-25). Only where both decoders are loaded; the full route alone is the full decoder anyway.
    "decoder_start": "full",
    # THE LIGHT FALLBACK (A6, dd 11-25; measured: through a 8 s and a 15 s burst on her brain the line stays drawn and in time,
    # where the full decoder alone let it go to her tiles): when a chunk of a line on the air took longer to draw than it
    # lasts, the drawer switches to the small decoder for the rest of that line, at the next QUIET chunk boundary (her sound
    # under light_quiet_rms over light_quiet_s each side: her mouth is still there) or at once when the next chunk could
    # otherwise be shown late (its first picture due within light_urgent_x of the last draw time). Back to the full decoder at
    # the next line's start. Needs the small decoder loaded (tiny_decoder). The start-of-line decline stays the backstop.
    # Off = today.
    "light_fallback": False, "light_quiet_rms": 0.01, "light_quiet_s": 0.12, "light_urgent_x": 1.6,
    "light_behind_x": 1.1,
    # B1-B3, HIS DESIGN (dd 11-25): THE LINE STARTS ON THE LOOP FRAME ON THE GLASS AND ENDS ON THE ONE THAT WILL BE THERE.
    # With loop_anchors on and the library's loop frames in the anchor set (scripts/flashhead-loop-anchors.py: "ro%03d" = loop
    # frame with HIS rest-open tile landed by his painter, "pl%03d" = the plain loop frame, every Nth frame), a line whose feed
    # carries the bench's loop clock ({"frame", "at", "fps", "frames"}) and its expected first-sound time (expected_t0, else
    # its t0) is drawn from the rest-open loop frame on the glass then (no glide); when its sound is all drawn, the reference
    # is cued to the PLAIN loop frame that will be on the glass at its last tail picture, and loop_tail_chunks quiet chunks are
    # drawn (her mouth closes while her face settles onto the loop's). Off = today.
    "loop_anchors": False, "loop_tail_chunks": 2,
    # (B3a, dd 11-25) a loop-anchored line skips its quiet lead: it is drawn from the loop frame on the glass (the anchor IS
    # the picture shown) and the dissolve covers the hand-over, so the chunk of silence before her first word is not drawn
    # (it cost 0.8 s: a primed lead is primed on the base still, never on the anchor the line will need). Off = the lead.
    "loop_no_lead": False,
    # A7 (dd 11-25): while FlashHead draws, her brain on the same card runs at 50 tok/s instead of 122. THE THINK GATE: with
    # think_gate on, the bridge says when her turn is being THOUGHT (POST /think {"on": true} at dispatch) and when her first
    # clause is in hand ({"on": false}; a new line's sound does the same); in between nothing is primed, so her first clause is
    # written on a card the drawing leaves alone. The gate lifts by itself after think_cap_s. Off = today.
    # 09's signal (agreed 11-25): the bridge writes think_file (<CRISSA_HOME>/run/brain-busy.json, {"since", "token", "why"})
    # at dispatch and removes it when her first clause is in hand / on cancel / turn end; a file older than think_cap_s is stale.
    # (4d, opus 11-27, the 1.0.21 gate's step 6: on the full decoder the first two chunks of a line took 1.42-1.60 s while her
    # brain wrote, the player let the line go at +1.46 s, and the fallback came at chunk 3, too late; from chunk 3 on the
    # chunks were 0.86-1.07 s) THE LIGHT HEAD: with light_head_chunks > 0 and busy_url set (her brain's load page, e.g.
    # http://127.0.0.1:8000/v1/loads, read every busy_poll_s, never waited on), a line that OPENS while her brain runs
    # busy_reqs or more requests draws its first light_head_chunks chunks on the small decoder (decided before its first
    # chunk), then the full decoder (unless it fell behind, the fallback's rule). busy_reqs 0 = EVERY line opens light. Needs light_fallback (both decoders in hand,
    # the small one warmed). 0 = off (today).
    "light_head_chunks": 0, "busy_url": "", "busy_reqs": 1, "busy_poll_s": 0.25,
    # (4d, B-adaptive, opus 11-27: with her brain writing even the small decoder is about 1.0x real time, so a fixed light head
    # of 2 built no lead and the first full chunk came late) light_head_ahead_s > 0: after its light_head_chunks the line
    # goes back to the full decoder only when her brain is quiet or the next chunk is due at least light_head_ahead_s ahead;
    # else it stays light and asks again at the next chunk. 0 = back to full after light_head_chunks (fixed).
    "light_head_ahead_s": 0.0,
    # (way 2 C, opus 11-28: his live reading 01:31-01:35, every long line's VOICE job (39-47 s of sound made in 10-12 s)
    # slowed the full decoder to 1.17-1.23 s a chunk until the job ended; her brain was idle) light_hold_voice: on top of
    # the adaptive hand-back above, the full decoder takes over only once the line's voice has made all of its sound
    # (house-speak's /line/end with sound_s, the a2 prepared path) - while the voice job runs the line stays small. Never
    # longer than light_hold_voice_cap_s of drawn video from the light head's start (a line whose voice end is never said
    # still goes full). False = today (byte for byte).
    "light_hold_voice": False, "light_hold_voice_cap_s": 20.0,
    # (4e, opus 11-27: on his Wall the start error as aimed swung +56 / -28 frames on consecutive lines) two kinds of line
    # feed the start bias: "ready" (her sound waits for the drawing: the guess is pinned on the draw time) and "plain"
    # (it does not); one median over both over-corrects each kind with the other's error. loop_bias_by_kind keeps a
    # median per kind. Off = one median (today).
    "loop_bias_by_kind": False,
    # (e4 2026-11-29, the record gate of 1.0.23, read10 r41892-0-p3) THE FIRST PIECE'S HOLD: a queued piece promoted with
    # NO chunk drawn while the card is contested (the drawer's last chunk took first_piece_hold_busy_s or more per 1.12 s,
    # e.g. her brain writing on the same card) starts with one chunk of pictures in hand: /line/state reports its shown
    # pictures one chunk short (and "hold_s", which house-speak adds to its ready cap) until its SECOND chunk is drawn, never
    # longer than first_piece_hold_cap_s after the first is in hand. Logged "held_for_first_picture" (line, seconds).
    # The record's piece started with nothing in hand and fell 0.71 s behind while her brain wrote. False = today.
    "first_piece_hold": False, "first_piece_hold_cap_s": 1.2, "first_piece_hold_busy_s": 1.0,
    # (builder S for foreman ff, 2026-11-29, share DESIGN-20261129-wait-bridge-for-build-23.md R1) THE SIZED START: pre-check B's
    # piece 3 (17.9 s) went on air with ONE chunk in hand while her brain wrote, its chunks lost 1.21 s against the clock and
    # the slot let it go at 5.92 s. With sized_hold on, ANY prepared piece (fresh, queued and still "next", or promoted) that
    # starts on a contested card goes on air with 1 + N chunks in hand, N = ceil((est_s x sized_hold_k + sized_hold_margin_s)
    # / 1.12) in 1..sized_hold_max (est_s: house-speak's first feed, characters / 16.5, until the voice has said the whole
    # length). Contested = the first piece hold's test (the drawer's last chunk, within 3 s, took first_piece_hold_busy_s or
    # more) OR this line's own first shown chunk took sized_hold_light_busy_s or more on the light decoder (first_piece_hold_
    # busy_s on the full). /line/state reports its shown pictures N chunks short, "hold_s" (N x sized_hold_chunk_cap_s, the
    # hold's own cap from its first chunk, added to house-speak's ready cap) and "hold_wait_s" (the expected wait). Logged
    # "sized_hold" (line, n, est_s, why) and "held_for_pictures" (line, n, est_s, held_s, in_hand_s, why). It supersedes the
    # one-chunk first piece hold when both are on. False = today.
    "sized_hold": False, "sized_hold_k": 0.08, "sized_hold_margin_s": 0.3, "sized_hold_max": 3,
    "sized_hold_light_busy_s": 0.95, "sized_hold_chunk_cap_s": 1.4,
    # (b30 SENTENCE START, 12-19) A sentence never starts on a long silent stare. (1) the hold's cap counts from its start too: once the
    # first shown chunk is in hand the hold ends at N x cap + sized_hold_total_s after it BEGAN (0 = off: the cap counts from the first
    # shown chunk only, as before); (2) the forecast house-speak plans its clip on (/line/state hold_wait_s) uses the slowest of the
    # recent chunk times and the card's last (hold_forecast_worst; off = the median as before); a hold over its cap with no first chunk
    # yet says so (row hold_over_cap, /line/state hold_over_cap_s).
    "sized_hold_total_s": 1.5, "hold_forecast_worst": True,
    # (R1b) STAY LIGHT WHILE LIGHT IS SLOW: with a bigger lead the light head hands back to the FULL decoder at
    # light_head_ahead_s ahead, on a contested card (1.49 s chunks), and burns 0.37 s before the fallback pulls it back. With
    # light_stay on there is no hand-back while the line's last light chunk took light_stay_s or more. False = today.
    "light_stay": False, "light_stay_s": 0.95,
    # (R2) NO CARD FOR A DEAD LINE: the slot posts /line/let_go when it lets a line go; the service draws nothing more for
    # it (no chunk, no tail) and turns to the queued piece at once (pre-check B: piece 3 was drawn 15 s past its let-go while
    # piece 4 waited). Never a cancel: a cancel drops the queued piece too. A let-go for a line not on the air changes
    # nothing. False = /line/let_go answers and does nothing (today).
    "dead_line": False,
    # (builder S 11-29, candidate A's pre-check: the one stall the "own" case needed was skipped, "its first chunk is drawn:
    # its start is fixed") REDRAW FROM THE PLATE: with stall_redraw on, /line/recue {"redraw": true} also takes a PREPARED
    # piece whose first chunks are drawn: what it has is thrown away (logged "redraw": chunks, video and card seconds lost),
    # its start is re-cued (the stall's landing: listen-loop frame 0) and it is drawn again from there while the stall plays,
    # its sized hold armed again. Never a piece on the air (scheduled). False = today ("its start is fixed").
    "stall_redraw": False,
    # (b26 2026-12-04, PART F of the build-26 plan: HER FACE CATCHES UP WITHOUT A DROP TO TILES; share
    # RESULT-20261204-b26-face-catchup.md) His reading at size 512, 12:54:40-12:56 (r98740-0-p32 / p33 / p34): p33 went on
    # the air with 6.72 s of pictures in hand (chunks_ready 7), the drawer spent four chunks (4.7 s) on p34, p33's own chunks ran at 1.21-1.23 s per
    # 1.12 s and the player let it go to her tiles 13.8 s in. FOUR SWITCHES, EACH OFF = TODAY, none in the shipped defaults:
    # (F1) ahead_guard: no chunk of the NEXT piece while the piece on the air still has sound to draw and (a) has under
    #   ahead_guard_floor_s of pictures in hand (its next chunk's time minus now), or (b) the median of its own last
    #   ahead_guard_n chunks took as long as they last, or longer. Today's rule alone (two drawings of slack) let p34 in at
    #   7 s in hand while p33 was losing 0.1 s a chunk. Logged "ahead_guard" once a line (line, next, bank_s, why).
    "ahead_guard": False, "ahead_guard_floor_s": 3.36, "ahead_guard_n": 3,
    # (F2, "sooner") light_losing: the fallback's own trip-line is ONE chunk over light_behind_x x 1.12 = 1.232 s, and the
    #   full decoder at 512 takes 1.18-1.235 s: p32 tripped it at its 13th chunk by 0.003 s, p33 never did. With light_losing
    #   a piece on the air whose last light_losing_n chunks EACH took as long as they last or longer is "behind" as well; the
    #   fallback's own rule (a quiet moment, or its next chunk about to be late) then takes it to the small decoder. Logged
    #   "light_losing" once a line (line, ci, last_s, why).
    "light_losing": False, "light_losing_n": 3,
    # (F2, "kept") reply_light: once a piece went to the small decoder because it was behind (the "light_fallback" line),
    #   every later piece of the SAME reply is drawn on the small decoder from its first chunk to its last, its chunks
    #   drawn ahead beside the line on the air too, with no hand-back to the full decoder. THE SAME REPLY = the pieces
    #   queued one beside the other (each arrived while the one before was still heard: queued_ahead) under the same
    #   announced name r<boot>-<token> (the bridge's token moves only at a cut, so the name alone spans his whole
    #   conversation: p30 was her "Hey.", p32-p34 the reading). A piece that arrives with no line of hers on the air (his
    #   next turn) starts fresh (today's light head) and drops the mark. A line with no announced name is never grouped.
    #   Logged "reply_light_set" (line, reply) and "reply_light" once a line (line, reply, ci).
    "reply_light": False,
    # (the mismatch found in the same log) decoder_sync: a promoted piece's drawer state carries the decoder its FIRST
    #   chunk was drawn on (FlashHeadDrawer.snapshot), while light_now is the service's own belief; nobody reconciles them.
    #   p33's first chunk was drawn while p32 was still on the full decoder; p32 then fell back (light_now True); at p33's
    #   promotion the state put the FULL decoder back, the light head saw light_now already True and sent no switch: the
    #   log says "light_head" / "light_stay ... the light decoder is slow" over chunks drawn in 1.19-1.23 s on the full one,
    #   and the fallback (not self.light_now) could not fire for the rest of the reply. With decoder_sync the first job
    #   after a promotion always names the decoder the service believes ("use"), put on after the state is restored.
    "decoder_sync": False,
    # (b26 2026-12-05, HELD START FIXES; share RESULT-20261205-held-start-and-512.md, his reading r96778-1 14:07: the first
    # reading piece p5 waited 7.3 s for its pictures) THREE SWITCHES, EACH OFF = TODAY:
    # (H1) sized_hold_quiet: a sized hold's N is fixed when it is set, from a contested moment (p4's last chunk, 1.47 s while
    #   her brain wrote), and never lowered: p5 waited for 1 + 3 chunks though its own first chunks came in 0.91 / 0.93 s.
    #   With sized_hold_quiet, once a chunk finished AFTER the hold was set took under sized_hold_quiet_s (the card is quiet:
    #   the same lines the hold is set by, the light decoder's 0.95 s and the full decoder's 1.0 s, the lower of the two),
    #   N becomes at most sized_hold_quiet_n (1: one chunk of cushion, as the first piece hold; 0: the hold ends at its
    #   first shown chunk), and its cap with it. Logged "sized_hold_quiet" once (line, n_was, n, last_draw_s).
    # (12-07, his 'Why did you stop?' 02:48:10; job 14) a piece that arrives within decline_contested_s of a line the service DECLINED (the valve's
    #   'a piece too long for one breath' or the slow-drawing decline) counts as arriving on a contested card whatever the age of the last chunk (the
    #   decline itself spends the 3 s freshness: p5 asked 5.8 s after p4's last chunk, was not held, and spoke over the rest loop for 2.9 s). It then
    #   takes the existing sized hold: its SOUND waits for its pictures, capped, then as today. 0 = off (today's answers, byte for byte).
    "decline_contested_s": 10.0,
    "sized_hold_quiet": False, "sized_hold_quiet_n": 1, "sized_hold_quiet_s": 0.95,
    # (H1, 15:1x ruling, the relief-valve finding 2) with sized_hold_quiet ON, "contested" and "quiet" are measured against
    #   the chunk's OWN decoder at the service's face size: the line is sized_hold_quiet_s_<full|light>_<size> (the quiet
    #   draw time, the top of what his log shows on a quiet card) x sized_hold_quiet_margin. At 512 the FULL decoder takes
    #   1.16-1.22 s on a QUIET card, so the old 1.0 s line held every reading's first long piece 3 chunks for nothing
    #   (13:57 p3, 12-04 p24 / p32); the light decoder while her brain writes takes 1.44-1.48 s (14:07 p4), well over
    #   its line. A size or decoder with no dial keeps the old lines (first_piece_hold_busy_s / sized_hold_light_busy_s
    #   for contested, sized_hold_quiet_s for quiet). The decoder is the one the drawer drew that chunk with.
    "sized_hold_quiet_s_full_512": 1.22, "sized_hold_quiet_s_light_512": 0.96,
    "sized_hold_quiet_s_full_448": 0.91, "sized_hold_quiet_s_light_448": 0.70, "sized_hold_quiet_margin": 1.10,
    # (b30 12-19, VALVE HONEST) the Low rung's quiet times: NOT MEASURED on his card; the bench's 384 / 448 ratio (0.70: share RESULT-20261215-b29-defence-ladder-step1-bench.md,
    #   384 read between its 320 and 400 rows) on the 448 line above. A measured pair replaces them.
    "sized_hold_quiet_s_full_384": 0.64, "sized_hold_quiet_s_light_384": 0.49,
    # (b30 12-22, QUIET DIALS FOLLOW THE FAST DECODER) the quiet times of the FAST full decoder (fast_vae really in use), measured on his Wall 12-22 10:29-10:56 with the brain loaded
    #   and idle (medians). Read only through quiet_dial(); a hand-set value of the stock key still wins; fast off (HOUSE_FLASHHEAD_FAST_VAE=0) = the stock table above, byte for byte.
    #   NO fast value for 384: it was not measured, so 384 keeps the stock dial.
    "sized_hold_quiet_s_full_512_fast": 1.09, "sized_hold_quiet_s_light_512_fast": 0.95,
    "sized_hold_quiet_s_full_448_fast": 0.78, "sized_hold_quiet_s_light_448_fast": 0.60,
    # (b30 12-19, VALVE HONEST; HOUSE_FLASHHEAD_VALVE_HONEST, default 1; 0 = exactly before) the valve must read the drawing as it is under FULL FIRST: (1) a chunk is read against the quiet
    #   time of the SIZE it was drawn at (the table was always the top size's: a 448 chunk of 1.14 s read as the 512 decoder's quiet 1.22 and passed as 'keeps up'), and (2) no forecast on the
    #   light decoder's rate (valve_catchup assumed the loss-driven light route would catch up; FULL FIRST turned that route off, so a loss now has to be carried by the breath and the tiles).
    #   Only while full_first is on and full_first_light is off. House-speak's decision (its loaded / flag / breath rules) is untouched: it now sees the true rate.
    "valve_honest": True,
    # (H1b) sized_hold_brain (dark): her brain's own load page (busy_url, SGLang GET /v1/loads, read only, its own thread)
    #   as the "writing" signal. With a fresh answer of 1 or more requests the line drops to the quiet draw time itself
    #   (no margin: a chunk between 1.22 and 1.34 s on full at 512 counts while she writes); no fresh answer = the
    #   chunk-time line alone.
    "sized_hold_brain": False,
    # (H2) prime_idle_only: the idle quiet-lead prime is checked BEFORE a waiting next piece is promoted, so when the line
    #   on the air ends with a piece queued beside it the drawer first draws a prime nobody uses (that piece starts warm, or
    #   from its own drawn state) and only then promotes it: one chunk (1.27 s in r96778-1, 0.9-1.2 s at every such
    #   promotion in his log) between "line_done" and "next_line_promoted". With prime_idle_only no prime while a next piece
    #   waits. Every prime is logged ("prime_quiet_lead"), switch or not.
    "prime_idle_only": False,
    # (H4) reply_light_heard: reply_light groups a piece with the reply that fell behind only when it was queued BESIDE a
    #   piece of it; p6 arrived 1.72 s after p5's sound ended (house-speak runs a reply's pieces one after the other), so it
    #   came as a new line, the mark was dropped, and p6 went back to the full decoder and fell behind again. With
    #   reply_light_heard a new line of the MARKED reply that arrives within reply_light_gap_s of the end of the sound of
    #   the line before it, of the same reply, counts as beside it. His next turn (he speaks, the wait for his end, her
    #   brain) does not come that soon. Logged "reply_light_heard" (line, beside, gap_s).
    "reply_light_heard": False, "reply_light_gap_s": 2.5,
    # (b26 2026-12-05, fault A of his load test 17:23-17:27, reply r6534-0) ttl_after_sound: THE PIECE DRAWN AHEAD IS KEPT
    #   UNTIL THE SOUND BEFORE IT HAS PLAYED. p5 (42 s) was let go at 9.3 s; p6 was promoted beside it at 17:24:27.874 and
    #   drawn 8 chunks ahead, then dropped at 17:24:57.878 "prepared and never scheduled" (prepare_ttl_s 30 counted from its
    #   promotion) while p5's sound still ran to 17:25:00.4; its sound then came unnamed, 0 pictures, tiles for all 39 s.
    #   With ttl_after_sound a promoted piece's prepare_ttl_s counts from the END OF THE SOUND of the line before it (that
    #   line's wall end, read at the check; its queued aim minus queue_gap_s as the floor when the line was let go early),
    #   after a let-go promotion as after any other. Logged once: "ttl_after_sound" (line, after, born_s, from). False = today.
    "ttl_after_sound": False,
    # (b26 2026-12-05, THE RELIEF VALVE phase 1; share DESIGN-20261205-relief-valve.md, lib/relief_valve.py) relief_valve
    #   (HOUSE_RELIEF_VALVE, default off = today, byte for byte): /line/state carries "valve" (the decoder that will draw
    #   the piece, its quiet rate at this face size, the recent rates, her brain writing or not, the bank the service can
    #   keep) for house-speak's one decision at the piece's open; POST /line/valve {line, ahead_s} lets a held piece under
    #   the valve's hold be drawn ahead to ahead_s of shown pictures (never past lead_cap_s).
    "relief_valve": False,
    # (b26 12-05, the foreman's ruling 2: "retry the drawn head when the card is free") valve_brain
    #   (HOUSE_FLASHHEAD_VALVE_BRAIN, needs relief_valve and busy_url; default off = today): the valve reads her brain's load
    #   page (busy_url, SGLang GET /v1/loads, read only, its own thread) ONLY while a line is on the air or queued (never
    #   while she is idle, so the brain's scheduler sleeps); the last measured chunk rates stand while the page shows
    #   requests and for VALVE_BRAIN_QUIET_S after it goes quiet, then the quiet rate; after VALVE_TILES_RETRY_S with
    #   nothing drawn, one retry anyway. H1b (sized_hold_brain) and the light head do not read this poll.
    "valve_brain": False,
    # (b26 E3 fix 2, the foreman 12-05 evening) valve_catchup (HOUSE_FLASHHEAD_VALVE_CATCHUP, default on; read only with
    #   relief_valve): the valve forecasts with the rate of the service's OWN catch-up. Where the light decoder is loaded
    #   (light_fallback) and light_losing takes it again when the full one loses ground, a piece is forecast on the LIGHT
    #   decoder's quiet rate (setting C in quiet keeps up by itself: the light head, then full, then light again when it
    #   loses); the measured chunk rates are read against the quiet rate of the decoder that drew each one, so they take
    #   over only when the card is really slower (10 % over). "full" only where the service cannot go light. 0 = the E2
    #   forecast (the decoder the service is on now, raw chunk rates).
    "valve_catchup": True,
    # (b26 E4, the foreman 12-05 22:xx, arm 2 held) three more parts of the valve, each its own switch:
    #   valve_held (HOUSE_FLASHHEAD_VALVE_HELD, default on, read only with valve_brain): her brain's load page is read while
    #     the service holds ANY piece that has not finished on the air, a promoted piece not yet scheduled included (before:
    #     only a queued piece or one on the air), so the load stays fresh and the stand rule works as written; idle = no read;
    #   valve_own (HOUSE_FLASHHEAD_VALVE_OWN, default on): while the stand rule holds, a piece's OWN chunks drawn ahead are
    #     the first evidence for its forecast (two or more of them), before the line's last four;
    #   valve_margin (HOUSE_FLASHHEAD_VALVE_MARGIN, default 0.05; 0 = off): a MEASURED rate over 1.0 is reported so that the
    #     piece fits only with that share of its length to spare (S x 1.05 <= bank / (1 - 1/rho)); the quiet rate is not changed.
    "valve_held": True, "valve_own": True, "valve_margin": 0.05,
    # (b26 12-06, THE SERVICE ROAD; share DIAGNOSIS-20261206-periods-idle-card.md, sections 0, 3 and 5) every piece closes
    #   with TWO quiet tail chunks (loop_tail_chunks) and a half-empty last chunk: 3.6 s of card per sentence that nobody
    #   hears, paid again at every piece under load. Three switches, each default off (= today, byte for byte), each read
    #   only with relief_valve and ONLY for a piece house-speak marked with POST /line/valve {line, pause: true} (a planned
    #   pause follows it at once; a quiet piece is never marked):
    #   valve_no_tail (HOUSE_FLASHHEAD_VALVE_NO_TAIL): no quiet tail chunks for a marked piece (its line_end_at follows);
    #   valve_promote_early (HOUSE_FLASHHEAD_VALVE_PROMOTE_EARLY): the next piece is promoted the moment the marked piece's
    #     last chunk that holds sound is drawn, its tail chunks (if any are still owed) are given up;
    #   valve_skip_empty (HOUSE_FLASHHEAD_VALVE_SKIP_EMPTY, with valve_skip_empty_s, default 0.3): a marked piece's LAST chunk
    #     is not drawn when it holds under valve_skip_empty_s of sound (never a piece's only chunk); no tail then either.
    # (b26 END-OF-LINE PICTURES, 12-06; HOUSE_FLASHHEAD_KEEP_DONE_PICTURES, default off = today): a finished line's pictures stay
    #   servable (GET /pictures?line=) for keep_done_s after the next line takes its place. Cause (bench 12-06 a1 p5 / p21, a2's four
    #   skips): with no tail (or a skipped last chunk) line_done and the next piece's promotion happen in the same instant as the
    #   last chunk is stored, `pictures_after` answers only for the line in hand, and the player (polling every 0.04 s) never fetches
    #   that chunk: 0.16-1.4 s of the sentence's end goes to tiles. Not on any other path: a line that drew tails stayed in hand 1.4 s.
    "keep_done_pictures": False, "keep_done_s": 30.0,
    "valve_no_tail": False, "valve_promote_early": False, "valve_skip_empty": False, "valve_skip_empty_s": 0.3,
    # (b26 PAUSE TRIGGER, 12-06; HOUSE_RELIEF_VALVE_TRIGGER, needs relief_valve; default off = today): the service keeps the FLAG that
    #   tells house-speak when she must take one long breath: up when the median of the last 5 chunks' rates is over 1.10 x the quiet
    #   rate (and over 1.0) AND the bank in hand is under 3.4 s; down when the bank is back at 8 s or the load is gone. Published in
    #   the valve record's "trigger" (flag, bank_s, rho_med). Dials: HOUSE_RELIEF_VALVE_TRIGGER_N / _LOW_S / _HIGH_S / _UP_RHO / _DOWN_RHO.
    "valve_trigger": False,
    # (b26 t3, cb's rule; HOUSE_RELIEF_VALVE_TRIGGER_OPEN, needs valve_trigger): the service keeps ONE state, `slow` (the median), and the breath's tail is
    # decided by a FORECAST of the bank at the next piece's open, never by the flag. Default off = t2.
    "valve_trigger_open": False,
    # (b26 BREATH TAIL, cb 12-06; HOUSE_FLASHHEAD_VALVE_BREATH_TAIL, needs valve_no_tail): a piece a BREATH follows keeps ONE quiet tail
    #   chunk (the service road drops both for a plain pause) and its B2 end cue aims at the still of the frame the breath's first
    #   clip STARTS on (breath_start_frame, HOUSE_FLASHHEAD_BREATH_START_FRAME, default 0 = the plate's frame 0, where every pause
    #   clip starts and ends), so the clip begins where the drawn head ends. A talk-straight-on join keeps no tail.
    "valve_breath_tail": False, "breath_start_frame": 0,
    # (b29 12-15, THE SIZE RUNGS; lib/size_rungs.py; HOUSE_FLASHHEAD_SIZE_RUNGS, default OFF until the live drill) the drawer holds one warm view per size
    #   (the configured size, then the menu's smaller sizes) and a piece starts on the rung the ladder picks: down one rung when the last piece lost even on the
    #   light decoder or her brain is busy, up after it kept up. Never inside a piece. Off = one size, as before.
    "size_rungs": False,
    # (b30 12-19, FULL FIRST; HOUSE_FLASHHEAD_FULL_FIRST, default ON; 0 = exactly before) his ruling 12-18: the ladder is full size -> 448 (never lower) -> time-buying clips ->
    #   tiles -> the plain film; the small decoder is not a rung of his, and on the 12-19 06:44 line it stilled her eyes and head (share FINDING-20261219-still-eyes-and-head.md).
    #   A) a piece that loses ground on the FULL decoder at a size above the ladder's lowest rung is marked ("size_before_light"): a size can never change inside a piece (the
    #   carried motion is size-shaped), so THIS piece goes light as before, and the NEXT piece of the reply starts one rung down on the FULL decoder (not kept light by reply_light).
    #   (12-19, his rulings 'let callbacks be silent', 'even tiles look better than freeze face') under FULL FIRST the loss-driven light route (light_losing / light_fallback / reply_light) is
    #   OFF unless full_first_light is 1: the levels are full size -> 448 on the full decoder -> silent pause clips (relief valve) -> his tiles -> her plain film. The 2-chunk light head is untouched.
    #   B) with full_first_light 1 only: a piece on the light decoder because of a loss goes back to the FULL decoder ("light_hand_back", once a piece) when the pictures in hand cover the full decoder's own
    #   loss over hand_back_horizon chunks plus hand_back_margin_s (and are at least hand_back_bank_s); and after it, a slow chunk does not send it light again while 
    #   hand_back_floor_s of pictures are in hand. Needs light_fallback.
    "full_first": True, "full_first_light": False, "hand_back_bank_s": 4.0, "hand_back_horizon": 20, "hand_back_margin_s": 2.0, "hand_back_floor_s": 2.0, "hand_back_evidence_s": 120.0,
    # (b30 12-22, FULL DECODER SPEED; lib/flashhead_fast_vae.py):
    #   gpu_u8_bgr (HOUSE_FLASHHEAD_GPU_U8_BGR, default ON): pixel-exact GPU uint8 + BGR export, 4 JPEG workers on the
    #     service's own pinned cores, and a float32 NumPy audio ring buffer (0 = stock deque + float32 transfer + 1 worker).
    #   fast_vae (HOUSE_FLASHHEAD_FAST_VAE, default ON after 12-22 visual pass): static-graph hybrid_4chunk WanVAE
    #     decoder + full-tensor encoder, native spatial padding, channels_last_3d, cudnn.benchmark, torch.compile(fullgraph),
    #     and exact head slice; every ladder shape is warmed at start, and any unseen shape or runtime error falls back to
    #     the eager stock decoder for that chunk (0 = stock decoder byte for byte).
    "gpu_u8_bgr": True, "fast_vae": True,
    "stored_no_step": True,
    "think_gate": False, "think_cap_s": 8.0, "think_file": "",        # "slower than it lasts" with a margin: normal first chunks reach 1.15 s, busy ones 1.38+
}
FIRST_PIECE_HOLD_FRESH_S = 3.0     # (e4 11-29, 77's review) the slow chunk that marks the card contested ended this recently
ENV_KEYS = {"full_first": "HOUSE_FLASHHEAD_FULL_FIRST", "valve_honest": "HOUSE_FLASHHEAD_VALVE_HONEST", "full_first_light": "HOUSE_FLASHHEAD_FULL_FIRST_LIGHT", "hand_back_bank_s": "HOUSE_FLASHHEAD_HAND_BACK_BANK_S", "hand_back_horizon": "HOUSE_FLASHHEAD_HAND_BACK_HORIZON",
            "hand_back_margin_s": "HOUSE_FLASHHEAD_HAND_BACK_MARGIN_S", "hand_back_floor_s": "HOUSE_FLASHHEAD_HAND_BACK_FLOOR_S",
            "size_rungs": "HOUSE_FLASHHEAD_SIZE_RUNGS", "repo": "HOUSE_FLASHHEAD_REPO", "ckpt_dir": "HOUSE_FLASHHEAD_CKPT", "wav2vec_dir": "HOUSE_FLASHHEAD_WAV2VEC",
            "library": "HOUSE_FLASHHEAD_LIBRARY", "port": "HOUSE_FLASHHEAD_PORT", "work_dir": "HOUSE_FLASHHEAD_WORK",
            "tiny_decoder": "HOUSE_FLASHHEAD_TINY", "tiny_lead_in_full": "HOUSE_FLASHHEAD_TINY_LEAD_IN",
            "squeeze": "HOUSE_FLASHHEAD_SQUEEZE", "rope_real": "HOUSE_FLASHHEAD_ROPE_REAL",
            "quiet_lead_chunks": "HOUSE_FLASHHEAD_QUIET_LEAD", "prime_quiet_lead": "HOUSE_FLASHHEAD_PRIME_LEAD",
            "join_lines": "HOUSE_FLASHHEAD_JOIN", "decline_slow_s": "HOUSE_FLASHHEAD_DECLINE_SLOW_S",
            "decoder_start": "HOUSE_FLASHHEAD_DECODER_START", "light_fallback": "HOUSE_FLASHHEAD_LIGHT_FALLBACK",
            "loop_anchors": "HOUSE_FLASHHEAD_LOOP_ANCHORS", "think_gate": "HOUSE_FLASHHEAD_THINK_GATE",
            "loop_no_lead": "HOUSE_FLASHHEAD_LOOP_NO_LEAD",
            "think_file": "HOUSE_FLASHHEAD_THINK_FILE", "busy_until_heard": "HOUSE_FLASHHEAD_BUSY_UNTIL_HEARD",
            "join_first_only": "HOUSE_FLASHHEAD_JOIN_FIRST_ONLY",
            "loop_key_match": "HOUSE_FLASHHEAD_LOOP_KEY_MATCH", "prepare_next": "HOUSE_FLASHHEAD_PREPARE_NEXT", "queued_ahead": "HOUSE_FLASHHEAD_QUEUED_AHEAD",
            "light_head_chunks": "HOUSE_FLASHHEAD_LIGHT_HEAD", "busy_url": "HOUSE_FLASHHEAD_BUSY_URL",
            "busy_reqs": "HOUSE_FLASHHEAD_BUSY_REQS", "loop_bias_by_kind": "HOUSE_FLASHHEAD_LOOP_BIAS_BY_KIND",
            "light_hold_voice": "HOUSE_FLASHHEAD_LIGHT_HOLD_VOICE", "first_piece_hold": "HOUSE_FLASHHEAD_FIRST_PIECE_HOLD",
            "sized_hold": "HOUSE_FLASHHEAD_SIZED_HOLD", "light_stay": "HOUSE_FLASHHEAD_LIGHT_STAY",
            "dead_line": "HOUSE_FLASHHEAD_DEAD_LINE", "stall_redraw": "HOUSE_FLASHHEAD_STALL_REDRAW",
            "warm_start": "HOUSE_FLASHHEAD_WARM_START",
            "ahead_guard": "HOUSE_FLASHHEAD_AHEAD_GUARD", "ahead_guard_floor_s": "HOUSE_FLASHHEAD_AHEAD_GUARD_FLOOR_S",
            "light_losing": "HOUSE_FLASHHEAD_LIGHT_LOSING", "reply_light": "HOUSE_FLASHHEAD_REPLY_LIGHT",
            "decoder_sync": "HOUSE_FLASHHEAD_DECODER_SYNC",
            "sized_hold_quiet": "HOUSE_FLASHHEAD_SIZED_HOLD_QUIET",
            "sized_hold_total_s": "HOUSE_FLASHHEAD_SIZED_HOLD_TOTAL_S", "hold_forecast_worst": "HOUSE_FLASHHEAD_HOLD_FORECAST_WORST",
            "decline_contested_s": "HOUSE_FLASHHEAD_DECLINE_CONTESTED_S",
            "sized_hold_brain": "HOUSE_FLASHHEAD_SIZED_HOLD_BRAIN", "prime_idle_only": "HOUSE_FLASHHEAD_PRIME_IDLE_ONLY",
            "reply_light_heard": "HOUSE_FLASHHEAD_REPLY_LIGHT_HEARD",
            "ttl_after_sound": "HOUSE_FLASHHEAD_TTL_AFTER_SOUND",
            "relief_valve": "HOUSE_RELIEF_VALVE",
            "valve_brain": "HOUSE_FLASHHEAD_VALVE_BRAIN", "valve_catchup": "HOUSE_FLASHHEAD_VALVE_CATCHUP",
            "valve_held": "HOUSE_FLASHHEAD_VALVE_HELD", "valve_own": "HOUSE_FLASHHEAD_VALVE_OWN",
            "valve_margin": "HOUSE_FLASHHEAD_VALVE_MARGIN",
            "keep_done_pictures": "HOUSE_FLASHHEAD_KEEP_DONE_PICTURES",
            "valve_trigger": "HOUSE_RELIEF_VALVE_TRIGGER", "valve_trigger_open": "HOUSE_RELIEF_VALVE_TRIGGER_OPEN", "valve_breath_tail": "HOUSE_FLASHHEAD_VALVE_BREATH_TAIL", "breath_start_frame": "HOUSE_FLASHHEAD_BREATH_START_FRAME", "valve_no_tail": "HOUSE_FLASHHEAD_VALVE_NO_TAIL", "valve_promote_early": "HOUSE_FLASHHEAD_VALVE_PROMOTE_EARLY",
            "valve_skip_empty": "HOUSE_FLASHHEAD_VALVE_SKIP_EMPTY", "valve_skip_empty_s": "HOUSE_FLASHHEAD_VALVE_SKIP_EMPTY_S",
            "gpu_u8_bgr": "HOUSE_FLASHHEAD_GPU_U8_BGR", "fast_vae": "HOUSE_FLASHHEAD_FAST_VAE",
            "stored_no_step": "HOUSE_FLASHHEAD_STORED_NO_STEP"}
INT_KEYS = ("port", "tiny_lead_in_full", "quiet_lead_chunks", "light_head_chunks", "busy_reqs", "breath_start_frame")
BOOL_KEYS = ("valve_honest", "full_first", "full_first_light", "size_rungs", "rope_real", "prime_quiet_lead", "join_lines", "light_fallback", "loop_anchors", "think_gate", "loop_no_lead",
             "busy_until_heard", "join_first_only", "loop_key_match", "prepare_next", "loop_bias_by_kind",
             "light_hold_voice", "queued_ahead", "first_piece_hold", "sized_hold", "light_stay", "dead_line", "stall_redraw", "warm_start",
             "ahead_guard", "light_losing", "reply_light", "decoder_sync",
             "sized_hold_quiet", "hold_forecast_worst", "prime_idle_only", "reply_light_heard", "sized_hold_brain", "ttl_after_sound", "relief_valve", "valve_brain", "valve_catchup", "valve_held", "valve_own",
             "valve_no_tail", "valve_promote_early", "valve_skip_empty", "valve_trigger", "valve_trigger_open", "valve_breath_tail", "keep_done_pictures",
             "gpu_u8_bgr", "fast_vae", "stored_no_step")
REPLY_NAME = re.compile(r"^(r[a-z]*\d+(?:-\d+)?)-p\d+(?:-s\d+)?$")


def reply_key(line) -> str | None:
    """(b26, reply_light) The reply a piece belongs to, from the name the bridge gave it for life (EAR_BRIDGE_ANNOUNCED):
    r<boot>-<token>-p<order>, house-speak's own split of a piece -s<n>, the web reader's rw<id>-p<n>. None for any other
    name (prep-..., stored:..., a bare time stamp): such a line is never grouped with another."""
    m = REPLY_NAME.match(str(line or ""))
    return m.group(1) if m else None
CANCEL_TOMBSTONE_S = 5.0          # (dead_line) a cancelled line's late rows are dropped this long, never a line again
RECUE_PIN_S = 0.8                  # (S4) how long a /line/recue pin keeps a line's first chunk back while the stall is asked
SQUEEZES = ("off", "mxfp8", "nvfp4mid")
# nvfp4mid (af's arm, 2026-11-24): NVFP4 on blocks 4-25 (the middle), MXFP8 on the first and last four, which keep her
# look (NVFP4 on all 30 shifted her skin tone): about 8 % faster than MXFP8 in af's runner; not yet in the Wall frame
SQUEEZE_MID = r"^blocks\.([4-9]|1\d|2[0-5])\."
# the 30 blocks' big Linear layers (run_quant.py's "blocks" scope; a layer under 1024 wide stays bf16)
SQUEEZE_PATTERN = r"^blocks\.\d+\.(self_attn\.[qkvo]|cross_attn\.[qo]|ffn\.[02])$"


def _size_rungs_mod():
    """lib/size_rungs.py (pure arithmetic), found beside this file's own repo."""
    lib = str(Path(__file__).resolve().parents[1] / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import size_rungs  # noqa: PLC0415
    return size_rungs


def _relief_valve_mod():
    """lib/relief_valve.py (pure arithmetic: the valve's own decision), found beside this file's own repo."""
    lib = str(Path(__file__).resolve().parents[1] / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import relief_valve  # noqa: PLC0415
    return relief_valve


def quiet_dial(cfg, dec: str, size, fast: bool):
    """(b30 12-22) the ONE reader of the quiet-time dials sized_hold_quiet_s_<dec>_<size>. A cfg value that differs from the stock default wins (a hand-set dial);
    else, with the fast decoder really in use and a `_fast` dial for (dec, size), that; else the stock dial; else None."""
    key = "sized_hold_quiet_s_%s_%d" % (dec, int(size))
    v = (cfg or {}).get(key)
    if v is not None and v != DEFAULTS.get(key):
        return float(v) if float(v) > 0 else None             # hand-set; 0 = no dial for this size (the old lines), as before
    if fast:
        f = DEFAULTS.get(key + "_fast")
        if f is not None and float(f) > 0:
            return float(f)
    if v is not None and float(v) > 0:
        return float(v)
    d = DEFAULTS.get(key)
    return float(d) if d else None


def _fast_vae_mod():
    """lib/flashhead_fast_vae.py, found beside this file's own repo."""
    lib = str(Path(__file__).resolve().parents[1] / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import flashhead_fast_vae  # noqa: PLC0415
    return flashhead_fast_vae


def say(event: str, **kv) -> None:
    """One plain log line: what happened, then the details."""
    print(json.dumps({"t": round(time.time(), 3), "svc": "flashhead", "event": event, **kv}), flush=True)


# ---- config -------------------------------------------------------------------------------------------------------------

def load_config(path: str | None = None, env: dict | None = None) -> dict:
    e = os.environ if env is None else env
    cfg = dict(DEFAULTS)
    p = path or e.get("HOUSE_FLASHHEAD_CONFIG") or str(HERE.parent / "config" / "house-flashhead.json")
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        if isinstance(d, dict):
            cfg.update({k: v for k, v in d.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    for k, key in ENV_KEYS.items():
        v = str(e.get(key) or "").strip()
        if v:
            cfg[k] = int(v) if k in INT_KEYS else (v.lower() in ("1", "true", "on", "yes")) if k in BOOL_KEYS else v
    for k in BOOL_KEYS:
        if isinstance(cfg.get(k), str):
            cfg[k] = cfg[k].strip().lower() in ("1", "true", "on", "yes")
    cfg["config_file"] = p
    return cfg


def choose_squeeze(cfg: dict, have_torchao: bool) -> tuple[str, str]:
    """("off" | "mxfp8", plain note). Anything not offered, or no torchao in this environment, = off, said plainly."""
    want = str(cfg.get("squeeze") or "off").strip().lower()
    if want in ("", "off", "none", "0"):
        return "off", "no squeeze: the drawing blocks in bf16 as shipped"
    if want not in SQUEEZES:
        return "off", "no squeeze: %r is not offered (only %s)" % (want, " | ".join(SQUEEZES))
    if not have_torchao:
        return "off", ("no squeeze: this environment has no torchao (the faster base needs PyTorch 2.10+ on CUDA 13 with "
                       "torchao); the drawing blocks stay bf16")
    if want == "nvfp4mid":
        return want, "blocks 4-25 in NVFP4, the first and last four in MXFP8 (af's mixed arm)"
    return want, "the 30 drawing blocks' big Linear layers in MXFP8 (the faster base)"


def squeeze_mid(fqn: str) -> bool:
    """Is this layer in the middle blocks (4-25) that nvfp4mid puts in NVFP4?"""
    import re  # noqa: PLC0415
    return re.match(SQUEEZE_MID, fqn) is not None


def squeeze_filter(fqn: str, in_features: int, out_features: int) -> bool:
    """Which Linear layers the squeeze takes: the blocks' attention and feed-forward, 1024 wide or more."""
    import re  # noqa: PLC0415
    return re.match(SQUEEZE_PATTERN, fqn) is not None and min(in_features, out_features) >= 1024


def missing_paths(cfg: dict) -> list[str]:
    """What the config does not point at, in plain words ([] = all there)."""
    out = []
    for k, what in (("repo", "FlashHead's code folder"), ("ckpt_dir", "FlashHead's weights folder"),
                    ("wav2vec_dir", "the wav2vec sound model folder"), ("library", "her library folder")):
        v = str(cfg.get(k) or "")
        if not v:
            out.append("%s is not set (config key %s or %s)" % (what, k, ENV_KEYS[k]))
        elif not Path(v).is_dir():
            out.append("%s is not there: %s" % (what, v))
    return out


def library_box(library: str) -> dict | None:
    """<library>/flashhead.json: {"head_box": [x, y, w, h], "frame_wh": [W, H], "still": "anchor.png"}."""
    try:
        d = json.loads((Path(library) / "flashhead.json").read_text(encoding="utf-8"))
        box = [int(round(float(v))) for v in d["head_box"][:4]]
        fwh = d.get("frame_wh")
        fwh = [int(fwh[0]), int(fwh[1])] if fwh and len(fwh) == 2 else None
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None
    if len(box) != 4 or box[2] < 8 or box[3] < 8:
        return None
    out = {"head_box": box, "frame_wh": fwh, "still": str(Path(library) / str(d.get("still") or "anchor.png"))}
    an = d.get("anchors")
    if isinstance(an, dict) and an:
        # THE ANCHOR SET (the face card's): named full-frame stills in the library, cut at the same box, loaded once
        out["anchors"] = {str(k): str(Path(library) / str(v)) for k, v in an.items() if str(k) != "base" and v}
    la = d.get("loop_anchors")
    if isinstance(la, dict) and la.get("loop"):
        out["anchor_loop"] = str(la["loop"])          # (cause D) the film the ro / pl anchors are frames of
    # (cause D) a set per film: the first film's names "ro008", every other film's "<film>-ro008"
    sets = {film_key(la["loop"]): ""} if isinstance(la, dict) and la.get("loop") else {}
    for film, rec in (d.get("loop_anchor_sets") or {}).items() if isinstance(d.get("loop_anchor_sets"), dict) else []:
        if isinstance(rec, dict) and isinstance(rec.get("prefix"), str) and rec["prefix"]:
            sets[film_key(film)] = rec["prefix"]
    if sets:
        out["anchor_sets"] = sets
    if pose_set_on():
        ps = pose_sets_of(d, library)
        if ps:
            out["pose_sets"] = ps
    return out


# THE POSE SET (build 29, dark: CRISSA_FLASHHEAD_POSE_SET=1; share RESULT-20261213-b29-drawn-head-in-the-pose.md). A library may name, in
# flashhead.json, a set of films filmed in another pose (the hug-knees casual pose) that has its OWN head square and its OWN fitted still:
#   "pose_sets": {"knees": {"films": [loops], "no_paste": [slides], "head_box": [x, y, w, h], "frame_wh": [W, H], "still": "x.png"}}
# The still joins the anchors as the anchor "pose<name>" (cut at the SET's box, encoded once at start like every anchor) and a line that
# starts while one of the set's films is on the glass starts from it. Off (the default) = nothing here is read: flashhead.json's block is ignored.
def pose_set_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_FLASHHEAD_POSE_SET", "0")).strip().lower() in ("1", "true", "yes", "on")


def pose_anchor_name(name: str) -> str:
    return "pose" + re.sub(r"[^a-z0-9]", "", str(name).lower())


def pose_sets_of(d: dict, library) -> dict:
    """{set name: {"anchor", "films" (film keys), "head_box", "frame_wh", "still" (path)}} from a flashhead.json record; bad sets are left out."""
    out: dict = {}
    raw = d.get("pose_sets") if isinstance(d, dict) else None
    for name, rec in (raw.items() if isinstance(raw, dict) else []):
        try:
            box = [int(round(float(v))) for v in rec["head_box"][:4]]
            still = str(rec["still"])
            films = [film_key(f) for f in rec.get("films") or [] if str(f).strip()]
        except (KeyError, TypeError, ValueError, IndexError, AttributeError):
            continue
        if len(box) != 4 or box[2] < 8 or box[3] < 8 or not films or not still or pose_anchor_name(name) == "pose":
            continue
        fwh = rec.get("frame_wh")
        out[str(name)] = {"anchor": pose_anchor_name(name), "films": films, "head_box": box,
                          "frame_wh": [int(fwh[0]), int(fwh[1])] if isinstance(fwh, list) and len(fwh) == 2 else None,
                          "still": str(Path(library) / still)}
        wu = film_key(rec.get("way_up")) if isinstance(rec.get("way_up"), str) else ""     # (12-14) the film whose end the pose loop follows: a line fed over it starts from the pose still
        if wu:
            out[str(name)]["way_up"] = wu
    return out


def film_key(x) -> str:
    """One film's name either way: a loop clock's key ("v2-listen-door") or a library's loop ("clip-v2-listen-door")."""
    x = str(x or "").strip()
    return x[len("clip-"):] if x.startswith("clip-") else x


def same_film(a, b) -> bool:
    """A loop clock's key ("v2-listen-door") and a library's loop name ("clip-v2-listen-door") name the same film."""
    return bool(film_key(a)) and film_key(a) == film_key(b)


def cut_still(img: np.ndarray, box, size: int) -> np.ndarray:
    """The head area of the library's still, at the model's size (size x size)."""
    import cv2  # noqa: PLC0415
    x, y, w, h = [int(v) for v in box]
    H, W = img.shape[:2]
    if x < 0 or y < 0 or x + w > W or y + h > H:
        raise ValueError("the head box %s does not fit the still (%dx%d)" % (list(box), W, H))
    crop = img[y:y + h, x:x + w]
    interp = cv2.INTER_AREA if w > size else cv2.INTER_LANCZOS4
    return cv2.resize(crop, (int(size), int(size)), interpolation=interp)


# ---- the start gate (the voice service's, same terms) --------------------------------------------------------------------

def room(free_now: int, own: int, cfg: dict) -> tuple[bool, str]:
    """Init reads nvidia-smi's free memory before the service starts; torch can only ask once its own CUDA context is
    on the card, so that context is added back. Returns (enough, plain reason). `cfg` is the route's (card_cfg)."""
    need = float(cfg["vram_cap_gb"]) + float(cfg["headroom_gb"])
    free = (free_now + own) / GiB
    route = cfg.get("route_words") or ""
    why = ("%.2f GiB of card memory free as Init counts it (%.2f after this process's own %.2f); the drawn head needs "
           "%.1f (vram_cap_gb %s + headroom_gb %s)%s" % (free, free_now / GiB, own / GiB, need, cfg["vram_cap_gb"],
                                                        cfg["headroom_gb"], (" " + route) if route else ""))
    return free >= need, why


ROOM_LOOK_S = 15.0        # (b28) how often the service looks again at the card while it waits for room


def wait_for_room_on(env: dict | None = None) -> bool:
    """(b28) HOUSE_FLASHHEAD_WAIT_FOR_ROOM, default 1: with too little free card memory at start the service stays up, says
    why in /health and looks again every ROOM_LOOK_S seconds. 0 = the old way (say 'refused', exit 3; the unit restarts)."""
    return _switch_on(env, "HOUSE_FLASHHEAD_WAIT_FOR_ROOM")


def wait_for_room(check, status: dict, sleep=time.sleep, interval: float = ROOM_LOOK_S, max_looks: int | None = None,
                  on_look=None) -> tuple[bool, str]:
    """Look at the card until `check()` -> (enough, plain reason) says there is room. `status` (shared with the waiting
    /health page) carries the latest reason. A brain that started first left 6.75 GB and the unit restarted 132 times: this
    waits instead. `max_looks` only bounds a test. Returns (ok, last reason)."""
    looks = 0
    while True:
        ok, why = check()
        status["why"] = "waiting for card memory: only " + why if not ok else ""
        status["looks"] = looks = looks + 1
        if on_look is not None:
            on_look(ok, why, looks)
        if ok:
            return True, why
        if max_looks is not None and looks >= max_looks:
            return False, why
        sleep(interval)


def start_waiting_page(host: str, port: int, status: dict):
    """A tiny loopback server for the wait: /health says ready false and why; everything else says not ready (503)."""
    class H(BaseHTTPRequestHandler):
        def _send(self, code, obj):
            data = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if urlparse(self.path).path == "/health":
                return self._send(200, {"ok": True, "ready": False, "why": status.get("why", ""), "waiting_for_room": True,
                                        "looks": status.get("looks", 0)})
            return self._send(503, {"ok": False, "ready": False, "why": status.get("why", "")})

        do_POST = do_GET  # noqa: N815

        def log_message(self, *a):  # noqa: D401
            return

    srv = ThreadingHTTPServer((host, int(port)), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def choose_decoder(cfg: dict) -> tuple[str, int, str]:
    """("small" | "full", K, plain note). The small decoder only when its weights file and its taehv.py beside it are
    there; anything else = the full decoder, said in plain words (her mouth never depends on an optional file)."""
    path = str(cfg.get("tiny_decoder") or "").strip()
    if not path:
        return "full", 0, "the full decoder (no small decoder is set)"
    w = Path(path)
    if not w.is_file():
        return "full", 0, "the full decoder: the small decoder's weights are not at %s" % w
    if not (w.parent / "taehv.py").is_file():
        return "full", 0, "the full decoder: the small decoder's code (taehv.py) is not beside %s" % w
    try:
        k = int(cfg.get("tiny_lead_in_full", 3))
    except (TypeError, ValueError):
        k = 3
    if k <= 0:
        return "small", 0, ("the small decoder alone, its own lead-in: THE SPECKLING SETTING (her skin speckles more and "
                            "more through a line); for tests only")
    return "small", k, "the small decoder for the pictures shown, the full decoder for the last %d latent frames (the lead-in)" % k


def warm_fallback(cfg: dict, drawer) -> float:
    """(A6, found on the card 11-25) with the light fallback on, the small decoder is warmed too BEFORE the full one takes
    over: its first chunk otherwise compiles mid-line (11.5 s for one chunk, the line 11 s late). Seconds spent; 0 when off."""
    if not cfg.get("light_fallback") or getattr(drawer, "decoder", "") != "small":
        return 0.0
    if str(cfg.get("decoder_start") or "full").strip().lower() != "full":
        return 0.0
    return float(drawer.warm())


def start_decoder(cfg: dict, drawer) -> str:
    """SETTING C: the decoder every line starts on ("full" by default, "small" = before 11-25). Switched before the warm-up, so
    the warm-up compiles the decoder that draws. Returns the decoder in use."""
    want = str(cfg.get("decoder_start") or "full").strip().lower()
    if want == "full" and getattr(drawer, "decoder", "") == "small" and drawer.use("full"):
        say("decoder_start", decoder="full", note="setting C: the full decoder draws; the small one is loaded beside it")
    return getattr(drawer, "decoder", "")


def card_cfg(cfg: dict, route: str) -> dict:
    """The settings the card gate and the memory cap use for this route: the small decoder decodes every picture at once."""
    out = dict(cfg)
    if route == "small":
        out["vram_cap_gb"] = float(cfg.get("tiny_vram_cap_gb", DEFAULTS["tiny_vram_cap_gb"]))
        out["route_words"] = "with the small decoder"
    else:
        out["route_words"] = "with the full decoder"
    return out


def card_limit_fraction(cap_gb: float, total_bytes: int) -> float:
    """torch's HARD per-process limit for the route's cap (vram_cap_gb, or tiny_vram_cap_gb with the small decoder): a
    chunk that would need more raises torch's OutOfMemoryError instead of taking more card. The CUDA context (about
    0.5 GiB) sits outside this limit, so nvidia-smi shows the whole process about that much higher (G5, 11-25: the full
    route held 10 GiB live, 10,870 MiB in nvidia-smi)."""
    return max(0.0, min(1.0, float(cap_gb) * GiB / float(total_bytes)))


def is_out_of_memory(e: BaseException) -> bool:
    """torch's OutOfMemoryError (by name: torch is never imported at the top of this file) or a CUDA 'out of memory'."""
    return type(e).__name__ == "OutOfMemoryError" or "out of memory" in str(e).lower()


def mix_lead_in(shown, tail, mfn: int):
    """The composite that goes back into the pipeline: the small decoder's pictures, with the last `mfn` (the next
    chunk's lead-in) taken from the full decoder's decode of the last K latent frames. Arrays shaped 1 C T H W; works on
    torch tensors (the service) and numpy arrays (the tests)."""
    out = shown.clone() if hasattr(shown, "clone") else shown.copy()
    n = min(int(mfn), int(tail.shape[2]))
    part = tail[:, :, -n:]
    part = part.to(out.dtype) if hasattr(part, "to") else part.astype(out.dtype)
    out[:, :, -n:] = part
    return out


def own_gpu_bytes(pid: int | None = None, run=subprocess.run) -> int:
    """What this process holds on the card as nvidia-smi counts it; 0 when it cannot tell."""
    pid = os.getpid() if pid is None else pid
    try:
        out = run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                  capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    for line in out.splitlines():
        f = [x.strip() for x in line.split(",")]
        if len(f) == 2 and f[0] == str(pid) and f[1].isdigit():
            return int(f[1]) * 1024 * 1024
    return 0


# ---- requests ---------------------------------------------------------------------------------------------------------

class BadRequest(ValueError):
    pass


def parse_feed(body: dict) -> tuple[str, float, int, list]:
    """(line, t0, sr, [(pts, s16le bytes), ...]) or BadRequest with a plain reason."""
    if not isinstance(body, dict):
        raise BadRequest("the request is not a JSON object")
    line = str(body.get("line") or "").strip()
    if not line:
        raise BadRequest("the request names no line")
    try:
        t0 = float(body["t0"])
        sr = int(body.get("sr") or 24000)
    except (KeyError, TypeError, ValueError):
        raise BadRequest("the request has no usable t0 (the wall time of the line's first sound) or rate")
    if sr < 8000 or sr > 96000:
        raise BadRequest("the sound rate %d is not one this service takes" % sr)
    rows = []
    for row in body.get("rows") or []:
        try:
            pts, blob = float(row[0]), base64.b64decode(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        if len(blob) >= 2:
            rows.append((pts, blob[: len(blob) // 2 * 2]))
    return line, t0, sr, rows


def due_hold_on(env=None) -> bool:
    """(b30 DUE HOLD, his 12-16 13:02 fall to tiles: a piece's second chunk was done 0.03 s after the player let it go) /pictures
    tells the player when the chunk now being drawn for the line should be done (next_due_at), so a late picture is held for it
    instead of the line going to the tiles. CRISSA_FLASHHEAD_DUE_HOLD, default 1; 0 = today (no next_due_at)."""
    return str((os.environ if env is None else env).get("CRISSA_FLASHHEAD_DUE_HOLD", "1")).strip().lower() not in (
        "0", "off", "false", "no", "")


def picture_time(t0: float, k: int, fps: float) -> float:
    """When picture k of a line is shown: the line's first sound plus k pictures."""
    return round(float(t0) + int(k) / float(fps), 4)


def chunk_samples(slice_len: int, fps: float, sr: int) -> int:
    """How many sound samples at `sr` one chunk of `slice_len` new pictures covers (28 at 25 a second = 1.12 s)."""
    return int(round(slice_len / float(fps) * sr))


class LineSound:
    """One line's sound, placed by its time stamps (a late row lands where it belongs, not where it arrived)."""

    def __init__(self, line: str, t0: float, sr: int, clock=time.time, lead_s: float = 0.0) -> None:
        self.line, self.t0, self.sr = line, float(t0), int(sr)
        self.lead_s = float(lead_s)          # the quiet lead: the buffer starts this long BEFORE her first sound
        self.buf = np.zeros(int(round(self.lead_s * self.sr)), np.float32)
        self.seen: set = set()
        self.clock = clock
        self.last_feed = clock()
        self.ended = False
        self.unscheduled = False      # a prepared line not yet on the air: drawn up to prepare_ahead_s, no wall times
        self.prepared = False
        self.created = clock()
        self.sound_n = 0              # the buffer's whole length once house-speak said how long her sound is (0 = not said)
        self.aliases: set = set()     # the prepared name a line had before the player adopted it under its own
        self.joins: dict = {}         # (b) join id -> {"t": wall time of its first sound, "end": wall time it reaches}

    def place(self, pts: float, pcm: bytes) -> bool:
        key = (round(pts, 4), len(pcm))
        if key in self.seen:
            return False
        a = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        at = int(round((pts - self.t0 + self.lead_s) * self.sr))
        if at < 0:                       # sound from before the line's start is not part of it
            a, at = a[-at:], 0
        if a.size == 0:
            return False
        need = at + a.size
        if need > self.buf.size:
            self.buf = np.concatenate([self.buf, np.zeros(need - self.buf.size, np.float32)])
        self.buf[at:need] = a
        self.seen.add(key)
        self.last_feed = self.clock()
        return True

    def have_s(self) -> float:
        return self.buf.size / float(self.sr)

    def final(self, idle_s: float) -> bool:
        """No more sound is expected: told so (and, when its length was said, all of it is here), or none has come for
        idle_s."""
        if self.ended and self.buf.size >= self.sound_n:
            return True
        return (self.clock() - self.last_feed) >= idle_s

    def wall_end(self) -> float:
        """The wall time her sound reaches in this line (its said length when known, else what is here)."""
        return self.t0 - self.lead_s + max(self.buf.size, self.sound_n) / float(self.sr)

    def in_join(self, pts: float) -> bool:
        """A row of the player's own feed inside a joined part: house-speak placed that sound itself (a copy, dropped)."""
        return any(j["t"] - 0.005 <= pts < max(j["end"], j["t"] + 0.01) for j in self.joins.values())

    def chunk(self, ci: int, ns: int, final: bool) -> np.ndarray | None:
        """Chunk ci's sound (ns samples) once it is all here, or padded with quiet once the line is final; None when
        it is not ready yet or the line has no sound left for it."""
        a, b = ci * ns, (ci + 1) * ns
        if self.buf.size >= b:
            return self.buf[a:b].copy()
        if final and self.buf.size > a:
            seg = self.buf[a:]
            return np.concatenate([seg, np.zeros(ns - seg.size, np.float32)])
        return None


# ---- the shared state between the web side and the drawer -----------------------------------------------------------


VALVE_RECENT_FRESH_S = 20.0
VALVE_BRAIN_QUIET_S = 20.0       # (valve_brain) the measured rates stand this long after her brain's load page goes quiet
VALVE_TILES_RETRY_S = 120.0      # (valve_brain) after this long with nothing drawn, the drawn head is tried once anyway
VALVE_BRAIN_TOUCH_S = 60.0       # (valve_brain) a line nobody has fed or asked about this long is not on the air      # (b26 relief valve) the recent chunk rates count only this long after a draw

class ValveTrigger:
    """(b26 PAUSE TRIGGER) the flag with two marks. update(rhos, bank_s, quiet) -> flag. `rhos` = the newest chunks' draw time over
    their length, oldest first; `quiet` = the decoder's quiet rate. One slow chunk never trips it (the MEDIAN of a full window of n);
    UP: median > up_rho x quiet AND median > 1.0 (she is really falling behind) AND bank < low_s; DOWN: bank >= high_s (the breath
    has refilled it, whatever the load) or median < down_rho x quiet (the load is gone). Between the marks it keeps its state."""

    def __init__(self, n: int = 5, low_s: float = 3.4, high_s: float = 8.0, up_rho: float = 1.10, down_rho: float = 1.05):
        self.n, self.low_s, self.high_s, self.up_rho, self.down_rho = int(n), float(low_s), float(high_s), float(up_rho), float(down_rho)
        self.flag = False
        self.rho_med = None
        self.bank_s = None
        self.armings = 0              # (b26 K1T1) how many times the flag went up / how many breaths were taken: one bench line
        self.breaths = 0
        self.cooling = False          # (b26 K1T1 F4) after a breath UP is an EDGE: it cannot fire again until the bank has been seen at or above low_s
        self.slow = False             # (b26 t3) the ONLY latched state of the open rule: the median, bank-free (up above up_rho x quiet and 1.0, down under down_rho x quiet)

    def take_breath(self) -> None:
        """(b26 K1T1 t1) A breath was taken: the flag comes DOWN now and re-arms only by UP's own rule (the bank under the low mark
        while slow). The bank can never reach high_s with sentence-sized pieces (it is bounded by the piece in hand and the one drawn
        ahead: 5.6 s at every open in t1), so waiting for it kept the flag up for ever and a breath came before 21 of 23 pieces."""
        self.flag = False
        self.breaths += 1
        self.cooling = True

    def update(self, rhos, bank_s, quiet) -> bool:
        rs = [float(x) for x in (rhos or []) if x][-self.n:]
        med = float(np.median(rs)) if len(rs) >= self.n else None
        self.rho_med, self.bank_s = med, (None if bank_s is None else float(bank_s))
        q = float(quiet or 1.0)
        if med is not None:
            if med > self.up_rho * q and med > 1.0:
                self.slow = True
            elif med < self.down_rho * q:
                self.slow = False
        if self.cooling and ((bank_s is not None and float(bank_s) >= self.low_s) or (med is not None and med < self.down_rho * q)):
            self.cooling = False                  # the bank was seen at or above LOW since the breath (or the load is gone): armed again
        if self.flag:
            if (bank_s is not None and float(bank_s) >= self.high_s) or (med is not None and med < self.down_rho * q):
                self.flag = False
        elif (not self.cooling) and med is not None and bank_s is not None and med > self.up_rho * q and med > 1.0 and float(bank_s) < self.low_s:
            self.flag = True
            self.armings += 1
        return self.flag


class Hub:
    """One line at a time: her speech. The web side feeds it; the drawer thread takes chunks and stores pictures."""

    def __init__(self, fps: float, slice_len: int, size: int, box: dict | None, cfg: dict, clock=time.time,
                 anchors: list | None = None) -> None:
        self.fps, self.slice_len, self.size = float(fps), int(slice_len), int(size)
        self.anchors = set(anchors or [])
        self.box = box or {}
        self.library = str(cfg.get("library") or "")      # (stored lines) /health names the library it draws, so a tool knows its kit
        self.idle_s = float(cfg.get("idle_s", DEFAULTS["idle_s"]))
        self.tail_chunks = int(cfg.get("tail_chunks", DEFAULTS["tail_chunks"]))
        if bool(cfg.get("loop_anchors")):
            self.tail_chunks = max(self.tail_chunks, int(cfg.get("loop_tail_chunks", DEFAULTS["loop_tail_chunks"])))
        self.keep = int(cfg.get("keep_pictures", DEFAULTS["keep_pictures"]))
        self.prepare_ahead_s = float(cfg.get("prepare_ahead_s", DEFAULTS["prepare_ahead_s"]))
        self.prepare_ttl_s = float(cfg.get("prepare_ttl_s", DEFAULTS["prepare_ttl_s"]))
        self.lead_chunks = max(0, int(cfg.get("quiet_lead_chunks", DEFAULTS["quiet_lead_chunks"]) or 0))
        self.lead_k = self.lead_chunks * self.slice_len         # pictures of the quiet lead (k < 0, never shown)
        self.prime_on = bool(cfg.get("prime_quiet_lead")) and self.lead_chunks > 0     # (a1)
        self.warm_on = bool(cfg.get("warm_start")) and self.lead_chunks > 0            # (warm start)
        self.warm_idle_s = float(cfg.get("warm_idle_s", DEFAULTS["warm_idle_s"]) or 0.0)
        self.warm: dict = {}              # (anchor, route) -> the drawer's state after a quiet lead from that still
        self.warm_saver = None            # main(): keeps a made warm start on disk
        self.warm_failed: set = set()
        self._warm_route_cfg = (bool(cfg.get("light_fallback")), int(cfg.get("light_head_chunks", 0) or 0),
                                str(cfg.get("decoder_start") or "full"))
        self.primed = None            # (a1) the anchor the drawer is primed on ("" = the base), None = not primed
        self.last_sr = 24000
        self.join_on = bool(cfg.get("join_lines"))                                     # (b)
        self.join_margin_s = float(cfg.get("join_margin_s", DEFAULTS["join_margin_s"]))
        self.busy_until_heard = bool(cfg.get("busy_until_heard"))
        self.join_first_only = bool(cfg.get("join_first_only", True))
        self.loop_key_match = bool(cfg.get("loop_key_match", True))                    # (cause D)
        self.anchor_loop = str((box or {}).get("anchor_loop") or "") if isinstance(box, dict) else ""
        self.anchor_sets = dict((box or {}).get("anchor_sets") or {}) if isinstance(box, dict) else {}
        # (pose set, dark) film key -> the anchor a line over that film starts from; {} = off = today
        self.pose_by_film = {f: r["anchor"] for r in ((box or {}).get("pose_sets") or {}).values() for f in r["films"]} \
            if isinstance(box, dict) and pose_set_on() else {}
        for _r in (((box or {}).get("pose_sets") or {}).values() if isinstance(box, dict) and pose_set_on() else []):
            if _r.get("way_up") and _r["way_up"] not in self.pose_by_film:
                self.pose_by_film[_r["way_up"]] = _r["anchor"]
        # (b29 12-15, the size rungs) one ladder over the sizes the drawer holds warm; None = off = one size, today
        self.size_top = int(size)
        self.ladder, self.size_log = None, []
        self.pose_anchor_names = {r.get("anchor") for r in ((box or {}).get("pose_sets") or {}).values()} if isinstance(box, dict) else set()
        self._ended_log, self._last_end_at, self._size_brain_n, self._size_brain_at = [], -1e9, 0, 0.0
        self._ended_full_lost = False      # (b30 FULL FIRST) the piece that ended lost ground on the FULL decoder above the lowest rung
        self._full_hist = []               # (b30 FULL FIRST) (clock, size, draw_s) of recent chunks drawn on the full decoder
        self._reply_light_size = None
        self.full_first = bool(cfg.get("full_first", True))
        self.stored_no_step = bool(cfg.get("stored_no_step", True))
        self.ff_light = bool(cfg.get("full_first_light", False))      # FULL FIRST: the loss-driven light route as the LAST level (default 0 = off, tiles come first)
        self.hb_bank_s = float(cfg.get("hand_back_bank_s", DEFAULTS["hand_back_bank_s"]))
        self.hb_horizon = max(1, int(float(cfg.get("hand_back_horizon", DEFAULTS["hand_back_horizon"]))))
        self.hb_margin_s = float(cfg.get("hand_back_margin_s", DEFAULTS["hand_back_margin_s"]))
        self.hb_floor_s = float(cfg.get("hand_back_floor_s", DEFAULTS["hand_back_floor_s"]))
        self.hb_evidence_s = float(cfg.get("hand_back_evidence_s", DEFAULTS["hand_back_evidence_s"]))
        self.size_brain_fn = None      # tests: a function -> requests her brain runs now
        if cfg.get("size_rungs"):
            _sr = _size_rungs_mod()
            _sizes = list(cfg.get("size_held") or []) or _sr.rungs(self.size_top, dict(os.environ, HOUSE_FLASHHEAD_SIZE_RUNGS="1"))
            if len(_sizes) > 1:
                self.ladder = _sr.Ladder(_sizes, dict(os.environ), clock=clock)
                self._size_brain_url = os.environ.get("HOUSE_FLASHHEAD_SIZE_BRAIN_URL", "").strip() or str(cfg.get("busy_url") or "").strip()
                if self._size_brain_url:
                    threading.Thread(target=self._poll_size_brain, daemon=True, name="size-brain").start()
        self.queued_ahead = bool(cfg.get("queued_ahead"))                              # (e4 11-28)
        self.first_piece_hold = bool(cfg.get("first_piece_hold")) and self.queued_ahead   # (e4 11-29) the first piece's hold
        self.first_piece_hold_cap_s = float(cfg.get("first_piece_hold_cap_s", DEFAULTS["first_piece_hold_cap_s"]) or 0.0)
        self.first_piece_hold_busy_s = float(cfg.get("first_piece_hold_busy_s", DEFAULTS["first_piece_hold_busy_s"]) or 0.0)
        self.sized_hold = bool(cfg.get("sized_hold"))                                  # (R1) the sized start
        self.sized_hold_k = float(cfg.get("sized_hold_k", DEFAULTS["sized_hold_k"]))
        self.sized_hold_margin_s = float(cfg.get("sized_hold_margin_s", DEFAULTS["sized_hold_margin_s"]))
        self.sized_hold_max = max(1, int(cfg.get("sized_hold_max", DEFAULTS["sized_hold_max"]) or 1))
        self.sized_hold_light_busy_s = float(cfg.get("sized_hold_light_busy_s", DEFAULTS["sized_hold_light_busy_s"]))
        self.sized_hold_chunk_cap_s = float(cfg.get("sized_hold_chunk_cap_s", DEFAULTS["sized_hold_chunk_cap_s"]))
        self.sized_hold_total_s = max(0.0, float(cfg.get("sized_hold_total_s", DEFAULTS["sized_hold_total_s"]) or 0.0))   # (b30 SENTENCE START)
        self.hold_forecast_worst = bool(cfg.get("hold_forecast_worst", DEFAULTS["hold_forecast_worst"]))
        self.light_stay = bool(cfg.get("light_stay"))                                  # (R1b)
        self.light_stay_s = float(cfg.get("light_stay_s", DEFAULTS["light_stay_s"]))
        self.dead_line = bool(cfg.get("dead_line"))                                    # (R2)
        self.stall_redraw = bool(cfg.get("stall_redraw"))                              # (redraw from the plate)
        self.ahead_guard = bool(cfg.get("ahead_guard"))                                # (b26 F1)
        self.ahead_guard_floor_s = float(cfg.get("ahead_guard_floor_s", DEFAULTS["ahead_guard_floor_s"]) or 0.0)
        self.ahead_guard_n = max(1, int(cfg.get("ahead_guard_n", DEFAULTS["ahead_guard_n"]) or 1))
        self.light_losing = bool(cfg.get("light_losing"))                              # (b26 F2, sooner)
        self.light_losing_n = max(1, int(cfg.get("light_losing_n", DEFAULTS["light_losing_n"]) or 1))
        self.reply_light_on = bool(cfg.get("reply_light"))                             # (b26 F2, kept)
        self.reply_light = None           # (reply_light) the reply whose later pieces stay on the small decoder
        self.decoder_sync = bool(cfg.get("decoder_sync"))                              # (b26) belief = the drawer, at a promotion
        self.sized_hold_quiet = bool(cfg.get("sized_hold_quiet"))                      # (b26 H1)
        self.decline_contested_s = max(0.0, float(cfg.get("decline_contested_s") or 0.0))   # (12-07, job 14)
        self.decline_at = -1e9
        self.sized_hold_quiet_n = max(0, int(cfg.get("sized_hold_quiet_n", DEFAULTS["sized_hold_quiet_n"]) or 0))
        self.sized_hold_quiet_s = float(cfg.get("sized_hold_quiet_s", DEFAULTS["sized_hold_quiet_s"]) or 0.0)
        self.sized_hold_quiet_by = {}                                                    # (b26 H1) (decoder, size) -> quiet s
        self._dial_cfg = cfg
        self.fast_dials = bool(cfg.get("fast_vae", True))                              # (b30 12-22) the fast decoder's quiet times, while it is really in use
        self._build_quiet_by()
        self.sized_hold_quiet_margin = float(cfg.get("sized_hold_quiet_margin", DEFAULTS["sized_hold_quiet_margin"]) or 1.0)
        self.sized_hold_brain = bool(cfg.get("sized_hold_brain"))                        # (b26 H1b)
        self.draw_dec = None          # (b26 H1) the decoder the drawer drew the last stored chunk with ("full" / "light")
        self.prime_idle_only = bool(cfg.get("prime_idle_only"))                        # (b26 H2)
        self.reply_light_heard = bool(cfg.get("reply_light_heard"))                    # (b26 H4)
        self.ttl_after_sound = bool(cfg.get("ttl_after_sound"))                        # (b26 fault A, 12-05)
        self.reply_light_gap_s = float(cfg.get("reply_light_gap_s", DEFAULTS["reply_light_gap_s"]) or 0.0)
        self.valve_brain = bool(cfg.get("valve_brain")) and bool(cfg.get("relief_valve"))   # (b26 ruling 2)
        self._vb = {"n": None, "at": None, "loaded_at": None, "polls": 0, "touch": None}
        self._valve_fetch = None      # tests: a function -> the load page's JSON; else GET busy_url
        self.valve_catchup = bool(cfg.get("valve_catchup", True))                     # (b26 E3 fix 2)
        self.valve_honest = bool(cfg.get("valve_honest", True))                       # (b30 VALVE HONEST)
        self.valve_held = bool(cfg.get("valve_held", True))                           # (b26 E4 fix 1)
        self.valve_own = bool(cfg.get("valve_own", True))                             # (b26 E4 fix 2)
        try:
            self.valve_margin = max(0.0, float(cfg.get("valve_margin", 0.05) or 0.0))   # (b26 E4 fix 3)
        except (TypeError, ValueError):
            self.valve_margin = 0.05
        # (E3 fix 1) the poll thread is started at the END of __init__: started here it died on its first sleep (no
        # busy_poll_s yet; his flashhead.log 20:07), so on his Wall brain_polls stayed 0 and ruling 2 did nothing
        self._vb_start = self.valve_brain and bool(str(cfg.get("busy_url") or "").strip())
        self.relief_valve = bool(cfg.get("relief_valve"))                              # (b26 relief valve)
        self.keep_done = bool(cfg.get("keep_done_pictures"))                                       # (b26 end-of-line pictures)
        self.keep_done_s = float(cfg.get("keep_done_s", DEFAULTS["keep_done_s"]) or 30.0)
        self.done_line = None
        self.valve_no_tail = self.relief_valve and bool(cfg.get("valve_no_tail"))                  # (b26 service road a)
        self.valve_promote_early = self.relief_valve and bool(cfg.get("valve_promote_early"))      # (b26 service road b)
        self.valve_skip_empty = self.relief_valve and bool(cfg.get("valve_skip_empty"))            # (b26 service road c)
        self.valve_breath_tail = self.relief_valve and bool(cfg.get("valve_breath_tail"))         # (b26 breath tail)
        self.breath_start_frame = int(cfg.get("breath_start_frame", DEFAULTS["breath_start_frame"]) or 0)
        self.valve_trigger = self.relief_valve and bool(cfg.get("valve_trigger"))                  # (b26 pause trigger)
        self.valve_trigger_open = self.valve_trigger and bool(cfg.get("valve_trigger_open"))       # (b26 t3)
        self._fc_last = None            # (b26 t3) (line, forecast says breath) of the newest tail decision, resolved at that piece's next open
        self._fc_seen: set = set()
        self.fc_counts = {"yes_breath": 0, "yes_nobreath": 0, "no_breath": 0, "no_nobreath": 0}
        self._trig = ValveTrigger(n=int(os.environ.get("HOUSE_RELIEF_VALVE_TRIGGER_N", "5") or 5),
                                  low_s=float(os.environ.get("HOUSE_RELIEF_VALVE_TRIGGER_LOW_S", "3.4") or 3.4),
                                  high_s=float(os.environ.get("HOUSE_RELIEF_VALVE_TRIGGER_HIGH_S", "8.0") or 8.0),
                                  up_rho=float(os.environ.get("HOUSE_RELIEF_VALVE_TRIGGER_UP_RHO", "1.10") or 1.10),
                                  down_rho=float(os.environ.get("HOUSE_RELIEF_VALVE_TRIGGER_DOWN_RHO", "1.05") or 1.05))
        self.valve_skip_empty_s = max(0.0, float(cfg.get("valve_skip_empty_s", DEFAULTS["valve_skip_empty_s"]) or 0.0))
        self.dead_lines: list = []        # (R2) names of lines the player let go (their late rows are dropped, never a new line)
        self.cancelled_at: dict = {}      # (dead_line) name -> when it was cancelled: its late rows never make it a line again
        self.queue_gap_s = float(cfg.get("queue_gap_s", DEFAULTS["queue_gap_s"]))
        self.queue_ahead_s = float(cfg.get("queue_ahead_s", DEFAULTS["queue_ahead_s"]))
        self.lead_cap_s = float(cfg.get("lead_cap_s", DEFAULTS["lead_cap_s"]))
        self.prepare_next = bool(cfg.get("prepare_next")) or self.queued_ahead        # (S4)
        # (b30 12-17, (d) of share PLAN-20261217-card-turn-taking.md; HOUSE_FLASHHEAD_NEXT_BEFORE_TAIL = report (default) | 1 | 0) 07:39: a 35-character
        # lead-in drew its quiet tail chunks while the next piece, its voice ready, got no chunk; it was promoted with 0 in hand and the valve played a
        # 4.1 s pause clip. ON: when the piece on the air has drawn ALL its sound and only its tail chunks are left, the next piece's first chunk(s)
        # ONE (its first shown chunk) is drawn first, then the tail. A tail that then comes late is the player's short-line keep (HOUSE_FLASHHEAD_SHORT_LINE_KEEP=1: the last
        # picture held, the line let go). REPORT: one 'next_before_tail' row a line, nothing changes.
        _nbt = str(os.environ.get("HOUSE_FLASHHEAD_NEXT_BEFORE_TAIL", "report")).strip().lower()
        self.next_before_tail = "off" if _nbt in ("0", "off", "false", "no") else ("on" if _nbt in ("1", "on", "true", "yes") else "report")
        self.next = None                 # (S4) the prepared line beside the one on the air
        self.next_pictures: list = []
        self.next_ci_n = 0
        self.next_state = None           # the drawer's state for the next line (opaque; work_once keeps it here)
        self.restore_state = None        # set at promotion: the next job puts the drawer back to the promoted line
        self.join_max_extra_s = float(cfg.get("join_max_extra_s", DEFAULTS["join_max_extra_s"]))
        self.decline_slow_s = float(cfg.get("decline_slow_s", 0.0) or 0.0)
        self.fallback_on = bool(cfg.get("light_fallback"))                             # A6
        self.light_quiet_rms = float(cfg.get("light_quiet_rms", DEFAULTS["light_quiet_rms"]))
        self.light_quiet_s = float(cfg.get("light_quiet_s", DEFAULTS["light_quiet_s"]))
        self.light_urgent_x = float(cfg.get("light_urgent_x", DEFAULTS["light_urgent_x"]))
        self.light_behind_x = float(cfg.get("light_behind_x", DEFAULTS["light_behind_x"]))
        self.light_head_n = max(0, int(cfg.get("light_head_chunks", 0) or 0))              # (4d) the light head
        self.busy_url = str(cfg.get("busy_url") or "").strip()
        br = cfg.get("busy_reqs", 1)
        self.busy_reqs = max(0, int(1 if br is None else br))     # 0 = every line opens light (no brain check)
        self.busy_poll_s = float(cfg.get("busy_poll_s", DEFAULTS["busy_poll_s"]) or 0.25)
        self.light_head_ahead_s = float(cfg.get("light_head_ahead_s", 0.0) or 0.0)
        self.light_hold_voice = bool(cfg.get("light_hold_voice"))                    # (way 2 C) small while the voice job runs
        self.light_hold_voice_cap_s = float(cfg.get("light_hold_voice_cap_s", DEFAULTS["light_hold_voice_cap_s"]) or 0.0)
        self.brain_busy_fn = None     # tests: a function -> requests running now; else the poller's last answer
        self._brain_n, self._brain_at = 0, 0.0
        if ((self.light_head_n and self.busy_url and self.busy_reqs > 0 and self.fallback_on)
                or (self.sized_hold_quiet and self.sized_hold_brain and self.busy_url)):
            threading.Thread(target=self._poll_brain, daemon=True, name="brain-load").start()
        self.loop_on = bool(cfg.get("loop_anchors"))                                    # B1-B3
        self.bias_by_kind = bool(cfg.get("loop_bias_by_kind"))                         # (4e)
        self.think_on = bool(cfg.get("think_gate"))                                     # A7
        self.fast_vae = bool(cfg.get("fast_vae", True))
        self.gpu_u8_bgr = bool(cfg.get("gpu_u8_bgr", True))
        self.think_cap_s = float(cfg.get("think_cap_s", DEFAULTS["think_cap_s"]))
        self.thinking_until = 0.0
        self.card_plan_hold = None       # (b30 S1) the hold the card plan WOULD be in: {"event", "since"}; report only
        self.think_file = str(cfg.get("think_file") or "")
        self.loop_tail_chunks = int(cfg.get("loop_tail_chunks", DEFAULTS["loop_tail_chunks"]))
        self.loop_no_lead = self.loop_on and bool(cfg.get("loop_no_lead"))
        self.light_now = False        # the drawer is on the small decoder for this line (the fallback)
        self.behind = False           # a chunk of this line took longer to draw than it lasts
        self._prev_tail = None        # the last light_quiet_s of the previous chunk's sound
        self._fb_line = None          # the sound object the fallback state belongs to
        self.clock = clock
        self.lock = threading.Lock()
        self.sound: LineSound | None = None
        self.next_ci = 0
        self.tails = 0
        self.reset_due = True
        self.pictures: list = []          # [{"k", "t", "jpg"}] of the current line
        self.ready = False
        self.why = "warming up (the first drawing after a start takes 25 s to 2 minutes)"
        self.draw_s: list = []
        self.counts = {"lines": 0, "chunks": 0, "pictures": 0}
        self._valve_decs: list = []   # (E3 fix 2) the decoder of each stored chunk, beside draw_s
        self._valve_sizes: list = []  # (b30 VALVE HONEST) the size of each stored chunk, beside draw_s
        if self._vb_start:            # (E3 fix 1) every field the poll thread reads exists by now
            threading.Thread(target=self._valve_brain_loop, daemon=True, name="valve-brain").start()

    def feed(self, body: dict) -> dict:
        if self.valve_brain:
            self._vb["touch"] = self.clock()   # (valve_brain) a line is being fed: on the air
        unscheduled = bool((body or {}).get("unscheduled")) if isinstance(body, dict) else False
        if unscheduled and isinstance(body, dict) and body.get("t0") is None:
            body = dict(body, t0=0.0)          # an unscheduled line's rows are stamped from its own start (0.0)
        line, t0, sr, rows = parse_feed(body)
        note = ""
        with self.lock:
            s0 = self.sound
            if (self.dead_line and line in self.cancelled_at and not self._is(line)
                    and not (self.next is not None and self.next.line == line)
                    and self.clock() - self.cancelled_at[line] < CANCEL_TOMBSTONE_S):
                # (builder S 11-29, candidate B's stall case, 09:52:36: a cancelled prepared piece's own last rows came in
                # 0.0 s after its cancel and made it a line again; that zombie, "prepared and not yet on the air", refused
                # the real next piece "busy" twice, and the real piece went to her tiles) a cancelled name stays dead
                return {"ok": True, "line": line, "rows_taken": 0, "cancelled": True}
            if (self.dead_line and line in self.dead_lines and not self._is(line)
                    and not (self.next is not None and self.next.line == line)):
                # (R2) the player let this line go: its later rows (the player's own feed, house-speak's prepare road) are
                # dropped here, never taken as a new line (that would drop the queued piece)
                return {"ok": True, "line": line, "rows_taken": 0, "dead": True}
            stored_new = bool(body.get("stored")) if isinstance(body, dict) else False
            if stored_new and unscheduled:
                raise BadRequest("stored lines cannot be unscheduled")
            if s0 is not None and getattr(s0, "stored", False) and s0.line != line:
                # (stored lines, builder S 11-29) a line drawn ahead for later (scripts/flashhead-stored-lines.py) gives way
                # AT ONCE to any other line: dropped whole, the real line starts as if the service were idle
                self._line_done("another line came: the stored line gives way")
                say("stored_line_yields", line=s0.line, to=line)
                self.sound, self.pictures, self.next_ci, self.tails, self.reset_due = None, [], 0, 0, True
                s0 = None
            if stored_new and (self.next is not None or (s0 is not None and s0.line != line
                                                         and not getattr(s0, "reported", False))):
                raise BadRequest("busy: a line of hers is in hand; a stored line is drawn only while the service is idle")
            if (self.queued_ahead and unscheduled and s0 is not None and s0.line == line and not s0.unscheduled):
                # (e4 11-28, ONE ROAD) house-speak's prepare road carries a piece to its END: rows stamped from the line's own
                # start (0.0) keep coming after /line/schedule made its t0 a wall time; each is placed by its own offset
                rows = [(float(r[0]) + float(s0.t0), r[1]) for r in rows]
            if (s0 is not None and s0.line != line and getattr(s0, "prepared", False) and not s0.unscheduled
                    and abs(float(s0.t0) - float(t0)) < 0.01):
                s0.aliases.add(s0.line)
                s0.line = line                   # the player's own name for a prepared line it now plays (same start)
            elif self.next is not None and self.next.line == line:
                return self._feed_next(rows, sr)       # (S4) more of the next line's sound
            elif self.sound is None or self.sound.line != line:
                if (self.prepare_next and unscheduled and s0 is not None and not s0.unscheduled
                        and (self.queued_ahead or not getattr(s0, "reported", False))
                        and self.clock() < s0.wall_end() + self.idle_s):
                    # (e4 11-28, queued_ahead) a piece offered while the line on the air is still HEARD is kept beside it even
                    # once that line is drawn and reported (its last 10 s, under the lead cap); it was refused "busy" and cold
                    if self.queued_ahead and self.next is not None and self.next.line != line:
                        # (e4 11-28, contract row 11) ONE piece is held beside the line on the air; a third is refused (house-
                        # speak offers it again under its same name once the held one is promoted), never a replacement
                        raise BadRequest("busy: one piece is already held")
                    return self._open_next(body, line, sr, rows)   # (S4) kept beside the line on the air, not refused
                if unscheduled and s0 is not None and not s0.unscheduled and (
                        (self.clock() < s0.wall_end()) if self.busy_until_heard else (
                            not s0.final(self.idle_s)
                            or ((self.join_on or self.prime_on) and self.clock() < s0.wall_end()))):
                    # (2026-11-25, with a1 / b on: a line whose sound is all here is still being HEARD until its end)
                    raise BadRequest("busy: a line is being drawn for her now; this one is not prepared")
                if (unscheduled and s0 is not None and s0.unscheduled and (self.join_on or self.prime_on)
                        and self.clock() - float(getattr(s0, "created", 0.0)) <= self.prepare_ttl_s):
                    # (G2 drawn-3, 11-25) a second prepared line (the rest of her reply, started early) never drops the
                    # first one, prepared for the clause before it: it waits (house-speak offers it again on its turn)
                    raise BadRequest("busy: another of her lines is prepared and not yet on the air")
                if not unscheduled and float(t0) < self.clock() - STALE_LINE_S:
                    # (A, his live 1.0.18, 11-26: a line whose first sound was 54 s in the PAST took the drawer from the
                    # line on the air, back and forth, and was drawn for 36 chunks nobody could paint) a new line must
                    # start no more than STALE_LINE_S ago; an older one is refused and the line in hand is kept
                    raise BadRequest("stale: this line's first sound was %.1f s ago; the line in hand is kept"
                                     % (self.clock() - float(t0)))
                self._new_line(line, t0, sr)
                self.thinking_until = 0.0              # (A7) her clause is in hand: the think gate lifts
                note = self._pick_anchor(body)
                if self.loop_on:
                    self._loop_start(body, t0, unscheduled)
                self.sound.unscheduled = unscheduled
                self.sound.prepared = unscheduled
                self.sound.created = self.clock()
                if stored_new:
                    self.sound.stored = True           # (stored lines) it gives way to any other line
                if self.sized_hold:
                    self._note_est(self.sound, body)
            s = self.sound
            if s.sr != sr:
                raise BadRequest("the sound rate changed inside a line (%d, then %d)" % (s.sr, sr))
            if s.joins:                      # (b) the player's copy of a joined part: house-speak placed it already
                rows = [(pts, pcm) for pts, pcm in rows if not s.in_join(pts)]
            n = sum(1 for pts, pcm in rows if s.place(pts, pcm))
            self.last_sr = s.sr
            if self.sized_hold and s.unscheduled:
                self._sized_check(s, "its sound came")       # (R1) a contested card at its start: held (once, logged)
            out = {"ok": True, "line": line, "rows_taken": n, "sound_s": round(s.have_s(), 3),
                   "chunks_drawn": self.next_ci}
            if getattr(s, "anchor", None):
                out["anchor"] = s.anchor
            if note:
                out["anchor_refused"] = note
            return out

    def _open_next(self, body: dict, line: str, sr: int, rows: list) -> dict:
        """Lock held. (S4) a prepared line kept beside the one on the air: its own sound, anchor and loop start."""
        if self.next is not None:
            say("line_done", line=self.next.line, why="another next line came", chunks=self.next_ci_n)
        nx = LineSound(line, 0.0, sr, clock=self.clock, lead_s=self.lead_k / self.fps)
        nx.unscheduled = nx.prepared = True
        nx.created = self.clock()
        cur = self.sound
        nx.beside = cur.line if cur is not None else None      # (b26 reply_light) the piece it was queued beside
        if self.queued_ahead and cur is not None:
            # (e4 11-28) a queued piece is first heard when the line on the air ends (+ the gap between her pieces), not at
            # house-speak's guess (its first-bytes time): its loop start is aimed there
            try:
                body = dict(body)
                body["expected_t0"] = max(float(body.get("expected_t0") or 0.0), float(cur.wall_end()) + self.queue_gap_s)
                nx.queued_aim = round(body["expected_t0"], 3)
            except Exception:  # noqa: BLE001 - a line with no wall end yet keeps house-speak's guess
                pass
        self.sound = nx                                  # the anchor / loop-start helpers read the line in hand
        try:
            note = self._pick_anchor(body)
            if self.loop_on:
                self._loop_start(body, 0.0, True)
        finally:
            self.sound = cur
        self.next, self.next_pictures, self.next_ci_n, self.next_state = nx, [], 0, None
        say("line", line=line, next=True, beside=cur.line if cur is not None else None, arrived_at=round(self.clock(), 3))
        if self.sized_hold:
            self._note_est(nx, body)
        out = self._feed_next(rows, sr)
        if note:
            out["anchor_refused"] = note
        return out

    def _feed_next(self, rows: list, sr: int) -> dict:
        nx = self.next
        if nx.sr != sr:
            raise BadRequest("the sound rate changed inside a line (%d, then %d)" % (nx.sr, sr))
        n = sum(1 for pts, pcm in rows if nx.place(pts, pcm))
        if self.sized_hold:
            self._sized_check(nx, "its sound came beside the line on the air")
        out = {"ok": True, "line": nx.line, "rows_taken": n, "sound_s": round(nx.have_s(), 3), "next": True}
        if getattr(nx, "anchor", None):
            out["anchor"] = nx.anchor
        return out

    def _next_want(self) -> int:
        """Lock held. How many chunks of the next line are drawn ahead: through its first SHOWN chunk; (e4 11-28, QUEUED_AHEAD)
        up to queue_ahead_s of shown video, in the line on the air's slack (the design's lead target)."""
        h = getattr(self.next, "hold", None) if self.next is not None else None
        held = (self.lead_chunks + 1 + int(h["n"])) if (h and h.get("sized")) else 0      # (R1) the chunks it waits for
        va = float(getattr(self.next, "valve_ahead_s", 0.0) or 0.0) if (self.relief_valve and self.next is not None) else 0.0
        if va > 0:                                                    # (b26 relief valve) a held piece under the hold
            held = max(held, self.lead_chunks + int(math.ceil(va * self.fps / float(self.slice_len) - 1e-9)))
        if self.queued_ahead:
            return max(held, self.lead_chunks + max(1, int(math.ceil(self.queue_ahead_s * self.fps / float(self.slice_len) - 1e-9))))
        return max(held, self.lead_chunks + 1)

    def _tails_left(self, s) -> int:
        """Lock held. (b30 (d)) the quiet tail chunks still to draw for the line on the air, once all its sound is handed out (else 0)."""
        if s is None or s is not self.sound:
            return 0
        ns = chunk_samples(self.slice_len, self.fps, s.sr)
        if not s.final(self.idle_s) or s.buf.size > self.next_ci * ns:
            return 0
        n = getattr(s, "tails_last", None)               # the count decided when its chunks were handed out (no new decision here)
        return max(0, int(self.tail_chunks if n is None else n) - int(self.tails))

    def _tails_only(self, s) -> bool:
        """Lock held. (b30 (d)) the line on the air is scheduled, has drawn all its sound and has only quiet tail chunks left."""
        if s is None or s.unscheduled or getattr(s, "reported", False) or getattr(s, "declined", "") or getattr(s, "dead", False):
            return False
        return self._tails_left(s) > 0

    def _slack_s(self, s) -> float:
        """Lock held. How long the line on the air can wait for its next chunk (its deadline minus one drawing)."""
        if s is None or getattr(s, "reported", False) or s.unscheduled:
            return float("inf")
        return self.chunk_wall(s, self.next_ci) - self.clock() - 2 * self._draw_est()

    def _ahead_guarded(self, s) -> str:
        """Lock held. (b26 F1, ahead_guard) Why the NEXT piece gets no chunk now, or "" when it may: the piece on the air
        still has sound to draw and (a) has under ahead_guard_floor_s of pictures in hand, or (b) the median of its own
        last ahead_guard_n chunks took as long as they last, or longer (it is losing ground: every chunk given away now
        is a chunk it runs dry sooner). A piece with nothing to draw this moment (its sound all drawn, or not here yet)
        never holds the card: today's slack rule stands alone then. Said once a line."""
        if (not self.ahead_guard or s is None or s.unscheduled or getattr(s, "reported", False)
                or getattr(s, "declined", "") or getattr(s, "dead", False)):
            return ""
        ns = chunk_samples(self.slice_len, self.fps, s.sr)
        have = int(s.buf.size) - self.next_ci * ns
        if have < ns and not (have > 0 and s.final(self.idle_s)):
            return ""
        live = self.slice_len / float(self.fps)
        bank = self.chunk_wall(s, self.next_ci) - self.clock()
        mine = [float(x) for x in (getattr(s, "draw_s", None) or [])][-self.ahead_guard_n:]
        med = float(np.median(mine)) if mine else 0.0
        if bank < self.ahead_guard_floor_s:
            why = "under the floor: %.2f s of pictures in hand, the floor is %.2f s" % (bank, self.ahead_guard_floor_s)
        elif mine and med >= live:
            why = "its last chunks were drawn slower than they last (%.2f s for %.2f s of video)" % (med, live)
        else:
            return ""
        if not getattr(s, "_ahead_guard_said", False) and self.next is not None and self.next_ci_n < self._next_want():
            s._ahead_guard_said = True
            self.counts["ahead_guarded"] = self.counts.get("ahead_guarded", 0) + 1
            say("ahead_guard", line=s.line, next=self.next.line if self.next is not None else None, ci=self.next_ci,
                bank_s=round(bank, 3), recent_s=round(med, 3), why=why)
        return why

    def _reply_sticky(self, s) -> bool:
        """Lock held. (b26 reply_light) Is this line a later piece of the reply that fell behind? It carries the marked
        name AND was queued beside a piece of that name (it arrived while that piece was still heard): his next turn's
        first piece, which arrives with nothing of hers on the air, is not."""
        if not self.reply_light_on or self.reply_light is None or s is None:
            return False
        return (reply_key(s.line) == self.reply_light
                and reply_key(getattr(s, "beside", None)) == self.reply_light)

    def _rung_blocks_ahead(self, s) -> bool:
        """Lock held. (size rungs) the next line's first chunk is drawn between the line on the air's chunks only when both are at the top size (the
        carried motion is size-shaped, and a size swap between chunks would cost a compile-sized pause)."""
        if self.ladder is not None and self.full_first and getattr(s, "full_lost", False):
            return True                    # (b30 FULL FIRST) the piece on the air lost ground at its size: the next one waits for its own, lower, start
        return self.ladder is not None and (int(getattr(s, "size", self.size_top)) != self.size_top or self.ladder.idx != 0)

    def _next_job(self) -> dict | None:
        """Lock held. (S4) a chunk of the next line, when it has sound for it and still wants one."""
        nx = self.next
        if nx is None or self.next_ci_n >= self._next_want():
            return None
        if self.ladder is not None and not getattr(nx, "size_set", False):
            nx.size, nx.size_set = self.size_top, True            # (size rungs) a piece drawn ahead is at the top size, for life
        if ((self.next_ci_n == 0 or getattr(nx, "redraw_pin", False))
                and float(getattr(nx, "pin_until", 0.0) or 0.0) > self.clock()):
            return None                  # (S4) its start may yet move onto her listening plate (a stall is being asked)
        warm_job = None
        if self.next_ci_n == 0 and self.warm_on:
            st, key = self._warm_for(nx)
            if st is not None:                       # (warm start) the queued piece starts warm too
                self.next_ci_n, nx.drawn, nx.warm_from, warm_job = self.lead_chunks, self.lead_chunks, key, st
                say("warm_start_used", line=nx.line, anchor=key[0], route=key[1], next=True)
        if (warm_job is None and self.next_ci_n == 0 and self.loop_no_lead and self.lead_chunks
                and getattr(nx, "loop_start_frame", None) is not None):
            self.next_ci_n, nx.drawn, nx.no_lead = self.lead_chunks, self.lead_chunks, True
        ns = chunk_samples(self.slice_len, self.fps, nx.sr)
        seg = nx.chunk(self.next_ci_n, ns, nx.final(self.idle_s))
        if seg is None:
            return None
        job = {"line": nx.line, "ci": self.next_ci_n, "samples": seg, "sr": nx.sr, "next": True, "sound": nx,
               "reset": self.next_state is None, "state": self.next_state}
        if self.ladder is not None:
            job["size"] = self.size_top
        # ^ (e4 11-29, the promote-mid-chunk fix, 77's read) the drawer state this chunk continues from travels IN the job:
        #   read at draw time, hub.next_state can already be None (a promotion between the handout and the draw)
        if self._reply_sticky(nx):
            job["use"] = "small"                   # (b26 reply_light) the reply fell behind: its next piece is drawn ahead
            #                                         on the small decoder too (work_once puts it on after the state)
        if getattr(nx, "anchor", None):
            job["anchor"] = nx.anchor
        if warm_job is not None:
            job["warm"] = warm_job
        self.next_ci_n += 1
        nx.handed = True                           # (S4) a chunk of it is with the drawer: its start is fixed
        return job

    def _promote_next(self, why: str) -> None:
        """Lock held. (S4) the next line takes the place of the line on the air, with its pictures and drawer state."""
        nx = self.next
        if nx is None:
            return
        if self.sound is not None and not getattr(self.sound, "reported", False):
            self._line_done(why)
        if self.ttl_after_sound and self.sound is not None:
            nx.after_sound = self.sound                # (b26 fault A) its wait counts from the end of THIS line's sound
        if self.keep_done and self.sound is not None and self.pictures:
            old = self.sound                          # (b26 end-of-line pictures) what the player has not yet fetched stays servable
            try:
                end_at = round(self.chunk_wall(old, self._n_sound(old, chunk_samples(self.slice_len, self.fps, old.sr))
                                               + self._tails_for(old, chunk_samples(self.slice_len, self.fps, old.sr))), 4)
            except Exception:  # noqa: BLE001
                end_at = None
            self.done_line = {"line": old.line, "t0": old.t0, "pictures": list(self.pictures), "until": round(old.wall_end(), 4),
                              "end_at": end_at, "at": self.clock(), "anchor": str(getattr(old, "anchor", "") or "")}
        self.sound, self.pictures = nx, list(self.next_pictures)
        self.next_ci, self.tails = self.next_ci_n, 0
        self.reset_due = self.next_ci_n == 0 or self.next_state is None
        self.restore_state = None if self.reset_due else self.next_state
        self.next, self.next_pictures, self.next_ci_n, self.next_state = None, [], 0, None
        nx.promoted_at = self.clock()
        self.counts["lines"] += 1
        say("next_line_promoted", line=nx.line, chunks_ready=self.next_ci, why=why)
        last = float(self.draw_s[-1]) if self.draw_s else 0.0
        fresh = self.clock() - float(getattr(self, "draw_at", -1e9)) <= FIRST_PIECE_HOLD_FRESH_S   # (77's review) not an old chunk
        if self.sized_hold:
            if nx.unscheduled:
                self._sized_check(nx, "promoted")        # (R1) the sized start supersedes the one-chunk hold
            return
        if (self.first_piece_hold and self.next_ci == 0 and nx.unscheduled and self.first_piece_hold_cap_s > 0
                and last >= self.first_piece_hold_busy_s and fresh):
            # (e4 11-29) nothing in hand on a contested card: its voice starts with one chunk of pictures in hand
            nx.hold = {"first_at": None, "last_draw_s": round(last, 3)}
            say("first_piece_hold", line=nx.line, last_draw_s=round(last, 3), cap_s=self.first_piece_hold_cap_s,
                why="promoted with 0 chunks ready, the card contested (last chunk %.2f s)" % last)

    def _store_promoted(self, line: str, ci: int, jpgs: list, draw_s: float, sound, state, dec=None) -> int:
        """Lock held. (e4 11-29, gate B pre-check read10 00:25:45 / 00:27:15) a chunk of the next line that finished AFTER
        _promote_next made that line the one on the air: it is the current line's chunk (it was counted as handed out,
        so the main drawer goes on from ci + 1), stored in the current pictures, its drawn count kept, and its drawer
        state is the one chunk ci + 1 continues from. Before, it was dropped: a hole of 28 pictures, the slot let go,
        and the rest of the piece went to her tiles."""
        base = ci * self.slice_len - self.lead_k
        for j, jpg in enumerate(jpgs):
            k = base + j
            if k >= 0:
                self.pictures.append({"k": k, "t": picture_time(sound.t0, k, self.fps),
                                      "jpg": base64.b64encode(jpg).decode("ascii")})
        self.pictures = sorted(self.pictures, key=lambda p: p["k"])[-self.keep:]
        sound.drawn = max(int(getattr(sound, "drawn", 0) or 0), ci + 1)
        sound.draw_s = getattr(sound, "draw_s", []) + [round(draw_s, 3)]
        self.draw_s = (self.draw_s + [round(draw_s, 3)])[-50:]; self.draw_at = self.clock(); self._trigger_tick()
        self._note_dec(dec, sound, draw_s)
        if self.sized_hold and ci == self.lead_chunks and sound.unscheduled:
            self._sized_check(sound, "its first chunk is drawn", own_draw_s=draw_s)
        if self.next_ci == ci + 1:                 # no later chunk of it handed out yet: ci + 1 continues from ci
            self.restore_state, self.reset_due = state, False
        self.counts["chunks"] += 1
        self.counts["pictures"] += len(jpgs)
        self.counts["promoted_while_drawn"] = self.counts.get("promoted_while_drawn", 0) + 1
        say("chunk_done", line=line, ci=ci, k_first=base, k_last=base + len(jpgs) - 1, draw_s=round(draw_s, 3),
            unscheduled=bool(sound.unscheduled), promoted=True, decoder=self.draw_dec, size=int(getattr(sound, "size", self.size_top)),
            anchor=str(getattr(sound, "anchor", "") or ""))
        say("promoted_while_drawn", line=line, ci=ci, why="promoted while drawn: stored as current")
        return len(jpgs)

    def store_next(self, line: str, ci: int, jpgs: list, draw_s: float, sound, state, dec=None) -> int:
        """(S4) a drawn chunk of the next line, and the drawer's state after it (put back when it is promoted)."""
        with self.lock:
            if self.next is None or self.next is not sound:
                if self.queued_ahead and sound is not None and self.sound is sound:
                    return self._store_promoted(line, ci, jpgs, draw_s, sound, state, dec=dec)
                say("chunk_dropped", line=line, ci=ci, why="the next line was dropped or promoted while it was drawn")
                return 0
            base = ci * self.slice_len - self.lead_k
            for j, jpg in enumerate(jpgs):
                k = base + j
                if k >= 0:
                    self.next_pictures.append({"k": k, "t": picture_time(sound.t0, k, self.fps),
                                               "jpg": base64.b64encode(jpg).decode("ascii")})
            sound.drawn = ci + 1
            self.next_state = state
            self.draw_s = (self.draw_s + [round(draw_s, 3)])[-50:]; self.draw_at = self.clock(); self._trigger_tick()
            self._note_dec(dec, sound, draw_s)
            if self.sized_hold and ci == self.lead_chunks:
                self._sized_check(sound, "its first chunk is drawn", own_draw_s=draw_s)
            say("chunk_done", line=line, ci=ci, k_first=base, k_last=base + len(jpgs) - 1, draw_s=round(draw_s, 3),
                unscheduled=True, next=True, decoder=self.draw_dec, size=int(getattr(sound, "size", self.size_top)),
                anchor=str(getattr(sound, "anchor", "") or ""))
            return len(jpgs)

    def loop_bias(self, kind: str | None = None) -> float:
        """(B) the median error of the last start predictions (actual first sound minus predicted), 0 until one is known.
        (4e) with a kind ("ready" / "plain"), the median of that kind's own errors."""
        errs = list(getattr(self, "loop_errs", [])) if kind is None else list(getattr(self, "loop_errs_kind", {}).get(kind, []))
        return round(float(np.median(errs)), 3) if errs else 0.0

    def loop_frame_at(self, clock: dict, t: float) -> int | None:
        """The loop frame on the glass at wall time t, from the bench's loop clock (it keeps playing at its fps)."""
        try:
            n = int(clock["frames"])
            return int(round(float(clock["frame"]) + (float(t) - float(clock["at"])) * float(clock.get("fps") or 24.0))) % n
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return None

    def loop_anchor(self, prefix: str, frame: int | None) -> str | None:
        """The nearest anchor of the set named prefix + frame (every Nth loop frame), or None."""
        if frame is None:
            return None
        have = sorted(int(a[len(prefix):]) for a in self.anchors if a.startswith(prefix) and a[len(prefix):].isdigit())
        if not have:
            return None
        k = min(have, key=lambda f: abs(f - frame))
        return "%s%03d" % (prefix, k)

    def _loop_start(self, body: dict, t0: float, unscheduled: bool, bias: bool = True) -> None:
        """Lock held, a new line (B1): drawn from the rest-open loop frame on the glass at its first sound."""
        clock = body.get("loop_clock") if isinstance(body, dict) else None
        if not isinstance(clock, dict):
            return
        s = self.sound
        _pose = self.pose_by_film.get(film_key(clock.get("key"))) if self.pose_by_film else None
        if _pose and _pose in self.anchors:
            # (pose set) a line over one of the pose's films starts from the pose's own still at the pose's square: no loop frames of
            # the desk set apply (they are another film's), so no end cue is set either
            s.anchor, s.anchor_pfx = _pose, ""
            say("pose_start", line=s.line, glass=clock.get("key"), anchor=_pose)
            return
        sets = dict(self.anchor_sets) or ({film_key(self.anchor_loop): ""} if self.anchor_loop else {})
        pfx = sets.get(film_key(clock.get("key")))
        if pfx is None:
            if self.loop_key_match and sets:
                # (cause D) a film with no set of its own is on the glass: its frame numbers are not any set's frames
                say("loop_start_skipped", line=s.line, glass=clock.get("key"), sets=sorted(sets),
                    why="no anchor set for the film on the glass: the line starts as before")
                return
            pfx = ""                                     # off, or a library that names no film: by number, as before
        s.anchor_pfx = pfx
        s.loop_clock = dict(clock)
        when = body.get("expected_t0")
        when = float(when) if isinstance(when, (int, float)) else (None if unscheduled else float(t0))
        if when is None:
            return
        ready = None
        expected_when = when                            # (4e) before the draw-time pin
        pad = body.get("start_pad_s")
        if unscheduled and isinstance(pad, (int, float)):
            # (B3, found live 11-25: every line 2.0 s = 48 frames after the guess) a prepared line's sound waits for its
            # first SHOWN chunk to be drawn (ready mode), so it cannot start before the quiet lead and that chunk are drawn
            # from here, + the same pad after the release. The drawing, not the bridge, set every start of pack-b3.
            draws = sorted(self.draw_s[-12:]) or [0.85]
            try:                                          # (4d / 4e) her sound waits for this many shown chunks
                want = max(1, int(body.get("ready_chunks") or 1))
            except (TypeError, ValueError):
                want = 1
            n = (0 if self.loop_no_lead else self.lead_chunks) + want
            ready = time.time() + n * draws[len(draws) // 2] + float(pad)
            when = max(when, ready)
        kind = "ready" if (ready is not None and ready > expected_when) else "plain"
        s.loop_kind = kind                              # (4e) which median corrects this kind of line
        raw = when
        if unscheduled and bias:
            when = when + self.loop_bias(kind if getattr(self, "bias_by_kind", False) else None)   # (B) corrected by the lines before
        s.loop_start_raw = raw
        f = self.loop_frame_at(clock, when)
        name = self.loop_anchor(pfx + "ro", f)
        if name:
            s.anchor, s.loop_start_frame, s.loop_start_pred_at = name, f, round(when, 3)
            say("loop_start", line=s.line, frame=f, anchor=name, expected_at=round(when, 3),
                drawn_ready_at=None if ready is None else round(ready, 3))

    def _pick_anchor(self, body: dict) -> str:
        """Lock held, a new line: the anchor it names, when it is one of the set; else the base, and a plain reason."""
        want = str((body or {}).get("anchor") or "").strip() if isinstance(body, dict) else ""
        if not want or want == "base":
            return ""
        if want in self.anchors:
            self.sound.anchor = want
            return ""
        return ("no anchor named %r (this library has: %s): the base is drawn"
                % (want, ", ".join(sorted(self.anchors)) or "none"))

    def _ttl_after_sound(self, s, born: float) -> float:
        """Lock held. (b26 fault A, ttl_after_sound) The time a promoted prepared piece's prepare_ttl_s counts from: not before
        the end of the sound of the line it was promoted after (that line's wall end now; its queued aim minus queue_gap_s,
        set when it was queued from that line's wall end, as the floor when the line before was let go before all its sound
        came). Logged once per piece. Never raises."""
        prev = getattr(s, "after_sound", None)
        end, src = 0.0, ""
        if prev is not None:
            try:
                end, src = float(prev.wall_end()), "the sound of the line before it"
            except Exception:  # noqa: BLE001 - a line with no wall end: the aim below, or its promotion
                end = 0.0
        aim = getattr(s, "queued_aim", None)
        if prev is not None and isinstance(aim, (int, float)) and float(aim) - self.queue_gap_s > end:
            end, src = float(aim) - self.queue_gap_s, "its queued aim (the line before's end when it was queued)"
        if end > born:
            if not getattr(s, "ttl_noted", False):
                s.ttl_noted = True
                say("ttl_after_sound", line=s.line, after=getattr(prev, "line", None), born_s=round(end - born, 3),
                    until=round(end + self.prepare_ttl_s, 3), why=src)
            return end
        return born

    def _say_mark(self, s, line: str, how: str, **kw) -> None:
        """Lock held. (b26 service road, cb's rule 4) one line per mark: the piece's chunks handed out so far against the chunks
        its sound needs, so ONE grep proves the mark came in time (late = false) on every piece."""
        try:
            ns = chunk_samples(self.slice_len, self.fps, s.sr)
            need = int(math.ceil(max(s.buf.size, s.sound_n) / float(ns))) if s is self.sound else None
            handed = self.next_ci if s is self.sound else self.next_ci_n
            late = bool(need is not None and s.final(self.idle_s) and handed >= need)    # a sound still arriving is not late
            say("valve_pause", line=line, pause=bool(getattr(s, "valve_pause", False)), how=how, handed=handed,
                sound_chunks=need, tails_handed=(self.tails if s is self.sound else 0), late=late,
                next_waiting=self.next is not None, **kw)
        except Exception:  # noqa: BLE001 - a log line never costs a line
            pass

    def _skip_last(self, s, ns: int, final: bool) -> bool:
        """Lock held. (b26 service road c) True when the marked piece's last chunk holds under valve_skip_empty_s of sound
        and is therefore not drawn. Never a piece's only chunk, never before the sound is all here."""
        if not (self.valve_skip_empty and final and getattr(s, "valve_pause", False)) or self.valve_skip_empty_s <= 0:
            return False
        if self.next is None or s is not self.sound:
            return False      # (b26 service road, cb's rule 2) only while a next piece waits: the last piece of a reply keeps its end
        n = int(max(s.buf.size, 0))
        rest = n % ns
        return n // ns >= 1 and 0 < rest < self.valve_skip_empty_s * s.sr

    def _breath_expected(self, s) -> bool:
        """Lock held. (b26 breath tail, cb's F2) a breath follows this piece: house-speak's mark if it has come, else THE SERVICE'S OWN
        trigger flag now. The mark for the NEXT piece arrives with its open, about 0.48 s after this sound ended, which is after the
        tail was decided when no tail is handed out; so the flag at hand-out decides, and house-speak's later post is checked against it."""
        if getattr(s, "valve_breath", False):
            return True
        if not self.valve_trigger:
            return False
        try:
            self._trigger_tick()
            if self.valve_trigger_open:
                return self._tail_forecast(s)
            return bool(self._trig.flag)
        except Exception:  # noqa: BLE001
            return False

    def _fc_resolve(self, taken: bool, line: str) -> None:
        """Lock held. Count the newest tail forecast against whether a breath was asked at the next piece's open (once per forecast)."""
        last = self._fc_last
        if last is None or last[0] == line:
            return
        self._fc_last = None
        k = ("yes" if last[1] else "no") + ("_breath" if taken else "_nobreath")
        self.fc_counts[k] = self.fc_counts.get(k, 0) + 1

    def _tail_forecast(self, s) -> bool:
        """Lock held. (b26 t3, cb's rule) Piece s's last chunks are being handed out: will a breath be taken at the NEXT piece's open? The bank at that
        open = what the next piece has drawn ahead now + what it will draw while s's sound still has to play (at the median rate); a breath when the
        drawing is slow and that bank is under the LOW mark (the piece's own need is unknown yet: the mismatch counters say how often that differs).
        Decided once per piece, logged once (breath_tail with the forecast), and resolved at the piece's next open by valve()."""
        if getattr(s, "tail_fc", None) is not None:
            return bool(s.tail_fc)
        chunk = self.slice_len / self.fps
        t = self._trig
        slow = bool(t.slow)
        if self._fc_last is not None and self._fc_last[0] != s.line:
            self._fc_resolve(False, s.line)          # the forecast before this one: no breath post came for it = no breath
        drawn = float(self.next_ci_n) * chunk if self.next is not None else 0.0
        left = max(0.0, s.wall_end() - self.clock())
        more = (left / max(float(t.rho_med or 1.0), 1.0)) if (self.next is not None and slow) else 0.0
        fc = drawn + more
        yes = bool(slow and fc < float(self._trig.low_s))
        s.tail_fc = yes
        self._fc_last = (s.line, yes)
        say("breath_tail", line=s.line, forecast_bank_s=round(fc, 3), slow=slow, low_s=self._trig.low_s, breath_expected=yes,
            next_drawn_s=round(drawn, 3), sound_left_s=round(left, 3), why="the forecast at hand-out (open rule): the flag is not read")
        return yes

    def _tails_for(self, s, ns: int | None = None) -> int:
        """The tail count the drawer uses for `s`; the answer is also kept on the line (`tails_last`: the count it actually handed out
        when its tail was decided) so a later reader (prev_end_at) takes THAT count and never asks again (cb's read-back, 12-06)."""
        n = self._tails_for_raw(s, ns)
        if s is not None:
            try:
                s.tails_last = int(n)
            except Exception:  # noqa: BLE001
                pass
        return n

    def _tails_for_raw(self, s, ns: int | None = None) -> int:
        """Lock held. The quiet tail chunks this line draws: the service's count, none for a piece marked with a planned
        pause (valve_no_tail) and none after a skipped last chunk. Off = self.tail_chunks, always."""
        if (s is not None and self.relief_valve and self.valve_no_tail and self.valve_breath_tail and self.next is not None and s is self.sound
                and not getattr(s, "valve_pause", False) and self._breath_expected(s)):
            # (b26 K1T1 t1: no breath_tail line in a whole arm) house-speak's mark for the NEXT piece arrives with its open, after the
            # tail of this one was decided, so the branch below (gated on the mark) never ran: the flag at hand-out decides alone
            s.breath_tail_drawn = True
            return 1
        if s is not None and getattr(s, "valve_pause", False) and self.relief_valve:
            waiting = self.next is not None and s is self.sound      # (cb's rule 2) judged now, when the tail would be handed out
            if self.valve_no_tail and waiting:
                if self.valve_breath_tail and self._breath_expected(s):
                    s.breath_tail_drawn = True
                    return 1                  # (b26 breath tail) a breath follows: ONE tail chunk steers the head to the clip's first frame
                return 0
            if self.valve_promote_early and waiting and s.final(self.idle_s):
                return 0              # the next piece is promoted at its last sound chunk: no tail is promised (line_end_at)
            if self.valve_skip_empty and ns and self._skip_last(s, ns, s.final(self.idle_s)):
                return 0
        return self.tail_chunks

    def _n_sound(self, s, ns: int) -> int:
        """Lock held. The chunks that hold this line's sound (a skipped near-empty last one not counted)."""
        n = int(math.ceil(max(s.buf.size, s.sound_n) / float(ns)))
        if n > 1 and self._skip_last(s, ns, s.final(self.idle_s)):
            n -= 1
        return n

    def _line_done(self, why: str) -> None:
        """Lock held. One line in the log per line: how many chunks, how fast (the proof reads the speed here)."""
        s = self.sound
        if s is None or getattr(s, "reported", False):
            return
        s.reported = True
        if not (self.stored_no_step and getattr(s, "stored", False)):
            self._ended_log, self._last_end_at = list(getattr(s, "chunk_log", [])), self.clock()      # (size rungs) the evidence for the next piece's size
            self._ended_full_lost = bool(self.full_first and getattr(s, "full_lost", False))          # (b30 FULL FIRST) it lost on the full decoder above the floor
        d = getattr(s, "draw_s", [])
        say("line_done", line=s.line, why=why, chunks=len(d),
            draw_s_median=(round(float(np.median(d)), 3) if d else None),
            draw_s_max=(round(float(max(d)), 3) if d else None), chunk_video_s=round(self.slice_len / self.fps, 3),
            **({"card": s.card_peak} if getattr(s, "card_peak", None) else {}))

    def note_peak(self, sound, peak: dict) -> None:
        """torch's own card peak for the line in hand (reset at each new line), reported once in its line_done."""
        with self.lock:
            if sound is not None and self.sound is sound and peak:
                sound.card_peak = dict(peak)

    def drop_line(self, sound, line: str, why: str) -> bool:
        """A chunk could not be drawn (the card memory limit): the line is dropped whole, as a cancel is, so the conductor
        lets go to her tiles ONCE (never a hole followed by drawn pictures again); the next line starts afresh."""
        with self.lock:
            same = (self.sound is not None and self.sound is sound) if sound is not None else \
                (self.sound is not None and self.sound.line == line)
            if not same:
                return False
            self._line_done(why)
            self.sound, self.pictures, self.next_ci, self.tails, self.reset_due = None, [], 0, 0, True
            return True

    def _new_line(self, line: str, t0: float, sr: int) -> None:
        s0 = self.sound
        self._line_done("a new line came")
        if self.queued_ahead and self.next is not None:
            # (e4 11-29, 77's read) a new line on the air (a cut-in's answer, a new reply) ends the old reply: its held
            # next piece is dropped here, never promoted later and drawn for nobody
            say("next_dropped", line=self.next.line, why="a new line came: the held piece of the reply before is dropped")
            self.next, self.next_pictures, self.next_ci_n, self.next_state = None, [], 0, None
        say("line", line=line, first_sound_heard_at=round(float(t0), 3), arrived_at=round(self.clock(), 3),
            ahead_s=round(float(t0) - self.clock(), 3))
        self.sound = LineSound(line, t0, sr, clock=self.clock, lead_s=self.lead_k / self.fps)
        if (self.reply_light_heard and self.reply_light_on and self.reply_light is not None and s0 is not None
                and not s0.unscheduled and reply_key(line) == self.reply_light and reply_key(s0.line) == self.reply_light):
            # (b26 H4) the next piece of the reply that fell behind, come just after the piece before it was heard: beside it
            gap = self.clock() - float(s0.wall_end())
            if gap <= self.reply_light_gap_s:
                self.sound.beside = s0.line
                say("reply_light_heard", line=line, beside=s0.line, reply=self.reply_light, gap_s=round(gap, 3))
        self.next_ci, self.tails, self.reset_due = 0, 0, True
        self.pictures = []
        self.counts["lines"] += 1

    def schedule(self, body: dict) -> dict:
        """A prepared line is going on the air: its first sound is heard at t0 (wall time). Its pictures keep their k."""
        line = str((body or {}).get("line") or "")
        try:
            t0 = float((body or {})["t0"])
        except (KeyError, TypeError, ValueError):
            raise BadRequest("the schedule names no usable t0")
        with self.lock:
            if self.next is not None and self.next.line == line:
                self._promote_next("a new line came")    # (S4) the next line goes on the air with what it has drawn
            s = self.sound
            if s is None or s.line != line:
                raise BadRequest("not the line in hand (it may have been cancelled or replaced)")
            if getattr(s, "hold", None) and s.hold.get("sized"):    # (R1) house-speak went on before the sized hold ended
                self._end_sized(s, round(self._drawn_s(), 3), "scheduled before the hold ended")
            elif getattr(s, "hold", None):                # (e4 11-29) house-speak went on before the hold ended
                h, s.hold = s.hold, None
                say("held_for_first_picture", line=line, held_s=round(self.clock() - h["first_at"], 3) if h["first_at"] else 0.0,
                    in_hand_s=round(self._drawn_s(), 3), why="scheduled before the hold ended")
            s.t0, s.unscheduled = t0, False
            pred = getattr(s, "loop_start_raw", None)
            if pred is not None:
                # (B, his live 1.0.18, 11-26: every prepared line started 1.6 s = 38 loop frames EARLIER than predicted)
                # the error is kept, and the next lines' start frames are corrected by its median
                self.loop_errs = (getattr(self, "loop_errs", []) + [round(t0 - float(pred), 3)])[-LOOP_ERR_KEEP:]
                kind = getattr(s, "loop_kind", "plain")
                ek = getattr(self, "loop_errs_kind", {})
                ek[kind] = (ek.get(kind, []) + [round(t0 - float(pred), 3)])[-LOOP_ERR_KEEP:]
                self.loop_errs_kind = ek
                aimed = getattr(s, "loop_start_pred_at", None)
                say("loop_start_error", line=line, error_s=round(t0 - float(pred), 3),
                    frames=round((t0 - float(pred)) * 24.0, 1), bias_now_s=self.loop_bias(), kind=kind,
                    bias_kind_s=self.loop_bias(kind),
                    aimed_error_s=None if aimed is None else round(t0 - float(aimed), 3),     # (4e) what lands on the glass
                    aimed_frames=None if aimed is None else round((t0 - float(aimed)) * 24.0, 1))
            for pic in self.pictures:
                pic["t"] = picture_time(t0, pic["k"], self.fps)
            say("scheduled", line=line, first_sound_heard_at=round(t0, 3), ahead_s=round(t0 - self.clock(), 3),
                drawn_s=round(self._drawn_s(), 3))
            return {"ok": True, "line": line, "drawn_s": round(self._drawn_s(), 3)}

    def cancel(self, body: dict) -> dict:
        """A prepared line will never be heard: drop it (its sound and pictures); the next line starts the drawer afresh."""
        line = str((body or {}).get("line") or "")
        # (e4 11-28, QUEUED_AHEAD) a cancel of NAME also drops house-speak's own split of that piece, NAME-s2, NAME-s3 ...
        hit = (lambda n: n == line or (bool(line) and n.startswith(line + "-s"))) if self.queued_ahead else (lambda n: n == line)
        dropped = False
        with self.lock:
            if self.dead_line and line:
                now = self.clock()
                self.cancelled_at = {n: t for n, t in self.cancelled_at.items() if now - t < CANCEL_TOMBSTONE_S}
                self.cancelled_at[line] = now
                for x in (self.next, self.sound):
                    if x is not None and hit(x.line):
                        self.cancelled_at[x.line] = now
            if self.next is not None and hit(self.next.line):
                say("line_done", line=self.next.line, why="cancelled", chunks=self.next_ci_n, next=True)
                self.next, self.next_pictures, self.next_ci_n, self.next_state = None, [], 0, None
                dropped = True
                if not self.queued_ahead:
                    return {"ok": True, "line": line, "dropped": True}
            if self.sound is not None and hit(self.sound.line):
                self._line_done("cancelled")
                self.sound, self.pictures, self.next_ci, self.tails, self.reset_due = None, [], 0, 0, True
                return {"ok": True, "line": line, "dropped": True}
        return {"ok": True, "line": line, "dropped": dropped}

    def let_go(self, body: dict) -> dict:
        """(R2) POST /line/let_go {"line"}: the player let this line on the air go to her tiles. Nothing more is drawn for it
        (no chunk, no tail); a queued piece beside it is KEPT and takes the card at once (never a cancel, which drops it).
        A let-go for a line that is not on the air changes nothing."""
        line = str((body or {}).get("line") or "")
        with self.lock:
            if not self.dead_line:
                return {"ok": True, "line": line, "dead": False, "note": "dead_line is off here"}
            s = self.sound
            if s is None or not self._is(line) or s.unscheduled:
                return {"ok": True, "line": line, "dead": False, "note": "not the line on the air"}
            self.dead_lines = (self.dead_lines + [s.line] + sorted(s.aliases))[-16:]
            s.dead = True
            drawn = int(getattr(s, "drawn", 0) or 0)
            self._line_done("let go by the player")
            nx = self.next
            self.counts["let_go"] = self.counts.get("let_go", 0) + 1
            say("line_let_go", line=s.line, chunks_drawn=drawn, next=nx.line if nx is not None else None,
                why="the player let it go: nothing more is drawn for it")
            if nx is not None and self.prepare_next:
                self._promote_next("the line before it was let go")
            else:
                self.sound, self.pictures, self.next_ci, self.tails, self.reset_due = None, [], 0, 0, True
            return {"ok": True, "line": line, "dead": True, "next": nx.line if nx is not None else None}

    def recue(self, body: dict) -> dict:
        """(S4, the stall) POST /line/recue {"line", "pin" | "unpin" | "loop_clock" + "expected_t0"} for a PREPARED piece none
        of whose chunks is handed to the drawer yet (else {"recued": false}: its start is fixed). "pin": its first chunk
        waits up to RECUE_PIN_S while house-speak asks the player for a stall; "unpin": it goes on; a loop clock + expected
        first sound: its start is chosen again (the rest-open loop frame on the glass then, e.g. her listening plate frame 0
        where the stall lands), no start bias applied, and a queued piece's aim moves there too."""
        line = str((body or {}).get("line") or "") if isinstance(body, dict) else ""
        with self.lock:
            nx = self.next
            is_next = nx is not None and nx.line == line
            tgt = nx if is_next else (self.sound if (self._is(line) and self.sound.unscheduled) else None)
            if tgt is None:
                return {"ok": True, "line": line, "recued": False, "recuable": False, "why": "not a prepared piece in hand"}
            handed = bool(getattr(tgt, "handed", False)) or (is_next and self.next_ci_n > 0)
            # (b26 2026-12-05, HOUSE_STALL_START_FOLLOWS_GLASS: house-speak's half sends "whole_land" only with its switch on)
            # a held piece under a pause clip left only at its end is drawn again from that clip's landing, with or
            # without stall_redraw; a body without whole_land: today
            redraw = handed and bool(body.get("redraw")) and (self.stall_redraw or bool(body.get("whole_land")))
            if redraw and body.get("pin"):
                tgt.pin_until, tgt.redraw_pin = self.clock() + RECUE_PIN_S, True     # no more chunks from its old start
                say("recue_pin", line=line, for_s=RECUE_PIN_S, redraw=True, chunks_drawn=int(getattr(tgt, "drawn", 0) or 0))
                return {"ok": True, "line": line, "recued": False, "recuable": True, "pinned": True, "redraw": True}
            if handed and not redraw:
                tgt.pin_until = 0.0
                return {"ok": True, "line": line, "recued": False, "recuable": False,
                        "why": "its first chunk is drawn: its start is fixed"}
            if body.get("pin"):
                tgt.pin_until = self.clock() + RECUE_PIN_S
                say("recue_pin", line=line, for_s=RECUE_PIN_S)
                return {"ok": True, "line": line, "recued": False, "recuable": True, "pinned": True}
            clock = body.get("loop_clock")
            exp = body.get("expected_t0")
            if body.get("unpin") or not isinstance(clock, dict) or not isinstance(exp, (int, float)):
                tgt.pin_until = 0.0
                return {"ok": True, "line": line, "recued": False, "recuable": True, "unpinned": True}
            if not self.loop_on:
                tgt.pin_until = 0.0
                return {"ok": True, "line": line, "recued": False, "recuable": True, "why": "loop anchors are off here"}
            before = getattr(tgt, "anchor", None)
            dropped = None
            if redraw:
                tgt, dropped = self._redraw(tgt, is_next)
            was_pred = getattr(tgt, "loop_start_pred_at", None)
            tgt.loop_start_pred_at = None
            cur = self.sound
            self.sound = tgt
            try:
                self._loop_start({"loop_clock": clock, "expected_t0": float(exp)}, 0.0, True, bias=False)
            finally:
                self.sound = cur
            tgt.pin_until = 0.0
            if tgt.loop_start_pred_at is None:        # no anchor for that frame: the start stays as it was
                tgt.loop_start_pred_at = was_pred
                return {"ok": True, "line": line, "recued": False, "recuable": True,
                        "why": "no rest-open anchor for that loop frame"}
            tgt.loop_start_raw = None                 # the stall's landing is not house-speak's guess: no bias error kept
            if is_next and self.queued_ahead:
                tgt.queued_aim = round(float(exp), 3)
            tgt.pin_until = 0.0
            moved = getattr(tgt, "anchor", None)
            say("recued", line=line, anchor=moved, was=before, frame=getattr(tgt, "loop_start_frame", None),
                expected_at=round(float(exp), 3), **({"redrawn": dropped} if dropped is not None else {}))
            return {"ok": True, "line": line, "recued": True, "recuable": True, "anchor": moved,
                    **({"redrawn": dropped} if dropped is not None else {}), **self._aim_field(tgt)}

    def _redraw(self, tgt, is_next: bool):
        """Lock held. (redraw from the plate) A prepared piece starts again: a fresh copy of its sound object (so a chunk of
        the old start still with the drawer is dropped when it comes back), nothing drawn, its sized hold armed again.
        Returns (the new object, chunks thrown away)."""
        import copy  # noqa: PLC0415
        ns = copy.copy(tgt)
        ns.seen, ns.aliases, ns.joins = set(tgt.seen), set(tgt.aliases), dict(tgt.joins)
        dropped = int(getattr(tgt, "drawn", 0) or 0)
        card = round(float(sum(getattr(tgt, "draw_s", []) or [])), 3)
        ns.drawn, ns.handed, ns.draw_s, ns.redraw_pin, ns.pin_until = 0, False, [], False, 0.0
        for attr in ("no_lead", "primed_lead", "loop_cued", "judged"):
            if hasattr(ns, attr):
                setattr(ns, attr, False)
        ns.light_head_to = None
        if self.sized_hold:
            n = max(int((getattr(tgt, "hold", None) or {}).get("n") or 0), self._sized_n(ns))
            ns.hold, ns.hold_done = ({"first_at": None, "n": n, "sized": True, "since": self.clock(), "last_draw_s": 0.0}
                                     if n > 0 else None), n <= 0
        if is_next:
            self.next, self.next_pictures, self.next_ci_n, self.next_state = ns, [], 0, None
        else:
            self.sound, self.pictures, self.next_ci, self.tails, self.reset_due = ns, [], 0, 0, True
            self.restore_state, self.primed = None, None
        self.counts["redraws"] = self.counts.get("redraws", 0) + 1
        say("redraw", line=ns.line, chunks_dropped=dropped, video_dropped_s=round(dropped * self.slice_len / self.fps, 3),
            card_dropped_s=card, next=is_next, why="the stall lands her on the plate: drawn again from there")
        return ns, dropped

    def _drawn_s(self) -> float:
        """Lock held. Seconds of video drawn for the line in hand."""
        n = int(getattr(self.sound, "drawn", 0) or 0) if self.sound is not None else 0
        return n * self.slice_len / self.fps

    def _is(self, line: str) -> bool:
        """Lock held. The line in hand, by its name or the prepared name it had before the player adopted it."""
        s = self.sound
        return s is not None and bool(line) and (s.line == line or line in s.aliases)

    def line_state(self, line: str) -> dict:
        out = self._line_state(line)
        with self.lock:
            # (the stall's land, builder S 11-29) the loop frame this piece's drawing starts on, and its film: the player
            # lands her there when its pictures are in hand (HOUSE_SPEAK_STALL_LAND); none when it started with no anchor
            tgt = self.next if (self.next is not None and self.next.line == line) else (self.sound if self._is(line) else None)
            f = getattr(tgt, "loop_start_frame", None) if tgt is not None else None
            if f is not None:
                out["start_frame"] = int(f)
                out["start_loop"] = str((getattr(tgt, "loop_clock", None) or {}).get("key") or "")
            if self.relief_valve:
                if self.valve_brain:
                    self._vb["touch"] = self.clock()
                out["valve"] = self._valve_fields(line, tgt)          # (b26 relief valve) only with its switch on
        return out

    def _trigger_bank(self) -> float:
        """Lock held. (b26 pause trigger) The pictures in hand ahead of now: the line on the air's drawn-and-not-yet-shown time,
        plus what the next piece has drawn ahead of it (its chunks follow the line's last picture). 0 with nothing on the air."""
        s = self.sound
        bank = 0.0
        if s is not None and not getattr(s, "unscheduled", False) and not getattr(s, "reported", False):
            bank = max(0.0, self.chunk_wall(s, self.next_ci) - self.clock())
        if self.next is not None:
            bank += float(self.next_ci_n) * self.slice_len / self.fps
        return bank

    def _trigger_tick(self) -> None:
        """Lock held (or called under it). Update the flag from the newest chunks and the bank now. Never raises."""
        if not self.valve_trigger:
            return
        try:
            chunk = self.slice_len / self.fps
            q = self._valve_quiet_s(self.draw_dec or "full") / chunk
            f0, s0 = self._trig.flag, self._trig.slow
            bank = self._trigger_bank()
            self._trig.update([x / chunk for x in self.draw_s[-self._trig.n:]], bank, q)
            self._load_note(bool(self._trig.slow))
            if (self._trig.flag, self._trig.slow) != (f0, s0):       # (b26 t3 logging) every change, with the bank and median it used
                say("trigger_tick", flag=bool(self._trig.flag), slow=bool(self._trig.slow), was_flag=bool(f0), was_slow=bool(s0),
                    bank_s=round(bank, 3), rho_med=None if self._trig.rho_med is None else round(self._trig.rho_med, 4),
                    cooling=bool(self._trig.cooling), armings=self._trig.armings, sound=getattr(self.sound, "line", None),
                    sound_unscheduled=bool(getattr(self.sound, "unscheduled", False)), next_drawn_chunks=int(self.next_ci_n) if self.next is not None else 0)
        except Exception:  # noqa: BLE001 - the flag never costs a chunk
            pass

    def _load_note(self, slow: bool) -> None:
        """(b26 12-06, cb's F2 finding: the load was known 9-13 s before the bridge took its next piece and nobody published it)
        HOUSE_FLASHHEAD_LOAD_NOTE=1 (default off): the moment the median turns slow the service writes <state home>/logs/relief-valve-load-svc.json
        {t, loaded, until}; refreshed at most every 5 s while slow; a flip back to quiet writes loaded false. `until` = now + the stand rule (20 s),
        so a load that goes away expires by itself. house-speak's own record (written at each open) is a separate file; the bridge reads both.
        Never raises, never costs a chunk."""
        try:
            if os.environ.get("HOUSE_FLASHHEAD_LOAD_NOTE", "0").strip().lower() not in ("1", "true", "yes", "on"):
                return
            now = time.time()
            last = getattr(self, "_load_note_at", None)
            was = getattr(self, "_load_note_slow", None)
            if slow == was and not (slow and (last is None or now - last >= 5.0)):
                return
            self._load_note_at, self._load_note_slow = now, slow
            path = os.environ.get("HOUSE_FLASHHEAD_LOAD_NOTE_FILE", "").strip()
            if not path:
                lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
                if lib not in sys.path:
                    sys.path.insert(0, lib)
                import crissa_home
                path = os.path.join(str(crissa_home.HOME), "logs", "relief-valve-load-svc.json")
            stand = float(os.environ.get("HOUSE_RELIEF_VALVE_LOAD_STAND_S", "20") or 20)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"t": round(now, 3), "loaded": bool(slow), "until": round(now + (stand if slow else 0.0), 3), "src": "service"}, f)
            os.replace(tmp, path)
        except Exception:  # noqa: BLE001
            pass

    def _valve_fields(self, line: str, tgt) -> dict:
        """Lock held. (b26 relief valve) What house-speak's one decision reads at a piece's open: the decoder that will
        draw it (light when the service is on the small decoder or the reply is marked for it), that decoder's quiet rate
        at this face size (its quiet draw time per 1.12 s chunk; no dial = 1.0), the last four chunks' rates, her brain
        writing (None: not measured), and the most shown pictures the service keeps ahead of a piece (lead_cap_s)."""
        chunk = self.slice_len / self.fps
        rk = reply_key(line)
        light = bool(self.light_now) or bool(self.reply_light_on and rk is not None and self.reply_light == rk)
        dec = "light" if light else "full"
        dec_now = dec
        if self.valve_catchup and dec == "full" and self.fallback_on and self.light_losing:
            dec = "light"                      # (E3 fix 2) the service's own catch-up: it goes light when it loses ground
        sz_now = None
        if self._honest():
            dec = "light" if light else "full"           # (b30 VALVE HONEST) no forecast on a light catch-up that FULL FIRST turned off
            dec_now = dec
            sizes = list(getattr(self, "_valve_sizes", None) or [])
            sz_now = int(sizes[-1]) if sizes else int(self.size)
        q = self._valve_quiet_s(dec, sz_now)
        return {"dec": dec,
                **({"dec_now": dec_now} if self.valve_catchup else {}), "size": int(sz_now if sz_now is not None else self.size), "quiet_s": round(float(q), 3), "rho_quiet": round(float(q) / chunk, 4),
                # the last four chunks' rates, only while fresh (a line left to the tiles draws nothing: after
                # VALVE_RECENT_FRESH_S of no drawing the forecast is the quiet rate again, so the drawn head is tried again)
                "recent_rho": (self._valve_recent_for(tgt, chunk, q) if self._valve_recent_stand() else []),
                "writing": self._brain_writing(),
                **({"brain_reqs": self._vb.get("n"), "brain_polls": int(self._vb.get("polls") or 0),
                    "brain_quiet_s": (round(self.clock() - float(self._vb["loaded_at"]), 3)
                                      if self._vb.get("loaded_at") is not None else None)} if self.valve_brain else {}),
                "cap_bank_s": round(float(self.lead_cap_s or self.queue_ahead_s), 3),
                "ahead_s": round(float(getattr(tgt, "valve_ahead_s", 0.0) or 0.0), 3) if tgt is not None else 0.0,
                "own_chunks": len(getattr(tgt, "valve_own", None) or []) if tgt is not None else 0,
                **(self._trigger_fields() if self.valve_trigger else {})}

    def _trigger_fields(self) -> dict:
        """Lock held. The flag as house-speak reads it (the fresh bank and median are taken now, so a poll between chunks counts)."""
        self._trigger_tick()
        t = self._trig
        return {"trigger": {"on": True, "flag": bool(t.flag), "bank_s": None if t.bank_s is None else round(t.bank_s, 3),
                            "rho_med": None if t.rho_med is None else round(t.rho_med, 4), "n": t.n, "low_s": t.low_s, "high_s": t.high_s,
                            "armings": t.armings, "breaths": t.breaths, "cooling": bool(t.cooling),
                            "slow": bool(t.slow), "open": bool(self.valve_trigger_open), "forecast": dict(self.fc_counts)}}

    def _honest(self) -> bool:
        """(b30 VALVE HONEST) the valve reads the drawing as it is: FULL FIRST on, its light route off, the switch on."""
        return bool(self.valve_honest and self.full_first and not self.ff_light)

    def _build_quiet_by(self) -> None:
        """(b30 12-22) sized_hold_quiet_by from quiet_dial(): the table of the decoder really in use."""
        self.sized_hold_quiet_by = {}
        for dec in ("full", "light"):
            v = quiet_dial(self._dial_cfg, dec, self.size, self.fast_dials)
            if v is not None and float(v) > 0:
                self.sized_hold_quiet_by[dec] = float(v)

    def quiet_dials_row(self) -> dict:
        d = {"%s_%d" % (dec, sz): quiet_dial(self._dial_cfg, dec, sz, self.fast_dials) for dec in ("full", "light") for sz in (512, 448)}
        d["table"] = "fast" if self.fast_dials else "stock"
        return d

    def set_fast_dials(self, fast: bool) -> None:
        """(b30 12-22) the drawer tells the Hub whether the fast decoder is really in use (its install fell back at init = False)."""
        fast = bool(fast)
        with self.lock:
            if fast == self.fast_dials:
                return
            self.fast_dials = fast
            self._build_quiet_by()
        say("quiet_dials", **self.quiet_dials_row())

    def _valve_quiet_s(self, dec: str, size=None) -> float:
        """Lock held. A decoder's quiet draw time per chunk at this face size (its dial; no dial = the chunk's length). (b30 VALVE HONEST) with `size` given and the
        switch honest, the table of THAT size (a chunk drawn at 448 is read against 448's quiet time, not the top size's)."""
        chunk = self.slice_len / self.fps
        if size is not None and self._honest() and int(size) != int(self.size):
            v = quiet_dial(self._dial_cfg, dec, size, self.fast_dials)
            if v:
                return float(v)
        q = self.sized_hold_quiet_by.get(dec)
        if q is None:
            q = float(quiet_dial(self._dial_cfg, dec, self.size, self.fast_dials) or chunk)
        return float(q)

    def _valve_recent_for(self, tgt, chunk: float, q: float) -> list:
        """Lock held. (E4 fixes 2 and 3) the rates the forecast reads: a piece's OWN chunks (two or more, valve_own) before
        the line's last four, each read against the quiet time of the decoder that drew it; a rate over 1.0 is then put
        through the margin (valve_margin): the piece must fit with that share of its length to spare."""
        own = list(getattr(tgt, "valve_own", None) or []) if (tgt is not None and self.valve_own) else []
        if len(own) >= 2:
            rs = self._valve_recent(chunk, q, [x for x, _ in own][-4:], [d for _, d in own][-4:],
                                    list(getattr(tgt, "valve_own_sizes", None) or [])[-4:] or None)
        else:
            rs = self._valve_recent(chunk, q)
        return [self._valve_margin_rate(x) for x in rs]

    def _valve_margin_rate(self, x: float) -> float:
        """Lock held. (E4 fix 3) a measured rate x over 1.0 as the rate at which the bank carries the piece with
        valve_margin of its length to spare: 1 - 1/rho' = (1 + m)(1 - 1/x). At 1.28 and 5 %: 1.2986."""
        m = float(self.valve_margin or 0.0)
        if m <= 0.0 or x <= 1.0:
            return x
        d = 1.0 - (1.0 + m) * (1.0 - 1.0 / x)
        return round(1.0 / d, 4) if d > 0.05 else 20.0

    def _valve_recent(self, chunk: float, q: float, xs=None, decs=None, sizes=None) -> list:
        """Lock held. The last four chunks' rates. (E3 fix 2, valve_catchup) each read against the quiet time of the decoder
        that drew it and put on the forecast decoder's scale (q): a full chunk at its own quiet 1.22 s reads as the light
        decoder's quiet 0.857, so only a really slower card takes over the forecast. Off: the raw rates (E2)."""
        xs = [float(x) for x in (self.draw_s[-4:] if xs is None else xs)]
        if not self.valve_catchup:
            return [round(x / chunk, 4) for x in xs]
        decs = list((getattr(self, "_valve_decs", None) if decs is None else decs) or [])[-len(xs):] if xs else []
        decs = [None] * (len(xs) - len(decs)) + decs
        if self._honest():
            szs = list((getattr(self, "_valve_sizes", None) if sizes is None else sizes) or [])[-len(xs):] if xs else []
            szs = [None] * (len(xs) - len(szs)) + szs
            return [round(x / self._valve_quiet_s(d or self.draw_dec or "full", z) * q / chunk, 4) for x, d, z in zip(xs, decs, szs)]
        return [round(x / self._valve_quiet_s(d or self.draw_dec or "full") * q / chunk, 4) for x, d in zip(xs, decs)]

    def _valve_recent_stand(self) -> bool:
        """Lock held. (b26 relief valve) Do the last measured chunk rates still stand? Fresh: within VALVE_RECENT_FRESH_S of
        a draw. (valve_brain) also while her brain's load page shows requests and for VALVE_BRAIN_QUIET_S after it goes
        quiet, but never past VALVE_TILES_RETRY_S with nothing drawn (one retry anyway)."""
        age = self.clock() - float(getattr(self, "draw_at", -1e9) or -1e9)
        if age <= VALVE_RECENT_FRESH_S:
            return True
        if not self.valve_brain or age >= VALVE_TILES_RETRY_S:
            return False
        la = self._vb.get("loaded_at")
        return la is not None and self.clock() - float(la) < VALVE_BRAIN_QUIET_S

    def _valve_brain_active(self) -> bool:
        """(valve_brain) a line on the air or queued, fed or asked about within VALVE_BRAIN_TOUCH_S: only then is the
        load page read (she idle = no poll, so the brain's scheduler sleeps)."""
        now = self.clock()
        touch = self._vb.get("touch")
        if touch is None or now - float(touch) > VALVE_BRAIN_TOUCH_S:
            return False
        if self.next is not None:
            return True
        s = self.sound
        if s is None:
            return False
        if self.valve_held and getattr(s, "unscheduled", False):
            return True          # (E4 fix 1) a promoted piece not yet on the air (no wall times) is held: the page is read
        try:
            return (not s.ended) or now < s.wall_end() + 1.0
        except Exception:  # noqa: BLE001
            return False

    def _valve_brain_poll_once(self) -> bool:
        """(valve_brain) one read of her brain's load page when a line is on the air or queued. True = it was read."""
        with self.lock:
            active = self._valve_brain_active()
        if not active:
            return False
        try:
            if self._valve_fetch is not None:
                d = self._valve_fetch()
            else:
                with urllib.request.urlopen(self.busy_url, timeout=0.3) as r:
                    d = json.loads(r.read() or b"{}")
            n = sum(int(x.get("num_running_reqs") or 0) + int(x.get("num_waiting_reqs") or 0)
                    for x in ((d or {}).get("loads") or []))
        except Exception:  # noqa: BLE001 - no answer: not measured (the rates fall back by their own age)
            n = None
        with self.lock:
            now = self.clock()
            self._vb["polls"] = int(self._vb.get("polls") or 0) + 1
            self._vb["n"], self._vb["at"] = n, now
            if n:
                self._vb["loaded_at"] = now
        return True

    def _valve_brain_loop(self) -> None:
        while True:
            try:
                self._valve_brain_poll_once()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(float(getattr(self, "busy_poll_s", 0.25) or 0.25))

    def _prev_end_fields(self, tgt) -> dict:
        """Lock held. (b26 K1T1, cb's ruling c) when the piece on the air BEFORE `tgt` ends its sound (+ its tail): house-speak starts a
        breath's clip ask at that wall time instead of being refused 'on the air' three times and winning by a retry 0.4-0.6 s late.
        {} when nothing is on the air before tgt or the end is not known yet. Never raises."""
        try:
            cur = self.sound
            if cur is None or cur is tgt or getattr(cur, "reported", False) or getattr(cur, "unscheduled", False):
                return {}
            if not cur.final(self.idle_s):
                return {}
            ns = chunk_samples(self.slice_len, self.fps, cur.sr)
            tails = getattr(cur, "tails_last", None)      # the count the drawer actually decided: this reader changes NO state
            if tails is None:
                return {}
            return {"prev_end_at": round(self.chunk_wall(cur, self._n_sound(cur, ns) + int(tails)), 4)}
        except Exception:  # noqa: BLE001
            return {}

    def valve(self, body: dict) -> dict:
        """(b26 relief valve) POST /line/valve {line, ahead_s}: the piece under the valve's hold is drawn ahead to ahead_s
        of shown pictures (never past lead_cap_s); 0 clears it. {line, tiles: why}: house-speak's valve found that no stall
        can buy this piece its drawn face (his 3-minute rule): the piece is DECLINED (her tiles paint it from its start,
        nothing more is drawn for it), as the service's own slow-drawing decline does. Off: refused, nothing changes."""
        if not self.relief_valve:
            return {"ok": False, "why": "the relief valve is off"}
        line = str((body or {}).get("line") or "")
        try:
            want = max(0.0, float((body or {}).get("ahead_s") or 0.0))
        except (TypeError, ValueError):
            raise BadRequest("ahead_s is not a number")
        with self.lock:
            tgt = self.next if (self.next is not None and self.next.line == line) else (self.sound if self._is(line) else None)
            if tgt is None:
                return {"ok": False, "line": line, "why": "not a piece in hand"}
            tiles = str((body or {}).get("tiles") or "")
            if tiles:
                why = "the relief valve: " + tiles[:200]
                tgt.declined = why
                self.decline_at = self.clock()
                say("declined", line=line, by="valve", why=why)
                if tgt is self.sound:
                    self._line_done("declined: " + why)
                return {"ok": True, "line": line, "declined": why}
            if self.valve_trigger:
                self._fc_resolve(bool((body or {}).get("breath")), line)        # (b26 t3) the tail forecast against what house-speak did
            if (body or {}).get("breath") and self.valve_trigger:
                self._trig.take_breath()                   # (b26 K1T1 t1) taking a breath clears the flag, wherever the mark landed
                say("breath_taken", line=line, breaths=self._trig.breaths, armings=self._trig.armings, flag=bool(self._trig.flag),
                    slow=bool(self._trig.slow), pause_before=bool((body or {}).get("pause_before")), sound=getattr(self.sound, "line", None),
                    sound_reported=bool(getattr(self.sound, "reported", False)))
            if (body or {}).get("pause_before"):
                # (b26 service road) house-speak's hold is asked for THIS piece's open: the line on the air before it is the one
                # a planned pause follows at once
                cur = self.sound
                if cur is not None and cur is not tgt and not getattr(cur, "reported", False):
                    cur.valve_pause = True
                    cur.valve_breath = bool((body or {}).get("breath"))
                    if self.valve_breath_tail:         # (b26 breath tail, one line per breath) tail drawn yes / no, the still used
                        say("breath_tail", line=cur.line, breath=bool(cur.valve_breath), tail_drawn=bool(getattr(cur, "breath_tail_drawn", False)),
                            still=(self.loop_anchor(getattr(cur, "anchor_pfx", "") + "pl", self.breath_start_frame)
                                   if getattr(cur, "breath_tail_drawn", False) else None),
                            note=("a tail drawn for a breath that was not taken (one chunk)" if getattr(cur, "breath_tail_drawn", False) and not cur.valve_breath
                                  else "a breath with no tail: the clip's own fade" if cur.valve_breath and not getattr(cur, "breath_tail_drawn", False) else "ok"))
                    self._say_mark(cur, cur.line, "before", before=line)
                else:
                    say("pause_before_skipped", line=line, breath=bool((body or {}).get("breath")),
                        why=("no line on the air" if cur is None else "the piece itself is the line on the air" if cur is tgt
                             else "the line before already reported (its sound is over): its tail was decided without this mark"),
                        before=getattr(cur, "line", None))
            if "pause" in (body or {}):
                tgt.valve_pause = bool((body or {}).get("pause"))      # (b26 service road) a planned pause follows this piece
                tgt.valve_breath = bool((body or {}).get("pause")) and bool((body or {}).get("breath"))
                self._say_mark(tgt, line, "own")
            cap = float(self.lead_cap_s or self.queue_ahead_s)
            if ("pause" in (body or {}) or (body or {}).get("pause_before")) and "ahead_s" not in (body or {}):
                # (b26 service road, cb's read-back of 3b) a mark ALONE: the piece's drawn-ahead target is left as it was (an
                # absent ahead_s is not "0, clear it"), no valve_ahead line
                return {"ok": True, "line": line, "marked": True, "ahead_s": round(float(getattr(tgt, "valve_ahead_s", 0.0) or 0.0), 3),
                        "cap_s": cap, "note": "a mark alone: the drawn-ahead target is unchanged"}
            tgt.valve_ahead_s = min(want, cap)
            say("valve_ahead", line=line, ahead_s=round(tgt.valve_ahead_s, 3), asked_s=round(want, 3), cap_s=cap)
            return {"ok": True, "line": line, "ahead_s": round(tgt.valve_ahead_s, 3), "cap_s": cap, **self._prev_end_fields(tgt)}

    def _line_state(self, line: str) -> dict:
        with self.lock:
            nx = self.next
            if nx is not None and nx.line == line:                # (S4) the next line, drawn ahead beside the one on the air
                drawn = int(getattr(nx, "drawn", 0) or 0)
                shown_n = max(0, drawn - self.lead_chunks) * self.slice_len / self.fps
                if self.sized_hold:                               # (R1) a piece still "next" is held too
                    self._sized_check(nx, "asked while next")
                    held = self._held(nx, shown_n)
                    if held:
                        return {"line": line, "in_hand": True, "next": True, "unscheduled": True, **self._aim_field(nx),
                                "drawn_s": round(drawn * self.slice_len / self.fps, 3), "sound_s": round(nx.have_s(), 3),
                                "lead_chunks": self.lead_chunks, **self._hold_fields(nx, shown_n),
                                "shown_drawn_s": round(max(0.0, shown_n - nx.hold["n"] * self.slice_len / self.fps), 3)}
                return {"line": line, "in_hand": True, "next": True, "unscheduled": True,
                        **self._aim_field(nx),
                        "drawn_s": round(drawn * self.slice_len / self.fps, 3), "sound_s": round(nx.have_s(), 3),
                        "lead_chunks": self.lead_chunks,
                        "shown_drawn_s": round(shown_n, 3)}
            s = self.sound
            if not self._is(line):
                return {"line": line, "in_hand": False, "drawn_s": 0.0}
            drawn = int(getattr(s, "drawn", 0) or 0)
            shown = max(0, drawn - self.lead_chunks) * self.slice_len / self.fps
            if self.sized_hold and s.unscheduled:
                self._sized_check(s, "asked")
            held = self._held(s, shown)
            if held and s.hold.get("sized"):
                return {"line": line, "in_hand": True, "unscheduled": True, "drawn_s": round(self._drawn_s(), 3),
                        **self._aim_field(s), "sound_s": round(s.have_s(), 3), "lead_chunks": self.lead_chunks,
                        **({"declined": s.declined} if getattr(s, "declined", "") else {}),
                        **self._hold_fields(s, shown),
                        "shown_drawn_s": round(max(0.0, shown - s.hold["n"] * self.slice_len / self.fps), 3)}
            return {"line": line, "in_hand": True, "unscheduled": bool(s.unscheduled), "drawn_s": round(self._drawn_s(), 3),
                    **(self._aim_field(s) if s.unscheduled else {}),
                    "sound_s": round(s.have_s(), 3), "lead_chunks": self.lead_chunks,
                    **({"declined": s.declined} if getattr(s, "declined", "") else {}),
                    **({"hold_s": self.first_piece_hold_cap_s} if held else {}),
                    # (a2) what house-speak waits for: video drawn past the quiet lead (shown pictures)
                    "shown_drawn_s": round(max(0.0, shown - (self.slice_len / self.fps if held else 0.0)), 3)}

    # ---- (R1) the sized start ---------------------------------------------------------------------------------------
    def _note_est(self, s, body: dict) -> None:
        """Lock held. (R1) house-speak's estimate of the piece's length (its first feed: characters / 16.5)."""
        try:
            v = (body or {}).get("est_s") if isinstance(body, dict) else None
            if v is not None and float(v) > 0:
                s.est_s = float(v)
        except (TypeError, ValueError):
            pass

    def _est_of(self, s) -> float:
        """Lock held. (R1) The piece's length, best known: the length the voice said (/line/end), else the larger of
        house-speak's estimate and the sound here so far."""
        if getattr(s, "sound_n", 0):
            return max(0.0, s.sound_n / float(s.sr) - s.lead_s)
        return max(float(getattr(s, "est_s", 0.0) or 0.0), s.have_s() - s.lead_s)

    def _sized_n(self, s) -> int:
        """Lock held. (R1) N more chunks in hand at its start: ceil((est x k + margin) / chunk), 1..max, never more chunks
        than the piece has after its first (0 = a piece too short to hold)."""
        chunk = self.slice_len / self.fps
        est = self._est_of(s)
        n = int(math.ceil((est * self.sized_hold_k + self.sized_hold_margin_s) / chunk - 1e-9))
        n = max(1, min(self.sized_hold_max, n))
        whole = int(math.ceil(est / chunk - 1e-9))
        return max(0, min(n, whole - 1))

    def _card_contested(self) -> tuple[bool, float]:
        """Lock held. The first piece hold's test: the drawer's last chunk, ended within FIRST_PIECE_HOLD_FRESH_S, took
        first_piece_hold_busy_s or more. (b26 H1) with sized_hold_quiet: its own decoder's line at this size."""
        last = float(self.draw_s[-1]) if self.draw_s else 0.0
        if self.decline_contested_s > 0 and self.clock() - float(self.decline_at) <= self.decline_contested_s:
            return True, last                       # (12-07, job 14) just after a decline: the card is contested, whatever the last chunk's age
        fresh = self.clock() - float(getattr(self, "draw_at", -1e9)) <= FIRST_PIECE_HOLD_FRESH_S
        if self.sized_hold_quiet:
            line_s = self._busy_line(self.draw_dec, "contested")
            return (fresh and line_s > 0 and last >= line_s), last
        return (fresh and self.first_piece_hold_busy_s > 0 and last >= self.first_piece_hold_busy_s), last

    def _note_dec(self, dec, sound=None, draw_s=None) -> None:
        """Lock held. (b26 H1) the decoder of the chunk just stored: the drawer's own word when it gave one, else what
        the service believes (light_now)."""
        d = str(dec or "").strip().lower()
        if d in ("small", "light", "tiny", "taehv"):
            self.draw_dec = "light"
        elif d:
            self.draw_dec = "full"
        else:
            self.draw_dec = "light" if self.light_now else "full"
        self._valve_decs = (list(getattr(self, "_valve_decs", None) or []) + [self.draw_dec])[-50:]   # (E3 fix 2)
        _sz = int(getattr(sound, "size", self.size_top) if sound is not None else (getattr(self.sound, "size", self.size_top) if self.sound is not None else self.size_top))
        self._valve_sizes = (list(getattr(self, "_valve_sizes", None) or []) + [_sz])[-50:]            # (b30 VALVE HONEST)
        if sound is not None and draw_s is not None:                                  # (E4 fix 2) the piece's OWN chunks
            sound.valve_own = (list(getattr(sound, "valve_own", None) or []) + [(float(draw_s), self.draw_dec)])[-12:]
            sound.valve_own_sizes = (list(getattr(sound, "valve_own_sizes", None) or []) + [_sz])[-12:]

    def _brain_writing(self):
        """(b26 H1b) her brain writing now? True / False on a fresh answer of its load page, None without one."""
        if not self.sized_hold_brain:
            return None
        if self.brain_busy_fn is not None:
            return int(self.brain_busy_fn() or 0) >= 1
        if not self.busy_url or time.time() - float(self._brain_at or 0.0) >= 1.0:
            return None
        return int(self._brain_n or 0) >= 1

    def _busy_line(self, dec, what: str) -> float:
        """Lock held. (b26 H1) The draw time at or over which a chunk on decoder `dec` ("full" / "light") means a
        contested card at this face size: the dial's quiet time x sized_hold_quiet_margin (x 1.0 while her brain is
        read as writing). A decoder with no dial at this size keeps the old line: contested = first_piece_hold_busy_s
        (sized_hold_light_busy_s for a line's own first chunk on light), quiet = sized_hold_quiet_s."""
        q = self.sized_hold_quiet_by.get(dec or "full")
        if q is None:
            if what == "quiet":
                return self.sized_hold_quiet_s
            if what == "own" and dec == "light":
                return self.sized_hold_light_busy_s
            return self.first_piece_hold_busy_s
        return q * (1.0 if self._brain_writing() else self.sized_hold_quiet_margin)

    def _sized_check(self, s, where: str, own_draw_s: float | None = None) -> None:
        """Lock held. (R1) Hold a prepared piece that starts on a contested card (once per piece, never after its hold
        ended, never when it already has the pictures it would wait for)."""
        if (s is None or not s.unscheduled or getattr(s, "hold", None) is not None or getattr(s, "hold_done", False)):
            return
        chunk = self.slice_len / self.fps
        if own_draw_s is not None:
            light = bool(self.light_now)
            line_s = self.sized_hold_light_busy_s if light else self.first_piece_hold_busy_s
            if self.sized_hold_quiet:
                light = self.draw_dec == "light"
                line_s = self._busy_line(self.draw_dec, "own")
            if float(own_draw_s) < line_s:
                return
            why = "its own first chunk took %.2f s on the %s decoder" % (float(own_draw_s), "light" if light else "full")
            last = float(own_draw_s)
        else:
            contested, last = self._card_contested()
            if not contested:
                return
            why = "the card is contested (the last chunk took %.2f s)" % last
            if self.sized_hold_quiet:
                why = "the card is contested (the last chunk took %.2f s on the %s decoder, line %.2f s)" % (
                    last, self.draw_dec, self._busy_line(self.draw_dec, "contested"))
        n = self._sized_n(s)
        if n <= 0:
            return
        drawn = int(getattr(s, "drawn", 0) or 0)
        if max(0, drawn - self.lead_chunks) * chunk + 1e-6 >= (1 + n) * chunk:
            return                                                # already in hand: nothing to wait for
        s.hold = {"first_at": None, "n": n, "sized": True, "since": self.clock(), "last_draw_s": round(last, 3)}
        self.counts["sized_holds"] = self.counts.get("sized_holds", 0) + 1
        say("sized_hold", line=s.line, n=n, est_s=round(self._est_of(s), 2), why=why, where=where,
            cap_s=round(n * self.sized_hold_chunk_cap_s, 2))

    def _end_sized(self, s, in_hand_s: float, why: str) -> None:
        """Lock held. (R1) The sized hold ends (logged once)."""
        h, s.hold, s.hold_done = s.hold, None, True
        now = self.clock()
        self.counts["held_for_pictures"] = self.counts.get("held_for_pictures", 0) + 1
        say("held_for_pictures", line=s.line, n=h["n"], est_s=round(self._est_of(s), 2),
            held_s=round(now - float(h["since"]), 3),
            after_first_s=round(now - h["first_at"], 3) if h.get("first_at") is not None else None,
            in_hand_s=round(in_hand_s, 3), why=why)

    def _hold_fields(self, s, shown: float) -> dict:
        """Lock held. (R1) What /line/state says of a sized hold: hold_s (the hold's cap, house-speak adds it to its ready
        cap) and hold_wait_s (the expected wait from now: the chunks still to draw at the recent speed, and for a piece
        still "next" the chunks the line on the air has left before it)."""
        h = s.hold
        chunk = self.slice_len / self.fps
        rec = sorted(self.draw_s[-6:]) or [1.2]
        per = max(chunk, float(rec[len(rec) // 2]))
        if self.hold_forecast_worst and self.draw_s:
            per = max(per, float(self.draw_s[-1]))            # (b30 SENTENCE START) the card's last chunk, when slower than the median
        todo = max(0.0, (1 + h["n"]) * chunk - shown) / chunk
        before = 0.0
        cur = self.sound
        if s is self.next and cur is not None and not getattr(cur, "reported", False) and not cur.unscheduled:
            ns = chunk_samples(self.slice_len, self.fps, cur.sr)
            whole = self._n_sound(cur, ns)
            before = max(0, whole + self._tails_for(cur, ns) - self.next_ci)
        # (the stall's land, builder S 11-29, round 4: both lands came 0.5 s late because hold_wait_s stays at whole chunks
        # until a chunk lands) hold_due_s: when the pictures are due, erring EARLY (landing a few frames before them costs
        # nothing; after them costs the difference): the quickest of the recent and this line's own chunk times, less
        # what the chunk on the card has already drawn
        quick = [float(x) for x in (self.draw_s[-4:] + list(getattr(s, "draw_s", None) or [])[-2:]) if x]
        per_e = min([per] + quick)
        ago = 0.0
        if (getattr(self, "job_line", None) == s.line and float(getattr(self, "job_at", 0.0) or 0.0)
                >= float(getattr(self, "draw_at", -1e9) or -1e9)):        # handed out at or after the last chunk stored
            ago = min(per_e, max(0.0, self.clock() - float(self.job_at)))
        due = max(0.0, math.ceil(todo - 1e-6) * per_e - ago) + before * per_e
        out = {"hold_s": round(h["n"] * self.sized_hold_chunk_cap_s, 3), "hold_n": h["n"], "hold_per_s": round(per, 3),
               "hold_wait_s": round((todo + before) * per, 3), "hold_due_s": round(due, 3)}
        over = self._hold_over_cap(h)
        if over > 0:
            out["hold_over_cap_s"] = round(over, 3)
        return out

    def _hold_over_cap(self, h: dict) -> float:
        """Lock held. (b30 SENTENCE START) Seconds a sized hold has run past N x cap + sized_hold_total_s from its BEGINNING (0 when under, or off)."""
        if self.sized_hold_total_s <= 0 or not h or h.get("since") is None:
            return 0.0
        return max(0.0, self.clock() - float(h["since"]) - (int(h["n"]) * self.sized_hold_chunk_cap_s + self.sized_hold_total_s))

    def _held(self, s, shown: float) -> bool:
        """Lock held. (e4 11-29) Is this line's first piece hold still on? It starts when its first shown chunk is in hand
        and ends at its second, or first_piece_hold_cap_s later (each end logged once). (R1) a sized hold ends at 1 + N
        chunks in hand, or N x sized_hold_chunk_cap_s after its first."""
        h = getattr(s, "hold", None)
        if not h or not s.unscheduled:
            return False
        chunk = self.slice_len / self.fps
        now = self.clock()
        if h.get("sized"):
            h["n"] = max(int(h["n"]), self._sized_n(s))          # the length may have grown since (never fewer)
            if self.sized_hold_quiet:
                self._sized_quiet(s, h)                          # (b26 H1) ... unless the card has gone quiet since
            if shown + 1e-6 < chunk:
                if self._hold_over_cap(h) > 0 and not h.get("over_said"):
                    h["over_said"] = True            # (b30 SENTENCE START) past its cap and not one chunk in hand: said once
                    self.counts["hold_over_cap"] = self.counts.get("hold_over_cap", 0) + 1
                    say("hold_over_cap", line=s.line, n=h["n"], held_s=round(now - float(h["since"]), 3), in_hand_s=round(shown, 3),
                        cap_s=round(h["n"] * self.sized_hold_chunk_cap_s, 2),
                        why="the first chunk is not drawn yet: the card is busy with something else; no picture can end this hold")
                return True
            if h["first_at"] is None:
                h["first_at"] = now
            waited = now - h["first_at"]
            if shown + 1e-6 >= (1 + h["n"]) * chunk:
                self._end_sized(s, shown, "%d chunks are in hand" % (1 + h["n"]))
                return False
            if self._hold_over_cap(h) > 0:
                self._end_sized(s, shown, "the cap (%.1f s) counted from the hold's start" % (h["n"] * self.sized_hold_chunk_cap_s + self.sized_hold_total_s))
                return False
            if waited >= h["n"] * self.sized_hold_chunk_cap_s:
                self._end_sized(s, shown, "the cap (%.1f s)" % (h["n"] * self.sized_hold_chunk_cap_s))
                return False
            return True
        if shown + 1e-6 < chunk:
            return True                                          # the first chunk is not in hand yet
        if h["first_at"] is None:
            h["first_at"] = now
        waited = now - h["first_at"]
        if shown + 1e-6 >= 2 * chunk or waited >= self.first_piece_hold_cap_s:
            s.hold = None
            self.counts["held_for_first_picture"] = self.counts.get("held_for_first_picture", 0) + 1
            say("held_for_first_picture", line=s.line, held_s=round(waited, 3), in_hand_s=round(shown, 3),
                why="its second chunk is drawn" if shown + 1e-6 >= 2 * chunk else "the cap (%.1f s)" % self.first_piece_hold_cap_s)
            return False
        return True

    def _sized_quiet(self, s, h: dict) -> None:
        """Lock held. (b26 H1) A sized hold whose card went quiet after it was set: a chunk finished after the hold began
        took under sized_hold_quiet_s. N is then at most sized_hold_quiet_n, from that moment to the hold's end (logged
        once)."""
        if h.get("quiet_n") is not None:
            h["n"] = min(int(h["n"]), int(h["quiet_n"]))
            return
        if not self.draw_s or float(getattr(self, "draw_at", -1e9) or -1e9) <= float(h.get("since", 0.0)):
            return
        last = float(self.draw_s[-1])
        line_s = self._busy_line(self.draw_dec, "quiet")
        if last >= line_s:
            return
        was = int(h["n"])
        h["quiet_n"] = min(was, self.sized_hold_quiet_n)
        h["n"] = h["quiet_n"]
        self.counts["sized_hold_quiet"] = self.counts.get("sized_hold_quiet", 0) + 1
        say("sized_hold_quiet", line=s.line, n_was=was, n=h["n"], last_draw_s=round(last, 3), decoder=self.draw_dec,
            line_s=round(line_s, 3), cap_s=round(h["n"] * self.sized_hold_chunk_cap_s, 2),
            why="the card is quiet: a chunk after the hold began took %.2f s on the %s decoder (under %.2f s)"
                % (last, self.draw_dec, line_s))

    def _aim_field(self, s) -> dict:
        """(e4 11-28, contract row 4, QUEUED_AHEAD only) {"aim_t0": ...}: where the service aims this queued piece's start, in the
        service's OWN t0 frame = house-speak's stamp = her first sound MINUS the sheet lead (house-speak takes air_at = aim_t0 +
        sheet_lead_s()); null when it has no aim. Absent with QUEUED_AHEAD off (byte-identical to today)."""
        if not self.queued_ahead:
            return {}
        aim = getattr(s, "queued_aim", None)
        return {"aim_t0": None if aim is None else round(float(aim), 3)}

    def end(self, body: dict) -> dict:
        """No more sound is coming. `sound_s` (house-speak, at its voice's end): how long her sound is, so the line is final
        only once all of it is here (the player's copy of the rest may still be on its way)."""
        line = str((body or {}).get("line") or "")
        with self.lock:
            nx = self.next
            if nx is not None and nx.line == line:                # (S4) the next line's whole sound is here
                nx.ended = True
                try:
                    if (body or {}).get("sound_s") is not None:
                        nx.sound_n = int(round(nx.lead_s * nx.sr)) + int(round(float(body["sound_s"]) * nx.sr))
                except (TypeError, ValueError):
                    pass
                return {"ok": True, "line": line, "next": True}
            if self._is(line):
                s = self.sound
                s.ended = True
                try:
                    if (body or {}).get("sound_s") is not None:
                        s.sound_n = int(round(s.lead_s * s.sr)) + int(round(float(body["sound_s"]) * s.sr))
                except (TypeError, ValueError):
                    pass
                return {"ok": True, "line": s.line}
        return {"ok": True, "line": line, "note": "not the line in hand"}

    def _draw_est(self) -> float:
        """Lock held. How long a chunk takes to draw, cautiously: the slowest of the last few, else 1 s."""
        return float(max(self.draw_s[-8:])) if self.draw_s else 1.0

    def chunk_wall(self, s, ci: int) -> float:
        """Lock held. The wall time chunk ci's first picture is shown."""
        return float(s.t0) - s.lead_s + ci * self.slice_len / self.fps

    def _hold_for_join(self, s, ns: int) -> bool:
        """Lock held. (b) A chunk past the line's sound waits while a joining rest may still fill it: never before the line
        is scheduled (but its first shown chunk, which house-speak waits for), else until its deadline."""
        if not self.join_on:
            return False
        if s.unscheduled:
            return self.next_ci != self.lead_chunks
        return self.clock() < self.chunk_wall(s, self.next_ci) - self._draw_est() - self.join_margin_s

    def join(self, body: dict) -> dict:
        """(b) THE REST OF HER REPLY JOINS THE LINE IN HAND. {"join": id, "sr", "rows": [[offset s, b64], ...], "gap_s"} the
        first time: its sound is placed from T = the line's sound end + gap_s (later when the chunk there is drawn already
        or could not be drawn in time), and T is returned (wall time, the line's own clock): house-speak plays her rest so
        it is heard exactly then. Later posts with the same id add rows; {"join": id, "end": true, "sound_s"} says it is
        all here. BadRequest = not joined (she plays it as its own line)."""
        if not isinstance(body, dict):
            raise BadRequest("the request is not a JSON object")
        jid = str(body.get("join") or "").strip()
        if not jid:
            raise BadRequest("the request names no join")
        try:
            sr = int(body.get("sr") or 24000)
        except (TypeError, ValueError):
            raise BadRequest("the request has no usable rate")
        rows = []
        for row in body.get("rows") or []:
            try:
                off, blob = float(row[0]), base64.b64decode(row[1])
            except (TypeError, ValueError, IndexError):
                continue
            if len(blob) >= 2:
                rows.append((off, blob[: len(blob) // 2 * 2]))
        with self.lock:
            s = self.sound
            j = s.joins.get(jid) if s is not None else None
            if j is None:
                if not self.join_on:
                    raise BadRequest("joining is off here (join_lines)")
                if self.join_first_only and "gap_s" not in body:
                    # a later post of a rest whose line is no longer in hand (a new line came): never a fresh join there
                    raise BadRequest("the line this rest joined was replaced: it is drawn as its own line")
                if s is None or getattr(s, "reported", False):
                    raise BadRequest("no line in hand to join")
                if s.unscheduled:
                    raise BadRequest("the line in hand is not on the air yet")
                if s.sr != sr:
                    raise BadRequest("the rest's sound rate (%d) is not the line's (%d)" % (sr, s.sr))
                now = self.clock()
                if not (s.ended or now - s.last_feed >= 0.25):
                    raise BadRequest("the line's own sound is still coming")
                try:
                    gap = max(0.0, float(body.get("gap_s", 0.4)))
                except (TypeError, ValueError):
                    gap = 0.4
                want = s.wall_end() + gap
                if now > want:
                    # a REPLY BOUNDARY: only the rest of the reply on the air follows straight on (the bridge starts it
                    # while her clause plays); anything later is a new line, drawn from her anchor still (reset)
                    raise BadRequest("her line on the air ended %.2f s ago: a new line starts from her anchor"
                                     % (now - s.wall_end()))
                chunk_s = self.slice_len / self.fps
                t = max(want, self.chunk_wall(s, self.next_ci))
                est = self._draw_est()
                # (opus 11-27, the 4d arms: the service HUNG holding its lock) the chunk index is stepped as an integer: it
                # was re-derived from epoch-sized float times each round (floor(... + 1e-9) with ~2e-7 s of float error),
                # which gave the same chunk again about half the time, so a join that was not in time at once never moved on
                ci = max(self.next_ci, int(math.floor((t - self.chunk_wall(s, 0)) / chunk_s + 1e-6)))
                while t - want <= self.join_max_extra_s + 1e-9:
                    if now + (ci - self.next_ci + 1) * est <= self.chunk_wall(s, ci):
                        break
                    ci += 1
                    t = self.chunk_wall(s, ci)
                if t - want > self.join_max_extra_s + 1e-9:
                    raise BadRequest("too late to join: the drawing could not carry on in time (%.2f s more pause)"
                                     % (t - want))
                j = s.joins[jid] = {"t": round(t, 4), "end": round(t, 4), "n": 0}
                s.ended = False
                s.sound_n = 0
                say("joined", line=s.line, join=jid, heard_at=round(t, 3), gap_s=round(t - want + gap, 3),
                    ahead_s=round(t - now, 3))
            for off, pcm in rows:
                if s.place(j["t"] + off, pcm):
                    j["end"] = max(j["end"], j["t"] + off + len(pcm) / 2.0 / s.sr)
            if body.get("end"):
                s.ended = True
                try:
                    j["end"] = max(j["end"], j["t"] + float(body.get("sound_s")))
                except (TypeError, ValueError):
                    pass
                s.sound_n = int(round((j["end"] - (s.t0 - s.lead_s)) * s.sr))
            return {"ok": True, "line": s.line, "join": jid, "t_join": j["t"], "sound_until": round(s.wall_end(), 4)}

    def unjoin(self, body: dict) -> dict:
        """(b) A joined rest will never be heard (cut before it played, or it could not keep its time): its sound and any
        pictures from its start are dropped and the line ends there."""
        jid = str((body or {}).get("join") or "")
        with self.lock:
            s = self.sound
            j = s.joins.pop(jid, None) if s is not None else None
            if j is None:
                return {"ok": True, "join": jid, "dropped": False}
            cut = max(0, int(round((j["t"] - (s.t0 - s.lead_s)) * s.sr)))
            s.buf = s.buf[:cut]
            s.ended, s.sound_n = True, 0
            ns = chunk_samples(self.slice_len, self.fps, s.sr)
            if self.next_ci * ns > cut:
                self.tails = self.tail_chunks      # the drawer went past the cut: nothing more is drawn for this line
            self.pictures = [p for p in self.pictures if p["t"] < j["t"]]
            say("unjoined", line=s.line, join=jid, heard_at=j["t"])
            return {"ok": True, "join": jid, "dropped": True, "sound_until": round(s.wall_end(), 4)}

    def _poll_size_brain(self) -> None:
        """(b29 size rungs) her brain's load page (loopback, read only) on its own thread: how many requests it runs now."""
        while True:
            try:
                with urllib.request.urlopen(self._size_brain_url, timeout=0.3) as r:
                    d = json.loads(r.read() or b"{}")
                self._size_brain_n = sum(int(x.get("num_running_reqs") or 0) + int(x.get("num_waiting_reqs") or 0) for x in (d.get("loads") or []))
                self._size_brain_at = time.time()
            except Exception:  # noqa: BLE001 - no answer: not busy
                self._size_brain_n = 0
            time.sleep(0.5)

    def _size_brain_busy(self) -> bool:
        if self.size_brain_fn is not None:
            return int(self.size_brain_fn() or 0) >= 1
        return self._size_brain_n >= 1 and time.time() - self._size_brain_at < 2.0

    def _brain_signal_now(self, now: float, first: bool = False) -> bool:
        """(b30 BRAIN SIGNAL) the bridge said 'brain starting' and has not said 'done' (+ hold). Only the ON mode counts it as busy.
        (b30 SENTENCE START) the FIRST piece of a session holds longer after 'done' (HOUSE_FLASHHEAD_BRAIN_SIGNAL_FIRST_HOLD_S, 6 s; 0 = the plain hold)."""
        _sr = _size_rungs_mod()
        st = getattr(self, "_bsig", None) or {}
        hold = _sr.signal_hold_s()
        if first:
            hold = max(hold, _sr.signal_first_hold_s())
        return _sr.signal_active(st, now, hold)

    def _size_for(self, s) -> None:
        """Lock held. (b29 size rungs) the size a piece is drawn at, decided ONCE at its start (never inside a piece): the ladder's evidence is the piece
        that ended before (its chunks on the light decoder) and her brain now; a long first piece in the pose opens one rung down."""
        if self.ladder is None or getattr(s, "size_set", False):
            return
        if self.stored_no_step and getattr(s, "stored", False):
            s.size, s.size_set = self.size_top, True
            return
        _sr = _size_rungs_mod()
        now = self.clock()
        chunk_s = self.slice_len / self.fps
        lost_light = _sr.lost_on_light(self._ended_log, chunk_s)
        lost_full = bool(self.full_first and self._ended_full_lost)
        self._ended_full_lost = False
        lost = lost_light or lost_full
        est = float(getattr(s, "est_s", 0.0) or 0.0)
        pose = getattr(s, "anchor", None) in self.pose_anchor_names if self.pose_anchor_names else False
        first = now - self._last_end_at > self.ladder.pose_gap_s
        busy = self._size_brain_busy()
        _sig = self._brain_signal_now(now, first)
        if _sig and _sr.signal_mode() == "on" and getattr(self.ladder, "turn", "off") == "on":
            busy = True                                 # (b30 BRAIN SIGNAL) a brain request began after the last piece started: this piece starts one rung down
        try:
            contested = bool(self._card_contested()[0])    # (b30 SENTENCE START) the last chunk, fresh, slower than the line at this size
        except Exception:  # noqa: BLE001 - no evidence: not contested
            contested = False
        idle_s = (now - self._last_end_at) if self._last_end_at > -1e8 else None
        d = self.ladder.choose(now, lost=lost, brain_busy=busy, pose_long_first=bool(pose and first and est >= self.ladder.long_s), contested=contested, idle_s=idle_s)
        s.size, s.size_set = int(d["size"]), True
        if d["changed"] and lost_full and not lost_light and d.get("why") == "the last piece lost on the light decoder":
            d["why"] = "the last piece lost ground on the full decoder: this one is drawn smaller on the full decoder, not light"
        if getattr(self.ladder, "turn", "off") == "report" and (busy or int(d.get("turn_size", s.size)) != s.size):
            # (b30 SIZE BY TURN, report) what the turn rule would have drawn this piece at; nothing changes
            say("size_turn", line=s.line, mode="report", size=s.size, would=int(d.get("turn_size", s.size)), why=d.get("turn_why", ""),
                brain_busy=busy, lost_on_light=lost)
        if d["changed"]:
            row = {"ts": round(now, 3), "line": s.line, "size": s.size, "label": d["label"], "why": d["why"], "text": "drawing: " + d["label"],
                   "opened_low": bool(d["opened_low"])}
            self.size_log = (self.size_log + [row])[-40:]
            say("size_step", line=s.line, size=s.size, label=d["label"], why=d["why"], lost_on_light=lost_light, lost_on_full=lost_full, brain_busy=busy,
                opened_low=bool(d["opened_low"]), turn=getattr(self.ladder, "turn", "off"))
        fmode = getattr(self.ladder, "forecast", "off")
        if fmode != "off":
            try:
                fc = self._size_forecast(s, d, est, busy, lost)
            except Exception as e:  # noqa: BLE001 - a forecast that cannot be made changes nothing
                fc = None
                say("size_forecast_error", line=s.line, err=repr(e)[:120])
            if fc is not None:
                brain_reqs = (self._vb.get("n") if getattr(self, "valve_brain", False) else None)
                if fmode == "on":
                    here = int(s.size)
                    s.size = int(fc["lower"])
                    row = {"ts": round(now, 3), "line": s.line, "size": s.size, "label": _sr.label(s.size), "why": fc["why"], "text": "drawing: " + _sr.label(s.size),
                           "opened_low": True}
                    self.size_log = (self.size_log + [row])[-40:]
                    say("size_step", line=s.line, size=s.size, label=row["label"], why=fc["why"], lost_on_light=lost_light, lost_on_full=lost_full, brain_busy=busy,
                        opened_low=True, turn=getattr(self.ladder, "turn", "off"), forecast=True, was=here)
                else:
                    say("size_forecast", line=s.line, size=int(s.size), would=int(fc["lower"]), est_s=round(est, 2), bank_s=fc["bank_s"], rho_here=fc["rho_here"], rho_lower=fc["rho_lower"],
                        verdict_here=fc["verdict_here"], verdict_lower=fc["verdict_lower"], brain_busy=busy, brain_reqs=brain_reqs, mode="report")

    def _size_forecast(self, s, d: dict, est: float, busy: bool, lost: bool):
        """Lock held. (b30 SIZE FORECAST, 12-22) The valve's own verdict for this piece's length at the size just chosen and at the next rung down, from what the
        Hub holds at a piece's start: est_s (house-speak's first feed), the quiet dial of each size through quiet_dial() (the fast table while the fast decoder is in
        use), a fresh piece's ASSUMED bank ((lead_chunks + 1) chunks: what is drawn ahead before the first frame shows) and the cap house-speak uses (lead_cap_s less half a chunk). No new threshold: the valve's own margin and
        worth rule. -> None (nothing to say) or a dict {lower, rho_here, rho_lower, verdict_here, verdict_lower, why}."""
        sizes = list(self.ladder.sizes)
        size = int(s.size)
        if est <= 0.0 or size not in sizes or sizes.index(size) >= len(sizes) - 1:
            return None                                   # no length, or no rung below (his menu bounds the ladder)
        if d.get("opened_low") or size != int(sizes[self.ladder.idx]):
            return None                                   # already opened one rung down this piece (pose, brain turn): never a second step
        lower = int(sizes[sizes.index(size) + 1])
        rv = _relief_valve_mod()
        chunk = self.slice_len / self.fps
        rk = reply_key(s.line)
        dec = "light" if (self.light_now or (self.reply_light_on and rk is not None and self.reply_light == rk)) else "full"
        q_here = quiet_dial(self._dial_cfg, dec, size, self.fast_dials)
        q_low = quiet_dial(self._dial_cfg, dec, lower, self.fast_dials)
        if not q_here or not q_low:
            return None                                   # no dial for a size: no guess
        cap = max(0.0, float(self.lead_cap_s or self.queue_ahead_s) - chunk * 0.5)
        pts = [{"t": 0.0, "kind": "period"}, {"t": est, "kind": "period"}]
        bank = (int(self.lead_chunks) + 1) * chunk
        out = {"bank_s": round(bank, 3)}
        for key, q in (("here", q_here), ("lower", q_low)):
            rho, _ = rv.forecast_rho(float(q) / chunk, None)
            v = rv.decide(pts, bank, rho, known=False, cap_bank_s=cap, piece_s=est, loaded=False)
            out["rho_" + key], out["verdict_" + key] = round(float(rho), 4), str(v.get("act"))
        if out["verdict_here"] not in ("hold", "clip", "tiles") or out["verdict_lower"] not in ("none", "loop"):
            return None
        out["lower"] = lower
        out["why"] = "this piece would need a pause at %d and none at %d: drawn at %d" % (size, lower, lower)
        return out

    def size_rows(self) -> dict:
        """The Wall's quiet log lines: one per step (GET /size/log)."""
        with self.lock:
            return {"ok": True, "on": self.ladder is not None, "now": (int(getattr(self.sound, "size", self.size_top)) if self.sound is not None else self.size_top),
                    "sizes": list(self.ladder.sizes) if self.ladder is not None else [self.size_top], "rows": list(self.size_log)}

    def _poll_brain(self) -> None:
        """(4d) her brain's load page, read every busy_poll_s on its own thread (the drawer never waits on it)."""
        while True:
            try:
                with urllib.request.urlopen(self.busy_url, timeout=0.3) as r:
                    d = json.loads(r.read() or b"{}")
                n = sum(int(x.get("num_running_reqs") or 0) + int(x.get("num_waiting_reqs") or 0)
                        for x in (d.get("loads") or []))
                self._brain_n, self._brain_at = n, time.time()
            except Exception:  # noqa: BLE001 - no answer: not busy (the line starts as before)
                self._brain_n = 0
            time.sleep(self.busy_poll_s)

    def brain_busy(self) -> int:
        """(4d) requests her brain runs now when at or over busy_reqs (a fresh answer, within 1 s), else 0."""
        if self.busy_reqs == 0:
            return 1                                   # (4d) every line: no brain check
        if self.brain_busy_fn is not None:
            n = int(self.brain_busy_fn() or 0)
        else:
            n = self._brain_n if time.time() - self._brain_at < 1.0 else 0
        return n if n >= self.busy_reqs else 0

    def _voice_running(self, s) -> bool:
        """Lock held. (way 2 C) Is this line's voice job still making its sound? True until house-speak says the line's
        whole length (/line/end), and never past light_hold_voice_cap_s of drawn video from the light head's start."""
        if s.ended:
            return False
        held_s = (self.next_ci - int(getattr(s, "light_head_from", self.next_ci))) * self.slice_len / float(self.fps)
        if self.light_hold_voice_cap_s > 0 and held_s >= self.light_hold_voice_cap_s:
            if not getattr(s, "_hold_voice_capped", False):
                s._hold_voice_capped = True
                say("light_hold_voice_cap", line=s.line, ci=self.next_ci, held_s=round(held_s, 2))
            return False
        if not getattr(s, "_hold_voice_said", False):
            s._hold_voice_said = True
            say("light_hold_voice", line=s.line, ci=self.next_ci)
        return True

    def _ff_no_light(self) -> bool:
        """(b30 FULL FIRST STAY) True when FULL FIRST is on and its light route as the last level is off: a spoken line is on the light decoder for the light head's chunks
        only, never longer (the light route stills the eyes and head: his ladder is full size -> 448 on the full decoder -> silent pause clips -> tiles -> plain film)."""
        return bool(self.full_first and not self.ff_light)

    def _ff_released(self, s, rule: str, ahead, last_light=None) -> None:
        """Lock held. One event a line and rule: this rule would have held the line on the light decoder and FULL FIRST let it go to the full one."""
        said = getattr(s, "_ff_released_said", None)
        if said is None:
            said = s._ff_released_said = set()
        if rule in said:
            return
        said.add(rule)
        mine = getattr(s, "draw_s", None) or []
        last = float(last_light) if last_light is not None else (float(mine[-1]) if mine else (float(self.draw_s[-1]) if self.draw_s else 0.0))
        self.counts["light_stay_released"] = self.counts.get("light_stay_released", 0) + 1
        say("light_stay_released", line=s.line, ci=self.next_ci, rule=rule, size=int(getattr(s, "size", self.size_top)), last_light_s=round(last, 3),
            ahead_s=round(min(float(ahead), 99.0), 3),
            why="FULL FIRST: the light head is the only light a line gets; the rule would have held it on the light decoder, the full decoder draws on")

    def switches_row(self) -> dict:
        """(b30 FULL FIRST STAY) the switches as THIS process read them: the one row the start logs."""
        lad = self.ladder
        return {"full_first": bool(self.full_first), "full_first_light": bool(self.ff_light), "light_stay": bool(self.light_stay),
                "light_fallback": bool(self.fallback_on), "light_head_chunks": int(self.light_head_n),
                "light_hold_voice": bool(self.light_hold_voice), "light_head_ahead_s": float(self.light_head_ahead_s),
                "reply_light": bool(self.reply_light_on), "size_rungs": lad is not None,
                "rungs": (list(lad.sizes) if lad is not None else [int(self.size_top)]),
                "floor": (min(lad.sizes) if lad is not None else int(self.size_top)), "size_top": int(self.size_top),
                "fast_vae": bool(self.fast_vae), "gpu_u8_bgr": bool(self.gpu_u8_bgr)}

    def _fallback_use(self, s, seg) -> str | None:
        """Lock held. (A6) "small" when this chunk is where the drawer goes light, "full" at a new line after a fallback,
        else None. (4d) the light head: "small" at a new line her brain is busy at, "full" again after its first chunks."""
        out = None
        if self._fb_line is not s:                 # a new line: back to the full decoder, nothing behind yet
            self._fb_line, self.behind, self._prev_tail = s, False, None
            if (self.reply_light_on and self.reply_light is not None and reply_key(s.line) is not None
                    and not self._reply_sticky(s)):
                self.reply_light = None            # (b26 reply_light) a piece of ANOTHER reply: it starts fresh, as today
            n_busy = self.brain_busy() if (self.light_head_n and (self.busy_reqs == 0 or self.busy_url or self.brain_busy_fn)) else 0
            sticky = self._reply_sticky(s)
            if (sticky and self.full_first and self.ladder is not None and self._reply_light_size is not None
                    and int(getattr(s, "size", self.size_top)) < int(self._reply_light_size)):
                # (b30 FULL FIRST, A) the reply went light at a bigger size: this piece starts one rung down, on the FULL decoder
                sticky = False
                say("reply_light_released", line=s.line, reply=self.reply_light, size=int(getattr(s, "size", self.size_top)),
                    was_size=int(self._reply_light_size), why="the reply fell behind at a bigger size: this piece is drawn smaller on the full decoder")
                self.reply_light, self._reply_light_size = None, None
            if sticky:
                # (b26 reply_light) a later piece of the reply that fell behind: the small decoder from its first chunk to
                # its last. The switch is always SAID (the drawer's state, put back at a promotion, may hold the other one),
                # and there is no light head to end, so no hand-back to the full decoder inside this piece.
                s.light_head_to, s.reply_light = None, True
                self.light_now, out = True, "small"
                say("reply_light", line=s.line, reply=self.reply_light, ci=self.next_ci,
                    why="an earlier piece of this reply fell behind: this one stays on the small decoder")
            elif n_busy:
                s.light_head_to = self.next_ci + self.light_head_n
                s.light_head_from = self.next_ci                       # (way 2 C) where the cap counts from
                if not self.light_now:
                    out = "small"
                self.light_now = True
                say("light_head", line=s.line, ci=self.next_ci, chunks=self.light_head_n, brain_reqs=n_busy)
            elif self.light_now:
                self.light_now, out = False, "full"
        elif getattr(s, "light_head_to", None) is not None and self.next_ci >= s.light_head_to:
            ahead = (self.chunk_wall(s, self.next_ci) - self.clock()) if not s.unscheduled else float("inf")
            ff_free = self._ff_no_light()          # (b30 FULL FIRST STAY) the light head is all the light a spoken line gets: every rule below that would keep it light is released
            if self.light_head_ahead_s > 0 and not self.behind and self.brain_busy() and ahead < self.light_head_ahead_s:
                if not ff_free:
                    return None                    # (B-adaptive) her brain still writes and no chunk in hand: stay light
                self._ff_released(s, "light_head_ahead", ahead)
            if self.light_hold_voice and not self.behind and self._voice_running(s):
                if not ff_free:
                    return None                    # (way 2 C) her voice is still making this line's sound: stay light
                self._ff_released(s, "light_hold_voice", ahead)
            if self.light_stay and self.light_now:
                mine = getattr(s, "draw_s", None) or []
                last_light = float(mine[-1]) if mine else (float(self.draw_s[-1]) if self.draw_s else 0.0)
                if last_light >= self.light_stay_s:
                    if ff_free:
                        self._ff_released(s, "light_stay", ahead, last_light)
                    else:
                        if not getattr(s, "_light_stay_said", False):
                            s._light_stay_said = True
                            say("light_stay", line=s.line, ci=self.next_ci, last_light_s=round(last_light, 3),
                                why="the light decoder is slow (her brain on the card): no hand-back to the full one")
                        return None                # (R1b) light is slow: the full decoder would be slower still
            s.light_head_to = None
            if ff_free:
                self.behind = False                # (b30 FULL FIRST STAY) a slow light head is not a reason to stay light: the full decoder draws on, a loss there is FULL FIRST's (size, valve, tiles)
            if not self.behind:
                self.light_now, out = False, "full"
                say("light_head_end", line=s.line, ci=self.next_ci, ahead_s=round(min(ahead, 99.0), 3))
            else:
                s._light_loss = True
                self._reply_light_set(s, "its light head ended while it was behind")   # (b26) kept light: behind
        elif (self.full_first and self.light_now and getattr(s, "light_head_to", None) is None and not s.unscheduled
              and not getattr(s, "hb_done", False) and (getattr(s, "_light_loss", False) or getattr(s, "reply_light", False))):
            out = self._hand_back(s)               # (b30 FULL FIRST, B) back to the full decoder when the pictures in hand cover its loss
        elif self.behind and not self.light_now and not s.unscheduled:
            n = max(1, int(self.light_quiet_s * s.sr))
            head = seg[:n]
            quiet = (float(np.sqrt(np.mean(head ** 2))) if head.size else 0.0) < self.light_quiet_rms and (
                self._prev_tail is None or float(np.sqrt(np.mean(self._prev_tail ** 2))) < self.light_quiet_rms)
            last = float(self.draw_s[-1]) if self.draw_s else 1.0
            urgent = self.chunk_wall(s, self.next_ci) - self.clock() < self.light_urgent_x * last
            if quiet or urgent:
                self.light_now, out = True, "small"
                s._light_loss = True
                say("light_fallback", line=s.line, ci=self.next_ci, why="a quiet moment" if quiet else "the next chunk would be late",
                    last_draw_s=round(last, 3), size=int(getattr(s, "size", self.size_top)))
                self._reply_light_set(s, "it went to the small decoder because it was behind")
        n = max(1, int(self.light_quiet_s * s.sr))
        self._prev_tail = seg[-n:].copy() if seg.size else None
        return out

    def _full_estimate(self, size: int):
        """Lock held. (b30 FULL FIRST) the full decoder's draw time at this size: the median of its last chunks within hand_back_evidence_s, or None (two at least)."""
        now = self.clock()
        xs = [d for (t, sz, d) in self._full_hist if sz == int(size) and now - t <= self.hb_evidence_s][-3:]
        return float(np.median(xs)) if len(xs) >= 2 else None

    def _hand_back(self, s):
        """Lock held. (b30 FULL FIRST, B) "full" when this piece, on the light decoder because of a loss, can carry on on the full one: the pictures in hand (bank) are at
        least hand_back_bank_s AND cover the full decoder's own loss per chunk (its recent draw time over the chunk's video) for the chunks the piece still has (its
        sound all in hand) or hand_back_horizon chunks, plus hand_back_margin_s. No evidence of the full decoder's speed at this size = no hand-back. Once a piece (the switch within a line is use(): no reset, the motion
        is carried)."""
        live = self.slice_len / float(self.fps)
        size = int(getattr(s, "size", self.size_top))
        est = self._full_estimate(size)
        if est is None:
            return None
        bank = self.chunk_wall(s, self.next_ci) - self.clock()
        loss = max(0.0, est - live)
        horizon = self.hb_horizon
        try:                                       # the piece's sound is all in hand (its end said): the loss over the chunks it still has, else the dial's horizon
            if s.final(self.idle_s):
                horizon = max(1, self._n_sound(s, chunk_samples(self.slice_len, self.fps, s.sr)) - int(self.next_ci))
        except Exception:  # noqa: BLE001 - a stand-in sound without the numbers: the dial
            horizon = self.hb_horizon
        need = max(self.hb_bank_s, loss * horizon + self.hb_margin_s)
        if bank < need:
            return None
        s.hb_done = True
        self.light_now, self.behind = False, False
        self.counts["light_hand_back"] = self.counts.get("light_hand_back", 0) + 1
        say("light_hand_back", line=s.line, ci=self.next_ci, size=size, bank_s=round(bank, 3), need_s=round(need, 3), horizon_chunks=int(horizon), full_draw_s=round(est, 3),
            chunk_video_s=round(live, 3), loss_per_chunk_s=round(loss, 3), light_draw_s=[round(float(x), 3) for x in (getattr(s, "draw_s", None) or [])[-3:]],
            why="the pictures in hand cover the full decoder's loss: back to the full decoder for the rest of this piece")
        return "full"

    def _reply_light_set(self, s, why: str) -> None:
        """Lock held. (b26 reply_light) This piece is on the small decoder because it was behind: the rest of its reply
        stays there. A line with no announced name marks nothing."""
        if not self.reply_light_on or self._ff_no_light():
            return                                 # (b30 FULL FIRST STAY) no piece is kept on the light decoder under FULL FIRST: nothing to mark
        key = reply_key(s.line)
        if key is None:
            return
        self._reply_light_size = int(getattr(s, "size", self.size_top))
        if self.reply_light != key:
            self.reply_light = key
            self.counts["reply_light"] = self.counts.get("reply_light", 0) + 1
            say("reply_light_set", line=s.line, reply=key, ci=self.next_ci, why=why)

    def primed_done(self, anchor: str = "") -> None:
        with self.lock:
            self.primed = anchor

    def _think_file_says(self) -> bool:
        """(A7) the bridge's brain-busy file is there and fresh (its 'since' within think_cap_s); stale or unreadable = no."""
        if not self.think_file:
            return False
        try:
            with open(self.think_file) as f:
                since = float(json.load(f).get("since") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            return False
        return 0 <= time.time() - since < self.think_cap_s

    def think(self, body: dict) -> dict:
        """(A7) POST /think {"on": bool, "why"?}: her turn is being thought (no priming) / her first clause is in hand."""
        on = bool((body or {}).get("on"))
        with self.lock:
            self.thinking_until = (self.clock() + self.think_cap_s) if (on and self.think_on) else 0.0
        say("think", on=on, gate=self.think_on, why=str((body or {}).get("why") or "")[:80])
        return {"ok": True, "gate": self.think_on, "thinking": on and self.think_on}

    # ---- (b30 S1) the card plan, REPORT ONLY ---------------------------------------------------------------------------------------------
    CARD_PLAN_HOLD = ("mic_on", "brain_busy", "tool_round")
    CARD_PLAN_GO = ("mic_end", "first_clause", "turn_end")
    CARD_PLAN_ENDS = {"mic_end": ("mic_on",), "first_clause": ("brain_busy", "tool_round"),
                      "turn_end": ("mic_on", "brain_busy", "tool_round")}
    CARD_PLAN_TTL_S = 20.0               # the plan's hold lapses by itself (a lost go never freezes her face)

    def _card_free_until(self, now: float):
        """Lock held. (b30 S1) until when the card is free of the piece on the air: its next chunk's show time less one drawing
        (None = nothing in hand: free; == now = it is needed now)."""
        s = self.sound
        if s is None or getattr(s, "reported", False):
            return None
        if s.unscheduled:
            return now                                      # a prepared piece in hand is drawn as fast as it can be
        due = self.chunk_wall(s, self.next_ci) - self._draw_est()
        return max(now, due)

    def _brain_signal(self, ev: str, b: dict) -> dict:
        """(b30 BRAIN SIGNAL) 'brain_start' / 'brain_done' from the bridge. Never blocks. REPORT: a row; ON: the next piece starts one rung down."""
        _sr = _size_rungs_mod()
        mode = _sr.signal_mode()
        if mode == "off":
            return {"ok": True, "ignored": True}
        with self.lock:
            now = self.clock()
            st = getattr(self, "_bsig", None)
            if st is None:
                st = self._bsig = {"start": None, "done": None}
            if ev == "brain_start":
                st["start"], st["done"] = now, None
            else:
                st["done"] = now
            s = self.sound
            on_air = s is not None and not s.unscheduled and not getattr(s, "reported", False)
            top = int(self.ladder.top) if self.ladder is not None else int(self.size_top)
            lower = int(self.ladder.sizes[1]) if (self.ladder is not None and len(self.ladder.sizes) > 1) else top
            turn = getattr(self.ladder, "turn", "off") if self.ladder is not None else "off"
            if ev == "brain_start":
                would = ("the next piece starts at %d (one rung down); the piece on the air keeps %d to its end" % (lower, int(getattr(s, "size", top)))
                         if on_air else "the next piece starts at %d (one rung down)" % lower)
            else:
                would = "the first piece that starts %.1f s after this goes back to %d" % (_sr.signal_hold_s(), top)
            if mode == "on" and turn != "on":
                would += " (NOT done: SIZE BY TURN is %s)" % turn
            row = {"ev": ev, "mode": mode, "who": str(b.get("why") or "")[:80], "on_air": s.line if on_air else None,
                   "size_now": int(getattr(s, "size", top)) if s is not None else None, "would": would}
        say("brain_signal", **row)
        return {"ok": True, "mode": mode, "would": would}

    def card_plan(self, body: dict) -> dict:
        """(b30 S1, share PLAN-20261217-card-turn-taking.md) POST /card/plan {event, token?, why?, t?} from the bridge: where her
        turn is. NOTHING CHANGES: one 'card_plan' row says what the card plan would do (S3 hold / go, S2 the next piece one
        size down) and until when the card is free of the piece on the air."""
        b = body if isinstance(body, dict) else {}
        ev = str(b.get("event") or "")
        if ev in ("brain_start", "brain_done"):
            return self._brain_signal(ev, b)
        if ev not in self.CARD_PLAN_HOLD + self.CARD_PLAN_GO:
            raise BadRequest("card plan: unknown event %r" % ev[:40])
        with self.lock:
            now = self.clock()
            s, nx = self.sound, self.next
            on_air = s is not None and not s.unscheduled and not getattr(s, "reported", False)
            fu = self._card_free_until(now)
            row = {"turn_event": ev, "on_air": s.line if on_air else None, "next": nx.line if nx is not None else None,
                   "free_for_s": None if fu is None else round(fu - now, 3), "why_in": str(b.get("why") or "")[:80],
                   "size_now": int(getattr(s, "size", self.size_top)) if s is not None else None}
            if b.get("token") is not None:
                row["token"] = b.get("token")
            if self.ladder is not None and len(self.ladder.sizes) > 1:
                row["sizes"] = list(self.ladder.sizes[:2])
            held = self.card_plan_hold
            if held is not None and now - float(held["since"]) > self.CARD_PLAN_TTL_S:
                row["lapsed"] = {"by": held["event"], "after_s": round(now - float(held["since"]), 3)}
                held = self.card_plan_hold = None
            if ev in self.CARD_PLAN_HOLD:
                if on_air and fu is not None and fu - now < 2 * self._draw_est():
                    would = "draw on: the piece on the air needs the card (its next chunk is due)"
                elif s is not None or nx is not None:
                    would = "hold after its due chunks; the next piece one size down" if self.ladder is not None else \
                        "hold after its due chunks"
                else:
                    would = "hold: the card is free; no next chunk starts until go"
                if held is None:
                    self.card_plan_hold = {"event": ev, "since": now}
                else:
                    row["held_since_s"] = round(now - float(held["since"]), 3)
                    row["held_by"] = held["event"]
            elif held is not None and held["event"] in self.CARD_PLAN_ENDS[ev]:
                row["held_s"] = round(now - float(held["since"]), 3)
                row["held_by"] = held["event"]
                would = "go: the hold since %s would end; the next piece back at the top size" % held["event"]
                self.card_plan_hold = None
            elif held is not None:
                row["held_by"] = held["event"]
                would = "hold on: %s does not end a hold by %s" % (ev, held["event"])
            else:
                would = "go: nothing was held"
            row["would"] = would
        say("card_plan", **row)
        return {"ok": True, "report": True, "would": would}

    # ---- (warm start) -------------------------------------------------------------------------------------------------
    def warm_routes(self) -> list:
        """Lock held. The decoder routes a line may START on: the light head opens every line small when busy_reqs is 0;
        with a brain check either may; else the configured start."""
        fb, lh, start = self._warm_route_cfg
        if fb and lh:
            return ["small"] if self.busy_reqs == 0 else ["small", "full"]
        return [start if start in ("small", "full") else "full"]

    def warm_names(self) -> list:
        """Lock held. The start stills a line can begin from: the base and the rest-open loop anchors (pl* are end cues)."""
        names = sorted(a for a in self.anchors if a == "base" or not a.startswith("pl"))
        return names or [""]

    def _warm_route_now(self, s) -> str:
        """Lock held. The route this line's first chunk will be drawn on (the light head's own rule)."""
        fb, lh, start = self._warm_route_cfg
        if fb and lh and (self.busy_reqs == 0 or self.brain_busy()):
            return "small"
        if fb and lh and self._reply_sticky(s):
            return "small"                         # (b26 reply_light) its first chunk is drawn on the small decoder
        return start if start in ("small", "full") else "full"

    def _warm_for(self, s):
        if not self.warm_on or s is None:
            return None, None
        key = (getattr(s, "anchor", None) or ("base" if self.anchors else ""), self._warm_route_now(s))
        return self.warm.get(key), key

    def _warm_missing(self):
        for r in self.warm_routes():
            for a in self.warm_names():
                if (a, r) not in self.warm and (a, r) not in self.warm_failed:
                    return a, r
        return None

    def _warm_job(self, miss) -> dict:
        """Lock held. The job that draws one start still's quiet lead (anchor, route) = miss: by the idle drawer, or by
        Setup's --make-warm (Init, 2026-11-30) before the first exchange."""
        return {"warm_make": True, "anchor": miss[0], "route": miss[1], "chunks": self.lead_chunks,
                "sr": self.last_sr, "back_route": "small" if self.light_now else "full",
                "samples": np.zeros(chunk_samples(self.slice_len, self.fps, self.last_sr), np.float32)}

    def store_warm(self, anchor: str, route: str, state, draw_s: float) -> None:
        with self.lock:
            self.warm[(anchor, route)] = state
            self.counts["warm_starts"] = len(self.warm)
        say("warm_start_made", anchor=anchor, route=route, draw_s=round(draw_s, 3), have=len(self.warm))
        if callable(self.warm_saver):
            try:
                self.warm_saver(anchor, route, state)
            except Exception as e:  # noqa: BLE001 - kept in memory anyway
                say("warm_start_not_saved", anchor=anchor, route=route, why="%s: %s" % (type(e).__name__, str(e)[:120]))

    def next_job(self) -> dict | None:
        """The next chunk to draw, or None. {"line", "ci", "samples", "sr", "reset"}. (the stall's land, 11-29) the line
        and the time a chunk is handed to the drawer are kept: a held piece's forecast counts its chunk in progress."""
        job = self._pick_job()
        if isinstance(job, dict) and job.get("line"):
            with self.lock:
                self.job_line, self.job_at = job.get("line"), self.clock()
        return job

    def _pick_job(self) -> dict | None:
        with self.lock:
            s = self.sound
            thinking = self.think_on and (self.clock() < self.thinking_until or self._think_file_says())
            if (self.warm_on and self.ready and not thinking and self.next is None
                    and (s is None or getattr(s, "reported", False))
                    and self.clock() - float(getattr(self, "draw_at", -1e9) or -1e9) >= self.warm_idle_s):
                miss = self._warm_missing()
                if miss is not None:
                    # (warm start) idle: one start still's quiet lead, drawn now and kept for every line that starts from it
                    return self._warm_job(miss)
            if (self.prime_on and self.ready and self.primed is None and not thinking
                    and (s is None or getattr(s, "reported", False))
                    and not (self.prime_idle_only and self.next is not None)):
                # (a1) idle: the quiet lead needs no sound, so it is drawn now and kept in the drawer. (b26 H2) with
                # prime_idle_only never while a next piece waits: it is promoted below and starts warm or from its own state
                say("prime_quiet_lead", chunks=self.lead_chunks, after=(s.line if s is not None else None),
                    next=(self.next.line if self.next is not None else None))
                return {"prime": True, "chunks": self.lead_chunks, "sr": self.last_sr,
                        "samples": np.zeros(chunk_samples(self.slice_len, self.fps, self.last_sr), np.float32)}
            if self.next is not None and self.prepare_next:
                born = float(getattr(self.next, "created", self.clock()))
                if self.queued_ahead and s is not None:
                    # (e4) a queued piece waits while the line before is heard: its TTL counts from that line's END, reported
                    # (drawn) or not. Gate A 11-28 16:45 (r1852-1-p3): the old `not reported` test dropped the piece the tick
                    # after the line before finished drawing, by its ARRIVAL (31.8 s > 30), one tick before it was promoted.
                    try:
                        born = max(born, float(s.wall_end()))
                    except Exception:  # noqa: BLE001
                        pass
                if self.clock() - born > self.prepare_ttl_s:
                    say("line_done", line=self.next.line, why="prepared and never scheduled", next=True)
                    self.next, self.next_pictures, self.next_ci_n, self.next_state = None, [], 0, None
                elif s is None or getattr(s, "reported", False) or getattr(s, "declined", ""):
                    self._promote_next("the line before it ended")
                    s = self.sound
                elif self._slack_s(s) > 0 and not self._ahead_guarded(s) and not self._rung_blocks_ahead(s):
                    nj = self._next_job()                # (S4) the line on the air can wait one drawing: the next line's
                    if nj is not None:                    # first chunk now. (b26 F1) never while it is losing ground
                        return nj
                elif self.next_before_tail != "off" and self._tails_only(s) and not self._rung_blocks_ahead(s):
                    if self.next_before_tail == "on" and self.next_ci_n < self.lead_chunks + 1:
                        nj = self._next_job()            # (b30 (d)) its sound is all drawn: the next piece's chunk before this one's quiet tail
                        if nj is not None:
                            if getattr(s, "_nbt_said", "") != "on":
                                s._nbt_said = "on"
                                say("next_before_tail", line=s.line, next=self.next.line, mode="on", tails_left=self._tails_left(s))
                            return nj
                    elif self.next_before_tail == "report" and getattr(s, "_nbt_said", "") != "report" and self.next_ci_n < self.lead_chunks + 1:
                        s._nbt_said = "report"
                        say("next_before_tail", line=s.line, next=self.next.line, mode="report", tails_left=self._tails_left(s),
                            tail_due_in_s=round(self.chunk_wall(s, self.next_ci) - self.clock(), 3),
                            why="its sound is all drawn: the next piece's first chunk would be drawn before its tail")
            if s is None or getattr(s, "declined", "") or getattr(s, "dead", False):
                return None                      # (R2) a dead line draws nothing more
            if s.unscheduled:
                born = float(getattr(s, "created", self.clock()))
                if self.queued_ahead:
                    born = max(born, float(getattr(s, "promoted_at", 0.0) or 0.0))   # (e4) its wait counts from its promotion
                if self.ttl_after_sound:
                    born = self._ttl_after_sound(s, born)    # (b26 fault A) ... and never before the sound before it ends
                if self.clock() - born > self.prepare_ttl_s:
                    self._line_done("prepared and never scheduled")
                    self.sound, self.pictures, self.next_ci, self.tails, self.reset_due = None, [], 0, 0, True
                    return None
                ahead_s = self.queue_ahead_s if (self.queued_ahead and getattr(s, "queued_aim", None) is not None) else self.prepare_ahead_s
                h = getattr(s, "hold", None)
                if h and h.get("sized"):                 # (R1) a held piece is drawn ahead to the chunks it waits for
                    ahead_s = max(ahead_s, (self.lead_chunks + 1 + int(h["n"])) * self.slice_len / self.fps + 1e-3)
                va = float(getattr(s, "valve_ahead_s", 0.0) or 0.0) if self.relief_valve else 0.0
                if va > 0:                               # (b26 relief valve) drawn ahead through the valve's hold
                    ahead_s = max(ahead_s, va + self.lead_chunks * self.slice_len / self.fps + 1e-3)
                if self.next_ci * self.slice_len / self.fps >= ahead_s:
                    return None                  # far enough ahead of a line that may yet be cancelled: wait
                if ((not getattr(s, "handed", False) or getattr(s, "redraw_pin", False))
                        and float(getattr(s, "pin_until", 0.0) or 0.0) > self.clock()):
                    return None                  # (S4) its start may yet move onto her listening plate (a stall is asked)
            elif (self.queued_ahead and self.lead_cap_s > 0 and not getattr(s, "reported", False)
                  and self.chunk_wall(s, self.next_ci) - self.clock() > self.lead_cap_s):
                return None                      # (e4 11-28) the line on the air is lead_cap_s ahead: the card waits
            if self.ladder is not None and self.next_ci == 0 and self.reset_due:
                self._size_for(s)                # (size rungs) this piece's size, once, at its start
            off_top = self.ladder is not None and int(getattr(s, "size", self.size_top)) != self.size_top
            # ^ a piece on a lower rung starts from its own reset: the stored quiet leads and the primed lead are the top size's
            warm_job = None
            if self.next_ci == 0 and self.reset_due and self.warm_on and not off_top:
                st, key = self._warm_for(s)
                if st is not None:
                    # (warm start) the stored quiet lead of this still: the line starts at its first shown chunk with motion
                    # behind it, and nothing more is drawn now
                    self.next_ci = self.lead_chunks
                    s.drawn, s.warm_from, warm_job = self.lead_chunks, key, st
                    say("warm_start_used", line=s.line, anchor=key[0], route=key[1])
            if warm_job is not None:
                pass
            elif (self.next_ci == 0 and self.reset_due and self.primed is not None and not off_top
                    and self.primed == (getattr(s, "anchor", None) or "")):
                # (a1) the drawer already holds the quiet lead for this still: the line starts at its first shown chunk
                self.next_ci, self.reset_due = self.lead_chunks, False
                s.drawn, s.primed_lead = self.lead_chunks, True
            elif (self.next_ci == 0 and self.reset_due and self.loop_no_lead and self.lead_chunks and not off_top
                  and getattr(s, "loop_start_frame", None) is not None):
                # (B3a) no quiet lead: the first chunk drawn is her first shown chunk, straight from the loop frame anchor
                self.next_ci = self.lead_chunks
                s.drawn, s.no_lead = self.lead_chunks, True
            ns = chunk_samples(self.slice_len, self.fps, s.sr)
            final = s.final(self.idle_s)
            seg = s.chunk(self.next_ci, ns, final)
            n_tail = self._tails_for(s, ns)
            if seg is not None and self._skip_last(s, ns, final) and self.next_ci >= s.buf.size // ns:
                # (b26 service road c) the last chunk holds a sliver of sound: not drawn, the line ends on the one before
                if self.next_ci == getattr(s, "drawn", -1):
                    self._line_done("the line ended (a near-empty last chunk skipped)")
                return None
            if seg is None:
                if not final or self.tails >= n_tail or s.buf.size > self.next_ci * ns:
                    if final and self.tails >= n_tail and self.next_ci == getattr(s, "drawn", -1):
                        self._line_done("the line ended")
                    return None
                if self._hold_for_join(s, ns):
                    return None
                seg = np.zeros(ns, np.float32)     # one quiet chunk after the words: her mouth closes on a picture
                self.tails += 1
            elif s.buf.size < (self.next_ci + 1) * ns and self._hold_for_join(s, ns):
                return None                        # (b) the last part chunk: a joining rest may still fill it
            self.primed = None                     # the drawer moves on: whatever was primed is spent
            job = {"line": s.line, "ci": self.next_ci, "samples": seg, "sr": s.sr, "reset": self.reset_due, "sound": s}
            if self.ladder is not None:
                job["size"] = int(getattr(s, "size", self.size_top))     # the drawer's view for this piece
            if self.restore_state is not None:
                job["restore"], self.restore_state = self.restore_state, None     # (S4) a promoted next line's drawer state
            if (self.loop_on and getattr(s, "loop_clock", None) and not s.unscheduled and final
                    and not getattr(s, "loop_cued", False) and s.buf.size < (self.next_ci + 1) * ns):
                # (B2) her sound ends in this chunk: from here the reference is the PLAIN loop frame on the glass at the
                # line's last tail picture
                last_t = self.chunk_wall(s, self.next_ci + min(self.loop_tail_chunks, n_tail) + 1)
                f = self.loop_frame_at(s.loop_clock, last_t)
                if self.valve_breath_tail and getattr(s, "valve_pause", False) and (getattr(s, "valve_breath", False)
                                                                                    or getattr(s, "breath_tail_drawn", False)):
                    f = self.breath_start_frame        # (b26 breath tail) aim at the frame the breath's first clip starts on
                name = self.loop_anchor(getattr(s, "anchor_pfx", "") + "pl", f)
                if name:
                    job["cue"], s.loop_cued, s.loop_end_frame = name, True, f
                    say("loop_end", line=s.line, frame=f, anchor=name, last_picture_at=round(last_t, 3))
            if self.fallback_on:
                use = self._fallback_use(s, seg)
                if use:
                    job["use"] = use
                elif self.decoder_sync and job.get("restore") is not None:
                    # (b26 decoder_sync) the state put back at a promotion carries the decoder that piece's FIRST chunk was
                    # drawn on; the line on the air may have changed decoder since. The drawer is told the one believed.
                    job["use"] = "small" if self.light_now else "full"
            if getattr(s, "anchor", None):
                job["anchor"] = s.anchor
            if warm_job is not None:
                job["warm"] = warm_job                 # (warm start) put back after the reset, before the first draw
            s._due_ci, s._due_handed_at = self.next_ci, self.clock()     # (b30 DUE HOLD) when this chunk is expected: /pictures next_due_at
            self.next_ci += 1
            self.reset_due = False
            s.handed = True                        # (S4) a chunk of it is with the drawer: its start is fixed
            return job

    def store(self, line: str, ci: int, jpgs: list, draw_s: float, sound=None, dec=None) -> int:
        """A drawn chunk's pictures. The line is known by its own sound object when the job carries it (2026-11-24, the
        release proof: a chunk taken while the prepared line was still "prep-..." and stored after the player renamed it
        was thrown away, a hole of 28 pictures); by name otherwise."""
        with self.lock:
            same = (self.sound is not None and self.sound is sound) if sound is not None else \
                (self.sound is not None and self.sound.line == line)
            if not same:
                say("chunk_dropped", line=line, ci=ci, why="the line was cancelled or replaced while it was drawn")
                return 0                      # the line was replaced while it was drawn: its pictures are no use
            line = self.sound.line
            if getattr(self.sound, "_due_ci", None) == ci:
                self.sound._due_ci = None          # (b30 DUE HOLD) in hand: nothing of it is due
            is_stored = bool(self.stored_no_step and getattr(self.sound, "stored", False))
            if not is_stored and self.decline_slow_s > 0 and ci >= self.lead_chunks and not getattr(self.sound, "judged", False):
                self.sound.judged = True
                if draw_s > self.decline_slow_s:
                    why = ("the drawing is running slow (%.2f s for a %.2f s chunk): her tiles paint this line from its start"
                           % (draw_s, self.slice_len / self.fps))
                    self.sound.declined = why
                    self.decline_at = self.clock()
                    say("declined", line=line, ci=ci, draw_s=round(draw_s, 3), why=why)
                    self._line_done("declined: " + why)
                    return 0
            base = ci * self.slice_len - self.lead_k
            for j, jpg in enumerate(jpgs):
                k = base + j
                if k < 0:
                    continue                   # the quiet lead: drawn for the lead-in, never shown
                self.pictures.append({"k": k, "t": picture_time(self.sound.t0, k, self.fps),
                                      "jpg": base64.b64encode(jpg).decode("ascii")})
            self.pictures = self.pictures[-self.keep:]
            if not is_stored:
                self.draw_s = (self.draw_s + [round(draw_s, 3)])[-50:]; self.draw_at = self.clock(); self._trigger_tick()
                self._note_dec(dec, self.sound, draw_s)
            trust = False
            if self.full_first:
                # (b30 FULL FIRST) the full decoder's own times, for the hand-back's reckoning; and after a hand-back the full decoder is trusted while pictures are in hand
                if self.draw_dec == "full" and not is_stored:
                    self._full_hist = (self._full_hist + [(self.clock(), int(getattr(self.sound, "size", self.size_top)), float(draw_s))])[-12:]
                # HIS RULING 12-19 ('even tiles look better than freeze face'): the loss-driven light route is OFF under FULL FIRST (full_first_light 0, the default): the
                # drawing stays on the full decoder, the size steps down at the next piece, the valve's silent pause clips buy time, and a picture that still comes late
                # is let go to his tiles by the player (its own rule). full_first_light 1 = the light route as the LAST level: only with the pictures in hand under
                # hand_back_floor_s (and only after a hand-back or with the valve on), and handed back when they cover the loss.
                trust = bool(not self.light_now and not self.sound.unscheduled and (
                    not self.ff_light or ((getattr(self.sound, "hb_done", False) or self.relief_valve)
                                          and self.chunk_wall(self.sound, ci + 1) - self.clock() >= self.hb_floor_s)))
            losing = bool(self.fallback_on and not self.sound.unscheduled and draw_s > self.light_behind_x * self.slice_len / self.fps)
            if losing and not trust and not is_stored:
                self.behind = True                 # (A6) the drawing runs slower than her sound: go light at the next chance
            self.sound.draw_s = getattr(self.sound, "draw_s", []) + [round(draw_s, 3)]
            self.sound.chunk_log = (getattr(self.sound, "chunk_log", []) + [(dec, round(draw_s, 3))])[-30:]
            if (not is_stored and self.light_losing and self.fallback_on and not self.behind and not self.light_now
                    and not self.sound.unscheduled and not getattr(self.sound, "reported", False)):
                # (b26 F2, sooner) the full decoder at 512 sits UNDER the trip-line above (1.18-1.235 s against 1.232) and
                # still loses 0.1 s a chunk: a run of chunks that each took as long as they last, or longer, is "behind" too
                mine = self.sound.draw_s[-self.light_losing_n:]
                live = self.slice_len / float(self.fps)
                if len(mine) >= self.light_losing_n and min(mine) >= live:
                    losing = True
                    if not trust:
                        self.behind = True
                    self.counts["light_losing"] = self.counts.get("light_losing", 0) + 1
                    say("light_losing", line=line, ci=ci, last_s=mine,
                        why="its last %d chunks were each drawn slower than they last (%.2f s of video): losing ground"
                            % (len(mine), live))
            if (not is_stored and self.full_first and losing and not self.light_now and self.draw_dec == "full"
                    and self.ladder is not None and not getattr(self.sound, "full_lost", False)
                    and int(getattr(self.sound, "size", self.size_top)) > min(self.ladder.sizes)):
                # (b30 FULL FIRST, A) lost ground on the FULL decoder at a size above the lowest rung. A size never changes inside a piece, so this piece goes light as
                # before (and may be handed back); the NEXT piece starts one rung down on the full decoder.
                sz = int(getattr(self.sound, "size", self.size_top))
                self.sound.full_lost = True
                self.counts["size_before_light"] = self.counts.get("size_before_light", 0) + 1
                say("size_before_light", line=line, ci=ci, size=sz, next_size=max([x for x in self.ladder.sizes if x < sz] or [sz]), floor=min(self.ladder.sizes),
                    decoder="full", draw_s=[round(float(x), 3) for x in self.sound.draw_s[-3:]],
                    bank_s=round(self.chunk_wall(self.sound, ci + 1) - self.clock(), 3),
                    why="the full decoder lost ground at %d: this piece cannot change size inside the line; the next piece starts smaller on the full decoder" % sz)
            self.sound.drawn = ci + 1
            if self.sized_hold and ci == self.lead_chunks and self.sound.unscheduled:
                self._sized_check(self.sound, "its first chunk is drawn", own_draw_s=draw_s)
            say("chunk_done", line=line, ci=ci, k_first=base, k_last=base + len(jpgs) - 1, draw_s=round(draw_s, 3),
                unscheduled=bool(self.sound.unscheduled), decoder=self.draw_dec, size=int(getattr(self.sound, "size", self.size_top)),
                anchor=str(getattr(self.sound, "anchor", "") or ""))
            if ci == 0:
                say("first_chunk", line=line, ready_at=round(self.clock(), 3),
                    ahead_s=round(self.sound.t0 - self.clock(), 3), draw_s=round(draw_s, 3))
            self.counts["chunks"] += 1
            self.counts["pictures"] += len(jpgs)
            return len(jpgs)

    def pictures_after(self, line: str, after: int) -> dict:
        with self.lock:
            dl = self.done_line
            if (self.keep_done and dl is not None and dl["line"] == line
                    and (self.sound is None or self.sound.line != line) and self.clock() - dl["at"] <= self.keep_done_s):
                out = {"line": line, "fps": self.fps, "t0": dl["t0"], "sound_until": dl["until"], "done": True,
                       "pictures": [p for p in dl["pictures"] if p["k"] > after]}
                if dl.get("end_at") is not None:
                    out["line_end_at"] = dl["end_at"]
                if self.pose_by_film:
                    out["anchor"] = dl.get("anchor", "")
                return out
            if self.sound is None or self.sound.line != line:
                return {"line": line, "fps": self.fps, "t0": None, "pictures": [],
                        "note": "not the line in hand"}
            if getattr(self.sound, "declined", ""):
                return {"line": line, "fps": self.fps, "t0": self.sound.t0, "pictures": [],
                        "declined": self.sound.declined}
            out = {"line": line, "fps": self.fps, "t0": self.sound.t0,
                   "sound_until": round(self.sound.wall_end(), 4),      # (b) a joined rest included: the slot's line end
                   "pictures": [p for p in self.pictures if p["k"] > after]}
            if due_hold_on() and getattr(self.sound, "_due_ci", None) is not None:
                # (b30 DUE HOLD) a chunk of this line is with the drawer: when it should be done (its start + the recent median draw)
                xs = sorted(float(x) for x in self.draw_s[-4:]) or [1.0]
                out["next_due_at"] = round(float(self.sound._due_handed_at) + xs[len(xs) // 2], 4)
            if self.pose_by_film:
                out["anchor"] = str(getattr(self.sound, "anchor", "") or "")      # (12-14) the still it was REALLY drawn from: the slot's paste gate keys on it (pose set on only)
            s = self.sound
            if self.loop_on and not s.unscheduled and s.final(self.idle_s):
                # (B2) when its last tail picture is shown: the slot paints the drawn head to there and dissolves out
                ns = chunk_samples(self.slice_len, self.fps, s.sr)
                n_sound = self._n_sound(s, ns)
                out["line_end_at"] = round(self.chunk_wall(s, n_sound + self._tails_for(s, ns)), 4)
            return out

    def health(self) -> dict:
        with self.lock:
            med = float(np.median(self.draw_s)) if self.draw_s else None
            return {"ok": True, "ready": self.ready, "why": self.why, "fps": self.fps, "size": self.size,
                    "new_pictures_per_chunk": self.slice_len, "head_box": self.box.get("head_box"),
                    "frame_wh": self.box.get("frame_wh"), "line": self.sound.line if self.sound else None,
                    "draw_s_median": med, **self.counts, "library": self.library,
                    **({"size_now": int(getattr(self.sound, "size", self.size_top)) if self.sound is not None else self.size_top,
                        "sizes": list(self.ladder.sizes)} if self.ladder is not None else {}),
                    # (stored lines) is anything of hers in hand or queued, and how long since the last chunk was drawn
                    "in_hand": bool(self.next is not None or (self.sound is not None
                                                              and not getattr(self.sound, "reported", False))),
                    "idle_s": (round(self.clock() - float(self.draw_at), 2) if getattr(self, "draw_at", None) else None)}


_JPEG_POOL = None
_JPEG_POOL_N = 1


def cool_half_on(env: dict | None = None) -> bool:
    """(b29 part B1; ON by default since b30, his yes 12-16) Pin the drawn-head process onto the machine's cool L3 cache
    group; pins nothing on one-CCD chips. HOUSE_FLASHHEAD_COOL_HALF=0 turns it off."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_FLASHHEAD_COOL_HALF", "1")).strip().lower() in ("1", "true", "yes", "on")


def blocking_sync_on(env: dict | None = None) -> bool:
    """(b29 part B2/B4; ON by default since b30, his yes 12-16) Ask the CUDA driver for blocking sync instead of busy-spin
    before CUDA init. HOUSE_FLASHHEAD_BLOCKING_SYNC=0 turns it off."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_FLASHHEAD_BLOCKING_SYNC", "1")).strip().lower() in ("1", "true", "yes", "on")


def gpu_u8_bgr_on(env: dict | None = None) -> bool:
    """(b30 12-22) Pixel-exact GPU uint8 + BGR export, 4 JPEG workers on the service's own cores, and NumPy audio ring.
    Default ON; HOUSE_FLASHHEAD_GPU_U8_BGR=0 restores the stock float32 transfer, RGB copy, deque, and 1 worker."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_FLASHHEAD_GPU_U8_BGR", "1")).strip().lower() not in ("0", "false", "no", "off")


def fast_vae_on(env: dict | None = None) -> bool:
    """(b30 12-22) Static-graph hybrid_4chunk WanVAE decoder + full-tensor encoder + channels_last_3d + cudnn.benchmark.
    Default ON (visual passed 12-22); HOUSE_FLASHHEAD_FAST_VAE=0 restores the stock decoder byte for byte."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_FLASHHEAD_FAST_VAE", "1")).strip().lower() not in ("0", "false", "no", "off")


def jpeg_workers_n(env: dict | None = None) -> int:
    """(b29 part B3; b30 12-22 default 4 when HOUSE_FLASHHEAD_GPU_U8_BGR is on, else 1) Worker count for per-chunk JPEG
    encoding (cv2 releases the GIL; ThreadPoolExecutor workers inherit this process's cool-half CPU affinity)."""
    e = os.environ if env is None else env
    explicit = "HOUSE_FLASHHEAD_JPEG_WORKERS" in e and bool(str(e["HOUSE_FLASHHEAD_JPEG_WORKERS"]).strip())
    if not explicit and not gpu_u8_bgr_on(e):
        return 1
    try:
        return max(1, min(8, int(str(e.get("HOUSE_FLASHHEAD_JPEG_WORKERS", "4")).strip() or "4")))
    except ValueError:
        return 1


def enable_cuda_blocking_sync(env: dict | None = None) -> dict:
    """(b29 part B2/B4) Set CU_CTX_SCHED_BLOCKING_SYNC (4) via the CUDA driver API (libcuda.so.1) BEFORE CUDA init
    so every runtime in the process shares blocking sync; falls back to libcudart if libcuda is unavailable."""
    if not blocking_sync_on(env):
        return {"enabled": False}
    import ctypes  # noqa: PLC0415
    try:
        cu = ctypes.CDLL("libcuda.so.1")
        if int(cu.cuInit(ctypes.c_uint(0))) == 0:
            fn = getattr(cu, "cuDevicePrimaryCtxSetFlags_v2", None) or getattr(cu, "cuDevicePrimaryCtxSetFlags", None)
            if fn is not None:
                rc = int(fn(ctypes.c_int(0), ctypes.c_uint(4)))
                if rc == 0:
                    return {"enabled": True, "lib": "libcuda.so.1", "api": fn.__name__, "rc": 0}
    except OSError:
        pass
    for libname in ("libcudart.so", "libcudart.so.13", "libcudart.so.12"):
        try:
            rt = ctypes.CDLL(libname)
            rc = int(rt.cudaSetDeviceFlags(ctypes.c_uint(4)))
            return {"enabled": rc == 0, "lib": libname, "api": "cudaSetDeviceFlags", "rc": rc}
        except OSError:
            continue
    return {"enabled": False, "why": "no CUDA driver/runtime library found"}


def apply_cool_half_pin(env: dict | None = None) -> str:
    """(b29 part B1) Pin this process to the machine's cool L3 group unless HOUSE_FLASHHEAD_COOL_HALF=0; no-op elsewhere."""
    if not cool_half_on(env):
        return ""
    try:
        lib = str(Path(__file__).resolve().parents[1] / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import paint_cores  # noqa: PLC0415
        return paint_cores.pin_cool_half("flashhead", log=None, env=env)
    except Exception:  # noqa: BLE001
        return ""


class _BgrList(list):
    """List of contiguous HxWx3 uint8 BGR frames already flipped on GPU (skips CPU rgb[:, :, ::-1] copy)."""
    is_bgr = True


def encode_jpeg(rgb: np.ndarray, quality: int, is_bgr: bool = False) -> bytes:
    import cv2  # noqa: PLC0415
    arr = rgb if is_bgr else np.ascontiguousarray(rgb[:, :, ::-1])
    ok, buf = cv2.imencode(".jpg", arr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise RuntimeError("a picture could not be written as JPEG")
    return buf.tobytes()


def encode_jpegs(pics: list, quality: int) -> list[bytes]:
    global _JPEG_POOL, _JPEG_POOL_N
    is_bgr = bool(getattr(pics, "is_bgr", False))
    n = jpeg_workers_n()
    if n <= 1 or len(pics) <= 1:
        return [encode_jpeg(p, quality, is_bgr=is_bgr) for p in pics]
    if _JPEG_POOL is None or _JPEG_POOL_N != n:
        from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415
        _JPEG_POOL = ThreadPoolExecutor(max_workers=n, thread_name_prefix="fh-jpeg")
        _JPEG_POOL_N = n
    return list(_JPEG_POOL.map(lambda p: encode_jpeg(p, quality, is_bgr=is_bgr), pics))


def draw_warm(hub: Hub, drawer, job: dict) -> bool:
    """(warm start) one start still's quiet lead, drawn while idle (or by Setup's --make-warm); its state is kept for every
    line from that still. True when it was made and kept; a failure marks it failed (never tried again in this process)."""
    sw, take = getattr(drawer, "use", None), getattr(drawer, "warm_state", None)
    if not callable(take):
        with hub.lock:
            hub.warm_failed.add((job["anchor"], job["route"]))
        return False
    t = time.perf_counter()
    try:
        if callable(sw):
            sw(job["route"])
        drawer.reset(job["anchor"]) if job.get("anchor") else drawer.reset()
        for _ in range(int(job["chunks"])):
            drawer.draw(job["samples"], job["sr"])
        state = take()
    except Exception as e:  # noqa: BLE001
        if is_out_of_memory(e):
            free = getattr(drawer, "after_oom", None)
            if callable(free):
                free()
        with hub.lock:
            hub.warm_failed.add((job["anchor"], job["route"]))
        say("warm_start_failed", anchor=job["anchor"], route=job["route"], error="%s: %s" % (type(e).__name__, str(e)[:160]))
        return False
    finally:
        if callable(sw):
            sw(job.get("back_route") or "full")      # the drawer back on the route the next line expects
    hub.store_warm(job["anchor"], job["route"], state, time.perf_counter() - t)
    return True


def work_once(hub: Hub, drawer, quality: int) -> bool:
    """Draw one chunk if one is ready. True when something was drawn. The drawer is the real one or a stand-in with
    .reset() and .draw(samples, sr) -> list of RGB pictures."""
    job = hub.next_job()
    if job is None:
        return False
    _want = job.get("size") or getattr(drawer, "top_size", None)
    if _want and callable(getattr(drawer, "use_size", None)):
        drawer.use_size(int(_want))                 # (size rungs) the view this piece is drawn on; the idle jobs (prime, warm) are the top's
    if job.get("warm_make"):
        draw_warm(hub, drawer, job)
        return True
    if job.get("prime"):
        # (a1) the quiet lead, drawn while idle and kept in the drawer (its pictures are never shown)
        try:
            drawer.reset()
            for _ in range(int(job["chunks"])):
                drawer.draw(job["samples"], job["sr"])
        except Exception as e:  # noqa: BLE001
            if not is_out_of_memory(e):
                raise
            free = getattr(drawer, "after_oom", None)
            if callable(free):
                free()
            with hub.lock:
                hub.prime_on = False               # not tried again: each line draws its own quiet lead, as before
            say("prime_failed", why="the card memory limit was reached while drawing the quiet lead; priming is off",
                error="%s: %s" % (type(e).__name__, str(e)[:200]))
            return True
        hub.primed_done("")
        return True
    if job.get("next"):
        # (S4) the next line's chunk, drawn between the line on the air's chunks: its drawer state is put back after
        snap, back = getattr(drawer, "snapshot", None), getattr(drawer, "restore", None)
        if not (callable(snap) and callable(back)):
            return False
        cur = snap()
        try:
            if job["reset"]:
                drawer.reset(job["anchor"]) if job.get("anchor") else drawer.reset()
                if job.get("warm") is not None:
                    drawer.warm_restore(job["warm"])      # (warm start) the stored quiet lead behind its first chunk
            else:
                back(job["state"] if "state" in job else hub.next_state)    # (e4 11-29) the state handed out with the job
            if job.get("use"):
                sw = getattr(drawer, "use", None)
                if callable(sw):
                    sw(job["use"])                  # (b26 reply_light) the reply fell behind: drawn ahead on the small decoder
            t = time.perf_counter()
            pics = drawer.draw(job["samples"], job["sr"])
            dt = time.perf_counter() - t
            dec = getattr(drawer, "decoder", None)          # (b26 H1) what this chunk was drawn with
            state = snap()
        finally:
            back(cur)
        hub.store_next(job["line"], job["ci"], encode_jpegs(pics, quality), dt, job.get("sound"), state,
                       dec=dec)
        return True
    if job.get("restore") is not None:
        back = getattr(drawer, "restore", None)
        if callable(back):
            back(job["restore"])                    # (S4) the promoted line carries on from its own drawn chunk
    if job.get("cue"):
        cue = getattr(drawer, "cue", None)
        if callable(cue):
            cue(job["cue"])                         # (B2) the reference becomes the loop frame she will land on
    if job.get("use"):
        sw = getattr(drawer, "use", None)
        if callable(sw):
            sw(job["use"])                          # (A6) the light fallback, or back to the full decoder at a new line
    if job["reset"]:
        if job.get("anchor"):
            drawer.reset(job["anchor"])        # the line's named anchor (the anchor set)
        else:
            drawer.reset()                      # today
        if job.get("warm") is not None:
            drawer.warm_restore(job["warm"])    # (warm start) the stored quiet lead behind its first chunk
    t = time.perf_counter()
    try:
        pics = drawer.draw(job["samples"], job["sr"])
    except Exception as e:  # noqa: BLE001  only the card memory limit is handled here; anything else goes to work()
        if not is_out_of_memory(e):
            raise
        why = "the card memory limit was reached (the route's cap); this line is dropped and her tiles paint it"
        hub.drop_line(job.get("sound"), job["line"], why)
        free = getattr(drawer, "after_oom", None)
        if callable(free):
            free()
        say("draw_failed", line=job["line"], ci=job["ci"], why=why, error="%s: %s" % (type(e).__name__, str(e)[:200]))
        return True
    jpgs = encode_jpegs(pics, quality)
    hub.store(job["line"], job["ci"], jpgs, time.perf_counter() - t, sound=job.get("sound"),
              dec=getattr(drawer, "decoder", None))
    peak = getattr(drawer, "card_peak", None)
    if callable(peak):
        hub.note_peak(job.get("sound"), peak())
    return True


def work(hub: Hub, drawer, quality: int, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            if not work_once(hub, drawer, quality):
                stop.wait(0.005)
        except Exception as e:  # noqa: BLE001  a bad chunk must not end the service; the conductor paints tiles
            say("draw_failed", why="%s: %s" % (type(e).__name__, e))
            stop.wait(0.2)


# ---- the web side -------------------------------------------------------------------------------------------------------

def make_handler(hub: Hub):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, obj: dict) -> None:
            data = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            if u.path == "/health":
                return self._send(200, hub.health())
            if u.path == "/pictures":
                q = parse_qs(u.query)
                try:
                    after = int((q.get("after") or ["-1"])[0])
                except ValueError:
                    after = -1
                return self._send(200, hub.pictures_after((q.get("line") or [""])[0], after))
            if u.path == "/line/state":
                return self._send(200, hub.line_state((parse_qs(u.query).get("line") or [""])[0]))
            if u.path == "/size/log":
                return self._send(200, hub.size_rows())      # (size rungs) the quiet lines for the Wall's log
            return self._send(404, {"ok": False, "why": "no such page here"})

        def do_POST(self):  # noqa: N802
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, OSError):
                return self._send(400, {"ok": False, "why": "the request is not readable JSON"})
            try:
                if self.path == "/line/feed":
                    return self._send(200, hub.feed(body))
                if self.path == "/line/end":
                    return self._send(200, hub.end(body))
                if self.path == "/line/schedule":
                    return self._send(200, hub.schedule(body))
                if self.path == "/line/cancel":
                    return self._send(200, hub.cancel(body))
                if self.path == "/line/let_go":
                    return self._send(200, hub.let_go(body))      # (R2)
                if self.path == "/line/recue":
                    return self._send(200, hub.recue(body))       # (S4)
                if self.path == "/line/join":
                    return self._send(200, hub.join(body))
                if self.path == "/line/unjoin":
                    return self._send(200, hub.unjoin(body))
                if self.path == "/think":
                    return self._send(200, hub.think(body))
                if self.path == "/card/plan":
                    return self._send(200, hub.card_plan(body))      # (b30 S1) report only
                if self.path == "/line/valve":
                    return self._send(200, hub.valve(body))       # (b26 relief valve)
            except BadRequest as e:
                return self._send(400, {"ok": False, "why": str(e)})
            return self._send(404, {"ok": False, "why": "no such page here"})

        def log_message(self, fmt, *args):  # quiet: the conductor polls 25 times a second
            return

    return Handler


# ---- the real drawer (FlashHead; torch is imported only here) ----------------------------------------------------------

class FlashHeadDrawer:
    """The reference loop of the 11-24 trial (soulx-trial-20261123/scripts/e2e_turn.py), kept warm: the 8 s sound
    window, the sound-guidance patch on the first passes, one chunk of new pictures per call."""

    def __init__(self, cfg: dict, still_path: str, anchors: list | None = None) -> None:
        repo = str(cfg["repo"])
        os.chdir(repo)                       # FlashHead reads its own settings file by a relative path
        if repo not in sys.path:
            sys.path.insert(0, repo)
        import torch  # noqa: PLC0415
        import librosa  # noqa: PLC0415
        from collections import deque  # noqa: PLC0415
        from flash_head import inference as FI  # noqa: PLC0415
        from flash_head.inference import (get_audio_embedding, get_base_data, get_infer_params,  # noqa: PLC0415
                                          get_pipeline, run_pipeline)
        from flash_head.utils.utils import match_and_blend_colors_torch  # noqa: PLC0415
        self.torch, self.librosa, self.deque = torch, librosa, deque
        self._emb, self._run = get_audio_embedding, run_pipeline
        total = torch.cuda.get_device_properties(0).total_memory
        self.limit_gib = float(cfg["vram_cap_gb"])           # the route's cap (card_cfg): torch's hard limit
        torch.cuda.set_per_process_memory_fraction(card_limit_fraction(self.limit_gib, total), 0)
        size = int(cfg["size"])
        FI.infer_params["height"] = size
        FI.infer_params["width"] = size
        try:
            import torchao  # noqa: F401, PLC0415
            have_ao = True
        except ImportError:
            have_ao = False
        if cold_cache_compile_on():
            enable_compile_cache_runtime(torch)
        self.gpu_u8_bgr = bool(cfg.get("gpu_u8_bgr", True))
        self.fast_vae = bool(cfg.get("fast_vae", True))
        self._fast_vae_guard = None
        if self.fast_vae:
            torch.backends.cudnn.benchmark = True
        self.squeeze, self.squeeze_note = choose_squeeze(cfg, have_ao)
        import flash_head.src.pipeline.flash_head_pipeline as PM0  # noqa: PLC0415
        compile_was = PM0.COMPILE_MODEL
        compile_vae_was = PM0.COMPILE_VAE
        if self.squeeze != "off":
            PM0.COMPILE_MODEL = False        # compiled below, AFTER the squeeze (the VAE is compiled by the repo as shipped)
        if self.fast_vae:
            # Keep stock WanVAE eager so fallback on an unwarmed shape or runtime error never compiles mid-line.
            PM0.COMPILE_VAE = False
        try:
            p = get_pipeline(world_size=1, ckpt_dir=str(cfg["ckpt_dir"]), wav2vec_dir=str(cfg["wav2vec_dir"]),
                             model_type=str(cfg["model_type"]))
        finally:
            PM0.COMPILE_MODEL = compile_was
            PM0.COMPILE_VAE = compile_vae_was
        self.squeezed_layers = 0
        if self.squeeze in ("mxfp8", "nvfp4mid"):
            from torchao.quantization import quantize_  # noqa: PLC0415
            from torchao.prototype.mx_formats.inference_workflow import MXDynamicActivationMXWeightConfig  # noqa: PLC0415
            n = {"layers": 0}
            mid = self.squeeze == "nvfp4mid"

            if mid:                              # the middle blocks first, while they are still plain Linear layers
                from torchao.prototype.mx_formats.inference_workflow import (  # noqa: PLC0415
                    NVFP4DynamicActivationNVFP4WeightConfig)

                def _fmid(mod, fqn):
                    ok = (isinstance(mod, torch.nn.Linear) and squeeze_filter(fqn, mod.in_features, mod.out_features)
                          and squeeze_mid(fqn))
                    n["layers"] += int(ok)
                    return ok
                quantize_(p.model, NVFP4DynamicActivationNVFP4WeightConfig(use_dynamic_per_tensor_scale=True,
                                                                           use_triton_kernel=True), filter_fn=_fmid)

            def _flt(mod, fqn):
                ok = (isinstance(mod, torch.nn.Linear) and squeeze_filter(fqn, mod.in_features, mod.out_features)
                      and not (mid and squeeze_mid(fqn)))
                n["layers"] += int(ok)
                return ok
            quantize_(p.model, MXDynamicActivationMXWeightConfig(activation_dtype=torch.float8_e4m3fn,
                                                                 weight_dtype=torch.float8_e4m3fn), filter_fn=_flt)
            self.squeezed_layers = n["layers"]
            if compile_was:
                p.model = torch.compile(p.model)
        ip = get_infer_params()
        self.anchors = list(anchors or [])
        load_or_encode_anchors(p, cfg, ip, still_path, self.anchors, torch, get_base_data)
        if self.anchors:
            p.reset_person_name("base")          # the folder loads in name order: start on the base, not the first name
        self.rope_real = bool(cfg.get("rope_real"))
        if self.rope_real:
            self._rope_real(p, ip, torch)
        steps = int(cfg["steps"])
        if steps and steps != int(ip["sample_steps"]):
            import flash_head.src.pipeline.flash_head_pipeline as PM  # noqa: PLC0415
            ts = [torch.tensor([1000.0 * (1 - i / steps)], device=p.device) for i in range(steps)]
            ts.append(torch.tensor([0.0], device=p.device))
            if p.use_timestep_transform:
                ts = [PM.timestep_transform(x, shift=ip["sample_shift"], num_timesteps=p.num_timesteps) for x in ts]
            p.timesteps = ts
        g, passes = float(cfg["cfg"]), int(cfg["cfg_passes"])
        gpu_u8_flag = self.gpu_u8_bgr
        if g != 1.0:
            def _generate(audio_embedding, self=p):
                with torch.no_grad():
                    noise = torch.randn(self.config.out_dim, (self.frame_num - 1) // self.config.vae_stride[0] + 1,
                                        self.lat_h, self.lat_w, dtype=self.param_dtype, device=self.device,
                                        generator=self.generator)
                    mf = self.latent_motion_frames.shape[1]
                    for i in range(len(self.timesteps) - 1):
                        noise[:, :mf] = self.latent_motion_frames
                        fp = self.model(x=noise.unsqueeze(0), timestep=self.timesteps[i], context=audio_embedding,
                                        y=self.ref_img_latent.unsqueeze(0))[0]
                        if i < passes:
                            f0 = self.model(x=noise.unsqueeze(0), timestep=self.timesteps[i],
                                            context=torch.zeros_like(audio_embedding),
                                            y=self.ref_img_latent.unsqueeze(0))[0]
                            fp = f0 + g * (fp - f0)
                        t_i = (self.timesteps[i][:, None, None, None] / self.num_timesteps).to(self.param_dtype)
                        t_n = (self.timesteps[i + 1][:, None, None, None] / self.num_timesteps).to(self.param_dtype)
                        x_0 = noise - fp * t_i
                        noise = (1 - t_n) * x_0 + t_n * torch.randn(x_0.size(), dtype=x_0.dtype, device=self.device,
                                                                    generator=self.generator)
                    noise[:, :mf] = self.latent_motion_frames
                    videos = self.vae.decode(noise)
                if self.color_correction_strength > 0.0:
                    videos = match_and_blend_colors_torch(videos, self.original_color_reference,
                                                          self.color_correction_strength)
                self.latent_motion_frames = self.vae.encode(videos[:, :, -self.motion_frames_num:].to(self.device))
                return videos[0] if gpu_u8_flag else videos[0].to(torch.float32)
            p.generate = _generate
        self.p = p
        if self.fast_vae:
            self._install_fast_vae(p, ip, torch)
        self.decoder, self.k, self.decoder_note = choose_decoder(cfg)
        self._show: dict = {}
        if self.decoder == "small":
            try:
                self._small_decoder(cfg, p, torch, int(ip["motion_frames_num"]))
            except Exception as e:  # noqa: BLE001 - the small decoder is optional: the full one draws instead
                say("small_decoder_refused", why="the small decoder could not be loaded (%s: %s); the full decoder "
                    "draws instead" % (type(e).__name__, e))
                self.decoder, self.k = "full", 0
                self.decoder_note = "the full decoder: the small decoder could not be loaded"
                self._show = {}
        self.fps = float(ip["tgt_fps"])
        self.model_sr = int(ip["sample_rate"])
        self.frame_num, self.mfn = int(ip["frame_num"]), int(ip["motion_frames_num"])
        self.slice_len = self.frame_num - self.mfn
        self.cached = self.model_sr * int(ip["cached_audio_duration"])
        self.end_idx = int(ip["cached_audio_duration"]) * int(self.fps)
        self.start_idx = self.end_idx - self.frame_num
        self.dq = deque([0.0] * self.cached, maxlen=self.cached)
        self._audio_ring = _fast_vae_mod().AudioRingBuffer(self.cached) if self.gpu_u8_bgr else None

    def _install_fast_vae(self, p, ip: dict, torch) -> None:
        """Install compiled hybrid_4chunk FastWanDecoder + FastWanEncoder behind GuardedFastVAE."""
        try:
            fv = _fast_vae_mod()
            mfn = int(ip["motion_frames_num"])
            t_lat = (int(ip["frame_num"]) - 1) // int(p.config.vae_stride[0]) + 1
            stock_dec = p.vae.decode
            stock_enc = p.vae.encode
            fast_dec = fv.FastWanDecoder(
                p.vae, mode="hybrid_4chunk", native_spatial=True, skip_head_frames=mfn, channels_last_3d=True
            ).eval()
            fast_enc = fv.FastWanEncoder(p.vae, native_spatial=True, channels_last_3d=True).eval()
            fast_dec_c = torch.compile(fast_dec, fullgraph=True, mode="default")
            fast_enc_c = torch.compile(fast_enc, fullgraph=True, mode="default")
            guard = fv.GuardedFastVAE(
                fast_dec_fn=fast_dec_c, stock_dec_fn=stock_dec,
                fast_enc_fn=fast_enc_c, stock_enc_fn=stock_enc,
                expected_decode_t=t_lat, expected_encode_t=mfn,
                on_fallback=lambda **kw: say("fast_vae_fallback", **kw),
            )
            p.vae.decode = guard.decode
            p.vae.encode = guard.encode
            self._fast_vae_guard = guard
        except Exception as e:  # noqa: BLE001 - Ruling 5: fall back cleanly to stock if setup fails
            say("fast_vae_fallback", op="init", shape=[], why="%s: %s" % (type(e).__name__, str(e)[:160]))
            self.fast_vae = False
            self._fast_vae_guard = None

    def freeze_fast_vae(self) -> dict:
        """Freeze warmed shapes before live lines start: any unwarmed shape routes to eager stock (zero live compile)."""
        guard = getattr(self, "_fast_vae_guard", None)
        if guard is None:
            return {"enabled": False, "warm_dec": [], "warm_enc": []}
        guard.freeze()
        return {
            "enabled": True,
            "warm_dec": [list(s) for s in sorted(guard.warm_dec_shapes)],
            "warm_enc": [list(s) for s in sorted(guard.warm_enc_shapes)],
        }

    def _rope_real(self, p, ip, torch) -> None:
        """The position step in plain float32 sine / cosine (run_quant.py --rope_real): the repo's complex float64 maths,
        the same numbers, in a form the compiler can make code for. The table is built once for this size."""
        import flash_head.src.modules.flash_head_model as FM  # noqa: PLC0415
        f = (int(ip["frame_num"]) - 1) // p.config.vae_stride[0] + 1
        h, w = p.lat_h // p.config.patch_size[1], p.lat_w // p.config.patch_size[2]
        fq = p.model.freqs.to(p.device)
        c = fq.shape[1]
        fr = fq.split([c - 2 * (c // 3), c // 3, c // 3], dim=1)
        fi = torch.cat([fr[0][:f].view(f, 1, 1, -1).expand(f, h, w, -1), fr[1][:h].view(1, h, 1, -1).expand(f, h, w, -1),
                        fr[2][:w].view(1, 1, w, -1).expand(f, h, w, -1)], dim=-1).reshape(f * h * w, 1, -1)
        cos, sin = fi.real.float().contiguous(), fi.imag.float().contiguous()

        def _rope(x, freqs, grid_sizes, use_usp=False, sp_size=1, sp_rank=0):
            b, s, n = x.size(0), x.size(1), x.size(2)
            xf = x.float().reshape(b, s, n, -1, 2)
            xr, xi = xf[..., 0], xf[..., 1]
            return torch.stack([xr * cos - xi * sin, xr * sin + xi * cos], dim=-1).flatten(3).to(x.dtype)
        FM.rope_apply = _rope

    def _small_decoder(self, cfg: dict, p, torch, mfn_const: int) -> None:
        """The reference's _tiny_decode / _mixed (soulx-trial-20261123/scripts/run_flashhead_cues.py, --tiny_decoder with
        --tiny_feedback_full K): latents C T H W as the model leaves them; TAEHV takes N T C H W float16 and gives 0..1 with
        4T-3 pictures; the repo's decode gives 1 C T H W in -1..1."""
        path = os.path.abspath(str(cfg["tiny_decoder"]))
        if os.path.dirname(path) not in sys.path:
            sys.path.insert(0, os.path.dirname(path))
        from taehv import TAEHV  # noqa: PLC0415  (MIT; loads its weights with weights_only=True)
        tiny = TAEHV(path).to(p.device, dtype=torch.float16).eval()

        def _tiny_decode(z):                    # z: C T H W in the model's own latent space -> 1 C T H W in -1..1
            with torch.no_grad():
                x = tiny.decode_video(z.permute(1, 0, 2, 3)[None].to(torch.float16), parallel=True, show_progress_bar=False)
            return (x.float() * 2 - 1).permute(0, 2, 1, 3, 4).to(z.dtype)

        full_decode = p.vae.decode
        if self.k > 0:
            show = self._show

            def _mixed(z, K=self.k):
                shown = _tiny_decode(z)
                show["tiny"] = shown
                tail = full_decode(z[:, -K:])        # 1 C 4K-3 H W from the full decoder
                return mix_lead_in(shown, tail, mfn_const)   # its last pictures (the lead-in) are the full decoder's
            p.vae.decode = _mixed
            self._decoders = {"full": full_decode, "small": _mixed}   # (11-25, dd's test) a switch within a line: use()
        else:
            p.vae.decode = _tiny_decode          # the speckling setting: the small decoder's own lead-in

    # ---- (b29 12-15) THE SIZE RUNGS: one warm view per size over the same weights --------------------------------------------------------
    _VIEW_KEYS = ("target_h", "target_w", "lat_h", "lat_w", "cond_image_dict", "cond_image_tensor_dict", "ref_img_latent_dict")

    def _capture_view(self) -> dict:
        import flash_head.src.modules.flash_head_model as FM  # noqa: PLC0415
        v = {k: getattr(self.p, k) for k in self._VIEW_KEYS}
        v["rope"] = FM.rope_apply
        return v

    def add_views(self, cfg: dict, box: dict, sizes: list) -> list:
        """Encode the start stills of every size under the top (own anchor folder and latents cache per size: work_dir/rung-<size>) and keep the
        drawer's per-size state beside the top's: the picture grid, the position tables, every anchor's reference latents. The model weights are the
        same object: nothing is loaded twice. Returns the sizes held. The shapes differ per size, so every size compiles once (warm_views)."""
        p, torch = self.p, self.torch
        import flash_head.inference as FI  # noqa: PLC0415
        import flash_head.src.modules.flash_head_model as FM  # noqa: PLC0415
        try:
            import torch._dynamo as _D  # noqa: PLC0415
            _D.config.automatic_dynamic_shapes = False           # a size is a static shape: its own graph, never a symbolic one
            _D.config.cache_size_limit = max(int(_D.config.cache_size_limit), 32)
        except Exception:  # noqa: BLE001
            pass
        self.top_size = int(cfg["size"])
        self.views = {self.top_size: self._capture_view()}
        self.cur_size = self.top_size
        top_rope = FM.rope_apply
        for r in [int(x) for x in sizes if int(x) != self.top_size]:
            try:
                cfg_r = dict(cfg, size=r, work_dir=str(Path(str(cfg.get("work_dir") or "")) / ("rung-%d" % r)))
                still_r, anchors_r = prepare_anchors(cfg_r, box)
                FI.infer_params["height"] = FI.infer_params["width"] = r
                ip_r = FI.get_infer_params()
                load_or_encode_anchors(p, cfg_r, ip_r, still_r, list(anchors_r or []), torch, FI.get_base_data)
                if self.anchors:
                    p.reset_person_name("base")
                if self.rope_real:
                    self._rope_real(p, ip_r, torch)
                self.views[r] = self._capture_view()
            except Exception as e:  # noqa: BLE001 - a size that cannot be built is not a rung
                say("size_view_dropped", size=r, why="build: %s: %s" % (type(e).__name__, str(e)[:160]))
            finally:
                FI.infer_params["height"] = FI.infer_params["width"] = self.top_size
                FM.rope_apply = top_rope
                self._apply_view(self.views[self.top_size])           # back to the top (its own start) before the next size is encoded
        FI.infer_params["height"] = FI.infer_params["width"] = self.top_size
        FM.rope_apply = top_rope
        say("size_views", held=sorted(self.views), top=self.top_size)
        return sorted(self.views)

    def _apply_view(self, v: dict) -> None:
        """Swap EVERY size-shaped thing to this view's, and put the carried state (the motion latents, the reference latent, the colour reference) back
        at this view's own start: they are built from the view's dicts by reset_person_name. Size-free and left alone: the generator, the timesteps, the
        sound window (dq), the decoders (full / small / mixed: convolutions) and the model weights."""
        import flash_head.src.modules.flash_head_model as FM  # noqa: PLC0415
        for k in self._VIEW_KEYS:
            setattr(self.p, k, v[k])
        FM.rope_apply = v["rope"]
        name = getattr(self.p, "person_name", None) if self.anchors else None
        if self.anchors:
            self.p.reset_person_name(name if name in self.anchors else "base")
        else:
            self.p.reset_person_name(None)

    def use_size(self, size: int) -> bool:
        """The view for this piece. Idempotent. Only at a piece's start (the Hub's job carries it): the carried motion is size-shaped, so the caller
        always resets next. False = no such view (the piece is drawn on the current one)."""
        views = getattr(self, "views", None)
        if not views or int(size) not in views:
            return False
        if int(size) != self.cur_size:
            self._apply_view(views[int(size)])
            self.cur_size = int(size)
        return True

    def drop_view(self, size: int, why: str) -> None:
        """A view that cannot be built or warmed leaves the ladder (a row in the log); the top always stays, and the drawer goes back to it."""
        size = int(size)
        if size == getattr(self, "top_size", None):
            return
        (getattr(self, "views", {}) or {}).pop(size, None)
        say("size_view_dropped", size=size, why=str(why)[:200])
        try:
            self.cur_size = None
            self.use_size(self.top_size)
        except Exception as e:  # noqa: BLE001
            say("size_view_top_restore_failed", why=str(e)[:200])

    def warm_views(self, cfg: dict) -> float:
        """Compile every held size (both decoders) at start, so a rung is never first drawn in a line. Seconds spent. A size that fails to warm is dropped
        from the ladder (size_view_dropped) and the service goes on with the rest; the top always stays."""
        t = time.perf_counter()
        start_dec = self.decoder
        for r in sorted(getattr(self, "views", {}), reverse=True):
            if r == self.top_size:
                continue
            try:
                self.cur_size = None                       # force a clean swap + the view's own start
                self.use_size(r)
                for route in (("small", "full") if getattr(self, "_decoders", None) else ("full",)):
                    self.use(route)
                    self.warm()
                self.use(start_dec)
            except Exception as e:  # noqa: BLE001 - a bad rung never takes the drawn head down
                try:
                    self.use(start_dec)
                except Exception:  # noqa: BLE001
                    pass
                self.drop_view(r, "%s: %s" % (type(e).__name__, e))
        self.cur_size = None
        self.use_size(self.top_size)
        self.reset()
        return time.perf_counter() - t

    def use(self, route: str) -> bool:
        """(dd 11-25, a test only: nothing calls it in the service) switch the decoder for the chunks that follow, without a
        reset: 'full' or 'small' (the light route). Only on a drawer loaded on the light route (both decoders in hand)."""
        dec = getattr(self, "_decoders", None)
        if not dec or route not in dec:
            return False
        self.p.vae.decode = dec[route]
        self.decoder = route
        self._show.pop("tiny", None)
        return True

    def _draw_window(self):
        ring = getattr(self, "_audio_ring", None)
        audio_arr = ring.array() if ring is not None else np.array(self.dq)
        emb = self._emb(self.p, audio_arr, self.start_idx, self.end_idx)
        if getattr(self, "gpu_u8_bgr", False):
            fv = _fast_vae_mod()
            sample = self.p.generate(emb.to(self.p.device))
            if self.decoder == "small" and self.k > 0 and self._show.get("tiny") is not None:
                sample = self._show["tiny"][0]
            return fv.export_u8_bgr(sample, self.slice_len)
        video = self._run(self.p, emb)
        if self.decoder == "small" and self.k > 0 and self._show.get("tiny") is not None:
            # the pictures KEPT and served are the small decoder's (the composite only fed the next chunk)
            t = self.torch
            video = (((self._show["tiny"][0].to(t.float32) + 1) / 2).permute(1, 2, 3, 0).clip(0, 1) * 255).contiguous()
        if video.shape[0] <= self.slice_len:
            return video
        return video[self.mfn:]

    def warm(self) -> float:
        """The compile and the first slow chunks happen here, not in her first line."""
        t = time.perf_counter()
        hit0, miss0 = _aot_cache_counts()
        self._draw_window()
        hit1, miss1 = _aot_cache_counts()
        # When persistent AOTAutograd cache hit with zero new misses, 1 warm chunk suffices instead of 3.
        extra = 0 if (cold_cache_compile_on() and hit1 > hit0 and miss1 == miss0) else 2
        for _ in range(extra):
            self._draw_window()
        self.librosa.resample(np.zeros(26880, np.float32), orig_sr=24000, target_sr=self.model_sr)
        self.reset()
        return time.perf_counter() - t

    def reset(self, anchor: str | None = None) -> None:
        """A new line: back to the still (its named anchor when one is picked, else the base), a quiet sound window."""
        if self.anchors:
            self.p.reset_person_name(anchor if anchor in self.anchors else "base")
        else:
            self.p.reset_person_name(None)
        self.dq = self.deque([0.0] * self.cached, maxlen=self.cached)
        ring = getattr(self, "_audio_ring", None)
        if ring is not None:
            ring.reset()
        self.torch.cuda.reset_peak_memory_stats(0)            # the card peak is reported per line

    def snapshot(self) -> dict:
        """(S4) everything one chunk hands the next: the reference and its colour, the carried motion latents, the noise
        generator, the sound window and the decoder in use (the small decoder keeps nothing between chunks)."""
        p = self.p
        gen = getattr(p, "generator", None)
        ring = getattr(self, "_audio_ring", None)
        return {"person": getattr(p, "person_name", None), "ocr": p.original_color_reference, "ril": p.ref_img_latent,
                "lmf": p.latent_motion_frames.clone(), "gen": gen.get_state() if gen is not None else None,
                "dq": ring.snapshot() if ring is not None else self.deque(self.dq, maxlen=self.cached),
                "decode": p.vae.decode, "decoder": self.decoder}

    def restore(self, st: dict) -> None:
        p = self.p
        if st.get("person") is not None:
            p.person_name = st["person"]
        p.original_color_reference, p.ref_img_latent = st["ocr"], st["ril"]
        p.latent_motion_frames = st["lmf"].clone()
        if st.get("gen") is not None and getattr(p, "generator", None) is not None:
            p.generator.set_state(st["gen"])
        ring = getattr(self, "_audio_ring", None)
        if ring is not None:
            ring.restore(st["dq"])
        else:
            self.dq = self.deque(st["dq"], maxlen=self.cached)
        p.vae.decode, self.decoder = st["decode"], st["decoder"]
        self._show.pop("tiny", None)

    def warm_state(self) -> dict:
        """(warm start) what a quiet lead hands the first shown chunk: the carried motion latents and the noise generator (the
        sound window after a quiet lead is silence, as after a reset; the reference is the still's own)."""
        p = self.p
        gen = getattr(p, "generator", None)
        return {"lmf": p.latent_motion_frames.detach().clone(), "gen": gen.get_state() if gen is not None else None}

    def warm_restore(self, st: dict) -> None:
        p = self.p
        p.latent_motion_frames = st["lmf"].to(p.latent_motion_frames.device, p.latent_motion_frames.dtype).clone()
        if st.get("gen") is not None and getattr(p, "generator", None) is not None:
            p.generator.set_state(st["gen"])

    def save_warm(self, path, st: dict) -> None:
        tmp = str(path) + ".tmp"
        self.torch.save({"lmf": st["lmf"].detach().cpu(), "gen": st.get("gen")}, tmp)
        os.replace(tmp, str(path))

    def load_warm(self, path) -> dict:
        d = self.torch.load(str(path), map_location="cpu", weights_only=True)
        return {"lmf": d["lmf"].to(self.p.device), "gen": d.get("gen")}

    def cue(self, anchor: str) -> bool:
        """(B2) The reference becomes this anchor of the set; the motion is kept (the anchor cue: her face settles onto it
        over a second or so, no reset)."""
        p = self.p
        if anchor not in getattr(p, "ref_img_latent_dict", {}):
            return False
        p.ref_img_latent = p.ref_img_latent_dict[anchor]
        p.original_color_reference = p.cond_image_tensor_dict[anchor]
        return True

    def card_peak(self) -> dict:
        """torch's own peak since the line began, beside its hard limit (the CUDA context is not in either)."""
        c = self.torch.cuda
        return {"peak_reserved_gib": round(c.max_memory_reserved(0) / GiB, 2),
                "peak_allocated_gib": round(c.max_memory_allocated(0) / GiB, 2), "limit_gib": self.limit_gib}

    def after_oom(self) -> None:
        """After the limit was hit: hand torch's cached blocks back so the next line starts with the room it had."""
        self.torch.cuda.empty_cache()

    def draw(self, samples: np.ndarray, sr: int) -> list:
        n = self.slice_len * self.model_sr // int(self.fps)
        seg = self.librosa.resample(np.asarray(samples, np.float32), orig_sr=int(sr), target_sr=self.model_sr)[:n]
        if seg.size < n:
            seg = np.concatenate([seg, np.zeros(n - seg.size, np.float32)])
        ring = getattr(self, "_audio_ring", None)
        if ring is not None:
            ring.extend(seg)
        else:
            self.dq.extend(seg.tolist())
        video = self._draw_window()
        if getattr(self, "gpu_u8_bgr", False):
            arr = video.cpu().numpy()
            return _BgrList(arr[i] for i in range(arr.shape[0]))
        return [f for f in video.cpu().numpy().astype(np.uint8)]


# ---- start --------------------------------------------------------------------------------------------------------------

ANCHOR_RE = r"^[a-z][a-z0-9_-]{0,31}$"


def cold_cache_on(env: dict | None = None) -> bool:
    """(b28 cold-start cache) Persistent Inductor/AOTAutograd cache + anchor-latent disk cache. Default ON; 0 kills."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_FLASHHEAD_COLD_CACHE", "1")).strip().lower() not in ("0", "false", "no", "off")


def _switch_on(env: dict | None, name: str) -> bool:
    e = os.environ if env is None else env
    return str(e.get(name, "1")).strip().lower() not in ("0", "false", "no", "off")


def cold_cache_latents_on(env: dict | None = None) -> bool:
    """(b28) The kept anchor latents (exact: pictures equal to switch-off). HOUSE_FLASHHEAD_COLD_CACHE_LATENTS, default 1;
    HOUSE_FLASHHEAD_COLD_CACHE=0 turns both halves off."""
    return cold_cache_on(env) and _switch_on(env, "HOUSE_FLASHHEAD_COLD_CACHE_LATENTS")


def cold_cache_compile_on(env: dict | None = None) -> bool:
    """(b28) The kept compile cache (saves about 150 s, but the pictures differ slightly from switch-off: measured
    12-10, the owner's eye decides the default). HOUSE_FLASHHEAD_COLD_CACHE_COMPILE, default 1 for now."""
    return cold_cache_on(env) and _switch_on(env, "HOUSE_FLASHHEAD_COLD_CACHE_COMPILE")


def _pkg_version(name: str) -> str:
    """A package's version WITHOUT importing it (the cache folder is chosen before torch is imported)."""
    try:
        from importlib import metadata  # noqa: PLC0415
        return metadata.version(name)
    except Exception:  # noqa: BLE001
        return "none"


def _safe_part(v: str) -> str:
    import re  # noqa: PLC0415
    return re.sub(r"[^A-Za-z0-9.+_-]", "_", str(v))[:40]


def compile_cache_dir(cfg: dict) -> Path:
    """Persistent Inductor/Triton cache beside service.json (survives /tmp wipe on reboot). The folder name carries the
    torch and torchao versions: a different pair starts a fresh folder (a cache built by other code is never reused)."""
    base = Path(str(cfg.get("config_file") or "")).parent
    if not str(cfg.get("config_file") or "") or not base.is_dir():
        base = Path(str(cfg.get("work_dir") or "") or (Path.home() / ".cache" / "flashhead-service"))
    return base / ("inductor-cache-torch%s-ao%s" % (_safe_part(_pkg_version("torch")), _safe_part(_pkg_version("torchao"))))


# Bound on the kept compile caches: only the folder of the CURRENT torch + torchao pair is kept (older
# inductor-cache* siblings are removed at start), and that folder is trimmed to this size, oldest files first.
COMPILE_CACHE_MAX_BYTES = 3 * 1024 ** 3


def prune_compile_cache(cdir: Path, max_bytes: int = COMPILE_CACHE_MAX_BYTES) -> dict:
    """Keep the newest set: remove sibling inductor-cache* folders of other versions, then trim this one to max_bytes."""
    import shutil  # noqa: PLC0415
    removed_dirs, removed_files = 0, 0
    try:
        for sib in cdir.parent.glob("inductor-cache*"):
            if sib.is_dir() and sib.resolve() != cdir.resolve():
                shutil.rmtree(sib, ignore_errors=True)
                removed_dirs += 1
        files = [(f.stat().st_mtime, f.stat().st_size, f) for f in cdir.rglob("*") if f.is_file()]
        total = sum(sz for _m, sz, _f in files)
        for _m, sz, f in sorted(files, key=lambda x: x[0]):
            if total <= max_bytes:
                break
            try:
                f.unlink()
                total -= sz
                removed_files += 1
            except OSError:
                pass
    except OSError:
        pass
    return {"removed_dirs": removed_dirs, "removed_files": removed_files}


def prepare_compile_cache(cfg: dict, env: dict | None = None) -> dict:
    """Set persistent TorchInductor + AOTAutograd cache env vars BEFORE importing torch."""
    e = os.environ if env is None else env
    if not cold_cache_compile_on(e):
        return {"enabled": False}
    cdir = compile_cache_dir(cfg)
    cdir.mkdir(parents=True, exist_ok=True)
    prune_compile_cache(cdir)
    e.setdefault("TORCHINDUCTOR_CACHE_DIR", str(cdir))
    e.setdefault("TORCHINDUCTOR_FX_GRAPH_CACHE", "1")
    e.setdefault("TORCHINDUCTOR_AUTOGRAD_CACHE", "1")
    return {"enabled": True, "dir": str(e["TORCHINDUCTOR_CACHE_DIR"])}


def _mx_tensor_stable_hash(self) -> str:
    """Deterministic cache hash for torchao MXTensor subclasses so AOTAutogradCache hits across restarts."""
    import hashlib  # noqa: PLC0415
    parts = [type(self).__qualname__, str(tuple(self.shape)), str(tuple(self.stride())), str(self.dtype)]
    for attr in ("_data", "_scale", "qdata", "scale", "elem_dtype", "block_size", "orig_dtype",
                 "kernel_preference", "is_swizzled_scales"):
        val = getattr(self, attr, None)
        if val is None:
            continue
        if hasattr(val, "shape") and hasattr(val, "stride") and hasattr(val, "dtype"):
            dev = getattr(getattr(val, "device", None), "type", "")
            parts.append("%s:%s:%s:%s:%s" % (attr, tuple(val.shape), tuple(val.stride()), val.dtype, dev))
        else:
            parts.append("%s:%s" % (attr, val))
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def enable_compile_cache_runtime(torch_mod) -> dict:
    """Enable bundled AOTAutograd cache + register MXTensor._stable_hash_for_caching when available."""
    out = {"fx_graph_cache": False, "bundled_autograd_cache": False, "mx_hash": False}
    try:
        import torch._inductor.config as ic  # noqa: PLC0415
        ic.fx_graph_cache = True
        out["fx_graph_cache"] = True
    except Exception:  # noqa: BLE001
        pass
    try:
        import torch._functorch.config as fc  # noqa: PLC0415
        fc.enable_autograd_cache = True
        fc.bundled_autograd_cache = True
        out["bundled_autograd_cache"] = True
    except Exception:  # noqa: BLE001
        pass
    try:
        from torchao.prototype.mx_formats.mx_tensor import MXTensor  # noqa: PLC0415
        if not hasattr(MXTensor, "_stable_hash_for_caching"):
            MXTensor._stable_hash_for_caching = _mx_tensor_stable_hash
        out["mx_hash"] = True
    except Exception:  # noqa: BLE001
        pass
    say("compile_cache", dir=os.environ.get("TORCHINDUCTOR_CACHE_DIR", ""), **out)
    return out


def _aot_cache_counts() -> tuple[int, int]:
    try:
        from torch._dynamo.utils import counters  # noqa: PLC0415
        aot = counters["aot_autograd"]
        return int(aot.get("autograd_cache_hit", 0)), int(aot.get("autograd_cache_miss", 0))
    except Exception:  # noqa: BLE001
        return 0, 0


def _anchors_meta(cfg: dict, box: dict, pairs: list) -> dict:
    items = []
    for name, path in pairs:
        st = os.stat(path)
        items.append([name, str(path), int(st.st_mtime_ns), int(st.st_size)])
    return {"size": int(cfg["size"]), "head_box": list(box["head_box"]),
            "frame_wh": list(box.get("frame_wh") or []), "items": items}


def prepare_anchors(cfg: dict, box: dict) -> tuple[str, list]:
    """(the path FlashHead loads, [anchor names]). No anchors named = today: the one still's path and []. With anchors,
    a folder of the box cuts: base.png (the library's still) and <name>.png for each; FlashHead encodes them all once at
    start and a line picks one by name, with no encode per line."""
    if not box.get("anchors") and not box.get("pose_sets"):
        return prepare_still(cfg, box), []
    import re  # noqa: PLC0415
    import cv2  # noqa: PLC0415
    work_dir = Path(str(cfg.get("work_dir") or "") or (Path.home() / ".cache" / "flashhead-service"))
    folder = work_dir / "anchors"
    folder.mkdir(parents=True, exist_ok=True)
    pairs = [("base", box["still"])] + sorted((box.get("anchors") or {}).items())
    pose_box = {}                                  # (pose set) the anchor's own square; every other anchor is cut at the library's
    for rec in (box.get("pose_sets") or {}).values():
        pairs.append((rec["anchor"], rec["still"]))
        pose_box[rec["anchor"]] = (rec["head_box"], rec.get("frame_wh") or box.get("frame_wh"))
    for name, _path in pairs:
        if not re.match(ANCHOR_RE, name):
            raise RuntimeError("an anchor's name must be plain lower-case letters and digits: %r" % name)
    meta_p = folder / "anchors-meta.json"
    want_names = [n for n, _ in pairs]
    if cold_cache_latents_on():
        try:
            meta = _anchors_meta(cfg, box, pairs)
            if pose_box:
                meta["pose_boxes"] = {k: [list(v[0]), list(v[1] or [])] for k, v in sorted(pose_box.items())}
            if meta_p.is_file() and json.loads(meta_p.read_text(encoding="utf-8")) == meta:
                existing = sorted(p.name for p in folder.glob("*.png"))
                if existing == sorted(n + ".png" for n in want_names):
                    return str(folder), want_names
        except (OSError, ValueError):
            pass
    for old in folder.glob("*.png"):
        old.unlink()
    names = []
    for name, path in pairs:
        img = cv2.imread(path)
        if img is None:
            raise RuntimeError("the anchor %s cannot be read: %s" % (name, path))
        _hb, _wh = pose_box.get(name, (box["head_box"], box.get("frame_wh")))
        if _wh and [img.shape[1], img.shape[0]] != list(_wh):
            raise RuntimeError("the anchor %s is %dx%d but flashhead.json gives its box on a %dx%d picture"
                               % (name, img.shape[1], img.shape[0], _wh[0], _wh[1]))
        cv2.imwrite(str(folder / (name + ".png")), cut_still(img, _hb, int(cfg["size"])))
        names.append(name)
    if cold_cache_latents_on():
        try:
            tmp = meta_p.with_suffix(".tmp")
            _m = _anchors_meta(cfg, box, pairs)
            if pose_box:
                _m["pose_boxes"] = {k: [list(v[0]), list(v[1] or [])] for k, v in sorted(pose_box.items())}
            tmp.write_text(json.dumps(_m, sort_keys=True), encoding="utf-8")
            os.replace(tmp, meta_p)
        except OSError:
            pass
    return str(folder), names


def anchor_latents_path(cfg: dict) -> Path:
    return warm_folder(cfg) / "anchor-latents.pt"


USE_FACE_CROP = False        # the one value the service passes to FlashHead's get_base_data (it is in the latents key)


def vae_fingerprint(ckpt_dir: str) -> list:
    """[name, size, mtime_ns] of every VAE weight file under the checkpoint folder (two levels): a swapped VAE changes the
    key, so kept latents made by another VAE are never loaded."""
    out = []
    try:
        root = Path(str(ckpt_dir))
        for f in sorted(list(root.glob("*")) + list(root.glob("*/*"))):
            if f.is_file() and "vae" in f.name.lower():
                st = f.stat()
                out.append([str(f.relative_to(root)), int(st.st_size), int(st.st_mtime_ns)])
    except OSError:
        pass
    return out


def anchor_latents_meta_path(cfg: dict) -> Path:
    return warm_folder(cfg) / "anchor-latents.json"


def anchor_latents_key(cfg: dict, ip: dict, still: str, anchors: list, torch_version: str = "") -> str:
    import hashlib  # noqa: PLC0415
    d = {
        "ckpt_dir": str(cfg.get("ckpt_dir") or ""),
        "model_type": str(cfg.get("model_type") or ""),
        "size": int(cfg.get("size") or 0),
        "frame_num": int(ip.get("frame_num") or 0),
        "motion_frames_num": int(ip.get("motion_frames_num") or 0),
        "color_correction_strength": float(ip.get("color_correction_strength") or 0.0),
        "torch": str(torch_version),
        "torchao": _pkg_version("torchao"),
        "vae": vae_fingerprint(str(cfg.get("ckpt_dir") or "")),
        "use_face_crop": bool(USE_FACE_CROP),
        "stills": warm_still_shas(still, anchors),
    }
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode("utf-8")).hexdigest()


def load_or_encode_anchors(p, cfg: dict, ip: dict, still_path: str, anchors: list, torch_mod, get_base_data_fn) -> bool:
    """Load pre-encoded VAE anchor latents from disk when valid (skipping ~131 VAE encodes on boot).
    Returns True on cache hit, False when encoded fresh."""
    if not cold_cache_latents_on():
        get_base_data_fn(p, cond_image_path_or_dir=still_path, base_seed=int(cfg["seed"]), use_face_crop=USE_FACE_CROP)
        return False
    t0 = time.perf_counter()
    cache_p = anchor_latents_path(cfg)
    key = anchor_latents_key(cfg, ip, still_path, anchors, getattr(torch_mod, "__version__", ""))
    if cache_p.is_file():
        try:
            # The kept file holds PLAIN TENSORS only and is read with weights_only=True (a swapped file cannot run code);
            # the key and the names live in a json side file.
            side = json.loads(anchor_latents_meta_path(cfg).read_text(encoding="utf-8"))
            blob = torch_mod.load(str(cache_p), map_location="cpu", weights_only=True)
            if (isinstance(blob, dict) and side.get("key") == key and side.get("names")
                    and all(("cond/" + n) in blob and ("ref/" + n) in blob for n in side["names"])):
                names = [str(n) for n in side["names"]]
                p.frame_num = int(ip["frame_num"])
                p.motion_frames_num = int(ip["motion_frames_num"])
                p.color_correction_strength = float(ip["color_correction_strength"])
                p.target_h, p.target_w = int(ip["height"]), int(ip["width"])
                p.lat_h = p.target_h // p.config.vae_stride[1]
                p.lat_w = p.target_w // p.config.vae_stride[2]
                p.generator = torch_mod.Generator(device=p.device).manual_seed(int(cfg["seed"]))
                s_steps = int(ip["sample_steps"])
                if s_steps == 2:
                    ts_vals = [1000.0, 500.0, 0.0]
                elif s_steps == 4:
                    ts_vals = [1000.0, 750.0, 500.0, 250.0, 0.0]
                else:
                    ts_vals = list(np.linspace(p.num_timesteps, 1, s_steps, dtype=np.float32)) + [0.0]
                ts = [torch_mod.tensor([t], device=p.device) for t in ts_vals]
                if getattr(p, "use_timestep_transform", False):
                    import flash_head.src.pipeline.flash_head_pipeline as PM  # noqa: PLC0415
                    ts = [PM.timestep_transform(x, shift=ip["sample_shift"], num_timesteps=p.num_timesteps) for x in ts]
                p.timesteps = ts
                p.cond_image_dict = {n: None for n in names}
                p.cond_image_tensor_dict = {
                    n: blob["cond/" + n].to(p.device) for n in names      # the dtype it was computed in, no cast
                }
                p.ref_img_latent_dict = {
                    n: blob["ref/" + n].to(p.device) for n in names
                }
                p.reset_person_name(names[0])
                say("anchor_latents_cache", hit=True, count=len(names), seconds=round(time.perf_counter() - t0, 3))
                return True
        except Exception as e:  # noqa: BLE001
            say("anchor_latents_cache", hit=False, why="cache read fallback: %s" % str(e)[:120])
    get_base_data_fn(p, cond_image_path_or_dir=still_path, base_seed=int(cfg["seed"]), use_face_crop=USE_FACE_CROP)
    try:
        cache_p.parent.mkdir(parents=True, exist_ok=True)
        names = list(getattr(p, "ref_img_latent_dict", {}).keys())
        if names:
            tmp = str(cache_p) + ".tmp"
            tensors = {}
            for n in names:
                tensors["cond/" + n] = p.cond_image_tensor_dict[n].detach().cpu()
                tensors["ref/" + n] = p.ref_img_latent_dict[n].detach().cpu()
            torch_mod.save(tensors, tmp)
            side_p = anchor_latents_meta_path(cfg)
            side_tmp = str(side_p) + ".tmp"
            Path(side_tmp).write_text(json.dumps({"key": key, "names": names}), encoding="utf-8")
            os.replace(tmp, str(cache_p))
            os.replace(side_tmp, str(side_p))
            say("anchor_latents_cache", hit=False, saved=len(names), seconds=round(time.perf_counter() - t0, 3))
    except Exception as e:  # noqa: BLE001
        say("anchor_latents_cache", hit=False, save_error=str(e)[:120])
    return False


def prepare_still(cfg: dict, box: dict) -> str:
    """Cut the head area from the library's still and write it where FlashHead can read it; returns its path."""
    import cv2  # noqa: PLC0415
    img = cv2.imread(box["still"])
    if img is None:
        raise RuntimeError("the library's still cannot be read: %s" % box["still"])
    if box.get("frame_wh") and [img.shape[1], img.shape[0]] != list(box["frame_wh"]):
        raise RuntimeError("the still is %dx%d but flashhead.json gives its box on a %dx%d picture"
                           % (img.shape[1], img.shape[0], box["frame_wh"][0], box["frame_wh"][1]))
    cut = cut_still(img, box["head_box"], int(cfg["size"]))
    work_dir = Path(str(cfg.get("work_dir") or "") or (Path.home() / ".cache" / "flashhead-service"))
    work_dir.mkdir(parents=True, exist_ok=True)
    out = work_dir / "still-head.png"
    cv2.imwrite(str(out), cut)
    return str(out)


# ---- (warm start) the stored quiet leads on disk ----------------------------------------------------------------------

WARM_SETTINGS = ("size", "steps", "cfg", "cfg_passes", "seed", "model_type", "ckpt_dir", "squeeze", "rope_real", "tiny_decoder",
                 "tiny_lead_in_full", "quiet_lead_chunks", "decoder_start")


def warm_folder(cfg: dict) -> Path:
    """<home>/flashhead/warm-starts/<library>: beside the service's own config (service.json), else its work folder."""
    base = Path(str(cfg.get("config_file") or "")).parent
    if not str(cfg.get("config_file") or "") or not base.is_dir():
        base = Path(str(cfg.get("work_dir") or "") or (Path.home() / ".cache" / "flashhead-service"))
    return base / "warm-starts" / (Path(str(cfg.get("library") or "library")).name or "library")


def _sha(path) -> str:
    import hashlib  # noqa: PLC0415
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def warm_fingerprint(cfg: dict, torch_version: str = "") -> str:
    """The model and the settings a stored lead was drawn with: any change and every lead is drawn again."""
    import hashlib  # noqa: PLC0415
    d = {k: cfg.get(k) for k in WARM_SETTINGS}
    d["torch"] = torch_version
    return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()


def warm_still_shas(still: str, anchors: list) -> dict:
    """name -> the sha of the cut still FlashHead loads for it (the anchors folder) or of the one still."""
    p = Path(still)
    if p.is_dir():
        return {n: _sha(p / (n + ".png")) for n in (anchors or [])}
    return {"": _sha(p)}


def warm_attach(hub, drawer, cfg: dict, still: str, anchors: list) -> int:
    """Load the stored leads whose still, model and settings are unchanged; set the saver for new ones. Returns how many."""
    folder = warm_folder(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    fp = warm_fingerprint(cfg, getattr(getattr(drawer, "torch", None), "__version__", ""))
    shas = warm_still_shas(still, anchors)
    man_p = folder / "manifest.json"
    try:
        man = json.loads(man_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        man = {}
    if man.get("fingerprint") != fp:
        man = {"fingerprint": fp, "entries": {}}              # another model or setting: every lead is drawn again
    got = 0
    for key, e in list((man.get("entries") or {}).items()):
        name, route = key.rsplit("|", 1)
        if e.get("still_sha") != shas.get(name) or not (folder / e.get("file", "")).is_file():
            man["entries"].pop(key, None)                     # its still changed: drawn again when idle
            continue
        try:
            hub.warm[(name, route)] = drawer.load_warm(folder / e["file"])
            got += 1
        except Exception:  # noqa: BLE001
            man["entries"].pop(key, None)
    man_p.write_text(json.dumps(man, indent=1), encoding="utf-8")
    lock = threading.Lock()

    def save(name, route, state):
        f = "%s-%s.pt" % (name or "base", route)
        drawer.save_warm(folder / f, state)
        with lock:
            man["entries"]["%s|%s" % (name, route)] = {"file": f, "still_sha": shas.get(name, ""), "made_at": round(time.time(), 3)}
            tmp = man_p.with_suffix(".tmp")
            tmp.write_text(json.dumps(man, indent=1), encoding="utf-8")
            os.replace(tmp, man_p)
    hub.warm_saver = save
    say("warm_starts", folder=str(folder), loaded=got, wanted=len(hub.warm_names()) * len(hub.warm_routes()))
    return got


TIMED_CHUNKS = 3
LOOP_ERR_KEEP = 5
STALE_LINE_S = float(os.environ.get("HOUSE_FLASHHEAD_STALE_LINE_S", "2.0") or 2.0)


def _tell_hub_dials(hub, drawer) -> None:
    """(b30 12-22) the Hub's quiet dials follow the decoder the drawer really has: an install that fell back (fast_vae false or no guard) = the stock table."""
    if not getattr(hub, "fast_dials", False):
        return
    if hasattr(drawer, "fast_vae") and (not drawer.fast_vae or getattr(drawer, "_fast_vae_guard", True) is None):
        hub.set_fast_dials(False)


def time_chunk(drawer, n: int = TIMED_CHUNKS, sr: int = 16000) -> int:
    """(K4/K5) Init's timed test: after the warm-up, n chunks of a line drawn back to back on this route, each timed; the
    median is the machine's fact flashhead_full_chunk_s (the tier table's FULL needs it at or under its timed_chunk_s_max)."""
    drawer.warm()
    if callable(getattr(drawer, "freeze_fast_vae", None)):
        drawer.freeze_fast_vae()
    ns = chunk_samples(drawer.slice_len, drawer.fps, sr)
    rng = np.random.default_rng(7)
    drawer.reset()
    times = []
    for _ in range(int(n)):
        seg = (rng.standard_normal(ns) * 0.05).astype(np.float32)     # a voice-like level; the timing does not hang on words
        t = time.perf_counter()
        drawer.draw(seg, sr)
        times.append(round(time.perf_counter() - t, 3))
    out = {"flashhead_full_chunk_s": float(np.median(times)), "chunks_s": times, "decoder": drawer.decoder,
           "chunk_seconds_of_sound": round(drawer.slice_len / float(drawer.fps), 3)}
    say("timed_chunk", **out)
    print(json.dumps(out), flush=True)
    return 0


def make_warm_starts(cfg: dict, drawer, box: dict | None, still: str, anchors: list) -> int:
    """(Init, 2026-11-30; his words "Could this be run at Init for a new user? ... Would be complete at first exchange")
    Setup's --make-warm: the warm starts the service would make while idle after its first start, made NOW from the final
    service.json and saved by the service's own code (warm_attach's folder, manifest and saver), so the service loads every
    one at its first start and her first line starts warm. The ones already stored and still fitting are kept. Prints one
    JSON line {"warm_starts_made", "wanted", "have", "seconds"} last; exit 0 = every wanted one is on disk."""
    t = time.perf_counter()
    hub = Hub(drawer.fps, drawer.slice_len, int(cfg["size"]), box, cfg, anchors=anchors)
    _tell_hub_dials(hub, drawer)
    made = 0
    if not hub.warm_on:
        out = {"warm_starts_made": 0, "wanted": 0, "have": 0, "seconds": 0.0,
               "why": "warm_start is off in this config (or it has no quiet lead)"}
        say("warm_starts_at_setup", **out)
        print(json.dumps(out), flush=True)
        return 1
    warm_attach(hub, drawer, cfg, still, anchors)      # the stored ones that still fit, and the saver for new ones
    drawer.warm()                                       # the compile and the first slow chunks, as the service does
    if callable(getattr(drawer, "freeze_fast_vae", None)):
        drawer.freeze_fast_vae()
    with hub.lock:
        wanted = len(hub.warm_names()) * len(hub.warm_routes())
    while True:
        with hub.lock:
            miss = hub._warm_missing()
            job = hub._warm_job(miss) if miss is not None else None
        if job is None:
            break
        if draw_warm(hub, drawer, job):
            made += 1
    with hub.lock:
        have = len(hub.warm)
    out = {"warm_starts_made": made, "wanted": wanted, "have": have, "seconds": round(time.perf_counter() - t, 1)}
    say("warm_starts_at_setup", **out)
    print(json.dumps(out), flush=True)
    return 0 if have >= wanted else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="FlashHead's drawing service on loopback")
    ap.add_argument("--config", default="")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--check", action="store_true", help="read the config and the box, say what would run, exit")
    ap.add_argument("--time-chunk", action="store_true",
                    help="(K4/K5, Init's timed test) load, warm, draw TIMED_CHUNKS chunks on this config's route, print "
                         "{\"flashhead_full_chunk_s\": median} as the last line, exit (no server)")
    ap.add_argument("--make-warm", action="store_true",
                    help="(Init 2026-11-30) load, make and save every warm start this config wants (the ones stored and "
                         "still fitting are kept), print {\"warm_starts_made\", \"wanted\", \"have\", \"seconds\"} as "
                         "the last line, exit (no server)")
    a = ap.parse_args(argv)
    cfg = load_config(a.config or None)
    if a.port:
        cfg["port"] = a.port
    short = missing_paths(cfg)
    box = library_box(cfg["library"]) if cfg.get("library") else None
    if box is None:
        short.append("the library has no usable flashhead.json (head_box, frame_wh, still): %s" % cfg.get("library"))
    route, k, note = choose_decoder(cfg)
    say("config", file=cfg["config_file"], size=cfg["size"], steps=cfg["steps"], cfg=cfg["cfg"],
        cfg_passes=cfg["cfg_passes"], port=cfg["port"], box=box, missing=short, decoder=route, lead_in_full=k,
        decoder_note=note)
    if short:
        say("refused", why="not starting: " + "; ".join(short))
        return 2
    if a.check:
        return 0
    if a.make_warm and not (bool(cfg.get("warm_start")) and int(cfg.get("quiet_lead_chunks") or 0) > 0):
        out = {"warm_starts_made": 0, "wanted": 0, "have": 0, "seconds": 0.0,
               "why": "warm_start is off in this config (or it has no quiet lead)"}
        say("warm_starts_at_setup", **out)
        print(json.dumps(out), flush=True)
        return 1                                    # nothing loaded: the model is never read for nothing
    prepare_compile_cache(cfg)
    cool_msg = apply_cool_half_pin()
    if cool_msg:
        say("cool_half_pin", cpus=cool_msg)
    bs = enable_cuda_blocking_sync()
    if bs.get("enabled"):
        say("cuda_blocking_sync", **bs)
    import torch  # noqa: PLC0415  (FlashHead's own environment only)
    if not torch.cuda.is_available():
        say("refused", why="not starting: no NVIDIA card is visible to this process")
        return 3
    free, _total = torch.cuda.mem_get_info(0)
    ccfg = card_cfg(cfg, route)
    ok, why = room(free, own_gpu_bytes(), ccfg)
    say("card_room", note=why)
    if not ok and wait_for_room_on() and not (a.time_chunk or a.make_warm):
        # (b28) stay up: /health says why, the card is looked at again every 15 s, the model loads when there is room
        status = {"why": "waiting for card memory: only " + why}
        srv0 = start_waiting_page(str(cfg["host"]), int(cfg["port"]), status)
        say("waiting_for_room", note=why, look_every_s=ROOM_LOOK_S)
        ok, why = wait_for_room(lambda: room(torch.cuda.mem_get_info(0)[0], own_gpu_bytes(), ccfg), status)
        srv0.shutdown()
        srv0.server_close()
        say("card_room", note=why, waited=True)
    if not ok:
        say("refused", why="not starting: only " + why + ". Her stored tiles paint instead.")
        return 3
    still, anchors = prepare_anchors(cfg, box)
    t = time.perf_counter()
    drawer = FlashHeadDrawer(ccfg, still, anchors)
    pre_warm_s = warm_fallback(cfg, drawer)
    start = start_decoder(cfg, drawer)
    if cfg.get("size_rungs"):
        _sizes = _size_rungs_mod().rungs(int(cfg["size"]), dict(os.environ, HOUSE_FLASHHEAD_SIZE_RUNGS="1"))
        if len(_sizes) > 1:
            held = drawer.add_views(ccfg, box, _sizes)
            _secs = drawer.warm_views(ccfg)
            held = sorted(drawer.views, reverse=True)
            cfg["size_held"] = held                   # the Hub's ladder is the sizes that really warmed
            say("size_views_warm", seconds=round(_secs, 1), held=held)
    if a.time_chunk:
        return time_chunk(drawer)
    if a.make_warm:
        return make_warm_starts(cfg, drawer, box, still, anchors)
    say("loaded", seconds=round(time.perf_counter() - t, 1), fps=drawer.fps, new_pictures_per_chunk=drawer.slice_len,
        decoder=drawer.decoder, lead_in_full=drawer.k, decoder_note=drawer.decoder_note, squeeze=drawer.squeeze,
        squeezed_layers=drawer.squeezed_layers, squeeze_note=drawer.squeeze_note, rope_real=drawer.rope_real,
        torch=getattr(drawer.torch, "__version__", "?"), decoder_start=start)
    hub = Hub(drawer.fps, drawer.slice_len, int(cfg["size"]), box, cfg, anchors=anchors)
    _tell_hub_dials(hub, drawer)
    say("switches", note="the switches as this process read them (b30 FULL FIRST STAY)", **hub.switches_row())
    if hub.warm_on:
        warm_attach(hub, drawer, cfg, still, anchors)      # (warm start) the stored leads that still fit, and where to keep new
    if anchors:
        say("anchors", names=anchors, note="loaded once; a line picks one by name ('anchor' in its feed)")
    srv = ThreadingHTTPServer((str(cfg["host"]), int(cfg["port"])), make_handler(hub))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    say("listening", address="http://%s:%d" % (cfg["host"], cfg["port"]), note="warming up before the first line")
    warm_s = drawer.warm() + pre_warm_s
    fv_state = drawer.freeze_fast_vae() if callable(getattr(drawer, "freeze_fast_vae", None)) else {"enabled": False}
    if not fv_state.get("enabled"):
        hub.set_fast_dials(False)
    with hub.lock:
        hub.ready, hub.why = True, ""
    aot_hit, aot_miss = _aot_cache_counts()
    say("ready", warm_up_seconds=round(warm_s, 1), aot_cache_hit=aot_hit, aot_cache_miss=aot_miss,
        fast_vae=bool(fv_state.get("enabled")), gpu_u8_bgr=bool(getattr(drawer, "gpu_u8_bgr", False)),
        jpeg_workers=jpeg_workers_n(), fast_vae_warm_dec=fv_state.get("warm_dec", []),
        fast_vae_warm_enc=fv_state.get("warm_enc", []), quiet_dials=hub.quiet_dials_row())
    stop = threading.Event()
    try:
        work(hub, drawer, int(cfg["jpeg_quality"]), stop)
    except KeyboardInterrupt:
        pass
    stop.set()
    srv.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
