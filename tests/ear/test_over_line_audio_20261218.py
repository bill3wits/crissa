"""b30 12-18 the over-line audio ring (CRISSA_EAR_OVER_LINE_AUDIO; ships off; the User's yes 12-18 to turn it on on his machine).
Only turns said over her line, from 1.5 s before the episode's onset; named by the episode id; capped by count and bytes;
folder 700, files 600; Home only (Office records nothing, an unreadable mode records nothing); an Office close empties it.
Fakes only: invented tones, a temp home, a stand-in privacy module; no model, sound card or network."""
from __future__ import annotations

import json
import stat
import types
import wave
from pathlib import Path

import numpy as np
import pytest

from crissa_ear import ear_loop
from crissa_ear import over_line_audio as O

SR = 16000
FR = 0.1


def _tape(t_start=1000.0, seconds=6.0):
    t = O.Tape(FR, seconds=30.0)
    n = int(seconds / FR)
    for i in range(n):
        t.push(t_start + (i + 1) * FR, np.full(int(FR * SR), (i + 1) / 1000.0, dtype=np.float32))
    return t


def _priv(mode="home", on=True, broken=False, tmp=None):
    st = Path(tmp) / "privacy.json"
    if broken:
        st.write_text("{not json", encoding="utf-8")
    else:
        st.write_text(json.dumps({"mode": mode}), encoding="utf-8")
    return types.SimpleNamespace(on=lambda e=None: on, state_path=lambda: st,
                                 mode=lambda env=None: mode if on else "home")


def _meta(eid="b1001000-1"):
    return {"barge_episode": eid, "speech_start_ts": 1002.0, "speech_end_ts": 1004.0,
            "ear_facts": {"episode": eid, "onset_ts": 1002.5, "open_ts": 1002.0, "looks": [{"text": "so could you"}]}}


def test_ships_off():
    assert O.on({}) is False and O.on({"CRISSA_EAR_OVER_LINE_AUDIO": "1"}) is True


def test_a_turn_over_her_line_is_kept_from_before_its_onset(tmp_path):
    env = {"CRISSA_EAR_OVER_LINE_AUDIO": "1"}
    p = O.keep_episode(_tape(), _meta(), {"text": "could you check the lamp", "stamp": {"is_user": True}}, SR, env=env, home=tmp_path,
                       privacy=_priv(tmp=tmp_path))
    assert p is not None and p.name == "b1001000-1.wav"
    side = json.loads(p.with_suffix(".json").read_text())
    assert side["episode"] == "b1001000-1" and side["text"] == "could you check the lamp" and side["pre_s"] == 1.5
    assert abs(side["tape_from_ts"] - (1002.5 - 1.5)) <= FR + 1e-6           # from 1.5 s before the onset
    assert side["ear_facts"]["looks"][0]["text"] == "so could you"
    with wave.open(str(p)) as w:
        secs = w.getnframes() / w.getframerate()
    assert 4.0 <= secs <= 4.0 + 2 * FR                                      # 1001.0 .. 1005.0 (end + 1 s)
    d = O.folder(tmp_path)
    assert stat.S_IMODE(d.stat().st_mode) == 0o700 and stat.S_IMODE(p.stat().st_mode) == 0o600


def test_nothing_is_kept_when_off_without_an_episode_or_in_office(tmp_path):
    on = {"CRISSA_EAR_OVER_LINE_AUDIO": "1"}
    t, m = _tape(), _meta()
    assert O.keep_episode(t, m, {}, SR, env={}, home=tmp_path, privacy=_priv(tmp=tmp_path)) is None
    assert O.keep_episode(t, {"speech_end_ts": 1004.0}, {}, SR, env=on, home=tmp_path, privacy=_priv(tmp=tmp_path)) is None
    assert O.keep_episode(t, m, {}, SR, env=on, home=tmp_path, privacy=_priv("office", tmp=tmp_path)) is None
    assert O.keep_episode(t, m, {}, SR, env=on, home=tmp_path, privacy=_priv(broken=True, tmp=tmp_path)) is None
    assert not O.folder(tmp_path).exists()


