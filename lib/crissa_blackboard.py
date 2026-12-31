"""THE BLACKBOARD (build 30, 2026-12-16): Crissa's spatial planning canvas on the open Black Wall.

His direction 2026-12-16:
  - HTML Artifacts (display what=artifact) for structured lists, outlines, tables, and detailed documents.
  - Blackboard (this module) for iterative planning, process mapping, and aligning/correcting thoughts:
    "start with crissa writing but make objects draggable by both. She holds the marker and I use words or mouse if desired."

DESIGN:
  - ONE state file (<state home>/blackboard.json), thread-safe, pure stdlib, zero network, Office-safe.
  - Structured objects with short IDs (z1, c1, n1, a1, m1) so Qwen4 edits incrementally (~50-150 tokens) instead of
    regenerating whole pages.
  - Crissa holds the marker: circle, underline, strike, highlight, callout attached to any object ID (follows it when dragged).
  - Both Crissa (via move) and the User (via mouse drag on /blackboard) can drag cards, nodes, and zones.
    Mouse drags and clicks record compact events ("User dragged card c2 into zone 'Blocked'") fed back into Crissa's next turn.
  - Graduate: turns the settled blackboard into a clean standalone HTML Artifact.
  - Kill switch: CRISSA_BLACKBOARD (default 0 = dark until promoted).
"""
from __future__ import annotations

import html as _html
import json
import math
import os
import re
import threading
import time
from pathlib import Path

import crissa_home

ENV = "CRISSA_BLACKBOARD"
MAX_ZONES = 12
MAX_OBJECTS = 60
MAX_ARROWS = 60
MAX_MARKS = 40
MAX_SLIDES = 24
MAX_USER_EVENTS = 12
CANVAS_W = 1200
CANVAS_H = 720
SLIDE_W = 1280
SLIDE_H = 720
CARD_W = 240
CARD_H = 96
NODE_W = 210
NODE_H = 72
ZONE_W = 320
ZONE_H = 520

VALID_MODES = ("blackboard", "slide")
VALID_OBJ_KINDS = ("card", "node", "title", "bullet", "stat", "callout")
VALID_STATUSES = ("open", "done", "risk", "cut", "active")
VALID_MARK_KINDS = ("circle", "underline", "strike", "highlight", "callout")
VALID_COLORS = ("ember", "chalk", "mint", "coral", "sky")
VALID_ARROW_STYLES = ("solid", "dashed")
VALID_POINTER_GESTURES = ("wiggle", "circle", "tap")
POINTER_TTL_S = 6.0

FOLLOW_SPEECH_ENV = "CRISSA_BLACKBOARD_FOLLOW_SPEECH"
SPEECH_STALE_S = 180.0
SPEECH_GRACE_S = 1.5
SPEECH_CHARS_PER_S = 15.5
SPEECH_LEAD_CHARS = 28
SPEECH_FIRST_LEAD_CHARS = 55
_SPEECH_STOPWORDS = frozenset({
    "you", "the", "and", "for", "one", "two", "all", "new", "end", "run",
    "set", "box", "row", "top", "out", "now", "how", "way", "use", "get",
    "see", "can", "are", "not", "but", "our", "its", "has",
})
_SPEECH_ARTICLES = ("the ", "your ", "a ", "an ")
_SPEECH_CIRCLE_RE = re.compile(
    r"\b(?:as you can see|right here|look at|notice|over here|here on|focus on|circle|key step)\b"
)

_DEFAULT_DIMS = {
    "card": (240, 96),
    "node": (210, 72),
    "title": (920, 110),
    "bullet": (420, 220),
    "stat": (240, 136),
    "callout": (520, 110),
}
_PREFIXES = {"card": "c", "node": "n", "title": "t", "bullet": "b", "stat": "k", "callout": "q"}

_LOCK = threading.Lock()


def on(env=None) -> bool:
    """Kill switch CRISSA_BLACKBOARD (default 0 = dark until promoted)."""
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "on", "yes")


def follow_speech_on(env=None) -> bool:
    """Kill switch CRISSA_BLACKBOARD_FOLLOW_SPEECH (default 1 = live speech-synced pointer on)."""
    e = os.environ if env is None else env
    return str(e.get(FOLLOW_SPEECH_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def _as_float(val) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float, str)):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _tts_gate_path(home: Path | None = None, env=None) -> Path:
    e = os.environ if env is None else env
    override = e.get("HOUSE_TTS_GATE")
    if override:
        return Path(override)
    base = Path(home) if home is not None else Path(crissa_home.HOME)
    cands = [base / "tts-gate.json", base / "house-tts-gate.json"]
    have = [c for c in cands if c.exists()]
    if not have:
        return cands[1]
    return max(have, key=lambda c: c.stat().st_mtime)


