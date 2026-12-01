"""Which mouth THIS machine can run: the drawn head (FlashHead) when the card has room (15 GB free: 14 + 1 with the small decoder, 2026-11-24), his stored tiles below it
(2026-11-24, slice 1, DARK: not wired into Init yet).

The owner, 2026-11-24, asked whether the Wall mode was built: "it turns on when sufficient vram is detected I guess.
Like Turbo for TTS." So this copies the voice tiers (lib/crissa_voice_tiers.py): a table of tiers, best first, each
with what it needs; the machine is probed once (the voice tiers' own probe: nvidia-smi's free memory, never torch);
the first tier the machine meets is picked, and every tier above it says in plain words why not.

    table()            config/crissa-mouth-tiers.json, then a copy in the state home key by key (the code's own copy is
                       used only when the file is missing).
    pick(facts, ...)   {"tier", "conductor", "why", "passed_over", "named_by", "settings"}; `conductor` is the value
                       for the conductor's mouth switch (HOUSE_W2L): "flashhead" or "off" (= his tiles).
    choose()           probe + pick in one call.

Kill: CRISSA_MOUTH_TIER=off (always his tiles). Name a tier by hand: CRISSA_MOUTH_TIER=flashhead (or tiles); a tier
named by hand is used even when the probe says the machine falls short, and the reasons are kept in `why` (the
drawing service still refuses to start on a card without room, and then his tiles paint). Unset or "auto" = the probe
decides. His tiles stay the default on his Wall until he has seen the drawn head there (Init wiring is slice 2).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "crissa-mouth-tiers.json"
ENV_KEY = "CRISSA_MOUTH_TIER"
DEFAULT_ORDER = ["flashhead-full", "flashhead", "tiles"]
# The code's own copy of the shipped table, used only when the file is missing (a stripped install); the file wins.
DEFAULT_TIERS = {
    # FULL (G6, 2026-11-24): above the light route, only where Init's TIMED TEST of the full route on this machine drew a
    # 1.12 s chunk in 0.95 s or less (a margin; never by the card's name). Until that test exists the fact is missing and
    # FULL is passed over in plain words: today's pick is unchanged.
    "flashhead-full": {"label": "FlashHead FULL (the full decoder at 448 on the faster base: her teeth right at wide openings)", "needs": {"gpu": "cuda", "gpu_free_gb": 12, "os": ["linux"], "timed_chunk_s_max": 0.95, "timed_fact": "flashhead_full_chunk_s"}, "conductor": "flashhead", "settings": {"size": 448, "steps": 4, "cfg": 2.0, "cfg_passes": 2, "new_pictures_per_chunk": 28, "fps": 25, "vram_cap_gb": 11.0, "headroom_gb": 1.0, "decoder": "full", "tiny_decoder": "", "squeeze": "mxfp8", "rope_real": True, "service_env": "built from config/flashhead-locks (cu130)", "measured_20261124": {"chunk_s_median": 0.85, "chunk_s_max": 1.14, "card_gb": 10.9, "on": "RTX PRO 6000 Blackwell, the house card"}}},
    "flashhead": {"label": "FlashHead (SoulX, draws her head area from her voice, on an NVIDIA card)",
                  "needs": {"gpu": "cuda", "gpu_free_gb": 15, "os": ["linux"]},   # 14 + 1 with the small decoder
                  "conductor": "flashhead",
                  "settings": {"size": 448, "steps": 4, "cfg": 2.0, "cfg_passes": 2, "new_pictures_per_chunk": 28,
                               "fps": 25, "vram_cap_gb": 11.0, "headroom_gb": 1.0,
                               "decoder": "small, full lead-in K=3", "tiny_vram_cap_gb": 14.0}},
    "tiles": {"label": "her stored mouth pictures (tiles)", "needs": {}, "conductor": "off"},
}


def _home(home: Path | None = None) -> Path:
    if home is not None:
        return Path(home)
    return Path(os.environ.get("CRISSA_HOME") or (Path.home() / ".crissa")).expanduser()


def table(home: Path | None = None, config: Path | None = None) -> dict:
    """{"order": [...], "tiers": {...}}: the shipped file, then the state-home copy key by key."""
    out = {"order": list(DEFAULT_ORDER), "tiers": json.loads(json.dumps(DEFAULT_TIERS))}
    for p in ((config or CONFIG), _home(home) / "crissa-mouth-tiers.json"):
        try:
            d = json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        if isinstance(d.get("order"), list):
            out["order"] = [str(x) for x in d["order"]]
        for name, t in (d.get("tiers") or {}).items():
            if isinstance(t, dict):
                merged = dict(out["tiers"].get(name) or {})
                for k, v in t.items():
                    merged[k] = dict(merged[k], **v) if isinstance(v, dict) and isinstance(merged.get(k), dict) else v
                out["tiers"][name] = merged
    if "tiles" not in out["order"]:
        out["order"].append("tiles")                          # his tiles are always the floor
    out["tiers"].setdefault("tiles", json.loads(json.dumps(DEFAULT_TIERS["tiles"])))
    return out


def unmet(tier: dict, facts: dict) -> list[str]:
    """Why this machine does not meet the tier's needs, in plain words ([] = it does). The voice tiers' own reading
    of the same needs keys, so a card is judged the same way for her voice and her face."""
    from crissa_voice_tiers import unmet as voice_unmet  # noqa: PLC0415  (no torch; a plain table reader)
    needs = dict(tier.get("needs") or {})
    needs.pop("languages", None)
    t_max, fact = needs.pop("timed_chunk_s_max", None), needs.pop("timed_fact", None)
    out = voice_unmet({"needs": needs}, facts)
    if t_max is not None:
        got = facts.get(fact or "")
        if got is None:
            out.append("needs a timed test of this route on this machine (none has run yet: %s)" % (fact or "?"))
        elif float(got) > float(t_max):
            out.append("draws a 1.12 s chunk in %.2f s here; needs %.2f s or less (a margin)" % (float(got), float(t_max)))
    return out


def pick(facts: dict, tab: dict | None = None, env: dict | None = None) -> dict:
    e = os.environ if env is None else env
    tab = tab or table()
    tiers, order = tab["tiers"], [t for t in tab["order"] if t in tab["tiers"]]
    want = str(e.get(ENV_KEY) or "").strip().lower()
    passed: dict = {}

    def rec(name: str, named_by: str, why: str) -> dict:
        t = tiers[name]
        return {"tier": name, "conductor": str(t.get("conductor") or "off"), "label": t.get("label") or name,
                "named_by": named_by, "why": why, "passed_over": passed, "settings": dict(t.get("settings") or {})}

    if want in ("off", "0", "false", "no"):
        return rec("tiles", "off", "the drawn head is switched off (%s=off): her stored tiles paint" % ENV_KEY)
    note = ""
    if want and want != "auto":
        if want in tiers:
            short = unmet(tiers[want], facts)
            why = "named by hand (%s=%s)" % (ENV_KEY, want)
            if short:
                why += "; this machine falls short: %s. If the drawing service cannot start, her tiles paint" \
                       % "; ".join(short)
            return rec(want, "hand", why)
        note = "%s=%s names no mouth tier (known: %s); the probe decides. " % (ENV_KEY, want, ", ".join(order))
    for name in order:
        short = unmet(tiers[name], facts)
        if short:
            passed[name] = short
            continue
        if name == "tiles":
            why = "her stored tiles paint"
            if passed:
                why += " (" + "; ".join("%s %s" % (n, ", ".join(r)) for n, r in passed.items()) + ")"
        else:
            why = "%s: this machine has room for it" % (tiers[name].get("label") or name)
        return rec(name, "probe", note + why)
    return rec("tiles", "probe", note + "no tier fits this machine: her stored tiles paint")


def choose(env: dict | None = None, probe=None, tab: dict | None = None) -> dict:
    """Probe once and pick. `probe` is injectable for tests; the default is the voice tiers' probe (nvidia-smi only)."""
    if probe is None:
        from crissa_voice_tiers import probe as probe  # noqa: PLC0415
    return pick(probe(), tab=tab, env=env)


