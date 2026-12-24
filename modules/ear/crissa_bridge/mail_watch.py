"""THE MAIL WATCH AND THE MAIL ROUND (build 30, mail job 2; his words: 'monitor both of them and cover mine with me in a routine').

THE WATCH (CRISSA_MAIL_WATCH: unset = the Control Panel's key decides, 0 = off whatever the key says). OFF until the User presses
'Watch for new mail' on the Mail row: that press stores the yes (crissa_egress.permit_read 'mail_watch', the same store as the weather and
the release news). With it, every 15 minutes (config/mail-watch.json) the watch logs in ONCE to the enquiry mailbox, read-only, and counts
the UIDs above its own mark: no header and no message is fetched, nothing is marked read, nothing is drafted or sent, and the brain is
never asked. Each look goes through crissa_egress.may_reach (offline mode, kill-search, the Office lock and the stored yes). In Office
with a document open it does not look (one 'paused' row). New mail = ONE Board heading 'Mail' with a count, replaced in place; a sheet
note with a count (no sender); a facts line in the next User-level turns (absent while any document is open); a spoken line only when
the bridge's presence read says the User is in the room, at most once an hour, no name and no subject. If no such read is wired, no speech.

THE ROUND (CRISSA_MAIL_ROUND: 1 default, 0 = no offer and the own box is always refused). The watch OFFERS a round (never starts one) at
the working day's start and at one afternoon time, when the User has stored the round permission ('mail_round'). A round is OPEN for an
hour after the face-checked key 'Start a mail round', or for 30 minutes after an offer: only then may mail_list / mail_read take
box 'mine' (the User's own mailbox, a second account). While a round is open its text follows the Office rules (office_clean.active() is
True: logs keep shape, no request dump, no day log, notes paused; CRISSA_MAIL_PRIVATE_LOGS=0 turns that off) and its end (the End key,
its hour, privacy_close) runs the end hook: holders cleared, a fresh conversation.
The watch NEVER logs in as the own box. Local code only; every fetch is the fake door in tests."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

from .home import HOME, PACK_ROOT

SWITCH_ENV = "CRISSA_MAIL_WATCH"
ROUND_ENV = "CRISSA_MAIL_ROUND"
PRIVATE_ENV = "CRISSA_MAIL_PRIVATE_LOGS"
CONFIG = Path(__file__).resolve().parents[3] / "config" / "mail-watch.json"
DEFAULTS = {"poll_minutes": 15, "speak_gap_minutes": 60, "round_times": ["start", "16:00"], "round_window_minutes": 30,
            "round_late_minutes": 120, "tick_seconds": 5}
USER_LEVELS = ("bau", "allow", "legacy")
ROUND_OFFER_LINE = "It is time for the mail round. Shall we go through it?"
ROUND_FACTS = " The mail round is due and was offered. If the User says yes, follow your mail-round skill."
_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}

_LOCK = threading.Lock()
_STOP = threading.Event()
_STATE: dict = {}
_SINKS: dict = {"announce": None, "screen": None, "board": None, "present": None}
_HOOK = {"end": None}
_PRIV = {"t": 0.0, "v": False}


def reset() -> None:
    """Tests: forget everything, stop the thread."""
    _STOP.set()
    with _LOCK:
        _STATE.clear()
        _STATE.update(next_at=0.0, new_n=0, since=None, last_speak=0.0, paused=False, round_offer=None, was_active=False, thread=None)
        _SINKS.update(announce=None, screen=None, board=None, present=None)
        _HOOK["end"] = None
        _PRIV.clear()
    _STOP.clear()


reset()


def config() -> dict:
    out = dict(DEFAULTS)
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            out.update({k: d[k] for k in DEFAULTS if k in d})
    except (OSError, ValueError):
        pass
    for k in ("poll_minutes", "speak_gap_minutes", "round_window_minutes", "round_late_minutes", "tick_seconds"):
        try:
            out[k] = max(0.1, float(out[k]))
        except (TypeError, ValueError):
            out[k] = float(DEFAULTS[k])
    if not isinstance(out["round_times"], list):
        out["round_times"] = list(DEFAULTS["round_times"])
    return out


def _off(value) -> bool:
    """A switch's VALUE says off. The value is read at the call with the name spelled out, so the switch list sees each name."""
    return str(value or "").strip().lower() in ("0", "off", "false", "no")


