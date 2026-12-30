"""REST THE FACE AND THE BRAIN FOR ONE DRAW (build 31; the Render scan's FAULT A: the page said a row "fits if the face
rests" and nothing rested the face; then it said "this page cannot step them down yet". This is the step-down).

On a Draw that does not fit, the Render page (lib/crissa_render_page.py, display/crissa-render.html) shows ONE key, "Rest
the face and the brain for this draw". A person's press:
  1. waits for the line on the air to end (the page's own wait);
  2. stops the drawn face, then the brain, EACH BY ITS OWN STOP ROAD (roads() below names them; nothing else is touched);
  3. waits until the card has the room the engine needs (the page's own fit check, read again);
  4. draws the one picture (the page's own job; its engine stops after it);
  5. starts the drawn face FIRST, waits until it says ready, then starts the brain LAST: a brain server takes its share of
     the card memory that is FREE when it starts (lib/crissa_brain_order.py), so the face must hold its part before the
     brain looks;
  6. says plainly on the page what did not come back, with a key "Bring them back" that tries again in the same order.
A stop that fails stops nothing further and what was stopped is brought back. A face that does not come back does NOT hold
the brain down: the brain is started all the same, so the agent can answer (on tiles), and the page says so.

THE SWITCH: CRISSA_RENDER_REST_FOR_DRAW = 0 (the shipped value: no key, no action, the page reads exactly as before) |
report (the key shows; a press says what it WOULD stop and start, writes one line to the render log, and stops nothing) |
1 (it acts). Only a person's press is taken: the agent's own tool is refused (it would stop the brain that is answering).

THE ROADS, IN ONE PLACE: roads(). Today:
  the drawn face  = the launcher's own piece `flashhead` (lib/crissa_procs.request: the same Stop and Start the Control
                    Panel's tile sends; in service mode that piece is the unit crissa-flashhead.service, and the launcher
                    stops and starts it, so its watch does not bring it back mid-draw);
  the brain       = the brain service the brain picker restarts (CRISSA_RENDER_REST_BRAIN_UNIT, default ops.service) when
                    that unit is installed AND running: `systemctl --user stop | start <unit>`;
                    else, when a brain answers at the agent's address on this computer, the brain's start file (<state
                    home>/brain-start.json, lib/crissa_brain_order.py): start = its
                    "command"; stop = its "stop" when one is named, else worked out from the start command when that is
                    `docker start NAME`, `podman start NAME` or `systemctl [--user] start UNIT` (the same words with
                    stop). A start command of any other shape with no "stop" named is a plain refusal that says what to
                    add. A brain on another computer holds nothing on this card: it is never touched.
THE SEAM: _brain_road() returns one pair {"stop": step, "start": step}. Where the brain-swap store (lib/crissa_brain_roads.py,
<state home>/brain-roads.json) holds a WHOLE start + stop pair for the brain answering now, that pair is the road (source
"roads", named in the view and the log); half a pair, or a brain that cannot be told, gives the road as built and one
line saying so. The store is only READ here; CRISSA_BRAIN_SWAP_ROAD=0 = not read at all (report or 1 = read).

THE RECORD: <state home>/render/rest.json (state resting | back | failed | report, what is still down, the words the page
shows). A player that restarts mid-rest leaves it saying "resting" under another run: the page then says so and offers
"Bring them back".

THE BELT: CRISSA_RENDER_REST_LIVE_ROADS=0 (the test suite sets it): the real world below names the roads but refuses to
walk any of them. Tests hand in their own world (a recording stand-in). Pure stdlib.
"""
from __future__ import annotations

import importlib
import json
import os
import shlex
import subprocess
import time
from pathlib import Path

import crissa_brain_order
import crissa_brain_roads
import crissa_procs

