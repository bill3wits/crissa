"""EVERY PAPER OF THE FOLDER IS READ (b31 12-27, S103; switch CRISSA_READ_EVERY_PAPER = 0 | report | 1, ships report).

A fill job used to read at most eight papers of a folder and to give the fill one facts text cut at a single cap, so a late paper's facts
were the ones lost. At 1 the job reads EVERY paper (the helpers in batches of the helpers' own limit: the same one-at-a-time / Priority /
heat rules, no more asks in flight than before) and each paper keeps its OWN share of the facts text: a short paper keeps all of its facts,
a long paper is cut alone, by whole fact lines, and says so with its own name. Every fact keeps its paper's name and its place.
report = the job runs exactly as at 0 for the brain and one log row per job says what 1 would do. 0 = the old limits, byte for byte.
This file holds the arithmetic and the log rows only; it reads no file and asks nobody."""
from __future__ import annotations

import os

ENV = "CRISSA_READ_EVERY_PAPER"
CEILING_CHARS = 60000            # the most characters of facts ever given to the brain (about 27 thousand tokens at 2.2 characters a token): a bigger prompt makes the fill slow without making it read better
BLOCK_TOTAL_MAX = CEILING_CHARS  # (kept name)
FACTS_CHARS_PER_TOKEN = 2.2      # MEASURED (the 12-26 trace, both brains): the facts text is JSON-like and every digit is a token. THE ONE FIGURE the room is made from.
OTHER_CHARS_PER_TOKEN = 3.0      # the rest of the ask (the rules, the field list, the printed text): prose, about 3
MARGIN = 0.25                    # a quarter of the brain's window is left unused
OTHER_CHARS_DEFAULT = 20000      # the rest of the fill ask when the fill is not built yet (measured 10 to 20 thousand characters): the larger end
BATCH = 8                        # the helpers' own limit per run (helpers_call.MAX_JOBS)


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()
    return "0" if v in ("0", "off", "false", "no", "") else ("1" if v in ("1", "on", "true", "yes") else "report")


def on(env=None) -> bool:
    return mode(env) == "1"


_ROOM: dict = {"chars": None}


def room_chars(ctx_tokens, other_chars: int, reply_tokens: int, today_cap: int) -> dict:
    """The facts text's room from the serving brain, counted in TOKENS: the window less a quarter of it (the margin), less the rest of the ask (at
    OTHER_CHARS_PER_TOKEN) and the reply; what is left times FACTS_CHARS_PER_TOKEN is the room in characters, never below today's cap, never above
    CEILING_CHARS. No window known (the GET failed) = today's cap. Arithmetic: a 32,768-token window: 24,576 usable; the rest 15,000 characters = 5,000
    tokens, the reply 4,500: 15,076 tokens x 2.2 = 33,000 characters, which need 15,000 tokens: the ask is 24,500 tokens, inside the window.
    A 131,072-token window: 98,304 usable, less 9,500 = 88,800 tokens x 2.2 = 195,000, so the ceiling (60,000 = 27,300 tokens) binds: 37,000 tokens in all."""
    if not ctx_tokens:
        return {"chars": int(today_cap), "source": "today's cap (the brain's window could not be read)", "ctx_tokens": 0}
    usable = int(int(ctx_tokens) * (1.0 - MARGIN))
    left_tokens = usable - int(int(other_chars) / OTHER_CHARS_PER_TOKEN) - int(reply_tokens)
    room = int(left_tokens * FACTS_CHARS_PER_TOKEN)
    return {"chars": max(int(today_cap), min(CEILING_CHARS, room)), "source": "the brain's window", "ctx_tokens": int(ctx_tokens),
            "other_chars": int(other_chars), "reply_tokens": int(reply_tokens), "unbounded_room": int(room)}


