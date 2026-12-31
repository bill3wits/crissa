"""The Control Panel's second look (build 26, first cut; CRISSA_PANEL_V2, default OFF).

Pure: the rows the panel already built go in, tabs come out. One data file (config/crissa-panel-v2.json) says which
station each unit family is, which tab it sits on, its place in the flow and the one sentence its hover shows; a row
no station claims lands on the core tab as "not sorted" with its own why, never blank. The tools pack (crissa-tools)
loads the Crissa Kit tab: a normal call treats the pack as installed, and a caller that says it is absent drops that
tab's toolkit rows and marks the tab not loaded. The knowledge lane stays; it is a core service on the tab, not a tool.
The page (display/crissa-panel-v2.js)
draws the clean list, the box (Logs | Script | Restart | Diagram) and the minimap from this view and from the panel's own
routes (/v1/journal, /v1/script, /v1/action): this module adds no way to run anything.
Kill: CRISSA_PANEL_V2=0 (the default). Off, the page and the server are the old ones byte for byte.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
from pathlib import Path

_FALSE = ("", "0", "off", "false", "no")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_V2", "0")).strip().lower() not in _FALSE


def two_columns(env=None) -> bool:
    """12-05: the Core tab in two fixed columns and the log box in all the width left (CRISSA_PANEL_TWO_COLUMNS, default on
    for build 26; 0 = the old fill of as many columns as fit, the grip and the 40 % box)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_TWO_COLUMNS", "1")).strip().lower() not in _FALSE


def settings_on_top(env=None) -> bool:
    """Build 29 part W: in the two-column look the Settings tab starts directly under the tab row at full width (the box column is
    hidden while Settings is the tab). CRISSA_PANEL_SETTINGS_ON_TOP=0 = before (the settings sit under the always-open box)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_SETTINGS_ON_TOP", "1")).strip().lower() not in _FALSE


def layout(cfg: dict, env=None) -> dict:
    lay = cfg.get("layout") or {}
    return {"two_columns": two_columns(env) and bool(lay.get("groups")), "labels": bool(lay.get("labels")),
            "settings_on_top": settings_on_top(env),
            "groups": [{k: g.get(k) for k in ("id", "title", "col", "boxes")} for g in lay.get("groups") or []],
            "home": dict(lay.get("home") or {})}


def load(path) -> dict:
    return json.loads(Path(path).read_text())


def pack_info(root, home=None) -> dict:
    """{state built-in | installed | absent, tag, line}: the Kit tab's one sentence about the tools pack.
    Asks tool_loader.pack_state (the loader's own check, this kit's copy, aimed at `root`); no loader module = no pack."""
    import sys
    base = Path(root) if root else Path()
    st = {"state": "absent", "tag": ""}
    here = Path(__file__).resolve().parents[1]               # the loader of THIS kit; `root` is only the place it looks at
    ear = str(here / "modules" / "ear")
    if (here / "modules" / "ear" / "crissa_bridge" / "tool_loader.py").is_file():
        added = ear not in sys.path
        if added:
            sys.path.insert(0, ear)
        try:
            from crissa_bridge import tool_loader
            st = tool_loader.pack_state(base, home)
        except Exception:  # noqa: BLE001 - a loader that cannot be read means no pack is claimed
            pass
        finally:
            if added and ear in sys.path:
                sys.path.remove(ear)
    line = {"built-in": "Crissa Tools: built in with this kit.",
            "installed": "Crissa Tools %s: installed from a download." % st.get("tag", "") if st.get("tag")
            else "Crissa Tools: installed from a download.",
            "absent": "Crissa Tools: not here (a wall-only install). Download it below."}[st["state"]]
    return {"state": st["state"], "tag": st.get("tag", ""), "line": line}


def pack_present(root, home=None) -> dict:
    """Which named pack this install holds. The Crissa Kit tab loads from crissa-tools, and that pack is here when the
    loader's one check (pack_info) says built in or installed. A missing root means the pack is not here."""
    return {"crissa-tools": pack_info(root, home)["state"] != "absent"}


