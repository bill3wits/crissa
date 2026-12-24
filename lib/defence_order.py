"""THE DEFENCE LADDER'S PAUSE LIMIT BY SPEECH MODE (build 30, 12-16; CRISSA_LADDER_BY_MODE, default 1; 0 = the ladder as merged, no limit).

His rulings 12-16 14:35 to 14:43 ('fast gives up quicker is all ... the max loops delay in a row flag is all'): ONE ladder for both modes,
catch-up pause clip -> stitch hold (the due hold) -> size steps -> tiles. The ONLY difference the menu's Look up row (Smooth | Fast; the key
"lift" in the prefs file the Priority row writes, read by lib/work_return_beat.lift_pref; the operator's HOUSE_WORK_RETURN_RISE wins as it does
for the row) makes is how many catch-up pause clips may come IN A ROW before the pause rung is skipped:
  SMOOTH = CRISSA_LADDER_SMOOTH_MAX (3), FAST = CRISSA_LADDER_FAST_MAX (1);
  busy with tasks (a background job running: jobs/job-*.json state "running"; or her brain serving another request) = CRISSA_LADDER_BUSY_MAX (1)
  in either mode (never more than the mode's own).
Only pause clips count (his 14:39: 'render' = a stock loop played to catch up); holds and size steps never count. A row = consecutive pieces
that needed a pause clip; it resets when a piece draws on time. Past the limit the next rungs are tried (hold, size), then tiles.

next_rung(mode, busy, behind, ...) is the one pure answer (a table test pins it). The readers (mode_now, jobs_busy) touch only files."""
from __future__ import annotations

import glob
import json
import os
import time

PAUSE, STITCH, SIZE, TILES, NONE = "pause", "stitch", "size", "tiles", "none"
SMOOTH, FAST = "smooth", "fast"
ORDER = (PAUSE, STITCH, SIZE, TILES)          # one ladder, both modes (SIZE may be taken once per step the ladder holds)
MAX_ENV = {SMOOTH: ("CRISSA_LADDER_SMOOTH_MAX", 3), FAST: ("CRISSA_LADDER_FAST_MAX", 1), "busy": ("CRISSA_LADDER_BUSY_MAX", 1)}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_LADDER_BY_MODE", "1")).strip().lower() not in ("0", "off", "false", "no")


def _mode(m) -> str:
    return FAST if str(m or "").strip().lower() == FAST else SMOOTH


def pause_max(mode, env=None, busy=False) -> int:
    """Catch-up pause clips in a row allowed: CRISSA_LADDER_SMOOTH_MAX 3 / CRISSA_LADDER_FAST_MAX 1; busy with tasks: CRISSA_LADDER_BUSY_MAX (1),
    never more than the mode's own."""
    e = os.environ if env is None else env
    if busy:
        return min(pause_max(mode, env), pause_max("busy", env))
    name, dflt = MAX_ENV[mode if mode == "busy" else _mode(mode)]
    try:
        return max(0, int(float(e.get(name, dflt))))
    except (TypeError, ValueError):
        return dflt


def pause_allowed(mode, busy, pauses_in_row: int, env=None) -> bool:
    """A catch-up pause clip may be played now: the row is under the limit."""
    return int(pauses_in_row) < pause_max(mode, env, bool(busy))


def next_rung(mode, busy, behind, *, used=(), pauses_in_row=0, size_left=99, env=None) -> str:
    """The next rung: "none" when the drawing is not behind; else the first of pause -> stitch -> size -> tiles still open. used = the rungs
    already spent on this piece; pauses_in_row = pieces in a row that needed a pause clip (reset when a piece draws on time); size_left = the
    steps the size ladder still holds below the current size (0 at the bottom). Tiles are always last."""
    if not behind:
        return NONE
    used = tuple(used)
    if PAUSE not in used and pause_allowed(mode, busy, pauses_in_row, env):
        return PAUSE
    if STITCH not in used:
        return STITCH
    if int(size_left) > 0:
        return SIZE
    return TILES


class PauseRow:
    """The count of pause clips in a row: note(paused) per piece that needed a rescue; on_time() when a piece draws on time (reset)."""

    def __init__(self):
        self.n = 0

    def note_pause(self) -> int:
        self.n += 1
        return self.n

    def on_time(self) -> None:
        self.n = 0


# ---- readers (files only) -------------------------------------------------------------------------------------------------------------------
def mode_now(env=None) -> str:
    """"smooth" | "fast": the operator's HOUSE_WORK_RETURN_RISE when set in this process (the row then shows that value), else the Look up row
    (lib/work_return_beat.lift_pref: the newest prefs file that holds "lift"). Anything unreadable = smooth (today's default)."""
    e = os.environ if env is None else env
    raw = str(e.get("HOUSE_WORK_RETURN_RISE") or "").strip().lower()
    if raw:
        return SMOOTH if raw in ("1", "true", "yes", "on") else FAST
    try:
        import work_return_beat  # noqa: PLC0415
        return _mode(work_return_beat.lift_pref())
    except Exception:  # noqa: BLE001
        return SMOOTH


def jobs_dir(env=None) -> str:
    e = os.environ if env is None else env
    home = str(e.get("CRISSA_HOME") or "").strip() or os.path.expanduser("~/.crissa")
    return os.path.join(os.path.expanduser(home), "jobs")


def jobs_busy(env=None, now=None, folder=None) -> bool:
    """A background job is running: a jobs/job-*.json whose state is "running", written within CRISSA_LADDER_JOB_FRESH_S (default 1800 s; a
    running job writes its file at every step, so an older one is a job a crash left behind)."""
    e = os.environ if env is None else env
    try:
        fresh = float(e.get("CRISSA_LADDER_JOB_FRESH_S", "1800"))
    except ValueError:
        fresh = 1800.0
    t = time.time() if now is None else float(now)
    for p in glob.glob(os.path.join(folder or jobs_dir(e), "job-*.json")):
        try:
            if t - os.path.getmtime(p) > fresh:
                continue
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and str(d.get("state") or "") == "running":
                return True
        except (OSError, ValueError):
            continue
    return False


def brain_other(n_running: int, env=None) -> bool:
    """Her brain serves another request: its load page counts at least CRISSA_LADDER_BRAIN_OTHER_N (default 2: her own reply may be one)."""
    e = os.environ if env is None else env
    try:
        k = int(e.get("CRISSA_LADDER_BRAIN_OTHER_N", "2"))
    except ValueError:
        k = 2
    return int(n_running or 0) >= max(1, k)
