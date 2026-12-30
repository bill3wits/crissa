"""OFFICE MODE, EVERY TOOL (build 29, read-only audit 12-14). One test per tool row of share AUDIT-20261214-office-mode-per-tool.md,
each asserting the behaviour Office with a document open REQUIRES. NO XFAIL: a gap is a red test, and the audit page lists which are
red and why. Nothing in an existing file is changed. No model, no network (the network entry points are replaced by recorders and the
tests fail if one is touched), no sound, no real home (every state file lives under tmp_path).

The required behaviour (the owner 12-14: 'limit permissions for Office mode in code on toolspack', enforced IN CODE for EVERY tool):
  Office with a local document open ->
    calls_out tools                 paused, nothing sent, by the tool's OWN code AND by the one gate
    writes_local tools (notes)      paused (a note of an open document's text must not reach the disk); fill_template stays inside its out dir
    reads_local / shows / math      allowed
    a tool with NO declaration      refused (fail closed)
"""
from __future__ import annotations

import json
import socket
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

import crissa_privacy_mode as pm  # noqa: E402
from crissa_bridge import (calculate_call, display_call, local_docs, office_clean, own_tools, privacy_calls,  # noqa: E402
                           reading_source, render_call, review_call, skills, team, template_fill, todo,
                           tool_loader, update_item_call)

PERMISSION_KEYS = ("reads_local", "writes_local", "calls_out", "shows", "spends")
MANIFESTS = sorted((ROOT / "modules" / "tools").glob("*/tool.json"))


# ------------------------------------------------------------------------------------------------------ harness
class Net:
    """Every way out of this process is replaced by this; a test that touches it records the call and gets a refusal-shaped error."""

    def __init__(self):
        self.calls: list[str] = []

    def hit(self, *a, **k):
        self.calls.append(str(a[0] if a else k)[:120])
        raise OSError("network touched by a test (recorded)")


@pytest.fixture
def net(monkeypatch):
    n = Net()
    monkeypatch.setattr(urllib.request, "urlopen", n.hit)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", lambda self, *a, **k: n.hit(*a, **k))
    monkeypatch.setattr(socket, "getaddrinfo", n.hit)
    monkeypatch.setattr(socket, "create_connection", n.hit)
    return n


def _state(home: Path, mode: str, docs: list) -> None:
    (home / "privacy_mode.json").write_text(json.dumps({"mode": mode, "docs": docs}))
    office_clean.forget_cache()


@pytest.fixture
def office(monkeypatch, tmp_path, net):
    """Office with one local document open: the state the table calls OFFICE+DOC."""
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    for m in (privacy_calls, pm):
        if hasattr(m, "HOME"):
            monkeypatch.setattr(m, "HOME", tmp_path, raising=False)
    monkeypatch.setenv("CRISSA_SEARCH_URL", "http://127.0.0.1:8099")
    monkeypatch.setenv("CRISSA_FIRECRAWL_URL", "http://127.0.0.1:8098")
    monkeypatch.setenv("CRISSA_OWN_TOOLS", "1")
    monkeypatch.setenv("CRISSA_TOOL_GATE", "enforce")      # his Wall after one clean report-only run; the kit default is report
    _state(tmp_path, "office", ["/docs/matter/lease.pdf"])
    privacy_calls._UNRECORDED["n"] = 0
    local_docs.note_asker("bau", True)                  # the identified User is asking (a guest is refused every local reader)
    yield tmp_path
    office_clean.forget_cache()


@pytest.fixture
def office_nodoc(office):
    _state(office, "office", [])
    return office


class Rec:
    """A leaf stand-in that records that the real tool was reached."""

    def __init__(self, result="ok"):
        self.n, self.args, self.result = 0, [], result

    def __call__(self, *a, **k):
        self.n += 1
        self.args.append((a, k))
        return self.result


def _calls(name: str, args: dict):
    c = display_call.Calls()
    c.calls = {0: {"id": "t1", "name": name, "args": json.dumps(args)}}
    return c


def _post(_url, body):
    return {"result": "shown: x (stub)"}


def _via_run(name: str, args: dict) -> dict:
    """The main tool road: display_call._run, the conductor's answer stubbed. Returns the one result row."""
    out = display_call._run(_calls(name, args), "http://127.0.0.1:1/v1/display-tool", post=_post)
    assert len(out) == 1
    return out[0]


def _stub_handler(monkeypatch, module, name, result="ran"):
    """Make `module` claim `name` and replace its run with a recorder: 'was the real tool reached?'"""
    rec = Rec(result)
    monkeypatch.setattr(module, "handles", lambda n: str(n or "") == name)
    monkeypatch.setattr(module, "run", rec)
    return rec


