"""b28: the Krew model box lists only the big language models (weights of CRISSA_KREW_MODELS_MIN_GB or more, default 5).
A kit preset, the model on the port, the saved choice and a pull's model are always listed. A row whose size cannot be read
is hidden. The count of hidden rows is in the view. A fake hub in tmp_path; the weight files are sparse, nothing is big on disk."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_panel_krew_models as km  # noqa: E402

GB = 10 ** 9


def _card(argv, timeout=5.0):
    return "24000, 1000, 23000\n" if "memory.total" in " ".join(argv) else ""


def _sparse(path: Path, n: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(n)


def _model(hub: Path, repo: str, files: dict, config=True, snap="abc"):
    s = hub / ("models--" + repo.replace("/", "--")) / "snapshots" / snap
    s.mkdir(parents=True)
    if config:
        (s / "config.json").write_text(json.dumps({"architectures": ["Qwen3ForCausalLM"]}), encoding="utf-8")
    for name, n in files.items():
        _sparse(s / name, n)
    return s


def _labels(v):
    return sorted(r["label"] for r in v["models"] if not r.get("preset") or r.get("present"))


def _view(tmp_path, hub, **kw):
    return km.view(tmp_path / "home", roots=[hub], run=_card, port_n=8005, **kw)


def _hub(tmp_path):
    hub = tmp_path / "hub"
    _model(hub, "Org/Small-LM", {"model.safetensors": 2 * GB})
    _model(hub, "Org/Big-LM", {"model.safetensors": 6 * GB})
    _model(hub, "Org/Unsized-LM", {"readme.bin.txt": 10})
    return hub


def test_small_hidden_big_listed_unsized_hidden_and_counted(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    v = _view(tmp_path, _hub(tmp_path))
    assert _labels(v) == ["Big-LM"]
    assert v["hidden_small"] == 2


def test_min_zero_lists_every_model_as_before(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_KREW_MODELS_MIN_GB", "0")
    v = _view(tmp_path, _hub(tmp_path))
    assert _labels(v) == ["Big-LM", "Small-LM", "Unsized-LM"]
    assert v["hidden_small"] == 0


def test_the_limit_is_the_switchs_number(tmp_path, monkeypatch):
    hub = _hub(tmp_path)
    monkeypatch.setenv("CRISSA_KREW_MODELS_MIN_GB", "1")
    v = _view(tmp_path, hub)
    assert _labels(v) == ["Big-LM", "Small-LM"] and v["hidden_small"] == 1
    monkeypatch.setenv("CRISSA_KREW_MODELS_MIN_GB", "junk")
    assert _labels(_view(tmp_path, hub)) == ["Big-LM"]          # unreadable value = the default


def test_the_model_on_the_port_is_always_listed(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    hub = _hub(tmp_path)
    proc = tmp_path / "proc"
    (proc / "77").mkdir(parents=True)
    (proc / "77" / "cmdline").write_bytes(b"serve\0Org/Small-LM\0--port\0" + b"8005\0")
    (proc / "77" / "stat").write_text("77 (srv) S 1 ", encoding="utf-8")

    def run(argv, timeout=5.0):
        j = " ".join(argv)
        if "memory.total" in j:
            return "24000, 1000, 23000\n"
        return "77, 2000\n"
    v = km.view(tmp_path / "home", roots=[hub], run=run, port_n=8005, proc_root=proc)
    assert "Small-LM" in _labels(v) and v["hidden_small"] == 1


def test_the_saved_choice_and_a_pull_are_always_listed(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    hub = _hub(tmp_path)
    home = tmp_path / "home"
    small = hub / "models--Org--Small-LM" / "snapshots" / "abc"
    km.write_json(home / "krew-model.json", {"path": str(small), "repo": "Org/Small-LM"})
    v = km.view(home, roots=[hub], run=_card, port_n=8005)
    assert _labels(v) == ["Big-LM", "Small-LM"] and v["hidden_small"] == 1
    (home / "krew-model.json").unlink()
    km.write_json(home / "krew-model-pull.json", {"phase": "pulling", "repo": "Org/Unsized-LM", "pid": os.getpid(), "at": time.time()})
    v = km.view(home, roots=[hub], run=_card, port_n=8005)
    assert _labels(v) == ["Big-LM", "Unsized-LM"] and v["hidden_small"] == 1


def test_a_hub_folder_with_no_config_yet_is_listed_while_its_pull_runs(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    hub = tmp_path / "hub"
    (hub / "models--Org--Half-LM" / "snapshots" / "abc").mkdir(parents=True)
    home = tmp_path / "home"
    km.write_json(home / "krew-model-pull.json", {"phase": "pulling", "repo": "Org/Half-LM", "pid": os.getpid(), "at": time.time()})
    v = km.view(home, roots=[hub], run=_card, port_n=8005)
    assert "Half-LM" in [r["label"] for r in v["models"]]


def test_kit_presets_stay_listed_even_when_small_or_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    hub = tmp_path / "hub"
    _model(hub, "nvidia/Qwen3.8-27B-NVFP4", {"model.safetensors": 1 * GB})        # small on disk, but a preset
    v = _view(tmp_path, hub)
    ids = [r.get("preset") for r in v["models"] if r.get("preset")]
    assert ids[0] == "qwen38-27b" and "qwen4" in ids                              # the pullable rows are there too
    assert [r["repo"] for r in v["models"]].count("nvidia/Qwen3.8-27B-NVFP4") == 1
    assert v["hidden_small"] == 0


def test_weights_in_a_sub_folder_or_as_gguf_are_sized(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    hub = tmp_path / "hub"
    _model(hub, "Org/Sharded-LM", {"weights/part-1.bin": 3 * GB, "weights/part-2.bin": 3 * GB})
    _model(hub, "Org/Gguf-LM", {"m-q4.gguf": 7 * GB})
    _model(hub, "Org/Tiny-Gguf", {"m-q4.gguf": 1 * GB})
    v = _view(tmp_path, hub)
    assert _labels(v) == ["Gguf-LM", "Sharded-LM"] and v["hidden_small"] == 1
    got = {r["label"]: r["weight_gb"] for r in v["models"]}
    assert got["Sharded-LM"] == 6.0 and got["Gguf-LM"] == 7.0


def test_a_blob_linked_twice_is_counted_once(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    hub = tmp_path / "hub"
    repo = hub / "models--Org--Linked-LM"
    snap = repo / "snapshots" / "abc"
    (repo / "blobs").mkdir(parents=True)
    snap.mkdir(parents=True)
    (snap / "config.json").write_text(json.dumps({"architectures": ["Qwen3ForCausalLM"]}), encoding="utf-8")
    _sparse(repo / "blobs" / "b1", 3 * GB)
    (snap / "sub").mkdir()
    os.symlink(repo / "blobs" / "b1", snap / "sub" / "a.bin")
    os.symlink(repo / "blobs" / "b1", snap / "sub" / "b.bin")
    assert km.weight_bytes(snap) == 3 * GB
    assert _labels(_view(tmp_path, hub)) == []                                    # 3 GB, not 6: under the line


def test_the_reading_is_bounded_and_the_old_reads_still_win(tmp_path):
    snap = _model(tmp_path / "hub", "Org/Idx-LM", {"model-1.safetensors": 1 * GB})
    (snap / "model.safetensors.index.json").write_text(json.dumps({"metadata": {"total_size": 9 * GB}}), encoding="utf-8")
    assert km.weight_bytes(snap) == 9 * GB


def test_the_page_says_one_quiet_line_with_a_hover():
    js = (ROOT / "display" / "crissa-panel-krew-models.js").read_text(encoding="utf-8")
    assert "hidden_small" in js and "smaller models not shown" in js
    assert "hidden_hover" in js


def test_the_view_carries_the_hover_only_when_something_is_hidden(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_KREW_MODELS_MIN_GB", raising=False)
    hub = _hub(tmp_path)
    v = _view(tmp_path, hub)
    assert v["hidden_hover"].startswith("Only language models of 5 GB or more are listed")
    monkeypatch.setenv("CRISSA_KREW_MODELS_MIN_GB", "0")
    v = _view(tmp_path, hub)
    assert v["hidden_hover"] == "" and v["hidden_small"] == 0
