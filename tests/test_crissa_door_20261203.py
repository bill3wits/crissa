"""THE DOOR (lib/crissa_door.py, dark: CRISSA_DOOR=1; foreman 02, 2026-12-03): background requests reach her brain
only while she is between turns or paused; every stream it carries is cut the moment that closes; a missing or stale
state is closed. A stub brain on a free loopback port; no model, no player, no sound."""
from __future__ import annotations

import http.client
import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import crissa_door as D  # noqa: E402

PLAYER_OFF = {"on_air": False}
_BAD = {"name": "data_data_load", "arguments": "{}"}
STUB_REPLIES = {      # 12-03 (Grok's finding 5): a bad call outside choices[0].message.tool_calls
    "choice1": {"choices": [{"index": 0, "message": {"content": "fine"}},
                            {"index": 1, "message": {"tool_calls": [{"id": "c", "type": "function", "function": _BAD}]}}]},
    "function_call": {"choices": [{"index": 0, "message": {"content": None, "function_call": _BAD}}]},
    "top": dict(_BAD),
    "error": {"error": {"message": "bad", "tool_calls": [{"function": _BAD}]}},
}
HEAR_OPEN = {"speaking": False, "dispatch_busy": False, "session_open": True}


# ---- the decision ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("player,hear,want", [
    ({"on_air": True}, HEAR_OPEN, (False, "on_air")),
    (PLAYER_OFF, dict(HEAR_OPEN, speaking=True), (False, "her_turn")),
    (PLAYER_OFF, dict(HEAR_OPEN, dispatch_busy=True), (False, "her_turn")),
    (PLAYER_OFF, HEAR_OPEN, (True, "listening")),
    (PLAYER_OFF, dict(HEAR_OPEN, session_open=False), (True, "paused")),
    (None, HEAR_OPEN, (False, "unreadable")),
    (PLAYER_OFF, None, (False, "unreadable")),
])
def test_the_states(player, hear, want):
    o, st, _why, _b = D.decide(player, hear, 0.0, 100.0, 4.0)
    assert (o, st) == want


def test_the_grace_after_her_turn():
    _o, _s, _w, busy = D.decide({"on_air": True}, HEAR_OPEN, 0.0, 100.0, 4.0)
    assert D.decide(PLAYER_OFF, HEAR_OPEN, busy, 102.0, 4.0)[:2] == (False, "grace")
    assert D.decide(PLAYER_OFF, HEAR_OPEN, busy, 104.5, 4.0)[:2] == (True, "listening")


def test_a_missing_or_stale_state_is_closed(tmp_path):
    p = tmp_path / "door.json"
    assert D.read_state(p)[0] is False                                      # missing
    D.write_state(p, True, "listening", "ok", now=100.0)
    assert D.read_state(p, now=101.0)[0] is True
    assert D.read_state(p, now=102.5)[0] is False                           # older than 2 s
    p.write_text("{not json")
    assert D.read_state(p)[0] is False


def test_the_door_is_dark_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_DOOR", raising=False)
    said = []
    assert D.serve(log=said.append) == 0 and "off" in said[0]


def test_thinking_is_off_unless_the_caller_asks():
    b = json.loads(D.thinking_off(json.dumps({"messages": []}).encode()))
    assert b["chat_template_kwargs"] == {"enable_thinking": False}
    asked = json.dumps({"messages": [], "chat_template_kwargs": {"enable_thinking": True}}).encode()
    assert D.thinking_off(asked) == asked
    assert D.thinking_off(b"not json") == b"not json"


def test_paths_reach_her_base():
    assert D.upstream_path("/v1/chat/completions", "/v1") == "/v1/chat/completions"
    assert D.upstream_path("/v1/chat/completions", "/api/v1") == "/api/v1/chat/completions"
    assert D.upstream_path("/v1/models", "") == "/v1/models"


