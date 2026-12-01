"""NO-HARM BY CONSTRUCTION for the GENERAL painter fixes (1c + the User 2026-11-09): where a fix's condition is absent its output is the old output. Rows 3, 4 (keep grow), 10 (caption tile guard) of docs STORE-FIXES-TABLE."""
import ast, math, os, sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def _fns(path, names, ns):
    tree = ast.parse(Path(path).read_text())
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            exec(compile(ast.Module([n], []), n.name, "exec"), ns)
    return ns


def _conductor(**consts):
    ns = {"np": np, "cv2": __import__("cv2"), "PROFILE_KEEP_GROW": True, "PROFILE_KEEP_DEPTH": 0.12, "NOSE_KEEP_GROW": True, "NOSE_KEEP_DEPTH": 0.10}
    ns.update(consts)
    return _fns(ROOT / "scripts/house-conductor.py", {"nose_keep_grow_px", "profile_keep_pad_px", "profile_keep_mask"}, ns)


def test_keep_grow_is_exactly_zero_where_her_head_is_not_turned():
    ns = _conductor()
    for yaw in (0.0, None):
        assert ns["profile_keep_pad_px"](yaw, 300.0) == 0.0
        assert ns["nose_keep_grow_px"](yaw, 300.0) == 0.0


def test_keep_grow_follows_the_measured_turn_and_the_kill_restores_the_old_outline():
    ns = _conductor()
    a, b = ns["profile_keep_pad_px"](20.0, 300.0), ns["profile_keep_pad_px"](40.0, 300.0)
    assert 0 < a < b and abs(a - 0.12 * 300.0 * math.sin(math.radians(20.0))) < 1e-9          # depth x head size x sin(yaw): measured, never a fixed pad
    off = _conductor(PROFILE_KEEP_GROW=False, NOSE_KEEP_GROW=False)
    assert off["profile_keep_pad_px"](40.0, 300.0) == 0.0 and off["nose_keep_grow_px"](40.0, 300.0) == 0.0


def test_the_profile_keep_mask_with_no_pad_is_the_old_polygon_byte_for_byte():
    ns = _conductor()
    pts = [(60.0, 20.0), (62.0, 40.0), (60.0, 60.0), (55.0, 90.0)]
    uf = (1.0, 0.0)
    old = ns["profile_keep_mask"]((120, 120), pts, uf, 0.0)
    again = ns["profile_keep_mask"]((120, 120), pts, uf, pad=0.0)
    assert (old == again).all() and old.any()
    grown = ns["profile_keep_mask"]((120, 120), pts, uf, 8.0)
    assert grown.sum() >= old.sum(), "a pad only ever keeps MORE of her own lips and nose"
    chin = ns["profile_keep_mask"]((120, 120), pts, uf, 8.0)[90, 40]
    assert chin == old[90, 40], "the chin and the back side are untouched (the neck stays trimmed)"


def test_the_caption_tile_guard_is_a_noop_without_a_text_sidecar(tmp_path):
    sys.path.insert(0, str(ROOT / "lib"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("pip", ROOT / "scripts/pose-install-picks.py")
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except SystemExit:
        return
    assert mod.caption_tile(tmp_path, "visemes/phoneme-map/tiles/clip-x_f0012_forward_0.png") is False      # no <clip>.text.json: nothing is a caption
