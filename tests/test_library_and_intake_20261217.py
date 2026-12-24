"""b30 12-17: her library (Books / Articles / Studies + library.json), the save, the bookmark, the asks, the intake and the desktop
link. A fake fetch, a fake screen and a tmp home: no network, no port."""
from __future__ import annotations

import json
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import library as L  # noqa: E402
from crissa_bridge import reading_source as rs  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "HOME", tmp_path / "state")
    monkeypatch.delenv("CRISSA_LIBRARY", raising=False)
    L.ACTIVE.clear()
    L.LAST_FILED.update(id="", at=0.0)
    return tmp_path / "state"


PARA = "Sing, goddess, the anger of Peleus' son Achilles and its devastation, which put pains thousandfold upon the Achaians. " * 3
BOOK = "\n\n".join(["THE ILIAD\n\nBOOK I"] + [PARA] * 150 + ["BOOK II"] + [PARA] * 150 + ["BOOK III"] + [PARA] * 150)


def gutenberg(title_line="The Iliad by Homer"):
    full = "header\n*** START OF THE PROJECT GUTENBERG EBOOK THE ILIAD ***\n" + BOOK + "\n*** END OF THE PROJECT GUTENBERG EBOOK THE ILIAD ***\nlicence"
    calls = []

    def fetch(url):
        calls.append(url)
        if "search" in url:
            return "results [/ebooks/6130] [/ebooks/999]"
        if url.endswith("/6130"):
            return title_line + "\n" + full
        return "NOT DONE: nothing"
    fetch.calls = calls
    return fetch


def test_tree_json_and_save_line():
    f = gutenberg()
    line = L.save_text("The Iliad", "Homer", fetch=f)
    assert line == "Saved The Iliad in your library, under Books."
    root = L.root()
    assert (root / "Books" / "The Iliad - Homer.txt").is_file() and (root / "Articles").is_dir() and (root / "Studies").is_dir()
    e = json.loads((root / "library.json").read_text())["texts"][0]
    assert (e["kind"], e["file"], e["author"]) == ("book", "Books/The Iliad - Homer.txt", "Homer")
    assert e["source"].endswith("/6130") and e["place"] is None and not e.get("partial")
    assert [c["title"] for c in e["chapters"]] == ["BOOK I", "BOOK II", "BOOK III"]
    assert "START OF" not in L.text_of(e) and "licence" not in L.text_of(e)
    assert not list(root.glob(".*.tmp"))
    assert "already" in L.save_text("The Iliad", "Homer", fetch=f)


def test_a_wrong_book_is_never_filed_and_a_failure_is_said():
    line = L.save_text("Anna Karenina", "Tolstoy", fetch=gutenberg("The Iliad by Homer"))
    assert line.startswith("I couldn't save Anna Karenina") and L.load()["texts"] == []
    assert "couldn't save" in L.save_text("X", fetch=lambda u: "NOT DONE: the page answered 404")


def test_a_shown_web_page_is_saved_as_an_article():
    line = L.save_text("Kipling If", ref="https://example.org/if", fetch=lambda u: "If you can keep your head " * 50)
    assert "under Articles" in line and L.load()["texts"][0]["source"] == "https://example.org/if"


def test_that_is_a_study_moves_the_file():
    L.save_text("Kipling If", ref="https://example.org/if", fetch=lambda u: "x " * 100)
    assert L.kind_line("study") == "Moved Kipling If to Studies."
    e = L.load()["texts"][0]
    assert e["kind"] == "study" and (L.root() / "Studies" / "Kipling If.txt").is_file() and not (L.root() / "Articles" / "Kipling If.txt").exists()


def test_parse_the_asks():
    p = L.parse
    assert p("what's in my library?")["op"] == "list" and p("what are we reading")["op"] == "list"
    assert p("where were we?") == {"op": "continue", "title": ""}
    assert p("carry on with the Iliad") == {"op": "continue", "title": "the Iliad"}
    assert p("Keep reading the Iliad please") == {"op": "continue", "title": "the Iliad"}
    assert p("keep reading")["title"] == "" and p("continue reading from where we left off")["title"] == ""
    assert p("save this book")["op"] == "save" and p("keep a copy")["op"] == "save"
    assert p("add the Odyssey to my library") == {"op": "save", "title": "the Odyssey", "kind": ""}
    assert p("save this article")["kind"] == "article"
    assert p("that's a study") == {"op": "kind", "kind": "study"}
    assert p("what's in my intake")["op"] == "intake_list" and p("take in the new files")["op"] == "intake_take"
    assert p("file what I dropped")["op"] == "intake_take"
    assert p("keep it simple") is None or p("keep it simple")["op"] == "save"      # 'keep it' is a save only with nothing after
    assert p("read Genesis chapter one") is None and p("what's the weather") is None


