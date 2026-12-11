"""B6 step 1: the runner pin file holds a LIST of tested pins (newest last); the old one-dict shape is read for ever."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import crissa_render_runner as rr  # noqa: E402

OLD = {"_about": "x", "version": "v0.1.0", "repo": "https://example.invalid/r", "tag": "v0.1.0", "commit": "a" * 40,
       "license": "GPL-3.0", "lock": "config/crissa-render-runner/none.txt", "need_gb": 12}


def test_the_kit_file_lists_two_pins_newest_last():
    ps = rr.pins()
    assert [p["version"] for p in ps] == ["v0.46.2", "v0.48.1"]
    assert ps[0]["commit"] == "10cdd12609eb17e8a90f2a2dd811b1c82f6107e7"
    assert ps[1]["commit"] == "bc26850603476f1002fd42bb3ce556a5dbb40a4b"
    for p in ps:                                       # shared fields reach every pin
        assert p["repo"].endswith("/ComfyUI") and p["need_gb"] == 12 and p["python"] == "3.12"
        assert (ROOT / p["lock"]).is_file() and "--hash=sha256:" in (ROOT / p["lock"]).read_text()


def test_the_first_pin_keeps_its_content():
    p = rr.pins()[0]
    assert p["tag"] == "v0.46.2" and p["lock"].endswith("comfyui-v0.46.2-linux-x86_64-cu130-py312.txt")
    assert p["check"] == ["torch", "torchvision", "aiohttp", "safetensors", "yaml", "sqlalchemy", "comfy_aimdo"]
    assert p["ports"] == [8460, 8461, 8462, 8463, 8464, 8465] and p["mem_max"] == "30G" and p["load_max"] == 30


def test_a_pin_may_override_a_shared_field(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"need_gb": 12, "pins": [{"version": "v1.0.0", "need_gb": 20}, {"version": "v1.1.0"}]}))
    assert [p["need_gb"] for p in rr.pins(f)] == [20, 12]


def test_the_old_one_dict_shape_is_still_read(tmp_path):
    f = tmp_path / "old.json"
    f.write_text(json.dumps(OLD))
    assert [p["version"] for p in rr.pins(f)] == ["v0.1.0"]
    assert rr.pin(f)["commit"] == "a" * 40 and rr.pin(f)["need_gb"] == 12


def test_pin_for_names_the_installed_version():
    assert rr.pin_for("v0.46.2")["commit"].startswith("10cdd126")
    assert rr.pin_for("v0.48.1")["commit"].startswith("bc268506")
    assert rr.pin_for("v9.9.9") == {}


def test_pin_default_is_a_pin_with_every_needed_key():
    p = rr.pin()
    for k in ("version", "tag", "commit", "lock", "repo", "python", "check"):
        assert p.get(k)


def test_render_runner_item_lists_both_pins_as_tested_rows(tmp_path):
    import crissa_item_update as iu
    item = iu.render_runner(tmp_path, unproven=True)
    assert [r["version"] for r in item.rows()] == ["v0.46.2", "v0.48.1"]


# ---- step 2: the SET each pin names -------------------------------------------------------------------------------------
import hashlib  # noqa: E402

WF = ROOT / "config" / "crissa-render-workflows"


def _pulls():
    return {r["id"]: r for r in json.loads((ROOT / "config" / "tested-pulls.json").read_text())["pulls"]}


def test_every_hash_in_every_set_is_the_shipped_workflow_file():
    for p in rr.pins():
        wf = (p.get("works_with") or {}).get("workflows") or {}
        assert wf, "%s names no workflow in its set" % p["version"]
        for name, want in wf.items():
            got = hashlib.sha256((WF / name).read_bytes()).hexdigest()
            assert got == want, ("The workflow file %s changed since the set of runner %s was tested. Run it on the card again, "
                                 "then put its new sha256 in config/crissa-render-runner.json." % (name, p["version"]))


def test_every_shipped_workflow_is_in_every_set():
    shipped = sorted(x.name for x in WF.glob("*.json"))
    for p in rr.pins():
        assert sorted(p["works_with"]["workflows"]) == shipped, p["version"]


def test_every_engine_a_set_names_is_a_tested_engine_row():
    rows = _pulls()
    for p in rr.pins():
        for e in p["works_with"]["engines"]:
            assert e in rows and rows[e].get("kind") != "brain", e


def test_the_second_set_is_proven_and_says_what_was_drawn():
    a, b = rr.pins()
    assert rr.is_proven(a) and rr.is_proven(b) and b["works_with"]["proven"] is True
    note = b["works_with"]["note"]
    assert "Proven 2026-12-10" in note and "card" in note and "draw call" in note and "passed" in note
    assert "1328 x 1328" in note and "1024 x 1024" in note and "1280 x 720" in note
    assert rr.pin()["version"] == "v0.48.1"                # the default pin is the newest PROVEN one
    assert not rr.newer_unproven()


def test_each_sets_engines_are_the_ones_drawn_on_that_runner():
    a, b = rr.pins()
    assert a["works_with"]["engines"] == ["qwen-image-2512"]     # only Qwen was ever drawn on a card on v0.46.2
    assert b["works_with"]["engines"] == ["qwen-image-2512", "sdxl", "wan22-t2i"]
    rows = _pulls()
    for e in b["works_with"]["engines"]:
        assert rows[e].get("proven") is True or e == "qwen-image-2512"


def test_current_set_is_the_newest_proven_else_the_installed_pin(tmp_path):
    s = rr.current_set(tmp_path)
    assert s["version"] == "v0.48.1" and s["proven"] and sorted(s["workflows"]) == sorted(x.name for x in WF.glob("*.json"))
    assert s["engines"] == ["qwen-image-2512", "sdxl", "wan22-t2i"]
    f = tmp_path / "p.json"                                # two pins, nothing proven: the installed one's set answers
    pins = [{"version": "v1.0.0", "works_with": {"proven": False, "workflows": {"a.json": "1"}, "engines": []}},
            {"version": "v1.1.0", "works_with": {"proven": False, "workflows": {"a.json": "2"}, "engines": []}}]
    f.write_text(json.dumps({"pins": pins}))
    rr._save(tmp_path, {"current": "v1.0.0"})
    assert rr.current_set(tmp_path, path=f)["version"] == "v1.0.0"
    f.write_text(json.dumps({"pins": [dict(pins[0], works_with={"workflows": {"a.json": "1"}, "engines": []}), pins[1]]}))
    assert rr.current_set(tmp_path, path=f)["version"] == "v1.0.0" and rr.current_set(tmp_path, path=f)["proven"]


def _stand_in_pins(tmp_path, monkeypatch):
    """The shipped pin file with the second pin's set unproven again, so the mechanism stays tested."""
    d = json.loads(rr.PIN_FILE.read_text())
    d["pins"][1]["works_with"]["proven"] = False
    f = tmp_path / "pins.json"
    f.write_text(json.dumps(d))
    monkeypatch.setattr(rr, "PIN_FILE", f)
    return f


