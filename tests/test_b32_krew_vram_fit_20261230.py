"""Tests for Build 32 Slice 9: Krew live VRAM fit solver, dual-mode planner, and Core/Krew tab split.

All tests run completely offline with injected readers/stand-ins: zero live ports, zero containers, zero downloads.
"""
from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import stat
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import crissa_brain_flags as bf  # noqa: E402
import crissa_krew_door as kd  # noqa: E402
import crissa_krew_vram_fit as kvf  # noqa: E402
import crissa_panel_v2 as v2  # noqa: E402

HER_RE = re.compile(r"\b(her|she|hers|herself)\b", re.I)


def _load_panel_server():
    spec = importlib.util.spec_from_file_location("panel_srv_b32s9", ROOT / "scripts" / "crissa-panel-server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _world(**over):
    base = {
        "card_read": True,
        "total_gib": 95.6,
        "used_gib": 70.0,
        "free_gib": 25.6,
        "ops_hold_gib": 58.0,
        "crew_hold_gib": 0.0,
        "drawn_head_kept_gib": 0.0,
        "drawn_head_active_gib": 12.0,
        "ops_preset_id": "qwen38-27b",
        "ops_row_id": "brain-qwen38-27b",
        "ops_model_path": "/models/Qwen3.8-27B-NVFP4-nvidia",
        "ops_floor_gib": 27.9,
        "ops_override_frac": None,
        "ops_shrunk": False,
        "prior_ops_frac": None,
        "state": {},
        "ops_port": 8000,
        "crew_port": kd.PORT,
    }
    base.update(over)
    return base


# ---- 1. Kill switch defaults, docs, packaging ----------------------------------------------------------------------
def test_switch_defaults_docs_and_package():
    defaults = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert defaults["env"]["CRISSA_KREW_VRAM_FIT"] == "1"
    assert "CRISSA_KREW_VRAM_FIT" in defaults["why"]

    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    entry = docs["env"]["CRISSA_KREW_VRAM_FIT"]
    assert entry["what"] and entry["off"]
    for txt in (defaults["why"]["CRISSA_KREW_VRAM_FIT"], entry["what"], entry["off"]):
        assert not HER_RE.search(txt), txt
    for txt in (entry["what"], entry["off"]):
        assert "CRISSA_" not in txt, txt
        assert "the User" not in txt and "house installs" not in txt

    pkgs = json.loads((ROOT / "config" / "crissa-packages.json").read_text(encoding="utf-8"))
    panel_mods = pkgs["packages"]["crissa-panel"]["lib"]
    assert "crissa_krew_vram_fit.py" in panel_mods

    assert kvf.on({}) is False
    assert kvf.on({"CRISSA_KREW_VRAM_FIT": "0"}) is False
    for val in ("1", "true", "YES", "on"):
        assert kvf.on({"CRISSA_KREW_VRAM_FIT": val}) is True


# ---- 2. read_world and Ops floor math ------------------------------------------------------------------------------
def test_read_world_ops_floors_and_gib_math(tmp_path):
    # Qwen3.8-27B: weights 21.9 < held 41.3 -> floor 27.9 GiB
    w27 = kvf.read_world(
        tmp_path,
        env={},
        card=lambda: {"read": True, "total": int(95.6 * kvf.GIB), "used": int(60 * kvf.GIB), "free": int(35.6 * kvf.GIB)},
        ops_hold=55.0,
        crew_hold=0.0,
        ops_serving="/models/Qwen3.8-27B-NVFP4-nvidia",
        drawn_head_active=12.0,
        drawn_head_kept=0.0,
        overrides={"lanes": {"ops": {"gpu_memory_utilization": 0.6}}},
        state={"ops_shrunk": True, "prior_ops_frac": 0.75},
    )
    assert w27["card_read"] is True
    assert w27["total_gib"] == 95.6
    assert w27["ops_preset_id"] == "qwen38-27b"
    assert w27["ops_row_id"] == "brain-qwen38-27b"
    assert w27["ops_floor_gib"] == 27.9
    assert w27["ops_shrunk"] is True
    assert w27["prior_ops_frac"] == 0.75

    # Qwen4: weights 46.9 > held 38.1 (embeddings in RAM) -> floor uses held_gb 38.1 GiB
    w4 = kvf.read_world(
        tmp_path,
        env={},
        card=lambda: {"read": True, "total": int(95.6 * kvf.GIB), "used": int(65 * kvf.GIB), "free": int(30.6 * kvf.GIB)},
        ops_hold=60.0,
        crew_hold=0.0,
        ops_serving="/models/Qwen4-35B-A3B-NVFP4",
        drawn_head_active=0.0,
        drawn_head_kept=0.0,
        overrides={},
        state={},
    )
    assert w4["ops_preset_id"] == "qwen4"
    assert w4["ops_floor_gib"] == 38.1


# ---- 3. Per-row solver ---------------------------------------------------------------------------------------------
def test_solve_row_all_statuses():
    # fits_now (measured Qwen3.8-27B = 41.3 GiB)
    r_27b = {"path": "/hub/Qwen3.8-27B-NVFP4-nvidia", "preset": "qwen38-27b", "label": "Qwen3.8-27B"}
    w_big = _world(free_gib=46.0, drawn_head_kept_gib=0.0, drawn_head_active_gib=12.0)
    s_ok = kvf.solve_row(r_27b, w_big)
    assert s_ok["status"] == "fits_now"
    assert s_ok["need_source"] == "measured"
    assert s_ok["need_gib"] == 41.3
    assert s_ok["headroom_gib"] == 2.7
    assert s_ok["tight_headroom"] is True  # < 5 GiB with drawn head active
    assert s_ok["fix"] is None
    assert not HER_RE.search(s_ok["summary"])

    # fits_with_ops_shrink: free 25.6 - 2.0 = 23.6 < 41.3; reclaim 58.0 - 27.9 = 30.1 -> 53.7 >= 41.3
    w_tight = _world(free_gib=25.6, ops_hold_gib=58.0, ops_floor_gib=27.9, drawn_head_active_gib=12.0)
    s_shr = kvf.solve_row(r_27b, w_tight)
    assert s_shr["status"] == "fits_with_ops_shrink"
    assert s_shr["ops_reclaimable_gib"] == 30.1
    assert s_shr["headroom_gib"] == 12.4
    assert s_shr["fix"] is not None
    assert s_shr["fix"]["action"] == "shrink_ops_and_use"
    assert 0.25 <= s_shr["target_ops_share"] <= 0.85
    assert "2-3 min" in s_shr["fix"]["warning"]
    assert not HER_RE.search(s_shr["summary"])

    # share_only: file-size model needing 60 GiB, even shrink only frees 10 GiB
    r_huge = {"path": "/hub/Huge-Model", "label": "Huge", "size_bytes": int(60.0 * kvf.GIB)}
    w_small = _world(free_gib=10.0, ops_hold_gib=38.0, ops_floor_gib=27.9)
    s_no = kvf.solve_row(r_huge, w_small)
    assert s_no["status"] == "share_only"
    assert s_no["need_source"] == "files"
    assert s_no["fix"] is None

    # unknown when card unread or weight unknown
    assert kvf.solve_row(r_27b, _world(card_read=False))["status"] == "unknown"
    assert kvf.solve_row({"path": "/hub/NoSize", "label": "NoSize"}, _world())["status"] == "unknown"


# ---- 4. Dual-mode solver and honesty rule --------------------------------------------------------------------------
def test_solve_dual_modes_and_honesty_flag():
    rows = [
        {"path": "/hub/Qwen3.8-27B-NVFP4-nvidia", "preset": "qwen38-27b", "present": True},
        {"path": "/hub/inkling-2-mini-20261129", "preset": "inkling", "present": False},
    ]

    # 95.6 GiB card + 12 GiB drawn face: 2x41.3+12 = 94.6 (headroom 1.0 < 5) -> fits_with_kv_trim
    sols_face = {d["id"]: d for d in kvf.solve_dual_modes(_world(total_gib=95.6, drawn_head_active_gib=12.0), rows)}
    assert set(sols_face) == {"dual-2x-qwen38-27b", "dual-2x-inkling"}
    q = sols_face["dual-2x-qwen38-27b"]
    assert q["installed"] is True
    assert q["status"] == "fits_with_kv_trim"
    assert q["measured_dual"] is False
    assert q["estimated_kv_trim"] is True
    assert "not been card-benchmarked together" in q["honesty_note"]
    assert "estimate" in q["honesty_note"].lower()
    assert 0.25 <= q["target_share"] <= 0.45

    ink = sols_face["dual-2x-inkling"]
    assert ink["installed"] is False
    assert ink["measured_dual"] is False

    # 95.6 GiB card + painted mouth (0 GiB face): 2x41.3 = 82.6 (headroom 13.0) -> fits_measured
    sols_paint = {d["id"]: d for d in kvf.solve_dual_modes(_world(total_gib=95.6, drawn_head_active_gib=0.0), rows)}
    assert sols_paint["dual-2x-qwen38-27b"]["status"] == "fits_measured"
    assert sols_paint["dual-2x-qwen38-27b"]["estimated_kv_trim"] is False
    assert sols_paint["dual-2x-qwen38-27b"]["measured_dual"] is False

    # 86 GiB card + 12 GiB face: trimmed per-lane (86-12-6)/2 = 34 >= 27.9 -> fits_with_kv_trim
    # 85 GiB card + 30 GiB face: trimmed per-lane (85-30-6)/2 = 24.5 < 27.9, while 2x41.3+2=84.6<=85 -> painted_mouth_only
    sols_pm = {d["id"]: d for d in kvf.solve_dual_modes(_world(total_gib=85.0, drawn_head_active_gib=30.0), rows)}
    assert sols_pm["dual-2x-qwen38-27b"]["status"] == "painted_mouth_only"

    # 48 GiB card -> wont_fit
    sols_48 = {d["id"]: d for d in kvf.solve_dual_modes(_world(total_gib=48.0, drawn_head_active_gib=0.0), rows)}
    assert sols_48["dual-2x-qwen38-27b"]["status"] == "wont_fit"


# ---- 5. Guarded actions: confirm, privacy, busy, lock, rollback, restore, dual_mode -------------------------------
def test_apply_vram_action_guards_and_confirm(tmp_path):
    w = _world()
    called = []
    kw = dict(
        home=tmp_path, env={}, world=w,
        apply_ops_fn=lambda p: called.append(p) or {"ok": True},
        write_crew_fn=lambda p: called.append(p) or {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )

    # Confirm strictly boolean True
    for bad_confirm in (None, False, 1, "true", "yes"):
        code, res = kvf.apply_vram_action({"action": "shrink_ops_and_use", "target_ops_share": 0.4, "confirm": bad_confirm}, **kw)
        assert code == 400 and res["confirm_required"] is True
    assert called == []

    # Office privacy lock fails closed
    code, res = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.4, "confirm": True},
        home=tmp_path, env={}, world=w,
        apply_ops_fn=lambda p: called.append(p) or {"ok": True},
        privacy_locked_fn=lambda: True,
        busy_fn=lambda: "",
    )
    assert code == 409 and "Office" in res["error"] and called == []

    code, res = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.4, "confirm": True},
        home=tmp_path, env={}, world=w,
        apply_ops_fn=lambda p: called.append(p) or {"ok": True},
        privacy_locked_fn=lambda: (_ for _ in ()).throw(RuntimeError("corrupt")),
        busy_fn=lambda: "",
    )
    assert code == 409 and "Office" in res["error"] and called == []

    # Busy guard
    code, res = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.4, "confirm": True},
        home=tmp_path, env={}, world=w,
        apply_ops_fn=lambda p: called.append(p) or {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "A conversation is active.",
    )
    assert code == 409 and "active" in res["error"] and called == []

    # Brain lock held -> 409
    lk = threading.Lock()
    assert lk.acquire(blocking=False)
    try:
        code, res = kvf.apply_vram_action(
            {"action": "shrink_ops_and_use", "target_ops_share": 0.4, "confirm": True},
            lock=lk, **kw,
        )
        assert code == 409 and "running" in res["error"].lower() and called == []
    finally:
        lk.release()

    # Invalid target_ops_share
    for bad in (True, float("nan"), math.inf, 0.1, 0.99, "0.4"):
        code, res = kvf.apply_vram_action(
            {"action": "shrink_ops_and_use", "target_ops_share": bad, "confirm": True}, **kw,
        )
        assert code == 400 and not res["ok"]
    assert called == []


