"""The Render page's Updates section (build 27; lib/crissa_render_updates.py, config/crissa-render-updates.json).

His ask 12-08: the latest of the open-source programs Render uses; when the copy on this machine is behind, a small green
mark beside the download / update button and the words that an upgrade is available. TEMP HOMES ONLY, A FAKE FETCH, NO
NETWORK: every test passes its own fetch (the suite sets CRISSA_RENDER_UPDATES=0, so a view with none reads nothing).
The only program is ComfyUI; the kit's tested pull is the newest proven pin (v0.48.1 since b28) and a press fetches nothing."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_render_page as rp  # noqa: E402
import crissa_render_runner as rr  # noqa: E402
import crissa_render_updates as ru  # noqa: E402

HTML = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
NOW = 1_800_000_000.0


class Fetch:
    def __init__(self, names=None, boom=False):
        self.names, self.boom, self.urls = names or [], boom, []

    def __call__(self, url):
        self.urls.append(url)
        if self.boom:
            raise OSError("offline")
        return [{"name": n} for n in self.names]


def _comfy(tmp_path, version="0.38.2"):
    parent = tmp_path / "their-comfy"
    (parent / "models").mkdir(parents=True)
    (parent / "main.py").write_text("raise SystemExit('never run')\n")
    (parent / "comfyui_version.py").write_text("raise SystemExit('never imported')\n__version__ = \"%s\"\n" % version)
    (tmp_path / "render").mkdir(exist_ok=True)
    (tmp_path / "render" / "render.json").write_text(json.dumps({"models": str(parent / "models")}))
    return parent


def _row(tmp_path, fetch, now=NOW):
    got = ru.rows(tmp_path, fetch=fetch, now=now)
    assert len(got) == 1 and got[0]["id"] == "comfyui"
    return got[0]


# ---- the rows ------------------------------------------------------------------------------------------------------
def test_the_config_has_one_unit_comfyui_and_the_kit_pin_is_untouched():
    u = ru.units()
    assert [(x["id"], x["title"], x["repo"], x["license"]) for x in u] == [
        ("comfyui", "ComfyUI", "https://github.com/Comfy-Org/ComfyUI", "GPL-3.0")]
    assert rr.pin()["version"] == "v0.48.1" and "comfyanonymous" in rr.pin()["repo"]


def test_behind_the_newest_tag_is_an_upgrade_with_a_mark(tmp_path):
    _comfy(tmp_path)
    f = Fetch(["v0.47.5", "v0.47.0", "v0.46.2"])
    assert _row(tmp_path, f) == {"id": "comfyui", "title": "ComfyUI", "installed": "0.38.2", "latest": "v0.47.5",
                                 "upgrade": True, "mark": True, "words": "Upgrade available",
                                 "source": "https://github.com/Comfy-Org/ComfyUI/tree/v0.47.5"}   # 12-23: the page of that tag
    assert f.urls == ["https://api.github.com/repos/Comfy-Org/ComfyUI/tags?per_page=20"]


def test_the_latest_is_the_highest_integer_tuple_not_the_text_order():
    assert ru.newest_tag([{"name": "v0.47.9"}, {"name": "v0.47.10"}, {"name": "v0.9.2"}]) == "v0.47.10"
    assert ru.newest_tag(["v0.47.9", "v0.47.10-rc1", "0.48.0", "nightly", "v0.47"]) == "v0.47.9"
    assert ru.newest_tag([]) == ""


def test_the_tag_list_with_v0_47_9_and_v0_47_10(tmp_path):
    _comfy(tmp_path)
    assert _row(tmp_path, Fetch(["v0.47.9", "v0.47.10", "v0.47.8"]))["latest"] == "v0.47.10"


def test_the_same_version_is_up_to_date_with_no_mark(tmp_path):
    _comfy(tmp_path, "0.47.5")
    r = _row(tmp_path, Fetch(["v0.47.5", "v0.47.4"]))
    assert (r["words"], r["mark"], r["upgrade"], r["installed"], r["latest"]) == ("Up to date", False, False, "0.47.5", "v0.47.5")


def test_no_comfyui_here_and_a_latest_is_not_installed_with_the_mark(tmp_path):
    r = _row(tmp_path, Fetch(["v0.47.5"]))
    assert (r["words"], r["mark"], r["upgrade"], r["installed"], r["latest"]) == ("Not installed", True, False, "", "v0.47.5")


def test_the_kit_pin_is_not_counted_as_installed(tmp_path):
    # a kit-pulled runner (v0.46.2) is not "installed" here: only a ComfyUI found on the computer is
    h = tmp_path
    (h / "render" / "runner").mkdir(parents=True)
    (h / "render" / "runner" / "state.json").write_text(json.dumps({"current": "v0.46.2"}))
    assert _row(h, Fetch(["v0.47.5"]))["installed"] == ""


def test_a_failed_read_is_latest_not_read_and_no_version_is_made_up(tmp_path):
    _comfy(tmp_path)
    r = _row(tmp_path, Fetch(boom=True))
    assert r == {"id": "comfyui", "title": "ComfyUI", "installed": "0.38.2", "latest": "", "upgrade": False,
                 "mark": False, "words": "Latest not read"}
    r = _row(tmp_path / "other", Fetch(boom=True))                 # nothing installed either: still no mark
    assert r["latest"] == "" and r["mark"] is False and r["words"] == "Latest not read"
    r = _row(tmp_path, Fetch(["nightly", "latest"]), now=NOW + 3600)   # a list with no vX.Y.Z tag is also unread
    assert r["latest"] == "" and r["mark"] is False


def test_no_switch_and_no_fetch_reads_nothing(tmp_path):
    assert ru.rows(tmp_path, env={"CRISSA_RENDER_UPDATES": "0"})[0]["words"] == "Latest not read"


# ---- the cache: the page polls, GitHub is not called per poll ---------------------------------------------------------
def test_a_second_view_inside_the_cache_window_does_not_fetch(tmp_path):
    _comfy(tmp_path)
    f = Fetch(["v0.47.5"])
    _row(tmp_path, f)
    for dt in (2, 4, 3600, ru.CACHE_S - 1):
        assert _row(tmp_path, f, now=NOW + dt)["latest"] == "v0.47.5"
    assert len(f.urls) == 1
    cache = json.loads((tmp_path / "render" / "updates-cache.json").read_text())
    assert cache["comfyui"]["tag"] == "v0.47.5"
    _row(tmp_path, f, now=NOW + ru.CACHE_S + 1)                    # after 6 hours it reads again
    assert len(f.urls) == 2


def test_a_failed_read_is_not_retried_on_every_poll(tmp_path):
    f = Fetch(boom=True)
    for dt in (0, 2, 4, 6):
        _row(tmp_path, f, now=NOW + dt)
    assert len(f.urls) == 1
    _row(tmp_path, f, now=NOW + ru.RETRY_S + 1)
    assert len(f.urls) == 2


# ---- the view and the press ---------------------------------------------------------------------------------------------
def test_the_view_carries_the_rows_and_takes_rows_passed_in(tmp_path, monkeypatch):
    _comfy(tmp_path)
    monkeypatch.setenv("CRISSA_RENDER_PAGE", "1")
    rows = [{"id": "comfyui", "title": "ComfyUI", "installed": "0.38.2", "latest": "v0.47.5", "upgrade": True,
             "mark": True, "words": "Upgrade available"}]
    assert rp.view(tmp_path, free=None, updates=rows)["updates"] == rows
    assert rp.view(tmp_path, free=None)["updates"][0]["words"] == "Latest not read"      # suite switch 0: no read


def test_update_press_fetches_nothing_and_says_why(tmp_path, monkeypatch):
    _comfy(tmp_path)
    calls = []
    monkeypatch.setattr(rr, "pull", lambda *a, **k: calls.append("runner.pull") or {"ok": True})
    monkeypatch.setattr(ru, "http_fetch", lambda url: [{"name": "v0.49.5"}, {"name": "v0.49.4"}])
    monkeypatch.setenv("CRISSA_RENDER_UPDATES", "1")
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a press must not run anything"))   # noqa: E731
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    got = rp.act("update", {"id": "comfyui"}, h=tmp_path)
    assert got["ok"] is False and got["latest"] == "v0.49.5"
    assert got["error"] == ("The latest ComfyUI tag is v0.49.5, and this kit's tested install is still %s, "
                            "so Update does not fetch it.") % rr.pin()["version"]
    assert calls == [] and not (tmp_path / "render" / "runner").exists()
    assert rp.act("update", {"id": "nope"}, h=tmp_path)["ok"] is False
    assert rp.act("update", {"id": "comfyui"}, h=tmp_path / "x", env={"CRISSA_RENDER_UPDATES": "0"})["error"].startswith(
        "The latest ComfyUI tag was not read, and this kit's tested install is still " + rr.pin()["version"])


def test_the_pin_file_is_unchanged():
    p = rr.pins()[0]        # b28 B6: the file is a list now; the first pin keeps its content
    assert p["tag"] == "v0.46.2" and p["commit"].startswith("10cdd126") and "comfyanonymous" in p["repo"]


# ---- the page ----------------------------------------------------------------------------------------------------------
def test_the_page_draws_the_updates_heading_and_its_hover():
    assert '<h3 title="Open-source programs this page can update.">Updates</h3>' in HTML


def test_the_green_dot_is_drawn_only_in_the_mark_path():
    body = HTML[HTML.index("function paintUpdates"):HTML.index("async function pressUpdate")]
    block = body[body.index("if (u.mark) {"):body.index("if (R.upNote[u.id])")]
    assert "markDot(" in block and 'b.textContent = u.installed ? "Update" : "Download"' in block
    assert "markDot(" not in body.replace(block, "")             # nowhere else in the section
    assert 'd.className = "dot on"' in HTML                          # the page's own live dot, 9px, same green
    assert ".dot{width:9px;height:9px;" in HTML and ".dot.on{background:#4fd18b}" in HTML
    # the Pull key's dot: only with the comfyui row's mark, and only inside the missing / failed branch
    pull = HTML[HTML.index('(ru.state === "missing" || ru.state === "failed")'):HTML.index("pr.append(pb); eng.appendChild(pr);")]
    assert 'if (ud && ud.mark) pr.append(markDot("updot-pull-"' in pull
    assert HTML.count("markDot(") == 3                               # the definition, the row, the Pull key


def test_found_still_draws_no_licence_tick_pull_of_the_old_pin():
    # state "found" (a ComfyUI already here) keeps no Pull key; the Updates button is the only new control
    assert '(ru.state === "missing" || ru.state === "failed")' in HTML and 'state "found"' in HTML
    assert 'ru.state === "found"' not in HTML and 'pb.textContent = ru.state === "failed" ? "Pull again" : "Pull"' in HTML
    section = HTML[HTML.index("function paintUpdates"):HTML.index("async function pressUpdate")]
    assert '"runner"' not in section and '"pull"' not in section and "tick" not in section
    # the press posts action "update", never the runner pull
    assert 'action: "update", id' in HTML


@pytest.mark.skipif(not shutil.which("node"), reason="node is not on this machine")
def test_the_updates_section_in_a_tiny_dom(tmp_path):
    """Run the page's own functions on a fake DOM: dot and key only when mark is true; the sentence lands on the row."""
    start, end = HTML.index("function updateOf"), HTML.index("// ---- ONE PRESENCE")
    js = r"""
class El { constructor(t){this.tag=t;this.children=[];this.className="";this.id="";this.title="";this.textContent="";this.hidden=false;}
  append(...k){this.children.push(...k);} appendChild(k){this.children.push(k);} }
const els = {updates: new El("div"), uplist: new El("div"), upcheck: new El("div"), upcheckkey: new El("button"), upchecked: new El("span")};   // b29 part N: the Check for updates key
const document = {createElement: (t) => new El(t)};
const $ = (id) => els[id];
const R = {view: null, upNote: {}};
function paint(){ paintUpdates(R.view); }
%s
const walk = (e, f) => { f(e); e.children.forEach(c => walk(c, f)); };
const rowsOf = (updates) => { R.view = {updates}; paint(); const out = {};
  for (const r of els.uplist.children) { const o = {dots: [], btns: []};
    walk(r, e => { if (e.className === "dot on") o.dots.push(e); if (e.className === "btn") o.btns.push(e.textContent); if (e.className === "upmsg") o.msg = e.textContent; if (e.className === "chip" || e.className === "chip fits") o.words = e.textContent; });
    out[r.id] = o; } return out; };
const behind = {id: "comfyui", title: "ComfyUI", installed: "0.38.2", latest: "v0.47.5", upgrade: true, mark: true, words: "Upgrade available"};
let a = rowsOf([behind]).["up-comfyui"];
""" % HTML[start:end]
    js = js.replace('rowsOf([behind]).["up-comfyui"]', 'rowsOf([behind])["up-comfyui"]')
    js += r"""
const out = {behind: a};
out.behindTitle = els.uplist.children[0].children.find(c => c.className === "upgo").children[1].title;
out.notInstalled = rowsOf([Object.assign({}, behind, {installed: "", upgrade: false, words: "Not installed"})])["up-comfyui"];
out.upToDate = rowsOf([Object.assign({}, behind, {installed: "0.47.5", upgrade: false, mark: false, words: "Up to date"})])["up-comfyui"];
out.unread = rowsOf([Object.assign({}, behind, {latest: "", upgrade: false, mark: false, words: "Latest not read"})])["up-comfyui"];
R.upNote.comfyui = "The latest ComfyUI tag is v0.47.5, and this kit's tested install is still v0.46.2, so Update does not fetch it.";
out.noted = rowsOf([behind])["up-comfyui"].msg;
for (const k of ["behind", "notInstalled", "upToDate", "unread"]) { out[k] = {dots: out[k].dots.length, btns: out[k].btns, words: out[k].words}; }
console.log(JSON.stringify(out));
"""
    f = tmp_path / "t.js"
    f.write_text(js)
    p = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    o = json.loads(p.stdout)
    assert o["behind"] == {"dots": 1, "btns": ["Update"], "words": "Upgrade available"}
    assert o["behindTitle"] == "Upgrade available. Installed 0.38.2. Latest v0.47.5."
    assert o["notInstalled"] == {"dots": 1, "btns": ["Download"], "words": "Not installed"}
    assert o["upToDate"] == {"dots": 0, "btns": [], "words": "Up to date"}
    assert o["unread"] == {"dots": 0, "btns": [], "words": "Latest not read"}
    assert o["noted"].startswith("The latest ComfyUI tag is v0.47.5") and "v0.46.2" in o["noted"]


