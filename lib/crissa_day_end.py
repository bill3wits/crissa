"""SHE LEAVES AT THE DAY'S END (build 30, D8: the trigger only).

Setup and the menu save her working day (house_wall_prefs: work_start, work_end, leaves_at_end; the User's own: 9 to 17,
leaving on), and the formal walks ship in the default skin (walk_out: v2-walk-out-5-ref, v2-walk-out, -2, -9; walk_in:
v2-walk-in, -2), but nothing acted on the day. This module decides; the player plays, on the road the phone already uses
(scripts/house-conductor.py _phone_room_loop: her walk-out, the empty office held, her walk-in and her boot loop).

  * Out: 'leaves at end of day' is on, the hour is outside her working day, and nobody has spoken and she has not been on the
    air for QUIET_S (default 600 s). A conversation at five o'clock finishes first; she leaves when it has been quiet.
  * Back: the working day starts, or someone speaks to her after hours (she walks in for the talk, and leaves again once it
    has been quiet for QUIET_S).
  * A start equal to the end is a whole day (she never leaves); an end before the start runs past midnight.
  * Setup, a pause (a cut, no walk) and the ten-second rule between walks are the room's own (lib/crissa_phone_room.Room).

CRISSA_DAY_END_WALKS, default 1 (nothing happens unless the User turned 'leaves at end of day' on); 0 = the day is a setting
only, as before. CRISSA_DAY_END_QUIET_S tunes the quiet.
"""
from __future__ import annotations

import os

ENV = "CRISSA_DAY_END_WALKS"
QUIET_ENV = "CRISSA_DAY_END_QUIET_S"
QUIET_S = 600.0
ASK_EVERY_S = 5.0        # after hours, how often the player asks the ear whether someone spoke


def on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "off", "false", "no", "")


def quiet_s(env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get(QUIET_ENV, QUIET_S)))
    except (TypeError, ValueError):
        return QUIET_S


def outside(day: dict, hour: int) -> bool:
    """True when `hour` (0-23, local) is outside her working day and she leaves at its end."""
    try:
        if not day.get("leaves"):
            return False
        s, e, h = int(day.get("start")) % 24, int(day.get("end")) % 24, int(hour) % 24
    except (TypeError, ValueError, AttributeError):
        return False
    if s == e:
        return False                      # a whole day: she never leaves
    if s < e:
        return not (s <= h < e)
    return not (h >= s or h < e)          # the day runs past midnight


def away(day: dict, hour: int, quiet_for: float, need: float | None = None) -> bool:
    """She should be out of the room now."""
    return outside(day, hour) and float(quiet_for) >= (quiet_s() if need is None else float(need))


# THE TWO TIES (b30 12-17, his 11:2x: 'did we add the leaving at end of day transition routine? Must tie into init values and
# flag for crissa leaves'):
#  1. INIT VALUES: her stack starting OUTSIDE her working day with leaving on starts AWAY: the empty office held from the first
#     picture, no walk-in, until the day starts or someone speaks (the room loop's own 'back'). Inside the day, Setup or a first
#     boot: as before. The day is read from the one file both menus write (house_wall_prefs: the Qt glass menu's Day starts /
#     Day ends / leaves at end, and the browser Wall's Day bar through the player's route), on every tick, so a change reaches
#     the running player with no restart. Setup does not ask for the day. CRISSA_DAY_END_START_AWAY: report (the default: the
#     player's action log says it would) | 1 | 0.
#  2. THE FLAG: ONE state, <state home>/away.json, written only by the player's room loop (a phone call empties the room on
#     the same road): {"away", "why": day | phone, "walking": out | in | "", "label", "since", "ts"}. ts is refreshed every
#     REFRESH_S while away; a reader takes it as away only while ts is younger than STALE_S (a dead player reads 'here').
#     Readers: the feed's /v1/house 'day' (the browser Wall's status word), presence's lamp info 'away' (the Control Panel's
#     Security key, the Wall's dot, the voice panel), the bridge (a turn while away waits for her walk-in:
#     CRISSA_DAY_END_WAKE_WAIT report (the default: a 'day_away' row) | 1 | 0; WAKE_WAIT_S at most).
STATE_FILE = "away.json"
REFRESH_S = 30.0
STALE_S = 120.0
START_ENV = "CRISSA_DAY_END_START_AWAY"
WAKE_ENV = "CRISSA_DAY_END_WAKE_WAIT"
WAKE_WAIT_S = 30.0


def _mode(value) -> str:
    v = str(value).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"


def start_mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    return _mode(e.get(START_ENV, "report"))


