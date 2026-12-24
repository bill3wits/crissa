"""HER HELPERS (build 30, T3 + T4, CRISSA_HELPERS): a fresh chat of her own brain reads ONE whole document and brings back
facts whose quotes code finds at the cited place; several run side by side under a cap, a time limit and the heat stop.
No brain runs here: `ask` is a fake; heat is a fake reader."""
from __future__ import annotations

import json
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "modules" / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import calculate_call, connect, display_call, helpers_call, job_hold, review_ledger  # noqa: E402

MEMO = ("Offering Memorandum - Invented Plaza\n"
        "Purchase price: $9,600,000\n"
        "Net operating income (T-12): $624,000\n"
        "Occupancy: 94.5% as of November 2026\n"
        "Loan amount: $6,240,000 at 6.25% fixed, 10-year term\n")


def _xlsx(path: Path, rows: list[list]) -> None:
    wb = ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
          '<sheet name="Rent Roll" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>')
    body = []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            ref = "%s%d" % (chr(65 + c), r)
            if isinstance(v, (int, float)):
                cells.append('<c r="%s"><v>%s</v></c>' % (ref, v))
            else:
                cells.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, v))
        body.append('<row r="%d">%s</row>' % (r, "".join(cells)))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml",
                   '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheetData>%s</sheetData></worksheet>' % "".join(body))


@pytest.fixture()
def docs(tmp_path, monkeypatch):
    d = tmp_path / "documents"
    d.mkdir()
    (d / "memo.txt").write_text(MEMO, encoding="utf-8")
    _xlsx(d / "rentroll.xlsx", [["Tenant", "Annual rent"], ["Acme Dental", 84000], ["Blue Cafe", 52500]])
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")          # the gate has its own tests below (a fake gate); never :8100 here
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(tmp_path / "no-such.json"))
    monkeypatch.delenv("CRISSA_HELPERS_MAX", raising=False)
    monkeypatch.delenv("CRISSA_FILE_SKILL", raising=False)
    helpers_call.note_asker("bau", True)
    calculate_call.note_asker("bau", True)
    review_ledger.clear()
    yield d
    helpers_call.note_asker(None, False)
    calculate_call.note_asker(None, False)
    review_ledger.clear()


def _reply(facts, calcs=None, not_found=None) -> str:
    return json.dumps({"facts": facts, "calcs": calcs or [], "not_found": not_found or []})


def test_a_guest_is_refused_and_nothing_is_read(docs):
    helpers_call.note_asker("guest", False)
    calls = []
    out = helpers_call.run(helpers_call.NAME, {"jobs": [{"document": "memo.txt", "brief": "price"}]}, roots=[docs],
                           ask=lambda m: calls.append(m) or "{}")
    assert out.startswith("ask_helpers works only for the person who is identified here")
    assert calls == []
    assert review_ledger.snapshot()["reads"] == []


