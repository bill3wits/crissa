"""A READING'S BUDGET IS 4096 TOKENS (foreman 84's rulings 2026-11-28, from e4's running-values check at gate B of kit
1.0.23: his Wall's talk.json reads reply.reading_tokens 4096, a fresh install 1000 = a WALL PARITY miss). The value is in
the SHIPPED config/crissa-talk.json (below a person's <home>/talk.json) AND in the shipped defaults' env, because in a kit
the bridge's vendored copy of the talk reader misses the shipped talk file (build 24 fixes that path; until then the env
default outranks a person's own reading_tokens). Temp homes only, no live port."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_talk as T  # noqa: E402


def _bridge():
    if str(ROOT / "modules" / "ear") not in sys.path:
        sys.path.insert(0, str(ROOT / "modules" / "ear"))
    from crissa_bridge import ear_bridge
    return ear_bridge


def test_the_shipped_talk_config_gives_a_reading_4096():
    shipped = json.loads((ROOT / "config" / "crissa-talk.json").read_text(encoding="utf-8"))["reply"]
    assert shipped["reading_tokens"] == 4096 and shipped["max_tokens"] == 4096


def test_a_fresh_home_reads_4096_and_a_persons_own_talk_json_wins(tmp_path):
    assert T.load(tmp_path, env={})["reply"]["reading_tokens"] == 4096                 # nothing of the person's yet
    (tmp_path / "talk.json").write_text(json.dumps({"reply": {"reading_tokens": 1500}}))
    assert T.load(tmp_path, env={})["reply"]["reading_tokens"] == 1500                 # their choice stands
    assert T.load(tmp_path, env={"EAR_BRIDGE_READING_TOKENS": "800"})["reply"]["reading_tokens"] == 800   # a unit's pin


def test_the_bridge_asks_a_reading_for_4096_from_the_shipped_config(monkeypatch, tmp_path):
    monkeypatch.delenv("EAR_BRIDGE_READING_TOKENS", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_MAX_TOKENS", raising=False)
    eb = _bridge()
    cfg = T.load(tmp_path, env={})
    assert eb.reply_budget(reading=True, cfg=cfg) == 4096 and eb.reply_budget(cfg=cfg) == 4096


def test_the_shipped_defaults_carry_the_reading_budget_for_the_bridge():
    # 84's ruling 2026-11-28 (gate B): in a kit the bridge's vendored copy of the talk reader looks for its shipped config
    # at modules/ear/config/ (not there), so the bridge would fall to its coded 1000; the env key carries 4096 to it.
    # KNOWN, for build 24 (lib/crissa_talk.py line 55, SHIPPED): until that path is fixed, a person's own talk.json
    # reading_tokens LOSES to this default.
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert (d.get("env") or {}).get("EAR_BRIDGE_READING_TOKENS") == "4096"


def test_the_vendored_talk_reader_looks_where_the_kit_has_no_config(tmp_path):
    # the export puts lib/crissa_talk.py at modules/ear/crissa_bridge/crissa_talk.py; there SHIPPED misses (build 24)
    src = (ROOT / "lib" / "crissa_talk.py").read_text(encoding="utf-8")
    assert 'SHIPPED = Path(__file__).resolve().parent.parent / "config" / "crissa-talk.json"' in src
    pk = (ROOT / "config" / "crissa-packages.json").read_text(encoding="utf-8")
    assert '"lib/crissa_talk.py": "modules/ear/crissa_bridge/crissa_talk.py"' in pk
