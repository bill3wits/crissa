"""THE PEG IS THE ONLY READ OF HER HEAD for new code (house-rails-opus 2026-11-16; the User: "Cant we create an indellible object for any
method to use? This can make the obvious indellible so i dont have to keep track of 100 things in my head"). A ratchet: today's private reads
are the migration list in tests/peg_reads_baseline.json; a count may only fall. The shared tilt pin reads nothing but lib/pose_peg."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "tests" / "peg_reads_baseline.json").read_text(encoding="utf-8"))


def test_no_new_private_reads_of_her_head():
    grew = []
    for f, counts in BASE["counts"].items():
        s = (ROOT / f).read_text(encoding="utf-8")
        for k, pat in BASE["patterns"].items():
            n = len([m for m in re.finditer(pat, s) if s[max(0, m.start() - 2):m.start()] not in ("HP", "TP")])   # a PEG record's own fields are not a private read
            if n > counts.get(k, 0):
                grew.append("%s: %s %d > %d" % (f, k, n, counts.get(k, 0)))
    assert not grew, "a landing / row read of her head outside lib/pose_peg (use the peg): " + "; ".join(grew)


def test_the_shared_tilt_pin_reads_only_the_peg():
    src = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
    i = src.index("    def _jaw_fill_field_build(")
    body = src[i:src.index("\n    def ", i + 10)]
    assert "_PG.peg(" in body
    for pat in BASE["patterns"].values():
        # allowed: a PEG record's own fields (HP[...] / TP[...]) and the tile's crop offset (its own head record: placement, not a pose read)
        hits = [m.group(0) for m in re.finditer(pat, body)
                if m.group(0) not in ("unpack_head(", ".head(") and body[max(0, m.start() - 2):m.start()] not in ("HP", "TP")]
        assert not hits, hits
