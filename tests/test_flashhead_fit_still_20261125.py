"""The still fitted to the film it sits on (dd 11-25; scripts/flashhead-fit-still.py, called by scripts/flashhead-box.py).
G2 drawn-5: the teeth recipe's still had her face 3.8 % larger than the listening film (and 4 px higher), so every drawn line
started 4 % large under her film's bun. No MediaPipe here: the fit's own maths and the box tool's call (a stand-in run)."""
from __future__ import annotations

import importlib.util
import json
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


F = _load("fit_still", "scripts/flashhead-fit-still.py")
B = _load("fh_box_fit", "scripts/flashhead-box.py")


def test_the_fit_scales_about_the_nose_and_puts_it_on_the_films():
    m, s, (dx, dy) = F.fit_matrix({"fc": 235.7, "nose": [649.3, 338.6]}, {"fc": 227.8, "nose": [649.3, 342.8]})
    assert s == pytest.approx(0.9665, abs=1e-4) and dy == pytest.approx(4.2)
    nose = m @ np.array([649.3, 338.6, 1.0])
    assert nose == pytest.approx([649.3, 342.8])                      # her nose lands on the film's
    top = m @ np.array([649.3, 338.6 - 100.0, 1.0])
    assert nose[1] - top[1] == pytest.approx(100.0 * s)                 # her face scaled by the film's / the still's


def test_a_face_that_cannot_be_read_is_refused():
    with pytest.raises(F.Refused):
        F.fit_matrix(None, {"fc": 227.8, "nose": [0, 0]})
    with pytest.raises(F.Refused):
        F.fit_matrix({"fc": 0, "nose": [0, 0]}, {"fc": 227.8, "nose": [0, 0]})


def test_the_box_tool_fits_every_still_it_places_and_refuses_one_it_cannot(tmp_path):
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [0, 0, 10, 10]}))
    calls = []
    ok = lambda cmd, **kw: calls.append(cmd) or types.SimpleNamespace(returncode=0, stdout="still x: scaled x0.9665", stderr="")
    assert B.fit_still(tmp_path, run=ok, env={}) == "still x: scaled x0.9665"
    assert calls[0][-2].endswith("flashhead-fit-still.py") and calls[0][-1] == str(tmp_path)
    bad = lambda cmd, **kw: types.SimpleNamespace(returncode=2, stdout="", stderr="REFUSED: her face cannot be read")
    with pytest.raises(B.Refused, match="could not be fitted"):
        B.fit_still(tmp_path, run=bad, env={})
    assert not (tmp_path / "flashhead.json").exists() and (tmp_path / "flashhead.json.unfitted").exists()


def test_the_switch_off_places_the_still_as_given(tmp_path):
    never = lambda cmd, **kw: (_ for _ in ()).throw(AssertionError("must not run"))
    assert B.fit_still(tmp_path, run=never, env={"HOUSE_FLASHHEAD_FIT_STILL": "0"}) is None
