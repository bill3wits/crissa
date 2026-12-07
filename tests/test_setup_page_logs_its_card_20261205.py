"""Fault (c) fix-forward (95, 12-05): his room + hours edit "went blank screen no way out" and no log named what the
page drew. Now the Setup page reports each card it draws (on a change only) and the init server prints one line:
"[init] page drew: <card> (status, step, run)"; the next blank names its last card. CRISSA_SETUP_PAGE_LOG (default on)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_init as zi  # noqa: E402

PAGE = (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")


def test_the_server_prints_the_card_the_page_drew(capsys, monkeypatch):
    monkeypatch.delenv("CRISSA_SETUP_PAGE_LOG", raising=False)
    got = zi.apply("drew", {"card": "room/aim", "status": "running", "step": "room", "run": "abc123", "op": False})
    assert got == {"ok": True}
    assert "[init] page drew: room/aim (running, step room, run abc123)" in capsys.readouterr().out


def test_the_switch_off_prints_nothing(capsys, monkeypatch):
    monkeypatch.setenv("CRISSA_SETUP_PAGE_LOG", "0")
    zi.apply("drew", {"card": "room/aim"})
    assert "page drew" not in capsys.readouterr().out


def test_the_page_reports_on_change_from_render():
    a = PAGE.index("function render(snap)")
    body = PAGE[a:PAGE.index("function busy(snap)", a)]
    assert body.count("drewReport(") >= 2 and "function drewReport" in PAGE
