"""Build 32 Slice 15 (2026-12-30): Take 2 live demo audit fixes.

Covers:
1. Post-display short reply disables thinking (enable_thinking=False) without mutating caller payload,
   gated by EAR_BRIDGE_SHOWN_SHORT_NO_THINK, with SHOWN_MAX_TOKENS = 110.
2. _speech_aliases() strips leading step/bullet numbers while preserving original variants and filters.
3. _resolve_ref() resolves arrow from/to (and source/target aliases) and mark targets by ID, index, or title.
4. markCaptionPlacement() in display/crissa-blackboard.html places non-overlapping dark-pill captions via Node.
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
from crissa_bridge import display_call as DC  # noqa: E402


# ── Fix 1: post-display short reply disables thinking ────────────────────────────────────────────────────────────────


def test_shown_short_no_think_switch_and_cap(monkeypatch):
    assert DC.SHOWN_MAX_TOKENS == 110
    monkeypatch.delenv("EAR_BRIDGE_SHOWN_SHORT_NO_THINK", raising=False)
    assert DC.shown_short_no_think_on() is True
    assert DC.shown_short_no_think_on({}) is True
    assert DC.shown_short_no_think_on({"EAR_BRIDGE_SHOWN_SHORT_NO_THINK": "1"}) is True
    for off in ("0", "off", "false", "no"):
        assert DC.shown_short_no_think_on({"EAR_BRIDGE_SHOWN_SHORT_NO_THINK": off}) is False

    shown = [{"id": "d1", "name": "display", "args": "{}", "result": "shown: Draft v3 (document, 12 lines)"}]
    assert DC.short_after(shown, "Show me the current draft") == 110
    assert DC.short_after(shown, "Show me the draft and read it aloud") is None


def test_ear_bridge_disables_thinking_on_short_after_without_mutating_caller(monkeypatch):
    bridge_src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    snippet_m = re.search(
        r"([ \t]+cap = None if _read else display_call\.short_after\(all_ran, asked_his\).*?)(?:\n\s{8}done_so_far = head)",
        bridge_src,
        re.S,
    )
    assert snippet_m, "could not find short_after block in ear_bridge.py"
    import textwrap
    snippet = textwrap.dedent(snippet_m.group(1))

    def _run_block(
        env_val: str | None,
        caller_kwargs: dict | None,
        *,
        read: bool = False,
        endpoint_drops: dict | None = None,
    ):
        if env_val is None:
            monkeypatch.delenv("EAR_BRIDGE_SHOWN_SHORT_NO_THINK", raising=False)
        else:
            monkeypatch.setenv("EAR_BRIDGE_SHOWN_SHORT_NO_THINK", env_val)
        payload = {"model": "qwen4"}
        if caller_kwargs is not None:
            payload["chat_template_kwargs"] = caller_kwargs
        second = dict(payload)
        ns = {
            "_read": read,
            "display_call": DC,
            "all_ran": [{"id": "c1", "name": "display", "result": "shown: Draft (document, 4 lines)"}],
            "asked_his": "Show me the draft",
            "second": second,
            "gw": {"url": "http://127.0.0.1:8000/v1/chat/completions"},
            "_ENDPOINT_DROPS": endpoint_drops or {},
        }
        exec(snippet, ns)
        return payload, second, ns.get("cap")

    orig_kwargs = {"enable_thinking": True, "preserve_marker": "ok"}
    # (a) Present and not in _ENDPOINT_DROPS -> sets enable_thinking=False without mutating caller payload
    payload, second, cap = _run_block(None, orig_kwargs)
    assert cap == DC.SHOWN_MAX_TOKENS
    assert second["max_tokens"] == 110
    assert second["chat_template_kwargs"] == {"enable_thinking": False, "preserve_marker": "ok"}
    assert payload["chat_template_kwargs"] == {"enable_thinking": True, "preserve_marker": "ok"}
    assert second["chat_template_kwargs"] is not payload["chat_template_kwargs"]

    # (b) Absent chat_template_kwargs (e.g. Anthropic/OpenAI/stripped) is NOT injected
    payload_none, second_none, cap_none = _run_block("1", None)
    assert cap_none == 110
    assert "chat_template_kwargs" not in second_none
    assert "chat_template_kwargs" not in payload_none

    # (c) Endpoint that dropped chat_template_kwargs is NOT overridden/set
    drops = {("http://127.0.0.1:8000/v1/chat/completions", "qwen4"): {"chat_template_kwargs"}}
    payload_drop, second_drop, cap_drop = _run_block("1", dict(orig_kwargs), endpoint_drops=drops)
    assert cap_drop == 110
    assert second_drop["chat_template_kwargs"] == {"enable_thinking": True, "preserve_marker": "ok"}
    assert payload_drop["chat_template_kwargs"] == {"enable_thinking": True, "preserve_marker": "ok"}

    # (d) Kill switch EAR_BRIDGE_SHOWN_SHORT_NO_THINK=0 leaves chat_template_kwargs alone
    _, second_off, cap_off = _run_block("0", dict(orig_kwargs))
    assert cap_off == 110
    assert second_off["chat_template_kwargs"] == {"enable_thinking": True, "preserve_marker": "ok"}

    # (e) Reading turns keep caller's thinking setting untouched
    _, second_read, cap_read = _run_block("1", dict(orig_kwargs), read=True)
    assert cap_read is None
    assert "max_tokens" not in second_read
    assert second_read["chat_template_kwargs"] == {"enable_thinking": True, "preserve_marker": "ok"}


def test_shown_short_no_think_documented_with_pronoun_hygiene():
    wd = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert wd["env"]["EAR_BRIDGE_SHOWN_SHORT_NO_THINK"] == "1"
    why = wd["why"]["EAR_BRIDGE_SHOWN_SHORT_NO_THINK"]
    assert "enable_thinking=False" in why
    assert not re.search(r"\b(?:she|her|hers|herself)\b", why, re.I)

    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    entry = docs["env"]["EAR_BRIDGE_SHOWN_SHORT_NO_THINK"]
    for field in entry.values():
        assert not re.search(r"\b(?:she|her|hers|herself)\b", str(field), re.I)


# ── Fix 2: numbered title aliases in _speech_aliases() ───────────────────────────────────────────────────────────────


def test_speech_aliases_strips_leading_step_and_bullet_numbers():
    a1 = BB._speech_aliases("1. You speak")
    assert "1 you speak" in a1
    assert "you speak" in a1

    a2 = BB._speech_aliases("Step 2: Voice check")
    assert "voice check" in a2
    assert "step 2 voice check" in a2

    a4 = BB._speech_aliases("4. Reasoning (ops lane)")
    assert "reasoning" in a4
    assert "reasoning ops lane" in a4
    assert "4 reasoning" in a4
    assert "4 reasoning ops lane" in a4

    # All supported step/bullet prefixes strip cleanly
    for raw, stripped in [
        ("1. You speak", "you speak"),
        ("2) Voice check", "voice check"),
        ("3: Context pack", "context pack"),
        ("4 - Reasoning", "reasoning"),
        ("Step 1: Intro", "intro"),
        ("Step 2 Build", "build"),
        ("#3 Check", "check"),
    ]:
        assert stripped in BB._speech_aliases(raw), f"{raw!r} did not yield {stripped!r}"

    # Numbers that are part of the title itself are NOT stripped
    for keep_raw, forbidden in [
        ("2026 Plan", "plan"),
        ("30 Year Fixed", "year fixed"),
        ("3.5% APR", "5 apr"),
        ("404 Not Found", "not found"),
        ("3-step plan", "step plan"),
        ("10-year note", "year note"),
    ]:
        aliases = BB._speech_aliases(keep_raw)
        assert forbidden not in aliases, f"{keep_raw!r} wrongly stripped to {forbidden!r}: {aliases}"

    assert BB._speech_aliases("3) You") == ["3 you"]  # bare stopword 'you' still filtered
    assert BB._speech_aliases("2. Go") == ["2 go"]  # len < 3 still filtered

    # End-to-end speech_pointer match on Take 2 numbered boxes
    board = {
        "schema": "crissa-blackboard/v1",
        "mode": "blackboard",
        "objects": [
            {"id": "n1", "kind": "node", "title": "1. You speak", "x": 40, "y": 100, "w": 210, "h": 72},
            {"id": "n2", "kind": "node", "title": "2. Voice check", "x": 300, "y": 100, "w": 210, "h": 72},
            {"id": "n4", "kind": "node", "title": "4. Reasoning (ops lane)", "x": 560, "y": 100, "w": 210, "h": 72},
        ],
        "zones": [],
    }
    t0 = 1000.0
    narration = "One, you speak a question. Two, voice check confirms identity. Four, reasoning picks the answer."
    gate = {"speaking": True, "last_reply": narration, "air_at": t0, "air_until": t0 + 18.0, "updated_ts": t0}
    seen = []
    for i in range(60):
        sp = BB.speech_pointer(board, now=t0 + i * 0.3, gate=gate, env={})
        if sp and (not seen or seen[-1] != sp["target"]):
            seen.append(sp["target"])
    assert seen == ["n1", "n2", "n4"]


# ── Fix 3: arrow/mark reference resolution ───────────────────────────────────────────────────────────────────────────


def test_resolve_ref_by_id_index_alias_and_title(tmp_path):
    st, _ = BB.apply_op({
        "action": "set",
        "title": "Pipeline",
        "zones": [{"id": "z_main", "label": "Main Flow", "x": 20, "y": 40, "w": 1100, "h": 500}],
        "objects": [
            {"kind": "node", "title": "1. You speak"},
            {"kind": "node", "title": "2. Voice check"},
            {"kind": "node", "title": "Step 3: Context pack"},
            {"kind": "node", "title": "4. Reasoning (ops lane)"},
            {"kind": "node", "title": "Check"},
            {"kind": "node", "title": "Check"},
        ],
        "arrows": [
            {"from": "1", "to": "2", "label": "audio"},
            {"source": "step 2", "target": "c3", "label": "verified"},
            {"from": "Context pack", "to": "Reasoning (ops lane)", "label": "prompt"},
            {"from": "o4", "to": "n5", "label": "ok"},
            {"from": "n5", "to": "Check", "label": "ambig"},
            {"from": "unmatched_ref", "to": "n6", "label": "kept"},
        ],
        "marks": [
            {"kind": "circle", "target": "step 3", "text": "context"},
            {"kind": "underline", "target": "Voice check", "text": "unnumbered"},
            {"kind": "highlight", "target": "main flow", "text": "zone"},
        ],
    }, home=tmp_path)

    assert [o["id"] for o in st["objects"]] == ["n1", "n2", "n3", "n4", "n5", "n6"]
    pairs = [(a["from"], a["to"]) for a in st["arrows"]]
    assert pairs == [
        ("n1", "n2"),
        ("n2", "n3"),
        ("n3", "n4"),
        ("n4", "n5"),
        ("n5", "Check"),          # ambiguous duplicate title falls through unchanged
        ("unmatched_ref", "n6"),  # unknown ref kept unchanged
    ]
    assert [m["target"] for m in st["marks"]] == ["n3", "n2", "z_main"]

    # Case-insensitive exact ID match wins over positional index
    st2 = {"objects": [{"id": "N2", "title": "First"}, {"id": "N1", "title": "Second"}], "zones": []}
    assert BB._resolve_ref(st2, "n2") == "N2"
    assert BB._resolve_ref(st2, "N1") == "N1"

    # Numeric title words are NOT stripped/cross-matched in _resolve_ref
    st3 = {
        "objects": [
            {"id": "c1", "title": "2026 Plan"},
            {"id": "c2", "title": "500 Error"},
        ],
        "zones": [],
    }
    assert BB._resolve_ref(st3, "2025 Plan") == "2025 Plan"
    assert BB._resolve_ref(st3, "404 Error") == "404 Error"


# ── Fix 4: non-overlapping dark-pill mark caption placement via Node ─────────────────────────────────────────────────


def test_mark_caption_placement_and_svg_pill_via_node():
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")
    assert 'setAttribute("fill", "rgba(13, 16, 22, 0.92)")' in html
    assert 'setAttribute("stroke-opacity", "0.55")' in html
    assert 'setAttribute("rx", "6")' in html
    assert 'tx.textContent = "← "' not in html
    assert not re.search(r"\b(?:she|her|hers|herself)\b", html, re.I)

    if not shutil.which("node"):
        pytest.skip("node not available")

    m = re.search(r"(function markCaptionPlacement\(r,\s*text,\s*objects,\s*stageW,\s*stageH\)\s*\{.*?\n\})", html, re.S)
    assert m, "missing markCaptionPlacement helper"
    assert "markCaptionPlacement(" in html

    js_test = m.group(1) + r"""
