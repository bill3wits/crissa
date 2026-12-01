"""THE DRAW'S VIEW AND SIZE (the foreman house-rails-dd's rulings A1 / L-S, 2026-11-24, after the measure that the service's 44 cm head view drew her
mouth at 65-97 px and the paste enlarged it): HOUSE_MOUTH_MASK_LIVE_VIEW (head | lower) and HOUSE_MOUTH_MASK_LIVE_MOUTH_X (k: the drawn mouth k x
her mouth on this frame). Both dark: unset = the fixed head-view 720 px draw, keys unchanged."""
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _fns(names, g):
    for n in names:
        i = SRC.index("def %s(" % n)
        j = SRC.index("\n\n\n", i)
        exec(SRC[i:j], g)
    return g


def test_both_are_the_librarys_lines_default_off():
    assert re.search(r'^_MASK_LIVE_VIEW = "lower" if _front3d_lib_line\("HOUSE_MOUTH_MASK_LIVE_VIEW", "head"\)', SRC, re.M)
    assert re.search(r'_MASK_LIVE_MOUTH_X = float\(_front3d_lib_line\("HOUSE_MOUTH_MASK_LIVE_MOUTH_X", "0"\)', SRC)


def test_off_keeps_the_fixed_size_and_the_key():
    g = _fns(["_mask_live_draw_px", "_mask_live_learn_ratio", "_mask_live_view_key"],
             {"np": np, "_MASK_LIVE_MOUTH_X": 0.0, "_MASK_LIVE_PX": 720, "_ML_MOUTH_RATIO": {}, "_MASK_LIVE_VIEW": "head"})
    D = np.zeros((478, 2)); D[61], D[291] = (300, 800), (410, 800)
    assert g["_mask_live_draw_px"](D, "head") == 720
    assert g["_mask_live_view_key"]() == ()


def test_on_the_draw_follows_her_mouth_once_the_ratio_is_learned():
    g = _fns(["_mask_live_draw_px", "_mask_live_learn_ratio", "_mask_live_view_key"],
             {"np": np, "_MASK_LIVE_MOUTH_X": 1.5, "_MASK_LIVE_PX": 720, "_ML_MOUTH_RATIO": {}, "_MASK_LIVE_VIEW": "lower"})
    D = np.zeros((478, 2)); D[61], D[291] = (300, 800), (410, 800)          # her mouth 110 px
    assert g["_mask_live_draw_px"](D, "lower") == 720                         # nothing learned yet: the fixed size
    S = np.zeros((478, 3)); S[61, :2], S[291, :2] = (200, 400), (488, 400)   # the service drew a 288 px mouth in a 720 px picture: 0.4 per px
    g["_mask_live_learn_ratio"](S, 720, "lower")
    px = g["_mask_live_draw_px"](D, "lower")
    assert px % 16 == 0 and abs(px - 1.5 * 110 / 0.4) <= 8                   # 412.5 -> 416
    assert g["_mask_live_view_key"]() == (("view", "lower"), ("mouth-x", 1.5))


def test_the_draw_sends_the_view_and_keeps_the_lowerface_crop_as_it_was(monkeypatch):
    import mask_live as ML
    sent = []

    def fake(url, q, timeout):
        sent.append(dict(q))
        raise OSError("stop here")
    monkeypatch.setattr(ML, "fetch_raw", fake)
    ML.reset()
    ML.draw("http://127.0.0.1:9", {"Ah": 1.0}, 0, 0, 0, 512, 512, mode="whole")
    ML.reset()
    ML.draw("http://127.0.0.1:9", {"Ah": 1.0}, 0, 0, 0, 512, 512, mode="whole", view="lower")
    ML.reset()
    ML.draw("http://127.0.0.1:9", {"Ah": 1.0}, 0, 0, 0, 512, 512, mode="whole", lowerface=True, view="lower")
    assert [q["frame"] for q in sent] == ["head", "lower", "lowerface"]
