"""Build 31 (2026-12-24), the Office lock FAILS CLOSED (audit 12-23, finding 8). Before: lib/crissa_egress._privacy_locked and
lib/crissa_privacy_mode.locked_fast answered "not locked" on any error, and every reader took a state file that could not be read
as Home. Now, with CRISSA_PRIVACY_MODE on, the lock is held in every branch where Office could be in force and the answer cannot be
had: a state file that is there but cannot be read; a module that cannot be loaded or raises while the state file is there and
does not plainly say Home. A person in Home keeps the network in every case: no state file, or a state file that says home, with
or without the module. Kill: CRISSA_OFFICE_FAIL_CLOSED=0 (as before).
Temp homes only; the copy buffer is always a stub; no network, no port."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
import crissa_egress as E  # noqa: E402
import crissa_privacy_mode as P  # noqa: E402

ON = {"CRISSA_PRIVACY_MODE": "1"}
OLD = {"CRISSA_PRIVACY_MODE": "1", "CRISSA_OFFICE_FAIL_CLOSED": "0"}
OUTSIDE = "https://example.com/page"


@pytest.fixture(autouse=True)
def stubs(monkeypatch, tmp_path):
    monkeypatch.setattr(P, "clear_copy_buffer", lambda *a, **k: "stub")
    for k in ("CRISSA_PRIVACY_MODE", "CRISSA_SEARCH_KILL", "CRISSA_AGENT_URL", "CRISSA_AGENT_PRESET", "CRISSA_OFFICE_FAIL_CLOSED"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    P._CACHE.clear()


def _state(home: Path, text) -> Path:
    p = home / "privacy_mode.json"
    p.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
    P._CACHE.clear()
    return p


# ---- the person in Home keeps the network
def test_no_state_file_is_home_and_nothing_is_locked(tmp_path):
    assert P.mode(tmp_path, ON) == "home" and P.documents_open(tmp_path, ON) == []
    assert P.locked(tmp_path, ON) is False and P.locked_fast(tmp_path, ON) is False
    assert E.killed(tmp_path, ON) is False and P.may_send("a web search", "x", tmp_path, ON) == (True, "")


def test_a_state_file_that_says_home_is_not_locked_even_with_documents_open(tmp_path):
    _state(tmp_path, {"mode": "home", "docs": ["/x/deal.pdf"]})
    assert P.locked(tmp_path, ON) is False and P.locked_fast(tmp_path, ON) is False and E.killed(tmp_path, ON) is False


# ---- a state file that is there and cannot be read: Office could be in force
@pytest.mark.parametrize("text", ["{not json", "", "[1, 2]", '"office"', "\x00\x01\x02"])
def test_a_state_file_that_cannot_be_parsed_holds_the_lock(tmp_path, text):
    _state(tmp_path, text)
    assert P.locked_fast(tmp_path, ON) is True
    assert P.locked(tmp_path, ON) is True
    assert P.mode(tmp_path, ON) == "office" and P.documents_open(tmp_path, ON)
    assert P.may_send("a web search", "x", tmp_path, ON) == (False, P.PAUSED)
    assert E.killed(tmp_path, ON) is True


def test_a_state_file_that_cannot_be_opened_holds_the_lock(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads every file")
    p = _state(tmp_path, {"mode": "home", "docs": []})
    p.chmod(0)
    try:
        assert P.locked_fast(tmp_path, ON) is True and P.locked(tmp_path, ON) is True and E.killed(tmp_path, ON) is True
    finally:
        p.chmod(0o600)


def test_the_egress_gate_refuses_an_outside_address_and_lets_this_machine_through(tmp_path, monkeypatch):
    _state(tmp_path, "{not json")
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    assert E.allowed(OUTSIDE, tmp_path) is False
    assert E.allowed("http://127.0.0.1:8223/v1/x", tmp_path) is True
    with pytest.raises(E.Refused):
        E.check(OUTSIDE, "a test", tmp_path)
    assert E.may_reach(OUTSIDE, "a test", home=tmp_path)[0] is False


def test_the_cache_follows_a_repaired_file(tmp_path):
    _state(tmp_path, "{not json")
    assert P.locked_fast(tmp_path, ON) is True
    _state(tmp_path, {"mode": "home", "docs": []})
    assert P.locked_fast(tmp_path, ON) is False


# ---- no writer turns "cannot be read" into Home
def test_a_document_opened_on_an_unreadable_state_keeps_office_on_record(tmp_path):
    _state(tmp_path, "{not json")
    P.note_doc_opened("/x/deal.pdf", tmp_path, ON)
    P._CACHE.clear()
    d = json.loads((tmp_path / "privacy_mode.json").read_text())
    assert d["mode"] == "office" and "/x/deal.pdf" in d["docs"]
    assert P.locked(tmp_path, ON) is True and P.locked_fast(tmp_path, ON) is True


def test_a_turn_fence_or_a_matter_written_on_an_unreadable_state_keeps_the_lock(tmp_path):
    _state(tmp_path, "{not json")
    P.fence_set(tmp_path, ON)
    P.fence_clear(tmp_path, ON)
    P.matter_set("/x/matter", "panel", tmp_path, ON)
    P._CACHE.clear()
    assert json.loads((tmp_path / "privacy_mode.json").read_text())["mode"] == "office"
    assert P.locked(tmp_path, ON) is True and P.locked_fast(tmp_path, ON) is True


def test_the_users_close_repairs_the_file_as_office_with_nothing_open(tmp_path):
    _state(tmp_path, "{not json")
    r = P.close_documents(tmp_path, ON)
    P._CACHE.clear()
    assert r["mode"] == "office" and r["closed"]
    d = json.loads((tmp_path / "privacy_mode.json").read_text())
    assert d["mode"] == "office" and d["docs"] == []
    assert P.locked(tmp_path, ON) is False and P.locked_fast(tmp_path, ON) is False     # lifted by the User's own act; still Office


def test_the_panels_choice_of_home_is_the_way_back(tmp_path):
    _state(tmp_path, "{not json")
    ok, why = P.set_mode("home", "panel", tmp_path, ON)
    P._CACHE.clear()
    assert ok, why
    assert P.mode(tmp_path, ON) == "home" and P.locked(tmp_path, ON) is False and E.killed(tmp_path, ON) is False


# ---- the module is not there, or will not load, or raises
def _lane(tmp: Path, privacy: str) -> Path:
    """A pack's own copy of the egress module: `privacy` = 'none' (no module beside it), 'broken' (one that will not load)."""
    d = tmp / ("lane-" + privacy)
    d.mkdir()
    for f in ("crissa_egress.py", "crissa_net.py", "crissa_home.py"):
        shutil.copy(ROOT / "lib" / f, d / f)
    if privacy == "broken":
        (d / "crissa_privacy_mode.py").write_text("def broken(:\n", encoding="utf-8")
    return d


