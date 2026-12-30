"""RENDER WITH CRISSA, the smallest first version (build 26; design share DESIGN-20261205-render-with-crissa.md, the mock
he passed RENDER-MOCK-20261205.html).

A page of its own (/render, display/crissa-render.html) where she makes pictures and he watches every version, edits
the prompt with her, critiques (Keep / Again / Change) and picks from samples. Pictures only. This file is the page's
state and rules; the player serves it (house-conductor.py: GET /render, GET/POST /v1/render, GET /v1/render/img/<n>,
POST /v1/render/presence) and her tool `render` (modules/ear/crissa_bridge/render_call.py) posts to the same route.

ENGINES: config/crissa-render-engines.json, grouped light / heavy, each with the card memory it takes. A stranger's
install shows the openly licensed rows only; house-only and evaluation-only rows need CRISSA_RENDER_HOUSE_ENGINES=1.
The card check marks each row: fits now / fits with her face on tiles / needs her brain off the card (no card: every
card row greyed). One engine at a time; while a job draws her face is on tiles (the state and the words only here).
In this version only the STUB engine draws (numbered placeholder pictures, no card; CRISSA_RENDER_STUB=1): every real
engine answers "not wired here yet", so nothing on the card is started by this page. The real-engine run is owed a card
window.

ONE PRESENCE (his words 2026-12-05: "I'd like to control her presence to one render at a time to preserve the
anthropomorhitic vector"; 06:3x: "keep her in smaller window tucked under player ... not adjustable but attached to the
player similar to init screen for Lila but maybe much smaller"): the page tells the player its state (open / full /
left) every BEAT_S; with no beat for STALE_S it counts as left (a killed page). While it is FULL her picture is in the
page's own small fixed box under the viewer and nowhere else: the Qt glass goes BLACK and HIDES her floating window; a
browser Wall goes BLACK. Leaving Render puts the Wall back as it was.

ALONE IN THE DARK (the design's answer 4): with the page not open her tool asks once per player session before it
makes pictures on its own, and keeps a daily limit (CRISSA_RENDER_DAILY, default 20).

THE FIRST REAL ENGINE (12-05, crissa-28's builder; share REPORT-20261205-b26-render-engine.md): a row of kind
"comfy" (Qwen image, config/crissa-render-workflows/qwen-image-2512.json) draws through lib/crissa_render_comfy.py with
CRISSA_RENDER_COMFY=1 and a runner set: the card check first (fits = free >= need + headroom; nothing starts otherwise),
then ComfyUI is started for the one job on a thread, the pictures land as versions, and ComfyUI is stopped. A row marked
beside_her fits beside her drawn head: her face stays as it is (no tiles for that job). A failed job leaves one line in
the page's error. A job left by an earlier player run is cleared.

HER CREATIVE BRIEFS (CRISSA_RENDER_CREATIVE=1, default off): a brief her `creative` tool filed lands in the page's inbox,
by POST action "file" (render_call.file_brief) or as a job file in <state home>/creative/jobs/ (his own creative tool
writes those); "use" makes the next version from it with the engine in use.

THE CARD IS DRAWING: HER LINES ARE TILES, WHOLE (95's ruling 12-05, his live kit 12:56: a Qwen image job on the card
while she spoke a 20 s line; the drawn head fell behind, held 2.8 s and was let go, so that line was drawn then tiles:
a MIXED line). CRISSA_RENDER_FACE_HOLD=1 (default off = today): a real engine's job waits for the line on the air or in
hand to end (ON_AIR, the player's own answer; at most CRISSA_RENDER_FACE_HOLD_WAIT_S, 20) and then sets the FACE HOLD
(<state home>/render/face-hold.json: its pid, its player run, a deadline) until its engine has exited; the drawn head's
slot reads it once as each line opens (lib/flashhead_live card_held_fn) and leaves that line to the tiles whole. Every
row then counts as not beside her for speech (the fit check is kept), and its hover says so with the agent's name.

THE RUNNER PULL (item 2 of share PLAN-20261205-render-included-in-26.md; CRISSA_RENDER_RUNNER_PULL=1, default off):
with no runner set, a comfy row whose runner is not on this computer carries "runner": {state, words, hover, licence,
tick} (lib/crissa_render_runner.status) and its key reads "Runner missing" with a Pull key behind a licence tick; POST
action "runner" {"tick": true} starts the pull on its own thread (ComfyUI fetched from its own project, GPL-3.0, never
shipped); the row then says "Pulling 1/3: code" ... and "Runner ready". Off = the row as before.
With CRISSA_RENDER_PULL on as well a row is wired only when BOTH are there: the runner (a hand-set
CRISSA_RENDER_COMFY_RUNNER always wins; else render.json's "runner", which the runner install writes; else the pulled
one) and its files; "why" names the runner first, then the files. Each switch stands alone; all off = as before.

UPDATES (build 27, lib/crissa_render_updates.py): the view carries "updates", one row per open-source program the page can
update (today ComfyUI): installed (the copy already on this computer), the newest vMAJOR.MINOR.PATCH tag of its repo
(cached 6 hours; never read per poll), upgrade / mark / words. POST action "update" {"id"} fetches, clones and starts
nothing: it answers ok false and one sentence (the latest tag; the kit's tested install is still the pin).

REST THE FACE AND THE BRAIN FOR ONE DRAW (build 31; lib/crissa_render_rest.py; CRISSA_RENDER_REST_FOR_DRAW = 0, the
shipped value | report | 1): on a Draw that does not fit the page shows ONE key. A person's press (action "rest_draw")
stops the drawn face, then the brain, each by its own road, draws the one picture, then starts the face first and the
brain LAST; the job holds the page until both are back; what did not come back is said in the view's "rest" block, with
the key "Bring them back" (action "rest_back"). 0 = no key, no action, no "rest" in the view or on a row: as before.

Switch: CRISSA_RENDER_PAGE=1 (default off: no button, no tool, no route answers). Pure stdlib.
"""
from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

import crissa_item_update
import crissa_render_comfy
import crissa_render_newest
import crissa_render_pull
import crissa_render_rest
import crissa_render_runner
import crissa_render_updates

ROOT = Path(__file__).resolve().parent.parent
ENGINES_FILE = ROOT / "config" / "crissa-render-engines.json"
ACTIONS = ("make", "again", "change", "keep", "pick", "engine", "brief", "arm", "file", "use", "pull", "runner", "update", "check_updates", "go_back", "clear_lock", "dismiss_rollback", "newest_runner", "rest_draw", "rest_back")
STATES = ("open", "full", "left")
BEAT_S = 2.0
STALE_S = 6.0
SAMPLES = 4
STRIP_MAX = 60
BRIEF_MAX = 1200
_LOCK = threading.Lock()
SESSION = str(int(time.time()))          # one player run = one session (the ask-once rule)
INBOX_MAX = 20


_now = time.time                          # the job's clock and sleep (tests put fake ones here)
_sleep = time.sleep
ON_AIR = None                             # set by the player: () -> '' or why a line is on the air or in hand
HOLD_FILE = "face-hold.json"


def SPAWN(fn):                            # a real engine's job runs on its own thread (tests run it at once)
    threading.Thread(target=fn, name="render-job", daemon=True).start()


def _flag(name, env=None, default="0") -> str:
    e = os.environ if env is None else env
    return str(e.get(name, default)).strip().lower()


def on(env=None) -> bool:
    return _flag("CRISSA_RENDER_PAGE", env) in ("1", "true", "yes", "on")


def stub_on(env=None) -> bool:
    return _flag("CRISSA_RENDER_STUB", env) in ("1", "true", "yes", "on")


def creative_on(env=None) -> bool:
    return _flag("CRISSA_RENDER_CREATIVE", env) in ("1", "true", "yes", "on")


def face_hold_on(env=None) -> bool:
    return _flag("CRISSA_RENDER_FACE_HOLD", env) in ("1", "true", "yes", "on")


