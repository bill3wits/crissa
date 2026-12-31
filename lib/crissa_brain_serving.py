"""Which brain is REALLY serving (build 31; the Wall menu's Model row, the Control Panel's brain card and its switch).

WHY (the User 12-05: "never did get my model toggle. which am i using?"). A model server answers to a NAME it was told to
use (the kit's lanes all say "ops"), so "ops answers" says nothing about which model that is: a switch that only waited
for an answer on the port could report "switched, tested" while the brain that was serving before still served. This
module reads the identity from what cannot be an alias:

  1. THE SERVER'S OWN ANSWER: GET <base>/models (the name it answers to, and its `root` when that is not the same name)
     and GET <root>/get_model_info (the model's path as the server holds it, and its architecture family).
  2. THE SERVER'S OWN PROCESS on this computer: the card processes started on that port (nvidia-smi's rows; the process
     with `--port N` among a row's nearest parents), that process's model argument, and, when the argument is a path
     inside a container (the lanes mount the weights at /model), the folder that is mounted there, read from the
     process's own mount table (/proc/<pid>/mountinfo).

The identity is the WEIGHTS FOLDER: its name, and its path on this computer when that can be told. When nothing above
tells it, the answer is "unknown" and says so; two servers on one port that name different folders are a conflict, also
"unknown". Nothing here guesses from a model family, and nothing here writes, starts, stops or signals anything.

ONLY A BRAIN ON THIS COMPUTER IS ASKED (a loopback address). Any other address (a brain on another machine, a cloud
service) is never called from here: its name is the one set in Connect, said as "set in Connect, not asked".

Used by: lib/crissa_menu_v2.view (the menu's Model row, both Walls) through menu_block(); lib/crissa_panel_brain (the
card's line, the lit key, the switch's check of WHICH model answers after a start).

THE MENU'S READ IS LIGHT AND NEVER HOLDS A VIEW: kept KEEP_S; made on its own thread (a view gets the last read at
once); and while the SAME server process still answers (same pid, same start time, same port) only the one small GET
<base>/models is made: the card's rows, the mount table and the second GET are read once per server run (again after FULL_S).

Kill: CRISSA_BRAIN_SERVING_NAME=0 = no read is made by the menu or the card (the Model row is the placeholder it was,
the card carries no line). CRISSA_PANEL_BRAIN_LIVE_PROBE=0 (the brain card's own fence, set by the test suite) also keeps
the menu from asking any server. Paths for tests: CRISSA_BRAIN_PROC_ROOT (else /proc), or `proc` handed in; `http` and `run`
are handed in.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

KEEP_S = 20.0                    # the menu's read is kept this long; a view never reads more often
FULL_S = 600.0                   # ... and while the SAME server run answers, the whole read (the card's rows, the process) is made this often
GET_S = 0.6                      # one GET's limit: a view never waits long on a brain that is loading
_FALSE = ("0", "off", "false", "no")
MODEL_FLAGS = ("--model-path", "--model_path", "--model")      # never "-m": that is the interpreter's own flag (python -m <server>)
FIRST_WAIT_S = 0.25              # the very first view waits this long for the first read, then draws without it
_LOCK = threading.Lock()
_KEPT: dict = {}
_BUSY: set = set()


def name_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_BRAIN_SERVING_NAME", "1")).strip().lower() not in _FALSE


def live_on(env=None) -> bool:
    """May a read be made over the real wire when no stand-in wire is handed in? The brain card's own fence
    (CRISSA_PANEL_BRAIN_LIVE_PROBE=0, which the test suite sets): then the menu's block is empty and no server is asked."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_BRAIN_LIVE_PROBE", "1")).strip().lower() not in _FALSE


# ---- the address ---------------------------------------------------------------------------------------------------
def host_port(url: str) -> tuple[str, int]:
    try:
        u = urllib.parse.urlsplit(str(url or ""))
        return (u.hostname or "").lower(), int(u.port or (443 if u.scheme == "https" else 80))
    except ValueError:
        return "", 0


