"""THE SAY BAR ON THE QT GLASS (2026-12-05, his words: "could we add the textbar to her Wall to fade with mouse like the
right on top of menu bar at bottom when it unhides? It should not Hide with bar; it stays put. Make it fade until mouse
move uniform with the icons elsewhere on the screen. If they mute her voice and need silence, they can type as needed
for work to get done").

One line, "Type to her", in its own small frameless window (the background glass cannot take the keyboard). PLACE (his
words 07:0x: "so tack to left of bottom ubuntu bar? That is flexible width and recenters so maybe row above it so no
inerference but near to logs so it does not collide"): at the LEFT, on the on-picture log's left edge, directly under
the log, one row ABOVE the height the Ubuntu dock takes when it shows (BOTTOM_PX from the screen's bottom edge,
HOUSE_WALL_QT_SAY_BOTTOM_PX), so the dock can show, grow and recentre without touching it; it never moves when the dock
hides.
FADE: the same rule as the Menu key and every other key on the glass (ui.showing(): up for house_wall_ascii.
CHROME_IDLE_S after a pointer move), read on the Menu's own 200 ms sync, no timer of its own; while it holds the
keyboard focus, holds unsent text, or shows a short answer line, it stays up.
ENTER: POST <player>/v1/ask {"text", "by": "glass"} (the kit's own route; no new route) on a worker thread, never the
picture's; the box clears; a refusal or "no agent connected" is one short line in the bar for 4 s. Escape clears it
and gives the focus back.
HER ANSWER IN SILENCE: after his own send, her reply's words (GET <player>/v1/agent "last".reply, read on a worker
thread) show as ONE fading line above the bar for its read time; the full text is in the Room log as before.
ONE PRESENCE, ONE HAND: never on top of other programs' windows (a tool window of the glass, not always-on-top), never
takes the focus by itself (only his click), never raises the glass. The menu's outside-close treats a click here as
outside the menu (this window is not the menu's).
GO TO TEXT (his words 06:4x-06:5x: "yes to mute key. Can it send her to down working and no mouths? Makes sense for text
comms." / "So not 'Mute' but 'Go to text' button"): a key beside the box (its words in the hover, lit while on). ON: his
typed lines go as /v1/ask {"speak": false} (1.0.25's own route: the words come back in the answer, nothing is said, no
mouth is painted), the box stays shown (no fade), and his line and her reply are written into the on-picture log (the
roll reads :8099's chat, which an unspoken turn never reaches, so the glass adds them itself: typed_rows(), marked
typed). OFF: typed lines are spoken as before. The ear is not touched (his Listening key rules it). HEADS-DOWN IS NOT
SENT on 1.0.25: /v1/tool-work "down" while she is already down returns "already down" and does not renew its clock
(lib/tool_work_down.ToolWork.ask_down), so a keep-alive would let her up at HOUSE_TOOL_WORK_MAX_S; the hold op is a
build-26 kit route. Switch: HOUSE_WALL_QT_SAY_TEXT_KEY (default on).
HOW IT SHOWS (his words 07:2x: "Text box could be a press to unhide below logs so when it pops up and persist for the
seconds you have time to press the 'go to text' button which keeps it unhidden." / "Unhidden and not transparent so
logs do not underwrite it"): at its place only a small type-to-her ICON fades in and out with the other icons; a press
on it pops the box up, OPAQUE (its own solid background), with the Go to text key beside it; the box stays POP_S (8 s)
and hides again unless it holds the keyboard, holds unsent text, shows a short line, or Go to text is on.
Switch: HOUSE_WALL_QT_SAY_BAR (default on; 0 = no bar).
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
import urllib.error
import urllib.request

PLACEHOLDER = "Type to Agent"   # (dd) 12-05: the worn agent's name when known (label()); never "her"
NOTE_S = 4.0           # a refusal line in the bar
BOTTOM_PX = 80          # the bar's lower edge above the screen's bottom: one row above the Ubuntu dock when it shows
WIDTH = 420
REPLY_POLL_S = 1.0     # her reply is read every second after his send, for at most REPLY_WAIT_S
REPLY_WAIT_S = 90.0
POP_S = 8.0            # a press on the icon: the box stays this long unless something holds it
BOX_BG = "#12171c"     # the box's solid colour: no log line or picture shows through it
ICON_TIP = PLACEHOLDER
TEXT_WAIT_S = 120.0    # a text-mode turn: the answer comes back in the reply of /v1/ask itself
TEXT_KEY_TIP = "Go to text: the answers to what you type come back as words, with no voice and no mouth"
TYPED_KEEP = 200       # rows the glass adds to its own log (his typed lines, her unspoken replies)
TYPED = deque(maxlen=TYPED_KEEP)
_TYPED_LOCK = threading.Lock()


def text_key_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_TEXT_KEY", "1")).strip().lower() not in ("0", "off", "false", "no")


def her_key() -> str:
    try:
        import house_wall_ascii_render as R
        return str(R.ROLL_HER_KEYS[0])
    except Exception:  # noqa: BLE001
        return "crissa"


def note_typed(text: str, her: bool = False, now: float | None = None) -> dict:
    """One row for the glass's own log: his typed line (log_user) or her unspoken reply. Returns the row."""
    row = {"who": her_key() if her else "you", "text": " ".join(str(text or "").split())[:2000],
           "ts": time.time() if now is None else float(now), "typed": True}
    if not her:
        row["log_user"] = True
    with _TYPED_LOCK:
        TYPED.append(row)
    return row


def typed_rows() -> list:
    with _TYPED_LOCK:
        return [dict(r) for r in TYPED]


def with_typed(chat) -> list:
    """The house chat plus the glass's own typed rows, for the roll (the roll drops repeats by who/text/ts)."""
    extra = typed_rows()
    if not extra:
        return chat
    return list(c for c in (chat or []) if isinstance(c, dict)) + extra


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_BAR", "1")).strip().lower() not in ("0", "off", "false", "no")


def bottom_px(env=None) -> int:
    e = os.environ if env is None else env
    try:
        return max(0, int(float(e.get("HOUSE_WALL_QT_SAY_BOTTOM_PX", BOTTOM_PX))))
    except (TypeError, ValueError):
        return BOTTOM_PX


def place(screen_rect, log_left: float, bar_h: int, bottom: int = BOTTOM_PX, width: int = WIDTH):
    """(x, y, w, h) of the bar in screen px: on the log's left edge, its lower edge `bottom` px above the screen's
    bottom (one row above the dock). screen_rect = the glass's (x, y, w, h). Pure."""
    sx, sy, sw, sh = (int(v) for v in screen_rect)
    w = min(int(width), max(120, sw - int(log_left) - 16))
    return sx + int(log_left), sy + sh - int(bottom) - int(bar_h), w, int(bar_h)


def log_left(W: int, H: int, density: float = 1.0) -> float:
    """The on-picture log's left edge (the roll's own rule: house_wall_ascii_render.Roll.draw, `left = g.page_left`,
    moved right of the oracle when ROLL_CLEAR_DIAL). Falls back to 24 px."""
    try:
        import house_wall_ascii_render as R
        g = R.Geom(int(W), int(H), density=float(density or 1.0))
        left = float(g.page_left)
        if getattr(R, "ROLL_CLEAR_DIAL", False):
            left = g.page_left + g.oracle_box()[0] + 1.2 * g.u
        return left
    except Exception:  # noqa: BLE001
        return 24.0