# ---- slice 2: Init's machine step and the launcher (2026-11-25, crissa-09; dd's K4 for Friday's cut) ----------
# His rule: "two tiered for laptop and gpu with installs depending. That test sits in init". Beside the voice pick in Init's
# machine step: probe once (the voice tiers' probe), pick, and ONLY when a drawn-head tier is chosen install its parts
# (crissa-1d's K5, crissa_flashhead_install) and take its timed chunk; a failed or missing install falls to his tiles,
# with the reason in plain words. A laptop gets tiles and nothing of the drawn head is installed. The pick is kept in
# <state home>/mouth-tier.json; the launcher sets the player's HOUSE_W2L from it (an HOUSE_W2L in the environment wins).
# DARK: CRISSA_MOUTH_TIER_INIT=1 (off = Init picks nothing, the launcher adds nothing: today).
import time as _time

RECORD = "mouth-tier.json"
INIT_KEY = "CRISSA_MOUTH_TIER_INIT"
TIMED_FACT = "flashhead_full_chunk_s"


def wired(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(INIT_KEY, "0")).strip().lower() in ("1", "true", "yes", "on")


def record_path(home: Path | None = None) -> Path:
    return _home(home) / RECORD


def read(home: Path | None = None) -> dict | None:
    try:
        d = json.loads(record_path(home).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("tier") else None
    except (OSError, ValueError):
        return None


def _write(rec: dict, home: Path | None = None) -> None:
    p = record_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def _installer():
    try:
        import crissa_flashhead_install  # noqa: PLC0415  (crissa-1d's K5; absent = the drawn head is not in this kit)
        return crissa_flashhead_install
    except ImportError:
        return None


# THE WARM STARTS AT SETUP (Init, 2026-11-30; his words: "Could this be run at Init for a new user? ... Would be complete at
# first exchange. Could you insert that into the correct place after the hardware scan within the init sequence? That would
# be where the pocket or turbo selection is made"). Once the drawn-head tier is SETTLED (after the timing's re-pick and its
# configure), the installer draws every warm start from the final service.json and saves it (make_warm), so the service
# loads them at its first start and her first line starts warm. A failure never stops the walk: a line in `say`, and the
# service makes them while idle after its first start, as before. Kill: CRISSA_INIT_WARM_START=0 (Setup skips the step).
WARM_KEY = "CRISSA_INIT_WARM_START"


def init_warm_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(WARM_KEY, "1")).strip().lower() not in ("0", "off", "false", "no")


