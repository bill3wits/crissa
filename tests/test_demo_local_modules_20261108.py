"""G15: the lap player ships; the made-question maker and the show-off beats are the house's own (package `house-only`) and never do. A kit without them
plays the same lap (each is absent-ok); HIS private copies live in <state home>/demo.d, found after the install's own lib (2026-11-08)."""
from __future__ import annotations

import importlib.abc
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import xspaces_live as X  # noqa: E402
import crissa_home  # noqa: E402


class Absent(importlib.abc.MetaPathFinder):
    """Makes `import <name>` fail the way a pack's does (the module is not in its lib) until a path entry carries one."""
    def __init__(self, names):
        self.names = set(names)

    def find_spec(self, name, path=None, target=None):
        if name in self.names:
            import importlib.util
            import os
            for p in sys.path:                                   # a demo.d on the path is a real place for it
                f = os.path.join(p, name + ".py")
                if p.endswith("demo.d") and os.path.isfile(f):
                    return importlib.util.spec_from_file_location(name, f)
            raise ModuleNotFoundError("No module named %r" % name, name=name)
        return None


@pytest.fixture
def pack(monkeypatch, tmp_path):
    names = ("demo_synth", "demo_extras", "demo_drill_sets", "demo_krew_drill")
    for n in names:
        monkeypatch.delitem(sys.modules, n, raising=False)
    finder = Absent(names)
    sys.meta_path.insert(0, finder)
    monkeypatch.setattr(crissa_home, "HOME", tmp_path)
    monkeypatch.setattr(X, "_DEMO_D_DONE", [])
    monkeypatch.delenv("CRISSA_DEMO_D", raising=False)
    saved = list(sys.path)
    yield tmp_path
    sys.meta_path.remove(finder)
    sys.path[:] = saved
    for n in names:
        sys.modules.pop(n, None)


def test_a_kit_without_the_house_modules_plays_the_same_lap(pack):
    assert X._synth() is None and X._extras() is None and X._show_off() is None and X._crew_drill() is None


def test_his_private_copies_in_demo_d_are_found_where_the_kit_has_none(pack):
    d = pack / "demo.d"
    d.mkdir()
    (d / "demo_synth.py").write_text("MARK = 'his synth'\n")
    (d / "demo_extras.py").write_text("MARK = 'his extras'\n")
    assert X._synth().MARK == "his synth" and X._extras().MARK == "his extras"
    assert X._show_off() is None                                  # only what he put there


def test_a_broken_private_module_is_not_swallowed_as_absent(pack):
    d = pack / "demo.d"
    d.mkdir()
    (d / "demo_synth.py").write_text("import a_module_that_is_not_there\n")
    with pytest.raises(ImportError) as e:
        X._synth()
    assert e.value.name == "a_module_that_is_not_there"          # a real fault in his file says so; only the module's own absence is quiet


def test_the_kill_switch_and_a_missing_folder(pack, monkeypatch):
    X._demo_d()
    assert str(pack / "demo.d") not in sys.path                    # no folder: nothing added
    (pack / "demo.d").mkdir()
    monkeypatch.setenv("CRISSA_DEMO_D", "0")
    monkeypatch.setattr(X, "_DEMO_D_DONE", [])
    X._demo_d()
    assert str(pack / "demo.d") not in sys.path


def test_the_house_still_has_its_own_modules_first():
    assert (ROOT / "lib" / "demo_synth.py").is_file()             # the house's copy is in lib: it is found there, demo.d is only the fallback