def box_shown(popped_until: float, focused: bool, text: str, note_until: float, reply_until: float, now: float,
              text_mode: bool = False, always: bool = False, hover: bool = False) -> bool:
    """The box: up while the pointer is over the Wall (`hover`, (cc)) or for POP_S after a press on the icon, held while
    it has the keyboard or unsent text, a line is on show, or Go to text is on; with `always` (fault (w)) it is simply
    up. Pure."""
    return bool(always or hover or text_mode or now < popped_until or focused or str(text or "").strip()
                or now < note_until or now < reply_until)


# ON THE POINTER, NO ICON ((cc), 12-05, his words: "i would like for her text box to only appear on mouse over wall"):
# the box itself shows while the pointer is over the Wall (the glass's own rule for its controls: ui.showing()) and is
# held while it has the keyboard, unsent text, a note or a reply, or Go to text is on; there is no icon. Face only and
# the black modes still hide it. HOUSE_WALL_QT_SAY_HOVER=0 = the icon and its pop as before;
# HOUSE_WALL_QT_SAY_ALWAYS=1 = always up (fault (w)'s rule, now off by default).
def hover_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_HOVER", "1")).strip().lower() not in ("0", "off", "false", "no")


# THE AGENT'S NAME, NOT "HER" ((dd), 12-05, his words: "Future trap of her is agent changes. 'Type to Agent'? Expansion
# pack may swap team members in gateway as well" / "i speak of the text in the agent text box bottom left"): the box's
# words name whichever agent is on the Wall now (crissa_home.her_name(): the worn agent's, re-read every 2 s), and
# "Agent" when no name is known.
def agent_name() -> str:
    try:
        import crissa_home
        n = " ".join(str(crissa_home.her_name() or "").split())
    except Exception:  # noqa: BLE001
        n = ""
    return n[:40] or "Agent"


def label() -> str:
    return "Type to %s" % agent_name()


# NEVER OVER A CONTROL ((cc), 12-05: the always-up box sat over the camera tile's aim and enlarge keys, 3 drive cases
# red): the box is lifted above any of the glass's KEYS (ui.hits) or the camera tile (picture_hits["camera"]) it would
# cover; never for her thumbnail ("ft") or a log band (whole areas: a lift by a band is a jump he did not ask for).
# HOUSE_WALL_QT_SAY_CLEAR=1 turns that lift on; DEFAULT 0 since 12-05 12:1x (95: the drive's lift was a 447 px jump, and
# his word is "text box was perfect before"): the box keeps its place and YIELDS instead (below). Each change of the
# placed rect is one log line.
def clear_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_CLEAR", "0")).strip().lower() not in ("0", "off", "false", "no")


# THE BOX YIELDS (95 12-05 12:10 / 12:22): while the box is up ONLY by the pointer rule (no keyboard, no unsent text, no
# note or reply, Go to text off), it hides while the pointer is inside one of the glass's small KEYS that its rect covers
# (key_boxes: ui.hits no bigger than KEY_MAX; never an area such as the camera tile, her thumbnail or a hover zone:
# over an area the box wins, so a pointer on the box can always reach it), and comes back when the pointer leaves.
# HOUSE_WALL_QT_SAY_YIELD=0 = no yield. One log line each time it starts or stops yielding.
def yield_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_YIELD", "1")).strip().lower() not in ("0", "off", "false", "no")


KEY_MAX = (160, 60)        # the glass's keys run to 118 x 27; its areas start at 300 px


def key_boxes(hits: dict) -> dict:
    """The small keys among the glass's hit boxes {name: (x0, y0, x1, y1)}; areas left out. Pure."""
    out = {}
    for n, b in (hits or {}).items():
        try:
            if len(b) >= 4 and (b[2] - b[0]) <= KEY_MAX[0] and (b[3] - b[1]) <= KEY_MAX[1]:
                out[n] = b
        except TypeError:
            continue
    return out


def yields_to(rect, boxes, pointer) -> str:
    """The name of the control (in `boxes`, {name: (x0, y0, x1, y1)}) that the pointer is inside AND that the box's
    rect (x, y, w, h) covers; '' for none. Pure."""
    x, y, w, h = (int(v) for v in rect)
    px, py = int(pointer[0]), int(pointer[1])
    for n, b in (boxes.items() if isinstance(boxes, dict) else enumerate(boxes)):
        if len(b) < 4:
            continue
        covers = x < b[2] and b[0] < x + w and y < b[3] and b[1] < y + h
        if covers and b[0] <= px < b[2] and b[1] <= py < b[3]:
            return str(n)
    return ""


CLEAR_PICTURE = ("camera",)
def clear_of(rect, boxes, gap: int = 6, top: int = 0, why: list | None = None):
    """rect = (x, y, w, h) in the same px as boxes: [(x0, y0, x1, y1), ...] or {name: (x0, y0, x1, y1)}: moved up
    until it covers none. `why`, when given, gets the names of the boxes it was lifted for."""
    named = list(boxes.items()) if isinstance(boxes, dict) else [("", b) for b in boxes]
    x, y, w, h = (int(v) for v in rect)
    for _ in range(len(named) + 1):
        hit = [(n, b) for n, b in named if len(b) >= 4 and x < b[2] and b[0] < x + w and y < b[3] and b[1] < y + h]
        if not hit:
            break
        if why is not None:
            why.extend(n for n, _b in hit if n not in why)
        y = int(min(b[1] for _n, b in hit)) - gap - h
    return x, max(int(top), y), w, h


# ALIGNED WITH THE FOLDED CAMERA BAR (12-07, his words: "could you align the box with the closed Oracel icon? Same length
# as each other and stack them neatly when Oracle closes"): while the camera tile is folded to its bar (the glass's own
# "pip_fold" key, then a wide box at the screen's foot; the open tile's caret key is a 44 px square) the popped box takes
# the bar's left edge and width and stands directly above it with a small even gap, never over it. This holds whether or
# not the generic lift (HOUSE_WALL_QT_SAY_CLEAR) is on: his drop-in has it off, so the box sat 9 px over the bar.
# OPEN SHOT (12-08, his words: the type bar's length equals the oracle camera shot): when the tile is open, the box
# takes that shot's left edge and width and keeps its own row. The 44 px caret is not a shot. HOUSE_WALL_QT_SAY_ALIGN_PIP=0
# = the place as before, byte for byte.
ALIGN_GAP = 6
ALIGN_MIN_W = 100      # a folded bar is wide; the open tile's fold caret is 44 px


def align_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_ALIGN_PIP", "1")).strip().lower() not in ("0", "off", "false", "no")