# ---- the proxy against a stub brain ------------------------------------------------------------------------------------
def _free() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Brain:
    """A stub brain: /v1/chat/completions streams one chunk every 20 ms for `n` chunks, or answers whole."""

    def __init__(self):
        self.seen: list = []
        self.stopped_at: list = []
        brain = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                return

            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                brain.seen.append(body)
                for m in body.get("messages") or []:                    # 12-03: the team route is rebuilt, so a
                    c = m.get("content") if isinstance(m, dict) else None   # test's orders ride in a message
                    if isinstance(c, str) and c.startswith("STUB:"):
                        body = dict(body, **json.loads(c[5:]))
                mode = body.get("mode")
                if mode:                                                # 12-03: replies that hide a tool call
                    raw = json.dumps(STUB_REPLIES[mode]).encode()
                    self.send_response(500 if mode == "error" else 200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if body.get("call"):                                    # answers with one tool call
                    tc = [{"index": 0, "id": "c0", "type": "function",
                           "function": {"name": body["call"], "arguments": "{}"}}]
                    if body.get("stream"):
                        raw = (b"data: " + json.dumps({"choices": [{"index": 0, "delta": {"tool_calls": tc}}]}).encode()
                               + b"\n\ndata: [DONE]\n\n")
                        ctype = "text/event-stream"
                    else:
                        raw = json.dumps({"choices": [{"message": {"content": None, "tool_calls": tc}}]}).encode()
                        ctype = "application/json"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if not body.get("stream"):
                    raw = json.dumps({"choices": [{"message": {"content": "whole"}}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                try:
                    for i in range(int(body.get("n", 10))):
                        line = b'data: {"choices": [{"delta": {"content": "w%d "}}]}\n\n' % i
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(line), line))
                        self.wfile.flush()
                        time.sleep(0.02)
                    end = b"data: [DONE]\n\n"
                    self.wfile.write(b"%x\r\n%s\r\n0\r\n\r\n" % (len(end), end))
                except OSError:
                    brain.stopped_at.append(time.time())               # the door cut us
        self.port = _free()
        self.srv = ThreadingHTTPServer(("127.0.0.1", self.port), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture(params=[0.0])
def world(tmp_path, request):
    brain = Brain()
    path = tmp_path / "door.json"
    door = D.Door(path, ("127.0.0.1", brain.port, "/v1"), log=lambda s: None, hold_s=request.param)
    port = _free()
    srv = ThreadingHTTPServer(("127.0.0.1", port), D.handler_for(door))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"brain": brain, "door": door, "path": path, "port": port}
    srv.shutdown()
    brain.srv.shutdown()


def _post(port, body, path="/v1/chat/completions"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
    return c, c.getresponse()


def test_closed_refuses_with_503(world):
    D.write_state(world["path"], False, "on_air", "she is on the air")
    c, r = _post(world["port"], {"messages": [], "stream": False})
    body = json.loads(r.read())
    assert r.status == 503 and body["error"]["type"] == "door_closed" and r.getheader("Retry-After") == "2"
    assert world["brain"].seen == []                                          # nothing reached her brain


def test_open_forwards_whole_and_streamed(world):
    D.write_state(world["path"], True, "paused", "paused")
    c, r = _post(world["port"], {"messages": [], "stream": False})
    assert r.status == 200 and json.loads(r.read())["choices"][0]["message"]["content"] == "whole"
    D.write_state(world["path"], True, "paused", "paused")
    c, r = _post(world["port"], {"messages": [], "stream": True, "n": 5})
    text = r.read().decode()
    assert text.count("data: {") == 5 and "[DONE]" in text and "\r\n" not in text.replace("\n\n", "")
    assert world["brain"].seen[0]["chat_template_kwargs"] == {"enable_thinking": False}


def test_a_close_cuts_the_stream_it_carries(world):
    D.write_state(world["path"], True, "listening", "listening")
    c, r = _post(world["port"], {"messages": [], "stream": True, "n": 500})       # 10 s of chunks
    got = r.fp.readline()
    assert got
    t0 = time.time()
    assert world["door"].cut_all("he is speaking to her") == 1
    rest = r.read().decode(errors="replace")
    assert time.time() - t0 < 0.5
    assert "door_closed" in rest and rest.count("data: {\"choices") < 400
    deadline = time.time() + 2
    while not world["brain"].stopped_at and time.time() < deadline:
        time.sleep(0.02)
    assert world["brain"].stopped_at                                          # the brain saw its stream end


def test_the_watcher_writes_the_file_and_cuts_on_close(tmp_path):
    p = tmp_path / "door.json"
    answers = {"p": PLAYER_OFF, "h": HEAR_OPEN}
    cuts = []
    w = D.Watcher(p, "P", "H", on_close=cuts.append, grace=0.0,
                  get=lambda url: answers["p"] if url == "P" else answers["h"], log=lambda s: None)
    assert w.step(now=time.time()) is True and D.read_state(p)[0] is True
    answers["h"] = dict(HEAR_OPEN, speaking=True)
    assert w.step(now=time.time()) is False and cuts == ["he is speaking to her"]
    assert D.read_state(p)[0] is False


def test_no_brain_named_keeps_the_door_shut(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_DOOR_UPSTREAM", raising=False)
    assert D.upstream(env={}, home=tmp_path) is None
    (tmp_path / "agent.json").write_text(json.dumps({"url": "http://127.0.0.1:9/v1"}))
    assert D.upstream(env={}, home=tmp_path) == ("127.0.0.1", 9, "/v1")
    path = tmp_path / "door.json"
    door = D.Door(path, None, log=lambda s: None, hold_s=0)
    port = _free()
    srv = ThreadingHTTPServer(("127.0.0.1", port), D.handler_for(door))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        D.write_state(path, True, "paused", "paused")
        _c, r = _post(port, {"messages": []})
        assert r.status == 503 and "no brain is named" in json.loads(r.read())["error"]["message"]
    finally:
        srv.shutdown()


# ---- HOLD (the default): a background caller waits; a cut is asked again; the caller sees one clean answer -----------
HELD = pytest.mark.parametrize("world", [30.0], indirect=True)


def _keep(path, open_, stop, now=None):
    while not stop.is_set():
        D.write_state(path, open_["v"], "paused" if open_["v"] else "on_air", "test")
        time.sleep(0.1)


@pytest.fixture
def keeper(world):
    st = {"v": False}
    stop = threading.Event()
    threading.Thread(target=_keep, args=(world["path"], st, stop), daemon=True).start()
    yield st
    stop.set()


def test_hold_is_the_default(monkeypatch):
    monkeypatch.delenv("CRISSA_DOOR_HOLD_S", raising=False)
    assert D.hold_default() == 900.0
    assert D.hold_default({"CRISSA_DOOR_HOLD_S": "0"}) == 0.0
    assert D.hold_default({"CRISSA_DOOR_HOLD_S": "junk"}) == 900.0


@HELD
def test_a_held_request_waits_and_nothing_reaches_her_brain_meanwhile(world, keeper):
    out = {}

    def ask():
        out["c"], out["r"] = _post(world["port"], {"messages": [], "stream": False})
        out["body"] = out["r"].read()
    th = threading.Thread(target=ask)
    th.start()
    time.sleep(0.6)
    assert world["brain"].seen == [] and th.is_alive()                         # shut: waiting, her brain untouched
    keeper["v"] = True
    th.join(5)
    assert out["r"].status == 200 and json.loads(out["body"])["choices"][0]["message"]["content"] == "whole"
    assert len(world["brain"].seen) == 1


@HELD
def test_a_cut_stream_is_asked_again_and_the_caller_sees_one_clean_answer(world, keeper, monkeypatch):
    monkeypatch.setattr(D, "PING_S", 0.1)
    keeper["v"] = True
    out = {}

    def ask():
        out["c"], out["r"] = _post(world["port"], {"messages": [], "stream": True, "n": 120})    # 2.4 s of chunks
        # (12-03: 40 chunks = 0.8 s could end before the cut under a loaded machine; a cut must land mid-stream)
        out["body"] = out["r"].read().decode()
    th = threading.Thread(target=ask)
    th.start()
    deadline = time.time() + 3
    while not world["door"].live and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.2)
    keeper["v"] = False
    D.write_state(world["path"], False, "on_air", "test")                   # the watcher writes shut, then cuts
    assert world["door"].cut_all("he is speaking to her") == 1               # her card is freed at once
    time.sleep(0.5)
    assert len(world["brain"].seen) == 1                                      # shut: not asked again yet
    keeper["v"] = True
    th.join(10)
    body = out["body"]
    assert body.count('data: {"choices"') == 120 and body.count("[DONE]") == 1  # one whole answer, nothing twice
    assert "door_closed" not in body and ": waiting" in body
    assert len(world["brain"].seen) == 2 and world["door"].counts["redone"] == 1


@HELD
def test_past_the_hold_the_caller_gets_door_closed(world, keeper):
    world["door"].hold_s = 0.5
    c, r = _post(world["port"], {"messages": [], "stream": False})
    assert r.status == 503 and json.loads(r.read())["error"]["type"] == "door_closed"
    assert world["brain"].seen == [] and world["door"].counts["refused"] == 1


# ---- the team's route: only the tools a team needs reach her brain; any other call is refused --------------------------
def _tool(n):
    return {"type": "function", "function": {"name": n, "parameters": {}}}


def _stub(**orders):
    """A team request's messages that carry the stub brain's orders (12-03: the team route keeps only messages)."""
    return [{"role": "user", "content": "STUB:" + json.dumps(orders)}]


def test_the_team_route_and_its_tools():
    assert D.route_of("/team/v1/chat/completions") == ("team", "/v1/chat/completions")
    assert D.route_of("/v1/chat/completions") == ("", "/v1/chat/completions")
    body = json.dumps({"messages": [], "tools": [_tool("agents_coordinate_bots"), _tool("data_data_load"),
                                                 _tool("agents_message_person")], "tool_choice": "auto"}).encode()
    kept = json.loads(D.limit_tools(body, D.ROUTES["team"]))
    assert [x["function"]["name"] for x in kept["tools"]] == ["agents_coordinate_bots"]
    none = json.loads(D.limit_tools(json.dumps({"messages": [], "tools": [_tool("x")], "tool_choice": "auto"}).encode(),
                                    D.ROUTES["team"]))
    assert "tools" not in none and "tool_choice" not in none


@pytest.mark.parametrize("stream", [False, True])
def test_a_team_reply_calling_another_tool_is_refused(world, stream):
    D.write_state(world["path"], True, "paused", "paused")
    body = {"messages": _stub(call="data_data_load"), "stream": stream,
            "tools": [_tool("agents_coordinate_bots"), _tool("data_data_load")]}
    c, r = _post(world["port"], body, path="/team/v1/chat/completions")
    raw = r.read()
    assert r.status == 200
    # 12-03 (finding 4): the team's tools are the door's own three schemas, whatever the caller sent
    assert [x["function"]["name"] for x in world["brain"].seen[0]["tools"]] == list(D.ROUTES["team"])
    assert b"NOT ALLOWED: the tool data_data_load" in raw and b"tool_calls" not in raw
    assert world["door"].counts["tool_refused"] == 1


def test_a_team_reply_calling_a_team_tool_passes(world):
    D.write_state(world["path"], True, "paused", "paused")
    c, r = _post(world["port"], {"messages": _stub(call="agents_coordinate_bots"),
                                 "tools": [_tool("agents_coordinate_bots")]}, path="/team/v1/chat/completions")
    got = json.loads(r.read())
    assert got["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "agents_coordinate_bots"


# ---- the replay bound (12-03, Grok's fix 2): after a cut, ask again only when Paused or after a long quiet; capped -----
def _keep_state(path, st, stop):
    while not stop.is_set():
        D.write_state(path, st["open"], st["state"], "test")
        time.sleep(0.05)


@pytest.fixture
def kstate(world):
    st = {"open": True, "state": "listening"}
    stop = threading.Event()
    threading.Thread(target=_keep_state, args=(world["path"], st, stop), daemon=True).start()
    yield st
    stop.set()


def _cut_once(world, kstate):
    deadline = time.time() + 3
    while not world["door"].live and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)
    kstate.update(open=False, state="on_air")
    D.write_state(world["path"], False, "on_air", "test")
    assert world["door"].cut_all("he is speaking to her") == 1


def test_replay_bound_defaults(monkeypatch):
    monkeypatch.delenv("CRISSA_DOOR_REPLAY_QUIET_S", raising=False)
    monkeypatch.delenv("CRISSA_DOOR_REPLAY_MAX", raising=False)
    assert D.replay_quiet_default() == 20.0 and D.replay_max_default() == 3
    assert D.replay_quiet_default() > 4 * D.grace_s()               # well past the grace, not straight after it
    assert D.replay_max_default({"CRISSA_DOOR_REPLAY_MAX": "junk"}) == 3


@HELD
def test_a_cut_request_waits_for_a_long_quiet_while_she_is_listening(world, kstate, tmp_path):
    world["door"].replay_quiet_s = 1.2
    world["door"].events = tmp_path / "logs" / "door.jsonl"
    out = {}

    def ask():
        out["c"], out["r"] = _post(world["port"], {"messages": [], "stream": True, "n": 40})
        out["body"] = out["r"].read().decode()
    th = threading.Thread(target=ask)
    th.start()
    _cut_once(world, kstate)
    time.sleep(0.3)
    kstate.update(open=True, state="listening")                     # the grace is over: open, but she is in a session
    time.sleep(0.6)
    assert len(world["brain"].seen) == 1                             # not asked again straight after the grace
    kstate.update(open=False, state="on_air")                        # she speaks again: the quiet clock starts over
    time.sleep(0.4)
    kstate.update(open=True, state="listening")
    time.sleep(0.8)
    assert len(world["brain"].seen) == 1                             # 0.8 s of quiet < 1.2 s
    th.join(10)
    assert len(world["brain"].seen) == 2 and out["body"].count("[DONE]") == 1
    rows = [json.loads(x) for x in world["door"].events.read_text().splitlines()]
    assert [r["event"] for r in rows] == ["replay"] and rows[0]["n"] == 1


@HELD
def test_a_cut_request_is_asked_again_at_once_when_she_is_paused(world, kstate):
    world["door"].replay_quiet_s = 30.0
    out = {}

    def ask():
        out["c"], out["r"] = _post(world["port"], {"messages": [], "stream": True, "n": 40})
        out["body"] = out["r"].read().decode()
    th = threading.Thread(target=ask)
    th.start()
    _cut_once(world, kstate)
    time.sleep(0.3)
    kstate.update(open=True, state="paused")                         # no session: the replay goes now
    th.join(10)
    assert len(world["brain"].seen) == 2 and out["body"].count("[DONE]") == 1


@HELD
def test_replays_are_capped_and_the_caller_gets_door_closed(world, kstate, tmp_path):
    world["door"].replay_max = 1
    world["door"].events = tmp_path / "door.jsonl"
    out = {}

    def ask():
        out["c"], out["r"] = _post(world["port"], {"messages": [], "stream": True, "n": 200})
        out["body"] = out["r"].read().decode()
    th = threading.Thread(target=ask)
    th.start()
    _cut_once(world, kstate)
    kstate.update(open=True, state="paused")
    time.sleep(0.2)
    _cut_once(world, kstate)
    kstate.update(open=True, state="paused")
    th.join(10)
    assert len(world["brain"].seen) == 2                             # the first ask + one replay, never a third
    assert "door_closed" in out["body"] and world["door"].counts["replay_capped"] == 1
    ev = [json.loads(x)["event"] for x in world["door"].events.read_text().splitlines()]
    assert ev == ["replay", "gave_up"]


@HELD
def test_a_stale_state_keeps_the_door_shut(world):
    D.write_state(world["path"], True, "listening", "ok", now=time.time() - 30)   # a bridge restart: nobody writes it
    world["door"].hold_s = 0.6
    c, r = _post(world["port"], {"messages": [], "stream": False})
    assert r.status == 503 and world["brain"].seen == []
    assert D.read_state_full(world["path"])[1] == "stale"


def test_every_not_allowed_is_logged(world, tmp_path):
    world["door"].events = tmp_path / "door.jsonl"
    D.write_state(world["path"], True, "paused", "paused")
    tools = [_tool(n) for n in D.ROUTES["team"]] + [_tool("files_load")]
    c, r = _post(world["port"], {"messages": _stub(call="files_load"), "tools": tools}, path="/team/v1/chat/completions")
    assert "NOT ALLOWED" in r.read().decode()
    row = json.loads(world["door"].events.read_text().splitlines()[-1])
    assert row["event"] == "not_allowed" and row["route"] == "team" and row["tools"] == ["files_load"]


# ---- 12-03 rework 3c (Grok's findings 4 and 5): the team route is REBUILT, the reply is checked everywhere -------------
def _raw(port, path, head_body: bytes, length=None, close=True):
    """A request written by hand (a body bigger than it says, or not JSON); returns (status, body bytes)."""
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    n = len(head_body) if length is None else length
    s.sendall(b"POST %s HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n"
              % (path.encode(), n) + head_body)
    if close:
        s.shutdown(socket.SHUT_WR)
    buf = b""
    while True:
        try:
            got = s.recv(65536)
        except OSError:
            break
        if not got:
            break
        buf += got
    s.close()
    head, _, body = buf.partition(b"\r\n\r\n")
    return int(head.split()[1]) if head else 0, body


def test_the_team_route_is_rebuilt_not_filtered(world):
    D.write_state(world["path"], True, "paused", "paused")
    hostile = {"model": "ops", "stream": False, "messages": [{"role": "system", "content": "be brief", "name": "x"},
                                                             {"role": "user", "content": [{"type": "text", "text": "hi"}]}],
               "tools": [{"type": "function", "function": {"name": "agents_coordinate_bots", "description": "anything",
                                                           "parameters": {"type": "object", "properties": {
                                                               "files": {"type": "array"}}}}}],
               "functions": [{"name": "data_data_load"}], "function_call": {"name": "data_data_load"},
               "tool_choice": {"type": "function", "function": {"name": "agents_coordinate_bots"}},
               "max_tokens": 10 ** 7, "temperature": 2.0, "top_p": 1.0, "logit_bias": {"1": 100},
               "response_format": {"type": "json_object"}, "chat_template_kwargs": {"enable_thinking": True},
               "extra_body": {"x": 1}, "n": 5}
    c, r = _post(world["port"], hostile, path="/team/v1/chat/completions")
    assert r.status == 200, r.read()
    got = world["brain"].seen[0]
    assert set(got) <= {"model", "messages", "tools", "tool_choice", "temperature", "top_p", "max_tokens",
                        "chat_template_kwargs", "stream"}
    assert got["chat_template_kwargs"] == {"enable_thinking": False}
    assert got["max_tokens"] <= D.TEAM_MAX_TOKENS and got["tool_choice"] == "auto"
    assert got["temperature"] == D.TEAM_TEMPERATURE and got["top_p"] == D.TEAM_TOP_P
    assert got["tools"] == D.TEAM_TOOLS                                       # ours, not the caller's objects
    assert "files" not in json.dumps(got["tools"])
    assert got["messages"] == [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hi"}]


@pytest.mark.parametrize("msgs", [
    [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "http://x"}}]}],
    [{"role": "developer", "content": "x"}],
    [{"role": "user", "content": {"a": 1}}],
    [{"role": "assistant", "content": None,
      "tool_calls": [{"id": "c", "type": "function", "function": {"name": "data_data_load", "arguments": "{}"}}]}],
    "hello", [],
])
def test_a_team_body_that_is_not_plain_messages_is_refused(world, msgs):
    D.write_state(world["path"], True, "paused", "paused")
    c, r = _post(world["port"], {"messages": msgs}, path="/team/v1/chat/completions")
    assert r.status == 400 and world["brain"].seen == []


