"""THE FOLDS HE AGREED TO, FINISHED (lib/mouth_viseme CLASSES_V4, dark). The User 2026-11-15: "Maybe now is the right time to simplify all we
can"; S/Z and TDN "by nature they bin"; "sEE sEW, tEE tOO, mE, mOO - ALL SAME". Run in a child process: the module reads its switches once."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = """
import json, sys
sys.path.insert(0, %r)
import mouth_viseme as MV
line = "Yes, six zebras see you. Peace and snow, you say."
print(json.dumps({"retired": MV.RETIRED, "heirs": [MV.heir_of(c) for c in ("S/Z", "Y", "ER", "TDN", "EE")], "n_classes": len(MV.CLASSES),
                  "ids": [MV.class_index(c) for c in ("S/Z", "Y", "TDN", "H")], "table": list(MV.CLASSES),
                  "emitted": sorted({MV.heir_of(c) for w in MV.word_viseme_lists(line) for c in w}),
                  "raw": sorted({c for w in MV.word_viseme_lists(line) for c in w}),
                  "chain": list(MV.paint_chain("S/Z")), "inherit": list(MV.INHERIT)}))
""" % str(ROOT / "lib")


def _run(v4):
    env = dict(os.environ, HOUSE_MOUTH_CLASSES_V3="1", HOUSE_MOUTH_CLASSES_V4=v4)
    out = subprocess.run([sys.executable, "-c", CODE], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-600:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_off_is_the_v3_tree():
    d = _run("0")
    assert d["retired"] == {"ER": "R"} and d["heirs"] == ["S/Z", "Y", "R", "TDN", "EE"]
    assert "S/Z" in d["emitted"]                         # today: an s is its own class on the sheet


def test_on_folds_s_z_into_tdn_and_y_into_h_and_keeps_the_wire():
    off, on = _run("0"), _run("1")
    assert on["retired"] == {"ER": "R", "S/Z": "TDN", "Y": "H"} and on["heirs"] == ["TDN", "H", "R", "TDN", "EE"]
    assert on["table"] == off["table"] and on["n_classes"] == off["n_classes"]    # the wire's table is untouched: no id moves, none is removed
    assert off["ids"][0] != off["ids"][2] and on["ids"][0] == on["ids"][2] == off["ids"][2]      # an s is now stamped as TDN's own id
    assert on["ids"][1] == on["ids"][3] == off["ids"][3]                            # a y as H's
    assert "MBP" in on["emitted"] and on["inherit"] == off["inherit"]              # m / b / p are not part of it (his word: "dont bin with MBP")
    assert "S/Z" not in on["emitted"] and "Y" not in on["emitted"] and "TDN" in on["emitted"]
    assert on["chain"][0] == "TDN" and "S/Z" not in on["chain"]                    # an s paints the TDN tile, never an S/Z tile of its own
