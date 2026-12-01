"""The conductor's _PATCH_NOT_DIALS read as PYTHON, not as text (house-rails-f9 2026-11-24, for the R1 candidate): the tests used to split the
source at the first ")" after "_PATCH_NOT_DIALS = (", and a comment inside the tuple (247c8df87, "(a row's mix is its own key part)") cut every
name after it off the text: ten tests failed while the tuple itself was whole. Here the module is parsed and the tuple's own value is returned."""
import ast
from functools import lru_cache


@lru_cache(maxsize=4)
def not_dials(src: str) -> tuple:
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "_PATCH_NOT_DIALS":
            return tuple(ast.literal_eval(node.value))
    raise AssertionError("no module-level _PATCH_NOT_DIALS = (...) in the source")


def not_dials_text(src: str) -> str:
    """the names as the old tests expect them: '"NAME", "NAME", ...' (so `'"X"' in not_dials_text(SRC)` reads the whole tuple)"""
    return ", ".join('"%s"' % n for n in not_dials(src))
