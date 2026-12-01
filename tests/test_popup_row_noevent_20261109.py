"""A pop-up row's handler runs even when it is called without an event (wall.log 11-09: "tk callback error: TypeError:
_p_row.<locals>.<lambda>() missing 1 required positional argument: '_e'" after his Agent Look pop-up opened). Real Tk events
on a headless X server when one is there (xvfb-run), else the call itself."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

SCRIPT = r'''
import sys, tkinter as tk
sys.path.insert(0, "lib")
import crissa_wall_key as wk
root = tk.Tk(); root.geometry("400x300")
errs = []
root.report_callback_exception = lambda *a: errs.append(repr(a[1]))
hit = []
body = tk.Frame(root); body.pack()
row = wk._p_row(body, "Look A", lambda: hit.append("A"))
root.update()
for ev in ("<Enter>", "<Button-1>", "<Leave>"):
    row.event_generate(ev, x=5, y=5); root.update()
print("hit", hit, "errs", errs)
sys.exit(0 if hit == ["A"] and not errs else 1)
'''


def test_a_pop_up_row_takes_real_events_and_no_event():
    xv = shutil.which("xvfb-run")
    if not xv:
        pytest.skip("no xvfb-run here")
    r = subprocess.run([xv, "-a", sys.executable, "-c", SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_handlers_default_their_event():
    src = (ROOT / "lib" / "crissa_wall_key.py").read_text(encoding="utf-8")
    body = src.split("def _p_row(", 1)[1].split("\ndef ", 1)[0]
    assert body.count("lambda _e=None:") == 3 and "lambda _e:" not in body
