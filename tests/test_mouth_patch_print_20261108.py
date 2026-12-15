"""The code print hashes only what paints (1c 2026-11-08)."""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import mouth_patch  # noqa: E402


# NAMED lazy edges the closure does not follow, each with its reason and a structural guard test below.
# crissa_home reads the worn agent's record through crissa_agent_record (pure: stdlib only), so the painter DOES load that one
# small module. Its only further edge, to crissa_avatar (and through it phone_room / skin_phone), is a lazy import inside
# _avatar_library_dir.find(), reached only from active() AFTER `if not enabled(env): return` - that is, only with
# CRISSA_AGENT_RECORD on AND a pick written. The painter child never sets that switch (a pack's player is Crissa).
# crissa_home writes the Control Panel's dated security record (cut 11, cp-fixes-20261112) through crissa_audit, imported
# lazily inside _audit() only, which is called only from the face gate and set_security_mode: never from painting.
# crissa_egress asks the Privacy row (build 29 part Q, 12-13) through crissa_privacy_mode, imported lazily inside
# _privacy_locked() only, which killed() calls only after a first test that CRISSA_PRIVACY_MODE is on (dark, default 0; the
# painter child never sets it).
LAZY_EDGES = {("crissa_agent_record", "crissa_avatar"), ("crissa_home", "crissa_audit"), ("crissa_egress", "crissa_privacy_mode")}


def _closure(seeds):
    libmods = {p.stem for p in (ROOT / "lib").glob("*.py")}

    def imps(m):
        out = set()
        for x in ast.walk(ast.parse((ROOT / "lib" / (m + ".py")).read_text(encoding="utf-8"))):
            if isinstance(x, ast.Import):
                out |= {a.name for a in x.names if a.name in libmods}
            elif isinstance(x, ast.ImportFrom) and x.module in libmods:
                out.add(x.module)
        return {d for d in out if (m, d) not in LAZY_EDGES}
    clo, q = set(seeds), list(seeds)
    while q:
        for d in imps(q.pop()):
            if d not in clo:
                clo.add(d); q.append(d)
    return clo


def test_the_painters_import_closure_is_exactly_the_pinned_list():
    """Both ways (house-rails-38 2026-11-13): every module the paint path loads is declared - as a pixel module (hashed) or a non-pixel one
    (named, with its reason) - and every declared module is reached."""
    got = _closure(mouth_patch.PAINT_SEEDS)
    want = set(mouth_patch.PAINT_MODULES) | set(mouth_patch.PAINT_NONPIXEL)
    assert got == want, ("reached but not declared:", sorted(got - want), "declared but not reached:", sorted(want - got))
    assert not set(mouth_patch.PAINT_MODULES) & set(mouth_patch.PAINT_NONPIXEL)


def test_every_pinned_module_exists_and_an_unrelated_lib_file_is_not_in_the_print(monkeypatch):
    for m in mouth_patch.PAINT_MODULES + mouth_patch.PAINT_NONPIXEL:
        assert (ROOT / "lib" / (m + ".py")).exists(), m
    assert "crissa_tuning" not in mouth_patch.PAINT_MODULES and "audio_orphans" not in mouth_patch.PAINT_MODULES


def test_the_named_lazy_edge_is_guarded_by_the_switch_and_the_record_module_is_pure():
    src = ast.parse((ROOT / "lib" / "crissa_agent_record.py").read_text(encoding="utf-8"))
    libmods = {p.stem for p in (ROOT / "lib").glob("*.py")}
    for node in src.body:      # module level: no import of another lib module (stdlib only)
        if isinstance(node, ast.Import):
            assert not {a.name for a in node.names} & libmods, node.lineno
        elif isinstance(node, ast.ImportFrom):
            assert node.module not in libmods, node.lineno
    funcs = {n.name: n for n in ast.walk(src) if isinstance(n, ast.FunctionDef)}
    # the avatar import lives inside find(), nested in _avatar_library_dir, and nowhere else
    sites = [f for f in ast.walk(src) if isinstance(f, ast.Import) and any(a.name == "crissa_avatar" for a in f.names)]
    assert len(sites) == 1
    inner = [n for n in ast.walk(funcs["_avatar_library_dir"]) if n is sites[0]]
    assert inner, "the avatar import must sit inside _avatar_library_dir"
    # _avatar_library_dir is called only from active(), and only after the switch check returns early
    callers = [fn for fn in funcs.values() for c in ast.walk(fn) if isinstance(c, ast.Call)
               and getattr(c.func, "id", "") == "_avatar_library_dir" and fn.name != "_avatar_library_dir"]
    assert [c.name for c in callers] == ["active"]
    first = [s for s in funcs["active"].body if not (isinstance(s, ast.Expr) and isinstance(getattr(s, "value", None), ast.Constant))][0]
    assert isinstance(first, ast.If) and "enabled" in ast.dump(first.test) and isinstance(first.body[0], ast.Return)


