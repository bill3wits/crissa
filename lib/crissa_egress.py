"""One switch for what leaves this machine: kill-search (the User 2026-10-05, "build kill-search first").

The claim it exists for (the User 2026-10-02, NOT to be stated until an audit on an installed pack passes):
"Within Crissa nothing goes out except search queries from the agents' browser, and one kill-search switch
stops even that." The inventory behind it is docs/CRISSA-EGRESS-INVENTORY.md.

The switch is `search.kill` in the network config (config/crissa-network.json, an install's own
<state home>/crissa-network.json replaces a key), the same file that says what the LAN is. `CRISSA_SEARCH_KILL`
=1/0 in the environment outranks the file, for a launcher or a test. OFF by default: then every function here
is a no-op and every caller behaves byte for byte as before.

While it is ON:
  - every URL a Crissa module opens must be on the LAN (`crissa_net.is_lan`, the private ranges + localhost,
    plus names the install lists in `lan_hosts`). A host NAME is never resolved to decide: a lookup would
    itself tell a resolver outside where we meant to go. A redirect is checked again.
  - the first-use installers (aligner, voice ASR, oracle models) refuse to start: they download from the
    internet. Their bundle-from-a-file route is the offline way in.
  - a Brave the packs start resolves no host name but the LAN's (`brave_flags`).
  - agents' search goes to the LAN relay (`search.relay_url`, a SearXNG `/search?format=json`) or nowhere,
    and page reads (firecrawl) go to `relay_extract_url` or nowhere (`search_route`).
    `search_route` is the table; Crissa ships no agent-framework hook that reads it (an agent's own
    add-on may, through the same file).
The Imagine link-out is exempt (the User: it goes out from our server, by the user's own click).

THE ONE QUESTION (build 31, 2026-12-24; audit 12-23 finding 5, "no one switch every road reads"): `killed()` is asked by every
road that leaves this machine, and it reads OFFLINE MODE FIRST (`CRISSA_OFFLINE=1`, the person's own switch for "nothing
leaves"; ships 0), then the Office lock, then kill-search. `why_killed()` says which one answered, so each refusal names its
own reason in plain words. While offline mode is on: an address on this computer or this network still opens; everything
else is refused, a LAN relay to the internet included, and the installers and pulls refuse to start. A road brought to the
question in build 31 asks through `refusal()` (a road that starts a program: pip, git, a model pull) or `road_urlopen()`
(a road that opens an address). Kill switch `CRISSA_ONE_QUESTION`: 1 (default) = as written here; report = every road goes
as it did before build 31 and one line says what the question would have refused; 0 = as before, silent.
tests/test_outbound_roads_audit_20261224.py walks the shipped files and fails on a road that does not ask.

Self-contained on purpose: the voice and oracle modules ship a vendored copy beside crissa_net and
crissa_home (config/crissa-packages.json `vendor`), because each is its own install.
"""
from __future__ import annotations

import ipaddress
import json
import os
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crissa_net  # noqa: E402

SEARCH_DEFAULTS = {"kill": False, "relay_url": "", "relay_extract_url": "", "timeout_s": 10}
ENV_KILL = "CRISSA_SEARCH_KILL"
ENV_PRIVACY = "CRISSA_PRIVACY_MODE"     # build 29 part Q: DARK, default 0; only then is the privacy lock asked
ENV_OFFLINE = "CRISSA_OFFLINE"          # the person's own switch for "nothing leaves"; ships 0. Build 31: read HERE, first, for every road
ENV_ONE = "CRISSA_ONE_QUESTION"         # build 31: 1 (default) = killed() reads offline mode first and the roads brought to it ask; report = as before + one line; 0 = as before
_ON = ("1", "on", "true", "yes")
_OFF = ("0", "off", "false", "no")
OFFLINE, OFFICE, KILL_SEARCH = "offline", "office", "kill-search"       # why_killed()'s three answers


class Refused(PermissionError):
    """kill-search is on and this call would leave the LAN. The message is for the person, never a key.
    An OSError on purpose: a caller that already treats an unreachable host as "not there" (a status mark,
    a probe) treats a refused one the same way, with no new except clause."""


