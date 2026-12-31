"""Build 32 §3 offline tests: Dynamic Model Registry, `model-pull` skill, `model_registry` tool & CP routes."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import stat
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_models_registry as mr
import crissa_panel_brain as pb
from crissa_bridge import display_call, job_trust, model_registry_call, skills

PIN_REV = "0123456789abcdef0123456789abcdef01234567"
PIN_IMG = "vllm/vllm-openai@sha256:" + "a" * 64


def _load_panel_server():
    spec = importlib.util.spec_from_file_location("panel_srv_b32_s3", ROOT / "scripts" / "crissa-panel-server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_model_dir(mroot: Path, name: str, payload: bytes = b"x" * 4096) -> Path:
    d = mroot / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.json").write_text('{"model_type":"qwen"}\n', encoding="utf-8")
    (d / "weights.safetensors").write_bytes(payload)
    return d


def _setup_env(monkeypatch, tmp_path: Path, *, enabled: bool = True) -> tuple[Path, Path]:
    home = tmp_path / "state"
    home.mkdir(parents=True, exist_ok=True)
    mroot = tmp_path / "models"
    mroot.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.setenv("CRISSA_MODELS_ROOT", str(mroot))
    monkeypatch.setenv("CRISSA_MODELS_REGISTRY", "1" if enabled else "0")
    monkeypatch.setenv("CRISSA_PANEL_BRAIN", "1")
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_LIVE_PROBE", "0")
    monkeypatch.setenv("CRISSA_PANEL_AUDIT", "1")
    return home, mroot


def _http_json(url: str, *, method: str = "GET", body: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Host": "127.0.0.1"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


# ---- 1. Kill switch inertness -----------------------------------------------------------------------------------------
def test_switch_zero_inertness(monkeypatch, tmp_path):
    home, _mroot = _setup_env(monkeypatch, tmp_path, enabled=False)
    reg_file = home / mr.REGISTRY_FILE
    reg_file.write_text(json.dumps({
        "version": 1,
        "entries": [{
            "id": "secret-cand", "repo": "org/model", "revision": PIN_REV,
            "local_path": "", "engine": "vllm", "engine_image_digest": PIN_IMG,
            "flags": {}, "licence": "Apache-2.0", "use_restriction_accepted": True,
            "status": "candidate", "test_summary": "", "size_bytes": 100,
        }],
    }), encoding="utf-8")
    before_bytes = reg_file.read_bytes()

    # merged_view reads only tested-pulls.json and ignores models-registry.json when off.
    mv = mr.merged_view(home)
    assert mv["registry_on"] is False
    assert all(e["status"] == "tested-default" for e in mv["entries"])
    assert all(e["id"] != "secret-cand" for e in mv["entries"])
    assert reg_file.read_bytes() == before_bytes

    # brain view() does not expose registry_on.
    bv = pb.view(home)
    assert not bv.get("registry_on")

    # model-pull skill is hidden when off.
    loaded_names = [s["name"] for s in skills.load()]
    assert "model-pull" not in loaded_names

    # model_registry tool is not offered when off.
    monkeypatch.setenv("CRISSA_BRIDGE_DISPLAY", "1")
    offered = [((t or {}).get("function") or {}).get("name") for t in display_call.tools("")]
    assert "model_registry" not in offered
    assert model_registry_call.handles("model_registry") is False

    # Panel GET/POST /v1/brain/registry return 404.
    ps = _load_panel_server()
    ps.CFG = {"_state": str(home), "host": "127.0.0.1"}
    ps.RULES = ps.zu.Rules.from_conf(ps.CFG)
    ps.POWER = ps.Power(ps.CFG, ps.RULES)
    assert ps.brain_registry_get()[0] == 404
    assert ps.brain_registry_post({"action": "retire", "id": "secret-cand"})[0] == 404


# ---- 2. model-pull skill & manifest hygiene ---------------------------------------------------------------------------
def test_model_pull_skill_and_manifest(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path, enabled=True)
    sk_path = ROOT / "modules" / "ear" / "skills" / "model-pull" / "SKILL.md"
    raw = sk_path.read_text(encoding="utf-8")
    parsed = skills.parse(raw)
    assert parsed is not None
    assert parsed["name"] == "model-pull"
    assert parsed["description"].startswith("Use when")
    assert 20 <= len(parsed["description"]) <= 300
    assert parsed["tools"] == ["model_registry"]
    assert len(parsed["body"]) <= skills.BODY_MAX
    assert not re.search(r"\b(her|she)\b", raw, re.I)

    loaded_names = [s["name"] for s in skills.load()]
    assert "model-pull" in loaded_names

    manifest_path = ROOT / "modules" / "tools" / "model_registry" / "tool.json"
    manifest_raw = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(manifest_raw)
    assert manifest["schema"] == "crissa-tool/v1"
    assert manifest["id"] == "model_registry"
    assert manifest["switch"] == {"env": "CRISSA_MODELS_REGISTRY", "default": "off"}
    assert manifest["permissions"]["office"] == "needs_yes"
    assert not re.search(r"\b(her|she)\b", manifest_raw, re.I)


# ---- 3. Inspect & Gate (zero download) --------------------------------------------------------------------------------
def test_inspect_and_gate_disk_and_licence(monkeypatch, tmp_path):
    home, _mroot = _setup_env(monkeypatch, tmp_path, enabled=True)

    # Pass case.
    ok_res = mr.inspect_candidate(
        "org/good-model", PIN_REV, need_gb=10.0, licence="Apache-2.0",
        use_restriction=True, use_restriction_accepted=True,
        home=home, disk_fn=lambda _p: (50.0, int(80 * 1e9)),
    )
    assert ok_res["ok"] is True
    assert ok_res["can_pull"] is True
    assert ok_res["downloaded"] is False

    # Disk >= 89% blocked.
    pct_bad = mr.inspect_candidate(
        "org/good-model", PIN_REV, need_gb=5.0, licence="Apache-2.0",
        home=home, disk_fn=lambda _p: (89.0, int(100 * 1e9)),
    )
    assert pct_bad["can_pull"] is False
    assert any("89%" in b for b in pct_bad["blockers"])

    # Free <= 45 GB blocked.
    free_bad = mr.inspect_candidate(
        "org/good-model", PIN_REV, need_gb=5.0, licence="Apache-2.0",
        home=home, disk_fn=lambda _p: (40.0, int(45 * 1e9)),
    )
    assert free_bad["can_pull"] is False
    assert any("45 GB" in b for b in free_bad["blockers"])

    # Free < need_gb + margin_gb blocked.
    room_bad = mr.inspect_candidate(
        "org/good-model", PIN_REV, need_gb=60.0, margin_gb=2.0, licence="Apache-2.0",
        home=home, disk_fn=lambda _p: (40.0, int(55 * 1e9)),
    )
    assert room_bad["can_pull"] is False
    assert any("below required" in b for b in room_bad["blockers"])

    # Missing use_restriction tick blocked.
    lic_bad = mr.inspect_candidate(
        "org/good-model", PIN_REV, need_gb=5.0, licence="OpenRAIL",
        use_restriction=True, use_restriction_accepted=False,
        home=home, disk_fn=lambda _p: (40.0, int(80 * 1e9)),
    )
    assert lic_bad["can_pull"] is False
    assert any("use restriction" in b for b in lic_bad["blockers"])

    # Unpinned revision rejected.
    with pytest.raises(ValueError):
        mr.inspect_candidate("org/good-model", "main", need_gb=1.0, licence="Apache-2.0",
                             home=home, disk_fn=lambda _p: (40.0, int(80 * 1e9)))


# ---- 4. Add entry, permissions, backups & path hygiene ----------------------------------------------------------------
def test_add_entry_containment_and_backup(monkeypatch, tmp_path):
    home, mroot = _setup_env(monkeypatch, tmp_path, enabled=True)
    d1 = _make_model_dir(mroot, "cand-alpha", b"a" * 2048)

    res1 = mr.add_entry(
        "cand-alpha", "org/alpha", PIN_REV, str(d1), "vllm", PIN_IMG,
        flags={"max_num_seqs": 4}, licence="Apache-2.0", use_restriction_accepted=True,
        home=home,
    )
    assert res1["ok"] is True
    assert res1["entry"]["status"] == "candidate"
    assert res1["entry"]["local_path"] == "cand-alpha"
    reg_p = home / mr.REGISTRY_FILE
    assert stat.S_IMODE(os.stat(reg_p).st_mode) == 0o600

    # Second write creates dated backup.
    res2 = mr.add_entry(
        "cand-beta", "org/beta", PIN_REV, str(_make_model_dir(mroot, "cand-beta")), "sglang",
        "lmsysorg/sglang@sha256:" + "b" * 64, licence="Apache-2.0", home=home,
    )
    assert res2["backup"] and Path(res2["backup"]).is_file()

    # Refuses clobbering read-only tested-default id.
    with pytest.raises(ValueError):
        mr.add_entry("qwen4", "org/fake", PIN_REV, str(d1), "vllm", PIN_IMG, licence="Apache-2.0", home=home)

    # Refuses path escape outside models root.
    outside = tmp_path / "outside-model"
    outside.mkdir()
    with pytest.raises(ValueError):
        mr.add_entry("escape-1", "org/x", PIN_REV, str(outside), "vllm", PIN_IMG, home=home)

    # Refuses symlink inside models root pointing outside.
    sym = mroot / "sym-escape"
    sym.symlink_to(outside)
    with pytest.raises(ValueError):
        mr.add_entry("escape-2", "org/x", PIN_REV, str(sym), "vllm", PIN_IMG, home=home)

    # Path hygiene: unrelated absolute path in registry never leaks in merged_view.
    raw = json.loads(reg_p.read_text(encoding="utf-8"))
    raw["entries"].append({
        "id": "leak-test", "repo": "org/leak", "revision": PIN_REV,
        "local_path": "/etc/secret/dir", "engine": "vllm", "engine_image_digest": PIN_IMG,
        "flags": {}, "licence": "Apache-2.0", "use_restriction_accepted": True,
        "status": "candidate", "test_summary": "", "size_bytes": 1,
    })
    reg_p.write_text(json.dumps(raw), encoding="utf-8")
    mv = mr.merged_view(home)
    leak_row = next(e for e in mv["entries"] if e["id"] == "leak-test")
    assert leak_row["local_path"] == ""


# ---- 5. Qualification loop: argv, bounded retries, refresh & fail-closed rollback -------------------------------------
def test_qualify_pass_with_bounded_retry_and_refresh(monkeypatch, tmp_path):
    home, mroot = _setup_env(monkeypatch, tmp_path, enabled=True)
    d = _make_model_dir(mroot, "cand-qual")
    mr.add_entry(
        "cand-qual", "org/qual", PIN_REV, str(d), "vllm", PIN_IMG,
        flags={"max_num_seqs": 16}, licence="Apache-2.0", use_restriction_accepted=True, home=home,
    )

    seen_argvs = []
    events = []

    def run_attempt(argv, _entry, flags, attempt):
        seen_argvs.append(argv)
        events.append(("attempt", attempt, flags.get("max_num_seqs")))
        if attempt == 1:
            return {"ok": False, "stderr": "OOM with max-num-seqs 16", "retryable": True}
        return {"ok": True, "summary": "answer/tool/side-ask/speed passed"}

    def adjust(*, stderr, flags, entry, attempt):
        assert "max-num-seqs" in stderr
        return {"max_num_seqs": 4}

    res = mr.qualify_entry(
        "cand-qual", home=home, max_retries=99, network_mode="loopback", port=8011,
        snapshot_fn=lambda: {"prev": "qwen4"},
        stop_candidate_fn=lambda name: events.append(("stop", name)),
        run_attempt_fn=run_attempt,
        restore_fn=lambda snap: events.append(("restore", snap["prev"])),
        verify_restored_fn=lambda _snap: True,
        adjust_flags_fn=adjust,
        refresh_fn=lambda: events.append(("refresh", "models")),
    )
    assert res["ok"] is True
    assert res["status"] == "verified"
    assert res["attempts"] == 2
    assert res["refresh_triggered"] is True
    assert res["restored"] is True
    assert ("restore", "qwen4") in events
    assert ("refresh", "models") in events
    # Verify :ro weights mount, loopback publish, and pinned digest.
    argv0 = seen_argvs[0]
    assert argv0[0] == "docker"
    assert "%s:/model:ro" % d.resolve() in argv0
    assert "127.0.0.1:8011:8011" in argv0
    assert PIN_IMG in argv0
    assert "--max-num-seqs" in seen_argvs[1] and "4" in seen_argvs[1]


def test_qualify_max_retries_cap_invalid_adjustment_and_fail_closed_rollback(monkeypatch, tmp_path):
    home, mroot = _setup_env(monkeypatch, tmp_path, enabled=True)
    d = _make_model_dir(mroot, "cand-fail")
    mr.add_entry("cand-fail", "org/fail", PIN_REV, str(d), "vllm", PIN_IMG, licence="Apache-2.0", home=home)

    # Hard-capped at 3 attempts even when caller passes max_retries=10.
    calls = []
    res = mr.qualify_entry(
        "cand-fail", home=home, max_retries=10,
        snapshot_fn=lambda: {"prev": "qwen4"},
        stop_candidate_fn=lambda n: calls.append(("stop", n)),
        run_attempt_fn=lambda _argv, _e, _f, att: (calls.append(("run", att)) or {"ok": False, "stderr": "bad flag", "retryable": True}),
        restore_fn=lambda s: calls.append(("restore", s["prev"])),
        verify_restored_fn=lambda _s: True,
        adjust_flags_fn=lambda **_kw: {"max_num_seqs": 2},
    )
    assert res["ok"] is False
    assert res["status"] == "failed"
    assert res["rolled_back"] is True
    assert res["rollback_recovered"] is True
    assert res["attempts"] == mr.MAX_QUALIFY_RETRIES == 3
    assert ("restore", "qwen4") in calls

    # Invalid/raw flag adjustment is rejected immediately and rolled back.
    res_bad_adj = mr.qualify_entry(
        "cand-fail", home=home, max_retries=3,
        snapshot_fn=lambda: {"prev": "qwen4"},
        stop_candidate_fn=lambda _n: None,
        run_attempt_fn=lambda _a, _e, _f, _t: {"ok": False, "stderr": "err", "retryable": True},
        restore_fn=lambda _s: None,
        verify_restored_fn=lambda _s: True,
        adjust_flags_fn=lambda **_kw: {"shell": "rm -rf /"},
    )
    assert res_bad_adj["ok"] is False
    assert res_bad_adj["rolled_back"] is True
    assert res_bad_adj["attempts"] == 1
    assert "Rejected flag adjustment" in res_bad_adj["error"]


# ---- 6. Promote / Replace / Retire / Delete ---------------------------------------------------------------------------
def test_promote_retire_and_delete_guards(monkeypatch, tmp_path):
    home, mroot = _setup_env(monkeypatch, tmp_path, enabled=True)
    d_old = _make_model_dir(mroot, "old-ver", b"o" * 3000)
    d_new = _make_model_dir(mroot, "new-ver", b"n" * 5000)
    mr.add_entry("old-ver", "org/old", PIN_REV, str(d_old), "vllm", PIN_IMG, licence="Apache-2.0", home=home)
    mr.add_entry("new-ver", "org/new", PIN_REV, str(d_new), "vllm", PIN_IMG, licence="Apache-2.0", home=home)

    # Promote refuses candidate.
    with pytest.raises(ValueError):
        mr.promote_entry("new-ver", home=home)

    # Qualify new-ver to verified.
    qres = mr.qualify_entry(
        "new-ver", home=home, run_attempt_fn=lambda _a, _e, _f, _t: {"ok": True},
        restore_fn=lambda _s: None, verify_restored_fn=lambda _s: True,
        refresh_fn=lambda: None,
    )
    assert qres["status"] == "verified"

    # Promote verified entry and replace old-ver (retires old-ver, keeps weights).
    pres = mr.promote_entry("new-ver", replace_id="old-ver", home=home)
    assert pres["ok"] is True and pres["replaced"] == "old-ver"
    assert d_old.is_dir()
    old_row = next(e for e in mr.load_registry(home)["entries"] if e["id"] == "old-ver")
    assert old_row["status"] == "retired"

    # Delete refuses without strict confirm_delete=True and matching confirm_id.
    with pytest.raises(ValueError):
        mr.delete_entry("old-ver", confirm_delete=1, confirm_id="old-ver", home=home)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        mr.delete_entry("old-ver", confirm_delete=True, confirm_id="wrong", home=home)

    # Delete refuses tested-default.
    with pytest.raises(ValueError):
        mr.delete_entry("qwen4", confirm_delete=True, confirm_id="qwen4", home=home)

    # Delete refuses active serving model (by id or path).
    with pytest.raises(ValueError):
        mr.delete_entry("old-ver", confirm_delete=True, confirm_id="old-ver", home=home, active_id="old-ver")
    with pytest.raises(ValueError):
        mr.delete_entry("old-ver", confirm_delete=True, confirm_id="old-ver", home=home, active_path=str(d_old))

    # Delete refuses symlink swap after registration.
    outside = tmp_path / "ext-target"
    outside.mkdir()
    d_sym = _make_model_dir(mroot, "sym-swap")
    mr.add_entry("sym-swap", "org/sym", PIN_REV, str(d_sym), "vllm", PIN_IMG, licence="Apache-2.0", home=home)
    (d_sym / "config.json").unlink()
    (d_sym / "weights.safetensors").unlink()
    d_sym.rmdir()
    d_sym.symlink_to(outside)
    with pytest.raises(ValueError):
        mr.delete_entry("sym-swap", confirm_delete=True, confirm_id="sym-swap", home=home)
    assert outside.is_dir()

    # Delete succeeds with strict confirm and reports exact freed_bytes/freed_gb.
    expected_bytes = sum(p.stat().st_size for p in d_old.rglob("*") if p.is_file())
    dres = mr.delete_entry("old-ver", confirm_delete=True, confirm_id="old-ver", home=home)
    assert dres["ok"] is True and dres["deleted"] is True
    assert dres["freed_bytes"] == expected_bytes
    assert dres["freed_gb"] == round(expected_bytes / 1e9, 3)
    assert not d_old.exists()


# ---- 7. model_registry bridge tool gates & proposal -------------------------------------------------------------------
def test_model_registry_tool_gates_and_proposal(monkeypatch, tmp_path):
    home, _mroot = _setup_env(monkeypatch, tmp_path, enabled=True)
    posted = []
    monkeypatch.setattr(model_registry_call, "READ_FN", lambda: {
        "entries": [{"id": "cand-x", "status": "candidate", "size_gb": 12.5, "licence": "Apache-2.0", "active": False}],
    })
    monkeypatch.setattr(model_registry_call, "POST_FN", lambda payload: (posted.append(payload) or {"ok": True, "freed_gb": 12.5}))
    monkeypatch.setattr(model_registry_call, "OFFICE_CHECK_FN", lambda: False)
    monkeypatch.setattr(job_trust, "on", lambda: False)

    # Proposal-only without confirm=True.
    prop = model_registry_call.run("model_registry", {"action": "delete", "id": "cand-x"})
    assert prop.startswith("PROPOSAL") and "12.50 GB" in prop and "Apache-2.0" in prop
    assert posted == []

    # Non-boolean confirm rejected.
    bad_c = model_registry_call.run("model_registry", {"action": "delete", "id": "cand-x", "confirm": "yes", "confirm_id": "cand-x"})
    assert bad_c.startswith("REFUSED") and posted == []

    # Forbidden keys rejected.
    for fk in ("shell", "password", "double_secure"):
        out = model_registry_call.run("model_registry", {"action": "list", fk: "x"})
        assert out.startswith("REFUSED")

    # Per-thread asker isolation.
    model_registry_call.note_asker("bau", True)
    other_thread_ok = {}

    def worker():
        other_thread_ok["res"] = model_registry_call.run("model_registry", {
            "action": "retire", "id": "cand-x", "confirm": True,
        })

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert other_thread_ok["res"].startswith("REFUSED")
    assert posted == []

    # job_trust.on() blocks even on live User thread.
    monkeypatch.setattr(job_trust, "on", lambda: True)
    jt_res = model_registry_call.run("model_registry", {"action": "retire", "id": "cand-x", "confirm": True})
    assert jt_res.startswith("REFUSED") and "identified live User" in jt_res
    assert posted == []
    monkeypatch.setattr(job_trust, "on", lambda: False)

    # Office exception fails closed.
    def boom():
        raise RuntimeError("office check down")

    monkeypatch.setattr(model_registry_call, "OFFICE_CHECK_FN", boom)
    off_res = model_registry_call.run("model_registry", {"action": "retire", "id": "cand-x", "confirm": True})
    assert off_res.startswith("REFUSED") and "Office mode" in off_res
    assert posted == []

    # Confirmed live non-Office User posts loopback mutation.
    monkeypatch.setattr(model_registry_call, "OFFICE_CHECK_FN", lambda: False)
    ok_del = model_registry_call.run("model_registry", {
        "action": "delete", "id": "cand-x", "confirm": True, "confirm_id": "cand-x",
    })
    assert ok_del.startswith("DELETED:")
    assert len(posted) == 1 and posted[0]["confirm_delete"] is True


# ---- 8. Panel HTTP routes & face_refused gating -----------------------------------------------------------------------
def test_panel_registry_routes_and_face_gate(monkeypatch, tmp_path):
    home, mroot = _setup_env(monkeypatch, tmp_path, enabled=True)
    d = _make_model_dir(mroot, "panel-cand", b"p" * 2048)

    ps = _load_panel_server()
    ps.CFG = {"_state": str(home), "host": "127.0.0.1"}
    ps.RULES = ps.zu.Rules.from_conf(ps.CFG)
    ps.POWER = ps.Power(ps.CFG, ps.RULES)

    bv = pb.view(home)
    assert bv.get("registry_on") is True
    assert bv.get("registry", {}).get("registry_on") is True

    srv = ThreadingHTTPServer(("127.0.0.1", 0), ps.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        base = "http://127.0.0.1:%d" % port
        st, got = _http_json(base + "/v1/brain/registry")
        assert st == 200 and got["registry_on"] is True

        # Add candidate via POST.
        st, added = _http_json(base + "/v1/brain/registry", method="POST", body={
            "action": "add", "id": "panel-cand", "repo": "org/panel", "revision": PIN_REV,
            "local_path": str(d), "engine": "vllm", "engine_image_digest": PIN_IMG,
            "licence": "Apache-2.0", "use_restriction_accepted": True,
        })
        assert st == 200 and added["ok"] is True

        # Face gate refusal blocks mutating POST.
        monkeypatch.setattr(ps, "face_refused", lambda _p, _b: {"ok": False, "face": "refused", "error": "face not seen"})
        st, ref = _http_json(base + "/v1/brain/registry", method="POST", body={
            "action": "delete", "id": "panel-cand", "confirm_delete": True, "confirm_id": "panel-cand",
        })
        assert st == 200 and ref.get("face") == "refused"
        monkeypatch.setattr(ps, "face_refused", lambda _p, _b: None)

        # Qualify without configured runner is non-destructive (501, rolled_back=False, keeps status).
        st, qf = _http_json(base + "/v1/brain/registry", method="POST", body={
            "action": "qualify", "id": "panel-cand",
        })
        assert st == 501 and qf["rolled_back"] is False and qf["status"] == "candidate"

        # Strict bool check: string "false" for use_restriction_accepted is rejected (400).
        st, bad_bool = _http_json(base + "/v1/brain/registry", method="POST", body={
            "action": "add", "id": "panel-bad-bool", "repo": "org/panel", "revision": PIN_REV,
            "local_path": str(mroot / "panel-bad-bool"), "engine": "vllm", "engine_image_digest": PIN_IMG,
            "licence": "Apache-2.0", "use_restriction_accepted": "false",
        })
        assert st == 400 and bad_bool["ok"] is False

        # Active boot model in brain-roads.json cannot be deleted even when LIVE_PROBE=0.
        roads_file = home / "brain-roads.json"
        roads_file.write_text(json.dumps({
            "boot": "panel-boot",
            "brains": {"panel-boot": {"start": ["python3", "-m", "vllm", "--model", str(d)], "stop": ["true"]}},
        }), encoding="utf-8")
        st, act_blk = _http_json(base + "/v1/brain/registry", method="POST", body={
            "action": "delete", "id": "panel-cand", "confirm_delete": True, "confirm_id": "panel-cand",
        })
        assert st == 400 and "active serving" in act_blk["error"]
        roads_file.unlink()

        # Retire then delete with strict confirm.
        st, rt = _http_json(base + "/v1/brain/registry", method="POST", body={
            "action": "retire", "id": "panel-cand",
        })
        assert st == 200 and rt["status"] == "retired"

        st, dl = _http_json(base + "/v1/brain/registry", method="POST", body={
            "action": "delete", "id": "panel-cand", "confirm_delete": True, "confirm_id": "panel-cand",
        })
        assert st == 200 and dl["deleted"] is True and dl["freed_bytes"] > 0

        # Audit log records sub-action and never leaks raw local_path.
        audit_file = home / "logs" / "security.jsonl"
        if audit_file.is_file():
            audit_txt = audit_file.read_text(encoding="utf-8")
            assert "action=delete" in audit_txt
            assert str(d) not in audit_txt
    finally:
        srv.shutdown()
        srv.server_close()


# ---- 9. Mend 1 regressions --------------------------------------------------------------------------------------------
def test_mend1_regressions(monkeypatch, tmp_path):
    home, mroot = _setup_env(monkeypatch, tmp_path, enabled=True)
    d1 = _make_model_dir(mroot, "m1-a")
    d2 = _make_model_dir(mroot, "m1-b")

    # SHOULD #1: validate_image_digest rejects bare untagged and floating tags, accepts digest & fixed tags.
    for bad_img in ("vllm/vllm-openai", "localhost:5000/org/img", "vllm/vllm-openai:latest",
                    "vllm/vllm-openai:main", "vllm/vllm-openai:master", "vllm/vllm-openai:edge",
                    "vllm/vllm-openai:nightly"):
        with pytest.raises(ValueError):
            mr.validate_image_digest(bad_img)
    assert mr.validate_image_digest("vllm/vllm-openai:v0.36.0") == "vllm/vllm-openai:v0.36.0"
    assert mr.validate_image_digest("localhost:5000/org/img:v1.2") == "localhost:5000/org/img:v1.2"
    assert mr.validate_image_digest(PIN_IMG) == PIN_IMG

    # SHOULD #2: loopback mode enforces explicit internal no-egress Docker network.
    entry_sample = {
        "id": "m1-a", "repo": "org/a", "revision": PIN_REV, "local_path": str(d1),
        "engine": "vllm", "engine_image_digest": PIN_IMG, "flags": {},
    }
    argv_lb = mr.build_container_argv(entry_sample, network_mode="loopback", internal_net="crissa-no-egress", port=8012)
    assert "--network" in argv_lb and "crissa-no-egress" in argv_lb and "127.0.0.1:8012:8012" in argv_lb
    for bad_net in ("", "bridge", "host", "default"):
        with pytest.raises(ValueError):
            mr.build_container_argv(entry_sample, network_mode="loopback", internal_net=bad_net)

    # SHOULD #6: add_entry rejects bool size_bytes and duplicate id unless allow_update=True.
    with pytest.raises(ValueError):
        mr.add_entry("m1-bool", "org/a", PIN_REV, str(d1), "vllm", PIN_IMG, size_bytes=True, home=home)  # type: ignore[arg-type]
    mr.add_entry("m1-a", "org/a", PIN_REV, str(d1), "vllm", PIN_IMG, licence="Apache-2.0", home=home)
    with pytest.raises(ValueError):
        mr.add_entry("m1-a", "org/a", PIN_REV, str(d1), "vllm", PIN_IMG, licence="Apache-2.0", home=home)
    mr.add_entry("m1-a", "org/a", PIN_REV, str(d1), "vllm", PIN_IMG, licence="Apache-2.0", allow_update=True, home=home)

    # NIT #2: unrestricted user entry reports use_restriction=False in merged_view.
    mv = mr.merged_view(home)
    row_a = next(e for e in mv["entries"] if e["id"] == "m1-a")
    assert row_a["use_restriction"] is False

    # BLOCKER #1: post-qualify verify_restored_fn=False fails closed (does not mark verified).
    fail_rec = mr.qualify_entry(
        "m1-a", home=home,
        run_attempt_fn=lambda _a, _e, _f, _t: {"ok": True, "summary": "ok"},
        restore_fn=lambda _s: None,
        verify_restored_fn=lambda _s: False,
    )
    assert fail_rec["ok"] is False and fail_rec["restored"] is False and fail_rec["rollback_recovered"] is False
    assert next(e for e in mr.load_registry(home)["entries"] if e["id"] == "m1-a")["status"] == "candidate"

    # Qualify m1-a & m1-b cleanly to verified.
    assert mr.qualify_entry(
        "m1-a", home=home, run_attempt_fn=lambda _a, _e, _f, _t: {"ok": True},
        restore_fn=lambda _s: None, verify_restored_fn=lambda _s: True, refresh_fn=lambda: None,
    )["status"] == "verified"

    # BLOCKER #1: qualify_entry with run_attempt_fn=None preserves already-verified status untouched.
    before_bytes = (home / mr.REGISTRY_FILE).read_bytes()
    noop_q = mr.qualify_entry("m1-a", home=home, run_attempt_fn=None)
    assert noop_q["ok"] is False and noop_q["rolled_back"] is False and noop_q["status"] == "verified"
    assert (home / mr.REGISTRY_FILE).read_bytes() == before_bytes

    # SHOULD #7: promote_entry persists promoted=True/promoted_at, clears prior promoted, fires refresh.
    mr.add_entry("m1-b", "org/b", PIN_REV, str(d2), "vllm", PIN_IMG, licence="Apache-2.0", home=home)
    assert mr.qualify_entry(
        "m1-b", home=home, run_attempt_fn=lambda _a, _e, _f, _t: {"ok": True},
        restore_fn=lambda _s: None, verify_restored_fn=lambda _s: True, refresh_fn=lambda: None,
    )["status"] == "verified"
    refreshed = []
    p1 = mr.promote_entry("m1-a", home=home, refresh_fn=lambda: refreshed.append("a"))
    assert p1["ok"] is True and p1["refresh_triggered"] is True and p1["promoted_at"]
    p2 = mr.promote_entry("m1-b", home=home, refresh_fn=lambda: refreshed.append("b"))
    assert p2["ok"] is True and refreshed == ["a", "b"]
    reg_rows = {r["id"]: r for r in mr.load_registry(home)["entries"]}
    assert reg_rows["m1-a"]["promoted"] is False and reg_rows["m1-b"]["promoted"] is True

    # NIT #1: proposal handles non-numeric need_gb/size_bytes cleanly without raising.
    monkeypatch.setattr(model_registry_call, "READ_FN", lambda: {"entries": []})
    prop = model_registry_call.run("model_registry", {
        "action": "add", "id": "m1-c", "repo": "org/c", "revision": PIN_REV,
        "engine": "vllm", "need_gb": "not-a-number",
    })
    assert prop.startswith("PROPOSAL") and "unknown GB" in prop
