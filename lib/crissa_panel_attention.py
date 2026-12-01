"""The Control Panel's attention rule: which tiles ASK FOR A HAND, and which areas they sit in.

The User 2026-11-09 (crissa-c5's plan, landed by crissa-b8): the master lamp read "38 UNITS DOWN" over sixty
lines of names, and almost all of them were house oneshots, timers between runs and units disabled on purpose. The lamp
now counts only what asks for a hand. A tile asks when:

  - systemd says it FAILED;
  - it is up but restarting in a loop (3+ restarts, this run younger than the panel's steady time);
  - it should be running and is not: a service (not a oneshot) tied (PartOf / BindsTo) to a unit that is running now -
    the kit's own units are static and tied to the launcher, so "enabled" alone is not enough - or one that is enabled,
    unless it ran, exited 0 by itself and no Restart= rule would run it again (a watcher that stops itself);
    a timer that is enabled and not waiting;
  - an add-on's report tile is bad or has gone stale;
  - a launcher lane or piece reads bad (a lost device, a lane that stopped).

Everything else is quiet, and says why: parked by a choice, held in standby, between runs, off (disabled), not
installed, removed. A red the house already knows (lib/known_red) reads KNOWN, amber, with its note.

Areas (level 1 of the drill-down) are a table in config (`areas`, config/crissa-panel.json), never in code. A row
lands in the first area whose unit globs match it, else the first whose sections or add-on match, else "Also running".
An area with a `switch` is withheld from the page while that setting is off (the Krew tiles: `show_krew`).

Pure: no systemd calls, no files. The server and the tests read it; the house page carries the same rule
in its own script (the 10-28 two-pages rule). Kills: CRISSA_PANEL_ATTENTION=0 (the old down/warn count),
CRISSA_PANEL_DRILL=0 (no areas; the flat sections).
"""
from __future__ import annotations

import fnmatch
import os
import re

EXPECTED_FILE_STATES = ("enabled", "enabled-runtime", "linked", "linked-runtime", "alias")
RUNNING = ("active", "up", "activating", "reloading", "running")
BOUNCE_AT = 3
ALSO = {"id": "also", "title": "Also running"}
ELSEWHERE = {"id": "elsewhere", "title": "Not on this computer"}


def _on(name: str, env=None, default: str = "1") -> bool:
    e = os.environ if env is None else env
    return str(e.get(name, default)).strip().lower() not in ("0", "off", "false", "no", "")


def attention_on(env=None) -> bool:
    return _on("CRISSA_PANEL_ATTENTION", env)


def drill_on(env=None) -> bool:
    return _on("CRISSA_PANEL_DRILL", env)


def _names(v) -> list:
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if x]
    return [x for x in str(v or "").split() if x]


def tied_to_running(row: dict, running_units=()) -> bool:
    live = set(running_units or ())
    return any(p in live for p in _names(row.get("part_of")) + _names(row.get("binds_to")))


def finished_on_its_own(row: dict) -> bool:
    """It ran, exited cleanly by itself, and no Restart= rule would run it again: a watcher that stops itself, a probe
    with an end date. (A unit tied to the running launcher is never this: the launcher keeps it.)"""
    return (str(row.get("result") or "") == "success" and str(row.get("exit_status") or "0") in ("0", "")
            and str(row.get("restart_rule") or "no") not in ("always", "on-success"))


def expected(row: dict, running_units=()) -> bool:
    """Should this unit be running now? Pure: `running_units` = full unit names active now."""
    unit = str(row.get("unit") or "")
    fs = str(row.get("file_state") or "")
    if unit.endswith(".timer"):
        return fs in EXPECTED_FILE_STATES
    if unit.endswith((".path", ".socket")):
        return fs in EXPECTED_FILE_STATES
    if str(row.get("stype") or "") == "oneshot":
        return False
    if tied_to_running(row, running_units):
        return True
    return fs in EXPECTED_FILE_STATES and not finished_on_its_own(row)