def _pack_loads(tab_id: str, loaded_by: dict, packs) -> bool:
    """None means every pack a tab names is installed (a normal Wall). A map says otherwise."""
    name = loaded_by.get(tab_id) or ""
    if not name or packs is None:
        return True
    return bool(packs.get(name))


def _bare(u: str) -> str:
    u = str(u or "")
    return u[:-8] if u.endswith(".service") else u


def short_name(unit: str) -> str:
    b = _bare(unit)
    for p in ("crissa-", "crissa-", "lane:", "proc:", "build:"):
        if b.startswith(p):
            return b[len(p):]
    return b


def shown_name(station: dict, short: str, sorted_: bool = True) -> tuple:
    """(the plain name a row shows, a hover line of its own or ''). ONE table: a unit's entry in the station's `unit_names`,
    else the station's `shown`. A row no station claims keeps its raw name (its hover says it is not on the map yet)."""
    if not sorted_:
        return short, ""
    own = (station.get("unit_names") or {}).get(short) or {}
    return own.get("shown") or station.get("shown") or short, own.get("sentence") or ""


def claims(station: dict, row: dict) -> bool:
    name = _bare(row.get("unit") or "")
    for g in station.get("units") or []:
        if fnmatch.fnmatchcase(name, g):
            return True
    return False


def station_of(cfg: dict, row: dict) -> "dict | None":
    for s in cfg.get("stations") or []:
        if claims(s, row):
            return s
    return None


_EXEC = re.compile(r"^ExecStart=(.*)$", re.M)


def exec_file(unit: str, unit_dirs, root: str = "") -> str:
    """The script a unit runs, read from its unit file in the panel's own unit folder (no systemctl): the first
    path-like .py / .sh word of ExecStart, shown relative to the install when it lives there. '' when unknown."""
    for d in unit_dirs or []:
        p = Path(d) / (_bare(unit) + ".service")
        try:
            text = p.read_text()
        except OSError:
            continue
        for m in _EXEC.finditer(text):
            for w in m.group(1).split():
                w = w.strip("\"'")
                if w.endswith((".py", ".sh")) and "/" in w:
                    return w[len(root):].lstrip("/") if root and w.startswith(root) else w
    return ""


def _item(cfg, row, unit_dirs, root, lookup=None):
    s = station_of(cfg, row)
    sorted_ = s is not None
    s = s or {"id": "unsorted", "title": "", "full": "", "icon": "dot", "tab": "core", "stage": 0,
              "sentence": str(row.get("why") or row.get("note") or "Not on the map yet: it runs here, but no station claims it.")}
    unit = str(row.get("unit") or "")
    short = short_name(unit)
    shown, unit_sentence = shown_name(s, short, sorted_)
    unit_file = (unit + ".service") if unit and ":" not in unit and unit not in ("launcher",) else ""
    fil = exec_file(unit, unit_dirs, root) or (lookup(row) if lookup and unit_file else "") or s.get("file") or ""
    health = row.get("health") or ""
    # 12-05 (his eye: "camera red and ASR red"): the panel's own attention rule already calls a unit that is off on
    # purpose or not installed quiet; such a row is grey here, never red, and its hover says why it is off.
    quiet = health == "bad" and str(row.get("attn") or "") == "quiet"
    # 12-07 (his image: faceshell and wall amber; his rule 12-05: off-on-purpose rows are grey; 11-09: the lamp counts only what asks for a
    # hand): a row the server marked parked (closed by his choice) is grey too, and, being grey, never raises its station head's lamp.
    # Kill CRISSA_PANEL_PARKED_GREY=0.
    parked = (bool(row.get("parked")) and health == "warn"
              and os.environ.get("CRISSA_PANEL_PARKED_GREY", "1").strip().lower() not in ("0", "false", "no", "off"))
    # 12-18 (UI review S4): a lane held in standby (installed, not running, on purpose) reads health ok; a green lamp would say it runs
    standby = health == "ok" and (str(row.get("active") or "") == "standby" or bool(row.get("standby")))
    quiet = quiet or parked or standby
    why_off = str(row.get("attn_why") or row.get("note") or "").strip() if quiet else ""
    if standby and not why_off:
        why_off = "it is on standby, installed and started when it is needed"
    if row.get("brain_log"):             # b31 12-27 (CRISSA_PANEL_BRAIN_LOG_TILE): the brain's own log tile, named by the brain's menu name
        shown = str(row.get("label") or short)
        unit_sentence = "The log of this brain (the model server itself), live. Its tile comes first while it runs."
    item = {"kind": "service", "unit": unit, "short": short, "shown": shown, "label": row.get("label") or short,
            "icon": s.get("icon") or "dot", "station": s["id"], "col": s.get("col") or ("keep" if s.get("path") == "support" else ""), "tab": s["tab"], "sorted": sorted_,
            "health": "off" if quiet else health, "active": row.get("active") or "", "port": row.get("port"),
            "hover": {"name": s.get("full") or short, "internal": short,
                      "sentence": (unit_sentence or s["sentence"]) + ((" Off now, nothing failed: %s." % why_off) if why_off else ""),
                      "file": fil, "unit_file": unit_file}}
    if row.get("brain_log"):
        item.update(brain_log=True, brain_live=bool(row.get("brain_live")))
        if row.get("brain_inspect"):
            item["brain_inspect"] = True
        item["hover"]["name"] = shown
    kn_on = os.environ.get("CRISSA_PANEL_KNOWLEDGE_ACTIONS", "1").strip().lower() not in ("0", "off", "false", "no")
    if kn_on and (s["id"] == "knowledge" or row.get("knowledge_actions") or row.get("knowledge_status")):
        item["knowledge_actions"] = True
        if row.get("knowledge_status"):
            item["knowledge_status"] = dict(row["knowledge_status"])
    return item