SWITCH_ENV = "CRISSA_RENDER_REST_FOR_DRAW"
LIVE_ENV = "CRISSA_RENDER_REST_LIVE_ROADS"
BRAIN_UNIT_ENV = "CRISSA_RENDER_REST_BRAIN_UNIT"
BRAIN_UNIT = "ops.service"                 # the brain picker's own unit name (a test holds the two together)
PANEL_BRAIN_MODULE = "crissa_panel_brain"
FACE_PIECE = "flashhead"
RECORD = "rest.json"
KEY_LABEL = "Rest the face and the brain for this draw"
BACK_LABEL = "Bring them back"
STOP_S = 60.0                              # one stop's limit
COMMAND_S = 180.0                          # a brain's start command (the start file's own limit)
PLAN_KEEP_S = 10.0                         # the page's poll reads the roads at most this often
_TRUE = ("1", "true", "yes", "on", "act")
_PLAN_KEPT: dict = {}


def _e(env=None):
    return os.environ if env is None else env


def mode(env=None) -> str:
    """'off' (the shipped value) | 'report' | 'act'."""
    e = _e(env)
    v = str(e.get(SWITCH_ENV, "0")).strip().lower()  # rest the face and the brain for one draw on the Render page: 0 (ships) = no key | report = the key says what it would do | 1 = it acts
    return "act" if v in _TRUE else ("report" if v == "report" else "off")


def live(env=None) -> bool:
    e = _e(env)
    v = str(e.get(LIVE_ENV, "1")).strip().lower()  # the belt for tests: 0 = the Render page's rest names its roads but never asks the launcher or runs a command
    return v not in ("0", "off", "false", "no")


def brain_unit(env=None) -> str:
    e = _e(env)
    u = str(e.get(BRAIN_UNIT_ENV, BRAIN_UNIT)).strip()  # the brain service the Render page's rest stops and starts when it is installed and running
    return u if u.endswith(".service") and "/" not in u else BRAIN_UNIT


def _secs(raw, default: float) -> float:
    try:
        return max(0.0, float(str(raw).strip()))
    except ValueError:
        return float(default)


def room_wait_s(env=None) -> float:
    e = _e(env)
    return _secs(e.get("CRISSA_RENDER_REST_ROOM_WAIT_S", "90"), 90.0)  # seconds the Render page's rest waits for the card to clear after the stops, before it gives up and brings both back


def face_wait_s(env=None) -> float:
    e = _e(env)
    return _secs(e.get("CRISSA_RENDER_REST_FACE_WAIT_S", "420"), 420.0)  # seconds the Render page's rest waits for the drawn face to start and say ready before the brain is started without it


def brain_wait_s(env=None) -> float:
    e = _e(env)
    return _secs(e.get("CRISSA_RENDER_REST_BRAIN_WAIT_S", "900"), 900.0)  # seconds the Render page's rest waits for the started brain to answer before the page says it has not


# ---- the world: everything a rest reads or touches, so a test hands in a stand-in -----------------------------------------
class World:
    """The real one. Reads are plain; every ACT (a launcher request, a command) is refused when the belt is on."""

    def __init__(self, home, env=None, card_free=None):
        self.home = Path(home)
        self.env = env
        self._card_free = card_free

    # reads
    def table(self) -> dict:
        return crissa_procs.load(self.home)

    def launcher_alive(self, tab: dict) -> tuple:
        return crissa_procs.launcher_alive(tab)

    def unit_file(self, unit: str) -> bool:
        e = os.environ if self.env is None else self.env
        first = Path(e.get("CRISSA_SYSTEMD_USER_DIR") or (Path.home() / ".config" / "systemd" / "user"))
        extra = e.get("CRISSA_SYSTEMD_EXTRA_DIRS")
        more = ["/etc/systemd/user", "/usr/lib/systemd/user"] if extra is None else [x for x in extra.split(os.pathsep) if x]
        return any((Path(d) / unit).is_file() for d in [first] + more)

    def unit_running(self, unit: str) -> bool:
        try:
            p = subprocess.run(["systemctl", "--user", "show", unit, "-p", "MainPID"], capture_output=True, text=True,  # noqa: S603,S607
                               timeout=8, check=False)
            return int((p.stdout or "").strip().split("=", 1)[-1] or 0) > 0
        except (OSError, ValueError, subprocess.SubprocessError):
            return False

    def brain_url(self) -> str:
        return crissa_brain_order.brain_url(self.home)

    def brain_answers(self, url: str) -> bool:
        return crissa_brain_order.brain_answers(url)

    def face_ready(self, url: str) -> bool:
        return crissa_brain_order.face_ready(url)

    def serving_keys(self):
        """The names the brain answering now may be stored under (the brain card's own reading), or None when it cannot be
        told. Reads only (GET, this computer); nothing is started or stopped."""
        try:
            # the brain card's own reading, loaded by name: the card belongs to the panel package, which this page does
            # not depend on (a kit without it simply has no stored pair to name, and the road as built stands)
            pb = importlib.import_module(PANEL_BRAIN_MODULE)
            sv = pb.serving_now(self.home)
            if not (sv and sv.get("answering")):
                return None
            keys, _label = pb._serving_keys(sv, pb.config(), pb.picker())
            return keys or None
        except Exception:  # noqa: BLE001  a read never breaks the page
            return None

    def card_free(self):
        return self._card_free() if self._card_free is not None else None

    def clock(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)

    # acts
    def request(self, piece: str, action: str) -> dict:
        if not live(self.env):
            return {"ok": False, "error": "fenced (%s=0): the launcher was not asked" % LIVE_ENV}
        return crissa_procs.request(self.home, piece, action)

    def report(self, piece: str, job: str) -> dict:
        return crissa_procs.report(self.home, piece, job)

    def run(self, argv: list, timeout: float) -> tuple:
        if not live(self.env):
            return 126, "fenced (%s=0): the command was not run" % LIVE_ENV
        try:
            p = subprocess.run(list(argv), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,  # noqa: S603
                               check=False)
        except FileNotFoundError:
            return 127, "the command was not found: %s" % argv[0]
        except subprocess.TimeoutExpired:
            return 124, "it did not finish in %d s" % int(timeout)
        except OSError as e:
            return 126, "it could not run: %s" % type(e).__name__
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()[-300:]


