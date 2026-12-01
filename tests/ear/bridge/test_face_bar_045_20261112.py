"""The conversation face bar is 0.45, a trial (the User 2026-11-12: "plenty have been in just strangers. Try .45 but most are
females"). Replay of his 15 held turns of 11-12 04:51-04:54: the face alone now decides 13 (was 2 at 0.60). The bar only
works inside a conversation look; outside one the live floor stays 0.60. Kill HOUSE_ORACLE_FACE_MIN=0.60."""
from __future__ import annotations

import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "lib"))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_look_pending_20261112 import HELD_1112, _presence, _um  # noqa: E402

# report-only stranger check 11-12 (kit engine, his 4 prints): every stored stranger's best face against him
STRANGER_MAX = 0.368


def test_the_default_is_045():
    src = (ROOT / "modules/ear/crissa_bridge/user_mode.py").read_text(encoding="utf-8")
    assert 'ORACLE_FACE_MIN = float(os.environ.get("HOUSE_ORACLE_FACE_MIN", "0.45"))' in src
    assert STRANGER_MAX < 0.40 < 0.45


def test_replay_1112_his_face_decides_13_of_15(monkeypatch):
    um = _um(monkeypatch)
    monkeypatch.setattr(um, "ORACLE_FACE_MIN", 0.45)
    stamp = {"source": "voice_emb", "person_id": "sam"}
    decided = 0
    for sim, age, voice in HELD_1112:
        ev = um.evaluate_turn(_presence(sim, age), dict(stamp, voice_emb_sim=voice), look_pending=False)
        decided += int(bool(ev["oracle_face"]))
        assert ev["level"] == "bau"
    assert decided == 13


def test_a_face_under_the_bar_never_decides(monkeypatch):
    um = _um(monkeypatch)
    monkeypatch.setattr(um, "ORACLE_FACE_MIN", 0.45)
    ev = um.evaluate_turn(_presence(0.44, 0.5), {"source": "voice_emb", "person_id": "sam", "voice_emb_sim": 0.2}, look_pending=False)
    assert ev["oracle_face"] is False


def test_outside_a_look_the_floor_stays_060(monkeypatch):
    um = _um(monkeypatch)
    monkeypatch.setattr(um, "ORACLE_FACE_MIN", 0.45)
    p = _presence(0.50, 0.5, f2f=False)
    ev = um.evaluate_turn(p, {"source": "voice_emb", "person_id": "sam", "voice_emb_sim": 0.2}, look_pending=False)
    assert ev["oracle_face"] is False                              # not in a conversation look: 0.50 is under the 0.60 live floor


def test_kill_is_060():
    code = "import sys; sys.path.insert(0, %r); from crissa_bridge import user_mode as u; print(u.ORACLE_FACE_MIN)" % str(ROOT / "modules" / "ear")
    env = dict(os.environ, HOUSE_ORACLE_FACE_MIN="0.60", PYTHONDONTWRITEBYTECODE="1")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=str(ROOT)).stdout.strip().splitlines()
    assert out and out[-1] == "0.6"
