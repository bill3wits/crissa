"""The news headline on the Wall, read behind its key (b30, 2026-12-23; the store and the question are lib/crissa_egress.py).

About once an hour Crissa reads one news site's list of titles and puts one title, with the site's name, on the Wall's news
line (a post to the feed's /v1/screen: {"headline", "note"}). It runs ONLY while the User has pressed the Headline key
(`crissa_egress.read_permitted("headline")`); every fetch asks `crissa_egress.may_reach(url, ..., repeating="headline")`, so
offline mode, kill-search and the Office lock stop it. No store = no request ever. When the key is switched off the line this
job put up is cleared at the next tick; a line this job did not put up is never touched. The title is shown on the glass and
goes into nothing the brain reads.

The sites: config/crissa-headline-feeds.json (topics, each with its feeds), the topic picked in Setup
(site.json `news.topics` in the identity folder; none picked = the default topic).

`tick()` is called by a running lane's own timer (the knowledge lane's, every minute); it does its work only when an hour has
passed or when a line has to come down. Standard library only; a feed is read at most 1 MiB, with a 10 s timeout, and a feed
that carries an entity or a doctype declaration is refused whole (no entity expansion). Never raises out of `tick`.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crissa_egress as E  # noqa: E402

NAME = "headline"
EVERY_S = 3600.0               # about once an hour
RETRY_S = 900.0                # a look that found nothing is tried again after this
MAX_BYTES = 1024 * 1024
TIMEOUT_S = 10.0
SEEN_KEEP = 14
SEEN_TTL_S = 24 * 3600.0
STATE_FILE = "headline.json"
FEEDS_FILE = "crissa-headline-feeds.json"
UA = "Mozilla/5.0 (compatible; CrissaWall/1.0)"


def _pack(pack: Path | None = None) -> Path:
    return Path(pack) if pack else Path(__file__).resolve().parent.parent


def _read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _catalogue(pack: Path | None = None) -> dict:
    here = Path(__file__).resolve().parent.parent
    for base in (_pack(pack), here):
        d = _read(base / "config" / FEEDS_FILE)
        if d:
            return d
    return {}


def _topics(home: Path, env: dict | None, cat: dict) -> list:
    """The topic ids picked in Setup (identity folder's site.json news.topics) that the list knows; else the default topic."""
    e = os.environ if env is None else env
    got = e.get("CRISSA_IDENTITY") or e.get("HOUSE_ID_ROOT")
    idr = Path(got).expanduser() if got else Path(home) / "identity"
    known = {t.get("id") for t in cat.get("topics") or [] if isinstance(t, dict)}
    raw = ((_read(idr / "site.json").get("news") or {}).get("topics")) or []
    ids = [t for t in raw if isinstance(t, str) and t in known]
    return ids or [str(cat.get("default_topic") or "general")]


def _words(name, cat: dict) -> list:
    return [str(w) for w in (cat.get("lexicons") or {}).get(name) or [] if w] if name else []


def feeds(home: Path | None = None, pack: Path | None = None, env: dict | None = None) -> list:
    """Every feed the read may open for the picked topics: {url, label, topic, include_any, include_all}."""
    h = Path(home) if home else E._state_home()
    cat = _catalogue(pack)
    by = {t.get("id"): t for t in cat.get("topics") or [] if isinstance(t, dict)}
    out = []
    for tid in _topics(h, env, cat):
        spec = by.get(tid) or {}
        for f in spec.get("feeds") or []:
            if isinstance(f, dict) and f.get("url"):
                out.append({"url": str(f["url"]), "label": str(f.get("label") or tid), "topic": tid,
                            "include_any": _words(spec.get("include_any"), cat),
                            "include_all": _words(spec.get("include_all"), cat)})
    return out


def addresses(home: Path | None = None, pack: Path | None = None, env: dict | None = None) -> list:
    """EVERY feed address the read may open, whole, each once, in order. The key's hover shows this list."""
    seen: list = []
    for f in feeds(home, pack, env):
        if f["url"] not in seen:
            seen.append(f["url"])
    return seen


# ---- reading one feed -----------------------------------------------------------------------------------------------
def fetch_bytes(url: str) -> bytes:
    """One feed, at most MAX_BYTES (one more byte read says it was longer: refused)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with E.urlopen(req, TIMEOUT_S, "the news headline") as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("a feed longer than %d bytes is refused" % MAX_BYTES)
    return data


def titles(data: bytes) -> list:
    """The lead titles of an RSS or Atom document; a doctype or entity declaration refuses the whole feed."""
    head = data.lstrip()
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", data, re.I):
        raise ValueError("a feed with a doctype or entity declaration is refused")
    if not head.startswith((b"<", b"\xef\xbb\xbf<", b"\xff\xfe", b"\xfe\xff")):
        raise ValueError("not a feed")
    root = ET.fromstring(data)
    nodes = root.findall(".//item/title") or root.findall(".//{*}entry/{*}title")
    out = []
    for n in nodes[:12]:
        t = re.sub(r"\s+", " ", (n.text or "")).strip()
        if t:
            out.append(t)
    if not out:
        raise ValueError("no titles")
    return out


def _phrase_in(text: str, phrase: str) -> bool:
    p = (phrase or "").strip()
    if not p:
        return False
    if re.search(r"[^a-zA-Z0-9\s]", p):
        return p.lower() in text.lower()
    body = r"[\s\-]+".join(re.escape(x) for x in p.split())
    return re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % body, text, re.I) is not None


def matches(title: str, feed: dict) -> bool:
    a, b = feed.get("include_any") or [], feed.get("include_all") or []
    if a and not any(_phrase_in(title, w) for w in a):
        return False
    if b and not any(_phrase_in(title, w) for w in b):
        return False
    return True


def pick(feed_list: list, hour: int, seen: dict, get) -> tuple:
    """Walk the feeds from the hour's own, skip a title shown within the window; a slow day reuses the oldest shown.
    `get(url)` returns bytes. Returns (title, feed) or (None, None)."""
    n = len(feed_list)
    stale = []
    for i in range(n):
        f = feed_list[(hour + i) % n]
        ok, why = E.may_reach(f["url"], "the news headline", repeating=NAME)
        if not ok:
            return None, None           # the road is closed (offline, kill-search, Office, or the key was switched off)
        try:
            got = titles(get(f["url"]))
        except Exception:  # noqa: BLE001
            continue
        for t in got:
            if not matches(t, f):
                continue
            if t not in seen:
                return t, f
            stale.append((seen[t], t, f))
    if stale:
        stale.sort(key=lambda r: r[0])
        return stale[0][1], stale[0][2]
    return None, None


# ---- the state, the post, the tick ----------------------------------------------------------------------------------
def state_path(home: Path | None = None) -> Path:
    return (Path(home) if home else E._state_home()) / STATE_FILE


def _save(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".headline-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1, sort_keys=True)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def post_screen(body: dict) -> bool:
    """One post to the feed's /v1/screen (this machine's own port, never a literal)."""
    try:
        import crissa_ports
        url = crissa_ports.url("feed") + "/v1/screen"
    except Exception:  # noqa: BLE001
        return False
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return bool((json.loads(r.read()) or {}).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def _is_house() -> bool:
    try:
        import crissa_home
        return bool(crissa_home.is_house())
    except Exception:  # noqa: BLE001
        return False


def tick(home: Path | None = None, pack: Path | None = None, now: float | None = None, env: dict | None = None,
         get=None, post=None, hour: int | None = None) -> str:
    """One look from the lane's timer. Returns what happened: off | old-house | waiting | cleared | posted | nothing | closed."""
    try:
        e = os.environ if env is None else env
        if E.reads_mode(e) != "1":
            return "off"               # CRISSA_OUTSIDE_READS=0 (and report): nothing of this job runs or draws
        if _is_house():
            return "old-house"
        h = Path(home) if home else E._state_home()
        t = time.time() if now is None else float(now)
        sp = state_path(h)
        st = _read(sp)
        say = post or post_screen
        if not E.read_permitted(NAME, h, e):
            if st.get("up"):           # the line this job put up comes down at the next tick
                if say({"headline": None, "note": None}):
                    st.update(up=False, cleared_at=t)
                    _save(sp, st)
                    return "cleared"
            return "off"
        if t - float(st.get("last_try") or 0.0) < (EVERY_S if st.get("last_ok") else RETRY_S):
            return "waiting"
        st["last_try"] = t
        fl = feeds(h, pack, e)
        seen = {str(a): float(b) for a, b in (st.get("seen") or []) if t - float(b) < SEEN_TTL_S}
        hr = time.localtime(t).tm_hour if hour is None else hour
        title, f = pick(fl, hr, seen, get or fetch_bytes) if fl else (None, None)
        if not title:
            st["last_ok"] = False
            _save(sp, st)
            return "nothing"
        if not say({"headline": title, "note": "via %s" % f["label"]}):
            st["last_ok"] = False
            _save(sp, st)
            return "nothing"
        seen[title] = t
        st.update(last_ok=True, up=True, headline=title, at=t,
                  seen=sorted(seen.items(), key=lambda kv: kv[1])[-SEEN_KEEP:])
        _save(sp, st)
        return "posted"
    except Exception as ex:  # noqa: BLE001
        print("headline: %s: %s" % (type(ex).__name__, ex), file=sys.stderr, flush=True)
        return "closed"
