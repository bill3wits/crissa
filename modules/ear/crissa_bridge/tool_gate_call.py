"""The bridge's side of the tools pack's Office gate (build 29, 12-14). The pure decision is modules/tools/tool_gate.py; this file reads
the state (the privacy mode, the open documents, the manifests) and keeps the report file. DARK by arming: CRISSA_TOOL_GATE = report
(kit default: log what WOULD be refused, one line each, to <home>/logs/tool-gate-report.jsonl; nothing is refused by this gate) | enforce | off.

Two doors:
  decide_call(name, args, who)   the main road (display_call._run): None = go on, else the sentence that is the tool's result.
                                 Acts only in `enforce`; in `report` it writes the line and returns None.
  leaf_refusal(tool, effect)     the leaves (own_tools fetchers, reading_source's web steps, skill save, todo add, add_document):
                                 NOT armed by the gate switch, they are plain fixes inside part Q's lock: with CRISSA_PRIVACY_MODE on, Office and a
                                 document open (or the state unreadable) the leaf refuses by itself. Off the privacy switch: always None.
FAIL CLOSED: in Office, an unreadable state, an unloadable gate module or an unreadable manifest refuses. In Home nothing changes.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time

from . import privacy_calls
from .home import HOME, PACK_ROOT

_TOOLS_DIR = PACK_ROOT / "modules" / "tools"
_CACHE: dict = {"perms": None, "mtime": None}


def _gate():
    try:
        d = str(_TOOLS_DIR)
        if d not in sys.path:
            sys.path.insert(0, d)
        import tool_gate
        return tool_gate
    except Exception:  # noqa: BLE001
        return None


def state() -> tuple:
    """(mode, document_open, readable). Home and the switch off: ('home', False, True)."""
    if not privacy_calls.on():
        return "home", False, True
    m = privacy_calls._mod()
    if m is None:
        return "office", True, False
    try:
        if hasattr(m, "unreadable") and m.fail_closed() and m.unreadable(privacy_calls.HOME):
            return "office", True, False          # (build 31) the state file is there and cannot be read: Office could be in force
        mode = str(m.mode(privacy_calls.HOME))
        docs = bool(m.documents_open(privacy_calls.HOME)) or bool(privacy_calls._UNRECORDED["n"])
        return mode, docs, True
    except Exception:  # noqa: BLE001
        return "office", True, False


def permissions() -> dict:
    """{tool name: permissions or None}, read from the manifests (modules/tools and <home>/tools.d), then the local settings' tool_permissions, cached by folder time."""
    g = _gate()
    if g is None:
        return {}
    folders = [_TOOLS_DIR, HOME / "tools.d"]
    key = []
    for f in folders + [HOME / "tools" / "settings.json"]:
        try:
            key.append(f.stat().st_mtime_ns)
        except OSError:
            key.append(0)
    if _CACHE["perms"] is None or _CACHE["mtime"] != key:
        _CACHE["perms"] = g.merge_local(g.load_manifests(folders), g.read_local(HOME))      # (12-14) manifests first, then the local settings' tool_permissions
        _CACHE["mtime"] = key
    return _CACHE["perms"]


def opens_names() -> tuple:
    """The tools whose call opens a document, derived from the manifests (reads_local + opens_document). Empty = the module is
    missing: the caller keeps its own list."""
    g = _gate()
    return g.opens_tools(permissions()) if g is not None else ()


def lock_on_read(name: str) -> str:
    """(build 31) 'call' | 'own_text' | 'never' | '': when this tool starts the Office lock as a reader of local text, from its
    declaration (tool_gate.lock_on_read). A tool nobody declared, or a gate module that cannot be loaded: 'call'."""
    g = _gate()
    if g is None or not hasattr(g, "lock_on_read"):
        return "call"
    return g.lock_on_read(permissions().get(str(name or "")))


def places() -> dict:
    """The tools pack's local settings, read through the file skill's reader (<state home>/tools/settings.json over config/file-skill.json):
    {"vault": [...], "share": [...], "matter": path|None, "yes_holder": str}. Never raises; {} when the reader is not there."""
    try:
        from . import file_skill_call as F
        c = F.config()
        m = F.matter_folder()
        return {"vault": [str(x) for x in F.vault_roots()], "share": [str(x) for x in F.share_roots()],
                "matter": str(m) if m else None, "yes_holder": str(c.get("who_holds_the_yes") or "user")}
    except Exception:  # noqa: BLE001
        return {}


