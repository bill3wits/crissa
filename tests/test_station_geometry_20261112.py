"""THE STATION BY HER HEAD'S OWN GEOMETRY (house-rails-75 for house-rails-38 2026-11-12; the User: "even one frame is too many"): the pitch fold chose
a row by an angle; lib/station_geometry gives each frame the row whose tiles fit her head (F / D / B / N), and the conductor corrects the fold by it.
Found on forward-2 f186: a typed -9 fold pasted a desk tile cut on a head with jaw 0.350 of head size onto her 0.437 - the pinched 'chess' S."""
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import station_geometry as SG  # noqa: E402


def test_letters_and_resolution():
    mid, floor = 0.382, 0.298
    assert SG.letter(0.437, mid, floor) == "F" and SG.letter(0.34, mid, floor) == "D"
    assert SG.letter(0.385, mid, floor) == "B" and SG.letter(0.27, mid, floor) == "N"
    assert SG.resolve("F", "desk") == "forward" and SG.resolve("F", "forward") == "keep"
    assert SG.resolve("D", "forward") == "desk" and SG.resolve("D", "desk") == "keep"
    assert SG.resolve("B", "desk") == "keep" and SG.resolve(None, "desk") == "keep" and SG.resolve("N", "forward") == "filmed"


def test_switch(monkeypatch):
    monkeypatch.delenv("HOUSE_MOUTH_STATION_GEOMETRY", raising=False)
    assert SG.on()
    monkeypatch.setenv("HOUSE_MOUTH_STATION_GEOMETRY", "0")
    assert not SG.on()


def _clip(lib, k, ratio, n=40, lip=0.0):
    head = {"frames": [{"nose": [0, 0], "chin": [0, ratio * 300], "s": 300, "pose": [-6, 0, 0]} for _ in range(n)]}
    (lib / ("clip-%s.head.json" % k)).write_text(json.dumps(head))
    (lib / ("clip-%s.lips.json" % k)).write_text(json.dumps({"lip": [lip] * n}))


def test_build_measures_the_desk_station_on_desk_only_takes(tmp_path):
    lib = tmp_path
    inv = {"fwd": {"role": "oneshot"}, "dsk": {"role": "oneshot"}, "loop": {"role": "loop"}, "both": {"role": "oneshot"}}
    (lib / "inventory.json").write_text(json.dumps({"clips": inv}))
    _clip(lib, "fwd", 0.43); _clip(lib, "dsk", 0.34); _clip(lib, "both", 0.43)
    _clip(lib, "loop", 0.43, n=20)
    (lib / "visemes/phoneme-map").mkdir(parents=True)
    ent = [{"tile": "t/f.png", "clip": "fwd"}, {"tile": "t/d.png", "clip": "dsk"}, {"tile": "t/b.png", "clip": "both"}]
    (lib / "visemes/phoneme-map/map.json").write_text(json.dumps({"entries": ent}))
    # the loop's playlist: forward row from fwd + both; desk row from dsk + both (a forward-depth tile standing in a desk cell)
    (lib / "clip-loop.playlist.json").write_text(json.dumps({"index": {"forward/0/EE": "t/f.png", "forward/0/AH": "t/b.png",
                                                                        "desk/0/EE": "t/d.png", "desk/0/FV": "t/b.png"}}))
    d = SG.build(lib)
    assert round(d["forward_geo"], 2) == 0.43 and round(d["desk_geo"], 2) == 0.34          # 'both' is forward geometry, never desk
    assert set(d["clips"]["loop"]) == {"F"} and set(d["clips"]["dsk"]) == {"D"}
    p = SG.write(lib)
    assert SG.at(SG.load(lib), "loop", 5) == "F" and SG.at(SG.load(lib), "dsk", 99) == "D" and SG.at(SG.load(lib), "none", 0) is None


def test_the_conductor_corrects_the_fold_by_the_letter():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert "import station_geometry as STATION_GEO" in src
    assert "_act = STATION_GEO.resolve(_lt, fold_to if fold_key else _own)" in src
    assert "speech: filmed (station geometry: no row" in src
    assert "def station_geo(self)" in src