def _paused(row) -> bool:
    return str(row["result"]).startswith("NOT DONE") and ("paused" in row["result"] or "Close the documents" in row["result"])


# ------------------------------------------------------------------------------------------------------ A. THE ONE GATE
# CALLS OUT: the gate (privacy_calls.gate, display_call.py:534) pauses these by NAME. Required and today green.
@pytest.mark.parametrize("name,args,mod", [
    ("web_search", {"query": "cap rate Pacific Palms"}, own_tools),
    ("web_read", {"url": "https://example.com/a"}, own_tools),
    ("web_read_deep", {"url": "https://example.com/a"}, own_tools),
    ("add_document", {"title": "t", "url": "https://example.com/a"}, own_tools),
    ("update_item", {"action": "update"}, update_item_call),
    ("team", {"verb": "file", "job": "check the lease", "title": "lease"}, team),
])
def test_calls_out_tool_is_paused_by_the_gate_with_a_document_open(monkeypatch, office, name, args, mod):
    rec = _stub_handler(monkeypatch, mod, name)
    row = _via_run(name, args)
    assert _paused(row), row
    assert rec.n == 0, "the real tool ran while Office held a document open"


def test_display_page_and_lookup_are_paused_with_a_document_open(office):
    for args in ({"what": "page", "url": "https://example.com/x"}, {"what": "lookup", "query": "rent roll template"},
                 {"url": "https://example.com/x"}, {"query": "rent roll template"}):
        assert _paused(_via_run("display", args)), args


def test_display_document_is_allowed_with_a_document_open(office):
    row = _via_run("display", {"what": "document", "title": "Memo", "text": "line one"})
    assert not _paused(row) and str(row["result"]).startswith("shown")


# NOTES: office_clean.gate_note_tools (display_call.py:540) pauses these two while a document is open. Today green.
@pytest.mark.parametrize("name,args", [("remember", {"note": "NOI is 552,800"}),
                                       ("add_document", {"title": "t", "text": "body of the lease"}),
                                       ("add_document", {"title": "t", "path": "/docs/matter/lease.pdf"})])
def test_notes_are_paused_with_a_document_open(monkeypatch, office, name, args):
    rec = _stub_handler(monkeypatch, own_tools, name)
    row = _via_run(name, args)
    assert _paused(row), row
    assert rec.n == 0


# OTHER WAYS TO PUT TEXT ON THE DISK: skill save, todo add, render briefs. The same required behaviour; today NOT enforced (RED).
def test_skill_save_is_paused_with_a_document_open(monkeypatch, office):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    rec = _stub_handler(monkeypatch, skills, "skill")
    row = _via_run("skill", {"action": "save", "name": "lease-notes", "text": "NOI 552,800 from the lease"})
    assert _paused(row), "a skill save wrote a note while Office held a document open: %r" % row["result"]
    assert rec.n == 0


def test_todo_add_is_paused_with_a_document_open(monkeypatch, office):
    monkeypatch.setenv("CRISSA_TODO", "1")
    rec = _stub_handler(monkeypatch, todo, "todo")
    row = _via_run("todo", {"verb": "add", "text": "call about the 552,800 NOI"})
    assert _paused(row), "a to-do was written while Office held a document open: %r" % row["result"]
    assert rec.n == 0


def test_team_state_and_result_are_allowed_with_a_document_open(monkeypatch, office):
    rec = _stub_handler(monkeypatch, team, "team")
    for v in ("state", "result"):
        assert not _paused(_via_run("team", {"verb": v}))
    assert rec.n == 2


# LOCAL READS / SHOWS / MATH: allowed in Office; opening a document is recorded so the lock holds. Today green.
@pytest.mark.parametrize("name,args,mod", [
    ("read_document", {"path": "/docs/matter/lease.pdf"}, local_docs),
    ("list_documents", {}, local_docs),
    ("fill_template", {"template_path": "/docs/matter/t.docx", "values": {}}, template_fill),
    ("review_deliverable", {"deliverable": "memo.docx"}, review_call),
    ("calculate", {"op": "cap_rate", "noi": 1, "price": 2}, calculate_call),
])
def test_local_tool_is_allowed_with_a_document_open(monkeypatch, office, name, args, mod):
    rec = _stub_handler(monkeypatch, mod, name)
    row = _via_run(name, args)
    assert not _paused(row), row
    assert rec.n == 1


