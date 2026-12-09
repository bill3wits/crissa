"""The Render page's first real engine: Qwen-Image-2512 through a ComfyUI started per job and stopped after it (build 26,
lib/crissa_render_comfy.py; switch CRISSA_RENDER_COMFY, default off), and her `creative` brief filed into the page
(CRISSA_RENDER_CREATIVE, default off). NO CARD: every test talks to a stand-in ComfyUI (a tiny HTTP server on a free
loopback port) and a stand-in runner script; nothing on the graphics card is started."""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_render_page as rp  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"stand-in picture"
KEYS = ("CRISSA_RENDER_PAGE", "CRISSA_RENDER_STUB", "CRISSA_RENDER_HOUSE_ENGINES", "CRISSA_RENDER_DAILY",
        "CRISSA_RENDER_COMFY", "CRISSA_RENDER_COMFY_RUNNER", "CRISSA_RENDER_COMFY_PORT", "CRISSA_RENDER_COMFY_WORK",
        "CRISSA_RENDER_COMFY_LOCK", "CRISSA_RENDER_COMFY_UP_S", "CRISSA_RENDER_COMFY_JOB_S", "CRISSA_RENDER_COMFY_MEM",
        "CRISSA_RENDER_CREATIVE")


# ---- a stand-in ComfyUI ---------------------------------------------------------------------------------------------------
class Fake:
    def __init__(self, fail=False, polls=2):
        self.prompts, self.views, self.fail, self.polls, self.asked = [], [], fail, polls, 0
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json"):
                b = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path.startswith("/system_stats"):
                    return self._send(200, {"system": {}})
                if self.path.startswith("/history/"):
                    fake.asked += 1
                    if fake.asked < fake.polls:
                        return self._send(200, {})
                    pid = self.path.rsplit("/", 1)[1]
                    if fake.fail:
                        return self._send(200, {pid: {"outputs": {}, "status": {"completed": False, "status_str": "error",
                                                                                 "messages": [["execution_error", {"exception_message": "out of memory"}]]}}})
                    batch = int(fake.prompts[-1]["58"]["inputs"]["batch_size"])
                    imgs = [{"filename": "render-page_%05d_.png" % (i + 1), "subfolder": "", "type": "output"} for i in range(batch)]
                    return self._send(200, {pid: {"outputs": {"9": {"images": imgs}}, "status": {"completed": True, "status_str": "success"}}})
                if self.path.startswith("/view?"):
                    fake.views.append(self.path)
                    return self._send(200, PNG, "image/png")
                return self._send(404, {})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/prompt":
                    fake.prompts.append(body["prompt"])
                    return self._send(200, {"prompt_id": "pid-%d" % len(fake.prompts), "number": 1})
                return self._send(404, {})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.close()


def _runner(tmp: Path) -> Path:
    """A stand-in for the test ComfyUI's runner: `runner PORT WORK` stays attached until `runner stop PORT`."""
    s = tmp / "runner.sh"
    log = tmp / "runner.log"
    s.write_text("#!/bin/bash\n"
                 "echo \"$*\" >> %s\n"
                 "if [ \"$1\" = stop ]; then touch %s/stopped; exit 0; fi\n"
                 "for i in $(seq 1 300); do [ -f %s/stopped ] && exit 0; sleep 0.1; done\n" % (log, tmp, tmp))
    s.chmod(0o755)
    return s


@pytest.fixture
def env(monkeypatch, tmp_path, fake):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_RENDER_PAGE", "1")
    monkeypatch.setenv("CRISSA_RENDER_COMFY", "1")
    monkeypatch.setenv("CRISSA_RENDER_COMFY_RUNNER", str(_runner(tmp_path)))
    monkeypatch.setenv("CRISSA_RENDER_COMFY_PORT", str(fake.port))
    monkeypatch.setenv("CRISSA_RENDER_COMFY_WORK", str(tmp_path / "work"))
    monkeypatch.setenv("CRISSA_RENDER_COMFY_UP_S", "10")
    monkeypatch.setenv("CRISSA_RENDER_COMFY_JOB_S", "20")
    import crissa_render_comfy as rc
    monkeypatch.setattr(rc, "POLL_S", 0.05)
    monkeypatch.setattr(rp, "SPAWN", lambda fn: fn())          # the job runs at once in the test
    h = tmp_path / "home"
    rp.set_presence({"state": "open"}, h)
    return h


