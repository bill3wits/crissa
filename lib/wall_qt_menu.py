"""The Menu key on the Qt glass.

The button and the panel are children of the glass window. The rows are
the player's menu. HOUSE_WALL_QT_MENU=0 hides the key. The window toolkit
is imported only while the key is built, on the window's own thread.
"""
from __future__ import annotations

import json
import os
import threading


# A floating menu cannot be closed by a click on the glass (that click lands on the other program),
# so it closes itself: this many seconds with the pointer off it and no ask or typed field up.
MENU_IDLE_S = 30.0



def _agent_name() -> str:
    """The worn agent's name for a shipped text (the 'Crissa' fallback); never a pronoun."""
    try:
        import crissa_wall_key as _k
        return str(_k._her_name() or "Crissa")
    except Exception:  # noqa: BLE001
        return "Crissa"

def close_idle_s(env=None) -> float:
    """Seconds of idle before a floating menu closes; HOUSE_WALL_QT_MENU_IDLE_S=0 turns it off."""
    env = os.environ if env is None else env
    try:
        v = float(env.get("HOUSE_WALL_QT_MENU_IDLE_S", MENU_IDLE_S))
    except (TypeError, ValueError):
        v = MENU_IDLE_S
    return max(0.0, v)


def idle_should_close(page: str, idle: float, limit: float, typing: bool, over: bool) -> bool:
    """True when a floating menu has sat unused past the limit. Never over an ask or a field."""
    if limit <= 0 or typing or over:
        return False
    if page in ("confirm", "secret"):
        return False
    return idle >= limit


def menu_on(env=None) -> bool:
    e = os.environ if env is None else env
    raw = str(e.get("HOUSE_WALL_QT_MENU", "1")).strip().lower()
    return raw not in ("0", "off", "false", "no")


# NO BLIND SETUP FROM THIS GLASS (12-05, his words: "it is authing me instead of editing my setup" / "taking my voice
# embeds with old voice no init screen" / "can't cancel voice as there is no GUI"; 95's faults (q) (r) (s)). This glass
# draws none of Setup's cards, so (s) Edit > his own row, and Add > It's me, open HIS page in Crissa's window (the kit's
# Add/Edit IDs run, POST /v1/menu {action voice_id, who name, name}: nothing walks until he picks a section and presses
# Ready) instead of the spoken Voice ID again, which starts a take at once and draws nothing on any Wall; and (r) while
# a Setup run is on, the menu's first row says so with Cancel (POST /v1/init {action cancel}). Kills:
# HOUSE_WALL_QT_EDIT_ME_PAGE=0 (his row as before), HOUSE_WALL_QT_SETUP_CANCEL=0 (no row).
def edit_me_page_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_EDIT_ME_PAGE", "1")).strip().lower() not in ("0", "off", "false", "no")


def setup_cancel_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SETUP_CANCEL", "1")).strip().lower() not in ("0", "off", "false", "no")


def me_page_body(view, proof: str = "") -> dict | None:
    """His own page: the Add/Edit IDs run on his name (the kit's guests.user display). None = the name is unknown."""
    me = ((view or {}).get("guests") or {}).get("user") or {}
    name = str(me.get("display") or me.get("person_id") or "").strip()
    if not name:
        return None
    return {"action": "voice_id", "who": "name", "name": name, "again": True, "proof": proof or "",
            "page": "ids", "by": "the desk Wall"}


def setup_run_of(init: dict) -> dict:
    """GET /v1/init's answer -> {} or {"running": True, "label": "Cancel", "what": ...}. Pure."""
    d = init if isinstance(init, dict) else {}
    if str(d.get("status") or "") != "running":
        return {}
    what = "Voice ID again" if d.get("only") else "Setup"
    return {"running": True, "label": str(d.get("exit_label") or "Cancel"), "what": what,
            "run_id": str(d.get("run_id") or "")}


def fetch_setup_run(feed: str, timeout: float = 2.0) -> dict:
    import urllib.request
    try:
        with urllib.request.urlopen(feed.rstrip("/") + "/v1/init", timeout=timeout) as r:
            return setup_run_of(json.loads(r.read(400000).decode("utf-8", "replace") or "{}"))
    except Exception:  # noqa: BLE001
        return {}


