"""Build 32 Slice 13: Flush right-edge Blackboard, real-time speech-synced pointer,
and single-call presenter coaching.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crissa_blackboard as BB  # noqa: E402
import crissa_window as WIN  # noqa: E402
from crissa_bridge import blackboard_call as BBC  # noqa: E402


def _arch_board(pointer=None) -> dict:
    return {
        "schema": "crissa-blackboard/v1",
        "mode": "blackboard",
        "title": "Architecture",
        "rev": 7,
        "zones": [
            {"id": "z-io", "label": "Pipeline", "x": 20, "y": 40, "w": 1160, "h": 620, "color": "ember"},
        ],
        "objects": [
            {"id": "n-you", "kind": "node", "title": "You speak", "x": 40, "y": 100, "w": 210, "h": 72, "color": "chalk"},
            {"id": "n-ear", "kind": "node", "title": "The Ear (8190)", "x": 300, "y": 100, "w": 210, "h": 72, "color": "mint"},
            {"id": "n-stt", "kind": "node", "title": "Speech to Text", "x": 560, "y": 100, "w": 210, "h": 72, "color": "sky"},
            {"id": "n-br", "kind": "node", "title": "The Bridge", "x": 820, "y": 100, "w": 210, "h": 72, "color": "ember"},
            {"id": "n-ag", "kind": "node", "title": "Your Agent", "x": 40, "y": 300, "w": 210, "h": 72, "color": "mint"},
            {"id": "n-vo", "kind": "node", "title": "The Voice", "x": 300, "y": 300, "w": 210, "h": 72, "color": "sky"},
            {"id": "n-fc", "kind": "node", "title": "The Face", "x": 560, "y": 300, "w": 210, "h": 72, "color": "coral"},
            {"id": "n-ln", "kind": "node", "title": "The Launcher", "x": 820, "y": 300, "w": 210, "h": 72, "color": "ember"},
        ],
        "arrows": [],
        "marks": [],
        "pointer": pointer,
    }


@pytest.mark.parametrize("screen,exp_w,exp_h,exp_x", [
    ((3440, 1440), 1720, 1267, 1720),
    ((1920, 1080), 1320, 950, 600),
    ((1280, 720), 922, 634, 358),
])
def test_board_rect_flush_right_edge(screen, exp_w, exp_h, exp_x):
    sw, sh = screen
    br = WIN.board_rect(screen)
    assert br["w"] == exp_w
    assert br["h"] == exp_h
    assert br["x"] == exp_x
    assert br["x"] + br["w"] == sw
    assert br["x"] >= 0 and br["y"] >= 0


def test_speech_pointer_replays_all_eight_architecture_boxes_in_order():
    board = _arch_board()
    narration = (
        "Here is how a full turn flows. First, you speak a question into the microphone. "
        "That audio goes straight into The Ear on port 8190. "
        "Next, Speech to Text turns your words into a clean transcript. "
        "Then as you can see here, The Bridge handles routing and tools. "
        "Your Agent thinks through the answer and prepares a reply. "
        "The Voice renders spoken audio with natural pacing. "
        "The Face drives live mouth motion and expressions. "
        "Finally, The Launcher keeps every local process supervised and healthy."
    )
    t0 = 1000.0
    t1 = 1060.0
    gate = {"speaking": True, "last_reply": narration, "air_at": t0, "air_until": t1, "updated_ts": t0}

    expected_order = ["n-you", "n-ear", "n-stt", "n-br", "n-ag", "n-vo", "n-fc", "n-ln"]
    seen_targets: list[str] = []
    seen_seqs: list[str] = []
    for step in range(0, 121):
        now = t0 + (t1 - t0) * (step / 120.0)
        sp = BB.speech_pointer(board, now=now, gate=gate, env={"CRISSA_BLACKBOARD_FOLLOW_SPEECH": "1"})
        if sp is None:
            continue
        assert sp["source"] == "speech"
        assert str(sp["seq"]).startswith("sp-")
        assert sp["box"] is not None
        if not seen_targets or seen_targets[-1] != sp["target"]:
            seen_targets.append(sp["target"])
            seen_seqs.append(sp["seq"])

    assert seen_targets == expected_order
    assert len(set(seen_seqs)) == 8


def test_speech_pointer_gesture_cues_circle_vs_wiggle():
    board = _arch_board()
    t0 = 2000.0
    g_circle = {
        "speaking": True,
        "last_reply": "And as you can see here, The Bridge handles tool routing.",
        "air_at": t0,
        "air_until": t0 + 5.0,
        "updated_ts": t0,
    }
    sp_circle = BB.speech_pointer(board, now=t0 + 2.5, gate=g_circle, env={})
    assert sp_circle is not None and sp_circle["target"] == "n-br"
    assert sp_circle["gesture"] == "circle"

    g_wiggle = {
        "speaking": True,
        "last_reply": "Then Speech to Text transcribes it quickly into plain text.",
        "air_at": t0,
        "air_until": t0 + 5.0,
        "updated_ts": t0,
    }
    sp_wiggle = BB.speech_pointer(board, now=t0 + 1.5, gate=g_wiggle, env={})
    assert sp_wiggle is not None and sp_wiggle["target"] == "n-stt"
    assert sp_wiggle["gesture"] == "wiggle"


def test_speech_pointer_stopword_guard_ignores_bare_you():
    board = _arch_board()
    # Add an item whose bare label is a stopword just to double-check alias filtering
    board["objects"].append({"id": "n-stop", "kind": "node", "title": "Box", "x": 100, "y": 500, "w": 100, "h": 50})
    t0 = 3000.0
    gate = {
        "speaking": True,
        "last_reply": "Thank you for asking about that box today, happy to help you out.",
        "air_at": t0,
        "air_until": t0 + 6.0,
        "updated_ts": t0,
    }
    for dt in (0.0, 1.0, 2.0, 4.0, 5.5):
        assert BB.speech_pointer(board, now=t0 + dt, gate=gate, env={}) is None


def test_speech_pointer_waits_for_far_first_mention():
    board = _arch_board()
    t0 = 4000.0
    intro = "Let me give you a quick high-level overview of everything running quietly in the background before we dive into any single part. "
    text = intro + "The Launcher supervises every desk service."
    gate = {"speaking": True, "last_reply": text, "air_at": t0, "air_until": t0 + 12.0, "updated_ts": t0}
    assert BB.speech_pointer(board, now=t0, gate=gate, env={}) is None
    sp_later = BB.speech_pointer(board, now=t0 + 10.0, gate=gate, env={})
    assert sp_later is not None and sp_later["target"] == "n-ln"


def test_speech_pointer_respects_explicit_pointer_priority():
    t0 = 5000.0
    gate = {
        "speaking": True,
        "last_reply": "Let us walk through The Bridge and then The Face.",
        "air_at": t0,
        "air_until": t0 + 8.0,
        "updated_ts": t0,
    }
    # Explicit point fired AFTER air_at keeps explicit
    board_newer = _arch_board(pointer={"seq": 5, "target": "n-ear", "ts": t0 + 0.5, "gesture": "circle"})
    assert BB.speech_pointer(board_newer, now=t0 + 2.0, gate=gate, env={}) is None

    # Explicit point within 4s BEFORE air_at on the SAME target suppresses duplicate trigger
    board_same = _arch_board(pointer={"seq": 4, "target": "n-br", "ts": t0 - 1.5, "gesture": "circle"})
    assert BB.speech_pointer(board_same, now=t0 + 1.5, gate=gate, env={}) is None

    # Later mention in the same narration moves past the earlier same-target suppression
    sp_next = BB.speech_pointer(board_same, now=t0 + 7.0, gate=gate, env={})
    assert sp_next is not None and sp_next["target"] == "n-fc"

    # Older explicit point (> 4s before air_at) yields to speech pointer
    board_old = _arch_board(pointer={"seq": 2, "target": "n-br", "ts": t0 - 8.0, "gesture": "wiggle"})
    sp_old = BB.speech_pointer(board_old, now=t0 + 1.5, gate=gate, env={})
    assert sp_old is not None and sp_old["target"] == "n-br"


def test_speech_pointer_inactive_stale_past_end_and_kill_switch():
    board = _arch_board()
    t0 = 6000.0
    base_gate = {
        "speaking": True,
        "last_reply": "Next, The Bridge handles routing.",
        "air_at": t0,
        "air_until": t0 + 4.0,
        "updated_ts": t0,
    }
    assert BB.speech_pointer(board, now=t0 + 1.5, gate=base_gate, env={"CRISSA_BLACKBOARD_FOLLOW_SPEECH": "1"}) is not None
    assert BB.speech_pointer(board, now=t0 + 1.5, gate=dict(base_gate, speaking=False), env={}) is None
    assert BB.speech_pointer(board, now=t0 + 200.0, gate=dict(base_gate, air_until=t0 + 300.0), env={}) is None
    assert BB.speech_pointer(board, now=t0 + 6.0, gate=base_gate, env={}) is None
    for off in ("0", "off", "false", "no"):
        assert BB.follow_speech_on({"CRISSA_BLACKBOARD_FOLLOW_SPEECH": off}) is False
        assert BB.speech_pointer(board, now=t0 + 1.5, gate=base_gate, env={"CRISSA_BLACKBOARD_FOLLOW_SPEECH": off}) is None


def test_with_speech_pointer_never_writes_blackboard_json(tmp_path):
    st, _ = BB.apply_op({
        "action": "set",
        "title": "Arch",
        "objects": [{"id": "n-br", "kind": "node", "title": "The Bridge", "x": 100, "y": 100}],
    }, home=tmp_path)
    bb_path = BB.state_path(tmp_path)
    before_bytes = bb_path.read_bytes()
    before_mtime = bb_path.stat().st_mtime_ns

    t0 = 7000.0
    gate_path = tmp_path / "house-tts-gate.json"
    gate_path.write_text(json.dumps({
        "speaking": True,
        "last_reply": "Look closely at The Bridge right here.",
        "air_at": t0,
        "air_until": t0 + 5.0,
        "updated_ts": t0,
    }), encoding="utf-8")

    loaded = BB.load(tmp_path)
    enriched = BB.with_speech_pointer(loaded, now=t0 + 2.0, home=tmp_path, env={})
    assert loaded["pointer"] is None
    assert enriched["pointer"] is not None
    assert enriched["pointer"]["target"] == "n-br"
    assert enriched["pointer"]["source"] == "speech"
    assert enriched["pointer"]["gesture"] == "circle"
    assert bb_path.read_bytes() == before_bytes
    assert bb_path.stat().st_mtime_ns == before_mtime


def test_blackboard_html_string_seq_pointer_poll_and_syntax():
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    assert 'let lastPtrSeq = "";' in html
    assert 'lastPtrSeq = "";' in html
    assert "String(newPtrSeq) !== String(curPtrSeq)" in html
    assert "String(lastPtrSeq)" in html
    assert "state.pointer = incoming.pointer || null;" in html
    assert "setInterval(poll, 350);" in html
    render_all_m = re.search(r"function renderAll\(\)\s*\{(.*?)\n\}", html, re.S)
    assert render_all_m and "drag.item" not in render_all_m.group(1)

    if shutil.which("node"):
        m = re.search(r"<script>(.*)</script>", html, re.S)
        assert m, "missing <script> block"
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(m.group(1))
            js_path = Path(f.name)
        try:
            proc = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr or proc.stdout
        finally:
            js_path.unlink(missing_ok=True)


def test_blackboard_call_single_call_presenter_coaching():
    desc = BBC.TOOL["function"]["description"]
    bb_only = BBC.prompt_line({"CRISSA_BLACKBOARD": "1"})
    both = BBC.prompt_line({"CRISSA_BLACKBOARD": "1", "CRISSA_HTML_ARTIFACT": "1"})
    for txt in (desc, bb_only, both):
        low = txt.lower()
        assert "tracks your speech automatically" in low
        assert "at most once" in low
        assert "action='point'" in txt
        assert not re.search(r"\b(?:she|her|hers|herself)\b", txt, re.I)


def test_reconcile_incoming_pointer_via_node():
    if not shutil.which("node"):
        pytest.skip("node not available")
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    m = re.search(r"(function reconcileIncomingPointer\(prevState,\s*nextBoard\)\s*\{.*?\n\})", html, re.S)
    assert m, "missing reconcileIncomingPointer helper"
    assert "reconcileIncomingPointer(state, j.board)" in html

    js_test = m.group(1) + r"""
