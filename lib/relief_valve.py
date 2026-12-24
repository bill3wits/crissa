"""THE RELIEF VALVE, PHASE 1 (build 26, 2026-12-05; design share
DESIGN-20261205-relief-valve.md with its 16:xx block; his words: "Short pause can be the hold at anchor loop is fine for
paragraph or chapter end even better. Can you insert that hold loop for the right amount of time and use it to stay ahead
without water or cough? May be a good way to clean up ahead of time in a very ordinary way." / "The others can come
anywhere but prefer periods and commas in that order. If we can make it to next chapter or paragraph, then use hold to make
up time unnoticeably" / "With foresite seems during a broadcast we could keep turns at bay by running hold loop a bit longer
or more times in advance but not sure if that is prediction or reavtion").

Pure arithmetic and the one decision; no I/O. house-speak (scripts/house-speak.py) calls decide() at a piece's open, the
only place a pause can be taken (a piece on the air cannot be paused: its voice plays as one stream); the bridge cuts a
known text at its paragraph ends (paragraph_cut_on) so a paragraph end is always a piece's open.

THE RUNWAY: bank = seconds of picture in hand ahead of the voice; rho = seconds of drawing per second of picture; after S
seconds of speech the runway is bank - S x (1 - 1/rho). "In reach" = the runway at that point is at or over the floor.

THE ONE DECISION, at a piece's open B (points: B itself at t = 0, then the later points the code can act at):
  0. rho <= 1: the drawing keeps up, nothing (the foreman's "zero when rho < 1").
  1. B is a paragraph or chapter end: the HOLD at the anchor, sized for the speech to the NEXT paragraph end (a known text:
     prediction; a brain-written one: this piece only, the one-piece forecast), for exactly the time it needs (never
     rounded to a clip), up to the bank the service can keep (cap_bank_s) and max_s.
     B is not: if the next paragraph end is in reach: nothing now (the hold is taken there).
  2. not: the nearest PERIOD in reach (B itself: now; a later one: wait for it).
  3. no period in reach: the nearest COMMA in reach.
  4. neither: now, "anywhere" (the last resort).
  The pause at rungs 2-4 is an ACTION clip (a prop) when the shortfall was found by the one-piece forecast (reacted); on a
  KNOWN text every shortfall is foreseen, so it is the plain hold again (planned: "props are for unplanned waits only";
  the cap recommendation (b), a second hold at a period inside a paragraph the first hold could not cover).
  THEN THE WORTH OF A PAUSE (95's ruling 12-05 evening; it replaces (b) as a rule of its own): every pause above is taken
  only when it buys at least BUYS_MIN_S / MAX_S (16.8) s of drawn speech per second of it; under 1.5 s it is taken on her
  loop with no clip; else the tiles paint the piece.
"""
from __future__ import annotations

import math
import os

KINDS = ("paragraph", "period", "comma", "anywhere")
HOLD_KEY_DEFAULT = "v2-pause-hold"
CHUNK_S = 1.12
EST_CHARS_PER_S = 16.5          # house-speak's own estimate of her speech (EST_CHARS_PER_S there)


def _env(env):
    return os.environ if env is None else env


def _f(env, name: str, default: float) -> float:
    try:
        v = float(_env(env).get(name, default) or default)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def on(env=None) -> bool:
    """HOUSE_RELIEF_VALVE=1: planned pauses from the runway (default 0 = today, byte for byte)."""
    return str(_env(env).get("HOUSE_RELIEF_VALVE", "0")).strip().lower() in ("1", "true", "yes", "on")


def paragraph_cut_on(env=None) -> bool:
    """HOUSE_RELIEF_VALVE_PARAGRAPH_CUT=1 (its own switch, default 0): the bridge ends a reading's piece at a paragraph
    end (a blank line) or before a chapter heading, and a sentence too long for one piece at its last comma before a
    word."""
    return str(_env(env).get("HOUSE_RELIEF_VALVE_PARAGRAPH_CUT", "0")).strip().lower() in ("1", "true", "yes", "on")