def test_home_mode_rules(tmp_path):
    assert O.home_mode({}, _priv(tmp=tmp_path)) is True
    assert O.home_mode({}, _priv("office", tmp=tmp_path)) is False                      # Office, a document open or not
    assert O.home_mode({}, _priv("office", on=False, tmp=tmp_path)) is True              # the Privacy row off = Home
    assert O.home_mode({}, _priv(broken=True, tmp=tmp_path)) is False                    # unreadable = no

    class Boom:
        def on(self, e=None):
            raise RuntimeError("x")
    assert O.home_mode({}, Boom()) is False


def test_the_ring_is_capped_by_count_and_bytes(tmp_path):
    a = np.zeros(SR, dtype=np.float32)
    for i in range(6):
        O.save("b%d" % i, a, SR, {}, home=tmp_path, max_n=4)
    names = sorted(p.stem for p in O.folder(tmp_path).glob("*.wav"))
    assert len(names) == 4 and "b0" not in names and "b1" not in names
    O.save("b9", a, SR, {}, home=tmp_path, max_n=30, max_bytes=2 * (SR * 2 + 400))
    assert len(list(O.folder(tmp_path).glob("*.wav"))) == 2
    assert len(list(O.folder(tmp_path).glob("*.json"))) == 2


def test_ids_cannot_leave_the_folder(tmp_path):
    p = O.save("../../etc/x", np.zeros(800, dtype=np.float32), SR, {}, home=tmp_path)
    assert p.parent == O.folder(tmp_path) and "/" not in p.name


def test_an_office_close_empties_the_ring(tmp_path, monkeypatch):
    from crissa_bridge import office_clean
    d = tmp_path / "logs" / "over-line-audio"
    d.mkdir(parents=True)
    for n in ("b1.wav", "b1.json", ".ola-tmp"):
        (d / n).write_bytes(b"x")
    (d / "keep.txt").write_bytes(b"x")
    assert office_clean._clear_over_line_audio(d) == 3 and [p.name for p in d.iterdir()] == ["keep.txt"]
    assert office_clean._clear_over_line_audio(tmp_path / "none") == 0
    src = Path(office_clean.__file__).read_text(encoding="utf-8")
    assert 'step("over-line audio"' in src


def test_the_decode_loop_keeps_a_turn_over_her_line(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_OVER_LINE_AUDIO", "1")
    monkeypatch.setattr(O, "home_mode", lambda env=None, privacy=None: True)
    monkeypatch.setattr(O, "folder", lambda home=None: tmp_path / "ola")

    class P:
        def settle(self, eid, timeout=0): pass
        def fired(self, eid): return False
        def hers_through(self, eid, end): return False
        def tell_end(self, eid, turn, why=""): pass
        def turn_facts(self, eid): return {"episode": eid, "onset_ts": 1002.5, "looks": []}

    el = ear_loop.EarLoop()
    el._probe = P()
    el._ola_tape = _tape()
    meta = {"barge_episode": "b7", "speech_start_ts": 1002.0, "speech_end_ts": 1004.0}
    el._decode_q.put((np.zeros(2 * SR, dtype=np.float32), SR, 2.0, lambda w, s, voice_fut=None: {"text": "lamp", "stamp": {"is_user": True}}, meta, None))
    el._decode_q.put(None)
    el._stop.set()
    el._decode_loop()
    assert (tmp_path / "ola" / "b7.wav").exists()
    assert json.loads((tmp_path / "ola" / "b7.json").read_text())["text"] == "lamp"


def test_a_turn_not_over_her_line_is_never_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_OVER_LINE_AUDIO", "1")
    monkeypatch.setattr(O, "folder", lambda home=None: tmp_path / "ola")
    el = ear_loop.EarLoop()
    el._ola_tape = _tape()
    el._decode_q.put((np.zeros(SR, dtype=np.float32), SR, 1.0, lambda w, s, voice_fut=None: {"text": "hello"},
                      {"speech_start_ts": 1002.0, "speech_end_ts": 1003.0}, None))
    el._decode_q.put(None)
    el._stop.set()
    el._decode_loop()
    assert not (tmp_path / "ola").exists()
