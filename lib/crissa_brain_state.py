"""Which brain the Krew pack is really using: three short looks, never a constant (build 28, R4).

  (a) does Crew answer     GET <crew base url>/models   (the url the pack's own profile names, else the Krew model box's port)
  (b) does Ops answer      GET <ops base url>/models    (the kit's local brain url, lib/crissa_agent.py KINDS["local"])
  (c) do the pack's installed profiles carry the fallback chain (every profile that does work, not the front door)

state(...) -> {"state", "line", "primary", "backup", "using", "crew", "ops", "chain"}. The words:

  crew_chain     Primary Crew, backup Ops.
  ops_chain      Using Ops. Crew is not loaded.
  crew_only      Using Crew only: this pack was installed before backup existed. Run its install again to add Ops as backup.
  none_nochain   No brain answers for this pack. Run its install again, or load Crew on the Core tab.
  none           No brain answers.

The looks are loopback GETs with a short timeout, cached a few seconds, run side by side; an injected prober replaces them in
tests. Nothing here starts, stops or restarts a thing, and nothing here raises. The pack's installed configs are READ through
pack_root(): the folder the pack's installer wrote into the knowledge manifest (`pack_home`), or CRISSA_PACK_HOME.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

TTL = 5.0                       # seconds a look is kept
PROBE_TIMEOUT = 0.6             # seconds one look may take
FRONT_DOOR = ("crissa",)        # the profile on Ops by design: it carries no chain
WORDS = {
    "crew_chain": "Primary Crew, backup Ops.",
    "ops_chain": "Using Ops. Crew is not loaded.",
    "crew_only": ("Using Crew only: this pack was installed before backup existed. Run its install again to add Ops as "
                  "backup."),
    "none_nochain": "No brain answers for this pack. Run its install again, or load Crew on the Core tab.",
    "none": "No brain answers.",
}
_CACHE: dict = {}
_LOCK = threading.Lock()


def probe(url: str, timeout: float = PROBE_TIMEOUT) -> bool:
    """True when `url`/models answers 200 within `timeout`. Loopback only; never raises."""
    try:
        base = str(url or "").rstrip("/")
        if not re.match(r"^http://(127\.0\.0\.1|localhost|\[::1\])[:/]", base + "/"):
            return False
        with urllib.request.urlopen(base + "/models", timeout=timeout) as r:  # noqa: S310  loopback checked above
            return 200 <= int(r.status) < 300
    except Exception:  # noqa: BLE001
        return False


def pack_root(home=None, env=None):
    """The folder holding the pack's installed profile configs, or None. CRISSA_PACK_HOME wins; else the `pack_home`
    an add-on pack's installer wrote into a manifest of <state home>/knowledge.d/ (the first one that names it)."""
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_PACK_HOME") or "").strip()
    if raw:
        return Path(raw).expanduser()
    try:
        if home is None:
            import crissa_home  # noqa: PLC0415
            home = crissa_home.HOME
        for f in sorted((Path(home) / "knowledge.d").glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            raw = str(d.get("pack_home") or "").strip() if isinstance(d, dict) else ""
            if raw:
                return Path(raw).expanduser()
    except Exception:  # noqa: BLE001
        pass
    return None


def _configs(root) -> list:
    """The configs of the profiles that do work: the root config and every profile's but the front door's."""
    out = []
    try:
        r = Path(root)
        if (r / "config.yaml").is_file():
            out.append(r / "config.yaml")
        prof = r / "profiles"
        if prof.is_dir():
            for d in sorted(prof.iterdir()):
                if d.name not in FRONT_DOOR and (d / "config.yaml").is_file():
                    out.append(d / "config.yaml")
    except OSError:
        return []
    return out


def _has_chain(text: str) -> bool:
    m = re.search(r"^fallback_model\s*:[^\n]*\n((?:[ \t]+.*\n|[ \t]*\n)*)", text + "\n", re.M)
    return bool(m and re.search(r"base_url\s*:\s*\S+", m.group(1)))


def chain_present(root) -> bool:
    """True when the pack is found and EVERY profile that does work carries a fallback chain."""
    try:
        cfgs = _configs(root) if root else []
        return bool(cfgs) and all(_has_chain(c.read_text(encoding="utf-8")) for c in cfgs)
    except Exception:  # noqa: BLE001
        return False


def uses_address(root, address: str) -> bool:
    """True when any profile that does work names `address` (host:port) as an endpoint. Reads files only."""
    try:
        return any(address in c.read_text(encoding="utf-8") for c in (_configs(root) if root else []))
    except Exception:  # noqa: BLE001
        return False


def crew_url_of(root, port_n: int) -> str:
    """The primary the pack's own profile names (its model.base_url), else the Krew model box's port on loopback."""
    try:
        for c in _configs(root) if root else []:
            m = re.search(r"^model:[^\n]*\n(?:[ \t]+.*\n)*?[ \t]+base_url:\s*(\S+)", c.read_text(encoding="utf-8"), re.M)
            if m:
                return m.group(1)
    except Exception:  # noqa: BLE001
        pass
    return "http://127.0.0.1:%d/v1" % int(port_n)


def ops_url() -> str:
    try:
        import crissa_agent  # noqa: PLC0415
        return str(crissa_agent.KINDS["local"]["url"])
    except Exception:  # noqa: BLE001
        return ""


def _look(urls, prober, cache, now) -> dict:
    """{url: bool}, each from the cache when it is under TTL old, else asked side by side."""
    t = now()
    out, ask = {}, []
    with _LOCK:
        for u in urls:
            hit = cache.get(u)
            if hit and t - hit[0] < TTL:
                out[u] = hit[1]
            else:
                ask.append(u)
    got: dict = {}

    def one(u):
        try:
            got[u] = bool(prober(u, timeout=PROBE_TIMEOUT))
        except Exception:  # noqa: BLE001
            got[u] = False

    threads = [threading.Thread(target=one, args=(u,), daemon=True) for u in ask]
    for th in threads:
        th.start()
    for th in threads:
        th.join(PROBE_TIMEOUT + 0.5)
    with _LOCK:
        for u in ask:
            out[u] = got.get(u, False)
            cache[u] = (t, out[u])
    return out


def _result(key: str, crew: bool, ops: bool, chain: bool) -> dict:
    primary, backup, using = {
        "crew_chain": ("crew", "ops", "crew"), "ops_chain": ("ops", "", "ops"), "crew_only": ("crew", "", "crew"),
        "none_nochain": ("", "", ""), "none": ("", "", "")}[key]
    return {"state": key, "line": WORDS[key], "primary": primary, "backup": backup, "using": using,
            "crew": crew, "ops": ops, "chain": chain}


def state(*, pack_root=None, prober=None, cache=None, now=None, crew_url: str = "", ops_url: str = "",
          krew_port: int = 0) -> dict:
    """The computed state (see the module words). Never raises: a look that fails is 'does not answer'."""
    try:
        prober = probe if prober is None else prober
        cache = _CACHE if cache is None else cache
        now = time.monotonic if now is None else now
        if not krew_port:                                # (b30 D1) Krew's port from the one door
            import crissa_krew_door
            krew_port = crissa_krew_door.PORT
        crew_u = crew_url or crew_url_of(pack_root, krew_port)
        ops_u = ops_url or globals()["ops_url"]()
        seen = _look([u for u in (crew_u, ops_u) if u], prober, cache, now)
        crew, ops = bool(seen.get(crew_u)), bool(ops_u and seen.get(ops_u))
        chain = chain_present(pack_root)
        if not crew and not ops:
            key = "none"
        elif chain:
            key = "crew_chain" if crew else "ops_chain"
        else:
            key = "crew_only" if crew else "none_nochain"
        return _result(key, crew, ops, chain)
    except Exception:  # noqa: BLE001
        return _result("none", False, False, False)
