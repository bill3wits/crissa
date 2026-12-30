"""Build 30: every key that offers a pull shows the address it fetches from (switch CRISSA_PULL_SOURCE_LINE, kill only,
default 1), and the tested list has a row for Inkling. Pure: no network, no port, no unit; rows are the shipped list or fakes."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_brain_pull as bpull  # noqa: E402
import crissa_render_pull as rp  # noqa: E402
import crissa_render_runner as rr  # noqa: E402
import crissa_render_updates as ru  # noqa: E402

REV = "c9d028302cd0f035fdf8e7e91f089a4ce94d2195"
INKLING_URL = "https://huggingface.co/thinkingmachines/Inkling-2-Mini/tree/" + REV
OK_DISK = lambda p: (40, 10 ** 12)   # noqa: E731


def _list():
    return json.loads((ROOT / "config" / "tested-pulls.json").read_text())


def _row(rid):
    return next(r for r in _list()["pulls"] if r["id"] == rid)


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    for k in ("CRISSA_PULL_SOURCE_LINE", "CRISSA_RENDER_PULL_HUB", "CRISSA_OFFLINE", "CRISSA_RENDER_PULL_LIST"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_PANEL_BRAIN_DIRS", str(tmp_path / "brains"))
    (tmp_path / "brains").mkdir()
    bpull._THREADS.clear()


# ---- the helper ----
def test_source_url_for_a_brain_row():
    assert rp.source_url(_row("qwen4")) == "https://huggingface.co/RadixArk/Qwen4-35B-A3B-NVFP4/tree/b5e5f103d0413640b83981af5b9cb932fd0e6d53"


def test_source_url_for_an_engine_row():
    assert rp.source_url(_row("qwen-image-2512")) == "https://huggingface.co/Comfy-Org/Qwen-Image/tree/1f12b17be14c89b026c51a91d67c32f84bb047bc"


def test_source_url_with_another_https_hub_and_the_hub_override():
    r = {"repo": "acme/alpha", "revision": "a" * 40, "hub": "https://hub.test/"}
    assert rp.source_url(r) == "https://hub.test/acme/alpha/tree/" + "a" * 40
    assert rp.source_url(r, {"CRISSA_RENDER_PULL_HUB": "https://mirror.test"}) == "https://mirror.test/acme/alpha/tree/" + "a" * 40


@pytest.mark.parametrize("kw", [{"revision": ""}, {"revision": "  "}, {"repo": ""}, {"hub": "http://hub.test"}, {"hub": ""},
                                {"hub": "https://"}, {"hub": "ftp://hub.test"}])
def test_source_url_is_empty_when_a_part_is_missing_or_the_hub_is_not_https(kw):
    r = {"repo": "acme/alpha", "revision": "a" * 40, "hub": "https://hub.test"}
    r.update(kw)
    assert rp.source_url(r) == ""


def test_source_url_with_no_revision_key_and_a_non_row():
    assert rp.source_url({"repo": "a/b", "hub": "https://h.test"}) == ""
    assert rp.source_url(None) == ""


def test_source_url_fetches_nothing(monkeypatch):
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a call went out")))
    assert rp.source_url(_row("inkling"))


# ---- the brain card ----
def _choice(pid):
    return {"id": pid, "preset": pid, "label": pid}


def test_the_brain_view_carries_the_source_for_a_row_ok_or_not(tmp_path):
    v = bpull.view_for(_choice("qwen4"), home=tmp_path, env=dict(os.environ), disk=OK_DISK)
    assert v["ok"] and v["source"] == rp.source_url(_row("qwen4"))
    full = bpull.view_for(_choice("qwen4"), home=tmp_path, env=dict(os.environ), disk=lambda p: (95, 1))
    assert not full["ok"] and full["source"] == rp.source_url(_row("qwen4"))
    off = bpull.view_for(_choice("qwen4"), home=tmp_path, env=dict(os.environ, CRISSA_OFFLINE="1"), disk=OK_DISK)
    assert not off["ok"] and off["source"].startswith("https://huggingface.co/")


def test_the_brain_view_has_no_source_with_the_switch_at_0(tmp_path):
    v = bpull.view_for(_choice("qwen4"), home=tmp_path, env=dict(os.environ, CRISSA_PULL_SOURCE_LINE="0"), disk=OK_DISK)
    assert v["ok"] and "source" not in v


def test_a_failed_pull_still_shows_the_source(tmp_path):
    rp._write_state(tmp_path, {"id": "qwen4", "state": "failed", "error": "cut off"}, bpull.STATE)
    v = bpull.view_for(_choice("qwen4"), home=tmp_path, env=dict(os.environ), disk=OK_DISK)
    assert v["last_error"] == "cut off" and v["source"] == rp.source_url(_row("qwen4"))


def test_a_brain_with_no_row_has_no_source(tmp_path):
    v = bpull.view_for(_choice("nothing-here"), home=tmp_path, env=dict(os.environ), disk=OK_DISK)
    assert v == {"ok": False, "why": bpull.NO_ROW}


# ---- the Render page ----
def test_the_engine_files_view_carries_the_source(tmp_path):
    env = {"CRISSA_RENDER_PULL": "1"}
    v = rp.row_state("qwen-image-2512", tmp_path, env, wait=False)
    assert v["source"] == rp.source_url(_row("qwen-image-2512"))
    v0 = rp.row_state("qwen-image-2512", tmp_path, dict(env, CRISSA_PULL_SOURCE_LINE="0"), wait=False)
    assert "source" not in v0


def test_the_runner_view_carries_the_pinned_versions_page(tmp_path):
    p = rr.pin()
    want = "%s/tree/%s" % (p["repo"], p["tag"])
    assert want.startswith("https://github.com/") and rr.source_url(p) == want
    # build 31 (render faults J13 B): with the "newest ComfyUI" choice off, the line names the tested pin's page; with it on and the
    # newest not yet read, the line names the project's releases page, where the press will really fetch from (rr.press_source)
    import crissa_render_newest as nw
    nw.set_chosen(tmp_path, False)
    assert rr.status(tmp_path)["source"] == want
    nw.set_chosen(tmp_path, True)
    assert rr.status(tmp_path)["source"] == p["repo"].rstrip("/") + "/releases"


def test_the_runner_view_has_no_source_with_the_switch_at_0(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_PULL_SOURCE_LINE", "0")
    assert rr.source_url() == "" and "source" not in rr.status(tmp_path)


def test_the_update_row_names_the_page_of_the_tag_it_speaks_of(monkeypatch):
    unit = {"id": "comfyui", "title": "ComfyUI", "repo": "https://github.com/Comfy-Org/ComfyUI"}
    r = ru.row(unit, "v0.46.2", "v0.48.1")
    assert r["upgrade"] and r["source"] == "https://github.com/Comfy-Org/ComfyUI/tree/v0.48.1"
    assert "source" not in ru.row(unit, "v0.46.2", "")                        # no tag read: no address
    monkeypatch.setenv("CRISSA_PULL_SOURCE_LINE", "0")
    assert "source" not in ru.row(unit, "v0.46.2", "v0.48.1")


# ---- the Inkling row ----
def test_the_inkling_row_is_valid_pullable_and_named():
    r = _row("inkling")
    assert bpull.validate(r) == "" and r["kind"] == "brain" and r["revision"] == REV
    assert r["repo"] == "thinkingmachines/Inkling-2-Mini" and r["license"] == "Apache-2.0"
    assert r["files"] and all(int(f["size"]) > 0 for f in r["files"]) and not any(".cache" in f["path"] for f in r["files"])
    assert not any(f.get("sha256") for f in r["files"])
    assert r["need_gb"] * 1e9 >= sum(f["size"] for f in r["files"])
    assert "looked up 12-23 from the download record of 11-29; the hub was not read again" in r["notes"]
    presets = json.loads((ROOT / "config" / "crissa-brain-presets.json").read_text())["presets"]
    assert "inkling" in presets and bpull.folder_name("inkling") == "inkling-2-mini-20261129"


def test_the_inkling_view_is_pullable_and_names_the_address(tmp_path):
    v = bpull.view_for(_choice("inkling"), home=tmp_path, env=dict(os.environ), disk=OK_DISK)
    assert v["ok"] and v["source"] == INKLING_URL and v["license"] == "Apache-2.0"
    row, why = bpull._pullable_why("inkling", dict(os.environ), OK_DISK, tmp_path)
    assert row is not None and why == ""


# ---- the pages carry the code path (text tests) ----
def test_the_brain_card_page_shows_the_from_line():
    js = (ROOT / "display" / "crissa-panel-brain.js").read_text()
    assert '"From: "' in js and "p.source" in js and 'a.target="_blank"' in js and 'a.rel="noopener"' in js
    assert "withSrc(pu.why,pu)" in js and "srcLine(pu)" in js


def test_the_render_page_shows_the_from_line():
    h = (ROOT / "display" / "crissa-render.html").read_text()
    assert 'append("From: ")' in h and "function fromLine" in h
    assert "fromLine(ru.source" in h and "fromLine(p.source" in h and "fromLine(u.source" in h
    assert '" From: " + u.source' in h


# ---- N2 (the foreman's ruling 12-23): the five remaining pull keys show the address too ----
def _kit_with_pin(tmp_path, tag="v1.0"):
    kit = tmp_path / "kit"
    (kit / "config").mkdir(parents=True, exist_ok=True)
    (kit / "config" / "knowledge-release.json").write_text(json.dumps(
        {"repos": {"crissa": "https://github.com/acme/crissa"},
         "packs": {"sample": {"tag": tag, "asset": "sample-1.0.tar.gz", "sha256": "a" * 64, "title": "Sample Pack"}}}), encoding="utf-8")
    return kit


def test_the_faster_ear_view_carries_the_source(tmp_path):
    import crissa_ear_pull as ep
    A = ep._asr()
    want = "https://huggingface.co/%s/tree/%s" % (A.COHERE_REPO, A.COHERE_REV)
    assert ep.view(tmp_path, env={})["source"] == want
    assert "source" not in ep.view(tmp_path, env={"CRISSA_PULL_SOURCE_LINE": "0"})


def test_the_krew_model_rows_carry_the_hub_page_and_the_downloader(tmp_path):
    import crissa_panel_krew_models as km
    os.environ["CRISSA_KREW_MODELS_MIN_GB"] = "0"
    try:
        v = km.view(tmp_path / "home", roots=[tmp_path / "hub"], run=lambda argv, timeout=5.0: "", port_n=8005)
        rows = [r for r in v["models"] if r.get("repo") and not r["present"]]
        assert rows and all(r["source"] == "https://huggingface.co/" + r["repo"] for r in rows)
        assert v["source_tool"] == "https://pypi.org/project/huggingface-hub/"
        os.environ["CRISSA_PULL_SOURCE_LINE"] = "0"
        v0 = km.view(tmp_path / "home", roots=[tmp_path / "hub"], run=lambda argv, timeout=5.0: "", port_n=8005)
        assert not any("source" in r for r in v0["models"]) and "source_tool" not in v0
    finally:
        os.environ.pop("CRISSA_KREW_MODELS_MIN_GB", None)
        os.environ.pop("CRISSA_PULL_SOURCE_LINE", None)


def test_a_pack_download_row_carries_the_release_page(tmp_path):
    import crissa_panel_v2 as v2
    kit = _kit_with_pin(tmp_path)
    cfg = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())
    kit_tab = [t for t in v2.view(cfg, [], root=str(kit), env={})["tabs"] if t["id"] == "kit"][0]
    d = [x for x in kit_tab["downloads"] if x["id"] == "sample"][0]
    assert d["source"] == "https://github.com/acme/sample/releases/tag/v1.0"
    kit_tab0 = [t for t in v2.view(cfg, [], root=str(kit), env={"CRISSA_PULL_SOURCE_LINE": "0"})["tabs"] if t["id"] == "kit"][0]
    assert "source" not in [x for x in kit_tab0["downloads"] if x["id"] == "sample"][0]


def test_an_unpinned_pack_row_has_no_release_page(tmp_path):
    import crissa_panel_v2 as v2
    kit = tmp_path / "kit"
    (kit / "config").mkdir(parents=True)
    (kit / "config" / "knowledge-release.json").write_text(json.dumps({"repos": {"crissa": "https://github.com/acme/crissa"}}))
    cfg = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())
    kit_tab = [t for t in v2.view(cfg, [], root=str(kit), env={})["tabs"] if t["id"] == "kit"][0]
    assert kit_tab["downloads"] and not any("source" in d for d in kit_tab["downloads"])


def test_the_voice_view_lists_only_the_chosen_engines_addresses(tmp_path, monkeypatch):
    import crissa_voice_install as VI
    import crissa_voice_tiers as VT
    monkeypatch.setattr(VT, "read", lambda home=None: {"main": "pocket"})
    got = VI.view(tmp_path)["sources"]
    assert "https://huggingface.co/kyutai/pocket-tts-without-voice-cloning" in got
    assert "https://github.com/mamba-org/micromamba-releases" in got and "https://pypi.org" in got
    assert not any("Audio8" in a or "chatterbox" in a or "Kokoro" in a for a in got)
    monkeypatch.setattr(VT, "read", lambda home=None: {"main": "audio8"})
    got8 = VI.view(tmp_path)["sources"]
    assert any("Edge0-AI/Audio8_TTS" in a for a in got8) and not any("kyutai" in a for a in got8)
    monkeypatch.setattr(VT, "read", lambda home=None: {"main": "text"})
    assert VI.view(tmp_path)["sources"] == []
    monkeypatch.setenv("CRISSA_PULL_SOURCE_LINE", "0")
    monkeypatch.setattr(VT, "read", lambda home=None: {"main": "pocket"})
    assert "sources" not in VI.view(tmp_path)


def test_every_voice_address_is_named_by_its_installer():
    """The list is read off each installer; a repo or host the installer no longer names fails here."""
    import crissa_voice_install as VI
    pages = {"pocket": "pocket_setup", "kokoro": "kokoro_setup", "audio8": "audio8_setup", "turbo": "turbo_setup",
             "multilingual": "multilingual_setup"}
    for eng, mod in pages.items():
        src = (ROOT / "modules" / "voice" / "crissa_voice" / (mod + ".py")).read_text()
        for a in VI.source_addresses(eng):
            tail = a.split("://", 1)[1].split("/", 1)
            if len(tail) > 1 and tail[0] in ("huggingface.co", "github.com") and "micromamba" not in a:
                assert tail[1] in src, (eng, a)


def test_the_aligner_status_lists_where_it_fetches_from():
    import crissa_aligner as al
    s = al.status()
    assert "https://huggingface.co/%s/tree/%s" % (al.MODEL_REPO, al.MODEL_REV) in s["sources"]
    assert any(a.startswith("https://micro.mamba.pm/api/micromamba/") for a in s["sources"])
    assert "https://conda.anaconda.org/conda-forge" in s["sources"]


def test_the_aligner_status_has_no_sources_with_the_switch_at_0(monkeypatch):
    import crissa_aligner as al
    monkeypatch.setenv("CRISSA_PULL_SOURCE_LINE", "0")
    assert "sources" not in al.status()


def test_the_five_pages_show_the_from_line():
    ear = (ROOT / "display" / "crissa-panel-ear.js").read_text()
    assert '"From: "' in ear and "E.source" in ear and "title=" in ear and 'rel="noopener"' in ear
    krew = (ROOT / "display" / "crissa-panel-krew-models.js").read_text()
    assert "From: " in krew and "r.source" in krew and "K.source_tool" in krew
    v2 = (ROOT / "display" / "crissa-panel-v2.js").read_text()
    assert "From: " in v2 and "d.source" in v2
    con = (ROOT / "display" / "crissa-connect.html").read_text()
    assert con.count("From: ") >= 2 and "v.sources" in con and "m.sources" in con
