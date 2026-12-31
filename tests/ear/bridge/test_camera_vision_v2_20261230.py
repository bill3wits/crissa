"""Tests for Build 32 Slice 5 — Room Vision v2 (2026-12-30):
RAM ring-buffer frame burst + permission-gated motor gimbal lease + Single/Double Secure law.

100% offline: uses injectable hooks on `camera_call` (zero live ports, zero camera devices, zero disk writes).
"""
from __future__ import annotations

import base64
import json
import re
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import tool_gate  # noqa: E402
from crissa_bridge import (  # noqa: E402
    camera_call,
    connect,
    office_clean,
    privacy_calls,
    tool_gate_call,
    tool_loader,
)

FRESH_HEADERS = {"X-Capture-Ok": "1", "X-Frame-Age-Sec": "0.05"}
BRAIN_URL = "http://127.0.0.1:8000/v1/chat/completions"
QWEN4_MODEL = "Qwen4-35B-A3B-NVFP4"
TEXT_MODEL = "NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4"


def _make_jpeg(width: int = 640, height: int = 360, marker_byte: int = 0xAA) -> bytes:
    """Minimal valid JFIF JPEG with SOF0 dimensions and a unique marker byte."""
    app0 = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = struct.pack(">BHHBB", 8, height, width, 1, 1) + b"\x11\x00"
    pad = bytes([marker_byte]) * 64
    com = b"\xff\xfe" + struct.pack(">H", len(pad) + 2) + pad
    return b"\xff\xd8" + app0 + com + b"\xff\xc0" + struct.pack(">H", len(sof0) + 2) + sof0 + b"\xff\xd9"