def pip_bar_box(boxes):
    """The folded camera bar's (x0, y0, x1, y1) from the glass's keys (same px as the rect), else None. Pure."""
    b = (boxes or {}).get("pip_fold") if isinstance(boxes, dict) else None
    try:
        x0, y0, x1, y1 = (int(v) for v in b[:4])
    except (TypeError, ValueError, IndexError):
        return None
    return (x0, y0, x1, y1) if x1 - x0 >= ALIGN_MIN_W else None


def camera_shot_box(boxes, max_w: int = 0):
    """The open camera shot's (x0, y0, x1, y1). A caret, a thin key, or a zoomed full-screen shot is not it. Pure."""
    b = (boxes or {}).get("camera") if isinstance(boxes, dict) else None
    try:
        x0, y0, x1, y1 = (int(v) for v in b[:4])
    except (TypeError, ValueError, IndexError):
        return None
    if x1 - x0 < ALIGN_MIN_W or y1 - y0 < ALIGN_MIN_W:
        return None
    if max_w > 0 and (x1 - x0) > int(max_w):
        return None
    return (x0, y0, x1, y1)


def align_pip(rect, boxes, gap: int = ALIGN_GAP, widen: bool = True, env=None, max_w: int = 0):
    """rect = (x, y, w, h): folded, the bar's left edge and (widen) its width, bottom = bar top - gap. Open, the
    shot's left edge and width, on the box's own row. Otherwise (or switched off) rect itself. Pure."""
    x, y, w, h = (int(v) for v in rect)
    if not align_on(env):
        return x, y, w, h
    bar = pip_bar_box(boxes)
    if bar is not None:
        return bar[0], bar[1] - int(gap) - h, (bar[2] - bar[0]) if widen else w, h
    shot = camera_shot_box(boxes, max_w=max_w)
    if shot is None or not widen:
        return x, y, w, h
    return shot[0], y, shot[2] - shot[0], h


# THE BOX STAYS UP (fault (w), 12-05, his words: "text box that only popped up when I clicked take to text. It was just
# there"): while the Wall is home the box is always shown (the icon is then never needed); in Face only and the other
# black modes it still hides (HOUSE_WALL_QT_SAY_HOME_ONLY). HOUSE_WALL_QT_SAY_ALWAYS=0 = as before (icon, pop).
def always_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_ALWAYS", "0")).strip().lower() not in ("0", "off", "false", "no")


# ONLY WHILE THE WALL IS UP (12-05, his words: "in Face Only the text bar accepts input ansd her answer pops above it then
# disappears. Should we make that go away unless Wall is open? Seems out of place in face only"; 95's ruling): the icon
# and the box show only while the glass is home (the Wall up). In Face only (or any other black mode) both hide; Go to
# text stays as it is (her voice is never switched back by a side effect) and the bar comes back with the Wall.
# HOUSE_WALL_QT_SAY_HOME_ONLY=0 = as before (the bar in every mode).
def home_only_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_HOME_ONLY", "1")).strip().lower() not in ("0", "off", "false", "no")


def bar_here(state, env=None) -> bool:
    """May the bar show in this glass state? A glass with no black modes has no state: home. Pure but for the switch."""
    if not home_only_on(env):
        return True
    return str(state or "home") == "home"


def icon_shown(showing: bool, box_up: bool, hover: bool = False) -> bool:
    """The icon: the glass's own fade rule (a pointer move), and never beside the box it stands for; none at all when
    the box itself follows the pointer ((cc)). Pure."""
    return bool(showing) and not box_up and not hover


def ask_body(text: str, text_mode: bool) -> dict:
    body = {"text": str(text)[:2000], "by": "glass"}
    if text_mode:
        body["speak"] = False
    return body


def words_of(code: int, got: dict) -> str:
    """The short line for an /v1/ask answer; '' = sent. Pure."""
    if code == 404:
        return "Typing to %s is off here." % agent_name()
    if isinstance(got, dict) and (got.get("look") or got.get("busy")) and got.get("note"):
        return str(got["note"])[:80]              # B3: her own road's refusals say why (the camera, she is answering)
    if code == 409 or (isinstance(got, dict) and got.get("connect")):
        return "No agent connected."
    if not isinstance(got, dict):
        return "The player did not answer."
    if got.get("ok"):
        return str(got.get("note") or "")[:80]    # her road's fixed note (Guest mode, a refused command), never her brain's
    return str(got.get("error") or got.get("note") or "Not sent.")[:80]


