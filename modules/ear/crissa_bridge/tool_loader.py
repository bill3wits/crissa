"""The tool loader: each of her tools states what it NEEDS, and a tool this computer cannot run is withheld.

(2026-12-05, build 27, steps 1 of DESIGN-20261205-crissa-tools-repo.md; DARK: CRISSA_TOOL_LOADER=1, default off.)

One manifest per tool and per Wall-facing skill: <pack>/modules/tools/<id>/tool.json, and an installed pack's
<state home>/tools.d/<id>/tool.json (the same id there wins). Schema `crissa-tool/v1`: id, title, version, provides,
kind (tool | skill | service), needs {wall, hardware, services, env}, switch, optional keys, test, licence.

The rule, in five lines:
  1. A manifest with a wrong schema, an unknown need or a name that does not fit is REFUSED with a reason; the rest load.
  2. Each need is answered by what the kit already knows: lib/crissa_capability (an NVIDIA card, a camera), the egress
     kill switch (the network), the parts of the pack that are installed (the Wall's own files), the environment.
  3. A tool with every need met is `ok`; with one unmet it is `greyed` with ONE plain reason ("no camera on this computer").
  4. Only `ok` tools (and tool names no manifest speaks for) reach her brain; a greyed or refused tool is never offered,
     so she never promises it. Never an error, never a half-tool.
  5. Services are declared, not probed here (a service that is down is a runtime answer, not a load-time one); the
     tool's own switch stays the tool's own business (its module already offers nothing when it is off).
Nothing here measures hardware: it asks lib/crissa_capability. CRISSA_CAPABILITY=0 (that module's kill) makes every
hardware need met."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .home import HOME, PACK_ROOT

SCHEMA = "crissa-tool/v1"
SWITCH_ENV = "CRISSA_TOOL_LOADER"
DIR_ENV = "CRISSA_TOOLS_DIR"                 # one folder instead of the two below (a test, or an install's own place)
KINDS = ("tool", "skill", "service")
HARDWARE = ("gpu", "camera", "microphone", "network", "none")
# a Wall part -> the file whose presence says this install carries it (relative to the pack root)
WALL_PARTS = {
    "player": "scripts/house-conductor.py",
    "panel": "lib/crissa_panel_addons.py",
    "knowledge_lane": "modules/knowledge",
    "render": "modules/render",
    "voice_tiers": "lib/crissa_voice_tiers.py",
    "display_window": "lib/crissa_display.py",
}
REQUIRED = ("schema", "id", "title", "version", "provides", "kind", "needs", "switch", "test", "licence")
NEED_KEYS = ("wall", "hardware", "services", "env")


INSTALLED = ".installed.json"                # <state home>/tools.d/.installed.json: what a pack download put in place (lib/crissa_pack_download)


def pack_state(root=None, home=None) -> dict:
    """The ONE answer to "is the tools pack here": {state built-in | installed | absent, tag, ids}.
    built-in = this kit's own modules/tools holds manifests; installed = a download put manifests in <home>/tools.d and
    left its record (.installed.json); absent = neither (a wall-only install). Built in wins, the tag is still told.
    Plain reads only: nothing is imported from the pack and nothing runs."""
    base = Path(root) if root else PACK_ROOT
    tag, ids = "", []
    if home:
        try:
            rec = json.loads((Path(home) / "tools.d" / INSTALLED).read_text(encoding="utf-8"))
            if isinstance(rec, dict):
                ids = [i for i in (rec.get("ids") or []) if isinstance(i, str)
                       and (Path(home) / "tools.d" / i / "tool.json").is_file()]
                tag = str(rec.get("tag") or "") if ids else ""
        except (OSError, ValueError):
            pass
    try:
        built = any((p / "tool.json").is_file() for p in (base / "modules" / "tools").iterdir() if p.is_dir())
    except OSError:
        built = False
    return {"state": "built-in" if built else ("installed" if ids else "absent"), "tag": tag, "ids": ids}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _dirs(env) -> list:
    one = str(env.get(DIR_ENV) or "").strip()
    return [Path(one)] if one else [PACK_ROOT / "modules" / "tools", HOME / "tools.d"]


def _words(v) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)


def _check(m, folder: str) -> str:
    """'' when the manifest is well formed, else the reason it is refused."""
    if not isinstance(m, dict):
        return "not a JSON object"
    if m.get("schema") != SCHEMA:
        return "schema is %r, not %s" % (m.get("schema"), SCHEMA)
    miss = [k for k in REQUIRED if k not in m]
    if miss:
        return "missing %s" % ", ".join(miss)
    if str(m["id"]) != folder:
        return "id %r does not match its folder %r" % (m["id"], folder)
    if m["kind"] not in KINDS:
        return "kind %r is not one of %s" % (m["kind"], "/".join(KINDS))
    if not _words(m["provides"]) or not m["provides"]:
        return "provides must be a list of names"
    n = m["needs"]
    if not isinstance(n, dict):
        return "needs must be an object"
    bad = [k for k in n if k not in NEED_KEYS]
    if bad:
        return "unknown need %s" % ", ".join(sorted(bad))
    for k in NEED_KEYS:
        if k in n and not _words(n[k]):
            return "needs.%s must be a list of words" % k
    for w in n.get("wall") or []:
        if w.split(">=")[0].strip() not in WALL_PARTS:
            return "unknown Wall part %r" % w
    for h in n.get("hardware") or []:
        if h not in HARDWARE:
            return "unknown hardware %r" % h
    sw = m["switch"]
    if not isinstance(sw, dict) or not isinstance(sw.get("env"), str) or sw.get("default") not in ("on", "off"):
        return "switch must be {env, default on|off} (env may be empty: no switch)"
    if not str(m["test"]).strip():
        return "test is empty"
    if "permissions" in m:                         # (12-14, the Office tool gate) a block that is there must be well formed
        try:
            sys.path.insert(0, str(PACK_ROOT / "modules" / "tools"))
            import tool_gate
            why = tool_gate.valid(m["permissions"])
        except Exception:  # noqa: BLE001 - no gate module here: the block is not judged
            why = ""
        if why:
            return why
    return ""


def check_manifest(m, folder: str) -> str:
    """The manifest check, public: '' when well formed, else the reason (the pack download asks this before it copies one)."""
    return _check(m, folder)


def _capability():
    try:
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_capability
        return crissa_capability
    except Exception:  # noqa: BLE001 - no capability module in this install: nothing is blanked for a fact nobody holds
        return None


def _network_ok(env) -> bool:
    try:
        lib = str(PACK_ROOT / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        import crissa_egress
        return not crissa_egress.killed(HOME, env)
    except Exception:  # noqa: BLE001
        return True


def _unmet(m: dict, env, facts, cap) -> str:
    """The ONE plain reason this manifest's first unmet need gives, or ''."""
    n = m["needs"]
    for w in n.get("wall") or []:
        part = w.split(">=")[0].strip()
        if not (PACK_ROOT / WALL_PARTS[part]).exists():
            return "needs the Wall's %s" % part.replace("_", " ")
    killed = cap is not None and not cap.enabled(env)
    for h in n.get("hardware") or []:
        if h == "gpu" and not killed and facts.get("nvidia") is False:
            return cap.NEEDS_GPU if cap else "needs an NVIDIA GPU"
        if h == "camera" and not killed and facts.get("camera") is False:
            return cap.NO_CAMERA if cap else "no camera on this computer"
        if h == "network" and not _network_ok(env):
            return "needs the network (the search kill switch is on)"
    for k in n.get("env") or []:
        if str(env.get(k) or "").strip().lower() in ("", "0", "off", "false", "no"):
            return "needs %s set" % k
    return ""