def _local_kit_brain(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (home / "agent.json").write_text(
        json.dumps({"preset": "local", "url": "http://127.0.0.1:8000/v1", "model": "ops"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.setattr(privacy_calls, "HOME", home)
    monkeypatch.setattr(connect, "config", lambda: {"preset": "local", "url": "http://127.0.0.1:8000/v1", "model": "ops"})
    monkeypatch.setattr(connect, "session_header", lambda cfg=None: "")
    return home


def _make_ring_frames(count: int, t_start: float, dt: float = 0.25):
    """Build synthetic ring-buffer metadata entries + seq->frame payload map."""
    meta = []
    by_seq = {}
    for i in range(count):
        seq = 100 + i
        ts = round(t_start + i * dt, 3)
        raw = _make_jpeg(640, 360, marker_byte=(0x10 + (i % 200)))
        meta.append({"seq": seq, "capture_ts": ts, "bytes": len(raw)})
        by_seq[seq] = {
            "ok": True,
            "seq": seq,
            "capture_ts": ts,
            "bytes": len(raw),
            "jpeg_b64": base64.b64encode(raw).decode("ascii"),
        }
    return meta, by_seq


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch, tmp_path):
    _local_kit_brain(monkeypatch, tmp_path)
    for hook in (
        "SNAPSHOT_FETCHER",
        "ORACLE_FETCHER",
        "PRESENCE_FETCHER",
        "BRAIN_INFO_FETCHER",
        "OCR_RUNNER",
        "CAMERA_HEALTH_FETCHER",
        "BUFFER_FETCHER",
        "FRAMES_FETCHER",
        "CAMERA_POSTER",
        "SLEEP_FN",
        "CLOCK_FN",
    ):
        monkeypatch.setattr(camera_call, hook, None)
    for k in (
        "CRISSA_CAMERA_TOOL",
        "CRISSA_CAMERA_BURST",
        "CRISSA_CAMERA_GIMBAL",
        "CRISSA_CAMERA_BURST_MAX_FRAMES",
        "CRISSA_CAMERA_BURST_MAX_S",
        "CRISSA_NO_CAMERA",
        "CRISSA_PDF_OCR",
        "CRISSA_PRIVACY_MODE",
        "RAIL_CAMERA_PROFILE",
        "RAIL_CAMERA_STOPS",
        "HOUSE_MIC_AZ_RESIDUAL_DEG",
    ):
        monkeypatch.delenv(k, raising=False)
    camera_call.note_asker("bau", True)
    camera_call.note_brain(BRAIN_URL, QWEN4_MODEL)
    camera_call.clear_pending()
    office_clean.forget_cache()
    monkeypatch.setattr(
        camera_call,
        "BRAIN_INFO_FETCHER",
        lambda _u: {"model_path": f"/models/{QWEN4_MODEL}", "architectures": ["Qwen4MoeForConditionalGeneration"]},
    )
    monkeypatch.setattr(camera_call, "ORACLE_FETCHER", lambda: {"ok": True, "faces": 1, "user": True})
    monkeypatch.setattr(camera_call, "PRESENCE_FETCHER", lambda: {"headcount": 1, "visit_lamp_info": {"secure": False, "hold": False}})
    monkeypatch.setattr(camera_call, "OCR_RUNNER", lambda _b: "")
    yield
    camera_call.note_asker(None, False)
    camera_call.note_brain("", "")
    camera_call.clear_pending()
    office_clean.forget_cache()


def _assert_no_her_she(text: str) -> None:
    assert not re.search(r"\b(her|she)\b", text, flags=re.IGNORECASE), f"found forbidden pronoun in: {text!r}"


# --------------------------------------------------------------------------- 1. Switch 0 inertness & docs/manifest

def test_defaults_and_config_docs_present_and_safe():
    defaults = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    expected = {
        "CRISSA_CAMERA_BURST": "0",
        "CRISSA_CAMERA_GIMBAL": "0",
        "CRISSA_CAMERA_BURST_MAX_FRAMES": "6",
        "CRISSA_CAMERA_BURST_MAX_S": "5.0",
    }
    for key, val in expected.items():
        assert defaults["env"].get(key) == val, key
        assert defaults["why"].get(key), key
        assert key in docs["env"], key
        _assert_no_her_she(defaults["why"][key])
        _assert_no_her_she(json.dumps(docs["env"][key]))

    manifest = json.loads((ROOT / "modules" / "tools" / "look" / "tool.json").read_text(encoding="utf-8"))
    assert tool_loader.check_manifest(manifest, "look") == ""
    assert tool_gate.valid(manifest["permissions"]) == ""
    assert manifest["permissions"]["senses_room"] is True
    assert manifest["permissions"]["office"] == "paused_with_document"
    assert manifest["permissions"]["writes_local"] is False
    assert manifest["permissions"]["calls_out"] is False
    _assert_no_her_she(json.dumps(manifest))


def test_master_gate_blocks_burst_and_gimbal_when_camera_tool_off(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "0")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    assert camera_call.on() is False
    assert camera_call.burst_on() is False
    assert camera_call.gimbal_on() is False
    assert camera_call.tools() == []
    assert camera_call.handles("look") is False


def test_switches_off_schema_and_single_frame_path_identical_to_201(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    assert camera_call.burst_on() is False
    assert camera_call.gimbal_on() is False
    assert camera_call.tool_def() is camera_call.TOOL
    assert camera_call.tools() == [camera_call.TOOL]
    props = camera_call.tools()[0]["function"]["parameters"]["properties"]
    assert list(props.keys()) == ["read_text"]

    hit_buffer, hit_health, hit_post = [], [], []
    monkeypatch.setattr(camera_call, "BUFFER_FETCHER", lambda u: hit_buffer.append(u))
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda u: hit_health.append(u))
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: hit_post.append((u, b)))
    jpg = _make_jpeg(1280, 720)
    monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda u: (jpg, FRESH_HEADERS))

    # Even if a caller passes burst_s / lookback_s / aim while switches are 0, they are inert.
    res = camera_call.run_with_meta("look", {"burst_s": 3.0, "lookback_s": 2.0, "aim": "speaker", "read_text": False})
    assert hit_buffer == [] and hit_health == [] and hit_post == []
    assert res["shape"]["ok"] is True
    assert "n_frames" not in res["shape"]
    assert "gimbal_moved" not in res["shape"]
    assert set(camera_call.shape_log_fields({"camera_shape": res["shape"]}).keys()) == {
        "ok", "bytes", "width", "height", "age_s", "faces", "user_present", "ocr_chars", "image_sent", "brain_preset",
    }

    attached = camera_call.attach_frame([{"role": "user", "content": "hi"}])
    assert attached[-1]["content"][0]["text"] == camera_call.FRAME_USER_NOTE
    assert len(attached[-1]["content"]) == 2


def test_dynamic_schema_exposes_only_enabled_switch_params(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    props_b = camera_call.tool_def()["function"]["parameters"]["properties"]
    assert {"read_text", "burst_s", "lookback_s"} == set(props_b.keys())
    _assert_no_her_she(json.dumps(camera_call.tool_def()))

    monkeypatch.setenv("CRISSA_CAMERA_BURST", "0")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    props_g = camera_call.tool_def()["function"]["parameters"]["properties"]
    assert {"read_text", "aim", "confirm_drop_single_secure"} == set(props_g.keys())
    _assert_no_her_she(json.dumps(camera_call.tool_def()))


# --------------------------------------------------------------------------- 2. RAM ring-buffer frame bursts

def test_retroactive_lookback_burst_slices_ring_buffer_and_scrubs_all_frames(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    work_dir = tmp_path / "disk_watch"
    work_dir.mkdir()

    now = [1000.0]
    sleeps = []
    monkeypatch.setattr(camera_call, "CLOCK_FN", lambda: now[0])
    monkeypatch.setattr(camera_call, "SLEEP_FN", lambda s: sleeps.append(s))

    meta, by_seq = _make_ring_frames(20, t_start=995.0, dt=0.25)  # 995.0 .. 999.75
    seen_meta_urls, seen_frame_urls = [], []
    monkeypatch.setattr(camera_call, "BUFFER_FETCHER", lambda u: seen_meta_urls.append(u) or {"ok": True, "frames": meta})

    def fake_frames(url):
        seen_frame_urls.append(url)
        seqs_part = url.split("seqs=", 1)[1]
        seqs = [int(x) for x in seqs_part.split(",")]
        return {"ok": True, "frames": [by_seq[s] for s in seqs]}

    monkeypatch.setattr(camera_call, "FRAMES_FETCHER", fake_frames)

    res = camera_call.run_with_meta("look", {"lookback_s": 3.0, "read_text": False})
    assert sleeps == []  # retroactive slice needs zero waiting
    assert seen_meta_urls and seen_meta_urls[0].endswith("/v1/buffer?meta_only=1")
    assert seen_frame_urls and "/v1/frame?seqs=" in seen_frame_urls[0]
    assert "/v1/look_at" not in json.dumps(seen_meta_urls + seen_frame_urls)

    assert res["shape"]["ok"] is True
    assert res["shape"]["n_frames"] == 6  # default max_frames
    assert res["shape"]["lookback_s"] == 3.0
    assert res["shape"]["burst_s"] == 0.0
    assert res["shape"]["image_sent"] is True
    assert len(camera_call.pending_urls()) == 6
    assert camera_call.pending_url().startswith("data:image/jpeg;base64,")
    assert "data:image/" not in json.dumps(res)
    assert list(work_dir.iterdir()) == []  # zero disk writes

    # attach_frame emits ONE ephemeral user message with 6 image_url parts + timestamp notes, and clears pending
    msgs = camera_call.attach_frame([{"role": "user", "content": "what did I just show?"}])
    assert len(msgs) == 2
    assert camera_call.pending_url() == ""
    assert camera_call.pending_urls() == []
    content = msgs[-1]["content"]
    img_parts = [p for p in content if p.get("type") == "image_url"]
    txt_parts = [p["text"] for p in content if p.get("type") == "text"]
    assert len(img_parts) == 6
    assert any("seq=" in t and "t=+" in t for t in txt_parts)

    # sanitize_payload scrubs ALL 6 frames
    clean = camera_call.sanitize_payload({"messages": msgs})
    clean_dump = json.dumps(clean)
    assert "data:image/" not in clean_dump
    assert clean_dump.count("[camera_frame:") == 6


def test_forward_burst_caps_duration_and_frames_with_fake_clock(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST_MAX_FRAMES", "99")  # hard-capped to 8
    monkeypatch.setenv("CRISSA_CAMERA_BURST_MAX_S", "99.0")     # hard-capped to 8.0
    assert camera_call.burst_max_frames() == 8
    assert camera_call.burst_max_s() == 8.0

    now = [2000.0]
    sleeps = []

    def fake_sleep(s):
        sleeps.append(s)
        now[0] += s

    monkeypatch.setattr(camera_call, "CLOCK_FN", lambda: now[0])
    monkeypatch.setattr(camera_call, "SLEEP_FN", fake_sleep)

    meta, by_seq = _make_ring_frames(32, t_start=2000.0, dt=0.25)  # 2000.0 .. 2007.75
    monkeypatch.setattr(camera_call, "BUFFER_FETCHER", lambda _u: {"ok": True, "frames": meta})
    monkeypatch.setattr(
        camera_call,
        "FRAMES_FETCHER",
        lambda u: {"ok": True, "frames": [by_seq[int(x)] for x in u.split("seqs=", 1)[1].split(",")]},
    )

    res = camera_call.run_with_meta("look", {"burst_s": 20.0, "read_text": False})
    assert sleeps == [8.0]  # clamped to hard cap 8.0 s
    assert res["shape"]["ok"] is True
    assert res["shape"]["n_frames"] == 8  # clamped to hard cap 8
    assert res["shape"]["burst_s"] == 8.0
    assert len(camera_call.pending_urls()) == 8

    # clear_pending drops all N frames
    camera_call.clear_pending()
    assert camera_call.pending_urls() == []
    assert camera_call.pending_url() == ""


def test_burst_graceful_fallback_fewer_frames_and_oversize_rejected(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    now = [500.0]
    monkeypatch.setattr(camera_call, "CLOCK_FN", lambda: now[0])
    monkeypatch.setattr(camera_call, "SLEEP_FN", lambda s: None)

    meta, by_seq = _make_ring_frames(2, t_start=499.0, dt=0.5)
    monkeypatch.setattr(camera_call, "BUFFER_FETCHER", lambda _u: {"ok": True, "frames": meta})
    monkeypatch.setattr(
        camera_call,
        "FRAMES_FETCHER",
        lambda u: {"ok": True, "frames": [by_seq[int(x)] for x in u.split("seqs=", 1)[1].split(",")]},
    )

    # Text-only brain gets facts only, zero image_url
    monkeypatch.setattr(
        camera_call,
        "BRAIN_INFO_FETCHER",
        lambda _u: {"model_path": f"/models/{TEXT_MODEL}", "architectures": ["NemotronHForCausalLM"]},
    )
    res = camera_call.run_with_meta("look", {"lookback_s": 2.0, "read_text": False}, brain_model=TEXT_MODEL)
    assert res["shape"]["ok"] is True and res["shape"]["n_frames"] == 2
    assert res["shape"]["image_sent"] is False
    assert camera_call.pending_urls() == []

    # Oversize frame rejected without crashing or storing
    monkeypatch.setattr(camera_call, "MAX_FRAME_BYTES", 32)
    res_big = camera_call.run_with_meta("look", {"lookback_s": 2.0, "read_text": False})
    assert res_big["shape"]["ok"] is False and res_big["shape"]["why"] == "frame_too_large"
    assert camera_call.pending_urls() == []


# --------------------------------------------------------------------------- 3. Motor gimbal lease & bounds

@pytest.mark.parametrize("ptz", ["digital", "none", ""])
def test_gimbal_refused_unless_camera_ptz_is_motor(monkeypatch, ptz):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    posts = []
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda _u: {"ok": True, "camera_ptz": ptz})
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: posts.append((u, b)) or (200, {"ok": True}))

    res = camera_call.run_with_meta("look", {"aim": "speaker", "read_text": False})
    assert res["shape"]["ok"] is False
    assert res["shape"]["why"] == "no_motor_gimbal"
    assert res["shape"]["gimbal_moved"] is False
    assert posts == []


@pytest.mark.parametrize("owner", ["setup-door", "user_joystick", "register"])
def test_gimbal_never_steals_protected_leases(monkeypatch, owner):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    posts = []
    monkeypatch.setattr(
        camera_call,
        "CAMERA_HEALTH_FETCHER",
        lambda _u: {"ok": True, "camera_ptz": "motor", "lease": {"owner": owner, "remaining_sec": 8.0}},
    )
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: posts.append((u, b)) or (200, {"ok": True}))

    res = camera_call.run_with_meta("look", {"aim": "desk", "read_text": False})
    assert res["shape"]["ok"] is False
    assert res["shape"]["why"] == "protected_lease"
    assert owner in res["result"]
    assert posts == []


def test_gimbal_handles_409_lease_busy_with_take_false(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    posts = []
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None})

    def fake_post(url, body, timeout):
        posts.append((url, dict(body)))
        return 409, {"ok": False, "error": "camera_leased", "owner": "door_watch"}

    monkeypatch.setattr(camera_call, "CAMERA_POSTER", fake_post)
    res = camera_call.run_with_meta("look", {"aim": "left", "read_text": False})
    assert res["shape"]["ok"] is False
    assert res["shape"]["why"] == "lease_busy"
    assert len(posts) == 1
    assert posts[0][0].endswith("/v1/lease")
    assert posts[0][1]["take"] is False


def test_gimbal_bounds_clamped_and_speaker_beam_mapping(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    stops_file = tmp_path / "camera-stops.json"
    stops_file.write_text(json.dumps({
        "stops": [
            {"id": "extreme", "station": 9, "pan": 999999, "tilt": -999999},
            {"id": "desk", "station": 6, "pan": 10800, "tilt": 3600},
        ],
    }), encoding="utf-8")
    monkeypatch.setenv("RAIL_CAMERA_STOPS", str(stops_file))

    # Extreme stop clamps to +/-(pan_limit - step) = 518400 and tilt_min = -324000
    st_ext = camera_call._resolve_station("9", {}, {"door_home_pan": 0})
    assert st_ext == {"station": "9", "pan": 518400, "tilt": -324000, "use_ff": True}

    # beam_hour wins over az_deg
    st_bh = camera_call._resolve_station("speaker", {"sound": {"beam_hour": 6, "az_deg": 270.0}}, {"door_home_pan": 0})
    assert st_bh == {"station": "6", "pan": 10800, "tilt": 3600, "use_ff": True}

    # az_deg used when beam_hour absent (270 deg -> hour 9)
    st_az = camera_call._resolve_station("speaker", {"sound": {"az_deg": 270.0}}, {"door_home_pan": 0})
    assert st_az["station"] == "9" and st_az["use_ff"] is True

    # Unknown sound defaults to desk station 6
    st_def = camera_call._resolve_station("speaker", {}, {"door_home_pan": 0})
    assert st_def == {"station": "6", "pan": 10800, "tilt": 3600, "use_ff": True}

    # Unknown station returns None
    assert camera_call._resolve_station("ceiling_mars", {}, {"door_home_pan": 0}) is None


def test_gimbal_exact_finally_order_happy_and_exception(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    monkeypatch.setattr(camera_call, "SLEEP_FN", lambda _s: None)
    monkeypatch.setattr(camera_call, "CLOCK_FN", lambda: 100.0)
    monkeypatch.setattr(
        camera_call,
        "CAMERA_HEALTH_FETCHER",
        lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None, "door_home_pan": 0},
    )
    monkeypatch.setattr(
        camera_call,
        "PRESENCE_FETCHER",
        lambda: {"headcount": 1, "sound": {"beam_hour": 6}, "visit_lamp_info": {"secure": False, "hold": False}},
    )
    jpg = _make_jpeg(640, 360)
    monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda _u: (jpg, FRESH_HEADERS))

    def run_case(should_raise: bool):
        calls = []

        def fake_post(url, body, timeout):
            path = "/" + url.split("://", 1)[1].split("/", 1)[1]
            calls.append((path, dict(body)))
            if path == "/v1/lease":
                return 200, {"ok": True, "lease_id": "L-test-1"}
            return 200, {"ok": True}

        monkeypatch.setattr(camera_call, "CAMERA_POSTER", fake_post)
        if should_raise:
            monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda _u: (_ for _ in ()).throw(RuntimeError("boom")))
        else:
            monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda _u: (jpg, FRESH_HEADERS))

        res = camera_call.run_with_meta("look", {"aim": "speaker", "read_text": False})
        return res, calls

    # Happy path: lease -> aim -> facefinder(True) -> capture -> facefinder(False) -> return_door -> lease/release
    res_ok, calls_ok = run_case(should_raise=False)
    assert res_ok["shape"]["ok"] is True
    assert res_ok["shape"]["gimbal_moved"] is True
    assert res_ok["shape"]["returned_door"] is True
    assert res_ok["shape"]["station"] == "6"
    assert [p for p, _ in calls_ok] == [
        "/v1/lease",
        "/v1/aim",
        "/v1/facefinder",
        "/v1/facefinder",
        "/v1/return_door",
        "/v1/lease/release",
    ]
    assert calls_ok[0][1]["take"] is False
    assert calls_ok[2][1] == {"on": True, "lease_id": "L-test-1"}
    assert calls_ok[3][1] == {"on": False, "lease_id": "L-test-1"}
    assert calls_ok[4][1] == {"force": True, "force_door": True, "lease_id": "L-test-1"}
    assert calls_ok[5][1] == {"lease_id": "L-test-1"}
    assert all("/v1/visit_lamp" not in p and "/v1/security" not in p and "/v1/look_at" not in p for p, _ in calls_ok)

    # Exception path: exact finally order still executes!
    res_err, calls_err = run_case(should_raise=True)
    assert res_err["shape"]["ok"] is False
    assert res_err["shape"]["why"] == "RuntimeError"
    assert res_err["shape"]["gimbal_moved"] is True
    assert res_err["shape"]["returned_door"] is True
    assert [p for p, _ in calls_err[-3:]] == ["/v1/facefinder", "/v1/return_door", "/v1/lease/release"]
    assert calls_err[-3][1]["on"] is False
    assert calls_err[-2][1]["lease_id"] == "L-test-1"
    assert calls_err[-1][1]["lease_id"] == "L-test-1"