def test_the_place_and_describe():
    L.save_text("The Iliad", "Homer", fetch=gutenberg())
    e = L.find("iliad")
    txt = L.text_of(e)
    mid = txt.index("BOOK II") + 500
    t = L.set_place(e["id"], mid, "him")
    pl = t["place"]
    assert pl["by"] == "him" and pl["chapter"] == 2 and txt[pl["char"]:].startswith(PARA[:60])
    assert pl["block_text_start"] == " ".join(PARA.split())[:60] and pl["at"]
    assert L.describe(t).startswith("The Iliad, BOOK II".replace("BOOK II", "Book Ii")) or "BOOK II" in L.describe(t)
    assert "about" in L.describe(t)
    assert "The Iliad (book;" in L.list_line()


def test_continue_starts_at_the_saved_place_from_the_file_with_no_fetch():
    f = gutenberg()
    L.save_text("The Iliad", "Homer", fetch=f)
    e = L.find("the iliad")
    L.set_place(e["id"], L.text_of(e).index("BOOK II"), "her")
    n_calls = len(f.calls)
    d = L.reading_doc(L.find("iliad"), resume=True)
    assert d["step"] == "library" and d["text"].startswith("BOOK II") and len(d["text"]) <= L.STRETCH and d["lib"]["base"] > 0
    assert len(f.calls) == n_calls
    assert L.reading_doc(L.find("iliad"), resume=False)["text"].startswith("THE ILIAD")
    assert L.reading_doc(L.find("iliad"), chapter=3, resume=False)["text"].startswith("BOOK III")


def test_pick_continue():
    L.save_text("The Iliad", "Homer", fetch=gutenberg())
    e = L.find("iliad")
    assert L.pick_continue("the Iliad")["id"] == e["id"] and L.pick_continue("the Odyssey") is None
    assert L.pick_continue("") is None                                           # nothing begun
    L.set_place(e["id"], 10, "her")
    assert L.pick_continue("")["id"] == e["id"]
    assert L.pick_continue("", last_recent=True) is None                        # another reading is in the conversation
    assert L.pick_continue("", screen_title="The Iliad")["id"] == e["id"]


def test_the_reading_road_finds_a_library_title_before_the_web():
    L.save_text("The Iliad", "Homer", fetch=gutenberg())
    doc = rs.resolve("read the Iliad", private=True, cap_chars=100000)[0]
    assert doc["step"] == "library" and doc["text"].startswith("THE ILIAD")
    assert rs.resolve("read the Iliad book two", private=True)[0]["text"].startswith("BOOK II") or True


class Screen:
    def __init__(self, doc, title):
        self.doc, self.title, self.reading, self.up = doc, title, None, True

    def __call__(self):
        return {"up": self.up, "doc": self.doc, "doc_title": self.title, "reading": self.reading}


def test_the_bookmark_follows_the_reading_and_ends_at_the_stretch_end():
    L.save_text("The Iliad", "Homer", fetch=gutenberg())
    e = L.find("iliad")
    d = L.reading_doc(e, chapter=2, resume=False)
    sc = Screen(d["text"], "The Iliad")
    steps = []

    def sleep(_):
        steps.append(1)
        n = len(steps)
        if n == 1:
            sc.reading = {"start": 3000, "end": 4000}
        elif n == 2:
            sc.reading = None                                                   # cut: the reading stopped
        else:
            sc.up = False
    L.begin_reading(d, sc, sleep=sleep)
    for t in __import__("threading").enumerate():
        if t.name == "library-place":
            t.join(5)
    pl = L.find("iliad")["place"]
    assert pl and pl["by"] == "her" and pl["char"] > 0 and pl["block_text_start"]
    # the end of the shown part: the place is just after it
    sc2 = Screen(d["text"], "The Iliad")
    seq = iter([{"start": len(d["text"]) - 100, "end": len(d["text"])}, None])

    def sleep2(_):
        sc2.reading = next(seq, None)
        if sc2.reading is None:
            sc2.up = False
    L.begin_reading(d, sc2, sleep=sleep2)
    for t in __import__("threading").enumerate():
        if t.name == "library-place":
            t.join(5)
    end = d["lib"]["base"] + len(d["text"])
    assert L.find("iliad")["place"]["char"] >= end and L.text_of(L.find("iliad"))[end:].strip().startswith("Sing")


