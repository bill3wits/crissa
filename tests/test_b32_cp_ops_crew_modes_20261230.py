"""Tests for Build 32 Slice 2 (§2 CP Ops/Crew Easy vs Dev Mode, Model README Drawer & Allowlisted Adjustment).

All tests run completely offline: zero live ports, zero containers, zero external downloads.
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "tests"))

import crissa_brain_flags as bf  # noqa: E402
import crissa_panel_brain as pb  # noqa: E402
import crissa_panel_brain_log as bl  # noqa: E402
import crissa_panel_v2 as v2  # noqa: E402
from crissa_bridge import brain_flags_call as bfc  # noqa: E402
from crissa_bridge import calculate_call as cc  # noqa: E402
from crissa_bridge import display_call as dc  # noqa: E402


def _load_panel_server():
    spec = importlib.util.spec_from_file_location("panel_srv_b32s2", ROOT / "scripts" / "crissa-panel-server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _http_req(url: str, method: str = "GET", body: dict | None = None, origin: str = "") -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if origin:
        headers["Origin"] = origin
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


# ---- 1. Switch 0 inertness ------------------------------------------------------------------------------------------
def test_switch_off_defaults_and_inertness(tmp_path, monkeypatch):
    defaults = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert defaults["env"]["CRISSA_PANEL_BRAIN_FLAGS"] == "1"
    assert "CRISSA_PANEL_BRAIN_FLAGS" in defaults["why"]

    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    entry = docs["env"]["CRISSA_PANEL_BRAIN_FLAGS"]
    assert entry["what"] and entry["off"]
    for txt in (defaults["why"]["CRISSA_PANEL_BRAIN_FLAGS"], entry["what"], entry["off"]):
        assert " her " not in (" " + txt.lower() + " ")
        assert " she " not in (" " + txt.lower() + " ")

    monkeypatch.setenv("CRISSA_PANEL_BRAIN_FLAGS", "0")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_LIVE_PROBE", "0")
    assert bf.on() is False
    assert bfc.on() is False
    assert bfc.tools() == []
    names = [t["function"]["name"] for t in dc.tools()]
    assert "adjust_brain_lane" not in names

    # brain:* rows carry no brain_inspect when switch is 0
    (tmp_path / "brain-roads.json").write_text(json.dumps({
        "boot": "ops1",
        "brains": {"ops1": {"start": ["docker", "start", "ops-c"], "stop": ["docker", "stop", "ops-c"]}},
    }))
    bl._cache.update(t=0.0, k=None, v=None)
    rows_off = bl.rows_for_view(tmp_path, runner=lambda argv, t: (0, ""))
    assert rows_off and "brain_inspect" not in rows_off[0]

    # When enabled, brain:* rows carry brain_inspect=True and adjust_brain_lane is offered
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_FLAGS", "1")
    bl._cache.update(t=0.0, k=None, v=None)
    rows_on = bl.rows_for_view(tmp_path, runner=lambda argv, t: (0, ""))
    assert rows_on and rows_on[0].get("brain_inspect") is True
    cfg_v2 = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text(encoding="utf-8"))
    item_on = v2._item(cfg_v2, rows_on[0], [], str(ROOT))
    assert item_on.get("brain_inspect") is True
    assert "adjust_brain_lane" in [t["function"]["name"] for t in dc.tools()]


def test_panel_routes_404_when_switch_off_and_face_gated_when_on(tmp_path, monkeypatch):
    import threading
    from http.server import ThreadingHTTPServer

    srv = _load_panel_server()
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    srv.CFG = {"_state": str(home), "_root": str(ROOT), "port": 0, "host": "127.0.0.1"}
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_FLAGS", "0")
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_LIVE_PROBE", "0")
    monkeypatch.setenv("HOUSE_SYSTEMD_USER_DIR", str(tmp_path / "systemd"))

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    port = httpd.server_address[1]
    srv.CFG["port"] = port
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    url = "http://127.0.0.1:%d" % port
    try:
        for ep in ("/v1/brain/readme?lane=ops", "/v1/brain/flags?lane=ops", "/v1/brain/dev?lane=ops"):
            code, data = _http_req(url + ep)
            assert code == 404, (ep, code, data)
        for ep, payload in (
            ("/v1/brain/flags", {"lane": "ops", "flags": {"max_num_seqs": 8}}),
            ("/v1/brain/dev", {"lane": "ops", "kind": "brain_roads", "content": '{"brains":{}}'}),
        ):
            code, data = _http_req(url + ep, method="POST", body=payload, origin=url)
            assert code == 404, (ep, code, data)
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_panel_server_handlers_and_face_refusal(tmp_path, monkeypatch):
    srv = _load_panel_server()
    home = tmp_path / "home"
    home.mkdir()
    sd = tmp_path / "systemd"
    sd.mkdir()
    model_dir = tmp_path / "models" / "my-ops"
    model_dir.mkdir(parents=True)
    (model_dir / "README.md").write_text("# Ops Model\nTest card.\n", encoding="utf-8")

    srv.CFG = {"_state": str(home), "_root": str(ROOT), "port": 18097, "host": "127.0.0.1"}
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.setenv("HOUSE_SYSTEMD_USER_DIR", str(sd))
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_LIVE_PROBE", "0")
    monkeypatch.setenv("CRISSA_KNOWLEDGE_MODEL_DIRS", json.dumps({"ops": str(model_dir)}))
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_FLAGS", "1")

    # Gate names follow panel_gate_name()
    assert srv.panel_gate_name("/v1/brain/flags", {}) == "panel_v1_brain_flags"
    assert srv.panel_gate_name("/v1/brain/dev", {}) == "panel_v1_brain_dev"

    # GET readme / flags / dev work cleanly
    code, rd = srv.brain_readme_get("ops")
    assert code == 200 and rd["ok"] and "# Ops Model" in rd["text"]
    code, fv = srv.brain_flags_get("ops")
    assert code == 200 and fv["ok"] and fv["lane"] == "ops"
    code, dv = srv.brain_dev_get("ops")
    assert code == 200 and dv["ok"] and all(x["read_only"] for x in dv["read_only_files"])

    # Read-only brain:* script view works when enabled
    (home / "brain-roads.json").write_text(json.dumps({
        "boot": "ops1",
        "brains": {"ops1": {"start": ["docker", "start", "ops-c"], "stop": ["docker", "stop", "ops-c"]}},
    }))
    code, sv = srv.brain_script_view("brain:ops1")
    assert code == 200 and sv["read_only"] is True and "docker start ops-c" in sv["text"]

    # Face refusal blocks unauthenticated POST /v1/brain/flags & /v1/brain/dev
    import crissa_menu
    monkeypatch.setattr(crissa_menu, "face_gate", lambda name: {"ok": False, "face": "refused", "error": "look at camera", "why": "not_seen"})
    assert srv.face_refused("/v1/brain/flags", {"lane": "ops"})["face"] == "refused"
    assert srv.face_refused("/v1/brain/dev", {"lane": "ops"})["face"] == "refused"

    # Explicit target_path is hard-refused
    monkeypatch.setattr(srv, "face_forced", lambda name: None)
    code, bad_dev = srv.brain_dev_post({"lane": "ops", "kind": "brain_roads", "content": '{"brains":{}}', "target_path": "/etc/passwd"})
    assert code == 400 and not bad_dev["ok"]

    # Audit target never logs raw Dev Mode content
    tgt = srv.audit_target("/v1/brain/dev", {"lane": "ops", "kind": "dropin", "content": "SECRET_RAW_CONTENT_XYZ"})
    assert "SECRET_RAW_CONTENT_XYZ" not in tgt


# ---- 2. Easy-mode schema validation & argv rendering ---------------------------------------------------------------
def test_easy_mode_schema_validation_and_argv():
    valid = bf.validate_flags({
        "reasoning_effort": "high",
        "enable_thinking": True,
        "thinking_budget": 4096,
        "max_num_seqs": 16,
        "context_length": 32768,
        "gpu_memory_utilization": 0.9,
    })
    assert valid == {
        "reasoning_effort": "high",
        "enable_thinking": True,
        "thinking_budget": 4096,
        "max_num_seqs": 16,
        "context_length": 32768,
        "gpu_memory_utilization": 0.9,
    }

    assert bf.argv_flags_for("ops", "vllm", valid) == [
        "--max-num-seqs", "16",
        "--max-model-len", "32768",
        "--gpu-memory-utilization", "0.9",
    ]
    assert bf.argv_flags_for("crew", "sglang", valid) == [
        "--max-running-requests", "16",
        "--context-length", "32768",
        "--mem-fraction-static", "0.9",
    ]

    bad_cases = [
        {"unknown_key": 1},
        {"shell": "rm -rf /"},
        {"script": "echo hi"},
        {"password": "pw"},
        {"double_secure": True},
        {"reasoning_effort": "low; id"},
        {"reasoning_effort": "extreme"},
        {"enable_thinking": 1},
        {"enable_thinking": "true"},
        {"thinking_budget": True},
        {"thinking_budget": -1},
        {"thinking_budget": 40000},
        {"max_num_seqs": 0},
        {"max_num_seqs": 300},
        {"context_length": 1024},
        {"context_length": 2000000},
        {"gpu_memory_utilization": 0.05},
        {"gpu_memory_utilization": 0.99},
        {"gpu_memory_utilization": float("nan")},
        {"gpu_memory_utilization": math.inf},
        {"gpu_memory_utilization": True},
    ]
    for bad in bad_cases:
        with pytest.raises(ValueError):
            bf.validate_flags(bad)


# ---- 3. Model README reader ----------------------------------------------------------------------------------------
def test_read_lane_readme_valid_cap_symlink_and_missing(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    sd = tmp_path / "sd"
    sd.mkdir()
    env = {"CRISSA_PANEL_BRAIN_LIVE_PROBE": "0", "HOUSE_SYSTEMD_USER_DIR": str(sd)}

    # Missing README
    empty_dir = tmp_path / "empty_model"
    empty_dir.mkdir()
    e1 = dict(env, CRISSA_KNOWLEDGE_MODEL_DIRS=json.dumps({"ops": str(empty_dir)}))
    res = bf.read_lane_readme("ops", home, e1)
    assert res["ok"] is False and "No README.md" in res["error"]

    # Valid README discovered via krew-model.json for crew (no host paths leaked)
    crew_dir = tmp_path / "crew_model"
    crew_dir.mkdir()
    (crew_dir / "README.md").write_text("# Crew Model\nHello crew.\n", encoding="utf-8")
    (home / "krew-model.json").write_text(json.dumps({"path": str(crew_dir)}))
    res_crew = bf.read_lane_readme("crew", home, env)
    assert res_crew["ok"] is True and res_crew["lane"] == "crew" and "Hello crew." in res_crew["text"]
    assert res_crew["truncated"] is False
    assert "model_dir" not in res_crew and "path" not in res_crew
    assert str(tmp_path) not in json.dumps(res_crew)

    # flags_view exposes store filename only, never full host path
    fv = bf.flags_view("ops", home)
    assert fv["store"] == bf.OVERRIDES_FILE and str(tmp_path) not in json.dumps(fv)

    # 128 KB cap
    big_dir = tmp_path / "big_model"
    big_dir.mkdir()
    (big_dir / "README.md").write_text("A" * (140 * 1024), encoding="utf-8")
    e2 = dict(env, CRISSA_KNOWLEDGE_MODEL_DIRS=json.dumps({"ops": str(big_dir)}))
    res_big = bf.read_lane_readme("ops", home, e2)
    assert res_big["ok"] is True and res_big["truncated"] is True
    assert "[truncated at 128 KB]" in res_big["text"]

    # Symlink escape refused
    outside = tmp_path / "secret.md"
    outside.write_text("TOP SECRET", encoding="utf-8")
    sym_dir = tmp_path / "sym_model"
    sym_dir.mkdir()
    (sym_dir / "README.md").symlink_to(outside)
    e3 = dict(env, CRISSA_KNOWLEDGE_MODEL_DIRS=json.dumps({"ops": str(sym_dir)}))
    res_sym = bf.read_lane_readme("ops", home, e3)
    assert res_sym["ok"] is False and "escapes" in res_sym["error"].lower()


# ---- 4. Deterministic supervisor rollback --------------------------------------------------------------------------
def test_deterministic_rollback_on_easy_flags_and_dev_override(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    sd = tmp_path / "sd"
    sd.mkdir()
    env = {"CRISSA_PANEL_BRAIN_LIVE_PROBE": "0", "HOUSE_SYSTEMD_USER_DIR": str(sd)}
    refreshed = []

    # Seed initial good Easy-mode state
    res_ok = pb.apply_lane_flags(
        "ops",
        {"reasoning_effort": "medium", "max_num_seqs": 8},
        home=home,
        env=env,
        apply_fn=lambda ln, h, s: {"ok": True},
        refresh_post=lambda url, payload: refreshed.append((url, payload)),
        sync_refresh=True,
    )
    assert res_ok["ok"] is True and res_ok["rolled_back"] is False
    assert bf.get_lane_flags("ops", home)["max_num_seqs"] == 8
    mode = os.stat(bf.store_path(home)).st_mode
    assert stat.S_IMODE(mode) == 0o600

    # Fail apply -> exact prior file restored & rollback restart hook called
    rb_calls = []
    res_fail = pb.apply_lane_flags(
        "ops",
        {"max_num_seqs": 64},
        home=home,
        env=env,
        apply_fn=lambda ln, h, s: {"ok": False, "error": "OOM during brain test"},
        rollback_fn=lambda ln, h, s: rb_calls.append(ln) or {"restarted": True},
    )
    assert res_fail["ok"] is False and res_fail["rolled_back"] is True and res_fail["restored"] is True
    assert rb_calls == ["ops"]
    assert bf.get_lane_flags("ops", home)["max_num_seqs"] == 8

    # Exception in apply -> still rolled back deterministically
    rb_calls.clear()
    res_exc = pb.apply_lane_flags(
        "ops",
        {"max_num_seqs": 32},
        home=home,
        env=env,
        apply_fn=lambda ln, h, s: (_ for _ in ()).throw(RuntimeError("container crash")),
        rollback_fn=lambda ln, h, s: rb_calls.append(ln) or {"restarted": True},
    )
    assert res_exc["ok"] is False and res_exc["rolled_back"] is True and rb_calls == ["ops"]
    assert bf.get_lane_flags("ops", home)["max_num_seqs"] == 8

    # Dev-mode override: seed good brain-roads.json, then fail new edit -> restored cleanly
    good_roads = json.dumps({"boot": "ops1", "brains": {"ops1": {"start": ["docker", "start", "ops-old"], "stop": ["docker", "stop", "ops-old"]}}})
    r1 = pb.apply_dev_override("ops", "brain_roads", good_roads, home=home, env=env, apply_fn=lambda ln, h, s: {"ok": True})
    assert r1["ok"] is True

    bad_test_roads = json.dumps({"boot": "ops2", "brains": {"ops2": {"start": ["docker", "start", "ops-bad"], "stop": ["docker", "stop", "ops-bad"]}}})
    rb_calls.clear()
    r2 = pb.apply_dev_override(
        "ops", "brain_roads", bad_test_roads, home=home, env=env,
        apply_fn=lambda ln, h, s: {"ok": False, "error": "new brain failed probe"},
        rollback_fn=lambda ln, h, s: rb_calls.append(ln) or {"restarted": True},
    )
    assert r2["ok"] is False and r2["rolled_back"] is True and rb_calls == ["ops"]
    restored = json.loads((home / "brain-roads.json").read_text(encoding="utf-8"))
    assert restored["boot"] == "ops1"


# ---- 5. Dev Mode validation & backup restore -----------------------------------------------------------------------
def test_dev_mode_validation_and_refusals(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    sd = tmp_path / "sd"
    sd.mkdir()
    env = {"HOUSE_SYSTEMD_USER_DIR": str(sd)}

    info = bf.inspect_lane_dev("ops", home, env)
    assert info["ok"] is True and info["unit"] == "ops.service"
    assert all(x["read_only"] for x in info["read_only_files"])
    assert all(not x["read_only"] for x in info["editable_files"])

    # Reject shipped kit target / explicit target_path / invalid kind
    with pytest.raises(ValueError):
        bf.save_dev_override("ops", "brain_roads", '{"brains":{}}', home, env, target_path=str(ROOT / "scripts" / "start-ops.sh"))
    with pytest.raises(ValueError):
        bf.save_dev_override("ops", "start_script", "echo hi", home, env)
    with pytest.raises(ValueError):
        bf.save_dev_override("ops", "../etc/passwd", "x", home, env)

    # Reject bad JSON and bad systemd drop-in (errors sanitized: no raw secret snippets leaked)
    with pytest.raises(ValueError):
        bf.save_dev_override("ops", "brain_roads", "{not json", home, env)
    with pytest.raises(ValueError):
        bf.save_dev_override("ops", "dropin", "Environment=FOO=1\n", home, env)  # missing [Service]
    with pytest.raises(ValueError) as exc_dir:
        bf.save_dev_override("ops", "dropin", "[Service]\nExecStart=/bin/sh -c SECRET_SNIPPET_ZZZ\n", home, env)
    assert "SECRET_SNIPPET_ZZZ" not in str(exc_dir.value)
    assert "Line 2" in str(exc_dir.value)
    with pytest.raises(ValueError) as exc_var:
        bf.save_dev_override("ops", "dropin", "[Service]\nEnvironment=BAD-KEY-XYZ=1\n", home, env)
    assert "BAD-KEY-XYZ" not in str(exc_var.value)

    # Valid drop-in + backup + restore_backup
    d1 = bf.save_dev_override("ops", "dropin", "[Service]\nEnvironment=OPS_MAX_SEQS=8\n", home, env)
    assert d1["ok"] is True
    d2 = bf.save_dev_override("ops", "dropin", "[Service]\nEnvironment=OPS_MAX_SEQS=16\n", home, env)
    assert d2["backup"] and Path(d2["backup"]).is_file()
    bf.restore_backup(d2["backup"], home=home, env=env)
    assert "OPS_MAX_SEQS=8" in Path(d1["path"]).read_text(encoding="utf-8")

    # User script checked with bash -n
    with pytest.raises(ValueError, match="bash -n"):
        bf.save_dev_override("ops", "user_script", "if true; then\necho broken\n", home, env)
    s_ok = bf.save_dev_override("ops", "user_script", "#!/usr/bin/env bash\necho ok\n", home, env)
    assert s_ok["ok"] is True and Path(s_ok["path"]).is_file()


# ---- 6. adjust_brain_lane tool -------------------------------------------------------------------------------------
def test_adjust_brain_lane_tool_proposal_and_confirm(tmp_path, monkeypatch):
    manifest = json.loads((ROOT / "modules" / "tools" / "adjust_brain_lane" / "tool.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "crissa-tool/v1"
    assert manifest["id"] == "adjust_brain_lane"
    assert manifest["switch"] == {"env": "CRISSA_PANEL_BRAIN_FLAGS", "default": "off"}
    assert manifest["permissions"]["approves_for_person"] is True
    assert manifest["permissions"]["office"] == "needs_yes"
    raw_m = json.dumps(manifest).lower()
    assert " her " not in raw_m and " she " not in raw_m

    monkeypatch.setenv("CRISSA_PANEL_BRAIN_FLAGS", "1")
    monkeypatch.setattr(bfc, "READ_FN", lambda lane: {"max_num_seqs": 8, "reasoning_effort": "medium"})
    applied = []
    monkeypatch.setattr(bfc, "APPLY_FN", lambda lane, flags: applied.append((lane, flags)) or {"ok": True})
    monkeypatch.setattr(bfc, "OFFICE_CHECK_FN", lambda: False)

    # Hard-reject raw script, unknown keys, passwords, Double Secure
    assert bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 8}, "script": "rm -rf /"}).startswith("REFUSED")
    assert bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 8}, "password": "pw"}).startswith("REFUSED")
    assert bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 8}, "double_secure": True}).startswith("REFUSED")
    assert bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"bogus": 1}}).startswith("REFUSED")

    # Proposal-only when confirm omitted/false -> writes nothing
    prop = bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 16, "reasoning_effort": "high"}})
    assert prop.startswith("PROPOSAL") and "8 -> 16" in prop and "medium -> high" in prop
    assert "automatic" in prop.lower() and "rolls back" in prop.lower()
    assert applied == []

    # Non-user blocked on confirm=True (uses brain_flags_call's own per-thread asker state)
    bfc.note_asker("guest", False)
    ref_guest = bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 16}, "confirm": True})
    assert ref_guest.startswith("REFUSED") and applied == []

    # Office mode blocks without explicit CP approval
    bfc.note_asker("bau", True)
    monkeypatch.setattr(bfc, "OFFICE_CHECK_FN", lambda: True)
    ref_off = bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 16}, "confirm": True})
    assert ref_off.startswith("REFUSED") and "Office" in ref_off and applied == []

    # Confirmed User in Home mode applies cleanly
    monkeypatch.setattr(bfc, "OFFICE_CHECK_FN", lambda: False)
    done = bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 16}, "confirm": True})
    assert done.startswith("APPLIED") and applied == [("ops", {"max_num_seqs": 16})]

    # Rollback surfaced honestly
    monkeypatch.setattr(bfc, "APPLY_FN", lambda lane, flags: {"ok": False, "rolled_back": True, "error": "probe failed"})
    rb = bfc.run("adjust_brain_lane", {"lane": "ops", "flags": {"max_num_seqs": 32}, "confirm": True})
    assert rb.startswith("ROLLED BACK") and "probe failed" in rb


def test_adjust_brain_lane_thread_isolation_job_trust_and_office_fail_closed(monkeypatch):
    import threading
    from crissa_bridge import job_trust

    # ear_bridge wires brain_flags_call.note_asker beside camera_call.note_asker
    eb_src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert "brain_flags_call.note_asker(level, user_voice)" in eb_src

    # job_trust fails closed even when asker is a live User
    bfc.note_asker("bau", True)
    assert bfc._is_user() is True
    with job_trust.active():
        assert bfc._is_user() is False
    assert bfc._is_user() is True

    # Per-thread isolation: guest thread never clobbers User thread
    cc.note_asker("guest", False)  # ensure calculate_call global state is NOT consulted
    assert bfc._is_user() is True
    results = {}
    barrier = threading.Barrier(2)

    def worker(name, level, voice):
        bfc.note_asker(level, voice)
        barrier.wait(timeout=3.0)
        results[name] = bfc._is_user()

    t1 = threading.Thread(target=worker, args=("user", "bau", True))
    t2 = threading.Thread(target=worker, args=("guest", "guest", False))
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)
    assert results == {"user": True, "guest": False}

    # _office_active() fails closed on exception
    monkeypatch.setattr(bfc, "OFFICE_CHECK_FN", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert bfc._office_active() is True
    monkeypatch.setattr(bfc, "OFFICE_CHECK_FN", None)
    import crissa_privacy_mode as pm
    monkeypatch.setattr(pm, "mode", lambda *a, **k: (_ for _ in ()).throw(OSError("unreadable")))
    assert bfc._office_active() is True


def test_default_override_apply_and_rollback_stored_pair_and_systemd(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    sd = tmp_path / "sd"
    sd.mkdir()
    env = {"CRISSA_PANEL_BRAIN_LIVE_PROBE": "0", "HOUSE_SYSTEMD_USER_DIR": str(sd)}

    class FakeWorld:
        def __init__(self, *, run_rc=0, restart_ok=True, serving_after=True, card_clear=True):
            self.home = home
            self.calls = []
            self.run_rc = run_rc
            self.restart_ok = restart_ok
            self.serving_after = serving_after
            self.card_clear = card_clear
            self._t = 0.0

        def run(self, argv, timeout=180.0):
            self.calls.append(("run", list(argv)))
            return self.run_rc, "ok" if self.run_rc == 0 else "boom"

        def restart(self, unit):
            self.calls.append(("restart", unit))
            return self.restart_ok, "" if self.restart_ok else "unit failed"

        def serving(self):
            return {"answering": not self.card_clear}

        def card_servers(self, port):
            return [] if self.card_clear else [1234]

        def touch_switch(self):
            pass

        def now(self):
            self._t += 1.0
            return self._t

        def sleep(self, s):
            self._t += s

        def http(self, url, body=None, key=""):
            self.calls.append(("http", url))
            return (200, {}) if self.serving_after else (0, {})

    class FakeRoads:
        def __init__(self, store):
            self._store = store

        def load(self, _h):
            return self._store

        def row_of(self, store, keys):
            for k in keys:
                if k in store["brains"]:
                    return k, store["brains"][k]
            return None, None

    # 1. Container stored-pair Ops: stop -> wait_card -> start -> probe -> test
    roads = FakeRoads({
        "boot": "ops1",
        "brains": {"ops1": {"start": ["docker", "start", "ops-c"], "stop": ["docker", "stop", "ops-c"], "whole": True}},
    })
    w1 = FakeWorld()
    ok1 = pb._default_override_apply("ops", home, env, w1, roads=roads, test_fn=lambda w, ac: {"ok": True}, probe_fn=lambda w, u: True)
    assert ok1["ok"] is True and ok1["road"] == "stored_pair"
    assert ("run", ["docker", "stop", "ops-c"]) in w1.calls
    assert ("run", ["docker", "start", "ops-c"]) in w1.calls

    # 2. Container stored-pair Ops rollback verifies recovery truthfully
    w_rb_ok = FakeWorld(serving_after=True)
    rb_ok = pb._default_override_rollback("ops", home, env, w_rb_ok, roads=roads, probe_fn=lambda w, u: True)
    assert rb_ok["restarted"] is True and rb_ok["rollback_recovered"] is True
    w_rb_bad = FakeWorld(serving_after=False)
    rb_bad = pb._default_override_rollback("ops", home, env, w_rb_bad, roads=roads, probe_fn=lambda w, u: False)
    assert rb_bad["restarted"] is True and rb_bad["rollback_recovered"] is False

    # 3. Systemd Ops + synced 99-user-override.conf rollback on failed brain_test
    empty_roads = FakeRoads({"boot": "", "brains": {}})
    dropin = sd / "ops.service.d" / "99-user-override.conf"
    dropin.parent.mkdir(parents=True, exist_ok=True)
    dropin.write_text("[Service]\nEnvironment=OPS_MAX_NUM_SEQS=4\n", encoding="utf-8")
    pb.apply_lane_flags(
        "ops", {"max_num_seqs": 4}, home=home, env=env,
        apply_fn=lambda ln, h, s: {"ok": True},
    )
    w_sys = FakeWorld()
    r_fail = pb.apply_lane_flags(
        "ops", {"max_num_seqs": 32}, home=home, env=env,
        world=w_sys, roads=empty_roads,
        test_fn=lambda w, ac: {"ok": False, "error": "bad tool call"},
        probe_fn=lambda w, u: True,
    )
    assert r_fail["ok"] is False and r_fail["rolled_back"] is True and r_fail["rollback_recovered"] is True
    assert bf.get_lane_flags("ops", home)["max_num_seqs"] == 4
    assert "OPS_MAX_NUM_SEQS=4" in dropin.read_text(encoding="utf-8")
    assert len([c for c in w_sys.calls if c[0] == "restart"]) == 2  # apply restart + rollback restart

    # 4. Systemd Crew restarts unit AND probes Crew endpoint (never silently skips!)
    w_crew_ok = FakeWorld()
    c_ok = pb._default_override_apply("crew", home, env, w_crew_ok, probe_fn=lambda w, u: True)
    assert c_ok["ok"] is True and c_ok["probed"] is True and any(c[0] == "restart" for c in w_crew_ok.calls)
    w_crew_bad = FakeWorld()
    c_bad = pb._default_override_apply("crew", home, env, w_crew_bad, probe_fn=lambda w, u: False)
    assert c_bad["ok"] is False and "health probe" in c_bad["error"]


def test_ui_js_invariants():
    brain_js = (ROOT / "display" / "crissa-panel-brain.js").read_text(encoding="utf-8")
    v2_js = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
    panel_html = (ROOT / "display" / "crissa-panel.html").read_text(encoding="utf-8")

    assert "bBrainDevMode" in brain_js
    assert "bDevMode" in panel_html  # untouched
    assert "innerHTML" not in brain_js
    assert "Model README" in brain_js
    assert "Apply & test (auto-rollback)" in brain_js
    assert "parseStrictInt" in brain_js and "parseStrictFloat" in brain_js
    assert "easyDraft" in brain_js and "devDraft" in brain_js
    assert "it.brain_inspect" in v2_js
    assert 'if(u&&!(it&&it.brain_log))' in v2_js


def test_panel_v2_separates_pocket_and_kokoro_voice_labels():
    import crissa_panel_v2 as v2
    cfg = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text(encoding="utf-8"))
    svcs = [
        {"unit": "crissa-pocket", "active": "active", "label": "Pocket"},
        {"unit": "crissa-tts", "active": "inactive", "label": "Kokoro"},
        {"unit": "crissa-turbo", "active": "inactive", "label": "Turbo"},
        {"unit": "crissa-aligner", "active": "active", "label": "Aligner"},
    ]
    out = v2.view(cfg, svcs, env={})
    core = [t for t in out["tabs"] if t["id"] == "core"][0]
    speak = [it for it in core["items"] if it.get("col") == "speak"]
    shown = [it.get("shown") for it in speak]
    assert shown.count("Voice") == 1, shown
    assert "Voice (Kokoro)" in shown, shown
    assert "Voice on the card" in shown, shown


def test_panel_v2_brain_chip_jumps_to_lane_and_crew_hint_present():
    v2js = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
    bjs = (ROOT / "display" / "crissa-panel-brain.js").read_text(encoding="utf-8")
    assert 'data-lane-btn="' in v2js
    assert 'data-lane-hint' in bjs and "Start it on the Krew tab" in bjs