def test_switch_off_offers_nothing_and_refuses(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_HELPERS", "0")
    assert helpers_call.tools() == [] and not helpers_call.handles(helpers_call.NAME)
    r = helpers_call.run_helpers([{"document": "memo.txt", "brief": "price"}], roots=[docs], ask=lambda m: "{}")
    assert not r["ok"] and "switched off" in r["page"]


def test_one_helper_keeps_only_facts_code_finds_at_their_place(docs):
    seen = []

    def ask(msgs):
        seen.append(msgs)
        return _reply([
            {"fact": "Purchase price", "figure": "$9,600,000", "place": "line 2", "quote": "Purchase price: $9,600,000"},
            {"fact": "NOI", "figure": "$624,000", "place": "line 9", "quote": "Net operating income (T-12): $624,000"},   # no line 9
            {"fact": "Occupancy", "figure": "96%", "place": "line 4", "quote": "Occupancy: 94.5% as of November 2026"},   # wrong figure
            {"fact": "Loan rate", "figure": "6.25%", "place": "line 5", "quote": "at 7.00% fixed"},                     # words not there
        ], not_found=["seller"])

    r = helpers_call.run_helper("price, NOI, occupancy, loan", "memo.txt", tools=("read_document",), roots=[docs], ask=ask,
                                user=True)
    assert r["ok"], r
    assert [(f["fact"], f["place"]) for f in r["facts"]] == [("Purchase price", "line 2"), ("NOI", "line 3")]
    assert r["facts"][0]["file"] == "memo.txt" and "placed_by_code" not in r["facts"][0]
    assert r["facts"][1]["placed_by_code"] is True                  # cited 'line 9' (not there): code found its real line
    assert len(r["unverified"]) == 2
    assert r["not_found"] == ["seller"]
    sys_msg, user_msg = seen[0][0]["content"], seen[0][1]["content"]
    assert "JSON object" in sys_msg and "calcs" not in sys_msg              # no calculate asked: no calcs line
    assert "DOCUMENT: memo.txt" in user_msg and "[line 2] Purchase price: $9,600,000" in user_msg   # the whole document, by place


def test_a_cell_is_cited_and_checked(docs):
    r = helpers_call.run_helper("annual rents", "rentroll.xlsx", roots=[docs], user=True, ask=lambda m: _reply([
        {"fact": "Acme Dental annual rent", "figure": "84,000", "place": "Rent Roll!B2", "quote": "84000"},
        {"fact": "Blue Cafe annual rent", "figure": "52,500", "place": "Rent Roll!B2", "quote": "52500"},    # wrong cell
    ]))
    assert [f["place"] for f in r["facts"]] == ["Rent Roll!B2", "Rent Roll!B3"]
    assert r["facts"][1]["placed_by_code"] is True                  # cited at B2 (wrong): the cite is the cell code found it in
    assert r["unverified"] == []
    r2 = helpers_call.run_helper("rents", "rentroll.xlsx", roots=[docs], user=True, ask=lambda m: _reply([
        {"fact": "Blue Cafe annual rent", "figure": "53,500", "place": "Rent Roll!B3", "quote": "53500"}]))   # in no cell
    assert r2["facts"] == [] and len(r2["unverified"]) == 1


def test_only_read_document_and_calculate_are_allowed(docs):
    r = helpers_call.run_helper("x", "memo.txt", tools=("read_document", "write_file"), roots=[docs], user=True,
                                ask=lambda m: pytest.fail("no brain call"))
    assert not r["ok"] and r["error"].startswith("refused: a helper uses only read_document, calculate")


def test_a_file_outside_the_documents_folder_is_refused(docs, tmp_path):
    (tmp_path / "secret.txt").write_text("Purchase price: $1", encoding="utf-8")
    r = helpers_call.run_helper("price", str(tmp_path / "secret.txt"), roots=[docs], user=True,
                                ask=lambda m: pytest.fail("no brain call"))
    assert not r["ok"] and r["error"].startswith("Refused")
    assert review_ledger.snapshot()["reads"] == []


def test_a_remote_brain_is_refused(monkeypatch):
    monkeypatch.setattr(connect, "endpoint", lambda p="crissa", cfg=None: {"url": "https://api.example.com/v1/chat/completions"})
    with pytest.raises(RuntimeError, match="this machine's own brain"):
        helpers_call.brain_endpoint()
    monkeypatch.setattr(connect, "endpoint", lambda p="crissa", cfg=None: {"url": "http://127.0.0.1:8000/v1/chat/completions",
                                                                      "model": "ops"})
    assert helpers_call.brain_endpoint() == ("http://127.0.0.1:8000/v1/chat/completions", "ops")


def test_the_read_and_the_calculations_are_noted_for_the_judge(docs):
    def ask(msgs):
        assert "calcs" in msgs[0]["content"]
        return _reply([{"fact": "NOI", "figure": "$624,000", "place": "line 3", "quote": "Net operating income (T-12): $624,000"}],
                      calcs=[{"label": "going-in cap rate", "action": "cap_rate", "args": {"noi": 624000, "value": 9600000}},
                             {"label": "bad", "action": "shell", "args": {}}])
    r = helpers_call.run_helper("NOI and cap rate", "memo.txt", tools=("read_document", "calculate"), roots=[docs], ask=ask,
                                user=True)
    assert r["calcs"][0]["label"] == "going-in cap rate" and "6.5" in r["calcs"][0]["result"]   # the calculator's own line
    assert r["calcs"][1]["result"].startswith("not run: unknown action")
    snap = review_ledger.snapshot()
    assert [Path(e["path"]).name for e in snap["reads"]] == ["memo.txt"]
    assert len(snap["calcs"]) == 1 and snap["calcs"][0]["args"]["action"] == "cap_rate"


def test_a_big_document_is_read_in_parts_and_says_when_cut(docs):
    (docs / "big.txt").write_text("\n".join("Line %d rent $%d,000" % (i, i) for i in range(1, 400)), encoding="utf-8")
    cfg = helpers_call.config()
    cfg.update(max_chars_per_part=2000, max_parts=3)
    parts = []
    r = helpers_call.run_helper("rents", "big.txt", roots=[docs], cfg=cfg, user=True,
                                ask=lambda m: parts.append(m) or _reply([], not_found=["x"]))
    assert len(parts) == 3 and r["parts"] == 3 and r["cut"] is True
    assert all(len(m[1]["content"]) < 2000 + 400 for m in parts)


def test_side_by_side_never_more_than_the_cap_and_every_job_reported(docs, monkeypatch):
    monkeypatch.setenv("CRISSA_HELPERS_MAX", "2")
    live = {"n": 0, "max": 0}
    lock = threading.Lock()

    def ask(msgs):
        with lock:
            live["n"] += 1
            live["max"] = max(live["max"], live["n"])
        time.sleep(0.15)
        with lock:
            live["n"] -= 1
        return _reply([{"fact": "Purchase price", "figure": "$9,600,000", "place": "line 2", "quote": "Purchase price: $9,600,000"}])

    jobs = [{"document": "memo.txt", "brief": "price %d" % i} for i in range(4)]
    r = helpers_call.run_helpers(jobs, roots=[docs], ask=ask, heat=lambda: {"cpu": 60.0, "half": 62.0, "card": 50.0}, user=True)
    assert live["max"] == 2
    assert len(r["results"]) == 4 and all(x["ok"] for x in r["results"])
    assert r["page"].startswith("HELPERS: 4 document(s), 4 completed.")
    assert "Purchase price = $9,600,000 [memo.txt, line 2]" in r["page"]


def test_the_heat_stop_starts_nothing_over_a_line(docs):
    slept = []
    cfg = helpers_call.config()
    cfg["heat_wait_s"] = 20
    r = helpers_call.run_helpers([{"document": "memo.txt", "brief": "price"}, {"document": "rentroll.xlsx", "brief": "rents"}],
                                 roots=[docs], cfg=cfg, ask=lambda m: pytest.fail("no helper may start hot"),
                                 heat=lambda: {"cpu": 86.0, "half": 80.0, "card": 60.0}, sleep=slept.append, user=True)
    assert slept == [10, 10]
    assert len(r["held"]) == 2 and "held for heat: processor 86 C (line 85 C)" in r["held"][0]["why"]
    assert "NOT STARTED" in r["page"]


def test_the_heat_stop_waits_then_starts_when_it_cools(docs):
    temps = iter([88.0, 80.0, 70.0, 70.0])
    r = helpers_call.run_helpers([{"document": "memo.txt", "brief": "price"}], roots=[docs], user=True,
                                 heat=lambda: {"card": next(temps)}, sleep=lambda s: None,
                                 ask=lambda m: _reply([], not_found=["price"]))
    assert r["held"] == [] and len(r["results"]) == 1


def test_config_never_goes_past_four_at_once(tmp_path, monkeypatch):
    p = tmp_path / "h.json"
    p.write_text(json.dumps({"helpers_max": 9, "helpers_hard_max": 99, "heat": {"cpu": 80}}), encoding="utf-8")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(p))
    monkeypatch.delenv("CRISSA_HELPERS_MAX", raising=False)
    c = helpers_call.config()
    assert c["helpers_max"] == 4 and c["heat"]["cpu"] == 80.0 and c["heat"]["card"] == 90.0
    monkeypatch.setenv("CRISSA_HELPERS_MAX", "0")
    assert helpers_call.config()["helpers_max"] == 1


