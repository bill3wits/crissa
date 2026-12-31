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
from ._shared import shared

_LOCK = threading.Lock()
HEADLINE_TAIL = "nothing leaves this machine but fetches of public documentation"


def failed_retry_s() -> float:
    """(12-03 review) a source whose last read FAILED is read again after this, not after its whole period (a daily release
    fetch that failed at boot waited a day; the monthly camera pages a month). CRISSA_KNOWLEDGE_RETRY_S, 0 = the old way."""
    try:
        return max(0.0, float(os.environ.get("CRISSA_KNOWLEDGE_RETRY_S", "900")))
    except ValueError:
        return 900.0


# b30 (2026-12-23): the sources that read the public internet on a timer; each runs by itself only while the User's
# permission is stored (lib/crissa_egress.read_permitted). A NAMED run (a press of Check for updates, Setup, --force) is
# one-off and reads once, permitted by the press.
REPEATING_READS = {"release": "release_news", "camera": "release_news"}


def _read_permitted(name: str, home: Path | None = None) -> bool:
    try:
        return bool(shared("crissa_egress").read_permitted(name, home))
    except Exception:  # noqa: BLE001
        return False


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
    if name in REPEATING_READS and not _read_permitted(REPEATING_READS[name], home):
        return False                      # b30: a daily / monthly outside read runs by itself only on the User's stored yes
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
                _prev = (st["sources"].get(name) or {})
                _before = (_prev.get("stats") or {}).get("seen")
                st["sources"][name] = {"at": now, "ok": ok, "why": why, "stats": stats, "note": note,
                                       "seconds": round(time.time() - t0, 1), "label": sources.LABELS.get(name, name)}
                if name == "release" and ctx.get("release_meta"):
                    rm = ctx["release_meta"]
                    st["sources"][name]["stale_skipped"] = any(v.get("stale_skipped") for v in rm.values())
                    st["sources"][name]["newer_tag"] = next((str(v.get("newer_tag") or "") for v in rm.values()
                                                             if v.get("newer_tag")), "")
                    st["sources"][name]["latest_tag"] = next((str(v.get("latest_tag") or "") for v in rm.values()
                                                              if v.get("latest_tag")), "")
                    st["sources"][name]["installed_version"] = version
                if name == "models":
                    changed = bool(stats.get("new") or stats.get("updated") or stats.get("pruned"))
                    st["sources"][name]["models_changed"] = changed
                if _before is not None:
                    st["sources"][name]["docs_before"] = _before             # build 25: the freshness row's 'held, now none'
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
    rel = srcs.get("release") or {}
    mod = srcs.get("models") or {}
    idx_by_src = (idx_status or {}).get("by_source") or {}
    stale_skipped = bool(rel.get("stale_skipped"))
    newer_tag = str(rel.get("newer_tag") or "")
    installed_ver = str(st.get("version") or rel.get("installed_version") or "")
    models_count = int(idx_by_src.get("models") if "models" in idx_by_src else ((mod.get("stats") or {}).get("seen") or 0))
    models_changed = bool(mod.get("models_changed"))
    return {"level": "warn" if (bad or hollow) else "ok", "headline": head, "at": st.get("updated"),
            "sources": {n: {"ok": bool(r.get("ok")) and not r.get("empty"), "note": r.get("empty") or r.get("note"),
                            "why": r.get("why"), "at": r.get("at"), "label": r.get("label")} for n, r in srcs.items()},
            "index": idx_status or {}, "krew_indexes": [l for l, _p, _v in krew], "version": st.get("version"),
            "installed_version": installed_ver, "stale_release": bool(stale_skipped or newer_tag),
            "stale_release_skipped": stale_skipped, "newer_tag": newer_tag,
            "models_changed": models_changed, "models_count": models_count, "busy": False,
            "model": emb, "freshness": freshness(st, home)}


def _age(at, now: float) -> str:
    if not at:
        return "never"
    d = max(0.0, now - float(at))
    return ("%d min" % (d // 60)) if d < 7200 else ("%d h" % (d // 3600)) if d < 172800 else ("%d days" % (d // 86400))


def freshness(st: dict, home: Path | None = None, now: float | None = None) -> list:
    """(build 25) one row per source and per knowledge pack: when it was last read, its documents, how many changed, its
    period and a verdict. warn when it held documents and now holds none, when it is older than twice its period, when
    it names a folder or page that does not exist (a source's own `empty` line, a pack's `missing`, an add-on folder
    that is gone), or when its last read failed. Only adds fields: the tile's level and headline are as before."""
    now = time.time() if now is None else now
    rows = []
    for n, r in sorted((st.get("sources") or {}).items()):
        stt = r.get("stats") or {}
        docs = int(stt.get("seen") or 0)
        every = sources.EVERY_S.get(n)
        why = []
        if not r.get("ok"):
            why.append("its last read failed: %s" % (r.get("why") or "no reason given"))
        if r.get("empty"):
            why.append(str(r["empty"]))
        if r.get("docs_before") and not docs and not (n == "release" and r.get("stale_skipped")):
            why.append("it held %d documents and now holds none" % int(r["docs_before"]))
        by_press = n in REPEATING_READS and not _read_permitted(REPEATING_READS[n], home)
        if every and r.get("at") and now - float(r["at"]) > 2 * every and not by_press:
            why.append("older than twice its period")
        if n == "krew":
            for m in sources.friends(home):
                for f in (m.get("folders") or {}).values():
                    if not Path(os.path.expanduser(str(f))).is_dir():
                        why.append("%s names a folder that does not exist (%s)" % (m.get("id"), f))
        note = ""
        if n == "release" and r.get("stale_skipped"):
            note = str(r.get("note") or "no matching release tag yet; older release docs skipped")
        elif by_press:
            note = "read when you press Check for updates"
        rows.append({"source": n, "label": r.get("label") or n, "last_read": r.get("at"), "age": _age(r.get("at"), now),
                     "documents": docs, "changed": int(stt.get("new") or 0) + int(stt.get("updated") or 0)
                     + int(stt.get("pruned") or 0), "every_s": every, "verdict": "warn" if why else "ok", "why": why,
                     **({"note": note} if note else {})})
    for m in sources.friends(home):
        if not m.get("pack"):
            continue
        every = float(m.get("every_s") or 0) or None
        docs = int(m.get("docs") or 0)
        why = ["it names %d thing%s that do%s not exist here: %s" % (
            len(m["missing"]), "" if len(m["missing"]) == 1 else "s", "es" if len(m["missing"]) == 1 else "",
            "; ".join(str(x) for x in m["missing"][:3]))] if m.get("missing") else []
        if m.get("docs_before") and not docs:
            why.append("it held %d documents and now holds none" % int(m["docs_before"]))
        if every and m.get("built_at") and now - float(m["built_at"]) > 2 * every:
            why.append("older than twice its period")
        rows.append({"source": "pack:%s" % m["pack"], "label": m.get("title") or m["pack"], "last_read": m.get("built_at"),
                     "age": _age(m.get("built_at"), now), "documents": docs, "changed": None, "every_s": every,
                     "verdict": "warn" if why else "ok", "why": why})
    return rows


def status(home: Path | None = None) -> dict:
    home = Path(home) if home else paths.home()
    d = _read(home / "knowledge" / "status.json")
    if d:
        d["freshness"] = freshness(state(home), home)   # build 25: ages are read now, not at the last refresh
        return d
    return {"level": "off", "headline": "not built yet · " + HEADLINE_TAIL, "sources": {}, "index": {}}
