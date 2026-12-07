"""THE STACK: what comes back, in what order, and proof it did (G7, the User 2026-11-07: "one press after All OS Off restores Wall + krew + brain").

All OS Off / On (lib/crissa_os_power.py) restores the units the snapshot names, in one pass, and checks each is `active`. That ends too early:
the 27B brain is `active` minutes before it answers, and the agents' gateway is useless until it does. A STACK is an ordered list of
members the launcher walks AFTER the snapshot restore:

    {"id": "brain", "label": "the brain", "units": ["engine-crew.service"], "health": "http://127.0.0.1:8005/v1/models",
     "expect": "crew", "after": [], "order": 10, "wait_s": 600, "optional": false}

  * `health`   a URL that must answer 2xx (and, with `expect`, whose body must contain it: the brain's /v1/models must LIST the model).
               No health = the units' own ActiveState decides.
  * `after`    member ids that must be up first; a failed non-optional member stops the walk, the rest are named "not tried".
  * `order`    ties between members with no `after` between them (lower first; default 50).
Shipped members come from an add-on's own panel manifest (`"stack": [...]` beside its `tiles`, lib/crissa_panel_addons); the kit adds the
Wall itself. HIS names are LOCAL: `<state home>/stack.local.json` {"members": {"<id>": {field: value}}, "add": [{member}], "drop": ["<id>"]}
overlays the shipped ones by id (his brain unit is crew.service, his gateway krew-gateway.service) and is never part of a cut.

    crissa-os-power stack status     read-only: the walk order and each member's health, answered live
    crissa-os-power stack up         start what is down, in order, wait for each, name what did not come back
    (On runs `up` after the snapshot restore.)

Kill CRISSA_STACK=0 (CRISSA_STACK=0 in the kit): On is exactly the snapshot restore. Nothing here ever STOPS a unit.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional

SCHEMA = "crissa-stack/1"
SWITCH = "CRISSA_STACK"
DEFAULT_WAIT_S = 120.0
FIELDS = ("id", "label", "units", "health", "expect", "after", "order", "wait_s", "optional", "role")
ADDON_BRAINS_SWITCH = "CRISSA_STACK_ADDON_BRAINS"       # 1 = an add-on's own brain is walked like any member (the old behaviour)
Runner = Callable[[list, float], "tuple[int, str, str]"]


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "1")).strip().lower() not in ("0", "off", "false", "no")


def addon_brains_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ADDON_BRAINS_SWITCH, "0")).strip().lower() in ("1", "on", "true", "yes")


def is_brain(m: dict) -> bool:
    """Does the MANIFEST say this member is a brain / model engine? Keyed only on what the member itself declares, with no add-on's name:
    its `role` is "brain"; or its id is `brain` / `brain-<x>` (the stack's own word for it, see the module doc); or its health URL is a
    model server's list (`.../v1/models`) with an `expect` model name (the brain shape the module doc describes). Unit names are not read."""
    role = str(m.get("role") or "").strip().lower()
    mid = str(m.get("id") or "").strip().lower()
    if role == "brain" or mid == "brain" or mid.startswith("brain-"):
        return True
    h = str(m.get("health") or "").split("?")[0].rstrip("/")
    return h.endswith("/v1/models") and bool(str(m.get("expect") or "").strip())


def local_path(env=None) -> Path:
    e = os.environ if env is None else env
    got = str(e.get("CRISSA_STACK_LOCAL") or "").strip()
    if got:
        return Path(got).expanduser()
    try:
        import crissa_home
        return Path(crissa_home.HOME) / "stack.local.json"
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa" / "stack.local.json"


def _clean(m: dict, where: str, errors: list) -> Optional[dict]:
    if not isinstance(m, dict) or not str(m.get("id") or "").strip():
        errors.append(f"{where}: a member needs an id")
        return None
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,40}", str(m["id"]).strip()):
        errors.append(f"{where}: bad member id {m['id']!r} (lower-case letters, digits, _ . -)")
        return None
    out = {"id": str(m["id"]).strip(), "label": str(m.get("label") or m["id"]), "units": [], "health": str(m.get("health") or ""),
           "expect": str(m.get("expect") or ""), "after": [], "order": 50, "wait_s": DEFAULT_WAIT_S, "optional": bool(m.get("optional")),
           "role": str(m.get("role") or "").strip().lower()}
    for k in ("units", "after"):
        v = m.get(k) or []
        if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
            errors.append(f"{where}: {out['id']}.{k} must be a list of names")
            return None
        out[k] = [x.strip() for x in v]
    try:
        out["order"] = float(m.get("order", 50))
        out["wait_s"] = float(m.get("wait_s", DEFAULT_WAIT_S))
    except (TypeError, ValueError):
        errors.append(f"{where}: {out['id']}.order and wait_s must be numbers")
        return None
    return out


