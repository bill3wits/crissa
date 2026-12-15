"""Probe for tests/test_bow_guard_fade_20261212.py (build 29 part A2): runs the REAL Playhead._composite of scripts/house-conductor.py
(argv[1] = a tree root) on a symlink view of a library (env A2_LIB) in a scratch dir (env A2_SCRATCH), with a stand-in voice and a stand-in
drawn head that only records that it was asked. Nothing is written outside A2_SCRATCH. Prints one line: A2PROBE <json>."""
import importlib.util, json, os, sys, time, types

root, lib_dir, sc = sys.argv[1], os.environ["A2_LIB"], os.environ["A2_SCRATCH"]
view = os.path.join(sc, "lib")
os.makedirs(view, exist_ok=True)
for n in os.listdir(lib_dir):
    if not os.path.exists(os.path.join(view, n)):
        os.symlink(os.path.join(lib_dir, n), os.path.join(view, n))
os.makedirs(os.path.join(sc, "home"), exist_ok=True)
os.environ.update({"HOME": os.path.join(sc, "home"), "HOUSE_POSE_DIR": view, "HOUSE_W2L": "flashhead", "HOUSE_MOUTH_BOW": "1",
                   "HOUSE_MOUTH_IDLE_REST": "0", "XDG_DATA_HOME": os.path.join(sc, "home", "share"),
                   "XDG_CONFIG_HOME": os.path.join(sc, "home", "config"), "CRISSA_EAR_AEC": "off"})
sys.path[:0] = [os.path.join(root, "lib"), os.path.join(root, "scripts")]
spec = importlib.util.spec_from_file_location("hc_a2_probe", os.path.join(root, "scripts", "house-conductor.py"))
m = importlib.util.module_from_spec(spec)
sys.argv = ["house-conductor.py"]
spec.loader.exec_module(m)
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from camera_switch import fade_frame  # noqa: E402

lib = m.Library(m.merge_face_bank_clips(m.inv_load()["clips"]))


class Slot:
    is_flashhead = True

    def __init__(s):
        s.asked, s.ms, s.misses, s.gens, s.holds = 0, 1.0, 0, 0, 0

    def feed(s, rows, sr):
        pass

    def note_skip(s, r):
        pass

    def paint(s, frame, box, now, fail=None):
        s.asked += 1
        out = frame.copy()
        x, y, w, h = [int(v) for v in box]
        cv2.rectangle(out, (x, y), (x + w, y + h), (0, 0, 255), -1)
        return out, ""


slot = Slot()
m._W2L_LIVE = slot
m._w2l_live = lambda: slot
m.mouth_paints_on = lambda role: True


class Graph:
    def role(s, k):
        return "work_down" if k == "v2-work-down" else "listen"

    def hub_after(s, k):
        return None

    def resolve(s, k):
        return k

    def start(s, k):
        return "down"

    def casual(s, k):
        return False


class Mouth:
    frames = []
    speaking, force, force_class, pcm_rows, sr, last_air = True, None, None, [], 24000, 0

    def painting(s, now=None):
        return True

    def viseme(s):
        return "AH"

    def level(s):
        return 0.5

    def tick(s, dt):
        return 0.5


class Strip:
    last_class = last_idx = None

    def bank(s, p):
        return None


seq = types.SimpleNamespace(graph=Graph(), private=False, conversation=False, rest_while_speaking=lambda k: None)
ph = m.Playhead(lib, seq, Strip(), Mouth())
called = []
for nm in ("_paste_head_kept", "_paste_playlist"):
    def _wrap(*a, _o=getattr(ph, nm), _n=nm, **k):
        called.append(_n)
        return _o(*a, **k)
    setattr(ph, nm, _wrap)


def case(key, i, base, rise=False):
    ph.key, ph.i, ph.painted, ph.skip = key, i, 0, ""
    ph._rise_run = {"key": key, "until": time.time() + 5} if rise else None
    del called[:]
    slot.asked = 0
    out = ph._composite(base.copy(), 0.02)
    return {"painted": ph.painted, "skip": ph.skip, "slot": slot.asked, "tiles": list(called),
            "changed": int((out != base).any(axis=2).sum()), "film_kept": bool(getattr(ph, "_bow_hit", False))}


arr = lib.frames("v2-work-down")
dest = lib.frames("v2-listen-screen")[0]
res = {"plain": {}, "fade": {}, "rise": {}}
for i in (96, 117, 124, 148, 210, 250):
    res["plain"][str(i)] = case("v2-work-down", i, arr[i])
for t in (0.0, 0.15, 0.3, 0.45):
    res["fade"][str(t)] = case("v2-work-down", 124, fade_frame(arr[124].copy(), dest.copy(), t, 0.5))
if m.work_return_beat.rise_on():
    for i in (47, 56, 124, 250):
        res["rise"][str(i)] = case("v2-work-down", i, arr[i], rise=True)
res["why"] = dict(m.W2L_WHY)
print("A2PROBE " + json.dumps(res))
