"""Build 25: the drawn head loads and installs without mediapipe (the kit never runs the face crop)."""
import importlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOULX = ROOT / "third_party" / "soulx-flashhead"
LOCK = ROOT / "config" / "flashhead-locks" / "flashhead-linux-x86_64-cu130-py311.txt"


def test_handler_module_imports_with_mediapipe_blocked(monkeypatch):
    monkeypatch.syspath_prepend(str(SOULX))
    monkeypatch.setitem(sys.modules, "mediapipe", None)
    for m in ("flash_head.utils.cpu_face_handler", "flash_head.utils.facecrop"):
        sys.modules.pop(m, None)
    mod = importlib.import_module("flash_head.utils.cpu_face_handler")
    assert hasattr(mod, "CPUFaceHandler")
    try:
        mod.CPUFaceHandler()
    except ImportError:
        pass  # the package is needed only when a handler is built
    else:
        raise AssertionError("handler must need mediapipe only at construction")


def test_no_module_level_mediapipe_import_in_the_drawn_head():
    import ast
    for p in SOULX.rglob("*.py"):
        tree = ast.parse(p.read_text())
        for node in tree.body:
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not any(n.split(".")[0] == "mediapipe" for n in names), p


def test_lock_does_not_pin_mediapipe():
    pins = [l.split("==")[0].lower() for l in LOCK.read_text().splitlines() if "==" in l]
    assert "mediapipe" not in pins
    assert "numpy" in pins
