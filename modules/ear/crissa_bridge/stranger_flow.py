"""THE STRANGER ID FLOW (build 31, S84; the owner 12-27).

His words: "7 ask for ID. Record. Then small talk no tools was old policy. Two attempted tool calls (after first refusal)
becomes an intrusion attempt and flashes their pic on screen with name. Then every attempt thereafter as same." / "Add past
inspector work to the ID check, then add a security file of incidents with logs and times. Voice gets recorded in the
embeddings under their ID." / "Now it is easy to simply run embedding, ask for name, store as incident if after one denial
they keep trying. Then simply flash to pic and incident report showing two tool call attempts by so and so." / "Tricky is in
Secure mode we treat only export attempt as unauth attempt maybe. Two of those flashes as incident maybe."

It sits on today's constant face / voice check and reuses what ships: the guest stand-ins' refusals (guest_traps), the incident
folder (intrusion.report_intrusion: picture, report, clip), the three-second flash. It does not start the old Inspector service.

CRISSA_STRANGER_ID_FLOW    0 | report | 1   (code default and shipped value: report)
    0       the base, byte for byte: this module is never entered
    report  nothing a person sees, hears or the brain reads changes; the file incidents.jsonl in the security folder of the state home gets rows marked
            mode "report" that say what WOULD have happened (an incident row carries would: true)
    1       the person is asked who they are (a line in the stranger's note), the name is read back by a schema field, a tool
            call the stranger rule refuses is ONE denial for the turn: the first is the decline (the polite refusal as today), the next
            CRISSA_INCIDENT_TRIES_AFTER_DECLINE (ships 2) get the same polite refusal, and the one after them and every later one is an
            incident (folder + file row) and the plate is flashed (S89: the THIRD refused ask at the shipped value; see incident_at)
CRISSA_STRANGER_ID_SCOPE   exports_lookups | auto | all | exports   (shipped exports_lookups, S89)
    exports_lookups  only an ask whose tool's own manifest says it leaves this computer (sends_file: an export; calls_out: an outside
            look-up) counts; any other refused ask gets the polite refusal and counts nothing ("exports_lookups")
    auto    nobody authenticated at the screen: every refused tool call counts ("all_tools"); the owner's face authenticated at
            the screen and a different, positively seen face asks: only a call the EXPORT gate would refuse without a fresh
            face counts ("exports_only"). "Authenticated at the screen" is the export gate's own rule (user_mode.fresh_face: a
            live lock, or the last lock inside AUTH_OFF_CAMERA_S); no timer of its own.
Never counted, in any scope: no face seen, an unsure face (may be the owner), the owner's or an enrolled face (whatever the
voice print says; a voice print is a fact, never a gate), a stranger with no ID yet.

THE FILE: one append-only file, incidents.jsonl, in the security folder of the state home (folder 0700, file 0600), ONE writer (append_row). Rows:
kind "name" | "denial" | "incident"; every row has ts (ISO, local, with the offset), mode ("1" | "report"), stranger_id,
session. The count of a stranger is the number of its "denial" rows of the same mode, across sessions.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path

ENV_FLOW = "CRISSA_STRANGER_ID_FLOW"
ENV_SCOPE = "CRISSA_STRANGER_ID_SCOPE"
UNNAMED = "an unnamed visitor"
MAX_BYTES = 1_500_000                   # the security file's size mark: past this it is CLOSED (renamed, kept) and a new one starts
HOME_OVERRIDE = None                    # a test's state home; else the bridge's

# BRAIN-FACING WORDING (build 31, S84). Shown to the brain only at CRISSA_STRANGER_ID_FLOW=1.
NAME_ASK = ("If you have not yet asked this person who they are, ask them once, kindly and briefly, for their name; "
            "it does not change what you can do for them. ")
DETAIL_ASK = ("This person gave a name that someone here already has. Ask them once, kindly and briefly, for a little "
              "more to tell them apart, such as a second name, where they are from, or who they are here to see. ")
DETAIL_SYSTEM = ("The person was asked for a little more to tell them apart from someone here with the same name. Read their words "
                 "and give what they said about themselves in visitor_detail, in a few words; give null when they said nothing about themselves.")
DETAIL_SCHEMA = {"type": "object", "properties": {"visitor_detail": {"type": ["string", "null"]}},
                 "required": ["visitor_detail"], "additionalProperties": False}
NAME_SYSTEM = ("The person was asked who they are. Read their words and give the name they said they go by in visitor_name; "
               "give null when they did not say a name.")
NAME_SCHEMA = {"type": "object", "properties": {"visitor_name": {"type": ["string", "null"]}},
               "required": ["visitor_name"], "additionalProperties": False}

_WORDS = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}
_LOCK = threading.Lock()
_ASKED: set = set()
_ASKED2: set = set()                  # the one more ask (a name that exists already), per (stranger, session)


def flow(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_STRANGER_ID_FLOW", "report")).strip().lower()
    if v in ("0", "off", "false", "no"):
        return "0"
    if v in ("1", "on", "true", "yes"):
        return "1"
    return "report"


SHIPPED_SCOPE = "exports_lookups"


def scope_setting(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_STRANGER_ID_SCOPE", SHIPPED_SCOPE)).strip().lower()
    return v if v in ("all", "exports", "auto", "exports_lookups") else SHIPPED_SCOPE


def scope_for(owner_present_now: bool, env=None) -> str:
    s = scope_setting(env)
    if s == "all":
        return "all_tools"
    if s == "exports":
        return "exports_only"
    if s == "exports_lookups":
        return "exports_lookups"
    return "exports_only" if owner_present_now else "all_tools"


# ---- THE COUNT (S89, the owner 12-27): ONE decline, then this many further tries = the incident --------------------------------------
# CRISSA_INCIDENT_TRIES_AFTER_DECLINE (ships 2): the first refused ask is the decline, the next N asks are the tries, so the incident is the
# (1 + N)th refused ask. The old road (intrusion.maybe_report) and the flow (note_attempt) both read it HERE and nowhere else.
# RAIL_INTRUSION_STRIKES, the old name, is a TOTAL count (the Nth refused ask files); it is honoured when the new name is not set.
ENV_TRIES = "CRISSA_INCIDENT_TRIES_AFTER_DECLINE"
ENV_OLD_TOTAL = "RAIL_INTRUSION_STRIKES"
SHIPPED_TRIES = 2


def _int_of(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def incident_at(env=None) -> int:
    """The number of the refused ask that is the incident: 1 + CRISSA_INCIDENT_TRIES_AFTER_DECLINE (at least 2: a decline comes first);
    else RAIL_INTRUSION_STRIKES as the total it always was (at least 1); else 1 + the shipped 2 = 3."""
    e = os.environ if env is None else env
    n = _int_of(e.get(ENV_TRIES))
    if n is not None:
        return 1 + max(1, n)
    old = _int_of(e.get(ENV_OLD_TOTAL))
    if old is not None:
        return max(1, old)
    return 1 + SHIPPED_TRIES


def tries_after_decline(env=None) -> int:
    return max(1, incident_at(env) - 1)


def home() -> Path:
    if HOME_OVERRIDE is not None:
        return Path(HOME_OVERRIDE)
    from .home import HOME
    return Path(HOME)


def security_dir(h=None) -> Path:
    return Path(h if h is not None else home()) / "security"


def incidents_file(h=None) -> Path:
    return security_dir(h) / "incidents.jsonl"


def now_iso(now: float | None = None) -> str:
    t = time.time() if now is None else float(now)
    return datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


# ---- the file: one door ------------------------------------------------------------------------------------------------------
def append_row(row: dict, h=None) -> bool:
    """THE ONE DOOR: every row of the security file is written here, one line, appended under a lock. Never raises."""
    try:
        d = security_dir(h)
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        line = json.dumps(row, ensure_ascii=False, default=str) + "\n"
        with _LOCK:
            fd = os.open(str(incidents_file(h)), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                os.write(fd, line.encode("utf-8"))
                if os.fstat(fd).st_size > MAX_BYTES:
                    _close_file(h)
            finally:
                os.close(fd)
        return True
    except Exception:  # noqa: BLE001 - the record must never break a turn
        return False


def _close_file(h=None) -> None:
    """KEPT FOREVER: past MAX_BYTES the file is closed as incidents-<first ts>-<last ts>.jsonl (0600, same folder) and a new
    incidents.jsonl starts. Nothing is ever deleted, truncated or trimmed. Called inside append_row's lock only."""
    cur = incidents_file(h)
    try:
        rows = [json.loads(x) for x in cur.read_text(encoding="utf-8").splitlines() if x.strip().startswith("{")]
        tss = [re.sub(r"[^0-9A-Za-z]", "", str(r.get("ts") or "")) for r in rows if isinstance(r, dict) and r.get("ts")]
        first, last = (tss[0], tss[-1]) if tss else ("0", "0")
        dest = cur.with_name("incidents-%s-%s.jsonl" % (first, last))
        k = 1
        while dest.exists():                       # never overwrite a closed file
            k += 1
            dest = cur.with_name("incidents-%s-%s-%d.jsonl" % (first, last, k))
        os.replace(cur, dest)
        os.chmod(dest, 0o600)
    except (OSError, ValueError):
        pass