def test_the_kit_ships_its_settings_with_three_at_once_from_the_bench():
    c = json.loads((ROOT / "config" / "crissa-helpers.json").read_text(encoding="utf-8"))
    assert "helpers_max" not in c and c["heat"] == {"cpu": 85, "half": 90, "card": 90}     # ONE number: the job queue's
    assert helpers_call.DEFAULTS["helpers_max"] == 3 and helpers_call.DEFAULTS["helpers_hard_max"] == 4
    pk = (ROOT / "config" / "crissa-packages.json").read_text(encoding="utf-8")
    for f in ("modules/ear/crissa_bridge/helpers_call.py", "modules/tools/ask_helpers/tool.json", "config/crissa-helpers.json"):
        assert '"%s"' % f in pk


def test_the_manifest_is_office_safe_and_a_document_job_keeps_its_rounds():
    import tool_gate as g
    m = json.loads((ROOT / "modules" / "tools" / "ask_helpers" / "tool.json").read_text(encoding="utf-8"))
    p = m["permissions"]
    assert m["switch"] == {"env": "CRISSA_HELPERS", "default": "off"}
    assert not p["calls_out"] and not p["writes_local"] and p["opens_document"]
    assert p["office"] == g.derive_office(p) == "allowed"
    assert "ask_helpers" in job_hold.JOB_TOOLS