def world(home=None, env=None, card_free=None) -> World:
    """The world a press walks its roads in (a test replaces this)."""
    return World(home, env, card_free)


# ---- THE ROADS: the one place that names them -----------------------------------------------------------------------------
def _stop_from_start(argv: list) -> list:
    """The stop that undoes a start command of a known shape, else []."""
    a = [str(x) for x in argv]
    prog = os.path.basename(a[0]) if a else ""
    if prog in ("docker", "podman") and len(a) >= 3 and a[1] == "start":
        return [a[0], "stop"] + a[2:]
    if prog == "systemctl" and a.count("start") == 1 and len(a) >= 3:
        return ["stop" if x == "start" else x for x in a]
    return []


def _face_road(w: World, back: bool = False) -> tuple:
    """(road | None, note, problem). The launcher's own piece: the same Stop and Start the Control Panel sends. `back` =
    the road is wanted to START a face that is down (a bring-back with no kept plan)."""
    tab = w.table() or {}
    kid = (tab.get("children") or {}).get(FACE_PIECE) or {}
    if not kid:
        return None, "No drawn face runs on this computer, so there is none to rest.", ""
    if kid.get("state") != "running" and not back:
        return None, "The drawn face is not running now, so there is none to rest.", ""
    alive, why = w.launcher_alive(tab)
    if not alive:
        return None, "", "The drawn face cannot be asked to stop: %s." % (why or "the launcher is not running")
    unit = "crissa-%s.service" % FACE_PIECE
    return ({"what": "the drawn face", "port": kid.get("port"),
             "stop": {"kind": "launcher", "piece": FACE_PIECE, "action": "stop"},
             "start": {"kind": "launcher", "piece": FACE_PIECE, "action": "start"},
             "unit": unit, "how_stop": "the launcher's own Stop, as on the Control Panel",
             "how_start": "the launcher's own Start, as on the Control Panel"}, "", "")


