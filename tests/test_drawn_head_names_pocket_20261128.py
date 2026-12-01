"""THE VOICE BESIDE THE DRAWN HEAD (84's ruling 2026-11-28, house-rails-77; e4's Wall parity table row: a stranger's fresh
card install got Turbo beside the drawn head = the starvation). When Setup's face pick is the drawn head, Pocket is named
in agent.json (marked set_by mouth-tier) and installed if missing; on tiles the voice tier's chain stays, and only a block
this rule wrote is taken back; an owner's own tts block is never written over; Pocket missing = a plain line and nothing
written; a named Pocket's backups put the processor voices first and the card's last. Temp homes only, no live port."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_mouth_tiers as MT  # noqa: E402
import crissa_tts as TTS  # noqa: E402

DRAWN = {"tier": "flashhead-full", "conductor": "flashhead", "label": "FlashHead FULL"}
TILES = {"tier": "tiles", "conductor": "off", "label": "tiles"}


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = tmp_path / "state"
    h.mkdir()
    monkeypatch.setenv("CRISSA_HOME", str(h))
    monkeypatch.delenv("CRISSA_DRAWN_HEAD_POCKET", raising=False)
    monkeypatch.setattr(MT, "_is_house", lambda: False)
    return h


def _agent(home):
    p = home / "agent.json"
    return json.loads(p.read_text()) if p.exists() else {}


def test_the_drawn_head_names_pocket_and_says_why(home):
    (home / "agent.json").write_text(json.dumps({"url": "http://agent.example/v1", "model": "m"}))
    v = MT.voice_beside(DRAWN, home, installed=lambda: True)
    assert v["action"] == "named" and "processor" in v["say"] and "graphics card only" in v["say"]
    a = _agent(home)
    assert a["tts"]["engine"] == "pocket" and a["tts"]["set_by"] == "mouth-tier"
    assert a["url"] == "http://agent.example/v1" and a["model"] == "m"          # the rest of agent.json untouched
    assert MT.voice_beside(DRAWN, home, installed=lambda: True)["action"] == "none"   # once is enough


def test_an_owners_own_voice_is_never_written_over(home):
    (home / "agent.json").write_text(json.dumps({"tts": {"engine": "turbo"}}))
    v = MT.voice_beside(DRAWN, home, installed=lambda: True)
    assert v["action"] == "kept_owner" and "turbo" in v["say"]
    assert _agent(home)["tts"] == {"engine": "turbo"}
    assert MT.voice_beside(TILES, home)["action"] == "none" and _agent(home)["tts"] == {"engine": "turbo"}


def test_tiles_take_back_only_the_rules_own_block(home):
    MT.voice_beside(DRAWN, home, installed=lambda: True)
    v = MT.voice_beside(TILES, home)
    assert v["action"] == "taken_back" and "tts" not in _agent(home)
    assert MT.voice_beside(TILES, home)["action"] == "none"


def test_pocket_missing_writes_nothing_and_says_so_plainly(home):
    v = MT.voice_beside(DRAWN, home, installed=lambda: False)
    assert v["action"] == "missing" and "not installed" in v["say"] and "graphics card" in v["say"]
    assert "tts" not in _agent(home)
    v = MT.voice_beside(DRAWN, home, install=True, installed=lambda: False, installer=lambda: (False, "no network"))
    assert v["action"] == "missing" and "could not be installed (no network)" in v["say"]
    v = MT.voice_beside(DRAWN, home, install=True, installed=lambda: False, installer=lambda: (True, ""))
    assert v["action"] == "named" and _agent(home)["tts"]["engine"] == "pocket"


def test_the_kill_and_the_house(home, monkeypatch):
    monkeypatch.setenv("CRISSA_DRAWN_HEAD_POCKET", "0")
    assert MT.voice_beside(DRAWN, home, installed=lambda: True)["action"] == "none" and "tts" not in _agent(home)
    monkeypatch.delenv("CRISSA_DRAWN_HEAD_POCKET")
    monkeypatch.setattr(MT, "_is_house", lambda: True)
    assert MT.voice_beside(DRAWN, home, installed=lambda: True)["action"] == "none" and "tts" not in _agent(home)


def test_setups_pick_names_pocket_and_puts_the_line_on_its_card(home, monkeypatch):
    monkeypatch.setattr(MT, "_pocket_installed", lambda: True)
    monkeypatch.setattr(MT, "pick", lambda f, tab=None, env=None: dict(DRAWN, settings={}, why="the card has room"))

    class Inst:
        @staticmethod
        def install(h, tier, st):
            return {"ok": True, "timed_chunk_s": None}

    out = MT.ensure(home, facts={"gpu": "cuda"}, installer=Inst)
    assert any(line.startswith("voice: Pocket, on the processor") for line in out["say"])
    assert _agent(home)["tts"]["engine"] == "pocket"


def test_every_start_keeps_the_voice_with_the_face_it_wears(home, monkeypatch):
    monkeypatch.setenv("CRISSA_MOUTH_TIER_INIT", "1")
    monkeypatch.delenv("HOUSE_W2L", raising=False)
    monkeypatch.setattr(MT, "_pocket_installed", lambda: True)
    MT._write(dict(DRAWN, why="x"), home)
    assert MT.player_env(home) == {"HOUSE_W2L": "flashhead"} and _agent(home)["tts"]["engine"] == "pocket"
    MT._write(dict(TILES, why="x"), home)                              # the tier changed (a new pick, a hand edit)
    assert MT.player_env(home) == {"HOUSE_W2L": "off"} and "tts" not in _agent(home)
    MT._write(dict(DRAWN, why="x"), home)
    monkeypatch.setenv("HOUSE_W2L", "off")                             # a start forced to tiles wears tiles
    assert MT.player_env(home) == {} and "tts" not in _agent(home)


def test_a_named_pocket_beside_the_drawn_head_backs_up_on_the_processor_first(home, monkeypatch):
    (home / "agent.json").write_text(json.dumps({"tts": {"engine": "pocket", "set_by": "mouth-tier"}}))
    monkeypatch.setattr(TTS, "_tier_record", lambda h=None: {"main": "turbo", "chain": ["turbo", "pocket", "kokoro", "say", "text"]})
    monkeypatch.setattr(TTS, "_house", lambda: False)
    monkeypatch.setattr(TTS, "with_installed", lambda seq, main="", env=None, installed=None: list(seq))
    monkeypatch.delenv("CRISSA_TTS", raising=False)
    cfg = TTS.config(home=home)
    assert cfg["engine"] == "pocket" and cfg.get("beside_drawn_head") is True
    b = cfg["backup"]
    assert b.index("turbo") > b.index("kokoro") and b[-1] == "turbo", b                # the card's voice comes last
    # an owner's own Pocket keeps today's backups (the rule only orders what it wrote)
    (home / "agent.json").write_text(json.dumps({"tts": {"engine": "pocket"}}))
    assert "beside_drawn_head" not in TTS.config(home=home)
