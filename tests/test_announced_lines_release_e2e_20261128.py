"""Build 23, house-speak's release path END TO END (2026-11-28, house-rails-77 for foreman 84).

Three pieces of one reply go through the real scripts/house-speak.py as three processes, the way the bridge hands
them out (r<boot>-<token>-p<order>, --fh-line), with HOUSE_SPEAK_ANNOUNCED=1, against:
  * a fake voice (Pocket-like chunked PCM at about 4x real time),
  * a fake player (/v1/mouth-tune with the drawn head on; /v1/mouth; /v1/flashhead/announce),
  * a fake drawing service (/line/feed, /line/schedule, /line/end, /line/state with aim_t0 = the piece before's
    t0 + its sound + 0.77 s, /line/cancel),
  * a fake paplay on PATH that plays its stdin at REAL time and records when her first voiced sample was heard.
Checked: the names, the announce and the second announce (end), one road (no sound rows to the mailbox), the aim wait,
the gap between pieces, and a cut (SIGTERM) of a piece waiting its turn: cancelled by name at the service and the player.

NOTHING LIVE: every URL is a fake on 127.0.0.1 or the closed port of the no-live-ports env; pactl / pacat / pw-play are
stubs (no sink is touched); the speech lock, the TTS gate, the tool hold, the line log and the state home are temp files.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

# Runs ALONE in the public CI (scripts/run-tests.py: after the parallel files). It times real processes against the wall
# clock; under -j 4 the other files' load moved its clock (1.0.23's cut A CI, 2026-11-28: red once, 3 of 3 green alone).
CI_SERIAL = True
# The wall-clock bounds below are what the contract needs, with room for a loaded machine: they catch a piece ON TOP
# of the one before (overlap) or a STALL of seconds, never a late scheduler tick. What is proven exactly is unchanged:
# names for life, announce + end, one road, the aim, cancel by name.
LOAD_SLACK_S = float(os.environ.get("E2E_LOAD_SLACK_S", "2.0"))

ROOT = Path(__file__).resolve().parents[1]
SPEAK = ROOT / "scripts" / "house-speak.py"
SR = 24000
CPS = 15.0                        # her speaking rate in the fake voice: characters a second
GAP = 0.77                        # e4's queue_gap_s, in the service's t0 frame
SHEET_LEAD_MS = 333.0


# ---- the fakes ------------------------------------------------------------------------------------------------------
class Rec:
    def __init__(self):
        self.lock = threading.Lock()
        self.ev: list = []

    def add(self, who, path, body):
        with self.lock:
            self.ev.append((time.time(), who, path, body))

    def of(self, who, path=None):
        with self.lock:
            return [e for e in self.ev if e[1] == who and (path is None or e[2] == path)]


def _serve(handler_cls) -> tuple[ThreadingHTTPServer, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def _voice(rec: Rec):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            text = str(body.get("text") or "")
            secs = max(0.6, len(text) / CPS)
            rec.add("voice", "/stream", {"text": text, "secs": secs})
            self.send_response(200)
            self.send_header("Content-Type", "audio/L16")
            self.send_header("X-Sample-Rate", str(SR))
            self.send_header("X-Voice-Engine", "pocket")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            n = int(secs * SR)
            tone = struct.pack("<h", 6000) + struct.pack("<h", -6000)
            step = 2400                                     # 0.1 s of sound a chunk
            for i in range(0, n, step):
                k = min(step, n - i)
                data = tone * (k // 2) + (tone[:2] if k % 2 else b"")
                try:
                    self.wfile.write(b"%x\r\n" % len(data) + data + b"\r\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    return
                time.sleep(0.1 / 4.0)                       # about 4x real time, like Pocket
            try:
                self.wfile.write(b"0\r\n\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
    return H


def _service(rec: Rec, state: dict):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, d):
            b = json.dumps(d).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urlparse(self.path)
            line = (parse_qs(u.query).get("line") or [""])[0]
            rec.add("svc", u.path, {"line": line})
            with state["lock"]:
                aim = None
                order = state["order"]
                if line not in state["scheduled"] and order:
                    prev = order[-1]
                    p = state["scheduled"][prev]
                    if p.get("sound_s") is not None:
                        aim = p["t0"] + p["sound_s"] + GAP
            self._send(200, {"line": line, "drawn_s": 2.24, "shown_drawn_s": 2.24, "in_hand": True, "sound_s": 3.0,
                             "lead_chunks": 0, "aim_t0": aim})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            rec.add("svc", self.path, body)
            line = str(body.get("line") or "")
            with state["lock"]:
                if self.path == "/line/schedule":
                    state["scheduled"][line] = {"t0": float(body["t0"]), "sound_s": state["sound"].get(line)}
                    if line not in state["order"]:
                        state["order"].append(line)
                elif self.path == "/line/end":
                    state["sound"][line] = float(body.get("sound_s") or 0.0)
                    if line in state["scheduled"]:
                        state["scheduled"][line]["sound_s"] = state["sound"][line]
            self._send(200, {"ok": True, "line": line})
    return H


def _player(rec: Rec, svc_url: str):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, d):
            b = json.dumps(d).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            rec.add("player", urlparse(self.path).path, {})
            self._send(200, {})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            path = urlparse(self.path).path
            rec.add("player", path, body)
            if path == "/v1/mouth-tune":
                return self._send(200, {"sheet_lead_ms": SHEET_LEAD_MS, "sheet_lead_effective_ms": SHEET_LEAD_MS,
                                        "flashhead": {"on": True, "answering": True, "warm": True, "service": svc_url}})
            self._send(200, {"ok": True})
    return H


PAPLAY = r'''#!/usr/bin/env python3
# A fake paplay: plays stdin at REAL time (24 kHz s16 mono) and records when its first voiced sample was HEARD.
import json, os, sys, time
out = os.environ["FAKE_PAPLAY_LOG"]
t0 = time.time()
rate, n, first = 24000, 0, None
blk = 960                                        # 20 ms
while True:
    b = sys.stdin.buffer.read(blk)
    if not b:
        break
    if first is None:
        for i in range(0, len(b) - 1, 2):
            if b[i] or b[i + 1]:
                first = t0 + (n + i) / 2.0 / rate
                break
    n += len(b)
    due = t0 + n / 2.0 / rate
    d = due - time.time()
    if d > 0:
        time.sleep(d)
with open(out, "a") as f:
    f.write(json.dumps({"pid": os.getpid(), "ppid": os.getppid(), "start": t0, "first_voice": first,
                        "end": t0 + n / 2.0 / rate, "bytes": n}) + "\n")
'''


@pytest.fixture()
def rig(tmp_path):
    rec, state = Rec(), {"lock": threading.Lock(), "scheduled": {}, "sound": {}, "order": []}
    vs, vurl = _serve(_voice(rec))
    ss, surl = _serve(_service(rec, state))
    ps, purl = _serve(_player(rec, surl))
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "paplay").write_text(PAPLAY)
    for stub in ("pactl", "pacat", "pw-play", "pw-cat"):
        (bin_ / stub).write_text("#!/bin/sh\nexit 0\n")
    for f in bin_.iterdir():
        f.chmod(0o755)
    (tmp_path / "home").mkdir()
    env = dict(os.environ)
    env.update({
        "PATH": str(bin_) + os.pathsep + env.get("PATH", ""),
        "HOME": str(tmp_path / "home"), "CRISSA_HOME": str(tmp_path / "state"),
        "HOUSE_SPEAK_LINE_LOG_PATH": str(tmp_path / "lines.jsonl"), "HOUSE_TTS_GATE": str(tmp_path / "gate.json"),
        "HOUSE_TOOL_HOLD": str(tmp_path / "no-hold.json"), "HOUSE_SPEECH_LOCK": str(tmp_path / "speech.lock"),
        "FAKE_PAPLAY_LOG": str(tmp_path / "paplay.jsonl"),
        "VOICE_URL": vurl + "/stream", "HOUSE_SPEAK_ENGINE": "voice",
        "HOUSE_CONDUCTOR": purl, "VO_MOUTH_URL": purl + "/v1/mouth", "HOUSE_FLASHHEAD_URL": surl,
        "HOUSE_SPEAK_ANNOUNCED": "1", "HOUSE_SPEAK_FLASHHEAD_READY": "1", "HOUSE_SPEAK_FLASHHEAD_PAD_OVERLAP": "1",
        "HOUSE_FLASHHEAD_LINE_BY_NAME": "1", "HOUSE_SPEAK_FLASHHEAD_JOIN": "0",
        "HOUSE_MOUTH_ALIGN_EARLY": "0", "HOUSE_MOUTH_POCKET_MARKS": "0", "HOUSE_PA_YIELD": "0",
        "HOUSE_VOICE_CACHE_URL": "", "HOUSE_HEAR_HEALTH_URL": "", "CRISSA_AUDIO_SHIM": "0",
        "HOUSE_SPEAK_FIRST_CHUNK_MS": "15000", "HOUSE_SPEAK_READ_BYTES": "4800", "HOUSE_SPEAK_TEMPO": "1.0",
    })
    yield {"rec": rec, "state": state, "env": env, "tmp": tmp_path}
    for s in (vs, ss, ps):
        s.shutdown()


def _speak(rig, text: str, name: str) -> subprocess.Popen:
    tf = rig["tmp"] / (name + ".txt")
    tf.write_text(text)
    return subprocess.Popen([sys.executable, str(SPEAK), "--voice", "crissa", "--sink", "fake-sink",
                             "--text-file", str(tf), "--fh-line", name],
                            env=rig["env"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            start_new_session=True)


def _lines(rig) -> list:
    p = rig["tmp"] / "lines.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _plays(rig) -> list:
    p = rig["tmp"] / "paplay.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


PIECES = ["In the beginning God created the heaven and the earth.",
          "And the earth was without form, and void; and darkness was upon the face of the deep.",
          "And God said, Let there be light: and there was light."]


def test_one_reply_of_three_pieces_announced_one_road_aimed(rig):
    names = ["r77-5-p1", "r77-5-p2", "r77-5-p3"]
    procs = []
    for i, (t, n) in enumerate(zip(PIECES, names)):
        procs.append(_speak(rig, t, n))
        time.sleep(0.3)                                      # the bridge hands out the next piece while one plays
    outs = []
    for p in procs:
        out, _ = p.communicate(timeout=120)
        outs.append(out)
        assert p.returncode == 0, out[-1500:]
    rec, ends = rig["rec"], [x for x in _lines(rig) if x.get("event") == "end"]
    assert len(ends) == 3, [x.get("event") for x in _lines(rig)]
    by = {x.get("fh_line"): x for x in ends}
    assert set(by) == set(names), (list(by), outs[0][-800:])
    # names for life: every service call carries the bridge's names, never a "-r"
    used = {b.get("line") for _, _, path, b in rec.of("svc") if path.startswith("/line/") and b.get("line")}
    assert used == set(names)
    # announce, then the end (in the first announce, or a second one)
    for n in names:
        anns = [b for _, _, _, b in rec.of("player", "/v1/flashhead/announce") if b.get("line") == n]
        assert anns and anns[0]["state"] == "scheduled" and "t0" in anns[0], (n, anns)
        ends_ann = [b for b in anns if "end" in b]
        assert ends_ann, (n, anns)
        said = ends_ann[-1]["end"] - ends_ann[-1]["t0"]
        want = len(PIECES[names.index(n)]) / CPS                        # the fake voice's sound, seconds
        assert abs(said - want) < 0.6 + LOAD_SLACK_S / 2, (n, round(said, 3), round(want, 3))
        sched = [b for _, _, _, b in rec.of("svc", "/line/schedule") if b.get("line") == n]
        assert sched and abs(sched[0]["t0"] - anns[0]["t0"]) < 1e-3          # the same t0 to both
    # one road: no sound rows reached the mailbox; the service took every row
    pcm_rows = [b for _, _, _, b in rec.of("player", "/v1/mouth") if b.get("pcm16")]
    assert pcm_rows == [], (len(pcm_rows), sorted({(b.get("fh_line"), round(b["air_at"], 2)) for b in pcm_rows}),
                            sorted((n, round(by[n]["air_at"], 2), by[n].get("one_road")) for n in names))
    for n in names:
        assert by[n].get("one_road") is True and int(by[n].get("prep_rows_acked") or 0) > 0
    # the aim and the gap: pieces 2 and 3 waited for the service's aim and are heard about GAP after the piece before
    plays = sorted(_plays(rig), key=lambda p: p["start"])
    assert len(plays) == 3 and all(p["first_voice"] for p in plays)
    for a, b in zip(plays, plays[1:]):
        gap = b["first_voice"] - a["end"]
        # never on top of each other (20 ms = one block of the fake player), never a long stall
        assert -0.02 <= gap <= 1.6 + LOAD_SLACK_S, (round(gap, 3), [round(p["end"] - p["first_voice"], 3) for p in plays])
    assert any((by[n].get("aim_wait_s") or 0) > 0 or by[n].get("aim_t0") for n in names[1:])
    print("E2E gaps %s; aim_wait %s; arm_moved %s; retimed %s; rows acked %s" % (
        [round(b["first_voice"] - a["end"], 3) for a, b in zip(plays, plays[1:])],
        [by[n].get("aim_wait_s") for n in names], [by[n].get("arm_moved_s") for n in names],
        [by[n].get("retimed_s") for n in names], [by[n].get("prep_rows_acked") for n in names]))


def test_a_cut_of_a_waiting_piece_cancels_it_by_name(rig):
    p1 = _speak(rig, PIECES[1] + " " + PIECES[1], "r77-9-p1")        # a long piece on the air
    time.sleep(0.3)
    p2 = _speak(rig, PIECES[2], "r77-9-p2")                           # waiting its turn behind it
    deadline = time.time() + 60
    fed = lambda: any(b.get("line") == "r77-9-p2" for _, _, _, b in rig["rec"].of("svc", "/line/feed"))
    while time.time() < deadline and not fed():
        time.sleep(0.05)
    assert fed(), "the waiting piece never reached the service (a loaded machine?)"
    t_fed = time.time()
    tl = lambda: [(round(t - t_fed, 2), who, path, b.get("line"), b.get("state")) for t, who, path, b in rig["rec"].ev
                  if b.get("line") in ("r77-9-p1", "r77-9-p2") and path != "/line/feed"]
    # the cut lands while it waits its turn: p1 plays for about 11 s, so p2 cannot have been scheduled yet
    assert not [b for _, _, _, b in rig["rec"].of("svc", "/line/schedule") if b.get("line") == "r77-9-p2"], tl()
    time.sleep(0.3)
    os.killpg(p2.pid, signal.SIGTERM)                                 # the cut reaches the waiting piece
    p2.communicate(timeout=60)
    os.killpg(p1.pid, signal.SIGTERM)
    p1.communicate(timeout=60)
    svc_cancel = [b for _, _, _, b in rig["rec"].of("svc", "/line/cancel") if b.get("line") == "r77-9-p2"]
    ann_cancel = [b for _, _, _, b in rig["rec"].of("player", "/v1/flashhead/announce")
                  if b.get("line") == "r77-9-p2" and b.get("state") == "cancelled"]
    print("CUT timeline", tl())
    assert svc_cancel and ann_cancel, tl()
    assert not [b for _, _, _, b in rig["rec"].of("svc", "/line/schedule") if b.get("line") == "r77-9-p2"]


def test_the_rig_never_reaches_a_live_port(rig):
    env = rig["env"]
    for k in ("VOICE_URL", "HOUSE_CONDUCTOR", "VO_MOUTH_URL", "HOUSE_FLASHHEAD_URL"):
        port = int(urlparse(env[k]).port or 0)
        assert port not in (8100, 8186, 8188, 8392, 8194, 8190), (k, port)
    assert env["HOUSE_SPEECH_LOCK"].startswith(str(rig["tmp"]))
