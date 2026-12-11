"""(b28) Setup page: a tap on the room clock was lost when the section had just opened.
Cause (measured with a logging copy of the page in the acceptance walk, 1.0.27 and 1.0.28 alike): opShowNow brought the
newly opened section into view with a SMOOTH scroll started on the next animation frame. The section was already on
screen and its keys already enabled, so a first tap landing in the next 300 ms met keys that were still sliding: the press
and the release were on the clock's box, not on the hour, and no click reached the key (the next hour was then taken
as the first mark). The section is now brought into view at once, in the same step that opens it, so what is on screen
when the keys are there is where the keys stay.
Run in node on the page's own opShowNow with stand-ins for the document."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")


def _grab(name: str) -> str:
    m = re.search(r"^(?:async )?function %s\(.*?^}\n" % re.escape(name), PAGE, re.S | re.M)
    assert m, name
    return m.group(0)


HARNESS = r"""
const calls = [], frames = [];
const sec = { getBoundingClientRect: () => ({ top: 334, bottom: 913, height: 579 }),
              scrollIntoView: (o) => calls.push(o) };
global.window = { matchMedia: () => ({ matches: false }) };
global.matchMedia = window.matchMedia;
global.innerHeight = 862;
global.requestAnimationFrame = (f) => frames.push(f);
const S = { op: { now: "room" } };
const $ = (id) => (id === "op-room" ? sec : null);
%(fn)s
opShowNow("room");
const out = { sync_calls: calls.length, frames_queued: frames.length, behavior: calls[0] && calls[0].behavior };
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(subprocess.run(["which", "node"], capture_output=True).returncode != 0, reason="no node")
def test_the_opened_section_is_scrolled_into_view_at_once_and_not_smoothly():
    r = subprocess.run(["node", "-e", HARNESS % {"fn": _grab("opShowNow")}], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["sync_calls"] == 1, got           # in the same step, before any animation frame
    assert got["behavior"] == "auto", got        # never an animated scroll under the person's finger
