"""make_practice_deal (build 30, CRISSA_PRACTICE_DEAL, default on; Home only): an INVENTED practice deal package.
No model, no network, no real home: every file lives under tmp_path."""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crissa_privacy_mode as pm  # noqa: E402
from crissa_bridge import display_call, local_docs, office_clean, practice_deal as P, privacy_calls, tool_gate_call  # noqa: E402

PDFTOTEXT = shutil.which("pdftotext")


@pytest.fixture
def net(monkeypatch):
    calls = []

    def hit(*a, **k):
        calls.append(a)
        raise OSError("network touched by a test")
    monkeypatch.setattr(urllib.request, "urlopen", hit)
    monkeypatch.setattr(socket, "create_connection", hit)
    monkeypatch.setattr(socket, "getaddrinfo", hit)
    return calls


def _mode(home: Path, mode: str, docs=()):
    (home / "privacy_mode.json").write_text(json.dumps({"mode": mode, "docs": list(docs)}))
    office_clean.forget_cache()


@pytest.fixture
def home(monkeypatch, tmp_path, net):
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.delenv("CRISSA_PRACTICE_DEAL", raising=False)
    for m in (privacy_calls, pm, P, local_docs):
        if hasattr(m, "HOME"):
            monkeypatch.setattr(m, "HOME", tmp_path, raising=False)
    _mode(tmp_path, "home")
    privacy_calls._UNRECORDED["n"] = 0
    P.note_asker("bau", True)
    yield tmp_path
    P.note_asker(None, False)
    office_clean.forget_cache()


def _docs(home: Path) -> Path:
    return home / "documents"


def _text(pdf: Path) -> str:
    if PDFTOTEXT:
        return subprocess.run([PDFTOTEXT, str(pdf), "-"], capture_output=True, text=True, timeout=30).stdout
    return pdf.read_bytes().decode("latin-1")


def test_office_refuses_and_writes_nothing(home):
    _mode(home, "office")                                  # Office, no document open: the gate would allow; the tool itself refuses
    r = P.run(P.NAME, {"name": "Harbor View"})
    assert r.startswith("NOT DONE") and "Home mode" in r
    assert P.tools() == []
    assert not _docs(home).exists() or not any(_docs(home).iterdir())
    assert not (home / "practice-deals").exists()


def test_an_unreadable_mode_refuses(home, monkeypatch):
    monkeypatch.setattr(tool_gate_call, "state", lambda: ("office", True, False))
    assert P.run(P.NAME, {"name": "X"}).startswith("NOT DONE")


def test_a_guest_is_refused(home):
    P.note_asker("guest", False)
    assert P.run(P.NAME, {"name": "Harbor View"}).startswith("NOT DONE: only the identified User")
    assert not _docs(home).exists() or not any(_docs(home).iterdir())


def test_switch_off_offers_nothing(home, monkeypatch):
    assert [t["function"]["name"] for t in P.tools()] == [P.NAME]
    monkeypatch.setenv("CRISSA_PRACTICE_DEAL", "0")
    assert P.tools() == [] and not P.handles(P.NAME)


def test_home_writes_the_package_every_file_marked_invented(home):
    r = P.run(P.NAME, {"name": "Harbor View", "units": 24})
    folder = _docs(home) / "Harbor-View-INVENTED"
    assert folder.is_dir() and "Made an INVENTED practice deal" in r
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == 4 and all("invented" in n for n in names)      # the templates live in their own folder, not in the deal's
    for pdf in folder.glob("0[13]_*.pdf"):
        t = _text(pdf)
        if PDFTOTEXT:
            pages = t.count("\f") or 1
            assert t.count(P.STAMP) >= 2 * pages - 1, pdf.name     # top and foot of every page
        assert P.STAMP in t
    xl = next(folder.glob("02_*.xlsx"))
    txt, meta = local_docs.read_xlsx(xl, sheet="Rent_Roll")
    assert meta["sheets"] == ["Rent_Roll", "T12_Statement"] and P.STAMP in txt
    assert "out of date" not in txt.lower() and "stale" not in txt.lower()      # the stored totals agree with the formulas
    import zipfile
    assert "INVENTED" in zipfile.ZipFile(xl).read("docProps/core.xml").decode()


def test_the_answer_key_is_outside_the_documents_folders(home):
    P.run(P.NAME, {"name": "Harbor View"})
    key = home / "practice-deals" / "Harbor-View-INVENTED.key.json"
    assert key.is_file() and (key.stat().st_mode & 0o777) == 0o600
    assert not list(_docs(home).rglob("*.key.json"))
    k = json.loads(key.read_text())
    assert k["gaps"] == list(P.DEFAULT_GAPS)


def test_the_chosen_gaps_are_planted_exactly(home):
    P.run(P.NAME, {"name": "Gap Test", "gaps": ["roof_warranty", "memo_overstates_occupancy", "scanned_page"]})
    folder = _docs(home) / "Gap-Test-INVENTED"
    k = json.loads((home / "practice-deals" / "Gap-Test-INVENTED.key.json").read_text())
    assert k["memo_claims"]["occupied"] == k["truth"]["occupied"] + 1
    assert k["memo_claims"]["annual_rent"] > k["truth"]["annual_rent"]
    memo = _text(next(folder.glob("01_*.pdf")))
    assert "No roof warranty was provided" in memo and "Occupied: %d of" % k["memo_claims"]["occupied"] in memo
    t12, _ = local_docs.read_xlsx(next(folder.glob("02_*.xlsx")), sheet="T12_Statement")
    assert str(int(round(k["truth"]["noi"]))) in t12.replace(",", "")
    scan = next(folder.glob("04_*.pdf"))
    if PDFTOTEXT:
        assert _text(scan).strip() == ""                    # no text layer: the scan
    # no gaps chosen: the warranty is stated and the memo agrees with the rent roll
    P.run(P.NAME, {"name": "Clean One", "gaps": []})
    k2 = json.loads((home / "practice-deals" / "Clean-One-INVENTED.key.json").read_text())
    assert k2["memo_claims"]["occupied"] == k2["truth"]["occupied"] and k2["memo_claims"]["annual_rent"] == k2["truth"]["annual_rent"]
    assert "warranty expiring" in _text(next((_docs(home) / "Clean-One-INVENTED").glob("01_*.pdf")))
    assert not list((_docs(home) / "Clean-One-INVENTED").glob("04_*"))