# --------------------------------------------------------------------------- 4. Single Secure vs Double Secure law

def test_single_secure_warns_until_confirmed_and_double_secure_proceeds_undisturbed(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    monkeypatch.setattr(camera_call, "SLEEP_FN", lambda _s: None)
    monkeypatch.setattr(
        camera_call,
        "CAMERA_HEALTH_FETCHER",
        lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None, "door_home_pan": 0},
    )
    jpg = _make_jpeg(640, 360)
    monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda _u: (jpg, FRESH_HEADERS))

    posts = []

    def fake_post(url, body, timeout):
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        posts.append((path, dict(body)))
        if path == "/v1/lease":
            return 200, {"ok": True, "lease_id": "L-sec"}
        return 200, {"ok": True}

    monkeypatch.setattr(camera_call, "CAMERA_POSTER", fake_post)

    # 1. Single Secure (visit_lamp_info.secure=True, hold=False) -> warn & DO NOT take lease
    monkeypatch.setattr(
        camera_call,
        "PRESENCE_FETCHER",
        lambda: {"headcount": 1, "user": {"secure": True}, "visit_lamp_info": {"secure": True, "hold": False}},
    )
    r_warn = camera_call.run_with_meta("look", {"aim": "desk", "read_text": False})
    assert r_warn["shape"]["ok"] is False
    assert r_warn["shape"]["why"] == "single_secure_confirm_needed"
    assert r_warn["shape"]["secure_warned"] is True
    assert r_warn["shape"]["gimbal_moved"] is False
    assert "Double Secure" in r_warn["result"]
    assert "double-click" in r_warn["result"].lower()
    assert "menu" in r_warn["result"].lower()
    _assert_no_her_she(r_warn["result"])
    assert posts == []

    # 2. Single Secure WITH confirm_drop_single_secure=True -> proceeds
    r_conf = camera_call.run_with_meta("look", {"aim": "desk", "confirm_drop_single_secure": True, "read_text": False})
    assert r_conf["shape"]["ok"] is True
    assert r_conf["shape"]["secure_warned"] is False
    assert r_conf["shape"]["gimbal_moved"] is True
    assert all("/v1/visit_lamp" not in p and "/v1/security" not in p for p, _ in posts)
    posts.clear()

    # 3. Double Secure (visit_lamp_info.secure=True, hold=True) -> proceeds WITHOUT warning & NEVER touches visit_lamp/security
    monkeypatch.setattr(
        camera_call,
        "PRESENCE_FETCHER",
        lambda: {"headcount": 1, "user": {"secure": True}, "visit_lamp_info": {"secure": True, "hold": True}},
    )
    r_double = camera_call.run_with_meta("look", {"aim": "desk", "read_text": False})
    assert r_double["shape"]["ok"] is True
    assert r_double["shape"]["secure_warned"] is False
    assert r_double["shape"]["gimbal_moved"] is True
    assert r_double["shape"]["returned_door"] is True
    assert posts
    assert all("/v1/visit_lamp" not in p and "/v1/security" not in p for p, _ in posts)

    # 4. Hard allowlist boundary directly refuses forbidden endpoints
    for forbidden in ("/v1/visit_lamp", "/v1/security", "/v1/look_at", "/v1/auth"):
        with pytest.raises(ValueError, match="disallowed camera POST path"):
            camera_call._camera_post("http://127.0.0.1:8192", forbidden, {"op": "hold"})


