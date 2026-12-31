"""ONE UPDATES CHECK (build 30, the User 12-17: "check for updates and pull docs updates at same time", "set cron to check?").

ONE function, `check()`, does in one go:

    the kit      the newest public release (the address the knowledge lane already reads for the docs: the release build
                 writes it to config/knowledge-release.json; <home>/knowledge/sources.json over it) against VERSION; and the
                 releases folder the Update button reads (no network)
    Render       the open-source programs and engines (lib/crissa_render_updates, its own cache and its own refusals)
    the docs     the kit's docs come WITH the kit: a newer release says so; on a press the knowledge lane is asked to read
                 its docs again (its own `release` and `manual` sources, the pull he approved 12-04)

It SUGGESTS. Nothing is downloaded, installed, started or run here: the install stays the User's press of Install. A refusal
(offline mode, kill-search, CRISSA_UPDATES_CHECK=0) makes no call and says why in one sentence.

WHEN: only on a press (the Control Panel's "Check for updates"), or once a night inside the dream run when the User turned
that on (CRISSA_UPDATES_NIGHTLY=1, or the panel's tick, saved in <home>/updates-check.json). Never at load, never by itself
otherwise. The result is one line on the panel and, only when something is newer, one item on the to-do list
('Update available: ...').

Pure stdlib; a test passes a fake fetch and no test opens a connection.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

FILE = "updates-check.json"
CHECK_ENV = "CRISSA_UPDATES_CHECK"          # default on: a press works; 0 = the check is off here
NIGHTLY_ENV = "CRISSA_UPDATES_NIGHTLY"      # default 0: only on a press; 1 = the dream run checks once a night
API = "https://api.github.com/repos/%s/releases/latest"
TODO_PREFIX = "Update available: "


def _home(home=None) -> Path:
    if home:
        return Path(home)
    try:
        import crissa_home  # noqa: PLC0415
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def _read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def enabled(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(CHECK_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def nightly(home=None, env=None) -> bool:
    """The environment's word when it is set, else the panel's saved tick, else off."""
    e = os.environ if env is None else env
    if NIGHTLY_ENV in e and str(e.get(NIGHTLY_ENV)).strip() != "":
        return str(e.get(NIGHTLY_ENV)).strip().lower() in ("1", "true", "yes", "on")
    return bool(_read(_home(home) / FILE).get("nightly"))


def set_nightly(on: bool, home=None) -> None:
    p = _home(home) / FILE
    d = _read(p)
    d["nightly"] = bool(on)
    _write(p, d)


def saved(home=None) -> dict:
    return _read(_home(home) / FILE)


def kit_repo(home=None, pack=None) -> str:
    """The public repository the knowledge lane reads (owner/name), '' when none is named."""
    pack = Path(pack) if pack else Path(__file__).resolve().parent.parent
    url = ""
    for p in (pack / "config" / "knowledge-release.json", _home(home) / "knowledge" / "sources.json"):
        d = _read(p)
        repos = d.get("repos") or (d.get("release") or {}).get("repos") or {}
        if isinstance(repos, dict) and repos.get("crissa"):
            url = str(repos["crissa"])
    m = re.match(r"^https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url.strip())
    return m.group(1) if m else ""


def _version_key(v) -> tuple:
    m = re.match(r"^\s*v?(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else (-1,)


def _kit(home, pack, fetch, env) -> dict:
    out = {"running": "", "latest": "", "newer": False, "local_offer": ""}
    try:
        import crissa_update  # noqa: PLC0415
        out["running"] = str(crissa_update.running(Path(pack) if pack else None, home).get("version") or "")
        offer = (crissa_update.view(home, env, Path(pack) if pack else None) or {}).get("offer") or {}
        out["local_offer"] = str(offer.get("version") or "")
    except Exception:  # noqa: BLE001
        pass
    repo = kit_repo(home, pack)
    if repo and fetch is not None:
        try:
            got = fetch(API % repo)
            out["latest"] = str((got or {}).get("tag_name") or "").strip() if isinstance(got, dict) else ""
        except Exception:  # noqa: BLE001
            out["latest"] = ""
    elif not repo:
        out["why"] = "no public release address is named on this install"
    for v in (out["latest"], out["local_offer"]):
        if v and _version_key(v) > _version_key(out["running"]) > (-1,):
            out["newer"] = True
    return out


def _lane_refresh(home, env, post) -> str:
    """Ask the knowledge lane (this machine's own port) to read its release docs and the manual again. '' = not asked."""
    url = str((env or os.environ).get("CRISSA_KNOWLEDGE_URL") or "").strip()
    if not url:
        try:
            import crissa_ports  # noqa: PLC0415
            url = crissa_ports.url("knowledge")
        except Exception:  # noqa: BLE001
            return ""
    try:
        return "asked" if (post or _post)(url.rstrip("/") + "/v1/refresh", {"source": "release,manual,kit,models"}) else ""
    except Exception:  # noqa: BLE001
        return ""


def _post(url: str, body: dict) -> bool:
    import urllib.request  # noqa: PLC0415
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3.0) as r:  # noqa: S310 - this machine's own port
        return 200 <= r.status < 300