_PIECE = ("lane:", "proc:", "build:")
_RANK = {"bad": 3, "warn": 2, "ok": 1, "": 0, "off": 0}


def fold(items: list) -> list:
    """Units are rows; the launcher's own lane:* / proc:* / build:* rows fold into the first unit of their station (its
    hover and its box list them), the worst health wins. A station with only pieces shows its first piece. Rows no
    station claims are marked `more` (the page puts them under one small fold at the end)."""
    plain, pieces, out = {}, {}, []
    for it in items:
        if it["kind"] != "service":
            out.append(it)
            continue
        if not it["sorted"]:
            it["more"] = True
            out.append(it)
            continue
        key = (it["tab"], it["station"])
        it["also"] = []
        if it["unit"].startswith(_PIECE):
            pieces.setdefault(key, []).append(it)
        else:
            plain.setdefault(key, it)
            out.append(it)
    for key, ps in pieces.items():
        head = plain.get(key)
        if head is None:
            head = ps[0]
            out.append(head)
            ps = ps[1:]
        for it in ps:
            head["also"].append({"unit": it["unit"], "short": it["short"], "health": it["health"]})
            if _RANK.get(it["health"], 0) > _RANK.get(head["health"], 0):
                head["health"] = it["health"]
            if it.get("knowledge_status") and not head.get("knowledge_status"):
                head["knowledge_status"] = dict(it["knowledge_status"])
            if it.get("knowledge_actions") and not head.get("knowledge_actions"):
                head["knowledge_actions"] = True
    for it in out:
        if it.get("also"):
            it["hover"]["also"] = [a["short"] for a in it["also"]]
    return out


_BRAIN_SERVICES = ("ops", "crew")


# Where Crew's model is written, newest first: the Krew pack's own engine unit (its model box and the Core tab's
# drop-in), then the older crew unit's drop-in.
import crissa_krew_door as _krew_door  # noqa: E402  (b30 D1: the one door core -> Krew)
_CREW_DROPINS = ((_krew_door.DROPIN_DIR, _krew_door.DROPIN_NAME, _krew_door.MODEL_ENV + "="),
                 ("crew.service.d", "60-brain.conf", "CREW_UNSLOTH_MODEL="))


