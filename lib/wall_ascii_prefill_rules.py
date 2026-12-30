"""What the idle pre-fill builds, and about WHICH face point (build 29, part X, 2026-12-13). Kept OUT of wall_ascii_disk.py on
purpose: that file is part of the pictures' code print (code_print), so every edit of it starts a whole new store; these rules
only choose what the pre-fill draws and never change a picture, so they may change without one.

1. THE WORN LIBRARY'S CLIPS (worn_library_rows): the pack's inventories never list a clip of the library the Wall wears
   (HOUSE_POSE_DIR, e.g. libraries/crissa-desk-v2), so its first plays were drawn fresh. Kill
   HOUSE_WALL_ASCII_PREFILL_WORN_LIBRARY=0.
2. THE FACE POINT (glass_point): a picture's key holds the frame about a face point. The Tk glass draws each clip about its own
   head track's point (X-Face-Point); the QT GLASS draws every clip about the kiosk point (wall_qt_glass.picture_frame passes
   none: KIOSK_FACE (0.4995, 0.322)). A pre-fill that drew about the clip's point was keyed to a frame the Qt glass never asks
   for: every entry missed ("key: face point (0.4995, 0.322), built (0.5022, 0.4903)", 65 times after the first lay, no disk hit
   for any clip). The pre-fill now draws about the point its glass uses. Override HOUSE_WALL_ASCII_PREFILL_POINT=clip|kiosk.
3. THE FRAME SOURCE'S ENVIRONMENT (source_env): the pre-fill's own frame source (house-conductor.py --clip-frames) used to run
   in the WALL's environment, which lacks what the launcher gives the PLAYER for the library worn (HOUSE_FRAME_FROM_LIBRARY
   for a library of a non-native size). So his 1280x720 clips were decoded at 736x400 (jpeg 40 KB against the feed's 85-110 KB)
   and no key ever matched (proof 12-13: 0 of 258 names equal; with the switch 258 of 258, jpeg bytes equal). The source now gets
   lib/crissa_avatar.player_env(HOUSE_POSE_DIR), a variable already set winning. Kill HOUSE_WALL_ASCII_PREFILL_PLAYER_ENV=0.
4. THE CALM START (calm_start; build 31, 2026-12-24; share SCAN-20261224-heat-long-reading.md: the hottest moment of the machine is
   a START, and commit f1a3b939a gave the player's tile build this same start). The pre-fill ran two workers and a decoder of its
   own at idle priority, which gives way to nobody on an idle chip, on any core but the paint cores, from the Wall's first
   picture: beside the drawn head's warm-up. With the drawn head as the mouth, and Setup not covering the glass, the pre-fill now
   (a) starts its work only once the drawn head's own /health says ready, or after HOUSE_WALL_ASCII_PREFILL_CALM_WAIT_S (240 s)
   when it never does; (b) is held, with its workers and its decoder, to ONE physical core of the chip's lower-ranked half
   (lib/paint_cores.cool_one_core_cpus: read from the machine, nothing pinned where there is one cache group;
   HOUSE_WALL_ASCII_PREFILL_CALM_ONE_CORE=0 drops the pin); (c) runs ONE worker with every thread pool at one thread. WHEN and
   WHERE the pictures are drawn, never which pixels: the store's key does not move. Tiles as the mouth, and a build under
   Setup's cover (the build is the work in hand there), are as before. Kill HOUSE_WALL_ASCII_PREFILL_CALM_START=0.
Standard library only; never raises."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


def worn_library_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_WALL_ASCII_PREFILL_WORN_LIBRARY", "1")).strip().lower() not in ("0", "false", "off", "no")


def worn_library_rows(env=None) -> dict:
    """{clip key: inventory row} of the library this Wall wears (HOUSE_POSE_DIR/inventory.json); {} when off, unnamed or unreadable."""
    env = os.environ if env is None else env
    if not worn_library_on(env):
        return {}
    d = str(env.get("HOUSE_POSE_DIR") or "").strip()
    if not d:
        return {}
    try:
        got = json.loads((Path(d) / "inventory.json").read_text(encoding="utf-8")).get("clips") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    return {k: v for k, v in got.items() if isinstance(v, dict)}


def glass_point(env=None) -> str:
    """'kiosk' = draw every clip about the kiosk point (the Qt glass); 'clip' = about the clip's own head-track point (the Tk glass)."""
    env = os.environ if env is None else env
    raw = str(env.get("HOUSE_WALL_ASCII_PREFILL_POINT", "")).strip().lower()
    if raw in ("clip", "kiosk"):
        return raw
    try:
        import wall_backend
        return "kiosk" if wall_backend.qt_glass_wanted(env) else "clip"
    except Exception:  # noqa: BLE001
        return "clip"


