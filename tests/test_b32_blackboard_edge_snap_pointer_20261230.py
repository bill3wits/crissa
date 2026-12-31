"""Build 32 Slice 12: Blackboard right-edge landing, Crissa snap-to-edge registration,
persistent visible presenter pointer with fading comet motion trail, and presenter coaching.
"""
from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import house_wall_ascii as HWA  # noqa: E402
import wall_qt_glass as WQG  # noqa: E402
import crissa_display as DISP  # noqa: E402
import crissa_layout as LAY  # noqa: E402
import crissa_screen as SCR  # noqa: E402
import crissa_window as WIN  # noqa: E402
from crissa_bridge import blackboard_call as BBC  # noqa: E402


@pytest.mark.parametrize("screen,exp_w,exp_h,exp_x", [
    ((3440, 1440), 1720, 1267, 1720),
    ((1920, 1080), 1320, 950, 600),
    ((1280, 720), 922, 634, 358),
])
def test_board_rect_right_edge_landing_parity(screen, exp_w, exp_h, exp_x):
    sw, sh = screen
    br = WIN.board_rect(screen)
    rr = WIN.reader_rect(screen)
    lr = WIN.letter_rect(screen)

    assert br == {"x": exp_x, "y": br["y"], "w": exp_w, "h": exp_h}
    assert br["x"] >= 0 and br["y"] >= 0
    assert br["x"] + br["w"] == sw and br["y"] + br["h"] <= sh

    # Reader and letter keep their existing 2% right margin
    expected_margin_right = sw - int(round(0.02 * sw))
    assert rr["x"] + rr["w"] == expected_margin_right
    assert abs((lr["x"] + lr["w"]) - expected_margin_right) <= 1

    # Room on the left for Crissa snapped against the blackboard's left edge
    assert br["x"] >= int(round(0.25 * sw))
    if sw >= 1920:
        assert br["w"] >= 1260  # fits the full 1260px blackboard stage with zero h-scroll


def _extract_blackboard_routes():
    """Compile the real /v1/blackboard/{clear,closed,open} branches from house-conductor.py."""
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    wanted = ("/v1/blackboard/clear", "/v1/blackboard/closed", "/v1/blackboard/open")
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        t = node.test
        if (
            isinstance(t, ast.Compare)
            and len(t.ops) == 1
            and isinstance(t.ops[0], ast.Eq)
            and isinstance(t.left, ast.Name)
            and t.left.id == "head"
            and len(t.comparators) == 1
            and isinstance(t.comparators[0], ast.Constant)
            and t.comparators[0].value in wanted
        ):
            found[t.comparators[0].value] = node
    assert set(found) == set(wanted), f"missing routes: {set(wanted) - set(found)}"
    ordered = [found[k] for k in wanted]
    fn = ast.FunctionDef(
        name="_dispatch",
        args=ast.arguments(
            posonlyargs=[],
            args=[ast.arg("self"), ast.arg("head")],
            vararg=None,
            kwonlyargs=[],
            kw_defaults=[],
            kwarg=None,
            defaults=[],
        ),
        body=ordered,
        decorator_list=[],
    )
    mod = ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[]))
    return compile(mod, str(ROOT / "scripts" / "house-conductor.py"), "exec")


