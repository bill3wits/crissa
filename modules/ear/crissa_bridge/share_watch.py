"""THE SHARE WATCHER (build 30, D7: 'a file lands -> she offers the job'). Switch CRISSA_SHARE_WATCH (default off).

Watches the folders she may read documents from (local_docs' allowed roots: <state home>/documents + CRISSA_DOCS_ROOTS). When a new
file or folder appears there and has stopped growing, she OFFERS the job, once:
  - aloud, when she and the User are both quiet (the bridge's quiet speech road), WITHOUT the name by default (someone else may be
    in the room): "A new folder arrived in your documents, with 7 documents. Shall I read them and fill the template?";
  - on screen (work on screen), with the name;
  - in her next User-level turns (a facts line, never a guest's), so a plain 'yes' can be acted on with her own tools.
She never reads, opens or converts the file to offer it: the watcher only lists names, sizes and times (os.stat). Reading happens
when the User says yes, through read_document and the file intake like any other read. What was there when the watcher started
is not offered. Hidden files and files still being copied (.part, .crdownload, ~$ lock files) are skipped.

The record: <state home>/logs/share-watch.jsonl (one line per offer; with a document open in Office, no names: shape only).
Settings: config/share-watch.json (poll_s, settle_s, offer_minutes, say_names, max_entries)."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import home

SWITCH_ENV = "CRISSA_SHARE_WATCH"
CONFIG = Path(__file__).resolve().parents[3] / "config" / "share-watch.json"
DEFAULTS = {"poll_s": 5.0, "settle_s": 4.0, "offer_minutes": 30.0, "say_names": False, "max_entries": 2000}
SKIP_SUFFIXES = (".part", ".crdownload", ".tmp", ".download", ".partial", ".swp")
USER_LEVELS = ("bau", "allow", "legacy")

_LOCK = threading.Lock()
_STATE: dict = {"base": None, "pending": {}, "offers": [], "thread": None, "stop": False}
_SINKS = {"announce": None, "screen": None}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "on", "true", "yes")


def config() -> dict:
    out = dict(DEFAULTS)
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            out.update({k: d[k] for k in DEFAULTS if k in d})
    except (OSError, ValueError):
        pass
    for k in ("poll_s", "settle_s", "offer_minutes"):
        try:
            out[k] = max(0.0, float(out[k]))
        except (TypeError, ValueError):
            out[k] = DEFAULTS[k]
    out["say_names"] = bool(out.get("say_names"))
    return out


def folders(env=None) -> list:
    from . import local_docs
    try:
        return [Path(p) for p in local_docs._allowed_roots(env)]
    except Exception:  # noqa: BLE001
        return []


def _skip(name: str) -> bool:
    n = name.lower()
    return name.startswith(".") or name.startswith("~$") or n.endswith(SKIP_SUFFIXES)


def _supported() -> tuple:
    from . import local_docs
    return tuple(getattr(local_docs, "SUPPORTED_EXT", ()))


def _shape(p: Path, cap: int, now: float) -> dict:
    """{kind, size, mtime, docs, template} by stat only; a folder is walked (capped)."""
    st = p.stat()
    if p.is_file():
        ext = p.suffix.lower()
        return {"kind": "file", "size": st.st_size, "mtime": st.st_mtime, "docs": int(ext in _supported()),
                "template": int("template" in p.name.lower())}
    size, mtime, docs, tmpl, n = 0, st.st_mtime, 0, 0, 0
    for root, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if not _skip(d)]
        for f in files:
            n += 1
            if n > cap:
                break
            if f.lower().endswith(SKIP_SUFFIXES):
                mtime = max(mtime, now)             # something still being copied: not settled
                continue
            if _skip(f):                            # hidden or an office lock file: not a document, never holds the folder
                continue
            try:
                s = os.stat(os.path.join(root, f))
            except OSError:
                continue
            size += s.st_size
            mtime = max(mtime, s.st_mtime)
            if f.lower().endswith(_supported()):
                docs += 1
                tmpl += int("template" in f.lower())
    return {"kind": "folder", "size": size, "mtime": mtime, "docs": docs, "template": int(tmpl > 0)}


def _listing(dirs) -> dict:
    out = {}
    for d in dirs:
        try:
            for e in os.scandir(d):
                if not _skip(e.name):
                    out[str(Path(d) / e.name)] = e.name
        except OSError:
            continue
    return out


def tick(*, dirs=None, now=None, cfg=None) -> list:
    """One look. The first look is the baseline. Returns the offers made (each {"names", "kinds", "docs", "template", "line"})."""
    cfg = cfg or config()
    now = time.time() if now is None else now
    dirs = folders() if dirs is None else dirs
    seen = _listing(dirs)
    with _LOCK:
        if _STATE["base"] is None:
            _STATE["base"] = set(seen)
            return []
        for path in [p for p in _STATE["pending"] if p not in seen]:
            _STATE["pending"].pop(path, None)           # it went away before it settled
        ready = []
        for path, name in seen.items():
            if path in _STATE["base"]:
                continue
            try:
                sh = _shape(Path(path), int(cfg["max_entries"]), now)
            except OSError:
                continue
            prev = _STATE["pending"].get(path)
            sig = (sh["size"], sh["mtime"], sh["docs"])
            if prev is None or prev["sig"] != sig:
                _STATE["pending"][path] = {"sig": sig, "since": now, "name": name, "shape": sh}
                continue
            if now - prev["since"] >= cfg["settle_s"] and now - sh["mtime"] >= cfg["settle_s"]:
                ready.append((path, name, sh))
        for path, _n, _s in ready:
            _STATE["pending"].pop(path, None)
            _STATE["base"].add(path)
        # a folder that went quiet but is gone from 'seen' is dropped above; files deleted from base are forgotten
        _STATE["base"] &= set(seen) | set(p for p, _n, _s in ready)
    ready = [(p, n, s) for p, n, s in ready if s["docs"] > 0]
    if not ready:
        return []
    offer = _make_offer(ready, now, cfg)
    with _LOCK:
        _STATE["offers"] = [o for o in _STATE["offers"] if now - o["at"] < cfg["offer_minutes"] * 60.0] + [offer]
    _record(offer)                                        # the trail first, then the words
    _deliver(offer)
    return [offer]


def _make_offer(ready, now: float, cfg: dict) -> dict:
    names = [n for _p, n, _s in ready]
    kinds = [s["kind"] for _p, _n, s in ready]
    docs = sum(s["docs"] for _p, _n, s in ready)
    template = any(s["template"] for _p, _n, s in ready)
    what = ("a new folder" if kinds == ["folder"] else "a new document" if kinds == ["file"] else "%d new items" % len(kinds))
    with_docs = "" if kinds == ["file"] else ", with %d document%s" % (docs, "" if docs == 1 else "s")
    ask = "Shall I read %s%s?" % ("it" if docs == 1 else "them", " and fill the template" if template else "")
    named = (" (%s)" % ", ".join(names[:3]) + (" and more" if len(names) > 3 else "")) if cfg["say_names"] else ""
    line = "%s arrived in your documents%s%s. %s" % (what[0].upper() + what[1:], named, with_docs, ask)
    screen = "%s arrived: %s%s" % (what[0].upper() + what[1:], ", ".join(names[:5]), with_docs)
    return {"at": now, "names": names, "kinds": kinds, "docs": docs, "template": template, "line": line, "screen": screen[:300]}


def _deliver(offer: dict) -> None:
    for key, arg in (("announce", offer["line"]), ("screen", offer["screen"])):
        fn = _SINKS.get(key)
        if fn is None:
            continue
        try:
            fn(arg)
        except Exception:  # noqa: BLE001
            pass


def _office_quiet() -> bool:
    try:
        from . import office_clean
        return bool(office_clean.active())
    except Exception:  # noqa: BLE001
        return False


def _record(offer: dict) -> None:
    try:
        rec = {"ts": round(offer["at"], 3), "kinds": offer["kinds"], "docs": offer["docs"], "template": offer["template"]}
        if not _office_quiet():
            rec["names"] = offer["names"]
        p = Path(home.HOME) / "logs" / "share-watch.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001
        pass


def facts_line(level: str, now=None, cfg=None) -> str:
    """For her NEXT turns (User levels only): what arrived and was offered, so a plain 'yes' can be acted on. '' = nothing."""
    if not on() or str(level or "") not in USER_LEVELS:
        return ""
    cfg = cfg or config()
    now = time.time() if now is None else now
    with _LOCK:
        live = [o for o in _STATE["offers"] if now - o["at"] < cfg["offer_minutes"] * 60.0]
    if not live:
        return ""
    bits = ["%s at %s (%s)" % (", ".join(o["names"][:5]), time.strftime("%-I:%M %p", time.localtime(o["at"])),
                               "%d document%s" % (o["docs"], "" if o["docs"] == 1 else "s")) for o in live[-3:]]
    return (" New in the User's documents, and offered to read: %s. If the User says yes, list and read them with your document "
            "tools; nothing has been read yet." % "; ".join(bits))


def set_sinks(announce=None, screen=None) -> None:
    _SINKS["announce"] = announce
    _SINKS["screen"] = screen


def start(announce=None, screen=None, log=None) -> "threading.Thread | None":
    """The bridge's call at its start (only with the switch on). One daemon thread; never raises."""
    if not on():
        return None
    set_sinks(announce, screen)
    cfg = config()

    def body():
        while not _STATE["stop"]:
            try:
                for o in tick(cfg=cfg):
                    if log:
                        log({"event": "share_watch_offer", "docs": o["docs"], "kinds": o["kinds"]})
            except Exception as e:  # noqa: BLE001
                if log:
                    log({"event": "share_watch_error", "why": type(e).__name__})
            time.sleep(max(1.0, cfg["poll_s"]))
    t = threading.Thread(target=body, name="share-watch", daemon=True)
    _STATE["thread"] = t
    t.start()
    return t


def reset() -> None:
    """Tests: forget the baseline, the pending and the offers."""
    with _LOCK:
        _STATE.update(base=None, pending={}, offers=[], stop=False)
