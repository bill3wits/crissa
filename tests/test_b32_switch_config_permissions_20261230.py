"""Build 32 §5: Centralized switch config, CP Easy/Dev switch editor, and Crissa permissions routine.

Offline unit and HTTP stand-in tests; zero live services, zero external downloads, zero writes
outside tmp_path.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_switch_config as sc  # noqa: E402
from crissa_bridge import config_change_call as ccc  # noqa: E402
from crissa_bridge import display_call, job_trust  # noqa: E402

PRONOUN_RX = re.compile(r"\b(?:she|her|hers|herself)\b", re.IGNORECASE)


def _load_panel_server():
    spec = importlib.util.spec_from_file_location("panel_srv_b32_s4", ROOT / "scripts" / "crissa-panel-server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_switch_zero_inertness(monkeypatch):
    monkeypatch.delenv("CRISSA_CONFIG_PANEL", raising=False)
    monkeypatch.delenv("CRISSA_PROPOSE_CONFIG_TOOL", raising=False)

    assert ccc.on() is False
    assert ccc.tools() == []
    assert ccc.handles("propose_config_change") is False
    assert "REFUSED" in ccc.run("propose_config_change", {"action": "inspect", "key": "CRISSA_CAMERA_TOOL"}) or "NOT DONE" in ccc.run("propose_config_change", {"action": "inspect", "key": "CRISSA_CAMERA_TOOL"})
    assert all(t["function"]["name"] != "propose_config_change" for t in display_call.tools())

    srv = _load_panel_server()
    assert srv._config_panel_on() is False
    code, body = srv.tuning_get()
    assert code == 404 and body["ok"] is False
    code, body = srv.tuning_post({"action": "set", "key": "CRISSA_CAMERA_TOOL", "value": "1"})
    assert code == 404 and body["ok"] is False
    page_off = srv.page_bytes({})
    assert b'id="configjs"' not in page_off

    monkeypatch.setenv("CRISSA_CONFIG_PANEL", "1")
    page_on = srv.page_bytes({})
    assert b'id="configjs"' in page_on
    assert b"#bConfigDevMode" in page_on


def test_catalog_merges_defaults_tools_and_safe_overrides(tmp_path):
    tuning = tmp_path / "tuning.local.json"
    tuning.write_text(
        json.dumps({
            "env": {
                "CRISSA_CAMERA_TOOL": "1",
                "SECRET_API_KEY": "super-secret-value",
                "USER_PASSWORD": "do-not-leak-password",
                "AUTH_TOKEN": "tok-123",
            },
            "why": {"CRISSA_CAMERA_TOOL": "owner test"},
        }),
        encoding="utf-8",
    )
    cat = sc.catalog(tmp_path)
    assert cat["ok"] is True
    assert cat["can_undo"] is False
    assert cat["override_count"] == 1

    raw_dump = json.dumps(cat)
    assert "super-secret-value" not in raw_dump
    assert "do-not-leak-password" not in raw_dump
    assert "tok-123" not in raw_dump
    assert str(tmp_path) not in raw_dump

    by_key = {it["key"]: it for it in cat["items"]}
    cam = by_key["CRISSA_CAMERA_TOOL"]
    assert cam["default_value"] == "0"
    assert cam["value"] == "1"
    assert cam["overridden"] is True
    assert cam["high_privilege"] is True
    assert cam["owning_unit"] == "crissa-bridge"
    assert cam["privacy_scope"]["senses_room"] is True
    assert cam["privacy_scope"]["office"] == "paused_with_document"
    assert "look" in cam["tools"]

    for hp_key in (
        "CRISSA_CAMERA_TOOL",
        "CRISSA_CAMERA_BURST",
        "CRISSA_CAMERA_GIMBAL",
        "CRISSA_PROPOSE_CONFIG_TOOL",
        "CRISSA_MODELS_REGISTRY",
        "CRISSA_PANEL_BRAIN_FLAGS",
    ):
        assert by_key[hp_key]["high_privilege"] is True, hp_key

    easy_keys = [row["key"] for row in cat["easy"]]
    assert easy_keys == [
        "CRISSA_CAMERA_TOOL",
        "EAR_BRIDGE_AFTER_END_BRAIN",
        "EAR_BRIDGE_SENTENCE_YIELD",
        "HOUSE_POSE_FOLLOWS_GLOBE",
        "EAR_BRIDGE_AGENT_THINKING",
    ]
    assert cat["easy"][0]["label"] == "Room camera look"
    assert by_key["HOUSE_POSE_FOLLOWS_GLOBE"]["owning_unit"] == "crissa-player"
    assert by_key["CRISSA_PANEL_BRAIN_FLAGS"]["owning_unit"] == "crissa-panel"
    assert by_key["CRISSA_KNOWLEDGE_MODELS"]["owning_unit"] == "crissa-knowledge"
    assert by_key["CRISSA_OUTSIDE_READS"]["owning_unit"] == "crissa-bridge"
    assert by_key["HOUSE_SPEAK_MIC_HOLD"]["owning_unit"] == "crissa-voice"
    assert by_key["HOUSE_POCKET_CLEAN_TEXT"]["owning_unit"] == "crissa-voice"


@pytest.mark.parametrize(
    "bad_key",
    [
        "PATH",
        "HOME",
        "LD_PRELOAD",
        "PYTHONHOME",
        "SSH_AUTH_SOCK",
        "DOUBLE_SECURE",
        "CRISSA_DOUBLE_SECURE",
        "VISIT_HOLD",
        "SECURITY_HOLD",
        "API_KEY",
        "PASSWORD",
        "CRISSA_PASSWORD_HOLD_LOCKOUT",
        "EAR_BRIDGE_READING_TOKENS",
        "UNKNOWN_FAKE_SWITCH",
        "",
        "lower_case",
    ],
)
def test_forbidden_and_unknown_keys_hard_rejected(bad_key):
    with pytest.raises(ValueError):
        sc.validate_switch_edit(bad_key, "1")


@pytest.mark.parametrize(
    "bad_val",
    [
        "1\nEVIL=1",
        "1\r\n",
        "abc\x00def",
        "x\x07y",
        "a" * 257,
        None,
        {"nested": "dict"},
        ["list"],
        float("nan"),
        float("inf"),
    ],
)
def test_bad_values_hard_rejected(bad_val):
    with pytest.raises(ValueError):
        sc.validate_switch_edit("CRISSA_CAMERA_TOOL", bad_val)


def test_bool_maps_cleanly_to_1_and_0():
    assert sc.validate_switch_edit("CRISSA_CAMERA_TOOL", True) == ("CRISSA_CAMERA_TOOL", "1")
    assert sc.validate_switch_edit("CRISSA_CAMERA_TOOL", False) == ("CRISSA_CAMERA_TOOL", "0")
    # Strict type/format validation against shipped defaults.
    with pytest.raises(ValueError, match="boolean toggle"):
        sc.validate_switch_edit("CRISSA_CAMERA_TOOL", "maybe")
    with pytest.raises(ValueError, match="integer"):
        sc.validate_switch_edit("CRISSA_CAMERA_BURST_MAX_FRAMES", "six")
    with pytest.raises(ValueError, match="not a boolean"):
        sc.validate_switch_edit("CRISSA_CAMERA_BURST_MAX_FRAMES", True)
    with pytest.raises(ValueError, match="numeric"):
        sc.validate_switch_edit("CRISSA_CAMERA_BURST_MAX_S", "fast")
    assert sc.validate_switch_edit("CRISSA_CAMERA_BURST_MAX_FRAMES", "4") == ("CRISSA_CAMERA_BURST_MAX_FRAMES", "4")
    assert sc.validate_switch_edit("CRISSA_CAMERA_BURST_MAX_S", "3.5") == ("CRISSA_CAMERA_BURST_MAX_S", "3.5")


def test_two_step_proposal_lifecycle_and_expiry(tmp_path):
    tuning = tmp_path / "tuning.local.json"
    t0 = 1_700_000_000.0
    created = sc.create_proposal(
        "CRISSA_CAMERA_TOOL",
        "1",
        reason="Enable room camera look for desk check",
        home=tmp_path,
        now=t0,
    )
    assert created["ok"] is True
    prop = created["proposal"]
    pid = prop["proposal_id"]
    assert prop["status"] == "pending"
    assert prop["old_value"] == "0"
    assert prop["new_value"] == "1"
    assert prop["owning_unit"] == "crissa-bridge"
    assert prop["privacy_scope"]["senses_room"] is True
    assert prop["privacy_scope"]["office"] == "paused_with_document"
    assert prop["high_privilege"] is True
    assert prop["expires_at"] == t0 + 900.0
    assert not tuning.exists(), "propose must NEVER write tuning.local.json"

    ppath = tmp_path / "config-proposals.json"
    assert stat.S_IMODE(ppath.stat().st_mode) == 0o600

    # Expired pruning.
    exp = sc.create_proposal("EAR_BRIDGE_SENTENCE_YIELD", "0", home=tmp_path, now=t0 - 1000.0)
    pending = sc.list_proposals(tmp_path, now=t0 + 1.0)
    assert [r["proposal_id"] for r in pending] == [pid]
    assert sc.apply_proposal(exp["proposal"]["proposal_id"], home=tmp_path, now=t0 + 1.0)["ok"] is False

    # Reject flow.
    rej = sc.reject_proposal(pid, home=tmp_path, now=t0 + 5.0)
    assert rej["ok"] is True
    assert sc.list_proposals(tmp_path, now=t0 + 5.0) == []
    assert not tuning.exists()

    # Approve flow with backup and owning-unit reload (never Qwen4 / ops.service).
    reloaded = []
    created2 = sc.create_proposal("CRISSA_CAMERA_TOOL", "1", home=tmp_path, now=t0 + 10.0)
    pid2 = created2["proposal"]["proposal_id"]
    res = sc.apply_proposal(
        pid2,
        approved_by="panel",
        home=tmp_path,
        now=t0 + 15.0,
        reload_fn=lambda u: (reloaded.append(u), True)[1],
        probe_fn=lambda u: True,
    )
    assert res["ok"] is True
    assert res["reverted"] is False
    assert reloaded == ["crissa-bridge"]
    assert "ops.service" not in reloaded
    assert json.loads(tuning.read_text(encoding="utf-8"))["env"]["CRISSA_CAMERA_TOOL"] == "1"
    assert stat.S_IMODE(tuning.stat().st_mode) == 0o600
    baks = list(tmp_path.glob("tuning.local.json.bak-*"))
    assert len(baks) == 1
    assert stat.S_IMODE(baks[0].stat().st_mode) == 0o600
    assert sc.list_proposals(tmp_path, now=t0 + 20.0) == []


def test_probe_failure_auto_reverts_exact_prior_bytes_and_undo_last(tmp_path):
    tuning = tmp_path / "tuning.local.json"
    prior = b'{\n "env": {"EAR_BRIDGE_SENTENCE_YIELD": "1"},\n "why": {"EAR_BRIDGE_SENTENCE_YIELD": "baseline"}\n}\n'
    tuning.write_bytes(prior)

    reloads = []
    probes = [False, True]  # first probe fails -> revert; second probe confirms recovery

    res = sc.apply_change(
        "CRISSA_CAMERA_TOOL",
        "1",
        home=tmp_path,
        reload_fn=lambda u: (reloads.append(u), True)[1],
        probe_fn=lambda u: probes.pop(0),
    )
    assert res["ok"] is False
    assert res["reverted"] is True
    assert res["revert_recovered"] is True
    assert reloads == ["crissa-bridge", "crissa-bridge"]
    assert tuning.read_bytes() == prior

    # Apply cleanly then test 1-click undo_last.
    ok_res = sc.apply_change(
        "HOUSE_POSE_FOLLOWS_GLOBE",
        "0",
        home=tmp_path,
        reload_fn=lambda u: True,
        probe_fn=lambda u: True,
    )
    assert ok_res["ok"] is True
    assert ok_res["owning_unit"] == "crissa-player"
    assert json.loads(tuning.read_text(encoding="utf-8"))["env"]["HOUSE_POSE_FOLLOWS_GLOBE"] == "0"

    undo_reloads = []
    undo_res = sc.undo_last(
        home=tmp_path,
        reload_fn=lambda u: (undo_reloads.append(u), True)[1],
        probe_fn=lambda u: True,
    )
    assert undo_res["ok"] is True
    assert undo_reloads == ["crissa-player"]
    assert tuning.read_bytes() == prior


def test_probe_failure_when_tuning_was_absent_unlinks_cleanly(tmp_path):
    tuning = tmp_path / "tuning.local.json"
    res = sc.apply_change(
        "CRISSA_CAMERA_TOOL",
        "1",
        home=tmp_path,
        reload_fn=lambda u: True,
        probe_fn=lambda u: False,
    )
    assert res["ok"] is False and res["reverted"] is True
    assert not tuning.exists()


def test_symlink_tuning_file_refused(tmp_path):
    real = tmp_path / "real.json"
    real.write_text('{"env": {}, "why": {}}\n', encoding="utf-8")
    link = tmp_path / "tuning.local.json"
    link.symlink_to(real)
    with pytest.raises(ValueError, match="symlink"):
        sc.apply_change("CRISSA_CAMERA_TOOL", "1", home=tmp_path, reload_fn=lambda u: True, probe_fn=lambda u: True)


def test_default_probe_requires_http_200_and_honors_port_offset(monkeypatch):
    import urllib.error
    import urllib.request

    seen_urls = []

    class _Resp:
        def __init__(self, status):
            self.status = status

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def _make_open(status):
        def _open(req, timeout=2.0):
            seen_urls.append(req.full_url)
            if status is None:
                raise urllib.error.URLError("connection refused")
            if status >= 400:
                raise urllib.error.HTTPError(req.full_url, status, "err", {}, None)
            return _Resp(status)
        return _open

    env = {"CRISSA_PORT_OFFSET": "100"}
    monkeypatch.setattr(urllib.request, "urlopen", _make_open(200))
    assert sc._default_probe("crissa-bridge", env=env) is True
    assert seen_urls[-1] == "http://127.0.0.1:8294/health"

    # 404 and 500 must fail (no 4xx pass).
    monkeypatch.setattr(urllib.request, "urlopen", _make_open(404))
    assert sc._default_probe("crissa-bridge", env=env) is False
    monkeypatch.setattr(urllib.request, "urlopen", _make_open(500))
    assert sc._default_probe("crissa-bridge", env=env) is False
    # Connection refused must fail (no bare TCP fallback).
    monkeypatch.setattr(urllib.request, "urlopen", _make_open(None))
    assert sc._default_probe("crissa-bridge", env=env) is False
    # Non-allowlisted unit refused.
    assert sc._default_probe("ops.service", env=env) is False


def test_default_reload_resolves_topology_writes_dropin_and_panel_restart_required(tmp_path):
    sdir = tmp_path / "systemd-user"
    (sdir / "crissa-bridge.service").parent.mkdir(parents=True, exist_ok=True)
    (sdir / "crissa-bridge.service").write_text("[Unit]\nDescription=kit bridge\n", encoding="utf-8")

    cmds = []

    class _Proc:
        def __init__(self, rc=0, stdout=""):
            self.returncode = rc
            self.stdout = stdout

    def _run(argv, **kwargs):
        cmds.append(list(argv))
        return _Proc(0, "")

    ok = sc._default_reload(
        "crissa-bridge",
        env_map={"CRISSA_CAMERA_TOOL": "1", "HOUSE_POSE_FOLLOWS_GLOBE": "0"},
        systemd_dir=sdir,
        run_fn=_run,
    )
    assert ok is True
    dropin = sdir / "crissa-bridge.service.d" / "98-tuning-local.conf"
    assert dropin.is_file()
    txt = dropin.read_text(encoding="utf-8")
    assert 'Environment="CRISSA_CAMERA_TOOL=1"' in txt
    assert "HOUSE_POSE_FOLLOWS_GLOBE" not in txt
    assert ["systemctl", "--user", "daemon-reload"] in cmds
    assert ["systemctl", "--user", "try-restart", "crissa-bridge.service"] in cmds
    assert not any("ops.service" in " ".join(c) for c in cmds)

    # Panel edit with default reload returns restart_required=True truthfully.
    res = sc.apply_change("CRISSA_PANEL_BRAIN_FLAGS", "1", home=tmp_path)
    assert res["ok"] is True
    assert res["restart_required"] is True
    assert "restart Control Panel" in res["note"]

    # Corrupt backup handled gracefully in undo_last.
    bak = tmp_path / "tuning.local.json.bak-20990101T000000000000Z"
    bak.write_text("{not valid json", encoding="utf-8")
    ures = sc.undo_last(home=tmp_path)
    assert ures["ok"] is False
    assert "corrupt" in ures["error"].lower()


def test_bridge_tool_gates_and_proposal_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_PROPOSE_CONFIG_TOOL", "1")
    monkeypatch.setenv("CRISSA_CONFIG_PANEL", "0")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.setattr(ccc, "CATALOG_FN", lambda: sc.catalog(tmp_path))
    monkeypatch.setattr(ccc, "PROPOSE_FN", lambda k, v, r: sc.create_proposal(k, v, reason=r, home=tmp_path))
    monkeypatch.setattr(ccc, "OFFICE_CHECK_FN", lambda: False)
    applied_calls = []
    monkeypatch.setattr(
        ccc,
        "APPLY_FN",
        lambda payload: (
            applied_calls.append(payload),
            sc.apply_proposal(
                payload["proposal_id"],
                approved_by="voice",
                home=tmp_path,
                reload_fn=lambda u: True,
                probe_fn=lambda u: True,
            ),
        )[1],
    )

    assert ccc.handles("propose_config_change") is True
    assert any(t["function"]["name"] == "propose_config_change" for t in display_call.tools())

    # Inspect read-only works even when CRISSA_CONFIG_PANEL=0.
    insp = ccc.run("propose_config_change", {"action": "inspect", "key": "CRISSA_CAMERA_TOOL"})
    assert "CRISSA_CAMERA_TOOL" in insp and "senses room" in insp and "crissa-bridge" in insp

    # propose refused when CRISSA_CONFIG_PANEL=0 (prevents orphan proposals).
    ccc.note_asker("bau", True)
    off_prop = ccc.run("propose_config_change", {"key": "CRISSA_CAMERA_TOOL", "value": True})
    assert "NOT DONE" in off_prop and "CRISSA_CONFIG_PANEL=0" in off_prop

    monkeypatch.setenv("CRISSA_CONFIG_PANEL", "1")

    # Forbidden parameters / keys.
    assert "REFUSED" in ccc.run("propose_config_change", {"action": "propose", "key": "CRISSA_CAMERA_TOOL", "value": "1", "shell": "id"})
    assert "REFUSED" in ccc.run("propose_config_change", {"action": "propose", "key": "DOUBLE_SECURE", "value": "0"})
    assert "REFUSED" in ccc.run("propose_config_change", {"action": "propose", "key": "PASSWORD", "value": "x"})
    assert "REFUSED" in ccc.run("propose_config_change", {"action": "propose", "key": "PATH", "value": "/tmp"})
    assert "REFUSED" in ccc.run("propose_config_change", {"action": "propose", "key": "NO_SUCH_KEY", "value": "1"})

    # Background job cannot propose.
    with job_trust.active():
        jt_prop = ccc.run("propose_config_change", {"key": "CRISSA_CAMERA_TOOL", "value": True})
        assert "REFUSED" in jt_prop and "identified live User" in jt_prop

    # Default action=propose creates proposal only (never touches tuning.local.json).
    prop_msg = ccc.run("propose_config_change", {"key": "CRISSA_CAMERA_TOOL", "value": True, "reason": "look at desk"})
    assert prop_msg.startswith("PROPOSAL ") and "Approve & Apply" in prop_msg
    assert not (tmp_path / "tuning.local.json").exists()
    pid = sc.list_proposals(tmp_path)[0]["proposal_id"]

    # BLOCKER #2: same-turn propose -> confirm_proposal(confirm=True) is HARD-REFUSED.
    same_turn = ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": True})
    assert "NOT DONE" in same_turn and "next turn" in same_turn
    assert not (tmp_path / "tuning.local.json").exists()

    # Advance to next identified live User turn.
    ccc.note_asker("bau", True)

    # Strict bool confirm check.
    assert "REFUSED" in ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": "true"})
    assert "PENDING" in ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": False})

    # Per-thread asker isolation.
    other_res = []
    t = threading.Thread(target=lambda: other_res.append(
        ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": True})
    ))
    t.start()
    t.join(timeout=5.0)
    assert "REFUSED" in other_res[0] and "identified live User" in other_res[0]

    # job_trust active refused even on live User thread.
    with job_trust.active():
        jt_msg = ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": True})
        assert "REFUSED" in jt_msg and "identified live User" in jt_msg

    # Office exception fails closed.
    def _boom():
        raise RuntimeError("office check failed")

    monkeypatch.setattr(ccc, "OFFICE_CHECK_FN", _boom)
    ex_msg = ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": True})
    assert "REFUSED" in ex_msg and "Office mode" in ex_msg

    # Office active refused.
    monkeypatch.setattr(ccc, "OFFICE_CHECK_FN", lambda: True)
    off_msg = ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": True})
    assert "REFUSED" in off_msg and "Office mode" in off_msg

    # Clean live User confirmation on next turn outside Office applies via loopback hook.
    monkeypatch.setattr(ccc, "OFFICE_CHECK_FN", lambda: False)
    ok_msg = ccc.run("propose_config_change", {"action": "confirm_proposal", "proposal_id": pid, "confirm": True})
    assert ok_msg.startswith("APPLIED:")
    assert applied_calls == [{"action": "approve", "proposal_id": pid}]
    assert json.loads((tmp_path / "tuning.local.json").read_text(encoding="utf-8"))["env"]["CRISSA_CAMERA_TOOL"] == "1"


def test_panel_routes_face_forced_and_safe_audit(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_CONFIG_PANEL", "1")
    srv = _load_panel_server()
    monkeypatch.setitem(srv.CFG, "_state", str(tmp_path))
    monkeypatch.setattr(srv, "locked", lambda: False)

    import crissa_home
    monkeypatch.setattr(crissa_home, "adjust_needs_face", lambda name: False)

    # face_forced refuses when Security is Off and face check fails.
    monkeypatch.setattr(srv, "face_forced", lambda name: {"ok": False, "face": "refused", "error": "face not seen"})
    code, body = srv.tuning_post({"action": "set", "key": "CRISSA_CAMERA_TOOL", "value": "1"})
    assert code == 200 and body["ok"] is False and body["face"] == "refused"
    assert not (tmp_path / "tuning.local.json").exists()

    # Audit target NEVER logs raw values.
    assert "value" not in srv.AUDIT_TARGET_KEYS
    assert "proposal_id" in srv.AUDIT_TARGET_KEYS
    tgt = srv.audit_target("/v1/tuning", {"action": "set", "key": "CRISSA_CAMERA_TOOL", "value": "secret-val-xyz", "proposal_id": "abc123"})
    assert "action=set" in tgt and "key=CRISSA_CAMERA_TOOL" in tgt and "proposal_id=abc123" in tgt
    assert "secret-val-xyz" not in tgt

    # Passing face_forced allows set/reset/undo/approve/reject.
    monkeypatch.setattr(srv, "face_forced", lambda name: None)
    monkeypatch.setattr(sc, "_default_reload", lambda u, **kw: True)
    monkeypatch.setattr(sc, "_default_probe", lambda u, **kw: True)

    code, cat = srv.tuning_get()
    assert code == 200 and cat["ok"] is True

    code, out = srv.tuning_post({"action": "set", "key": "CRISSA_CAMERA_TOOL", "value": "1"})
    assert code == 200 and out["ok"] is True

    code, out = srv.tuning_post({"action": "reset", "key": "CRISSA_CAMERA_TOOL"})
    assert code == 200 and out["ok"] is True

    code, out = srv.tuning_post({"action": "undo"})
    assert code == 200 and out["ok"] is True

    prop = sc.create_proposal("EAR_BRIDGE_SENTENCE_YIELD", "0", home=tmp_path)["proposal"]
    code, out = srv.tuning_post({"action": "reject", "proposal_id": prop["proposal_id"]})
    assert code == 200 and out["ok"] is True

    prop2 = sc.create_proposal("EAR_BRIDGE_SENTENCE_YIELD", "0", home=tmp_path)["proposal"]
    code, out = srv.tuning_post({"action": "approve", "proposal_id": prop2["proposal_id"]})
    assert code == 200 and out["ok"] is True


def test_no_her_she_js_syntax_and_no_innerhtml():
    js_path = ROOT / "display" / "crissa-panel-config.js"
    js_text = js_path.read_text(encoding="utf-8")
    assert "innerHTML" not in js_text
    assert "bConfigDevMode" in js_text
    assert "#bDevMode" not in js_text
    assert "#bBrainDevMode" not in js_text
    assert not PRONOUN_RX.search(js_text)

    for rel in (
        "lib/crissa_switch_config.py",
        "modules/ear/crissa_bridge/config_change_call.py",
        "modules/tools/propose_config_change/tool.json",
    ):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        assert not PRONOUN_RX.search(txt), f"pronoun found in {rel}"

    defaults = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    for k in ("CRISSA_CONFIG_PANEL", "CRISSA_PROPOSE_CONFIG_TOOL"):
        assert defaults["env"][k] == "1"
        assert not PRONOUN_RX.search(defaults["why"][k])
        assert not PRONOUN_RX.search(docs["env"][k]["what"])
        assert not PRONOUN_RX.search(docs["env"][k]["off"])

    if subprocess.run(["which", "node"], capture_output=True).returncode == 0:
        chk = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True, timeout=30)
        assert chk.returncode == 0, chk.stderr