def _h() -> Path:
    return Path(HOME)


def _mc():
    from . import mail_call
    return mail_call


def _tp():
    return _mc()._lib()[1]


def _eg():
    lib = str(PACK_ROOT / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_egress
    return crissa_egress


def watch_permitted(env=None) -> bool:
    """Only the stored yes counts, whatever the outside-reads mode says; CRISSA_MAIL_WATCH=0 wins; Mail must be on with an account."""
    if _off((os.environ if env is None else env).get("CRISSA_MAIL_WATCH")):
        return False
    try:
        mc = _mc()
        return bool(mc.on() and _eg().stored_read("mail_watch", _h()) and mc._lib()[0].has("mail"))
    except Exception:  # noqa: BLE001
        return False


def round_permitted(env=None) -> bool:
    if _off((os.environ if env is None else env).get("CRISSA_MAIL_ROUND")):
        return False
    try:
        return bool(_mc().on() and _eg().stored_read("mail_round", _h()))
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------------ the round's state
def round_active(now: float | None = None) -> bool:
    """A round is open (the key's hour, or an offer's window). CRISSA_MAIL_ROUND=0 = never."""
    if _off(os.environ.get("CRISSA_MAIL_ROUND")):
        return False
    try:
        act = bool(_tp().round_active(_h(), now))
    except Exception:  # noqa: BLE001
        act = False
    if act:
        with _LOCK:
            _STATE["was_active"] = True
    return act


def private_logs_active() -> bool:
    """For office_clean: the logs keep shape, not text, while a round is open (asked on every log row: one stat of the round's file, its
    content read again only when the file changed)."""
    if _off(os.environ.get("CRISSA_MAIL_PRIVATE_LOGS")) or _off(os.environ.get("CRISSA_MAIL_ROUND")):
        return False
    try:
        tp = _tp()
        st = os.stat(tp._round_path(_h()))
    except Exception:  # noqa: BLE001 - no file = no round
        return False
    sig = (st.st_mtime_ns, st.st_size)
    with _LOCK:
        if _PRIV.get("sig") != sig:
            r = tp.round_read(_h())
            _PRIV.update(sig=sig, until=max(r["open_until"], r["offer_until"]))
        return float(_PRIV.get("until") or 0) > time.time()


def set_end_hook(fn) -> None:
    _HOOK["end"] = fn


def _fire_end(why: str) -> None:
    with _LOCK:
        _STATE["was_active"] = False
        _PRIV.clear()
    fn = _HOOK["end"]
    if fn is None:
        return
    try:
        fn(why)
    except Exception:  # noqa: BLE001
        pass


def round_end(why: str = "end") -> bool:
    """End the round now (the file is closed, the end hook runs once). True when a round was open."""
    try:
        was = bool(_tp().round_active(_h()))
    except Exception:  # noqa: BLE001
        was = False
    with _LOCK:
        was = was or bool(_STATE.get("was_active"))
    try:
        _tp().round_close(_h())
    except Exception:  # noqa: BLE001
        pass
    if was:
        _fire_end(why)
    return was


def check_round(now: float | None = None) -> None:
    """A round that ended by the End key (another process wrote the file) or by its hour runs the end hook, once."""
    now = time.time() if now is None else now
    act = round_active(now)
    with _LOCK:
        was = bool(_STATE.get("was_active"))
    if was and not act:
        _fire_end("ended")


# ------------------------------------------------------------------------------------------------ the sinks
def set_sinks(announce=None, screen=None, board=None, present=None) -> None:
    _SINKS.update(announce=announce, screen=screen, board=board, present=present)


def _document_open() -> bool:
    """Any document open, in either mode (fail closed)."""
    try:
        from . import privacy_calls
        if not privacy_calls.on():
            return False
        m = privacy_calls._mod()
        return True if m is None else bool(m.documents_open(privacy_calls.HOME))
    except Exception:  # noqa: BLE001
        return True


def _work_start() -> int:
    try:
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import house_wall_prefs
        return int(house_wall_prefs.work_day()["start"])
    except Exception:  # noqa: BLE001
        return 9


def _paused() -> str | None:
    """Why the watch may not look now (None = it may): the Office lock or kill-search."""
    try:
        from . import tool_gate_call
        if tool_gate_call.leaf_refusal("mail", "calls_out"):
            return "paused"
    except Exception:  # noqa: BLE001
        return "paused"
    return "kill-search" if _mc()._killed() else None


def _say(line: str, now: float, cfg: dict, *, gap: bool) -> None:
    """Speech only when the presence read says the User is in the room (no read wired = no speech). No brain call."""
    fn, present = _SINKS["announce"], _SINKS["present"]
    if fn is None or present is None:
        return
    with _LOCK:
        if gap and now - _STATE["last_speak"] < cfg["speak_gap_minutes"] * 60.0:
            return
    try:
        if not present():
            return
        with _LOCK:
            if gap:
                _STATE["last_speak"] = now
        fn(line)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------------ the board line
def _without_mail(rows: list) -> list:
    out, skip = [], False
    for r in rows:
        if r.get("h"):
            skip = str(r.get("t")) == "Mail"
            if skip:
                continue
        elif skip:
            continue
        out.append(r)
    return out


def _board_put(n: int, since: str) -> None:
    """ONE heading 'Mail' with a count line, replaced in place; n = 0 removes it. Never raises."""
    try:
        from . import board_call as B
        with B._LOCK:
            rows = _without_mail(B._load())
            if n:
                rows = rows + [{"t": "Mail", "h": True}, {"t": "%d new since %s, not read yet" % (n, since), "m": ""}]
                if B._over(rows):
                    return
            B._save(rows) if rows else B._drop()
            B._changed(rows)
            text = B.render(rows)
        fn = _SINKS["board"]
        if fn is not None:
            fn(text)
    except Exception:  # noqa: BLE001
        pass


def acknowledge() -> None:
    """The User listed the new mail by hand: the Board line and the facts line go."""
    with _LOCK:
        had = _STATE["new_n"]
        _STATE.update(new_n=0, since=None)
    if had:
        _board_put(0, "")


# ------------------------------------------------------------------------------------------------ the look
def tick(*, now: float | None = None, cfg: dict | None = None) -> dict | None:
    """One pass: the round's offer (its own permission), then, if due and permitted, ONE look. Returns the offer made {"n": ...} or None."""
    cfg = cfg or config()
    now = time.time() if now is None else now
    _maybe_offer_round(now, cfg)
    if not watch_permitted():
        return None
    with _LOCK:
        if now < _STATE["next_at"]:
            return None
        _STATE["next_at"] = now + cfg["poll_minutes"] * 60.0
    mc = _mc()
    why = _paused()
    if why is None:
        try:
            host = mc.imap_host()
            ok, _w = _eg().may_reach("https://" + host, "the mail watch", repeating="mail_watch", home=_h())
            why = None if ok else "paused"
        except Exception:  # noqa: BLE001
            why = "paused"
    if why:
        with _LOCK:
            first_time = not _STATE["paused"]
            _STATE["paused"] = True
        if first_time:
            mc._log("mail_watch", why, "-")
        return None
    with _LOCK:
        _STATE["paused"] = False
    try:
        look = mc.watch_look()
    except Exception as e:  # noqa: BLE001 - only the type: a message could hold what was typed
        mc._log("mail_watch", "failed " + type(e).__name__, "-")
        with _LOCK:
            _STATE["next_at"] = now + 4 * cfg["poll_minutes"] * 60.0
        return None
    if not look or look.get("first") or not look.get("n"):
        return None
    n = int(look["n"])
    with _LOCK:
        if not _STATE["new_n"]:
            _STATE["since"] = now
        _STATE["new_n"] += n
        total, since = _STATE["new_n"], time.strftime("%H:%M", time.localtime(_STATE["since"]))
    word = "%s message%s" % (n, "" if n == 1 else "s")
    _board_put(total, since)
    fn = _SINKS["screen"]
    if fn is not None:
        try:
            fn("New mail: %s" % ("%d message%s" % (total, "" if total == 1 else "s")))
        except Exception:  # noqa: BLE001
            pass
    spoken = "%s message%s" % (_WORDS.get(n, str(n)), "" if n == 1 else "s")
    _say("New mail came in: %s." % spoken, now, cfg, gap=True)
    return {"n": n, "total": total, "words": word}


def facts_line(level: str, now: float | None = None, cfg: dict | None = None) -> str:
    """For the next User-level turns: what the watch saw and a due round. '' for a guest, while any document is open, or when nothing is due."""
    if str(level or "") not in USER_LEVELS or _document_open():
        return ""
    cfg = cfg or config()
    now = time.time() if now is None else now
    out = ""
    with _LOCK:
        n, since, off = _STATE["new_n"], _STATE["since"], _STATE["round_offer"]
    if n and since and watch_permitted():
        out += (" New in the mailbox since %s: %d message%s, not read yet. If the User asks, list them with mail_list new=true; nothing was "
                "opened and nothing was sent." % (time.strftime("%H:%M", time.localtime(since)), n, "" if n == 1 else "s"))
    if off and now - off < cfg["round_window_minutes"] * 60.0:
        out += ROUND_FACTS
    return out


# ------------------------------------------------------------------------------------------------ the round's offer
def _offers_path() -> Path:
    return _h() / "tools" / "mail-round-offers.json"


def _offered() -> dict:
    try:
        d = json.loads(_offers_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _slots_due(now: float) -> list:
    """The round times of today that have come (and are not more than round_late_minutes old) and were not offered yet."""
    cfg = config()
    t = time.localtime(now)
    today = time.strftime("%Y-%m-%d", t)
    done = _offered().get(today, [])
    out = []
    for slot in cfg["round_times"]:
        try:
            if str(slot) == "start":
                hh, mm = _work_start(), 0
            else:
                hh, mm = (int(x) for x in str(slot).split(":", 1))
            at = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hh, mm, 0, 0, 0, -1))
        except (TypeError, ValueError):
            continue
        if at <= now < at + cfg["round_late_minutes"] * 60.0 and str(slot) not in done:
            out.append(str(slot))
    return out


