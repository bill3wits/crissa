#!/usr/bin/env python3
"""The knowledge lane: what she knows, indexed on this computer (modules/knowledge/README.md).

    python3 modules/knowledge/scripts/crissa-knowledge.py --install          # once: the env and the embedding model
    python3 modules/knowledge/scripts/crissa-knowledge.py                    # serve (the launcher's lane `knowledge`)
    python3 modules/knowledge/scripts/crissa-knowledge.py --port 8427        # or CRISSA_PORT_KNOWLEDGE / CRISSA_PORT_OFFSET
    python3 modules/knowledge/scripts/crissa-knowledge.py build [--source kit,files] [--force]
    python3 modules/knowledge/scripts/crissa-knowledge.py query "..." [-n 5] [--json]
    python3 modules/knowledge/scripts/crissa-knowledge.py read --ref <ref> [--part N]
    python3 modules/knowledge/scripts/crissa-knowledge.py scan --approve [--folders a,b] [--every-days 7] | --revoke
    python3 modules/knowledge/scripts/crissa-knowledge.py status
    python3 modules/knowledge/scripts/crissa-knowledge.py packs [--name this-computer] [--force]   # CRISSA_KNOWLEDGE_PACKS=1
    python3 modules/knowledge/scripts/crissa-knowledge.py measure [--agent] [--only kit,camera] [--limit N]

Loopback only. A taken port is one line, exit 3 (the launcher's PORT_TAKEN).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from crissa_knowledge import paths  # noqa: E402

# THE SHARED PORT TABLE, READ INLINE (lib/crissa_ports): this module installs on its own, so the three rules are
# repeated here: CRISSA_PORT_<NAME>, else the default + CRISSA_PORT_OFFSET.
_DEFAULT_PORTS = {"knowledge": 8227}


def _port(name: str, env=None) -> int:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_PORT_" + name.upper()) or "").strip()
    if v.isdigit():
        return int(v)
    try:
        off = int(str(e.get("CRISSA_PORT_OFFSET") or "0").strip())
    except ValueError:
        off = 0
    return _DEFAULT_PORTS[name] + off


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", action="store_true", help="make the module's env and fetch the embedding model, then exit")
    ap.add_argument("--no-model", action="store_true", help="with --install: the env only (keywords until the model is fetched)")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--home", default=None, help="the state home (default: lib/crissa_home)")
    ap.add_argument("--no-tick", action="store_true", help="serve without the refresh thread (tests)")
    sub = ap.add_subparsers(dest="cmd")
    b = sub.add_parser("build")
    b.add_argument("--source", default="")
    b.add_argument("--force", action="store_true")
    q = sub.add_parser("query")
    q.add_argument("q")
    q.add_argument("-n", type=int, default=5)
    q.add_argument("--source", default=None)
    q.add_argument("--json", action="store_true")
    r = sub.add_parser("read")
    r.add_argument("--ref", required=True)
    r.add_argument("--part", type=int, default=None)
    s = sub.add_parser("scan")
    s.add_argument("--approve", action="store_true")
    s.add_argument("--revoke", action="store_true")
    s.add_argument("--folders", default="")
    s.add_argument("--every-days", type=int, default=None)
    sub.add_parser("status")
    pk = sub.add_parser("packs")
    pk.add_argument("--name", default="")
    pk.add_argument("--force", action="store_true")
    m = sub.add_parser("measure")
    m.add_argument("--agent", action="store_true", help="also ask the connected agent before and after (needs Connect)")
    m.add_argument("--only", default="")
    m.add_argument("--limit", type=int, default=None)
    m.add_argument("-n", type=int, default=5)
    a = ap.parse_args(argv)
    if a.home:
        os.environ["CRISSA_HOME"] = str(Path(a.home).expanduser())

    from crissa_knowledge import setup
    if a.install:
        rec = setup.install(model=not a.no_model)
        return 0 if rec.get("ok") else 1
    if a.cmd in (None, "build", "query", "measure"):
        setup.reexec_in_env([str(Path(__file__).resolve())] + list(argv if argv is not None else sys.argv[1:]))

    from crissa_knowledge import index as ix, measure, refresh, scan, service, sources
    home = paths.home()
    if a.cmd == "status":
        out = {"install": setup.status(), "panel": refresh.status(home), "state": refresh.state(home),
               "on": paths.on(), "port": a.port or _port("knowledge"), "krew_indexes": sources.krew_indexes(home)}
        print(json.dumps(out, indent=1, default=str))
        return 0
    if a.cmd == "packs":
        from crissa_knowledge import packs
        if not packs.on():
            print("knowledge packs are off (CRISSA_KNOWLEDGE_PACKS=1 turns them on)")
            return 0
        names = [a.name] if a.name else list(packs.lists())
        out = {n: packs.build(n, home) for n in names if a.force or packs.due(home, n)}
        print(json.dumps(out, indent=1))
        return 0
    if a.cmd == "scan":
        if a.revoke:
            rec = scan.approve([], approved=False, home=home)
            idx = ix.Index(home / "knowledge" / "index.db", None)
            idx.drop_source("files")
            idx.close()
        elif a.approve:
            rec = scan.approve([f for f in a.folders.split(",") if f.strip()], a.every_days, home=home)
            refresh.run(["files"], force=True, home=home)
        else:
            rec = scan.approval(home)
        print(json.dumps(rec, indent=1))
        return 0
    if a.cmd == "build":
        names = [x for x in a.source.split(",") if x] or None
        st = refresh.run(names, force=a.force, home=home)
        print(json.dumps({n: {k: v for k, v in r.items() if k != "stats"} for n, r in (st.get("sources") or {}).items()},
                         indent=1))
        return 0
    if a.cmd == "query":
        svc = service.Service(home)
        hits = svc.query(a.q, a.n, a.source)
        if a.json:
            print(json.dumps(hits, indent=1))
            return 0
        if not hits:
            print("nothing on record.")
            return 0
        for h in hits:
            head = (" > " + h["heading"]) if h["heading"] else ""
            print("\n%s:%s%s  (part %s of %s; %s)" % (h["source"], Path(str(h["ref"])).name, head, h["part"], h["parts"], h["why"]))
            t = h["text"]
            print("  " + (t[:320] + (" ..." if len(t) > 320 else "")).replace("\n", "\n  "))
        return 0
    if a.cmd == "read":
        print(json.dumps(service.Service(home).read(a.ref, a.part), indent=1))
        return 0
    if a.cmd == "measure":
        only = [x for x in a.only.split(",") if x] or None
        rep = measure.retrieval(home, n=a.n, only=only)
        p = measure.write(rep, "retrieval", home)
        print(measure.table(rep, "retrieval"))
        print("retrieval: %s" % p)
        if a.agent:
            from crissa_knowledge._shared import shared
            A = shared("crissa_agent")
            cfg = A.load(home)
            if not A.configured(cfg):
                print("agent: no Connect endpoint is configured; the before/after needs one", file=sys.stderr)
                return 2
            rep2 = measure.agent(cfg, home, n=a.n, only=only, limit=a.limit)
            p2 = measure.write(rep2, "agent", home)
            print(measure.table(rep2, "agent"))
            print("agent: %s" % p2)
        return 0
    # serve
    if not paths.on():
        print("knowledge: off (CRISSA_KNOWLEDGE=0, or the house); nothing served", flush=True)
        return 0
    port = a.port or _port("knowledge")
    try:
        srv = service.serve(port, home, tick=not a.no_tick)
    except OSError as e:
        print("knowledge: port %d is taken (%s); --port N or CRISSA_PORT_OFFSET" % (port, e), file=sys.stderr)
        return 3
    print("knowledge: serving on http://127.0.0.1:%d (state %s)" % (port, home / "knowledge"), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.knowledge.stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