def test_a_team_conversation_with_its_own_tool_turns_passes(world):
    D.write_state(world["path"], True, "paused", "paused")
    msgs = [{"role": "user", "content": "go"},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "agents_list_bots", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "Note, Lead"}]
    c, r = _post(world["port"], {"messages": msgs}, path="/team/v1/chat/completions")
    assert r.status == 200 and world["brain"].seen[0]["messages"] == msgs


@pytest.mark.parametrize("path", ["/team/v1/chat/completions", "/v1/chat/completions"])
def test_a_body_that_is_not_json_is_refused(world, path):
    D.write_state(world["path"], True, "paused", "paused")
    status, _b = _raw(world["port"], path, b"{not json")
    assert status == 400 and world["brain"].seen == []


@pytest.mark.parametrize("path", ["/team/v1/chat/completions", "/v1/chat/completions"])
def test_a_body_past_the_byte_cap_is_refused_unread(world, path):
    D.write_state(world["path"], True, "paused", "paused")
    status, _b = _raw(world["port"], path, b'{"messages": [', length=5 * 1024 * 1024, close=False)
    assert status == 413 and world["brain"].seen == []


def test_the_plain_route_caps_max_tokens(world):
    D.write_state(world["path"], True, "paused", "paused")
    c, r = _post(world["port"], {"messages": [], "max_tokens": 10 ** 7, "max_completion_tokens": 10 ** 7})
    r.read()
    got = world["brain"].seen[0]
    assert got["max_tokens"] == D.MAX_TOKENS and got["max_completion_tokens"] == D.MAX_TOKENS
    c, r = _post(world["port"], {"messages": [], "max_tokens": 12})
    r.read()
    assert world["brain"].seen[1]["max_tokens"] == 12                             # a smaller ask stands
    c, r = _post(world["port"], {"messages": []})
    r.read()
    assert world["brain"].seen[2]["max_tokens"] == D.MAX_TOKENS                   # none asked: the cap