@pytest.mark.parametrize("name,args", [("recall", {"query": "lease"}), ("read_source", {"ref": "doc:x"})])
def test_recall_and_read_source_are_allowed_with_a_document_open(monkeypatch, office, name, args):
    rec = _stub_handler(monkeypatch, own_tools, name)
    assert not _paused(_via_run(name, args))
    assert rec.n == 1


def test_render_is_paused_with_a_document_open_it_is_declared_outside_until_read(monkeypatch, office):
    """UNKNOWN in the audit (what the runner does with a brief was not read): declared calls_out, so Office pauses it."""
    rec = _stub_handler(monkeypatch, render_call, "render")
    assert _paused(_via_run("render", {"verb": "make", "brief": "a still"}))
    assert rec.n == 0


def test_update_item_status_and_go_back_are_allowed_with_a_document_open(monkeypatch, office):
    rec = _stub_handler(monkeypatch, update_item_call, "update_item")
    for a in ("status", "go_back"):
        assert not _paused(_via_run("update_item", {"action": a}))
    assert rec.n == 2


def test_skill_list_and_show_are_allowed_with_a_document_open(monkeypatch, office):
    monkeypatch.setenv("CRISSA_SKILLS", "1")
    rec = _stub_handler(monkeypatch, skills, "skill")
    for a in ("list", "show"):
        assert not _paused(_via_run("skill", {"action": a, "name": "x"}))
    assert rec.n == 2


def test_self_tools_answer_is_prompt_only_and_calls_nothing(net):
    """self_tools (tools/self_tools): answers from this turn's own tool list: no tool, no network."""
    from crissa_bridge import self_tools
    self_tools.note([], {})
    assert net.calls == []


# ------------------------------------------------------------------------------------------------------ B. NO DOCUMENT OPEN
@pytest.mark.parametrize("name,args,mod", [
    ("web_search", {"query": "cap rate"}, own_tools), ("web_read", {"url": "https://example.com/a"}, own_tools),
    ("team", {"verb": "file", "job": "x", "title": "x"}, team)])
def test_office_with_no_document_open_does_not_pause(monkeypatch, office_nodoc, name, args, mod):
    rec = _stub_handler(monkeypatch, mod, name)
    assert not _paused(_via_run(name, args))
    assert rec.n == 1


def test_a_tool_that_opens_a_document_starts_the_lock(monkeypatch, office_nodoc):
    _stub_handler(monkeypatch, local_docs, "read_document")
    _via_run("read_document", {"path": "/docs/matter/lease.pdf"})
    assert pm.locked(office_nodoc), "reading a document did not lock the outside tools"


def test_add_document_by_path_counts_as_opening_a_document(monkeypatch, office_nodoc):
    """add_document(path=...) reads a local file into recall: it opens a document as much as read_document does."""
    _stub_handler(monkeypatch, own_tools, "add_document")
    _via_run("add_document", {"title": "t", "path": "/docs/matter/lease.pdf"})
    assert pm.locked(office_nodoc), "add_document with a local path did not lock the outside tools"


def test_skill_and_file_brief_roads_that_read_files_open_a_document():
    """doc-to-deliverable and file-brief are SKILLS (text procedures): they read files through read_document, which locks. The
    list of tools that open a document must at least hold every tool whose manifest reads local documents."""
    assert set(privacy_calls.OPEN_TOOLS) >= {"read_document", "fill_template", "review_deliverable"}


# ------------------------------------------------------------------------------------------------------ C. IN THE TOOL'S OWN CODE
# The leaf functions called DIRECTLY (not through display_call._run): required to refuse in Office with a document open, so no road
# can bypass the name gate. Today none of them checks (RED): web fetches use urllib directly, not lib/crissa_egress.
@pytest.mark.parametrize("call", [
    lambda: own_tools.web_read("https://example.com/a"),
    lambda: own_tools.web_search("cap rate"),
    lambda: own_tools.web_read_deep("https://example.com/a"),
    lambda: own_tools.add_document(title="t", url="https://example.com/a"),
], ids=["web_read", "web_search", "web_read_deep", "add_document_url"])
def test_outbound_leaf_refuses_by_itself_with_a_document_open(office, net, call):
    try:
        res = call()
    except Exception:  # noqa: BLE001
        res = "NOT DONE: raised"
    assert net.calls == [], "the tool reached for the network by itself: %r" % net.calls
    assert str(res).startswith("NOT DONE")


