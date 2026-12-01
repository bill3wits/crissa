"""The sentence chunker for the chunked voices (Pocket, Turbo), 2026-10-06.

Split at sentence ends, a sentence longer than max_chars splits at a comma (else a space), short sentences merge up to
min_chars (the first chunk: first_min). 80 chars was the smallest size that still sounded natural in the
2026-10-06 Turbo sweep. first_max (Pocket only) caps the FIRST chunk so the first clip is short and she
starts sooner; later chunks use max_chars. No torch, no model: tests import it bare.

CLAUSE CUT (2026-11-25, crissa-09; his question "she pauses before 'ships were safe' ... could we chunk at the
nearest comma ahead of chunk limits?"): every chunk seam is a pause (0.15-0.5 s measured on Turbo), and the space
fallback put it inside a phrase ("...keep the lamp burning until the | ships were safe."). clause=True: a long sentence
is cut at a comma (the same rule), else BEFORE a clause word (CLAUSE_WORDS) before the limit, else at the first comma
or clause word past it, else not at all: never at a bare space. clause=False (the default) is the old cut byte for byte.
"""
from __future__ import annotations

import re

_ABBR = r"(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bvs\.)(?<!\be\.g\.)(?<!\bi\.e\.)"
_RE_SENT = re.compile(_ABBR + r"(?<=[.!?;])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])")


CLAUSE_WORDS = ("until", "and", "but", "who", "which", "because", "so", "when")
_RE_CLAUSE = re.compile(r" (?=(?:%s) )" % "|".join(CLAUSE_WORDS), re.IGNORECASE)


def _clause_cut(s: str, max_chars: int) -> int:
    """Where clause=True cuts `s` (the index of the space the cut is made at), or -1: no cut."""
    cut = s.rfind(", ", 0, max_chars)
    if cut >= max_chars // 3:
        return cut + 1
    before = [m.start() for m in _RE_CLAUSE.finditer(s, 0, max_chars) if m.start() >= max_chars // 3]
    if before:
        return before[-1]
    comma = s.find(", ", max_chars)
    word = _RE_CLAUSE.search(s, max_chars)
    after = [i for i in (comma + 1 if comma >= 0 else -1, word.start() if word else -1) if 0 < i < len(s) - 1]
    return min(after) if after else -1


def split_long(s: str, max_chars: int, clause: bool = False) -> list[str]:
    out = []
    while max_chars > 0 and len(s) > max_chars:
        if clause:
            cut = _clause_cut(s, max_chars)
        else:
            cut = s.rfind(", ", 0, max_chars)
            if cut < max_chars // 3:
                cut = s.rfind(" ", 0, max_chars)
        if cut <= 0:
            break
        out.append(s[:cut + 1].strip())
        s = s[cut + 1:].strip()
    if s:
        out.append(s)
    return out


def chunk_text(text: str, first_min: int = 0, min_chars: int = 0, max_chars: int = 80,
               first_max: int = 0, clause: bool = False) -> list[str]:
    """Sentences, merged up to min_chars (first chunk: first_min), long ones split at commas.
    first_max > 0: the first chunk is cut again to at most first_max chars (a clause), the rest re-chunked.
    clause: cut at a comma or before a clause word, never at a bare space (see CLAUSE CUT above)."""
    sents: list[str] = []
    for s in _RE_SENT.split((text or "").strip()):
        sents.extend(split_long(s.strip(), max_chars, clause))
    chunks: list[str] = []
    buf = ""
    for s in sents:
        if not s:
            continue
        buf = f"{buf} {s}".strip() if buf else s
        need = first_min if not chunks else min_chars
        if len(buf) >= need:
            chunks.append(buf)
            buf = ""
    if buf:
        if chunks and len(buf) < min_chars // 2 and len(chunks[-1]) + len(buf) <= max_chars:
            chunks[-1] = f"{chunks[-1]} {buf}"
        else:
            chunks.append(buf)
    if first_max > 0 and chunks and len(chunks[0]) > first_max:
        head = split_long(chunks[0], first_max, clause)
        chunks = [head[0], " ".join(head[1:])] + chunks[1:] if len(head) > 1 else chunks
        chunks = [c for c in chunks if c]
    return chunks