def _crew_model_name(model: str) -> str:
    if not model or "://" in model or any(ch.isspace() for ch in model) or len(model) > 180:
        return ""
    p = Path(model)
    name = p.name
    if p.parent.name == "snapshots" and p.parent.parent.name.startswith("models--"):
        name = p.parent.parent.name[len("models--"):].split("--")[-1]       # a hub folder: the repo's name, not the hash
    if not name or name in (".", "..") or "://" in name:
        return ""
    return name[:80]


def crew_assigned(unit_dir) -> str:
    """The model name written for Crew (the Krew engine's drop-in, else the older crew drop-in). Empty when none names
    one. Reads files only; starts nothing."""
    if not unit_dir:
        return ""
    for folder, fname, key in _CREW_DROPINS:
        try:
            text = (Path(unit_dir) / folder / fname).read_text(encoding="utf-8")
        except OSError:
            continue
        model = ""
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or key not in s:
                continue
            model = s.split(key, 1)[1].strip().strip('"').strip("'")
            break
        name = _crew_model_name(model)
        if name:
            return name
    return ""


def brain_follow(tab: dict, env=None, crew_model: str = "", brain_state: dict | None = None) -> dict:
    """Crissa's toolkit uses Ops and shows nothing. Krew's tab says share Ops, or Crew primary and Ops backup. With
    `brain_state` (lib/crissa_brain_state.state) the words are the computed ones, never the constants."""
    raw = tab.get("brain")
    if not isinstance(raw, dict):
        return {}
    if str(raw.get("ride") or "") == "ops":
        line = " ".join(str(raw.get("line") or "").split())
        return {"ride": "ops", "line": line or "Uses Ops, the same connection as Crissa."}
    if str(raw.get("follow") or "") == "crew":
        popup = " ".join(str(raw.get("popup") or "").split())[:500]
        model = " ".join(str(crew_model or "").split())
        if "://" in model or len(model) > 80:
            model = ""
        primary = str(raw.get("primary") or "crew")
        backup = str(raw.get("backup") or "ops")
        if primary not in _BRAIN_SERVICES:
            primary = "crew"
        if backup not in _BRAIN_SERVICES or backup == primary:
            backup = "ops"
        if isinstance(brain_state, dict) and brain_state.get("state"):
            out = {"follow": "crew", "primary": str(brain_state.get("primary") or ""),
                   "backup": str(brain_state.get("backup") or ""), "using": str(brain_state.get("using") or ""),
                   "model": model, "state": str(brain_state["state"]), "line": str(brain_state.get("line") or "")}
        elif model:
            out = {"follow": "crew", "primary": primary, "backup": backup, "using": "crew", "model": model,
                   "line": "Primary Crew (%s), backup Ops. Skills stack on Crissa." % model}
        else:
            out = {"follow": "crew", "primary": primary, "backup": backup, "using": "crissa", "model": "",
                   "line": "Shares Ops with Crissa, so Render keeps the card. Skills stack on Crissa."}
        if popup:
            out["popup"] = popup
        return out
    service, fallback = str(raw.get("service") or ""), str(raw.get("fallback") or "")
    if service not in _BRAIN_SERVICES or fallback not in _BRAIN_SERVICES or service == fallback:
        return {}
    return {"service": service, "fallback": fallback}


def brain_roles(cfg: dict) -> dict:
    """Hover words for the two core loads. Which one a pack uses is that pack's tab."""
    raw = cfg.get("brain_roles") if isinstance(cfg.get("brain_roles"), dict) else {}
    out = {}
    for name in _BRAIN_SERVICES:
        text = raw.get(name)
        if isinstance(text, str) and text.strip():
            out[name] = " ".join(text.split())
    return out


def brain_service_of(unit: str) -> str:
    name = _bare(unit)
    for svc in _BRAIN_SERVICES:
        if name == svc or name.startswith(svc + "."):
            return svc
    return ""