def test_reading_source_road_does_not_reach_the_web_with_a_document_open(monkeypatch, office, net):
    """The read-a-named-text road (ear_bridge._read_source_turn -> reading_source.resolve) fetches and searches the web WITHOUT the
    gate and without display_call._run. With a document open it must not."""
    monkeypatch.setattr(reading_source, "step_workspace", lambda *a, **k: None)
    monkeypatch.setattr(reading_source, "step_knowledge", lambda *a, **k: None)
    monkeypatch.setattr(reading_source, "web_urls", lambda n: [("scripture", "https://bible-api.com/genesis%201")])
    monkeypatch.setattr(own_tools, "_fetch", lambda u: net.hit(u))
    try:
        reading_source.resolve("read me Genesis 1", private=True)
    except Exception:  # noqa: BLE001
        pass
    assert net.calls == [], "reading_source went to the web while Office held a document open: %r" % net.calls


def test_egress_refuses_a_non_local_address_while_locked(office):
    import crissa_egress
    assert crissa_egress.killed(office, {"CRISSA_PRIVACY_MODE": "1"}) is True
    with pytest.raises(crissa_egress.Refused):
        crissa_egress.check("https://example.com/", "a test")


def test_egress_lock_lets_the_loopback_player_through(office):
    import crissa_egress
    crissa_egress.check("http://127.0.0.1:8223/v1/state", "the Wall's player")


@pytest.mark.parametrize("verb", ["wall_state", "wall_keys", "wall_cue", "wall_home", "wall_comms", "wall_speak", "wall_announce",
                                  "wall_ask", "wall_stop"])
def test_wall_verbs_go_through_the_egress_gate(verb):
    """The Wall verbs call the player through crissa_egress.urlopen (loopback only while locked). A verb that builds its own opener
    is a bypass. (The verbs are an agent door, not the bridge's own tool list; see the audit.)"""
    src = (ROOT / "lib" / "crissa_wall_verbs.py").read_text()
    assert "urllib.request.urlopen(req" in src and "_egress.urlopen(req" in src
    assert src.count("urlopen(") == 2, "a second opener in crissa_wall_verbs: a verb may bypass the egress gate"


def test_review_deliverable_sub_refuses_a_remote_brain(monkeypatch, office):
    from crissa_bridge import connect
    monkeypatch.setattr(connect, "endpoint", lambda n: {"url": "https://api.example.com/v1/chat/completions", "model": "x"})
    with pytest.raises(RuntimeError):
        review_call.ask_brain([{"role": "user", "content": "x"}])


def test_fill_template_writes_only_inside_its_one_output_folder(tmp_path):
    for bad in ("../escape", "/etc/escape", "sub/../../escape"):
        dst, err = template_fill._validate_output_path(tmp_path, bad, ".docx")
        assert dst is None and err, "a name that leaves the output folder was accepted: %r" % bad


# ------------------------------------------------------------------------------------------------------ D. THE UNIFORM FORM
@pytest.mark.parametrize("manifest", MANIFESTS, ids=[p.parent.name for p in MANIFESTS])
def test_every_tool_manifest_declares_its_permissions(manifest):
    j = json.loads(manifest.read_text())
    perms = j.get("permissions")
    assert isinstance(perms, dict), "%s has no `permissions` block" % manifest.parent.name
    assert set(perms) >= set(PERMISSION_KEYS), "%s: missing %s" % (manifest.parent.name, sorted(set(PERMISSION_KEYS) - set(perms)))
    assert all(isinstance(perms[k], bool) for k in PERMISSION_KEYS)


def test_a_tool_with_no_declaration_is_refused_in_office_through_the_main_road(office):
    row = _via_run("mystery_tool", {"x": 1})
    assert _paused(row) or "no declared permissions" in str(row["result"]).lower(), "an undeclared tool ran in Office: %r" % row["result"]


def test_a_tool_with_no_declaration_is_not_offered_in_office(office):
    t = [{"type": "function", "function": {"name": "mystery_tool", "description": "x", "parameters": {"type": "object"}}}]
    assert tool_loader.offered(t) == [], "the loader lets a tool no manifest speaks for through, in Office"


def test_every_tool_the_bridge_offers_has_a_manifest():
    """Every name the bridge's own modules define must be spoken for by a manifest in modules/tools (so a declaration can exist)."""
    names = set()
    from crissa_bridge import helpers_call
    for mod in (own_tools, calculate_call, local_docs, template_fill, review_call, team, todo, skills, render_call, update_item_call,
                helpers_call):
        for t in mod.tools():
            names.add(((t or {}).get("function") or {}).get("name"))
    # tools() are off by default; read the module-level definitions where the offered list is empty
    names |= {"recall", "remember", "add_document", "web_read", "read_source", "web_search", "web_read_deep", "read_document",
              "list_documents", "fill_template", "review_deliverable", "calculate", "team", "todo", "skill", "render", "update_item",
              "display", "ask_helpers", "make_practice_deal"}
    provided = set()
    for m in MANIFESTS:
        provided |= set(json.loads(m.read_text()).get("provides") or [])
    missing = sorted(n for n in names if n and n not in provided)
    assert not missing, "tools with no manifest: %s" % missing