const assert = require("assert");
const baseObj = { id: "n-br", kind: "node", title: "The Bridge", x: 100, y: 100, w: 200, h: 70 };
const sp1 = { seq: "sp-1000-0-n-br", target: "n-br", ts: 100.0, source: "speech", gesture: "wiggle" };
const sp2 = { seq: "sp-1000-1-n-fc", target: "n-fc", ts: 104.0, source: "speech", gesture: "circle" };
const expOld = { seq: 3, target: "n-ear", ts: 98.0, gesture: "circle" };
const expEq = { seq: 4, target: "n-ear", ts: 100.0, gesture: "circle" };
const expNew = { seq: 5, target: "n-ear", ts: 101.0, gesture: "circle" };
const prev = { mode: "blackboard", active_slide: 0, rev: 7, objects: [baseObj], zones: [], marks: [], pointer: sp1 };

// 1. speaking True -> False with nextBoard.pointer = null retains parked speech pointer
const r1 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 7, objects: [baseObj], zones: [], marks: [], pointer: null });
assert.deepStrictEqual(r1.pointer, sp1);

// 2. rev changed (e.g. drag right after speech ended) still retains parked speech pointer
const r1b = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 8, objects: [{ ...baseObj, x: 250 }], zones: [], marks: [], pointer: null });
assert.deepStrictEqual(r1b.pointer, sp1);