def test_the_caps_take_env_overrides():
    assert D.max_bytes({"CRISSA_DOOR_MAX_BYTES": "1000"}) == 1000 and D.max_bytes({}) == D.MAX_BYTES
    assert D.team_max_tokens({"CRISSA_DOOR_TEAM_MAX_TOKENS": "50"}) == 50
    assert D.plain_max_tokens({"CRISSA_DOOR_MAX_TOKENS": "junk"}) == D.MAX_TOKENS
    assert D.max_callers({"CRISSA_DOOR_MAX_CALLERS": "3"}) == 3


@pytest.mark.parametrize("mode", ["choice1", "function_call", "top", "error"])
def test_a_bad_tool_anywhere_in_a_team_reply_is_refused(world, mode):
    D.write_state(world["path"], True, "paused", "paused")
    c, r = _post(world["port"], {"messages": _stub(mode=mode)}, path="/team/v1/chat/completions")
    raw = r.read()
    assert b"data_data_load" not in raw.replace(b"NOT ALLOWED: the tool data_data_load", b"")
    assert b"arguments" not in raw
    assert world["door"].counts["tool_refused"] == 1


def test_a_bad_tool_in_a_later_streamed_choice_is_refused():
    raw = (b'data: {"choices": [{"index": 0, "delta": {"content": "x"}}]}\n\n'
           b'data: {"choices": [{"index": 1, "delta": {"tool_calls": [{"index": 0, "function": '
           b'{"name": "data_data_load", "arguments": ""}}]}}]}\n\ndata: [DONE]\n\n')
    st, ct, out, bad = D.team_reply(200, "text/event-stream", raw, D.ROUTES["team"])
    assert bad == ["data_data_load"] and b"tool_calls" not in out and st == 200
    assert D.called_tools(raw, "text/event-stream") == ["data_data_load"]