def face_hold_wait_s(env=None) -> float:
    try:
        return max(0.0, float(_flag("CRISSA_RENDER_FACE_HOLD_WAIT_S", env, "20")))
    except ValueError:
        return 20.0


def face_chip_honest(env=None) -> bool:
    """b31 J13 A (kill switch CRISSA_RENDER_FACE_CHIP_HONEST, default on): nothing on this page can rest the drawn face yet, so
    a row that only fits 'if the face rests' is not offered as a press. Off: the old promise."""
    return _flag("CRISSA_RENDER_FACE_CHIP_HONEST", env, "1") in ("1", "true", "yes", "on")


def house_engines_on(env=None) -> bool:
    return _flag("CRISSA_RENDER_HOUSE_ENGINES", env) in ("1", "true", "yes", "on")


def daily_limit(env=None) -> int:
    try:
        return max(0, int(_flag("CRISSA_RENDER_DAILY", env, "20")))
    except ValueError:
        return 20


def home() -> Path:
    try:
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def folder(h=None) -> Path:
    return Path(h or home()) / "render"


# ---- engines and the card ------------------------------------------------------------------------------------------
def card_free_gib(run=subprocess.run) -> float | None:
    """Free memory on the first graphics card in GiB; None = no card (or no nvidia-smi)."""
    if not shutil.which("nvidia-smi") and run is subprocess.run:
        return None
    try:
        p = run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5)
        return round(float((p.stdout or "").splitlines()[0].strip()) / 1024.0, 1)
    except Exception:  # noqa: BLE001
        return None


def face_gib(env=None) -> float:
    """What her drawn face gives back when it steps down to tiles (the fit-if-her-face-steps-down mark)."""
    try:
        return float(_flag("CRISSA_RENDER_FACE_GIB", env, "13"))
    except ValueError:
        return 13.0