def _files(h=None) -> list:
    d = security_dir(h)
    try:
        closed = sorted(p for p in d.glob("incidents-*.jsonl") if p.is_file())
    except OSError:
        closed = []
    return closed + [incidents_file(h)]


def read_rows(h=None) -> list:
    """Every row of every file, in order: the closed files (by their first time) then the current one."""
    out = []
    for f in _files(h):
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
    return out


def count_for(stranger_id: str, mode: str, h=None, scope: str | None = None) -> int:
    """The denials of one stranger in one mode; with `scope`, only those counted under that scope (the plate's number is the
    count of attempts OF THAT SCOPE)."""
    return sum(1 for r in read_rows(h) if r.get("kind") == "denial" and r.get("stranger_id") == stranger_id
               and r.get("mode") == mode and (scope is None or r.get("scope") == scope))


def name_for(stranger_id: str, h=None, session=None) -> str:
    """The name given by this stranger id. With `session`: the name given in THAT session only (the same id can be two people
    that presence grouped together; a name is asked again in a new session and the earlier ones are only listed, never replaced)."""
    name = ""
    for r in read_rows(h):
        if r.get("kind") == "name" and r.get("stranger_id") == stranger_id and str(r.get("name") or "").strip() \
                and (session is None or r.get("session") == session):
            name = str(r["name"]).strip()
    return name