# --------------------------------------------------------------------------- 5. Office pause & shape-only logs

def test_office_pause_blocks_burst_and_gimbal_before_any_call(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setattr(tool_gate_call, "state", lambda: ("office", True, True))

    called = []
    monkeypatch.setattr(camera_call, "BUFFER_FETCHER", lambda u: called.append(("buffer", u)))
    monkeypatch.setattr(camera_call, "FRAMES_FETCHER", lambda u: called.append(("frames", u)))
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda u: called.append(("health", u)))
    monkeypatch.setattr(camera_call, "PRESENCE_FETCHER", lambda: called.append(("presence", "")))
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: called.append(("post", u)))
    monkeypatch.setattr(camera_call, "SLEEP_FN", lambda s: called.append(("sleep", s)))

    r_burst = camera_call.run_with_meta("look", {"burst_s": 3.0, "read_text": False})
    r_gimbal = camera_call.run_with_meta("look", {"aim": "speaker", "read_text": False})
    assert r_burst["shape"]["why"] == "office_paused"
    assert r_gimbal["shape"]["why"] == "office_paused"
    assert called == []


def test_shape_log_fields_v2_shape_only():
    row = {
        "name": "look",
        "result": "SECRET OCR TEXT & password123",
        "camera_shape": {
            "ok": True,
            "bytes": 12345,
            "width": 640,
            "height": 360,
            "age_s": 0.12,
            "faces": 1,
            "user_present": True,
            "ocr_chars": 20,
            "image_sent": True,
            "brain_preset": "qwen4",
            "n_frames": 6,
            "burst_s": 3.0,
            "lookback_s": 0.0,
            "gimbal_moved": True,
            "returned_door": True,
            "station": "6",
            "secure_warned": False,
        },
    }
    sh = camera_call.shape_log_fields(row)
    dumped = json.dumps(sh)
    assert "SECRET" not in dumped
    assert "password123" not in dumped
    assert "data:image/" not in dumped
    assert sh["n_frames"] == 6
    assert sh["burst_s"] == 3.0
    assert sh["lookback_s"] == 0.0
    assert sh["gimbal_moved"] is True
    assert sh["returned_door"] is True
    assert sh["station"] == "6"
    assert sh["secure_warned"] is False