const assert = require("assert");
const overlaps = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;

// 1. Default centered above target (never collides with adjacent right box n3)
const n2 = { id: "n2", x: 300, y: 120, w: 210, h: 72, cx: 405, cy: 156 };
const n3 = { id: "n3", x: 540, y: 120, w: 210, h: 72 };
const c1 = markCaptionPlacement(n2, "key bottleneck", [n2, n3], 1260, 780);
assert.strictEqual(c1.placement, "above");
assert.strictEqual(c1.y, n2.y - 36);
assert.strictEqual(c1.h, 22);
assert.strictEqual(overlaps(c1, n2), false);
assert.strictEqual(overlaps(c1, n3), false);
assert.strictEqual(c1.label, "key bottleneck");

// 2. Top edge (r.y = 12) moves caption below target instead of overlapping r itself when clamped above
const top = { id: "n1", x: 300, y: 12, w: 210, h: 72, cx: 405, cy: 48 };
const farBelow = { id: "n_below", x: 300, y: 160, w: 210, h: 72 };
const c2 = markCaptionPlacement(top, "top node note", [top, farBelow], 1260, 780);
assert.strictEqual(c2.placement, "below");
assert.strictEqual(c2.y, top.y + top.h + 16);
assert.strictEqual(overlaps(c2, top), false);
assert.strictEqual(overlaps(c2, farBelow), false);
assert.ok(c2.y >= 8 && c2.y + c2.h <= 780 - 8);