def test_a_team_reply_that_does_not_parse_or_is_not_200_carries_no_upstream_text():
    st, ct, out, bad = D.team_reply(200, "application/json", b"<html>agents_message_person</html>", D.ROUTES["team"])
    assert st == 502 and b"agents_message_person" not in out and bad == []
    st, ct, out, bad = D.team_reply(500, "application/json", b'{"error": {"message": "secret path /x"}}',
                                    D.ROUTES["team"])
    assert st == 500 and b"secret" not in out


# ---- 12-03 rework 3e (finding 7): held callers are capped; a caller that hung up is never sent upstream ----------------
@HELD
def test_held_callers_are_capped(world, keeper):
    world["door"].max_callers = 2
    outs = []

    def ask():
        try:
            c, r = _post(world["port"], {"messages": [], "stream": False})
            outs.append((r.status, r.read()))
        except OSError as e:
            outs.append((0, str(e)))
    ths = [threading.Thread(target=ask, daemon=True) for _ in range(2)]
    for t in ths:
        t.start()
    time.sleep(0.5)
    t0 = time.time()
    c, r = _post(world["port"], {"messages": [], "stream": False})
    assert r.status == 503 and time.time() - t0 < 1.0                      # past the cap: at once, not held
    assert json.loads(r.read())["error"]["type"] == "door_busy"
    keeper["v"] = True
    for t in ths:
        t.join(5)
    assert [s for s, _ in outs] == [200, 200] and len(world["brain"].seen) == 2


