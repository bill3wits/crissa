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
    body = {"messages": [], "stream": stream, "call": "data_data_load",
            "tools": [_tool("agents_coordinate_bots"), _tool("data_data_load")]}
    c, r = _post(world["port"], body, path="/team/v1/chat/completions")
    raw = r.read()
    assert r.status == 200
    assert [x["function"]["name"] for x in world["brain"].seen[0]["tools"]] == ["agents_coordinate_bots"]
    assert b"NOT ALLOWED: the tool data_data_load" in raw and b"tool_calls" not in raw
    assert world["door"].counts["tool_refused"] == 1


def test_a_team_reply_calling_a_team_tool_passes(world):
    D.write_state(world["path"], True, "paused", "paused")
    c, r = _post(world["port"], {"messages": [], "call": "agents_coordinate_bots",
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
    c, r = _post(world["port"], {"messages": [], "tools": tools, "call": "files_load"}, path="/team/v1/chat/completions")
    assert "NOT ALLOWED" in r.read().decode()
    row = json.loads(world["door"].events.read_text().splitlines()[-1])
    assert row["event"] == "not_allowed" and row["route"] == "team" and row["tools"] == ["files_load"]
