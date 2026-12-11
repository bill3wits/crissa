"""Which plug-ins are installed: ONE answer (build 28, A10).

A plug-in is DATA to the kit: a manifest in one of the state home's folders. Nothing is added to the kit for it, and nothing it
brought is imported, executed or shelled out to here. What a plug-in can bring, and where each manifest goes:

    <home>/panel.d/*.json, <home>/addons.d/*.json   panel tiles (and a board: a tile naming a *dashboard.service unit and a page)
    <home>/tools.d/<id>/tool.json                    tool switches (the pack download writes tools.d/.installed.json)
    <home>/knowledge.d/*.json                        documents the knowledge lane may read

installed(home) -> rows of {id, name, version, tiles, tools, documents, board, source[, error]}, grouped by id, sorted by name.
The kit's own built-in tools are not a row. A manifest that cannot be read becomes a row with `error`, one plain sentence.
Pure stdlib plus the kit's own readers; never raises.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
TOOLS_ID = "tools"
TOOLS_NAME = "Crissa Tools"
ADDED_TOOLS_ID = "added-tools"


def _lib_path(rel: str) -> None:
    p = str(Path(__file__).resolve().parents[1] / rel)
    if p not in sys.path:
        sys.path.append(p)


def board_of(tiles) -> dict | None:
    """{unit, url} of the first tile that names a dashboard unit and a web page, else None. Data only."""
    for t in tiles if isinstance(tiles, list) else []:
        if not isinstance(t, dict):
            continue
        unit, href = str(t.get("unit") or ""), str(t.get("href") or "")
        if unit.endswith("dashboard.service") and href.startswith(("http://", "https://")):
            return {"unit": unit, "url": href}
    return None


def _row(pid: str, name: str = "") -> dict:
    return {"id": pid, "name": name or pid, "version": "", "tiles": 0, "tools": [], "documents": False, "board": None,
            "source": []}


def _text(v, n: int = 80) -> str:
    return str(v).strip()[:n] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""


def _home(home):
    if home:
        return Path(home)
    _lib_path("lib")
    import crissa_home
    return Path(crissa_home.HOME)


def _panel(rows: dict, home: Path) -> None:
    import crissa_panel_addons as addons
    good = {m["path"]: m for m in addons.installed_manifests(home)}
    for folder in addons.ADDON_FOLDERS:
        try:
            files = sorted((home / folder).glob("*.json"))
        except OSError:
            continue
        for f in files:
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(m, dict):
                    raise ValueError("not an object")
            except (OSError, ValueError):
                r = rows.setdefault(f.stem, _row(f.stem))
                r["error"] = "The manifest %s/%s cannot be read." % (folder, f.name)
                if folder not in r["source"]:
                    r["source"].append(folder)
                continue
            pid = _text(m.get("id"), 40) or f.stem
            r = rows.setdefault(pid, _row(pid))
            if folder not in r["source"]:
                r["source"].append(folder)
            if str(f) not in good:                       # the same id again in the second folder: one row, no second count
                continue
            r["name"] = _text(m.get("title") or m.get("name")) or r["name"]
            r["version"] = _text(m.get("version")) or r["version"]
            tiles = m.get("tiles")
            if isinstance(tiles, list):
                r["tiles"] += len(tiles)
                r["board"] = r["board"] or board_of(tiles)
            elif tiles is not None:
                r["error"] = "The manifest %s/%s has tiles that are not a list." % (folder, f.name)


def _tools(rows: dict, home: Path) -> None:
    tdir = home / "tools.d"
    try:
        ids = sorted(p.name for p in tdir.iterdir() if (p / "tool.json").is_file())
    except OSError:
        return
    rec_ids, tag = [], ""
    try:
        rec = json.loads((tdir / ".installed.json").read_text(encoding="utf-8"))
        if isinstance(rec, dict):
            rec_ids = [i for i in rec.get("ids") or [] if isinstance(i, str)]
            tag = _text(rec.get("tag"))
    except (OSError, ValueError):
        pass
    mine = [i for i in ids if i in rec_ids]
    other = [i for i in ids if i not in rec_ids]
    for pid, name, group, ver in ((TOOLS_ID, TOOLS_NAME, mine, tag), (ADDED_TOOLS_ID, "Added tools", other, "")):
        if not group:
            continue
        r = rows.setdefault(pid, _row(pid, name))
        r["tools"] = group
        r["version"] = r["version"] or ver
        r["source"].append("tools.d")


def _documents(rows: dict, home: Path) -> None:
    _lib_path("modules/knowledge")
    try:
        from crissa_knowledge import sources
        friends = sources.friends(home)
    except Exception:  # noqa: BLE001  the reader is the kit's; without it, read the folder the same plain way
        friends = []
        try:
            for f in sorted((home / "knowledge.d").glob("*.json")):
                try:
                    m = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(m, dict):
                    m.setdefault("id", f.stem)
                    if _ID.fullmatch(str(m["id"])):
                        friends.append(m)
        except OSError:
            pass
    for m in friends:
        pid = _text(m.get("id"), 40)
        if not pid:
            continue
        r = rows.setdefault(pid, _row(pid, _text(m.get("title"))))
        r["documents"] = True
        r["version"] = r["version"] or _text(m.get("version"))
        r["source"].append("knowledge.d")


def installed(home=None) -> list:
    """Every installed plug-in, one row per id, sorted by name. Never raises."""
    rows: dict = {}
    try:
        h = _home(home)
        for step in (_panel, _tools, _documents):
            try:
                step(rows, h)
            except Exception:  # noqa: BLE001  a reader that breaks costs its own folder, never the list
                continue
    except Exception:  # noqa: BLE001
        return []
    for r in rows.values():
        r["tools"] = sorted(r["tools"])
        order = {"panel.d": 0, "addons.d": 1, "tools.d": 2, "knowledge.d": 3}
        r["source"] = sorted(set(r["source"]), key=lambda s: order.get(s, 9))
    return sorted(rows.values(), key=lambda r: (r["name"].lower(), r["id"]))


def brings(row: dict) -> str:
    """What a plug-in brings, in plain words: "3 panel tiles, 23 tools, documents, a board"."""
    bits = []
    n = int(row.get("tiles") or 0)
    if n:
        bits.append("%d panel tile%s" % (n, "" if n == 1 else "s"))
    t = len(row.get("tools") or [])
    if t:
        bits.append("%d tool%s" % (t, "" if t == 1 else "s"))
    if row.get("documents"):
        bits.append("documents")
    if row.get("board"):
        bits.append("a board")
    return ", ".join(bits) or "nothing yet"