def tokens_needed(facts_chars: int, other_chars: int, reply_tokens: int) -> int:
    """The window the ask needs (the same figures run the other way): used by the test that proves the room never overflows a brain."""
    return int(int(facts_chars) / FACTS_CHARS_PER_TOKEN) + int(int(other_chars) / OTHER_CHARS_PER_TOKEN) + int(reply_tokens)


def set_room(chars) -> None:
    _ROOM["chars"] = int(chars) if chars else None


def block_total(n_papers: int, today_cap: int, per_cap: int | None = None) -> int:
    """The facts text's room: what the fill step set from the serving brain (set_room), else today's cap."""
    r = _ROOM["chars"]
    return max(int(today_cap), min(int(r), CEILING_CHARS)) if r else int(today_cap)


def shares(sizes: list, total: int) -> list:
    """Each paper's room in characters: a paper that fits keeps all of it, the room left is shared equally by the papers that do not (a water fill)."""
    n = len(sizes)
    if n == 0:
        return []
    if sum(sizes) <= total:
        return list(sizes)
    out = [0] * n
    left, todo = int(total), sorted(range(n), key=lambda i: sizes[i])
    while todo:
        fair = left // len(todo)
        i = todo[0]
        if sizes[i] <= fair:
            out[i] = sizes[i]
            left -= sizes[i]
            todo.pop(0)
        else:
            for k in todo:
                out[k] = fair
            break
    return out


FACT_LINE_CHARS = 120            # a fact line's usual length in the facts text (measured 71 to 160 in the stored runs)
FACTS_PER_PART_MAX = 120


def facts_caps(sizes: list, room: int, base: int) -> list:
    """(CRISSA_READER_CUT = 1.) The most facts one part of each paper may keep: the paper's own SHARE of the facts text (the room in proportion to its size: a
    long rent roll gets more than a one-page letter) over a usual fact line, never below the fixed cap of before and never above FACTS_PER_PART_MAX."""
    sz = [max(1, int(x)) for x in sizes]
    tot = sum(sz) or 1
    return [min(FACTS_PER_PART_MAX, max(int(base), (int(room) * x // tot) // FACT_LINE_CHARS)) for x in sz]


def whole(doc: dict) -> bool:
    """A paper read WHOLE: no part of it was cut and every part was answered (the reader's own counters, job_chain keeps them as `parts`, `answered`,
    `cut_parts`). A paper read in part cannot be said to have lacked a label. A record with no counters (an older chain) counts as whole."""
    d = doc if isinstance(doc, dict) else {}
    return not d.get("cut_parts") and int(d.get("answered") or 0) >= int(d.get("parts") or 0)


def batches(n: int) -> int:
    return (int(n) + BATCH - 1) // BATCH


def log(event: str, **kw) -> None:
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn(dict(event=event, **kw))
    except Exception:  # noqa: BLE001 - a log row is never worth a failed job
        pass


_SEEN: dict = {}


def log_start(template: str, names: list, read_today: int, key=None) -> None:
    """The row at a job's start: the papers the folder holds, how many a job reads today, how many batches reading them all makes.
    One row per (template, number of papers) in a minute: the start road and the queue's own check both pass here."""
    import time
    key = (str(key or template), len(names), mode())
    now = time.time()
    if now - _SEEN.get(key, 0.0) < 60.0:
        return
    _SEEN[key] = now
    log("read_every_paper_would" if not on() else "read_every_paper", where="start", template=str(template), n_docs=len(names), would_read=len(names),
        read_today=min(len(names), int(read_today)), batches=batches(len(names)), not_read_today=list(names[int(read_today):])[:40])


def log_fill(job: str, per_paper: list, block_today: int, block_would: int, total: int, room: dict | None = None) -> None:
    """The row at the fill: per paper its characters and its share, the block's size as sent and as 1 gives it."""
    log("read_every_paper_would" if not on() else "read_every_paper", where="fill", job=str(job), papers=len(per_paper), per_paper=per_paper,
        block_today=int(block_today), block_would=int(block_would), total_cap=int(total), room=dict(room or {}))