def setup_cancel(feed: str, timeout: float = 10.0) -> dict:
    import urllib.request
    req = urllib.request.Request(feed.rstrip("/") + "/v1/init", method="POST",
                                 data=json.dumps({"action": "cancel", "by": "the desk Wall"}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(200000).decode("utf-8", "replace") or "{}")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": "the player did not answer (%s)" % type(e).__name__}


# THE FOLDERS SWITCH ACTS ON THE QT GLASS (fault (x), 12-05, his words: "hide/show folders not working"). The Qt glass's
# Folders row only wrote the pref; the Tk Wall's _ding (lib/house_wall_ascii.py) was what showed or hid the desktop
# icons. Here the same: on the house the desktop-icons extension (the house copy when the shell knows it, else stock) is
# disabled for Hidden, and for Shown cycled so its icons map AFTER the glass, then the glass is lowered every half second
# for FOLDERS_LOWER_S so the last lower is the glass's; a pack never touches the person's extensions, it only lowers the
# glass under the icons. At the glass's start a Shown pref is applied once (a glass restart mapped over the icons).
# Kill HOUSE_WALL_QT_FOLDERS=0 (the pref only, as before).
FOLDERS_LOWER_S = 7.0
DING_STOCK = "ding@rastersoft.com"


def folders_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_FOLDERS", "1")).strip().lower() not in ("0", "off", "false", "no")


def ding_house_uuid() -> str:
    raw = (os.environ.get("HOUSE_WALL_DING_UUID") or "").strip()
    if raw:
        return raw
    try:
        import crissa_home
        return str(crissa_home.house_value("wall_ding_uuid") or DING_STOCK)
    except Exception:  # noqa: BLE001
        return DING_STOCK


def ding_plan(on: bool, house_uuid: str, info: str, stock_info: str = "") -> list:
    """The gnome-extensions calls for Shown (on) / Hidden, as the Tk Wall made them. Pure. `info` is `gnome-extensions
    info <house_uuid>`'s text ('' = unknown to the shell: stock is used)."""
    known = bool(house_uuid) and house_uuid != DING_STOCK and "State:" in str(info or "")
    uuid = house_uuid if known else DING_STOCK
    state = str(info or "") if known else str(stock_info or "")
    if not on:
        return [["disable", uuid]]
    calls = []
    if uuid != DING_STOCK:
        calls.append(["disable", DING_STOCK])          # two copies enabled would be two icon sets
    if "State: ACTIVE" in state:
        calls.append(["disable", uuid])                # already up (under the glass): cycle it
        calls.append(["sleep", 0.6])
    calls.append(["enable", uuid])
    return calls


def ding_apply(on: bool, log, run=None) -> list:
    """Run ding_plan's calls (gnome-extensions). Returns the plan run. Never raises."""
    import subprocess
    import time as _t
    run = run or (lambda argv: subprocess.run(argv, capture_output=True, text=True, timeout=6, check=False))
    try:
        hu = ding_house_uuid()
        info = run(["gnome-extensions", "info", hu]).stdout if hu != DING_STOCK else ""
        sinfo = run(["gnome-extensions", "info", DING_STOCK]).stdout
        plan = ding_plan(on, hu, info, sinfo)
        for verb, arg in plan:
            if verb == "sleep":
                _t.sleep(float(arg))
            else:
                run(["gnome-extensions", verb, str(arg)])
        log("qt glass: folders %s: %s" % ("shown" if on else "hidden", " ".join("%s %s" % (v, a) for v, a in plan)))
        return plan
    except Exception as e:  # noqa: BLE001
        log(("qt glass: folders: %s: %s" % (type(e).__name__, e))[:160])
        return []


def kit_view(view) -> dict:
    """The player's menu. A house flag on the view would shorten that list."""
    got = dict(view or {})
    got.pop("house", None)
    return got


# THE PLACES ROW ON THE GLASS (2026-12-04, his words: "let's relabel that linkout from Store to Website" / "Drop Krew
# as it also links to CP"). The Store link lands on the website's home page, so it says Website; a Krew link with no
# page of its own (no address, or the Control Panel's address) is left out. HOUSE_WALL_MENU_PLACES_TRIM=0 = as before.
WEBSITE_LABEL = "Website"


def places_trim_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_MENU_PLACES_TRIM", "1")).strip().lower() not in ("0", "false", "no", "off")


def trim_view(view, env=None) -> dict:
    """The view with the Store place named Website. Pure: the row label and the opened page's title both read it."""
    v = dict(view or {})
    if not places_trim_on(env):
        return v
    comp = v.get("composer")
    if isinstance(comp, dict) and str(comp.get("label") or "") == "Store":
        v["composer"] = dict(comp, label=WEBSITE_LABEL)
    return v


def trim_places(rows, view, env=None) -> list:
    """The rows without a Krew place that only opens the Control Panel. Pure."""
    if not places_trim_on(env):
        return rows
    v = view or {}
    panel_url = str((v.get("panel") or {}).get("url") or "")
    krew_url = str((v.get("krew") or {}).get("url") or "")
    out = []
    for row in rows:
        if row and row[0] == "places":
            krew_key = str((v.get("krew") or {}).get("action") or "") == "krew_open"   # the Krew button (build 26)
            places = [p for p in row[1] if not (p[1] == "krew" and not krew_key
                                                 and (not krew_url or krew_url == panel_url))]
            row = (row[0], places) + tuple(row[2:])
        out.append(row)
    return out


def _flag(e, k) -> bool:
    return str(e.get(k, "")).strip().lower() in ("1", "true", "yes", "on")


def _default_on(e, k) -> bool:
    """Unset is on. 0 / false / no / off is off."""
    if k not in e or e.get(k) is None or str(e.get(k)).strip() == "":
        return True
    return str(e.get(k)).strip().lower() in ("1", "true", "yes", "on")


def glass_is_the_wall(env=None) -> bool:
    """On the Qt-only glass this window IS the Wall (2026-12-04, his words: "what is Open the Wall button for? Does
    nothing I see"): Open the Wall started the kit's own Tk Wall BEHIND this glass, two pictures and a second painter.
    The row is not offered there. HOUSE_WALL_MENU_OPEN_WALL=1 brings it back (the house file's name)."""
    e = os.environ if env is None else env
    return _default_on(e, "HOUSE_WALL_QT_ONLY") and not _flag(e, "HOUSE_WALL_MENU_OPEN_WALL")


ONE_BUTTON_VERBS = ("face", "agent_only")
TK_WALL_VERBS = ("wall_open", "face", "agent_only", "wall_black")     # the kit Wall's own verbs (the live file had it; the black rows need it)


def one_button_rows(rows, env=None) -> list:
    """Face only and Agent only act on the kit's Tk Wall or her small window: with the Qt glass as the Wall there is
    ONE picture and one button (the glass's own WALL chip). Dropped when HOUSE_WALL_QT_ONLY=1; HOUSE_WALL_MENU_ONE_BUTTON=0
    restores them (the house file's name; the house file also asks tile mode, 25 keeps its own rule: the rows are
    never offered on a Qt-only glass). Close Agent, Back to her desk, Exit full screen and All OS Off stay."""
    e = os.environ if env is None else env
    off = str(e.get("HOUSE_WALL_MENU_ONE_BUTTON", "1")).strip().lower() in ("0", "false", "no", "off")
    if off or not _default_on(e, "HOUSE_WALL_QT_ONLY"):
        return rows
    return [r for r in rows if not (len(r) > 2 and r[0] != "places" and r[2] in ONE_BUTTON_VERBS)]


# His words 12-04 10:54: "In Menu Face Only add (toggles Wall off) to that option. That makes the Wall toggle make
# more sense": the row says what it does to the Wall.
FACE_ONLY_LABEL = "Face only (toggles Wall off)"


def black_rows(rows, state: str) -> list:
    """The black modes' two rows (HOUSE_WALL_QT_BLACK_MODES=1). 'Face only' is offered again and acts on the glass
    (-> FACE); 'Open the Wall' only where the glass is not HOME and acts on the glass (-> HOME), never the kit's verb.
    The kit's own face / wall_open / agent_only rows are replaced, not doubled. Pure."""
    rows = [r for r in rows if r[2] not in TK_WALL_VERBS]
    extra = []
    if state != "face":
        extra.append(("item", FACE_ONLY_LABEL, "face", True, False))
    if state != "home":
        extra.append(("item", "Open the Wall", "wall_open", True, False))
    import wall_qt_glass
    if state != "black" and wall_qt_glass.wall_face_toggle_on():
        extra.append(("item", "Wall off", "wall_black", True, False))     # the top bar's WALL chip, now a row
    for i, row in enumerate(rows):
        if row[2] in ("agent_close", "agent_open"):
            return rows[:i] + extra + rows[i:]
    return rows + extra


def rows_for(view, *, fullscreen: bool, display, glass_state: str | None = None) -> list:
    """The panel's rows, in the player's order, plus the page's own window rows."""
    import crissa_wall_key as key

    v = trim_view(kit_view(view))
    rows = trim_places(key.menu_rows(key.menu_items(v, bool(fullscreen), advanced=False, display=display)), v)
    import wall_qt_glass
    black = wall_qt_glass.black_modes_on() and glass_state is not None
    if black:
        rows = black_rows(rows, glass_state)
    else:
        if glass_is_the_wall():
            rows = [r for r in rows if r[2] != "wall_open"]
        rows = one_button_rows(rows)
    extra = []
    wall = v.get("wall") or {}
    if (isinstance(wall, dict) and wall.get("closed") and wall.get("action") == "wall_open"
            and not glass_is_the_wall() and not black):
        extra.append(("item", str(wall.get("label") or "Open the Wall"), "wall_open", True, False))
    if not fullscreen and not wall_qt_glass.background_on():
        extra.append(("item", "Full screen", "fullscreen", True, False))
    if not extra:
        return rows
    for i, row in enumerate(rows):
        if row[2] in ("agent_close", "agent_open"):
            return rows[:i] + extra + rows[i:]
    return rows + extra


def apply_display(verb: str, prefs_mod, base: dict | None = None) -> dict:
    """One display row. Steps and switches go through the prefs object given here."""
    parts = str(verb or "").split(":")
    if len(parts) < 2 or parts[0] != "disp" or not parts[1]:
        raise KeyError(verb)
    key = parts[1]
    sign = parts[2] if len(parts) > 2 else ""
    if sign in ("-", "+"):
        step_name = {
            "density": "DENSITY_STEP",
            "brightness": "BRIGHT_STEP",
            "ft_size": "SIZE_STEP",
            "flourish_pct": "FLOURISH_STEP",
            "work_start": "HOUR_STEP",
            "work_end": "HOUR_STEP",
        }[key]
        step = getattr(prefs_mod, step_name)
        return prefs_mod.nudge(key, (-step if sign == "-" else step), base)
    if key == "leaves_at_end":
        return prefs_mod.toggle_leaves()
    if key == "folders":
        current = dict(prefs_mod.load() or {})
        current["folders"] = not bool(current.get("folders"))
        return prefs_mod.save(current)
    raise KeyError(key)


def panel_fit(content_h, window_w, window_h, key_x, key_y, *,
              margin=8, gap=6, floor=160) -> dict:
    """The menu panel above the key.

    Height is the rows. It stops at the top margin. scroll is true only
    when the rows are taller than the glass above the key.
    """
    W = max(1, int(window_w))
    H = max(1, int(window_h))
    margin = int(margin)
    gap = int(gap)
    content = max(0, int(content_h))
    ky = int(key_y)
    room = ky - gap - margin
    if room < 1:
        room = max(1, H - margin * 2)
    if content < 40:
        height = min(room, max(content, int(floor)))
        scroll = False
    else:
        height = content if content <= room else room
        scroll = content > room
    width = min(420, max(260, W - 32))
    x = int(key_x)
    if x + width > W - margin:
        x = max(margin, W - width - margin)
    y = ky - height - gap
    if y < margin:
        y = margin
    return {"x": x, "y": y, "w": width, "h": height, "scroll": scroll}


def fit_in_room(fit: dict, room_top: int, key_y: int, content_h: int, *, margin=8, gap=6) -> dict:
    """The menu panel stays under the top of the screen's usable area (a top bar that is showing keeps its strip):
    a panel that would start above room_top + margin starts there and gets shorter, with a scrollbar if its rows no
    longer fit. room_top 0 = as panel_fit left it."""
    top = int(room_top) + int(margin)
    if int(room_top) <= 0 or fit["y"] >= top:
        return fit
    h = max(1, int(key_y) - int(gap) - top)
    return dict(fit, y=top, h=min(fit["h"], h), scroll=fit["scroll"] or int(content_h) > h)


def _voice_plan(view: dict) -> dict:
    import crissa_wall_key as key

    vi = view.get("voice_id") or {}
    if isinstance(vi.get("name_only"), dict):
        if key.ids_proof_first_on():
            return {"kind": "proof", "title": "Voice ID", "next": "name_only"}
        return {"kind": "name_only", "title": "Voice ID"}
    if isinstance(vi.get("who"), dict):
        return {"kind": "who", "title": "Voice ID"}
    if vi and vi.get("ok") is False and not vi.get("password") and vi.get("why"):
        return {"kind": "note", "title": "Voice ID again", "lines": [str(vi["why"])]}
    if str(vi.get("routine") or "verbal") == "verbal" and key.VERBAL_KEY:
        if vi.get("ok") is False and vi.get("password"):
            return {"kind": "verbal_password", "title": "Voice ID again"}
        return {
            "kind": "post",
            "title": "Voice ID again",
            "body": key.voice_id_verbal_body(vi),
        }
    return {"kind": "voice_page", "title": "Voice ID again"}


def verb_plan(verb, view, *, fullscreen: bool = False) -> dict:
    """What one menu verb does. Pure: no window, no network."""
    import crissa_wall_key as key

    v = kit_view(view)
    verb = str(verb or "")
    plan = _plan(verb, v, fullscreen=fullscreen, key=key)
    if plan.get("kind") == "post":
        ask = key.needs_ask(v, plan.get("body"))
        if ask:
            plan = dict(plan, ask_first=ask)
    return plan


def _plan(verb: str, v: dict, *, fullscreen: bool, key) -> dict:
    import wall_qt_glass
    if verb == "wall_black" and wall_qt_glass.wall_face_toggle_on():
        return {"kind": "state", "state": "black", "title": "Wall off"}
    if wall_qt_glass.black_modes_on() and verb in ("face", "wall_open"):
        return {"kind": "state", "state": "face" if verb == "face" else "home", "title": "Face only" if verb == "face" else "Open the Wall"}
    if verb == "mic":
        on = not bool((v.get("mic") or {}).get("on"))
        return {"kind": "post", "title": "Microphone", "body": {"action": "mic", "on": on}}
    if verb == "desk":
        return {"kind": "post", "title": "Back to %s's desk" % _agent_name(), "body": {"action": "desk", "by": "the desk Wall"}}
    if verb == "face":
        return {"kind": "post", "title": "Face only", "body": {"action": "face"}}
    if verb == "wall_open":
        return {"kind": "post", "title": "Open the Wall", "body": {"action": "wall_open"}}
    if verb == "agent_open":
        return {"kind": "post", "title": "Open Agent", "body": {"action": "agent_open", "by": "the desk Wall"}}
    if verb == "agent_close":
        ag = v.get("agent") or {}
        if ag.get("closed"):
            return {"kind": "post", "title": "Open Agent", "body": {"action": "agent_open", "by": "the desk Wall"}}
        return {
            "kind": "confirm",
            "title": "Close Agent",
            "ask": str(ag.get("ask") or "Close Agent? Crissa stops listening and speaking. The picture stays."),
            "yes": "Close Agent",
            "body": {"action": "agent_close", "by": "the desk Wall"},
        }
    if verb == "agent_only":
        ao = v.get("agent_only") or {}
        return {
            "kind": "confirm",
            "title": "Agent only",
            "ask": str(ao.get("ask") or ("Agent only: the desk Wall closes and %s's face stays on top of your windows. "
                                         "Open the Wall brings that glass back." % _agent_name())),
            "yes": "Agent only",
            "body": {"action": "wall_close", "by": "the desk Wall (Agent only)"},
        }
    if verb == "stop":
        st = v.get("stop") or {}
        return {
            "kind": "confirm",
            "title": "All OS Off",
            "ask": str(st.get("ask") or "All OS Off? Everything of Crissa stops."),
            "yes": "All OS Off",
            "body": {"action": "stop", "confirm": True},
        }
    if verb == "krew" and str((v.get("krew") or {}).get("action") or "") == "krew_open":
        # THE KREW BUTTON (build 26, lib/crissa_krew_button): the player starts the board if it is down, then it opens
        return {"kind": "post_open", "title": str((v.get("krew") or {}).get("label") or "Krew"),
                "body": {"action": "krew_open", "by": "the desk Wall"}}
    if verb == "render":
        # THE RENDER PAGE (build 26, lib/crissa_render_page): opens in her page window; while it is full screen the
        # glass goes BLACK and her floating window is hidden; her one picture is the page's own box (wall_qt_render_presence)
        r = v.get("render") or {}
        if r.get("url"):
            return {"kind": "open", "url": str(r["url"]), "title": str(r.get("label") or "Render")}
        return {"kind": "note", "title": "Render", "lines": ["Render is off here."]}
    if verb in ("composer", "panel", "krew", "skin"):
        slot = trim_view(v).get(verb) or {}
        url = str(slot.get("url") or "")
        if verb == "krew" and not url:
            url = str((v.get("panel") or {}).get("url") or "")
        title = str(slot.get("label") or verb)
        if url:
            return {"kind": "open", "url": url, "title": title}
        return {"kind": "note", "title": title, "lines": ["No address for that."]}
    if verb == "phone":
        ph = v.get("phone") or {}
        pop = False
        try:
            import crissa_phone_room
            pop = bool(crissa_phone_room.popup_on())
        except Exception:  # noqa: BLE001
            pop = False
        url = str((ph.get("url") if pop else ph.get("card")) or "")
        if url:
            return {"kind": "open", "url": url, "title": "Your phone"}
        return {
            "kind": "note",
            "title": "Your phone",
            "lines": [str(ph.get("how") or ph.get("label") or "No phone module on this computer.")],
        }
    if verb == "version":
        # THE VERSION ROW (build 28): the build that runs, from the player's menu view (lib/crissa_menu.version_view, the one
        # place the browser Wall reads too); it opens the Control Panel's updates section
        vr = v.get("version") or {}
        url = str(vr.get("url") or "")
        title = str(vr.get("label") or "Version")
        if url:
            return {"kind": "open", "url": url, "title": title}
        return {"kind": "note", "title": title, "lines": ["No address for that."]}
    if verb == "connect":
        url = str((v.get("connect") or {}).get("url") or "")
        if url:
            return {"kind": "open", "url": url, "title": "Connect"}
        return {"kind": "open", "url": "", "title": "Connect", "fill": "connect"}
    if verb == "face_again":
        fa = v.get("face_again") or {}
        if fa.get("ok") is False:
            why = str(fa.get("why") or "Face photos again cannot run now.")
            if fa.get("password"):
                why += " The login password is on the desk key."
            return {"kind": "note", "title": "Face photos again", "lines": [why]}
        return {"kind": "post", "title": "Face photos again", "body": {"action": "face_again", "by": "the desk Wall"}}
    if verb == "voice_id":
        return _voice_plan(v)
    if verb == "add_visitor":
        vs = v.get("visitors") or {}
        if vs.get("ok") is False and vs.get("why"):
            return {"kind": "note", "title": "Add a visitor", "lines": [str(vs["why"])]}
        return {"kind": "name", "title": "Add a visitor", "purpose": "visitor"}
    if verb == "visitors":
        return {"kind": "visitors", "title": "Visitors"}
    if verb == "guests":
        gv = v.get("guests") or {}
        if gv.get("ok") is False and gv.get("why"):
            return {"kind": "note", "title": "Edit guest list", "lines": [str(gv["why"])]}
        return {"kind": "proof", "title": "Edit guest list", "next": "guests"}
    if verb == "lip_sync":
        if not v.get("lip_sync"):
            return {"kind": "note", "title": "Lip sync", "lines": ["Lip sync is not on this menu."]}
        return {"kind": "lip", "title": "Lip sync"}
    if verb == "security":
        return {"kind": "security", "title": "Security"}
    if verb == "look":
        return {"kind": "look", "title": "Agent Look"}
    if verb == "help":
        lines = list((v.get("help") or {}).get("lines") or []) or list(key.HOUSE_HELP)
        return {"kind": "note", "title": "Help", "lines": [str(x) for x in lines]}
    if verb == "advanced":
        return {"kind": "note", "title": "Display", "lines": ["The corner dials are the display settings."]}
    if verb.startswith("disp:"):
        return {"kind": "display", "verb": verb}
    if verb == "fullscreen":
        return {"kind": "window"}
    if verb in ("na", ""):
        return {"kind": "ignore"}
    return {"kind": "note", "title": "Menu", "lines": ["That item is not on this menu."]}


class MenuHost:
    """Qt children of the glass. Constructed on the window thread."""

    def __init__(self, win, ui, feed: str, log, open_url):
        from PySide6.QtCore import QEvent, QObject, Qt, QTimer
        from PySide6.QtGui import QColor, QPalette
        from PySide6.QtWidgets import QFrame, QPushButton, QScrollArea, QVBoxLayout, QWidget

        import crissa_wall_key as key

        self.win = win
        self.ui = ui
        self.feed = str(feed or "").rstrip("/")
        self.log = log
        self.open_url = open_url
        self.view: dict = {}
        self.open = False
        self.page = ""
        self.proof = ""
        self.lip: dict = {}
        self.wa = None
        self.wa_at = 0.0
        self._Qt = Qt

        self.key = QPushButton(key.KEY_TEXT, win)
        self.key.setObjectName("qtMenuKey")
        self.key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.key.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.key.setToolTip(
            "Menu: the places, microphone, Agent only, your phone, Security, "
            "Connect, Voice ID, Help, All OS Off"
        )
        self.key.setStyleSheet(
            "QPushButton { color: %s; background: %s; border: 1px solid %s; "
            "padding: 5px 13px; font-family: 'DejaVu Sans Mono'; font-size: 9pt; }"
            "QPushButton:hover { color: %s; background: %s; }"
            % (key.KEY_FG, key.KEY_BG, key.KEY_BD, key.KEY_FG_HOVER, key.KEY_BG_HOVER)
        )
        self.key.clicked.connect(self.on_key)

        import wall_qt_glass
        self.floating = wall_qt_glass.float_on()
        self.panel = QWidget(None if self.floating else win)
        self._float_once = bool(self.floating and wall_qt_glass.float_once_on())
        if self._float_once:
            wall_qt_glass.make_float(self.panel, focus=True)   # item j: made ONCE, focus-capable; never re-flagged
        elif self.floating:
            wall_qt_glass.make_float(self.panel)     # the opened menu is above everything; focus only for a typed field
        self.panel.setObjectName("qtMenu")
        self.panel.setAutoFillBackground(True)
        pal = self.panel.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(key.GROUND2))
        self.panel.setPalette(pal)
        self.panel.setStyleSheet(
            "QWidget#qtMenu { background: %s; border: 1px solid %s; }"
            "QLabel { color: %s; background: transparent; font-family: 'DejaVu Sans Mono'; font-size: 10pt; }"
            "QPushButton { color: %s; background: transparent; border: none; text-align: left; "
            "padding: 7px 14px; font-family: 'DejaVu Sans Mono'; font-size: 10pt; }"
            "QPushButton:hover { background: %s; color: %s; }"
            "QPushButton:disabled { color: %s; }"
            "QLineEdit { color: %s; background: %s; border: 1px solid %s; padding: 4px 8px; "
            "font-family: 'DejaVu Sans Mono'; font-size: 10pt; }"
            % (key.GROUND2, key.HAIR, key.INK2, key.INK2, key.HAIR, key.INK, key.INK3,
               key.INK, key.GROUND, key.HAIR)
        )
        self.scroll = QScrollArea(self.panel)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inner = QWidget()
        self.lay = QVBoxLayout(self.inner)
        self.lay.setContentsMargins(0, 6, 0, 6)
        self.lay.setSpacing(0)
        self.scroll.setWidget(self.inner)
        self.inner.setAutoFillBackground(True)
        self.inner.setPalette(pal)
        self.scroll.viewport().setAutoFillBackground(True)
        self.scroll.viewport().setPalette(pal)

        class _PressEater(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Type.MouseButtonPress:
                    return True
                return super().eventFilter(obj, ev)

        self._eater = _PressEater(self.panel)
        for widget in (self.panel, self.inner, self.scroll.viewport()):
            widget.installEventFilter(self._eater)
        outer = QVBoxLayout(self.panel)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.addWidget(self.scroll)
        self.panel.hide()
        self._idle_at = 0.0
        self._typing = False
        if self.floating:
            from PySide6.QtGui import QKeySequence, QShortcut
            self._esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.panel)
            self._esc.setContext(Qt.ShortcutContext.WindowShortcut)
            self._esc.activated.connect(self.close)

        self.timer = QTimer(self.key)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.sync)
        self.timer.start()
        self.sync()

    def bind(self) -> None:
        prev = self.win.handlers.get("click")
        esc = self.win.handlers.get("escape")

        def click(x, y, ts):
            if self.open:
                self.close()
                return
            if prev:
                prev(x, y, ts)

        def escape():
            if self.open:
                self.close()
                return
            if esc:
                esc()

        self.win.handlers["click"] = click
        self.win.handlers["escape"] = escape

    def on_key(self) -> None:
        if self.open:
            self.close()
        else:
            self.open_menu()

    def open_menu(self) -> None:
        import time
        self._idle_at = time.time()
        self.open = True
        self.panel.show()
        self.panel.raise_()
        self.key.raise_()
        if getattr(self, "_float_once", False):
            import wall_qt_glass
            wall_qt_glass.front(self.panel)          # his click on the key: the panel is stacked above his window
        self._show_main()
        self._refresh()

    def close(self) -> None:
        if self.open and os.environ.get("CRISSA_POPUP_CLOSE_TRACE", "0") != "0":     # the Tk key's probe, on this glass too
            import traceback as _tb
            self.log(("qt glass: menu closed on page %r by %s" % (self.page, " <- ".join(
                "%s:%d" % (f.name, f.lineno) for f in _tb.extract_stack()[-8:-1][::-1])))[:300])
        self.open = False
        self.page = ""
        self._typing = False
        self.panel.hide()
        self._keys(False)
        self.sync()

    def panel_open(self) -> bool:
        return bool(self.open)

    def sync(self) -> None:
        show = self.open or bool(self.ui.showing())
        self.key.setVisible(show)
        if show:
            self._place_key()
        if self.open:
            self._place_panel()
            self.panel.raise_()
            self.key.raise_()
            if self.floating:
                self._idle_check()
        self._say_sync()

    def _say_sync(self) -> None:
        """The say bar (lib/wall_qt_say.py, HOUSE_WALL_QT_SAY_BAR): built on the first sync, kept up by this one."""
        say = getattr(self, "say", False)
        if say is False:
            try:
                import wall_qt_say
                say = wall_qt_say.attach(self, self.feed, self.log)
            except Exception as e:  # noqa: BLE001  the glass goes on without it
                self.log(("qt glass: the say bar did not come up (%s: %s)" % (type(e).__name__, e))[:200])
                say = None
            self.say = say
        if say is not None:
            try:
                say.sync()
            except Exception as e:  # noqa: BLE001  one fault: the bar goes away whole, never left up on its own
                self.log(("qt glass: say bar: %s: %s" % (type(e).__name__, e))[:200])
                self.say = None
                import wall_qt_say
                wall_qt_say.discard(say)

    def _idle_check(self) -> None:
        import time
        try:
            # item j: the panel is active whenever it is open, so only the pointer counts as use (a field keeps it open by _typing)
            over = bool(self.panel.underMouse() or (self.panel.isActiveWindow() and not getattr(self, "_float_once", False)))
        except Exception:  # noqa: BLE001
            over = False
        if idle_should_close(self.page, time.time() - self._idle_at, close_idle_s(),
                             self._typing, over):
            self.log("qt glass: the floating menu closed after %.0f s idle" % close_idle_s())
            self.close()
        elif over:
            self._idle_at = time.time()

    def _place_key(self) -> None:
        import time
        import crissa_wall_key as key

        W, H = int(self.win.W), int(self.win.H)
        now = time.time()
        if self.wa is None or now - self.wa_at > key.WORKAREA_S:
            try:
                self.wa = key.workarea(W, H)
            except Exception:  # noqa: BLE001
                self.wa = (0, 0, W, H)
            self.wa_at = now
        hint = self.key.sizeHint()
        kw = max(self.key.width(), hint.width(), 96)
        kh = max(hint.height(), 28)
        x, y = key.key_place(self.wa or (0, 0, W, H), kw, kh, W, H)
        self.key.setGeometry(int(x), int(y), int(kw), int(kh))
        self.key.raise_()

    def _row_height(self) -> int:
        """The rows, the outer margin, and the border. A short count leaves a scrollbar."""
        try:
            self.lay.invalidate()
            self.lay.activate()
            return int(self.lay.sizeHint().height()) + 4
        except Exception:  # noqa: BLE001
            return 0

    def _place_panel(self) -> None:
        W, H = int(self.win.W), int(self.win.H)
        ch = self._row_height()
        fit = panel_fit(ch, W, H, self.key.x(), self.key.y())
        if self.floating:
            try:
                import wall_qt_black
                if wall_qt_black.get_room() is not None:
                    fit = fit_in_room(fit, wall_qt_black.room(W, H)[1], self.key.y(), ch)
            except Exception:  # noqa: BLE001
                pass
        policy = (
            self._Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if not fit["scroll"]
            else self._Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.scroll.setVerticalScrollBarPolicy(policy)
        self.panel.setGeometry(fit["x"], fit["y"], fit["w"], fit["h"])

    def _keys(self, on: bool, edit=None) -> None:
        self._typing = bool(on)
        if getattr(self, "_float_once", False):
            # item j: no flags change on a shown window; the field takes the keyboard on the page his click opened
            if on and self.panel.isVisible():
                import wall_qt_glass
                wall_qt_glass.front(self.panel)
                if edit is not None:
                    edit.setFocus()
            return
        if self.floating:
            # the floating panel takes the keyboard only while a field is typed in; the glass never does
            import wall_qt_glass
            vis = self.panel.isVisible()
            wall_qt_glass.make_float(self.panel, focus=bool(on))
            if vis:
                self.panel.show()
                if on:
                    self.panel.activateWindow()
            if on and edit is not None:
                edit.setFocus()
            return
        fs = bool(self.win.isFullScreen())
        try:
            self.win.set_focusable(bool(on))
        except Exception:  # noqa: BLE001
            return
        if fs and not self.win.isFullScreen():
            self.win.showFullScreen()
        elif not self.win.isVisible():
            self.win.show()
        if on and edit is not None:
            edit.setFocus()

    def _refresh(self) -> None:
        def run():
            import crissa_wall_key as key
            got = key._get(self.feed)
            if setup_cancel_on() and isinstance(got, dict):
                got["setup_run"] = fetch_setup_run(self.feed)
            return got

        def back(got):
            if not self.open:
                return
            if got.get("ok") is False and got.get("error") and len(got) <= 2:
                if self.page == "main" and not self.view:
                    self._show_note("Menu", [str(got.get("error"))])
                return
            self.view = got
            if isinstance(got.get("lip_sync"), dict):
                self.lip = dict(got["lip_sync"])
            if self.page == "main":
                self._show_main()

        self._worker(run, back)

    def _worker(self, fn, back) -> None:
        asked = getattr(self, "_nav_n", 0)       # his clicks so far: an answer that lands after a later click is late

        def run():
            try:
                got = fn()
            except Exception as e:  # noqa: BLE001
                got = {"ok": False, "error": "the player did not answer (%s)" % type(e).__name__}
            if not isinstance(got, dict):
                got = {"ok": False, "error": "the player did not answer"}

            def land(g=got):
                self._late = getattr(self, "_nav_n", 0) != asked
                try:
                    back(g)
                finally:
                    self._late = False
            self.win.call_soon(land)

        threading.Thread(target=run, daemon=True).start()

    def _late_ask(self, title: str, late: str, in_place: bool = False):
        """The view skipped the ask: if no answer comes in ASK_LATE_S, show it while the player is awaited. Returns cancel() or None."""
        if not late:
            return None
        import crissa_home
        show = (lambda t: self._say(title, t)) if in_place else (lambda t: self._deliver(title, [t]))   # a v2 switch row: a line in place
        return crissa_home.late_ask(lambda t: self.win.call_soon(lambda: show(t)), late)

    def _post(self, body: dict, title: str, *, preface: str = "", ok_note: str = "", late: str = "") -> None:
        def run():
            import crissa_wall_key as key
            cancel = self._late_ask(title, late)
            try:
                return key._post(self.feed, body)
            finally:
                if cancel is not None:
                    cancel()

        def back(got):
            lines = []
            if preface:
                lines.append(preface)
            if got.get("ok"):
                lines.append(str(got.get("note") or ok_note or "Done."))
            else:
                lines.append(str(got.get("error") or got.get("why") or "The player did not take that."))
            self._deliver(title, lines)
            if got.get("ok"):
                self._refresh()

        self._worker(run, back)

    def _post_open(self, plan: dict) -> None:
        """POST the plan's body to the menu route, then open the page it answers with (the Krew button)."""
        title = str(plan.get("title") or "Menu")

        def run():
            import crissa_wall_key as key
            return key._post(self.feed, dict(plan.get("body") or {}), timeout=45.0)   # a start waits up to 20 s

        def back(got):
            got = got if isinstance(got, dict) else {}
            if got.get("ok") and got.get("url"):
                self._open({"kind": "open", "url": str(got["url"]), "title": title})
            elif got.get("ok") and isinstance(got.get("choose"), list) and got["choose"]:
                self._show_boards(title, got["choose"], str(got.get("note") or ""))      # more than one plug-in board: pick one
            else:
                self._deliver(title, [str(got.get("error") or got.get("why") or "The player did not take that.")])

        self._worker(run, back)

    def _show_boards(self, title: str, boards: list, note: str = "") -> None:
        """The plug-in boards the player listed (the menu's krew_open answered `choose`): one row each with the plug-in's own
        title; a row posts that board's id and opens its page. Back returns to the menu."""
        self.page = "boards"
        self._keys(False)
        self._clear()
        self._label(note or title, emph=True)
        for b in boards:
            if not isinstance(b, dict) or not b.get("id"):
                continue
            self._row(str(b.get("name") or b["id"]), lambda i=str(b["id"]): self._post_open(
                {"title": title, "body": {"action": "krew_open", "board": i, "by": "the desk Wall"}}))
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _deliver(self, title: str, lines: list) -> None:
        late = bool(self.open and getattr(self, "_late", False))
        if not self.open or late:
            # closed, or he has opened another page since he asked (Help after Render: the answer "Opening that page."
            # was drawn over it): the log, and on the new panel one line in the header, never a page over his page
            text = lines[-1] if lines else title
            self.log("qt glass: menu %s%s" % (str(text)[:160], " (late: not drawn over page %r)" % self.page if late else ""))
            if late and callable(getattr(self, "_say", None)):
                self._say(title, str(text))
                self._title_set()
            return
        self._show_note(title, lines)

    def choose(self, verb: str) -> None:
        if not verb or verb == "na":
            return
        self._nav_n = getattr(self, "_nav_n", 0) + 1
        plan = verb_plan(verb, self.view, fullscreen=bool(self.win.isFullScreen()))
        self._run(plan)

    def _run(self, plan: dict) -> None:
        kind = plan.get("kind")
        if kind == "ignore":
            return
        if kind == "state":
            black = getattr(self.ui, "black", None)
            self.close()
            if black is not None:
                black.press(plan["state"])
        elif kind == "post":
            self._send(plan)
        elif kind == "post_open":
            self._post_open(plan)
        elif kind == "confirm":
            self._show_confirm(plan)
        elif kind == "open":
            self._open(plan)
        elif kind == "note":
            self._show_note(plan.get("title") or "Menu", list(plan.get("lines") or []))
        elif kind == "display":
            self._display_step(str(plan.get("verb") or ""))
        elif kind == "window":
            if self.win.isFullScreen():
                self.win.showNormal()
            else:
                self.win.showFullScreen()
            self.close()
        elif kind == "security":
            self._show_security()
        elif kind == "lip":
            self.lip = dict((self.view.get("lip_sync") or {}) or self.lip)
            self._show_lip()
        elif kind == "name_only":
            self._show_name_only()
        elif kind == "who":
            self._show_who()
        elif kind == "verbal_password":
            self._show_verbal_password()
        elif kind == "voice_page":
            import crissa_wall_key as key
            self._open({"title": "Voice ID again", "url": key.voice_id_page(self.feed)})
        elif kind == "name":
            self._show_visitor_name()
        elif kind == "visitors":
            self._show_visitors()
        elif kind == "guests":
            self._show_guests()
        elif kind == "look":
            self._show_look()
        elif kind == "proof":
            self._proof(str(plan.get("next") or ""), str(plan.get("title") or "Menu"))
        else:
            self._show_note("Menu", ["That item is not on this menu."])

    def _send(self, plan: dict) -> None:
        import crissa_wall_key as key

        body = dict(plan.get("body") or {})
        title = str(plan.get("title") or "Menu")
        ask = str(plan.get("ask_first") or "") or key.needs_ask(self.view, body)
        if ask:
            self._show_note(title, [ask])
        import crissa_home
        late = "" if ask or not key.ask_gated(self.view, body) else \
            crissa_home.late_ask_applies((self.view or {}).get("security"))
        self._post(body, title, preface=ask, ok_note=str(plan.get("ok_note") or ""), late=late)

    def _open(self, plan: dict) -> None:
        url = str(plan.get("url") or "")
        title = str(plan.get("title") or "Menu")
        if not url and plan.get("fill") == "connect" and self.feed:
            url = self.feed + "/connect"
        if not url:
            self._show_note(title, ["No address for that."])
            return

        def run():
            try:
                return {"ok": bool(self.open_url(url))}
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "error": type(e).__name__}

        def back(got):
            if got.get("ok"):
                self._deliver(title, ["Opening that page."])
            else:
                self._deliver(title, [str(got.get("error") or "That page did not open.")])

        self._show_note(title, ["Opening that page."])
        self._worker(run, back)

    def _display_step(self, verb: str) -> None:
        import house_wall_prefs as prefs
        import crissa_home

        try:
            base = None if crissa_home.is_house() else prefs.load()
            out = apply_display(verb, prefs, base)
        except Exception as e:  # noqa: BLE001
            self._show_note("Display", ["%s" % type(e).__name__])
            return
        parts = verb.split(":")
        key = parts[1] if len(parts) > 1 else ""
        if key in ("density", "brightness", "ft_size") and isinstance(out, dict) and key in out:
            import wall_qt_glass as qt
            qt.post_glass({key: out[key]})
        if key == "folders" and isinstance(out, dict):
            self.log("qt glass: folders %s" % ("shown" if out.get("folders") else "hidden"))
            folders_apply(self.win, bool(out.get("folders")), self.log)
        if key == "leaves_at_end" and isinstance(out, dict):
            self.log("qt glass: leaves at end of day %s" % ("on" if out.get("leaves_at_end") else "off"))
        self._show_main()

    def _proof(self, nxt: str, title: str) -> None:
        def run():
            import crissa_wall_key as key
            return key._post(self.feed, {"action": "ids_proof", "by": "desk wall"})

        def back(got):
            if not self.open:
                return
            if got.get("ok"):
                self.proof = str(got.get("proof") or "")
                self._after_proof(nxt)
            elif got.get("password"):
                self._show_proof_password(nxt, title, str(got.get("why") or ""))
            else:
                self._show_note(title, [str(got.get("why") or got.get("error") or "That did not pass.")])

        self._show_note(title, ["One moment."])
        self._worker(run, back)

    def _after_proof(self, nxt: str) -> None:
        if nxt == "name_only":
            self._show_name_only()
        elif nxt == "guests":
            self._show_guests()
        else:
            self._show_main()

    def _show_main(self) -> None:
        self.page = "main"
        self._keys(False)
        self._clear()
        try:
            import house_wall_prefs as prefs
            display = prefs.load()
        except Exception:  # noqa: BLE001
            display = None
        rows = rows_for(self.view, fullscreen=bool(self.win.isFullScreen()), display=display,
                        glass_state=getattr(self.ui, "state", "home"))
        for kind, label, verb, enabled, on in rows:
            if kind == "sep":
                self._sep()
            elif kind == "note":
                self._label(label)
            elif kind == "places":
                self._places(label)
            elif kind == "dial":
                self._dial(label, verb, enabled)
            elif kind == "toggle":
                self._row(label, lambda v=verb: self.choose(v), enabled=enabled)
            else:
                self._row(label, lambda v=verb: self.choose(v), enabled=enabled, on=on)
        self.lay.addStretch(1)
        self._finish()

    def _show_note(self, title: str, lines: list) -> None:
        self.page = "note"
        self._keys(False)
        self._clear()
        self._label(str(title), emph=True)
        for line in lines:
            self._label(str(line))
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _show_confirm(self, plan: dict) -> None:
        self.page = "confirm"
        self._keys(False)
        self._clear()
        self._label(str(plan.get("title") or "Menu"), emph=True)
        self._label(str(plan.get("ask") or ""))
        self._row("Cancel", self._show_main)
        yes = str(plan.get("yes") or "Yes")
        self._row(yes, lambda p=plan: self._send(p))
        self.lay.addStretch(1)
        self._finish()

    def _show_security(self) -> None:
        import crissa_wall_key as key

        self.page = "security"
        self._keys(False)
        self._clear()
        sec = self.view.get("security") or {}
        self._label("Security", emph=True)
        for line in key.security_lines(sec):
            self._label(line)
        if sec.get("note"):
            self._label(str(sec["note"]))
        modes = list(sec.get("modes") or [])
        for mode in reversed(modes):
            name = str(mode.get("mode") or "")
            label = str(mode.get("label") or name) + ("  (now)" if mode.get("on") else "")
            need = bool(mode.get("password"))
            self._row(label, lambda n=name, pw=need: self._security_choose(n, pw))
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _security_choose(self, mode: str, need_password: bool) -> None:
        if need_password:
            self._show_secret(
                "Security",
                ["The login password holds this until you lower it."],
                lambda secret: self._send({
                    "kind": "post",
                    "title": "Security",
                    "body": {"action": "security", "mode": mode, "password": secret, "by": "the desk Wall"},
                }),
                password=True,      # 12-19 his fault: without it no password box was drawn and Begin did nothing
            )
            return
        self._send({
            "kind": "post",
            "title": "Security",
            "body": {"action": "security", "mode": mode, "by": "the desk Wall"},
        })

    def _show_lip(self, note: str = "") -> None:
        self.page = "lip"
        self._keys(False)
        self._clear()
        ls = self.lip or {}
        self._label("Lip sync", emph=True)
        self._label("Now: %s" % (ls.get("value") or "0"))
        lo, hi = ls.get("min_halves"), ls.get("max_halves")
        try:
            halves = int(ls.get("halves") or 0)
        except (TypeError, ValueError):
            halves = 0
        minus_ok = not (lo is not None and halves <= int(lo))
        plus_ok = not (hi is not None and halves >= int(hi))
        self._pair(
            ("−  later", lambda: self._lip_send({"step": -1}), minus_ok),
            ("+  earlier", lambda: self._lip_send({"step": 1}), plus_ok),
        )
        if ls.get("range"):
            self._label(str(ls.get("range")))
        if ls.get("how"):
            self._label(str(ls.get("how")))
        self._sep()
        self._row("Say a test line", self._lip_test)
        self._row("Back to 0", lambda: self._lip_send({"reset": True}))
        if note:
            self._label(note)
        self._sep()
        self._row("Done", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _lip_send(self, body: dict) -> None:
        def run():
            import crissa_wall_key as key
            return key._post(self.feed, dict(body, action="lip_sync"))

        def back(got):
            if isinstance(got.get("lip_sync"), dict) and got["lip_sync"]:
                self.lip = dict(got["lip_sync"])
            text = str(got.get("note") or ("" if got.get("ok") else got.get("error") or ""))
            if self.open:
                self._show_lip(text)

        self._worker(run, back)

    def _lip_test(self) -> None:
        def run():
            import crissa_wall_key as key
            text = str((self.lip or {}).get("test_line") or "Watch my lips meet on every p, b and m.")
            return key._speak(self.feed, text)

        def back(got):
            if self.open:
                self._show_lip("Saying the test line." if got.get("ok") else str(got.get("error") or "%s could not say it." % _agent_name()))

        self._worker(run, back)

    def _show_name_only(self) -> None:
        import crissa_wall_key as key

        vi = self.view.get("voice_id") or {}
        no = vi.get("name_only") or {}
        lines = [str(no.get("help") or no.get("ask") or "Voice ID")]
        if no.get("password"):
            lines.append(key.PERSON_PW)
        self._show_secret(
            str(no.get("ask") or "Voice ID"),
            lines,
            lambda name, secret="": self._name_only_send(name, secret, False),
            password=bool(no.get("password")),
            named=True,
        )

    def _name_only_send(self, name: str, secret: str, again: bool) -> None:
        import crissa_wall_key as key

        body = key.name_only_body(name, secret, again, self.proof)

        def run():
            return key._post(self.feed, body)

        def back(got):
            if not self.open:
                return
            if got.get("ask_again"):
                self._show_confirm({
                    "title": "Voice ID",
                    "ask": "%s already exists. Redo?" % name,
                    "yes": "Redo",
                    "body": key.name_only_body(name, secret, True, self.proof),
                })
            elif got.get("ok"):
                self._deliver("Voice ID", [str(got.get("note") or "Done.")])
            else:
                self._deliver("Voice ID", [str(got.get("error") or got.get("why") or "Voice ID did not start.")])

        self._worker(run, back)

    def _show_who(self) -> None:
        vi = self.view.get("voice_id") or {}
        who = vi.get("who") or {}
        self.page = "who"
        self._keys(False)
        self._clear()
        self._label("Voice ID", emph=True)
        self._label(str(who.get("ask") or "Is this you, or someone new?"))
        me = who.get("me") or {}
        new = who.get("new") or {}
        self._row(str(new.get("label") or "Someone new"), self._who_new)
        self._row(str(me.get("label") or "It's me"), self._who_me)
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _edit_me(self) -> None:
        body = me_page_body(self.view, self.proof)
        if body is None:
            self._who_me(spoken=True)
            return
        self._send({"kind": "post", "title": "Your page", "body": body,
                    "ok_note": "Your page is open in Crissa's window. Pick what to change there; nothing starts until you do."})

    def _who_me(self, spoken: bool = False) -> None:
        import crissa_wall_key as key

        if not spoken and edit_me_page_on():
            self._edit_me()
            return
        vi = self.view.get("voice_id") or {}
        me = (vi.get("who") or {}).get("me") or {}
        if me.get("ok") is False and not me.get("password") and me.get("why"):
            self._show_note("Voice ID", [str(me["why"])])
            return
        if str(vi.get("routine") or "verbal") == "verbal" and key.VERBAL_KEY:
            if me.get("ok") is False and me.get("password"):
                self._show_verbal_password()
            else:
                self._send({"kind": "post", "title": "Voice ID", "body": key.voice_id_verbal_body(vi)})
            return
        self._open({"title": "Voice ID", "url": key.voice_id_page(self.feed)})

    def _who_new(self) -> None:
        import crissa_wall_key as key

        new = ((self.view.get("voice_id") or {}).get("who") or {}).get("new") or {}
        if not new.get("ok", True) and new.get("why"):
            self._show_note("Add a person", [str(new["why"])])
            return
        lines = list(key.PERSON_ASK)
        if new.get("password"):
            lines.append(key.PERSON_PW)

        def go(name, secret=""):
            body = {"action": "voice_id", "who": "new", "name": name, "by": "the desk Wall"}
            if secret:
                body["password"] = secret
            self._send({
                "kind": "post",
                "title": "Add a person",
                "ok_note": "Adding %s." % name,
                "body": body,
            })

        self._show_secret("Add a person", lines, go, password=bool(new.get("password")), named=True)

    def _show_verbal_password(self) -> None:
        import crissa_wall_key as key

        vi = self.view.get("voice_id") or {}
        self._show_secret(
            "Voice ID again",
            ["Voice ID again needs this computer's login password first."],
            lambda secret: self._send({
                "kind": "post",
                "title": "Voice ID again",
                "body": key.voice_id_verbal_body(vi, secret),
            }),
            password=True,
            named=False,
        )

    def _show_visitor_name(self) -> None:
        import crissa_wall_key as key

        def go(name, _secret=""):
            self._send({
                "kind": "post",
                "title": "Add a visitor",
                "ok_note": "Adding %s." % name,
                "body": {"action": "add_visitor", "name": name, "by": "the desk Wall"},
            })

        self._show_secret("Add a visitor", list(key.VISITOR_ASK), go, named=True)

    def _show_visitors(self) -> None:
        import crissa_wall_key as key

        rows = list((self.view.get("visitors") or {}).get("list") or [])
        self.page = "visitors"
        self._keys(False)
        self._clear()
        self._label("Visitors", emph=True)
        for line in key.visitor_lines(rows):
            self._label(line)
        for row in rows:
            who = str(row.get("display") or row.get("person_id") or "")
            self._row("Remove %s" % who, lambda r=row: self._confirm_remove(r, "Visitors"))
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _show_guests(self) -> None:
        import crissa_wall_key as key

        gv = self.view.get("guests") or {}
        rows = list(gv.get("list") or [])
        self.page = "guests"
        self._keys(False)
        self._clear()
        self._label("Edit guest list", emph=True)
        me = gv.get("user") or {}
        if me.get("label") and self.view.get("voice_id"):
            # EDIT OFFERS THE USER (12-05, his words: "Makes no sense I had to Add me to edit me. Edit should get me to my
            # edit"): his own row first, to the same screen Add > It's me reaches. The kit names him (guests.user).
            self._row(str(me["label"]), self._edit_me if edit_me_page_on() else self._who_me)
        for line in key.guest_lines(gv):
            self._label(line)
        for row in rows:
            who = str(row.get("display") or row.get("person_id") or "")
            self._row("%s" % who, lambda r=row: self._show_one_guest(r))
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _show_one_guest(self, row: dict) -> None:
        gv = self.view.get("guests") or {}
        who = str(row.get("display") or row.get("person_id") or "")
        self.page = "guest"
        self._keys(False)
        self._clear()
        self._label(who, emph=True)
        self._row("Remove", lambda: self._confirm_remove(row, "Edit guest list", proof=self.proof))
        if gv.get("user_access"):
            level = "guest" if str(row.get("access") or "guest") == "user" else "user"
            label = str(((gv.get("access") or {}).get(level) or {}).get("label") or level)
            self._row(label, lambda lv=level: self._send({
                "kind": "post",
                "title": "Edit guest list",
                "body": {
                    "action": "guest_access",
                    "person_id": row.get("person_id"),
                    "access": lv,
                    "proof": self.proof,
                    "by": "the desk Wall",
                },
            }))
        self._row("Redo", lambda: self._send({
            "kind": "post",
            "title": "Edit guest list",
            "ok_note": "%s's page is open." % who,
            "body": {
                "action": "voice_id",
                "who": "name",
                "name": who,
                "again": True,
                "proof": self.proof,
                "by": "the desk Wall",
            },
        }))
        self._row("Back", self._show_guests)
        self.lay.addStretch(1)
        self._finish()

    def _confirm_remove(self, row: dict, title: str, proof: str = "") -> None:
        who = str(row.get("display") or row.get("person_id") or "")
        body = {
            "action": "visitor_remove",
            "person_id": row.get("person_id"),
            "by": "the desk Wall",
        }
        if proof:
            body["proof"] = proof
        self._show_confirm({
            "title": "Remove %s" % who,
            "ask": "Remove %s? Their voice prints and photos are deleted from this computer." % who,
            "yes": "Remove",
            "ok_note": "%s is forgotten." % who,
            "body": body,
        })

    def _show_look(self) -> None:
        import crissa_wall_key as key

        lk = self.view.get("look") or {}
        self.page = "look"
        self._keys(False)
        self._clear()
        self._label(str(lk.get("label") or "Agent Look"), emph=True)
        for line in key.look_lines(lk):
            self._label(line)
        more = str(lk.get("more") or "")
        if more:
            self._row("More in the Control Panel", lambda u=more: self._open({"title": "Agent Look", "url": u}))
        for look in lk.get("looks") or []:
            if look.get("on"):
                continue
            name = str(look.get("key") or "")
            label = str(look.get("title") or name)
            self._row(label, lambda k=name: self._send({
                "kind": "post",
                "title": "Agent Look",
                "body": {"action": "look", "key": k, "by": "the desk Wall"},
            }))
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _show_secret(self, title, lines, go, password: bool = False, named: bool = False) -> None:
        from PySide6.QtWidgets import QLineEdit

        self.page = "secret"
        self._clear()
        self._label(str(title), emph=True)
        for line in lines:
            if str(line).strip():
                self._label(str(line))
        name_edit = None
        if named:
            name_edit = QLineEdit()
            name_edit.setPlaceholderText("Name")
            self.lay.addWidget(name_edit)
        secret_edit = None
        if password:
            secret_edit = QLineEdit()
            secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
            secret_edit.setPlaceholderText("Password")
            self.lay.addWidget(secret_edit)
        focus = name_edit or secret_edit
        self._keys(True, focus)

        def submit():
            name = name_edit.text().strip() if name_edit is not None else ""
            secret = secret_edit.text() if secret_edit is not None else ""
            if named and not name:
                self._show_note(str(title), ["A name is needed."])
                return
            if password and not named:
                go(secret)
            else:
                go(name, secret)

        self._row("Begin", submit)
        self._row("Back", self._show_main)
        self.lay.addStretch(1)
        self._finish()

    def _show_proof_password(self, nxt: str, title: str, why: str) -> None:
        lines = [why] if why else []
        lines.append("Type this computer's login password to go on.")

        def go(secret):
            def run():
                import crissa_wall_key as key
                return key._post(self.feed, {"action": "ids_proof", "by": "desk wall", "password": secret})

            def back(got):
                if got.get("ok"):
                    self.proof = str(got.get("proof") or "")
                    self._after_proof(nxt)
                else:
                    self._show_note(title, [str(got.get("why") or got.get("error") or "That password was not taken.")])

            self._worker(run, back)

        self._show_secret(title, lines, go, password=True, named=False)

    def _clear(self) -> None:
        while self.lay.count():
            item = self.lay.takeAt(0)
            widget = item.widget()
            sub = item.layout()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            elif sub is not None:
                self._clear_layout(sub)
        if self.floating:
            import time
            self._idle_at = time.time()
            self.lay.addWidget(self._mk("\u2715  Close menu", self.close, True, False))

    def _clear_layout(self, lay) -> None:
        while lay.count():
            item = lay.takeAt(0)
            widget = item.widget()
            sub = item.layout()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            elif sub is not None:
                self._clear_layout(sub)

    def _label(self, text: str, emph: bool = False) -> None:
        from PySide6.QtWidgets import QLabel
        import crissa_wall_key as key

        lab = QLabel(str(text))
        lab.setWordWrap(True)
        if emph:
            lab.setStyleSheet("color: %s; font-family: 'DejaVu Sans Mono'; font-size: 11pt;" % key.INK)
        if getattr(self, "_eater", None) is not None:
            lab.installEventFilter(self._eater)
        self.lay.addWidget(lab)

    def _sep(self) -> None:
        from PySide6.QtWidgets import QFrame

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #242A37; background: #242A37; max-height: 1px;")
        self.lay.addWidget(line)

    def _mk(self, text: str, slot, enabled: bool = True, on: bool = False):
        from PySide6.QtWidgets import QPushButton
        import crissa_wall_key as key

        btn = QPushButton(str(text))
        btn.setEnabled(bool(enabled))
        btn.setFocusPolicy(self._Qt.FocusPolicy.NoFocus)
        btn.setCursor(self._Qt.CursorShape.PointingHandCursor if enabled else self._Qt.CursorShape.ArrowCursor)
        if on:
            btn.setStyleSheet("color: %s; text-align: left; padding: 7px 14px;" % key.SAGE)
        if enabled:
            # clicked(bool) hands its `checked` flag to the slot. A row's slot is a lambda with a
            # default (`lambda v=verb: ...`), so the flag landed in `v` (False) and choose() returned
            # at once: no menu row did anything. Drop the flag here, for every row.
            btn.clicked.connect(lambda _checked=False, _slot=slot: _slot())
        return btn

    def _row(self, text: str, slot, enabled: bool = True, on: bool = False) -> None:
        self.lay.addWidget(self._mk(text, slot, enabled, on))

    def _places(self, places) -> None:
        from PySide6.QtWidgets import QHBoxLayout, QWidget

        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 0, 8, 0)
        for label, verb, enabled in places:
            row.addWidget(self._mk(label, lambda v=verb: self.choose(v), enabled))
        self.lay.addWidget(box)

    def _dial(self, label: str, verb: str, enabled: bool) -> None:
        from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(14, 0, 8, 0)
        lab = QLabel(str(label))
        row.addWidget(lab, 1)
        row.addWidget(self._mk("−", lambda v=verb: self.choose(v + ":-"), enabled))
        row.addWidget(self._mk("+", lambda v=verb: self.choose(v + ":+"), enabled))
        self.lay.addWidget(box)

    def _pair(self, left, right) -> None:
        from PySide6.QtWidgets import QHBoxLayout, QWidget

        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 0, 8, 0)
        for text, slot, enabled in (left, right):
            row.addWidget(self._mk(text, slot, enabled))
        self.lay.addWidget(box)

    def _finish(self) -> None:
        if self.open:
            self.panel.show()
            self._place_panel()
            self.panel.raise_()
            self.key.raise_()
            if getattr(self, "_float_once", False):
                import wall_qt_glass
                wall_qt_glass.front(self.panel)      # each page his click opens comes to the front
        self._dump_soon()

    def _dump_soon(self) -> None:
        """The real-click drive (scripts/wall-qt-drive.py) reads the page's buttons from
        HOUSE_WALL_QT_HITS + '.menu'. Off unless that variable names a file; never set on a live glass."""
        if not os.environ.get("HOUSE_WALL_QT_HITS", "").strip():
            return
        from PySide6.QtCore import QTimer
        if getattr(self, "_dump_timer", None) is None:
            self._dump_timer = QTimer(self.panel)
            self._dump_timer.setInterval(300)
            self._dump_timer.timeout.connect(self._dump_menu)
            self._dump_timer.start()
        QTimer.singleShot(250, self._dump_menu)

    def _dump_menu(self) -> None:
        path = os.environ.get("HOUSE_WALL_QT_HITS", "").strip()
        if not path:
            return
        try:
            from PySide6.QtCore import QPoint
            from PySide6.QtWidgets import QLabel, QPushButton
            rows, labels = [], []
            for b in self.panel.findChildren(QPushButton):
                tl = b.mapTo(self.win, QPoint(0, 0))
                if b.isVisible():
                    rows.append({"label": b.text(), "enabled": b.isEnabled(),
                                 "box": [tl.x(), tl.y(), tl.x() + b.width(), tl.y() + b.height()]})
            for lab in self.panel.findChildren(QLabel):
                if lab.isVisible() and lab.text():
                    labels.append(lab.text())
            kt = self.key.geometry()
            pg = self.panel.geometry()
            d = {"open": bool(self.open), "page": self.page, "buttons": rows, "labels": labels,
                 "key": [kt.x(), kt.y(), kt.x() + kt.width(), kt.y() + kt.height()],
                 "panel": [pg.x(), pg.y(), pg.x() + pg.width(), pg.y() + pg.height()],
                 "shown": bool(self.panel.isVisible())}
            tmp = path + ".menu.tmp"
            with open(tmp, "w") as f:
                json.dump(d, f)
            os.replace(tmp, path + ".menu")
        except Exception:  # noqa: BLE001
            pass