# 12-10, his words "can we clear text when sent": the box is empty once a line reached her (sent now, or held and going to be
# answered) and stays empty; his words go back in ONLY when the line was truly not taken (a look / busy answer that does not
# say `held` and whose `sent` is not true). HOUSE_WALL_QT_SAY_KEEP_ONLY_UNSENT=0 = every look / busy answer puts them back.
def keep_only_unsent(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_KEEP_ONLY_UNSENT", "1")).strip().lower() not in ("0", "off", "false", "no")


def keeps_words(got, env=None) -> bool:
    """1.0.27's put-back (kill switch 0 only): his words go back into the box after a look / busy answer. Pure."""
    if keep_only_unsent(env):
        return False                              # E1b: nothing ever puts words back by itself
    return bool(isinstance(got, dict) and (got.get("look") or got.get("busy")))


def taken(code, got) -> bool:
    """Did the line reach her (sent now, or held and going to be answered)? Anything else is 'not taken': look / busy
    without sent or held, 409, 404, no agent, no answer. Pure."""
    if not isinstance(got, dict):
        return False
    if got.get("held") or got.get("sent") is True:
        return True
    if got.get("look") or got.get("busy") or got.get("connect"):
        return False
    return bool(got.get("ok")) and isinstance(code, int) and 200 <= code < 300


UP_HINT = " (Up arrow brings it back)"


def answer_log(code, got) -> str:
    """ONE glass-log line per answer: the answer's KEYS only, never any text of the line. Pure."""
    keys = ",".join(str(k) for k in got) if isinstance(got, dict) else "none"
    sent = got.get("sent") if isinstance(got, dict) else None
    return "qt glass: typed answer code=%s keys=%s sent=%s" % (code, keys, sent)


def read_time(text: str) -> float:
    """How long her reply line stays: about 1 s per 3 words, 4 s to 20 s. Pure."""
    n = len(str(text or "").split())
    return max(4.0, min(20.0, n / 3.0))


def one_line(text: str, n: int = 140) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


# 12-05 09:24 (95): before a typed no-face verdict under Secure her bridge hunts his face once (silently); the box's note
# line says so meanwhile, read from the bridge's GET /v1/turn {"phase": "hunting", "note"}. HOUSE_WALL_BRIDGE.
def _bridge_url() -> str:
    """HOUSE_WALL_BRIDGE, else the bridge's address from the port table (lib/crissa_ports); '' when neither answers (the
    note line then simply stays as it is)."""
    got = os.environ.get("HOUSE_WALL_BRIDGE", "").strip()
    if got:
        return got.rstrip("/")
    try:
        import crissa_ports
        return crissa_ports.url("bridge").rstrip("/")
    except Exception:  # noqa: BLE001
        return ""


BRIDGE = _bridge_url()


# Go to text sends her HEADS-DOWN and keeps her there (build 26, the player's hold op, HOUSE_TOOL_WORK_HOLD): on = POST
# <player>/v1/tool-work {"op": "hold"} (renewed every HOLD_RENEW_S while on), off = {"op": "release"}. A kit without the
# op answers its status and nothing moves. Switch HOUSE_WALL_QT_SAY_HEADS_DOWN (default on).
HOLD_RENEW_S = 50.0


def heads_down_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_SAY_HEADS_DOWN", "1")).strip().lower() not in ("0", "off", "false", "no")


def hold_body(on_: bool) -> dict:
    """The tool-work call for Go to text on / off. Pure."""
    return {"op": "hold", "by": "glass"} if on_ else {"op": "release", "why": "go to text off", "by": "glass"}


def phase_note(code, got) -> str:
    """The bridge's interim note while a typed turn is held (the face hunt); '' = none. Pure."""
    if code != 200 or not isinstance(got, dict):
        return ""
    return str(got.get("note") or "")[:80] if got.get("phase") == "hunting" else ""


def _req(url: str, body=None, timeout: float = 8.0):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:      # noqa: S310  the player, loopback
            return r.status, json.loads(r.read(200000).decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8", "replace") or "{}")
        except ValueError:
            return e.code, {}
    except Exception:  # noqa: BLE001
        return 0, None


class SayBar:
    """The bar and its reply line. sync() is called from the Menu's own 200 ms sync."""

    def __init__(self, host, feed: str, log):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QSlider, QToolButton, QVBoxLayout, QWidget

        self.host, self.feed, self.log = host, str(feed or "").rstrip("/"), log
        self.note_until = 0.0
        self.reply_until = 0.0
        self.sent_at = 0.0
        self.last_reply_at = None
        self.unsent = ""                      # E1b: the one last line that was truly not taken (Up in an empty box)
        self.answers = []                     # worker results, read on the picture's thread: (kind, value)
        self.busy = False
        self.text_mode = False
        self.popped_until = 0.0
        self.icon = QToolButton(host.win)     # the icon at the box's place: fades with the other icons
        self.icon.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.icon.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.icon.setObjectName("sayIcon")
        self.icon.setWindowTitle("sayIcon")          # a name the drives can tell from her windows
        self.icon.setText("\u270e")             # a pen: "Type to her" is in the hover
        self.icon.setToolTip(ICON_TIP)
        self.icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.icon.setStyleSheet("QToolButton#sayIcon { background: %s; color: #b8c2cc; border: 1px solid #2c3640;"
                                " border-radius: 8px; padding: 4px 9px; font-size: 16px; }" % BOX_BG)
        self.icon.clicked.connect(lambda *_a: self.pop())
        self.icon.hide()
        self.w = QWidget(host.win)            # a tool window of the glass: above the glass, never above his windows
        self.w.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.w.setAutoFillBackground(True)
        self.w.setObjectName("sayBar")
        self.w.setWindowTitle("sayBar")
        lay = QVBoxLayout(self.w)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        self.reply = QLabel("", self.w)
        self.reply.setObjectName("sayReply")
        self.reply.setWordWrap(False)
        self.reply.setToolTip("The last answer, in words. The full text is in the Room log.")
        self.reply.hide()
        self.edit = QLineEdit(self.w)
        self.edit.setObjectName("sayEdit")
        self.edit.setPlaceholderText(label())
        self.edit.setToolTip(label() + " and press Enter. Escape clears it.")
        self.edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.edit.returnPressed.connect(self.send)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.key = None
        if text_key_on():
            self.key = QToolButton(self.w)
            self.key.setObjectName("sayText")
            self.key.setText("\u2328")             # a keyboard: the words are in the hover
            self.key.setCheckable(True)
            self.key.setToolTip(TEXT_KEY_TIP)
            self.key.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.key.toggled.connect(self.set_text_mode)
            row.addWidget(self.key)
        row.addWidget(self.edit, 1)
        TEXT.px = load_px()                    # the system size is read when Go to text is first pressed
        self.dial = QSlider(Qt.Orientation.Horizontal, self.w)  # the text size in Go to text: a small slider
        self.dial.setObjectName("sayTextSize")
        self.dial.setRange(PX_MIN, PX_MAX)
        self.dial.setValue(int(TEXT.px or TEXT.sys_px or 15))
        self.dial.setFixedWidth(70)
        self.dial.setToolTip("Text size")
        self.dial.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.dial.valueChanged.connect(self.set_px)
        self.dial.setVisible(False)
        row.addWidget(self.dial)
        lay.addWidget(self.reply)
        lay.addLayout(row)
        self.w.setStyleSheet(
            "QWidget#sayBar { background: %s; border: 1px solid #2c3640; border-radius: 10px; }" % BOX_BG +
            "QLineEdit#sayEdit { background: #0b1014; color: #e8ecf0; border: 1px solid #2c3640;"
            " border-radius: 8px; padding: 6px 10px; }"
            "QLineEdit#sayEdit:focus { border-color: #4a6a8a; }"
            "QLabel#sayReply { background: #12171c; color: #b9e6c4; border-radius: 6px; padding: 4px 10px;"
            " }"
            "QToolButton#sayText { background: #0b1014; color: #8a96a3; border: 1px solid #2c3640;"
            " border-radius: 8px; padding: 4px 8px; font-size: 16px; }"
            "QToolButton#sayText:checked { color: #0b1014; background: #b9e6c4; border-color: #b9e6c4; }")
        self._Qt = Qt
        self.edit.installEventFilter(self._esc_filter())
        self._font()
        self.w.hide()

    def _esc_filter(self):
        from PySide6.QtCore import QEvent, QObject
        bar = self

        class _Esc(QObject):
            def eventFilter(self, obj, ev):
                if (ev.type() == QEvent.Type.KeyPress and ev.key() == bar._Qt.Key.Key_Up and bar.unsent
                        and not bar.edit.text()):
                    bar.edit.setText(bar.unsent)
                    bar.edit.deselect()
                    bar.edit.setCursorPosition(len(bar.unsent))
                    bar.unsent = ""
                    return True
                if ev.type() == QEvent.Type.KeyPress and ev.key() == bar._Qt.Key.Key_Escape:
                    bar.edit.clear()
                    bar.edit.clearFocus()
                    try:
                        bar.w.clearFocus()
                        bar.host.win.activateWindow()   # the focus back where his keys were going: the glass, no raise
                    except Exception:  # noqa: BLE001
                        pass
                    return True
                return False
        self._esc_obj = _Esc(self.w)
        return self._esc_obj

    def pop(self) -> None:
        """A press on the icon: the box up for POP_S, the keyboard in the box (his click asked for it)."""
        self.popped_until = time.time() + POP_S
        self.sync()
        try:
            self.w.raise_()
            self.w.activateWindow()
            self.edit.setFocus()
        except Exception:  # noqa: BLE001
            pass

    def set_px(self, v: int) -> None:
        """The dial: the text size for Go to text, kept for the next text session."""
        with TEXT.lock:
            TEXT.px = int(v)
        try:
            save_px(int(v))
        except OSError as e:
            self.log("qt glass: say box: text size not kept (%s)" % e)
        self._font()

    def _font(self) -> None:
        px = log_px()
        f = self.edit.font()
        if px:
            f.setPixelSize(int(px))
        else:
            f.setPixelSize(14)
        self.edit.setFont(f)
        self.reply.setFont(f)

    def set_text_mode(self, on_: bool) -> None:
        was = self.text_mode
        self.text_mode = bool(on_)
        if self.key is not None and self.key.isChecked() != self.text_mode:
            self.key.setChecked(self.text_mode)
        if self.text_mode and not was:
            if TEXT.sys_px is None:
                try:
                    TEXT.sys_px = read_system_px()
                except Exception:  # noqa: BLE001
                    TEXT.sys_px = 15
                if TEXT.px is None:
                    self.dial.blockSignals(True)
                    self.dial.setValue(int(TEXT.sys_px))
                    self.dial.blockSignals(False)
            text_enter()
        elif was and not self.text_mode:
            text_leave()
        if self.text_mode != was and (not self.text_mode or bar_here(getattr(self.host.ui, "state", "home"))):
            self._heads_down(self.text_mode)
        self.dial.setVisible(self.text_mode)
        self._font()
        self.log("qt glass: Go to text %s" % ("on" if self.text_mode else "off"))

    # -- the line out
    def send(self) -> None:
        text = self.edit.text().strip()
        if not text:
            return
        self.edit.clear()
        self.last_reply_at = None
        feed, quiet = self.feed, self.text_mode
        note_typed(text)                          # his line in the glass's own log (the house chat never has it)
        self.sent_at = 0.0 if quiet else time.time()

        done = threading.Event()

        def watch():                              # the face hunt's note, while the ask is out
            shown = False
            while not done.wait(0.5) and not shown:
                n = phase_note(*_req(BRIDGE + "/v1/turn", None, timeout=1.0)) if BRIDGE else ""
                if n:
                    self.answers.append(("phase", n))
                    shown = True

        def work():
            threading.Thread(target=watch, name="say-bar-hunt", daemon=True).start()
            try:
                code, got = _req(feed + "/v1/ask", ask_body(text, quiet), timeout=TEXT_WAIT_S if quiet else 8.0)
            finally:
                done.set()
            got = got if isinstance(got, dict) else None
            words = words_of(code, got)
            self.answers.append(("log", answer_log(code, got)))   # queued: the glass's log is written on its own thread
            if keep_only_unsent():
                if taken(code, got):
                    self.answers.append(("taken", ""))
                else:
                    self.answers.append(("unsent", text))       # E1b: remembered; Up in an empty box brings it back
                    words = (words or "Not sent.") + UP_HINT
            elif keeps_words(got):
                self.answers.append(("keep", text))     # 1.0.27 (switch 0): nothing was sent: his words go back in the box
            self.answers.append(("sent", words))
            if quiet and got and got.get("reply"):
                note_typed(str(got["reply"]), her=True)
                self.answers.append(("reply", (time.time(), str(got["reply"]))))
        threading.Thread(target=work, name="say-bar-ask", daemon=True).start()
        self.log("qt glass: typed to her (%d chars%s)" % (len(text), ", text only" if quiet else ""))

    def _note(self, words: str) -> None:
        self.edit.setPlaceholderText(words)
        self.note_until = time.time() + NOTE_S

    def _poll_reply(self, now: float) -> None:
        if not self.sent_at or now - self.sent_at > REPLY_WAIT_S or self.busy:
            return
        self.busy = True
        feed, since = self.feed, self.sent_at

        def work():
            try:
                code, got = _req(feed + "/v1/agent", None, timeout=2.0)
                last = (got or {}).get("last") if isinstance(got, dict) else None
                if isinstance(last, dict) and float(last.get("at") or 0) >= since - 1 and last.get("reply"):
                    self.answers.append(("reply", (float(last.get("at") or 0), str(last["reply"]))))
            finally:
                self.busy = False
        threading.Thread(target=work, name="say-bar-reply", daemon=True).start()

    # -- the Menu's sync
    def _heads_down(self, on_: bool) -> None:
        """Go to text on: heads-down and held; off: released (the player's hold op)."""
        self.held_at = time.time() if on_ else 0.0
        if not heads_down_on():
            return
        feed = self.feed
        threading.Thread(target=lambda: _req(feed + "/v1/tool-work", hold_body(on_), timeout=3.0),
                         name="say-bar-hold", daemon=True).start()

    def _keys(self, at) -> dict:
        """The glass's own hit boxes (ui.hits, no picture areas), by name, in screen px."""
        out = {}
        for k, b in dict(getattr(self.host.ui, "hits", None) or {}).items():
            try:
                out[str(k)] = (int(b[0]) + at.x(), int(b[1]) + at.y(), int(b[2]) + at.x(), int(b[3]) + at.y())
            except (TypeError, ValueError, IndexError):
                continue
        return out

    def _controls(self, at) -> dict:
        """The glass's keys (ui.hits) and the camera tile (picture_hits["camera"]), by name, in screen px."""
        ui = self.host.ui
        out = {}
        try:
            src = dict(getattr(ui, "hits", None) or {})
            pic = getattr(ui, "picture_hits", None) or {}
            src.update({k: pic[k] for k in CLEAR_PICTURE if k in pic})
        except Exception:  # noqa: BLE001
            return out
        for k, b in src.items():
            try:
                out[str(k)] = (int(b[0]) + at.x(), int(b[1]) + at.y(), int(b[2]) + at.x(), int(b[3]) + at.y())
            except (TypeError, ValueError, IndexError):
                continue
        return out

    def sync(self) -> None:
        now = time.time()
        home = bar_here(getattr(self.host.ui, "state", "home"))
        if self.text_mode and not home and getattr(self, "held_at", 0.0):
            self._heads_down(False)                 # the Wall left home (Face only, Render, ...): released
        elif self.text_mode and home and now - (getattr(self, "held_at", 0.0) or 0.0) > HOLD_RENEW_S:
            self._heads_down(True)                  # back home / renew (and back down if something brought her up)
        while self.answers:
            kind, v = self.answers.pop(0)
            if kind == "sent" and v:
                self._note(v)
                self.sent_at = 0.0               # nothing went: no reply to wait for
            elif kind == "phase" and v:
                self._note(v)                       # "Looking for you…": the reply is still awaited
            elif kind == "log" and v:
                self.log(v)
            elif kind == "unsent" and v:
                self.unsent = str(v)
            elif kind == "taken":
                self.unsent = ""
            elif kind == "keep" and v and not self.edit.text():
                self.edit.setText(str(v))           # B3: sending again is one key (Enter)
            elif kind == "reply" and v[0] != self.last_reply_at:
                self.last_reply_at = v[0]
                self.reply.setText(one_line(v[1]))
                self.reply.show()
                self.reply_until = now + read_time(v[1])
                self.sent_at = 0.0
        lab = label()                            # (dd): re-read, so a swapped agent's name shows within 2 s
        if now >= self.note_until and self.edit.placeholderText() != lab:
            self.edit.setPlaceholderText(lab)
            self.edit.setToolTip(lab + " and press Enter. Escape clears it.")
            self.icon.setToolTip(lab)
        if now >= self.reply_until and self.reply.isVisible():
            self.reply.hide()
        if self.sent_at:
            self._poll_reply(now)
        hov = hover_on()
        showing = bool(self.host.ui.showing())
        up = box_shown(self.popped_until, self.edit.hasFocus(), self.edit.text(), self.note_until,
                       self.reply_until, now, self.text_mode, always_on(), hov and showing)
        held = box_shown(self.popped_until, self.edit.hasFocus(), self.edit.text(), self.note_until,
                         self.reply_until, now, self.text_mode, always_on(), False)
        icon = icon_shown(showing, up, hov)
        if not bar_here(getattr(self.host.ui, "state", "home")):
            up = icon = False                    # Face only (and the other black modes): no bar; text mode is kept
        if up or icon:
            from PySide6.QtCore import QPoint
            win = self.host.win
            at = win.mapToGlobal(QPoint(0, 0))
            W, H = int(win.width()), int(win.height())
            if getattr(self, "_left_for", None) != (W, H):          # the roll's rule, read once per glass size
                self._left_for, self._left = (W, H), log_left(W, H)
            screen = (at.x(), at.y(), W, H)
            if up:
                self.w.adjustSize()
                x, y, w, h = place(screen, self._left, self.w.sizeHint().height(), bottom_px())
                why: list = []
                y0 = y
                if clear_on():
                    x, y, w, h = clear_of((x, y, w, h), self._controls(at), top=at.y(), why=why)
                if align_on():
                    x, y, w, h = align_pip((x, y, w, h), self._controls(at), max_w=W // 3)
                if (x, y, w, h) != getattr(self, "_placed", None):
                    self._placed = (x, y, w, h)
                    self.log("qt glass: say box at %d,%d %dx%d%s" % (x, y, w, h, (" (lifted from y %d for %s)"
                             % (y0, ", ".join(why))) if why else ""))
                self.w.setGeometry(x, y, w, h)
                to = ""
                if not held and yield_on():
                    try:
                        from PySide6.QtGui import QCursor
                        c = QCursor.pos()
                        to = yields_to((x, y, w, h), key_boxes(self._keys(at)), (c.x(), c.y()))
                    except Exception:  # noqa: BLE001
                        to = ""
                if to != getattr(self, "_yielded", ""):
                    self._yielded = to
                    self.log("qt glass: say box %s" % (("yields to %s" % to) if to else "back"))
                if to:
                    up = False
            else:
                self.icon.adjustSize()
                ih = self.icon.sizeHint()
                x, y, _w, h = place(screen, self._left, ih.height(), bottom_px())
                if align_on():
                    x, y, _w, h = align_pip((x, y, ih.width(), h), self._controls(at), widen=False)
                self.icon.setGeometry(x, y, ih.width(), h)
        if up and not self.w.isVisible():
            self.w.show()                        # shown without activating: never takes the focus by itself
        elif not up and self.w.isVisible():
            self.w.hide()
        if icon and not self.icon.isVisible():
            self.icon.show()
        elif not icon and self.icon.isVisible():
            self.icon.hide()


def discard(bar) -> None:
    """Take the box and the icon off (a host that is going away, or one fault): never one left up on its own."""
    for w in (getattr(bar, "w", None), getattr(bar, "icon", None)):
        if w is None:
            continue
        try:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        except Exception:  # noqa: BLE001
            pass


def attach(host, feed: str, log):
    """The bar on a Menu host, or None (switch off, or it cannot be built: the glass goes on without it)."""
    if not on():
        return None
    try:
        return SayBar(host, feed, log)
    except Exception as e:  # noqa: BLE001
        log(("qt glass: the say bar did not come up (%s: %s)" % (type(e).__name__, e))[:200])
        return None


# ==== TEXT MODE ON THE GLASS (r3, 12-05) ==============================================================================
# His words 07:3x: "think in text only we simply auto hide (minimize) the clock and oracle? Not even allow them to stay
# over logs?" / "they could always undo if they wanted them see thorugh to logs": entering Go to text folds the clock
# (oracle_dot, the clock's own dot) and the vitals block under it (vitals_folded, its own fold) ONCE, by an overlay
# held in memory only (his saved prefs are never written); his click on either fold changes the overlay for this text
# session; leaving text mode drops the overlay, so what he had before is back.
# And: "Take text size down automatically or give it a dial on the box for close up rolling ... Default to system
# size": while Go to text is on the log (and the box) draw at the SYSTEM's text size (GNOME's interface font and its
# text scaling, at the screen's dpi; Qt's application font when GNOME has none); the box's dial (a small slider, its
# word in the hover) sets it from there, kept in the glass's own file wall-say.json beside its prefs.
FOLD_KEYS = ("oracle_dot", "vitals_folded")
PX_MIN, PX_MAX = 9, 48


class _Text:
    def __init__(self):
        self.lock = threading.Lock()
        self.on = False
        self.session = {}
        self.px = None          # the dial's value (px); None = the system size
        self.sys_px = None


TEXT = _Text()


def text_enter() -> None:
    with TEXT.lock:
        TEXT.on = True
        TEXT.session = {k: True for k in FOLD_KEYS}       # minimized once; his click may undo it


def text_leave() -> None:
    with TEXT.lock:
        TEXT.on = False
        TEXT.session = {}


def text_prefs(pref: dict) -> dict:
    """The prefs the picture draws with: his own, with the text session's folds on top while Go to text is on."""
    with TEXT.lock:
        if not TEXT.on or not TEXT.session:
            return pref
        out = dict(pref or {})
        out.update(TEXT.session)
        return out


def fold_click(partial: dict) -> bool:
    """A fold click while Go to text is on changes the session's fold, never his saved prefs. True = taken here."""
    keys = [k for k in (partial or {}) if k in FOLD_KEYS]
    if not keys or len(keys) != len(partial or {}):
        return False
    with TEXT.lock:
        if not TEXT.on:
            return False
        for k in keys:
            TEXT.session[k] = not bool(TEXT.session.get(k))
    return True


def system_text_px(points: float, scale: float = 1.0, dpi: float = 96.0) -> int:
    """Points at a text scaling and a dpi, in pixels. Pure."""
    return int(round(max(1.0, float(points)) * max(0.5, float(scale or 1.0)) * max(48.0, float(dpi or 96.0)) / 72.0))


def _gsettings(key: str) -> str:
    import shutil
    import subprocess
    if not shutil.which("gsettings"):
        return ""
    try:
        return subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", key], capture_output=True,
                              text=True, timeout=1.0).stdout.strip().strip("'\"")
    except Exception:  # noqa: BLE001
        return ""


# A TOUCH BIGGER THAN HIS TERMINAL (12-05, his words: "just like cli i guess maye a touch bigger"): the size Go to text
# starts at is the desktop's MONOSPACE font (the terminal's) plus TEXT_PLUS_PT, at the text scaling and the screen's dpi;
# without GNOME's monospace setting, its interface font plus the same; else Qt's fixed font plus the same; else 15 px.
# His own slider setting (wall-say.json) always wins over this default.
TEXT_PLUS_PT = 1.0


def _pts_of(name: str):
    try:
        return float(str(name).split()[-1]) if name else None
    except ValueError:
        return None


def read_system_px() -> int:
    """Go to text's first size in px: GNOME's monospace-font-name size + TEXT_PLUS_PT, x text-scaling-factor at the
    screen's dpi; else font-name's size + TEXT_PLUS_PT; else Qt's fixed font + TEXT_PLUS_PT; else 15."""
    dpi = 96.0
    pts = None
    try:
        from PySide6.QtGui import QFontDatabase, QGuiApplication
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            dpi = float(scr.logicalDotsPerInchY() or 96.0)
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if f.pointSizeF() > 0:
            pts = float(f.pointSizeF())
    except Exception:  # noqa: BLE001
        pass
    g_pts = _pts_of(_gsettings("monospace-font-name")) or _pts_of(_gsettings("font-name"))
    try:
        scale = float(_gsettings("text-scaling-factor") or 1.0)
    except ValueError:
        scale = 1.0
    if g_pts:
        return system_text_px(g_pts + TEXT_PLUS_PT, scale, dpi)
    if pts:
        return system_text_px(pts + TEXT_PLUS_PT, 1.0, dpi)
    return 15


def prefs_file():
    p = os.environ.get("HOUSE_WALL_QT_SAY_PREFS")
    if p:
        from pathlib import Path
        return Path(p)
    try:
        import house_wall_prefs
        return house_wall_prefs.PATH.parent / "wall-say.json"
    except Exception:  # noqa: BLE001
        from pathlib import Path
        try:                                        # the kit's own state home (no house folder named in a kit file)
            import crissa_home
            return Path(crissa_home.HOME) / "wall-say.json"
        except Exception:  # noqa: BLE001
            return Path.home() / "wall-say.json"


def load_px():
    try:
        v = json.loads(prefs_file().read_text(encoding="utf-8")).get("text_px")
        return None if v is None else int(max(PX_MIN, min(PX_MAX, int(v))))
    except Exception:  # noqa: BLE001
        return None


def save_px(px: int) -> None:
    f = prefs_file()
    try:
        cur = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        cur = {}
    cur = cur if isinstance(cur, dict) else {}
    cur["text_px"] = int(px)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur), encoding="utf-8")
    tmp.replace(f)


