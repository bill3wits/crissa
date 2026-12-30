"""ONE ROAD FOR A TURN (build 26, cut blocker B3; crissa-28 on 95's ruling, 2026-12-05).

A line TYPED to her (the glass's say bar, the player's /v1/ask) was her player's own Connect conversation: the display
tool only, another conversation thread, no memory, no reading, no knowledge, no skills. His words: "If they mute her
voice and need silence, they can type as needed for work to get done". Now a typed turn enters the bridge's own turn path
(POST /v1/turn {text, by, speak}): the same brain call, tools, history and memory as a heard turn. It skips only what
belongs to sound (the name / wake gate, the Listening-paused gate, barge, echo checks). `speak: false` (Go to text) = the
same turn, the reply returned as text: nothing voiced, no mouth.

WHO A TYPED TURN IS (95's ruling (B), 12-05; one function, `level_for`):
  1. Security ID-only / Off: his ("bau"). No note, no camera.
  2. Secure with his face holding the desk (presence's user plane: seen now, authed, or the sticky face): his ("bau").
  3. Secure with no face (headcount 0, the camera blind, presence down): NOTHING goes to her brain and nothing is logged
     as a guest's turn; the glass shows LOOK_NOTE and keeps his words in the box.
  4. Secure with a face seen that is not his: "guest", exactly as a spoken guest turn (no tools).
A typed turn is never weaker nor stronger than a spoken one under Secure. Condition 2 depends on the camera lease-keep
under Secure, still unproven on a real camera (fault list 12-05).

Switch EAR_BRIDGE_TYPED_TURN (default on; 0 = no route: the player keeps its Connect road).
"""
from __future__ import annotations

import os
import threading

LOOK_NOTE = "Look at the camera, then press Enter again."
WAIT_S = 120.0                                  # the longest a typed turn's caller waits for her reply


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_TYPED_TURN", "1")).strip().lower() not in ("0", "off", "false", "no")


def user_plane(presence: dict) -> bool:
    """His face holds the desk: presence's own user plane (the same reading authorize() uses). Pure."""
    p = presence if isinstance(presence, dict) else {}
    user = p.get("user") if isinstance(p.get("user"), dict) else {}
    return bool(p.get("user_auth") or user.get("auth") or p.get("user_present") or user.get("user_present")
                or p.get("user_face_sticky") or user.get("user_face_sticky"))


def face_seen(presence: dict) -> bool:
    """Someone is at the camera (headcount over 0, presence answering). Pure."""
    p = presence if isinstance(presence, dict) else {}
    if p.get("error") and p.get("headcount") is None:
        return False
    try:
        return int(p.get("headcount") or 0) > 0
    except (TypeError, ValueError):
        return False


def by_allowed(by: str, env=None) -> bool:
    """R1 (95, 12-05): /v1/turn takes only the desk's own text boxes (EAR_BRIDGE_TYPED_TURN_BY, comma list, default
    'glass'): a new caller is ruled in, never drifts in. Pure but for the env."""
    e = os.environ if env is None else env
    allow = {x.strip().lower() for x in str(e.get("EAR_BRIDGE_TYPED_TURN_BY", "glass")).split(",") if x.strip()}
    return str(by or "").strip().lower() in allow


# HIS WORDS 12-05 09:1x (to 95): "If no face maybe treat as guest? Respond that no presence was detected so intrusion
# defense activated as Guest mode until a face is snapped and stored" / "As a security intrusion attempt" / "If secure
# off everyone is User but checking for a face might make sense ... any face will do but must be a face". 95's ruling:
NOFACE_NOTE = "No one at the camera: Guest mode until I see a face."


def noface_mode(env=None) -> str:
    """Secure + no face: 'guest' (default: sent at the guest level, the note, one intrusion strike) | 'look' (the first
    rule: nothing sent, LOOK_NOTE). EAR_BRIDGE_TYPED_NOFACE."""
    e = os.environ if env is None else env
    return "look" if str(e.get("EAR_BRIDGE_TYPED_NOFACE", "guest")).strip().lower() == "look" else "guest"


