"""A13 (build 28), step 3: Setup's Voice ID step still captures the User's voice, end to end with stub audio. The routine's
take unit (voice_register._bank_wav, which every take of the verbal and the video routine ends in) banks N prints for the
User under <identity>/people/<id>/voice/ws_enroll_*.json; the ear's own bank loader then finds exactly those prints at the
place the ear reads (both resolve the same store); a turn of the same voice scores above the bridge's bar for the User and
another voice scores below it. The agent's own prints are a separate kind and never enter the User's bank."""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def stack(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CRISSA_IDENTITY", raising=False)
    monkeypatch.delenv("HOUSE_ID_ROOT", raising=False)
    monkeypatch.setenv("HOUSE_MOUTHS_ROOT", str(tmp_path / "ear" / "mouths"))
    for p in (ROOT / "lib", ROOT / "modules" / "id", ROOT / "modules" / "ear"):
        monkeypatch.syspath_prepend(str(p))
    for k in [k for k in sys.modules if k.startswith(("crissa_id", "crissa_ear", "crissa_bridge", "_crissa_ear"))]:
        monkeypatch.delitem(sys.modules, k)
    import importlib
    vr = importlib.import_module("crissa_id.house_enroll.voice_register")
    paths = importlib.import_module("crissa_id.house_enroll.paths")
    vb = importlib.import_module("crissa_ear.voice_bank")
    hid = importlib.import_module("crissa_ear.house_id")
    rng = np.random.default_rng(7)
    me = rng.normal(size=256).astype(np.float32)
    other = rng.normal(size=256).astype(np.float32)
    state = {"i": 0}

    def embed(wav):                                   # the same speaker with a little room in each take
        state["i"] += 1
        return (me / np.linalg.norm(me) + 0.25 * rng.normal(size=256).astype(np.float32) / 16.0)
    monkeypatch.setattr(vr, "embed_wav", embed)
    monkeypatch.setattr(vr, "live_encoder_meta", lambda: {"model": "wespeaker/english", "dim": 256, "family": "wespeaker"})
    monkeypatch.setattr(vr, "voiced_fraction", lambda wav: 0.9)
    monkeypatch.setattr(vr, "peak_pcm", lambda wav: 9000)
    monkeypatch.setattr(vr, "take_fault", lambda wav: "")
    monkeypatch.setattr(vr, "coach_emit", lambda **kw: None)
    monkeypatch.setattr(vr, "_tell_coach", lambda **kw: None)
    monkeypatch.setattr(vr, "_cancelled", lambda: False)
    monkeypatch.setattr(vr, "_vea", type("V", (), {"on": staticmethod(lambda: False)}))
    return vr, paths, vb, hid, me, other


def _wav(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\x01\x02" * 16000)
    return p


def test_the_voice_step_banks_prints_for_the_user_and_the_ear_scores_a_turn_against_them(stack, tmp_path):
    vr, paths, vb, hid, me, other = stack
    from types import SimpleNamespace
    site = SimpleNamespace(site_id="crissa", mic="alsa_input.test", sink="s")
    out_dir = hid.house_id_root() / "people" / "sam" / "voice"          # where the ear reads the User's bank
    out_dir.mkdir(parents=True)                                       # the session makes the folder before its takes
    got = []
    for slot in range(1, 5):                                          # the four takes of Setup's Voice ID routine
        jp = vr._bank_wav(site, "sam", _wav(tmp_path / "w" / ("t%d.wav" % slot)), slot=slot, seconds=4.0, line="one two three",
                          pose="front", angle="on", take_id="t%d" % slot, station="desk", mic="alsa_input.test",
                          out_dir=out_dir)
        got.append(jp)
    assert all(g is not None and g.parent == out_dir and g.name.startswith("ws_enroll_") for g in got)
    assert len(list(out_dir.glob("ws_enroll_*.json"))) == 4
    rec = json.loads(got[0].read_text())
    assert rec["person_id"] == "sam" and rec["usable"] is True and rec["dim"] == 256 and len(rec["encoding"]) == 256
    # the enroll side and the ear read ONE store
    assert Path(paths.house_id_root()) == hid.house_id_root()
    bank = vb.load_voice_bank(hid.house_id_root() / "people")
    assert list(bank) == ["sam"] and len(bank["sam"]) == 4
    # a turn of the same voice names the User above the bridge's bar; another voice does not
    from crissa_bridge import user_mode
    probe = me / np.linalg.norm(me) + 0.25 * np.random.default_rng(3).normal(size=256).astype(np.float32) / 16.0
    name, sim = vb.match_voice(probe, bank=bank, threshold=user_mode.USER_VOICE_MIN_SIM)
    assert name == "sam" and sim >= user_mode.USER_VOICE_MIN_SIM
    assert vb.match_voice(other, bank=bank, threshold=user_mode.USER_VOICE_MIN_SIM)[0] is None


def test_a_quiet_take_is_quarantined_not_banked(stack, tmp_path, monkeypatch):
    vr, paths, vb, hid, me, other = stack
    from types import SimpleNamespace
    monkeypatch.setattr(vr, "voiced_fraction", lambda wav: 0.01)
    site = SimpleNamespace(site_id="crissa", mic="m", sink="s")
    out_dir = hid.house_id_root() / "people" / "sam" / "voice"
    out_dir.mkdir(parents=True)
    monkeypatch.setattr(vr, "_go_and_record", lambda *a, **k: None)
    monkeypatch.setattr(vr, "unmute_mic", lambda s: None)
    monkeypatch.setattr(vr, "_beep", lambda s: None)
    monkeypatch.setattr(vr, "_glass", lambda *a, **k: None)
    got = vr._bank_wav(site, "sam", _wav(tmp_path / "w" / "q.wav"), slot=1, seconds=4.0, line="x", pose="front", angle="on",
                       take_id="t1", station="desk", mic="m", out_dir=out_dir, retry=False)
    assert got is None and not list(out_dir.glob("ws_enroll_*.json"))


def test_the_agents_own_prints_never_enter_the_users_bank(stack, tmp_path):
    vr, paths, vb, hid, me, other = stack
    mouth = tmp_path / "ear" / "mouths" / "crissa_her_tts" / "voice"
    mouth.mkdir(parents=True)
    (mouth / "a.json").write_text(json.dumps({"person_id": "crissa_her_tts", "role": "tts_filter", "encoding": [0.1] * 256}))
    people = hid.house_id_root() / "people"
    (people / "crissa_her_tts" / "voice").mkdir(parents=True)
    (people / "crissa_her_tts" / "voice" / "b.json").write_text(json.dumps({"person_id": "crissa_her_tts", "encoding": [0.1] * 256}))
    assert vb.load_voice_bank(people) == {}
