"""HIS TILE WHERE THE ARM HAS NOTHING (house-rails-72 2026-11-23, af's go): a declined live-arm frame left HER FILM unpainted (found on the heads
review clip: every cell without a captured head showed her film, not his tile). HOUSE_MOUTH_MASK_LIVE_TILE_FALLBACK (the library's line, dark): a
declined frame wears today's paint (his tile). Off = byte for byte; on = keyed."""
import re
import sys
import textwrap
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def test_the_switch_is_the_librarys_line_default_off_and_not_a_dial():
    assert re.search(r'^_MASK_LIVE_TILE_FALLBACK = _front3d_lib_line\("HOUSE_MOUTH_MASK_LIVE_TILE_FALLBACK", "0"\)', SRC, re.M)
    assert not re.search(r"^MASK_LIVE_TILE_FALLBACK", SRC, re.M)      # an UPPER name without the underscore would enter every key


def test_on_it_enters_the_key_and_only_then():
    kp = SRC[SRC.index("def mask_live_key_part("):SRC.index("_ML_LINE: dict = {")]
    assert 'if globals().get("_MASK_LIVE_TILE_FALLBACK"):' in kp and '(("tile-fallback",),)' in kp


def _arm(fallback: bool):
    body = SRC[SRC.index("    def _paste_head_meshed_arm(self"):SRC.index("        if _MESH_PUPPET:", SRC.index("    def _paste_head_meshed_arm(self"))]
    body = textwrap.dedent(body) + "    return self._paint_below(base, box, tile, lip, rel)\n"   # what follows the live arm: the library's own paint
    ns = {"_MASK_LIVE": True, "_MASK_LIVE_TILE_FALLBACK": fallback, "sys": sys, "np": np}
    exec(compile(body, "arm", "exec"), ns)
    return ns["_paste_head_meshed_arm"]


class _Stub:
    def __init__(self, paint):
        self.i = 7
        self._paint = paint

    def _mask_live(self, base, rel):
        self.__dict__["_mesh_dbg"] = {"mask_live": {"frame": 7}}
        if isinstance(self._paint, str) and self._paint == "raise":
            raise RuntimeError("draw failed")
        return base if self._paint is None else self._paint

    def _paint_below(self, base, box, tile, lip, rel, *a, **kw):
        return "HIS TILE"   # the library's own arms then today's paste, as with the live arm off


def test_a_declined_frame_wears_his_tile_when_on_and_her_film_when_off():
    base = np.zeros((4, 4, 3), np.uint8)
    on, off = _arm(True), _arm(False)
    s = _Stub(None)
    assert on(s, base, None, None, None, "t.png") == "HIS TILE"
    assert s.__dict__["_mesh_dbg"]["mask_live"]["tile_fallback"] is True
    assert off(_Stub(None), base, None, None, None, "t.png") is base
    assert on(_Stub("raise"), base, None, None, None, "t.png") == "HIS TILE"
    assert off(_Stub("raise"), base, None, None, None, "t.png") is base


def test_a_painted_frame_is_the_arms_paint_either_way():
    base = np.zeros((4, 4, 3), np.uint8)
    paint = np.ones((4, 4, 3), np.uint8)
    for f in (True, False):
        assert _arm(f)(_Stub(paint), base, None, None, None, "t.png") is paint