def _tts_gate_read(home: Path | None = None, path: Path | None = None, env=None) -> dict | None:
    """Pure stdlib read of the live TTS gate JSON; returns None on any error."""
    try:
        target = Path(path) if path is not None else _tts_gate_path(home=home, env=env)
        raw = json.loads(target.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception:  # noqa: BLE001
        return None


_STEP_PREFIX_RE = re.compile(r"^(?:(?:step\s+|#)\d{1,2}(?:[.):\-]\s*|\s+)|\d{1,2}(?:[.):\-]|\s+-)\s+)", re.I)


def _strip_step_prefix(label: str) -> str:
    return _STEP_PREFIX_RE.sub("", str(label or "").strip()).strip()


def _speech_aliases(label: str) -> list[str]:
    raw = str(label or "").strip()
    if not raw:
        return []
    variants = [raw]
    unnum = _strip_step_prefix(raw)
    if unnum and unnum != raw:
        variants.append(unnum)
    for base in list(variants):
        no_paren = re.sub(r"\([^)]*\)", " ", base).strip()
        if no_paren and no_paren != base:
            variants.append(no_paren)
    out: list[str] = []
    seen: set[str] = set()
    for v in variants:
        norm = re.sub(r"[^a-z0-9]+", " ", v.lower()).strip()
        cands = [norm]
        for art in _SPEECH_ARTICLES:
            if norm.startswith(art):
                cands.append(norm[len(art):].strip())
        for c in cands:
            if len(c) < 3 or c in _SPEECH_STOPWORDS or c in seen:
                continue
            seen.add(c)
            out.append(c)
    return out


def _alias_pattern(alias: str) -> re.Pattern[str]:
    tokens = [re.escape(tok) for tok in alias.split()]
    return re.compile(r"(?<![a-z0-9])" + r"[\s\-_/+]+".join(tokens) + r"(?![a-z0-9])")


def _speech_candidates(board: dict) -> list[tuple[int, dict, list[tuple[str, re.Pattern[str]]]]]:
    items: list[tuple[int, dict, list[tuple[str, re.Pattern[str]]]]] = []
    for is_zone, key, field in ((0, "objects", "title"), (1, "zones", "label")):
        raw_list = board.get(key)
        if not isinstance(raw_list, list):
            continue
        for item in raw_list:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            if any(_as_float(item.get(c)) is None for c in ("x", "y", "w", "h")):
                continue
            text_label = str(item.get(field) or item.get("label" if field == "title" else "title") or "")
            aliases = _speech_aliases(text_label)
            if not aliases:
                continue
            items.append((is_zone, item, [(a, _alias_pattern(a)) for a in aliases]))
    return items


def speech_pointer(
    board: dict,
    *,
    now: float | None = None,
    gate: dict | None = None,
    home: Path | None = None,
    env=None,
) -> dict | None:
    """Compute a transient speech-synced pointer matching the active board against live TTS speech."""
    if not follow_speech_on(env) or not isinstance(board, dict):
        return None
    g = gate if gate is not None else _tts_gate_read(home=home, env=env)
    if not isinstance(g, dict) or "@" in str(g.get("who") or "") or not bool(g.get("speaking")):
        return None
    text = str(g.get("last_reply") or "").strip()
    if len(text) < 6:
        return None
    cur_now = float(time.time() if now is None else now)
    upd = _as_float(g.get("updated_ts"))
    if upd is not None and cur_now - upd > SPEECH_STALE_S:
        return None
    raw_end = _as_float(g.get("air_until"))
    if raw_end is not None and raw_end > 0.0 and cur_now > raw_end + SPEECH_GRACE_S:
        return None
    t_start_cand = _as_float(g.get("air_at"))
    if t_start_cand is None or t_start_cand <= 0.0:
        t_start_cand = upd
    if t_start_cand is None or t_start_cand <= 0.0:
        return None
    t_start = float(t_start_cand)
    est_dur = max(1.5, len(text) / SPEECH_CHARS_PER_S)
    t_end = raw_end if (raw_end is not None and raw_end > t_start + 0.3) else (t_start + est_dur)
    if cur_now < t_start - 0.5:
        return None
    frac = max(0.0, min(1.0, (cur_now - t_start) / max(0.5, t_end - t_start)))
    cur_char = int(frac * len(text))

    candidates = _speech_candidates(board)
    if not candidates:
        return None
    text_low = text.lower()
    raw_matches: list[tuple[int, int, int, int, dict]] = []
    for is_zone, item, pats in candidates:
        for alias, pat in pats:
            for m in pat.finditer(text_low):
                raw_matches.append((m.start(), m.end(), -len(alias), is_zone, item))
    if not raw_matches:
        return None

    # Deduplicate overlapping spans (prefer earlier start, longer alias, objects before zones)
    raw_matches.sort(key=lambda t: (t[0], t[2], t[3]))
    accepted: list[tuple[int, int, dict]] = []
    last_end = -1
    for start, end, _neg_len, _is_zone, item in raw_matches:
        if start < last_end:
            continue
        accepted.append((start, end, item))
        last_end = end

    # Deduplicate consecutive identical target mentions within 20 chars
    mentions: list[tuple[int, int, dict]] = []
    for start, end, item in accepted:
        if mentions and str(mentions[-1][2]["id"]) == str(item["id"]) and (start - mentions[-1][0]) <= 20:
            continue
        mentions.append((start, end, item))
    if not mentions:
        return None

    eligible = [idx for idx, m in enumerate(mentions) if m[0] <= cur_char + SPEECH_LEAD_CHARS]
    if eligible:
        mention_idx = eligible[-1]
    elif cur_now >= t_start and mentions[0][0] <= cur_char + SPEECH_FIRST_LEAD_CHARS:
        mention_idx = 0
    else:
        return None

    char_pos, _end_pos, chosen = mentions[mention_idx]
    explicit = board.get("pointer")
    if isinstance(explicit, dict) and explicit.get("source") != "speech":
        exp_ts = _as_float(explicit.get("ts"))
        if exp_ts is not None:
            if exp_ts > t_start + 0.05:
                return None
            if (t_start - 4.0) <= exp_ts <= t_start + 0.05 and str(explicit.get("target") or "") == str(chosen["id"]):
                return None

    win = text_low[max(0, char_pos - 55):min(len(text_low), char_pos + 55)]
    gesture = "circle" if _SPEECH_CIRCLE_RE.search(win) else "wiggle"
    bx, by, bw, bh = chosen["x"], chosen["y"], chosen["w"], chosen["h"]
    return {
        "seq": f"sp-{int(round(t_start * 10))}-{mention_idx}-{chosen['id']}",
        "target": chosen["id"],
        "x": int(round(float(bx) + float(bw) / 2.0)),
        "y": int(round(float(by) + float(bh) / 2.0)),
        "box": {"x": bx, "y": by, "w": bw, "h": bh},
        "gesture": gesture,
        "label": "",
        "color": chosen.get("color") or "ember",
        "ts": round(cur_now, 3),
        "source": "speech",
    }


def with_speech_pointer(
    board: dict,
    *,
    now: float | None = None,
    gate: dict | None = None,
    home: Path | None = None,
    env=None,
) -> dict:
    """Return a shallow copy of board with a transient speech pointer when active; never writes disk."""
    sp = speech_pointer(board, now=now, gate=gate, home=home, env=env)
    if sp is None:
        return board
    return dict(board, pointer=sp)


def state_path(home: Path | None = None) -> Path:
    base = Path(home) if home is not None else Path(crissa_home.HOME)
    return base / "blackboard.json"


def _empty(mode: str = "blackboard") -> dict:
    m = mode if mode in VALID_MODES else "blackboard"
    return {
        "schema": "crissa-blackboard/v1",
        "mode": m,
        "title": "",
        "deck_title": "",
        "rev": 0,
        "updated_at": 0.0,
        "selected_id": "",
        "active_slide": 0,
        "slides": [],
        "zones": [],
        "objects": [],
        "arrows": [],
        "marks": [],
        "notes": "",
        "user_events": [],
        "pointer": None,
    }


def _canvas_w(st: dict) -> int:
    return SLIDE_W if st.get("mode") == "slide" else CANVAS_W


def _slide_snapshot(st: dict, sid: str = "s1") -> dict:
    return {
        "id": sid,
        "title": st.get("title") or "",
        "zones": list(st.get("zones") or []),
        "objects": list(st.get("objects") or []),
        "arrows": list(st.get("arrows") or []),
        "marks": list(st.get("marks") or []),
        "notes": str(st.get("notes") or ""),
    }


def _sync_active_to_slides(st: dict) -> None:
    """Keep slides[active_slide] mirrored with top-level active slide fields when in slide mode."""
    if st.get("mode") != "slide":
        return
    slides = st.get("slides")
    if not isinstance(slides, list) or not slides:
        st["slides"] = [_slide_snapshot(st, "s1")]
        st["active_slide"] = 0
        return
    idx = max(0, min(len(slides) - 1, int(st.get("active_slide") or 0)))
    st["active_slide"] = idx
    sid = str(slides[idx].get("id") or f"s{idx + 1}")
    slides[idx] = _slide_snapshot(st, sid)


def _load_slide_into_top(st: dict, idx: int) -> None:
    slides = st.get("slides") or []
    if not slides:
        return
    idx = max(0, min(len(slides) - 1, int(idx)))
    st["active_slide"] = idx
    sl = slides[idx]
    st["title"] = str(sl.get("title") or "")
    st["zones"] = list(sl.get("zones") or [])
    st["objects"] = list(sl.get("objects") or [])
    st["arrows"] = list(sl.get("arrows") or [])
    st["marks"] = list(sl.get("marks") or [])
    st["notes"] = str(sl.get("notes") or "")
    st["selected_id"] = ""
    st["pointer"] = None


def load(home: Path | None = None) -> dict:
    p = state_path(home)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            base = _empty()
            for k in base:
                if k in raw:
                    base[k] = raw[k]
            return base
    except (OSError, ValueError):
        pass
    return _empty()


def _save_unlocked(st: dict, home: Path | None = None) -> dict:
    _sync_active_to_slides(st)
    p = state_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    st["rev"] = int(st.get("rev") or 0) + 1
    st["updated_at"] = round(time.time(), 3)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return st


def _clean(s: object, limit: int = 160) -> str:
    return " ".join(str(s or "").split())[:limit]


def _next_id(existing: set[str], prefix: str) -> str:
    n = 1
    while f"{prefix}{n}" in existing:
        n += 1
    return f"{prefix}{n}"


def _all_ids(st: dict) -> set[str]:
    out = {z["id"] for z in st["zones"]}
    out |= {o["id"] for o in st["objects"]}
    out |= {a["id"] for a in st["arrows"]}
    out |= {m["id"] for m in st["marks"]}
    return out


def _find_zone(st: dict, ref: str) -> dict | None:
    q = str(ref or "").strip().lower()
    if not q:
        return None
    for z in st["zones"]:
        if z["id"].lower() == q or z["label"].lower() == q:
            return z
    return None


def _find_obj(st: dict, oid: str) -> dict | None:
    q = str(oid or "").strip().lower()
    for o in st["objects"]:
        if o["id"].lower() == q:
            return o
    return None


def _resolve_ref(st: dict, ref: str) -> str:
    """Resolve an arrow/mark reference to a canonical object or zone ID when unambiguous."""
    q = _clean(ref, 120)
    if not q:
        return ""
    ql = q.lower()
    objs = st.get("objects") or []
    zones = st.get("zones") or []
    for col in (objs, zones):
        for item in col:
            iid = str(item.get("id") or "")
            if iid and iid.lower() == ql:
                return iid
    m_idx = re.fullmatch(r"(?:step\s+|#|[ocn])?([1-9]\d*)", ql)
    if m_idx:
        idx = int(m_idx.group(1))
        if 1 <= idx <= len(objs):
            return str(objs[idx - 1]["id"])
    named: list[tuple[str, str]] = []
    for o in objs:
        named.append((str(o.get("id") or ""), str(o.get("title") or "").strip()))
    for z in zones:
        named.append((str(z.get("id") or ""), str(z.get("label") or "").strip()))
    exact = [iid for iid, lbl in named if iid and lbl.lower() == ql]
    if len(exact) == 1:
        return exact[0]
    qu = _strip_step_prefix(q).lower()
    unnum_matches = [
        iid for iid, lbl in named
        if iid and _strip_step_prefix(lbl) and _strip_step_prefix(lbl).lower() in (ql, qu)
    ]
    if len(unnum_matches) == 1:
        return unnum_matches[0]
    return _clean(q, 24)


def _zone_containing(st: dict, x: float, y: float, w: float, h: float) -> str:
    cx, cy = x + w * 0.5, y + h * 0.5
    for z in st["zones"]:
        if z["x"] <= cx <= z["x"] + z["w"] and z["y"] <= cy <= z["y"] + z["h"]:
            return z["id"]
    return ""


def _auto_zone_xy(st: dict) -> tuple[int, int]:
    idx = len(st["zones"])
    cols = 3
    col = idx % cols
    row = idx // cols
    return 40 + col * (ZONE_W + 32), 56 + row * (ZONE_H + 32)


def _auto_obj_xy(st: dict, zone_id: str, kind: str) -> tuple[int, int]:
    w, h = _DEFAULT_DIMS.get(kind, (CARD_W, CARD_H))
    if kind == "title":
        return 60, 44
    if zone_id:
        z = _find_zone(st, zone_id)
        if z is not None:
            in_z = [o for o in st["objects"] if o.get("zone") == z["id"]]
            return int(z["x"] + 22), int(z["y"] + 54 + len(in_z) * (h + 18))
    idx = len(st["objects"])
    if st.get("mode") == "slide":
        non_titles = [o for o in st["objects"] if o.get("kind") != "title"]
        j = len(non_titles)
        cols = 2 if w >= 380 else 3
        col = j % cols
        row = j // cols
        return 60 + col * (w + 36), 168 + row * (h + 28)
    col = idx % 4
    row = idx // 4
    return 56 + col * (w + 36), 68 + row * (h + 28)


def _clamp(val: float, lo: float, hi: float) -> int:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"coordinate must be a finite number, got {val!r}")
    return int(round(max(lo, min(hi, f))))


