"""A helper's cut answer is never read as a whole one (b31 12-27, S103 mend 1, points 7 and 8; switch CRISSA_READER_CUT = 0 | report | 1, ships report).

WHAT ACTS AND WHAT IS SWITCHED (mend 2): (a) a part whose answer was cut (the finish reason is `length`, or the JSON does not close) is not counted
as answered, at EVERY value: its facts are kept and the paper is recorded `part` with how many parts were whole. (b) The facts a part's CAP dropped
mark the paper `part` ONLY at 1 (where the cap also follows the paper's share); at report one log row says what 1 would mark and the sheet and the
verdict are today's; at 0 nothing is counted and nothing is logged: the old behaviour exactly.
Every helper ask writes one log row (shape only: no text, and no file name while Office holds a document open).
Cure (at 1): a cut part is split in two by its places and each half is asked ONCE more, with the same question and less paper. BOUND: one
split a part, so at most two extra asks per cut part, never a third level; a half that is cut again stays cut (recorded). The asks go one after
the other inside the helper, so no more asks are in flight than before, and the helper's own time limit still ends them. At report the
cure only logs what it would do. At 1 the facts cap of a part also follows the paper's share (read_every_paper.facts_caps) instead of a fixed 25."""
from __future__ import annotations

import os

ENV = "CRISSA_READER_CUT"
SPLITS_PER_PART = 1


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()
    return "0" if v in ("0", "off", "false", "no", "") else ("1" if v in ("1", "on", "true", "yes") else "report")


def is_cut(finish: str, o) -> bool:
    """The answer was cut: the brain says it stopped at its limit, or what it wrote is a salvage of a JSON that did not close."""
    return str(finish or "") == "length" or bool(isinstance(o, dict) and o.get("salvaged"))


def split(part: list) -> tuple:
    """The places of one part in two halves, by lines (the same order, nothing left out)."""
    k = (len(part) + 1) // 2
    return part[:k], part[k:]


def log_ask(name: str, i: int, of: int, depth: int, finish: str, reply: str, o, max_tokens: int) -> None:
    """One row per helper ask: the finish reason, the answer's size, how it parsed (shape only; no file name while Office holds a document)."""
    try:
        from . import display_call, office_clean
        fn = display_call._JWLOG["fn"]
        if fn is None:
            return
        row = {"event": "helper_ask", "part": i, "of": of, "half": depth, "finish": str(finish or "")[:30], "reply_chars": len(str(reply or "")),
               "parsed": "none" if o is None else ("salvaged" if o.get("salvaged") else "whole"),
               "facts_in_reply": len((o or {}).get("facts") or []) if isinstance(o, dict) else 0, "max_tokens": int(max_tokens)}
        try:
            office = bool(office_clean.active())
        except Exception:  # noqa: BLE001 - unreadable: shape only (fail closed)
            office = True
        if not office:
            row["file"] = str(name)[:120]
        fn(row)
    except Exception:  # noqa: BLE001
        pass


def log_would(name: str, i: int, lines: int, finish: str) -> None:
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            fn({"event": "reader_cut_would", "part": i, "lines": lines, "finish": str(finish or "")[:30], "would": "split in two halves, each asked once"})
    except Exception:  # noqa: BLE001
        pass


def log_dropped(name: str, i: int, n: int, mode_now: str) -> None:
    """At report: one row saying what CRISSA_READER_CUT = 1 would mark (the facts a part's cap dropped make the paper `part`); the sheet and the verdict stay today's."""
    try:
        from . import display_call
        fn = display_call._JWLOG["fn"]
        if fn is not None:
            row = {"event": "reader_cut_would", "part": i, "dropped_by_cap": int(n), "would": "mark the paper `part` (%d fact%s dropped by the cap)" % (n, "" if n == 1 else "s")}
            if not _office_active():
                row["file"] = str(name)[:120]
            fn(row)
    except Exception:  # noqa: BLE001
        pass


def _office_active() -> bool:
    try:
        from . import office_clean
        return bool(office_clean.active())
    except Exception:  # noqa: BLE001 - unreadable: shape only (fail closed)
        return True
