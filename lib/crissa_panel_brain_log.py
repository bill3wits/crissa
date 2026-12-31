"""The brain's own log tile in the Control Panel (build 31, 2026-12-27; switch CRISSA_PANEL_BRAIN_LOG_TILE, ships 1, 0 = the page as before).

The owner, 12-27, at his screen: "id like to see the logs in logs window for LLM can we give it a tile? Maybe just live llms get primary spot".

WHERE A BRAIN'S LOG IS, derived from what the kit already holds, never from a name a page sends:
  * the stored start command of the brain (<state home>/brain-roads.json, lib/crissa_brain_roads):
      `docker start NAME` / `docker restart NAME` / `docker run ... --name NAME`  -> the container NAME  (`docker logs`)
      `systemctl [--user] start|restart UNIT`                                         -> that unit's journal
      anything else                                                                  -> not reachable from here (a quiet tile says so)
  * a tile's id is `brain:<key>` where <key> is a row of that store. The server looks the key up in THIS table; a key that is
    not in it is refused. The command run is built here, as an argv list (no shell): `docker logs --tail N NAME`, or
    `journalctl [--user] -u UNIT -n N --no-pager`. One look = one short child, ended by lib/crissa_procgroup if it overruns
    (the page asks again each second while the box is open, so nothing keeps running when the page stops listening).

LIVE FIRST: a brain whose container (or unit) is running now is `live`; the panel's own tile sort puts live brains first
(lib/crissa_panel_v2.view). A brain not running keeps a quiet tile (grey, "not running now"); its last lines can still be read.

OFFICE: with a document open in Office mode (lib/crissa_privacy_mode.locked, FAIL CLOSED: unreadable = Office) the lines show
their SHAPE, not their words: only whole lines of a known numeric / access-log shape are kept (an engine's `"GET /v1/models
HTTP/1.1" 200 OK`, `Prefill batch. #new-seq: 1, #new-token: 24`), every other line becomes its time stamp and a length mark.
(SGLang, the engine of the stored brains here, does not log prompt or reply text unless started with --log-requests; the
shape rule is applied regardless, because a person may start any engine with any flag.)

Pure standard library apart from the one group-kill helper.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

PREFIX = "brain:"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}$")
KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@:+-]{0,119}$")
LINES = 300
LINE_CAP = 4096          # a line longer than this is cut and says so
ANSWER_CAP = 1 << 20     # one answer carries at most about 1 MB (the newest lines)
LOOK_TIMEOUT_S = 6.0
CACHE_S = 5.0     # the running-state look is kept this long: one `docker ps` (and one `systemctl is-active` per scope) per 5 s while a page asks, none when no page does
_cache: dict = {"t": 0.0, "k": None, "v": None}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_BRAIN_LOG_TILE", "1")).strip().lower() not in ("0", "off", "false", "no")


def _home(home=None) -> Path:
    if home:
        return Path(home)
    import crissa_home  # noqa: PLC0415
    return Path(crissa_home.HOME)


# ---- the source of a log, from the stored start command -----------------------------------------------------------------
def _flag_value(argv: list, flag: str) -> str:
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(flag + "="):
            return a[len(flag) + 1:]
    return ""


def source_of(start) -> dict | None:
    """{"kind": "docker", "name"} | {"kind": "unit", "unit", "scope"} | None, read from ONE stored start command."""
    argv = [str(x) for x in (start or [])]
    if not argv:
        return None
    prog = os.path.basename(argv[0])
    if prog in ("docker", "podman"):
        rest = [a for a in argv[1:] if not a.startswith("-")]
        sub = rest[0] if rest else ""
        name = ""
        if sub in ("start", "restart", "unpause") and len(rest) >= 2:
            name = rest[-1]
        elif sub == "run":
            name = _flag_value(argv, "--name")
        elif sub == "container" and len(rest) >= 3 and rest[1] in ("start", "restart"):
            name = rest[-1]
        if NAME.match(name or ""):
            return {"kind": "docker", "name": name, "program": prog}
        return None
    if prog == "systemctl":
        scope = "user" if "--user" in argv else "system"
        rest = [a for a in argv[1:] if not a.startswith("-")]
        if len(rest) >= 2 and rest[0] in ("start", "restart") and NAME.match(rest[-1]):
            return {"kind": "unit", "unit": rest[-1], "scope": scope}
    return None


READ_FACTOR = 16
READ_CEILING = 4 << 20   # bytes read from one child; at the ceiling the read stops and the child's group is ended


def _run_short(argv: list, timeout: float, runner=None, cap: int = READ_CEILING) -> tuple[int, str]:
    """One short child, its own group, read through a pipe with a byte ceiling and a time limit; at either it is ended through the
    one group-kill helper. (rc, text); 124 = timed out. At the ceiling rc is 0 and the text's last line says so."""
    if runner is not None:
        return runner(argv, timeout)
    import select  # noqa: PLC0415
    import crissa_procgroup as pg  # noqa: PLC0415
    try:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,  # noqa: S603
                             start_new_session=True)
    except OSError as e:
        return 126, type(e).__name__
    grp = pg.own_group(p)
    fd, buf, got, held, cut, deadline, why = p.stdout.fileno(), [], 0, 0, False, time.time() + timeout, ""
    try:
        while True:
            left = deadline - time.time()
            if left <= 0:
                why = "time"
                break
            r, _, _ = select.select([fd], [], [], min(left, 0.5))
            if not r:
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buf.append(chunk)
            held += len(chunk)
            got += len(chunk)
            dropped = False
            while held > cap and len(buf) > 1:        # a ring: the OLDEST bytes go, the newest stay
                held -= len(buf.pop(0))
                dropped = True
            if dropped:
                cut = True
            if got >= cap * READ_FACTOR:               # a child that never ends is stopped after this much has passed through
                why = "ceiling"
                break
    finally:
        if why:
            pg.end_group(grp, p, term_wait_s=1.0, kill_wait_s=1.0)
        try:
            p.wait(timeout=2.0)
        except Exception:  # noqa: BLE001
            pass
        try:
            p.stdout.close()
        except Exception:  # noqa: BLE001
            pass
    if why == "time":
        return 124, ""
    raw = b"".join(buf)
    if len(raw) > cap:
        raw = raw[-cap:]
        cut = True
    if cut:                                            # start at a whole line; say that older lines were dropped
        nl = raw.find(b"\n")
        raw = raw[nl + 1:] if 0 <= nl < len(raw) - 1 else raw
        return 0, "[older lines were dropped: only the newest %d KB are kept]\n" % (cap // 1024) + raw.decode("utf-8", "replace") + ("\n[the child was stopped at the read limit]" if why else "")
    return p.returncode or 0, raw.decode("utf-8", "replace")


def _running_all(srcs: list, runner=None) -> dict:
    """{index: True/False/None} for each source, with ONE `docker ps` per program and ONE `systemctl is-active` per scope."""
    out: dict = {}
    for prog in {x.get("program") or "docker" for x in srcs if x and x["kind"] == "docker"}:
        rc, text = _run_short([prog, "ps", "--format", "{{.Names}}"], 4.0, runner)
        names = {ln.strip() for ln in text.splitlines()} if rc == 0 else None
        for i, x in enumerate(srcs):
            if x and x["kind"] == "docker" and (x.get("program") or "docker") == prog:
                out[i] = None if names is None else x["name"] in names
    for scope in {x["scope"] for x in srcs if x and x["kind"] == "unit"}:
        idx = [i for i, x in enumerate(srcs) if x and x["kind"] == "unit" and x["scope"] == scope]
        argv = ["systemctl"] + (["--user"] if scope == "user" else []) + ["is-active"] + [srcs[i]["unit"] for i in idx]
        rc, text = _run_short(argv, 4.0, runner)
        got = text.split()
        for n, i in enumerate(idx):
            out[i] = (got[n] == "active") if n < len(got) else None
    return out


def table(home=None, runner=None, env=None, fresh: bool = False) -> list[dict]:
    """The server's own table of brain log tiles, kept CACHE_S seconds: [{key, label, source (or None), live, why}], live first.
    A brain with no derivable log is still a row (a quiet tile says so)."""
    if not on(env):
        return []
    h = _home(home)
    now = time.time()
    if (not fresh and _cache["v"] is not None and _cache["k"] == (str(h), id(runner)) and now - _cache["t"] < CACHE_S):
        return _cache["v"]
    try:
        import crissa_brain_roads as rm  # noqa: PLC0415
        store = rm.load(h)
    except Exception:  # noqa: BLE001 - no store module: no tiles
        store = {"brains": {}}
    labels = _labels(store, h)
    rows = []
    items = [(k, r) for k, r in (store.get("brains") or {}).items() if KEY.match(k)]
    srcs = [source_of(r.get("start")) for _, r in items]
    runs = _running_all(srcs, runner)
    for n, (key, r) in enumerate(items):
        src = srcs[n]
        live = runs.get(n) if src else None
        if src is None:
            why = ("The log of this brain is not reachable from here: its start command is not a docker container or a "
                   "service unit that this panel can read.")
        elif live:
            why = ""
        else:
            why = "this brain is not running now"
        rows.append({"key": key, "label": labels.get(key) or key, "source": src, "live": bool(live), "why": why})
    rows.sort(key=lambda x: (not x["live"], x["label"].lower()))
    _cache.update(t=now, k=(str(h), id(runner)), v=rows)
    return rows


def _labels(store: dict, home) -> dict:
    """The menu name of each stored key (the brain card's own choices), the key itself where the card has none."""
    out: dict = {}
    try:
        import crissa_brain_roads as rm  # noqa: PLC0415
        import crissa_panel_brain as pb  # noqa: PLC0415
        cfg = pb.config()
        bp = pb.picker()
        for ch in cfg.get("choices") or []:
            t = {"kind": "choice", "choice": ch, "label": ch["label"], "model": pb._model_of(ch, bp) if bp is not None else ""}
            key, r = rm.row_of(store, pb._target_keys(t))
            if r is not None:
                out[key] = str(ch["label"])
    except Exception:  # noqa: BLE001 - labels are a courtesy
        pass
    return out


def rows_for_view(home=None, runner=None, env=None) -> list[dict]:
    """The rows panel_v2.view takes for these tiles (unit brain:<key>): live = green, anything else quiet (grey)."""
    inspect_on = False
    try:
        import crissa_brain_flags as bf  # noqa: PLC0415
        inspect_on = bf.on(env)
    except Exception:  # noqa: BLE001
        inspect_on = False
    out = []
    for t in table(home, runner, env):
        row = {"unit": PREFIX + t["key"], "label": t["label"], "brain_log": True, "brain_live": t["live"],
               "active": "active" if t["live"] else "inactive"}
        if inspect_on:
            row["brain_inspect"] = True
        if t["live"]:
            row.update(health="ok")
        else:
            row.update(health="bad", attn="quiet", attn_why=t["why"])
        out.append(row)
    return out


# ---- reading, and the Office rule ---------------------------------------------------------------------------------------
_TIME = r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:[.,]\d+)?(?: TP\d+)?"
_STAMP = re.compile(r"^\[(" + _TIME + r")\]")          # a stamp is kept ONLY if it parses as a date and time
_REASONS = ("OK|Created|Accepted|No Content|Bad Request|Unauthorized|Forbidden|Not Found|Method Not Allowed|Unprocessable Entity|"
            "Too Many Requests|Internal Server Error|Service Unavailable")