def is_local(url: str) -> bool:
    """A brain on this computer: a loopback address. Nothing else is ever asked from here."""
    h = host_port(url)[0]
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def bases(url: str) -> tuple[str, str]:
    """(the /v1 base, the server's root) of an agent file's address (a base or the full chat-completions address)."""
    base = str(url or "").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    root = base[: -len("/v1")] if base.endswith("/v1") else base
    return base, root


def _get(url: str, key: str = "", home=None) -> tuple[int, dict]:
    """One GET of a loopback address: (status, body) or (0, {}). Through the kit's own gate where it is carried."""
    h = {"Authorization": "Bearer " + key} if key else {}
    req = urllib.request.Request(url, headers=h, method="GET")
    try:
        try:
            import crissa_egress  # noqa: PLC0415
            opened = crissa_egress.urlopen(req, GET_S, what="which brain serves", home=home)
        except ImportError:
            opened = urllib.request.urlopen(req, timeout=GET_S)                 # noqa: S310  a loopback address only
        with opened as r:
            d = json.loads(r.read(200000).decode("utf-8", "replace") or "{}")
            return int(getattr(r, "status", 200) or 200), d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001  not answering is an answer here
        return 0, {}


# ---- this computer's own record of the server ------------------------------------------------------------------------
def proc_root() -> Path:
    return Path(os.environ.get("CRISSA_BRAIN_PROC_ROOT") or "/proc")


def _run(argv: list, timeout: float = 5.0) -> str | None:
    if not shutil.which(argv[0]):
        return None
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)   # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def argv_of(pid: int, proc: Path | None = None) -> list[str]:
    try:
        raw = ((proc or proc_root()) / str(pid) / "cmdline").read_bytes()
    except OSError:
        return []
    toks = [t.decode("utf-8", "replace") for t in raw.split(b"\0") if t]
    if len(toks) == 1 and " --" in toks[0]:                 # a process that wrote its whole command line as one string
        toks = toks[0].split()
    return toks