def brain_assign(tab: dict, roles: dict | None = None, env=None) -> list:
    """The home page names the services whose models are assigned there. A port stays with the service."""
    roles = roles or {}
    e = os.environ if env is None else env
    split_on = str(e.get("CRISSA_KREW_VRAM_FIT", "0")).strip().lower() in ("1", "true", "yes", "on")
    out, seen = [], set()
    for item in tab.get("assign") or []:
        name = item if isinstance(item, str) else (item.get("service") if isinstance(item, dict) else "")
        name = str(name or "")
        if split_on and tab.get("id") == "core" and name == "crew":
            continue
        if name in _BRAIN_SERVICES and name not in seen:
            seen.add(name)
            out.append({"service": name, "hover": roles.get(name, "")})
    return out


def page_url(page: str, player: str) -> str:
    """A tab's path, joined to the player when that address is loopback. Anything else stays the path."""
    path = str(page or "")
    root = str(player or "").rstrip("/")
    if not path.startswith("/") or "://" in path:
        return ""
    if root.startswith("http://127.0.0.1") or root.startswith("http://localhost"):
        return root + path
    return path


NO_CARD_LINE = "Installed. It needs a graphics card, so it is not shown on this computer."


def needs_card(pid, home=None) -> bool:
    """True when plug-in `pid` needs an NVIDIA card: its manifest's own `needs`, else the kit's one table (lib/crissa_pack_brain).
    Reads files only."""
    try:
        import crissa_pack_brain
        return "nvidia" in (crissa_pack_brain.declared(str(pid), home).get("hardware") or [])
    except Exception:  # noqa: BLE001
        return False


def plugin_rows(plugins, has_card=None, home=None) -> list:
    """[{id, name, line}] for the Kit tab: "Name 1.0: 3 panel tiles, 23 tools, documents, a board." or, for a plug-in whose
    manifest could not be read, "Name: <the sentence>". The tools pack has its own line above, so it is not doubled here."""
    try:
        import crissa_plugins
    except ImportError:                       # a panel beside a core that has no plug-in list: the built-in row only
        return []
    out = []
    for p in plugins or []:
        if not isinstance(p, dict) or p.get("id") == crissa_plugins.TOOLS_ID:
            continue
        name = " ".join(x for x in (str(p.get("name") or p.get("id") or ""), str(p.get("version") or "")) if x)
        line = ("%s: %s" % (p.get("name") or p.get("id"), p["error"]) if p.get("error")
                else "%s: %s." % (name, crissa_plugins.brings(p)))
        if has_card is False and needs_card(p.get("id"), home):
            line = "%s: %s" % (p.get("name") or p.get("id"), NO_CARD_LINE)
        out.append({"id": str(p.get("id") or ""), "name": str(p.get("name") or ""), "line": line})
    return out


def _extra_downloads(cfg: dict, root: str = "") -> list:
    """Packs the kit's pin file names beyond the ones the panel's own list carries, offered on the Crissa Kit tab
    (A10: the pin file, not a fixed pair, says what can be downloaded)."""
    try:
        import crissa_pack_download as _dl
        have = {d.get("id") for d in cfg.get("downloads") or []}
        return [{"id": o["id"], "tab": "kit", "title": o["title"], "repo_name": o["name"],
                 "sentence": "Downloads the %s release this kit pins and checks it. Starts and installs nothing; the line shows the one command to run." % o["title"]}
                for o in _dl.offered(root=root or None) if o["id"] not in have]
    except Exception:  # noqa: BLE001  no pin reader = the panel's own two
        return []