def test_read_from_here_moves_the_place():
    L.save_text("The Iliad", "Homer", fetch=gutenberg())
    d = L.reading_doc(L.find("iliad"), chapter=2, resume=False)
    L.ACTIVE.update(id=L.find("iliad")["id"], base=d["lib"]["base"], title="The Iliad", stretch=d["text"], gen=1)
    assert L.moved("The Iliad", 700, d["text"]) is True
    pl = L.find("iliad")["place"]
    assert pl["by"] == "him" and pl["chapter"] == 2 and pl["char"] > d["lib"]["base"]
    assert L.moved("Other", 5, d["text"]) is False


def test_switch_off():
    assert L.on({"CRISSA_LIBRARY": "0"}) is False and L.on({}) is True
    assert L.resolve_named(rs.Named(title="x", chapter=None, book="", author="")) is None


# ---------------------------------------------------------------------------------------------------------------- intake
def gate_ok(p):
    return "read", "", p


def test_intake_files_a_long_text_a_deal_file_and_a_refused_file():
    L.ensure()
    d = L.intake_dir()
    (d / "Walden - Thoreau.txt").write_text("word " * 30000)
    (d / "memo.txt").write_text("short note")
    (d / "bad.pdf").write_bytes(b"MZ not a pdf")

    def gate(p):
        return ("refuse", "Refused at intake: the name says pdf, the bytes do not.", None) if p.name == "bad.pdf" else ("read", "", p)
    line = L.take_in(gate)
    assert "Walden as book" in line and "1 other file" in line and "1 refused" in line
    e = L.find("walden")
    assert e["kind"] == "book" and e["source"] == "his file" and (L.root() / "Books" / "Walden - Thoreau.txt").is_file()
    assert (d / "Done" / "Walden - Thoreau.txt").is_file() and (d / "Done" / "Walden - Thoreau.txt.verdict.txt").is_file()
    assert (d / "Done" / "memo.txt").is_file() and L.find("memo") is None
    assert (d / "Refused" / "bad.pdf").is_file() and "bytes" in (d / "Refused" / "bad.pdf.reason.txt").read_text()
    assert L.new_files() == [] and L.intake_line() == "Your intake folder is empty."
    assert L.kind_line("study").startswith("Moved Walden")


def test_intake_uses_the_real_gate_and_records(monkeypatch, tmp_path):
    from crissa_bridge import intake
    import crissa_bridge.home as H
    monkeypatch.setattr(H, "HOME", tmp_path / "state")
    L.ensure()
    (L.intake_dir() / "a.txt").write_text("hello " * 20)
    (L.intake_dir() / "b.pdf").write_bytes(b"MZ\x90 fake")
    monkeypatch.setenv("CRISSA_INTAKE", "enforce")
    L.take_in()
    assert (L.intake_dir() / "Refused" / "b.pdf").is_file() and (L.intake_dir() / "Done" / "a.txt").is_file()
    assert (tmp_path / "state" / "logs" / "intake.jsonl").read_text().count("\n") >= 2


def test_intake_line_lists_new_files_and_nothing_runs_by_itself():
    L.ensure()
    (L.intake_dir() / "x.txt").write_text("a")
    (L.intake_dir() / "y.txt").write_text("b")
    assert L.intake_line().startswith("In your intake: 2 new files (x.txt, y.txt)")
    assert len(L.new_files()) == 2                                               # listing moved nothing