def _brain_road_built(home, env, w: World, back: bool = False) -> tuple:
    """(road | None, note, problem). The road as built in b31 L6 (the service, else the start file): one stored pair {"stop", "start"} for the brain on this computer.
    `back` = wanted to START a brain that is down with no kept plan: the start file's command first, else the unit."""
    url = w.brain_url()
    if not url or not crissa_brain_order.is_local(url):
        return None, "The brain is not on this computer, so it holds nothing on this card and is not touched.", ""
    unit = brain_unit(env)
    by_unit = w.unit_file(unit) and (w.unit_running(unit) if not back
                                     else not crissa_brain_order.settings(home, env).get("command"))
    if by_unit:
        stop, start = ["systemctl", "--user", "stop", unit], ["systemctl", "--user", "start", unit]
        return ({"what": "the brain on this computer", "url": url, "from": "the brain service %s" % unit, "source": "service",
                 "stop": {"kind": "command", "argv": stop}, "start": {"kind": "command", "argv": start},
                 "how_stop": " ".join(stop), "how_start": " ".join(start)}, "", "")
    s = crissa_brain_order.settings(home, env)
    start = list(s.get("command") or [])
    named = crissa_brain_order._read(Path(home) / crissa_brain_order.CONFIG_FILE).get("stop")
    if isinstance(named, str):
        try:
            named = shlex.split(named)
        except ValueError:
            named = []
    stop = [str(x) for x in named] if isinstance(named, list) and named and all(isinstance(x, str) and x for x in named) else []
    src = "the brain's start file (%s)" % crissa_brain_order.CONFIG_FILE
    if start and not stop:
        stop = _stop_from_start(start)
        src += ", its stop worked out from the start command"
    if start and stop and not back and not w.brain_answers(url):
        # a brain that is not up now is not "rested": a press must not START, after the draw, a brain that was down before it
        return None, "No brain answers on this computer now, so there is none to rest.", ""
    if start and stop:
        return ({"what": "the brain on this computer", "url": url, "from": src, "source": "start file",
                 "stop": {"kind": "command", "argv": stop}, "start": {"kind": "command", "argv": start},
                 "how_stop": " ".join(stop), "how_start": " ".join(start)}, "", "")
    if start:
        return None, "", ("The brain's start command (%s) does not say how to stop it. Add \"stop\": [the command that "
                          "stops it] to %s in the state folder, and this key can rest the brain."
                          % (" ".join(start), crissa_brain_order.CONFIG_FILE))
    if w.brain_answers(url):
        return None, "", ("The brain on this computer was not started by anything this page can stop. Name its commands in "
                          "%s in the state folder (\"command\": how to start it, \"stop\": how to stop it), and this key "
                          "can rest the brain." % crissa_brain_order.CONFIG_FILE)
    return None, "No brain answers on this computer now, so there is none to rest.", ""


def _stored_road(home, env, w: World, back: bool) -> tuple:
    """(road | None, line). THE STORE (lib/crissa_brain_roads.py, b31 brain-swap): where it holds a WHOLE start + stop pair for
    the brain answering now, that pair is the road (source "roads"). `line` = one plain sentence when the store holds rows
    and yet gave no road (half a pair, a brain that cannot be told, nothing stored for it); "" when it is not read (the
    switch CRISSA_BRAIN_SWAP_ROAD is 0, a bring-back with no kept plan, no store file) or it gave the road. Only READS."""
    if back or crissa_brain_roads.mode(env) == "off":
        return None, ""
    store = crissa_brain_roads.load(home)
    if not store.get("brains"):
        return None, ""
    asked = getattr(w, "serving_keys", None)
    keys = asked() if callable(asked) else None
    name = crissa_brain_roads.STORE
    if not keys:
        # (b31 render-fixes 12-27) which brain answers cannot be told: the BOOT brain's stored pair is the road (the brain that
        # starts with the launcher), never the start file's fixed one. No boot pair = no road, and the line says why.
        bkey, brow = crissa_brain_roads.row_of(store, [store.get("boot")]) if store.get("boot") else (None, None)
        if brow is not None and brow["whole"]:
            return ({"what": "the brain on this computer", "url": w.brain_url(), "source": "roads",
                     "from": "the stored pair for %s (the boot brain) in %s" % (bkey, name),
                     "stop": {"kind": "command", "argv": list(brow["stop"])},
                     "start": {"kind": "command", "argv": list(brow["start"])},
                     "how_stop": crissa_brain_roads.show(brow["stop"]), "how_start": crissa_brain_roads.show(brow["start"])}), ""
        return None, ("%s stores start and stop commands, but which brain answers now cannot be told and no whole pair is stored "
                      "for the boot brain, so they are not used here." % name)
    key, row = crissa_brain_roads.row_of(store, keys)
    if row is None:
        return None, "%s stores nothing for the brain answering now (%s), so they are not used here." % (name, keys[-1])
    if not row["whole"]:
        has = "a start" if row["start"] else "a stop"
        lack = "stop" if row["start"] else "start"
        return None, ("%s stores only %s command for %s (no %s command), so it is not used here." % (name, has, key, lack))
    url = w.brain_url()
    return ({"what": "the brain on this computer", "url": url, "source": "roads",
             "from": "the stored pair for %s in %s" % (key, name),
             "stop": {"kind": "command", "argv": list(row["stop"])}, "start": {"kind": "command", "argv": list(row["start"])},
             "how_stop": crissa_brain_roads.show(row["stop"]), "how_start": crissa_brain_roads.show(row["start"])}), ""


