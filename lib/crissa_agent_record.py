"""The agent record (PLAN-20261031-agent-switcher-v2, landing 1; written 2026-11-08, dark).

An agent = a face + a voice + a name + a wake word + its own krew profile with its own SOUL.md + the phone persona. This module
is the ONE reader of that record: pure (no framework import, no network, no display), so the launcher can read it at boot, before any
login, and a test can read it anywhere. Nothing calls it yet: landing 2 (name / pronoun through `her_name()`) is the first reader.
Switch `CRISSA_AGENT_RECORD`, default OFF, a pack only (the house keeps its own names); with it off every accessor answers today's
Crissa values and the pick file is ignored. Kill: unset it / `=0`.

Two layers:
  1. WHAT SHIPS with an agent: the `agent` block of `<library>/library.json` (schema `crissa-agent/1`), validated here.
  2. WHAT THE BUYER CHOSE: `<state home>/agent-pick.json` = {"agent", "flavor", "library", "voice", "by", "at"}, written only by the
     Control Panel's wear path (landing 4). Missing, broken, or naming a library that is gone = no pick = Crissa. First boot has no
     file, so it is always Crissa; a swap writes the file, so every later boot wears the last pick.

What the 11-08 landings add to the 10-31 plan (so a later landing cannot forget them):
  * POWER-ON: the launcher may start before any login. Reading the pick needs a file and nothing else (no DISPLAY, no session).
  * THE CANCELLER'S SINK: a character's voice follows the canceller's own sink when the echo canceller is on; a record therefore
    NEVER names a sink (`sink`, `VOICE_SINK` in a voice block are refused), the sink is the install's, decided by lib/audio_sink.
  * THE FAILSAFE: her own-gateway restart marker and allowlist entry are keyed to a krew profile name. `profile_name()` is that
    name; a second front-desk profile gets its own allowlist entry and marker from it (krew's installer merge adds them to a kept
    config), never the literal `crissa`.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Callable

SCHEMA = "crissa-agent/1"
PICK_FILE = "agent-pick.json"
DEFAULT_ID = "crissa"
DEFAULT_PRONOUN = {"subject": "she", "object": "her", "possessive": "her"}
VOICE_ENGINES = ("pocket", "turbo", "kokoro", "say", "audio8")
FORBIDDEN_VOICE_KEYS = ("sink", "voice_sink", "VOICE_SINK")           # the sink is the install's, never an agent's
_FILE_KEYS = {"pocket": ("own",), "turbo": ("clip", "transcript"), "audio8": ("clip",)}
_ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-_")


def enabled(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_AGENT_RECORD", "")).strip().lower() in ("1", "on", "true", "yes")


def _default_name() -> str:
    try:
        import crissa_home
        return crissa_home.install_name()
    except Exception:  # noqa: BLE001
        return "Crissa"


def default_record() -> dict[str, Any]:
    """Today's Crissa, as the record says it (the name is the install's own: `her_name()`)."""
    return {"schema": SCHEMA, "id": DEFAULT_ID, "name": _default_name(), "pronoun": dict(DEFAULT_PRONOUN),
            "voice": {"sex": "f"}, "wake": {}, "persona": "", "profile": {"framework": "krew", "name": DEFAULT_ID, "soul": ""},
            "phone": {}, "source": "default"}


def _safe_rel(library: Path, rel: Any) -> str | None:
    """A path inside the library, no symlink anywhere on it, no escape: the import door's rule. None = refused."""
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "~")) or "\\" in rel:
        return None
    parts = Path(rel).parts
    if any(p in ("..", "") for p in parts):
        return None
    cur = Path(library)
    for p in parts:
        cur = cur / p
        if cur.is_symlink():
            return None
    return rel


