"""crissa_tools_panel: the Control Panel's Tools section, data and actions (build 31, slice 1; dark behind CRISSA_PANEL_TOOLS=1).

ONE ROW PER PASSWORD TOOL (a list with one entry, Mail; a later tool is one more entry). One step: the account address and the
password go in together with 'Turn on', which saves the secret AND turns the tool's switch on. When a secret is saved the row
shows 'saved' with Turn on / Turn off, Replace password and Remove. WRITE-ONLY: view() never holds a secret, act() never
returns one, and nothing here logs a body. The server route that calls this answers this computer only."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

try:
    import crissa_credentials as C
except ImportError:          # the ear package carries a copy beside this file
    from . import crissa_credentials as C
try:
    import crissa_egress as EG
except ImportError:
    try:
        from . import crissa_egress as EG
    except ImportError:
        EG = None

PASSWORD_TOOLS = [
    {"id": "mail", "title": "Mail", "default_account": "crissa@crissa.ai",
     "account_label": "Mail account address",
     "secret_label": "Mail app password for this account (not your computer password)",
     "imap_label": "Incoming mail server (IMAP)", "smtp_label": "Outgoing mail server (SMTP)",
     "copy_label": "Hidden copy of every sent mail to",
     "default_imap": "imap.gmail.com", "default_smtp": "smtp.gmail.com",
     "hover": "Turn on lets Crissa read this mailbox when you ask and save drafts. Nothing is sent until you press Send this draft "
              "for that draft. Use an app password from the mail provider, never your computer login. The password is kept in your Vault, "
              "is never shown again, and Crissa never sees it."},
    {"id": "mail-owner", "title": "Your own mailbox", "default_account": "",
     "account_label": "Your mail address",
     "secret_label": "Mail app password for your own account (not your computer password)",
     "hover": "Crissa reads this mailbox only inside a mail round you start or agreed to, never by the watch. Its text is kept out of "
              "the logs. Nothing is sent without your yes for that draft."}]
_BY_ID = {t["id"]: t for t in PASSWORD_TOOLS}


def on_env() -> bool:
    return str(os.environ.get("CRISSA_PANEL_TOOLS", "0")).strip().lower() in ("1", "true", "yes", "on")


def _flag(home: Path, tool: str) -> Path:
    return Path(home) / "tools" / (tool + ".json")


def is_on(home: Path, tool: str) -> bool:
    try:
        return json.loads(_flag(home, tool).read_text(encoding="utf-8")).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def enabled(home: Path, tool: str) -> bool:
    """On by the tool's own switch (CRISSA_MAIL_TOOL=1 / 0 wins) or by the row's flag."""
    v = str(os.environ.get("CRISSA_%s_TOOL" % tool.upper(), "")).strip().lower()
    return False if v in ("0", "false", "no", "off") else True if v in ("1", "true", "yes", "on") else is_on(home, tool)


def _set_on(home: Path, tool: str, on: bool) -> None:
    p = _flag(home, tool)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"on": bool(on)}), encoding="utf-8")
    os.replace(tmp, p)


# ---- THE DRAFTS AND THE YES (b30 12-23): ONE copy of the two file formats, read by the mail tool through the lib path ----------------
# <home>/tools/mail-pending.json  {draft id: {to, subject, body, sha, ts}}   0600, written by mail_draft, dropped at the send, at Discard, after 7 days
# <home>/mail-send-yes.json       {draft id: {exp, sha}}                      0600, written ONLY by the panel's face-checked key; used once
PENDING_DAYS = 7
YES_SECONDS = 600
_ID_RE = re.compile(r"^[0-9a-f]{16}$")


def send_yes_on() -> bool:
    return str(os.environ.get("CRISSA_MAIL_SEND_YES", "1")).strip().lower() not in ("0", "false", "no", "off")


def copy_on() -> bool:
    return str(os.environ.get("CRISSA_MAIL_COPY", "1")).strip().lower() not in ("0", "false", "no", "off")


def draft_sha(to, subject, body) -> str:
    """The draft's fingerprint: To, subject and body with every run of spaces and line ends made one space (a mail host may rewrite them)."""
    norm = lambda x: re.sub(r"\s+", " ", str(x or "")).strip()          # noqa: E731
    return hashlib.sha256("\x1f".join(norm(x) for x in (to, subject, body)).encode("utf-8")).hexdigest()