def _warm_step(mod, home: Path | None, env: dict | None, progress) -> dict | None:
    """The settled drawn head's warm starts, made now. None = not run (killed, or the installer has no make_warm)."""
    if not init_warm_on(env) or mod is None or not hasattr(mod, "make_warm"):
        return None
    tell = progress if callable(progress) else (lambda s: None)
    try:
        res = dict(mod.make_warm(_home(home), say=lambda s: tell("face: " + str(s))) or {})
    except Exception as e:  # noqa: BLE001  a warm-up that breaks never stops the walk
        res = {"ok": False, "why": "its warm-up failed (%s)" % type(e).__name__}
    if res.get("ok"):
        secs = res.get("seconds")
        res["say"] = "face: ready for her first words (%d start pictures drawn ahead%s)" % (
            int(res.get("wanted") or res.get("made") or 0), " in %.0f s" % float(secs) if isinstance(secs, (int, float)) else "")
    elif res.get("skipped"):
        res["say"] = ""
    else:
        res["say"] = ("face: her first-words warm-up did not finish (%s); she makes it herself while idle after her first "
                      "start" % (str(res.get("why") or "no reason given")[:160]))
    return res


def ensure(home: Path | None = None, *, reprobe: bool = False, facts: dict | None = None, env: dict | None = None,
           probe=None, installer=None, tab: dict | None = None, library: str = "", progress=None) -> dict:
    """Init's mouth step: the saved pick, or probe once, pick, install a drawn-head tier's parts only when chosen (then its
    timed chunk, and pick again so FULL can win), make the settled drawn head's warm starts (2026-11-30), and save.
    Returns the record plus `say`: the lines Init shows. `progress(line)`: a line shown WHILE a long step runs."""
    rec = None if reprobe else read(home)
    say: list[str] = []
    real = facts is None and probe is None and installer is None      # Setup's own path (no test seam): may fetch Pocket
    if rec is None:
        if facts is None:
            if probe is None:
                from crissa_voice_tiers import probe as probe  # noqa: PLC0415
            facts = probe()
        f = dict(facts or {})
        got = pick(f, tab=tab, env=env)
        inst = None
        conf = None
        warm = None
        mod = None
        if got.get("conductor") == "flashhead":
            mod = installer if installer is not None else _installer()
            if mod is None:
                inst = {"ok": False, "why": "the drawn head's parts are not in this kit"}
            else:
                try:
                    st = dict(got.get("settings") or {})
                    if library:
                        st["library"] = str(library)     # the worn library's folder: its flashhead.json (1d's K5)
                    inst = dict(mod.install(_home(home), got["tier"], st) or {})
                except Exception as e:  # noqa: BLE001  an install that breaks never stops the walk
                    inst = {"ok": False, "why": "its install failed (%s)" % type(e).__name__}
            if inst.get("ok"):
                timed = inst.get("timed_chunk_s")
                if timed is None and hasattr(mod, "timed_chunk"):
                    try:
                        timed = mod.timed_chunk(_home(home))
                    except Exception:  # noqa: BLE001
                        timed = None
                if timed is not None:
                    f[TIMED_FACT] = float(timed)
                    again = pick(f, tab=tab, env=env)
                    if again.get("conductor") == "flashhead":
                        installed_tier = got["tier"]
                        got = again                              # FULL where the timed chunk allows it
                        if got["tier"] != installed_tier and hasattr(mod, "configure"):
                            # 11-26 (1d, his live 1.0.18): install() wrote the first pick's service config; the tier
                            # settled on after the timing gets its own, or the service runs the first one's decoder
                            st2 = dict(got.get("settings") or {})
                            if library:
                                st2["library"] = str(library)
                            try:
                                conf = dict(mod.configure(_home(home), got["tier"], st2) or {})
                            except Exception as e:  # noqa: BLE001
                                conf = {"ok": False, "why": "its configure failed (%s)" % type(e).__name__}
            else:
                why = "%s was chosen, but %s: her stored tiles paint" % (got.get("label") or got["tier"],
                                                                         inst.get("why") or "its install did not finish")
                passed = dict(got.get("passed_over") or {}, **{got["tier"]: [str(inst.get("why") or "install")]})
                tiles = (tab or table()).get("tiers", {}).get("tiles") or {}
                got = {"tier": "tiles", "conductor": "off", "label": tiles.get("label") or "tiles", "named_by": "install",
                       "why": why, "passed_over": passed, "settings": {}}
        if got.get("conductor") == "flashhead" and (inst or {}).get("ok"):
            warm = _warm_step(mod, home, env, progress)     # the tier is settled: her first line starts warm
        rec = dict(got, install=inst, configure=conf, warm=warm, facts={k: f.get(k) for k in ("gpu", "gpu_name", "gpu_free_gb", "gpu_total_gb", "os",
                                                                  TIMED_FACT) if k in f},
                   at=_time.strftime("%Y-%m-%dT%H:%M:%S%z"), picked_by="init")
        _write(rec, home)
        say.append("face: %s (picked now) - %s" % (rec.get("label") or rec["tier"], rec.get("why") or ""))
        if (warm or {}).get("say"):
            say.append(warm["say"])
        v = voice_beside(rec, home, install=real and _voice_install_on(env), env=env)
        if v.get("say"):
            say.append(v["say"])
    else:
        say.append("face: %s - %s" % (rec.get("label") or rec["tier"], rec.get("why") or ""))
    out = dict(rec)
    out["say"] = say
    return out


