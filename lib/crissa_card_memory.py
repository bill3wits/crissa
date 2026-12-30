"""What this card can run (build 29, part O, 2026-12-12).

Reads config/crissa-card-memory.json, the one table of what each feature needs of the card, and answers: for a given amount of
free card memory, which rows fit. Pure, standard library only, never raises: a missing or damaged file gives [] and a reason
(last_error()). The existing config files stay the readers' source for the face, the voice and Render, and a test holds them
equal to the table.

Build 31 (2026-12-24): a local brain's MEASURED need lives in the table (rows with status "measured"), and two things read it:
  brain_need(row)          the measured hold and need of one brain row (the pack button's second-brain decision reads this)
  start_share(row, free)   THE START RULE "need": the share of the card's free memory that gives the brain the memory of its
                           measured start, in place of a share of whatever is free. Used only when CRISSA_BRAIN_START_RULE
                           is "need"; the shipped value is "free" (the rule as it was). The brain lane scripts ask through
                           the command below and keep their own rule whenever this one cannot answer.
  python3 crissa_card_memory.py brain-share --row ID [--card "total,used"] [--head-up 0|1] [--head-config FILE]
      exit 0  prints "<share> <pool cap in tokens, 0 = none>"; one line on stderr says what was given
      exit 3  the rule is "need" but could not be used (stderr says why): the caller keeps the rule as it was
      exit 4  the rule is "free": nothing is printed and nothing is read
"""
from __future__ import annotations

import json
import math
import os
import sys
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
        if str(os.environ.get("CRISSA_BRAIN_ROWS_EXTRA", "0")).strip().lower() not in ("1", "true", "yes", "on"):   # 0 (shipped) | 1: the rows of the further brains (marked "extra") are read only at 1
            d = dict(d, rows=[r for r in d["rows"] if not (isinstance(r, dict) and r.get("extra"))])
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


# ---- a local brain's measured need, and its share of the card at a start (build 31, 2026-12-24) ----------------------------

START_RULE_ENV = "CRISSA_BRAIN_START_RULE"      # "free" (shipped: a share of what is free, the rule as it was) | "need"
MIB_PER_GB = 1024.0                             # a brain row's GB is the card's own count: MiB / 1024


def start_rule(env=None) -> str:
    """"need" or "free". The environment wins; when it is silent, the person's own tuning file, then the kit's shipped defaults
    (a brain lane started by a unit does not have the launcher's environment). Any word but "need" is "free"."""
    e = os.environ if env is None else env
    # how a local brain's start sizes itself on the card: free (shipped) = a share of whatever is free, as before; need = the memory of its measured start, from the card memory table
    v = str(e.get(START_RULE_ENV, "") or "").strip()
    if not v:
        try:
            import crissa_tuning
            v = str(crissa_tuning.load(e)[0].get(START_RULE_ENV) or crissa_tuning.load_defaults(e)[0].get(START_RULE_ENV) or "")
        except Exception:  # noqa: BLE001  (never raise: the rule as it was)
            v = ""
    return "need" if v.strip().lower() == "need" else "free"


def brain_need(row_id: str, path=None):
    """The measured need of one local brain's row, or None when the row is missing, is not a brain or was never measured
    (last_error() says which). {"row", "label", "preset", "held_gb", "need_gb", "margin_gb", "share", "card_free_mib",
    "pool_cap_tokens", "own_hold_mib", "share_top"}; share and card_free_mib are None when the row has no start block."""
    global _last
    t = _load(path)
    if not t:
        return None
    r = next((x for x in t["rows"] if isinstance(x, dict) and x.get("id") == row_id), None)
    if r is None:
        _last = "the card memory table has no row %s" % (row_id,)
        return None
    label = str(r.get("label") or row_id)
    held, need = _num(r.get("held_gb")), _num(r.get("free_gb_needed"))
    if r.get("group") != "brain" or r.get("status") != "measured" or not held or not need or need < held:
        _last = "%s: the card memory it needs has not been measured" % label
        return None
    s = r.get("start") if isinstance(r.get("start"), dict) else {}
    b = t.get("brain_start") if isinstance(t.get("brain_start"), dict) else {}
    share, ref = _num(s.get("share")), _num(s.get("card_free_mib"))
    if not share or not ref or not 0 < share < 1 or ref <= 0:
        share = ref = None
    cap = _num(s.get("pool_cap_tokens"))
    top = _num(b.get("share_top"))
    return {"row": row_id, "label": label, "preset": str(r.get("preset") or ""), "held_gb": held, "need_gb": need,
            "margin_gb": round(need - held, 3), "share": share, "card_free_mib": ref,
            "pool_cap_tokens": int(cap) if cap and cap > 0 else 0,
            "own_hold_mib": max(0.0, (_num(b.get("engine_own_hold_gb")) or 0.0)) * MIB_PER_GB,
            "share_top": top if top and 0 < top < 1 else None}