def log_px():
    """The log's text size while Go to text is on (px), or None (the room size)."""
    with TEXT.lock:
        if not TEXT.on:
            return None
        return TEXT.px or TEXT.sys_px


# ==== THE LOG'S HOLD AND FLING (r3, 12-05) ===========================================================================
# His words 07:0x: "and make logs so a left click freezes and can fling the roll either way". A left click on the
# on-picture log FREEZES it (it stops advancing; a new line does not move it); while frozen a drag moves it through its
# history (the last HIST lines) and a let-go flings on with a little momentum; a second click, or IDLE_S without a
# touch, lets it go back to live. PRIOR WORK: the Tk Wall's roll has no hold of its own; its one scroll rule is the
# LETTER's wheel (doc_placement.wheel_scroll: STEP_LINES = 3 lines a notch, clamped to the text), reused here for the
# wheel over the frozen log. Kill: HOUSE_WALL_QT_LOG_HOLD=0.
HIST = 200
IDLE_S = 15.0           # his word 12-05 13:27: a frozen log rolls again after 15 s with no action
STEP_LINES = 3
FLING_HALF_S = 0.35     # momentum halves this often
EASE_HALF_S = 0.04      # the wheel's ease: the remaining distance halves this often (HOUSE_WALL_QT_LOG_SMOOTH)
DRAG_PX = 4             # a press that moves less than this is a click
# 15 Dec, his words: 'i can't drag logs while printing' / 'dragging now that it is not full. Maybe allow it to generate in
# background if scroll paused or moved below the line' / 'maybe double click brings to live?' / 'or 5 sec timeout?'.
# (1) a freeze takes a SNAPSHOT of the kept history: lines printed while he holds the view are kept in the background and never
# move his view or its reach (before, every printed line re-measured the reach and a full history evicted its oldest line, so the
# view crept back to the tail); (2) a quick second press is a double click = live at once; (3) RETURN_S (5) with no touch
# and the view glides back to the live tail by itself, never while he holds a drag. HOUSE_WALL_QT_LOG_RETURN_S (0 = off: the
# 15 s rule only).
DOUBLE_S = 0.45
GLIDE_HALF_S = 0.12