# --------------------------------------------------------------------------- 6. Mend 1 audit fixes

@pytest.mark.parametrize(
    "pres_val,want_why",
    [
        (None, "presence_unavailable"),
        ({}, "visit_lamp_info_invalid"),
        ({"visit_lamp_info": "bad"}, "visit_lamp_info_invalid"),
        ({"visit_lamp_info": {"secure": True, "hold": "false"}}, "visit_lamp_info_invalid"),
        ({"visit_lamp_info": {"secure": "false", "hold": False}}, "visit_lamp_info_invalid"),
        ({"visit_lamp_info": {"secure": 1, "hold": 0}}, "visit_lamp_info_invalid"),
    ],
)
def test_mend1_fail_closed_presence_and_visit_lamp_info(monkeypatch, pres_val, want_why):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    posts = []
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None, "door_home_pan": 0})
    monkeypatch.setattr(camera_call, "PRESENCE_FETCHER", lambda: pres_val)
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: posts.append((u, b)) or (200, {"ok": True}))

    res = camera_call.run_with_meta("look", {"aim": "desk", "read_text": False})
    assert res["shape"]["ok"] is False
    assert res["shape"]["why"] == want_why
    assert posts == []


def test_mend1_strict_bool_confirm_drop_single_secure(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    posts = []
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None, "door_home_pan": 0})
    monkeypatch.setattr(camera_call, "PRESENCE_FETCHER", lambda: {"visit_lamp_info": {"secure": True, "hold": False}})
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: posts.append((u, b)) or (200, {"ok": True}))

    for bad_confirm in ("true", "1", "yes", 1):
        res = camera_call.run_with_meta("look", {"aim": "desk", "confirm_drop_single_secure": bad_confirm, "read_text": False})
        assert res["shape"]["why"] == "single_secure_confirm_needed"
        assert res["shape"]["secure_warned"] is True
    assert posts == []


