"""G1, the faster base as settings of FlashHead's drawing service (scripts/flashhead-service.py, 2026-11-24): the squeeze
(off | mxfp8) and the float32 position step, both OFF by default so the service on the trial's environment is exactly as
before. Model-free: no card, no torch."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_service_fb", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


def test_off_by_default_everywhere(tmp_path):
    assert S.DEFAULTS["squeeze"] == "off" and S.DEFAULTS["rope_real"] is False
    cfg = S.load_config(str(tmp_path / "none.json"), env={})
    assert cfg["squeeze"] == "off" and cfg["rope_real"] is False
    house = json.loads((ROOT / "config" / "house-flashhead.json").read_text())
    assert house.get("squeeze", "off") == "off" and not house.get("rope_real", False)
    assert S.choose_squeeze(cfg, have_torchao=True)[0] == "off"


def test_the_settings_come_from_the_file_or_the_env(tmp_path):
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"squeeze": "mxfp8", "rope_real": True}))
    cfg = S.load_config(str(f), env={})
    assert cfg["squeeze"] == "mxfp8" and cfg["rope_real"] is True
    cfg = S.load_config(str(tmp_path / "none.json"), env={"HOUSE_FLASHHEAD_SQUEEZE": "mxfp8",
                                                          "HOUSE_FLASHHEAD_ROPE_REAL": "1"})
    assert cfg["squeeze"] == "mxfp8" and cfg["rope_real"] is True
    cfg = S.load_config(str(f), env={"HOUSE_FLASHHEAD_ROPE_REAL": "0"})
    assert cfg["rope_real"] is False
    f.write_text(json.dumps({"rope_real": "off"}))
    assert S.load_config(str(f), env={})["rope_real"] is False


def test_the_squeeze_is_mxfp8_only_and_needs_torchao():
    assert S.choose_squeeze({"squeeze": "mxfp8"}, True) == ("mxfp8", S.choose_squeeze({"squeeze": "mxfp8"}, True)[1])
    got, why = S.choose_squeeze({"squeeze": "mxfp8"}, False)
    assert got == "off" and "no torchao" in why
    for bad in ("nvfp4", "nvfp4w", "fp8", "MXFP4"):
        got, why = S.choose_squeeze({"squeeze": bad}, True)
        assert got == "off" and "not offered" in why
    assert S.choose_squeeze({"squeeze": "MXFP8"}, True)[0] == "mxfp8"


def test_the_squeeze_takes_the_blocks_big_linear_layers_only():
    assert S.squeeze_filter("blocks.0.self_attn.q", 1536, 1536)
    assert S.squeeze_filter("blocks.29.cross_attn.o", 1536, 1536)
    assert S.squeeze_filter("blocks.12.ffn.0", 1536, 8960) and S.squeeze_filter("blocks.12.ffn.2", 8960, 1536)
    assert not S.squeeze_filter("blocks.3.cross_attn.k", 1536, 1536)        # the sound keys stay bf16, as measured
    assert not S.squeeze_filter("blocks.3.self_attn.q", 512, 512)           # too narrow
    assert not S.squeeze_filter("head.head", 1536, 64) and not S.squeeze_filter("text_embedding.0", 4096, 1536)


def test_the_mixed_arm_puts_only_the_middle_blocks_in_nvfp4():
    assert S.choose_squeeze({"squeeze": "nvfp4mid"}, True)[0] == "nvfp4mid"
    assert S.choose_squeeze({"squeeze": "nvfp4mid"}, False)[0] == "off"
    assert S.squeeze_mid("blocks.4.ffn.0") and S.squeeze_mid("blocks.25.self_attn.q")
    assert not S.squeeze_mid("blocks.3.ffn.0") and not S.squeeze_mid("blocks.26.ffn.0") and not S.squeeze_mid("blocks.0.ffn.0")