def _todo(home: Path, text: str, now: float) -> bool:
    """One open item in memory/todo.jsonl (the file the to-do tool reads), once per distinct line."""
    f = home / "memory" / "todo.jsonl"
    items = []
    try:
        for ln in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and isinstance(r.get("id"), int):
                items.append(r)
    except OSError:
        pass
    if any(not r.get("done") and str(r.get("text") or "") == text for r in items):
        return False
    rec = {"id": max([r["id"] for r in items] or [0]) + 1, "text": text,
           "added": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)), "due": "", "done": ""}
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items + [rec]), encoding="utf-8")
    os.replace(tmp, f)
    return True


def check(home=None, pack=None, env=None, fetch=None, press=False, night=False, now=None, post=None, lane=True) -> dict:
    """-> {"ok", "line", "newer": [lines], "kit": {...}, "render": [rows that are behind], "docs": "...", "at"}.
    Needs press=True (a person's press) or night=True (the dream run, with the switch on); otherwise it does nothing."""
    e = os.environ if env is None else env
    h = _home(home)
    now = time.time() if now is None else float(now)
    if not (press or night):
        return {"ok": False, "error": "The check runs when it is pressed, or in the night when that is turned on."}
    if night and not press and not nightly(h, e):
        return {"ok": False, "error": "The nightly check is off."}
    if not enabled(e):
        return {"ok": False, "error": "The updates check is off here (%s)." % CHECK_ENV}
    import crissa_render_updates as ru  # noqa: PLC0415
    why = ru.refusal(h, e)
    if why:
        return {"ok": False, "error": why}
    if fetch is None:
        fetch = ru.http_fetch
    kit = _kit(h, pack, fetch, e)
    behind = []
    try:
        got = ru.rows(h, fetch, now, e, None, press=True) + ru.engine_rows(h, fetch, now, e, None, press=True)
        behind = [r for r in got if r.get("upgrade")]
        looked = sum(1 for r in got if r.get("latest"))
    except Exception:  # noqa: BLE001
        looked = 0
    newer = []
    if kit["newer"]:
        newer.append("Crissa %s (you run %s)" % (kit["latest"] if _version_key(kit["latest"]) >= _version_key(kit["local_offer"])
                                                  else kit["local_offer"], kit["running"] or "?"))
    for r in behind:
        newer.append("%s %s (you have %s)" % (r["title"], r["latest"], r.get("installed") or "none"))
    docs = ""
    if kit["newer"]:
        docs = "The docs come with the kit: the newer release carries newer docs."
    elif press and lane:
        docs = "The docs were asked to read again." if _lane_refresh(h, e, post) else ""
    if newer:
        line = "Update available: " + "; ".join(newer) + ". Nothing was installed."
    elif not kit["latest"] and not looked and not kit["local_offer"]:
        line = "The check got no answer (no connection, or the site said wait). Nothing was changed."
    else:
        line = "Everything checked is up to date."
    out = {"ok": bool(kit["latest"] or looked or kit["local_offer"]), "line": line, "newer": newer, "kit": kit,
           "render": [{"id": r["id"], "title": r["title"], "installed": r.get("installed", ""), "latest": r["latest"]}
                      for r in behind], "docs": docs, "at": now, "by": "press" if press else "night"}
    d = _read(h / FILE)
    d.update({k: out[k] for k in ("ok", "line", "newer", "kit", "render", "docs", "at", "by")})
    try:
        _write(h / FILE, d)
        if newer:
            _todo(h, TODO_PREFIX + "; ".join(newer), now)
    except OSError:
        pass
    return out


def view(home=None, env=None) -> dict:
    """What the panel draws: the saved line and time, the nightly tick, and why a press would be refused. Makes no call."""
    h = _home(home)
    d = saved(h)
    try:
        import crissa_render_updates as ru  # noqa: PLC0415
        refused = ru.refusal(h, env) if enabled(env) else "The updates check is off here (%s)." % CHECK_ENV
    except Exception:  # noqa: BLE001
        refused = ""
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(d["at"]))) if d.get("at") else ""
    return {"shown": enabled(env), "line": str(d.get("line") or "Not checked yet."), "checked": when,
            "nightly": nightly(h, env), "refused": refused}
