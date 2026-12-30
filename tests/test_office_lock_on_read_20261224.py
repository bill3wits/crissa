"""Build 31 (2026-12-24), in Office the lock starts when local text is handed to the brain, whichever tool handed it over
(audit 12-23, finding 7). Before: the lock started only at the six tools whose manifest says `opens_document`; recall and
read_source return passages of the User's approved folders, kept documents and notes, the project tool returns the User's plans,
and none of them started it, so the web tools stayed available in the same conversation. Now the start is read from each tool's
own declaration (`reads_local`, refined by `lock_on_read`: call | own_text | never):
  call      the lock starts at the call (every declared reader, and in Office a tool nobody declared);
  own_text  the tool itself starts it when its result carries the User's own text (recall, read_source: a passage of the kit's
            own pages starts nothing);
  never     names only (list_documents: the 12-13 ruling).
Office only: Home is untouched. Kill: CRISSA_OFFICE_LOCK_ON_READ=0.
Temp homes only; the copy buffer is a stub; every tool that could reach out is replaced; no network, no port."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "lib", ROOT / "modules" / "ear", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import tool_gate as G  # noqa: E402
import crissa_privacy_mode as P  # noqa: E402
from crissa_bridge import display_call as D  # noqa: E402
from crissa_bridge import own_tools, privacy_calls as PC, tool_gate_call as TC  # noqa: E402

ON = {"CRISSA_PRIVACY_MODE": "1"}


def _hit(source, text="the lease runs to 2031 and the rent steps up three percent a year", title="lease.md", ref="files/lease.md"):
    return {"source": source, "ref": ref, "title": title, "heading": "Term", "part": 0, "parts": 2, "text": text}


@pytest.fixture
def rig(monkeypatch, tmp_path):
    """The switch on, a brain on this computer, a temp state home, the User asking, nothing reaches out."""
    monkeypatch.setattr(P, "clear_copy_buffer", lambda *a, **k: "stub")
    for m in (PC, TC):
        monkeypatch.setattr(m, "HOME", tmp_path)
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    for k in ("CRISSA_SEARCH_KILL", "CRISSA_AGENT_URL", "CRISSA_AGENT_PRESET", "CRISSA_OFFICE_LOCK_ON_READ", "CRISSA_TOOL_GATE",
              "CRISSA_OFFICE_FAIL_CLOSED", "CRISSA_RECALL_MEMORY_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_EXPORT_FRESH_FACE", "0")                # the face rule is its own test file
    (tmp_path / "agent.json").write_text(json.dumps({"url": "http://127.0.0.1:8000/v1", "preset": "local"}))
    P._CACHE.clear()
    PC._UNRECORDED["n"] = 0
    TC._CACHE.update(perms=None, mtime=None)
    went = []
    for n in ("web_search", "web_read", "web_read_deep"):
        monkeypatch.setattr(own_tools, n, lambda *a, _n=n, **k: went.append(_n) or "WENT OUT")
    monkeypatch.setenv("CRISSA_SEARCH_URL", "http://searx.office.example:8080")
    monkeypatch.setenv("CRISSA_OWN_TOOLS", "1")
    lane = {"hits": [], "read": None}

    def lane_get(path, timeout=0, opener=None):
        if path.startswith("/v1/query"):
            return {"ok": True, "hits": list(lane["hits"])}
        return lane["read"]
    monkeypatch.setattr(own_tools, "_lane_get", lane_get)
    monkeypatch.setattr(own_tools, "inventory_sheet", lambda q: "")
    from crissa_bridge import local_docs
    local_docs.note_asker("bau", True)
    return type("Rig", (), {"home": tmp_path, "went": went, "lane": lane})


def office(home):
    ok, why = P.set_mode("office", "test", home, ON)
    assert ok, why
    P._CACHE.clear()


def call(name, args):
    c = D.Calls()
    c.fold([{"index": 0, "id": "t1", "function": {"name": name, "arguments": json.dumps(args)}}])
    return D.run(c, "http://127.0.0.1:1/v1/display-tool", post=lambda u, b: {"ok": True, "result": "done"})


def locked(home):
    P._CACHE.clear()
    return P.locked(home, ON)


# ---- recall and read_source: the tool itself says when its result carried the User's own text
@pytest.mark.parametrize("source", ["files", "memory", "something-new", "acme:files"])
def test_recall_that_returns_the_users_own_text_starts_the_lock_in_office(rig, source):
    office(rig.home)
    rig.lane["hits"] = [_hit("kit", title="README.md", ref="kit/README.md"), _hit(source)]
    r = call("recall", {"query": "lease term"})
    assert "the lease runs to 2031" in r[0]["result"]
    assert locked(rig.home) and P.documents_open(rig.home, ON) == ["(recall)"]
    r = call("web_search", {"query": "lease 2031 rent steps"})
    assert r[0].get("paused") and r[0]["result"].startswith("NOT DONE") and rig.went == []


@pytest.mark.parametrize("source", ["kit", "release", "camera", "krew", "manual", "krew:docs"])
def test_recall_of_the_kits_own_pages_starts_nothing(rig, source):
    office(rig.home)
    rig.lane["hits"] = [_hit(source, text="Setup asks for a town for the weather", title="README.md", ref="x/README.md")]
    call("recall", {"query": "setup weather"})
    assert not locked(rig.home) and P.documents_open(rig.home, ON) == []
    assert call("web_search", {"query": "weather"})[0]["result"] == "WENT OUT"


def test_the_manuals_workspace_page_is_the_users_own_and_its_other_pages_are_not(rig):
    assert own_tools.own_source("manual", "manual: workspace") is True
    assert own_tools.own_source("manual", "manual: tools") is False and own_tools.own_source("manual", "manual: skills") is False
    assert own_tools.own_source("", "") is True and own_tools.own_source(None) is True        # not known = the User's own
    assert own_tools.own_kind("doc") is False and own_tools.own_kind("manual") is False
    for k in ("document", "day", "memory", "place", "anything"):
        assert own_tools.own_kind(k) is True, k


def test_recall_that_finds_nothing_starts_nothing(rig):
    office(rig.home)
    assert call("recall", {"query": "nothing like it"})[0]["result"].startswith("found nothing")
    assert not locked(rig.home)


def test_a_saved_note_in_the_answer_is_the_users_own(rig, monkeypatch):
    office(rig.home)
    mem = rig.home / "memories.jsonl"
    mem.write_text(json.dumps({"note": "the Hendricks closing moved to March"}) + "\n")
    monkeypatch.setattr(own_tools, "MEMORIES", mem)
    monkeypatch.setenv("CRISSA_RECALL_MEMORY_FILE", "1")
    rig.lane["hits"] = [_hit("kit", text="nothing of the User's here", title="README.md", ref="kit/README.md")]
    r = call("recall", {"query": "Hendricks closing"})
    assert "Hendricks closing moved" in r[0]["result"] and locked(rig.home)


def test_read_source_follows_the_same_rule(rig):
    office(rig.home)
    rig.lane["read"] = {"ok": True, "ref": "kit/README.md", "source": "kit", "part": 0, "parts": 3, "text": "how Setup works"}
    call("read_source", {"ref": "kit/README.md", "part": 0})
    assert not locked(rig.home)
    rig.lane["read"] = {"ok": True, "ref": "files/lease.md", "source": "files", "part": 0, "parts": 2, "text": "the lease runs to 2031"}
    call("read_source", {"ref": "files/lease.md", "part": 0})
    assert locked(rig.home) and P.documents_open(rig.home, ON) == ["(read_source)"]


def test_a_passage_with_no_source_named_is_taken_as_the_users_own(rig):
    office(rig.home)
    rig.lane["read"] = {"ok": True, "ref": "x", "part": 0, "parts": 1, "text": "some text"}
    call("read_source", {"ref": "x", "part": 0})
    assert locked(rig.home)


def test_the_leaf_starts_the_lock_whichever_road_called_it(rig):
    office(rig.home)
    rig.lane["hits"] = [_hit("files")]
    assert "the lease runs" in own_tools.recall("lease term")            # not through the tool road at all
    assert locked(rig.home)


def test_the_logs_keep_shape_not_text_from_the_read_on(rig):
    from crissa_bridge import office_clean
    office(rig.home)
    office_clean.forget_cache()
    assert office_clean.active(fresh=True) is False
    rig.lane["hits"] = [_hit("files")]
    call("recall", {"query": "lease term"})
    assert office_clean.active() is True


def test_the_users_close_lifts_a_lock_a_read_started(rig):
    office(rig.home)
    rig.lane["hits"] = [_hit("files")]
    call("recall", {"query": "lease term"})
    assert locked(rig.home)
    assert PC.close("the User's words")["closed"] == ["(recall)"]
    assert not locked(rig.home)
    assert call("web_search", {"query": "weather"})[0]["result"] == "WENT OUT"


# ---- Home is untouched
def test_home_records_nothing_for_these_reads(rig, monkeypatch):
    from crissa_bridge import projects
    rig.lane["hits"] = [_hit("files")]
    call("recall", {"query": "lease term"})
    monkeypatch.setattr(projects, "run", lambda name, args: "projects: none yet")
    call("project", {"verb": "list"})
    call("mystery_tool", {})
    assert P.documents_open(rig.home, ON) == [] and not (rig.home / "privacy_mode.json").exists()
    assert call("web_search", {"query": "lease"})[0]["result"] == "WENT OUT"


# ---- every other declared reader: at the call
def test_a_declared_reader_starts_the_lock_at_its_call(rig, monkeypatch):
    from crissa_bridge import projects
    office(rig.home)
    monkeypatch.setattr(projects, "run", lambda name, args: "Hendricks closing: 3 pieces open")
    assert TC.lock_on_read("project") == "call"
    r = call("project", {"verb": "open", "name": "Hendricks closing"})
    assert r[0]["result"].startswith("Hendricks closing")
    assert locked(rig.home) and P.documents_open(rig.home, ON) == ["(project)"]
    assert call("web_search", {"query": "Hendricks"})[0].get("paused") and rig.went == []


def test_list_documents_still_opens_nothing(rig, monkeypatch):
    from crissa_bridge import local_docs
    office(rig.home)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setattr(local_docs, "run", lambda name, args: "2 files: a.pdf, b.xlsx")
    assert TC.lock_on_read("list_documents") == "never"
    call("list_documents", {"folder": "documents"})
    assert not locked(rig.home)


def test_a_tool_nobody_declared_starts_the_lock_in_office(rig):
    office(rig.home)
    assert TC.lock_on_read("mystery_tool") == "call"
    call("mystery_tool", {"x": 1})
    assert locked(rig.home) and P.documents_open(rig.home, ON) == ["(mystery_tool)"]


def test_a_tool_that_reads_nothing_local_starts_nothing(rig):
    office(rig.home)
    for n in ("calculate", "web_search", "remember", "todo", "display"):
        assert TC.lock_on_read(n) == "", n
    assert call("web_search", {"query": "weather"})[0]["result"] == "WENT OUT"
    assert not locked(rig.home)


def test_the_document_tools_keep_their_own_record_with_the_path(rig):
    for n in ("read_document", "fill_template", "review_deliverable", "add_document", "ask_helpers", "approve_deliverable"):
        assert n in PC.open_tools(), n
        assert PC.note_reader(n, {"path": "/x/a.pdf"}) is False            # not twice: their own branch records the path
    assert P.documents_open(rig.home, ON) == []
    shipped = G.load_manifests([ROOT / "modules" / "tools"])
    assert set(PC.OWN_RECORD) == {n for n, p in shipped.items() if p.get("opens_document")}     # a new document tool is not skipped by accident


# ---- 12-24 (rehearsals desk-home-1 / desk-office-1): reading one of Crissa's own skill pages opens nothing, and the desk's own call
# does not start the lock that its own `do` then refuses on ("Close the open document and say do my desk again")
@pytest.mark.parametrize("mode", ["home", "office"])
def test_a_skill_read_leaves_the_documents_open_unchanged(rig, monkeypatch, mode):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    if mode == "office":
        office(rig.home)
    before = P.documents_open(rig.home, ON)
    r = call("skill", {"action": "read", "name": "desk-round"})
    assert "Desk round" in r[0]["result"] or "desk" in r[0]["result"].lower()
    for a in ({"action": "list"}, {"action": "read", "name": "no-such-skill"}):
        call("skill", a)
    assert P.documents_open(rig.home, ON) == before == []
    assert not locked(rig.home)
    assert TC.lock_on_read("skill") == ""


@pytest.mark.parametrize("mode", ["home", "office"])
def test_a_real_document_read_still_counts(rig, mode):
    if mode == "office":
        office(rig.home)
    PC.note_open("read_document", {"path": "/x/lease.pdf"})
    assert P.documents_open(rig.home, ON) == ["/x/lease.pdf"]


def test_the_desks_own_call_starts_no_lock_in_office(rig, monkeypatch):
    from crissa_bridge import desk_round
    office(rig.home)
    monkeypatch.setattr(desk_round, "run", lambda name, args, **k: "HELD: working")
    assert TC.lock_on_read("desk") == "own_text"
    for a in ({"action": "do"}, {"action": "stop"}, {"action": "nightly", "on": False}, {"action": "keep", "which": "all"}):
        call("desk", a)
    assert not locked(rig.home) and P.documents_open(rig.home, ON) == []


def test_the_desks_page_is_still_a_document_when_it_is_shown(rig, tmp_path):
    from crissa_bridge import desk_round
    office(rig.home)
    page = tmp_path / "Desk" / "Morning" / "2026-12-24.md"
    page.parent.mkdir(parents=True)
    page.write_text("1. Dana asks for a one-page brief", encoding="utf-8")
    desk_round._page_is_a_document(page, "1. Dana asks for a one-page brief")
    assert P.documents_open(rig.home, ON) == [str(page)] and locked(rig.home)


# ---- the kill switch
def test_the_kill_switch_gives_the_old_behaviour(rig, monkeypatch):
    from crissa_bridge import projects
    office(rig.home)
    monkeypatch.setenv("CRISSA_OFFICE_LOCK_ON_READ", "0")
    rig.lane["hits"] = [_hit("files")]
    call("recall", {"query": "lease term"})
    monkeypatch.setattr(projects, "run", lambda name, args: "projects: none yet")
    call("project", {"verb": "list"})
    call("mystery_tool", {})
    assert not locked(rig.home) and call("web_search", {"query": "lease"})[0]["result"] == "WENT OUT"


# ---- the declarations
def test_every_manifest_that_reads_local_says_when_the_lock_starts():
    perms = G.load_manifests([ROOT / "modules" / "tools"])
    assert perms and all(p is not None for p in perms.values()), [n for n, p in perms.items() if p is None]
    when = {n: G.lock_on_read(p) for n, p in perms.items()}
    readers = {n for n, p in perms.items() if p.get("reads_local") or p.get("opens_document")}
    assert {n for n, w in when.items() if w} == readers
    assert {n for n in readers if when[n] == "never"} == {"list_documents"}          # the 12-13 ruling: names only
    assert {n for n in readers if when[n] == "own_text"} == {"recall", "read_source", "desk", "look"}  # desk: only `show` hands text over (12-24); look: OCR paper held up records the lock itself (12-27)
    assert {"project", "impress_drive", "read_document", "fill_template"} <= {n for n in readers if when[n] == "call"}
    assert G.lock_on_read(None) == "call" and G.lock_on_read({"delegates": True, "reads_local": True}) == ""


def test_a_wrong_value_makes_the_declaration_invalid():
    p = dict(G.load_manifests([ROOT / "modules" / "tools"])["recall"])
    assert G.valid(p) == ""
    p["lock_on_read"] = "sometimes"
    assert "lock_on_read" in G.valid(p)


def test_the_table_of_record_writes_the_same_three_manifests():
    spec = importlib.util.spec_from_file_location("tmp_perm_table", ROOT / "scripts" / "tools-manifest-permissions.py")
    T = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(T)
    for n in ("recall", "read_source", "list_documents", "desk"):
        m = json.loads((ROOT / "modules" / "tools" / n / "tool.json").read_text(encoding="utf-8"))
        assert m["permissions"] == T.block(T.T[n]), n


def test_the_switch_ships_on():
    assert '"CRISSA_OFFICE_LOCK_ON_READ": "1"' in json.dumps(json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text()))
