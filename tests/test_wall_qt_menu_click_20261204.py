"""The Qt glass menu rows take a real click (2026-12-04: 'no button works from Menu').

QPushButton.clicked sends its `checked` flag. A row's slot is `lambda v=verb: ...`, so the flag landed in `v`
(False) and MenuHost.choose() returned at once. _mk drops the flag.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
if os.environ.get("WALL_QT_PYSIDE_PATH"):                      # a PySide6 that is not in this Python (optional)
    sys.path.insert(0, os.environ["WALL_QT_PYSIDE_PATH"])
pytest.importorskip("PySide6", reason="PySide6 is not installed (install.sh --no-qt): the Qt glass tests are skipped")


def test_a_row_click_reaches_its_verb():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    import wall_qt_menu as m

    app = QApplication.instance() or QApplication([])

    class Host:
        _Qt = Qt

    got = []
    verb = "mic"
    btn = m.MenuHost._mk(Host(), "Microphone", lambda v=verb: got.append(v))
    btn.click()
    assert got == ["mic"]
    app.processEvents()
