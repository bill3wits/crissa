"""b28 R4: the Krew tab's brain words are computed from three answers (does Crew answer, does Ops answer, do the pack's
installed profiles carry the fallback chain), never constants. Every outside look is an injected stand-in; the probe is
cached, never raises, and never slows the panel."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_brain_state as bs  # noqa: E402
import crissa_panel_v2 as v2  # noqa: E402

CREW, OPS = "http://127.0.0.1:8005/v1", "http://127.0.0.1:8000/v1"
CHAIN = ("fallback_model:\n  - provider: custom\n    model: ops\n    base_url: http://127.0.0.1:8001/v1\n"
         "  - provider: custom\n    model: ops\n    base_url: http://127.0.0.1:8000/v1\n")
PLAIN = "model:\n  provider: custom\n  base_url: http://127.0.0.1:8005/v1\n  default: crew\n"

WORDS = {
    "crew_chain": "Primary Crew, backup Ops.",
    "ops_chain": "Using Ops. Crew is not loaded.",
    "crew_only": "Using Crew only: this pack was installed before backup existed. Run its install again to add Ops as backup.",
    "none_nochain": "No brain answers for this pack. Run its install again, or load Crew on the Core tab.",
    "none": "No brain answers.",
}


def _pack(tmp_path, chain=True, profiles=("bash", "ada"), root_chain=None):
    hh = tmp_path / "pack"
    (hh / "profiles" / "crissa").mkdir(parents=True, exist_ok=True)
    (hh / "profiles" / "crissa" / "config.yaml").write_text("model:\n  base_url: http://127.0.0.1:8000/v1\n")
    for p in profiles:
        (hh / "profiles" / p).mkdir(parents=True, exist_ok=True)
        (hh / "profiles" / p / "config.yaml").write_text(PLAIN + (CHAIN if chain else ""))
    (hh / "config.yaml").write_text(PLAIN + (CHAIN if (chain if root_chain is None else root_chain) else ""))
    return hh


def _st(tmp_path, up, **kw):
    hh = _pack(tmp_path, **kw)
    asked = []

    def prober(url, timeout=0.6):
        asked.append((url, timeout))
        return url in up

    got = bs.state(pack_root=hh, prober=prober, cache={}, crew_url=CREW, ops_url=OPS)
    return got, asked


def test_crew_answers_and_the_chain_is_there(tmp_path):
    got, _ = _st(tmp_path, {CREW, OPS})
    assert got["state"] == "crew_chain" and got["line"] == WORDS["crew_chain"]
    assert (got["primary"], got["backup"], got["using"]) == ("crew", "ops", "crew")


def test_crew_not_loaded_chain_there_ops_answers(tmp_path):
    got, _ = _st(tmp_path, {OPS})
    assert got["state"] == "ops_chain" and got["line"] == WORDS["ops_chain"]
    assert (got["primary"], got["backup"], got["using"]) == ("ops", "", "ops")


def test_chain_absent_crew_answers(tmp_path):
    got, _ = _st(tmp_path, {CREW, OPS}, chain=False)
    assert got["state"] == "crew_only" and got["line"] == WORDS["crew_only"]
    assert (got["primary"], got["backup"]) == ("crew", "")


def test_chain_absent_crew_down(tmp_path):
    got, _ = _st(tmp_path, {OPS}, chain=False)
    assert got["state"] == "none_nochain" and got["line"] == WORDS["none_nochain"]


def test_ops_down_too(tmp_path):
    for chain in (True, False):
        got, _ = _st(tmp_path, set(), chain=chain)
        assert got["state"] == "none" and got["line"] == WORDS["none"]


def test_one_profile_without_the_chain_is_an_absent_chain(tmp_path):
    got, _ = _st(tmp_path, {CREW, OPS}, root_chain=False)
    assert got["state"] == "crew_only"


def test_no_pack_config_found_is_an_absent_chain_and_nothing_raises(tmp_path):
    got = bs.state(pack_root=tmp_path / "nowhere", prober=lambda u, timeout=0.6: True, cache={}, crew_url=CREW, ops_url=OPS)
    assert got["state"] == "crew_only"
    got = bs.state(pack_root=None, prober=lambda u, timeout=0.6: 1 / 0, cache={}, crew_url=CREW, ops_url=OPS)
    assert got["state"] == "none"


def test_the_front_door_profile_does_not_count(tmp_path):
    hh = _pack(tmp_path, chain=True)
    (hh / "profiles" / "crissa" / "config.yaml").write_text("model:\n  base_url: http://127.0.0.1:8000/v1\n")
    assert bs.chain_present(hh) is True


def test_the_probe_is_short_and_cached_a_few_seconds(tmp_path):
    hh = _pack(tmp_path)
    clock = [100.0]
    calls = []

    def prober(url, timeout=0.6):
        calls.append(url)
        return True

    cache = {}
    for _ in range(3):
        bs.state(pack_root=hh, prober=prober, cache=cache, crew_url=CREW, ops_url=OPS, now=lambda: clock[0])
    assert len(calls) == 2, calls
    clock[0] += bs.TTL + 0.1
    bs.state(pack_root=hh, prober=prober, cache=cache, crew_url=CREW, ops_url=OPS, now=lambda: clock[0])
    assert len(calls) == 4
    assert bs.PROBE_TIMEOUT <= 1.0


def test_the_pack_root_is_found_from_the_manifest_the_installer_writes(tmp_path):
    home = tmp_path / "state"
    (home / "knowledge.d").mkdir(parents=True)
    hh = _pack(tmp_path)
    (home / "knowledge.d" / "krew.json").write_text(json.dumps({"id": "krew", "pack_home": str(hh)}))
    assert bs.pack_root(home, env={}) == hh
    assert bs.pack_root(home, env={"CRISSA_PACK_HOME": str(tmp_path / "x")}) == tmp_path / "x"
    assert bs.pack_root(tmp_path / "empty", env={}) is None


def test_the_sentence_about_ops_stepping_down_is_gone_everywhere():
    for rel in ("lib/crissa_panel_v2.py", "config/crissa-panel-v2.json", "display/crissa-panel-v2.js", "lib/crissa_brain_state.py"):
        assert "Inkling or Qwen 27B" not in (ROOT / rel).read_text(encoding="utf-8"), rel


def test_the_tab_carries_the_computed_state_and_the_chips_follow_it():
    cfg = v2.load(ROOT / "config" / "crissa-panel-v2.json")
    for key, want in WORDS.items():
        st = {"state": key, "line": want, "primary": "crew" if key.startswith("crew") else "ops" if key == "ops_chain" else "",
              "backup": "ops" if key == "crew_chain" else "", "using": "crew" if key.startswith("crew") else "ops"}
        tab = [t for t in v2.view(cfg, [], env={}, brain_state=st)["tabs"] if t["id"] == "krew"][0]["brain"]
        assert tab["state"] == key and tab["line"] == want
        assert tab["primary"] == st["primary"] and tab["backup"] == st["backup"]
    legacy = [t for t in v2.view(cfg, [], env={})["tabs"] if t["id"] == "krew"][0]["brain"]
    assert "state" not in legacy


def test_the_page_draws_each_computed_state_with_the_exact_words(tmp_path):
    import shutil
    import subprocess
    if not shutil.which("node"):
        import pytest
        pytest.skip("node not installed")
    js = (ROOT / "display" / "crissa-panel-v2.js").read_text(encoding="utf-8")
    start = js.index("var krewNoted=false;")
    end = js.index("/* 12-05 two fixed columns:")
    cfg = v2.load(ROOT / "config" / "crissa-panel-v2.json")
    outs = {}
    for key, want in WORDS.items():
        st = bs._result(key, True, True, True)
        tab = [t for t in v2.view(cfg, [], env={}, brain_state=st)["tabs"] if t["id"] == "krew"][0]
        script = f"""