def _add_zone(st: dict, item: dict, used: set[str]) -> dict:
    if len(st["zones"]) >= MAX_ZONES:
        raise ValueError(f"blackboard zone limit reached ({MAX_ZONES})")
    zid = _clean(item.get("id"), 24) or _next_id(used, "z")
    if zid in used:
        zid = _next_id(used, "z")
    used.add(zid)
    ax, ay = _auto_zone_xy(st)
    x = _clamp(item["x"], 12, CANVAS_W - 120) if item.get("x") is not None else ax
    y = _clamp(item["y"], 12, CANVAS_H - 120) if item.get("y") is not None else ay
    w = _clamp(item["w"], 180, 900) if item.get("w") is not None else ZONE_W
    h = _clamp(item["h"], 140, 660) if item.get("h") is not None else ZONE_H
    col = str(item.get("color") or "ember").strip().lower()
    if col not in VALID_COLORS:
        col = "ember"
    z = {"id": zid, "label": _clean(item.get("label") or item.get("title") or zid, 80), "x": x, "y": y, "w": w, "h": h, "color": col}
    st["zones"].append(z)
    return z


def _add_obj(st: dict, item: dict, used: set[str]) -> dict:
    if len(st["objects"]) >= MAX_OBJECTS:
        raise ValueError(f"blackboard object limit reached ({MAX_OBJECTS})")
    kind = str(item.get("kind") or "card").strip().lower()
    if kind not in VALID_OBJ_KINDS:
        kind = "card"
    prefix = _PREFIXES.get(kind, "c")
    oid = _clean(item.get("id"), 24) or _next_id(used, prefix)
    if oid in used:
        oid = _next_id(used, prefix)
    used.add(oid)
    zref = _find_zone(st, str(item.get("zone") or ""))
    zone_id = zref["id"] if zref else ""
    ax, ay = _auto_obj_xy(st, zone_id, kind)
    dw, dh = _DEFAULT_DIMS.get(kind, (CARD_W, CARD_H))
    max_w = 1160 if st.get("mode") == "slide" else 460
    max_h = 560 if st.get("mode") == "slide" else 280
    cw = _canvas_w(st)
    w = _clamp(item["w"], 120, max_w) if item.get("w") is not None else dw
    h = _clamp(item["h"], 48, max_h) if item.get("h") is not None else dh
    x = _clamp(item["x"], 12, cw - 80) if item.get("x") is not None else ax
    y = _clamp(item["y"], 12, CANVAS_H - 50) if item.get("y") is not None else ay
    if not zone_id and st["zones"]:
        zone_id = _zone_containing(st, x, y, w, h)
    status = str(item.get("status") or "open").strip().lower()
    if status not in VALID_STATUSES:
        status = "open"
    col = str(item.get("color") or ("ember" if kind in ("node", "stat", "callout", "title") else "chalk")).strip().lower()
    if col not in VALID_COLORS:
        col = "chalk"
    raw_body = item.get("body") if item.get("body") is not None else (item.get("sub") if item.get("sub") is not None else item.get("text"))
    if isinstance(raw_body, list):
        body_txt = "\n".join(_clean(x, 120) for x in raw_body if str(x or "").strip())[:600]
    elif kind == "bullet":
        lines = [_clean(ln, 120) for ln in str(raw_body or "").replace("\r", "").split("\n") if ln.strip()]
        body_txt = "\n".join(lines)[:600]
    else:
        body_txt = _clean(raw_body or "", 320)
    obj = {
        "id": oid,
        "kind": kind,
        "title": _clean(item.get("title") or item.get("label") or oid, 120),
        "body": body_txt,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "zone": zone_id,
        "status": status,
        "color": col,
    }
    st["objects"].append(obj)
    return obj