def validate_block(block: Any, library: Path | str) -> tuple[dict[str, Any] | None, list[str]]:
    """(the record built from a library.json `agent` block, the problems). A block with problems is refused whole: None."""
    lib = Path(library)
    bad: list[str] = []
    if not isinstance(block, dict):
        return None, ["the agent block is not an object"]
    if block.get("schema") != SCHEMA:
        bad.append("schema is not %s" % SCHEMA)
    aid = block.get("id")
    if not isinstance(aid, str) or not aid or set(aid) - _ID_CHARS:
        bad.append("id must be lowercase letters, digits, - or _")
    name = block.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 40:
        bad.append("name is empty or longer than 40 characters")
    pro = block.get("pronoun", DEFAULT_PRONOUN if aid == DEFAULT_ID else None)
    if not (isinstance(pro, dict) and all(isinstance(pro.get(k), str) and pro[k] for k in ("subject", "object", "possessive"))):
        bad.append("pronoun needs subject, object and possessive")
    voice = block.get("voice") if isinstance(block.get("voice"), dict) else {}
    if block.get("voice") is not None and not isinstance(block.get("voice"), dict):
        bad.append("voice is not an object")
    for k in voice:
        if k in FORBIDDEN_VOICE_KEYS:
            bad.append("voice names a sink (%s): the sink is the install's, decided by the echo canceller's rule" % k)
        elif k not in VOICE_ENGINES and k != "sex":
            bad.append("voice has an unknown key %r" % k)
    if voice.get("sex") not in (None, "m", "f"):
        bad.append("voice.sex is m or f")
    for eng, keys in _FILE_KEYS.items():
        sub = voice.get(eng)
        if isinstance(sub, dict):
            for fk in keys:
                if fk in sub and _safe_rel(lib, sub[fk]) is None:
                    bad.append("voice.%s.%s is not a plain path inside the library" % (eng, fk))
    wake = block.get("wake") if isinstance(block.get("wake"), dict) else {}
    for k in ("heard", "not"):
        if k in wake and not (isinstance(wake[k], list) and all(isinstance(x, str) and x for x in wake[k])):
            bad.append("wake.%s is a list of words" % k)
    if "fixture" in wake and _safe_rel(lib, wake["fixture"]) is None:
        bad.append("wake.fixture is not a plain path inside the library")
    prof = block.get("profile") if isinstance(block.get("profile"), dict) else {}
    if prof and not (isinstance(prof.get("name"), str) and prof["name"] and not set(prof["name"]) - _ID_CHARS):
        bad.append("profile.name must be a krew profile name")
    if prof.get("soul") and _safe_rel(lib, prof["soul"]) is None:
        bad.append("profile.soul is not a plain path inside the library")
    for k in ("persona",):
        if block.get(k) and _safe_rel(lib, block[k]) is None:
            bad.append("%s is not a plain path inside the library" % k)
    if bad:
        return None, bad
    rec = default_record()
    rec.update(id=aid, name=name.strip(), pronoun={k: pro[k] for k in ("subject", "object", "possessive")},
               voice=dict(voice), wake=dict(wake), persona=str(block.get("persona") or ""),
               profile={"framework": str(prof.get("framework") or "krew"), "name": str(prof.get("name") or aid),
                        "soul": str(prof.get("soul") or "")},
               phone=dict(block.get("phone") or {}) if isinstance(block.get("phone"), dict) else {}, source=str(lib))
    return rec, []


