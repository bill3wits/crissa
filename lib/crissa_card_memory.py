"""What this card can run (build 29, part O, 2026-12-12).

Reads config/crissa-card-memory.json, the one table of what each feature needs of the card, and answers: for a given amount of
free card memory, which rows fit. Pure, standard library only, never raises: a missing or damaged file gives [] and a reason
(last_error()). Nothing in the product calls this yet; no gate, fallback or fit rule reads it. The existing config files stay
the readers' source and a test holds them equal to the table.
"""
from __future__ import annotations

import json
from pathlib import Path

TABLE = Path(__file__).resolve().parents[1] / "config" / "crissa-card-memory.json"
_last = ""


def last_error() -> str:
    """Why the last read returned nothing ('' when it read fine)."""
    return _last


def _load(path=None) -> dict:
    global _last
    _last = ""
    p = Path(path) if path else TABLE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or not isinstance(d.get("rows"), list):
            _last = "the card memory table has no list of rows"
            return {}
        return d
    except Exception as e:  # noqa: BLE001  (never raise)
        _last = "the card memory table could not be read (%s)" % (type(e).__name__,)
        return {}


def table(path=None) -> dict:
    return _load(path)


def rows(path=None) -> list:
    """Every row of the table, in file order ([] with a reason in last_error() when the file is damaged)."""
    return [r for r in _load(path).get("rows", []) if isinstance(r, dict) and r.get("id")]


def row(row_id: str, path=None):
    for r in rows(path):
        if r.get("id") == row_id:
            return r
    return None


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _gb(x) -> str:
    return ("%g" % x)


def can_run(free_gb, path=None) -> list:
    """For each row: {id, label, group, verdict: 'fits' | 'does not fit' | 'not measured', sentence}. free_gb is card memory FREE now."""
    out = []
    try:
        free = float(free_gb)
    except (TypeError, ValueError):
        free = None
    for r in rows(path):
        need = _num(r.get("free_gb_needed"))
        base = {"id": r["id"], "label": r.get("label", r["id"]), "group": r.get("group", "")}
        if need is None:
            why = r.get("card_need_text") or "the card memory it needs has not been measured"
            base.update(verdict="not measured", sentence="%s: %s." % (base["label"], why))
        elif need == 0:
            base.update(verdict="fits", sentence="%s: needs no card." % base["label"])
        elif free is None:
            base.update(verdict="not measured", sentence="%s: the free card memory is not known." % base["label"])
        elif free >= need:
            base.update(verdict="fits", sentence="%s: needs %s GB free and %s GB is free." % (base["label"], _gb(need), _gb(free)))
        else:
            base.update(verdict="does not fit",
                        sentence="%s: needs %s GB free and %s GB is free. %s" % (base["label"], _gb(need), _gb(free), r.get("too_small", "")))
        out.append(base)
    return out