def test_blackboard_open_clear_closed_screen_and_snap_integration(monkeypatch):
    code = _extract_blackboard_routes()
    monkeypatch.setenv("CRISSA_BLACKBOARD", "1")
    monkeypatch.setenv("CRISSA_PAGE_SHAPES", "1")

    screen = SCR.Screen()
    sheet_state = {"at": None, "ok": None, "shape": None}
    board_state = {"mode": "blackboard", "title": "Q4 Launch Plan"}
    cleared_calls = []
    sheet_calls = []
    face_calls = []

    def display_card(body):
        c, out = screen.apply(body)
        return c, out

    def screen_view_marked():
        v = screen.view()
        if v.get("up") and sheet_state.get("ok") is False and sheet_state.get("at") == v.get("at"):
            v["sheet_open"] = False
        return v

    fake_bb = types.SimpleNamespace(
        on=lambda: os.environ.get("CRISSA_BLACKBOARD") == "1",
        load=lambda: dict(board_state),
        clear=lambda: cleared_calls.append(True),
    )

    fake_win = types.ModuleType("crissa_window")
    fake_win.screen_size = lambda: (3440, 1440)
    fake_win.board_rect = WIN.board_rect
    fake_win.slide_rect = WIN.slide_rect

    def fake_show_sheet(base_url, url, bounds, resize=False):
        sheet_calls.append({"base": base_url, "url": url, "bounds": bounds, "resize": resize})
        return {"ok": True, "url": url}

    fake_win.show_sheet = fake_show_sheet
    monkeypatch.setitem(sys.modules, "crissa_window", fake_win)

    origin_ok = {"val": True}
    ns = {
        "PORT": 8100,
        "SCREEN": screen,
        "SHEET_STATE": sheet_state,
        "display_card": display_card,
        "face_beside_card": lambda up: face_calls.append(up),
        "connect_origin_ok": lambda headers: origin_ok["val"],
        "crissa_blackboard": fake_bb,
        "crissa_display": DISP,
    }
    exec(code, ns)
    dispatch = ns["_dispatch"]

    class FakeHandler:
        def __init__(self):
            self.headers = {}
            self.replies = []

        def _json(self, status, payload):
            self.replies.append((status, payload))
            return status, payload

    # 1. First open registers SCREEN, SHEET_STATE, resizes to board_rect, triggers pop + layout
    h = FakeHandler()
    st, body = dispatch(h, "/v1/blackboard/open")
    assert st == 200 and body["ok"] is True
    assert len(sheet_calls) == 1
    assert sheet_calls[0]["resize"] is True
    assert sheet_calls[0]["bounds"] == WIN.board_rect((3440, 1440))
    v = screen.view()
    assert v["up"] is True
    assert v["by"] == "blackboard"
    assert v["url"] == "http://127.0.0.1:8100/blackboard"
    assert v["title"] == "Q4 Launch Plan"
    assert sheet_state == {"at": v["at"], "ok": True, "shape": "blackboard"}
    assert face_calls == [True]

    # Verify wall_qt_glass.card_pop & house_wall_ascii.player_card_screen_marked engage with NO duplicate letter card
    marked = screen_view_marked()
    assert "sheet_open" not in marked
    scr = HWA.player_card_screen_marked({"screen": marked})
    assert scr["notes"] == "Q4 Launch Plan"
    assert scr["notes_from_card"] is True
    assert "sheet_open" not in scr

    chrome = types.SimpleNamespace(lock=threading.Lock(), which=None, card_up=False, card_popped=False, card_prev=None)
    WQG.card_pop(chrome, scr, True)
    assert chrome.card_popped is True and chrome.which == "ft"
    assert LAY.decide(LAY.page_up(screen.view()), screen=(3440, 1440))["render"] == "on_tile"

    # 2. Repeat open in same shape does NOT force-resize (preserves user drag)
    st, body = dispatch(h, "/v1/blackboard/open")
    assert st == 200 and body["ok"] is True
    assert sheet_calls[1]["resize"] is False

    # 3. Switching to slide mode resizes to slide_rect
    board_state["mode"] = "slide"
    board_state["title"] = "Deck"
    st, body = dispatch(h, "/v1/blackboard/open")
    assert st == 200 and body["ok"] is True
    assert sheet_calls[2]["resize"] is True
    assert sheet_calls[2]["bounds"] == WIN.slide_rect((3440, 1440))
    assert sheet_state["shape"] == "slide"
    assert screen.view()["title"] == "Deck"

    # 4. /v1/blackboard/clear clears SCREEN when owned by blackboard
    st, body = dispatch(h, "/v1/blackboard/clear")
    assert st == 200 and body["ok"] is True
    assert cleared_calls == [True]
    assert screen.view()["up"] is False
    # card_pop sends Crissa back home when screen drops
    scr_down = HWA.player_card_screen_marked({"screen": screen_view_marked()})
    WQG.card_pop(chrome, scr_down, True)
    assert chrome.card_popped is False and chrome.which is None

    # 5. /v1/blackboard/clear does NOT clobber another tool's card
    display_card({"clear": "all", "title": "Other Doc", "doc": "Body", "by": "display"})
    st, body = dispatch(h, "/v1/blackboard/clear")
    assert st == 200 and body["ok"] is True
    assert screen.view()["up"] is True and screen.view()["by"] == "display"

    # 6. /v1/blackboard/closed does NOT clobber another tool's card or shape
    st, body = dispatch(h, "/v1/blackboard/closed")
    assert st == 200 and body["ok"] is True
    assert screen.view()["up"] is True and screen.view()["by"] == "display"
    assert sheet_state["shape"] == "slide"

    # 7. /v1/blackboard/closed clears SCREEN and resets SHEET_STATE["shape"] when owned by blackboard
    display_card({"clear": "all", "url": "http://127.0.0.1:8100/blackboard", "title": "Deck", "by": "blackboard"})
    st, body = dispatch(h, "/v1/blackboard/closed")
    assert st == 200 and body["ok"] is True
    assert screen.view()["up"] is False
    assert sheet_state["shape"] is None

    # 8. Origin guard and kill switch
    origin_ok["val"] = False
    st, _ = dispatch(h, "/v1/blackboard/closed")
    assert st == 403
    origin_ok["val"] = True
    monkeypatch.setenv("CRISSA_BLACKBOARD", "0")
    st, _ = dispatch(h, "/v1/blackboard/closed")
    assert st == 404