def shipped(cfg: Optional[dict] = None, extra: Optional[list] = None, env=None) -> "tuple[list, list]":
    """(members, errors) from every add-on manifest's `stack` array (first member of an id wins) plus the kit's own.
    The Wall never starts an add-on's OWN brain beside hers (the owner's rule): an add-on member that is_brain() is left out of the walk
    (and of any required health), with one plain note, unless CRISSA_STACK_ADDON_BRAINS=1. Members the kit adds and his stack.local.json
    are not guarded."""
    errors: list = []
    members: dict = {}
    dropped: dict = {}
    for m in extra or []:
        c = _clean(m, "the kit", errors)
        if c:
            members.setdefault(c["id"], c)
    try:
        import crissa_panel_addons as A
        for d in A.settings(cfg)["paths"]:
            p = Path(d).expanduser()
            for f in sorted(p.glob("*.json")) if p.is_dir() else []:
                try:
                    man = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(man, dict) or man.get("schema") != A.SCHEMA:
                    continue
                for m in man.get("stack") or []:
                    c = _clean(m, str(f), errors)
                    if c and is_brain(c) and not addon_brains_on(env):
                        dropped.setdefault(c["id"], man.get("title") or man.get("id") or f.stem)
                        continue
                    if c:
                        members.setdefault(c["id"], c)
    except Exception as e:  # noqa: BLE001 - no add-on reader: the kit's own members alone
        errors.append(f"add-on manifests unreadable: {type(e).__name__}")
    if dropped:
        for m in members.values():            # nothing may wait for a member that is not walked (walk_order errors on an unknown `after`)
            m["after"] = [a for a in m["after"] if a not in dropped]
        errors.append("not started by the Wall: an add-on's own brain (" + ", ".join(f"{i} of {t}" for i, t in sorted(dropped.items()))
                      + "); set " + ADDON_BRAINS_SWITCH + "=1 to walk it")
    return list(members.values()), errors


def with_local(members: list, env=None) -> "tuple[list, list]":
    """The shipped members overlaid by his stack.local.json: (members, errors). An unreadable file is reported and ignored (this is
    a start-up list, not a guard: nothing is stopped by a bad file)."""
    p = local_path(env)
    errors: list = []
    if not p.exists():
        return members, errors
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as e:
        return members, [f"{p} is not usable ({e}); the shipped stack is used"]
    by = {m["id"]: dict(m) for m in members}
    for mid in d.get("drop") or []:
        by.pop(str(mid), None)
    for mid, over in (d.get("members") or {}).items():
        if mid in by and isinstance(over, dict):
            merged = dict(by[mid], **{k: v for k, v in over.items() if k in FIELDS and k != "id"})
            c = _clean(merged, str(p), errors)
            if c:
                by[mid] = c
        else:
            errors.append(f"{p}: no shipped member {mid!r} to overlay (use \"add\" for a new one)")
    for m in d.get("add") or []:
        c = _clean(m, str(p), errors)
        if c:
            by[c["id"]] = c
    return list(by.values()), errors


def walk_order(members: list) -> "tuple[list, str]":
    """(members in walk order, error): `after` first, ties by `order` then id. An unknown `after` id or a cycle is an error naming it."""
    by = {m["id"]: m for m in members}
    for m in members:
        for a in m["after"]:
            if a not in by:
                return [], f"{m['id']} waits for {a!r}, which is not in the stack"
    done: list = []
    left = sorted(members, key=lambda m: (m["order"], m["id"]))
    while left:
        ready = [m for m in left if all(a in {d["id"] for d in done} for a in m["after"])]
        if not ready:
            return [], "a cycle in `after`: " + ", ".join(m["id"] for m in left)
        done.append(ready[0])
        left.remove(ready[0])
    return done, ""


