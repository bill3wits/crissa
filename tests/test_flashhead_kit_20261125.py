"""K5 (1d 2026-11-25): FlashHead packaged for the kit: the weights manifest (pinned, shas, never the fast variant), the
weights tool (copies or fetches, checks, refuses), the kit config (setting C, no house path), the installer (env, weights,
config, the timed test; plain reasons; never raises), the lane and the launch env, the carried code (no LTX part)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_flashhead_install as FI  # noqa: E402

_w = importlib.util.spec_from_file_location("fh_weights", ROOT / "scripts" / "flashhead-weights.py")
W = importlib.util.module_from_spec(_w)
_w.loader.exec_module(W)
_s = importlib.util.spec_from_file_location("fh_service_kit", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_s)
_s.loader.exec_module(S)


def test_the_weights_manifest_is_pinned_and_never_the_fast_variant():
    d = W.load()
    paths = [f["path"] for f in d["files"]]
    assert not any(x in p for p in paths for x in ("Model_Lite", "VAE_LTX", "ltx"))
    for f in d["files"]:
        assert len(f["sha256"]) == 64 and f["size"] > 0 and f["licence"] in ("Apache-2.0", "MIT")
        assert "/resolve/main/" not in f["url"] and "/raw/main/" not in f["url"]        # pinned revisions only
    assert "SoulX-FlashHead-1_3B/Model_Pro/diffusion_pytorch_model.safetensors" in paths


def test_the_weights_tool_copies_checks_and_refuses(tmp_path):
    import hashlib
    src = tmp_path / "src"
    (src / "a").mkdir(parents=True)
    (src / "a" / "x.bin").write_bytes(b"hello")
    row = {"path": "a/x.bin", "sha256": hashlib.sha256(b"hello").hexdigest(), "size": 5, "url": "http://no", "licence": "MIT"}
    d = {"files": [row], "refuse": ["Model_Lite"]}
    dest = tmp_path / "dest"
    assert W.place(dest, d, source=src, say=lambda s: None) == []
    assert (dest / "a" / "x.bin").read_bytes() == b"hello"
    assert W.place(dest, d, verify=True, say=lambda s: None) == []
    (src / "a" / "x.bin").write_bytes(b"HELLO")
    (dest / "a" / "x.bin").unlink()
    assert W.place(dest, d, source=src, say=lambda s: None) and not (dest / "a" / "x.bin").exists()   # a wrong sha is not used
    bad = tmp_path / "m.json"
    bad.write_text(json.dumps({"files": [dict(row, path="Model_Lite/x")], "refuse": ["Model_Lite"]}))
    with pytest.raises(ValueError):
        W.load(bad)


def test_the_kit_config_is_setting_c_with_no_house_path():
    kit = json.loads((ROOT / "config" / "flashhead-kit.json").read_text())
    txt = json.dumps(kit)
    assert "/data/" not in txt and "/home/" not in txt and "scratch" not in txt
    for k in kit["common"]:
        assert k in S.DEFAULTS, k
    for t in kit["tiers"].values():
        assert all(k in S.DEFAULTS for k in t if k != "note")
    # 1.0.22 (his pick, 4d arm B3): the full tier starts every line small and hands back to full once a chunk is in hand;
    # the light tier as before
    full = kit["tiers"]["flashhead-full"]
    assert kit["common"]["size"] == 448 and full["decoder_start"] == "full" and full["light_fallback"] is True
    assert full["decline_slow_s"] == 0 and full["light_head_chunks"] == 2 and full["busy_reqs"] == 0
    assert full["light_head_ahead_s"] == 1.6 and kit["common"]["loop_bias_by_kind"] is True
    assert kit["tiers"]["flashhead"]["decoder_start"] == "small" and kit["common"]["busy_until_heard"] is True
    assert kit["env"]["player"]["HOUSE_FLASHHEAD_TAKEOVER_AFTER_FETCH"] == "1"
    assert kit["env"]["player"]["HOUSE_FLASHHEAD_GAP_FROM_SOUND"] == "1"
    assert kit["env"]["player"]["HOUSE_FLASHHEAD_REFUSED_NOT_DOWN"] == "1"
    assert kit["env"]["bridge"]["EAR_BRIDGE_PRESPEAK_PIECES"] == "1"
    # 1.0.21 (the 1.0.20 gate's causes A / B / C): the join on, first-post-only joins, pieces opened by name in both the
    # player's slot and the bridge's house-speak, and the line gap left at its default (it decides only a joined rest now)
    assert kit["common"]["join_lines"] is True and kit["common"]["join_first_only"] is True
    # 1.0.23 (84's ruling 2026-11-28, gate B's WALL PARITY miss): the joins ship OFF, as on his Wall; each piece of a
    # reply is its own line. The service's own join settings above stay as they are (his service.json = a fresh one).
    assert kit["env"]["player"]["HOUSE_FLASHHEAD_JOIN"] == "0" and kit["env"]["speak"]["HOUSE_SPEAK_FLASHHEAD_JOIN"] == "0"
    assert kit["env"]["player"]["HOUSE_FLASHHEAD_LINE_BY_NAME"] == "1"
    assert kit["env"]["speak"]["HOUSE_FLASHHEAD_LINE_BY_NAME"] == "1"
    assert not any("HOUSE_FLASHHEAD_LINE_GAP_S" in blk for blk in kit["env"].values())
    assert kit["common"]["loop_key_match"] is False       # 1.0.22: off as in every 4d arm (D(1) waits for its own run)
    assert kit["common"]["model_type"] == "pro"


def test_the_carried_code_has_no_lite_part_and_keeps_its_licences():
    assert (ROOT / "third_party" / "soulx-flashhead" / "LICENSE").is_file()
    assert (ROOT / "third_party" / "taehv" / "LICENSE").is_file()
    assert not (ROOT / "third_party" / "soulx-flashhead" / "flash_head" / "ltx_video").exists()


def _lib(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "flashhead.json").write_text(json.dumps({"head_box": [0, 0, 10, 10], "frame_wh": [10, 10], "still": "s.png"}))
    return lib


class Runner:
    def __init__(self, home, rcs=None):
        self.home, self.calls, self.rcs = Path(home), [], rcs or {}

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        name = Path(argv[1]).name if len(argv) > 1 else ""
        rc = self.rcs.get(name, 0)
        out = ""
        if name == "flashhead-env-setup.py" and rc == 0:
            py = FI.paths(self.home)["py"]
            py.parent.mkdir(parents=True, exist_ok=True)
            py.write_text("")
        if name == "flashhead-service.py" and "--time-chunk" in argv:
            out = 'loading\n{"flashhead_full_chunk_s": 0.88, "chunks_s": [0.87, 0.88, 0.9]}\n'
        return type("R", (), {"returncode": rc, "stdout": out, "stderr": "boom\n" if rc else ""})()


def test_install_walks_its_steps_and_keeps_the_timed_fact(tmp_path, monkeypatch):
    monkeypatch.setattr(FI.shutil, "copyfile", lambda a, b: Path(b).write_text("x"))
    home = tmp_path / "home"
    r = Runner(home)
    got = FI.install(home, "flashhead-full", {"library": str(_lib(tmp_path))}, runner=r)
    assert got["ok"] and got["steps"] == ["env", "weights", "config", "timed"] and got["timed_chunk_s"] == 0.88
    assert FI.timed_chunk(home) == 0.88
    cfg = json.loads(FI.paths(home)["config"].read_text())
    assert cfg["decoder_start"] == "full" and cfg["light_head_chunks"] == 2 and cfg["repo"].endswith("third_party/soulx-flashhead")
    assert cfg["busy_until_heard"] is True
    ln = FI.lane(home, 8392)
    assert ln["name"] == "flashhead" and ln["argv"][-2:] == ["--port", "8392"] and ln["env"]["HF_HUB_OFFLINE"] == "1"
    le = FI.launch_env(home)
    assert le["player"]["HOUSE_W2L"] == "flashhead" and le["player"]["HOUSE_FLASHHEAD_URL"].endswith(":8392")
    assert le["speak"]["HOUSE_SPEAK_FLASHHEAD_READY"] == "1" and le["bridge"]["EAR_BRIDGE_PREPARE_HOLD"] == "1"


def test_install_says_why_in_plain_words_and_never_raises(tmp_path):
    home = tmp_path / "home"
    assert not FI.install(home, "tiles", {})["ok"]
    no_lib = FI.install(home, "flashhead", {"library": str(tmp_path)})
    assert not no_lib["ok"] and "flashhead.json" in no_lib["why"]
    bad = FI.install(home, "flashhead", {"library": str(_lib(tmp_path))}, runner=Runner(home, {"flashhead-env-setup.py": 1}))
    assert not bad["ok"] and "environment" in bad["why"]
    assert FI.lane(home) is None and FI.launch_env(home) == {} and FI.timed_chunk(home) is None


def test_configure_rewrites_the_service_for_the_tier_init_settled_on(tmp_path, monkeypatch):
    # D, his live 1.0.18 (11-26): installed as FIT before the timing, then FULL won the re-pick and the config stayed FIT
    monkeypatch.setattr(FI.shutil, "copyfile", lambda a, b: Path(b).write_text("x"))
    home = tmp_path / "home"
    lib = _lib(tmp_path)
    assert FI.install(home, "flashhead", {"library": str(lib)}, runner=Runner(home))["ok"]
    assert json.loads(FI.paths(home)["config"].read_text())["decoder_start"] == "small"
    got = FI.configure(home, "flashhead-full", {"library": str(lib)})
    assert got["ok"] and got["changed"]
    cfg = json.loads(FI.paths(home)["config"].read_text())
    assert cfg["tier"] == "flashhead-full" and cfg["decoder_start"] == "full" and cfg["light_fallback"] is True
    assert cfg["busy_reqs"] == 0 and cfg["light_head_ahead_s"] == 1.6
    assert json.loads(FI.paths(home)["facts"].read_text())["tier"] == "flashhead-full"
    assert not FI.configure(home, "tiles")["ok"]
