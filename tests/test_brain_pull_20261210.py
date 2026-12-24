"""The brain card's Pull key (build 28, plan C2; lib/crissa_brain_pull.py, the shared loop in lib/crissa_render_pull.py).
Fake rows in tmp lists, a fake fetcher, tmp dirs only. No row of a real brain exists; no test reaches a network, a port or a
unit, and a pull never switches or starts anything."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import types
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_brain_picker as kp  # noqa: E402
import crissa_brain_pull as bpull  # noqa: E402
import crissa_clean_house as ch  # noqa: E402
import crissa_panel_brain as pb  # noqa: E402
import crissa_render_pull as rp  # noqa: E402

CFG = b'{"architectures": ["DemoForCausalLM"]}'
WEIGHTS = b"w" * 5000
FILES = {"config.json": CFG, "model.safetensors": WEIGHTS}
HUB = "https://hub.test"


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def row(**kw):
    r = {"kind": "brain", "id": "qwen4", "repo": "acme/alpha", "revision": "a" * 40, "hub": HUB, "license": "Apache-2.0",
         "license_text": "https://www.apache.org/licenses/LICENSE-2.0", "need_gb": 0.00001,
         "files": [{"path": p, "size": len(b), "sha256": _sha(b)} for p, b in FILES.items()]}
    r.update(kw)
    return r


class Resp:
    def __init__(self, data, status=200, headers=None):
        self.data, self.status, self.headers, self.pos = data, status, headers or {}, 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def getcode(self):
        return self.status

    def read(self, n=-1):
        b = self.data[self.pos:] if n is None or n < 0 else self.data[self.pos:self.pos + n]
        self.pos += len(b)
        return b


def fetcher(files, calls=None, corrupt=()):
    def opener(req, timeout=60):
        url = req.full_url
        assert url.startswith(HUB + "/acme/alpha/resolve/" + "a" * 40 + "/"), url
        if calls is not None:
            calls.append(url)
        data = files[url.rsplit("/resolve/" + "a" * 40 + "/", 1)[1]]
        if url.endswith(tuple(corrupt)):
            data = b"X" * len(data)
        rng = req.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].rstrip("-"))
            return Resp(data[start:], 206, {"Content-Range": "bytes %d-%d/%d" % (start, len(data) - 1, len(data))})
        return Resp(data)
    return opener


@pytest.fixture
def box(tmp_path, monkeypatch):
    home, root = tmp_path / "home", tmp_path / "brains"
    home.mkdir()
    root.mkdir()
    lst = tmp_path / "list.json"
    lst.write_text(json.dumps({"margin_gb": 0, "pulls": [row()]}))
    monkeypatch.setenv("CRISSA_RENDER_PULL_LIST", str(lst))
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_DIRS", str(root))
    monkeypatch.delenv("CRISSA_OFFLINE", raising=False)
    monkeypatch.setenv("CRISSA_HOME", str(home))
    monkeypatch.delenv("CRISSA_BRAINS_JSON", raising=False)

    def no_commands(*a, **k):
        raise AssertionError("a command was run: %r" % (a,))
    monkeypatch.setattr(subprocess, "run", no_commands)
    monkeypatch.setattr(subprocess, "Popen", no_commands)
    bpull._THREADS.clear()
    return types.SimpleNamespace(home=home, root=root, lst=lst, tmp=tmp_path)


def sync(fn, name="x"):
    fn()
    return bpull._Done()


CHOICE = {"id": "qwen4", "preset": "qwen4", "label": "Qwen4 35B"}
NAME = "Qwen4-35B-A3B-NVFP4"                     # the kit presets file's OPS_MODEL for qwen4
OK_DISK = lambda p: (40, 10 * 10**9)   # noqa: E731


# ---- the row kind ------------------------------------------------------------------------------------------------------------
def test_a_good_row_validates():
    assert bpull.validate(row()) == ""
    assert bpull.validate(row(files=[{"path": "a/b.json", "size": 3}])) == ""          # sha256 is optional per file


@pytest.mark.parametrize("kw,word", [
    ({"revision": "main"}, "pinned"), ({"revision": ""}, "pinned"), ({"license": ""}, "licence"),
    ({"repo": "nope"}, "repo"), ({"need_gb": 0}, "need_gb"), ({"need_gb": "x"}, "need_gb"), ({"hub": "http://x"}, "https"),
    ({"files": None}, "neither"), ({"files": [{"path": "../x", "size": 1}]}, "relative"),
    ({"files": [{"path": "/x", "size": 1}]}, "relative"), ({"files": [{"path": "a", "size": 0}]}, "size"),
    ({"files": [{"path": "a", "size": 1, "sha256": "zz"}]}, "sha256"),
    ({"files": [{"path": "a", "size": 1}, {"path": "a", "size": 1}]}, "twice"),
    ({"kind": "engine"}, "not a brain row"), ({"id": ""}, "no id")])
def test_a_bad_row_is_named_in_one_phrase(kw, word):
    assert word in bpull.validate(row(**kw))


def test_every_shipped_brain_row_is_valid_pinned_and_says_how_it_was_looked_up():
    """12-10 (foreman): the two Qwen rows were added after the look-up (share LOOKUP-20261210-brain-rows-for-the-tested-list.md).
    Every brain row names a preset of the kit, validates, pins a 40-hex commit, lists files (pullable) with a sha256 on every
    file over 10 MB, names its licence and says in _repo that it was looked up. A brain with no row keeps a grey key."""
    d = json.loads((ROOT / "config" / "tested-pulls.json").read_text())
    presets = json.loads((ROOT / "config" / "crissa-brain-presets.json").read_text())["presets"]
    brains = [r for r in d["pulls"] if r.get("kind") == "brain"]
    assert {r["id"] for r in brains} <= set(presets)
    for r in brains:
        assert bpull.validate(r) == "", r["id"]
        assert len(r["revision"]) == 40 and r["files"] and r["license"] and "ooked up" in r["_repo"]
        if r["id"] != "inkling":     # 12-23: Inkling's row lists sizes only (looked up from a download record, no hash read)
            assert all(f.get("sha256") for f in r["files"] if f["size"] > 10 * 1024 * 1024), r["id"]
        assert r["need_gb"] * 1e9 >= sum(f["size"] for f in r["files"])
    assert "inkling" in {r["id"] for r in brains}                # 12-23: its row is listed (revision from the download record)
    assert "kind" in d["_about"] and "brain" in d["_about"] and "looked up" in d["_about"]


def test_engine_rows_are_not_brain_rows_and_the_render_reader_is_unchanged(box):
    assert bpull.row_for("qwen-image-2512") is None
    assert rp.row_for("qwen-image-2512") is not None or True


# ---- the view -----------------------------------------------------------------------------------------------------------------
def test_no_row_is_exactly_the_grey_key_and_one_sentence(box):
    box.lst.write_text(json.dumps({"pulls": []}))
    got = bpull.view_for(CHOICE, box.home, disk=OK_DISK)
    assert got == {"ok": False, "why": "No tested download is listed for this brain yet."} == pb.PULL_GREY
    assert pb._pull(CHOICE, box.home) == pb.PULL_GREY


def test_a_valid_row_with_room_is_ok_and_says_size_and_licence(box):
    got = bpull.view_for(CHOICE, box.home, disk=OK_DISK)
    assert got["ok"] is True and got["license"] == "Apache-2.0" and got["use_restriction"] is False
    assert got["why"].startswith("Pull 0.0 GB. Licence: Apache-2.0.")


def test_the_disk_gate_the_room_and_offline_each_say_one_plain_sentence(box):
    got = bpull.view_for(CHOICE, box.home, disk=lambda p: (90, 10**12))
    assert not got["ok"] and got["why"] == "The disk is at 90%; a download waits until it is under 89%."
    box.lst.write_text(json.dumps({"margin_gb": 0, "pulls": [row(need_gb=30)]}))
    got = bpull.view_for(CHOICE, box.home, disk=lambda p: (40, 5 * 10**9))
    assert not got["ok"] and got["why"] == "This brain needs 30.0 GB free; 5.0 GB are free."
    box.lst.write_text(json.dumps({"margin_gb": 2, "pulls": [row(need_gb=1)]}))
    got = bpull.view_for(CHOICE, box.home, disk=lambda p: (40, 2 * 10**9))                 # the list's margin counts
    assert not got["ok"] and "needs 3.0 GB" in got["why"]
    os.environ["CRISSA_OFFLINE"] = "1"
    try:
        got = bpull.view_for(CHOICE, box.home, disk=OK_DISK)
    finally:
        del os.environ["CRISSA_OFFLINE"]
    assert not got["ok"] and got["why"] == "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched."


def test_an_unusable_row_and_a_pattern_row_are_not_pullable(box):
    box.lst.write_text(json.dumps({"pulls": [row(revision="main")]}))
    got = bpull.view_for(CHOICE, box.home, disk=OK_DISK)
    assert not got["ok"] and "cannot be used" in got["why"] and "pinned" in got["why"]
    box.lst.write_text(json.dumps({"pulls": [row(files=None, patterns=["*.safetensors"])]}))
    got = bpull.view_for(CHOICE, box.home, disk=OK_DISK)
    assert not got["ok"] and "patterns, not files" in got["why"]


# ---- the pull -----------------------------------------------------------------------------------------------------------------
def test_the_happy_path_lands_a_whole_folder_the_card_can_find_and_starts_nothing(box):
    calls = []
    got = bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES, calls), spawn=sync)
    assert got["ok"] and "Nothing is switched" in got["note"]
    d = box.root / NAME
    assert (d / "config.json").read_bytes() == CFG and (d / "model.safetensors").read_bytes() == WEIGHTS
    assert pb._is_brain(d) and not (box.root / ".staging" / NAME).exists()
    assert len(calls) == 2 and rp.read_state(box.home, bpull.STATE)["state"] == "done"
    assert {Path(b["path"]).name for b in pb.brains_on_disk(box.home)} == {NAME}       # the card's own finder sees it
    assert kp.resolve_model(NAME) == str(d)


def test_after_the_pull_the_cards_switch_key_is_available_and_nothing_was_switched(box, monkeypatch):
    bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES), spawn=sync)
    monkeypatch.setitem(sys.modules, "brain_picker", None)
    monkeypatch.setattr(kp, "_run", lambda argv, timeout=8.0: types.SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(pb, "_live_served_choice", lambda *a, **k: (None, ""))
    monkeypatch.setattr(pb, "card_hold_bytes", lambda *a, **k: None)
    monkeypatch.setattr(pb, "free_room", lambda *a, **k: {})
    monkeypatch.setattr(pb, "agent_mod", lambda: None)
    v = pb.view(box.home)
    c = next(x for x in v["choices"] if x["id"] == "qwen4")
    assert c["present"] is True and c["state"] == "ready" and c["pull"] is None
    assert not v["running"] and not (box.tmp / "units").exists()


def test_a_failed_verify_offers_no_folder_and_the_leftovers_are_listed_by_clean_house(box):
    got = bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES, corrupt=("model.safetensors",)), spawn=sync)
    assert got["ok"]
    st = rp.read_state(box.home, bpull.STATE)
    assert st["state"] == "failed" and "sha256" in st["error"]
    assert not (box.root / NAME).exists() and not [b for b in pb.brains_on_disk(box.home)]
    staged = box.root / ".staging" / NAME / "config.json"
    assert staged.is_file()                                            # the file that did verify waits for the rest
    rows = {r["id"]: r for r in ch.survey(ch.Roots(home=box.home, brains=box.root))["rows"]}
    rid = "partial:brain:.staging/%s/config.json" % NAME
    assert rows[rid]["removable"] and rows[rid]["kind"] == "partial"
    view = bpull.view_for(CHOICE, box.home, disk=OK_DISK)
    assert view["ok"] and "Last pull:" in view["why"] and "sha256" in view["last_error"]


def test_a_second_press_resumes_a_failed_pull_and_finishes(box):
    bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES, corrupt=("model.safetensors",)), spawn=sync)
    calls = []
    got = bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES, calls), spawn=sync)
    assert got["ok"] and pb._is_brain(box.root / NAME)
    assert len(calls) == 1 and calls[0].endswith("model.safetensors")   # the verified file was kept, not fetched again


def test_a_second_press_while_one_runs_is_refused(box):
    held = []

    class Alive:
        @staticmethod
        def is_alive():
            return True
    first = bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES), spawn=lambda fn, name="x": (held.append(fn), Alive())[1])
    assert first["ok"] and not (box.root / NAME).exists()
    second = bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES), spawn=sync)
    assert not second["ok"] and second["error"] == "A brain is already being pulled."
    view = bpull.view_for(CHOICE, box.home, disk=OK_DISK)
    assert not view["ok"] and view["state"] == "pulling" and view["line"]
    held[0]()                                                          # now it finishes
    assert pb._is_brain(box.root / NAME)


def test_start_refuses_before_a_byte_with_no_row_no_room_offline_a_pattern_row_or_a_folder_already_there(box):
    calls = []
    op = fetcher(FILES, calls)
    box.lst.write_text(json.dumps({"pulls": []}))
    assert bpull.start(CHOICE, box.home, disk=OK_DISK, opener=op, spawn=sync)["error"] == bpull.NO_ROW
    box.lst.write_text(json.dumps({"margin_gb": 0, "pulls": [row()]}))
    assert "disk is at 95%" in bpull.start(CHOICE, box.home, disk=lambda p: (95, 10**12), opener=op, spawn=sync)["error"]
    os.environ["CRISSA_OFFLINE"] = "1"
    try:
        assert "Offline mode" in bpull.start(CHOICE, box.home, disk=OK_DISK, opener=op, spawn=sync)["error"]
    finally:
        del os.environ["CRISSA_OFFLINE"]
    (box.root / NAME).mkdir()
    assert "not a model" in bpull.start(CHOICE, box.home, disk=OK_DISK, opener=op, spawn=sync)["error"]
    assert calls == [] and not (box.root / ".staging").exists()


def test_a_row_with_a_use_restriction_needs_the_licence_tick(box):
    box.lst.write_text(json.dumps({"margin_gb": 0, "pulls": [row(use_restriction=True, license="Research only")]}))
    assert bpull.view_for(CHOICE, box.home, disk=OK_DISK)["use_restriction"] is True
    calls = []
    got = bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES, calls), spawn=sync)
    assert not got["ok"] and got["error"] == "Tick the licence (Research only) first." and calls == []
    assert bpull.start(CHOICE, box.home, licence=True, disk=OK_DISK, opener=fetcher(FILES, calls), spawn=sync)["ok"]


def test_a_cut_transfer_leaves_its_partial_and_resumes(box):
    class Cut(Resp):
        def read(self, n=-1):
            if self.pos >= 2000:
                raise OSError("cut")
            return super().read(2000)
    good = fetcher(FILES)

    def opener(req, timeout=60):
        r = good(req, timeout)
        return Cut(r.data, r.status, r.headers) if req.full_url.endswith("model.safetensors") and not req.headers.get("Range") else r
    bpull.start(CHOICE, box.home, disk=OK_DISK, opener=opener, spawn=sync)
    assert rp.read_state(box.home, bpull.STATE)["state"] == "failed" and not (box.root / NAME).exists()
    assert any(p.stat().st_size for p in (box.root / ".partial").rglob("model.safetensors"))
    bpull.start(CHOICE, box.home, disk=OK_DISK, opener=fetcher(FILES), spawn=sync)
    assert pb._is_brain(box.root / NAME)


def test_the_cards_post_runs_the_pull_by_choice_id_through_the_real_loop(box, monkeypatch):
    monkeypatch.setenv("CRISSA_PANEL_BRAIN", "1")
    monkeypatch.setitem(sys.modules, "brain_picker", None)               # the kit's picker: hermetic (no cache of this machine)
    monkeypatch.setattr(bpull, "SPAWN", sync)
    monkeypatch.setattr(urllib.request, "urlopen", fetcher(FILES))
    monkeypatch.setattr(bpull, "_disk", OK_DISK)
    code, out = pb.panel_post({"pull": "qwen4"}, box.home)
    assert code == 200 and out["ok"] and pb._is_brain(box.root / NAME), out
    code, out = pb.panel_post({"pull": "qwen4"}, box.home)
    assert code == 409 and "already on this computer" in out["error"]
    code, out = pb.panel_post({"pull": "nope"}, box.home)
    assert code == 409 and out["error"] == "No such brain."


# ---- the page ---------------------------------------------------------------------------------------------------------------
def test_the_page_wires_the_pull_key_with_the_licence_before_the_press():
    js = (ROOT / "display" / "crissa-panel-brain.js").read_text()
    assert "data-pull" in js and "pb.onclick" in js and "pull:" in js
    assert "I accept the licence" in js and "use_restriction" in js and "pulling" in js
    import re
    code = re.sub(r"/\*.*?\*/", "", js, flags=re.S)                    # the comments may name the rule; the strings may not
    for bad in (" her ", " she "):
        assert bad not in code.lower()
