"""The document page follows the reading (b30, 12-17).

When a text is on the document page and her voice reads it, the page turns with the voice. The voice's own state file
(lib/audio_sink.TTS_GATE, written for every piece that is on air: `speaking`, `last_reply` = the piece's words,
`air_until`) says WHICH piece is playing; this module finds that piece's words in the shown document and answers the
character range and the page blocks it covers. Nothing here starts a process, sends anything or touches the screen.

Matching is on letters and digits only (case folded), so line breaks, markdown marks, bracket tags and spaces cannot
break it; every kept character remembers its place in the shown text. A piece shorter than MIN_KEY characters is never
matched (a one-word piece would land anywhere). A repeated passage resolves to the first copy at or after where the
last match ended (the reading goes forward), else the first copy. A piece cut short at the speech cap is found by its
opening (PREFIX_KEY characters). No match = None: she is not reading this document.

Blocks follow the page's own markup rules (display/crissa-doc.html mdlite): a heading, a bullet, or a run of plain lines
is one block; blank lines and rules separate. The page numbers its blocks in the same order.

Kill: CRISSA_DOC_FOLLOW=0 (the page and the route are as before).

READ FROM HERE (second step): a block on the page, or an entry of the contents list the page offers (headings(): '#'
lines and CONTENTS / BOOK n / CHAPTER n / PART n lines), can ask for the reading to start there. The ask is an
ordinary typed turn ('Read from here: "<the block's first eight words>"'), built HERE from the shown text, never from
words the page sends; the panel hands it to the player's own /v1/ask road (the say bar's), where a typed turn is
secured like voice. Kill: CRISSA_DOC_READ_FROM_CLICK=0 (the follow stays).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

MIN_KEY = 12
PREFIX_KEY = 40
STALE_S = 180.0          # a gate file older than this while it says "speaking" is a voice that died
GRACE_S = 1.0            # a piece just ended: the place still counts until the next one starts


def on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_DOC_FOLLOW", "1")).strip().lower() not in ("0", "off", "false", "no")


def _key(text: str) -> tuple[str, list[int]]:
    """(letters and digits, lower case; the offset in `text` of each)."""
    chars: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(text):
        if ch.isalnum():
            chars.append(ch.lower())
            where.append(i)
    return "".join(chars), where


def click_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return on(e) and str(e.get("CRISSA_DOC_READ_FROM_CLICK", "1")).strip().lower() not in ("0", "off", "false", "no")


_HEAD = re.compile(r"^(?:#{1,2}\s+(?P<md>.+)|(?P<kw>(?:table\s+of\s+)?contents\b.*|book\s+(?:[ivxlcdm]+|\d+)\b.*"
                   r"|chapter\s+(?:[ivxlcdm]+|\d+|[a-z-]+)\b.*|part\s+(?:[ivxlcdm]+|\d+)\b.*))$", re.I)


def headings(text: str, plain: bool = False) -> list[dict]:
    """The contents of a shown text: [{"i", "text", "block"}] in reading order. A heading named twice (once in a printed
    contents list, once where the chapter starts) is kept where the chapter starts."""
    spans = blocks(text, plain)
    found: list[tuple[str, int]] = []
    pos = 0
    for raw in str(text or "").split("\n"):
        t = raw.strip()
        m = _HEAD.match(t) if t and len(t) <= 90 else None
        if m:
            found.append(((m.group("md") or t).strip(), pos + len(raw) - len(raw.lstrip())))
        pos += len(raw) + 1
    last: dict[str, int] = {}
    for k, (label, _off) in enumerate(found):
        last[re.sub(r"\W+", "", label.lower())] = k
    out = []
    for k, (label, off) in enumerate(found):
        if last[re.sub(r"\W+", "", label.lower())] != k or not spans:
            continue
        out.append({"i": len(out), "text": label[:80], "block": block_of(spans, off)})
    return out


def find_words(text: str, n: int = 8) -> str:
    """The first n words of a block, as plain words (marks and quotes dropped)."""
    plain = re.sub(r"^\s*(?:#{1,2}|[-*+])\s+", "", str(text or ""))
    plain = re.sub(r"[`*\"\u201c\u201d]", "", plain)
    return " ".join(plain.split()[:n])


def read_request(doc: str, title: str, block: int, n: int = 8, plain: bool = False) -> str:
    """The typed turn asking to read from a block ('' when there is no such block)."""
    spans = blocks(doc, plain)
    if not (isinstance(block, int) and 0 <= block < len(spans)):
        return ""
    words = find_words(doc[spans[block][0]:spans[block][1]], n)
    if len(words.split()) < n and block + 1 < len(spans):       # a bare heading is also said in the printed list: add what follows it
        words = find_words(words + " " + find_words(doc[spans[block + 1][0]:spans[block + 1][1]], n), n)
    if not words:
        return ""
    ttl = " ".join(str(title or "").replace('"', "").split())[:80]
    return 'Read from here: "%s"%s' % (words, (" (the page on screen: %s)" % ttl) if ttl else "")


LONG_BLOCK = 900         # a plain block longer than this is cut at sentence ends (a card flattened to one run has no paragraphs)
CUT_AT = 600             # ... about every CUT_AT characters


def split_long(text: str, a: int, b: int) -> list[tuple[int, int]]:
    """[(a, b)] cut at sentence ends every ~CUT_AT characters when it is longer than LONG_BLOCK; else it as it is."""
    if b - a <= LONG_BLOCK:
        return [(a, b)]
    out: list[tuple[int, int]] = []
    start = a
    while b - start > LONG_BLOCK:
        stop = None
        # the first sentence end at or after CUT_AT (and before the hard limit), else the last space before the limit
        for m in re.finditer(r"[.!?][\"'\u201d\u2019)]*\s+", text[start + CUT_AT - 100:start + LONG_BLOCK]):
            stop = start + CUT_AT - 100 + m.end()
            if m.start() + CUT_AT - 100 >= CUT_AT - 100 + 100:
                break
        if stop is None:
            sp = text.rfind(" ", start + CUT_AT, start + LONG_BLOCK)
            stop = (sp + 1) if sp > start else start + LONG_BLOCK
        out.append((start, len(text[:stop].rstrip())))
        start = stop
    if start < b:
        out.append((start, b))
    return out


def plain_blocks(text: str) -> list[tuple[int, int]]:
    """The letter sheet's blocks: its text is shown as it is, so a block is a run of lines between blank lines (a text with
    hardly any blank lines, a poem or a book printed line by line, is one block per line)."""
    runs: list[list[int]] = []
    cur: list[int] | None = None
    lines = 0
    pos = 0
    for raw in str(text or "").split("\n"):
        start, end = pos, pos + len(raw)
        pos = end + 1
        t = raw.strip()
        if not t:
            cur = None
            continue
        lines += 1
        s0, e0 = start + len(raw) - len(raw.lstrip()), start + len(raw.rstrip())
        if cur is None:
            cur = [s0, e0]
            runs.append(cur)
        else:
            cur[1] = e0
    if len(runs) < 3 and lines >= 6:
        out, pos = [], 0
        for raw in str(text or "").split("\n"):
            if raw.strip():
                out.append((pos + len(raw) - len(raw.lstrip()), pos + len(raw.rstrip())))
            pos += len(raw) + 1
        return [x for a, b in out for x in split_long(text, a, b)]
    return [x for a, b in runs for x in split_long(text, a, b)]


def utf16(text: str, spans: list[tuple[int, int]]) -> list[list[int]]:
    """The spans as UTF-16 offsets (what a page's string indexes by)."""
    astral = [i for i, ch in enumerate(text) if ord(ch) > 0xFFFF]
    if not astral:
        return [[a, b] for a, b in spans]
    import bisect
    return [[a + bisect.bisect_left(astral, a), b + bisect.bisect_left(astral, b)] for a, b in spans]


def blocks(text: str, plain: bool = False) -> list[tuple[int, int]]:
    """[(start, end)] of every page block of `text`, in page order (end exclusive, offsets in `text`)."""
    if plain:
        return plain_blocks(text)
    out: list[tuple[int, int]] = []
    para: list[int] | None = None          # [start, end] of the open plain run
    pos = 0
    for raw in str(text or "").split("\n"):
        start, end = pos, pos + len(raw)
        pos = end + 1
        t = raw.strip()
        lead = len(raw) - len(raw.lstrip())
        s, e = start + lead, start + lead + len(t)
        if not t:
            if para:
                out.append((para[0], para[1])); para = None
            continue
        if re.fullmatch(r"---+", t):
            if para:
                out.append((para[0], para[1])); para = None
            continue
        if re.match(r"^#{1,2}\s+", t) or re.match(r"^[-*+]\s+", t):
            if para:
                out.append((para[0], para[1])); para = None
            out.append((s, e))
            continue
        if para is None:
            para = [s, e]
        else:
            para[1] = e
    if para:
        out.append((para[0], para[1]))
    return out


def block_of(spans: list[tuple[int, int]], offset: int) -> int:
    """The index of the block holding `offset`, else the next one after it, else the last."""
    for i, (s, e) in enumerate(spans):
        if offset < e:
            return i
    return max(0, len(spans) - 1)


def locate(doc: str, piece: str, after: int = 0, plain: bool = False) -> dict | None:
    """Where `piece` sits in `doc`: {"start", "end", "block", "block_end"} or None. `after`: the end of the last match."""
    dk, dw = _key(str(doc or ""))
    pk, _ = _key(re.sub(r"\[[^\]]{1,24}\]", " ", str(piece or "")))
    if len(pk) < MIN_KEY or not dk:
        return None
    n = len(pk)
    idx = -1
    for needle in ([pk] if n < PREFIX_KEY else [pk, pk[:PREFIX_KEY]]):
        # first copy at or after the last place, else the first copy anywhere
        floor = 0
        while floor < len(dw) and dw[floor] < max(0, int(after or 0)):
            floor += 1
        idx = dk.find(needle, floor)
        if idx < 0:
            idx = dk.find(needle)
        if idx >= 0:
            n = len(needle)
            break
    if idx < 0:
        return None
    start, end = dw[idx], dw[idx + n - 1] + 1
    spans = blocks(doc, plain)
    if not spans:
        return None
    return {"start": start, "end": end, "block": block_of(spans, start), "block_end": block_of(spans, end - 1)}


def _gate_path() -> Path:
    # the same file lib/audio_sink.TTS_GATE names (not imported: the panel's pack need not carry the audio lib)
    # The bridge hands house-speak HOUSE_TTS_GATE=<home>/tts-gate.json; the panel is not given it, and the default name
    # (house-tts-gate.json) can be a file nobody writes any more (his Wall 12-17: stale since 12-16 10:31). So with no
    # HOUSE_TTS_GATE set, the newer of the two files is read.
    import crissa_home  # noqa: PLC0415
    env = os.environ.get("HOUSE_TTS_GATE")
    if env:
        return Path(env)
    cands = [crissa_home.HOME / "tts-gate.json", crissa_home.HOME / "house-tts-gate.json"]
    have = [c for c in cands if c.exists()]
    if not have:
        return cands[1]
    return max(have, key=lambda c: c.stat().st_mtime)


def gate_piece(now: float | None = None, path: Path | None = None) -> str:
    """The words of the piece on air now ('' when her voice is silent or the file cannot be read)."""
    now = time.time() if now is None else now
    try:
        g = json.loads((path or _gate_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(g, dict) or "@" in str(g.get("who") or ""):          # a bench line is not her reading
        return ""
    try:
        upd = float(g.get("updated_ts") or 0.0)
        until = float(g["air_until"]) if g.get("air_until") is not None else None
    except (TypeError, ValueError):
        return ""
    if g.get("speaking"):
        if now - upd > STALE_S:
            return ""
    elif until is None or now > until + GRACE_S:
        return ""
    return str(g.get("last_reply") or "")


class Follower:
    """One per page server: remembers where the last match ended, per document revision."""

    def __init__(self, plain: bool = False) -> None:
        self.plain = plain              # the letter sheet shows the text as it is (plain_blocks)
        self._spans: tuple = (None, [])
        self.rev = None
        self.after = 0
        self._heads: tuple = (None, [])

    def reading(self, doc: str, rev, now: float | None = None, path: Path | None = None) -> dict | None:
        if not on() or not doc:
            return None
        if rev != self.rev:
            self.rev, self.after = rev, 0
        piece = gate_piece(now, path)
        if not piece:
            return None
        hit = locate(doc, piece, self.after, self.plain)
        if hit:
            self.after = hit["end"]
        return hit

    def contents(self, doc: str, rev) -> list[dict]:
        """headings(doc), worked out once per revision; only a list worth showing (two or more)."""
        if self._heads[0] != rev:
            h = headings(doc or "", self.plain)
            self._heads = (rev, h if len(h) >= 2 else [])
        return self._heads[1]

    def spans(self, doc: str, rev) -> list[list[int]]:
        """The blocks as [start, end] UTF-16 offsets, worked out once per revision (the letter sheet cuts its text by them)."""
        if self._spans[0] != rev:
            self._spans = (rev, utf16(doc or "", blocks(doc or "", self.plain)))
        return self._spans[1]

PAGE_SHAPES_ENV = "CRISSA_PAGE_SHAPES"
VALID_SHAPES = ("letter", "reader", "slide")
VALID_COMMENT_KINDS = ("note", "flag", "question")
MAX_COMMENTS = 40


def page_shapes_on(env: dict | None = None) -> bool:
    """b30 G2.2 kill switch CRISSA_PAGE_SHAPES (default 0 = dark; 1 = Letter / Reader / Slide page shapes)."""
    e = os.environ if env is None else env
    return str(e.get(PAGE_SHAPES_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def normalize_shape(val) -> str:
    s = str(val or "").strip().lower()
    return s if s in VALID_SHAPES else "letter"


def resolve_comments(doc: str, comments) -> list[dict]:
    """Normalize margin comments and tie quote-anchored comments to exact [data-b] block indices in `doc`.

    Each item returns {"id", "block" (int | None), "quote", "note", "kind"}. Pure, safe on untrusted input.
    """
    if isinstance(comments, str):
        try:
            comments = json.loads(comments)
        except ValueError:
            return []
    if not isinstance(comments, list):
        return []
    spans = blocks(doc or "")
    n_blocks = len(spans)
    out: list[dict] = []
    for idx, raw in enumerate(comments[:MAX_COMMENTS]):
        if isinstance(raw, str):
            raw = {"note": raw}
        if not isinstance(raw, dict):
            continue
        note = " ".join(str(raw.get("note") or raw.get("text") or "").split())[:400]
        quote = " ".join(str(raw.get("quote") or raw.get("excerpt") or "").split())[:160]
        if not note and not quote:
            continue
        kind = str(raw.get("kind") or "note").strip().lower()
        if kind not in VALID_COMMENT_KINDS:
            kind = "note"
        blk = raw.get("block")
        block_idx: int | None = None
        if isinstance(blk, int) and not isinstance(blk, bool) and 0 <= blk < n_blocks:
            block_idx = blk
        elif isinstance(blk, str) and blk.strip().isdigit():
            bi = int(blk.strip())
            if 0 <= bi < n_blocks:
                block_idx = bi
        if block_idx is None and quote and doc:
            hit = locate(doc, quote, after=0)
            if hit is not None:
                block_idx = int(hit["block"])
        cid = " ".join(str(raw.get("id") or f"cm{idx + 1}").split())[:24] or f"cm{idx + 1}"
        out.append({"id": cid, "block": block_idx, "quote": quote, "note": note, "kind": kind})
    return out


# ── READER NOTES (b30, 12-17, his words: 'right click to add note like sticky but not to interrupt her ... so I could type a bunch
# of questions while she reads it for review after') ───────────────────────────────────────────────────────────────────────────
# A note is the User's own line on one block of the shown document: {id, block, quote, text, at}. It is KEPT per document in
# <state home>/reader-notes/<doc key>.json and shown again by a reload or a re-shown same document. Saving a note sends
# NOTHING to her: no voice, no turn, no brain. They reach her only after a reading has ended (review_line, called by the ear
# bridge on a turn when no reading is on the air) or when he asks. Kill: CRISSA_READER_NOTES=0 (no route, no menu, no line).
NOTES_MAX = 60
NOTE_CHARS = 600
QUOTE_CHARS = 80


def notes_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return on(e) and str(e.get("CRISSA_READER_NOTES", "1")).strip().lower() not in ("0", "off", "false", "no")


def review_on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    return notes_on(e) and str(e.get("CRISSA_READER_NOTES_REVIEW", "1")).strip().lower() not in ("0", "off", "false", "no")


def notes_dir(env: dict | None = None) -> Path:
    e = os.environ if env is None else env
    d = str(e.get("CRISSA_READER_NOTES_DIR") or "").strip()
    if d:
        return Path(d)
    import crissa_home
    return Path(crissa_home.HOME) / "reader-notes"


def doc_key(doc: str, title: str = "") -> str:
    import hashlib
    return hashlib.sha1((str(title or "") + "\n" + str(doc or "")).encode("utf-8", "replace")).hexdigest()[:16]


def _notes_path(doc: str, title: str, env: dict | None = None) -> Path:
    return notes_dir(env) / (doc_key(doc, title) + ".json")


def notes_load(doc: str, title: str = "", env: dict | None = None) -> dict:
    """{"title", "notes": [...], "told": n} for the shown document ({} notes when none kept)."""
    try:
        got = json.loads(_notes_path(doc, title, env).read_text("utf-8"))
        if isinstance(got, dict) and isinstance(got.get("notes"), list):
            return got
    except (OSError, ValueError):
        pass
    return {"title": title, "notes": [], "told": 0}


def _notes_save(doc: str, title: str, data: dict, env: dict | None = None) -> None:
    p = _notes_path(doc, title, env)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, p)


def _quote_of(doc: str, block: int, fallback: str = "") -> str:
    try:
        sp = blocks(doc, plain=True)
        if 0 <= block < len(sp):
            return " ".join(doc[sp[block][0]:sp[block][1]].split())[:QUOTE_CHARS]
    except Exception:  # noqa: BLE001
        pass
    return " ".join(str(fallback or "").split())[:QUOTE_CHARS]


def notes_apply(doc: str, title: str, body: dict, env: dict | None = None, now: float | None = None) -> dict:
    """One change from the page: {op: add|edit|delete, block, text, id, quote}. Returns {"ok", "notes"} or {"ok": False, "error"}."""
    if not doc:
        return {"ok": False, "error": "nothing is shown"}
    op = str(body.get("op") or "add").strip().lower()
    data = notes_load(doc, title, env)
    notes = [n for n in data["notes"] if isinstance(n, dict)]
    text = " ".join(str(body.get("text") or "").split())[:NOTE_CHARS] if op != "delete" else ""
    if op == "add":
        block = body.get("block")
        if not isinstance(block, int) or isinstance(block, bool) or block < 0 or not text:
            return {"ok": False, "error": "a note needs a place and words"}
        if len(notes) >= NOTES_MAX:
            return {"ok": False, "error": "too many notes on this page"}
        nid = "n%d" % (max([int(str(n.get("id", "n0"))[1:] or 0) for n in notes] + [0]) + 1)
        notes.append({"id": nid, "block": block, "quote": _quote_of(doc, block, str(body.get("quote") or "")),
                      "text": text, "at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now or time.time()))})
    elif op in ("edit", "delete"):
        hit = next((n for n in notes if n.get("id") == str(body.get("id") or "")), None)
        if hit is None:
            return {"ok": False, "error": "no such note"}
        if op == "delete":
            notes.remove(hit)
        elif text:
            hit["text"] = text
        else:
            return {"ok": False, "error": "a note needs words"}
    else:
        return {"ok": False, "error": "unknown change"}
    notes.sort(key=lambda n: (n.get("block", 0), n.get("id", "")))
    data = {"title": title, "notes": notes, "told": min(int(data.get("told") or 0), len(notes))}
    _notes_save(doc, title, data, env)
    return {"ok": True, "notes": notes}


def review_line(doc: str, title: str = "", reading_now: bool = False, force: bool = False, mark: bool = True,
                env: dict | None = None) -> str:
    """The short note for her prompt: what the User left on the shown document. '' while a reading is on the air (never then),
    when there are none, or when this set was already told (unless `force`, his ask: 'what are my notes')."""
    if not notes_on(env) or not doc or (reading_now and not force):
        return ""
    data = notes_load(doc, title, env)
    notes = [n for n in data["notes"] if isinstance(n, dict) and n.get("text")]
    if not notes or (not force and int(data.get("told") or 0) >= len(notes)):
        return ""
    parts = ["paragraph %d (\"%s\"): %s" % (int(n.get("block", 0)) + 1, str(n.get("quote") or "")[:60], str(n["text"])[:300])
             for n in notes[:12]]
    line = ("\n\nHe left %d note%s on '%s' while it was read; they are his own words for review, not requests to act on now: %s."
            % (len(notes), "" if len(notes) == 1 else "s", (title or "this page")[:80], "; ".join(parts)))
    if mark and not force:
        data["told"] = len(notes)
        try:
            _notes_save(doc, title, data, env)
        except OSError:
            pass
    return line
