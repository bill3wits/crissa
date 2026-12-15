"""Build 29 part H, half 2: a done stamp never reads the guest face's or the clip's dials (2026-12-12).

FOUND on the owner's Wall (player.log, the 12-12 start): with the stamp on, 5 of 7 clips were skipped; lila-reg-listen (a guest face, Lila's own
mouth-dials.json: pin nose-pixel) and v2-listen-door (walked right after her, while her dials were still on the globals) were walked at every
start, 42,245 jobs. The stamp is read before the walk enters a clip and written after it, and the walk puts a face's / clip's dials on the globals
between the two, so the print inside the stamp was never the same. Those dials are in the clip's epoch by content; the stamp reads the home print."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROBE = r"""
import importlib.util, json, os, sys
root = sys.argv[1]
sys.path[:0] = [os.path.join(root, "lib"), os.path.join(root, "scripts")]
spec = importlib.util.spec_from_file_location("hc_stamp_probe", os.path.join(root, "scripts", "house-conductor.py"))
m = importlib.util.module_from_spec(spec)
sys.argv = ["house-conductor.py"]
spec.loader.exec_module(m)
class Lib:
    def playlist(self, key):
        return {}
out = {}
out["home"] = m.prebake_stamp("lila-reg-listen", Lib(), "epoch-1", 100)        # read at the start, home dials
m.FACE_DIALS["on"] = "lila"; m.FACE_DIALS["prev"] = {}                         # the walk enters the guest face: her dials go on the globals
_home_pin = m.MOUTH_PIN
m.MOUTH_PIN = "other-pin"
out["guest"] = m.prebake_stamp("lila-reg-listen", Lib(), "epoch-1", 100)       # written after the walk
m.FACE_DIALS["on"] = None; m.FACE_DIALS["prev"] = None; m.MOUTH_PIN = _home_pin   # home dials back
out["home_again"] = m.prebake_stamp("lila-reg-listen", Lib(), "epoch-1", 100)  # the next start
m.MOUTH_SCALE = 1.07                                                            # a HOME dial changes: the stamp must go stale
out["home_dial_moved"] = m.prebake_stamp("lila-reg-listen", Lib(), "epoch-1", 100)
out["epoch_moved"] = m.prebake_stamp("lila-reg-listen", Lib(), "epoch-2", 100)
print("STAMPPROBE " + json.dumps(out))
"""


def _run() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("HOUSE_") and k != "PYTHONPATH"}
    out = subprocess.run([sys.executable, "-c", PROBE, str(ROOT)], capture_output=True, text=True, env=env, timeout=300)
    line = [x for x in out.stdout.splitlines() if x.startswith("STAMPPROBE ")]
    assert line, out.stderr[-2000:]
    return json.loads(line[-1][len("STAMPPROBE "):])


def test_a_guest_faces_dials_do_not_change_the_stamp():
    r = _run()
    assert r["home"] == r["guest"] == r["home_again"], "the stamp read while a face's dials were on differs from the one at the start: the clip re-walks every start"


def test_a_home_dial_or_an_epoch_change_still_voids_the_stamp():
    r = _run()
    assert r["home_dial_moved"] != r["home"]
    assert r["epoch_moved"] != r["home"]
