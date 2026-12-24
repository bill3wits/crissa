"""The tools pack's Office gate (modules/tools/tool_gate.py), on the module alone, and the manifests' declarations. No bridge, no network."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "tools"))
import tool_gate as G  # noqa: E402

MANIFESTS = sorted((ROOT / "modules" / "tools").glob("*/tool.json"))
PERMS = G.load_manifests([ROOT / "modules" / "tools"])


def P(**k):
    base = {"reads_local": False, "writes_local": False, "calls_out": False, "calls_local_service": False, "shows": False, "spends": False}
    base.update(k)
    base["office"] = G.derive_office(base)
    return base


@pytest.mark.parametrize("manifest", MANIFESTS, ids=[p.parent.name for p in MANIFESTS])
def test_every_manifest_is_declared_well_formed_and_its_office_value_is_derived(manifest):
    p = json.loads(manifest.read_text()).get("permissions")
    assert G.valid(p) == "", (manifest.parent.name, G.valid(p))


def test_the_script_table_and_the_manifests_agree():
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "tools-manifest-permissions.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_office_values_derive_from_the_declaration():
    assert G.derive_office(P(calls_out=True)) == "paused_with_document"
    assert G.derive_office(P(writes_local=True)) == "needs_yes"
    assert G.derive_office(P(writes_local=True, writes_confined=True)) == "allowed"
    assert G.derive_office(P(spends=True)) == "needs_yes"
    assert G.derive_office(P(reads_local=True, calls_local_service=True, shows=True)) == "allowed"
    assert G.derive_office(P(calls_out=True, delegates=True)) == "allowed"


def test_home_allows_everything_even_an_undeclared_tool():
    assert G.decide("x", "home", True, "user", {}, None).action == G.ALLOW
    assert G.decide("web_read", "home", True, "user", {}, P(calls_out=True)).action == G.ALLOW


def test_an_undeclared_tool_is_refused_in_office_document_or_not():
    for doc in (True, False):
        d = G.decide("mystery", "office", doc, "user", {}, None)
        assert d.action == G.REFUSE and d.sentence.startswith("NOT DONE") and "mystery" in d.sentence
    bad = P(calls_out=True)
    bad["office"] = "allowed"                                  # a hand-typed value that does not match the declaration
    assert G.decide("mystery", "office", True, "user", {}, bad).action == G.REFUSE


def test_office_with_no_document_open_allows_a_declared_tool():
    assert G.decide("web_read", "office", False, "user", {}, P(calls_out=True)).action == G.ALLOW


def test_office_with_a_document_open_pauses_calls_out_and_needs_yes_for_writes():
    assert G.decide("web_read", "office", True, "user", {}, P(calls_out=True)).action == G.PAUSE
    assert G.decide("remember", "office", True, "user", {}, P(writes_local=True)).action == G.NEEDS_YES
    assert G.decide("fill_template", "office", True, "user", {}, P(reads_local=True, writes_local=True, writes_confined=True)).action == G.ALLOW
    assert G.decide("calculate", "office", True, "user", {}, P()).action == G.ALLOW


def test_argument_rules_pause_only_the_calls_that_go_outside():
    p = P(calls_out=True, shows=True)
    p["office_args"] = {"arg": "what", "values": ["page", "lookup"], "infer": {"url": "page", "query": "lookup"}}
    assert G.decide("display", "office", True, "user", {"what": "document"}, p).action == G.ALLOW
    assert G.decide("display", "office", True, "user", {"what": "page"}, p).action == G.PAUSE
    assert G.decide("display", "office", True, "user", {"url": "https://x"}, p).action == G.PAUSE        # inferred
    assert G.decide("display", "office", True, "user", {"query": "x"}, p).action == G.PAUSE


def test_a_guest_is_refused_a_tool_that_reads_local_files():
    assert G.decide("read_document", "office", True, "guest", {}, P(reads_local=True, opens_document=True)).action == G.REFUSE
    assert G.decide("calculate", "office", True, "guest", {}, P()).action == G.ALLOW


def test_the_sentences_are_plain_and_say_what_to_do():
    for d in (G.decide("web_read", "office", True, "user", {}, P(calls_out=True)),
              G.decide("remember", "office", True, "user", {}, P(writes_local=True)),
              G.decide("zz", "office", True, "user", {}, None)):
        assert d.sentence.startswith("NOT DONE: ") and len(d.sentence) < 260
        assert " she " not in d.sentence.lower() and " her " not in d.sentence.lower()


def test_open_tools_are_derived_from_the_manifests():
    assert set(G.opens_tools(PERMS)) == {"read_document", "fill_template", "review_deliverable", "add_document", "ask_helpers",
                                         "approve_deliverable"}   # b30: + ask_helpers; T9: + approve_deliverable (reads the CHECKED file)
    assert {"write_file", "make_folder", "append_to_file"} <= set(PERMS) and all(PERMS[n] for n in ("write_file", "make_folder", "append_to_file"))


def test_the_conservative_assumptions_are_outside():
    for n in ("render", "wall_ask", "team", "web_search", "web_read_deep"):
        assert PERMS[n]["calls_out"] is True, n


def test_gate_mode_reads_the_switch_and_defaults_to_report():
    assert G.gate_mode({}) == "report" and G.gate_mode({"CRISSA_TOOL_GATE": "enforce"}) == "enforce"
    assert G.gate_mode({"CRISSA_TOOL_GATE": "off"}) == "off" and G.gate_mode({"CRISSA_TOOL_GATE": "junk"}) == "report"


def test_a_needs_yes_sentence_names_the_places_it_is_told():
    d = G.decide("remember", "office", True, "user", {}, P(writes_local=True), where="the Share or the open matter folder")
    assert d.action == G.NEEDS_YES and "the Share or the open matter folder" in d.sentence