def test_the_dispatcher_opens_each_document_under_the_privacy_rules(docs, monkeypatch):
    opened = []
    monkeypatch.setattr(display_call.privacy_calls, "note_open", lambda name, args: opened.append((name, args.get("path"))))
    monkeypatch.setattr(display_call.privacy_calls, "on", lambda: False)
    monkeypatch.setattr(helpers_call, "run", lambda name, args, **k: "HELPERS: page")
    args = {"jobs": [{"document": "memo.txt", "brief": "a"}, {"document": "rentroll.xlsx", "brief": "b"}]}
    calls = type("C", (), {"done": lambda self: [{"id": "c1", "name": "ask_helpers", "args": json.dumps(args)}]})()
    out = display_call.run(calls, "")
    assert out[0]["result"] == "HELPERS: page"
    assert opened == [("read_document", "memo.txt"), ("read_document", "rentroll.xlsx")]


class FakeGate:
    def __init__(self, outcome="passed"):
        self.calls, self.outcome = [], outcome

    def admit(self, lane=None, label="", **k):
        self.calls.append((lane, label))
        return type("A", (), {"outcome": self.outcome})()


def test_every_helper_chat_asks_her_priority_gate_first(docs):
    g = FakeGate()
    order = []
    g_admit = g.admit
    g.admit = lambda **k: order.append("gate") or g_admit(**k)
    r = helpers_call.run_helpers([{"document": "memo.txt", "brief": "price"}, {"document": "rentroll.xlsx", "brief": "rents"}],
                                 roots=[docs], user=True, gate=g, heat=lambda: {},
                                 ask=lambda m: order.append("chat") or _reply([], not_found=["x"]))
    assert sorted(lane for lane, _l in g.calls) == ["other", "other"]
    assert sorted(lbl for _lane, lbl in g.calls) == ["helper:memo.txt:1", "helper:rentroll.xlsx:1"]
    assert order.count("gate") == 2 and order.index("gate") < order.index("chat")
    assert all("waited_s" in x for x in r["results"])


def test_a_chat_let_through_by_the_wait_cap_is_noted(docs):
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, gate=FakeGate("cap"),
                                ask=lambda m: _reply([], not_found=["price"]))
    assert r["notes"] == ["part 1 started after the longest wait for her pause"]


def test_the_gate_is_on_by_default_and_off_only_by_its_switch(monkeypatch):
    monkeypatch.delenv("CRISSA_HELPERS_FACE_FIRST", raising=False)
    assert helpers_call.face_first_on()
    g = helpers_call.default_gate(helpers_call.config())
    assert g is not None and g.enabled is True and g.max_wait_s == 600.0
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    assert helpers_call.default_gate(helpers_call.config()) is None


def test_a_spreadsheet_quote_may_span_the_cells_row_but_the_figure_is_the_cited_cell(docs):
    _xlsx(docs / "t12.xlsx", [["Line", "Amount", "Note"], ["Total_Operating_Expenses", 268000, "32.65% of EGI"]])
    r = helpers_call.run_helper("opex", "t12.xlsx", tools=("read_document",), roots=[docs], user=True, ask=lambda m: _reply([
        {"fact": "Total operating expenses", "figure": "$268,000", "place": "Rent Roll!B2",
         "quote": "Total Operating Expenses 268,000"},
        {"fact": "Opex share", "figure": "32.65%", "place": "Rent Roll!B2", "quote": "Total Operating Expenses 268,000"},
        {"fact": "Opex ratio", "figure": "33.1%", "place": "Rent Roll!C2", "quote": "Total Operating Expenses 268,000"},
    ]))
    assert [(f["fact"], f["place"]) for f in r["facts"]] == [("Total operating expenses", "Rent Roll!B2"), ("Opex share", "Rent Roll!C2")]
    assert r["facts"][1]["placed_by_code"] is True                  # 32.65% is in C2 of the quoted row, so C2 is the cite
    assert len(r["unverified"]) == 1                                 # 33.1% is in no cell


