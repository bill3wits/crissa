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
_ON = ("1", "on", "true", "yes")
_OFF = ("0", "off", "false", "no")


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


def _privacy_locked(home, env) -> bool:
    """Office mode with a local document open (lib/crissa_privacy_mode). A pack that does not carry that module: no lock."""
    try:
        import crissa_privacy_mode
        return crissa_privacy_mode.locked_fast(home, env)
    except Exception:  # noqa: BLE001
        return False


def killed(home: Path | None = None, env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    if str(e.get(ENV_PRIVACY) or "").strip().lower() in _ON and _privacy_locked(home, e):
        return True     # Office with a local document open (lib/crissa_privacy_mode); checked first, CRISSA_SEARCH_KILL=0 does not defeat it
    v = str(e.get(ENV_KILL) or "").strip().lower()
    if v in _ON:
        return True
    if v in _OFF:
        return False
    k = search(home).get("kill")
    return k is True or str(k).strip().lower() in _ON


def host_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(str(url)).hostname or "").lower()
    except ValueError:
        return ""


def _refusal(url: str, what: str) -> str:
    h = host_of(url) or "an address"
    return "kill-search is on: %s would reach %s, outside your network" % (what or "this call", h)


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
    if _privacy_locked(home, os.environ):
        _r = outside_relays(home)
        if host_of(url) in _r or _hostport(url) in _r:
            return False        # Office with a document open: a LAN relay that reaches the internet counts as outside
    return crissa_net.is_lan(host_of(url), home=home, resolve=False)


def check(url: str, what: str = "", home: Path | None = None) -> None:
    """Raise Refused if kill-search is on and `url` is not on the LAN."""
    if not allowed(url, home):
        raise Refused(_refusal(url, what))


def refuse_install(what: str, home: Path | None = None) -> None:
    """A first-use installer downloads from the internet: refused while kill-search is on."""
    if killed(home):
        raise Refused("kill-search is on: %s downloads from the internet. Import its bundle from a file "
                      "instead, or turn kill-search off for the install." % what)


class _LanRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, what: str, home: Path | None):
        self.what, self.home = what, home

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl, self.home):
            raise Refused(_refusal(newurl, self.what + " (a redirect)"))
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
    if reads_mode(e) == "0" or crissa_net.is_lan(host_of(url), home=home, resolve=False):
        return True, ""              # mode 0: today's roads, each with its own refusal (urlopen's kill-search check)
    if str(e.get("CRISSA_OFFLINE") or "").strip().lower() in _ON:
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