def test_the_shipped_kit_shows_no_unproven_line_and_offers_both_runners(tmp_path):
    import crissa_item_update as iu
    item = iu.render_runner(tmp_path)
    assert [r["version"] for r in item.rows()] == ["v0.46.2", "v0.48.1"]
    st = iu.status(item)
    assert st["unproven_line"] == "" and st["target"] == "v0.48.1"


def test_the_update_plan_for_the_shipped_set_covers_the_three_engines(tmp_path):
    """An install on v0.46.2 is behind the proven set; the one-step plan names the runner and every engine of the set (an
    engine that is not installed is 'nothing to do': it is never added)."""
    sys.path.insert(0, str(ROOT / "tests"))
    import test_item_update_20261210 as T
    import crissa_render_page as rp
    h = tmp_path / "home"
    h.mkdir()
    T._install(h, "v0.46.2", current="v0.46.2")
    v = rp._align_view(h, {"CRISSA_RENDER_RUNNER_PULL": "1", "CRISSA_RENDER_UPDATES": "0"})
    assert v["behind"] and v["line"].startswith("Runner 0.46.2 to 0.48.1 (6 GB).")
    assert "Qwen image: not installed" in v["line"] and "SDXL: not installed" in v["line"] and "Wan 2.2 still: not installed" in v["line"]


def test_an_unproven_newer_runner_is_never_offered_and_the_view_says_so(tmp_path, monkeypatch):
    import crissa_item_update as iu
    _stand_in_pins(tmp_path, monkeypatch)
    assert rr.pin()["version"] == "v0.46.2" and rr.newer_unproven() and rr.current_set(tmp_path)["version"] == "v0.46.2"
    item = iu.render_runner(tmp_path)
    assert [r["version"] for r in item.rows()] == ["v0.46.2"]              # v0.48.1 is never a row to build
    got = iu.build_beside(item, "v0.48.1")
    assert not got["ok"] and "not on the kit's tested list" in got["why"]
    st = iu.status(item)
    assert st["target"] != "v0.48.1"
    assert st["unproven_line"] == "A newer runner is built into this kit but is not proven with the workflows yet."
    assert iu.status(iu.render_runner(tmp_path, unproven=True))["unproven_line"] == ""