def test_shrink_rollback_and_restore_lifecycle(tmp_path):
    bf.save_lane_flags("ops", {"gpu_memory_utilization": 0.72}, tmp_path)
    w = _world(crew_hold_gib=0.0)

    # Ops apply fails -> rolled back, no state saved, Crew choice never touched
    crew_calls = []
    code, res = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.35, "crew_path": "/hub/m", "confirm": True},
        home=tmp_path, env={}, world=w,
        apply_ops_fn=lambda p: {"ok": False, "rolled_back": True, "error": "OOM probe"},
        write_crew_fn=lambda p: crew_calls.append(p) or {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 409 and res["rolled_back"] is True and crew_calls == []
    assert not kvf.state_path(tmp_path).exists()

    # Happy path shrink persists 0600 state with prior_ops_frac=0.72
    code, res = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.35, "crew_path": "/hub/m", "confirm": True},
        home=tmp_path, env={}, world=w,
        apply_ops_fn=lambda p: {"ok": True, "patch": p},
        write_crew_fn=lambda p: crew_calls.append(p) or {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 200 and res["ok"] is True and crew_calls == ["/hub/m"]
    assert stat.S_IMODE(os.stat(kvf.state_path(tmp_path)).st_mode) == 0o600
    st = kvf.load_state(tmp_path)
    assert st["ops_shrunk"] is True and st["prior_ops_frac"] == 0.72 and st["target_ops_share"] == 0.35

    # Second shrink preserves original prior_ops_frac=0.72
    code, res = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.30, "confirm": True},
        home=tmp_path, env={}, world=w,
        apply_ops_fn=lambda p: {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 200 and kvf.load_state(tmp_path)["prior_ops_frac"] == 0.72

    # Restore refuses while Crew holds VRAM
    code, res = kvf.apply_vram_action(
        {"action": "restore_ops_full", "confirm": True},
        home=tmp_path, env={}, world=_world(crew_hold_gib=18.0),
        apply_ops_fn=lambda p: {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 409 and "Stop Crew" in res["error"]

    # Restore succeeds once Crew stopped
    restored = []
    code, res = kvf.apply_vram_action(
        {"action": "restore_ops_full", "confirm": True},
        home=tmp_path, env={}, world=_world(crew_hold_gib=0.0),
        apply_ops_fn=lambda p: restored.append(p) or {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 200 and res["ops_shrunk"] is False
    assert restored == [{"gpu_memory_utilization": 0.72}]
    assert kvf.load_state(tmp_path)["ops_shrunk"] is False


def test_dual_mode_action_and_rollback(tmp_path):
    rows = [{"path": "/hub/Qwen3.8-27B-NVFP4-nvidia", "preset": "qwen38-27b", "present": True}]
    w_qwen4 = _world(total_gib=95.6, drawn_head_active_gib=12.0, ops_preset_id="qwen4")

    # Uninstalled pair refused
    code, res = kvf.apply_vram_action(
        {"action": "dual_mode", "pair_id": "dual-2x-inkling", "confirm": True},
        home=tmp_path, env={}, world=w_qwen4, rows=rows,
        apply_ops_fn=lambda p: {"ok": True},
        write_crew_fn=lambda p: {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 409 and "not installed" in res["error"].lower()

    # Won't fit refused
    code, res = kvf.apply_vram_action(
        {"action": "dual_mode", "pair_id": "dual-2x-qwen38-27b", "confirm": True},
        home=tmp_path, env={}, world=_world(total_gib=48.0), rows=rows,
        apply_ops_fn=lambda p: {"ok": True},
        write_crew_fn=lambda p: {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 409 and "does not fit" in res["error"].lower()

    # Ops failure restores crew flags snapshot
    bf.save_lane_flags("crew", {"gpu_memory_utilization": 0.65}, tmp_path)
    code, res = kvf.apply_vram_action(
        {"action": "dual_mode", "pair_id": "dual-2x-qwen38-27b", "confirm": True},
        home=tmp_path, env={}, world=w_qwen4, rows=rows,
        apply_ops_fn=lambda p: {"ok": False, "rolled_back": True, "error": "ops restart failed"},
        write_crew_fn=lambda p: {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 409 and res["rolled_back"] is True
    assert bf.get_lane_flags("crew", tmp_path)["gpu_memory_utilization"] == 0.65
    assert not kvf.load_state(tmp_path).get("ops_shrunk")

    # Success with mismatched Ops preset emits ops_swap_note
    code, res = kvf.apply_vram_action(
        {"action": "dual_mode", "pair_id": "dual-2x-qwen38-27b", "confirm": True},
        home=tmp_path, env={}, world=w_qwen4, rows=rows,
        apply_ops_fn=lambda p: {"ok": True},
        write_crew_fn=lambda p: {"ok": True},
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 200 and res["ok"] is True and res["ops_shrunk"] is True
    assert res["ops_swap_note"] and "Core tab" in res["ops_swap_note"]


# ---- 6. Core vs Krew split and server routes -----------------------------------------------------------------------
def test_panel_v2_split_and_server_routes(tmp_path, monkeypatch):
    cfg = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text(encoding="utf-8"))
    core_off = [t for t in v2.view(cfg, [], env={"CRISSA_KREW_VRAM_FIT": "0"})["tabs"] if t["id"] == "core"][0]
    assert [x["service"] for x in core_off["assign"]] == ["ops", "crew"]
    core_on = [t for t in v2.view(cfg, [], env={"CRISSA_KREW_VRAM_FIT": "1"})["tabs"] if t["id"] == "core"][0]
    assert [x["service"] for x in core_on["assign"]] == ["ops"]

    srv = _load_panel_server()
    home = tmp_path / "home"
    home.mkdir()
    srv.CFG = {"_state": str(home), "_root": str(ROOT), "port": 18098, "host": "127.0.0.1"}
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.setenv("CRISSA_PANEL_BRAIN", "1")
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_LIVE_PROBE", "0")
    monkeypatch.setenv("CRISSA_KREW_VRAM_FIT", "0")

    # Switch 0 -> 404 on /v1/krew-vram-action and no krew_vram_fit_on on /v1/brain
    code, out = srv.krew_vram_action_post({"action": "restore_ops_full", "confirm": True})
    assert code == 404
    code, bv_off = srv.brain_get()
    assert code == 200 and "krew_vram_fit_on" not in bv_off

    # Switch 1 -> krew_vram_fit_on=True and face_forced gates /v1/krew-vram-action
    monkeypatch.setenv("CRISSA_KREW_VRAM_FIT", "1")
    code, bv_on = srv.brain_get()
    assert code == 200 and bv_on.get("krew_vram_fit_on") is True

    monkeypatch.setattr(srv, "face_forced", lambda name: {"ok": False, "face": "refused", "error": "look at camera"})
    code, refused = srv.krew_vram_action_post({"action": "restore_ops_full", "confirm": True})
    assert refused["face"] == "refused"

    # Audit target logs action & pair_id only, never crew_path
    tgt = srv.audit_target("/v1/krew-vram-action", {
        "action": "shrink_ops_and_use",
        "pair_id": "dual-2x-qwen38-27b",
        "crew_path": "/secret/path/should/not/log",
    })
    assert "action=shrink_ops_and_use" in tgt and "pair_id=dual-2x-qwen38-27b" in tgt
    assert "/secret/path" not in tgt


# ---- 7. Static JS invariants ---------------------------------------------------------------------------------------
def test_js_invariants():
    v2_js = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
    brain_js = (ROOT / "display" / "crissa-panel-brain.js").read_text(encoding="utf-8")
    krew_js = (ROOT / "display" / "crissa-panel-krew-models.js").read_text(encoding="utf-8")

    def _strip_comments(text: str) -> str:
        return re.sub(r"/\*.*?\*/", "", text, flags=re.S)

    for name, src in (("brain", brain_js), ("krew", krew_js)):
        for banned in ("confirm(", "alert(", "prompt("):
            assert banned not in src, (name, banned)
        assert not HER_RE.search(_strip_comments(src)), name
    # Verify our touched sections of v2_js stay clean (legacy restart handler predates Slice 9).
    bc_body = v2_js.split("function brainChip", 1)[1].split("function krewPopup", 1)[0]
    bf_body = v2_js.split("function brainFollow", 1)[1].split("function ", 1)[0]
    for name, src in (("v2:brainChip", bc_body), ("v2:brainFollow", bf_body)):
        for banned in ("confirm(", "alert(", "prompt("):
            assert banned not in src, (name, banned)
        assert not HER_RE.search(_strip_comments(src)), name
    assert "innerHTML" not in brain_js
    assert "innerHTML" not in krew_js
    assert not re.search(r"\b\d+(\.\d+)?\s*GB\b", brain_js)

    # brainFollow invariant
    assert "fetch(" not in bf_body and "/v1/" not in bf_body
    assert "gets its model on this page" in bf_body and "get their model on this page" in bf_body

    # Krew model box scroll & source invariants + new VRAM fit UI hooks
    for needle in (
        "savedTop", "lastSig", ".row.pt", 'setAttribute("data-source","1")',
        "From: ", "data-lane-btn", "data-restore-ops", "data-shrink-ops",
        "data-dual-modes", "computed (not yet card-benchmarked)", "KV-trim estimate",
        "crewFlagsBusy", "focusKey", "data-crew-dev-ta", "GiB free", "ops_shrink_note",
    ):
        assert needle in krew_js, needle


# ---- 8. Mend 1 unmocked integration tests (lock deadlock, docker start, post-restart VRAM, dual rollback, 404 before face) ----
def test_unmocked_systemd_no_deadlock_and_post_restart_vram_check(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    sd = tmp_path / "sd"
    (sd / "ops.service.d").mkdir(parents=True)
    env = {"HOUSE_SYSTEMD_USER_DIR": str(sd), "CRISSA_PANEL_BRAIN_LIVE_PROBE": "0"}
    bf.save_lane_flags("ops", {"gpu_memory_utilization": 0.72}, home)

    class FakeWorld:
        def __init__(self):
            self.home = home
            self.restarts = 0
            self._t = 0.0

        def restart(self, unit):
            self.restarts += 1
            return True, ""

        def run(self, argv, timeout=180.0):
            return 0, "ok"

        def card_servers(self, port):
            return []

        def touch_switch(self):
            pass

        def now(self):
            self._t += 1.0
            return self._t

        def sleep(self, s):
            self._t += s

        def http(self, url, body=None, key=""):
            return 200, {}

    empty_roads = type("EmptyRoads", (), {"load": lambda self, h: {"boot": "", "brains": {}}, "row_of": lambda self, s, k: (None, None)})()
    w = _world(ops_hold_gib=58.0, ops_shrink_capable=True)

    # 1. VRAM dropped 58 -> 30 GiB: NO deadlock on pb._LOCK, returns 200, persists ops_shrunk=True
    fw_ok = FakeWorld()
    code, res = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.35, "confirm": True},
        home=home, env=env, world=w,
        apply_ops_fn=None,  # real pb.apply_lane_flags with _already_locked=True!
        pb_world=fw_ok,
        roads=empty_roads,
        test_fn=lambda _w, _ac: {"ok": True},
        probe_fn=lambda _w, _u: True,
        post_ops_hold_fn=lambda: 30.0,
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 200 and res["ok"] is True and res["ops_shrunk"] is True
    assert fw_ok.restarts == 1
    assert bf.get_lane_flags("ops", home)["gpu_memory_utilization"] == 0.35
    assert kvf.load_state(home)["ops_shrunk"] is True

    # 2. Reset state, then simulate restart where VRAM failed to drop (57.8 GiB vs 58.0 GiB pre) -> rolls back to 0.72
    kvf.save_state({"ops_shrunk": False, "prior_ops_frac": None, "target_ops_share": None}, home)
    bf.save_lane_flags("ops", {"gpu_memory_utilization": 0.72}, home)
    fw_bad = FakeWorld()
    code2, res2 = kvf.apply_vram_action(
        {"action": "shrink_ops_and_use", "target_ops_share": 0.35, "confirm": True},
        home=home, env=env, world=w,
        apply_ops_fn=None,
        pb_world=fw_bad,
        roads=empty_roads,
        test_fn=lambda _w, _ac: {"ok": True},
        probe_fn=lambda _w, _u: True,
        post_ops_hold_fn=lambda: 57.8,
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code2 == 409 and res2["rolled_back"] is True
    assert "without releasing GPU memory" in res2["error"]
    assert fw_bad.restarts == 2  # initial restart + rollback restart
    assert bf.get_lane_flags("ops", home)["gpu_memory_utilization"] == 0.72
    assert kvf.load_state(home)["ops_shrunk"] is False


def test_static_docker_start_stored_pair_fails_closed(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "brain-roads.json").write_text(json.dumps({
        "boot": "qwen4",
        "brains": {
            "qwen4": {
                "start": ["docker", "start", "qwen4-ops"],
                "stop": ["docker", "stop", "qwen4-ops"],
            }
        },
    }), encoding="utf-8")
    env = {"CRISSA_BRAIN_SWAP_ROAD": "1", "CRISSA_PANEL_BRAIN_LIVE_PROBE": "0"}
    w = kvf.read_world(
        home, env=env,
        card=lambda: {"read": True, "total": int(95.6 * kvf.GIB), "used": int(60 * kvf.GIB), "free": int(35.6 * kvf.GIB)},
        ops_hold=58.0, crew_hold=0.0, ops_serving="/models/Qwen4-35B-A3B-NVFP4",
        drawn_head_active=12.0, drawn_head_kept=0.0,
    )
    assert w["ops_shrink_capable"] is False
    assert "docker start" in w["ops_shrink_note"]

    called = []
    rows = [{"path": "/hub/Qwen3.8-27B-NVFP4-nvidia", "preset": "qwen38-27b", "present": True}]
    for body in (
        {"action": "shrink_ops_and_use", "target_ops_share": 0.40, "confirm": True},
        {"action": "restore_ops_full", "confirm": True},
        {"action": "dual_mode", "pair_id": "dual-2x-qwen38-27b", "confirm": True},
    ):
        code, res = kvf.apply_vram_action(
            body, home=home, env=env, world=w, rows=rows,
            apply_ops_fn=lambda p: called.append(p) or {"ok": True},
            privacy_locked_fn=lambda: False,
            busy_fn=lambda: "",
        )
        assert code == 409 and res.get("ops_shrink_capable") is False
        assert "docker start" in res["error"]
    assert called == []


def test_dual_mode_ordering_and_full_rollback_on_crew_failure(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    unit_dir = tmp_path / "units"
    dropin = unit_dir / (kd.UNIT + ".d") / kd.DROPIN_NAME
    dropin.parent.mkdir(parents=True)
    orig_dropin = "[Service]\nEnvironment=ORIG=1\n"
    dropin.write_text(orig_dropin, encoding="utf-8")
    orig_choice = json.dumps({"path": "/old/crew", "label": "old"})
    (home / "krew-model.json").write_text(orig_choice, encoding="utf-8")
    bf.save_lane_flags("ops", {"gpu_memory_utilization": 0.75}, home)
    bf.save_lane_flags("crew", {"gpu_memory_utilization": 0.65}, home)

    env = {"CRISSA_KREW_UNIT_DIR": str(dropin.parent), "CRISSA_PANEL_BRAIN_LIVE_PROBE": "0"}
    rows = [{"path": "/hub/Qwen3.8-27B-NVFP4-nvidia", "preset": "qwen38-27b", "present": True}]
    w = _world(total_gib=95.6, drawn_head_active_gib=12.0, ops_shrink_capable=True)
    order = []

    def ops_fn(patch):
        order.append(("ops", patch.get("gpu_memory_utilization")))
        return {"ok": True}

    def crew_flags_fn(patch):
        order.append(("crew_flags", patch.get("gpu_memory_utilization")))
        return bf.save_lane_flags("crew", patch, home)

    def crew_write_fail(path):
        order.append(("crew_write", path))
        # Simulate partial writes before failure
        (home / "krew-model.json").write_text('{"path": "/partial/new"}', encoding="utf-8")
        dropin.write_text("[Service]\nEnvironment=PARTIAL=1\n", encoding="utf-8")
        return {"ok": False, "error": "disk full writing crew dropin"}

    code, res = kvf.apply_vram_action(
        {"action": "dual_mode", "pair_id": "dual-2x-qwen38-27b", "confirm": True},
        home=home, env=env, world=w, rows=rows,
        apply_ops_fn=ops_fn,
        save_crew_flags_fn=crew_flags_fn,
        write_crew_fn=crew_write_fail,
        privacy_locked_fn=lambda: False,
        busy_fn=lambda: "",
    )
    assert code == 409 and res["rolled_back"] is True
    # Ops ran FIRST, then crew_flags, then crew_write, then Ops rollback!
    assert [x[0] for x in order] == ["ops", "crew_flags", "crew_write", "ops"]
    assert order[-1] == ("ops", 0.75)
    # Exact prior files restored!
    assert (home / "krew-model.json").read_text(encoding="utf-8") == orig_choice
    assert dropin.read_text(encoding="utf-8") == orig_dropin
    assert bf.get_lane_flags("crew", home)["gpu_memory_utilization"] == 0.65
    assert not kvf.load_state(home).get("ops_shrunk")


def test_http_404_before_face_refused_when_switch_off(tmp_path, monkeypatch):
    from http.server import ThreadingHTTPServer
    import urllib.error
    import urllib.request

    srv = _load_panel_server()
    home = tmp_path / "home"
    home.mkdir()
    srv.CFG = {"_state": str(home), "_root": str(ROOT), "port": 0, "host": "127.0.0.1"}
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.setenv("CRISSA_KREW_VRAM_FIT", "0")
    face_calls = []
    monkeypatch.setattr(srv, "face_refused", lambda p, b: face_calls.append(p) or {"ok": False, "face": "refused"})

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    port = httpd.server_address[1]
    srv.CFG["port"] = port
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    url = "http://127.0.0.1:%d" % port
    try:
        req = urllib.request.Request(
            url + "/v1/krew-vram-action",
            data=json.dumps({"action": "restore_ops_full", "confirm": True}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": url},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=5.0)
        assert exc.value.code == 404
        assert face_calls == []
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_probe_flashhead_health_avoids_double_counting_loaded_face(tmp_path):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading
    import crissa_krew_vram_fit as kvf

    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                body = b'{"ok": true, "ready": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            return

    srv = HTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        assert kvf._probe_flashhead_health(base) is True
    finally:
        srv.shutdown()
        srv.server_close()
    assert kvf._probe_flashhead_health("http://127.0.0.1:1") is False