def verdict(row: dict, running_units=(), known: dict | None = None) -> "tuple[str, str]":
    """('ask' | 'known' | 'run' | 'quiet' | 'parked' | 'skip', why in plain words)."""
    r = row or {}
    if r.get("link") or r.get("blank"):
        return "skip", ""
    unit = str(r.get("unit") or "")
    note = str(r.get("note") or "")
    health = str(r.get("health") or "")
    active = str(r.get("active") or "")
    if r.get("report"):                              # an add-on's own report file
        if health == "bad":
            return "ask", note or "its report says something is wrong"
        return ("run", note) if health == "ok" else ("quiet", note or "no report yet")
    if r.get("removed"):
        return "quiet", "removed from this computer"
    known = known or {}
    if unit in known and health != "ok":
        return "known", known[unit]
    if r.get("parked") or r.get("standby"):
        return "parked", note or "parked by a choice"
    if not active and not r.get("scope"):            # a row with no systemd word at all: its health is all there is
        return ("ask", note or "it reads down") if health == "bad" else (("run", "") if health == "ok" else
                                                                          ("quiet", note))
    if active == "failed":
        return "ask", note or "it failed"
    restarts = int(r.get("restarts") or 0)
    if active in RUNNING:
        if health == "warn" and restarts >= BOUNCE_AT:
            return "ask", note or f"restarting in a loop ({restarts} restarts)"
        if r.get("scope") in ("launcher", "info") and health == "bad":
            return "ask", note or "the launcher says it is down"
        return "run", ""
    if r.get("scope") in ("launcher", "info"):       # a launcher lane or piece, or an info row: its own word
        if health == "bad":
            return "ask", note or "the launcher says it is down"
        return "quiet", note or "not running now"
    if active == "not-found":
        return "quiet", "not installed on this computer"
    if active == "unknown":
        return "quiet", note or "state unknown"
    if expected(r, running_units):
        return "ask", "stopped, and it should be running" + (f" ({note})" if note else "")
    if unit.endswith(".timer"):
        return "quiet", "timer off"
    if str(r.get("stype") or "") == "oneshot":
        return "quiet", "a job that runs and stops; between runs"
    if str(r.get("file_state") or "") in EXPECTED_FILE_STATES and finished_on_its_own(r):
        # a watcher that stopped itself and a hand's `systemctl stop` read the same to systemd (Result=success,
        # status 0): said plainly, and drawn first in the quiet band so a hand-stop is one glance away
        return "quiet", "stopped (exit 0); nothing restarts it"
    return "quiet", "off - not set to start"


def asks_of(rows: list, voices: list | None = None, running_units=(), known: dict | None = None) -> dict:
    """The lamp: the asks by name, the known reds, how many are parked / quiet / running. Marks each row's `attn`
    and `attn_why` in place so the page bands its tiles the same way."""
    asks, knowns, parked, quiet, run, total = [], [], 0, 0, 0, 0
    for r in rows or []:
        v, why = verdict(r, running_units, known)
        r["attn"], r["attn_why"] = v, plain(why)          # the tile's line too; the whole note stays in the drawer
        if v == "skip":
            continue
        total += 0 if r.get("report") else 1          # a report tile is the add-on's word, not a unit (as before)
        name = str(r.get("label") or r.get("unit") or "?").split(" - ")[0]
        if v == "ask":
            asks.append({"name": name, "unit": r.get("unit") or "", "why": plain(why), "area": r.get("area") or ""})
        elif v == "known":
            knowns.append({"name": name, "unit": r.get("unit") or "", "why": plain(why), "area": r.get("area") or ""})
        elif v == "parked":
            parked += 1
        elif v == "quiet":
            quiet += 1
        else:
            run += 1
    asks = fold_cause(fold_children(asks))
    knowns = fold_children(knowns)
    head = next((a for a in asks if a.get("folded")), None)
    if head:                                           # the chips say the same: these wait, they do not ask
        waiting = set(head["folded"])
        for r in rows or []:
            if r.get("unit") in waiting and r.get("attn") == "ask":
                r["waits_on"] = head["name"]
    for t in voices or []:
        if t.get("blank") or not t.get("unit"):
            continue
        total += 1
        st = str(t.get("state") or "")
        if st == "bad":
            asks.append({"name": str(t.get("label") or t.get("id")), "unit": t.get("unit"), "why": t.get("note") or "",
                         "area": "her"})
        elif st == "ok":
            run += 1
        else:
            quiet += 1
    return {"word": lamp_word(len(asks)), "asks": asks, "known": knowns, "parked": parked, "quiet": quiet,
            "running": run, "total": total}


def child_of(unit: str) -> str:
    """One launcher child has up to three tiles (CP-AUDIT-20261026): its unit crissa-<x> / crissa-<x>, its lane:<x> and
    its proc:<x>. They are one thing to the lamp."""
    u = str(unit or "")
    for pre in ("lane:", "proc:"):
        if u.startswith(pre):
            return u[len(pre):]
    u = u[:-8] if u.endswith(".service") else u
    for pre in ("crissa-", "crissa-"):
        if u.startswith(pre):
            return u[len(pre):]
    return u


def fold_children(items: list) -> list:
    """The first tile of each child stays (systemd's unit row comes before the lane rows), with the others' reasons."""
    out, seen = [], {}
    for it in items:
        k = child_of(it.get("unit"))
        if k in seen:
            first = seen[k]
            if it.get("why") and it["why"] not in first["why"]:
                first["why"] = (first["why"] + " · " + it["why"]).strip(" ·")
            continue
        it = dict(it)
        seen[k] = it
        out.append(it)
    return out


LAUNCHED = ("lane:", "proc:")
COMMAND = re.compile(r"\b(python3?|systemctl|sudo|bash|sh)\s+\S")


