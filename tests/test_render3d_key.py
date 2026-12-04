"""THE RENDER SET IN THE BAKE KEY + A RENDER TILE IS NEVER HANDED BACK (house-rails-opus 2026-11-17, found by the e2e on
crissa-mobile-render3d-test): off = keys byte for byte today's; on, a re-pointed set is a new key; the hand-over weight never refuses a render."""
import ast
import os
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


def _fn(name):
    tree = ast.parse(SRC)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(SRC, node)


def _key_part(tmp, on, link_to=None):
    d = tmp / "lib"
    d.mkdir(exist_ok=True)
    if link_to is not None:
        p = d / "render3d-index.json"
        if p.is_symlink() or p.exists():
            p.unlink()
        p.symlink_to(link_to)
    g = {"os": os, "Path": Path, "MESH_RENDER3D": on, "POSE_DIR": d, "_RENDER3D_ALWAYS": True, "_MESH_R3D_PROFILE": False, "_MESH_R3D_TONE": False,
         # cb1136762 (11-19) the film's own light, a dark library line (2026-12-03, ci-skip triage HARNESS)
         "_FILM_LIGHT": False, "_render3d_lightfree": lambda p: False,
         "_file_digest": lambda f: str(hash(Path(f).read_bytes()))}
    exec(_fn("render3d_key_part"), g)
    return g["render3d_key_part"]()


def test_off_or_no_index_leaves_keys_alone(tmp_path):
    assert _key_part(tmp_path, False) is None
    assert _key_part(tmp_path, True) is None            # on, but the library has no render set


def test_a_repointed_set_is_a_new_key(tmp_path):
    a, b = tmp_path / "set-v4", tmp_path / "set-v5"
    for s, body in ((a, '{"version": "v4"}'), (b, '{"version": "v4"}')):   # same index bytes: the folder alone must tell them apart
        s.mkdir()
        (s / "render3d-index.json").write_text(body)
    k4 = _key_part(tmp_path, True, a / "render3d-index.json")
    k5 = _key_part(tmp_path, True, b / "render3d-index.json")
    assert k4 and k5 and k4 != k5
    assert _key_part(tmp_path, True, a / "render3d-index.json") == k4     # stable


def test_the_switch_name_never_enters_every_key():
    # a plain UPPERCASE module constant enters EVERY key (_patch_dial_names): the kill switch is underscored, so default keys are unchanged
    assert '_RENDER3D_ALWAYS = os.environ.get("HOUSE_MOUTH_MESH_RENDER3D_ALWAYS", "1")' in SRC
    assert "\nRENDER3D_ALWAYS =" not in SRC
    assert "_r3 = render3d_key_part()" in SRC and "parts = parts + (_r3,)" in SRC


def test_a_render_tile_is_never_handed_back_by_the_weight():
    seg = SRC[SRC.index("def _mesh_arm(self, base, rel, tile_override=None, render3d=False):"):]
    seg = seg[:seg.index("\n    def ", 10)]
    i_always, i_refuse = seg.index("if render3d and _RENDER3D_ALWAYS:"), seg.index("if w <= 0.0:")
    assert i_always < i_refuse and "w = 1.0" in seg[i_always:i_refuse]


def test_the_frame_cache_knows_the_set():
    seg = _fn_method("_mesh_src_render")
    assert "os.path.realpath(str(Path(bank) / (stem + \".frames\")))" in seg


def _fn_method(name):
    i = SRC.index("    def %s(" % name)
    return SRC[i:SRC.index("\n    def ", i + 10)]
