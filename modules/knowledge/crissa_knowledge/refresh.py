"""When each source is read again, and the record of it: <state home>/knowledge/state.json (per source: when, ok, why,
the collect's numbers, a note) and status.json (what the Control Panel shows: a level, one headline, the sources).

Nothing leaves this machine from here but a source's own fetches of public documentation (sources.py), and the headline
says so.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import embed, index as ix, paths, sources

_LOCK = threading.Lock()
HEADLINE_TAIL = "nothing leaves this machine but fetches of public documentation"


def failed_retry_s() -> float:
    """(12-03 review) a source whose last read FAILED is read again after this, not after its whole period (a daily release
    fetch that failed at boot waited a day; the monthly camera pages a month). CRISSA_KNOWLEDGE_RETRY_S, 0 = the old way."""
    try:
        return max(0.0, float(os.environ.get("CRISSA_KNOWLEDGE_RETRY_S", "900")))
    except ValueError:
        return 900.0


def _read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)


def state(home: Path | None = None) -> dict:
    return _read((Path(home) / "knowledge" / "state.json") if home else paths.state_path())


def due(name: str, st: dict, now: float | None = None, home: Path | None = None, version: str | None = None) -> bool:
    """A source is due when it never ran, its period has passed, or (kit) the install's version changed."""
    now = time.time() if now is None else now
    rec = (st.get("sources") or {}).get(name) or {}
    every = sources.every_s(name, home)
    if every is None:
        return name == "files" and bool(rec) and not rec.get("ok") is True and False   # files: only once approved
    at = float(rec.get("at") or 0.0)
    if not at:
        return True
    if name == "kit" and version is not None and str(st.get("version") or "") != str(version):
        return True
    retry = failed_retry_s()
    if rec.get("ok") is False and retry > 0:
        every = min(every, retry)
    return (now - at) >= every


def run(names=None, *, force: bool = False, home: Path | None = None, pack: Path | None = None, log=print,
        embedder="auto", cfg: dict | None = None, now: float | None = None) -> dict:
    """Collect and index the named sources (default: those due). Returns the state written."""
    home = Path(home) if home else paths.home()
    pack = Path(pack) if pack else paths.PACK
    now = time.time() if now is None else now
    with _LOCK:
        st = state(home)
        st.setdefault("sources", {})
        version = sources.installed_version(pack)
        want = list(names or [n for n in sources.NAMES if force or due(n, st, now, home, version)])
        if not want:
            return st
        emb = embed.make(log=log) if embedder == "auto" else embedder
        idx = ix.Index((home / "knowledge" / "index.db"), emb)
        try:
            ctx = {"home": home, "pack": pack, "cfg": cfg if cfg is not None else sources.config(home),
                   "cache": home / "knowledge" / "cache", "force": force, "notes": {}}
            for name in want:
                if name not in sources.COLLECT:
                    continue
                t0 = time.time()
                stats: dict = {}
                ok, why = True, ""
                try:
                    idx.upsert(name, sources.COLLECT[name](ctx, stats), full=force, stats=stats)
                except Exception as e:  # noqa: BLE001  one source's failure never stops the others
                    ok, why = False, "%s: %s" % (type(e).__name__, str(e)[:200])
                    if log:
                        log("knowledge: %s failed: %s" % (name, why))
                note = ctx["notes"].get(name) or ""
                extra = {k: v for k, v in ctx["notes"].items() if k not in sources.NAMES and k != "camera_pages"}
                if name == "release" and extra:
                    note = "; ".join("%s: %s" % kv for kv in extra.items())
                if name == "camera" and ctx["notes"].get("camera_pages"):
                    note += " (" + "; ".join(ctx["notes"]["camera_pages"][:3]) + ")"
                st["sources"][name] = {"at": now, "ok": ok, "why": why, "stats": stats, "note": note,
                                       "seconds": round(time.time() - t0, 1), "label": sources.LABELS.get(name, name)}
                if (ctx.get("empty") or {}).get(name):
                    st["sources"][name]["empty"] = ctx["empty"][name]        # 12-03: read nothing where it should
                if log:
                    log("knowledge: %s: %s%s (%.1fs)" % (name, json.dumps(stats, sort_keys=True), (" - " + note) if note else "",
                                                        time.time() - t0))
            st["version"] = version
            st["model"] = emb.name if emb is not None else "none (BM25 only)"
            st["updated"] = now
            _write(home / "knowledge" / "state.json", st)
            _write(home / "knowledge" / "status.json", status_view(st, idx.status(), home))
        finally:
            idx.close()
        return st


def status_view(st: dict, idx_status: dict | None = None, home: Path | None = None) -> dict:
    """The Control Panel's tile: level, headline, and the sources' lines (lib/crissa_panel_addons status tile shape)."""
    srcs = st.get("sources") or {}
    bad = [n for n, r in srcs.items() if not r.get("ok")]
    hollow = [n for n, r in srcs.items() if r.get("ok") and r.get("empty")]
    docs = int((idx_status or {}).get("docs") or 0)
    nsrc = sum(1 for n, r in srcs.items() if r.get("ok") and int((r.get("stats") or {}).get("seen") or 0))
    emb = str(st.get("model") or "")
    head = "%d document%s in %d source%s · %s · %s" % (docs, "" if docs == 1 else "s", nsrc, "" if nsrc == 1 else "s",
                                                      "vectors on" if emb and not emb.startswith("none") else "keywords only",
                                                      HEADLINE_TAIL)
    if hollow:
        head = "%s read nothing · " % ", ".join(str(srcs[n].get("label") or n) for n in hollow) + head
    if bad:
        head = "%s not refreshed · " % ", ".join(bad) + head
    krew = sources.krew_indexes(home)
    return {"level": "warn" if (bad or hollow) else "ok", "headline": head, "at": st.get("updated"),
            "sources": {n: {"ok": bool(r.get("ok")) and not r.get("empty"), "note": r.get("empty") or r.get("note"),
                            "why": r.get("why"), "at": r.get("at"), "label": r.get("label")} for n, r in srcs.items()},
            "index": idx_status or {}, "krew_indexes": [l for l, _p, _v in krew], "version": st.get("version"),
            "model": emb}


def status(home: Path | None = None) -> dict:
    home = Path(home) if home else paths.home()
    d = _read(home / "knowledge" / "status.json")
    if d:
        return d
    return {"level": "off", "headline": "not built yet · " + HEADLINE_TAIL, "sources": {}, "index": {}}