def test_the_audit_edge_is_lazy_and_never_on_the_paint_path():
    """crissa_audit is imported in crissa_home only inside _audit(), and _audit() is called only by the face gate
    (adjust_gate) and set_security_mode, neither of which the painter calls."""
    src = ast.parse((ROOT / "lib" / "crissa_home.py").read_text(encoding="utf-8"))
    funcs = {n.name: n for n in ast.walk(src) if isinstance(n, ast.FunctionDef)}
    sites = [n for n in ast.walk(src) if isinstance(n, ast.Import) and any(a.name == "crissa_audit" for a in n.names)]
    assert len(sites) == 1 and any(n is sites[0] for n in ast.walk(funcs["_audit"]))
    callers = sorted({fn.name for fn in funcs.values() for c in ast.walk(fn) if isinstance(c, ast.Call)
                      and getattr(c.func, "id", "") == "_audit" and fn.name != "_audit"})
    assert callers == ["adjust_gate", "set_security_mode"]
    painted = set()
    for m in mouth_patch.PAINT_MODULES:
        if m == "crissa_home":
            continue
        painted |= {getattr(c.func, "attr", "") for c in ast.walk(ast.parse((ROOT / "lib" / (m + ".py")).read_text(
            encoding="utf-8"))) if isinstance(c, ast.Call)}
    assert not painted & {"adjust_gate", "set_security_mode", "face_gate"}



# ---- the paint print (house-rails-77 for house-rails-38, 2026-11-13) ----