def search(home: Path | None = None) -> dict:
    out = dict(SEARCH_DEFAULTS)
    got = crissa_net.config(home).get("search")
    if isinstance(got, dict):
        out.update({k: v for k, v in got.items() if not str(k).startswith("_")})
    return out


ENV_FAIL_CLOSED = "CRISSA_OFFICE_FAIL_CLOSED"      # build 31: 1 (default) = the lock is held when its answer cannot be had; 0 = as before
PRIVACY_STATE = "privacy_mode.json"
PRIVACY_FENCE_MAX_S = 300.0


def _privacy_record(home) -> tuple:
    """(how, state) read straight from the privacy state file: 'absent' (no file), 'ok' (a table) or 'unreadable' (the file is
    there and its answer cannot be had)."""
    try:
        d = json.loads((_state_home(home) / PRIVACY_STATE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "absent", {}
    except Exception:  # noqa: BLE001
        return "unreadable", {}
    return ("ok", d) if isinstance(d, dict) else ("unreadable", {})


def _privacy_on_record(home, env) -> bool:
    """The lock's answer read straight from the state file, for a pack whose privacy module is not there, will not load or
    raises. HOW THE TWO CASES ARE TOLD APART: the state file is the record of a mode ever having been chosen. No file = nobody
    chose Office = not locked (a person in Home keeps the network, module or no module). A file that says Home, or Office with
    nothing open and no live turn fence = not locked. A file that says Office with a document open = locked. A file that is
    there and cannot be read, or any error on the way = Office could be in force and nobody can say = locked."""
    try:
        how, d = _privacy_record(home)
        if how != "ok":
            return how == "unreadable"
        if str(d.get("mode") or "home").strip().lower() == "office" and bool(d.get("docs")):
            return True
        fence = d.get("fence")
        ts = float(fence.get("ts") or 0.0) if isinstance(fence, dict) else 0.0
        return ts > 0 and (time.time() - ts) < PRIVACY_FENCE_MAX_S
    except Exception:  # noqa: BLE001
        return True


BRAIN_NOT_CHECKED = ("Office mode is on record here and its check could not be loaded, so nothing was sent to a brain that is "
                     "not on this computer.")


def brain_refusal_on_record(url: str, home: Path | None = None, env: dict | None = None) -> str:
    """(build 31) For a caller whose privacy module will not load: '' = words may go to this address. The reason when the
    privacy switch is on, the state file says Office (or is there and cannot be read) and the address is not this computer.
    Kill: CRISSA_OFFICE_BRAIN_HERE=0 or CRISSA_OFFICE_FAIL_CLOSED=0."""
    e = os.environ if env is None else env
    try:
        if str(e.get(ENV_PRIVACY) or "").strip().lower() not in _ON:
            return ""
        if str(e.get("CRISSA_OFFICE_BRAIN_HERE", "1")).strip().lower() in _OFF or str(e.get(ENV_FAIL_CLOSED, "1")).strip().lower() in _OFF:
            return ""
        h = host_of(url).strip("[]")
        if h == "localhost" or (_is_ip(h) and ipaddress.ip_address(h).is_loopback):
            return ""
        how, d = _privacy_record(home)
        if how == "absent" or (how == "ok" and str(d.get("mode") or "home").strip().lower() != "office"):
            return ""
        return BRAIN_NOT_CHECKED
    except Exception:  # noqa: BLE001
        return BRAIN_NOT_CHECKED


def _privacy_locked(home, env) -> bool:
    """Office mode with a local document open (lib/crissa_privacy_mode). FAILS CLOSED (build 31): when the module is not in this
    pack, will not load or raises, the state file itself is read (_privacy_on_record). Kill CRISSA_OFFICE_FAIL_CLOSED=0: as
    before (no answer = no lock)."""
    try:
        import crissa_privacy_mode
        return crissa_privacy_mode.locked_fast(home, env)
    except Exception:  # noqa: BLE001
        e = os.environ if env is None else env
        if str(e.get(ENV_FAIL_CLOSED, "1")).strip().lower() in _OFF:     # build 31: the lock is held when its answer cannot be had; 0 = as before
            return False
        return _privacy_on_record(home, env)


def one_mode(env: dict | None = None) -> str:
    """The kill switch of the one question (build 31): "1" (default), "report" or "0". Report and 0 = every road goes exactly
    as it did before build 31 (offline mode is read only by the roads that read it for themselves)."""
    e = os.environ if env is None else env
    v = str(e.get(ENV_ONE, "1") or "").strip().lower()
    if v in _OFF:
        return "0"
    return "report" if v == "report" else "1"


def offline(env: dict | None = None) -> bool:
    """Offline mode: CRISSA_OFFLINE is on. The one place the name is read for the roads that ask the one question."""
    e = os.environ if env is None else env
    return str(e.get(ENV_OFFLINE, "0") or "").strip().lower() in _ON


def why_killed(home: Path | None = None, env: dict | None = None) -> str:
    """THE ONE QUESTION, with its reason: "" = nothing here stops an outside call. Else which switch answered, read in this
    order: "offline" (CRISSA_OFFLINE, no file is read for it), "office" (Office with a local document open), "kill-search"."""
    e = os.environ if env is None else env
    if offline(e) and one_mode(e) == "1":
        return OFFLINE      # read first: the person's own "nothing leaves"; CRISSA_SEARCH_KILL=0 does not defeat it
    if str(e.get(ENV_PRIVACY) or "").strip().lower() in _ON and _privacy_locked(home, e):
        return OFFICE       # Office with a local document open (lib/crissa_privacy_mode); CRISSA_SEARCH_KILL=0 does not defeat it
    v = str(e.get(ENV_KILL) or "").strip().lower()
    if v in _ON:
        return KILL_SEARCH
    if v in _OFF:
        return ""
    k = search(home).get("kill")
    return KILL_SEARCH if (k is True or str(k).strip().lower() in _ON) else ""


def killed(home: Path | None = None, env: dict | None = None) -> bool:
    """THE ONE QUESTION every outbound road asks: is anything stopping a call that leaves this network? (why_killed says what.)"""
    return bool(why_killed(home, env))


def host_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(str(url)).hostname or "").lower()
    except ValueError:
        return ""


OFFLINE_WORDS = "Offline mode is on (CRISSA_OFFLINE)"


def _refusal(url: str, what: str, why: str = "") -> str:
    h = host_of(url) or "an address"
    if why == OFFLINE:
        return "%s, so nothing leaves this network: %s would reach %s and was not sent." % (OFFLINE_WORDS, what or "this call", h)
    return "kill-search is on: %s would reach %s, outside your network" % (what or "this call", h)


def _refusal_now(url: str, what: str, home: Path | None = None) -> str:
    """The refusal in the words of the switch that is answering now (offline mode names itself; else as before)."""
    try:
        return _refusal(url, what, OFFLINE if (offline() and one_mode() == "1") else "")
    except Exception:  # noqa: BLE001
        return _refusal(url, what)


def _hostport(url: str) -> str:
    try:
        u = urllib.parse.urlsplit(str(url))
        h = (u.hostname or "").lower()
        return ("%s:%d" % (h, u.port)) if h and u.port else h
    except ValueError:
        return ""


def outside_relays(home: Path | None = None, env: dict | None = None) -> set:
    """Hosts on the LAN that are relays to the internet (config/crissa-outside-relays.json, <home>/crissa-outside-relays.json, and the
    hosts of the URLs its `env_urls` name). Never raises."""
    e = os.environ if env is None else env
    out: set = set()
    srcs = [Path(__file__).resolve().parent.parent / "config" / "crissa-outside-relays.json"]
    try:
        import crissa_home
        srcs.append(Path(home or crissa_home.HOME) / "crissa-outside-relays.json")
    except Exception:  # noqa: BLE001
        pass
    for f in srcs:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for h in d.get("hosts") or []:
            out.add(str(h).strip().lower())
        for k in d.get("env_urls") or []:
            hp = _hostport(e.get(str(k)) or "")
            if hp:
                out.add(hp)             # host:port when the URL has a port: a relay on 127.0.0.1:8099 is not the player on :8223
    out.discard("")
    return out


def allowed(url: str, home: Path | None = None) -> bool:
    """Would kill-search let this URL out? (True for any URL while the switch is off.)"""
    if not killed(home):
        return True
    scheme = urllib.parse.urlsplit(str(url)).scheme.lower()
    if scheme in ("file", "data"):
        return True
    if (offline() and one_mode() == "1") or _privacy_locked(home, os.environ):
        _r = outside_relays(home)
        if host_of(url) in _r or _hostport(url) in _r:
            return False        # offline mode, or Office with a document open: a LAN relay that reaches the internet counts as outside
    return crissa_net.is_lan(host_of(url), home=home, resolve=False)


def check(url: str, what: str = "", home: Path | None = None) -> None:
    """Raise Refused if kill-search is on and `url` is not on the LAN."""
    if not allowed(url, home):
        raise Refused(_refusal_now(url, what, home))


def refuse_install(what: str, home: Path | None = None) -> None:
    """A first-use installer downloads from the internet: refused while kill-search is on."""
    why = why_killed(home)
    if why == OFFLINE:
        raise Refused("%s, so nothing is fetched: %s downloads from the internet. Import its bundle from a file "
                      "instead, or turn offline mode off for the install." % (OFFLINE_WORDS, what))
    if why:
        raise Refused("kill-search is on: %s downloads from the internet. Import its bundle from a file "
                      "instead, or turn kill-search off for the install." % what)


class _LanRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, what: str, home: Path | None):
        self.what, self.home = what, home

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl, self.home):
            raise Refused(_refusal_now(newurl, self.what + " (a redirect)", self.home))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _lan_proxies(home: Path | None = None) -> dict:
    """The environment's proxies that are themselves on the LAN. A LAN target checked by check()
    must not ride an off-LAN proxy (http_proxy with no no_proxy for 127.0.0.1): such a proxy is
    dropped and the call goes direct."""
    return {k: v for k, v in urllib.request.getproxies().items()
            if k != "no" and crissa_net.is_lan(host_of(v), home=home, resolve=False)}


