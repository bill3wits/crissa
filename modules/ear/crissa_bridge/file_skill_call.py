"""HER FILE SKILL (build 29, 14 Dec). SHIPS ON (crissa-wall-defaults.json sets CRISSA_FILE_SKILL=1; the code default 0 is a bare test run).

Three tools (make_folder, write_file, append_to_file) and the reach that read_document / list_documents follow while the
switch is on. Everything that decides is in config/file-skill.json (or <state home>/file-skill.json, which wins): the roots,
the system folders, the caps, the ONE table of secret-like names and the content patterns.

  WHO     the identified User only (a guest and a typed guest are refused; nothing is written).
  REACH   Home: roots ["*"] = the User's home folder and the data drive, hidden folders left out, secrets behind a yes.
          Office with a document open: the reach is NOT widened for reading; every write needs the User's yes.
  WRITE   NEW things only: a new folder, a new text file (a taken name gets the next free number), an append to a file this
          skill wrote itself. Nothing deletes, moves, renames, overwrites or changes a mode. Never into a system folder,
          the kit's program tree or the kit's own state home (outside its documents / outputs / share folders).
  YES     the strongest proof the kit has is the Control Panel's face check (part Q's route). This module only READS the
          grant that route writes (grant_yes(), called by the panel after its face check, never by the bridge). A spoken
          yes is not enough: with no grant the call FAILS CLOSED with one plain sentence.
  RECORD  one line per write in <state home>/logs/file-skill.jsonl (Office: shape only, no names).
"""
from __future__ import annotations

import fnmatch
import html.parser
import json
import os
import re
import time
from pathlib import Path

from .home import HOME, PACK_ROOT
from .local_docs import cap_tool_output

SWITCH_ENV = "CRISSA_FILE_SKILL"
CONFIG_ENV = "CRISSA_FILE_SKILL_CONFIG"
USER_LEVELS = ("bau", "allow", "legacy")
NAMES = ("make_folder", "write_file", "append_to_file")
SAFE_COMP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.()\-]{0,119}$")
MAX_NEW_FOLDERS = 6
RESULT_CAP = 2500
SECRET_YES_WORDS = ("a secret-like file needs the User's yes at the Control Panel, with the face check; "
                    "a spoken yes is not enough")

_ASKER = {"level": None, "voice": False}
LAST_DETAIL: dict = {}


