"""The conductor's film-light wiring (house-rails-fb 2026-11-19; the User: "go with advance, keep runtime as fallback"): HOUSE_MOUTH_FILM_LIGHT is a
dark library line; the render key is byte for byte today's for an ordinary set with the switch off, and carries the film light when on or when the
set is light-free; a light-free set is never painted flat (its tiles' lt0 is always passed)."""
import ast
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _fn(name, cls=None):
    tree = ast.parse(SRC)
    body = tree.body
    if cls:
        body = next(n for n in body if isinstance(n, ast.ClassDef) and n.name == cls).body
    node = next(n for n in body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(SRC, node)


def test_switch_is_a_dark_library_line():
    assert '_FILM_LIGHT = _front3d_lib_line("HOUSE_MOUTH_FILM_LIGHT", "0").lower() in ("1", "true", "yes", "on")' in SRC
    assert '_light = self._film_light(fstem, tstem, tfi, fi) if render3d else None' in SRC
    assert '**({"light": _light} if _light is not None else {})' in SRC


def _key(tmp_path, film_light_on, lightfree):
    d = tmp_path / ("lib-%d-%d" % (film_light_on, lightfree))
    d.mkdir()
    ix = {"bins": {}}
    if lightfree:
        ix["film_light"] = {"version": "film-light/1"}
    (d / "render3d-index.json").write_text(json.dumps(ix))
    g = {"os": os, "Path": Path, "json": json, "MESH_RENDER3D": True, "POSE_DIR": d, "_RENDER3D_ALWAYS": True, "_MESH_R3D_PROFILE": False,
         "_MESH_R3D_TONE": False, "_FILM_LIGHT": film_light_on, "_file_digest": lambda f: "x", "_src_digest": lambda f: b"d",
         "_LIGHTFREE": {}}
    exec(_fn("_render3d_lightfree"), g)
    exec(_fn("render3d_key_part"), g)
    return g["render3d_key_part"]()


def test_key_is_todays_for_an_ordinary_set_and_carries_the_light_otherwise(tmp_path):
    off = _key(tmp_path, False, False)
    assert len(off) == 4 and off[0] == "render3d"
    on = _key(tmp_path, True, False)
    assert on[4][0] == "film-light" and on[4][1] is True
    free = _key(tmp_path, False, True)
    assert free[4][0] == "film-light" and free[4][1] is False      # a light-free set keys itself even with the switch off


def test_a_light_free_set_always_passes_its_level():
    seg = _fn("_film_light", "Track") if "class Track" in SRC else None
    if seg is None:
        seg = SRC[SRC.index("    def _film_light(self"):SRC.index("    def _mesh_render3d(self")]
    assert "if lt0 is None:\n            return None" in seg                    # an ordinary set: nothing changes
    assert "st = None\n        if _FILM_LIGHT:" in seg                           # switch off: stored None, the painter restores the tile's own level
    assert '"own_outside": False' in seg