@pytest.mark.parametrize("aim_val", ["door", "home", "10", "12"])
def test_mend1_door_when_at_door_skips_warning_and_lease(monkeypatch, aim_val):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    posts = []
    monkeypatch.setattr(
        camera_call,
        "CAMERA_HEALTH_FETCHER",
        lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None, "door_home_pan": 252000, "at_door": True},
    )
    monkeypatch.setattr(camera_call, "PRESENCE_FETCHER", lambda: {"headcount": 1, "visit_lamp_info": {"secure": True, "hold": False}})
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: posts.append((u, b)) or (200, {"ok": True}))
    monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda _u: (_make_jpeg(640, 360), FRESH_HEADERS))

    res = camera_call.run_with_meta("look", {"aim": aim_val, "read_text": False})
    assert res["shape"]["ok"] is True
    assert res["shape"]["station"] == "door"
    assert res["shape"]["gimbal_moved"] is False
    assert res["shape"]["secure_warned"] is False
    assert posts == []


def test_mend1_invalid_station_returns_unknown_station_under_single_secure(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    posts = []
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None, "door_home_pan": 0})
    monkeypatch.setattr(camera_call, "PRESENCE_FETCHER", lambda: {"visit_lamp_info": {"secure": True, "hold": False}})
    monkeypatch.setattr(camera_call, "CAMERA_POSTER", lambda u, b, t: posts.append((u, b)) or (200, {"ok": True}))

    res = camera_call.run_with_meta("look", {"aim": "ceiling_mars", "read_text": False})
    assert res["shape"]["ok"] is False
    assert res["shape"]["why"] == "unknown_station"
    assert res["shape"]["secure_warned"] is False
    assert posts == []