def _add_arrow(st: dict, item: dict, used: set[str]) -> dict:
    if len(st["arrows"]) >= MAX_ARROWS:
        raise ValueError(f"blackboard arrow limit reached ({MAX_ARROWS})")
    src = _resolve_ref(st, _clean(item.get("from") or item.get("src") or item.get("source"), 120))
    dst = _resolve_ref(st, _clean(item.get("to") or item.get("dst") or item.get("target"), 120))
    if not src or not dst:
        raise ValueError("arrow requires 'from' and 'to' object IDs")
    aid = _clean(item.get("id"), 24) or _next_id(used, "a")
    if aid in used:
        aid = _next_id(used, "a")
    used.add(aid)
    style = str(item.get("style") or "solid").strip().lower()
    if style not in VALID_ARROW_STYLES:
        style = "solid"
    arr = {"id": aid, "from": src, "to": dst, "label": _clean(item.get("label") or "", 60), "style": style}
    st["arrows"].append(arr)
    return arr


def _add_mark(st: dict, item: dict, used: set[str]) -> dict:
    if len(st["marks"]) >= MAX_MARKS:
        raise ValueError(f"blackboard mark limit reached ({MAX_MARKS})")
    kind = str(item.get("kind") or "circle").strip().lower()
    if kind not in VALID_MARK_KINDS:
        raise ValueError("mark kind must be one of: " + ", ".join(VALID_MARK_KINDS))
    target = _resolve_ref(st, _clean(item.get("target") or item.get("id_target") or "", 120))
    if not target and (item.get("x") is None or item.get("y") is None):
        raise ValueError("mark requires a target object ID or x/y coordinates")
    mid = _clean(item.get("id"), 24) or _next_id(used, "m")
    if mid in used:
        mid = _next_id(used, "m")
    used.add(mid)
    col = str(item.get("color") or ("coral" if kind == "strike" else "ember")).strip().lower()
    if col not in VALID_COLORS:
        col = "ember"
    mk = {
        "id": mid,
        "kind": kind,
        "target": target,
        "text": _clean(item.get("text") or item.get("note") or "", 100),
        "color": col,
        "x": _clamp(item["x"], 12, CANVAS_W - 20) if item.get("x") is not None else None,
        "y": _clamp(item["y"], 12, CANVAS_H - 20) if item.get("y") is not None else None,
    }
    st["marks"].append(mk)
    return mk


