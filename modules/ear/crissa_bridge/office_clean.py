"""Build 29 part Q2: Office keeps nothing of an open document on disk, and an Office close clears what the bridge holds.

Behind CRISSA_PRIVACY_MODE and only in the Office mode (Home is untouched). While a document is open in Office:
  - the bridge's own event log and its printed copy keep each event's shape (names, numbers, short ids) but not its text
    (redact(): any string outside SAFE_KEYS is replaced by a length mark, a list or dict by its size);
  - the brain request dump is not written (skip_dump());
  - the day log (house_memory append) is not written (skip_memory());
  - her notes tools (remember, add_document) are paused (gate_note_tools()).
At an Office close, clear_holders() empties what the bridge holds in memory and scrubs the rows of her words, the heard roll
and the cancel record written since the first document opened. Fail closed: with the switch on and the mode unreadable, the
bridge acts as Office. The deliverable in the outputs folder is kept on purpose. Pure Python, no network.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import privacy_calls

SAFE_KEYS = frozenset({
    "event", "ts", "why", "name", "tool", "profile", "level", "ms", "chars", "n", "round", "ok", "kind", "op", "mode", "stage",
    "file", "files", "session_id", "step", "shown_chars", "rest_chars", "do", "action", "by", "rc", "pid", "via", "road",
    "tools_ran", "cleared", "who", "error_type", "count", "sizes", "ids", "rid", "state", "reason", "finish"})
# the engine's fixed finish words (S100 mend 1 point 2): `finish` is kept only when it is one of these; any other value is logged as "other"
FINISH_WORDS = frozenset({"stop", "length", "tool_calls", "function_call", "content_filter", "end_turn", "max_tokens", "tool_use"})
CACHE_S = 0.4
_C = {"t": 0.0, "v": False}
_SPAN = {"since": 0.0}
_LOCK = threading.Lock()
NOTE_PAUSED = "NOT DONE: notes are paused while documents are open in Office mode. Close the documents first."


def active(*, fresh: bool = False, now: float | None = None) -> bool:
    """Is a document open in Office mode right now (or, fail closed, can that not be read)? False with the switch off.
    ALSO True while a mail round is open (b30 12-23: the User's own mailbox is being read; CRISSA_MAIL_PRIVATE_LOGS=0 = not)."""
    if _mail_round_private():
        return True
    if not privacy_calls.on():
        return False
    now = time.time() if now is None else now
    with _LOCK:
        if not fresh and now - _C["t"] < CACHE_S:
            return bool(_C["v"])
    try:
        m = privacy_calls._mod()
        if m is None:
            v = True
        else:
            v = m.mode(privacy_calls.HOME) == "office" and bool(m.documents_open(privacy_calls.HOME))
            if privacy_calls._UNRECORDED["n"] and m.mode(privacy_calls.HOME) == "office":
                v = True
    except Exception:  # noqa: BLE001 - unreadable = Office
        v = True
    with _LOCK:
        _C.update(t=now, v=v)
        if v and not _SPAN["since"]:
            _SPAN["since"] = now
    return v


def _mail_round_private() -> bool:
    try:
        from . import mail_watch
        if not mail_watch.private_logs_active():
            return False
    except Exception:  # noqa: BLE001
        return False
    with _LOCK:
        if not _SPAN["since"]:
            _SPAN["since"] = time.time()          # the close scrubs what was written since the round opened
    return True


MAIL_NOTE_PAUSED = "NOT DONE: notes are paused while the User's own mailbox is open in a mail round. End the round first."


def forget_cache() -> None:
    with _LOCK:
        _C.update(t=0.0, v=False)


def note_open() -> None:
    """A document was just opened: the answer is not cached, and the span of this open starts now."""
    forget_cache()
    with _LOCK:
        if not _SPAN["since"]:
            _SPAN["since"] = time.time()


def redact(ev: dict) -> dict:
    """The event with its text taken out: strings outside SAFE_KEYS become a length mark; a file name stays as `file`."""
    out: dict = {}
    for k, v in (ev or {}).items():
        if isinstance(v, (bool, int, float)) or v is None:
            out[k] = v
        elif k == "finish" and isinstance(v, str):
            out[k] = v if v in FINISH_WORDS else "other"
        elif isinstance(v, str):
            out[k] = v if (k in SAFE_KEYS and len(v) <= 120) else "[office: %d chars]" % len(v)
        elif isinstance(v, (list, tuple, dict)):
            out[k] = "[office: %d items]" % len(v)
        else:
            out[k] = "[office]"
    if str((ev or {}).get("name") or "") in ("read_document", "fill_template", "list_documents", "review_deliverable"):
        try:
            a = ev.get("args")
            a = json.loads(a) if isinstance(a, str) else (a or {})
            p = str(a.get("path") or a.get("template_path") or "")
            if p:
                out["file"] = os.path.basename(p)
        except Exception:  # noqa: BLE001
            pass
    return out


def mark(text) -> str:
    """The text of a line a writer is about to put on disk: a length mark while Office holds a document open, else as is."""
    s = str(text or "")
    return "[office: %d chars]" % len(s) if (s and active()) else s


def skip_dump() -> bool:
    return active()


def skip_memory() -> bool:
    return active()


def gate_note_tools(name: str) -> str | None:
    """The tool's result instead of running it, or None. remember / add_document would put document text into recall."""
    if str(name or "") in ("remember", "add_document"):
        if _mail_round_private():
            return MAIL_NOTE_PAUSED
        if active(fresh=True):
            return NOTE_PAUSED
    return None


# ---- the close ---------------------------------------------------------------------------------------------------------
def _scrub_jsonl(p, keep_ts_before: float, fields: tuple, who_crissa_only: bool = False) -> int:
    n = 0
    try:
        if not p.is_file():
            return 0
        rows = []
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                rows.append(ln)
                continue
            if float(r.get("ts") or 0) >= keep_ts_before and (not who_crissa_only or str(r.get("who") or "") == "crissa"):
                for f in fields:
                    if f in r and r[f]:
                        r[f] = "[cleared]"
                        n += 1
                rows.append(json.dumps(r))
            else:
                rows.append(ln)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")
        os.replace(tmp, p)
    except (OSError, ValueError):
        return n
    return n


def clear_holders() -> list[str]:
    """An Office close: empty what the bridge holds and scrub what was written since the first document opened. Returns the
    names cleared, for the one log event. Every step is on its own: one that fails is named failed, never stops the rest."""
    from . import (calculate_call, file_skill_call, cancels, display_call, heard_roll, her_words, job_hold, local_docs, own_tools, template_fill,
                   todo_carry)
    with _LOCK:
        since = _SPAN["since"] or (time.time() - 7200.0)
        _SPAN["since"] = 0.0
    done: list[str] = []

    def step(name, fn):
        try:
            fn()
            done.append(name)
        except Exception as e:  # noqa: BLE001
            done.append("%s (failed: %s)" % (name, type(e).__name__))

    step("job record", lambda: job_hold.clear("privacy_close"))
    step("carried note", todo_carry.CARRY.forget)
    step("tool record", lambda: own_tools._TURN.clear())
    step("work on screen state", lambda: (display_call._WOS.update(armed=False, new_job=False, dead=False, sent=0, round=0),
                                         display_call.work_end()))
    step("job work page state", display_call._JOBW.clear)
    from . import board_call
    step("board", board_call.clear)                    # her board may hold document text: gone at an Office close
    from . import blackboard_call
    step("blackboard", blackboard_call.clear)          # her blackboard may hold working notes: gone at an Office close
    from . import job_queue
    step("background jobs", lambda: job_queue.clear("privacy_close"))     # build 30: a background job's records go with the close
    for mod, label in ((local_docs, "document detail"), (template_fill, "template detail"), (calculate_call, "sum detail"), (file_skill_call, "file detail")):
        step(label, mod.LAST_DETAIL.clear)
    from . import calc_checks, review_ledger
    step("calculator check note", calculate_call.LAST_CHECK.clear)
    step("figures the User gave", calc_checks.clear_user)
    step("read figures", review_ledger.drop_figs)
    step("her words rows", lambda: her_words.scrub(since))
    step("heard roll rows", lambda: _scrub_jsonl(heard_roll.path(), since, ("text",), who_crissa_only=True))
    step("cancel record", lambda: (_scrub_jsonl(cancels.log_path(), since, ("summary", "last_sentence", "next_sentence", "said",
                                                                              "request")), cancels.scrub_current()))
    from .home import HOME as _home
    step("over-line audio", lambda: _clear_over_line_audio(Path(_home) / "logs" / "over-line-audio"))
    from . import asked_answered
    step("asked question", asked_answered.KEPT.reset)      # b31 K1: the kept last question may quote a document
    forget_cache()
    return done


def _clear_over_line_audio(d) -> int:
    """b30 12-18: the ear's ring of over-line turns (crissa_ear/over_line_audio, Home only) is emptied at an Office close.
    Its own files only: the WAV and JSON of each episode, and its temp files."""
    n = 0
    try:
        for p in list(d.iterdir()):
            if p.is_file() and (p.suffix in (".wav", ".json") or p.name.startswith(".ola-")):
                p.unlink()
                n += 1
    except FileNotFoundError:
        pass
    return n
