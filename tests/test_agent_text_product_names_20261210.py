"""(b28 E2) The worn-agent filter swaps the agent's name for "Crissa" in texts. A PRODUCT name is not the agent: "Crissa Kit",
"Crissa Tools", "Crissa launcher", "Crissa 1.0.27" stay as written. And a name holding regex-replacement syntax ($&, \\1)
must be inserted literally, never expanded and never an error. Python filter and the page filter (canonical JS) agree."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_home  # noqa: E402

REC = {"name": "Nova", "pronoun": {"subject": "she", "object": "her", "possessive": "her"}}
ODD = {"name": "A\\1B$&", "pronoun": {"subject": "they", "object": "them", "possessive": "their"}}

CASES = [
    ("Crissa is listening.", "Nova is listening."),
    ("Open the Crissa Kit tab.", "Open the Crissa Kit tab."),
    ("Download Crissa Tools or Krew.", "Download Crissa Tools or Krew."),
    ("Crissa 1.0.27 is installed.", "Crissa 1.0.27 is installed."),
    ("Start the Crissa launcher; Crissa will speak.", "Start the Crissa launcher; Nova will speak."),
    ("Crissa's Wall and Crissa Kit", "Nova's Wall and Crissa Kit"),
]


@pytest.mark.parametrize("src,want", CASES)
def test_python_filter_keeps_product_names(src, want):
    assert crissa_home.agent_text(src, REC) == want


def test_python_filter_inserts_an_odd_name_literally():
    assert crissa_home.agent_text("Crissa waits.", ODD) == "A\\1B$& waits."


@pytest.mark.skipif(subprocess.run(["which", "node"], capture_output=True).returncode != 0, reason="no node")
@pytest.mark.parametrize("rec", [REC, ODD])
def test_the_js_filter_words_these_lines_like_the_python_one(rec):
    lines = [c[0] for c in CASES] + ["Crissa waits."]
    script = ("global.window={};global.document={};eval(require('fs').readFileSync(process.argv[1],'utf8'));"
              "const L=JSON.parse(process.argv[2]);const R=JSON.parse(process.argv[3]);"
              "console.log(JSON.stringify(L.map(s=>window.agentText.text(s,R))));")
    out = subprocess.run(["node", "-e", script, str(ROOT / "display" / "crissa-agent-text.js"), json.dumps(lines), json.dumps(rec)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [crissa_home.agent_text(s, dict(rec, id="x")) for s in lines]


def test_the_page_filter_source_guards_product_names_and_uses_a_function_replacement():
    for rel in ("display/crissa-agent-text.js", "display/crissa-wall.html", "display/crissa-panel.html",
                "display/crissa-init.html"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "(?!\\s+(?:Kit|Tools|launcher|\\d))" in text, rel
        assert "return r.name;" in text, rel
        assert "s.replace(/\\bCrissa\\b/g, r.name)" not in text, rel