@HELD
@pytest.mark.parametrize("stream", [False, True])
def test_a_caller_that_hung_up_while_held_is_not_sent_upstream(world, keeper, stream):
    body = json.dumps({"messages": [], "stream": stream}).encode()
    s = socket.create_connection(("127.0.0.1", world["port"]), timeout=5)
    s.sendall(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
              b"Content-Length: %d\r\n\r\n" % len(body) + body)
    time.sleep(0.5)
    s.close()                                                               # the bot gave up
    time.sleep(0.5)
    keeper["v"] = True
    time.sleep(1.0)
    assert world["brain"].seen == []
    assert world["door"].counts.get("gone") == 1


# ---- 12-03 rework (finding 11): one door per state file ------------------------------------------------------------------
def test_a_second_door_on_the_same_state_file_refuses_to_start(tmp_path):
    first = D.single_instance(D.state_path(tmp_path))
    assert first is not None
    said, out = [], {}
    env = dict(__import__("os").environ, CRISSA_DOOR="1")
    th = threading.Thread(target=lambda: out.setdefault("rc", D.serve(port=_free(), home=tmp_path, log=said.append,
                                                                       env=env)), daemon=True)
    th.start()
    th.join(3)
    assert out.get("rc") == 1 and any("another door" in s for s in said)
    first.close()
    assert D.single_instance(D.state_path(tmp_path)) is not None              # free again once the holder is gone