def test_a_misnamed_place_is_found_by_code_and_marked(docs):
    r = helpers_call.run_helper("price", "memo.txt", tools=("read_document",), roots=[docs], user=True, ask=lambda m: _reply([
        {"fact": "Purchase price", "figure": "$9,600,000", "place": "memo", "quote": "Purchase price: $9,600,000"},
        {"fact": "Seller", "figure": "", "place": "memo", "quote": "Seller: Invented Holdings LLC"},
    ]))
    assert r["facts"] == [{"fact": "Purchase price", "figure": "$9,600,000", "file": "memo.txt", "place": "line 2",
                           "quote": "Purchase price: $9,600,000", "placed_by_code": True}]
    assert "the quote is in no place of it" in r["unverified"][0]["why"]


def test_quote_in_reads_spaces_commas_and_underscores_but_nothing_looser():
    q = helpers_call.quote_in
    assert q("Total Operating Expenses 268,000", "Total_Operating_Expenses 268000 32.65% of EGI")
    assert q("Occupancy: 94.5%", "Occupancy:     94.5%   as of Nov")
    assert not q("Occupancy: 95.4%", "Occupancy: 94.5%")
    assert not q("Total Revenue 268,000", "Total_Operating_Expenses 268000")
    assert not q("", "anything")


class FakeQueue:
    def __init__(self, cap=3):
        self.kinds, self.gated, self.cap = {}, [], cap

    def register_kind(self, kind, fn, **k):
        self.kinds[kind] = dict(k, fn=fn)

    def gate_wait(self, label="job"):
        self.gated.append(label)

    def helpers_max(self):
        return self.cap


def test_the_job_queue_gets_one_kind_one_step_and_every_chat_waits_on_its_gate(docs, monkeypatch):
    q = FakeQueue()
    assert helpers_call.register_on(q) is True
    k = q.kinds["helpers"]
    assert k["uses_brain"] is True and k["label"] == "Helpers read the documents"
    args = {"briefs": [{"document": str(docs / "memo.txt"), "brief": "price"}, {"document": str(docs / "rentroll.xlsx"), "brief": "rents"}]}
    assert k["default_steps"](args) == ["Helpers read memo.txt, rentroll.xlsx"]
    seen = {}

    def fake(items, **kw):
        seen.update(items=items, **kw)
        kw["gate"].admit(lane="other", label="helper:memo.txt:1")
        return {"ok": True, "results": [{"ok": True, "facts": [{}, {}]}, {"ok": False, "facts": []}], "held": [], "page": "P" * 4000}
    monkeypatch.setattr(helpers_call, "run_helpers", fake)
    helpers_call.note_asker("guest", False)                       # whoever speaks now: the job was filed by the User
    out = k["fn"]({"args": args}, 0, "Helpers read memo.txt, rentroll.xlsx")
    assert seen["user"] is True and [i["brief"] for i in seen["items"]] == ["price", "rents"]
    assert q.gated == ["helper:memo.txt:1"]                       # the queue's own gate, not a second one
    assert len(out["result"]) <= helpers_call.JOB_RESULT_CHARS and out["result"].endswith("gives its whole sheet ...]")
    assert out["line"] == "The helpers finished: they went through 1 of 2 documents, and 2 facts checked against their pages."
    assert k["fn"]({"args": {}}, 0, "x")["line"] == "The helpers had no documents to read."


def test_a_refusing_queue_is_reported(monkeypatch):
    class Bad:
        def register_kind(self, *a, **k):
            raise ValueError("no")
    assert helpers_call.register_on(Bad()) is False


def test_the_cap_is_the_job_queues_number_when_the_queue_is_there(monkeypatch, tmp_path):
    import types
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(tmp_path / "none.json"))
    monkeypatch.delenv("CRISSA_HELPERS_MAX", raising=False)
    fake = types.ModuleType("crissa_bridge.job_queue")
    fake.helpers_max = lambda: 2
    monkeypatch.setitem(sys.modules, "crissa_bridge.job_queue", fake)
    import crissa_bridge
    monkeypatch.setattr(crissa_bridge, "job_queue", fake, raising=False)
    assert helpers_call.config()["helpers_max"] == 2