def _log(h: Path) -> list:
    f = h.parent / "runner.log"
    return f.read_text().splitlines() if f.exists() else []


# ---- the switch off: as before ---------------------------------------------------------------------------------------------
def test_switch_off_the_page_is_as_before(monkeypatch, tmp_path):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_RENDER_PAGE", "1")
    monkeypatch.setenv("CRISSA_RENDER_COMFY_RUNNER", "/bin/true")     # a runner alone does not wire it
    row = {e["id"]: e for e in rp.engines(80.0)["engines"]}["qwen-image-2512"]
    assert row["wired"] is False and row["why"] == "Not wired here yet." and rp.TILES_WORDS in row["hover"]
    h = tmp_path / "home"
    rp.set_presence({"state": "open"}, h)
    rp.act("engine", {"engine": "qwen-image-2512"}, h, free=80.0)
    got = rp.act("make", {"brief": "a red cup"}, h, free=80.0)
    assert got["ok"] is False and "not wired" in got["error"]
    assert rp.view(h, free=80.0).get("inbox") in (None, [])


def test_switch_on_without_a_runner_is_not_wired(env, monkeypatch):
    monkeypatch.delenv("CRISSA_RENDER_COMFY_RUNNER")
    row = {e["id"]: e for e in rp.engines(80.0)["engines"]}["qwen-image-2512"]
    assert row["wired"] is False and "runner" in row["why"]


# ---- the workflow ---------------------------------------------------------------------------------------------------------
def test_the_workflow_is_filled_with_typed_slots():
    import crissa_render_comfy as rc
    g = rc.graph_for("config/crissa-render-workflows/qwen-image-2512.json",
                     {"prompt": "a red cup", "seed": 7, "width": 1024, "height": 768, "steps": 12, "batch": 2})
    assert "$" not in json.dumps(g)
    types = {n["class_type"] for n in g.values()}
    assert {"UNETLoader", "CLIPLoader", "VAELoader", "KSampler", "VAEDecode", "SaveImage", "EmptySD3LatentImage"} <= types
    assert g["37"]["inputs"]["unet_name"] == "qwen_image_2512_fp8_e4m3fn.safetensors"
    assert g["38"]["inputs"]["clip_name"] == "qwen_2.5_vl_7b_fp8_scaled.safetensors" and g["38"]["inputs"]["type"] == "qwen_image"
    assert g["39"]["inputs"]["vae_name"] == "qwen_image_vae.safetensors"
    assert g["6"]["inputs"]["text"] == "a red cup" and g["7"]["inputs"]["text"] == ""
    k = g["3"]["inputs"]
    assert k["seed"] == 7 and k["steps"] == 12 and k["cfg"] == 4.0
    assert g["58"]["inputs"] == {"width": 1024, "height": 768, "batch_size": 2}


def test_the_engine_row_names_its_workflow_and_port():
    d = json.loads((ROOT / "config" / "crissa-render-engines.json").read_text())
    row = next(e for e in d["engines"] if e["id"] == "qwen-image-2512")
    assert row["kind"] == "comfy" and row["workflow"] == "config/crissa-render-workflows/qwen-image-2512.json"
    assert 8460 <= int(row["port"]) <= 8465 and row.get("beside_her") is True


def test_the_start_command_takes_the_card_lock_when_named():
    import crissa_render_comfy as rc
    assert rc.start_cmd("/r.sh", 8462, "/w", "") == ["/r.sh", "8462", "/w"]
    assert rc.start_cmd("/r.sh", 8462, "/w", "/l.lock") == ["flock", "-w", "10", "/l.lock", "/r.sh", "8462", "/w"]
    assert rc.stop_cmd("/r.sh", 8462) == ["/r.sh", "stop", "8462"]