def brain_need_for_preset(preset_id: str, path=None):
    """brain_need() of the measured row whose `preset` is this kit preset id; None when there is none."""
    if not preset_id:
        return None
    for r in rows(path):
        if r.get("group") == "brain" and r.get("preset") == preset_id:
            return brain_need(r["id"], path)
    return None


def start_share(row_id: str, free_mib, kept_gb=0.0, path=None) -> dict:
    """THE START RULE "need" for one brain row. free_mib = the card memory free now (MiB, the card's own count); kept_gb = room
    something else must still find after this start (the drawn head when it is installed and not loaded yet).
    {"ok": True, "share": 0.378, "pool_cap_tokens": 0, "why": ...} or {"ok": False, "share": None, ..., "why": the reason}.
    The engine's share is a share of what is FREE at its start, so the share is worked out to give the engine the same amount
    as at its measured start: measured share x (free then - the engine's own hold) / (free now - the engine's own hold),
    rounded UP to three places (never a smaller pool than was measured)."""
    out = {"ok": False, "share": None, "pool_cap_tokens": 0, "why": ""}
    n = brain_need(row_id, path)
    if n is None:
        out["why"] = last_error() or "the card memory this brain needs has not been measured"
        return out
    if n["share"] is None:
        out["why"] = "%s: its row has no measured start to repeat" % n["label"]
        return out
    try:
        free = float(free_mib)
        kept = max(0.0, float(kept_gb or 0.0))
    except (TypeError, ValueError):
        free = kept = 0.0
    if not free > 0 or free != free:
        out["why"] = "the card's free memory could not be read"
        return out
    free_gb = free / MIB_PER_GB
    have = "its measured hold of %s GB + %s GB kept free = %s GB" % (_gb(n["held_gb"]), _gb(n["margin_gb"]), _gb(n["need_gb"]))
    if free_gb - kept < n["need_gb"]:
        out["why"] = ("there is not room on the card for %s at its need (%s; %.1f GB is free%s)" % (
            n["label"], have, free_gb, (", of which %s GB is kept for the drawn head, which is not loaded yet" % _gb(kept)) if kept else ""))
        return out
    own = n["own_hold_mib"]
    given = n["share"] * (n["card_free_mib"] - own)                     # MiB the engine was given at the measured start
    share = math.ceil(given / (free - own) * 1000.0 - 1e-6) / 1000.0
    top = n["share_top"]
    if not 0 < share < 1 or (top is not None and share > top):
        out["why"] = ("%s: giving it the memory of its measured start would take a share of %.3f of what is free, over the top "
                      "share of %s (no start with less room left over has been measured)" % (n["label"], share, _gb(top) if top else "1"))
        return out
    out.update(ok=True, share=share, pool_cap_tokens=n["pool_cap_tokens"],
               why="%s: %s; %.1f GB is free, so a share of %.3f of what is free" % (n["label"], have, free_gb, share))
    return out


def _head_kept_gb(config_path, head_up: str) -> float:
    """Room a drawn head still needs: its larger cap + headroom (the service's own file) when it is installed and does not
    answer yet; 0 when it is loaded (its memory is already counted as used) or not on this computer."""
    try:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return 0.0
    try:
        need = max(float(cfg.get("vram_cap_gb", 11.0)), float(cfg.get("tiny_vram_cap_gb", 14.0))) + float(cfg.get("headroom_gb", 1.0))
    except (TypeError, ValueError, AttributeError):
        return 0.0
    if head_up == "":
        try:
            import urllib.request
            urllib.request.urlopen("http://127.0.0.1:%d/health" % int(cfg.get("port", 8392)), timeout=1)
            head_up = "1"
        except Exception:  # noqa: BLE001
            head_up = "0"
    return 0.0 if head_up == "1" else need


def _card_free_mib(card: str):
    """Free card memory in MiB from "total,used" (the lanes' test hook), else asked of nvidia-smi; None = unreadable."""
    try:
        if not card:
            import subprocess
            card = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.used", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=10).stdout.splitlines()[0]
        total, used = (float(x) for x in card.split(","))
        return total - used
    except Exception:  # noqa: BLE001
        return None


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="The card memory table: a brain's share of the card at its start.")
    ap.add_argument("verb", choices=("brain-share",))
    ap.add_argument("--row", required=True)
    ap.add_argument("--card", default="")
    ap.add_argument("--head-up", default="")
    ap.add_argument("--head-config", default="")
    ap.add_argument("--table", default="")
    a = ap.parse_args(argv)
    if start_rule() != "need":
        return 4
    kept = _head_kept_gb(a.head_config, a.head_up.strip()) if a.head_config else 0.0
    got = start_share(a.row, _card_free_mib(a.card.strip()), kept, a.table or None)
    if not got["ok"]:
        sys.stderr.write("start rule need could not be used: %s\n" % got["why"])
        return 3
    sys.stderr.write("start rule need: %s\n" % got["why"])
    sys.stdout.write("%.3f %d\n" % (got["share"], got["pool_cap_tokens"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