// 2b. Width uses 7.6 px/char + 22 px padding, min 54, max 380
const cTiny = markCaptionPlacement(n2, "ok", [n2], 1260, 780);
assert.strictEqual(cTiny.w, 54);
const cWide = markCaptionPlacement(n2, "UPPERCASE WIDE", [n2], 1260, 780);
assert.ok(Math.abs(cWide.w - (14 * 7.6 + 22)) < 0.01);
assert.strictEqual(cWide.label, "UPPERCASE WIDE");

// 3. Blocker directly above moves caption below target
const mid = { id: "m1", x: 300, y: 200, w: 210, h: 72, cx: 405, cy: 236 };
const blockerAbove = { id: "b1", x: 300, y: 110, w: 210, h: 72 };
const c3 = markCaptionPlacement(mid, "blocked above", [mid, blockerAbove], 1260, 780);
assert.strictEqual(c3.placement, "below");
assert.strictEqual(overlaps(c3, blockerAbove), false);

// 4. Both blocked picks fewer overlaps and stays clamped inside stage
const low = { id: "l1", x: 10, y: 740, w: 120, h: 40, cx: 70, cy: 760 };
const bA1 = { id: "a1", x: 0, y: 690, w: 100, h: 40 };
const bA2 = { id: "a2", x: 105, y: 690, w: 100, h: 40 };
const c4 = markCaptionPlacement(low, "very long caption text that keeps going far past the normal pill width limit", [low, bA1, bA2], 1260, 780);
assert.ok(c4.x >= 12 && c4.x + c4.w <= 1260 - 12);
assert.ok(c4.y >= 8 && c4.y + c4.h <= 780 - 8);
assert.ok(c4.w <= 380);
assert.ok(c4.label.endsWith("…"));

// 5. Right edge clamps cleanly inside stageW
const rt = { id: "r1", x: 1040, y: 160, w: 200, h: 72, cx: 1140, cy: 196 };
const c5 = markCaptionPlacement(rt, "right side caption check", [rt], 1260, 780);
assert.ok(c5.x + c5.w <= 1260 - 12);

console.log("markCaptionPlacement ok");
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js_test)
        js_path = Path(f.name)
    try:
        proc = subprocess.run(["node", str(js_path)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr or proc.stdout
        assert "markCaptionPlacement ok" in proc.stdout
    finally:
        js_path.unlink(missing_ok=True)