# ---- one job, then exit -------------------------------------------------------------------------------------------------------
def test_a_job_starts_comfy_draws_fetches_and_stops_it(env, fake):
    h = env
    assert rp.act("engine", {"engine": "qwen-image-2512"}, h, free=40.0)["ok"]
    got = rp.act("make", {"brief": "a quiet desk at dawn"}, h, free=40.0)
    assert got["ok"] and got.get("queued") is True
    d = rp.load(h)
    assert d["job"] is None and d.get("error", "") == ""
    v = d["versions"][-1]
    assert v["engine"] == "qwen-image-2512" and v["brief"] == "a quiet desk at dawn"
    assert rp.image_bytes(v["n"], h) == PNG
    assert len(fake.prompts) == 1 and fake.prompts[0]["6"]["inputs"]["text"] == "a quiet desk at dawn"
    log = _log(h)
    assert log[0].endswith(str(h.parent / "work")) and log[0].startswith(str(fake.port))
    assert log[-1] == "stop %d" % fake.port and len(log) == 2           # started once, stopped once


def test_samples_ask_one_batch(env, fake):
    h = env
    rp.act("engine", {"engine": "qwen-image-2512"}, h, free=40.0)
    got = rp.act("make", {"brief": "a chair", "samples": 4}, h, free=40.0)
    assert got["ok"] and len(fake.prompts) == 1 and fake.prompts[0]["58"]["inputs"]["batch_size"] == 4
    d = rp.load(h)
    assert len(d["samples"]) == 4 and all(rp.image_bytes(s["n"], h) == PNG for s in d["samples"])


def test_the_card_check_refuses_before_anything_starts(env, fake):
    h = env
    rp.act("engine", {"engine": "qwen-image-2512"}, h, free=40.0)
    got = rp.act("make", {"brief": "a cup"}, h, free=33.0)         # 30 + 4 > 33
    assert got["ok"] is False and "room" in got["error"]
    got = rp.act("make", {"brief": "a cup"}, h, free=None)
    assert got["ok"] is False
    assert fake.prompts == [] and _log(h) == []
    assert rp.load(h)["job"] is None


def test_a_comfy_job_keeps_her_face(env):
    """No face-to-tiles for this engine: it fits beside her drawn head."""
    row = {e["id"]: e for e in rp.engines(40.0)["engines"]}["qwen-image-2512"]
    assert row["wired"] is True and row["fit"] == "fits" and rp.TILES_WORDS not in row["hover"]
    seen = {}
    h = env
    rp.act("engine", {"engine": "qwen-image-2512"}, h, free=40.0)
    orig = rp.SPAWN
    rp.SPAWN = lambda fn: seen.setdefault("job", rp.load(h)["job"]) and None
    try:
        got = rp.act("make", {"brief": "a cup"}, h, free=40.0)
    finally:
        rp.SPAWN = orig
    assert got["ok"] and seen["job"]["face"] == "" and seen["job"]["engine"] == "qwen-image-2512"
    assert "One picture at a time" in rp.act("make", {"brief": "another"}, h, free=40.0)["error"]


def test_a_failed_job_says_why_and_still_stops_comfy(env, fake):
    fake.fail = True
    h = env
    rp.act("engine", {"engine": "qwen-image-2512"}, h, free=40.0)
    got = rp.act("make", {"brief": "a cup"}, h, free=40.0)
    assert got["ok"]
    d = rp.load(h)
    assert d["job"] is None and d["versions"] == [] and "out of memory" in d["error"]
    assert _log(h)[-1] == "stop %d" % fake.port
    assert "out of memory" in rp.view(h, free=40.0)["error"]


def test_comfy_that_never_comes_up_is_stopped(env, monkeypatch, fake):
    h = env
    monkeypatch.setenv("CRISSA_RENDER_COMFY_PORT", str(_free_port()))
    monkeypatch.setenv("CRISSA_RENDER_COMFY_UP_S", "1")
    rp.act("engine", {"engine": "qwen-image-2512"}, h, free=40.0)
    rp.act("make", {"brief": "a cup"}, h, free=40.0)
    d = rp.load(h)
    assert d["job"] is None and "did not come up" in d["error"]
    assert _log(h)[-1].startswith("stop ")


