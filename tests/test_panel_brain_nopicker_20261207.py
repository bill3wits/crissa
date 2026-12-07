"""12-07 (his 'I just tried to start Thinking Machines from The CP toggle' / 'not wired I guess'): in a kit with no brain picker the keys were only faded,
a click outlined one and said nothing, and the card did not say which brain answers. Now the server says picker False + one plain line + what the
agent file's model server serves (GET only); the page greys AND disables the keys. With a picker everything is as before (no new keys).
Kill CRISSA_PANEL_BRAIN_NOPICKER=0."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_panel_brain as pb  # noqa: E402

JS = (ROOT / "display" / "crissa-panel-brain.js").read_text()


@pytest.fixture(autouse=True)
def _addr(monkeypatch):
    monkeypatch.setattr(pb, "_agent_cfg", lambda home: {"url": "http://127.0.0.1:8000/v1/chat/completions"})
    monkeypatch.setattr(pb, "_base", lambda cfg: "http://127.0.0.1:8000/v1")


def test_served_info_names_what_answers():
    got = {"/get_model_info": {"served_model_name": "ops", "model_path": "/model", "architectures": ["Qwen3_5ForConditionalGeneration"]}}
    r = pb.served_info(None, fetch=lambda u: got[u[u.index("/get_model_info"):]] if "/get_model_info" in u else {})
    assert r["ok"] and "ops" in r["line"] and "Qwen3.5" in r["line"] and r["line"].startswith("Answering now")


def test_served_info_falls_back_to_models_then_not_answering():
    r = pb.served_info(None, fetch=lambda u: {"data": [{"id": "ops"}]} if u.endswith("/models") else {})
    assert r["ok"] and "ops" in r["line"]

    def boom(u):
        raise OSError("down")
    r = pb.served_info(None, fetch=boom)
    assert not r["ok"] and r["line"] == "Not answering now."


def test_no_picker_view_carries_the_line_and_picker_false(monkeypatch):
    monkeypatch.setattr(pb, "picker", lambda: None)
    monkeypatch.setattr(pb, "served_info", lambda home=None, fetch=None: {"ok": True, "line": "Answering now: ops.", "hover": "h"})
    v = pb.view(None)
    assert v["picker"] is False and v["nopicker"] == pb.NOPICKER_LINE and v["served"]["line"].startswith("Answering now")
    assert "picker" not in pb.NOPICKER_LINE.lower() and "house" not in pb.NOPICKER_LINE.lower()


def test_the_kill_is_today(monkeypatch):
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_NOPICKER", "0")
    monkeypatch.setattr(pb, "picker", lambda: None)
    v = pb.view(None)
    assert "picker" not in v and "nopicker" not in v and "served" not in v


def test_the_page_greys_and_disables_the_keys_with_no_picker():
    assert "B.picker===false" in JS and "b.disabled=true" in JS and "cu.disabled=true" in JS
    assert re.search(r'data-nopicker', JS) and re.search(r'data-served', JS)
    assert "if(B.picker===false){ b.disabled=true" in JS and "else b.onclick=function(){ pt=c.id; draw(); }" in JS    # with a picker: as before
