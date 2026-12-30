"""A pack that brings its own brain: ONE decision, own or shared (build 28, C6).

The owner's words 12-10: when the Control Panel's button for such a pack is pressed it "should first start (if dual
possible) or connect to existing endpoint if no room. Only those two options available."

decide(world) -> {"take": "own" | "shared" | "none", "start", "why", "need_gb", "free_gb"}
  own     the pack's own brain answers already (start False), or there is room for it on the card (start True)
  shared  no room (or no card): the pack uses the brain already running; the pack's chain steps down to it
  none    the honest refusal: nothing answers and nothing fits; `why` says what to do

Only "own" and "shared" are ways to run. This module STARTS NOTHING: it reads (the card, files, two loopback looks, each
injected in tests) and answers. What the answer is used for is lib/crissa_krew_button.press.

What a pack declares (read from its panel manifest, else from the ONE table below, keyed by plug-in id):
  brain  {"unit": <the pack's brain unit>, "endpoint": <its base url>}
  needs  {"hardware": ["nvidia"]}

THE NEED (build 31, 2026-12-24): how much card memory the pack's brain needs is its MEASURED hold in the card memory table
(config/crissa-card-memory.json, through lib/crissa_card_memory), when the model is a kit preset with a measured row. Before,
it was the size of the model's files (22 GB for a brain measured at 41 on the card), so a second brain could be started into
too little room. A model with no measured row keeps the size of its files, and the sentence then says that its card memory
has not been measured. Kill switch CRISSA_KREW_NEED_FROM_TABLE=0: the size of the files for every model, as before.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SAFETY_GB = 2.0          # card memory kept free beyond what the brain needs
GB = 1e9
NEED_TABLE_ENV = "CRISSA_KREW_NEED_FROM_TABLE"     # kill switch (ships on): 0 = the size of the model's files, as before build 31

# The ONE table of what today's installed pack does not yet say in its manifest (the pack's manifest writer gains the same
# fields; a manifest that has them wins). Keyed by plug-in id; nothing else in the kit names a pack for this.
import crissa_krew_door as _krew_door  # noqa: E402  (b30 D1: the one door core -> Krew)
TABLE = {
    "krew": {"unit": _krew_door.UNIT, "endpoint": _krew_door.ENDPOINT, "model_env": _krew_door.MODEL_ENV,
             "hardware": ["nvidia"]},
}


def panel_module(name: str):
    """A module of the Control Panel's own package (the model box, the card reader), found by name when this install has the
    panel; None when it has not. The core never imports the panel's package, so it is asked at run time."""
    _lib()
    try:
        import importlib
        return importlib.import_module(name)
    except Exception:  # noqa: BLE001
        return None


def _lib(rel="lib"):
    p = str(Path(__file__).resolve().parents[1] / rel)
    if p not in sys.path:
        sys.path.append(p)


def declared(pid: str, home=None) -> dict:
    """{"unit", "endpoint", "model_env", "hardware"} for plug-in `pid`: the manifest's own `brain` and `needs` fields over the
    table's row. {} = this plug-in brings no brain of its own. Reads files only."""
    out = dict(TABLE.get(str(pid), {}))
    try:
        if home is None:
            _lib()
            import crissa_home
            home = crissa_home.HOME
        for folder in ("panel.d", "addons.d"):
            for f in sorted((Path(home) / folder).glob("*.json")):
                try:
                    m = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(m, dict) or str(m.get("id") or f.stem) != str(pid):
                    continue
                b = m.get("brain") if isinstance(m.get("brain"), dict) else {}
                for k in ("unit", "endpoint", "model_env"):
                    if isinstance(b.get(k), str) and b[k].strip():
                        out[k] = b[k].strip()
                n = m.get("needs") if isinstance(m.get("needs"), dict) else {}
                if isinstance(n.get("hardware"), list):
                    out["hardware"] = [str(x) for x in n["hardware"] if isinstance(x, str)]
                return out
    except Exception:  # noqa: BLE001
        pass
    return out