def _engine_file(path=None) -> dict:
    try:
        return json.loads(Path(path or ENGINES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"groups": [], "engines": []}


# TILES WHILE A JOB RUNS (his words 12-05 06:3x; design share DESIGN-20261205-render-with-crissa.md, ADDED 06:35): one
# engine at a time; while a job draws, her face is on tiles (the painter runs on the processor), switched between her
# lines, never inside one; the drawn head returns when the job ends. In this version only the state and the words: the
# stub starts nothing on the card, and the switch itself is owed with the real-engine wiring (a card window).
TILES_WORDS = "While it draws, the agent's face is on tiles; the drawn head comes back when it ends."
TILES_WORDS_HOLD = "While it draws, %s talks on tiles; the drawn face comes back after."


def _agent_name() -> str:
    try:
        import crissa_home
        return " ".join(str(crissa_home.her_name() or "").split())[:40]
    except Exception:  # noqa: BLE001
        return ""


def tiles_words(env=None) -> str:
    """The engine card's words for the job's face. Switch off: TILES_WORDS as before. On: the worn agent's name (the
    agent when unknown), never 'her'."""
    if not face_hold_on(env):
        return TILES_WORDS
    return TILES_WORDS_HOLD % (_agent_name() or "the agent")
JOB_FACE = "tiles for this job"
RENDER_HEADROOM_GIB = 4.0      # the engine file's headroom_gib wins: fits = free >= need + headroom (all three marks)


def runner_state(h=None, env=None) -> dict | None:
    """The runner's state for a comfy row (CRISSA_RENDER_RUNNER_PULL), or None when the runner block does not apply: the
    switch off, comfy off, or a runner set by hand in CRISSA_RENDER_COMFY_RUNNER (it always wins). render.json's
    "runner" (the runner install writes it; his own setting may name another) counts as ready when the file is there."""
    if not (crissa_render_comfy.on(env) and crissa_render_runner.on(env)) \
            or crissa_render_comfy._get("CRISSA_RENDER_COMFY_RUNNER", env):
        return None
    st = crissa_render_runner.status(h)
    if st["state"] == "ready":
        return st
    run = str(crissa_render_pull.setting(h).get("runner") or "").strip()
    if run and Path(run).is_file():
        return dict(st, state="ready", words="Runner ready",
                    hover="The runner named in render.json: %s. %s" % (run, st.get("licence") or ""))
    return st


def comfy_env(h=None, env=None) -> dict:
    """The env a comfy row is checked and its job run with. CRISSA_RENDER_PULL: the setting's runner + models
    (crissa_render_pull.comfy_env). CRISSA_RENDER_RUNNER_PULL with no hand-set runner: render.json's runner, else the
    pulled one, with the card lock its runner.json was built with (unless CRISSA_RENDER_COMFY_LOCK is set). Switches
    off: the env as is."""
    e = crissa_render_pull.comfy_env(h, env) if crissa_render_pull.on(env) else env
    if not crissa_render_runner.on(env) or crissa_render_comfy._get("CRISSA_RENDER_COMFY_RUNNER", env):
        return e
    e = dict(os.environ if e is None else e)
    run = str(e.get("CRISSA_RENDER_COMFY_RUNNER") or "").strip()
    if not run:
        got = str(crissa_render_pull.setting(h).get("runner") or "").strip()
        run = got if got and Path(got).is_file() else crissa_render_runner.script(h)
    if not run:
        return e
    e["CRISSA_RENDER_COMFY_RUNNER"] = run
    if not str(e.get("CRISSA_RENDER_COMFY_LOCK") or "").strip():
        try:
            lock = str(json.loads((Path(run).parent / "runner.json").read_text(encoding="utf-8")).get("card_lock") or "")
        except (OSError, ValueError, AttributeError):
            lock = ""
        if lock:
            e["CRISSA_RENDER_COMFY_LOCK"] = lock
    return e


def engines(free_gib: float | None, env=None, path=None, h=None, wait: bool = True, job_engine: str = "") -> dict:
    """{"groups": [...], "engines": [...], "card": one line}. Each engine: id, label, group, vram_gib, license, hover,
    fit ('fits' | 'face' | 'no' | 'nocard'), why (one line when it cannot run), wired (draws in this version).
    With CRISSA_RENDER_PULL=1 (lib/crissa_render_pull.py) a row on the tested list carries "pull" (not pulled | checking
    | pulling | ready | in use) and is wired only when ready: its files found by name + size + sha256 in the setting's
    models folder, the runner from the setting (<home>/render/render.json) when no runner env is set. wait=False (the
    page's poll) never reads a file's sha in the request: a first check runs on its own thread."""
    d = _engine_file(path)
    try:
        room = float(d.get("headroom_gib", RENDER_HEADROOM_GIB))
    except (TypeError, ValueError):
        room = RENDER_HEADROOM_GIB
    out = []
    for e in d.get("engines") or []:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        if e.get("stub") and not stub_on(env):
            continue
        if (e.get("house_only") or e.get("eval_only")) and not house_engines_on(env):
            continue
        if not (e.get("open") or e.get("house_only") or e.get("eval_only")):
            continue
        need = float(e.get("vram_gib") or 0)
        if need <= 0:
            fit, why = "fits", ""
        elif free_gib is None:
            fit, why = "nocard", "Needs a graphics card."
        elif need + room <= free_gib:
            fit, why = "fits", ""
        elif need + room <= free_gib + face_gib(env):
            fit, why = "face", "Fits with the agent's face on tiles while it draws."
            if face_chip_honest(env):
                why = ("Not enough room on the card now: the local brain and the agent's face hold it, and this page "
                       "cannot step them down yet.")
        else:
            fit, why = "no", "Needs the agent's brain off the card (%g GB; %g GB free with the agent's face on tiles)." % (
                need, free_gib + face_gib(env))
        wired = bool(e.get("stub"))
        comfy = e.get("kind") == "comfy"
        cenv = comfy_env(h, env) if comfy else env
        if comfy:
            wired = not crissa_render_comfy.why_not(e, cenv)
        nocard = comfy and fit == "nocard"             # no graphics card: a grey row, its reason in the hover, nothing to pull
        runner = None if nocard else (runner_state(h, env) if comfy else None)
        runner_missing = runner is not None and runner["state"] != "ready"
        if runner_missing:
            wired = False
            why = ""                                    # the runner is named first, then the files
        pull = None if nocard else (crissa_render_pull.row_state(e["id"], h, env, job_engine, wait) if comfy else None)
        if nocard:
            wired = False
        if pull is not None and pull["state"] not in ("ready", "in use"):
            wired = False
            if not runner_missing:
                why = why or {"pulling": "Pulling its files.", "checking": "Checking its files."}.get(
                    pull["state"], "Its files are not pulled yet.")
        if not wired and not why:
            if runner_missing and runner["state"] == "found":
                why = "ComfyUI %s is here (%s); this page does not start it yet." % (
                    runner["version"], runner["found"]["dir"])
            elif runner_missing:
                why = runner["hover"]
            else:
                why = crissa_render_comfy.why_not(e, cenv) if comfy else "Not wired here yet."
        hover = str(e.get("hover") or "")
        beside = bool(e.get("beside_her")) and not face_hold_on(env)     # the hold: no engine is beside her for speech
        if not e.get("stub") and not (wired and comfy and beside):
            hover = (hover + " " + tiles_words(env)).strip()
        can_rest = wired and comfy and fit in ("face", "no") and crissa_render_rest.mode(env) != "off"
        if can_rest:
            # (CRISSA_RENDER_REST_FOR_DRAW) the page CAN step them down now: the row is selectable and names the key
            why = ("Not enough room on the card now: the local brain and the agent's face hold it. Select this row, then "
                   "press '%s'." % crissa_render_rest.KEY_LABEL)
        row = {"id": e["id"], "label": str(e.get("label") or e["id"]), "group": str(e.get("group") or "light"),
               "vram_gib": need, "license": str(e.get("license") or ""), "hover": hover,
               "fit": fit, "why": why, "wired": wired, "can_rest": fit != "face" or not face_chip_honest(env)}
        if can_rest:
            row["rest"] = True
        if comfy:
            row.update({"kind": "comfy", "beside_her": beside, "workflow": e.get("workflow"),
                        "port": e.get("port")})
        if pull is not None:
            row["pull"] = dict(pull, headroom_gb=room)
        if runner is not None:
            row["runner"] = {k: runner[k] for k in ("state", "words", "hover", "licence", "tick", "version")}
        if e.get("eval_only"):
            row["eval_only"] = True
        out.append(row)
    if free_gib is None:
        card = "No graphics card here."
    else:
        card = "Card: %g GB free." % free_gib
    return {"groups": [g for g in d.get("groups") or [] if isinstance(g, dict)], "engines": out, "card": card}


# ---- the state file --------------------------------------------------------------------------------------------------
def _blank() -> dict:
    return {"versions": [], "samples": [], "brief": "", "reason": "", "engine": "", "pinned": None, "job": None,
            "error": "", "inbox": [], "used": [],
            "presence": {"state": "left", "beat": 0.0},
            "dark": {"session": "", "day": "", "count": 0}, "newest_runner": None}


def load(h=None) -> dict:
    f = folder(h) / "page.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _blank()
    if not isinstance(d, dict):
        return _blank()
    b = _blank()
    b.update({k: d[k] for k in b if k in d})
    return b


def save(d: dict, h=None) -> None:
    f = folder(h) / "page.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, f)


# ---- presence (one picture of her) -------------------------------------------------------------------------------------
def presence(d: dict, now: float | None = None) -> dict:
    """The page's presence as the glass and the Wall page read it: a page with no beat for STALE_S is left."""
    p = dict(d.get("presence") or {})
    now = time.time() if now is None else now
    if p.get("state") in ("open", "full") and now - float(p.get("beat") or 0) > STALE_S:
        p["state"] = "left"
        p["stale"] = True
    return {"state": str(p.get("state") or "left"), "stale": bool(p.get("stale"))}


def set_presence(body: dict, h=None, now: float | None = None) -> dict:
    st = str((body or {}).get("state") or "")
    if st not in STATES:
        return {"ok": False, "error": "state is one of open, full, left"}
    now = time.time() if now is None else now
    with _LOCK:
        d = load(h)
        p = d.get("presence") or {}
        p.update({"state": st, "beat": now})
        p.pop("place", None)
        d["presence"] = p
        save(d, h)
    return {"ok": True, "presence": presence(d, now)}


# ---- pictures ----------------------------------------------------------------------------------------------------------
_DIGITS = {  # 3x5 block digits for the placeholder pictures
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
    "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001001001001",
    "8": "111101111101111", "9": "111101111001111"}


def stub_png(n: int, w: int = 320, h: int = 200) -> bytes:
    """A numbered placeholder picture: a calm colour per number and the number in big blocks. Pure stdlib."""
    hue = (n * 47) % 360
    import colorsys
    r, g, b = (int(c * 255) for c in colorsys.hsv_to_rgb(hue / 360.0, 0.35, 0.42))
    s = str(n)
    cell = max(4, min(h // 9, (w - 20) // max(1, len(s) * 4)))
    tw, th = len(s) * 4 * cell - cell, 5 * cell
    x0, y0 = (w - tw) // 2, (h - th) // 2
    on = set()
    for i, ch in enumerate(s):
        bits = _DIGITS.get(ch, "0" * 15)
        for k, bit in enumerate(bits):
            if bit == "1":
                on.add((i * 4 + k % 3, k // 3))
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            cx, cy = (x - x0) // cell if x >= x0 else -1, (y - y0) // cell if y >= y0 else -1
            if (cx, cy) in on:
                rows += bytes((235, 238, 242))
            else:
                rows += bytes((r, g, b))

    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def image_path(n: int, h=None) -> Path:
    return folder(h) / "v" / ("%04d.png" % int(n))


def image_bytes(n, h=None) -> bytes | None:
    try:
        return image_path(int(n), h).read_bytes()
    except (OSError, ValueError, TypeError):
        return None


# ---- the actions ---------------------------------------------------------------------------------------------------------
def _engine_ok(d: dict, env=None, free=None, h=None, rest_press: bool = False) -> tuple[dict | None, str]:
    """The engine in use, or (None, why it cannot draw). `rest_press` = the press of the rest key: a row that only lacks
    room on the card comes back as it is (fit not 'fits'), for the rest to make the room."""
    rows = engines(free, env, h=h)["engines"]
    want = str(d.get("engine") or "")
    row = next((r for r in rows if r["id"] == want), None) or next((r for r in rows if r["wired"]), None)
    if row is None:
        return None, "No engine can draw here yet."
    if not row["wired"]:
        return None, "%s is not wired here yet." % row["label"]
    if row.get("kind") == "comfy" and row["fit"] != "fits":
        if row["fit"] == "nocard":
            return None, "%s needs a graphics card." % row["label"]
        if rest_press and row.get("rest"):
            return row, ""
        return None, "Not enough room on the card now: %s needs %g GB + %g GB headroom, %s GB free.%s" % (
            row["label"], row["vram_gib"], RENDER_HEADROOM_GIB, "no" if free is None else "%g" % free,
            (" The key '%s' on the Render page makes the room (a person's press)." % crissa_render_rest.KEY_LABEL)
            if row.get("rest") else "")
    return row, ""


def _dark_ok(d: dict, by: str, env=None, today: str | None = None) -> str:
    """'' = she may go on; else what she says. Only her own work with the page not open counts."""
    if by != "crissa" or presence(d)["state"] != "left":
        return ""
    dk = d.get("dark") or {}
    today = today or time.strftime("%Y-%m-%d")
    if dk.get("session") != SESSION:
        return "ask"
    if dk.get("day") == today and int(dk.get("count") or 0) >= daily_limit(env):
        return "That is today's limit of %d pictures on my own." % daily_limit(env)
    return ""


def _new_version(d: dict, engine: dict, brief: str, seed: int, by: str, base=None, h=None, sample_of=None,
                 png: bytes | None = None, src: str = "") -> dict:
    n = 1 + max([int(v.get("n") or 0) for v in d["versions"]] + [int(s.get("n") or 0) for s in d["samples"]] + [0])
    p = image_path(n, h)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(png if png is not None else stub_png(n))
    return {"n": n, "brief": brief, "engine": engine["id"], "seed": seed, "by": by, "at": time.time(),
            "verdict": "", "base": base, **({"sample_of": sample_of} if sample_of else {}),
            **({"from": src} if src else {})}


def _clear_stale(d: dict) -> bool:
    """A real engine's job carries its player run; one from an earlier run (the player restarted mid-job) is cleared."""
    j = d.get("job")
    if isinstance(j, dict) and j.get("session") and j.get("session") != SESSION:
        d["job"] = None
        d["error"] = "The last job was cut off when the player restarted."
        return True
    return False


# ---- her creative briefs (the inbox) -------------------------------------------------------------------------------------
def _job_files(h=None) -> list:
    out = []
    for f in sorted((Path(h or home()) / "creative" / "jobs").glob("*.json")):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(j, dict) and str(j.get("brief") or "").strip():
            out.append({"id": str(j.get("id") or f.stem), "brief": str(j["brief"])[:BRIEF_MAX],
                        "kind": str(j.get("kind") or "image"), "size": str(j.get("size") or ""),
                        "at": f.stat().st_mtime, "by": "crissa"})
    return out


def inbox(d: dict, h=None, env=None) -> list:
    """Her filed briefs, newest first, each with used true / false. [] with the switch off."""
    if not creative_on(env):
        return []
    rows = {x["id"]: dict(x) for x in _job_files(h)}
    for x in d.get("inbox") or []:
        if isinstance(x, dict) and x.get("id"):
            rows[str(x["id"])] = dict(x)
    used = set(d.get("used") or [])
    out = sorted(rows.values(), key=lambda x: float(x.get("at") or 0), reverse=True)[:INBOX_MAX]
    for x in out:
        x["used"] = x["id"] in used
    return out


# ---- the face hold (CRISSA_RENDER_FACE_HOLD) -------------------------------------------------------------------------------
def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except (PermissionError, OSError, ValueError, TypeError):
        return True


def set_face_hold(h=None, engine: str = "", env=None, now: float | None = None, pid: int | None = None) -> dict:
    """The hold, from the job's start: its pid and player run (a dead player or a restarted one ends it) and a deadline
    past the engine's own limits (ComfyUI's start + its job time + 2 minutes)."""
    now = _now() if now is None else float(now)
    span = (crissa_render_comfy._secs("CRISSA_RENDER_COMFY_UP_S", env, 300)
            + crissa_render_comfy._secs("CRISSA_RENDER_COMFY_JOB_S", env, 900) + 120.0)
    hd = {"engine": str(engine), "pid": int(os.getpid() if pid is None else pid), "session": SESSION,
          "started": now, "deadline": now + span}
    f = folder(h) / HOLD_FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(hd) + "\n", encoding="utf-8")
    os.replace(tmp, f)
    return hd


def clear_face_hold(h=None) -> None:
    try:
        (folder(h) / HOLD_FILE).unlink()
    except OSError:
        pass


def face_hold(h=None, now: float | None = None, env=None, alive=None) -> dict | None:
    """The hold in force, or None (none set, or stale: past its deadline, its process gone, or another player run)."""
    try:
        hd = json.loads((folder(h) / HOLD_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(hd, dict):
        return None
    now = _now() if now is None else float(now)
    if now > float(hd.get("deadline") or 0) or hd.get("session") != SESSION:
        return None
    if not (alive or _pid_alive)(hd.get("pid")):
        return None
    return hd


def face_hold_reason(h=None, now: float | None = None, env=None) -> str:
    """For the drawn head's slot, read once as each line opens: '' (no hold, or the switch off) or one plain line."""
    if not face_hold_on(env):
        return ""
    hd = face_hold(h, now, env)
    return "a picture is drawing on %s" % (hd.get("engine") or "an engine") if hd else ""


def wait_for_line_end(on_air=None, cap_s: float = 20.0, clock=None, sleep=None, poll_s: float = 0.1, log=None) -> tuple:
    """Wait while a line is on the air or in hand (on_air() says why, '' = free), at most cap_s. (waited s, capped).
    `log` gets the wait's fixed lines (the record test's row 42 reads them from render/comfy.log, with t= epoch seconds):
    'face hold: wait start t=.. (why)', 'face hold: wait end t=.. after N s (the line ended | the cap: starting anyway)',
    or 'face hold: no wait t=.. (nothing on the air)'."""
    clock = clock or _now
    sleep = sleep or _sleep
    say = log or (lambda *_a: None)
    t0 = clock()
    started = False
    while True:
        try:
            why = str(on_air() or "") if on_air is not None else ""
        except Exception:  # noqa: BLE001 - an answer that cannot be read does not hold the job
            why = ""
        now = clock()
        waited = now - t0
        if not why:
            say("face hold: wait end t=%.3f after %.1f s (the line ended)" % (now, waited) if started
                else "face hold: no wait t=%.3f (nothing on the air)" % now)
            return round(waited, 3), False
        if not started:
            say("face hold: wait start t=%.3f (%s)" % (now, why[:80]))
            started = True
        if waited >= cap_s:
            say("face hold: wait end t=%.3f after %.1f s (the cap: starting anyway)" % (now, waited))
            return round(waited, 3), True
        sleep(poll_s)


_MEDIUMS = (("a photograph", "Photograph"), ("a photo", "Photograph"), ("photograph", "Photograph"),
            ("photo", "Photograph"))


def medium_first(brief: str) -> str:
    """(95, 12-05: the first picture drew a trailing 'a photograph' as a stack of photo prints) a brief that ends on its
    medium is said medium first: 'A desk by a window, a photograph.' -> 'Photograph of a desk by a window.'"""
    b = str(brief or "").strip()
    stop = "." if b.endswith(".") else ""
    core = b[:-1].rstrip() if stop else b
    low = core.lower()
    for tail, medium in _MEDIUMS:
        for sep in (", ", "; ", " - "):
            if low.endswith(sep + tail):
                rest = core[: len(core) - len(sep + tail)].strip()
                if rest:
                    return "%s of %s%s%s" % (medium, rest[0].lower(), rest[1:], stop)
    return b


def _comfy_draw(row: dict, brief: str, seed: int, by: str, base, count: int, h, env, src: str = "",
                keep_job: bool = False) -> str:
    """The job's own thread: draw on the comfy engine, land the pictures, clear the job (and say why on a failure).
    `keep_job` (the rest for a draw): the pictures land and the error is written, but the job stays set, so the page takes
    no second job until the caller has brought the face and the brain back and cleared it. Returns the error ('' = drew)."""
    stopped = False
    work = (os.environ if env is None else env).get("CRISSA_RENDER_COMFY_WORK") or str(folder(h) / "comfy")
    logf = folder(h) / "comfy.log"

    def say(line):
        try:
            with open(logf, "a", encoding="utf-8") as fh:
                fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
        except OSError:
            pass
    hold = face_hold_on(env)
    if hold:
        # (CRISSA_RENDER_FACE_HOLD) never START while a line is on the air or in hand; then every new line is tiles, whole,
        # until the engine has exited (run_job stops ComfyUI and waits for it before it returns or raises)
        say("face hold: job asked t=%.3f engine=%s" % (_now(), row.get("id") or ""))
        wait_for_line_end(ON_AIR, face_hold_wait_s(env), log=say)
        hd = set_face_hold(h, row.get("id") or "", env)
        say("face hold: set t=%.3f (new lines are tiles until the engine exits)" % hd["started"])
    try:
        pics = crissa_render_comfy.run_job(row, {"prompt": medium_first(brief), "seed": seed, "batch": count}, work,
                                           env, log=say)
        err = ""
    except Exception as e:  # noqa: BLE001  one plain line on the page, never a dead job
        pics, err = [], (str(e) or type(e).__name__)[:300]
        stopped = isinstance(e, crissa_render_comfy.JobStopped)
        say(("job stopped by the person: " if stopped else "job failed: ") + err)
    finally:
        if hold:
            clear_face_hold(h)
            say("face hold: cleared t=%.3f (the engine exited)" % _now())
    with _LOCK:
        d = load(h)
        if pics:
            if count > 1:
                d["samples"] = []
                for i, p in enumerate(pics[:SAMPLES]):
                    d["samples"].append(_new_version(d, row, brief, seed + i, by, base, h, sample_of=True, png=p,
                                                     src=src))
            else:
                v = _new_version(d, row, brief, seed, by, base, h, png=pics[0], src=src)
                d["versions"].append(v)
                d["versions"] = d["versions"][-STRIP_MAX:]
        if not keep_job:
            d["job"] = None
        d["error"] = err
        save(d, h)
    _trial_after_job(h, bool(pics), err, stopped)
    return err


# ---- rest the face and the brain for one draw (CRISSA_RENDER_REST_FOR_DRAW; lib/crissa_render_rest.py) -----------------------
REST_SAID_S = 600.0      # "... are back." (and a report's line) stay on the page this long; what is still down stays until it is back


def _rest_world(h=None, env=None):
    return crissa_render_rest.world(h or home(), env, card_free_gib)


def _rest_log(h=None):
    logf = folder(h) / "comfy.log"

    def say(line):
        try:
            logf.parent.mkdir(parents=True, exist_ok=True)
            with open(logf, "a", encoding="utf-8") as fh:
                fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
        except OSError:
            pass
    return say


def _rest_record(h, **kw) -> dict:
    rec = dict(crissa_render_rest.read_record(h or home(), folder(h)), session=SESSION, pid=os.getpid())
    rec.update(kw)
    return crissa_render_rest.write_record(h or home(), rec, folder(h))


def _rest_draw(row: dict, brief: str, seed: int, by: str, base, count: int, h, env, src: str, plan: dict, w) -> None:
    """The rest's own thread. Wait for the line on the air; stop the face, then the brain; wait for the room; draw; start
    the face first, the brain last; clear the job only then. Every way out brings back what was stopped and says what did
    not come back (the record, read by the view)."""
    rr = crissa_render_rest
    say = _rest_log(h)
    hold = face_hold_on(env)
    down: list = []

    def phase(words, still_down=None):
        _rest_record(h, state="resting", words=words, down=list(down if still_down is None else still_down))

    err = ""
    back = {"ok": True, "down": [], "words": ""}
    try:
        say("rest: asked t=%.3f engine=%s (%s)" % (_now(), row.get("id") or "", rr.report_words(plan, row.get("label") or "")))
        phase("Waiting for the line on the air to end.")
        wait_for_line_end(ON_AIR, face_hold_wait_s(env), log=say)
        if hold:
            set_face_hold(h, row.get("id") or "", env)      # every new line is tiles, whole, from the stop to the face's return
        got = rr.stop_all(plan, w, say, phase, down)
        if not got["ok"]:
            err = got["words"]
        else:
            phase("Waiting for the card to clear.")
            need = float(row.get("vram_gib") or 0)
            ok, free = rr.wait_room(lambda f: _fits_now(row, f, env, h), w, rr.room_wait_s(env))
            say("rest: room %s (%s GB free; %g GB + headroom wanted)" % ("ok" if ok else "NOT MADE", "no" if free is None else "%g" % free, need))
            if not ok:
                err = ("Even with %s resting the card has %s GB free, and %s needs %g GB + headroom. Nothing was drawn."
                       % (rr._both(plan), "no" if free is None else "%g" % free, row.get("label") or "the engine", need))
            else:
                phase("Drawing on %s." % (row.get("label") or "the engine"))
                err = _comfy_draw(row, brief, seed, by, base, count, h, env, src, keep_job=True)
    except Exception as e:  # noqa: BLE001  never a face and a brain left down by a fault in the rest itself
        err = err or "The rest for this draw was cut short (%s)." % type(e).__name__
        say("rest: fault %s: %s" % (type(e).__name__, e))
    finally:
        try:
            if hold and down:
                set_face_hold(h, row.get("id") or "", env)  # the draw cleared its own hold: held again until the face is back
            back = rr.bring_back(plan, down, w, env, say, phase, face_back=lambda: clear_face_hold(h) if hold else None)
        except Exception as e:  # noqa: BLE001
            back = {"ok": False, "down": list(down), "words": "The bring-back was cut short (%s). Press %s." % (
                type(e).__name__, rr.BACK_LABEL)}
            say("rest: bring-back fault %s: %s" % (type(e).__name__, e))
        if hold:
            clear_face_hold(h)
        with _LOCK:
            d = load(h)
            d["job"] = None
            if err:
                d["error"] = err
            save(d, h)
        _rest_record(h, state="back" if back["ok"] else "failed", words=back["words"], down=list(back["down"]))
        say("rest: ended t=%.3f (%s)" % (_now(), back["words"]))


def _fits_now(row: dict, free, env=None, h=None) -> bool:
    """The page's own fit check for one row, on a fresh card reading (no file is read for it)."""
    if free is None:
        return False
    got = next((r for r in engines(free, env, h=h, wait=False)["engines"] if r["id"] == row.get("id")), None)
    return bool(got) and got["fit"] == "fits"


def _rest_back(h=None, env=None) -> dict:
    """The key "Bring them back": what a rest left down is started again, the face first, the brain last."""
    rr = crissa_render_rest
    rec = rr.read_record(h or home(), folder(h))
    down = [x for x in rec.get("down") or [] if x in ("face", "brain")]
    if _rest_running(rec):
        return {"ok": False, "error": "The rest is still going: one moment."}
    if not down:
        return {"ok": False, "error": "Nothing is resting: there is nothing to bring back."}
    w = _rest_world(h, env)
    plan = rec.get("plan") if isinstance(rec.get("plan"), dict) else None
    if not plan or any(not plan.get(x) for x in down):
        plan = rr.roads(h or home(), env, w, back=True)
    _rest_record(h, state="resting", words="Bringing them back.", down=down, plan=plan)

    def job():
        say = _rest_log(h)
        try:
            back = rr.bring_back(plan, down, w, env, say,
                                 lambda words, left=None: _rest_record(h, state="resting", words=words, down=list(left or down)))
        except Exception as e:  # noqa: BLE001
            back = {"ok": False, "down": down, "words": "The bring-back was cut short (%s). Press %s." % (
                type(e).__name__, rr.BACK_LABEL)}
        _rest_record(h, state="back" if back["ok"] else "failed", words=back["words"], down=list(back["down"]))
        say("rest: bring-back ended (%s)" % back["words"])
    return {"ok": True, "note": "Bringing them back: the face first, the brain last.", "_job": job}


def _rest_running(rec: dict) -> bool:
    return rec.get("state") == "resting" and rec.get("session") == SESSION and _pid_alive(rec.get("pid"))


def _rest_view(d: dict, rows: list, h=None, env=None) -> dict | None:
    """The view's "rest" block, or None with the switch off (the view then carries no such key). offer = the key can be
    pressed now; why = the one sentence when it cannot; words = what the rest is doing or what did not come back."""
    rr = crissa_render_rest
    m = rr.mode(env)
    if m == "off":
        return None
    rec = rr.read_record(h or home(), folder(h))
    running = _rest_running(rec)
    down = [x for x in rec.get("down") or [] if x in ("face", "brain")]
    words = str(rec.get("words") or "")
    if rec.get("state") in ("back", "report") and (rec.get("session") != SESSION
                                                   or time.time() - float(rec.get("at") or 0) > REST_SAID_S):
        words = ""                                   # good news and a report are said for a while, not for ever
    if rec.get("state") == "resting" and not running:
        words = ("%s resting for a draw when the player restarted, and %s still down. Press %s."
                 % ({("face",): "The drawn face was", ("brain",): "The brain was"}.get(tuple(down), "The drawn face and the brain were"),
                    "is" if len(down) == 1 else "are", rr.BACK_LABEL)) if down else ""
    want = str(d.get("engine") or "")
    row = next((r for r in rows if r["id"] == want), None) or next((r for r in rows if r["wired"]), None)
    out = {"mode": m, "label": rr.KEY_LABEL, "back_label": rr.BACK_LABEL, "offer": False, "hover": "", "why": "",
           "words": words, "running": running, "back_key": bool(down) and not running}
    if row is not None and row.get("rest") and not running:
        plan = rr.roads_kept(h or home(), env, _rest_world(h, env))
        if plan["problem"]:
            out["why"] = plan["problem"]
        elif (d.get("job") or {}).get("engine"):
            out["why"] = "One picture at a time: a job is still drawing."
        elif down:
            out["why"] = "Press %s first." % rr.BACK_LABEL
        else:
            out["offer"] = True
            out["brain_source"] = (plan.get("brain") or {}).get("source", "")
            out["hover"] = rr.hover(plan, _agent_name(), row["label"]) + (
                " Report only now: a press says what it would do and stops nothing." if m == "report" else "")
    return out


def _trial_after_job(h, ok: bool, err: str, stopped: bool = False) -> None:
    """The first job after an update decides its trial (lib/crissa_item_update.py): a finished picture confirms it, a
    start failure or an error rolls the runner back by itself. Called after the job is cleared, so the busy rule lets the
    rollback through. A job the person stopped neither confirms nor fails the trial: it stays open for the next job.
    Never raises into the job's thread."""
    try:
        if stopped:
            return
        item = _runner_item(h)
        if ok:
            crissa_item_update.confirm_trial(item)
        else:
            crissa_item_update.trial_failed(item, err or "the first job ended in an error")
    except Exception:  # noqa: BLE001
        pass


_PRESS = "_RENDER_PERSON_PRESS"      # (b29 part N) an internal mark in the env of a PERSON's press of Pull or Update: only then may the newest-release finder look


def _pressed(env=None) -> dict:
    return dict(os.environ if env is None else env, **{_PRESS: "1"})


def _runner_item(h=None, env=None):
    """The Render runner as an item that keeps its versions beside each other (lib/crissa_item_update.py). With the choice
    'Use the newest ComfyUI (not tested by the kit)' on, the newest release is one more row (lib/crissa_render_newest.py);
    with it off the rows are the kit's tested list, exactly as before."""
    return crissa_render_newest.runner_item(h or home(), env, may_look=bool((env or {}).get(_PRESS)))


def _align_world(h=None, env=None, item=None):
    """The real wiring of 'bring everything in line' for this home (lib/crissa_item_update.render_world)."""
    return crissa_item_update.render_world(h or home(), item or _runner_item(h, env), dict(os.environ, **(env or {})))


def _align_view(h=None, env=None) -> dict:
    """What the runner row shows (build 28, B6): {"behind", "line", "bytes"}. Never reads a whole model file; never raises."""
    try:
        if not crissa_render_runner.on(env):
            return {"behind": False, "line": "", "bytes": 0}
        item = _runner_item(h, env)
        st = item.state()
        if not st["current"] or not item.complete(st["current"]):
            return {"behind": False, "line": "", "bytes": 0}
        plan = crissa_item_update.plan_alignment(_align_world(h, env, item), quick=True)
        return {"behind": bool(plan["behind"]), "line": plan["line"] if plan["behind"] else "", "bytes": plan["bytes"]}
    except Exception:  # noqa: BLE001
        return {"behind": False, "line": "", "bytes": 0}


def _update_runner(uid: str, h=None, env=None) -> dict | None:
    """The Update key on the kit's own runner (build 28): when ANYTHING of the tested set is behind (the runner, a model
    file of an engine that is installed, a workflow file) it brings everything in line in one step (align: build beside,
    test, switch together, on trial as one set); when only the runner is behind it is the older runner-only update. Both run on
    their own thread; progress is the view's runner_item. None = not this key's case (another program, the runner pull off,
    no runner of the kit's yet, nothing behind): the caller gives update_refusal's words."""
    if uid != "comfyui" or not crissa_render_runner.on(env):
        return None
    may_look = bool((env or {}).get(_PRESS))     # (b29 part N) a person's press of Update may look for the newest release
    item = _runner_item(h, env)
    st = item.state()
    if not st["current"] or not item.complete(st["current"]):
        return None
    s = crissa_item_update.status(item)
    if s["running"]:
        return {"ok": False, "error": "An update is already running."}
    aw = _align_world(h, env, item)
    plan = crissa_item_update.plan_alignment(aw, quick=True)
    if not plan["behind"] and not s["target"]:
        if crissa_render_newest.chosen(h, env):          # the choice is on and nothing is offered: say why, in the finder's words
            why = crissa_render_newest.offered(h, env, crissa_item_update.failed_on_trial(item), may_look=may_look).get("why")
            if why:
                return {"ok": False, "error": why}
        return None
    if crissa_item_update.offline(item):
        return {"ok": False, "error": "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built."}
    _no = crissa_item_update.outside_refusal(item)      # build 31: the one question (kill-search, the Office lock)
    if _no:
        return {"ok": False, "error": _no}
    busy = item.busy()
    if busy:
        return {"ok": False, "error": "%s. Update waits until it is done." % busy.rstrip(".")}
    if plan["behind"]:
        return {"ok": True, "updating": True, "note": "Bringing everything in line. " + plan["line"],
                "_job": lambda: crissa_item_update.align(aw)}
    if crissa_item_update._row(item, s["target"]).get("untested"):
        return {"ok": True, "updating": True,
                "note": "Updating the Render runner: building ComfyUI %s (not tested by the kit) beside the one in use. "
                        "The one in use is not touched until the new one has passed the kit's checks." % s["target"],
                "_job": lambda: crissa_item_update.update(item)}
    return {"ok": True, "updating": True, "note": "Updating the Render runner: building the tested %s beside the one in use." % s["target"],
            "_job": lambda: crissa_item_update.update(item)}


def _go_back(h=None, env=None) -> dict:
    """The Go back key: the previous runner version becomes current again (folders untouched)."""
    got = crissa_item_update.rollback(_runner_item(h, env))
    return {"ok": True, "note": got["why"]} if got["ok"] else {"ok": False, "error": got["why"]}


def _runner_pull(body: dict, h=None, env=None) -> dict:
    """POST action "runner": the Pull key. Needs the switch, the licence tick, and no pull running; the pull itself runs
    on its own thread (the act() caller spawns it after the state lock is let go)."""
    if not crissa_render_runner.on(env):
        return {"ok": False, "error": "Runner pull is off here (CRISSA_RENDER_RUNNER_PULL)."}
    st = crissa_render_runner.status(h)
    if not body.get("tick"):
        return {"ok": False, "tick": True, "error": "Tick first: " + st["licence"]}
    if st["state"] == "ready":
        return {"ok": True, "note": "Runner ready.", "runner": st}
    if st["state"] == "pulling":
        return {"ok": False, "error": "A pull is already running."}
    if str((env if env is not None else os.environ).get("CRISSA_OFFLINE", "0")).strip().lower() in ("1", "true", "yes", "on"):
        return {"ok": False, "error": "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built."}
    _no = crissa_render_pull._one_question("", "the runner pull", env)      # build 31: the one question (kill-search, the Office lock)
    if _no:
        return {"ok": False, "error": _no}
    hh = Path(h or home())
    try:
        need = float(crissa_render_runner.pin().get("need_gb", 12))
    except (OSError, ValueError):
        need = 12.0
    if crissa_render_runner.free_gb(hh) < need:
        return {"ok": False, "error": "Not enough disk: the pull needs %g GB free." % need}
    job_env = dict(os.environ) if env is None else env
    if crissa_render_runner.status(hh)["hover"] == crissa_render_runner._FAILED_LINE % crissa_render_runner._state(hh).get("current"):
        # the newest release did not draw here (its first job failed, nothing to go back to): the press installs the tested one
        item = _runner_item(h, env)
        return {"ok": True, "pulling": True, "note": "Installing the tested version of ComfyUI.",
                "_job": lambda: crissa_render_newest.pull_tested(item, hh, job_env)}
    if crissa_render_newest.chosen(h, job_env):
        # the choice is on: the newest release first, the tested version if it does not pass (R4 b)
        person = str(body.get("by") or "") != "crissa"      # (b29 part N) only a person's Pull may look for the newest release
        item = _runner_item(h, _pressed(env) if person else env)
        return {"ok": True, "pulling": True, "note": "Pulling the newest ComfyUI (not tested by the kit); the tested version "
                                                   "is installed instead if it does not pass the kit's checks.",
                "_job": lambda: crissa_render_newest.pull_newest(item, hh, job_env, person)}
    return {"ok": True, "pulling": True, "note": "Pulling the runner.",
            "_job": lambda: crissa_render_runner.pull(hh, env=job_env)}


def act(action: str, body: dict | None = None, h=None, env=None, free=None) -> dict:
    """One action of the page or her tool. Returns {"ok", ...} and the new state's summary. A real engine's job is
    started after the state lock is let go (its thread takes the lock to land the pictures)."""
    got = _act(action, body, h, env, free)
    job = got.pop("_job", None)
    if job is not None:
        SPAWN(job)
    return got


def _act(action: str, body: dict | None = None, h=None, env=None, free=None) -> dict:
    body = body or {}
    action = str(action or "").strip().lower()
    if action not in ACTIONS:
        return {"ok": False, "error": "unknown render action"}
    by = "crissa" if str(body.get("by") or "") == "crissa" else "user"
    rest_press = False
    if action in ("rest_draw", "rest_back"):
        # (CRISSA_RENDER_REST_FOR_DRAW) off = no such action, as before; a person's press only: the agent's own tool would
        # stop the brain that is answering
        if crissa_render_rest.mode(env) == "off":
            return {"ok": False, "error": "unknown render action"}
        if by == "crissa":
            return {"ok": False, "error": "Resting the face and the brain is a person's press on the Render page."}
        if action == "rest_back":
            return _rest_back(h, env)
        rest_press, action = True, "make"
    if action == "update":
        # the Updates section's key: on the kit's own runner the governed path (build 28: build beside, test, switch on a
        # pass); everything else keeps build 27's one sentence, which fetches, clones and starts nothing
        got = _update_runner(str(body.get("id") or body.get("unit") or ""), h, _pressed(env) if by != "crissa" else env)
        if got is not None:
            return got
        # (part N read-back) only a PERSON's press of Update may look outside; the agent's reads the saved answer
        return crissa_render_updates.update_refusal(str(body.get("id") or body.get("unit") or ""), h, env=env, press=(by != "crissa"))
    if action == "check_updates":
        # THE LOOKUP WAITS FOR A PRESS (part N): the one place the page looks outside for versions; a person's press only
        if by == "crissa":
            return {"ok": False, "error": "The version lookup is made by a press of Check for updates on the page."}
        return crissa_render_updates.press_check(h, env=env)
    if action == "go_back":
        return _go_back(h, env)
    if action == "newest_runner":
        # the tick "Use the newest ComfyUI (not tested by the kit)" (lib/crissa_render_newest.py); a person's own choice
        if not isinstance(body.get("on"), bool):
            return {"ok": False, "error": "Say on or off."}
        with _LOCK:
            got = crissa_render_newest.set_chosen(h, body["on"])
        return {"ok": True, "note": "Using the newest ComfyUI is " + ("on." if body["on"] else "off.")} if got["ok"] \
            else {"ok": False, "error": got["why"]}
    if action in ("clear_lock", "dismiss_rollback"):
        item = _runner_item(h, env)
        got = (crissa_item_update.clear_stale_lock(item) if action == "clear_lock"
               else crissa_item_update.dismiss_rollback(item))
        return {"ok": True, "note": got["why"]} if got["ok"] else {"ok": False, "error": got["why"]}
    with _LOCK:
        d = load(h)
        _clear_stale(d)
        if action in ("file", "use") and not creative_on(env):
            return {"ok": False, "error": "The agent's creative briefs are not filed here (CRISSA_RENDER_CREATIVE is off)."}
        if action == "file":
            brief = str(body.get("brief") or "").strip()[:BRIEF_MAX]
            if not brief:
                return {"ok": False, "error": "A brief says what to draw."}
            jid = str(body.get("job") or "") or "creative-%d" % int(time.time() * 1000)
            row = {"id": jid, "brief": brief, "kind": str(body.get("kind") or "image")[:20],
                   "size": str(body.get("size") or "")[:20], "at": time.time(), "by": by}
            d["inbox"] = [x for x in d.get("inbox") or [] if x.get("id") != jid][-(INBOX_MAX - 1):] + [row]
            save(d, h)
            return {"ok": True, "filed": jid, "note": "Filed on the Render page."}
        if action == "runner":
            return _runner_pull(body, h, env)
        use_id = ""
        if action == "use":
            use_id = str(body.get("id") or "")
            got = next((x for x in inbox(d, h, env) if x["id"] == use_id), None)
            if got is None:
                return {"ok": False, "error": "No such brief in the inbox."}
            body = dict(body, brief=got["brief"])
            action = "make"
        if action == "pull":
            # the engine pull (CRISSA_RENDER_PULL): the licence tick, the disk check and the refusals before any byte;
            # the pull itself on its own thread (lib/crissa_render_pull.start)
            if not crissa_render_pull.on(env):
                return {"ok": False, "error": "Pulling engines is not on here (CRISSA_RENDER_PULL is off)."}
            want = str(body.get("engine") or d.get("engine") or "")
            return crissa_render_pull.start(want, h, env, ticked=body.get("licence") is True)
        if action == "brief":
            d["brief"] = str(body.get("brief") or "")[:BRIEF_MAX]
            d["reason"] = str(body.get("reason") or "")[:200]
            save(d, h)
            return {"ok": True, "state": d}
        if action == "engine":
            want = str(body.get("engine") or "")
            if want not in {r["id"] for r in engines(free, env, h=h, wait=False)["engines"]}:
                return {"ok": False, "error": "no such engine here"}
            d["engine"] = want
            save(d, h)
            return {"ok": True, "state": d}
        if action == "arm":
            d["dark"] = {"session": SESSION, "day": time.strftime("%Y-%m-%d"), "count": 0}
            save(d, h)
            return {"ok": True, "note": "The agent may make pictures on its own this session.", "state": d}
        if action == "keep":
            n = body.get("n", d["versions"][-1]["n"] if d["versions"] else None)
            v = next((x for x in d["versions"] if x.get("n") == n), None)
            if v is None:
                return {"ok": False, "error": "no such version"}
            v["verdict"] = "keep"
            kept = folder(h) / "kept"
            kept.mkdir(parents=True, exist_ok=True)
            src = image_path(int(n), h)
            if src.exists():
                shutil.copyfile(src, kept / src.name)
            save(d, h)
            return {"ok": True, "kept": int(n), "state": d}
        if action == "pick":
            n = body.get("n")
            s = next((x for x in d["samples"] if x.get("n") == n), None)
            if s is None:
                return {"ok": False, "error": "no such sample"}
            d["versions"].append(dict(s, picked=True))
            d["samples"] = []
            d["pinned"] = None
            save(d, h)
            return {"ok": True, "n": n, "state": d}
        # make / again / change: one new version (or a row of samples)
        dark = _dark_ok(d, by, env)
        if dark == "ask":
            return {"ok": False, "ask": True, "error": "May I make pictures on my own this session? Say yes and I will."}
        if dark:
            return {"ok": False, "error": dark}
        row, why = _engine_ok(d, env, free, h, rest_press)
        if row is None:
            return {"ok": False, "error": why}
        need_rest = rest_press and row.get("kind") == "comfy" and row["fit"] != "fits"
        last = d["versions"][-1] if d["versions"] else None
        if action == "again":
            if last is None:
                return {"ok": False, "error": "Nothing to make again yet."}
            brief, base = last["brief"], last.get("base")
        else:
            brief = str(body.get("brief") or d.get("brief") or "").strip()[:BRIEF_MAX]
            if action == "change" and last is not None:
                brief = (last["brief"] + " " + str(body.get("change") or "")).strip()[:BRIEF_MAX] \
                    if body.get("change") else brief
            base = last["n"] if (action == "change" and last) else None
            if not brief:
                return {"ok": False, "error": "Say or type what to make first."}
        d["brief"] = brief
        if body.get("reason"):
            d["reason"] = str(body["reason"])[:200]
        if (d.get("job") or {}).get("engine"):
            return {"ok": False, "error": "One picture at a time: a job is still drawing."}
        count = max(1, min(SAMPLES, int(body.get("samples") or 1)))
        seed = int(time.time() * 1000) % 1_000_000
        rest_plan = rest_w = None
        if need_rest:
            rr = crissa_render_rest
            if [x for x in rr.read_record(h or home(), folder(h)).get("down") or [] if x in ("face", "brain")]:
                return {"ok": False, "error": "Press %s first: an earlier rest has not come back." % rr.BACK_LABEL}
            rest_w = _rest_world(h, env)
            rest_plan = rr.roads(h or home(), env, rest_w)
            if rest_plan["problem"]:
                return {"ok": False, "error": rest_plan["problem"]}
            if rr.mode(env) == "report":
                words = rr.report_words(rest_plan, row["label"])
                _rest_log(h)("rest: report t=%.3f engine=%s: %s" % (_now(), row["id"], words))
                _rest_record(h, state="report", words=words, down=[], engine=row["id"])
                save(d, h)
                return {"ok": True, "report": True, "engine": row["label"], "note": words}
        if row.get("kind") == "comfy":
            # a real engine: the job on its own thread; ComfyUI is started for it and stopped after it
            d["job"] = {"engine": row["id"], "face": "" if row.get("beside_her") and not need_rest else JOB_FACE,
                        "started": time.time(), "session": SESSION, "brief": brief}
            if need_rest:
                d["job"]["rest"] = True
            d["error"] = ""
            if use_id:
                d["used"] = (list(d.get("used") or []) + [use_id])[-INBOX_MAX * 2:]
            if by == "crissa" and presence(d)["state"] == "left":
                dk = d.get("dark") or {}
                today = time.strftime("%Y-%m-%d")
                dk["count"] = (int(dk.get("count") or 0) if dk.get("day") == today else 0) + 1
                dk["day"] = today
                d["dark"] = dk
            save(d, h)
            job_env = dict(os.environ) if env is None else env
            job_env = comfy_env(h, job_env)      # the runner (hand-set, render.json or pulled) + models (switches off: as is)
            if need_rest:
                _rest_record(h, state="resting", words="Resting %s for this draw." % crissa_render_rest._both(rest_plan),
                             down=[], engine=row["id"], plan=rest_plan)
                return {"ok": True, "queued": True, "rest": True, "engine": row["label"],
                        "_job": lambda: _rest_draw(row, brief, seed, by, base, count, h, job_env, use_id, rest_plan, rest_w),
                        "note": "Resting %s, then drawing on %s: what rests comes back after the draw." % (
                            crissa_render_rest._both(rest_plan), row["label"])}
            return {"ok": True, "queued": True, "engine": row["label"],
                    "_job": lambda: _comfy_draw(row, brief, seed, by, base, count, h, job_env, use_id),
                    "note": "Drawing on %s: one job, then the engine stops." % row["label"]}
        # a running job's state: an engine on the card puts her face on tiles for the job (the page and the row say so);
        # the stub needs no card, so her face stays as it is, and it draws at once
        d["job"] = {"engine": row["id"], "face": JOB_FACE if float(row.get("vram_gib") or 0) > 0 else "",
                    "started": time.time()}
        made = []
        if count > 1:
            d["samples"] = []
            for i in range(count):
                s = _new_version(d, row, brief, seed + i, by, base, h, sample_of=True)
                d["samples"].append(s)
                made.append(s["n"])
        else:
            v = _new_version(d, row, brief, seed, by, base, h, src=use_id)
            d["versions"].append(v)
            d["versions"] = d["versions"][-STRIP_MAX:]
            made.append(v["n"])
        if by == "crissa" and presence(d)["state"] == "left":
            dk = d.get("dark") or {}
            today = time.strftime("%Y-%m-%d")
            dk["count"] = (int(dk.get("count") or 0) if dk.get("day") == today else 0) + 1
            dk["day"] = today
            d["dark"] = dk
        d["job"] = None                                # the stub is done: the drawn head would return here
        if use_id:
            d["used"] = (list(d.get("used") or []) + [use_id])[-INBOX_MAX * 2:]
        save(d, h)
        return {"ok": True, "made": made, "state": d}


def view(h=None, env=None, free="read", updates=None, engine_updates=None) -> dict:
    """GET /v1/render: everything the page draws. "updates" = the Updates section's program rows (lib/crissa_render_updates;
    a warm cache means no call to GitHub); "engine_updates" = offered render engine rows; a test passes them in."""
    d = load(h)
    if _clear_stale(d):
        with _LOCK:
            dd = load(h)
            if _clear_stale(dd):
                save(dd, h)
    f = card_free_gib() if free == "read" else free
    eng = engines(f, env, h=h, wait=False, job_engine=str((d.get("job") or {}).get("engine") or ""))
    rest = _rest_view(d, eng["engines"], h, env)     # None with CRISSA_RENDER_REST_FOR_DRAW off: the view carries no such key
    return {**({} if rest is None else {"rest": rest}), "ok": True, "versions": d["versions"], "samples": d["samples"], "brief": d["brief"],
            "reason": d["reason"], "engine": d["engine"] or next((e["id"] for e in eng["engines"] if e["wired"]), ""),
            "groups": eng["groups"], "engines": eng["engines"], "card": eng["card"], "agent": _agent_name(), "presence": presence(d),
            "beat_s": BEAT_S, "draws_her": True, "job": d.get("job"), "tiles_words": tiles_words(env),
            "error": d.get("error") or "", "inbox": inbox(d, h, env), "creative": creative_on(env),
            "updates": crissa_render_updates.rows(h, env=env) if updates is None else updates,
            "engine_updates": crissa_render_updates.engine_rows(h, env=env) if engine_updates is None else engine_updates,
            "updates_control": crissa_render_updates.control(h, env),
            "newest_runner": _newest_view(h, env),
            "keep_dir": str(folder(h) / "kept") if _flag("CRISSA_RENDER_KEEP_HOVER", env, "1") in ("1", "true", "yes", "on") else "",
            "runner_item": dict(crissa_item_update.status(_runner_item(h)), align=_align_view(h, env))}


def _newest_view(h=None, env=None) -> dict:
    """The choice's part of the view: {"on": False} when off with a tested runner; on: the release on offer and its line."""
    try:
        return crissa_render_newest.view_part(h, env, _runner_item(h, env))
    except Exception:  # noqa: BLE001
        return {"on": crissa_render_newest.chosen(h, env)}


def qt_glass_is_wall(h=None) -> bool:
    """True when the Qt glass is this machine's Wall (kept for the glass's own reads; since 06:35 the page always draws
    her in its fixed box while full, and the glass hides her window then)."""
    try:
        import crissa_menu
        return bool(crissa_menu._qt_wall(Path(h) if h else Path(home())))
    except Exception:  # noqa: BLE001
        return False


def menu_presence(h=None) -> dict:
    """What GET /v1/menu carries for the glass and the Wall page: {"state"}; {} with the switch off."""
    if not on():
        return {}
    return presence(load(h))