def _killed(d: Path, home: Path, **env) -> str:
    code = "import sys; sys.path.insert(0, %r); import crissa_egress as e; print(e.killed(home=__import__('pathlib').Path(%r)))" % (
        str(d), str(home))
    e = {k: v for k, v in os.environ.items() if not k.startswith(("CRISSA_", "CRISSA_"))}
    e.update(env)
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, env=e, timeout=60, cwd=str(d.parent))
    return r.stdout.strip() or r.stderr.strip()[-300:]


@pytest.mark.parametrize("privacy", ["none", "broken"])
def test_without_a_working_module_a_person_in_home_keeps_the_network(tmp_path, privacy):
    home = tmp_path / "home"
    home.mkdir()
    d = _lane(tmp_path, privacy)
    assert _killed(d, home, **ON) == "False"                                   # no state file: nobody ever chose Office
    (home / "privacy_mode.json").write_text(json.dumps({"mode": "home", "docs": ["/x/deal.pdf"]}))
    assert _killed(d, home, **ON) == "False"                                   # the file plainly says Home
    (home / "privacy_mode.json").write_text(json.dumps({"mode": "office", "docs": []}))
    assert _killed(d, home, **ON) == "False"                                   # Office with nothing open: no lock, as with the module


@pytest.mark.parametrize("privacy", ["none", "broken"])
def test_without_a_working_module_office_on_record_holds_the_lock(tmp_path, privacy):
    home = tmp_path / "home"
    home.mkdir()
    d = _lane(tmp_path, privacy)
    (home / "privacy_mode.json").write_text(json.dumps({"mode": "office", "docs": ["/x/deal.pdf"]}))
    assert _killed(d, home, **ON) == "True"
    assert _killed(d, home) == "False"                                         # the privacy switch off: nothing is read
    (home / "privacy_mode.json").write_text("{not json")
    assert _killed(d, home, **ON) == "True"                                    # there, and cannot be read
    assert _killed(d, home, **OLD) == "False"                                  # the kill switch: as before


def test_a_module_that_raises_falls_back_to_the_state_file(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("cannot answer")
    monkeypatch.setattr(P, "locked_fast", boom)
    assert E.killed(tmp_path, ON) is False                                     # no state file: Home
    _state(tmp_path, {"mode": "home", "docs": ["/x/deal.pdf"]})
    assert E.killed(tmp_path, ON) is False
    _state(tmp_path, {"mode": "office", "docs": ["/x/deal.pdf"]})
    assert E.killed(tmp_path, ON) is True
    assert E.killed(tmp_path, OLD) is False


# ---- the kill switch
def test_the_kill_switch_gives_the_old_answers(tmp_path):
    _state(tmp_path, "{not json")
    assert P.locked_fast(tmp_path, OLD) is False and P.locked(tmp_path, OLD) is False
    assert P.mode(tmp_path, OLD) == "home" and P.documents_open(tmp_path, OLD) == []
    assert E.killed(tmp_path, OLD) is False


def test_the_privacy_switch_off_reads_nothing(tmp_path):
    _state(tmp_path, "{not json")
    assert P.locked_fast(tmp_path, {}) is False and P.mode(tmp_path, {}) == "home" and E.killed(tmp_path, {}) is False


# ---- the bridge's side reads the same answer
def test_the_bridges_gate_and_its_leaves_pause_on_an_unreadable_state(tmp_path, monkeypatch):
    from crissa_bridge import own_tools, privacy_calls as PC, tool_gate_call as TC
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setattr(PC, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_SEARCH_URL", "http://searx.office.example:8080")
    PC._UNRECORDED["n"] = 0
    _state(tmp_path, "{not json")
    assert TC.state() == ("office", True, False)
    assert str(TC.leaf_refusal("web_read")).startswith("NOT DONE")
    assert str(own_tools._permit("web_search")).startswith("NOT DONE")
    assert str(PC.gate("web_search", {"query": "rates"})).startswith("NOT DONE")
    _state(tmp_path, {"mode": "home", "docs": []})
    assert TC.state() == ("home", False, True) and TC.leaf_refusal("web_read") is None
    assert PC.gate("web_search", {"query": "rates"}) is None


def test_the_switch_ships_on():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    flat = json.dumps(d)
    assert '"CRISSA_OFFICE_FAIL_CLOSED": "1"' in flat