def _populate_slide_items(st: dict, src: dict) -> None:
    used: set[str] = set()
    st["title"] = _clean(src.get("title") or st.get("title") or ("Slide" if st.get("mode") == "slide" else "Blackboard"), 100)
    st["notes"] = _clean(src.get("notes") or "", 600)
    st["zones"], st["objects"], st["arrows"], st["marks"] = [], [], [], []
    for z in (src.get("zones") or []):
        if isinstance(z, dict):
            _add_zone(st, z, used)
    for o in (src.get("objects") or []):
        if isinstance(o, dict):
            _add_obj(st, o, used)
    for ar in (src.get("arrows") or []):
        if isinstance(ar, dict):
            _add_arrow(st, ar, used)
    for mk in (src.get("marks") or []):
        if isinstance(mk, dict):
            _add_mark(st, mk, used)


def _resolve_slide_index(slides: list[dict], ref) -> int | None:
    if isinstance(ref, int) and not isinstance(ref, bool):
        if 1 <= ref <= len(slides):
            return ref - 1
        if 0 <= ref < len(slides):
            return ref
        return None
    s = str(ref or "").strip().lower()
    if not s:
        return None
    if s.isdigit():
        n = int(s)
        if 1 <= n <= len(slides):
            return n - 1
        if 0 <= n < len(slides):
            return n
    for i, sl in enumerate(slides):
        if str(sl.get("id") or "").lower() == s or str(sl.get("title") or "").lower() == s:
            return i
    return None


def _set_pointer(
    st: dict,
    *,
    target: str = "",
    x: float | None = None,
    y: float | None = None,
    gesture: str = "wiggle",
    label: str = "",
    color: str = "ember",
) -> str:
    """Update the virtual on-canvas pointer overlay state (never touches the OS mouse cursor)."""
    g = str(gesture or "wiggle").strip().lower()
    if g not in VALID_POINTER_GESTURES:
        raise ValueError("pointer gesture must be one of: " + ", ".join(VALID_POINTER_GESTURES))
    col = str(color or "ember").strip().lower()
    if col not in VALID_COLORS:
        col = "ember"
    lbl = _clean(label or "", 80)
    tgt = _clean(target or "", 24)
    cw = _canvas_w(st)
    box: dict | None = None
    if tgt:
        item = _find_obj(st, tgt) or _find_zone(st, tgt)
        if item is not None:
            tgt = item["id"]
            box = {"x": item["x"], "y": item["y"], "w": item["w"], "h": item["h"]}
            cx = int(round(item["x"] + item["w"] * 0.5))
            cy = int(round(item["y"] + item["h"] * 0.5))
        elif x is not None and y is not None:
            tgt = ""
            cx = _clamp(x, 12, cw - 12)
            cy = _clamp(y, 12, CANVAS_H - 12)
        else:
            raise ValueError(f"no object or zone with id {tgt!r}")
    else:
        if x is None or y is None:
            raise ValueError("point requires a target object/zone ID or x/y coordinates")
        cx = _clamp(x, 12, cw - 12)
        cy = _clamp(y, 12, CANVAS_H - 12)
    prev = st.get("pointer")
    prev_seq = int(prev.get("seq") or 0) if isinstance(prev, dict) else 0
    st["pointer"] = {
        "seq": prev_seq + 1,
        "target": tgt,
        "x": cx,
        "y": cy,
        "box": box,
        "gesture": g,
        "label": lbl,
        "color": col,
        "ts": round(time.time(), 3),
    }
    where = tgt if tgt else f"({cx}, {cy})"
    return f"shown: pointing at {where} ({g})" + (f": {lbl}" if lbl else "")


def point_at(
    target: str = "",
    *,
    x: float | None = None,
    y: float | None = None,
    gesture: str = "wiggle",
    label: str = "",
    color: str = "ember",
    home: Path | None = None,
) -> dict:
    """Aim the virtual on-canvas pointer at a target object/zone ID or (x, y) coordinates."""
    with _LOCK:
        st = load(home)
        _set_pointer(st, target=target, x=x, y=y, gesture=gesture, label=label, color=color)
        return _save_unlocked(st, home)