# THE VOICE BESIDE THE DRAWN HEAD (84's ruling 2026-11-28, on e4's Wall parity table: a stranger's fresh card install got
# Turbo beside the drawn head, the two programs taking turns on the card = the morning's starvation; his Wall names Pocket):
# when her face is the drawn head, her voice is POCKET, on the processor, so the card only draws. Setup's pick installs
# Pocket when it is not there and names it in agent.json's tts block, marked "set_by": "mouth-tier"; on her tiles the
# voice stays the voice tier's chain as before, and a block this rule wrote is taken back (only that one). An owner's own
# tts block is NEVER written over. Pocket missing: nothing is written and the line says so in plain words (her voice then
# stays on the card beside the drawn head). The house never (its own config names its voices).
# Kill: CRISSA_DRAWN_HEAD_POCKET=0.
SET_BY = "mouth-tier"
DRAWN_VOICE = "pocket"


def drawn_voice_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_DRAWN_HEAD_POCKET", "1")).strip().lower() not in ("0", "off", "false", "no")


def _agent_path(home: Path | None) -> Path:
    return _home(home) / "agent.json"


def _agent_read(home: Path | None) -> dict:
    try:
        d = json.loads(_agent_path(home).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _agent_write(doc: dict, home: Path | None) -> None:
    p = _agent_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp-mouth-tier")
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def _is_house() -> bool:
    try:
        import crissa_tts  # noqa: PLC0415
        return bool(crissa_tts._house())
    except Exception:  # noqa: BLE001
        return False


def _voice_install_on(env: dict | None = None) -> bool:
    try:
        import crissa_voice_install as VI  # noqa: PLC0415
        return bool(VI.enabled(env))
    except Exception:  # noqa: BLE001
        return False


def _pocket_installed() -> bool:
    try:
        import crissa_voice_tiers as VT  # noqa: PLC0415
        return bool(VT.installed(DRAWN_VOICE))
    except Exception:  # noqa: BLE001
        return False


def _install_pocket(progress=print) -> tuple[bool, str]:
    """(ok, why): Pocket through the voice installer's own walk (its pinned installer, its checks)."""
    try:
        import crissa_voice_install as VI  # noqa: PLC0415
        import crissa_voice_tiers as VT  # noqa: PLC0415
        chosen, tried = VI._walk([DRAWN_VOICE], VT.table(), progress, VI._stream, VT.installed,
                                 "her voice beside the drawn head")
        if chosen == DRAWN_VOICE and _pocket_installed():
            return True, ""
        return False, str((tried[-1] if tried else {}).get("why") or "its installer did not finish")
    except Exception as e:  # noqa: BLE001  an install that breaks is a reason, never a crash
        return False, "its installer could not run (%s)" % type(e).__name__


def voice_beside(rec: dict | None, home: Path | None = None, *, install: bool = False, env: dict | None = None,
                 installed=None, installer=None) -> dict:
    """Keep agent.json's tts in step with her face. Returns {"action": named | kept_owner | taken_back | missing | none,
    "say": the plain line for Setup's card ('' when nothing changed)}. `install`: Setup may fetch Pocket (a launch never
    does). `installed` / `installer`: test seams."""
    e = os.environ if env is None else env
    if not drawn_voice_on(e) or _is_house():
        return {"action": "none", "say": ""}
    doc = _agent_read(home)
    block = doc.get("tts") if isinstance(doc.get("tts"), dict) else None
    ours = bool(block) and block.get("set_by") == SET_BY
    drawn = str((rec or {}).get("conductor") or "") == "flashhead"
    if not drawn:
        if ours:
            doc.pop("tts", None)
            _agent_write(doc, home)
            return {"action": "taken_back", "say": "voice: her face is her tiles, so her voice is picked for this "
                                                  "machine again (Pocket was named only for the drawn head)"}
        return {"action": "none", "say": ""}
    if block and not ours:
        return {"action": "kept_owner", "say": "voice: kept as you named it (%s)" % (block.get("engine") or "your setting")}
    if ours and str(block.get("engine") or "") == DRAWN_VOICE:
        return {"action": "none", "say": ""}
    have = (installed or _pocket_installed)()
    why = ""
    if not have and install:
        have, why = (installer or _install_pocket)()
    if not have:
        return {"action": "missing",
                "say": "voice: Pocket %s, so her voice stays on the graphics card beside the drawn head; when both are "
                       "busy her face may fall back to her tiles" % ("could not be installed (%s)" % why if why else
                                                                     "is not installed on this computer")}
    doc["tts"] = {"engine": DRAWN_VOICE, "set_by": SET_BY,
                  "why": "the drawn head uses the graphics card, so her voice runs on the processor"}
    _agent_write(doc, home)
    return {"action": "named", "say": "voice: Pocket, on the processor, speaks for her, so the graphics card only "
                                      "draws her face"}


def player_env(home: Path | None = None, env: dict | None = None) -> dict:
    """What the launcher adds to the player: HOUSE_W2L from the saved pick. {} when unwired, no pick, or already set."""
    e = os.environ if env is None else env
    if not wired(e):
        return {}
    rec = read(home)
    forced = str(e.get("HOUSE_W2L") or "").strip()
    if rec or forced:                          # the voice beside the face this start really wears (no install here)
        try:
            voice_beside(dict(rec or {}, conductor=forced or (rec or {}).get("conductor")), home, install=False, env=e)
        except Exception:  # noqa: BLE001  the voice rule never stops a start
            pass
    if forced:
        return {}
    if not rec or rec.get("conductor") not in ("flashhead", "off"):
        return {}
    return {"HOUSE_W2L": str(rec["conductor"])}


def drawn_launch(home: Path | None = None, port: int | None = None, env: dict | None = None, installer=None) -> dict:
    """What the launcher starts and sets for a drawn-head pick: {"lane": child or None, "env": {"player", "speak",
    "bridge"}}. Empty when unwired, when the pick is not a drawn head, or when the installer is missing (crissa-1d's
    K5: crissa_flashhead_install.lane / launch_env)."""
    e = os.environ if env is None else env
    out: dict = {"lane": None, "env": {}}
    rec = read(home)
    if not wired(e) or not rec or rec.get("conductor") != "flashhead":
        return out
    mod = installer if installer is not None else _installer()
    if mod is None:
        return out
    try:
        out["lane"] = mod.lane(_home(home), port) if port is not None else None
        out["env"] = dict(mod.launch_env(_home(home), port) or {})
    except Exception:  # noqa: BLE001  a broken install: her tiles, as before
        return {"lane": None, "env": {}}
    return out
