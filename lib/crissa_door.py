"""THE DOOR: her speech has the card to itself (2026-12-03, foreman 02; plan share PLAN-20261203-super-agent-integration.md
section 4). Built DARK: nothing starts it unless CRISSA_DOOR=1, and nothing is pointed at it unless its owner points it.

Background work that wants her brain (a summary, a team bot's turn) does not go to her brain's own port. It goes to this
door, a small OpenAI-style proxy on loopback, which forwards a request ONLY while the state file says she is between
turns or paused, and CUTS every stream it carries the moment the state closes. Her own bridge never goes through it:
the door only ever holds back others.

THE STATE (one file, <state home>/door.json, {"open", "state", "why", "ts"}), written every STEP_S by the door's own
watcher from signals that already exist:
    on the air       the player's /v1/state on_air                                   closed
    her turn         the ear bridge's /health: speaking (he is talking) or dispatch_busy   closed
    grace            for GRACE_S after any of the above was last true                 closed
    listening        session open, all quiet                                          open
    paused           no session                                                       open
    unreadable       a signal that does not answer                                    closed (fail closed)
The proxy reads the file, not the signals: a file that is missing, unreadable or older than STALE_S is closed. So a
dead watcher shuts the door within STALE_S.

WHAT A CALLER SEES WHILE IT IS SHUT. HOLD (the default, CRISSA_DOOR_HOLD_S 900): the request waits, nothing reaches her
brain; a stream is read whole at the door before a byte goes back, so when her turn cuts it the door asks again from the
start once she is quiet, and the caller sees one clean answer late (SSE comments while it waits). Found 12-03: openmausbot
gives a job up as provider_error on a 503 within 4 s. PASS (CRISSA_DOOR_HOLD_S=0): a shut door answers 503 + Retry-After
at once, and a cut ends the stream the caller is reading with a door_closed error line.

Measured 12-03 on her brain, off the air: a stream whose connection is closed leaves the
card in 0.057 s median (0.067 worst); a short request right after it starts as fast as on a quiet card; one 2,000-token
background request did not slow her next first token (0.036 s against 0.036 warm).

Switches: CRISSA_DOOR=1 (start; default off), CRISSA_DOOR_GRACE_S (4), CRISSA_DOOR_HOLD_S (900), CRISSA_DOOR_UPSTREAM (default: her Connect url's
base; none = shut), CRISSA_DOOR_REPLAY_QUIET_S (20) and CRISSA_DOOR_REPLAY_MAX (3): the replay bound below; port `door` in
lib/crissa_ports. Every NOT ALLOWED, replay and give-up is one row in <home>/logs/door.jsonl.

12-03 REWORK of the request and reply shapes (Grok's review, findings 4, 5, 7, 11; foreman 02's lines 3c and 3e): the
team route /team/v1 is REBUILT, not filtered (only validated plain messages, the door's own three tool schemas, fixed
sampling, thinking off, a max_tokens cap; every other field dropped; not JSON = 400); a team reply that calls any other
tool ANYWHERE (any choice, a legacy function_call, a streamed delta, an error body) is refused and counted, and a reply
that is not JSON or not a 200 carries no upstream text back; every POST body is capped (CRISSA_DOOR_MAX_BYTES, 413
unread) and the plain route's max_tokens too (CRISSA_DOOR_MAX_TOKENS; the team's CRISSA_DOOR_TEAM_MAX_TOKENS); callers
held or carried at once are capped (CRISSA_DOOR_MAX_CALLERS, past it 503 at once); a caller that hung up while held is
never sent to her brain; one door per state file (an flock on door.json.lock; a second door refuses to start)."""
from __future__ import annotations

import fcntl
import http.client
import json
import os
import re
import select
import socket
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import crissa_home
import crissa_ports

STEP_S = 0.2
STALE_S = 2.0
OFF = ("0", "off", "false", "no", "")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_DOOR", "0")).strip().lower() not in OFF


def grace_s(env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get("CRISSA_DOOR_GRACE_S", "4")))
    except ValueError:
        return 4.0


def state_path(home: Path | None = None) -> Path:
    return (Path(home) if home else crissa_home.home()) / "door.json"


# ---- the decision (pure) -------------------------------------------------------------------------------------------
def decide(player: dict | None, hear: dict | None, busy_at: float, now: float, grace: float) -> tuple:
    """(open, state, why, busy_at). `player` = the player's /v1/state, `hear` = the bridge's /health; None = did not
    answer. busy_at = when she was last on the air or in her turn (carried between calls)."""
    if not isinstance(player, dict):
        return False, "unreadable", "the player does not answer", busy_at
    if not isinstance(hear, dict):
        return False, "unreadable", "the ear bridge does not answer", busy_at
    if player.get("on_air"):
        return False, "on_air", "she is on the air", now
    if hear.get("speaking"):
        return False, "her_turn", "he is speaking to her", now
    if hear.get("dispatch_busy"):
        return False, "her_turn", "her turn is being answered", now
    if busy_at and now - busy_at < grace:
        return False, "grace", "%.1f s after her last turn" % (now - busy_at), busy_at
    if hear.get("session_open"):
        return True, "listening", "listening, between turns", busy_at
    return True, "paused", "paused", busy_at