def apply_op(args: dict, *, home: Path | None = None) -> tuple[dict, str]:
    """Execute one structured blackboard/slide verb from Crissa. Returns (new_state, short_summary)."""
    a = args if isinstance(args, dict) else {}
    verb = str(a.get("action") or a.get("verb") or "").strip().lower()
    with _LOCK:
        if verb == "clear":
            st = _empty()
            p = state_path(home)
            try:
                if p.is_file():
                    p.unlink()
            except OSError:
                pass
            return st, "cleared: the blackboard is empty"

        st = load(home)
        used = _all_ids(st)

        if verb == "set":
            req_mode = str(a.get("mode") or ("slide" if a.get("slides") else "blackboard")).strip().lower()
            st = _empty(mode=req_mode)
            st["deck_title"] = _clean(a.get("deck_title") or a.get("title") or ("Slides" if st["mode"] == "slide" else "Blackboard"), 100)
            raw_slides = a.get("slides")
            if st["mode"] == "slide" and isinstance(raw_slides, list) and raw_slides:
                built = []
                for idx, sl in enumerate(raw_slides[:MAX_SLIDES]):
                    if not isinstance(sl, dict):
                        continue
                    tmp = _empty(mode="slide")
                    _populate_slide_items(tmp, sl)
                    built.append(_slide_snapshot(tmp, _clean(sl.get("id") or f"s{idx + 1}", 24)))
                if not built:
                    built.append(_slide_snapshot(_empty(mode="slide"), "s1"))
                st["slides"] = built
                _load_slide_into_top(st, 0)
                _save_unlocked(st, home)
                return st, f"shown: slide deck '{st['deck_title']}' ({len(st['slides'])} slide(s), on slide 1)"
            _populate_slide_items(st, a)
            if st["mode"] == "slide":
                st["slides"] = [_slide_snapshot(st, "s1")]
                st["active_slide"] = 0
                _save_unlocked(st, home)
                return st, (
                    f"shown: 16:9 slide '{st['title']}' (slide 1 of 1, {len(st['objects'])} shape(s), "
                    f"{len(st['arrows'])} arrow(s), {len(st['marks'])} mark(s))"
                )
            _save_unlocked(st, home)
            return st, (
                f"shown: blackboard '{st['title']}' ({len(st['zones'])} zone(s), {len(st['objects'])} object(s), "
                f"{len(st['arrows'])} arrow(s), {len(st['marks'])} mark(s))"
            )

        if verb == "new_slide":
            if st.get("mode") != "slide":
                st["mode"] = "slide"
                st["deck_title"] = st.get("deck_title") or st.get("title") or "Slides"
                if st["objects"] or st["zones"] or st["marks"]:
                    st["slides"] = [_slide_snapshot(st, "s1")]
                else:
                    st["slides"] = []
            else:
                _sync_active_to_slides(st)
            if len(st["slides"]) >= MAX_SLIDES:
                raise ValueError(f"slide deck limit reached ({MAX_SLIDES})")
            existing_sids = {str(s.get("id") or "") for s in st["slides"]}
            sid = _next_id(existing_sids, "s")
            tmp = _empty(mode="slide")
            _populate_slide_items(tmp, a)
            st["slides"].append(_slide_snapshot(tmp, sid))
            _load_slide_into_top(st, len(st["slides"]) - 1)
            _save_unlocked(st, home)
            return st, f"shown: added slide {st['active_slide'] + 1} of {len(st['slides'])} ('{st['title']}')"

        if verb == "switch_slide":
            if st.get("mode") != "slide" or not st.get("slides"):
                raise ValueError("not in slide mode; create a slide first")
            _sync_active_to_slides(st)
            idx = _resolve_slide_index(st["slides"], a.get("slide") if a.get("slide") is not None else a.get("index"))
            if idx is None:
                raise ValueError(f"no such slide (have 1..{len(st['slides'])})")
            _load_slide_into_top(st, idx)
            _save_unlocked(st, home)
            return st, f"shown: slide {idx + 1} of {len(st['slides'])} ('{st['title']}')"

        if verb == "delete_slide":
            if st.get("mode") != "slide" or not st.get("slides"):
                raise ValueError("not in slide mode")
            _sync_active_to_slides(st)
            idx = _resolve_slide_index(st["slides"], a.get("slide") if a.get("slide") is not None else (st["active_slide"] + 1))
            if idx is None:
                raise ValueError("no such slide")
            if len(st["slides"]) == 1:
                st = _empty(mode="slide")
                st["slides"] = [_slide_snapshot(st, "s1")]
                _save_unlocked(st, home)
                return st, "shown: cleared the only slide"
            st["slides"].pop(idx)
            _load_slide_into_top(st, min(idx, len(st["slides"]) - 1))
            _save_unlocked(st, home)
            return st, f"shown: deleted slide {idx + 1}; now on slide {st['active_slide'] + 1} of {len(st['slides'])}"

        if verb == "add":
            if a.get("title") and not st["title"]:
                st["title"] = _clean(a.get("title"), 80)
            added = []
            for z in (a.get("zones") or []):
                if isinstance(z, dict):
                    added.append(_add_zone(st, z, used)["id"])
            for o in (a.get("objects") or []):
                if isinstance(o, dict):
                    added.append(_add_obj(st, o, used)["id"])
            for ar in (a.get("arrows") or []):
                if isinstance(ar, dict):
                    added.append(_add_arrow(st, ar, used)["id"])
            for mk in (a.get("marks") or []):
                if isinstance(mk, dict):
                    added.append(_add_mark(st, mk, used)["id"])
            if not added and (a.get("label") or a.get("title") or a.get("kind")):
                k = str(a.get("kind") or "card").strip().lower()
                if k == "zone":
                    added.append(_add_zone(st, a, used)["id"])
                elif k in VALID_MARK_KINDS:
                    added.append(_add_mark(st, a, used)["id"])
                else:
                    added.append(_add_obj(st, a, used)["id"])
            if not added:
                raise ValueError("add requires zones, objects, arrows, marks, or an item with title/label")
            _save_unlocked(st, home)
            return st, f"shown: added {', '.join(added)} to blackboard '{st['title'] or 'Blackboard'}'"

        if verb == "update":
            oid = _clean(a.get("id"), 24)
            obj = _find_obj(st, oid)
            if obj is not None:
                if a.get("title") is not None or a.get("label") is not None:
                    obj["title"] = _clean(a.get("title") if a.get("title") is not None else a.get("label"), 100)
                if a.get("body") is not None or a.get("sub") is not None:
                    obj["body"] = _clean(a.get("body") if a.get("body") is not None else a.get("sub"), 240)
                if a.get("status") is not None and str(a["status"]).lower() in VALID_STATUSES:
                    obj["status"] = str(a["status"]).lower()
                if a.get("color") is not None and str(a["color"]).lower() in VALID_COLORS:
                    obj["color"] = str(a["color"]).lower()
                if a.get("zone") is not None:
                    zref = _find_zone(st, str(a["zone"]))
                    obj["zone"] = zref["id"] if zref else ""
                _save_unlocked(st, home)
                return st, f"shown: updated {obj['id']} ('{obj['title']}')"
            z = _find_zone(st, oid)
            if z is not None:
                if a.get("label") is not None or a.get("title") is not None:
                    z["label"] = _clean(a.get("label") if a.get("label") is not None else a.get("title"), 80)
                if a.get("color") is not None and str(a["color"]).lower() in VALID_COLORS:
                    z["color"] = str(a["color"]).lower()
                _save_unlocked(st, home)
                return st, f"shown: updated zone {z['id']} ('{z['label']}')"
            raise ValueError(f"no object or zone with id {oid!r}")

        if verb == "move":
            oid = _clean(a.get("id"), 24)
            obj = _find_obj(st, oid)
            if obj is not None:
                if a.get("zone"):
                    zref = _find_zone(st, str(a["zone"]))
                    if zref is None:
                        raise ValueError(f"unknown zone {a['zone']!r}")
                    obj["zone"] = zref["id"]
                    if a.get("x") is None or a.get("y") is None:
                        nx, ny = _auto_obj_xy(st, zref["id"], obj["kind"])
                        obj["x"], obj["y"] = nx, ny
                if a.get("x") is not None:
                    obj["x"] = _clamp(a["x"], 12, _canvas_w(st) - 80)
                if a.get("y") is not None:
                    obj["y"] = _clamp(a["y"], 12, CANVAS_H - 50)
                if not a.get("zone") and st["zones"]:
                    obj["zone"] = _zone_containing(st, obj["x"], obj["y"], obj["w"], obj["h"])
                _save_unlocked(st, home)
                return st, f"shown: moved {obj['id']} to ({obj['x']}, {obj['y']})" + (f" in {obj['zone']}" if obj["zone"] else "")
            z = _find_zone(st, oid)
            if z is not None:
                dx = (_clamp(a["x"], 12, CANVAS_W - 120) - z["x"]) if a.get("x") is not None else 0
                dy = (_clamp(a["y"], 12, CANVAS_H - 120) - z["y"]) if a.get("y") is not None else 0
                z["x"] += dx
                z["y"] += dy
                for o in st["objects"]:
                    if o.get("zone") == z["id"]:
                        o["x"] = _clamp(o["x"] + dx, 12, CANVAS_W - 80)
                        o["y"] = _clamp(o["y"] + dy, 12, CANVAS_H - 50)
                _save_unlocked(st, home)
                return st, f"shown: moved zone {z['id']} to ({z['x']}, {z['y']})"
            raise ValueError(f"no object or zone with id {oid!r}")

        if verb == "point":
            msg = _set_pointer(
                st,
                target=str(a.get("target") or a.get("id") or ""),
                x=a.get("x"),
                y=a.get("y"),
                gesture=str(a.get("gesture") or "wiggle"),
                label=str(a.get("label") or a.get("text") or ""),
                color=str(a.get("color") or "ember"),
            )
            _save_unlocked(st, home)
            return st, msg

        if verb == "mark":
            mk = _add_mark(st, a, used)
            _save_unlocked(st, home)
            return st, f"shown: marked {mk['target'] or 'canvas'} with {mk['kind']} ({mk['id']})"

        if verb == "unmark":
            mid = _clean(a.get("id") or a.get("target"), 24).lower()
            before = len(st["marks"])
            st["marks"] = [m for m in st["marks"] if m["id"].lower() != mid and m.get("target", "").lower() != mid]
            removed = before - len(st["marks"])
            _save_unlocked(st, home)
            return st, f"shown: erased {removed} mark(s)"

        if verb == "connect":
            arr = _add_arrow(st, a, used)
            _save_unlocked(st, home)
            return st, f"shown: connected {arr['from']} -> {arr['to']} ({arr['id']})"

        if verb == "remove":
            rid = _clean(a.get("id"), 24).lower()
            if not rid:
                raise ValueError("remove requires an id")
            st["objects"] = [o for o in st["objects"] if o["id"].lower() != rid]
            st["zones"] = [z for z in st["zones"] if z["id"].lower() != rid]
            st["arrows"] = [ar for ar in st["arrows"] if ar["id"].lower() != rid and ar["from"].lower() != rid and ar["to"].lower() != rid]
            st["marks"] = [m for m in st["marks"] if m["id"].lower() != rid and m.get("target", "").lower() != rid]
            if isinstance(st.get("pointer"), dict) and str(st["pointer"].get("target") or "").lower() == rid:
                st["pointer"] = None
            for o in st["objects"]:
                if o.get("zone", "").lower() == rid:
                    o["zone"] = ""
            _save_unlocked(st, home)
            return st, f"shown: removed {rid} from blackboard"

        if verb == "show":
            if st.get("mode") == "slide":
                n_sl = max(1, len(st.get("slides") or []))
                return st, f"shown: slide {int(st.get('active_slide') or 0) + 1} of {n_sl} ('{st['title'] or 'Slide'}', {len(st['objects'])} shape(s))"
            return st, f"shown: blackboard '{st['title'] or 'Blackboard'}' ({len(st['objects'])} object(s))"

        raise ValueError("blackboard action must be one of: set, add, update, move, point, mark, unmark, connect, remove, show, graduate, new_slide, switch_slide, delete_slide, export_deck, clear")