def statuses(env=None, facts=None) -> list:
    """[{id, kind, provides, status ok|greyed|refused, reason, switch, test}] for every manifest found, in id order."""
    env = os.environ if env is None else env
    cap = _capability()
    if facts is None:
        try:
            facts = cap.facts(HOME, dict(env)) if cap else {}
        except Exception:  # noqa: BLE001
            facts = {}
    seen = {}
    for root in _dirs(env):
        try:
            names = sorted(p.name for p in root.iterdir() if (p / "tool.json").is_file())
        except OSError:
            continue
        for name in names:
            try:
                m = json.loads((root / name / "tool.json").read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                seen[name] = {"id": name, "kind": "", "provides": [], "status": "refused",
                              "reason": "unreadable: %s" % type(e).__name__, "switch": "", "test": ""}
                continue
            why = _check(m, name)
            pv = list(m["provides"]) if isinstance(m, dict) and _words(m.get("provides")) else []
            seen[name] = ({"id": name, "kind": "", "provides": pv, "status": "refused", "reason": why,
                           "switch": "", "test": ""} if why else
                          {"id": name, "kind": m["kind"], "provides": list(m["provides"]), "switch": m["switch"]["env"],
                           "test": m["test"], "reason": _unmet(m, env, facts, cap)})
            if not why:
                seen[name]["status"] = "greyed" if seen[name]["reason"] else "ok"
    return [seen[k] for k in sorted(seen)]


def office_filter(tools: list) -> list:
    """(12-14) see tool_gate_call.office_filter; kept here so the loader's callers have one name."""
    from . import tool_gate_call
    return tool_gate_call.office_filter(tools)


def offered(tools: list, env=None, facts=None) -> list:
    """`tools` (her schema list) without any tool a manifest speaks for that is not ok.
    With NO manifest found anywhere the loader changes nothing (b28: it used to return [] = no tools at all) and says
    so in one line. (There is no wall-only marker: no installer option writes one.)
    When manifests exist, a name no manifest speaks for still passes; any greyed or refused manifest withholds its tools."""
    sts = statuses(env, facts)
    if not sts:
        print("tool loader: no manifests found; her tools are left as they were", file=sys.stderr)
        return office_filter(tools)
    held = set()
    for s in sts:
        if s["status"] != "ok":                    # greyed or refused: not offered (a refused one still names what it spoke for)
            held.update(s["provides"])
    keep = []
    for t in tools or []:
        if ((t or {}).get("function") or {}).get("name") in held:
            continue
        keep.append(t)
    return office_filter(keep)