def test_mend1_return_door_skipped_sets_returned_door_false(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    monkeypatch.setattr(camera_call, "SLEEP_FN", lambda _s: None)
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda _u: {"ok": True, "camera_ptz": "motor", "lease": None, "door_home_pan": 0})
    monkeypatch.setattr(camera_call, "PRESENCE_FETCHER", lambda: {"headcount": 1, "visit_lamp_info": {"secure": False, "hold": False}})
    monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda _u: (_make_jpeg(640, 360), FRESH_HEADERS))

    def fake_post(url, body, timeout):
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        if path == "/v1/lease":
            return 200, {"ok": True, "lease_id": "L-skip"}
        if path == "/v1/return_door":
            return 200, {"ok": True, "skipped": True, "reason": "lease_active"}
        return 200, {"ok": True}

    monkeypatch.setattr(camera_call, "CAMERA_POSTER", fake_post)
    res = camera_call.run_with_meta("look", {"aim": "desk", "read_text": False})
    assert res["shape"]["ok"] is True
    assert res["shape"]["gimbal_moved"] is True
    assert res["shape"]["returned_door"] is False
    assert "unconfirmed" in res["result"]


def test_mend1_burst_rejects_stale_frames(monkeypatch):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    monkeypatch.setattr(camera_call, "CLOCK_FN", lambda: 1000.0)
    monkeypatch.setattr(camera_call, "SLEEP_FN", lambda _s: None)
    meta, by_seq = _make_ring_frames(4, t_start=994.0, dt=0.25)  # newest is 994.75 (5.25s old > 2.0s)
    monkeypatch.setattr(camera_call, "BUFFER_FETCHER", lambda _u: {"ok": True, "frames": meta})
    monkeypatch.setattr(
        camera_call,
        "FRAMES_FETCHER",
        lambda u: {"ok": True, "frames": [by_seq[int(x)] for x in u.split("seqs=", 1)[1].split(",")]},
    )

    res = camera_call.run_with_meta("look", {"lookback_s": 5.0, "read_text": False})
    assert res["shape"]["ok"] is False
    assert res["shape"]["why"] == "stale_frame"
    assert res["shape"]["age_s"] > camera_call.STALE_MAX_S
    assert camera_call.pending_urls() == []