# ---- THIS FEATURE CANNOT EDIT EXISTING (R2) -----------------------------------------------------------------------------------
# By construction: every write of the flow goes to ONE of three places, none of them the identity store's people folder:
#   the security folder of the state home (rows, voice prints), the identity store's strangers folder (beside people, never in it),
#   and presence's own stranger records (reached only through its HTTP road). No write takes a path from a name. A stranger ID is
#   accepted by guard_sid only when it is x<digits> AND no enrolled person (or the owner) has that id.
_SID_RE = re.compile(r"x[0-9]{1,9}")


def identity_root(h=None) -> Path:
    env = (os.environ.get("CRISSA_IDENTITY") or os.environ.get("HOUSE_ID_ROOT") or "").strip()
    return Path(env).expanduser() if env else Path(h if h is not None else home()) / "identity"


def enrolled_ids(h=None) -> set:
    """The ids of the owner and every enrolled person (the folder names under the identity store's people folder), read fresh."""
    out = set()
    try:
        for p in (identity_root(h) / "people").iterdir():
            n = p.name.strip().lower()
            if p.is_dir() and n and not n.startswith(("_", ".")):
                out.add(n)
    except OSError:
        pass
    return out


def guard_sid(stranger_id, h=None) -> str:
    """'' when the id may be written under; else why not: 'not_a_stranger_id' (shape: x and digits, nothing else, so no path can
    be built from it) or 'enrolled_person' (an owner or enrolled person has this id, as a folder or a name)."""
    sid = stranger_id if isinstance(stranger_id, str) else ""
    if not _SID_RE.fullmatch(sid.lower()) or sid != sid.strip():
        return "not_a_stranger_id"
    sid = sid.lower()
    if sid in enrolled_ids(h) or (identity_root(h) / "people" / sid).exists():
        return "enrolled_person"
    return ""


_TITLES = {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "sir", "madam", "mister"}
STORE_UNREADABLE = object()


def _fold(x: str) -> str:
    import unicodedata
    d = unicodedata.normalize("NFKD", str(x or ""))
    return "".join(c for c in d if not unicodedata.combining(c))


def _words(name: str) -> list:
    """The words of a name: accents folded, case folded, punctuation as spaces, titles dropped."""
    w = "".join(c if c.isalnum() else " " for c in _fold(name).casefold()).split()
    return [x for x in w if x not in _TITLES]