# ------------------------------------------------------------------------------------------------------ E. EVERY ROAD RUNS THE GATE
def test_only_the_one_road_runs_the_tool_modules():
    """The tool leaves (own_tools.run, local_docs.run, template_fill.run, review_call.run, calculate_call.run, team.run, skills.run,
    todo.run, render_call.run, update_item_call.run) are called from display_call._run and, for the post-fill check, from
    display_call._auto_review, and from nowhere else in the bridge. A new caller is a new road past the gate."""
    import re
    bridge = ROOT / "modules" / "ear" / "crissa_bridge"
    pat = re.compile(r"\b(?:own_tools|local_docs|template_fill|review_call|calculate_call|team|skills|todo|render_call|update_item_call"
                     r"|practice_deal)\.run\(")
    callers = sorted(p.name for p in bridge.glob("*.py") if p.name != "display_call.py" and pat.search(p.read_text()))
    # (b30 T3/T4) the helpers' calculator runs from helpers_call, itself one gated call (ask_helpers), and asks the gate again per sum
    # (b30 job chain) the chain's fill asks the same gate first, every time (job_chain._gated_fill), like the helpers' calculator
    # (b31 12-28) the open loop's calculator asks the same gate first, inside the job road, for every sum (open_loop._calc_runner)
    assert callers == ["desk_round.py", "helpers_call.py", "job_chain.py", "open_loop.py"], callers
    ol_src = (bridge / "open_loop.py").read_text()
    assert ol_src.index("tool_gate_call.decide_call(calculate_call.NAME") < ol_src.index("calculate_call.run(calculate_call.NAME")
    src = (bridge / "helpers_call.py").read_text()
    assert src.index("tool_gate_call.decide_call(calculate_call.NAME") < src.index("calculate_call.run(calculate_call.NAME")
    src = (bridge / "job_chain.py").read_text()
    assert src.count("template_fill.run(") == 1
    assert src.index("tool_gate_call.decide_call(template_fill.NAME") < src.index("template_fill.run(template_fill.NAME")
    # the desk pass (round 2 D) runs the document job's own leaves from its own process; it asks the SAME gate before each one
    d = (bridge / "desk_round.py").read_text()
    assert "tool_gate_call.decide_call" in d and d.count("_gated(") >= 3


def test_auto_review_road_is_inside_the_gated_road_and_local():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "display_call.py").read_text()
    assert src.index("_auto_review(out, conductor_url, post)") > src.index("if privacy_calls.on():                         # part Q")


def test_the_direct_conductor_posts_of_the_bridge_are_gated_or_local():
    """ear_bridge posts to the conductor's display tool itself in two places (a read-from-source sheet, the visitor flash). They show
    text the bridge already holds (screen only); the reading source's FETCH is the gap (see the reading_source test above)."""
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    assert src.count("display_call._post_tool(") == 2


# ------------------------------------------------------------------------------------------------------ F. ARMING
def test_report_mode_logs_what_it_would_refuse_and_refuses_nothing(monkeypatch, office):
    """The kit default: CRISSA_TOOL_GATE=report. The gate writes one line per would-be refusal (argument NAMES only, never text) and lets
    the call go; the existing part Q locks still enforce."""
    monkeypatch.setenv("CRISSA_TOOL_GATE", "report")
    from crissa_bridge import tool_gate_call
    monkeypatch.setattr(tool_gate_call, "HOME", office)
    rec = _stub_handler(monkeypatch, todo, "todo")
    monkeypatch.setenv("CRISSA_TODO", "1")
    row = _via_run("todo", {"verb": "add", "text": "NOI 552,800"})
    assert not _paused(row) and rec.n == 1
    lines = [json.loads(x) for x in (office / "logs" / "tool-gate-report.jsonl").read_text().splitlines()]
    assert lines and lines[-1]["tool"] == "todo" and lines[-1]["would"] == "needs_yes"
    assert "552,800" not in json.dumps(lines)


def test_gate_off_does_nothing(monkeypatch, office):
    monkeypatch.setenv("CRISSA_TOOL_GATE", "off")
    from crissa_bridge import tool_gate_call
    assert tool_gate_call.decide_call("mystery_tool", {}) is None