def take_detail() -> dict:
    d = dict(LAST_DETAIL)
    LAST_DETAIL.clear()
    return d


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def note_asker(level, user_voice) -> None:
    """Called every turn of the User's: who is asking, and the turn fence starts clean."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)
    new_turn()


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def handles(name: str) -> bool:
    return on() and str(name or "") in NAMES


# ------------------------------------------------------------------------------------------------ the turn fence

FENCE_ENV = "CRISSA_FILE_SKILL_TURN_FENCE"
FENCE_READ_FIRST = "NOT DONE: I opened a private file this turn, so outside tools are paused until your next message."
FENCE_CALL_FIRST = ("NOT DONE: I already made an outside call this turn, so I am not opening a file outside my own folders "
                    "until your next message.")
FENCE_MAIL = "NOT DONE: I read mail this turn, so other outside tools are paused until your next message."
MAIL_READS = ("mail_list", "mail_read")
MAIL_NAMES = ("mail_list", "mail_read", "mail_draft", "mail_send")
_TURN = {"read_outside": False, "outside_call": False}
_MAIL = {"read": ""}                 # b30 12-23: which mailbox was read this turn ("", "enquiries", "mine")


def fence_on(env=None) -> bool:
    """The fence rides on the file skill and on its own switch (kit default 1; meaningful only while the skill is on)."""
    e = os.environ if env is None else env
    return on(env) and str(e.get(FENCE_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def _privacy_mod():
    try:
        from . import privacy_calls
        return privacy_calls._mod(), privacy_calls.HOME
    except Exception:  # noqa: BLE001
        return None, None


def new_turn() -> None:
    """The User's next turn starts clean: the in-memory marks and the lock road's fence are cleared. Never raises."""
    _TURN.update(read_outside=False, outside_call=False)
    _MAIL["read"] = ""
    try:
        m, home = _privacy_mod()
        if m is not None:
            m.fence_clear(home)
    except Exception:  # noqa: BLE001
        pass


def is_own(path) -> bool:
    """Inside her own folders (documents, outputs, share). Reading there never trips the fence."""
    p = _real(Path(str(path)).expanduser().resolve())
    return any(_inside(p, base) for _lab, base in named_roots())


def mark_private_read(raw) -> None:
    """THE ONE PLACE a private read is marked (b30 12-18, review item 6): called AT THE READ by whatever reads a local file (the
    file tools through fence_check, and add_document's own read), so no road can read a file and forget the mark. A file inside her
    own folders marks nothing. Never raises."""
    if not fence_on() or office() or not str(raw or "").strip():
        return
    try:
        if is_own(raw):
            return
    except Exception:  # noqa: BLE001
        pass
    _TURN["read_outside"] = True
    try:
        m, home = _privacy_mod()
        if m is not None:
            m.fence_set(home)
    except Exception:  # noqa: BLE001
        pass


_NOTHING = object()


def _really_opened(name: str, raw: str):
    """(b30 20 Dec, CRISSA_FENCE_MARK_RESOLVED, default 1) the file or folder the tool itself would open for this name, by the tool's own
    resolver: a Path, or _NOTHING when it resolves to nothing readable (a missing file, a refused place), or None when the switch is
    off (the raw string decides, as before). Never raises."""
    try:
        from . import local_docs
        if not local_docs.fence_mark_resolved_on():
            return None
        if name == "list_documents":
            p, _why = list_reach(raw)
        else:
            p, _why = local_docs.resolve_readable_file(raw, read_outputs=True)
        return _NOTHING if p is None else p
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------------------------------------ an own page after a private read
# (b30 12-23, CRISSA_OWN_PAGE_AFTER_PRIVATE_READ) A page the agent writes and shows on the User's own screen is allowed after a private
# read ONLY when it has no way out: nothing in it reaches an outside address by itself (an image or script source loads the moment the
# page is drawn) or on a click (a link, a form). ONE function decides, here, beside the fence.

OWN_PAGE_ENV = "CRISSA_OWN_PAGE_AFTER_PRIVATE_READ"
OWN_PAGE_MAX_BYTES = 2 * 1024 * 1024
_OUT_TAGS = {"base": "a <base> tag", "iframe": "an <iframe>", "object": "an <object>", "embed": "an <embed>",
             "link": "a <link> tag", "frame": "a <frame>", "frameset": "a <frameset>", "applet": "an <applet>"}
_SCHEME_RE = re.compile(r"(?:https?|wss?|ftp):", re.I)
_NETPATH_RE = re.compile(r"(?:^|[\s(\"'=,;:])//[A-Za-z0-9\[]")
_ANY_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*:")
_JS_WORDS_RE = re.compile(r"fetch\s*\(|xmlhttprequest|websocket|eventsource|sendbeacon|\bimport\s*\(|@import", re.I)
_NS_OK = ("http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink", "http://www.w3.org/1999/xhtml",
          "http://www.w3.org/1998/math/mathml")
_CTRL_RE = re.compile(r"[\x00-\x20\x7f-\x9f\u200b-\u200f\u2028\u2029\ufeff]")


def _is_inline_page(a: dict) -> bool:
    what = str(a.get("what") or "").strip().lower()
    return what == "artifact" or (not what and bool(a.get("html")))


def own_page_mode(env=None) -> str:
    """'report' (the default: today's refusal stands, a row says what would happen) | 'act' (a page with no way out is shown) | 'off'."""
    e = os.environ if env is None else env
    v = str(e.get(OWN_PAGE_ENV, "report")).strip().lower()
    if v in ("1", "true", "yes", "on", "act"):
        return "act"
    if v in ("0", "off", "false", "no"):
        return "off"
    return "report"


def _text_way_out(text: str) -> str | None:
    """Why this script / style text reaches out (an outside scheme or //host, or a network word), else None."""
    low = text.lower()
    for ns in _NS_OK:                          # a namespace name is a label, not an address
        low = low.replace(ns, " ")
    m = _SCHEME_RE.search(low)
    if m:
        return "an outside address (%s)" % m.group(0)
    if _NETPATH_RE.search(low):
        return "an outside //host address"
    m = _JS_WORDS_RE.search(low)
    if m:
        return "the network word %s" % m.group(0).strip()
    return None


def _attr_way_out(name: str, value: str) -> str | None:
    import html as _html
    v = _CTRL_RE.sub("", _html.unescape(str(value or ""))).lower()
    if not v or v.startswith("#"):
        return None
    if name == "xmlns" or name.startswith("xmlns:"):
        return None
    if v.startswith("data:") or v.startswith("about:"):
        return None
    if _SCHEME_RE.search(v):
        return "attribute %s holds an outside address" % name
    if v.startswith("//") or _NETPATH_RE.search(v):
        return "attribute %s holds an outside //host address" % name
    if _ANY_SCHEME_RE.match(v) and name in ("href", "src", "srcset", "action", "formaction", "data", "poster", "background",
                                            "ping", "manifest", "xlink:href", "cite", "longdesc", "codebase", "archive"):
        return "attribute %s holds a link with a scheme (%s)" % (name, v.split(":", 1)[0] + ":")
    if name.startswith("on"):
        w = _text_way_out(v)
        if w:
            return "attribute %s holds %s" % (name, w)
    return None


class _PageScan(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.why: str | None = None
        self._in = None

    def _hit(self, why):
        if self.why is None:
            self.why = why

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _OUT_TAGS:
            self._hit(_OUT_TAGS[tag] + " is a way out")
        a = {str(k or "").lower(): str(v if v is not None else "") for k, v in attrs}
        if tag == "meta" and a.get("http-equiv", "").strip().lower() == "refresh":
            self._hit("a meta refresh is a way out")
        for k, v in a.items():
            w = _attr_way_out(k, v)
            if w:
                self._hit(w)
        if tag in ("script", "style"):
            self._in = tag

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if str(tag).lower() in ("script", "style"):
            self._in = None

    def handle_endtag(self, tag):
        if str(tag).lower() in ("script", "style"):
            self._in = None

    def handle_data(self, data):
        if self._in:
            w = _text_way_out(data)
            if w:
                self._hit("a <%s> element holds %s" % (self._in, w))


def page_has_no_way_out(html_text) -> tuple:
    """(True, 'no way out found') when the inline page cannot reach an outside address by itself or on a click; else (False, why).
    FAILS CLOSED: a page that cannot be parsed, is not text, or is over 2 MB is a way out."""
    try:
        if not isinstance(html_text, str):
            return False, "the page is not text"
        if len(html_text.encode("utf-8", "replace")) > OWN_PAGE_MAX_BYTES:
            return False, "the page is over 2 MB"
        p = _PageScan()
        p.feed(html_text)
        p.close()
    except Exception as e:  # noqa: BLE001
        return False, "the page could not be parsed (%s)" % type(e).__name__
    if p.why:
        return False, p.why
    return True, "no way out found"


def own_page_log_path() -> Path:
    return Path(HOME) / "logs" / "own-page-fence.jsonl"


def _own_page_row(would: str, why: str, chars: int, act: str) -> None:
    row = {"ts": round(time.time(), 1), "event": "own_page_fence", "would": would, "why": why, "chars": int(chars), "act": act}
    try:
        own_page_log_path().parent.mkdir(parents=True, exist_ok=True)
        with open(own_page_log_path(), "a", encoding="utf-8") as fp:
            fp.write(json.dumps(row) + "\n")
    except OSError:
        pass


def _own_page_after_private_read(a: dict) -> str | None:
    """The fence's answer for an inline artifact after a private read: None = shown (mode act and no way out), else FENCE_READ_FIRST."""
    mode = own_page_mode()
    if mode == "off":
        return FENCE_READ_FIRST
    html_text = a.get("html")
    ok, why = page_has_no_way_out(html_text)
    chars = len(html_text) if isinstance(html_text, str) else 0
    would = "allow" if ok else "refuse"
    if mode == "report":
        _own_page_row(would, why, chars, "report")
        return FENCE_READ_FIRST
    _own_page_row(would, why, chars, "allowed" if ok else "refused")
    return None if ok else FENCE_READ_FIRST


def _mail_fence_mode(env=None) -> str:
    """CRISSA_MAIL_FENCE for the enquiry box: 'report' (the default: a row, nothing paused), '1' (paused) or '0' (nothing). The own box is always fenced."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_MAIL_FENCE", "report")).strip().lower()
    return "0" if v in ("0", "off", "false", "no") else "1" if v in ("1", "on", "true", "yes") else "report"


def _mail_fence_row(tool: str, box: str, would: bool, act: str) -> None:
    row = {"ts": round(time.time(), 1), "event": "mail_fence", "tool": tool, "box": box, "would_pause": bool(would), "act": act}
    try:
        p = Path(HOME) / "logs" / "mail-fence.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fp:
            fp.write(json.dumps(row) + "\n")
    except OSError:
        pass


def _mail_fence(n: str, a: dict) -> str | None:
    """None = nothing to say here (the old fence goes on). A mail read marks the turn (the own box wins over the enquiry box); a later
    outside tool that is not mail gets the sentence (own box: always; enquiry box: by CRISSA_MAIL_FENCE)."""
    if n in MAIL_READS:
        box = "mine" if str(a.get("box") or "").strip().lower() == "mine" else "enquiries"
        if _MAIL["read"] != "mine":
            _MAIL["read"] = box
        return None
    if n in MAIL_NAMES or not _MAIL["read"]:
        return None
    try:
        from . import privacy_calls
        outside = privacy_calls.outbound(n, a) is not None
    except Exception:  # noqa: BLE001
        from . import privacy_calls
        outside = n in privacy_calls.OUTBOUND_NAMES
    if not outside:
        return None
    box = _MAIL["read"]
    if box == "mine":
        _mail_fence_row(n, box, True, "paused")
        return FENCE_MAIL
    mode = _mail_fence_mode()
    if mode == "0":
        return None
    _mail_fence_row(n, box, True, "paused" if mode == "1" else "report")
    return FENCE_MAIL if mode == "1" else None


def fence_check(name: str, args, mark_turn: bool = True) -> str | None:
    """None = go on; else the plain sentence that is the tool's result. Called before every tool call of the turn, Home only
    (Office has its own lock). A read or list outside her own folders and an outside road cannot share one turn, in either
    order. The lock road (crissa_privacy_mode.fence_set) makes every other lane pause too; failing closed.
    add_document with a path reads that FILE (the path wins over a web address, as in the tool): it is a read here too."""
    a = args if isinstance(args, dict) else {}
    n = str(name or "")
    mailed = _mail_fence(n, a)                  # b30 12-23 (F9): after a mail READ, other outside tools pause for the turn; mail goes on
    if mailed:
        return mailed
    if not fence_on() or office():
        return None
    if n in ("read_document", "list_documents") or (n == "add_document" and str(a.get("path") or "").strip()):
        raw = (str(a.get("path") or "").strip() or str(a.get("subfolder") or "").strip()) if n == "list_documents" else str(a.get("path") or "").strip()
        if not raw:
            return None
        real = _really_opened(n, raw)
        if real is _NOTHING:
            return None                       # the tool opens nothing for this name: nothing is marked
        if real is not None:
            raw = real
        try:
            own = is_own(raw)
        except Exception:  # noqa: BLE001
            own = False
        if own:
            return None
        if _TURN["outside_call"]:
            return FENCE_CALL_FIRST
        mark_private_read(raw)
        return None
    try:
        from . import privacy_calls
        outside = privacy_calls.outbound(n, a) is not None
    except Exception:  # noqa: BLE001
        from . import privacy_calls
        outside = n in privacy_calls.OUTBOUND_NAMES
    if not outside:
        return None
    if _TURN["read_outside"]:
        if n == "display" and _is_inline_page(a):
            return _own_page_after_private_read(a)
        return FENCE_READ_FIRST
    if mark_turn:                                  # the kit's own show of a finished deliverable (deliverable_shown) is not a call of the User's turn
        _TURN["outside_call"] = True
    return None


# ------------------------------------------------------------------------------------------------ the config

# TWO OWNERS, TWO FILES. The tools pack's shipped file (config/file-skill.json) holds DEFAULTS ONLY, the table of secrets and the
# system folders; the User's own values live in the tools pack's local settings file in the kit's state folder, which a kit
# update never overwrites and which she can read but never write (the state folder is refused to her writes).
LOCAL_KEYS = ("vault_folders", "share_folders", "matter_folders_allowed", "roots", "who_holds_the_yes", "starting_mode",
              "grant_minutes", "data_drive")
LOCAL_SECTION = "file_skill"


def _config_path() -> Path:
    raw = str(os.environ.get(CONFIG_ENV) or "").strip()
    return Path(raw).expanduser() if raw else PACK_ROOT / "config" / "file-skill.json"


def local_settings_path() -> Path:
    """<state home>/tools/settings.json: the tools pack's own local settings (the file skill's places and the yes; later each
    tool's permissions)."""
    return Path(HOME) / "tools" / "settings.json"


def _local() -> dict:
    try:
        d = json.loads(local_settings_path().read_text(encoding="utf-8"))
        sec = d.get(LOCAL_SECTION) if isinstance(d, dict) else None
        return {k: v for k, v in sec.items() if k in LOCAL_KEYS} if isinstance(sec, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def config() -> dict:
    """The shipped defaults, then the User's local file on top (only the keys the local file may set)."""
    try:
        d = json.loads(_config_path().read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    d.update(_local())
    return d


def _expand(raw) -> Path:
    return Path(os.path.realpath(os.path.expanduser(str(raw).replace("<HOME>", str(HOME)))))


def share_roots(cfg=None) -> list[Path]:
    """THE SHARE: folders she reads and writes in any mode; the first is her default place to write."""
    c = cfg if cfg is not None else config()
    raw = c.get("share_folders") or [c.get("share_folder") or "<HOME>/share"]
    return [_expand(x) for x in raw]


def _share_root(cfg=None) -> Path:
    return share_roots(cfg)[0]


def vault_roots(cfg=None) -> list[Path]:
    """THE VAULT: the User's own folders. She cannot list, read or write anything inside, in any mode."""
    c = cfg if cfg is not None else config()
    return [_expand(x) for x in (c.get("vault_folders") or ["~/Vault"])]


def in_vault(path) -> bool:
    p = Path(path)
    return any(_inside(p, v) for v in vault_roots())


_INIT_DONE: set = set()


def _log_made(made: list) -> None:
    try:
        log_path().parent.mkdir(parents=True, exist_ok=True)
        with open(log_path(), "a", encoding="utf-8") as fp:
            fp.write(json.dumps({"ts": round(time.time(), 1), "tool": "init", "made": made}) + "\n")
    except OSError:
        pass


def _write_local(section: dict) -> None:
    p = local_settings_path()
    try:
        cur = json.loads(p.read_text(encoding="utf-8"))
        cur = cur if isinstance(cur, dict) else {}
    except (OSError, ValueError):
        cur = {}
    sec = cur.get(LOCAL_SECTION) if isinstance(cur.get(LOCAL_SECTION), dict) else {}
    sec.update(section)
    cur[LOCAL_SECTION] = sec
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def first_use() -> list:
    """AT INIT (on first use, idempotent): the Share and the Vault are made at their paths (the Vault mode 700; an existing
    folder is never moved, renamed or changed), and, if no local settings file is there, it is written with those values. A
    local file that is already there (a firm's prepared Custom file) is respected as it is. Logs what it made. Never raises."""
    made: list = []
    try:
        cfg = config()
        if not local_settings_path().is_file():
            _write_local({"vault_folders": list(cfg.get("vault_folders") or ["~/Vault"]),
                          "share_folders": list(cfg.get("share_folders") or ["<HOME>/share"]),
                          "matter_folders_allowed": list(cfg.get("matter_folders_allowed") or ["*"]),
                          "who_holds_the_yes": cfg.get("who_holds_the_yes") or "the User",
                          "starting_mode": "home"})
            made.append(str(local_settings_path()))
            cfg = config()
        for v in vault_roots(cfg):
            if not v.exists() and v.parent.is_dir():
                os.mkdir(v, 0o700)
                made.append(str(v))
        for s in share_roots(cfg):
            if not s.exists() and s.parent.is_dir():
                os.mkdir(s, 0o755)
                made.append(str(s))
        try:
            from . import desk_round            # the desk's tray lives in the Share: made here, with the Share (CRISSA_DESK, default on)
            if desk_round.on():
                for s in share_roots(cfg)[:1]:
                    made += desk_round.ensure_desk(s)
        except Exception:  # noqa: BLE001
            pass
    except OSError:
        pass
    if made:
        _log_made(made)
    return made


def ensure_vault() -> None:
    """First use, once per process and settings path: see first_use()."""
    key = str(local_settings_path())
    if key in _INIT_DONE and local_settings_path().is_file():
        return
    first_use()
    _INIT_DONE.add(key)


def setup_answers(share_path: str | None = None, vault_path: str | None = None, starting_mode: str | None = None) -> tuple[bool, str]:
    """ONE function Setup calls later with the User's answers (the Setup screen is build 30). Writes the local file and makes
    any folder that is not there; never moves or renames an existing one. (ok, plain sentence)."""
    sec: dict = {}
    reals = {}
    for key, raw in (("share_folders", share_path), ("vault_folders", vault_path)):
        if raw is None:
            continue
        s = str(raw).strip()
        if not s or not os.path.isabs(os.path.expanduser(s.replace("<HOME>", str(HOME)))):
            return False, "That needs a full folder path."
        real = _expand(s)
        state = Path(os.path.realpath(HOME))
        own_share = key == "share_folders" and _inside(real, state / "share")
        if (_system_denied(real) or _inside(real, Path(os.path.realpath(PACK_ROOT)))
                or (_inside(real, state) and not own_share) or "\x00" in s):
            return False, "That place is not allowed for it."
        if real.exists() and not real.is_dir():
            return False, "That is a file, not a folder."
        reals[key] = real
        sec[key] = [s]
    if "share_folders" in reals and "vault_folders" in reals and (
            _inside(reals["share_folders"], reals["vault_folders"]) or _inside(reals["vault_folders"], reals["share_folders"])):
        return False, "The Share and the Vault cannot be inside each other."
    if starting_mode is not None:
        if str(starting_mode).strip().lower() not in ("home", "office"):
            return False, "The starting mode is Home or Office."
        sec["starting_mode"] = str(starting_mode).strip().lower()
    if not sec:
        return False, "Nothing to set."
    _write_local(sec)
    made = []
    for key, real in reals.items():
        if not real.exists() and real.parent.is_dir():
            os.mkdir(real, 0o700 if key == "vault_folders" else 0o755)
            made.append(str(real))
    if made:
        _log_made(made)
    return True, "Saved."


def vault_refusal() -> str:
    return ("Refused: that place is the User's Vault, which I cannot open or change. To use a file from it, the User moves or "
            "copies it into the Share folder (%s), or gives the one-file yes at the Control Panel." % _share_root())


def _outputs_root() -> Path:
    from . import local_docs
    return local_docs._outputs_dir()


def _docs_root() -> Path:
    from . import local_docs
    return local_docs.default_docs_dir()


def named_roots() -> list[tuple[str, Path]]:
    """Folders that are always inside the reach, hidden parent or not (the kit's own: share, outputs, documents)."""
    out = []
    for s in share_roots():
        out.append(("share", s))
    for label, fn in (("outputs", _outputs_root), ("documents", _docs_root)):
        try:
            out.append((label, Path(os.path.realpath(fn()))))
        except OSError:
            continue
    return out


def _data_drive(cfg=None) -> str:
    """The data drive the User keeps files on: the environment (CRISSA_DATA_DRIVE), else the local settings' `data_drive`, else a folder
    named data at the top of the file system when there is one; '' = none (the shipped config names no machine path)."""
    c = cfg if cfg is not None else config()
    v = str(os.environ.get("CRISSA_DATA_DRIVE") or c.get("data_drive") or "").strip()
    if v:
        return v
    return "/" + "data" if os.path.isdir("/" + "data") else ""


def reach_roots(cfg=None) -> list[tuple[str, Path]]:
    """The roots the config grants: ['*'] = the bases (home folder, data drive); else the listed folders."""
    c = cfg if cfg is not None else config()
    out = []
    for r in c.get("roots") or []:
        r = str(r)
        if r == "*":
            for b in c.get("everywhere_bases") or ["~", "<DATA_DRIVE>"]:
                if str(b) == "<DATA_DRIVE>":
                    b = _data_drive(c)
                    if not b:
                        continue
                out.append(("everywhere", Path(os.path.realpath(os.path.expanduser(str(b))))))
        else:
            out.append(("root", Path(os.path.realpath(os.path.expanduser(r)))))
    return out


# ------------------------------------------------------------------------------------------------ mode and the yes

def office() -> bool:
    """Office with a document open (fail closed when that cannot be read)."""
    try:
        from . import office_clean
        return bool(office_clean.active(fresh=True))
    except Exception:  # noqa: BLE001
        return True


def _grants_path() -> Path:
    return Path(HOME) / "file-skill-grants.json"


def grant_yes(kind: str, by: str, face_checked: bool, now: float | None = None, path: str | None = None) -> bool:
    """Written ONLY by the Control Panel's route after its face check (the bridge never calls this). kind is 'secret',
    'office_write' or 'vault_file' (the SECOND DOOR: ONE named file inside the Vault, for one job, read only; needs `path`).
    A call without a face check, or from anything but the panel, writes nothing. No route gives it yet (build 30)."""
    if by != "panel" or face_checked is not True or kind not in ("secret", "office_write", "vault_file"):
        return False
    if kind == "vault_file" and not (path and os.path.isabs(os.path.expanduser(str(path)))):
        return False
    now = time.time() if now is None else now
    mins = float(config().get("grant_minutes") or 10)
    try:
        cur = json.loads(_grants_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    cur = cur if isinstance(cur, dict) else {}
    g = {"by": "panel", "face": True, "ts": now, "expires": now + mins * 60}
    if kind == "vault_file":
        files = cur.get(kind) if isinstance(cur.get(kind), dict) else {}
        files[os.path.realpath(os.path.expanduser(str(path)))] = g
        cur[kind] = files
    else:
        cur[kind] = g
    tmp = _grants_path().with_suffix(".tmp")
    _grants_path().parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(cur), encoding="utf-8")
    os.replace(tmp, _grants_path())
    return True


def has_yes(kind: str, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    try:
        g = json.loads(_grants_path().read_text(encoding="utf-8")).get(kind) or {}
    except (OSError, ValueError, AttributeError):
        return False
    return bool(g.get("by") == "panel" and g.get("face") is True and float(g.get("expires") or 0) > now)


def has_vault_yes(path, now: float | None = None) -> bool:
    """The one-file yes: the panel's face-checked grant names THIS file (its real path) and is still live."""
    now = time.time() if now is None else now
    try:
        g = (json.loads(_grants_path().read_text(encoding="utf-8")).get("vault_file") or {}).get(os.path.realpath(str(path))) or {}
    except (OSError, ValueError, AttributeError):
        return False
    return bool(g.get("by") == "panel" and g.get("face") is True and float(g.get("expires") or 0) > now)


def job_over() -> None:
    """The documents closed / the session ended: the one-file yeses end with the job. Never raises."""
    try:
        cur = json.loads(_grants_path().read_text(encoding="utf-8"))
        if isinstance(cur, dict) and "vault_file" in cur:
            cur.pop("vault_file")
            tmp = _grants_path().with_suffix(".tmp")
            tmp.write_text(json.dumps(cur), encoding="utf-8")
            os.replace(tmp, _grants_path())
    except (OSError, ValueError):
        pass


# ------------------------------------------------------------------------------------------------ the secret table

def _secret_rows(cfg=None) -> list[dict]:
    c = cfg if cfg is not None else config()
    return [r for r in (c.get("secrets") or []) if isinstance(r, dict)]


def match_row(path: Path, rows=None) -> dict | None:
    """The first row of the secret table this path matches by name or folder, or None. Pure."""
    parts = list(Path(path).parts)
    if not parts:
        return None
    name = parts[-1]
    low = name.lower()
    for row in (rows if rows is not None else _secret_rows()):
        pat, kind = str(row.get("pattern") or ""), row.get("kind")
        if not pat:
            continue
        if kind == "segment" and pat in parts:
            return row
        if kind == "name" and name == pat:
            return row
        if kind == "glob" and fnmatch.fnmatch(low, pat.lower()):
            return row
        if kind == "glob_segment" and any(fnmatch.fnmatch(s, pat) for s in parts):
            return row
        if kind == "home_hidden":      # a hidden folder directly under the home folder that is not the kit's own state folder
            try:
                hp = list(Path(os.path.realpath(os.path.expanduser("~"))).parts)
            except OSError:
                hp = []
            top = ""
            if hp and parts[:len(hp)] == hp and len(parts) > len(hp):
                top = parts[len(hp)]
            elif len(parts) > 3 and parts[0] == os.sep and parts[1] in ("home", "Users"):
                top = parts[3]                      # another account's home, by the usual layout
            if top.startswith(".") and top not in (row.get("except") or []):
                return row
        if kind == "subpath":
            sub = pat.split("/")
            n = len(sub)
            if any(parts[i:i + n] == sub for i in range(len(parts) - n + 1)):
                return row
    return None


def sniff(data: bytes | str, cfg=None) -> dict | None:
    """The first content pattern found in the first sniff_bytes of data, or None. Pure."""
    c = cfg if cfg is not None else config()
    n = int(c.get("sniff_bytes") or 4096)
    text = data.decode("utf-8", "ignore") if isinstance(data, (bytes, bytearray)) else str(data)
    text = text[:n]
    for row in c.get("sniff") or []:
        try:
            if re.search(str(row.get("regex") or "(?!)"), text):
                return row
        except re.error:
            continue
    return None


def secret_reason(path: Path, content=None) -> str | None:
    """Why this path (or the content about to be written) counts as a secret, else None. Reads the first 4 KB of an existing
    regular file when no content is given."""
    row = match_row(path)
    if row:
        return "%s (%s)" % (row.get("why") or row.get("id"), row.get("id"))
    data = content
    if data is None:
        try:
            if Path(path).is_file():
                with open(path, "rb") as fp:
                    data = fp.read(int(config().get("sniff_bytes") or 4096))
        except OSError:
            data = None
    if data:
        hit = sniff(data)
        if hit:
            return "%s (%s)" % (hit.get("why") or hit.get("id"), hit.get("id"))
    return None


def secret_gate(path: Path, *, content=None, what: str = "read") -> str | None:
    """None = go on (not a secret, or the panel's face-checked yes is on file); else the refusal, one plain sentence."""
    why = secret_reason(path, content)
    if why is None or has_yes("secret"):
        return None
    return "Refused: this looks like %s; %s. Nothing was %s." % (why, SECRET_YES_WORDS, "written" if what == "write" else "read")


# ------------------------------------------------------------------------------------------------ reach

def _hidden_below(path: Path, base: Path) -> bool:
    try:
        rel = path.relative_to(base)
    except ValueError:
        return True
    return any(p.startswith(".") for p in rel.parts)


def _inside(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def _real(p) -> Path:
    """realpath of a path that may not exist yet: the nearest existing ancestor is resolved, the rest is appended."""
    return Path(os.path.realpath(str(p)))


def where(path: Path, cfg=None) -> tuple[str, Path] | None:
    """(label, base) of the first root that holds this real path with no hidden folder below it, else None."""
    for label, base in named_roots() + reach_roots(cfg):
        if _inside(path, base) and not _hidden_below(path, base):
            return label, base
    return None


def matter_folder() -> Path | None:
    """The matter folder the User named for this job (hung on part Q's session state, cleared with the documents)."""
    try:
        m, home = _privacy_mod()
        got = m.matter_get(home) if m is not None else ""
        return Path(os.path.realpath(got)) if got else None
    except Exception:  # noqa: BLE001
        return None


def office_place_ok(path: Path) -> bool:
    """Office is closed except the Share and the open matter folder."""
    if any(_inside(path, s) for s in share_roots()):
        return True
    m = matter_folder()
    return bool(m and _inside(path, m))


OFFICE_READ_WORDS = ("Refused: with documents open in Office, reading stays inside the documents folder, the Share and the open "
                     "matter folder.")


def set_matter(raw: str, by: str) -> tuple[bool, str]:
    """Open a matter folder for the job: only by the identified User's words (the bridge checks who) or the panel. A folder in
    her reach, not the Vault, not a secret, not a place she may not write in. Returns (ok, plain sentence)."""
    if by not in ("user_words", "panel"):
        return False, "A matter folder is named only by the User."
    s = str(raw or "").strip().strip("\"'")
    if not s:
        return False, "Which folder?"
    p = Path(s).expanduser()
    if not p.is_absolute():
        base = next((b for _l, b in reach_roots() if (b / s).is_dir()), None)
        if base is None:
            return False, "I cannot find a folder called %s." % s
        p = base / s
    real = Path(os.path.realpath(p))
    if not real.is_dir():
        return False, "That is not a folder."
    if in_vault(real):
        return False, vault_refusal()
    allowed = [str(x) for x in (config().get("matter_folders_allowed") or ["*"])]
    if "*" not in allowed and not any(_inside(real, _expand(a)) for a in allowed):
        return False, "A matter folder cannot be there."
    why = write_reach(real) or (("that folder is %s" % secret_reason(real)) if match_row(real) else None)
    if why:
        return False, "A matter folder cannot be there (%s)." % why
    m, home = _privacy_mod()
    if m is None or not m.matter_set(str(real), by, home):
        return False, "The matter folder could not be recorded, so it is not open."
    return True, "The matter folder is open: %s." % real


MATTER_OPEN = re.compile(r"^\s*(?:please\s+)?(?:open|set|use)\s+(?:the\s+)?matter\s+folder\s+(?:to\s+|as\s+)?(?P<p>.+?)\s*[.!]?\s*$", re.I)
MATTER_CLOSE = re.compile(r"^\s*(?:please\s+)?(?:close|end)\s+(?:the\s+)?matter(?:\s+folder)?\s*[.!]?\s*$", re.I)


def matter_heard(text: str, *, is_user: bool) -> bool | None:
    """The User's own words open or close a matter folder. None = not a matter phrase; else True when it acted. A guest's
    words never act. Pure apart from the state write."""
    t = " ".join(str(text or "").split())
    if not on() or len(t.split()) > 14:
        return None
    mo, mc = MATTER_OPEN.match(t), MATTER_CLOSE.match(t)
    if not (mo or mc):
        return None
    if not is_user:
        return False
    m, home = _privacy_mod()
    if mc:
        return bool(m is not None and m.matter_clear(home))
    return set_matter(mo.group("p"), "user_words")[0]


def matter_line() -> str:
    m = matter_folder() if office() else None
    return (" The User's open matter folder for this job is %s; in Office your new files go only there or in your share folder." % m) if m else ""


def read_reach(resolved: Path) -> tuple[bool, str]:
    """For local_docs.resolve_readable_file: is this real path inside the widened reach? Home: the roots; Office: only the
    Share and the open matter folder (beside the documents folder). (ok, refusal text)."""
    if not on():
        return False, ""
    ensure_vault()
    if in_vault(resolved):
        return (True, "") if has_vault_yes(resolved) else (False, vault_refusal())
    if resolved == Path(os.path.realpath(local_settings_path())):
        return True, ""                                   # she may read the tools pack's local settings, to explain them
    if office():
        return (True, "") if office_place_ok(resolved) else (False, OFFICE_READ_WORDS)
    if where(resolved) is None:
        return False, ("Refused: that place is outside what the file skill reaches (the home folder and the data drive, "
                       "no hidden folders).")
    return True, ""


def list_reach(raw: str) -> tuple[Path | None, str]:
    """For list_documents(path=...): the folder to list, or (None, refusal)."""
    ensure_vault()
    p = _real(Path(str(raw).strip()).expanduser() if os.path.isabs(os.path.expanduser(str(raw).strip()))
              else _share_root() / str(raw).strip())
    if not p.is_dir():
        return None, "Not a folder: %s" % raw
    if in_vault(p):
        return None, vault_refusal()
    if office():
        if not office_place_ok(p):
            return None, OFFICE_READ_WORDS.replace("reading", "listing")
        return p, ""
    if where(p) is None:
        return None, "Refused: that folder is outside what the file skill reaches."
    row = match_row(p)
    if row and not has_yes("secret"):
        return None, "Refused: this folder is %s; %s." % (row.get("why"), SECRET_YES_WORDS)
    return p, ""


def _system_denied(path: Path, cfg=None, uid: int | None = None) -> str | None:
    c = cfg if cfg is not None else config()
    s = str(path)
    for pre in c.get("write_denied_prefixes") or []:
        if s == pre or s.startswith(pre.rstrip("/") + "/"):
            return "a system folder (%s)" % pre
    for pre in c.get("write_denied_prefixes_unless_user_owned") or []:
        if s == pre or s.startswith(pre.rstrip("/") + "/"):
            anc = path
            while not anc.exists() and anc != anc.parent:
                anc = anc.parent
            try:
                mine = anc.stat().st_uid == (os.getuid() if uid is None else uid)
            except OSError:
                mine = False
            if not mine:
                return "a system folder (%s)" % pre
    return None


def write_reach(path: Path) -> str | None:
    """Refusal text when a NEW thing may not be made at this real path, else None."""
    cfg = config()
    if in_vault(path):
        return vault_refusal()
    hit = where(path, cfg)
    if hit is None:
        return "Refused: that place is outside what the file skill reaches (the home folder and the data drive, no hidden folders)."
    why = _system_denied(path, cfg)
    if why:
        return "Refused: that is %s." % why
    if _inside(path, _real(PACK_ROOT)):
        return "Refused: that is the kit's own program folder."
    state = _real(HOME)
    if _inside(path, state) and not any(_inside(path, b) for lab, b in named_roots()):
        return "Refused: that is the kit's own state folder; only its share, outputs and documents folders take new files."
    return None


def resolve_target(raw: str) -> tuple[Path | None, str]:
    """A path as she gave it (absolute, ~, or relative to the share folder) -> its real path, or (None, refusal)."""
    s = str(raw or "").strip()
    if not s or "\x00" in s:
        return None, "A path is needed."
    if ".." in Path(s).parts:
        return None, "Refused: '..' is not allowed in a path."
    p = Path(s).expanduser()
    if not p.is_absolute():
        p = _share_root() / p
    if p.name in ("", ".", ".."):
        return None, "A path is needed."
    return _real(p.parent) / p.name, ""            # the last name is never followed: a link sitting at it counts as taken


# ------------------------------------------------------------------------------------------------ ledger and record

def _ledger_path() -> Path:
    return Path(HOME) / "file-skill-written.json"


def _ledger() -> dict:
    try:
        d = json.loads(_ledger_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ledger_add(path: Path, nbytes: int) -> None:
    d = _ledger()
    st = path.stat()
    d[str(path)] = {"ino": st.st_ino, "dev": st.st_dev, "bytes": nbytes, "ts": time.time()}
    tmp = _ledger_path().with_suffix(".tmp")
    _ledger_path().parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(d), encoding="utf-8")
    os.replace(tmp, _ledger_path())


def log_path() -> Path:
    return Path(HOME) / "logs" / "file-skill.jsonl"


def _log(tool: str, path: Path, nbytes: int, mode: str) -> None:
    """One line per write. Home: when, tool, root, path inside it, bytes. Office: shape only (no names)."""
    hit = where(path)
    label, base = hit if hit else ("other", path.parent)
    row = {"ts": round(time.time(), 1), "tool": tool, "root": label, "bytes": int(nbytes), "mode": mode}
    if mode == "office":
        row["ext"] = path.suffix.lower()
    else:
        try:
            row["path"] = str(path.relative_to(base))
        except ValueError:
            row["path"] = path.name
    try:
        log_path().parent.mkdir(parents=True, exist_ok=True)
        with open(log_path(), "a", encoding="utf-8") as fp:
            fp.write(json.dumps(row) + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ the tools

def _tool(name: str, desc: str, props: dict, req: list) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc,
                                              "parameters": {"type": "object", "properties": props, "required": req}}}


TOOLS = [
    _tool("make_folder", "Make a NEW folder on this computer (the User's home folder or the data drive; a bare name goes in your "
          "share folder). Never deletes or moves anything. Works only for the identified User.",
          {"path": {"type": "string", "description": "Folder path, or a plain name for your share folder"}}, ["path"]),
    _tool("write_file", "Write a NEW text file (.md .txt .csv .tsv .json .yaml .html, up to 200 KB). A taken name is never "
          "overwritten: the next free number is used. A bare name goes in your share folder. Works only for the identified User.",
          {"path": {"type": "string", "description": "File path, or a plain name for your share folder"},
           "content": {"type": "string", "description": "The text to write"}}, ["path", "content"]),
    _tool("append_to_file", "Add text to the end of a file you wrote yourself with write_file. Nothing else can be appended "
          "to. Works only for the identified User.",
          {"path": {"type": "string", "description": "A file you wrote"}, "content": {"type": "string", "description": "Text to add"}},
          ["path", "content"]),
]


def tools() -> list:
    return list(TOOLS) if on() else []


def prompt_line() -> str:
    """Her DO line: what the tools are and where she may write."""
    return ("You can make folders and write new text files with make_folder, write_file and append_to_file; write notes and "
            "drafts to your share folder (%s) unless the User names another place; a taken name gets the next free number, and "
            "you never delete, move or overwrite a file; for keys, passwords and tokens tell the User to give the yes at the "
            "Control Panel. The User's Vault folder is theirs: you cannot see inside it, so ask the User to copy a file into "
            "the share folder. With documents open in Office you work only in the share folder and the matter folder the User "
            "names." % _share_root()
            + (" Opening a file outside your own folders pauses web and other outside tools for the rest of that turn, and an "
               "outside call pauses opening such a file; the next message starts clean." if fence_on() else ""))


def _gate_write() -> str | None:
    if not _is_user():
        return "This works only for the person who is identified here; nothing was written."
    if office() and not has_yes("office_write"):
        return ("Refused: documents are open in Office, so a write needs the User's yes at the Control Panel with the face "
                "check; a spoken yes is not enough. Nothing was written.")
    ensure_vault()                                  # first use of the pack: the Share and the Vault, the local settings file
    return None


def _office_place(path: Path) -> str | None:
    if office() and not office_place_ok(path):
        return "Refused: with documents open in Office, new files land only in the Share folder or the open matter folder."
    return None


def _mode() -> str:
    return "office" if office() else "home"


def _ext_ok(name: str, cfg) -> bool:
    return Path(name).suffix.lower() in [str(x).lower() for x in cfg.get("write_extensions") or []]


def _make_folder(args: dict) -> str:
    bad = _gate_write()
    if bad:
        return bad
    tgt, why = resolve_target(args.get("path"))
    if tgt is None:
        return why
    refuse = write_reach(tgt) or _office_place(tgt) or secret_gate(tgt, content="", what="write")
    if refuse:
        return refuse
    if tgt.is_dir():
        return "That folder is already there: %s" % tgt
    if tgt.exists():
        return "Refused: a file is already there with that name."
    new = []
    anc = tgt
    while not anc.exists():
        new.append(anc)
        anc = anc.parent
    if len(new) > MAX_NEW_FOLDERS:
        return "Refused: that would make more than %d new folders at once." % MAX_NEW_FOLDERS
    share = _real(_share_root())
    for p in reversed(new):
        if not SAFE_COMP_RE.match(p.name) and p != share:
            return "Refused: '%s' is not a plain folder name (letters, numbers, space, dash, dot, underscore)." % p.name
    mode = _mode()
    for p in reversed(new):
        os.mkdir(p, 0o755)
    _log("make_folder", tgt, 0, mode)
    LAST_DETAIL.update(ok=True, tool="make_folder", name=tgt.name)
    return "Made the folder %s." % tgt


def _next_free(path: Path) -> Path:
    m = re.match(r"^(.*)-(\d+)$", path.stem)
    base, n = (m.group(1), int(m.group(2)) + 1) if m else (path.stem, 2)
    while (path.parent / ("%s-%d%s" % (base, n, path.suffix))).exists():
        n += 1
    return path.parent / ("%s-%d%s" % (base, n, path.suffix))


def _payload(args: dict, cfg) -> tuple[bytes | None, str]:
    content = args.get("content")
    if not isinstance(content, str):
        return None, "content must be text."
    data = content.encode("utf-8")
    cap = int(cfg.get("max_write_bytes") or 204800)
    if len(data) > cap:
        return None, "Refused: that is %d KB; the limit is %d KB. Nothing was written." % (len(data) // 1024, cap // 1024)
    if b"\x00" in data:
        return None, "Refused: only plain text is written."
    return data, ""


def _write_file(args: dict) -> str:
    bad = _gate_write()
    if bad:
        return bad
    cfg = config()
    data, why = _payload(args, cfg)
    if data is None:
        return why
    tgt, why = resolve_target(args.get("path"))
    if tgt is None:
        return why
    if not tgt.suffix:
        tgt = tgt.with_name(tgt.name + ".md")
    from . import review_stamp as _rs_mark
    tgt = tgt.with_name(_rs_mark.strip_mark(tgt.name, "write_file"))           # b31 S108: only the review's own write puts CHECKED in a file name
    from . import judge_call                      # build 30 (CRISSA_JUDGE_BACKGROUND): every file she writes is born DRAFT
    born = judge_call.born_draft_on()
    if born:
        tgt = tgt.with_name(judge_call.draft_name(tgt.name))
    if not _ext_ok(tgt.name, cfg):
        return "Refused: only %s files are written." % ", ".join(cfg.get("write_extensions") or [])
    if not SAFE_COMP_RE.match(tgt.name):
        return "Refused: '%s' is not a plain file name (letters, numbers, space, dash, dot, underscore)." % tgt.name
    share = _real(_share_root())
    if tgt.parent == share:
        share.mkdir(parents=True, exist_ok=True)
    elif not tgt.parent.is_dir():
        return "Refused: the folder %s is not there; make it first with make_folder." % tgt.parent
    refuse = write_reach(tgt) or _office_place(tgt) or secret_gate(tgt, content=data, what="write")
    if refuse:
        return refuse
    note = ""
    if os.path.lexists(tgt):
        nxt = _next_free(tgt)
        note = " (%s was taken, so this is a new file)" % tgt.name
        tgt = nxt
    mode = _mode()
    if born:
        data = judge_call.stamp_data(data, tgt.suffix)
    try:
        fd = os.open(tgt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        return "Refused: the file could not be made (%s)." % type(exc).__name__
    with os.fdopen(fd, "wb") as fp:
        fp.write(data)
    _ledger_add(tgt, len(data))
    _log("write_file", tgt, len(data), mode)
    LAST_DETAIL.update(ok=True, tool="write_file", name=tgt.name, bytes=len(data))
    if born:
        jid = judge_call.enqueue_for(tgt.name, str(tgt.parent))
        who = "the open-loop check" if judge_call.is_open_loop_draft(tgt.name, str(tgt.parent)) else "a judge"
        note += (" It is a DRAFT: the name says so and %s reads it in the background (%s); say plainly that it is a draft."
                 % (who, jid or ("no check could be queued" if who != "a judge" else "no judge could be queued")))
    return "Wrote %s (%d bytes)%s." % (tgt, len(data), note)


def _append(args: dict) -> str:
    bad = _gate_write()
    if bad:
        return bad
    cfg = config()
    data, why = _payload(args, cfg)
    if data is None:
        return why
    tgt, why = resolve_target(args.get("path"))
    if tgt is None:
        return why
    if in_vault(tgt):
        return vault_refusal()
    rec = _ledger().get(str(tgt))
    if not rec:
        return "Refused: append_to_file only adds to a file this skill wrote itself; that one is not on the list."
    try:
        st = os.lstat(tgt)
    except OSError:
        return "Refused: that file is no longer there."
    if not os.path.isfile(tgt) or os.path.islink(tgt) or (st.st_ino, st.st_dev) != (rec.get("ino"), rec.get("dev")):
        return "Refused: that file is not the one this skill wrote."
    refuse = write_reach(tgt) or _office_place(tgt) or secret_gate(tgt, content=data, what="write")
    if refuse:
        return refuse
    if st.st_size + len(data) > int(cfg.get("max_file_bytes_after_append") or 1048576):
        return "Refused: the file would pass its size limit. Write a new file instead."
    mode = _mode()
    fd = os.open(tgt, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
    with os.fdopen(fd, "ab") as fp:
        fp.write(data)
    _ledger_add(tgt, st.st_size + len(data))
    _log("append_to_file", tgt, len(data), mode)
    LAST_DETAIL.update(ok=True, tool="append_to_file", name=tgt.name, bytes=len(data))
    from . import judge_call, review_stamp
    if judge_call.born_draft_on() and review_stamp.tag_of(tgt.name) == "DRAFT":
        judge_call.enqueue_for(tgt.name, str(tgt.parent))          # the file changed: the judge reads it again
    return "Added %d bytes to %s." % (len(data), tgt)


def run(name: str, args) -> str:
    """One call. Never raises; every return passes through cap_tool_output."""
    LAST_DETAIL.clear()
    a = args if isinstance(args, dict) else {}
    try:
        fn = {"make_folder": _make_folder, "write_file": _write_file, "append_to_file": _append}.get(str(name or ""))
        raw = fn(a) if fn else "Unknown file tool."
    except Exception as exc:  # noqa: BLE001
        raw = "%s stopped: %s" % (name, type(exc).__name__)
    return cap_tool_output(raw, RESULT_CAP)
