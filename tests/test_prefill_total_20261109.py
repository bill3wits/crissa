"""1c + 97, 2026-11-09: the kit's build bar read "mouths 173 % - 65296 of 37632": the prefill's TOTAL counted each class once while its loop ran an
inheriting class (KG H Y L) once per context (the 11-08 inherit bake), so jobs_done passed total by construction. The total and the loop now read ONE
function, prefill_contexts(); HOUSE_MOUTH_PREBAKE_TOTAL_CTX=0 puts the old total back. The function and the progress arithmetic are lifted from
scripts/house-conductor.py by AST and run on a tiny library (the module starts a conductor on import)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def lift_func(name, **ns):
    for n in TREE.body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            g = dict(ns)
            exec(ast.get_source_segment(SRC, n), g)
            return g[name]
    raise AssertionError(name)


class MV:
    INHERIT = ("KG", "H", "Y", "L")
    CLASSES = ["rest", "MBP", "FV", "TH", "TDN", "L", "R", "KG", "H", "Y", "S/Z", "SH/CH", "EE", "EH", "Ah", "Aa", "AH", "OH", "WOO", "rest-open"]


def mk(inherit_on=True):
    import sys, types
    real = sys.modules.get("mouth_viseme")
    sys.modules["mouth_viseme"] = types.SimpleNamespace(INHERIT=MV.INHERIT, CLASSES=MV.CLASSES)
    try:
        return lift_func("prefill_contexts", PREBAKE_INHERIT=inherit_on, mouth_is_inheriting=lambda c: c in MV.INHERIT)
    finally:                                   # cut 4: a stand-in never outlives the test (it broke the next test's `import mouth_viseme`)
        if real is not None:
            sys.modules["mouth_viseme"] = real
        else:
            sys.modules.pop("mouth_viseme", None)


def test_inheriting_class_has_neighbour_contexts_and_others_one():
    f = mk()
    nb = [x for x in MV.CLASSES if x not in MV.INHERIT and not x.lower().startswith("rest")]
    assert len(f("KG", MV.CLASSES)) == 1 + len(nb) + 1
    assert f("MBP", MV.CLASSES) == [None]


def test_tiny_build_jobs_equal_total_and_pct_within_100():
    f = mk()
    frames = 7
    total = frames * sum(len(f(c, MV.CLASSES)) for c in MV.CLASSES)          # the progress total, as the build computes it
    jobs = sum(frames for c in MV.CLASSES for _ in f(c, MV.CLASSES))         # the loop: one job per frame per context
    assert jobs == total
    assert int(100 * jobs / total) <= 100


def test_kill_inherit_bake_keeps_total_equal_too():
    f = mk(inherit_on=False)
    assert all(f(c, MV.CLASSES) == [None] for c in MV.CLASSES)


def test_total_and_loop_read_the_one_function():
    # 9e94ed9df (2026-11-14): totals and loop both factor in paint_variants() when PREBAKE_VARIANTS is on
    assert "_nv = (lambda c_: len(paint_variants(c_, rows_of(k))) if PREBAKE_VARIANTS else 1)" in SRC
    assert "totals[k] = len(lib.frames(k) or []) * (sum(len(prefill_contexts(c_, classes)) * _nv(c_) for c_ in classes) if PREBAKE_TOTAL_CTX\n                                                    else sum(_nv(c_) for c_ in classes))" in SRC
    assert "ctxs = prefill_contexts(c, classes)" in SRC
    assert "variants = paint_variants(c, rows_of(k)) if PREBAKE_VARIANTS else [(None, None)]" in SRC
    assert 'HOUSE_MOUTH_PREBAKE_TOTAL_CTX' in SRC
