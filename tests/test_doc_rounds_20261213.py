"""Part S2 (12-13, the owner's second rehearsal): a round in which only document tools ran sent the next ask with
tool_choice "none", so fill_template could never be called after the reads. The next ask keeps the tools while the round limit
allows; list_documents names the other files of a folder that held a match. No model, network or sound."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import display_call, job_hold, local_docs  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402

GW = {"url": "http://example.invalid/v1", "key": "k", "profile": "crissa"}


def _rig(monkeypatch, ran_names, *, rounds_ran=1):
    sent = []
    monkeypatch.setattr(eb, "_log", lambda e: None)
    monkeypatch.setattr(eb, "_env_http_timeout", lambda *a, **k: 0.0)
    monkeypatch.setattr(display_call, "run", lambda calls, url: [{"id": "c%d" % i, "name": n, "args": "{}", "result": "ok"} for i, n in enumerate(ran_names)])

    def fake_stream(url, payload, **kw):
        sent.append(dict(payload))
        return ""
    monkeypatch.setattr(eb, "_stream_chat_text", fake_stream)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "1")
    monkeypatch.setenv("CRISSA_CALCULATE_TOOL", "1")
    return sent


def _round(monkeypatch, names):
    sent = _rig(monkeypatch, names)
    payload = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "fill it"}],
               "tools": [{"type": "function", "function": {"name": "x"}}]}
    eb._display_round(payload, "", SimpleNamespace(calls={}), GW, None, {}, None, lambda t: None)
    return sent


@pytest.mark.parametrize("names", [["list_documents"], ["read_document", "read_document"], ["calculate"], ["fill_template"]])
def test_a_document_only_round_keeps_the_tools_for_the_next_ask(monkeypatch, names):
    sent = _round(monkeypatch, names)
    assert sent and sent[0].get("tool_choice") != "none"


def test_a_display_only_round_is_as_before(monkeypatch):
    sent = _round(monkeypatch, ["display"])
    assert sent and sent[0].get("tool_choice") == "none"


def test_the_round_limit_still_ends_the_chain(monkeypatch):
    monkeypatch.setattr(eb, "OWN_TOOL_ROUNDS", 0)
    sent = _round(monkeypatch, ["read_document"])
    assert sent and sent[0].get("tool_choice") == "none"


def test_a_doc_skill_show_counts_only_with_the_job_switch(monkeypatch):
    c = {"name": "skill", "args": '{"action":"show","name":"doc-to-deliverable"}'}
    assert job_hold.is_job_call(c) is False
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    assert job_hold.is_job_call(c) is True


# ---- list_documents: the other files of a folder that held a match ---------------------------------------------------------
def _folder(tmp):
    d = tmp / "documents"
    (d / "deal").mkdir(parents=True)
    for n in ("pacific-rent-roll.xlsx", "pacific-memo.docx", "template_underwriting_summary.xlsx", "ic_memo_template.docx"):
        (d / "deal" / n).write_text("x")
    (d / "other").mkdir()
    (d / "other" / "unrelated.docx").write_text("x")
    return d


def test_a_query_also_names_the_other_files_of_the_matching_folder(monkeypatch, tmp_path):
    d = _folder(tmp_path)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    local_docs.note_asker("bau", True)
    out = local_docs.run("list_documents", {"query": "pacific"}, roots=[d])
    assert "Also in this folder (deal): " in out
    assert "template_underwriting_summary.xlsx" in out and "ic_memo_template.docx" in out
    assert "unrelated.docx" not in out
    assert "pacific" not in [l for l in out.splitlines() if l.startswith("Also in this folder")][0]   # a match is not repeated


def test_no_query_no_sibling_line(monkeypatch, tmp_path):
    d = _folder(tmp_path)
    local_docs.note_asker("bau", True)
    assert "Also in this folder" not in local_docs.run("list_documents", {}, roots=[d])


def test_the_sibling_names_are_capped(monkeypatch, tmp_path):
    d = tmp_path / "documents"
    d.mkdir()
    (d / "pacific.pdf").write_text("x")
    for i in range(40):
        (d / f"f{i:02d}.pdf").write_text("x")
    local_docs.note_asker("bau", True)
    out = local_docs.run("list_documents", {"query": "pacific"}, roots=[d])
    line = [l for l in out.splitlines() if l.startswith("Also in this folder")][0]
    assert line.count(".pdf") == 20 and "(+20 more)" in line


def test_a_guest_gets_no_list(monkeypatch, tmp_path):
    d = _folder(tmp_path)
    local_docs.note_asker("guest", False)
    out = local_docs.run("list_documents", {"query": "pacific"}, roots=[d])
    assert "Also in this folder" not in out and "template_underwriting" not in out