def return_s(env=None) -> float:
    e = os.environ if env is None else env
    try:
        return float(e.get("HOUSE_WALL_QT_LOG_RETURN_S", "5"))
    except (TypeError, ValueError):
        return 5.0


def log_smooth_on(env=None) -> bool:
    """HOUSE_WALL_QT_LOG_SMOOTH=1 (14 Dec, dark: default 0 = as today). The roll is drawn between the chrome pass's sleeps (15 a
    second live, 30 while it is dragged or flung) and the wheel eases to its target instead of jumping a notch."""
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_LOG_SMOOTH", "0")).strip().lower() in ("1", "true", "yes", "on")


def log_hold_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_LOG_HOLD", "1")).strip().lower() not in ("0", "off", "false", "no")


class LogHold:
    def __init__(self):
        self.lock = threading.Lock()
        self.frozen = False
        self.t_freeze = 0.0
        self.offset = 0.0       # px back into the past (a drag down = older lines come into view)
        self.max_px = 0.0
        self.speed = 0.0        # px a second the roll climbs, as the last draw knew it (lets a press measure at once)
        self.measured = False   # max_px is known for THIS freeze (14 Dec: a first drag was clamped to 0 until the first draw)
        self.ease = False       # the wheel eases to a target (HOUSE_WALL_QT_LOG_SMOOTH), else it jumps a notch
        self.target = None      # px the wheel is easing toward
        self.report = ""        # one plain line when a drag ends: what the owner's log shows of it
        self.v = 0.0
        self.touch = 0.0
        self.drag_y = None
        self.drag_t = 0.0
        self.moved = False
        self.froze_now = False
        self.box = None         # (x0, y0, x1, y1) of the log on the glass, from the last draw
        self.line_px = 20.0
        self.hist = deque(maxlen=HIST)
        self._ids = set()
        self.snap = None        # the kept history as it stood at the freeze: the held view reads this, never the growing hist
        self.gliding = False    # the 5 s return: the view eases back to the tail
        self.last_press = 0.0

    def inside(self, x, y) -> bool:
        b = self.box
        return bool(b) and b[0] <= float(x) <= b[2] and b[1] <= float(y) <= b[3]

    def _clamp(self) -> None:
        # 14 Dec live run: a press freezes at once but the history's reach is only measured by the next draw (a sixth of a
        # second on). A press-and-drag as one gesture met max_px 0 and was thrown away whole. Until it is measured, only
        # the lower end holds; the draw clamps the top.
        top = float(self.max_px) if self.measured else float("inf")
        self.offset = max(0.0, min(top, self.offset))

    def _measure(self, speed: float) -> None:
        """How far back the kept history reaches, in px, at this roll speed (call under the lock)."""
        at = self.t_freeze - self.offset / max(1e-6, float(speed))
        oldest = min((float(ln.get("at") or at) for ln in (self.snap if self.snap is not None else self.hist)), default=at)
        self.max_px = max(0.0, (self.t_freeze - oldest) * float(speed))
        self.measured = True

    def moving(self) -> bool:
        """Frozen and being dragged or flung: the glass draws the roll at once, not at its idle rate."""
        return bool(self.frozen and ((self.drag_y is not None and self.moved) or abs(self.v) > 1.0 or self.target is not None))

    def press(self, x, y, now=None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            if not self.inside(x, y):
                return False
            if self.frozen and 0.0 < now - self.last_press <= DOUBLE_S and self.drag_y is None:
                self._live()                       # a double click: live at once, following again
                self.last_press = 0.0
                self.froze_now = False
                self.drag_y, self.moved = None, False
                self.touch = now
                return True
            self.last_press = now
            self.gliding = False
            if not self.frozen:
                self.frozen, self.t_freeze, self.offset, self.v = True, now, 0.0, 0.0
                self.snap = list(self.hist)
                self.froze_now = True
                self.measured = False
                if self.speed > 0.0:
                    self._measure(self.speed)
            else:
                self.froze_now = False
            self.drag_y, self.drag_t, self.moved, self.touch = float(y), now, False, now
            self.v = 0.0
            self.target = None
            return True

    def drag(self, x, y, now=None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            if not self.frozen or self.drag_y is None:
                return False
            dy = float(y) - self.drag_y
            if abs(dy) >= DRAG_PX or self.moved:
                self.moved = True
                self.gliding = False
                self.offset += dy
                self._clamp()
                dt = max(1e-3, now - self.drag_t)
                self.v = dy / dt
                self.drag_y, self.drag_t = float(y), now
            self.touch = now
            return True

    def release(self, x=None, y=None, now=None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            if self.drag_y is None:
                return False
            self.report = ""
            if not self.moved and not self.froze_now:
                self._live()                    # a second click: back to live
            elif not self.moved:
                self.v = 0.0
            elif self.moved:
                self.report = "the log moved %d px, history %d lines (reaches %d px, fling %d px/s)" % (
                    int(self.offset), len(self.hist), int(self.max_px if self.measured else 0), int(self.v))
            if now - self.drag_t > 0.15:
                self.v = 0.0                    # held still before the let-go: no fling
            self.drag_y = None
            self.froze_now = False
            self.touch = now
            return True

    def wheel(self, x, y, up: bool, now=None) -> bool:
        now = time.time() if now is None else now
        with self.lock:
            if not self.frozen or not self.inside(x, y):
                return False
            step = (STEP_LINES if up else -STEP_LINES) * self.line_px
            self.gliding = False
            if self.ease:
                base = self.offset if self.target is None else self.target
                top = float(self.max_px) if self.measured else float("inf")
                self.target = max(0.0, min(top, base + step))
                self.v, self.touch = 0.0, now
                return True
            self.offset += step
            self._clamp()
            self.v, self.touch = 0.0, now
            return True

    def _live(self) -> None:
        self.frozen, self.offset, self.v, self.drag_y, self.moved = False, 0.0, 0.0, None, False
        self.target = None
        self.snap = None
        self.gliding = False

    def new_below(self) -> int:
        """How many lines printed since the freeze (kept in the background). No mark is drawn for it today."""
        with self.lock:
            return sum(1 for ln in self.hist if float(ln.get("at") or 0) > self.t_freeze) if self.frozen else 0

    def tick(self, now, dt) -> None:
        with self.lock:
            if not self.frozen:
                return
            rs = return_s()
            if (rs > 0 and not self.gliding and self.drag_y is None and now - self.touch > rs):
                self.gliding, self.target, self.v = True, None, 0.0       # 5 s of no touch: glide back to the tail
            if self.gliding:
                if self.drag_y is not None:
                    self.gliding = False
                else:
                    self.offset *= 0.5 ** (dt / GLIDE_HALF_S)
                    if self.offset < 0.5:
                        self._live()
                    return
            if self.target is not None and self.drag_y is None:
                diff = self.target - self.offset
                if abs(diff) < 0.5:
                    self.offset, self.target = self.target, None
                else:
                    self.offset += diff * (1.0 - 0.5 ** (dt / EASE_HALF_S))
                    self._clamp()
                self.touch = now
            if self.drag_y is None and abs(self.v) > 1.0:
                self.offset += self.v * dt
                self._clamp()
                self.v *= 0.5 ** (dt / FLING_HALF_S)
                if abs(self.v) < 8.0 or self.offset in (0.0, float(self.max_px)):
                    self.v = 0.0
            if now - self.touch > IDLE_S:       # also with a press whose let-go never arrived (it could stay frozen)
                self._live()

    def keep(self, lines) -> None:
        """The roll's lines as they come: kept HIST deep for the hold (the roll itself forgets after one crossing)."""
        for ln in lines or ():
            if id(ln) not in self._ids:
                if len(self.hist) == self.hist.maxlen:
                    self._ids.discard(id(self.hist[0]))
                self.hist.append(ln)
                self._ids.add(id(ln))

    def view(self, speed: float):
        """(lines, now) to draw while frozen, or None (live). Pure on its state."""
        with self.lock:
            if not self.frozen:
                return None
            self.speed = float(speed)
            self._measure(speed)
            self._clamp()
            at = self.t_freeze - self.offset / max(1e-6, float(speed))
            src = self.snap if self.snap is not None else self.hist
            lines = [dict(ln, open=False) for ln in src if float(ln.get("at") or 0) <= at]
            return lines, at


LOG = LogHold()


def paint_roll(roll, gh, t0, pref, draw_kw: dict):
    """The glass's roll draw with the hold and the text size: returns the picture. Live = the roll as it was."""
    import house_wall_ascii_render as R
    px = log_px()
    if px:
        draw_kw = dict(draw_kw, said_px=float(px))
    if not log_hold_on():
        return roll.draw(gh, t0, pref, **draw_kw)
    LOG.keep(roll.lines)
    LOG.ease = log_smooth_on()
    dt = max(0.0, min(0.5, t0 - getattr(LOG, "_ticked", t0)))
    LOG._ticked = t0
    LOG.tick(t0, dt)
    speed = gh.H / R.ROLL_CROSS_S
    view = LOG.view(speed)
    if view is None:
        im = roll.draw(gh, t0, pref, **draw_kw)
    else:
        saved = roll.lines
        roll.lines = view[0]
        try:
            im = roll.draw(gh, view[1], pref, **draw_kw)
        finally:
            roll.lines = saved
    seen = [p for p in (roll.placed or []) if p[3] > 0.05]
    floor = roll.floor(gh)
    if seen:
        left = log_left(gh.W, gh.H)
        LOG.box = (left - 8.0, min(p[1] for p in seen) - 4.0, gh.W * 0.25 + 16.0, floor + 4.0)
        LOG.line_px = float(px or gh.u) * 1.32
    elif view is None:
        LOG.box = None
    return im