def gb_word(n) -> str:
    n = round(float(n), 1)
    return str(int(n)) if n == int(n) else str(n)


def decide(world: dict) -> dict:
    """The decision from a world: card (bool), free_gb (None = unreadable), need_gb (None = not known), kept_gb (room the
    avatar's drawn head still needs), margin_gb, own_answers, serving_answers. Pure."""
    card, free, need = bool(world.get("card")), world.get("free_gb"), world.get("need_gb")
    kept, margin = float(world.get("kept_gb") or 0.0), float(world.get("margin_gb", SAFETY_GB))
    serving = bool(world.get("serving_answers"))

    def out(take, why, start=False):
        return {"take": take, "start": bool(start), "why": why, "need_gb": need, "free_gb": free}

    def fallback(shared_why, none_why):
        return out("shared", shared_why) if serving else out("none", none_why)

    if world.get("own_answers"):
        return out("own", "The pack's own brain is already running.")
    if not card:
        return fallback("There is no graphics card on this computer, so the pack uses the brain already running.",
                        "There is no graphics card on this computer and no brain is running. Load a brain on the Core tab, "
                        "then check again.")
    if need is None:
        return fallback("The size of the pack's own brain is not known, so the pack uses the brain already running.",
                        "No brain is running and the size of the pack's own brain is not known. Load a brain on the Core "
                        "tab, then check again.")
    if free is None:
        return fallback("The card's free memory could not be read, so the pack uses the brain already running.",
                        "No brain is running and the card's free memory could not be read. Load a brain on the Core tab, "
                        "then check again.")
    have = "it needs %s GB, %s GB is free" % (gb_word(need), gb_word(free))
    if world.get("need_source") in ("files", "tested list"):
        have = ("it needs %s GB by the size of its files (the card memory it needs has not been measured), %s GB is free"
                % (gb_word(need), gb_word(free)))
    if kept:
        have += ", and %s GB is kept for the avatar's drawn head" % gb_word(kept)
    if float(free) - kept - margin >= float(need):
        return out("own", "There is room on the card for the pack's own brain (%s), so it is started." % have, start=True)
    return fallback("There is not room on the card for a second brain (%s), so the pack uses the brain already running." % have,
                    "No brain is running and there is not room on the card for one (%s). Unload something on the Core tab, "
                    "then check again." % have)


# ---- reading the world (every reader injectable) --------------------------------------------------------------------

def _card_free(card=None):
    if card is None:
        km = panel_module("crissa_panel_krew_models")
        if km is None:
            return None
        card = km.card_memory
    d = card() or {}
    return (d["free"] / GB) if d.get("read") and d.get("free") is not None else None


def _nvidia() -> bool:
    _lib()
    import crissa_capability
    return crissa_capability.facts().get("nvidia") is not False


def drawn_head_gb(home=None, probe=None) -> float:
    """Card memory the avatar's drawn head still needs: its cap plus headroom (config/flashhead-kit.json, the figures the
    service itself uses) when the face mode is the drawn head and its service does not answer yet; else 0."""
    try:
        _lib()
        import crissa_mouth_tiers as mt
        rec = mt.read(home) or {}
        if "flashhead" not in str(rec.get("tier") or ""):
            return 0.0
        cfg = json.loads((Path(__file__).resolve().parents[1] / "config" / "flashhead-kit.json").read_text(encoding="utf-8"))["common"]
        import crissa_brain_state as bs
        if (probe or bs.probe)("http://127.0.0.1:%d" % int(cfg["port"])):
            return 0.0                                     # loaded: it is already in the card's used figure
        return float(cfg["vram_cap_gb"]) + float(cfg["headroom_gb"])
    except Exception:  # noqa: BLE001
        return 0.0


