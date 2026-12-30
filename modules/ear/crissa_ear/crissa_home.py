"""Where Crissa keeps its own state: one directory, resolved in one place (2026-09-26).

Every shipped module used to build its flag, lock, pref and cache paths from a
private directory spelled inline, so the exporter's scrub reported the house's
home in ten files of the wall pack. Now they all ask here, and nothing shipped
spells a path.

Resolution, first match wins:
  1. `CRISSA_HOME` in the environment.
  2. `state_home` in the avatar manifest beside this code
     (`avatars/crissa/manifest.json`). The house's own manifest names the
     directory the house has always used, so the house runs byte-for-byte as
     before; the exporter drops the key from a pack's copy.
  3. `~/.crissa`.

Read ONCE at import, like `house_wall_prefs.PATH`: the wall, the float, the
conductor and house-speak all import this module, so they stay on one directory
as long as no unit sets the variable for only one.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

MANIFEST = Path(__file__).resolve().parent.parent / "avatars" / "crissa" / "manifest.json"
DEFAULT_DIRNAME = ".crissa"


def home(env: dict | None = None, manifest: Path | None = None) -> Path:
    """The state directory. `env` and `manifest` are for tests; callers use HOME."""
    e = os.environ if env is None else env
    got = str(e.get("CRISSA_HOME") or "").strip()
    if got:
        return Path(got).expanduser()
    try:
        cfg = json.loads((MANIFEST if manifest is None else manifest).read_text(encoding="utf-8"))
        got = str(cfg.get("state_home") or "").strip()
    except (OSError, ValueError, AttributeError):
        got = ""
    if got:
        return Path(got).expanduser()
    return Path.home() / DEFAULT_DIRNAME


HOME = home()


# THIS MACHINE'S OWN PATHS LIVE IN CONFIG, NEVER IN CODE (the User 2026-10-06): an interpreter, a model
# cache, a record file the house keeps outside its state directory. The house names them in
# `config/house-machine.json`; a pack carries no such file (the exporter ships named config files only),
# so every caller falls back to a default under this install's own state directory or the user's
# caches. An environment variable, where the caller reads one, still wins over both.
HOUSE_MACHINE = Path(__file__).resolve().parent.parent / "config" / "house-machine.json"


def house_value(key: str, paths: Path | None = None) -> str:
    """This machine's value for `key` from config/house-machine.json, or "" when the file or the key is absent."""
    try:
        cfg = json.loads((HOUSE_MACHINE if paths is None else paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    got = cfg.get(key) if isinstance(cfg, dict) else None
    return got.strip() if isinstance(got, str) else ""


# HER NAME ON THIS INSTALL (the Crissa merge, 2026-10-11): the product and the character are Crissa in a pack (the
# User 2026-10-10, trademark); the house keeps its own name for her, named in config/house-machine.json `her_name`,
# so the merged tree shows the house exactly what it showed before. A pack carries no such file.
PACK_NAME = "Crissa"


def install_name(paths: Path | None = None) -> str:
    """The install's own name for her: the house's (config `her_name`), else Crissa. The agent record's default (no recursion)."""
    return house_value("her_name", paths) or PACK_NAME


def her_name(paths: Path | None = None) -> str:
    """Her name as this install shows and says it: the worn AGENT's when the agent record is on and a non-Crissa agent is
    picked (PLAN-20261031-agent-switcher-v2 landing 2; kill CRISSA_AGENT_RECORD unset), else the install's own."""
    if paths is None:
        rec = _worn_agent()
        if rec is not None:
            return str(rec["name"])
    return install_name(paths)


def her_pronoun(kind: str = "subject") -> str:
    """she / her / her for Crissa, the worn agent's otherwise (kind: subject | object | possessive)."""
    rec = _worn_agent()
    pro = (rec or {}).get("pronoun") or {"subject": "she", "object": "her", "possessive": "her"}
    return str(pro.get(kind) or {"subject": "she", "object": "her", "possessive": "her"}[kind])


_AGENT_CACHE: dict = {"t": 0.0, "rec": None}

# AGENT TEXT (landing 2's literal pass, 2026-11-08): the shown and spoken lines that say "Crissa" and she/her are written once, as
# today, and put through agent_text() where they leave a module. With no worn non-Crissa agent the filter returns the string
# unchanged (byte-identical, the house included); with one it swaps the name and the pronouns. "her" is ambiguous (the object of
# a verb or the possessive): the rule reads the next word and a test pins it over every real line in the files converted.
import re as _re

_CRISSA_NAME = _re.compile(r"\bCrissa\b(?!\s+(?:Kit|Tools|launcher|\d))")
_HER_OBJECT = _re.compile(
    r"\bher\b(?=\s*(?:[.,;:!?)\]]|$)|(?=\s+(?:to|again|back|first|in|on|at|for|if|and|or|but|so|with|from|about|as|up|down|out|off|"
    r"then|than|before|after|when|while|by|is|are|was|can|will|listening|speaking|know)\b))", _re.I)


def agent_text(s: str, rec: dict | None = None) -> str:
    rec = rec if rec is not None else _worn_agent()
    if not rec or not isinstance(s, str) or not s:
        return s
    pro = rec.get("pronoun") or {}
    subj, obj, poss = pro.get("subject", "she"), pro.get("object", "her"), pro.get("possessive", "her")

    def cap(w: str, like: str) -> str:
        return w[:1].upper() + w[1:] if like[:1].isupper() else w
    # a PRODUCT name is not the agent (Crissa Kit, Crissa Tools, Crissa launcher, Crissa 1.0.27: left as written), and the
    # name goes in literally (a function replacement: no backslash or group syntax of a name is ever read)
    name = str(rec["name"])
    out = _CRISSA_NAME.sub(lambda _m: name, s)
    out = _re.sub(r"\bherself\b", lambda m: cap(obj + "self", m.group(0)), out, flags=_re.I)
    out = _re.sub(r"\bhers\b", lambda m: cap(poss if poss.endswith("s") else poss + "s", m.group(0)), out, flags=_re.I)
    out = _re.sub(r"\bshe\b", lambda m: cap(subj, m.group(0)), out, flags=_re.I)
    out = _HER_OBJECT.sub(lambda m: cap(obj, m.group(0)), out)
    out = _re.sub(r"\bher\b", lambda m: cap(poss, m.group(0)), out, flags=_re.I)
    return out


def worn_agent_public() -> dict | None:
    """What a page needs to word itself for the worn non-Crissa agent: {name, pronoun}, else None (the pages stay as written)."""
    rec = _worn_agent()
    return {"name": rec["name"], "pronoun": dict(rec["pronoun"])} if rec else None


AGENT_TEXT_KEYS = frozenset({"ask", "note", "why", "error", "lines", "label", "how", "range", "about", "hint", "help", "detail"})
AGENT_TEXT_SKIP = frozenset({"looks", "libraries", "rows", "people", "persons", "list"})


INIT_TEXT_KEYS = AGENT_TEXT_KEYS | {"body", "mic_line", "title", "what", "line", "summary", "text", "say", "eyebrow"}


def agent_tree(obj, rec: dict | None = None, _key: str = "", keys: frozenset | None = None):
    """agent_text over the text-bearing values of a view / result (keys in AGENT_TEXT_KEYS), never inside AGENT_TEXT_SKIP
    subtrees (a library's title is its product name). No worn agent: the object itself, untouched."""
    rec = rec if rec is not None else _worn_agent()
    if not rec:
        return obj
    keys = AGENT_TEXT_KEYS if keys is None else keys
    if isinstance(obj, dict):
        return {k: (x if k in AGENT_TEXT_SKIP else agent_tree(x, rec, k, keys)) for k, x in obj.items()}
    if isinstance(obj, list):
        return [agent_tree(x, rec, _key, keys) for x in obj]
    if isinstance(obj, str) and _key in keys:
        return agent_text(obj, rec)
    return obj


def _worn_agent():
    """The worn non-Crissa agent's record, or None (switch off, no pick, Crissa). Re-read at most every 2 s."""
    import time
    try:
        import crissa_agent_record as ar
        if not ar.enabled():
            return None
        now = time.monotonic()
        if now - _AGENT_CACHE["t"] > 2.0:
            r = ar.active()
            _AGENT_CACHE.update(t=now, rec=None if r["id"] == ar.DEFAULT_ID else r)
        return _AGENT_CACHE["rec"]
    except Exception:  # noqa: BLE001  a record that cannot be read is Crissa, never a broken name
        return None


# THE COMPOSER'S ADDRESS (the User 2026-10-07: "the Composer button now links out to store.zoeyos.dev"). A pack
# has no Composer of its own; its button opens the Crissa store. The house keeps its own Composer
# (config/house-machine.json composer_url). Either can be overridden with CRISSA_COMPOSER_URL.
# TODO(crissa-rename 2026-10-09): the store moves to store.crissa.ai once that host exists; until then the
# working address stays store.zoeyos.dev.
COMPOSER_STORE = "https://store.zoeyos.dev"
# ONE NAME, ONE PAGE (the User 2026-10-12: "the Composer arrow takes everyone to a page called Director on
# store.zoeyos.dev ... says nothing about a Composer anywhere - should we call that link something else"). A pack has
# no Composer, so the key that leaves the Wall for the store is called Store and opens the store's catalog (its
# /store/ path), never the Director's portrait upload. The house keeps its own Composer and its name. Off:
# CRISSA_STORE_LINK=0 (the key says Composer again and opens the store's front door).
STORE_PAGE_PATH = "/store/"


def store_link_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_STORE_LINK", "1")).strip().lower() not in ("0", "false", "no", "off")


def composer_url(env: dict | None = None, paths: Path | None = None) -> str:
    """Where the Composer button goes: CRISSA_COMPOSER_URL when set, else this machine's composer_url
    (config/house-machine.json: the house's own Composer), else the Crissa store's catalog."""
    e = os.environ if env is None else env
    got = str(e.get("CRISSA_COMPOSER_URL") or "").strip()
    store = COMPOSER_STORE + STORE_PAGE_PATH if store_link_on(e) else COMPOSER_STORE
    return got or house_value("composer_url", paths) or store


def is_store(url: str) -> bool:
    """Is this address the Crissa store (any page of it)?"""
    u = str(url or "").strip()
    return u == COMPOSER_STORE or u.startswith(COMPOSER_STORE + "/")


def leave_label(env: dict | None = None, paths: Path | None = None) -> str:
    """The key's name: Store when it opens the Crissa store, Composer when it opens a Composer (the house's own,
    or the person's CRISSA_COMPOSER_URL)."""
    return "Store" if store_link_on(env) and is_store(composer_url(env, paths)) else "Composer"


# BUILD 25 (the User 2026-12-04: "relabel that linkout from Store to Website"): the key that left for the store opens the
# website's home page (the store host redirected there already). Kill CRISSA_MENU_WEBSITE=0 (the store's catalog, Store).
WEBSITE_URL = "https://crissa.ai/"


def website_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_MENU_WEBSITE", "1")).strip().lower() not in ("0", "false", "no", "off")


def leave_url(wall_from: str = "", env: dict | None = None, paths: Path | None = None) -> str:
    """composer_url(), and when that is the store, its catalog named with the Wall to come back to (`from`: the
    store's "Try this loop on your wall" and its way back use it; the store takes a loopback or private origin only,
    store_page.safe_wall_origin)."""
    url = composer_url(env, paths)
    if not (store_link_on(env) and is_store(url)):
        return url
    if website_on(env):
        return WEBSITE_URL
    origin = str(wall_from or "").strip()
    if not origin:
        try:
            import crissa_ports
            origin = crissa_ports.url("player", env)
        except Exception:  # noqa: BLE001  no port table: the catalog, without a way back
            origin = ""
    from urllib.parse import quote
    tail = ("?from=" + quote(origin.rstrip("/"), safe="")) if origin else ""
    return COMPOSER_STORE + STORE_PAGE_PATH + tail


def is_house(manifest: Path | None = None) -> bool:
    """Is this the house's own install? Its avatar manifest names `state_home`; the
    exporter drops that key from every pack (2026-09-28). The house keeps laws a pack
    must not: its wall never opens a link through the system opener, because the only
    browser besides the User's is the glass's own."""
    try:
        cfg = json.loads((MANIFEST if manifest is None else manifest).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(str((cfg or {}).get("state_home") or "").strip())


# A START THAT FINDS A PART MISSING ASKS FIRST (build 30, the User 2026-12-23: "The software will not do it on its own",
# "except for setup of course"). CRISSA_START_ASKS_FIRST = 1 (default) | report | 0. After Setup has finished on this home
# a start installs nothing by itself: it says what is missing, the one key or command, and that nothing is downloaded
# until the person acts. Before Setup has finished every road stays as it was (that is Setup). report = today's installs
# plus one logged line "a start would ask first: <part>"; 0 = today's bytes.
def start_asks_mode(env=None) -> str:
    """'1', 'report' or '0'. Anything unreadable is '1'."""
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_START_ASKS_FIRST", "1")).strip().lower()
    if raw in ("0", "off", "false", "no"):
        return "0"
    return "report" if raw == "report" else "1"


def setup_finished(home_dir=None) -> bool:
    """Setup has finished on this home: init.json says done. Missing, unreadable or not done = not finished."""
    try:
        return bool(json.loads((Path(home_dir or HOME) / "init.json").read_text(encoding="utf-8")).get("done"))
    except (OSError, ValueError, AttributeError):
        return False


def start_asks_first(part: str, env=None, home_dir=None, log=None) -> bool:
    """True when a start must NOT fetch `part` by itself: the switch is 1 and Setup has finished. In report mode
    the line 'a start would ask first: <part>' is logged (`log`, else stderr) and False is returned (today's install)."""
    mode = start_asks_mode(env)
    if mode == "0" or not setup_finished(home_dir):
        return False
    if mode == "report":
        import sys
        (log or (lambda m: print(m, file=sys.stderr, flush=True)))("a start would ask first: %s" % part)
        return False
    return True

# The glass's own browser profile (the player's Brave). Every other browser on the
# box is the User's: the wall never opens its URLs there, and a chip never spawns on it.
BROWSER_PROFILE = HOME / "display"


def is_own_browser(text: str | None) -> bool:
    """Does this command line, path or option string name the glass's own browser
    profile? Compared as spelled and as resolved, so a symlinked home still matches."""
    s = str(text or "")
    if not s:
        return False
    if str(BROWSER_PROFILE) in s:
        return True
    try:
        r = str(BROWSER_PROFILE.resolve())
    except OSError:
        return False
    return r != str(BROWSER_PROFILE) and r in s


# SECURITY: ON / ID-ONLY / OFF (round 17, the User 2026-10-13: "lets put in an off toggle for face and voice ID on the
# chat ... This is a chatbot which could perform way better with default security off", then "we want default to be
# hybrid ID mode and secure ON to be as is now with only User words and only User face to access User mode. Maybe then
# On, ID-only, Off"). .101 on 2026-10-13 dropped his own words as `no_emb`, held a house command `await_voice` at
# user_voice_sim 0.478, and took 5-10 s to get a line through. One setting, three positions, in <state home>/security.json:
#   on       today's behaviour exactly: User mode only from his voice AND his face, checked every turn; guest limits;
#            Secure and Double Secure as before
#   id_only  THE DEFAULT, also on an install that never chose: voice and face recognition run AFTER a turn is sent and
#            label it ("probably <name>") on the log and for her reference; nothing in the chat waits on them or is
#            decided by them; before a tool call or a house action his face must be at the camera
#   off      no identity check and no gate anywhere; the ear runs no voice recognition at all
# The house is always `on` (it keeps its own identity system). Kill: CRISSA_SECURITY_DEFAULT_IDONLY=0 makes the default
# `on` (round 16's behaviour on an install that never chose); a choice already saved stands.
SECURITY_FILE = "security.json"
SECURITY_MODES = ("on", "id_only", "off")
# ONE TOGGLE (round 17 follow-ups, the User 2026-10-13: "this is all on machines that do not have Secure mode handled.
# I fear this may wreck that logic if not included in the Security switch now. Secure goes away with no door watcher
# anyway. Then the question becomes FF always or FF only for session or none at all ... the camera connection at init
# can decide which logic tree it sits in but you need to handle both with a universal toggle"). Secure and Double
# Secure are positions of this same setting, above On, and only on a camera that turns (presence's camera kind,
# crissa_presence.fixed_cam: Setup's camera-kind.json, else the camera's own pan kind):
#   both trees     off < id_only (the default) < on
#   turning only   on < secure (today's Secure exactly: the camera on the door, AUTH held, the door tripwire)
#                     < double_secure (today's password hold: faces at the door do not end it)
# security_mode() still answers on | id_only | off - Secure is On plus the door - so every round-17 gate reads it as
# before. Presence keeps executing Secure (its own look to raise it, its tripwire, its password) and writes every edge
# of its flag back here (crissa_presence.service._security_sync), so the toggle and the lamp cannot disagree. A saved
# Secure on a camera that no longer turns reads On, with a note. Kill: CRISSA_SECURITY_ONE_TOGGLE=0 (round 17: three
# positions, Secure its own key, greyed outside On).
SECURITY_POSITIONS = ("off", "id_only", "on", "secure", "double_secure")       # low to high
SECURE_POSITIONS = ("secure", "double_secure")
SECURITY_LABELS = {"on": "On", "id_only": "ID-only", "off": "Off", "secure": "Secure", "double_secure": "Double Secure"}
SECURITY_ABOUT = {
    "on": "Only your voice and your face open User mode, checked on every turn; anyone else is a guest. Changing a "
          "setting needs your face at the camera.",
    "id_only": "Anyone at this computer talks to her; she learns who after each line. Tools and house actions need "
               "your face at the camera.",
    "off": "No identity checks at all; this computer's own lock is the security.",
    "secure": "On, and the camera watches the door: you stay the User for whoever is in the room until a known face "
              "comes to the door. Turning it on looks for you at your seat first.",
    "double_secure": "Secure held by this computer's login password: faces at the door do not end it. Lowering it "
                     "needs your face at the camera.",
}
SECURITY_FIXED_NOTE = "Secure needs a camera that can turn to the door; this camera does not turn, so Security is On."
# NO DOOR WATCH ON THIS CAMERA (round 26, the User 2026-10-16 on .101's fixed Elgato: "The dot should offer that no 360
# camera is connected so door watch not available"). Kill: CRISSA_SECURITY_NO_DOOR_NOTE=0.
SECURITY_NO_DOOR_NOTE = "No turning (360) camera is connected, so door watch (Secure) is not available."
SECURITY_NO_DOOR_ON = os.environ.get("CRISSA_SECURITY_NO_DOOR_NOTE", "1").strip().lower() not in ("0", "false", "no", "off")
_OFFS = ("0", "false", "no", "off")
_SEC_CACHE: dict = {}


# A LAPTOP DEFAULTS TO OFF (round 28, the User 2026-10-17 on .101: "I put security off so it was usable ... Maybe on a
# laptop we default to security off but keep the same init routine for if turned on"). An install that never chose, on
# a camera not known to turn (a laptop's, a webcam's crop-only pan, or none: presence's camera-kind.json, the record
# Setup's room step reads), starts Off; Setup still banks his face and voice, so On works the day he turns it on (a
# 30 s session there, crissa_presence.laptop_auth). A camera that turns keeps ID-only. Kill:
# CRISSA_LAPTOP_SECURITY_OFF=0 (round 27: ID-only on every camera).
def camera_kind_record(home_dir: Path | None = None) -> dict:
    try:
        rec = json.loads((Path(home_dir or HOME) / "presence" / "camera-kind.json").read_text(encoding="utf-8"))
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def kind_turns(rec: dict) -> bool:
    """Does a camera-kind record say the camera TURNS? A motor does; a measured move counts only on a camera whose pan is
    not a crop (round 39, .101 round 38 N14: the fixed Elgato Facecam 4K's digital pan "moved the picture", presence
    wrote fixed false, and Security flipped Off -> ID only with no one choosing). Kill CRISSA_DIGITAL_NEVER_TURNS=0."""
    kind = str((rec or {}).get("kind") or "").strip().lower()
    if kind == "motor":
        return True
    if (rec or {}).get("fixed") is not False:
        return False
    if kind in ("digital", "none") and str(os.environ.get("CRISSA_DIGITAL_NEVER_TURNS", "1")).strip().lower() not in _OFFS:
        return False
    return True


def camera_known_to_turn(home_dir: Path | None = None) -> bool:
    return kind_turns(camera_kind_record(home_dir))


def security_default(env: dict | None = None, home_dir: Path | None = None) -> str:
    """The mode on an install that never chose: off on a laptop (a camera not known to turn), else id_only; on with
    CRISSA_SECURITY_DEFAULT_IDONLY=0."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_SECURITY_DEFAULT_IDONLY", "1")).strip().lower() in _OFFS:
        return "on"
    if str(e.get("CRISSA_LAPTOP_SECURITY_OFF", "1")).strip().lower() not in _OFFS and not camera_known_to_turn(home_dir):
        return "off"
    return "id_only"


# LIGHT ID (b30 12-18, the User: "important we preserve the no constant FF mode for laptop though. If we do it must be low
# res maybe every 30secs as it is intrusive. For docs exports it is a minimum"; his 11-09 words above: "The constant FF
# was heavy on laptops"). ID-only on a camera not known to turn (the test security_default uses) no longer looks at a
# face once a second: the oracle takes ONE low-resolution look every CRISSA_LIGHT_ID_EVERY_S (30) seconds at
# CRISSA_LIGHT_ID_WIDTH (320) pixels wide, and a fresh look the moment a document export asks for one
# (CRISSA_EXPORT_FRESH_FACE). The last look stands for talk for CRISSA_LIGHT_ID_WINDOW_S (45) seconds, which must hold
# one cadence and a late look. A turning camera (his own Wall), the house and any other security mode keep today's
# loop. Kill: CRISSA_LIGHT_ID=0.
def _light_num(e: dict, key: str, default: float, lo: float) -> float:
    try:
        return max(lo, float(str(e.get(key, default)).strip()))
    except (TypeError, ValueError):
        return float(default)


def light_id_on(env: dict | None = None, home_dir: Path | None = None) -> bool:
    """Is this machine on light ID: the switch on, not the house, Security ID-only, and a camera not known to turn."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_LIGHT_ID", "1")).strip().lower() in _OFFS or is_house():
        return False
    try:
        if security_mode(env, home_dir) != "id_only":
            return False
        return not camera_known_to_turn(home_dir)
    except Exception:  # noqa: BLE001  any doubt keeps today's loop
        return False


def light_id_every_s(env: dict | None = None) -> float:
    return _light_num(os.environ if env is None else env, "CRISSA_LIGHT_ID_EVERY_S", 30.0, 5.0)


def light_id_width(env: dict | None = None) -> int:
    return int(_light_num(os.environ if env is None else env, "CRISSA_LIGHT_ID_WIDTH", 320.0, 160.0))


def light_id_window_s(env: dict | None = None) -> float:
    """How long a look stands for talk: never under one and a half cadences (a 30 s cadence needs about 45 s)."""
    e = os.environ if env is None else env
    return max(_light_num(e, "CRISSA_LIGHT_ID_WINDOW_S", 45.0, 5.0), 1.5 * light_id_every_s(e))


# SECURITY AT SETUP, ON A HIGH-END MACHINE WITH A TURNING CAMERA, AFTER LOADING (the User 2026-11-09 ~02:15: "On with
# moving camera on high system. The constant FF was heavy on laptops. Here constant FF isnt bad. Was mostly about the
# initial user experience over on macbook ver as it cached the loops ... put that on delay until the caching of loops
# is complete ... clicking here will initiate security mode in 10 mins after loading is complete").
#   - the PRE-SELECTED answer at Setup: `on` when the camera turns AND this computer's own check (machine.json: tier
#     `local`, permission `allow`, i.e. every measured stage cleared its bar) says high-end; else security_default().
#     A skipped check measured nothing, so it is not high-end. Kill CRISSA_SECURITY_HIGH_END_ON=0 (security_default).
#   - what Setup chooses is NOT applied at once: it is written to security-pending.json and applied by the launcher's
#     watch (security_pending_tick) once the mouth-patch build is done / stopped / gone, plus CRISSA_SECURITY_DELAY_S
#     (600), and at the latest CRISSA_SECURITY_MAX_WAIT_S (5400 = 90 min) after it was chosen. A person's own choice
#     since then (security.json written after the pending one, by anyone but Setup) cancels it. Kill
#     CRISSA_SECURITY_AFTER_LOADING=0 (applied at the step's end, at once).
PENDING_FILE = "security-pending.json"


def machine_high_end(home_dir: Path | None = None) -> bool:
    try:
        rec = json.loads((Path(home_dir or HOME) / "machine.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(rec, dict) and rec.get("tier") == "local" and rec.get("permission") == "allow"


def security_setup_default(env: dict | None = None, home_dir: Path | None = None) -> str:
    e = os.environ if env is None else env
    base = security_default(env, home_dir)
    if str(e.get("CRISSA_SECURITY_HIGH_END_ON", "1")).strip().lower() in _OFFS or is_house():
        return base
    if camera_known_to_turn(home_dir) and machine_high_end(home_dir):
        return "on"
    return base


def after_loading_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_SECURITY_AFTER_LOADING", "1")).strip().lower() not in _OFFS


def _fnum(e: dict, key: str, default: float) -> float:
    try:
        return float(str(e.get(key, default)))
    except ValueError:
        return float(default)


def security_pending(home_dir: Path | None = None) -> dict:
    try:
        d = json.loads((Path(home_dir or HOME) / PENDING_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and d.get("mode") else {}


def _write_pending(rec: dict, home_dir: Path | None = None) -> None:
    p = Path(home_dir or HOME) / PENDING_FILE
    tmp = p.with_name(p.name + ".tmp")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def security_pending_clear(home_dir: Path | None = None) -> None:
    try:
        (Path(home_dir or HOME) / PENDING_FILE).unlink()
    except OSError:
        pass


def security_choose(mode: str, by: str = "Setup", home_dir: Path | None = None, env: dict | None = None,
                    now: float | None = None) -> dict:
    """Setup's Security answer: written now (the kill, or the house) or, by default, pending until loading is done."""
    import time as _t
    e = os.environ if env is None else env
    m = str(mode or "").strip().lower().replace("-", "_")
    allowed = SECURITY_POSITIONS if one_toggle(e) else SECURITY_MODES
    if m not in allowed:
        return {"ok": False, "error": "unknown security mode %r" % mode}
    # only the positions that WATCH (On and above: the constant face finding) wait for her loops; Off and ID-only cost
    # nothing, so they are written now; and with the kill every answer is written now
    if not after_loading_on(e) or SECURITY_POSITIONS.index(m) < SECURITY_POSITIONS.index("on"):
        security_pending_clear(home_dir)
        return dict(set_security_mode(m, by=by, home_dir=home_dir), pending=False)
    t = _t.time() if now is None else now
    _write_pending({"mode": m, "by": by, "set_at": t, "delay_s": _fnum(e, "CRISSA_SECURITY_DELAY_S", 600.0),
                    "max_wait_s": _fnum(e, "CRISSA_SECURITY_MAX_WAIT_S", 5400.0), "finished_at": 0.0}, home_dir)
    return {"ok": True, "mode": m, "pending": True}


def loading_finished(home_dir: Path | None = None, now: float | None = None) -> bool:
    """The mouth-patch build is done, stopped at its disk budget, or its process is gone; no build at all (a cache that
    never ran) counts as finished. Read from the build's own progress.json (<state home>/cache/mouth-patch/<print>/, or
    HOUSE_MOUTH_PATCH_DISK_DIR): NOT through crissa_build, so the painter's import closure (mouth_patch.PAINT_MODULES,
    tests/test_mouth_patch_print_20261108) does not grow a module the painter never loads."""
    root = Path(os.environ.get("HOUSE_MOUTH_PATCH_DISK_DIR") or (Path(home_dir or HOME) / "cache" / "mouth-patch"))
    best = None
    try:
        for d in os.scandir(root):
            if d.is_dir():
                try:
                    st = json.loads((Path(d.path) / "progress.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(st, dict) and (best is None or float(st.get("at") or 0) > float(best.get("at") or 0)):
                    best = st
    except OSError:
        return True
    if not best:
        return True
    if best.get("done") or best.get("stopped"):
        return True
    try:
        os.kill(int(best.get("pid") or 0), 0)
    except (OSError, ValueError, TypeError):
        return True                                   # its process is gone
    return False


def security_pending_tick(home_dir: Path | None = None, now: float | None = None, env: dict | None = None) -> str:
    """One look at the pending Security answer: "" (none), "cancelled", "waiting", or "applied:<mode>"."""
    import time as _t
    pend = security_pending(home_dir)
    if not pend:
        return ""
    t = _t.time() if now is None else now
    rec = security_record(home_dir)
    if rec and float(rec.get("at") or 0) > float(pend.get("set_at") or 0) and not str(rec.get("by") or "").startswith("Setup"):
        security_pending_clear(home_dir)                       # a person's choice since then wins
        return "cancelled"
    if not pend.get("finished_at") and loading_finished(home_dir, t):
        pend["finished_at"] = t
        _write_pending(pend, home_dir)
    due = (pend["finished_at"] + float(pend.get("delay_s") or 0)) if pend.get("finished_at") else None
    cap = float(pend.get("set_at") or 0) + float(pend.get("max_wait_s") or 0)
    if not ((due is not None and t >= due) or t >= cap):
        return "waiting"
    got = set_security_mode(str(pend["mode"]), by="Setup (after loading)", home_dir=home_dir)
    security_pending_clear(home_dir)
    return ("applied:%s" % pend["mode"]) if got.get("ok") else "cancelled"


def security_pending_line(home_dir: Path | None = None, now: float | None = None) -> str:
    """What the Done plate says while an answer is pending ('' = nothing)."""
    pend = security_pending(home_dir)
    if not pend:
        return ""
    label = SECURITY_LABELS.get(str(pend["mode"]), str(pend["mode"]))
    mins = int(round(float(pend.get("delay_s") or 0) / 60.0))
    return ("Security: %s, %d minutes after Crissa finishes loading her loops (at the latest %d minutes after Setup)."
            % (label, mins, int(round(float(pend.get("max_wait_s") or 0) / 60.0))))


def one_toggle(env: dict | None = None) -> bool:
    """Secure and Double Secure are positions of the Security toggle (ONE TOGGLE above); CRISSA_SECURITY_ONE_TOGGLE=0
    is round 17 before it. Never on the house (its Secure is its own)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_SECURITY_ONE_TOGGLE", "1")).strip().lower() not in _OFFS and not is_house()


def security_path(home_dir: Path | None = None) -> Path:
    return Path(home_dir or HOME) / SECURITY_FILE


def security_record(home_dir: Path | None = None) -> dict:
    """The saved record ({"mode", "by", "at", "note"}), {} when none or unreadable. One stat a call; re-read only when
    the file changed."""
    p = security_path(home_dir)
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    got = _SEC_CACHE.get(key)
    if got is None:
        try:
            got = json.loads(p.read_text(encoding="utf-8"))
            got = got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            got = {}
        _SEC_CACHE.clear()
        _SEC_CACHE[key] = got
    return dict(got)


def _saved_mode(home_dir: Path | None = None) -> str:
    return str(security_record(home_dir).get("mode") or "").strip().lower().replace("-", "_")


def security_mode(env: dict | None = None, home_dir: Path | None = None, manifest: Path | None = None) -> str:
    """on | id_only | off for this install (see SECURITY_MODES above). The house: always on. Read on every call (one
    stat, the file re-read only when it changed), so a change on the menu reaches the next turn with no restart.
    Secure and Double Secure are On (ONE TOGGLE)."""
    if is_house(manifest):
        return "on"
    got = _saved_mode(home_dir)
    if got in SECURE_POSITIONS:
        return "on"
    if got in SECURITY_MODES:
        return got
    d = security_default(env, home_dir)
    _keep_default(d, env, home_dir)
    return d


def _keep_default(mode: str, env: dict | None = None, home_dir: Path | None = None) -> None:
    """THE MODE NEVER CHANGES UNLESS A PERSON CHOOSES IT (round 39, .101 round 38 N14). Once Setup is done, the default
    the install starts with is written to security.json (by "the install's default") and said in the log, so a later
    reading of the camera can never move it. Kill CRISSA_SECURITY_DEFAULT_KEEP=0 (the default follows the camera)."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_SECURITY_DEFAULT_KEEP", "1")).strip().lower() in _OFFS:
        return
    try:
        done = bool(json.loads((Path(home_dir or HOME) / "init.json").read_text(encoding="utf-8")).get("done"))
    except (OSError, ValueError, AttributeError):
        done = False
    if not done:
        return
    got = set_security_mode(mode, by="the install's default", home_dir=home_dir,
                            note="kept at Setup's end so it changes only when a person chooses")
    if got.get("ok"):
        print("[security] the install's default is kept: %s (Security changes only when a person chooses)" % mode,
              flush=True)


def camera_turns(kind: str | None) -> bool | None:
    """True for a camera that turns, False for a fixed camera or none, None when not known (presence not asked yet)."""
    k = str(kind or "").strip().lower()
    if k in ("turns", "turning", "motor"):
        return True
    if k in ("fixed", "digital", "none", "no_camera"):
        return False
    return None


def camera_kind_of(presence: dict | None) -> str:
    """'turning' | 'fixed' | 'none' | '' from presence's published state: its Secure offer (fixed_cam.secure_offer,
    `camera` or `kind`), else a fixed look's face block."""
    p = presence if isinstance(presence, dict) else {}
    for src in (p, p.get("presence") if isinstance(p.get("presence"), dict) else {}):
        info = src.get("visit_lamp_info") if isinstance(src.get("visit_lamp_info"), dict) else {}
        offer = info.get("secure_offer") if isinstance(info.get("secure_offer"), dict) else {}
        for k in (offer.get("camera"), offer.get("kind")):
            t = camera_turns(k)
            if t is not None:
                return "turning" if t else ("none" if str(k).strip().lower() in ("none", "no_camera") else "fixed")
    face = p.get("face") if isinstance(p.get("face"), dict) else {}
    return "fixed" if face.get("fixed") else ""


# A LAPTOP'S SPOT CHECK (round 27, the User 2026-10-16: "If no auth, a 'face check requested' spot check"): presence
# on a camera that does not turn publishes visit_lamp_info.face_check "spot" (crissa_presence.laptop_auth), and its
# look is one picture matched now, so the sequence asks for that look instead of waiting on the published face block.
# Kill: CRISSA_LAPTOP_SPOT_CHECK=0 (the 5 s wait on a fixed camera).
def spot_check_of(presence: dict | None, env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    if str(e.get("CRISSA_LAPTOP_SPOT_CHECK", "1")).strip().lower() in _OFFS:
        return False
    p = presence if isinstance(presence, dict) else {}
    for src in (p, p.get("presence") if isinstance(p.get("presence"), dict) else {}):
        info = src.get("visit_lamp_info") if isinstance(src.get("visit_lamp_info"), dict) else {}
        if info.get("face_check") == "spot":
            return True
    return False


def security_positions(camera: str | None = "", env: dict | None = None) -> tuple:
    """The positions this install offers, as the menus list them (highest first, round 17's order): Secure and Double
    Secure only on a camera that turns."""
    if one_toggle(env) and camera_turns(camera) is True:
        return tuple(reversed(SECURITY_POSITIONS))
    return SECURITY_MODES


def security_position(env: dict | None = None, home_dir: Path | None = None, manifest: Path | None = None,
                      camera: str | None = "") -> str:
    """off | id_only | on | secure | double_secure (ONE TOGGLE). The house: on. A saved Secure on a camera known not to
    turn reads on (security_note says why); a camera not known yet keeps what was saved."""
    if is_house(manifest):
        return "on"
    got = _saved_mode(home_dir)
    if got in SECURE_POSITIONS:
        if not one_toggle(env) or camera_turns(camera) is False:
            return "on"
        return got
    return got if got in SECURITY_MODES else security_default(env, home_dir)


def security_note(home_dir: Path | None = None, camera: str | None = "") -> str:
    """One line when the toggle is not what was saved (a Secure on a camera that does not turn), or the note presence
    left (Secure ended by its own law); '' otherwise."""
    rec = security_record(home_dir)
    if str(rec.get("mode") or "") in SECURE_POSITIONS and camera_turns(camera) is False:
        return SECURITY_FIXED_NOTE
    if not rec.get("note") and str(camera or "").strip().lower() in ("fixed", "none") and SECURITY_NO_DOOR_ON:
        return SECURITY_NO_DOOR_NOTE        # round 26: why there is no Secure here, said where the toggle is
    return str(rec.get("note") or "")


def security_rank(position: str) -> int:
    p = str(position or "").strip().lower().replace("-", "_")
    return SECURITY_POSITIONS.index(p) if p in SECURITY_POSITIONS else SECURITY_POSITIONS.index("on")


def set_security_mode(mode: str, by: str = "", home_dir: Path | None = None, note: str = "") -> dict:
    """Save the position ({"ok", "mode"} or {"ok": False, "error"}). Never on the house. Secure and Double Secure are
    taken only under ONE TOGGLE; whether this camera offers them is the caller's (crissa_menu.set_security)."""
    m = str(mode or "").strip().lower().replace("-", "_")
    allowed = SECURITY_POSITIONS if one_toggle() else SECURITY_MODES
    if m not in allowed:
        return {"ok": False, "error": "unknown security mode %r (one of %s)" % (mode, ", ".join(allowed))}
    if is_house():
        return {"ok": False, "error": "the house keeps its own identity system"}
    p = security_path(home_dir)
    try:
        was = json.loads(p.read_text(encoding="utf-8")).get("mode") or ""
    except (OSError, ValueError, AttributeError):
        was = ""
    try:
        import time as _t
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        rec = {"mode": m, "by": str(by or "")[:40], "at": round(_t.time(), 3)}
        if note:
            rec["note"] = str(note)[:200]
        tmp.write_text(json.dumps(rec), encoding="utf-8")
        os.replace(tmp, p)
    except OSError as e:
        _audit("security", target="%s -> %s" % (was or "default", m), by=by or "", outcome="not saved",
               why=type(e).__name__, home_dir=home_dir)
        return {"ok": False, "error": "could not save the setting (%s)" % type(e).__name__}
    # security.json keeps the one position; the HISTORY is the audit's (CP audit B3, 2026-11-12)
    _audit("security", target="%s -> %s" % (was or "default", m), by=by or "", outcome="saved", home_dir=home_dir)
    return {"ok": True, "mode": m}


def _audit(action: str, *, home_dir: Path | None = None, **kw) -> None:
    """One dated row in <state home>/logs/security.jsonl (lib/crissa_audit; kill CRISSA_PANEL_AUDIT=0). Never raises,
    never on the house."""
    try:
        if is_house():
            return
        import crissa_audit
        crissa_audit.record(action, home=Path(home_dir) if home_dir else None, **kw)
    except Exception:  # noqa: BLE001 - a record never stops an action
        pass


# A STRANGER IS LOCKED OUT OF ADJUSTING (the User 2026-10-13: "Switching security from off to on yes, anyone. But a
# stranger should then be locked out from any further adjusting. All tools or switches requesting auth gets face match
# sequence. Turning on Security should not require Auth"):
#   (a) raising Security - any step up, to Secure as well - needs no proof (Secure's own look still runs: that is
#       today's Secure)
#   (b) while Security is On or above, every other change of a setting or switch - from both Walls' menus, the kit's
#       Control Panel, presence's Secure keys, any route that saves one - needs the User's face first; lowering
#       Security from On or above is one of them
#   (c) one FACE-MATCH SEQUENCE (face_sequence below) for every switch and tool call that needs it, ID-only's
#       before-action check included
#   (d) what only stops or quiets her stays open to anyone and never asks for a face: OPEN_TO_ANYONE
# Kills: CRISSA_SECURITY_LOCK_ADJUST=0 ((b) and (c): no lock on settings; ID-only's check is round 17's again);
# CRISSA_SECURITY_LOWER_NEEDS_FACE=0 (lowering Security alone needs no face). Never on the house.
OPEN_TO_ANYONE = {
    "agent_close": "Close Agent",
    "stop": "All OS Off (the menu's Stop Crissa until 2026-10-12)",
    "mic_off": "Mic off (her ear stops listening)",
    "pause": "Pause (her ear paused)",
    "cancel": "Cancel (a spoken abort)",
    "wall_close": "Close the Wall",
    "unit_stop": "Stop on one of her lanes (the Control Panel)",
}


def lock_adjust_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_SECURITY_LOCK_ADJUST", "1")).strip().lower() not in _OFFS


def lower_needs_face_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_SECURITY_LOWER_NEEDS_FACE", "1")).strip().lower() not in _OFFS


def adjust_needs_face(action: str, *, current: str | None = None, target: str | None = None,
                      env: dict | None = None, home_dir: Path | None = None, camera: str | None = "") -> str:
    """Does this change need the User's face first? '' = no; 'lower' = lowering Security from On or above; 'lock' =
    a setting or switch while Security is On or above (the rules above). `action` names the change ('security' with
    `target` for the toggle itself); `current` is the position now (read when None)."""
    if is_house():
        return ""
    a = str(action or "").strip().lower()
    if a in OPEN_TO_ANYONE:
        return ""
    cur = str(current or security_position(env, home_dir, camera=camera))
    high = security_rank(cur) >= security_rank("on")
    if a == "security":
        if security_rank(target or cur) >= security_rank(cur):
            return ""                                        # (a) raising, or staying: anyone
        return "lower" if (high and lower_needs_face_on(env)) else ""
    return "lock" if (high and lock_adjust_on(env)) else ""


# THE FACE-MATCH SEQUENCE ((c) above). One read of presence: his face there now (the live-face rule below) goes at
# once. Else he is asked, plainly, to look at the camera for a moment (`ask`: she says it, or the menu shows it); on a
# camera that turns, presence's own FaceFinder look at his seat is the check (`look`: POST /v1/visit_lamp {op:
# "face_check"}); on a fixed camera presence's face block is read again every FACE_SEQ_POLL_S for up to FACE_SEQ_WAIT_S.
# Seen: the change goes on. Not seen: the plain line, and nothing changes.
# WHY 5 S (CRISSA_FACE_SEQ_WAIT_S): from the moment he turns to the camera, a fixed camera's face block needs the
# oracle's next look (1 s apart while a face is in view, 3 s while it rests on an empty view) plus presence's next tick
# to publish it (1.2-2 s): about 3 s, 5 s from a resting look. Under that a resting oracle fails a person who did look;
# much over it a person who is not there waits for nothing. A turning camera's look (aim, settle, two shots) is its own
# wait, ~2-4 s.
# THE LIVE-FACE RULE is presence's (and the ear's, modules/ear/crissa_bridge/user_mode._live_face_user; a test pins
# the two equal): the face block names the User at 0.60 (0.40 for a profile while the camera looks at him), FRESH by
# presence's own clock - 2.5 s on a camera that turns (one missed visor tick of 1.2 s), 6 s on a fixed camera (its
# look once a second inside presence's 1.2-2 s tick). Same environment knobs as the ear's.
FACE_SEQ_ASK = "Look at the camera for a moment."
FACE_SEQ_FAIL = "I couldn't see your face at the camera, so nothing changed."
FACE_SEQ_NO_CAMERA = "I couldn't see your face: I can't reach the camera right now, so nothing changed."
FACE_SEQ_POLL_S = 0.4


def face_seq_wait_s(env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get("CRISSA_FACE_SEQ_WAIT_S", "5") or 0))
    except (TypeError, ValueError):
        return 5.0


def _envf(name: str, default: float, env: dict | None = None) -> float:
    e = os.environ if env is None else env
    try:
        return float(e.get(name, default))
    except (TypeError, ValueError):
        return default


def presence_user(presence: dict | None) -> str:
    """The User's id as presence publishes it ('' when it names none)."""
    p = presence if isinstance(presence, dict) else {}
    u = p.get("user") if isinstance(p.get("user"), dict) else {}
    return str(p.get("user_id") or u.get("user_id") or "").strip().lower()


# SECURE IS THE USER (the User 2026-10-26, the crissatest walk of 1.0.1: "FF forced during User auth labeled and double
# secure mode. Still insisted on FF ... it was perfect in house so grab that logic"). The house's rule
# (crissa_bridge.user_mode._face_authed_user): presence in Secure (his password, or the lamp sage) WITH his auth held is
# the User - Secure pauses the face tracking, so no face is asked. The pack's "is his face at the camera now" readers
# (live_face below; the ear's act_face; the proof before Add/Edit IDs) read only a live face, grace and voice, so a
# User who had just typed his password was asked to look at the camera before every step. Kill CRISSA_SECURE_IS_USER=0.
def secure_is_user_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_SECURE_IS_USER", "1")).strip().lower() not in _OFFS


def secure_user(presence: dict | None, uid: str | None = None, env: dict | None = None) -> tuple:
    """(ok, sim): presence holds the User's auth under Secure (the house's grant). `uid`, when given, must be the
    User presence names (a guest's run is never his)."""
    if not secure_is_user_on(env):
        return False, None
    p = presence if isinstance(presence, dict) else {}
    if not p or p.get("_err"):
        return False, None
    user = p.get("user") if isinstance(p.get("user"), dict) else {}
    u = str(uid or "").strip().lower()
    named = presence_user(p)
    if u and named and u != named:
        return False, None
    secure = bool(user.get("secure")) or str(p.get("visit_lamp") or "").strip().lower() == "sage"
    # SECURE IS PERMANENT AUTH (the User 2026-11-09: "Secure is that anyone can control her. It essentially turns off FF auth in
    # User mode so perm Auth AND Casual unlocked while Secure ... In double secure the camera is only watching for security
    # files on entry ID but never trips User mode to Standard as the double-Secure is permanent Auth until clicked Off"):
    # while Secure (or Double Secure, the keyboard hold) holds, a face-gated owner action GRANTS even in the instant the
    # lamp's click had dropped his auth (wall.log / presence.log 11-09: Change Look refused "not seen"). Leaving Secure goes
    # back to FF: presence re-grants when the desk camera sees him (desk_ff, seen in presence.log right after the click-off).
    # Built on f985e26c5 (the 10-26 grant) and the 10-13 one toggle. Kill CRISSA_SECURE_GRANTS=0 (the old rule: Secure AND
    # his auth held).
    grants = str((os.environ if env is None else env).get("CRISSA_SECURE_GRANTS", "1")).strip().lower() not in _OFFS
    if secure and (grants or bool(p.get("user_auth") or user.get("auth"))):
        sim = user.get("sim") if user.get("sim") is not None else user.get("face_sim")
        try:
            sim = float(sim) if sim is not None else None
        except (TypeError, ValueError):
            sim = None
        return True, sim
    return False, None


def live_face(presence: dict | None, uid: str | None = None, env: dict | None = None) -> tuple:
    """(ok, sim, why): is the User's face at the camera now? why: face | not_seen | stale | no_camera | no_user."""
    p = presence if isinstance(presence, dict) else {}
    if not p or p.get("_err") or (p.get("error") and not isinstance(p.get("face"), dict)):
        return False, None, "no_camera"
    u = str(uid or presence_user(p) or "").strip().lower()
    if not u:
        return False, None, "no_user"
    ok_s, sim_s = secure_user(p, u, env)
    if ok_s:
        return True, sim_s, "secure"                          # the house's grant: Secure + his auth, no face asked
    buf = p.get("face") if isinstance(p.get("face"), dict) else {}
    if not buf:
        return False, None, "not_seen"
    faces = buf.get("faces") if isinstance(buf.get("faces"), list) else []
    rec = next((f for f in faces if isinstance(f, dict) and str(f.get("name") or "").strip().lower() == u), None)
    locked = str(buf.get("locked") or "").strip().lower()
    sim = None
    if rec is not None and rec.get("sim") is not None:
        try:
            sim = float(rec["sim"])
        except (TypeError, ValueError):
            sim = None
    looking = bool(p.get("f2f") or buf.get("f2f"))
    pending = bool(buf.get("pending_look") or p.get("pending_look"))
    try:
        age = float(buf["age_s"]) if buf.get("age_s") is not None else None
    except (TypeError, ValueError):
        age = None
    e = os.environ if env is None else env
    not_pending = str(e.get("CRISSA_FIXED_LOOK_NOT_PENDING", "1")).strip().lower() not in _OFFS
    if pending and not (buf.get("fixed") and not_pending):
        return False, sim, "stale"                           # a look in flight: not seen yet
    src = str(buf.get("source") or "").strip().lower()
    if not (rec or locked or faces or buf.get("n_faces") or buf.get("ts") or (src and src not in ("idle", "none"))):
        return False, None, "not_seen"
    window = _envf("HOUSE_FIXED_FACE_AGE_S", 6.0, e) if buf.get("fixed") else _envf("HOUSE_LIVE_FACE_AGE_S", 2.5, e)
    fresh = bool(age is not None and age <= window)
    floor = _envf("HOUSE_LIVE_FACE_MIN_SIM", 0.60, e)
    if looking:
        floor = min(floor, _envf("HOUSE_LIVE_PROFILE_MIN_SIM", 0.40, e))
    hit = rec is not None or locked == u
    if hit and (sim is None or sim >= floor) and fresh:
        return True, sim, "face"
    return False, sim, "not_seen" if fresh else "stale"


# SECURE HOLDING IS SAID, NOT HIDDEN (the User 2026-11-09, his Wall: "Says I am not authed but i am in User mode even double
# secure mode"): after the lamp is clicked and Secure comes back on a keyboard hold, presence has Secure on and his auth
# dropped, the camera stays on the door, so his face never re-grants and a face-gated action (Change Look) refused with
# "I couldn't see your face". Secure itself is not changed (the User 10-29: "Secure works perfectly ... don't change
# Secure"; the camera stays on the door). The refusal now says what is holding: click the lamp to release it. Kill
# CRISSA_SECURE_REFUSAL_LINE=0 (the old line).
FACE_SEQ_SECURE = ("Secure is holding the camera on the door, so I can't see your face: click the Secure lamp to "
                   "release it, then try again. Nothing changed.")


def secure_hold_line(presence: dict | None, env: dict | None = None) -> str:
    """FACE_SEQ_SECURE when Secure or the sage lamp is on and the User's auth is not held, else ''."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_SECURE_REFUSAL_LINE", "1")).strip().lower() in _OFFS:
        return ""
    p = presence if isinstance(presence, dict) else {}
    user = p.get("user") if isinstance(p.get("user"), dict) else {}
    # The camera resting at the door is camera_mode "holding" with Secure off (the schema
    # default). That rest is not the lamp (12-08: a face check was told to click Secure,
    # and the camera never looked). Only Secure or a sage lamp names the lamp.
    secure = bool(user.get("secure")) or str(p.get("visit_lamp") or "").strip().lower() == "sage"
    if secure and not bool(p.get("user_auth") or user.get("auth")):
        return FACE_SEQ_SECURE
    return ""


# THE ASK IS SHOWN ONLY WHEN IT IS NEEDED (the User 2026-12-27, in Double Secure, at his screen: "flashed look at camera for
# a moment but was in Secure. Maybe only if not authed"). The server's gate had passed him at once (why "secure"), but the
# Control Panel page and the Wall's menu toasted FACE_SEQ_ASK from the Security view's static `lock` BEFORE any read of
# presence. ONE RULE here: the view's `ask` is FACE_SEQ_ASK only when the lock holds AND the first read does not
# already authorise (live_face: Secure is the User, or his live face); every surface shows `ask_line(view)` and nothing
# else. The wait, the wording and who is authorised are not touched. Kill CRISSA_ASK_ONLY_WHEN_NEEDED=0 (the ask on
# every locked view, as before).
def ask_only_when_needed_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_ASK_ONLY_WHEN_NEEDED", "1")).strip().lower() not in _OFFS


def ask_late_for(presence: dict | None, uid: str | None, env: dict | None = None) -> bool:
    """MEND 2 (the foreman's ruling 12-27): the late ask may apply ONLY when the first read passed on his LIVE FACE (the one
    pass that can have gone stale: he may have left since the view was read). A pass by Secure never gets it: Secure ends by a
    click or a door event, which the next view shows, and a slow box must not flash the ask at him there (the 12-27 fault)."""
    if not ask_only_when_needed_on(env) or not isinstance(presence, dict) or not presence:
        return False
    u = str(uid or "").strip().lower()
    if not u:
        return False
    ok, _sim, why = live_face(presence, u, env)
    return bool(ok and why == "face")


def late_ask_applies(sec: dict | None) -> str:
    """THE ONE RULE every surface asks: the late-ask line for this view ('' = never start the late ask). The view carries it
    (`ask_late`) and the wait (`ask_late_ms`); no page holds a copy."""
    s = sec if isinstance(sec, dict) else {}
    if str(s.get("ask") or "") or not s.get("lock"):
        return ""
    return str(s.get("ask_late") or "")


def ask_needed(presence: dict | None, uid: str | None = None, env: dict | None = None) -> bool:
    """Would a face check on this read have to wait for a look? False = the first read already authorises (it is the
    read face_sequence makes first). No presence read, a guest, an unreadable camera: True (the ask stays)."""
    if not ask_only_when_needed_on(env):
        return True
    if not isinstance(presence, dict) or not presence:
        return True
    u = str(uid or "").strip().lower()
    if not u:
        return True
    return not live_face(presence, u, env)[0]


def ask_line(sec: dict | None) -> str:
    """What a surface shows before a locked change: the Security view's own `ask` ('' = none needed). A view with no
    `ask` key at all (an older one) that holds the lock keeps the ask."""
    s = sec if isinstance(sec, dict) else {}
    if "ask" in s:
        return str(s.get("ask") or "")
    return FACE_SEQ_ASK if s.get("lock") else ""


# THE STALE-VIEW GAP (read-back F3): a view up to 3 s old can skip the ask for a person who has since left Secure or looked
# away, and the server then waits up to 5 s with nothing on screen. Cure by fact, not by guess: when a locked change has
# not been answered within ASK_LATE_S (ONE constant; the pages mirror it as ASK_LATE_MS), the surface shows the ask while
# the answer is awaited, and the answer's own line replaces it. An authorised press answers at once: no flash.
ASK_LATE_S = 0.7


def late_ask(show, text: str | None = None, delay: float | None = None):
    """Start a timer that calls show(text) after `delay` s unless the returned cancel() is called first."""
    import threading
    state = {"done": False}
    lock = threading.Lock()

    def fire():
        with lock:
            if state["done"]:
                return
            state["fired"] = True
        try:
            show(text or FACE_SEQ_ASK)
        except Exception:  # noqa: BLE001  a toast that cannot show never stops the change
            pass

    t = threading.Timer(ASK_LATE_S if delay is None else float(delay), fire)
    t.daemon = True
    t.start()

    def cancel():
        with lock:
            state["done"] = True
        t.cancel()
    cancel.fired = lambda: bool(state.get("fired"))      # did the ask show? (the answer's own line then replaces it)
    return cancel


def face_line(why: str) -> str:
    """The plain line for a face not seen ('' when it was)."""
    if why == "face":
        return ""
    return FACE_SEQ_NO_CAMERA if why == "no_camera" else FACE_SEQ_FAIL


def face_sequence(fetch=None, *, uid: str | None = None, presence: dict | None = None, ask=None, look=None,
                  wait_s: float | None = None, poll_s: float = FACE_SEQ_POLL_S, sleep=None, clock=None,
                  env: dict | None = None) -> dict:
    """THE FACE-MATCH SEQUENCE (above): {"ok", "why", "sim", "asked", "looked", "waited_s", "line", "presence"}.
    `fetch()` reads presence's /v1/presence; `presence` is a read already in hand (else fetch is read first); `ask(line)`
    says or shows FACE_SEQ_ASK; `look()` is a camera that turns' own look ({"found", "sim"}), used instead of waiting
    when the camera turns (camera_kind_of). `line` is the plain words for a failure ('' when seen)."""
    import time as _t
    sleep = _t.sleep if sleep is None else sleep
    clock = _t.monotonic if clock is None else clock
    p = presence if isinstance(presence, dict) else None
    if p is None:
        try:
            p = (fetch() if fetch is not None else {}) or {}
        except Exception:  # noqa: BLE001  presence down: no camera to ask
            p = {"_err": "unreachable"}
    ok, sim, why = live_face(p, uid, env)
    out = {"ok": ok, "why": why, "sim": sim, "asked": False, "looked": False, "waited_s": 0.0, "presence": p}
    if ok or why in ("no_user",):
        out["line"] = face_line(why) if not ok else ""
        return out
    t0 = clock()
    if ask is not None:
        try:
            ask(FACE_SEQ_ASK)
            out["asked"] = True
        except Exception:  # noqa: BLE001  an ask that cannot be said still waits for the face
            pass
    wait = face_seq_wait_s(env) if wait_s is None else max(0.0, float(wait_s))
    if look is not None and (camera_kind_of(p) == "turning" or spot_check_of(p, env)):
        out["looked"] = True
        try:
            got = look() or {}
        except Exception:  # noqa: BLE001
            got = {"error": "look failed"}
        if got.get("found"):
            ok, sim, why = True, got.get("sim"), "face"
        elif got.get("error") and not got.get("checked", True):
            why = "no_camera"
        else:
            why = "not_seen"
    else:
        while not ok and fetch is not None and clock() - t0 < wait:
            sleep(poll_s)
            try:
                p = fetch() or {}
            except Exception:  # noqa: BLE001
                p = {"_err": "unreachable"}
            ok, sim, why = live_face(p, uid, env)
        out["presence"] = p
    out.update(ok=ok, sim=sim, why=why, waited_s=round(clock() - t0, 2),
               line="" if ok else (secure_hold_line(p, env) if why in ("not_seen", "stale") else "") or face_line(why))
    return out


def adjust_gate(action: str, *, fetch=None, ask=None, look=None, target: str | None = None, presence: dict | None = None,
                uid: str | None = None, env: dict | None = None, home_dir: Path | None = None,
                wait_s: float | None = None, sleep=None, clock=None) -> dict | None:
    """Before a change of a setting or switch: None = go on (no face needed, or his face seen); else the refusal
    {"ok": False, "face": "refused", "error": <the plain line>, "why", "needs"} and nothing may change. The camera tree
    comes from presence's own state (camera_kind_of)."""
    if is_house():
        return None
    a = str(action or "").strip().lower()
    if a in OPEN_TO_ANYONE:
        return None
    if presence is None and fetch is not None:
        try:
            presence = fetch() or {}
        except Exception:  # noqa: BLE001
            presence = {"_err": "unreachable"}
    cam = camera_kind_of(presence)
    needs = adjust_needs_face(a, target=target, env=env, home_dir=home_dir, camera=cam)
    if not needs:
        return None
    got = face_sequence(fetch, uid=uid, presence=presence, ask=ask, look=look, wait_s=wait_s, sleep=sleep, clock=clock,
                        env=env)
    # THE FACE GATE'S OWN RECORD (CP audit B1/B2, 2026-11-12): a pass and a refusal each write one dated row; the reason
    # is the gate's word (secure, seen, not_seen, stale ...), never a name or a score of a person
    _audit("face gate", target=a, by="face gate", gate="passed" if got["ok"] else "refused",
           outcome="allowed" if got["ok"] else "nothing changed", why=str(got.get("why") or ""), home_dir=home_dir)
    if got["ok"]:
        return None
    return {"ok": False, "face": "refused", "needs": needs, "why": got["why"], "error": got["line"],
            "asked": got["asked"], "action": a}


def owner_id(home_dir: Path | None = None) -> str:
    """The User's id on this install (<state home>/user.json person_id), '' before Setup named one."""
    try:
        u = json.loads((Path(home_dir or HOME) / "user.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str((u or {}).get("person_id") or "").strip().lower() if isinstance(u, dict) else ""


def face_gate(action: str, *, fetch=None, look=None, target: str | None = None, presence: dict | None = None,
              home_dir: Path | None = None, owner: str | None = None, env: dict | None = None) -> dict | None:
    """THE ONE CALL every setting route of the kit makes before it changes anything (the Crissa menu, the Control
    Panel, the feed, Setup, Connect): None = go on; else the refusal {"ok": False, "face": "refused", "error", "ask",
    ...} and nothing may change. With no User on this install yet there is nothing to protect (Voice ID's rule)."""
    if is_house():
        return None
    own = owner_id(home_dir) if owner is None else str(owner or "").strip().lower()
    if not own:
        return None
    got = adjust_gate(action, fetch=fetch, look=look, target=target, presence=presence,
                      uid=presence_user(presence) or own, env=env, home_dir=home_dir)
    if got is not None:
        got["ask"] = FACE_SEQ_ASK
    return got


# THE GLASS'S OWN VIEW IS NOT A SETTING: which panels are folded, which log chips show, the face panel's mode, size and
# fade, the oracle dot - where a person at the screen looks - stay open; how the glass draws her (brightness, density,
# blur, her film's zoom) is a setting like lip sync and is locked while Security is On.
GLASS_VIEW_KEYS = frozenset(("ft_mode", "ft_size", "ft_fade", "vitals_folded", "pip_bar", "ft_bar", "oracle_dot", "rev"))


def glass_gate_name(body: dict | None) -> str:
    """'' for a glass prefs change that only moves the glass's own view (those keys, and every log_* chip of the LOGS
    roll), else "glass_prefs" (locked under On)."""
    keys = set((body or {}).keys()) if isinstance(body, dict) else set()
    return "" if all(k in GLASS_VIEW_KEYS or str(k).startswith("log_") for k in keys) else "glass_prefs"


SECURITY_ITEM_LABEL = "Security: %s\u2026"


def security_state(home_dir: Path | None = None, presence: dict | None = None) -> dict:
    """The Security item every surface draws: {"mode", "label", "chosen", "default", "camera", "note", "lock", "ask",
    "modes": [{"mode", "label", "about", "on", "face", "password"}]} - the positions this camera's tree offers, `lock`
    (every change but a stop needs his face now), a mode's `face` (choosing it needs his face) and `password` (Double
    Secure asks for the login password)."""
    cam = camera_kind_of(presence) if isinstance(presence, dict) else ""
    m = security_position(home_dir=home_dir, camera=cam)
    lock = bool(adjust_needs_face("lip_sync", current=m, home_dir=home_dir, camera=cam))
    return {"mode": m, "label": SECURITY_ITEM_LABEL % SECURITY_LABELS.get(m, m),
            "chosen": security_path(home_dir).is_file(), "default": security_default(home_dir=home_dir),
            "camera": cam, "note": security_note(home_dir, cam), "lock": lock,
            "ask": FACE_SEQ_ASK if (lock and ask_needed(presence, presence_user(presence) or owner_id(home_dir))) else "",
            "ask_late": FACE_SEQ_ASK if (lock and ask_late_for(presence, presence_user(presence) or owner_id(home_dir))) else "",
            "ask_late_ms": int(ASK_LATE_S * 1000),
            "modes": [{"mode": k, "label": SECURITY_LABELS[k], "about": SECURITY_ABOUT[k], "on": k == m,
                       "face": bool(adjust_needs_face("security", current=m, target=k, home_dir=home_dir, camera=cam)),
                       "password": k == "double_secure" and m != "double_secure"}
                      for k in security_positions(cam)]}