def plain(why: str) -> str:
    """The lamp's line in his words (the User 11-09: not a coder): a trailing " - <do this>: <command>" is left to the
    drawer, where the tile's whole note is."""
    w = str(why or "")
    i = w.rfind(" - ")
    if i > 0 and COMMAND.search(w[i:]):
        return w[:i].strip()
    return w


def fold_cause(asks: list) -> list:
    """ONE CAUSE, ONE HAND (crissa-c5's review, 2026-11-09): the day the launcher stops, every lane and piece it
    runs reads down too. The lamp counts the hands he must lend, so they fold under the launcher's ask; their tiles stay
    red in their areas."""
    head = next((a for a in asks if a.get("unit") == "launcher"), None)
    if head is None:
        return asks
    waiting = [a for a in asks if str(a.get("unit") or "").startswith(LAUNCHED)]
    if not waiting:
        return asks
    head["why"] = (head.get("why") or "") + f" · {len(waiting)} {'lane waits' if len(waiting) == 1 else 'lanes wait'} on it"
    head["folded"] = [a.get("unit") for a in waiting]
    return [a for a in asks if a not in waiting]


def lamp_word(n: int) -> str:
    return "All quiet" if n <= 0 else ("1 needs a hand" if n == 1 else f"{n} need a hand")


# ---- areas ---------------------------------------------------------------------------------------------------------

def _match(globs, *names) -> bool:
    return any(fnmatch.fnmatchcase(n, g) for g in globs or [] for n in names if n)


def area_of(row: dict, areas: list) -> str:
    unit = str(row.get("unit") or "")
    bare = unit[:-8] if unit.endswith(".service") else unit
    for a in areas:
        if _match(a.get("units"), unit, bare):
            return a["id"]
    for a in areas:
        if row.get("section") and row.get("section") in (a.get("sections") or []):
            return a["id"]
    for a in areas:
        if a.get("addon") and row.get("addon") == a.get("addon"):
            return a["id"]
    return ALSO["id"]


def setting_on(area: dict, settings: dict) -> bool:
    sw = area.get("switch")
    return True if not sw else bool((settings or {}).get(sw))


def place(rows: list, areas: list, settings: dict) -> "tuple[list, dict]":
    """Each row gains `area`; rows of an area whose switch is off are withheld. Returns (shown rows, {area: n withheld})."""
    shown, held = [], {}
    by_id = {a["id"]: a for a in areas}
    for r in rows or []:
        aid = area_of(r, areas)
        r["area"] = aid
        a = by_id.get(aid)
        if a is not None and not setting_on(a, settings):
            held[aid] = held.get(aid, 0) + 1
            continue
        shown.append(r)
    return shown, held


RANK = {"ask": 3, "known": 2, "run": 1, "quiet": 0, "parked": 0, "skip": -1}


def area_view(rows: list, areas: list, settings: dict, held: dict, unavailable: list | None = None,
              absent=()) -> list:
    """The area chips, in the table's order, then "Also running" (only when something landed there), then "Not on this
    computer" (only when the capability list names something). lamp = worst of its rows: r ask / a known / g running /
    o quiet."""
    out = []
    ids = [a["id"] for a in areas] + [ALSO["id"]]
    titles = dict({a["id"]: a.get("title") or a["id"] for a in areas}, **{ALSO["id"]: ALSO["title"]})
    by_id = {a["id"]: a for a in areas}
    for aid in ids:
        mine = [r for r in rows if r.get("area") == aid and r.get("attn") != "skip"]
        a = by_id.get(aid) or {}
        if aid == ALSO["id"] and not mine:
            continue
        worst = max([RANK.get(r.get("attn"), 0) for r in mine] or [0])
        lamp = {3: "r", 2: "a", 1: "g"}.get(worst, "o")
        waits = [r for r in mine if r.get("waits_on")]
        v = {"id": aid, "title": titles[aid], "count": len(mine),
             "asks": sum(1 for r in mine if r.get("attn") == "ask" and not r.get("waits_on")),
             "waits": len(waits), "waits_on": waits[0]["waits_on"] if waits else "",
             "quiet": sum(1 for r in mine if r.get("attn") in ("quiet", "parked")), "lamp": lamp}
        if a.get("switch"):
            v.update(switch=a["switch"], shown=setting_on(a, settings), held=int(held.get(aid, 0)))
            if not v["shown"]:
                v["lamp"] = "o"
        if a.get("addon") and a["addon"] in set(absent or ()) and not mine and not v.get("held"):
            v.update(absent=True, lamp="o")              # the add-on is not on this computer: greyed, said, never red
        if a.get("studio"):
            v["studio"] = True
        out.append(v)
    if unavailable:
        out.append({"id": ELSEWHERE["id"], "title": ELSEWHERE["title"], "count": len(unavailable), "asks": 0,
                    "quiet": len(unavailable), "lamp": "o", "elsewhere": True})
    return out