class El {{ constructor(t,c,tx){{this.tag=t;this.className=c||"";this.children=[];this.attrs={{}};this.style={{}};if(tx)this.children.push({{text:tx}});}}
  setAttribute(k,v){{this.attrs[k]=String(v);}} appendChild(k){{this.children.push(k);}} }}
function el(t,c,tx){{ return new El(t,c,tx); }}
const document = {{ createTextNode:(s)=>({{text:String(s)}}), createElement:(t)=>new El(t), body:new El("body"), addEventListener:()=>{{}}, removeEventListener:()=>{{}} }};
const V = {{ brain_roles: {{ ops: "Ops role", crew: "Crew role" }} }};
{js[start:end]}
const root = new El("div");
brainFollow(root, {json.dumps(tab)});
function txt(n){{ if(!n) return ""; if("text" in n) return n.text; return (n.children||[]).map(txt).join(""); }}
console.log(JSON.stringify([txt(root.children[0]), root.children[0].attrs]));
"""
        f = tmp_path / ("s_%s.js" % key)
        f.write_text(script, encoding="utf-8")
        r = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=15)
        assert r.returncode == 0, r.stderr
        text, attrs = json.loads(r.stdout)
        assert text == want, (key, text)
        assert attrs["data-brain-state"] == key
        outs[key] = attrs
    assert outs["crew_chain"]["data-brain-primary"] == "crew" and outs["crew_chain"]["data-brain-backup"] == "ops"
    assert outs["ops_chain"]["data-brain-primary"] == "ops" and outs["ops_chain"]["data-brain-backup"] == ""