def view(cfg: dict, rows: list, *, unit_dirs=(), root: str = "", settings=None, areas=None, lookup=None,
         lamps=None, env=None, packs=None, points=None, crew_model: str = "", pack_info=None, plugins=None, brain_state=None, pack_decision=None,
         has_card=None, home=None) -> dict:
    """{tabs:[{id,title,icon,sentence,state,items,depends}], stations:[...], edges}. Items: services (a row each) and the
    kit's tools (no lamp). A dependency that is a core station is marked shared on the tab that names it.
    packs=None (the default) means the tools pack is installed, so the Crissa Kit tab loads. A map from pack_present
    drops that tab's toolkit rows when crissa-tools is absent. Crissa's toolkit uses Ops and shows no chooser. Krew's
    tab says it shares Ops, or Crew is primary and Ops is the backup, from the Crew model named by crew_model. The
    home tab may carry assign.
    A port never comes back out."""
    settings = settings or {}
    stations = {s["id"]: s for s in cfg.get("stations") or []}
    loaded_by = {t["id"]: t.get("loaded_by") or "" for t in cfg.get("tabs") or []}
    by_tab: dict = {}
    for r in rows or []:
        if not r.get("unit"):
            continue
        it = _item(cfg, r, unit_dirs, root, lookup)
        if it["station"] == "unsorted" and r.get("addon"):
            it["tab"] = "krew"
        by_tab.setdefault(it["tab"], []).append(it)
    for t in cfg.get("tools") or []:
        if not _pack_loads(t["tab"], loaded_by, packs):
            continue
        by_tab.setdefault(t["tab"], []).append(
            {"kind": "tool", "unit": "", "short": t["title"], "label": t["title"], "icon": t["icon"], "station": t["id"],
             "tab": t["tab"], "sorted": True, "health": "", "active": "", "dark": bool(t.get("dark")),
             "hover": {"name": t["full"], "sentence": t["sentence"], "file": t.get("file") or "", "unit_file": ""},
             "depends": list(t.get("depends") or [])})
    roles = brain_roles(cfg)
    for items in by_tab.values():
        for it in items:
            svc = brain_service_of(it.get("unit") or "") if it.get("kind") == "service" else ""
            if svc and roles.get(svc):
                it["hover"]["name"] = "Ops" if svc == "ops" else "Crew"
                it["shown"] = "Ops brain" if svc == "ops" else "Crew brain"
                it["hover"]["sentence"] = roles[svc]
    held = 0
    for a in areas or []:
        if a.get("id") == "krew":
            held = int(a.get("held") or 0)
    tabs = []
    for t in cfg.get("tabs") or []:
        want = t.get("needs_addon")
        if want and plugins is not None:        # C6: a pack's tab comes from detection: none installed, or no card for it = no tab
            if want not in {p.get("id") for p in plugins if isinstance(p, dict)} or (has_card is False and needs_card(want, home)):
                continue
        items = fold(by_tab.get(t["id"], []))
        items.sort(key=lambda i: (not i.get("brain_live"), i["kind"] == "tool", stations.get(i["station"], {}).get("path") == "support", stations.get(i["station"], {}).get("stage", 0), i["short"]))
        deps = []
        for d in t.get("depends") or []:
            s = stations.get(d)
            if s:
                deps.append({"id": d, "title": s["title"], "full": s["full"], "shared": s["tab"] == "core"})
        for it in items:
            it["shared"] = [d for d in it.get("depends", []) if stations.get(d, {}).get("tab") == "core"]
        state = "ok"
        # 12-05: krew's twins of her camera and recognizer sit on this tab but do not mean krew is loaded
        if t.get("needs_addon") and not [i for i in items if i["kind"] == "service"
                                         and not stations.get(i["station"], {}).get("not_addon")]:
            hidden = held > 0 and not settings.get("show_krew", False)
            state = "hidden" if hidden else "not loaded"
        # the tools pack loads the Crissa Kit tab; without it the note is the same "not loaded" the page already draws
        if t.get("loaded_by") and not _pack_loads(t["id"], loaded_by, packs):
            state = "not loaded"
        if t.get("hide_empty") and not items:
            state = "empty"
        downs = []
        for d in list(cfg.get("downloads") or []) + _extra_downloads(cfg, root):
            if d.get("tab") == t["id"] and d.get("id"):
                if has_card is False and needs_card(d["id"], home):
                    continue                   # a pack that needs a card is not offered where there is none
                repo = str(d.get("repo") or "")
                if not repo:
                    try:
                        import crissa_pack_download as _dl
                        repo = _dl.repo_for(str(d["id"]), root=root or None, env=env)
                    except Exception:
                        repo = ""
                repo = repo or str(d.get("repo_name") or "")
                pinned, why, source = True, "", ""
                try:
                    import crissa_pack_download as _dl
                    pin = _dl.pin_for(str(d["id"]), root=root or None)
                    pinned = bool(pin)
                    if not pinned:
                        why = "This kit has no pinned %s release; nothing was downloaded." % (d.get("title") or d["id"])
                    elif "/" in repo and str((env if env is not None else os.environ).get("CRISSA_PULL_SOURCE_LINE", "1")).strip().lower() \
                            not in ("0", "off", "false", "no"):
                        source = "https://github.com/%s/releases/tag/%s" % (repo.strip("/"), pin["tag"])   # b30: the page of the pinned release
                except Exception:
                    pass
                if repo:
                    downs.append({"id": d["id"], "title": d.get("title") or d["id"], "repo": repo, "pinned": pinned,
                                  "reason": why, "sentence": d.get("sentence") or "", **({"source": source} if source else {})})
        row = {"id": t["id"], "title": t["title"], "icon": t.get("icon", ""), "sentence": t["sentence"],
               "state": state, "items": items, "depends": deps, "downloads": downs}
        page = str(t.get("page") or "")
        if page == "/render":                               # the Render page answers only with its switch on (CRISSA_RENDER_PAGE)
            try:
                import crissa_render_page as _rp
                if not _rp.on(env):
                    page = ""
            except Exception:  # noqa: BLE001 - no page module: no link to a page that cannot answer
                page = ""
        if page.startswith("/") and "://" not in page:
            row["page"] = page
        if t.get("loaded_by"):
            row["loaded_by"] = t["loaded_by"]
            if pack_info and t["loaded_by"] == "crissa-tools":
                row["pack"] = dict(pack_info)                  # built-in | installed (with its tag) | absent, and the line
            rows_p = plugin_rows(plugins, has_card, home)
            if rows_p:
                row["plugins"] = rows_p                        # A10: one row per installed plug-in, after the built-in row
        follow = brain_follow(t, env, crew_model=crew_model, brain_state=brain_state)
        if follow and follow.get("follow") == "crew" and isinstance(pack_decision, dict) and pack_decision.get("take"):
            follow["decision"] = {k: str(pack_decision.get(k) or "") for k in ("id", "name", "take", "why")}   # C6: what the card allows
        if follow:
            row["brain"] = follow
        assign = brain_assign(t, roles, env=env)
        if assign:
            row["assign"] = assign
        tabs.append(row)
    return {"ok": True, "tabs": tabs, "brain_roles": roles,
            "stations": [{k: s.get(k) for k in ("id", "title", "full", "icon", "tab", "stage", "sentence", "path", "col", "file",
                                                "lamp_from", "hardware")}
                         for s in cfg.get("stations") or []],
            "columns": cfg.get("columns") or [], "edges": cfg.get("edges") or [],
            # fault (d) 12-05: station lamps read by the server itself (Brain = the bridge's agent_connected)
            "lamps": {k: v for k, v in (lamps or {}).items() if v in ("ok", "warn", "bad")},
            "layout": layout(cfg, env)}


def broken_flow(cfg: dict) -> list:
    """Edge ends that name no station, and flow stations (a col) missing from the edges: a test fails on any."""
    ids = {s["id"] for s in cfg.get("stations") or []}
    bad = [e for e in cfg.get("edges") or [] if e[0] not in ids or e[1] not in ids]
    cols = {c["id"] for c in cfg.get("columns") or []}
    bad += [s["id"] for s in cfg.get("stations") or [] if s.get("col") and s["col"] not in cols]
    used = {x for e in cfg.get("edges") or [] for x in e}
    bad += [s["id"] for s in cfg.get("stations") or [] if s.get("col") and s["id"] not in used]
    return bad


def undescribed(cfg: dict) -> list:
    """Station and tool ids with a missing title, icon or sentence (a test fails on any)."""
    bad = [s["id"] for s in cfg.get("stations") or [] if not (s.get("title") or s.get("hardware")) or not s.get("sentence") or not s.get("icon") or not s.get("full") or not s.get("shown")]
    bad += [t["id"] for t in cfg.get("tools") or [] if not t.get("sentence") or not t.get("icon") or not t.get("full")]
    return bad
