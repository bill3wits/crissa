"""Live VRAM fit solver, Ops KV shrink/restore, and dual-mode planner for the Krew tab (Build 32 Slice 9).

Master kill switch: CRISSA_KREW_VRAM_FIT (code default "0").
When "0":
  - Core keeps Ops+Crew tabs/controls unchanged.
  - GET /v1/krew-models returns its legacy payload untouched.
  - POST /v1/krew-vram-action returns 404.
When "1":
  - Core shows only Ops; Krew becomes self-contained with Crew lane controls, per-row live VRAM fit badges,
    Ops KV shrink / Restore Ops full VRAM actions, and dual-mode setup cards.

All card memory math here uses binary GiB (1 << 30 bytes = 1,024 MiB), matching config/crissa-card-memory.json.
All Krew unit/port/env facts come strictly from lib/crissa_krew_door.py.
Every mutating action requires explicit confirm=True, checks Office privacy lock (fail closed) and busy guards,
acquires the brain operation lock, and reuses deterministic supervisor rollback via crissa_panel_brain.apply_lane_flags.
No text shown to a person uses "her" or "she".
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
import time
import urllib.request
from pathlib import Path

import crissa_krew_door as _krew_door

SWITCH = "CRISSA_KREW_VRAM_FIT"
STATE_NAME = "krew-vram-state.json"

GIB = float(1 << 30)
MIB = 1024.0 * 1024.0

SAFETY_GIB = 2.0
HEADROOM_WARN_GIB = 5.0
MIN_RECLAIM_GIB = 2.0
MIN_KV_OVERHEAD_GIB = 6.0

SHARE_MIN = 0.20
SHARE_MAX = 0.85
SHARE_SOLVER_MIN = 0.25
DUAL_SHARE_MAX = 0.45
CREW_ACTIVE_GIB = 1.0

_TRUE = ("1", "true", "yes", "on")

DUAL_PAIRS: tuple[dict, ...] = (
    {
        "id": "dual-2x-qwen38-27b",
        "label": "Dual 2x Qwen 3.8 27B",
        "preset": "qwen38-27b",
        "row_id": "brain-qwen38-27b",
    },
    {
        "id": "dual-2x-inkling",
        "label": "Dual 2x Inkling-2-Mini (TM)",
        "preset": "inkling",
        "row_id": "brain-inkling-mini",
    },
)
DUAL_BY_ID: dict[str, dict] = {p["id"]: p for p in DUAL_PAIRS}
VALID_ACTIONS = ("shrink_ops_and_use", "restore_ops_full", "dual_mode")

HONESTY_BASE = (
    "Computed from 2x single-lane measured hold; dual pair has not been card-benchmarked together yet."
)
SHRINK_WARNING = (
    "Restarts Ops (~2-3 min, pauses talk) to cap its KV pool and free room for Crew."
)


def on(env: dict | None = None) -> bool:
    """True when CRISSA_KREW_VRAM_FIT is enabled (code default '0')."""
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "0")).strip().lower() in _TRUE


def _home(home=None) -> Path:
    if home:
        return Path(home)
    import crissa_home  # noqa: PLC0415
    return Path(crissa_home.home())


def _config_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "config"


def state_path(home=None) -> Path:
    return _home(home) / STATE_NAME


def load_state(home=None) -> dict:
    """Read <state home>/krew-vram-state.json safely."""
    p = state_path(home)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(doc: dict, home=None) -> Path:
    """Atomic 0600 write of <state home>/krew-vram-state.json."""
    p = state_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _gib_str(val: float) -> str:
    v = round(float(val), 1)
    return ("%.0f" % v) if v == int(v) else ("%.1f" % v)


def _num(x) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    f = float(x)
    return f if math.isfinite(f) else None


def _extra_rows_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_BRAIN_ROWS_EXTRA", "0")).strip().lower() in _TRUE


def _presets_map(env: dict | None = None) -> dict[str, dict]:
    try:
        data = json.loads((_config_dir() / "crissa-brain-presets.json").read_text(encoding="utf-8"))
        pres = data.get("presets")
        if not isinstance(pres, dict):
            return {}
        if not _extra_rows_on(env):
            return {k: v for k, v in pres.items() if not (isinstance(v, dict) and v.get("extra"))}
        return pres
    except (OSError, ValueError):
        return {}


def _tested_brain_repos(env: dict | None = None) -> dict[str, str]:
    """Map brain preset id -> Hugging Face repo id from config/tested-pulls.json."""
    out: dict[str, str] = {}
    show_extra = _extra_rows_on(env)
    try:
        data = json.loads((_config_dir() / "tested-pulls.json").read_text(encoding="utf-8"))
        for r in data.get("pulls") or []:
            if isinstance(r, dict) and r.get("kind") == "brain" and r.get("id") and r.get("repo"):
                if r.get("extra") and not show_extra:
                    continue
                out[str(r["id"])] = str(r["repo"])
    except (OSError, ValueError):
        pass
    return out


def _repo_to_preset_id(repo: str, env: dict | None = None) -> str:
    repo_l = str(repo or "").strip().lower()
    if not repo_l:
        return ""
    for pid, prepo in _tested_brain_repos(env).items():
        if prepo.strip().lower() == repo_l:
            return pid
    return ""


def _path_or_label_to_preset_id(path_str: str, label: str = "", env: dict | None = None) -> str:
    cands = set()
    p_raw = str(path_str or "").strip()
    if p_raw.startswith("preset:"):
        return p_raw.split(":", 1)[1].strip()
    if p_raw:
        p = Path(p_raw)
        cands.add(p.name.lower())
        if p.parent.name == "snapshots" and p.parent.parent.name.startswith("models--"):
            slug = p.parent.parent.name[len("models--"):]
            cands.add(slug.replace("--", "/").split("/")[-1].lower())
            cands.add(slug.split("--")[-1].lower())
    if label:
        cands.add(str(label).strip().lower())
    cands.discard("")
    if not cands:
        return ""
    pres = _presets_map(env)
    for pid, spec in pres.items():
        if not isinstance(spec, dict):
            continue
        folder = str((spec.get("env") or {}).get("OPS_MODEL") or "").strip()
        if folder and Path(folder).name.lower() in cands:
            return pid
        if pid.lower() in cands:
            return pid
    stripped = {re.sub(r"-20\d{6}$", "", c) for c in cands} - cands
    if stripped:
        for pid, spec in pres.items():
            if not isinstance(spec, dict):
                continue
            folder = str((spec.get("env") or {}).get("OPS_MODEL") or "").strip()
            if folder and Path(folder).name.lower() in stripped:
                return pid
    return ""


def _match_preset_id(row: dict, env: dict | None = None) -> str:
    pid = str(row.get("preset") or "").strip()
    if pid:
        return pid
    pid = _repo_to_preset_id(str(row.get("repo") or ""), env)
    if pid:
        return pid
    return _path_or_label_to_preset_id(str(row.get("path") or ""), str(row.get("label") or ""), env)


def _card_row_for_preset(preset_id: str, table_path=None) -> dict | None:
    if not preset_id:
        return None
    import crissa_card_memory as cm  # noqa: PLC0415
    for r in cm.rows(table_path):
        if r.get("group") == "brain" and r.get("preset") == preset_id:
            return r
    return None


def _ops_floor_from_row(row_data: dict | None) -> float:
    if not isinstance(row_data, dict):
        return 0.0
    held = _num(row_data.get("held_gb"))
    weights = _num(row_data.get("weights_gb"))
    if weights and held and weights < held:
        return round(min(held, weights + MIN_KV_OVERHEAD_GIB), 1)
    if held and held > 0:
        return round(held, 1)
    if weights and weights > 0:
        return round(weights + MIN_KV_OVERHEAD_GIB, 1)
    return 0.0


def _drawn_head_cap_gib() -> float:
    try:
        cfg = json.loads((_config_dir() / "flashhead-kit.json").read_text(encoding="utf-8"))["common"]
        return float(cfg["vram_cap_gb"]) + float(cfg["headroom_gb"])
    except Exception:  # noqa: BLE001
        return 12.0


def _probe_flashhead_health(base_url: str, timeout: float = 0.5) -> bool:
    """FlashHead serves GET /health (not /models). True when loaded on GPU so VRAM is not double-counted."""
    url = str(base_url or "").rstrip("/")
    if not url:
        return False
    try:
        with urllib.request.urlopen(url + "/health", timeout=timeout) as r:
            if getattr(r, "status", 200) != 200:
                return False
            d = json.loads(r.read() or b"{}")
            return bool(isinstance(d, dict) and (d.get("ok") or d.get("ready")))
    except Exception:  # noqa: BLE001
        return False


def _drawn_head_active_default(home) -> float:
    try:
        import crissa_mouth_tiers as mt  # noqa: PLC0415
        rec = mt.read(home) or {}
        if "flashhead" in str(rec.get("tier") or ""):
            return _drawn_head_cap_gib()
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def _ops_port_default(home) -> int:
    try:
        import crissa_panel_brain as pb  # noqa: PLC0415
        return int(pb._port_of_agent(home))
    except Exception:  # noqa: BLE001
        return 8000


def _ops_serving_path(home) -> str:
    try:
        import crissa_panel_brain as pb  # noqa: PLC0415
        sv = pb.serving_now(home)
        if sv and sv.get("answering") and isinstance(sv.get("identity"), dict):
            return str(sv["identity"].get("path") or "").strip()
    except Exception:  # noqa: BLE001
        pass
    try:
        import crissa_brain_flags as bf  # noqa: PLC0415
        d = bf._ops_model_dir(_home(home))
        return str(d) if d is not None else ""
    except Exception:  # noqa: BLE001
        return ""


def _docker_shrink_note(target_share: float | None = None) -> str:
    tgt = (" (mem_fraction=%.3f)" % target_share) if (target_share is not None and math.isfinite(target_share)) else ""
    return (
        "Ops runs as a pre-built Docker container (docker start), which keeps its baked VRAM share across restarts. "
        "Recreate that container with the target memory fraction%s to free room for Crew." % tgt
    )


def _ops_launch_mode(home, env=None) -> tuple[bool, str]:
    """Return (ops_shrink_capable, ops_shrink_note).

    Pre-built static `docker start` stored pairs in brain-roads.json cannot change their memory fraction on restart,
    so we fail closed instead of bouncing Ops for minutes and freeing 0 GiB.
    """
    try:
        import crissa_panel_brain as pb  # noqa: PLC0415
        rm = pb.roads_mod()
        if rm is not None:
            _key, row = pb._stored_pair_for_lane("ops", _home(home), rm)
            if isinstance(row, dict) and row.get("whole"):
                start = [str(x) for x in (row.get("start") or [])]
                if len(start) >= 2 and start[0] == "docker" and start[1] == "start":
                    return False, _docker_shrink_note()
    except Exception:  # noqa: BLE001 - inability to inspect stored pair leaves default lane check intact
        pass
    return True, ""


def _snap_file(path: Path) -> dict:
    """Capture exact prior bytes (or absence) for atomic rollback."""
    p = Path(path)
    try:
        if p.is_file():
            return {"path": str(p), "existed": True, "data": p.read_bytes()}
    except OSError:
        pass
    return {"path": str(p), "existed": False, "data": None}


def _restore_file(snap: dict | None) -> bool:
    """Restore a snapshot captured by _snap_file atomically with 0600 mode."""
    if not isinstance(snap, dict) or not snap.get("path"):
        return False
    p = Path(snap["path"])
    if snap.get("existed"):
        data = snap.get("data")
        if not isinstance(data, (bytes, bytearray)):
            return False
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
        try:
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                pass
            with os.fdopen(fd, "wb") as f:
                f.write(bytes(data))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return True
    try:
        if p.exists() or p.is_symlink():
            p.unlink()
    except OSError:
        pass
    return True


def _read_post_ops_hold_gib(world: dict, *, post_ops_hold_fn=None, run=None, proc_root=None) -> float | None:
    """Read live Ops VRAM hold in GiB after restart (injectable for tests)."""
    if post_ops_hold_fn is not None:
        raw = post_ops_hold_fn()
        return round(float(raw), 1) if raw is not None else None
    import crissa_panel_krew_models as km  # noqa: PLC0415
    o_port = int(world.get("ops_port") or 8000)
    ob, _cmd = km.hold_on_port(o_port, run, proc_root)
    return None if ob is None else round(float(ob) / GIB, 1)


def read_world(
    home=None,
    *,
    env=None,
    run=None,
    proc_root: Path | None = None,
    probe=None,
    card=None,
    ops_hold=None,
    crew_hold=None,
    ops_serving: str | None = None,
    ops_model_dir=None,
    table_path=None,
    ops_port: int | None = None,
    crew_port: int | None = None,
    drawn_head_active=None,
    drawn_head_kept=None,
    overrides: dict | None = None,
    state: dict | None = None,
    ops_shrink_capable: bool | None = None,
    ops_shrink_note: str | None = None,
) -> dict:
    """Gather live card, Ops, Crew, drawn-head, and saved state readings (every reader injectable)."""
    import crissa_panel_krew_models as km  # noqa: PLC0415
    import crissa_pack_brain as pack_brain  # noqa: PLC0415
    import crissa_brain_flags as bf  # noqa: PLC0415

    h = _home(home)
    e = os.environ if env is None else env
    mem = card() if card is not None else km.card_memory(run)
    card_read = bool(mem and mem.get("read"))
    total_gib = round(float(mem["total"]) / GIB, 1) if card_read and mem.get("total") is not None else 0.0
    used_gib = round(float(mem["used"]) / GIB, 1) if card_read and mem.get("used") is not None else 0.0
    free_gib = round(float(mem["free"]) / GIB, 1) if card_read and mem.get("free") is not None else 0.0

    o_port = _ops_port_default(h) if ops_port is None else int(ops_port)
    c_port = km.port(e) if crew_port is None else int(crew_port)

    if ops_hold is not None:
        ops_hold_gib = round(max(0.0, float(ops_hold)), 1)
    elif card_read:
        ob, _ocmd = km.hold_on_port(o_port, run, proc_root)
        ops_hold_gib = round(float(ob) / GIB, 1) if ob else 0.0
    else:
        ops_hold_gib = 0.0

    if crew_hold is not None:
        crew_hold_gib = round(max(0.0, float(crew_hold)), 1)
    elif card_read:
        cb, _ccmd = km.hold_on_port(c_port, run, proc_root)
        crew_hold_gib = round(float(cb) / GIB, 1) if cb else 0.0
    else:
        crew_hold_gib = 0.0

    if drawn_head_kept is not None:
        drawn_head_kept_gib = round(max(0.0, float(drawn_head_kept)), 1)
    else:
        fh_probe = _probe_flashhead_health if probe is None else probe
        drawn_head_kept_gib = round(max(0.0, float(pack_brain.drawn_head_gb(h, probe=fh_probe))), 1)

    if drawn_head_active is not None:
        drawn_head_active_gib = round(max(0.0, float(drawn_head_active)), 1)
    else:
        drawn_head_active_gib = round(max(0.0, float(_drawn_head_active_default(h))), 1)

    ops_path = ""
    if ops_serving is not None:
        ops_path = str(ops_serving).strip()
    elif ops_model_dir is not None:
        ops_path = str(ops_model_dir).strip()
    else:
        ops_path = _ops_serving_path(h)

    ops_preset_id = _path_or_label_to_preset_id(ops_path, Path(ops_path).name if ops_path else "", e)
    ops_card_row = _card_row_for_preset(ops_preset_id, table_path) if ops_preset_id else None
    ops_row_id = str(ops_card_row.get("id") or "") if ops_card_row else ""
    ops_floor_gib = _ops_floor_from_row(ops_card_row)

    ov = overrides if overrides is not None else bf.load_overrides(h)
    ops_ov_frac = _num((((ov or {}).get("lanes") or {}).get("ops") or {}).get("gpu_memory_utilization"))

    st = state if state is not None else load_state(h)
    ops_shrunk = bool(st.get("ops_shrunk"))
    prior_ops_frac = _num(st.get("prior_ops_frac"))

    if ops_shrink_capable is None:
        capable, cap_note = _ops_launch_mode(h, e)
    else:
        capable = bool(ops_shrink_capable)
        cap_note = str(ops_shrink_note or ("" if capable else _docker_shrink_note()))
    if ops_shrink_note is not None:
        cap_note = str(ops_shrink_note)

    return {
        "card_read": card_read,
        "total_gib": total_gib,
        "used_gib": used_gib,
        "free_gib": free_gib,
        "ops_hold_gib": ops_hold_gib,
        "crew_hold_gib": crew_hold_gib,
        "drawn_head_kept_gib": drawn_head_kept_gib,
        "drawn_head_active_gib": drawn_head_active_gib,
        "ops_preset_id": ops_preset_id,
        "ops_row_id": ops_row_id,
        "ops_model_path": ops_path,
        "ops_floor_gib": ops_floor_gib,
        "ops_override_frac": ops_ov_frac,
        "ops_shrunk": ops_shrunk,
        "prior_ops_frac": prior_ops_frac,
        "ops_shrink_capable": capable,
        "ops_shrink_note": cap_note,
        "state": dict(st),
        "ops_port": o_port,
        "crew_port": c_port,
    }


def _row_need(row: dict, table_path=None, env: dict | None = None) -> tuple[float | None, str, str]:
    """Return (need_gib, need_source, preset_id) for a candidate Krew model row."""
    import crissa_card_memory as cm  # noqa: PLC0415
    preset_id = _match_preset_id(row, env)
    if preset_id:
        n = cm.brain_need_for_preset(preset_id, table_path)
        if n and _num(n.get("held_gb")):
            return round(float(n["held_gb"]), 1), "measured", preset_id
    sb = _num(row.get("size_bytes"))
    if sb is None:
        sb = _num(row.get("weight"))
    if sb is not None and sb > 0:
        return round(float(sb) / GIB, 1), "files", preset_id
    return None, "unknown", preset_id


def _compute_target_ops_share(world: dict, needed_reclaim_gib: float, table_path=None) -> float | None:
    """Compute a clamped Ops gpu_memory_utilization share in [0.25, 0.85] that frees needed room."""
    import crissa_card_memory as cm  # noqa: PLC0415
    total_gib = float(world.get("total_gib") or 0.0)
    free_gib = float(world.get("free_gib") or 0.0)
    ops_hold_gib = float(world.get("ops_hold_gib") or 0.0)
    ops_floor_gib = float(world.get("ops_floor_gib") or 0.0)
    drawn_kept = float(world.get("drawn_head_kept_gib") or 0.0)
    drawn_active = float(world.get("drawn_head_active_gib") or 0.0)
    ops_row_id = str(world.get("ops_row_id") or "")

    denom = max(total_gib - drawn_active, 1.0)
    fallback_share = (
        round(min(SHARE_MAX, max(SHARE_SOLVER_MIN, ops_floor_gib / denom)), 3)
        if ops_floor_gib > 0 else None
    )

    if ops_row_id and (free_gib + ops_hold_gib) > 0:
        free_before_ops_mib = (free_gib + ops_hold_gib) * 1024.0
        got = cm.start_share(ops_row_id, free_before_ops_mib, kept_gb=drawn_kept, path=table_path)
        if got.get("ok") and _num(got.get("share")) is not None:
            cand = round(min(SHARE_MAX, max(SHARE_SOLVER_MIN, float(got["share"]))), 3)
            # If the measured share still leaves too little room to reclaim what Crew needs, use the floor share.
            implied_hold = cand * (free_gib + ops_hold_gib)
            if (ops_hold_gib - implied_hold) >= needed_reclaim_gib or fallback_share is None:
                return cand
    return fallback_share


def solve_row(row: dict, world: dict, *, table_path=None, env: dict | None = None) -> dict:
    """Solve live VRAM fit for one candidate Crew model row against the live world."""
    need_gib, need_source, preset_id = _row_need(row, table_path, env)
    ops_hold_gib = float(world.get("ops_hold_gib") or 0.0)
    ops_floor_gib = float(world.get("ops_floor_gib") or 0.0)
    ops_reclaimable = round(max(0.0, ops_hold_gib - ops_floor_gib), 1) if (ops_hold_gib > 0 and ops_floor_gib > 0) else 0.0

    base = {
        "preset_id": preset_id,
        "need_gib": need_gib,
        "need_source": need_source,
        "headroom_gib": None,
        "tight_headroom": False,
        "ops_hold_gib": round(ops_hold_gib, 1),
        "ops_floor_gib": round(ops_floor_gib, 1),
        "ops_reclaimable_gib": ops_reclaimable,
        "target_ops_share": None,
        "fix": None,
    }

    if not world.get("card_read"):
        return {**base, "status": "unknown", "summary": "Card memory could not be read just now."}
    if need_gib is None:
        return {**base, "status": "unknown", "summary": "Model memory requirement is not known yet."}

    free_gib = float(world.get("free_gib") or 0.0)
    crew_hold_gib = float(world.get("crew_hold_gib") or 0.0)
    drawn_kept = float(world.get("drawn_head_kept_gib") or 0.0)
    drawn_active = float(world.get("drawn_head_active_gib") or 0.0)

    avail_now = free_gib + crew_hold_gib - drawn_kept - SAFETY_GIB
    headroom_now = round(avail_now - need_gib, 1)
    src_tag = "measured" if need_source == "measured" else "file size"

    if headroom_now >= 0.0:
        tight = drawn_active > 0.0 and headroom_now < HEADROOM_WARN_GIB
        note = " Tight headroom beside drawn face." if tight else ""
        return {
            **base,
            "status": "fits_now",
            "headroom_gib": headroom_now,
            "tight_headroom": tight,
            "summary": "Fits now: needs %s GiB (%s), ~%s GiB headroom left.%s"
                       % (_gib_str(need_gib), src_tag, _gib_str(headroom_now), note),
        }

    avail_with_shrink = avail_now + ops_reclaimable
    headroom_shrink = round(avail_with_shrink - need_gib, 1)
    needed_reclaim = round(need_gib - avail_now, 1)
    target_share = _compute_target_ops_share(world, needed_reclaim, table_path)

    if ops_reclaimable >= MIN_RECLAIM_GIB and headroom_shrink >= 0.0 and target_share is not None:
        tight = drawn_active > 0.0 and headroom_shrink < HEADROOM_WARN_GIB
        note = " Tight headroom beside drawn face." if tight else ""
        fix = {
            "action": "shrink_ops_and_use",
            "label": "Shrink Ops KV & Select",
            "target_ops_share": target_share,
            "ops_before_gib": round(ops_hold_gib, 1),
            "ops_after_gib": round(ops_floor_gib, 1),
            "reclaim_gib": ops_reclaimable,
            "crew_path": str(row.get("path") or ""),
            "warning": SHRINK_WARNING,
        }
        return {
            **base,
            "status": "fits_with_ops_shrink",
            "headroom_gib": headroom_shrink,
            "tight_headroom": tight,
            "target_ops_share": target_share,
            "fix": fix,
            "summary": "Needs %s GiB (%s). Shrinking Ops KV frees ~%s GiB (%s GiB -> %s GiB), leaving ~%s GiB headroom.%s"
                       % (_gib_str(need_gib), src_tag, _gib_str(ops_reclaimable),
                          _gib_str(ops_hold_gib), _gib_str(ops_floor_gib), _gib_str(headroom_shrink), note),
        }

    return {
        **base,
        "status": "share_only",
        "headroom_gib": headroom_now,
        "tight_headroom": False,
        "target_ops_share": target_share,
        "summary": "Share Ops: needs %s GiB (%s), short by ~%s GiB even after Ops KV shrink."
                   % (_gib_str(need_gib), src_tag, _gib_str(abs(headroom_shrink))),
    }


def _find_installed_for_preset(preset_id: str, rows: list[dict], env: dict | None = None) -> dict | None:
    target = preset_id.strip().lower()
    for r in rows or []:
        if not isinstance(r, dict) or not r.get("present"):
            continue
        p = str(r.get("path") or "")
        if not p or p.startswith("preset:"):
            continue
        if _match_preset_id(r, env).lower() == target:
            return r
    return None


def solve_dual_modes(world: dict, rows: list[dict], *, table_path=None, env: dict | None = None) -> list[dict]:
    """Compute dual-lane solutions for the allowlisted dual pairs (never claiming dual benchmarking)."""
    import crissa_card_memory as cm  # noqa: PLC0415
    total_gib = float(world.get("total_gib") or 0.0)
    face_gib = float(world.get("drawn_head_active_gib") or 0.0)
    card_read = bool(world.get("card_read")) and total_gib > 0.0

    out: list[dict] = []
    for spec in DUAL_PAIRS:
        row_data = cm.row(spec["row_id"], table_path) or {}
        held_gib = float(_num(row_data.get("held_gb")) or 0.0)
        weights_gib = float(_num(row_data.get("weights_gb")) or 0.0)
        start = row_data.get("start") if isinstance(row_data.get("start"), dict) else {}
        pool_tokens = start.get("pool_tokens")
        context = start.get("context")

        inst_row = _find_installed_for_preset(spec["preset"], rows, env)
        installed = inst_row is not None
        model_path = str(inst_row.get("path") or "") if inst_row else ""

        full_dual_total = round(2.0 * held_gib + face_gib, 1)
        headroom_measured_gib = round(total_gib - full_dual_total, 1) if card_read else None

        estimated_kv_trim = False
        target_per_lane_gib = held_gib
        target_share = None
        headroom_gib = headroom_measured_gib

        if not card_read or held_gib <= 0.0:
            status = "unknown"
            summary = "Card memory or single-lane measurement is unavailable."
        elif headroom_measured_gib >= SAFETY_GIB and (face_gib <= 0.0 or headroom_measured_gib >= HEADROOM_WARN_GIB):
            status = "fits_measured"
            target_per_lane_gib = held_gib
            target_share = round(min(DUAL_SHARE_MAX, max(SHARE_SOLVER_MIN, held_gib / max(total_gib - face_gib, 1.0))), 3)
            summary = "2x %s GiB + %s GiB face = %s GiB (~%s GiB headroom on %s GiB card)." % (
                _gib_str(held_gib), _gib_str(face_gib), _gib_str(full_dual_total),
                _gib_str(headroom_measured_gib), _gib_str(total_gib),
            )
        else:
            per_lane_gib = round((total_gib - face_gib - 6.0) / 2.0, 1)
            if per_lane_gib >= weights_gib + MIN_KV_OVERHEAD_GIB:
                status = "fits_with_kv_trim"
                estimated_kv_trim = True
                target_per_lane_gib = per_lane_gib
                target_share = round(
                    min(DUAL_SHARE_MAX, max(SHARE_SOLVER_MIN, per_lane_gib / max(total_gib - face_gib, 1.0))), 3
                )
                headroom_gib = round(total_gib - face_gib - 2.0 * per_lane_gib, 1)
                summary = (
                    "Full KV (%s GiB) exceeds room; KV-trimmed estimate caps each lane at ~%s GiB "
                    "(+%s GiB face, ~%s GiB headroom)."
                    % (_gib_str(full_dual_total), _gib_str(per_lane_gib), _gib_str(face_gib), _gib_str(headroom_gib))
                )
            elif 2.0 * held_gib + SAFETY_GIB <= total_gib:
                status = "painted_mouth_only"
                headroom_gib = round(total_gib - 2.0 * held_gib, 1)
                summary = "Fits only with Painted mouth (no drawn face): 2x %s GiB leaves ~%s GiB headroom." % (
                    _gib_str(held_gib), _gib_str(headroom_gib),
                )
            else:
                status = "wont_fit"
                summary = "Needs %s GiB (or trimmed KV above %s GiB per lane) on a %s GiB card." % (
                    _gib_str(full_dual_total), _gib_str(weights_gib + MIN_KV_OVERHEAD_GIB), _gib_str(total_gib),
                )

        honesty_note = HONESTY_BASE
        if estimated_kv_trim:
            honesty_note += " Trimmed KV figure is an estimate."

        out.append({
            "id": spec["id"],
            "label": spec["label"],
            "preset": spec["preset"],
            "row_id": spec["row_id"],
            "installed": installed,
            "model_path": model_path,
            "status": status,
            "measured_dual": False,
            "estimated_kv_trim": estimated_kv_trim,
            "honesty_note": honesty_note,
            "held_gib": held_gib,
            "weights_gib": weights_gib,
            "face_gib": round(face_gib, 1),
            "full_dual_total_gib": full_dual_total,
            "headroom_measured_gib": headroom_measured_gib,
            "headroom_gib": headroom_gib,
            "target_per_lane_gib": target_per_lane_gib,
            "target_share": target_share,
            "pool_tokens": pool_tokens,
            "context": context,
            "summary": summary,
            "warning": SHRINK_WARNING,
        })
    return out


def snapshot(
    krew_view: dict,
    *,
    home=None,
    env=None,
    world: dict | None = None,
    table_path=None,
) -> dict:
    """Enrich a /v1/krew-models payload with live VRAM fit solutions and dual-mode cards."""
    import crissa_brain_flags as bf  # noqa: PLC0415
    e = os.environ if env is None else env
    w = read_world(home, env=e, table_path=table_path) if world is None else world
    models = list((krew_view or {}).get("models") or [])
    fit_map: dict[str, dict] = {}
    for row in models:
        if not isinstance(row, dict):
            continue
        sol = solve_row(row, w, table_path=table_path, env=e)
        row["vram_fit"] = sol
        if row.get("path"):
            fit_map[str(row["path"])] = sol
    dual_modes = solve_dual_modes(w, models, table_path=table_path, env=e)
    st = w.get("state") if isinstance(w.get("state"), dict) else {}
    return {
        "on": True,
        "brain_flags_on": bf.on(e),
        "world": {
            k: v for k, v in w.items() if k != "state"
        },
        "ops_shrunk": bool(w.get("ops_shrunk")),
        "prior_ops_frac": w.get("prior_ops_frac"),
        "target_ops_share": _num(st.get("target_ops_share")),
        "pair_id": str(st.get("pair_id") or ""),
        "rows": fit_map,
        "dual_modes": dual_modes,
        "safety_gib": SAFETY_GIB,
        "headroom_warn_gib": HEADROOM_WARN_GIB,
    }


def _check_privacy_locked(home, env, privacy_locked_fn) -> str:
    """Fail closed: return refusal message if Office mode has an open document or check errors."""
    try:
        if privacy_locked_fn is not None:
            is_locked = bool(privacy_locked_fn())
        else:
            import crissa_privacy_mode as pm  # noqa: PLC0415
            is_locked = bool(pm.locked(home, env))
    except Exception:  # noqa: BLE001 - fail closed on privacy check failure
        is_locked = True
    if is_locked:
        return "Refused while a document is open in Office mode. Close the document first."
    return ""


def _check_busy(home, busy_fn) -> str:
    """Fail closed: return refusal message if a turn/conversation/job is busy or check errors."""
    try:
        if busy_fn is not None:
            msg = busy_fn()
        else:
            import crissa_panel_brain as pb  # noqa: PLC0415
            msg = pb.busy_refusal(home)
    except Exception as exc:  # noqa: BLE001
        return "Refused because busy state could not be verified (%s)." % type(exc).__name__
    return str(msg or "").strip()


def _validate_target_share(raw) -> tuple[float | None, str]:
    v = _num(raw)
    if v is None:
        return None, "target_ops_share must be a finite number."
    if v < SHARE_MIN or v > SHARE_MAX:
        return None, "target_ops_share must be between %.2f and %.2f." % (SHARE_MIN, SHARE_MAX)
    return round(v, 4), ""


def _validate_crew_path(crew_path: str, *, roots=None, env=None) -> str:
    """Return '' if safe & under hub roots, else refusal sentence."""
    import crissa_panel_krew_models as km  # noqa: PLC0415
    if not crew_path:
        return ""
    p = Path(crew_path)
    if not p.is_absolute():
        return "Crew model path must be an absolute path inside the Hugging Face hub."
    hubs = km.hub_roots(env) if roots is None else roots
    if not km._under_hub(p, hubs):
        return "That folder is not inside this computer's Hugging Face hub."
    found = next((r for r in km.models_in_hub(hubs) if r["path"] == str(p) or Path(r["path"]) == p), None)
    if found is None:
        return "That folder is not a recognized model in the Hugging Face hub."
    return ""


def _build_preview(action: str, body: dict, world: dict, rows: list[dict], table_path=None) -> dict:
    if action == "shrink_ops_and_use":
        return {
            "action": action,
            "target_ops_share": body.get("target_ops_share"),
            "ops_before_gib": world.get("ops_hold_gib"),
            "ops_after_gib": world.get("ops_floor_gib"),
            "warning": SHRINK_WARNING,
        }
    if action == "restore_ops_full":
        return {
            "action": action,
            "prior_ops_frac": world.get("prior_ops_frac"),
            "warning": "Restarts Ops (~2-3 min, pauses talk) to restore its previous VRAM share.",
        }
    if action == "dual_mode":
        pair_id = str(body.get("pair_id") or "")
        sols = solve_dual_modes(world, rows, table_path=table_path)
        sol = next((x for x in sols if x["id"] == pair_id), None)
        return {
            "action": action,
            "pair_id": pair_id,
            "dual": sol,
            "warning": SHRINK_WARNING,
        }
    return {"action": action}


def apply_vram_action(
    body: dict,
    *,
    home=None,
    env=None,
    world: dict | None = None,
    rows: list[dict] | None = None,
    roots=None,
    table_path=None,
    apply_ops_fn=None,
    write_crew_fn=None,
    save_crew_flags_fn=None,
    privacy_locked_fn=None,
    busy_fn=None,
    lock=None,
    ops_swap_road_fn=None,
    post_ops_hold_fn=None,
    pb_world=None,
    roads=None,
    test_fn=None,
    probe_fn=None,
    run=None,
    proc_root=None,
) -> tuple[int, dict]:
    """Execute a guarded Krew VRAM action (shrink_ops_and_use | restore_ops_full | dual_mode)."""
    import crissa_brain_flags as bf  # noqa: PLC0415
    import crissa_panel_brain as pb  # noqa: PLC0415
    import crissa_panel_krew_models as km  # noqa: PLC0415

    b = body if isinstance(body, dict) else {}
    action = str(b.get("action") or "").strip()
    if action not in VALID_ACTIONS:
        return 400, {"ok": False, "error": "Unknown VRAM action. Expected one of: %s." % ", ".join(VALID_ACTIONS)}

    h = _home(home)
    e = os.environ if env is None else env
    w = read_world(h, env=e, table_path=table_path) if world is None else world
    row_list = list(rows) if rows is not None else []
    if action == "dual_mode" and rows is None:
        row_list = km.models_in_hub(km.hub_roots(e) if roots is None else roots)

    if b.get("confirm") is not True:
        return 400, {
            "ok": False,
            "confirm_required": True,
            "error": "Explicit confirmation required before restarting Ops.",
            "preview": _build_preview(action, b, w, row_list, table_path=table_path),
        }

    # BLOCKER 2: fail closed for static pre-built `docker start` stored pairs (never bounce for 0 GiB freed).
    if "ops_shrink_capable" in w:
        capable = bool(w.get("ops_shrink_capable"))
        cap_note = str(w.get("ops_shrink_note") or "")
    else:
        capable, cap_note = _ops_launch_mode(h, e)
    if not capable:
        hint_share = _num(b.get("target_ops_share"))
        if hint_share is None and action == "dual_mode":
            pid = str(b.get("pair_id") or "").strip()
            dsol = next((x for x in solve_dual_modes(w, row_list, table_path=table_path) if x["id"] == pid), None)
            hint_share = _num(dsol.get("target_share")) if dsol else None
        msg = _docker_shrink_note(hint_share) if (hint_share is not None or not cap_note) else cap_note
        return 409, {"ok": False, "ops_shrink_capable": False, "error": msg}

    priv_msg = _check_privacy_locked(h, e, privacy_locked_fn)
    if priv_msg:
        return 409, {"ok": False, "error": priv_msg}

    busy_msg = _check_busy(h, busy_fn)
    if busy_msg:
        return 409, {"ok": False, "error": busy_msg}

    op_lock = pb._LOCK if lock is None else lock
    if not op_lock.acquire(blocking=False):
        return 409, {"ok": False, "error": "Another brain operation is already running."}

    try:
        cur_state = load_state(h)
        cur_ov = bf.load_overrides(h)
        cur_ops_frac = _num((((cur_ov or {}).get("lanes") or {}).get("ops") or {}).get("gpu_memory_utilization"))
        prior_ops_frac = (
            _num(cur_state.get("prior_ops_frac"))
            if cur_state.get("ops_shrunk")
            else cur_ops_frac
        )

        def _do_apply_ops(patch: dict) -> dict:
            if apply_ops_fn is not None:
                return apply_ops_fn(patch)
            return pb.apply_lane_flags(
                "ops",
                patch,
                home=h,
                env=e,
                world=pb_world,
                roads=roads,
                test_fn=test_fn,
                probe_fn=probe_fn,
                _already_locked=True,
            )

        def _do_write_crew(path: str) -> dict:
            if write_crew_fn is not None:
                return write_crew_fn(path)
            return km.write_choice(path, h, roots=roots, env=e)

        def _do_save_crew_flags(patch: dict) -> dict:
            if save_crew_flags_fn is not None:
                return save_crew_flags_fn(patch)
            return bf.save_lane_flags("crew", patch, h)

        def _verify_vram_dropped() -> tuple[bool, float | None]:
            pre_hold = float(w.get("ops_hold_gib") or 0.0)
            if pre_hold <= 0.0:
                return True, None
            if post_ops_hold_fn is None and apply_ops_fn is not None:
                return True, None
            post_hold = _read_post_ops_hold_gib(w, post_ops_hold_fn=post_ops_hold_fn, run=run, proc_root=proc_root)
            if post_hold is not None and post_hold >= pre_hold - 1.0:
                return False, post_hold
            return True, post_hold

        if action == "shrink_ops_and_use":
            target_share, share_err = _validate_target_share(b.get("target_ops_share"))
            if share_err:
                return 400, {"ok": False, "error": share_err}
            crew_path = str(b.get("crew_path") or "").strip()
            if crew_path and write_crew_fn is None:
                path_err = _validate_crew_path(crew_path, roots=roots, env=e)
                if path_err:
                    return 400, {"ok": False, "error": path_err}
            ops_res = _do_apply_ops({"gpu_memory_utilization": target_share})
            if not isinstance(ops_res, dict) or not ops_res.get("ok"):
                err = (ops_res or {}).get("error") if isinstance(ops_res, dict) else "Ops apply failed."
                rolled = bool((ops_res or {}).get("rolled_back")) if isinstance(ops_res, dict) else False
                return (409 if rolled else 500), {
                    "ok": False,
                    "rolled_back": rolled,
                    "error": str(err or "Ops apply failed; Crew choice unchanged."),
                }
            dropped, post_hold = _verify_vram_dropped()
            if not dropped:
                _do_apply_ops({"gpu_memory_utilization": prior_ops_frac})
                return 409, {
                    "ok": False,
                    "rolled_back": True,
                    "pre_ops_hold_gib": float(w.get("ops_hold_gib") or 0.0),
                    "post_ops_hold_gib": post_hold,
                    "error": "Ops restarted without releasing GPU memory; rolled back.",
                }
            save_state({
                "ops_shrunk": True,
                "prior_ops_frac": prior_ops_frac,
                "target_ops_share": target_share,
                "pair_id": "",
                "reason": "shrink_ops_and_use",
                "at": _iso_now(),
            }, h)
            crew_res = None
            if crew_path:
                crew_res = _do_write_crew(crew_path)
                if not isinstance(crew_res, dict) or not crew_res.get("ok"):
                    return 409, {
                        "ok": False,
                        "ops_shrunk": True,
                        "target_ops_share": target_share,
                        "error": str((crew_res or {}).get("error") or "Ops was shrunk, but Crew choice could not be saved."),
                        "ops": ops_res,
                        "crew": crew_res,
                    }
            return 200, {
                "ok": True,
                "action": action,
                "ops_shrunk": True,
                "prior_ops_frac": prior_ops_frac,
                "target_ops_share": target_share,
                "ops": ops_res,
                "crew": crew_res,
            }

        if action == "restore_ops_full":
            if float(w.get("crew_hold_gib") or 0.0) > CREW_ACTIVE_GIB:
                return 409, {
                    "ok": False,
                    "error": "Stop Crew before restoring Ops to full greedy VRAM so the card does not run out of memory.",
                }
            restore_val = _num(cur_state.get("prior_ops_frac")) if cur_state.get("ops_shrunk") else None
            ops_res = _do_apply_ops({"gpu_memory_utilization": restore_val})
            if not isinstance(ops_res, dict) or not ops_res.get("ok"):
                err = (ops_res or {}).get("error") if isinstance(ops_res, dict) else "Ops restore failed."
                rolled = bool((ops_res or {}).get("rolled_back")) if isinstance(ops_res, dict) else False
                return (409 if rolled else 500), {
                    "ok": False,
                    "rolled_back": rolled,
                    "error": str(err or "Ops restore failed."),
                }
            save_state({
                "ops_shrunk": False,
                "prior_ops_frac": None,
                "target_ops_share": None,
                "pair_id": "",
                "reason": "restore_ops_full",
                "at": _iso_now(),
            }, h)
            return 200, {
                "ok": True,
                "action": action,
                "ops_shrunk": False,
                "restored_ops_frac": restore_val,
                "ops": ops_res,
            }

        # action == "dual_mode" (BLOCKER 3: validate -> snapshot ALL -> Ops FIRST + VRAM check -> Crew -> full rollback on failure)
        pair_id = str(b.get("pair_id") or "").strip()
        if pair_id not in DUAL_BY_ID:
            return 400, {
                "ok": False,
                "error": "Unknown dual mode pair. Expected one of: %s." % ", ".join(DUAL_BY_ID.keys()),
            }
        sols = solve_dual_modes(w, row_list, table_path=table_path)
        sol = next((x for x in sols if x["id"] == pair_id), None)
        if not sol or not sol.get("installed"):
            return 409, {
                "ok": False,
                "error": "%s weights are not installed on this computer yet." % DUAL_BY_ID[pair_id]["label"],
            }
        if sol.get("status") not in ("fits_measured", "fits_with_kv_trim"):
            return 409, {
                "ok": False,
                "error": "%s does not fit in this card configuration (%s)." % (sol["label"], sol["status"]),
                "dual": sol,
            }
        target_share = _num(sol.get("target_share"))
        if target_share is None:
            return 409, {"ok": False, "error": "Could not compute a safe dual-lane VRAM share."}

        model_path = str(sol.get("model_path") or "")
        if model_path and write_crew_fn is None:
            path_err = _validate_crew_path(model_path, roots=roots, env=e)
            if path_err:
                return 400, {"ok": False, "error": path_err}

        # Step 2: snapshot ALL mutable files BEFORE any write.
        overrides_snap = bf.snapshot(h)
        krew_choice_snap = _snap_file(h / "krew-model.json")
        crew_dropin_snap = _snap_file(km.unit_dropin_dir(env=e) / _krew_door.DROPIN_NAME)
        state_snap = _snap_file(state_path(h))

        # Step 3: apply Ops KV share FIRST (frees card memory so Crew _fits() sees post-shrink free VRAM).
        ops_res = _do_apply_ops({"gpu_memory_utilization": target_share})
        if not isinstance(ops_res, dict) or not ops_res.get("ok"):
            err = (ops_res or {}).get("error") if isinstance(ops_res, dict) else "Ops dual-mode apply failed."
            rolled = bool((ops_res or {}).get("rolled_back")) if isinstance(ops_res, dict) else False
            return (409 if rolled else 500), {
                "ok": False,
                "rolled_back": rolled,
                "error": str(err or "Ops dual-mode apply failed."),
                "dual": sol,
            }
        dropped, post_hold = _verify_vram_dropped()
        if not dropped:
            _do_apply_ops({"gpu_memory_utilization": prior_ops_frac})
            return 409, {
                "ok": False,
                "rolled_back": True,
                "pre_ops_hold_gib": float(w.get("ops_hold_gib") or 0.0),
                "post_ops_hold_gib": post_hold,
                "error": "Ops restarted without releasing GPU memory; rolled back.",
                "dual": sol,
            }

        # Step 4: write Crew override + Crew model choice; roll back EVERYTHING on ANY failure.
        def _rollback_all() -> None:
            bf.restore(overrides_snap)
            _restore_file(krew_choice_snap)
            _restore_file(crew_dropin_snap)
            _restore_file(state_snap)
            _do_apply_ops({"gpu_memory_utilization": prior_ops_frac})

        try:
            crew_flags_res = _do_save_crew_flags({"gpu_memory_utilization": target_share})
            if isinstance(crew_flags_res, dict) and crew_flags_res.get("ok") is False:
                _rollback_all()
                return 409, {
                    "ok": False,
                    "rolled_back": True,
                    "error": str(crew_flags_res.get("error") or "Could not save Crew dual-mode flags; rolled back."),
                    "dual": sol,
                }
            crew_res = _do_write_crew(model_path) if model_path else {"ok": False, "error": "No model path found."}
            if not isinstance(crew_res, dict) or not crew_res.get("ok"):
                _rollback_all()
                return 409, {
                    "ok": False,
                    "rolled_back": True,
                    "error": str((crew_res or {}).get("error") or "Could not save Crew dual-mode model choice; rolled back."),
                    "crew": crew_res,
                    "dual": sol,
                }
        except Exception as exc:  # noqa: BLE001 - deterministic rollback on ANY exception
            _rollback_all()
            return 409, {
                "ok": False,
                "rolled_back": True,
                "error": "Dual mode Crew setup failed (%s); rolled back." % type(exc).__name__,
                "dual": sol,
            }

        save_state({
            "ops_shrunk": True,
            "prior_ops_frac": prior_ops_frac,
            "target_ops_share": target_share,
            "pair_id": pair_id,
            "reason": "dual_mode",
            "at": _iso_now(),
        }, h)

        ops_swap_note = ""
        if str(w.get("ops_preset_id") or "") != sol["preset"]:
            if ops_swap_road_fn is not None:
                swapped = ops_swap_road_fn(sol["preset"])
                if not (isinstance(swapped, dict) and swapped.get("ok")):
                    ops_swap_note = (
                        "Ops KV share was trimmed to %.3f. Select %s as the Ops model on the Core tab to complete the pair."
                        % (target_share, sol["label"])
                    )
            else:
                ops_swap_note = (
                    "Ops KV share was trimmed to %.3f. Select %s as the Ops model on the Core tab to complete the pair."
                    % (target_share, sol["label"])
                )

        return 200, {
            "ok": True,
            "action": action,
            "pair_id": pair_id,
            "ops_shrunk": True,
            "target_share": target_share,
            "ops_swap_note": ops_swap_note,
            "dual": sol,
            "crew_flags": crew_flags_res,
            "crew": crew_res,
            "ops": ops_res,
        }
    finally:
        op_lock.release()
