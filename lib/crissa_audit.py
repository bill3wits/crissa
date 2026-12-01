"""ONE DATED RECORD PER ACTION (the CP audit, 2026-11-12, cut 11: "every action writes a dated record").

Before this, a face-gate pass wrote nothing; a refusal was one undated panel.log line no lane read; a Security change
overwrote security.json with no history; Start/Stop/Restart, add-on Off, Echo cancel, a look worn, a foreign page's
403 and the demo helper's verbs left no trace at all. This module is the one writer, and the Control Panel's Security
log is its reader.

WHERE. `<state home>/logs/security.jsonl`, mode 0600, one JSON object per line, rotated to `security.jsonl.1` past
MAX_BYTES (one old file kept). Uninstall removes it with the state home.

A ROW. {"ts": ISO-8601 with zone, "action", "target", "by", "gate", "outcome", "why"}. `by` names a SURFACE (panel,
menu, face gate, guard, demo), never a person; `target` is a unit, a setting or a library key. Never a key, a
password, spoken text, a person's name, an embedding or a picture: every value is a short single line, and
`target`/`why` pass through a small key masker of its own (below). `gate` is one of passed | refused |
open | not asked | "" (unknown).

READ. `tail(n)` returns the newest rows first, at most `n` (capped at TAIL_MAX), reading only the end of the file,
so a year of rows never stalls the panel.

Kill: CRISSA_PANEL_AUDIT=0 (nothing written; the Security log shows only what other writers keep).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

SWITCH = "CRISSA_PANEL_AUDIT"
NAME = "security.jsonl"
MAX_BYTES = 2_000_000
TAIL_DEFAULT = 200
TAIL_MAX = 1000
FIELD_MAX = 160
FIELDS = ("ts", "action", "target", "by", "gate", "outcome", "why")
GATES = ("passed", "refused", "open", "not asked", "")
_OFFS = ("0", "off", "false", "no")
_LOCK = threading.Lock()
_ONCE: dict = {}


def on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH, "1")).strip().lower() not in _OFFS


def _home() -> Path:
    try:
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path(os.environ.get("CRISSA_HOME") or (Path.home() / ".crissa")).expanduser()


def path(home: Path | None = None) -> Path:
    return Path(home or _home()) / "logs" / NAME


# THE CORE'S OWN SMALL MASKER (this module ships in the player's core, which may not reach the panel's lib/panel_logs):
# a value after a key / token / secret / password / bearer word, and a provider key's shape, become [masked]
_SECRET = re.compile(r"(?i)\b(api[_-]?key|key|token|secret|passw(?:or)?d|bearer|authorization)(\s*[=:]\s*|\s+)([^\s,;]{6,})")
_KEYISH = re.compile(r"\b(?:sk|xai|pk|rk|ghp|gho)[-_][A-Za-z0-9_-]{12,}\b")
MASK = "[masked]"


def _mask(text: str) -> str:
    return _KEYISH.sub(MASK, _SECRET.sub(lambda m: m.group(1) + m.group(2) + MASK, text))


def _clean(v, masked: bool = False) -> str:
    s = re.sub(r"[\r\n\t]+", " ", str(v if v is not None else "")).strip()
    if masked and s:
        s = _mask(s)
    return s[:FIELD_MAX]


def now_iso(t: float | None = None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() if t is None else t))


def row(action: str, *, target="", by="panel", gate="", outcome="", why="", t: float | None = None) -> dict:
    g = _clean(gate)
    return {"ts": now_iso(t), "action": _clean(action), "target": _clean(target, True), "by": _clean(by),
            "gate": g if g in GATES else "", "outcome": _clean(outcome), "why": _clean(why, True)}


def _rotate(p: Path) -> None:
    try:
        if p.stat().st_size > MAX_BYTES:
            os.replace(p, p.with_name(p.name + ".1"))
    except OSError:
        pass


def record(action: str, *, target="", by="panel", gate="", outcome="", why="", home: Path | None = None,
           env: dict | None = None) -> dict | None:
    """Write one row; returns it, or None when the switch is off or the write failed. Never raises."""
    if not on(env) or not str(action or "").strip():
        return None
    r = row(action, target=target, by=by, gate=gate, outcome=outcome, why=why)
    p = path(home)
    try:
        with _LOCK:
            p.parent.mkdir(parents=True, exist_ok=True)
            _rotate(p)
            fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, (json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
            finally:
                os.close(fd)
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass
    except OSError:
        return None
    return r


def record_once(key: str, window_s: float, action: str, **kw) -> dict | None:
    """record() at most once per `key` inside `window_s` (a page that keeps knocking writes one row a minute)."""
    t = time.monotonic()
    with _LOCK:
        last = _ONCE.get(key)
        if last is not None and t - last < window_s:
            return None
        _ONCE[key] = t
        if len(_ONCE) > 512:
            for k in sorted(_ONCE, key=_ONCE.get)[:256]:
                _ONCE.pop(k, None)
    return record(action, **kw)


def _last_lines(p: Path, n: int, chunk: int = 65536) -> list[str]:
    """The last `n` lines of a file, reading backwards in chunks (never the whole file)."""
    try:
        with p.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            pos = fh.tell()
            buf = b""
            while pos > 0 and buf.count(b"\n") <= n:
                step = min(chunk, pos)
                pos -= step
                fh.seek(pos)
                buf = fh.read(step) + buf
    except OSError:
        return []
    lines = [x for x in buf.decode("utf-8", "replace").splitlines() if x.strip()]
    return lines[-n:]


def tail(n: int = TAIL_DEFAULT, home: Path | None = None) -> list[dict]:
    """The newest rows first, at most n (<= TAIL_MAX); the rotated file fills in when the current one is short."""
    n = max(1, min(int(n or TAIL_DEFAULT), TAIL_MAX))
    p = path(home)
    got = _last_lines(p, n)
    if len(got) < n:
        got = _last_lines(p.with_name(p.name + ".1"), n - len(got)) + got
    out = []
    for line in reversed(got):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict):
            out.append({k: d.get(k, "") for k in FIELDS})
    return out


def line_of(r: dict) -> str:
    """One row as the drawer's line: 2026-11-12 08:10:03  restart  crissa-asr.service  gate open  ok  (panel)."""
    ts = str(r.get("ts") or "").replace("T", " ")[:19]
    bits = [ts, r.get("action") or "", r.get("target") or ""]
    if r.get("gate"):
        bits.append("gate " + r["gate"])
    if r.get("outcome"):
        bits.append(r["outcome"])
    if r.get("why"):
        bits.append("- " + r["why"])
    return "  ".join(b for b in bits if b) + ("  (%s)" % r["by"] if r.get("by") else "")