def user_switch_slide(index: int, *, home: Path | None = None) -> dict:
    """Called when the User clicks Prev/Next slide on /blackboard in 16:9 Slide mode."""
    with _LOCK:
        st = load(home)
        if st.get("mode") != "slide" or not st.get("slides"):
            return st
        _sync_active_to_slides(st)
        idx = max(0, min(len(st["slides"]) - 1, int(index)))
        if idx != st.get("active_slide"):
            _load_slide_into_top(st, idx)
            ev = f"User switched to slide {idx + 1} of {len(st['slides'])} ('{st['title']}')"
            st["user_events"] = (st["user_events"] + [{"at": round(time.time(), 2), "text": ev}])[-MAX_USER_EVENTS:]
            return _save_unlocked(st, home)
        return st


def export_deck(*, filename: str = "", out_dir: Path | None = None, home: Path | None = None) -> dict:
    """Export the active Slide deck (or Blackboard snapshot) to a LibreOffice-ready .odp file."""
    with _LOCK:
        st = load(home)
        _sync_active_to_slides(st)
    import crissa_deck_export
    return crissa_deck_export.export_odp(st, out_dir=out_dir, filename=filename, home=home)


def user_drag(oid: str, x: float, y: float, *, home: Path | None = None) -> dict:
    """Called when the User drags a card, node, or zone with the mouse on /blackboard."""
    with _LOCK:
        st = load(home)
        now = round(time.time(), 2)
        obj = _find_obj(st, oid)
        if obj is not None:
            old_z = obj.get("zone") or ""
            obj["x"] = _clamp(x, 12, _canvas_w(st) - 80)
            obj["y"] = _clamp(y, 12, CANVAS_H - 50)
            new_z = _zone_containing(st, obj["x"], obj["y"], obj["w"], obj["h"]) if st["zones"] else ""
            obj["zone"] = new_z
            z_label = ""
            if new_z:
                zf = _find_zone(st, new_z)
                z_label = f" into zone '{zf['label']}' ({new_z})" if zf else f" into {new_z}"
            elif old_z:
                z_label = " out of its zone"
            ev = f"User dragged {obj['kind']} {obj['id']} ('{obj['title']}'){z_label} to ({obj['x']},{obj['y']})"
            st["user_events"] = (st["user_events"] + [{"at": now, "text": ev}])[-MAX_USER_EVENTS:]
            return _save_unlocked(st, home)

        z = _find_zone(st, oid)
        if z is not None:
            nx = _clamp(x, 12, CANVAS_W - 120)
            ny = _clamp(y, 12, CANVAS_H - 120)
            dx, dy = nx - z["x"], ny - z["y"]
            z["x"], z["y"] = nx, ny
            for o in st["objects"]:
                if o.get("zone") == z["id"]:
                    o["x"] = _clamp(o["x"] + dx, 12, CANVAS_W - 80)
                    o["y"] = _clamp(o["y"] + dy, 12, CANVAS_H - 50)
            ev = f"User dragged zone {z['id']} ('{z['label']}') to ({z['x']},{z['y']})"
            st["user_events"] = (st["user_events"] + [{"at": now, "text": ev}])[-MAX_USER_EVENTS:]
            return _save_unlocked(st, home)
        return st


