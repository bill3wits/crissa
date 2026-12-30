"""THE VOICE PRINT OF A PERSON WHO IS NOT RECOGNISED, kept under their stranger ID (build 31, S84).

The owner 12-27: "Voice gets recorded in the embeddings under their ID." A voice print is a FACT about a person, never a gate:
nothing here changes who is recognised, and nothing here is ever matched against the owner or enrolled people.

WHAT IS KEPT: the encoder's numbers for the utterance (a print, a list of floats), never the audio. The last unrecognised
utterance's print waits in memory for MAX_AGE_S; the bridge, which finds the stranger's ID from the face, asks the ear to keep it
(the ear's keep_voice route, body {"stranger_id": "x3"}). It is written to
    voice-NNN.json in prints/<stranger_id>/ of the state home's security folder   {"person_id", "modality": "voice", "dim", "encoding", "ts"}
up to MAX_PRINTS per ID, folder 0700, files 0600. Taken once: the same utterance is not kept twice.

CRISSA_STRANGER_ID_FLOW (the same switch as the bridge's): the print is remembered and kept at 1 only; 0 and report do nothing.
Under Security ID-only the ear embeds no voice (id_trail: "never embed here"), so there is no print to keep there.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

MAX_AGE_S = 120.0
MAX_PRINTS = 8
_LOCK = threading.Lock()
_LAST: dict = {"enc": None, "ts": 0.0}


def _on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_STRANGER_ID_FLOW", "report")).strip().lower() in ("1", "on", "true", "yes")


def _floats(emb):
    try:
        if hasattr(emb, "tolist"):
            emb = emb.tolist()
        v = [float(x) for x in emb]
    except (TypeError, ValueError):
        return None
    return v if len(v) >= 2 else None


def remember(emb, now: float | None = None) -> bool:
    """Hold the print of the utterance just heard from a person nobody recognised. False at 0 / report."""
    if not _on():
        return False
    v = _floats(emb)
    if v is None:
        return False
    with _LOCK:
        _LAST.update(enc=v, ts=time.time() if now is None else float(now))
    return True


def keep(stranger_id: str, home=None, now: float | None = None) -> dict:
    sid = str(stranger_id or "")
    if not _on():
        return {"ok": False, "why": "off"}
    why = _guard(sid, home)
    if why:
        return {"ok": False, "why": why}
    sid = sid.lower()
    t = time.time() if now is None else float(now)
    with _LOCK:
        enc, ts = _LAST.get("enc"), float(_LAST.get("ts") or 0)
        if enc is None or t - ts > MAX_AGE_S or t < ts:
            return {"ok": False, "why": "no_fresh_print"}
        _LAST.update(enc=None, ts=0.0)                    # taken once
    h = Path(home) if home is not None else _home()
    d = h / "security" / "prints" / sid
    try:
        d.mkdir(parents=True, exist_ok=True)
        for q in (d.parent.parent, d.parent, d):
            os.chmod(q, 0o700)
        n = len(list(d.glob("voice-*.json")))
        if n >= MAX_PRINTS:
            return {"ok": False, "why": "full"}
        path = d / ("voice-%03d.json" % (n + 1))
        path.write_text(json.dumps({"person_id": sid, "modality": "voice", "dim": len(enc), "encoding": enc, "ts": t,
                                    "note": "a print, not audio; a fact, never a gate"}) + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
        return {"ok": True, "path": str(path)}
    except OSError as e:
        return {"ok": False, "why": type(e).__name__}


_SID = re.compile(r"x[0-9]{1,9}")


def _guard(sid: str, home=None) -> str:
    """THIS FEATURE CANNOT EDIT EXISTING: a print is kept only under x<digits>, and never under an id an owner or enrolled person has
    (a folder of the identity store's people folder). The path is built from the checked id only."""
    if not sid:
        return "no_id"
    if sid != sid.strip() or not _SID.fullmatch(sid.lower()):
        return "not_a_stranger_id"
    env = (os.environ.get("CRISSA_IDENTITY") or os.environ.get("HOUSE_ID_ROOT") or "").strip()
    root = Path(env).expanduser() if env else (Path(home) if home is not None else _home()) / "identity"
    if (root / "people" / sid.lower()).exists():
        return "enrolled_person"
    return ""


def _home() -> Path:
    from .home import HOME
    return Path(HOME)