def test_a_job_left_by_another_player_run_is_cleared(env):
    h = env
    d = rp.load(h)
    d["job"] = {"engine": "qwen-image-2512", "face": "", "started": time.time(), "session": "old"}
    rp.save(d, h)
    assert rp.view(h, free=40.0)["job"] is None
    rp.act("engine", {"engine": "qwen-image-2512"}, h, free=40.0)
    assert rp.act("make", {"brief": "a cup"}, h, free=40.0)["ok"]


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ---- her creative brief lands on the page -------------------------------------------------------------------------------------
def test_creative_briefs_are_filed_and_shown_and_used(env, monkeypatch):
    h = env
    assert rp.act("file", {"brief": "a poster", "by": "crissa"}, h)["ok"] is False      # off: not filed
    monkeypatch.setenv("CRISSA_RENDER_CREATIVE", "1")
    monkeypatch.setenv("CRISSA_RENDER_STUB", "1")
    got = rp.act("file", {"brief": "a poster of the office", "kind": "poster", "size": "1024x1024", "job": "creative-1",
                          "by": "crissa"}, h)
    assert got["ok"] and got["filed"] == "creative-1"
    jobs = h / "creative" / "jobs"
    jobs.mkdir(parents=True)
    (jobs / "creative-2.json").write_text(json.dumps({"id": "creative-2", "brief": "a chart of the week", "kind": "chart",
                                                      "size": "1024x1024"}))
    inbox = rp.view(h, free=40.0)["inbox"]
    assert [x["id"] for x in inbox] == ["creative-2", "creative-1"]          # newest first
    assert inbox[1]["brief"] == "a poster of the office" and not inbox[1]["used"]
    rp.act("engine", {"engine": "stub"}, h, free=40.0)
    used = rp.act("use", {"id": "creative-2"}, h, free=40.0)
    assert used["ok"] and used.get("made"), used
    v = rp.load(h)["versions"][-1]
    assert v["brief"] == "a chart of the week" and v["from"] == "creative-2"
    assert {x["id"]: x["used"] for x in rp.view(h, free=40.0)["inbox"]}["creative-2"] is True
    assert rp.act("use", {"id": "nope"}, h, free=40.0)["ok"] is False


def test_her_tool_files_a_brief_and_says_a_queued_job(env, monkeypatch):
    from crissa_bridge import render_call
    sent = []
    assert render_call.file_brief({"brief": "x"}, "http://x", post=lambda u, b: sent.append(b)) == "" and sent == []
    monkeypatch.setenv("CRISSA_RENDER_CREATIVE", "1")

    def post(url, body):
        sent.append((url, body))
        return {"ok": True, "filed": "creative-9"}
    out = render_call.file_brief({"brief": "a poster", "kind": "poster", "job": "creative-9"}, "http://127.0.0.1:8100", post=post)
    assert sent == [("http://127.0.0.1:8100/v1/render", {"action": "file", "by": "crissa", "brief": "a poster",
                                                         "kind": "poster", "job": "creative-9"})]
    assert "Render page" in out
    assert "drawing" in render_call.words_of({"ok": True, "queued": True, "engine": "Qwen image"}).lower()


def test_the_page_shows_the_inbox_and_the_error():
    page = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    assert 'id="inbox"' in page and 'act("use", {id: x.id})' in page
    assert "v.error" in page


def test_sdxl_qwen_and_wan22_workflows_fill_cleanly():
    import crissa_render_comfy as _rc
    for rel in ("config/crissa-render-workflows/sdxl.json",
                "config/crissa-render-workflows/qwen-image-2512.json",
                "config/crissa-render-workflows/wan22-t2i.json"):
        g = _rc.graph_for(rel, {"prompt": "a copper kettle on oak", "seed": 42})
        assert g and "$" not in json.dumps(g), rel