def menu_v2_on(env=None) -> bool:
    """The redesigned panel (lib/wall_qt_menu_v2.py). On unless HOUSE_WALL_QT_MENU_V2=0."""
    e = os.environ if env is None else env
    return _default_on(e, "HOUSE_WALL_QT_MENU_V2")


def _attach_v2(win, ui, feed: str, log, open_url):
    """The redesigned panel's host, bound, or None: the menu as it was then comes up, so the key is never lost."""
    host = None
    try:
        import wall_qt_menu_v2
        host = wall_qt_menu_v2.build(win, ui, feed, log, open_url)
        if host is not None:
            host.bind()
    except Exception as e:  # noqa: BLE001
        log(("qt glass: the new menu did not come up (%s: %s); the menu as it was" % (type(e).__name__, e))[:200])
        try:
            if host is not None:
                host.discard()
        except Exception:  # noqa: BLE001
            pass
        return None
    return host


def folders_apply(win, on: bool, log, *, house: bool | None = None) -> None:
    """Show or hide the desktop folders under the Qt glass (above). Call on the glass's own thread."""
    if not folders_on():
        return
    if house is None:
        try:
            import crissa_home
            house = bool(crissa_home.is_house())
        except Exception:  # noqa: BLE001
            house = False
    if house:
        threading.Thread(target=ding_apply, args=(bool(on), log), daemon=True, name="qt-folders").start()
    if not on:
        return
    from PySide6.QtCore import QTimer
    import time as _t
    end = _t.time() + FOLDERS_LOWER_S + (1.2 if house else 0.0)
    timer = QTimer(win)

    def tick():
        try:
            win.lower()
        except Exception:  # noqa: BLE001
            pass
        if _t.time() >= end:
            timer.stop()
            timer.deleteLater()
    timer.timeout.connect(tick)
    timer.start(500)
    tick()


def attach(win, ui, feed: str, log, open_url):
    """Put the Menu key on the glass. None when the key is hidden or the build fails."""
    try:                                          # fault (x): a Shown pref is applied once after the glass is up
        import house_wall_prefs as _prefs
        if folders_on() and bool((_prefs.load() or {}).get("folders")):
            from PySide6.QtCore import QTimer
            QTimer.singleShot(3000, lambda: folders_apply(win, True, log))
    except Exception as e:  # noqa: BLE001
        log(("qt glass: folders at start: %s" % type(e).__name__)[:120])
    if not menu_on():
        log("qt glass: the Menu key is hidden")
        return None
    if menu_v2_on():
        host = _attach_v2(win, ui, feed, log, open_url)
        if host is not None:
            return host
    try:
        host = MenuHost(win, ui, feed, log, open_url)
        host.bind()
    except Exception as e:  # noqa: BLE001
        log(("qt glass: Menu did not come up (%s: %s)" % (type(e).__name__, e))[:160])
        return None
    return host
