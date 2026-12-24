"""Turn ring — recent STT turns in memory, optional JSONL on disk."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path

from .home import EAR
from typing import Any, Optional

RING_MAX = 200
_LOG = logging.getLogger("crissa_ear.turn_log")
_ON = ("1", "on", "true", "yes")
_chmod_logged = False


def facts_text_off_in_office(env=None) -> bool:
    """b30 12-23 (CRISSA_EAR_FACTS_OFFICE_TEXT, ships ON): while the Privacy row is Office with a document open, the looks' TEXT
    in a turn's `ear_facts` is not written to the turns file (the shape stays: count, times, scores). 0 = as before."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_EAR_FACTS_OFFICE_TEXT", "1")).strip().lower() not in ("0", "false", "no", "off")


def _office_with_document(env=None) -> bool:
    """Office and a local document open, read from the bridge's state file (privacy_mode.json): one small file read, no network.
    Privacy row off or the module absent: False (nothing is held open)."""
    e = os.environ if env is None else env
    try:
        try:
            from . import crissa_privacy_mode as P          # a pack's copy beside this file, if it has one
        except ImportError:
            lib = str(Path(__file__).resolve().parents[3] / "lib")
            if lib not in sys.path:
                sys.path.insert(0, lib)
            try:
                import crissa_privacy_mode as P              # noqa: E402
            except ImportError:                              # no module here: the Privacy row's own switch says
                return str(e.get("CRISSA_PRIVACY_MODE") or "").strip().lower() in _ON
        if not P.on(env):
            return False
        return P.mode(env=env) == "office" and bool(P.documents_open(env=env))
    except Exception:  # noqa: BLE001 - cannot be known: the shape is kept, the words are not (fail closed)
        return True


def _no_look_text(entry: dict) -> dict:
    """The entry with every look's words taken out of `ear_facts` (the other keys of each look stay)."""
    ef = entry.get("ear_facts")
    if not isinstance(ef, dict) or not isinstance(ef.get("looks"), list):
        return entry
    out = dict(entry)
    ef2 = dict(ef)
    ef2["looks"] = [({k: v for k, v in lk.items() if k != "text"} if isinstance(lk, dict) else lk) for lk in ef["looks"]]
    out["ear_facts"] = ef2
    return out


def tighten(path: Path) -> None:
    """Mode 0600 on an existing file (never loosened). A failure is logged once and never stops the ear."""
    global _chmod_logged
    try:
        if path.is_file() and (path.stat().st_mode & 0o777) & ~0o600:
            os.chmod(path, 0o600)
    except OSError as exc:
        if not _chmod_logged:
            _chmod_logged = True
            _LOG.warning("turn log: could not tighten %s to 0600 (%s)", path, type(exc).__name__)


def _jsonl_path() -> Optional[Path]:
    """logs/turns.jsonl under the repo unless disabled via RAIL_STT_TURN_JSONL=0."""
    if os.environ.get("RAIL_STT_TURN_JSONL", "1").lower() in ("0", "false", "no"):
        return None
    override = os.environ.get("RAIL_STT_TURN_JSONL_PATH")
    if override:
        return Path(override)
    return EAR / "turns.jsonl"


class TurnLog:
    def __init__(self, maxlen: int = RING_MAX, jsonl: Optional[Path] = None):
        self._ring: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._jsonl = jsonl
        self._seeded = False
        if jsonl is not None:
            tighten(jsonl)
        # After restart, ring is empty but disk may have history — seed for omni/dashboard.
        self._seed_from_jsonl()

    def _seed_from_jsonl(self) -> None:
        """Load recent turns from turns.jsonl into memory (oldest→newest).

        Prefer speech rows (non-empty text) so continuous-ear silence cannot
        leave omni with an empty history after restart.

        the User 2026-08-06: only seed turns newer than SEED_MAX_AGE_SEC (default
        15 min). Old ghosts ("zero stuff" etc.) must not reappear after
        silence / restart — disk jsonl stays for train, ring is display-live.
        """
        if self._seeded or self._jsonl is None or not self._jsonl.is_file():
            self._seeded = True
            return
        self._seeded = True
        try:
            max_age = float(os.environ.get("RAIL_STT_SEED_MAX_AGE_SEC", "900"))
            cutoff = time.time() - max(60.0, max_age)
            size = self._jsonl.stat().st_size
            with self._jsonl.open("rb") as f:
                # Read a larger tail so we can filter for speech
                take = min(size, 8_000_000)
                if size > take:
                    f.seek(size - take)
                    f.readline()
                raw = f.read().decode("utf-8", errors="replace")
            speech: list[dict[str, Any]] = []
            any_rows: list[dict[str, Any]] = []
            for ln in raw.splitlines():
                if not ln.strip():
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                if not isinstance(rec, dict):
                    continue
                ts = rec.get("ts")
                try:
                    ts_f = float(ts) if ts is not None else None
                except (TypeError, ValueError):
                    ts_f = None
                if ts_f is not None and ts_f < cutoff:
                    continue  # too old for live display seed
                any_rows.append(rec)
                if (rec.get("text") or "").strip() or rec.get("error"):
                    speech.append(rec)
            # Prefer speech-only seed; fall back to any if file has no text yet
            chosen = speech if speech else any_rows
            chosen = chosen[-self._ring.maxlen :]
            with self._lock:
                for rec in chosen:
                    self._ring.append(rec)
        except Exception:
            pass

    def append(self, turn: dict[str, Any], via: str = "stt") -> dict[str, Any]:
        entry = dict(turn)
        entry["ts"] = time.time()
        entry["ts_local"] = time.strftime("%Y-%m-%d %H:%M:%S")
        entry["via"] = via
        # the player reads `her_voice` on a turn (its own-voice check, lib: _mic_busy): a turn the TTS
        # fingerprint veto or the own-voice stamp named as hers carries it
        st = entry.get("stamp") if isinstance(entry.get("stamp"), dict) else {}
        if st.get("tts_veto") or str(st.get("source") or "") == "tts_echo_veto":
            entry["her_voice"] = True
        with self._lock:
            self._ring.append(entry)
        if self._jsonl is not None:
            # Disk is best-effort; the ring is the product.
            try:
                self._jsonl.parent.mkdir(parents=True, exist_ok=True)
                row = _no_look_text(entry) if (facts_text_off_in_office() and _office_with_document()) else entry
                fd = os.open(self._jsonl, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                tighten(self._jsonl)
            except Exception:
                pass
        return entry

    def list(self, n: int = 50, via: str | None = None) -> list[dict[str, Any]]:
        """Newest first. ``via`` is a comma allowlist (e.g. ``ear,stt``)."""
        if not self._seeded:
            self._seed_from_jsonl()
        with self._lock:
            items = list(self._ring)
        items.reverse()
        if via:
            allow = {v.strip().lower() for v in str(via).split(",") if v.strip()}
            if allow:
                items = [
                    t
                    for t in items
                    if str(t.get("via") or "").strip().lower() in allow
                ]
        return items[: max(0, n)]

    def __len__(self) -> int:
        with self._lock:
            return len(self._ring)

    def clear(self) -> int:
        with self._lock:
            n = len(self._ring)
            self._ring.clear()
        return n


_turn_log: Optional[TurnLog] = None


def get_turn_log() -> TurnLog:
    global _turn_log
    if _turn_log is None:
        _turn_log = TurnLog(jsonl=_jsonl_path())
    return _turn_log