def test_never_over_an_existing_file(home):
    d = _docs(home) / "Harbor-View-INVENTED"
    d.mkdir(parents=True)
    (d / "01_offering_memo_harbor_view_invented.pdf").write_text("his own file")
    r = P.run(P.NAME, {"name": "Harbor View"})
    assert (d / "01_offering_memo_harbor_view_invented.pdf").read_text() == "his own file"
    assert "Harbor-View-INVENTED-2" in r and (_docs(home) / "Harbor-View-INVENTED-2").is_dir()


def test_the_one_road_asks_the_gate_first(home, monkeypatch):
    seen = []
    monkeypatch.setattr(tool_gate_call, "decide_call", lambda name, args, who="user": seen.append(name) or "NOT DONE: gate says no")
    c = display_call.Calls()
    c.calls = {0: {"id": "t1", "name": P.NAME, "args": json.dumps({"name": "Harbor View"})}}
    out = display_call._run(c, "http://127.0.0.1:1/v1/display-tool", post=lambda _u, _b: {"result": "x"})
    assert seen == [P.NAME] and out[0]["result"].startswith("NOT DONE: gate says no")
    assert not _docs(home).exists() or not any(_docs(home).iterdir())


def test_the_one_road_runs_it_in_home(home):
    c = display_call.Calls()
    c.calls = {0: {"id": "t1", "name": P.NAME, "args": json.dumps({"name": "Road Test"})}}
    out = display_call._run(c, "http://127.0.0.1:1/v1/display-tool", post=lambda _u, _b: {"result": "x"})
    assert "Made an INVENTED practice deal" in out[0]["result"] and (_docs(home) / "Road-Test-INVENTED").is_dir()


def test_a_name_cannot_leave_the_documents_folder(home):
    P.run(P.NAME, {"name": "../../etc/passwd"})
    made = [p for p in _docs(home).iterdir() if p.name != P.TEMPLATE_FOLDER]
    assert len(made) == 1 and made[0].name.endswith("-INVENTED") and "/" not in made[0].name and ".." not in made[0].name


def test_practice_deal_also_writes_two_templates_fill_template_can_run(home):
    """12-18: a fresh install had nothing to run fill_template against. The deal writes an underwriting .xlsx and an IC memo .docx."""
    from crissa_bridge import template_fill as TF
    TF.note_asker("bau", True)
    r = P.run(P.NAME, {"name": "Harbor View", "units": 12})
    tdir = _docs(home) / P.TEMPLATE_FOLDER
    assert sorted(p.name for p in tdir.iterdir()) == ["ic_memo_template_invented.docx", "underwriting_summary_template_invented.xlsx"]
    assert "Practice-templates-INVENTED/ic_memo_template_invented.docx" in r
    roots, out = [_docs(home)], home / "filled"
    out.mkdir()
    x = TF.run("fill_template", {"template_path": str(_docs(home) / P.TEMPLATE_FOLDER) + "/underwriting_summary_template_invented.xlsx", "inspect_only": True},
               roots=roots, out_dir=out)
    for _label, key in P.UW_FIELDS:
        assert key in x, (key, x)
    d = TF.run("fill_template", {"template_path": str(_docs(home) / P.TEMPLATE_FOLDER) + "/ic_memo_template_invented.docx", "inspect_only": True},
               roots=roots, out_dir=out)
    for _head, key in P.MEMO_SECTIONS:
        assert key in d, (key, d)
    vals = {k: "1,250,000" if k in ("price", "noi", "loan") else "x" for _l, k in P.UW_FIELDS}
    vals["units"] = "12"
    done = TF.run("fill_template", {"template_path": str(_docs(home) / P.TEMPLATE_FOLDER) + "/underwriting_summary_template_invented.xlsx",
                                    "values": vals, "output_name": "uw-filled.xlsx"}, roots=roots, out_dir=out)
    assert "Wrote" in done, done
    mvals = {k: "text for " + k for k in ("deal_name", "city", "memo_date", "prepared_for")}
    mvals.update({k: "text for " + k for _h, k in P.MEMO_SECTIONS})
    done = TF.run("fill_template", {"template_path": str(_docs(home) / P.TEMPLATE_FOLDER) + "/ic_memo_template_invented.docx",
                                    "values": mvals, "output_name": "memo-filled.docx"}, roots=roots, out_dir=out)
    assert "Wrote" in done, done
    # a second deal leaves the templates alone (never overwritten)
    before = (tdir / "ic_memo_template_invented.docx").read_bytes()
    P.run(P.NAME, {"name": "Second Court", "units": 8})
    assert (tdir / "ic_memo_template_invented.docx").read_bytes() == before
    TF.note_asker(None, False)
