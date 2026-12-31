"""The browser Wall's new menu (build 26, CRISSA_WALL_PAGE_V2; his word 12-05: "we need to align the browser to the
changes on wall"). The page (display/crissa-wall.html) draws the kit Qt glass's panel: these tests pin its rows, order,
icons and routes to the glass's own model (lib/wall_qt_menu_v2.py) and keep the switch-off page as it was. The real
clicks are scripts/wall-page-drive (step 4)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
ZW = (ROOT / "display" / "crissa-wall.html").read_text()
VH = (ROOT / "display" / "voiceonly-home.html").read_text()


def _js_const(name):
    m = re.search(r"const %s = (.+?);\n" % name, ZW, re.S)
    assert m, name
    return m.group(1)


def test_the_icons_are_the_glass_icons():
    import wall_qt_menu_v2 as v2
    got = json.loads(_js_const("V2_ICONS"))
    assert got == {k: [list(op) for op in ops] for k, ops in v2.ICONS.items()}


def test_the_rows_are_the_glass_rows_in_its_order():
    order = json.loads(_js_const("V2_ORDER"))
    mock = ["view", "look", "model", "sep1", "mic", "security", "ids", "where", "sep2", "flourish", "brightness",
            "resolution", "face", "priority", "lift", "pause_share", "day", "folders", "lip", "sep3", "agent", "stop"]
    assert [r for r in order if r != "more"] == mock                  # the glass's mock order (its tests' MOCK_ORDER)
    assert order.index("more") == order.index("sep3") - 1             # More sits where the glass puts it
    pushed = re.findall(r'rows\.push\(\{id: "([a-z0-9_]+)"', ZW)
    pushed = [r for i, r in enumerate(pushed) if i == 0 or pushed[i - 1] != r]   # Look: one of two branches
    assert pushed == order                                            # the builder pushes exactly that order


def test_the_routes_are_the_players_v2_actions():
    import crissa_menu_v2 as m
    for action in m.ACTIONS:
        assert 'action: "%s"' % action in ZW, action
    for body in ('{action: "flourish", value: Math.round(x)}', '{action: "day", start: s, end: e}',
                 '{action: "folders", on: !r.folders}', '{action: "face_size", size: size'):
        assert body in ZW


def test_the_switch_rides_the_menu_view(monkeypatch, tmp_path):
    import crissa_menu_v2 as m
    assert m.page_on({}) is True and m.on({}) is True
    assert m.page_on({"CRISSA_WALL_PAGE_V2": "1"}) is True
    assert m.page_on({"CRISSA_WALL_PAGE_V2": "0"}) is False
    assert m.on({"CRISSA_MENU_V2": "0"}) is False
    import crissa_menu
    monkeypatch.setattr(crissa_menu, "_view_raw", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(crissa_menu, "one_picture_view", lambda v, home: v)
    monkeypatch.setenv("CRISSA_WALL_PAGE_V2", "0")
    monkeypatch.setenv("CRISSA_MENU_V2", "0")
    assert "page_v2" not in crissa_menu.view(tmp_path)
    monkeypatch.setenv("CRISSA_WALL_PAGE_V2", "1")
    v = crissa_menu.view(tmp_path)
    assert v["page_v2"] is True and v["her_name"]


def test_off_the_key_opens_the_old_menu_and_the_new_block_only_waits():
    # the one hook: only a view the player marked page_v2 opens the new panel; More sets old=true for one opening
    hook = 'if (v && v.page_v2 === true && window.ZW_V2 && !window.ZW_V2.old) return window.ZW_V2.open(box, v);'
    assert ZW.count(hook) == 1
    start = ZW.index("<script>\n// ==== THE NEW MENU ON THE BROWSER WALL")
    block = ZW[start:ZW.index("</script>", start)]
    # top level of the block: declarations and listeners only; nothing is drawn or fetched on load
    top = [ln for ln in block.splitlines() if ln and not ln.startswith((" ", "}", "//", "<script", "const ", "function ", "async function ",
                                                                         "window.", "ZW_V2.open", "$(\"cmenu\").add"))]
    assert top == [], top
    assert ".cmenu.v2" in ZW and "\n.cmenu {" in ZW


def test_the_glass_page_hears_only_its_parent_and_keeps_no_password():
    start = VH.index("THE BROWSER WALL'S NEW MENU ASKS THIS PAGE")
    block = VH[start:VH.index("</script>", start)]
    assert "if(window.parent===window || !window.VH_IN) return;" in block and "if(ev.source!==window.parent) return;" in block
    assert "password" not in block.lower()
    assert "asciiBrightSet(x, true)" in block and "asciiDensitySet(x, true)" in block


@pytest.mark.skipif(shutil.which("node") is None, reason="no node here")
@pytest.mark.parametrize("page", ["crissa-wall.html", "voiceonly-home.html"])
def test_every_script_block_parses(page, tmp_path):
    html = (ROOT / "display" / page).read_text()
    for i, m in enumerate(re.finditer(r"<script>(.*?)</script>", html, re.S)):
        f = tmp_path / ("b%d.js" % i)
        f.write_text(m.group(1))
        got = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        assert got.returncode == 0, (page, i, got.stderr[-600:])


def test_one_copy_of_her_page_on_the_plain_stage_only_with_the_switch():
    start = ZW.index("async function refreshCard()")
    body = ZW[start:ZW.index("\n}\n", start)]
    assert 'const oneDoc = W.pageV2 === true && c.by === "display" && c.sheet_open !== false;' in body
    assert 'if (k === "doc" && oneDoc) continue;' in body
    assert "W.pageV2 = mv.page_v2 === true" in ZW              # set only from the player's own answer
    import crissa_display
    assert crissa_display.NAME == "display"                    # the card's `by` a display call writes


# ---- step 3: the glass page's states and her window (voiceonly-home.html) ------------------------------------------

def _vh_block():
    start = VH.index("THE BROWSER WALL'S STATES AND HER WINDOW (build 26, his word 12-05")
    return VH[start:VH.index("</script>", start)]


def test_the_states_and_the_panel_wait_for_the_parents_hello():
    b = _vh_block()
    assert "if(window.parent===window) return;" in b
    assert b.count('document.body.classList.add("v2")') == 1                 # only in hello()
    # every listener checks V2.on (or is hello itself) before it acts
    for needle in ('if(!V2.on || !e.target || !e.target.closest) return;', 'if(!V2.on || pass ||', 'if(!V2.on) return;',
                   'if(!V2.on || !FT.big || !FT.pop'):
        assert needle in b, needle
    assert 'if(ev.source!==window.parent || !ev.data || ev.data.crissa!=="v2") return;' in b
    assert "body.v2 " in VH and "body.v2-black" in VH                         # the look applies only under the class


def test_face_only_is_this_page_never_a_window():
    b = _vh_block()
    assert 'if(s==="face") open("face");' in b
    assert "window.open" not in b and "/v1/menu" not in b and '"face"}' not in b


def test_the_password_is_sent_once_and_never_kept_or_logged():
    b = _vh_block()
    hold = b[b.index("function holdPw(){"):b.index("\n  }\n", b.index("function holdPw(){"))]
    assert hold.index("closePw();") < hold.index("fetch(")                     # the box is emptied before the post
    assert 'payload:{op:"hold", password:secret}' in hold and 'action:"visit_hold"' in hold
    assert "localStorage" not in hold and "console." not in hold and "sessionStorage" not in hold
    assert 'secret="";' in hold
    assert 'type="password" id="v2PwIn" autocomplete="off"' in VH
    server = (ROOT / "scripts" / "voiceonly-home-server.py").read_text()
    assert '"visit_hold": (PRESENCE_BASE + "/v1/visit_lamp", {"op": "hold"}),' in server   # the feed's own route


def test_one_click_waits_and_a_double_click_is_not_also_a_click():
    b = _vh_block()
    assert "setTimeout(function(){ pend=null; pass=true; try{ dot.click(); } finally { pass=false; } }, 300);" in b
    assert "if(pend){ clearTimeout(pend); pend=null; askPw(); return; }" in b


def test_look_and_size_ride_the_record_and_the_place_is_this_pages():
    b = _vh_block()
    assert "glassPost({ft_full: !!V2.full, ft_max: !!V2.max});" in b
    assert 'localStorage.setItem(memKey(), JSON.stringify(V2.base))' in b and '"crissa.v2.panel."' in b
    apply = VH.split("function applyGlass(g){")[1].split("\n}")[0]
    assert "window.vhV2.applyRec(g)" in apply
    import glass_prefs
    import house_wall_prefs
    for k in ("ft_full", "ft_max"):
        assert k in glass_prefs.SHARED_KEYS and k in house_wall_prefs.SHARED_KEYS
        assert glass_prefs.coerce(k, "true") is True and glass_prefs.coerce(k, 0) is False


def test_the_kit_glass_wears_a_look_the_page_set(monkeypatch):
    import house_wall_ascii as wall
    import wall_qt_black as b

    class Host:
        full, fill = False, False
        def __init__(self):
            self.saved, self.logs = [], []
            self.st = type("S", (), {"frame_event": type("E", (), {"set": lambda s: None})()})()
            self.panel = type("P", (), {"update": lambda s: None})()
        def log(self, t):
            self.logs.append(t)

    h = Host()
    monkeypatch.setattr(b, "save_look", lambda full, fill, path=None: h.saved.append((full, fill)))
    monkeypatch.setattr(wall, "GLASS_REC", {"rev": 3})
    b.BlackHost._look_tick(h)
    assert h.saved == []                                            # a record without the keys changes nothing
    monkeypatch.setattr(wall, "GLASS_REC", {"rev": 4, "ft_full": True, "ft_max": True})
    b.BlackHost._look_tick(h)
    assert (h.full, h.fill) == (True, True) and h.saved == [(True, True)]
    b.BlackHost._look_tick(h)
    assert h.saved == [(True, True)]                                # once per change
    monkeypatch.setenv("HOUSE_WALL_QT_LOOK_SHARED", "0")
    monkeypatch.setattr(wall, "GLASS_REC", {"rev": 5, "ft_full": False, "ft_max": False})
    b.BlackHost._look_tick(h)
    assert (h.full, h.fill) == (True, True)                         # the kill switch: the file alone, as before


def test_the_wall_page_says_hello_and_pops_only_with_the_switch():
    assert 'if (W.pageV2) $("glass").addEventListener("load", () => { if (window.v2Glass) v2Glass({op: "hello"}); });' in ZW
    assert 'const isSheetOwner = c.by === "display" || c.by === "blackboard";' in ZW
    assert 'if (W.pageV2 && W.glass && window.v2Glass) v2Glass({op: "pop", up: !!(c.up && isSheetOwner)});' in ZW


def test_the_pages_were_clicked_as_they_stand():
    """The real-click drive (scripts/wall-page-drive.py --stamp) passed on these exact bytes: a change to either page
    or the drive needs a new run before it lands."""
    import hashlib
    import json as _json
    stamp = _json.loads((ROOT / "docs" / "checkpoints" / "wall-page-drive-pass.json").read_text())
    assert set(stamp["cases"]) >= {"off", "controls", "face", "black", "pop", "onedoc", "secure", "nodead_menu", "nodead_page"}
    for rel, want in stamp["files"].items():
        assert hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() == want, rel + " changed since the drive passed"