_ACCESS = re.compile(r'^\[(' + _TIME + r')\] INFO:\s+([\d.]+:\d+) - "([A-Za-z]{1,12}) (\S{1,2000}) HTTP/([\d.]+)" (\d{3})(?: (' + _REASONS + r'))?$')
METHODS = frozenset(("GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"))
# the routes the two stored engines serve themselves (SGLang's OpenAI-compatible server and its own endpoints); anything else is hidden
ROUTES = frozenset(("/v1/chat/completions", "/v1/completions", "/v1/models", "/v1/embeddings", "/v1/responses", "/v1/rerank", "/v1/score",
                    "/health", "/health_generate", "/metrics", "/get_model_info", "/model_info", "/get_server_info", "/server_info",
                    "/generate", "/flush_cache", "/version", "/get_weights_by_name"))
_BATCH = re.compile(r"^\[(" + _TIME + r")\] (Prefill|Decode) batch[.,]")
_PAIR = re.compile(r"(#new-seq|#new-token|#cached-token|#running-req|#queue-req|#token|#unique-token|#prealloc-req|#inflight-req|"
                   r"token usage|gen throughput \(token/s\)|input throughput \(token/s\)|cuda graph|accept len|accept rate|"
                   r"pre-allocated usage|transfer queue req)\s*[:=]\s*(-?\d+(?:\.\d+)?|True|False)(?![\w.])")