// 3. older or equal-ts explicit pointer does NOT jump backward
const r2 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 7, objects: [baseObj], zones: [], marks: [], pointer: expOld });
assert.deepStrictEqual(r2.pointer, sp1);
const r2b = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 7, objects: [baseObj], zones: [], marks: [], pointer: expEq });
assert.deepStrictEqual(r2b.pointer, sp1);

// 4. genuinely newer explicit pointer replaces parked speech pointer
const r3 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 8, objects: [baseObj], zones: [], marks: [], pointer: expNew });
assert.deepStrictEqual(r3.pointer, expNew);

// 5. new speech pointer replaces parked speech pointer
const r4 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 7, objects: [baseObj], zones: [], marks: [], pointer: sp2 });
assert.deepStrictEqual(r4.pointer, sp2);

// 6. same speech seq keeps parked speech pointer
const r5 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 7, objects: [baseObj], zones: [], marks: [], pointer: { ...sp1, ts: 102.0 } });
assert.deepStrictEqual(r5.pointer, sp1);

// 7. cleared/empty board drops parked speech pointer
const r6 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 0, objects: [], zones: [], marks: [], pointer: null });
assert.strictEqual(r6.pointer, null);

// 8. mode or slide change drops parked speech pointer
const r7 = reconcileIncomingPointer(prev, { mode: "slide", active_slide: 0, rev: 8, objects: [baseObj], zones: [], marks: [], pointer: null });
assert.strictEqual(r7.pointer, null);
const r8 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 1, rev: 8, objects: [baseObj], zones: [], marks: [], pointer: null });
assert.strictEqual(r8.pointer, null);

