"""The Control Panel's add-on row scripts (Tools, outside reads, casual clips, privacy, the ear card ...) say a refusal with
`if(typeof toast==="function") toast(...)`. The page's own toast() lives inside the page's closure, so on its own those scripts found
the #toast ELEMENT (a named property of window) and every refusal was silent (found by the panel drive, 12-23). The page now puts its
toast on window. Pure text checks: no browser, no port."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "display" / "crissa-panel.html").read_text(encoding="utf-8")
ROW_SCRIPTS = ["crissa-panel-tools.js", "crissa-panel-outside.js", "crissa-panel-casual.js", "crissa-panel-privacy.js"]


def test_the_page_puts_its_toast_on_window():
    m = re.search(r"function toast\(msg,bad\)\{.*?\n\s*clearTimeout\(toastT\);[^\n]*\}\n(window\.toast=toast;)", PAGE, re.S)
    assert m, "display/crissa-panel.html must set window.toast = toast right after function toast"


def test_the_row_scripts_still_look_for_a_global_toast():
    for name in ROW_SCRIPTS:
        src = (ROOT / "display" / name).read_text(encoding="utf-8")
        assert 'typeof toast==="function"' in src, name


def test_the_panel_drive_clicks_the_new_rows():
    drive = (ROOT / "scripts" / "panel-drive.py").read_text(encoding="utf-8")
    assert re.search(r'CASES = \[[^\]]*"outside"[^\]]*"tools"', drive, re.S)
    for needle in ('cases.includes("outside")', 'cases.includes("tools")', 'cases.includes("sources")', "--sources"):
        assert needle in drive, needle
