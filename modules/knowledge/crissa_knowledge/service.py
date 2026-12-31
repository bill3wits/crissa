"""The knowledge lane: a loopback HTTP service the ear's recall tool, the Control Panel and Setup read.

  GET  /health                       {"ok": true, "lane": "knowledge", "built": bool}
  GET  /v1/status                    the Control Panel's view (refresh.status): level, headline, sources, index
  GET  /v1/sources                   every source: label, period, last run, note
  GET  /v1/query?q=...&n=5[&source=] ranked passages (index.Index.query), krew's index read beside ours; a pack's reference
                                     library is its own tier (source=reference asks it alone; CRISSA_KNOWLEDGE_REFERENCE_TIER=0 = off)
  GET  /v1/read?ref=...[&part=N]     one passage whole, or a document's outline
  GET  /v1/scan                      the files approval (scan.approval)
  POST /v1/scan                      {"approved": bool, "folders": [...], "every_days": N}: Setup's Your files
  POST /v1/refresh                   {"source": "<name>|all", "force": bool}: read a source again now

Every route is this machine's (lib/crissa_guard: Host, Origin, Sec-Fetch-Site). A refresh runs on one worker thread;
the tick thread runs what is due every TICK_S. The embedder loads once and is shared (an onnxruntime session is safe to
run from several threads); each query opens its own SQLite connection.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import embed, index as ix, packs, paths, refresh, scan, sources
from ._shared import shared

TICK_S = 60.0
MAX_BODY = 64 * 1024
# (12-03 review) the model is loaded once by one thread; a recall while it loads waits up to QUERY_WAIT_S for it, then
# answers on keywords; a load that found no model (not fetched yet) is tried again after EMB_RETRY_S, not never
QUERY_WAIT_S = 15.0
EMB_RETRY_S = 600.0


class Service:
    def __init__(self, home: Path | None = None, pack: Path | None = None, log=print):
        self.home = Path(home) if home else paths.home()
        self.pack = Path(pack) if pack else paths.PACK
        self.log = log
        self.emb = None
        self.emb_tried = False
        self._emb_at = 0.0
        self._emb_lock = threading.Lock()
        self.lock_repo = ""
        try:
            self.lock_repo = str(embed.lock().get("repo") or "")
        except (OSError, ValueError):
            pass
        self.work = threading.Lock()
        self.stop = threading.Event()

    def embedder(self, wait: float | None = None):
        """The model, loading it on first use. wait None = until it is loaded; a number = at most that long (then None: keywords)."""
        if self.emb is not None:
            return self.emb
        if not self._emb_lock.acquire(timeout=-1 if wait is None else max(0.0, float(wait))):
            return None
        try:
            if self.emb is None and (not self.emb_tried or (self._emb_at and time.time() - self._emb_at >= EMB_RETRY_S)):
                self.emb_tried = True
                self._emb_at = time.time()
                self.emb = embed.make(log=self.log)
            return self.emb
        finally:
            self._emb_lock.release()

    def extra(self) -> list:
        return sources.krew_indexes(self.home, lock_repo=self.lock_repo)

    def query(self, q: str, n: int = 5, source: str | None = None) -> list[dict]:
        idx = ix.Index(self.home / "knowledge" / "index.db", self.embedder(wait=QUERY_WAIT_S))
        try:
            return idx.query(q, n, source=source or None, extra=self.extra(), reference=sources.reference_marks(self.home))
        finally:
            idx.close()

    def read(self, ref: str, part: int | None) -> dict:
        idx = ix.Index(self.home / "knowledge" / "index.db", None)
        try:
            got = idx.read(ref, part)
        finally:
            idx.close()
        if got.get("ok"):
            return got
        for label, p, _ok in self.extra():                 # a ref a krew lookup returned
            other = ix.Index(Path(p), None)
            try:
                g2 = other.read(ref, part)
            finally:
                other.close()
            if g2.get("ok"):
                g2["source"] = "%s:%s" % (label, g2.get("source"))
                return g2
        return got

    def refresh(self, names=None, force: bool = False, _lock_held: bool = False) -> dict:
        if not _lock_held and not self.work.acquire(blocking=False):
            return {"ok": False, "busy": True, "error": "a refresh is running"}
        try:
            st = refresh.run(names, force=force, home=self.home, pack=self.pack, log=self.log, embedder=self.embedder())
            return {"ok": True, "sources": {n: {k: v for k, v in r.items() if k != "stats"} for n, r in
                                            (st.get("sources") or {}).items()}}
        finally:
            self.work.release()

    def tick(self) -> None:
        """The refresh thread: what is due, every TICK_S; at start the quick sources first so the lane answers soon."""
        if packs.on():                             # build 25 (CRISSA_KNOWLEDGE_PACKS=1, dark): this computer's sheet at start
            packs.build_due(self.home, at_start=True, log=self.log)
        try:
            self.refresh(["kit", "memory", "krew", "models"])
        except Exception as e:  # noqa: BLE001
            self.log("knowledge: first refresh: %s: %s" % (type(e).__name__, e))
        while not self.stop.wait(1.0):
            try:
                self.headline_tick()
                if packs.on():
                    packs.build_due(self.home, log=self.log)
                self.refresh(None)
            except Exception as e:  # noqa: BLE001
                self.log("knowledge: refresh: %s: %s" % (type(e).__name__, e))
            if self.stop.wait(TICK_S):
                break

    def headline_tick(self) -> None:
        """The news line on the Wall (b30 12-23): the lane's own minute tick drives it (no new service, no cron, no timer).
        It reads a news site only while the Headline key is on, about once an hour; off, it takes its line down."""
        try:
            shared("crissa_headline").tick(self.home, self.pack)
        except Exception as e:  # noqa: BLE001
            self.log("knowledge: headline: %s: %s" % (type(e).__name__, e))

    def sources_view(self) -> dict:
        st = refresh.state(self.home)
        out = {}
        for n in sources.NAMES:
            r = (st.get("sources") or {}).get(n) or {}
            ev = sources.every_s(n, self.home)
            out[n] = {"label": sources.LABELS[n], "every_s": ev, "at": r.get("at"), "ok": r.get("ok"), "note": r.get("note"),
                      "why": r.get("why"), "stats": r.get("stats") or {}}
        out["krew"]["indexes"] = [l for l, _p, _v in self.extra()]
        return {"sources": out, "version": st.get("version"), "model": st.get("model"),
                "files_approval": scan.approval(self.home)}


def make_handler(svc: Service, guard_default: str = "1"):
    G = shared("crissa_guard")

    class H(BaseHTTPRequestHandler):
        server_version = "crissa-knowledge/1"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, code: int, obj) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            ao = G.allow_origin(self.headers)
            if ao:
                self.send_header("Access-Control-Allow-Origin", ao)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not G.check(self, default=guard_default):
                return
            u = urllib.parse.urlsplit(self.path)
            qs = urllib.parse.parse_qs(u.query)
            one = lambda k, d="": (qs.get(k) or [d])[0]  # noqa: E731
            try:
                if u.path == "/health":
                    built = (svc.home / "knowledge" / "index.db").is_file()
                    return self._send(200, {"ok": True, "lane": "knowledge", "built": built})
                if u.path == "/v1/status":
                    st_v = refresh.status(svc.home)
                    st_v["busy"] = svc.work.locked()
                    return self._send(200, st_v)
                if u.path == "/v1/sources":
                    return self._send(200, svc.sources_view())
                if u.path == "/v1/scan":
                    return self._send(200, {"ok": True, "scan": scan.approval(svc.home),
                                            "defaults": {"folders": scan.default_folders(), "every_days": scan.DEFAULT_EVERY_DAYS}})
                if u.path == "/v1/query":
                    q = one("q").strip()
                    if not q:
                        return self._send(400, {"ok": False, "error": "q= is empty"})
                    n = max(1, min(int(one("n", "5") or 5), 40))
                    return self._send(200, {"ok": True, "q": q, "hits": svc.query(q, n, one("source") or None)})
                if u.path == "/v1/read":
                    ref = one("ref").strip()
                    part = one("part")
                    if not ref:
                        return self._send(400, {"ok": False, "error": "ref= is empty"})
                    return self._send(200, svc.read(ref, int(part) if part.strip() else None))
            except ValueError as e:
                return self._send(400, {"ok": False, "error": str(e)[:200]})
            except Exception as e:  # noqa: BLE001
                return self._send(500, {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:200])})
            return self._send(404, {"ok": False, "error": "no such route"})

        def do_POST(self):
            if not G.check(self, default=guard_default):
                return
            n = G.body_length(self.headers, MAX_BODY)
            if n is None:
                return self._send(413, {"ok": False, "error": "body too large or no length"})
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
            except ValueError:
                return self._send(400, {"ok": False, "error": "not JSON"})
            if not isinstance(body, dict):
                body = {}
            u = urllib.parse.urlsplit(self.path)
            if u.path == "/v1/refresh":
                src = str(body.get("source") or "all")
                names = None if src == "all" else [s for s in src.split(",") if s in sources.NAMES]
                if names == []:
                    return self._send(400, {"ok": False, "error": "no such source; one of %s" % ", ".join(sources.NAMES)})
                if not svc.work.acquire(blocking=False):
                    return self._send(409, {"ok": False, "busy": True, "error": "a refresh is running"})

                def go():
                    svc.refresh(names, force=bool(body.get("force")), _lock_held=True)
                try:
                    threading.Thread(target=go, name="knowledge-refresh", daemon=True).start()
                except Exception:
                    svc.work.release()
                    raise
                return self._send(202, {"ok": True, "started": src})
            if u.path == "/v1/scan":
                rec = scan.approve(body.get("folders") or [], body.get("every_days"),
                                   approved=bool(body.get("approved", True)), home=svc.home)
                if rec.get("why"):
                    return self._send(400, {"ok": False, "error": rec["why"], "scan": rec})
                if rec.get("approved"):
                    threading.Thread(target=lambda: svc.refresh(["files"], force=True), name="knowledge-scan",
                                     daemon=True).start()
                else:
                    try:
                        idx = ix.Index(svc.home / "knowledge" / "index.db", None)
                        idx.drop_source("files")
                        idx.close()
                    except Exception:  # noqa: BLE001
                        pass
                return self._send(200, {"ok": True, "scan": rec})
            return self._send(404, {"ok": False, "error": "no such route"})

    return H


def serve(port: int, home: Path | None = None, pack: Path | None = None, log=print, tick: bool = True,
          server_cls=ThreadingHTTPServer) -> ThreadingHTTPServer:
    """Bind, start the tick thread, and return the server (the caller runs serve_forever). A taken port raises OSError."""
    svc = Service(home, pack, log)
    srv = server_cls(("127.0.0.1", int(port)), make_handler(svc))
    srv.knowledge = svc  # type: ignore[attr-defined]
    if tick:
        threading.Thread(target=svc.tick, name="knowledge-tick", daemon=True).start()
    return srv
