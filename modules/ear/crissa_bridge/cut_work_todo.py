"""cut_work_todo: work that his words cut is marked unfinished on the to-do (build 30, Priority stage 1 job 3, 2026-12-23).

EAR_BRIDGE_CUT_WORK_TODO = report (the shipped default) | 1 | 0
  0       nothing, no row.
  report  one row `cut_work_todo` for every cut (abort_mouth) with a tool round open; nothing is marked.
  1       the same row, and when the cut is made by his words (cut_rework.HIS_CUTS, the one list, plus the two reasons below)
          in the owner's turn with a tool round open, todo_carry.CARRY.paused(asked, lead) is called BEFORE the cancel token
          moves: the next turn's note names that work as not finished (todo_carry.PAUSED_DID, unchanged). Needs
          EAR_BRIDGE_CARRY_TODO on; with it off the row says why_not "carry off".
Not marked: a stop by a tool or a timer, a cut reading, a document job's stop (job_cut): none of those reasons is in HIS_CUTS.
The mark lives for ONE next turn within todo_carry.carry_s() (300 s); a next turn that runs no tool ends it.
"""
from __future__ import annotations

import os

from . import cut_rework, todo_carry

SWITCH = "EAR_BRIDGE_CUT_WORK_TODO"
ASKED_CHARS = 80


def mode(env=None) -> str:
    """'report' (default; anything unknown) | '1' | '0'."""
    env = os.environ if env is None else env
    v = str(env.get(SWITCH, "report")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v in ("0", "false", "no", "off"):
        return "0"
    return "report"


# a timer's cut whose name begins with a his-cut name (cut_rework reads HIS_CUTS by prefix; "mic_hold_pause_max" is the hold's timer)
NOT_HIS = ("mic_hold_pause_max",)


def is_his_cut(reason: str) -> bool:
    if str(reason or "") in NOT_HIS:
        return False
    return any(str(reason or "").startswith(h) for h in cut_rework.HIS_CUTS)


def on_cut(reason: str, desk, owner: bool, reading: bool = False, carry=None) -> dict | None:
    """Called at the top of abort_mouth. Returns the row to log (None = nothing to log)."""
    m = mode()
    if m == "0" or desk is None or not getattr(desk, "active", False) or not getattr(desk, "round_open", False):
        return None
    carry = todo_carry.CARRY if carry is None else carry
    asked, lead = str(getattr(desk, "asked", "") or ""), str(getattr(desk, "lead", "") or "")
    row = {"event": "cut_work_todo", "mode": m, "reason": str(reason), "round_open": True,
           "rounds": int(getattr(desk, "rounds", 0) or 0), "lead_in_said": bool(getattr(desk, "said", False)),
           "asked": asked[:ASKED_CHARS], "carried": False, "why_not": ""}
    if not is_his_cut(reason):
        row["why_not"] = "not his cut"
    elif reading:
        row["why_not"] = "a reading"
    elif not owner:
        row["why_not"] = "not the owner's turn"
    elif not todo_carry.carry_on():
        row["why_not"] = "carry off"
    elif not asked.strip():
        row["why_not"] = "no ask"
    else:
        last = carry.peek() or {}
        if last.get("paused") and last.get("asked") == todo_carry._quote(asked):
            row["why_not"] = "already marked"
        elif m == "report":
            row["why_not"] = "report only"
        else:
            carry.paused(asked, lead)
            row["carried"] = True
    return row