def wake_mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    return _mode(e.get(WAKE_ENV, "report"))


# THE POKE (b30 12-17, the foreman after his 'yes lay it' 11:36): the room loop hears a voice by asking the ear every
# ASK_EVERY_S, so a wake after hours started her walk-in up to 5 s late, and a TYPED turn never walked her in. The bridge now
# pokes the player (POST /v1/day/poke, this machine only) at her WAKE WORD and at a TYPED turn (his 11:3x 'let's say wake word
# brings her in too'; any other speech keeps the ask) while the flag says she is away for the day: the room counts it as
# someone spoke, and she walks in on the next tick. A phone call is never poked (she stays on
# the phone). CRISSA_DAY_END_POKE (read by the bridge): report (the default: a 'day_poke' row says it would) | 1 | 0.
POKE_ENV = "CRISSA_DAY_END_POKE"
POKE_GAP_S = 10.0


def poke_mode(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    return _mode(e.get(POKE_ENV, "report"))


# WHAT BRINGS HER BACK (b30 12-18, his 02:5x 'should bring her back for wake word', after stray room words - 'Yes.',
# 'Okay.', a voice not his - walked her in five times in one night): once she is OUT for the day, the ear's 'someone spoke'
# no longer walks her in; her wake word or a typed turn does (the poke above). While she is IN after hours, any speech still
# counts as busy (a conversation finishes first). CRISSA_DAY_END_BACK_BY: wake | speech (the old rule). Unset = wake when the
# poke is on (nothing else could call her in), else speech.
BACK_ENV = "CRISSA_DAY_END_BACK_BY"


def back_by(env: dict | None = None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(BACK_ENV, "")).strip().lower()
    if v in ("wake", "speech"):
        return v
    return "wake" if poke_mode(e) == "on" else "speech"


def wake_wait_s(env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get("CRISSA_DAY_END_WAKE_WAIT_S", WAKE_WAIT_S)))
    except (TypeError, ValueError):
        return WAKE_WAIT_S


def _clock(h: int) -> str:
    h = int(h) % 24
    return "%d %s" % (h % 12 or 12, "am" if h < 12 else "pm")


def label(day: dict, why: str = "day", walking: str = "") -> str:
    """The status word: 'Away until 9 am' (the day's start), 'On the phone', 'Coming in'."""
    if walking == "in":
        return "Coming in"
    if why == "phone":
        return "On the phone"
    try:
        return "Away until %s" % _clock(int(day.get("start")))
    except (TypeError, ValueError, AttributeError):
        return "Away"


def state_path(home=None) -> "os.PathLike":
    from pathlib import Path
    if home:
        return Path(home) / STATE_FILE
    got = str(os.environ.get("CRISSA_HOME") or "").strip()
    if got:
        return Path(got).expanduser() / STATE_FILE
    try:
        import crissa_home
        return Path(crissa_home.HOME) / STATE_FILE
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa" / STATE_FILE


def write_state(away: bool, *, why: str = "", walking: str = "", day: dict | None = None, since: float | None = None,
                now: float | None = None, home=None) -> dict:
    """The player's one write (atomic). Never raises."""
    import json
    import time as _t
    t = _t.time() if now is None else float(now)
    d = {"away": bool(away), "why": str(why or "") if away else "", "walking": str(walking or ""),
         "label": label(day or {}, why, walking) if away else "", "since": since if since is not None else t, "ts": t}
    try:
        p = state_path(home)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass
    return d


_READ: dict = {}


def read_state(home=None, now: float | None = None) -> dict:
    """{"away": bool, ...}: away only while the player's last write is younger than STALE_S. Never raises."""
    import json
    import time as _t
    t = _t.time() if now is None else float(now)
    try:
        p = state_path(home)
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
        if _READ.get("key") != key:
            d = json.loads(p.read_text(encoding="utf-8"))
            _READ.update(key=key, d=d if isinstance(d, dict) else {})
        d = dict(_READ.get("d") or {})
    except (OSError, ValueError, TypeError):
        return {"away": False}
    try:
        fresh = t - float(d.get("ts") or 0) < STALE_S
    except (TypeError, ValueError):
        fresh = False
    if not (d.get("away") is True and fresh):
        return {"away": False, **({"stale": True} if d.get("away") is True else {})}
    return d


def line(act: tuple, hour: int, day: dict) -> str:
    """The log line for a walk this module asked for."""
    if act[0] == "out":
        return "the day's end: her room empty (%s)" % act[1]
    if outside(day, hour):
        return "back after hours, someone spoke: %s" % act[1]
    return "the day starts: %s" % act[1]