def test_blackboard_html_persistent_pointer_trail_and_js_syntax():
    html = (ROOT / "display" / "crissa-blackboard.html").read_text(encoding="utf-8")

    # Persistent parked pointer semantics
    assert html.count("function settlePointer()") == 1
    assert html.count("function hidePointer()") == 1
    settle_m = re.search(r"function settlePointer\(\)\s*\{([^}]*(?:\{[^}]*\}[^}]*)*)\}", html)
    assert settle_m and ".visible" not in settle_m.group(1) and "remove(\"visible\"" not in settle_m.group(1)
    assert "ptrParked" in html
    assert "ptrTimer = setTimeout(settlePointer, PTR_RING_TTL_MS)" in html

    # Generous thresholds & crisp polling
    fresh_m = re.search(r"const\s+PTR_FRESH_S\s*=\s*(\d+);", html)
    ttl_m = re.search(r"const\s+PTR_RING_TTL_MS\s*=\s*(\d+);", html)
    poll_m = re.search(r"setInterval\(poll,\s*(\d+)\);", html)
    assert fresh_m and int(fresh_m.group(1)) >= 25
    assert ttl_m and int(ttl_m.group(1)) >= 10000
    assert poll_m and int(poll_m.group(1)) <= 500

    # High-contrast 38x38 presenter arrow + luminous fading comet trail canvas
    assert "transform-origin: 4px 3px;" in html
    assert 'id="ptrArrow" width="38" height="38"' in html
    assert 'id="ptrTrail"' in html
    assert "pointer-events: none" in html
    assert "requestAnimationFrame(stepPointer)" in html
    assert "PTR_TRAIL_MS" in html
    assert "Math.cos(theta) * rx" in html and "Math.sin(theta) * ry" in html
    assert 'gesture === "wiggle"' in html
    assert 'gesture === "tap"' in html
    assert "Number.isFinite(Number(p.box.x))" in html
    assert "lastBoardMode !== state.mode" in html and "clearPtrTrail();" in html
    assert "function setPtrPos(x, y)" in html
    assert html.count("movedIds.has(state.pointer.target)") == 1
    render_all_m = re.search(r"function renderAll\(\)\s*\{(.*?)\n\}", html, re.S)
    assert render_all_m and "drag.item" not in render_all_m.group(1) and "movedIds" not in render_all_m.group(1)
    on_move_m = re.search(r"function onMove\(ev\)\s*\{(.*?)\n\}", html, re.S)
    assert on_move_m and "if (!drag) return;" in on_move_m.group(1) and "movedIds.has(state.pointer.target)" in on_move_m.group(1)
    assert "sendBeacon(\"/v1/blackboard/closed\"" in html
    assert 'addEventListener("pagehide"' in html

    # Pronoun hygiene
    assert not re.search(r"\b(?:she|her|hers|herself)\b", html, re.I)

    # Validate extracted JS syntax via node --check when available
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


def test_blackboard_presenter_coaching_mentions_trail_and_persistent_mark():
    desc = BBC.TOOL["function"]["description"]
    g_desc = BBC.TOOL["function"]["parameters"]["properties"]["gesture"]["description"]
    pl = BBC.prompt_line({"CRISSA_BLACKBOARD": "1"})

    for txt in (desc, pl):
        low = txt.lower()
        assert "fading" in low and "trail" in low
        assert "action=mark" in low or "action='mark'" in low
        assert "persistently" in low
        assert "quietly" in low and "no verbal mention" in low
        assert "as you can see here" in low and "right here" in low
        assert not re.search(r"\b(?:she|her|hers|herself)\b", txt, re.I)

    assert "fading motion trail" in g_desc.lower()
    assert not re.search(r"\b(?:she|her|hers|herself)\b", g_desc, re.I)


