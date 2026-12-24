"""b30 12-21 (filmed take: 'show me the checked file'): after a finished fill job the work page is open (the buffer is 'opened'); the
brain shows the checked file as an artifact; the wrap-up step the bridge then posts must NOT take the sheet back to the work page.
The fake player mirrors the conductor's /v1/work-step handler on the REAL step buffer (new_job clears it; only a buffer that is not
'opened' opens /work). No port, no display."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crissa_work_steps as zws  # noqa: E402
from crissa_bridge import display_call, local_docs  # noqa: E402

URL = "http://127.0.0.1:8223/v1/display-tool"


class Player:
    def __init__(self):
        self.sheet, self.posts = "", []

    def __call__(self, url, body):
        self.posts.append((url.rsplit("/", 1)[-1], body))
        if url.endswith("/v1/work-step"):
            if body.get("new_job"):
                zws.BUF.new_job()
            seq = zws.BUF.add(body.get("step"))
            if not zws.BUF.opened:
                zws.BUF.opened, self.sheet = True, "work"
            return {"ok": True, "seq": seq}
        a = body.get("arguments") or {}
        if a.get("what") == "page" and str(a.get("url", "")).endswith("/work"):
            self.sheet = "work"
        elif a.get("what") in ("artifact", "document"):
            self.sheet = "artifact:" + str(a.get("title") or "")
        return {"ok": True, "result": "shown: %s in the sheet on the right of the screen." % a.get("title", "page")}


@pytest.fixture()
def player(monkeypatch):
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1")
    monkeypatch.delenv("CRISSA_WRAPUP_KEEPS_SHOWN_PAGE", raising=False)
    local_docs.note_asker("bau", True)
    zws.BUF.clear() if hasattr(zws.BUF, "clear") else zws.BUF.new_job()
    zws.BUF.opened = False
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    return Player()


def _artifact_call():
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "a1", "function": {"name": "display", "arguments": json.dumps(
        {"what": "artifact", "title": "Underwriting Summary - CHECKED (Pacific Palms)",
         "html": "<html><body><h1>Underwriting Summary</h1></body></html>"})}}])
    return c


def test_artifact_after_a_finished_job_stays_on_the_sheet_and_the_wrapup_is_only_recorded(player):
    p = player
    p("http://x/v1/work-step", {"step": {"stage": "note", "title": "job", "payload": {"message": "a finished fill"}}})
    assert zws.BUF.opened and p.sheet == "work"            # the job's work page is up
    display_call._WOS.update(armed=True, new_job=False, sent=1)   # a turn that read a document: armed, but not a new job
    display_call.run(_artifact_call(), URL, post=p)
    kinds = [k for k, _ in p.posts]
    assert "work-step" in kinds[1:], "the wrap-up step was posted: %s" % kinds
    assert any(s["stage"] == "display" for s in zws.BUF.since(0)), "...and recorded in the buffer"
    assert p.sheet.startswith("artifact:Underwriting Summary - CHECKED"), "the sheet ends on the page the User asked to see: %r" % p.sheet


def test_a_new_job_in_the_turn_still_opens_the_work_page(player):
    """Guard: a fill the User asked for opens its work page (0b10a92d8 is untouched)."""
    p = player
    p("http://x/v1/work-step", {"step": {"stage": "note", "title": "old", "payload": {}}})
    p.sheet = "artifact:x"
    p("http://x/v1/work-step", {"new_job": True, "step": {"stage": "note", "title": "new job", "payload": {}}})
    assert p.sheet == "work"
