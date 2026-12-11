"""(b28 D1) The SDXL and Wan 2.2 rows of the tested list: pinned to one commit, every file with a size and a sha256 read
from the hub's public file records (nothing was downloaded), the licence shown, a use-restriction licence asking the tick,
and a row marked not yet proven says so on the page (both rows were proven in a card run 12-10)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_render_pull as P  # noqa: E402

ROWS = {r["id"]: r for r in json.loads((ROOT / "config" / "tested-pulls.json").read_text(encoding="utf-8"))["pulls"]}
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _graph_files(engine: str) -> set:
    g = json.loads((ROOT / "config" / "crissa-render-workflows" / (engine + ".json")).read_text(encoding="utf-8"))["graph"]
    out = set()
    for node in g.values():
        for k, v in node["inputs"].items():
            if k in ("ckpt_name", "unet_name", "clip_name", "vae_name"):
                out.add(v)
    return out


def test_the_rows_are_pinned_and_every_file_has_a_size_and_a_sha():
    for rid in ("sdxl", "wan22-t2i"):
        r = ROWS[rid]
        assert re.match(r"^[0-9a-f]{40}$", r["revision"]) and r["revision"] != "main"
        assert r["hub"] == "https://huggingface.co" and r["license"] and r["license_text"]
        assert r["files"]
        for f in r["files"]:
            assert isinstance(f["size"], int) and f["size"] > 0 and HEX64.match(f["sha256"]), f
            assert f["path"].endswith(f["name"]) and f["subfolder"]
        assert P.total_bytes(r) == sum(f["size"] for f in r["files"])


def test_the_files_are_the_ones_the_workflow_loads():
    for rid in ("sdxl", "wan22-t2i"):
        assert {f["name"] for f in ROWS[rid]["files"]} == _graph_files(rid), rid


def test_both_rows_are_proven_since_the_card_run_and_an_unproven_row_still_says_so(tmp_path, monkeypatch):
    """12-10 card window 3: both rows drew through the page's own call on runner v0.48.1 and the owner passed the two
    pictures, so the mark is flipped. The mechanism stays: a row marked proven false is shown as not yet tested."""
    assert ROWS["sdxl"]["proven"] is True and ROWS["wan22-t2i"]["proven"] is True
    assert ROWS["sdxl"]["_proven"] and ROWS["wan22-t2i"]["_proven"]
    assert "proven" not in ROWS["qwen-image-2512"]                                  # the first proven row is untouched
    env = {"CRISSA_RENDER_PULL": "1", "CRISSA_RENDER_MODELS": str(tmp_path / "m")}
    for rid in ("sdxl", "wan22-t2i", "qwen-image-2512"):
        st = P.row_state(rid, h=str(tmp_path), env=env, wait=False)
        assert st["proven"] is True and "not yet tested" not in st["hover"].lower(), st
    real = P.row_for
    monkeypatch.setattr(P, "row_for", lambda *a, **k: dict(real(*a, **k) or {}, proven=False))
    for rid in ("sdxl", "wan22-t2i"):
        st = P.row_state(rid, h=str(tmp_path), env=env, wait=False)
        assert st["proven"] is False and "not yet tested" in st["hover"].lower(), st


def test_sdxls_use_restriction_licence_asks_the_tick_and_says_so(tmp_path):
    r = ROWS["sdxl"]
    assert r["use_restriction"] is True and "RAIL" in r["license"]
    st = P.row_state("sdxl", h=str(tmp_path), env={"CRISSA_RENDER_PULL": "1", "CRISSA_RENDER_MODELS": str(tmp_path / "m")}, wait=False)
    assert st["use_restriction"] is True
    assert ROWS["wan22-t2i"].get("use_restriction") in (None, False)
    page = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    assert "use_restriction" in page and "not yet tested" in page.lower()


def test_the_pull_refuses_without_the_tick(tmp_path):
    import pytest
    with pytest.raises(Exception):
        P.check(ROWS["sdxl"], h=str(tmp_path), env={"CRISSA_RENDER_MODELS": str(tmp_path / "m")}, ticked=False)


def test_the_wan_pin_in_the_updates_list_is_a_revision_not_main():
    d = json.loads((ROOT / "config" / "crissa-render-updates.json").read_text(encoding="utf-8"))
    eng = {e["id"]: e for e in d["engines"]}
    assert eng["wan22-t2i"]["hf_repo"] == ROWS["wan22-t2i"]["repo"]
    assert ROWS["wan22-t2i"]["revision"].startswith(eng["wan22-t2i"]["pinned"]) and eng["wan22-t2i"]["pinned"] != "main"
    assert ROWS["sdxl"]["revision"].startswith(eng["sdxl"]["pinned"])