def test_wall_html_blackboard_pop_and_no_duplicate_iframe():
    zw = (ROOT / "display" / "crissa-wall.html").read_text(encoding="utf-8")
    start = zw.index("async function refreshCard()")
    body = zw[start:zw.index("\n}\n", start) + 3]

    assert 'const isSheetOwner = c.by === "display" || c.by === "blackboard";' in body
    assert 'v2Glass({op: "pop", up: !!(c.up && isSheetOwner)})' in body
    assert 'const bbSheet = c.by === "blackboard" && c.sheet_open !== false;' in body
    assert "const showUrl = c.url && !bbSheet;" in body
    assert "frame.hidden = !(showUrl || c.html);" in body

    if shutil.which("node"):
        # 1. Syntax check every <script> block in crissa-wall.html
        for i, m in enumerate(re.finditer(r"<script>(.*?)</script>", zw, re.S)):
            with tempfile.NamedTemporaryFile("w", suffix=f"_{i}.js", delete=False, encoding="utf-8") as f:
                f.write(m.group(1))
                js_path = Path(f.name)
            try:
                proc = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
                assert proc.returncode == 0, proc.stderr or proc.stdout
            finally:
                js_path.unlink(missing_ok=True)

        # 2. Execute refreshCard() against a minimal mock DOM for v2 and non-v2 Wall
        harness = f"""
const assert = require("assert");
{body}
async function runCase(pageV2, screen) {{
  const mkEl = () => ({{
    hidden: false, textContent: "", attrs: {{}}, children: [],
    setAttribute(k, v) {{ this.attrs[k] = v; }},
    removeAttribute(k) {{ delete this.attrs[k]; }},
    appendChild(ch) {{ this.children.push(ch); }},
  }});
  const els = {{ card: mkEl(), "card-b": mkEl(), "card-f": mkEl(), "card-t": mkEl() }};
  const popCalls = [];
  global.W = {{ pageV2, glass: true, docRecheck: null }};
  global.window = {{ v2Glass: (m) => popCalls.push(m) }};
  global.v2Glass = global.window.v2Glass;
  global.$ = (id) => els[id];
  global.getJSON = async () => ({{ screen }});
  global.placeRender = () => {{}};
  global.setTimeout = () => 1;
  global.document = {{ createElement: () => mkEl() }};
  await refreshCard();
  return {{ els, popCalls }};
}}
(async () => {{
  // Blackboard on v2 Wall: pops window, hides card, does NOT mount sandboxed iframe
  const bbV2 = await runCase(true, {{ up: true, by: "blackboard", url: "http://127.0.0.1:8100/blackboard", title: "Plan" }});
  assert.deepStrictEqual(bbV2.popCalls, [{{ op: "pop", up: true }}]);
  assert.strictEqual(bbV2.els.card.hidden, true);
  assert.strictEqual(bbV2.els["card-f"].hidden, true);
  assert.strictEqual(bbV2.els["card-f"].attrs.src, undefined);

  // Blackboard on non-v2 film browser Wall: still suppresses duplicate sandboxed iframe and empty card
  const bbPlain = await runCase(false, {{ up: true, by: "blackboard", url: "http://127.0.0.1:8100/blackboard", title: "Plan" }});
  assert.strictEqual(bbPlain.els.card.hidden, true);
  assert.strictEqual(bbPlain.els["card-f"].hidden, true);
  assert.strictEqual(bbPlain.els["card-f"].attrs.src, undefined);

  // Blackboard with sheet_open: false falls back cleanly to iframe
  const bbFail = await runCase(true, {{ up: true, by: "blackboard", url: "http://127.0.0.1:8100/blackboard", title: "Plan", sheet_open: false }});
  assert.strictEqual(bbFail.els.card.hidden, false);
  assert.strictEqual(bbFail.els["card-f"].hidden, false);

  // Foreign url card does NOT pop and still renders sandboxed iframe
  const web = await runCase(true, {{ up: true, by: "helper", url: "https://example.com", title: "Ref" }});
  assert.deepStrictEqual(web.popCalls, [{{ op: "pop", up: false }}]);
  assert.strictEqual(web.els.card.hidden, false);
  assert.strictEqual(web.els["card-f"].hidden, false);
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
        proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr or proc.stdout