def _brain_road(home, env, w: World, back: bool = False) -> tuple:
    """(road | None, note, problem). THE ONE SEAM: the store's whole pair for the brain answering now when there is one, else
    the road as built (_brain_road_built). A brain on another computer, or one that does not answer, is never touched
    whichever road it would be."""
    built, note, problem = _brain_road_built(home, env, w, back)
    url = w.brain_url()
    if not url or not crissa_brain_order.is_local(url):
        return built, note, problem
    road, line = _stored_road(home, env, w, back)
    if road is not None:
        if not w.brain_answers(url):
            return None, "No brain answers on this computer now, so there is none to rest.", ""
        return road, "", ""
    if line:
        # (b31 render-fixes 12-27) the store holds rows and refused: the start file's fixed road is NOT handed back (it may name
        # another brain than the one on the card). A refusal with the store's own line.
        return None, line, ""
    return built, note, problem


def roads(home, env=None, w: "World | None" = None, back: bool = False) -> dict:
    """THE ONE FUNCTION THAT NAMES THE ROADS. {"face": road | None, "brain": road | None, "face_note", "brain_note",
    "problem"}. A road = {"what", "stop": step, "start": step, "how_stop", "how_start"}; a step = {"kind": "launcher",
    "piece", "action"} or {"kind": "command", "argv"}. None with a note = nothing of that kind to rest here (not a fault);
    "problem" = one plain sentence why the key cannot be offered. Reads only: nothing is stopped or started by it. A press
    keeps the plan it stopped by in the record, and the bring-back walks THAT plan; `back` is for a bring-back whose record
    kept none."""
    w = w or world(home, env)
    face, fnote, fprob = _face_road(w, back)
    brain, bnote, bprob = _brain_road(home, env, w, back)
    problem = fprob or bprob
    if not problem and face is None and brain is None:
        problem = "Nothing of the agent's holds the card here that this page can rest: %s %s" % (fnote, bnote)
    return {"face": face, "brain": brain, "face_note": fnote, "brain_note": bnote, "problem": problem.strip()}


def roads_kept(home, env=None, w: "World | None" = None, now: float | None = None) -> dict:
    """roads() for the page's poll: kept PLAN_KEEP_S, so a view every few seconds does not read the units each time."""
    now = time.time() if now is None else now
    key = (str(home), mode(env), brain_unit(env), crissa_brain_roads.mode(env))
    got = _PLAN_KEPT.get(key)
    if got and now - got[0] < PLAN_KEEP_S:
        return got[1]
    plan = roads(home, env, w)
    _PLAN_KEPT[key] = (now, plan)
    return plan


# ---- the words ---------------------------------------------------------------------------------------------------------------
def _both(plan: dict) -> str:
    return " and ".join(x for x in ("the face" if plan.get("face") else "", "the brain" if plan.get("brain") else "") if x)