def load_library_record(library: Path | str) -> tuple[dict[str, Any] | None, list[str]]:
    """The record a library carries (its library.json `agent` block), or (None, why). No block is not an error: (None, [])."""
    try:
        lj = json.loads((Path(library) / "library.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, []
    if not isinstance(lj, dict) or "agent" not in lj:
        return None, []
    return validate_block(lj["agent"], library)


def same_agent_blocks_agree(blocks: list[dict]) -> list[str]:
    """Two flavors of one agent carry the same block byte for byte (plan 2a): the problems when they differ."""
    seen: dict[str, str] = {}
    out: list[str] = []
    for b in blocks:
        if not isinstance(b, dict):
            continue
        key = json.dumps(b, sort_keys=True)
        aid = str(b.get("id"))
        if aid in seen and seen[aid] != key:
            out.append("two libraries carry different agent blocks for %r (the first one loaded wins)" % aid)
        seen.setdefault(aid, key)
    return out


# ── the pick ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def pick_path(home: Path | str | None = None) -> Path:
    if home is None:
        import crissa_home
        home = crissa_home.HOME
    return Path(home) / PICK_FILE


def read_pick(home: Path | str | None = None) -> dict[str, Any]:
    """The saved pick, or {} (missing, unreadable or not an object is no pick)."""
    try:
        d = json.loads(pick_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and isinstance(d.get("agent"), str) and isinstance(d.get("library"), str) else {}


def write_pick(home: Path | str, agent: str, library: str, flavor: str = "", voice: dict | None = None, by: str = "") -> dict:
    """The Control Panel's wear path writes this (landing 4). Atomic, 0600 (a person's choice file)."""
    p = pick_path(home)
    body = {"agent": agent, "flavor": flavor, "library": library, "voice": voice or {}, "by": str(by)[:40],
            "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(body, f, indent=1)
    os.replace(tmp, p)
    return body


def forget_pick(home: Path | str | None = None) -> None:
    try:
        pick_path(home).unlink()
    except OSError:
        pass


def active(home: Path | str | None = None, library_dir: Callable[[str], "Path | str | None"] | None = None,
           env: dict | None = None) -> dict[str, Any]:
    """The record in force: the picked agent's, else Crissa's. Switch off, no pick, a library that is gone, a block that does
    not validate, or a pick naming another agent than its library carries = Crissa (never a half-formed agent)."""
    if not enabled(env):
        return default_record()
    pick = read_pick(home)
    if not pick:
        return default_record()
    if library_dir is None:
        library_dir = _avatar_library_dir(home)
    d = library_dir(pick["library"])
    if not d or not Path(d).is_dir():
        return default_record()
    rec, bad = load_library_record(d)
    if rec is None or bad or rec["id"] != pick["agent"]:
        return default_record()
    return rec


def _avatar_library_dir(home) -> Callable[[str], "Path | None"]:
    def find(key: str):
        try:
            import crissa_avatar
            for lib in crissa_avatar.libraries(None, Path(home) if home else None):
                if lib.get("key") == key:
                    return Path(lib["dir"])
        except Exception:  # noqa: BLE001
            return None
        return None
    return find


# ── the accessors every later landing reads ───────────────────────────────────────────────────────────────────────────
def name(rec: dict | None = None) -> str:
    return str((rec or active())["name"])


def pronoun(rec: dict | None = None) -> dict[str, str]:
    return dict((rec or active())["pronoun"])


def speaker(rec: dict | None = None) -> str:
    """The voice key `house-speak --voice` takes: Crissa's own key for Crissa (`crissa`, the install's), else the agent id."""
    r = rec or active()
    return "crissa" if r["id"] == DEFAULT_ID else r["id"]


def voice(rec: dict | None = None) -> dict:
    return dict((rec or active())["voice"])


def wake(rec: dict | None = None) -> dict:
    return dict((rec or active())["wake"])


def wakeable_by_name(rec: dict | None = None) -> bool:
    """Crissa always (the install's measured list); another agent only once a measured `wake.heard` list ships."""
    r = rec or active()
    return r["id"] == DEFAULT_ID or bool((r.get("wake") or {}).get("heard"))


def profile_name(rec: dict | None = None) -> str:
    """The krew profile that answers: the key of her restart marker and allowlist entry (the failsafe), and of the Connect offer."""
    return str((rec or active())["profile"]["name"])


def soul_path(rec: dict | None = None) -> Path | None:
    r = rec or active()
    s = (r.get("profile") or {}).get("soul")
    return Path(r["source"]) / s if s and r.get("source") not in (None, "default") else None


# ── the voice, as the speak path reads it (landing 3) ─────────────────────────────────────────────────────────────────
FRONT_DESK_KEYS = ("crissa", "crissa")           # the voice keys the front desk speaks under; the worn agent speaks as them


def is_front_desk(speaker: str) -> bool:
    return str(speaker or "").strip().lower() in FRONT_DESK_KEYS


def engine_voice(rec: dict | None, engine: str) -> str:
    """The NAME the record gives for an engine, or '' (the install's own plan then decides). pocket: the stock voice (the agent's
    own state file is landing 9: it needs the store's sha-checked asset); kokoro / say: the voice name. The clip engines (turbo,
    audio8) need a shipped clip and are '' until the store carries one. Never a sink: the sink is the install's."""
    r = rec or active()
    v = (r.get("voice") or {}).get(engine)
    if engine == "pocket":
        return str(v.get("stock") or "") if isinstance(v, dict) else ""
    return v if isinstance(v, str) else ""


def sex(rec: dict | None = None) -> str:
    """'m' | 'f' | '' (unsaid): replaces the SHE_FACES membership test for the worn agent."""
    return str(((rec or active()).get("voice") or {}).get("sex") or "")