def _where() -> str:
    p = places()
    if not p:
        return ""
    return "the Share" + (" or the open matter folder" if p.get("matter") else "")


def _report(name: str, args, d, who: str) -> None:
    try:
        p = HOME / "logs" / "tool-gate-report.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "would": d.action, "tool": name, "why": d.why, "who": who,
                "args": sorted(args) if isinstance(args, dict) else [], "yes_holder": places().get("yes_holder", "")}      # the argument NAMES only, never their text
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except Exception:  # noqa: BLE001
        pass


# FRESH FACE FOR EXPORTS (b30 12-17; tool_gate.decide_export, CRISSA_EXPORT_FRESH_FACE = report | 1 | 0): every call passes here
# first. The bridge sets the readers at its start (FACE_NOW -> (fresh, age), ROOM_SECURE -> bool for the reading roads, LOOK_ASK(why)
# turns the camera); unset or failing, the face is not fresh (an export fails closed when on). Secure never counts here. Report: the call goes, and
# <home>/logs/tool-gate-report.jsonl gets a row {check: export_face, would: needs_face}.
FACE_NOW = None
ROOM_SECURE = None
LOOK_ASK = None
# (12-27, S86, CRISSA_EXPORT_NO_CAMERA) NO_CAMERA_NOW -> True when the camera does not answer right now (read at the call: presence's
# own answer, 1.5 s at most). VOICE_STAMP -> True when THIS turn's voice matched the User's at the everyday bar (never a typed line); it
# is asked ONCE, when the turn is noted (note_turn), so the stamp belongs to the turn that makes the call. Unset = a camera answers /
# no voice match: the face rule as it was.
NO_CAMERA_NOW = None
VOICE_STAMP = None


def _call(f, default):
    try:
        return f() if f is not None else default
    except Exception:  # noqa: BLE001
        return default


# THE SECURE ROOM (RULE 1; his 12-17 ~09:3x-09:4x: "speech and display are types of exports that need secure room"; "Make her
# request room Secure to use display secure doc. Then anyone walks in it obscures screen"; "if Office wants to relieve the care then
# Double Secure"): ONE OF HIS DOCUMENTS said aloud or shown on the screen needs the room Secure (Secure or Double Secure; ROOM_SECURE).
# Not Secure: nothing is said or shown, one line asks for the room to be made Secure. Which text is his: the lines of every local
# document a tool opened are kept as fingerprints (note_local_text, this process only, never the text) and a text whose sentences
# match them is his (is_local_text). A shown one is marked `secure` on the card (mark_secure) so the Wall hides its text when the
# room stops being Secure. Switch CRISSA_SECURE_ROOM_DOCS: report (default: a row, nothing held) | 1 | 0. No face check: grace and
# the room's flag decide.
ROOM_TOOL_LINE = ("NOT DONE: this is one of the User's own documents, and the room is not Secure. Nothing was shown. Ask the User "
                  "to turn Secure on (the Secure key), then show it.")
ROOM_SAY_LINE = "That is one of your own documents. Make the room Secure first, with the Secure key, then ask me again."
_LOCAL: dict = {}
_LOCAL_CAP = 20000
_CHUNK = __import__("re").compile(r"[.!?\n]+")


def _rules() -> dict:
    """The Privacy row's choice (lib/crissa_privacy_mode.rules): Home = only the fresh face for exports; Office = both rules.
    The privacy switch off (no row) = Home. Unreadable = both (the safer side)."""
    if not privacy_calls.on():
        return {"secure_room": False, "fresh_face_exports": True}
    m = privacy_calls._mod()
    try:
        return dict(m.rules(privacy_calls.HOME)) if m is not None and hasattr(m, "rules") else \
            {"secure_room": state()[0] == "office", "fresh_face_exports": True}
    except Exception:  # noqa: BLE001
        return {"secure_room": True, "fresh_face_exports": True}