def face_check_on(env=None) -> bool:
    """Security OFF / ID-only with a camera answering: a typed turn is the User's only with A face at the camera (any
    face). EAR_BRIDGE_TYPED_FACE_CHECK (default on; 0 = everyone is the User, as before)."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_TYPED_FACE_CHECK", "1")).strip().lower() not in ("0", "off", "false", "no")


def presence_answers(presence: dict) -> bool:
    """The camera side answered (a headcount came back). Presence down = no camera to ask. Pure."""
    p = presence if isinstance(presence, dict) else {}
    return not p.get("error") and p.get("headcount") is not None


def decide(presence: dict, gating: bool, env=None) -> dict:
    """Who typed it: {level: bau | guest | look, note: str, strike: bool}. Pure but for the switches.
      Secure: his face (now or sticky) = his; a face not his = guest; NO face = guest + NOFACE_NOTE + one intrusion
      strike (presence down: guest + the note, no strike: nobody can be counted); EAR_BRIDGE_TYPED_NOFACE=look = the old
      'nothing sent'.
      Secure off / ID-only: with the face check on and the camera answering, any face = the User; no face = guest +
      the note, NO strike (he switched security off); no camera answering = the User, as before."""
    if gating:
        if user_plane(presence):
            return {"level": "bau", "note": "", "strike": False}
        if face_seen(presence):
            return {"level": "guest", "note": "", "strike": False}
        if noface_mode(env) == "look":
            return {"level": "look", "note": LOOK_NOTE, "strike": False}
        return {"level": "guest", "note": NOFACE_NOTE, "strike": presence_answers(presence)}
    if face_check_on(env) and presence_answers(presence):
        if face_seen(presence) or user_plane(presence):
            return {"level": "bau", "note": "", "strike": False}
        return {"level": "guest", "note": NOFACE_NOTE, "strike": False}
    return {"level": "bau", "note": "", "strike": False}


# NO CAMERA, A TYPED LINE (12-27, S86; the User: "typed line needs his password once per session"; CRISSA_EXPORT_NO_CAMERA = report |
# password | voice | 0). On a computer whose camera does not answer, decide() above returns the User for anyone who types. When the
# switch acts (password or voice: a typed line has no voice, so both ask the same), a typed line there is a guest (polite talk, no
# tools) until the login password was given once this session. Not under Security Off (no identity checks at all), never for a
# verdict that is already a guest, and never when a camera answers. report / 0 = the verdict as it was.
def no_camera_adjust(d: dict, presence: dict, security_mode: str, env=None, home=None) -> dict:
    try:
        import crissa_export_no_camera as X
        if d.get("level") != "bau" or str(security_mode or "") == "off" or X.camera_state(presence, env) != "none":
            return d                                  # only the FACT "no camera": presence down or unknown = the verdict as it was
        m = X.mode(home, env, state="none")
        if not X.acts(m) or X.proven():
            return d
        return {"level": "guest", "note": X.PROOF_NOTE, "strike": False}
    except Exception:  # noqa: BLE001 - never a new refusal from a failed read
        return d


# 12-05 09:24 (95, his "just like voice"): his camera rests on the DOOR, so headcount is 0 while he types at the desk.
# Before a no-face verdict under Secure, ONE silent desk face hunt (the spoken road's _ensure_auth_for_command, no voice);
# the box's note line reads HUNT_NOTE meanwhile (GET /v1/turn phase "hunting").
HUNT_NOTE = "Looking for you…"


def hunt_on(env=None) -> bool:
    """EAR_BRIDGE_TYPED_HUNT (default on; 0 = the verdict straight from presence, as the 09:22 layer)."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_TYPED_HUNT", "1")).strip().lower() not in ("0", "off", "false", "no")


def hunt_s(env=None) -> float:
    """The longest the hunt may take (EAR_BRIDGE_TYPED_HUNT_S, default 10, 2..30): the spoken road waits up to 90."""
    e = os.environ if env is None else env
    try:
        v = float(e.get("EAR_BRIDGE_TYPED_HUNT_S", "10") or 10)
    except (TypeError, ValueError):
        v = 10.0
    return max(2.0, min(30.0, v))