def need_from_table(env=None) -> bool:
    e = os.environ if env is None else env
    # the pack button reads a second brain's need from its measured row in the card memory table; 0 = the size of the model's files, as before build 31
    return str(e.get(NEED_TABLE_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def _measured_gb(preset_id: str):
    """The measured hold of a kit preset's row in the card memory table, in this module's GB (the table counts 1,024 MiB to
    the GB, the card reader here 1e9 bytes); None = no measured row. The margin is SAFETY_GB, added by decide()."""
    try:
        _lib()
        import crissa_card_memory as cm
        n = cm.brain_need_for_preset(preset_id)
        return round(float(n["held_gb"]) * (1 << 30) / GB, 1) if n else None
    except Exception:  # noqa: BLE001
        return None


def need_and_source(unit_dir=None, env=None) -> dict:
    """{"gb", "source"} for the pack's brain model: the drop-in's choice, else the kit's leading preset.
    source "measured" = the model's measured hold in the card memory table; "files" = the size of its weight files;
    "tested list" = the tested list's figure for the same folder name (also a file size); None with gb None = not known."""
    out = {"gb": None, "source": None}
    try:
        km = panel_module("crissa_panel_krew_models")
        if km is None:
            return out
        pulls = {}
        root = Path(__file__).resolve().parents[1] / "config"
        for r in json.loads((root / "tested-pulls.json").read_text(encoding="utf-8")).get("pulls") or []:
            if isinstance(r, dict) and r.get("kind") == "brain":
                pulls[r.get("id")] = r.get("need_gb")
        presets = km.kit_presets()
        table = need_from_table(env)
        chosen = ""
        try:
            text = (km.unit_dropin_dir(unit_dir=unit_dir) / km.DROPIN_NAME).read_text(encoding="utf-8")
            for line in text.splitlines():
                if line.strip().startswith("Environment=" + km.KREW_MODEL_ENV + "="):
                    chosen = line.split("=", 2)[2].strip().strip('"')
        except OSError:
            chosen = ""
        if chosen:
            same = [p for p in presets if p["folder"] and p["folder"] == Path(chosen).name]
            for p in same if table else []:
                m = _measured_gb(p["id"])
                if m is not None:
                    return {"gb": m, "source": "measured"}
            n = km.weight_bytes(Path(chosen))
            if n:
                return {"gb": round(n / GB, 1), "source": "files"}
            for p in same:
                if pulls.get(p["id"]):
                    return {"gb": float(pulls[p["id"]]), "source": "tested list"}
            return out
        for p in presets[:1]:
            m = _measured_gb(p["id"]) if table else None
            if m is not None:
                return {"gb": m, "source": "measured"}
            if pulls.get(p["id"]):
                return {"gb": float(pulls[p["id"]]), "source": "tested list"}
    except Exception:  # noqa: BLE001
        pass
    return out


def model_need_gb(unit_dir=None) -> float | None:
    """The pack's brain model's need in GB (need_and_source()'s figure). None = not known."""
    return need_and_source(unit_dir)["gb"]


def read_world(pid: str, home=None, *, card=None, nvidia=None, probe=None, drawn_head=None, model_need=None, urls=None,
               unit_dir=None) -> dict:
    """The world for decide(): every reader injectable. urls = (the pack's brain url, the serving brain's url)."""
    _lib()
    import crissa_brain_state as bs
    probe = probe or bs.probe
    if urls is None:
        own_u = (declared(pid, home).get("endpoint") or "")
        urls = (own_u, bs.ops_url())
    own_u, ops_u = urls
    has_card = (nvidia or _nvidia)()
    need = {"gb": model_need(), "source": None} if model_need else need_and_source(unit_dir)
    return {"card": bool(has_card), "free_gb": _card_free(card) if has_card else None,
            "need_gb": need["gb"], "need_source": need["source"],
            "kept_gb": (drawn_head or (lambda: drawn_head_gb(home)))(), "margin_gb": SAFETY_GB,
            "own_answers": bool(own_u and probe(own_u, timeout=bs.PROBE_TIMEOUT)),
            "serving_answers": bool(ops_u and probe(ops_u, timeout=bs.PROBE_TIMEOUT))}