MARK = "[a line of %d characters; the words are not shown in Office with a document open]"


def _shape_one(s: str) -> str:
    m = _ACCESS.match(s)
    if m:                                               # rebuilt from its parts, every part a strict shape
        t, ip, meth, path, ver, code, why = m.groups()
        meth = meth if meth in METHODS else "other"
        shown = path if path in ROUTES else "/\u2026 [%d characters]" % len(path)      # a known route whole; any other path, a query string included, only its length
        return '[%s] INFO:     %s - "%s %s HTTP/%s" %s%s' % (t, ip, meth, shown, ver, code, (" " + why) if why else "")
    m = _BATCH.match(s)
    if m:                                               # a fixed list of key NAMES with their NUMBERS; everything else is dropped
        pairs = ["%s: %s" % (k, v) for k, v in _PAIR.findall(s)]
        if pairs:
            return "[%s] %s batch. %s" % (m.group(1), m.group(2), ", ".join(pairs))
    st = _STAMP.match(s)
    return ("[%s] " % st.group(1) if st else "") + MARK % len(s)


def office_shape(lines: list[str]) -> list[str]:
    """Shape, not words: an access or batch line is rebuilt from fixed names and numbers; any other line is a time stamp (only if it
    parses as one) and a length mark."""
    return [_shape_one(ln.rstrip("\n")) for ln in lines]