def secure_room_mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_SECURE_ROOM_DOCS", "report")).strip().lower()
    return "on" if v in ("1", "true", "yes", "on") else "off" if v in ("0", "false", "no", "off", "") else "report"


def _chunks(text: str) -> list:
    import hashlib
    out = []
    for c in _CHUNK.split(str(text or "")[:400000]):
        c = " ".join(c.lower().split())
        if len(c) >= 24:
            out.append(hashlib.sha1(c.encode("utf-8")).hexdigest()[:16])
    return out


def note_local_text(ran) -> int:
    """Fingerprint the results of this round's calls that open a local document. Returns how many were kept."""
    perms, n = permissions(), 0
    for c in ran or []:
        if not isinstance(c, dict) or not (perms.get(str(c.get("name") or "")) or {}).get("opens_document"):
            continue
        res = str(c.get("result") or "")
        if res.startswith("NOT DONE"):
            continue
        for h in _chunks(res):
            _LOCAL[h] = time.time()
            n += 1
    if len(_LOCAL) > _LOCAL_CAP:
        for h, _t in sorted(_LOCAL.items(), key=lambda kv: kv[1])[: len(_LOCAL) - _LOCAL_CAP]:
            _LOCAL.pop(h, None)
    return n


def is_local_text(text: str) -> bool:
    """True when the text is (a part of) one of his opened documents: 3 or more of its sentences, or a third of them, match."""
    cs = _chunks(text)
    if not cs or not _LOCAL:
        return False
    hits = sum(1 for h in cs if h in _LOCAL)
    return hits >= 3 or hits * 3 >= len(cs)


def _shows_document(name: str, args) -> bool:
    a = args if isinstance(args, dict) else {}
    return str(name or "") == "display" and str(a.get("what") or "document") == "document" and bool(str(a.get("text") or "").strip())


def secure_room_check(road: str, text: str = "", line: str = ROOM_SAY_LINE):
    """None = say it / show it. Else the line instead (only when CRISSA_SECURE_ROOM_DOCS=1). Report: a row, None."""
    mode_sw = secure_room_mode()
    if mode_sw == "off" or not _rules().get("secure_room") or bool(_call(ROOM_SECURE, False)):
        return None                                   # Home: never asked (an Office rule)
    _report_row({"check": "secure_room", "mode": mode_sw, "would": "needs_secure_room", "road": road, "chars": len(str(text or ""))})
    return line if mode_sw == "on" else None


def mark_secure(name: str, args) -> bool:
    """A shown document that is one of his: the card carries secure=true (the Wall hides it if the room stops being Secure)."""
    if secure_room_mode() != "off" and _shows_document(name, args) and is_local_text(args.get("text")):
        args["secure"] = True
        return True
    return False


# EXPORT LISTS (his 12-17 ~09:5x: "the normal cases of exports need the FF each export or list of approvals maybe good too if
# many"): each export is checked on its own; when several are due together (a job's outputs, a batch of files) ONE list (what,
# where to: describe_list) is shown and ONE fresh face approves it (approve_list); each item on it goes once, within LIST_TTL_S;
# anything not on it is checked alone. A background job's exporting step (who="job") never turns the camera itself: it waits for
# its list. (No job step exports yet: fill_template writes inside its confined folders.)
LIST_TTL_S = 600.0
EXPORT_LISTS: list = []
WHERE_TO = {"web_search": "a web search", "web_read": "a web page", "web_read_deep": "web pages", "display": "a web page or lookup",
            "add_document": "a web address", "team": "the team", "update_item": "the team's board", "wall_ask": "the connected agent",
            "render": "the render runner"}


