#!/usr/bin/env python3
"""The nightly dream (build 30 phase 1). The kit's timer calls:  crissa-dream.py --night [--date YYYY-MM-DD] [--dry]
Default date = yesterday when run before noon, else today. Waits for a quiet room (up to --wait-min, default 180), then one brain
chat. CRISSA_DREAM=report (default) writes only <home>/memory/dream/<date>/. See modules/ear/crissa_bridge/dream.py.
Exit 0 done / quiet day / off, 75 the room never went quiet, 1 the brain's answer failed."""
import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules" / "ear"), str(ROOT / "lib")]


def main(argv=None, sleep=time.sleep) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--night", action="store_true", required=True)
    ap.add_argument("--date")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--home")
    ap.add_argument("--wait-min", type=float, default=180)
    a = ap.parse_args(argv)
    from crissa_bridge import dream
    if a.home:
        home = Path(a.home).expanduser()
    else:
        from crissa_bridge.home import HOME
        home = Path(HOME)
    now = dt.datetime.now()
    day = a.date or ((now.date() - dt.timedelta(days=1)) if now.hour < 12 else now.date()).isoformat()
    if not a.dry:
        end = time.time() + a.wait_min * 60
        while True:
            ok, why = dream.quiet(home)
            if ok:
                break
            if time.time() >= end:
                print("dream: not quiet (%s); not run" % why)
                return 75
            sleep(300)
    r = dream.run_night(home, day, dry=a.dry)
    if not a.dry:
        r["housekeeping"] = dream.housekeeping(home)
    print(json.dumps({k: v for k, v in r.items() if k != "answer"}, ensure_ascii=False, default=str))
    if a.dry and r.get("answer"):
        print(json.dumps(r["answer"], indent=1, ensure_ascii=False))
    return 0 if r.get("ok") or r.get("mode") == "off" else 1


if __name__ == "__main__":
    sys.exit(main())