def _mail_round(home=None, env=None) -> bool:
    """A mail round is open (the same condition the bridge's office_clean uses for its own logs). FAIL CLOSED: a round file that
    exists and cannot be read = open. No file = no round. CRISSA_MAIL_PRIVATE_LOGS=0 / CRISSA_MAIL_ROUND=0 = not asked."""
    e = os.environ if env is None else env
    off = ("0", "off", "false", "no")
    if str(e.get("CRISSA_MAIL_PRIVATE_LOGS", "1")).strip().lower() in off or str(e.get("CRISSA_MAIL_ROUND", "1")).strip().lower() in off:
        return False
    path = _home(home) / "tools" / "mail-round.json"
    if not path.exists():
        return False
    try:
        import json  # noqa: PLC0415
        d = json.loads(path.read_text(encoding="utf-8"))
        return max(float(d.get("open_until") or 0), float(d.get("offer_until") or 0)) > time.time()
    except Exception:  # noqa: BLE001 - unreadable = open
        return True


def locked(home=None, env=None) -> bool:
    """Office with a local document open (lib/crissa_privacy_mode.locked), or a mail round open. FAIL CLOSED: unreadable = locked."""
    try:
        if _mail_round(home, env):
            return True
        import crissa_privacy_mode as pm  # noqa: PLC0415
        return bool(pm.locked(_home(home), env))
    except Exception:  # noqa: BLE001
        return True


def read(key: str, n: int = LINES, home=None, runner=None, env=None) -> dict:
    """The last lines of one brain's log: {"ok", "unit", "lines", ...}. `key` must be a row of THIS server's table."""
    row = next((t for t in table(home, runner, env) if t["key"] == key), None)
    unit = PREFIX + str(key)
    if row is None:
        return {"ok": False, "unit": unit, "lines": [], "error": "%r is not one of this install's brains" % unit}
    src = row["source"]
    if src is None:
        return {"ok": True, "unit": unit, "lines": [], "quiet": True, "note": row["why"]}
    n = max(1, min(int(n or LINES), 2000))
    if src["kind"] == "docker":
        argv = [src.get("program") or "docker", "logs", "--tail", str(n), src["name"]]
    else:
        argv = ["journalctl"] + (["--user"] if src["scope"] == "user" else []) + ["-u", src["unit"], "-n", str(n), "--no-pager", "--no-hostname"]
    rc, out = _run_short(argv, LOOK_TIMEOUT_S, runner)
    if rc != 0:
        return {"ok": False, "unit": unit, "lines": [], "error": "the log of %s could not be read now (%s)" % (row["label"], "timed out" if rc == 124 else "exit %s" % rc)}
    lines = [(x if len(x) <= LINE_CAP else x[:LINE_CAP] + " ... [%d more characters not shown]" % (len(x) - LINE_CAP)) for x in out.splitlines()]
    total = 0
    for k in range(len(lines) - 1, -1, -1):           # keep the newest lines that fit in one answer
        total += len(lines[k]) + 1
        if total > ANSWER_CAP:
            lines = ["[%d earlier lines are not shown: the answer is cut at %d KB]" % (k + 1, ANSWER_CAP // 1024)] + lines[k + 1:]
            break
    res = {"ok": True, "unit": unit, "lines": lines, "label": row["label"], "live": row["live"]}
    if locked(home, env):
        res["lines"] = ["Office with a document open: these lines show their shape, not their words."] + office_shape(lines)
        res["office"] = True
    elif not row["live"]:
        res["lines"] = ["%s is not running now; these are its last lines." % row["label"]] + lines
    return res