def source_env(env=None) -> dict:
    """The environment for the pre-fill's own frame source: `env` plus what the launcher gives the player for HOUSE_POSE_DIR."""
    env = dict(os.environ if env is None else env)
    if str(env.get("HOUSE_WALL_ASCII_PREFILL_PLAYER_ENV", "1")).strip().lower() in ("0", "false", "off", "no"):
        return env
    d = str(env.get("HOUSE_POSE_DIR") or "").strip()
    if not d:
        return env
    try:
        import crissa_avatar
        for k, v in (crissa_avatar.player_env(d, env) or {}).items():
            env.setdefault(k, str(v))
    except Exception:  # noqa: BLE001
        pass
    return env


# ---- 4. the calm start ---------------------------------------------------------------------------------------------------------

CALM_THREAD_ENV = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS",
                   "OPENCV_FOR_THREADS_NUM")
_OFF = ("0", "false", "off", "no")


def calm_start_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_WALL_ASCII_PREFILL_CALM_START", "1")).strip().lower() not in _OFF   # with the drawn head the Wall's picture pre-fill starts after it reports ready, on one cool core, one worker, one-thread pools; 0 = from the Wall's first picture, two workers on any core


def calm_wait_s(env=None) -> float:
    env = os.environ if env is None else env
    try:
        return max(0.0, float(env.get("HOUSE_WALL_ASCII_PREFILL_CALM_WAIT_S", "240") or 0))   # the longest the Wall's picture pre-fill waits for the drawn head to report ready, seconds; 0 = no wait
    except (TypeError, ValueError):
        return 240.0


def calm_one_core_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_WALL_ASCII_PREFILL_CALM_ONE_CORE", "1")).strip().lower() not in _OFF   # the Wall's picture pre-fill is held to one core of the lower-ranked half of the chip; 0 = no pin


def drawn_head_is_mouth(env=None, home=None) -> bool:
    """The mouth this install wears is the drawn head: the player's own switch when the environment names it (HOUSE_W2L), else Setup's
    saved pick (<state home>/mouth-tier.json, the record the launcher starts the drawn head from)."""
    env = os.environ if env is None else env
    named = str(env.get("HOUSE_W2L") or "").strip().lower()
    if named:
        return named == "flashhead"
    try:
        import crissa_mouth_tiers
        if not crissa_mouth_tiers.wired(env):
            return False
        rec = crissa_mouth_tiers.read(Path(home) if home else None)
        return bool(rec) and rec.get("conductor") == "flashhead"
    except Exception:  # noqa: BLE001
        return False


def _under_cover(home=None) -> bool:
    try:
        import crissa_build
        return bool(crissa_build.under_cover(home))
    except Exception:  # noqa: BLE001
        return False


def calm_applies(env=None, home=None, cover=None) -> bool:
    """The calm start is for this run: the switch is on, the drawn head is the mouth, and Setup does not cover the glass."""
    covered = _under_cover(home) if cover is None else bool(cover)
    return bool(calm_start_on(env) and not covered and drawn_head_is_mouth(env, home))


def drawn_head_url(env=None) -> str:
    """The drawn head's address as the player's slot finds it: HOUSE_FLASHHEAD_URL, else the one port table."""
    env = os.environ if env is None else env
    u = str(env.get("HOUSE_FLASHHEAD_URL") or "").strip()
    if not u:
        try:
            import crissa_ports
            u = crissa_ports.url("flashhead", env)
        except Exception:  # noqa: BLE001
            u = ""
    return u.rstrip("/")


def drawn_head_ready(env=None, timeout: float = 1.0) -> bool:
    """The drawn head's own word (one loopback GET of /health, "ready"). Raises when nothing answers."""
    import urllib.request
    u = drawn_head_url(env)
    if not u:
        raise OSError("no drawn head address")
    with urllib.request.urlopen(u + "/health", timeout=timeout) as r:
        return bool((json.loads(r.read() or b"{}") or {}).get("ready"))