def _maybe_offer_round(now: float, cfg: dict) -> None:
    if not round_permitted():
        return
    try:
        if _paused() is not None:
            return
        slots = _slots_due(now)
        if not slots:
            return
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        rec = {today: sorted(set(_offered().get(today, [])) | set(slots))}              # older days are dropped
        _tp()._write_private(_offers_path(), rec)
        _tp().round_offer(_h(), now, cfg["round_window_minutes"])
        with _LOCK:
            _STATE["round_offer"] = now
        _mc()._log("mail_round_offer", "offered", "-")
        _say(ROUND_OFFER_LINE, now, cfg, gap=False)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------------ the thread
def start(announce=None, screen=None, board=None, present=None, log=None) -> "threading.Thread | None":
    """The bridge's call at its start. One daemon thread that looks only with the User's stored yes (no yes = no login, ever).
    None when CRISSA_MAIL_WATCH=0 or Mail is switched off by its environment."""
    if _off(os.environ.get("CRISSA_MAIL_WATCH")) or _off(os.environ.get("CRISSA_MAIL_TOOL")):
        return None
    set_sinks(announce, screen, board, present)
    cfg = config()

    def body():
        while not _STOP.wait(cfg["tick_seconds"]):
            try:
                check_round()
                got = tick(cfg=cfg)
                if got and log:
                    log({"event": "mail_watch_new", "n": got["n"]})
            except Exception as e:  # noqa: BLE001
                if log:
                    log({"event": "mail_watch_error", "why": type(e).__name__})
    t = threading.Thread(target=body, name="mail-watch", daemon=True)
    with _LOCK:
        _STATE["thread"] = t
    t.start()
    return t
