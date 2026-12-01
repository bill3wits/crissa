"""house-rails-27 for Fable/b6, 2026-11-19 (the bake child's log: "a played line: 84 jobs, 0 written" on the spoken-test clips): a played line bakes
in the ROLE THE FRONT PAINTED IT WITH. The front paints a spoken-test clip (graph role "oneshot") because the drill forces role "loop" on its own
clip; the build child runs no drill, so mouth_paints_on("oneshot") was false there. Each job row now carries the front's role and the child paints
the job in it (HOUSE_MOUTH_LINE_ROLE, kill 0). The conductor's functions are lifted by AST (the module starts a conductor on import)."""
from _patch_not_dials import not_dials_text  # the tuple read as Python (f9 11-24)
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def lift(name, **ns):
    for n in TREE.body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            g = dict(ns, json=json)
            exec(ast.get_source_segment(SRC, n), g)
            return g[name]
    raise AssertionError(name)


def fn_src(name):
    for n in ast.walk(TREE):
        if isinstance(n, ast.FunctionDef) and n.name == name:
            return ast.get_source_segment(SRC, n)
    raise AssertionError(name)


def test_roles_of_rows():
    f = lift("line_roles_of")
    rows = [{"key": "clip-a", "i": 1, "class": "EE", "role": "loop"}, {"key": "clip-b", "i": 2, "class": "EH"},
            {"key": "clip-a", "i": 3, "class": "AH", "role": "loop"}, "junk", {"key": "clip-c", "role": ""}]
    assert f(rows) == {"clip-a": "loop"}                 # rows without a role add nothing (an older want-jobs.jsonl bakes as before)
    assert f([]) == {}


def test_switch_defaults_on_and_kills():
    m = re.search(r'^LINE_ROLE = os\.environ\.get\("HOUSE_MOUTH_LINE_ROLE", "1"\)', SRC, re.M)
    assert m, "LINE_ROLE must default ON with kill HOUSE_MOUTH_LINE_ROLE=0"


def test_the_front_remembers_and_the_override_wins_last():
    comp = fn_src("_composite")
    i_drill = comp.index('role = "loop"           # the pacer car')
    i_over = comp.index('_ro = getattr(self, "_role_override", None)')
    i_mem = comp.index("self._paint_role = role")
    i_use = comp.index('"paints_on": bool(mouth_paints_on(role))')
    assert i_drill < i_over < i_mem < i_use               # the override is the last word on the role, before anything reads it


def test_the_recorder_and_the_row_carry_the_role():
    tick = fn_src("line_jobs_tick")
    assert 'rec["roles"][getattr(ph, "key", None)] = str(ph._paint_role)' in tick and "LINE_ROLE" in tick
    flush = fn_src("_line_jobs_flush")
    assert 'roles = dict(rec.get("roles") or {})' in flush and "roles={}" in flush      # a line's roles end with the line
    assert 'out["role"] = roles[j[0]]' in flush


def test_the_child_paints_each_job_in_its_role_and_clears_it():
    bl = fn_src("bake_line_jobs")
    assert "line_roles.update(line_roles_of(rows))" in bl
    outer = fn_src("bake_items")
    assert "ph._role_override = None" in outer and "finally:" in outer        # never left on for the sweep after a line
    inner = fn_src("_bake_items")
    assert "ph._role_override = line_roles.get(key) if LINE_ROLE else None" in inner
    assert inner.index("ph._role_override = line_roles.get(key)") < inner.index("ph._composite(arr2[i], dt)")


def test_role_is_not_in_a_patch_key():
    not_dials = not_dials_text(SRC)
    assert '"LINE_ROLE"' in not_dials                     # every upper-case global enters the key unless listed: the switch must not orphan a print
    seg = fn_src("_patch_key") if "def _patch_key" in SRC else ""
    assert "_paint_role" not in seg and "_role_override" not in seg