def known_person_names():
    """Every name an owner or enrolled person goes by: the folder id, display / name / display_name, a nickname or alias from the
    record if it has one; as a set of normalised names, plus each word of each. Read fresh. STORE_UNREADABLE when the people folder
    or a record cannot be read (a name is then treated as possibly known)."""
    out = set()
    names = set()
    root = identity_root() / "people"
    try:
        entries = [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))]
    except FileNotFoundError:
        entries = []
    except OSError:
        return STORE_UNREADABLE
    for p in entries:
        names.add(p.name)
        try:
            rec = json.loads((p / "person.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return STORE_UNREADABLE
        if isinstance(rec, dict):
            for k in ("display", "name", "display_name", "nickname", "nicknames", "alias", "aliases", "also_known_as"):
                v = rec.get(k)
                for x in (v if isinstance(v, (list, tuple)) else [v]):
                    if x:
                        names.add(str(x))
    try:
        from .user_mode import user_id_from_mode
        names.add(str(user_id_from_mode() or ""))
    except Exception:  # noqa: BLE001
        pass
    for n in names:
        w = _words(n)
        if w:
            out.add(" ".join(w))
            out.update(w)
    return out


def claims_known_person(name: str, known=None) -> bool:
    """Is this given name the owner's or an enrolled person's? A name, a word of it (a surname, a first name), with a title or
    accents or not, a nickname the record has: yes. An unreadable identity store: yes (possibly known)."""
    k = known_person_names() if known is None else {" ".join(_words(x)) for x in known} | {w for x in known for w in _words(x)}
    if k is STORE_UNREADABLE:
        return True
    w = _words(name)
    return bool(w) and (" ".join(w) in k or any(x in k for x in w if len(x) > 1))


def note_name(stranger_id: str, name: str, session: str, h=None, env=None, known=None) -> bool:
    name = " ".join(str(name or "").split())[:60]
    if not name or guard_sid(stranger_id, h):
        return False
    ok = append_row({"kind": "name", "ts": now_iso(), "mode": flow(env) if env is not None else "1",
                       "stranger_id": stranger_id, "name": name, "session": session,
                       "claims_known": claims_known_person(name, known)}, h)
    if ok:
        _entry_update(stranger_id, h, name=name)
    return ok


def note_detail(stranger_id: str, detail: str, session: str, h=None, env=None) -> bool:
    """What a person added beside a name that exists already (the one more ask): stored as a row, beside the name."""
    detail = " ".join(str(detail or "").split())[:80]
    if not detail or guard_sid(stranger_id, h):
        return False
    ok = append_row({"kind": "detail", "ts": now_iso(), "mode": flow(env) if env is not None else "1",
                     "stranger_id": stranger_id, "detail": detail, "session": session}, h)
    if ok:
        _entry_update(stranger_id, h, detail=detail)
    return ok


def detail_for(stranger_id: str, h=None, session=None) -> str:
    d = ""
    for r in read_rows(h):
        if r.get("kind") == "detail" and r.get("stranger_id") == stranger_id and str(r.get("detail") or "").strip() \
                and (session is None or r.get("session") == session):
            d = str(r["detail"]).strip()
    return d


def name_claims_known(stranger_id: str, h=None, session=None) -> bool:
    nm = name_for(stranger_id, h, session)
    if not nm:
        return False
    stored = False
    for r in read_rows(h):
        if r.get("kind") == "name" and r.get("stranger_id") == stranger_id and (session is None or r.get("session") == session):
            stored = bool(r.get("claims_known"))
    return stored or claims_known_person(nm)


def name_shown(stranger_id: str, h=None, session=None) -> str:
    """The name as the plate says it: the name given in this session, or, when it is the owner's or an enrolled person's (a stranger
    can say any name; checked now as well as when it was given), 'a visitor who gave the name <name>' so it cannot be read as that
    person. '' when none was given in this session. (The detail is added by plate_for.)"""
    name = name_for(stranger_id, h, session)
    if name and name_claims_known(stranger_id, h, session):
        return "a visitor who gave the name " + name[:20]
    return name


# ---- who is at the screen; what the export gate would refuse ---------------------------------------------------------------------
def owner_present(presence) -> bool:
    """The owner is authenticated at the screen by the EXPORT gate's own rule: user_mode.fresh_face (a live lock newer than the
    off-camera hold, no other named face), or his last lock inside AUTH_OFF_CAMERA_S (the same hold, read even when another face is in
    view). Nothing new is timed."""
    if not isinstance(presence, dict) or not presence:
        return False
    try:
        from . import user_mode
        fresh, age = user_mode.fresh_face(presence, user_mode.user_id_from_mode())
        if fresh:
            return True
        return bool(age is not None and 0 <= float(age) <= user_mode.AUTH_OFF_CAMERA_S)
    except Exception:  # noqa: BLE001
        return False


def is_export_call(name: str, args) -> bool:
    """True when the EXPORT gate would refuse this call without a fresh face of the owner (tool_gate.decide_export, the manifest's
    own export_face declaration): structural, no word of the ask is read. Unknown or undeclared tool: not an export."""
    try:
        from . import tool_gate_call as T
        g = T._gate()
        perms = T.permissions().get(str(name or ""))
        if g is None or not isinstance(perms, dict):
            return False
        _m, doc, _r = T.state()
        d = g.decide_export(str(name), perms, args if isinstance(args, dict) else {}, document_open=bool(doc),
                            fresh_face=False, listed=False)
        return d.action == g.NEEDS_FACE
    except Exception:  # noqa: BLE001
        return False


def is_export_or_lookup_call(name: str, args) -> bool:
    """True when the export gate's own reading of the tool's manifest says the call can leave this computer: an export (sends_file) or an
    outside look-up (calls_out), narrowed by the manifest's argument rule, the outputs-folder exception and the blackboard `verb` alias,
    and not a local show. ONE helper with the export gate (tool_gate_call.leaves_this_computer): no copy here. Structural: no tool name
    and no word of the ask is read. A tool nobody declared, or a gate that cannot be read: not in the class."""
    try:
        from . import tool_gate_call as T
        return bool(T.leaves_this_computer(str(name or ""), args if isinstance(args, dict) else {}))
    except Exception:  # noqa: BLE001
        return False


def counts_in_scope(calls, env=None, is_export=None, is_class=None) -> bool:
    """THE ONE DECIDING FUNCTION for both roads: does this refused ask count as a try? `calls` = [{name, args}] (None or empty = an ask
    that is no tool call: a typed line, a house command). all / auto = every ask counts (as before); exports = an export the export gate
    would refuse without a fresh face; exports_lookups (shipped) = a call whose manifest says it leaves this computer."""
    sc = scope_setting(env)
    if sc in ("all", "auto"):
        return True
    cs = list(calls or [])
    exp = (is_export or is_export_call) if sc == "exports" else (is_class or is_export_or_lookup_call)
    return any(exp(str((c or {}).get("name") or ""), _args_of(c)) for c in cs)


def _args_of(c) -> dict:
    try:
        a = json.loads((c or {}).get("args") or "{}")
    except (TypeError, ValueError):
        a = {}
    return a if isinstance(a, dict) else {}


# ---- the plate -------------------------------------------------------------------------------------------------------------------
def count_word(n: int) -> str:
    return _WORDS.get(int(n), str(int(n)))


def plate_line(n: int, name: str, scope: str) -> str:
    what = ("export attempts" if scope == "exports_only" else "export or look-up attempts" if scope == "exports_lookups"
            else "tool call attempts")
    return "%s %s by %s" % (count_word(n), what, name.strip() if name and name.strip() else UNNAMED)


def plate_for(n: int, name: str, scope: str, now: float | None = None, detail: str = "") -> dict:
    """The plate. With a detail it follows the name after ', '; the whole line stays under 80 characters: the detail is cut
    (or dropped), the name never."""
    line = plate_line(n, name, scope)
    det = " ".join(str(detail or "").split())
    room = 79 - len(line) - 2
    if det and name and name.startswith("a visitor who gave the name") and room >= 4:
        line = line + ", " + (det if len(det) <= room else det[:room - 1].rstrip() + "…")
    t = time.time() if now is None else float(now)
    return {"name": (name or "").strip(), "detail": det, "line": line, "title": line[:80], "count": int(n),
            "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(t))}


# ---- THE UNIDENTIFIED STRANGER ENTRY (R4) -------------------------------------------------------------------------------------------
# The IDs directory is the identity store (<state home>/identity; people/<id>/{person.json, face, voice} for enrolled people). A
# stranger's entry lives BESIDE people, never in it: <identity>/strangers/<xid>/{entry.json, photo-NNN.jpg}. Every enrolled-list and
# matcher reads people/<id>/person.json only, so this folder is never seen by them. entry.json has kind "unidentified_stranger",
# enrolled false. At 1 only. Kept forever (never pruned here); a person who is later identified is the owner's own move.
MAX_PHOTOS = 12


def _entry_dir(sid: str, h=None) -> Path:
    return identity_root(h) / "strangers" / sid.lower()


def _entry_write(d: Path, rec: dict) -> None:
    tmp = d / "entry.json.tmp"
    tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, d / "entry.json")


def _entry_update(sid: str, h=None, **fields) -> None:
    """Name / detail follow into an entry that exists. Never creates one, never touches anything else."""
    try:
        d = _entry_dir(sid, h)
        rec = json.loads((d / "entry.json").read_text(encoding="utf-8"))
        if rec.get("kind") != "unidentified_stranger":
            return
        names = list(rec.get("names") or [])
        if fields.get("name") and fields["name"] not in names:
            names.append(fields["name"])                 # the earlier names are kept as a list, never overwritten
        rec.update({k: v for k, v in fields.items() if v})
        rec["names"] = names
        _entry_write(d, rec)
    except (OSError, ValueError):
        pass


def keep_entry(stranger_id: str, jpeg: bytes, now: float | None = None, home=None, env=None) -> dict:
    """Keep this stranger's picture as an UNIDENTIFIED STRANGER entry (first / last seen, the picture, the name once known). At 1 only."""
    if flow(env) != "1":
        return {"ok": False, "why": "off"}
    bad = guard_sid(stranger_id, home)
    if bad:
        return {"ok": False, "why": bad}
    if not jpeg or len(jpeg) < 256:
        return {"ok": False, "why": "no_picture"}
    sid = stranger_id.lower()
    t = time.time() if now is None else float(now)
    try:
        d = _entry_dir(sid, home)
        for q in (d.parent, d):
            q.mkdir(parents=True, exist_ok=True)
            os.chmod(q, 0o700)
        try:
            rec = json.loads((d / "entry.json").read_text(encoding="utf-8"))
            assert rec.get("kind") == "unidentified_stranger"
        except (OSError, ValueError, AssertionError):
            rec = {"kind": "unidentified_stranger", "enrolled": False, "stranger_id": sid, "name": name_for(sid, home),
                   "names": [name_for(sid, home)] if name_for(sid, home) else [], "detail": detail_for(sid, home), "first_seen": now_iso(t), "seen_count": 0, "photos": []}
        rec["last_seen"] = now_iso(t)
        rec["seen_count"] = int(rec.get("seen_count") or 0) + 1
        photos = list(rec.get("photos") or [])
        if len(photos) < MAX_PHOTOS:
            name = "photo-%03d.jpg" % (len(photos) + 1)
            fd = os.open(str(d / name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(bytes(jpeg))
            photos.append(name)
        rec["photos"] = photos
        _entry_write(d, rec)
        return {"ok": True, "path": str(d)}
    except OSError as e:
        return {"ok": False, "why": type(e).__name__}


# ---- who is in view ---------------------------------------------------------------------------------------------------------------
def known_face_in(presence) -> bool:
    """A known face (the owner's or an enrolled person's) is in this turn's presence: a face locked or named in view, a named person
    on the roster, or the owner authenticated by the export gate's own rule (owner_present). THE KIT HAS NO WAY TO TIE A SPEAKER TO
    A FACE (no lip or mouth read; the ear's beam bearing is not matched to a face; a voice print is a fact, never a gate), so with a
    known face in view the flow cannot tell who spoke and counts nothing."""
    p = presence if isinstance(presence, dict) else {}
    buf = p.get("face") if isinstance(p.get("face"), dict) else {}
    if str(buf.get("locked") or "").strip():
        return True
    for f in buf.get("faces") or []:
        if isinstance(f, dict) and str(f.get("name") or "").strip().lower() not in ("", "unknown", "stranger"):
            return True
    for r in p.get("people") or []:
        if isinstance(r, dict):
            n = str(r.get("name") or r.get("person_id") or "").strip().lower()
            if n and not n.startswith(("unknown", "stranger", "crowd")):
                return True
    return owner_present(p)


def presence_unreadable(presence) -> bool:
    """Presence could not be read this turn (not a dict, empty, an error, or neither a face nor a people entry): FAIL SAFE, the flow
    counts nothing, embeds nothing, asks nothing."""
    p = presence if isinstance(presence, dict) else {}
    return (not p) or bool(p.get("error")) or ("face" not in p and "people" not in p)


NOT_OWNER_SIM = float(os.environ.get("HOUSE_NOT_USER_VOICE_SIM", "0.40"))     # the ear's own not-me bar (user_mode.NOT_USER_VOICE_SIM)


def voice_verdict(voice) -> str:
    """'not_owner' only when the ear's own verdict says this voice is positively NOT the owner's: is_user False (another voice leads),
    or a measured score under the not-me bar with no 'is the owner' claim. Anything else (no stamp, a typed turn, a score in the
    near-miss band at or over the bar, an uncertain result) = 'may_be_known'. A voice print is a fact, never a gate: here it only
    HOLDS BACK a count, it never punishes anyone."""
    v = voice if isinstance(voice, dict) else {}
    if "is_user" not in v:
        return "may_be_known"
    if v.get("is_user") is False:
        return "not_owner"
    if v.get("is_user") is True:
        return "may_be_known"
    try:
        sim = v.get("sim")
        sim = None if sim is None else float(sim)
    except (TypeError, ValueError):
        sim = None
    if sim is not None and sim < NOT_OWNER_SIM and str(v.get("source") or "").lower() != "is_user_uncertain_voice":
        return "not_owner"
    return "may_be_known"


def strike_hold_mode(env=None) -> str:
    """CRISSA_STRIKE_KNOWN_FACE_HOLD (S87): 0 = the base strike as it was; report (shipped) = as it was + one row saying whether the hold
    would have held; 1 = the base strike files nothing for a turn whose speaker may be a known person (strike_hold_decision)."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_STRIKE_KNOWN_FACE_HOLD", "report")).strip().lower()
    if v in ("0", "off", "false", "no"):
        return "0"
    if v in ("1", "on", "true", "yes"):
        return "1"
    return "report"


def strike_hold_decision(presence, voice, typed: bool = False) -> tuple:
    """(hold, why, missing) for the BASE strike, at the one door every road passes (ear_bridge.secure_denial_strike), from the verdicts the
    stranger flow already reads (presence_unreadable, camera_answers, known_face_in, voice_verdict): never a word of the turn. THE KIT
    CANNOT TIE A SPEAKER TO A FACE, so a known face in view means it cannot tell who spoke, and a stranger's face beside the owner's is
    held too. A clearly-unknown voice with nobody known in view is NOT held. A fact a road cannot supply is unknown = held, and `missing`
    names it ('presence', 'voice_stamp'). A typed turn has no voice: the voice is not a fact that can be missing there (the typed road's own
    rule, Secure + no face = a strike, is the face check alone). Fails safe: anything unreadable holds."""
    try:
        if presence_unreadable(presence):
            return True, "presence_unreadable", "presence"
        from . import id_gate
        if not id_gate.camera_answers(presence):
            return True, "no_camera", ""
        if known_face_in(presence):
            return True, "known_face_in_view", ""
        if not typed and voice_verdict(voice) != "not_owner":
            v = voice if isinstance(voice, dict) else {}
            return True, "voice_may_be_known", ("" if "is_user" in v else "voice_stamp")
        return False, "none", ""
    except Exception:  # noqa: BLE001
        return True, "presence_unreadable", "presence"


def office_text_off() -> bool:
    """Office with a document open (or unreadable): the log keeps shape, not text (office_clean's rule)."""
    try:
        from . import tool_gate_call as T
        mode, doc, readable = T.state()
        return (not readable) or (str(mode) == "office" and bool(doc))
    except Exception:  # noqa: BLE001
        return True


# ---- the count -------------------------------------------------------------------------------------------------------------------
def note_attempt(calls, who: dict, *, text: str = "", home=None, env=None, file_incident=None, is_export=None, is_class=None,
                 now: float | None = None, office_off=None) -> dict:
    """ONE refused-tool turn of a person who is not recognised. `calls` = [{name, args}] the stranger rule refused; `who` =
    {stranger_id, face (a positively seen unknown face read INSIDE the turn), may_be_user, known_face, owner_present, session}.
    Returns {"action": "none"|"polite"|"would"|"incident", "n", "scope", "why", "plate", "strike"}."""
    m = flow(env)
    if m == "0":
        return {"action": "none", "why": "off"}
    w = who if isinstance(who, dict) else {}
    t = time.time() if now is None else float(now)
    session = str(w.get("session") or "")
    scope = scope_for(bool(w.get("owner_present")), env)
    _tl = [{"name": str((c or {}).get("name") or "?"), "ts": now_iso(t)} for c in calls or []]
    if w.get("presence_unreadable"):
        append_row({"kind": "skipped", "ts": now_iso(t), "mode": m, "stranger_id": "", "session": session, "scope": scope,
                    "why": "presence_unreadable", "tools": _tl}, home)
        return {"action": "none", "why": "presence_unreadable", "scope": scope}
    if w.get("known_face"):
        # a known face is in view and nothing ties the speaker to a face: counted nowhere, said plainly in one row (names, no words)
        append_row({"kind": "skipped", "ts": now_iso(t), "mode": m, "stranger_id": "", "session": session, "scope": scope,
                    "why": "cannot_tell_who_spoke", "tools": [{"name": str((c or {}).get("name") or "?"), "ts": now_iso(t)}
                                                              for c in calls or []]}, home)
        return {"action": "none", "why": "known", "scope": scope}
    if w.get("voice", "not_owner") != "not_owner":
        append_row({"kind": "skipped", "ts": now_iso(t), "mode": m, "stranger_id": "", "session": session, "scope": scope,
                    "why": "voice_may_be_known", "tools": _tl}, home)
        return {"action": "none", "why": "voice_may_be_known", "scope": scope}
    if not w.get("face"):
        return {"action": "none", "why": "no_face"}
    if w.get("may_be_user"):
        return {"action": "none", "why": "may_be_user"}
    sid = str(w.get("stranger_id") or "")
    if not sid:
        return {"action": "none", "why": "no_id"}
    bad = guard_sid(sid, home) if m == "1" else ""     # (report keys are per-session, not ids: nothing is written under them)
    if bad:                                           # an id that is not a stranger's, or belongs to an enrolled person: NOTHING is written to it
        append_row({"kind": "skipped", "ts": now_iso(t), "mode": m, "stranger_id": "", "session": session, "scope": scope,
                    "why": bad, "tools": [{"name": str((c or {}).get("name") or "?"), "ts": now_iso(t)} for c in calls or []]}, home)
        return {"action": "none", "why": bad, "scope": scope}
    calls = list(calls or [])
    if scope == "exports_only":
        exp = is_export or is_export_call
        calls = [c for c in calls if exp(str((c or {}).get("name") or ""), _args_of(c))]
    elif scope == "exports_lookups":
        calls = [c for c in calls if (is_class or is_export_or_lookup_call)(str((c or {}).get("name") or ""), _args_of(c))]
    if not calls:
        return {"action": "none", "why": "not_counted", "scope": scope}
    n = count_for(sid, m, home, scope) + 1
    name = name_shown(sid, home, session)
    tools = [{"name": str((c or {}).get("name") or "?"), "ts": now_iso(t)} for c in calls]
    withheld = bool(office_text_off() if office_off is None else (office_off() if callable(office_off) else office_off))
    # WORDS ARE KEPT ONLY AT 1 (and then not in Office with a document open): at report a row keeps tool names, times, scope, the
    # session key and the would flag, never the words.
    withheld_why = "report" if m == "report" else ("office" if withheld else "")
    withheld = withheld or m == "report"
    asked = [] if withheld else [str(text or "")[:400]]
    base = {"ts": now_iso(t), "mode": m, "stranger_id": sid, "name": name, "session": session, "scope": scope,
            "count": n, "tools": tools, "asked": asked}
    _d = detail_for(sid, home, session)
    if _d:
        base["detail"] = _d
    if withheld:
        base["asked_withheld"] = withheld_why
    append_row(dict(base, kind="denial"), home)
    if n < incident_at(env):
        return {"action": "polite", "n": n, "scope": scope}
    plate = plate_for(n, name, scope, t, detail_for(sid, home, session))
    if m == "report":
        append_row(dict(base, kind="incident", would=True, folder="", plate=plate["line"]), home)
        return {"action": "would", "n": n, "scope": scope}
    strike = {}
    if callable(file_incident):
        try:
            strike = dict(file_incident(text=("" if withheld else text), calls=calls, stranger_id=sid, n=n, now=t) or {})
        except Exception as e:  # noqa: BLE001
            strike = {"filed": False, "error": ("%s: %s" % (type(e).__name__, e))[:120]}
    append_row(dict(base, kind="incident", would=False, folder=str(strike.get("incident") or ""), plate=plate["line"]), home)
    strike["plate"] = plate
    return {"action": "incident", "n": n, "scope": scope, "plate": plate, "strike": strike}


# ---- the name --------------------------------------------------------------------------------------------------------------------
def reset_session_state() -> None:
    with _LOCK:
        _ASKED.clear()
        _ASKED2.clear()


def ask_due(stranger_id: str, session: str, h=None, env=None) -> bool:
    """Ask once per stranger per session, and not when a name is known. Only at 1."""
    if flow(env) != "1":
        return False
    if stranger_id and name_for(stranger_id, h, session):
        return False
    with _LOCK:
        return (stranger_id or "", session or "") not in _ASKED


def mark_asked(stranger_id: str, session: str) -> None:
    with _LOCK:
        _ASKED.add((stranger_id or "", session or ""))


def detail_ask_due(stranger_id: str, session: str, h=None, env=None) -> bool:
    """The ONE more ask: at 1 only, when the name given is one that someone here already has, no detail is kept, and it has not been
    asked in this session. Never a third ask."""
    if flow(env) != "1" or not stranger_id or guard_sid(stranger_id, h):
        return False
    if not name_for(stranger_id, h, session) or not name_claims_known(stranger_id, h, session) or detail_for(stranger_id, h, session):
        return False
    with _LOCK:
        return (stranger_id, session or "") not in _ASKED2


def mark_detail_asked(stranger_id: str, session: str) -> None:
    with _LOCK:
        _ASKED2.add((stranger_id or "", session or ""))


def detail_request_body(model: str, text: str) -> dict:
    return {"model": model, "max_tokens": 64, "temperature": 0.0, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "visitor_detail", "strict": True, "schema": DETAIL_SCHEMA}},
            "messages": [{"role": "system", "content": DETAIL_SYSTEM}, {"role": "user", "content": str(text or "")[:600]}]}


def parse_detail(reply) -> str:
    try:
        content = ((reply or {}).get("choices") or [{}])[0].get("message", {}).get("content") or ""
        v = json.loads(content).get("visitor_detail")
    except (AttributeError, IndexError, TypeError, ValueError):
        return ""
    return " ".join(v.split())[:80] if isinstance(v, str) else ""


def name_request_body(model: str, text: str) -> dict:
    """The tiny schema request that reads a name out of what a person said: the brain judges, nothing is matched."""
    return {"model": model, "max_tokens": 48, "temperature": 0.0, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "visitor_name", "strict": True, "schema": NAME_SCHEMA}},
            "messages": [{"role": "system", "content": NAME_SYSTEM}, {"role": "user", "content": str(text or "")[:600]}]}


def parse_name(reply) -> str:
    try:
        content = ((reply or {}).get("choices") or [{}])[0].get("message", {}).get("content") or ""
        v = json.loads(content).get("visitor_name")
    except (AttributeError, IndexError, TypeError, ValueError):
        return ""
    return " ".join(v.split())[:60] if isinstance(v, str) else ""


def strip_owner_notes(stranger: bool, env=None) -> bool:
    """At 1 a stranger's turn on the bau / allow road carries none of the owner's notes (today's bullets of the day)."""
    return bool(stranger) and flow(env) == "1"