def hover(plan: dict, agent: str = "", engine: str = "") -> str:
    """The key's hover: what stops, by which road, and that it comes back after the draw."""
    who = agent or "the agent"
    eng = engine or "the engine"
    stops = []
    if plan.get("face"):
        stops.append("%s's drawn face (%s)" % (who, plan["face"]["how_stop"]))
    if plan.get("brain"):
        stops.append("the brain on this computer (%s)" % plan["brain"]["how_stop"])
    out = ["Stops, in this order: %s." % ", then ".join(stops), "Then %s draws one picture." % eng]
    if (plan.get("brain") or {}).get("source") == "roads":
        out.append("The brain's commands are the pair stored for it (%s)." % crissa_brain_roads.STORE)
    if (plan.get("brain") or {}).get("roads_line"):
        out.append(plan["brain"]["roads_line"])
    if plan.get("face") and plan.get("brain"):
        out.append("Then both come back by themselves: the face first, the brain last (%s), because a brain takes the "
                   "card memory that is free when it starts." % plan["brain"]["how_start"])
        out.append("Until both are back %s cannot answer, and speaks on tiles until the face is back. A brain can take "
                   "minutes to load." % who)
    elif plan.get("brain"):
        out.append("Then the brain comes back by itself (%s). Until it is back %s cannot answer. A brain can take minutes "
                   "to load. %s" % (plan["brain"]["how_start"], who, plan.get("face_note") or ""))
    else:
        out.append("Then the face comes back by itself. Until it is back %s speaks on tiles. %s"
                   % (who, plan.get("brain_note") or ""))
    return " ".join(x.strip() for x in out if x.strip())


def report_words(plan: dict, engine: str = "") -> str:
    """Report mode's one answer: what a press WOULD do, in order."""
    steps = []
    if plan.get("face"):
        steps.append("stop the drawn face (%s)" % plan["face"]["how_stop"])
    if plan.get("brain"):
        steps.append("stop the brain (%s)" % plan["brain"]["how_stop"])
    steps.append("draw one picture on %s" % (engine or "the engine"))
    if plan.get("face"):
        steps.append("start the drawn face and wait until it is ready (%s)" % plan["face"]["how_start"])
    if plan.get("brain"):
        steps.append("start the brain last (%s)" % plan["brain"]["how_start"])
    return "Report only (%s=report): this press would %s. Nothing was stopped." % (SWITCH_ENV, ", then ".join(steps))


# ---- walking a road ----------------------------------------------------------------------------------------------------------
def do(step: dict, w: World, limit_s: float) -> tuple:
    """One step of a road. (ok, the words that came back)."""
    if step.get("kind") == "launcher":
        got = w.request(step["piece"], step["action"]) or {}
        if not got.get("ok"):
            return False, str(got.get("error") or "the launcher did not take it")
        t0 = w.clock()
        while True:
            r = w.report(step["piece"], got.get("job") or "") or {}
            if r.get("state") == "done":
                return bool(r.get("ok")), str(r.get("note") or "")
            if w.clock() - t0 >= limit_s:
                return False, "the launcher did not answer in %d s" % int(limit_s)
            w.sleep(0.5)
    code, out = w.run(list(step.get("argv") or []), limit_s)
    return code == 0, (out if code == 0 else "it ended with %s: %s" % (code, out or "no words"))


def _tag(road: dict) -> str:
    """The log's mark of where a road came from: the unit, or [roads] for the store's pair."""
    if road.get("unit"):
        return " [%s]" % road["unit"]
    return " [roads]" if road.get("source") == "roads" else ""


def stop_all(plan: dict, w: World, say=None, phase=None, down: "list | None" = None) -> dict:
    """The face, then the brain. {"ok", "down": [what this stopped], "words"}. The first stop that fails ends it: nothing
    further is stopped (the caller brings back what is in "down"; a list handed in is filled as each stop lands, so a
    fault mid-way still leaves the caller knowing what is down)."""
    say = say or (lambda _l: None)
    phase = phase or (lambda _w, _d: None)
    down = [] if down is None else down
    for what, label in (("face", "the drawn face"), ("brain", "the brain")):
        road = plan.get(what)
        if not road:
            continue
        if road.get("roads_line"):
            say("rest: %s" % road["roads_line"])
        phase("Stopping %s." % label, down + [what])         # written BEFORE the stop: a player that dies here still knows
        ok, words = do(road["stop"], w, STOP_S)
        say("rest: stop %s by %s%s: %s%s" % (what, road["how_stop"], _tag(road),
                                             "ok" if ok else "FAILED", (" (%s)" % words) if words else ""))
        if not ok:
            return {"ok": False, "down": down,
                    "words": "%s did not stop (%s): %s. Nothing was drawn." % (label[0].upper() + label[1:], road["how_stop"], words)}
        down.append(what)
    return {"ok": True, "down": down, "words": ""}