def test_every_offered_open_engine_has_pull_and_update_notification(tmp_path):
    eunits = ru.engine_units()
    assert [u["id"] for u in eunits] == ["sdxl", "qwen-image-2512", "wan22-t2i"]
    rows = ru.engine_rows(tmp_path, fetch=lambda _u: {"sha": "deadbeef1234"}, now=NOW)
    assert len(rows) == 3
    for r in rows:
        assert r["kind"] == "engine" and r["latest"] == "deadbeef" and r["mark"] is True
        assert r["words"] in ("Not installed", "Upgrade available")
    ref = ru.update_refusal("sdxl", tmp_path, fetch=lambda _u: {"sha": "deadbeef1234"}, now=NOW)
    assert ref["ok"] is False and "SDXL" in ref["error"] and "deadbeef" in ref["error"]


# ---- build 28 (scan finding): the Wan chip read "Upgrade available" for ever ---------------------------------------------
def test_an_engine_that_follows_a_branch_is_never_called_behind():
    """Wan 2.2's row is pinned to the branch name "main", not a revision. A branch name can never equal the hub's newest
    revision (8 hex characters), so the chip compared two different kinds of thing and read Upgrade available for ever."""
    # (b28 D1: the shipped Wan row is now pinned to a revision, so the branch case is shown on a copy of it)
    unit = dict(next(u for u in ru.engine_units() if u["id"] == "wan22-t2i"), pinned="main")
    assert unit["pinned"] == "main"
    got = ru.engine_row(unit, "main", "deadbeef")
    assert got["upgrade"] is False and got["mark"] is False and got["words"] == "Follows the hub's main branch"


def test_a_pinned_revision_that_differs_from_the_newest_is_still_behind():
    unit = next(u for u in ru.engine_units() if u["id"] == "sdxl")
    assert ru.engine_row(unit, "46216598", "deadbeef")["words"] == "Upgrade available"
    assert ru.engine_row(unit, "46216598", "46216598")["words"] == "Up to date"