def urlopen(req, timeout: float, what: str = "", home: Path | None = None):
    """urllib.request.urlopen with the switch in front. OFF: exactly urllib's own call."""
    if not killed(home):
        return urllib.request.urlopen(req, timeout=timeout)
    url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    check(url, what, home)
    return urllib.request.build_opener(urllib.request.ProxyHandler(_lan_proxies(home)),
                                       _LanRedirect(what, home)).open(req, timeout=timeout)


def ws_opts(url: str, what: str = "", home: Path | None = None) -> dict:
    """Check a websocket URL (ws://, wss://) like urlopen does; returns extra
    websocket.create_connection kwargs. ON: the host bypasses any env proxy."""
    if not killed(home):
        return {}
    check(url, what, home)
    h = host_of(url)
    return {"http_no_proxy": [h]} if h else {}


# ---- the one question for the roads brought to it in build 31 ---------------------------------------------------------------
# These roads asked nothing, or read CRISSA_OFFLINE for themselves. They ask here so CRISSA_ONE_QUESTION=0 can put each back
# exactly as it was (a road that always asked, through urlopen / check / refuse_install above, is not behind that switch).
_WOULD: dict = {}


def refusal(url: str = "", what: str = "", home: Path | None = None, env: dict | None = None, only: str = "") -> str:
    """THE ONE QUESTION for one road: "" = go. Else one plain sentence for the person, and nothing may be sent or started.
    `url` = the address the road opens ("" = a road that always reaches the internet: an installer, a pull, a program that
    downloads). An address on this computer or this network is never refused (a LAN relay to the internet is, in offline mode
    and under the Office lock). `only` = answer for that one reason alone ("offline": a leaf whose address is not known asks
    just for offline mode). CRISSA_ONE_QUESTION=report: "" and one line an hour a road; 0: ""."""
    mode = one_mode(env)
    if mode == "0":
        return ""
    e = os.environ if env is None else env
    if only == OFFLINE:
        why = OFFLINE if offline(e) else ""          # nothing else is read for it
    else:
        why = OFFLINE if (mode == "report" and offline(e)) else why_killed(home, e)
    if not why or (only and why != only):
        return ""
    if url:
        scheme = urllib.parse.urlsplit(str(url)).scheme.lower()
        if scheme in ("file", "data"):
            return ""
        relay = False
        if why in (OFFLINE, OFFICE):
            _r = outside_relays(home, e)
            relay = host_of(url) in _r or _hostport(url) in _r
        if not relay and crissa_net.is_lan(host_of(url), home=home, resolve=False):
            return ""
    h = host_of(url) if url else ""
    if why == OFFLINE:
        line = ("%s, so nothing leaves this network: %s would reach %s and was not sent." % (OFFLINE_WORDS, what or "this call", h)
                if h else "%s, so nothing is fetched: %s reaches the internet and was not started." % (OFFLINE_WORDS, what or "this"))
    elif why == OFFICE:
        line = ("Documents are open in Office mode, so nothing leaves this network: %s%s was not %s. Close the documents first."
                % (what or "this call", (" to %s" % h) if h else "", "sent" if h else "started"))
    else:
        line = ("kill-search is on: %s would reach %s, outside your network" % (what or "this call", h) if h
                else "kill-search is on: %s reaches the internet and was not started." % (what or "this"))
    if mode == "report":
        now = time.time()
        key = "%s|%s" % (what, h)
        if now - _WOULD.get(key, 0.0) >= _REPORT_EVERY_S:
            _WOULD[key] = now
            _say("one question (report only, nothing was stopped): would refuse: %s" % line)
        return ""
    return line