def calm_wait(ready, limit_s: float, every_s: float = 2.0, clock=time.monotonic, sleep=time.sleep, stop=None) -> tuple:
    """Wait until ready() is true: ("ready", waited s); at most limit_s: ("time limit", waited s); stop() true: ("stopped", waited s).
    ready() raising = not ready (a service that is not up yet)."""
    t0 = clock()
    while True:
        if stop is not None and stop():
            return "stopped", clock() - t0
        try:
            if ready():
                return "ready", clock() - t0
        except Exception:  # noqa: BLE001
            pass
        if clock() - t0 >= float(limit_s):
            return "time limit", clock() - t0
        sleep(max(0.2, float(every_s)))


def calm_cpus(env=None):
    """The one cool core (all its threads) the pre-fill is held to, or None: switched off, or a machine with no lower-ranked half."""
    if not calm_one_core_on(env):
        return None
    try:
        import paint_cores
        return paint_cores.cool_one_core_cpus(env) or None
    except Exception:  # noqa: BLE001 - a pin that cannot be worked out is no pin
        return None


def calm_pin(calm, pin=None) -> bool:
    """Hold THIS process to the calm start's core (its workers and its decoder are started after it and stay there with it). Called
    again just before the work starts: the Wall pins a new pre-fill to the rest of the machine from outside, and that may land after
    the first pin. Nothing to do when the run is not calm or has no core named. True when the pin was set."""
    cpus = (calm or {}).get("cpus") if isinstance(calm, dict) else None
    if not cpus:
        return False
    try:
        (os.sched_setaffinity if pin is None else pin)(0, set(cpus))
        return True
    except (AttributeError, OSError, ValueError):
        return False


def calm_start(spec, log=print, stop=None, *, env=None, ready=None, pin=None, cpus=None, cover=None,
               clock=time.monotonic, sleep=time.sleep) -> dict:
    """In the pre-fill's own process, before it looks at a clip, imports a numeric library or starts a worker. {} = not a calm run
    (today's start, nothing touched). Else the drawn head was waited for, every thread pool is capped at one thread in this
    process's environment (its workers and its decoder take it from there), the process is on one cool core, and the answer is
    {"cpus": [...], "workers": 1, "how": "ready" | "time limit" | "no wait", "waited_s": s}. Setup covering the glass, or the
    Wall's film helper gone (stop), ends the wait with {}: nothing is pinned or capped for a run that is not calm."""
    try:
        e = os.environ if env is None else env
        home = (spec or {}).get("home") or None
        covered = (lambda: _under_cover(home)) if cover is None else cover
        if not calm_applies(e, home, cover=covered()):
            return {}
        limit, how, waited = calm_wait_s(e), "no wait", 0.0
        if limit > 0:
            log("house-wall-ascii: ascii disk: prefill: calm start: waits for the drawn head to report ready (at most %.0f s; "
                "HOUSE_WALL_ASCII_PREFILL_CALM_START)" % limit)
            gone = [""]

            def _stop() -> bool:
                gone[0] = ("the Wall's film helper is gone" if (stop is not None and stop())
                           else "Setup covers the glass" if covered() else "")
                return bool(gone[0])
            how, waited = calm_wait((lambda: drawn_head_ready(e)) if ready is None else ready, limit, clock=clock, sleep=sleep,
                                    stop=_stop)
            if how == "stopped":
                log("house-wall-ascii: ascii disk: prefill: calm start: dropped after %.0f s (%s)" % (waited, gone[0]))
                return {}
        for name in CALM_THREAD_ENV:
            e[name] = "1"
        got = calm_cpus(e) if cpus is None else cpus
        calm = {"cpus": sorted(got) if got else [], "workers": 1, "how": how, "waited_s": round(float(waited), 1)}
        pinned = calm_pin(calm, pin=pin)
        log("house-wall-ascii: ascii disk: prefill: calm start: after the drawn head: %s, waited %.0f s; one worker, one-thread "
            "pools, %s" % (how, waited, ("cpus %s" % calm["cpus"]) if pinned else "no core pinned"))
        return calm
    except Exception:  # noqa: BLE001 - a calm start that breaks is today's start, never a lost build
        return {}