def write_state(path: Path, open_: bool, state: str, why: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    tmp = path.with_name("%s.%d.%d.tmp" % (path.name, os.getpid(), threading.get_ident()))   # one temp file per writer
    tmp.write_text(json.dumps({"open": bool(open_), "state": state, "why": why, "ts": now}), encoding="utf-8")
    tmp.replace(path)


def read_state(path: Path, now: float | None = None) -> tuple:
    """(open, why). Missing, unreadable or older than STALE_S = closed."""
    o, _state, why = read_state_full(path, now)
    return o, why


def read_state_full(path: Path, now: float | None = None) -> tuple:
    """(open, state, why): state is decide()'s word ('paused', 'listening', ...), or 'stale' when the file says nothing
    true. Missing, unreadable or older than STALE_S = closed."""
    now = time.time() if now is None else now
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "stale", "no door state (fail closed)"
    if not isinstance(d, dict):
        return False, "stale", "a bad door state (fail closed)"
    age = now - float(d.get("ts") or 0.0)
    if age > STALE_S or age < -1.0:
        return False, "stale", "the door state is %.1f s old (fail closed)" % age
    return bool(d.get("open")), str(d.get("state") or ""), str(d.get("why") or "")


# ---- the watcher -------------------------------------------------------------------------------------------------------
def _get(url: str, timeout: float = 0.4):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception:  # noqa: BLE001 - did not answer = None (fail closed)
        return None


class Watcher:
    def __init__(self, path: Path, player_url: str, hear_url: str, on_close=None, grace: float | None = None,
                 get=_get, log=print):
        self.path, self.player_url, self.hear_url = path, player_url, hear_url
        self.on_close, self.get, self.log = on_close, get, log
        self.grace = grace_s() if grace is None else grace
        self.busy_at = 0.0
        self.open = False
        self.stop = threading.Event()

    def step(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        o, st, why, self.busy_at = decide(self.get(self.player_url), self.get(self.hear_url), self.busy_at, now,
                                          self.grace)
        write_state(self.path, o, st, why, now)
        if o != self.open:
            self.log("door: %s - %s" % ("open" if o else "closed", why))
            if not o and self.on_close:
                self.on_close(why)
        self.open = o
        return o

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                self.step()
            except Exception as e:  # noqa: BLE001 - a failed step leaves the file to go stale: closed
                self.log("door: watcher step failed (%s)" % type(e).__name__)
            self.stop.wait(STEP_S)


# ---- the proxy ---------------------------------------------------------------------------------------------------------
def upstream(env=None, home: Path | None = None) -> tuple:
    """(host, port, base path) of her brain (CRISSA_DOOR_UPSTREAM, else her Connect url in agent.json), or None."""
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_DOOR_UPSTREAM") or "").strip()
    if not raw:
        try:
            raw = str(json.loads((Path(home) if home else crissa_home.home()).joinpath("agent.json")
                                 .read_text(encoding="utf-8")).get("url") or "")
        except (OSError, ValueError, AttributeError):
            raw = ""
    if not raw:
        return None                              # no brain named: the door stays shut (it never guesses an address)
    u = urllib.parse.urlparse(raw)
    if not u.hostname:
        return None
    return u.hostname, u.port or (443 if u.scheme == "https" else 80), (u.path or "").rstrip("/")


def upstream_path(path: str, base: str) -> str:
    """/v1/... on the door -> <her url's base>/... upstream (her url is usually .../v1, so most paths pass as they are)."""
    if base and path.startswith("/v1/"):
        return base + path[3:]
    return path


def thinking_off(body: bytes) -> bytes:
    """A chat request that does not say: thinking OFF (her server's default is on; a background job that wants thinking
    asks for it by chat_template_kwargs.enable_thinking). Anything else passes byte for byte."""
    if not body:
        return body
    try:
        d = json.loads(body)
    except ValueError:
        return body
    if not isinstance(d, dict) or "messages" not in d:
        return body
    kw = d.get("chat_template_kwargs")
    if isinstance(kw, dict) and "enable_thinking" in kw:
        return body
    d["chat_template_kwargs"] = dict(kw or {}, enable_thinking=False)
    return json.dumps(d).encode()


# A CALLER'S ROUTE (12-03): /team/v1/... is her team's backend. Her brain is offered ONLY the tools a team needs to hand
# work between its own bots; anything else its backend lists (data loaders, pages, sharing, mail, sign-ins, a person's
# answer) never reaches her brain, and a reply that calls a tool outside the list anyway is replaced by a refusal. So the
# bots hold no file, shell, browser or outside tool through her brain: their words come back as the job's result only.
ROUTES = {"team": ("agents_coordinate_bots", "agents_list_bots", "agents_tool_result_read")}
REFUSED_TOOL = "NOT ALLOWED: the tool %s is not offered to this job. Answer in words from what you already have."


def route_of(path: str):
    """('team', '/v1/...') for /team/v1/...; ('', path) for anything else."""
    for name in ROUTES:
        if path.startswith("/%s/" % name):
            return name, path[len(name) + 1:]
    return "", path


def limit_tools(body: bytes, allow) -> bytes:
    """Keep only the allowed tools of a chat request (none left: no tools, no tool_choice)."""
    try:
        d = json.loads(body or b"{}")
    except ValueError:
        return body
    if not isinstance(d, dict) or "tools" not in d:
        return body
    keep = [x for x in d.get("tools") or [] if (((x or {}).get("function") or {}).get("name") or (x or {}).get("name")) in allow]
    if keep:
        d["tools"] = keep
    else:
        d.pop("tools", None)
        d.pop("tool_choice", None)
    return json.dumps(d).encode()


def _call_names(o, out: list, key: str = "") -> None:
    """Every tool name a parsed reply calls, wherever it sits: any choice (not only choices[0]), message.tool_calls,
    a streamed delta's tool_calls, a legacy function_call, a bare {name, arguments} at any level, an error body."""
    if isinstance(o, dict):
        n = o.get("name")
        if isinstance(n, str) and n and (key in ("function", "function_call") or "arguments" in o):
            out.append(n)
        for k, v in o.items():
            _call_names(v, out, k)
    elif isinstance(o, list):
        for x in o:
            _call_names(x, out, key)


def _scan(raw: bytes, ctype: str) -> tuple:
    """(names, parsed): the tool names a reply calls, and False when any part of it is not JSON (a whole answer, or a
    data: line of a read SSE stream other than [DONE])."""
    names: list = []
    if "text/event-stream" in ctype:
        ok = True
        for ln in raw.splitlines():
            if not ln.startswith(b"data:"):
                continue
            data = ln[5:].strip()
            if not data or data == b"[DONE]":
                continue
            try:
                _call_names(json.loads(data), names)
            except ValueError:
                ok = False
        return names, ok
    try:
        _call_names(json.loads(raw), names)
    except ValueError:
        return names, False
    return names, True


def called_tools(raw: bytes, ctype: str) -> list:
    """The tool names a reply calls (a whole JSON answer or a read SSE stream), anywhere in it."""
    return _scan(raw, ctype)[0]


def refusal(names, ctype: str) -> bytes:
    text = REFUSED_TOOL % ", ".join(sorted(set(n for n in names if n)))
    if "text/event-stream" in ctype:
        out = [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": text}}]},
               {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
        return b"".join(b"data: " + json.dumps(o).encode() + b"\n\n" for o in out) + b"data: [DONE]\n\n"
    return json.dumps({"object": "chat.completion", "choices": [{"index": 0, "finish_reason": "stop",
                       "message": {"role": "assistant", "content": text}}]}).encode()


def _err(status: int, kind: str, message: str) -> tuple:
    return status, "application/json", json.dumps({"error": {"type": kind, "message": message}}).encode()


def team_reply(status: int, ctype: str, raw: bytes, allow) -> tuple:
    """(status, content type, bytes, bad names) a team caller may see (12-03, Grok's finding 5). A reply that calls any
    tool outside `allow`, anywhere, is replaced by the NOT ALLOWED refusal; a reply that is not JSON, or is not a 200,
    carries no upstream text back to the bots (a fixed error line in its place)."""
    names, parsed = _scan(raw, ctype)
    bad = [n for n in names if n not in allow]
    if status != 200:
        return _err(status, "upstream", "her brain answered %d" % status) + (bad,)
    if not parsed:
        return _err(502, "upstream", "her brain's answer could not be read") + (bad,)
    if bad:
        return 200, ctype, refusal(bad, ctype), bad
    return status, ctype, raw, bad


# THE CAPS (12-03, Grok's findings 4 and 7; foreman 02's lines 3c and 3e). Each takes an env override.
#   MAX_BYTES 128 KiB: the most a request body may hold, on every route; larger is answered 413 and never read. Her own
#     spoken requests are about 11 KB each (her request recorder, 12-03: 13 records, 140 KB); a team job's ask is at most
#     4,000 characters and a bot's turn with a few hand-off results stays far under. 128 KiB is about 32k tokens: one
#     prefill the size of a quarter of her context, not the whole of it.
#   TEAM_MAX_TOKENS 1024: a team reply's ceiling. A job's answer is asked for in at most 1,500 characters (about 400
#     tokens) and a hand-off message fits; past 1,024 a bot is running away, and 1,024 tokens is about 8 s of her card.
#   MAX_TOKENS 4096: the plain /v1 route's ceiling (her own reading budget is 4,096); a smaller ask stands.
#   MAX_CALLERS 16: requests the door holds or carries at once; past it a caller is answered 503 at once. Two team jobs
#     of a lead and up to four helpers each is 10; the rest is room for a summary or two.
MAX_BYTES_ENV, MAX_BYTES = "CRISSA_DOOR_MAX_BYTES", 131072
MAX_TOKENS_ENV, MAX_TOKENS = "CRISSA_DOOR_MAX_TOKENS", 4096
TEAM_MAX_TOKENS_ENV, TEAM_MAX_TOKENS = "CRISSA_DOOR_TEAM_MAX_TOKENS", 1024
MAX_CALLERS_ENV, MAX_CALLERS = "CRISSA_DOOR_MAX_CALLERS", 16
# Fixed sampling for the team: her own replies run at 0.35; work for the team a little steadier. Not the caller's.
TEAM_TEMPERATURE, TEAM_TOP_P = 0.3, 0.9
TEAM_MESSAGES_MAX = 200     # messages in one team request (a bot's whole run is far fewer)
_MODEL_OK = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")

# THE THREE SCHEMAS (12-03, finding 4): the team's tools are the door's own, not the caller's objects (a caller's
# description or parameters never reach her brain). Shapes from openmausbot 0.1.187's own, cut to words only: no files
# (coordinate_bots' attachments), no other room (group_id), no working folder.
TEAM_TOOLS = [
    {"type": "function", "function": {
        "name": "agents_coordinate_bots",
        "description": ("Hand work on: ask 1-4 teammates (names or ids from agents_list_bots) a question or give them "
                        "concrete work in words. They see only what you send. Results come back to you."),
        "parameters": {"type": "object", "additionalProperties": False, "properties": {
            "bot_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4, "uniqueItems": True},
            "message": {"type": "string", "minLength": 1, "maxLength": 4000},
            "reason": {"type": "string", "maxLength": 200},
            "done_when": {"type": "string", "maxLength": 1000},
            "thread": {"type": "string", "description": "standing (default), new, or a thread id"},
            "title": {"type": "string", "maxLength": 80},
            "rework": {"type": "boolean"},
            "consult": {"type": "boolean"},
            "answers": {"type": "string"}},
            "required": ["bot_ids", "message"]}}},
    {"type": "function", "function": {
        "name": "agents_list_bots",
        "description": "List the teammates you can ask, with their ids.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {
        "name": "agents_tool_result_read",
        "description": "Read more of a long hand-off result by its saved id and offset.",
        "parameters": {"type": "object", "additionalProperties": False, "properties": {
            "id": {"type": "string"}, "offset": {"type": "integer", "minimum": 0}}, "required": ["id"]}}},
]


def max_bytes(env=None) -> int:
    return _num(env, MAX_BYTES_ENV, MAX_BYTES, int)


def plain_max_tokens(env=None) -> int:
    return _num(env, MAX_TOKENS_ENV, MAX_TOKENS, int)


def team_max_tokens(env=None) -> int:
    return _num(env, TEAM_MAX_TOKENS_ENV, TEAM_MAX_TOKENS, int)


def max_callers(env=None) -> int:
    return _num(env, MAX_CALLERS_ENV, MAX_CALLERS, int)


class Refused(ValueError):
    """A request the door will not forward: (status, why)."""

    def __init__(self, status: int, why: str):
        super().__init__(why)
        self.status, self.why = status, why


def _text(content) -> str:
    """A message's content as one string: a string, or a list of text parts. Anything else is refused."""
    if isinstance(content, str):
        return content
    if isinstance(content, list) and all(isinstance(p, dict) and p.get("type") == "text"
                                         and isinstance(p.get("text"), str) for p in content):
        return "".join(p["text"] for p in content)
    raise Refused(400, "a message's content is not plain text")


def _team_message(m, allow) -> dict:
    if not isinstance(m, dict):
        raise Refused(400, "a message is not an object")
    role = m.get("role")
    if role in ("system", "user"):
        return {"role": role, "content": _text(m.get("content"))}
    if role == "tool":
        tid = m.get("tool_call_id")
        if not isinstance(tid, str) or not tid:
            raise Refused(400, "a tool message has no tool_call_id")
        return {"role": "tool", "tool_call_id": tid, "content": _text(m.get("content"))}
    if role == "assistant":
        out = {"role": "assistant", "content": None if m.get("content") is None else _text(m.get("content"))}
        calls = m.get("tool_calls")
        if calls is not None:
            if not isinstance(calls, list):
                raise Refused(400, "tool_calls is not a list")
            kept = []
            for tc in calls:
                f = tc.get("function") if isinstance(tc, dict) else None
                if not isinstance(f, dict) or f.get("name") not in allow or not isinstance(f.get("arguments"), str) \
                        or not isinstance(tc.get("id"), str):
                    raise Refused(400, "an earlier call names a tool this route does not offer")
                kept.append({"id": tc["id"], "type": "function",
                             "function": {"name": f["name"], "arguments": f["arguments"]}})
            if kept:
                out["tool_calls"] = kept
        if out["content"] is None and "tool_calls" not in out:
            raise Refused(400, "an assistant message with nothing in it")
        return out
    raise Refused(400, "a message role this route does not take")


def rebuild_team(body: bytes, allow, env=None) -> bytes:
    """A NEW upstream body for /team/v1/chat/completions (12-03, Grok's finding 4): only the messages (validated), the
    door's own three tool schemas, fixed sampling, thinking off, a max_tokens cap, the caller's stream flag and model
    name. Every other field (functions, function_call, response_format, tool_choice, logit_bias, n, ...) is dropped.
    Not JSON, or not plain messages = Refused(400), never forwarded."""
    try:
        d = json.loads(body)
    except ValueError:
        raise Refused(400, "the body is not JSON") from None
    if not isinstance(d, dict):
        raise Refused(400, "the body is not a JSON object")
    msgs = d.get("messages")
    if not isinstance(msgs, list) or not msgs or len(msgs) > TEAM_MESSAGES_MAX:
        raise Refused(400, "messages must be a list of 1-%d messages" % TEAM_MESSAGES_MAX)
    cap = team_max_tokens(env)
    asked = d.get("max_tokens")
    out = {}
    if isinstance(d.get("model"), str) and _MODEL_OK.match(d["model"]):
        out["model"] = d["model"]
    out.update({
        "messages": [_team_message(m, allow) for m in msgs],
        "tools": [t for t in TEAM_TOOLS if t["function"]["name"] in allow],
        "tool_choice": "auto",
        "temperature": TEAM_TEMPERATURE,
        "top_p": TEAM_TOP_P,
        "max_tokens": min(asked, cap) if isinstance(asked, int) and not isinstance(asked, bool) and asked > 0 else cap,
        "chat_template_kwargs": {"enable_thinking": False},
        "stream": d.get("stream") is True,
    })
    return json.dumps(out).encode()


def cap_plain(body: bytes, env=None) -> bytes:
    """The plain /v1 route (12-03): a POST body must be a JSON object; its max_tokens / max_completion_tokens are held
    to the cap (none asked = the cap). Everything else is as before (thinking_off decides thinking)."""
    try:
        d = json.loads(body)
    except ValueError:
        raise Refused(400, "the body is not JSON") from None
    if not isinstance(d, dict):
        raise Refused(400, "the body is not a JSON object")
    cap = plain_max_tokens(env)
    for k in ("max_tokens", "max_completion_tokens"):
        v = d.get(k)
        if k in d and not (isinstance(v, int) and not isinstance(v, bool) and 0 < v <= cap):
            d[k] = cap
    if "max_tokens" not in d and "max_completion_tokens" not in d:
        d["max_tokens"] = cap
    return json.dumps(d).encode()


def shape(route: str, up_path: str, command: str, body: bytes, env=None) -> bytes:
    """What goes upstream for one request, or Refused. A route (the team) takes only POST chat/completions (rebuilt)
    and GET models; the plain route keeps its paths, with its POST bodies capped."""
    if route:
        if command == "GET" and up_path.split("?")[0] == "/v1/models" and not body:
            return b""
        if command != "POST" or up_path.split("?")[0] != "/v1/chat/completions":
            raise Refused(404, "this route takes chat/completions only")
        return rebuild_team(body, ROUTES[route], env)
    if command == "POST" or body:
        return cap_plain(body, env)
    return body


def single_instance(path: Path):
    """One door per state file (12-03, Grok's finding 11): an exclusive lock on <state>.lock beside door.json, held for
    the door's life (the open file is returned; closing it, or the process ending, frees it). None = another door holds
    it."""
    lock = path.with_name(path.name + ".lock")
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        f = open(lock, "a+")
    except OSError:
        return None
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


HOLD_ENV = "CRISSA_DOOR_HOLD_S"
HOLD_S = 900.0              # how long a background request may wait for her turn to end (0 = refuse at once)
REDO_MAX = 20               # asks of her brain for one request, at most (a safety stop under the replay cap)
PING_S = 5.0                # an SSE comment to a waiting stream this often
# THE REPLAY BOUND (12-03, Grok's review fix 2, foreman 02's ruling for 24): a request the door CUT is not asked again
# the moment the door reopens (the 4 s grace ends while he may still be in the middle of an exchange, and a replay is a
# whole re-prefill on her card). It is asked again only when she is PAUSED (no session), or once the door has stayed open
# for REPLAY_QUIET_S without a break (the grace + this = a quiet gap of 24 s after her last turn: past a person's normal
# pause before answering her). One request is asked again at most REPLAY_MAX times; past that the caller gets the
# door_closed error and its job fails cleanly instead of re-prefilling all day.
REPLAY_QUIET_ENV, REPLAY_QUIET_S = "CRISSA_DOOR_REPLAY_QUIET_S", 20.0
REPLAY_MAX_ENV, REPLAY_MAX = "CRISSA_DOOR_REPLAY_MAX", 3


def _num(env, key, default, cast=float):
    e = os.environ if env is None else env
    try:
        return max(0, cast(e.get(key, default)))
    except (TypeError, ValueError):
        return default


def replay_quiet_default(env=None) -> float:
    return _num(env, REPLAY_QUIET_ENV, REPLAY_QUIET_S)


def replay_max_default(env=None) -> int:
    return _num(env, REPLAY_MAX_ENV, REPLAY_MAX, int)


def hold_default(env=None) -> float:
    e = os.environ if env is None else env
    try:
        return max(0.0, float(e.get(HOLD_ENV, HOLD_S)))
    except (TypeError, ValueError):
        return HOLD_S


class Door:
    """The proxy's shared state: the streams it carries, cut together when the door closes."""

    def __init__(self, path: Path, up: tuple, log=print, hold_s: float | None = None, events: Path | None = None):
        self.path, self.up, self.log = path, up, log
        self.hold_s = hold_default() if hold_s is None else float(hold_s)
        self.replay_quiet_s = replay_quiet_default()
        self.replay_max = replay_max_default()
        self.events = events            # <home>/logs/door.jsonl: one row per refusal, replay and give-up (None = none)
        self.lock = threading.Lock()
        self.live: set = set()
        self.cut_n = 0
        self.counts = {"held": 0, "redone": 0, "refused": 0, "tool_refused": 0, "replay_capped": 0}
        self.max_callers = max_callers()   # 12-03 (finding 7): requests held or carried at once; past it 503 at once
        self.callers = 0

    def enter(self) -> bool:
        """One more caller held or carried, or False past max_callers (it is answered 503 at once, never held)."""
        with self.lock:
            if self.callers >= self.max_callers:
                self.counts["busy"] = self.counts.get("busy", 0) + 1
                return False
            self.callers += 1
            return True

    def leave(self) -> None:
        with self.lock:
            self.callers = max(0, self.callers - 1)

    def event(self, kind: str, **kw) -> None:
        """One json row with a unix time, so a NOT ALLOWED or a replay can be read against her speech afterwards."""
        if self.events is None:
            return
        try:
            self.events.parent.mkdir(parents=True, exist_ok=True)
            with self.lock, open(self.events, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict({"ts": round(time.time(), 3), "event": kind}, **kw)) + "\n")
        except OSError:
            pass

    def count(self, k: str) -> None:
        with self.lock:
            self.counts[k] = self.counts.get(k, 0) + 1

    def cut_all(self, why: str) -> int:
        with self.lock:
            live, self.live = list(self.live), set()
        for conn in live:
            try:
                conn.sock and conn.sock.shutdown(2)
            except OSError:
                pass
            try:
                conn.close()
            except OSError:
                pass
        if live:
            self.cut_n += len(live)
            self.log("door: cut %d stream%s - %s" % (len(live), "" if len(live) == 1 else "s", why))
        return len(live)


def _one_question(host: str, port: int) -> str:
    """Build 31: the one outbound question (lib/crissa_egress.refusal) for the brain this door fronts: "" = go (a brain on
    this computer or this network always goes); else the plain sentence, and the ask is answered 503 with it. Opens nothing."""
    import crissa_egress  # noqa: PLC0415
    return crissa_egress.refusal("http://%s:%d" % (host, int(port)), "the chat service behind the door")


def handler_for(door: Door):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):  # noqa: D401 - quiet
            return

        def _json(self, code: int, body: dict, retry: bool = False) -> None:
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if retry:
                self.send_header("Retry-After", "2")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):  # noqa: N802
            if self.path.split("?")[0] == "/door":
                o, why = read_state(door.path)
                return self._json(200, dict({"open": o, "why": why, "cut": door.cut_n, "carrying": len(door.live),
                                             "hold_s": door.hold_s, "replay_quiet_s": door.replay_quiet_s,
                                             "replay_max": door.replay_max}, **door.counts))
            return self._forward(b"")

        def do_POST(self):  # noqa: N802
            # 12-03 (finding 4): a body past the byte cap is answered 413 and never read; a length that is not a
            # number is 400. The connection is closed after either, so an unread body cannot be taken for a request.
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > max_bytes():
                self.close_connection = True
                door.count("refused")
                return self._json(413 if n > 0 else 400, {"error": {"type": "too_large" if n > 0 else "bad_request",
                                  "message": "a request body is at most %d bytes" % max_bytes()}})
            return self._forward(self.rfile.read(n) if n > 0 else b"")

        def _gone(self) -> bool:
            """The caller hung up (12-03, finding 7): its socket reads end-of-file. A pipelined next request is data,
            not a hang-up."""
            try:
                r, _w, _x = select.select([self.connection], [], [], 0)
                if not r:
                    return False
                return self.connection.recv(1, socket.MSG_PEEK) == b""
            except (OSError, ValueError):
                return True

        def _open(self):
            o, _state, why = self._open_full()
            return o, why

        def _open_full(self):
            o, state, why = read_state_full(door.path)
            if o and door.up is None:
                o, why = False, "no brain is named (CRISSA_DOOR_UPSTREAM or her Connect url)"
            return o, state, why

        def _forward(self, body: bytes):
            self.route, self.up_path = route_of(self.path)
            try:                                         # 12-03 (finding 4): the team route REBUILT, /v1 capped,
                body = shape(self.route, self.up_path, self.command, body)   # anything not JSON refused
            except Refused as e:
                door.count("refused")
                return self._json(e.status, {"error": {"type": "bad_request", "message": e.why}})
            body = thinking_off(body)
            if not door.enter():                         # 12-03 (finding 7): past the cap, at once
                return self._json(503, {"error": {"type": "door_busy", "message": "the door holds %d requests "
                                                  "already" % door.max_callers}}, retry=True)
            try:
                if self.route:
                    return self._held(body)              # a route's reply is read whole, so it can be checked
                if door.hold_s <= 0:
                    return self._pass(body)
                return self._held(body)
            finally:
                door.leave()

        # ---- HOLD (the default): a background caller never sees her turn ---------------------------------------------
        # 12-03: openmausbot's engine gives a job up as provider_error on a 503 within 4 s, so a refusing door would fail
        # every job filed while she talks. Held: a request waits while the door is shut; a stream is read WHOLE here
        # before a byte goes back, so a cut (the stream to her brain closed at once, as before) is answered by asking
        # again from the start once the door reopens. The caller gets SSE comment lines while it waits. Past
        # CRISSA_DOOR_HOLD_S, or REDO_MAX tries, it gets the door_closed error.
        def _held(self, body: bytes):
            try:
                streamed = bool(json.loads(body or b"{}").get("stream"))
            except (ValueError, AttributeError):
                streamed = False
            deadline = time.time() + door.hold_s
            sse_open, waited, last_ping, tries = False, False, 0.0, 0
            cuts, open_since = 0, None
            while True:
                o, state, why = self._open_full()
                wait = not o
                if o and cuts and state != "paused":     # the replay bound: after a cut, Paused or a long quiet only
                    open_since = open_since or time.time()
                    wait = time.time() - open_since < door.replay_quiet_s
                    why = "a cut request waits %.0f s of quiet before it is asked again" % door.replay_quiet_s
                elif not o:
                    open_since = None
                if wait:
                    if self._gone():                     # 12-03 (finding 7): it hung up while held: let it go
                        door.count("gone")
                        return None
                    if time.time() >= deadline or tries >= REDO_MAX:
                        door.event("gave_up", route=self.route or "", why=why, cuts=cuts)
                        return self._give_up(why, sse_open)
                    if not waited:
                        waited = True
                        door.count("held")
                    if streamed and time.time() - last_ping >= PING_S:
                        try:
                            if not sse_open:
                                self._sse_head(200)
                                sse_open = True
                            self.wfile.write(b": waiting for her turn to end\n\n")
                            self.wfile.flush()
                        except OSError:
                            return None                  # the caller went away
                        last_ping = time.time()
                    time.sleep(0.2)
                    continue
                if self._gone():                         # 12-03 (finding 7): never ask her brain for nobody
                    door.count("gone")
                    return None
                if cuts:
                    door.event("replay", route=self.route or "", n=cuts, state=state)
                tries += 1
                got = self._once(body)
                if got is None:                          # cut under the read: wait (bounded) and ask again
                    cuts += 1
                    open_since = None
                    if cuts > door.replay_max:
                        door.count("replay_capped")
                        why = "cut %d times; a request is asked again at most %d times" % (cuts, door.replay_max)
                        door.event("gave_up", route=self.route or "", why=why, cuts=cuts)
                        return self._give_up(why, sse_open)
                    door.count("redone")
                    continue
                status, ctype, raw = got
                if self.route:                           # 12-03 (finding 5): checked everywhere, any status
                    status, ctype, raw, bad = team_reply(status, ctype, raw, ROUTES[self.route])
                    if bad:
                        door.count("tool_refused")
                        door.log("door: %s asked for %s: refused" % (self.route, ", ".join(sorted(set(bad)))))
                        door.event("not_allowed", route=self.route, tools=sorted(set(bad)))
                    if sse_open and "text/event-stream" not in ctype:
                        raw = b"data: " + raw + b"\n\n"     # its stream head already went out while it waited
                try:
                    if sse_open:
                        self.wfile.write(raw)            # its head went out while it waited
                    elif "text/event-stream" in ctype:
                        self._sse_head(status)
                        self.wfile.write(raw)
                    else:
                        self.send_response(status)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Length", str(len(raw)))
                        self.end_headers()
                        self.wfile.write(raw)
                    self.wfile.flush()
                except OSError:
                    pass
                if sse_open or "text/event-stream" in ctype:
                    self.close_connection = True
                return None

        def _once(self, body: bytes):
            """One whole ask of her brain: (status, content type, bytes), or None when the door cut it."""
            host, port, base = door.up
            _no = _one_question(host, port)             # build 31: the one outbound question for the brain behind the door
            if _no:
                return 503, "application/json", json.dumps({"error": {"type": "outside_refused", "message": _no}}).encode()
            conn = http.client.HTTPConnection(host, port, timeout=300)
            with door.lock:
                door.live.add(conn)
            try:
                hdrs = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "authorization", "accept")}
                conn.request(self.command, upstream_path(self.up_path, base), body or None, hdrs)
                r = conn.getresponse()
                ctype = r.getheader("Content-Type") or "application/json"
                if "text/event-stream" in ctype:
                    buf = []
                    while True:
                        ln = r.readline()
                        if not ln:
                            break
                        buf.append(ln)
                    raw = b"".join(buf)
                else:
                    raw = r.read()
                if conn not in door.live:
                    return None
                return r.status, ctype, raw
            except (OSError, http.client.HTTPException, ValueError, AttributeError) as e:
                if conn not in door.live:
                    return None
                msg = json.dumps({"error": {"type": "upstream", "message": str(e)[:200]}}).encode()
                return 502, "application/json", msg
            finally:
                with door.lock:
                    door.live.discard(conn)
                try:
                    conn.close()
                except OSError:
                    pass

        def _sse_head(self, status: int) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

        def _give_up(self, why: str, sse_open: bool):
            door.count("refused")
            err = {"error": {"type": "door_closed", "message": "her speech has the card: " + why}}
            try:
                if sse_open:
                    self.wfile.write(b"data: " + json.dumps(err).encode() + b"\n\n")
                    self.close_connection = True
                else:
                    self._json(503, err, retry=True)
            except OSError:
                pass
            return None

        # ---- PASS (CRISSA_DOOR_HOLD_S=0): refuse while shut, stream as it comes, a cut ends the stream ---------------
        def _pass(self, body: bytes):
            o, why = self._open()
            if not o:
                door.count("refused")
                return self._json(503, {"error": {"type": "door_closed", "message": "her speech has the card: " + why}},
                                  retry=True)
            host, port, base = door.up
            path = upstream_path(self.path, base)
            _no = _one_question(host, port)             # build 31: the one outbound question for the brain behind the door
            if _no:
                return self._json(503, {"error": {"type": "outside_refused", "message": _no}})
            conn = http.client.HTTPConnection(host, port, timeout=300)
            with door.lock:
                door.live.add(conn)
            try:
                hdrs = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "authorization", "accept")}
                conn.request(self.command, path, body or None, hdrs)
                r = conn.getresponse()
                stream = "text/event-stream" in (r.getheader("Content-Type") or "")
                self.send_response(r.status)
                self.send_header("Content-Type", r.getheader("Content-Type") or "application/json")
                if stream:
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    while True:
                        try:
                            ln = r.readline()         # decoded (chunked); b"" at the response's end
                        except (OSError, ValueError, AttributeError, http.client.HTTPException):
                            ln = b""                  # the door closed this connection under the read: a cut
                        if not ln:
                            break
                        self.wfile.write(ln)
                        self.wfile.flush()
                    if conn not in door.live:        # cut: say why, then close
                        self.wfile.write(b'data: {"error": {"type": "door_closed", "message": "cut: her turn"}}\n\n')
                    self.close_connection = True
                else:
                    raw = r.read()
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
            except (OSError, http.client.HTTPException, ValueError) as e:
                cut = conn not in door.live
                try:
                    self._json(503, {"error": {"type": "door_closed" if cut else "upstream",
                                               "message": "cut: her turn" if cut else str(e)[:200]}})
                except OSError:
                    pass
                self.close_connection = True
            finally:
                with door.lock:
                    door.live.discard(conn)
                try:
                    conn.close()
                except OSError:
                    pass
    return H