def user_point(oid: str, *, home: Path | None = None) -> dict:
    """Called when the User clicks/selects an object on /blackboard so voice references ('this one') resolve cleanly."""
    with _LOCK:
        st = load(home)
        q = _clean(oid, 24)
        obj = _find_obj(st, q)
        if obj is not None:
            st["selected_id"] = obj["id"]
            ev = f"User pointed at {obj['kind']} {obj['id']} ('{obj['title']}')"
            st["user_events"] = (st["user_events"] + [{"at": round(time.time(), 2), "text": ev}])[-MAX_USER_EVENTS:]
            return _save_unlocked(st, home)
        st["selected_id"] = ""
        return _save_unlocked(st, home)


def clear(*, home: Path | None = None) -> None:
    apply_op({"action": "clear"}, home=home)


def prompt_note(*, home: Path | None = None, consume_events: bool = False) -> str:
    """Compact summary of the active blackboard for Crissa's prompt (0 chars when empty)."""
    with _LOCK:
        st = load(home)
        if not st["objects"] and not st["zones"] and not st["marks"]:
            return ""
        if st.get("mode") == "slide":
            n_sl = max(1, len(st.get("slides") or []))
            lines = [f"Your 16:9 slide deck now ('{st.get('deck_title') or st['title'] or 'Slides'}', slide {int(st.get('active_slide') or 0) + 1}/{n_sl}: '{st['title']}'):"]
        else:
            lines = [f"Your blackboard now ('{st['title'] or 'Blackboard'}'):"]
        if st["zones"]:
            lines.append("Zones: " + ", ".join(f"{z['id']}={z['label']}" for z in st["zones"]))
        marks_by_target: dict[str, list[str]] = {}
        for m in st["marks"]:
            t = m.get("target") or "canvas"
            tag = m["kind"] + (f":'{m['text']}'" if m.get("text") else "")
            marks_by_target.setdefault(t, []).append(f"{m['id']}({tag})")
        for o in st["objects"]:
            zpart = f" [{o['zone']}]" if o.get("zone") else ""
            spart = f" ({o['status']})" if o.get("status") and o["status"] != "open" else ""
            mpart = (" MARKED: " + ", ".join(marks_by_target.get(o["id"], []))) if o["id"] in marks_by_target else ""
            sel = " <SELECTED>" if st.get("selected_id") == o["id"] else ""
            bpart = f" — {o['body']}" if o.get("body") else ""
            lines.append(f"- {o['id']} ({o['kind']}){zpart}{spart}: {o['title']}{bpart}{mpart}{sel}")
        if st["arrows"]:
            lines.append("Arrows: " + "; ".join(
                f"{a['from']}->{a['to']}" + (f" ({a['label']})" if a.get("label") else "")
                for a in st["arrows"]
            ))
        if st["user_events"]:
            lines.append("Recent User mouse actions: " + "; ".join(e["text"] for e in st["user_events"][-5:]))
            if consume_events:
                st["user_events"] = []
                _save_unlocked(st, home)
        return "\n".join(lines)[:2200]


def graduate_to_html(*, home: Path | None = None) -> tuple[str, str]:
    """Convert the current blackboard into a clean standalone HTML Artifact. Returns (title, html)."""
    st = load(home)
    title = st.get("title") or "Blackboard Summary"
    e = _html.escape
    parts = [f"<h1>{e(title)}</h1>"]
    marks_by_target: dict[str, list[dict]] = {}
    for m in st["marks"]:
        marks_by_target.setdefault(m.get("target") or "", []).append(m)

    def _render_obj(o: dict) -> str:
        ms = marks_by_target.get(o["id"], [])
        struck = any(m["kind"] == "strike" for m in ms) or o.get("status") == "cut"
        style = "text-decoration:line-through;opacity:.65;" if struck else ""
        badges = [f'<span class="badge">{e(o["id"])}</span>']
        if o.get("status") and o["status"] != "open":
            badges.append(f'<span class="badge">{e(o["status"])}</span>')
        for m in ms:
            lbl = m["kind"] + (f": {m['text']}" if m.get("text") else "")
            badges.append(f'<span class="badge">{e(lbl)}</span>')
        body = f"<p style='margin:.35em 0 0;color:var(--muted)'>{e(o['body'])}</p>" if o.get("body") else ""
        return f"<div class='card'><div style='{style}'><strong>{e(o['title'])}</strong> {' '.join(badges)}</div>{body}</div>"

    if st["zones"]:
        parts.append("<div class='kpi-grid'>")
        for z in st["zones"]:
            z_objs = [o for o in st["objects"] if o.get("zone") == z["id"]]
            inner = "".join(_render_obj(o) for o in z_objs) or "<p style='color:var(--muted)'>(empty)</p>"
            parts.append(f"<div class='card'><h2>{e(z['label'])}</h2>{inner}</div>")
        parts.append("</div>")
        loose = [o for o in st["objects"] if not o.get("zone")]
        if loose:
            parts.append("<h2>Unassigned</h2>" + "".join(_render_obj(o) for o in loose))
    else:
        parts.append("".join(_render_obj(o) for o in st["objects"]) or "<p>(empty blackboard)</p>")

    if st["arrows"]:
        by_id = {o["id"]: o["title"] for o in st["objects"]}
        rows = "".join(
            f"<tr><td>{e(a['from'])} ({e(by_id.get(a['from'], ''))})</td>"
            f"<td>&rarr;</td>"
            f"<td>{e(a['to'])} ({e(by_id.get(a['to'], ''))})</td>"
            f"<td>{e(a.get('label') or '')}</td></tr>"
            for a in st["arrows"]
        )
        parts.append(f"<h2>Connections</h2><table><tr><th>From</th><th></th><th>To</th><th>Note</th></tr>{rows}</table>")

    import crissa_display
    return title, crissa_display.sanitize_artifact_html("\n".join(parts), title=title)