def hunt_cooldown_s(env=None) -> float:
    """95 09:31: after a hunt that found NO ONE, further no-face typed lines take the verdict straight from presence for
    this long (no camera move): nothing on the machine may keep the door camera looking at an empty desk.
    EAR_BRIDGE_TYPED_HUNT_COOLDOWN_S (default 60, 0..3600)."""
    e = os.environ if env is None else env
    try:
        v = float(e.get("EAR_BRIDGE_TYPED_HUNT_COOLDOWN_S", "60") or 60)
    except (TypeError, ValueError):
        v = 60.0
    return max(0.0, min(3600.0, v))


class HuntGuard:
    """ONE hunt at a time (held until presence's own call returns, not only the bridge's 10 s wait) and the cool-down
    after an empty one. Clock injected for tests."""

    def __init__(self, clock=None) -> None:
        import time as _t
        self.clock = clock or _t.time
        self.lock = threading.Lock()
        self.running = False
        self.empty_at = None

    def start(self) -> bool:
        with self.lock:
            if self.running:
                return False
            self.running = True
            return True

    def done(self, found: bool) -> None:
        with self.lock:
            self.running = False
            self.empty_at = None if found else self.clock()

    def cooling(self) -> bool:
        with self.lock:
            return self.empty_at is not None and self.clock() - self.empty_at < hunt_cooldown_s()


HUNT = HuntGuard()


def wants_hunt(d: dict, gating: bool, presence: dict) -> bool:
    """A no-face verdict under Secure with the camera answering: hunt once before it stands. Pure."""
    return bool(gating and d.get("note") == NOFACE_NOTE and presence_answers(presence) and hunt_on())


def hunt_reply_log_on(env=None) -> bool:
    """Fault (v), 12-05: log presence's hunt reply in full (EAR_BRIDGE_TYPED_HUNT_REPLY_LOG, default on)."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_TYPED_HUNT_REPLY_LOG", "1")).strip().lower() not in ("0", "off", "false", "no")


def reply_for_log(r, limit: int = 4000):
    """Presence's reply as a log value: the dict itself (JSON-safe, no picture bytes), cut at `limit` characters of
    JSON; None stays None. Pure."""
    import json as _json
    if not isinstance(r, dict):
        return r if r is None else str(r)[:200]
    try:
        text = _json.dumps(r, default=str)
    except (TypeError, ValueError):
        return {"unlogged": type(r).__name__}
    if len(text) <= limit:
        return _json.loads(text)
    return {"cut": text[:limit]}


def level_for(presence: dict, gating: bool, env=None) -> str:
    """The level alone (decide's)."""
    return decide(presence, gating, env)["level"]


class Turn:
    """The typed turn in flight (at most one): its cancel token, whether it is voiced, what she 'said', her reply."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.token = None
        self.speak = True
        self.parts: list[str] = []
        self.reply = ""
        self.done = threading.Event()
        self.phase = ""                         # "hunting" while the silent face hunt runs (GET /v1/turn)
        self.hunt_t0 = None                     # build 26 (guest stand-ins): when this line's desk look started
        self.visitor_note = ""                  # build 26: "Visitor recorded." for a text-only turn's note line

    def begin(self, token: int, speak: bool) -> None:
        with self.lock:
            self.token, self.speak, self.parts, self.reply = int(token), bool(speak), [], ""
            self.done = threading.Event()
            self.visitor_note = ""

    def text_only(self, token) -> bool:
        """Is the turn with this cancel token a typed one that is not voiced?"""
        return self.token is not None and not self.speak and token == self.token

    def collect(self, text: str) -> None:
        with self.lock:
            self.parts.append(str(text).strip())

    def finish(self, reply: str = "") -> None:
        with self.lock:
            if self.token is None:
                return
            self.reply = str(reply or "").strip() or " ".join(x for x in self.parts if x).strip()
            self.token = None
            self.done.set()

    def wait(self, timeout: float = WAIT_S) -> str:
        ok = self.done.wait(timeout)
        return self.reply if ok else ""


TURN = Turn()