def serve(port: int | None = None, home: Path | None = None, log=print, env=None):
    """Start the watcher and the proxy (blocks). Returns 0 at once with a log line when the switch is off."""
    if not on(env):
        log("door: off (CRISSA_DOOR=1 to start)")
        return 0
    path = state_path(home)
    held = single_instance(path)                 # 12-03 (finding 11): one door per state file
    if held is None:
        log("door: another door holds %s; not starting a second" % path.name)
        return 1
    door = Door(path, upstream(env, home), log=log, events=path.parent / "logs" / "door.jsonl")
    w = Watcher(path, crissa_ports.url("player", env) + "/v1/state", crissa_ports.url("bridge", env) + "/health",
                on_close=door.cut_all, log=log)
    threading.Thread(target=w.run, daemon=True, name="door-watch").start()
    p = crissa_ports.port("door", env) if port is None else port
    srv = ThreadingHTTPServer((crissa_ports.HOST, p), handler_for(door))
    log("door: on 127.0.0.1:%d -> %s (grace %.1f s, %s)" % (
        p, "%s:%d%s" % door.up if door.up else "no brain named: shut", w.grace,
        "hold %.0f s" % door.hold_s if door.hold_s > 0 else "refuse while shut"))
    try:
        srv.serve_forever()
    finally:
        w.stop.set()
        door.cut_all("the door is stopping")
        held.close()
    return 0
