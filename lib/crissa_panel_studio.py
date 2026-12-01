"""The Control Panel's Render area: the studio's engines in the User's words, the coach seat, the coach's loops.

The User 2026-11-09 (crissa-c5's plan, landed by crissa-b8): "Render returns with a coach". The studio itself
is the feed's (lib/render_studio, the house's or krew's through ~/.<state>/krew-render.json); the panel proxies its
routes and adds three things the feed does not say:

  - the engines grouped by what you want to make (a picture / change this picture / a clip from a picture / a clip
    from words / paid, in the cloud), each with the record's own tooltip: a recipes.json row (popup, purpose, licence,
    vram_gib, house_only). A chip with no recipe row keeps the feed's bare label; nothing is written freehand.
  - the coach seat: the Render host's own library when it is installed (the settings' studio.coach: its folder and
    the two roles the Render host plays), else Crissa through the agent she talks through. The User's pick in c5's
    thread. The coach's name is her library's own (its inventory's `agent`), never spelled here.
  - the coach's loops, read from her inventory (never typed), playable on the glass only while in Render.

Every word the page shows that is not data lives in the settings' `studio` block (config/crissa-panel.json), so the
groups and the cloud line are changed there, not here. Pure: reads files, never the network. Kill:
CRISSA_PANEL_STUDIO=0 (the Render area shows its tiles only).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

LOOP_ROLES = ("loop", "slide", "flourish")


def studio_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_STUDIO", "1")).strip().lower() not in ("0", "off", "false", "no")


def make_armed(env=None) -> bool:
    """Crissa's own render tools (render_still, render_batch) answer on her agent. Armed by the arming card
    (docs/checkpoints/crissa-render-skill-20261105/README.md, Arming), never by this panel."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_CRISSA_MAKE", "0")).strip().lower() in ("1", "on", "true", "yes")


def _read(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def coach_cfg(cfg: dict) -> dict:
    c = (cfg.get("studio") or {}).get("coach") or {}
    return c if isinstance(c, dict) else {}


def coach_library(root: str, coach: dict) -> Path:
    return Path(root) / str(coach.get("library") or "")


def coach_inventory(root: str, coach: dict) -> dict:
    if not coach.get("library"):
        return {}
    return _read(coach_library(root, coach) / "inventory.json")


def coach_installed(root: str, coach: dict) -> bool:
    """Her folder with its CORE.md and the roles the Render host plays (studio.coach.roles)."""
    roles = [r for r in (coach.get("roles") or []) if r]
    if not coach.get("library") or not roles or not (coach_library(root, coach) / "CORE.md").is_file():
        return False
    clips = coach_inventory(root, coach).get("clips") or {}
    return all(r in clips for r in roles)


def coach_name(root: str, coach: dict) -> str:
    n = str(coach.get("name") or coach_inventory(root, coach).get("agent") or "").strip()
    return n[:1].upper() + n[1:] if n else ""


def coach_loops(root: str, coach: dict) -> list:
    """Her loops, slides and flourishes, in the inventory's order; never a source film (rack `harvest`)."""
    out = []
    for key, c in (coach_inventory(root, coach).get("clips") or {}).items():
        if not isinstance(c, dict) or c.get("role") not in LOOP_ROLES or c.get("rack") == "harvest":
            continue
        if c.get("element") is False:
            continue
        label = str(c.get("label") or key)
        out.append({"key": key, "label": label.split("\u00b7", 1)[-1].strip() if "\u00b7" in label else label,
                    "title": label, "role": c.get("role"), "rack": c.get("rack") or ""})
    return out


def seat(root: str, coach: dict) -> str:
    """'coach' (the Render host's library is installed) or 'agent' (Crissa)."""
    return "coach" if coach_installed(root, coach) else "agent"


def recipe_files(cfg: dict, pointer: dict) -> list:
    """Where the recipe rows may be: the settings' studio.recipes, then krew's pointer (its `recipes`, or next to its
    lib the way krew lays itself out)."""
    out = [Path(p).expanduser() for p in ((cfg.get("studio") or {}).get("recipes") or []) if p]
    if pointer.get("recipes"):
        out.append(Path(str(pointer["recipes"])).expanduser())
    if pointer.get("lib"):
        lib = Path(str(pointer["lib"])).expanduser()
        out += [lib.parent / "plugins" / "krew-comfy" / "recipes.json", lib.parent.parent / "plugins" / "krew-comfy" / "recipes.json"]
    return out


def recipes(files) -> dict:
    """{id: recipe} from the first readable file of each kind; an earlier file wins per id."""
    out: dict = {}
    for f in files or []:
        d = _read(f)
        recs = d.get("recipes") if isinstance(d.get("recipes"), list) else []
        for r in recs:
            if isinstance(r, dict) and r.get("id") and r["id"] not in out:
                out[r["id"]] = r
    return out


def groups(cfg: dict) -> list:
    st = cfg.get("studio") or {}
    return [g for g in (st.get("groups") or []) if isinstance(g, dict) and g.get("id")]


def group_of(kind: str, gs: list) -> str:
    for g in gs:
        if kind in (g.get("kinds") or []):
            return g["id"]
    return ""


def engines(feed_engines: list, recs: dict, gs: list, *, house: bool) -> list:
    """The feed's chips with the record's words: group, tooltip (the recipe's popup verbatim, then its licence and
    size), and why a chip is greyed (not wired; a house-only recipe on a shipped kit)."""
    out = []
    for e in feed_engines or []:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        r = recs.get(e["id"]) or {}
        kind = str(r.get("kind") or e.get("kind") or "t2i")
        tip = str(r.get("popup") or e.get("popup") or r.get("purpose") or "")
        bits = []
        if r.get("license"):
            bits.append("Licence: " + str(r["license"]))
        if r.get("vram_gib"):
            bits.append(f"~{r['vram_gib']} GiB on the card")
        why = ""
        if r.get("house_only") and not house:
            why = "stays on the reference machine"
        elif e.get("wired") is False:
            why = "not wired on this computer"
        out.append({"id": e["id"], "label": str(e.get("label") or r.get("label") or e["id"]), "kind": kind,
                    "group": group_of(kind, gs), "tip": tip, "fine": " · ".join(bits), "why": why,
                    "recorded": bool(r)})
    return out


def cloud_chips(cfg: dict, env=None) -> list:
    """The paid, in-the-cloud row from the settings; greyed until the key its `key_env` names is set."""
    e = os.environ if env is None else env
    out = []
    for c in ((cfg.get("studio") or {}).get("cloud") or []):
        if not isinstance(c, dict) or not c.get("id"):
            continue
        keyed = bool(str(e.get(str(c.get("key_env") or ""), "") or "").strip()) if c.get("key_env") else False
        out.append({"id": c["id"], "label": c.get("label") or c["id"], "kind": "cloud", "group": "cloud",
                    "tip": c.get("tip") or "", "fine": c.get("cost") or "", "why": "" if keyed else (c.get("why_off") or
                    "needs its cloud key"), "recorded": True, "cloud": True})
    return out


def coach_message(want: str, engine: str, brief: str, do: str = "help") -> str:
    """The one line the seat sends (the Composer coach's pattern): what he wants, the chip, his words."""
    want = "".join(ch for ch in str(want or "") if ch.isalnum() or ch in "-_")[:40] or "picture"
    engine = "".join(ch for ch in str(engine or "") if ch.isalnum() or ch in "-_.")[:60]
    tag = "render make" if do == "make" else "render help"
    return f"[{tag}] want={want} engine={engine or '-'} brief={str(brief or '').strip()[:1200]}"
