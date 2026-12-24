"""One reader (b30): the letter and the Reader are one page with a theme toggle, a columns toggle and the follow machinery in every shape."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "display" / "crissa-letter.html").read_text(encoding="utf-8")


def test_one_container_no_second_view():
    assert "readerWrap" not in PAGE and "rBody" not in PAGE
    assert PAGE.count('id="t"') == 1 and 'id="rMargin"' in PAGE


def test_controls_and_remembered_choice():
    for ident in ("fTheme", "fCols", "fUp", "fDown", "fBack", "fToc"):
        assert f'id="{ident}"' in PAGE
    assert "crissa.reader.theme" in PAGE and "crissa.reader.cols" in PAGE
    assert 'isReader ? "dark" : "light"' in PAGE and "isReader ? 2 : 1" in PAGE
    assert "body.cols2" in PAGE and "body.dark" in PAGE


def test_highlight_strengths_both_themes():
    assert "--curbg: rgba(70,66,60,.13)" in PAGE and "rgba(70,66,60,.22)" in PAGE
    assert "rgba(233,229,219,.10)" in PAGE and "rgba(233,229,219,.18)" in PAGE


def test_follow_runs_in_the_reader_shape():
    # a tick with an unchanged key follows in the doc AND reader modes; only the artifact skips it
    assert 'if (key === seen) { if (mode !== "html") follow(c); return; }' in PAGE
    assert "offView" in PAGE and "stride()" in PAGE


def test_plain_letter_unchanged_without_a_shape():
    assert 'const isReader = !hasHtml && c.shape === "reader";' in PAGE
    assert "(c.at || 0) + \"|\" + (c.doc_title || c.title || \"\")" in PAGE
    assert ".focus(" not in PAGE and "window.focus" not in PAGE


def test_no_she_her_in_visible_words():
    visible = re.findall(r'(?:title|aria-label)="([^"]+)"|>([^<>]+)</button>', PAGE)
    assert not re.search(r"\b(she|her|hers)\b", " ".join(a or b for a, b in visible).lower())


@pytest.mark.skipif(not shutil.which("node"), reason="node missing")
def test_script_parses(tmp_path):
    js = "\n".join(re.findall(r"<script>(.*?)</script>", PAGE, re.S))
    f = tmp_path / "p.js"
    f.write_text(js, encoding="utf-8")
    assert subprocess.run(["node", "--check", str(f)], capture_output=True).returncode == 0