def road_urlopen(req, timeout: float, what: str = "", home: Path | None = None):
    """urllib's urlopen for a road brought to the one question in build 31: Refused (an OSError) with the plain sentence when
    the question says no, else urllib's own call. CRISSA_ONE_QUESTION=0 or report: urllib's own call, as before."""
    url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    no = refusal(url, what, home)
    if no:
        raise Refused(no)
    return urllib.request.urlopen(req, timeout=timeout)


# ---- repeating outside reads: a stored permission (b30, 2026-12-23; audit D1 to D3) -------------------------------------
# Two reads repeated by themselves (the weather glance for the saved town, the daily release read and the monthly camera
# pages). A saved town is not a permission to keep reading, and an installed lane is not one either: they run only while
# `<state home>/outside-reads.json` holds the name switched on by a press of its key. A press that names one read
# (Check for updates, a weather question in a turn) is one-off and permitted by that press.
ENV_READS = "CRISSA_OUTSIDE_READS"
OUTSIDE_READS = ("weather", "release_news", "headline", "mail_watch", "mail_round")      # the names the store can hold; mail_watch and mail_round are pressed on the Mail row
READS_FILE = "outside-reads.json"
_REPORTED: dict = {}
_REPORT_EVERY_S = 3600.0


def reads_mode(env: dict | None = None) -> str:
    """"1" (acting, the default), "report" (as before, one line logged) or "0" (as before, nothing stored or read)."""
    e = os.environ if env is None else env
    v = str(e.get(ENV_READS) or "").strip().lower()
    if v in _OFF:
        return "0"
    return "report" if v == "report" else "1"