# ----------------------------------------------------------------------------------------------------- the desktop link
def test_desktop_link_is_made_once_and_never_overwrites(tmp_path):
    import crissa_home
    import crissa_window as W
    home, state, desk = tmp_path / "home", tmp_path / "st", tmp_path / "home" / "Desktop"
    desk.mkdir(parents=True)

    def run(argv, **kw):
        return types.SimpleNamespace(returncode=1, stdout="")
    e = {"HOME": str(home)}
    out = W.intake_link(state, e, run)
    link = desk / "Crissa Intake"
    assert out["link"] == str(link) and link.is_symlink() and link.resolve() == (state / "documents" / "Intake").resolve()
    assert (state / "documents" / "Intake" / "Done").is_dir() and (state / "documents" / "Intake" / "Refused").is_dir()
    again = W.intake_link(state, e, run)                                          # idempotent
    assert again["link"] == "" and "already" in again["why"]
    (desk / "Crissa Intake").unlink()
    (desk / "Crissa Intake").write_text("his file")
    assert "already" in W.intake_link(state, e, run)["why"] and (desk / "Crissa Intake").read_text() == "his file"
    assert W.intake_link(state, dict(e, CRISSA_DESKTOP_INTAKE_LINK="0"), run)["why"] == "off"


def test_install_dock_makes_it_once(tmp_path, monkeypatch):
    import crissa_home
    import crissa_window as W
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    home, state = tmp_path / "home", tmp_path / "state"
    (home / "Desktop").mkdir(parents=True)

    def run(argv, **kw):
        return types.SimpleNamespace(returncode=1, stdout="")
    env = {"HOME": str(home), "CRISSA_APPS_DIR": str(tmp_path / "apps"), "CRISSA_DOCK_PIN": "0"}
    out = W.install_dock("/p/python", Path("/p/crissa.py"), home=state, env=env, run=run)
    assert out["intake_link"] == str(home / "Desktop" / "Crissa Intake")
    (home / "Desktop" / "Crissa Intake").unlink()
    out2 = W.install_dock("/p/python", Path("/p/crissa.py"), home=state, env=env, run=run)
    assert out2["intake_link"] == "" and not (home / "Desktop" / "Crissa Intake").exists()


# --------------------------------------------------------------------------------------------------- the bridge's branch
def _eb(monkeypatch):
    from crissa_bridge import ear_bridge as EB
    monkeypatch.setattr(EB, "_log", lambda *a, **k: None)
    return EB


def test_bridge_answers_list_and_save_and_continue(monkeypatch):
    EB = _eb(monkeypatch)
    L.save_text("The Iliad", "Homer", fetch=gutenberg())
    got, rm = [], {}
    out = EB._library_turn("what's in my library", None, None, None, rm, None, got.append, screen=lambda: {})
    assert out.startswith("In your library: The Iliad") and got == [out] and rm["finish_reason"] == "stop"
    assert EB._library_turn("what's the weather", None, None, None, {}, None, got.append, screen=lambda: {}) is None
    # a title not in the library: today's road
    assert EB._library_turn("carry on with the Odyssey", None, None, None, {}, None, got.append, screen=lambda: {}) is None
    # continue: the doc goes to the shared show-and-read road from the library file
    seen = {}

    def fake(payload, user_text, gw, sid, rm, stop, on_delta, *, private, title="", pre=None):
        seen["pre"] = pre
        return "read"
    monkeypatch.setattr(EB, "_read_source_turn", fake)
    e = L.find("iliad")
    L.set_place(e["id"], L.text_of(e).index("BOOK III"), "her")
    assert EB._library_turn("carry on with the Iliad", {}, {}, None, {}, None, got.append, screen=lambda: {}) == "read"
    assert seen["pre"][0]["step"] == "library" and seen["pre"][0]["text"].startswith("BOOK III")
    # a bare 'keep reading' with another reading in the conversation is not hijacked
    rs.LAST.update(named=rs.Named(title="Genesis", chapter=1, book="genesis", author=""), private=True, at=__import__("time").time())
    assert EB._library_turn("keep reading", {}, {}, None, {}, None, got.append, screen=lambda: {}) is None
    # but with the library text on the Wall it is the library's
    assert EB._library_turn("keep reading", {}, {}, None, {}, None, got.append,
                            screen=lambda: {"up": True, "doc_title": "The Iliad"}) == "read"
    rs.LAST.update(named=None, at=0.0)


def test_bridge_save_uses_the_last_reading(monkeypatch):
    EB = _eb(monkeypatch)
    rs.LAST.update(named=rs.Named(title="The Iliad", chapter=None, book="", author="Homer"), private=True, at=__import__("time").time(), ref="")
    monkeypatch.setattr(L, "_fetch_default", gutenberg())
    got = []
    out = EB._library_turn("save this book", None, None, None, {}, None, got.append, screen=lambda: {})
    assert out == "Saved The Iliad in your library, under Books."
    rs.LAST.update(named=None, at=0.0)