def floor_s(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_FLOOR_S", 2.24))


def max_s(env=None) -> float:
    """HOUSE_RELIEF_VALVE_MAX_S: the longest single valve pause (default 10.7 s: what fills the service's 10 s bank at the
    512 full decoder's 1.07)."""
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_MAX_S", 10.7))


def spacing_s(env=None) -> float:
    """HOUSE_RELIEF_VALVE_SPACING_S: least time between two valve pauses (default the tiles bench's window, 180 s)."""
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_SPACING_S", 180.0))


def buys_min_s(env=None) -> float:
    """HOUSE_RELIEF_VALVE_BUYS_MIN_S (his rule, memory human-beats-instead-of-fallback-20261129: "if stall buys > 3min then
    run else run&revert to tiles"): a stall must buy at least this much drawn speech (default 180 s), or a piece its bank
    cannot carry goes to the tiles whole, with no stall."""
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_BUYS_MIN_S", 180.0))


def worth_on(env=None) -> bool:
    """HOUSE_RELIEF_VALVE_WORTH (default on): the worth-of-a-pause gate in decide(); 0 = the placement alone (every pause
    the rungs find is taken, the 18:29 valve), for one drop-in line to turn it off without an undo."""
    return str(_env(env).get("HOUSE_RELIEF_VALVE_WORTH", "1")).strip().lower() not in ("0", "false", "no", "off")


def loop_max_s(env=None) -> float:
    """A valve pause under this is taken on her loop, no clip (the in-reply ladder's rung 1: HOUSE_SPEAK_PAUSE_RUNG1_S, the
    same dial, default 1.5 s)."""
    return max(0.0, _f(env, "HOUSE_SPEAK_PAUSE_RUNG1_S", 1.5))


def buys_min_ratio(env=None, max_hold_s: float | None = None) -> float:
    """THE WORTH OF A PAUSE (95's ruling 12-05 evening, the 3-minute rule's scope): a valve pause of h s (h at or over
    loop_max_s) is taken only when the drawn speech S it buys is at least BUYS_MIN_S / MAX_S per second of it (default
    180 / 10.7 = 16.8 s of speech per second of pause); else the tiles paint the piece. Both dials are his."""
    mx = max_s(env) if max_hold_s is None else float(max_hold_s)
    return float("inf") if mx <= 0 else buys_min_s(env) / mx


def share_dial(env=None) -> float:
    """(b26 PERIODS UNDER LOAD, 12-06) HOUSE_RELIEF_VALVE_SHARE: the most pause she will take per second of speech while the
    drawing is loaded (= rho - 1: 0.35 is 3.5 s of hold per 10 s of speech). 0 (the repo default) = off = today. It replaces the
    worth and carry rules for a loaded open; over it the whole piece goes to the tiles."""
    # (b26 THE CEILING SLIDER, his word 12-06: "If work is priority then offer slider. Else voice is priority and should never struggle no
    # slider then") the stored value is the ceiling of the TASKS position only. Speech ignores it: the env alone, as today, stays underneath
    # for loads the gate cannot hold (a game, a render, a request past the cap). No setting = as today.
    if priority_tasks(env):
        v = share_setting(env)
        if v is not None:
            return v
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_SHARE", 0.0))


# ---- (b26 THE CEILING SLIDER, 12-06; his words "Just give the threshold slider", then "Up to 100 down to 30 maybe" / "If we can't offer never
# maybe just go absurdly low") ------------------------------------------------------------------------------------------------------------------
# "Pause up to: N %": the share of pausing after which a whole sentence goes to tiles (the 'share' ceiling above), one stored setting in the
# Priority prefs file, key `pause_share_pct`: 30 to 100 in steps of 10, default 40. 100 = she may pause as long as she speaks before tiles
# (the near-never end); 30 = tiles early. Read at each piece's open. Read only while Priority = Tasks (no extra switch: no
# setting behaves as today). The env stays the fallback and, in Speech, the fixed ceiling.
# DIRECTION AND UNIT LIVE IN THIS ONE PLACE (the two functions below + the four constants): if he wants the slider shown as drawing speed
# instead (tiles when drawing drops under N % of real time; 100 = at once, 30 = almost never; share = 1/speed - 1), only slider_to_share and
# share_to_slider (and the range) change; the stored key, the menu rows and the tests read them.
SLIDER_MIN_PCT = 30
SLIDER_MAX_PCT = 100
SLIDER_STEP_PCT = 10
SLIDER_DEFAULT_PCT = 40


def clamp_pct(v) -> int:
    n = int(max(SLIDER_MIN_PCT, min(SLIDER_MAX_PCT, float(v))))
    return SLIDER_MIN_PCT + ((n - SLIDER_MIN_PCT) // SLIDER_STEP_PCT) * SLIDER_STEP_PCT


def slider_to_share(pct) -> float:
    """The slider's number to the ceiling the rules compare a loaded open's share (rho - 1) with."""
    return clamp_pct(pct) / 100.0


def share_to_slider(share: float) -> int:
    return clamp_pct(round(float(share) * 100.0))


def share_setting(env=None):
    """The stored ceiling as a share (0.40 for 40 %), or None when absent / unreadable."""
    try:
        import json as _j
        with open(priority_path(env), encoding="utf-8") as f:
            raw = (_j.load(f) or {}).get("pause_share_pct")
        if raw is None or isinstance(raw, bool):
            return None
        pct = clamp_pct(raw)                  # (the clamp lives in the mapping above)
    except Exception:  # noqa: BLE001
        return None
    return slider_to_share(pct)


def load_piece_chars(env=None) -> int:
    """HOUSE_RELIEF_VALVE_LOAD_PIECE_CHARS: the longest piece the bridge cuts while the valve reads load (about 12 s)."""
    return int(max(60.0, _f(env, "HOUSE_RELIEF_VALVE_LOAD_PIECE_CHARS", 200.0)))


def load_stand_s(env=None) -> float:
    """HOUSE_RELIEF_VALVE_LOAD_STAND_S: how long past a piece's own time a load reading stands (the service's stand rule)."""
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_LOAD_STAND_S", 20.0))


def load_defer_s(env=None) -> float:
    """HOUSE_RELIEF_VALVE_LOAD_DEFER_S (2.0): under load the valve decides at the piece's TRUE open (its line in hand, the
    bank counted then), not at the first poll; this is the longest it waits for the line to be in hand."""
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_LOAD_DEFER_S", 2.0))


def load_gap_s(env=None) -> float:
    """HOUSE_RELIEF_VALVE_LOAD_GAP_S (repo 0 = off; the layer's drop-in sets 0.77, the quiet gap between two sounds): under load
    the service draws THROUGH the gap before a piece's sound, so the hold is sized for the bank at the sound's start and the gap
    is credited: hold = (bank needed - bank in hand) x rho - gap, never under 0."""
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_LOAD_GAP_S", 0.0))


def load_floor_s(env=None):
    """HOUSE_RELIEF_VALVE_LOAD_FLOOR_S (unset = the valve's floor, 2.24 s): under load the margin the bank keeps over the piece.
    The card is saturated by the piece on the air, so nothing is drawn ahead of the next one but a chunk or two; the layer's
    drop-in sets one chunk (1.12 s) so the hold buys the piece's own share, not a second margin each time."""
    v = _f(env, "HOUSE_RELIEF_VALVE_LOAD_FLOOR_S", -1.0)
    return None if v < 0 else float(v)


def loaded_now(quiet: float, recent=None) -> bool:
    """The same evidence forecast_rho uses: the median of the recent chunks runs more than 10 % over the quiet rate."""
    rs = sorted(float(x) for x in (recent or []) if x)
    return bool(rs) and rs[len(rs) // 2] > float(quiet) * 1.10


def carry_s(cap_bank_s: float, rho: float, floor: float) -> float:
    """The speech one full bank (cap_bank_s of pictures in hand) carries before it falls to the floor: (cap - floor) /
    (1 - 1/rho); unbounded (inf) when the drawing keeps up."""
    if float(rho) <= 1.0:
        return float("inf")
    return max(0.0, float(cap_bank_s) - float(floor)) / (1.0 - 1.0 / float(rho))


def brain_tail_s(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_BRAIN_TAIL_S", 3.0))


def rho_writing(env=None) -> float:
    """The drawing rate while her brain writes on the same card (14:07 p4: 1.44-1.48 s a chunk on light at 512)."""
    return max(0.1, _f(env, "HOUSE_RELIEF_VALVE_RHO_WRITING", 1.31))


def hold_key(env=None) -> str:
    return str(_env(env).get("HOUSE_RELIEF_VALVE_HOLD_KEY") or HOLD_KEY_DEFAULT).strip() or HOLD_KEY_DEFAULT


def long_mode(env=None) -> str:
    """A hold longer than the hold clip: "repeat" (default: the hold clip again, it starts and ends on the anchor) or
    "loop" (her listening loop runs on after one hold clip)."""
    v = str(_env(env).get("HOUSE_RELIEF_VALVE_LONG", "repeat") or "repeat").strip().lower()
    return v if v in ("repeat", "loop") else "repeat"


def speech_s(chars: int, rate: float = EST_CHARS_PER_S) -> float:
    return max(0.0, float(chars)) / float(rate or EST_CHARS_PER_S)


def runway(bank_s: float, speech: float, rho: float) -> float:
    """Seconds of picture left ahead of the voice after `speech` seconds of it (the exact form)."""
    rho = float(rho)
    if rho <= 0:
        return float(bank_s)
    return float(bank_s) - float(speech) * (1.0 - 1.0 / rho)


def bank_needed(speech: float, rho: float, floor: float) -> float:
    """The bank that carries `speech` seconds with `floor` left at its end; 0 when the drawing keeps up."""
    if float(rho) <= 1.0:
        return 0.0
    return float(floor) + float(speech) * (1.0 - 1.0 / float(rho))


def need_s(speech: float, rho: float, bank_s: float, floor: float = 0.0) -> float:
    """THE PREDICTION (the foreman's (d)): the pause a known stretch of speech needs, in seconds of her holding:
    S x (rho - 1), less the bank (each second of bank short of the floor costs rho seconds of hold); 0 when rho <= 1."""
    rho = float(rho)
    if rho <= 1.0:
        return 0.0
    return max(0.0, float(speech) * (rho - 1.0) - rho * (float(bank_s) - float(floor)))


def hold_for(target_bank: float, bank_s: float, rho: float) -> float:
    """Seconds of hold that bring the bank from bank_s to target_bank (each held second draws 1/rho of picture)."""
    return max(0.0, (float(target_bank) - float(bank_s)) * max(float(rho), 1e-6))


def forecast_rho(quiet: float, recent=None, writing: bool = False, speech: float = 0.0, env=None) -> tuple[float, str]:
    """The rate for the seconds the next speech will play (never the last chunk alone): the quiet rate of the decoder that
    will draw it; the median of the recent chunks when they run more than 10 % over it (something else on the card); and
    for the part still written by her brain (the first brain_tail_s seconds) the writing rate. -> (rho, why)."""
    rho, why = float(quiet), "quiet %.2f" % float(quiet)
    rs = sorted(float(x) for x in (recent or []) if x)
    if rs:
        med = rs[len(rs) // 2]
        if med > rho * 1.10:
            rho, why = med, "recent median %.2f over the quiet %.2f" % (med, float(quiet))
    if writing and speech > 0:
        w = rho_writing(env)
        a = min(float(speech), brain_tail_s(env))
        rho = (a * max(w, rho) + (float(speech) - a) * rho) / float(speech)
        why += "; her brain writes for the first %.1f s (%.2f)" % (a, w)
    return round(rho, 4), why


def decide(points, bank_s: float, rho: float, *, known: bool, para_s: float | None = None, floor: float | None = None,
           cap_bank_s: float = 10.0, max_hold_s: float | None = None, piece_s: float | None = None, env=None,
           loaded: bool = False) -> dict:
    """THE ONE DECISION (_decide, below) and then THE WORTH OF A PAUSE (95's ruling 12-05 evening; it replaces the cap
    answer (b) as a rule of its own: a second hold is a new decision at a later open and passes this same gate). For EVERY
    valve pause (hold or clip, predicted or reacted), h = the pause and S = the drawn speech it buys (the stretch it was
    sized for, or what the bank it reaches carries, whichever is less):
      h < loop_max_s (1.5 s): taken on her loop, no clip (act "loop");
      else taken only when S / h >= buys_min_ratio (BUYS_MIN_S / MAX_S = 16.8);
      else act "tiles" for the piece (logged with h, S, the ratio and the rule)."""
    fl = floor_s(env) if floor is None else float(floor)
    mx = max_s(env) if max_hold_s is None else float(max_hold_s)
    if loaded and share_dial(env) > 0.0 and float(rho) > 1.0:
        return _decide_load(points, bank_s, rho, floor=fl, cap_bank_s=cap_bank_s, max_hold_s=mx, piece_s=piece_s,
                            para_s=para_s, env=env)
    d = _decide(points, bank_s, rho, known=known, para_s=para_s, floor=fl, cap_bank_s=cap_bank_s, max_hold_s=mx,
                piece_s=piece_s, env=env)
    if d.get("act") not in ("hold", "clip") or not worth_on(env):
        return d
    h = float(d.get("hold_s") or 0.0)
    reach = min(float(d.get("target_bank_s") or 0.0), float(cap_bank_s))
    buys = min(float(d.get("speech_s") or 0.0), carry_s(reach, float(rho), fl))
    need = buys_min_ratio(env, mx)
    ratio = (buys / h) if h > 0 else float("inf")
    d.update(buys_s=round(buys, 3), buys_ratio=round(ratio, 3) if ratio != float("inf") else None,
             buys_min_ratio=round(need, 3) if need != float("inf") else None)
    if h < loop_max_s(env):
        return dict(d, act="loop", was=d["act"], rule="loop",
                    why="%s; a %.2f s pause (under %.1f s): her loop, no clip" % (d.get("why"), h, loop_max_s(env)))
    if ratio + 1e-9 >= need:
        return dict(d, rule="buys", why="%s; it buys %.1f s of drawn speech for %.1f s (%.1f per s, at least %.1f)"
                    % (d.get("why"), buys, h, ratio, need))
    return dict(d, act="tiles", was=d["act"], rule="buys", piece_s=round(float(piece_s), 3) if piece_s is not None else None,
                why="the worth of a pause: a %.1f s %s buys only %.1f s of drawn speech (%.1f per s, under %.1f = %.0f / "
                    "%.1f): no pause, the tiles paint the piece (%s)"
                    % (h, d["act"], buys, ratio, need, buys_min_s(env), mx, d.get("why")))


def decide_first_piece(points, bank_s: float, rho: float, *, known: bool, para_s: float | None = None, cap_bank_s: float = 10.0,
                       piece_s: float = 0.0, env=None) -> dict:
    """(12-14, HOUSE_RELIEF_VALVE_FIRST_PIECE) the pause for a reply's FIRST piece on a measured load, on EVERY road (the trigger's breath road included): ONE
    pause sized to the need (_decide's placement alone: how long her face must fill the wait for the bank to carry the piece), capped as a later piece's
    is, by MAX_S and by the share dial (at most SHARE seconds of pause per second of this piece's speech; no dial = MAX_S alone), and then rounded UP to
    the clip actually played by the breath-clips road (BREATH_ROUND_UP), as a trigger breath is. NO worth gate, NO give-up gate and NO reading-cycle
    arithmetic (a breath per 12 s of speech: a one-piece line has no cycle): 'the tiles paint the piece whole' is never the first answer; tiles only
    if the line still runs out after the pause. A pause under loop_max_s is her loop; nothing to buy = none. Returned as a breath ("trigger-need":
    the chain's picked clips, round-up) so house-speak's one road plays it."""
    mx = max_s(env)
    sh = share_dial(env)
    cap_h = min(mx, sh * float(piece_s)) if (sh > 0.0 and piece_s) else mx
    d = _decide(points, bank_s, rho, known=known, para_s=para_s, floor=floor_s(env), cap_bank_s=cap_bank_s, max_hold_s=cap_h, piece_s=None, env=env)
    d.update(first_piece=True, how="predicted", cap_hold_s=round(cap_h, 3))       # 'predicted': the 180 s spacing rule is for reacted pauses
    if d.get("act") in ("hold", "clip"):
        h = float(d.get("hold_s") or 0.0)
        if h < 0.05:
            return dict(d, act="none", why="the pause would buy nothing (%s)" % d.get("why"))
        if h < loop_max_s(env):
            return dict(d, act="loop", was=d["act"], rule="loop", why="%s; a %.2f s pause (under %.1f s): her loop, no clip" % (d.get("why"), h, loop_max_s(env)))
        return dict(d, act="hold", was=d["act"], rule="trigger-need", trigger_need=True,
                    why="first piece on a loaded card: one pause of %.1f s (cap %.1f s) then the line; %s" % (h, cap_h, d.get("why")))
    return d


def sip_on(env=None) -> bool:
    """(12-15, his: 'try start with a pause like sip water. Makes sense before a reading') CRISSA_READING_SIP, default 0 until his eye: the desk's reading
    opens on ONE pause clip (the break clips: a sip, a look), so the drawing is ahead of the voice from the first word."""
    return str((os.environ if env is None else env).get("CRISSA_READING_SIP", "0")).strip().lower() in ("1", "true", "yes", "on")


def sip_dials(env=None) -> tuple:
    """(pause seconds, shortest reading in seconds of speech that earns one)."""
    e = os.environ if env is None else env
    try:
        a = float(e.get("CRISSA_READING_SIP_S", "2.0"))
    except ValueError:
        a = 2.0
    try:
        b = float(e.get("CRISSA_READING_SIP_MIN_S", "8.0"))
    except ValueError:
        b = 8.0
    return max(0.5, min(a, max_s(env))), max(1.0, b)


def decide_sip(est_s: float, bank_s: float, env=None) -> dict:
    """(12-15) the sip before a reading: ONE pause clip of the sip dial, played by the breath-clips road (rule 'trigger-need', rounded up to the clip),
    for a first piece whose speech is at least the dial's length. Nothing when the drawing already has the bank in hand. Never a spoken line."""
    sip, mn = sip_dials(env)
    if float(est_s) < mn:
        return {"act": "none", "why": "a %.1f s piece is under the %.1f s a reading needs for a sip" % (float(est_s), mn)}
    if float(bank_s) >= sip:
        return {"act": "none", "why": "the drawing already holds %.1f s ahead" % float(bank_s)}
    h = sip                                     # the pause is the dial's length: a sip is a gesture, not a sum
    if h < loop_max_s(env):
        return {"act": "none", "why": "a %.2f s sip is under her loop's length" % h}
    return {"act": "hold", "at": "anywhere", "how": "predicted", "rule": "trigger-need", "trigger_need": True, "first_piece": True, "sip": True,
            "hold_s": round(h, 3), "target_bank_s": round(float(bank_s) + h, 3), "speech_s": round(float(est_s), 3), "bank_s": round(float(bank_s), 3),
            "why": "the sip before a reading: one pause of %.1f s, then the line (a %.1f s piece)" % (h, float(est_s))}


def _decide_load(points, bank_s: float, rho: float, *, floor: float, cap_bank_s: float, max_hold_s: float,
                 piece_s: float | None, para_s: float | None, env=None) -> dict:
    """(b26 PERIODS UNDER LOAD, 12-06; his eye: "she has had periods to pause though ... use periods to catch up") the one
    decision at the open of a piece while the valve reads LOAD and the give-up dial is on. The bridge cuts a loaded reading
    into sentence-sized pieces, so this open IS a period. For a known text and a brain-written reply alike (how predicted, so no
    spacing rule):
      share = rho - 1 over the dial: act tiles (rule "share"), the whole piece on the tiles;
      the PLAIN HOLD (no clip, no prop) sized to the PIECE ITSELF: bank needed = floor + S x (1 - 1/rho), hold = (needed - bank)
      x rho, her loop when under loop_max_s;
      a piece that one hold cannot bank (needs more than the service keeps, or a hold over max_s: a piece cut large before the
      load came, the TRANSITION piece): act tiles (rule "whole"), never a hold followed by a fall."""
    pts = sorted((dict(p) for p in (points or [])), key=lambda p: float(p.get("t") or 0.0))
    kind = str(pts[0].get("kind") or "anywhere") if pts else "anywhere"
    at = kind if kind in ("paragraph", "period", "comma") else "anywhere"
    S = float(piece_s) if piece_s else (float(pts[-1].get("t") or 0.0) if pts else float(para_s or 0.0))
    lf = load_floor_s(env)
    if lf is not None:
        floor = min(float(floor), lf)                  # (V4) the margin under load
    dial, share = share_dial(env), float(rho) - 1.0
    out = {"act": "none", "at": at, "how": "predicted", "bank_s": round(float(bank_s), 3), "rho": round(float(rho), 4),
           "floor_s": round(floor, 3), "rule": "share", "share": round(share, 4), "share_dial": dial,
           "speech_s": round(S, 3)}
    if share > dial + 1e-9:
        return dict(out, act="tiles", piece_s=round(S, 3),
                    why="the give-up dial: at rho %.2f she would pause %.2f s per second of speech, over %.2f: no pause, the "
                        "tiles paint the piece whole" % (float(rho), share, dial))
    if runway(bank_s, S, rho) >= floor - 1e-9:
        return dict(out, why="rho %.2f loaded: the %.1f s of this piece are in reach" % (float(rho), S),
                    margin_s=round(runway(bank_s, S, rho) - floor, 3))
    tgt = bank_needed(S, rho, floor)
    h = hold_for(tgt, bank_s, rho)
    if tgt > float(cap_bank_s) + 1e-9 or h > float(max_hold_s) + 1e-9:
        return dict(out, act="tiles", rule="whole", piece_s=round(S, 3), carry_s=round(carry_s(cap_bank_s, rho, floor), 3),
                    why="a piece too long for one hold (the transition piece): it needs %.1f s of bank and a %.1f s hold, "
                        "the service keeps %.1f s and a hold is at most %.1f s: no hold and then a fall, the tiles paint "
                        "it whole" % (tgt, h, float(cap_bank_s), float(max_hold_s)))
    gap = load_gap_s(env)
    h = max(0.0, h - gap)                      # (V3) the drawing goes on through the gap before the sound: credit it
    d = dict(out, speech_s=round(S, 3), need_s=round(need_s(S, rho, bank_s, floor), 3), target_bank_s=round(tgt, 3),
             gap_credit_s=round(gap, 3), hold_s=round(h, 3), short_s=0.0, margin_s=round(runway(bank_s, S, rho) - floor, 3),
             why="loaded (rho %.2f): the plain hold at this period for the %.1f s of the piece" % (float(rho), S))
    if h < loop_max_s(env):
        return dict(d, act="loop", was="hold", why="%s; a %.2f s pause (under %.1f s): her loop, no clip"
                    % (d["why"], h, loop_max_s(env)))
    return dict(d, act="hold")


def _decide(points, bank_s: float, rho: float, *, known: bool, para_s: float | None = None, floor: float | None = None,
            cap_bank_s: float = 10.0, max_hold_s: float | None = None, piece_s: float | None = None, env=None) -> dict:
    """THE ONE DECISION at a piece's open. points: [{"t": seconds of speech from this open, "kind": paragraph|period|
    comma|anywhere}, ...] with points[0] = this open (t 0). para_s: the speech from this open to the next paragraph end
    (a paragraph open: the paragraph it starts). piece_s: this piece's own speech (his 3-minute rule: when a stall cannot
    buy BUYS_MIN_S and a full bank cannot carry this piece, act "tiles": no stall, the tiles paint the piece whole).
    Returns {"act": "none"|"hold"|"clip"|"tiles", "at", "how", "why", "margin_s",
    "target_bank_s", "hold_s", "need_s", "short_s", ...}; "act" none with "wait_for" = a later point the pause belongs at."""
    fl = floor_s(env) if floor is None else float(floor)
    mx = max_s(env) if max_hold_s is None else float(max_hold_s)
    how = "predicted" if known else "reacted"
    pts = sorted((dict(p) for p in (points or [])), key=lambda p: float(p.get("t") or 0.0))
    if not pts or float(pts[0].get("t") or 0.0) > 1e-6:
        pts.insert(0, {"t": 0.0, "kind": "anywhere"})
    here = pts[0]
    out = {"act": "none", "at": None, "how": how, "bank_s": round(float(bank_s), 3), "rho": round(float(rho), 4),
           "floor_s": round(fl, 3)}

    def _hold(at: str, speech: float, why: str) -> dict:
        tgt = bank_needed(speech, rho, fl)
        need = need_s(speech, rho, bank_s, fl)
        capped = min(tgt, float(cap_bank_s))
        h = min(hold_for(capped, bank_s, rho), mx)
        short = max(0.0, tgt - float(bank_s) - h / max(float(rho), 1e-6))
        return dict(out, act="hold", at=at, why=why, speech_s=round(speech, 3), need_s=round(need, 3),
                    target_bank_s=round(min(capped, float(bank_s) + h / max(float(rho), 1e-6)), 3),
                    hold_s=round(h, 3), short_s=round(short, 3),
                    margin_s=round(runway(bank_s, speech, rho) - fl, 3))

    if float(rho) <= 1.0:
        return dict(out, why="rho %.2f: the drawing keeps up, no pause" % float(rho))
    kind_here = str(here.get("kind") or "anywhere")
    if piece_s is not None and runway(bank_s, float(piece_s), rho) < fl - 1e-9:
        car = carry_s(cap_bank_s, rho, fl)
        if car < float(piece_s) and car < buys_min_s(env):
            return dict(out, act="tiles", at=kind_here if kind_here in ("paragraph", "period", "comma") else "anywhere",
                        carry_s=round(car, 3), piece_s=round(float(piece_s), 3), rule="carry",
                        why="his 3-minute rule: at rho %.2f a full %.1f s bank carries only %.1f s of drawn speech (a stall "
                            "buys under %.0f s) and this piece is %.1f s: no stall, the tiles paint it whole"
                            % (float(rho), float(cap_bank_s), car, buys_min_s(env), float(piece_s)))
    if kind_here == "paragraph":
        sp = float(para_s if para_s is not None else 0.0)
        if runway(bank_s, sp, rho) >= fl - 1e-9:
            return dict(out, why="rung 1: a paragraph end, its %.1f s are in reach" % sp,
                        margin_s=round(runway(bank_s, sp, rho) - fl, 3))
        return _hold("paragraph", sp, "rung 1: the hold at a paragraph end for the %.1f s to the next one" % sp)
    later = [p for p in pts[1:] if str(p.get("kind")) == "paragraph"]
    if later:
        p = later[0]
        r = runway(bank_s, float(p["t"]), rho)
        if r >= fl - 1e-9:
            return dict(out, why="rung 1: the paragraph end at +%.1f s is in reach" % float(p["t"]),
                        wait_for="paragraph", wait_t=float(p["t"]), margin_s=round(r - fl, 3))
    horizon = max([float(p.get("t") or 0.0) for p in pts] + [float(piece_s or 0.0)])
    if runway(bank_s, horizon, rho) >= fl - 1e-9:
        return dict(out, why="no shortfall: the %.1f s ahead are in reach" % horizon,
                    margin_s=round(runway(bank_s, horizon, rho) - fl, 3))
    reach = [p for p in pts if runway(bank_s, float(p["t"]), rho) >= fl - 1e-9]
    for rung, kind in ((2, "period"), (3, "comma")):
        c = [p for p in reach if str(p.get("kind")) == kind or (kind == "period" and str(p.get("kind")) == "paragraph")]
        if c:
            p = c[0]
            m = round(runway(bank_s, float(p["t"]), rho) - fl, 3)
            if float(p["t"]) > 1e-6:
                return dict(out, why="rung %d: the nearest %s in reach is at +%.1f s" % (rung, kind, float(p["t"])),
                            wait_for=kind, wait_t=float(p["t"]), margin_s=m)
            sp = float(pts[1]["t"]) if len(pts) > 1 else float(para_s or 0.0)
            if known:
                d = _hold(kind, sp, "rung %d: a known text, the hold at a %s inside the paragraph" % (rung, kind))
            else:
                d = _clip(out, kind, sp, bank_s, rho, fl, mx, "rung %d: an action clip at a %s" % (rung, kind))
            d["margin_s"] = m
            return d
    sp = float(pts[1]["t"]) if len(pts) > 1 else float(para_s or 0.0)
    at = kind_here if kind_here in ("period", "comma") else "anywhere"     # now = this open: its own kind is logged
    if known:
        return _hold(at, sp, "rung 4: nothing in reach, the hold now")
    return _clip(out, at, sp, bank_s, rho, fl, mx, "rung 4: nothing in reach, an action clip now")


def _clip(out: dict, at: str, speech: float, bank_s: float, rho: float, fl: float, mx: float, why: str) -> dict:
    tgt = bank_needed(speech, rho, fl)
    h = min(hold_for(tgt, bank_s, rho), mx)
    return dict(out, act="clip", at=at, why=why, speech_s=round(speech, 3),
                need_s=round(need_s(speech, rho, bank_s, fl), 3), target_bank_s=round(tgt, 3), hold_s=round(h, 3),
                margin_s=round(runway(bank_s, speech, rho) - fl, 3))


def repeats(hold_s: float, clip_s: float, mode: str = "repeat") -> int:
    """How many times the hold clip is queued for a hold of hold_s (the hold is left at the exact time, so never rounded:
    the last one is cut short by the land)."""
    if clip_s <= 0 or mode != "repeat":
        return 1
    return max(1, int(math.ceil(float(hold_s) / float(clip_s) - 1e-6)))


# THE TEXT: where a piece sits in a known (or streamed) text -------------------------------------------------------------
import re  # noqa: E402

_PARA = re.compile(r"\n[ \t]*\n")
_HEADING = re.compile(r"(?im)^(?:chapter|book|part|psalm|canto)\s+[0-9ivxlcdm]+\b.*$")


def _key_map(text: str) -> tuple[str, list[int]]:
    keys, where = [], []
    for i, ch in enumerate(text or ""):
        c = ch.lower()
        if c.isalnum():
            keys.append(c)
            where.append(i)
    return "".join(keys), where


def kind_before(text: str, i: int) -> str:
    """The kind of the boundary just before offset i of text: paragraph (a blank line, a chapter heading starts at i, the
    text's start or its end), period (. ! ? ...), comma (, ; :), else anywhere (a word cut)."""
    t = text or ""
    head = t[:i]
    if not head.strip() or not t[i:].strip():
        return "paragraph"
    gap = head[len(head.rstrip()):]
    if gap.count("\n") >= 2:
        return "paragraph"
    if _HEADING.match(t[i:].lstrip().split("\n", 1)[0] or ""):
        return "paragraph"
    h = head.rstrip()
    while h and h[-1] in ("\"", "'", "\u201d", "\u2019", ")", "]"):
        h = h[:-1]
    last = h[-1:]
    if last in (".", "!", "?", "\u2026"):
        return "period"
    if last in (",", ";", ":"):
        return "comma"
    return "anywhere"


def paragraph_ends(text: str) -> list[int]:
    """Offsets of every paragraph end of text: each blank line's start, the start of a chapter heading's line that has no
    blank line before it, and the text's end. A paragraph that is only a heading is not one (its heading opens the next)."""
    t = text or ""
    ends = [m.start() for m in _PARA.finditer(t)]
    ends += [m.start() for m in _HEADING.finditer(t) if m.start() > 0 and t[:m.start()].rstrip(" \t").count("\n") >= 0
             and not t[:m.start()].endswith("\n\n") and not re.search(r"\n[ \t]*\n[ \t]*$", t[:m.start()])]
    ends.append(len(t.rstrip()))
    out, prev = [], 0
    for e in sorted(set(ends)):
        body = t[prev:e].strip()
        if body and not _HEADING.fullmatch(body):
            out.append(e)
        prev = e
    return out


def locate(piece: str, text: str) -> tuple[int, int] | None:
    """(start, end) of piece inside text, matched on letters and digits only (her spoken form may differ in spacing and
    punctuation); None when it is not found."""
    pk, _ = _key_map(piece)
    tk, where = _key_map(text)
    if not pk or not tk:
        return None
    k = tk.find(pk)
    if k < 0:
        head = pk[:60]
        k = tk.find(head) if len(head) >= 20 else -1
        if k < 0:
            return None
        end_k = min(len(tk) - 1, k + len(pk) - 1)
    else:
        end_k = k + len(pk) - 1
    e = where[end_k] + 1
    while e < len(text) and not text[e].isspace() and not text[e].isalnum():
        e += 1                                         # the piece's own closing punctuation
    return where[k], e


def points_for(piece: str, text: str | None, *, known: bool, rate: float = EST_CHARS_PER_S) -> dict:
    """The points the decision reads for a piece: this open (its kind), this piece's end, and on a known text every
    paragraph end after it. Brain-written (known False): the one-piece forecast, this piece's end only. -> {"points",
    "para_s", "located", "piece_s"}."""
    piece_s = speech_s(len(piece or ""), rate)
    loc = locate(piece, text) if text else None
    if loc is None:
        # not found in a record: a reading's pieces end on a sentence end (the bridge's cutter), so this open is a period
        return {"points": [{"t": 0.0, "kind": "period"}, {"t": round(piece_s, 3), "kind": "period"}],
                "para_s": round(piece_s, 3), "located": False, "piece_s": round(piece_s, 3)}
    a, b = loc
    pts = [{"t": 0.0, "kind": kind_before(text, a)}]
    end_kind = kind_before(text, b + (len(text[b:]) - len(text[b:].lstrip())))
    pts.append({"t": round(speech_s(b - a, rate), 3), "kind": end_kind})
    para_s = None
    for e in paragraph_ends(text):
        if e <= a:
            continue
        t = round(speech_s(e - a, rate), 3)
        if para_s is None:
            para_s = t
        if not known and e > b:
            break                      # the one-piece forecast: nothing past this piece
        if e > b:
            pts.append({"t": t, "kind": "paragraph"})
    if not known:
        para_s = min(para_s, round(piece_s, 3)) if para_s is not None else round(piece_s, 3)
    pts = sorted({(p["t"], p["kind"]): p for p in pts}.values(), key=lambda p: (p["t"], KINDS.index(p["kind"])))
    return {"points": pts, "para_s": para_s if para_s is not None else round(piece_s, 3), "located": True,
            "piece_s": round(piece_s, 3)}


def log_fields(d: dict) -> dict:
    """The tiles-bench line's valve fields (by "valve", at, how; the spacing rule's own fields come from the caller; a
    tiles choice adds carry_s and piece_s, and tiles: true)."""
    out = {"by": "valve", "at": d.get("at"), "how": d.get("how"), "act": d.get("act"),
           "runway_s": d.get("margin_s"), "rho_forecast": d.get("rho"), "bank_s": d.get("bank_s"),
           "need_s": d.get("need_s"), "hold_s": d.get("hold_s"), "short_s": d.get("short_s"), "why": d.get("why")}
    for k in ("buys_s", "buys_ratio", "buys_min_ratio", "rule", "was",
              # (b26 t3 logging) the trigger's own record in the stall line: what the decision saw (None keys are left out)
              "bound", "trigger_flag", "slow", "armings", "breaths", "cooling", "open_threshold_s", "need_s_open", "asked_s", "chain_s", "chain", "pool", "cold", "last_clip"):
        if d.get(k) is not None:
            out[k] = d.get(k)
    if d.get("act") == "tiles":
        out.update(tiles=True, carry_s=d.get("carry_s"), piece_s=d.get("piece_s"))
    return out


# ---- (b26 PAUSE TRIGGER, 12-06) one long breath when a smoothed flag says so -------------------------------------------------
# HOUSE_RELIEF_VALVE_TRIGGER (default 0 = off = the valve as it was, byte for byte). His words 06:18: "she doesn't take the time
# until the smoothing algorithm tells her to" / "better one breath to prevent 20 short pauses". The drawing service keeps the flag
# (flashhead-service ValveTrigger: a latch with two marks, every number a dial below); house-speak asks at each piece's open:
# flag down = no pause; flag up = ONE breath = (HIGH - bank) x rho - gap, capped by MAX_S. Design: share
# DESIGN-20261206-pause-trigger-one-breath.md.
def trigger_on(env=None) -> bool:
    return str(_env(env).get("HOUSE_RELIEF_VALVE_TRIGGER", "0")).strip().lower() in ("1", "true", "yes", "on")


def trigger_n(env=None) -> int:
    return int(max(1.0, _f(env, "HOUSE_RELIEF_VALVE_TRIGGER_N", 5.0)))


def trigger_low_s(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_TRIGGER_LOW_S", 3.4))


def trigger_high_s(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_TRIGGER_HIGH_S", 8.0))


def trigger_up_rho(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_TRIGGER_UP_RHO", 1.10))


def trigger_down_rho(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_TRIGGER_DOWN_RHO", 1.05))


def trigger_open_on(env=None) -> bool:
    """(b26 t3, cb's rule 12-06) HOUSE_RELIEF_VALVE_TRIGGER_OPEN (default 0 = the flag decides, as t2): the decision is made AT THE OPEN on the
    bank house-speak has at the open; the service's only state is `slow` (the median). One breath only when slow AND that bank is under
    max(LOW, this piece's own need + the margin); else no pause. No bank test in mid-piece arms anything."""
    return str(_env(env).get("HOUSE_RELIEF_VALVE_TRIGGER_OPEN", "0")).strip().lower() in ("1", "true", "yes", "on")


def trigger_need_margin_s(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_TRIGGER_NEED_MARGIN_S", 0.5))


def breath_tail_on(env=None) -> bool:
    return str(_env(env).get("HOUSE_FLASHHEAD_VALVE_BREATH_TAIL", "0")).strip().lower() in ("1", "true", "yes", "on")


def share_counts_tail_on(env=None) -> bool:
    """(fold4, cb 12-06) HOUSE_RELIEF_VALVE_SHARE_COUNTS_TAIL (default 0): the share ceiling counts the steered tail's chunk. His Wall has run the
    tail in the drawing service ONLY (HOUSE_FLASHHEAD_VALVE_BREATH_TAIL in its unit) with the speaking side not counting it; shipping the tail as a
    kit-wide default must not change that arithmetic, so the count has a switch of its own, off."""
    return str(_env(env).get("HOUSE_RELIEF_VALVE_SHARE_COUNTS_TAIL", "0")).strip().lower() in ("1", "true", "yes", "on")


def breath_s(bank_s: float, rho: float, *, high: float, gap: float, max_s: float) -> float:
    """The one breath: (HIGH - bank) x rho - gap (the drawing goes on through the quiet gap before the sound), never under 0 and
    never over max_s."""
    return round(min(float(max_s), max(0.0, (float(high) - float(bank_s)) * float(rho) - float(gap))), 3)


def decide_trigger(trig, bank_s: float, rho: float, *, at: str, cap_bank_s: float, env=None, piece_s=None):
    """The decision at a piece's open while the trigger is on and the service publishes its flag (`trig`, the valve record's
    "trigger"). None = no record (the caller decides as before). Flag down: no pause, the join as in quiet. Flag up: one breath
    to the HIGH mark (never past what the service keeps), her loop when under loop_max_s, else the plain hold."""
    if not isinstance(trig, dict) or not trig.get("on"):
        return None
    out = {"act": "none", "at": at if at in KINDS else "period", "how": "predicted", "bank_s": round(float(bank_s), 3),
           "rho": round(float(rho), 4), "rule": "trigger", "trigger_flag": bool(trig.get("flag")),
           "armings": trig.get("armings"), "breaths": trig.get("breaths"), "cooling": trig.get("cooling")}      # (b26 K1T1) 'N armings, N breaths' in one line
    need_now = False
    if trigger_open_on(env):
        # (b26 t3) the decision at the open: the service says only whether the drawing is SLOW (its median); the bank is the one in hand now
        slow = bool(trig.get("slow"))
        drain = (float(piece_s) * (1.0 - 1.0 / float(rho))) if (piece_s is not None and float(rho) > 1.0) else 0.0
        thr = max(trigger_low_s(env), drain + trigger_need_margin_s(env))
        out = dict(out, slow=slow, open_threshold_s=round(thr, 3), need_s_open=round(drain, 3))
        if (not slow) or float(bank_s) >= thr:
            return dict(out, why="at the open: %s, bank %.2f s %s the %.2f s it needs (max of the low mark %.1f and the piece's drain %.2f + margin): no pause"
                        % ("slow" if slow else "not slow", float(bank_s), ">=" if slow else "(not asked)", thr, trigger_low_s(env), drain))
    elif not trig.get("flag"):
        # (cb's F3) flag down is not always safe: a piece whose own drain is more than the bank in hand takes the breath now
        if piece_s is not None and float(rho) > 1.0:
            drain = float(piece_s) * (1.0 - 1.0 / float(rho))
            need_now = float(bank_s) - drain < trigger_need_margin_s(env)
        if not need_now:
            return dict(out, why="the trigger's flag is down (bank %.1f s, rho %.2f): no pause, the join as in quiet"
                        % (float(bank_s), float(rho)))
        out = dict(out, rule="trigger-need", trigger_need=True)
    tgt = min(trigger_high_s(env), float(cap_bank_s))
    sh = share_dial(env)
    if sh > 0.0 and float(rho) > 1.0:
        # (cb's F1, his 40 % ceiling) the share of one cycle: (the breath + the steered tail's one chunk drawn at rho) over the speech one
        # refill carries, (target - low) / (1 - 1/rho); over the dial = the whole piece goes to the tiles
        r = float(rho); span = max(0.0, tgt - trigger_low_s(env))
        breath = max(0.0, span * r - load_gap_s(env))
        tail = (1.12 * r) if share_counts_tail_on(env) else 0.0       # (fold4) its OWN switch: on his Wall the speaking side never saw BREATH_TAIL (only the drawing service carries it)
        speech = span / (1.0 - 1.0 / r)
        share = (breath + tail) / speech if speech > 0 else 9.9
        if share > sh + 1e-9:
            return dict(out, act="tiles", rule="share", share=round(share, 3), share_dial=round(sh, 3), piece_s=None if piece_s is None else round(float(piece_s), 3),
                        why="the breath cycle would take %.0f%% of the speech it carries (breath %.1f s + tail %.1f s per %.1f s of speech) "
                            "over the %.0f%% ceiling at rho %.2f: the tiles paint the piece whole" % (100 * share, breath, tail, speech, 100 * sh, r))

    if piece_s is not None:
        fl = load_floor_s(env)
        need = bank_needed(float(piece_s), rho, floor_s(env) if fl is None else fl)
        if need > tgt + 1e-9:
            # (bench a3 12-06: paragraph-sized pieces went whole to tiles by the valve's own fit rule) one breath refills the bank to HIGH and
            # no more: a piece needing more than that cannot be carried by it, the tiles paint it whole (never a drawn start and a fall)
            return dict(out, act="tiles", rule="whole", at=at if at in KINDS else "period", piece_s=round(float(piece_s), 3),
                        carry_s=round(carry_s(tgt, rho, floor_s(env) if fl is None else fl), 3), target_bank_s=round(tgt, 3),
                        why="a piece too long for one breath: it needs %.1f s of bank and one breath refills %.1f s: the tiles paint it whole"
                            % (need, tgt))
    # (b26 K1T1 t1, cb's ruling a) the breath is sized to what the bank CAN hold at this open: the pictures a piece can have drawn ahead
    # are bounded by the piece itself (t1: banks of 2.2-6.7 s at every open, never the fixed 8.0 it was sized to). Say which bound applied.
    bound = "cap" if float(cap_bank_s) < trigger_high_s(env) else "high"
    if piece_s is not None and float(piece_s) > 0:
        pb = max(float(bank_s), float(piece_s))
        if pb < tgt - 1e-9:
            tgt, bound = pb, "piece"
    h = breath_s(bank_s, rho, high=tgt, gap=load_gap_s(env), max_s=max_s(env))
    d = dict(out, hold_s=h, target_bank_s=round(tgt, 3), short_s=0.0, gap_credit_s=round(load_gap_s(env), 3), bound=bound,
             why=("at the open: slow, bank %.1f s under the %.1f s it needs: one breath of %.1f s to bank %.1f s (bound: %s)"
                  % (float(bank_s), float(out.get("open_threshold_s") or 0.0), h, tgt, bound)) if out.get("open_threshold_s") is not None else
                 "the trigger's flag is up (bank %.1f s under the low mark %.1f): one breath of %.1f s to bank %.1f s (bound: %s)"
                 % (float(bank_s), trigger_low_s(env), h, tgt, bound))
    if h <= 0.05:
        return dict(d, act="none", hold_s=0.0, why="the trigger's flag is up but the bank (%.1f s) already holds all this piece can have drawn "
                    "ahead (bound: %s): no breath, it would buy nothing" % (float(bank_s), bound))
    if h < loop_max_s(env):
        return dict(d, act="loop", was="hold")
    return dict(d, act="hold")


# ---- (b26 BREATH CLIPS, 12-06) the long breath is filled by his picked action clips, whole, chained --------------------------
# HOUSE_RELIEF_VALVE_BREATH_CLIPS (default 0 = the plain hold as today). His words 06:30: "the plain hold usually looks like a smile
# staring forward ... Best if maybe we can run those 4 or 5 i picked". The list comes from the LIBRARY's roles (the caller passes
# {key: seconds} read from the stall role), never from code. Whole clips only (each starts and ends on the anchor: pin to pin, never cut
# mid-action), never the same clip twice running, the remainder (too short for any clip) on the hold clip or her loop by the ladder.
def breath_clips_on(env=None) -> bool:
    return str(_env(env).get("HOUSE_RELIEF_VALVE_BREATH_CLIPS", "0")).strip().lower() in ("1", "true", "yes", "on")


def breath_round_up_on(env=None) -> bool:
    """(b26 t3, cb's ruling 12-06) HOUSE_RELIEF_VALVE_BREATH_ROUND_UP (default 0 = as t2): a clip is never cut and speech never starts in mid-clip,
    so the breath is ROUNDED UP to the chain actually taken (an ask between the minimum and the shortest clip takes the shortest clip; the first
    clip's camera fade counts); the true length is told back to house-speak, which tells the drawing service to draw through all of it."""
    return str(_env(env).get("HOUSE_RELIEF_VALVE_BREATH_ROUND_UP", "0")).strip().lower() in ("1", "true", "yes", "on")


def breath_nearest_on(env=None) -> bool:
    """(b26 t3 follow-up, 12-06) HOUSE_RELIEF_VALVE_BREATH_NEAREST (default 0 = the greedy chain): the chain is the clip set whose total is NEAREST the
    ask (at most `under` below it: her loop fills that; at most `over` above: the service draws through it), so no plain-hold remainder over 1.5 s."""
    return str(_env(env).get("HOUSE_RELIEF_VALVE_BREATH_NEAREST", "0")).strip().lower() in ("1", "true", "yes", "on")


def breath_hold_slack_s(env=None) -> float:
    """(b26 t3 follow-up) how long past its ask a CHAIN-FILLED hold waits before 'the hold's time is up' (t3: 0.5 on seven holds = 3.5 s of silence).
    The DEFAULT IS TODAY'S 0.5 (cb 12-06: a default must equal what runs today); 0.1 is an opt-in margin, never switched on by a default."""
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_BREATH_SLACK_S", 0.5))


def breath_min_s(env=None) -> float:
    return max(0.0, _f(env, "HOUSE_RELIEF_VALVE_BREATH_MIN_S", 3.5))


def plan_breath_chain(hold_s: float, clips: dict, *, hold_key: str = "", last: str = "", rng=None, loop_max: float = 1.5,
                      lead_s: float = 0.0, round_up_min_s: float = 0.0, nearest: bool = False, under_s: float = 0.5,
                      over_s: float = 2.0, max_clips: int = 3):
    """-> {"chain": [keys], "clip_s": [secs], "remainder_s": r, "remainder": "none"|"hold"|"loop"}. `clips` = {key: seconds} of the
    action clips the library's stall role names (the hold clip is not one of them). A clip is added only while it fits whole in
    what is left; the next is chosen at random among those that fit and are not the one before (`last` = the clip that played
    just before this breath). What is left under every clip: under loop_max her loop, else the hold clip (repeated by the caller)."""
    import random as _r
    rng = rng or _r.Random()
    left = float(hold_s)
    chain, secs, prev = [], [], str(last or "")
    pool = {k: float(v) for k, v in (clips or {}).items() if k != hold_key and float(v) > 0}
    lead = max(0.0, float(lead_s or 0.0))                  # (t3) the first clip's own entry fade counts against the ask
    while pool:
        extra = lead if not chain else 0.0
        fit = [k for k, v in pool.items() if v + extra <= left + 1e-6 and k != prev]
        if not fit:
            break
        k = rng.choice(sorted(fit))
        chain.append(k)
        secs.append(round(pool[k], 3))
        left -= pool[k] + extra
        prev = k
    if nearest and round_up_min_s > 0 and float(hold_s) >= float(round_up_min_s) and pool:
        import itertools as _it
        best = None
        for n in range(1, int(max_clips) + 1):
            for seq in _it.product(sorted(pool), repeat=n):
                if seq[0] == str(last or "") or any(a == b for a, b in zip(seq, seq[1:])):
                    continue
                tot = lead + sum(pool[k] for k in seq)
                if float(hold_s) - float(under_s) - 1e-9 <= tot <= float(hold_s) + float(over_s) + 1e-9:
                    key = (round(abs(tot - float(hold_s)), 3), n, rng.random())
                    if best is None or key < best[0]:
                        best = (key, seq, tot)
        if best is not None:                                 # (t3 follow-up) the nearest set: under 0.5 s left, her loop
            chain, secs = list(best[1]), [round(pool[k], 3) for k in best[1]]
            left = float(hold_s) - best[2]
    rounded = False
    if not chain and round_up_min_s > 0 and float(hold_s) >= float(round_up_min_s):
        cand = sorted((v, k) for k, v in pool.items() if k != prev)
        if cand:                                            # (t3) nothing fits whole: the SHORTEST clip, rounded up (never cut)
            v, k = cand[0]
            chain, secs, left, rounded = [k], [round(v, 3)], float(hold_s) - v - lead, True
    rem = round(max(0.0, left), 3)
    kind = "none" if rem <= 0.05 else ("loop" if (rem <= float(loop_max) if round_up_min_s > 0 else rem < float(loop_max)) else "hold")
    return {"chain": chain, "clip_s": secs, "remainder_s": rem, "remainder": kind, "rounded_up": rounded,
            "chain_s": round(sum(secs) + (lead if chain else 0.0) + (rem if kind == "loop" else 0.0), 3)}


def breath_pool(roles: dict, lengths: dict, *, hold_key: str = "") -> dict:
    """{key: seconds} for the breath's clips: the library's role `breath` if it names any, else its `stall` role (cb's ruling 12-06:
    his five picks go in `breath`; the older stall clips stay in `stall` for the reacted rungs). A key with no known length is
    dropped; the hold clip is never one of them."""
    def names(r):
        v = (roles or {}).get(r)
        return [v] if isinstance(v, str) else list(v or [])
    ks = names("breath") or names("stall")
    return {k: float(lengths[k]) for k in ks if k != hold_key and lengths.get(k)}


# ---- (b26 PRIORITY: TASKS, 12-06) his switch: Speech | Tasks. Tasks = every spoken piece goes WHOLE to tiles (the laptop look) ----------
# One stored setting, "priority", in the player's dial file: the SAME path the menu route writes (crissa_menu_v2.prefs_path =
# house_wall_prefs.PATH: HOUSE_WALL_PREFS, else <state home>/house-wall-ascii.prefs.json). Read at each piece's open (house-speak
# _valve_plan), so a flip takes effect at the next piece and never splits a sentence. The gate of the face-first branch reads the same key.
def priority_path(env=None) -> str:
    e = _env(env)
    own = str(e.get("HOUSE_FACE_FIRST_PRIORITY_FILE") or "").strip()
    if own:
        return own
    try:
        import house_wall_prefs
        return str(house_wall_prefs.PATH)
    except Exception:  # noqa: BLE001
        home = str(e.get("CRISSA_HOME") or "").strip() or os.path.expanduser("~/.crissa")
        return str(e.get("HOUSE_WALL_PREFS") or "").strip() or os.path.join(os.path.expanduser(home), "house-wall-ascii.prefs.json")


def priority_tasks(env=None) -> bool:
    """True only when the stored setting says "tasks" (anything unreadable = speech, his default)."""
    try:
        import json as _j
        with open(priority_path(env), encoding="utf-8") as f:
            return str((_j.load(f) or {}).get("priority") or "speech").strip().lower() == "tasks"
    except Exception:  # noqa: BLE001
        return False