def _state_home(home: Path | None = None) -> Path:
    if home:
        return Path(home)
    got = str(os.environ.get("CRISSA_HOME") or "").strip()
    if got:
        return Path(got).expanduser()
    try:
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def reads_path(home: Path | None = None) -> Path:
    return _state_home(home) / READS_FILE


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _stored(name: str, home: Path | None = None) -> bool:
    try:
        d = json.loads(reads_path(home).read_text(encoding="utf-8"))
        row = d.get(name) if isinstance(d, dict) else None
        return isinstance(row, dict) and row.get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def stored_read(name: str, home: Path | None = None) -> bool:
    """Only the stored yes, whatever the mode says (a read that must never run by the mode alone, such as a mailbox look)."""
    return name in OUTSIDE_READS and _stored(name, home)


def read_permitted(name: str, home: Path | None = None, env: dict | None = None) -> bool:
    """May this repeating read run by itself? Only a stored yes says so; a missing file, a missing name or a file that cannot
    be read is no. An unknown name is never permitted. Mode 0 and the old house: as before (allowed, nothing read)."""
    if name not in OUTSIDE_READS:
        return False
    mode = reads_mode(env)
    if mode == "0":
        return True
    try:
        import crissa_home
        if crissa_home.is_house():
            return True
    except Exception:  # noqa: BLE001
        pass
    yes = _stored(name, home)
    if mode == "report":
        if not yes:
            now = time.time()
            if now - _REPORTED.get(name, 0.0) >= _REPORT_EVERY_S:
                _REPORTED[name] = now
                _say("outside read would wait for permission: %s" % name)
        return True
    return yes


