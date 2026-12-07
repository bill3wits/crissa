"""The Control Panel's second look (build 26, first cut; CRISSA_PANEL_V2, default OFF).

Pure: the rows the panel already built go in, tabs come out. One data file (config/crissa-panel-v2.json) says which
station each unit family is, which tab it sits on, its place in the flow and the one sentence its hover shows; a row
no station claims lands on the core tab as "not sorted" with its own why, never blank. The page (display/crissa-panel-v2.js)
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


def layout(cfg: dict, env=None) -> dict:
    lay = cfg.get("layout") or {}
    return {"two_columns": two_columns(env) and bool(lay.get("groups")), "labels": bool(lay.get("labels")),
            "groups": [{k: g.get(k) for k in ("id", "title", "col", "boxes")} for g in lay.get("groups") or []],
            "home": dict(lay.get("home") or {})}


def load(path) -> dict:
    return json.loads(Path(path).read_text())


def _bare(u: str) -> str:
    u = str(u or "")
    return u[:-8] if u.endswith(".service") else u


def short_name(unit: str) -> str:
    b = _bare(unit)
    for p in ("crissa-", "crissa-", "lane:", "proc:", "build:"):
        if b.startswith(p):
            return b[len(p):]
    return b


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
    quiet = quiet or parked
    why_off = str(row.get("attn_why") or row.get("note") or "").strip() if quiet else ""
    return {"kind": "service", "unit": unit, "short": short, "label": row.get("label") or short,
            "icon": s.get("icon") or "dot", "station": s["id"], "col": s.get("col") or ("keep" if s.get("path") == "support" else ""), "tab": s["tab"], "sorted": sorted_,
            "health": "off" if quiet else health, "active": row.get("active") or "", "port": row.get("port"),
            "hover": {"name": s.get("full") or short,
                      "sentence": s["sentence"] + ((" Off now, nothing failed: %s." % why_off) if why_off else ""),
                      "file": fil, "unit_file": unit_file}}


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
    for it in out:
        if it.get("also"):
            it["hover"]["also"] = [a["short"] for a in it["also"]]
    return out


def view(cfg: dict, rows: list, *, unit_dirs=(), root: str = "", settings=None, areas=None, lookup=None,
         lamps=None, env=None) -> dict:
    """{tabs:[{id,title,icon,sentence,state,items,depends}], stations:[...], edges}. Items: services (a row each) and the
    kit's tools (no lamp). A dependency that is a core station is marked shared on the tab that names it."""
    settings = settings or {}
    stations = {s["id"]: s for s in cfg.get("stations") or []}
    by_tab: dict = {}
    for r in rows or []:
        if not r.get("unit"):
            continue
        it = _item(cfg, r, unit_dirs, root, lookup)
        if it["station"] == "unsorted" and r.get("addon"):
            it["tab"] = "krew"
        by_tab.setdefault(it["tab"], []).append(it)
    for t in cfg.get("tools") or []:
        by_tab.setdefault(t["tab"], []).append(
            {"kind": "tool", "unit": "", "short": t["title"], "label": t["title"], "icon": t["icon"], "station": t["id"],
             "tab": t["tab"], "sorted": True, "health": "", "active": "", "dark": bool(t.get("dark")),
             "hover": {"name": t["full"], "sentence": t["sentence"], "file": t.get("file") or "", "unit_file": ""},
             "depends": list(t.get("depends") or [])})
    held = 0
    for a in areas or []:
        if a.get("id") == "krew":
            held = int(a.get("held") or 0)
    tabs = []
    for t in cfg.get("tabs") or []:
        items = fold(by_tab.get(t["id"], []))
        items.sort(key=lambda i: (i["kind"] == "tool", stations.get(i["station"], {}).get("path") == "support", stations.get(i["station"], {}).get("stage", 0), i["short"]))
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
        if t.get("hide_empty") and not items:
            state = "empty"
        tabs.append({"id": t["id"], "title": t["title"], "icon": t.get("icon", ""), "sentence": t["sentence"],
                     "state": state, "items": items, "depends": deps})
    return {"ok": True, "tabs": tabs,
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
    bad = [s["id"] for s in cfg.get("stations") or [] if not (s.get("title") or s.get("hardware")) or not s.get("sentence") or not s.get("icon") or not s.get("full")]
    bad += [t["id"] for t in cfg.get("tools") or [] if not t.get("sentence") or not t.get("icon") or not t.get("full")]
    return bad