// 9. deleted target drops parked speech pointer
const r9 = reconcileIncomingPointer(prev, { mode: "blackboard", active_slide: 0, rev: 8, objects: [{ id: "n-other", x: 1, y: 1, w: 10, h: 10 }], zones: [], marks: [], pointer: null });
assert.strictEqual(r9.pointer, null);

console.log("reconcileIncomingPointer ok");
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js_test)
        js_path = Path(f.name)
    try:
        proc = subprocess.run(["node", str(js_path)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr or proc.stdout
        assert "reconcileIncomingPointer ok" in proc.stdout
    finally:
        js_path.unlink(missing_ok=True)


def test_speech_pointer_bench_line_and_missing_timestamps():
    board = _arch_board()
    t0 = 8000.0
    bench_gate = {
        "speaking": True,
        "who": "bench@local",
        "last_reply": "Next, The Bridge handles routing.",
        "air_at": t0,
        "air_until": t0 + 4.0,
        "updated_ts": t0,
    }
    assert BB.speech_pointer(board, now=t0 + 1.5, gate=bench_gate, env={}) is None

    no_ts_gate = {"speaking": True, "last_reply": "Next, The Bridge handles routing."}
    assert BB.speech_pointer(board, now=t0 + 1.5, gate=no_ts_gate, env={}) is None
    zero_ts_gate = {"speaking": True, "last_reply": "Next, The Bridge handles routing.", "air_at": 0, "updated_ts": 0}
    assert BB.speech_pointer(board, now=t0 + 1.5, gate=zero_ts_gate, env={}) is None


def test_speech_pointer_regex_metacharacters_and_corrupt_gate(tmp_path):
    board = {
        "schema": "crissa-blackboard/v1",
        "mode": "blackboard",
        "objects": [
            {"id": "c1", "kind": "card", "title": "C++ Parser", "x": 40, "y": 40, "w": 200, "h": 80},
            {"id": "c2", "kind": "card", "title": "[draft] Spec", "x": 300, "y": 40, "w": 200, "h": 80},
            {"id": "c3", "kind": "card", "title": "$100 Budget", "x": 560, "y": 40, "w": 200, "h": 80},
        ],
        "zones": [],
    }
    t0 = 9000.0
    gate = {
        "speaking": True,
        "last_reply": (
            "First we run the C++ parser over every raw file in the folder. "
            "Next we open the draft spec to verify all the requirements carefully. "
            "Finally we compare totals against the 100 budget line before closing."
        ),
        "air_at": t0,
        "air_until": t0 + 12.0,
        "updated_ts": t0,
    }
    sp1 = BB.speech_pointer(board, now=t0 + 1.0, gate=gate, env={})
    sp2 = BB.speech_pointer(board, now=t0 + 5.5, gate=gate, env={})
    sp3 = BB.speech_pointer(board, now=t0 + 10.5, gate=gate, env={})
    assert sp1 and sp1["target"] == "c1"
    assert sp2 and sp2["target"] == "c2"
    assert sp3 and sp3["target"] == "c3"

    # Corrupt and non-dict gate files return None without raising
    corrupt_path = tmp_path / "house-tts-gate.json"
    corrupt_path.write_text("{not valid json", encoding="utf-8")
    assert BB._tts_gate_read(home=tmp_path, env={}) is None
    assert BB.speech_pointer(board, now=t0 + 1.0, home=tmp_path, env={}) is None

    corrupt_path.write_text('["not", "a", "dict"]', encoding="utf-8")
    assert BB._tts_gate_read(home=tmp_path, env={}) is None
    assert BB.speech_pointer(board, now=t0 + 1.0, home=tmp_path, env={}) is None


@pytest.mark.parametrize("screen", [(600, 480), (0, 0), None])
def test_board_rect_edge_screens(screen):
    br = WIN.board_rect(screen)
    assert set(br.keys()) == {"x", "y", "w", "h"}
    sw = 1920 if screen is None else screen[0]
    assert br["x"] >= 0 and br["y"] >= 0
    assert br["w"] >= 0 and br["h"] >= 0
    assert br["x"] + br["w"] == sw


def test_speech_pointer_slide_mode_active_slide_only():
    board = {
        "schema": "crissa-blackboard/v1",
        "mode": "slide",
        "active_slide": 0,
        "objects": [
            {"id": "t1", "kind": "title", "title": "Revenue Growth", "x": 60, "y": 60, "w": 600, "h": 90},
        ],
        "zones": [],
        "slides": [
            {
                "id": "s1",
                "title": "Overview",
                "objects": [{"id": "t1", "kind": "title", "title": "Revenue Growth", "x": 60, "y": 60, "w": 600, "h": 90}],
                "zones": [],
            },
            {
                "id": "s2",
                "title": "Costs",
                "objects": [{"id": "t2", "kind": "title", "title": "Operating Expense", "x": 60, "y": 60, "w": 600, "h": 90}],
                "zones": [],
            },
        ],
    }
    t0 = 9500.0
    g_active = {"speaking": True, "last_reply": "Here is Revenue Growth for this quarter.", "air_at": t0, "air_until": t0 + 5.0, "updated_ts": t0}
    g_inactive = {"speaking": True, "last_reply": "Here is Operating Expense for next slide.", "air_at": t0, "air_until": t0 + 5.0, "updated_ts": t0}
    sp_ok = BB.speech_pointer(board, now=t0 + 1.5, gate=g_active, env={})
    assert sp_ok is not None and sp_ok["target"] == "t1"
    assert BB.speech_pointer(board, now=t0 + 1.5, gate=g_inactive, env={}) is None


def test_flat_z_wiggle_and_bidirectional_arrow_label_separation():
    """Verify flat Z wiggle has <=8px vertical span and bidirectional arrow labels never collide."""
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    m_ease = re.search(r"function easeInOutQuad\(t\)\s*\{.*?\n\}", html, re.S)
    m_z = re.search(r"function flatZPoint\(gt, cx, cy, hw, hh\)\s*\{.*?\n\}", html, re.S)
    m_arr = re.search(r"function arrowGeometry\(r1, r2, hasReverse\)\s*\{.*?\n\}", html, re.S)
    assert m_ease and m_z and m_arr
    assert "flatZPoint(gt, parkX, parkY, 22, 4)" in html
    assert "Math.sin(gt * Math.PI * 20)" not in html
    js = "\n".join([m_ease.group(0), m_z.group(0), m_arr.group(0)]) + """
const ys = [], xs = [];
for (let i = 0; i <= 60; i++) {
  const [x, y] = flatZPoint(i / 60, 500, 300, 22, 4);
  xs.push(x); ys.push(y);
}
const ySpan = Math.max(...ys) - Math.min(...ys);
const xSpan = Math.max(...xs) - Math.min(...xs);
if (ySpan > 8.01) throw new Error("flatZ too tall: " + ySpan);
if (xSpan < 40) throw new Error("flatZ too narrow: " + xSpan);
const p0 = flatZPoint(0, 500, 300, 22, 4);
const p1 = flatZPoint(1, 500, 300, 22, 4);
if (Math.abs(p0[0] - 478) > 0.1 || Math.abs(p0[1] - 296) > 0.1) throw new Error("bad start " + p0);
if (Math.abs(p1[0] - 522) > 0.1 || Math.abs(p1[1] - 304) > 0.1) throw new Error("bad end " + p1);
const a = { x: 100, y: 80, w: 240, h: 96, cx: 220, cy: 128 };
const b = { x: 460, y: 260, w: 240, h: 96, cx: 580, cy: 308 };
const g1 = arrowGeometry(a, b, true);
const g2 = arrowGeometry(b, a, true);
const sep = Math.hypot(g1.lx - g2.lx, g1.ly - g2.ly);
if (sep < 45) throw new Error("bidirectional labels too close: " + sep);
console.log(JSON.stringify({ ySpan, xSpan, sep: Math.round(sep) }));
"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True)
    out = json.loads(r.stdout.strip())
    assert out["ySpan"] <= 8.0 and out["sep"] >= 45