def http_health(url: str, expect: str = "", timeout: float = 3.0) -> "tuple[bool, str]":
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read(1 << 20).decode("utf-8", "replace")
            ok = 200 <= r.status < 300
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}"
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as e:
        return False, str(getattr(e, "reason", e))[:80]
    if not ok:
        return False, "not 2xx"
    if expect and expect not in body:
        return False, f"answers, but does not list {expect!r}"
    return True, "answers" + (f" and lists {expect!r}" if expect else "")


def _unit_active(unit: str, run: Runner) -> bool:
    rc, out, _ = run(["systemctl", "--user", "is-active", unit], 10.0)
    return out.strip() == "active"


def member_state(m: dict, run: Runner, health: Optional[Callable] = None) -> "tuple[bool, str]":
    health = health or http_health
    if m["health"]:
        return health(m["health"], m["expect"])
    if not m["units"]:
        return True, "nothing to check"
    off = [u for u in m["units"] if not _unit_active(u, run)]
    return (not off), ("units active" if not off else "not active: " + ", ".join(off))


def status(members: list, run: Runner, health: Optional[Callable] = None) -> dict:
    ordered, err = walk_order(members)
    rows = []
    for m in ordered:
        ok, why = member_state(m, run, health)
        rows.append({"id": m["id"], "label": m["label"], "units": m["units"], "health": m["health"], "after": m["after"],
                     "up": ok, "why": why})
    return {"ok": not err, "error": err, "walk": [r["id"] for r in rows], "members": rows}


def up(members: list, run: Runner, *, health: Optional[Callable] = None, sleep=time.sleep, clock=time.monotonic) -> dict:
    """Walk the members in order; start the units of one that is down, wait for its health to `wait_s`. A failed NON-optional member
    stops the walk (the rest are `not tried`); an optional one is named and the walk goes on. Never stops a unit."""
    ordered, err = walk_order(members)
    if err:
        return {"ok": False, "error": err, "results": [], "headline": f"stack: {err}"}
    results, failed, up_ids = [], None, set()
    for m in ordered:
        blocked = [a for a in m["after"] if a not in up_ids]
        if failed and not m["optional"] or blocked:
            results.append({"id": m["id"], "status": "not tried", "why": ("waits for " + ", ".join(blocked)) if blocked else f"{failed} did not come up"})
            continue
        t0 = clock()
        ok, why = member_state(m, run, health)
        if ok:
            results.append({"id": m["id"], "status": "already", "why": why, "ms": 0})
            up_ids.add(m["id"])
            continue
        errs = []
        for u in m["units"]:
            rc, _out, err_t = run(["systemctl", "--user", "start", u], 120.0)
            if rc != 0:
                errs.append(f"{u}: {err_t.strip()[:100] or 'start failed'}")
        while not ok and clock() - t0 < m["wait_s"]:
            sleep(2.0)
            ok, why = member_state(m, run, health)
        ms = int((clock() - t0) * 1000)
        if ok:
            results.append({"id": m["id"], "status": "up", "why": why, "ms": ms})
            up_ids.add(m["id"])
        else:
            results.append({"id": m["id"], "status": "failed", "why": why + (" | " + "; ".join(errs) if errs else ""), "ms": ms})
            if not m["optional"]:
                failed = m["id"]
    bad = [r["id"] for r in results if r["status"] in ("failed", "not tried")]
    optional = {m["id"] for m in ordered if m["optional"]}
    head = ("stack: " + ", ".join(f"{r['id']} {r['status']}" for r in results)) if results else "stack: no members"
    return {"ok": all(r["status"] in ("up", "already") or r["id"] in optional for r in results),
            "error": "", "results": results, "headline": head + (f"; did NOT come back: {', '.join(bad)}" if bad else "")}


def kit_members() -> list:
    """The members the kit itself brings: the Wall (the player answers). Walked last (order 90), no units: the launcher is what starts it."""
    try:
        import crissa_ports
        url = "http://127.0.0.1:%d/v1/state" % crissa_ports.port("player")
    except Exception:  # noqa: BLE001
        url = ""
    return [{"id": "wall", "label": "the Wall", "units": [], "health": url, "order": 90}] if url else []


def configured(cfg: Optional[dict] = None, extra: Optional[list] = None, env=None) -> "tuple[list, list]":
    members, errors = shipped(cfg, extra, env)
    members, e2 = with_local(members, env)
    return members, errors + e2