def _pending_path(home: Path) -> Path:
    return Path(home) / "tools" / "mail-pending.json"


def _yes_path(home: Path) -> Path:
    return Path(home) / "mail-send-yes.json"


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_private(p: Path, d: dict) -> bool:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, json.dumps(d).encode("utf-8"))
        finally:
            os.close(fd)
        os.replace(tmp, p)
        return True
    except OSError:
        return False


def pending_add(home: Path, did: str, to: str, subject: str, body: str) -> bool:
    d = _read_json(_pending_path(home))
    d[did] = {"to": to, "subject": subject, "body": body, "sha": draft_sha(to, subject, body), "ts": time.time()}
    return _write_private(_pending_path(home), d)


def pending_map(home: Path, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    d = _read_json(_pending_path(home))
    keep = {k: v for k, v in d.items() if isinstance(v, dict) and _ID_RE.match(k) and now - float(v.get("ts") or 0) < PENDING_DAYS * 86400}
    if len(keep) != len(d):
        _write_private(_pending_path(home), keep)
    return keep


def pending_ids(home: Path) -> list:
    return list(pending_map(home))


def pending_drop(home: Path, did: str) -> bool:
    d = _read_json(_pending_path(home))
    if did not in d:
        return False
    d.pop(did)
    return _write_private(_pending_path(home), d)


def yes_grant(home: Path, did: str, now: float | None = None) -> str | None:
    """Record the User's yes for ONE waiting draft (10 minutes, one send, bound to the draft's sha). None when no such draft waits."""
    rec = pending_map(home).get(did)
    if not rec:
        return None
    now = time.time() if now is None else now
    d = _read_json(_yes_path(home))
    d = {k: v for k, v in d.items() if isinstance(v, dict) and float(v.get("exp") or 0) > now}
    d[did] = {"exp": now + YES_SECONDS, "sha": rec["sha"]}
    return rec["sha"] if _write_private(_yes_path(home), d) else None


def yes_take(home: Path, did: str, now: float | None = None) -> str | None:
    """The sha the User said yes to, once; the record is used up (also when it has run out). None = no valid yes."""
    p = _yes_path(home)
    d = _read_json(p)
    rec = d.get(did)
    if not isinstance(rec, dict):
        return None
    d.pop(did, None)
    if not _write_private(p, d):
        return None                                   # the record cannot be used up: no send
    exp = float(rec.get("exp") or 0)
    return str(rec.get("sha") or "") or None if exp >= (time.time() if now is None else now) else None


# ---- THE MAIL ROUND (b30 12-23, job 2): <home>/tools/mail-round.json {open_until, offer_until, since, by}, written ONLY here (the panel's keys and
# the watch's offer); the brain cannot write it (the file skill refuses the kit's state folder). A round is ACTIVE while either time is ahead:
# opened by the face-checked key (one hour), or for 30 minutes after a scheduled offer made under the stored round permission.
ROUND_HOUR_S = 3600.0


def _round_path(home: Path) -> Path:
    return Path(home) / "tools" / "mail-round.json"


def round_read(home: Path) -> dict:
    d = _read_json(_round_path(home))
    return {"open_until": float(d.get("open_until") or 0), "offer_until": float(d.get("offer_until") or 0),
            "since": float(d.get("since") or 0), "by": str(d.get("by") or "")}


def round_active(home: Path, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    r = round_read(home)
    return max(r["open_until"], r["offer_until"]) > now


def round_open(home: Path, by: str = "key", now: float | None = None) -> bool:
    now = time.time() if now is None else now
    r = round_read(home)
    return _write_private(_round_path(home), {"open_until": now + ROUND_HOUR_S, "offer_until": r["offer_until"], "since": now, "by": by})


def round_offer(home: Path, now: float | None = None, minutes: float = 30.0) -> bool:
    now = time.time() if now is None else now
    r = round_read(home)
    return _write_private(_round_path(home), {"open_until": r["open_until"], "offer_until": now + minutes * 60.0,
                                              "since": r["since"] or now, "by": r["by"] or "offer"})


def round_close(home: Path) -> bool:
    return _write_private(_round_path(home), {"open_until": 0, "offer_until": 0, "since": 0, "by": ""})


def _watch_minutes() -> int:
    try:
        d = json.loads((Path(__file__).resolve().parent.parent / "config" / "mail-watch.json").read_text(encoding="utf-8"))
        return max(1, int(d.get("poll_minutes", 15)))
    except Exception:  # noqa: BLE001
        return 15


def _stored_row(name: str, home: Path) -> dict:
    try:
        d = json.loads((Path(home) / "outside-reads.json").read_text(encoding="utf-8"))
        r = d.get(name) if isinstance(d, dict) else None
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def _on_since(row: dict) -> str:
    try:
        return time.strftime("%-d %b %H:%M", time.localtime(float(row.get("at"))))
    except (TypeError, ValueError):
        return ""


def _copy_line(tool: str) -> str:
    return C.notes(tool).get("copy_to", "") if copy_on() else ""


ROUND_START_HOVER = ("Asks Crissa to go through the new mail with you now: the enquiries first, then your own mailbox if it is on. "
                     "The round ends when you say so, or after an hour.")
ROUND_END_HOVER = "Ends the mail round now: its text is cleared from what Crissa holds."


def _watch_view(home: Path, n: dict, t: dict) -> dict:
    row = _stored_row("mail_watch", home)
    on = row.get("on") is True
    host, acct = n.get("imap_host") or t["default_imap"], C.account("mail")
    label = "Watch for new mail: On since %s" % _on_since(row) if on else "Watch for new mail: Off"
    return {"on": on, "label": label, "key": "Turn off" if on else "Turn on",
            "hover": ("Every %d minutes this computer asks %s whether new mail came in for %s and counts the new messages; it reads no sender and no subject. "
                      "It keeps running with this permission, also after a restart, until you turn it off here. No mail is opened and "
                      "nothing is sent." % (_watch_minutes(), host, acct))}


def _round_permit_view(home: Path) -> dict:
    on = _stored_row("mail_round", home).get("on") is True
    return {"on": on, "label": "Mail round at the day's start and at 16:00: %s" % ("On" if on else "Off"), "key": "Turn off" if on else "Turn on",
            "hover": ("At those times Crissa offers the mail round aloud and waits for your yes. It keeps offering with this permission "
                      "until you turn it off here.")}


def view(home: Path) -> dict:
    rows = []
    for t in PASSWORD_TOOLS:
        saved = C.has(t["id"])
        row = {"id": t["id"], "title": t["title"], "on": is_on(home, t["id"]), "saved": saved,
               "account": C.account(t["id"]) if saved else "", "default_account": t["default_account"],
               "account_label": t["account_label"], "secret_label": t["secret_label"], "hover": t["hover"]}
        if t["id"] == "mail":
            n = C.notes("mail") if saved else {}
            row.update(imap_host=n.get("imap_host", ""), smtp_host=n.get("smtp_host", ""), copy_to=n.get("copy_to", ""),
                       imap_label=t["imap_label"], smtp_label=t["smtp_label"], copy_label=t["copy_label"],
                       default_imap=t["default_imap"], default_smtp=t["default_smtp"], send_yes=send_yes_on(),
                       send_host=n.get("smtp_host") or t["default_smtp"], look_host=n.get("imap_host") or t["default_imap"],
                       watch=_watch_view(home, n, t), round_permit=_round_permit_view(home),
                       round_open=round_active(home), round_start_hover=ROUND_START_HOVER, round_end_hover=ROUND_END_HOVER,
                       owner_saved=C.has("mail-owner"),
                       pending=[{"id": k, "to": v["to"], "subject": v["subject"], "body": v["body"], "copy_to": _copy_line("mail")}
                                for k, v in sorted(pending_map(home).items(), key=lambda kv: kv[1].get("ts", 0))] if saved else [])
        rows.append(row)
    return {"ok": True, "tools": rows}


def act(body: dict, home: Path) -> tuple:
    """(http code, answer). The answer is the new view or a plain error; it never holds the secret."""
    b = body if isinstance(body, dict) else {}
    tool, action = str(b.get("tool") or ""), str(b.get("action") or "")
    if tool not in _BY_ID:
        return 404, {"ok": False, "error": "no such tool"}
    secret = str(b.get("secret") or "")
    if action in ("turn_on", "replace"):
        try:
            nts = C.check_notes({k: b[k] for k in ("imap_host", "smtp_host", "copy_to") if k in b}) if tool == "mail" else {}
        except ValueError as e:
            return 400, {"ok": False, "error": str(e)}
        if secret or not C.has(tool):
            if not C.save(tool, str(b.get("account") or ""), secret):
                return 400, {"ok": False, "error": "an account address and a password are both needed"}
        if nts:
            C.set_notes(tool, nts)
        _set_on(home, tool, True)
    elif action == "send_yes":
        did = str(b.get("draft_id") or "")
        if tool != "mail" or not send_yes_on():
            return 403, {"ok": False, "error": "sending by a key is off"}
        if not _ID_RE.match(did) or yes_grant(home, did) is None:
            return 404, {"ok": False, "error": "no such draft is waiting"}
        out = view(home)
        out["ask"] = "Send the draft I just approved, draft id %s." % did
        out["note"] = "Yes recorded. Crissa is sending this draft."
        out["busy_note"] = "Yes recorded. Crissa is busy: say 'send that draft' within 10 minutes."
        return 200, out
    elif action == "discard":
        did = str(b.get("draft_id") or "")
        if _ID_RE.match(did):
            pending_drop(home, did)
            d = _read_json(_yes_path(home))
            if d.pop(did, None) is not None:
                _write_private(_yes_path(home), d)
        out = view(home)
        out["note"] = "Draft discarded here."
        return 200, out
    elif action == "check_now":
        if tool != "mail" or not C.has("mail") or not enabled(home, "mail"):
            return 400, {"ok": False, "error": "turn Mail on first"}
        out = view(home)
        out["ask"] = "Check the mailbox for new mail and tell me what came in."
        out["note"] = "Asked Crissa to check the mail."
        out["busy_note"] = "Crissa is busy. Try again."
        return 200, out
    elif action in ("watch_on", "watch_off", "round_permit_on", "round_permit_off"):
        if tool != "mail" or EG is None:
            return 400, {"ok": False, "error": "no such key"}
        if action.endswith("_on") and not (C.has("mail") and enabled(home, "mail")):
            return 400, {"ok": False, "error": "turn Mail on first"}
        EG.permit_read("mail_watch" if action.startswith("watch") else "mail_round", action.endswith("_on"), "panel", home)
    elif action == "round_start":
        if tool != "mail" or not C.has("mail") or not enabled(home, "mail"):
            return 400, {"ok": False, "error": "turn Mail on first"}
        if not round_open(home, "key"):
            return 500, {"ok": False, "error": "could not start the round"}
        out = view(home)
        out["ask"] = "Start the mail round."
        out["note"] = "Mail round started. Crissa is starting it."
        out["busy_note"] = "Mail round started. Crissa is busy: say 'start the mail round'."
        return 200, out
    elif action == "round_end":
        round_close(home)
        out = view(home)
        out["note"] = "Mail round ended."
        return 200, out
    elif action == "turn_off":
        _set_on(home, tool, False)
    elif action == "remove":
        _set_on(home, tool, False)
        C.remove(tool)
    else:
        return 400, {"ok": False, "error": "unknown action"}
    return 200, view(home)