def permit_read(name: str, on: bool, by: str, home: Path | None = None) -> dict:
    """Store the User's yes (or its revoke) for one read. Atomic, 0600. Returns the whole store."""
    if name not in OUTSIDE_READS:
        raise ValueError("no such outside read: %s" % name)
    p = reads_path(home)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    d[name] = {"on": bool(on), "by": str(by or "")[:40], "at": float(time.time())}
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".outside-reads-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1, sort_keys=True)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return d


def may_reach(url: str, what: str = "", *, repeating: str = "", home: Path | None = None,
              env: dict | None = None) -> tuple:
    """ONE question for a road: (ok, why). An address on this network is always ok. Else no when offline mode is on, no when
    kill-search or the Office lock refuses it (allowed), no when `repeating` names a read that is not permitted."""
    e = os.environ if env is None else env
    if crissa_net.is_lan(host_of(url), home=home, resolve=False):
        if offline(e) and one_mode(e) == "1":
            _r = outside_relays(home, e)
            if host_of(url) in _r or _hostport(url) in _r:      # build 31: in offline mode a LAN relay to the internet is outside
                return False, "offline mode is on: %s would reach %s, a relay to the internet" % (what or "this call", host_of(url))
        return True, ""
    if offline(e) and one_mode(e) == "1":       # build 31: the one question, asked before the reads mode (0 no longer opens a road in offline mode)
        return False, "offline mode is on: %s would reach %s" % (what or "this call", host_of(url) or "an address")
    if reads_mode(e) == "0":
        return True, ""              # mode 0: today's roads, each with its own refusal (urlopen's kill-search check)
    if offline(e):
        return False, "offline mode is on: %s would reach %s" % (what or "this call", host_of(url) or "an address")
    if str(e.get(ENV_KILL) or "").strip().lower() in _ON or not allowed(url, home):
        return False, _refusal(url, what)
    if repeating and not read_permitted(repeating, home, e):
        return False, "%s is not switched on (Control Panel, outside reads)" % repeating
    return True, ""


def _is_ip(h: str) -> bool:
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def brave_flags(home: Path | None = None) -> list[str]:
    """Extra Brave flags while kill-search is on: no host name resolves but localhost, the install's LAN
    names and the relay's host. An IP-literal LAN address needs no lookup, so it still works."""
    if not killed(home):
        return []
    keep = ["localhost"]
    for h in crissa_net.config(home).get("lan_hosts") or []:
        h = str(h).strip().lower()
        if h and h not in keep:
            keep.append(h)
    s = search(home)
    for u in (s.get("relay_url"), s.get("relay_extract_url")):
        h = host_of(u or "")
        if h and h not in keep and not _is_ip(h) and crissa_net.is_lan(h, home=home):
            keep.append(h)
    return ["--host-resolver-rules=MAP * ~NOTFOUND, " + ", ".join("EXCLUDE " + h for h in keep)]


def search_route(home: Path | None = None) -> dict:
    """Where agents' search and page reads go (docs/CRISSA-EGRESS-INVENTORY.md, the kill x relay table).

    search:  "local" (this machine's own SearXNG), "relay" (the LAN relay) or "off".
    extract: "local" (this machine's own page reader, e.g. firecrawl), "relay" or "off".
    A relay URL that is not on the LAN is never used: under kill it is refused (off), with kill off it is
    reported in `refused` and the route falls back to local.
    """
    s = search(home)
    kill = killed(home)
    relay = str(s.get("relay_url") or "").strip()
    xrelay = str(s.get("relay_extract_url") or "").strip()
    refused = [u for u in (relay, xrelay) if u and not crissa_net.is_lan(host_of(u), home=home)]
    relay = "" if relay in refused else relay
    xrelay = "" if xrelay in refused else xrelay
    if offline() and one_mode() == "1":
        relay = xrelay = ""             # build 31: offline mode: a relay reaches the internet, so search and page reads go nowhere
    out = {"kill": kill, "refused": refused, "timeout_s": s.get("timeout_s")}
    if relay:
        out.update(search="relay", search_url=relay)
    else:
        out.update(search="off" if kill else "local", search_url="")
    if xrelay:
        out.update(extract="relay", extract_url=xrelay)
    else:
        out.update(extract="off" if kill else "local", extract_url="")
    return out
