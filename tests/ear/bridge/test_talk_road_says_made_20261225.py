"""12-25 (build 31, S29 talk-road round 4). Invented text; a stand-in brain, no port. Real r54 records are read when the rehearsal folder exists.
The fault (r54B1-lease-3): each spoken change named the job's own list as its template, so each new copy carried that one change only; the
3-row bound was counted per file named. With CRISSA_TALK_REFILL_ONE_ROAD on, a call that names any list of a chain is applied on the newest
road copy of that chain (the chain is read from the records' own talk_edit links); with it off nothing changes."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_talk_refill_20261225 as TR  # noqa: E402
import test_talk_road_held_20261225 as TH  # noqa: E402
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401  (the fixture)
from test_fill_fix_rows_20261224 import law  # noqa: E402,F401
from crissa_bridge import job_chain  # noqa: E402

SW = "CRISSA_TALK_REFILL_ONE_ROAD"


@pytest.fixture(autouse=True)
def _no_bulk(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")


def _stem(name):
    return re.sub(r'(?i)-(DRAFT|CHECKED)$', '', Path(str(name)).stem)


def _base(law, monkeypatch):
    TR._clean(law, monkeypatch)
    TH._check(law)
    return str(TR._latest(law)["output"])


def _say(law, base, i):
    out = TR._talk({"note_%d" % i: "Note %d by the User." % i}, template="outputs/" + base)
    TH._check(law)
    return out


def test_the_job_own_list_keeps_todays_sentence_to_the_character(law, monkeypatch):
    base = _base(law, monkeypatch)
    out = TR._talk({"note_3": "Note 3 by the User."}, template="outputs/" + base)
    assert re.search(r"The list il-\w+ was made by a job from the documents\. This call changes 1 row\(s\) on it, note_3; the other 14 rows keep the job's values\. ", out), out
    assert "is a copy of the job's list" not in out


def test_a_road_copy_named_in_a_write_says_its_record_facts(law, monkeypatch):
    base = _base(law, monkeypatch)
    _say(law, base, 3)
    out = _say(law, base, 4)                                  # redirected to the newest copy (a road copy)
    m = re.search(r"The list (\S+) is a copy of the job's list (\S+) with 1 row\(s\) changed in conversation\. This call changes 1 row\(s\) on it, note_4;", out)
    assert m, out
    assert m.group(1) != m.group(2) and m.group(2).startswith("il"), m.groups()
    assert "was made by a job from the documents" not in out, out


def test_a_road_copy_named_in_a_refusal_says_its_record_facts(law, monkeypatch):
    base = _base(law, monkeypatch)
    for i in (3, 4, 6):
        _say(law, base, i)
    out = TR._talk({"note_7": "A fourth."}, template="outputs/" + base)
    m = re.search(r"The list (\S+) is a copy of the job's list (\S+) with 3 row\(s\) changed in conversation\.", out)
    assert m and m.group(1) != m.group(2), out
    assert "was made by a job from the documents" not in out, out


def test_the_helper_and_the_road_off(law, monkeypatch):
    assert job_chain._made_say("L", {}) == "The list L was made by a job from the documents."
    assert job_chain._made_say("L2", {"talk_edit": {"from": "L", "on": "L", "rows": ["a", "b"]}}) == \
        "The list L2 is a copy of the job's list L with 2 row(s) changed in conversation."
    base = _base(law, monkeypatch)
    monkeypatch.setenv(SW, "0")
    assert job_chain.talk_refill({"template_path": "outputs/" + base, "values": {"note_3": "x"}}) is None