def wait_room(fits, w: World, limit_s: float, poll_s: float = 2.0) -> tuple:
    """Wait until the card has the room (fits(free) says so). (ok, the last free figure)."""
    t0 = w.clock()
    while True:
        free = w.card_free()
        if fits(free):
            return True, free
        if w.clock() - t0 >= limit_s:
            return False, free
        w.sleep(poll_s)


def bring_back(plan: dict, down: list, w: World, env=None, say=None, phase=None, face_back=None) -> dict:
    """The drawn face FIRST (started, then waited for until it says ready), the brain LAST. {"ok", "down": [what is still
    down], "words": one plain line}. A face that does not come back does not hold the brain down. `face_back()` is called
    once the face part is over (back or not), before the brain is started."""
    say = say or (lambda _l: None)
    phase = phase or (lambda _w, _d: None)
    left = [x for x in ("face", "brain") if x in (down or [])]
    bad = []
    if not left:
        if face_back is not None:
            face_back()
        return {"ok": True, "down": [], "words": ""}
    if "face" in left and plan.get("face"):
        road = plan["face"]
        phase("Bringing the drawn face back.", left)
        t0 = w.clock()
        limit = face_wait_s(env)
        ok, words = do(road["start"], w, limit)
        if ok and road.get("port"):
            url = "http://127.0.0.1:%s" % road["port"]
            while not w.face_ready(url):
                if w.clock() - t0 >= limit:
                    ok, words = False, "it was started but did not say ready in %d s" % int(limit)
                    break
                w.sleep(2.0)
        say("rest: start face by %s: %s%s" % (road["how_start"], "ok" if ok else "FAILED", (" (%s)" % words) if words else ""))
        if ok:
            left.remove("face")
        else:
            bad.append("The drawn face did not come back: %s." % (words or "no reason was given").rstrip("."))
    elif "face" in left:
        bad.append("The drawn face is down and this page has no road to start it: start it from the Control Panel.")
    if face_back is not None:
        face_back()
    if "brain" in left and plan.get("brain"):
        road = plan["brain"]
        phase("Bringing the brain back. A brain can take minutes to load.", left)
        if w.brain_answers(road.get("url") or ""):
            say("rest: the brain already answers; its start command was not run")
            left.remove("brain")
        else:
            ok, words = do(road["start"], w, COMMAND_S)
            say("rest: start brain by %s%s: %s%s" % (road["how_start"], _tag(road), "ok" if ok else "FAILED", (" (%s)" % words) if words else ""))
            if not ok:
                bad.append("The brain did not come back: its start command (%s) failed: %s." % (road["how_start"], words.rstrip(".")))
            else:
                t0 = w.clock()
                limit = brain_wait_s(env)
                while not w.brain_answers(road.get("url") or ""):
                    if w.clock() - t0 >= limit:
                        ok = False
                        break
                    w.sleep(3.0)
                if ok:
                    left.remove("brain")
                else:
                    say("rest: the brain was started but has not answered in %d s" % int(limit))
                    bad.append("The brain was started (%s) but has not answered after %d s; it may still be loading."
                               % (road["how_start"], int(limit)))
    elif "brain" in left:
        bad.append("The brain is down and this page has no road to start it.")
    if not left:
        was = [x for x in ("face", "brain") if x in (down or [])]
        return {"ok": True, "down": [], "words": {("face",): "The drawn face is back.", ("brain",): "The brain is back."}.get(
            tuple(was), "The drawn face and the brain are back.")}
    if "face" in left and "brain" not in left and "brain" in (down or []):
        bad.append("The brain was started without the face, so the agent can answer and speaks on tiles.")
    return {"ok": False, "down": left, "words": " ".join(bad + ["Press %s to try again." % BACK_LABEL])}


# ---- the record ----------------------------------------------------------------------------------------------------------------
def _file(render_folder) -> Path:
    return Path(render_folder) / RECORD


def read_record(home, folder=None) -> dict:
    try:
        d = json.loads(_file(folder or Path(home) / "render").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def write_record(home, rec: dict, folder=None) -> dict:
    f = _file(folder or Path(home) / "render")
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dict(rec, at=time.time()), indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass
    return rec