# ---- step 3: the smoke test reads the built runner's source for the workflows' nodes (nothing is imported or run) -----------
V2 = '''
class UNETLoader:
    pass
NODE_CLASS_MAPPINGS = {
    "UNETLoader": UNETLoader,
    "KSampler": KSampler,
}
'''
V3 = '''
from comfy_api.latest import io
class EmptyHunyuanLatentVideo(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="EmptyHunyuanLatentVideo",
            display_name="x",
        )
'''
API = {"_about": "x", "graph": {"1": {"class_type": "UNETLoader", "inputs": {}}, "2": {"class_type": "KSampler", "inputs": {}},
                                "3": {"class_type": "EmptyHunyuanLatentVideo", "inputs": {}}}}


def _runner_tree(tmp, nodes=V2, extra=V3):
    code = tmp / "code"
    (code / "comfy_extras").mkdir(parents=True)
    (code / "nodes.py").write_text(nodes)
    (code / "comfy_extras" / "nodes_hunyuan.py").write_text(extra)
    (code / "comfy_extras" / "broken.py").write_text("def (:\n")        # one unreadable file never stops the check
    return code


def test_runner_nodes_reads_both_shapes_of_node_names_by_ast(tmp_path):
    names = rr.runner_nodes(_runner_tree(tmp_path))
    assert {"UNETLoader", "KSampler", "EmptyHunyuanLatentVideo"} <= names


def test_runner_nodes_never_runs_the_runners_code(tmp_path):
    mark = tmp_path / "ran"
    evil = "open(%r, 'w').write('x')\nNODE_CLASS_MAPPINGS = {'A': 1}\n" % str(mark)
    names = rr.runner_nodes(_runner_tree(tmp_path, nodes=evil))
    assert "A" in names and not mark.exists()


def test_workflow_nodes_read_the_api_shape_and_the_editor_shape(tmp_path):
    a = tmp_path / "a.json"
    a.write_text(json.dumps(API))
    assert rr.workflow_nodes(a) == {"UNETLoader", "KSampler", "EmptyHunyuanLatentVideo"}
    e = tmp_path / "e.json"
    e.write_text(json.dumps({"nodes": [{"id": 1, "type": "UNETLoader"}, {"id": 2, "type": "Note"}]}))
    assert rr.workflow_nodes(e) == {"UNETLoader", "Note"}


def test_every_shipped_workflow_is_in_the_api_shape_the_kit_reads():
    for f in WF.glob("*.json"):
        d = json.loads(f.read_text())
        assert "graph" in d and all("class_type" in n for n in d["graph"].values()), f.name


def test_the_runner_check_names_the_missing_node_and_the_workflow(tmp_path):
    wfdir = tmp_path / "wf"
    wfdir.mkdir()
    (wfdir / "wan22-t2i.json").write_text(json.dumps(API))
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    lacking = _runner_tree(tmp_path / "a", extra="x = 1\n")             # this runner lacks EmptyHunyuanLatentVideo
    whole = _runner_tree(tmp_path / "b")
    ok, why = rr.workflow_nodes_check(lacking, {"workflows": {"wan22-t2i.json": ""}}, wfdir)
    assert not ok
    assert why == "The workflow wan22-t2i.json uses the node EmptyHunyuanLatentVideo, which this runner version does not have."
    ok, why = rr.workflow_nodes_check(whole, {"workflows": {"wan22-t2i.json": ""}}, wfdir)
    assert ok and "1 workflow" in why


def test_the_item_smoke_test_has_the_node_check_as_its_fifth_check(tmp_path):
    import crissa_item_update as iu
    item = iu.render_runner(tmp_path, rows=[dict(rr.pin(), works_with={"workflows": {"sdxl.json": ""}, "engines": []})])
    names = [n for n, _fn in item.checks("v0.46.2", item.rows()[0])]
    assert names == ["the folder is whole", "the code is the pinned commit", "its packages import as locked",
                     "the runner script reads", "the workflows' nodes exist in this runner"]


def test_the_node_check_fails_the_smoke_test_when_a_node_is_missing(tmp_path):
    import crissa_item_update as iu
    wfdir = tmp_path / "wf"
    wfdir.mkdir()
    (wfdir / "wan22-t2i.json").write_text(json.dumps(API))
    item = iu.render_runner(tmp_path, rows=[dict(rr.pin(), works_with={"workflows": {"wan22-t2i.json": ""}, "engines": []})],
                            workflow_dir=wfdir)
    pp = rr.paths(tmp_path, "v0.46.2")
    _runner_tree(pp["ver"], nodes=V2, extra="x = 1\n")
    fn = dict(item.checks("v0.46.2", item.rows()[0]))["the workflows' nodes exist in this runner"]
    ok, why = fn()
    assert not ok and "wan22-t2i.json uses the node EmptyHunyuanLatentVideo" in why