def _item_key(name: str, args) -> str:
    import hashlib
    raw = json.dumps({"t": str(name or ""), "a": args if isinstance(args, dict) else {}}, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def describe_list(items) -> str:
    """The list shown before one approval: 'what, where to', one line each (the tool's name and where its words go, never the text)."""
    return "\n".join("%d. %s, to %s" % (i + 1, str(n), WHERE_TO.get(str(n), "outside this computer"))
                      for i, (n, _a) in enumerate(items or []))


def approve_list(items, now: float | None = None) -> dict:
    """ONE fresh face approves the whole list. {'ok': True, 'n': N} or {'ok': False, 'why': ...} (the camera turns to the User)."""
    items = [(str(n), a if isinstance(a, dict) else {}) for n, a in (items or [])]
    if not items:
        return {"ok": False, "why": "an empty list"}
    fresh = _call(FACE_NOW, (False, None))
    if not (fresh[0] if isinstance(fresh, tuple) else bool(fresh)):
        _call((lambda: LOOK_ASK("export_list")) if LOOK_ASK is not None else None, None)
        return {"ok": False, "why": "needs a fresh look at the User's face"}
    t = time.time() if now is None else float(now)
    EXPORT_LISTS.append({"keys": {_item_key(n, a) for n, a in items}, "until": t + LIST_TTL_S})
    _report_row({"check": "export_list", "approved": len(items), "tools": sorted({n for n, _a in items})})
    return {"ok": True, "n": len(items)}


def _listed(name: str, args, now: float | None = None) -> bool:
    """True once for a call on an approved, unexpired list (the item is used up)."""
    t = time.time() if now is None else float(now)
    EXPORT_LISTS[:] = [x for x in EXPORT_LISTS if x["until"] > t and x["keys"]]
    k = _item_key(name, args)
    for x in EXPORT_LISTS:
        if k in x["keys"]:
            x["keys"].discard(k)
            return True
    return False


def _report_row(line: dict) -> None:
    try:
        p = HOME / "logs" / "tool-gate-report.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **line}) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _stays_in_outputs(args) -> bool:
    """The target of a file write lies inside her outputs folder (her working place; the Share and anywhere else is an export).
    Unreadable = not inside (fails toward the face check)."""
    try:
        from . import file_skill_call as fs
        tgt, _why = fs.resolve_target((args or {}).get("path"))
        if tgt is None:
            return False
        return fs._inside(fs._real(tgt), fs._real(fs._outputs_root()))
    except Exception:  # noqa: BLE001
        return False


# THE JOB ROADS' OWN MARKER (12-27, S86 F6): the background roads (the fill job, the desk round, the helpers' calculator) call the gate with
# who="user", so `who` cannot say they are not a heard turn. They run their call inside `with job_road():`; the voice road of an export
# never opens for a call made there.
_ROAD = threading.local()


class job_road:
    def __enter__(self):
        _ROAD.job = getattr(_ROAD, "job", 0) + 1
        return self

    def __exit__(self, *a):
        _ROAD.job = max(0, getattr(_ROAD, "job", 1) - 1)
        return False



def _turn_voice_stamp() -> bool:
    """This turn's voice stamp, only while it is the noted turn's own (fresh, and not replaced by a later turn)."""
    t = _TURN.get("t")
    return bool(_TURN.get("nc_voice")) and t is not None and 0.0 <= time.time() - float(t) <= PROOF_MAX_AGE_S


def _no_camera_read(fresh_ok: bool, listed: bool, who: str, road: str = "") -> tuple:
    """(mode, road) for CRISSA_EXPORT_NO_CAMERA: ('', '') unless the face is not fresh, the call is not listed, the switch is not 0 and
    the camera does not answer. In report the would-line is written and the road stays '' (the base decision stands)."""
    if fresh_ok or listed:
        return "", ""
    try:
        import crissa_export_no_camera as X
        if X.switch() == "0" or not _call(NO_CAMERA_NOW, False):      # only the FACT "no camera" (NO_CAMERA_NOW); unknown = the base rule
            return "", ""
        m = X.mode(HOME, state="none")
        voice = _turn_voice_stamp() if (who != "job" and road != "job") else False     # a job road never rides a voice match
        if m == "report":
            w = X.would(voice)
            _report_row({"check": "export_no_camera", "mode": "report", "would_password": w["password"], "would_voice": w["voice"],
                         "voice_matched": voice, "who": who})
            return "report", ""
        return m, X.road(m, voice_matched=voice)
    except Exception:  # noqa: BLE001 - never a new refusal from a failed read
        return "", ""


def _export_need(name: str, args):
    """(need, args, perms) for a call that could let something leave this computer, else None. THE ONE reading of a manifest's export
    declaration, shared by export_check (which then asks for a face) and leaves_this_computer (which only classes the call): a tool
    nobody declared, the blackboard `verb` alias of `action`, export_face none, the manifest's own argument rule, and a file kept in
    the outputs folder (export_where outside_outputs) are all decided HERE and nowhere else."""
    g = _gate()
    if g is None:
        return None
    perms = permissions().get(str(name or ""))
    if not isinstance(perms, dict):
        return None
    if str(name) == "blackboard" and isinstance(args, dict) and not args.get("action") and args.get("verb"):
        args = dict(args, action=args["verb"])        # the tool takes `verb` for `action`: the check reads both
    need = perms.get("export_face") or g.derive_export_face(perms)
    if need == "none" or not g._export_args_match(perms, args):
        return None
    if perms.get("export_where") == "outside_outputs" and _stays_in_outputs(args):
        return None                                   # a file kept in her own outputs folder has not left her hands
    return need, args, perms


def leaves_this_computer(name: str, args) -> bool:
    """(S89) True when the export gate would class this call as something that can leave this computer (an export or an outside look-up),
    without asking for a face and whatever is open: the same reading as export_check, minus the face and the document, and minus a
    local show on the owner's own screen. Never raises."""
    try:
        got = _export_need(name, args)
        if got is None:
            return False
        g = _gate()
        _need, a, _p = got
        if hasattr(g, "local_show") and g.local_show(str(name), a, kit=str(PACK_ROOT)):
            return False
        return True
    except Exception:  # noqa: BLE001
        return False


def export_check(name: str, args, who: str = "user"):
    """None = the call may go; else the sentence (only when CRISSA_EXPORT_FRESH_FACE=1)."""
    g = _gate()
    if g is None or not hasattr(g, "decide_export"):
        return None
    mode_sw = g.export_mode()
    if mode_sw == "off" or not _rules().get("fresh_face_exports", True):
        return None
    got = _export_need(name, args)
    if got is None:
        return None
    need, args, perms = got
    _m, doc, _r = state()
    if need == "with_document" and not doc:
        return None                                   # nothing of his leaves: presence is not asked
    if hasattr(g, "local_show") and g.local_show(str(name), args, kit=str(PACK_ROOT)):
        _report_row({"check": "export_face", "mode": mode_sw, "would": "allow", "tool": str(name), "why": "local show", "who": who,
                     "document_open": bool(doc), "args": sorted(args) if isinstance(args, dict) else []})   # names only, never their text
        return None                                   # shown on his own screen from this machine: not an export
    fresh = _call(FACE_NOW, (False, None))
    fresh_ok, age = (fresh if isinstance(fresh, tuple) else (bool(fresh), None))
    listed = (not fresh_ok) and _listed(str(name or ""), args)
    nc_mode, nc_road = _no_camera_read(fresh_ok, listed, who, "job" if getattr(_ROAD, "job", 0) else "")
    d = g.decide_export(str(name or ""), perms, args, document_open=bool(doc), fresh_face=bool(fresh_ok), listed=listed,
                        no_camera_road=nc_road, no_camera_mode=nc_mode if nc_mode in ("password", "voice") else "")
    if d.action == g.ALLOW:
        if nc_road:
            _report_row({"check": "export_no_camera", "mode": nc_mode, "allowed": nc_road, "tool": str(name), "who": who,
                         "voice_only": nc_road == "voice"})
        return None
    _report_row({"check": "export_face", "mode": mode_sw, "would": d.action, "tool": str(name), "why": d.why, "who": who,
             "face_age_s": age, "document_open": bool(doc),
             "args": sorted(args) if isinstance(args, dict) else []})          # the argument NAMES only, never their text
    if mode_sw != "on":
        return None
    if who == "job":
        return "WAIT: %s is waiting for the User to approve its export list with a fresh look." % name
    if nc_mode not in ("password", "voice"):          # no camera and a proof road acting: no look is asked of a camera that is not there
        _call((lambda: LOOK_ASK("export_face")) if LOOK_ASK is not None else None, None)
    return d.sentence


# AN APPROVAL NAMES ITS RISK (build 31, 12-25; tool_gate.approves_for_person, CRISSA_APPROVAL_NAMES_RISK = report | 1 | 0). THIS TURN'S
# PROOF OF THE PERSON, noted by the bridge once per turn (crissa_reply, from the turn's own verdict): the voice matched as the User's
# this turn, its score, the turn's size. A call whose manifest says it approves on a person's behalf needs that, or a fresh look at the
# User's face (FACE_NOW, the same reader the exports use). Unset = not proven (fails toward asking).
_TURN: dict = {"voice": False, "sim": None, "chars": 0, "t": None, "nc_voice": False}
APPROVAL_LINE = ("NOT DONE: nothing was approved. An approval needs this turn's own voice to match the User's, and it did not match. "
                 "Ask the User to say it again so Crissa can hear it is them, then call %s once more.")


PROOF_MAX_AGE_S = 600.0       # a record older than this is another turn's: not proven


def note_turn(verdict, user_text: str = "") -> None:
    """Record this turn's proof of the person: only the ladder's own `user_voice` (a voice matched as the User's THIS turn; for a typed
    turn the level the typed road ruled) counts, never the Secure hold, the open session, the grace window or the Oracle face.
    The record is set to NOT PROVEN first and filled last, so an error in between leaves it not proven."""
    _TURN.update(voice=False, sim=None, chars=0, t=None, nc_voice=False)
    v = verdict if isinstance(verdict, dict) else {}
    try:
        import crissa_export_no_camera as _X
        if str(v.get("level") or "") in ("bau", "allow", "legacy") and v.get("level") != "guest":
            _X.touch()                                     # (12-27, S86) a turn OF THE USER: the proof's idle clock restarts (never a guest's)
        else:
            _X.proven()                                    # any other turn: only lets a lapsed proof end; it never extends one
    except Exception:  # noqa: BLE001
        pass
    voice, sim, chars = bool(v.get("user_voice")), v.get("user_voice_sim"), len(str(user_text or ""))
    _TURN.update(sim=sim, chars=chars, t=time.time())
    _TURN["voice"] = voice
    _TURN["nc_voice"] = bool(_call(VOICE_STAMP, False))     # (12-27, S86) this turn's voice stamp, taken with the turn itself
    try:                                                    # b31 one road: the figures of an identified User's own words are the User's (the calculator never refuses them)
        from . import calc_checks
        if str(v.get("level") or "") in ("bau", "allow", "legacy") and voice:
            calc_checks.note_user_text(user_text)
    except Exception:  # noqa: BLE001
        pass


def approval_check(name: str, args, who: str = "user"):
    """None = the call may go; else the sentence (only at CRISSA_APPROVAL_NAMES_RISK=1). Report: a row, None."""
    g = _gate()
    if g is None or not hasattr(g, "approval_mode"):
        return None
    mode_sw = g.approval_mode()
    if mode_sw == "off" or who == "job":
        return None
    if not g.approves_for_person(permissions().get(str(name or ""))):
        return None
    _t = _TURN.get("t")
    if _TURN.get("voice") and _t is not None and 0.0 <= time.time() - float(_t) <= PROOF_MAX_AGE_S:
        return None                                # this turn's voice, noted by this turn
    fresh = _call(FACE_NOW, (False, None))
    fresh_ok, age = (fresh if isinstance(fresh, tuple) else (bool(fresh), None))
    if fresh_ok:
        return None
    _report_row({"check": "approval_voice", "mode": mode_sw, "would": "refuse: approval without this turn's voice", "tool": str(name),
                 "voice_sim": _TURN.get("sim"), "turn_chars": _TURN.get("chars"), "turn_t": _TURN.get("t"), "face_age_s": age, "who": who})
    return (APPROVAL_LINE % name) if mode_sw == "on" else None


def decide_call(name: str, args, who: str = "user"):
    """None = the call may go. Else the plain sentence, returned as the tool's result (only in `enforce`; the export check
    (CRISSA_EXPORT_FRESH_FACE=1) refuses first)."""
    _ap = approval_check(name, args, who)                  # (12-25) an approval needs this turn's own proof of the person
    if _ap is not None:
        return _ap
    if _shows_document(name, args) and is_local_text(args.get("text")):    # RULE 1: his document on the screen needs the room
        _room = secure_room_check("display", args.get("text"), ROOM_TOOL_LINE)
        if _room is not None:
            return _room
    _ex = export_check(name, args, who)
    if _ex is not None:
        return _ex
    g = _gate()
    mode_sw = g.gate_mode() if g is not None else "enforce"
    if mode_sw == "off":
        return None
    mode, doc, readable = state()
    if g is None:
        return None if mode == "home" and readable else "NOT DONE: the permission check could not be loaded, so Office mode will not run %s." % name
    if not readable:
        d = g.Decision(g.REFUSE, "NOT DONE: the Office check could not be read, so %s is not run." % name, "state unreadable")
    else:
        perms = permissions().get(str(name or ""))
        d = g.decide(str(name or ""), mode, doc, who, args, perms, where=_where())
        if d.action == g.ALLOW and mode == "home" and perms is None:
            print("[tool-gate] %s has no declared permissions (allowed in Home)" % name, flush=True)
    if d.action == g.ALLOW:
        return None
    _report(str(name), args, d, who)
    if mode_sw == "enforce":
        return d.sentence
    if mode_sw == "undeclared" and d.action == g.REFUSE:      # (b30 T9) the narrow mode: only what nobody declared
        if d.why in getattr(g, "UNDECLARED_WHY", ()):
            return d.sentence
        if d.why == "state unreadable" and not isinstance(permissions().get(str(name or "")), dict):
            return d.sentence                                   # Office cannot be read AND nobody declared it: fail closed
    return None


def _offline_refusal(tool: str) -> str | None:
    """(build 31) The one outbound question (crissa_egress), its offline answer only: a leaf that goes outside this computer is
    not run while offline mode is on. Kill-search is asked where the address is known (own_tools._fetch: a search relay on
    this network is kill-search's own way out). The module missing: the switch itself is read."""
    try:
        import crissa_egress
        if not crissa_egress.refusal("", tool, only=crissa_egress.OFFLINE):
            return None
    except Exception:  # noqa: BLE001
        e = os.environ
        if not (str(e.get("CRISSA_OFFLINE") or "").strip().lower() in ("1", "on", "true", "yes")
                and str(e.get("CRISSA_ONE_QUESTION", "1")).strip().lower() not in ("0", "off", "false", "no", "report")):
            return None
    return "NOT DONE: %s goes outside this computer and offline mode is on (CRISSA_OFFLINE), so nothing was sent." % tool


def leaf_refusal(tool: str, effect: str = "calls_out") -> str | None:
    """The leaf's own check (NOT armed by CRISSA_TOOL_GATE): None = go on. Refuses a call_out / write while Office holds a document open.
    effect: calls_out | writes_local. Anything unreadable in Office refuses.
    (build 31, CRISSA_ONE_QUESTION) FIRST, for a leaf that calls out: offline mode (the one outbound question) refuses it."""
    if effect == "calls_out":
        _no = _offline_refusal(tool)
        if _no:
            return _no
    if not privacy_calls.on():
        return None
    mode, doc, readable = state()
    if readable and not (mode == "office" and doc):
        return None
    if effect == "writes_local":
        return ("NOT DONE: %s would write something while documents are open in Office mode. Close the documents first, then ask "
                "again." % tool)
    return ("NOT DONE: %s goes outside this computer and is paused while documents are open in Office mode. Close the documents "
            "first, then ask again." % tool)


def office_filter(tools: list) -> list:
    """(12-14, the Office tool gate) in Office, with the gate on `enforce`, a tool no manifest declares permissions for is not offered
    (fail closed). Home, report / off, or the switch off: `tools` unchanged. Never raises."""
    try:
        g = _gate()
        if g is None or g.gate_mode() not in ("enforce", "undeclared"):
            return list(tools or [])
        mode, _doc, readable = state()
        if readable and mode != "office":
            return list(tools or [])
        perms = permissions()
        return [t for t in tools or [] if perms.get(((t or {}).get("function") or {}).get("name"))]
    except Exception:  # noqa: BLE001
        return list(tools or [])