def _print_with(monkeypatch, tmp_path, conductor_text, edits=None, env=None):
    """code_print over a copy of this tree's lib + a given conductor, with optional per-module text edits."""
    import importlib, shutil
    root = tmp_path / "tree"
    (root / "scripts").mkdir(parents=True)
    shutil.copytree(ROOT / "lib", root / "lib", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "scripts" / "house-conductor.py").write_text(conductor_text, encoding="utf-8")
    for m, txt in (edits or {}).items():
        (root / "lib" / (m + ".py")).write_text(txt, encoding="utf-8")
    for k in ("HOUSE_MOUTH_PRINT", "HOUSE_MOUTH_PRINT_ALL", "HOUSE_MOUTH_PRINT_SLICE"):
        monkeypatch.delenv(k, raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("mp_copy", root / "lib" / "mouth_patch.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mp_copy"] = mod
    spec.loader.exec_module(mod)
    return mod.code_print()


def test_the_paint_print_ignores_the_conductors_source_but_not_its_epoch(monkeypatch, tmp_path):
    a = _print_with(monkeypatch, tmp_path / "a", "PAINT_EPOCH = 1\nx = 1\n")
    b = _print_with(monkeypatch, tmp_path / "b", "PAINT_EPOCH = 1\nx = 2  # a dark hunk\n")
    c = _print_with(monkeypatch, tmp_path / "c", "PAINT_EPOCH = 2\nx = 1\n")
    assert a == b and a != c


def test_the_paint_print_follows_a_pixel_module_and_not_a_nonpixel_one(monkeypatch, tmp_path):
    base = _print_with(monkeypatch, tmp_path / "a", "PAINT_EPOCH = 1\n")
    pm = (ROOT / "lib" / "pose_mouth.py").read_text(encoding="utf-8") + "\n# edited\n"
    nm = (ROOT / "lib" / "crissa_net.py").read_text(encoding="utf-8") + "\n# edited\n"
    assert _print_with(monkeypatch, tmp_path / "b", "PAINT_EPOCH = 1\n", {"pose_mouth": pm}) != base
    assert _print_with(monkeypatch, tmp_path / "c", "PAINT_EPOCH = 1\n", {"crissa_net": nm}) == base


def test_the_kill_switch_is_todays_print(monkeypatch, tmp_path):
    """HOUSE_MOUTH_PRINT=code hashes the conductor + the old 19-module list, as before 2026-11-13: a conductor edit changes it."""
    a = _print_with(monkeypatch, tmp_path / "a", "x = 1\n", env={"HOUSE_MOUTH_PRINT": "code"})
    b = _print_with(monkeypatch, tmp_path / "b", "x = 2\n", env={"HOUSE_MOUTH_PRINT": "code"})
    assert a != b
    assert set(mouth_patch.PAINT_MODULES_CODE) == {"avatar", "fast_reduce", "head_frame", "head_frame_house", "maps_ahead", "maps_pack", "mouth_patch",
                                                   "mouth_pins", "mouth_playlist", "mouth_viseme", "poly_cache", "pose_mouth", "stamp_fast",
                                                   "crissa_agent_record", "crissa_egress", "crissa_espeak", "crissa_home", "crissa_net", "crissa_ports"}


def test_the_conductor_carries_its_epoch():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    assert mouth_patch.paint_epoch(src) >= 1


# ---- the paint slice (house-rails-77 for house-rails-38, 2026-11-13: 1.0.21's roles() pools cooled every bake) ----

def _avatar_edit(old, new):
    src = (ROOT / "lib" / "avatar.py").read_text(encoding="utf-8")
    assert src.count(old) == 1, old
    return src.replace(old, new)


def test_a_non_paint_edit_of_avatar_leaves_the_print(monkeypatch, tmp_path):
    base = _print_with(monkeypatch, tmp_path / "a", "PAINT_EPOCH = 1\n")
    roles = _avatar_edit("return ({str(k):", "return ({str(k).strip():")                 # roles(): which clip, never a pixel
    doc = _avatar_edit("Per-avatar measurements, loaded", "Per-avatar measurements (edited), loaded")   # the module docstring
    walk = _avatar_edit('"CRISSA_BOOT_LOOP", "1"', '"CRISSA_BOOT_LOOP", "on"')         # boot_loop()
    for i, txt in enumerate((roles, doc, walk)):
        assert _print_with(monkeypatch, tmp_path / ("r%d" % i), "PAINT_EPOCH = 1\n", {"avatar": txt}) == base


def test_a_paint_edit_of_avatar_moves_the_print(monkeypatch, tmp_path):
    base = _print_with(monkeypatch, tmp_path / "a", "PAINT_EPOCH = 1\n")
    geom = _avatar_edit('g.setdefault("kw", 0.28)', 'g.setdefault("kw", 0.29)')         # head_geom(): the jaw hinge
    frac = _avatar_edit("(mx - fx) / fw,", "(mx - fx) / fw * 1.0,")                     # mouth_frac()
    top = _avatar_edit('DEFAULT = "crissa"', 'DEFAULT = "crissa"')                        # a module constant load() reads
    for i, txt in enumerate((geom, frac, top)):
        assert _print_with(monkeypatch, tmp_path / ("p%d" % i), "PAINT_EPOCH = 1\n", {"avatar": txt}) != base


def test_the_slice_kill_is_the_whole_file_print(monkeypatch, tmp_path):
    roles = _avatar_edit("return ({str(k):", "return ({str(k).strip():")
    off = {"HOUSE_MOUTH_PRINT_SLICE": "0"}
    a = _print_with(monkeypatch, tmp_path / "a", "PAINT_EPOCH = 1\n", env=off)
    b = _print_with(monkeypatch, tmp_path / "b", "PAINT_EPOCH = 1\n", {"avatar": roles}, env=off)
    on = _print_with(monkeypatch, tmp_path / "c", "PAINT_EPOCH = 1\n")
    assert a != b and a != on


def _module_funcs(m):
    tree = ast.parse((ROOT / "lib" / (m + ".py")).read_text(encoding="utf-8"))
    return {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def _module_level_names(m):
    tree = ast.parse((ROOT / "lib" / (m + ".py")).read_text(encoding="utf-8"))
    out = set()
    for n in tree.body:
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out |= {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
    return out


def test_no_sliced_function_or_module_statement_calls_an_unhashed_def_of_its_module():
    for m, names in mouth_patch.PAINT_SLICES.items():
        funcs = _module_funcs(m)
        assert set(names) <= set(funcs), (m, sorted(set(names) - set(funcs)))
        assert not (_module_level_names(m) & set(funcs)) - set(names), (m, "module level", sorted((_module_level_names(m) & set(funcs)) - set(names)))
        for n in names:
            node = funcs[n]
            used = {x.id for x in ast.walk(node) if isinstance(x, ast.Name)} | {x.attr for x in ast.walk(node) if isinstance(x, ast.Attribute)}
            assert not (used & set(funcs)) - set(names), (m, n, sorted((used & set(funcs)) - set(names)))


def _reach_into(m):
    """Every name of module m that the slice roots (the conductor, lib/conductor.py) and the paint modules take: `from m import X`, `m.X`."""
    srcs = [ROOT / r for r in mouth_patch.SLICE_ROOTS] + [ROOT / "lib" / (pm + ".py") for pm in mouth_patch.PAINT_MODULES + mouth_patch.PAINT_NONPIXEL if pm != m]
    reached = set()
    for f in srcs:
        for x in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(x, ast.ImportFrom) and x.module == m:
                reached |= {a.name for a in x.names}
            elif isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == m:
                reached.add(x.attr)
            elif isinstance(x, ast.Import):
                assert not any(a.name == m and a.asname for a in x.names), (str(f), "an alias hides the reach into " + m)
    return reached


def test_no_root_or_paint_module_reaches_a_sliced_module_outside_its_slice():
    """Both the conductor (not hashed: its calls are the roots) and every paint module: each def of a sliced module they name is in the slice."""
    for m, names in mouth_patch.PAINT_SLICES.items():
        reached = _reach_into(m) & set(_module_funcs(m))
        assert reached, m
        allowed = set(mouth_patch.SLICE_NOT_PAINT.get(m, ()))
        assert reached - allowed <= set(names), (m, sorted(reached - allowed - set(names)))
        assert not allowed & set(names), (m, "a name is both painted and not")
        for pm in mouth_patch.PAINT_MODULES + mouth_patch.PAINT_NONPIXEL:   # a NOT-paint name is reached only by a root, never by a paint module
            if pm == m:
                continue
            tree = ast.parse((ROOT / "lib" / (pm + ".py")).read_text(encoding="utf-8"))
            got = {a.name for x in ast.walk(tree) if isinstance(x, ast.ImportFrom) and x.module == m for a in x.names}
            got |= {x.attr for x in ast.walk(tree) if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == m}
            assert not got & allowed, (pm, m, sorted(got & allowed))
        assert "*" not in _reach_into(m)


def test_the_runtime_trace_of_11_13_is_inside_the_slices():
    """The record of every mouth_viseme / mouth_playlist function that RAN in a bench or its bake child (Mobile, desk, room shadows, 11-13).
    A function the trace saw that the slice does not name = a stale bake could be served: never allowed."""
    rec = json.loads((ROOT / "docs" / "checkpoints" / "paint-slice-20261113" / "trace.json").read_text(encoding="utf-8"))
    for m in ("mouth_viseme", "mouth_playlist"):
        ran = set(rec["paint_side"][m])
        assert ran, m
        assert ran <= set(mouth_patch.PAINT_SLICES[m]), (m, sorted(ran - set(mouth_patch.PAINT_SLICES[m])))


def _lib_edit(m, old, new):
    src = (ROOT / "lib" / (m + ".py")).read_text(encoding="utf-8")
    assert src.count(old) == 1, (m, old)
    return src.replace(old, new)


def test_a_builder_edit_leaves_the_print_and_a_lookup_edit_moves_it(monkeypatch, tmp_path):
    base = _print_with(monkeypatch, tmp_path / "a", "PAINT_EPOCH = 1\n")
    out_v = [n for n in _module_funcs("mouth_viseme") if n not in mouth_patch.PAINT_SLICES["mouth_viseme"]]
    out_p = [n for n in _module_funcs("mouth_playlist") if n not in mouth_patch.PAINT_SLICES["mouth_playlist"]]
    assert "text_to_visemes" in out_v and "build_playlist" in out_p
    for m, fn in (("mouth_viseme", "text_to_visemes"), ("mouth_playlist", "build_playlist")):
        txt = _lib_edit(m, "def %s(" % fn, "def %s(  " % fn)
        assert _print_with(monkeypatch, tmp_path / ("b" + m), "PAINT_EPOCH = 1\n", {m: txt}) == base, fn
    for m, fn in (("mouth_viseme", "paint_chain"), ("mouth_playlist", "turn_lookup")):
        txt = _lib_edit(m, "def %s(" % fn, "def %s(  " % fn)
        assert _print_with(monkeypatch, tmp_path / ("p" + m), "PAINT_EPOCH = 1\n", {m: txt}) != base, fn


def test_the_privacy_edge_is_lazy_and_behind_the_switch():
    """crissa_privacy_mode is imported in crissa_egress only inside _privacy_locked(), and _privacy_locked() is called only by
    killed(), only when the CRISSA_PRIVACY_MODE test before it is true (a switch that defaults to off)."""
    src = ast.parse((ROOT / "lib" / "crissa_egress.py").read_text(encoding="utf-8"))
    funcs = {n.name: n for n in ast.walk(src) if isinstance(n, ast.FunctionDef)}
    sites = [n for n in ast.walk(src) if isinstance(n, ast.Import) and any(a.name == "crissa_privacy_mode" for a in n.names)]
    assert len(sites) == 1 and any(n is sites[0] for n in ast.walk(funcs["_privacy_locked"]))
    callers = sorted({fn.name for fn in funcs.values() for c in ast.walk(fn) if isinstance(c, ast.Call)
                      and getattr(c.func, "id", "") == "_privacy_locked" and fn.name != "_privacy_locked"})
    assert callers == ["killed"]
    ifs = [n for n in ast.walk(funcs["killed"]) if isinstance(n, ast.If) and "_privacy_locked" in ast.dump(n.test)]
    assert len(ifs) == 1 and "ENV_PRIVACY" in ast.dump(ifs[0].test) and isinstance(ifs[0].body[0], ast.Return)
    assert 'ENV_PRIVACY = "CRISSA_PRIVACY_MODE"' in (ROOT / "lib" / "crissa_egress.py").read_text(encoding="utf-8")
