#!/usr/bin/env python3
"""Her face: the drawn head at 384 / 448 / 512, or TILES (the drawn head switched off: the card is free and she speaks
with her painted mouth; her voice is not touched). The kit's own form of the house's TOOLS/face-size.sh (round 3 of the
new menu, 2026-12-04), run DETACHED by lib/crissa_menu_v2.face_start for the menu's Face bar (build 26).

THE KIT'S ROUTE: <state home>/mouth-tier.json is the saved pick the LAUNCHER obeys at every start (conductor flashhead =
it starts the drawn-head lane; off = no lane, the player paints tiles). So:
    tiles        the record's tier / conductor kept as tier_before / conductor_before, set to tiles / off; the
                 launcher restarted; done when the player answers and the drawn-head unit is down
    a size       on the drawn head: service.json "size" written, the drawn-head unit restarted, done at its "ready";
                 from tiles: the record put back from *_before, the size written, the launcher restarted
Every file is copied to a dated backup first; a stack that does not come up within 6 minutes gets the backups back and
one more restart. It re-checks that she is quiet before it writes anything. Its job record
<home>/flashhead/face-size-job.json says when it is done and how it went (the menu reads it).

usage: crissa-face-size.py --home DIR [--dry-run] tiles|384|448|512
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

WAIT_S = 360.0


def _load(p: Path) -> dict:
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def _dump(p: Path, j: dict) -> None:
    tmp = p.with_name("." + p.name + ".tmp")
    tmp.write_text(json.dumps(j, indent=1) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, p.stat().st_mode & 0o777)
    except OSError:
        pass
    tmp.replace(p)


def _backup(p: Path, why: str) -> Path:
    b = p.with_name(p.name + ".bak-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), why))
    shutil.copy2(p, b)
    return b


def _units():
    import crissa_service
    return crissa_service.UNIT, crissa_service.desk_unit_name("flashhead")


def _player() -> str:
    try:
        import crissa_ports
        return crissa_ports.url("player")
    except Exception:  # noqa: BLE001
        return "http://127.0.0.1:8100"


def _state() -> dict | None:
    try:
        with urllib.request.urlopen(_player() + "/v1/state", timeout=3.0) as r:
            return json.loads(r.read().decode() or "{}")
    except Exception:  # noqa: BLE001
        return None


def _sc(*args) -> int:
    return subprocess.run(["systemctl", "--user", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          timeout=60).returncode


def _active(unit: str) -> bool:
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit], timeout=20).returncode == 0


def _ready_since(log: Path, t0: float) -> bool:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
    except OSError:
        return False
    for ln in lines:
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        if e.get("event") == "ready" and float(e.get("t", 0)) >= t0:
            return True
    return False


def _wait(home: Path, want: str, t0: float) -> bool:
    _launcher, face = _units()
    end = time.time() + WAIT_S
    while time.time() < end:
        time.sleep(3)
        if _state() is None:
            continue
        if want == "tiles":
            if not _active(face):
                return True
        elif _ready_since(home / "logs" / "flashhead.log", t0):
            return True
    return False


def _job(home: Path, **kw) -> None:
    p = home / "flashhead" / "face-size-job.json"
    j = _load(p)
    j.update(kw)
    try:
        _dump(p, j)
    except OSError:
        pass


def run(home: Path, want: str, dry: bool = False) -> int:
    rec_p, svc_p = home / "mouth-tier.json", home / "flashhead" / "service.json"
    rec, svc = _load(rec_p), _load(svc_p)
    tiles_now = rec.get("conductor") == "off"
    launcher, face = _units()
    if want == "tiles":
        if tiles_now:
            print("already on tiles")
            return 0
        if not rec_p.is_file():
            print("REFUSED: no saved pick at %s" % rec_p)
            return 2
        plan = ("tiles", launcher)
    else:
        n = int(want)
        if not svc_p.is_file():
            print("REFUSED: no drawn-head service file at %s" % svc_p)
            return 2
        if not tiles_now and int(svc.get("size") or 0) == n:
            print("already at %d" % n)
            return 0
        plan = ("drawn", launcher if tiles_now else face)
    if dry:
        print("DRY RUN: would switch her face to %s by restarting %s" % (want, plan[1]))
        return 0
    st = _state()
    if st is None or st.get("on_air", True):
        print("REFUSED: she is speaking or her player did not answer")
        _job(home, done=True, ok=False, why="she was speaking")
        return 3
    backs = []
    t0 = time.time()
    try:
        if want == "tiles":
            backs.append((rec_p, _backup(rec_p, "before-tiles")))
            rec.setdefault("tier_before", rec.get("tier") or "flashhead-full")
            rec.setdefault("conductor_before", rec.get("conductor") or "flashhead")
            rec.update(tier="tiles", conductor="off", named_by="owner (the menu's Face bar)",
                       why="the drawn head is switched off from the menu: her stored tiles paint and the card is free")
            _dump(rec_p, rec)
        else:
            backs.append((svc_p, _backup(svc_p, "size%s-before-%s" % (svc.get("size"), want))))
            if tiles_now:
                backs.append((rec_p, _backup(rec_p, "before-drawn-%s" % want)))
                rec.update(tier=rec.pop("tier_before", None) or "flashhead-full",
                           conductor=rec.pop("conductor_before", None) or "flashhead",
                           named_by="owner (the menu's Face bar)", why="the drawn head is switched back on from the menu")
                _dump(rec_p, rec)
            svc["size"] = int(want)
            _dump(svc_p, svc)
    except OSError as e:
        for p, b in backs:
            shutil.copy2(b, p)
        print("could not write (%s); put back" % e)
        _job(home, done=True, ok=False, why="could not write")
        return 6
    _sc("restart", plan[1])
    if _wait(home, "tiles" if want == "tiles" else "drawn", t0):
        took = int(time.time() - t0)
        _job(home, done=True, ok=True, seconds=took)
        print("done: face %s in %d s" % (want, took))
        return 0
    print("NOT READY after %d s: putting the kept files back" % int(WAIT_S))
    for p, b in backs:
        shutil.copy2(b, p)
    _sc("restart", plan[1])
    _job(home, done=True, ok=False, why="not ready in time; put back")
    return 7


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--home", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("want", choices=["tiles", "384", "448", "512"])
    a = ap.parse_args(argv)
    return run(Path(a.home), a.want, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