def parent_of(pid: int, proc: Path | None = None) -> int:
    try:
        raw = ((proc or proc_root()) / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
        return int(raw.rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def started_at(pid: int, proc: Path | None = None) -> float | None:
    """When a process began (epoch seconds): /proc/<pid>/stat field 22 and the boot time; None = cannot tell."""
    root = proc or proc_root()
    try:
        raw = (root / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
        ticks = int(raw.rsplit(")", 1)[1].split()[19])
        btime = next(int(ln.split()[1]) for ln in (root / "stat").read_text().splitlines() if ln.startswith("btime "))
        return btime + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def _has_port(argv: list[str], port: int) -> bool:
    p = str(port)
    for i, t in enumerate(argv):
        if t == "--port=" + p or (t == "--port" and i + 1 < len(argv) and argv[i + 1] == p):
            return True
    return False


def server_of(pid: int, port: int, proc: Path | None = None) -> int:
    """The process, this one or one of its three nearest parents, that was started on `port`; 0 = none of them was."""
    p = int(pid)
    for _ in range(4):
        if p <= 1:
            break
        if _has_port(argv_of(p, proc), port):
            return p
        p = parent_of(p, proc)
    return 0


def servers_on(port: int, run=None, proc: Path | None = None) -> list[int]:
    """Every server process started on `port` that holds the card now (nvidia-smi's rows), oldest pid first."""
    out = (run or _run)(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"])
    seen: list[int] = []
    for line in (out or "").splitlines():
        try:
            pid = int(line.split(",")[0])
        except ValueError:
            continue
        s = server_of(pid, port, proc) if pid > 1 else 0
        if s and s not in seen:
            seen.append(s)
    return sorted(seen)


def model_arg(argv: list[str]) -> str:
    """The model a server was started with, from its own command line ('' = it does not say)."""
    for i, t in enumerate(argv):
        for f in MODEL_FLAGS:
            if t == f and i + 1 < len(argv):
                return argv[i + 1]
            if t.startswith(f + "="):
                return t[len(f) + 1:]
    for i, t in enumerate(argv):                              # `vllm serve <model>`
        if t == "serve" and i + 1 < len(argv) and not argv[i + 1].startswith("-"):
            return argv[i + 1]
    return ""


def _unescape(s: str) -> str:
    out, i = "", 0
    while i < len(s):
        if s[i] == "\\" and s[i + 1:i + 4].isdigit():
            out += chr(int(s[i + 1:i + 4], 8))
            i += 4
        else:
            out += s[i]
            i += 1
    return out


def _mounts(pid, proc: Path | None = None) -> list[dict]:
    try:
        raw = ((proc or proc_root()) / str(pid) / "mountinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rows = []
    for ln in raw.splitlines():
        f = ln.split()
        if len(f) >= 5:
            rows.append({"dev": f[2], "root": _unescape(f[3]), "at": _unescape(f[4])})
    return rows


def mounted_at(pid: int, path: str, proc: Path | None = None) -> dict | None:
    """The folder mounted at `path` in that process's own mount table: {"root": its path inside its filesystem, "path":
    its path on this computer or ''}; None = nothing is mounted exactly there (the process sees this computer's own files)."""
    want = str(path or "").rstrip("/") or "/"
    row = next((m for m in reversed(_mounts(pid, proc)) if m["at"].rstrip("/") == want and want != "/"), None)
    if row is None:
        return None
    host = ""
    for m in _mounts("self", proc):                           # the same filesystem as this computer mounts it
        if m["dev"] == row["dev"] and m["root"] == "/":
            host = str(Path(m["at"]) / row["root"].lstrip("/"))
            break
    return {"root": row["root"], "path": host if host and Path(host).is_dir() else ""}


def folder_label(path: str) -> str:
    """A weights folder's name; a hub cache snapshot is named by its repository, not by its revision."""
    p = Path(str(path or "").rstrip("/"))
    if p.parent.name == "snapshots":
        return p.parent.parent.name.split("--", 2)[-1]
    return p.name


def _identity(arg: str, pid: int, proc: Path | None, source: str) -> dict | None:
    """The weights folder behind a model argument, as that server process sees it; None = cannot be told."""
    a = str(arg or "").strip()
    if not a:
        return None
    if a.startswith("/"):
        m = mounted_at(pid, a, proc) if pid else None
        if m is not None:                                     # a path inside a container: the folder mounted there
            name = folder_label(m["path"] or m["root"])
            return {"name": name, "path": m["path"], "tail": m["root"], "source": "the server's own mount table"} if name else None
        if Path(a, "config.json").is_file():                  # a folder on this computer
            return {"name": folder_label(a), "path": str(Path(a)), "tail": "", "source": source}
        return None                                           # a path this computer does not have: not an identity
    if "/" in a or pid:                                       # a repository id (org/Name), or a name on the command line
        return {"name": a.rstrip("/").split("/")[-1], "path": "", "tail": "", "source": source}
    return None


def same_run(prior: dict | None, port: int, proc: Path | None = None) -> bool:
    """Is every server process an earlier read() found still the same process (alive, started when it was, on this port)?
    Then the model it runs has not changed: a server loads its model once, at its start."""
    servers = (prior or {}).get("servers") or []
    if not servers or not (prior or {}).get("identity"):
        return False
    for s in servers:
        if not s.get("started") or started_at(s["pid"], proc) != s["started"] or not _has_port(argv_of(s["pid"], proc), port):
            return False
    return True


def read(url: str, *, key: str = "", http=None, run=None, proc: Path | None = None, home=None, prior: dict | None = None) -> dict:
    """Ask the brain at `url` (an agent file's address) what it is. Never raises; never asks an address off this computer.
    `prior` = an earlier read of the same address: while the same server run still answers, its identity is kept and only
    the one small GET <base>/models is made (no card query, no second GET).

    {"local", "answering", "alias", "reported", "family", "identity": {"name", "path", "tail", "source"} | None,
     "conflict", "servers": [{"pid", "started"}], "run_started", "at", "full_at"}"""
    base, root = bases(url)
    host, port = host_port(base)
    now = time.time()
    out = {"local": is_local(base), "answering": False, "alias": "", "reported": "", "family": "", "identity": None,
           "conflict": False, "servers": [], "run_started": None, "at": now, "full_at": now,
           "address": "%s:%d" % (host, port) if host else ""}
    if not out["local"]:
        return out
    get = http or (lambda u: _get(u, key, home))
    try:
        code, d = get(base + "/models")
    except Exception:  # noqa: BLE001
        code, d = 0, {}
    if code != 200:
        return out
    out["answering"] = True
    if prior and prior.get("address") == out["address"] and 0 <= now - float(prior.get("full_at") or 0) < FULL_S \
            and same_run(prior, port, proc):
        return dict(prior, answering=True, at=now)
    rows = d.get("data") if isinstance(d, dict) else None
    first = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
    alias, mroot = str(first.get("id") or ""), str(first.get("root") or "")
    out["alias"] = alias
    reported = mroot if mroot and mroot != alias else (alias if "/" in alias else "")
    try:
        code, info = get(root + "/get_model_info")
    except Exception:  # noqa: BLE001
        code, info = 0, {}
    if code == 200 and isinstance(info, dict):
        reported = str(info.get("model_path") or "").strip() or reported
        out["alias"] = str(info.get("served_model_name") or "").strip() or out["alias"]
        archs = info.get("architectures")
        fam = str(archs[0]) if isinstance(archs, list) and archs else ""
        for suf in ("ForConditionalGeneration", "ForCausalLM"):
            fam = fam.replace(suf, "")
        out["family"] = fam.replace("_", ".")
    out["reported"] = reported
    pids = servers_on(port, run, proc)
    out["servers"] = [{"pid": p, "started": started_at(p, proc)} for p in pids]
    times = [s["started"] for s in out["servers"] if s["started"]]
    out["run_started"] = min(times) if times else None
    found = []
    for p in pids:
        arg = model_arg(argv_of(p, proc))
        got = _identity(arg or reported, p, proc, "the server's own command line" if arg else "the server's own answer")
        if got:
            found.append(got)
    if not pids:
        got = _identity(reported, 0, proc, "the server's own answer")
        if got:
            found.append(got)
    names = {f["name"].lower() for f in found}
    if len(names) == 1 and len(found) == max(1, len(pids)):
        out["identity"] = found[0]
    elif len(names) > 1:
        out["conflict"] = True
    return out


def matches(s: dict, model: str) -> bool | None:
    """Is the brain serving (a read()) the model folder `model`? True / False, or None = it cannot be told."""
    ident = (s or {}).get("identity")
    m = str(model or "").strip()
    if not ident or not m:
        return None
    if ident.get("path") and m.startswith("/"):
        try:
            if Path(ident["path"]).resolve() == Path(m).resolve():
                return True
        except OSError:
            pass
    names = {folder_label(m).lower(), Path(m.rstrip("/")).name.lower()}
    iname = ident["name"].lower()
    if iname in names:
        return True
    base = re.sub(r"-20\d{6}$", "", iname)
    return bool(base and base != iname and base in names)


def name_of(s: dict) -> str:
    """The serving brain's name for a person: the weights folder's name, else 'unknown' / 'not answering'."""
    if not (s or {}).get("answering"):
        return "not answering"
    ident = s.get("identity")
    return ident["name"] if ident else "unknown"


def words(s: dict, label: str = "") -> dict:
    """What a person reads: {"state": serving | unknown | down, "name", "line", "hover"}. `label` = a nicer name for the
    same folder when the caller has one (the card's choice label)."""
    s = s or {}
    where = s.get("address") or "its address"
    if not s.get("answering"):
        return {"state": "down", "name": "not answering", "known": False, "line": "No brain answers now.",
                "hover": "The model server at %s does not answer. Read just now." % where}
    alias = s.get("alias") or "?"
    ident = s.get("identity")
    if ident:
        nm = ident["name"]
        shown = ("%s (%s)" % (label, nm)) if label and label.lower() != nm.lower() else nm
        return {"state": "serving", "name": nm, "known": True, "line": "Serving now: %s." % shown,
                "hover": "Read just now from %s: the model folder is %s. The server answers to the name \"%s\" at %s."
                         % (ident["source"], ident.get("path") or nm, alias, where)}
    fam = (" (%s family)" % s["family"]) if s.get("family") else ""
    if s.get("conflict"):
        return {"state": "unknown", "name": "unknown", "known": False,
                "line": "Serving now: unknown. Two servers with different models are started on this port.",
                "hover": "Read just now at %s. Which of them answers cannot be told from here." % where}
    return {"state": "unknown", "name": "unknown", "known": False,
            "line": "Serving now: unknown%s. A model answers to the name \"%s\", and the server does not say which model that is."
                    % (fam, alias),
            "hover": "Read just now at %s: the server gives only the name it was told to answer to, and its process on "
                     "this computer does not show its model folder." % where}


# ---- the menu's block (the player's view; read at most once in KEEP_S) --------------------------------------------------
def _agent(home=None) -> dict:
    try:
        import crissa_agent  # noqa: PLC0415
        cfg = crissa_agent.load(Path(home)) if home else crissa_agent.load()
        return {"url": crissa_agent.chat_url(cfg) if cfg.get("url") else "", "key": str(cfg.get("key") or ""),
                "model": str(cfg.get("model") or "")}
    except Exception:  # noqa: BLE001
        return {"url": "", "key": "", "model": ""}


def _block(home, http, run, prior) -> tuple[dict, dict | None]:
    """One read for the menu: (the block, the read it came from or None). Holds no lock."""
    a = _agent(home)
    if not a["url"]:
        return {"name": "Not connected", "known": False, "state": "none",
                "tip": "No brain is connected yet. Connect names one."}, None
    if not is_local(a["url"]):
        host = host_port(a["url"])[0]
        return {"name": a["model"] or host, "known": False, "state": "outside",
                "tip": "Set in Connect: %s at %s. That address is not on this computer, so it is not asked from here."
                       % (a["model"] or "a model", host)}, None
    s = read(a["url"], key=a["key"], http=http, run=run, home=home, prior=prior)
    w = words(s)
    return {"name": w["name"] if w["known"] else w["name"].capitalize(), "known": w["known"], "state": w["state"],
            "tip": w["line"] + "\n" + w["hover"]}, s


def _refresh(k: str, home, prior) -> None:
    try:
        blk, s = _block(home, None, None, prior)
        with _LOCK:
            _KEPT[k] = (time.time(), dict(blk), s)
    except Exception:  # noqa: BLE001  a read-out never breaks anything; the next view asks again
        pass
    finally:
        with _LOCK:
            _BUSY.discard(k)


def menu_block(home=None, *, http=None, run=None, now=None) -> dict:
    """The Model row's read-out for both Walls: {} when the switch is off (or nothing is read yet), else {"name", "known",
    "state", "tip"}.

    A VIEW NEVER WAITS ON THE BRAIN: on the real wire the read is made on its own thread; the view gets the last read at
    once (at most KEEP_S + one read old), and the very first view waits FIRST_WAIT_S at most, then draws the placeholder
    once. With `http`, `run` or `now` handed in (tests, a caller that wants the answer) the read is made in the call."""
    if not name_on() or (http is None and not live_on()):
        return {}
    k = str(home or "")
    t = time.time() if now is None else now
    sync = http is not None or run is not None or now is not None
    th = None
    with _LOCK:
        kept = _KEPT.get(k)
        if kept and http is None and run is None and 0 <= t - kept[0] < KEEP_S:
            return dict(kept[1])
        prior = kept[2] if kept else None
        if not sync and k not in _BUSY:
            _BUSY.add(k)
            th = threading.Thread(target=_refresh, args=(k, home, prior), daemon=True, name="brain-serving-read")
            th.start()
    if sync:
        blk, s = _block(home, http, run, prior)
        with _LOCK:
            _KEPT[k] = (t, dict(blk), s)
        return blk
    if kept:
        return dict(kept[1])                 # the last read, while the new one is made
    if th is not None:
        th.join(FIRST_WAIT_S)
    with _LOCK:
        kept = _KEPT.get(k)
    return dict(kept[1]) if kept else {}