@pytest.mark.parametrize("bad_val", [-1, -0.5, float("nan"), float("inf"), float("-inf"), True, False, 0])
def test_mend1_malformed_burst_and_lookback_ignored(monkeypatch, bad_val):
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_BURST", "1")
    hit_buffer = []
    monkeypatch.setattr(camera_call, "BUFFER_FETCHER", lambda u: hit_buffer.append(u))
    monkeypatch.setattr(camera_call, "SNAPSHOT_FETCHER", lambda _u: (_make_jpeg(640, 360), FRESH_HEADERS))

    res = camera_call.run_with_meta("look", {"burst_s": bad_val, "lookback_s": bad_val, "read_text": False})
    assert hit_buffer == []
    assert res["shape"]["ok"] is True
    assert "n_frames" not in res["shape"]


def test_mend1_live_door_home_pan_profile_guard_dedup_and_case_insensitive_owner(monkeypatch, tmp_path):
    # Live health.door_home_pan beats stale stops[].door
    stops_file = tmp_path / "camera-stops.json"
    stops_file.write_text(json.dumps({"stops": [{"id": "door", "station": 10, "pan": 18000, "tilt": 0}]}), encoding="utf-8")
    monkeypatch.setenv("RAIL_CAMERA_STOPS", str(stops_file))
    st = camera_call._resolve_station("door", {}, {"door_home_pan": 252000, "door_home_tilt": 3600})
    assert st == {"station": "door", "pan": 252000, "tilt": 3600, "use_ff": False}

    # pan_limit <= units_per_deg falls back cleanly
    bad_prof = tmp_path / "camera-profile.json"
    bad_prof.write_text(json.dumps({"units_per_deg": 3600, "pan_limit": 1000, "tilt_min": -324000, "tilt_max": 360000}), encoding="utf-8")
    monkeypatch.setenv("RAIL_CAMERA_PROFILE", str(bad_prof))
    prof = camera_call._load_camera_profile()
    assert prof["pan_limit"] > prof["units_per_deg"]

    # _select_evenly_spaced deduplicates by seq
    items = [{"seq": 10, "capture_ts": 1.0}, {"seq": 10, "capture_ts": 1.1}, {"seq": 11, "capture_ts": 1.2}, {"seq": 12, "capture_ts": 1.3}]
    picked = camera_call._select_evenly_spaced(items, 3)
    seqs = [p["seq"] for p in picked]
    assert len(seqs) == len(set(seqs))

    # Protected lease owner comparison is case-insensitive
    monkeypatch.setenv("CRISSA_CAMERA_TOOL", "1")
    monkeypatch.setenv("CRISSA_CAMERA_GIMBAL", "1")
    monkeypatch.setattr(camera_call, "CAMERA_HEALTH_FETCHER", lambda _u: {"ok": True, "camera_ptz": "motor", "lease": {"owner": "Setup-Door"}})
    res = camera_call.run_with_meta("look", {"aim": "desk", "read_text": False})
    assert res["shape"]["why"] == "protected_lease"
